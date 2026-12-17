"""Tests for revisioned command-center storage."""

from __future__ import annotations

import pytest

from redscribe.v6.commands.storage import (
    CommandCenterStore,
    StorageError,
    StoredState,
)


class TestStoredState:
    def test_checksum_computed(self) -> None:
        state = StoredState(revision=1, checksum="", payload={"a": 1})
        assert state.checksum
        assert state.verify()

    def test_checksum_mismatch(self) -> None:
        with pytest.raises(StorageError, match="Checksum mismatch"):
            StoredState(revision=1, checksum="b" * 64, payload={"a": 1})

    def test_rejects_bad_revision(self) -> None:
        with pytest.raises(ValueError, match="positive"):
            StoredState(revision=0, checksum="", payload={})
        with pytest.raises(ValueError, match="integer"):
            StoredState(revision=True, checksum="", payload={})  # type: ignore[arg-type]

    def test_rejects_non_mapping_payload(self) -> None:
        with pytest.raises(ValueError, match="mapping"):
            StoredState(revision=1, checksum="", payload=[])  # type: ignore[arg-type]

    def test_from_dict(self) -> None:
        state = StoredState(revision=2, checksum="", payload={"x": True})
        restored = StoredState.from_dict(state.as_dict())
        assert restored == state

    def test_from_dict_rejects_bad_shape(self) -> None:
        with pytest.raises(StorageError, match="mappings"):
            StoredState.from_dict([])  # type: ignore[arg-type]
        with pytest.raises(StorageError, match="payload"):
            StoredState.from_dict({"revision": 1, "payload": []})
        with pytest.raises(StorageError, match="revision"):
            StoredState.from_dict({"revision": "nope", "payload": {}})


class TestStore:
    def test_save_and_load(self) -> None:
        store = CommandCenterStore()
        assert store.load() is None
        assert store.head_revision == 0
        first = store.save({"a": 1})
        assert first.revision == 1
        second = store.save({"a": 2})
        assert second.revision == 2
        assert store.load() == second
        assert len(store) == 2
        assert store.revisions() == (1, 2)

    def test_at(self) -> None:
        store = CommandCenterStore()
        store.save({"a": 1})
        store.save({"a": 2})
        assert store.at(1) is not None
        assert store.at(1).payload == {"a": 1}  # type: ignore[union-attr]
        assert store.at(9) is None

    def test_rollback(self) -> None:
        store = CommandCenterStore()
        store.save({"a": 1})
        store.save({"a": 2})
        rolled = store.rollback(1)
        assert rolled.payload == {"a": 1}
        assert store.head_revision == 1
        assert store.revisions() == (1, 2)

    def test_rollback_unknown(self) -> None:
        with pytest.raises(StorageError, match="Unknown revision"):
            CommandCenterStore().rollback(3)

    def test_save_after_rollback_truncates(self) -> None:
        store = CommandCenterStore()
        store.save({"a": 1})
        store.save({"a": 2})
        store.rollback(1)
        third = store.save({"a": 3})
        assert third.revision == 3
        assert store.revisions() == (1, 3)
        assert store.at(2) is None

    def test_retention_limit(self) -> None:
        store = CommandCenterStore(limit=2)
        for index in range(5):
            store.save({"index": index})
        assert store.revisions() == (4, 5)
        assert store.head_revision == 5

    def test_limit_capped(self) -> None:
        assert CommandCenterStore(limit=500).limit == 50

    @pytest.mark.parametrize("limit", [0, -1, True, 1.5])
    def test_invalid_limit(self, limit: object) -> None:
        with pytest.raises(StorageError, match="limit"):
            CommandCenterStore(limit=limit)  # type: ignore[arg-type]

    def test_save_rejects_non_mapping(self) -> None:
        with pytest.raises(StorageError, match="mapping"):
            CommandCenterStore().save([])  # type: ignore[arg-type]

    def test_save_rejects_unserializable(self) -> None:
        with pytest.raises(StorageError, match="serializable"):
            CommandCenterStore().save({"bad": object()})

    def test_delete(self) -> None:
        store = CommandCenterStore()
        assert not store.delete()
        store.save({"a": 1})
        assert store.delete()
        assert store.load() is None
        assert len(store) == 0

    def test_integrity_check(self) -> None:
        store = CommandCenterStore()
        store.save({"a": 1})
        store.save({"a": 2})
        assert store.integrity_check() == ()
        assert store.is_valid()

    def test_snapshot_round_trip(self) -> None:
        store = CommandCenterStore()
        store.save({"a": 1})
        store.save({"a": 2})
        store.rollback(1)
        snapshot = store.snapshot()
        restored = CommandCenterStore()
        restored.restore(snapshot)
        assert restored.snapshot() == snapshot
        assert restored.head_revision == 1

    def test_restore_rejects_unknown_head(self) -> None:
        store = CommandCenterStore()
        store.save({"a": 1})
        snapshot = store.snapshot()
        snapshot["head"] = 7
        with pytest.raises(StorageError, match="Unknown head"):
            CommandCenterStore().restore(snapshot)

    def test_restore_rejects_bad_checksum(self) -> None:
        payload = {
            "head": 1,
            "states": [{"revision": 1, "checksum": "a" * 64, "payload": {"a": 1}}],
        }
        with pytest.raises(StorageError, match="Checksum mismatch"):
            CommandCenterStore().restore(payload)

    def test_restore_rejects_unsorted(self) -> None:
        first = StoredState(revision=2, checksum="", payload={"a": 1}).as_dict()
        second = StoredState(revision=1, checksum="", payload={"a": 2}).as_dict()
        with pytest.raises(StorageError, match="strictly increasing"):
            CommandCenterStore().restore({"head": 1, "states": [first, second]})

    def test_restore_rejects_over_limit(self) -> None:
        states = [
            StoredState(revision=index + 1, checksum="", payload={}).as_dict() for index in range(3)
        ]
        with pytest.raises(StorageError, match="limit"):
            CommandCenterStore(limit=2).restore({"head": 1, "states": states})

    def test_restore_rejects_bad_shape(self) -> None:
        with pytest.raises(StorageError, match="mapping"):
            CommandCenterStore().restore([])  # type: ignore[arg-type]
        with pytest.raises(StorageError, match="sequence"):
            CommandCenterStore().restore({"states": "nope"})
        with pytest.raises(StorageError, match="mappings"):
            CommandCenterStore().restore({"states": [3]})
        with pytest.raises(StorageError, match="head"):
            CommandCenterStore().restore({"states": [], "head": "x"})

    def test_validate_payload(self) -> None:
        store = CommandCenterStore()
        assert store.validate_payload({"a": 1}) == ()
        assert store.validate_payload([])[0].code == "invalid_type"
        assert store.validate_payload({"bad": object()})[0].code == "invalid_type"
