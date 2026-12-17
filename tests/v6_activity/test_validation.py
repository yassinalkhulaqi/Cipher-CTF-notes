"""Tests for structured activity validators."""

from __future__ import annotations

from typing import Any

import pytest

from redscribe.v6.activity.types import ActivityEvent, ActivityKind, SummaryRecord
from redscribe.v6.activity.validation import (
    CODE_DUPLICATE_SEQUENCE,
    CODE_INVALID_ACTOR,
    CODE_INVALID_CHECKSUM,
    CODE_INVALID_CURSOR,
    CODE_INVALID_DATE,
    CODE_INVALID_KIND,
    CODE_INVALID_SEQUENCE,
    CODE_INVALID_SUBJECT,
    CODE_INVALID_SUMMARY,
    CODE_MISSING_FIELD,
    CODE_NON_MONOTONIC,
    CODE_UNKNOWN_FIELD,
    describe_issues,
    first_error,
    issue_at,
    issues_as_dicts,
    require_valid,
    validate_compaction_payload,
    validate_cursor_payload,
    validate_event_mapping_list,
    validate_event_payload,
    validate_filter_payload,
    validate_retention_payload,
    validate_sequence_stream,
    validate_snapshot_payload,
    validate_summary_payload,
)


def event(sequence: int = 1) -> ActivityEvent:
    return ActivityEvent(
        sequence=sequence,
        kind=ActivityKind.CREATED,
        actor="alice",
        subject="finding:web-01",
        payload={"title": "XSS"},
        date="2026-01-05",
    )


class TestEventPayload:
    def test_valid_payload(self) -> None:
        report = validate_event_payload(
            {
                "kind": "created",
                "actor": "Alice",
                "subject": "finding:web-01",
                "payload": {"title": "XSS"},
                "severity": "warning",
                "date": "2026-01-05",
                "sequence": 3,
            }
        )
        assert report.ok
        assert report.issues == ()

    def test_requires_core_fields(self) -> None:
        report = validate_event_payload({})
        codes = [entry.code for entry in report.issues]
        assert codes.count(CODE_MISSING_FIELD) == 3
        assert report.ok is False

    def test_rejects_unknown_field(self) -> None:
        report = validate_event_payload(
            {"kind": "created", "actor": "alice", "subject": "note:a", "extra": 1}
        )
        assert any(entry.code == CODE_UNKNOWN_FIELD for entry in report.issues)
        assert any(entry.path == "event.extra" for entry in report.issues)

    def test_rejects_bad_values(self) -> None:
        report = validate_event_payload(
            {
                "kind": "teleported",
                "actor": "-bad",
                "subject": " bad subject",
                "severity": "loud",
                "date": "2026-99-01",
                "sequence": 0,
                "payload": {"bad": object()},
            }
        )
        codes = {entry.code for entry in report.issues}
        assert {
            CODE_INVALID_KIND,
            CODE_INVALID_ACTOR,
            CODE_INVALID_SUBJECT,
            CODE_INVALID_DATE,
            CODE_INVALID_SEQUENCE,
        } <= codes

    def test_boolean_sequence_is_invalid(self) -> None:
        report = validate_event_payload(
            {"kind": "created", "actor": "alice", "subject": "note:a", "sequence": True}
        )
        assert any(entry.code == CODE_INVALID_SEQUENCE for entry in report.issues)

    def test_payload_must_be_mapping(self) -> None:
        report = validate_event_payload(
            {"kind": "created", "actor": "alice", "subject": "note:a", "payload": [1, 2]}
        )
        assert any(entry.code == "invalid_type" for entry in report.issues)

    def test_payload_size_limits(self) -> None:
        big = {f"k{index}": index for index in range(65)}
        report = validate_event_payload(
            {"kind": "created", "actor": "alice", "subject": "note:a", "payload": big}
        )
        assert any(entry.code == "too_many" for entry in report.issues)

    def test_bad_checksum_shape(self) -> None:
        report = validate_event_payload(
            {"kind": "created", "actor": "alice", "subject": "note:a", "checksum": "xyz"}
        )
        assert any(entry.code == CODE_INVALID_CHECKSUM for entry in report.issues)

    def test_non_mapping_payload(self) -> None:
        report = validate_event_payload("nope")
        assert not report.ok
        assert report.issues[0].code == "invalid_type"


class TestCursorPayload:
    def test_none_and_valid(self) -> None:
        assert validate_cursor_payload(None).ok
        assert validate_cursor_payload({"after": 2, "before": 5, "limit": 10}).ok
        assert validate_cursor_payload({}).ok

    def test_unknown_field(self) -> None:
        report = validate_cursor_payload({"sequence": 1})
        assert any(entry.code == CODE_UNKNOWN_FIELD for entry in report.issues)

    def test_invalid_bounds(self) -> None:
        report = validate_cursor_payload({"after": 5, "before": 3})
        assert any(entry.code == CODE_INVALID_CURSOR for entry in report.issues)

    def test_limit_ceiling(self) -> None:
        report = validate_cursor_payload({"limit": 10_000})
        assert any(entry.code == "invalid_limit" for entry in report.issues)

    def test_non_integer(self) -> None:
        report = validate_cursor_payload({"after": "x"})
        assert any(entry.code == "invalid_type" for entry in report.issues)

    def test_non_mapping(self) -> None:
        assert not validate_cursor_payload([1, 2]).ok


class TestFilterPayload:
    def test_none_and_valid(self) -> None:
        assert validate_filter_payload(None).ok
        assert validate_filter_payload(
            {
                "kinds": ["created", "auth"],
                "actor": "Alice",
                "min_severity": "warning",
                "subject_prefix": "finding:",
                "search": "token",
            }
        ).ok

    def test_kinds_must_be_sequence(self) -> None:
        report = validate_filter_payload({"kinds": "created"})
        assert any(entry.code == "invalid_type" for entry in report.issues)

    def test_invalid_kind(self) -> None:
        report = validate_filter_payload({"kinds": ["created", "nope"]})
        assert any(entry.code == CODE_INVALID_KIND for entry in report.issues)
        assert any("kinds[1]" in entry.path for entry in report.issues)

    def test_invalid_actor_and_search(self) -> None:
        report = validate_filter_payload({"actor": "-bad", "search": "x" * 500})
        codes = {entry.code for entry in report.issues}
        assert CODE_INVALID_ACTOR in codes
        assert "invalid_value" in codes

    def test_unknown_field(self) -> None:
        report = validate_filter_payload({"topic": "x"})
        assert any(entry.code == CODE_UNKNOWN_FIELD for entry in report.issues)

    def test_from_mapping_failure_is_reported(self) -> None:
        report = validate_filter_payload({"kinds": [ActivityKind.CREATED, 5]})
        assert not report.ok


class TestSequenceStream:
    def test_valid_stream(self) -> None:
        assert validate_sequence_stream([event(1), event(2)]).ok

    def test_duplicates(self) -> None:
        report = validate_sequence_stream([event(1), event(1)])
        assert any(entry.code == CODE_DUPLICATE_SEQUENCE for entry in report.issues)

    def test_non_monotonic(self) -> None:
        report = validate_sequence_stream([event(2), event(1)])
        assert any(entry.code == CODE_NON_MONOTONIC for entry in report.issues)
        assert validate_sequence_stream([event(2), event(1)], require_monotonic=False).ok

    def test_non_event_entry(self) -> None:
        report = validate_sequence_stream([event(1), "nope"])
        assert any(entry.code == "invalid_type" for entry in report.issues)

    def test_checksum_verification(self) -> None:
        original = event(1)
        tampered = ActivityEvent(
            sequence=1,
            kind=original.kind,
            actor=original.actor,
            subject=original.subject,
            payload={"other": True},
            date=original.date,
        )
        # A forged checksum cannot be constructed through the model, so verify
        # the stream accepts only events whose checksum matches their content.
        assert tampered.verify()
        object.__setattr__(tampered, "checksum", "0" * 64)
        report = validate_sequence_stream([tampered])
        assert any(entry.code == CODE_INVALID_CHECKSUM for entry in report.issues)


class TestSummaryPayload:
    def _summary(self) -> dict[str, Any]:
        return SummaryRecord(
            first_sequence=1,
            last_sequence=2,
            count=1,
            by_kind={"created": 1},
            by_actor={"alice": 1},
            by_severity={"info": 1},
        ).as_dict()

    def test_valid_summary(self) -> None:
        assert validate_summary_payload(self._summary()).ok

    def test_missing_fields(self) -> None:
        report = validate_summary_payload({"count": 1})
        codes = [entry.code for entry in report.issues]
        assert codes.count(CODE_MISSING_FIELD) == 2

    def test_invalid_summary(self) -> None:
        raw = {**self._summary(), "count": 9}
        report = validate_summary_payload(raw)
        assert any(entry.code == CODE_INVALID_SUMMARY for entry in report.issues)

    def test_checksum_mismatch(self) -> None:
        raw = {**self._summary(), "checksum": "0" * 64}
        report = validate_summary_payload(raw)
        assert any(entry.code == CODE_INVALID_CHECKSUM for entry in report.issues)

    def test_non_mapping(self) -> None:
        assert not validate_summary_payload(4).ok


class TestOptionPayloads:
    def test_compaction_none_and_valid(self) -> None:
        assert validate_compaction_payload(None).ok
        assert validate_compaction_payload({"keep_last": 5, "segment_size": 2}).ok

    def test_compaction_invalid(self) -> None:
        assert not validate_compaction_payload({"keep_last": -1}).ok
        assert not validate_compaction_payload({"segment_size": 0}).ok
        assert not validate_compaction_payload({"keep_last": "x"}).ok
        assert not validate_compaction_payload({"unknown": 1}).ok
        assert not validate_compaction_payload([]).ok

    def test_retention_none_and_valid(self) -> None:
        assert validate_retention_payload(None).ok
        assert validate_retention_payload(
            {"keep_last": 10, "max_events": 50, "segment_size": 5, "max_summaries": 2}
        ).ok

    def test_retention_invalid(self) -> None:
        assert not validate_retention_payload({"max_events": 0}).ok
        assert not validate_retention_payload({"keep_last": -2}).ok
        assert not validate_retention_payload({"extra": 1}).ok
        assert not validate_retention_payload("nope").ok


class TestSnapshotPayload:
    def _snapshot(self) -> dict[str, Any]:
        summary = SummaryRecord(
            first_sequence=1,
            last_sequence=1,
            count=1,
            by_kind={"created": 1},
            by_actor={"alice": 1},
            by_severity={"info": 1},
        )
        return {
            "events": [event(2).as_dict()],
            "summaries": [summary.as_dict()],
        }

    def test_valid_snapshot(self) -> None:
        assert validate_snapshot_payload(self._snapshot()).ok

    def test_missing_sections(self) -> None:
        report = validate_snapshot_payload({})
        codes = [entry.code for entry in report.issues]
        assert codes.count(CODE_MISSING_FIELD) == 2

    def test_invalid_event_entry(self) -> None:
        report = validate_snapshot_payload({"events": [{"sequence": 1}], "summaries": []})
        assert not report.ok

    def test_event_not_mapping(self) -> None:
        report = validate_snapshot_payload({"events": [1], "summaries": []})
        assert any(entry.code == "invalid_type" for entry in report.issues)

    def test_sections_must_be_sequences(self) -> None:
        report = validate_snapshot_payload({"events": "nope", "summaries": 1})
        assert not report.ok

    def test_duplicate_sequence_events(self) -> None:
        raw = {
            "events": [event(2).as_dict(), event(2).as_dict()],
            "summaries": [],
        }
        report = validate_snapshot_payload(raw)
        assert any(entry.code == CODE_DUPLICATE_SEQUENCE for entry in report.issues)

    def test_invalid_summary_entry(self) -> None:
        report = validate_snapshot_payload({"events": [], "summaries": [{"count": 1}]})
        assert not report.ok

    def test_non_mapping(self) -> None:
        assert not validate_snapshot_payload("snapshot").ok


class TestEventMappingList:
    def test_valid_entries(self) -> None:
        report, parsed = validate_event_mapping_list(
            [
                {
                    "sequence": 1,
                    "kind": "created",
                    "actor": "alice",
                    "subject": "note:a",
                },
                {
                    "sequence": 2,
                    "kind": "auth",
                    "actor": "bob",
                    "subject": "user:bob",
                    "severity": "warning",
                    "date": "2026-01-05",
                },
            ]
        )
        assert report.ok
        assert [item.sequence for item in parsed] == [1, 2]
        assert parsed[1].severity.value == "warning"

    def test_rejects_non_sequence(self) -> None:
        report, parsed = validate_event_mapping_list("nope")
        assert not report.ok
        assert parsed == ()

    def test_invalid_entry_is_reported_and_skipped(self) -> None:
        report, parsed = validate_event_mapping_list(
            [
                {"sequence": 1, "kind": "created", "actor": "alice", "subject": "note:a"},
                {"sequence": 2, "kind": "nope", "actor": "alice", "subject": "note:a"},
            ]
        )
        assert not report.ok
        assert len(parsed) == 1


class TestReportHelpers:
    def test_first_error(self) -> None:
        report = validate_event_payload({})
        first = first_error(report)
        assert first is not None
        assert first.code == CODE_MISSING_FIELD
        assert (
            first_error(
                validate_event_payload({"kind": "created", "actor": "alice", "subject": "note:a"})
            )
            is None
        )

    def test_require_valid(self) -> None:
        require_valid(
            validate_event_payload({"kind": "created", "actor": "alice", "subject": "note:a"})
        )
        with pytest.raises(ValueError, match="Invalid activity payload"):
            require_valid(validate_event_payload({}))

    def test_describe_and_dicts(self) -> None:
        report = validate_event_payload({})
        text = describe_issues(report)
        assert "missing_field" in text
        rendered = issues_as_dicts(report)
        assert all(set(entry) == {"code", "message", "path"} for entry in rendered)

    def test_issue_at(self) -> None:
        issue = issue_at("invalid_kind", "Unknown kind", "event.kind")
        assert issue.code == "invalid_kind"
        assert issue.path == "event.kind"
