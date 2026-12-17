"""Autosave snapshot storage with monotonic revisions.

The store keeps a bounded, ordered set of checksummed snapshots. Revisions are
allocated from a single monotonic counter and are never reused, even after a
prune or a restore, so a revision always identifies one immutable snapshot.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from redscribe.v6.editor.diff import diff_documents
from redscribe.v6.editor.types import (
    MAX_SNAPSHOTS,
    BlockDocument,
    DocumentDiff,
    EditorReport,
    EditorSnapshot,
    ValidationIssue,
)
from redscribe.v6.editor.validation import validate_snapshot

MIN_KEEP = 1


class SnapshotError(RuntimeError):
    """Raised for unknown revisions or corrupt snapshot data."""


class SnapshotStore:
    """An in-memory, bounded, append-only snapshot history."""

    def __init__(
        self,
        snapshots: Iterable[EditorSnapshot] = (),
        *,
        keep: int = MAX_SNAPSHOTS,
    ) -> None:
        if not isinstance(keep, int) or isinstance(keep, bool) or keep < MIN_KEEP:
            raise ValueError("keep must be a positive integer")
        self._keep = keep
        self._by_revision: dict[int, EditorSnapshot] = {}
        for snapshot in snapshots:
            if snapshot.revision in self._by_revision:
                raise SnapshotError(f"Duplicate revision: {snapshot.revision}")
            if not snapshot.verify():
                raise SnapshotError(f"Checksum mismatch at revision {snapshot.revision}")
            self._by_revision[snapshot.revision] = snapshot
        self._next = max(self._by_revision, default=0) + 1
        self._prune_to_keep()

    @property
    def keep(self) -> int:
        """Return the retention limit."""
        return self._keep

    def __len__(self) -> int:
        """Return the number of stored snapshots."""
        return len(self._by_revision)

    def __contains__(self, revision: object) -> bool:
        """Return whether a revision is stored."""
        return revision in self._by_revision

    def revisions(self) -> tuple[int, ...]:
        """Return stored revisions in ascending order."""
        return tuple(sorted(self._by_revision))

    def snapshots(self) -> tuple[EditorSnapshot, ...]:
        """Return stored snapshots in ascending revision order."""
        return tuple(self._by_revision[revision] for revision in self.revisions())

    def get(self, revision: int) -> EditorSnapshot | None:
        """Return a snapshot by revision, if present."""
        return self._by_revision.get(revision)

    def require(self, revision: int) -> EditorSnapshot:
        """Return a snapshot by revision or raise :class:`SnapshotError`."""
        snapshot = self._by_revision.get(revision)
        if snapshot is None:
            raise SnapshotError(f"Unknown revision: {revision}")
        return snapshot

    def latest(self) -> EditorSnapshot | None:
        """Return the most recent snapshot, if any."""
        revisions = self.revisions()
        return self._by_revision[revisions[-1]] if revisions else None

    def first(self) -> EditorSnapshot | None:
        """Return the oldest snapshot, if any."""
        revisions = self.revisions()
        return self._by_revision[revisions[0]] if revisions else None

    def record(self, document: BlockDocument, label: str = "") -> EditorSnapshot:
        """Store a new snapshot for a document and return it."""
        if not isinstance(document, BlockDocument):
            raise TypeError("document must be a BlockDocument")
        snapshot = EditorSnapshot.of(self._next, document, label)
        self._by_revision[snapshot.revision] = snapshot
        self._next += 1
        self._prune_to_keep()
        return snapshot

    def restore(self, revision: int) -> BlockDocument:
        """Return the document stored at a revision."""
        return self.require(revision).document

    def diff(self, older: int, newer: int) -> DocumentDiff:
        """Diff two stored revisions by number (either order accepted)."""
        first, second = sorted((older, newer))
        return diff_documents(self.require(first).document, self.require(second).document)

    def prune(self, keep: int | None = None) -> tuple[int, ...]:
        """Drop the oldest snapshots beyond the retention limit.

        Returns the removed revisions in ascending order.
        """
        if keep is not None:
            if not isinstance(keep, int) or isinstance(keep, bool) or keep < MIN_KEEP:
                raise ValueError("keep must be a positive integer")
            self._keep = keep
        return self._prune_to_keep()

    def _prune_to_keep(self) -> tuple[int, ...]:
        """Apply the retention limit and return removed revisions."""
        revisions = self.revisions()
        excess = len(revisions) - self._keep
        if excess <= 0:
            return ()
        removed = revisions[:excess]
        for revision in removed:
            del self._by_revision[revision]
        return removed

    def verify(self) -> EditorReport:
        """Validate every stored snapshot and the revision sequence."""
        issues: list[ValidationIssue] = []
        previous = 0
        for revision in self.revisions():
            snapshot = self._by_revision[revision]
            if revision <= previous:
                raise SnapshotError("Snapshot revisions are not strictly increasing")
            previous = revision
            issues.extend(validate_snapshot(snapshot, f"snapshot[{revision}]").issues)
        return EditorReport.of(issues)

    def export(self) -> tuple[dict[str, object], ...]:
        """Return every snapshot as a JSON-safe mapping."""
        return tuple(snapshot.as_dict() for snapshot in self.snapshots())

    @classmethod
    def from_export(
        cls,
        entries: Iterable[Mapping[str, object]],
        *,
        keep: int = MAX_SNAPSHOTS,
    ) -> SnapshotStore:
        """Rebuild a store from exported snapshot mappings."""
        return cls((EditorSnapshot.from_dict(entry) for entry in entries), keep=keep)

    def clear(self) -> None:
        """Drop every snapshot without resetting the revision counter."""
        self._by_revision.clear()
