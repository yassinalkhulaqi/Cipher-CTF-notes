from __future__ import annotations

import importlib.util
import json
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location(
    "security_audit", ROOT / "scripts" / "security_audit.py"
)
assert _SPEC is not None
assert _SPEC.loader is not None
security_audit = importlib.util.module_from_spec(_SPEC)
sys.modules["security_audit"] = security_audit
_SPEC.loader.exec_module(security_audit)

Finding = security_audit.Finding
Report = security_audit.Report
SecretAllowance = security_audit.SecretAllowance
SinkAllowance = security_audit.SinkAllowance

SHA = "0123456789abcdef0123456789abcdef01234567"


def _write(root: Path, relative: str, text: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _workflow_body(
    *,
    permissions: str = "permissions:\n  contents: read\n",
    uses: str = "actions/checkout@v4",
) -> str:
    return (
        "name: CI\n"
        "on: push\n"
        f"{permissions}"
        "jobs:\n"
        "  test:\n"
        "    runs-on: ubuntu-latest\n"
        "    steps:\n"
        f"      - uses: {uses}\n"
    )


def _workflow_body_and_write(
    root: Path,
    *,
    permissions: str = "permissions:\n  contents: read\n",
    uses: str = "actions/checkout@v4",
) -> None:
    _write(
        root,
        ".github/workflows/ci.yml",
        _workflow_body(permissions=permissions, uses=uses),
    )


def _by_rule(report: Report, rule: str) -> list[Finding]:
    return [finding for finding in report.findings if finding.rule == rule]


def _secret_findings(root: Path, **kwargs: object) -> list[Finding]:
    report = security_audit.audit(root, **kwargs)
    return [finding for finding in report.findings if finding.rule.startswith("secret.")]


def _policy(root: Path) -> None:
    _write(root, "SECURITY.md", "# Security Policy\n\n## Supported versions\n\nLatest release.\n")


def _fake_aws_key() -> str:
    return "AK" + "IA" + "Q" * 16


def _fake_github_token() -> str:
    return "gh" + "p_" + "z" * 36


def _fake_pem_key() -> str:
    return (
        "-----BEGIN "
        + "RSA PRIVATE KEY-----\n"
        + "MIIBVwIBADANBgkqhkiG9w0BAQEFAASCAT8wggE7AgEAAkEA\n"
        + "-----END "
        + "RSA PRIVATE KEY-----"
    )


def test_workflow_without_permissions_is_medium(tmp_path: Path) -> None:
    _workflow_body_and_write(tmp_path, permissions="")
    report = security_audit.audit(tmp_path)
    findings = _by_rule(report, "workflow.permissions")
    assert len(findings) == 1
    assert findings[0].severity == "MEDIUM"
    assert report.ok


def test_workflow_permissions_block_passes(tmp_path: Path) -> None:
    _workflow_body_and_write(tmp_path)
    assert not _by_rule(security_audit.audit(tmp_path), "workflow.permissions")


def test_write_all_permissions_are_flagged(tmp_path: Path) -> None:
    _workflow_body_and_write(tmp_path, permissions="permissions: write-all\n")
    findings = _by_rule(security_audit.audit(tmp_path), "workflow.write-all")
    assert len(findings) == 1
    assert findings[0].severity == "MEDIUM"


def test_action_tag_is_low(tmp_path: Path) -> None:
    _workflow_body_and_write(tmp_path, uses="actions/checkout@v4")
    findings = _by_rule(security_audit.audit(tmp_path), "workflow.action-pin")
    assert len(findings) == 1
    assert findings[0].severity == "LOW"


def test_action_sha_passes(tmp_path: Path) -> None:
    _workflow_body_and_write(tmp_path, uses=f"actions/checkout@{SHA}")
    assert not _by_rule(security_audit.audit(tmp_path), "workflow.action-pin")


def test_action_mutable_ref_is_medium(tmp_path: Path) -> None:
    _workflow_body_and_write(tmp_path, uses="actions/checkout@main")
    findings = _by_rule(security_audit.audit(tmp_path), "workflow.action-pin")
    assert len(findings) == 1
    assert findings[0].severity == "MEDIUM"


@pytest.mark.parametrize(
    "source",
    [
        "value = eval('1 + 1')\n",
        "exec('x = 1')\n",
        "import os\nos.system('id')\n",
        "import pickle\npickle.loads(b'x')\n",
        "import subprocess\nsubprocess.run(['ls'], shell=True)\n",
        "import yaml\nyaml.load(open('x'))\n",
    ],
)
def test_dangerous_sinks_are_high(tmp_path: Path, source: str) -> None:
    _write(tmp_path, "src/module.py", source)
    report = security_audit.audit(tmp_path)
    findings = _by_rule(report, "python.dangerous-sink")
    assert len(findings) == 1
    assert findings[0].severity == "HIGH"
    assert not report.ok
    assert report.exit_code == 1


def test_safe_variants_are_clean(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "src/module.py",
        "import subprocess\n"
        "import yaml\n"
        "subprocess.run(['ls'])\n"
        "yaml.load(open('x'), Loader=yaml.SafeLoader)\n",
    )
    assert not _by_rule(security_audit.audit(tmp_path), "python.dangerous-sink")


def test_allowlisted_sink_is_suppressed(tmp_path: Path) -> None:
    _write(tmp_path, "tools/calculator.py", "value = eval('1 + 1')\n")
    allowance = SinkAllowance(
        path="tools/*.py", symbol="eval", reason="sandboxed arithmetic calculator"
    )
    assert not _by_rule(
        security_audit.audit(tmp_path, allowed_sinks=(allowance,)),
        "python.dangerous-sink",
    )
    assert len(_by_rule(security_audit.audit(tmp_path), "python.dangerous-sink")) == 1


def test_allowlist_is_scoped_to_its_path_glob(tmp_path: Path) -> None:
    _write(tmp_path, "src/module.py", "value = eval('1 + 1')\n")
    allowance = SinkAllowance(path="tools/*.py", symbol="eval", reason="calculator")
    assert _by_rule(
        security_audit.audit(tmp_path, allowed_sinks=(allowance,)),
        "python.dangerous-sink",
    )


def test_security_md_missing_is_medium(tmp_path: Path) -> None:
    findings = _by_rule(security_audit.audit(tmp_path), "policy.security-md")
    assert len(findings) == 1
    assert findings[0].severity == "MEDIUM"


def test_security_md_without_supported_versions_is_low(tmp_path: Path) -> None:
    _write(tmp_path, "SECURITY.md", "# Security Policy\n\nReport privately.\n")
    findings = _by_rule(security_audit.audit(tmp_path), "policy.supported-versions")
    assert len(findings) == 1
    assert findings[0].severity == "LOW"


def test_security_md_with_supported_versions_passes(tmp_path: Path) -> None:
    _policy(tmp_path)
    report = security_audit.audit(tmp_path)
    assert not _by_rule(report, "policy.supported-versions")
    assert not _by_rule(report, "policy.security-md")


@pytest.mark.parametrize("builder", [_fake_aws_key, _fake_github_token, _fake_pem_key])
def test_secret_literals_are_high(tmp_path: Path, builder: Callable[[], str]) -> None:
    value = builder()
    _write(tmp_path, "notes/leak.txt", value + "\n")
    findings = _secret_findings(tmp_path)
    assert len(findings) == 1
    assert findings[0].severity == "HIGH"
    assert not security_audit.audit(tmp_path).ok


def test_secret_allowlist_suppresses_placeholder(tmp_path: Path) -> None:
    key = _fake_aws_key()
    _write(tmp_path, "tests/fixture.txt", key)
    allowance = SecretAllowance(
        rule="secret.aws-access-key", value_prefix=key, reason="test fixture"
    )
    assert not _secret_findings(tmp_path, allowed_secrets=(allowance,))
    assert _secret_findings(tmp_path)


def test_binary_files_are_not_scanned_for_secrets(tmp_path: Path) -> None:
    (tmp_path / "blob.bin").write_bytes(b"\0" + _fake_aws_key().encode())
    assert not _secret_findings(tmp_path)


def test_json_output_and_exit_code_for_high(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _policy(tmp_path)
    _write(tmp_path, "src/module.py", "value = eval('1')\n")
    code = security_audit.main(["--root", str(tmp_path), "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 1
    assert payload["ok"] is False
    assert payload["summary"]["HIGH"] == 1
    assert payload["findings"][0]["rule"] == "python.dangerous-sink"
    assert payload["root"] == str(tmp_path.resolve())


def test_exit_code_is_zero_without_high(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _policy(tmp_path)
    _write(
        tmp_path,
        ".github/workflows/ci.yml",
        "on: push\njobs:\n  test:\n    runs-on: ubuntu-latest\n",
    )
    code = security_audit.main(["--root", str(tmp_path), "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["ok"] is True
    assert payload["summary"]["MEDIUM"] >= 1
    assert payload["summary"]["HIGH"] == 0


def test_human_table_lists_findings_and_summary(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _policy(tmp_path)
    _write(tmp_path, "src/module.py", "value = eval('1')\n")
    code = security_audit.main(["--root", str(tmp_path)])
    output = capsys.readouterr().out
    assert code == 1
    assert "SEVERITY" in output
    assert "python.dangerous-sink" in output
    assert "src/module.py:1" in output
    assert "1 HIGH, 0 MEDIUM, 0 LOW - FAIL" in output


def test_report_aggregates_severities_and_exit_code() -> None:
    findings = (
        Finding("a", "LOW", "x.py", 1, "low"),
        Finding("b", "HIGH", "x.py", 2, "high"),
        Finding("c", "MEDIUM", "x.py", 3, "medium"),
        Finding("d", "HIGH", "x.py", 4, "high"),
    )
    report = Report(root=".", findings=findings)
    assert report.counts() == {"HIGH": 2, "MEDIUM": 1, "LOW": 1}
    assert not report.ok
    assert report.exit_code == 1
    assert [finding.severity for finding in report.sorted_findings()] == [
        "HIGH",
        "HIGH",
        "MEDIUM",
        "LOW",
    ]
    assert Report(root=".").counts() == {"HIGH": 0, "MEDIUM": 0, "LOW": 0}


def test_repository_audit_has_no_high_findings() -> None:
    report = security_audit.audit(ROOT)
    high = [finding for finding in report.findings if finding.severity == "HIGH"]
    assert not high, high
