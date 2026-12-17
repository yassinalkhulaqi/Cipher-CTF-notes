"""Tests for the accessibility command line renderer."""

from __future__ import annotations

import json

from redscribe.v6.a11y.cli import CLI_COMMANDS, A11yCli, CliResult, default_cli, shortcut_table_text


class TestCli:
    def test_help(self) -> None:
        cli = default_cli()
        result = cli.run(["help"])
        assert result.ok
        assert result.exit_code == 0
        assert "audit" in result.output
        assert cli.run([]).output == result.output
        assert cli.run(["--help"]).output == result.output

    def test_audit_text(self) -> None:
        result = A11yCli().run(["audit"])
        assert result.ok
        assert result.output.startswith("score ")
        assert "errors " in result.output
        assert "fix:" in result.output

    def test_audit_json(self) -> None:
        result = A11yCli().run(["audit", "--json"])
        assert result.ok
        payload = json.loads(result.output)
        assert payload["passed"] is False
        assert payload["issues"]

    def test_contrast(self) -> None:
        result = A11yCli().run(["contrast", "#000000", "#ffffff"])
        assert result.ok
        assert "21.00:1" in result.output
        assert "AAA" in result.output
        json_result = A11yCli().run(["contrast", "#000000", "#ffffff", "--json"])
        assert json.loads(json_result.output)["ratio"] == 21.0

    def test_contrast_usage(self) -> None:
        result = A11yCli().run(["contrast", "#000000"])
        assert result.exit_code == 2
        assert "usage" in result.output

    def test_locales(self) -> None:
        result = A11yCli().run(["locales"])
        assert result.ok
        assert "active: en" in result.output
        assert "العربية" in result.output

    def test_modes(self) -> None:
        result = A11yCli().run(["modes"])
        assert result.ok
        assert "active: standard" in result.output
        assert "dyslexia" in result.output

    def test_translate(self) -> None:
        result = A11yCli().run(["translate", "audit.issues", "--count", "2"])
        assert result.ok
        assert result.output.startswith("2 issues")
        arabic = A11yCli().run(["translate", "audit.issues", "--locale", "ar", "--count", "2"])
        assert arabic.ok
        assert "مشكلتان" in arabic.output
        invalid = A11yCli().run(["translate", "audit.issues", "--count", "many"])
        assert invalid.exit_code == 2

    def test_keys_and_conflicts(self) -> None:
        keys = A11yCli().run(["keys"])
        assert keys.ok
        assert "Open command palette" in keys.output
        conflicts = A11yCli().run(["conflicts"])
        assert conflicts.ok
        assert conflicts.output == "no conflicts"

    def test_rules(self) -> None:
        result = A11yCli().run(["rules"])
        assert result.ok
        assert "a11y.name.missing" in result.output
        assert result.output.splitlines()[0].startswith("a11y.contrast.fail")

    def test_unknown_command(self) -> None:
        result = A11yCli().run(["warp"])
        assert result.exit_code == 2
        assert "Unknown command: warp" in result.output
        assert "RedScribe a11y" in result.output

    def test_error_reply(self) -> None:
        result = A11yCli().run(["translate", "x", "--locale", "zz"])
        assert result.exit_code == 1
        assert "No catalog" in result.output

    def test_result_model(self) -> None:
        result = CliResult(0, "ok")
        assert result.ok
        assert not CliResult(1, "bad").ok

    def test_commands_constant(self) -> None:
        assert "audit" in CLI_COMMANDS
        assert "help" in CLI_COMMANDS

    def test_shortcut_table(self) -> None:
        from redscribe.v6.a11y.api import default_api

        table = shortcut_table_text(default_api())
        assert "command.palette" in table
        assert "Ctrl+K" in table
