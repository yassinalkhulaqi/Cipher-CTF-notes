"""Tests for structured graph validation."""

from __future__ import annotations

import pytest

from redscribe.v6.graph_intel.types import (
    GraphDocument,
    GraphEdge,
    GraphNode,
)
from redscribe.v6.graph_intel.validation import (
    CODE_DANGLING_SOURCE,
    CODE_DANGLING_TARGET,
    CODE_DISCONNECTED,
    CODE_DUPLICATE_EDGE,
    CODE_DUPLICATE_NODE,
    CODE_EMPTY_GRAPH,
    CODE_SELF_LOOP,
    WARNING_ISOLATED,
    WARNING_SELF_LOOP,
    GraphValidationError,
    GraphValidationOptions,
    GraphValidationReport,
    ensure_valid,
    first_issue_code,
    issue,
    issue_paths,
    merge_reports,
    validate_filter_payload,
    validate_graph,
    validate_graph_payload,
    validate_layout_payload,
)


def host(node_id: str, kind: str = "host") -> GraphNode:
    return GraphNode(id=node_id, kind=kind)


def link(source: str, target: str, relation: str = "connects", weight: float = 1.0) -> GraphEdge:
    return GraphEdge(source=source, target=target, relation=relation, weight=weight)


def diamond() -> GraphDocument:
    return GraphDocument(
        id="diamond",
        nodes=(host("a"), host("b"), host("c")),
        edges=(link("a", "b"), link("b", "c")),
    )


class TestOptions:
    def test_defaults(self) -> None:
        options = GraphValidationOptions()
        assert options.self_loop_policy == "warn"
        assert options.allow_isolated_nodes
        assert options.allow_empty
        assert not options.require_connected

    def test_presets(self) -> None:
        strict = GraphValidationOptions.strict()
        assert strict.self_loop_policy == "reject"
        assert strict.require_connected
        assert not strict.allow_empty
        assert GraphValidationOptions.permissive().self_loop_policy == "allow"

    def test_rejects_unknown_policy(self) -> None:
        with pytest.raises(ValueError, match="self loop policy"):
            GraphValidationOptions(self_loop_policy="ignore")

    def test_wire_roundtrip(self) -> None:
        options = GraphValidationOptions.strict()
        assert GraphValidationOptions.from_dict(options.as_dict()) == options


class TestReport:
    def test_empty_report(self) -> None:
        report = GraphValidationReport()
        assert report.ok
        assert report.clean
        assert report.issues == ()
        assert report.summary() == "No issues"
        assert report.as_dict()["errors"] == 0

    def test_severities(self) -> None:
        report = GraphValidationReport()
        report.error("bad", "Hard failure", "a.b")
        report.warning("odd", "Soft warning", "c.d")
        assert not report.ok
        assert not report.clean
        assert len(report.errors) == 1
        assert len(report.warnings) == 1
        assert report.codes == ("bad", "warning.odd")
        assert report.has_code("warning.odd")
        assert report.count("bad") == 1
        assert report.first() is not None
        assert report.first_error() is not None
        payload = report.as_dict()
        assert payload["warnings"] == 1
        assert len(payload["issues"]) == 2  # type: ignore[arg-type]

    def test_warning_prefix_is_idempotent(self) -> None:
        report = GraphValidationReport()
        report.warning(WARNING_ISOLATED, "isolated")
        assert report.issues[0].code == WARNING_ISOLATED

    def test_merge_and_extend(self) -> None:
        left = GraphValidationReport.of([issue("a", "one")])
        right = GraphValidationReport.of([issue("b", "two")])
        merged = left.merge(right)
        assert merged.codes == ("a", "b")
        assert merge_reports([left, right]).codes == ("a", "b")

    def test_as_error(self) -> None:
        report = GraphValidationReport()
        report.error("bad", "Hard failure", "a.b")
        error = report.as_error()
        assert error.code == "validation_failed"
        assert error.message == "Hard failure"
        assert "issues" in error.details

    def test_raise_if_invalid(self) -> None:
        report = GraphValidationReport()
        report.warning("odd", "soft")
        report.raise_if_invalid("g")
        report.error("bad", "hard")
        with pytest.raises(GraphValidationError) as caught:
            report.raise_if_invalid("g")
        assert caught.value.graph_id == "g"
        assert caught.value.codes == ("bad", "warning.odd")
        assert "Invalid graph g" in str(caught.value)
        assert caught.value.as_dict()["report"] is not None


class TestValidateGraph:
    def test_valid_graph(self) -> None:
        report = validate_graph(diamond())
        assert report.ok
        assert not report.warnings

    def test_empty_graph_policy(self) -> None:
        empty = GraphDocument(id="g")
        assert validate_graph(empty).ok
        report = validate_graph(empty, GraphValidationOptions(allow_empty=False))
        assert report.has_code(CODE_EMPTY_GRAPH)

    def test_edges_without_nodes(self) -> None:
        document = GraphDocument(id="g", edges=(link("a", "b"),))
        report = validate_graph(document)
        assert report.has_code(CODE_DANGLING_SOURCE)
        assert report.has_code(CODE_DANGLING_TARGET)

    def test_duplicate_nodes(self) -> None:
        document = GraphDocument(
            id="g",
            nodes=(host("a"), host("a", "user")),
            edges=(link("a", "a"),),
        )
        report = validate_graph(document)
        assert report.count(CODE_DUPLICATE_NODE) == 1
        assert report.has_code(CODE_DUPLICATE_NODE)

    def test_dangling_endpoints(self) -> None:
        document = GraphDocument(
            id="g",
            nodes=(host("a"),),
            edges=(link("a", "missing"), link("ghost", "a")),
        )
        report = validate_graph(document)
        assert report.count(CODE_DANGLING_TARGET) == 1
        assert report.count(CODE_DANGLING_SOURCE) == 1
        assert any(entry.path.endswith(".target") for entry in report.issues)

    def test_self_loop_policies(self) -> None:
        document = GraphDocument(id="g", nodes=(host("a"),), edges=(link("a", "a"),))
        allowed = validate_graph(document, GraphValidationOptions(self_loop_policy="allow"))
        assert allowed.ok
        assert not allowed.warnings
        warned = validate_graph(document, GraphValidationOptions(self_loop_policy="warn"))
        assert warned.ok
        assert warned.has_code(WARNING_SELF_LOOP)
        rejected = validate_graph(document, GraphValidationOptions(self_loop_policy="reject"))
        assert not rejected.ok
        assert rejected.has_code(CODE_SELF_LOOP)

    def test_duplicate_edges(self) -> None:
        document = GraphDocument(
            id="g",
            nodes=(host("a"), host("b")),
            edges=(link("a", "b", "owns"), link("a", "b", "owns", 2.0)),
        )
        report = validate_graph(document)
        assert report.has_code(CODE_DUPLICATE_EDGE)

    def test_parallel_edges_with_different_relations_are_allowed(self) -> None:
        document = GraphDocument(
            id="g",
            nodes=(host("a"), host("b")),
            edges=(link("a", "b", "owns"), link("a", "b", "trusts")),
        )
        assert validate_graph(document).ok

    def test_isolated_nodes(self) -> None:
        document = GraphDocument(id="g", nodes=(host("a"), host("b")))
        report = validate_graph(document)
        assert report.ok
        assert report.count(WARNING_ISOLATED) == 2
        strict = validate_graph(document, GraphValidationOptions(allow_isolated_nodes=False))
        assert not strict.ok

    def test_require_connected(self) -> None:
        document = GraphDocument(
            id="g",
            nodes=(host("a"), host("b"), host("c")),
            edges=(link("a", "b"),),
        )
        assert validate_graph(document).ok
        report = validate_graph(document, GraphValidationOptions(require_connected=True))
        assert report.has_code(CODE_DISCONNECTED)

    def test_limits(self) -> None:
        document = GraphDocument(
            id="g",
            nodes=(host("a"), host("b")),
            edges=(link("a", "b"),),
        )
        report = validate_graph(document, GraphValidationOptions(max_nodes=1, max_edges=0))
        assert report.count("too_many") == 2

    def test_ensure_valid(self) -> None:
        document = diamond()
        assert ensure_valid(document) is document
        broken = GraphDocument(id="g", edges=(link("a", "b"),))
        with pytest.raises(GraphValidationError):
            ensure_valid(broken)


class TestValidatePayloads:
    def test_valid_payload(self) -> None:
        payload = {
            "id": "g",
            "title": "Graph",
            "nodes": [{"id": "a"}, {"id": "b", "kind": "user"}],
            "edges": [{"source": "a", "target": "b", "relation": "owns", "weight": 1.5}],
        }
        report = validate_graph_payload(payload)
        assert report.ok
        assert not report.warnings

    def test_non_mapping(self) -> None:
        report = validate_graph_payload(["not", "a", "mapping"])
        assert report.has_code("invalid_type")

    def test_unknown_and_missing_fields(self) -> None:
        report = validate_graph_payload({"color": "red"})
        assert report.has_code("unknown_field")
        assert report.has_code("missing_field")

    def test_bad_sections(self) -> None:
        report = validate_graph_payload({"id": "g", "nodes": "nope", "edges": 3, "tags": {}})
        assert report.count("invalid_type") >= 3

    def test_bad_node_and_edge_entries(self) -> None:
        report = validate_graph_payload(
            {
                "id": "g",
                "nodes": ["a", {"id": ""}],
                "edges": [{"source": "a"}],
            }
        )
        assert report.count("invalid_type") == 1
        assert report.count("invalid_value") == 2

    def test_semantic_merge(self) -> None:
        report = validate_graph_payload(
            {
                "id": "g",
                "nodes": [{"id": "a"}],
                "edges": [{"source": "a", "target": "missing"}],
            }
        )
        assert report.has_code(CODE_DANGLING_TARGET)

    def test_bad_revision(self) -> None:
        report = validate_graph_payload({"id": "g", "revision": 0})
        assert report.has_code("invalid_value")


class TestValidateFilter:
    def test_valid(self) -> None:
        report = validate_filter_payload({"kinds": ["host"], "min_weight": 0.5})
        assert report.ok

    def test_non_mapping(self) -> None:
        assert not validate_filter_payload("host").ok

    def test_unknown_field(self) -> None:
        report = validate_filter_payload({"colour": "red"})
        assert report.has_code("unknown_field")

    def test_bad_kind_and_relation(self) -> None:
        report = validate_filter_payload({"kinds": ["wizard"], "relations": ["friends"]})
        assert report.has_code("invalid_kind")
        assert report.has_code("invalid_relation")

    def test_bad_weight(self) -> None:
        assert validate_filter_payload({"min_weight": -1}).has_code("invalid_weight")
        assert validate_filter_payload({"min_weight": "high"}).has_code("invalid_weight")

    def test_bad_query_and_sections(self) -> None:
        report = validate_filter_payload({"query": 3, "tags": "prod"})
        assert report.count("invalid_type") == 2


class TestValidateLayout:
    def test_valid(self) -> None:
        assert validate_layout_payload({"direction": "horizontal", "gap_x": 12}).ok

    def test_non_mapping(self) -> None:
        assert not validate_layout_payload(3).ok

    def test_bad_direction(self) -> None:
        assert validate_layout_payload({"direction": "diagonal"}).has_code("invalid_value")

    def test_unknown_field(self) -> None:
        assert validate_layout_payload({"zoom": 2}).has_code("unknown_field")

    def test_bad_numbers(self) -> None:
        report = validate_layout_payload({"gap_x": -1, "margin": "wide"})
        assert report.count("invalid_type") == 2


class TestPathHelpers:
    def test_issue_paths(self) -> None:
        issues = (issue("a", "one", "x.y"), issue("b", "two"), issue("c", "three", "z"))
        assert issue_paths(issues) == ("x.y", "z")

    def test_first_issue_code(self) -> None:
        assert first_issue_code(()) == ""
        assert first_issue_code((issue("a", "one"), issue("b", "two"))) == "a"
