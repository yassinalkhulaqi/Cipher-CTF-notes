"""Typed request/reply facade over the report studio service.

Routes are dotted identifiers and replies are plain mappings, so the same
facade can back a loopback JSON server, an in-process test or a CLI. Every
reply carries a monotonic request id; successful payloads are wrapped in an
envelope with pagination metadata and a content ETag, failures in a structured
error body.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Generic, TypeGuard, TypeVar, cast

from redscribe.v6.report_studio.service import (
    DEFAULT_TEMPLATE_ID,
    ReportStudioError,
    ReportStudioService,
    create_service,
)
from redscribe.v6.report_studio.storage import StoreIntegrityError
from redscribe.v6.report_studio.types import (
    API_VERSION,
    CoverPage,
    PageLayout,
    Section,
    canonical_json,
)
from redscribe.v6.report_studio.validation import ValidationReport

T = TypeVar("T")

RouteHandler = Callable[[Mapping[str, Any]], object]

STATUS_OK = 200
STATUS_CREATED = 201
STATUS_BAD_REQUEST = 400
STATUS_FORBIDDEN = 403
STATUS_NOT_FOUND = 404
STATUS_CONFLICT = 409
STATUS_UNPROCESSABLE = 422
STATUS_INTERNAL = 500

ROUTE_HEALTH = "report.health"
ROUTE_STATS = "report.stats"
ROUTE_THEME_LIST = "report.theme.list"
ROUTE_THEME_GET = "report.theme.get"
ROUTE_THEME_REGISTER = "report.theme.register"
ROUTE_TEMPLATE_LIST = "report.template.list"
ROUTE_TEMPLATE_GET = "report.template.get"
ROUTE_TEMPLATE_REGISTER = "report.template.register"
ROUTE_TEMPLATE_REMOVE = "report.template.remove"
ROUTE_TEMPLATE_VALIDATE = "report.template.validate"
ROUTE_DOCUMENT_CREATE = "report.document.create"
ROUTE_DOCUMENT_GET = "report.document.get"
ROUTE_DOCUMENT_LIST = "report.document.list"
ROUTE_DOCUMENT_UPDATE = "report.document.update"
ROUTE_DOCUMENT_DELETE = "report.document.delete"
ROUTE_DOCUMENT_CLONE = "report.document.clone"
ROUTE_DOCUMENT_SECTION_ADD = "report.document.section.add"
ROUTE_DOCUMENT_SECTION_REMOVE = "report.document.section.remove"
ROUTE_DOCUMENT_OUTLINE = "report.document.outline"
ROUTE_DOCUMENT_PAGINATE = "report.document.paginate"
ROUTE_DOCUMENT_PAGE = "report.document.page"
ROUTE_DOCUMENT_RENDER = "report.document.render"
ROUTE_DOCUMENT_EXPORT = "report.document.export"
ROUTE_VALIDATE = "report.validate"
ROUTE_SNAPSHOT = "report.snapshot"
ROUTE_RESTORE = "report.restore"

ROUTE_SUMMARIES: dict[str, str] = {
    ROUTE_HEALTH: "Subsystem counts and store integrity",
    ROUTE_STATS: "Full service counters",
    ROUTE_THEME_LIST: "List registered themes",
    ROUTE_THEME_GET: "Read one theme",
    ROUTE_THEME_REGISTER: "Register or replace a theme",
    ROUTE_TEMPLATE_LIST: "List report templates",
    ROUTE_TEMPLATE_GET: "Read one template",
    ROUTE_TEMPLATE_REGISTER: "Register or replace a template",
    ROUTE_TEMPLATE_REMOVE: "Remove a template",
    ROUTE_TEMPLATE_VALIDATE: "Validate a template payload",
    ROUTE_DOCUMENT_CREATE: "Create a report document",
    ROUTE_DOCUMENT_GET: "Read one document",
    ROUTE_DOCUMENT_LIST: "List documents with pagination",
    ROUTE_DOCUMENT_UPDATE: "Patch a document",
    ROUTE_DOCUMENT_DELETE: "Delete a document",
    ROUTE_DOCUMENT_CLONE: "Clone a document",
    ROUTE_DOCUMENT_SECTION_ADD: "Append a section",
    ROUTE_DOCUMENT_SECTION_REMOVE: "Remove a section",
    ROUTE_DOCUMENT_OUTLINE: "Return the outline with page numbers",
    ROUTE_DOCUMENT_PAGINATE: "Paginate a document",
    ROUTE_DOCUMENT_PAGE: "Read one paginated page",
    ROUTE_DOCUMENT_RENDER: "Render every export format",
    ROUTE_DOCUMENT_EXPORT: "Render one export format",
    ROUTE_VALIDATE: "Validate every stored record",
    ROUTE_SNAPSHOT: "Export a restorable snapshot",
    ROUTE_RESTORE: "Restore a snapshot",
}


@dataclass(frozen=True, slots=True)
class ApiMeta:
    """Metadata attached to every API envelope."""

    request_id: str = ""
    route: str = ""
    page: int = 1
    per_page: int = 50
    total: int = 0
    etag: str = ""
    version: str = API_VERSION

    def __post_init__(self) -> None:
        if self.page < 1 or self.per_page < 1:
            raise ValueError("Page and per_page must be positive")
        if self.total < 0:
            raise ValueError("Total cannot be negative")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "request_id": self.request_id,
            "route": self.route,
            "page": self.page,
            "per_page": self.per_page,
            "total": self.total,
            "etag": self.etag,
            "version": self.version,
        }


@dataclass(frozen=True, slots=True)
class ApiEnvelope(Generic[T]):
    """A success envelope wrapping one typed payload."""

    data: T
    meta: ApiMeta = field(default_factory=ApiMeta)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "data": cast("Any", self.data).as_dict()
            if hasattr(self.data, "as_dict")
            else self.data,
            "meta": self.meta.as_dict(),
        }


@dataclass(frozen=True, slots=True)
class ApiError:
    """A structured error body returned by failed routes."""

    code: str
    message: str
    details: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.code or not self.message:
            raise ValueError("Error code and message cannot be blank")
        object.__setattr__(self, "details", dict(self.details))

    def with_detail(self, key: str, value: Any) -> ApiError:
        """Return a copy with one extra detail."""
        merged = dict(self.details)
        merged[key] = value
        return ApiError(code=self.code, message=self.message, details=merged)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"code": self.code, "message": self.message, "details": dict(self.details)}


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


def _status_for(code: str) -> int:
    if code.startswith("unknown_") or code == "not_found":
        return STATUS_NOT_FOUND
    if code in {"conflict", "store_integrity", "integrity_error"}:
        return STATUS_CONFLICT
    if code == "invalid_request":
        return STATUS_BAD_REQUEST
    if code.startswith("invalid_") or code in {"validation_failed", "unsupported_format"}:
        return STATUS_UNPROCESSABLE
    return STATUS_BAD_REQUEST


class ReportApi:
    """A stateless router delegating every operation to the service."""

    def __init__(self, service: ReportStudioService, *, version: str = API_VERSION) -> None:
        self.service = service
        self.version = version
        self._counter = 0
        self._routes: dict[str, RouteHandler] = {
            ROUTE_HEALTH: self._route_health,
            ROUTE_STATS: self._route_stats,
            ROUTE_THEME_LIST: self._route_theme_list,
            ROUTE_THEME_GET: self._route_theme_get,
            ROUTE_THEME_REGISTER: self._route_theme_register,
            ROUTE_TEMPLATE_LIST: self._route_template_list,
            ROUTE_TEMPLATE_GET: self._route_template_get,
            ROUTE_TEMPLATE_REGISTER: self._route_template_register,
            ROUTE_TEMPLATE_REMOVE: self._route_template_remove,
            ROUTE_TEMPLATE_VALIDATE: self._route_template_validate,
            ROUTE_DOCUMENT_CREATE: self._route_document_create,
            ROUTE_DOCUMENT_GET: self._route_document_get,
            ROUTE_DOCUMENT_LIST: self._route_document_list,
            ROUTE_DOCUMENT_UPDATE: self._route_document_update,
            ROUTE_DOCUMENT_DELETE: self._route_document_delete,
            ROUTE_DOCUMENT_CLONE: self._route_document_clone,
            ROUTE_DOCUMENT_SECTION_ADD: self._route_document_section_add,
            ROUTE_DOCUMENT_SECTION_REMOVE: self._route_document_section_remove,
            ROUTE_DOCUMENT_OUTLINE: self._route_document_outline,
            ROUTE_DOCUMENT_PAGINATE: self._route_document_paginate,
            ROUTE_DOCUMENT_PAGE: self._route_document_page,
            ROUTE_DOCUMENT_RENDER: self._route_document_render,
            ROUTE_DOCUMENT_EXPORT: self._route_document_export,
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
                route=route,
            )
        values: object = {} if payload is None else payload
        if not isinstance(values, Mapping):
            return self.error_reply(
                code="invalid_request",
                message="Payload must be a mapping",
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
                route=route,
            )
        try:
            data = handler(values)
        except KeyError as error:
            return self.error_reply(
                code="not_found",
                message=f"Missing resource: {error.args[0] if error.args else 'unknown'}",
                status=STATUS_NOT_FOUND,
                request_id=identifier,
                route=route,
            )
        except ReportStudioError as error:
            return self.error_reply(
                code=error.code,
                message=error.message,
                status=_status_for(error.code),
                request_id=identifier,
                route=route,
                details={"issues": [issue.as_dict() for issue in error.issues]},
            )
        except StoreIntegrityError as error:
            return self.error_reply(
                code="store_integrity",
                message=str(error),
                status=STATUS_CONFLICT,
                request_id=identifier,
                route=route,
            )
        except (ValueError, TypeError) as error:
            return self.error_reply(
                code="invalid_request",
                message=str(error),
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
                route=route,
            )
        status = STATUS_CREATED if route in {ROUTE_DOCUMENT_CREATE} else STATUS_OK
        page, per_page, total = 1, 50, 0
        if _is_page_data(data):
            page = int(data["page"])
            per_page = int(data["per_page"])
            total = int(data["total"])
            data = data["items"]
        return self.success(
            data,
            request_id=identifier,
            route=route,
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
        route: str = "",
        status: int = STATUS_OK,
        page: int = 1,
        per_page: int = 50,
        total: int = 0,
    ) -> ApiReply:
        """Build a success reply carrying an ETag."""
        identifier = request_id or self.next_request_id()
        rendered = canonical_json(data)
        meta = ApiMeta(
            request_id=identifier,
            route=route,
            page=page,
            per_page=per_page,
            total=total,
            etag=etag_for(rendered),
            version=self.version,
        )
        envelope = ApiEnvelope(data=data, meta=meta)
        return ApiReply(status=status, body=envelope.as_dict())

    def error_reply(
        self,
        *,
        code: str,
        message: str,
        status: int,
        request_id: str = "",
        route: str = "",
        details: Mapping[str, Any] | None = None,
    ) -> ApiReply:
        """Build an error envelope."""
        identifier = request_id or self.next_request_id()
        error = ApiError(
            code=code,
            message=message,
            details={} if details is None else dict(details),
        )
        meta = ApiMeta(request_id=identifier, route=route, version=self.version)
        return ApiReply(status=status, body={"error": error.as_dict(), "meta": meta.as_dict()})

    # -- convenience wrappers -----------------------------------------
    def health(self) -> ApiReply:
        """Return the health report."""
        return self.handle(ROUTE_HEALTH)

    def themes(self) -> ApiReply:
        """List registered themes."""
        return self.handle(ROUTE_THEME_LIST)

    def theme(self, theme_id: str) -> ApiReply:
        """Read one theme."""
        return self.handle(ROUTE_THEME_GET, {"id": theme_id})

    def templates(self) -> ApiReply:
        """List registered templates."""
        return self.handle(ROUTE_TEMPLATE_LIST)

    def template(self, template_id: str) -> ApiReply:
        """Read one template."""
        return self.handle(ROUTE_TEMPLATE_GET, {"id": template_id})

    def documents(self, *, page: int = 1, per_page: int = 50) -> ApiReply:
        """List documents with pagination."""
        return self.handle(ROUTE_DOCUMENT_LIST, {"page": page, "per_page": per_page})

    def create_document(self, payload: Mapping[str, Any]) -> ApiReply:
        """Create a document."""
        return self.handle(ROUTE_DOCUMENT_CREATE, payload)

    def document(self, document_id: str) -> ApiReply:
        """Read one document."""
        return self.handle(ROUTE_DOCUMENT_GET, {"id": document_id})

    def update_document(self, document_id: str, patch: Mapping[str, Any]) -> ApiReply:
        """Patch a document."""
        return self.handle(ROUTE_DOCUMENT_UPDATE, {"id": document_id, "patch": patch})

    def delete_document(self, document_id: str) -> ApiReply:
        """Delete a document."""
        return self.handle(ROUTE_DOCUMENT_DELETE, {"id": document_id})

    def paginate(self, document_id: str) -> ApiReply:
        """Paginate a document."""
        return self.handle(ROUTE_DOCUMENT_PAGINATE, {"id": document_id})

    def outline(self, document_id: str) -> ApiReply:
        """Return a document outline."""
        return self.handle(ROUTE_DOCUMENT_OUTLINE, {"id": document_id})

    def render(self, document_id: str, *, include_bodies: bool = False) -> ApiReply:
        """Render a document."""
        return self.handle(
            ROUTE_DOCUMENT_RENDER,
            {"id": document_id, "include_bodies": include_bodies},
        )

    def export(self, document_id: str, format_name: str) -> ApiReply:
        """Export one format of a document."""
        return self.handle(
            ROUTE_DOCUMENT_EXPORT,
            {"id": document_id, "format": format_name},
        )

    # -- route implementations ----------------------------------------
    def _route_health(self, values: Mapping[str, Any]) -> dict[str, object]:
        return self.service.health_report()

    def _route_stats(self, values: Mapping[str, Any]) -> dict[str, object]:
        return self.service.stats()

    def _route_theme_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        themes = [theme.as_dict() for theme in self.service.themes()]
        return self._page_data(themes, 1, len(themes) or 1, len(themes))

    def _route_theme_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        theme_id = _required_string(values, "id")
        return self.service.theme(theme_id).as_dict()

    def _route_theme_register(self, values: Mapping[str, Any]) -> dict[str, object]:
        return self.service.register_theme(_mapping(values, "theme")).as_dict()

    def _route_template_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        page = _positive_int(values.get("page", 1), "page")
        per_page = _positive_int(values.get("per_page", 50), "per_page")
        templates = [template.as_dict() for template in self.service.templates()]
        start = (page - 1) * per_page
        return self._page_data(templates[start : start + per_page], page, per_page, len(templates))

    def _route_template_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        return self.service.template(_required_string(values, "id")).as_dict()

    def _route_template_register(self, values: Mapping[str, Any]) -> dict[str, object]:
        return self.service.register_template(_mapping(values, "template")).as_dict()

    def _route_template_remove(self, values: Mapping[str, Any]) -> dict[str, object]:
        template_id = _required_string(values, "id")
        return {"id": template_id, "removed": self.service.remove_template(template_id)}

    def _route_template_validate(self, values: Mapping[str, Any]) -> dict[str, object]:
        from redscribe.v6.report_studio.validation import validate_template

        report = validate_template(_mapping(values, "template"))
        return report.as_dict()

    def _route_document_create(self, values: Mapping[str, Any]) -> dict[str, object]:
        title = _required_string(values, "title")
        sections_raw = values.get("sections", ())
        appendix_raw = values.get("appendix", ())
        metadata_raw = values.get("metadata", {})
        layout_raw = values.get("layout")
        cover_raw = values.get("cover")
        document = self.service.create_document(
            title,
            template_id=str(values.get("template_id", DEFAULT_TEMPLATE_ID)),
            sections=_sections(sections_raw, "sections"),
            subtitle=str(values.get("subtitle", "")),
            author=str(values.get("author", "")),
            organization=str(values.get("organization", "")),
            classification=str(values.get("classification", "")),
            date_label=str(values.get("date_label", "")),
            theme_id=str(values.get("theme_id", "")),
            layout=PageLayout.from_dict(layout_raw) if isinstance(layout_raw, Mapping) else None,
            cover=CoverPage.from_dict(cover_raw) if isinstance(cover_raw, Mapping) else None,
            appendix=_sections(appendix_raw, "appendix"),
            metadata=_string_map(metadata_raw, "metadata"),
            include_cover=_optional_bool(values, "include_cover"),
            include_toc=_optional_bool(values, "include_toc"),
        )
        return document.as_dict()

    def _route_document_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        return self.service.document(_required_string(values, "id")).as_dict()

    def _route_document_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        page = _positive_int(values.get("page", 1), "page")
        per_page = _positive_int(values.get("per_page", 50), "per_page")
        documents = [document.summary() for document in self.service.documents()]
        start = (page - 1) * per_page
        return self._page_data(documents[start : start + per_page], page, per_page, len(documents))

    def _route_document_update(self, values: Mapping[str, Any]) -> dict[str, object]:
        document_id = _required_string(values, "id")
        patch = _mapping(values, "patch")
        return self.service.update_document(document_id, patch).as_dict()

    def _route_document_delete(self, values: Mapping[str, Any]) -> dict[str, object]:
        document_id = _required_string(values, "id")
        return {"id": document_id, "deleted": self.service.delete_document(document_id)}

    def _route_document_clone(self, values: Mapping[str, Any]) -> dict[str, object]:
        document_id = _required_string(values, "id")
        title = str(values.get("title", ""))
        return self.service.clone_document(document_id, title).as_dict()

    def _route_document_section_add(self, values: Mapping[str, Any]) -> dict[str, object]:
        document_id = _required_string(values, "id")
        section = Section.from_dict(_mapping(values, "section"))
        appendix = bool(values.get("appendix", False))
        return self.service.add_section(document_id, section, appendix=appendix).as_dict()

    def _route_document_section_remove(self, values: Mapping[str, Any]) -> dict[str, object]:
        document_id = _required_string(values, "id")
        section_id = _required_string(values, "section_id")
        return self.service.remove_section(document_id, section_id).as_dict()

    def _route_document_outline(self, values: Mapping[str, Any]) -> dict[str, object]:
        document_id = _required_string(values, "id")
        entries = self.service.outline(document_id)
        tree = self.service.outline_tree(document_id)
        return {"entries": [entry.as_dict() for entry in entries], "tree": list(tree)}

    def _route_document_paginate(self, values: Mapping[str, Any]) -> dict[str, object]:
        return self.service.paginate(_required_string(values, "id")).as_dict()

    def _route_document_page(self, values: Mapping[str, Any]) -> dict[str, object]:
        document_id = _required_string(values, "id")
        number = _positive_int(values.get("number", 1), "number")
        page = self.service.page(document_id, number)
        pagination = self.service.paginate(document_id)
        return {"page": page.as_dict(), "total_pages": pagination.page_count}

    def _route_document_render(self, values: Mapping[str, Any]) -> dict[str, object]:
        include_bodies = values.get("include_bodies", False)
        if not isinstance(include_bodies, bool):
            raise ValueError("include_bodies must be a boolean")
        rendered = self.service.render(_required_string(values, "id"))
        return rendered.as_dict(include_bodies=include_bodies)

    def _route_document_export(self, values: Mapping[str, Any]) -> dict[str, object]:
        document_id = _required_string(values, "id")
        format_name = _required_string(values, "format")
        body = self.service.export(document_id, format_name)
        return {"document_id": document_id, "format": format_name, "body": body}

    def _route_validate(self, values: Mapping[str, Any]) -> dict[str, object]:
        return self.service.validate_all()

    def _route_snapshot(self, values: Mapping[str, Any]) -> dict[str, object]:
        return self.service.snapshot()

    def _route_restore(self, values: Mapping[str, Any]) -> dict[str, object]:
        snapshot = _mapping(values, "snapshot")
        self.service.restore(snapshot)
        return {"restored": True, "documents": len(self.service.documents())}

    def _page_data(
        self,
        items: Sequence[object],
        page: int,
        per_page: int,
        total: int,
    ) -> dict[str, object]:
        return {
            "items": list(items),
            "page": page,
            "per_page": per_page,
            "total": total,
        }


def _is_page_data(value: object) -> TypeGuard[Mapping[str, Any]]:
    return isinstance(value, Mapping) and {"items", "page", "per_page", "total"} <= set(value)


def _request_number(request_id: str) -> int:
    tail = request_id.rsplit("-", 1)[-1]
    return int(tail) if tail.isdigit() else 0


def _positive_int(value: object, label: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(f"{label} must be a positive integer")
    return value


def _required_string(values: Mapping[str, Any], key: str) -> str:
    value = values.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} is required")
    return value


def _mapping(values: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    value = values.get(key)
    if not isinstance(value, Mapping):
        raise ValueError(f"{key} must be a mapping")
    return value


def _optional_bool(values: Mapping[str, Any], key: str) -> bool | None:
    value = values.get(key)
    if value is None:
        return None
    if not isinstance(value, bool):
        raise ValueError(f"{key} must be a boolean")
    return value


def _sections(raw: object, label: str) -> tuple[Section, ...]:
    if raw is None:
        return ()
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        raise ValueError(f"{label} must be a sequence")
    sections: list[Section] = []
    for entry in raw:
        if not isinstance(entry, Mapping):
            raise ValueError(f"{label} entries must be mappings")
        sections.append(Section.from_dict(entry))
    return tuple(sections)


def _string_map(raw: object, label: str) -> dict[str, str]:
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise ValueError(f"{label} must be a mapping")
    return {str(key): str(value) for key, value in raw.items()}


def api_error_from_report(
    api: ReportApi,
    report: ValidationReport,
    *,
    status: int = STATUS_UNPROCESSABLE,
    request_id: str = "",
) -> ApiReply:
    """Convert a validation report into an error reply."""
    issues = report.issues
    first = issues[0] if issues else None
    return api.error_reply(
        code=first.code if first is not None else "validation_failed",
        message=first.message if first is not None else "Validation failed",
        status=status,
        request_id=request_id,
        details={"issues": [issue.as_dict() for issue in issues]},
    )


def create_api(service: ReportStudioService | None = None) -> ReportApi:
    """Build an API facade over a fresh or provided service."""
    return ReportApi(service if service is not None else create_service())
