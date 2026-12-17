"""Tests for the immutable graph intelligence models."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.graph_intel.types import (
    MAX_LABEL_LENGTH,
    MAX_NODE_ID,
    MAX_TAGS,
    Component,
    Cycle,
    GraphAnalysis,
    GraphDocument,
    GraphEdge,
    GraphFilter,
    GraphLayout,
    GraphNode,
    GraphStats,
    LayoutEdge,
    LayoutNode,
    LayoutOptions,
    NodeKind,
    PathResult,
    RankingEntry,
    Relation,
    canonical_graph_json,
    coerce_weight,
    digest_text,
    edge_key,
    edge_sort_key,
    node_sort_key,
    normalize_tag,
    normalize_tags,
    summarize_issues,
    validate_node_id,
)


class TestNodeKind:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("host", NodeKind.HOST),
            ("USER", NodeKind.USER),
            (" service ", NodeKind.SERVICE),
            ("Vulnerability", NodeKind.VULNERABILITY),
            (NodeKind.DOMAIN, NodeKind.DOMAIN),
        ],
    )
    def test_parse(self, raw: str | NodeKind, expected: NodeKind) -> None:
        assert NodeKind.parse(raw) is expected
        assert expected.as_dict() == expected.value

    @pytest.mark.parametrize("raw", ["", "malware", "hosts", 3])
    def test_parse_rejects(self, raw: object) -> None:
        with pytest.raises(ValueError, match=r"Unknown node kind|must be text"):
            NodeKind.parse(raw)  # type: ignore[arg-type]


class TestRelation:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("relates", Relation.RELATES),
            ("Depends  On", Relation.DEPENDS_ON),
            ("depends-on", Relation.DEPENDS_ON),
            ("__connects__", Relation.CONNECTS),
            (Relation.TRUSTS, Relation.TRUSTS),
        ],
    )
    def test_parse_normalizes(self, raw: str | Relation, expected: Relation) -> None:
        assert Relation.parse(raw) is expected

    @pytest.mark.parametrize("raw", ["", "friend_of", None])
    def test_parse_rejects(self, raw: object) -> None:
        with pytest.raises(ValueError, match=r"Unknown relation|must be text"):
            Relation.parse(raw)  # type: ignore[arg-type]


class TestIdentifierHelpers:
    def test_validate_node_id(self) -> None:
        assert validate_node_id("host-1") == "host-1"
        assert validate_node_id("10.0.0.1:443") == "10.0.0.1:443"
        with pytest.raises(ValueError, match="unsupported characters"):
            validate_node_id("-leading")
        with pytest.raises(ValueError, match="1-"):
            validate_node_id("")
        with pytest.raises(ValueError, match="1-"):
            validate_node_id("x" * (MAX_NODE_ID + 1))
        with pytest.raises(ValueError, match="must be text"):
            validate_node_id(12)

    def test_normalize_tag(self) -> None:
        assert normalize_tag(" Prod Edge ") == "prod-edge"
        assert normalize_tag("C2") == "c2"
        with pytest.raises(ValueError, match="unsupported characters"):
            normalize_tag("bad/tag")
        with pytest.raises(ValueError, match="1-"):
            normalize_tag("")

    def test_normalize_tags_sorts_and_dedupes(self) -> None:
        assert normalize_tags(["b", "A", "a", " c "]) == ("a", "b", "c")
        with pytest.raises(ValueError, match="At most"):
            normalize_tags([f"tag-{index}" for index in range(MAX_TAGS + 1)])

    def test_coerce_weight(self) -> None:
        assert coerce_weight(2) == 2.0
        assert coerce_weight(0.25) == 0.25
        for bad in (-1, float("nan"), float("inf"), True, "1"):
            with pytest.raises(ValueError):
                coerce_weight(bad)


class TestGraphNode:
    def test_defaults(self) -> None:
        node = GraphNode(id="host-a")
        assert node.kind is NodeKind.OTHER
        assert node.label == "host-a"
        assert node.tags == ()

    def test_normalizes_label_and_tags(self) -> None:
        node = GraphNode(id="n1", kind="user", label="  Alice  ", tags=("Z", "a", "a"))
        assert node.kind is NodeKind.USER
        assert node.label == "Alice"
        assert node.tags == ("a", "z")

    def test_immutable(self) -> None:
        node = GraphNode(id="n1")
        with pytest.raises(FrozenInstanceError):
            node.label = "other"  # type: ignore[misc]

    def test_label_too_long(self) -> None:
        with pytest.raises(ValueError, match="exceeds"):
            GraphNode(id="n1", label="x" * (MAX_LABEL_LENGTH + 1))

    def test_of(self) -> None:
        node = GraphNode.of("n1", "service", "DNS", ("net",))
        assert node == GraphNode(id="n1", kind=NodeKind.SERVICE, label="DNS", tags=("net",))

    def test_has_tag(self) -> None:
        node = GraphNode(id="n1", tags=("prod",))
        assert node.has_tag(" PROD ")
        assert not node.has_tag("dev")

    def test_with_helpers(self) -> None:
        node = GraphNode(id="n1")
        assert node.with_kind("host").kind is NodeKind.HOST
        assert node.with_label("Host").label == "Host"
        assert node.with_tags(["b", "a"]).tags == ("a", "b")

    def test_matches_query(self) -> None:
        node = GraphNode(id="host-a", kind="host", label="Jump box", tags=("prod",))
        assert node.matches_query("")
        assert node.matches_query("JUMP")
        assert node.matches_query("host")
        assert node.matches_query("prod")
        assert not node.matches_query("svc")

    def test_wire_roundtrip(self) -> None:
        node = GraphNode(id="n1", kind="file", label="notes.md", tags=("docs",))
        assert GraphNode.from_dict(node.as_dict()) == node

    def test_from_dict_rejects(self) -> None:
        with pytest.raises(ValueError, match="requires an id"):
            GraphNode.from_dict({})
        with pytest.raises(ValueError, match="Unknown node fields"):
            GraphNode.from_dict({"id": "n1", "color": "red"})
        with pytest.raises(ValueError, match="tags must be a sequence"):
            GraphNode.from_dict({"id": "n1", "tags": "prod"})


class TestGraphEdge:
    def test_defaults(self) -> None:
        edge = GraphEdge(source="a", target="b")
        assert edge.relation is Relation.RELATES
        assert edge.weight == 1.0
        assert edge.key == ("a", "b", "relates")
        assert edge.endpoints == ("a", "b")
        assert not edge.is_self_loop

    def test_self_loop(self) -> None:
        assert GraphEdge(source="a", target="a").is_self_loop

    def test_rejects_bad_weight(self) -> None:
        with pytest.raises(ValueError, match="non-negative"):
            GraphEdge(source="a", target="b", weight=-0.1)
        with pytest.raises(ValueError, match="finite"):
            GraphEdge(source="a", target="b", weight=float("nan"))

    def test_transforms(self) -> None:
        edge = GraphEdge(source="a", target="b", relation="owns", weight=2.0)
        assert edge.reversed() == GraphEdge(source="b", target="a", relation="owns", weight=2.0)
        assert edge.with_weight(3).weight == 3.0
        assert edge.with_relation("trusts").relation is Relation.TRUSTS

    def test_wire_roundtrip(self) -> None:
        edge = GraphEdge(source="a", target="b", relation="connects", weight=0.5)
        assert GraphEdge.from_dict(edge.as_dict()) == edge

    def test_from_dict_rejects(self) -> None:
        with pytest.raises(ValueError, match="requires source"):
            GraphEdge.from_dict({"target": "b"})
        with pytest.raises(ValueError, match="Unknown edge fields"):
            GraphEdge.from_dict({"source": "a", "target": "b", "color": "red"})


class TestGraphFilter:
    def test_empty_matches_everything(self) -> None:
        criteria = GraphFilter()
        assert criteria.is_empty
        assert criteria.matches_node(GraphNode(id="n1"))
        assert criteria.matches_edge(GraphEdge(source="a", target="b"))
        assert criteria.describe() == "all nodes and edges"

    def test_matches_node(self) -> None:
        criteria = GraphFilter(
            kinds=frozenset({"host"}),
            tags=frozenset({"prod"}),
            query="jump",
        )
        node = GraphNode(id="n1", kind="host", label="Jump host", tags=("prod",))
        assert criteria.matches_node(node)
        assert not criteria.matches_node(node.with_kind("user"))
        assert not criteria.matches_node(node.with_tags(("dev",)))
        assert not criteria.matches_node(node.with_label("Bastion"))

    def test_matches_edge(self) -> None:
        criteria = GraphFilter(relations=frozenset({"owns"}), min_weight=1.5)
        assert criteria.matches_edge(GraphEdge(source="a", target="b", relation="owns", weight=2))
        assert not criteria.matches_edge(
            GraphEdge(source="a", target="b", relation="trusts", weight=2)
        )
        assert not criteria.matches_edge(
            GraphEdge(source="a", target="b", relation="owns", weight=1)
        )

    def test_transforms(self) -> None:
        criteria = GraphFilter(kinds=frozenset({"host"}), query="x")
        assert criteria.with_min_weight(2).min_weight == 2.0
        assert criteria.without_kinds().kinds == frozenset()

    def test_wire_roundtrip(self) -> None:
        criteria = GraphFilter(
            kinds=frozenset({"host", "user"}),
            relations=frozenset({"owns"}),
            min_weight=0.5,
            tags=frozenset({"prod"}),
            query="jump",
        )
        assert GraphFilter.from_dict(criteria.as_dict()) == criteria

    def test_from_dict_rejects_unknown(self) -> None:
        with pytest.raises(ValueError, match="Unknown filter fields"):
            GraphFilter.from_dict({"color": "red"})
        with pytest.raises(ValueError, match="must be a sequence"):
            GraphFilter.from_dict({"kinds": "host"})


class TestGraphDocument:
    def test_canonical_ordering(self) -> None:
        nodes = [GraphNode(id="b"), GraphNode(id="a")]
        edges = [GraphEdge(source="b", target="a"), GraphEdge(source="a", target="b")]
        document = GraphDocument(id="g", nodes=tuple(nodes), edges=tuple(edges))
        assert document.node_ids == ("a", "b")
        assert tuple(edge.source for edge in document.edges) == ("a", "b")
        reversed_document = GraphDocument(id="g", nodes=tuple(reversed(nodes)), edges=tuple(edges))
        assert reversed_document.checksum() == document.checksum()

    def test_title_falls_back_to_id(self) -> None:
        assert GraphDocument(id="g").title == "g"

    def test_allows_structural_problems(self) -> None:
        document = GraphDocument(
            id="g",
            nodes=(GraphNode(id="a"), GraphNode(id="a")),
            edges=(GraphEdge(source="a", target="missing"),),
        )
        assert document.duplicate_node_ids() == ("a",)
        assert document.node_map["a"] == GraphNode(id="a")
        assert document.duplicate_edges() == ()

    def test_duplicate_edges(self) -> None:
        edge = GraphEdge(source="a", target="b")
        document = GraphDocument(
            id="g", nodes=(GraphNode(id="a"), GraphNode(id="b")), edges=(edge, edge)
        )
        assert document.duplicate_edges() == (edge, edge)

    def test_accessors(self) -> None:
        document = GraphDocument(
            id="g",
            nodes=(GraphNode(id="a", kind="host"), GraphNode(id="b", kind="user")),
            edges=(
                GraphEdge(source="a", target="b", relation="owns"),
                GraphEdge(source="b", target="a", relation="trusts"),
            ),
        )
        assert document.has_node("a")
        assert not document.has_node("z")
        assert document.node("a") == GraphNode(id="a", kind="host")
        assert document.node("z") is None
        assert tuple(edge.target for edge in document.outgoing("a")) == ("b",)
        assert tuple(edge.source for edge in document.incoming("a")) == ("b",)
        assert document.relations() == (Relation.OWNS, Relation.TRUSTS)
        assert document.kinds() == (NodeKind.HOST, NodeKind.USER)

    def test_with_helpers(self) -> None:
        document = GraphDocument(id="g")
        assert document.with_title("T").title == "T"
        assert document.with_tags(["b", "a"]).tags == ("a", "b")
        assert document.with_revision(4).revision == 4
        assert document.with_nodes([GraphNode(id="a")]).nodes == (GraphNode(id="a"),)
        assert document.with_edges([GraphEdge(source="a", target="a")]).edges

    def test_revision_validation(self) -> None:
        with pytest.raises(ValueError, match="positive"):
            GraphDocument(id="g", revision=0)
        with pytest.raises(ValueError, match="integer"):
            GraphDocument(id="g", revision=True)  # type: ignore[arg-type]

    def test_wire_roundtrip(self) -> None:
        document = GraphDocument(
            id="g",
            title="Graph",
            nodes=(GraphNode(id="a", tags=("x",)), GraphNode(id="b", kind="user")),
            edges=(GraphEdge(source="a", target="b", relation="owns", weight=0.5),),
            tags=("engagement",),
            revision=3,
        )
        decoded = GraphDocument.from_dict(document.as_dict())
        assert decoded == document
        assert decoded.checksum() == document.checksum()

    def test_from_dict_rejects(self) -> None:
        with pytest.raises(ValueError, match="requires an id"):
            GraphDocument.from_dict({})
        with pytest.raises(ValueError, match="Unknown graph fields"):
            GraphDocument.from_dict({"id": "g", "color": "red"})
        with pytest.raises(ValueError, match="nodes must be a sequence"):
            GraphDocument.from_dict({"id": "g", "nodes": "a"})
        with pytest.raises(ValueError, match="must be a mapping"):
            GraphDocument.from_dict({"id": "g", "nodes": ["a"]})

    def test_empty_factory(self) -> None:
        document = GraphDocument.empty("g", "Empty")
        assert document.nodes == ()
        assert document.title == "Empty"


class TestSupportModels:
    def test_layout_options(self) -> None:
        options = LayoutOptions()
        assert options.direction == "vertical"
        assert LayoutOptions.from_dict({}) == options
        assert LayoutOptions.from_dict({"direction": "horizontal", "gap_x": 10}).gap_x == 10
        with pytest.raises(ValueError, match="direction"):
            LayoutOptions(direction="diagonal")
        with pytest.raises(ValueError, match="positive size"):
            LayoutOptions(node_width=0)
        with pytest.raises(ValueError, match="Unknown layout fields"):
            LayoutOptions.from_dict({"spacing": 3})

    def test_layout_node_and_edge(self) -> None:
        node = LayoutNode(
            id="a",
            label="A",
            kind="host",
            level=1,
            order=0,
            x=10,
            y=20,
            width=100,
            height=40,
        )
        assert node.center_x == 60.0
        assert node.center_y == 40.0
        assert node.as_dict()["kind"] == "host"
        edge = LayoutEdge(
            source="a",
            target="b",
            relation="owns",
            weight=1.0,
            x1=0.0,
            y1=0.0,
            x2=10.0,
            y2=10.0,
        )
        assert not edge.is_self_loop
        assert edge.as_dict()["relation"] == "owns"

    def test_layout_document(self) -> None:
        layout = GraphLayout(
            graph_id="g",
            nodes=(
                LayoutNode(
                    id="a", label="A", kind="host", level=0, order=0, x=0, y=0, width=10, height=10
                ),
                LayoutNode(
                    id="b", label="B", kind="user", level=1, order=0, x=0, y=20, width=10, height=10
                ),
            ),
            levels=2,
            width=10,
            height=30,
        )
        assert layout.node_count == 2
        assert layout.edge_count == 0
        assert layout.node("a") is not None
        assert layout.node("z") is None
        assert len(layout.nodes_at(1)) == 1
        assert layout.checksum() == layout.checksum()
        assert "nodes" in layout.as_dict()

    def test_component(self) -> None:
        component = Component(index=0, node_ids=("a", "b"), edge_count=1)
        assert component.size == 2
        assert not component.is_isolated
        assert Component(index=1, node_ids=("z",)).is_isolated
        with pytest.raises(ValueError, match="sorted"):
            Component(index=0, node_ids=("b", "a"))
        with pytest.raises(ValueError, match="empty"):
            Component(index=0, node_ids=())

    def test_path_result(self) -> None:
        found = PathResult(
            source="a",
            target="c",
            found=True,
            path=("a", "b", "c"),
            hops=2,
            total_weight=1.5,
            visited=3,
        )
        assert found.as_dict()["hops"] == 2
        missing = PathResult(source="a", target="z", found=False, visited=2)
        assert not missing.found
        with pytest.raises(ValueError, match="start at source"):
            PathResult(source="a", target="b", found=True, path=("b",), hops=0)
        with pytest.raises(ValueError, match="cannot carry nodes"):
            PathResult(source="a", target="b", found=False, path=("a",))

    def test_cycle(self) -> None:
        cycle = Cycle(("a", "b", "c"))
        assert cycle.length == 3
        assert not cycle.is_self_loop
        assert cycle.edges() == (("a", "b"), ("b", "c"), ("c", "a"))
        assert Cycle(("z",)).is_self_loop
        assert Cycle.canonical_nodes(["c", "a", "b"]) == ("a", "b", "c")
        with pytest.raises(ValueError, match="canonically rotated"):
            Cycle(("b", "a"))
        with pytest.raises(ValueError, match="distinct"):
            Cycle(("a", "a"))

    def test_ranking_entry(self) -> None:
        entry = RankingEntry(
            node_id="a",
            rank=1,
            degree=3,
            in_degree=2,
            out_degree=1,
            weighted_degree=4.0,
            influence=0.5,
        )
        assert entry.as_dict()["rank"] == 1
        with pytest.raises(ValueError, match="in_degree"):
            RankingEntry(
                node_id="a",
                rank=1,
                degree=2,
                in_degree=2,
                out_degree=1,
                weighted_degree=1.0,
                influence=0.1,
            )
        with pytest.raises(ValueError, match="between 0 and 1"):
            RankingEntry(
                node_id="a",
                rank=1,
                degree=1,
                in_degree=1,
                out_degree=0,
                weighted_degree=1.0,
                influence=1.5,
            )

    def test_stats(self) -> None:
        stats = GraphStats(node_count=3, edge_count=2, component_count=1, density=0.5)
        assert not stats.is_empty
        assert not stats.is_sparse
        assert GraphStats().is_empty
        payload = stats.as_dict()
        assert payload["node_count"] == 3
        with pytest.raises(ValueError, match="density"):
            GraphStats(density=2.0)

    def test_analysis(self) -> None:
        analysis = GraphAnalysis(
            graph_id="g",
            stats=GraphStats(node_count=1),
            cycles=(Cycle(("a",)),),
            ranking=(
                RankingEntry(
                    node_id="a",
                    rank=1,
                    degree=2,
                    in_degree=1,
                    out_degree=1,
                    weighted_degree=2.0,
                    influence=1.0,
                ),
            ),
        )
        assert analysis.has_cycles
        assert not analysis.acyclic
        assert analysis.top_nodes(1)[0].node_id == "a"
        assert analysis.as_dict()["has_cycles"] is True


class TestUtilityFunctions:
    def test_sort_keys(self) -> None:
        node = GraphNode(id="a", kind="host", label="A", tags=("x",))
        assert node_sort_key(node) == ("a", "host", "A", ("x",))
        edge = GraphEdge(source="a", target="b", relation="owns", weight=2.0)
        assert edge_sort_key(edge) == ("a", "b", "owns", 2.0)
        assert edge_key(edge) == ("a", "b", "owns")

    def test_canonical_json_is_stable(self) -> None:
        left = {"b": 1, "a": [3, 2, 1]}
        right = {"a": [3, 2, 1], "b": 1}
        assert canonical_graph_json(left) == canonical_graph_json(right)
        assert canonical_graph_json(left) == '{"a":[3,2,1],"b":1}'

    def test_digest_text(self) -> None:
        assert digest_text("abc") == digest_text("abc")
        assert len(digest_text("abc")) == 64
        assert digest_text("abc") != digest_text("abd")

    def test_summarize_issues(self) -> None:
        assert summarize_issues(()) == "No issues"
        one = (ValidationIssue(code="a", message="first"),)
        assert summarize_issues(one) == "first"
        many = (
            ValidationIssue(code="a", message="first"),
            ValidationIssue(code="b", message="second"),
        )
        assert summarize_issues(many) == "first (+1 more)"
