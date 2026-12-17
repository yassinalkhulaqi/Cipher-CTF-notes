"""Tests for the security command-line facade."""

from __future__ import annotations

from redscribe.v6.security.cli import (
    EXIT_FAILED,
    EXIT_OK,
    EXIT_USAGE,
    SecurityCli,
    render_help,
    run_cli,
)
from redscribe.v6.security.crypto import DeterministicByteSource
from redscribe.v6.security.service import SecurityService
from redscribe.v6.security.types import PrivacyMode

PASSPHRASE = "correct horse battery staple!"
AWS_KEY = "AKIAIOSFODNN7EXAMPLE"


def make_service() -> SecurityService:
    return SecurityService(
        byte_source=DeterministicByteSource(seed=b"cli"),
        iterations=10_000,
    )


class TestCli:
    def test_help(self) -> None:
        result = run_cli(["help"])
        assert result.ok
        assert "usage: security" in result.lines[0]
        assert any("posture" in line for line in result.lines)

    def test_no_arguments_shows_help(self) -> None:
        assert run_cli([]).ok
        assert "usage: security" in run_cli([]).lines[0]

    def test_posture(self) -> None:
        result = run_cli(["posture"])
        assert result.ok
        assert result.lines[0].startswith("mode=normal")
        assert "records=0" in result.lines[0]

    def test_describe(self) -> None:
        result = run_cli(["describe"])
        assert result.ok
        assert result.lines[0] == "normal"
        assert any(line.startswith("capabilities:") for line in result.lines)
        assert any(line.startswith("rules:") for line in result.lines)

    def test_mode_get_and_set(self) -> None:
        service = make_service()
        cli = SecurityCli(service=service)
        assert cli.run(["mode"]).lines == ("normal",)
        assert cli.run(["mode", "get"]).lines == ("normal",)
        locked = cli.run(["mode", "set", "locked"])
        assert locked.ok
        assert locked.lines == ("locked",)
        assert service.mode is PrivacyMode.LOCKED

    def test_mode_unlock_reads_stdin(self) -> None:
        service = make_service()
        service.create_keyring(PASSPHRASE)
        service.set_mode(PrivacyMode.LOCKED)
        cli = SecurityCli(service=service, stdin=PASSPHRASE)
        result = cli.run(["mode", "unlock"])
        assert result.ok
        assert service.mode is PrivacyMode.NORMAL

    def test_mode_unlock_requires_stdin(self) -> None:
        service = make_service()
        service.set_mode(PrivacyMode.LOCKED)
        result = SecurityCli(service=service).run(["mode", "unlock"])
        assert result.exit_code == EXIT_USAGE

    def test_mode_set_requires_argument(self) -> None:
        assert run_cli(["mode", "set"]).exit_code == EXIT_USAGE

    def test_mode_unknown_action(self) -> None:
        assert run_cli(["mode", "explode"]).exit_code == EXIT_USAGE

    def test_scan(self) -> None:
        text = f"aws {AWS_KEY} and password=hunter2hunter2"
        result = run_cli(["scan"], stdin=text)
        assert result.ok
        assert result.lines[0].startswith("findings=")
        assert any("aws.access_key" in line for line in result.lines)
        assert AWS_KEY not in "\n".join(result.lines)

    def test_scan_clean(self) -> None:
        result = run_cli(["scan"], stdin="just prose")
        assert result.ok
        assert result.lines[0] == "findings=0 highest=low"

    def test_redact(self) -> None:
        result = run_cli(["redact"], stdin="password=hunter2hunter2")
        assert result.ok
        assert "hunter2hunter2" not in result.lines[0]
        assert result.lines[1] == "replacements=1"

    def test_audit(self) -> None:
        service = make_service()
        service.create_keyring(PASSPHRASE)
        result = SecurityCli(service=service).run(["audit", "5"])
        assert result.ok
        assert any("keyring.created" in line for line in result.lines)

    def test_audit_rejects_bad_limit(self) -> None:
        result = run_cli(["audit", "many"])
        assert result.exit_code == EXIT_FAILED
        assert "Expected a positive integer" in result.error

    def test_integrity(self) -> None:
        service = make_service()
        service.create_keyring(PASSPHRASE)
        result = SecurityCli(service=service).run(["integrity"])
        assert result.ok
        assert result.lines[0] == "ok"

    def test_secrets_and_recovery(self) -> None:
        service = make_service()
        service.create_keyring(PASSPHRASE)
        service.seal_secret(PASSPHRASE, "api-key", AWS_KEY)
        service.issue_recovery_codes(1)
        cli = SecurityCli(service=service)
        secrets = cli.run(["secrets"])
        assert secrets.ok
        assert "api-key" in secrets.lines[0]
        recovery = cli.run(["recovery"])
        assert recovery.ok
        assert "available" in recovery.lines[0]
        assert "hint=" in recovery.lines[0]

    def test_unknown_command(self) -> None:
        result = run_cli(["frobnicate"])
        assert result.exit_code == EXIT_USAGE
        assert result.lines[0] == "unknown command: frobnicate"

    def test_help_renderer_matches_lines(self) -> None:
        assert render_help() == "\n".join(run_cli(["help"]).lines)

    def test_result_dict_and_ok(self) -> None:
        result = run_cli(["posture"])
        assert result.ok
        assert result.as_dict()["exit_code"] == EXIT_OK
        failure = run_cli(["audit", "nope"])
        assert not failure.ok
        assert failure.as_dict()["exit_code"] == EXIT_FAILED
