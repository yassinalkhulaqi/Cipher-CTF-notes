"""Dependency-free security posture audit for the RedScribe repository.

The audit combines six checks into one typed report:

``workflow.permissions``
    Every GitHub workflow declares a top-level ``permissions:`` block.
``workflow.write-all``
    ``permissions: write-all`` is flagged; declare only the scopes needed.
``workflow.action-pin``
    Actions referenced by a full commit SHA pass; tags and mutable refs warn.
``python.dangerous-sink``
    ``eval``/``exec``, ``os.system``, ``pickle.loads``, ``subprocess`` with
    ``shell=True`` and ``yaml.load`` without ``SafeLoader`` in Python sources.
``policy.security-md`` / ``policy.supported-versions``
    ``SECURITY.md`` exists and documents which versions are supported.
``secret.*``
    AWS access key ids, GitHub tokens, and PEM private key blocks in tracked
    text files.

Sanctioned uses are suppressed through two documented allowlists,
``ALLOWED_SINKS`` and ``ALLOWED_SECRETS``: each entry carries a reason and a
path glob, so an exception is always narrow and reviewable. Placeholder values
that ship with the repository's own tests and docs live in ``ALLOWED_SECRETS``
with the reason spelled out.

Usage::

    python scripts/security_audit.py            # human table
    python scripts/security_audit.py --json     # machine-readable report
    python scripts/security_audit.py --root /path/to/tree

The exit code is 1 only when at least one HIGH finding is reported, so warnings
never break a local run or CI by themselves.
"""

from __future__ import annotations

import argparse
import ast
import fnmatch
import json
import os
import re
import subprocess
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

SEVERITY_HIGH = "HIGH"
SEVERITY_MEDIUM = "MEDIUM"
SEVERITY_LOW = "LOW"
SEVERITIES: tuple[str, ...] = (SEVERITY_HIGH, SEVERITY_MEDIUM, SEVERITY_LOW)


@dataclass(frozen=True, slots=True)
class Finding:
    """One issue discovered by a check."""

    rule: str
    severity: str
    path: str
    line: int
    message: str

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "rule": self.rule,
            "severity": self.severity,
            "path": self.path,
            "line": self.line,
            "message": self.message,
        }


@dataclass(frozen=True, slots=True)
class Report:
    """Aggregated audit result for one directory tree."""

    root: str
    findings: tuple[Finding, ...] = ()
    files_scanned: int = 0

    def counts(self) -> dict[str, int]:
        """Return the number of findings per severity, including zero counts."""
        counts = dict.fromkeys(SEVERITIES, 0)
        for finding in self.findings:
            counts[finding.severity] += 1
        return counts

    @property
    def ok(self) -> bool:
        """Return whether no HIGH finding exists."""
        return self.counts()[SEVERITY_HIGH] == 0

    @property
    def exit_code(self) -> int:
        """Return the process exit code for this report."""
        return 0 if self.ok else 1

    def sorted_findings(self) -> tuple[Finding, ...]:
        """Return findings ordered by severity, path, line, and rule."""
        rank = {severity: index for index, severity in enumerate(SEVERITIES)}
        return tuple(
            sorted(
                self.findings,
                key=lambda item: (rank[item.severity], item.path, item.line, item.rule),
            )
        )

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "root": self.root,
            "ok": self.ok,
            "summary": self.counts(),
            "files_scanned": self.files_scanned,
            "findings": [finding.as_dict() for finding in self.sorted_findings()],
        }


@dataclass(frozen=True, slots=True)
class SinkAllowance:
    """A sanctioned dangerous-sink use.

    ``path`` is an fnmatch glob matched against the POSIX relative path and
    ``symbol`` is the dotted call name (for example ``subprocess.run``). The
    reason is mandatory documentation for reviewers.
    """

    path: str
    symbol: str
    reason: str


@dataclass(frozen=True, slots=True)
class SecretAllowance:
    """A known placeholder that must not be reported as a leaked secret.

    ``value_prefix`` is compared with ``startswith`` so a placeholder family
    can be covered by one entry; ``path`` narrows the exception to a glob.
    """

    rule: str
    value_prefix: str
    reason: str
    path: str = "*"


# Sanctioned dangerous-sink uses in this repository. Keep this empty unless a
# use is genuinely required and reviewed; add ``SinkAllowance(path, symbol,
# reason)`` entries rather than weakening a rule.
ALLOWED_SINKS: tuple[SinkAllowance, ...] = ()

# Placeholder credentials that already ship in tracked test fixtures and docs.
# Real credentials never belong here.
ALLOWED_SECRETS: tuple[SecretAllowance, ...] = (
    SecretAllowance(
        rule="secret.aws-access-key",
        value_prefix="AKIAIOSFODNN7EXAMPLE",
        reason="AWS documentation example key used by docs and tests",
    ),
    SecretAllowance(
        rule="secret.aws-access-key",
        value_prefix="AKIA1234567890ABCDEF",
        reason="sequential placeholder in tests/v2_security/test_secrets.py",
    ),
    SecretAllowance(
        rule="secret.aws-access-key",
        value_prefix="AKIAABCDEFGHIJKLMNO",
        reason="sequential placeholder in tests/v2_security/test_secrets.py",
    ),
    SecretAllowance(
        rule="secret.github-token",
        value_prefix="ghp_abcdefghijklmnopqrstuvwxyz",
        reason="alphabetic placeholder used by secret-scanning tests",
    ),
    SecretAllowance(
        rule="secret.pem-private-key",
        value_prefix="-----BEGIN ",
        path="tests/v2_security/test_secrets.py",
        reason="synthetic key block in the private-key detection test",
    ),
)


WORKFLOW_SUFFIXES: tuple[str, ...] = (".yml", ".yaml")
PERMISSIONS_RE = re.compile(r"^permissions\s*:")
WRITE_ALL_RE = re.compile(r"^permissions\s*:\s*[\"']?write-all[\"']?\s*(?:#.*)?$")
USES_RE = re.compile(r"^\s*(?:-\s*)?uses\s*:\s*[\"']?([^\"'\s#]+)")
SHA_RE = re.compile(r"[0-9a-f]{40}")
VERSION_TAG_RE = re.compile(r"v?\d+(?:\.\d+)*")

# Small table of actions the workflows in this repository rely on. It only
# feeds human-readable messages; unknown actions are still checked for pinning.
KNOWN_ACTIONS: dict[str, str] = {
    "actions/checkout": "check out the repository",
    "actions/setup-python": "install a Python toolchain",
    "actions/setup-node": "install a Node.js toolchain",
    "actions/cache": "cache dependencies between runs",
    "actions/upload-artifact": "upload build artifacts",
    "actions/download-artifact": "download build artifacts",
    "github/codeql-action/init": "initialize CodeQL",
    "github/codeql-action/analyze": "run CodeQL analysis",
    "github/codeql-action/upload-sarif": "upload SARIF results",
    "actions/dependency-review-action": "review dependency changes in a pull request",
}

DANGEROUS_CALLS: dict[str, str] = {
    "eval": "eval() executes arbitrary code",
    "exec": "exec() executes arbitrary code",
    "os.system": "os.system() runs a command through the shell",
    "pickle.loads": "pickle.loads() builds objects from untrusted bytes",
}
SUBPROCESS_CALLS: frozenset[str] = frozenset(
    {
        "subprocess.run",
        "subprocess.call",
        "subprocess.Popen",
        "subprocess.check_call",
        "subprocess.check_output",
    }
)

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("secret.aws-access-key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    (
        "secret.github-token",
        re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{50,})\b"),
    ),
    (
        "secret.pem-private-key",
        re.compile(
            r"-----BEGIN [A-Z ]*PRIVATE KEY-----"
            r"[\s\S]{0,8192}?"
            r"-----END [A-Z ]*PRIVATE KEY-----"
        ),
    ),
)

SUPPORTED_VERSIONS_RE = re.compile(r"(?im)^#{1,6}\s.*supported versions")

EXCLUDED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".mypy_cache",
        ".nox",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".venv",
        "__pycache__",
        "build",
        "dist",
        "env",
        "node_modules",
        "site-packages",
        "venv",
    }
)

BINARY_SUFFIXES: frozenset[str] = frozenset(
    {
        ".db",
        ".dll",
        ".dylib",
        ".eot",
        ".exe",
        ".gif",
        ".gz",
        ".ico",
        ".jar",
        ".jpeg",
        ".jpg",
        ".mp4",
        ".pdf",
        ".png",
        ".pyc",
        ".so",
        ".sqlite",
        ".tgz",
        ".ttf",
        ".whl",
        ".woff",
        ".woff2",
        ".zip",
    }
)

MAX_SECRET_FILE_BYTES = 2 * 1024 * 1024


def _relative(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _walk_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for current, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(name for name in dirnames if name not in EXCLUDED_DIRS)
        for name in sorted(filenames):
            files.append(Path(current) / name)
    return files


def _action_description(action: str) -> str:
    if action in KNOWN_ACTIONS:
        return KNOWN_ACTIONS[action]
    owner_repo = "/".join(action.split("/")[:2])
    return KNOWN_ACTIONS.get(owner_repo, "unrecognized action")


def _workflow_findings(root: Path, path: Path) -> list[Finding]:
    findings: list[Finding] = []
    relative = _relative(root, path)
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if not any(PERMISSIONS_RE.match(line) for line in lines):
        findings.append(
            Finding(
                rule="workflow.permissions",
                severity=SEVERITY_MEDIUM,
                path=relative,
                line=1,
                message="workflow declares no top-level permissions block",
            )
        )
    for number, line in enumerate(lines, start=1):
        if WRITE_ALL_RE.match(line):
            findings.append(
                Finding(
                    rule="workflow.write-all",
                    severity=SEVERITY_MEDIUM,
                    path=relative,
                    line=number,
                    message="permissions: write-all grants every scope; declare only needed scopes",
                )
            )
        match = USES_RE.match(line)
        if match is None:
            continue
        target = match.group(1)
        if target.startswith(("./", "docker://")):
            continue
        action, _, ref = target.partition("@")
        description = _action_description(action)
        if not ref:
            findings.append(
                Finding(
                    rule="workflow.action-pin",
                    severity=SEVERITY_MEDIUM,
                    path=relative,
                    line=number,
                    message=f"{action} ({description}) has no version reference",
                )
            )
        elif SHA_RE.fullmatch(ref):
            continue
        elif VERSION_TAG_RE.fullmatch(ref):
            findings.append(
                Finding(
                    rule="workflow.action-pin",
                    severity=SEVERITY_LOW,
                    path=relative,
                    line=number,
                    message=f"{action} ({description}) is pinned to tag {ref}; pin a commit SHA",
                )
            )
        else:
            findings.append(
                Finding(
                    rule="workflow.action-pin",
                    severity=SEVERITY_MEDIUM,
                    path=relative,
                    line=number,
                    message=f"{action} ({description}) uses mutable ref {ref}; pin a commit SHA",
                )
            )
    return findings


def _dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return ""


def _shell_true(node: ast.Call) -> bool:
    for keyword in node.keywords:
        if keyword.arg == "shell" and isinstance(keyword.value, ast.Constant):
            return keyword.value.value is True
    return False


def _yaml_loader(node: ast.Call) -> str:
    for keyword in node.keywords:
        if keyword.arg == "Loader":
            return _dotted(keyword.value)
    if len(node.args) >= 2:
        return _dotted(node.args[1])
    return ""


class _SinkVisitor(ast.NodeVisitor):
    def __init__(self, path: str, allowed: Iterable[SinkAllowance]) -> None:
        self.path = path
        self.allowed = tuple(allowed)
        self.findings: list[Finding] = []

    def _allowed(self, symbol: str) -> bool:
        return any(
            entry.symbol == symbol and fnmatch.fnmatch(self.path, entry.path)
            for entry in self.allowed
        )

    def _record(self, node: ast.AST, symbol: str, message: str) -> None:
        if self._allowed(symbol):
            return
        self.findings.append(
            Finding(
                rule="python.dangerous-sink",
                severity=SEVERITY_HIGH,
                path=self.path,
                line=getattr(node, "lineno", 0),
                message=f"{symbol}: {message}",
            )
        )

    def visit_Call(self, node: ast.Call) -> None:
        name = _dotted(node.func)
        if name in DANGEROUS_CALLS:
            self._record(node, name, DANGEROUS_CALLS[name])
        if name in SUBPROCESS_CALLS and _shell_true(node):
            self._record(node, name, "subprocess call with shell=True goes through the shell")
        if name == "yaml.load" and not _yaml_loader(node).endswith("SafeLoader"):
            self._record(node, name, "yaml.load() without SafeLoader builds arbitrary objects")
        self.generic_visit(node)


def _python_findings(root: Path, allowed: Sequence[SinkAllowance]) -> list[Finding]:
    findings: list[Finding] = []
    for path in _walk_files(root):
        if path.suffix != ".py":
            continue
        relative = _relative(root, path)
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=relative)
        except (OSError, SyntaxError, UnicodeDecodeError):
            findings.append(
                Finding(
                    rule="python.parse-error",
                    severity=SEVERITY_LOW,
                    path=relative,
                    line=1,
                    message="Python source could not be read and parsed",
                )
            )
            continue
        visitor = _SinkVisitor(relative, allowed)
        visitor.visit(tree)
        findings.extend(visitor.findings)
    return findings


def _policy_findings(root: Path) -> list[Finding]:
    path = root / "SECURITY.md"
    if not path.is_file():
        return [
            Finding(
                rule="policy.security-md",
                severity=SEVERITY_MEDIUM,
                path="SECURITY.md",
                line=1,
                message="SECURITY.md is missing",
            )
        ]
    text = path.read_text(encoding="utf-8", errors="replace")
    if not SUPPORTED_VERSIONS_RE.search(text):
        return [
            Finding(
                rule="policy.supported-versions",
                severity=SEVERITY_LOW,
                path="SECURITY.md",
                line=1,
                message="SECURITY.md does not document supported versions",
            )
        ]
    return []


def _tracked_files(root: Path) -> list[Path] | None:
    if not (root / ".git").exists():
        return None
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"],
            check=True,
            capture_output=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    names = [item for item in result.stdout.decode("utf-8", "replace").split("\0") if item]
    return [root / name for name in names]


def _secret_allowed(
    rule: str,
    value: str,
    path: str,
    allowed: Iterable[SecretAllowance],
) -> bool:
    return any(
        entry.rule == rule
        and value.startswith(entry.value_prefix)
        and fnmatch.fnmatch(path, entry.path)
        for entry in allowed
    )


def _redact(value: str) -> str:
    first_line = value.splitlines()[0] if value else ""
    if len(first_line) <= 8:
        return first_line[:4] + "..."
    return first_line[:8] + "..."


def _secret_findings(root: Path, allowed: Sequence[SecretAllowance]) -> list[Finding]:
    findings: list[Finding] = []
    files = _tracked_files(root)
    if files is None:
        files = _walk_files(root)
    for path in files:
        if path.suffix.lower() in BINARY_SUFFIXES or not path.is_file():
            continue
        try:
            if path.stat().st_size > MAX_SECRET_FILE_BYTES:
                continue
            raw = path.read_bytes()
        except OSError:
            continue
        if b"\0" in raw[:8192]:
            continue
        text = raw.decode("utf-8", "replace")
        relative = _relative(root, path)
        for rule, pattern in SECRET_PATTERNS:
            for match in pattern.finditer(text):
                value = match.group(0)
                if _secret_allowed(rule, value, relative, allowed):
                    continue
                line = text.count("\n", 0, match.start()) + 1
                findings.append(
                    Finding(
                        rule=rule,
                        severity=SEVERITY_HIGH,
                        path=relative,
                        line=line,
                        message=f"possible secret: {_redact(value)}",
                    )
                )
    return findings


def audit(
    root: Path = ROOT,
    *,
    allowed_sinks: Sequence[SinkAllowance] = ALLOWED_SINKS,
    allowed_secrets: Sequence[SecretAllowance] = ALLOWED_SECRETS,
) -> Report:
    """Audit one directory tree and return the aggregated report."""
    base = root.resolve()
    findings: list[Finding] = []
    workflows_dir = base / ".github" / "workflows"
    if workflows_dir.is_dir():
        for workflow in sorted(workflows_dir.iterdir()):
            if workflow.is_file() and workflow.suffix in WORKFLOW_SUFFIXES:
                findings.extend(_workflow_findings(base, workflow))
    findings.extend(_python_findings(base, allowed_sinks))
    findings.extend(_policy_findings(base))
    findings.extend(_secret_findings(base, allowed_secrets))
    return Report(
        root=str(base),
        findings=tuple(findings),
        files_scanned=len(_walk_files(base)),
    )


HEADERS: tuple[str, ...] = ("SEVERITY", "RULE", "LOCATION", "MESSAGE")


def render_table(report: Report) -> str:
    """Render the report as a plain-text table with a severity summary."""
    rows = [
        (finding.severity, finding.rule, f"{finding.path}:{finding.line}", finding.message)
        for finding in report.sorted_findings()
    ]
    widths = [len(header) for header in HEADERS]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))
    lines = [
        "  ".join(header.ljust(widths[index]) for index, header in enumerate(HEADERS)).rstrip()
    ]
    lines.append("  ".join("-" * width for width in widths))
    for row in rows:
        lines.append(
            "  ".join(cell.ljust(widths[index]) for index, cell in enumerate(row)).rstrip()
        )
    counts = report.counts()
    summary = ", ".join(f"{counts[severity]} {severity}" for severity in SEVERITIES)
    lines.append("")
    lines.append(f"{summary} - {'PASS' if report.ok else 'FAIL'}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the audit and return its exit code."""
    parser = argparse.ArgumentParser(
        description="Audit the repository's security posture without third-party dependencies."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=ROOT,
        help="Directory to audit (default: the repository root).",
    )
    parser.add_argument("--json", action="store_true", help="Emit the report as JSON.")
    args = parser.parse_args(argv)
    if not args.root.is_dir():
        parser.error(f"not a directory: {args.root}")
    report = audit(args.root)
    if args.json:
        sys.stdout.write(json.dumps(report.as_dict(), indent=2, sort_keys=True) + "\n")
    else:
        sys.stdout.write(render_table(report) + "\n")
    return report.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
