"""Typed request/reply facade over the editor service.

The router is framework-agnostic: callers pass a route name and a plain mapping
payload and always receive an :class:`ApiReply` carrying a stable status code
plus either a success envelope (``data`` + ``meta``) or an error envelope
(``error`` + ``meta``). Request identifiers are monotonic integers rendered as
``req-000001`` so replies are reproducible.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.editor.markdown import MarkdownError, parse_markdown, render_markdown
from redscribe.v6.editor.service import EditorError, EditorService
from redscribe.v6.editor.storage import SnapshotError
from redscribe.v6.editor.types import (
    API_VERSION,
    BlockDocument,
    BlockOperation,
    EditorReport,
    OperationResult,
    checksum,
)

STATUS_OK = 200
STATUS_CREATED = 201
STATUS_BAD_REQUEST = 400
STATUS_NOT_FOUND = 404
STATUS_CONFLICT = 409
STATUS_UNPROCESSABLE = 422
STATUS_INTERNAL = 500

ROUTE_STATE = "editor.state"
ROUTE_APPLY = "editor.apply"
ROUTE_UNDO = "editor.undo"
ROUTE_REDO = "editor.redo"
ROUTE_HISTORY = "editor.history"
ROUTE_PARSE = "editor.parse"
ROUTE_RENDER = "editor.render"
ROUTE_AUTOSAVE = "editor.autosave"
ROUTE_SNAPSHOTS = "editor.snapshots"
ROUTE_RESTORE = "editor.restore"
ROUTE_DIFF = "editor.diff"
ROUTE_SLASH = "editor.slash"
ROUTE_VALIDATE = "editor.validate"
ROUTE_HEALTH = "editor.health"

ROUTE_SUMMARIES: dict[str, str] = {
    ROUTE_STATE: "Read the working document and history flags",
    ROUTE_APPLY: "Apply one block operation",
    ROUTE_UNDO: "Undo one history step",
    ROUTE_REDO: "Redo one history step",
    ROUTE_HISTORY: "List undo and redo labels",
    ROUTE_PARSE: "Parse Markdown into a document",
    ROUTE_RENDER: "Render a document as Markdown",
    ROUTE_AUTOSAVE: "Record an autosave snapshot",
    ROUTE_SNAPSHOTS: "List stored snapshot revisions",
    ROUTE_RESTORE: "Restore a stored revision",
    ROUTE_DIFF: "Diff revisions or the working document",
    ROUTE_SLASH: "Search the slash-command registry",
    ROUTE_VALIDATE: "Validate the editor state",
    ROUTE_HEALTH: "Report editor health",
}


class PayloadError(ValueError):
    """Raised when a request payload misses or mistypes a field."""


def require_text(
    payload: Mapping[str, Any],
    key: str,
    *,
    allow_empty: bool = False,
) -> str:
    """Read a required string field from a payload."""
    value = payload.get(key)
    if not isinstance(value, str):
        raise PayloadError(f"Field {key!r} must be a string")
    if not allow_empty and not value.strip():
        raise PayloadError(f"Field {key!r} cannot be blank")
    return value


def optional_text(payload: Mapping[str, Any], key: str, default: str = "") -> str:
    """Read an optional string field from a payload."""
    value = payload.get(key, default)
    if not isinstance(value, str):
        raise PayloadError(f"Field {key!r} must be a string")
    return value


def require_int(payload: Mapping[str, Any], key: str) -> int:
    """Read a required integer field from a payload."""
    value = payload.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise PayloadError(f"Field {key!r} must be an integer")
    return value


def optional_int(payload: Mapping[str, Any], key: str, default: int) -> int:
    """Read an optional integer field from a payload."""
    value = payload.get(key, default)
    if not isinstance(value, int) or isinstance(value, bool):
        raise PayloadError(f"Field {key!r} must be an integer")
    return value


def optional_mapping(payload: Mapping[str, Any], key: str) -> Mapping[str, Any] | None:
    """Read an optional mapping field from a payload."""
    value = payload.get(key)
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise PayloadError(f"Field {key!r} must be a mapping")
    return value


def _request_number(request_id: str) -> int:
    """Extract the numeric part of a request id, defaulting to zero."""
    _, _, tail = request_id.partition("-")
    return int(tail) if tail.isdigit() else 0


def api_error_from_report(
    report: EditorReport,
    code: str = "validation_failed",
) -> dict[str, object]:
    """Convert a validation report into an error body mapping."""
    return report.as_error(code).as_dict()


@dataclass(frozen=True, slots=True)
class ApiReply:
    """A status code paired with an envelope body."""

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
        """Return the error payload, or an empty mapping for a success reply."""
        value = self.body.get("error")
        return dict(value) if isinstance(value, Mapping) else {}

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"status": self.status, "body": dict(self.body)}


RouteHandler = Callable[[Mapping[str, Any]], ApiReply]


class EditorApi:
    """A stateless router that delegates all work to an editor service."""

    def __init__(self, service: EditorService, *, version: str = API_VERSION) -> None:
        self.service = service
        self.version = version
        self._counter = 0
        self._active = ""
        self._routes: dict[str, RouteHandler] = {
            ROUTE_STATE: self._route_state,
            ROUTE_APPLY: self._route_apply,
            ROUTE_UNDO: self._route_undo,
            ROUTE_REDO: self._route_redo,
            ROUTE_HISTORY: self._route_history,
            ROUTE_PARSE: self._route_parse,
            ROUTE_RENDER: self._route_render,
            ROUTE_AUTOSAVE: self._route_autosave,
            ROUTE_SNAPSHOTS: self._route_snapshots,
            ROUTE_RESTORE: self._route_restore,
            ROUTE_DIFF: self._route_diff,
            ROUTE_SLASH: self._route_slash,
            ROUTE_VALIDATE: self._route_validate,
            ROUTE_HEALTH: self._route_health,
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

    def meta(self, request_id: str, data: object) -> dict[str, object]:
        """Build envelope metadata for a payload."""
        return {
            "request_id": request_id,
            "revision": self.service.revision,
            "etag": checksum(data),
            "version": self.version,
        }

    def success(
        self,
        request_id: str,
        data: object,
        *,
        status: int = STATUS_OK,
    ) -> ApiReply:
        """Build a success reply with metadata."""
        return ApiReply(status=status, body={"data": data, "meta": self.meta(request_id, data)})

    def failure(
        self,
        request_id: str,
        code: str,
        message: str,
        *,
        status: int = STATUS_BAD_REQUEST,
        details: Mapping[str, object] | None = None,
    ) -> ApiReply:
        """Build an error reply with metadata."""
        error: dict[str, object] = {"code": code, "message": message}
        if details:
            error["details"] = dict(details)
        return ApiReply(
            status=status,
            body={
                "error": error,
                "meta": {
                    "request_id": request_id,
                    "revision": self.service.revision,
                    "version": self.version,
                },
            },
        )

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
            return self.failure(
                identifier,
                "unknown_route",
                f"Unknown route: {route}",
                status=STATUS_NOT_FOUND,
            )
        values: object = {} if payload is None else payload
        if not isinstance(values, Mapping):
            return self.failure(
                identifier,
                "invalid_request",
                "Payload must be a mapping",
            )
        self._active = identifier
        try:
            return handler(values)
        except PayloadError as error:
            return self.failure(identifier, "invalid_request", str(error))
        except SnapshotError as error:
            return self.failure(identifier, "unknown_revision", str(error), status=STATUS_NOT_FOUND)
        except EditorError as error:
            return self.failure(identifier, "editor_error", str(error), status=STATUS_CONFLICT)
        except MarkdownError as error:
            return self.failure(identifier, "invalid_markdown", str(error))

    def _route_state(self, payload: Mapping[str, Any]) -> ApiReply:
        """Return the full editor state."""
        return self.success(self._current_id(), self.service.state())

    def _current_id(self) -> str:
        """Return the identifier of the in-flight request."""
        return self._active or f"req-{self._counter:06d}"

    def _route_apply(self, payload: Mapping[str, Any]) -> ApiReply:
        """Apply one operation."""
        raw = require_mapping_field(payload, "operation")
        try:
            operation = BlockOperation.from_dict(raw)
        except (TypeError, ValueError) as error:
            raise PayloadError(f"Invalid operation: {error}") from error
        label = optional_text(payload, "label")
        result: OperationResult = self.service.apply(operation, label=label)
        if not result.ok:
            return self.failure(
                self._current_id(),
                "invalid_operation",
                result.issues[0].message,
                status=STATUS_UNPROCESSABLE,
                details={"issues": [issue.as_dict() for issue in result.issues]},
            )
        return self.success(self._current_id(), result.as_dict())

    def _route_undo(self, payload: Mapping[str, Any]) -> ApiReply:
        """Undo one step."""
        document = self.service.undo()
        if document is None:
            return self.failure(
                self._current_id(),
                "empty_history",
                "Nothing to undo",
                status=STATUS_CONFLICT,
            )
        return self.success(self._current_id(), _document_payload(document))

    def _route_redo(self, payload: Mapping[str, Any]) -> ApiReply:
        """Redo one step."""
        document = self.service.redo()
        if document is None:
            return self.failure(
                self._current_id(),
                "empty_history",
                "Nothing to redo",
                status=STATUS_CONFLICT,
            )
        return self.success(self._current_id(), _document_payload(document))

    def _route_history(self, payload: Mapping[str, Any]) -> ApiReply:
        """Return history labels and depths."""
        return self.success(
            self._current_id(),
            {
                "undo": list(self.service.undo_labels()),
                "redo": list(self.service.redo_labels()),
                "can_undo": self.service.can_undo,
                "can_redo": self.service.can_redo,
            },
        )

    def _route_parse(self, payload: Mapping[str, Any]) -> ApiReply:
        """Parse Markdown into a document."""
        text = require_text(payload, "markdown", allow_empty=True)
        title = optional_text(payload, "title")
        document = parse_markdown(text, title=title)
        return self.success(self._current_id(), document.as_dict())

    def _route_render(self, payload: Mapping[str, Any]) -> ApiReply:
        """Render a document (or the working document) as Markdown."""
        raw = optional_mapping(payload, "document")
        document = self.service.document if raw is None else BlockDocument.from_dict(raw)
        return self.success(
            self._current_id(),
            {"markdown": render_markdown(document), "checksum": document.checksum()},
        )

    def _route_autosave(self, payload: Mapping[str, Any]) -> ApiReply:
        """Record an autosave snapshot."""
        receipt = self.service.autosave(optional_text(payload, "label"))
        status = STATUS_CREATED if receipt.changed else STATUS_OK
        return self.success(self._current_id(), receipt.as_dict(), status=status)

    def _route_snapshots(self, payload: Mapping[str, Any]) -> ApiReply:
        """List stored snapshots."""
        items = [
            {
                "revision": snapshot.revision,
                "label": snapshot.label,
                "checksum": snapshot.checksum,
                "blocks": len(snapshot.document.blocks),
            }
            for snapshot in self.service.snapshots()
        ]
        return self.success(self._current_id(), items)

    def _route_restore(self, payload: Mapping[str, Any]) -> ApiReply:
        """Restore one revision."""
        revision = require_int(payload, "revision")
        document = self.service.restore(revision)
        return self.success(self._current_id(), _document_payload(document))

    def _route_diff(self, payload: Mapping[str, Any]) -> ApiReply:
        """Diff stored revisions or the working document."""
        since = payload.get("since")
        before = payload.get("before")
        after = payload.get("after")
        if since is not None:
            if not isinstance(since, int) or isinstance(since, bool):
                raise PayloadError("Field 'since' must be an integer")
            diff = self.service.diff_since(since)
        elif before is not None or after is not None:
            first = require_int(payload, "before")
            second = require_int(payload, "after")
            diff = self.service.diff_between(first, second)
        else:
            diff = self.service.diff_last()
        return self.success(self._current_id(), diff.as_dict())

    def _route_slash(self, payload: Mapping[str, Any]) -> ApiReply:
        """Search slash commands."""
        prefix = optional_text(payload, "prefix")
        category = payload.get("category")
        if category is not None and not isinstance(category, str):
            raise PayloadError("Field 'category' must be a string")
        limit = optional_int(payload, "limit", 12)
        matches = self.service.slash_search(prefix, category=category, limit=limit)
        return self.success(
            self._current_id(),
            {
                "prefix": prefix,
                "matches": [match.as_dict() for match in matches],
                "categories": list(self.service.slash.categories()),
            },
        )

    def _route_validate(self, payload: Mapping[str, Any]) -> ApiReply:
        """Validate the editor state."""
        report = self.service.validate()
        return self.success(self._current_id(), report.as_dict())

    def _route_health(self, payload: Mapping[str, Any]) -> ApiReply:
        """Return a health report."""
        return self.success(self._current_id(), self.service.health())


def require_mapping_field(
    payload: Mapping[str, Any],
    key: str,
) -> Mapping[str, Any]:
    """Read a required mapping field from a payload."""
    value = payload.get(key)
    if not isinstance(value, Mapping):
        raise PayloadError(f"Field {key!r} must be a mapping")
    return value


def _document_payload(document: BlockDocument) -> dict[str, object]:
    """Serialize a document with its checksum for replies."""
    return {
        "document": document.as_dict(),
        "revision": document.revision,
        "checksum": document.checksum(),
    }
