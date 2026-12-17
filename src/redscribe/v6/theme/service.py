"""The theme and motion service.

The service owns the theme registry, the active theme, the density and motion
preferences and a bounded event log. Every mutation bumps one monotonic
revision counter and appends a sequenced :class:`ServiceEvent`, so snapshots
and health reports are reproducible without a clock.

Pure derivation helpers (:func:`tokens_for_palette`, :func:`build_theme`) are
module-level functions so the frontend can mirror them and tests can exercise
them without a service instance.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.foundation.types import ApiError
from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.theme.css import theme_stylesheet, theme_variables
from redscribe.v6.theme.manifest import (
    ManifestError,
    manifest_from_json,
    manifest_from_theme,
    manifest_to_json,
)
from redscribe.v6.theme.motion import resolve_motion
from redscribe.v6.theme.palette import audit_palette, derive_palette
from redscribe.v6.theme.storage import StorageError, StoredTheme, ThemeStore, theme_checksum
from redscribe.v6.theme.types import (
    DEFAULT_TOKEN_SPECS,
    ContrastReport,
    Density,
    DensityProfile,
    MotionPlan,
    MotionPolicy,
    Palette,
    ServiceEvent,
    ThemeDiff,
    ThemeManifest,
    ThemeMode,
    ThemeRevision,
    ThemeSpec,
    ThemeSummary,
    TokenSet,
    base_token_values,
    density_profile,
    theme_id_for,
)
from redscribe.v6.theme.validation import (
    contrast_issues,
    manifest_from_payload,
    theme_from_payload,
    validate_theme_spec,
)

MAX_EVENTS = 500
SNAPSHOT_VERSION = "6.0"
BUILTIN_LIGHT_ID = "redscribe-light"
BUILTIN_DARK_ID = "redscribe-dark"
BUILTIN_CONTRAST_ID = "redscribe-contrast"
DEFAULT_SEED = "#2563eb"


class ThemeError(RuntimeError):
    """Raised for invalid theme service operations."""

    def __init__(
        self,
        code: str,
        message: str,
        issues: Iterable[object] = (),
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
            details={
                "issues": [
                    issue.as_dict() if hasattr(issue, "as_dict") else {"message": str(issue)}
                    for issue in self.issues
                ]
            },
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "code": self.code,
            "message": str(self),
            "issues": [
                issue.as_dict() if hasattr(issue, "as_dict") else {"message": str(issue)}
                for issue in self.issues
            ],
        }


def tokens_for_palette(palette: Palette) -> TokenSet:
    """Combine a palette's color tokens with the mode-independent base tokens."""
    values = base_token_values()
    for role in palette.roles():
        values[role.token_name] = palette.color(role)
    return TokenSet.from_values(values, specs=DEFAULT_TOKEN_SPECS)


def build_theme(
    theme_id: str,
    name: str,
    seed: str,
    mode: ThemeMode | str,
    *,
    density: Density | str = Density.COMFORTABLE,
    motion: MotionPolicy | str = MotionPolicy.FULL,
    description: str = "",
    builtin: bool = False,
) -> ThemeSpec:
    """Derive a complete theme from a seed color."""
    parsed_mode = ThemeMode.parse(mode)
    palette = derive_palette(seed, parsed_mode)
    return ThemeSpec(
        theme_id=theme_id,
        name=name,
        mode=parsed_mode,
        seed=palette.seed,
        tokens=tokens_for_palette(palette),
        density=Density.parse(density),
        motion=MotionPolicy.parse(motion),
        description=description,
        builtin=builtin,
    )


def builtin_themes() -> tuple[ThemeSpec, ...]:
    """Return the built-in theme catalog."""
    return (
        build_theme(
            BUILTIN_LIGHT_ID,
            "RedScribe Light",
            DEFAULT_SEED,
            ThemeMode.LIGHT,
            description="Default light theme derived from the brand blue seed",
            builtin=True,
        ),
        build_theme(
            BUILTIN_DARK_ID,
            "RedScribe Dark",
            "#60a5fa",
            ThemeMode.DARK,
            description="Default dark theme with a soft blue seed",
            builtin=True,
        ),
        build_theme(
            BUILTIN_CONTRAST_ID,
            "RedScribe Contrast",
            "#000000",
            ThemeMode.DARK,
            motion=MotionPolicy.SUBTLE,
            description="High-contrast dark theme with neutral hues",
            builtin=True,
        ),
    )


@dataclass(slots=True)
class _Runtime:
    """Mutable service state kept behind the facade."""

    store: ThemeStore
    active_id: str
    density: Density
    motion: MotionPolicy
    events: list[ServiceEvent] = field(default_factory=list)
    sequence: int = 0
    revision: int = 0


class ThemeService:
    """Orchestrates the theme registry, palette derivation and motion plans."""

    def __init__(self, store: ThemeStore | None = None) -> None:
        self._runtime = _Runtime(
            store=store if store is not None else ThemeStore(),
            active_id=BUILTIN_LIGHT_ID,
            density=Density.COMFORTABLE,
            motion=MotionPolicy.FULL,
        )
        for theme in builtin_themes():
            self._runtime.store.put(theme, label="builtin")
        self._record("theme.ready", {"themes": len(self._runtime.store)})

    @property
    def store(self) -> ThemeStore:
        """Return the underlying registry."""
        return self._runtime.store

    @property
    def revision(self) -> int:
        """Return the monotonic mutation counter."""
        return self._runtime.revision

    @property
    def sequence(self) -> int:
        """Return the monotonic event sequence."""
        return self._runtime.sequence

    @property
    def events(self) -> tuple[ServiceEvent, ...]:
        """Return the event log in sequence order."""
        return tuple(self._runtime.events)

    @property
    def density(self) -> Density:
        """Return the active density."""
        return self._runtime.density

    @property
    def motion_policy(self) -> MotionPolicy:
        """Return the active motion policy."""
        return self._runtime.motion

    @property
    def active_id(self) -> str:
        """Return the active theme id."""
        return self._runtime.active_id

    @property
    def active_theme(self) -> ThemeSpec:
        """Return the active theme with the live preferences applied."""
        stored = self._runtime.store.require(self._runtime.active_id)
        return stored.theme.with_density(self._runtime.density).with_motion(self._runtime.motion)

    def _record(self, action: str, detail: Mapping[str, object] | None = None) -> ServiceEvent:
        """Append one sequenced event, trimming the oldest entries."""
        self._runtime.sequence += 1
        event = ServiceEvent(action=action, sequence=self._runtime.sequence, detail=detail or {})
        events = self._runtime.events
        events.append(event)
        if len(events) > MAX_EVENTS:
            del events[: len(events) - MAX_EVENTS]
        return event

    def _bump(self) -> int:
        """Advance the revision counter."""
        self._runtime.revision += 1
        return self._runtime.revision

    def themes(self) -> tuple[ThemeSummary, ...]:
        """Return summaries of every registered theme."""
        return self._runtime.store.list()

    def theme(self, theme_id: str | None = None) -> ThemeSpec:
        """Return one theme by id, defaulting to the active theme."""
        identifier = theme_id or self._runtime.active_id
        try:
            return self._runtime.store.require(identifier).theme
        except KeyError as error:
            raise ThemeError("not_found", f"Unknown theme: {identifier}") from error

    def register(self, theme: ThemeSpec, *, label: str = "") -> StoredTheme:
        """Validate and store a theme revision."""
        report = validate_theme_spec(theme)
        if not report.ok:
            raise ThemeError("invalid_theme", "Theme failed validation", report.issues)
        try:
            stored = self._runtime.store.put(theme, label=label)
        except (StorageError, ValueError) as error:
            raise ThemeError("storage_error", str(error)) from error
        self._bump()
        self._record(
            "theme.register",
            {"theme": theme.theme_id, "revision": stored.revision},
        )
        return stored

    def activate(self, theme_id: str) -> ThemeSpec:
        """Make a theme active and adopt its density and motion preferences."""
        try:
            stored = self._runtime.store.require(theme_id)
        except KeyError as error:
            raise ThemeError("not_found", f"Unknown theme: {theme_id}") from error
        self._runtime.active_id = theme_id
        self._runtime.density = stored.theme.density
        self._runtime.motion = stored.theme.motion
        self._bump()
        self._record("theme.activate", {"theme": theme_id})
        return self.active_theme

    def set_density(self, density: Density | str) -> ThemeSpec:
        """Switch density mode."""
        try:
            parsed = Density.parse(density)
        except ValueError as error:
            raise ThemeError("invalid_density", str(error)) from error
        self._runtime.density = parsed
        self._bump()
        self._record("theme.density", {"density": parsed.value})
        return self.active_theme

    def set_motion_policy(self, policy: MotionPolicy | str) -> ThemeSpec:
        """Switch motion policy."""
        try:
            parsed = MotionPolicy.parse(policy)
        except ValueError as error:
            raise ThemeError("invalid_motion", str(error)) from error
        self._runtime.motion = parsed
        self._bump()
        self._record("theme.motion", {"motion": parsed.value})
        return self.active_theme

    def density_profile(self) -> DensityProfile:
        """Return the active density profile."""
        return density_profile(self._runtime.density)

    def motion_plan(self) -> MotionPlan:
        """Resolve the motion choreography under the active policy."""
        return resolve_motion(self._runtime.motion)

    def palette(self, theme_id: str | None = None) -> Palette:
        """Derive the semantic palette of a theme."""
        theme = self.theme(theme_id)
        return derive_palette(theme.seed, theme.mode)

    def tokens(self, theme_id: str | None = None) -> TokenSet:
        """Return the token set of a theme."""
        return self.theme(theme_id).tokens

    def contrast(self, theme_id: str | None = None) -> ContrastReport:
        """Audit the contrast of a theme's palette."""
        return audit_palette(self.palette(theme_id))

    def stylesheet(self, theme_id: str | None = None, selector: str = ":root") -> str:
        """Render the CSS custom properties of a theme."""
        return theme_stylesheet(self.theme(theme_id), selector=selector)

    def manifest(self, theme_id: str | None = None) -> ThemeManifest:
        """Return the portable manifest of a theme."""
        return manifest_from_theme(self.theme(theme_id))

    def export_manifest(self, theme_id: str | None = None) -> str:
        """Serialize a theme manifest to canonical JSON."""
        return manifest_to_json(self.manifest(theme_id))

    def import_manifest(self, raw: str | Mapping[str, object]) -> ThemeSpec:
        """Import a manifest from JSON text or a decoded mapping."""
        try:
            if isinstance(raw, str):
                manifest = manifest_from_json(raw)
            elif isinstance(raw, Mapping):
                parsed, report = manifest_from_payload(raw)
                if parsed is None or not report.ok:
                    raise ThemeError(
                        "invalid_manifest", "Manifest failed validation", report.issues
                    )
                manifest = parsed
            else:
                raise ThemeError("invalid_manifest", "Manifest must be JSON text or a mapping")
        except ManifestError as error:
            raise ThemeError("invalid_manifest", str(error), error.issues) from error
        theme = manifest.to_theme()
        stored = self.register(theme, label="imported")
        self._record("theme.import", {"theme": theme.theme_id, "revision": stored.revision})
        return self.theme(theme.theme_id)

    def derive(
        self,
        seed: str,
        mode: ThemeMode | str = ThemeMode.DARK,
        name: str = "",
        *,
        register: bool = True,
    ) -> ThemeSpec:
        """Derive a theme from a seed color, optionally registering it."""
        parsed_mode = ThemeMode.parse(mode)
        try:
            theme_id = theme_id_for(seed, parsed_mode)
        except ValueError as error:
            raise ThemeError("invalid_seed", str(error)) from error
        display = name or f"Derived {parsed_mode.value} {seed.lower()}"
        theme = build_theme(theme_id, display, seed, parsed_mode)
        if not register:
            return theme
        self.register(theme, label="derived")
        return self.theme(theme_id)

    def diff(self, base_id: str, target_id: str) -> ThemeDiff:
        """Return token changes between two themes."""
        try:
            return self._runtime.store.diff(base_id, target_id)
        except KeyError as error:
            raise ThemeError("not_found", f"Unknown theme: {error.args[0]}") from error

    def revisions(self, theme_id: str) -> tuple[ThemeRevision, ...]:
        """Return the revision history of a theme."""
        if theme_id not in self._runtime.store:
            raise ThemeError("not_found", f"Unknown theme: {theme_id}")
        return self._runtime.store.revisions(theme_id)

    def rollback(self, theme_id: str, revision: int) -> StoredTheme:
        """Restore an old revision as a new current revision."""
        try:
            stored = self._runtime.store.rollback(theme_id, revision)
        except KeyError as error:
            raise ThemeError("not_found", f"Unknown revision: {theme_id}@r{revision}") from error
        self._bump()
        self._record(
            "theme.rollback",
            {"theme": theme_id, "revision": revision, "new_revision": stored.revision},
        )
        return stored

    def checksum(self, theme_id: str | None = None) -> str:
        """Return the checksum of a theme payload."""
        return theme_checksum(self.theme(theme_id))

    def validate(self) -> ValidationReport:
        """Validate the active theme, store integrity and palette contrast."""
        report = ValidationReport()
        report.extend(validate_theme_spec(self.active_theme).issues)
        report.extend(self._runtime.store.integrity_check())
        report.merge(contrast_issues(self.contrast().samples))
        return report

    def health(self) -> dict[str, object]:
        """Return a compact health report."""
        active = self.active_theme
        contrast = self.contrast()
        return {
            "themes": len(self._runtime.store),
            "active": active.theme_id,
            "tokens": len(active.tokens),
            "density": self._runtime.density.value,
            "motion": self._runtime.motion.value,
            "transitions": len(self.motion_plan().transitions),
            "contrast_passed": contrast.passed,
            "events": len(self._runtime.events),
            "revision": self._runtime.revision,
            "integrity": len(self._runtime.store.integrity_check()),
        }

    def snapshot(self) -> dict[str, object]:
        """Return a full service snapshot."""
        return {
            "version": SNAPSHOT_VERSION,
            "active": self._runtime.active_id,
            "density": self._runtime.density.value,
            "motion": self._runtime.motion.value,
            "revision": self._runtime.revision,
            "sequence": self._runtime.sequence,
            "store": self._runtime.store.snapshot(),
        }

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Restore the service from a snapshot."""
        if not isinstance(payload, Mapping):
            raise ThemeError("invalid_snapshot", "Snapshot must be a mapping")
        store_payload = payload.get("store")
        if not isinstance(store_payload, Mapping):
            raise ThemeError("invalid_snapshot", "Snapshot is missing the store payload")
        try:
            self._runtime.store.restore(store_payload)
            active = str(payload.get("active", self._runtime.active_id))
            if active not in self._runtime.store:
                raise ThemeError(
                    "invalid_snapshot", f"Snapshot references an unknown theme: {active}"
                )
            density = Density.parse(str(payload.get("density", self._runtime.density.value)))
            motion = MotionPolicy.parse(str(payload.get("motion", self._runtime.motion.value)))
        except (StorageError, ValueError) as error:
            raise ThemeError("invalid_snapshot", str(error)) from error
        self._runtime.active_id = active
        self._runtime.density = density
        self._runtime.motion = motion
        self._runtime.revision = int(payload.get("revision", 0))
        self._bump()
        self._record("theme.restore", {"themes": len(self._runtime.store)})

    def summary(self) -> dict[str, object]:
        """Return a compact service description for clients."""
        return {
            "active": self.active_id,
            "density": self._runtime.density.value,
            "motion": self._runtime.motion.value,
            "themes": [summary.as_dict() for summary in self.themes()],
            "revision": self._runtime.revision,
        }

    def palette_payload(self, theme_id: str | None = None) -> dict[str, object]:
        """Return a palette plus its contrast report."""
        palette = self.palette(theme_id)
        report = audit_palette(palette)
        return {
            "palette": palette.as_dict(),
            "contrast": report.as_dict(),
        }

    def css_variables(self, theme_id: str | None = None) -> dict[str, str]:
        """Return the custom property map of a theme."""
        return theme_variables(self.theme(theme_id))


def default_service() -> ThemeService:
    """Return a service seeded with the built-in themes."""
    return ThemeService()


def parse_theme_json(text: str) -> ThemeSpec:
    """Parse a theme from JSON text."""
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as error:
        raise ThemeError("invalid_theme", f"Invalid theme JSON: {error.msg}") from error
    theme, report = theme_from_payload(raw)
    if theme is None or not report.ok:
        raise ThemeError("invalid_theme", "Theme failed validation", report.issues)
    return theme


__all__: tuple[str, ...] = (
    "BUILTIN_CONTRAST_ID",
    "BUILTIN_DARK_ID",
    "BUILTIN_LIGHT_ID",
    "DEFAULT_SEED",
    "MAX_EVENTS",
    "SNAPSHOT_VERSION",
    "ThemeError",
    "ThemeService",
    "build_theme",
    "builtin_themes",
    "default_service",
    "parse_theme_json",
    "tokens_for_palette",
)
