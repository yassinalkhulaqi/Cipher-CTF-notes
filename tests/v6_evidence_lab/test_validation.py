"""Tests for evidence lab validators and reports."""

from __future__ import annotations

import pytest

from redscribe.v6.evidence_lab.validation import (
    CODE_DUPLICATE,
    CODE_INVALID_ACTION,
    CODE_INVALID_DIGEST,
    CODE_INVALID_KIND,
    CODE_INVALID_PATTERN,
    CODE_INVALID_TYPE,
    CODE_INVALID_VALUE,
    CODE_MISSING_FIELD,
    CODE_OUT_OF_RANGE,
    CODE_TOO_LONG,
    CODE_UNKNOWN_FIELD,
    ValidationReport,
    issue,
    validate_action,
    validate_actor,
    validate_bundle,
    validate_bundle_item,
    validate_bundle_pair,
    validate_byte_range,
    validate_custody_event,
    validate_custody_log,
    validate_digest,
    validate_entropy_options,
    validate_inspect_request,
    validate_kind,
    validate_note,
    validate_preview_options,
    validate_row_width,
    validate_secret_rule,
    validate_secret_rules,
    validate_strings_options,
)

DIGEST = "a" * 64


class TestValidationReport:
    def test_accumulates_and_views(self) -> None:
        report = ValidationReport()
        assert report.ok
        assert report.first() is None
        assert report.first_error() is None
        report.error("bad", "Bad value", "a.b")
        report.warning("warn", "Careful", "c")
        assert not report.ok
        assert report.codes() == ("bad", "warn")
        assert len(report.errors) == 1
        assert len(report.warnings) == 1
        assert report.first() is not None
        assert report.first_error() is not None
        details = report.as_details()
        assert details[0]["path"] == "a.b"
        assert report.as_dict()["errors"] == 1

    def test_merge_extend_and_check(self) -> None:
        left = ValidationReport().error("a", "first")
        right = ValidationReport().error("b", "second")
        merged = left.merge(right)
        assert merged.codes() == ("a", "b")
        assert not merged.check(False, "c", "third")
        assert merged.codes() == ("a", "b", "c")
        assert merged.check(True, "d", "unused")
        assert ValidationReport.of([issue("x", "y")]).codes() == ("x",)

    def test_issue_helper(self) -> None:
        entry = issue("code", "message", "path", "warning")
        assert entry.severity == "warning"
        assert not entry.is_error


class TestScalarValidators:
    @pytest.mark.parametrize("width", [1, 8, 16, 32, 64])
    def test_row_width_accepts_valid(self, width: int) -> None:
        assert validate_row_width(width).ok

    @pytest.mark.parametrize("width", [0, 65, -4])
    def test_row_width_rejects_out_of_range(self, width: int) -> None:
        report = validate_row_width(width)
        assert [entry.code for entry in report.errors] == [CODE_OUT_OF_RANGE]

    def test_row_width_rejects_non_integer(self) -> None:
        assert validate_row_width("16").codes() == (CODE_INVALID_TYPE,)
        assert validate_row_width(True).codes() == (CODE_INVALID_TYPE,)

    def test_byte_range(self) -> None:
        assert validate_byte_range(0, None, 10).ok
        assert validate_byte_range(4, 6, 10).ok
        assert validate_byte_range(10, 0, 10).ok
        assert validate_byte_range(11, None, 10).codes() == (CODE_OUT_OF_RANGE,)
        assert validate_byte_range(-1, None, 10).codes() == (CODE_OUT_OF_RANGE,)
        assert validate_byte_range(8, 5, 10).codes() == (CODE_OUT_OF_RANGE,)
        assert validate_byte_range(0, -1, 10).codes() == (CODE_OUT_OF_RANGE,)
        assert validate_byte_range("0", None, 10).codes() == (CODE_INVALID_TYPE,)
        assert validate_byte_range(0, "1", 10).codes() == (CODE_INVALID_TYPE,)

    def test_strings_options(self) -> None:
        assert validate_strings_options().ok
        assert validate_strings_options(2, 1, "utf8").ok
        assert validate_strings_options(1).codes() == (CODE_OUT_OF_RANGE,)
        assert validate_strings_options(129).codes() == (CODE_OUT_OF_RANGE,)
        assert validate_strings_options(4, 0).codes() == (CODE_OUT_OF_RANGE,)
        assert validate_strings_options(4, 4, "latin1").codes() == (CODE_INVALID_VALUE,)
        assert validate_strings_options("4").codes() == (CODE_INVALID_TYPE,)

    def test_entropy_and_preview_options(self) -> None:
        assert validate_entropy_options(16).ok
        assert validate_entropy_options(8).codes() == (CODE_OUT_OF_RANGE,)
        assert validate_entropy_options("16").codes() == (CODE_INVALID_TYPE,)
        assert validate_preview_options(1).ok
        assert validate_preview_options(0).codes() == (CODE_OUT_OF_RANGE,)
        assert validate_preview_options("1").codes() == (CODE_INVALID_TYPE,)

    def test_digest(self) -> None:
        assert validate_digest(DIGEST).ok
        assert validate_digest("A" * 64).codes() == (CODE_INVALID_DIGEST,)
        assert validate_digest("a" * 63).codes() == (CODE_INVALID_DIGEST,)
        assert validate_digest(42).codes() == (CODE_INVALID_TYPE,)
        assert validate_digest("a" * 40, length=40).ok

    def test_actor_and_note(self) -> None:
        assert validate_actor("analyst").ok
        assert validate_actor("  ").codes() == (CODE_INVALID_VALUE,)
        assert validate_actor("x" * 121).codes() == (CODE_TOO_LONG,)
        assert validate_actor("bad\x00actor").codes() == (CODE_INVALID_VALUE,)
        assert validate_actor(3).codes() == (CODE_INVALID_TYPE,)
        assert validate_note(None).ok
        assert validate_note("line\nnote\tok").ok
        assert validate_note("x" * 2001).codes() == (CODE_TOO_LONG,)
        assert validate_note("bell\x07").codes() == (CODE_INVALID_VALUE,)
        assert validate_note(3).codes() == (CODE_INVALID_TYPE,)

    def test_action_and_kind(self) -> None:
        assert validate_action("registered").ok
        assert validate_action("nope").codes() == (CODE_INVALID_ACTION,)
        assert validate_action(1).codes() == (CODE_INVALID_TYPE,)
        assert validate_kind("png").ok
        assert validate_kind("nope").codes() == (CODE_INVALID_KIND,)
        assert validate_kind(1).codes() == (CODE_INVALID_TYPE,)


class TestCustodyValidation:
    def test_valid_event(self) -> None:
        report = validate_custody_event(
            {"actor": "analyst", "action": "hashed", "digest": DIGEST, "note": "ok"}
        )
        assert report.ok

    def test_missing_and_unknown_fields(self) -> None:
        report = validate_custody_event({"actor": "a", "extra": 1})
        codes = report.codes()
        assert CODE_MISSING_FIELD in codes
        assert CODE_UNKNOWN_FIELD in codes

    def test_invalid_values(self) -> None:
        report = validate_custody_event({"actor": "", "action": "x", "digest": "short"})
        codes = report.codes()
        assert CODE_INVALID_VALUE in codes
        assert CODE_INVALID_ACTION in codes
        assert CODE_INVALID_DIGEST in codes

    def test_non_mapping(self) -> None:
        assert validate_custody_event("raw").codes() == (CODE_INVALID_TYPE,)

    def test_custody_log_payload(self) -> None:
        event = {
            "sequence": 1,
            "actor": "a",
            "action": "registered",
            "digest": DIGEST,
            "previous": "0" * 64,
            "chain": DIGEST,
        }
        assert validate_custody_log({"events": [event]}).ok
        bad = dict(event)
        del bad["chain"]
        report = validate_custody_log({"events": [bad]})
        assert CODE_MISSING_FIELD in report.codes()
        assert validate_custody_log({"events": "nope"}).codes() == (CODE_INVALID_TYPE,)
        assert validate_custody_log({"events": [1]}).codes() == (CODE_INVALID_TYPE,)
        assert validate_custody_log(None).codes() == (CODE_INVALID_TYPE,)


class TestBundleValidation:
    def test_valid_item_and_bundle(self) -> None:
        item = {"name": "capture.pcap", "digest": DIGEST, "size": 4, "kind": "text"}
        assert validate_bundle_item(item).ok
        assert validate_bundle({"name": "case", "items": [item]}).ok

    def test_item_errors(self) -> None:
        report = validate_bundle_item(
            {"name": "", "digest": "bad", "size": -1, "kind": "nope", "extra": True}
        )
        codes = report.codes()
        assert CODE_INVALID_VALUE in codes
        assert CODE_INVALID_DIGEST in codes
        assert CODE_INVALID_KIND in codes
        assert CODE_UNKNOWN_FIELD in codes
        assert validate_bundle_item("item").codes() == (CODE_INVALID_TYPE,)
        assert validate_bundle_item({}).codes().count(CODE_MISSING_FIELD) == 3

    def test_bundle_errors(self) -> None:
        assert validate_bundle(None).codes() == (CODE_INVALID_TYPE,)
        assert validate_bundle({}).codes() == (CODE_MISSING_FIELD,)
        assert validate_bundle({"name": "x", "items": "nope"}).codes() == (CODE_INVALID_TYPE,)
        duplicate = {
            "name": "x",
            "items": [
                {"name": "a", "digest": DIGEST, "size": 1},
                {"name": "a", "digest": DIGEST, "size": 1},
            ],
        }
        assert CODE_DUPLICATE in validate_bundle(duplicate).codes()
        assert CODE_UNKNOWN_FIELD in validate_bundle({"name": "x", "zzz": 1}).codes()

    def test_bundle_pair(self) -> None:
        bundle = {"name": "x", "items": []}
        assert validate_bundle_pair({"before": bundle, "after": bundle}).ok
        report = validate_bundle_pair({"before": bundle})
        assert [entry.path for entry in report.errors] == ["bundles.after"]


class TestSecretRuleValidation:
    def test_rules(self) -> None:
        assert validate_secret_rules([{"name": "k", "pattern": r"AKIA[0-9A-Z]{4}"}]).ok
        assert validate_secret_rule({"name": "k", "pattern": "("}).codes() == (
            CODE_INVALID_PATTERN,
        )
        assert validate_secret_rule({}).codes().count(CODE_MISSING_FIELD) == 2
        assert validate_secret_rules("nope").codes() == (CODE_INVALID_TYPE,)
        duplicate = [
            {"name": "k", "pattern": "a"},
            {"name": "k", "pattern": "b"},
        ]
        assert CODE_DUPLICATE in validate_secret_rules(duplicate).codes()


class TestInspectRequestValidation:
    def test_valid(self) -> None:
        assert validate_inspect_request({"data": b"x", "width": 16}).ok
        assert validate_inspect_request({"hex": "00ff"}).ok
        assert validate_inspect_request(
            {
                "text": "hello",
                "string_min": 4,
                "entropy_window": 64,
                "preview_limit": 32,
                "encoding": "utf8",
            }
        ).ok

    def test_source_errors(self) -> None:
        assert validate_inspect_request({}).codes() == (CODE_MISSING_FIELD,)
        assert validate_inspect_request({"hex": "00", "text": "x"}).codes() == (CODE_INVALID_VALUE,)

    def test_option_errors(self) -> None:
        report = validate_inspect_request(
            {"data": b"x", "width": 0, "string_min": 1, "entropy_window": 1, "preview_limit": 0}
        )
        codes = report.codes()
        assert codes.count(CODE_OUT_OF_RANGE) == 4
        assert validate_inspect_request({"data": b"x", "zzz": 1}).codes() == (CODE_UNKNOWN_FIELD,)
        assert validate_inspect_request({"data": b"x", "offset": "0"}).codes() == (
            CODE_INVALID_TYPE,
        )
        assert validate_inspect_request(None).codes() == (CODE_INVALID_TYPE,)
