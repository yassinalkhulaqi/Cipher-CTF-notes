"""Append-only activity storage with compaction summaries and snapshots.

The store keeps two ordered collections: live events (strictly increasing
sequences) and summary records produced by compaction. Together they preserve
the full event count of the stream even after old events are folded away. The
store never reads a clock: the next sequence is always ``last + 1``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.activity.timeline import (
    activity_stats,
    build_heatmap,
    compact_events,
    detect_gaps,
    filter_events,
    group_events,
    make_digest,
    merge_streams,
    page_events,
    summaries_total,
    summarize_segment,
)
from redscribe.v6.activity.types import (
    ACTIVITY_VERSION,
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
    GroupField,
    MergeReport,
    ReplayReport,
    RetentionPolicy,
    SequenceGap,
    SummaryRecord,
    stable_checksum,
)
from redscribe.v6.activity.validation import (
    CODE_DUPLICATE_SEQUENCE,
    CODE_INVALID_CHECKSUM,
    CODE_INVALID_SEQUENCE,
    CODE_INVALID_SUMMARY,
    CODE_INVALID_VALUE,
    require_valid,
    validate_event_payload,
    validate_snapshot_payload,
)
from redscribe.v6.foundation.types import Severity, ValidationIssue


class ActivityStoreError(RuntimeError):
    """Raised when an append-only invariant is violated."""


class ActivityIntegrityError(ActivityStoreError):
    """Raised when stored data fails a checksum or ordering check."""


@dataclass(slots=True)
class _StoreState:
    """Mutable internals isolated from the public facade."""

    events: list[ActivityEvent] = field(default_factory=list)
    summaries: list[SummaryRecord] = field(default_factory=list)


class ActivityStore:
    """An append-only event stream with count-preserving compaction."""

    def __init__(self) -> None:
        self._state = _StoreState()

    def __len__(self) -> int:
        """Return the number of live events."""
        return len(self._state.events)

    @property
    def events(self) -> tuple[ActivityEvent, ...]:
        """Return every live event in sequence order."""
        return tuple(self._state.events)

    @property
    def summaries(self) -> tuple[SummaryRecord, ...]:
        """Return compaction summaries in sequence order."""
        return tuple(self._state.summaries)

    @property
    def preserved_count(self) -> int:
        """Return how many events are represented by summaries."""
        return summaries_total(self._state.summaries)

    @property
    def total_count(self) -> int:
        """Return the logical stream size including summarized events."""
        return len(self._state.events) + self.preserved_count

    @property
    def first_sequence(self) -> int:
        """Return the first known sequence, zero for an empty stream."""
        if self._state.summaries:
            return self._state.summaries[0].first_sequence
        return self._state.events[0].sequence if self._state.events else 0

    @property
    def last_sequence(self) -> int:
        """Return the latest known sequence across events and summaries."""
        last_event = self._state.events[-1].sequence if self._state.events else 0
        last_summary = self._state.summaries[-1].last_sequence if self._state.summaries else 0
        return max(last_event, last_summary)

    def next_sequence(self) -> int:
        """Return the sequence that the next appended event will use."""
        return self.last_sequence + 1

    def record(
        self,
        kind: ActivityKind | str,
        actor: str,
        subject: str,
        payload: Mapping[str, Any] | None = None,
        severity: Severity | str = Severity.INFO,
        date: str = "",
    ) -> ActivityEvent:
        """Validate and append one event with the next sequence."""
        raw = {
            "kind": kind,
            "actor": actor,
            "subject": subject,
            "payload": {} if payload is None else dict(payload),
            "severity": severity,
            "date": date,
        }
        report = validate_event_payload(raw)
        require_valid(report, "Invalid activity event")
        event = ActivityEvent(
            sequence=self.next_sequence(),
            kind=ActivityKind.parse(kind),
            actor=actor,
            subject=subject,
            payload={} if payload is None else dict(payload),
            severity=Severity.parse(severity),
            date=date,
        )
        self._state.events.append(event)
        return event

    def append(self, event: ActivityEvent) -> ActivityEvent:
        """Append a pre-built event, requiring a strictly larger sequence."""
        if not isinstance(event, ActivityEvent):
            raise ActivityStoreError("append expects an ActivityEvent")
        if event.sequence <= self.last_sequence:
            raise ActivityStoreError(
                f"Append requires sequence > {self.last_sequence}, got {event.sequence}"
            )
        if not event.verify():
            raise ActivityIntegrityError(f"Event #{event.sequence} fails its checksum")
        self._state.events.append(event)
        return event

    def extend(self, events: Iterable[ActivityEvent]) -> int:
        """Append several events in order, all-or-nothing on failure."""
        incoming = tuple(events)
        previous = self.last_sequence
        for event in incoming:
            if not isinstance(event, ActivityEvent):
                raise ActivityStoreError("extend expects ActivityEvent values")
            if event.sequence <= previous:
                raise ActivityStoreError(f"Sequences must be strictly increasing after {previous}")
            previous = event.sequence
        for event in incoming:
            self._state.events.append(event)
        return len(incoming)

    def get(self, sequence: int) -> ActivityEvent | None:
        """Return one live event by sequence using binary search."""
        low = 0
        high = len(self._state.events) - 1
        while low <= high:
            middle = (low + high) // 2
            value = self._state.events[middle].sequence
            if value == sequence:
                return self._state.events[middle]
            if value < sequence:
                low = middle + 1
            else:
                high = middle - 1
        return None

    def latest(self) -> ActivityEvent | None:
        """Return the newest live event."""
        return self._state.events[-1] if self._state.events else None

    def since(self, sequence: int) -> tuple[ActivityEvent, ...]:
        """Return live events after a sequence."""
        return tuple(event for event in self._state.events if event.sequence > sequence)

    def page(self, cursor: ActivityCursor | None = None) -> ActivityPage:
        """Return one cursor page of live events."""
        return page_events(self._state.events, cursor)

    def filtered(self, criteria: ActivityFilter | None = None) -> tuple[ActivityEvent, ...]:
        """Return live events accepted by a filter."""
        return filter_events(self._state.events, criteria)

    def group(self, field: GroupField | str = GroupField.ACTOR) -> ActivityGrouping:
        """Group live events by one dimension."""
        return group_events(self._state.events, field)

    def heatmap(self) -> ActivityHeatmap:
        """Return the calendar heatmap of live events."""
        return build_heatmap(self._state.events)

    def digest(self, period: str = "all", top: int = 5) -> ActivityDigest:
        """Return a digest of the live events."""
        return make_digest(self._state.events, period=period, top=top)

    def gaps(self) -> tuple[SequenceGap, ...]:
        """Return missing sequence ranges between live events."""
        return detect_gaps(self._state.events)

    def stats(self) -> ActivityStats:
        """Return descriptive statistics of live events."""
        return activity_stats(self._state.events)

    def replay(self, events: Iterable[ActivityEvent], start: int | None = None) -> ReplayReport:
        """Order and deduplicate an incoming stream without mutating the store."""
        from redscribe.v6.activity.timeline import replay_stream

        return replay_stream(events, start=start)

    def replace(self, events: Iterable[ActivityEvent]) -> int:
        """Replace live events with a validated, ordered stream.

        Summaries are discarded because the replacement stream may overlap
        their ranges; the caller is responsible for re-compacting.
        """
        incoming = tuple(events)
        for event in incoming:
            if not isinstance(event, ActivityEvent):
                raise ActivityStoreError("replace expects ActivityEvent values")
        ordered = tuple(sorted(incoming, key=lambda event: event.sequence))
        seen: set[int] = set()
        previous = 0
        for event in ordered:
            if event.sequence in seen or event.sequence <= previous:
                raise ActivityStoreError("Replacement events must be unique and ordered")
            seen.add(event.sequence)
            previous = event.sequence
        self._state.events = list(ordered)
        self._state.summaries = []
        return len(ordered)

    def merge(self, other: ActivityStore | Iterable[ActivityEvent]) -> MergeReport:
        """Merge live events with another store or stream by sequence."""
        incoming = other.events if isinstance(other, ActivityStore) else tuple(other)
        return merge_streams(self._state.events, incoming)

    def merge_into(self, other: ActivityStore | Iterable[ActivityEvent]) -> MergeReport:
        """Merge another stream into this store, refusing to lose summaries."""
        if self._state.summaries:
            raise ActivityStoreError("Cannot merge into a store with compaction summaries")
        report = self.merge(other)
        self.replace(report.events)
        return report

    def compact(
        self,
        keep_last: int = 100,
        segment_size: int = 100,
        max_summaries: int | None = None,
    ) -> CompactionResult:
        """Fold older events into summaries while preserving the total count."""
        before = self.total_count
        result = compact_events(
            self._state.events,
            keep_last=keep_last,
            segment_size=segment_size,
            existing_summaries=self._state.summaries,
            max_summaries=max_summaries,
        )
        self._state.events = list(result.kept)
        self._state.summaries = list(result.summaries)
        if self.total_count != before:
            raise ActivityIntegrityError("Compaction lost events")
        return result

    def apply_retention(self, policy: RetentionPolicy) -> CompactionResult | None:
        """Compact according to a policy when live events exceed its threshold."""
        if not policy.should_apply(len(self)):
            return None
        return self.compact(
            keep_last=policy.keep_last,
            segment_size=policy.segment_size,
            max_summaries=policy.max_summaries,
        )

    def summary_for(self, sequence: int) -> SummaryRecord | None:
        """Return the summary covering a sequence, if any."""
        for summary in self._state.summaries:
            if summary.covers(sequence):
                return summary
        return None

    def snapshot(self) -> dict[str, object]:
        """Return a checksummed, fully serializable snapshot."""
        payload: dict[str, object] = {
            "version": ACTIVITY_VERSION,
            "sequence": self.last_sequence,
            "events": [event.as_dict() for event in self._state.events],
            "summaries": [summary.as_dict() for summary in self._state.summaries],
        }
        return {**payload, "checksum": stable_checksum(payload)}

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Validate and restore a snapshot."""
        report = validate_snapshot_payload(payload, "snapshot")
        if not report.ok:
            first = report.first()
            raise ActivityStoreError(
                first.message if first is not None else "Invalid activity snapshot"
            )
        raw: dict[str, Any] = dict(payload)
        checksum = str(raw.pop("checksum", ""))
        if checksum and checksum != stable_checksum(raw):
            raise ActivityIntegrityError("Snapshot checksum mismatch")
        events = tuple(ActivityEvent.from_dict(entry) for entry in raw["events"])
        summaries = tuple(SummaryRecord.from_dict(entry) for entry in raw["summaries"])
        previous = 0
        for summary in summaries:
            if summary.first_sequence <= previous:
                raise ActivityStoreError("Summaries must be disjoint and ordered")
            previous = summary.last_sequence
        if summaries and events and summaries[-1].last_sequence >= events[0].sequence:
            raise ActivityStoreError("Summaries must end before the first live event")
        declared = raw.get("sequence", 0)
        last = max(
            events[-1].sequence if events else 0,
            summaries[-1].last_sequence if summaries else 0,
        )
        if isinstance(declared, int) and declared < last:
            raise ActivityStoreError("Snapshot sequence precedes its content")
        self._state.events = list(events)
        self._state.summaries = list(summaries)

    def integrity_check(self) -> tuple[ValidationIssue, ...]:
        """Validate ordering, checksums and summary coverage."""
        issues: list[ValidationIssue] = []
        previous = 0
        seen: set[int] = set()
        for position, event in enumerate(self._state.events):
            if event.sequence <= previous:
                issues.append(
                    ValidationIssue(
                        code=CODE_INVALID_SEQUENCE,
                        message="Events must be strictly increasing",
                        path=f"events[{position}]",
                    )
                )
            if event.sequence in seen:
                issues.append(
                    ValidationIssue(
                        code=CODE_DUPLICATE_SEQUENCE,
                        message=f"Duplicate sequence: {event.sequence}",
                        path=f"events[{position}]",
                    )
                )
            if not event.verify():
                issues.append(
                    ValidationIssue(
                        code=CODE_INVALID_CHECKSUM,
                        message=f"Checksum mismatch for event #{event.sequence}",
                        path=f"events[{position}]",
                    )
                )
            seen.add(event.sequence)
            previous = event.sequence
        summary_previous = 0
        for position, summary in enumerate(self._state.summaries):
            if summary.first_sequence <= summary_previous:
                issues.append(
                    ValidationIssue(
                        code=CODE_INVALID_SUMMARY,
                        message="Summaries must be disjoint and ordered",
                        path=f"summaries[{position}]",
                    )
                )
            if not summary.verify():
                issues.append(
                    ValidationIssue(
                        code=CODE_INVALID_CHECKSUM,
                        message="Summary checksum mismatch",
                        path=f"summaries[{position}]",
                    )
                )
            summary_previous = summary.last_sequence
        if (
            self._state.summaries
            and self._state.events
            and self._state.summaries[-1].last_sequence >= self._state.events[0].sequence
        ):
            issues.append(
                ValidationIssue(
                    code=CODE_INVALID_VALUE,
                    message="Summaries overlap live events",
                    path="summaries",
                )
            )
        return tuple(issues)

    def is_valid(self) -> bool:
        """Return whether the integrity check passes."""
        return not self.integrity_check()

    def segment(self, first: int, last: int) -> SummaryRecord:
        """Summarize live events inside an inclusive sequence range."""
        selected = [event for event in self._state.events if first <= event.sequence <= last]
        if not selected:
            raise ActivityStoreError(f"No events in range #{first}..#{last}")
        return summarize_segment(selected)

    def clear(self) -> None:
        """Drop every event and summary."""
        self._state.events.clear()
        self._state.summaries.clear()
