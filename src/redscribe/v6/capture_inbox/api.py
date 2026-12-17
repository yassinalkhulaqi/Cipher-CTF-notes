"""Typed request/reply layer over the capture inbox service.

Every route returns an :class:`ApiReply` carrying either a success envelope
(``{"data": ..., "meta": ...}``) with a deterministic ETag, or an error
envelope (``{"error": ..., "meta": ...}``) with a stable code. Request ids are
monotonic (``req-000001``) so tests and clients can assert exact values.

Routes are named after the domain operation they expose and are discoverable
through :meth:`CaptureInboxApi.describe`.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, TypeGuard

from redscribe.v6.capture_inbox.service import CaptureInboxError, CaptureInboxService
from redscribe.v6.capture_inbox.storage import InboxStoreError
from redscribe.v6.capture_inbox.templates import template_from_payload
from redscribe.v6.capture_inbox.triage import describe_table, terminal_states
from redscribe.v6.capture_inbox.types import (
    API_VERSION,
    ApiEnvelope,
    ApiError,
    ApiMeta,
    CaptureKind,
    NoteTemplate,
    TriageAction,
    TriageState,
    canonical_json,
    sha256_hex,
)
from redscribe.v6.capture_inbox.validation import ValidationReport

RouteHandler = Callable[[Mapping[str, Any]], object]

STATUS_OK = 200
STATUS_CREATED = 201
STATUS_BAD_REQUEST = 400
STATUS_NOT_FOUND = 404
STATUS_CONFLICT = 409
STATUS_UNPROCESSABLE = 422
STATUS_INTERNAL = 500

ROUTE_HEALTH = "health"
ROUTE_CAPTURE = "capture"
ROUTE_CAPTURE_BATCH = "capture.batch"
ROUTE_CLASSIFY = "classify"
ROUTE_PREVIEW = "preview"
ROUTE_ITEMS_LIST = "items.list"
ROUTE_ITEMS_GET = "items.get"
ROUTE_ITEMS_TRIAGE = "items.triage"
ROUTE_ITEMS_BATCH = "items.batch"
ROUTE_ITEMS_CONVERT = "items.convert"
ROUTE_ITEMS_EXPAND = "items.expand"
ROUTE_TEMPLATES_LIST = "templates.list"
ROUTE_TEMPLATES_REGISTER = "templates.register"
ROUTE_DUPLICATES_LIST = "duplicates.list"
ROUTE_AUDIT_LIST = "audit.list"
ROUTE_STATS = "stats"
ROUTE_VALIDATE = "validate"
ROUTE_SNAPSHOT = "snapshot"
ROUTE_RESTORE = "restore"
ROUTE_TRANSITIONS = "transitions"

ROUTE_SUMMARIES: dict[str, str] = {
    ROUTE_HEALTH: "Subsystem counts and integrity",
    ROUTE_CAPTURE: "Classify and store raw text",
    ROUTE_CAPTURE_BATCH: "Capture several texts in order",
    ROUTE_CLASSIFY: "Classify one text without storing it",
    ROUTE_PREVIEW: "Extract classified candidates without storing them",
    ROUTE_ITEMS_LIST: "List items with filters and pagination",
    ROUTE_ITEMS_GET: "Read one item",
    ROUTE_ITEMS_TRIAGE: "Apply one triage action",
    ROUTE_ITEMS_BATCH: "Apply one triage action to many items",
    ROUTE_ITEMS_CONVERT: "Convert an accepted item into a note draft",
    ROUTE_ITEMS_EXPAND: "Preview a template expansion",
    ROUTE_TEMPLATES_LIST: "List note templates",
    ROUTE_TEMPLATES_REGISTER: "Register a note template",
    ROUTE_DUPLICATES_LIST: "List duplicate captures",
    ROUTE_AUDIT_LIST: "Page through the audit trail",
    ROUTE_STATS: "Inbox counters",
    ROUTE_VALIDATE: "Validate the store and templates",
    ROUTE_SNAPSHOT: "Export a full snapshot",
    ROUTE_RESTORE: "Restore a snapshot",
    ROUTE_TRANSITIONS: "Describe the triage state machine",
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


class CaptureInboxApi:
    """A stateless router that delegates all work to a service."""

    def __init__(self, service: CaptureInboxService, *, version: str = API_VERSION) -> None:
        self.service = service
        self.version = version
        self._counter = 0
        self._routes: dict[str, RouteHandler] = {
            ROUTE_HEALTH: self._route_health,
            ROUTE_CAPTURE: self._route_capture,
            ROUTE_CAPTURE_BATCH: self._route_capture_batch,
            ROUTE_CLASSIFY: self._route_classify,
            ROUTE_PREVIEW: self._route_preview,
            ROUTE_ITEMS_LIST: self._route_items_list,
            ROUTE_ITEMS_GET: self._route_items_get,
            ROUTE_ITEMS_TRIAGE: self._route_items_triage,
            ROUTE_ITEMS_BATCH: self._route_items_batch,
            ROUTE_ITEMS_CONVERT: self._route_items_convert,
            ROUTE_ITEMS_EXPAND: self._route_items_expand,
            ROUTE_TEMPLATES_LIST: self._route_templates_list,
            ROUTE_TEMPLATES_REGISTER: self._route_templates_register,
            ROUTE_DUPLICATES_LIST: self._route_duplicates_list,
            ROUTE_AUDIT_LIST: self._route_audit_list,
            ROUTE_STATS: self._route_stats,
            ROUTE_VALIDATE: self._route_validate,
            ROUTE_SNAPSHOT: self._route_snapshot,
            ROUTE_RESTORE: self._route_restore,
            ROUTE_TRANSITIONS: self._route_transitions,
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
        except CaptureInboxError as error:
            status = _error_status(error.code)
            return self.error_reply(
                code=error.code,
                message=str(error),
                status=status,
                request_id=identifier,
            )
        except InboxStoreError as error:
            return self.error_reply(
                code="integrity_error",
                message=str(error),
                status=STATUS_CONFLICT,
                request_id=identifier,
            )
        except (ValueError, TypeError) as error:
            return self.error_reply(
                code="invalid_request",
                message=str(error),
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        status = STATUS_CREATED if route in {ROUTE_CAPTURE, ROUTE_CAPTURE_BATCH} else STATUS_OK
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
        rendered = canonical_json(data)
        meta = ApiMeta.for_page(identifier, page, per_page, total).with_etag(_hash_tag(rendered))
        envelope = ApiEnvelope(data=data, meta=meta)
        envelope_body: dict[str, object] = envelope.as_dict()
        meta_payload: dict[str, object] = meta.as_dict()
        meta_payload["version"] = self.version
        envelope_body["meta"] = meta_payload
        return ApiReply(status=status, body=envelope_body)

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
        error = ApiError(
            code=code,
            message=message,
            details={} if details is None else dict(details),
        )
        meta = ApiMeta(request_id=identifier, version=self.version)
        return ApiReply(
            status=status,
            body={"error": error.as_dict(), "meta": meta.as_dict()},
        )

    def health(self) -> ApiReply:
        """Return the health report."""
        return self.handle(ROUTE_HEALTH)

    def capture(
        self,
        text: str,
        *,
        source: str = "",
        tags: Sequence[str] = (),
    ) -> ApiReply:
        """Capture raw text."""
        return self.handle(ROUTE_CAPTURE, {"text": text, "source": source, "tags": list(tags)})

    def classify(self, text: str) -> ApiReply:
        """Classify one text without storing it."""
        return self.handle(ROUTE_CLASSIFY, {"text": text})

    def preview(self, text: str) -> ApiReply:
        """Extract candidates without storing them."""
        return self.handle(ROUTE_PREVIEW, {"text": text})

    def list_items(
        self,
        *,
        state: TriageState | str | None = None,
        kind: CaptureKind | str | None = None,
        page: int = 1,
        per_page: int = 50,
        sort: str = "recent",
    ) -> ApiReply:
        """List items with filters and pagination."""
        return self.handle(
            ROUTE_ITEMS_LIST,
            {
                "state": state,
                "kind": kind,
                "page": page,
                "per_page": per_page,
                "sort": sort,
            },
        )

    def get_item(self, item_id: str) -> ApiReply:
        """Read one item."""
        return self.handle(ROUTE_ITEMS_GET, {"id": item_id})

    def triage(
        self,
        item_id: str,
        action: TriageAction | str,
        *,
        reason: str = "",
        template_id: str = "",
        include_secret: bool = False,
    ) -> ApiReply:
        """Apply one triage action."""
        return self.handle(
            ROUTE_ITEMS_TRIAGE,
            {
                "id": item_id,
                "action": action,
                "reason": reason,
                "template_id": template_id,
                "include_secret": include_secret,
            },
        )

    def batch(
        self,
        item_ids: Sequence[str],
        action: TriageAction | str,
        *,
        reason: str = "",
    ) -> ApiReply:
        """Apply one triage action to many items."""
        return self.handle(
            ROUTE_ITEMS_BATCH,
            {"ids": list(item_ids), "action": action, "reason": reason},
        )

    def convert(
        self,
        item_id: str,
        template_id: str = "",
        *,
        include_secret: bool = False,
    ) -> ApiReply:
        """Convert an accepted item into a note draft."""
        return self.handle(
            ROUTE_ITEMS_CONVERT,
            {"id": item_id, "template_id": template_id, "include_secret": include_secret},
        )

    def expand(
        self,
        item_id: str,
        template_id: str = "",
        *,
        include_secret: bool = False,
    ) -> ApiReply:
        """Preview a template expansion."""
        return self.handle(
            ROUTE_ITEMS_EXPAND,
            {"id": item_id, "template_id": template_id, "include_secret": include_secret},
        )

    def list_templates(self) -> ApiReply:
        """List note templates."""
        return self.handle(ROUTE_TEMPLATES_LIST)

    def register_template(self, template: Mapping[str, Any], *, replace: bool = False) -> ApiReply:
        """Register a note template."""
        return self.handle(
            ROUTE_TEMPLATES_REGISTER,
            {"template": dict(template), "replace": replace},
        )

    def duplicates(self, item_id: str = "") -> ApiReply:
        """List duplicate captures."""
        return self.handle(ROUTE_DUPLICATES_LIST, {"item_id": item_id})

    def audit(self, *, since: int = 0, limit: int = 50, item_id: str = "") -> ApiReply:
        """Page through the audit trail."""
        return self.handle(
            ROUTE_AUDIT_LIST,
            {"since": since, "limit": limit, "item_id": item_id},
        )

    def stats(self) -> ApiReply:
        """Return inbox counters."""
        return self.handle(ROUTE_STATS)

    def validate(self) -> ApiReply:
        """Validate the store and templates."""
        return self.handle(ROUTE_VALIDATE)

    def snapshot(self) -> ApiReply:
        """Export a snapshot."""
        return self.handle(ROUTE_SNAPSHOT)

    def restore(self, snapshot: Mapping[str, Any]) -> ApiReply:
        """Restore a snapshot."""
        return self.handle(ROUTE_RESTORE, {"snapshot": dict(snapshot)})

    def transitions(self) -> ApiReply:
        """Describe the triage state machine."""
        return self.handle(ROUTE_TRANSITIONS)

    def _route_health(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Health route implementation."""
        return self.service.health_report()

    def _route_capture(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Capture route implementation."""
        text = values.get("text")
        if not isinstance(text, str):
            raise ValueError("text must be a string")
        tags = values.get("tags", ())
        if isinstance(tags, (str, bytes)) or not isinstance(tags, Sequence):
            raise ValueError("tags must be a sequence")
        result = self.service.capture(
            text,
            source=str(values.get("source", "")),
            tags=tuple(str(tag) for tag in tags),
        )
        return result.as_dict()

    def _route_capture_batch(self, values: Mapping[str, Any]) -> list[object]:
        """Batch capture route implementation."""
        texts = values.get("texts", ())
        if isinstance(texts, (str, bytes)) or not isinstance(texts, Sequence):
            raise ValueError("texts must be a sequence")
        source = str(values.get("source", ""))
        results = self.service.capture_many(texts, source=source)
        return [result.as_dict() for result in results]

    def _route_classify(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Classify route implementation."""
        text = values.get("text")
        if not isinstance(text, str):
            raise ValueError("text must be a string")
        return self.service.classify(text).as_dict()

    def _route_preview(self, values: Mapping[str, Any]) -> list[object]:
        """Preview route implementation."""
        text = values.get("text")
        if not isinstance(text, str):
            raise ValueError("text must be a string")
        return [candidate.as_dict() for candidate in self.service.preview(text)]

    def _route_items_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Item list route implementation."""
        page = _positive_int(values.get("page", 1), "page")
        per_page = _positive_int(values.get("per_page", 50), "per_page")
        state = values.get("state")
        kind = values.get("kind")
        result = self.service.items(
            state=None if state is None else str(state),
            kind=None if kind is None else str(kind),
            page=page,
            per_page=per_page,
            sort=str(values.get("sort", "recent")),
        )
        return result.as_dict()

    def _route_items_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Item read route implementation."""
        item_id = str(values.get("id", ""))
        item = self.service.get(item_id)
        if item is None:
            raise KeyError(item_id)
        return item.as_dict()

    def _route_items_triage(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Triage route implementation."""
        item_id = str(values.get("id", ""))
        action = TriageAction.parse(str(values.get("action", "")))
        outcome = self.service.triage(
            item_id,
            action,
            reason=str(values.get("reason", "")),
            template_id=str(values.get("template_id", "")),
            include_secret=bool(values.get("include_secret", False)),
        )
        if outcome.code == "unknown_item":
            raise KeyError(item_id)
        return outcome.as_dict()

    def _route_items_batch(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Batch triage route implementation."""
        ids = values.get("ids", ())
        if isinstance(ids, (str, bytes)) or not isinstance(ids, Sequence):
            raise ValueError("ids must be a sequence")
        action = TriageAction.parse(str(values.get("action", "")))
        result = self.service.batch_triage(
            (str(entry) for entry in ids),
            action,
            reason=str(values.get("reason", "")),
        )
        return result.as_dict()

    def _route_items_convert(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Conversion route implementation."""
        item_id = str(values.get("id", ""))
        result = self.service.convert(
            item_id,
            str(values.get("template_id", "")),
            include_secret=bool(values.get("include_secret", False)),
        )
        return result.as_dict()

    def _route_items_expand(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Expansion preview route implementation."""
        item_id = str(values.get("id", ""))
        result = self.service.expand(
            item_id,
            str(values.get("template_id", "")),
            include_secret=bool(values.get("include_secret", False)),
        )
        return result.as_dict()

    def _route_templates_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Template list route implementation."""
        templates = self.service.templates()
        return {
            "templates": [template.as_dict() for template in templates],
            "count": len(templates),
        }

    def _route_templates_register(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Template registration route implementation."""
        raw = values.get("template")
        if not isinstance(raw, Mapping):
            raise ValueError("template must be a mapping")
        template: NoteTemplate = template_from_payload(raw)
        stored = self.service.register_template(
            template,
            replace=bool(values.get("replace", False)),
        )
        return stored.as_dict()

    def _route_duplicates_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Duplicate list route implementation."""
        item_id = str(values.get("item_id", ""))
        records = self.service.duplicates(item_id)
        return {
            "duplicates": [record.as_dict() for record in records],
            "counts": self.service.duplicate_counts(),
        }

    def _route_audit_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Audit page route implementation."""
        since = _non_negative_int(values.get("since", 0), "since")
        limit = _positive_int(values.get("limit", 50), "limit")
        entries = self.service.audit_entries(
            since=since,
            limit=limit,
            item_id=str(values.get("item_id", "")),
        )
        return {
            "items": [entry.as_dict() for entry in entries],
            "page": 1,
            "per_page": limit,
            "total": self.service.store.audit.sequence,
        }

    def _route_stats(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Stats route implementation."""
        return self.service.stats().as_dict()

    def _route_validate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Validation route implementation."""
        return self.service.validate().as_dict()

    def _route_snapshot(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Snapshot route implementation."""
        return self.service.snapshot()

    def _route_restore(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Restore route implementation."""
        snapshot = values.get("snapshot")
        if not isinstance(snapshot, Mapping):
            raise ValueError("snapshot must be a mapping")
        self.service.restore(snapshot)
        return {"restored": True, "items": len(self.service.store)}

    def _route_transitions(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Transition table route implementation."""
        return {
            "transitions": list(describe_table()),
            "terminal": [state.value for state in terminal_states()],
            "states": [state.value for state in TriageState],
            "actions": [action.value for action in TriageAction],
        }


def _error_status(code: str) -> int:
    """Map a domain error code to an HTTP status."""
    if code == "conflict":
        return STATUS_CONFLICT
    if code == "not_found":
        return STATUS_NOT_FOUND
    if code == "invalid_request":
        return STATUS_BAD_REQUEST
    return STATUS_UNPROCESSABLE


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


def _hash_tag(text: str) -> str:
    """Build a short entity tag for a payload."""
    digest = sha256_hex(text)[:24]
    return f'W/"{digest}"'


def api_error_from_report(
    api: CaptureInboxApi,
    report: ValidationReport,
    *,
    status: int = STATUS_BAD_REQUEST,
    request_id: str = "",
) -> ApiReply:
    """Convert a validation report into an error reply."""
    issues = report.issues
    details = {"issues": [issue.as_dict() for issue in issues]}
    first = issues[0] if issues else None
    return api.error_reply(
        code=first.code if first is not None else "validation_failed",
        message=first.message if first is not None else "Validation failed",
        status=status,
        request_id=request_id,
        details=details,
    )
