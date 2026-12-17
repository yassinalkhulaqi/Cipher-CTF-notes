"""Typed request/reply facade over the playbook orchestrator service.

Every route returns an ``ApiReply`` carrying either a success envelope
(``data`` + ``meta``) or a structured error body (``error`` + ``meta``). Request
identifiers are monotonic, ETags are content hashes of the canonical payload,
and route handlers never raise: dispatch maps failures onto stable codes.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from typing import Any, TypeGuard

from redscribe.v6.foundation.api import (
    STATUS_BAD_REQUEST,
    STATUS_CONFLICT,
    STATUS_CREATED,
    STATUS_NOT_FOUND,
    STATUS_OK,
    STATUS_UNPROCESSABLE,
    ApiReply,
)
from redscribe.v6.foundation.types import (
    API_VERSION,
    ApiEnvelope,
    ApiError,
    ApiMeta,
    canonical_json,
)
from redscribe.v6.playbooks.service import PlaybookService, create_service
from redscribe.v6.playbooks.storage import PlaybookIntegrityError
from redscribe.v6.playbooks.types import Schedule
from redscribe.v6.playbooks.validation import (
    PlaybookValidationError,
    PlaybookValidationReport,
    validate_playbook_payload,
)

RouteHandler = Callable[[Mapping[str, Any]], object]

ROUTE_HEALTH = "playbook.health"
ROUTE_CREATE = "playbook.create"
ROUTE_GET = "playbook.get"
ROUTE_LIST = "playbook.list"
ROUTE_DELETE = "playbook.delete"
ROUTE_VALIDATE = "playbook.validate"
ROUTE_PLAN = "playbook.plan"
ROUTE_PREVIEW = "playbook.preview"
ROUTE_RUN = "playbook.run"
ROUTE_RUNS = "playbook.runs"
ROUTE_RUN_GET = "playbook.run.get"
ROUTE_ROLLBACK = "playbook.rollback"
ROUTE_SCHEDULE = "playbook.schedule"
ROUTE_SCHEDULES = "playbook.schedules"
ROUTE_TICK = "playbook.tick"
ROUTE_SNAPSHOT = "playbook.snapshot"
ROUTE_RESTORE = "playbook.restore"
ROUTE_SEARCH = "playbook.search"

ROUTE_SUMMARIES: dict[str, str] = {
    ROUTE_HEALTH: "Store counters and integrity",
    ROUTE_CREATE: "Register a validated playbook",
    ROUTE_GET: "Read one playbook",
    ROUTE_LIST: "List playbooks with pagination",
    ROUTE_DELETE: "Delete a playbook",
    ROUTE_VALIDATE: "Validate a playbook DAG",
    ROUTE_PLAN: "Compute the execution plan",
    ROUTE_PREVIEW: "Simulate a run without recording it",
    ROUTE_RUN: "Execute a recorded dry run",
    ROUTE_RUNS: "List run history",
    ROUTE_RUN_GET: "Read one run record",
    ROUTE_ROLLBACK: "Plan a rollback in reverse order",
    ROUTE_SCHEDULE: "Create or replace a schedule",
    ROUTE_SCHEDULES: "List schedules",
    ROUTE_TICK: "Run every due schedule at a tick",
    ROUTE_SNAPSHOT: "Export the orchestrator snapshot",
    ROUTE_RESTORE: "Restore an orchestrator snapshot",
    ROUTE_SEARCH: "Search playbooks",
}


class PlaybookApiError(RuntimeError):
    """A route failure carrying a stable code, status and details."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status: int = STATUS_BAD_REQUEST,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details: dict[str, Any] = dict(details or {})

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "code": self.code,
            "message": self.message,
            "status": self.status,
            "details": self.details,
        }


class PlaybookApi:
    """A stateless router that delegates all work to a service."""

    def __init__(
        self, service: PlaybookService | None = None, *, version: str = API_VERSION
    ) -> None:
        self.service = create_service() if service is None else service
        self.version = version
        self._counter = 0
        self._routes: dict[str, RouteHandler] = {
            ROUTE_HEALTH: self._route_health,
            ROUTE_CREATE: self._route_create,
            ROUTE_GET: self._route_get,
            ROUTE_LIST: self._route_list,
            ROUTE_DELETE: self._route_delete,
            ROUTE_VALIDATE: self._route_validate,
            ROUTE_PLAN: self._route_plan,
            ROUTE_PREVIEW: self._route_preview,
            ROUTE_RUN: self._route_run,
            ROUTE_RUNS: self._route_runs,
            ROUTE_RUN_GET: self._route_run_get,
            ROUTE_ROLLBACK: self._route_rollback,
            ROUTE_SCHEDULE: self._route_schedule,
            ROUTE_SCHEDULES: self._route_schedules,
            ROUTE_TICK: self._route_tick,
            ROUTE_SNAPSHOT: self._route_snapshot,
            ROUTE_RESTORE: self._route_restore,
            ROUTE_SEARCH: self._route_search,
        }

    def routes(self) -> tuple[str, ...]:
        """Return every route name in sorted order."""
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
        return f"pb-{self._counter:06d}"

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
        except PlaybookValidationError as error:
            return self.error_reply(
                code="validation_failed",
                message=str(error),
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
                details={"issues": [issue.as_dict() for issue in error.report.issues]},
            )
        except PlaybookIntegrityError as error:
            return self.error_reply(
                code="integrity_error",
                message=str(error),
                status=STATUS_CONFLICT,
                request_id=identifier,
            )
        except PlaybookApiError as error:
            return self.error_reply(
                code=error.code,
                message=error.message,
                status=error.status,
                request_id=identifier,
                details=error.details,
            )
        except (ValueError, TypeError) as error:
            return self.error_reply(
                code="invalid_request",
                message=str(error),
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        status = STATUS_CREATED if route == ROUTE_CREATE else STATUS_OK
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
        """Build a success reply with a content ETag."""
        identifier = request_id or self.next_request_id()
        rendered = canonical_json(data)
        etag = _hash_tag(rendered)
        meta = ApiMeta.for_page(identifier, page, per_page, total).with_etag(etag)
        envelope = ApiEnvelope(data=data, meta=meta)
        body: dict[str, object] = envelope.as_dict()
        meta_payload: dict[str, object] = meta.as_dict()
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
    ) -> ApiReply:
        """Build an error envelope."""
        identifier = request_id or self.next_request_id()
        error = ApiError(code=code, message=message, details={} if details is None else details)
        meta = ApiMeta(request_id=identifier, version=self.version)
        return ApiReply(status=status, body={"error": error.as_dict(), "meta": meta.as_dict()})

    def health(self) -> ApiReply:
        """Return the orchestrator health report."""
        return self.handle(ROUTE_HEALTH)

    def create(self, playbook: Mapping[str, Any]) -> ApiReply:
        """Register a playbook."""
        return self.handle(ROUTE_CREATE, playbook)

    def get(self, playbook_id: str) -> ApiReply:
        """Read one playbook."""
        return self.handle(ROUTE_GET, {"id": playbook_id})

    def list(self, *, page: int = 1, per_page: int = 50) -> ApiReply:
        """List playbooks with pagination."""
        return self.handle(ROUTE_LIST, {"page": page, "per_page": per_page})

    def delete(self, playbook_id: str) -> ApiReply:
        """Delete one playbook."""
        return self.handle(ROUTE_DELETE, {"id": playbook_id})

    def validate(self, playbook_id: str) -> ApiReply:
        """Validate one playbook."""
        return self.handle(ROUTE_VALIDATE, {"id": playbook_id})

    def plan(self, playbook_id: str) -> ApiReply:
        """Compute the execution plan of one playbook."""
        return self.handle(ROUTE_PLAN, {"id": playbook_id})

    def preview(self, playbook_id: str, variables: Mapping[str, Any] | None = None) -> ApiReply:
        """Simulate a run without recording it."""
        return self.handle(
            ROUTE_PREVIEW,
            {"id": playbook_id, "variables": {} if variables is None else variables},
        )

    def run(self, playbook_id: str, variables: Mapping[str, Any] | None = None) -> ApiReply:
        """Execute and record a dry run."""
        return self.handle(
            ROUTE_RUN,
            {"id": playbook_id, "variables": {} if variables is None else variables},
        )

    def runs(self, playbook_id: str | None = None, *, limit: int = 20) -> ApiReply:
        """List run history."""
        payload: dict[str, Any] = {"limit": limit}
        if playbook_id is not None:
            payload["playbook_id"] = playbook_id
        return self.handle(ROUTE_RUNS, payload)

    def run_get(self, run_id: str) -> ApiReply:
        """Read one run record."""
        return self.handle(ROUTE_RUN_GET, {"run_id": run_id})

    def rollback(self, run_id: str) -> ApiReply:
        """Plan the rollback of one run."""
        return self.handle(ROUTE_ROLLBACK, {"run_id": run_id})

    def schedule(self, schedule: Schedule | Mapping[str, Any]) -> ApiReply:
        """Create or replace a schedule."""
        payload = schedule.as_dict() if isinstance(schedule, Schedule) else dict(schedule)
        return self.handle(ROUTE_SCHEDULE, payload)

    def schedules(self, playbook_id: str | None = None) -> ApiReply:
        """List schedules."""
        payload: dict[str, Any] = {}
        if playbook_id is not None:
            payload["playbook_id"] = playbook_id
        return self.handle(ROUTE_SCHEDULES, payload)

    def tick(self, tick: int, variables: Mapping[str, Any] | None = None) -> ApiReply:
        """Run every due schedule at a tick."""
        return self.handle(
            ROUTE_TICK,
            {"tick": tick, "variables": {} if variables is None else variables},
        )

    def snapshot(self) -> ApiReply:
        """Export the orchestrator snapshot."""
        return self.handle(ROUTE_SNAPSHOT)

    def restore(self, payload: Mapping[str, Any]) -> ApiReply:
        """Restore an orchestrator snapshot."""
        return self.handle(ROUTE_RESTORE, {"snapshot": payload})

    def search(self, term: str, *, limit: int = 20) -> ApiReply:
        """Search playbooks."""
        return self.handle(ROUTE_SEARCH, {"term": term, "limit": limit})

    def _route_health(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Health route implementation."""
        return self.service.health_report()

    def _route_create(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Playbook registration route implementation."""
        payload = values.get("playbook", values)
        if not isinstance(payload, Mapping):
            raise PlaybookApiError("invalid_request", "Playbook must be a mapping")
        report = validate_playbook_payload(payload)
        if report.has_errors:
            raise PlaybookValidationError(report)
        revision = self.service.register(payload)
        return revision.as_dict()

    def _route_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Playbook read route implementation."""
        return self.service.require(str(values.get("id", ""))).as_dict()

    def _route_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Playbook list route implementation."""
        page = _positive_int(values.get("page", 1), "page")
        per_page = _positive_int(values.get("per_page", 50), "per_page")
        documents = self.service.list()
        start = (page - 1) * per_page
        return _page_data(
            [document.as_dict() for document in documents[start : start + per_page]],
            page,
            per_page,
            len(documents),
        )

    def _route_delete(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Playbook deletion route implementation."""
        playbook_id = str(values.get("id", ""))
        if not self.service.delete(playbook_id):
            raise KeyError(playbook_id)
        return {"id": playbook_id, "deleted": True}

    def _route_validate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Playbook validation route implementation."""
        report: PlaybookValidationReport = self.service.validate(str(values.get("id", "")))
        return report.as_dict()

    def _route_plan(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Plan route implementation."""
        return self.service.plan(str(values.get("id", ""))).as_dict()

    def _route_preview(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Preview route implementation."""
        variables = values.get("variables", {})
        if not isinstance(variables, Mapping):
            raise PlaybookApiError("invalid_request", "Variables must be a mapping")
        return self.service.preview(str(values.get("id", "")), variables).as_dict()

    def _route_run(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Run route implementation."""
        variables = values.get("variables", {})
        if not isinstance(variables, Mapping):
            raise PlaybookApiError("invalid_request", "Variables must be a mapping")
        return self.service.dry_run(str(values.get("id", "")), variables).as_dict()

    def _route_runs(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Run history route implementation."""
        playbook_id = values.get("playbook_id")
        limit = _positive_int(values.get("limit", 20), "limit")
        records = self.service.runs(
            None if playbook_id is None else str(playbook_id),
            limit=limit,
        )
        return _page_data(
            [record.as_dict() for record in records],
            1,
            limit,
            len(records),
        )

    def _route_run_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Single run read route implementation."""
        return self.service.require_run(str(values.get("run_id", ""))).as_dict()

    def _route_rollback(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Rollback planning route implementation."""
        return self.service.rollback_plan(str(values.get("run_id", ""))).as_dict()

    def _route_schedule(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Schedule upsert route implementation."""
        entry = self.service.schedule(
            str(values.get("id", "")),
            str(values.get("playbook_id", "")),
            _positive_int(values.get("interval_ticks", 1), "interval_ticks"),
            enabled=_boolean(values.get("enabled", True), "enabled"),
            start_tick=_non_negative_int(values.get("next_tick", 0), "next_tick"),
        )
        return entry.as_dict()

    def _route_schedules(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Schedule list route implementation."""
        playbook_id = values.get("playbook_id")
        entries = self.service.schedules(None if playbook_id is None else str(playbook_id))
        return _page_data(
            [entry.as_dict() for entry in entries], 1, max(len(entries), 1), len(entries)
        )

    def _route_tick(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Tick route implementation."""
        tick = _non_negative_int(values.get("tick", 0), "tick")
        variables = values.get("variables", {})
        if not isinstance(variables, Mapping):
            raise PlaybookApiError("invalid_request", "Variables must be a mapping")
        records = self.service.tick(tick, variables)
        return _page_data(
            [record.as_dict() for record in records],
            1,
            max(len(records), 1),
            len(records),
        )

    def _route_snapshot(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Snapshot route implementation."""
        return self.service.snapshot()

    def _route_restore(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Restore route implementation."""
        payload = values.get("snapshot", values)
        if not isinstance(payload, Mapping):
            raise PlaybookApiError("invalid_request", "Snapshot must be a mapping")
        self.service.restore(payload)
        return {"restored": True, "counters": self.service.store.counters()}

    def _route_search(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Search route implementation."""
        term = str(values.get("term", ""))
        limit = _positive_int(values.get("limit", 20), "limit")
        matches = self.service.search(term)[:limit]
        return _page_data(
            [document.as_dict() for document in matches],
            1,
            limit,
            len(matches),
        )


def _is_page_data(value: object) -> TypeGuard[Mapping[str, Any]]:
    """Return whether a route result carries pagination metadata."""
    return isinstance(value, Mapping) and {"items", "page", "per_page", "total"} <= set(value)


def _page_data(
    items: list[object],
    page: int,
    per_page: int,
    total: int,
) -> dict[str, object]:
    """Build paginated route data carried through the envelope."""
    return {"items": items, "page": page, "per_page": per_page, "total": total}


def _positive_int(value: object, label: str) -> int:
    """Parse a positive integer parameter."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise PlaybookApiError("invalid_request", f"{label} must be a positive integer")
    return value


def _non_negative_int(value: object, label: str) -> int:
    """Parse a non-negative integer parameter."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise PlaybookApiError("invalid_request", f"{label} must be a non-negative integer")
    return value


def _boolean(value: object, label: str) -> bool:
    """Parse a boolean parameter."""
    if not isinstance(value, bool):
        raise PlaybookApiError("invalid_request", f"{label} must be a boolean")
    return value


def _request_number(request_id: str) -> int:
    """Return the numeric component of a request id."""
    tail = request_id.rsplit("-", 1)[-1]
    return int(tail) if tail.isdigit() else 0


def _hash_tag(text: str) -> str:
    """Build a short entity tag for a payload."""
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]
    return f'W/"{digest}"'


def api_error_from_report(
    api: PlaybookApi,
    report: PlaybookValidationReport,
    *,
    status: int = STATUS_UNPROCESSABLE,
    request_id: str = "",
) -> ApiReply:
    """Convert a validation report into an error reply."""
    first = report.first()
    return api.error_reply(
        code="validation_failed" if first is None else first.code,
        message="Validation failed" if first is None else first.message,
        status=status,
        request_id=request_id,
        details={"issues": [issue.as_dict() for issue in report.issues]},
    )


def reply_json(reply: ApiReply) -> str:
    """Encode a reply body as canonical JSON text."""
    return canonical_json(dict(reply.body))
