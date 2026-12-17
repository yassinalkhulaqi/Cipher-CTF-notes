"""Immutable contracts for the v6 local sync and backup engine.

The models in this module are shared by the change log, the version-vector
algebra, the merge strategies, the JSON API and the TypeScript sync console.
They carry no wall-clock values: ordering is expressed with per-replica
monotonic sequences and Lamport clocks, so change sets, checkpoints and
digests are reproducible across processes and machines.

Every public value object is a frozen slotted dataclass that validates its
invariants in ``__post_init__``. Mappings are copied and counters are
normalized so equal values always have equal canonical JSON.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue, canonical_json

API_VERSION = "6.0"
SYNC_SCHEMA = "sync.v1"

MAX_REPLICA_ID_LENGTH = 64
MAX_ENTITY_ID_LENGTH = 128
MAX_LABEL_LENGTH = 120
MAX_VECTOR_REPLICAS = 32
MAX_COUNTER = 1_000_000_000
MAX_LAMPORT = 1_000_000_000
MAX_PAYLOAD_KEYS = 64
MAX_HEADS = 64
DIGEST_LENGTH = 64
DEFAULT_LIMIT = 50
MAX_LIMIT = 200
CHECKPOINT_PREFIX = "ckpt"

REASON_ACCEPTED = "accepted"
REASON_DUPLICATE = "duplicate"
REASON_COMPACTED = "compacted"

_REPLICA_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_ENTITY_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_CHECKPOINT_PATTERN = re.compile(r"^ckpt-[0-9]{6}$")
_DIGEST_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_CHANGE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}@[1-9][0-9]*$")


class ChangeKind(str, Enum):
    """The operation carried by a change-log entry."""

    PUT = "put"
    DELETE = "delete"

    @classmethod
    def parse(cls, value: ChangeKind | str) -> ChangeKind:
        """Parse a change kind from an enum member or case-insensitive text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown change kind: {value}")

    @property
    def is_delete(self) -> bool:
        """Return whether this kind removes an entity."""
        return self is ChangeKind.DELETE

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class VersionRelation(str, Enum):
    """The causal relation between two version vectors."""

    EQUAL = "equal"
    BEFORE = "before"
    AFTER = "after"
    CONCURRENT = "concurrent"

    @classmethod
    def parse(cls, value: VersionRelation | str) -> VersionRelation:
        """Parse a relation from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown version relation: {value}")

    @property
    def reversed(self) -> VersionRelation:
        """Return the relation with left and right swapped."""
        return {
            VersionRelation.EQUAL: VersionRelation.EQUAL,
            VersionRelation.BEFORE: VersionRelation.AFTER,
            VersionRelation.AFTER: VersionRelation.BEFORE,
            VersionRelation.CONCURRENT: VersionRelation.CONCURRENT,
        }[self]

    @property
    def ordered(self) -> bool:
        """Return whether the relation is causal (not concurrent)."""
        return self is not VersionRelation.CONCURRENT

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class ConflictKind(str, Enum):
    """Why a set of concurrent heads needs a merge decision."""

    UPDATE_UPDATE = "update_update"
    UPDATE_DELETE = "update_delete"
    DELETE_DELETE = "delete_delete"

    @classmethod
    def parse(cls, value: ConflictKind | str) -> ConflictKind:
        """Parse a conflict kind from text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown conflict kind: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class ConflictStatus(str, Enum):
    """Whether a conflict has been resolved by a merge strategy."""

    OPEN = "open"
    RESOLVED = "resolved"

    @classmethod
    def parse(cls, value: ConflictStatus | str) -> ConflictStatus:
        """Parse a conflict status from text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown conflict status: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class ResolutionStrategy(str, Enum):
    """How concurrent heads of one entity are collapsed into state."""

    LAMPORT_LAST_WRITER = "lamport_last_writer"
    KEEP_BOTH = "keep_both"
    FIELD_MERGE = "field_merge"
    MANUAL = "manual"

    @classmethod
    def parse(cls, value: ResolutionStrategy | str) -> ResolutionStrategy:
        """Parse a strategy from text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown resolution strategy: {value}")

    @property
    def automatic(self) -> bool:
        """Return whether the strategy resolves without an operator."""
        return self is not ResolutionStrategy.MANUAL

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


@dataclass(frozen=True, slots=True, order=True)
class ReplicaId:
    """A validated identifier for one replica of the notebook."""

    value: str

    def __post_init__(self) -> None:
        if not isinstance(self.value, str) or not _REPLICA_PATTERN.match(self.value):
            raise ValueError(f"Invalid replica id: {self.value!r}")

    @classmethod
    def parse(cls, raw: ReplicaId | str) -> ReplicaId:
        """Parse a replica id from text or return an existing value."""
        if isinstance(raw, ReplicaId):
            return raw
        if not isinstance(raw, str):
            raise ValueError(f"Invalid replica id: {raw}")
        return cls(value=raw.strip())

    def __str__(self) -> str:
        """Render the wire form."""
        return self.value

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


@dataclass(frozen=True, slots=True)
class VersionVector:
    """Per-replica counters describing everything a replica has observed.

    Counters at zero are dropped so the canonical form is unique: two vectors
    are equal exactly when their canonical JSON is equal. A vector with no
    counters is the bottom of the causal order and is before every other
    vector.
    """

    counters: Mapping[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.counters, Mapping):
            raise ValueError("Version vector counters must be a mapping")
        normalized: dict[str, int] = {}
        for raw_key in sorted(self.counters, key=str):
            key = str(raw_key)
            ReplicaId.parse(key)
            value = self.counters[raw_key]
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"Invalid counter for {key}: {value}")
            if value > MAX_COUNTER:
                raise ValueError(f"Counter for {key} exceeds {MAX_COUNTER}")
            if value:
                normalized[key] = value
        if len(normalized) > MAX_VECTOR_REPLICAS:
            raise ValueError(f"Version vector exceeds {MAX_VECTOR_REPLICAS} replicas")
        object.__setattr__(self, "counters", normalized)

    @classmethod
    def empty(cls) -> VersionVector:
        """Return the bottom vector."""
        return cls()

    @classmethod
    def of(cls, values: Mapping[str, int]) -> VersionVector:
        """Build a vector from a mapping of replica counters."""
        return cls(counters=dict(values))

    @classmethod
    def from_pairs(cls, pairs: Iterable[tuple[str, int]]) -> VersionVector:
        """Build a vector from replica/counter pairs, keeping the maximum."""
        counters: dict[str, int] = {}
        for replica, counter in pairs:
            counters[replica] = max(counters.get(replica, 0), counter)
        return cls(counters=counters)

    def __contains__(self, replica: object) -> bool:
        return isinstance(replica, str) and replica in self.counters

    def get(self, replica: ReplicaId | str) -> int:
        """Return the counter for a replica, defaulting to zero."""
        return self.counters.get(str(replica), 0)

    def incremented(self, replica: ReplicaId | str, amount: int = 1) -> VersionVector:
        """Return a copy with one replica counter increased."""
        if not isinstance(amount, int) or isinstance(amount, bool) or amount < 1:
            raise ValueError("Increment must be a positive integer")
        key = str(ReplicaId.parse(replica))
        merged = dict(self.counters)
        merged[key] = merged.get(key, 0) + amount
        if merged[key] > MAX_COUNTER:
            raise ValueError(f"Counter for {key} exceeds {MAX_COUNTER}")
        return VersionVector.of(merged)

    def merged(self, *others: VersionVector) -> VersionVector:
        """Return the component-wise maximum of several vectors."""
        merged = dict(self.counters)
        for other in others:
            if not isinstance(other, VersionVector):
                raise ValueError("Can only merge version vectors")
            for key, value in other.counters.items():
                merged[key] = max(merged.get(key, 0), value)
        return VersionVector.of(merged)

    def compare(self, other: VersionVector) -> VersionRelation:
        """Return the causal relation between two vectors."""
        if not isinstance(other, VersionVector):
            raise ValueError("Can only compare version vectors")
        keys = set(self.counters) | set(other.counters)
        less = all(self.get(key) <= other.get(key) for key in keys)
        greater = all(self.get(key) >= other.get(key) for key in keys)
        if less and greater:
            return VersionRelation.EQUAL
        if less:
            return VersionRelation.BEFORE
        if greater:
            return VersionRelation.AFTER
        return VersionRelation.CONCURRENT

    def dominates(self, other: VersionVector) -> bool:
        """Return whether this vector is equal to or after another."""
        relation = self.compare(other)
        return relation in {VersionRelation.AFTER, VersionRelation.EQUAL}

    def strictly_dominates(self, other: VersionVector) -> bool:
        """Return whether this vector is strictly after another."""
        return self.compare(other) is VersionRelation.AFTER

    def concurrent_with(self, other: VersionVector) -> bool:
        """Return whether neither vector has seen the other."""
        return self.compare(other) is VersionRelation.CONCURRENT

    def missing_from(self, other: VersionVector) -> VersionVector:
        """Return the counters of this vector that another vector lacks."""
        return VersionVector.of(
            {
                key: value - other.get(key)
                for key, value in self.counters.items()
                if value > other.get(key)
            }
        )

    def distance(self, other: VersionVector) -> int:
        """Return the sum of absolute counter differences."""
        keys = set(self.counters) | set(other.counters)
        return sum(abs(self.get(key) - other.get(key)) for key in keys)

    def without(self, replica: ReplicaId | str) -> VersionVector:
        """Return a copy with one replica counter removed."""
        key = str(replica)
        return VersionVector.of({k: v for k, v in self.counters.items() if k != key})

    @property
    def replicas(self) -> tuple[str, ...]:
        """Return the contributing replica ids in sorted order."""
        return tuple(sorted(self.counters))

    @property
    def total(self) -> int:
        """Return the sum of all counters."""
        return sum(self.counters.values())

    @property
    def is_empty(self) -> bool:
        """Return whether no replica contributed."""
        return not self.counters

    def digest(self) -> str:
        """Return a deterministic digest of the vector."""
        return content_digest(self.as_dict())

    def as_dict(self) -> dict[str, int]:
        """Return a JSON-safe, sorted representation."""
        return dict(self.counters)


@dataclass(frozen=True, slots=True)
class ChangeEntry:
    """One immutable operation in an append-only change log.

    ``sequence`` is monotonic per originating replica, ``lamport`` is a logical
    clock used to break concurrency deterministically, and ``revision`` is the
    version vector the author held after the change. ``digest`` covers the
    operation kind and payload so a put and a delete can never collide.
    """

    replica: ReplicaId
    sequence: int
    entity_id: str
    revision: VersionVector
    lamport: int
    kind: ChangeKind = ChangeKind.PUT
    payload: Mapping[str, Any] = field(default_factory=dict)
    digest: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "replica", ReplicaId.parse(self.replica))
        if (
            not isinstance(self.sequence, int)
            or isinstance(self.sequence, bool)
            or self.sequence < 1
        ):
            raise ValueError("Change sequence must be a positive integer")
        if not isinstance(self.entity_id, str) or not _ENTITY_PATTERN.match(self.entity_id):
            raise ValueError(f"Invalid entity id: {self.entity_id}")
        object.__setattr__(self, "kind", ChangeKind.parse(self.kind))
        if not isinstance(self.revision, VersionVector):
            raise ValueError("Change revision must be a VersionVector")
        if self.revision.get(self.replica) < 1:
            raise ValueError("Change revision must include the originating replica")
        if (
            not isinstance(self.lamport, int)
            or isinstance(self.lamport, bool)
            or not 0 <= self.lamport <= MAX_LAMPORT
        ):
            raise ValueError(f"Lamport clock must be between 0 and {MAX_LAMPORT}")
        if not isinstance(self.payload, Mapping):
            raise ValueError("Change payload must be a mapping")
        if len(self.payload) > MAX_PAYLOAD_KEYS:
            raise ValueError(f"Change payload exceeds {MAX_PAYLOAD_KEYS} keys")
        for key in self.payload:
            if not isinstance(key, str) or not key:
                raise ValueError("Change payload keys must be non-empty strings")
        copied = dict(self.payload)
        try:
            canonical_json(copied)
        except (TypeError, ValueError) as error:
            raise ValueError(f"Change payload is not JSON-serializable: {error}") from error
        if self.kind.is_delete and copied:
            raise ValueError("Delete changes cannot carry a payload")
        object.__setattr__(self, "payload", copied)
        expected = payload_digest(self.kind, copied)
        if self.digest:
            if not is_digest(self.digest):
                raise ValueError("Change digest must be 64 lowercase hex characters")
            if self.digest != expected:
                raise ValueError(f"Change digest mismatch for {self.change_id}")
        object.__setattr__(self, "digest", expected)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> ChangeEntry:
        """Build an entry from a decoded wire payload."""
        if not isinstance(raw, Mapping):
            raise ValueError("Change payload must be a mapping")
        revision = raw.get("revision", {})
        if isinstance(revision, VersionVector):
            vector = revision
        elif isinstance(revision, Mapping):
            vector = VersionVector.of({str(key): int(value) for key, value in revision.items()})
        else:
            raise ValueError("Change revision must be a mapping")
        payload = raw.get("payload", {})
        if not isinstance(payload, Mapping):
            raise ValueError("Change payload must be a mapping")
        return cls(
            replica=ReplicaId.parse(str(raw["replica"])),
            sequence=int(raw["sequence"]),
            entity_id=str(raw["entity_id"]),
            revision=vector,
            lamport=int(raw.get("lamport", 0)),
            kind=ChangeKind.parse(str(raw.get("kind", ChangeKind.PUT.value))),
            payload=dict(payload),
            digest=str(raw.get("digest", "")),
        )

    @property
    def change_id(self) -> str:
        """Return the stable ``replica@sequence`` identity of the change."""
        return f"{self.replica.value}@{self.sequence}"

    @property
    def sort_key(self) -> tuple[int, str, int]:
        """Return the deterministic total order used by merges."""
        return (self.lamport, self.replica.value, self.sequence)

    @property
    def is_delete(self) -> bool:
        """Return whether the change removes the entity."""
        return self.kind.is_delete

    @property
    def fields(self) -> tuple[str, ...]:
        """Return the sorted payload field names."""
        return tuple(sorted(self.payload))

    def dominates(self, other: ChangeEntry) -> bool:
        """Return whether this change causally includes another."""
        return self.revision.dominates(other.revision)

    def concurrent_with(self, other: ChangeEntry) -> bool:
        """Return whether two changes are causally unrelated."""
        return self.revision.concurrent_with(other.revision)

    def is_from(self, replica: ReplicaId | str) -> bool:
        """Return whether the change originated at a replica."""
        return self.replica.value == str(replica)

    def value(self, name: str, default: Any = None) -> Any:
        """Return one payload value."""
        return self.payload.get(name, default)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "replica": self.replica.value,
            "sequence": self.sequence,
            "entity_id": self.entity_id,
            "kind": self.kind.value,
            "revision": self.revision.as_dict(),
            "lamport": self.lamport,
            "payload": dict(self.payload),
            "digest": self.digest,
            "change_id": self.change_id,
        }


@dataclass(frozen=True, slots=True)
class AppliedLog:
    """The per-origin sequences a replica has already applied.

    A mapping (not a single high-water mark) is kept because changes may arrive
    out of order: a replica can hold sequence 3 without 2. The frontier is the
    highest contiguous prefix, which is what catch-up plans report.
    """

    positions: Mapping[str, tuple[int, ...]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.positions, Mapping):
            raise ValueError("Applied positions must be a mapping")
        normalized: dict[str, tuple[int, ...]] = {}
        for raw_key, raw_values in self.positions.items():
            key = str(ReplicaId.parse(str(raw_key)))
            values = sorted({int(value) for value in raw_values})
            if any(value < 1 for value in values):
                raise ValueError("Applied sequences must be positive")
            if values:
                normalized[key] = tuple(values)
        object.__setattr__(self, "positions", normalized)

    @classmethod
    def empty(cls) -> AppliedLog:
        """Return an empty tracker."""
        return cls()

    def has(self, replica: ReplicaId | str, sequence: int) -> bool:
        """Return whether one origin sequence was applied."""
        return sequence in self.positions.get(str(replica), ())

    def has_change(self, change: ChangeEntry) -> bool:
        """Return whether a change was applied."""
        return self.has(change.replica, change.sequence)

    def marked(self, change: ChangeEntry) -> AppliedLog:
        """Return a copy with one change marked as applied."""
        merged = {key: set(values) for key, values in self.positions.items()}
        merged.setdefault(change.replica.value, set()).add(change.sequence)
        return AppliedLog(positions={key: tuple(sorted(values)) for key, values in merged.items()})

    def marked_many(self, changes: Iterable[ChangeEntry]) -> AppliedLog:
        """Return a copy with several changes marked as applied."""
        current = self
        for change in changes:
            current = current.marked(change)
        return current

    def frontier(self, replica: ReplicaId | str) -> int:
        """Return the highest contiguous applied sequence for a replica."""
        expected = 0
        for value in self.positions.get(str(replica), ()):
            if value != expected + 1:
                break
            expected = value
        return expected

    def highest(self, replica: ReplicaId | str) -> int:
        """Return the highest applied sequence for a replica, gaps allowed."""
        values = self.positions.get(str(replica), ())
        return values[-1] if values else 0

    def missing(self, changes: Iterable[ChangeEntry]) -> tuple[ChangeEntry, ...]:
        """Return the changes that were not applied yet, preserving order."""
        return tuple(change for change in changes if not self.has_change(change))

    def merge(self, other: AppliedLog) -> AppliedLog:
        """Return the union of two trackers."""
        merged = {key: set(values) for key, values in self.positions.items()}
        for key, values in other.positions.items():
            merged.setdefault(key, set()).update(values)
        return AppliedLog(positions={key: tuple(sorted(values)) for key, values in merged.items()})

    @property
    def count(self) -> int:
        """Return the total number of applied changes."""
        return sum(len(values) for values in self.positions.values())

    @property
    def replicas(self) -> tuple[str, ...]:
        """Return the origin replicas in sorted order."""
        return tuple(sorted(self.positions))

    def summary(self) -> dict[str, int]:
        """Return the contiguous frontier per origin replica."""
        return {replica: self.frontier(replica) for replica in self.replicas}

    def as_dict(self) -> dict[str, list[int]]:
        """Return a JSON-safe representation."""
        return {key: list(values) for key, values in self.positions.items()}


@dataclass(frozen=True, slots=True)
class EntitySnapshot:
    """The materialized state of one entity (or its tombstone)."""

    entity_id: str
    payload: Mapping[str, Any] = field(default_factory=dict)
    deleted: bool = False
    revision: VersionVector = field(default_factory=VersionVector)
    lamport: int = 0
    heads: tuple[str, ...] = ()
    digest: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.entity_id, str) or not _ENTITY_PATTERN.match(self.entity_id):
            raise ValueError(f"Invalid entity id: {self.entity_id}")
        if not isinstance(self.payload, Mapping):
            raise ValueError("Entity payload must be a mapping")
        copied = dict(self.payload)
        if not isinstance(self.deleted, bool):
            raise ValueError("Entity deleted flag must be a boolean")
        if self.deleted and copied:
            raise ValueError("A tombstone cannot carry a payload")
        try:
            canonical_json(copied)
        except (TypeError, ValueError) as error:
            raise ValueError(f"Entity payload is not JSON-serializable: {error}") from error
        object.__setattr__(self, "payload", copied)
        if not isinstance(self.revision, VersionVector):
            raise ValueError("Entity revision must be a VersionVector")
        if not isinstance(self.lamport, int) or isinstance(self.lamport, bool) or self.lamport < 0:
            raise ValueError("Entity lamport clock must be a non-negative integer")
        heads = tuple(sorted({str(head) for head in self.heads}))
        for head in heads:
            if not _CHANGE_ID_PATTERN.match(head):
                raise ValueError(f"Invalid head change id: {head}")
        if len(heads) > MAX_HEADS:
            raise ValueError(f"Entity exceeds {MAX_HEADS} heads")
        object.__setattr__(self, "heads", heads)
        expected = content_digest(
            {"entity_id": self.entity_id, "payload": copied, "deleted": self.deleted}
        )
        if self.digest and self.digest != expected:
            raise ValueError(f"Entity digest mismatch for {self.entity_id}")
        object.__setattr__(self, "digest", expected)

    @property
    def is_tombstone(self) -> bool:
        """Return whether the entity was deleted."""
        return self.deleted

    @property
    def fields(self) -> tuple[str, ...]:
        """Return the sorted payload field names."""
        return tuple(sorted(self.payload))

    def value(self, name: str, default: Any = None) -> Any:
        """Return one payload value."""
        return self.payload.get(name, default)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "entity_id": self.entity_id,
            "payload": dict(self.payload),
            "deleted": self.deleted,
            "revision": self.revision.as_dict(),
            "lamport": self.lamport,
            "heads": list(self.heads),
            "digest": self.digest,
        }


@dataclass(frozen=True, slots=True)
class ConflictRecord:
    """A deterministic record of concurrent heads for one entity."""

    conflict_id: str
    entity_id: str
    kind: ConflictKind
    heads: tuple[str, ...]
    base_digest: str = ""
    head_digests: tuple[str, ...] = ()
    overlapping_fields: tuple[str, ...] = ()
    strategy: ResolutionStrategy = ResolutionStrategy.LAMPORT_LAST_WRITER
    status: ConflictStatus = ConflictStatus.OPEN
    resolved_payload: Mapping[str, Any] = field(default_factory=dict)
    unresolved_fields: tuple[str, ...] = ()
    winner: str = ""
    discarded: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.conflict_id, str) or not self.conflict_id:
            raise ValueError("Conflict id cannot be blank")
        if not isinstance(self.entity_id, str) or not _ENTITY_PATTERN.match(self.entity_id):
            raise ValueError(f"Invalid conflict entity id: {self.entity_id}")
        object.__setattr__(self, "kind", ConflictKind.parse(self.kind))
        heads = tuple(sorted({str(head) for head in self.heads}))
        if len(heads) < 2:
            raise ValueError("A conflict requires at least two heads")
        for head in heads:
            if not _CHANGE_ID_PATTERN.match(head):
                raise ValueError(f"Invalid conflict head: {head}")
        object.__setattr__(self, "heads", heads)
        object.__setattr__(self, "strategy", ResolutionStrategy.parse(self.strategy))
        object.__setattr__(self, "status", ConflictStatus.parse(self.status))
        object.__setattr__(self, "overlapping_fields", tuple(sorted(set(self.overlapping_fields))))
        object.__setattr__(self, "unresolved_fields", tuple(sorted(set(self.unresolved_fields))))
        object.__setattr__(self, "discarded", tuple(sorted(set(self.discarded))))
        object.__setattr__(self, "head_digests", tuple(self.head_digests))
        object.__setattr__(self, "resolved_payload", dict(self.resolved_payload))
        if self.base_digest and not is_digest(self.base_digest):
            raise ValueError("Conflict base digest must be 64 lowercase hex characters")
        for digest in self.head_digests:
            if not is_digest(digest):
                raise ValueError("Conflict head digests must be 64 lowercase hex characters")

    @property
    def is_open(self) -> bool:
        """Return whether the conflict still needs a decision."""
        return self.status is ConflictStatus.OPEN

    @property
    def resolved(self) -> bool:
        """Return whether the conflict was resolved."""
        return self.status is ConflictStatus.RESOLVED

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "conflict_id": self.conflict_id,
            "entity_id": self.entity_id,
            "kind": self.kind.value,
            "heads": list(self.heads),
            "base_digest": self.base_digest,
            "head_digests": list(self.head_digests),
            "overlapping_fields": list(self.overlapping_fields),
            "strategy": self.strategy.value,
            "status": self.status.value,
            "resolved_payload": dict(self.resolved_payload),
            "unresolved_fields": list(self.unresolved_fields),
            "winner": self.winner,
            "discarded": list(self.discarded),
        }


@dataclass(frozen=True, slots=True)
class EntityResolution:
    """The outcome of resolving every known change for one entity."""

    entity_id: str
    entities: tuple[EntitySnapshot, ...] = ()
    conflicts: tuple[ConflictRecord, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.entity_id, str) or not _ENTITY_PATTERN.match(self.entity_id):
            raise ValueError(f"Invalid entity id: {self.entity_id}")
        object.__setattr__(self, "entities", tuple(self.entities))
        object.__setattr__(self, "conflicts", tuple(self.conflicts))
        for entity in self.entities:
            if not isinstance(entity, EntitySnapshot):
                raise ValueError("Resolution entities must be EntitySnapshot values")
        for conflict in self.conflicts:
            if not isinstance(conflict, ConflictRecord):
                raise ValueError("Resolution conflicts must be ConflictRecord values")

    @property
    def primary(self) -> EntitySnapshot | None:
        """Return the first materialized entity, if any."""
        return self.entities[0] if self.entities else None

    @property
    def resolved(self) -> bool:
        """Return whether every conflict is resolved."""
        return all(conflict.resolved for conflict in self.conflicts)

    @property
    def primary_ids(self) -> tuple[str, ...]:
        """Return the identifiers produced by the resolution."""
        return tuple(entity.entity_id for entity in self.entities)

    def conflict(self, conflict_id: str) -> ConflictRecord | None:
        """Return one conflict by identifier."""
        return next(
            (conflict for conflict in self.conflicts if conflict.conflict_id == conflict_id),
            None,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "entity_id": self.entity_id,
            "entities": [entity.as_dict() for entity in self.entities],
            "conflicts": [conflict.as_dict() for conflict in self.conflicts],
            "resolved": self.resolved,
        }


@dataclass(frozen=True, slots=True)
class Checkpoint:
    """A named, integrity-digested backup of a replica state and log prefix."""

    checkpoint_id: str
    sequence: int
    entry_count: int
    state_digest: str
    log_digest: str
    label: str = ""
    vector: VersionVector = field(default_factory=VersionVector)

    def __post_init__(self) -> None:
        if not isinstance(self.checkpoint_id, str) or not _CHECKPOINT_PATTERN.match(
            self.checkpoint_id
        ):
            raise ValueError(f"Invalid checkpoint id: {self.checkpoint_id}")
        for name in ("sequence", "entry_count"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"Checkpoint {name} must be a non-negative integer")
        if not is_digest(self.state_digest) or not is_digest(self.log_digest):
            raise ValueError("Checkpoint digests must be 64 lowercase hex characters")
        if len(self.label) > MAX_LABEL_LENGTH:
            raise ValueError(f"Checkpoint label exceeds {MAX_LABEL_LENGTH} characters")
        if not isinstance(self.vector, VersionVector):
            raise ValueError("Checkpoint vector must be a VersionVector")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "checkpoint_id": self.checkpoint_id,
            "sequence": self.sequence,
            "entry_count": self.entry_count,
            "state_digest": self.state_digest,
            "log_digest": self.log_digest,
            "label": self.label,
            "vector": self.vector.as_dict(),
        }


@dataclass(frozen=True, slots=True)
class CompactionResult:
    """What a change-log compaction dropped and kept."""

    checkpoint_id: str
    dropped: int
    kept: int
    base_position: int
    state_digest: str = ""

    def __post_init__(self) -> None:
        if self.dropped < 0 or self.kept < 0 or self.base_position < 0:
            raise ValueError("Compaction counts cannot be negative")
        if not isinstance(self.checkpoint_id, str) or not _CHECKPOINT_PATTERN.match(
            self.checkpoint_id
        ):
            raise ValueError(f"Invalid compaction checkpoint id: {self.checkpoint_id}")
        if self.state_digest and not is_digest(self.state_digest):
            raise ValueError("Compaction state digest must be 64 lowercase hex characters")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "checkpoint_id": self.checkpoint_id,
            "dropped": self.dropped,
            "kept": self.kept,
            "base_position": self.base_position,
            "state_digest": self.state_digest,
        }


@dataclass(frozen=True, slots=True)
class CatchUpPlan:
    """The changes a replica still needs to be current."""

    replica: ReplicaId
    entries: tuple[ChangeEntry, ...] = ()
    from_vector: VersionVector = field(default_factory=VersionVector)
    to_vector: VersionVector = field(default_factory=VersionVector)
    needs_checkpoint: bool = False
    checkpoint_id: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "replica", ReplicaId.parse(self.replica))
        object.__setattr__(self, "entries", tuple(self.entries))
        if not isinstance(self.from_vector, VersionVector) or not isinstance(
            self.to_vector, VersionVector
        ):
            raise ValueError("Catch-up vectors must be VersionVector values")
        if self.needs_checkpoint and (
            not isinstance(self.checkpoint_id, str)
            or not _CHECKPOINT_PATTERN.match(self.checkpoint_id)
        ):
            raise ValueError("Catch-up checkpoint id is invalid")

    @property
    def count(self) -> int:
        """Return the number of pending changes."""
        return len(self.entries)

    @property
    def is_empty(self) -> bool:
        """Return whether the replica needs nothing."""
        return not self.entries and not self.needs_checkpoint

    @property
    def change_ids(self) -> tuple[str, ...]:
        """Return pending change identifiers in plan order."""
        return tuple(entry.change_id for entry in self.entries)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "replica": self.replica.value,
            "count": self.count,
            "from_vector": self.from_vector.as_dict(),
            "to_vector": self.to_vector.as_dict(),
            "needs_checkpoint": self.needs_checkpoint,
            "checkpoint_id": self.checkpoint_id,
            "entries": [entry.as_dict() for entry in self.entries],
        }


@dataclass(frozen=True, slots=True)
class SyncReport:
    """The outcome of pushing pending changes from one replica to another."""

    source: ReplicaId
    target: ReplicaId
    strategy: ResolutionStrategy = ResolutionStrategy.LAMPORT_LAST_WRITER
    transferred: int = 0
    skipped: int = 0
    conflicts: int = 0
    resolved: int = 0
    before: VersionVector = field(default_factory=VersionVector)
    after: VersionVector = field(default_factory=VersionVector)

    def __post_init__(self) -> None:
        object.__setattr__(self, "source", ReplicaId.parse(self.source))
        object.__setattr__(self, "target", ReplicaId.parse(self.target))
        object.__setattr__(self, "strategy", ResolutionStrategy.parse(self.strategy))
        if self.transferred < 0 or self.skipped < 0 or self.conflicts < 0 or self.resolved < 0:
            raise ValueError("Sync report counters cannot be negative")

    @property
    def changed(self) -> bool:
        """Return whether the target vector moved."""
        return self.before.compare(self.after) is not VersionRelation.EQUAL

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "source": self.source.value,
            "target": self.target.value,
            "strategy": self.strategy.value,
            "transferred": self.transferred,
            "skipped": self.skipped,
            "conflicts": self.conflicts,
            "resolved": self.resolved,
            "before": self.before.as_dict(),
            "after": self.after.as_dict(),
            "changed": self.changed,
        }


@dataclass(frozen=True, slots=True)
class ReplicaSummary:
    """A compact report of one replica's state."""

    replica: ReplicaId
    clock: int = 0
    vector: VersionVector = field(default_factory=VersionVector)
    applied: AppliedLog = field(default_factory=AppliedLog)
    pending: int = 0
    entities: int = 0
    tombstones: int = 0
    conflicts: int = 0
    open_conflicts: int = 0
    strategy: ResolutionStrategy = ResolutionStrategy.LAMPORT_LAST_WRITER

    def __post_init__(self) -> None:
        object.__setattr__(self, "replica", ReplicaId.parse(self.replica))
        object.__setattr__(self, "strategy", ResolutionStrategy.parse(self.strategy))
        for name in ("clock", "pending", "entities", "tombstones", "conflicts", "open_conflicts"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"Replica summary {name} must be a non-negative integer")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "replica": self.replica.value,
            "clock": self.clock,
            "vector": self.vector.as_dict(),
            "applied": self.applied.as_dict(),
            "frontier": self.applied.summary(),
            "pending": self.pending,
            "entities": self.entities,
            "tombstones": self.tombstones,
            "conflicts": self.conflicts,
            "open_conflicts": self.open_conflicts,
            "strategy": self.strategy.value,
        }


@dataclass(frozen=True, slots=True)
class ApplyResult:
    """The effect of feeding one change into one replica."""

    replica: ReplicaId
    change_id: str
    applied: bool
    reason: str
    conflicts: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "replica", ReplicaId.parse(self.replica))
        if not _CHANGE_ID_PATTERN.match(self.change_id):
            raise ValueError(f"Invalid change id: {self.change_id}")
        if self.reason not in {REASON_ACCEPTED, REASON_DUPLICATE, REASON_COMPACTED}:
            raise ValueError(f"Unknown apply reason: {self.reason}")
        object.__setattr__(self, "conflicts", tuple(sorted(set(self.conflicts))))

    @property
    def is_new(self) -> bool:
        """Return whether the change added new information."""
        return self.applied

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "replica": self.replica.value,
            "change_id": self.change_id,
            "applied": self.applied,
            "reason": self.reason,
            "conflicts": list(self.conflicts),
        }


@dataclass(frozen=True, slots=True)
class ResolutionOutcome:
    """The entities produced by resolving one conflict."""

    conflict_id: str
    entity_id: str
    strategy: ResolutionStrategy
    entities: tuple[str, ...] = ()
    resolved_fields: tuple[str, ...] = ()
    unresolved_fields: tuple[str, ...] = ()
    discarded: tuple[str, ...] = ()
    status: ConflictStatus = ConflictStatus.RESOLVED

    def __post_init__(self) -> None:
        if not self.conflict_id:
            raise ValueError("Resolution outcome requires a conflict id")
        if not isinstance(self.entity_id, str) or not _ENTITY_PATTERN.match(self.entity_id):
            raise ValueError(f"Invalid resolution entity id: {self.entity_id}")
        object.__setattr__(self, "strategy", ResolutionStrategy.parse(self.strategy))
        object.__setattr__(self, "status", ConflictStatus.parse(self.status))
        object.__setattr__(self, "entities", tuple(sorted(set(self.entities))))
        object.__setattr__(self, "resolved_fields", tuple(sorted(set(self.resolved_fields))))
        object.__setattr__(self, "unresolved_fields", tuple(sorted(set(self.unresolved_fields))))
        object.__setattr__(self, "discarded", tuple(sorted(set(self.discarded))))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "conflict_id": self.conflict_id,
            "entity_id": self.entity_id,
            "strategy": self.strategy.value,
            "entities": list(self.entities),
            "resolved_fields": list(self.resolved_fields),
            "unresolved_fields": list(self.unresolved_fields),
            "discarded": list(self.discarded),
            "status": self.status.value,
        }


def is_digest(value: object) -> bool:
    """Return whether a value looks like a sha256 hex digest."""
    return isinstance(value, str) and _DIGEST_PATTERN.match(value) is not None


def is_change_id(value: object) -> bool:
    """Return whether a value looks like a ``replica@sequence`` change id."""
    return isinstance(value, str) and _CHANGE_ID_PATTERN.match(value) is not None


def is_entity_id(value: object) -> bool:
    """Return whether a value is a valid sync entity identifier."""
    return (
        isinstance(value, str)
        and len(value) <= MAX_ENTITY_ID_LENGTH
        and _ENTITY_PATTERN.match(value) is not None
    )


def content_digest(value: object) -> str:
    """Return the sha256 of a value's canonical JSON."""
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def payload_digest(kind: ChangeKind | str, payload: Mapping[str, Any]) -> str:
    """Return the digest binding an operation kind to its payload."""
    resolved = ChangeKind.parse(kind)
    return content_digest({"kind": resolved.value, "payload": dict(payload)})


def state_digest(entities: Iterable[EntitySnapshot]) -> str:
    """Return the digest of a materialized entity state."""
    ordered = sorted(entities, key=lambda entity: entity.entity_id)
    return content_digest([entity.as_dict() for entity in ordered])


def log_digest(entries: Iterable[ChangeEntry]) -> str:
    """Return the digest of a change-log prefix, preserving order."""
    return content_digest([entry.as_dict() for entry in entries])


def short_digest(digest: str, length: int = 12) -> str:
    """Return a truncated digest for display."""
    if length < 1:
        return ""
    return digest[:length]


def sort_changes(changes: Iterable[ChangeEntry]) -> tuple[ChangeEntry, ...]:
    """Return changes in deterministic merge order."""
    return tuple(sorted(changes, key=lambda change: change.sort_key))


def change_ids(changes: Iterable[ChangeEntry]) -> tuple[str, ...]:
    """Return change identifiers in deterministic order."""
    return tuple(change.change_id for change in sort_changes(changes))


def clamp_limit(limit: object, default: int = DEFAULT_LIMIT) -> int:
    """Clamp a page size into the supported range."""
    if not isinstance(limit, int) or isinstance(limit, bool):
        return default
    return max(1, min(MAX_LIMIT, limit))


def clamp_offset(offset: object) -> int:
    """Clamp an offset to a non-negative integer."""
    if not isinstance(offset, int) or isinstance(offset, bool):
        return 0
    return max(0, offset)


def issues_to_dict(issues: Sequence[ValidationIssue]) -> list[dict[str, str]]:
    """Render validation issues for an API error body."""
    return [issue.as_dict() for issue in issues]
