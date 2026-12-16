"""Tests for the v6 foundation CLI."""

from __future__ import annotations

import json
from typing import Any

import pytest

from redscribe.v6.foundation.api import FoundationApi
from redscribe.v6.foundation.cli import (
    CLI_ALIASES,
    DEFAULT_CLI_SPECS,
    CliCommandSpec,
    CliInvocation,
    CliOptionSpec,
    CliResult,
    CliRunner,
    cli_spec_names,
    format_table,
    parse_argv,
    render_command_json,
    render_help,
)
from redscribe.v6.foundation.service import create_service
from redscribe.v6.foundation.types import Capability


def runner(role: str = "admin") -> CliRunner:
    return CliRunner(FoundationApi(create_service(role)))


class TestCliSpecs:
    def test_option_spec(self) -> None:
        option = CliOptionSpec("--id", "Entity id", required=True, default="x")
        assert option.name == "id"
        assert "required" in option.render()
        assert "(default: x)" in option.render()

    @pytest.mark.parametrize("name", ["", "  "])
    def test_invalid_option_name(self, name: str) -> None:
        with pytest.raises(ValueError, match="cannot be blank"):
            CliOptionSpec(name, "summary")

    def test_command_spec(self) -> None:
        spec = CliCommandSpec(
            "entity-get",
            "Read one entity",
            options=(CliOptionSpec("id", "Entity id", required=True),),
            aliases=("eg",),
            requires=("read", "write"),
        )
        assert spec.usage_line() == "redscribe-v6 entity-get [options]"
        assert spec.option_names == ("id",)
        assert spec.requires == (Capability.READ, Capability.WRITE)
        assert spec.as_dict()["aliases"] == ["eg"]

    def test_duplicate_options_rejected(self) -> None:
        with pytest.raises(ValueError, match="unique"):
            CliCommandSpec(
                "x",
                "X",
                options=(CliOptionSpec("a", "same"), CliOptionSpec("a", "same")),
            )

    def test_requires_normalization(self) -> None:
        spec = CliCommandSpec("x", "X", requires=("ADMIN", Capability.READ))
        assert spec.requires == (Capability.ADMIN, Capability.READ)

    def test_default_specs(self) -> None:
        names = cli_spec_names(DEFAULT_CLI_SPECS)
        assert "health" in names
        assert "entity-create" in names
        assert names == tuple(sorted(names))
        assert "status" in CLI_ALIASES

    def test_render_command_json(self) -> None:
        decoded = json.loads(render_command_json(DEFAULT_CLI_SPECS[0]))
        assert decoded["name"] == DEFAULT_CLI_SPECS[0].name


class TestArgvParsing:
    def test_simple_command(self) -> None:
        invocation = parse_argv(["health"])
        assert invocation.command == "health"
        assert invocation.options == {}
        assert not invocation.json_output

    def test_command_is_casefolded(self) -> None:
        assert parse_argv(["HEALTH"]).command == "health"

    def test_global_flags_before_and_after(self) -> None:
        invocation = parse_argv(["--json", "--pretty", "health", "--help"])
        assert invocation.json_output
        assert invocation.pretty
        assert invocation.help_requested
        assert invocation.command == "health"

    def test_short_help_flag(self) -> None:
        assert parse_argv(["-h"]).help_requested

    def test_version_flag(self) -> None:
        invocation = parse_argv(["--version"])
        assert invocation.version_requested
        assert invocation.command == ""

    def test_inline_option(self) -> None:
        invocation = parse_argv(["entity-get", "--id=note:n1"])
        assert invocation.option("id") == "note:n1"

    def test_separated_option(self) -> None:
        invocation = parse_argv(["entity-get", "--id", "note:n1"])
        assert invocation.options == {"id": "note:n1"}

    def test_flag_option(self) -> None:
        invocation = parse_argv(["health", "--verbose"])
        assert "verbose" in invocation.flags
        assert invocation.options == {}

    def test_global_flags_only(self) -> None:
        invocation = parse_argv(["--help"])
        assert invocation.command == ""
        assert invocation.as_dict()["help_requested"] is True

    def test_literal_separator(self) -> None:
        assert parse_argv(["--", "health"]).command == "health"

    @pytest.mark.parametrize(
        "argv",
        [
            [],
            ["--id", "x"],
            ["health", "extra"],
            ["health", "--id", "a", "--id", "b"],
            ["health", "--verbose", "--verbose"],
        ],
    )
    def test_invalid_argv(self, argv: list[str]) -> None:
        with pytest.raises(ValueError):
            parse_argv(argv)

    def test_argv_must_be_sequence(self) -> None:
        with pytest.raises(ValueError, match="sequence"):
            parse_argv("health")

    def test_integer_option(self) -> None:
        invocation = parse_argv(["event-query", "--limit=7"])
        assert invocation.integer("limit", 50) == 7
        assert invocation.integer("missing", 3) == 3

    def test_integer_option_invalid(self) -> None:
        invocation = parse_argv(["event-query", "--limit=abc"])
        with pytest.raises(ValueError, match="must be an integer"):
            invocation.integer("limit", 50)

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [("true", True), ("YES", True), ("on", True), ("false", False), ("0", False)],
    )
    def test_boolean_option(self, raw: str, expected: bool) -> None:
        invocation = parse_argv(["preferences-set", f"--reduced-motion={raw}"])
        assert invocation.boolean("reduced-motion", False) is expected

    def test_boolean_option_invalid(self) -> None:
        invocation = parse_argv(["preferences-set", "--reduced-motion=maybe"])
        with pytest.raises(ValueError, match="must be true or false"):
            invocation.boolean("reduced-motion", False)

    def test_has(self) -> None:
        assert parse_argv(["health", "--id=x"]).has("id")
        assert not parse_argv(["health"]).has("id")


class TestRendering:
    def test_render_help(self) -> None:
        text = render_help(DEFAULT_CLI_SPECS, title="Commands")
        assert text.startswith("Commands\n========\n")
        assert "redscribe-v6 <command> [options]" in text
        assert "entity-create" in text
        assert "--id" in text
        assert "--json" in text
        assert text.endswith("\n")

    def test_render_help_is_sorted(self) -> None:
        specs = (
            CliCommandSpec("zeta", "Z"),
            CliCommandSpec("alpha", "A"),
        )
        text = render_help(specs)
        assert text.index("alpha") < text.index("zeta")

    def test_format_table(self) -> None:
        table = format_table(["name", "value"], [["a", "1"], ["longer", "22"]])
        lines = table.splitlines()
        assert len(lines) == 4
        assert "name" in lines[0]
        assert "value" in lines[0]
        assert "longer" in lines[3]
        assert "22" in lines[3]
        assert set(lines[1]) <= {"-", "+", "|"}

    def test_format_table_custom_separator(self) -> None:
        table = format_table(["a", "b"], [["1", "2"]], separator=" :: ")
        assert " :: " in table.splitlines()[0]

    def test_format_table_empty_rows(self) -> None:
        assert len(format_table(["a"], []).splitlines()) == 2

    def test_invocation_as_dict(self) -> None:
        payload = parse_argv(["health", "--json", "--id=x"]).as_dict()
        assert payload["command"] == "health"
        assert payload["options"] == {"id": "x"}
        assert payload["json_output"] is True


class TestCliRunner:
    def test_health_text(self) -> None:
        result = runner().execute(["health"])
        assert isinstance(result, CliResult)
        assert result.ok
        assert result.command == "health"
        assert result.request_id == "req-000001"
        assert "status" in result.text

    def test_health_json(self) -> None:
        result = runner().execute(["--json", "health"])
        payload = json.loads(result.text)
        assert payload["status"] == 200
        assert payload["body"]["data"]["status"] == "ok"

    def test_health_pretty_json(self) -> None:
        result = runner().execute(["health", "--json", "--pretty"])
        assert "\n" in result.text
        assert json.loads(result.text)["status"] == 200

    def test_entity_create(self) -> None:
        result = runner().execute(["entity-create", "--id", "note:n1", "--title", "From CLI"])
        assert result.status == 201
        assert "note:n1" in result.text

    def test_entity_get(self) -> None:
        cli = runner()
        cli.execute(["entity-create", "--id=note:n1", "--title=Note"])
        result = cli.execute(["entity-get", "--id=note:n1", "--json"])
        assert json.loads(result.text)["body"]["data"]["title"] == "Note"

    def test_entity_get_missing(self) -> None:
        result = runner().execute(["entity-get", "--id=note:n1", "--json"])
        payload = json.loads(result.text)
        assert payload["status"] == 404
        assert payload["body"]["error"]["code"] == "not_found"

    def test_entity_list(self) -> None:
        cli = runner()
        cli.execute(["entity-create", "--id=note:n1", "--title=Note"])
        result = cli.execute(["entity-list", "--json"])
        assert json.loads(result.text)["body"]["meta"]["total"] == 1

    def test_entity_search(self) -> None:
        cli = runner()
        cli.execute(["entity-create", "--id=note:n1", "--title=Kickoff"])
        result = cli.execute(["entity-search", "--query=kickoff", "--json"])
        assert json.loads(result.text)["body"]["meta"]["total"] == 1

    def test_event_query(self) -> None:
        cli = runner()
        cli.execute(["health"])
        result = cli.execute(["event-query", "--sequence=0", "--limit=5", "--json"])
        assert json.loads(result.text)["status"] == 200

    def test_event_query_bad_limit(self) -> None:
        result = runner().execute(["event-query", "--limit=abc", "--json"])
        assert result.status == 400

    def test_preferences_set(self) -> None:
        cli = runner()
        result = cli.execute(
            ["preferences-set", "--theme=light", "--reduced-motion=true", "--json"]
        )
        data = json.loads(result.text)["body"]["data"]
        assert data["preferences"]["theme"] == "light"
        assert data["preferences"]["reduced_motion"] is True

    def test_vault_round_trip(self) -> None:
        cli = runner()
        stored = cli.execute(["vault-put", "--id=settings", '--body={"v":1}', "--json"])
        assert stored.status == 200
        fetched = cli.execute(["vault-get", "--id=settings", "--json"])
        assert json.loads(fetched.text)["body"]["data"]["body"] == {"v": 1}

    def test_vault_invalid_json(self) -> None:
        result = runner().execute(["vault-put", "--id=x", "--body=not-json", "--json"])
        assert result.status == 400

    def test_snapshot_and_validate(self) -> None:
        assert runner().execute(["snapshot", "--json"]).status == 200
        assert runner().execute(["validate", "--json"]).status == 200

    def test_command_search_and_dispatch(self) -> None:
        cli = runner()
        assert cli.execute(["command-search", "--query=health"]).status == 200
        result = cli.execute(["command-dispatch", "--query=health", "--json"])
        assert json.loads(result.text)["body"]["data"]["status"] == "ok"

    def test_help_commands(self) -> None:
        assert "Commands:" in runner().execute(["help"]).text
        assert "Commands:" in runner().execute([]).text
        assert "Commands:" in runner().execute(["--help"]).text

    def test_version(self) -> None:
        result = runner().execute(["--version"])
        assert result.text == "6.0"
        assert json.loads(runner().execute(["--version", "--json"]).text) == {"version": "6.0"}

    def test_aliases(self) -> None:
        assert runner().execute(["status"]).status == 200
        assert runner().execute(["entities", "--json"]).status == 200

    def test_unknown_command(self) -> None:
        result = runner().execute(["teleport", "--json"])
        payload = json.loads(result.text)
        assert payload["status"] == 404
        assert payload["body"]["data"]["code"] == "unknown_command"

    def test_missing_required_options(self) -> None:
        result = runner().execute(["entity-get", "--json"])
        payload = json.loads(result.text)
        assert payload["status"] == 400
        assert payload["body"]["data"]["options"] == ["id"]

    def test_missing_capability(self) -> None:
        result = runner("viewer").execute(["command-dispatch", "--query=vault.put", "--json"])
        assert result.status == 200
        payload = json.loads(result.text)
        assert payload["body"]["data"]["status"] == "denied"

    def test_spec_for(self) -> None:
        cli = runner()
        assert cli.spec_for("status") is not None
        assert cli.spec_for("health") is not None
        assert cli.spec_for("missing") is None

    def test_route_for(self) -> None:
        assert runner().route_for("status") == "health"
        assert runner().route_for("unknown") == ""

    def test_payload_for_flags(self) -> None:
        invocation = parse_argv(["health", "--verbose"])
        assert runner().payload_for(invocation) == {"verbose": True}

    def test_result_as_dict(self) -> None:
        result = runner().execute(["health"])
        payload = result.as_dict()
        assert payload["command"] == "health"
        assert payload["status"] == 200
        assert "text" in payload

    def test_specs_override(self) -> None:
        cli = CliRunner(
            FoundationApi(create_service()),
            specs=(CliCommandSpec("health", "Health"),),
        )
        assert cli.spec_for("entity-list") is None
        assert cli.execute(["entity-list"]).status == 404


class TestCliHelpers:
    def test_compact_mapping(self) -> None:
        from redscribe.v6.foundation.cli import _compact

        assert _compact({"b": 1, "a": 2}) == '{"a":2,"b":1}'
        assert _compact(3) == "3"

    def test_flatten(self) -> None:
        from redscribe.v6.foundation.cli import _flatten

        assert _flatten({"b": 1, "a": 2}) == ("2", "1")
        assert _flatten([1, "x"]) == ("1", "x")
        assert _flatten(7) == (7,)

    def test_invocation_defaults(self) -> None:
        invocation: CliInvocation = CliInvocation(command="x")
        assert invocation.options == {}
        assert invocation.flags == frozenset()
        assert invocation.json_output is False

    def test_api_payload_is_mapping(self) -> None:
        payload: dict[str, Any] = runner().payload_for(parse_argv(["event-query", "--limit=2"]))
        assert payload == {"limit": 2}
