"""Query parsing for the v6 search index.

The grammar is deliberately small and documented by the parser itself::

    expression := or
    or         := and ( "OR" and )*
    and        := not ( [ "AND" ] not )*
    not        := ( "NOT" | "-" | "!" ) not | primary
    primary    := "(" expression ")" | phrase | word
    word       := [ field ":" ] fragment
    fragment   := term | term "*"

Adjacent primaries are joined with an implicit ``AND``. Field scopes may wrap a
term, a phrase or a parenthesized group (``title:(sql OR xss)``). Query terms go
through the same analyzer as indexed text, so stop words disappear and
``running`` matches ``run``.

Parsing is pure: it never mutates the input and reports failures as
:class:`QueryError` values carrying the offending character position.
"""

from __future__ import annotations

from dataclasses import dataclass

from redscribe.v6.search.analysis import Analyzer
from redscribe.v6.search.types import (
    FIELD_BODY,
    FIELD_TAGS,
    MAX_QUERY_CLAUSES,
    MAX_QUERY_LENGTH,
    RESERVED_FIELDS,
    AndQuery,
    EmptyQuery,
    FieldQuery,
    NotQuery,
    OrQuery,
    PhraseQuery,
    PrefixQuery,
    QueryNode,
    TermQuery,
    normalize_field_name,
    walk_query,
)

TOKEN_WORD = "word"
TOKEN_PHRASE = "phrase"
TOKEN_LPAREN = "lparen"
TOKEN_RPAREN = "rparen"
TOKEN_AND = "and"
TOKEN_OR = "or"
TOKEN_NOT = "not"

_KEYWORDS: dict[str, str] = {
    "and": TOKEN_AND,
    "or": TOKEN_OR,
    "not": TOKEN_NOT,
}


class QueryError(ValueError):
    """Raised when query text cannot be parsed."""

    def __init__(self, message: str, position: int = 0) -> None:
        self.message = message
        self.position = position
        suffix = f" at {position}" if position else ""
        super().__init__(f"{message}{suffix}")


@dataclass(frozen=True, slots=True)
class QueryToken:
    """One lexical unit with its offset in the original query text."""

    kind: str
    text: str
    position: int

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"kind": self.kind, "text": self.text, "position": self.position}


def lex_query(text: str) -> tuple[QueryToken, ...]:
    """Split query text into words, phrases, parentheses and operators."""
    if not isinstance(text, str):
        raise QueryError("Query must be text")
    if len(text) > MAX_QUERY_LENGTH:
        raise QueryError(f"Query exceeds {MAX_QUERY_LENGTH} characters")
    tokens: list[QueryToken] = []
    position = 0
    length = len(text)
    while position < length:
        character = text[position]
        if character.isspace():
            position += 1
            continue
        if character == "(":
            tokens.append(QueryToken(TOKEN_LPAREN, character, position))
            position += 1
            continue
        if character == ")":
            tokens.append(QueryToken(TOKEN_RPAREN, character, position))
            position += 1
            continue
        if character == '"':
            closing = text.find('"', position + 1)
            if closing < 0:
                raise QueryError("Unterminated phrase", position)
            tokens.append(QueryToken(TOKEN_PHRASE, text[position + 1 : closing], position))
            position = closing + 1
            continue
        if text.startswith("&&", position):
            tokens.append(QueryToken(TOKEN_AND, "&&", position))
            position += 2
            continue
        if text.startswith("||", position):
            tokens.append(QueryToken(TOKEN_OR, "||", position))
            position += 2
            continue
        if character in "-!" and position + 1 < length and not text[position + 1].isspace():
            tokens.append(QueryToken(TOKEN_NOT, character, position))
            position += 1
            continue
        start = position
        while position < length and not text[position].isspace() and text[position] not in '()"':
            position += 1
        word = text[start:position]
        if word:
            tokens.append(QueryToken(_KEYWORDS.get(word.casefold(), TOKEN_WORD), word, start))
    return tuple(tokens)


class QueryParser:
    """Recursive-descent parser over a token stream."""

    def __init__(self, tokens: tuple[QueryToken, ...], analyzer: Analyzer) -> None:
        self._tokens = tokens
        self._analyzer = analyzer
        self._position = 0
        self._clauses = 0

    def parse(self) -> QueryNode:
        """Parse the whole stream into one query tree."""
        if not self._tokens:
            return EmptyQuery()
        node = self._parse_or()
        remaining = self._peek()
        if remaining is not None:
            raise QueryError(f"Unexpected token: {remaining.text}", remaining.position)
        return node

    def _peek(self) -> QueryToken | None:
        """Return the next token without consuming it."""
        if self._position >= len(self._tokens):
            return None
        return self._tokens[self._position]

    def _advance(self) -> QueryToken:
        """Consume and return the next token."""
        token = self._tokens[self._position]
        self._position += 1
        return token

    def _count_clause(self, position: int) -> None:
        """Enforce the clause budget."""
        self._clauses += 1
        if self._clauses > MAX_QUERY_CLAUSES:
            raise QueryError(f"Query exceeds {MAX_QUERY_CLAUSES} clauses", position)

    def _parse_or(self) -> QueryNode:
        """Parse a disjunction, flattening nested ``OR`` groups."""
        children: list[QueryNode] = [self._parse_and()]
        while (token := self._peek()) is not None and token.kind == TOKEN_OR:
            self._advance()
            children.append(self._parse_and())
        return _combine_or(tuple(children))

    def _parse_and(self) -> QueryNode:
        """Parse a conjunction with implicit adjacency."""
        children: list[QueryNode] = [self._parse_not()]
        while True:
            token = self._peek()
            if token is None or token.kind in (TOKEN_RPAREN, TOKEN_OR):
                break
            if token.kind == TOKEN_AND:
                self._advance()
                following = self._peek()
                if following is None or following.kind in (TOKEN_RPAREN, TOKEN_OR):
                    raise QueryError("Dangling AND operator", token.position)
            children.append(self._parse_not())
        return _combine_and(tuple(children))

    def _parse_not(self) -> QueryNode:
        """Parse a negation, which binds tighter than ``AND``."""
        token = self._peek()
        if token is not None and token.kind == TOKEN_NOT:
            self._advance()
            child = self._parse_not()
            self._count_clause(token.position)
            if isinstance(child, EmptyQuery):
                return child
            return NotQuery(child)
        return self._parse_primary()

    def _parse_primary(self) -> QueryNode:
        """Parse a group, phrase or word."""
        token = self._peek()
        if token is None:
            raise QueryError("Expected a term")
        if token.kind == TOKEN_LPAREN:
            self._advance()
            node = self._parse_or()
            closing = self._peek()
            if closing is None or closing.kind != TOKEN_RPAREN:
                raise QueryError("Missing closing parenthesis", token.position)
            self._advance()
            return node
        if token.kind == TOKEN_RPAREN:
            raise QueryError("Unexpected closing parenthesis", token.position)
        if token.kind == TOKEN_PHRASE:
            self._advance()
            self._count_clause(token.position)
            terms = self._analyzer.analyze_query(token.text)
            if not terms:
                return EmptyQuery()
            return PhraseQuery(terms=terms)
        if token.kind == TOKEN_WORD:
            self._advance()
            return self._parse_word(token)
        raise QueryError(f"Unexpected operator: {token.text}", token.position)

    def _parse_word(self, token: QueryToken) -> QueryNode:
        """Parse a word, honoring ``field:`` scopes and ``*`` prefixes."""
        text = token.text.strip()
        if not text:
            return EmptyQuery()
        if ":" not in text:
            return self._parse_fragment(text, token.position)
        field_name, _, remainder = text.partition(":")
        scope = _resolve_field(field_name, token.position)
        if remainder:
            return FieldQuery(
                field_name=scope,
                child=self._parse_fragment(remainder, token.position),
            )
        child = self._parse_primary()
        if isinstance(child, EmptyQuery):
            return child
        return FieldQuery(field_name=scope, child=child)

    def _parse_fragment(self, text: str, position: int) -> QueryNode:
        """Turn a bare fragment into a term, prefix or implicit conjunction."""
        self._count_clause(position)
        if text.endswith("*"):
            prefix = self._analyzer.prefix_of(text[:-1])
            if not prefix:
                return EmptyQuery()
            return PrefixQuery(prefix=prefix)
        terms = self._analyzer.analyze_query(text)
        if not terms:
            return EmptyQuery()
        if len(terms) == 1:
            return TermQuery(term=terms[0])
        return AndQuery(children=tuple(TermQuery(term=term) for term in terms))


def _resolve_field(raw: str, position: int) -> str:
    """Validate and normalize a field scope."""
    candidate = raw.strip().casefold()
    if not candidate:
        raise QueryError("Field scope cannot be blank", position)
    aliases = {"tag": FIELD_TAGS, "text": FIELD_BODY}
    if candidate in aliases:
        return aliases[candidate]
    if candidate in RESERVED_FIELDS:
        return candidate
    try:
        return normalize_field_name(candidate)
    except ValueError as error:
        raise QueryError(str(error), position) from error


def _combine_and(children: tuple[QueryNode, ...]) -> QueryNode:
    """Flatten and normalize a conjunction."""
    flattened: list[QueryNode] = []
    for child in children:
        if isinstance(child, EmptyQuery):
            continue
        if isinstance(child, AndQuery):
            flattened.extend(child.children)
        else:
            flattened.append(child)
    if not flattened:
        return EmptyQuery()
    if len(flattened) == 1:
        return flattened[0]
    return AndQuery(children=tuple(flattened))


def _combine_or(children: tuple[QueryNode, ...]) -> QueryNode:
    """Flatten and normalize a disjunction."""
    flattened: list[QueryNode] = []
    for child in children:
        if isinstance(child, EmptyQuery):
            continue
        if isinstance(child, OrQuery):
            flattened.extend(child.children)
        else:
            flattened.append(child)
    if not flattened:
        return EmptyQuery()
    if len(flattened) == 1:
        return flattened[0]
    return OrQuery(children=tuple(flattened))


def parse_query(text: str, analyzer: Analyzer | None = None) -> QueryNode:
    """Parse query text into an AST, raising :class:`QueryError` on failure."""
    engine = Analyzer() if analyzer is None else analyzer
    return QueryParser(lex_query(text), engine).parse()


def parse_query_safe(
    text: str,
    analyzer: Analyzer | None = None,
) -> tuple[QueryNode, str]:
    """Parse query text, returning an empty query plus an error message on failure."""
    try:
        return parse_query(text, analyzer), ""
    except QueryError as error:
        return EmptyQuery(), str(error)


def query_field_names(node: QueryNode) -> tuple[str, ...]:
    """Return every field scope referenced by a query in first-seen order."""
    found: list[str] = []
    for current in walk_query(node):
        if isinstance(current, FieldQuery):
            found.append(current.field_name)
    return tuple(dict.fromkeys(found))


def is_empty_query(node: QueryNode) -> bool:
    """Return whether a query is statically known to match nothing."""
    return isinstance(node, EmptyQuery)
