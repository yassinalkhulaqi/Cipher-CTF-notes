"""Tests for backup discovery and in-place vault restore."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from redscribe.storage.db import SCHEMA_VERSION, Vault
from redscribe.storage.migrations import migrations_through
from redscribe.ui.web.api import Api, ApiError


def _legacy_vault_file(path: Path, version: int = 3) -> None:
    connection = sqlite3.connect(str(path))
    try:
        for migration in migrations_through(version):
            connection.executescript(migration.sql)
        connection.execute(f"PRAGMA user_version = {version}")
        connection.execute(
            "INSERT INTO nodes (title, content, created_at, updated_at) VALUES (?, ?, ?, ?)",
            ("Legacy row", "legacy body", "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"),
        )
        connection.commit()
    finally:
        connection.close()


def test_list_backups_empty_for_new_vault(tmp_path: Path) -> None:
    with Vault(tmp_path / "v.db") as vault:
        assert vault.list_backups() == []


def test_list_backups_reports_automatic_snapshot(tmp_path: Path) -> None:
    with Vault(tmp_path / "v.db") as vault:
        target = vault.backup_to_auto()
        entries = vault.list_backups()
        assert len(entries) == 1
        entry = entries[0]
        assert entry["filename"] == target.name
        assert entry["kind"] == "automatic"
        assert isinstance(entry["size_bytes"], int)
        assert entry["size_bytes"] > 0
        assert str(entry["modified_at"]).endswith("+00:00")


def test_restore_reverts_later_changes(tmp_path: Path) -> None:
    path = tmp_path / "v.db"
    with Vault(path) as vault:
        vault.create_node("Keep me", content="before")
        snapshot = vault.backup_to_auto().name
        vault.create_node("Drop me", content="after")
        assert [n.title for n in vault.live_nodes() if n.kind == "note"] == [
            "Keep me",
            "Drop me",
        ]

        result = vault.restore_backup(snapshot)
        assert result["restored"] == snapshot
        assert result["safety_backup"]
        titles = [n.title for n in vault.live_nodes() if n.kind == "note"]
        assert titles == ["Keep me"]
        # Search index is rebuilt and usable after the online restore.
        assert [hit.title for hit in vault.search("before")] == ["Keep me"]


def test_restore_legacy_snapshot_migrates_forward(tmp_path: Path) -> None:
    path = tmp_path / "v.db"
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    legacy = backup_dir / "legacy-v3.db"
    _legacy_vault_file(legacy, 3)

    with Vault(path) as vault:
        result = vault.restore_backup("legacy-v3.db")
        assert result["source_version"] == 3
        assert result["schema_version"] == SCHEMA_VERSION
        assert vault.schema_version == SCHEMA_VERSION
        assert [n.title for n in vault.live_nodes() if n.kind == "note"] == ["Legacy row"]


def test_restore_rejects_path_traversal(tmp_path: Path) -> None:
    with Vault(tmp_path / "v.db") as vault:
        for bad in ("../v.db", "..\\v.db", "/etc/passwd", "sub/backup.db", ""):
            with pytest.raises(ValueError):
                vault.restore_backup(bad)  # type: ignore[arg-type]


def test_restore_rejects_unknown_backup(tmp_path: Path) -> None:
    with Vault(tmp_path / "v.db") as vault, pytest.raises(ValueError, match="not found"):
        vault.restore_backup("missing.db")


def test_restore_rejects_corrupt_backup(tmp_path: Path) -> None:
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    (backup_dir / "broken.db").write_bytes(b"this is not a sqlite database")
    with Vault(tmp_path / "v.db") as vault:
        vault.create_node("Current")
        with pytest.raises(ValueError, match=r"integrity|readable SQLite"):
            vault.restore_backup("broken.db")
        # The live vault is untouched by the rejected restore.
        assert [n.title for n in vault.live_nodes() if n.kind == "note"] == ["Current"]


def test_restore_rejects_newer_schema(tmp_path: Path) -> None:
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    newer = backup_dir / "future.db"
    connection = sqlite3.connect(str(newer))
    try:
        connection.execute("CREATE TABLE nodes (id INTEGER PRIMARY KEY)")
        connection.execute("PRAGMA user_version = 999")
        connection.commit()
    finally:
        connection.close()

    with Vault(tmp_path / "v.db") as vault:
        vault.create_node("Current")
        with pytest.raises(ValueError, match="newer than this build"):
            vault.restore_backup("future.db")
        assert [n.title for n in vault.live_nodes() if n.kind == "note"] == ["Current"]


def test_api_list_and_restore_backup(tmp_path: Path) -> None:
    with Vault(tmp_path / "v.db") as vault:
        vault.create_node("Api note")
        snapshot = vault.backup_to_auto().name
        api = Api(vault)

        listing = api.handle("list_backups", {})
        assert any(item["filename"] == snapshot for item in listing["backups"])

        vault.create_node("Later")
        result = api.handle("restore_backup", {"filename": snapshot})
        assert result["restored"] == snapshot
        assert [n.title for n in vault.live_nodes() if n.kind == "note"] == ["Api note"]


def test_api_restore_maps_bad_filename_to_404(tmp_path: Path) -> None:
    with Vault(tmp_path / "v.db") as vault:
        api = Api(vault)
        with pytest.raises(ApiError) as exc_info:
            api.handle("restore_backup", {"filename": "../escape.db"})
        assert exc_info.value.status == 404
