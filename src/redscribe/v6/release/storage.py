"""Checksummed storage for release polish records with revision history.

The store keeps one document per ``(collection, key)`` pair. Every write
increments that key's revision, records a checksum of the canonical payload and
appends an immutable revision entry. Snapshots are plain JSON so the whole
store round-trips through the API and can be verified entry by entry.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.release.types import (
    as_int,
    canonical_json,
    checksum,
    require_int,
    require_key,
)

MAX_PAYLOAD_BYTES = 262_144


class StorageError(RuntimeError):
    """Raised when stored data fails validation or an integrity check."""


def _collection(value: object) -> str:
    """Return a normalized collection name."""
    return require_key(value, "collection")


@dataclass(frozen=True, slots=True)
class StoreEntry:
    """One stored document with its revision and checksum."""

    collection: str
    key: str
    revision: int
    payload: Mapping[str, Any]
    checksum: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "collection", _collection(self.collection))
        object.__setattr__(self, "key", require_key(self.key, "entry key"))
        object.__setattr__(self, "revision", require_int(self.revision, "revision", minimum=1))
        if not isinstance(self.payload, Mapping):
            raise ValueError("Entry payload must be a mapping")
        for name in self.payload:
            if not isinstance(name, str) or not name:
                raise ValueError("Entry payload keys must be non-empty strings")
        object.__setattr__(self, "payload", dict(self.payload))
        expected = checksum(self.payload)
        if self.checksum and self.checksum != expected:
            raise StorageError(f"Checksum mismatch for {self.collection}/{self.key}")
        object.__setattr__(self, "checksum", self.checksum or expected)

    @property
    def ref(self) -> str:
        """Return the canonical ``collection/key`` reference."""
        return f"{self.collection}/{self.key}"

    def verify(self) -> bool:
        """Return whether the payload still matches its checksum."""
        return checksum(self.payload) == self.checksum

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "collection": self.collection,
            "key": self.key,
            "revision": self.revision,
            "checksum": self.checksum,
            "payload": dict(self.payload),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> StoreEntry:
        """Build an entry from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Entry payload must be a mapping")
        payload = raw.get("payload", {})
        if not isinstance(payload, Mapping):
            raise ValueError("Entry payload must be a mapping")
        return cls(
            collection=str(raw.get("collection", "")),
            key=str(raw.get("key", "")),
            revision=as_int(raw.get("revision"), 1),
            payload=payload,
            checksum=str(raw.get("checksum", "")),
        )


@dataclass(frozen=True, slots=True)
class StoreRevision:
    """One immutable entry in a key's history."""

    collection: str
    key: str
    revision: int
    checksum: str
    label: str = ""
    deleted: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "collection", _collection(self.collection))
        object.__setattr__(self, "key", require_key(self.key, "revision key"))
        object.__setattr__(self, "revision", require_int(self.revision, "revision", minimum=1))
        if not self.checksum:
            raise ValueError("Revision checksum cannot be blank")
        if self.label:
            object.__setattr__(self, "label", require_key(self.label.replace(" ", "_"), "label"))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "collection": self.collection,
            "key": self.key,
            "revision": self.revision,
            "checksum": self.checksum,
            "label": self.label,
            "deleted": self.deleted,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> StoreRevision:
        """Build a revision from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Revision payload must be a mapping")
        return cls(
            collection=str(raw.get("collection", "")),
            key=str(raw.get("key", "")),
            revision=as_int(raw.get("revision"), 1),
            checksum=str(raw.get("checksum", "")),
            label=str(raw.get("label", "")),
            deleted=bool(raw.get("deleted", False)),
        )


class ReleaseStore:
    """An in-memory document store with per-key revision history."""

    def __init__(self) -> None:
        self._entries: dict[tuple[str, str], StoreEntry] = {}
        self._history: dict[tuple[str, str], list[StoreRevision]] = {}

    def __len__(self) -> int:
        """Return the number of stored documents."""
        return len(self._entries)

    def __contains__(self, ref: object) -> bool:
        """Return whether a ``(collection, key)`` pair or ref string exists."""
        if isinstance(ref, tuple) and len(ref) == 2:
            return (str(ref[0]), str(ref[1])) in self._entries
        if isinstance(ref, str) and "/" in ref:
            collection, key = ref.split("/", 1)
            return (collection, key) in self._entries
        return False

    def put(
        self,
        collection: str,
        key: str,
        payload: Mapping[str, Any],
        *,
        label: str = "",
    ) -> StoreEntry:
        """Store a document, bumping its revision and appending history."""
        if not isinstance(payload, Mapping):
            raise ValueError("Document payload must be a mapping")
        ref = (_collection(collection), require_key(key, "entry key"))
        if len(canonical_json(payload).encode("utf-8")) > MAX_PAYLOAD_BYTES:
            raise StorageError("Document payload is too large")
        previous = self._entries.get(ref)
        revision = 1 if previous is None else previous.revision + 1
        entry = StoreEntry(
            collection=ref[0],
            key=ref[1],
            revision=revision,
            payload=payload,
        )
        self._entries[ref] = entry
        self._history.setdefault(ref, []).append(
            StoreRevision(
                collection=ref[0],
                key=ref[1],
                revision=revision,
                checksum=entry.checksum,
                label=label,
            )
        )
        return entry

    def get(self, collection: str, key: str) -> StoreEntry | None:
        """Return a stored document, if present."""
        return self._entries.get((_collection(collection), require_key(key, "entry key")))

    def require(self, collection: str, key: str) -> StoreEntry:
        """Return a stored document or raise ``KeyError``."""
        entry = self.get(collection, key)
        if entry is None:
            raise KeyError(f"Unknown document: {collection}/{key}")
        return entry

    def payload(self, collection: str, key: str) -> Mapping[str, Any]:
        """Return a stored payload or an empty mapping."""
        entry = self.get(collection, key)
        return {} if entry is None else dict(entry.payload)

    def delete(self, collection: str, key: str, *, label: str = "") -> bool:
        """Delete a document, recording a deletion revision."""
        ref = (_collection(collection), require_key(key, "entry key"))
        entry = self._entries.pop(ref, None)
        if entry is None:
            return False
        self._history.setdefault(ref, []).append(
            StoreRevision(
                collection=ref[0],
                key=ref[1],
                revision=entry.revision + 1,
                checksum="deleted",
                label=label or "delete",
                deleted=True,
            )
        )
        return True

    def collections(self) -> tuple[str, ...]:
        """Return stored collection names in stable order."""
        return tuple(sorted({collection for collection, _ in self._entries}))

    def keys(self, collection: str) -> tuple[str, ...]:
        """Return keys of one collection in stable order."""
        name = _collection(collection)
        return tuple(
            sorted(key for entry_collection, key in self._entries if entry_collection == name)
        )

    def list(self, collection: str | None = None) -> tuple[StoreEntry, ...]:
        """Return entries in stable order, optionally filtered by collection."""
        if collection is None:
            return tuple(self._entries[ref] for ref in sorted(self._entries))
        name = _collection(collection)
        return tuple(self._entries[(name, key)] for key in self.keys(name))

    def revisions(self, collection: str, key: str) -> tuple[StoreRevision, ...]:
        """Return a document's full revision history."""
        ref = (_collection(collection), require_key(key, "revision key"))
        return tuple(self._history.get(ref, ()))

    def history(self, collection: str | None = None) -> tuple[StoreRevision, ...]:
        """Return every revision in stable order."""
        refs = sorted(self._history)
        if collection is not None:
            name = _collection(collection)
            refs = [ref for ref in refs if ref[0] == name]
        return tuple(revision for ref in refs for revision in self._history[ref])

    def snapshot(self) -> dict[str, object]:
        """Return a fully serializable snapshot."""
        payload = {
            "entries": [entry.as_dict() for entry in self.list()],
            "history": [revision.as_dict() for revision in self.history()],
        }
        return {**payload, "checksum": checksum(payload)}

    def restore(self, snapshot: Mapping[str, Any]) -> None:
        """Replace contents from a snapshot after integrity validation."""
        if not isinstance(snapshot, Mapping):
            raise StorageError("Snapshot must be a mapping")
        entries = snapshot.get("entries", ())
        history = snapshot.get("history", ())
        if isinstance(entries, (str, bytes)) or not isinstance(entries, Iterable):
            raise StorageError("Snapshot entries must be a sequence")
        if isinstance(history, (str, bytes)) or not isinstance(history, Iterable):
            raise StorageError("Snapshot history must be a sequence")
        restored: dict[tuple[str, str], StoreEntry] = {}
        for raw in entries:
            if not isinstance(raw, Mapping):
                raise StorageError("Snapshot entries must be mappings")
            entry = StoreEntry.from_dict(raw)
            ref = (entry.collection, entry.key)
            if ref in restored:
                raise StorageError(f"Duplicate snapshot entry: {entry.ref}")
            restored[ref] = entry
        restored_history: dict[tuple[str, str], list[StoreRevision]] = {}
        for raw in history:
            if not isinstance(raw, Mapping):
                raise StorageError("Snapshot history must be mappings")
            revision = StoreRevision.from_dict(raw)
            restored_history.setdefault((revision.collection, revision.key), []).append(revision)
        self._entries = restored
        self._history = restored_history

    def integrity_check(self) -> tuple[ValidationIssue, ...]:
        """Validate checksums and revision continuity."""
        issues: list[ValidationIssue] = []
        for entry in self.list():
            if not entry.verify():
                issues.append(
                    ValidationIssue(
                        code="release.storage.checksum_mismatch",
                        message="Stored payload no longer matches its checksum",
                        path=entry.ref,
                    )
                )
            revisions = self.revisions(entry.collection, entry.key)
            if not revisions:
                issues.append(
                    ValidationIssue(
                        code="release.storage.missing_history",
                        message="Stored document has no revision history",
                        path=entry.ref,
                    )
                )
                continue
            versions = [revision.revision for revision in revisions]
            if versions != list(range(1, versions[-1] + 1)):
                issues.append(
                    ValidationIssue(
                        code="release.storage.non_contiguous_history",
                        message="Revision numbers are not contiguous",
                        path=entry.ref,
                    )
                )
            head = revisions[-1]
            if head.revision != entry.revision or head.checksum != entry.checksum:
                issues.append(
                    ValidationIssue(
                        code="release.storage.head_mismatch",
                        message="Head revision does not match the stored document",
                        path=entry.ref,
                    )
                )
        return tuple(issues)

    def is_valid(self) -> bool:
        """Return whether the integrity check passes."""
        return not self.integrity_check()

    def clear(self) -> None:
        """Remove every document and revision."""
        self._entries.clear()
        self._history.clear()
