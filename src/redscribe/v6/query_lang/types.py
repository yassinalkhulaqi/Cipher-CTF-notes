"""Immutable value types for the v6 structured query language.

The query language is a pure, data-only engine: expressions are tokenized and
parsed into a typed AST, evaluated against in-memory mapping records with
three-valued logic, and summarized as facets and clusters. Nothing in this
package performs I/O, imports modules, or uses wall-clock time; identifiers are
monotonic integers so snapshots are reproducible.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Generic, Protocol, TypeVar, runtime_checkable

T = TypeVar("T")

API_VERSION = "6.0"

MAX_QUERY_LENGTH = 500
MAX_TERMS = 64
MAX_IN_VALUES = 32
MAX_NESTING_DEPTH = 32
MAX_NAME_LENGTH = 80
MAX_SAVED_SEARCHES = 200
MAX_FACET_VALUES = 50
MAX_CLUSTERS = 100
MAX_CLUSTER_SAMPLES = 5
MAX_SUGGESTIONS = 20
MAX_HISTORY = 50
MAX_VOCABULARY_FIELDS = 64
MAX_VOCABULARY_VALUES = 500
MAX_RECORDS = 5000

FIELD_NAME_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")

FieldValue = str | int | float | bool
RecordValue = FieldValue | None
Record = Mapping[str, RecordValue]
TokenValue = FieldValue | None

PARSE_EMPTY = "empty_query"
PARSE_TOO_LONG = "query_too_long"
PARSE_UNEXPECTED_CHAR = "unexpected_character"
PARSE_UNTERMINATED_STRING = "unterminated_string"
PARSE_INVALID_ESCAPE = "invalid_escape"
PARSE_INVALID_NUMBER = "invalid_number"
PARSE_UNEXPECTED_TOKEN = "unexpected_token"
PARSE_EXPECTED_FIELD = "expected_field"
PARSE_EXPECTED_OPERATOR = "expected_operator"
PARSE_EXPECTED_VALUE = "expected_value"
PARSE_EMPTY_MEMBERSHIP = "empty_membership"
PARSE_UNBALANCED_PAREN = "unbalanced_parenthesis"
PARSE_TRAILING_INPUT = "trailing_input"
PARSE_TOO_MANY_TERMS = "too_many_terms"
PARSE_TOO_DEEP = "too_deep"
PARSE_INVALID_FIELD = "invalid_field"


def is_field_name(raw: object) -> bool:
    """Return whether a value is a syntactically valid field name."""
    return isinstance(raw, str) and FIELD_NAME_PATTERN.match(raw) is not None


def is_number(value: object) -> bool:
    """Return whether a value is a finite number, excluding booleans."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return isinstance(value, int) or math.isfinite(value)


def format_scalar(value: FieldValue) -> str:
    """Render a scalar deterministically for facet keys and text matching."""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if value.is_integer():
        return str(int(value))
    return repr(value)


def _require_scalar(value: object, label: str) -> FieldValue:
    """Validate a scalar field value and return it typed."""
    if isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError(f"{label} must be a finite number")
        return value
    raise ValueError(f"{label} must be a string, number or boolean")


@runtime_checkable
class _Renderable(Protocol):
    """Anything that knows how to describe itself as a JSON-safe mapping."""

    def as_dict(self) -> object: ...


def to_jsonable(value: object) -> object:
    """Convert enums, dataclasses and mappings into JSON-native values."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(item) for item in value]
    if isinstance(value, (set, frozenset)):
        rendered = [to_jsonable(item) for item in value]
        return sorted(rendered, key=lambda item: canonical_json(item))
    if isinstance(value, _Renderable):
        return to_jsonable(value.as_dict())
    return value


def canonical_json(value: object) -> str:
    """Serialize a value with sorted keys and compact separators."""
    return json.dumps(
        to_jsonable(value),
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def checksum(value: object) -> str:
    """Return a SHA-256 checksum of the canonical JSON form of a value."""
    import hashlib

    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


class TokenKind(str, Enum):
    """Lexical classes produced by the tokenizer."""

    IDENTIFIER = "identifier"
    STRING = "string"
    NUMBER = "number"
    BOOLEAN = "boolean"
    OPERATOR = "operator"
    AND = "and"
    OR = "or"
    NOT = "not"
    IN = "in"
    LPAREN = "lparen"
    RPAREN = "rparen"
    COMMA = "comma"
    EOF = "eof"

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class ComparisonOperator(str, Enum):
    """Binary comparison operators supported by predicates."""

    EQ = "="
    NE = "!="
    CONTAINS = "~"
    GT = ">"
    LT = "<"
    GTE = ">="
    LTE = "<="

    @classmethod
    def parse(cls, value: ComparisonOperator | str) -> ComparisonOperator:
        """Parse an operator from its wire symbol."""
        if isinstance(value, cls):
            return value
        text = value.strip()
        for member in cls:
            if member.value == text:
                return member
        raise ValueError(f"Unknown comparison operator: {value}")

    @property
    def is_equality(self) -> bool:
        """Return whether the operator is an equality check."""
        return self in (ComparisonOperator.EQ, ComparisonOperator.NE)

    @property
    def is_ordering(self) -> bool:
        """Return whether the operator orders values."""
        return self in (
            ComparisonOperator.GT,
            ComparisonOperator.LT,
            ComparisonOperator.GTE,
            ComparisonOperator.LTE,
        )

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class BooleanOperator(str, Enum):
    """Combinators joining two or more operands."""

    AND = "and"
    OR = "or"

    @classmethod
    def parse(cls, value: BooleanOperator | str) -> BooleanOperator:
        """Parse a combinator from text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown boolean operator: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class Truth(str, Enum):
    """Three-valued logic result used for missing-field semantics."""

    TRUE = "true"
    FALSE = "false"
    UNKNOWN = "unknown"

    @classmethod
    def of(cls, value: bool) -> Truth:
        """Lift a Python boolean into a definite truth value."""
        return cls.TRUE if value else cls.FALSE

    def negated(self) -> Truth:
        """Return the Kleene negation of this value."""
        if self is Truth.TRUE:
            return Truth.FALSE
        if self is Truth.FALSE:
            return Truth.TRUE
        return Truth.UNKNOWN

    def conjoin(self, other: Truth) -> Truth:
        """Return the Kleene conjunction with another value."""
        if self is Truth.FALSE or other is Truth.FALSE:
            return Truth.FALSE
        if self is Truth.TRUE and other is Truth.TRUE:
            return Truth.TRUE
        return Truth.UNKNOWN

    def disjoin(self, other: Truth) -> Truth:
        """Return the Kleene disjunction with another value."""
        if self is Truth.TRUE or other is Truth.TRUE:
            return Truth.TRUE
        if self is Truth.FALSE and other is Truth.FALSE:
            return Truth.FALSE
        return Truth.UNKNOWN

    @property
    def matched(self) -> bool:
        """Return whether the value counts as a match."""
        return self is Truth.TRUE

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


@dataclass(frozen=True, slots=True)
class Token:
    """One lexeme with its character position in the source expression."""

    kind: TokenKind
    text: str
    value: TokenValue = None
    position: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", TokenKind(self.kind))
        if not isinstance(self.text, str):
            raise ValueError("Token text must be a string")
        if not isinstance(self.position, int) or isinstance(self.position, bool):
            raise ValueError("Token position must be an integer")
        if self.position < 0:
            raise ValueError("Token position cannot be negative")
        if self.value is not None:
            _require_scalar(self.value, "Token value")

    @property
    def end(self) -> int:
        """Return the exclusive end offset of the lexeme."""
        return self.position + len(self.text)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "text": self.text,
            "value": self.value,
            "position": self.position,
        }


@dataclass(frozen=True, slots=True)
class ParseError:
    """A structured syntax error with a stable code and character position."""

    code: str
    message: str
    position: int = 0
    length: int = 1

    def __post_init__(self) -> None:
        if not self.code or not self.message:
            raise ValueError("Parse error code and message cannot be blank")
        if not isinstance(self.position, int) or self.position < 0:
            raise ValueError("Parse error position must be a non-negative integer")
        if not isinstance(self.length, int) or self.length < 0:
            raise ValueError("Parse error length must be a non-negative integer")

    @property
    def end(self) -> int:
        """Return the exclusive end offset of the offending span."""
        return self.position + self.length

    def as_issue(self, path: str = "query") -> QueryIssue:
        """Render the error as a validation issue."""
        return QueryIssue(
            code=self.code,
            message=self.message,
            path=path,
            position=self.position,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "code": self.code,
            "message": self.message,
            "position": self.position,
            "length": self.length,
        }


class QueryParseError(ValueError):
    """Raised when a query expression cannot be tokenized or parsed."""

    def __init__(self, error: ParseError) -> None:
        super().__init__(str(error.message))
        self.error = error

    @property
    def code(self) -> str:
        """Return the stable parse error code."""
        return self.error.code

    @property
    def position(self) -> int:
        """Return the offending character position."""
        return self.error.position

    def __str__(self) -> str:
        return f"{self.error.message} at position {self.error.position}"

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return self.error.as_dict()


@dataclass(frozen=True, slots=True)
class QueryIssue:
    """One deterministic validation finding for a query payload."""

    code: str
    message: str
    path: str = ""
    position: int = -1

    def __post_init__(self) -> None:
        if not self.code or not self.message:
            raise ValueError("Query issue code and message cannot be blank")
        if not isinstance(self.position, int) or isinstance(self.position, bool):
            raise ValueError("Query issue position must be an integer")

    def at(self, path: str) -> QueryIssue:
        """Return a copy anchored at another path."""
        return QueryIssue(
            code=self.code,
            message=self.message,
            path=path,
            position=self.position,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        payload: dict[str, object] = {
            "code": self.code,
            "message": self.message,
            "path": self.path,
        }
        if self.position >= 0:
            payload["position"] = self.position
        return payload


class QueryValidationError(ValueError):
    """Raised when a query payload fails structured validation."""

    def __init__(self, issues: Sequence[QueryIssue]) -> None:
        entries = tuple(issues)
        if not entries:
            raise ValueError("QueryValidationError requires at least one issue")
        super().__init__(entries[0].message)
        self.issues = entries

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "code": "validation_failed",
            "message": str(self),
            "issues": [issue.as_dict() for issue in self.issues],
        }


class Node:
    """Base class for typed AST nodes."""

    __slots__ = ()

    def children(self) -> tuple[Node, ...]:
        """Return direct child nodes."""
        return ()

    def walk(self) -> tuple[Node, ...]:
        """Return this node and every descendant in pre-order."""
        collected: list[Node] = [self]
        for child in self.children():
            collected.extend(child.walk())
        return tuple(collected)

    def fields(self) -> tuple[str, ...]:
        """Return the sorted, unique field names referenced by the tree."""
        names = {node.field for node in self.walk() if isinstance(node, (Comparison, Membership))}
        return tuple(sorted(names))

    def depth(self) -> int:
        """Return the maximum nesting depth of the tree."""
        child_depths = [child.depth() for child in self.children()]
        return 1 + (max(child_depths) if child_depths else 0)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        raise NotImplementedError


@dataclass(frozen=True, slots=True)
class Comparison(Node):
    """A field compared against one scalar value."""

    field: str
    operator: ComparisonOperator
    value: FieldValue
    position: int = 0

    def __post_init__(self) -> None:
        if not is_field_name(self.field):
            raise ValueError(f"Invalid field name: {self.field}")
        object.__setattr__(self, "operator", ComparisonOperator.parse(self.operator))
        object.__setattr__(self, "value", _require_scalar(self.value, "Comparison value"))
        if not isinstance(self.position, int) or self.position < 0:
            raise ValueError("Comparison position must be a non-negative integer")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": "comparison",
            "field": self.field,
            "operator": self.operator.value,
            "value": self.value,
            "position": self.position,
        }


@dataclass(frozen=True, slots=True)
class Membership(Node):
    """A field tested against a set of scalar values (``IN``)."""

    field: str
    values: tuple[FieldValue, ...]
    position: int = 0

    def __post_init__(self) -> None:
        if not is_field_name(self.field):
            raise ValueError(f"Invalid field name: {self.field}")
        frozen = tuple(_require_scalar(value, "Membership value") for value in self.values)
        if not frozen:
            raise ValueError("Membership requires at least one value")
        if len(frozen) > MAX_IN_VALUES:
            raise ValueError(f"Membership supports at most {MAX_IN_VALUES} values")
        object.__setattr__(self, "values", frozen)
        if not isinstance(self.position, int) or self.position < 0:
            raise ValueError("Membership position must be a non-negative integer")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": "membership",
            "field": self.field,
            "values": list(self.values),
            "position": self.position,
        }


@dataclass(frozen=True, slots=True)
class BooleanOp(Node):
    """An ``AND``/``OR`` node with flattened, ordered operands."""

    operator: BooleanOperator
    operands: tuple[Node, ...]

    def __post_init__(self) -> None:
        operator = BooleanOperator.parse(self.operator)
        object.__setattr__(self, "operator", operator)
        flattened: list[Node] = []
        for operand in self.operands:
            if not isinstance(operand, Node):
                raise ValueError("Boolean operands must be AST nodes")
            if isinstance(operand, BooleanOp) and operand.operator is operator:
                flattened.extend(operand.operands)
            else:
                flattened.append(operand)
        if len(flattened) < 2:
            raise ValueError("Boolean operation requires at least two operands")
        object.__setattr__(self, "operands", tuple(flattened))

    def children(self) -> tuple[Node, ...]:
        """Return the operand nodes."""
        return self.operands

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": "boolean",
            "operator": self.operator.value,
            "operands": [operand.as_dict() for operand in self.operands],
        }


@dataclass(frozen=True, slots=True)
class Not(Node):
    """A negation node."""

    operand: Node
    position: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.operand, Node):
            raise ValueError("Not operand must be an AST node")
        if not isinstance(self.position, int) or self.position < 0:
            raise ValueError("Not position must be a non-negative integer")

    def children(self) -> tuple[Node, ...]:
        """Return the negated node."""
        return (self.operand,)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": "not",
            "operand": self.operand.as_dict(),
            "position": self.position,
        }


@dataclass(frozen=True, slots=True)
class QueryStats:
    """Structural statistics about a parsed expression."""

    terms: int = 0
    comparisons: int = 0
    memberships: int = 0
    boolean_ops: int = 0
    negations: int = 0
    depth: int = 0
    fields: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "terms": self.terms,
            "comparisons": self.comparisons,
            "memberships": self.memberships,
            "boolean_ops": self.boolean_ops,
            "negations": self.negations,
            "depth": self.depth,
            "fields": list(self.fields),
        }


def query_stats(root: Node) -> QueryStats:
    """Compute structural statistics for an AST."""
    nodes = root.walk()
    return QueryStats(
        terms=sum(1 for node in nodes if isinstance(node, (Comparison, Membership))),
        comparisons=sum(1 for node in nodes if isinstance(node, Comparison)),
        memberships=sum(1 for node in nodes if isinstance(node, Membership)),
        boolean_ops=sum(1 for node in nodes if isinstance(node, BooleanOp)),
        negations=sum(1 for node in nodes if isinstance(node, Not)),
        depth=root.depth(),
        fields=root.fields(),
    )


@dataclass(frozen=True, slots=True)
class Query:
    """A parsed expression: source text, typed AST and term count."""

    expression: str
    root: Node
    term_count: int

    def __post_init__(self) -> None:
        if not isinstance(self.expression, str):
            raise ValueError("Query expression must be a string")
        if not isinstance(self.root, Node):
            raise ValueError("Query root must be an AST node")
        if not isinstance(self.term_count, int) or self.term_count < 1:
            raise ValueError("Query must contain at least one term")
        if self.term_count > MAX_TERMS:
            raise ValueError(f"Query supports at most {MAX_TERMS} terms")

    @property
    def normalized(self) -> str:
        """Return the canonical rendering of the AST."""
        return render_query(self.root)

    @property
    def fields(self) -> tuple[str, ...]:
        """Return the fields referenced by the query."""
        return self.root.fields()

    @property
    def stats(self) -> QueryStats:
        """Return structural statistics."""
        return query_stats(self.root)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "expression": self.expression,
            "normalized": self.normalized,
            "term_count": self.term_count,
            "fields": list(self.fields),
            "stats": self.stats.as_dict(),
            "ast": self.root.as_dict(),
        }


@dataclass(frozen=True, slots=True)
class ParseOutcome:
    """The result of a non-raising parse attempt."""

    query: Query | None = None
    error: ParseError | None = None

    def __post_init__(self) -> None:
        if (self.query is None) == (self.error is None):
            raise ValueError("Parse outcome requires exactly one of query or error")

    @property
    def ok(self) -> bool:
        """Return whether parsing succeeded."""
        return self.query is not None

    @classmethod
    def success(cls, query: Query) -> ParseOutcome:
        """Build a successful outcome."""
        return cls(query=query)

    @classmethod
    def failure(cls, error: ParseError) -> ParseOutcome:
        """Build a failed outcome."""
        return cls(error=error)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "ok": self.ok,
            "query": None if self.query is None else self.query.as_dict(),
            "error": None if self.error is None else self.error.as_dict(),
        }


@dataclass(frozen=True, slots=True)
class Match:
    """One record that satisfied a query, with its input index."""

    index: int
    record: Record

    def __post_init__(self) -> None:
        if not isinstance(self.index, int) or isinstance(self.index, bool) or self.index < 0:
            raise ValueError("Match index must be a non-negative integer")
        if not isinstance(self.record, Mapping):
            raise ValueError("Match record must be a mapping")
        object.__setattr__(self, "record", dict(self.record))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"index": self.index, "record": dict(self.record)}


@dataclass(frozen=True, slots=True)
class EvaluationResult:
    """Deterministic outcome of evaluating a query over records."""

    expression: str
    normalized: str
    scanned: int
    matches: tuple[Match, ...]

    def __post_init__(self) -> None:
        if self.scanned < 0:
            raise ValueError("Scanned count cannot be negative")
        matches = tuple(self.matches)
        if len(matches) > self.scanned:
            raise ValueError("Match count cannot exceed the scanned count")
        indices = [match.index for match in matches]
        if indices != sorted(set(indices)):
            raise ValueError("Match indices must be unique and ascending")
        object.__setattr__(self, "matches", matches)

    @property
    def total(self) -> int:
        """Return the number of matching records."""
        return len(self.matches)

    @property
    def rejected(self) -> int:
        """Return the number of non-matching records."""
        return self.scanned - self.total

    def records(self) -> tuple[Record, ...]:
        """Return the matched records without their indices."""
        return tuple(match.record for match in self.matches)

    def page(self, page: int, per_page: int) -> EvaluationResult:
        """Return a page of matches while keeping the scanned count."""
        window, _ = paginate(self.matches, page=page, per_page=per_page)
        return EvaluationResult(
            expression=self.expression,
            normalized=self.normalized,
            scanned=self.scanned,
            matches=window,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "expression": self.expression,
            "normalized": self.normalized,
            "scanned": self.scanned,
            "total": self.total,
            "rejected": self.rejected,
            "matches": [match.as_dict() for match in self.matches],
        }


@dataclass(frozen=True, slots=True)
class FacetValue:
    """One distinct field value with its occurrence count."""

    value: str
    count: int

    def __post_init__(self) -> None:
        if not isinstance(self.value, str):
            raise ValueError("Facet value must be a string")
        if not isinstance(self.count, int) or isinstance(self.count, bool) or self.count < 1:
            raise ValueError("Facet count must be a positive integer")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"value": self.value, "count": self.count}


@dataclass(frozen=True, slots=True)
class Facet:
    """Aggregated value counts for one field.

    ``values`` is deterministically ordered and may be truncated; ``distinct``
    and ``total`` always describe the full aggregation.
    """

    field: str
    values: tuple[FacetValue, ...] = ()
    missing: int = 0
    distinct: int = 0
    total: int = 0

    def __post_init__(self) -> None:
        if not is_field_name(self.field):
            raise ValueError(f"Invalid facet field: {self.field}")
        values = tuple(self.values)
        if any(not isinstance(entry, FacetValue) for entry in values):
            raise ValueError("Facet values must be FacetValue entries")
        ordered = tuple(sorted(values, key=lambda entry: (-entry.count, entry.value)))
        object.__setattr__(self, "values", ordered)
        if self.missing < 0:
            raise ValueError("Facet missing count cannot be negative")
        if self.distinct == 0:
            object.__setattr__(self, "distinct", len(ordered))
        elif self.distinct < len(ordered):
            raise ValueError("Facet distinct count cannot be smaller than the shown values")
        covered = sum(entry.count for entry in ordered) + self.missing
        if self.total == 0:
            object.__setattr__(self, "total", covered)
        elif self.total < covered:
            raise ValueError("Facet total cannot be smaller than the shown coverage")

    def top(self, limit: int = 5) -> tuple[FacetValue, ...]:
        """Return the highest-count values."""
        return self.values[: max(0, limit)]

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "field": self.field,
            "values": [entry.as_dict() for entry in self.values],
            "missing": self.missing,
            "distinct": self.distinct,
            "total": self.total,
        }


@dataclass(frozen=True, slots=True)
class Cluster:
    """A group of matching records sharing one field value."""

    key: str
    count: int
    samples: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.key, str):
            raise ValueError("Cluster key must be a string")
        if not isinstance(self.count, int) or isinstance(self.count, bool) or self.count < 1:
            raise ValueError("Cluster count must be a positive integer")
        unique: list[int] = []
        for sample in self.samples:
            if not isinstance(sample, int) or isinstance(sample, bool) or sample < 0:
                raise ValueError("Cluster samples must be non-negative integers")
            if sample not in unique:
                unique.append(sample)
        object.__setattr__(self, "samples", tuple(unique[:MAX_CLUSTER_SAMPLES]))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"key": self.key, "count": self.count, "samples": list(self.samples)}


@dataclass(frozen=True, slots=True)
class ClusterReport:
    """Deterministically ordered clusters for one field."""

    field: str
    clusters: tuple[Cluster, ...] = ()
    missing: int = 0
    distinct: int = 0
    total: int = 0

    def __post_init__(self) -> None:
        if not is_field_name(self.field):
            raise ValueError(f"Invalid cluster field: {self.field}")
        clusters = tuple(self.clusters)
        if any(not isinstance(entry, Cluster) for entry in clusters):
            raise ValueError("Cluster report entries must be Cluster values")
        ordered = tuple(sorted(clusters, key=lambda entry: (-entry.count, entry.key)))
        object.__setattr__(self, "clusters", ordered)
        if self.missing < 0:
            raise ValueError("Cluster missing count cannot be negative")
        if self.distinct == 0:
            object.__setattr__(self, "distinct", len(ordered))
        elif self.distinct < len(ordered):
            raise ValueError("Cluster distinct count cannot be smaller than the shown clusters")
        covered = sum(entry.count for entry in ordered) + self.missing
        if self.total == 0:
            object.__setattr__(self, "total", covered)
        elif self.total < covered:
            raise ValueError("Cluster total cannot be smaller than the shown coverage")

    def top(self, limit: int = 5) -> tuple[Cluster, ...]:
        """Return the largest clusters."""
        return self.clusters[: max(0, limit)]

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "field": self.field,
            "clusters": [entry.as_dict() for entry in self.clusters],
            "missing": self.missing,
            "distinct": self.distinct,
            "total": self.total,
        }


@dataclass(frozen=True, slots=True)
class QueryExecution:
    """A full run: evaluation plus optional facets and clusters."""

    result: EvaluationResult
    facets: tuple[Facet, ...] = ()
    clusters: ClusterReport | None = None

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "result": self.result.as_dict(),
            "facets": [facet.as_dict() for facet in self.facets],
            "clusters": None if self.clusters is None else self.clusters.as_dict(),
        }


@dataclass(frozen=True, slots=True)
class SavedSearch:
    """A named, validated query that can be pinned or replayed."""

    id: int
    name: str
    query: str
    pinned: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.id, int) or isinstance(self.id, bool) or self.id < 1:
            raise ValueError("Saved search id must be a positive integer")
        if not isinstance(self.name, str):
            raise ValueError("Saved search name must be a string")
        name = self.name.strip()
        if not name or len(name) > MAX_NAME_LENGTH:
            raise ValueError(f"Saved search name must be 1-{MAX_NAME_LENGTH} characters")
        object.__setattr__(self, "name", name)
        if not isinstance(self.query, str):
            raise ValueError("Saved search query must be a string")
        query = self.query.strip()
        if not query or len(query) > MAX_QUERY_LENGTH:
            raise ValueError(f"Saved search query must be 1-{MAX_QUERY_LENGTH} characters")
        object.__setattr__(self, "query", query)
        if not isinstance(self.pinned, bool):
            raise ValueError("Saved search pinned flag must be a boolean")

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> SavedSearch:
        """Build a saved search from a decoded payload."""
        if not isinstance(raw, Mapping):
            raise ValueError("Saved search payload must be a mapping")
        raw_id = raw.get("id")
        if not isinstance(raw_id, int) or isinstance(raw_id, bool):
            raise ValueError("Saved search id must be an integer")
        return cls(
            id=raw_id,
            name=str(raw.get("name", "")),
            query=str(raw.get("query", "")),
            pinned=bool(raw.get("pinned", False)),
        )

    def renamed(self, name: str) -> SavedSearch:
        """Return a copy with a new name."""
        return SavedSearch(id=self.id, name=name, query=self.query, pinned=self.pinned)

    def with_query(self, query: str) -> SavedSearch:
        """Return a copy with a new query text."""
        return SavedSearch(id=self.id, name=self.name, query=query, pinned=self.pinned)

    def with_pinned(self, pinned: bool) -> SavedSearch:
        """Return a copy with a new pinned flag."""
        return SavedSearch(id=self.id, name=self.name, query=self.query, pinned=pinned)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "name": self.name,
            "query": self.query,
            "pinned": self.pinned,
        }


class SuggestionKind(str, Enum):
    """What a suggestion inserts into the query bar."""

    FIELD = "field"
    VALUE = "value"

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


@dataclass(frozen=True, slots=True)
class Suggestion:
    """One completion candidate derived from a field vocabulary."""

    field: str
    kind: SuggestionKind = SuggestionKind.FIELD
    value: str | None = None
    score: int = 0

    def __post_init__(self) -> None:
        if not is_field_name(self.field):
            raise ValueError(f"Invalid suggestion field: {self.field}")
        object.__setattr__(self, "kind", SuggestionKind(self.kind))
        if not isinstance(self.score, int) or isinstance(self.score, bool) or self.score < 0:
            raise ValueError("Suggestion score must be a non-negative integer")
        if self.kind is SuggestionKind.FIELD:
            if self.value is not None:
                raise ValueError("Field suggestions cannot carry a value")
        elif not isinstance(self.value, str) or not self.value:
            raise ValueError("Value suggestions require a non-empty value")

    @property
    def label(self) -> str:
        """Return the display label."""
        if self.value is None:
            return self.field
        return f"{self.field}: {self.value}"

    @property
    def insert_text(self) -> str:
        """Return the text that should replace the current prefix."""
        if self.value is None:
            return self.field
        return f'{self.field} = "{self.value}"'

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "field": self.field,
            "kind": self.kind.value,
            "value": self.value,
            "label": self.label,
            "insert_text": self.insert_text,
            "score": self.score,
        }


@dataclass(frozen=True, slots=True)
class FieldVocabulary:
    """Known fields and their candidate values for suggestions."""

    fields: Mapping[str, tuple[str, ...]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.fields, Mapping):
            raise ValueError("Vocabulary fields must be a mapping")
        normalized: dict[str, tuple[str, ...]] = {}
        for raw_field, raw_values in self.fields.items():
            name = str(raw_field).strip()
            if not is_field_name(name):
                raise ValueError(f"Invalid vocabulary field: {raw_field}")
            entries: object = raw_values
            if isinstance(entries, (str, bytes)) or not isinstance(entries, Sequence):
                raise ValueError("Vocabulary values must be a sequence")
            seen: dict[str, None] = {}
            for value in entries:
                if not isinstance(value, str) or not value.strip():
                    raise ValueError("Vocabulary values must be non-empty strings")
                seen.setdefault(value.strip(), None)
            normalized[name] = tuple(sorted(seen, key=lambda item: (item.casefold(), item)))
        object.__setattr__(self, "fields", normalized)

    def field_names(self) -> tuple[str, ...]:
        """Return known field names in sorted order."""
        return tuple(sorted(self.fields))

    def values_for(self, field_name: str) -> tuple[str, ...]:
        """Return candidate values for a field, case-insensitively."""
        folded = field_name.strip().casefold()
        for name, values in self.fields.items():
            if name.casefold() == folded:
                return values
        return ()

    def with_values(self, field_name: str, values: Iterable[str]) -> FieldVocabulary:
        """Return a copy with one field's values replaced."""
        merged = dict(self.fields)
        merged[field_name] = tuple(values)
        return FieldVocabulary(fields=merged)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"fields": {name: list(values) for name, values in self.fields.items()}}


@dataclass(frozen=True, slots=True)
class ApiMeta:
    """Metadata attached to every query API envelope."""

    request_id: str = ""
    version: str = API_VERSION
    page: int = 1
    per_page: int = 50
    total: int = 0
    etag: str = ""

    def __post_init__(self) -> None:
        if self.page < 1 or self.per_page < 1:
            raise ValueError("Page and per_page must be positive")
        if self.total < 0:
            raise ValueError("Total cannot be negative")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "request_id": self.request_id,
            "version": self.version,
            "page": self.page,
            "per_page": self.per_page,
            "total": self.total,
            "etag": self.etag,
        }


@dataclass(frozen=True, slots=True)
class ApiEnvelope(Generic[T]):
    """A success envelope carrying typed data and metadata."""

    data: T
    meta: ApiMeta = field(default_factory=ApiMeta)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"data": to_jsonable(self.data), "meta": self.meta.as_dict()}


@dataclass(frozen=True, slots=True)
class ApiErrorBody:
    """A structured error payload returned by failed routes."""

    code: str
    message: str
    details: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.code or not self.message:
            raise ValueError("Error code and message cannot be blank")
        object.__setattr__(self, "details", dict(self.details))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "code": self.code,
            "message": self.message,
            "details": dict(self.details),
        }


@dataclass(frozen=True, slots=True)
class ApiReply:
    """A status code paired with an envelope body."""

    status: int
    body: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.status, int) or not 100 <= self.status <= 599:
            raise ValueError(f"Invalid HTTP status: {self.status}")
        if not isinstance(self.body, Mapping):
            raise ValueError("Reply body must be a mapping")
        object.__setattr__(self, "body", dict(self.body))

    @property
    def ok(self) -> bool:
        """Return whether the reply indicates success."""
        return 200 <= self.status < 300

    @property
    def request_id(self) -> str:
        """Return the request id from the envelope metadata."""
        meta = self.body.get("meta")
        if isinstance(meta, Mapping):
            return str(meta.get("request_id", ""))
        return ""

    @property
    def etag(self) -> str:
        """Return the entity tag from the envelope metadata."""
        meta = self.body.get("meta")
        if isinstance(meta, Mapping):
            return str(meta.get("etag", ""))
        return ""

    def data(self) -> object:
        """Return the success payload, or ``None`` for an error reply."""
        return self.body.get("data") if self.ok else None

    def error(self) -> dict[str, object]:
        """Return the error payload, or an empty mapping for a success reply."""
        value = self.body.get("error")
        return dict(value) if isinstance(value, Mapping) else {}

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"status": self.status, "body": dict(self.body)}


def paginate(
    items: Sequence[T],
    *,
    page: int = 1,
    per_page: int = 50,
) -> tuple[tuple[T, ...], int]:
    """Return one page of a sequence and the total item count."""
    if not isinstance(page, int) or isinstance(page, bool) or page < 1:
        raise ValueError("Page must be a positive integer")
    if not isinstance(per_page, int) or isinstance(per_page, bool) or per_page < 1:
        raise ValueError("per_page must be a positive integer")
    total = len(items)
    start = (page - 1) * per_page
    return tuple(items[start : start + per_page]), total


def _quote_string(value: str) -> str:
    """Quote and escape a string for canonical query rendering."""
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def _render_value(value: FieldValue) -> str:
    """Render a scalar value in canonical query syntax."""
    if isinstance(value, str):
        return _quote_string(value)
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    return format_scalar(value)


def render_query(node: Node, *, parent: BooleanOperator | None = None) -> str:
    """Render an AST into canonical query text.

    Parentheses are inserted only where precedence requires them, so the
    output is stable for snapshots and saved-search deduplication.
    """
    if isinstance(node, Comparison):
        return f"{node.field} {node.operator.value} {_render_value(node.value)}"
    if isinstance(node, Membership):
        rendered = ", ".join(_render_value(value) for value in node.values)
        return f"{node.field} IN ({rendered})"
    if isinstance(node, Not):
        inner = render_query(node.operand, parent=None)
        if isinstance(node.operand, (BooleanOp, Not)):
            inner = f"({inner})"
        return f"NOT {inner}"
    if isinstance(node, BooleanOp):
        keyword = node.operator.value.upper()
        parts: list[str] = []
        for operand in node.operands:
            parts.append(render_query(operand, parent=node.operator))
        rendered = f" {keyword} ".join(parts)
        needs_group = (
            parent is not None
            and parent is not node.operator
            and node.operator is BooleanOperator.OR
        )
        if needs_group:
            return f"({rendered})"
        return rendered
    raise ValueError(f"Unsupported AST node: {type(node).__name__}")
