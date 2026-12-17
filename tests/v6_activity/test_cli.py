"""Tests for deterministic CLI parsing and rendering."""

from __future__ import annotations

import json

import pytest

from redscribe.v6.activity.api import ActivityApi, create_api
from redscribe.v6.activity.cli import (
    ActivityCli,
    CliInvocation,
    CliOption,
    parse_argv,
    render_rows,
)
from redscribe.v6.activity.service import ActivityService
from redscribe.v6.activity.types import ActivityEvent


def seeded_cli(count: int = 4) -> ActivityCli:
    service = ActivityService()
    for index in range(1, count + 1):
        service.record(
            kind="created" if index % 2 else "updated",
            actor="alice" if index <= 2 else "bob",
            subject=f"finding:web-{index:02d}",
            payload={"index": index},
            severity="warning" if index == 3 else "info",
            date=f"2026-01-0{index}",
        )
    return ActivityCli(ActivityApi(service))


class TestParseArgv:
    def test_default_command(self) -> None:
        invocation = parse_argv([])
        assert invocation.command == "health"
        assert invocation.options == ()

    def test_command_and_options(self) -> None:
        invocation = parse_argv(["page", "--after", "2", "--limit=5", "--json", "--kind", "auth"])
        assert invocation.command == "page"
        assert invocation.value("after") == "2"
        assert invocation.value("limit") == "5"
        assert invocation.flag("json")
        assert invocation.value("kind") == "auth"
        assert invocation.values("kind") == ("auth",)

    def test_repeated_values_keep_last(self) -> None:
        invocation = parse_argv(["append", "--field", "a=1", "--field", "b=2"])
        assert invocation.values("field") == ("a=1", "b=2")
        assert invocation.value("field") == "b=2"
        assert invocation.value("missing", "fallback") == "fallback"

    def test_option_without_value(self) -> None:
        invocation = parse_argv(["page", "--compact", "--limit", "3"])
        assert invocation.flag("compact")
        assert invocation.value("compact") == ""
        assert invocation.value("limit") == "3"

    def test_unexpected_token(self) -> None:
        with pytest.raises(ValueError, match="Unexpected token"):
            parse_argv(["page", "stray"])
        with pytest.raises(ValueError, match="Unexpected token"):
            parse_argv(["page", "--"])

    def test_unknown_command(self) -> None:
        with pytest.raises(ValueError, match="Unknown command"):
            parse_argv(["launch"])

    def test_option_requires_name(self) -> None:
        with pytest.raises(ValueError, match="Option name"):
            CliOption(name="")

    def test_invocation_as_dict(self) -> None:
        invocation = CliInvocation(command="health", options=(CliOption("json"),))
        assert invocation.as_dict() == {
            "command": "health",
            "options": [{"name": "json", "value": ""}],
        }


class TestRenderRows:
    def test_aligns_keys(self) -> None:
        assert render_rows([("a", 1), ("long", "x")]) == "a     1\nlong  x"

    def test_empty(self) -> None:
        assert render_rows([]) == ""


class TestExecute:
    def test_health(self) -> None:
        text = ActivityCli(create_api()).execute([])
        assert "status" in text
        assert "ok" in text

    def test_page(self) -> None:
        text = seeded_cli().execute(["page", "--limit", "2"])
        lines = text.splitlines()
        assert lines[0].startswith("#1 2026-01-01")
        assert len(lines) == 3
        assert "returned=2" in lines[-1]
        assert "has_more=True" in lines[-1]

    def test_page_with_filter(self) -> None:
        text = seeded_cli().execute(["page", "--actor", "bob", "--limit", "10"])
        assert "#3" in text
        assert "#4" in text
        assert "#1" not in text

    def test_digest(self) -> None:
        text = seeded_cli().execute(["digest", "--period", "demo", "--top", "1"])
        assert text.startswith("Activity digest")
        assert "period: demo" in text
        assert "events: 4" in text

    def test_group(self) -> None:
        text = seeded_cli().execute(["group", "--field", "kind"])
        assert "created: 2" in text
        assert "updated: 2" in text

    def test_heatmap(self) -> None:
        text = seeded_cli().execute(["heatmap"])
        assert "2026-01-01" in text
        assert "peak=2026-01-01" in text

    def test_gaps(self) -> None:
        cli = seeded_cli(2)
        cli.api.service.store.append(
            ActivityEvent(sequence=5, kind="created", actor="alice", subject="note:x")
        )
        text = cli.execute(["gaps"])
        assert "missing #3..#4" in text
        assert seeded_cli().execute(["gaps"]) == "no gaps"

    def test_stats(self) -> None:
        text = seeded_cli().execute(["stats"])
        assert "count" in text
        assert "4" in text

    def test_append(self) -> None:
        cli = seeded_cli(0)
        text = cli.execute(
            [
                "append",
                "--kind",
                "created",
                "--actor",
                "dave",
                "--subject",
                "note:intro",
                "--field",
                "title=Intro",
                "--date",
                "2026-01-05",
            ]
        )
        assert "sequence" in text
        assert len(cli.api.service.store) == 1

    def test_append_invalid_payload_field(self) -> None:
        cli = seeded_cli(0)
        with pytest.raises(ValueError, match="key=value"):
            cli.execute(["append", "--field", "broken"])

    def test_retention_read_and_write(self) -> None:
        cli = seeded_cli(0)
        read = cli.execute(["retention"])
        assert "keep_last" in read
        written = cli.execute(["retention", "--keep-last", "5", "--max-events", "20"])
        assert "5" in written
        assert cli.api.service.retention.max_events == 20

    def test_validate_and_snapshot(self) -> None:
        cli = seeded_cli(2)
        validated = cli.execute(["validate"])
        assert "ok" in validated
        snapshot = cli.execute(["snapshot"])
        assert "events" in snapshot
        assert "checksum" in snapshot

    def test_json_output(self) -> None:
        text = seeded_cli(2).execute(["stats", "--json"])
        decoded = json.loads(text)
        assert decoded["data"]["count"] == 2
        assert "severities" in decoded["data"]
        assert decoded["meta"]["version"] == "6.0"

    def test_error_output(self) -> None:
        text = seeded_cli(0).execute(["append", "--kind", "nope", "--actor", "a", "--subject", "b"])
        assert text.startswith("error 400:")
        assert "invalid_kind" in text

    def test_unknown_option_value_is_ignored(self) -> None:
        text = seeded_cli(1).execute(["page", "--unknown", "x"])
        assert "#1" in text
