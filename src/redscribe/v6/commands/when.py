"""A small, safe when-clause expression language.

The language is deliberately tiny: dotted field references over a context
mapping, ``==``/``!=`` comparisons, bare-field truthiness, ``&&``, ``||``, ``!``
and parentheses. It is tokenized and parsed into an immutable AST and then
evaluated with plain Python values. Nothing is passed to ``eval``.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from redscribe.v6.commands.types import MAX_WHEN_LENGTH
from redscribe.v6.foundation.types import ValidationIssue, canonical_json

CODE_WHEN_INVALID = "invalid_when"
CODE_WHEN_EMPTY = "empty_when"
CODE_WHEN_UNEXPECTED = "unexpected_token"
CODE_WHEN_MISSING = "missing_operand"
CODE_WHEN_UNBALANCED = "unbalanced_parenthesis"
CODE_WHEN_TRAILING = "trailing_input"
CODE_WHEN_TOO_LONG = "when_too_long"

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_OPERATORS: tuple[tuple[str, str], ...] = (
    ("==", "eq"),
    ("!=", "ne"),
    ("&&", "and"),
    ("||", "or"),
    ("!", "not"),
    ("(", "lparen"),
    (")", "rparen"),
    (".", "dot"),
)


@dataclass(frozen=True, slots=True)
class WhenToken:
    """One lexical token with its source position."""

    kind: str
    text: str
    value: object
    position: int

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"kind": self.kind, "text": self.text, "position": self.position}


class WhenSyntaxError(ValueError):
    """Raised when a when clause cannot be tokenized or parsed."""

    def __init__(self, code: str, message: str, position: int = 0) -> None:
        super().__init__(message)
        self.code = code
        self.position = position

    def as_issue(self, path: str = "when") -> ValidationIssue:
        """Render the error as a structured validation issue."""
        return ValidationIssue(code=self.code, message=str(self), path=path)


@dataclass(frozen=True, slots=True)
class WhenLiteral:
    """A literal boolean value."""

    value: bool = True


@dataclass(frozen=True, slots=True)
class WhenField:
    """A dotted reference into the evaluation context."""

    path: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class WhenComparison:
    """A field compared against a scalar value."""

    path: tuple[str, ...]
    operator: str
    value: object


@dataclass(frozen=True, slots=True)
class WhenNot:
    """Logical negation."""

    operand: WhenNode


@dataclass(frozen=True, slots=True)
class WhenAnd:
    """Short-circuiting conjunction."""

    left: WhenNode
    right: WhenNode


@dataclass(frozen=True, slots=True)
class WhenOr:
    """Short-circuiting disjunction."""

    left: WhenNode
    right: WhenNode


WhenNode = WhenLiteral | WhenField | WhenComparison | WhenNot | WhenAnd | WhenOr

_ALWAYS = WhenLiteral(True)


def tokenize_when(text: str) -> tuple[WhenToken, ...]:
    """Split when-clause text into tokens."""
    if not isinstance(text, str):
        raise WhenSyntaxError(CODE_WHEN_INVALID, "When clause must be text", 0)
    tokens: list[WhenToken] = []
    position = 0
    length = len(text)
    while position < length:
        char = text[position]
        if char.isspace():
            position += 1
            continue
        matched_operator = False
        for symbol, kind in _OPERATORS:
            if text.startswith(symbol, position):
                tokens.append(WhenToken(kind=kind, text=symbol, value=symbol, position=position))
                position += len(symbol)
                matched_operator = True
                break
        if matched_operator:
            continue
        if char in {"'", '"'}:
            closing = text.find(char, position + 1)
            if closing < 0:
                raise WhenSyntaxError(
                    CODE_WHEN_INVALID,
                    f"Unterminated string at position {position}",
                    position,
                )
            literal = text[position + 1 : closing]
            tokens.append(WhenToken(kind="string", text=literal, value=literal, position=position))
            position = closing + 1
            continue
        match = _NUMBER.match(text, position)
        if match is not None and (char.isdigit() or char == "-"):
            raw = match.group(0)
            number = float(raw) if "." in raw else int(raw)
            tokens.append(WhenToken(kind="number", text=raw, value=number, position=position))
            position = match.end()
            continue
        match = _IDENT.match(text, position)
        if match is not None:
            word = match.group(0)
            lowered = word.casefold()
            if lowered in {"true", "false"}:
                tokens.append(
                    WhenToken(
                        kind="boolean",
                        text=word,
                        value=lowered == "true",
                        position=position,
                    )
                )
            elif lowered == "null":
                tokens.append(WhenToken(kind="null", text=word, value=None, position=position))
            else:
                tokens.append(WhenToken(kind="ident", text=word, value=word, position=position))
            position = match.end()
            continue
        raise WhenSyntaxError(
            CODE_WHEN_INVALID,
            f"Unexpected character {char!r} at position {position}",
            position,
        )
    tokens.append(WhenToken(kind="end", text="", value=None, position=length))
    return tuple(tokens)


class _WhenParser:
    """Recursive-descent parser over a token stream."""

    def __init__(self, tokens: tuple[WhenToken, ...]) -> None:
        self._tokens = tokens
        self._index = 0

    @property
    def _current(self) -> WhenToken:
        return self._tokens[self._index]

    def _advance(self) -> WhenToken:
        token = self._current
        if token.kind != "end":
            self._index += 1
        return token

    def _expect(self, kind: str) -> WhenToken:
        token = self._current
        if token.kind != kind:
            raise WhenSyntaxError(
                CODE_WHEN_UNEXPECTED,
                f"Expected {kind}, found {token.text or 'end of input'}",
                token.position,
            )
        return self._advance()

    def parse(self) -> WhenNode:
        node = self._parse_or()
        trailing = self._current
        if trailing.kind != "end":
            raise WhenSyntaxError(
                CODE_WHEN_TRAILING,
                f"Unexpected trailing token: {trailing.text}",
                trailing.position,
            )
        return node

    def _parse_or(self) -> WhenNode:
        node = self._parse_and()
        while self._current.kind == "or":
            self._advance()
            node = WhenOr(left=node, right=self._parse_and())
        return node

    def _parse_and(self) -> WhenNode:
        node = self._parse_unary()
        while self._current.kind == "and":
            self._advance()
            node = WhenAnd(left=node, right=self._parse_unary())
        return node

    def _parse_unary(self) -> WhenNode:
        if self._current.kind == "not":
            self._advance()
            return WhenNot(operand=self._parse_unary())
        return self._parse_primary()

    def _parse_primary(self) -> WhenNode:
        token = self._current
        if token.kind == "lparen":
            self._advance()
            node = self._parse_or()
            if self._current.kind != "rparen":
                raise WhenSyntaxError(
                    CODE_WHEN_UNBALANCED,
                    "Missing closing parenthesis",
                    token.position,
                )
            self._advance()
            return node
        if token.kind == "rparen":
            raise WhenSyntaxError(CODE_WHEN_UNEXPECTED, "Unexpected ')'", token.position)
        if token.kind == "ident":
            return self._parse_operand()
        if token.kind == "boolean":
            self._advance()
            return WhenLiteral(value=bool(token.value))
        raise WhenSyntaxError(
            CODE_WHEN_MISSING,
            f"Expected a field or literal, found {token.text or 'end of input'}",
            token.position,
        )

    def _parse_operand(self) -> WhenNode:
        path: list[str] = [self._expect("ident").text]
        while self._current.kind == "dot":
            self._advance()
            segment = self._current
            if segment.kind != "ident":
                raise WhenSyntaxError(
                    CODE_WHEN_UNEXPECTED,
                    "Expected a field name after '.'",
                    segment.position,
                )
            path.append(self._advance().text)
        if self._current.kind in {"eq", "ne"}:
            operator = self._advance().kind
            value = self._parse_value()
            return WhenComparison(
                path=tuple(path),
                operator="==" if operator == "eq" else "!=",
                value=value,
            )
        return WhenField(path=tuple(path))

    def _parse_value(self) -> object:
        token = self._current
        if token.kind in {"string", "number", "boolean", "null"}:
            self._advance()
            return token.value
        if token.kind == "ident":
            self._advance()
            return token.text
        raise WhenSyntaxError(
            CODE_WHEN_MISSING,
            f"Expected a comparison value, found {token.text or 'end of input'}",
            token.position,
        )


def parse_when(text: str) -> WhenNode:
    """Parse when-clause text into an immutable AST."""
    if not isinstance(text, str):
        raise WhenSyntaxError(CODE_WHEN_INVALID, "When clause must be text", 0)
    stripped = text.strip()
    if not stripped:
        return _ALWAYS
    if len(stripped) > MAX_WHEN_LENGTH:
        raise WhenSyntaxError(
            CODE_WHEN_TOO_LONG,
            f"When clause exceeds {MAX_WHEN_LENGTH} characters",
            0,
        )
    return _WhenParser(tokenize_when(stripped)).parse()


def resolve_field(context: Mapping[str, object], path: tuple[str, ...]) -> object:
    """Resolve a dotted path through nested mappings."""
    current: object = context
    for segment in path:
        if not isinstance(current, Mapping):
            return None
        current = current.get(segment)
    return current


def truthy(value: object) -> bool:
    """Return the language's truthiness for a context value."""
    if value is None or value is False:
        return False
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value != 0
    if isinstance(value, (str, list, tuple, dict, set, frozenset)):
        return len(value) > 0
    return True


def _values_equal(left: object, right: object) -> bool:
    """Compare values strictly by canonical JSON, so True never equals 1."""
    try:
        return canonical_json(left) == canonical_json(right)
    except (TypeError, ValueError):
        return left == right


def evaluate_when(node: WhenNode | str, context: Mapping[str, object] | None = None) -> bool:
    """Evaluate a parsed node (or raw text) against a context mapping."""
    resolved = parse_when(node) if isinstance(node, str) else node
    values: Mapping[str, object] = {} if context is None else context
    return _evaluate(resolved, values)


def _evaluate(node: WhenNode, context: Mapping[str, object]) -> bool:
    """Recursively evaluate one AST node."""
    if isinstance(node, WhenLiteral):
        return node.value
    if isinstance(node, WhenField):
        return truthy(resolve_field(context, node.path))
    if isinstance(node, WhenComparison):
        actual = resolve_field(context, node.path)
        equal = _values_equal(actual, node.value)
        return equal if node.operator == "==" else not equal
    if isinstance(node, WhenNot):
        return not _evaluate(node.operand, context)
    if isinstance(node, WhenAnd):
        return _evaluate(node.left, context) and _evaluate(node.right, context)
    if isinstance(node, WhenOr):
        return _evaluate(node.left, context) or _evaluate(node.right, context)


def validate_when(text: object, path: str = "when") -> tuple[ValidationIssue, ...]:
    """Validate when-clause text without raising."""
    if not isinstance(text, str):
        return (
            ValidationIssue(code=CODE_WHEN_INVALID, message="When clause must be text", path=path),
        )
    try:
        parse_when(text)
    except WhenSyntaxError as error:
        return (error.as_issue(path),)
    return ()


def describe_when(node: WhenNode | str) -> str:
    """Render an AST back into canonical when-clause text."""
    resolved = parse_when(node) if isinstance(node, str) else node
    if isinstance(resolved, WhenLiteral):
        return "true" if resolved.value else "false"
    if isinstance(resolved, WhenField):
        return ".".join(resolved.path)
    if isinstance(resolved, WhenComparison):
        rendered = canonical_json(resolved.value)
        return f"{'.'.join(resolved.path)} {resolved.operator} {rendered}"
    if isinstance(resolved, WhenNot):
        return f"!({describe_when(resolved.operand)})"
    if isinstance(resolved, WhenAnd):
        return f"({describe_when(resolved.left)} && {describe_when(resolved.right)})"
    if isinstance(resolved, WhenOr):
        return f"({describe_when(resolved.left)} || {describe_when(resolved.right)})"


def collect_fields(node: WhenNode | str) -> tuple[str, ...]:
    """Return the dotted field references used by an expression, sorted."""
    resolved = parse_when(node) if isinstance(node, str) else node
    found: set[str] = set()
    _collect(resolved, found)
    return tuple(sorted(found))


def _collect(node: WhenNode, found: set[str]) -> None:
    """Accumulate field paths from a node."""
    if isinstance(node, (WhenField, WhenComparison)):
        found.add(".".join(node.path))
    elif isinstance(node, WhenNot):
        _collect(node.operand, found)
    elif isinstance(node, (WhenAnd, WhenOr)):
        _collect(node.left, found)
        _collect(node.right, found)


def context_from_pairs(
    pairs: Mapping[str, object] | None = None,
    **extra: object,
) -> dict[str, object]:
    """Build a plain context mapping from a mapping and keyword values."""
    context: dict[str, object] = dict(pairs or {})
    context.update(extra)
    return context
