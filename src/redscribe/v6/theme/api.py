"""Typed request/reply layer over the theme service.

Every route returns an envelope: a success body ``{"data": ..., "meta": ...}``
or an error body ``{"error": {...}, "meta": ...}``. Request ids are monotonic
(``theme-000001``) and ETags are SHA-256 tags over canonical JSON, mirroring the
v6 platform foundation.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.foundation.types import (
    API_VERSION,
    ApiEnvelope,
    ApiError,
    ApiMeta,
)
from redscribe.v6.foundation.validation import compute_checksum
from redscribe.v6.theme.motion import resolve_motion
from redscribe.v6.theme.service import ThemeError, ThemeService, default_service
from redscribe.v6.theme.storage import StorageError
from redscribe.v6.theme.types import ThemeMode
from redscribe.v6.theme.validation import theme_from_payload

RouteHandler = Callable[[Mapping[str, Any]], object]

STATUS_OK = 200
STATUS_CREATED = 201
STATUS_BAD_REQUEST = 400
STATUS_NOT_FOUND = 404
STATUS_CONFLICT = 409
STATUS_UNPROCESSABLE = 422
STATUS_INTERNAL = 500

ROUTE_HEALTH = "theme.health"
ROUTE_TOKENS = "theme.tokens"
ROUTE_PALETTE = "theme.palette"
ROUTE_DERIVE = "theme.derive"
ROUTE_CONTRAST = "theme.contrast"
ROUTE_CSS = "theme.css"
ROUTE_MANIFEST_GET = "theme.manifest.get"
ROUTE_MANIFEST_PUT = "theme.manifest.put"
ROUTE_LIST = "theme.list"
ROUTE_GET = "theme.get"
ROUTE_REGISTER = "theme.register"
ROUTE_ACTIVATE = "theme.activate"
ROUTE_DENSITY_SET = "theme.density.set"
ROUTE_MOTION_RESOLVE = "theme.motion.resolve"
ROUTE_MOTION_SET = "theme.motion.set"
ROUTE_DIFF = "theme.diff"
ROUTE_REVISIONS = "theme.revisions"
ROUTE_ROLLBACK = "theme.rollback"
ROUTE_SNAPSHOT = "theme.snapshot"
ROUTE_VALIDATE = "theme.validate"

ROUTE_SUMMARIES: dict[str, str] = {
    ROUTE_HEALTH: "Subsystem counts and integrity",
    ROUTE_TOKENS: "Read a theme's token set",
    ROUTE_PALETTE: "Derive a palette with contrast audit",
    ROUTE_DERIVE: "Derive and register a theme from a seed",
    ROUTE_CONTRAST: "Audit a theme's contrast pairs",
    ROUTE_CSS: "Render custom properties for a theme",
    ROUTE_MANIFEST_GET: "Export the JSON manifest of a theme",
    ROUTE_MANIFEST_PUT: "Import a JSON manifest",
    ROUTE_LIST: "List registered themes",
    ROUTE_GET: "Read one theme",
    ROUTE_REGISTER: "Register a theme revision",
    ROUTE_ACTIVATE: "Activate a theme",
    ROUTE_DENSITY_SET: "Switch density mode",
    ROUTE_MOTION_RESOLVE: "Resolve motion under a policy",
    ROUTE_MOTION_SET: "Switch motion policy",
    ROUTE_DIFF: "Diff two themes",
    ROUTE_REVISIONS: "List a theme's revisions",
    ROUTE_ROLLBACK: "Restore an old revision",
    ROUTE_SNAPSHOT: "Export the service snapshot",
    ROUTE_VALIDATE: "Validate the active theme and registry",
}

ERROR_STATUS: dict[str, int] = {
    "not_found": STATUS_NOT_FOUND,
    "invalid_request": STATUS_BAD_REQUEST,
    "invalid_theme": STATUS_UNPROCESSABLE,
    "invalid_manifest": STATUS_UNPROCESSABLE,
    "invalid_seed": STATUS_BAD_REQUEST,
    "invalid_density": STATUS_BAD_REQUEST,
    "invalid_motion": STATUS_BAD_REQUEST,
    "invalid_snapshot": STATUS_BAD_REQUEST,
    "storage_error": STATUS_CONFLICT,
    "unknown_route": STATUS_NOT_FOUND,
}


@dataclass(frozen=True, slots=True)
class ThemeReply:
    """A status code paired with an envelope body."""

    status: int
    body: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not 100 <= self.status <= 599:
            raise ValueError(f"Invalid status: {self.status}")
        if not isinstance(self.body, Mapping):
            raise ValueError("Reply body must be a mapping")
        object.__setattr__(self, "body", dict(self.body))

    @property
    def ok(self) -> bool:
        """Return whether the reply is a success."""
        return 200 <= self.status < 300

    @property
    def request_id(self) -> str:
        """Return the envelope request id."""
        meta = self.body.get("meta")
        return str(meta.get("request_id", "")) if isinstance(meta, Mapping) else ""

    @property
    def etag(self) -> str:
        """Return the envelope ETag."""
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


def _request_number(request_id: str) -> int:
    """Extract the trailing integer of a request id."""
    digits = "".join(char for char in request_id if char.isdigit())
    return int(digits) if digits else 0


def _text(values: Mapping[str, Any], key: str, default: str = "") -> str:
    """Read an optional string field."""
    raw = values.get(key, default)
    if raw is None:
        return default
    if not isinstance(raw, str):
        raise ThemeError("invalid_request", f"{key} must be a string")
    return raw


def _required_text(values: Mapping[str, Any], key: str) -> str:
    """Read a required non-blank string field."""
    text = _text(values, key)
    if not text:
        raise ThemeError("invalid_request", f"Missing required field: {key}")
    return text


def _integer(values: Mapping[str, Any], key: str, default: int = 0) -> int:
    """Read an optional integer field."""
    raw = values.get(key, default)
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ThemeError("invalid_request", f"{key} must be an integer")
    return raw


def _boolean(values: Mapping[str, Any], key: str, default: bool = False) -> bool:
    """Read an optional boolean field."""
    raw = values.get(key, default)
    if not isinstance(raw, bool):
        raise ThemeError("invalid_request", f"{key} must be a boolean")
    return raw


def api_error_from_report(report: object, code: str = "invalid_request") -> ApiError:
    """Render a validation report as an API error body."""
    issues = getattr(report, "issues", ())
    return ApiError(
        code=code,
        message="Validation failed",
        details={
            "issues": [
                issue.as_dict() if hasattr(issue, "as_dict") else {"message": str(issue)}
                for issue in issues
            ]
        },
    )


class ThemeApi:
    """A stateless router over a :class:`ThemeService`."""

    def __init__(self, service: ThemeService | None = None, *, version: str = API_VERSION) -> None:
        self.service = service if service is not None else default_service()
        self.version = version
        self._counter = 0
        self._routes: dict[str, RouteHandler] = {
            ROUTE_HEALTH: self._route_health,
            ROUTE_TOKENS: self._route_tokens,
            ROUTE_PALETTE: self._route_palette,
            ROUTE_DERIVE: self._route_derive,
            ROUTE_CONTRAST: self._route_contrast,
            ROUTE_CSS: self._route_css,
            ROUTE_MANIFEST_GET: self._route_manifest_get,
            ROUTE_MANIFEST_PUT: self._route_manifest_put,
            ROUTE_LIST: self._route_list,
            ROUTE_GET: self._route_get,
            ROUTE_REGISTER: self._route_register,
            ROUTE_ACTIVATE: self._route_activate,
            ROUTE_DENSITY_SET: self._route_density_set,
            ROUTE_MOTION_RESOLVE: self._route_motion_resolve,
            ROUTE_MOTION_SET: self._route_motion_set,
            ROUTE_DIFF: self._route_diff,
            ROUTE_REVISIONS: self._route_revisions,
            ROUTE_ROLLBACK: self._route_rollback,
            ROUTE_SNAPSHOT: self._route_snapshot,
            ROUTE_VALIDATE: self._route_validate,
        }

    def routes(self) -> tuple[str, ...]:
        """Return route names in sorted order."""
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
        """Return the next monotonic request id."""
        self._counter += 1
        return f"theme-{self._counter:06d}"

    def handle(
        self,
        route: str,
        payload: object | None = None,
        *,
        request_id: str = "",
    ) -> ThemeReply:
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
        raw_payload: object = {} if payload is None else payload
        if not isinstance(raw_payload, Mapping):
            return self.error_reply(
                code="invalid_request",
                message="Payload must be a mapping",
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        values: Mapping[str, Any] = raw_payload
        try:
            data = handler(values)
        except ThemeError as error:
            details = (
                {
                    "issues": [
                        issue.as_dict() if hasattr(issue, "as_dict") else {"message": str(issue)}
                        for issue in error.issues
                    ]
                }
                if error.issues
                else None
            )
            return self.error_reply(
                code=error.code,
                message=str(error),
                status=ERROR_STATUS.get(error.code, STATUS_BAD_REQUEST),
                request_id=identifier,
                details=details,
            )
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
        except StorageError as error:
            return self.error_reply(
                code="storage_error",
                message=str(error),
                status=STATUS_CONFLICT,
                request_id=identifier,
            )
        status = STATUS_CREATED if route in {ROUTE_REGISTER, ROUTE_MANIFEST_PUT} else STATUS_OK
        return self.success(data, request_id=identifier, status=status)

    def success(
        self,
        data: object,
        *,
        request_id: str = "",
        status: int = STATUS_OK,
    ) -> ThemeReply:
        """Build a success reply with an ETag."""
        identifier = request_id or self.next_request_id()
        meta = ApiMeta(request_id=identifier, version=self.version).with_etag(
            compute_checksum(data)
        )
        return ThemeReply(status=status, body=ApiEnvelope(data=data, meta=meta).as_dict())

    def error_reply(
        self,
        *,
        code: str,
        message: str,
        status: int,
        request_id: str = "",
        details: Mapping[str, Any] | None = None,
    ) -> ThemeReply:
        """Build an error envelope."""
        identifier = request_id or self.next_request_id()
        error = ApiError(code=code, message=message, details={} if details is None else details)
        meta = ApiMeta(request_id=identifier, version=self.version)
        return ThemeReply(status=status, body={"error": error.as_dict(), "meta": meta.as_dict()})

    def health(self) -> ThemeReply:
        """Return the health report."""
        return self.handle(ROUTE_HEALTH)

    def tokens(self, theme_id: str | None = None) -> ThemeReply:
        """Read a theme's tokens."""
        return self.handle(ROUTE_TOKENS, {} if theme_id is None else {"theme": theme_id})

    def palette(self, theme_id: str | None = None) -> ThemeReply:
        """Derive a palette with its contrast audit."""
        return self.handle(ROUTE_PALETTE, {} if theme_id is None else {"theme": theme_id})

    def derive(self, seed: str, mode: str = "dark", name: str = "") -> ThemeReply:
        """Derive and register a theme."""
        return self.handle(ROUTE_DERIVE, {"seed": seed, "mode": mode, "name": name})

    def contrast(self, theme_id: str | None = None) -> ThemeReply:
        """Audit a theme's contrast."""
        return self.handle(ROUTE_CONTRAST, {} if theme_id is None else {"theme": theme_id})

    def css(self, theme_id: str | None = None, selector: str = ":root") -> ThemeReply:
        """Render a theme stylesheet."""
        payload: dict[str, Any] = {"selector": selector}
        if theme_id is not None:
            payload["theme"] = theme_id
        return self.handle(ROUTE_CSS, payload)

    def manifest(self, theme_id: str | None = None) -> ThemeReply:
        """Export a theme manifest."""
        return self.handle(ROUTE_MANIFEST_GET, {} if theme_id is None else {"theme": theme_id})

    def import_manifest(self, manifest: object) -> ThemeReply:
        """Import a manifest mapping or JSON string."""
        return self.handle(ROUTE_MANIFEST_PUT, {"manifest": manifest})

    def list_themes(self) -> ThemeReply:
        """List registered themes."""
        return self.handle(ROUTE_LIST)

    def get(self, theme_id: str) -> ThemeReply:
        """Read one theme."""
        return self.handle(ROUTE_GET, {"theme": theme_id})

    def register(self, theme: Mapping[str, Any]) -> ThemeReply:
        """Register a theme payload."""
        return self.handle(ROUTE_REGISTER, {"theme": theme})

    def activate(self, theme_id: str) -> ThemeReply:
        """Activate a theme."""
        return self.handle(ROUTE_ACTIVATE, {"theme": theme_id})

    def set_density(self, density: str) -> ThemeReply:
        """Switch density."""
        return self.handle(ROUTE_DENSITY_SET, {"density": density})

    def resolve_motion(self, policy: str | None = None) -> ThemeReply:
        """Resolve motion under a policy without persisting it."""
        return self.handle(ROUTE_MOTION_RESOLVE, {} if policy is None else {"policy": policy})

    def set_motion(self, motion: str) -> ThemeReply:
        """Switch motion policy."""
        return self.handle(ROUTE_MOTION_SET, {"motion": motion})

    def diff(self, base: str, target: str) -> ThemeReply:
        """Diff two themes."""
        return self.handle(ROUTE_DIFF, {"base": base, "target": target})

    def revisions(self, theme_id: str) -> ThemeReply:
        """List a theme's revisions."""
        return self.handle(ROUTE_REVISIONS, {"theme": theme_id})

    def rollback(self, theme_id: str, revision: int) -> ThemeReply:
        """Roll a theme back to an old revision."""
        return self.handle(ROUTE_ROLLBACK, {"theme": theme_id, "revision": revision})

    def snapshot(self) -> ThemeReply:
        """Export the service snapshot."""
        return self.handle(ROUTE_SNAPSHOT)

    def validate(self) -> ThemeReply:
        """Validate the active theme and registry."""
        return self.handle(ROUTE_VALIDATE)

    def _route_health(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Health route implementation."""
        return self.service.health()

    def _route_tokens(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Token route implementation."""
        theme_id = _text(values, "theme") or None
        theme = self.service.theme(theme_id)
        return {"theme": theme.theme_id, "tokens": theme.tokens.as_dict()}

    def _route_palette(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Palette route implementation."""
        theme_id = _text(values, "theme") or None
        return self.service.palette_payload(theme_id)

    def _route_derive(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Derive route implementation."""
        seed = _required_text(values, "seed")
        mode = _text(values, "mode", ThemeMode.DARK.value)
        name = _text(values, "name")
        theme = self.service.derive(seed, mode, name, register=_boolean(values, "register", True))
        return theme.as_dict()

    def _route_contrast(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Contrast route implementation."""
        theme_id = _text(values, "theme") or None
        return self.service.contrast(theme_id).as_dict()

    def _route_css(self, values: Mapping[str, Any]) -> dict[str, object]:
        """CSS route implementation."""
        theme_id = _text(values, "theme") or None
        selector = _text(values, "selector", ":root")
        return {
            "selector": selector,
            "css": self.service.stylesheet(theme_id, selector),
        }

    def _route_manifest_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Manifest export route implementation."""
        theme_id = _text(values, "theme") or None
        manifest = self.service.manifest(theme_id)
        return {"manifest": manifest.as_dict(checksum=self.service.checksum(theme_id))}

    def _route_manifest_put(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Manifest import route implementation."""
        raw = values.get("manifest")
        if raw is None:
            raise ThemeError("invalid_manifest", "Missing required field: manifest")
        if not isinstance(raw, (str, Mapping)):
            raise ThemeError("invalid_manifest", "manifest must be JSON text or a mapping")
        theme = self.service.import_manifest(raw)
        return theme.as_dict()

    def _route_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        """List route implementation."""
        return {
            "themes": [summary.as_dict() for summary in self.service.themes()],
            "active": self.service.active_id,
        }

    def _route_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Get route implementation."""
        return self.service.theme(_required_text(values, "theme")).as_dict()

    def _route_register(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Register route implementation."""
        raw = values.get("theme")
        if not isinstance(raw, Mapping):
            raise ThemeError("invalid_theme", "theme must be a mapping")
        theme, report = theme_from_payload(raw)
        if theme is None or not report.ok:
            raise ThemeError("invalid_theme", "Theme failed validation", report.issues)
        stored = self.service.register(theme, label=_text(values, "label", "api"))
        return {"theme": stored.theme.as_dict(), "revision": stored.revision}

    def _route_activate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Activate route implementation."""
        return self.service.activate(_required_text(values, "theme")).as_dict()

    def _route_density_set(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Density route implementation."""
        density = _required_text(values, "density")
        theme = self.service.set_density(density)
        return {"theme": theme.as_dict(), "profile": self.service.density_profile().as_dict()}

    def _route_motion_resolve(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Motion resolve route implementation."""
        policy = _text(values, "policy")
        if policy:
            return resolve_motion(policy).as_dict()
        return self.service.motion_plan().as_dict()

    def _route_motion_set(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Motion set route implementation."""
        theme = self.service.set_motion_policy(_required_text(values, "motion"))
        return {"theme": theme.as_dict(), "plan": self.service.motion_plan().as_dict()}

    def _route_diff(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Diff route implementation."""
        base = _required_text(values, "base")
        target = _required_text(values, "target")
        return self.service.diff(base, target).as_dict()

    def _route_revisions(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Revisions route implementation."""
        theme_id = _required_text(values, "theme")
        return {
            "theme": theme_id,
            "revisions": [revision.as_dict() for revision in self.service.revisions(theme_id)],
        }

    def _route_rollback(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Rollback route implementation."""
        theme_id = _required_text(values, "theme")
        if "revision" not in values:
            raise ThemeError("invalid_request", "Missing required field: revision")
        revision = _integer(values, "revision")
        stored = self.service.rollback(theme_id, revision)
        return {"theme": stored.theme.as_dict(), "revision": stored.revision}

    def _route_snapshot(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Snapshot route implementation."""
        return self.service.snapshot()

    def _route_validate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Validate route implementation."""
        report = self.service.validate()
        return {"ok": report.ok, "issues": [issue.as_dict() for issue in report.issues]}


def default_api() -> ThemeApi:
    """Return an API facade over a fresh default service."""
    return ThemeApi(default_service())


__all__: tuple[str, ...] = (
    "ERROR_STATUS",
    "ROUTE_ACTIVATE",
    "ROUTE_CONTRAST",
    "ROUTE_CSS",
    "ROUTE_DENSITY_SET",
    "ROUTE_DERIVE",
    "ROUTE_DIFF",
    "ROUTE_GET",
    "ROUTE_HEALTH",
    "ROUTE_LIST",
    "ROUTE_MANIFEST_GET",
    "ROUTE_MANIFEST_PUT",
    "ROUTE_MOTION_RESOLVE",
    "ROUTE_MOTION_SET",
    "ROUTE_REGISTER",
    "ROUTE_REVISIONS",
    "ROUTE_ROLLBACK",
    "ROUTE_SNAPSHOT",
    "ROUTE_SUMMARIES",
    "ROUTE_TOKENS",
    "ROUTE_VALIDATE",
    "STATUS_BAD_REQUEST",
    "STATUS_CONFLICT",
    "STATUS_CREATED",
    "STATUS_INTERNAL",
    "STATUS_NOT_FOUND",
    "STATUS_OK",
    "STATUS_UNPROCESSABLE",
    "ThemeApi",
    "ThemeReply",
    "api_error_from_report",
    "default_api",
)
