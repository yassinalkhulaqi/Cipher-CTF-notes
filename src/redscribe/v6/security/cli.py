"""A small command-line facade over the security service.

The CLI is intentionally read-mostly: commands that need secrets read them from
standard input, never from ``argv`` (arguments leak through shell history and
process listings). Output is plain text or canonical JSON, one line per result.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from dataclasses import dataclass, field

from redscribe.v6.security.errors import SecurityError
from redscribe.v6.security.service import SecurityService
from redscribe.v6.security.types import PrivacyMode

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2

HELP_LINES: tuple[str, ...] = (
    "usage: security <command> [arguments]",
    "",
    "commands:",
    "  posture                 show the privacy posture",
    "  describe                describe policy, rules and stores",
    "  mode                    print the active privacy mode",
    "  mode set <mode>         change mode (normal|redacted|locked)",
    "  mode unlock             leave locked mode using a proof from stdin",
    "  scan [path]             scan a file, or stdin, for secrets",
    "  redact [path]           redact a file, or stdin, and print the result",
    "  audit [limit]           print recent audit entries as JSON",
    "  integrity               verify stores and the audit chain",
    "  secrets                 list sealed record metadata",
    "  recovery                list recovery code metadata",
    "  help                    print this help",
    "",
    "Secrets (passphrases, recovery codes, text to scan) are read from stdin.",
)


@dataclass(frozen=True, slots=True)
class CliResult:
    """The outcome of one CLI invocation."""

    exit_code: int
    lines: tuple[str, ...] = ()
    error: str = ""

    @property
    def ok(self) -> bool:
        """Return whether the command succeeded."""
        return self.exit_code == EXIT_OK

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "exit_code": self.exit_code,
            "lines": list(self.lines),
            "error": self.error,
        }


def render_help() -> str:
    """Render the help text."""
    return "\n".join(HELP_LINES)


def _read_text(path: str | None, stdin: str) -> str:
    """Read text from a path or the provided stdin substitute."""
    if path is None or path == "-":
        return stdin
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _parse_limit(raw: str | None, default: int = 20) -> int:
    """Parse a bounded integer argument."""
    if raw is None:
        return default
    if not raw.isdigit():
        raise ValueError(f"Expected a positive integer, got: {raw}")
    value = int(raw)
    if not 1 <= value <= 500:
        raise ValueError("Limit must be between 1 and 500")
    return value


@dataclass(slots=True)
class SecurityCli:
    """Dispatch argv commands against a security service."""

    service: SecurityService
    stdin: str = ""
    output: list[str] = field(default_factory=list)

    def run(self, argv: Sequence[str]) -> CliResult:
        """Execute one command and capture its output lines."""
        self.output = []
        arguments = list(argv)
        try:
            exit_code = self._dispatch(arguments)
        except (ValueError, SecurityError, OSError) as error:
            return CliResult(
                exit_code=EXIT_FAILED,
                lines=tuple(self.output),
                error=f"{type(error).__name__}: {error}",
            )
        return CliResult(exit_code=exit_code, lines=tuple(self.output))

    def _dispatch(self, argv: list[str]) -> int:
        """Route the command, returning an exit code."""
        if not argv or argv[0] in {"help", "-h", "--help"}:
            self.output.extend(HELP_LINES)
            return EXIT_OK
        command, *rest = argv
        if command == "posture":
            posture = self.service.posture()
            self.output.append(
                f"mode={posture.mode.value} locked={posture.locked} "
                f"slots={posture.slots} records={posture.records} "
                f"recovery={posture.recovery_available}/{posture.recovery_issued} "
                f"audit={posture.audit_events}"
            )
            return EXIT_OK
        if command == "describe":
            self.output.append(self.service.mode.value)
            self.output.append("capabilities: " + ", ".join(self.service.capabilities()))
            self.output.append("rules: " + ", ".join(rule.id for rule in self.service.rules))
            return EXIT_OK
        if command == "mode":
            return self._mode(rest)
        if command == "scan":
            text = _read_text(rest[0] if rest else None, self.stdin)
            scan_result = self.service.scan_text(text)
            self.output.append(
                f"findings={scan_result.summary.total} highest={scan_result.summary.highest.value}"
            )
            for finding in scan_result.findings:
                self.output.append(
                    f"  line {finding.line}: {finding.rule_id} "
                    f"({finding.kind.value}/{finding.confidence.value}) {finding.preview}"
                )
            self.output.append(f"preview: {scan_result.redacted_preview}")
            return EXIT_OK
        if command == "redact":
            text = _read_text(rest[0] if rest else None, self.stdin)
            redaction = self.service.redact_text(text)
            self.output.append(redaction.text)
            self.output.append(f"replacements={redaction.replacements}")
            return EXIT_OK
        if command == "audit":
            limit = _parse_limit(rest[0] if rest else None)
            entries = self.service.audit_entries(limit=limit)
            for entry in entries:
                self.output.append(
                    f"{entry.sequence:04d} {entry.kind.value} "
                    f"{entry.subject or '-'} {entry.fingerprint}"
                )
            return EXIT_OK
        if command == "integrity":
            report = self.service.verify_integrity()
            self.output.append("ok" if report.ok else f"issues={len(report.issues)}")
            for issue in report.issues:
                self.output.append(f"  {issue.code}: {issue.message}")
            return EXIT_OK if report.ok else EXIT_FAILED
        if command == "secrets":
            for record_summary in self.service.records():
                self.output.append(
                    f"{record_summary.id} {record_summary.name} "
                    f"rev={record_summary.revision} size={record_summary.size_bytes}"
                )
            return EXIT_OK
        if command == "recovery":
            for recovery_summary in self.service.recovery_records():
                state = "used" if recovery_summary.consumed else "available"
                self.output.append(
                    f"{recovery_summary.id} {state} hint={recovery_summary.digest_hint}"
                )
            return EXIT_OK
        self.output.append(f"unknown command: {command}")
        self.output.append(render_help())
        return EXIT_USAGE

    def _mode(self, rest: list[str]) -> int:
        """Handle the ``mode`` subcommands."""
        if not rest or rest[0] == "get":
            state = self.service.state
            self.output.append(state.mode.value)
            return EXIT_OK
        action = rest[0]
        if action == "set":
            if len(rest) < 2:
                self.output.append("mode set requires a mode")
                return EXIT_USAGE
            proof = self.stdin.strip() if self.stdin.strip() else None
            state = self.service.set_mode(
                PrivacyMode.parse(rest[1]),
                reason="cli",
                proof=proof,
            )
            self.output.append(state.mode.value)
            return EXIT_OK
        if action == "unlock":
            proof = self.stdin.strip()
            if not proof:
                self.output.append("unlock reads a passphrase or recovery code from stdin")
                return EXIT_USAGE
            state = self.service.set_mode(PrivacyMode.NORMAL, reason="cli unlock", proof=proof)
            self.output.append(state.mode.value)
            return EXIT_OK
        self.output.append(f"unknown mode action: {action}")
        return EXIT_USAGE


def run_cli(
    argv: Sequence[str],
    *,
    service: SecurityService | None = None,
    stdin: str = "",
) -> CliResult:
    """Run the CLI against a service, defaulting to a fresh one."""
    active = SecurityService() if service is None else service
    return SecurityCli(service=active, stdin=stdin).run(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point used by ``python -m`` and tests."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    stdin = "" if sys.stdin.isatty() else sys.stdin.read()
    result = run_cli(arguments, stdin=stdin)
    for line in result.lines:
        sys.stdout.write(f"{line}\n")
    if result.error:
        sys.stderr.write(f"{result.error}\n")
    return result.exit_code


if __name__ == "__main__":  # pragma: no cover - module entry
    raise SystemExit(main())
