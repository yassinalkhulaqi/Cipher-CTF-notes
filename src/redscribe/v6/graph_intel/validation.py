"""Structured validation for graph documents, filters and layout options.

Every validator is deterministic and reports ``ValidationIssue`` values with a
stable code and dotted path instead of raising from deep helpers. Warning issues
carry a ``warning.`` code prefix so callers can distinguish advisory findings
(isolated nodes) from hard failures (dangling edges, duplicate identifiers).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from redscribe.v6.foundation.types import ApiError, ValidationIssue
from redscribe.v6.graph_intel.types import (
    MAX_EDGES,
    MAX_NODES,
    GraphDocument,
    GraphEdge,
    GraphFilter,
    GraphNode,
    LayoutOptions,
    NodeKind,
    Relation,
    summarize_issues,
)

CODE_INVALID_TYPE = "invalid_type"
CODE_INVALID_VALUE = "invalid_value"
CODE_INVALID_KIND = "invalid_kind"
CODE_INVALID_RELATION = "invalid_relation"
CODE_INVALID_ID = "invalid_id"
CODE_INVALID_WEIGHT = "invalid_weight"
CODE_MISSING_FIELD = "missing_field"
CODE_UNKNOWN_FIELD = "unknown_field"
CODE_TOO_MANY = "too_many"
CODE_TOO_LONG = "too_long"
CODE_DUPLICATE_NODE = "duplicate_node"
CODE_DUPLICATE_EDGE = "duplicate_edge"
CODE_DANGLING_SOURCE = "dangling_source"
CODE_DANGLING_TARGET = "dangling_target"
CODE_SELF_LOOP = "self_loop"
CODE_EMPTY_GRAPH = "empty_graph"
CODE_DISCONNECTED = "disconnected_graph"
CODE_CYCLIC = "cyclic_graph"

WARNING_PREFIX = "warning."
WARNING_ISOLATED = f"{WARNING_PREFIX}isolated_node"
WARNING_SELF_LOOP = f"{WARNING_PREFIX}self_loop"
WARNING_PARALLEL = f"{WARNING_PREFIX}parallel_edge"

SELF_LOOP_POLICIES: frozenset[str] = frozenset({"allow", "warn", "reject"})


@dataclass(frozen=True, slots=True)
class GraphValidationOptions:
    """Policy switches applied while validating a graph."""

    self_loop_policy: str = "warn"
    allow_isolated_nodes: bool = True
    require_connected: bool = False
    allow_empty: bool = True
    max_nodes: int = MAX_NODES
    max_edges: int = MAX_EDGES

    def __post_init__(self) -> None:
        if self.self_loop_policy not in SELF_LOOP_POLICIES:
            raise ValueError(f"Unknown self loop policy: {self.self_loop_policy}")
        if self.max_nodes < 0 or self.max_edges < 0:
            raise ValueError("Node and edge limits must be non-negative")

    @classmethod
    def strict(cls) -> GraphValidationOptions:
        """Return options that reject self loops and disconnected graphs."""
        return cls(
            self_loop_policy="reject",
            allow_isolated_nodes=False,
            require_connected=True,
            allow_empty=False,
        )

    @classmethod
    def permissive(cls) -> GraphValidationOptions:
        """Return options that allow every structurally valid graph."""
        return cls(self_loop_policy="allow")

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> GraphValidationOptions:
        """Build options from a decoded wire mapping."""
        defaults = cls()
        return cls(
            self_loop_policy=str(raw.get("self_loop_policy", defaults.self_loop_policy)),
            allow_isolated_nodes=bool(
                raw.get("allow_isolated_nodes", defaults.allow_isolated_nodes)
            ),
            require_connected=bool(raw.get("require_connected", defaults.require_connected)),
            allow_empty=bool(raw.get("allow_empty", defaults.allow_empty)),
            max_nodes=_int_option(raw.get("max_nodes"), defaults.max_nodes),
            max_edges=_int_option(raw.get("max_edges"), defaults.max_edges),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "self_loop_policy": self.self_loop_policy,
            "allow_isolated_nodes": self.allow_isolated_nodes,
            "require_connected": self.require_connected,
            "allow_empty": self.allow_empty,
            "max_nodes": self.max_nodes,
            "max_edges": self.max_edges,
        }


class GraphValidationReport:
    """An accumulator of validation issues with severity-aware views."""

    def __init__(self, issues: Iterable[ValidationIssue] = ()) -> None:
        self._issues: list[ValidationIssue] = list(issues)

    @classmethod
    def of(cls, issues: Iterable[ValidationIssue]) -> GraphValidationReport:
        """Build a report from a sequence of issues."""
        return cls(issues)

    @property
    def issues(self) -> tuple[ValidationIssue, ...]:
        """Return every recorded issue in insertion order."""
        return tuple(self._issues)

    @property
    def errors(self) -> tuple[ValidationIssue, ...]:
        """Return issues that are not advisory warnings."""
        return tuple(issue for issue in self._issues if not issue.code.startswith(WARNING_PREFIX))

    @property
    def warnings(self) -> tuple[ValidationIssue, ...]:
        """Return advisory issues."""
        return tuple(issue for issue in self._issues if issue.code.startswith(WARNING_PREFIX))

    @property
    def ok(self) -> bool:
        """Return whether no hard errors were recorded."""
        return not self.errors

    @property
    def clean(self) -> bool:
        """Return whether no issue of any severity was recorded."""
        return not self._issues

    @property
    def codes(self) -> tuple[str, ...]:
        """Return distinct issue codes in sorted order."""
        return tuple(sorted({issue.code for issue in self._issues}))

    def has_code(self, code: str) -> bool:
        """Return whether an issue with a code was recorded."""
        return any(issue.code == code for issue in self._issues)

    def count(self, code: str) -> int:
        """Return how many issues carry a code."""
        return sum(1 for issue in self._issues if issue.code == code)

    def add(self, issue: ValidationIssue) -> GraphValidationReport:
        """Append one issue and return this report."""
        self._issues.append(issue)
        return self

    def error(self, code: str, message: str, path: str = "") -> GraphValidationReport:
        """Append a hard error."""
        return self.add(ValidationIssue(code=code, message=message, path=path))

    def warning(self, code: str, message: str, path: str = "") -> GraphValidationReport:
        """Append an advisory warning, prefixing its code when needed."""
        resolved = code if code.startswith(WARNING_PREFIX) else f"{WARNING_PREFIX}{code}"
        return self.add(ValidationIssue(code=resolved, message=message, path=path))

    def extend(self, issues: Iterable[ValidationIssue]) -> GraphValidationReport:
        """Append several issues."""
        self._issues.extend(issues)
        return self

    def merge(self, other: GraphValidationReport) -> GraphValidationReport:
        """Append every issue from another report."""
        return self.extend(other.issues)

    def first(self) -> ValidationIssue | None:
        """Return the first issue, if any."""
        return self._issues[0] if self._issues else None

    def first_error(self) -> ValidationIssue | None:
        """Return the first hard error, if any."""
        errors = self.errors
        return errors[0] if errors else None

    def summary(self) -> str:
        """Return a compact one-line summary."""
        return summarize_issues(self._issues)

    def raise_if_invalid(self, graph_id: str = "") -> None:
        """Raise when hard errors were recorded."""
        if not self.ok:
            raise GraphValidationError(graph_id=graph_id, report=self)

    def as_error(self, code: str = "validation_failed") -> ApiError:
        """Convert the report into a structured API error."""
        first = self.first_error() or self.first()
        return ApiError(
            code=code,
            message=first.message if first is not None else "Validation failed",
            details={
                "issues": [issue.as_dict() for issue in self._issues],
                "errors": len(self.errors),
                "warnings": len(self.warnings),
            },
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "ok": self.ok,
            "clean": self.clean,
            "errors": len(self.errors),
            "warnings": len(self.warnings),
            "codes": list(self.codes),
            "issues": [issue.as_dict() for issue in self._issues],
        }


class GraphValidationError(ValueError):
    """Raised when a graph fails validation with structured issues."""

    def __init__(self, graph_id: str = "", report: GraphValidationReport | None = None) -> None:
        self.graph_id = graph_id
        self.report = report if report is not None else GraphValidationReport()
        first = self.report.first_error() or self.report.first()
        prefix = f"Invalid graph {graph_id}: " if graph_id else "Invalid graph: "
        super().__init__(prefix + (first.message if first is not None else "validation failed"))

    @property
    def issues(self) -> tuple[ValidationIssue, ...]:
        """Return the recorded issues."""
        return self.report.issues

    @property
    def codes(self) -> tuple[str, ...]:
        """Return the recorded issue codes."""
        return self.report.codes

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "graph_id": self.graph_id,
            "message": str(self),
            "report": self.report.as_dict(),
        }


def issue(code: str, message: str, path: str = "") -> ValidationIssue:
    """Build one validation issue."""
    return ValidationIssue(code=code, message=message, path=path)


def _int_option(value: object, fallback: int) -> int:
    """Parse an optional integer with a fallback for malformed input."""
    if isinstance(value, bool) or not isinstance(value, int):
        return fallback
    return value


def validate_graph(
    document: GraphDocument,
    options: GraphValidationOptions | None = None,
) -> GraphValidationReport:
    """Validate the referential integrity and policy of a graph document."""
    policy = options if options is not None else GraphValidationOptions()
    report = GraphValidationReport()
    if not document.nodes:
        if not policy.allow_empty:
            report.error(CODE_EMPTY_GRAPH, "Graph must contain at least one node", "nodes")
        for position, edge in enumerate(document.edges):
            report.error(
                CODE_DANGLING_SOURCE,
                f"Edge source does not exist: {edge.source}",
                f"edges[{position}].source",
            )
            report.error(
                CODE_DANGLING_TARGET,
                f"Edge target does not exist: {edge.target}",
                f"edges[{position}].target",
            )
        return report
    if len(document.nodes) > policy.max_nodes:
        report.error(
            CODE_TOO_MANY,
            f"Graph exceeds {policy.max_nodes} nodes",
            "nodes",
        )
    if len(document.edges) > policy.max_edges:
        report.error(
            CODE_TOO_MANY,
            f"Graph exceeds {policy.max_edges} edges",
            "edges",
        )
    for node_id in document.duplicate_node_ids():
        report.error(
            CODE_DUPLICATE_NODE,
            f"Duplicate node id: {node_id}",
            f"nodes[{node_id}]",
        )
    known = set(document.node_map)
    seen_edges: dict[tuple[str, str, str], int] = {}
    incident: dict[str, int] = dict.fromkeys(known, 0)
    for position, edge in enumerate(document.edges):
        path = f"edges[{position}]"
        if edge.source not in known:
            report.error(
                CODE_DANGLING_SOURCE,
                f"Edge source does not exist: {edge.source}",
                f"{path}.source",
            )
        else:
            incident[edge.source] = incident.get(edge.source, 0) + 1
        if edge.target not in known:
            report.error(
                CODE_DANGLING_TARGET,
                f"Edge target does not exist: {edge.target}",
                f"{path}.target",
            )
        else:
            incident[edge.target] = incident.get(edge.target, 0) + 1
        if edge.is_self_loop:
            if policy.self_loop_policy == "reject":
                report.error(
                    CODE_SELF_LOOP,
                    f"Self loop rejected by policy: {edge.source}",
                    path,
                )
            elif policy.self_loop_policy == "warn":
                report.warning(
                    WARNING_SELF_LOOP,
                    f"Self loop detected on {edge.source}",
                    path,
                )
        previous = seen_edges.get(edge.key)
        if previous is not None:
            report.error(
                CODE_DUPLICATE_EDGE,
                f"Duplicate edge {edge.source}->{edge.target} ({edge.relation.value})",
                path,
            )
        else:
            seen_edges[edge.key] = position
    for node_id in sorted(incident):
        if incident[node_id] == 0:
            if policy.allow_isolated_nodes:
                report.warning(
                    WARNING_ISOLATED,
                    f"Isolated node: {node_id}",
                    f"nodes[{node_id}]",
                )
            else:
                report.error(
                    CODE_INVALID_VALUE,
                    f"Isolated node not allowed: {node_id}",
                    f"nodes[{node_id}]",
                )
    if policy.require_connected and len(known) > 1:
        parent: dict[str, str] = {node_id: node_id for node_id in known}

        def find(node_id: str) -> str:
            root = node_id
            while parent[root] != root:
                root = parent[root]
            while parent[node_id] != root:
                parent[node_id], node_id = root, parent[node_id]
            return root

        for edge in document.edges:
            if edge.source in known and edge.target in known:
                left, right = find(edge.source), find(edge.target)
                if left != right:
                    parent[max(left, right)] = min(left, right)
        roots = {find(node_id) for node_id in known}
        if len(roots) > 1:
            report.error(
                CODE_DISCONNECTED,
                f"Graph has {len(roots)} disconnected components",
                "edges",
            )
    return report


def validate_graph_payload(
    raw: object,
    options: GraphValidationOptions | None = None,
) -> GraphValidationReport:
    """Validate an untrusted graph payload before constructing a document."""
    policy = options if options is not None else GraphValidationOptions()
    report = GraphValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Graph payload must be a mapping", "$")
    known = {"id", "title", "nodes", "edges", "tags", "revision"}
    for key in sorted(set(raw) - known):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown graph field: {key}", f"$.{key}")
    if "id" not in raw:
        report.error(CODE_MISSING_FIELD, "Missing field: id", "$.id")
    elif not isinstance(raw["id"], str):
        report.error(CODE_INVALID_TYPE, "Graph id must be text", "$.id")
    title = raw.get("title")
    if title is not None and not isinstance(title, str):
        report.error(CODE_INVALID_TYPE, "Graph title must be text", "$.title")
    revision = raw.get("revision")
    if revision is not None and (
        not isinstance(revision, int) or isinstance(revision, bool) or revision < 1
    ):
        report.error(CODE_INVALID_VALUE, "Graph revision must be a positive integer", "$.revision")
    for section in ("nodes", "edges", "tags"):
        value = raw.get(section, ())
        if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
            report.error(
                CODE_INVALID_TYPE,
                f"Graph {section} must be a sequence",
                f"$.{section}",
            )
    node_entries = raw.get("nodes", ())
    if isinstance(node_entries, Sequence) and not isinstance(node_entries, (str, bytes)):
        for position, entry in enumerate(node_entries):
            path = f"$.nodes[{position}]"
            if not isinstance(entry, Mapping):
                report.error(CODE_INVALID_TYPE, "Node must be a mapping", path)
                continue
            try:
                GraphNode.from_dict(entry)
            except ValueError as error:
                report.error(CODE_INVALID_VALUE, str(error), path)
    edge_entries = raw.get("edges", ())
    if isinstance(edge_entries, Sequence) and not isinstance(edge_entries, (str, bytes)):
        for position, entry in enumerate(edge_entries):
            path = f"$.edges[{position}]"
            if not isinstance(entry, Mapping):
                report.error(CODE_INVALID_TYPE, "Edge must be a mapping", path)
                continue
            try:
                GraphEdge.from_dict(entry)
            except ValueError as error:
                report.error(CODE_INVALID_VALUE, str(error), path)
    if report.ok:
        try:
            document = GraphDocument.from_dict(raw)
        except (TypeError, ValueError) as error:
            report.error(CODE_INVALID_VALUE, str(error), "$")
            return report
        report.merge(validate_graph(document, policy))
    return report


def ensure_valid(
    document: GraphDocument,
    options: GraphValidationOptions | None = None,
) -> GraphDocument:
    """Return the document unchanged when it passes, else raise."""
    report = validate_graph(document, options)
    report.raise_if_invalid(document.id)
    return document


def validate_filter_payload(raw: object, path: str = "filter") -> GraphValidationReport:
    """Validate an untrusted filter payload."""
    report = GraphValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Filter must be a mapping", path)
    known = {"kinds", "relations", "min_weight", "tags", "query"}
    for key in sorted(set(raw) - known):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown filter field: {key}", f"{path}.{key}")
    for section in ("kinds", "relations", "tags"):
        value = raw.get(section, ())
        if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
            report.error(
                CODE_INVALID_TYPE,
                f"Filter {section} must be a sequence",
                f"{path}.{section}",
            )
    kinds = raw.get("kinds", ())
    if isinstance(kinds, Sequence) and not isinstance(kinds, (str, bytes)):
        for position, entry in enumerate(kinds):
            try:
                NodeKind.parse(entry)
            except ValueError as error:
                report.error(CODE_INVALID_KIND, str(error), f"{path}.kinds[{position}]")
    relations = raw.get("relations", ())
    if isinstance(relations, Sequence) and not isinstance(relations, (str, bytes)):
        for position, entry in enumerate(relations):
            try:
                Relation.parse(entry)
            except ValueError as error:
                report.error(CODE_INVALID_RELATION, str(error), f"{path}.relations[{position}]")
    min_weight = raw.get("min_weight", 0.0)
    if isinstance(min_weight, bool) or not isinstance(min_weight, (int, float)):
        report.error(CODE_INVALID_WEIGHT, "min_weight must be numeric", f"{path}.min_weight")
    elif min_weight < 0 or min_weight != min_weight:
        report.error(
            CODE_INVALID_WEIGHT,
            "min_weight must be non-negative and finite",
            f"{path}.min_weight",
        )
    query = raw.get("query", "")
    if not isinstance(query, str):
        report.error(CODE_INVALID_TYPE, "Filter query must be text", f"{path}.query")
    if report.ok:
        try:
            GraphFilter.from_dict(raw)
        except ValueError as error:
            report.error(CODE_INVALID_VALUE, str(error), path)
    return report


def validate_layout_payload(raw: object, path: str = "options") -> GraphValidationReport:
    """Validate untrusted layout options."""
    report = GraphValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Layout options must be a mapping", path)
    known = {"direction", "node_width", "node_height", "gap_x", "gap_y", "margin"}
    for key in sorted(set(raw) - known):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown layout field: {key}", f"{path}.{key}")
    direction = raw.get("direction", "vertical")
    if direction not in {"vertical", "horizontal"}:
        report.error(
            CODE_INVALID_VALUE,
            f"Unknown layout direction: {direction}",
            f"{path}.direction",
        )
    for name in ("node_width", "node_height", "gap_x", "gap_y", "margin"):
        if name not in raw:
            continue
        value = raw[name]
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            report.error(
                CODE_INVALID_TYPE,
                f"Layout {name} must be a non-negative integer",
                f"{path}.{name}",
            )
    if report.ok:
        try:
            LayoutOptions.from_dict(raw)
        except ValueError as error:
            report.error(CODE_INVALID_VALUE, str(error), path)
    return report


def merge_reports(reports: Iterable[GraphValidationReport]) -> GraphValidationReport:
    """Merge several reports into one."""
    merged = GraphValidationReport()
    for report in reports:
        merged.merge(report)
    return merged


def issue_paths(issues: Iterable[ValidationIssue]) -> tuple[str, ...]:
    """Return the non-empty paths of issues in order."""
    return tuple(entry.path for entry in issues if entry.path)


def first_issue_code(issues: Iterable[ValidationIssue]) -> str:
    """Return the code of the first issue, if any."""
    for entry in issues:
        return entry.code
    return ""
