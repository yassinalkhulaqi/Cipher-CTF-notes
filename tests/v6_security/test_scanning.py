"""Tests for secret detection rules and the scanner."""

from __future__ import annotations

from itertools import pairwise

import pytest

from redscribe.v6.security.scanning import (
    DEFAULT_RULES,
    DetectionRule,
    contains_secret,
    high_entropy_candidates,
    looks_high_entropy,
    redact_preview,
    rule_ids,
    rules_by_kind,
    scan_secrets,
    shannon_entropy,
    summarize_findings,
    validate_rules,
)
from redscribe.v6.security.types import Confidence, SecretKind, mask_secret

AWS_KEY = "AKIAIOSFODNN7EXAMPLE"
GITHUB_TOKEN = "ghp_" + "a1B2c3D4e5" * 4
JWT = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"
    ".eyJzdWIiOiIxMjM0NTY3ODkwIn0"
    ".dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"
)
PASSWORD_LINE = "password = hunter2hunter2"


def finding_for(text: str, rule_id: str) -> object:
    matches = [finding for finding in scan_secrets(text) if finding.rule_id == rule_id]
    assert matches, f"no finding for {rule_id} in {text!r}"
    return matches[0]


class TestEntropy:
    def test_shannon_entropy(self) -> None:
        assert shannon_entropy("") == 0.0
        assert shannon_entropy("aaaa") == 0.0
        assert shannon_entropy("ab") == pytest.approx(1.0)
        assert shannon_entropy("abcd") == pytest.approx(2.0)
        assert shannon_entropy("aabb") == pytest.approx(1.0)

    def test_looks_high_entropy(self) -> None:
        assert looks_high_entropy("aB3xK9mQ2pL7vN4rT8wY1zC6")
        assert not looks_high_entropy("short")
        assert not looks_high_entropy("a" * 40)
        assert not looks_high_entropy("the quick brown fox jumps over the lazy dog")

    def test_high_entropy_candidates(self) -> None:
        random_looking = "aB3xK9mQ2pL7vN4rT8wY1zC6qW5eR0tU"
        text = f"prefix {random_looking} suffix"
        spans = high_entropy_candidates(text)
        assert spans
        start, end = spans[0]
        assert text[start:end] == random_looking


class TestDetectionRule:
    def test_invalid_rules_rejected(self) -> None:
        with pytest.raises(ValueError):
            DetectionRule(id="", kind=SecretKind.API_KEY, pattern="x")
        with pytest.raises(ValueError):
            DetectionRule(id="Bad Id", kind=SecretKind.API_KEY, pattern="x")
        with pytest.raises(ValueError):
            DetectionRule(id="bad.regex", kind=SecretKind.API_KEY, pattern="(")
        with pytest.raises(ValueError):
            DetectionRule(id="bad.kind", kind="mystery", pattern="x")  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            DetectionRule(id="bad.group", kind=SecretKind.API_KEY, pattern="x", secret_group=-1)

    def test_matches_use_secret_group(self) -> None:
        rule = DetectionRule(
            id="token.assignment",
            kind=SecretKind.TOKEN,
            pattern=r"token=([a-z0-9]+)",
            secret_group=1,
        )
        assert rule.matches("token=abc123") == ((6, 12),)
        assert rule.as_dict()["kind"] == "token"

    def test_matches_fall_back_when_group_missing(self) -> None:
        rule = DetectionRule(
            id="fallback.rule",
            kind=SecretKind.GENERIC,
            pattern=r"secret-[a-z]+",
            secret_group=3,
        )
        assert rule.matches("secret-abc") == ((0, 10),)

    def test_default_rules_are_unique_and_described(self) -> None:
        assert validate_rules(DEFAULT_RULES) == ()
        assert rule_ids(DEFAULT_RULES) == tuple(sorted(rule_ids(DEFAULT_RULES)))
        grouped = rules_by_kind(DEFAULT_RULES)
        assert SecretKind.API_KEY in grouped
        assert all(rule.description for rule in DEFAULT_RULES)

    def test_duplicate_rules_flagged(self) -> None:
        rule = DetectionRule(id="dup.rule", kind=SecretKind.TOKEN, pattern="x")
        assert validate_rules((rule, rule)) == ("duplicate rule id: dup.rule",)


class TestScanning:
    @pytest.mark.parametrize(
        ("text", "rule_id", "kind"),
        [
            (f"key {AWS_KEY} here", "aws.access_key", SecretKind.API_KEY),
            (f"token {GITHUB_TOKEN}", "github.token", SecretKind.TOKEN),
            (f"jwt {JWT}", "jwt.compact", SecretKind.JWT),
            ("-----BEGIN RSA PRIVATE KEY-----", "private_key.block", SecretKind.PRIVATE_KEY),
            (PASSWORD_LINE, "password.assignment", SecretKind.PASSWORD),
            ("Authorization: Bearer abcdefghijklmnop", "bearer.token", SecretKind.TOKEN),
        ],
    )
    def test_detects_known_secrets(
        self,
        text: str,
        rule_id: str,
        kind: SecretKind,
    ) -> None:
        finding = finding_for(text, rule_id)
        assert finding.kind is kind  # type: ignore[attr-defined]
        assert finding.preview  # type: ignore[attr-defined]
        assert text[finding.start : finding.end]  # type: ignore[attr-defined]

    def test_findings_never_contain_the_secret(self) -> None:
        text = f"aws={AWS_KEY} github={GITHUB_TOKEN}\n{JWT}"
        for finding in scan_secrets(text):
            assert AWS_KEY not in finding.preview
            assert GITHUB_TOKEN not in finding.preview
            assert JWT not in finding.preview
            assert "****" in finding.preview

    def test_spans_are_sorted_and_non_overlapping(self) -> None:
        text = f"{AWS_KEY} then {GITHUB_TOKEN} then {JWT}"
        findings = scan_secrets(text)
        assert findings
        ordered = sorted(findings, key=lambda item: item.start)
        assert list(findings) == ordered
        for left, right in pairwise(findings):
            assert not left.overlaps(right)

    def test_line_numbers(self) -> None:
        text = f"first line\nsecond {AWS_KEY}\nthird"
        finding = finding_for(text, "aws.access_key")
        assert finding.line == 2  # type: ignore[attr-defined]

    def test_overlap_prefers_stronger_confidence(self) -> None:
        text = f"password = {GITHUB_TOKEN}"
        findings = scan_secrets(text, include_entropy=False)
        assert any(finding.rule_id == "github.token" for finding in findings)
        assert not any(finding.rule_id == "password.assignment" for finding in findings)

    def test_entropy_findings_can_be_disabled(self) -> None:
        text = "aB3xK9mQ2pL7vN4rT8wY1zC6qW5eR0tU"
        assert any(
            finding.kind is SecretKind.HIGH_ENTROPY
            for finding in scan_secrets(text, include_entropy=True)
        )
        assert not any(
            finding.kind is SecretKind.HIGH_ENTROPY
            for finding in scan_secrets(text, include_entropy=False)
        )

    def test_custom_rules(self) -> None:
        rule = DetectionRule(
            id="custom.pin",
            kind=SecretKind.PASSWORD,
            pattern=r"pin=(\d{4})",
            secret_group=1,
            confidence=Confidence.HIGH,
        )
        findings = scan_secrets("pin=1234", (rule,), include_entropy=False)
        assert len(findings) == 1
        assert findings[0].preview == "****"

    def test_limit_bounds_results(self) -> None:
        text = " ".join([AWS_KEY] * 5)
        assert len(scan_secrets(text, include_entropy=False, limit=2)) == 2
        with pytest.raises(ValueError):
            scan_secrets(text, limit=0)

    def test_rejects_oversized_or_non_text(self) -> None:
        with pytest.raises(ValueError):
            scan_secrets(5)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            scan_secrets("x" * 300_000)

    def test_clean_text(self) -> None:
        assert scan_secrets("just prose about cats", include_entropy=False) == ()

    def test_contains_secret(self) -> None:
        assert contains_secret(f"here {AWS_KEY}")
        assert not contains_secret("plain prose")
        assert not contains_secret("low confidence recovery ABCD-EFGH-JKLM-NPQR")


class TestSummaries:
    def test_summarize(self) -> None:
        findings = scan_secrets(f"{AWS_KEY} {GITHUB_TOKEN} {PASSWORD_LINE}")
        summary = summarize_findings(findings)
        assert summary.total == len(findings)
        assert summary.by_kind["api_key"] >= 1
        assert summary.highest is Confidence.HIGH
        assert not summary.clean
        assert summary.as_dict()["highest"] == "high"

    def test_empty_summary(self) -> None:
        summary = summarize_findings(())
        assert summary.clean
        assert summary.highest is Confidence.LOW

    def test_redact_preview(self) -> None:
        text = f"before {AWS_KEY} after"
        findings = scan_secrets(text, include_entropy=False)
        preview = redact_preview(text, findings)
        assert AWS_KEY not in preview
        assert "[redacted]" in preview
        assert preview.startswith("before")

    def test_redact_preview_truncates(self) -> None:
        text = "word " * 100
        assert len(redact_preview(text, (), limit=20)) <= 20

    def test_mask_matches_preview_shape(self) -> None:
        assert mask_secret(AWS_KEY) in {
            finding.preview for finding in scan_secrets(AWS_KEY, include_entropy=False)
        }
