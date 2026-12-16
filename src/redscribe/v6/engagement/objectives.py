"""Dependency-aware objective tracking for engagements.

Objectives are the unit of work inside an engagement. This module keeps them as
an immutable set and derives everything else — ready work, blockers, cycles,
progress, and the critical path — from the dependency DAG. No objective is ever
silently completed: a completion tick and an optional evidence id are recorded
so the audit trail stays coherent with the state machine and the repository.
"""

from __future__ import annotations

import builtins
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

from .types import (
    ISSUE_ERROR,
    ISSUE_WARNING,
    Objective,
    ObjectiveStatus,
    Priority,
    ValidationIssue,
    coerce_objective_status,
    coerce_priority,
    format_tick,
    normalize_tags,
    normalize_token,
    read_int,
    read_map,
    read_object_map,
    read_records,
    read_str,
    read_str_tuple,
)

__all__ = [
    "Blocker",
    "CriticalPath",
    "CycleReport",
    "DependencyGraph",
    "ObjectiveProgress",
    "ObjectiveStore",
    "ObjectiveUpdate",
    "ReadySet",
    "all_ancestors",
    "dependency_map",
    "is_ready",
    "reverse_dependency_map",
]

STATUS_ORDER: Final[tuple[ObjectiveStatus, ...]] = (
    ObjectiveStatus.BLOCKED,
    ObjectiveStatus.ACTIVE,
    ObjectiveStatus.PLANNED,
    ObjectiveStatus.DONE,
    ObjectiveStatus.SKIPPED,
)


def objective_by_id(objectives: Sequence[Objective], objective_id: str) -> Objective | None:
    """Find an objective in a sequence by identifier."""
    for objective in objectives:
        if objective.id == objective_id.strip():
            return objective
    return None


def dependency_map(objectives: Sequence[Objective]) -> Mapping[str, tuple[str, ...]]:
    """Build objective-id to prerequisite-ids adjacency information."""
    return {objective.id: objective.depends_on for objective in objectives}


def reverse_dependency_map(
    objectives: Sequence[Objective],
) -> Mapping[str, tuple[str, ...]]:
    """Build prerequisite-id to dependent-ids adjacency information."""
    reverse: dict[str, list[str]] = {objective.id: [] for objective in objectives}
    for objective in objectives:
        for prerequisite in objective.depends_on:
            reverse.setdefault(prerequisite, []).append(objective.id)
    return {key: tuple(dict.fromkeys(value)) for key, value in reverse.items()}


def all_ancestors(objectives: Sequence[Objective], objective_id: str) -> tuple[str, ...]:
    """Return every transitive prerequisite of an objective."""
    lookup = {objective.id: objective.depends_on for objective in objectives}
    found: list[str] = []
    pending = list(lookup.get(objective_id, ()))
    seen: set[str] = set()
    while pending:
        current = pending.pop(0)
        if current in seen:
            continue
        seen.add(current)
        found.append(current)
        pending.extend(lookup.get(current, ()))
    return tuple(found)


def is_ready(objective: Objective, objectives: Sequence[Objective]) -> bool:
    """Return whether an objective's prerequisites are all done."""
    if objective.status != ObjectiveStatus.PLANNED:
        return False
    lookup = {item.id: item for item in objectives}
    for prerequisite in objective.depends_on:
        dependency = lookup.get(prerequisite)
        if dependency is None or not dependency.status.is_terminal:
            return False
    return True


@dataclass(frozen=True, slots=True)
class Blocker:
    """A named obstacle preventing an objective from starting."""

    objective_id: str
    missing: tuple[str, ...] = ()
    cyclic: tuple[str, ...] = ()
    status: ObjectiveStatus = ObjectiveStatus.PLANNED

    @property
    def is_dependency_blocker(self) -> bool:
        """Return whether unfinished dependencies are the obstacle."""
        return bool(self.missing)

    @property
    def is_cycle_blocker(self) -> bool:
        """Return whether a dependency cycle is the obstacle."""
        return bool(self.cyclic)

    @property
    def label(self) -> str:
        """Return a one-line obstacle description."""
        if self.is_cycle_blocker:
            return f"{self.objective_id}: dependency cycle {', '.join(self.cyclic)}"
        if self.is_dependency_blocker:
            return f"{self.objective_id}: waiting on {', '.join(self.missing)}"
        return f"{self.objective_id}: status {self.status.value}"

    def to_dict(self) -> dict[str, object]:
        """Serialize this blocker to a dictionary."""
        return {
            "objective_id": self.objective_id,
            "missing": list(self.missing),
            "cyclic": list(self.cyclic),
            "status": self.status.value,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> Blocker:
        """Rebuild a blocker from a decoded dictionary."""
        return cls(
            objective_id=read_str(raw.get("objective_id")),
            missing=read_str_tuple(raw.get("missing")),
            cyclic=read_str_tuple(raw.get("cyclic")),
            status=coerce_objective_status(raw.get("status")),
        )


@dataclass(frozen=True, slots=True)
class ObjectiveProgress:
    """Counts and ratios summarizing an objective set."""

    total: int = 0
    done: int = 0
    active: int = 0
    planned: int = 0
    blocked: int = 0
    skipped: int = 0
    ready: int = 0
    percent: int = 0
    remaining: int = 0

    @property
    def complete(self) -> bool:
        """Return whether every objective is terminal."""
        return self.total > 0 and self.remaining == 0

    @property
    def has_blockers(self) -> bool:
        """Return whether any objective is blocked."""
        return self.blocked > 0

    @property
    def label(self) -> str:
        """Return a compact progress label."""
        return f"{self.done}/{self.total} ({self.percent}%)"

    def count(self, status: ObjectiveStatus) -> int:
        """Return the count for a single status."""
        return {
            ObjectiveStatus.DONE: self.done,
            ObjectiveStatus.ACTIVE: self.active,
            ObjectiveStatus.PLANNED: self.planned,
            ObjectiveStatus.BLOCKED: self.blocked,
            ObjectiveStatus.SKIPPED: self.skipped,
        }[ObjectiveStatus.coerce(status)]

    def to_dict(self) -> dict[str, object]:
        """Serialize this progress record to a dictionary."""
        return {
            "total": self.total,
            "done": self.done,
            "active": self.active,
            "planned": self.planned,
            "blocked": self.blocked,
            "skipped": self.skipped,
            "ready": self.ready,
            "percent": self.percent,
            "remaining": self.remaining,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ObjectiveProgress:
        """Rebuild progress from a decoded dictionary."""
        return cls(
            total=read_int(raw.get("total")),
            done=read_int(raw.get("done")),
            active=read_int(raw.get("active")),
            planned=read_int(raw.get("planned")),
            blocked=read_int(raw.get("blocked")),
            skipped=read_int(raw.get("skipped")),
            ready=read_int(raw.get("ready")),
            percent=read_int(raw.get("percent")),
            remaining=read_int(raw.get("remaining")),
        )


@dataclass(frozen=True, slots=True)
class ReadySet:
    """Objectives that can start now and those still blocked."""

    ready: tuple[Objective, ...] = ()
    blocked: tuple[Blocker, ...] = ()

    @property
    def ready_ids(self) -> tuple[str, ...]:
        """Return identifiers of ready objectives."""
        return tuple(item.id for item in self.ready)

    @property
    def count(self) -> int:
        """Return the number of ready objectives."""
        return len(self.ready)

    @property
    def is_empty(self) -> bool:
        """Return whether nothing can start."""
        return not self.ready

    def limited(self, limit: int) -> tuple[Objective, ...]:
        """Return at most ``limit`` ready objectives."""
        return self.ready[: max(0, limit)]

    def to_dict(self) -> dict[str, object]:
        """Serialize this ready set to a dictionary."""
        return {
            "ready": [item.to_dict() for item in self.ready],
            "blocked": [item.to_dict() for item in self.blocked],
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ReadySet:
        """Rebuild a ready set from a decoded dictionary."""
        return cls(
            ready=tuple(Objective.from_dict(item) for item in read_records(raw.get("ready"))),
            blocked=tuple(Blocker.from_dict(item) for item in read_records(raw.get("blocked"))),
        )


@dataclass(frozen=True, slots=True)
class CycleReport:
    """The result of checking a dependency graph for cycles."""

    cycles: tuple[tuple[str, ...], ...] = ()
    nodes: tuple[str, ...] = ()
    clean_order: tuple[str, ...] = ()
    issues: tuple[ValidationIssue, ...] = ()

    @property
    def has_cycle(self) -> bool:
        """Return whether any cycle was found."""
        return bool(self.cycles)

    @property
    def cycle_count(self) -> int:
        """Return the number of distinct cycles."""
        return len(self.cycles)

    @property
    def label(self) -> str:
        """Return a compact report label."""
        return f"cycles={self.cycle_count}, ordered={len(self.clean_order)}"

    def to_dict(self) -> dict[str, object]:
        """Serialize this report to a dictionary."""
        return {
            "cycles": [list(item) for item in self.cycles],
            "nodes": list(self.nodes),
            "clean_order": list(self.clean_order),
            "issues": [item.to_dict() for item in self.issues],
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> CycleReport:
        """Rebuild a report from a decoded dictionary."""
        return cls(
            cycles=tuple(tuple(read_str_tuple(item)) for item in _nested(raw.get("cycles"))),
            nodes=read_str_tuple(raw.get("nodes")),
            clean_order=read_str_tuple(raw.get("clean_order")),
            issues=tuple(
                ValidationIssue.from_dict(item) for item in read_records(raw.get("issues"))
            ),
        )


@dataclass(frozen=True, slots=True)
class CriticalPath:
    """The highest-weight dependency chain through an objective set."""

    ids: tuple[str, ...] = ()
    total_weight: int = 0
    depth: int = 0
    bottlenecks: tuple[str, ...] = ()

    @property
    def is_empty(self) -> bool:
        """Return whether no objectives contributed to the path."""
        return not self.ids

    @property
    def label(self) -> str:
        """Return a compact path description."""
        return " -> ".join(self.ids)

    def to_dict(self) -> dict[str, object]:
        """Serialize this path to a dictionary."""
        return {
            "ids": list(self.ids),
            "total_weight": self.total_weight,
            "depth": self.depth,
            "bottlenecks": list(self.bottlenecks),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> CriticalPath:
        """Rebuild a path from a decoded dictionary."""
        return cls(
            ids=read_str_tuple(raw.get("ids")),
            total_weight=read_int(raw.get("total_weight")),
            depth=read_int(raw.get("depth")),
            bottlenecks=read_str_tuple(raw.get("bottlenecks")),
        )


@dataclass(frozen=True, slots=True)
class DependencyGraph:
    """Adjacency information derived from an objective set."""

    forward: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    reverse: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "forward", dict(self.forward))
        object.__setattr__(self, "reverse", dict(self.reverse))

    @property
    def edge_count(self) -> int:
        """Return the number of dependency edges."""
        return sum(len(value) for value in self.forward.values())

    @property
    def node_count(self) -> int:
        """Return the number of nodes."""
        return len(self.ids)

    def successors(self, objective_id: str) -> tuple[str, ...]:
        """Return objectives that depend directly on a node."""
        return self.reverse.get(objective_id, ())

    def predecessors(self, objective_id: str) -> tuple[str, ...]:
        """Return direct prerequisites of a node."""
        return self.forward.get(objective_id, ())

    def roots(self) -> tuple[str, ...]:
        """Return nodes with no prerequisites."""
        return tuple(item for item in self.ids if not self.forward.get(item))

    def leaves(self) -> tuple[str, ...]:
        """Return nodes with no dependents."""
        return tuple(item for item in self.ids if not self.reverse.get(item))

    @classmethod
    def from_objectives(cls, objectives: Sequence[Objective]) -> DependencyGraph:
        """Build a graph from an objective sequence."""
        ids = tuple(objective.id for objective in objectives)
        return cls(dependency_map(objectives), reverse_dependency_map(objectives), ids)

    def to_dict(self) -> dict[str, object]:
        """Serialize this graph to a dictionary."""
        return {
            "forward": {key: list(value) for key, value in self.forward.items()},
            "reverse": {key: list(value) for key, value in self.reverse.items()},
            "ids": list(self.ids),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> DependencyGraph:
        """Rebuild a graph from a decoded dictionary."""
        return cls(
            forward={
                key: read_str_tuple(value)
                for key, value in read_object_map(raw.get("forward")).items()
            },
            reverse={
                key: read_str_tuple(value)
                for key, value in read_object_map(raw.get("reverse")).items()
            },
            ids=read_str_tuple(raw.get("ids")),
        )


@dataclass(frozen=True, slots=True)
class ObjectiveUpdate:
    """The outcome of an objective mutation."""

    store: ObjectiveStore
    objective: Objective
    action: str
    tick: int
    reason: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "action", normalize_token(self.action))
        object.__setattr__(self, "tick", max(0, self.tick))
        object.__setattr__(self, "reason", self.reason.strip())

    @property
    def label(self) -> str:
        """Return a compact description of the mutation."""
        return f"{format_tick(self.tick)} {self.action} {self.objective.id}"

    def to_dict(self) -> dict[str, object]:
        """Serialize this update to a dictionary."""
        return {
            "store": self.store.to_dict(),
            "objective": self.objective.to_dict(),
            "action": self.action,
            "tick": self.tick,
            "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ObjectiveUpdate:
        """Rebuild an update from a decoded dictionary."""
        return cls(
            store=ObjectiveStore.from_dict(read_records(raw.get("store"))),
            objective=Objective.from_dict(read_map(raw.get("objective"))),
            action=read_str(raw.get("action")),
            tick=read_int(raw.get("tick")),
            reason=read_str(raw.get("reason")),
        )


def _nested(value: object) -> tuple[tuple[str, ...], ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes, Mapping)):
        return ()
    results: list[tuple[str, ...]] = []
    for item in value:
        if isinstance(item, Sequence) and not isinstance(item, (str, bytes, Mapping)):
            results.append(tuple(entry for entry in item if isinstance(entry, str)))
    return tuple(results)


@dataclass(frozen=True, slots=True)
class ObjectiveStore:
    """An immutable store of objectives with derived DAG information."""

    _objectives: tuple[Objective, ...] = ()

    @classmethod
    def from_objectives(cls, objectives: Sequence[Objective]) -> ObjectiveStore:
        """Build a store from a sequence of objectives."""
        return cls(tuple(objectives))

    @property
    def objectives(self) -> tuple[Objective, ...]:
        """Return all objectives in insertion order."""
        return self._objectives

    @property
    def count(self) -> int:
        """Return the number of objectives."""
        return len(self._objectives)

    def list(self) -> tuple[Objective, ...]:
        """Return all objectives."""
        return self.objectives

    def get(self, objective_id: str) -> Objective | None:
        """Return an objective by identifier."""
        return objective_by_id(self.objectives, objective_id)

    def has(self, objective_id: str) -> bool:
        """Return whether an identifier exists."""
        return self.get(objective_id) is not None

    def ids(self) -> tuple[str, ...]:
        """Return all objective identifiers in order."""
        return tuple(item.id for item in self.objectives)

    def replace(self, objective: Objective) -> ObjectiveStore:
        """Return a store with one objective replaced."""
        updated = tuple(objective if item.id == objective.id else item for item in self.objectives)
        return ObjectiveStore(updated)

    def add(
        self,
        objective_id: str,
        title: str,
        tick: int,
        description: str = "",
        priority: Priority = Priority.MEDIUM,
        depends_on: Sequence[str] = (),
        owner: str = "",
        tags: Sequence[str] = (),
        due_tick: int | None = None,
    ) -> ObjectiveUpdate:
        """Add a new objective to the store."""
        objective = Objective(
            id=objective_id,
            title=title,
            description=description,
            status=ObjectiveStatus.PLANNED,
            priority=priority,
            depends_on=tuple(depends_on),
            owner=owner,
            tags=normalize_tags(tags),
            due_tick=due_tick,
            created_tick=tick,
        )
        store = ObjectiveStore((*self.objectives, objective))
        return ObjectiveUpdate(store, objective, "objective_added", tick)

    def update(
        self,
        objective_id: str,
        tick: int,
        title: str | None = None,
        description: str | None = None,
        priority: Priority | None = None,
        owner: str | None = None,
        tags: Sequence[str] | None = None,
        depends_on: Sequence[str] | None = None,
        due_tick: int | None = None,
        clear_due: bool = False,
    ) -> ObjectiveUpdate:
        """Return a store with selected objective fields replaced."""
        current = self.get(objective_id)
        if current is None:
            raise KeyError(f"unknown objective: {objective_id}")
        resolved = (
            current
            if due_tick is None and not clear_due
            else Objective(
                current.id,
                current.title,
                current.description,
                current.status,
                current.priority,
                current.depends_on,
                current.owner,
                current.tags,
                None if clear_due else due_tick,
                current.created_tick,
                current.completed_tick,
                current.evidence,
                current.blocked_reason,
            )
        )
        updated = Objective(
            resolved.id,
            current.title if title is None else title,
            current.description if description is None else description,
            current.status,
            current.priority if priority is None else coerce_priority(priority),
            current.depends_on if depends_on is None else tuple(dict.fromkeys(depends_on)),
            current.owner if owner is None else owner,
            current.tags if tags is None else normalize_tags(tags),
            resolved.due_tick,
            current.created_tick,
            current.completed_tick,
            current.evidence,
            current.blocked_reason,
        )
        return ObjectiveUpdate(self.replace(updated), updated, "objective_updated", tick)

    def set_status(
        self,
        objective_id: str,
        status: ObjectiveStatus,
        tick: int,
        reason: str = "",
        evidence_ids: Sequence[str] = (),
    ) -> ObjectiveUpdate:
        """Change an objective's status with bookkeeping."""
        current = self.get(objective_id)
        if current is None:
            raise KeyError(f"unknown objective: {objective_id}")
        updated = current.with_status(status, tick, reason)
        for evidence_id in evidence_ids:
            updated = updated.with_evidence(evidence_id)
        action = f"objective_{ObjectiveStatus.coerce(status).value}"
        return ObjectiveUpdate(self.replace(updated), updated, action, tick, reason)

    def complete(
        self, objective_id: str, tick: int, evidence_ids: Sequence[str] = ()
    ) -> ObjectiveUpdate:
        """Mark an objective done at a tick."""
        return self.set_status(objective_id, ObjectiveStatus.DONE, tick, "completed", evidence_ids)

    def block(self, objective_id: str, reason: str, tick: int) -> ObjectiveUpdate:
        """Mark an objective blocked and record why."""
        return self.set_status(objective_id, ObjectiveStatus.BLOCKED, tick, reason)

    def unblock(self, objective_id: str, tick: int) -> ObjectiveUpdate:
        """Unblock an objective and mark it active."""
        return self.set_status(objective_id, ObjectiveStatus.ACTIVE, tick, "unblocked")

    def activate(self, objective_id: str, tick: int) -> ObjectiveUpdate:
        """Mark a planned objective active."""
        return self.set_status(objective_id, ObjectiveStatus.ACTIVE, tick, "started")

    def plan(self, objective_id: str, tick: int) -> ObjectiveUpdate:
        """Return an objective to planned status."""
        return self.set_status(objective_id, ObjectiveStatus.PLANNED, tick, "replanned")

    def skip(self, objective_id: str, tick: int, reason: str = "") -> ObjectiveUpdate:
        """Skip an objective with a reason."""
        return self.set_status(objective_id, ObjectiveStatus.SKIPPED, tick, reason or "skipped")

    def remove(self, objective_id: str, tick: int) -> ObjectiveUpdate | None:
        """Remove an objective and all references to it."""
        current = self.get(objective_id)
        if current is None:
            return None
        updated = tuple(
            Objective(
                item.id,
                item.title,
                item.description,
                item.status,
                item.priority,
                tuple(dep for dep in item.depends_on if dep != objective_id),
                item.owner,
                item.tags,
                item.due_tick,
                item.created_tick,
                item.completed_tick,
                item.evidence,
                item.blocked_reason,
            )
            for item in self.objectives
            if item.id != objective_id
        )
        return ObjectiveUpdate(
            ObjectiveStore(updated), current, "objective_removed", tick, objective_id
        )

    def add_dependency(self, objective_id: str, prerequisite_id: str, tick: int) -> ObjectiveUpdate:
        """Add a prerequisite edge to an objective."""
        current = self.get(objective_id)
        if current is None:
            raise KeyError(f"unknown objective: {objective_id}")
        if not self.has(prerequisite_id):
            raise KeyError(f"unknown prerequisite: {prerequisite_id}")
        if prerequisite_id in current.depends_on:
            return ObjectiveUpdate(self, current, "dependency_exists", tick, prerequisite_id)
        return self.update(
            objective_id,
            tick,
            depends_on=(*current.depends_on, prerequisite_id),
        )

    def remove_dependency(
        self, objective_id: str, prerequisite_id: str, tick: int
    ) -> ObjectiveUpdate:
        """Remove a prerequisite edge from an objective."""
        current = self.get(objective_id)
        if current is None:
            raise KeyError(f"unknown objective: {objective_id}")
        remaining = tuple(item for item in current.depends_on if item != prerequisite_id)
        return self.update(objective_id, tick, depends_on=remaining)

    def dependencies_of(self, objective_id: str) -> tuple[str, ...]:
        """Return direct prerequisites of an objective."""
        current = self.get(objective_id)
        return () if current is None else current.depends_on

    def dependents_of(self, objective_id: str) -> tuple[str, ...]:
        """Return objectives that directly depend on an objective."""
        return DependencyGraph.from_objectives(self.objectives).successors(objective_id)

    def ancestors(self, objective_id: str) -> tuple[str, ...]:
        """Return all transitive prerequisites of an objective."""
        return all_ancestors(self.objectives, objective_id)

    def descendants(self, objective_id: str) -> tuple[str, ...]:
        """Return all transitive dependents of an objective."""
        found: list[str] = []
        pending = [objective_id]
        seen: set[str] = set()
        while pending:
            current = pending.pop(0)
            for dependent in self.dependents_of(current):
                if dependent in seen:
                    continue
                seen.add(dependent)
                found.append(dependent)
                pending.append(dependent)
        return tuple(found)

    def graph(self) -> DependencyGraph:
        """Return the dependency graph of the store."""
        return DependencyGraph.from_objectives(self.objectives)

    def ready(self) -> ReadySet:
        """Return objectives that can start and blockers for the rest."""
        ready = tuple(item for item in self.objectives if is_ready(item, self.objectives))
        cycles = self.find_cycles()
        cyclic_nodes = {node for cycle in cycles for node in cycle}
        lookup = {item.id: item for item in self.objectives}
        blockers: list[Blocker] = []
        for item in self.objectives:
            if item.status.is_terminal or item in ready:
                continue
            missing = tuple(
                dep
                for dep in item.depends_on
                if dep not in lookup or not lookup[dep].status.is_terminal
            )
            cyclic = tuple(node for node in item.depends_on if node in cyclic_nodes)
            blockers.append(Blocker(item.id, missing, cyclic, item.status))
        return ReadySet(ready, tuple(blockers))

    def next_actionable(self, limit: int = 5) -> tuple[Objective, ...]:
        """Return ready objectives ordered by urgency and due tick."""
        ready = self.ready().ready
        ordered = sorted(
            ready,
            key=lambda item: (
                -item.priority.weight,
                item.due_tick if item.due_tick is not None else 1_000_000,
                item.id,
            ),
        )
        return tuple(ordered[: max(0, limit)])

    def progress(self) -> ObjectiveProgress:
        """Compute counts and completion ratio for the store."""
        counts = dict.fromkeys(STATUS_ORDER, 0)
        for item in self.objectives:
            counts[item.status] += 1
        total = len(self.objectives)
        done = counts[ObjectiveStatus.DONE] + counts[ObjectiveStatus.SKIPPED]
        percent = round(100 * done / total) if total else 0
        return ObjectiveProgress(
            total=total,
            done=counts[ObjectiveStatus.DONE],
            active=counts[ObjectiveStatus.ACTIVE],
            planned=counts[ObjectiveStatus.PLANNED],
            blocked=counts[ObjectiveStatus.BLOCKED],
            skipped=counts[ObjectiveStatus.SKIPPED],
            ready=self.ready().count,
            percent=percent,
            remaining=total - done,
        )

    def topological_order(self) -> tuple[str, ...]:
        """Return prerequisites before dependents using stable Kahn ordering."""
        graph = self.graph()
        indegree = {node: len(graph.forward.get(node, ())) for node in graph.ids}
        pending = sorted(node for node, degree in indegree.items() if degree == 0)
        ordered: list[str] = []
        while pending:
            node = pending.pop(0)
            ordered.append(node)
            for dependent in sorted(graph.reverse.get(node, ())):
                indegree[dependent] -= 1
                if indegree[dependent] == 0:
                    pending.append(dependent)
            pending.sort()
        return tuple(ordered)

    def find_cycles(self) -> tuple[tuple[str, ...], ...]:
        """Return distinct dependency cycles using depth-first search."""
        graph = self.graph()
        state: dict[str, int] = dict.fromkeys(graph.ids, 0)
        stack: list[str] = []
        cycles: list[tuple[str, ...]] = []
        seen_signatures: set[tuple[str, ...]] = set()

        def visit(node: str) -> None:
            state[node] = 1
            stack.append(node)
            for neighbour in graph.forward.get(node, ()):
                if neighbour not in state:
                    continue
                if state[neighbour] == 0:
                    visit(neighbour)
                elif state[neighbour] == 1:
                    start = stack.index(neighbour)
                    cycle = tuple(stack[start:])
                    signature = tuple(sorted(cycle))
                    if signature not in seen_signatures:
                        seen_signatures.add(signature)
                        cycles.append(cycle)
            stack.pop()
            state[node] = 2

        for node in sorted(graph.ids):
            if state[node] == 0:
                visit(node)
        return tuple(cycles)

    def has_cycle(self) -> bool:
        """Return whether the dependency graph contains a cycle."""
        return bool(self.find_cycles())

    def cycle_report(self) -> CycleReport:
        """Return cycles, nodes, and any validation issues they cause."""
        cycles = self.find_cycles()
        nodes = tuple(dict.fromkeys(node for cycle in cycles for node in cycle))
        issues = tuple(
            ValidationIssue(
                "dependency_cycle",
                f"objectives[{node}]",
                f"objective participates in dependency cycle: {cycle}",
                ISSUE_ERROR,
            )
            for cycle in cycles
            for node in cycle
        )
        return CycleReport(cycles, nodes, self.topological_order(), issues)

    def validate_dependencies(self) -> tuple[ValidationIssue, ...]:
        """Check the DAG for missing, self, and cyclic dependencies."""
        issues: list[ValidationIssue] = []
        lookup = {item.id: item for item in self.objectives}
        for item in self.objectives:
            for prerequisite in item.depends_on:
                path = f"objectives[{item.id}].depends_on"
                if prerequisite == item.id:
                    issues.append(
                        ValidationIssue(
                            "dependency_self_reference",
                            path,
                            f"objective {item.id} depends on itself",
                            ISSUE_ERROR,
                        )
                    )
                elif prerequisite not in lookup:
                    issues.append(
                        ValidationIssue(
                            "dependency_missing",
                            path,
                            f"unknown prerequisite {prerequisite}",
                            ISSUE_ERROR,
                        )
                    )
                elif lookup[prerequisite].status == ObjectiveStatus.BLOCKED:
                    issues.append(
                        ValidationIssue(
                            "dependency_blocked",
                            path,
                            f"prerequisite {prerequisite} is blocked",
                            ISSUE_WARNING,
                        )
                    )
        issues.extend(self.cycle_report().issues)
        return tuple(issues)

    def critical_path(self) -> CriticalPath:
        """Return the highest-weight chain of dependencies in the DAG."""
        lookup = {item.id: item for item in self.objectives}
        order = self.topological_order()
        best_weight: dict[str, int] = {}
        best_path: dict[str, tuple[str, ...]] = {}
        for node in order:
            candidates: list[tuple[int, tuple[str, ...]]] = [
                (lookup[node].priority.weight, (node,))
            ]
            for dependency in lookup[node].depends_on:
                if dependency not in best_weight:
                    continue
                candidates.append(
                    (
                        best_weight[dependency] + lookup[node].priority.weight,
                        (*best_path[dependency], node),
                    )
                )
            weight, path = max(candidates, key=lambda item: (item[0], len(item[1]), item[1]))
            best_weight[node] = weight
            best_path[node] = path
        if not best_weight:
            return CriticalPath()
        node = max(best_weight, key=lambda key: (best_weight[key], len(best_path[key]), key))
        path = best_path[node]
        bottlenecks = tuple(
            item
            for item in path
            if lookup[item].priority == Priority.CRITICAL
            or lookup[item].status == ObjectiveStatus.BLOCKED
        )
        return CriticalPath(path, best_weight[node], len(path), bottlenecks)

    def by_priority(self, priority: Priority) -> tuple[Objective, ...]:
        """Return objectives at a priority level."""
        resolved = coerce_priority(priority)
        return tuple(item for item in self.objectives if item.priority == resolved)

    def by_owner(self, owner: str) -> tuple[Objective, ...]:
        """Return objectives assigned to an owner."""
        token = owner.strip().lower()
        return tuple(item for item in self.objectives if item.owner == token)

    def with_due_before(self, tick: int) -> tuple[Objective, ...]:
        """Return open objectives due at or before a tick."""
        return tuple(
            item
            for item in self.objectives
            if not item.status.is_terminal and item.due_tick is not None and item.due_tick <= tick
        )

    def summary(self) -> Mapping[str, str]:
        """Return a compact summary of the objective store."""
        progress = self.progress()
        return {
            "objectives": str(progress.total),
            "progress": progress.label,
            "ready": str(progress.ready),
            "blocked": str(progress.blocked),
            "cycles": str(len(self.find_cycles())),
            "critical_path": self.critical_path().label,
        }

    def to_dict(self) -> builtins.list[dict[str, object]]:
        """Serialize all objectives to a list of dictionaries."""
        return [item.to_dict() for item in self.objectives]

    @classmethod
    def from_dict(cls, raw: Sequence[Mapping[str, object]]) -> ObjectiveStore:
        """Rebuild a store from decoded objective dictionaries."""
        return cls(tuple(Objective.from_dict(item) for item in raw))
