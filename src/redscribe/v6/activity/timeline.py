"""The pure timeline engine: ordering, paging, grouping, replay and compaction.

Every function in this module is a pure transformation over immutable
:class:`ActivityEvent` tuples. There is no state, no clock and no randomness:
results depend only on the input events, so the same stream always produces
the same pages, groups, heatmap, digest and merged output.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date

from redscribe.v6.activity.types import (
    DEFAULT_SEGMENT_SIZE,
    DEFAULT_TOP_ACTORS,
    MAX_HIGHLIGHTS,
    ActivityCursor,
    ActivityDigest,
    ActivityEvent,
    ActivityFilter,
    ActivityGrouping,
    ActivityHeatmap,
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
    SequenceGap,
    SummaryRecord,
    add_days,
    format_date,
    heat_level,
    parse_date_text,
    stable_checksum,
    summarize_payload,
    weekday_index,
)


def sort_events(events: Iterable[ActivityEvent]) -> tuple[ActivityEvent, ...]:
    """Return events ordered by sequence, stable for equal sequences."""
    return tuple(sorted(events, key=lambda event: event.sequence))


def event_summary_line(event: ActivityEvent) -> str:
    """Render one event as a compact deterministic line."""
    summary = event.summary or "no payload"
    return (
        f"#{event.sequence} {event.date or 'undated'} "
        f"{event.severity.value}/{event.kind.value} {event.actor} -> {event.subject}: {summary}"
    )


def filter_events(
    events: Iterable[ActivityEvent],
    criteria: ActivityFilter | None = None,
) -> tuple[ActivityEvent, ...]:
    """Return the events accepted by a filter in sequence order."""
    active = criteria if criteria is not None else ActivityFilter()
    return tuple(event for event in sort_events(events) if active.matches(event))


def page_events(
    events: Iterable[ActivityEvent],
    cursor: ActivityCursor | None = None,
) -> ActivityPage:
    """Return one bounded page of events for a cursor."""
    active = cursor if cursor is not None else ActivityCursor()
    ordered = sort_events(events)
    visible = [event for event in ordered if active.matches(event)]
    window = visible[: active.limit]
    return ActivityPage(
        items=tuple(window),
        cursor=active,
        total=len(visible),
        has_more=len(visible) > len(window),
    )


def page_after(
    events: Iterable[ActivityEvent],
    sequence: int,
    limit: int = 50,
) -> ActivityPage:
    """Return the page that starts after a sequence."""
    return page_events(events, ActivityCursor(after=sequence, limit=limit))


def page_before(
    events: Iterable[ActivityEvent],
    sequence: int,
    limit: int = 50,
) -> ActivityPage:
    """Return the page that ends before a sequence."""
    ordered = [event for event in sort_events(events) if event.sequence < sequence]
    window = ordered[-limit:] if limit < len(ordered) else ordered
    cursor = ActivityCursor(after=0, before=sequence, limit=limit)
    return ActivityPage(
        items=tuple(window),
        cursor=cursor,
        total=len(window),
        has_more=len(ordered) > len(window),
    )


def detect_gaps(
    events: Iterable[ActivityEvent],
    start: int | None = None,
    end: int | None = None,
) -> tuple[SequenceGap, ...]:
    """Return missing sequence ranges between consecutive events.

    ``start`` adds a leading expected sequence and ``end`` a trailing one, so a
    caller can check a stream against a known exported range.
    """
    ordered = sort_events(events)
    gaps: list[SequenceGap] = []
    expected = start
    for event in ordered:
        if expected is not None and event.sequence > expected:
            gaps.append(SequenceGap(start=expected, end=event.sequence - 1))
        expected = event.sequence + 1
    if end is not None and expected is not None and end >= expected:
        gaps.append(SequenceGap(start=expected, end=end))
    return tuple(gaps)


def replay_stream(
    events: Iterable[ActivityEvent],
    start: int | None = None,
) -> ReplayReport:
    """Order an incoming stream, drop duplicate sequences and report gaps."""
    ordered = sort_events(events)
    seen: set[int] = set()
    kept: list[ActivityEvent] = []
    duplicates = 0
    skipped = 0
    for event in ordered:
        if start is not None and event.sequence < start:
            skipped += 1
            continue
        if event.sequence in seen:
            duplicates += 1
            continue
        seen.add(event.sequence)
        kept.append(event)
    return ReplayReport(
        events=tuple(kept),
        gaps=detect_gaps(kept, start=start),
        duplicates=duplicates,
        skipped=skipped,
    )


def merge_streams(*streams: Iterable[ActivityEvent]) -> MergeReport:
    """Merge event streams by sequence without duplicating sequences.

    The first stream wins when two streams carry the same sequence. A
    duplicate whose checksum differs is recorded as a conflict; a duplicate
    with an identical checksum is only counted.
    """
    merged: dict[int, ActivityEvent] = {}
    duplicates = 0
    conflicts: list[MergeConflict] = []
    for stream in streams:
        for event in sort_events(stream):
            existing = merged.get(event.sequence)
            if existing is None:
                merged[event.sequence] = event
                continue
            duplicates += 1
            if existing.checksum != event.checksum:
                conflicts.append(
                    MergeConflict(
                        sequence=event.sequence,
                        kept_checksum=existing.checksum,
                        dropped_checksum=event.checksum,
                    )
                )
    return MergeReport(
        events=tuple(merged[sequence] for sequence in sorted(merged)),
        duplicates=duplicates,
        conflicts=tuple(conflicts),
    )


def group_key(event: ActivityEvent, field: GroupField | str) -> str:
    """Return the grouping key of one event for a dimension."""
    resolved = GroupField.parse(field)
    if resolved is GroupField.ACTOR:
        return event.actor
    if resolved is GroupField.KIND:
        return event.kind.value
    if resolved is GroupField.SUBJECT:
        return event.subject
    return event.severity.value


def group_events(
    events: Iterable[ActivityEvent],
    field: GroupField | str = GroupField.ACTOR,
) -> ActivityGrouping:
    """Group events by one dimension with counts and sequence ranges."""
    resolved = GroupField.parse(field)
    ordered = sort_events(events)
    buckets: dict[str, list[ActivityEvent]] = {}
    for event in ordered:
        buckets.setdefault(group_key(event, resolved), []).append(event)
    groups: list[GroupCount] = []
    for key in sorted(buckets):
        entries = buckets[key]
        severity_counts: dict[str, int] = {}
        for entry in entries:
            severity_counts[entry.severity.value] = severity_counts.get(entry.severity.value, 0) + 1
        groups.append(
            GroupCount(
                key=key,
                count=len(entries),
                first_sequence=entries[0].sequence,
                last_sequence=entries[-1].sequence,
                by_severity={name: severity_counts[name] for name in sorted(severity_counts)},
            )
        )
    return ActivityGrouping(
        field=resolved,
        groups=tuple(groups),
        total=len(ordered),
    )


def top_actors(
    events: Iterable[ActivityEvent],
    limit: int = DEFAULT_TOP_ACTORS,
) -> tuple[DigestTopActor, ...]:
    """Return the busiest actors, ties broken by actor name."""
    grouping = group_events(events, GroupField.ACTOR)
    return tuple(
        DigestTopActor(actor=group.key, count=group.count) for group in grouping.top(limit)
    )


def counts_by_kind(events: Iterable[ActivityEvent]) -> dict[str, int]:
    """Return event counts per kind with sorted keys."""
    counts: dict[str, int] = {}
    for event in events:
        counts[event.kind.value] = counts.get(event.kind.value, 0) + 1
    return {key: counts[key] for key in sorted(counts)}


def counts_by_severity(events: Iterable[ActivityEvent]) -> dict[str, int]:
    """Return event counts per severity with sorted keys."""
    counts: dict[str, int] = {}
    for event in events:
        counts[event.severity.value] = counts.get(event.severity.value, 0) + 1
    return {key: counts[key] for key in sorted(counts)}


def build_heatmap(events: Iterable[ActivityEvent]) -> ActivityHeatmap:
    """Bucket dated events by calendar day and derive weekday totals."""
    ordered = sort_events(events)
    buckets: dict[str, list[ActivityEvent]] = {}
    undated = 0
    for event in ordered:
        if not event.date:
            undated += 1
            continue
        buckets.setdefault(event.date, []).append(event)
    max_count = max((len(entries) for entries in buckets.values()), default=0)
    cells: list[HeatCell] = []
    weekday_totals = [0, 0, 0, 0, 0, 0, 0]
    for date_text in sorted(buckets):
        entries = buckets[date_text]
        severity_counts: dict[str, int] = {}
        for entry in entries:
            severity_counts[entry.severity.value] = severity_counts.get(entry.severity.value, 0) + 1
        cells.append(
            HeatCell(
                date=date_text,
                count=len(entries),
                level=heat_level(len(entries), max_count),
                first_sequence=entries[0].sequence,
                last_sequence=entries[-1].sequence,
                by_severity={name: severity_counts[name] for name in sorted(severity_counts)},
            )
        )
        weekday_totals[weekday_index(parse_date_text(date_text))] += len(entries)
    return ActivityHeatmap(
        cells=tuple(cells),
        max_count=max_count,
        total=sum(cell.count for cell in cells),
        undated=undated,
        weekday_totals=tuple(weekday_totals),
    )


def date_range(events: Iterable[ActivityEvent]) -> tuple[str, str]:
    """Return the earliest and latest event dates, or empty strings."""
    dates = sorted(event.date for event in events if event.date)
    if not dates:
        return ("", "")
    return (dates[0], dates[-1])


def in_date_range(event: ActivityEvent, since: str = "", until: str = "") -> bool:
    """Return whether a dated event falls inside an inclusive date range."""
    if not event.date:
        return not since and not until
    if since and event.date < since:
        return False
    return not (until and event.date > until)


def make_digest(
    events: Iterable[ActivityEvent],
    period: str = "all",
    top: int = DEFAULT_TOP_ACTORS,
) -> ActivityDigest:
    """Build a deterministic period digest with highlights."""
    ordered = sort_events(events)
    actors = top_actors(ordered, top)
    gaps = detect_gaps(ordered)
    by_kind = counts_by_kind(ordered)
    by_severity = counts_by_severity(ordered)
    highlights: list[str] = []
    if ordered:
        actor_set = {event.actor for event in ordered}
        subject_set = {event.subject for event in ordered}
        highlights.append(
            f"{len(ordered)} events across {len(actor_set)} actors and {len(subject_set)} subjects"
        )
        loudest = max(ordered, key=lambda event: (event.severity.rank, event.sequence))
        highlights.append(
            f"highest severity: {loudest.severity.value} at #{loudest.sequence} ({loudest.subject})"
        )
        if actors:
            highlights.append(f"busiest actor: {actors[0].actor} ({actors[0].count} events)")
        heatmap = build_heatmap(ordered)
        if heatmap.cells:
            highlights.append(f"peak day: {heatmap.peak_date} ({heatmap.max_count} events)")
        if gaps:
            missing = sum(gap.count for gap in gaps)
            highlights.append(f"{len(gaps)} sequence gaps ({missing} missing)")
        else:
            highlights.append("sequence is contiguous")
        first = ordered[0]
        last = ordered[-1]
        highlights.append(
            f"window: #{first.sequence}..#{last.sequence} ({first.kind.value} -> {last.kind.value})"
        )
    else:
        highlights.append("no events in period")
    checksum = stable_checksum(
        {
            "period": period,
            "count": len(ordered),
            "by_kind": by_kind,
            "by_severity": by_severity,
            "top_actors": [entry.as_dict() for entry in actors],
            "first_sequence": ordered[0].sequence if ordered else 0,
            "last_sequence": ordered[-1].sequence if ordered else 0,
            "gap_count": len(gaps),
        }
    )
    return ActivityDigest(
        period=period,
        count=len(ordered),
        by_kind=by_kind,
        by_severity=by_severity,
        top_actors=actors,
        highlights=tuple(highlights[:MAX_HIGHLIGHTS]),
        first_sequence=ordered[0].sequence if ordered else 0,
        last_sequence=ordered[-1].sequence if ordered else 0,
        gap_count=len(gaps),
        checksum=checksum,
    )


def summarize_segment(events: Sequence[ActivityEvent]) -> SummaryRecord:
    """Fold a non-empty, ordered segment into a summary record."""
    if not events:
        raise ValueError("Cannot summarize an empty segment")
    ordered = sort_events(events)
    by_kind: dict[str, int] = {}
    by_actor: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    for event in ordered:
        by_kind[event.kind.value] = by_kind.get(event.kind.value, 0) + 1
        by_actor[event.actor] = by_actor.get(event.actor, 0) + 1
        by_severity[event.severity.value] = by_severity.get(event.severity.value, 0) + 1
    return SummaryRecord(
        first_sequence=ordered[0].sequence,
        last_sequence=ordered[-1].sequence,
        count=len(ordered),
        by_kind={key: by_kind[key] for key in sorted(by_kind)},
        by_actor={key: by_actor[key] for key in sorted(by_actor)},
        by_severity={key: by_severity[key] for key in sorted(by_severity)},
    )


def _chunks(values: Sequence[ActivityEvent], size: int) -> tuple[tuple[ActivityEvent, ...], ...]:
    """Split a sequence into fixed-size consecutive chunks."""
    return tuple(tuple(values[index : index + size]) for index in range(0, len(values), size))


def compact_events(
    events: Iterable[ActivityEvent],
    keep_last: int,
    segment_size: int = DEFAULT_SEGMENT_SIZE,
    existing_summaries: Iterable[SummaryRecord] = (),
    max_summaries: int | None = None,
) -> CompactionResult:
    """Fold all but the newest events into count-preserving summaries."""
    if keep_last < 0:
        raise ValueError("keep_last must be non-negative")
    if segment_size < 1:
        raise ValueError("segment_size must be positive")
    ordered = sort_events(events)
    summaries = sorted(existing_summaries, key=lambda item: item.first_sequence)
    split = max(0, len(ordered) - keep_last)
    older = ordered[:split]
    kept = ordered[split:]
    for chunk in _chunks(older, segment_size):
        summaries.append(summarize_segment(chunk))
    summaries.sort(key=lambda item: item.first_sequence)
    if max_summaries is not None:
        if max_summaries < 1:
            raise ValueError("max_summaries must be positive")
        while len(summaries) > max_summaries and len(summaries) >= 2:
            summaries = [summaries[0].merged_with(summaries[1]), *summaries[2:]]
    preserved = sum(summary.count for summary in summaries)
    return CompactionResult(
        kept=kept,
        summaries=tuple(summaries),
        removed=len(older),
        preserved=preserved,
    )


def summaries_total(summaries: Iterable[SummaryRecord]) -> int:
    """Return the number of events preserved by summaries."""
    return sum(summary.count for summary in summaries)


def activity_stats(events: Iterable[ActivityEvent]) -> ActivityStats:
    """Compute descriptive statistics for a collection of events."""
    ordered = sort_events(events)
    actors = {event.actor for event in ordered}
    subjects = {event.subject for event in ordered}
    dated = sum(1 for event in ordered if event.date)
    return ActivityStats(
        count=len(ordered),
        first_sequence=ordered[0].sequence if ordered else 0,
        last_sequence=ordered[-1].sequence if ordered else 0,
        actors=len(actors),
        subjects=len(subjects),
        kinds=counts_by_kind(ordered),
        severities=counts_by_severity(ordered),
        dated=dated,
        undated=len(ordered) - dated,
    )


def period_label(since: str = "", until: str = "") -> str:
    """Return a stable label for a date-bounded digest period."""
    if since and until:
        return f"{since}..{until}"
    if since:
        return f"{since}.."
    if until:
        return f"..{until}"
    return "all"


def dates_between(since: str, until: str) -> tuple[str, ...]:
    """Return every ISO date in an inclusive range."""
    start = parse_date_text(since)
    end = parse_date_text(until)
    if end < start:
        raise ValueError("until must not precede since")
    days: list[str] = []
    cursor: date = start
    while cursor <= end:
        days.append(format_date(cursor))
        cursor = add_days(cursor, 1)
    return tuple(days)


def subject_prefixes(events: Iterable[ActivityEvent]) -> tuple[str, ...]:
    """Return the sorted namespace prefixes of event subjects."""
    prefixes: set[str] = set()
    for event in events:
        head = event.subject.split(":", 1)[0]
        prefixes.add(head)
    return tuple(sorted(prefixes))


def payload_terms(payload: Mapping[str, object]) -> tuple[str, ...]:
    """Return searchable lowercase terms from a payload summary."""
    summary = summarize_payload(payload)
    return tuple(term for term in summary.casefold().split() if term)
