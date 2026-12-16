"""Tokenizer and recursive-descent parser for the v6 query language.

The grammar is intentionally small and fully deterministic::

    expression  := or_expr
    or_expr     := and_expr ( OR and_expr )*
    and_expr    := not_expr ( AND not_expr )*
    not_expr    := NOT not_expr | primary
    primary     := "(" expression ")" | predicate
    predicate   := field ( comparison value | IN "(" value ( "," value )* ")" )
    comparison  := "=" | "!=" | "~" | ">" | "<" | ">=" | "<="
    value       := string | number | boolean | identifier

Every failure raises :class:`QueryParseError` carrying a stable code and the
character position of the offending span.
"""

from __future__ import annotations

from redscribe.v6.query_lang.types import (
    MAX_IN_VALUES,
    MAX_NESTING_DEPTH,
    MAX_QUERY_LENGTH,
    MAX_TERMS,
    PARSE_EMPTY,
    PARSE_EMPTY_MEMBERSHIP,
    PARSE_EXPECTED_FIELD,
    PARSE_EXPECTED_OPERATOR,
    PARSE_EXPECTED_VALUE,
    PARSE_INVALID_ESCAPE,
    PARSE_INVALID_NUMBER,
    PARSE_TOO_DEEP,
    PARSE_TOO_LONG,
    PARSE_TOO_MANY_TERMS,
    PARSE_TRAILING_INPUT,
    PARSE_UNBALANCED_PAREN,
    PARSE_UNEXPECTED_CHAR,
    PARSE_UNEXPECTED_TOKEN,
    PARSE_UNTERMINATED_STRING,
    BooleanOp,
    BooleanOperator,
    Comparison,
    ComparisonOperator,
    FieldValue,
    Membership,
    Node,
    Not,
    ParseError,
    ParseOutcome,
    Query,
    QueryParseError,
    Token,
    TokenKind,
    render_query,
)

_IDENT_START = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_")
_IDENT_PART = _IDENT_START | frozenset("0123456789.-")
_DIGITS = frozenset("0123456789")

_OPERATORS: tuple[str, ...] = ("!=", ">=", "<=", "=", "~", ">", "<")

_KEYWORDS: dict[str, TokenKind] = {
    "and": TokenKind.AND,
    "or": TokenKind.OR,
    "not": TokenKind.NOT,
    "in": TokenKind.IN,
    "true": TokenKind.BOOLEAN,
    "false": TokenKind.BOOLEAN,
}

_ESCAPES: dict[str, str] = {
    "\\": "\\",
    '"': '"',
    "'": "'",
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "0": "\0",
}


def _error(code: str, message: str, position: int, length: int = 1) -> QueryParseError:
    """Build a parse error exception."""
    return QueryParseError(ParseError(code=code, message=message, position=position, length=length))


class Tokenizer:
    """Stateful scanner turning a query string into positioned tokens."""

    def __init__(self, text: str) -> None:
        if not isinstance(text, str):
            raise ValueError("Query text must be a string")
        self.text = text
        self.position = 0
        self.tokens: list[Token] = []

    def tokenize(self) -> tuple[Token, ...]:
        """Scan the whole expression and append an EOF token."""
        while self.position < len(self.text):
            char = self.text[self.position]
            if char.isspace():
                self.position += 1
                continue
            if char in _IDENT_START:
                self._scan_word()
                continue
            if char in _DIGITS or (char == "-" and self._peek_digit(1)):
                self._scan_number()
                continue
            if char in ("'", '"'):
                self._scan_string(char)
                continue
            if char == "(":
                self._push(TokenKind.LPAREN, "(", position=self.position)
                self.position += 1
                continue
            if char == ")":
                self._push(TokenKind.RPAREN, ")", position=self.position)
                self.position += 1
                continue
            if char == ",":
                self._push(TokenKind.COMMA, ",", position=self.position)
                self.position += 1
                continue
            operator = self._match_operator()
            if operator is not None:
                self._push(TokenKind.OPERATOR, operator, position=self.position)
                self.position += len(operator)
                continue
            raise _error(
                PARSE_UNEXPECTED_CHAR,
                f"Unexpected character: {char!r}",
                self.position,
            )
        self.tokens.append(Token(kind=TokenKind.EOF, text="", position=len(self.text)))
        return tuple(self.tokens)

    def _peek_digit(self, offset: int) -> bool:
        """Return whether the character at an offset is a digit."""
        index = self.position + offset
        return index < len(self.text) and self.text[index] in _DIGITS

    def _push(
        self,
        kind: TokenKind,
        text: str,
        *,
        value: FieldValue | None = None,
        position: int,
    ) -> None:
        """Append one token."""
        self.tokens.append(Token(kind=kind, text=text, value=value, position=position))

    def _match_operator(self) -> str | None:
        """Return the longest operator starting at the cursor."""
        for operator in _OPERATORS:
            if self.text.startswith(operator, self.position):
                return operator
        return None

    def _scan_word(self) -> None:
        """Scan an identifier or a case-insensitive keyword."""
        start = self.position
        while self.position < len(self.text) and self.text[self.position] in _IDENT_PART:
            self.position += 1
        text = self.text[start : self.position]
        keyword = _KEYWORDS.get(text.casefold())
        if keyword is TokenKind.BOOLEAN:
            self._push(
                TokenKind.BOOLEAN,
                text,
                value=text.casefold() == "true",
                position=start,
            )
            return
        if keyword is not None:
            self._push(keyword, text, position=start)
            return
        self._push(TokenKind.IDENTIFIER, text, value=text, position=start)

    def _scan_number(self) -> None:
        """Scan an integer or decimal number."""
        start = self.position
        if self.text[self.position] == "-":
            self.position += 1
        while self.position < len(self.text) and self.text[self.position] in _DIGITS:
            self.position += 1
        if self.position < len(self.text) and self.text[self.position] == ".":
            if not self._peek_digit(1):
                raise _error(
                    PARSE_INVALID_NUMBER,
                    "Decimal point must be followed by a digit",
                    self.position,
                )
            self.position += 1
            while self.position < len(self.text) and self.text[self.position] in _DIGITS:
                self.position += 1
        text = self.text[start : self.position]
        value: FieldValue = float(text) if "." in text else int(text)
        self._push(TokenKind.NUMBER, text, value=value, position=start)

    def _scan_string(self, quote: str) -> None:
        """Scan a quoted string with backslash escapes."""
        start = self.position
        self.position += 1
        chunks: list[str] = []
        while self.position < len(self.text):
            char = self.text[self.position]
            if char == quote:
                self.position += 1
                raw = self.text[start : self.position]
                self._push(TokenKind.STRING, raw, value="".join(chunks), position=start)
                return
            if char == "\\":
                escape_at = self.position
                self.position += 1
                if self.position >= len(self.text):
                    break
                escaped = self.text[self.position]
                if escaped not in _ESCAPES:
                    raise _error(
                        PARSE_INVALID_ESCAPE,
                        f"Unsupported escape sequence: \\{escaped}",
                        escape_at,
                        length=2,
                    )
                chunks.append(_ESCAPES[escaped])
                self.position += 1
                continue
            chunks.append(char)
            self.position += 1
        raise _error(
            PARSE_UNTERMINATED_STRING,
            "Unterminated string literal",
            start,
            length=max(1, len(self.text) - start),
        )


def tokenize(text: str) -> tuple[Token, ...]:
    """Tokenize a query expression, raising on lexical errors."""
    if len(text) > MAX_QUERY_LENGTH:
        raise _error(
            PARSE_TOO_LONG,
            f"Query exceeds {MAX_QUERY_LENGTH} characters",
            0,
            length=len(text),
        )
    return Tokenizer(text).tokenize()


def scan(text: str) -> tuple[tuple[Token, ...], ParseError | None]:
    """Tokenize without raising, returning whatever was scanned plus the error."""
    try:
        return tokenize(text), None
    except QueryParseError as error:
        return (), error.error


class Parser:
    """Recursive-descent parser over a token stream."""

    def __init__(self, tokens: tuple[Token, ...], expression: str) -> None:
        if not tokens or tokens[-1].kind is not TokenKind.EOF:
            raise ValueError("Token stream must end with EOF")
        self.tokens = tokens
        self.expression = expression
        self.index = 0
        self.terms = 0
        self.depth = 0

    @property
    def current(self) -> Token:
        """Return the token at the cursor."""
        return self.tokens[self.index]

    def advance(self) -> Token:
        """Consume and return the current token."""
        token = self.current
        if token.kind is not TokenKind.EOF:
            self.index += 1
        return token

    def match(self, *kinds: TokenKind) -> Token | None:
        """Consume the current token when it has one of the given kinds."""
        if self.current.kind in kinds:
            return self.advance()
        return None

    def parse(self) -> Query:
        """Parse the token stream into a :class:`Query`."""
        if len(self.tokens) == 1:
            raise _error(PARSE_EMPTY, "Query cannot be empty", 0, length=0)
        root = self._parse_or()
        if self.current.kind is not TokenKind.EOF:
            raise _error(
                PARSE_TRAILING_INPUT,
                f"Unexpected token: {self.current.text!r}",
                self.current.position,
                length=max(1, len(self.current.text)),
            )
        return Query(expression=self.expression, root=root, term_count=self.terms)

    def _parse_or(self) -> Node:
        """Parse an OR chain."""
        operands = [self._parse_and()]
        while self.match(TokenKind.OR) is not None:
            operands.append(self._parse_and())
        return _combine(BooleanOperator.OR, operands)

    def _parse_and(self) -> Node:
        """Parse an AND chain."""
        operands = [self._parse_not()]
        while self.match(TokenKind.AND) is not None:
            operands.append(self._parse_not())
        return _combine(BooleanOperator.AND, operands)

    def _parse_not(self) -> Node:
        """Parse a negation or a primary expression."""
        token = self.match(TokenKind.NOT)
        if token is not None:
            operand = self._parse_not()
            return Not(operand=operand, position=token.position)
        return self._parse_primary()

    def _parse_primary(self) -> Node:
        """Parse a parenthesized group or a predicate."""
        opening = self.match(TokenKind.LPAREN)
        if opening is not None:
            self.depth += 1
            if self.depth > MAX_NESTING_DEPTH:
                raise _error(
                    PARSE_TOO_DEEP,
                    f"Query nests deeper than {MAX_NESTING_DEPTH} groups",
                    opening.position,
                )
            inner = self._parse_or()
            self.depth -= 1
            closing = self.match(TokenKind.RPAREN)
            if closing is None:
                raise _error(
                    PARSE_UNBALANCED_PAREN,
                    "Expected closing parenthesis",
                    self.current.position,
                    length=max(1, len(self.current.text)),
                )
            return inner
        return self._parse_predicate()

    def _parse_predicate(self) -> Node:
        """Parse ``field op value`` or ``field IN (...)``."""
        token = self.current
        if token.kind is not TokenKind.IDENTIFIER:
            raise _error(
                PARSE_EXPECTED_FIELD,
                "Expected a field name",
                token.position,
                length=max(1, len(token.text)),
            )
        self.advance()
        field_name = str(token.value if token.value is not None else token.text)
        operator_token = self.current
        if operator_token.kind is TokenKind.OPERATOR:
            self.advance()
            operator = ComparisonOperator.parse(operator_token.text)
            value = self._parse_value()
            self._count_term(operator_token.position)
            return Comparison(
                field=field_name,
                operator=operator,
                value=value,
                position=operator_token.position,
            )
        if operator_token.kind is TokenKind.IN:
            self.advance()
            values = self._parse_membership()
            self._count_term(operator_token.position)
            return Membership(field=field_name, values=values, position=operator_token.position)
        raise _error(
            PARSE_EXPECTED_OPERATOR,
            "Expected a comparison operator or IN",
            operator_token.position,
            length=max(1, len(operator_token.text)),
        )

    def _parse_membership(self) -> tuple[FieldValue, ...]:
        """Parse the parenthesized value list of an IN predicate."""
        opening = self.match(TokenKind.LPAREN)
        if opening is None:
            raise _error(
                PARSE_EXPECTED_VALUE,
                "Expected '(' after IN",
                self.current.position,
                length=max(1, len(self.current.text)),
            )
        if self.current.kind is TokenKind.RPAREN:
            raise _error(
                PARSE_EMPTY_MEMBERSHIP,
                "IN requires at least one value",
                self.current.position,
            )
        values = self._parse_value_list()
        if len(values) > MAX_IN_VALUES:
            raise _error(
                PARSE_TOO_MANY_TERMS,
                f"IN supports at most {MAX_IN_VALUES} values",
                opening.position,
            )
        return tuple(values)

    def _parse_value_list(self) -> list[FieldValue]:
        """Parse comma-separated values up to the closing parenthesis."""
        values: list[FieldValue] = [self._parse_value()]
        while self.match(TokenKind.COMMA) is not None:
            if self.current.kind is TokenKind.RPAREN:
                raise _error(
                    PARSE_EXPECTED_VALUE,
                    "Trailing comma in IN list",
                    self.current.position,
                )
            values.append(self._parse_value())
        if self.current.kind is not TokenKind.RPAREN:
            raise _error(
                PARSE_UNEXPECTED_TOKEN,
                "Expected ',' or ')' in IN list",
                self.current.position,
                length=max(1, len(self.current.text)),
            )
        self.advance()
        return values

    def _parse_value(self) -> FieldValue:
        """Parse a scalar literal or a bare identifier value."""
        token = self.current
        if token.kind in (
            TokenKind.STRING,
            TokenKind.NUMBER,
            TokenKind.BOOLEAN,
            TokenKind.IDENTIFIER,
        ):
            self.advance()
            if token.value is None:
                return token.text
            if isinstance(token.value, (str, bool, int, float)):
                return token.value
            raise _error(
                PARSE_EXPECTED_VALUE,
                "Expected a scalar value",
                token.position,
                length=max(1, len(token.text)),
            )
        raise _error(
            PARSE_EXPECTED_VALUE,
            "Expected a value",
            token.position,
            length=max(1, len(token.text)),
        )

    def _count_term(self, position: int) -> None:
        """Track the term budget."""
        self.terms += 1
        if self.terms > MAX_TERMS:
            raise _error(
                PARSE_TOO_MANY_TERMS,
                f"Query supports at most {MAX_TERMS} terms",
                position,
            )


def _combine(operator: BooleanOperator, operands: list[Node]) -> Node:
    """Fold a chain of operands into a flattened boolean node."""
    if len(operands) == 1:
        return operands[0]
    return BooleanOp(operator=operator, operands=tuple(operands))


def parse_query(text: str) -> Query:
    """Parse an expression into a typed query, raising on syntax errors."""
    if not isinstance(text, str):
        raise QueryParseError(
            ParseError(code=PARSE_EMPTY, message="Query text must be a string", position=0)
        )
    if len(text) > MAX_QUERY_LENGTH:
        raise _error(
            PARSE_TOO_LONG,
            f"Query exceeds {MAX_QUERY_LENGTH} characters",
            0,
            length=len(text),
        )
    tokens = tokenize(text)
    return Parser(tokens, text).parse()


def parse_expression(text: str) -> Node:
    """Parse an expression and return only its AST root."""
    return parse_query(text).root


def try_parse(text: str) -> ParseOutcome:
    """Parse without raising, capturing the structured error."""
    try:
        return ParseOutcome.success(parse_query(text))
    except QueryParseError as error:
        return ParseOutcome.failure(error.error)


def normalize_query(text: str) -> str:
    """Return the canonical rendering of an expression."""
    return render_query(parse_query(text).root)
