"""Tests for the pure command-line front end."""

from __future__ import annotations

import pytest

from redscribe.v6.automation_cli.cli import (
    CliOutput,
    render_result,
    render_results,
    run_cli,
    run_script_text,
)
from redscribe.v6.automation_cli.service import create_service


def service() -> object:
    return create_service()


class TestRunCli:
    def test_help(self) -> None:
        output = run_cli([], service())  # type: ignore[arg-type]
        assert output.ok
        assert "automation command reference" in output.stdout

    def test_help_topic(self) -> None:
        output = run_cli(["help", "note.create"], service())  # type: ignore[arg-type]
        assert "Usage: redscribe note.create" in output.stdout

    def test_h_flag(self) -> None:
        output = run_cli(["-h"], service())  # type: ignore[arg-type]
        assert output.ok

    def test_complete(self) -> None:
        output = run_cli(["complete", "exp"], service())  # type: ignore[arg-type]
        assert "export" in output.stdout

    def test_dispatch_dry_run(self) -> None:
        output = run_cli(["note.create", "Hello"], service())  # type: ignore[arg-type]
        assert output.ok
        assert "[ok] note.create" in output.stdout
        assert "note-0003" in output.stdout

    def test_dispatch_apply(self) -> None:
        client = create_service()
        run_cli(["note.create", "Hello"], client, dry_run=False)
        assert client.context.note("note-0003") is not None

    def test_dispatch_failure(self) -> None:
        output = run_cli(["note.show", "note-9999"], service())  # type: ignore[arg-type]
        assert not output.ok
        assert output.exit_code == 1
        assert "resource_not_found" in output.stdout

    def test_parse_failure(self) -> None:
        output = run_cli(["ghost"], service())  # type: ignore[arg-type]
        assert output.exit_code == 1
        assert "unknown_command" in output.stdout

    def test_invalid_argv(self) -> None:
        with pytest.raises(ValueError, match="sequence"):
            run_cli("note.list", service())  # type: ignore[arg-type]

    def test_list_payload(self) -> None:
        output = run_cli(["note.list"], service())  # type: ignore[arg-type]
        assert "Kickoff" in output.stdout

    def test_export_payload(self) -> None:
        output = run_cli(["export", "--format", "json"], service())  # type: ignore[arg-type]
        assert output.stdout.startswith("[")

    def test_empty_list_payload(self) -> None:
        client = create_service()
        client.context = client.context.clone()
        output = run_cli(["note.list", "--tag", "ghost"], client)
        assert "(0 items)" in output.stdout


class TestScript:
    def test_script(self) -> None:
        output = run_script_text("note.create A\nnote.create B", service())  # type: ignore[arg-type]
        assert output.ok
        assert len(output.results) == 2
        assert "[ok] note.create" in output.stdout

    def test_script_failure(self) -> None:
        output = run_script_text("note.create A\nghost", service())  # type: ignore[arg-type]
        assert not output.ok
        assert output.exit_code == 1


class TestRendering:
    def test_output_dict(self) -> None:
        output = CliOutput(stdout="text", exit_code=0)
        assert output.as_dict() == {
            "stdout": "text",
            "exit_code": 0,
            "ok": True,
            "results": [],
        }

    def test_render_result_with_issues(self) -> None:
        client = create_service()
        result = client.dispatch("note.show note-9999")
        text = render_result(result)
        assert "resource_not_found" in text
        assert "note.show" in text

    def test_render_results(self) -> None:
        client = create_service()
        results = client.run_script("note.list; note.create T")
        text = render_results(results)
        assert text.count("[ok]") == 2
