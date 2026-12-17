"""Typed request/reply layer over the accessibility service.

Every route returns an envelope: a success body ``{"data": ..., "meta": ...}``
or an error body ``{"error": {...}, "meta": ...}``. Request ids are monotonic
(``a11y-000001``) and ETags are SHA-256 tags over canonical JSON, mirroring the
v6 platform foundation.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.a11y.contrast import (
    audit_pair,
    audit_palette,
    contrast_summary,
    palette_matrix,
)
from redscribe.v6.a11y.keyboard import chord_from_payload
from redscribe.v6.a11y.reading import motion_duration, motion_label, resolve_motion_from
from redscribe.v6.a11y.service import A11yError, A11yService
from redscribe.v6.a11y.storage import StorageError
from redscribe.v6.a11y.types import (
    DEFAULT_LOCALE,
    LocaleCatalog,
    MotionPreference,
    RuleId,
    ShortcutSpec,
    normalize_locale,
)
from redscribe.v6.a11y.validation import (
    audit_ui_tree,
    parse_node_payload,
    rule_catalog,
    validate_catalog_payload,
    validate_contrast_payload,
    validate_palette_payload,
    validate_shortcut_payload,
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
STATUS_NOT_FOUND = 404
STATUS_CONFLICT = 409
STATUS_UNPROCESSABLE = 422
STATUS_INTERNAL = 500

ROUTE_HEALTH = "a11y.health"
ROUTE_RULES = "a11y.rules"
ROUTE_AUDIT = "a11y.audit"
ROUTE_CONTRAST = "a11y.contrast"
ROUTE_PALETTE = "a11y.palette"
ROUTE_LOCALES = "a11y.locales"
ROUTE_TRANSLATE = "a11y.translate"
ROUTE_LOCALE_SET = "a11y.locale.set"
ROUTE_CATALOG_PUT = "a11y.catalog.put"
ROUTE_READING_MODES = "a11y.reading.modes"
ROUTE_READING_SET = "a11y.reading.set"
ROUTE_MOTION_RESOLVE = "a11y.motion.resolve"
ROUTE_MOTION_SET = "a11y.motion.set"
ROUTE_SHORTCUTS = "a11y.shortcuts"
ROUTE_SHORTCUT_REGISTER = "a11y.shortcuts.register"
ROUTE_SHORTCUT_CONFLICTS = "a11y.shortcuts.conflicts"
ROUTE_SETTINGS_GET = "a11y.settings.get"
ROUTE_SETTINGS_SET = "a11y.settings.set"
ROUTE_SNAPSHOT = "a11y.snapshot"
ROUTE_VALIDATE = "a11y.validate"

ROUTE_SUMMARIES: dict[str, str] = {
    ROUTE_HEALTH: "Subsystem counts and integrity",
    ROUTE_RULES: "List audit rules",
    ROUTE_AUDIT: "Audit a tree or the current tree",
    ROUTE_CONTRAST: "Measure one contrast pair",
    ROUTE_PALETTE: "Audit a named palette",
    ROUTE_LOCALES: "List loaded locale catalogs",
    ROUTE_TRANSLATE: "Resolve one message key",
    ROUTE_LOCALE_SET: "Activate a locale",
    ROUTE_CATALOG_PUT: "Add or merge a catalog",
    ROUTE_READING_MODES: "List reading modes",
    ROUTE_READING_SET: "Switch reading mode",
    ROUTE_MOTION_RESOLVE: "Resolve motion without persisting",
    ROUTE_MOTION_SET: "Persist motion preferences",
    ROUTE_SHORTCUTS: "List shortcuts and conflicts",
    ROUTE_SHORTCUT_REGISTER: "Register a shortcut",
    ROUTE_SHORTCUT_CONFLICTS: "List shortcut conflicts",
    ROUTE_SETTINGS_GET: "Read settings",
    ROUTE_SETTINGS_SET: "Patch settings",
    ROUTE_SNAPSHOT: "Export the service snapshot",
    ROUTE_VALIDATE: "Validate every subsystem",
}

ERROR_STATUS: Mapping[str, int] = {
    "unknown_locale": STATUS_NOT_FOUND,
    "invalid_tree": STATUS_BAD_REQUEST,
    "invalid_settings": STATUS_BAD_REQUEST,
    "invalid_shortcut": STATUS_BAD_REQUEST,
    "invalid_catalog": STATUS_BAD_REQUEST,
    "invalid_snapshot": STATUS_UNPROCESSABLE,
    "conflict": STATUS_CONFLICT,
}


@dataclass(frozen=True, slots=True)
class A11yReply:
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


class A11yApi:
    """A stateless router over an :class:`A11yService`."""

    def __init__(self, service: A11yService, *, version: str = API_VERSION) -> None:
        self.service = service
        self.version = version
        self._counter = 0
        self._routes: dict[str, RouteHandler] = {
            ROUTE_HEALTH: self._route_health,
            ROUTE_RULES: self._route_rules,
            ROUTE_AUDIT: self._route_audit,
            ROUTE_CONTRAST: self._route_contrast,
            ROUTE_PALETTE: self._route_palette,
            ROUTE_LOCALES: self._route_locales,
            ROUTE_TRANSLATE: self._route_translate,
            ROUTE_LOCALE_SET: self._route_locale_set,
            ROUTE_CATALOG_PUT: self._route_catalog_put,
            ROUTE_READING_MODES: self._route_reading_modes,
            ROUTE_READING_SET: self._route_reading_set,
            ROUTE_MOTION_RESOLVE: self._route_motion_resolve,
            ROUTE_MOTION_SET: self._route_motion_set,
            ROUTE_SHORTCUTS: self._route_shortcuts,
            ROUTE_SHORTCUT_REGISTER: self._route_shortcut_register,
            ROUTE_SHORTCUT_CONFLICTS: self._route_shortcut_conflicts,
            ROUTE_SETTINGS_GET: self._route_settings_get,
            ROUTE_SETTINGS_SET: self._route_settings_set,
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
        return f"a11y-{self._counter:06d}"

    def handle(
        self,
        route: str,
        payload: object | None = None,
        *,
        request_id: str = "",
    ) -> A11yReply:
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
        except A11yError as error:
            return self.error_reply(
                code=error.code,
                message=str(error),
                status=ERROR_STATUS.get(error.code, STATUS_BAD_REQUEST),
                request_id=identifier,
                details={"issues": [issue.as_dict() for issue in error.issues]},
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
        status = STATUS_CREATED if route == ROUTE_CATALOG_PUT else STATUS_OK
        return self.success(data, request_id=identifier, status=status)

    def success(
        self,
        data: object,
        *,
        request_id: str = "",
        status: int = STATUS_OK,
        total: int = 0,
    ) -> A11yReply:
        """Build a success reply with an ETag."""
        identifier = request_id or self.next_request_id()
        etag = _hash_tag(canonical_json(data))
        meta = ApiMeta(request_id=identifier, total=total, version=self.version).with_etag(etag)
        envelope = ApiEnvelope(data=data, meta=meta)
        return A11yReply(status=status, body=envelope.as_dict())

    def error_reply(
        self,
        *,
        code: str,
        message: str,
        status: int,
        request_id: str = "",
        details: Mapping[str, Any] | None = None,
    ) -> A11yReply:
        """Build an error envelope."""
        identifier = request_id or self.next_request_id()
        error = ApiError(code=code, message=message, details={} if details is None else details)
        meta = ApiMeta(request_id=identifier, version=self.version)
        return A11yReply(status=status, body={"error": error.as_dict(), "meta": meta.as_dict()})

    def health(self) -> A11yReply:
        """Return the health report."""
        return self.handle(ROUTE_HEALTH)

    def audit(self, tree: Mapping[str, Any] | None = None) -> A11yReply:
        """Audit the current tree or a supplied tree payload."""
        return self.handle(ROUTE_AUDIT, {} if tree is None else {"tree": tree})

    def contrast(
        self,
        foreground: str,
        background: str,
        *,
        large: bool = False,
        label: str = "",
    ) -> A11yReply:
        """Measure one contrast pair."""
        return self.handle(
            ROUTE_CONTRAST,
            {
                "foreground": foreground,
                "background": background,
                "large": large,
                "label": label,
            },
        )

    def translate(
        self,
        key: str,
        *,
        locale: str | None = None,
        params: Mapping[str, object] | None = None,
        count: int | None = None,
    ) -> A11yReply:
        """Resolve one message key."""
        payload: dict[str, Any] = {"key": key, "params": {} if params is None else dict(params)}
        if locale is not None:
            payload["locale"] = locale
        if count is not None:
            payload["count"] = count
        return self.handle(ROUTE_TRANSLATE, payload)

    def switch_locale(self, locale: str) -> A11yReply:
        """Activate a locale."""
        return self.handle(ROUTE_LOCALE_SET, {"locale": locale})

    def reading_modes(self) -> A11yReply:
        """List reading modes."""
        return self.handle(ROUTE_READING_MODES)

    def set_reading_mode(self, mode: str) -> A11yReply:
        """Switch the reading mode."""
        return self.handle(ROUTE_READING_SET, {"mode": mode})

    def resolve_motion(self, preference: str, *, reduced_motion: bool = False) -> A11yReply:
        """Resolve a motion level without persisting it."""
        return self.handle(
            ROUTE_MOTION_RESOLVE,
            {"preference": preference, "reduced_motion": reduced_motion},
        )

    def shortcuts(self) -> A11yReply:
        """List shortcuts and their conflicts."""
        return self.handle(ROUTE_SHORTCUTS)

    def register_shortcut(self, shortcut: Mapping[str, Any]) -> A11yReply:
        """Register one shortcut payload."""
        return self.handle(ROUTE_SHORTCUT_REGISTER, shortcut)

    def conflicts(self) -> A11yReply:
        """List shortcut conflicts."""
        return self.handle(ROUTE_SHORTCUT_CONFLICTS)

    def settings(self) -> A11yReply:
        """Read settings."""
        return self.handle(ROUTE_SETTINGS_GET)

    def patch_settings(self, values: Mapping[str, Any]) -> A11yReply:
        """Patch settings."""
        return self.handle(ROUTE_SETTINGS_SET, values)

    def snapshot(self) -> A11yReply:
        """Export the service snapshot."""
        return self.handle(ROUTE_SNAPSHOT)

    def validate(self) -> A11yReply:
        """Validate every subsystem."""
        return self.handle(ROUTE_VALIDATE)

    def _route_health(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Health route implementation."""
        return self.service.health()

    def _route_rules(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Rule catalog route implementation."""
        return {"rules": list(rule_catalog())}

    def _route_audit(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Audit route implementation."""
        raw_rules = values.get("rules")
        rules: tuple[RuleId | str, ...] | None = None
        if raw_rules is not None:
            if isinstance(raw_rules, (str, bytes)) or not isinstance(raw_rules, Sequence):
                raise ValueError("rules must be a sequence")
            rules = tuple(str(rule) for rule in raw_rules)
        tree = values.get("tree")
        if tree is None:
            return self.service.audit(rules).as_dict()
        node, report = parse_node_payload(tree)
        if node is None:
            first = report.first()
            raise A11yError(
                "invalid_tree",
                first.message if first is not None else "Invalid tree",
                report.issues,
            )
        audited = audit_ui_tree(node, rules=rules)
        result = audited.as_dict()
        if values.get("include_tree"):
            result["tree"] = node.as_dict()
        return result

    def _route_contrast(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Contrast route implementation."""
        report = validate_contrast_payload(values)
        if not report.ok:
            first = report.first()
            raise ValueError(first.message if first is not None else "Invalid contrast pair")
        foreground = str(values["foreground"])
        background = str(values["background"])
        label = str(values.get("label", "") or f"{foreground}/{background}")
        minimum = values.get("minimum")
        sample = audit_pair(
            label,
            foreground,
            background,
            large=bool(values.get("large", False)),
            minimum=None if minimum is None else float(minimum),
        )
        return sample.as_dict()

    def _route_palette(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Palette route implementation."""
        raw_palette = values.get("palette")
        report = validate_palette_payload(raw_palette)
        if not report.ok:
            first = report.first()
            raise ValueError(first.message if first is not None else "Invalid palette")
        palette = {str(key): str(value) for key, value in _mapping(raw_palette).items()}
        raw_pairs = values.get("pairs")
        samples = []
        if raw_pairs is not None:
            if isinstance(raw_pairs, (str, bytes)) or not isinstance(raw_pairs, Sequence):
                raise ValueError("pairs must be a sequence")
            pairs: list[tuple[str, str] | tuple[str, str, str]] = []
            for index, entry in enumerate(raw_pairs):
                if isinstance(entry, (str, bytes)) or not isinstance(entry, Sequence):
                    raise ValueError(f"pairs[{index}] must be a sequence")
                parts = tuple(str(part) for part in entry)
                if len(parts) == 2:
                    pairs.append((parts[0], parts[1]))
                elif len(parts) == 3:
                    pairs.append((parts[0], parts[1], parts[2]))
                else:
                    raise ValueError(f"pairs[{index}] must have 2 or 3 entries")
            samples = list(audit_palette(pairs))
        else:
            matrix = palette_matrix(palette)
            samples = [
                audit_pair(f"{first}/{second}", palette[first], palette[second])
                for first, second, _ in matrix
            ]
        return {
            "samples": [sample.as_dict() for sample in samples],
            "summary": contrast_summary(samples),
            "matrix": [list(row) for row in palette_matrix(palette)],
        }

    def _route_locales(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Locale listing route implementation."""
        return {
            "active": self.service.settings.locale,
            "locales": [
                {
                    "locale": catalog.locale,
                    "label": catalog.label,
                    "direction": catalog.direction.value,
                    "message_count": catalog.message_count,
                    "fallbacks": list(catalog.fallbacks),
                }
                for catalog in self.service.catalogs()
            ],
        }

    def _route_translate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Translation route implementation."""
        key = values.get("key")
        if not isinstance(key, str) or not key.strip():
            raise ValueError("key is required")
        raw_params = values.get("params", {})
        if raw_params is not None and not isinstance(raw_params, Mapping):
            raise ValueError("params must be a mapping")
        count = values.get("count")
        if count is not None and (not isinstance(count, int) or isinstance(count, bool)):
            raise ValueError("count must be an integer")
        locale = values.get("locale")
        result = self.service.translate(
            key,
            locale=None if locale is None else str(locale),
            params=None if raw_params is None else dict(raw_params),
            count=count,
        )
        return result.as_dict()

    def _route_locale_set(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Locale activation route implementation."""
        locale = values.get("locale")
        if not isinstance(locale, str) or not locale.strip():
            raise ValueError("locale is required")
        settings = self.service.switch_locale(locale)
        catalog = self.service.catalog(settings.locale)
        return {
            "settings": settings.as_dict(),
            "direction": "ltr" if catalog is None else catalog.direction.value,
        }

    def _route_catalog_put(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Catalog upsert route implementation."""
        report = validate_catalog_payload(values)
        if not report.ok:
            first = report.first()
            raise A11yError(
                "invalid_catalog",
                first.message if first is not None else "Invalid catalog",
                report.issues,
            )
        catalog = LocaleCatalog(
            locale=str(values["locale"]),
            messages={str(key): str(value) for key, value in _mapping(values["messages"]).items()},
            fallbacks=tuple(str(item) for item in _items(values.get("fallbacks", ()))),
            label=str(values.get("label", "")),
        )
        merged = self.service.add_catalog(catalog)
        return merged.as_dict()

    def _route_reading_modes(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Reading mode listing route implementation."""
        return {
            "active": self.service.settings.reading_mode.value,
            "modes": list(self.service.reading_modes()),
        }

    def _route_reading_set(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Reading mode switch route implementation."""
        mode = values.get("mode")
        if not isinstance(mode, str):
            raise ValueError("mode is required")
        settings = self.service.set_reading_mode(mode)
        return {
            "settings": settings.as_dict(),
            "tokens": self.service.reading_tokens().as_dict(),
        }

    def _route_motion_resolve(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Motion resolution route implementation."""
        preference = values.get("preference", self.service.settings.motion_preference.value)
        level = resolve_motion_from(
            MotionPreference.parse(str(preference)),
            reduced_motion=bool(values.get("reduced_motion", self.service.settings.reduced_motion)),
            essential=bool(values.get("essential", False)),
        )
        return {
            "level": level.value,
            "label": motion_label(level),
            "scale": level.scale,
            "duration_ms": motion_duration(220, level),
        }

    def _route_motion_set(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Motion persistence route implementation."""
        preference = values.get("preference")
        if not isinstance(preference, str):
            raise ValueError("preference is required")
        reduced = values.get("reduced_motion")
        if reduced is not None and not isinstance(reduced, bool):
            raise ValueError("reduced_motion must be a boolean")
        level = self.service.set_motion(preference, reduced)
        return {"level": level.value, "settings": self.service.settings.as_dict()}

    def _route_shortcuts(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Shortcut listing route implementation."""
        return self.service.keyboard.as_dict()

    def _route_shortcut_register(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Shortcut registration route implementation."""
        report = validate_shortcut_payload(values)
        if not report.ok:
            first = report.first()
            raise A11yError(
                "invalid_shortcut",
                first.message if first is not None else "Invalid shortcut",
                report.issues,
            )
        spec = ShortcutSpec(
            id=str(values["id"]),
            title=str(values["title"]),
            chord=chord_from_payload(values["chord"]),
            scope=str(values.get("scope", "global")),
            description=str(values.get("description", "")),
            allow_in_editable=bool(values.get("allow_in_editable", False)),
        )
        registered = self.service.register_shortcut(spec)
        return {
            "shortcut": registered.as_dict(),
            "conflicts": [conflict.as_dict() for conflict in self.service.conflicts()],
        }

    def _route_shortcut_conflicts(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Shortcut conflict route implementation."""
        return {"conflicts": [conflict.as_dict() for conflict in self.service.conflicts()]}

    def _route_settings_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Settings read route implementation."""
        return self.service.settings.as_dict()

    def _route_settings_set(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Settings patch route implementation."""
        return self.service.patch_settings(values).as_dict()

    def _route_snapshot(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Snapshot route implementation."""
        return self.service.snapshot()

    def _route_validate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Validation route implementation."""
        report = self.service.validate()
        return {
            "validation": report.as_dict(),
            "health": self.service.health(),
        }


def _mapping(value: object) -> Mapping[str, Any]:
    """Return a mapping value or an empty mapping."""
    return value if isinstance(value, Mapping) else {}


def _items(value: object) -> tuple[object, ...]:
    """Return a sequence value as a tuple."""
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        return ()
    return tuple(value)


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
    api: A11yApi,
    report: ValidationReport,
    *,
    status: int = STATUS_BAD_REQUEST,
    request_id: str = "",
) -> A11yReply:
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


def default_api() -> A11yApi:
    """Build an API over a default service."""
    return A11yApi(A11yService())


def available_locales(api: A11yApi) -> tuple[str, ...]:
    """Return service locales through the API facade."""
    return api.service.available_locales()


def normalize_locale_or_default(raw: object) -> str:
    """Normalize a locale value, falling back to English."""
    if not isinstance(raw, str):
        return DEFAULT_LOCALE
    try:
        return normalize_locale(raw)
    except ValueError:
        return DEFAULT_LOCALE
