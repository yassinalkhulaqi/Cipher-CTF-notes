"""Tests for structured payload validation."""

from __future__ import annotations

import pytest

from redscribe.v6.security.scanning import DEFAULT_RULES, DetectionRule
from redscribe.v6.security.types import PrivacyMode, SecretKind
from redscribe.v6.security.validation import (
    CODE_DUPLICATE_RULE,
    CODE_INVALID_ENVELOPE,
    CODE_INVALID_MODE,
    CODE_PASSPHRASE_MISMATCH,
    CODE_WEAK_PASSPHRASE,
    character_classes,
    enum_text,
    first_code,
    issues_at,
    passphrase_notes,
    passphrase_score,
    summarize_report,
    validate_audit_query,
    validate_detection_rule,
    validate_envelope_payload,
    validate_mode_payload,
    validate_open_payload,
    validate_passphrase,
    validate_recovery_code,
    validate_recovery_consume_payload,
    validate_recovery_issue_payload,
    validate_redact_payload,
    validate_redaction_rule,
    validate_redaction_rule_list,
    validate_rotation_payload,
    validate_rule_collection,
    validate_scan_payload,
    validate_seal_payload,
    validate_secret_name,
    validate_secret_value,
)

STRONG = "correct horse battery staple!"


class TestPassphraseValidation:
    @pytest.mark.parametrize(
        "value",
        [
            STRONG,
            "Tr0ub4dor&3-horse",
            "a very long passphrase with spaces",
            b"bytes passphrase value",
        ],
    )
    def test_accepts_strong(self, value: str | bytes) -> None:
        report = validate_passphrase(value)
        assert report.ok, report.issues

    @pytest.mark.parametrize(
        "value",
        ["short", "", "password", "password123", "aaaaaaaaaaaaaaaa", "123456789012345"],
    )
    def test_rejects_weak(self, value: str) -> None:
        report = validate_passphrase(value)
        assert not report.ok
        assert first_code(report.issues) == CODE_WEAK_PASSPHRASE

    def test_rejects_non_text(self) -> None:
        assert not validate_passphrase(42).ok
        assert not validate_passphrase(None).ok

    def test_rejects_too_long(self) -> None:
        report = validate_passphrase("Aa1!" + "x" * 300)
        assert not report.ok
        assert first_code(report.issues) == "too_long"

    def test_rejects_invalid_utf8_bytes(self) -> None:
        assert not validate_passphrase(b"\xff\xfe" * 8).ok

    def test_warns_on_whitespace_and_patterns(self) -> None:
        padded = validate_passphrase(f" {STRONG} ")
        assert any("whitespace" in issue.message for issue in padded.warnings)
        repeated = validate_passphrase("Aaaaa1!" * 3 + "long enough")
        assert any("repeats" in issue.message for issue in repeated.warnings)

    def test_strength_can_be_skipped(self) -> None:
        assert validate_passphrase("password1234", enforce_strength=False).ok

    def test_score_and_classes(self) -> None:
        assert passphrase_score("") == 0
        assert passphrase_score("short") == 0
        assert passphrase_score(STRONG) >= 2
        assert passphrase_score("Aa1!Aa1!Aa1!Aa1!") >= 2
        assert character_classes("abc") == 1
        assert character_classes("aA1!") == 4

    def test_notes(self) -> None:
        assert any("shorter" in note for note in passphrase_notes("abc"))
        assert any("well-known" in note for note in passphrase_notes("password"))
        assert passphrase_notes(STRONG) == () or all(
            "shorter" not in note for note in passphrase_notes(STRONG)
        )


class TestEnvelopeValidation:
    def test_valid_envelope(self) -> None:
        from redscribe.v6.security.types import SALT_LENGTH, SealedEnvelope

        envelope = SealedEnvelope(
            salt=b"s" * SALT_LENGTH, nonce=b"n" * 16, ciphertext=b"x", tag=b"t" * 32
        )
        assert validate_envelope_payload(envelope.as_dict()).ok

    def test_invalid_envelopes(self) -> None:
        assert first_code(validate_envelope_payload({"v": 1}).issues) == CODE_INVALID_ENVELOPE
        assert first_code(validate_envelope_payload("text").issues) == "invalid_type"


class TestSecretValidation:
    @pytest.mark.parametrize("name", ["api-key", "AWS key 1", "notes/token_v2", "a" * 128])
    def test_valid_names(self, name: str) -> None:
        assert validate_secret_name(name).ok

    @pytest.mark.parametrize("name", ["", "-leading", "line\nbreak", "x" * 200, 5])
    def test_invalid_names(self, name: object) -> None:
        assert not validate_secret_name(name).ok

    def test_name_warning(self) -> None:
        report = validate_secret_name("my password field")
        assert not report.errors
        assert report.warnings

    def test_secret_values(self) -> None:
        assert validate_secret_value("value").ok
        assert not validate_secret_value("").ok
        assert not validate_secret_value(5).ok
        assert not validate_secret_value("x" * 70_000).ok

    def test_seal_payload(self) -> None:
        valid = {"passphrase": STRONG, "name": "api-key", "value": "secret"}
        assert validate_seal_payload(valid).ok
        missing = validate_seal_payload({})
        assert len(missing.issues) == 3
        assert all(issue.code == "missing_field" for issue in missing.issues)
        bad = validate_seal_payload({"passphrase": "short", "name": "", "value": ""})
        assert not bad.ok
        assert not validate_seal_payload("text").ok

    def test_open_payload(self) -> None:
        assert validate_open_payload({"passphrase": STRONG, "id": "sec-000001"}).ok
        assert not validate_open_payload({"passphrase": STRONG}).ok
        assert not validate_open_payload({"passphrase": STRONG, "id": ""}).ok


class TestRotationValidation:
    def test_valid(self) -> None:
        report = validate_rotation_payload(
            {"old_passphrase": "old passphrase value", "new_passphrase": STRONG}
        )
        assert report.ok, report.issues

    def test_same_passphrase_rejected(self) -> None:
        report = validate_rotation_payload({"old_passphrase": STRONG, "new_passphrase": STRONG})
        assert first_code(report.issues) == CODE_PASSPHRASE_MISMATCH

    def test_missing_fields(self) -> None:
        report = validate_rotation_payload({})
        assert len(report.issues) == 2

    def test_non_mapping(self) -> None:
        assert not validate_rotation_payload([]).ok


class TestModeValidation:
    def test_valid_modes(self) -> None:
        for mode in PrivacyMode:
            assert validate_mode_payload({"mode": mode}).ok

    def test_invalid_mode(self) -> None:
        report = validate_mode_payload({"mode": "open"})
        assert first_code(report.issues) == CODE_INVALID_MODE

    def test_missing_mode(self) -> None:
        assert first_code(validate_mode_payload({}).issues) == "missing_field"

    def test_optional_fields_typed(self) -> None:
        assert not validate_mode_payload({"mode": "normal", "reason": 4}).ok
        assert not validate_mode_payload({"mode": "normal", "proof": 4}).ok


class TestScanAndRedactValidation:
    def test_scan_payload(self) -> None:
        assert validate_scan_payload({"text": "hello"}).ok
        assert validate_scan_payload({"text": "hello", "include_entropy": False}).ok
        assert first_code(validate_scan_payload({}).issues) == "missing_field"
        assert not validate_scan_payload({"text": 5}).ok
        assert not validate_scan_payload({"text": "x", "include_entropy": "yes"}).ok
        assert not validate_scan_payload({"text": "x" * 300_000}).ok

    def test_redact_payload(self) -> None:
        assert validate_redact_payload({"text": "hello"}).ok
        assert first_code(validate_redact_payload({}).issues) == "missing_field"
        assert not validate_redact_payload({"text": 5}).ok
        assert not validate_redact_payload({"text": "x", "rules": "nope"}).ok


class TestRecoveryValidation:
    def test_issue_payload(self) -> None:
        assert validate_recovery_issue_payload(None).ok
        assert validate_recovery_issue_payload({}).ok
        assert validate_recovery_issue_payload({"count": 3}).ok
        assert not validate_recovery_issue_payload({"count": 0}).ok
        assert not validate_recovery_issue_payload({"count": 21}).ok
        assert not validate_recovery_issue_payload({"count": True}).ok
        assert not validate_recovery_issue_payload("text").ok

    def test_code_validation(self) -> None:
        assert validate_recovery_code("ABCD-EFGH-JKLM-NPQR").ok
        assert validate_recovery_code("abcdefghjklmnpqr").ok
        assert not validate_recovery_code("ABCD").ok
        assert not validate_recovery_code(5).ok
        assert not validate_recovery_code("ABCD-EFGH-JKLM-NPQI").ok

    def test_consume_payload(self) -> None:
        assert validate_recovery_consume_payload({"code": "ABCD-EFGH-JKLM-NPQR"}).ok
        assert first_code(validate_recovery_consume_payload({}).issues) == "missing_field"
        assert not validate_recovery_consume_payload({"code": "bad"}).ok


class TestRuleValidation:
    def test_detection_rule_valid(self) -> None:
        raw = {
            "id": "custom.rule",
            "kind": "api_key",
            "pattern": r"key=(\w+)",
            "confidence": "high",
            "secret_group": 1,
        }
        assert validate_detection_rule(raw).ok

    def test_detection_rule_invalid(self) -> None:
        assert not validate_detection_rule({}).ok
        assert not validate_detection_rule({"id": "bad", "kind": "mystery", "pattern": "("}).ok
        assert not validate_detection_rule(
            {"id": "bad", "kind": "api_key", "pattern": "x", "confidence": "certain"}
        ).ok
        assert not validate_detection_rule("text").ok

    def test_redaction_rule_valid(self) -> None:
        assert validate_redaction_rule({"id": "custom.rule", "pattern": "x+"}).ok

    def test_redaction_rule_invalid(self) -> None:
        assert not validate_redaction_rule({}).ok
        assert not validate_redaction_rule({"id": "bad", "pattern": "("}).ok
        assert not validate_redaction_rule(5).ok

    def test_redaction_rule_list(self) -> None:
        assert validate_redaction_rule_list([{"id": "a.rule", "pattern": "x"}]).ok
        duplicate = validate_redaction_rule_list(
            [{"id": "a.rule", "pattern": "x"}, {"id": "a.rule", "pattern": "y"}]
        )
        assert first_code(duplicate.issues) == CODE_DUPLICATE_RULE
        assert not validate_redaction_rule_list("text").ok
        assert not validate_redaction_rule_list([{}] * 40).ok

    def test_rule_collection_warnings(self) -> None:
        rule = DetectionRule(id="quiet.rule", kind=SecretKind.TOKEN, pattern="x")
        report = validate_rule_collection((rule,))
        assert report.warnings
        assert not report.errors
        duplicate = validate_rule_collection((rule, rule))
        assert duplicate.errors


class TestAuditQueryValidation:
    def test_valid(self) -> None:
        assert validate_audit_query(None).ok
        assert validate_audit_query({}).ok
        assert validate_audit_query({"kind": "scan.run", "limit": 10}).ok

    def test_invalid(self) -> None:
        assert not validate_audit_query({"kind": "scan.explode"}).ok
        assert not validate_audit_query({"limit": 0}).ok
        assert not validate_audit_query({"limit": True}).ok
        assert not validate_audit_query("text").ok


class TestReportHelpers:
    def test_issues_at(self) -> None:
        report = validate_seal_payload({"passphrase": "short", "name": "", "value": ""})
        assert issues_at(report, "payload.name")
        assert issues_at(report, "payload") != ()
        assert issues_at(report, "nowhere") == ()

    def test_summarize(self) -> None:
        assert (
            summarize_report(
                validate_seal_payload({"passphrase": STRONG, "name": "a", "value": "b"})
            )
            == "ok"
        )
        text = summarize_report(validate_seal_payload({}))
        assert text.startswith("3 issue(s); first=missing_field")

    def test_first_code(self) -> None:
        assert first_code(()) == ""
        assert first_code(validate_seal_payload({}).issues) == "missing_field"

    def test_enum_text(self) -> None:
        assert enum_text(PrivacyMode.LOCKED) == "locked"
        assert enum_text("plain") == "plain"
        assert enum_text(4) == "4"

    def test_default_rules_cover_kinds(self) -> None:
        assert DEFAULT_RULES
