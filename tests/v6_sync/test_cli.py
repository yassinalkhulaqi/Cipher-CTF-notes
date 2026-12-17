"""Tests for the sync command-line runner."""

from __future__ import annotations

import pytest

from redscribe.v6.foundation.types import canonical_json
from redscribe.v6.sync.cli import (
    CliResult,
    SyncCli,
    parse_argv,
    parse_payload,
    run_cli,
)
from redscribe.v6.sync.service import create_engine


def cli(*replica_ids: str) -> SyncCli:
    return SyncCli(create_engine(*(replica_ids or ("alpha",))))


class TestParsing:
    def test_command_words(self) -> None:
        assert parse_argv([]) == ((), (), {})
        assert parse_argv(["status"]) == (("status",), (), {})
        words, positionals, flags = parse_argv(
            ["replica", "add", "alpha", "--strategy", "keep_both"]
        )
        assert words == ("replica",)
        assert positionals == ("add", "alpha")
        assert flags == {"strategy": "keep_both"}

    def test_flags_with_equals_and_bare(self) -> None:
        words, positionals, flags = parse_argv(["conflicts", "alpha", "--open", "--limit=5"])
        assert words == ("conflicts",)
        assert positionals == ("alpha",)
        assert flags == {"open": "true", "limit": "5"}

    def test_payload(self) -> None:
        assert parse_payload(None) == {}
        assert parse_payload("") == {}
        assert parse_payload('{"title": "t", "n": 1}') == {"title": "t", "n": 1}
        with pytest.raises(ValueError, match="Invalid JSON"):
            parse_payload("{")
        with pytest.raises(ValueError, match="JSON object"):
            parse_payload("[1]")


class TestReplicaCommands:
    def test_help(self) -> None:
        result = cli().run([])
        assert result.ok
        assert result.command == "help"
        assert "status" in result.payload["commands"]  # type: ignore[operator]
        assert cli().run(["help"]).ok

    def test_unknown(self) -> None:
        result = cli().run(["frobnicate"])
        assert not result.ok
        assert "Unknown command" in result.message

    def test_add_and_list(self) -> None:
        runner = SyncCli(create_engine())
        added = runner.run(["replica", "add", "alpha", "--strategy", "field_merge"])
        assert added.ok
        assert added.payload == {"replica": "alpha", "strategy": "field_merge"}
        listed = runner.run(["replica", "list"])
        assert listed.ok
        replicas = listed.payload["replicas"]
        assert len(replicas) == 1  # type: ignore[arg-type]
        assert runner.run(["replica", "add", "alpha"]).ok is False
        assert runner.run(["replica", "wat"]).ok is False

    def test_status(self) -> None:
        result = cli().run(["status"])
        assert result.ok
        assert result.payload["status"] == "ok"
        assert result.payload["schema"] == "sync.v1"


class TestChangeCommands:
    def test_append_and_delete(self) -> None:
        runner = cli()
        appended = runner.run(["append", "alpha", "note-1", '{"title": "t"}'])
        assert appended.ok
        assert appended.payload["change_id"] == "alpha@1"
        deleted = runner.run(["delete", "alpha", "note-1"])
        assert deleted.ok
        assert deleted.payload["kind"] == "delete"
        assert runner.run(["append", "alpha", "note-2", "[]"]).ok is False
        assert runner.run(["append", "alpha"]).ok is False

    def test_log_filters(self) -> None:
        runner = cli()
        runner.run(["append", "alpha", "note-1", '{"a": 1}'])
        runner.run(["append", "alpha", "note-2", '{"b": 2}'])
        everything = runner.run(["log"])
        assert everything.payload["count"] == 2
        filtered = runner.run(["log", "--entity", "note-1"])
        assert filtered.payload["count"] == 1
        limited = runner.run(["log", "--limit", "1"])
        assert limited.payload["count"] == 1


class TestSyncCommands:
    def test_plan_pull_sync(self) -> None:
        runner = cli("alpha", "beta")
        runner.run(["append", "alpha", "note-1", '{"title": "t"}'])
        plan = runner.run(["plan", "beta"])
        assert plan.ok
        assert plan.payload["count"] == 1
        pulled = runner.run(["pull", "beta"])
        assert pulled.ok
        assert pulled.payload["applied"][0]["applied"] is True  # type: ignore[index]
        runner.run(["append", "alpha", "note-2"])
        synced = runner.run(["sync", "alpha", "beta"])
        assert synced.ok
        assert synced.payload["transferred"] == 1
        assert runner.run(["sync", "alpha", "alpha"]).ok is False

    def test_conflicts_and_resolve(self) -> None:
        runner = cli("alpha", "beta")
        runner.run(["append", "alpha", "note-1", '{"title": "A"}'])
        runner.run(["append", "beta", "note-1", '{"title": "B"}'])
        runner.run(["pull", "beta"])
        conflicts = runner.run(["conflicts", "beta", "--open"])
        assert conflicts.ok
        records = conflicts.payload["conflicts"]
        assert len(records) == 1  # type: ignore[arg-type]
        conflict_id = records[0]["conflict_id"]  # type: ignore[index]
        resolved = runner.run(["resolve", "beta", conflict_id, "manual"])
        assert resolved.ok
        assert resolved.payload["strategy"] == "manual"
        assert runner.run(["resolve", "beta", "missing", "manual"]).ok is False


class TestBackupCommands:
    def test_checkpoint_cycle(self) -> None:
        runner = cli()
        runner.run(["append", "alpha", "note-1", '{"title": "t"}'])
        created = runner.run(["checkpoint", "alpha", "first"])
        assert created.ok
        assert created.payload["checkpoint_id"] == "ckpt-000001"
        backups = runner.run(["backups"])
        assert backups.ok
        assert len(backups.payload["checkpoints"]) == 1  # type: ignore[arg-type]
        runner.run(["append", "alpha", "note-1", '{"title": "changed"}'])
        restored = runner.run(["restore", "alpha", "ckpt-000001"])
        assert restored.ok
        compacted = runner.run(["compact"])
        assert compacted.ok
        assert compacted.payload["base_position"] == 1
        validated = runner.run(["validate"])
        assert validated.ok
        assert validated.payload["ok"] is True


class TestRendering:
    def test_text_and_json(self) -> None:
        result = CliResult(command="status", ok=True, payload={"a": 1})
        text = result.to_text()
        assert text.startswith("status: ok")
        assert "a: 1" in text
        assert result.to_json() == canonical_json(result.as_dict())
        failed = CliResult(command="x", ok=False, message="boom")
        assert "boom" in failed.to_text()
        assert failed.as_dict()["message"] == "boom"
        assert cli().render(result, as_json=True) == result.to_json()

    def test_run_cli_helper(self) -> None:
        result = run_cli(create_engine("alpha"), ["status"])
        assert result.ok
        assert result.command == "status"
