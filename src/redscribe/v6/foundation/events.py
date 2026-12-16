"""Sequenced, immutable event storage for the v6 foundation.

The bus is deterministic: it never reads a clock and every read returns an
immutable tuple. Subscriber failures are captured so an observer cannot break a
mutation, and redaction is implemented as a pure transformation of records.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.foundation.types import (
    EventCursor,
    EventDigest,
    EventKind,
    EventRecord,
    Severity,
    canonical_topic,
    validate_entity_id,
)
from redscribe.v6.foundation.validation import (
    DEFAULT_REDACTIONS,
    RedactionRule,
    compute_checksum,
    redact_fields,
    validate_event_payload,
)

EventHandlerCallback = Callable[[EventRecord], None]


def topic_matches(pattern: str, topic: str) -> bool:
    """Match an exact topic or a trailing wildcard pattern."""
    normalized = canonical_topic(pattern)
    if normalized == "*":
        return True
    if normalized == topic:
        return True
    if normalized.endswith(".*"):
        prefix = normalized[:-2]
        return topic == prefix or topic.startswith(f"{prefix}.")
    return False


class EventBusError(RuntimeError):
    """Raised when an event bus invariant is violated."""


@dataclass(frozen=True, slots=True)
class EventHandler:
    """A registered observer with topic, kind and severity filters."""

    name: str
    topic_pattern: str = "*"
    kinds: tuple[EventKind, ...] = ()
    minimum_severity: Severity = Severity.INFO
    callback: EventHandlerCallback | None = None

    def __post_init__(self) -> None:
        if not self.name or not self.name.strip():
            raise ValueError("Handler name cannot be blank")
        if len(self.name) > 128:
            raise ValueError("Handler name cannot exceed 128 characters")
        pattern = self.topic_pattern.strip()
        if pattern != "*":
            normalized = canonical_topic(pattern)
            if normalized.endswith(".*"):
                normalized = f"{normalized[:-2]}.*"
            object.__setattr__(self, "topic_pattern", normalized)
        else:
            object.__setattr__(self, "topic_pattern", pattern)
        resolved = tuple(EventKind.parse(kind) for kind in self.kinds)
        if len(set(resolved)) != len(resolved):
            raise ValueError("Handler kinds must be unique")
        object.__setattr__(self, "kinds", resolved)
        object.__setattr__(self, "minimum_severity", Severity.parse(self.minimum_severity))

    @classmethod
    def for_kind(
        cls,
        name: str,
        kind: EventKind | str,
        callback: EventHandlerCallback,
    ) -> EventHandler:
        """Build a handler scoped to one event kind."""
        return cls(name=name, kinds=(EventKind.parse(kind),), callback=callback)

    def matches_topic(self, topic: str) -> bool:
        """Return whether the handler pattern covers a topic."""
        return topic_matches(self.topic_pattern, topic)

    def matches(self, record: EventRecord) -> bool:
        """Return whether a record passes all filters."""
        if not self.matches_topic(record.topic):
            return False
        if self.kinds and record.kind not in self.kinds:
            return False
        return record.severity.dominates(self.minimum_severity)

    def receive(self, record: EventRecord) -> None:
        """Invoke the callback for a matching record."""
        if self.callback is not None:
            self.callback(record)

    def as_dict(self) -> dict[str, object]:
        """Return a serializable handler description."""
        return {
            "name": self.name,
            "topic_pattern": self.topic_pattern,
            "kinds": [kind.value for kind in self.kinds],
            "minimum_severity": self.minimum_severity.value,
            "has_callback": self.callback is not None,
        }


@dataclass(frozen=True, slots=True)
class HandlerFailure:
    """A captured subscriber exception, kept for diagnostics."""

    handler: str
    sequence: int
    error_type: str
    message: str

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "handler": self.handler,
            "sequence": self.sequence,
            "error_type": self.error_type,
            "message": self.message,
        }


@dataclass(frozen=True, slots=True)
class AppendRequest:
    """A validated request to append one event."""

    kind: EventKind
    topic: str
    severity: Severity
    entity: Any = None
    fields: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> AppendRequest:
        """Build a request from an API payload."""
        report = validate_event_payload(raw)
        if report.errors:
            raise EventBusError(report.as_error("invalid_event").message)
        return cls(
            kind=EventKind.parse(raw["kind"]),
            topic=canonical_topic(raw["topic"]),
            severity=Severity.parse(raw["severity"]),
            entity=raw.get("entity"),
            fields=dict(raw.get("fields", {})),
        )


class EventBus:
    """An append-only, queryable event log with deterministic ordering."""

    def __init__(self) -> None:
        self._records: list[EventRecord] = []
        self._sequence = 0
        self._handlers: dict[str, EventHandler] = {}
        self._failures: list[HandlerFailure] = []

    def __len__(self) -> int:
        """Return the number of retained records."""
        return len(self._records)

    @property
    def sequence(self) -> int:
        """Return the last assigned sequence number."""
        return self._sequence

    def append(
        self,
        kind: EventKind | str,
        topic: str,
        *,
        severity: Severity | str = Severity.INFO,
        entity: Any = None,
        fields: Mapping[str, Any] | None = None,
    ) -> EventRecord:
        """Append one event and dispatch it to matching handlers."""
        payload: dict[str, Any] = {"kind": kind, "topic": topic, "severity": severity}
        if entity is not None:
            payload["entity"] = entity
        if fields is not None:
            payload["fields"] = fields
        report = validate_event_payload(payload)
        if report.errors:
            first = report.first()
            raise EventBusError(first.message if first is not None else "Invalid event")
        self._sequence += 1
        record = EventRecord(
            sequence=self._sequence,
            kind=EventKind.parse(kind),
            topic=canonical_topic(topic),
            severity=Severity.parse(severity),
            entity=entity,
            fields={} if fields is None else dict(fields),
        )
        self._records.append(record)
        for handler in tuple(self._handlers.values()):
            if handler.matches(record):
                self._dispatch(handler, record)
        return record

    def append_request(self, request: AppendRequest) -> EventRecord:
        """Append a pre-validated request."""
        return self.append(
            request.kind,
            request.topic,
            severity=request.severity,
            entity=request.entity,
            fields=request.fields,
        )

    def _dispatch(self, handler: EventHandler, record: EventRecord) -> None:
        """Call a handler and record failures without propagating."""
        try:
            handler.receive(record)
        except Exception as error:
            self._failures.append(
                HandlerFailure(
                    handler=handler.name,
                    sequence=record.sequence,
                    error_type=type(error).__name__,
                    message=str(error),
                )
            )

    def records(self) -> tuple[EventRecord, ...]:
        """Return every retained record in sequence order."""
        return tuple(self._records)

    def query(self, cursor: EventCursor | None = None) -> tuple[EventRecord, ...]:
        """Return a bounded page of records visible from a cursor."""
        active = EventCursor() if cursor is None else cursor
        matched = [record for record in self._records if active.matches(record)]
        return tuple(matched[: active.limit])

    def since(self, sequence: int, limit: int = 50) -> tuple[EventRecord, ...]:
        """Return records appended after a sequence number."""
        cursor = EventCursor(sequence=sequence, limit=limit)
        return self.query(cursor)

    def by_kind(
        self,
        kind: EventKind | str,
        cursor: EventCursor | None = None,
    ) -> tuple[EventRecord, ...]:
        """Return records of one kind."""
        resolved = EventKind.parse(kind)
        active = EventCursor() if cursor is None else cursor
        matched = [
            record for record in self._records if record.kind is resolved and active.matches(record)
        ]
        return tuple(matched[: active.limit])

    def by_severity(
        self,
        severity: Severity | str,
        cursor: EventCursor | None = None,
    ) -> tuple[EventRecord, ...]:
        """Return records at or above a severity floor."""
        active = EventCursor(severity=Severity.parse(severity)) if cursor is None else cursor
        return self.query(active)

    def by_topic(self, pattern: str, cursor: EventCursor | None = None) -> tuple[EventRecord, ...]:
        """Return records matching an exact topic or trailing wildcard."""
        active = EventCursor() if cursor is None else cursor
        matched = [
            record
            for record in self._records
            if record.matches_topic(pattern) and active.matches(record)
        ]
        return tuple(matched[: active.limit])

    def by_entity(self, entity: Any, cursor: EventCursor | None = None) -> tuple[EventRecord, ...]:
        """Return records attached to a specific entity."""
        active = EventCursor() if cursor is None else cursor
        wanted = validate_entity_id(entity) if isinstance(entity, str) else entity
        matched = [
            record for record in self._records if record.entity == wanted and active.matches(record)
        ]
        return tuple(matched[: active.limit])

    def last(self) -> EventRecord | None:
        """Return the most recently appended record."""
        return self._records[-1] if self._records else None

    def get(self, sequence: int) -> EventRecord | None:
        """Return a record by sequence using binary search."""
        low = 0
        high = len(self._records) - 1
        while low <= high:
            middle = (low + high) // 2
            value = self._records[middle].sequence
            if value == sequence:
                return self._records[middle]
            if value < sequence:
                low = middle + 1
            else:
                high = middle - 1
        return None

    def redact(
        self,
        record: EventRecord,
        rules: Iterable[RedactionRule] = DEFAULT_REDACTIONS,
    ) -> EventRecord:
        """Return a copy of a record with sensitive fields masked."""
        return EventRecord(
            sequence=record.sequence,
            kind=record.kind,
            topic=record.topic,
            severity=record.severity,
            entity=record.entity,
            fields=redact_fields(record.fields, rules),
            revision=record.revision,
        )

    def redacted_records(
        self,
        cursor: EventCursor | None = None,
        rules: Iterable[RedactionRule] = DEFAULT_REDACTIONS,
    ) -> tuple[EventRecord, ...]:
        """Return a redacted view of a page without mutating the bus."""
        return tuple(self.redact(record, rules) for record in self.query(cursor))

    def replay(self, records: Iterable[EventRecord]) -> int:
        """Rebuild retained records from an immutable snapshot."""
        incoming = tuple(records)
        previous = -1
        for record in incoming:
            if record.sequence <= previous:
                raise EventBusError("Replay requires strictly increasing sequences")
            previous = record.sequence
        self._records = [record.at(record.sequence) for record in incoming]
        self._sequence = incoming[-1].sequence if incoming else 0
        return len(incoming)

    def digest(self, records: Iterable[EventRecord] | None = None) -> EventDigest:
        """Return a deterministic digest over all or selected records."""
        selected = self._records if records is None else tuple(records)
        by_kind: dict[str, int] = defaultdict(int)
        by_severity: dict[str, int] = defaultdict(int)
        for record in selected:
            by_kind[record.kind.value] += 1
            by_severity[record.severity.value] += 1
        ordered_kind = {key: by_kind[key] for key in sorted(by_kind)}
        ordered_severity = {key: by_severity[key] for key in sorted(by_severity)}
        return EventDigest(
            count=len(selected),
            by_kind=ordered_kind,
            by_severity=ordered_severity,
            first_sequence=selected[0].sequence if selected else 0,
            last_sequence=selected[-1].sequence if selected else 0,
            checksum=compute_checksum([record.as_dict() for record in selected]),
        )

    def compact(self, per_topic: int = 20) -> int:
        """Retain only the newest records per topic and return removals."""
        if per_topic < 1:
            raise EventBusError("per_topic must be positive")
        grouped: dict[str, list[EventRecord]] = defaultdict(list)
        for record in self._records:
            grouped[record.topic].append(record)
        kept: list[EventRecord] = []
        for topic in sorted(grouped):
            kept.extend(grouped[topic][-per_topic:])
        kept.sort(key=lambda record: record.sequence)
        removed = len(self._records) - len(kept)
        self._records = kept
        return removed

    def subscribe(self, handler: EventHandler) -> None:
        """Register a handler by name, replacing a previous registration."""
        if not isinstance(handler, EventHandler):
            raise EventBusError("subscribe expects an EventHandler")
        self._handlers[handler.name] = handler

    def unsubscribe(self, name: str) -> bool:
        """Remove a handler by name."""
        if name not in self._handlers:
            return False
        del self._handlers[name]
        return True

    def handlers(self, topic: str | None = None) -> tuple[EventHandler, ...]:
        """Return registered handlers in name order, optionally filtered."""
        selected = [
            handler
            for handler in self._handlers.values()
            if topic is None or handler.matches_topic(topic)
        ]
        return tuple(sorted(selected, key=lambda handler: handler.name))

    def failures(self) -> tuple[HandlerFailure, ...]:
        """Return captured handler failures."""
        return tuple(self._failures)

    def clear_failures(self) -> None:
        """Drop captured handler failures."""
        self._failures.clear()

    def clear(self) -> None:
        """Drop records and failures while preserving the sequence counter."""
        self._records.clear()
        self._failures.clear()

    def snapshot(self) -> dict[str, object]:
        """Return a serializable bus snapshot."""
        return {
            "sequence": self._sequence,
            "records": [record.as_dict() for record in self._records],
            "handlers": [handler.as_dict() for handler in self.handlers()],
            "failures": [failure.as_dict() for failure in self._failures],
        }

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Restore records from a snapshot mapping."""
        raw_records = payload.get("records", [])
        if not isinstance(raw_records, (list, tuple)):
            raise EventBusError("Snapshot records must be a sequence")
        restored: list[EventRecord] = []
        for entry in raw_records:
            if not isinstance(entry, Mapping):
                raise EventBusError("Snapshot records must be mappings")
            report = validate_event_payload(entry)
            if report.errors:
                raise EventBusError("Snapshot contains an invalid event")
            sequence = entry.get("sequence")
            if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 1:
                raise EventBusError("Snapshot event sequence must be positive")
            restored.append(
                EventRecord(
                    sequence=sequence,
                    kind=EventKind.parse(entry["kind"]),
                    topic=canonical_topic(entry["topic"]),
                    severity=Severity.parse(entry["severity"]),
                    entity=(
                        None if entry.get("entity") is None else validate_entity_id(entry["entity"])
                    ),
                    fields=dict(entry.get("fields", {})),
                    revision=int(entry.get("revision", 1)),
                )
            )
        self.replay(restored)
        declared = payload.get("sequence", self._sequence)
        if isinstance(declared, int) and declared >= self._sequence:
            self._sequence = declared
        self._failures.clear()


def digest_records(records: Iterable[EventRecord]) -> EventDigest:
    """Build a digest for a standalone collection of records."""
    bus = EventBus()
    return bus.digest(records)


def merge_records(*groups: Iterable[EventRecord]) -> tuple[EventRecord, ...]:
    """Merge event groups into one sequence-ordered tuple."""
    merged = [record for group in groups for record in group]
    return tuple(sorted(merged, key=lambda record: record.sequence))


def checksum_records(records: Iterable[EventRecord]) -> str:
    """Return the checksum used by event digests."""
    return compute_checksum([record.as_dict() for record in records])
