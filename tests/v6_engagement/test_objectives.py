"""Tests for objective tracking, dependency graphs, and progress metrics."""

from __future__ import annotations

import pytest

from redscribe.v6.engagement.objectives import (
    Blocker,
    CriticalPath,
    CycleReport,
    DependencyGraph,
    ObjectiveProgress,
    ObjectiveStore,
    ReadySet,
    all_ancestors,
    dependency_map,
    is_ready,
    objective_by_id,
    reverse_dependency_map,
)
from redscribe.v6.engagement.types import Objective, ObjectiveStatus, Priority


@pytest.fixture
def store() -> ObjectiveStore:
    first = Objective("obj-a", "Recon", priority=Priority.HIGH, created_tick=1)
    second = Objective(
        "obj-b", "Scanning", depends_on=("obj-a",), priority=Priority.CRITICAL, created_tick=2
    )
    third = Objective(
        "obj-c", "Reporting", depends_on=("obj-b",), priority=Priority.LOW, created_tick=3
    )
    fourth = Objective("obj-d", "Out of scope", created_tick=4)
    return ObjectiveStore.from_objectives((first, second, third, fourth))


def test_module_level_dag_helpers(store: ObjectiveStore) -> None:
    items = store.objectives
    assert objective_by_id(items, "obj-a") is not None
    assert objective_by_id(items, "missing") is None
    assert dependency_map(items)["obj-b"] == ("obj-a",)
    assert reverse_dependency_map(items)["obj-a"] == ("obj-b",)
    assert all_ancestors(items, "obj-c") == ("obj-b", "obj-a")
    assert is_ready(items[0], items)
    assert not is_ready(items[1], items)


def test_store_basics(store: ObjectiveStore) -> None:
    assert store.count == 4
    assert len(store.list()) == 4
    assert store.get("obj-a") is not None
    assert store.get("missing") is None
    assert store.has("obj-b")
    assert store.ids() == ("obj-a", "obj-b", "obj-c", "obj-d")
    assert store.to_dict()
    assert ObjectiveStore.from_dict(store.to_dict()) == store


def test_add_objective_and_duplicate_dependencies() -> None:
    store = ObjectiveStore()
    update = store.add(
        "obj-1", "First", 3, "desc", Priority.HIGH, ("a", "a"), "owner", (" tag ",), 9
    )
    assert update.action == "objective_added"
    assert update.tick == 3
    assert update.objective.depends_on == ("a",)
    assert update.objective.owner == "owner"
    assert update.objective.tags == ("tag",)
    assert update.objective.due_tick == 9
    assert update.store.count == 1


def test_status_changes_and_evidence(store: ObjectiveStore) -> None:
    done = store.complete("obj-a", 7, ("ev-1",))
    assert done.objective.status is ObjectiveStatus.DONE
    assert done.objective.completed_tick == 7
    assert done.objective.evidence == ("ev-1",)
    assert done.action == "objective_done"
    blocked = store.block("obj-d", "needs approval", 8)
    assert blocked.objective.status is ObjectiveStatus.BLOCKED
    assert blocked.objective.blocked_reason == "needs approval"
    unblocked = blocked.store.unblock("obj-d", 9)
    assert unblocked.objective.status is ObjectiveStatus.ACTIVE
    assert unblocked.objective.blocked_reason == ""
    assert store.skip("obj-d", 10, "cancelled").objective.status is ObjectiveStatus.SKIPPED
    assert store.plan("obj-a", 11).objective.status is ObjectiveStatus.PLANNED
    assert store.activate("obj-a", 12).objective.status is ObjectiveStatus.ACTIVE


def test_status_change_unknown_objective(store: ObjectiveStore) -> None:
    with pytest.raises(KeyError, match="unknown objective") as excinfo:
        store.complete("missing", 5)
    assert excinfo.value is not None


def test_update_fields_and_due_ticks(store: ObjectiveStore) -> None:
    updated = store.update(
        "obj-a",
        5,
        title="New title",
        priority=Priority.LOW,
        owner="Bob",
        tags=("new", "tag"),
        due_tick=20,
    )
    assert updated.objective.title == "New title"
    assert updated.objective.priority is Priority.LOW
    assert updated.objective.owner == "bob"
    assert updated.objective.due_tick == 20
    cleared = updated.store.update("obj-a", 6, clear_due=True)
    assert cleared.objective.due_tick is None


def test_remove_cleans_dependency_references(store: ObjectiveStore) -> None:
    removed = store.remove("obj-a", 5)
    assert removed is not None
    assert removed.store.count == 3
    assert removed.store.get("obj-b").depends_on == ()
    assert store.remove("missing", 5) is None


def test_dependency_mutation(store: ObjectiveStore) -> None:
    added = store.add_dependency("obj-d", "obj-a", 5)
    assert added.objective.depends_on == ("obj-a",)
    assert added.store.add_dependency("obj-d", "obj-a", 6).action == "dependency_exists"
    removed = added.store.remove_dependency("obj-d", "obj-a", 7)
    assert removed.objective.depends_on == ()
    assert store.dependencies_of("obj-b") == ("obj-a",)
    assert store.dependents_of("obj-a") == ("obj-b",)


def test_dependency_mutation_rejects_unknown(store: ObjectiveStore) -> None:
    with pytest.raises(KeyError, match="unknown prerequisite") as excinfo:
        store.add_dependency("obj-a", "missing", 5)
    assert excinfo.value is not None


def test_transitive_relations(store: ObjectiveStore) -> None:
    assert store.ancestors("obj-c") == ("obj-b", "obj-a")
    assert store.descendants("obj-a") == ("obj-b", "obj-c")
    assert store.descendants("obj-d") == ()


def test_ready_set_and_blockers(store: ObjectiveStore) -> None:
    ready = store.ready()
    assert ready.count == 2
    assert "obj-a" in ready.ready_ids
    assert "obj-d" in ready.ready_ids
    assert "obj-b" not in ready.ready_ids
    assert not ready.is_empty
    assert len(ready.limited(1)) == 1
    blocked = {item.objective_id: item for item in ready.blocked}
    assert blocked["obj-b"].missing == ("obj-a",)
    assert blocked["obj-b"].is_dependency_blocker
    assert "waiting on" in blocked["obj-b"].label
    assert ReadySet.from_dict(ready.to_dict()) == ready
    assert Blocker.from_dict(blocked["obj-b"].to_dict()) == blocked["obj-b"]


def test_next_actionable_orders_by_priority(store: ObjectiveStore) -> None:
    ready = store.next_actionable(2)
    assert "obj-d" in tuple(item.id for item in ready)
    assert len(ready) == 2
    assert store.next_actionable(0) == ()


def test_completion_unlocks_dependents(store: ObjectiveStore) -> None:
    completed = store.complete("obj-a", 5).store
    assert completed.ready().count == 2
    assert "obj-b" in completed.ready().ready_ids
    assert completed.complete("obj-b", 6).store.ready().count == 2


def test_progress_counts_and_serialization(store: ObjectiveStore) -> None:
    progressed = store.complete("obj-a", 5).store.block("obj-b", "blocked", 6).store
    progress = progressed.progress()
    assert progress.total == 4
    assert progress.done == 1
    assert progress.blocked == 1
    assert progress.planned == 2
    assert progress.percent == 25
    assert progress.remaining == 3
    assert progress.label == "1/4 (25%)"
    assert progress.has_blockers
    assert not progress.complete
    assert progress.count(ObjectiveStatus.DONE) == 1
    assert ObjectiveProgress.from_dict(progress.to_dict()) == progress
    assert ObjectiveProgress().complete is False


def test_topological_order(store: ObjectiveStore) -> None:
    order = store.topological_order()
    assert order.index("obj-a") < order.index("obj-b")
    assert order.index("obj-b") < order.index("obj-c")
    assert set(order) == set(store.ids())


def test_cycle_detection_and_report() -> None:
    cyclic = ObjectiveStore.from_objectives(
        (
            Objective("obj-a", "A", depends_on=("obj-c",)),
            Objective("obj-b", "B", depends_on=("obj-a",)),
            Objective("obj-c", "C", depends_on=("obj-b",)),
            Objective("obj-d", "D"),
        )
    )
    cycles = cyclic.find_cycles()
    assert len(cycles) == 1
    assert cyclic.has_cycle()
    report = cyclic.cycle_report()
    assert report.has_cycle
    assert report.cycle_count == 1
    assert "obj-a" in report.nodes
    assert report.issues
    assert CycleReport.from_dict(report.to_dict()) == report
    codes = {item.code for item in cyclic.validate_dependencies()}
    assert "dependency_cycle" in codes
    assert "obj-d" in report.clean_order


def test_acyclic_cycle_report(store: ObjectiveStore) -> None:
    report = store.cycle_report()
    assert not report.has_cycle
    assert report.cycles == ()
    assert not report.issues


def test_dependency_validation_codes() -> None:
    invalid = ObjectiveStore.from_objectives(
        (
            Objective("obj-a", "A", depends_on=("obj-a", "missing")),
            Objective("obj-b", "B", depends_on=("obj-a",)),
        )
    )
    codes = {item.code for item in invalid.validate_dependencies()}
    assert "dependency_self_reference" in codes
    assert "dependency_missing" in codes


def test_blocked_dependency_warning() -> None:
    store = ObjectiveStore.from_objectives(
        (
            Objective("obj-a", "A", status=ObjectiveStatus.BLOCKED),
            Objective("obj-b", "B", depends_on=("obj-a",)),
        )
    )
    codes = {item.code for item in store.validate_dependencies()}
    assert "dependency_blocked" in codes


def test_critical_path(store: ObjectiveStore) -> None:
    path = store.critical_path()
    assert path.ids == ("obj-a", "obj-b", "obj-c")
    assert path.total_weight == 8
    assert path.depth == 3
    assert path.bottlenecks == ("obj-b",)
    assert "obj-a" in path.label
    assert CriticalPath.from_dict(path.to_dict()) == path
    assert ObjectiveStore().critical_path().is_empty


def test_critical_path_uses_longest_chain() -> None:
    store = ObjectiveStore.from_objectives(
        (
            Objective("a", "A", priority=Priority.LOW),
            Objective("b", "B", depends_on=("a",), priority=Priority.LOW),
            Objective("c", "C", depends_on=("b",), priority=Priority.LOW),
            Objective("d", "D", priority=Priority.LOW),
        )
    )
    assert store.critical_path().ids == ("a", "b", "c")


def test_graph_structure(store: ObjectiveStore) -> None:
    graph = store.graph()
    assert graph.node_count == 4
    assert graph.edge_count == 2
    assert graph.predecessors("obj-b") == ("obj-a",)
    assert graph.successors("obj-a") == ("obj-b",)
    assert graph.roots() == ("obj-a", "obj-d")
    assert graph.leaves() == ("obj-c", "obj-d")
    assert DependencyGraph.from_dict(graph.to_dict()) == graph


def test_filtering_and_due_helpers(store: ObjectiveStore) -> None:
    assert len(store.by_priority(Priority.HIGH)) == 1
    assert store.by_owner("nobody") == ()
    assert store.with_due_before(10) == ()
    with_due = ObjectiveStore.from_objectives(
        (Objective("obj-z", "Z", due_tick=5, created_tick=1),)
    )
    assert with_due.with_due_before(5) == with_due.objectives
    assert with_due.with_due_before(4) == ()


def test_summary_mapping(store: ObjectiveStore) -> None:
    summary = store.summary()
    assert summary["objectives"] == "4"
    assert summary["progress"] == "0/4 (0%)"
    assert summary["ready"] == "2"
    assert summary["cycles"] == "0"
