"""The activity service: the stateful facade over the timeline engine.

The service owns an :class:`ActivityStore` and a retention policy, validates
incoming payloads, and exposes paging, filtering, grouping, heatmap, digest,
gap detection, replay, merge and compaction as typed methods. Every mutation is
recorded in a monotonic audit log so the caller can explain what changed
without relying on a clock.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.activity.storage import ActivityStore
from redscribe.v6.activity.timeline import (
    activity_stats,
    build_heatmap,
    detect_gaps,
    filter_events,
    group_events,
    in_date_range,
    make_digest,
    page_events,
    period_label,
    replay_stream,
    subject_prefixes,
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
    parse_date_text,
)
from redscribe.v6.activity.validation import (
    require_valid,
    validate_compaction_payload,
    validate_cursor_payload,
    validate_event_mapping_list,
    validate_event_payload,
    validate_filter_payload,
    validate_retention_payload,
)
from redscribe.v6.foundation.types import Severity, ValidationIssue
from redscribe.v6.foundation.validation import ValidationReport


class ActivityError(ValueError):
    """Raised when the service rejects an activity operation."""


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """One deterministic record of a service mutation."""

    sequence: int
    action: str
    detail: str = ""

    def __post_init__(self) -> None:
        if self.sequence < 1:
            raise ValueError("Audit sequence must be positive")
        if not self.action:
            raise ValueError("Audit action cannot be blank")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"sequence": self.sequence, "action": self.action, "detail": self.detail}


@dataclass(frozen=True, slots=True)
class ActivityHealth:
    """A deterministic health snapshot of the activity subsystem."""

    status: str
    events: int
    summaries: int
    preserved: int
    total: int
    first_sequence: int
    last_sequence: int
    next_sequence: int
    gaps: int
    issues: tuple[ValidationIssue, ...]
    retention: RetentionPolicy

    @property
    def ok(self) -> bool:
        """Return whether the subsystem is healthy."""
        return self.status == "ok"

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "status": self.status,
            "version": ACTIVITY_VERSION,
            "events": self.events,
            "summaries": self.summaries,
            "preserved": self.preserved,
            "total": self.total,
            "first_sequence": self.first_sequence,
            "last_sequence": self.last_sequence,
            "next_sequence": self.next_sequence,
            "gaps": self.gaps,
            "issues": [issue.as_dict() for issue in self.issues],
            "retention": self.retention.as_dict(),
        }


@dataclass(slots=True)
class _ServiceState:
    """Mutable internals that are not part of a snapshot."""

    audit: list[AuditEntry] = field(default_factory=list)


class ActivityService:
    """Coordinates the store, retention policy and audit log."""

    def __init__(
        self,
        store: ActivityStore | None = None,
        retention: RetentionPolicy | None = None,
    ) -> None:
        self._store = ActivityStore() if store is None else store
        self._retention = RetentionPolicy() if retention is None else retention
        self._state = _ServiceState()

    @property
    def store(self) -> ActivityStore:
        """Return the backing store."""
        return self._store

    @property
    def retention(self) -> RetentionPolicy:
        """Return the active retention policy."""
        return self._retention

    def set_retention(self, policy: RetentionPolicy) -> RetentionPolicy:
        """Replace the retention policy."""
        if not isinstance(policy, RetentionPolicy):
            raise ActivityError("Retention must be a RetentionPolicy")
        self._retention = policy
        self._audit("retention.set", policy.as_dict().__str__())
        return self._retention

    def _audit(self, action: str, detail: str = "") -> AuditEntry:
        """Append one audit entry with a monotonic sequence."""
        entry = AuditEntry(sequence=len(self._state.audit) + 1, action=action, detail=detail)
        self._state.audit.append(entry)
        return entry

    def audit_entries(self) -> tuple[AuditEntry, ...]:
        """Return the audit log in order."""
        return tuple(self._state.audit)

    def record(
        self,
        kind: ActivityKind | str,
        actor: str,
        subject: str,
        payload: Mapping[str, Any] | None = None,
        severity: Severity | str = Severity.INFO,
        date: str = "",
    ) -> ActivityEvent:
        """Validate and append one event."""
        try:
            event = self._store.record(kind, actor, subject, payload, severity, date)
        except ValueError as error:
            raise ActivityError(str(error)) from error
        self._audit("event.append", f"#{event.sequence} {event.kind.value} {event.subject}")
        return event

    def record_many(self, entries: Iterable[Mapping[str, Any]]) -> tuple[ActivityEvent, ...]:
        """Append several events atomically: every entry validates or none is stored."""
        raw = tuple(entries)
        prepared: list[dict[str, Any]] = []
        for position, entry in enumerate(raw):
            if not isinstance(entry, Mapping):
                raise ActivityError(f"Entry {position} must be a mapping")
            candidate = dict(entry)
            candidate.pop("sequence", None)
            candidate.pop("checksum", None)
            prepared.append(candidate)
        # Dry-run the sequence-independent model for every entry first.
        base = self._store.next_sequence()
        for offset, entry in enumerate(prepared):
            report = validate_event_payload(entry, f"entries[{offset}]")
            try:
                require_valid(report, "Invalid activity event")
                ActivityEvent(
                    sequence=base + offset,
                    kind=ActivityKind.parse(str(entry.get("kind", ""))),
                    actor=str(entry.get("actor", "")),
                    subject=str(entry.get("subject", "")),
                    payload=dict(entry.get("payload", {})),
                    severity=Severity.parse(str(entry.get("severity", "info"))),
                    date=str(entry.get("date", "")),
                )
            except ValueError as error:
                raise ActivityError(str(error)) from error
        appended = tuple(
            self._store.record(
                kind=entry["kind"],
                actor=str(entry["actor"]),
                subject=str(entry["subject"]),
                payload=dict(entry.get("payload", {})),
                severity=entry.get("severity", Severity.INFO),
                date=str(entry.get("date", "")),
            )
            for entry in prepared
        )
        self._audit("event.append_many", f"{len(appended)} events")
        return appended

    def get(self, sequence: int) -> ActivityEvent:
        """Return one event or raise a not-found error."""
        event = self._store.get(sequence)
        if event is None:
            raise KeyError(sequence)
        return event

    def page(
        self,
        cursor: ActivityCursor | None = None,
        criteria: ActivityFilter | None = None,
    ) -> ActivityPage:
        """Return a cursor page, optionally filtered."""
        events = self._store.events if criteria is None else self._store.filtered(criteria)
        return page_events(events, cursor)

    def filter_events(self, criteria: ActivityFilter | None = None) -> tuple[ActivityEvent, ...]:
        """Return every event accepted by a filter."""
        return filter_events(self._store.events, criteria)

    def group(
        self,
        field: GroupField | str = GroupField.ACTOR,
        criteria: ActivityFilter | None = None,
    ) -> ActivityGrouping:
        """Group events by one dimension, optionally filtered."""
        return group_events(self.filter_events(criteria), field)

    def heatmap(self, criteria: ActivityFilter | None = None) -> ActivityHeatmap:
        """Build the calendar heatmap, optionally filtered."""
        return build_heatmap(self.filter_events(criteria))

    def digest(
        self,
        period: str = "all",
        since: str = "",
        until: str = "",
        top: int = 5,
    ) -> ActivityDigest:
        """Build a digest, optionally restricted to an inclusive date range."""
        if since:
            parse_date_text(since)
        if until:
            parse_date_text(until)
        label = period if period != "all" else period_label(since, until)
        selected = tuple(
            event for event in self._store.events if in_date_range(event, since, until)
        )
        return make_digest(selected, period=label, top=top)

    def gaps(self, start: int | None = None, end: int | None = None) -> tuple[SequenceGap, ...]:
        """Return missing sequence ranges in the live stream."""
        return detect_gaps(self._store.events, start=start, end=end)

    def replay(
        self,
        raw_events: Iterable[ActivityEvent | Mapping[str, Any]],
        start: int | None = None,
        apply: bool = False,
    ) -> ReplayReport:
        """Order and deduplicate an incoming stream; optionally replace the store."""
        events: list[ActivityEvent] = []
        for position, entry in enumerate(raw_events):
            if isinstance(entry, ActivityEvent):
                events.append(entry)
                continue
            entry_report, parsed = validate_event_mapping_list([entry], f"events[{position}]")
            require_valid(entry_report, "Invalid replay event")
            events.extend(parsed)
        result = replay_stream(events, start=start)
        if apply:
            if self._store.summaries:
                raise ActivityError("Cannot replay into a store with compaction summaries")
            self._store.replace(result.events)
            self._audit("stream.replay", f"{len(result.events)} events")
        return result

    def merge(
        self,
        other: ActivityStore | Iterable[ActivityEvent],
        apply: bool = False,
    ) -> MergeReport:
        """Merge another stream by sequence; optionally apply it."""
        report = self._store.merge(other)
        if apply:
            if self._store.summaries:
                raise ActivityError("Cannot merge into a store with compaction summaries")
            self._store.replace(report.events)
            self._audit(
                "stream.merge",
                f"{len(report.events)} events, {report.duplicates} duplicates",
            )
        return report

    def compact(
        self,
        keep_last: int | None = None,
        segment_size: int | None = None,
        max_summaries: int | None = None,
    ) -> CompactionResult:
        """Compact old events into summaries using policy defaults."""
        options: dict[str, Any] = {}
        if keep_last is not None:
            options["keep_last"] = keep_last
        if segment_size is not None:
            options["segment_size"] = segment_size
        if max_summaries is not None:
            options["max_summaries"] = max_summaries
        report = validate_compaction_payload(options)
        require_valid(report, "Invalid compaction options")
        result = self._store.compact(
            keep_last=self._retention.keep_last if keep_last is None else keep_last,
            segment_size=self._retention.segment_size if segment_size is None else segment_size,
            max_summaries=(
                self._retention.max_summaries if max_summaries is None else max_summaries
            ),
        )
        self._audit(
            "stream.compact",
            f"removed={result.removed} preserved={result.preserved}",
        )
        return result

    def apply_retention(self) -> CompactionResult | None:
        """Compact when the retention policy threshold is exceeded."""
        result = self._store.apply_retention(self._retention)
        if result is not None:
            self._audit(
                "stream.retention",
                f"removed={result.removed} preserved={result.preserved}",
            )
        return result

    def stats(self) -> ActivityStats:
        """Return descriptive statistics of live events."""
        return activity_stats(self._store.events)

    def subjects(self) -> tuple[str, ...]:
        """Return the sorted subject namespaces."""
        return subject_prefixes(self._store.events)

    def summaries(self) -> tuple[SummaryRecord, ...]:
        """Return compaction summaries."""
        return self._store.summaries

    def validate(self) -> ValidationReport:
        """Validate the store and return a merged report."""
        report = ValidationReport()
        report.extend(self._store.integrity_check())
        return report

    def health(self) -> ActivityHealth:
        """Return a deterministic health snapshot."""
        issues = self._store.integrity_check()
        return ActivityHealth(
            status="ok" if not issues else "degraded",
            events=len(self._store),
            summaries=len(self._store.summaries),
            preserved=self._store.preserved_count,
            total=self._store.total_count,
            first_sequence=self._store.first_sequence,
            last_sequence=self._store.last_sequence,
            next_sequence=self._store.next_sequence(),
            gaps=len(self._store.gaps()),
            issues=issues,
            retention=self._retention,
        )

    def snapshot(self) -> dict[str, object]:
        """Return the store snapshot plus the retention policy and audit log."""
        return {
            "store": self._store.snapshot(),
            "retention": self._retention.as_dict(),
            "audit": [entry.as_dict() for entry in self._state.audit],
        }

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Restore a snapshot produced by :meth:`snapshot`."""
        if not isinstance(payload, Mapping):
            raise ActivityError("Snapshot must be a mapping")
        raw_store = payload.get("store")
        if not isinstance(raw_store, Mapping):
            raise ActivityError("Snapshot is missing its store section")
        validate_retention_payload(payload.get("retention"), "snapshot.retention")
        self._store.restore(raw_store)
        raw_audit = payload.get("audit", ())
        if isinstance(raw_audit, list):
            self._state.audit = [
                AuditEntry(
                    sequence=int(entry.get("sequence", 0)),
                    action=str(entry.get("action", "")),
                    detail=str(entry.get("detail", "")),
                )
                for entry in raw_audit
                if isinstance(entry, Mapping) and entry.get("action")
            ]
        raw_retention = payload.get("retention")
        if isinstance(raw_retention, Mapping):
            self._retention = RetentionPolicy(
                keep_last=int(raw_retention.get("keep_last", RetentionPolicy().keep_last)),
                max_events=(
                    None
                    if raw_retention.get("max_events") is None
                    else int(raw_retention["max_events"])
                ),
                segment_size=int(raw_retention.get("segment_size", RetentionPolicy().segment_size)),
                max_summaries=(
                    None
                    if raw_retention.get("max_summaries") is None
                    else int(raw_retention["max_summaries"])
                ),
            )
        self._audit("service.restore", f"#{self._store.last_sequence}")

    def clear(self) -> None:
        """Drop all events, summaries and audit history."""
        self._store.clear()
        self._state.audit.clear()

    def validate_cursor(self, raw: object) -> ValidationReport:
        """Validate a cursor payload without building it."""
        return validate_cursor_payload(raw)

    def validate_filter(self, raw: object) -> ValidationReport:
        """Validate a filter payload without building it."""
        return validate_filter_payload(raw)


SEED_EVENTS: tuple[dict[str, Any], ...] = (
    {
        "kind": "created",
        "actor": "alice",
        "subject": "engagement:acme",
        "payload": {"title": "ACME external", "scope": "external"},
        "severity": "info",
        "date": "2026-01-05",
    },
    {
        "kind": "created",
        "actor": "alice",
        "subject": "finding:web-01",
        "payload": {"title": "Reflected XSS", "cvss": 6.1},
        "severity": "warning",
        "date": "2026-01-05",
    },
    {
        "kind": "executed",
        "actor": "scanner",
        "subject": "command:nuclei",
        "payload": {"target": "https://acme.example", "templates": 42},
        "severity": "info",
        "date": "2026-01-06",
    },
    {
        "kind": "updated",
        "actor": "bob",
        "subject": "finding:web-01",
        "payload": {"status": "triaged", "owner": "bob"},
        "severity": "success",
        "date": "2026-01-07",
    },
    {
        "kind": "flagged",
        "actor": "scanner",
        "subject": "evidence:capture-2",
        "payload": {"reason": "secret detected", "rule": "bearer"},
        "severity": "error",
        "date": "2026-01-07",
    },
    {
        "kind": "auth",
        "actor": "bob",
        "subject": "user:bob",
        "payload": {"result": "login", "mfa": True},
        "severity": "info",
        "date": "2026-01-08",
    },
    {
        "kind": "resolved",
        "actor": "carol",
        "subject": "finding:web-01",
        "payload": {"resolution": "patched", "verified": True},
        "severity": "success",
        "date": "2026-01-09",
    },
    {
        "kind": "export",
        "actor": "carol",
        "subject": "report:acme-q1",
        "payload": {"format": "pdf", "pages": 12},
        "severity": "info",
        "date": "2026-01-09",
    },
)


def create_service(seed: bool = False, retention: RetentionPolicy | None = None) -> ActivityService:
    """Build a service, optionally loading the deterministic demo stream."""
    service = ActivityService(retention=retention)
    if seed:
        service.record_many(SEED_EVENTS)
    return service
