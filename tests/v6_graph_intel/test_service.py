"""Tests for graph indexing, analysis and the service facade."""

from __future__ import annotations

import pytest

from redscribe.v6.graph_intel.service import (
    Condensation,
    GraphIndex,
    GraphService,
    GraphServiceError,
)
from redscribe.v6.graph_intel.types import (
    GraphDocument,
    GraphEdge,
    GraphFilter,
    GraphNode,
    LayoutOptions,
    NodeKind,
    Relation,
)
from redscribe.v6.graph_intel.validation import GraphValidationError


def node(node_id: str, kind: str = "host") -> GraphNode:
    return GraphNode(id=node_id, kind=kind)


def edge(source: str, target: str, relation: str = "connects", weight: float = 1.0) -> GraphEdge:
    return GraphEdge(source=source, target=target, relation=relation, weight=weight)


def diamond() -> GraphDocument:
    return GraphDocument(
        id="diamond",
        title="Diamond",
        nodes=(node("root"), node("a"), node("b"), node("c"), node("d")),
        edges=(
            edge("root", "a", "contains"),
            edge("root", "b", "contains"),
            edge("a", "c", "depends_on"),
            edge("b", "c", "depends_on"),
            edge("c", "d", "mentions"),
        ),
    )


def star() -> GraphDocument:
    return GraphDocument(
        id="star",
        nodes=(node("hub"), node("s1"), node("s2"), node("s3")),
        edges=(edge("s1", "hub"), edge("s2", "hub"), edge("s3", "hub")),
    )


class TestGraphIndexBasics:
    def test_nodes_and_edges(self, sample_graph: GraphDocument) -> None:
        index = GraphIndex(sample_graph)
        assert index.graph_id == "sample"
        assert index.node_count == 5
        assert index.edge_count == 4
        assert len(index) == 5
        assert tuple(item.id for item in index.nodes) == (
            "cred-c",
            "host-a",
            "lonely",
            "svc-b",
            "user-d",
        )
        assert index.to_document() == sample_graph

    def test_invalid_document_raises(self) -> None:
        document = GraphDocument(
            id="bad",
            nodes=(node("a"), node("a")),
            edges=(edge("a", "a"),),
        )
        with pytest.raises(GraphValidationError):
            GraphIndex(document)

    def test_node_lookup(self, sample_graph: GraphDocument) -> None:
        index = GraphIndex(sample_graph)
        assert index.has_node("host-a")
        assert not index.has_node("ghost")
        assert index.get_node("host-a") is not None
        assert index.get_node("host-a").id == "host-a"  # type: ignore[union-attr]
        assert index.get_node("ghost") is None
        assert index.require_node("host-a").id == "host-a"
        with pytest.raises(KeyError):
            index.require_node("ghost")

    def test_adjacency_is_sorted(self, sample_graph: GraphDocument) -> None:
        index = GraphIndex(sample_graph)
        outgoing = index.outgoing("host-a")
        assert tuple(item.target for item in outgoing) == ("svc-b", "user-d")
        assert tuple(item.source for item in index.incoming("host-a")) == ("cred-c",)
        with pytest.raises(KeyError):
            index.outgoing("ghost")

    def test_edges_between(self) -> None:
        document = GraphDocument(
            id="g",
            nodes=(node("a"), node("b")),
            edges=(
                edge("a", "b", "owns", 2.0),
                edge("a", "b", "trusts", 1.0),
                edge("a", "b", "communicates", 0.5),
            ),
        )
        index = GraphIndex(document)
        pairs = index.edges_between("a", "b")
        assert tuple(item.weight for item in pairs) == (0.5, 1.0, 2.0)
        assert index.edges_between("b", "a") == ()

    def test_neighbors(self, sample_graph: GraphDocument) -> None:
        index = GraphIndex(sample_graph)
        report = index.neighbors("host-a", "both")
        assert report.outgoing == ("svc-b", "user-d")
        assert report.incoming == ("cred-c",)
        assert report.total == 3
        assert report.self_loops == 0
        assert index.neighbors("host-a", "out").incoming == ()
        assert index.neighbors("host-a", "in").outgoing == ()
        assert report.as_dict()["node_id"] == "host-a"
        with pytest.raises(GraphServiceError, match="direction"):
            index.neighbors("host-a", "sideways")

    def test_kind_and_relation_views(self, sample_graph: GraphDocument) -> None:
        index = GraphIndex(sample_graph)
        assert tuple(item.id for item in index.nodes_of_kind("host")) == ("host-a",)
        assert tuple(item.id for item in index.nodes_of_kind(NodeKind.USER)) == ("user-d",)
        assert len(index.edges_of_relation("connects")) == 1
        assert len(index.edges_of_relation(Relation.EXPOSES)) == 1

    def test_degree(self, sample_graph: GraphDocument) -> None:
        index = GraphIndex(sample_graph)
        assert index.degree("host-a") == (1, 2)
        assert index.degree("lonely") == (0, 0)
        with pytest.raises(KeyError):
            index.degree("ghost")


class TestComponents:
    def test_weak_components(self, sample_graph: GraphDocument) -> None:
        components = GraphIndex(sample_graph).weak_components()
        assert len(components) == 2
        assert components[0].node_ids == ("cred-c", "host-a", "svc-b", "user-d")
        assert components[0].edge_count == 4
        assert components[1].node_ids == ("lonely",)
        assert components[1].is_isolated

    def test_strong_components(self, sample_graph: GraphDocument) -> None:
        components = GraphIndex(sample_graph).strong_components()
        assert components == (
            ("cred-c", "host-a", "svc-b"),
            ("lonely",),
            ("user-d",),
        )

    def test_dag_components(self, dag_graph: GraphDocument) -> None:
        index = GraphIndex(dag_graph)
        assert all(len(component) == 1 for component in index.strong_components())
        assert index.is_dag()
        assert not GraphIndex(
            GraphDocument(
                id="loop",
                nodes=(node("a"),),
                edges=(edge("a", "a"),),
            )
        ).is_dag()

    def test_condensation(self, dag_graph: GraphDocument) -> None:
        condensation = GraphIndex(dag_graph).condensation()
        assert isinstance(condensation, Condensation)
        assert condensation.is_acyclic
        assert condensation.component_count == 5
        assert condensation.level_count == 4
        assert condensation.level_of("root") == 0
        assert condensation.level_of("a") == 1
        assert condensation.level_of("b") == 1
        assert condensation.level_of("c") == 2
        assert condensation.level_of("d") == 3
        assert condensation.as_dict()["acyclic"] is True

    def test_condensation_collapses_cycles(self, sample_graph: GraphDocument) -> None:
        condensation = GraphIndex(sample_graph).condensation()
        assert not condensation.is_acyclic
        assert condensation.component_count == 3
        assert condensation.level_of("host-a") == condensation.level_of("svc-b")
        assert condensation.level_of("host-a") == condensation.level_of("cred-c")
        assert condensation.level_of("user-d") == condensation.level_of("host-a") + 1


class TestTopology:
    def test_topological_order(self, dag_graph: GraphDocument) -> None:
        assert GraphIndex(dag_graph).topological_order() == ("root", "a", "b", "c", "d")

    def test_topological_order_rejects_cycles(self, sample_graph: GraphDocument) -> None:
        with pytest.raises(GraphServiceError, match="cycles"):
            GraphIndex(sample_graph).topological_order()


class TestShortestPath:
    def test_lexicographic_tie_break(self, dag_graph: GraphDocument) -> None:
        result = GraphIndex(dag_graph).shortest_path("root", "c")
        assert result.found
        assert result.path == ("root", "a", "c")
        assert result.hops == 2
        assert result.total_weight == 2.0
        assert result.visited >= 4

    def test_direct_edge(self, dag_graph: GraphDocument) -> None:
        result = GraphIndex(dag_graph).shortest_path("c", "d")
        assert result.path == ("c", "d")
        assert result.hops == 1

    def test_same_node(self, dag_graph: GraphDocument) -> None:
        result = GraphIndex(dag_graph).shortest_path("a", "a")
        assert result.found
        assert result.path == ("a",)
        assert result.hops == 0
        assert result.total_weight == 0.0

    def test_unreachable(self, sample_graph: GraphDocument) -> None:
        result = GraphIndex(sample_graph).shortest_path("lonely", "host-a")
        assert not result.found
        assert result.path == ()
        assert result.visited == 1

    def test_unknown_source(self, sample_graph: GraphDocument) -> None:
        result = GraphIndex(sample_graph).shortest_path("ghost", "host-a")
        assert not result.found
        assert result.visited == 0

    def test_cycle_allows_alternative_route(self, sample_graph: GraphDocument) -> None:
        result = GraphIndex(sample_graph).shortest_path("svc-b", "host-a")
        assert result.found
        assert result.path == ("svc-b", "cred-c", "host-a")
        assert result.total_weight == 1.5

    def test_path_weight(self, dag_graph: GraphDocument) -> None:
        index = GraphIndex(dag_graph)
        assert index.path_weight(("root", "b", "c", "d")) == 3.0
        assert index.path_weight(("a",)) == 0.0
        with pytest.raises(GraphServiceError, match="No edge"):
            index.path_weight(("d", "root"))

    def test_path_weight_uses_lightest_parallel_edge(self) -> None:
        document = GraphDocument(
            id="g",
            nodes=(node("a"), node("b")),
            edges=(edge("a", "b", "owns", 2.0), edge("a", "b", "trusts", 0.5)),
        )
        assert GraphIndex(document).path_weight(("a", "b")) == 0.5

    def test_reachable(self, dag_graph: GraphDocument) -> None:
        index = GraphIndex(dag_graph)
        assert index.reachable("root") == ("a", "b", "c", "d")
        assert index.reachable("root", max_hops=1) == ("a", "b")
        assert index.reachable("root", max_hops=0) == ()
        assert index.reachable("d") == ()
        with pytest.raises(GraphServiceError, match="non-negative"):
            index.reachable("root", max_hops=-1)


class TestCycles:
    def test_single_cycle(self, sample_graph: GraphDocument) -> None:
        cycles = GraphIndex(sample_graph).cycles()
        assert len(cycles) == 1
        assert cycles[0].nodes == ("cred-c", "host-a", "svc-b")
        assert cycles[0].length == 3

    def test_self_loop(self) -> None:
        document = GraphDocument(id="g", nodes=(node("a"),), edges=(edge("a", "a"),))
        cycles = GraphIndex(document).cycles()
        assert len(cycles) == 1
        assert cycles[0].is_self_loop

    def test_acyclic(self, dag_graph: GraphDocument) -> None:
        assert GraphIndex(dag_graph).cycles() == ()

    def test_limit(self, sample_graph: GraphDocument) -> None:
        index = GraphIndex(sample_graph)
        assert index.cycles(limit=0) == ()
        assert len(index.cycles(limit=1)) == 1

    def test_multiple_cycles_deterministic(self) -> None:
        document = GraphDocument(
            id="g",
            nodes=(node("a"), node("b"), node("c")),
            edges=(edge("a", "b"), edge("b", "a"), edge("b", "c"), edge("c", "b")),
        )
        first = GraphIndex(document).cycles()
        second = GraphIndex(document).cycles()
        assert first == second
        assert {cycle.nodes for cycle in first} == {("a", "b"), ("b", "c")}


class TestRanking:
    def test_pagerank_sums_to_one(self, sample_graph: GraphDocument) -> None:
        scores = GraphIndex(sample_graph).pagerank()
        assert sum(scores.values()) == pytest.approx(1.0)
        assert set(scores) == {"cred-c", "host-a", "lonely", "svc-b", "user-d"}

    def test_pagerank_empty(self, empty_graph: GraphDocument) -> None:
        assert GraphIndex(empty_graph).pagerank() == {}

    def test_pagerank_hub_wins(self) -> None:
        index = GraphIndex(star())
        scores = index.pagerank()
        assert max(scores, key=lambda key: scores[key]) == "hub"

    def test_pagerank_rejects_bad_parameters(self, sample_graph: GraphDocument) -> None:
        index = GraphIndex(sample_graph)
        with pytest.raises(GraphServiceError, match="Damping"):
            index.pagerank(damping=1.0)
        with pytest.raises(GraphServiceError, match="Iterations"):
            index.pagerank(iterations=0)

    def test_ranking_rows(self, sample_graph: GraphDocument) -> None:
        ranking = GraphIndex(sample_graph).ranking()
        assert len(ranking) == 5
        assert [entry.rank for entry in ranking] == [1, 2, 3, 4, 5]
        by_id = {entry.node_id: entry for entry in ranking}
        assert by_id["host-a"].degree == 3
        assert by_id["host-a"].out_degree == 2
        assert by_id["host-a"].in_degree == 1
        assert by_id["host-a"].weighted_degree == pytest.approx(3.5)
        assert by_id["lonely"].degree == 0
        influences = [entry.influence for entry in ranking]
        assert influences == sorted(influences, reverse=True)

    def test_ranking_is_deterministic(self, sample_graph: GraphDocument) -> None:
        assert GraphIndex(sample_graph).ranking() == GraphIndex(sample_graph).ranking()


class TestStats:
    def test_sample_counts(self, sample_graph: GraphDocument) -> None:
        stats = GraphIndex(sample_graph).stats()
        assert stats.node_count == 5
        assert stats.edge_count == 4
        assert stats.component_count == 2
        assert stats.isolated_nodes == 1
        assert stats.self_loops == 0
        assert stats.total_weight == pytest.approx(4.5)
        assert stats.density == pytest.approx(4 / 20)
        assert stats.average_degree == pytest.approx(8 / 5)
        assert stats.max_degree == 3
        assert stats.relation_counts == {
            "authenticates": 1,
            "connects": 1,
            "exposes": 1,
            "owns": 1,
        }
        assert stats.kind_counts["host"] == 1

    def test_self_loop_stats(self) -> None:
        document = GraphDocument(id="g", nodes=(node("a"),), edges=(edge("a", "a"),))
        stats = GraphIndex(document).stats()
        assert stats.self_loops == 1
        assert stats.density == 0.0
        assert stats.max_degree == 2


class TestFiltering:
    def test_filter_by_kind(self, sample_graph: GraphDocument) -> None:
        filtered = GraphIndex(sample_graph).filtered(GraphFilter(kinds=frozenset({"host"})))
        assert tuple(item.id for item in filtered.nodes) == ("host-a",)
        assert filtered.edges == ()

    def test_filter_by_relation(self, sample_graph: GraphDocument) -> None:
        filtered = GraphIndex(sample_graph).filtered(GraphFilter(relations=frozenset({"exposes"})))
        assert tuple(item.id for item in filtered.nodes) == ("host-a", "svc-b")
        assert len(filtered.edges) == 1

    def test_filter_by_weight(self, sample_graph: GraphDocument) -> None:
        filtered = GraphIndex(sample_graph).filtered(GraphFilter(min_weight=1.0))
        assert len(filtered.edges) == 3
        assert "lonely" not in {item.id for item in filtered.nodes}
        assert "cred-c" in {item.id for item in filtered.nodes}

    def test_filter_rejects_non_filter(self, sample_graph: GraphDocument) -> None:
        with pytest.raises(GraphServiceError, match="GraphFilter"):
            GraphIndex(sample_graph).filtered("host")  # type: ignore[arg-type]


class TestSubgraph:
    def test_seed_only(self, sample_graph: GraphDocument) -> None:
        subgraph = GraphIndex(sample_graph).subgraph(["host-a"])
        assert tuple(item.id for item in subgraph.nodes) == ("host-a",)
        assert subgraph.edges == ()

    def test_radius_one(self, sample_graph: GraphDocument) -> None:
        subgraph = GraphIndex(sample_graph).subgraph(["host-a"], radius=1)
        assert tuple(item.id for item in subgraph.nodes) == (
            "cred-c",
            "host-a",
            "svc-b",
            "user-d",
        )
        assert len(subgraph.edges) == 4

    def test_radius_is_inclusive_until_stable(self, sample_graph: GraphDocument) -> None:
        index = GraphIndex(sample_graph)
        one = index.subgraph(["host-a"], radius=1)
        many = index.subgraph(["host-a"], radius=10)
        assert one == many

    def test_unknown_seed(self, sample_graph: GraphDocument) -> None:
        with pytest.raises(GraphServiceError, match="Unknown nodes"):
            GraphIndex(sample_graph).subgraph(["ghost"])

    def test_negative_radius(self, sample_graph: GraphDocument) -> None:
        with pytest.raises(GraphServiceError, match="non-negative"):
            GraphIndex(sample_graph).subgraph(["host-a"], radius=-1)


class TestLayout:
    def test_dag_levels(self, dag_graph: GraphDocument) -> None:
        layout = GraphIndex(dag_graph).layout()
        assert layout.levels == 4
        assert layout.direction == "vertical"
        by_id = {item.id: item for item in layout.nodes}
        assert by_id["root"].level == 0
        assert by_id["a"].level == by_id["b"].level == 1
        assert by_id["c"].level == 2
        assert by_id["d"].level == 3
        assert by_id["a"].order == 0
        assert by_id["b"].order == 1
        assert layout.width > 0
        assert layout.height > 0

    def test_deterministic(self, dag_graph: GraphDocument) -> None:
        first = GraphIndex(dag_graph).layout()
        second = GraphIndex(dag_graph).layout()
        assert first == second
        assert first.checksum() == second.checksum()

    def test_edges_follow_centers(self, dag_graph: GraphDocument) -> None:
        layout = GraphIndex(dag_graph).layout()
        assert layout.edge_count == 5
        centers = {(item.id): (item.center_x, item.center_y) for item in layout.nodes}
        for edge in layout.edges:
            assert (edge.x1, edge.y1) == centers[edge.source]
            assert (edge.x2, edge.y2) == centers[edge.target]

    def test_cycle_members_share_level(self, sample_graph: GraphDocument) -> None:
        layout = GraphIndex(sample_graph).layout()
        by_id = {item.id: item for item in layout.nodes}
        assert by_id["host-a"].level == by_id["svc-b"].level == by_id["cred-c"].level

    def test_horizontal_direction(self, dag_graph: GraphDocument) -> None:
        vertical = GraphIndex(dag_graph).layout()
        horizontal = GraphIndex(dag_graph).layout(LayoutOptions(direction="horizontal"))
        assert horizontal.direction == "horizontal"
        assert horizontal.width != vertical.width or horizontal.height != vertical.height
        by_id = {item.id: item for item in horizontal.nodes}
        assert by_id["root"].x < by_id["a"].x
        assert by_id["a"].x == by_id["b"].x

    def test_empty_layout(self, empty_graph: GraphDocument) -> None:
        layout = GraphIndex(empty_graph).layout()
        assert layout.node_count == 0
        assert layout.width == 0
        assert layout.height == 0
        assert layout.levels == 0


class TestAnalysis:
    def test_bundle(self, sample_graph: GraphDocument) -> None:
        analysis = GraphIndex(sample_graph).analysis()
        assert analysis.graph_id == "sample"
        assert analysis.has_cycles
        assert analysis.stats.node_count == 5
        assert len(analysis.components) == 2
        assert analysis.ranking
        payload = analysis.as_dict()
        assert payload["has_cycles"] is True


class TestGraphService:
    def test_crud(self) -> None:
        service = GraphService()
        stored = service.put(diamond())
        assert stored.revision == 1
        assert service.get("diamond") is stored
        assert service.list() == (stored,)
        assert not service.delete("missing")
        assert service.delete("diamond")
        with pytest.raises(KeyError):
            service.get("diamond")

    def test_operations_by_id(self) -> None:
        service = GraphService()
        service.put(diamond())
        index = service.index("diamond")
        assert index.node_count == 5
        assert service.validate("diamond").ok
        assert service.analyze("diamond").graph_id == "diamond"
        assert service.shortest_path("diamond", "root", "d").found
        assert service.cycles("diamond") == ()
        assert len(service.components("diamond")) == 1
        assert service.ranking("diamond")
        assert service.stats("diamond").node_count == 5
        assert tuple(
            item.id
            for item in service.filter("diamond", GraphFilter(kinds=frozenset({"host"}))).nodes
        ) == ("a", "b", "c", "d", "root")
        assert service.subgraph("diamond", ["root"], radius=1).edges
        assert service.layout("diamond").levels == 4
        assert service.neighbors("diamond", "root", "out").outgoing == ("a", "b")
        assert service.condensation("diamond").is_acyclic

    def test_export_import(self) -> None:
        service = GraphService()
        service.put(diamond())
        text = service.export_text("diamond")
        assert text.startswith('{"edges"')
        imported = service.import_text(text)
        assert imported.id == "diamond"
        assert imported.revision == 2
