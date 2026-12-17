"""Tests for checksummed release storage with revision history."""

from __future__ import annotations

import pytest

from redscribe.v6.release.storage import (
    ReleaseStore,
    StorageError,
    StoreEntry,
    StoreRevision,
)


class TestStoreEntry:
    def test_construction_computes_checksum(self) -> None:
        entry = StoreEntry(collection="notes", key="v6_0_0", revision=1, payload={"a": 1})
        assert entry.checksum
        assert entry.verify()
        assert entry.ref == "notes/v6_0_0"

    def test_checksum_mismatch(self) -> None:
        with pytest.raises(StorageError, match="Checksum mismatch"):
            StoreEntry(
                collection="notes",
                key="k",
                revision=1,
                payload={"a": 1},
                checksum="0" * 64,
            )

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"collection": "Bad Name"}, "collection"),
            ({"key": "Bad Key"}, "entry key"),
            ({"revision": 0}, "revision"),
            ({"payload": []}, "payload"),
            ({"payload": {"": 1}}, "keys"),
        ],
    )
    def test_invalid(self, kwargs: dict[str, object], match: str) -> None:
        values: dict[str, object] = {
            "collection": "notes",
            "key": "k",
            "revision": 1,
            "payload": {"a": 1},
        }
        values.update(kwargs)
        with pytest.raises(ValueError, match=match):
            StoreEntry(**values)  # type: ignore[arg-type]

    def test_round_trip(self) -> None:
        entry = StoreEntry(collection="notes", key="k", revision=2, payload={"a": 1})
        assert StoreEntry.from_dict(entry.as_dict()) == entry


class TestStoreRevision:
    def test_construction(self) -> None:
        revision = StoreRevision(collection="notes", key="k", revision=1, checksum="abc")
        assert revision.label == ""
        assert not revision.deleted
        assert revision.as_dict()["checksum"] == "abc"

    def test_blank_checksum(self) -> None:
        with pytest.raises(ValueError, match="checksum"):
            StoreRevision(collection="notes", key="k", revision=1, checksum="")

    def test_round_trip(self) -> None:
        revision = StoreRevision(
            collection="notes",
            key="k",
            revision=2,
            checksum="abc",
            label="update",
            deleted=True,
        )
        assert StoreRevision.from_dict(revision.as_dict()) == revision


class TestReleaseStore:
    def test_put_and_get(self) -> None:
        store = ReleaseStore()
        first = store.put("notes", "v6_0_0", {"version": "6.0.0"})
        assert first.revision == 1
        assert store.get("notes", "v6_0_0") == first
        assert store.payload("notes", "v6_0_0") == {"version": "6.0.0"}
        assert store.get("notes", "missing") is None
        assert store.payload("notes", "missing") == {}
        second = store.put("notes", "v6_0_0", {"version": "6.0.1"})
        assert second.revision == 2
        assert store.get("notes", "v6_0_0").payload == {"version": "6.0.1"}  # type: ignore[union-attr]

    def test_revision_history(self) -> None:
        store = ReleaseStore()
        store.put("flags", "alpha", {"rollout": 0}, label="create")
        store.put("flags", "alpha", {"rollout": 50}, label="rollout")
        revisions = store.revisions("flags", "alpha")
        assert [revision.revision for revision in revisions] == [1, 2]
        assert [revision.label for revision in revisions] == ["create", "rollout"]
        assert store.history("flags") == revisions
        assert len(store.history()) == 2

    def test_delete(self) -> None:
        store = ReleaseStore()
        store.put("notes", "k", {"a": 1})
        assert store.delete("notes", "k")
        assert not store.delete("notes", "k")
        assert store.get("notes", "k") is None
        revisions = store.revisions("notes", "k")
        assert revisions[-1].deleted
        assert revisions[-1].checksum == "deleted"

    def test_require(self) -> None:
        store = ReleaseStore()
        with pytest.raises(KeyError):
            store.require("notes", "k")
        store.put("notes", "k", {"a": 1})
        assert store.require("notes", "k").revision == 1

    def test_collections_keys_list(self) -> None:
        store = ReleaseStore()
        store.put("notes", "b", {"n": 1})
        store.put("notes", "a", {"n": 2})
        store.put("flags", "x", {"f": 1})
        assert store.collections() == ("flags", "notes")
        assert store.keys("notes") == ("a", "b")
        assert [entry.key for entry in store.list("notes")] == ["a", "b"]
        assert len(store.list()) == 3
        assert len(store) == 3

    def test_contains(self) -> None:
        store = ReleaseStore()
        store.put("notes", "k", {"a": 1})
        assert ("notes", "k") in store
        assert "notes/k" in store
        assert ("notes", "other") not in store
        assert 42 not in store

    def test_put_rejects_non_mapping(self) -> None:
        with pytest.raises(ValueError, match="mapping"):
            ReleaseStore().put("notes", "k", [1, 2])  # type: ignore[arg-type]

    def test_snapshot_round_trip(self) -> None:
        store = ReleaseStore()
        store.put("notes", "k", {"a": 1})
        store.put("notes", "k", {"a": 2})
        store.put("flags", "x", {"f": True})
        snapshot = store.snapshot()
        assert "checksum" in snapshot
        restored = ReleaseStore()
        restored.restore(snapshot)
        assert restored.snapshot() == snapshot
        assert restored.is_valid()

    def test_restore_rejects_bad_snapshots(self) -> None:
        store = ReleaseStore()
        with pytest.raises(StorageError, match="mapping"):
            store.restore([])  # type: ignore[arg-type]
        with pytest.raises(StorageError, match="entries"):
            store.restore({"entries": "nope"})
        with pytest.raises(StorageError, match="mappings"):
            store.restore({"entries": ["nope"]})
        entry = StoreEntry(collection="notes", key="k", revision=1, payload={"a": 1})
        with pytest.raises(StorageError, match="Duplicate"):
            store.restore({"entries": [entry.as_dict(), entry.as_dict()]})

    def test_integrity_check(self) -> None:
        store = ReleaseStore()
        store.put("notes", "k", {"a": 1})
        assert store.integrity_check() == ()
        assert store.is_valid()
        entry = store.list()[0]
        object.__setattr__(entry, "payload", {"tampered": True})
        assert not entry.verify()
        codes = [issue.code for issue in store.integrity_check()]
        assert codes == ["release.storage.checksum_mismatch"]
        assert not store.is_valid()

    def test_integrity_check_missing_history(self) -> None:
        store = ReleaseStore()
        store.put("notes", "k", {"a": 1})
        snapshot = store.snapshot()
        snapshot["history"] = []
        restored = ReleaseStore()
        restored.restore(snapshot)
        codes = [issue.code for issue in restored.integrity_check()]
        assert codes == ["release.storage.missing_history"]

    def test_integrity_check_head_mismatch(self) -> None:
        store = ReleaseStore()
        store.put("notes", "k", {"a": 1})
        store.put("notes", "k", {"a": 2})
        snapshot = store.snapshot()
        entries = snapshot["entries"]
        assert isinstance(entries, list)
        entries[0]["revision"] = 5  # type: ignore[index]
        restored = ReleaseStore()
        restored.restore(snapshot)
        codes = [issue.code for issue in restored.integrity_check()]
        assert codes == ["release.storage.head_mismatch"]

    def test_clear(self) -> None:
        store = ReleaseStore()
        store.put("notes", "k", {"a": 1})
        store.clear()
        assert len(store) == 0
        assert store.history() == ()
