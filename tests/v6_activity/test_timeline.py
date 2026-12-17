"""Tests for the pure timeline engine."""

from __future__ import annotations

import pytest

from redscribe.v6.activity.timeline import (
    activity_stats,
    build_heatmap,
    compact_events,
    counts_by_kind,
    counts_by_severity,
    date_range,
    dates_between,
    detect_gaps,
    event_summary_line,
    filter_events,
    group_events,
    in_date_range,
    make_digest,
    merge_streams,
    page_after,
    page_before,
    page_events,
    payload_terms,
    period_label,
    replay_stream,
    sort_events,
    subject_prefixes,
    summaries_total,
    summarize_segment,
    top_actors,
)
from redscribe.v6.activity.types import (
    ActivityCursor,
    ActivityEvent,
    ActivityFilter,
    ActivityKind,
    GroupField,
    SequenceGap,
    SummaryRecord,
)
from redscribe.v6.foundation.types import Severity


def event(
    sequence: int,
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


def stream() -> tuple[ActivityEvent, ...]:
    return (
        event(1, "created", "alice", "engagement:acme", {"title": "ACME"}, "info", "2026-01-05"),
        event(2, "created", "alice", "finding:web-01", {"cvss": 6.1}, "warning", "2026-01-05"),
        event(3, "executed", "scanner", "command:nuclei", {"templates": 42}, "info", "2026-01-06"),
        event(
            4, "updated", "bob", "finding:web-01", {"status": "triaged"}, "success", "2026-01-07"
        ),
        event(
            5, "flagged", "scanner", "evidence:capture-2", {"rule": "bearer"}, "error", "2026-01-07"
        ),
        event(
            6, "resolved", "carol", "finding:web-01", {"verified": True}, "success", "2026-01-09"
        ),
    )


class TestOrdering:
    def test_sort_events(self) -> None:
        shuffled = [event(3), event(1), event(2)]
        assert [item.sequence for item in sort_events(shuffled)] == [1, 2, 3]
        assert sort_events([]) == ()

    def test_summary_line(self) -> None:
        line = event_summary_line(
            event(4, "updated", "bob", payload={"status": "triaged"}, date_text="2026-01-07")
        )
        assert line.startswith("#4 2026-01-07 info/updated bob -> finding:web-01: ")
        assert "status=triaged" in line
        undated = event_summary_line(event(1))
        assert "undated" in undated
        assert "no payload" in undated


class TestFiltering:
    def test_empty_filter_returns_all(self) -> None:
        assert filter_events(stream()) == stream()
        assert filter_events(stream(), ActivityFilter()) == stream()

    def test_kind_and_actor(self) -> None:
        criteria = ActivityFilter(kinds=frozenset({"created"}), actor="alice")
        selected = filter_events(stream(), criteria)
        assert [item.sequence for item in selected] == [1, 2]

    def test_severity_floor(self) -> None:
        selected = filter_events(stream(), ActivityFilter(min_severity="warning"))
        assert [item.sequence for item in selected] == [2, 5]

    def test_subject_prefix_and_search(self) -> None:
        by_subject = filter_events(stream(), ActivityFilter(subject_prefix="finding:"))
        assert [item.sequence for item in by_subject] == [2, 4, 6]
        by_search = filter_events(stream(), ActivityFilter(search="bearer"))
        assert [item.sequence for item in by_search] == [5]

    def test_filter_orders_input(self) -> None:
        selected = filter_events([event(2), event(1)], ActivityFilter(actor="alice"))
        assert [item.sequence for item in selected] == [1, 2]


class TestPaging:
    def test_first_page(self) -> None:
        page = page_events(stream(), ActivityCursor(limit=2))
        assert page.sequences == (1, 2)
        assert page.total == 6
        assert page.has_more
        assert page.next_cursor == ActivityCursor(after=2, limit=2)

    def test_walk_forward(self) -> None:
        collected: list[int] = []
        cursor = ActivityCursor(limit=2)
        while True:
            page = page_events(stream(), cursor)
            collected.extend(page.sequences)
            if page.next_cursor is None:
                break
            cursor = page.next_cursor
        assert collected == [1, 2, 3, 4, 5, 6]

    def test_walk_backward(self) -> None:
        page = page_before(stream(), 7, limit=2)
        assert page.sequences == (5, 6)
        page = page_before(stream(), 5, limit=2)
        assert page.sequences == (3, 4)
        page = page_before(stream(), 3, limit=2)
        assert page.sequences == (1, 2)
        page = page_before(stream(), 1, limit=2)
        assert page.sequences == ()

    def test_after_and_before(self) -> None:
        cursor = ActivityCursor(after=2, before=6, limit=10)
        page = page_events(stream(), cursor)
        assert page.sequences == (3, 4, 5)
        assert not page.has_more

    def test_page_after_helper(self) -> None:
        page = page_after(stream(), 4, limit=10)
        assert page.sequences == (5, 6)

    def test_page_before_helper(self) -> None:
        page = page_before(stream(), 4, limit=2)
        assert page.sequences == (2, 3)
        assert page.has_more
        page_all = page_before(stream(), 10, limit=10)
        assert page_all.sequences == (1, 2, 3, 4, 5, 6)
        assert not page_all.has_more

    def test_empty_page(self) -> None:
        page = page_events([], ActivityCursor())
        assert page.items == ()
        assert page.total == 0
        assert not page.has_more


class TestGaps:
    def test_contiguous_stream_has_no_gaps(self) -> None:
        assert detect_gaps(stream()) == ()

    def test_internal_gap(self) -> None:
        events = [event(1), event(4), event(5), event(9)]
        assert detect_gaps(events) == (SequenceGap(2, 3), SequenceGap(6, 8))

    def test_leading_and_trailing_gaps(self) -> None:
        events = [event(3), event(4)]
        assert detect_gaps(events, start=1, end=6) == (SequenceGap(1, 2), SequenceGap(5, 6))

    def test_no_trailing_gap_when_end_before_last(self) -> None:
        assert detect_gaps([event(3)], start=1, end=2) == (SequenceGap(1, 2),)

    def test_empty_stream(self) -> None:
        assert detect_gaps([]) == ()
        assert detect_gaps([], start=2, end=4) == (SequenceGap(2, 4),)


class TestReplay:
    def test_replay_orders_and_dedupes(self) -> None:
        report = replay_stream([event(2), event(1), event(2), event(4)])
        assert [item.sequence for item in report.events] == [1, 2, 4]
        assert report.duplicates == 1
        assert report.skipped == 0
        assert report.gaps == (SequenceGap(3, 3),)

    def test_replay_start_skips_old_events(self) -> None:
        report = replay_stream([event(1), event(2), event(5)], start=3)
        assert [item.sequence for item in report.events] == [5]
        assert report.skipped == 2
        assert report.gaps == (SequenceGap(3, 4),)
        assert report.missing == 2

    def test_replay_empty(self) -> None:
        report = replay_stream([])
        assert report.events == ()
        assert report.gaps == ()
        assert report.duplicates == 0
        assert report.skipped == 0


class TestMerge:
    def test_merge_disjoint_streams(self) -> None:
        left = [event(1), event(3)]
        right = [event(2), event(4)]
        report = merge_streams(left, right)
        assert [item.sequence for item in report.events] == [1, 2, 3, 4]
        assert report.duplicates == 0
        assert report.conflicts == ()

    def test_merge_identical_duplicates(self) -> None:
        base = event(1, payload={"a": 1})
        report = merge_streams([base], [event(1, payload={"a": 1})])
        assert len(report.events) == 1
        assert report.duplicates == 1
        assert report.conflicts == ()

    def test_merge_conflict_keeps_first(self) -> None:
        left = event(1, payload={"source": "left"})
        right = event(1, payload={"source": "right"})
        report = merge_streams([left], [right])
        assert report.events == (left,)
        assert report.duplicates == 1
        assert len(report.conflicts) == 1
        conflict = report.conflicts[0]
        assert conflict.sequence == 1
        assert conflict.kept_checksum == left.checksum

    def test_merge_three_streams(self) -> None:
        report = merge_streams([event(2)], [event(1)], [event(2), event(3)])
        assert [item.sequence for item in report.events] == [1, 2, 3]
        assert report.duplicates == 1


class TestGrouping:
    def test_group_by_actor(self) -> None:
        grouping = group_events(stream(), GroupField.ACTOR)
        assert grouping.field is GroupField.ACTOR
        assert grouping.total == 6
        assert grouping.keys() == ("alice", "bob", "carol", "scanner")
        alice = grouping.groups[0]
        assert alice.count == 2
        assert alice.first_sequence == 1
        assert alice.last_sequence == 2
        assert alice.by_severity == {"info": 1, "warning": 1}

    def test_group_by_kind_subject_severity(self) -> None:
        kinds = group_events(stream(), "kind")
        assert kinds.count_for("created") == 2
        subjects = group_events(stream(), "subject")
        assert subjects.count_for("finding:web-01") == 3
        severities = group_events(stream(), "severity")
        assert severities.count_for("info") == 2

    def test_top_actors(self) -> None:
        top = top_actors(stream(), limit=2)
        assert [entry.actor for entry in top] == ["alice", "scanner"]
        assert all(entry.count == 2 for entry in top)

    def test_group_empty(self) -> None:
        grouping = group_events([], "actor")
        assert grouping.groups == ()
        assert grouping.total == 0

    def test_counts(self) -> None:
        assert counts_by_kind(stream()) == {
            "created": 2,
            "executed": 1,
            "flagged": 1,
            "resolved": 1,
            "updated": 1,
        }
        assert counts_by_severity(stream()) == {
            "error": 1,
            "info": 2,
            "success": 2,
            "warning": 1,
        }


class TestHeatmap:
    def test_buckets_and_weekdays(self) -> None:
        heatmap = build_heatmap(stream())
        assert [cell.date for cell in heatmap.cells] == [
            "2026-01-05",
            "2026-01-06",
            "2026-01-07",
            "2026-01-09",
        ]
        assert heatmap.max_count == 2
        assert heatmap.total == 6
        assert heatmap.undated == 0
        assert heatmap.peak_date == "2026-01-05"
        assert heatmap.weekday_totals == (2, 1, 2, 0, 1, 0, 0)
        assert heatmap.cells[0].level == 4
        assert heatmap.cells[1].level == 2

    def test_undated_events_are_counted(self) -> None:
        heatmap = build_heatmap([event(1), event(2, date_text="2026-01-05")])
        assert heatmap.total == 1
        assert heatmap.undated == 1

    def test_empty_heatmap(self) -> None:
        heatmap = build_heatmap([])
        assert heatmap.cells == ()
        assert heatmap.max_count == 0
        assert heatmap.undated == 0
        assert heatmap.weekday_totals == (0,) * 7

    def test_calendar_weeks_span(self) -> None:
        heatmap = build_heatmap(
            [event(1, date_text="2026-01-05"), event(2, date_text="2026-01-20")]
        )
        weeks = heatmap.calendar_weeks()
        assert len(weeks) == 3
        assert weeks[0][0] == "2026-01-05"
        assert weeks[2][0] is None
        assert weeks[2][1] == "2026-01-20"


class TestDateRange:
    def test_date_range(self) -> None:
        assert date_range(stream()) == ("2026-01-05", "2026-01-09")
        assert date_range([event(1)]) == ("", "")
        assert date_range([]) == ("", "")

    def test_in_date_range(self) -> None:
        dated = event(1, date_text="2026-01-07")
        assert in_date_range(dated)
        assert in_date_range(dated, since="2026-01-07", until="2026-01-07")
        assert not in_date_range(dated, since="2026-01-08")
        assert not in_date_range(dated, until="2026-01-06")
        assert in_date_range(event(1), since="2026-01-01") is False
        assert in_date_range(event(1))

    def test_period_label(self) -> None:
        assert period_label() == "all"
        assert period_label("2026-01-01", "") == "2026-01-01.."
        assert period_label("", "2026-01-09") == "..2026-01-09"
        assert period_label("2026-01-01", "2026-01-09") == "2026-01-01..2026-01-09"

    def test_dates_between(self) -> None:
        assert dates_between("2026-01-30", "2026-02-02") == (
            "2026-01-30",
            "2026-01-31",
            "2026-02-01",
            "2026-02-02",
        )
        assert dates_between("2026-01-05", "2026-01-05") == ("2026-01-05",)
        with pytest.raises(ValueError, match="until"):
            dates_between("2026-01-09", "2026-01-05")
        with pytest.raises(ValueError):
            dates_between("bad", "2026-01-05")

    def test_subject_prefixes(self) -> None:
        assert subject_prefixes(stream()) == ("command", "engagement", "evidence", "finding")

    def test_payload_terms(self) -> None:
        terms = payload_terms({"Title": "Reflected XSS"})
        assert "title=reflected" in terms
        assert "xss" in terms


class TestDigest:
    def test_digest_counts_and_highlights(self) -> None:
        digest = make_digest(stream(), period="week-1", top=2)
        assert digest.period == "week-1"
        assert digest.count == 6
        assert digest.first_sequence == 1
        assert digest.last_sequence == 6
        assert digest.by_kind["created"] == 2
        assert digest.by_severity["success"] == 2
        assert [entry.actor for entry in digest.top_actors] == ["alice", "scanner"]
        assert digest.gap_count == 0
        assert any("highest severity: error at #5" in line for line in digest.highlights)
        assert any("peak day: 2026-01-05" in line for line in digest.highlights)
        assert "sequence is contiguous" in digest.highlights
        assert len(digest.highlights) <= 6

    def test_digest_reports_gaps(self) -> None:
        digest = make_digest([event(1), event(4)])
        assert digest.gap_count == 1
        assert any("1 sequence gaps (2 missing)" in line for line in digest.highlights)

    def test_digest_empty(self) -> None:
        digest = make_digest([])
        assert digest.count == 0
        assert digest.first_sequence == 0
        assert digest.top_actors == ()
        assert digest.highlights == ("no events in period",)
        assert "events: 0" in digest.render_text()

    def test_digest_checksum_is_stable(self) -> None:
        assert make_digest(stream()).checksum == make_digest(stream()).checksum
        assert make_digest(stream()).checksum != make_digest(stream()[:3]).checksum


class TestSummaries:
    def test_summarize_segment(self) -> None:
        summary = summarize_segment(stream()[:3])
        assert summary.first_sequence == 1
        assert summary.last_sequence == 3
        assert summary.count == 3
        assert summary.by_kind == {"created": 2, "executed": 1}
        assert summary.by_actor == {"alice": 2, "scanner": 1}
        assert summary.by_severity == {"info": 2, "warning": 1}
        assert summary.verify()

    def test_summarize_segment_rejects_empty(self) -> None:
        with pytest.raises(ValueError, match="empty"):
            summarize_segment(())

    def test_summaries_total(self) -> None:
        left = summarize_segment(stream()[:2])
        right = summarize_segment(stream()[2:4])
        assert summaries_total([left, right]) == 4
        assert summaries_total([]) == 0


class TestCompaction:
    def test_keep_last_folds_the_rest(self) -> None:
        events = stream()
        result = compact_events(events, keep_last=2, segment_size=2)
        assert [item.sequence for item in result.kept] == [5, 6]
        assert result.removed == 4
        assert result.preserved == 4
        assert result.total == 6
        assert len(result.summaries) == 2
        assert result.summaries[0].first_sequence == 1
        assert result.summaries[-1].last_sequence == 4

    def test_nothing_to_compact(self) -> None:
        result = compact_events(stream(), keep_last=10)
        assert result.removed == 0
        assert result.summaries == ()
        assert not result.changed
        assert result.total == 6

    def test_keep_all(self) -> None:
        result = compact_events(stream(), keep_last=0, segment_size=4)
        assert result.kept == ()
        assert result.preserved == 6
        assert len(result.summaries) == 2

    def test_existing_summaries_are_preserved(self) -> None:
        old = summarize_segment(stream()[:2])
        result = compact_events(stream()[2:], keep_last=1, existing_summaries=[old])
        assert result.summaries[0] == old
        assert result.preserved == old.count + 3
        assert result.total == 6

    def test_max_summaries_merges_neighbors(self) -> None:
        result = compact_events(stream(), keep_last=0, segment_size=1, max_summaries=2)
        assert len(result.summaries) == 2
        assert result.summaries[0].first_sequence == 1
        assert result.summaries[0].last_sequence == 5
        assert result.summaries[1].last_sequence == 6
        assert result.preserved == 6

    @pytest.mark.parametrize(("keep_last", "segment_size"), [(-1, 1), (0, 0)])
    def test_rejects_invalid(self, keep_last: int, segment_size: int) -> None:
        with pytest.raises(ValueError):
            compact_events(stream(), keep_last=keep_last, segment_size=segment_size)

    def test_rejects_invalid_max_summaries(self) -> None:
        with pytest.raises(ValueError):
            compact_events(stream(), keep_last=0, max_summaries=0)


class TestStats:
    def test_stats(self) -> None:
        stats = activity_stats(stream())
        assert stats.count == 6
        assert stats.first_sequence == 1
        assert stats.last_sequence == 6
        assert stats.actors == 4
        assert stats.subjects == 4
        assert stats.dated == 6
        assert stats.undated == 0
        assert stats.span == 5
        assert not stats.has_gaps

    def test_stats_with_gaps_and_undated(self) -> None:
        stats = activity_stats([event(2), event(7)])
        assert stats.has_gaps
        assert stats.undated == 2
        assert stats.dated == 0

    def test_empty_stats(self) -> None:
        stats = activity_stats([])
        assert stats.count == 0
        assert stats.first_sequence == 0
        assert stats.last_sequence == 0
        assert not stats.has_gaps


class TestSummaryRecordHelpers:
    def test_summary_is_hashable_content(self) -> None:
        summary = summarize_segment(stream()[:2])
        assert isinstance(summary, SummaryRecord)
        assert summary.content()["count"] == 2
        assert summary.as_dict()["checksum"] == summary.checksum
