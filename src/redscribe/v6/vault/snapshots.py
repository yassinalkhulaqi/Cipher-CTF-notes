"""Snapshot creation, comparison, and lifecycle management.

A snapshot records the logical document set at one point in time.  Each entry
stores the document path, content checksum, byte size, and the revision number
that was current when the snapshot was taken.  The snapshot itself carries a
checksum over its metadata and entries so that a damaged manifest can be
detected without reading the underlying objects.
"""

from __future__ import annotations

import builtins
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from .checksum import digest_text
from .codec import canonical_json
from .types import (
    DiffEntry,
    Snapshot,
    SnapshotDiff,
    SnapshotEntry,
    SnapshotKind,
    ensure_tick,
    validate_snapshot_kind,
)


class SnapshotError(ValueError):
    """Raised when a snapshot operation is invalid."""


class SnapshotNotFoundError(SnapshotError):
    """Raised when a requested snapshot does not exist."""


class SnapshotConflictError(SnapshotError):
    """Raised when a snapshot identifier is already in use."""


@dataclass(frozen=True, slots=True)
class SnapshotRecord:
    """A snapshot paired with the payloads captured at creation time."""

    snapshot: Snapshot
    payload: dict[str, object]

    @property
    def id(self) -> str:
        """Return the wrapped snapshot identifier."""

        return self.snapshot.id

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {"snapshot": self.snapshot.as_dict(), "payload": dict(self.payload)}


def compute_snapshot_checksum(
    entries: Iterable[SnapshotEntry],
    snapshot_id: str,
    label: str,
    created_tick: int,
    kind: SnapshotKind | str = SnapshotKind.MANUAL,
) -> str:
    """Return the canonical checksum for snapshot metadata and entries."""

    ordered = sorted(entries, key=lambda item: item.path)
    payload = {
        "id": snapshot_id,
        "kind": validate_snapshot_kind(kind).value,
        "label": label,
        "created_tick": ensure_tick(created_tick, "created_tick"),
        "entries": [entry.as_dict() for entry in ordered],
    }
    return digest_text(canonical_json(payload))


def diff_entries(
    snapshot_id: str,
    previous: Iterable[SnapshotEntry],
    current: Iterable[SnapshotEntry],
) -> SnapshotDiff:
    """Compare two entry collections and group the resulting differences."""

    before_by_path = {entry.path: entry for entry in previous}
    after_by_path = {entry.path: entry for entry in current}
    all_paths = sorted(set(before_by_path) | set(after_by_path))
    added: list[DiffEntry] = []
    removed: list[DiffEntry] = []
    changed: list[DiffEntry] = []
    unchanged: list[DiffEntry] = []
    for path in all_paths:
        entry = DiffEntry(
            path=path,
            before=before_by_path.get(path),
            after=after_by_path.get(path),
        )
        status = entry.status
        if status == "added":
            added.append(entry)
        elif status == "removed":
            removed.append(entry)
        elif status == "changed":
            changed.append(entry)
        else:
            unchanged.append(entry)
    return SnapshotDiff(
        snapshot_id=snapshot_id,
        added=tuple(added),
        removed=tuple(removed),
        changed=tuple(changed),
        unchanged=tuple(unchanged),
    )


class SnapshotManager:
    """An in-memory registry of validated snapshots."""

    def __init__(self) -> None:
        self._snapshots: dict[str, Snapshot] = {}

    def create(
        self,
        snapshot_id: str,
        entries: list[SnapshotEntry] | tuple[SnapshotEntry, ...],
        *,
        kind: SnapshotKind | str = SnapshotKind.MANUAL,
        label: str = "",
        created_tick: int,
        checksum_for: Callable[[tuple[SnapshotEntry, ...]], str] | None = None,
    ) -> Snapshot:
        """Create and register a new snapshot."""

        if snapshot_id in self._snapshots:
            raise SnapshotConflictError(f"snapshot already exists: {snapshot_id}")
        kind_value = validate_snapshot_kind(kind)
        ordered = tuple(sorted(entries, key=lambda item: item.path))
        checksum = (
            checksum_for(ordered)
            if checksum_for is not None
            else compute_snapshot_checksum(
                ordered,
                snapshot_id,
                label,
                created_tick,
                kind_value,
            )
        )
        size = sum(entry.size for entry in ordered)
        snapshot = Snapshot(
            id=snapshot_id,
            kind=kind_value,
            label=label,
            created_tick=ensure_tick(created_tick, "created_tick"),
            entries=ordered,
            checksum=checksum,
            size=size,
        )
        self._snapshots[snapshot.id] = snapshot
        return snapshot

    def add(self, snapshot: Snapshot) -> Snapshot:
        """Register a pre-built snapshot or return the existing equivalent."""

        if not isinstance(snapshot, Snapshot):
            raise TypeError("snapshot must be a Snapshot")
        existing = self._snapshots.get(snapshot.id)
        if existing is not None:
            if existing == snapshot:
                return existing
            raise SnapshotConflictError(f"snapshot already exists: {snapshot.id}")
        self._snapshots[snapshot.id] = snapshot
        return snapshot

    def replace(self, snapshot: Snapshot) -> Snapshot:
        """Register or overwrite a snapshot with the same identifier."""

        if not isinstance(snapshot, Snapshot):
            raise TypeError("snapshot must be a Snapshot")
        self._snapshots[snapshot.id] = snapshot
        return snapshot

    def list(self, kind: SnapshotKind | str | None = None) -> list[Snapshot]:
        """Return snapshots ordered by creation tick and identifier."""

        items = list(self._snapshots.values())
        if kind is not None:
            kind_value = validate_snapshot_kind(kind)
            items = [item for item in items if item.kind == kind_value]
        items.sort(key=lambda item: (item.created_tick, item.id))
        return items

    def get(self, snapshot_id: str) -> Snapshot | None:
        """Return a snapshot by identifier or ``None``."""

        return self._snapshots.get(snapshot_id)

    def require(self, snapshot_id: str) -> Snapshot:
        """Return a snapshot by identifier or raise :class:`SnapshotNotFoundError`."""

        snapshot = self.get(snapshot_id)
        if snapshot is None:
            raise SnapshotNotFoundError(f"snapshot not found: {snapshot_id}")
        return snapshot

    def delete(self, snapshot_id: str) -> Snapshot:
        """Remove and return a snapshot."""

        snapshot = self._snapshots.pop(snapshot_id, None)
        if snapshot is None:
            raise SnapshotNotFoundError(f"snapshot not found: {snapshot_id}")
        return snapshot

    def restore(self, snapshot_id: str) -> Snapshot:
        """Return the snapshot whose state should be restored."""

        return self.require(snapshot_id)

    def diff(
        self,
        snapshot_id: str,
        entries: builtins.list[SnapshotEntry] | tuple[SnapshotEntry, ...],
    ) -> SnapshotDiff:
        """Compare a stored snapshot with a current entry collection."""

        snapshot = self.require(snapshot_id)
        return diff_entries(snapshot_id, snapshot.entries, entries)

    def diff_snapshots(self, left_id: str, right_id: str) -> SnapshotDiff:
        """Compare two stored snapshots directly."""

        left = self.require(left_id)
        right = self.require(right_id)
        return diff_entries(right_id, left.entries, right.entries)

    def verify(self, snapshot_id: str) -> bool:
        """Return whether a snapshot's checksum matches its metadata."""

        snapshot = self.require(snapshot_id)
        expected = compute_snapshot_checksum(
            snapshot.entries,
            snapshot.id,
            snapshot.label,
            snapshot.created_tick,
            snapshot.kind,
        )
        return expected == snapshot.checksum

    def verify_all(self) -> dict[str, bool]:
        """Return checksum verification results for every stored snapshot."""

        return {snapshot.id: self.verify(snapshot.id) for snapshot in self.list()}

    def prune(self, keep: int) -> builtins.list[Snapshot]:
        """Remove the oldest snapshots, keeping the newest ``keep`` entries."""

        if keep < 1:
            raise SnapshotError("keep must be >= 1")
        snapshots = self.list()
        if len(snapshots) <= keep:
            return []
        to_remove = snapshots[:-keep]
        for snapshot in to_remove:
            self._snapshots.pop(snapshot.id, None)
        return to_remove

    def prune_ids(self, identifiers: Iterable[str]) -> builtins.list[Snapshot]:
        """Remove snapshots identified by ``identifiers``."""

        removed: list[Snapshot] = []
        for identifier in sorted(set(identifiers)):
            snapshot = self._snapshots.pop(identifier, None)
            if snapshot is not None:
                removed.append(snapshot)
        return removed

    def prune_by_kind(self, kind: SnapshotKind | str, keep: int) -> builtins.list[Snapshot]:
        """Prune only snapshots of a given kind."""

        if keep < 1:
            raise SnapshotError("keep must be >= 1")
        kind_value = validate_snapshot_kind(kind)
        snapshots = self.list(kind_value)
        if len(snapshots) <= keep:
            return []
        to_remove = snapshots[:-keep]
        for snapshot in to_remove:
            self._snapshots.pop(snapshot.id, None)
        return to_remove

    def count(self) -> int:
        """Return the number of stored snapshots."""

        return len(self._snapshots)

    def latest(self, kind: SnapshotKind | str | None = None) -> Snapshot | None:
        """Return the newest snapshot, optionally of a given kind."""

        snapshots = self.list(kind)
        if not snapshots:
            return None
        return snapshots[-1]

    def oldest(self, kind: SnapshotKind | str | None = None) -> Snapshot | None:
        """Return the oldest snapshot, optionally of a given kind."""

        snapshots = self.list(kind)
        if not snapshots:
            return None
        return snapshots[0]

    def find_by_label(self, label: str) -> builtins.list[Snapshot]:
        """Return snapshots whose label matches exactly."""

        wanted = label.strip()
        return [snapshot for snapshot in self.list() if snapshot.label == wanted]

    def identifiers(self) -> tuple[str, ...]:
        """Return stored snapshot identifiers in creation order."""

        return tuple(snapshot.id for snapshot in self.list())

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation of the registry."""

        return {
            "snapshots": [snapshot.as_dict() for snapshot in self.list()],
            "count": self.count(),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> SnapshotManager:
        """Build a registry from a serialized mapping."""

        manager = cls()
        raw_snapshots = payload.get("snapshots", [])
        if not isinstance(raw_snapshots, list):
            raise SnapshotError("snapshots must be a list")
        for item in raw_snapshots:
            if not isinstance(item, dict):
                raise SnapshotError("snapshot entries must be mappings")
            manager.add(Snapshot.from_dict(item))
        return manager

    def clear(self) -> None:
        """Remove all snapshots from the registry."""

        self._snapshots.clear()

    @staticmethod
    def checksum_entries(
        entries: tuple[SnapshotEntry, ...],
        snapshot_id: str,
        label: str,
        created_tick: int,
        kind: SnapshotKind | str = SnapshotKind.MANUAL,
    ) -> str:
        """Public wrapper around :func:`compute_snapshot_checksum`."""

        return compute_snapshot_checksum(entries, snapshot_id, label, created_tick, kind)

    @staticmethod
    def _checksum_entries(
        entries: tuple[SnapshotEntry, ...],
        snapshot_id: str,
        label: str,
        created_tick: int,
    ) -> str:
        """Backward-compatible checksum helper for manual snapshots."""

        return compute_snapshot_checksum(
            entries,
            snapshot_id,
            label,
            created_tick,
            SnapshotKind.MANUAL,
        )
