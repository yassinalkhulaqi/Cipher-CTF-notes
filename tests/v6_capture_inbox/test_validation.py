"""Tests for structured capture inbox validation."""

from __future__ import annotations

from redscribe.v6.capture_inbox.types import (
    MAX_BATCH,
    MAX_REASON_LENGTH,
    MAX_TEXT_LENGTH,
    CaptureItem,
    ValidationIssue,
)
from redscribe.v6.capture_inbox.validation import (
    CODE_BATCH_EMPTY,
    CODE_BATCH_TOO_LARGE,
    CODE_EMPTY_TEXT,
    CODE_INVALID_KIND,
    CODE_INVALID_TAG,
    CODE_MISSING_FIELD,
    CODE_TOO_MANY,
    ValidationReport,
    first_issue_code,
    validate_action_value,
    validate_audit_entry,
    validate_batch_ids,
    validate_capture_text,
    validate_fingerprint_value,
    validate_item_id_value,
    validate_item_payload,
    validate_kind_value,
    validate_reason_value,
    validate_snapshot_payload,
    validate_state_value,
    validate_tag_value,
    validate_tags,
    validate_template_payload,
)


def sample_item_payload() -> dict[str, object]:
    item = CaptureItem(
        id="cap-000001",
        kind="url",
        text="https://example.com",
        sequence=1,
        score=93,
        fingerprint="a" * 64,
        tags=("capture",),
        metadata={"host": "example.com"},
    )
    return dict(item.as_dict())


class TestValidationReport:
    def test_accumulates_issues(self) -> None:
        report = ValidationReport()
        assert report.ok is True
        report.error("bad", "broken", "field")
        assert report.ok is False
        assert report.first() == ValidationIssue("bad", "broken", "field")
        assert report.codes() == ("bad",)
        assert report.as_dict()["ok"] is False

    def test_helpers(self) -> None:
        report = ValidationReport.of([ValidationIssue("a", "first")])
        report.check(False, "b", "second", "path")
        report.check(True, "c", "ignored")
        report.extend([ValidationIssue("d", "third")])
        report.merge(ValidationReport.of([ValidationIssue("e", "fourth")]))
        assert report.codes() == ("a", "b", "d", "e")
        error = report.as_error("custom")
        assert error.code == "custom"
        assert error.message == "first"
        details = error.as_dict()["details"]
        assert isinstance(details, dict)
        assert len(details["issues"]) == 4

    def test_empty_error_message(self) -> None:
        error = ValidationReport().as_error()
        assert error.code == "validation_failed"
        assert error.message == "Validation failed"


class TestCaptureText:
    def test_valid(self) -> None:
        assert validate_capture_text("hello").ok is True

    def test_invalid(self) -> None:
        assert validate_capture_text(5).first() is not None  # type: ignore[arg-type]
        assert validate_capture_text("  ").codes() == (CODE_EMPTY_TEXT,)
        too_long = validate_capture_text("x" * (MAX_TEXT_LENGTH + 1))
        assert too_long.ok is False


class TestEnumValidators:
    def test_kind(self) -> None:
        assert validate_kind_value("url").ok is True
        assert validate_kind_value("URL").ok is True
        assert validate_kind_value(1).ok is False
        assert validate_kind_value("banner").codes() == (CODE_INVALID_KIND,)

    def test_state(self) -> None:
        assert validate_state_value("new").ok is True
        assert validate_state_value(1).ok is False
        assert validate_state_value("lost").ok is False

    def test_action(self) -> None:
        assert validate_action_value("accept").ok is True
        assert validate_action_value(1).ok is False
        assert validate_action_value("archive").ok is False


class TestFieldValidators:
    def test_tag(self) -> None:
        assert validate_tag_value("web").ok is True
        assert validate_tag_value(1).ok is False
        assert validate_tag_value("bad tag").codes() == (CODE_INVALID_TAG,)

    def test_tags(self) -> None:
        assert validate_tags(["a", "b"]).ok is True
        assert validate_tags("a").ok is False
        assert validate_tags([f"t{index}" for index in range(30)]).codes()[0] == CODE_TOO_MANY
        report = validate_tags(["ok", "bad tag"])
        assert report.codes() == (CODE_INVALID_TAG,)
        assert report.first() is not None
        assert report.first().path == "tags[1]"

    def test_fingerprint(self) -> None:
        assert validate_fingerprint_value("a" * 64).ok is True
        assert validate_fingerprint_value("A" * 64).ok is False
        assert validate_fingerprint_value(1).ok is False

    def test_reason(self) -> None:
        assert validate_reason_value(None).ok is True
        assert validate_reason_value("why").ok is True
        assert validate_reason_value(1).ok is False
        assert validate_reason_value("x" * (MAX_REASON_LENGTH + 1)).ok is False

    def test_item_id(self) -> None:
        assert validate_item_id_value("cap-000001").ok is True
        assert validate_item_id_value("nope").ok is False
        assert validate_item_id_value(1).ok is False


class TestCompositeValidators:
    def test_item_payload(self) -> None:
        assert validate_item_payload(sample_item_payload()).ok is True
        assert validate_item_payload("x").ok is False
        missing = {"id": "cap-000001"}
        report = validate_item_payload(missing)
        assert report.codes().count(CODE_MISSING_FIELD) == 3
        unknown = {**sample_item_payload(), "extra": 1}
        assert validate_item_payload(unknown).ok is False
        broken = {
            **sample_item_payload(),
            "id": "nope",
            "sequence": 0,
            "score": 200,
            "fingerprint": "zz",
            "tags": ["bad tag"],
            "metadata": {"k": 1},
            "revision": 0,
        }
        assert validate_item_payload(broken).ok is False

    def test_template_payload(self) -> None:
        valid = {
            "id": "x.note",
            "name": "X",
            "title": "{host}",
            "tags": ["capture"],
            "sections": [{"label": "Target", "field": "url"}],
        }
        assert validate_template_payload(valid).ok is True
        assert validate_template_payload("x").ok is False
        assert validate_template_payload({}).ok is False
        bad_sections = {**valid, "sections": "nope"}
        assert validate_template_payload(bad_sections).ok is False
        bad_section_entry = {**valid, "sections": ["nope"]}
        assert validate_template_payload(bad_section_entry).ok is False
        incomplete_section = {**valid, "sections": [{"label": ""}]}
        assert validate_template_payload(incomplete_section).ok is False
        bad_kind = {**valid, "kind": "banner"}
        assert validate_template_payload(bad_kind).ok is False
        bad_template = {**valid, "id": "Bad Id"}
        assert validate_template_payload(bad_template).ok is False

    def test_batch_ids(self) -> None:
        assert validate_batch_ids(["cap-000001", "cap-000002"]).ok is True
        assert validate_batch_ids([]).codes() == (CODE_BATCH_EMPTY,)
        assert validate_batch_ids("cap-000001").ok is False
        too_many = [f"cap-{index:06d}" for index in range(MAX_BATCH + 1)]
        assert CODE_BATCH_TOO_LARGE in validate_batch_ids(too_many).codes()
        assert validate_batch_ids(["cap-000001", "cap-000001"]).ok is False
        assert validate_batch_ids(["nope"]).ok is False
        assert validate_batch_ids([1]).ok is False

    def test_audit_entry(self) -> None:
        valid = {"sequence": 1, "action": "captured", "item_id": "cap-000001"}
        assert validate_audit_entry(valid).ok is True
        assert validate_audit_entry("x").ok is False
        assert validate_audit_entry({"sequence": 0}).ok is False
        assert validate_audit_entry({"sequence": 1, "action": "x", "from_state": "bad"}).ok is False
        assert validate_audit_entry({"sequence": 1, "action": "x", "reason": 5}).ok is False

    def test_snapshot_payload(self) -> None:
        valid = {
            "sequence": 0,
            "items": [],
            "duplicates": [],
            "audit": {"entries": []},
        }
        assert validate_snapshot_payload(valid).ok is True
        assert validate_snapshot_payload("x").ok is False
        assert validate_snapshot_payload({}).codes().count(CODE_MISSING_FIELD) == 4
        broken = {
            "sequence": -1,
            "items": "nope",
            "duplicates": "nope",
            "audit": {"entries": "nope"},
        }
        assert validate_snapshot_payload(broken).ok is False
        bad_audit = {"sequence": 0, "items": [], "duplicates": [], "audit": "x"}
        assert validate_snapshot_payload(bad_audit).ok is False

    def test_first_issue_code(self) -> None:
        assert first_issue_code(()) == ""
        assert first_issue_code((ValidationIssue("a", "x"), ValidationIssue("b", "y"))) == "a"
