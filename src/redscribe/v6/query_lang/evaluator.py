"""Deterministic evaluator, facet aggregation and clustering.

Evaluation uses Kleene three-valued logic so a missing field behaves
consistently under negation::

    field = "x"      # missing field -> unknown (no match)
    field != "x"     # missing field -> unknown (no match)
    NOT field = "x"  # missing field -> unknown (no match)

Only a definite ``true`` counts as a match. Facets and clusters group by the
canonical text form of each scalar, so ``3``, ``3.0`` and ``"3"`` are grouped as
``3`` while ``true`` stays distinct from ``1``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from redscribe.v6.query_lang.types import (
    MAX_CLUSTER_SAMPLES,
    MAX_CLUSTERS,
    MAX_FACET_VALUES,
    BooleanOp,
    BooleanOperator,
    Cluster,
    ClusterReport,
    Comparison,
    ComparisonOperator,
    EvaluationResult,
    Facet,
    FacetValue,
    FieldValue,
    Match,
    Membership,
    Node,
    Not,
    Query,
    Record,
    RecordValue,
    Truth,
    format_scalar,
    is_field_name,
)


class QueryEvaluationError(ValueError):
    """Raised when a record cannot be evaluated by the query engine."""


def resolve_field(record: Record, field_name: str) -> tuple[bool, RecordValue]:
    """Resolve a field exactly first, then case-insensitively."""
    if field_name in record:
        return True, record[field_name]
    folded = field_name.casefold()
    for key, value in record.items():
        if not isinstance(key, str):
            raise QueryEvaluationError(f"Record keys must be strings: {key!r}")
        if key.casefold() == folded:
            return True, value
    return False, None


def _require_record_value(value: object, field_name: str) -> FieldValue | None:
    """Validate a record value as a scalar or null."""
    if value is None:
        return None
    if isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise QueryEvaluationError(f"Field {field_name!r} must be a finite number")
        return value
    raise QueryEvaluationError(
        f"Field {field_name!r} must be a string, number, boolean or null, "
        f"got {type(value).__name__}"
    )


def scalar_equal(actual: FieldValue, expected: FieldValue) -> bool:
    """Compare two scalars with strict boolean and numeric semantics."""
    if isinstance(actual, bool) or isinstance(expected, bool):
        return isinstance(actual, bool) and isinstance(expected, bool) and actual == expected
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        return float(actual) == float(expected)
    if isinstance(actual, str) and isinstance(expected, str):
        return actual == expected
    return False


def _contains(actual: FieldValue, expected: FieldValue) -> bool:
    """Case-insensitive substring test over canonical scalar text."""
    return format_scalar(expected).casefold() in format_scalar(actual).casefold()


def _ordered_number(left: float, right: float, operator: ComparisonOperator) -> Truth:
    """Apply an ordering operator to two numbers."""
    if operator is ComparisonOperator.GT:
        return Truth.of(left > right)
    if operator is ComparisonOperator.LT:
        return Truth.of(left < right)
    if operator is ComparisonOperator.GTE:
        return Truth.of(left >= right)
    return Truth.of(left <= right)


def _ordered_text(left: str, right: str, operator: ComparisonOperator) -> Truth:
    """Apply an ordering operator to two strings."""
    if operator is ComparisonOperator.GT:
        return Truth.of(left > right)
    if operator is ComparisonOperator.LT:
        return Truth.of(left < right)
    if operator is ComparisonOperator.GTE:
        return Truth.of(left >= right)
    return Truth.of(left <= right)


def _ordering(actual: FieldValue, expected: FieldValue, operator: ComparisonOperator) -> Truth:
    """Compare ordered scalars, returning FALSE for incomparable types."""
    if (
        isinstance(actual, (int, float))
        and not isinstance(actual, bool)
        and isinstance(expected, (int, float))
        and not isinstance(expected, bool)
    ):
        return _ordered_number(float(actual), float(expected), operator)
    if isinstance(actual, str) and isinstance(expected, str):
        return _ordered_text(actual, expected, operator)
    return Truth.FALSE


def compare(operator: ComparisonOperator, actual: FieldValue, expected: FieldValue) -> Truth:
    """Apply one comparison operator to two present scalar values."""
    resolved = ComparisonOperator.parse(operator)
    if resolved is ComparisonOperator.EQ:
        return Truth.of(scalar_equal(actual, expected))
    if resolved is ComparisonOperator.NE:
        return Truth.of(not scalar_equal(actual, expected))
    if resolved is ComparisonOperator.CONTAINS:
        return Truth.of(_contains(actual, expected))
    return _ordering(actual, expected, resolved)


def evaluate_node(node: Node, record: Record) -> Truth:
    """Evaluate an AST node over one record."""
    if isinstance(node, Comparison):
        present, raw = resolve_field(record, node.field)
        value = _require_record_value(raw, node.field)
        if not present or value is None:
            return Truth.UNKNOWN
        return compare(node.operator, value, node.value)
    if isinstance(node, Membership):
        present, raw = resolve_field(record, node.field)
        value = _require_record_value(raw, node.field)
        if not present or value is None:
            return Truth.UNKNOWN
        return Truth.of(any(scalar_equal(value, candidate) for candidate in node.values))
    if isinstance(node, Not):
        return evaluate_node(node.operand, record).negated()
    if isinstance(node, BooleanOp):
        if node.operator is BooleanOperator.AND:
            outcome = Truth.TRUE
            for operand in node.operands:
                outcome = outcome.conjoin(evaluate_node(operand, record))
                if outcome is Truth.FALSE:
                    return Truth.FALSE
            return outcome
        outcome = Truth.FALSE
        for operand in node.operands:
            outcome = outcome.disjoin(evaluate_node(operand, record))
            if outcome is Truth.TRUE:
                return Truth.TRUE
        return outcome
    raise QueryEvaluationError(f"Unsupported AST node: {type(node).__name__}")


def matches(node: Node, record: Record) -> bool:
    """Return whether a record definitely satisfies a node."""
    return evaluate_node(node, record).matched


def evaluate(query: Query, records: Iterable[Record]) -> EvaluationResult:
    """Evaluate a parsed query over an iterable of records."""
    if not isinstance(query, Query):
        raise QueryEvaluationError("evaluate requires a parsed Query")
    collected: list[Match] = []
    scanned = 0
    for index, record in enumerate(records):
        if not isinstance(record, Mapping):
            raise QueryEvaluationError(f"Record {index} must be a mapping")
        scanned += 1
        if matches(query.root, record):
            collected.append(Match(index=index, record=record))
    return EvaluationResult(
        expression=query.expression,
        normalized=query.normalized,
        scanned=scanned,
        matches=tuple(collected),
    )


def _normalize_fields(fields: Sequence[str], records: Sequence[Record]) -> tuple[str, ...]:
    """Resolve requested facet fields, defaulting to every observed field."""
    if not fields:
        observed: set[str] = set()
        for record in records:
            for key in record:
                if isinstance(key, str):
                    observed.add(key)
        return tuple(sorted(observed))
    resolved: list[str] = []
    seen: set[str] = set()
    for entry in fields:
        if not isinstance(entry, str) or not is_field_name(entry.strip()):
            raise QueryEvaluationError(f"Invalid facet field: {entry!r}")
        name = entry.strip()
        folded = name.casefold()
        if folded in seen:
            continue
        seen.add(folded)
        resolved.append(name)
    return tuple(resolved)


def _value_key(value: FieldValue) -> str:
    """Return the canonical grouping key for a scalar."""
    return format_scalar(value)


def facet_matches(
    matches: Sequence[Match],
    fields: Sequence[str] = (),
    *,
    limit: int = MAX_FACET_VALUES,
) -> tuple[Facet, ...]:
    """Aggregate per-field value counts over matching records."""
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise QueryEvaluationError("Facet limit must be a positive integer")
    records = [match.record for match in matches]
    resolved = _normalize_fields(fields, records)
    facets: list[Facet] = []
    for name in resolved:
        counts: dict[str, int] = {}
        missing = 0
        for record in records:
            present, raw = resolve_field(record, name)
            value = _require_record_value(raw, name)
            if not present or value is None:
                missing += 1
                continue
            key = _value_key(value)
            counts[key] = counts.get(key, 0) + 1
        ordered = [
            FacetValue(value=key, count=count)
            for key, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        ]
        facets.append(
            Facet(
                field=name,
                values=tuple(ordered[:limit]),
                missing=missing,
                distinct=len(counts),
                total=len(records),
            )
        )
    return tuple(facets)


def facet_records(
    records: Sequence[Record],
    fields: Sequence[str] = (),
    *,
    limit: int = MAX_FACET_VALUES,
) -> tuple[Facet, ...]:
    """Aggregate facets over plain records."""
    matches_in = tuple(Match(index=index, record=record) for index, record in enumerate(records))
    return facet_matches(matches_in, fields, limit=limit)


def cluster_matches(
    matches: Sequence[Match],
    field_name: str,
    *,
    max_clusters: int = MAX_CLUSTERS,
) -> ClusterReport:
    """Group matching records by one field value."""
    if not isinstance(field_name, str) or not is_field_name(field_name.strip()):
        raise QueryEvaluationError(f"Invalid cluster field: {field_name!r}")
    if not isinstance(max_clusters, int) or isinstance(max_clusters, bool) or max_clusters < 1:
        raise QueryEvaluationError("Cluster limit must be a positive integer")
    name = field_name.strip()
    groups: dict[str, list[int]] = {}
    missing = 0
    for match in matches:
        present, raw = resolve_field(match.record, name)
        value = _require_record_value(raw, name)
        if not present or value is None:
            missing += 1
            continue
        groups.setdefault(_value_key(value), []).append(match.index)
    clusters = [
        Cluster(key=key, count=len(indices), samples=tuple(indices[:MAX_CLUSTER_SAMPLES]))
        for key, indices in groups.items()
    ]
    ordered = tuple(sorted(clusters, key=lambda entry: (-entry.count, entry.key))[:max_clusters])
    return ClusterReport(
        field=name,
        clusters=ordered,
        missing=missing,
        distinct=len(groups),
        total=len(matches),
    )


def cluster_records(
    records: Sequence[Record],
    field_name: str,
    *,
    max_clusters: int = MAX_CLUSTERS,
) -> ClusterReport:
    """Group plain records by one field value."""
    matches_in = tuple(Match(index=index, record=record) for index, record in enumerate(records))
    return cluster_matches(matches_in, field_name, max_clusters=max_clusters)


@dataclass(frozen=True, slots=True)
class FieldProfile:
    """Observed shape of one record field across a data set."""

    field: str
    present: int
    missing: int
    distinct: int
    kinds: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "field": self.field,
            "present": self.present,
            "missing": self.missing,
            "distinct": self.distinct,
            "kinds": list(self.kinds),
        }


def _kind_name(value: FieldValue) -> str:
    """Return the wire name of a scalar's type."""
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    return "string"


def profile_records(
    records: Sequence[Record],
    fields: Sequence[str] = (),
) -> tuple[FieldProfile, ...]:
    """Summarize presence, cardinality and scalar kinds for fields."""
    resolved = _normalize_fields(fields, records)
    profiles: list[FieldProfile] = []
    for name in resolved:
        present = 0
        distinct: set[str] = set()
        kinds: set[str] = set()
        for record in records:
            found, raw = resolve_field(record, name)
            value = _require_record_value(raw, name)
            if not found or value is None:
                continue
            present += 1
            distinct.add(_value_key(value))
            kinds.add(_kind_name(value))
        profiles.append(
            FieldProfile(
                field=name,
                present=present,
                missing=len(records) - present,
                distinct=len(distinct),
                kinds=tuple(sorted(kinds)),
            )
        )
    return tuple(profiles)


def matching_field_values(matches: Sequence[Match], field_name: str) -> tuple[str, ...]:
    """Return sorted distinct canonical values of a field across matches."""
    values: set[str] = set()
    for match in matches:
        present, raw = resolve_field(match.record, field_name)
        value = _require_record_value(raw, field_name)
        if present and value is not None:
            values.add(_value_key(value))
    return tuple(sorted(values))
