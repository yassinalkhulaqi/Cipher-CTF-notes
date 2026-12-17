"""Typed request/reply layer over the command-center service.

Every route returns data that is wrapped in a success envelope with monotonic
request ids and checksum-based ETags. Failures are mapped to stable codes and
HTTP-like statuses so a transport can be added without touching the routes.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, TypeGuard

from redscribe.v6.commands.keybindings import BindingConflict
from redscribe.v6.commands.macros import MacroError
from redscribe.v6.commands.registry import RegistryError
from redscribe.v6.commands.service import CommandCenterError, CommandCenterService
from redscribe.v6.commands.storage import StorageError
from redscribe.v6.commands.types import API_VERSION, Platform
from redscribe.v6.commands.validation import (
    validate_binding_payload,
    validate_command_payload,
    validate_invocation_payload,
    validate_macro_payload,
)
from redscribe.v6.foundation.types import (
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

ROUTE_HEALTH = "health"
ROUTE_COMMANDS_LIST = "commands.list"
ROUTE_COMMANDS_GET = "commands.get"
ROUTE_COMMANDS_SEARCH = "commands.search"
ROUTE_COMMANDS_REGISTER = "commands.register"
ROUTE_COMMANDS_ENABLE = "commands.enable"
ROUTE_COMMANDS_WHEN = "commands.when"
ROUTE_PALETTE_QUERY = "palette.query"
ROUTE_BINDINGS_MAP = "bindings.map"
ROUTE_BINDINGS_CONFLICTS = "bindings.conflicts"
ROUTE_BINDINGS_RESOLVE = "bindings.resolve"
ROUTE_MACROS_LIST = "macros.list"
ROUTE_MACROS_REGISTER = "macros.register"
ROUTE_MACROS_EXPAND = "macros.expand"
ROUTE_HISTORY_LIST = "history.list"
ROUTE_HISTORY_RECORD = "history.record"
ROUTE_DOCS_SHORTCUTS = "docs.shortcuts"
ROUTE_SNAPSHOT = "snapshot"
ROUTE_RESTORE = "restore"
ROUTE_VALIDATE = "validate"

ROUTE_SUMMARIES: dict[str, str] = {
    ROUTE_HEALTH: "Command-center counts and integrity",
    ROUTE_COMMANDS_LIST: "List registered commands",
    ROUTE_COMMANDS_GET: "Read one command",
    ROUTE_COMMANDS_SEARCH: "Fuzzy-search commands",
    ROUTE_COMMANDS_REGISTER: "Register a command",
    ROUTE_COMMANDS_ENABLE: "Enable or disable a command",
    ROUTE_COMMANDS_WHEN: "Replace a command when clause",
    ROUTE_PALETTE_QUERY: "Query the command palette",
    ROUTE_BINDINGS_MAP: "Shortcut map grouped by category",
    ROUTE_BINDINGS_CONFLICTS: "Detect keybinding conflicts",
    ROUTE_BINDINGS_RESOLVE: "Resolve a binding to a command",
    ROUTE_MACROS_LIST: "List registered macros",
    ROUTE_MACROS_REGISTER: "Register a macro chain",
    ROUTE_MACROS_EXPAND: "Expand a macro with inputs",
    ROUTE_HISTORY_LIST: "List invocation history",
    ROUTE_HISTORY_RECORD: "Record an invocation",
    ROUTE_DOCS_SHORTCUTS: "Render shortcut documentation",
    ROUTE_SNAPSHOT: "Export the command-center snapshot",
    ROUTE_RESTORE: "Restore a command-center snapshot",
    ROUTE_VALIDATE: "Validate commands, bindings and macros",
}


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
        """Return the envelope request id."""
        meta = self.body.get("meta")
        if isinstance(meta, Mapping):
            return str(meta.get("request_id", ""))
        return ""

    @property
    def etag(self) -> str:
        """Return the envelope entity tag."""
        meta = self.body.get("meta")
        if isinstance(meta, Mapping):
            return str(meta.get("etag", ""))
        return ""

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


class CommandCenterApi:
    """A stateless router that delegates every operation to the service."""

    def __init__(self, service: CommandCenterService, *, version: str = API_VERSION) -> None:
        self.service = service
        self.version = version
        self._counter = 0
        self._routes: dict[str, RouteHandler] = {
            ROUTE_HEALTH: self._route_health,
            ROUTE_COMMANDS_LIST: self._route_commands_list,
            ROUTE_COMMANDS_GET: self._route_commands_get,
            ROUTE_COMMANDS_SEARCH: self._route_commands_search,
            ROUTE_COMMANDS_REGISTER: self._route_commands_register,
            ROUTE_COMMANDS_ENABLE: self._route_commands_enable,
            ROUTE_COMMANDS_WHEN: self._route_commands_when,
            ROUTE_PALETTE_QUERY: self._route_palette_query,
            ROUTE_BINDINGS_MAP: self._route_bindings_map,
            ROUTE_BINDINGS_CONFLICTS: self._route_bindings_conflicts,
            ROUTE_BINDINGS_RESOLVE: self._route_bindings_resolve,
            ROUTE_MACROS_LIST: self._route_macros_list,
            ROUTE_MACROS_REGISTER: self._route_macros_register,
            ROUTE_MACROS_EXPAND: self._route_macros_expand,
            ROUTE_HISTORY_LIST: self._route_history_list,
            ROUTE_HISTORY_RECORD: self._route_history_record,
            ROUTE_DOCS_SHORTCUTS: self._route_docs_shortcuts,
            ROUTE_SNAPSHOT: self._route_snapshot,
            ROUTE_RESTORE: self._route_restore,
            ROUTE_VALIDATE: self._route_validate,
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
        except CommandCenterError as error:
            return self.error_reply(
                code=error.code,
                message=str(error),
                status=_status_for_code(error.code),
                request_id=identifier,
                details={"issues": [issue.as_dict() for issue in error.issues]},
            )
        except (MacroError, RegistryError, StorageError) as error:
            return self.error_reply(
                code="conflict",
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
        created_routes = {ROUTE_COMMANDS_REGISTER, ROUTE_MACROS_REGISTER}
        status = STATUS_CREATED if route in created_routes else STATUS_OK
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

    def commands_list(
        self,
        *,
        category: str = "",
        include_hidden: bool = False,
        page: int = 1,
        per_page: int = 50,
    ) -> ApiReply:
        """List commands with pagination."""
        return self.handle(
            ROUTE_COMMANDS_LIST,
            {
                "category": category,
                "include_hidden": include_hidden,
                "page": page,
                "per_page": per_page,
            },
        )

    def commands_get(self, command_id: str) -> ApiReply:
        """Read one command."""
        return self.handle(ROUTE_COMMANDS_GET, {"id": command_id})

    def commands_search(self, query: str, *, limit: int = 20) -> ApiReply:
        """Search commands."""
        return self.handle(ROUTE_COMMANDS_SEARCH, {"query": query, "limit": limit})

    def commands_register(self, command: Mapping[str, Any]) -> ApiReply:
        """Register a command."""
        return self.handle(ROUTE_COMMANDS_REGISTER, {"command": command})

    def commands_enable(self, command_id: str, enabled: bool) -> ApiReply:
        """Toggle a command."""
        return self.handle(ROUTE_COMMANDS_ENABLE, {"id": command_id, "enabled": enabled})

    def commands_when(self, command_id: str, when: str) -> ApiReply:
        """Replace a command when clause."""
        return self.handle(ROUTE_COMMANDS_WHEN, {"id": command_id, "when": when})

    def palette_query(self, query: str = "", *, limit: int = 20) -> ApiReply:
        """Query the command palette."""
        return self.handle(ROUTE_PALETTE_QUERY, {"query": query, "limit": limit})

    def bindings_map(self, platform: str = "linux") -> ApiReply:
        """Return the shortcut map."""
        return self.handle(ROUTE_BINDINGS_MAP, {"platform": platform})

    def bindings_conflicts(self, platform: str = "linux") -> ApiReply:
        """Return keybinding conflicts."""
        return self.handle(ROUTE_BINDINGS_CONFLICTS, {"platform": platform})

    def bindings_resolve(self, binding: str, platform: str = "linux") -> ApiReply:
        """Resolve a binding to a command."""
        return self.handle(ROUTE_BINDINGS_RESOLVE, {"binding": binding, "platform": platform})

    def macros_list(self) -> ApiReply:
        """List macros."""
        return self.handle(ROUTE_MACROS_LIST)

    def macros_register(self, macro: Mapping[str, Any]) -> ApiReply:
        """Register a macro."""
        return self.handle(ROUTE_MACROS_REGISTER, {"macro": macro})

    def macros_expand(self, name: str, inputs: Mapping[str, str] | None = None) -> ApiReply:
        """Expand a macro."""
        return self.handle(ROUTE_MACROS_EXPAND, {"name": name, "inputs": dict(inputs or {})})

    def history_list(self, *, limit: int = 50, page: int = 1, per_page: int = 50) -> ApiReply:
        """List invocation history."""
        return self.handle(
            ROUTE_HISTORY_LIST,
            {"limit": limit, "page": page, "per_page": per_page},
        )

    def history_record(self, invocation: Mapping[str, Any]) -> ApiReply:
        """Record an invocation."""
        return self.handle(ROUTE_HISTORY_RECORD, {"invocation": invocation})

    def docs_shortcuts(self, platform: str = "linux", style: str = "markdown") -> ApiReply:
        """Render shortcut documentation."""
        return self.handle(ROUTE_DOCS_SHORTCUTS, {"platform": platform, "style": style})

    def snapshot(self) -> ApiReply:
        """Export the snapshot."""
        return self.handle(ROUTE_SNAPSHOT)

    def restore(self, snapshot: Mapping[str, Any]) -> ApiReply:
        """Restore a snapshot."""
        return self.handle(ROUTE_RESTORE, {"snapshot": snapshot})

    def validate(self) -> ApiReply:
        """Validate the command center."""
        return self.handle(ROUTE_VALIDATE)

    def _route_health(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Health route implementation."""
        return self.service.health_report()

    def _route_commands_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Command list route implementation."""
        page = _positive_int(values.get("page", 1), "page")
        per_page = _positive_int(values.get("per_page", 50), "per_page")
        category = str(values.get("category", "")).strip()
        include_hidden = bool(values.get("include_hidden", False))
        commands = [
            command
            for command in self.service.registry.all()
            if (include_hidden or not command.hidden)
            and (not category or command.category.casefold() == category.casefold())
        ]
        start = (page - 1) * per_page
        return _page_data(
            [command.as_dict() for command in commands[start : start + per_page]],
            page,
            per_page,
            len(commands),
        )

    def _route_commands_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Command read route implementation."""
        return self.service.command(str(values.get("id", ""))).as_dict()

    def _route_commands_search(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Command search route implementation."""
        query = str(values.get("query", ""))
        limit = _positive_int(values.get("limit", 20), "limit")
        context = values.get("context")
        if context is not None and not isinstance(context, Mapping):
            raise ValueError("Context must be a mapping")
        matches = self.service.search(query, context=context, limit=limit)
        return _page_data([match.as_dict() for match in matches], 1, limit, len(matches))

    def _route_commands_register(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Command registration route implementation."""
        raw = values.get("command")
        if not isinstance(raw, Mapping):
            raise ValueError("Command payload must be a mapping")
        report = validate_command_payload(raw)
        if not report.ok:
            _raise_report(report, "invalid_command")
        return self.service.register_command(raw).as_dict()

    def _route_commands_enable(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Command toggle route implementation."""
        enabled = values.get("enabled")
        if not isinstance(enabled, bool):
            raise ValueError("Enabled must be a boolean")
        return self.service.set_enabled(str(values.get("id", "")), enabled).as_dict()

    def _route_commands_when(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Command when-clause route implementation."""
        when = values.get("when")
        if not isinstance(when, str):
            raise ValueError("When clause must be text")
        return self.service.set_when(str(values.get("id", "")), when).as_dict()

    def _route_palette_query(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Palette route implementation."""
        query = str(values.get("query", ""))
        limit = _positive_int(values.get("limit", 20), "limit")
        context = values.get("context")
        if context is not None and not isinstance(context, Mapping):
            raise ValueError("Context must be a mapping")
        return self.service.palette(query, context=context, limit=limit)

    def _route_bindings_map(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Shortcut map route implementation."""
        platform = Platform.parse(str(values.get("platform", "linux")))
        groups = self.service.registry.shortcut_map(platform)
        return {
            "platform": platform.value,
            "groups": [group.as_dict() for group in groups],
            "total": sum(len(group.entries) for group in groups),
        }

    def _route_bindings_conflicts(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Binding conflict route implementation."""
        platform = Platform.parse(str(values.get("platform", "linux")))
        conflicts = self.service.registry.conflicts(platform)
        return {
            "platform": platform.value,
            "conflicts": [conflict.as_dict() for conflict in conflicts],
            "total": len(conflicts),
        }

    def _route_bindings_resolve(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Binding resolution route implementation."""
        payload = {"binding": values.get("binding"), "platform": values.get("platform", "linux")}
        report = validate_binding_payload(payload)
        if not report.ok:
            _raise_report(report, "invalid_binding")
        platform = Platform.parse(str(payload["platform"]))
        command = self.service.registry.resolve_binding(str(payload["binding"]), platform)
        if command is None:
            raise KeyError(str(payload["binding"]))
        return {
            "binding": str(payload["binding"]),
            "platform": platform.value,
            "command": command.as_dict(),
        }

    def _route_macros_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Macro list route implementation."""
        macros = self.service.macros.all()
        return {"macros": [macro.as_dict() for macro in macros], "total": len(macros)}

    def _route_macros_register(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Macro registration route implementation."""
        raw = values.get("macro")
        if not isinstance(raw, Mapping):
            raise ValueError("Macro payload must be a mapping")
        report = validate_macro_payload(raw)
        if not report.ok:
            _raise_report(report, "invalid_macro")
        return self.service.register_macro(raw).as_dict()

    def _route_macros_expand(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Macro expansion route implementation."""
        inputs = values.get("inputs", {})
        if not isinstance(inputs, Mapping):
            raise ValueError("Macro inputs must be a mapping")
        steps = self.service.expand_macro(
            str(values.get("name", "")),
            {str(key): str(value) for key, value in inputs.items()},
        )
        return {"name": str(values.get("name", "")), "steps": [step.as_dict() for step in steps]}

    def _route_history_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        """History list route implementation."""
        page = _positive_int(values.get("page", 1), "page")
        per_page = _positive_int(values.get("per_page", 50), "per_page")
        limit = values.get("limit", per_page * page)
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
            raise ValueError("limit must be a non-negative integer")
        entries = self.service.history_entries(limit)
        start = (page - 1) * per_page
        return _page_data(
            [record.as_dict() for record in entries[start : start + per_page]],
            page,
            per_page,
            len(self.service.history),
        )

    def _route_history_record(self, values: Mapping[str, Any]) -> dict[str, object]:
        """History record route implementation."""
        raw = values.get("invocation")
        if not isinstance(raw, Mapping):
            raise ValueError("Invocation payload must be a mapping")
        report = validate_invocation_payload(raw)
        if not report.ok:
            _raise_report(report, "invalid_invocation")
        arguments = raw.get("arguments", {})
        if not isinstance(arguments, Mapping):
            raise ValueError("Arguments must be a mapping")
        record = self.service.record_invocation(
            str(raw.get("command_id", "")),
            arguments=dict(arguments),
            status=str(raw.get("status", "ok")),
            source=str(raw.get("source", "api")),
        )
        return record.as_dict()

    def _route_docs_shortcuts(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Shortcut documentation route implementation."""
        platform = Platform.parse(str(values.get("platform", "linux")))
        style = str(values.get("style", "markdown")).strip().casefold()
        if style not in {"markdown", "text"}:
            raise ValueError(f"Unsupported documentation style: {style}")
        text = self.service.registry.render_shortcuts(platform, style=style)
        return {"platform": platform.value, "style": style, "text": text}

    def _route_snapshot(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Snapshot route implementation."""
        return self.service.snapshot()

    def _route_restore(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Restore route implementation."""
        raw = values.get("snapshot")
        if not isinstance(raw, Mapping):
            raise ValueError("Snapshot payload must be a mapping")
        self.service.restore(raw)
        return {"restored": True, "commands": len(self.service.registry)}

    def _route_validate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Validation route implementation."""
        return self.service.validate().as_dict()


def _raise_report(report: ValidationReport, code: str) -> None:
    """Raise a structured service error from a validation report."""
    first = report.first()
    raise CommandCenterError(
        code,
        first.message if first is not None else "Validation failed",
        report.issues,
    )


def _status_for_code(code: str) -> int:
    """Map a service error code onto an HTTP-like status."""
    if code in {"unknown_command", "not_found"}:
        return STATUS_NOT_FOUND
    if code in {
        "invalid_command",
        "invalid_macro",
        "invalid_arguments",
        "invalid_binding",
        "invalid_invocation",
    }:
        return STATUS_BAD_REQUEST
    if code in {"command_disabled", "when_blocked", "macro_cycle"}:
        return STATUS_CONFLICT
    if code in {"invalid_snapshot"}:
        return STATUS_UNPROCESSABLE
    return STATUS_CONFLICT


def _is_page_data(value: object) -> TypeGuard[Mapping[str, Any]]:
    """Return whether a route result carries pagination metadata."""
    return isinstance(value, Mapping) and {"items", "page", "per_page", "total"} <= set(value)


def _page_data(
    items: list[object],
    page: int,
    per_page: int,
    total: int,
) -> dict[str, object]:
    """Build paginated route data."""
    return {"items": items, "page": page, "per_page": per_page, "total": total}


def _positive_int(value: object, label: str) -> int:
    """Parse a positive integer parameter."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(f"{label} must be a positive integer")
    return value


def _request_number(request_id: str) -> int:
    """Return the numeric component of a request id."""
    tail = request_id.rsplit("-", 1)[-1]
    return int(tail) if tail.isdigit() else 0


def _hash_tag(text: str) -> str:
    """Build a short entity tag for a payload."""
    import hashlib

    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]
    return f'W/"{digest}"'


def api_error_from_report(
    api: CommandCenterApi,
    report: ValidationReport,
    *,
    status: int = STATUS_BAD_REQUEST,
    request_id: str = "",
) -> ApiReply:
    """Convert a validation report into an error reply."""
    issues: tuple[ValidationIssue, ...] = report.issues
    first = issues[0] if issues else None
    return api.error_reply(
        code=first.code if first is not None else "validation_failed",
        message=first.message if first is not None else "Validation failed",
        status=status,
        request_id=request_id,
        details={"issues": [issue.as_dict() for issue in issues]},
    )


def conflict_payload(conflicts: tuple[BindingConflict, ...]) -> list[dict[str, object]]:
    """Render binding conflicts for a reply payload."""
    return [conflict.as_dict() for conflict in conflicts]
