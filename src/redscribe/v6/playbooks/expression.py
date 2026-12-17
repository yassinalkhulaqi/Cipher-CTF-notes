"""A small, safe expression language for playbook conditions and templates.

The evaluator is intentionally tiny and total: it parses a closed grammar of
literals, variable names, comparisons, boolean operators, ``in`` membership and
three pure functions (``defined``, ``empty``, ``length``). There is no
attribute access, no indexing, no calls into the host language and no
``eval``-like behaviour - names only resolve against the supplied mapping.

Templates use ``{{ name }}`` placeholders and are validated before rendering so
a typo becomes a structured issue instead of a runtime surprise.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from redscribe.v6.foundation.types import ValidationIssue

MAX_EXPRESSION_LENGTH = 512
MAX_TEMPLATE_LENGTH = 2048
MAX_DEPTH = 24

FUNCTION_NAMES: frozenset[str] = frozenset({"defined", "empty", "length"})
COMPARISON_OPERATORS: frozenset[str] = frozenset({"==", "!=", "<", "<=", ">", ">=", "in"})
ADDITIVE_OPERATORS: frozenset[str] = frozenset({"+", "-"})
MULTIPLICATIVE_OPERATORS: frozenset[str] = frozenset({"*", "/"})

CODE_INVALID_EXPRESSION = "invalid_expression"
CODE_UNKNOWN_VARIABLE = "unknown_variable"
CODE_INVALID_TEMPLATE = "invalid_template"
CODE_UNKNOWN_TEMPLATE_REF = "unknown_template_ref"

_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_TEMPLATE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_-]*)\s*\}\}")
_KEYWORDS: frozenset[str] = frozenset({"and", "or", "not", "in", "true", "false", "null"})

_TOKEN_NAME = "name"
_TOKEN_NUMBER = "number"
_TOKEN_STRING = "string"
_TOKEN_OPERATOR = "operator"
_TOKEN_LPAREN = "lparen"
_TOKEN_RPAREN = "rparen"
_TOKEN_COMMA = "comma"
_TOKEN_EOF = "eof"


class ExpressionError(ValueError):
    """Raised when an expression cannot be parsed, evaluated or rendered."""

    def __init__(self, message: str, *, position: int = -1) -> None:
        self.position = position
        self.message = message
        suffix = f" at position {position}" if position >= 0 else ""
        super().__init__(f"{message}{suffix}")


@dataclass(frozen=True, slots=True)
class Token:
    """One lexical unit with its source position."""

    kind: str
    value: str
    position: int

    def is_keyword(self, keyword: str) -> bool:
        """Return whether the token is a specific keyword."""
        return self.kind == _TOKEN_NAME and self.value == keyword


@dataclass(frozen=True, slots=True)
class Literal:
    """A constant in the expression tree."""

    value: object


@dataclass(frozen=True, slots=True)
class Name:
    """A variable reference."""

    identifier: str


@dataclass(frozen=True, slots=True)
class Unary:
    """A prefix operator (``not`` or numeric negation)."""

    operator: str
    operand: ExpressionNode


@dataclass(frozen=True, slots=True)
class Binary:
    """An infix operator: boolean, comparison or arithmetic."""

    operator: str
    left: ExpressionNode
    right: ExpressionNode


@dataclass(frozen=True, slots=True)
class Call:
    """A call to one of the closed set of pure functions."""

    name: str
    arguments: tuple[ExpressionNode, ...] = ()


ExpressionNode = Literal | Name | Unary | Binary | Call


def tokenize(text: str) -> tuple[Token, ...]:
    """Split an expression into tokens, rejecting unknown characters."""
    if not isinstance(text, str):
        raise ExpressionError("Expression must be text")
    if len(text) > MAX_EXPRESSION_LENGTH:
        raise ExpressionError(f"Expression exceeds {MAX_EXPRESSION_LENGTH} characters")
    tokens: list[Token] = []
    index = 0
    while index < len(text):
        character = text[index]
        if character.isspace():
            index += 1
            continue
        if character in "()":
            kind = _TOKEN_LPAREN if character == "(" else _TOKEN_RPAREN
            tokens.append(Token(kind=kind, value=character, position=index))
            index += 1
            continue
        if character == ",":
            tokens.append(Token(kind=_TOKEN_COMMA, value=character, position=index))
            index += 1
            continue
        if character in "'\"":
            start = index
            value, index = _read_string(text, index)
            tokens.append(Token(kind=_TOKEN_STRING, value=value, position=start))
            continue
        two = text[index : index + 2]
        if two in {"==", "!=", "<=", ">="}:
            tokens.append(Token(kind=_TOKEN_OPERATOR, value=two, position=index))
            index += 2
            continue
        if character in "<>+-*/":
            tokens.append(Token(kind=_TOKEN_OPERATOR, value=character, position=index))
            index += 1
            continue
        number = _NUMBER.match(text, index)
        if number is not None:
            tokens.append(Token(kind=_TOKEN_NUMBER, value=number.group(0), position=index))
            index = number.end()
            continue
        name = _NAME.match(text, index)
        if name is not None:
            tokens.append(Token(kind=_TOKEN_NAME, value=name.group(0), position=index))
            index = name.end()
            continue
        raise ExpressionError(f"Unexpected character: {character!r}", position=index)
    tokens.append(Token(kind=_TOKEN_EOF, value="", position=len(text)))
    return tuple(tokens)


def _read_string(text: str, start: int) -> tuple[str, int]:
    """Read a quoted string starting at a quote character."""
    quote = text[start]
    index = start + 1
    chunks: list[str] = []
    while index < len(text):
        character = text[index]
        if character == "\\" and index + 1 < len(text):
            chunks.append(text[index + 1])
            index += 2
            continue
        if character == quote:
            return "".join(chunks), index + 1
        chunks.append(character)
        index += 1
    raise ExpressionError("Unterminated string literal", position=start)


class _Parser:
    """Recursive-descent parser over a token stream."""

    def __init__(self, tokens: tuple[Token, ...]) -> None:
        self.tokens = tokens
        self.index = 0
        self.depth = 0

    def current(self) -> Token:
        """Return the token at the cursor."""
        return self.tokens[self.index]

    def advance(self) -> Token:
        """Consume and return the token at the cursor."""
        token = self.current()
        if token.kind != _TOKEN_EOF:
            self.index += 1
        return token

    def expect(self, kind: str) -> Token:
        """Consume a token of a given kind or raise."""
        token = self.current()
        if token.kind != kind:
            raise ExpressionError(
                f"Expected {kind}, found {token.value!r}", position=token.position
            )
        return self.advance()

    def parse(self) -> ExpressionNode:
        """Parse a complete expression and require end of input."""
        if self.current().kind == _TOKEN_EOF:
            raise ExpressionError("Expression is empty")
        node = self.parse_or()
        trailing = self.current()
        if trailing.kind != _TOKEN_EOF:
            raise ExpressionError(
                f"Unexpected token: {trailing.value!r}", position=trailing.position
            )
        return node

    def _enter(self) -> None:
        """Guard against pathologically nested expressions."""
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise ExpressionError(f"Expression exceeds depth {MAX_DEPTH}")

    def _leave(self) -> None:
        self.depth -= 1

    def parse_or(self) -> ExpressionNode:
        """Parse a chain of ``or`` operands."""
        self._enter()
        node = self.parse_and()
        while self.current().is_keyword("or"):
            self.advance()
            node = Binary(operator="or", left=node, right=self.parse_and())
        self._leave()
        return node

    def parse_and(self) -> ExpressionNode:
        """Parse a chain of ``and`` operands."""
        node = self.parse_not()
        while self.current().is_keyword("and"):
            self.advance()
            node = Binary(operator="and", left=node, right=self.parse_not())
        return node

    def parse_not(self) -> ExpressionNode:
        """Parse a ``not`` prefix or a comparison."""
        if self.current().is_keyword("not"):
            self.advance()
            return Unary(operator="not", operand=self.parse_not())
        return self.parse_comparison()

    def parse_comparison(self) -> ExpressionNode:
        """Parse an optional comparison between additive expressions."""
        node = self.parse_additive()
        token = self.current()
        if token.kind == _TOKEN_OPERATOR and token.value in COMPARISON_OPERATORS:
            self.advance()
            node = Binary(operator=token.value, left=node, right=self.parse_additive())
        elif token.is_keyword("in"):
            self.advance()
            node = Binary(operator="in", left=node, right=self.parse_additive())
        return node

    def parse_additive(self) -> ExpressionNode:
        """Parse sums and differences."""
        node = self.parse_multiplicative()
        while self.current().kind == _TOKEN_OPERATOR and self.current().value in ADDITIVE_OPERATORS:
            operator = self.advance().value
            node = Binary(operator=operator, left=node, right=self.parse_multiplicative())
        return node

    def parse_multiplicative(self) -> ExpressionNode:
        """Parse products and quotients."""
        node = self.parse_unary()
        while (
            self.current().kind == _TOKEN_OPERATOR
            and self.current().value in MULTIPLICATIVE_OPERATORS
        ):
            operator = self.advance().value
            node = Binary(operator=operator, left=node, right=self.parse_unary())
        return node

    def parse_unary(self) -> ExpressionNode:
        """Parse numeric negation or a primary expression."""
        token = self.current()
        if token.kind == _TOKEN_OPERATOR and token.value == "-":
            self.advance()
            return Unary(operator="-", operand=self.parse_unary())
        return self.parse_primary()

    def parse_primary(self) -> ExpressionNode:
        """Parse a literal, a name, a call or a parenthesized expression."""
        token = self.current()
        if token.kind == _TOKEN_NUMBER:
            self.advance()
            value: object = float(token.value) if "." in token.value else int(token.value)
            return Literal(value=value)
        if token.kind == _TOKEN_STRING:
            self.advance()
            return Literal(value=token.value)
        if token.kind == _TOKEN_LPAREN:
            self.advance()
            node = self.parse_or()
            self.expect(_TOKEN_RPAREN)
            return node
        if token.kind == _TOKEN_NAME:
            self.advance()
            if token.value == "true":
                return Literal(value=True)
            if token.value == "false":
                return Literal(value=False)
            if token.value == "null":
                return Literal(value=None)
            if token.value in {"and", "or", "not", "in"}:
                raise ExpressionError(
                    f"Unexpected keyword: {token.value!r}",
                    position=token.position,
                )
            if self.current().kind == _TOKEN_LPAREN:
                return self.parse_call(token)
            return Name(identifier=token.value)
        raise ExpressionError(f"Unexpected token: {token.value!r}", position=token.position)

    def parse_call(self, name: Token) -> Call:
        """Parse a function call after its name token."""
        if name.value not in FUNCTION_NAMES:
            raise ExpressionError(f"Unknown function: {name.value}", position=name.position)
        self.expect(_TOKEN_LPAREN)
        arguments: list[ExpressionNode] = []
        if self.current().kind != _TOKEN_RPAREN:
            arguments.append(self.parse_or())
            while self.current().kind == _TOKEN_COMMA:
                self.advance()
                arguments.append(self.parse_or())
        self.expect(_TOKEN_RPAREN)
        return Call(name=name.value, arguments=tuple(arguments))


def parse_expression(text: str) -> ExpressionNode:
    """Parse an expression into an immutable tree."""
    return _Parser(tokenize(text)).parse()


def truthy(value: object) -> bool:
    """Return the boolean interpretation used by conditions."""
    if value is None or value is False:
        return False
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value != 0
    if isinstance(value, (str, bytes, Sequence, Mapping, set, frozenset, tuple)):
        return len(value) > 0
    return True


def _lookup(name: str, values: Mapping[str, object]) -> object:
    """Resolve a variable name or raise a positioned error."""
    if name not in values:
        raise ExpressionError(f"Unknown variable: {name}")
    return values[name]


def evaluate(node: ExpressionNode, values: Mapping[str, object]) -> object:
    """Evaluate a parsed expression against a variable mapping."""
    if isinstance(node, Literal):
        return node.value
    if isinstance(node, Name):
        return _lookup(node.identifier, values)
    if isinstance(node, Unary):
        operand = evaluate(node.operand, values)
        if node.operator == "not":
            return not truthy(operand)
        return -_number(operand, "negation")
    if isinstance(node, Call):
        return _call(node, values)
    if node.operator == "and":
        left = evaluate(node.left, values)
        return evaluate(node.right, values) if truthy(left) else left
    if node.operator == "or":
        left = evaluate(node.left, values)
        return left if truthy(left) else evaluate(node.right, values)
    left = evaluate(node.left, values)
    right = evaluate(node.right, values)
    if node.operator in {"+", "-", "*", "/"}:
        return _arithmetic(node.operator, left, right)
    if node.operator == "in":
        return _member(left, right)
    return _compare(node.operator, left, right)


def _call(node: Call, values: Mapping[str, object]) -> object:
    """Evaluate one of the closed set of pure functions."""
    if node.name == "defined":
        if len(node.arguments) != 1 or not isinstance(node.arguments[0], Name):
            raise ExpressionError("defined() takes one variable name")
        return node.arguments[0].identifier in values
    arguments = [evaluate(argument, values) for argument in node.arguments]
    if node.name == "empty":
        if len(arguments) != 1:
            raise ExpressionError("empty() takes one argument")
        return not truthy(arguments[0])
    if node.name == "length":
        if len(arguments) != 1:
            raise ExpressionError("length() takes one argument")
        value = arguments[0]
        if isinstance(value, (str, bytes, Sequence, Mapping, set, frozenset)):
            return len(value)
        raise ExpressionError("length() requires a sized value")
    raise ExpressionError(f"Unknown function: {node.name}")


def _number(value: object, context: str) -> float:
    """Coerce a numeric value, rejecting booleans and text."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ExpressionError(f"{context} requires a number, got {type(value).__name__}")
    return value


def _arithmetic(operator: str, left: object, right: object) -> object:
    """Apply an arithmetic operator with strict numeric operands."""
    first = _number(left, operator)
    second = _number(right, operator)
    if operator == "+":
        return first + second
    if operator == "-":
        return first - second
    if operator == "*":
        return first * second
    if second == 0:
        raise ExpressionError("Division by zero")
    return first / second


def _compare(operator: str, left: object, right: object) -> bool:
    """Apply an ordering or equality comparison."""
    if operator == "==":
        return left == right
    if operator == "!=":
        return left != right
    if isinstance(left, str) and isinstance(right, str):
        return _ordered(operator, left, right)
    if (
        isinstance(left, (int, float))
        and not isinstance(left, bool)
        and isinstance(right, (int, float))
        and not isinstance(right, bool)
    ):
        return _ordered(operator, left, right)
    raise ExpressionError(f"Cannot compare {type(left).__name__} and {type(right).__name__}")


def _ordered(operator: str, left: str | int | float, right: str | int | float) -> bool:
    """Apply one ordering operator to already-compatible operands."""
    if operator == "<":
        return bool(left < right)  # type: ignore[operator]
    if operator == "<=":
        return bool(left <= right)  # type: ignore[operator]
    if operator == ">":
        return bool(left > right)  # type: ignore[operator]
    return bool(left >= right)  # type: ignore[operator]


def _member(needle: object, haystack: object) -> bool:
    """Apply the ``in`` operator over text, mappings and sequences."""
    if isinstance(haystack, str):
        return isinstance(needle, str) and needle in haystack
    if isinstance(haystack, Mapping):
        return isinstance(needle, str) and needle in haystack
    if isinstance(haystack, (list, tuple, set, frozenset)):
        return needle in haystack
    raise ExpressionError(f"'in' requires a collection, got {type(haystack).__name__}")


def evaluate_condition(text: str, values: Mapping[str, object]) -> bool:
    """Parse and evaluate a condition, returning its truthiness."""
    return truthy(evaluate(parse_expression(text), values))


def expression_names(text: str) -> tuple[str, ...]:
    """Return variable names referenced by an expression in source order."""
    names: list[str] = []
    _collect_names(parse_expression(text), names)
    return tuple(dict.fromkeys(names))


def _collect_names(node: ExpressionNode, names: list[str]) -> None:
    """Walk a tree collecting variable references."""
    if isinstance(node, Name):
        names.append(node.identifier)
    elif isinstance(node, Unary):
        _collect_names(node.operand, names)
    elif isinstance(node, Binary):
        _collect_names(node.left, names)
        _collect_names(node.right, names)
    elif isinstance(node, Call):
        for argument in node.arguments:
            _collect_names(argument, names)


def validate_expression(
    text: object,
    known_names: Iterable[str] | None = None,
    *,
    path: str = "when",
) -> tuple[ValidationIssue, ...]:
    """Validate the syntax and variable references of an expression."""
    if not isinstance(text, str):
        return (ValidationIssue(CODE_INVALID_EXPRESSION, "Expression must be text", path),)
    if not text.strip():
        return ()
    try:
        names = expression_names(text)
    except ExpressionError as error:
        return (ValidationIssue(CODE_INVALID_EXPRESSION, str(error), path),)
    if known_names is None:
        return ()
    known = set(known_names)
    return tuple(
        ValidationIssue(
            CODE_UNKNOWN_VARIABLE,
            f"Unknown variable in expression: {name}",
            path,
        )
        for name in names
        if name not in known
    )


def template_refs(text: str) -> tuple[str, ...]:
    """Return template placeholder names in occurrence order, deduplicated."""
    if not isinstance(text, str):
        raise ExpressionError("Template must be text")
    return tuple(dict.fromkeys(match.group(1) for match in _TEMPLATE.finditer(text)))


def render_scalar(value: object) -> str:
    """Render a variable value inside a template."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, (list, tuple)):
        return ", ".join(render_scalar(entry) for entry in value)
    return str(value)


def interpolate(text: str, values: Mapping[str, object]) -> str:
    """Replace every ``{{ name }}`` placeholder with its rendered value."""
    if not isinstance(text, str):
        raise ExpressionError("Template must be text")
    if len(text) > MAX_TEMPLATE_LENGTH:
        raise ExpressionError(f"Template exceeds {MAX_TEMPLATE_LENGTH} characters")

    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in values:
            raise ExpressionError(f"Unknown template variable: {name}")
        return render_scalar(values[name])

    rendered = _TEMPLATE.sub(replace, text)
    if "{{" in rendered or "}}" in rendered:
        raise ExpressionError("Template contains an unbalanced placeholder")
    return rendered


def validate_template(
    text: object,
    known_names: Iterable[str] | None = None,
    *,
    path: str = "template",
) -> tuple[ValidationIssue, ...]:
    """Validate placeholder syntax and references of a template."""
    if not isinstance(text, str):
        return (ValidationIssue(CODE_INVALID_TEMPLATE, "Template must be text", path),)
    if len(text) > MAX_TEMPLATE_LENGTH:
        return (
            ValidationIssue(
                CODE_INVALID_TEMPLATE,
                f"Template exceeds {MAX_TEMPLATE_LENGTH} characters",
                path,
            ),
        )
    stripped = _TEMPLATE.sub("", text)
    if "{{" in stripped or "}}" in stripped:
        return (
            ValidationIssue(
                CODE_INVALID_TEMPLATE,
                "Template contains an unbalanced placeholder",
                path,
            ),
        )
    if known_names is None:
        return ()
    known = set(known_names)
    return tuple(
        ValidationIssue(
            CODE_UNKNOWN_TEMPLATE_REF,
            f"Unknown template variable: {name}",
            path,
        )
        for name in template_refs(text)
        if name not in known
    )


def interpolate_checked(
    text: str,
    values: Mapping[str, object],
) -> tuple[str, tuple[ValidationIssue, ...]]:
    """Render a template, returning issues instead of raising on failure."""
    issues = validate_template(text, values.keys())
    if issues:
        return "", issues
    try:
        return interpolate(text, values), ()
    except ExpressionError as error:
        return "", (ValidationIssue(CODE_INVALID_TEMPLATE, str(error), "template"),)


def describe_node(node: ExpressionNode) -> str:
    """Render a parsed tree back into a compact, deterministic form."""
    if isinstance(node, Literal):
        if isinstance(node.value, str):
            return f"'{node.value}'"
        if node.value is None:
            return "null"
        if isinstance(node.value, bool):
            return "true" if node.value else "false"
        return str(node.value)
    if isinstance(node, Name):
        return node.identifier
    if isinstance(node, Unary):
        return f"{node.operator} {describe_node(node.operand)}"
    if isinstance(node, Binary):
        return f"({describe_node(node.left)} {node.operator} {describe_node(node.right)})"
    arguments = ", ".join(describe_node(argument) for argument in node.arguments)
    return f"{node.name}({arguments})"
