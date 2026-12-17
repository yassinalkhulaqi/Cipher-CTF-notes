"""A small, dependency-free query language for vault documents.

The language is intentionally compact.  It supports free-text terms, boolean
operators (``AND``, ``OR``, ``NOT``), parentheses, and field predicates such as
``kind:note``, ``tag:web``, ``updated>=10``, or ``title:"draft report"``.  Bare
terms search the title and body, quoted terms match a phrase, and a leading
``-`` negates a single predicate.

Parsing produces a small immutable predicate tree.  The tree can be evaluated
against :class:`Document` values directly, rendered back to a dictionary for
debugging, or reused across many document collections.  No filesystem access
happens here, which keeps the evaluator cheap to unit test.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from .types import Document, DocumentKind, normalize_tag, validate_kind


class SearchError(ValueError):
    """Raised when a query string cannot be parsed or is semantically invalid."""


class _TokenKind(str, Enum):
    ATOM = "atom"
    LPAREN = "lparen"
    RPAREN = "rparen"
    AND = "and"
    OR = "or"
    NOT = "not"
    EOF = "eof"


@dataclass(frozen=True, slots=True)
class _Token:
    kind: _TokenKind
    value: str = ""
    quoted: bool = False


_STRING_FIELDS = frozenset({"kind", "tag", "title", "body", "text", "id"})
_NUMERIC_FIELDS = frozenset({"rev", "revision", "size", "created", "updated"})
_FIELD_ALIASES = {"revision": "rev"}
_OPERATORS = (">=", "<=", "!=", "==", ">", "<", "=", ":")


class SearchNode(Protocol):
    """A predicate node that can evaluate a document."""

    def matches(self, document: Document) -> bool:
        """Return whether ``document`` satisfies the predicate."""

        ...

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation of the node."""

        ...


@dataclass(frozen=True, slots=True)
class TermNode:
    """A free-text term matched against the title and body."""

    needle: str

    def __post_init__(self) -> None:
        cleaned = self.needle.strip().lower()
        if not cleaned:
            raise SearchError("search term must not be empty")
        object.__setattr__(self, "needle", cleaned)

    def matches(self, document: Document) -> bool:
        haystack = f"{document.title}\n{document.body}".lower()
        return self.needle in haystack

    def as_dict(self) -> dict[str, object]:
        return {"type": "term", "value": self.needle}


@dataclass(frozen=True, slots=True)
class FieldNode:
    """A comparison of one document field against a literal value."""

    field: str
    operator: str
    value: str | int

    def __post_init__(self) -> None:
        name = _FIELD_ALIASES.get(self.field.strip().lower(), self.field.strip().lower())
        if name not in _STRING_FIELDS and name not in _NUMERIC_FIELDS:
            raise SearchError(f"unknown search field: {self.field!r}")
        operator = self.operator.strip()
        if operator not in _OPERATORS:
            raise SearchError(f"unknown search operator: {self.operator!r}")
        if name in _STRING_FIELDS and operator not in {":", "=", "==", "!="}:
            raise SearchError(f"operator {operator!r} is not valid for field {name!r}")
        value: str | int = self.value
        if name in _NUMERIC_FIELDS:
            if isinstance(value, bool) or not isinstance(value, int):
                raise SearchError(f"field {name!r} requires an integer value")
        elif not isinstance(value, str) or not value.strip():
            raise SearchError(f"field {name!r} requires a non-empty string value")
        if name == "kind" and isinstance(value, str):
            try:
                value = validate_kind(value).value
            except (TypeError, ValueError) as exc:
                raise SearchError(str(exc)) from exc
        if name == "tag" and isinstance(value, str):
            try:
                value = normalize_tag(value)
            except (TypeError, ValueError) as exc:
                raise SearchError(str(exc)) from exc
        object.__setattr__(self, "field", name)
        object.__setattr__(self, "operator", operator)
        object.__setattr__(self, "value", value)

    def _actual(self, document: Document) -> object:
        if self.field == "kind":
            return document.kind.value
        if self.field == "tag":
            return document.tag_set
        if self.field == "title":
            return document.title.lower()
        if self.field == "body":
            return document.body.lower()
        if self.field == "text":
            return f"{document.title}\n{document.body}".lower()
        if self.field == "id":
            return document.id.text
        if self.field == "rev":
            return document.revision
        if self.field == "size":
            return document.size
        if self.field == "created":
            return document.created_tick
        return document.updated_tick

    def matches(self, document: Document) -> bool:
        if self.field == "tag":
            assert isinstance(self.value, str)
            return (
                self.value in document.tag_set
                if self.operator != "!="
                else (self.value not in document.tag_set)
            )
        if self.field == "id":
            assert isinstance(self.value, str)
            text = document.id.text
            hit = text == self.value or document.id.value == self.value
            return not hit if self.operator == "!=" else hit
        actual = self._actual(document)
        if self.operator in {":", "=", "=="}:
            if isinstance(self.value, str):
                assert isinstance(actual, str)
                return self.value in actual
            assert isinstance(actual, int)
            return actual == self.value
        if self.operator == "!=":
            if isinstance(self.value, str):
                assert isinstance(actual, str)
                return self.value not in actual
            assert isinstance(actual, int)
            return actual != self.value
        if not isinstance(actual, int) or not isinstance(self.value, int):
            return False
        if self.operator == ">":
            return actual > self.value
        if self.operator == ">=":
            return actual >= self.value
        if self.operator == "<":
            return actual < self.value
        return actual <= self.value

    def as_dict(self) -> dict[str, object]:
        return {
            "type": "field",
            "field": self.field,
            "operator": self.operator,
            "value": self.value,
        }


@dataclass(frozen=True, slots=True)
class NotNode:
    """Logical negation of a child predicate."""

    child: SearchNode

    def matches(self, document: Document) -> bool:
        return not self.child.matches(document)

    def as_dict(self) -> dict[str, object]:
        return {"type": "not", "child": self.child.as_dict()}


@dataclass(frozen=True, slots=True)
class AndNode:
    """Logical conjunction of two predicates."""

    left: SearchNode
    right: SearchNode

    def matches(self, document: Document) -> bool:
        return self.left.matches(document) and self.right.matches(document)

    def as_dict(self) -> dict[str, object]:
        return {"type": "and", "left": self.left.as_dict(), "right": self.right.as_dict()}


@dataclass(frozen=True, slots=True)
class OrNode:
    """Logical disjunction of two predicates."""

    left: SearchNode
    right: SearchNode

    def matches(self, document: Document) -> bool:
        return self.left.matches(document) or self.right.matches(document)

    def as_dict(self) -> dict[str, object]:
        return {"type": "or", "left": self.left.as_dict(), "right": self.right.as_dict()}


def _tokenize(text: str) -> list[_Token]:
    if not isinstance(text, str):
        raise SearchError("query must be a string")
    tokens: list[_Token] = []
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if char.isspace():
            index += 1
            continue
        if char == "(":
            tokens.append(_Token(_TokenKind.LPAREN))
            index += 1
            continue
        if char == ")":
            tokens.append(_Token(_TokenKind.RPAREN))
            index += 1
            continue
        if char == '"':
            index += 1
            buffer: list[str] = []
            closed = False
            while index < length:
                current = text[index]
                if current == "\\" and index + 1 < length:
                    buffer.append(text[index + 1])
                    index += 2
                    continue
                if current == '"':
                    index += 1
                    closed = True
                    break
                buffer.append(current)
                index += 1
            if not closed:
                raise SearchError("unterminated quoted string")
            tokens.append(_Token(_TokenKind.ATOM, "".join(buffer), quoted=True))
            continue
        chars: list[str] = []
        while index < length:
            current = text[index]
            if current.isspace() or current in "()":
                break
            if current == '"':
                index += 1
                closed = False
                while index < length:
                    inner = text[index]
                    if inner == "\\" and index + 1 < length:
                        chars.append(text[index + 1])
                        index += 2
                        continue
                    if inner == '"':
                        index += 1
                        closed = True
                        break
                    chars.append(inner)
                    index += 1
                if not closed:
                    raise SearchError("unterminated quoted string")
                continue
            chars.append(current)
            index += 1
        raw = "".join(chars)
        upper = raw.upper()
        if upper in {"AND", "&&"}:
            tokens.append(_Token(_TokenKind.AND, raw))
        elif upper in {"OR", "||"}:
            tokens.append(_Token(_TokenKind.OR, raw))
        elif upper in {"NOT", "!"}:
            tokens.append(_Token(_TokenKind.NOT, raw))
        else:
            tokens.append(_Token(_TokenKind.ATOM, raw))
    tokens.append(_Token(_TokenKind.EOF))
    return tokens


def _split_operator(raw: str) -> tuple[str, str, str] | None:
    best: tuple[int, str] | None = None
    for operator in _OPERATORS:
        position = raw.find(operator)
        if position <= 0:
            continue
        if (
            best is None
            or position < best[0]
            or (position == best[0] and len(operator) > len(best[1]))
        ):
            best = (position, operator)
    if best is None:
        return None
    position, operator = best
    return raw[:position], operator, raw[position + len(operator) :]


def _atom_node(raw: str, *, quoted: bool) -> SearchNode:
    if quoted:
        return TermNode(raw)
    if raw.startswith("-") and len(raw) > 1:
        return NotNode(_atom_node(raw[1:], quoted=False))
    parts = _split_operator(raw)
    if parts is not None:
        name, operator, literal = parts
        candidate = _FIELD_ALIASES.get(name.lower(), name.lower())
        if candidate in _STRING_FIELDS:
            return FieldNode(candidate, operator, literal)
        if candidate in _NUMERIC_FIELDS:
            try:
                number = int(literal)
            except ValueError as exc:
                raise SearchError(f"field {name!r} requires an integer value") from exc
            return FieldNode(candidate, operator, number)
    return TermNode(raw)


class _Parser:
    def __init__(self, tokens: list[_Token]) -> None:
        self._tokens = tokens
        self._position = 0

    def _peek(self) -> _Token:
        return self._tokens[self._position]

    def _advance(self) -> _Token:
        token = self._tokens[self._position]
        if token.kind is not _TokenKind.EOF:
            self._position += 1
        return token

    def _match(self, kind: _TokenKind) -> _Token | None:
        token = self._peek()
        if token.kind is kind:
            return self._advance()
        return None

    def parse(self) -> SearchNode:
        if self._peek().kind is _TokenKind.EOF:
            raise SearchError("query must not be empty")
        node = self._parse_or()
        if self._peek().kind is not _TokenKind.EOF:
            raise SearchError(f"unexpected token: {self._peek().value!r}")
        return node

    def _parse_or(self) -> SearchNode:
        node = self._parse_and()
        while self._match(_TokenKind.OR) is not None:
            node = OrNode(node, self._parse_and())
        return node

    def _parse_and(self) -> SearchNode:
        node = self._parse_unary()
        while True:
            if self._match(_TokenKind.AND) is not None:
                node = AndNode(node, self._parse_unary())
                continue
            kind = self._peek().kind
            if kind in {_TokenKind.ATOM, _TokenKind.LPAREN, _TokenKind.NOT}:
                node = AndNode(node, self._parse_unary())
                continue
            return node

    def _parse_unary(self) -> SearchNode:
        if self._match(_TokenKind.NOT) is not None:
            return NotNode(self._parse_unary())
        token = self._peek()
        if token.kind is _TokenKind.ATOM and token.value.startswith("-") and not token.quoted:
            self._advance()
            return NotNode(_atom_node(token.value[1:], quoted=False))
        return self._parse_primary()

    def _parse_primary(self) -> SearchNode:
        if self._match(_TokenKind.LPAREN) is not None:
            node = self._parse_or()
            if self._match(_TokenKind.RPAREN) is None:
                raise SearchError("missing closing parenthesis")
            return node
        token = self._advance()
        if token.kind is not _TokenKind.ATOM:
            raise SearchError(f"unexpected token: {token.value!r}")
        return _atom_node(token.value, quoted=token.quoted)


def parse_query(text: str) -> SearchQuery:
    """Parse ``text`` into a reusable :class:`SearchQuery`."""

    return SearchQuery(text=text, root=_Parser(_tokenize(text)).parse())


@dataclass(frozen=True, slots=True)
class SearchQuery:
    """A parsed query plus the original source text."""

    text: str
    root: SearchNode

    def matches(self, document: Document) -> bool:
        """Return whether ``document`` matches this query."""

        return self.root.matches(document)

    def filter(self, documents: Iterable[Document]) -> list[Document]:
        """Return the documents that match, preserving input order."""

        return [document for document in documents if self.root.matches(document)]

    def count(self, documents: Iterable[Document]) -> int:
        """Return the number of matching documents."""

        return sum(1 for document in documents if self.root.matches(document))

    def ids(self, documents: Iterable[Document]) -> list[str]:
        """Return the identifiers of matching documents."""

        return [document.id.text for document in documents if self.root.matches(document)]

    def describe(self) -> dict[str, object]:
        """Return a JSON-serializable description of the parsed tree."""

        return {"query": self.text, "root": self.root.as_dict()}


def search_documents(documents: Iterable[Document], text: str) -> list[Document]:
    """Parse ``text`` and filter ``documents`` in one step."""

    return parse_query(text).filter(documents)


def filter_documents(documents: Iterable[Document], text: str) -> list[Document]:
    """Alias for :func:`search_documents`."""

    return search_documents(documents, text)


def query_matches(text: str, document: Document) -> bool:
    """Return whether ``document`` matches the query ``text``."""

    return parse_query(text).matches(document)


def query_fields(text: str) -> frozenset[str]:
    """Return the field names referenced by a query."""

    fields: set[str] = set()

    def walk(node: SearchNode) -> None:
        if isinstance(node, FieldNode):
            fields.add(node.field)
        elif isinstance(node, NotNode):
            walk(node.child)
        elif isinstance(node, (AndNode, OrNode)):
            walk(node.left)
            walk(node.right)

    walk(parse_query(text).root)
    return frozenset(fields)


def kinds_in_query(text: str) -> tuple[DocumentKind, ...]:
    """Return the document kinds mentioned by equality predicates."""

    found: set[DocumentKind] = set()

    def walk(node: SearchNode) -> None:
        if isinstance(node, FieldNode) and node.field == "kind" and node.operator in {":", "="}:
            assert isinstance(node.value, str)
            found.add(validate_kind(node.value))
        elif isinstance(node, NotNode):
            walk(node.child)
        elif isinstance(node, (AndNode, OrNode)):
            walk(node.left)
            walk(node.right)

    walk(parse_query(text).root)
    return tuple(sorted(found, key=lambda kind: kind.value))


def extract_tags(text: str) -> tuple[str, ...]:
    """Return the tags that a query requires through positive predicates."""

    tags: set[str] = set()

    def walk(node: SearchNode) -> None:
        if isinstance(node, FieldNode) and node.field == "tag":
            assert isinstance(node.value, str)
            tags.add(node.value)
        elif isinstance(node, (AndNode, OrNode)):
            walk(node.left)
            walk(node.right)

    walk(parse_query(text).root)
    return tuple(sorted(tags))
