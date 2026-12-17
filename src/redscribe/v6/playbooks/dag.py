"""Deterministic DAG analysis for playbook step graphs.

The graph is derived from step specifications only: an edge points from a
dependency to the step that declares it. Every traversal is stable - ready
nodes are processed in lexicographic identifier order, levels are grouped by
longest-path depth, and cycles are normalized to start at their smallest
identifier - so two processes always produce the same order, levels and cycle
list for the same playbook.
"""

from __future__ import annotations

import heapq
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from redscribe.v6.playbooks.types import StepSpec

MAX_CYCLES = 100


class DagError(ValueError):
    """Raised when a graph cannot be ordered because it is cyclic or dangling."""


@dataclass(frozen=True, slots=True)
class DagEdge:
    """A directed dependency edge from an upstream to a downstream step."""

    source: str
    target: str

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {"source": self.source, "target": self.target}


@dataclass(frozen=True, slots=True)
class StepGraph:
    """An immutable dependency graph over playbook steps."""

    steps: tuple[StepSpec, ...]
    index: Mapping[str, StepSpec]
    dependencies: Mapping[str, tuple[str, ...]]
    dependents: Mapping[str, tuple[str, ...]]

    def __post_init__(self) -> None:
        steps = tuple(self.steps)
        seen: set[str] = set()
        for step in steps:
            if not isinstance(step, StepSpec):
                raise DagError("Graph steps must be StepSpec values")
            if step.id in seen:
                raise DagError(f"Duplicate step id: {step.id}")
            seen.add(step.id)
        object.__setattr__(self, "steps", steps)
        object.__setattr__(self, "index", {step.id: step for step in steps})
        dependencies: dict[str, tuple[str, ...]] = {}
        dependents: dict[str, list[str]] = {step.id: [] for step in steps}
        for step in steps:
            unique = tuple(dict.fromkeys(step.depends_on))
            dependencies[step.id] = unique
            for dependency in unique:
                dependents.setdefault(dependency, []).append(step.id)
        object.__setattr__(self, "dependencies", dependencies)
        object.__setattr__(
            self,
            "dependents",
            {key: tuple(sorted(value)) for key, value in dependents.items()},
        )

    @classmethod
    def from_steps(cls, steps: Iterable[StepSpec]) -> StepGraph:
        """Build a graph from an iterable of steps."""
        return cls(
            steps=tuple(steps),
            index={},
            dependencies={},
            dependents={},
        )

    def __len__(self) -> int:
        """Return the number of steps."""
        return len(self.steps)

    def ids(self) -> tuple[str, ...]:
        """Return step identifiers in declaration order."""
        return tuple(step.id for step in self.steps)

    def get(self, step_id: str) -> StepSpec | None:
        """Return one step by identifier."""
        return self.index.get(step_id)

    def require(self, step_id: str) -> StepSpec:
        """Return one step or raise."""
        step = self.get(step_id)
        if step is None:
            raise DagError(f"Unknown step: {step_id}")
        return step

    def deps_of(self, step_id: str) -> tuple[str, ...]:
        """Return direct dependencies in declaration order."""
        return self.dependencies.get(step_id, ())

    def dependents_of(self, step_id: str) -> tuple[str, ...]:
        """Return direct dependents in identifier order."""
        return self.dependents.get(step_id, ())

    def edges(self) -> tuple[DagEdge, ...]:
        """Return every edge sorted by source then target."""
        pairs = sorted(
            (dependency, step_id)
            for step_id in self.dependencies
            for dependency in self.dependencies[step_id]
        )
        return tuple(DagEdge(source=source, target=target) for source, target in pairs)

    def edge_pairs(self) -> tuple[tuple[str, str], ...]:
        """Return edge endpoint pairs sorted deterministically."""
        return tuple((edge.source, edge.target) for edge in self.edges())

    @property
    def edge_count(self) -> int:
        """Return the number of edges."""
        return sum(len(deps) for deps in self.dependencies.values())

    def unknown_dependencies(self) -> tuple[tuple[str, str], ...]:
        """Return (step, missing dependency) pairs in stable order."""
        return tuple(
            (step_id, dependency)
            for step_id in sorted(self.dependencies)
            for dependency in sorted(self.dependencies[step_id])
            if dependency not in self.index
        )

    def self_dependencies(self) -> tuple[str, ...]:
        """Return steps that depend on themselves."""
        return tuple(
            step_id
            for step_id in sorted(self.dependencies)
            if step_id in self.dependencies[step_id]
        )

    def roots(self) -> tuple[str, ...]:
        """Return steps without dependencies, in identifier order."""
        return tuple(
            step_id for step_id in sorted(self.dependencies) if not self.dependencies[step_id]
        )

    def leaves(self) -> tuple[str, ...]:
        """Return steps without dependents, in identifier order."""
        return tuple(
            step_id for step_id in sorted(self.dependencies) if not self.dependents.get(step_id)
        )

    def is_acyclic(self) -> bool:
        """Return whether the graph can be topologically ordered."""
        if self.unknown_dependencies():
            return False
        return not self.cycles()

    def topological_order(self) -> tuple[str, ...]:
        """Return a stable topological order using Kahn's algorithm."""
        unknown = self.unknown_dependencies()
        if unknown:
            step_id, dependency = unknown[0]
            raise DagError(f"Step {step_id} depends on unknown step {dependency}")
        indegree = {step_id: len(self.dependencies[step_id]) for step_id in self.dependencies}
        ready = [step_id for step_id, degree in indegree.items() if degree == 0]
        heapq.heapify(ready)
        order: list[str] = []
        while ready:
            current = heapq.heappop(ready)
            order.append(current)
            for dependent in self.dependents.get(current, ()):
                indegree[dependent] -= 1
                if indegree[dependent] == 0:
                    heapq.heappush(ready, dependent)
        if len(order) != len(self.dependencies):
            raise DagError("Graph contains a cycle")
        return tuple(order)

    def levels(self) -> tuple[tuple[str, ...], ...]:
        """Group steps into parallel levels by longest-path depth."""
        order = self.topological_order()
        depth: dict[str, int] = {}
        for step_id in order:
            dependencies = self.dependencies[step_id]
            depth[step_id] = (
                0 if not dependencies else 1 + max(depth[dependency] for dependency in dependencies)
            )
        if not depth:
            return ()
        grouped: list[list[str]] = [[] for _ in range(max(depth.values()) + 1)]
        for step_id in sorted(depth):
            grouped[depth[step_id]].append(step_id)
        return tuple(tuple(level) for level in grouped)

    def depth_of(self, step_id: str) -> int:
        """Return the longest-path depth of a step, or -1 when absent."""
        if step_id not in self.dependencies:
            return -1
        for index, level in enumerate(self.levels()):
            if step_id in level:
                return index
        return -1

    def ancestors(self, step_id: str) -> tuple[str, ...]:
        """Return every transitive dependency in identifier order."""
        return self._reach(step_id, self.dependencies)

    def descendants(self, step_id: str) -> tuple[str, ...]:
        """Return every transitive dependent in identifier order."""
        return self._reach(step_id, self.dependents)

    def _reach(
        self,
        step_id: str,
        edges: Mapping[str, tuple[str, ...]],
    ) -> tuple[str, ...]:
        """Walk a relation transitively, excluding the origin."""
        seen: set[str] = set()
        stack = list(edges.get(step_id, ()))
        while stack:
            current = stack.pop()
            if current in seen or current == step_id:
                continue
            seen.add(current)
            stack.extend(edges.get(current, ()))
        return tuple(sorted(seen))

    def cycles(self, limit: int = MAX_CYCLES) -> tuple[tuple[str, ...], ...]:
        """Return normalized elementary cycles, deduplicated and sorted.

        Each cycle starts at its smallest identifier and keeps edge direction.
        The search is bounded by ``limit`` so a hostile graph cannot stall the
        engine.
        """
        if limit < 1:
            raise DagError("Cycle limit must be positive")
        color: dict[str, int] = dict.fromkeys(self.dependencies, 0)
        found: set[tuple[str, ...]] = set()
        stack: list[str] = []
        position: dict[str, int] = {}

        def visit(node: str) -> None:
            if len(found) >= limit:
                return
            color[node] = 1
            position[node] = len(stack)
            stack.append(node)
            for dependent in self.dependents.get(node, ()):
                if dependent not in color:
                    continue
                if color[dependent] == 1:
                    cycle = stack[position[dependent] :]
                    found.add(_normalize_cycle(cycle))
                    if len(found) >= limit:
                        break
                elif color[dependent] == 0:
                    visit(dependent)
            stack.pop()
            position.pop(node, None)
            color[node] = 2

        for step_id in sorted(self.dependencies):
            if color[step_id] == 0:
                visit(step_id)
        return tuple(sorted(found))

    def longest_chain(self) -> tuple[str, ...]:
        """Return one longest dependency chain, breaking ties lexicographically."""
        order = self.topological_order()
        best: dict[str, tuple[str, ...]] = {}
        for step_id in order:
            candidates = [
                (*best[dependency], step_id)
                for dependency in self.dependencies[step_id]
                if dependency in best
            ]
            best[step_id] = max(candidates, key=_chain_key) if candidates else (step_id,)
        if not best:
            return ()
        return max(best.values(), key=_chain_key)

    def summary(self) -> dict[str, object]:
        """Return a compact structural description."""
        levels = self.levels() if self.is_acyclic() else ()
        return {
            "steps": len(self.steps),
            "edges": self.edge_count,
            "roots": list(self.roots()),
            "leaves": list(self.leaves()),
            "levels": [list(level) for level in levels],
            "depth": len(levels),
        }


def _normalize_cycle(cycle: Iterable[str]) -> tuple[str, ...]:
    """Rotate a cycle so it starts at its smallest identifier."""
    values = tuple(cycle)
    if not values:
        return ()
    pivot = min(range(len(values)), key=lambda index: values[index])
    return values[pivot:] + values[:pivot]


def _chain_key(chain: tuple[str, ...]) -> tuple[int, tuple[str, ...]]:
    """Rank chains by length first, then lexicographically for stable ties."""
    return (len(chain), tuple(reversed(chain)))


def build_graph(steps: Iterable[StepSpec]) -> StepGraph:
    """Build a step graph from an iterable of steps."""
    return StepGraph.from_steps(steps)


def stable_order(graph: StepGraph) -> tuple[str, ...]:
    """Return the graph's topological order."""
    return graph.topological_order()


def parallel_groups(graph: StepGraph) -> tuple[tuple[str, ...], ...]:
    """Return the graph's parallel execution levels."""
    return graph.levels()


def blocked_steps(graph: StepGraph, failed: str) -> tuple[str, ...]:
    """Return every step that cannot run after a step fails."""
    return graph.descendants(failed)
