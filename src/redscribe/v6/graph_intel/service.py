"""Graph analysis over immutable documents.

``GraphIndex`` is a read-only index over a validated document: adjacency,
degree and influence ranking, connected components, deterministic BFS shortest
paths, elementary cycle enumeration, filtering, subgraph extraction and a
layered layout. ``GraphService`` wraps an in-memory ``GraphStore`` and exposes
the same operations by graph identifier for the API and CLI layers.

Determinism rules:

- Nodes are always visited in identifier order.
- Equal-length paths are compared lexicographically as node tuples.
- PageRank iterates a fixed number of times over sorted nodes.
- Layout levels come from the condensation DAG of strongly connected
  components, so cycles cannot inflate levels.
"""

from __future__ import annotations

import heapq
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from redscribe.v6.graph_intel.storage import GraphStore
from redscribe.v6.graph_intel.types import (
    DEFAULT_DAMPING,
    DEFAULT_ITERATIONS,
    MAX_CYCLES,
    MAX_EXPANSIONS,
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
)
from redscribe.v6.graph_intel.validation import (
    GraphValidationOptions,
    GraphValidationReport,
    ensure_valid,
    validate_graph,
)


class GraphServiceError(RuntimeError):
    """Raised for operational graph failures such as missing nodes."""


@dataclass(frozen=True, slots=True)
class NeighborReport:
    """Neighbors of one node grouped by direction."""

    node_id: str
    outgoing: tuple[str, ...] = ()
    incoming: tuple[str, ...] = ()
    self_loops: int = 0

    @property
    def total(self) -> int:
        """Return the distinct neighbor count across both directions."""
        return len(set(self.outgoing) | set(self.incoming))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "node_id": self.node_id,
            "outgoing": list(self.outgoing),
            "incoming": list(self.incoming),
            "self_loops": self.self_loops,
            "total": self.total,
        }


@dataclass(frozen=True, slots=True)
class Condensation:
    """The DAG formed by collapsing strongly connected components."""

    components: tuple[tuple[str, ...], ...]
    index_of: Mapping[str, int] = field(default_factory=dict)
    edges: tuple[tuple[int, int], ...] = ()
    levels: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "index_of", dict(self.index_of))

    @property
    def component_count(self) -> int:
        """Return the number of collapsed components."""
        return len(self.components)

    @property
    def level_count(self) -> int:
        """Return the number of distinct layers."""
        return 0 if not self.levels else max(self.levels) + 1

    @property
    def is_acyclic(self) -> bool:
        """Return whether every component is a single node."""
        return all(len(component) == 1 for component in self.components)

    def level_of(self, node_id: str) -> int:
        """Return the layer assigned to a node."""
        return self.levels[self.index_of[node_id]]

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "components": [list(component) for component in self.components],
            "edges": [list(edge) for edge in self.edges],
            "levels": list(self.levels),
            "level_count": self.level_count,
            "acyclic": self.is_acyclic,
        }


class GraphIndex:
    """A validated, immutable adjacency index over one graph document."""

    def __init__(self, document: GraphDocument) -> None:
        self.document = ensure_valid(document, GraphValidationOptions.permissive())
        nodes = self.document.unique_nodes
        self._nodes: tuple[GraphNode, ...] = nodes
        self._node_map: dict[str, GraphNode] = {node.id: node for node in nodes}
        edges = self.document.edges
        self._edges: tuple[GraphEdge, ...] = edges
        outgoing: dict[str, list[GraphEdge]] = {node.id: [] for node in nodes}
        incoming: dict[str, list[GraphEdge]] = {node.id: [] for node in nodes}
        for edge in edges:
            outgoing[edge.source].append(edge)
            incoming[edge.target].append(edge)
        self._outgoing: dict[str, tuple[GraphEdge, ...]] = {
            node_id: tuple(sorted(items, key=_edge_order)) for node_id, items in outgoing.items()
        }
        self._incoming: dict[str, tuple[GraphEdge, ...]] = {
            node_id: tuple(sorted(items, key=_edge_order)) for node_id, items in incoming.items()
        }

    @property
    def graph_id(self) -> str:
        """Return the document identifier."""
        return self.document.id

    @property
    def nodes(self) -> tuple[GraphNode, ...]:
        """Return nodes in canonical order."""
        return self._nodes

    @property
    def edges(self) -> tuple[GraphEdge, ...]:
        """Return edges in canonical order."""
        return self._edges

    @property
    def node_count(self) -> int:
        """Return the number of unique nodes."""
        return len(self._nodes)

    @property
    def edge_count(self) -> int:
        """Return the number of edges."""
        return len(self._edges)

    def __len__(self) -> int:
        """Return the number of unique nodes."""
        return len(self._nodes)

    def has_node(self, node_id: str) -> bool:
        """Return whether a node exists."""
        return node_id in self._node_map

    def get_node(self, node_id: str) -> GraphNode | None:
        """Return a node or ``None``."""
        return self._node_map.get(node_id)

    def require_node(self, node_id: str) -> GraphNode:
        """Return a node or raise ``KeyError``."""
        try:
            return self._node_map[node_id]
        except KeyError:
            raise KeyError(node_id) from None

    def outgoing(self, node_id: str) -> tuple[GraphEdge, ...]:
        """Return outgoing edges of a node in canonical order."""
        self.require_node(node_id)
        return self._outgoing[node_id]

    def incoming(self, node_id: str) -> tuple[GraphEdge, ...]:
        """Return incoming edges of a node in canonical order."""
        self.require_node(node_id)
        return self._incoming[node_id]

    def edges_between(self, source: str, target: str) -> tuple[GraphEdge, ...]:
        """Return every edge from source to target, lightest first."""
        return tuple(
            sorted(
                (edge for edge in self._outgoing.get(source, ()) if edge.target == target),
                key=lambda edge: (edge.weight, edge.relation.value),
            )
        )

    def neighbors(self, node_id: str, direction: str = "out") -> NeighborReport:
        """Return distinct neighbors grouped by direction."""
        if direction not in {"out", "in", "both"}:
            raise GraphServiceError(f"Unknown neighbor direction: {direction}")
        self.require_node(node_id)
        outgoing = (
            tuple(sorted({edge.target for edge in self._outgoing[node_id]}))
            if direction in {"out", "both"}
            else ()
        )
        incoming = (
            tuple(sorted({edge.source for edge in self._incoming[node_id]}))
            if direction in {"in", "both"}
            else ()
        )
        self_loops = sum(1 for edge in self._outgoing[node_id] if edge.is_self_loop)
        if direction == "in":
            self_loops = sum(1 for edge in self._incoming[node_id] if edge.is_self_loop)
        return NeighborReport(
            node_id=node_id,
            outgoing=outgoing,
            incoming=incoming,
            self_loops=self_loops,
        )

    def nodes_of_kind(self, kind: NodeKind | str) -> tuple[GraphNode, ...]:
        """Return nodes of one kind."""
        resolved = NodeKind.parse(kind)
        return tuple(node for node in self._nodes if node.kind is resolved)

    def edges_of_relation(self, relation: Relation | str) -> tuple[GraphEdge, ...]:
        """Return edges of one relation."""
        resolved = Relation.parse(relation)
        return tuple(edge for edge in self._edges if edge.relation is resolved)

    def degree(self, node_id: str) -> tuple[int, int]:
        """Return the (in, out) degree of a node."""
        self.require_node(node_id)
        return (len(self._incoming[node_id]), len(self._outgoing[node_id]))

    def weak_components(self) -> tuple[Component, ...]:
        """Return undirected connected components sorted by smallest node id."""
        adjacency: dict[str, set[str]] = {node.id: set() for node in self._nodes}
        for edge in self._edges:
            adjacency[edge.source].add(edge.target)
            adjacency[edge.target].add(edge.source)
        seen: set[str] = set()
        members: list[tuple[str, ...]] = []
        for root in sorted(adjacency):
            if root in seen:
                continue
            stack = [root]
            seen.add(root)
            group: list[str] = []
            while stack:
                current = stack.pop()
                group.append(current)
                for neighbor in sorted(adjacency[current], reverse=True):
                    if neighbor not in seen:
                        seen.add(neighbor)
                        stack.append(neighbor)
            members.append(tuple(sorted(group)))
        group_of: dict[str, int] = {}
        for index, component_nodes in enumerate(members):
            for node_id in component_nodes:
                group_of[node_id] = index
        counts = [0] * len(members)
        for edge in self._edges:
            index = group_of[edge.source]
            if index == group_of[edge.target]:
                counts[index] += 1
        return tuple(
            Component(index=index, node_ids=group, edge_count=counts[index])
            for index, group in enumerate(members)
        )

    def strong_components(self) -> tuple[tuple[str, ...], ...]:
        """Return strongly connected components via iterative Tarjan."""
        index: dict[str, int] = {}
        low: dict[str, int] = {}
        on_stack: set[str] = set()
        stack: list[str] = []
        components: list[tuple[str, ...]] = []
        counter = 0
        for root in sorted(self._node_map):
            if root in index:
                continue
            index[root] = counter
            low[root] = counter
            counter += 1
            stack.append(root)
            on_stack.add(root)
            work: list[tuple[str, Iterable[GraphEdge]]] = [(root, iter(self._outgoing[root]))]
            while work:
                node, edges = work[-1]
                advanced = False
                for edge in edges:
                    target = edge.target
                    if target not in index:
                        index[target] = counter
                        low[target] = counter
                        counter += 1
                        stack.append(target)
                        on_stack.add(target)
                        work.append((target, iter(self._outgoing[target])))
                        advanced = True
                        break
                    if target in on_stack:
                        low[node] = min(low[node], index[target])
                if advanced:
                    continue
                work.pop()
                if work:
                    parent = work[-1][0]
                    low[parent] = min(low[parent], low[node])
                if low[node] == index[node]:
                    members: list[str] = []
                    while True:
                        member = stack.pop()
                        on_stack.discard(member)
                        members.append(member)
                        if member == node:
                            break
                    components.append(tuple(sorted(members)))
        components.sort(key=lambda group: group[0])
        return tuple(components)

    def is_dag(self) -> bool:
        """Return whether the graph is acyclic, including self loops."""
        if any(edge.is_self_loop for edge in self._edges):
            return False
        return all(len(component) == 1 for component in self.strong_components())

    def topological_order(self) -> tuple[str, ...]:
        """Return a deterministic topological order, raising on cycles."""
        indegree = {node.id: len(self._incoming[node.id]) for node in self._nodes}
        ready = [(node_id, node_id) for node_id, count in indegree.items() if count == 0]
        heapq.heapify(ready)
        ordered: list[str] = []
        while ready:
            _, current = heapq.heappop(ready)
            ordered.append(current)
            for edge in self._outgoing[current]:
                indegree[edge.target] -= 1
                if indegree[edge.target] == 0:
                    heapq.heappush(ready, (edge.target, edge.target))
        if len(ordered) != len(self._nodes):
            raise GraphServiceError("Graph contains cycles; topological order is undefined")
        return tuple(ordered)

    def condensation(self) -> Condensation:
        """Collapse strongly connected components and layer the resulting DAG."""
        components = self.strong_components()
        index_of: dict[str, int] = {}
        for index, component in enumerate(components):
            for node_id in component:
                index_of[node_id] = index
        edges: set[tuple[int, int]] = set()
        for edge in self._edges:
            left = index_of[edge.source]
            right = index_of[edge.target]
            if left != right:
                edges.add((left, right))
        adjacency: dict[int, set[int]] = {index: set() for index in range(len(components))}
        indegree = dict.fromkeys(range(len(components)), 0)
        for left, right in edges:
            if right not in adjacency[left]:
                adjacency[left].add(right)
                indegree[right] += 1
        levels = dict.fromkeys(range(len(components)), 0)
        ready = [
            (components[index][0], index)
            for index in range(len(components))
            if indegree[index] == 0
        ]
        heapq.heapify(ready)
        processed = 0
        while ready:
            _, current = heapq.heappop(ready)
            processed += 1
            for target in sorted(adjacency[current], key=lambda item: components[item][0]):
                levels[target] = max(levels[target], levels[current] + 1)
                indegree[target] -= 1
                if indegree[target] == 0:
                    heapq.heappush(ready, (components[target][0], target))
        if processed != len(components):
            raise GraphServiceError("Condensation unexpectedly contains a cycle")
        return Condensation(
            components=components,
            index_of=index_of,
            edges=tuple(sorted(edges)),
            levels=tuple(levels[index] for index in range(len(components))),
        )

    def shortest_path(self, source: str, target: str) -> PathResult:
        """Return the lexicographically smallest shortest path between two nodes."""
        for node_id in (source, target):
            if node_id not in self._node_map:
                return PathResult(source=source, target=target, found=False)
        if source == target:
            return PathResult(
                source=source,
                target=target,
                found=True,
                path=(source,),
                hops=0,
                total_weight=0.0,
                visited=1,
            )
        paths: dict[str, tuple[str, ...]] = {source: (source,)}
        frontier: list[str] = [source]
        while frontier:
            candidates: dict[str, tuple[str, ...]] = {}
            for node_id in frontier:
                prefix = paths[node_id]
                for edge in self._outgoing[node_id]:
                    if edge.target in paths:
                        continue
                    candidate = (*prefix, edge.target)
                    current = candidates.get(edge.target)
                    if current is None or candidate < current:
                        candidates[edge.target] = candidate
            for node_id in sorted(candidates):
                paths[node_id] = candidates[node_id]
            if target in candidates:
                break
            frontier = sorted(candidates)
        if target not in paths:
            return PathResult(source=source, target=target, found=False, visited=len(paths))
        path = paths[target]
        return PathResult(
            source=source,
            target=target,
            found=True,
            path=path,
            hops=len(path) - 1,
            total_weight=self.path_weight(path),
            visited=len(paths),
        )

    def path_weight(self, path: Iterable[str]) -> float:
        """Return the summed minimum edge weight along a node path."""
        nodes = tuple(path)
        weights: list[float] = []
        for position in range(len(nodes) - 1):
            candidates = self.edges_between(nodes[position], nodes[position + 1])
            if not candidates:
                raise GraphServiceError(
                    f"No edge between {nodes[position]} and {nodes[position + 1]}"
                )
            weights.append(candidates[0].weight)
        return math.fsum(weights)

    def reachable(self, source: str, max_hops: int | None = None) -> tuple[str, ...]:
        """Return every node reachable from a source, excluding the source."""
        self.require_node(source)
        if max_hops is not None and max_hops < 0:
            raise GraphServiceError("max_hops must be non-negative")
        seen = {source}
        frontier = [source]
        hops = 0
        while frontier and (max_hops is None or hops < max_hops):
            discovered: list[str] = []
            for node_id in frontier:
                for edge in self._outgoing[node_id]:
                    if edge.target not in seen:
                        seen.add(edge.target)
                        discovered.append(edge.target)
            frontier = sorted(discovered)
            hops += 1
        return tuple(sorted(seen - {source}))

    def cycles(self, limit: int = MAX_CYCLES) -> tuple[Cycle, ...]:
        """Enumerate elementary cycles deterministically up to a limit."""
        if limit < 1:
            return ()
        targets: dict[str, tuple[str, ...]] = {
            node_id: tuple(sorted({edge.target for edge in self._outgoing[node_id]}))
            for node_id in self._node_map
        }
        found: list[Cycle] = []
        seen: set[tuple[str, ...]] = set()
        steps = 0
        for start in sorted(self._node_map):
            if len(found) >= limit or steps >= MAX_EXPANSIONS:
                break
            path: list[str] = [start]
            on_path: set[str] = {start}
            stack: list[tuple[str, int]] = [(start, 0)]
            while stack and len(found) < limit and steps < MAX_EXPANSIONS:
                node, position = stack[-1]
                options = targets[node]
                if position >= len(options):
                    stack.pop()
                    on_path.discard(path.pop())
                    continue
                candidate = options[position]
                stack[-1] = (node, position + 1)
                steps += 1
                if candidate == start:
                    key = tuple(path)
                    if key not in seen:
                        seen.add(key)
                        found.append(Cycle(key))
                    continue
                if candidate < start or candidate in on_path:
                    continue
                path.append(candidate)
                on_path.add(candidate)
                stack.append((candidate, 0))
        return tuple(found)

    def pagerank(
        self,
        damping: float = DEFAULT_DAMPING,
        iterations: int = DEFAULT_ITERATIONS,
    ) -> dict[str, float]:
        """Return deterministic weighted PageRank scores summing to one."""
        if not 0.0 <= damping < 1.0:
            raise GraphServiceError("Damping must be in [0, 1)")
        if iterations < 1:
            raise GraphServiceError("Iterations must be positive")
        node_ids = tuple(node.id for node in self._nodes)
        count = len(node_ids)
        if count == 0:
            return {}
        scores = dict.fromkeys(node_ids, 1.0 / count)
        out_weight = {
            node_id: math.fsum(edge.weight for edge in self._outgoing[node_id])
            for node_id in node_ids
        }
        for _ in range(iterations):
            updated = dict.fromkeys(node_ids, (1.0 - damping) / count)
            dangling = math.fsum(
                scores[node_id] for node_id in node_ids if out_weight[node_id] <= 0
            )
            share = damping * dangling / count
            if share:
                for node_id in node_ids:
                    updated[node_id] += share
            for node_id in node_ids:
                total = out_weight[node_id]
                if total <= 0:
                    continue
                base = damping * scores[node_id] / total
                for edge in self._outgoing[node_id]:
                    updated[edge.target] += base * edge.weight
            total_score = math.fsum(updated[node_id] for node_id in node_ids)
            if total_score <= 0:
                break
            scores = {node_id: updated[node_id] / total_score for node_id in node_ids}
        return scores

    def ranking(self) -> tuple[RankingEntry, ...]:
        """Return degree and influence ranking, strongest first."""
        influence = self.pagerank()
        rows: list[tuple[str, int, int, float, float]] = []
        for node in self._nodes:
            in_degree = len(self._incoming[node.id])
            out_degree = len(self._outgoing[node.id])
            weighted = math.fsum(
                [edge.weight for edge in self._incoming[node.id]]
                + [edge.weight for edge in self._outgoing[node.id]]
            )
            score = min(1.0, max(0.0, influence.get(node.id, 0.0)))
            rows.append((node.id, in_degree, out_degree, weighted, score))
        rows.sort(key=lambda row: (-row[4], -row[3], -(row[1] + row[2]), row[0]))
        return tuple(
            RankingEntry(
                node_id=row[0],
                rank=position + 1,
                degree=row[1] + row[2],
                in_degree=row[1],
                out_degree=row[2],
                weighted_degree=row[3],
                influence=row[4],
            )
            for position, row in enumerate(rows)
        )

    def stats(self) -> GraphStats:
        """Return aggregate counters for the graph."""
        node_count = len(self._nodes)
        edge_count = len(self._edges)
        in_degrees = {node.id: len(self._incoming[node.id]) for node in self._nodes}
        out_degrees = {node.id: len(self._outgoing[node.id]) for node in self._nodes}
        self_loops = sum(1 for edge in self._edges if edge.is_self_loop)
        non_loops = edge_count - self_loops
        density = 0.0
        if node_count > 1:
            density = min(1.0, max(0.0, non_loops / (node_count * (node_count - 1))))
        relation_counts: dict[str, int] = {}
        for edge in self._edges:
            relation_counts[edge.relation.value] = relation_counts.get(edge.relation.value, 0) + 1
        kind_counts: dict[str, int] = {}
        for node in self._nodes:
            kind_counts[node.kind.value] = kind_counts.get(node.kind.value, 0) + 1
        return GraphStats(
            node_count=node_count,
            edge_count=edge_count,
            component_count=len(self.weak_components()),
            density=density,
            isolated_nodes=sum(
                1 for node_id in in_degrees if in_degrees[node_id] + out_degrees[node_id] == 0
            ),
            self_loops=self_loops,
            average_degree=(2 * edge_count / node_count) if node_count else 0.0,
            max_degree=max(
                (in_degrees[node_id] + out_degrees[node_id] for node_id in in_degrees),
                default=0,
            ),
            total_weight=math.fsum(edge.weight for edge in self._edges),
            relation_counts=relation_counts,
            kind_counts=kind_counts,
        )

    def filtered(self, criteria: GraphFilter) -> GraphDocument:
        """Return a document restricted by a filter."""
        if not isinstance(criteria, GraphFilter):
            raise GraphServiceError("Filter must be a GraphFilter")
        nodes = tuple(node for node in self._nodes if criteria.matches_node(node))
        allowed = {node.id for node in nodes}
        edges = tuple(
            edge
            for edge in self._edges
            if edge.source in allowed and edge.target in allowed and criteria.matches_edge(edge)
        )
        if criteria.relations or criteria.min_weight > 0:
            incident = {node_id for edge in edges for node_id in edge.endpoints}
            nodes = tuple(node for node in nodes if node.id in incident)
        return GraphDocument(
            id=self.document.id,
            title=self.document.title,
            nodes=nodes,
            edges=edges,
            tags=self.document.tags,
            revision=self.document.revision,
        )

    def subgraph(self, node_ids: Iterable[str], radius: int = 0) -> GraphDocument:
        """Extract the induced subgraph around a seed set at a hop radius."""
        if radius < 0:
            raise GraphServiceError("Subgraph radius must be non-negative")
        seeds = set(node_ids)
        missing = sorted(seeds - set(self._node_map))
        if missing:
            raise GraphServiceError(f"Unknown nodes: {', '.join(missing)}")
        selected = set(seeds)
        for _ in range(radius):
            expanded = set(selected)
            for node_id in selected:
                expanded.update(edge.target for edge in self._outgoing[node_id])
                expanded.update(edge.source for edge in self._incoming[node_id])
            if expanded == selected:
                break
            selected = expanded
        nodes = tuple(self._node_map[node_id] for node_id in sorted(selected))
        edges = tuple(
            edge for edge in self._edges if edge.source in selected and edge.target in selected
        )
        return GraphDocument(
            id=self.document.id,
            title=self.document.title,
            nodes=nodes,
            edges=edges,
            tags=self.document.tags,
            revision=self.document.revision,
        )

    def layout(self, options: LayoutOptions | None = None) -> GraphLayout:
        """Return a deterministic layered layout with stable coordinates."""
        opts = options if options is not None else LayoutOptions()
        if not self._nodes:
            return GraphLayout(graph_id=self.graph_id, direction=opts.direction)
        condensation = self.condensation()
        layers: dict[int, list[str]] = {}
        for node in self._nodes:
            level = condensation.level_of(node.id)
            layers.setdefault(level, []).append(node.id)
        for level in layers:
            layers[level].sort()
        level_count = len(layers)
        widest = max(len(group) for group in layers.values())
        positions: dict[str, LayoutNode] = {}
        for level in sorted(layers):
            group = layers[level]
            offset = ((widest - len(group)) * (opts.node_width + opts.gap_x)) // 2
            for order, node_id in enumerate(group):
                node = self._node_map[node_id]
                if opts.direction == "vertical":
                    x = opts.margin + offset + order * (opts.node_width + opts.gap_x)
                    y = opts.margin + level * (opts.node_height + opts.gap_y)
                else:
                    x = opts.margin + level * (opts.node_width + opts.gap_x)
                    y = opts.margin + offset + order * (opts.node_height + opts.gap_y)
                positions[node_id] = LayoutNode(
                    id=node_id,
                    label=node.label,
                    kind=node.kind,
                    level=level,
                    order=order,
                    x=x,
                    y=y,
                    width=opts.node_width,
                    height=opts.node_height,
                )
        if opts.direction == "vertical":
            width = opts.margin * 2 + widest * (opts.node_width + opts.gap_x) - opts.gap_x
            height = opts.margin * 2 + level_count * (opts.node_height + opts.gap_y) - opts.gap_y
        else:
            width = opts.margin * 2 + level_count * (opts.node_width + opts.gap_x) - opts.gap_x
            height = opts.margin * 2 + widest * (opts.node_height + opts.gap_y) - opts.gap_y
        layout_edges: list[LayoutEdge] = []
        for edge in self._edges:
            source = positions[edge.source]
            target = positions[edge.target]
            layout_edges.append(
                LayoutEdge(
                    source=edge.source,
                    target=edge.target,
                    relation=edge.relation,
                    weight=edge.weight,
                    x1=source.center_x,
                    y1=source.center_y,
                    x2=target.center_x,
                    y2=target.center_y,
                )
            )
        return GraphLayout(
            graph_id=self.graph_id,
            nodes=tuple(positions[node.id] for node in self._nodes),
            edges=tuple(layout_edges),
            width=max(0, width),
            height=max(0, height),
            levels=level_count,
            direction=opts.direction,
        )

    def analysis(self, cycle_limit: int = MAX_CYCLES) -> GraphAnalysis:
        """Return the bundled analysis report."""
        return GraphAnalysis(
            graph_id=self.graph_id,
            stats=self.stats(),
            components=self.weak_components(),
            cycles=self.cycles(limit=cycle_limit),
            ranking=self.ranking(),
        )

    def to_document(self) -> GraphDocument:
        """Return the normalized source document."""
        return self.document


def _edge_order(edge: GraphEdge) -> tuple[str, str, float]:
    """Order edges by target, relation and weight for adjacency stability."""
    return (edge.target, edge.relation.value, edge.weight)


class GraphService:
    """A stateful facade over a graph store and its analysis index."""

    def __init__(self, store: GraphStore | None = None) -> None:
        self.store = GraphStore() if store is None else store

    def put(self, document: GraphDocument) -> GraphDocument:
        """Store a graph document and return the stored revision."""
        return self.store.put(document)

    def get(self, graph_id: str) -> GraphDocument:
        """Return a document, raising ``KeyError`` when absent."""
        return self.store.require(graph_id)

    def list(self) -> tuple[GraphDocument, ...]:
        """Return every stored document sorted by id."""
        return self.store.list()

    def delete(self, graph_id: str) -> bool:
        """Delete a document and report whether it existed."""
        return self.store.delete(graph_id)

    def index(self, graph_id: str) -> GraphIndex:
        """Build an analysis index for a stored graph."""
        return GraphIndex(self.get(graph_id))

    def validate(
        self,
        graph_id: str,
        options: GraphValidationOptions | None = None,
    ) -> GraphValidationReport:
        """Validate a stored graph under a policy."""
        return validate_graph(self.get(graph_id), options)

    def analyze(self, graph_id: str, cycle_limit: int = MAX_CYCLES) -> GraphAnalysis:
        """Return the bundled analysis for a stored graph."""
        return self.index(graph_id).analysis(cycle_limit=cycle_limit)

    def shortest_path(self, graph_id: str, source: str, target: str) -> PathResult:
        """Return the deterministic shortest path inside a stored graph."""
        return self.index(graph_id).shortest_path(source, target)

    def cycles(self, graph_id: str, limit: int = MAX_CYCLES) -> tuple[Cycle, ...]:
        """Return elementary cycles of a stored graph."""
        return self.index(graph_id).cycles(limit=limit)

    def components(self, graph_id: str) -> tuple[Component, ...]:
        """Return connected components of a stored graph."""
        return self.index(graph_id).weak_components()

    def ranking(self, graph_id: str) -> tuple[RankingEntry, ...]:
        """Return degree and influence ranking of a stored graph."""
        return self.index(graph_id).ranking()

    def stats(self, graph_id: str) -> GraphStats:
        """Return aggregate statistics of a stored graph."""
        return self.index(graph_id).stats()

    def filter(self, graph_id: str, criteria: GraphFilter) -> GraphDocument:
        """Return a filtered view of a stored graph."""
        return self.index(graph_id).filtered(criteria)

    def subgraph(self, graph_id: str, node_ids: Iterable[str], radius: int = 0) -> GraphDocument:
        """Return an induced subgraph of a stored graph."""
        return self.index(graph_id).subgraph(node_ids, radius=radius)

    def layout(self, graph_id: str, options: LayoutOptions | None = None) -> GraphLayout:
        """Return the layered layout of a stored graph."""
        return self.index(graph_id).layout(options)

    def neighbors(self, graph_id: str, node_id: str, direction: str = "out") -> NeighborReport:
        """Return neighbors of a node in a stored graph."""
        return self.index(graph_id).neighbors(node_id, direction)

    def condensation(self, graph_id: str) -> Condensation:
        """Return the strongly connected condensation of a stored graph."""
        return self.index(graph_id).condensation()

    def export_text(self, graph_id: str) -> str:
        """Return canonical JSON text for a stored graph."""
        return self.store.export_text(graph_id)

    def import_text(self, text: str) -> GraphDocument:
        """Import a graph from canonical JSON text."""
        return self.store.import_text(text)
