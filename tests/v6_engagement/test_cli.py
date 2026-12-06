"""Tests for the pure command-line adapter."""

from __future__ import annotations

import pytest

from redscribe.v6.engagement.cli import (
    COMMANDS,
    CliResult,
    CliRunner,
    ParsedCommand,
    format_table,
    parse_argv,
    render_help,
)
from redscribe.v6.engagement.service import EngagementService


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner(service=EngagementService())


def seed(runner: CliRunner) -> None:
    created = runner.run(["create", "pentest", "ACME Web", "--id", "eng-acme", "--owner", "alice"])
    assert created.ok
    added = runner.run(["list", "--state", "draft", "--limit", "5"])
    assert added.ok


def test_parse_argv_basics() -> None:
    parsed = parse_argv(
        ["create", "pentest", "ACME Web", "--owner", "alice", "--limit=3", "--json"]
    )
    assert parsed.command == "create"
    assert parsed.positionals == ("pentest", "ACME Web")
    assert parsed.option("owner") == "alice"
    assert parsed.option("limit") == "3"
    assert parsed.json_requested
    assert not parsed.force_requested
    assert parsed.help_requested is False
    assert "create" in parsed.raw


def test_parse_argv_flags_and_empty() -> None:
    assert parse_argv([]).command == "help"
    assert parse_argv(["--help"]).help_requested
    assert parse_argv(["-h"]).help_requested
    forced = parse_argv(["transition", "eng-x", "active", "--force", "--reason", "why"])
    assert forced.force_requested
    assert forced.option("reason") == "why"
    assert forced.positional(1) == "active"
    assert forced.positional(9, "default") == "default"
    assert parse_argv(["list", "--asc"]).flags == frozenset({"asc"})


def test_parsed_command_serialization() -> None:
    parsed = parse_argv(["list", "--limit", "2"])
    assert ParsedCommand.from_dict(parsed.to_dict()) == parsed
    assert ParsedCommand("LIST").command == "list"
    assert ParsedCommand("").command == "help"


def test_render_help() -> None:
    text = render_help()
    assert "RedScribe engagement lifecycle CLI" in text
    assert "Commands:" in text
    assert "transition" in text
    assert "--json" in text
    assert "States:" in text


def test_format_table() -> None:
    table = format_table(("ID", "TITLE"), (("eng-1", "Alpha"), ("eng-2", "Beta long")))
    lines = table.splitlines()
    assert len(lines) == 6
    assert "ID" in lines[1]
    assert "Alpha" in lines[3]
    assert "+" in lines[0]
    assert format_table((), ()) == ""
    truncated = format_table(("V"), (("abcdefghij",),), max_width=4)
    assert "\u2026" in truncated


def test_cli_result_helpers() -> None:
    result = CliResult(("one",), 0)
    assert result.ok
    assert result.text == "one"
    assert result.line_count == 1
    assert result.with_line("two").text == "one\ntwo"
    assert CliResult.from_dict(result.to_dict()).lines == ("one",)
    failed = CliResult(("bad",), 2, "error")
    assert not failed.ok
    assert failed.to_dict()["exit_code"] == 2


def test_run_help_and_unknown(runner: CliRunner) -> None:
    assert "Commands:" in runner.run(["help"]).text
    unknown = runner.run(["nonsense"])
    assert not unknown.ok
    assert unknown.exit_code == 1
    assert "unknown command" in unknown.error


def test_create_command(runner: CliRunner) -> None:
    result = runner.run(
        ["create", "ctf", "Demo", "--id", "eng-demo", "--owner", "bob", "--tags", "ctf,web"]
    )
    assert result.ok
    assert "created eng-demo" in result.text
    created = runner.service.get("eng-demo")
    assert created.tags == ("ctf", "web")
    assert created.owner == "bob"
    json_result = runner.run(["create", "ctf", "JSON", "--id", "eng-json", "--json"])
    assert json_result.ok
    assert json_result.text.startswith("{")


def test_create_command_requires_arguments(runner: CliRunner) -> None:
    result = runner.run(["create", "ctf"])
    assert not result.ok
    assert "usage" in result.text


def test_list_command_and_filters(runner: CliRunner) -> None:
    seed(runner)
    runner.run(["create", "pentest", "Second", "--id", "eng-second", "--owner", "bob"])
    listed = runner.run(["list", "--limit", "1", "--sort", "title", "--asc"])
    assert listed.ok
    assert "eng-acme" in listed.text
    filtered = runner.run(["list", "--state", "draft", "--owner", "bob"])
    assert "eng-second" in filtered.text
    ascending = runner.run(["list", "--asc"])
    assert ascending.ok
    json_list = runner.run(["list", "--json"])
    assert json_list.text.startswith("{")


def test_show_command(runner: CliRunner) -> None:
    seed(runner)
    shown = runner.run(["show", "eng-acme"])
    assert shown.ok
    assert "eng-acme" in shown.text
    assert "Active" not in shown.text
    assert "Draft" in shown.text
    assert runner.run(["show", "eng-acme", "--json"]).text.startswith("{")
    missing = runner.run(["show", "eng-missing"])
    assert not missing.ok
    assert missing.exit_code == 1


def test_transition_command(runner: CliRunner) -> None:
    seed(runner)
    denied = runner.run(["transition", "eng-acme", "active", "--actor", "alice", "--reason", "go"])
    assert not denied.ok
    assert denied.exit_code == 2
    forced = runner.run(
        ["transition", "eng-acme", "active", "--actor", "alice", "--reason", "override", "--force"]
    )
    assert forced.ok
    assert "draft => active" in forced.text
    assert "post-hoc review" in forced.text
    assert runner.service.get("eng-acme").state.value == "active"


def test_transition_command_validation(runner: CliRunner) -> None:
    result = runner.run(["transition", "eng-x"])
    assert not result.ok
    assert "usage" in result.text
    json_result = runner.run(
        ["transition", "eng-missing", "active", "--force", "--reason", "x", "--json"]
    )
    assert not json_result.ok


def test_composite_show_commands(runner: CliRunner) -> None:
    seed(runner)
    runner.service.add_scope("eng-acme", "sc-web", "domain", "example.com")
    runner.service.add_objective("eng-acme", "obj-one", "Recon")
    runner.service.add_milestone("eng-acme", "ms-one", "Kickoff", 10)
    runner.service.link_finding("eng-acme", "f-one", "Bug", "high")
    assert "sc-web" in runner.run(["scope", "eng-acme"]).text
    assert "obj-one" in runner.run(["objectives", "eng-acme"]).text
    assert "ms-one" in runner.run(["milestones", "eng-acme"]).text
    assert "engagement_created" in runner.run(["activity", "eng-acme"]).text
    assert "Progress" in runner.run(["digest", "eng-acme"]).text
    assert "0 errors" in runner.run(["validate", "eng-acme"]).text
    assert runner.run(["scope", "eng-acme", "--json"]).text.startswith("[")


def test_option_parsers_and_helpers(runner: CliRunner) -> None:
    parsed = parse_argv(["list", "--limit", "7", "--flag", "true"])
    assert runner.parse_int_option(parsed, "limit", 1) == 7
    assert runner.parse_bool_option(parsed, "flag")
    assert "list" in runner.command_names()
    assert "--json" in runner.option_names()
    summary = runner.summary()
    assert summary["commands"] == str(len(COMMANDS))
    assert summary["tick"].startswith("T")
    assert runner.require_engagement is not None
    assert "sort" in runner.render_query_lines(parsed)[0]


def test_error_and_bulk_replay(runner: CliRunner) -> None:
    assert runner.render_error("bad", 4).exit_code == 4
    commands = (
        ("create", "ctf", "One", "--id", "eng-one"),
        ("show", "eng-one"),
        ("list",),
    )
    results = runner.replay(commands)
    assert len(results) == 3
    assert all(item.ok for item in results)
    shown = runner.bulk_show(("eng-one", "eng-one"))
    assert len(shown) == 2
    assert all(item.ok for item in shown)


def test_table_widths(runner: CliRunner) -> None:
    widths = runner.table_widths(("A", "BB"), (("long", "x"),))
    assert widths == (4, 4)
