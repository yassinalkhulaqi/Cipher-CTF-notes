from __future__ import annotations

from pathlib import Path

import pytest

from redscribe.v6.vault.store import VaultConflictError, VaultStore, VaultStoreError
from redscribe.v6.vault.types import DocumentKind, RetentionPolicy


def test_put_get_list_delete(tmp_path: Path) -> None:
    store = VaultStore(tmp_path / "vault")
    doc = store.put(
        kind=DocumentKind.NOTE,
        value="n1",
        title="T",
        body="hello",
        created_tick=1,
        updated_tick=1,
        tags=("a",),
    )
    assert doc.revision == 1
    got = store.get(doc.id)
    assert got is not None
    assert got.body == "hello"
    listed = store.list()
    assert len(listed) == 1
    assert store.delete(doc.id, tick=2)
    assert store.get(doc.id) is None


def test_revisions_snapshot_diff_restore(tmp_path: Path) -> None:
    store = VaultStore(tmp_path / "vault")
    store.put(kind="note", value="n1", title="T1", body="v1", created_tick=1, updated_tick=1)
    store.put(kind="note", value="n1", title="T1", body="v2", created_tick=1, updated_tick=2)
    revs = store.revisions("note:n1")
    assert len(revs) >= 2
    store.snapshot("s1", created_tick=3, label="base")
    store.put(kind="note", value="n1", title="T1", body="v3", created_tick=1, updated_tick=4)
    diff = store.diff("s1")
    assert diff.changed or diff.added or diff.removed or diff.unchanged
    restored = store.restore("s1", tick=5)
    assert restored.id == "s1"
    assert store.get("note:n1") is not None


def test_verify_stats_export_import_compact(tmp_path: Path) -> None:
    policy = RetentionPolicy(
        max_revisions=1, max_snapshot_age_ticks=0, keep_snapshots=1, max_bytes=10000
    )
    store = VaultStore(tmp_path / "vault", retention_policy=policy)
    store.put(kind="note", value="n1", title="T", body="one", created_tick=1, updated_tick=1)
    store.put(kind="note", value="n1", title="T", body="two", created_tick=1, updated_tick=2)
    report = store.verify()
    assert report.checked >= 1
    stats = store.stats()
    assert stats.document_count == 1
    bundle = tmp_path / "bundle.json"
    store.export_bundle(bundle, tick=3)
    store2 = VaultStore(tmp_path / "vault2")
    imported = store2.import_bundle(bundle, tick=4)
    assert imported == 1
    result = store.compact(tick=5)
    assert "removed_revisions" in result


def test_conflict_quota_and_write_plan(tmp_path: Path) -> None:
    policy = RetentionPolicy(
        max_revisions=5, max_snapshot_age_ticks=0, keep_snapshots=5, max_bytes=40
    )
    store = VaultStore(tmp_path / "vault", retention_policy=policy)
    store.put(kind="note", value="n1", title="T", body="small", created_tick=1, updated_tick=1)
    with pytest.raises(VaultConflictError):
        store.put(
            kind="note",
            value="n1",
            title="T",
            body="x",
            created_tick=1,
            updated_tick=2,
            expected_revision=0,
        )
    plan = store.write_plan("note:n1", "next")
    assert plan.revision >= 2
    with pytest.raises(VaultStoreError):
        store.put(
            kind="note", value="n2", title="T2", body="x" * 200, created_tick=1, updated_tick=1
        )
