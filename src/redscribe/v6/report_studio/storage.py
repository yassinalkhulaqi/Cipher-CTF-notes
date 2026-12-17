"""Checksummed, revisioned storage for report templates and documents.

The store is intentionally in-memory: RedScribe's SQLite vault owns durable
persistence, while a report studio session keeps a deterministic working set
that can be exported to canonical JSON and restored in another process.

Every write produces an immutable :class:`RecordEntry` with a monotonic
sequence number, a per-record revision and a SHA-256 checksum of the canonical
payload. The history list is append-only, so restoring a snapshot and checking
integrity is enough to detect tampering.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from redscribe.v6.report_studio.types import canonical_json
from redscribe.v6.report_studio.validation import ValidationReport, validate_snapshot

SNAPSHOT_VERSION = 1
RECORD_KINDS: tuple[str, ...] = ("template", "document")


class StoreIntegrityError(RuntimeError):
    """Raised when a snapshot is malformed or a checksum does not match."""


def payload_checksum(payload: object) -> str:
    """Return the SHA-256 of a payload's canonical JSON."""
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def _check_kind(kind: str) -> str:
    if kind not in RECORD_KINDS:
        raise ValueError(f"Unknown record kind: {kind}")
    return kind


@dataclass(frozen=True, slots=True)
class RecordEntry:
    """One immutable revision of a stored template or document."""

    kind: str
    id: str
    revision: int
    sequence: int
    checksum: str
    payload: Mapping[str, Any]

    def __post_init__(self) -> None:
        _check_kind(self.kind)
        if not isinstance(self.id, str) or not self.id:
            raise ValueError("Record id cannot be blank")
        if not isinstance(self.revision, int) or self.revision < 1:
            raise ValueError("Record revision must be a positive integer")
        if not isinstance(self.sequence, int) or self.sequence < 1:
            raise ValueError("Record sequence must be a positive integer")
        if not isinstance(self.checksum, str) or len(self.checksum) != 64:
            raise ValueError("Record checksum must be 64 hex characters")
        if not isinstance(self.payload, Mapping):
            raise ValueError("Record payload must be a mapping")
        object.__setattr__(self, "payload", dict(self.payload))

    @property
    def key(self) -> tuple[str, str]:
        """Return the ``(kind, id)`` identity."""
        return (self.kind, self.id)

    def verified(self) -> bool:
        """Return whether the stored checksum matches the payload."""
        return payload_checksum(self.payload) == self.checksum

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> RecordEntry:
        """Build an entry from a snapshot mapping."""
        return cls(
            kind=str(raw.get("kind", "")),
            id=str(raw.get("id", "")),
            revision=int(raw.get("revision", 0)),
            sequence=int(raw.get("sequence", 0)),
            checksum=str(raw.get("checksum", "")),
            payload=dict(raw.get("payload", {})) if isinstance(raw.get("payload"), Mapping) else {},
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind,
            "id": self.id,
            "revision": self.revision,
            "sequence": self.sequence,
            "checksum": self.checksum,
            "payload": dict(self.payload),
        }


class ReportStore:
    """A revisioned record store with deterministic snapshots."""

    def __init__(self) -> None:
        self._entries: dict[tuple[str, str], RecordEntry] = {}
        self._history: list[RecordEntry] = []
        self._sequence = 0

    def __len__(self) -> int:
        """Return the number of live records."""
        return len(self._entries)

    @property
    def sequence(self) -> int:
        """Return the last assigned sequence number."""
        return self._sequence

    @property
    def history_size(self) -> int:
        """Return the number of recorded revisions."""
        return len(self._history)

    def put(self, kind: str, record_id: str, payload: Mapping[str, Any]) -> RecordEntry:
        """Store a new revision of a record and return it."""
        _check_kind(kind)
        if not isinstance(record_id, str) or not record_id:
            raise ValueError("Record id cannot be blank")
        previous = self._entries.get((kind, record_id))
        revision = 1 if previous is None else previous.revision + 1
        self._sequence += 1
        entry = RecordEntry(
            kind=kind,
            id=record_id,
            revision=revision,
            sequence=self._sequence,
            checksum=payload_checksum(dict(payload)),
            payload=dict(payload),
        )
        self._entries[(kind, record_id)] = entry
        self._history.append(entry)
        return entry

    def get(self, kind: str, record_id: str) -> RecordEntry | None:
        """Return the latest revision of a record, if present."""
        _check_kind(kind)
        return self._entries.get((kind, record_id))

    def require(self, kind: str, record_id: str) -> RecordEntry:
        """Return a record or raise ``KeyError``."""
        entry = self.get(kind, record_id)
        if entry is None:
            raise KeyError(record_id)
        return entry

    def remove(self, kind: str, record_id: str) -> bool:
        """Remove a record from the live set, keeping its history."""
        _check_kind(kind)
        return self._entries.pop((kind, record_id), None) is not None

    def ids(self, kind: str) -> tuple[str, ...]:
        """Return live record identifiers of one kind in sorted order."""
        _check_kind(kind)
        return tuple(
            sorted(record_id for entry_kind, record_id in self._entries if entry_kind == kind)
        )

    def entries(self, kind: str) -> tuple[RecordEntry, ...]:
        """Return live records of one kind ordered by identifier."""
        _check_kind(kind)
        return tuple(self._entries[(kind, record_id)] for record_id in self.ids(kind))

    def revisions(self, kind: str, record_id: str) -> tuple[RecordEntry, ...]:
        """Return every recorded revision of one record in sequence order."""
        _check_kind(kind)
        return tuple(
            entry for entry in self._history if entry.kind == kind and entry.id == record_id
        )

    def history(
        self,
        *,
        kind: str | None = None,
        record_id: str | None = None,
    ) -> tuple[RecordEntry, ...]:
        """Return recorded revisions filtered by kind and identifier."""
        entries: Iterable[RecordEntry] = self._history
        if kind is not None:
            _check_kind(kind)
            entries = (entry for entry in entries if entry.kind == kind)
        if record_id is not None:
            entries = (entry for entry in entries if entry.id == record_id)
        return tuple(entries)

    def snapshot(self) -> dict[str, object]:
        """Return a canonical, restorable snapshot."""
        entries = sorted(self._entries.values(), key=lambda entry: entry.sequence)
        return {
            "version": SNAPSHOT_VERSION,
            "sequence": self._sequence,
            "entries": [entry.as_dict() for entry in entries],
            "history": [entry.as_dict() for entry in self._history],
        }

    def restore(self, snapshot: Mapping[str, Any]) -> None:
        """Replace the store contents from a snapshot after validation."""
        report: ValidationReport = validate_snapshot(snapshot)
        if not report.ok:
            first = report.first()
            raise StoreIntegrityError(first.message if first is not None else "Invalid snapshot")
        entries_raw = snapshot.get("entries", ())
        history_raw = snapshot.get("history", ())
        entries: dict[tuple[str, str], RecordEntry] = {}
        history: list[RecordEntry] = []
        for raw in history_raw if isinstance(history_raw, list) else ():
            if not isinstance(raw, Mapping):
                raise StoreIntegrityError("History entries must be mappings")
            entry = RecordEntry.from_dict(raw)
            if not entry.verified():
                raise StoreIntegrityError(f"Checksum mismatch for {entry.kind}:{entry.id}")
            history.append(entry)
        for raw in entries_raw if isinstance(entries_raw, list) else ():
            if not isinstance(raw, Mapping):
                raise StoreIntegrityError("Entries must be mappings")
            entry = RecordEntry.from_dict(raw)
            if not entry.verified():
                raise StoreIntegrityError(f"Checksum mismatch for {entry.kind}:{entry.id}")
            entries[entry.key] = entry
        sequence_raw = snapshot.get("sequence", 0)
        sequence = int(sequence_raw) if isinstance(sequence_raw, int) else 0
        self._entries = entries
        self._history = history
        self._sequence = max([sequence, *(entry.sequence for entry in history)])

    def integrity_check(self) -> tuple[str, ...]:
        """Return a list of integrity problems; empty means healthy."""
        problems: list[str] = []
        seen: set[int] = set()
        previous = 0
        for entry in self._history:
            if entry.sequence in seen:
                problems.append(f"Duplicate sequence: {entry.sequence}")
            seen.add(entry.sequence)
            if entry.sequence <= previous:
                problems.append(f"Out-of-order sequence: {entry.sequence}")
            previous = entry.sequence
            if not entry.verified():
                problems.append(f"Checksum mismatch: {entry.kind}:{entry.id}@{entry.revision}")
        for key, entry in self._entries.items():
            revisions = self.revisions(entry.kind, entry.id)
            if not revisions or revisions[-1].sequence != entry.sequence:
                problems.append(f"Live record missing history: {key[0]}:{key[1]}")
        return tuple(problems)

    def stats(self) -> dict[str, object]:
        """Return counts for health endpoints."""
        return {
            "records": len(self._entries),
            "templates": len(self.ids("template")),
            "documents": len(self.ids("document")),
            "revisions": len(self._history),
            "sequence": self._sequence,
            "integrity": list(self.integrity_check()),
        }

    def clear(self) -> None:
        """Drop every record and revision."""
        self._entries.clear()
        self._history.clear()
        self._sequence = 0
