from __future__ import annotations

import pytest

from redscribe.v6.vault.snapshots import SnapshotError, SnapshotManager
from redscribe.v6.vault.types import SnapshotEntry, SnapshotKind


def entries() -> list[SnapshotEntry]:
    return [
        SnapshotEntry("objects/note/a/1.json", "aaa", 10, 1),
        SnapshotEntry("objects/note/b/1.json", "bbb", 20, 1),
    ]


def test_create_list_get_delete() -> None:
    mgr = SnapshotManager()
    snap = mgr.create("s1", entries(), label="one", created_tick=1)
    assert snap.kind is SnapshotKind.MANUAL
    assert mgr.get("s1") == snap
    assert len(mgr.list()) == 1
    assert mgr.count() == 1
    deleted = mgr.delete("s1")
    assert deleted.id == "s1"
    with pytest.raises(SnapshotError):
        mgr.delete("s1")


def test_diff_verify_prune() -> None:
    mgr = SnapshotManager()
    mgr.create("s1", entries(), created_tick=1)
    changed = [
        SnapshotEntry("objects/note/a/1.json", "aac", 11, 2),
        SnapshotEntry("objects/note/c/1.json", "ccc", 5, 1),
    ]
    diff = mgr.diff("s1", changed)
    assert len(diff.added) == 1
    assert len(diff.removed) == 1
    assert len(diff.changed) == 1
    assert mgr.verify("s1")
    mgr.create("s2", entries(), created_tick=2)
    mgr.create("s3", entries(), created_tick=3)
    pruned = mgr.prune(2)
    assert [s.id for s in pruned] == ["s1"]
    assert mgr.latest().id == "s3"


def test_snapshot_errors() -> None:
    mgr = SnapshotManager()
    mgr.create("s1", entries(), created_tick=1)
    with pytest.raises(SnapshotError):
        mgr.create("s1", entries(), created_tick=2)
    with pytest.raises(SnapshotError):
        mgr.diff("missing", entries())
    with pytest.raises(SnapshotError):
        mgr.prune(0)
