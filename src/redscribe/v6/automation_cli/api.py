"""Typed request/reply layer over the automation CLI service.

The router is framework-agnostic: callers hand it a route name and a plain
mapping payload, and always receive an :class:`ApiReply` with a stable status
code and either a success envelope (``data`` + ``meta``) or an error envelope
(``error`` + ``meta``). Request identifiers are monotonic integers rendered as
``req-000001`` so replies are reproducible.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from redscribe.v6.automation_cli.service import AutomationService, create_service
from redscribe.v6.automation_cli.storage import MacroStoreError
from redscribe.v6.automation_cli.types import (
    API_VERSION,
    ApiEnvelope,
    ApiErrorBody,
    ApiMeta,
    ApiReply,
    ValidationIssue,
    paginate,
    quote_etag,
)
from redscribe.v6.automation_cli.validation import ValidationReport

RouteHandler = Callable[[Mapping[str, Any]], object]

STATUS_OK = 200
STATUS_CREATED = 201
STATUS_BAD_REQUEST = 400
STATUS_NOT_FOUND = 404
STATUS_CONFLICT = 409
STATUS_UNPROCESSABLE = 422

ROUTE_DESCRIBE = "automation.describe"
ROUTE_HEALTH = "automation.health"
ROUTE_COMMANDS_LIST = "automation.commands.list"
ROUTE_COMMANDS_GET = "automation.commands.get"
ROUTE_COMMANDS_SEARCH = "automation.commands.search"
ROUTE_PARSE = "automation.parse"
ROUTE_PARSE_SCRIPT = "automation.parse.script"
ROUTE_COMPLETE = "automation.complete"
ROUTE_HELP = "automation.help"
ROUTE_FORMAT = "automation.format"
ROUTE_MACRO_LIST = "automation.macro.list"
ROUTE_MACRO_GET = "automation.macro.get"
ROUTE_MACRO_SAVE = "automation.macro.save"
ROUTE_MACRO_DELETE = "automation.macro.delete"
ROUTE_MACRO_EXPAND = "automation.macro.expand"
ROUTE_DISPATCH = "automation.dispatch"
ROUTE_SCRIPT_RUN = "automation.script.run"
ROUTE_CONTEXT = "automation.context"
ROUTE_CONTEXT_RESET = "automation.context.reset"
ROUTE_VALIDATE = "automation.validate"
ROUTE_VALIDATE_SCRIPT = "automation.validate.script"
ROUTE_SNAPSHOT = "automation.snapshot"
ROUTE_RESTORE = "automation.restore"

ROUTE_SUMMARIES: dict[str, str] = {
    ROUTE_DESCRIBE: "Manifest of commands, formats and macros",
    ROUTE_HEALTH: "Subsystem counts and validation status",
    ROUTE_COMMANDS_LIST: "List or filter command specifications",
    ROUTE_COMMANDS_GET: "Read one command specification",
    ROUTE_COMMANDS_SEARCH: "Fuzzy-search commands",
    ROUTE_PARSE: "Tokenize and parse one command line",
    ROUTE_PARSE_SCRIPT: "Parse every command in a script",
    ROUTE_COMPLETE: "Suggest completions for a prefix",
    ROUTE_HELP: "Render command help or the overview",
    ROUTE_FORMAT: "Render rows in an output format",
    ROUTE_MACRO_LIST: "List stored macros",
    ROUTE_MACRO_GET: "Read one macro",
    ROUTE_MACRO_SAVE: "Create or replace a macro",
    ROUTE_MACRO_DELETE: "Delete a macro",
    ROUTE_MACRO_EXPAND: "Expand a macro into invocations",
    ROUTE_DISPATCH: "Dry-run or apply one command",
    ROUTE_SCRIPT_RUN: "Dry-run or apply a script",
    ROUTE_CONTEXT: "Read the simulated context",
    ROUTE_CONTEXT_RESET: "Reset the simulated context",
    ROUTE_VALIDATE: "Validate the whole service",
    ROUTE_VALIDATE_SCRIPT: "Validate a script",
    ROUTE_SNAPSHOT: "Export a checksummed snapshot",
    ROUTE_RESTORE: "Restore macros and context from a snapshot",
}


@dataclass(frozen=True, slots=True)
class Page:
    """A page of route items with its pagination metadata."""

    items: tuple[object, ...]
    page: int = 1
    per_page: int = 50
    total: int = 0

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "items": list(self.items),
            "page": self.page,
            "per_page": self.per_page,
            "total": self.total,
        }


def _request_number(request_id: str) -> int:
    """Return the numeric suffix of a request id, or zero."""
    _, _, suffix = request_id.partition("-")
    return int(suffix) if suffix.isdigit() else 0


def _text(
    payload: Mapping[str, Any],
    key: str,
    *,
    default: str = "",
    required: bool = False,
) -> str:
    """Read a string field from a payload."""
    value = payload.get(key, default)
    if value is None:
        value = default
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string")
    if required and not value.strip():
        raise ValueError(f"{key} is required")
    return value


def _integer(
    payload: Mapping[str, Any],
    key: str,
    *,
    default: int,
    minimum: int = 1,
) -> int:
    """Read a bounded integer field from a payload."""
    value = payload.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{key} must be an integer")
    if value < minimum:
        raise ValueError(f"{key} must be >= {minimum}")
    return value


def _boolean(payload: Mapping[str, Any], key: str, *, default: bool) -> bool:
    """Read a boolean field from a payload."""
    value = payload.get(key, default)
    if not isinstance(value, bool):
        raise ValueError(f"{key} must be a boolean")
    return value


def _mapping(payload: Mapping[str, Any], key: str, *, required: bool = False) -> Mapping[str, Any]:
    """Read a mapping field from a payload."""
    value = payload.get(key)
    if value is None:
        if required:
            raise ValueError(f"{key} is required")
        return {}
    if not isinstance(value, Mapping):
        raise ValueError(f"{key} must be a mapping")
    return value


def _string_list(payload: Mapping[str, Any], key: str) -> tuple[str, ...]:
    """Read a list-of-strings field from a payload."""
    value = payload.get(key, [])
    if not isinstance(value, Sequence) or isinstance(value, str):
        raise ValueError(f"{key} must be a list of strings")
    if not all(isinstance(item, str) for item in value):
        raise ValueError(f"{key} must contain only strings")
    return tuple(value)


def api_error_from_report(
    report: ValidationReport,
    *,
    code: str = "validation_failed",
) -> ApiErrorBody:
    """Convert a validation report into a structured API error body."""
    first = report.first()
    return ApiErrorBody(
        code=code,
        message=first.message if first is not None else "Validation failed",
        details={"issues": [entry.as_dict() for entry in report.issues]},
        issues=report.issues,
    )


class AutomationApi:
    """A stateless router that delegates all work to a service."""

    def __init__(self, service: AutomationService, *, version: str = API_VERSION) -> None:
        self.service = service
        self.version = version
        self._counter = 0
        self._routes: dict[str, RouteHandler] = {
            ROUTE_DESCRIBE: self._route_describe,
            ROUTE_HEALTH: self._route_health,
            ROUTE_COMMANDS_LIST: self._route_commands_list,
            ROUTE_COMMANDS_GET: self._route_commands_get,
            ROUTE_COMMANDS_SEARCH: self._route_commands_search,
            ROUTE_PARSE: self._route_parse,
            ROUTE_PARSE_SCRIPT: self._route_parse_script,
            ROUTE_COMPLETE: self._route_complete,
            ROUTE_HELP: self._route_help,
            ROUTE_FORMAT: self._route_format,
            ROUTE_MACRO_LIST: self._route_macro_list,
            ROUTE_MACRO_GET: self._route_macro_get,
            ROUTE_MACRO_SAVE: self._route_macro_save,
            ROUTE_MACRO_DELETE: self._route_macro_delete,
            ROUTE_MACRO_EXPAND: self._route_macro_expand,
            ROUTE_DISPATCH: self._route_dispatch,
            ROUTE_SCRIPT_RUN: self._route_script_run,
            ROUTE_CONTEXT: self._route_context,
            ROUTE_CONTEXT_RESET: self._route_context_reset,
            ROUTE_VALIDATE: self._route_validate,
            ROUTE_VALIDATE_SCRIPT: self._route_validate_script,
            ROUTE_SNAPSHOT: self._route_snapshot,
            ROUTE_RESTORE: self._route_restore,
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
        """Build a success reply with a typed envelope."""
        meta = ApiMeta(
            request_id=request_id,
            version=self.version,
            page=page,
            per_page=per_page,
            total=total,
            etag=quote_etag(data),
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
        issues: Sequence[ValidationIssue] = (),
        details: Mapping[str, object] | None = None,
    ) -> ApiReply:
        """Build an error reply with a structured error body."""
        body = ApiErrorBody(
            code=code,
            message=message,
            details=dict(details or {}),
            issues=tuple(issues),
        )
        meta = ApiMeta(request_id=request_id, version=self.version, etag=quote_etag(body.as_dict()))
        return ApiReply(status=status, body={"error": body.as_dict(), "meta": meta.as_dict()})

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
            missing = error.args[0] if error.args else "unknown"
            return self.error_reply(
                code="not_found",
                message=f"Missing resource: {missing}",
                status=STATUS_NOT_FOUND,
                request_id=identifier,
            )
        except MacroStoreError as error:
            return self.error_reply(
                code=error.code,
                message=str(error),
                status=(STATUS_NOT_FOUND if error.code == "not_found" else STATUS_CONFLICT),
                request_id=identifier,
                issues=error.issues,
            )
        except (ValueError, TypeError) as error:
            return self.error_reply(
                code="invalid_request",
                message=str(error),
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        except RuntimeError as error:
            return self.error_reply(
                code="conflict",
                message=str(error),
                status=STATUS_CONFLICT,
                request_id=identifier,
            )
        status = STATUS_CREATED if route == ROUTE_MACRO_SAVE else STATUS_OK
        page, per_page, total = 1, 50, 0
        if isinstance(data, Page):
            page, per_page, total = data.page, data.per_page, data.total
            data = data.as_dict()
        return self.success(
            data,
            request_id=identifier,
            status=status,
            page=page,
            per_page=per_page,
            total=total,
        )

    def _route_describe(self, payload: Mapping[str, Any]) -> object:
        """Return the service manifest merged with the route manifest."""
        del payload
        return {**self.service.describe(), "routes": self.describe()["routes"]}

    def _route_health(self, payload: Mapping[str, Any]) -> object:
        """Return the service health report."""
        del payload
        return self.service.health()

    def _route_commands_list(self, payload: Mapping[str, Any]) -> object:
        """List command specifications with optional filtering."""
        query = _text(payload, "query")
        category = _text(payload, "category")
        page = _integer(payload, "page", default=1)
        per_page = _integer(payload, "per_page", default=20)
        specs = self.service.commands()
        if category:
            specs = tuple(spec for spec in specs if spec.category == category)
        if query:
            scores = {
                match.spec.name: match.score
                for match in self.service.search_commands(query, limit=max(len(specs), 1))
            }
            specs = tuple(spec for spec in specs if spec.name in scores)
            specs = tuple(sorted(specs, key=lambda spec: (-scores[spec.name], spec.name)))
        window, total = paginate(specs, page=page, per_page=per_page)
        return Page(
            items=tuple(spec.as_dict() for spec in window),
            page=page,
            per_page=per_page,
            total=total,
        )

    def _route_commands_get(self, payload: Mapping[str, Any]) -> object:
        """Return one command specification."""
        name = _text(payload, "name", required=True)
        spec = self.service.registry.resolve(name)
        if spec is None:
            raise KeyError(name)
        return spec.as_dict()

    def _route_commands_search(self, payload: Mapping[str, Any]) -> object:
        """Search commands by fuzzy query."""
        query = _text(payload, "query")
        limit = _integer(payload, "limit", default=10)
        return {
            "query": query,
            "matches": [
                {**match.as_dict(), "summary": match.spec.summary}
                for match in self.service.search_commands(query, limit=limit)
            ],
        }

    def _route_parse(self, payload: Mapping[str, Any]) -> object:
        """Tokenize and parse one command line."""
        argv = _text(payload, "argv", required=True)
        return self.service.parse(argv).as_dict()

    def _route_parse_script(self, payload: Mapping[str, Any]) -> object:
        """Parse every command in a script."""
        text = _text(payload, "text", required=True)
        return {"results": [result.as_dict() for result in self.service.parse_script(text)]}

    def _route_complete(self, payload: Mapping[str, Any]) -> object:
        """Suggest completions for a prefix."""
        argv = _text(payload, "argv")
        limit = _integer(payload, "limit", default=10)
        completions = self.service.complete(argv)[:limit]
        return {"argv": argv, "suggestions": [entry.as_dict() for entry in completions]}

    def _route_help(self, payload: Mapping[str, Any]) -> object:
        """Render help text or a structured help page."""
        command = _text(payload, "command")
        structured = _boolean(payload, "structured", default=False)
        if structured:
            return self.service.help_page(command).as_dict()
        width = _integer(payload, "width", default=80, minimum=20)
        return {"command": command, "text": self.service.help(command, width=width)}

    def _route_format(self, payload: Mapping[str, Any]) -> object:
        """Render rows in one of the supported formats."""
        headers = _string_list(payload, "headers")
        if not headers:
            raise ValueError("headers is required")
        raw_rows = payload.get("rows", [])
        if not isinstance(raw_rows, Sequence) or isinstance(raw_rows, str):
            raise ValueError("rows must be a list")
        rows: list[Sequence[object] | Mapping[str, object]] = []
        for entry in raw_rows:
            if isinstance(entry, Mapping):
                rows.append({str(key): value for key, value in entry.items()})
            elif isinstance(entry, Sequence) and not isinstance(entry, str):
                rows.append(tuple(entry))
            else:
                raise ValueError("each row must be a list or a mapping")
        output_format = _text(payload, "format", default="table")
        align = _string_list(payload, "align")
        max_width = _integer(payload, "max_width", default=0, minimum=0)
        text = self.service.format(
            headers,
            rows,
            output_format,
            align=align,
            max_width=max_width,
        )
        return {"format": output_format, "text": text, "rows": len(rows)}

    def _route_macro_list(self, payload: Mapping[str, Any]) -> object:
        """List stored macros with their revisions."""
        del payload
        macros = self.service.macros
        return {
            "macros": [macro.as_dict() for macro in macros],
            "count": len(macros),
            "revision": self.service.store.revision,
        }

    def _route_macro_get(self, payload: Mapping[str, Any]) -> object:
        """Return one macro."""
        name = _text(payload, "name", required=True)
        return self.service.store.require(name).as_dict()

    def _route_macro_save(self, payload: Mapping[str, Any]) -> object:
        """Store a macro definition."""
        raw = _mapping(payload, "macro", required=True)
        return self.service.define_macro(raw).as_dict()

    def _route_macro_delete(self, payload: Mapping[str, Any]) -> object:
        """Delete a macro."""
        name = _text(payload, "name", required=True)
        revision = self.service.delete_macro(name)
        if revision is None:
            raise KeyError(name)
        return revision.as_dict()

    def _route_macro_expand(self, payload: Mapping[str, Any]) -> object:
        """Expand a macro into invocations."""
        name = _text(payload, "name", required=True)
        raw_bindings = _mapping(payload, "bindings")
        bindings = {str(key): str(value) for key, value in raw_bindings.items()}
        return self.service.expand_macro(name, bindings).as_dict()

    def _route_dispatch(self, payload: Mapping[str, Any]) -> object:
        """Dispatch one command line in dry-run or apply mode."""
        argv = _text(payload, "argv", required=True)
        dry_run = _boolean(payload, "dry_run", default=True)
        return self.service.dispatch(argv, dry_run=dry_run).as_dict()

    def _route_script_run(self, payload: Mapping[str, Any]) -> object:
        """Dispatch a script in dry-run or apply mode."""
        text = _text(payload, "text", required=True)
        dry_run = _boolean(payload, "dry_run", default=True)
        report = self.service.dispatch_report(text, dry_run=dry_run)
        return report.as_dict()

    def _route_context(self, payload: Mapping[str, Any]) -> object:
        """Return the simulated context snapshot."""
        del payload
        return self.service.context_snapshot().as_dict()

    def _route_context_reset(self, payload: Mapping[str, Any]) -> object:
        """Reset the simulated context to the seeded demo data."""
        del payload
        return self.service.reset_context().as_dict()

    def _route_validate(self, payload: Mapping[str, Any]) -> object:
        """Validate the whole service."""
        del payload
        return self.service.validate().as_dict()

    def _route_validate_script(self, payload: Mapping[str, Any]) -> object:
        """Validate a script."""
        text = _text(payload, "text", required=True)
        return self.service.validate_script(text).as_dict()

    def _route_snapshot(self, payload: Mapping[str, Any]) -> object:
        """Return a checksummed service snapshot."""
        del payload
        return self.service.snapshot()

    def _route_restore(self, payload: Mapping[str, Any]) -> object:
        """Restore a service snapshot."""
        snapshot = _mapping(payload, "snapshot", required=True)
        restored = self.service.restore(snapshot)
        return {"restored": restored, "revision": self.service.store.revision}


def create_api(*, role: str = "analyst") -> AutomationApi:
    """Build an API over a fresh default service."""
    return AutomationApi(create_service(role=role))
