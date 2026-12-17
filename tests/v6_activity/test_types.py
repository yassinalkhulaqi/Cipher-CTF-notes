"""Tests for the immutable activity models and parsers."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import date

import pytest

from redscribe.v6.activity.types import (
    HEAT_LEVELS,
    MAX_PAGE_LIMIT,
    MAX_SEARCH_LENGTH,
    ActivityCursor,
    ActivityDigest,
    ActivityEvent,
    ActivityFilter,
    ActivityGrouping,
    ActivityHeatmap,
    ActivityKind,
    ActivityPage,
    ActivityStats,
    CompactionResult,
    DigestTopActor,
    GroupCount,
    GroupField,
    HeatCell,
    MergeConflict,
    MergeReport,
    ReplayReport,
    RetentionPolicy,
    SequenceGap,
    SummaryRecord,
    add_days,
    format_date,
    heat_level,
    normalize_actor,
    normalize_search,
    normalize_subject,
    normalize_subject_prefix,
    parse_date_text,
    stable_checksum,
    summarize_payload,
    summarize_payload_keys,
    weekday_index,
)
from redscribe.v6.foundation.types import Severity


def make_event(
    sequence: int = 1,
    kind: str = "created",
    actor: str = "alice",
    subject: str = "finding:web-01",
    payload: dict[str, object] | None = None,
    severity: str = "info",
    date_text: str = "",
) -> ActivityEvent:
    return ActivityEvent(
        sequence=sequence,
        kind=ActivityKind.parse(kind),
        actor=actor,
        subject=subject,
        payload={} if payload is None else payload,
        severity=Severity.parse(severity),
        date=date_text,
    )


class TestEnums:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("created", ActivityKind.CREATED),
            ("UPDATED", ActivityKind.UPDATED),
            (" deleted ", ActivityKind.DELETED),
            ("VIEWED", ActivityKind.VIEWED),
            ("executed", ActivityKind.EXECUTED),
            ("FLAGGED", ActivityKind.FLAGGED),
            ("resolved", ActivityKind.RESOLVED),
            ("AUTH", ActivityKind.AUTH),
            ("export", ActivityKind.EXPORT),
            ("SYSTEM", ActivityKind.SYSTEM),
        ],
    )
    def test_activity_kind_parse(self, raw: str, expected: ActivityKind) -> None:
        assert ActivityKind.parse(raw) is expected
        assert ActivityKind.parse(expected) is expected
        assert expected.as_dict() == expected.value

    def test_activity_kind_rejects_unknown(self) -> None:
        with pytest.raises(ValueError, match="Unknown activity kind"):
            ActivityKind.parse("teleported")

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("actor", GroupField.ACTOR),
            ("KIND", GroupField.KIND),
            (" subject ", GroupField.SUBJECT),
            ("Severity", GroupField.SEVERITY),
        ],
    )
    def test_group_field_parse(self, raw: str, expected: GroupField) -> None:
        assert GroupField.parse(raw) is expected
        assert GroupField.parse(expected) is expected

    def test_group_field_rejects_unknown(self) -> None:
        with pytest.raises(ValueError, match="Unknown group field"):
            GroupField.parse("payload")


class TestParsers:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("Alice", "alice"),
            ("  alice   smith ", "alice smith"),
            ("scanner", "scanner"),
            ("agent_7", "agent_7"),
            ("user@host", "user@host"),
        ],
    )
    def test_normalize_actor(self, raw: str, expected: str) -> None:
        assert normalize_actor(raw) == expected

    @pytest.mark.parametrize("raw", ["", "   ", "-bad", "a" * 65, "héllo", 7])
    def test_normalize_actor_rejects(self, raw: object) -> None:
        with pytest.raises(ValueError):
            normalize_actor(raw)

    @pytest.mark.parametrize(
        "raw",
        ["finding:web-01", "note/intro", "engagement:acme/2026", "system", "a.b_c:d-e"],
    )
    def test_normalize_subject_accepts(self, raw: str) -> None:
        assert normalize_subject(f"  {raw}  ") == raw

    @pytest.mark.parametrize("raw", ["", ":leading", "space inside", "x" * 161, 3])
    def test_normalize_subject_rejects(self, raw: object) -> None:
        with pytest.raises(ValueError):
            normalize_subject(raw)

    def test_normalize_subject_prefix(self) -> None:
        assert normalize_subject_prefix(None) == ""
        assert normalize_subject_prefix("  ") == ""
        assert normalize_subject_prefix(" finding: ") == "finding:"
        with pytest.raises(ValueError):
            normalize_subject_prefix("bad prefix")

    def test_normalize_search(self) -> None:
        assert normalize_search(None) == ""
        assert normalize_search("  Bearer Token ") == "bearer token"
        with pytest.raises(ValueError, match="at most"):
            normalize_search("x" * (MAX_SEARCH_LENGTH + 1))
        with pytest.raises(ValueError, match="control"):
            normalize_search("bad\x00text")

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("2026-01-05", date(2026, 1, 5)),
            ("2024-02-29", date(2024, 2, 29)),
            (" 2026-12-31 ", date(2026, 12, 31)),
        ],
    )
    def test_parse_date_text(self, raw: str, expected: date) -> None:
        assert parse_date_text(raw) == expected

    @pytest.mark.parametrize("raw", ["", "2026-1-5", "2026-13-01", "2026-02-30", "today", 5])
    def test_parse_date_text_rejects(self, raw: object) -> None:
        with pytest.raises(ValueError, match="Invalid ISO date"):
            parse_date_text(raw)

    def test_date_helpers(self) -> None:
        assert format_date(date(2026, 1, 5)) == "2026-01-05"
        assert weekday_index(date(2026, 1, 5)) == 0  # Monday
        assert weekday_index(date(2026, 1, 11)) == 6  # Sunday
        assert add_days(date(2026, 1, 5), 7) == date(2026, 1, 12)
        assert add_days(date(2026, 1, 5), -5) == date(2025, 12, 31)

    def test_stable_checksum_is_order_independent(self) -> None:
        left = stable_checksum({"b": 2, "a": 1})
        right = stable_checksum({"a": 1, "b": 2})
        assert left == right
        assert len(left) == 64
        assert stable_checksum([1, 2]) != stable_checksum([2, 1])

    def test_summarize_payload_is_sorted_and_bounded(self) -> None:
        summary = summarize_payload({"zeta": 1, "alpha": "text", "beta": True})
        assert summary == "alpha=text, beta=true, zeta=1"
        assert summarize_payload_keys({"b": 1, "a": 2}) == ("a", "b")
        long = summarize_payload({"key": "x" * 200}, limit=20)
        assert len(long) == 20
        assert long.endswith("…")
        assert summarize_payload({"k": 1}, limit=0) == ""


class TestActivityEvent:
    def test_builds_normalized_event(self) -> None:
        event = make_event(actor="  Alice ", subject=" finding:web-01 ", severity="warning")
        assert event.sequence == 1
        assert event.kind is ActivityKind.CREATED
        assert event.actor == "alice"
        assert event.subject == "finding:web-01"
        assert event.severity is Severity.WARNING
        assert event.payload == {}
        assert event.date == ""
        assert not event.has_date
        assert event.day() is None

    def test_checksum_is_deterministic_and_verifies(self) -> None:
        left = make_event(payload={"a": 1})
        right = make_event(payload={"a": 1})
        assert left.checksum == right.checksum
        assert left.verify()
        assert len(left.checksum) == 64
        assert left.compute_checksum() == left.checksum

    def test_checksum_changes_with_content(self) -> None:
        base = make_event()
        assert base.checksum != make_event(sequence=2).checksum
        assert base.checksum != make_event(severity="error").checksum
        assert base.checksum != make_event(payload={"x": 1}).checksum
        assert base.checksum != make_event(date_text="2026-01-05").checksum

    def test_explicit_checksum_must_match(self) -> None:
        event = make_event()
        with pytest.raises(ValueError, match="Checksum mismatch"):
            ActivityEvent(
                sequence=1,
                kind=event.kind,
                actor=event.actor,
                subject=event.subject,
                checksum="0" * 64,
            )
        restored = ActivityEvent.from_dict(event.as_dict())
        assert restored == event

    def test_event_is_frozen_and_slotted(self) -> None:
        event = make_event()
        with pytest.raises(FrozenInstanceError):
            event.sequence = 9  # type: ignore[misc]
        assert not hasattr(event, "__dict__")
        assert isinstance(event.payload, dict)
        event.payload["mutated"] = True
        assert event.payload == {"mutated": True}

    @pytest.mark.parametrize("sequence", [0, -1, True, "1", 1.5])
    def test_rejects_bad_sequence(self, sequence: object) -> None:
        with pytest.raises(ValueError, match="positive integer"):
            ActivityEvent(
                sequence=sequence,  # type: ignore[arg-type]
                kind=ActivityKind.CREATED,
                actor="alice",
                subject="note:a",
            )

    def test_rejects_bad_payload(self) -> None:
        with pytest.raises(ValueError, match="mapping"):
            ActivityEvent(
                sequence=1,
                kind=ActivityKind.CREATED,
                actor="alice",
                subject="note:a",
                payload=[("a", 1)],  # type: ignore[arg-type]
            )
        with pytest.raises(ValueError, match="JSON-serializable"):
            ActivityEvent(
                sequence=1,
                kind=ActivityKind.CREATED,
                actor="alice",
                subject="note:a",
                payload={"bad": object()},
            )

    def test_rejects_bad_date(self) -> None:
        with pytest.raises(ValueError, match="Invalid ISO date"):
            make_event(date_text="2026-99-01")

    def test_summary_and_helpers(self) -> None:
        event = make_event(payload={"title": "Reflected XSS", "cvss": 6.1})
        assert event.summary == "cvss=6.1, title=Reflected XSS"
        assert event.is_at_least("info")
        assert event.is_at_least(Severity.INFO)
        dated = event.with_date("2026-01-05")
        assert dated.date == "2026-01-05"
        assert dated.has_date
        assert dated.day() == date(2026, 1, 5)
        louder = event.with_severity("error")
        assert louder.severity is Severity.ERROR
        assert louder.sequence == event.sequence
        assert louder.checksum != event.checksum
        assert not event.is_at_least("warning")

    def test_content_and_as_dict(self) -> None:
        event = make_event(payload={"a": 1}, date_text="2026-01-05")
        content = event.content()
        assert content["kind"] == "created"
        assert content["severity"] == "info"
        assert content["date"] == "2026-01-05"
        rendered = event.as_dict()
        assert rendered["checksum"] == event.checksum
        assert rendered["summary"] == "a=1"
        assert rendered["payload"] == {"a": 1}

    def test_from_dict_requires_fields(self) -> None:
        with pytest.raises(ValueError, match="Missing event field"):
            ActivityEvent.from_dict({"sequence": 1, "kind": "created"})
        with pytest.raises(ValueError, match="mapping"):
            ActivityEvent.from_dict(["not", "a", "mapping"])  # type: ignore[arg-type]


class TestActivityCursor:
    def test_defaults(self) -> None:
        cursor = ActivityCursor()
        assert cursor.after == 0
        assert cursor.before is None
        assert cursor.limit == 50
        assert cursor.as_dict() == {"after": 0, "before": None, "limit": 50}

    @pytest.mark.parametrize(
        ("after", "before", "limit"),
        [(-1, None, 50), (0, None, 0), (0, None, MAX_PAGE_LIMIT + 1), (5, 5, 10), (5, 3, 10)],
    )
    def test_rejects_invalid(self, after: int, before: int | None, limit: int) -> None:
        with pytest.raises(ValueError):
            ActivityCursor(after=after, before=before, limit=limit)

    def test_matches_bounds(self) -> None:
        cursor = ActivityCursor(after=2, before=5, limit=10)
        assert not cursor.matches(make_event(sequence=2))
        assert cursor.matches(make_event(sequence=3))
        assert cursor.matches(make_event(sequence=4))
        assert not cursor.matches(make_event(sequence=5))

    def test_navigation(self) -> None:
        cursor = ActivityCursor(after=2, limit=10)
        advanced = cursor.advanced(7)
        assert advanced.after == 7
        assert cursor.advanced(1).after == 2
        assert advanced.with_limit(3).limit == 3
        rewound = advanced.rewind_before(5)
        assert rewound.after == 0
        assert rewound.before == 5
        assert advanced.rewind_before(0).before == 1

    def test_rejects_non_integer(self) -> None:
        with pytest.raises(ValueError):
            ActivityCursor(after=True)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            ActivityCursor(before="4")  # type: ignore[arg-type]


class TestActivityPage:
    def test_navigation_cursors(self) -> None:
        page = ActivityPage(
            items=(make_event(3), make_event(4)),
            cursor=ActivityCursor(after=2, limit=2),
            total=5,
            has_more=True,
        )
        assert page.returned == 2
        assert page.sequences == (3, 4)
        assert page.next_cursor == ActivityCursor(after=4, limit=2)
        assert page.previous_cursor == ActivityCursor(after=0, before=3, limit=2)
        rendered = page.as_dict()
        assert rendered["has_more"] is True
        assert rendered["next"] == {"after": 4, "before": None, "limit": 2}

    def test_last_page_has_no_next(self) -> None:
        page = ActivityPage(
            items=(make_event(9),),
            cursor=ActivityCursor(after=8),
            total=1,
            has_more=False,
        )
        assert page.next_cursor is None
        assert page.previous_cursor is not None

    def test_empty_page(self) -> None:
        page = ActivityPage(items=(), cursor=ActivityCursor(), total=0, has_more=False)
        assert page.next_cursor is None
        assert page.previous_cursor is None

    def test_rejects_negative_total(self) -> None:
        with pytest.raises(ValueError):
            ActivityPage(items=(), cursor=ActivityCursor(), total=-1, has_more=False)


class TestSequenceGap:
    def test_count_and_merge(self) -> None:
        gap = SequenceGap(start=3, end=5)
        assert gap.count == 3
        assert gap.as_dict() == {"start": 3, "end": 5, "count": 3}
        assert gap.merge(SequenceGap(6, 8)) == SequenceGap(3, 8)
        assert gap.merge(SequenceGap(1, 3)) == SequenceGap(1, 5)

    def test_merge_requires_overlap(self) -> None:
        with pytest.raises(ValueError):
            SequenceGap(1, 2).merge(SequenceGap(5, 6))

    @pytest.mark.parametrize(("start", "end"), [(0, 1), (3, 2)])
    def test_rejects_invalid(self, start: int, end: int) -> None:
        with pytest.raises(ValueError):
            SequenceGap(start=start, end=end)


class TestActivityFilter:
    def test_empty_matches_everything(self) -> None:
        criteria = ActivityFilter()
        assert criteria.is_empty
        assert criteria.matches(make_event())
        assert criteria.describe() == "all events"

    def test_kind_actor_and_severity(self) -> None:
        criteria = ActivityFilter(
            kinds=frozenset({"created", "updated"}),
            actor="Alice",
            min_severity="warning",
        )
        assert not criteria.is_empty
        assert criteria.matches(make_event(severity="error"))
        assert not criteria.matches(make_event(severity="info"))
        assert not criteria.matches(make_event(actor="bob", severity="error"))
        assert not criteria.matches(make_event(kind="export", severity="error"))
        assert "actor=alice" in criteria.describe()
        assert "severity>=warning" in criteria.describe()

    def test_subject_prefix_and_search(self) -> None:
        prefix = ActivityFilter(subject_prefix="finding:")
        assert prefix.matches(make_event(subject="finding:web-01"))
        assert not prefix.matches(make_event(subject="note:web-01"))
        search = ActivityFilter(search="BEARER")
        assert search.matches(make_event(payload={"token": "bearer abc"}))
        assert not search.matches(make_event(payload={"token": "basic abc"}))
        assert search.as_dict()["search"] == "bearer"

    def test_from_mapping(self) -> None:
        criteria = ActivityFilter.from_mapping(
            {
                "kinds": ["created", "AUTH"],
                "actor": "Bob",
                "min_severity": "error",
                "subject_prefix": "user:",
                "search": "login",
            }
        )
        assert criteria.kinds == frozenset({ActivityKind.CREATED, ActivityKind.AUTH})
        assert criteria.actor == "bob"
        assert criteria.min_severity is Severity.ERROR
        single = ActivityFilter.from_mapping({"kinds": "created"})
        assert single.kinds == frozenset({ActivityKind.CREATED})
        with pytest.raises(ValueError):
            ActivityFilter.from_mapping(["not", "a", "mapping"])  # type: ignore[arg-type]

    def test_with_kinds(self) -> None:
        criteria = ActivityFilter(actor="alice", search="x")
        updated = criteria.with_kinds(["auth"])
        assert updated.kinds == frozenset({ActivityKind.AUTH})
        assert updated.actor == "alice"
        assert updated.search == "x"


class TestGroupModels:
    def test_group_count(self) -> None:
        group = GroupCount(
            key="alice",
            count=3,
            first_sequence=2,
            last_sequence=9,
            by_severity={"info": 2, "error": 1},
        )
        assert group.span == 7
        assert group.as_dict()["by_severity"] == {"info": 2, "error": 1}
        with pytest.raises(ValueError):
            GroupCount(key="", count=1, first_sequence=1, last_sequence=1)
        with pytest.raises(ValueError):
            GroupCount(key="a", count=0, first_sequence=1, last_sequence=1)
        with pytest.raises(ValueError):
            GroupCount(key="a", count=1, first_sequence=5, last_sequence=2)

    def test_grouping(self) -> None:
        grouping = ActivityGrouping(
            field=GroupField.ACTOR,
            groups=(
                GroupCount(key="alice", count=2, first_sequence=1, last_sequence=2),
                GroupCount(key="bob", count=5, first_sequence=3, last_sequence=8),
            ),
            total=7,
        )
        assert grouping.keys() == ("alice", "bob")
        assert grouping.top(1)[0].key == "bob"
        assert grouping.count_for("alice") == 2
        assert grouping.count_for("carol") == 0
        assert grouping.as_dict()["field"] == "actor"

    def test_grouping_total_must_match(self) -> None:
        with pytest.raises(ValueError, match="total"):
            ActivityGrouping(field="actor", groups=(), total=1)


class TestHeatModels:
    def test_heat_level_scale(self) -> None:
        assert heat_level(0, 10) == 0
        assert heat_level(1, 10) == 1
        assert heat_level(5, 10) == 2
        assert heat_level(10, 10) == HEAT_LEVELS
        assert heat_level(3, 0) == 0

    def test_heat_cell(self) -> None:
        cell = HeatCell(
            date="2026-01-05",
            count=2,
            level=1,
            first_sequence=1,
            last_sequence=4,
            by_severity={"info": 2},
        )
        assert cell.weekday == 0
        assert cell.as_dict()["date"] == "2026-01-05"
        with pytest.raises(ValueError):
            HeatCell(date="bad", count=1, level=1, first_sequence=1, last_sequence=1)
        with pytest.raises(ValueError):
            HeatCell(date="2026-01-05", count=1, level=0, first_sequence=1, last_sequence=1)

    def test_heatmap(self) -> None:
        cells = (
            HeatCell(date="2026-01-05", count=2, level=2, first_sequence=1, last_sequence=2),
            HeatCell(date="2026-01-12", count=1, level=1, first_sequence=3, last_sequence=3),
        )
        heatmap = ActivityHeatmap(
            cells=cells,
            max_count=2,
            total=3,
            undated=1,
            weekday_totals=(3, 0, 0, 0, 0, 0, 0),
        )
        assert heatmap.days == 2
        assert heatmap.peak_date == "2026-01-05"
        assert heatmap.peak == cells[0]
        assert heatmap.cell("2026-01-12") == cells[1]
        assert heatmap.cell("2026-01-06") is None
        weeks = heatmap.calendar_weeks()
        assert len(weeks) == 2
        assert weeks[0][0] == "2026-01-05"
        assert weeks[0][1] is None
        assert weeks[1][0] == "2026-01-12"
        assert heatmap.as_dict()["days"] == 2

    def test_heatmap_rejects_invalid_totals(self) -> None:
        cell = HeatCell(date="2026-01-05", count=1, level=1, first_sequence=1, last_sequence=1)
        with pytest.raises(ValueError, match="seven"):
            ActivityHeatmap(cells=(cell,), max_count=1, total=1, undated=0, weekday_totals=(1,))
        with pytest.raises(ValueError, match="sum"):
            ActivityHeatmap(
                cells=(cell,),
                max_count=1,
                total=1,
                undated=0,
                weekday_totals=(0, 0, 0, 0, 0, 0, 0),
            )

    def test_empty_heatmap(self) -> None:
        heatmap = ActivityHeatmap(
            cells=(), max_count=0, total=0, undated=2, weekday_totals=(0,) * 7
        )
        assert heatmap.peak is None
        assert heatmap.peak_date == ""
        assert heatmap.calendar_weeks() == ()


class TestDigestModel:
    def _digest(self) -> ActivityDigest:
        return ActivityDigest(
            period="2026-01-05..2026-01-09",
            count=3,
            by_kind={"created": 2, "flagged": 1},
            by_severity={"error": 1, "info": 2},
            top_actors=(DigestTopActor(actor="alice", count=2),),
            highlights=("3 events", "peak day"),
            first_sequence=1,
            last_sequence=5,
            gap_count=1,
            checksum="a" * 64,
        )

    def test_render_text_is_stable(self) -> None:
        text = self._digest().render_text()
        assert text == self._digest().render_text()
        assert text.startswith("Activity digest\n")
        assert "period: 2026-01-05..2026-01-09" in text
        assert "kinds: created=2, flagged=1" in text
        assert "  alice: 2" in text
        assert "  - peak day" in text
        assert text.endswith("checksum: " + "a" * 64)

    def test_empty_digest_text(self) -> None:
        digest = ActivityDigest(
            period="all",
            count=0,
            by_kind={},
            by_severity={},
            top_actors=(),
            highlights=(),
            first_sequence=0,
            last_sequence=0,
            gap_count=0,
            checksum="b" * 64,
        )
        text = digest.render_text()
        assert "kinds: none" in text
        assert "  none" in text
        assert digest.actor_count == 0
        assert digest.as_dict()["count"] == 0

    def test_top_actor_validation(self) -> None:
        assert DigestTopActor(actor=" Alice ", count=1).actor == "alice"
        with pytest.raises(ValueError):
            DigestTopActor(actor="alice", count=0)

    def test_digest_rejects_invalid(self) -> None:
        with pytest.raises(ValueError):
            ActivityDigest(
                period="",
                count=0,
                by_kind={},
                by_severity={},
                top_actors=(),
                highlights=(),
                first_sequence=0,
                last_sequence=0,
                gap_count=0,
                checksum="",
            )


class TestCompactionModels:
    def test_summary_roundtrip(self) -> None:
        summary = SummaryRecord(
            first_sequence=1,
            last_sequence=4,
            count=3,
            by_kind={"created": 2, "flagged": 1},
            by_actor={"alice": 3},
            by_severity={"info": 3},
        )
        assert summary.verify()
        assert summary.covers(2)
        assert not summary.covers(5)
        restored = SummaryRecord.from_dict(summary.as_dict())
        assert restored == summary
        assert restored.checksum == summary.checksum

    def test_summary_validation(self) -> None:
        with pytest.raises(ValueError, match="sum"):
            SummaryRecord(
                first_sequence=1,
                last_sequence=2,
                count=3,
                by_kind={"created": 1},
                by_actor={"alice": 3},
                by_severity={"info": 3},
            )
        with pytest.raises(ValueError, match="checksum"):
            SummaryRecord(
                first_sequence=1,
                last_sequence=2,
                count=1,
                by_kind={"created": 1},
                by_actor={"alice": 1},
                by_severity={"info": 1},
                checksum="0" * 64,
            )
        with pytest.raises(ValueError):
            SummaryRecord(first_sequence=0, last_sequence=1, count=1)

    def test_merged_with(self) -> None:
        left = SummaryRecord(
            first_sequence=1,
            last_sequence=2,
            count=2,
            by_kind={"created": 2},
            by_actor={"alice": 2},
            by_severity={"info": 2},
        )
        right = SummaryRecord(
            first_sequence=3,
            last_sequence=5,
            count=3,
            by_kind={"created": 1, "flagged": 2},
            by_actor={"bob": 3},
            by_severity={"error": 2, "info": 1},
        )
        merged = left.merged_with(right)
        assert merged.first_sequence == 1
        assert merged.last_sequence == 5
        assert merged.count == 5
        assert merged.by_kind == {"created": 3, "flagged": 2}
        assert merged.by_actor == {"alice": 2, "bob": 3}
        assert merged.by_severity == {"error": 2, "info": 3}
        with pytest.raises(ValueError, match="disjoint"):
            right.merged_with(left)

    def test_compaction_result(self) -> None:
        result = CompactionResult(kept=(make_event(5),), summaries=(), removed=4, preserved=4)
        assert result.total == 5
        assert result.changed
        assert result.as_dict()["removed"] == 4
        empty = CompactionResult(kept=(), summaries=(), removed=0, preserved=0)
        assert not empty.changed
        with pytest.raises(ValueError):
            CompactionResult(kept=(), summaries=(), removed=-1, preserved=0)


class TestStreamReports:
    def test_merge_models(self) -> None:
        conflict = MergeConflict(sequence=3, kept_checksum="a" * 64, dropped_checksum="b" * 64)
        report = MergeReport(events=(make_event(3),), duplicates=2, conflicts=(conflict,))
        rendered = report.as_dict()
        assert rendered["duplicates"] == 2
        assert rendered["count"] == 1
        assert rendered["conflicts"][0]["sequence"] == 3
        with pytest.raises(ValueError):
            MergeReport(events=(), duplicates=-1)

    def test_replay_model(self) -> None:
        report = ReplayReport(
            events=(make_event(2),),
            gaps=(SequenceGap(1, 1), SequenceGap(3, 4)),
            duplicates=1,
            skipped=2,
        )
        assert report.missing == 3
        assert report.as_dict()["missing"] == 3
        with pytest.raises(ValueError):
            ReplayReport(events=(), gaps=(), duplicates=0, skipped=-1)


class TestStatsAndRetention:
    def test_stats(self) -> None:
        stats = ActivityStats(
            count=3,
            first_sequence=1,
            last_sequence=5,
            actors=2,
            subjects=2,
            kinds={"created": 3},
            severities={"info": 3},
            dated=2,
            undated=1,
        )
        assert stats.span == 4
        assert stats.has_gaps
        assert stats.as_dict()["span"] == 4
        empty = ActivityStats(
            count=0,
            first_sequence=0,
            last_sequence=0,
            actors=0,
            subjects=0,
            kinds={},
            severities={},
            dated=0,
            undated=0,
        )
        assert empty.span == 0
        assert not empty.has_gaps
        contiguous = ActivityStats(
            count=3,
            first_sequence=1,
            last_sequence=3,
            actors=1,
            subjects=1,
            kinds={},
            severities={},
            dated=0,
            undated=3,
        )
        assert not contiguous.has_gaps

    def test_retention_policy(self) -> None:
        policy = RetentionPolicy(keep_last=5, max_events=10, segment_size=2, max_summaries=3)
        assert policy.should_apply(11)
        assert not policy.should_apply(10)
        assert not RetentionPolicy().should_apply(10_000)
        assert policy.as_dict()["max_events"] == 10
        with pytest.raises(ValueError):
            policy.should_apply(-1)

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"keep_last": -1},
            {"segment_size": 0},
            {"max_events": 0},
            {"max_summaries": 0},
        ],
    )
    def test_retention_rejects_invalid(self, kwargs: dict[str, int]) -> None:
        with pytest.raises(ValueError):
            RetentionPolicy(**kwargs)
