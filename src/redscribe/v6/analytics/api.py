"""Typed request/reply facade over the analytics service.

Routes are dotted identifiers and replies are plain mappings, so the same
facade can back a loopback JSON server, an in-process test or a CLI. Every reply
carries a monotonic request id; successful payloads are wrapped in an envelope
with pagination metadata and a content ETag, failures in a structured error
body.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, TypeGuard

from redscribe.v6.analytics.service import AnalyticsError, AnalyticsService, create_service
from redscribe.v6.analytics.storage import StoreIntegrityError
from redscribe.v6.analytics.types import (
    AggregationKind,
    BucketGranularity,
    ExportFormat,
    MetricUnit,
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

ROUTE_HEALTH = "analytics.health"
ROUTE_SERIES_LIST = "analytics.series.list"
ROUTE_SERIES_GET = "analytics.series.get"
ROUTE_SERIES_PUT = "analytics.series.put"
ROUTE_SERIES_DELETE = "analytics.series.delete"
ROUTE_SERIES_RECORD = "analytics.series.record"
ROUTE_SERIES_STATS = "analytics.series.stats"
ROUTE_SERIES_AGGREGATE = "analytics.series.aggregate"
ROUTE_SERIES_GROUP = "analytics.series.group"
ROUTE_SERIES_BUCKET = "analytics.series.bucket"
ROUTE_SERIES_EXPORT = "analytics.series.export"
ROUTE_GOAL_LIST = "analytics.goal.list"
ROUTE_GOAL_SET = "analytics.goal.set"
ROUTE_GOAL_DELETE = "analytics.goal.delete"
ROUTE_GOAL_EVALUATE = "analytics.goal.evaluate"
ROUTE_DASHBOARD_LIST = "analytics.dashboard.list"
ROUTE_DASHBOARD_CREATE = "analytics.dashboard.create"
ROUTE_DASHBOARD_GET = "analytics.dashboard.get"
ROUTE_DASHBOARD_DELETE = "analytics.dashboard.delete"
ROUTE_DASHBOARD_WIDGET_ADD = "analytics.dashboard.widget.add"
ROUTE_DASHBOARD_WIDGET_MOVE = "analytics.dashboard.widget.move"
ROUTE_DASHBOARD_WIDGET_REMOVE = "analytics.dashboard.widget.remove"
ROUTE_DASHBOARD_VIEW = "analytics.dashboard.view"
ROUTE_VALIDATE = "analytics.validate"
ROUTE_SNAPSHOT = "analytics.snapshot"
ROUTE_RESTORE = "analytics.restore"

ROUTE_SUMMARIES: dict[str, str] = {
    ROUTE_HEALTH: "Subsystem counts and store integrity",
    ROUTE_SERIES_LIST: "List metric series with pagination",
    ROUTE_SERIES_GET: "Read one metric series",
    ROUTE_SERIES_PUT: "Create or replace a metric series",
    ROUTE_SERIES_DELETE: "Delete a metric series",
    ROUTE_SERIES_RECORD: "Append one sample to a series",
    ROUTE_SERIES_STATS: "Describe a series",
    ROUTE_SERIES_AGGREGATE: "Reduce a series with one aggregation",
    ROUTE_SERIES_GROUP: "Group a series by a dimension",
    ROUTE_SERIES_BUCKET: "Bucket a series by day, week or month",
    ROUTE_SERIES_EXPORT: "Export a series as CSV or JSON",
    ROUTE_GOAL_LIST: "List tracked goals",
    ROUTE_GOAL_SET: "Create or replace a goal",
    ROUTE_GOAL_DELETE: "Delete a goal",
    ROUTE_GOAL_EVALUATE: "Evaluate a goal against its metric",
    ROUTE_DASHBOARD_LIST: "List dashboards",
    ROUTE_DASHBOARD_CREATE: "Create a dashboard",
    ROUTE_DASHBOARD_GET: "Read one dashboard",
    ROUTE_DASHBOARD_DELETE: "Delete a dashboard",
    ROUTE_DASHBOARD_WIDGET_ADD: "Add or replace a widget",
    ROUTE_DASHBOARD_WIDGET_MOVE: "Move a widget in the grid",
    ROUTE_DASHBOARD_WIDGET_REMOVE: "Remove a widget",
    ROUTE_DASHBOARD_VIEW: "Resolve a dashboard with geometry",
    ROUTE_VALIDATE: "Validate every subsystem",
    ROUTE_SNAPSHOT: "Export a full snapshot",
    ROUTE_RESTORE: "Restore a snapshot",
}


@dataclass(frozen=True, slots=True)
class ApiReply:
    """A status code paired with an error or success envelope body."""

    status: int
    body: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not 100 <= self.status <= 599:
            raise ValueError(f"Invalid HTTP status: {self.status}")
        if not isinstance(self.body, Mapping):
            raise ValueError("Reply body must be a mapping")
        object.__setattr__(self, "body", dict(self.body))

    @property
    def ok(self) -> bool:
        """Return whether the reply indicates success."""
        return 200 <= self.status < 300

    @property
    def request_id(self) -> str:
        """Return the request id from the envelope metadata."""
        meta = self.body.get("meta")
        if isinstance(meta, Mapping):
            return str(meta.get("request_id", ""))
        return ""

    @property
    def etag(self) -> str:
        """Return the entity tag from the envelope metadata."""
        meta = self.body.get("meta")
        if isinstance(meta, Mapping):
            return str(meta.get("etag", ""))
        return ""

    def data(self) -> Any:
        """Return the success payload, or ``None`` for an error reply."""
        return self.body.get("data") if self.ok else None

    def error(self) -> dict[str, Any]:
        """Return the error payload, or an empty mapping for a success reply."""
        value = self.body.get("error")
        return dict(value) if isinstance(value, Mapping) else {}

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"status": self.status, "body": dict(self.body)}


def etag_for(value: object) -> str:
    """Build a weak entity tag from a canonical payload."""
    digest = hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()[:24]
    return f'W/"{digest}"'


class AnalyticsApi:
    """A stateless router delegating every operation to a service."""

    def __init__(self, service: AnalyticsService, *, version: str = API_VERSION) -> None:
        self.service = service
        self.version = version
        self._counter = 0
        self._routes: dict[str, RouteHandler] = {
            ROUTE_HEALTH: self._route_health,
            ROUTE_SERIES_LIST: self._route_series_list,
            ROUTE_SERIES_GET: self._route_series_get,
            ROUTE_SERIES_PUT: self._route_series_put,
            ROUTE_SERIES_DELETE: self._route_series_delete,
            ROUTE_SERIES_RECORD: self._route_series_record,
            ROUTE_SERIES_STATS: self._route_series_stats,
            ROUTE_SERIES_AGGREGATE: self._route_series_aggregate,
            ROUTE_SERIES_GROUP: self._route_series_group,
            ROUTE_SERIES_BUCKET: self._route_series_bucket,
            ROUTE_SERIES_EXPORT: self._route_series_export,
            ROUTE_GOAL_LIST: self._route_goal_list,
            ROUTE_GOAL_SET: self._route_goal_set,
            ROUTE_GOAL_DELETE: self._route_goal_delete,
            ROUTE_GOAL_EVALUATE: self._route_goal_evaluate,
            ROUTE_DASHBOARD_LIST: self._route_dashboard_list,
            ROUTE_DASHBOARD_CREATE: self._route_dashboard_create,
            ROUTE_DASHBOARD_GET: self._route_dashboard_get,
            ROUTE_DASHBOARD_DELETE: self._route_dashboard_delete,
            ROUTE_DASHBOARD_WIDGET_ADD: self._route_dashboard_widget_add,
            ROUTE_DASHBOARD_WIDGET_MOVE: self._route_dashboard_widget_move,
            ROUTE_DASHBOARD_WIDGET_REMOVE: self._route_dashboard_widget_remove,
            ROUTE_DASHBOARD_VIEW: self._route_dashboard_view,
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
    ) -> ApiReply:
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
        values: object = {} if payload is None else payload
        if not isinstance(values, Mapping):
            return self.error_reply(
                code="invalid_request",
                message="Payload must be a mapping",
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        try:
            data = handler(values)
        except KeyError as error:
            return self.error_reply(
                code="not_found",
                message=f"Missing resource: {error.args[0] if error.args else 'unknown'}",
                status=STATUS_NOT_FOUND,
                request_id=identifier,
            )
        except (ValueError, TypeError) as error:
            return self.error_reply(
                code="invalid_request",
                message=str(error),
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        except AnalyticsError as error:
            return self.error_reply(
                code="analytics_error",
                message=str(error),
                status=STATUS_UNPROCESSABLE,
                request_id=identifier,
            )
        except StoreIntegrityError as error:
            return self.error_reply(
                code="integrity_error",
                message=str(error),
                status=STATUS_CONFLICT,
                request_id=identifier,
            )
        created = route in {ROUTE_SERIES_PUT, ROUTE_DASHBOARD_CREATE}
        status = STATUS_CREATED if created else STATUS_OK
        page, per_page, total = 1, 50, 0
        if _is_page_data(data):
            page = int(data["page"])
            per_page = int(data["per_page"])
            total = int(data["total"])
            data = data["items"]
        return self.success(
            data,
            request_id=identifier,
            status=status,
            page=page,
            per_page=per_page,
            total=total,
        )

    def success(
        self,
        data: object,
        *,
        request_id: str = "",
        status: int = STATUS_OK,
        page: int = 1,
        per_page: int = 50,
        total: int = 0,
    ) -> ApiReply:
        """Build a success reply with an ETag."""
        identifier = request_id or self.next_request_id()
        etag = etag_for(data)
        meta = ApiMeta.for_page(identifier, page, per_page, total).with_etag(etag)
        envelope = ApiEnvelope(data=data, meta=meta)
        body = envelope.as_dict()
        meta_payload = meta.as_dict()
        meta_payload["version"] = self.version
        body["meta"] = meta_payload
        return ApiReply(status=status, body=body)

    def error_reply(
        self,
        *,
        code: str,
        message: str,
        status: int,
        request_id: str = "",
        details: Mapping[str, Any] | None = None,
        path: str = "",
    ) -> ApiReply:
        """Build an error envelope."""
        identifier = request_id or self.next_request_id()
        error = ApiError(
            code=code,
            message=message,
            details={} if details is None else dict(details),
        )
        if path:
            error = error.with_detail("path", path)
        meta = ApiMeta(request_id=identifier, version=self.version)
        return ApiReply(
            status=status,
            body={"error": error.as_dict(), "meta": meta.as_dict()},
        )

    def health(self) -> ApiReply:
        """Return the health report."""
        return self.handle(ROUTE_HEALTH)

    def series_list(self, *, page: int = 1, per_page: int = 50) -> ApiReply:
        """List metric series."""
        return self.handle(ROUTE_SERIES_LIST, {"page": page, "per_page": per_page})

    def series_get(self, name: str) -> ApiReply:
        """Read one metric series."""
        return self.handle(ROUTE_SERIES_GET, {"name": name})

    def series_put(self, series: Mapping[str, Any], *, label: str = "") -> ApiReply:
        """Create or replace a metric series."""
        return self.handle(ROUTE_SERIES_PUT, {"series": series, "label": label})

    def series_delete(self, name: str) -> ApiReply:
        """Delete a metric series."""
        return self.handle(ROUTE_SERIES_DELETE, {"name": name})

    def series_record(
        self,
        name: str,
        value: float,
        *,
        date: str = "",
        dimensions: Mapping[str, object] | None = None,
        label: str = "",
    ) -> ApiReply:
        """Append one sample to a series."""
        return self.handle(
            ROUTE_SERIES_RECORD,
            {
                "name": name,
                "value": value,
                "date": date,
                "dimensions": {} if dimensions is None else dimensions,
                "label": label,
            },
        )

    def series_stats(self, name: str) -> ApiReply:
        """Describe one series."""
        return self.handle(ROUTE_SERIES_STATS, {"name": name})

    def series_aggregate(
        self,
        name: str,
        kind: AggregationKind | str = AggregationKind.MEAN,
        *,
        window: int = 3,
    ) -> ApiReply:
        """Aggregate one series."""
        return self.handle(
            ROUTE_SERIES_AGGREGATE,
            {"name": name, "kind": kind, "window": window},
        )

    def series_group(self, name: str, dimension: str) -> ApiReply:
        """Group one series by a dimension."""
        return self.handle(ROUTE_SERIES_GROUP, {"name": name, "dimension": dimension})

    def series_bucket(
        self,
        name: str,
        granularity: BucketGranularity | str = BucketGranularity.DAY,
        *,
        start: str = "",
        end: str = "",
        fill_gaps: bool = True,
    ) -> ApiReply:
        """Bucket one series."""
        return self.handle(
            ROUTE_SERIES_BUCKET,
            {
                "name": name,
                "granularity": granularity,
                "start": start,
                "end": end,
                "fill_gaps": fill_gaps,
            },
        )

    def series_export(
        self,
        name: str,
        export_format: ExportFormat | str = ExportFormat.JSON,
    ) -> ApiReply:
        """Export one series."""
        return self.handle(
            ROUTE_SERIES_EXPORT,
            {"name": name, "format": export_format},
        )

    def goal_list(self) -> ApiReply:
        """List goals."""
        return self.handle(ROUTE_GOAL_LIST)

    def goal_set(self, goal: Mapping[str, Any]) -> ApiReply:
        """Create or replace a goal."""
        return self.handle(ROUTE_GOAL_SET, {"goal": goal})

    def goal_delete(self, goal_id: str) -> ApiReply:
        """Delete a goal."""
        return self.handle(ROUTE_GOAL_DELETE, {"id": goal_id})

    def goal_evaluate(self, goal_id: str) -> ApiReply:
        """Evaluate a goal."""
        return self.handle(ROUTE_GOAL_EVALUATE, {"id": goal_id})

    def dashboard_list(self) -> ApiReply:
        """List dashboards."""
        return self.handle(ROUTE_DASHBOARD_LIST)

    def dashboard_create(
        self,
        dashboard_id: str,
        title: str,
        *,
        columns: int = 4,
        widgets: Sequence[Mapping[str, Any]] = (),
    ) -> ApiReply:
        """Create a dashboard."""
        return self.handle(
            ROUTE_DASHBOARD_CREATE,
            {
                "id": dashboard_id,
                "title": title,
                "columns": columns,
                "widgets": list(widgets),
            },
        )

    def dashboard_get(self, dashboard_id: str) -> ApiReply:
        """Read one dashboard."""
        return self.handle(ROUTE_DASHBOARD_GET, {"id": dashboard_id})

    def dashboard_delete(self, dashboard_id: str) -> ApiReply:
        """Delete a dashboard."""
        return self.handle(ROUTE_DASHBOARD_DELETE, {"id": dashboard_id})

    def dashboard_widget_add(
        self,
        dashboard_id: str,
        widget: Mapping[str, Any],
    ) -> ApiReply:
        """Add or replace a widget."""
        return self.handle(
            ROUTE_DASHBOARD_WIDGET_ADD,
            {"id": dashboard_id, "widget": widget},
        )

    def dashboard_widget_move(
        self,
        dashboard_id: str,
        widget_id: str,
        row: int,
        column: int,
    ) -> ApiReply:
        """Move a widget."""
        return self.handle(
            ROUTE_DASHBOARD_WIDGET_MOVE,
            {"id": dashboard_id, "widget": widget_id, "row": row, "column": column},
        )

    def dashboard_widget_remove(self, dashboard_id: str, widget_id: str) -> ApiReply:
        """Remove a widget."""
        return self.handle(
            ROUTE_DASHBOARD_WIDGET_REMOVE,
            {"id": dashboard_id, "widget": widget_id},
        )

    def dashboard_view(self, dashboard_id: str) -> ApiReply:
        """Resolve a dashboard."""
        return self.handle(ROUTE_DASHBOARD_VIEW, {"id": dashboard_id})

    def validate(self) -> ApiReply:
        """Validate every subsystem."""
        return self.handle(ROUTE_VALIDATE)

    def snapshot(self) -> ApiReply:
        """Export a snapshot."""
        return self.handle(ROUTE_SNAPSHOT)

    def restore(self, snapshot: Mapping[str, Any]) -> ApiReply:
        """Restore a snapshot."""
        return self.handle(ROUTE_RESTORE, {"snapshot": snapshot})

    def _route_health(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Health route implementation."""
        return self.service.health_report()

    def _route_series_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Series list route implementation."""
        page = _positive_int(values.get("page", 1), "page")
        per_page = _positive_int(values.get("per_page", 50), "per_page")
        unit = values.get("unit")
        query = str(values.get("query", "")).strip().casefold()
        entries = self.service.list_series()
        if unit is not None:
            resolved = MetricUnit.parse(unit)
            entries = tuple(entry for entry in entries if entry.unit is resolved)
        if query:
            entries = tuple(
                entry
                for entry in entries
                if query in entry.name or query in entry.description.casefold()
            )
        start = (page - 1) * per_page
        return _page_data(
            [entry.as_dict() for entry in entries[start : start + per_page]],
            page,
            per_page,
            len(entries),
        )

    def _route_series_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Series read route implementation."""
        return self.service.require_series(_series_name(values)).as_dict()

    def _route_series_put(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Series write route implementation."""
        raw = values.get("series", values)
        if not isinstance(raw, Mapping):
            raise ValueError("Series payload must be a mapping")
        stored = self.service.put_series(raw, label=str(values.get("label", "")))
        return stored.as_dict()

    def _route_series_delete(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Series delete route implementation."""
        name = _series_name(values)
        if self.service.get_series(name) is None:
            raise KeyError(name)
        return {"name": name, "deleted": self.service.remove_series(name)}

    def _route_series_record(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Sample append route implementation."""
        name = _series_name(values)
        raw_value = values.get("value")
        if isinstance(raw_value, bool) or not isinstance(raw_value, (int, float)):
            raise ValueError("Missing or invalid field: value")
        dimensions = values.get("dimensions", {})
        if not isinstance(dimensions, Mapping):
            raise ValueError("Dimensions must be a mapping")
        stored = self.service.record(
            name,
            float(raw_value),
            date=str(values.get("date", "")),
            dimensions=dimensions,
            label=str(values.get("label", "")),
        )
        return stored.as_dict()

    def _route_series_stats(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Series summary route implementation."""
        name = _series_name(values)
        series = self.service.require_series(name)
        payload = self.service.series_stats(name).as_dict()
        return {"series": series.name, "unit": series.unit.value, **payload}

    def _route_series_aggregate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Aggregation route implementation."""
        result = self.service.aggregate(
            _series_name(values),
            values.get("kind", AggregationKind.MEAN),
            window=_positive_int(values.get("window", 3), "window"),
        )
        return result.as_dict()

    def _route_series_group(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Grouping route implementation."""
        dimension = values.get("dimension")
        if not isinstance(dimension, str) or not dimension:
            raise ValueError("Missing field: dimension")
        return self.service.group(_series_name(values), dimension).as_dict()

    def _route_series_bucket(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Bucketing route implementation."""
        result = self.service.bucket(
            _series_name(values),
            BucketGranularity.parse(values.get("granularity", BucketGranularity.DAY)),
            start=str(values.get("start", "")),
            end=str(values.get("end", "")),
            fill_gaps=values.get("fill_gaps", True),
        )
        return result.as_dict()

    def _route_series_export(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Export route implementation."""
        name = _series_name(values)
        export_format = values.get("format", ExportFormat.JSON)
        content = self.service.export(name, export_format)
        return {
            "series": name,
            "format": ExportFormat.parse(export_format).value,
            "content": content,
            "lines": len(content.splitlines()),
            "bytes": len(content.encode("utf-8")),
        }

    def _route_goal_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Goal list route implementation."""
        return _page_data(
            [goal.as_dict() for goal in self.service.list_goals()],
            1,
            50,
            len(self.service.list_goals()),
        )

    def _route_goal_set(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Goal write route implementation."""
        raw = values.get("goal", values)
        if not isinstance(raw, Mapping):
            raise ValueError("Goal payload must be a mapping")
        return self.service.set_goal(raw).as_dict()

    def _route_goal_delete(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Goal delete route implementation."""
        goal_id = str(values.get("id", "")).strip().casefold()
        if self.service.get_goal(goal_id) is None:
            raise KeyError(goal_id)
        return {"id": goal_id, "deleted": self.service.remove_goal(goal_id)}

    def _route_goal_evaluate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Goal evaluation route implementation."""
        return self.service.evaluate_goal(str(values.get("id", ""))).as_dict()

    def _route_dashboard_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Dashboard list route implementation."""
        entries = self.service.list_dashboards()
        return _page_data(
            [entry.as_dict() for entry in entries],
            1,
            50,
            len(entries),
        )

    def _route_dashboard_create(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Dashboard creation route implementation."""
        widgets = values.get("widgets", ())
        if isinstance(widgets, (str, bytes)) or not isinstance(widgets, Sequence):
            raise ValueError("Widgets must be a sequence")
        dashboard = self.service.create_dashboard(
            str(values.get("id", values.get("dashboard_id", ""))),
            str(values.get("title", "")),
            columns=_positive_int(values.get("columns", 4), "columns"),
            widgets=widgets,
        )
        return dashboard.as_dict()

    def _route_dashboard_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Dashboard read route implementation."""
        dashboard = self.service.get_dashboard(_dashboard_id(values))
        if dashboard is None:
            raise KeyError(_dashboard_id(values))
        return dashboard.as_dict()

    def _route_dashboard_delete(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Dashboard delete route implementation."""
        dashboard_id = _dashboard_id(values)
        if self.service.get_dashboard(dashboard_id) is None:
            raise KeyError(dashboard_id)
        return {
            "id": dashboard_id,
            "deleted": self.service.remove_dashboard(dashboard_id),
        }

    def _route_dashboard_widget_add(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Widget add route implementation."""
        widget = values.get("widget")
        if not isinstance(widget, Mapping):
            raise ValueError("Widget payload must be a mapping")
        return self.service.add_widget(_dashboard_id(values), widget).as_dict()

    def _route_dashboard_widget_move(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Widget move route implementation."""
        widget = str(values.get("widget", ""))
        if not widget:
            raise ValueError("Missing field: widget")
        return self.service.move_widget(
            _dashboard_id(values),
            widget,
            _non_negative_int(values.get("row", 0), "row"),
            _non_negative_int(values.get("column", 0), "column"),
        ).as_dict()

    def _route_dashboard_widget_remove(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Widget remove route implementation."""
        widget = str(values.get("widget", ""))
        if not widget:
            raise ValueError("Missing field: widget")
        return self.service.remove_widget(_dashboard_id(values), widget).as_dict()

    def _route_dashboard_view(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Dashboard view route implementation."""
        return self.service.dashboard_view(_dashboard_id(values)).as_dict()

    def _route_validate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Validation route implementation."""
        return self.service.validate().as_dict()

    def _route_snapshot(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Snapshot route implementation."""
        return self.service.snapshot()

    def _route_restore(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Restore route implementation."""
        raw = values.get("snapshot", values)
        if not isinstance(raw, Mapping):
            raise ValueError("Snapshot must be a mapping")
        self.service.restore(raw)
        return {"restored": True, "counts": self.service.store.counts()}


def _series_name(values: Mapping[str, Any]) -> str:
    """Read a required series name from a route payload."""
    name = values.get("name", values.get("series"))
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Missing field: name")
    return name


def _dashboard_id(values: Mapping[str, Any]) -> str:
    """Read a required dashboard id from a route payload."""
    identifier = values.get("id", values.get("dashboard_id"))
    if not isinstance(identifier, str) or not identifier.strip():
        raise ValueError("Missing field: id")
    return identifier


def _page_data(
    items: list[object],
    page: int,
    per_page: int,
    total: int,
) -> dict[str, object]:
    """Build paginated route data, carrying metadata in reserved keys."""
    return {"items": items, "page": page, "per_page": per_page, "total": total}


def _is_page_data(value: object) -> TypeGuard[Mapping[str, Any]]:
    """Return whether a route result carries pagination metadata."""
    return isinstance(value, Mapping) and {
        "items",
        "page",
        "per_page",
        "total",
    } <= set(value)


def _positive_int(value: object, label: str) -> int:
    """Parse a positive integer parameter."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(f"{label} must be a positive integer")
    return value


def _non_negative_int(value: object, label: str) -> int:
    """Parse a non-negative integer parameter."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{label} must be a non-negative integer")
    return value


def _request_number(request_id: str) -> int:
    """Return the numeric component of a request id."""
    tail = request_id.rsplit("-", 1)[-1]
    return int(tail) if tail.isdigit() else 0


def api_error_from_report(
    api: AnalyticsApi,
    report: ValidationReport,
    *,
    status: int = STATUS_BAD_REQUEST,
    request_id: str = "",
) -> ApiReply:
    """Convert a validation report into an error reply."""
    issues: tuple[ValidationIssue, ...] = report.issues
    details = {"issues": [issue.as_dict() for issue in issues]}
    first = issues[0] if issues else None
    message = first.message if first is not None else "Validation failed"
    code = first.code if first is not None else "validation_failed"
    return api.error_reply(
        code=code,
        message=message,
        status=status,
        request_id=request_id,
        details=details,
    )


def create_api(service: AnalyticsService | None = None) -> AnalyticsApi:
    """Build an API around a service, creating one when omitted."""
    return AnalyticsApi(create_service() if service is None else service)


def reply_payload(reply: ApiReply) -> dict[str, Any]:
    """Return the success data of a reply as a mapping."""
    data = reply.data()
    return dict(data) if isinstance(data, Mapping) else {}


def route_names(api: AnalyticsApi) -> tuple[str, ...]:
    """Return the routes an API exposes."""
    return api.routes()
