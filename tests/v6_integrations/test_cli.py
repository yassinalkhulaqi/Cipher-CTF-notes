"""Tests for the integrations CLI renderer."""

from __future__ import annotations

from redscribe.v6.integrations.cli import (
    USAGE,
    CliOutcome,
    CliRunner,
    render_outcome,
    run_cli,
)
from redscribe.v6.integrations.service import IntegrationService, build_example_service


def runner() -> CliRunner:
    return CliRunner(IntegrationService())


class TestParsing:
    def test_help_when_empty(self) -> None:
        outcome = runner().run([])
        assert outcome.command == "help"
        assert outcome.lines == USAGE
        assert outcome.ok

    def test_explicit_help(self) -> None:
        assert runner().run(["--help"]).command == "help"

    def test_unknown_command(self) -> None:
        outcome = runner().run(["teleport"])
        assert outcome.code == 2
        assert outcome.lines[0] == "Unknown command: teleport"

    def test_outcome_payload(self) -> None:
        outcome = CliOutcome("list", lines=("one",))
        assert outcome.ok
        assert outcome.as_dict()["lines"] == ["one"]
        failed = CliOutcome("list", code=1)
        assert not failed.ok

    def test_render_outcome(self) -> None:
        assert render_outcome(CliOutcome("x", lines=("a", "b"))) == "a\nb"
        assert render_outcome(CliOutcome("x")) == ""


class TestCommands:
    def test_list_empty(self) -> None:
        outcome = runner().run(["list"])
        assert outcome.code == 0
        assert outcome.lines == ("No adapters installed",)

    def test_install_and_list(self) -> None:
        cli = runner()
        installed = cli.run(["install", "markdown-exporter"])
        assert installed.code == 0
        assert "Installed markdown-exporter" in installed.lines[0]
        listed = cli.run(["list"])
        assert len(listed.lines) == 1
        assert listed.payload["count"] == 1

    def test_install_unknown(self) -> None:
        assert runner().run(["install", "ghost"]).code == 1

    def test_install_requires_argument(self) -> None:
        assert runner().run(["install"]).code == 2

    def test_install_duplicate(self) -> None:
        cli = runner()
        cli.run(["install", "markdown-exporter"])
        duplicate = cli.run(["install", "markdown-exporter"])
        assert duplicate.code == 1
        assert "already installed" in duplicate.lines[0]

    def test_show(self) -> None:
        cli = runner()
        cli.run(["install", "markdown-exporter"])
        outcome = cli.run(["show", "markdown-exporter"])
        assert outcome.code == 0
        assert any(line.startswith("requested:") for line in outcome.lines)
        assert outcome.payload["broker"] is not None

    def test_show_unknown(self) -> None:
        assert runner().run(["show", "ghost"]).code == 1
        assert runner().run(["show"]).code == 2

    def test_enable_disable(self) -> None:
        cli = runner()
        cli.run(["install", "markdown-exporter"])
        disabled = cli.run(["disable", "markdown-exporter"])
        assert disabled.code == 0
        assert disabled.payload["enabled"] is False
        enabled = cli.run(["enable", "markdown-exporter"])
        assert enabled.payload["enabled"] is True
        assert enabled.payload["revision"] == 3

    def test_toggle_unknown(self) -> None:
        assert runner().run(["enable", "ghost"]).code == 1
        assert runner().run(["disable"]).code == 2

    def test_consent_and_invoke(self) -> None:
        cli = runner()
        cli.run(["install", "markdown-exporter"])
        consented = cli.run(["consent", "markdown-exporter", "read", "export"])
        assert consented.code == 0
        assert consented.lines[0].startswith("consent-000001 granted")
        invoked = cli.run(["invoke", "markdown-exporter", "export", '{"title": "Hello"}'])
        assert invoked.code == 0
        assert "markdown-exporter:export ok" in invoked.lines[0]

    def test_consent_unknown(self) -> None:
        assert runner().run(["consent", "ghost", "read"]).code == 1
        assert runner().run(["consent", "x"]).code == 2

    def test_invoke_errors(self) -> None:
        cli = runner()
        cli.run(["install", "markdown-exporter"])
        denied = cli.run(["invoke", "markdown-exporter", "export", '{"title": "x"}'])
        assert denied.code == 1
        assert denied.payload["status"] == "denied"
        bad_json = cli.run(["invoke", "markdown-exporter", "export", "{"])
        assert bad_json.code == 2
        not_object = cli.run(["invoke", "markdown-exporter", "export", "[1]"])
        assert not_object.code == 2
        missing = cli.run(["invoke", "markdown-exporter"])
        assert missing.code == 2

    def test_revoke(self) -> None:
        cli = runner()
        cli.run(["install", "markdown-exporter"])
        cli.run(["consent", "markdown-exporter", "read"])
        revoked = cli.run(["revoke", "markdown-exporter", "read"])
        assert revoked.payload["revoked"] is True
        again = cli.run(["revoke", "markdown-exporter", "read"])
        assert again.payload["revoked"] is False
        assert cli.run(["revoke", "markdown-exporter"]).code == 2

    def test_audit(self) -> None:
        cli = runner()
        cli.run(["install", "markdown-exporter"])
        outcome = cli.run(["audit"])
        assert outcome.code == 0
        assert outcome.payload["count"] == 1
        filtered = cli.run(["audit", "markdown-exporter"])
        assert filtered.payload["count"] == 1
        empty = runner().run(["audit"])
        assert empty.lines == ("No audit entries",)

    def test_health(self) -> None:
        healthy = runner().run(["health"])
        assert healthy.code == 0
        assert healthy.payload["status"] == "ok"
        degraded = run_cli(IntegrationService(), ["health"])
        assert degraded.code == 0

    def test_validate(self) -> None:
        assert runner().run(["validate"]).code == 0
        assert runner().run(["validate"]).lines == ("Validation passed",)

    def test_snapshot(self) -> None:
        outcome = runner().run(["snapshot"])
        assert outcome.code == 0
        assert outcome.lines == ("Snapshot exported",)
        assert outcome.payload["version"] == "1"

    def test_full_example_service(self) -> None:
        service = build_example_service()
        outcome = CliRunner(service).run(["list"])
        assert len(outcome.lines) == 3
