"""Typed request/reply layer over the v6 foundation service."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, TypeGuard

from redscribe.v6.foundation.entities import EntityRecord
from redscribe.v6.foundation.migrations import MigrationError
from redscribe.v6.foundation.registry import CommandMatch
from redscribe.v6.foundation.service import FoundationError, FoundationService
from redscribe.v6.foundation.storage import Document, IntegrityError
from redscribe.v6.foundation.types import (
    API_VERSION,
    ApiEnvelope,
    ApiError,
    ApiMeta,
    Capability,
    EntityKind,
    EventCursor,
    ValidationIssue,
    canonical_json,
    parse_path,
)
from redscribe.v6.foundation.validation import (
    ValidationReport,
    validate_entity_payload,
    validate_preference_payload,
)

RouteHandler = Callable[[Mapping[str, Any]], object]

STATUS_OK = 200
STATUS_CREATED = 201
STATUS_BAD_REQUEST = 400
STATUS_FORBIDDEN = 403
STATUS_NOT_FOUND = 404
STATUS_CONFLICT = 409
STATUS_UNPROCESSABLE = 422
STATUS_INTERNAL = 500

ROUTE_HEALTH = "health"
ROUTE_ENTITY_CREATE = "entity.create"
ROUTE_ENTITY_GET = "entity.get"
ROUTE_ENTITY_LIST = "entity.list"
ROUTE_ENTITY_UPDATE = "entity.update"
ROUTE_ENTITY_DELETE = "entity.delete"
ROUTE_ENTITY_SEARCH = "entity.search"
ROUTE_GRAPH = "graph"
ROUTE_EVENTS_QUERY = "events.query"
ROUTE_COMMAND_SEARCH = "command.search"
ROUTE_COMMAND_DISPATCH = "command.dispatch"
ROUTE_PREFERENCES_GET = "preferences.get"
ROUTE_PREFERENCES_SET = "preferences.set"
ROUTE_VAULT_GET = "vault.get"
ROUTE_VAULT_PUT = "vault.put"
ROUTE_SNAPSHOT = "snapshot"
ROUTE_VALIDATE = "validate"

ROUTE_SUMMARIES: dict[str, str] = {
    ROUTE_HEALTH: "Subsystem counts and integrity",
    ROUTE_ENTITY_CREATE: "Create a typed entity",
    ROUTE_ENTITY_GET: "Read one entity",
    ROUTE_ENTITY_LIST: "List entities with pagination",
    ROUTE_ENTITY_UPDATE: "Patch an entity",
    ROUTE_ENTITY_DELETE: "Delete an entity",
    ROUTE_ENTITY_SEARCH: "Fuzzy-search entities",
    ROUTE_GRAPH: "Return the entity graph",
    ROUTE_EVENTS_QUERY: "Query the event log",
    ROUTE_COMMAND_SEARCH: "Search commands",
    ROUTE_COMMAND_DISPATCH: "Dispatch a command",
    ROUTE_PREFERENCES_GET: "Read preferences",
    ROUTE_PREFERENCES_SET: "Patch preferences",
    ROUTE_VAULT_GET: "Read a vault document",
    ROUTE_VAULT_PUT: "Store a vault document",
    ROUTE_SNAPSHOT: "Export a full snapshot",
    ROUTE_VALIDATE: "Validate every subsystem",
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


class FoundationApi:
    """A stateless router that delegates all work to a service."""

    def __init__(self, service: FoundationService, *, version: str = API_VERSION) -> None:
        self.service = service
        self.version = version
        self._counter = 0
        self._routes: dict[str, RouteHandler] = {
            ROUTE_HEALTH: self._route_health,
            ROUTE_ENTITY_CREATE: self._route_entity_create,
            ROUTE_ENTITY_GET: self._route_entity_get,
            ROUTE_ENTITY_LIST: self._route_entity_list,
            ROUTE_ENTITY_UPDATE: self._route_entity_update,
            ROUTE_ENTITY_DELETE: self._route_entity_delete,
            ROUTE_ENTITY_SEARCH: self._route_entity_search,
            ROUTE_GRAPH: self._route_graph,
            ROUTE_EVENTS_QUERY: self._route_events_query,
            ROUTE_COMMAND_SEARCH: self._route_command_search,
            ROUTE_COMMAND_DISPATCH: self._route_command_dispatch,
            ROUTE_PREFERENCES_GET: self._route_preferences_get,
            ROUTE_PREFERENCES_SET: self._route_preferences_set,
            ROUTE_VAULT_GET: self._route_vault_get,
            ROUTE_VAULT_PUT: self._route_vault_put,
            ROUTE_SNAPSHOT: self._route_snapshot,
            ROUTE_VALIDATE: self._route_validate,
        }

    def routes(self) -> tuple[str, ...]:
        """Return all route names in stable order."""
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
        except FoundationError as error:
            return self.error_reply(
                code="conflict",
                message=str(error),
                status=STATUS_CONFLICT,
                request_id=identifier,
            )
        except IntegrityError as error:
            return self.error_reply(
                code="integrity_error",
                message=str(error),
                status=STATUS_CONFLICT,
                request_id=identifier,
            )
        except MigrationError as error:
            return self.error_reply(
                code="migration_error",
                message=str(error),
                status=STATUS_UNPROCESSABLE,
                request_id=identifier,
            )
        status = STATUS_CREATED if route == ROUTE_ENTITY_CREATE else STATUS_OK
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
        etag = _hash_tag(rendered)
        meta = ApiMeta.for_page(identifier, page, per_page, total).with_etag(etag)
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
            error = error.with_detail("path", parse_path(path))
        meta = ApiMeta(request_id=identifier, version=self.version)
        return ApiReply(
            status=status,
            body={"error": error.as_dict(), "meta": meta.as_dict()},
        )

    def health(self) -> ApiReply:
        """Return the health report."""
        return self.handle(ROUTE_HEALTH)

    def entity_create(self, record: Mapping[str, Any]) -> ApiReply:
        """Create an entity."""
        return self.handle(ROUTE_ENTITY_CREATE, record)

    def entity_get(self, entity_id: str) -> ApiReply:
        """Read one entity."""
        return self.handle(ROUTE_ENTITY_GET, {"id": entity_id})

    def entity_list(self, *, page: int = 1, per_page: int = 50) -> ApiReply:
        """List entities with pagination."""
        return self.handle(ROUTE_ENTITY_LIST, {"page": page, "per_page": per_page})

    def entity_update(self, entity_id: str, patch: Mapping[str, Any]) -> ApiReply:
        """Patch an entity."""
        return self.handle(ROUTE_ENTITY_UPDATE, {"id": entity_id, "patch": patch})

    def entity_delete(self, entity_id: str) -> ApiReply:
        """Delete an entity."""
        return self.handle(ROUTE_ENTITY_DELETE, {"id": entity_id})

    def entity_search(self, query: str, *, limit: int = 20) -> ApiReply:
        """Search entities."""
        return self.handle(ROUTE_ENTITY_SEARCH, {"query": query, "limit": limit})

    def graph(self) -> ApiReply:
        """Return the entity graph."""
        return self.handle(ROUTE_GRAPH)

    def events_query(self, cursor: Mapping[str, Any] | None = None) -> ApiReply:
        """Query the event log."""
        return self.handle(ROUTE_EVENTS_QUERY, cursor or {})

    def command_search(self, query: str, *, limit: int = 10) -> ApiReply:
        """Search commands."""
        return self.handle(ROUTE_COMMAND_SEARCH, {"query": query, "limit": limit})

    def command_dispatch(self, query: str, params: Mapping[str, Any] | None = None) -> ApiReply:
        """Dispatch a command."""
        return self.handle(ROUTE_COMMAND_DISPATCH, {"query": query, "params": params or {}})

    def preferences_get(self) -> ApiReply:
        """Read preferences."""
        return self.handle(ROUTE_PREFERENCES_GET)

    def preferences_set(self, values: Mapping[str, Any]) -> ApiReply:
        """Patch preferences."""
        return self.handle(ROUTE_PREFERENCES_SET, values)

    def vault_get(self, document_id: str) -> ApiReply:
        """Read a vault document."""
        return self.handle(ROUTE_VAULT_GET, {"id": document_id})

    def vault_put(self, document_id: str, body: Mapping[str, Any]) -> ApiReply:
        """Store a vault document."""
        return self.handle(ROUTE_VAULT_PUT, {"id": document_id, "body": body})

    def snapshot(self) -> ApiReply:
        """Export a snapshot."""
        return self.handle(ROUTE_SNAPSHOT)

    def validate(self) -> ApiReply:
        """Validate every subsystem."""
        return self.handle(ROUTE_VALIDATE)

    def _route_health(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Health route implementation."""
        return self.service.health_report()

    def _route_entity_create(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Entity creation route implementation."""
        report = validate_entity_payload(values)
        if not report.ok:
            first = report.first()
            raise ValueError(first.message if first is not None else "Invalid entity")
        record = self.service.put_entity(values)
        return record.as_dict()

    def _route_entity_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Entity read route implementation."""
        entity_id = str(values.get("id", ""))
        record = self.service.get_entity(entity_id)
        if record is None:
            raise KeyError(entity_id)
        return record.as_dict()

    def _route_entity_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Entity list route implementation."""
        page = _positive_int(values.get("page", 1), "page")
        per_page = _positive_int(values.get("per_page", 50), "per_page")
        kind_value = values.get("kind")
        records = self.service.entities.list()
        if kind_value is not None:
            kind = EntityKind.parse(kind_value)
            records = tuple(record for record in records if record.kind is kind)
        total = len(records)
        start = (page - 1) * per_page
        window = records[start : start + per_page]
        return self._page_data(
            [record.as_dict() for record in window],
            page,
            per_page,
            total,
        )

    def _route_entity_update(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Entity patch route implementation."""
        entity_id = str(values.get("id", ""))
        current = self.service.entities.get(entity_id)
        if current is None:
            raise KeyError(entity_id)
        patch = values.get("patch", {})
        if not isinstance(patch, Mapping):
            raise ValueError("Patch must be a mapping")
        allowed = {"title", "summary", "tags", "metadata"}
        unknown = sorted(set(patch) - allowed)
        if unknown:
            raise ValueError(f"Unknown entity fields: {', '.join(unknown)}")
        updated = EntityRecord(
            id=current.id,
            title=str(patch.get("title", current.title)),
            summary=str(patch.get("summary", current.summary)),
            tags=tuple(patch.get("tags", current.tags)),
            revision=current.revision,
            metadata=dict(patch.get("metadata", current.metadata)),
        )
        report = validate_entity_payload(updated.as_dict())
        if not report.ok:
            first = report.first()
            raise ValueError(first.message if first is not None else "Invalid entity")
        return self.service.put_entity(updated).as_dict()

    def _route_entity_delete(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Entity deletion route implementation."""
        entity_id = str(values.get("id", ""))
        if not self.service.delete_entity(entity_id):
            raise KeyError(entity_id)
        return {"id": entity_id, "deleted": True}

    def _route_entity_search(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Entity search route implementation."""
        query = str(values.get("query", ""))
        limit = _positive_int(values.get("limit", 20), "limit")
        kinds = values.get("kinds", ())
        results = self.service.search_entities(query, kinds=() if kinds is None else kinds)
        return self._page_data(
            [record.as_dict() for record in results[:limit]],
            1,
            limit,
            len(results),
        )

    def _route_graph(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Graph route implementation."""
        return self.service.graph().as_dict()

    def _route_events_query(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Event query route implementation."""
        cursor = EventCursor(
            sequence=_non_negative_int(values.get("sequence", 0), "sequence"),
            limit=_positive_int(values.get("limit", 50), "limit"),
        )
        records = self.service.query_events(cursor)
        return self._page_data(
            [record.as_dict() for record in records],
            1,
            cursor.limit,
            len(self.service.bus),
        )

    def _route_command_search(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Command search route implementation."""
        query = str(values.get("query", ""))
        limit = _positive_int(values.get("limit", 10), "limit")
        role = str(values.get("role", self.service.role))
        granted = self.service.capabilities.capabilities(role)
        matches: Sequence[CommandMatch] = self.service.commands.search(
            query,
            capabilities=granted,
            limit=limit,
        )
        return self._page_data(
            [match.as_dict() for match in matches],
            1,
            limit,
            len(self.service.commands),
        )

    def _route_command_dispatch(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Command dispatch route implementation."""
        query = str(values.get("query", ""))
        params = values.get("params", {})
        if not isinstance(params, Mapping):
            raise ValueError("Command params must be a mapping")
        role_value = values.get("role")
        result = self.service.dispatch_command(
            query,
            params=params,
            role=None if role_value is None else str(role_value),
        )
        payload = result.as_dict()
        if result.status == "denied":
            self.service.emit("security", "api.command.denied", fields={"query": query})
        return payload

    def _route_preferences_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Preference read route implementation."""
        return self.service.preferences.as_dict()

    def _route_preferences_set(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Preference update route implementation."""
        report = validate_preference_payload(values)
        if not report.ok:
            first = report.first()
            raise ValueError(first.message if first is not None else "Invalid preferences")
        updated, changes = self.service.set_preferences(values)
        return {
            "preferences": updated.as_dict(),
            "changes": [change.as_dict() for change in changes if change.changed],
        }

    def _route_vault_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Vault read route implementation."""
        document_id = str(values.get("id", ""))
        document = self.service.vault.get(document_id)
        if document is None:
            raise KeyError(document_id)
        return document.as_dict()

    def _route_vault_put(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Vault write route implementation."""
        document_id = str(values.get("id", ""))
        body = values.get("body")
        if not isinstance(body, Mapping):
            raise ValueError("Vault body must be a mapping")
        document: Document = self.service.put_document(document_id, body)
        return document.as_dict()

    def _route_snapshot(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Snapshot route implementation."""
        return self.service.snapshot()

    def _route_validate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Validation route implementation."""
        return self.service.validate().as_dict()

    def _page_data(
        self,
        items: list[object],
        page: int,
        per_page: int,
        total: int,
    ) -> dict[str, object]:
        """Build paginated route data, carrying metadata in a reserved key."""
        return {
            "items": items,
            "page": page,
            "per_page": per_page,
            "total": total,
        }

    def reply_for(
        self,
        data: object,
        values: Mapping[str, Any],
        *,
        request_id: str = "",
        status: int = STATUS_OK,
    ) -> ApiReply:
        """Build a reply using pagination hints carried in route data."""
        if _is_page_data(data):
            return self.success(
                data["items"],
                request_id=request_id,
                status=status,
                page=int(data["page"]),
                per_page=int(data["per_page"]),
                total=int(data["total"]),
            )
        return self.success(data, request_id=request_id, status=status)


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
    """Build a short entity tag for large payloads."""
    import hashlib

    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]
    return f'W/"{digest}"'


def api_error_from_report(
    api: FoundationApi,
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


def capability_names(capabilities: Sequence[Capability]) -> tuple[str, ...]:
    """Return sorted capability values."""
    return tuple(sorted(capability.value for capability in capabilities))


def preference_patch(reply: ApiReply) -> dict[str, Any]:
    """Extract the preference payload from a preferences.set reply."""
    data = reply.data()
    if not isinstance(data, Mapping):
        return {}
    value = data.get("preferences", {})
    return dict(value) if isinstance(value, Mapping) else {}
