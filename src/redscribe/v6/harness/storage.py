"""In-memory stores backing the v6 testing harness.

The harness never touches the filesystem from these modules: golden files,
snapshot approvals and recorded runs live in explicit dictionaries that can be
snapshotted and restored deterministically. Revisions are monotonic integers,
so two processes that replay the same operations produce identical state.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from redscribe.v6.foundation.types import canonical_json
from redscribe.v6.harness.types import (
    CaseStatus,
    HarnessRun,
    RunRecord,
    TestReport,
    normalize_relative_path,
    text_checksum,
)

MAX_STORED_CONTENT = 512
DEFAULT_RUN_LIMIT = 50


class StoreError(RuntimeError):
    """Raised when a harness store is used incorrectly or restored badly."""


def encode_value(value: object) -> str:
    """Encode a value as canonical JSON text."""
    return canonical_json(value)


def decode_value(text: str) -> object:
    """Decode canonical JSON text, raising :class:`StoreError` on failure."""
    if not isinstance(text, str):
        raise StoreError("JSON input must be text")
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise StoreError(f"Invalid JSON payload: {error.msg}") from error


def encode_mapping(mapping: Mapping[str, str]) -> dict[str, str]:
    """Return a mapping with sorted keys and copied values."""
    if not isinstance(mapping, Mapping):
        raise StoreError("Expected a mapping")
    return {str(key): str(mapping[key]) for key in sorted(mapping)}


def merge_mappings(*mappings: Mapping[str, str]) -> dict[str, str]:
    """Merge mappings left to right into a sorted dictionary."""
    merged: dict[str, str] = {}
    for mapping in mappings:
        merged.update(encode_mapping(mapping))
    return {key: merged[key] for key in sorted(merged)}


def checksum_mapping(mapping: Mapping[str, str]) -> str:
    """Return a stable checksum over a sorted string mapping."""
    return text_checksum(canonical_json(encode_mapping(mapping)))


def _positive_int(value: object, label: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise StoreError(f"{label} must be a positive integer")
    return value


class ContentStore:
    """Approved and received text content keyed by relative path.

    ``receive`` records a candidate output, ``approve`` promotes the latest
    received content to the approved baseline, and ``reject`` discards it.
    """

    def __init__(self, limit: int = MAX_STORED_CONTENT) -> None:
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise StoreError("Content limit must be a positive integer")
        self._limit = limit
        self._revision = 0
        self._approved: dict[str, StoredContent] = {}
        self._received: dict[str, StoredContent] = {}

    def __len__(self) -> int:
        """Return the number of approved entries."""
        return len(self._approved)

    @property
    def revision(self) -> int:
        """Return the latest revision assigned by this store."""
        return self._revision

    @property
    def limit(self) -> int:
        """Return the maximum number of entries per side."""
        return self._limit

    def _next_revision(self) -> int:
        self._revision += 1
        return self._revision

    def receive(self, path: str, content: str) -> StoredContent:
        """Record received content and return the stored entry."""
        normalized = normalize_relative_path(path)
        if not isinstance(content, str):
            raise StoreError("Content must be text")
        if normalized not in self._received and len(self._received) >= self._limit:
            raise StoreError(f"Received content exceeds {self._limit} entries")
        entry = StoredContent(
            path=normalized,
            content=content,
            revision=self._next_revision(),
        )
        self._received[normalized] = entry
        return entry

    def approve(self, path: str) -> bool:
        """Promote the latest received content for a path to approved."""
        normalized = normalize_relative_path(path)
        received = self._received.get(normalized)
        if received is None:
            return False
        self._approved[normalized] = StoredContent(
            path=normalized,
            content=received.content,
            revision=self._next_revision(),
        )
        return True

    def approve_all(self) -> int:
        """Approve every pending received entry and return the count."""
        pending = [path for path in self.pending() if path in self._received]
        for path in pending:
            self.approve(path)
        return len(pending)

    def reject(self, path: str) -> bool:
        """Discard received content for a path."""
        normalized = normalize_relative_path(path)
        return self._received.pop(normalized, None) is not None

    def clear_received(self) -> int:
        """Discard every received entry and return the count."""
        count = len(self._received)
        self._received.clear()
        return count

    def approved(self, path: str) -> str | None:
        """Return approved content for a path, if any."""
        entry = self._approved.get(normalize_relative_path(path))
        return None if entry is None else entry.content

    def received(self, path: str) -> str | None:
        """Return received content for a path, if any."""
        entry = self._received.get(normalize_relative_path(path))
        return None if entry is None else entry.content

    def approved_entry(self, path: str) -> StoredContent | None:
        """Return the approved entry for a path, if any."""
        return self._approved.get(normalize_relative_path(path))

    def received_entry(self, path: str) -> StoredContent | None:
        """Return the received entry for a path, if any."""
        return self._received.get(normalize_relative_path(path))

    def approved_entries(self) -> tuple[StoredContent, ...]:
        """Return approved entries in path order."""
        return tuple(self._approved[path] for path in sorted(self._approved))

    def received_entries(self) -> tuple[StoredContent, ...]:
        """Return received entries in path order."""
        return tuple(self._received[path] for path in sorted(self._received))

    def pending(self) -> tuple[str, ...]:
        """Return received paths whose content differs from the baseline."""
        pending: list[str] = []
        for path in sorted(self._received):
            approved = self._approved.get(path)
            if approved is None or approved.content != self._received[path].content:
                pending.append(path)
        for path in sorted(self._approved):
            if path not in self._received:
                pending.append(path)
        return tuple(pending)

    def stale(self) -> tuple[str, ...]:
        """Return approved paths with no received counterpart."""
        return tuple(path for path in sorted(self._approved) if path not in self._received)

    def approved_mapping(self) -> dict[str, str]:
        """Return a sorted mapping of approved content."""
        return {path: self._approved[path].content for path in sorted(self._approved)}

    def received_mapping(self) -> dict[str, str]:
        """Return a sorted mapping of received content."""
        return {path: self._received[path].content for path in sorted(self._received)}

    def snapshot(self) -> dict[str, Any]:
        """Return a fully serializable store snapshot."""
        return {
            "revision": self._revision,
            "limit": self._limit,
            "approved": [entry.as_dict() for entry in self.approved_entries()],
            "received": [entry.as_dict() for entry in self.received_entries()],
        }

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Restore entries from a snapshot, replacing current state."""
        if not isinstance(payload, Mapping):
            raise StoreError("Snapshot must be a mapping")
        approved = _entries(payload.get("approved", ()), "approved")
        received = _entries(payload.get("received", ()), "received")
        revision = payload.get("revision", 0)
        if not isinstance(revision, int) or isinstance(revision, bool) or revision < 0:
            raise StoreError("Snapshot revision must be a non-negative integer")
        self._approved = {entry.path: entry for entry in approved}
        self._received = {entry.path: entry for entry in received}
        self._revision = max(
            [
                revision,
                *(entry.revision for entry in approved),
                *(entry.revision for entry in received),
            ]
        )

    def clear(self) -> None:
        """Drop approved and received content."""
        self._approved.clear()
        self._received.clear()


def _entries(raw: object, label: str) -> tuple[StoredContent, ...]:
    """Decode a sequence of stored content entries."""
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        raise StoreError(f"Snapshot {label} must be a sequence")
    entries: list[StoredContent] = []
    for entry in raw:
        if not isinstance(entry, Mapping):
            raise StoreError(f"Snapshot {label} entries must be mappings")
        entries.append(StoredContent.from_dict(entry))
    return tuple(entries)


@dataclass(frozen=True, slots=True)
class StoredContent:
    """One immutable content entry with a checksum and revision."""

    path: str
    content: str
    revision: int
    checksum: str = ""

    def __post_init__(self) -> None:
        try:
            normalized = normalize_relative_path(self.path)
        except ValueError as error:
            raise StoreError(str(error)) from error
        object.__setattr__(self, "path", normalized)
        if not isinstance(self.content, str):
            raise StoreError("Stored content must be text")
        if not isinstance(self.revision, int) or isinstance(self.revision, bool):
            raise StoreError("Revision must be a positive integer")
        if self.revision < 1:
            raise StoreError("Revision must be a positive integer")
        expected = text_checksum(self.content)
        if self.checksum and self.checksum != expected:
            raise StoreError(f"Checksum mismatch for {self.path}")
        object.__setattr__(self, "checksum", expected)

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "path": self.path,
            "content": self.content,
            "revision": self.revision,
            "checksum": self.checksum,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> StoredContent:
        """Build an entry from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise StoreError("Stored content must be a mapping")
        return cls(
            path=str(raw.get("path", "")),
            content=str(raw.get("content", "")),
            revision=raw.get("revision", 0),
            checksum=str(raw.get("checksum", "")),
        )


class RunStore:
    """A bounded, monotonic history of harness runs."""

    def __init__(self, limit: int = DEFAULT_RUN_LIMIT) -> None:
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise StoreError("Run limit must be a positive integer")
        self._limit = limit
        self._sequence = 0
        self._runs: list[HarnessRun] = []

    def __len__(self) -> int:
        """Return the number of retained runs."""
        return len(self._runs)

    @property
    def limit(self) -> int:
        """Return the maximum number of retained runs."""
        return self._limit

    @property
    def sequence(self) -> int:
        """Return the latest assigned run sequence."""
        return self._sequence

    def record(
        self,
        *,
        seed: int,
        suite: str,
        records: Sequence[RunRecord],
        report: TestReport | None = None,
    ) -> HarnessRun:
        """Assign the next sequence and store a run."""
        self._sequence += 1
        run = HarnessRun(
            sequence=self._sequence,
            seed=seed,
            suite=suite,
            records=tuple(records),
            report=report,
        )
        self._runs.append(run)
        if len(self._runs) > self._limit:
            self._runs.pop(0)
        return run

    def latest(self) -> HarnessRun | None:
        """Return the most recent run, if any."""
        return self._runs[-1] if self._runs else None

    def all(self) -> tuple[HarnessRun, ...]:
        """Return every retained run in sequence order."""
        return tuple(self._runs)

    def get(self, sequence: int) -> HarnessRun | None:
        """Return one run by sequence."""
        for run in self._runs:
            if run.sequence == sequence:
                return run
        return None

    def by_status(self, status: CaseStatus | str) -> tuple[HarnessRun, ...]:
        """Return runs whose worst status matches."""
        resolved = CaseStatus.parse(status)
        return tuple(run for run in self._runs if run.status is resolved)

    def failing(self) -> tuple[HarnessRun, ...]:
        """Return runs that did not pass."""
        return tuple(run for run in self._runs if not run.ok)

    def clear(self) -> None:
        """Drop every run and reset the sequence."""
        self._runs.clear()
        self._sequence = 0

    def snapshot(self) -> dict[str, Any]:
        """Return a fully serializable store snapshot."""
        return {
            "sequence": self._sequence,
            "limit": self._limit,
            "runs": [run.as_dict() for run in self._runs],
        }

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Restore runs from a snapshot, replacing current state."""
        if not isinstance(payload, Mapping):
            raise StoreError("Snapshot must be a mapping")
        runs = payload.get("runs", ())
        if isinstance(runs, (str, bytes)) or not isinstance(runs, Sequence):
            raise StoreError("Snapshot runs must be a sequence")
        restored = [HarnessRun.from_dict(run) for run in runs]
        sequence = payload.get("sequence", 0)
        if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 0:
            raise StoreError("Snapshot sequence must be a non-negative integer")
        self._runs = restored
        self._sequence = max([sequence, *(run.sequence for run in restored)])
