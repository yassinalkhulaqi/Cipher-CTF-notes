"""Immutable value models for the v6 timeline & activity engine.

The activity domain is an append-only stream of :class:`ActivityEvent` records
ordered by a strictly increasing integer sequence. Everything downstream --
cursor pages, groups, heatmap buckets, digests, compaction summaries and merged
streams -- is derived from those records without ever reading a clock or a
random source. Ordering is sequence-based and calendar buckets come only from
the ISO date strings carried by events, so every serialized form is
reproducible and can be hashed with
:func:`redscribe.v6.foundation.types.canonical_json`.

Models are frozen slotted dataclasses; collections are tuples or freshly
copied mappings, so callers can never mutate stored state through a result.
"""

from __future__ import annotations

import datetime as _datetime
import hashlib
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum
from typing import Any

from redscribe.v6.foundation.types import Severity, canonical_json

ACTIVITY_VERSION = "6.0"
MAX_ACTOR_LENGTH = 64
MAX_SUBJECT_LENGTH = 160
MAX_PAYLOAD_KEYS = 64
MAX_SUMMARY_LENGTH = 160
MAX_SEARCH_LENGTH = 120
MAX_EVENTS = 100_000
DEFAULT_PAGE_LIMIT = 50
MAX_PAGE_LIMIT = 500
DEFAULT_TOP_ACTORS = 5
DEFAULT_KEEP_LAST = 100
DEFAULT_SEGMENT_SIZE = 100
MAX_HIGHLIGHTS = 6
HEAT_LEVELS = 4
WEEKDAY_NAMES: tuple[str, ...] = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

_ACTOR_PATTERN = re.compile(r"^[a-z0-9][a-z0-9 ._@-]*$")
_SUBJECT_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]*$")
_PREFIX_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]*$")
_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CONTROL_PATTERN = re.compile(r"[\x00-\x1f\x7f]")


class ActivityKind(str, Enum):
    """Classification of an event appended to the activity stream."""

    CREATED = "created"
    UPDATED = "updated"
    DELETED = "deleted"
    VIEWED = "viewed"
    EXECUTED = "executed"
    FLAGGED = "flagged"
    RESOLVED = "resolved"
    AUTH = "auth"
    EXPORT = "export"
    SYSTEM = "system"

    @classmethod
    def parse(cls, value: ActivityKind | str) -> ActivityKind:
        """Parse an activity kind from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown activity kind: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class GroupField(str, Enum):
    """Dimensions that an activity stream can be grouped by."""

    ACTOR = "actor"
    KIND = "kind"
    SUBJECT = "subject"
    SEVERITY = "severity"

    @classmethod
    def parse(cls, value: GroupField | str) -> GroupField:
        """Parse a grouping field from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown group field: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


def normalize_actor(raw: object) -> str:
    """Validate and normalize an actor name to lowercase."""
    if not isinstance(raw, str):
        raise ValueError("Actor must be a string")
    normalized = " ".join(raw.split()).casefold()
    if not normalized or len(normalized) > MAX_ACTOR_LENGTH:
        raise ValueError(f"Actor must be 1-{MAX_ACTOR_LENGTH} characters")
    if not _ACTOR_PATTERN.match(normalized):
        raise ValueError(f"Invalid actor: {raw}")
    return normalized


def normalize_subject(raw: object) -> str:
    """Validate and normalize a subject reference."""
    if not isinstance(raw, str):
        raise ValueError("Subject must be a string")
    normalized = raw.strip()
    if not normalized or len(normalized) > MAX_SUBJECT_LENGTH:
        raise ValueError(f"Subject must be 1-{MAX_SUBJECT_LENGTH} characters")
    if not _SUBJECT_PATTERN.match(normalized):
        raise ValueError(f"Invalid subject: {raw}")
    return normalized


def normalize_subject_prefix(raw: object) -> str:
    """Validate a subject prefix used by filters."""
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise ValueError("Subject prefix must be a string")
    normalized = raw.strip()
    if not normalized:
        return ""
    if len(normalized) > MAX_SUBJECT_LENGTH or not _PREFIX_PATTERN.match(normalized):
        raise ValueError(f"Invalid subject prefix: {raw}")
    return normalized


def normalize_search(raw: object) -> str:
    """Validate and normalize bounded search text."""
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise ValueError("Search text must be a string")
    normalized = raw.strip().casefold()
    if not normalized:
        return ""
    if len(normalized) > MAX_SEARCH_LENGTH:
        raise ValueError(f"Search text must be at most {MAX_SEARCH_LENGTH} characters")
    if _CONTROL_PATTERN.search(normalized):
        raise ValueError("Search text contains control characters")
    return normalized


def parse_date_text(raw: object) -> date:
    """Parse a strict ISO ``YYYY-MM-DD`` date string."""
    if not isinstance(raw, str) or not _DATE_PATTERN.match(raw.strip()):
        raise ValueError(f"Invalid ISO date: {raw}")
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as error:
        raise ValueError(f"Invalid ISO date: {raw}") from error


def format_date(value: date) -> str:
    """Render a date as ISO text."""
    return value.isoformat()


def weekday_index(value: date) -> int:
    """Return the weekday index with Monday as zero."""
    return value.weekday()


def add_days(value: date, days: int) -> date:
    """Return a date shifted by a number of days."""
    return value + timedelta(days=days)


def stable_checksum(value: object) -> str:
    """Return a deterministic SHA-256 checksum of any supported value."""
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _render_scalar(value: object) -> str:
    """Render one payload value compactly for a summary line."""
    if isinstance(value, str):
        text = value if len(value) <= 40 else f"{value[:39]}…"
        return text.replace("\n", " ").replace("\r", " ")
    if isinstance(value, (int, float, bool)) or value is None:
        return canonical_json(value)
    return canonical_json(value)


def summarize_payload(
    payload: Mapping[str, Any],
    limit: int = MAX_SUMMARY_LENGTH,
) -> str:
    """Render a deterministic, bounded summary of an event payload."""
    if limit < 1:
        return ""
    parts = [f"{key}={_render_scalar(payload[key])}" for key in sorted(payload)]
    text = ", ".join(parts)
    if len(text) <= limit:
        return text
    return f"{text[: limit - 1]}…"


def summarize_payload_keys(payload: Mapping[str, Any]) -> tuple[str, ...]:
    """Return the sorted payload keys."""
    return tuple(sorted(payload))


@dataclass(frozen=True, slots=True)
class ActivityEvent:
    """One immutable record in an append-only activity stream."""

    sequence: int
    kind: ActivityKind
    actor: str
    subject: str
    payload: Mapping[str, Any] = field(default_factory=dict)
    severity: Severity = Severity.INFO
    date: str = ""
    checksum: str = ""

    def __post_init__(self) -> None:
        if (
            not isinstance(self.sequence, int)
            or isinstance(self.sequence, bool)
            or self.sequence < 1
        ):
            raise ValueError("Event sequence must be a positive integer")
        object.__setattr__(self, "kind", ActivityKind.parse(self.kind))
        object.__setattr__(self, "severity", Severity.parse(self.severity))
        object.__setattr__(self, "actor", normalize_actor(self.actor))
        object.__setattr__(self, "subject", normalize_subject(self.subject))
        if not isinstance(self.payload, Mapping):
            raise ValueError("Event payload must be a mapping")
        if len(self.payload) > MAX_PAYLOAD_KEYS:
            raise ValueError(f"Event supports at most {MAX_PAYLOAD_KEYS} payload keys")
        for key in self.payload:
            if not isinstance(key, str) or not key:
                raise ValueError("Payload keys must be non-empty strings")
            if len(key) > 64:
                raise ValueError("Payload key is too long")
        copied = dict(self.payload)
        try:
            canonical_json(copied)
        except (TypeError, ValueError) as error:
            raise ValueError(f"Payload is not JSON-serializable: {error}") from error
        object.__setattr__(self, "payload", copied)
        if self.date:
            parse_date_text(self.date)
        expected = self.compute_checksum()
        if self.checksum and self.checksum != expected:
            raise ValueError(f"Checksum mismatch for event #{self.sequence}")
        object.__setattr__(self, "checksum", expected)

    def content(self) -> dict[str, object]:
        """Return the checked content without the checksum field."""
        return {
            "sequence": self.sequence,
            "kind": self.kind.value,
            "actor": self.actor,
            "subject": self.subject,
            "payload": dict(self.payload),
            "severity": self.severity.value,
            "date": self.date,
        }

    def compute_checksum(self) -> str:
        """Return the deterministic checksum of this event."""
        return stable_checksum(self.content())

    def verify(self) -> bool:
        """Return whether the checksum still matches the content."""
        return self.checksum == self.compute_checksum()

    @property
    def summary(self) -> str:
        """Return the bounded payload summary used by text search."""
        return summarize_payload(self.payload)

    @property
    def has_date(self) -> bool:
        """Return whether the event carries a calendar date."""
        return bool(self.date)

    def day(self) -> _datetime.date | None:
        """Return the parsed date, if any."""
        return parse_date_text(self.date) if self.date else None

    def is_at_least(self, severity: Severity | str) -> bool:
        """Return whether the event meets a severity floor."""
        return self.severity.dominates(severity)

    def with_severity(self, severity: Severity | str) -> ActivityEvent:
        """Return a copy with a different severity."""
        return ActivityEvent(
            sequence=self.sequence,
            kind=self.kind,
            actor=self.actor,
            subject=self.subject,
            payload=dict(self.payload),
            severity=Severity.parse(severity),
            date=self.date,
        )

    def with_date(self, date_text: str) -> ActivityEvent:
        """Return a copy carrying a date string."""
        return ActivityEvent(
            sequence=self.sequence,
            kind=self.kind,
            actor=self.actor,
            subject=self.subject,
            payload=dict(self.payload),
            severity=self.severity,
            date=date_text,
        )

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> ActivityEvent:
        """Build an event from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Event payload must be a mapping")
        for name in ("sequence", "kind", "actor", "subject"):
            if name not in raw:
                raise ValueError(f"Missing event field: {name}")
        return cls(
            sequence=int(raw["sequence"]),
            kind=ActivityKind.parse(str(raw["kind"])),
            actor=str(raw["actor"]),
            subject=str(raw["subject"]),
            payload=dict(raw.get("payload", {})),
            severity=Severity.parse(str(raw.get("severity", Severity.INFO.value))),
            date=str(raw.get("date", "")),
            checksum=str(raw.get("checksum", "")),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "kind": self.kind.value,
            "actor": self.actor,
            "subject": self.subject,
            "payload": dict(self.payload),
            "severity": self.severity.value,
            "date": self.date,
            "summary": self.summary,
            "checksum": self.checksum,
        }


@dataclass(frozen=True, slots=True)
class ActivityCursor:
    """A sequence-based read position with exclusive bounds and a page size."""

    after: int = 0
    before: int | None = None
    limit: int = DEFAULT_PAGE_LIMIT

    def __post_init__(self) -> None:
        for name, value in (("after", self.after), ("limit", self.limit)):
            if not isinstance(value, int) or isinstance(value, bool):
                raise ValueError(f"Cursor {name} must be an integer")
        if self.after < 0:
            raise ValueError("Cursor after must be non-negative")
        if not 1 <= self.limit <= MAX_PAGE_LIMIT:
            raise ValueError(f"Cursor limit must be between 1 and {MAX_PAGE_LIMIT}")
        if self.before is not None:
            if not isinstance(self.before, int) or isinstance(self.before, bool):
                raise ValueError("Cursor before must be an integer")
            if self.before <= self.after:
                raise ValueError("Cursor before must be greater than after")

    def matches(self, event: ActivityEvent) -> bool:
        """Return whether an event is visible from this cursor."""
        if event.sequence <= self.after:
            return False
        return self.before is None or event.sequence < self.before

    def advanced(self, sequence: int) -> ActivityCursor:
        """Return a cursor positioned after a sequence."""
        return ActivityCursor(
            after=max(self.after, sequence),
            before=self.before,
            limit=self.limit,
        )

    def rewind_before(self, sequence: int) -> ActivityCursor:
        """Return a cursor that reads the page ending before a sequence."""
        return ActivityCursor(after=0, before=max(1, sequence), limit=self.limit)

    def with_limit(self, limit: int) -> ActivityCursor:
        """Return a cursor with a different page size."""
        return ActivityCursor(after=self.after, before=self.before, limit=limit)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"after": self.after, "before": self.before, "limit": self.limit}


@dataclass(frozen=True, slots=True)
class ActivityPage:
    """One cursor page of events plus navigation cursors."""

    items: tuple[ActivityEvent, ...]
    cursor: ActivityCursor
    total: int
    has_more: bool

    def __post_init__(self) -> None:
        object.__setattr__(self, "items", tuple(self.items))
        if self.total < 0:
            raise ValueError("Page total cannot be negative")

    @property
    def returned(self) -> int:
        """Return the number of items on this page."""
        return len(self.items)

    @property
    def sequences(self) -> tuple[int, ...]:
        """Return the sequences of the page items."""
        return tuple(item.sequence for item in self.items)

    @property
    def next_cursor(self) -> ActivityCursor | None:
        """Return the cursor for the following page, if any."""
        if not self.has_more or not self.items:
            return None
        return self.cursor.advanced(self.items[-1].sequence)

    @property
    def previous_cursor(self) -> ActivityCursor | None:
        """Return the cursor for the preceding page, if any."""
        if not self.items:
            return None
        return ActivityCursor(after=0, before=self.items[0].sequence, limit=self.cursor.limit)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "items": [item.as_dict() for item in self.items],
            "cursor": self.cursor.as_dict(),
            "total": self.total,
            "returned": self.returned,
            "has_more": self.has_more,
            "next": None if self.next_cursor is None else self.next_cursor.as_dict(),
            "previous": (None if self.previous_cursor is None else self.previous_cursor.as_dict()),
        }


@dataclass(frozen=True, slots=True)
class SequenceGap:
    """An inclusive range of missing sequence numbers."""

    start: int
    end: int

    def __post_init__(self) -> None:
        if self.start < 1 or self.end < self.start:
            raise ValueError("Gap requires 1 <= start <= end")

    @property
    def count(self) -> int:
        """Return how many sequences are missing."""
        return self.end - self.start + 1

    def merge(self, other: SequenceGap) -> SequenceGap:
        """Return the union of two overlapping or adjacent gaps."""
        if other.start > self.end + 1 or self.start > other.end + 1:
            raise ValueError("Gaps do not overlap or touch")
        return SequenceGap(start=min(self.start, other.start), end=max(self.end, other.end))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"start": self.start, "end": self.end, "count": self.count}


@dataclass(frozen=True, slots=True)
class ActivityFilter:
    """A conjunction of stream filters applied to events."""

    kinds: frozenset[ActivityKind] = field(default_factory=frozenset)
    actor: str = ""
    min_severity: Severity | None = None
    subject_prefix: str = ""
    search: str = ""

    def __post_init__(self) -> None:
        resolved = frozenset(ActivityKind.parse(kind) for kind in self.kinds)
        object.__setattr__(self, "kinds", resolved)
        if self.actor:
            object.__setattr__(self, "actor", normalize_actor(self.actor))
        if self.min_severity is not None:
            object.__setattr__(self, "min_severity", Severity.parse(self.min_severity))
        object.__setattr__(
            self,
            "subject_prefix",
            normalize_subject_prefix(self.subject_prefix),
        )
        object.__setattr__(self, "search", normalize_search(self.search))

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> ActivityFilter:
        """Build a filter from an API payload."""
        if not isinstance(raw, Mapping):
            raise ValueError("Filter must be a mapping")
        raw_kinds = raw.get("kinds", ())
        if isinstance(raw_kinds, (str, ActivityKind)):
            raw_kinds = (raw_kinds,)
        severity = raw.get("min_severity")
        return cls(
            kinds=frozenset(ActivityKind.parse(kind) for kind in raw_kinds),
            actor=str(raw.get("actor", "")),
            min_severity=None if severity is None else Severity.parse(severity),
            subject_prefix=str(raw.get("subject_prefix", "")),
            search=str(raw.get("search", "")),
        )

    @property
    def is_empty(self) -> bool:
        """Return whether the filter accepts every event."""
        return (
            not self.kinds
            and not self.actor
            and self.min_severity is None
            and not self.subject_prefix
            and not self.search
        )

    def matches(self, event: ActivityEvent) -> bool:
        """Return whether an event passes every active condition."""
        if self.kinds and event.kind not in self.kinds:
            return False
        if self.actor and event.actor != self.actor:
            return False
        if self.min_severity is not None and not event.severity.dominates(self.min_severity):
            return False
        if self.subject_prefix and not event.subject.startswith(self.subject_prefix):
            return False
        return not (self.search and self.search not in event.summary.casefold())

    def with_kinds(self, kinds: Iterable[ActivityKind | str]) -> ActivityFilter:
        """Return a copy restricted to a set of kinds."""
        return ActivityFilter(
            kinds=frozenset(ActivityKind.parse(kind) for kind in kinds),
            actor=self.actor,
            min_severity=self.min_severity,
            subject_prefix=self.subject_prefix,
            search=self.search,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kinds": sorted(kind.value for kind in self.kinds),
            "actor": self.actor,
            "min_severity": None if self.min_severity is None else self.min_severity.value,
            "subject_prefix": self.subject_prefix,
            "search": self.search,
        }

    def describe(self) -> str:
        """Return a compact human-readable description."""
        parts = []
        if self.kinds:
            parts.append("kinds=" + ",".join(sorted(kind.value for kind in self.kinds)))
        if self.actor:
            parts.append(f"actor={self.actor}")
        if self.min_severity is not None:
            parts.append(f"severity>={self.min_severity.value}")
        if self.subject_prefix:
            parts.append(f"subject={self.subject_prefix}*")
        if self.search:
            parts.append(f"search={self.search}")
        return " ".join(parts) if parts else "all events"


@dataclass(frozen=True, slots=True)
class GroupCount:
    """Aggregated counts for one group key."""

    key: str
    count: int
    first_sequence: int
    last_sequence: int
    by_severity: Mapping[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.key:
            raise ValueError("Group key cannot be blank")
        if self.count < 1:
            raise ValueError("Group count must be positive")
        if self.first_sequence < 1 or self.last_sequence < self.first_sequence:
            raise ValueError("Invalid group sequence range")
        object.__setattr__(self, "by_severity", dict(self.by_severity))

    @property
    def span(self) -> int:
        """Return the sequence span covered by the group."""
        return self.last_sequence - self.first_sequence

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "key": self.key,
            "count": self.count,
            "first_sequence": self.first_sequence,
            "last_sequence": self.last_sequence,
            "by_severity": dict(self.by_severity),
        }


@dataclass(frozen=True, slots=True)
class ActivityGrouping:
    """A full grouping of events by one dimension."""

    field: GroupField
    groups: tuple[GroupCount, ...]
    total: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "field", GroupField.parse(self.field))
        object.__setattr__(self, "groups", tuple(self.groups))
        if self.total != sum(group.count for group in self.groups):
            raise ValueError("Grouping total must equal the sum of group counts")

    def keys(self) -> tuple[str, ...]:
        """Return the group keys in order."""
        return tuple(group.key for group in self.groups)

    def top(self, limit: int = DEFAULT_TOP_ACTORS) -> tuple[GroupCount, ...]:
        """Return the largest groups, breaking ties by key."""
        ordered = sorted(self.groups, key=lambda group: (-group.count, group.key))
        return tuple(ordered[: max(0, limit)])

    def count_for(self, key: str) -> int:
        """Return the count of one group, or zero."""
        return next((group.count for group in self.groups if group.key == key), 0)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "field": self.field.value,
            "groups": [group.as_dict() for group in self.groups],
            "total": self.total,
        }


@dataclass(frozen=True, slots=True)
class HeatCell:
    """One calendar day of activity in a heatmap."""

    date: str
    count: int
    level: int
    first_sequence: int
    last_sequence: int
    by_severity: Mapping[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        parse_date_text(self.date)
        if self.count < 1:
            raise ValueError("Heat cell count must be positive")
        if not 1 <= self.level <= HEAT_LEVELS:
            raise ValueError(f"Heat level must be between 1 and {HEAT_LEVELS}")
        if self.first_sequence < 1 or self.last_sequence < self.first_sequence:
            raise ValueError("Invalid heat cell sequence range")
        object.__setattr__(self, "by_severity", dict(self.by_severity))

    @property
    def weekday(self) -> int:
        """Return the weekday index of the cell date."""
        return weekday_index(parse_date_text(self.date))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "date": self.date,
            "count": self.count,
            "level": self.level,
            "first_sequence": self.first_sequence,
            "last_sequence": self.last_sequence,
            "by_severity": dict(self.by_severity),
        }


def heat_level(count: int, max_count: int) -> int:
    """Return a 1..4 heat level for a count within a maximum."""
    if count <= 0 or max_count <= 0:
        return 0
    if count >= max_count:
        return HEAT_LEVELS
    scaled = (count * HEAT_LEVELS + max_count - 1) // max_count
    return max(1, min(HEAT_LEVELS, scaled))


@dataclass(frozen=True, slots=True)
class ActivityHeatmap:
    """Deterministic calendar buckets derived from event date strings."""

    cells: tuple[HeatCell, ...]
    max_count: int
    total: int
    undated: int
    weekday_totals: tuple[int, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "cells", tuple(self.cells))
        if len(self.weekday_totals) != 7:
            raise ValueError("Weekday totals must have seven entries")
        if any(value < 0 for value in self.weekday_totals):
            raise ValueError("Weekday totals cannot be negative")
        dates = [cell.date for cell in self.cells]
        if dates != sorted(dates) or len(set(dates)) != len(dates):
            raise ValueError("Heatmap cells must be unique and date-ordered")
        if sum(self.weekday_totals) != self.total:
            raise ValueError("Weekday totals must sum to the dated total")

    @property
    def days(self) -> int:
        """Return the number of active days."""
        return len(self.cells)

    @property
    def peak(self) -> HeatCell | None:
        """Return the busiest day, earliest on ties."""
        best: HeatCell | None = None
        for cell in self.cells:
            if best is None or cell.count > best.count:
                best = cell
        return best

    @property
    def peak_date(self) -> str:
        """Return the busiest day's date, or an empty string."""
        peak = self.peak
        return "" if peak is None else peak.date

    def cell(self, date_text: str) -> HeatCell | None:
        """Return the cell for a date, if present."""
        return next((cell for cell in self.cells if cell.date == date_text), None)

    def calendar_weeks(self) -> tuple[tuple[str | None, ...], ...]:
        """Return Monday-first calendar rows spanning every active date."""
        if not self.cells:
            return ()
        first = parse_date_text(self.cells[0].date)
        last = parse_date_text(self.cells[-1].date)
        start = add_days(first, -weekday_index(first))
        known = {cell.date for cell in self.cells}
        rows: list[tuple[str | None, ...]] = []
        cursor = start
        while cursor <= last:
            row: list[str | None] = []
            for offset in range(7):
                day = add_days(cursor, offset)
                text = format_date(day)
                row.append(text if text in known else None)
            rows.append(tuple(row))
            cursor = add_days(cursor, 7)
        return tuple(rows)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "cells": [cell.as_dict() for cell in self.cells],
            "max_count": self.max_count,
            "total": self.total,
            "undated": self.undated,
            "days": self.days,
            "peak_date": self.peak_date,
            "weekday_totals": list(self.weekday_totals),
            "weeks": [list(row) for row in self.calendar_weeks()],
        }


@dataclass(frozen=True, slots=True)
class DigestTopActor:
    """One actor entry in a digest leaderboard."""

    actor: str
    count: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "actor", normalize_actor(self.actor))
        if self.count < 1:
            raise ValueError("Top actor count must be positive")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"actor": self.actor, "count": self.count}


@dataclass(frozen=True, slots=True)
class ActivityDigest:
    """A deterministic summary of a period of activity."""

    period: str
    count: int
    by_kind: Mapping[str, int]
    by_severity: Mapping[str, int]
    top_actors: tuple[DigestTopActor, ...]
    highlights: tuple[str, ...]
    first_sequence: int
    last_sequence: int
    gap_count: int
    checksum: str

    def __post_init__(self) -> None:
        if not self.period:
            raise ValueError("Digest period cannot be blank")
        object.__setattr__(self, "by_kind", dict(self.by_kind))
        object.__setattr__(self, "by_severity", dict(self.by_severity))
        object.__setattr__(self, "top_actors", tuple(self.top_actors))
        object.__setattr__(self, "highlights", tuple(self.highlights))
        if self.count < 0:
            raise ValueError("Digest count cannot be negative")
        if self.gap_count < 0:
            raise ValueError("Digest gap count cannot be negative")

    @property
    def actor_count(self) -> int:
        """Return the number of listed top actors."""
        return len(self.top_actors)

    def render_text(self) -> str:
        """Render the digest as deterministic plain text."""
        lines = [
            "Activity digest",
            f"period: {self.period}",
            f"events: {self.count}",
            f"range: #{self.first_sequence}..#{self.last_sequence}",
        ]
        kinds = ", ".join(f"{key}={self.by_kind[key]}" for key in sorted(self.by_kind))
        severities = ", ".join(f"{key}={self.by_severity[key]}" for key in sorted(self.by_severity))
        lines.append(f"kinds: {kinds or 'none'}")
        lines.append(f"severities: {severities or 'none'}")
        lines.append("top actors:")
        if self.top_actors:
            lines.extend(f"  {entry.actor}: {entry.count}" for entry in self.top_actors)
        else:
            lines.append("  none")
        lines.append("highlights:")
        if self.highlights:
            lines.extend(f"  - {highlight}" for highlight in self.highlights)
        else:
            lines.append("  none")
        lines.append(f"checksum: {self.checksum}")
        return "\n".join(lines)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "period": self.period,
            "count": self.count,
            "by_kind": dict(self.by_kind),
            "by_severity": dict(self.by_severity),
            "top_actors": [entry.as_dict() for entry in self.top_actors],
            "highlights": list(self.highlights),
            "first_sequence": self.first_sequence,
            "last_sequence": self.last_sequence,
            "gap_count": self.gap_count,
            "checksum": self.checksum,
        }


@dataclass(frozen=True, slots=True)
class SummaryRecord:
    """A compacted segment that preserves the counts of folded events."""

    first_sequence: int
    last_sequence: int
    count: int
    by_kind: Mapping[str, int] = field(default_factory=dict)
    by_actor: Mapping[str, int] = field(default_factory=dict)
    by_severity: Mapping[str, int] = field(default_factory=dict)
    checksum: str = ""

    def __post_init__(self) -> None:
        if self.first_sequence < 1 or self.last_sequence < self.first_sequence:
            raise ValueError("Invalid summary sequence range")
        if self.count < 1:
            raise ValueError("Summary count must be positive")
        for name, values in (
            ("by_kind", self.by_kind),
            ("by_actor", self.by_actor),
            ("by_severity", self.by_severity),
        ):
            if not isinstance(values, Mapping):
                raise ValueError(f"Summary {name} must be a mapping")
            if sum(int(value) for value in values.values()) != self.count:
                raise ValueError(f"Summary {name} counts must sum to the total")
            object.__setattr__(self, name, dict(values))
        expected = self.compute_checksum()
        if self.checksum and self.checksum != expected:
            raise ValueError("Summary checksum mismatch")
        object.__setattr__(self, "checksum", expected)

    def content(self) -> dict[str, object]:
        """Return the checked content without the checksum."""
        return {
            "first_sequence": self.first_sequence,
            "last_sequence": self.last_sequence,
            "count": self.count,
            "by_kind": dict(self.by_kind),
            "by_actor": dict(self.by_actor),
            "by_severity": dict(self.by_severity),
        }

    def compute_checksum(self) -> str:
        """Return the deterministic checksum of this summary."""
        return stable_checksum(self.content())

    def verify(self) -> bool:
        """Return whether the checksum still matches the content."""
        return self.checksum == self.compute_checksum()

    def covers(self, sequence: int) -> bool:
        """Return whether a sequence falls inside the summarized range."""
        return self.first_sequence <= sequence <= self.last_sequence

    def merged_with(self, other: SummaryRecord) -> SummaryRecord:
        """Return a summary spanning both, requiring disjoint ordered ranges."""
        if other.first_sequence <= self.last_sequence:
            raise ValueError("Summaries must be disjoint and ordered to merge")
        return SummaryRecord(
            first_sequence=self.first_sequence,
            last_sequence=other.last_sequence,
            count=self.count + other.count,
            by_kind=_sum_counts(self.by_kind, other.by_kind),
            by_actor=_sum_counts(self.by_actor, other.by_actor),
            by_severity=_sum_counts(self.by_severity, other.by_severity),
        )

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> SummaryRecord:
        """Build a summary from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Summary payload must be a mapping")
        return cls(
            first_sequence=int(raw["first_sequence"]),
            last_sequence=int(raw["last_sequence"]),
            count=int(raw["count"]),
            by_kind={str(key): int(value) for key, value in dict(raw.get("by_kind", {})).items()},
            by_actor={str(key): int(value) for key, value in dict(raw.get("by_actor", {})).items()},
            by_severity={
                str(key): int(value) for key, value in dict(raw.get("by_severity", {})).items()
            },
            checksum=str(raw.get("checksum", "")),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            **self.content(),
            "checksum": self.checksum,
        }


def _sum_counts(left: Mapping[str, int], right: Mapping[str, int]) -> dict[str, int]:
    """Sum two count mappings deterministically."""
    merged = {str(key): int(value) for key, value in left.items()}
    for key, value in right.items():
        merged[str(key)] = merged.get(str(key), 0) + int(value)
    return {key: merged[key] for key in sorted(merged)}


@dataclass(frozen=True, slots=True)
class CompactionResult:
    """The outcome of folding old events into summary records."""

    kept: tuple[ActivityEvent, ...]
    summaries: tuple[SummaryRecord, ...]
    removed: int
    preserved: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "kept", tuple(self.kept))
        object.__setattr__(self, "summaries", tuple(self.summaries))
        if self.removed < 0 or self.preserved < 0:
            raise ValueError("Compaction counts cannot be negative")

    @property
    def total(self) -> int:
        """Return the total number of events represented after compaction."""
        return len(self.kept) + self.preserved

    @property
    def changed(self) -> bool:
        """Return whether the compaction folded anything."""
        return self.removed > 0

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kept": len(self.kept),
            "summaries": [summary.as_dict() for summary in self.summaries],
            "removed": self.removed,
            "preserved": self.preserved,
            "total": self.total,
        }


@dataclass(frozen=True, slots=True)
class MergeConflict:
    """A sequence present in both streams with different content."""

    sequence: int
    kept_checksum: str
    dropped_checksum: str

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "kept_checksum": self.kept_checksum,
            "dropped_checksum": self.dropped_checksum,
        }


@dataclass(frozen=True, slots=True)
class MergeReport:
    """The merged stream plus duplicate and conflict accounting."""

    events: tuple[ActivityEvent, ...]
    duplicates: int
    conflicts: tuple[MergeConflict, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "events", tuple(self.events))
        object.__setattr__(self, "conflicts", tuple(self.conflicts))
        if self.duplicates < 0:
            raise ValueError("Duplicate count cannot be negative")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "events": [event.as_dict() for event in self.events],
            "duplicates": self.duplicates,
            "conflicts": [conflict.as_dict() for conflict in self.conflicts],
            "count": len(self.events),
        }


@dataclass(frozen=True, slots=True)
class ReplayReport:
    """The ordered result of replaying an incoming event stream."""

    events: tuple[ActivityEvent, ...]
    gaps: tuple[SequenceGap, ...]
    duplicates: int
    skipped: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "events", tuple(self.events))
        object.__setattr__(self, "gaps", tuple(self.gaps))
        if self.duplicates < 0 or self.skipped < 0:
            raise ValueError("Replay counts cannot be negative")

    @property
    def missing(self) -> int:
        """Return the number of missing sequences."""
        return sum(gap.count for gap in self.gaps)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "events": [event.as_dict() for event in self.events],
            "gaps": [gap.as_dict() for gap in self.gaps],
            "duplicates": self.duplicates,
            "skipped": self.skipped,
            "missing": self.missing,
        }


@dataclass(frozen=True, slots=True)
class ActivityStats:
    """Descriptive statistics over a collection of events."""

    count: int
    first_sequence: int
    last_sequence: int
    actors: int
    subjects: int
    kinds: Mapping[str, int]
    severities: Mapping[str, int]
    dated: int
    undated: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "kinds", dict(self.kinds))
        object.__setattr__(self, "severities", dict(self.severities))

    @property
    def span(self) -> int:
        """Return the sequence span, zero for an empty stream."""
        return 0 if self.count == 0 else self.last_sequence - self.first_sequence

    @property
    def has_gaps(self) -> bool:
        """Return whether the sequence span exceeds the event count."""
        return self.count > 0 and self.span + 1 != self.count

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "count": self.count,
            "first_sequence": self.first_sequence,
            "last_sequence": self.last_sequence,
            "span": self.span,
            "actors": self.actors,
            "subjects": self.subjects,
            "kinds": dict(self.kinds),
            "severities": dict(self.severities),
            "dated": self.dated,
            "undated": self.undated,
            "has_gaps": self.has_gaps,
        }


@dataclass(frozen=True, slots=True)
class RetentionPolicy:
    """Limits that decide when the stream is compacted."""

    keep_last: int = DEFAULT_KEEP_LAST
    max_events: int | None = None
    segment_size: int = DEFAULT_SEGMENT_SIZE
    max_summaries: int | None = None

    def __post_init__(self) -> None:
        if self.keep_last < 0:
            raise ValueError("keep_last must be non-negative")
        if self.segment_size < 1:
            raise ValueError("segment_size must be positive")
        if self.max_events is not None and self.max_events < 1:
            raise ValueError("max_events must be positive when set")
        if self.max_summaries is not None and self.max_summaries < 1:
            raise ValueError("max_summaries must be positive when set")

    def should_apply(self, total: int) -> bool:
        """Return whether the policy triggers for a stream size."""
        if total < 0:
            raise ValueError("Stream size cannot be negative")
        return self.max_events is not None and total > self.max_events

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "keep_last": self.keep_last,
            "max_events": self.max_events,
            "segment_size": self.segment_size,
            "max_summaries": self.max_summaries,
        }
