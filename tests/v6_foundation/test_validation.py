"""Tests for v6 foundation validation and redaction."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest

from redscribe.v6.foundation.types import (
    Capability,
    EntityId,
    EntityKind,
    EventKind,
    Preference,
    SchemaVersion,
    Severity,
    ValidationIssue,
    canonical_json,
)
from redscribe.v6.foundation.validation import (
    CODE_CYCLIC,
    CODE_INVALID_CHECKSUM,
    CODE_INVALID_ID,
    CODE_INVALID_KIND,
    CODE_INVALID_TYPE,
    CODE_INVALID_VALUE,
    CODE_TOO_DEEP,
    CODE_TOO_MANY,
    DEFAULT_REDACTIONS,
    MAX_PAYLOAD_DEPTH,
    RedactionRule,
    ValidationReport,
    compute_checksum,
    first_issue_code,
    join_paths,
    redact_fields,
    redact_value,
    validate_capability_values,
    validate_checksum,
    validate_command_payload,
    validate_entity_id_value,
    validate_entity_kind,
    validate_entity_payload,
    validate_event_kind,
    validate_event_payload,
    validate_id_value,
    validate_payload,
    validate_payload_size,
    validate_preference_payload,
    validate_redaction_rules,
    validate_severity,
    validate_snapshot_payload,
    validate_topic_value,
    validate_version_value,
    verify_checksum,
)


class TestValidationReport:
    def test_empty(self) -> None:
        report = ValidationReport()
        assert report.ok
        assert report.issues == ()
        assert report.errors == ()
        assert report.warnings == ()
        assert report.first() is None
        assert report.as_dict() == {"ok": True, "errors": 0, "warnings": 0, "issues": []}

    def test_add_and_error(self) -> None:
        report = ValidationReport()
        assert report.add(ValidationIssue("a", "A")) is report
        report.error("bad", "Bad", "x.y")
        assert not report.ok
        assert report.first() == ValidationIssue("a", "A")
        assert [issue.code for issue in report.issues] == ["a", "bad"]

    def test_warning_classification(self) -> None:
        report = ValidationReport()
        report.warning("Careful", "path")
        report.add(ValidationIssue("redacted_field", "Masked", "secret"))
        assert len(report.warnings) == 2
        assert report.errors == ()

    def test_check(self) -> None:
        report = ValidationReport()
        assert report.check(True, "bad", "Bad")
        assert not report.check(False, "bad", "Bad", "x")
        assert report.first() == ValidationIssue("bad", "Bad", "x")

    def test_extend_and_merge(self) -> None:
        first = ValidationReport().error("a", "A")
        second = ValidationReport().error("b", "B")
        assert first.merge(second) is first
        assert tuple(issue.code for issue in first.issues) == ("a", "b")
        third = ValidationReport().extend([ValidationIssue("c", "C")])
        assert len(third.issues) == 1

    def test_of(self) -> None:
        report = ValidationReport.of([ValidationIssue("x", "X")])
        assert report.first() is not None
        assert report.first().code == "x"

    def test_as_error(self) -> None:
        report = ValidationReport().error("bad_id", "Invalid id", "id")
        error = report.as_error()
        assert error.code == "validation_failed"
        assert error.message == "Invalid id"
        assert error.details["issues"][0]["path"] == "id"

    def test_as_error_empty(self) -> None:
        assert ValidationReport().as_error("custom").message == "Validation failed"


class TestValidators:
    @pytest.mark.parametrize("value", ["a", "n1", "finding-01", "A.b"])
    def test_id_valid(self, value: str) -> None:
        assert validate_id_value(value) == ()

    @pytest.mark.parametrize("value", ["", "bad id", "a:b", "x" * 129])
    def test_id_invalid(self, value: str) -> None:
        assert validate_id_value(value)[0].code in {CODE_INVALID_ID, CODE_INVALID_TYPE}

    def test_id_type(self) -> None:
        assert validate_id_value(3)[0].code == CODE_INVALID_TYPE

    @pytest.mark.parametrize(
        "value",
        ["note:n1", EntityId("n1", EntityKind.FINDING), "finding:f1"],
    )
    def test_entity_id_valid(self, value: object) -> None:
        assert validate_entity_id_value(value) == ()

    @pytest.mark.parametrize("value", ["n1", "other:n1", "note:", 3])
    def test_entity_id_invalid(self, value: object) -> None:
        assert validate_entity_id_value(value)

    def test_entity_id_invalid_parts(self) -> None:
        issues = validate_entity_id_value("other:bad id")
        assert {issue.code for issue in issues} == {CODE_INVALID_KIND, CODE_INVALID_ID}

    @pytest.mark.parametrize("value", [EntityKind.NOTE, "finding", " ARTIFACT "])
    def test_entity_kind_valid(self, value: object) -> None:
        assert validate_entity_kind(value) == ()

    @pytest.mark.parametrize("value", ["folder", 3])
    def test_entity_kind_invalid(self, value: object) -> None:
        assert validate_entity_kind(value)

    @pytest.mark.parametrize("value", [EventKind.SECURITY, "audit", " DOMAIN "])
    def test_event_kind_valid(self, value: object) -> None:
        assert validate_event_kind(value) == ()

    def test_event_kind_invalid(self) -> None:
        assert validate_event_kind("network")[0].code == CODE_INVALID_KIND

    @pytest.mark.parametrize("value", [Severity.ERROR, "warning", " INFO "])
    def test_severity_valid(self, value: object) -> None:
        assert validate_severity(value) == ()

    def test_severity_invalid(self) -> None:
        assert validate_severity("loud")[0].code == "invalid_severity"

    @pytest.mark.parametrize("value", ["entity.created", "Entity/Created", "entity.*", "*"])
    def test_topic_valid(self, value: str) -> None:
        assert validate_topic_value(value) == ()

    @pytest.mark.parametrize(
        "value",
        ["", "bad!", "a.b.c.d.e.f.g.h.i", 3, "x" * 200],
    )
    def test_topic_invalid(self, value: object) -> None:
        assert validate_topic_value(value)

    @pytest.mark.parametrize("value", [SchemaVersion.V8, "v7", 8, "7"])
    def test_version_valid(self, value: object) -> None:
        assert validate_version_value(value) == ()

    @pytest.mark.parametrize("value", ["v9", True, [], None])
    def test_version_invalid(self, value: object) -> None:
        assert validate_version_value(value)

    @pytest.mark.parametrize(
        "value",
        [[Capability.READ], ["write", "vault"], ()],
    )
    def test_capabilities_valid(self, value: object) -> None:
        assert validate_capability_values(value) == ()

    @pytest.mark.parametrize("value", ["read", ["telepathy"], [3], {}])
    def test_capabilities_invalid(self, value: object) -> None:
        assert validate_capability_values(value)


class TestChecksums:
    def test_compute_checksum(self) -> None:
        assert compute_checksum({"a": 1}) == compute_checksum({"a": 1})
        assert compute_checksum({"a": 1}) != compute_checksum({"a": 2})
        assert len(compute_checksum({"a": 1})) == 64

    def test_verify_checksum(self) -> None:
        checksum = compute_checksum({"a": 1})
        assert verify_checksum({"a": 1}, checksum)
        assert not verify_checksum({"a": 2}, checksum)
        assert not verify_checksum({"a": 1}, "bad")

    @pytest.mark.parametrize("checksum", ["", "abc", "A" * 64, 3])
    def test_validate_checksum_bad_format(self, checksum: object) -> None:
        issues = validate_checksum({"a": 1}, checksum)
        assert issues[0].code == CODE_INVALID_CHECKSUM

    def test_validate_checksum_mismatch(self) -> None:
        issues = validate_checksum({"a": 1}, "0" * 64)
        assert issues[0].code == CODE_INVALID_CHECKSUM

    def test_validate_checksum_match(self) -> None:
        assert validate_checksum({"a": 1}, compute_checksum({"a": 1})) == ()


class TestPayloadValidation:
    @pytest.mark.parametrize(
        "value",
        [
            None,
            True,
            3,
            1.5,
            "text",
            {"a": [1, 2, {"b": "c"}]},
            (1, 2),
        ],
    )
    def test_valid_payloads(self, value: object) -> None:
        assert validate_payload(value).ok

    def test_nan_rejected(self) -> None:
        report = validate_payload({"a": float("nan")})
        assert any(issue.code == CODE_INVALID_VALUE for issue in report.issues)

    def test_unsupported_type(self) -> None:
        report = validate_payload({"a": object()})
        assert any(issue.code == CODE_INVALID_TYPE for issue in report.issues)

    def test_bad_key(self) -> None:
        report = validate_payload({1: "x"})
        assert any(issue.code == CODE_INVALID_TYPE for issue in report.issues)

    def test_long_text(self) -> None:
        report = validate_payload({"a": "x" * 5000})
        assert any(issue.code == "too_long" for issue in report.issues)

    def test_too_many_keys(self) -> None:
        report = validate_payload({f"k{i}": i for i in range(257)})
        assert any(issue.code == CODE_TOO_MANY for issue in report.issues)

    def test_too_many_items(self) -> None:
        report = validate_payload(list(range(1001)))
        assert any(issue.code == CODE_TOO_MANY for issue in report.issues)

    def test_depth_limit(self) -> None:
        nested: Any = 1
        for _ in range(MAX_PAYLOAD_DEPTH + 2):
            nested = {"a": nested}
        report = validate_payload(nested)
        assert any(issue.code == CODE_TOO_DEEP for issue in report.issues)

    def test_sensitive_field_warning(self) -> None:
        report = validate_payload({"api_key": "secret"})
        assert len(report.warnings) == 1
        assert report.ok is False or len(report.errors) == 0

    def test_payload_size_valid(self) -> None:
        assert validate_payload_size({"a": 1}).ok

    def test_payload_size_invalid(self) -> None:
        report = validate_payload_size({"a": "x" * 1_100_000})
        assert any(issue.code == "too_large" for issue in report.issues)

    def test_payload_size_unserializable(self) -> None:
        report = validate_payload_size({"a": object()})
        assert any(issue.code == CODE_INVALID_TYPE for issue in report.issues)

    def test_paths_are_reported(self) -> None:
        report = validate_payload({"a": {"b": [float("nan")]}})
        assert any(issue.path.endswith("[0]") for issue in report.issues)

    def test_cyclic_reference_reported(self) -> None:
        cyclic: dict[str, Any] = {}
        cyclic["self"] = cyclic
        report = validate_payload(cyclic)
        assert any(issue.code == CODE_CYCLIC for issue in report.issues)


class TestRedaction:
    @pytest.mark.parametrize(
        ("name", "matches"),
        [
            ("password", True),
            ("api_key", True),
            ("ACCESS-KEY", True),
            ("title", False),
        ],
    )
    def test_field_matching(self, name: str, matches: bool) -> None:
        rule = RedactionRule("(?i)(password|api_key|access.key)")
        assert rule.matches_field(name) is matches

    def test_value_pattern(self) -> None:
        rule = RedactionRule("^$", "***", r"bearer\s+\S+")
        assert rule.matches_value("Bearer abc")
        assert not rule.matches_value("plain")

    def test_rule_validation(self) -> None:
        with pytest.raises(ValueError, match="cannot be blank"):
            RedactionRule("")
        with pytest.raises(ValueError, match="cannot be blank"):
            RedactionRule("x", "")
        with pytest.raises(ValueError, match="Invalid redaction pattern"):
            RedactionRule("[")

    def test_rule_as_dict(self) -> None:
        assert RedactionRule("x", "***", "y").as_dict() == {
            "field_pattern": "x",
            "replacement": "***",
            "value_pattern": "y",
        }

    def test_default_rules(self) -> None:
        assert len(DEFAULT_REDACTIONS) == 4

    def test_redact_nested(self) -> None:
        payload = {
            "title": "Note",
            "nested": {"token": "abc", "count": 2},
            "items": [{"secret": "x"}, "Bearer abc"],
        }
        redacted = redact_value(payload)
        assert redacted == {
            "title": "Note",
            "nested": {"token": "[REDACTED]", "count": 2},
            "items": [{"secret": "[REDACTED]"}, "[REDACTED]"],
        }
        assert payload["nested"]["token"] == "abc"

    def test_redact_fields(self) -> None:
        result = redact_fields({"password": "x", "topic": "y"})
        assert result == {"password": "[REDACTED]", "topic": "y"}

    def test_custom_rules(self) -> None:
        rule = RedactionRule("codename", "<hidden>")
        assert redact_fields({"codename": "orchid"}, (rule,)) == {"codename": "<hidden>"}

    @pytest.mark.parametrize(
        "raw",
        [
            [{"field_pattern": "password"}],
            [{"field_pattern": "x", "replacement": "***", "value_pattern": "y"}],
        ],
    )
    def test_validate_rules_valid(self, raw: object) -> None:
        assert validate_redaction_rules(raw).ok

    @pytest.mark.parametrize(
        "raw",
        ["bad", [1], [{}], [{"field_pattern": "["}]],
    )
    def test_validate_rules_invalid(self, raw: object) -> None:
        assert not validate_redaction_rules(raw).ok


class TestEntityAndEventPayloads:
    def test_entity_payload_valid(self) -> None:
        assert validate_entity_payload({"id": "note:n1", "title": "Note", "tags": ["a"]}).ok

    @pytest.mark.parametrize(
        "payload",
        [
            {},
            {"id": "note:n1"},
            {"id": "bad id", "title": "Note"},
            {"id": "note:n1", "title": ""},
            {"id": "note:n1", "title": "x" * 257},
            {"id": "note:n1", "title": "Note", "unknown": 1},
            {"id": "note:n1", "title": "Note", "kind": "folder"},
        ],
    )
    def test_entity_payload_invalid(self, payload: dict[str, Any]) -> None:
        assert not validate_entity_payload(payload).ok

    def test_event_payload_valid(self) -> None:
        payload = {
            "kind": "domain",
            "topic": "entity.created",
            "severity": "info",
            "entity": "note:n1",
            "fields": {"title": "Note"},
        }
        assert validate_event_payload(payload).ok

    @pytest.mark.parametrize(
        "payload",
        [
            {},
            {"kind": "domain", "topic": "a.b"},
            {"kind": "domain", "topic": "a.b", "severity": "loud"},
            {"kind": "domain", "topic": "bad!", "severity": "info"},
            {"kind": "domain", "topic": "a.b", "severity": "info", "fields": []},
            {"kind": "domain", "topic": "a.b", "severity": "info", "entity": "bad"},
        ],
    )
    def test_event_payload_invalid(self, payload: dict[str, Any]) -> None:
        assert not validate_event_payload(payload).ok

    def test_command_payload_valid(self) -> None:
        payload = {
            "id": "health",
            "title": "Health",
            "category": "system",
            "summary": "Report status",
            "requires": ["read"],
            "priority": 1,
        }
        assert validate_command_payload(payload).ok

    @pytest.mark.parametrize(
        "payload",
        [
            {},
            {"id": "x", "title": "", "category": "c", "summary": "s"},
            {"id": "x", "title": "t", "category": "c", "summary": "s", "requires": ["boss"]},
            {"id": "x", "title": "t", "category": "c", "summary": "s", "priority": "high"},
        ],
    )
    def test_command_payload_invalid(self, payload: dict[str, Any]) -> None:
        assert not validate_command_payload(payload).ok


class TestPreferenceAndSnapshotValidation:
    def test_preference_payload_valid(self) -> None:
        assert validate_preference_payload({"theme": "light"}).ok
        assert validate_preference_payload({}).ok

    @pytest.mark.parametrize(
        "payload",
        [{"theme": "neon"}, {"font": "serif"}, {"reduced_motion": "yes"}, []],
    )
    def test_preference_payload_invalid(self, payload: object) -> None:
        assert not validate_preference_payload(payload).ok

    def test_preference_payload_matches_model(self) -> None:
        payload = {"theme": "LIGHT"}
        assert validate_preference_payload(payload).ok
        assert Preference.from_dict(payload).theme == "light"

    def test_snapshot_payload_valid(self) -> None:
        payload = {
            "version": "v8",
            "entities": [],
            "documents": {},
            "preferences": {},
            "events": {},
        }
        assert validate_snapshot_payload(payload).ok

    @pytest.mark.parametrize(
        "payload",
        [
            {},
            {"version": "v8", "entities": 1},
            {"version": "v9", "entities": [], "documents": {}, "preferences": {}, "events": {}},
            {
                "version": "v8",
                "entities": [],
                "documents": {},
                "preferences": {"theme": "x"},
                "events": {},
            },
        ],
    )
    def test_snapshot_payload_invalid(self, payload: dict[str, Any]) -> None:
        assert not validate_snapshot_payload(payload).ok


class TestValidationHelpers:
    def test_issue_builder(self) -> None:
        from redscribe.v6.foundation.validation import issue

        assert issue("a", "A", "x") == ValidationIssue("a", "A", "x")

    def test_first_issue_code(self) -> None:
        assert first_issue_code([ValidationIssue("first", "A")]) == "first"
        assert first_issue_code([]) == ""

    def test_join_paths(self) -> None:
        assert join_paths("a", "", "b") == "a.b"
        assert join_paths() == ""

    def test_checksum_uses_canonical_json(self) -> None:
        assert compute_checksum({"b": 1, "a": 2}) == compute_checksum({"a": 2, "b": 1})
        assert canonical_json({"a": 1}) == '{"a":1}'

    def test_mapping_import(self) -> None:
        values: Mapping[str, int] = {"a": 1}
        assert validate_payload(values).ok
