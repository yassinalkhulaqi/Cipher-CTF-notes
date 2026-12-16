"""Immutable contracts for the v6 graph intelligence engine.

The graph model is deliberately small: nodes carry an identifier, a closed
kind, a display label and normalized tags; edges carry two endpoints, a closed
relation and a non-negative weight. Documents are frozen and normalized into a
canonical order so that checksums, layouts and API payloads are reproducible.

Nothing in this module reads the wall clock or generates random identifiers.
Every ordering is derived from the data itself (identifier ordering, weight,
relation) so two processes always produce byte-identical canonical JSON.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue, canonical_json

MAX_NODE_ID = 128
MAX_LABEL_LENGTH = 200
MAX_TITLE_LENGTH = 200
MAX_TAG_LENGTH = 48
MAX_TAGS = 32
MAX_NODES = 5000
MAX_EDGES = 20000
MAX_CYCLES = 100
MAX_EXPANSIONS = 50_000
GRAPH_SCHEMA_VERSION = "1.0"
DEFAULT_EDGE_WEIGHT = 1.0
DEFAULT_DAMPING = 0.85
DEFAULT_ITERATIONS = 20

_NODE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_TAG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_RELATION_SEPARATOR = re.compile(r"[\s-]+")
_RELATION_COLLAPSE = re.compile(r"_+")


class NodeKind(str, Enum):
    """Closed classification of graph nodes."""

    HOST = "host"
    USER = "user"
    SERVICE = "service"
    DOMAIN = "domain"
    CREDENTIAL = "credential"
    VULNERABILITY = "vulnerability"
    FILE = "file"
    PROCESS = "process"
    NETWORK = "network"
    ORGANIZATION = "organization"
    OTHER = "other"

    @classmethod
    def parse(cls, value: NodeKind | str) -> NodeKind:
        """Parse a node kind from an enum member or case-insensitive text."""
        if isinstance(value, cls):
            return value
        if not isinstance(value, str):
            raise ValueError(f"Node kind must be text: {value!r}")
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown node kind: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class Relation(str, Enum):
    """Closed classification of directed edge relations."""

    RELATES = "relates"
    CONTAINS = "contains"
    CONNECTS = "connects"
    AUTHENTICATES = "authenticates"
    OWNS = "owns"
    EXPOSES = "exposes"
    RUNS = "runs"
    DEPENDS_ON = "depends_on"
    COMMUNICATES = "communicates"
    TRUSTS = "trusts"
    DERIVES = "derives"
    MENTIONS = "mentions"

    @classmethod
    def parse(cls, value: Relation | str) -> Relation:
        """Parse a relation, normalizing separators and case."""
        if isinstance(value, cls):
            return value
        if not isinstance(value, str):
            raise ValueError(f"Relation must be text: {value!r}")
        normalized = _RELATION_SEPARATOR.sub("_", value.strip().casefold())
        normalized = _RELATION_COLLAPSE.sub("_", normalized).strip("_")
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown relation: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


def validate_node_id(raw: object) -> str:
    """Validate a node identifier and return it unchanged."""
    if not isinstance(raw, str):
        raise ValueError("Node id must be text")
    if not raw or len(raw) > MAX_NODE_ID:
        raise ValueError(f"Node id must be 1-{MAX_NODE_ID} characters")
    if not _NODE_ID_PATTERN.match(raw):
        raise ValueError(f"Node id contains unsupported characters: {raw}")
    return raw


def normalize_tag(raw: object) -> str:
    """Normalize one tag into lowercase dotted token form."""
    if not isinstance(raw, str):
        raise ValueError("Tag must be text")
    normalized = raw.strip().casefold().replace(" ", "-")
    if not normalized or len(normalized) > MAX_TAG_LENGTH:
        raise ValueError(f"Tag must be 1-{MAX_TAG_LENGTH} characters")
    if not _TAG_PATTERN.match(normalized):
        raise ValueError(f"Tag contains unsupported characters: {raw}")
    return normalized


def normalize_tags(values: Iterable[object]) -> tuple[str, ...]:
    """Normalize, deduplicate and sort tags for a canonical representation."""
    normalized = {normalize_tag(value) for value in values}
    if len(normalized) > MAX_TAGS:
        raise ValueError(f"At most {MAX_TAGS} tags are supported")
    return tuple(sorted(normalized))


def coerce_weight(raw: object) -> float:
    """Validate an edge weight: finite, numeric and non-negative."""
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ValueError("Edge weight must be numeric")
    weight = float(raw)
    if not math.isfinite(weight):
        raise ValueError("Edge weight must be finite")
    if weight < 0.0:
        raise ValueError("Edge weight must be non-negative")
    return weight


def node_sort_key(node: GraphNode) -> tuple[str, str, str, tuple[str, ...]]:
    """Return the canonical ordering key for a node."""
    return (node.id, node.kind.value, node.label, node.tags)


def edge_sort_key(edge: GraphEdge) -> tuple[str, str, str, float]:
    """Return the canonical ordering key for an edge."""
    return (edge.source, edge.target, edge.relation.value, edge.weight)


def edge_key(edge: GraphEdge) -> tuple[str, str, str]:
    """Return the identity key used to detect duplicate edges."""
    return (edge.source, edge.target, edge.relation.value)


def canonical_graph_json(value: object) -> str:
    """Serialize a graph value with sorted keys and compact separators."""
    return canonical_json(value)


def digest_text(text: str) -> str:
    """Return the SHA-256 hex digest of text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class GraphNode:
    """A typed, tagged vertex in the graph."""

    id: str
    kind: NodeKind = NodeKind.OTHER
    label: str = ""
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", validate_node_id(self.id))
        object.__setattr__(self, "kind", NodeKind.parse(self.kind))
        if not isinstance(self.label, str):
            raise ValueError("Node label must be text")
        label = self.label.strip() or self.id
        if len(label) > MAX_LABEL_LENGTH:
            raise ValueError(f"Node label exceeds {MAX_LABEL_LENGTH} characters")
        object.__setattr__(self, "label", label)
        object.__setattr__(self, "tags", normalize_tags(self.tags))

    @classmethod
    def of(
        cls,
        node_id: str,
        kind: NodeKind | str = NodeKind.OTHER,
        label: str = "",
        tags: Iterable[str] = (),
    ) -> GraphNode:
        """Build a node from loose values."""
        return cls(id=node_id, kind=NodeKind.parse(kind), label=label, tags=tuple(tags))

    def has_tag(self, tag: str) -> bool:
        """Return whether the node carries a tag after normalization."""
        return normalize_tag(tag) in self.tags

    def with_kind(self, kind: NodeKind | str) -> GraphNode:
        """Return a copy with a different kind."""
        return GraphNode(id=self.id, kind=NodeKind.parse(kind), label=self.label, tags=self.tags)

    def with_label(self, label: str) -> GraphNode:
        """Return a copy with a different label."""
        return GraphNode(id=self.id, kind=self.kind, label=label, tags=self.tags)

    def with_tags(self, tags: Iterable[str]) -> GraphNode:
        """Return a copy with a different tag set."""
        return GraphNode(id=self.id, kind=self.kind, label=self.label, tags=tuple(tags))

    def matches_query(self, query: str) -> bool:
        """Return whether a case-insensitive query appears in id, label or tags."""
        needle = query.strip().casefold()
        if not needle:
            return True
        haystack = (self.id.casefold(), self.label.casefold(), *self.tags)
        return any(needle in value for value in haystack)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "kind": self.kind.value,
            "label": self.label,
            "tags": list(self.tags),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> GraphNode:
        """Build a node from a decoded wire mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Node payload must be a mapping")
        unknown = sorted(set(raw) - {"id", "kind", "label", "tags"})
        if unknown:
            raise ValueError(f"Unknown node fields: {', '.join(unknown)}")
        if "id" not in raw:
            raise ValueError("Node payload requires an id")
        tags = raw.get("tags", ())
        if isinstance(tags, (str, bytes)) or not isinstance(tags, Sequence):
            raise ValueError("Node tags must be a sequence")
        return cls(
            id=raw["id"],
            kind=raw.get("kind", NodeKind.OTHER),
            label=str(raw.get("label", "")),
            tags=tuple(str(tag) for tag in tags),
        )


@dataclass(frozen=True, slots=True)
class GraphEdge:
    """A directed, weighted relationship between two node identifiers."""

    source: str
    target: str
    relation: Relation = Relation.RELATES
    weight: float = DEFAULT_EDGE_WEIGHT

    def __post_init__(self) -> None:
        object.__setattr__(self, "source", validate_node_id(self.source))
        object.__setattr__(self, "target", validate_node_id(self.target))
        object.__setattr__(self, "relation", Relation.parse(self.relation))
        object.__setattr__(self, "weight", coerce_weight(self.weight))

    @property
    def key(self) -> tuple[str, str, str]:
        """Return the identity key used for deduplication."""
        return (self.source, self.target, self.relation.value)

    @property
    def is_self_loop(self) -> bool:
        """Return whether both endpoints are the same node."""
        return self.source == self.target

    @property
    def endpoints(self) -> tuple[str, str]:
        """Return the source and target pair."""
        return (self.source, self.target)

    def reversed(self) -> GraphEdge:
        """Return the edge with endpoints swapped."""
        return GraphEdge(
            source=self.target,
            target=self.source,
            relation=self.relation,
            weight=self.weight,
        )

    def with_weight(self, weight: float) -> GraphEdge:
        """Return a copy with a different weight."""
        return GraphEdge(
            source=self.source,
            target=self.target,
            relation=self.relation,
            weight=weight,
        )

    def with_relation(self, relation: Relation | str) -> GraphEdge:
        """Return a copy with a different relation."""
        return GraphEdge(
            source=self.source,
            target=self.target,
            relation=Relation.parse(relation),
            weight=self.weight,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "source": self.source,
            "target": self.target,
            "relation": self.relation.value,
            "weight": self.weight,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> GraphEdge:
        """Build an edge from a decoded wire mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Edge payload must be a mapping")
        unknown = sorted(set(raw) - {"source", "target", "relation", "weight"})
        if unknown:
            raise ValueError(f"Unknown edge fields: {', '.join(unknown)}")
        for name in ("source", "target"):
            if name not in raw:
                raise ValueError(f"Edge payload requires {name}")
        return cls(
            source=raw["source"],
            target=raw["target"],
            relation=raw.get("relation", Relation.RELATES),
            weight=raw.get("weight", DEFAULT_EDGE_WEIGHT),
        )


@dataclass(frozen=True, slots=True)
class GraphFilter:
    """A declarative filter over node kinds, relations, weight, tags and text."""

    kinds: frozenset[NodeKind] = frozenset()
    relations: frozenset[Relation] = frozenset()
    min_weight: float = 0.0
    tags: frozenset[str] = frozenset()
    query: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "kinds",
            frozenset(NodeKind.parse(kind) for kind in self.kinds),
        )
        object.__setattr__(
            self,
            "relations",
            frozenset(Relation.parse(relation) for relation in self.relations),
        )
        object.__setattr__(self, "min_weight", coerce_weight(self.min_weight))
        object.__setattr__(
            self,
            "tags",
            frozenset(normalize_tag(tag) for tag in self.tags),
        )
        if not isinstance(self.query, str):
            raise ValueError("Filter query must be text")
        object.__setattr__(self, "query", self.query.strip())

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> GraphFilter:
        """Build a filter from a decoded wire mapping, rejecting unknown keys."""
        if not isinstance(raw, Mapping):
            raise ValueError("Filter payload must be a mapping")
        known = {"kinds", "relations", "min_weight", "tags", "query"}
        unknown = sorted(set(raw) - known)
        if unknown:
            raise ValueError(f"Unknown filter fields: {', '.join(unknown)}")
        return cls(
            kinds=frozenset(
                NodeKind.parse(kind) for kind in _as_text_tuple(raw.get("kinds", ()), "kinds")
            ),
            relations=frozenset(
                Relation.parse(relation)
                for relation in _as_text_tuple(raw.get("relations", ()), "relations")
            ),
            min_weight=raw.get("min_weight", 0.0),
            tags=frozenset(_as_text_tuple(raw.get("tags", ()), "tags")),
            query=str(raw.get("query", "")),
        )

    @property
    def is_empty(self) -> bool:
        """Return whether the filter constrains nothing."""
        return (
            not self.kinds
            and not self.relations
            and self.min_weight == 0.0
            and not self.tags
            and not self.query
        )

    def matches_node(self, node: GraphNode) -> bool:
        """Return whether a node passes the node-side constraints."""
        if self.kinds and node.kind not in self.kinds:
            return False
        if self.tags and not self.tags.intersection(node.tags):
            return False
        return node.matches_query(self.query)

    def matches_edge(self, edge: GraphEdge) -> bool:
        """Return whether an edge passes the edge-side constraints."""
        if self.relations and edge.relation not in self.relations:
            return False
        return edge.weight >= self.min_weight

    def matches(self, node: GraphNode, edge: GraphEdge) -> bool:
        """Return whether an edge and both of its endpoint nodes pass."""
        return self.matches_node(node) and self.matches_edge(edge)

    def with_min_weight(self, min_weight: float) -> GraphFilter:
        """Return a copy with a different weight floor."""
        return GraphFilter(
            kinds=self.kinds,
            relations=self.relations,
            min_weight=min_weight,
            tags=self.tags,
            query=self.query,
        )

    def without_kinds(self) -> GraphFilter:
        """Return a copy with no kind restriction."""
        return GraphFilter(
            kinds=frozenset(),
            relations=self.relations,
            min_weight=self.min_weight,
            tags=self.tags,
            query=self.query,
        )

    def describe(self) -> str:
        """Return a short human-readable summary."""
        if self.is_empty:
            return "all nodes and edges"
        parts: list[str] = []
        if self.kinds:
            parts.append("kinds: " + ", ".join(sorted(kind.value for kind in self.kinds)))
        if self.relations:
            parts.append(
                "relations: " + ", ".join(sorted(relation.value for relation in self.relations))
            )
        if self.tags:
            parts.append("tags: " + ", ".join(sorted(self.tags)))
        if self.min_weight > 0.0:
            parts.append(f"weight >= {self.min_weight:g}")
        if self.query:
            parts.append(f"query: {self.query}")
        return "; ".join(parts)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kinds": sorted(kind.value for kind in self.kinds),
            "relations": sorted(relation.value for relation in self.relations),
            "min_weight": self.min_weight,
            "tags": sorted(self.tags),
            "query": self.query,
        }


def _as_text_tuple(raw: object, label: str) -> tuple[str, ...]:
    """Coerce a wire value into a tuple of text entries."""
    if raw is None:
        return ()
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        raise ValueError(f"Filter {label} must be a sequence of strings")
    return tuple(str(entry) for entry in raw)


@dataclass(frozen=True, slots=True)
class GraphDocument:
    """A complete, canonically ordered graph with a stable identifier."""

    id: str
    title: str = ""
    nodes: tuple[GraphNode, ...] = ()
    edges: tuple[GraphEdge, ...] = ()
    tags: tuple[str, ...] = ()
    revision: int = 1

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", validate_node_id(self.id))
        if not isinstance(self.title, str):
            raise ValueError("Graph title must be text")
        title = self.title.strip() or self.id
        if len(title) > MAX_TITLE_LENGTH:
            raise ValueError(f"Graph title exceeds {MAX_TITLE_LENGTH} characters")
        object.__setattr__(self, "title", title)
        nodes = tuple(self.nodes)
        for node in nodes:
            if not isinstance(node, GraphNode):
                raise ValueError("Graph nodes must be GraphNode values")
        edges = tuple(self.edges)
        for edge in edges:
            if not isinstance(edge, GraphEdge):
                raise ValueError("Graph edges must be GraphEdge values")
        if not isinstance(self.revision, int) or isinstance(self.revision, bool):
            raise ValueError("Graph revision must be an integer")
        if self.revision < 1:
            raise ValueError("Graph revision must be positive")
        object.__setattr__(self, "nodes", tuple(sorted(nodes, key=node_sort_key)))
        object.__setattr__(self, "edges", tuple(sorted(edges, key=edge_sort_key)))
        object.__setattr__(self, "tags", normalize_tags(self.tags))

    @classmethod
    def empty(cls, graph_id: str, title: str = "") -> GraphDocument:
        """Build an empty graph."""
        return cls(id=graph_id, title=title)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> GraphDocument:
        """Build a document from a decoded wire mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Graph payload must be a mapping")
        known = {"id", "title", "nodes", "edges", "tags", "revision"}
        unknown = sorted(set(raw) - known)
        if unknown:
            raise ValueError(f"Unknown graph fields: {', '.join(unknown)}")
        if "id" not in raw:
            raise ValueError("Graph payload requires an id")
        nodes = raw.get("nodes", ())
        edges = raw.get("edges", ())
        tags = raw.get("tags", ())
        if isinstance(nodes, (str, bytes)) or not isinstance(nodes, Sequence):
            raise ValueError("Graph nodes must be a sequence")
        if isinstance(edges, (str, bytes)) or not isinstance(edges, Sequence):
            raise ValueError("Graph edges must be a sequence")
        if isinstance(tags, (str, bytes)) or not isinstance(tags, Sequence):
            raise ValueError("Graph tags must be a sequence")
        parsed_nodes: list[GraphNode] = []
        for entry in nodes:
            if not isinstance(entry, Mapping):
                raise ValueError("Every graph node must be a mapping")
            parsed_nodes.append(GraphNode.from_dict(entry))
        parsed_edges: list[GraphEdge] = []
        for entry in edges:
            if not isinstance(entry, Mapping):
                raise ValueError("Every graph edge must be a mapping")
            parsed_edges.append(GraphEdge.from_dict(entry))
        return cls(
            id=raw["id"],
            title=str(raw.get("title", "")),
            nodes=tuple(parsed_nodes),
            edges=tuple(parsed_edges),
            tags=tuple(str(tag) for tag in tags),
            revision=int(raw.get("revision", 1)),
        )

    @property
    def node_ids(self) -> tuple[str, ...]:
        """Return node identifiers in canonical order, including duplicates."""
        return tuple(node.id for node in self.nodes)

    @property
    def unique_nodes(self) -> tuple[GraphNode, ...]:
        """Return one node per identifier, keeping the first occurrence."""
        seen: set[str] = set()
        result: list[GraphNode] = []
        for node in self.nodes:
            if node.id in seen:
                continue
            seen.add(node.id)
            result.append(node)
        return tuple(result)

    @property
    def node_map(self) -> dict[str, GraphNode]:
        """Return the first node for each identifier."""
        return {node.id: node for node in self.unique_nodes}

    def duplicate_node_ids(self) -> tuple[str, ...]:
        """Return identifiers that appear more than once, sorted."""
        counts: dict[str, int] = {}
        for node in self.nodes:
            counts[node.id] = counts.get(node.id, 0) + 1
        return tuple(sorted(node_id for node_id, count in counts.items() if count > 1))

    def duplicate_edges(self) -> tuple[GraphEdge, ...]:
        """Return edges whose identity key repeats, sorted."""
        counts: dict[tuple[str, str, str], int] = {}
        for edge in self.edges:
            counts[edge.key] = counts.get(edge.key, 0) + 1
        return tuple(edge for edge in self.edges if counts[edge.key] > 1)

    def has_node(self, node_id: str) -> bool:
        """Return whether a node identifier exists."""
        return any(node.id == node_id for node in self.nodes)

    def node(self, node_id: str) -> GraphNode | None:
        """Return the first node with an identifier."""
        for node in self.nodes:
            if node.id == node_id:
                return node
        return None

    def outgoing(self, node_id: str) -> tuple[GraphEdge, ...]:
        """Return outgoing edges sorted by target, relation and weight."""
        edges = (edge for edge in self.edges if edge.source == node_id)
        return tuple(
            sorted(edges, key=lambda edge: (edge.target, edge.relation.value, edge.weight))
        )

    def incoming(self, node_id: str) -> tuple[GraphEdge, ...]:
        """Return incoming edges sorted by source, relation and weight."""
        edges = (edge for edge in self.edges if edge.target == node_id)
        return tuple(
            sorted(edges, key=lambda edge: (edge.source, edge.relation.value, edge.weight))
        )

    def relations(self) -> tuple[Relation, ...]:
        """Return the distinct relations used by edges, sorted."""
        return tuple(sorted({edge.relation for edge in self.edges}, key=lambda item: item.value))

    def kinds(self) -> tuple[NodeKind, ...]:
        """Return the distinct node kinds used, sorted."""
        return tuple(sorted({node.kind for node in self.nodes}, key=lambda item: item.value))

    def with_nodes(self, nodes: Iterable[GraphNode]) -> GraphDocument:
        """Return a copy with a different node set."""
        return GraphDocument(
            id=self.id,
            title=self.title,
            nodes=tuple(nodes),
            edges=self.edges,
            tags=self.tags,
            revision=self.revision,
        )

    def with_edges(self, edges: Iterable[GraphEdge]) -> GraphDocument:
        """Return a copy with a different edge set."""
        return GraphDocument(
            id=self.id,
            title=self.title,
            nodes=self.nodes,
            edges=tuple(edges),
            tags=self.tags,
            revision=self.revision,
        )

    def with_title(self, title: str) -> GraphDocument:
        """Return a copy with a different title."""
        return GraphDocument(
            id=self.id,
            title=title,
            nodes=self.nodes,
            edges=self.edges,
            tags=self.tags,
            revision=self.revision,
        )

    def with_tags(self, tags: Iterable[str]) -> GraphDocument:
        """Return a copy with a different tag set."""
        return GraphDocument(
            id=self.id,
            title=self.title,
            nodes=self.nodes,
            edges=self.edges,
            tags=tuple(tags),
            revision=self.revision,
        )

    def with_revision(self, revision: int) -> GraphDocument:
        """Return a copy stamped with a different revision."""
        return GraphDocument(
            id=self.id,
            title=self.title,
            nodes=self.nodes,
            edges=self.edges,
            tags=self.tags,
            revision=revision,
        )

    def checksum(self) -> str:
        """Return a deterministic checksum of the canonical document."""
        return digest_text(canonical_graph_json(self.as_dict()))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation in canonical order."""
        return {
            "id": self.id,
            "title": self.title,
            "nodes": [node.as_dict() for node in self.nodes],
            "edges": [edge.as_dict() for edge in self.edges],
            "tags": list(self.tags),
            "revision": self.revision,
        }


@dataclass(frozen=True, slots=True)
class GraphStats:
    """Aggregate counters describing a graph."""

    node_count: int = 0
    edge_count: int = 0
    component_count: int = 0
    density: float = 0.0
    isolated_nodes: int = 0
    self_loops: int = 0
    average_degree: float = 0.0
    max_degree: int = 0
    total_weight: float = 0.0
    relation_counts: Mapping[str, int] = field(default_factory=dict)
    kind_counts: Mapping[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in ("node_count", "edge_count", "component_count", "isolated_nodes"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"GraphStats.{name} must be a non-negative integer")
        if self.self_loops < 0:
            raise ValueError("GraphStats.self_loops must be non-negative")
        if not math.isfinite(self.density) or not 0.0 <= self.density <= 1.0:
            raise ValueError("GraphStats.density must be between 0 and 1")
        object.__setattr__(self, "relation_counts", dict(sorted(self.relation_counts.items())))
        object.__setattr__(self, "kind_counts", dict(sorted(self.kind_counts.items())))

    @property
    def is_empty(self) -> bool:
        """Return whether the graph has no nodes."""
        return self.node_count == 0

    @property
    def is_sparse(self) -> bool:
        """Return whether density is below five percent."""
        return self.density < 0.05

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "node_count": self.node_count,
            "edge_count": self.edge_count,
            "component_count": self.component_count,
            "density": self.density,
            "isolated_nodes": self.isolated_nodes,
            "self_loops": self.self_loops,
            "average_degree": self.average_degree,
            "max_degree": self.max_degree,
            "total_weight": self.total_weight,
            "relation_counts": dict(self.relation_counts),
            "kind_counts": dict(self.kind_counts),
        }


@dataclass(frozen=True, slots=True)
class RankingEntry:
    """One row of the degree/influence ranking."""

    node_id: str
    rank: int
    degree: int
    in_degree: int
    out_degree: int
    weighted_degree: float
    influence: float

    def __post_init__(self) -> None:
        validate_node_id(self.node_id)
        if self.rank < 1:
            raise ValueError("Ranking rank must be positive")
        for name in ("degree", "in_degree", "out_degree"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"RankingEntry.{name} must be a non-negative integer")
        if self.degree != self.in_degree + self.out_degree:
            raise ValueError("RankingEntry degree must equal in_degree + out_degree")
        if not math.isfinite(self.weighted_degree) or self.weighted_degree < 0.0:
            raise ValueError("RankingEntry weighted_degree must be non-negative")
        if not math.isfinite(self.influence) or not 0.0 <= self.influence <= 1.0:
            raise ValueError("RankingEntry influence must be between 0 and 1")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "node_id": self.node_id,
            "rank": self.rank,
            "degree": self.degree,
            "in_degree": self.in_degree,
            "out_degree": self.out_degree,
            "weighted_degree": self.weighted_degree,
            "influence": self.influence,
        }


@dataclass(frozen=True, slots=True)
class Component:
    """A connected component of the undirected view of the graph."""

    index: int
    node_ids: tuple[str, ...]
    edge_count: int = 0

    def __post_init__(self) -> None:
        if self.index < 0:
            raise ValueError("Component index must be non-negative")
        node_ids = tuple(self.node_ids)
        if not node_ids:
            raise ValueError("Component cannot be empty")
        for node_id in node_ids:
            validate_node_id(node_id)
        if tuple(sorted(node_ids)) != node_ids:
            raise ValueError("Component node ids must be sorted")
        if len(set(node_ids)) != len(node_ids):
            raise ValueError("Component node ids must be unique")
        if self.edge_count < 0:
            raise ValueError("Component edge count must be non-negative")

    @property
    def size(self) -> int:
        """Return the number of nodes."""
        return len(self.node_ids)

    @property
    def is_isolated(self) -> bool:
        """Return whether the component is a single node without edges."""
        return self.size == 1 and self.edge_count == 0

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "index": self.index,
            "node_ids": list(self.node_ids),
            "size": self.size,
            "edge_count": self.edge_count,
            "isolated": self.is_isolated,
        }


@dataclass(frozen=True, slots=True)
class PathResult:
    """The outcome of a deterministic breadth-first shortest-path search."""

    source: str
    target: str
    found: bool
    path: tuple[str, ...] = ()
    hops: int = 0
    total_weight: float = 0.0
    visited: int = 0

    def __post_init__(self) -> None:
        validate_node_id(self.source)
        validate_node_id(self.target)
        if self.found:
            if len(self.path) < 1:
                raise ValueError("A found path requires at least one node")
            if self.path[0] != self.source or self.path[-1] != self.target:
                raise ValueError("Path must start at source and end at target")
            if self.hops != len(self.path) - 1:
                raise ValueError("Path hops must equal len(path) - 1")
        elif self.path:
            raise ValueError("An unfound path cannot carry nodes")
        if self.visited < 0:
            raise ValueError("Visited count must be non-negative")
        if not math.isfinite(self.total_weight) or self.total_weight < 0.0:
            raise ValueError("Path weight must be non-negative")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "source": self.source,
            "target": self.target,
            "found": self.found,
            "path": list(self.path),
            "hops": self.hops,
            "total_weight": self.total_weight,
            "visited": self.visited,
        }


@dataclass(frozen=True, slots=True)
class Cycle:
    """One elementary directed cycle, rotated to start at its smallest node."""

    nodes: tuple[str, ...]

    def __post_init__(self) -> None:
        nodes = tuple(self.nodes)
        if not nodes:
            raise ValueError("Cycle cannot be empty")
        for node_id in nodes:
            validate_node_id(node_id)
        if len(set(nodes)) != len(nodes):
            raise ValueError("Cycle nodes must be distinct")
        if nodes != self.canonical_nodes(nodes):
            raise ValueError("Cycle nodes must be canonically rotated")
        object.__setattr__(self, "nodes", nodes)

    @staticmethod
    def canonical_nodes(nodes: Sequence[str]) -> tuple[str, ...]:
        """Rotate a closed walk so it starts at the smallest identifier."""
        if not nodes:
            return ()
        smallest = min(range(len(nodes)), key=lambda position: nodes[position])
        return tuple(nodes[smallest:]) + tuple(nodes[:smallest])

    @property
    def length(self) -> int:
        """Return the number of nodes in the cycle."""
        return len(self.nodes)

    @property
    def is_self_loop(self) -> bool:
        """Return whether the cycle is a single self-looping node."""
        return len(self.nodes) == 1

    def edges(self) -> tuple[tuple[str, str], ...]:
        """Return the directed endpoint pairs closing the cycle."""
        pairs: list[tuple[str, str]] = []
        for position, node_id in enumerate(self.nodes):
            pairs.append((node_id, self.nodes[(position + 1) % len(self.nodes)]))
        return tuple(pairs)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "nodes": list(self.nodes),
            "length": self.length,
            "self_loop": self.is_self_loop,
            "key": "->".join((*self.nodes, self.nodes[0])),
        }


@dataclass(frozen=True, slots=True)
class LayoutOptions:
    """Geometry knobs for the deterministic layered layout."""

    direction: str = "vertical"
    node_width: int = 180
    node_height: int = 44
    gap_x: int = 48
    gap_y: int = 72
    margin: int = 24

    def __post_init__(self) -> None:
        if self.direction not in {"vertical", "horizontal"}:
            raise ValueError(f"Unknown layout direction: {self.direction}")
        for name in ("node_width", "node_height", "gap_x", "gap_y", "margin"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"LayoutOptions.{name} must be a non-negative integer")
        if self.node_width < 1 or self.node_height < 1:
            raise ValueError("Layout nodes must have a positive size")

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> LayoutOptions:
        """Build options from a decoded wire mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Layout options must be a mapping")
        known = {"direction", "node_width", "node_height", "gap_x", "gap_y", "margin"}
        unknown = sorted(set(raw) - known)
        if unknown:
            raise ValueError(f"Unknown layout fields: {', '.join(unknown)}")
        defaults = LayoutOptions()
        return cls(
            direction=str(raw.get("direction", defaults.direction)),
            node_width=int(raw.get("node_width", defaults.node_width)),
            node_height=int(raw.get("node_height", defaults.node_height)),
            gap_x=int(raw.get("gap_x", defaults.gap_x)),
            gap_y=int(raw.get("gap_y", defaults.gap_y)),
            margin=int(raw.get("margin", defaults.margin)),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "direction": self.direction,
            "node_width": self.node_width,
            "node_height": self.node_height,
            "gap_x": self.gap_x,
            "gap_y": self.gap_y,
            "margin": self.margin,
        }


@dataclass(frozen=True, slots=True)
class LayoutNode:
    """A positioned node produced by the layered layout."""

    id: str
    label: str
    kind: NodeKind
    level: int
    order: int
    x: int
    y: int
    width: int
    height: int

    def __post_init__(self) -> None:
        validate_node_id(self.id)
        object.__setattr__(self, "kind", NodeKind.parse(self.kind))
        if self.level < 0 or self.order < 0:
            raise ValueError("Layout level and order must be non-negative")
        if self.width < 1 or self.height < 1:
            raise ValueError("Layout node size must be positive")

    @property
    def center_x(self) -> float:
        """Return the horizontal center."""
        return self.x + self.width / 2

    @property
    def center_y(self) -> float:
        """Return the vertical center."""
        return self.y + self.height / 2

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "label": self.label,
            "kind": self.kind.value,
            "level": self.level,
            "order": self.order,
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
        }


@dataclass(frozen=True, slots=True)
class LayoutEdge:
    """A positioned edge with straight-line endpoints for an SVG canvas."""

    source: str
    target: str
    relation: Relation
    weight: float
    x1: float
    y1: float
    x2: float
    y2: float

    def __post_init__(self) -> None:
        validate_node_id(self.source)
        validate_node_id(self.target)
        object.__setattr__(self, "relation", Relation.parse(self.relation))
        object.__setattr__(self, "weight", coerce_weight(self.weight))

    @property
    def is_self_loop(self) -> bool:
        """Return whether the edge loops on one node."""
        return self.source == self.target

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "source": self.source,
            "target": self.target,
            "relation": self.relation.value,
            "weight": self.weight,
            "x1": self.x1,
            "y1": self.y1,
            "x2": self.x2,
            "y2": self.y2,
        }


@dataclass(frozen=True, slots=True)
class GraphLayout:
    """A complete deterministic layout ready for an SVG canvas."""

    graph_id: str
    nodes: tuple[LayoutNode, ...] = ()
    edges: tuple[LayoutEdge, ...] = ()
    width: int = 0
    height: int = 0
    levels: int = 0
    direction: str = "vertical"

    def __post_init__(self) -> None:
        validate_node_id(self.graph_id)
        if self.width < 0 or self.height < 0 or self.levels < 0:
            raise ValueError("Layout dimensions and levels must be non-negative")

    @property
    def node_count(self) -> int:
        """Return the number of positioned nodes."""
        return len(self.nodes)

    @property
    def edge_count(self) -> int:
        """Return the number of positioned edges."""
        return len(self.edges)

    def node(self, node_id: str) -> LayoutNode | None:
        """Return the positioned node with an identifier."""
        for node in self.nodes:
            if node.id == node_id:
                return node
        return None

    def nodes_at(self, level: int) -> tuple[LayoutNode, ...]:
        """Return the nodes of one layer ordered by position."""
        return tuple(node for node in self.nodes if node.level == level)

    def checksum(self) -> str:
        """Return a deterministic checksum of the layout."""
        return digest_text(canonical_graph_json(self.as_dict()))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "graph_id": self.graph_id,
            "nodes": [node.as_dict() for node in self.nodes],
            "edges": [edge.as_dict() for edge in self.edges],
            "width": self.width,
            "height": self.height,
            "levels": self.levels,
            "direction": self.direction,
        }


@dataclass(frozen=True, slots=True)
class GraphAnalysis:
    """A bundled analysis report for one graph."""

    graph_id: str
    stats: GraphStats
    components: tuple[Component, ...] = ()
    cycles: tuple[Cycle, ...] = ()
    ranking: tuple[RankingEntry, ...] = ()

    def __post_init__(self) -> None:
        validate_node_id(self.graph_id)

    @property
    def has_cycles(self) -> bool:
        """Return whether any cycle was detected."""
        return bool(self.cycles)

    @property
    def acyclic(self) -> bool:
        """Return whether the graph is a DAG."""
        return not self.cycles

    def top_nodes(self, limit: int = 5) -> tuple[RankingEntry, ...]:
        """Return the highest ranked nodes."""
        return self.ranking[: max(0, limit)]

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "graph_id": self.graph_id,
            "stats": self.stats.as_dict(),
            "components": [component.as_dict() for component in self.components],
            "cycles": [cycle.as_dict() for cycle in self.cycles],
            "ranking": [entry.as_dict() for entry in self.ranking],
            "has_cycles": self.has_cycles,
        }


def summarize_issues(issues: Iterable[ValidationIssue]) -> str:
    """Return a compact one-line summary of validation issues."""
    listed = tuple(issues)
    if not listed:
        return "No issues"
    if len(listed) == 1:
        return listed[0].message
    return f"{listed[0].message} (+{len(listed) - 1} more)"
