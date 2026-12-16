"""Tests for the query-language command-line front end."""

from __future__ import annotations

import json

import pytest

from redscribe.v6.query_lang.cli import (
    CLI_COMMANDS,
    CliError,
    CliInvocation,
    QueryCli,
    format_field_table,
    parse_argv,
    parse_assignment,
    parse_scalar,
    render_help,
)
from redscribe.v6.query_lang.service import QueryService


def decode(result_output: str) -> dict[str, object]:
    decoded = json.loads(result_output)
    assert isinstance(decoded, dict)
    return decoded


class TestArgv:
    def test_command_positionals_and_options(self) -> None:
        invocation = parse_argv(
            ["Run", "tag", "=", "web", "--record", "a=1", "--record", "b=2", "--pin"]
        )
        assert invocation.command == "run"
        assert invocation.positionals == ("tag", "=", "web")
        assert invocation.values("record") == ("a=1", "b=2")
        assert invocation.flag("pin")
        assert not invocation.flag("missing")
        assert invocation.value("missing", "fallback") == "fallback"

    def test_last_value_wins(self) -> None:
        invocation = parse_argv(["x", "--name", "one", "--name", "two"])
        assert invocation.value("name") == "two"

    def test_flag_with_value(self) -> None:
        assert parse_argv(["x", "--pin", "false"]).flag("pin") is False
        assert parse_argv(["x", "--pin", "yes"]).flag("pin") is True

    def test_empty(self) -> None:
        with pytest.raises(CliError):
            parse_argv([])

    def test_blank_option(self) -> None:
        with pytest.raises(CliError):
            parse_argv(["x", "--"])

    def test_invocation_shape(self) -> None:
        invocation = CliInvocation("x", ["a"], [("k", "v"), ("f", True)])
        assert invocation.as_dict() == {
            "command": "x",
            "positionals": ["a"],
            "options": [["k", "v"], ["f", True]],
        }


class TestScalars:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("true", True),
            ("FALSE", False),
            ("null", None),
            ("none", None),
            ("42", 42),
            ("007", 7),
            ("-3", -3),
            ("1.5", 1.5),
            ("web", "web"),
            ("  spaced  ", "spaced"),
        ],
    )
    def test_parse_scalar(self, text: str, expected: object) -> None:
        assert parse_scalar(text) == expected

    def test_parse_assignment(self) -> None:
        assert parse_assignment("score=9") == ("score", 9)
        assert parse_assignment(" title = sql ") == ("title", "sql")
        with pytest.raises(CliError):
            parse_assignment("no-equals")
        with pytest.raises(CliError):
            parse_assignment("=1")


class TestRendering:
    def test_help(self) -> None:
        text = render_help()
        for command in CLI_COMMANDS:
            assert command in text

    def test_table(self) -> None:
        rows = [{"name": "a", "count": 1}, {"name": "longer", "count": 22}]
        table = format_field_table(rows, ("name", "count"))
        lines = table.splitlines()
        assert lines[0].startswith("name")
        assert lines[1].startswith("----")
        assert "longer" in lines[3]
        assert len(lines) == 4


class TestCommands:
    def _cli(self) -> QueryCli:
        return QueryCli(QueryService())

    def test_help(self) -> None:
        result = self._cli().run(["help"])
        assert result.ok
        assert result.status == 0
        assert "Query language commands" in result.output

    def test_parse(self) -> None:
        result = self._cli().run(["parse", "a", "=", "1"])
        assert result.ok
        payload = decode(result.output)
        assert payload["ok"] is True
        data = payload["data"]
        assert isinstance(data, dict)
        assert data["term_count"] == 1

    def test_parse_error(self) -> None:
        result = self._cli().run(["parse", "a", "="])
        assert result.status == 1
        payload = decode(result.output)
        assert payload["ok"] is False
        assert payload["code"] == "expected_value"

    def test_validate(self) -> None:
        result = self._cli().run(["validate", "--query", "a ="])
        assert result.ok
        payload = decode(result.output)
        data = payload["data"]
        assert isinstance(data, dict)
        assert data["ok"] is False

    def test_run(self) -> None:
        result = self._cli().run(
            [
                "run",
                "score",
                ">",
                "3",
                "--record",
                "score=9",
                "--record",
                "tag=web",
                "--facet",
                "tag",
                "--cluster",
                "tag",
            ]
        )
        assert result.ok
        payload = decode(result.output)
        data = payload["data"]
        assert isinstance(data, dict)
        assert data["result"]["total"] == 1
        assert data["facets"][0]["field"] == "tag"
        assert data["clusters"]["clusters"][0]["key"] == "web"

    def test_run_records_history(self) -> None:
        cli = self._cli()
        cli.run(["run", "a", "=", "1", "--record", "a=1"])
        history = cli.service.history()
        assert history == ("a = 1",)

    def test_facets(self) -> None:
        result = self._cli().run(
            ["facets", "a", "=", "1", "--record", "a=1", "--record", "b=2", "--facet", "a"]
        )
        assert result.ok
        payload = decode(result.output)
        data = payload["data"]
        assert isinstance(data, list)
        assert data[0]["field"] == "a"

    def test_cluster_requires_field(self) -> None:
        result = self._cli().run(["cluster", "a", "=", "1"])
        assert result.status == 2
        payload = decode(result.output)
        assert payload["code"] == "usage_error"

    def test_cluster(self) -> None:
        result = self._cli().run(["cluster", "a", "=", "1", "--record", "a=1", "--field", "a"])
        assert result.ok
        payload = decode(result.output)
        data = payload["data"]
        assert isinstance(data, dict)
        assert data["clusters"][0]["key"] == "1"

    def test_suggest(self) -> None:
        cli = self._cli()
        cli.run(["vocab", "--field", "tag", "web", "crypto"])
        result = cli.run(["suggest", "we"])
        assert result.ok
        payload = decode(result.output)
        data = payload["data"]
        assert isinstance(data, list)
        assert data[0]["value"] == "web"

    def test_save_list_update_pin_delete(self) -> None:
        cli = self._cli()
        saved = cli.run(["save", "--name", "Web", "--query", "tag = web", "--pin"])
        assert saved.ok
        payload = decode(saved.output)
        assert payload["data"]["id"] == 1  # type: ignore[index]

        listed = cli.run(["list"])
        assert listed.ok
        listed_payload = decode(listed.output)
        assert listed_payload["data"][0]["name"] == "Web"  # type: ignore[index]

        updated = cli.run(["update", "--id", "1", "--name", "Webs"])
        assert updated.ok
        updated_payload = decode(updated.output)
        assert updated_payload["data"]["name"] == "Webs"  # type: ignore[index]

        unpinned = cli.run(["pin", "--id", "1", "--unpin"])
        assert unpinned.ok
        pinned_payload = decode(unpinned.output)
        assert pinned_payload["data"]["pinned"] is False  # type: ignore[index]

        deleted = cli.run(["delete", "--id", "1"])
        assert deleted.ok
        missing = cli.run(["delete", "--id", "1"])
        assert missing.status == 1

    def test_save_requires_name(self) -> None:
        result = self._cli().run(["save", "--query", "a = 1"])
        assert result.status == 2
        assert decode(result.output)["code"] == "usage_error"

    def test_update_without_patch_fails(self) -> None:
        cli = self._cli()
        cli.run(["save", "--name", "Web", "--query", "tag = web"])
        result = cli.run(["update", "--id", "1"])
        assert result.status == 1

    def test_update_with_pin_and_unpin(self) -> None:
        cli = self._cli()
        cli.run(["save", "--name", "Web", "--query", "tag = web"])
        pinned = cli.run(["update", "--id", "1", "--pin"])
        assert pinned.ok
        payload = decode(pinned.output)
        assert payload["data"]["pinned"] is True  # type: ignore[index]
        unpinned = cli.run(["update", "--id", "1", "--unpin"])
        payload = decode(unpinned.output)
        assert payload["data"]["pinned"] is False  # type: ignore[index]

    def test_vocab_requires_field(self) -> None:
        result = self._cli().run(["vocab", "web"])
        assert result.status == 2

    def test_vocab(self) -> None:
        result = self._cli().run(["vocab", "--field", "tag", "web", "crypto"])
        assert result.ok
        payload = decode(result.output)
        assert payload["data"] == {"field": "tag", "values": ["crypto", "web"]}

    def test_history(self) -> None:
        cli = self._cli()
        cli.run(["run", "a", "=", "1", "--record", "a=1"])
        result = cli.run(["history", "--limit", "1"])
        assert result.ok
        payload = decode(result.output)
        data = payload["data"]
        assert isinstance(data, dict)
        assert data["recent"] == ["a = 1"]

    def test_history_rejects_bad_limit(self) -> None:
        result = self._cli().run(["history", "--limit", "x"])
        assert result.status == 2

    def test_health(self) -> None:
        result = self._cli().run(["health"])
        assert result.ok
        payload = decode(result.output)
        data = payload["data"]
        assert isinstance(data, dict)
        assert data["status"] == "ok"

    def test_unknown_command(self) -> None:
        result = self._cli().run(["nope"])
        assert result.status == 2
        payload = decode(result.output)
        assert payload["code"] == "unknown_command"

    def test_bad_id(self) -> None:
        result = self._cli().run(["delete", "--id", "zero"])
        assert result.status == 2
        payload = decode(result.output)
        assert payload["code"] == "usage_error"

    def test_result_shape(self) -> None:
        result = self._cli().run(["help"])
        assert result.as_dict()["status"] == 0
        assert isinstance(result.as_dict()["output"], str)
