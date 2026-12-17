"""Tests for snapshot storage with monotonic revisions."""

from __future__ import annotations

import pytest

from redscribe.v6.editor.storage import SnapshotError, SnapshotStore
from redscribe.v6.editor.types import Block, BlockDocument, EditorSnapshot


def document(text: str = "x", block_id: str = "b1") -> BlockDocument:
    return BlockDocument.of([Block.paragraph(block_id, text)])


class TestRecord:
    def test_monotonic_revisions(self) -> None:
        store = SnapshotStore()
        first = store.record(document("a"), "first")
        second = store.record(document("b"))
        assert (first.revision, second.revision) == (1, 2)
        assert store.revisions() == (1, 2)
        assert len(store) == 2

    def test_snapshot_stamps_document(self) -> None:
        store = SnapshotStore()
        snapshot = store.record(document())
        assert snapshot.document.revision == 1

    def test_rejects_non_document(self) -> None:
        with pytest.raises(TypeError, match="BlockDocument"):
            SnapshotStore().record("nope")  # type: ignore[arg-type]

    def test_keep_limit_is_enforced(self) -> None:
        store = SnapshotStore(keep=2)
        for index in range(3):
            store.record(document(str(index)))
        assert store.revisions() == (2, 3)

    def test_prune_returns_removed(self) -> None:
        store = SnapshotStore()
        for index in range(4):
            store.record(document(str(index)))
        assert store.prune(2) == (1, 2)
        assert store.revisions() == (3, 4)
        assert store.prune() == ()

    def test_prune_validates_keep(self) -> None:
        with pytest.raises(ValueError, match="positive"):
            SnapshotStore().prune(0)

    def test_revisions_are_never_reused_after_prune(self) -> None:
        store = SnapshotStore(keep=1)
        store.record(document("a"))
        store.record(document("b"))
        assert store.revisions() == (2,)
        assert store.record(document("c")).revision == 3


class TestLookup:
    def test_get_and_require(self) -> None:
        store = SnapshotStore()
        snapshot = store.record(document())
        assert store.get(1) == snapshot
        assert store.get(9) is None
        assert store.require(1) == snapshot
        with pytest.raises(SnapshotError, match="Unknown revision"):
            store.require(9)

    def test_latest_and_first(self) -> None:
        store = SnapshotStore()
        assert store.latest() is None
        assert store.first() is None
        store.record(document("a"))
        store.record(document("b"))
        assert store.latest() is not None
        assert store.latest().revision == 2
        assert store.first() is not None
        assert store.first().revision == 1

    def test_contains(self) -> None:
        store = SnapshotStore()
        store.record(document())
        assert 1 in store
        assert 2 not in store
        assert "1" not in store

    def test_restore(self) -> None:
        store = SnapshotStore()
        store.record(document("a"))
        store.record(document("b"))
        assert store.restore(1).blocks[0].text == "a"
        with pytest.raises(SnapshotError):
            store.restore(9)

    def test_clear_keeps_counter(self) -> None:
        store = SnapshotStore()
        store.record(document())
        store.clear()
        assert len(store) == 0
        assert store.record(document()).revision == 2


class TestDiff:
    def test_diff_between_revisions(self) -> None:
        store = SnapshotStore()
        store.record(BlockDocument.of([Block.paragraph("b1", "a")]))
        store.record(BlockDocument.of([Block.paragraph("b1", "b")]))
        diff = store.diff(1, 2)
        assert diff.counts()["changed"] == 1
        assert store.diff(2, 1) == diff

    def test_diff_unknown_revision(self) -> None:
        with pytest.raises(SnapshotError):
            SnapshotStore().diff(1, 2)


class TestExport:
    def test_export_round_trip(self) -> None:
        store = SnapshotStore()
        store.record(document("a"), "one")
        store.record(document("b"))
        exported = store.export()
        rebuilt = SnapshotStore.from_export(exported)
        assert rebuilt.revisions() == (1, 2)
        assert rebuilt.restore(1).blocks[0].text == "a"
        assert rebuilt.record(document("c")).revision == 3

    def test_duplicate_revision_rejected(self) -> None:
        snapshot = EditorSnapshot.of(1, document())
        with pytest.raises(SnapshotError, match="Duplicate revision"):
            SnapshotStore((snapshot, snapshot))

    def test_corrupt_checksum_rejected(self) -> None:
        snapshot = EditorSnapshot.of(1, document())
        object.__setattr__(snapshot, "checksum", "0" * 64)
        with pytest.raises(SnapshotError, match="Checksum mismatch"):
            SnapshotStore((snapshot,))

    def test_constructor_orders_input(self) -> None:
        store = SnapshotStore(
            [EditorSnapshot.of(2, document("b")), EditorSnapshot.of(1, document("a"))]
        )
        assert store.revisions() == (1, 2)

    def test_invalid_keep(self) -> None:
        with pytest.raises(ValueError, match="positive"):
            SnapshotStore(keep=0)
        with pytest.raises(ValueError, match="positive"):
            SnapshotStore(keep=True)  # type: ignore[arg-type]

    def test_verify(self) -> None:
        store = SnapshotStore()
        store.record(document("a"))
        assert store.verify().ok
        assert store.keep == 200
