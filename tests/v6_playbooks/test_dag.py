"""Tests for deterministic DAG analysis over playbook steps."""

from __future__ import annotations

import pytest

from redscribe.v6.playbooks.dag import (
    DagEdge,
    DagError,
    StepGraph,
    blocked_steps,
    build_graph,
    parallel_groups,
    stable_order,
)

from .helpers import diamond_steps, linear_steps, make_step


class TestConstruction:
    def test_from_steps(self) -> None:
        graph = StepGraph.from_steps(linear_steps())
        assert len(graph) == 3
        assert graph.ids() == ("scout", "scan", "report")
        assert graph.get("scan") is not None
        assert graph.get("missing") is None
        with pytest.raises(DagError):
            graph.require("missing")

    def test_rejects_duplicate_ids(self) -> None:
        with pytest.raises(DagError, match="Duplicate step id"):
            StepGraph.from_steps((make_step("a"), make_step("a")))

    def test_rejects_non_step_values(self) -> None:
        with pytest.raises(DagError):
            StepGraph(steps=("a",), index={}, dependencies={}, dependents={})  # type: ignore[arg-type]

    def test_empty_graph(self) -> None:
        graph = build_graph(())
        assert len(graph) == 0
        assert graph.edge_count == 0
        assert graph.topological_order() == ()
        assert graph.levels() == ()
        assert graph.longest_chain() == ()

    def test_edges_are_sorted(self) -> None:
        graph = StepGraph.from_steps(diamond_steps())
        assert graph.edge_pairs() == (
            ("left", "sink"),
            ("right", "sink"),
            ("root", "left"),
            ("root", "right"),
        )
        assert graph.edges()[0] == DagEdge(source="left", target="sink")
        assert graph.edges()[0].as_dict() == {"source": "left", "target": "sink"}

    def test_relationships(self) -> None:
        graph = StepGraph.from_steps(diamond_steps())
        assert graph.deps_of("sink") == ("left", "right")
        assert graph.dependents_of("root") == ("left", "right")
        assert graph.deps_of("root") == ()
        assert graph.dependents_of("sink") == ()
        assert graph.roots() == ("root",)
        assert graph.leaves() == ("sink",)


class TestOrdering:
    def test_topological_order_respects_edges(self) -> None:
        graph = StepGraph.from_steps(diamond_steps())
        order = graph.topological_order()
        assert order.index("root") < order.index("left")
        assert order.index("root") < order.index("right")
        assert order.index("left") < order.index("sink")
        assert order.index("right") < order.index("sink")

    def test_tie_break_is_lexicographic(self) -> None:
        steps = (
            make_step("zeta"),
            make_step("alpha"),
            make_step("mike"),
        )
        graph = StepGraph.from_steps(steps)
        assert graph.topological_order() == ("alpha", "mike", "zeta")

    def test_ready_nodes_pop_in_order(self) -> None:
        steps = (
            make_step("b", depends_on=("a",)),
            make_step("a"),
            make_step("c", depends_on=("a",)),
        )
        assert StepGraph.from_steps(steps).topological_order() == ("a", "b", "c")

    def test_levels(self) -> None:
        graph = StepGraph.from_steps(diamond_steps())
        assert graph.levels() == (("root",), ("left", "right"), ("sink",))
        assert graph.depth_of("root") == 0
        assert graph.depth_of("sink") == 2
        assert graph.depth_of("missing") == -1

    def test_levels_of_linear_chain(self) -> None:
        graph = StepGraph.from_steps(linear_steps())
        assert graph.levels() == (("scout",), ("scan",), ("report",))

    def test_parallel_groups_helper(self) -> None:
        assert parallel_groups(StepGraph.from_steps(diamond_steps()))[1] == ("left", "right")

    def test_stable_order_helper(self) -> None:
        graph = StepGraph.from_steps(diamond_steps())
        assert stable_order(graph) == graph.topological_order()


class TestCycles:
    def test_acyclic(self) -> None:
        graph = StepGraph.from_steps(diamond_steps())
        assert graph.cycles() == ()
        assert graph.is_acyclic()

    def test_simple_cycle(self) -> None:
        graph = StepGraph.from_steps(
            (
                make_step("a", depends_on=("c",)),
                make_step("b", depends_on=("a",)),
                make_step("c", depends_on=("b",)),
            )
        )
        assert graph.cycles() == (("a", "b", "c"),)
        assert not graph.is_acyclic()
        with pytest.raises(DagError, match="cycle"):
            graph.topological_order()

    def test_self_cycle(self) -> None:
        graph = StepGraph.from_steps((make_step("a", depends_on=("a",)),))
        assert graph.cycles() == (("a",),)
        assert graph.self_dependencies() == ("a",)

    def test_cycle_is_normalized_and_deduplicated(self) -> None:
        graph = StepGraph.from_steps(
            (
                make_step("b", depends_on=("a",)),
                make_step("c", depends_on=("b",)),
                make_step("a", depends_on=("c",)),
            )
        )
        assert graph.cycles() == (("a", "b", "c"),)

    def test_two_cycles(self) -> None:
        graph = StepGraph.from_steps(
            (
                make_step("a", depends_on=("b",)),
                make_step("b", depends_on=("a",)),
                make_step("c", depends_on=("d",)),
                make_step("d", depends_on=("c",)),
            )
        )
        assert graph.cycles() == (("a", "b"), ("c", "d"))

    def test_cycle_limit(self) -> None:
        graph = StepGraph.from_steps(
            (
                make_step("a", depends_on=("b",)),
                make_step("b", depends_on=("a",)),
                make_step("c", depends_on=("d",)),
                make_step("d", depends_on=("c",)),
            )
        )
        assert len(graph.cycles(limit=1)) == 1
        with pytest.raises(DagError):
            graph.cycles(limit=0)


class TestDangling:
    def test_unknown_dependencies(self) -> None:
        graph = StepGraph.from_steps(
            (
                make_step("a", depends_on=("ghost", "phantom")),
                make_step("b", depends_on=("ghost",)),
            )
        )
        assert graph.unknown_dependencies() == (("a", "ghost"), ("a", "phantom"), ("b", "ghost"))
        assert not graph.is_acyclic()
        with pytest.raises(DagError, match="unknown step"):
            graph.topological_order()


class TestReachability:
    def test_ancestors_and_descendants(self) -> None:
        graph = StepGraph.from_steps(diamond_steps())
        assert graph.ancestors("sink") == ("left", "right", "root")
        assert graph.descendants("root") == ("left", "right", "sink")
        assert graph.ancestors("root") == ()
        assert graph.descendants("sink") == ()

    def test_blocked_steps(self) -> None:
        graph = StepGraph.from_steps(diamond_steps())
        assert blocked_steps(graph, "left") == ("sink",)

    def test_reach_is_cycle_safe(self) -> None:
        graph = StepGraph.from_steps(
            (
                make_step("a", depends_on=("b",)),
                make_step("b", depends_on=("a",)),
            )
        )
        assert graph.ancestors("a") == ("b",)


class TestLongestChain:
    def test_diamond(self) -> None:
        chain = StepGraph.from_steps(diamond_steps()).longest_chain()
        assert len(chain) == 3
        assert chain[0] == "root"
        assert chain[-1] == "sink"

    def test_tie_break_is_deterministic(self) -> None:
        graph = StepGraph.from_steps(
            (
                make_step("root"),
                make_step("alpha", depends_on=("root",)),
                make_step("beta", depends_on=("root",)),
            )
        )
        assert graph.longest_chain() == StepGraph.from_steps(graph.steps).longest_chain()


class TestSummary:
    def test_summary(self) -> None:
        summary = StepGraph.from_steps(diamond_steps()).summary()
        assert summary["steps"] == 4
        assert summary["edges"] == 4
        assert summary["roots"] == ["root"]
        assert summary["leaves"] == ["sink"]
        assert summary["depth"] == 3
        assert summary["levels"] == [["root"], ["left", "right"], ["sink"]]

    def test_summary_of_cyclic_graph_hides_levels(self) -> None:
        graph = StepGraph.from_steps(
            (
                make_step("a", depends_on=("b",)),
                make_step("b", depends_on=("a",)),
            )
        )
        summary = graph.summary()
        assert summary["levels"] == []
        assert summary["depth"] == 0
