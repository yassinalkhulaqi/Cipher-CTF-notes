from __future__ import annotations

from pathlib import Path

from redscribe.v6.vault.cli import CliRunner, format_table, parse_argv, render_help


def test_parse_and_help() -> None:
    args = parse_argv(["list"])
    assert args.command == "list"
    assert "commands" in render_help()
    assert format_table([], ["a"]) == "(empty)"


def test_cli_put_get_list_stats_verify_snapshot(tmp_path: Path) -> None:
    runner = CliRunner(str(tmp_path / "vault"))
    res = runner.run(
        ["put", "--kind", "note", "--value", "n1", "--title", "T", "--body", "B", "--tick", "1"]
    )
    assert res.exit_code == 0
    res = runner.run(["get", "note:n1"])
    assert res.exit_code == 0
    res = runner.run(["list"])
    assert res.exit_code == 0
    assert "note:n1" in res.stdout
    res = runner.run(["stats"])
    assert res.exit_code == 0
    res = runner.run(["verify"])
    assert res.exit_code == 0
    res = runner.run(["snapshot", "create", "s1", "--tick", "2"])
    assert res.exit_code == 0
    res = runner.run(["snapshot", "list"])
    assert res.exit_code == 0
    res = runner.run(["delete", "note:n1", "--tick", "3"])
    assert res.exit_code == 0
