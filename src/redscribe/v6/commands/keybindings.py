"""Keybinding parsing, platform resolution, matching and conflict detection.

Bindings are written as ``Mod+K`` (a single stroke), ``Ctrl+Shift+P`` or as
chords such as ``g g``. ``Mod`` resolves to Command on macOS and to Control
everywhere else. All functions are pure and deterministic: the platform is an
explicit argument, never an ambient side effect.
"""

from __future__ import annotations

import sys
from collections.abc import Iterable
from dataclasses import dataclass

from redscribe.v6.commands.types import KeyChord, KeyStroke, Platform, platform_from_system
from redscribe.v6.foundation.types import ValidationIssue

CODE_BINDING_INVALID = "invalid_binding"
CODE_BINDING_CONFLICT = "binding_conflict"

MAX_REPORTED_CONFLICTS = 64


@dataclass(frozen=True, slots=True)
class KeyEvent:
    """A raw keyboard event as delivered by a browser or terminal host."""

    key: str
    ctrl: bool = False
    meta: bool = False
    alt: bool = False
    shift: bool = False

    def matches(self, stroke: KeyStroke) -> bool:
        """Return whether the event presses exactly this stroke."""
        return stroke.matches(
            key=self.key,
            ctrl=self.ctrl,
            meta=self.meta,
            alt=self.alt,
            shift=self.shift,
        )


@dataclass(frozen=True, slots=True)
class BindingConflict:
    """Two or more commands claiming the same resolved keybinding."""

    binding: str
    command_ids: tuple[str, ...]
    whens: tuple[str, ...]
    platform: Platform
    definite: bool = True

    @property
    def severity(self) -> str:
        """Return a stable severity label for the conflict."""
        return "error" if self.definite else "warning"

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "binding": self.binding,
            "command_ids": list(self.command_ids),
            "whens": list(self.whens),
            "platform": self.platform.value,
            "definite": self.definite,
            "severity": self.severity,
        }


@dataclass(frozen=True, slots=True)
class BoundBinding:
    """A binding attached to a command, resolved for a platform."""

    command_id: str
    chord: KeyChord
    when: str = ""

    @property
    def display(self) -> str:
        """Return the chord's canonical text form."""
        return " ".join(format_stroke(stroke) for stroke in self.chord.strokes)


def current_platform() -> Platform:
    """Return the platform of the running interpreter."""
    return platform_from_system(sys.platform)


def parse_binding(text: str) -> KeyChord:
    """Parse binding text into a chord, raising on invalid input."""
    return KeyChord.parse(text)


def try_parse_binding(text: str) -> KeyChord | None:
    """Parse binding text, returning ``None`` when it is invalid."""
    try:
        return KeyChord.parse(text)
    except ValueError:
        return None


def validate_binding(text: object, path: str = "binding") -> tuple[ValidationIssue, ...]:
    """Validate binding text without raising."""
    if not isinstance(text, str):
        return (
            ValidationIssue(
                code=CODE_BINDING_INVALID,
                message="Binding must be text",
                path=path,
            ),
        )
    if not text.strip():
        return (
            ValidationIssue(
                code=CODE_BINDING_INVALID,
                message="Binding cannot be blank",
                path=path,
            ),
        )
    try:
        KeyChord.parse(text)
    except ValueError as error:
        return (ValidationIssue(code=CODE_BINDING_INVALID, message=str(error), path=path),)
    return ()


def resolve_binding(chord: KeyChord, platform: Platform | str = Platform.LINUX) -> KeyChord:
    """Resolve every ``Mod`` modifier for a platform."""
    return chord.resolved(platform)


def format_stroke(stroke: KeyStroke) -> str:
    """Return the canonical, platform-independent text form of a stroke."""
    parts = [modifier.capitalize() if modifier != "mod" else "Mod" for modifier in stroke.modifiers]
    parts.append(stroke.key)
    return "+".join(parts)


def format_binding(chord: KeyChord, platform: Platform | str = Platform.LINUX) -> str:
    """Format a chord for display on a platform."""
    return chord.label(platform)


def binding_key(chord: KeyChord, platform: Platform | str = Platform.LINUX) -> str:
    """Return the identity string used for conflict detection."""
    return chord.canonical(platform)


def normalize_binding(text: str, platform: Platform | str = Platform.LINUX) -> str:
    """Parse, resolve and reformat binding text."""
    return format_binding(KeyChord.parse(text), platform)


def match_event(
    chord: KeyChord,
    event: KeyEvent,
    platform: Platform | str = Platform.LINUX,
) -> bool:
    """Return whether an event matches the first stroke of a chord."""
    resolved = chord.resolved(platform)
    return event.matches(resolved.strokes[0])


def detect_conflicts(
    bindings: Iterable[BoundBinding],
    platform: Platform | str = Platform.LINUX,
) -> tuple[BindingConflict, ...]:
    """Group bindings that resolve to the same chord on a platform.

    Bindings with disjoint, non-empty when clauses are reported as potential
    conflicts; an empty when clause makes the conflict definite.
    """
    target = Platform.parse(platform)
    grouped: dict[str, list[BoundBinding]] = {}
    for entry in bindings:
        key = binding_key(entry.chord, target)
        grouped.setdefault(key, []).append(entry)
    conflicts: list[BindingConflict] = []
    for key in sorted(grouped):
        entries = grouped[key]
        if len(entries) < 2:
            continue
        command_ids = tuple(sorted(entry.command_id for entry in entries))
        if len(set(command_ids)) < 2:
            continue
        whens = tuple(entry.when for entry in entries)
        definite = any(not when for when in whens) or len(set(whens)) == 1
        conflicts.append(
            BindingConflict(
                binding=format_binding(entries[0].chord, target),
                command_ids=command_ids,
                whens=whens,
                platform=target,
                definite=definite,
            )
        )
        if len(conflicts) >= MAX_REPORTED_CONFLICTS:
            break
    return tuple(conflicts)


def conflict_issue(conflict: BindingConflict) -> ValidationIssue:
    """Render a conflict as a structured validation issue."""
    joined = ", ".join(conflict.command_ids)
    return ValidationIssue(
        code=CODE_BINDING_CONFLICT,
        message=f"Binding {conflict.binding} is claimed by: {joined}",
        path=f"bindings.{conflict.binding}",
    )


def hint_for(chord: KeyChord | None, platform: Platform | str = Platform.LINUX) -> str:
    """Return a compact hint for a binding, or an empty string."""
    if chord is None:
        return ""
    return format_binding(chord, platform)


def chord_from_event(event: KeyEvent) -> KeyChord:
    """Build a single-stroke chord from a raw event."""
    modifiers: list[str] = []
    if event.ctrl:
        modifiers.append("ctrl")
    if event.meta:
        modifiers.append("meta")
    if event.alt:
        modifiers.append("alt")
    if event.shift:
        modifiers.append("shift")
    return KeyChord(strokes=(KeyStroke(key=event.key, modifiers=tuple(modifiers)),))
