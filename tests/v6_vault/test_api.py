from __future__ import annotations

from pathlib import Path

from redscribe.v6.vault.api import VaultApi
from redscribe.v6.vault.store import VaultStore


def make_api(tmp_path: Path) -> VaultApi:
    return VaultApi(VaultStore(tmp_path / "vault"))


def test_api_put_get_list_delete(tmp_path: Path) -> None:
    api = make_api(tmp_path)
    created = api.put_document(
        {
            "kind": "note",
            "value": "n1",
            "title": "T",
            "body": "B",
            "created_tick": 1,
            "updated_tick": 1,
            "tags": ["a"],
        }
    )
    assert created.status == 201
    assert "data" in created.body
    assert "meta" in created.body

    got = api.get_document("note:n1")
    assert got.status == 200
    listed = api.list_documents()
    assert listed.status == 200
    assert listed.body["meta"]["total"] == 1

    deleted = api.delete_document("note:n1", tick=2)
    assert deleted.status == 200
    missing = api.get_document("note:n1")
    assert missing.status == 404
    assert "error" in missing.body


def test_api_revisions_snapshots_verify_stats(tmp_path: Path) -> None:
    api = make_api(tmp_path)
    api.put_document(
        {
            "kind": "note",
            "value": "n1",
            "title": "T",
            "body": "v1",
            "created_tick": 1,
            "updated_tick": 1,
        }
    )
    api.put_document(
        {
            "kind": "note",
            "value": "n1",
            "title": "T",
            "body": "v2",
            "created_tick": 1,
            "updated_tick": 2,
        }
    )
    revs = api.list_revisions("note:n1")
    assert revs.status == 200
    snap = api.create_snapshot({"id": "s1", "created_tick": 3, "label": "l"})
    assert snap.status == 201
    snaps = api.list_snapshots()
    assert snaps.status == 200
    diff = api.diff_snapshot("s1")
    assert diff.status == 200
    verify = api.verify()
    assert verify.status == 200
    stats = api.stats()
    assert stats.status == 200
    retention = api.retention(now_tick=5)
    assert retention.status == 200
