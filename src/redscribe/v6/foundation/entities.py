"""Entity records, links and graph queries for the v6 foundation.

The store is an in-memory, deterministic model of the client's entity graph.
Identifiers are typed, links are immutable, and every query returns tuples so a
caller cannot mutate internal state.
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.foundation.registry import fuzzy_score
from redscribe.v6.foundation.types import (
    MAX_TITLE_LENGTH,
    EntityId,
    EntityKind,
    EntityLink,
    EntityRef,
    ValidationIssue,
    canonical_json,
    validate_entity_id,
)
from redscribe.v6.foundation.validation import (
    CODE_INVALID_TYPE,
    CODE_INVALID_VALUE,
    CODE_MISSING_FIELD,
    ValidationReport,
    validate_entity_id_value,
    validate_payload,
)

DEFAULT_RELATION = "relates"


@dataclass(frozen=True, slots=True)
class EntityRecord:
    """The canonical stored form of a first-class entity."""

    id: EntityId
    title: str
    summary: str = ""
    tags: tuple[str, ...] = ()
    revision: int = 1
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.id, EntityId):
            raise ValueError("EntityRecord.id must be an EntityId")
        if not isinstance(self.title, str) or not self.title.strip():
            raise ValueError("Entity title cannot be blank")
        if len(self.title) > MAX_TITLE_LENGTH:
            raise ValueError(f"Entity title exceeds {MAX_TITLE_LENGTH} characters")
        if not isinstance(self.summary, str):
            raise ValueError("Entity summary must be text")
        if len(self.summary) > 8192:
            raise ValueError("Entity summary is too long")
        if (
            not isinstance(self.revision, int)
            or isinstance(self.revision, bool)
            or self.revision < 1
        ):
            raise ValueError("Entity revision must be a positive integer")
        if not isinstance(self.metadata, Mapping):
            raise ValueError("Entity metadata must be a mapping")
        tags = tuple(sorted({tag.strip().casefold() for tag in self.tags if tag.strip()}))
        if any(len(tag) > 64 for tag in tags):
            raise ValueError("Entity tags cannot exceed 64 characters")
        object.__setattr__(self, "tags", tags)
        object.__setattr__(self, "metadata", dict(self.metadata))

    @classmethod
    def from_ref(cls, ref: EntityRef, summary: str = "") -> EntityRecord:
        """Create a record from a reference."""
        return cls(id=ref.id, title=ref.title, summary=summary)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> EntityRecord:
        """Build a record from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Entity payload must be a mapping")
        raw_id = raw.get("id")
        if not isinstance(raw_id, (str, EntityId)):
            raise ValueError("Entity payload requires a string id")
        entity_id = validate_entity_id(raw_id)
        return cls(
            id=entity_id,
            title=str(raw["title"]),
            summary=str(raw.get("summary", "")),
            tags=tuple(str(tag) for tag in raw.get("tags", ())),
            revision=int(raw.get("revision", 1)),
            metadata=dict(raw.get("metadata", {})),
        )

    @property
    def kind(self) -> EntityKind:
        """Return the entity kind."""
        return self.id.kind

    @property
    def ref(self) -> EntityRef:
        """Return a lightweight reference for this record."""
        return EntityRef(id=self.id, title=self.title, kind=self.kind)

    def with_updates(
        self,
        *,
        title: str | None = None,
        summary: str | None = None,
        tags: Sequence[str] | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> EntityRecord:
        """Return an updated record with an incremented revision."""
        return EntityRecord(
            id=self.id,
            title=self.title if title is None else title,
            summary=self.summary if summary is None else summary,
            tags=self.tags if tags is None else tuple(tags),
            revision=self.revision + 1,
            metadata=dict(self.metadata) if metadata is None else dict(metadata),
        )

    def matches(self, query: str) -> int:
        """Return a fuzzy relevance score against title, summary and tags."""
        needle = query.strip().casefold()
        if not needle:
            return 0
        score = fuzzy_score(needle, self.title)
        if self.summary and needle in self.summary.casefold():
            score = max(score, 40)
        for tag in self.tags:
            if tag.startswith(needle):
                score = max(score, 50)
        if str(self.id).casefold().startswith(needle):
            score = max(score, 70)
        return score

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": str(self.id),
            "kind": self.id.kind.value,
            "title": self.title,
            "summary": self.summary,
            "tags": list(self.tags),
            "revision": self.revision,
            "metadata": dict(self.metadata),
        }


class EntityStore:
    """Validated entity records and their typed links."""

    def __init__(self) -> None:
        self._records: dict[str, EntityRecord] = {}
        self._links: dict[tuple[str, str, str], EntityLink] = {}

    def __len__(self) -> int:
        """Return the number of stored records."""
        return len(self._records)

    def put(self, record: EntityRecord | EntityRef | Mapping[str, Any]) -> EntityRecord:
        """Insert or update an entity, bumping the revision on real changes."""
        resolved = self._resolve_record(record)
        key = str(resolved.id)
        existing = self._records.get(key)
        if existing is None:
            self._records[key] = resolved
            return resolved
        if _same_content(existing, resolved):
            return existing
        updated = EntityRecord(
            id=existing.id,
            title=resolved.title,
            summary=resolved.summary,
            tags=resolved.tags,
            revision=existing.revision + 1,
            metadata=dict(resolved.metadata),
        )
        self._records[key] = updated
        return updated

    def _resolve_record(
        self,
        record: EntityRecord | EntityRef | Mapping[str, Any],
    ) -> EntityRecord:
        """Normalize accepted input types into a record."""
        if isinstance(record, EntityRecord):
            return record
        if isinstance(record, EntityRef):
            return EntityRecord.from_ref(record)
        if isinstance(record, Mapping):
            return EntityRecord.from_dict(record)
        raise ValueError("Unsupported entity input")

    def get(self, entity_id: EntityId | str) -> EntityRecord | None:
        """Return a record by typed identifier or wire form."""
        return self._records.get(str(validate_entity_id(entity_id)))

    def require(self, entity_id: EntityId | str) -> EntityRecord:
        """Return a record, raising when absent."""
        record = self.get(entity_id)
        if record is None:
            raise KeyError(f"Unknown entity: {entity_id}")
        return record

    def delete(self, entity_id: EntityId | str) -> bool:
        """Delete a record and every link touching it."""
        key = str(validate_entity_id(entity_id))
        if key not in self._records:
            return False
        del self._records[key]
        for link_key in tuple(self._links):
            if key in (link_key[0], link_key[1]):
                del self._links[link_key]
        return True

    def list(self) -> tuple[EntityRecord, ...]:
        """Return all records ordered by identifier."""
        return tuple(self._records[key] for key in sorted(self._records))

    def by_kind(self, kind: EntityKind | str) -> tuple[EntityRecord, ...]:
        """Return all records of a kind."""
        resolved = EntityKind.parse(kind)
        return tuple(record for record in self.list() if record.kind is resolved)

    def by_title(self, title: str) -> tuple[EntityRecord, ...]:
        """Return records whose title matches text case-insensitively."""
        needle = title.strip().casefold()
        return tuple(record for record in self.list() if record.title.casefold() == needle)

    def search(
        self,
        query: str,
        *,
        kinds: Iterable[EntityKind | str] = (),
        limit: int = 20,
    ) -> tuple[EntityRecord, ...]:
        """Return records ranked by fuzzy relevance."""
        if limit < 1:
            raise ValueError("Search limit must be positive")
        allowed = {EntityKind.parse(kind) for kind in kinds}
        scored: list[tuple[int, str, EntityRecord]] = []
        for record in self.list():
            if allowed and record.kind not in allowed:
                continue
            score = record.matches(query)
            if score:
                scored.append((-score, str(record.id), record))
        scored.sort(key=lambda item: (item[0], item[1]))
        return tuple(item[2] for item in scored[:limit])

    def link(self, link: EntityLink) -> EntityLink:
        """Add or replace a typed link after checking both endpoints."""
        if not isinstance(link, EntityLink):
            raise ValueError("link expects an EntityLink")
        source = str(link.source)
        target = str(link.target)
        if source not in self._records or target not in self._records:
            raise KeyError("Link endpoints must exist in the store")
        self._links[link.key] = link
        return link

    def link_ids(
        self,
        source: EntityId | str,
        target: EntityId | str,
        relation: str = DEFAULT_RELATION,
        weight: float = 1.0,
    ) -> EntityLink:
        """Build and add a link from identifier values."""
        return self.link(
            EntityLink(
                source=validate_entity_id(source),
                target=validate_entity_id(target),
                relation=relation,
                weight=weight,
            )
        )

    def unlink(
        self,
        source: EntityId | str,
        target: EntityId | str,
        relation: str = DEFAULT_RELATION,
    ) -> bool:
        """Remove one link, returning whether it existed."""
        key = (
            str(validate_entity_id(source)),
            str(validate_entity_id(target)),
            relation.strip().casefold(),
        )
        if key not in self._links:
            return False
        del self._links[key]
        return True

    def related(
        self,
        entity_id: EntityId | str,
        relation: str = "",
    ) -> tuple[EntityLink, ...]:
        """Return links incident to an entity, optionally by relation."""
        key = str(validate_entity_id(entity_id))
        wanted = relation.strip().casefold()
        selected = [
            link
            for link_key, link in self._links.items()
            if key in (link_key[0], link_key[1]) and (not wanted or link.relation == wanted)
        ]
        return tuple(sorted(selected, key=lambda link: link.key))

    def neighbors(
        self,
        entity_id: EntityId | str,
        relation: str = "",
        *,
        max_depth: int = 1,
    ) -> tuple[EntityId, ...]:
        """Return distinct neighboring identifiers within a depth."""
        if max_depth < 1:
            raise ValueError("max_depth must be positive")
        origin = validate_entity_id(entity_id)
        visited: set[str] = {str(origin)}
        frontier: deque[tuple[str, int]] = deque([(str(origin), 0)])
        while frontier:
            current, depth = frontier.popleft()
            if depth >= max_depth:
                continue
            for link in self.related(current, relation):
                other = link.target if str(link.source) == current else link.source
                other_key = str(other)
                if other_key in visited:
                    continue
                visited.add(other_key)
                frontier.append((other_key, depth + 1))
        visited.discard(str(origin))
        return tuple(validate_entity_id(key) for key in sorted(visited))

    def edges(self) -> tuple[EntityLink, ...]:
        """Return all links ordered by their keys."""
        return tuple(self._links[key] for key in sorted(self._links))

    def validate(self) -> tuple[ValidationIssue, ...]:
        """Validate records and links, including dangling endpoints."""
        report = ValidationReport()
        for key in sorted(self._records):
            record = self._records[key]
            report.extend(validate_entity_id_value(str(record.id), key))
            if record.kind is not validate_entity_id(key).kind:
                report.error(CODE_INVALID_VALUE, "Record kind disagrees with its key", key)
            if not record.title.strip():
                report.error(CODE_INVALID_VALUE, "Record title is blank", key)
            report.merge(validate_payload(record.metadata, path=f"{key}.metadata"))
        for link in self.edges():
            path = "/".join(link.key)
            if str(link.source) not in self._records:
                report.error(CODE_MISSING_FIELD, "Link source is missing", f"{path}.source")
            if str(link.target) not in self._records:
                report.error(CODE_MISSING_FIELD, "Link target is missing", f"{path}.target")
            if link.is_self_link:
                report.error(CODE_INVALID_VALUE, "Self links are not allowed", path)
            if not 0.0 <= link.weight <= 1.0:
                report.error(CODE_INVALID_VALUE, "Link weight is out of range", f"{path}.weight")
        return report.issues

    def integrity_check(self) -> bool:
        """Return whether the store is internally consistent."""
        return not self.validate()

    def snapshot(self) -> dict[str, object]:
        """Return a serializable snapshot of records and links."""
        return {
            "entities": [record.as_dict() for record in self.list()],
            "links": [link.as_dict() for link in self.edges()],
            "checksum": canonical_json(
                {
                    "entities": [record.as_dict() for record in self.list()],
                    "links": [link.as_dict() for link in self.edges()],
                }
            ),
        }

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Replace store contents from a snapshot."""
        raw_entities = payload.get("entities", ())
        raw_links = payload.get("links", ())
        if not isinstance(raw_entities, Sequence) or not isinstance(raw_links, Sequence):
            raise ValueError("Snapshot entities and links must be sequences")
        records: dict[str, EntityRecord] = {}
        for entry in raw_entities:
            record = EntityRecord.from_dict(entry)
            records[str(record.id)] = record
        links: dict[tuple[str, str, str], EntityLink] = {}
        for entry in raw_links:
            link = _link_from_mapping(entry)
            links[link.key] = link
        self._records = records
        self._links = links

    def clear(self) -> None:
        """Remove every record and link."""
        self._records.clear()
        self._links.clear()

    def graph(self) -> EntityGraph:
        """Build a graph view of the current store."""
        return EntityGraph(self)


def _same_content(left: EntityRecord, right: EntityRecord) -> bool:
    """Compare records while ignoring the revision counter."""
    left_payload = left.as_dict()
    right_payload = right.as_dict()
    left_payload.pop("revision")
    right_payload.pop("revision")
    return left_payload == right_payload


def _link_from_mapping(raw: Mapping[str, Any]) -> EntityLink:
    """Build a link from a decoded mapping."""
    if not isinstance(raw, Mapping):
        raise ValueError("Link payload must be a mapping")
    return EntityLink(
        source=validate_entity_id(raw["source"]),
        target=validate_entity_id(raw["target"]),
        relation=str(raw.get("relation", DEFAULT_RELATION)),
        weight=float(raw.get("weight", 1.0)),
    )


@dataclass(frozen=True, slots=True)
class DegreeEntry:
    """An entity identifier paired with its undirected degree."""

    entity: EntityId
    degree: int

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"entity": str(self.entity), "degree": self.degree}


class EntityGraph:
    """Read-only graph queries over a frozen snapshot of entity links."""

    def __init__(
        self,
        store: EntityStore | None = None,
        *,
        records: Iterable[EntityRecord] = (),
        links: Iterable[EntityLink] = (),
    ) -> None:
        if store is not None:
            records = store.list()
            links = store.edges()
        self._nodes: tuple[EntityId, ...] = tuple(
            sorted(
                (record.id for record in records),
                key=str,
            )
        )
        self._edges: tuple[EntityLink, ...] = tuple(sorted(links, key=lambda link: link.key))
        self._adjacency: dict[str, tuple[str, ...]] = self._build_adjacency()

    def _build_adjacency(self) -> dict[str, tuple[str, ...]]:
        """Build a sorted adjacency map from the edge set."""
        adjacency: dict[str, set[str]] = {str(node): set() for node in self._nodes}
        for link in self._edges:
            source = str(link.source)
            target = str(link.target)
            adjacency.setdefault(source, set()).add(target)
            adjacency.setdefault(target, set()).add(source)
        return {key: tuple(sorted(value)) for key, value in adjacency.items()}

    def nodes(self) -> tuple[EntityId, ...]:
        """Return graph nodes in stable order."""
        return self._nodes

    def edges(self) -> tuple[EntityLink, ...]:
        """Return graph edges in stable order."""
        return self._edges

    def node_keys(self) -> tuple[str, ...]:
        """Return the string keys of all nodes."""
        return tuple(str(node) for node in self._nodes)

    def has(self, entity_id: EntityId | str) -> bool:
        """Return whether a node exists."""
        return str(validate_entity_id(entity_id)) in self._adjacency

    def neighbors(self, entity_id: EntityId | str) -> tuple[str, ...]:
        """Return adjacent node keys in stable order."""
        return self._adjacency.get(str(validate_entity_id(entity_id)), ())

    def degree(self, entity_id: EntityId | str) -> int:
        """Return the undirected degree of a node."""
        return len(self.neighbors(entity_id))

    def degree_report(self) -> tuple[DegreeEntry, ...]:
        """Return degree entries for every node."""
        return tuple(
            DegreeEntry(entity=node, degree=len(self._adjacency[str(node)])) for node in self._nodes
        )

    def components(self) -> tuple[frozenset[EntityId], ...]:
        """Return connected components ordered by their smallest member."""
        unresolved = set(self._adjacency)
        components: list[frozenset[EntityId]] = []
        while unresolved:
            seed = min(unresolved)
            found: set[str] = set()
            pending = [seed]
            while pending:
                current = pending.pop()
                if current in found:
                    continue
                found.add(current)
                pending.extend(set(self._adjacency[current]) - found)
            unresolved -= found
            component = frozenset(validate_entity_id(key) for key in found)
            components.append(component)
        components.sort(key=lambda component: min(str(node) for node in component))
        return tuple(components)

    def largest_component(self) -> frozenset[EntityId]:
        """Return the largest component, preferring the lowest key on ties."""
        ranked = sorted(
            self.components(),
            key=lambda component: (-len(component), min(str(node) for node in component)),
        )
        return ranked[0] if ranked else frozenset()

    def shortest_path(
        self,
        source: EntityId | str,
        target: EntityId | str,
    ) -> tuple[EntityId, ...]:
        """Return the shortest path including endpoints, or an empty tuple."""
        start = str(validate_entity_id(source))
        finish = str(validate_entity_id(target))
        if start not in self._adjacency or finish not in self._adjacency:
            return ()
        if start == finish:
            return (validate_entity_id(start),)
        previous: dict[str, str | None] = {start: None}
        pending = deque([start])
        while pending:
            current = pending.popleft()
            for neighbor in self._adjacency[current]:
                if neighbor in previous:
                    continue
                previous[neighbor] = current
                if neighbor == finish:
                    return self._reconstruct(previous, finish)
                pending.append(neighbor)
        return ()

    def _reconstruct(self, previous: Mapping[str, str | None], finish: str) -> tuple[EntityId, ...]:
        """Rebuild a path from a predecessor map."""
        path: list[str] = []
        current: str | None = finish
        while current is not None:
            path.append(current)
            current = previous[current]
        path.reverse()
        return tuple(validate_entity_id(key) for key in path)

    def distance(self, source: EntityId | str, target: EntityId | str) -> int:
        """Return the shortest path length, or -1 when unreachable."""
        path = self.shortest_path(source, target)
        return len(path) - 1 if path else -1

    def is_connected(self) -> bool:
        """Return whether all nodes belong to one component."""
        return len(self.components()) <= 1

    def has_cycle(self) -> bool:
        """Return whether the undirected graph contains a cycle."""
        parent: dict[str, str | None] = {}

        def find(node: str) -> str:
            root = node
            while parent.get(root) is not None:
                root = parent[root] or root
            while parent.get(node) is not None:
                ancestor = parent[node] or node
                parent[node] = root
                node = ancestor
            return root

        for node in sorted(self._adjacency):
            parent[node] = None
        for link in self._edges:
            left = find(str(link.source))
            right = find(str(link.target))
            if left == right:
                return True
            parent[right] = left
        return False

    def density(self) -> float:
        """Return the undirected edge density of the graph."""
        count = len(self._nodes)
        if count < 2:
            return 0.0
        return round(len(self._edges) / (count * (count - 1) / 2), 6)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe graph representation."""
        return {
            "nodes": [str(node) for node in self._nodes],
            "edges": [link.as_dict() for link in self._edges],
            "degrees": [entry.as_dict() for entry in self.degree_report()],
            "components": [
                sorted(str(node) for node in component) for component in self.components()
            ],
        }


def build_graph(
    records: Iterable[EntityRecord] = (),
    links: Iterable[EntityLink] = (),
) -> EntityGraph:
    """Build a graph from explicit collections."""
    return EntityGraph(records=records, links=links)


def degree_histogram(graph: EntityGraph) -> dict[int, int]:
    """Count nodes by degree."""
    histogram: dict[int, int] = defaultdict(int)
    for entry in graph.degree_report():
        histogram[entry.degree] += 1
    return {key: histogram[key] for key in sorted(histogram)}


def validate_links(
    links: Iterable[EntityLink],
    known: Iterable[EntityId],
) -> tuple[ValidationIssue, ...]:
    """Validate a link collection against a set of known nodes."""
    available = {str(node) for node in known}
    report = ValidationReport()
    for link in links:
        path = "/".join(link.key)
        if str(link.source) not in available:
            report.error(CODE_MISSING_FIELD, "Unknown link source", f"{path}.source")
        if str(link.target) not in available:
            report.error(CODE_MISSING_FIELD, "Unknown link target", f"{path}.target")
        if link.is_self_link:
            report.error(CODE_INVALID_TYPE, "Self link", path)
    return report.issues
