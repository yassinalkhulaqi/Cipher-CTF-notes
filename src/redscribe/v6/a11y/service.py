"""The accessibility and internationalization service.

The service owns the runtime state of the v6 a11y layer: the declarative UI
tree, locale catalogs, settings, the keyboard map and a small document store.
Every mutation bumps one monotonic revision counter and appends a sequenced
:class:`ServiceEvent`, so snapshots and health reports are reproducible.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.a11y.contrast import audit_palette
from redscribe.v6.a11y.keyboard import KeyboardMap, default_keyboard_map
from redscribe.v6.a11y.locale import catalog_index
from redscribe.v6.a11y.reading import (
    motion_css,
    motion_duration,
    motion_label,
    reading_mode_description,
    reading_mode_label,
    resolve_motion_from,
)
from redscribe.v6.a11y.reading import reading_tokens as tokens_for_mode
from redscribe.v6.a11y.storage import A11yStore, StorageError, validate_store_payload
from redscribe.v6.a11y.types import (
    DEFAULT_LOCALE,
    PSEUDO_LOCALE,
    A11ySettings,
    AuditReport,
    IssueSeverity,
    KeyboardConflict,
    KeyChord,
    LocaleCatalog,
    MotionLevel,
    MotionPreference,
    ReadingMode,
    ReadingTokens,
    RuleId,
    ServiceEvent,
    ShortcutSpec,
    TranslationResult,
    UiNode,
    demo_tree,
    empty_catalogs,
    language_of,
    normalize_locale,
)
from redscribe.v6.a11y.types import (
    ContrastSample as ContrastSampleType,
)
from redscribe.v6.a11y.validation import (
    audit_ui_tree,
    parse_node_payload,
    resolve_checked,
    validate_catalog_messages,
    validate_catalog_payload,
    validate_keyboard_payload,
    validate_settings_payload,
    validate_shortcut_payload,
)
from redscribe.v6.foundation.types import ApiError, ValidationIssue
from redscribe.v6.foundation.validation import (
    ValidationReport,
    compute_checksum,
)

MAX_EVENTS = 500
SNAPSHOT_VERSION = "6.0"


class A11yError(RuntimeError):
    """Raised for invalid accessibility service operations."""

    def __init__(
        self,
        code: str,
        message: str,
        issues: Iterable[ValidationIssue] = (),
    ) -> None:
        super().__init__(message)
        if not code or not message:
            raise ValueError("Error code and message cannot be blank")
        self.code = code
        self.issues = tuple(issues)

    def as_api_error(self) -> ApiError:
        """Render the failure as a foundation API error body."""
        return ApiError(
            code=self.code,
            message=str(self),
            details={"issues": [issue.as_dict() for issue in self.issues]},
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "code": self.code,
            "message": str(self),
            "issues": [issue.as_dict() for issue in self.issues],
        }


@dataclass(slots=True)
class _Runtime:
    """Mutable service state kept behind the facade."""

    root: UiNode
    catalogs: dict[str, LocaleCatalog]
    settings: A11ySettings
    keyboard: KeyboardMap
    store: A11yStore
    events: list[ServiceEvent] = field(default_factory=list)
    sequence: int = 0
    revision: int = 0


class A11yService:
    """Facade over the audit engine, locale catalogs, settings and shortcuts."""

    def __init__(
        self,
        *,
        root: UiNode | None = None,
        catalogs: Iterable[LocaleCatalog] | None = None,
        settings: A11ySettings | None = None,
        keyboard: KeyboardMap | None = None,
        store: A11yStore | None = None,
    ) -> None:
        initial_catalogs = empty_catalogs() if catalogs is None else tuple(catalogs)
        index = catalog_index(initial_catalogs)
        initial_settings = A11ySettings() if settings is None else settings
        if initial_settings.locale not in index and index:
            fallback = DEFAULT_LOCALE if DEFAULT_LOCALE in index else next(iter(index))
            initial_settings = initial_settings.patched({"locale": fallback})
        self._runtime = _Runtime(
            root=demo_tree() if root is None else root,
            catalogs=index,
            settings=initial_settings,
            keyboard=default_keyboard_map() if keyboard is None else keyboard,
            store=A11yStore() if store is None else store,
        )

    @property
    def root(self) -> UiNode:
        """Return the current declarative UI tree."""
        return self._runtime.root

    @property
    def settings(self) -> A11ySettings:
        """Return the current settings."""
        return self._runtime.settings

    @property
    def revision(self) -> int:
        """Return the monotonic revision counter."""
        return self._runtime.revision

    @property
    def sequence(self) -> int:
        """Return the monotonic event sequence."""
        return self._runtime.sequence

    @property
    def keyboard(self) -> KeyboardMap:
        """Return the keyboard shortcut registry."""
        return self._runtime.keyboard

    @property
    def store(self) -> A11yStore:
        """Return the backing document store."""
        return self._runtime.store

    def catalogs(self) -> tuple[LocaleCatalog, ...]:
        """Return catalogs sorted by locale."""
        return tuple(self._runtime.catalogs.values())

    def catalog(self, locale: str) -> LocaleCatalog | None:
        """Return one catalog by locale."""
        return self._runtime.catalogs.get(normalize_locale(locale))

    def available_locales(self) -> tuple[str, ...]:
        """Return available locale tags in sorted order."""
        return tuple(self._runtime.catalogs)

    def events(self) -> tuple[ServiceEvent, ...]:
        """Return the activity log in sequence order."""
        return tuple(self._runtime.events)

    def _record(self, action: str, detail: Mapping[str, Any] | None = None) -> ServiceEvent:
        """Append one sequenced event and bump the revision."""
        self._runtime.sequence += 1
        self._runtime.revision += 1
        event = ServiceEvent(
            sequence=self._runtime.sequence,
            action=action,
            detail={} if detail is None else dict(detail),
            revision=self._runtime.revision,
        )
        self._runtime.events.append(event)
        if len(self._runtime.events) > MAX_EVENTS:
            del self._runtime.events[0]
        return event

    def audit(self, rules: Iterable[RuleId | str] | None = None) -> AuditReport:
        """Audit the current tree, optionally with a rule subset."""
        return audit_ui_tree(self._runtime.root, rules=rules)

    def set_tree(self, root: UiNode) -> UiNode:
        """Replace the audited tree."""
        if not isinstance(root, UiNode):
            raise A11yError("invalid_tree", "Tree root must be a UiNode")
        self._runtime.root = root
        self._record("tree.set", {"nodes": root.size, "depth": root.depth})
        return root

    def set_tree_payload(self, raw: Mapping[str, Any]) -> UiNode:
        """Validate and install a tree from a decoded payload."""
        node, report = parse_node_payload(raw)
        if node is None:
            first = report.first()
            raise A11yError(
                "invalid_tree",
                first.message if first is not None else "Invalid tree",
                report.issues,
            )
        return self.set_tree(node)

    def translate(
        self,
        key: str,
        *,
        locale: str | None = None,
        params: Mapping[str, object] | None = None,
        count: int | None = None,
    ) -> TranslationResult:
        """Resolve a message against the catalogs of the active locale."""
        target = None if locale is None else normalize_locale(locale)
        if target is not None and target not in self._runtime.catalogs:
            raise A11yError("unknown_locale", f"No catalog for locale: {target}")
        return resolve_checked(
            self._runtime.catalogs,
            key,
            locale=self._runtime.settings.locale if target is None else target,
            params=params,
            count=count,
        )

    def add_catalog(self, catalog: LocaleCatalog) -> LocaleCatalog:
        """Add or merge a locale catalog and persist it."""
        if not isinstance(catalog, LocaleCatalog):
            raise A11yError("invalid_catalog", "Catalog must be a LocaleCatalog")
        existing = self._runtime.catalogs.get(catalog.locale)
        merged = catalog if existing is None else existing.merged(catalog)
        self._runtime.catalogs[catalog.locale] = merged
        self._runtime.store.put(
            f"catalog.{catalog.locale.casefold()}",
            merged.payload(),
            label="catalog",
        )
        self._record(
            "catalog.put",
            {"locale": merged.locale, "messages": merged.message_count},
        )
        return merged

    def switch_locale(self, locale: str) -> A11ySettings:
        """Activate the closest available catalog for a locale.

        A regional tag such as ``ar-EG`` activates the base ``ar`` catalog when
        no exact catalog exists; the settings record the activated tag.
        """
        normalized = normalize_locale(locale)
        target = normalized
        if target not in self._runtime.catalogs:
            target = language_of(normalized)
        if target not in self._runtime.catalogs:
            raise A11yError("unknown_locale", f"No catalog for locale: {normalized}")
        return self._apply_settings({"locale": target})

    def set_reading_mode(self, mode: ReadingMode | str) -> A11ySettings:
        """Switch the reading profile."""
        return self._apply_settings({"reading_mode": ReadingMode.parse(mode).value})

    def set_motion(
        self,
        preference: MotionPreference | str,
        reduced_motion: bool | None = None,
    ) -> MotionLevel:
        """Update motion preferences and return the resolved level."""
        values: dict[str, Any] = {"motion_preference": MotionPreference.parse(preference).value}
        if reduced_motion is not None:
            values["reduced_motion"] = reduced_motion
        self._apply_settings(values)
        return self.motion_level()

    def _apply_settings(self, values: Mapping[str, Any]) -> A11ySettings:
        """Validate, apply and persist a settings patch."""
        report = validate_settings_payload(values)
        if not report.ok:
            first = report.first()
            raise A11yError(
                "invalid_settings",
                first.message if first is not None else "Invalid settings",
                report.issues,
            )
        candidate = self._runtime.settings.patched(values)
        if "locale" in values and candidate.locale not in self._runtime.catalogs:
            raise A11yError(
                "unknown_locale",
                f"No catalog for locale: {candidate.locale}",
            )
        self._runtime.settings = candidate
        self._runtime.store.put("settings", candidate.as_dict(), label="settings")
        self._record("settings.patch", {"values": dict(values)})
        return candidate

    def patch_settings(self, values: Mapping[str, Any]) -> A11ySettings:
        """Apply a validated partial settings update."""
        if not isinstance(values, Mapping):
            raise A11yError("invalid_settings", "Settings patch must be a mapping")
        return self._apply_settings(values)

    def motion_level(self) -> MotionLevel:
        """Resolve the motion level from settings."""
        return resolve_motion_from(
            self._runtime.settings.motion_preference,
            reduced_motion=self._runtime.settings.reduced_motion,
        )

    def motion_tokens(self, base_ms: int = 220) -> dict[str, str]:
        """Render resolved motion as CSS custom properties."""
        return motion_css(self.motion_level(), base_ms)

    def reading_tokens(self) -> ReadingTokens:
        """Return the typography tokens of the active reading mode."""
        return tokens_for_mode(self._runtime.settings.reading_mode)

    def reading_modes(self) -> tuple[dict[str, object], ...]:
        """Return the catalog of reading modes with their tokens."""
        rows: list[dict[str, object]] = []
        for mode in ReadingMode:
            rows.append(
                {
                    "mode": mode.value,
                    "label": reading_mode_label(mode),
                    "description": reading_mode_description(mode),
                    "tokens": tokens_for_mode(mode).as_dict(),
                }
            )
        return tuple(rows)

    def register_shortcut(self, spec: ShortcutSpec) -> ShortcutSpec:
        """Validate and register a keyboard shortcut."""
        report = validate_shortcut_payload(spec.as_dict())
        if not report.ok:
            first = report.first()
            raise A11yError(
                "invalid_shortcut",
                first.message if first is not None else "Invalid shortcut",
                report.issues,
            )
        registered = self._runtime.keyboard.register(spec)
        self._record(
            "shortcut.register",
            {"id": spec.id, "chord": spec.chord.canonical, "scope": spec.scope},
        )
        return registered

    def shortcuts(self) -> tuple[ShortcutSpec, ...]:
        """Return registered shortcuts sorted by id."""
        return self._runtime.keyboard.shortcuts

    def conflicts(self) -> tuple[KeyboardConflict, ...]:
        """Return keyboard conflicts across all scopes."""
        return self._runtime.keyboard.conflicts()

    def palette_report(
        self,
        pairs: Iterable[tuple[str, str] | tuple[str, str, str]],
    ) -> tuple[ContrastSampleType, ...]:
        """Audit labeled color pairs."""
        return audit_palette(pairs)

    def validate(self) -> ValidationReport:
        """Validate the tree, catalogs, settings, shortcuts and store."""
        report = ValidationReport()
        for issue in self.audit().issues:
            report.add(issue.to_validation_issue())
        for catalog in self.catalogs():
            report.merge(validate_catalog_messages(catalog))
        report.merge(validate_settings_payload(self._runtime.settings.as_dict()))
        for conflict in self.conflicts():
            report.error(
                conflict.kind.value,
                conflict.hint,
                f"keyboard.{conflict.shortcut_ids[0]}",
            )
        for store_issue in self._runtime.store.integrity_check():
            report.add(store_issue)
        return report

    def health(self) -> dict[str, object]:
        """Return a deterministic health summary."""
        report = self.validate()
        audit = self.audit()
        conflicts = self.conflicts()
        locale_counts = {catalog.locale: catalog.message_count for catalog in self.catalogs()}
        return {
            "status": "ok" if report.ok else "degraded",
            "revision": self._runtime.revision,
            "sequence": self._runtime.sequence,
            "active_locale": self._runtime.settings.locale,
            "reading_mode": self._runtime.settings.reading_mode.value,
            "motion": motion_label(self.motion_level()),
            "counts": {
                "nodes": audit.node_count,
                "issues": audit.issue_count,
                "locales": len(self._runtime.catalogs),
                "messages": sum(locale_counts.values()),
                "shortcuts": len(self._runtime.keyboard),
                "conflicts": len(conflicts),
                "documents": len(self._runtime.store),
                "events": len(self._runtime.events),
            },
            "audit": {
                "score": audit.score,
                "passed": audit.passed,
                "errors": len(audit.errors),
                "warnings": len(audit.warnings),
            },
            "locales": locale_counts,
            "issues": [issue.as_dict() for issue in report.issues],
        }

    def snapshot(self) -> dict[str, object]:
        """Return a deterministic, serializable snapshot."""
        payload: dict[str, object] = {
            "version": SNAPSHOT_VERSION,
            "settings": self._runtime.settings.as_dict(),
            "catalogs": [
                {**catalog.payload(), "label": catalog.label} for catalog in self.catalogs()
            ],
            "keyboard": self._runtime.keyboard.snapshot(),
            "root": self._runtime.root.as_dict(),
            "store": self._runtime.store.snapshot(),
            "events": [event.as_dict() for event in self._runtime.events],
            "sequence": self._runtime.sequence,
            "revision": self._runtime.revision,
        }
        payload["checksum"] = compute_checksum(payload)
        return payload

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Validate and restore a snapshot produced by :meth:`snapshot`."""
        if not isinstance(payload, Mapping):
            raise A11yError("invalid_snapshot", "Snapshot must be a mapping")
        report = ValidationReport()
        settings = payload.get("settings", {})
        if not isinstance(settings, Mapping):
            report.error("invalid_type", "settings must be a mapping", "settings")
            settings = {}
        else:
            report.merge(validate_settings_payload(settings))
        catalogs_payload = payload.get("catalogs", ())
        if isinstance(catalogs_payload, (str, bytes)) or not isinstance(
            catalogs_payload, (list, tuple)
        ):
            report.error("invalid_type", "catalogs must be a list", "catalogs")
            catalogs_payload = []
        for index, entry in enumerate(catalogs_payload):
            report.merge(validate_catalog_payload(entry, f"catalogs[{index}]"))
        keyboard_payload = payload.get("keyboard", {})
        report.merge(validate_keyboard_payload(keyboard_payload, "keyboard"))
        root_payload = payload.get("root")
        node, node_report = parse_node_payload(root_payload)
        report.merge(node_report)
        report.merge(validate_store_payload(payload.get("store", {}), "store"))
        sequence = payload.get("sequence", 0)
        revision = payload.get("revision", 0)
        for value, name in ((sequence, "sequence"), (revision, "revision")):
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                report.error("invalid_value", f"{name} must be a non-negative integer", name)
        if not report.ok or node is None:
            first = report.first()
            raise A11yError(
                "invalid_snapshot",
                first.message if first is not None else "Invalid snapshot",
                report.issues,
            )
        try:
            catalogs = tuple(
                LocaleCatalog(
                    locale=str(entry["locale"]),
                    messages={
                        str(key): str(value)
                        for key, value in _mapping(entry.get("messages", {})).items()
                    },
                    fallbacks=tuple(str(item) for item in _items(entry.get("fallbacks", ()))),
                    label=str(entry.get("label", "")),
                )
                for entry in catalogs_payload
            )
            keyboard = KeyboardMap()
            keyboard.restore(keyboard_payload)
            store = A11yStore()
            store.restore(_mapping(payload.get("store", {})))
            settings_value = A11ySettings.from_dict(settings)
        except (KeyError, TypeError, ValueError, StorageError) as error:
            raise A11yError("invalid_snapshot", str(error)) from error
        self._runtime.root = node
        self._runtime.catalogs = catalog_index(catalogs)
        self._runtime.keyboard = keyboard
        self._runtime.store = store
        self._runtime.settings = settings_value
        self._runtime.events = []
        self._runtime.sequence = int(sequence)
        self._runtime.revision = int(revision)
        self._record("service.restore", {"version": str(payload.get("version", ""))})


def _mapping(value: object) -> Mapping[str, Any]:
    """Return a mapping value or an empty mapping."""
    return value if isinstance(value, Mapping) else {}


def _items(value: object) -> tuple[object, ...]:
    """Return a sequence value as a tuple."""
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        return ()
    return tuple(value)


def create_service(role_locale: str = DEFAULT_LOCALE) -> A11yService:
    """Build a service with the default catalogs and demo tree."""
    return A11yService(settings=A11ySettings(locale=role_locale))


def service_signature(service: A11yService) -> str:
    """Return a deterministic checksum of the service snapshot."""
    return str(service.snapshot()["checksum"])


def contrast_rows(samples: Iterable[ContrastSampleType]) -> tuple[tuple[str, str, str, str], ...]:
    """Return table rows for contrast samples."""
    return tuple(
        (
            sample.label,
            sample.foreground,
            sample.background,
            f"{sample.ratio:.2f}:1 {sample.level}",
        )
        for sample in samples
    )


def severity_totals(report: AuditReport) -> dict[str, int]:
    """Return per-severity totals for a report."""
    counts = report.by_severity()
    return {severity.value: counts.get(severity.value, 0) for severity in IssueSeverity}


def shortcut_conflict_ids(conflicts: Iterable[KeyboardConflict]) -> tuple[str, ...]:
    """Return the unique shortcut ids involved in conflicts."""
    ids = {shortcut for conflict in conflicts for shortcut in conflict.shortcut_ids}
    return tuple(sorted(ids))


def chord_label(chord: KeyChord) -> str:
    """Return the canonical label of a chord."""
    return chord.canonical


def pseudo_locale_available(service: A11yService) -> bool:
    """Return whether the pseudo locale is loaded."""
    return service.catalog(PSEUDO_LOCALE) is not None


def motion_duration_for(service: A11yService, base_ms: int = 220) -> int:
    """Return the resolved duration for the service motion level."""
    return motion_duration(base_ms, service.motion_level())
