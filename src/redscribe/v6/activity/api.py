"""Typed request/reply facade over the activity service.

Routes are dotted identifiers and replies are plain mappings, so the same
facade can back a loopback JSON server, an in-process test or a CLI. Every
reply carries a monotonic request id (``req-000001``, ...); successes are
wrapped in an envelope with pagination metadata and a content ETag, failures
in a structured error body with stable codes.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.activity.service import ActivityError, ActivityService, create_service
from redscribe.v6.activity.storage import ActivityStoreError
from redscribe.v6.activity.types import (
    ActivityCursor,
    ActivityFilter,
    GroupField,
    RetentionPolicy,
)
from redscribe.v6.activity.validation import (
    validate_compaction_payload,
    validate_cursor_payload,
    validate_event_mapping_list,
    validate_event_payload,
    validate_filter_payload,
    validate_retention_payload,
)
from redscribe.v6.foundation.types import (
    API_VERSION,
    ApiEnvelope,
    ApiError,
    ApiMeta,
    ValidationIssue,
    canonical_json,
)
from redscribe.v6.foundation.validation import ValidationReport

RouteHandler = Callable[[Mapping[str, Any]], object]

STATUS_OK = 200
STATUS_CREATED = 201
STATUS_BAD_REQUEST = 400
STATUS_FORBIDDEN = 403
STATUS_NOT_FOUND = 404
STATUS_CONFLICT = 409
STATUS_UNPROCESSABLE = 422
STATUS_INTERNAL = 500

ROUTE_HEALTH = "activity.health"
ROUTE_EVENT_APPEND = "activity.event.append"
ROUTE_EVENT_GET = "activity.event.get"
ROUTE_EVENT_PAGE = "activity.event.page"
ROUTE_EVENT_FILTER = "activity.event.filter"
ROUTE_GROUP = "activity.group"
ROUTE_HEATMAP = "activity.heatmap"
ROUTE_DIGEST = "activity.digest"
ROUTE_GAPS = "activity.gaps"
ROUTE_REPLAY = "activity.replay"
ROUTE_MERGE = "activity.merge"
ROUTE_COMPACT = "activity.compact"
ROUTE_RETENTION = "activity.retention"
ROUTE_STATS = "activity.stats"
ROUTE_SUBJECTS = "activity.subjects"
ROUTE_VALIDATE = "activity.validate"
ROUTE_SNAPSHOT = "activity.snapshot"
ROUTE_RESTORE = "activity.restore"

ROUTE_SUMMARIES: dict[str, str] = {
    ROUTE_HEALTH: "Subsystem counts and store integrity",
    ROUTE_EVENT_APPEND: "Append one event to the stream",
    ROUTE_EVENT_GET: "Read one event by sequence",
    ROUTE_EVENT_PAGE: "Read a cursor page of events",
    ROUTE_EVENT_FILTER: "Read every event matching a filter",
    ROUTE_GROUP: "Group events by actor, kind, subject or severity",
    ROUTE_HEATMAP: "Calendar heatmap derived from event dates",
    ROUTE_DIGEST: "Deterministic period digest",
    ROUTE_GAPS: "Detect missing sequence ranges",
    ROUTE_REPLAY: "Replay an incoming stream in order",
    ROUTE_MERGE: "Merge two streams without duplicates",
    ROUTE_COMPACT: "Fold old events into summary records",
    ROUTE_RETENTION: "Read or update the retention policy",
    ROUTE_STATS: "Descriptive stream statistics",
    ROUTE_SUBJECTS: "List subject namespaces",
    ROUTE_VALIDATE: "Validate the activity store",
    ROUTE_SNAPSHOT: "Export a checksummed snapshot",
    ROUTE_RESTORE: "Restore a checksummed snapshot",
}


class RequestError(ValueError):
    """A structured route failure carrying issues and a status hint."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        issues: tuple[ValidationIssue, ...] = (),
        status: int = STATUS_BAD_REQUEST,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.issues = issues
        self.status = status


@dataclass(frozen=True, slots=True)
class PagePayload:
    """Route data that carries pagination hints for the envelope metadata."""

    data: Mapping[str, Any]
    per_page: int
    total: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "data", dict(self.data))


@dataclass(frozen=True, slots=True)
class ActivityReply:
    """A status code paired with a success or error envelope body."""

    status: int
    body: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not 100 <= self.status <= 599:
            raise ValueError(f"Invalid status: {self.status}")
        object.__setattr__(self, "body", dict(self.body))

    @property
    def ok(self) -> bool:
        """Return whether the reply indicates success."""
        return 200 <= self.status < 300

    @property
    def request_id(self) -> str:
        """Return the request id from the envelope metadata."""
        meta = self.body.get("meta")
        return str(meta.get("request_id", "")) if isinstance(meta, Mapping) else ""

    @property
    def etag(self) -> str:
        """Return the entity tag from the envelope metadata."""
        meta = self.body.get("meta")
        return str(meta.get("etag", "")) if isinstance(meta, Mapping) else ""

    def data(self) -> Any:
        """Return the success payload, or ``None`` for an error reply."""
        return self.body.get("data") if self.ok else None

    def error(self) -> dict[str, Any]:
        """Return the error payload, or an empty mapping on success."""
        value = self.body.get("error")
        return dict(value) if isinstance(value, Mapping) else {}

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"status": self.status, "body": dict(self.body)}


def _hash_tag(text: str) -> str:
    """Build a short entity tag from canonical content."""
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]
    return f'W/"{digest}"'


def _request_number(request_id: str) -> int:
    """Return the numeric component of a request id."""
    tail = request_id.rsplit("-", 1)[-1]
    return int(tail) if tail.isdigit() else 0


def _as_mapping(raw: object, label: str) -> Mapping[str, Any]:
    """Require a mapping payload."""
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise RequestError("invalid_request", f"{label} must be a mapping")
    return raw


def _as_bool(raw: object, label: str, default: bool = False) -> bool:
    """Parse an optional boolean."""
    if raw is None:
        return default
    if not isinstance(raw, bool):
        raise RequestError("invalid_request", f"{label} must be a boolean")
    return raw


def _optional_int(raw: object, label: str) -> int | None:
    """Parse an optional integer."""
    if raw is None:
        return None
    if not isinstance(raw, int) or isinstance(raw, bool):
        raise RequestError("invalid_request", f"{label} must be an integer")
    return raw


def _raise_report(report: ValidationReport, label: str) -> None:
    """Raise a structured error for a failed validation report."""
    if report.ok:
        return
    issues = report.issues
    first = issues[0] if issues else None
    raise RequestError(
        first.code if first is not None else "validation_failed",
        f"{label}: {first.message}" if first is not None else label,
        issues=issues,
    )


class ActivityApi:
    """A stateless router that delegates all work to an activity service."""

    def __init__(self, service: ActivityService, *, version: str = API_VERSION) -> None:
        self.service = service
        self.version = version
        self._counter = 0
        self._routes: dict[str, RouteHandler] = {
            ROUTE_HEALTH: self._route_health,
            ROUTE_EVENT_APPEND: self._route_event_append,
            ROUTE_EVENT_GET: self._route_event_get,
            ROUTE_EVENT_PAGE: self._route_event_page,
            ROUTE_EVENT_FILTER: self._route_event_filter,
            ROUTE_GROUP: self._route_group,
            ROUTE_HEATMAP: self._route_heatmap,
            ROUTE_DIGEST: self._route_digest,
            ROUTE_GAPS: self._route_gaps,
            ROUTE_REPLAY: self._route_replay,
            ROUTE_MERGE: self._route_merge,
            ROUTE_COMPACT: self._route_compact,
            ROUTE_RETENTION: self._route_retention,
            ROUTE_STATS: self._route_stats,
            ROUTE_SUBJECTS: self._route_subjects,
            ROUTE_VALIDATE: self._route_validate,
            ROUTE_SNAPSHOT: self._route_snapshot,
            ROUTE_RESTORE: self._route_restore,
        }

    def routes(self) -> tuple[str, ...]:
        """Return every route name in stable order."""
        return tuple(sorted(self._routes))

    def describe(self) -> dict[str, object]:
        """Return a route manifest for clients."""
        return {
            "version": self.version,
            "routes": [
                {"name": name, "summary": ROUTE_SUMMARIES.get(name, "")} for name in self.routes()
            ],
        }

    def next_request_id(self) -> str:
        """Return a monotonic request identifier."""
        self._counter += 1
        return f"req-{self._counter:06d}"

    def handle(
        self,
        route: str,
        payload: object | None = None,
        *,
        request_id: str = "",
    ) -> ActivityReply:
        """Dispatch one route and always return an envelope."""
        identifier = request_id or self.next_request_id()
        if request_id:
            self._counter = max(self._counter, _request_number(request_id))
        handler = self._routes.get(route)
        if handler is None:
            return self.error_reply(
                code="unknown_route",
                message=f"Unknown route: {route}",
                status=STATUS_NOT_FOUND,
                request_id=identifier,
            )
        try:
            values = _as_mapping(payload, "Payload")
            data = handler(values)
        except RequestError as error:
            details: dict[str, Any] = {"issues": [issue.as_dict() for issue in error.issues]}
            return self.error_reply(
                code=error.code,
                message=str(error),
                status=error.status,
                request_id=identifier,
                details=details,
            )
        except KeyError as error:
            name = error.args[0] if error.args else "unknown"
            return self.error_reply(
                code="not_found",
                message=f"Missing resource: {name}",
                status=STATUS_NOT_FOUND,
                request_id=identifier,
            )
        except ActivityStoreError as error:
            return self.error_reply(
                code="integrity_error",
                message=str(error),
                status=STATUS_CONFLICT,
                request_id=identifier,
            )
        except ActivityError as error:
            return self.error_reply(
                code="invalid_request",
                message=str(error),
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        except (ValueError, TypeError) as error:
            return self.error_reply(
                code="invalid_request",
                message=str(error),
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        status = STATUS_CREATED if route == ROUTE_EVENT_APPEND else STATUS_OK
        if isinstance(data, PagePayload):
            return self.success(
                data.data,
                request_id=identifier,
                status=status,
                per_page=data.per_page,
                total=data.total,
            )
        return self.success(data, request_id=identifier, status=status)

    def success(
        self,
        data: object,
        *,
        request_id: str = "",
        status: int = STATUS_OK,
        page: int = 1,
        per_page: int = 50,
        total: int = 0,
    ) -> ActivityReply:
        """Build a success reply with an ETag."""
        identifier = request_id or self.next_request_id()
        rendered = canonical_json(data)
        etag = _hash_tag(rendered)
        meta = ApiMeta.for_page(identifier, page, per_page, total).with_etag(etag)
        envelope_body: dict[str, object] = ApiEnvelope(data=data, meta=meta).as_dict()
        meta_payload: dict[str, object] = meta.as_dict()
        meta_payload["version"] = self.version
        envelope_body["meta"] = meta_payload
        return ActivityReply(status=status, body=envelope_body)

    def error_reply(
        self,
        *,
        code: str,
        message: str,
        status: int,
        request_id: str = "",
        details: Mapping[str, Any] | None = None,
    ) -> ActivityReply:
        """Build an error envelope."""
        identifier = request_id or self.next_request_id()
        error = ApiError(
            code=code,
            message=message,
            details={} if details is None else dict(details),
        )
        meta = ApiMeta(request_id=identifier, version=self.version)
        return ActivityReply(
            status=status,
            body={"error": error.as_dict(), "meta": meta.as_dict()},
        )

    def health(self) -> ActivityReply:
        """Return the health report."""
        return self.handle(ROUTE_HEALTH)

    def append(
        self,
        kind: str,
        actor: str,
        subject: str,
        payload: Mapping[str, Any] | None = None,
        *,
        severity: str = "info",
        date: str = "",
    ) -> ActivityReply:
        """Append one event."""
        return self.handle(
            ROUTE_EVENT_APPEND,
            {
                "kind": kind,
                "actor": actor,
                "subject": subject,
                "payload": {} if payload is None else dict(payload),
                "severity": severity,
                "date": date,
            },
        )

    def get(self, sequence: int) -> ActivityReply:
        """Read one event."""
        return self.handle(ROUTE_EVENT_GET, {"sequence": sequence})

    def page(
        self,
        *,
        after: int = 0,
        before: int | None = None,
        limit: int = 50,
        criteria: Mapping[str, Any] | None = None,
    ) -> ActivityReply:
        """Read a cursor page."""
        return self.handle(
            ROUTE_EVENT_PAGE,
            {
                "after": after,
                "before": before,
                "limit": limit,
                "filter": criteria or {},
            },
        )

    def filter_events(self, criteria: Mapping[str, Any] | None = None) -> ActivityReply:
        """Read every event matching a filter."""
        return self.handle(ROUTE_EVENT_FILTER, {"filter": criteria or {}})

    def group(
        self,
        field: str = "actor",
        criteria: Mapping[str, Any] | None = None,
    ) -> ActivityReply:
        """Group events by a dimension."""
        return self.handle(ROUTE_GROUP, {"field": field, "filter": criteria or {}})

    def heatmap(self, criteria: Mapping[str, Any] | None = None) -> ActivityReply:
        """Build the calendar heatmap."""
        return self.handle(ROUTE_HEATMAP, {"filter": criteria or {}})

    def digest(
        self,
        *,
        period: str = "all",
        since: str = "",
        until: str = "",
        top: int = 5,
    ) -> ActivityReply:
        """Build a period digest."""
        return self.handle(
            ROUTE_DIGEST,
            {"period": period, "since": since, "until": until, "top": top},
        )

    def gaps(self, *, start: int | None = None, end: int | None = None) -> ActivityReply:
        """Detect missing sequences."""
        return self.handle(ROUTE_GAPS, {"start": start, "end": end})

    def replay(
        self,
        events: list[Mapping[str, Any]],
        *,
        start: int | None = None,
        apply: bool = False,
    ) -> ActivityReply:
        """Replay an incoming stream."""
        return self.handle(
            ROUTE_REPLAY,
            {"events": events, "start": start, "apply": apply},
        )

    def merge(
        self,
        events: list[Mapping[str, Any]],
        *,
        apply: bool = False,
    ) -> ActivityReply:
        """Merge an event stream."""
        return self.handle(ROUTE_MERGE, {"events": events, "apply": apply})

    def compact(
        self,
        *,
        keep_last: int | None = None,
        segment_size: int | None = None,
        max_summaries: int | None = None,
    ) -> ActivityReply:
        """Compact old events."""
        return self.handle(
            ROUTE_COMPACT,
            {
                "keep_last": keep_last,
                "segment_size": segment_size,
                "max_summaries": max_summaries,
            },
        )

    def retention(self, policy: Mapping[str, Any] | None = None) -> ActivityReply:
        """Read or update the retention policy."""
        return self.handle(ROUTE_RETENTION, {"policy": policy or {}})

    def stats(self) -> ActivityReply:
        """Return stream statistics."""
        return self.handle(ROUTE_STATS)

    def subjects(self) -> ActivityReply:
        """List subject namespaces."""
        return self.handle(ROUTE_SUBJECTS)

    def validate(self) -> ActivityReply:
        """Validate the store."""
        return self.handle(ROUTE_VALIDATE)

    def snapshot(self) -> ActivityReply:
        """Export a snapshot."""
        return self.handle(ROUTE_SNAPSHOT)

    def restore(self, snapshot: Mapping[str, Any]) -> ActivityReply:
        """Restore a snapshot."""
        return self.handle(ROUTE_RESTORE, {"snapshot": snapshot})

    def _cursor(self, values: Mapping[str, Any]) -> ActivityCursor:
        """Validate and build a cursor from route values."""
        raw = {
            "after": values.get("after", 0),
            "before": values.get("before"),
            "limit": values.get("limit", 50),
        }
        _raise_report(validate_cursor_payload(raw), "Invalid cursor")
        return ActivityCursor(
            after=int(0 if raw["after"] is None else raw["after"]),
            before=None if raw["before"] is None else int(raw["before"]),
            limit=int(50 if raw["limit"] is None else raw["limit"]),
        )

    def _filter(self, values: Mapping[str, Any]) -> ActivityFilter:
        """Validate and build a filter from route values."""
        raw = _as_mapping(values.get("filter"), "Filter")
        _raise_report(validate_filter_payload(raw), "Invalid filter")
        return ActivityFilter.from_mapping(raw)

    def _route_health(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Health route implementation."""
        return self.service.health().as_dict()

    def _route_event_append(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Append route implementation."""
        raw = {
            "kind": values.get("kind", ""),
            "actor": values.get("actor", ""),
            "subject": values.get("subject", ""),
            "payload": dict(_as_mapping(values.get("payload"), "Payload")),
            "severity": values.get("severity", "info"),
            "date": values.get("date", ""),
        }
        _raise_report(validate_event_payload(raw), "Invalid activity event")
        event = self.service.record(
            kind=str(raw["kind"]),
            actor=str(raw["actor"]),
            subject=str(raw["subject"]),
            payload=raw["payload"],
            severity=str(raw["severity"]),
            date=str(raw["date"]),
        )
        return event.as_dict()

    def _route_event_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Get route implementation."""
        sequence = _optional_int(values.get("sequence"), "sequence")
        if sequence is None:
            raise RequestError("missing_field", "Missing field: sequence")
        return self.service.get(sequence).as_dict()

    def _route_event_page(self, values: Mapping[str, Any]) -> PagePayload:
        """Page route implementation."""
        cursor = self._cursor(values)
        criteria = self._filter(values)
        page = self.service.page(cursor, None if criteria.is_empty else criteria)
        return PagePayload(
            data=page.as_dict(),
            per_page=cursor.limit,
            total=page.total,
        )

    def _route_event_filter(self, values: Mapping[str, Any]) -> PagePayload:
        """Filter route implementation."""
        criteria = self._filter(values)
        events = self.service.filter_events(criteria)
        return PagePayload(
            data={
                "filter": criteria.as_dict(),
                "items": [event.as_dict() for event in events],
                "total": len(events),
            },
            per_page=max(1, len(events)),
            total=len(events),
        )

    def _route_group(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Group route implementation."""
        field = GroupField.parse(str(values.get("field", "actor")))
        criteria = self._filter(values)
        grouping = self.service.group(field, None if criteria.is_empty else criteria)
        return grouping.as_dict()

    def _route_heatmap(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Heatmap route implementation."""
        criteria = self._filter(values)
        heatmap = self.service.heatmap(None if criteria.is_empty else criteria)
        return heatmap.as_dict()

    def _route_digest(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Digest route implementation."""
        digest = self.service.digest(
            period=str(values.get("period", "all")),
            since=str(values.get("since", "")),
            until=str(values.get("until", "")),
            top=int(values.get("top", 5)),
        )
        data = digest.as_dict()
        data["text"] = digest.render_text()
        return data

    def _route_gaps(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Gaps route implementation."""
        gaps = self.service.gaps(
            start=_optional_int(values.get("start"), "start"),
            end=_optional_int(values.get("end"), "end"),
        )
        return {"gaps": [gap.as_dict() for gap in gaps], "count": len(gaps)}

    def _route_replay(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Replay route implementation."""
        report, events = validate_event_mapping_list(values.get("events", ()), "events")
        _raise_report(report, "Invalid replay stream")
        result = self.service.replay(
            events,
            start=_optional_int(values.get("start"), "start"),
            apply=_as_bool(values.get("apply"), "apply"),
        )
        return result.as_dict()

    def _route_merge(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Merge route implementation."""
        report, events = validate_event_mapping_list(values.get("events", ()), "events")
        _raise_report(report, "Invalid merge stream")
        result = self.service.merge(events, apply=_as_bool(values.get("apply"), "apply"))
        return result.as_dict()

    def _route_compact(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Compact route implementation."""
        raw = {
            key: values[key]
            for key in ("keep_last", "segment_size", "max_summaries")
            if values.get(key) is not None
        }
        _raise_report(validate_compaction_payload(raw), "Invalid compaction options")
        result = self.service.compact(
            keep_last=_optional_int(raw.get("keep_last"), "keep_last"),
            segment_size=_optional_int(raw.get("segment_size"), "segment_size"),
            max_summaries=_optional_int(raw.get("max_summaries"), "max_summaries"),
        )
        return result.as_dict()

    def _route_retention(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Retention route implementation: read when empty, update otherwise."""
        raw = _as_mapping(values.get("policy"), "Policy")
        if not raw:
            return self.service.retention.as_dict()
        _raise_report(validate_retention_payload(raw), "Invalid retention policy")
        policy = RetentionPolicy(
            keep_last=int(raw.get("keep_last", RetentionPolicy().keep_last)),
            max_events=(None if raw.get("max_events") is None else int(raw["max_events"])),
            segment_size=int(raw.get("segment_size", RetentionPolicy().segment_size)),
            max_summaries=(None if raw.get("max_summaries") is None else int(raw["max_summaries"])),
        )
        return self.service.set_retention(policy).as_dict()

    def _route_stats(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Stats route implementation."""
        return self.service.stats().as_dict()

    def _route_subjects(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Subjects route implementation."""
        subjects = self.service.subjects()
        return {"subjects": list(subjects), "count": len(subjects)}

    def _route_validate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Validate route implementation."""
        return self.service.validate().as_dict()

    def _route_snapshot(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Snapshot route implementation."""
        return self.service.snapshot()

    def _route_restore(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Restore route implementation."""
        snapshot = _as_mapping(values.get("snapshot"), "Snapshot")
        self.service.restore(snapshot)
        return {"restored": True, "sequence": self.service.store.last_sequence}


def create_api(seed: bool = False) -> ActivityApi:
    """Build an API facade over a fresh service."""
    return ActivityApi(create_service(seed=seed))


def reply_issues(reply: ActivityReply) -> tuple[Mapping[str, Any], ...]:
    """Return the structured issues carried by an error reply."""
    details = reply.error().get("details")
    if not isinstance(details, Mapping):
        return ()
    issues = details.get("issues")
    if not isinstance(issues, list):
        return ()
    return tuple(entry for entry in issues if isinstance(entry, Mapping))
