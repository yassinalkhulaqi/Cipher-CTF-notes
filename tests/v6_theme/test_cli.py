"""Tests for the deterministic theme CLI."""

from __future__ import annotations

import pytest

from redscribe.v6.theme.cli import (
    CLI_COMMANDS,
    HELP_TEXT,
    CliResult,
    ThemeCli,
    default_cli,
    format_table,
    parse_options,
    run_cli,
)
from redscribe.v6.theme.service import BUILTIN_DARK_ID, BUILTIN_LIGHT_ID


@pytest.fixture
def cli() -> ThemeCli:
    return ThemeCli()


class TestParsing:
    def test_parse_options(self) -> None:
        positionals, options = parse_options(["#3366ff", "--mode", "light", "--flag"])
        assert positionals == ["#3366ff"]
        assert options == {"mode": "light", "flag": "true"}

    def test_parse_options_rejects_empty(self) -> None:
        with pytest.raises(ValueError, match="Empty option name"):
            parse_options(["--"])

    def test_format_table(self) -> None:
        text = format_table(("id", "name"), (("a", "Alpha"), ("bbb", "B")))
        lines = text.splitlines()
        assert lines[0].startswith("id")
        assert set(lines[1]) == {"-", " "}
        assert "bbb" in lines[3]

    def test_cli_result(self) -> None:
        result = CliResult(command="x", ok=True, text="y", data={"a": 1})
        payload = result.as_dict()
        assert payload == {"command": "x", "ok": True, "text": "y", "data": {"a": 1}}


class TestCommands:
    def test_commands_are_registered(self, cli: ThemeCli) -> None:
        assert cli.commands() == CLI_COMMANDS

    def test_default_cli(self) -> None:
        assert default_cli().run(["health"]).ok

    def test_help(self, cli: ThemeCli) -> None:
        result = cli.run([])
        assert result.ok
        assert result.text == HELP_TEXT
        assert cli.run(["help"]).text == HELP_TEXT

    def test_unknown(self, cli: ThemeCli) -> None:
        result = cli.run(["bogus"])
        assert not result.ok
        assert "Unknown command: bogus" in result.text

    def test_themes(self, cli: ThemeCli) -> None:
        result = cli.run(["themes"])
        assert result.ok
        assert "redscribe-light" in result.text
        assert result.text.splitlines()[0].startswith("id")

    def test_show(self, cli: ThemeCli) -> None:
        result = cli.run(["show", BUILTIN_DARK_ID])
        assert result.ok
        assert result.data["id"] == BUILTIN_DARK_ID
        assert not cli.run(["show"]).ok
        assert not cli.run(["show", "nope"]).ok

    def test_derive(self, cli: ThemeCli) -> None:
        result = cli.run(["derive", "#aa00ff", "--mode", "dark", "--name", "Brand"])
        assert result.ok
        assert result.data["id"] == "theme-dark-aa00ff"
        assert result.data["name"] == "Brand"
        assert not cli.run(["derive"]).ok
        assert not cli.run(["derive", "nope"]).ok

    def test_contrast(self, cli: ThemeCli) -> None:
        result = cli.run(["contrast"])
        assert result.ok
        assert result.data["passed"] is True
        assert cli.run(["contrast", BUILTIN_DARK_ID]).ok

    def test_css(self, cli: ThemeCli) -> None:
        result = cli.run(["css", BUILTIN_DARK_ID, "--selector", "#app"])
        assert result.ok
        assert "#app {" in result.text
        assert "--rs-color-background:" in result.text
        assert not cli.run(["css", "nope"]).ok

    def test_manifest(self, cli: ThemeCli) -> None:
        result = cli.run(["manifest", BUILTIN_LIGHT_ID])
        assert result.ok
        manifest = result.data["manifest"]
        assert isinstance(manifest, dict)
        assert manifest["id"] == BUILTIN_LIGHT_ID

    def test_diff(self, cli: ThemeCli) -> None:
        result = cli.run(["diff", BUILTIN_LIGHT_ID, BUILTIN_DARK_ID])
        assert result.ok
        assert result.text.startswith("+0 -0 ~")
        assert "changed" in result.text
        assert not cli.run(["diff", BUILTIN_LIGHT_ID]).ok
        assert not cli.run(["diff", BUILTIN_LIGHT_ID, "nope"]).ok

    def test_density(self, cli: ThemeCli) -> None:
        result = cli.run(["density", "compact"])
        assert result.ok
        assert '"row_height":28' in result.text
        assert not cli.run(["density"]).ok
        assert not cli.run(["density", "tiny"]).ok

    def test_motion(self, cli: ThemeCli) -> None:
        resolved = cli.run(["motion"])
        assert resolved.ok
        assert '"policy":"full"' in resolved.text
        changed = cli.run(["motion", "off"])
        assert changed.ok
        assert '"policy":"off"' in changed.text
        assert not cli.run(["motion", "hyper"]).ok

    def test_health(self, cli: ThemeCli) -> None:
        result = cli.run(["health"])
        assert result.ok
        assert "active: redscribe-light" in result.text
        assert "themes: 3" in result.text

    def test_run_cli(self) -> None:
        result = run_cli(["health"])
        assert result.ok
        assert result.command == "health"
