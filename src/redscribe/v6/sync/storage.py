"""Append-only change log and integrity-checked backup storage.

The change log keeps operations in arrival order while each entry keeps its
own per-replica sequence, so two replicas can exchange entries without losing
identity. Compaction removes a prefix that a checkpoint already captured; the
checkpoint keeps the prefix digest so the logical log can still be verified.

The backup store keeps named checkpoints together with the exact entity state
and log prefix they describe. Every payload is re-verified on construction and
on restore: a corrupted digest is an error, never a silent accept.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue, canonical_json
from redscribe.v6.foundation.validation import (
    CODE_INVALID_CHECKSUM,
    CODE_INVALID_VALUE,
    ValidationReport,
)
from redscribe.v6.sync.types import (
    ChangeEntry,
    Checkpoint,
    EntitySnapshot,
    ReplicaId,
    VersionVector,
    content_digest,
    is_change_id,
    log_digest,
    state_digest,
)
from redscribe.v6.sync.validation import (
    CODE_DUPLICATE,
    CODE_INVALID_CHECKPOINT,
    CODE_INVALID_SEQUENCE,
    validate_change_entry,
)


class ChangeLogError(RuntimeError):
    """Raised when the change log violates an append-only invariant."""


class BackupIntegrityError(RuntimeError):
    """Raised when a checkpoint payload does not match its digests."""


@dataclass(frozen=True, slots=True)
class StoredCheckpoint:
    """A checkpoint record bundled with the data it protects."""

    checkpoint: Checkpoint
    entries: tuple[ChangeEntry, ...] = ()
    entities: tuple[EntitySnapshot, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.checkpoint, Checkpoint):
            raise ValueError("Stored checkpoint requires a Checkpoint record")
        object.__setattr__(self, "entries", tuple(self.entries))
        object.__setattr__(self, "entities", tuple(self.entities))
        for entry in self.entries:
            if not isinstance(entry, ChangeEntry):
                raise ValueError("Stored checkpoint entries must be changes")
        for entity in self.entities:
            if not isinstance(entity, EntitySnapshot):
                raise ValueError("Stored checkpoint entities must be snapshots")
        if self.checkpoint.entry_count != len(self.entries):
            raise BackupIntegrityError(
                f"Checkpoint {self.checkpoint.checkpoint_id} entry count mismatch"
            )
        if self.checkpoint.log_digest != log_digest(self.entries):
            raise BackupIntegrityError(
                f"Checkpoint {self.checkpoint.checkpoint_id} log digest mismatch"
            )
        if self.checkpoint.state_digest != state_digest(self.entities):
            raise BackupIntegrityError(
                f"Checkpoint {self.checkpoint.checkpoint_id} state digest mismatch"
            )

    @property
    def checkpoint_id(self) -> str:
        """Return the checkpoint identifier."""
        return self.checkpoint.checkpoint_id

    @property
    def entity_count(self) -> int:
        """Return how many entities the checkpoint captured."""
        return len(self.entities)

    def entity(self, entity_id: str) -> EntitySnapshot | None:
        """Return one captured entity by identifier."""
        return next(
            (entity for entity in self.entities if entity.entity_id == entity_id),
            None,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "checkpoint": self.checkpoint.as_dict(),
            "entries": [entry.as_dict() for entry in self.entries],
            "entities": [entity.as_dict() for entity in self.entities],
        }


class ChangeLog:
    """An append-only, compactable log of changes from any replica."""

    def __init__(self) -> None:
        self._entries: list[ChangeEntry] = []
        self._positions: dict[str, int] = {}
        self._last_sequence: dict[str, int] = {}
        self._base_position = 0
        self._base_digest = ""

    def __len__(self) -> int:
        """Return the number of retained entries."""
        return len(self._entries)

    def __iter__(self) -> Iterator[ChangeEntry]:
        return iter(tuple(self._entries))

    def __contains__(self, change_id: object) -> bool:
        return isinstance(change_id, str) and change_id in self._positions

    @property
    def base_position(self) -> int:
        """Return how many entries were compacted away."""
        return self._base_position

    @property
    def head_position(self) -> int:
        """Return the absolute position of the last logical entry."""
        return self._base_position + len(self._entries)

    @property
    def is_compacted(self) -> bool:
        """Return whether a prefix was compacted."""
        return self._base_position > 0

    def append(self, entry: ChangeEntry) -> ChangeEntry:
        """Append one change, rejecting duplicates and replayed sequences."""
        if not isinstance(entry, ChangeEntry):
            raise ChangeLogError("Only ChangeEntry values can be appended")
        if entry.change_id in self._positions:
            raise ChangeLogError(f"Duplicate change: {entry.change_id}")
        previous = self._last_sequence.get(entry.replica.value, 0)
        if entry.sequence <= previous:
            raise ChangeLogError(
                f"Sequence for {entry.replica.value} must increase: "
                f"{entry.sequence} after {previous}"
            )
        self._entries.append(entry)
        self._positions[entry.change_id] = len(self._entries) - 1
        self._last_sequence[entry.replica.value] = entry.sequence
        return entry

    def extend(self, entries: Iterable[ChangeEntry]) -> tuple[ChangeEntry, ...]:
        """Append several changes in order."""
        return tuple(self.append(entry) for entry in entries)

    def get(self, change_id: str) -> ChangeEntry | None:
        """Return one change by identifier."""
        index = self._positions.get(change_id)
        return None if index is None else self._entries[index]

    def require(self, change_id: str) -> ChangeEntry:
        """Return one change or raise ``KeyError``."""
        entry = self.get(change_id)
        if entry is None:
            raise KeyError(f"Unknown change: {change_id}")
        return entry

    def position_of(self, change_id: str) -> int | None:
        """Return the absolute 1-based position of a change."""
        index = self._positions.get(change_id)
        return None if index is None else self._base_position + index + 1

    def entries(
        self,
        *,
        offset: int = 0,
        limit: int | None = None,
    ) -> tuple[ChangeEntry, ...]:
        """Return a page of retained entries."""
        start = max(0, offset)
        window = self._entries[start:] if limit is None else self._entries[start : start + limit]
        return tuple(window)

    def since(self, position: int) -> tuple[ChangeEntry, ...]:
        """Return entries strictly after a logical position.

        Positions inside a compacted prefix are treated as the base: callers
        that need to know whether history was dropped should check
        :attr:`base_position` first.
        """
        start = max(0, position - self._base_position)
        return tuple(self._entries[start:])

    def for_entity(self, entity_id: str) -> tuple[ChangeEntry, ...]:
        """Return every retained change for one entity."""
        return tuple(entry for entry in self._entries if entry.entity_id == entity_id)

    def for_replica(self, replica: ReplicaId | str) -> tuple[ChangeEntry, ...]:
        """Return every retained change from one replica."""
        key = str(replica)
        return tuple(entry for entry in self._entries if entry.replica.value == key)

    def entities(self) -> tuple[str, ...]:
        """Return the entity ids mentioned by the log, sorted."""
        return tuple(sorted({entry.entity_id for entry in self._entries}))

    def replicas(self) -> tuple[str, ...]:
        """Return the origin replicas, sorted."""
        return tuple(sorted({entry.replica.value for entry in self._entries}))

    def vector(self) -> VersionVector:
        """Return the merged revision of every retained entry."""
        vector = VersionVector.empty()
        for entry in self._entries:
            vector = vector.merged(entry.revision)
        return vector

    def last_sequence(self, replica: ReplicaId | str) -> int:
        """Return the highest accepted sequence for a replica."""
        return self._last_sequence.get(str(replica), 0)

    def prefix_entries(self, position: int | None = None) -> tuple[ChangeEntry, ...]:
        """Return the logical entries up to a position for checkpointing.

        The compacted prefix is no longer available as entries; callers must
        have a checkpoint that already captured it. When ``position`` reaches
        into the compacted range a :class:`ChangeLogError` is raised.
        """
        target = self.head_position if position is None else position
        if target < self._base_position:
            raise ChangeLogError(
                f"Position {target} is inside the compacted prefix ({self._base_position})"
            )
        return tuple(self._entries[: target - self._base_position])

    def prefix_digest(self, position: int | None = None) -> str:
        """Return the digest of the logical log up to a position."""
        target = self.head_position if position is None else position
        if target == self._base_position:
            return self._base_digest or content_digest([])
        entries = self.prefix_entries(target)
        if self._base_digest:
            return content_digest(
                {"base": self._base_digest, "entries": [entry.as_dict() for entry in entries]}
            )
        return log_digest(entries)

    def digest(self) -> str:
        """Return the digest of the whole logical log."""
        return self.prefix_digest()

    def compact(self, up_to_position: int) -> int:
        """Drop a prefix that a checkpoint already protects; return the count."""
        target = min(max(0, up_to_position), self.head_position)
        if target <= self._base_position:
            return 0
        prefix_digest = self.prefix_digest(target)
        drop = target - self._base_position
        dropped = self._entries[:drop]
        self._entries = self._entries[drop:]
        for entry in dropped:
            del self._positions[entry.change_id]
        self._positions = {entry.change_id: index for index, entry in enumerate(self._entries)}
        self._base_position = target
        self._base_digest = prefix_digest
        return drop

    def snapshot(self) -> dict[str, object]:
        """Return a fully serializable log snapshot."""
        return {
            "schema": "sync.log.v1",
            "base_position": self._base_position,
            "base_digest": self._base_digest,
            "entries": [entry.as_dict() for entry in self._entries],
        }

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Rebuild the log from a snapshot, verifying every entry."""
        if not isinstance(payload, Mapping):
            raise ChangeLogError("Log snapshot must be a mapping")
        raw_entries = payload.get("entries", ())
        if isinstance(raw_entries, (str, bytes)) or not isinstance(raw_entries, Sequence):
            raise ChangeLogError("Log snapshot entries must be a sequence")
        base_position = payload.get("base_position", 0)
        if (
            not isinstance(base_position, int)
            or isinstance(base_position, bool)
            or base_position < 0
        ):
            raise ChangeLogError("Log base position must be a non-negative integer")
        base_digest = str(payload.get("base_digest", ""))
        decoded: list[ChangeEntry] = []
        for entry in raw_entries:
            if not isinstance(entry, Mapping):
                raise ChangeLogError("Log snapshot entries must be mappings")
            decoded.append(ChangeEntry.from_dict(entry))
        self.clear()
        self._base_position = base_position
        self._base_digest = base_digest
        self.extend(decoded)

    def to_jsonl(self) -> str:
        """Encode the retained entries as one canonical JSON object per line."""
        return "\n".join(encode_change(entry) for entry in self._entries)

    @classmethod
    def from_jsonl(cls, text: str) -> ChangeLog:
        """Decode a log from JSON lines, skipping blank lines."""
        log = cls()
        for line in text.splitlines():
            stripped = line.strip()
            if stripped:
                log.append(decode_change(stripped))
        return log

    def validate(self) -> tuple[ValidationIssue, ...]:
        """Verify ordering, digests and per-replica sequences."""
        report = ValidationReport()
        seen: set[str] = set()
        last: dict[str, int] = {}
        for index, entry in enumerate(self._entries):
            path = f"entries[{index}]"
            report.merge(validate_change_entry(entry, path))
            if entry.change_id in seen:
                report.error(CODE_DUPLICATE, f"Duplicate change: {entry.change_id}", path)
            seen.add(entry.change_id)
            previous = last.get(entry.replica.value, 0)
            if entry.sequence <= previous:
                report.error(
                    CODE_INVALID_SEQUENCE,
                    f"Sequence for {entry.replica.value} is not increasing",
                    path,
                )
            last[entry.replica.value] = entry.sequence
        if self._base_digest and self._base_position == 0:
            report.error(
                CODE_INVALID_VALUE,
                "Base digest requires a compacted prefix",
                "base_digest",
            )
        return report.issues

    def clear(self) -> None:
        """Drop every entry and the compacted prefix."""
        self._entries.clear()
        self._positions.clear()
        self._last_sequence.clear()
        self._base_position = 0
        self._base_digest = ""


class BackupStore:
    """Named checkpoints with verified payloads and monotonic identifiers."""

    def __init__(self) -> None:
        self._checkpoints: dict[str, StoredCheckpoint] = {}

    def __len__(self) -> int:
        """Return the number of stored checkpoints."""
        return len(self._checkpoints)

    def __contains__(self, checkpoint_id: object) -> bool:
        return isinstance(checkpoint_id, str) and checkpoint_id in self._checkpoints

    def ids(self) -> tuple[str, ...]:
        """Return stored checkpoint ids, sorted."""
        return tuple(sorted(self._checkpoints))

    def list(self) -> tuple[Checkpoint, ...]:
        """Return checkpoint records ordered by id."""
        return tuple(self._checkpoints[key].checkpoint for key in sorted(self._checkpoints))

    def latest(self) -> Checkpoint | None:
        """Return the most recent checkpoint, if any."""
        records = self.list()
        return records[-1] if records else None

    def next_id(self) -> str:
        """Return the next monotonic checkpoint identifier."""
        numbers = [
            int(key.removeprefix("ckpt-"))
            for key in self._checkpoints
            if key.startswith("ckpt-") and key.removeprefix("ckpt-").isdigit()
        ]
        return f"ckpt-{(max(numbers) + 1) if numbers else 1:06d}"

    def create(
        self,
        checkpoint: Checkpoint,
        entries: Iterable[ChangeEntry] = (),
        entities: Iterable[EntitySnapshot] = (),
    ) -> Checkpoint:
        """Store a checkpoint after verifying the payload against its digests."""
        if not isinstance(checkpoint, Checkpoint):
            raise BackupIntegrityError("BackupStore.create requires a Checkpoint")
        if checkpoint.checkpoint_id in self._checkpoints:
            raise BackupIntegrityError(f"Checkpoint already exists: {checkpoint.checkpoint_id}")
        stored = StoredCheckpoint(
            checkpoint=checkpoint,
            entries=tuple(entries),
            entities=tuple(entities),
        )
        self._checkpoints[checkpoint.checkpoint_id] = stored
        return checkpoint

    def get(self, checkpoint_id: str) -> Checkpoint | None:
        """Return a checkpoint record by id."""
        stored = self._checkpoints.get(checkpoint_id)
        return None if stored is None else stored.checkpoint

    def require(self, checkpoint_id: str) -> StoredCheckpoint:
        """Return the stored payload or raise ``KeyError``."""
        stored = self._checkpoints.get(checkpoint_id)
        if stored is None:
            raise KeyError(f"Unknown checkpoint: {checkpoint_id}")
        return stored

    def payload(self, checkpoint_id: str) -> StoredCheckpoint:
        """Return the verified payload of a checkpoint."""
        return self.require(checkpoint_id)

    def remove(self, checkpoint_id: str) -> bool:
        """Delete a checkpoint; return whether it existed."""
        return self._checkpoints.pop(checkpoint_id, None) is not None

    def verify(self, checkpoint_id: str) -> bool:
        """Re-verify a stored checkpoint's digests."""
        stored = self._checkpoints.get(checkpoint_id)
        if stored is None:
            return False
        return stored.checkpoint.log_digest == log_digest(
            stored.entries
        ) and stored.checkpoint.state_digest == state_digest(stored.entities)

    def restore(self, checkpoint_id: str) -> StoredCheckpoint:
        """Return a checkpoint payload, refusing a corrupted record."""
        stored = self.require(checkpoint_id)
        if not self.verify(checkpoint_id):
            raise BackupIntegrityError(f"Checkpoint {checkpoint_id} failed integrity verification")
        return stored

    def snapshot(self) -> dict[str, object]:
        """Return a fully serializable backup snapshot."""
        records = [self._checkpoints[key].as_dict() for key in sorted(self._checkpoints)]
        return {"schema": "sync.backups.v1", "checkpoints": records}

    def from_snapshot(self, payload: Mapping[str, Any]) -> tuple[Checkpoint, ...]:
        """Restore checkpoints from a snapshot, verifying each payload."""
        if not isinstance(payload, Mapping):
            raise BackupIntegrityError("Backup snapshot must be a mapping")
        raw = payload.get("checkpoints", ())
        if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
            raise BackupIntegrityError("Backup snapshot checkpoints must be a sequence")
        restored: list[Checkpoint] = []
        for entry in raw:
            if not isinstance(entry, Mapping):
                raise BackupIntegrityError("Checkpoint entries must be mappings")
            record_raw = entry.get("checkpoint", {})
            if not isinstance(record_raw, Mapping):
                raise BackupIntegrityError("Checkpoint record must be a mapping")
            vector_raw = record_raw.get("vector", {})
            vector = (
                VersionVector.of({str(k): int(v) for k, v in vector_raw.items()})
                if isinstance(vector_raw, Mapping)
                else VersionVector.empty()
            )
            checkpoint = Checkpoint(
                checkpoint_id=str(record_raw["checkpoint_id"]),
                sequence=int(record_raw["sequence"]),
                entry_count=int(record_raw["entry_count"]),
                state_digest=str(record_raw["state_digest"]),
                log_digest=str(record_raw["log_digest"]),
                label=str(record_raw.get("label", "")),
                vector=vector,
            )
            entries = tuple(
                ChangeEntry.from_dict(item)
                for item in entry.get("entries", ())
                if isinstance(item, Mapping)
            )
            entities = tuple(
                EntitySnapshot(
                    entity_id=str(item["entity_id"]),
                    payload=dict(item.get("payload", {})),
                    deleted=bool(item.get("deleted", False)),
                    revision=VersionVector.of(dict(item.get("revision", {}))),
                    lamport=int(item.get("lamport", 0)),
                    heads=tuple(str(head) for head in item.get("heads", ())),
                    digest=str(item.get("digest", "")),
                )
                for item in entry.get("entities", ())
                if isinstance(item, Mapping)
            )
            self._checkpoints[checkpoint.checkpoint_id] = StoredCheckpoint(
                checkpoint=checkpoint,
                entries=entries,
                entities=entities,
            )
            restored.append(checkpoint)
        return tuple(restored)

    def integrity_check(self) -> tuple[ValidationIssue, ...]:
        """Verify every checkpoint record and payload."""
        report = ValidationReport()
        for checkpoint_id in sorted(self._checkpoints):
            stored = self._checkpoints[checkpoint_id]
            if stored.checkpoint.log_digest != log_digest(stored.entries):
                report.error(
                    CODE_INVALID_CHECKSUM,
                    "Checkpoint log digest does not match its entries",
                    checkpoint_id,
                )
            if stored.checkpoint.state_digest != state_digest(stored.entities):
                report.error(
                    CODE_INVALID_CHECKSUM,
                    "Checkpoint state digest does not match its entities",
                    checkpoint_id,
                )
            if stored.checkpoint.entry_count != len(stored.entries):
                report.error(
                    CODE_INVALID_CHECKPOINT,
                    "Checkpoint entry count does not match its entries",
                    checkpoint_id,
                )
        return report.issues

    def clear(self) -> None:
        """Drop every checkpoint."""
        self._checkpoints.clear()


def encode_change(entry: ChangeEntry) -> str:
    """Encode one change as canonical JSON."""
    return canonical_json(entry.as_dict())


def decode_change(text: str) -> ChangeEntry:
    """Decode one change from JSON text."""
    try:
        decoded = json.loads(text)
    except json.JSONDecodeError as error:
        raise ChangeLogError(f"Invalid change JSON: {error.msg}") from error
    if not isinstance(decoded, Mapping):
        raise ChangeLogError("Change JSON must be an object")
    try:
        return ChangeEntry.from_dict(decoded)
    except (KeyError, TypeError, ValueError) as error:
        raise ChangeLogError(f"Invalid change: {error}") from error


def encode_entries(entries: Iterable[ChangeEntry]) -> str:
    """Encode a sequence of changes as canonical JSON."""
    return canonical_json([entry.as_dict() for entry in entries])


def decode_entries(text: str) -> tuple[ChangeEntry, ...]:
    """Decode a sequence of changes from JSON text."""
    try:
        decoded = json.loads(text)
    except json.JSONDecodeError as error:
        raise ChangeLogError(f"Invalid entries JSON: {error.msg}") from error
    if not isinstance(decoded, list):
        raise ChangeLogError("Entries JSON must be a list")
    return tuple(ChangeEntry.from_dict(entry) for entry in decoded if isinstance(entry, Mapping))


def checksum_text(text: str) -> str:
    """Return the digest of arbitrary text."""
    return content_digest(text)


def checkpoint_payload(
    checkpoint: Checkpoint,
    entries: Iterable[ChangeEntry],
    entities: Iterable[EntitySnapshot],
) -> StoredCheckpoint:
    """Build a verified checkpoint payload without storing it."""
    return StoredCheckpoint(
        checkpoint=checkpoint,
        entries=tuple(entries),
        entities=tuple(entities),
    )


def is_valid_change_id(value: object) -> bool:
    """Return whether a value is a well formed change id."""
    return is_change_id(value)


@dataclass(slots=True)
class LogCursor:
    """A resumable read position over a change log."""

    position: int = 0
    limit: int = 50
    _seen: set[str] = field(default_factory=set)

    def read(self, log: ChangeLog) -> tuple[ChangeEntry, ...]:
        """Return the next page and advance the cursor."""
        page = log.since(self.position)[: self.limit]
        for entry in page:
            self._seen.add(entry.change_id)
        if page:
            self.position += len(page)
        return page

    def seen(self) -> tuple[str, ...]:
        """Return every change id delivered so far, sorted."""
        return tuple(sorted(self._seen))

    def reset(self) -> None:
        """Rewind the cursor."""
        self.position = 0
        self._seen.clear()
