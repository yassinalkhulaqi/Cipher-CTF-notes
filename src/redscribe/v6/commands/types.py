"""Immutable domain contracts for the v6 command center.

The models in this module are shared by the registry, the keybinding engine,
the when-clause evaluator, macro expansion, history, storage and the API. They
carry no wall-clock values: ordering is expressed with monotonic integer
sequences so snapshots, rankings and checksums are reproducible.

Everything here is a frozen slotted dataclass or a closed string enum, and
nested mappings and sequences are copied into plain dictionaries and tuples at
construction time.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, cast

from redscribe.v6.foundation.types import ValidationIssue, canonical_json

API_VERSION = "6.0"

MAX_COMMAND_ID = 96
MAX_TITLE_LENGTH = 160
MAX_CATEGORY_LENGTH = 48
MAX_DESCRIPTION_LENGTH = 512
MAX_KEYWORDS = 12
MAX_BINDINGS = 8
MAX_CHORD_STROKES = 4
MAX_ARGUMENTS = 16
MAX_ARGUMENT_CHOICES = 32
MAX_MACRO_STEPS = 32
MAX_MACRO_INPUTS = 16
MAX_MACROS = 64
MAX_HISTORY = 200
MAX_WHEN_LENGTH = 256

_COMMAND_ID_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$")
_CATEGORY_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9 _-]*$")
_ARGUMENT_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")
_KEYWORD_PATTERN = re.compile(r"^[a-z0-9][a-z0-9 _.-]*$")
_MACRO_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$")
_TEMPLATE_INPUT = re.compile(r"^\$input\.([a-z][a-z0-9_]*)$")
_TEMPLATE_STEP = re.compile(r"^\$\{step(\d+)\.([a-z][a-z0-9_]*)\}$")
_FUNCTION_KEY = re.compile(r"^F([1-9]|1[0-9]|2[0-4])$")

_MODIFIER_ORDER: tuple[str, ...] = ("mod", "ctrl", "meta", "alt", "shift")
_MODIFIER_ALIASES: Mapping[str, str] = {
    "mod": "mod",
    "ctrl": "ctrl",
    "control": "ctrl",
    "ctl": "ctrl",
    "meta": "meta",
    "cmd": "meta",
    "command": "meta",
    "super": "meta",
    "win": "meta",
    "windows": "meta",
    "alt": "alt",
    "option": "alt",
    "opt": "alt",
    "shift": "shift",
}

_NAMED_KEYS: Mapping[str, str] = {
    "esc": "Escape",
    "escape": "Escape",
    "enter": "Enter",
    "return": "Enter",
    "tab": "Tab",
    "space": "Space",
    "spacebar": "Space",
    "backspace": "Backspace",
    "delete": "Delete",
    "del": "Delete",
    "insert": "Insert",
    "ins": "Insert",
    "home": "Home",
    "end": "End",
    "pageup": "PageUp",
    "pgup": "PageUp",
    "pagedown": "PageDown",
    "pgdn": "PageDown",
    "up": "ArrowUp",
    "arrowup": "ArrowUp",
    "down": "ArrowDown",
    "arrowdown": "ArrowDown",
    "left": "ArrowLeft",
    "arrowleft": "ArrowLeft",
    "right": "ArrowRight",
    "arrowright": "ArrowRight",
    "plus": "+",
    "minus": "-",
    "comma": ",",
    "period": ".",
    "slash": "/",
    "backslash": "\\",
    "semicolon": ";",
    "quote": "'",
    "backquote": "`",
    "bracketleft": "[",
    "bracketright": "]",
}

HANDLER_KINDS: frozenset[str] = frozenset({"service", "route", "macro", "external", "noop"})
INVOCATION_SOURCES: frozenset[str] = frozenset({"palette", "keybinding", "macro", "api", "test"})


class Platform(str, Enum):
    """Operating-system families that change modifier resolution."""

    MAC = "mac"
    WINDOWS = "windows"
    LINUX = "linux"

    @classmethod
    def parse(cls, value: Platform | str) -> Platform:
        """Parse a platform name, accepting common aliases."""
        if isinstance(value, cls):
            return value
        text = value.strip().casefold()
        aliases = {
            "mac": cls.MAC,
            "macos": cls.MAC,
            "darwin": cls.MAC,
            "osx": cls.MAC,
            "apple": cls.MAC,
            "windows": cls.WINDOWS,
            "win": cls.WINDOWS,
            "win32": cls.WINDOWS,
            "linux": cls.LINUX,
            "linux2": cls.LINUX,
            "unix": cls.LINUX,
        }
        if text not in aliases:
            raise ValueError(f"Unknown platform: {value}")
        return aliases[text]

    @property
    def primary_modifier(self) -> str:
        """Return the modifier that ``Mod`` resolves to on this platform."""
        return "meta" if self is Platform.MAC else "ctrl"

    @property
    def label(self) -> str:
        """Return the platform's display name."""
        return {"mac": "macOS", "windows": "Windows", "linux": "Linux"}[self.value]


class MatchKind(str, Enum):
    """Why a command matched a query, ordered by specificity."""

    EXACT = "exact"
    PREFIX = "prefix"
    SUBSTRING = "substring"
    KEYWORD = "keyword"
    ACRONYM = "acronym"
    RECENT = "recent"
    NONE = "none"

    @classmethod
    def parse(cls, value: MatchKind | str) -> MatchKind:
        """Parse a match kind from text."""
        if isinstance(value, cls):
            return value
        text = value.strip().casefold()
        for member in cls:
            if member.value == text:
                return member
        raise ValueError(f"Unknown match kind: {value}")


class ArgumentKind(str, Enum):
    """Closed set of argument value shapes accepted by commands."""

    STRING = "string"
    NUMBER = "number"
    BOOLEAN = "boolean"
    CHOICE = "choice"
    ENTITY = "entity"

    @classmethod
    def parse(cls, value: ArgumentKind | str) -> ArgumentKind:
        """Parse an argument kind from text."""
        if isinstance(value, cls):
            return value
        text = value.strip().casefold()
        for member in cls:
            if member.value == text:
                return member
        raise ValueError(f"Unknown argument kind: {value}")


class InvocationStatus(str, Enum):
    """Outcome of a recorded command invocation."""

    OK = "ok"
    FAILED = "failed"
    DENIED = "denied"
    CANCELLED = "cancelled"

    @classmethod
    def parse(cls, value: InvocationStatus | str) -> InvocationStatus:
        """Parse an invocation status from text."""
        if isinstance(value, cls):
            return value
        text = value.strip().casefold()
        for member in cls:
            if member.value == text:
                return member
        raise ValueError(f"Unknown invocation status: {value}")


def canonical_modifier(name: str) -> str:
    """Normalize one modifier name to its canonical spelling."""
    text = name.strip().casefold()
    if text not in _MODIFIER_ALIASES:
        raise ValueError(f"Unknown modifier: {name}")
    return _MODIFIER_ALIASES[text]


def canonical_modifiers(names: Iterable[str]) -> tuple[str, ...]:
    """Normalize, deduplicate and order modifiers canonically."""
    resolved = {canonical_modifier(name) for name in names}
    return tuple(modifier for modifier in _MODIFIER_ORDER if modifier in resolved)


def canonical_key(raw: str) -> str:
    """Normalize a single key name to its canonical spelling."""
    text = raw.strip()
    if not text:
        raise ValueError("Key name cannot be blank")
    if len(text) == 1:
        return text.upper() if text.isalpha() else text
    lowered = text.casefold()
    if lowered in _NAMED_KEYS:
        return _NAMED_KEYS[lowered]
    upper = text.upper()
    if _FUNCTION_KEY.match(upper):
        return upper
    if lowered in {"ctrl", "control", "shift", "alt", "option", "meta", "cmd", "mod"}:
        raise ValueError(f"Expected a key, found modifier: {raw}")
    raise ValueError(f"Unknown key name: {raw}")


def normalize_keyword(raw: str) -> str:
    """Normalize a command keyword to lowercase, space-collapsed text."""
    if not isinstance(raw, str):
        raise ValueError("Keyword must be a string")
    text = " ".join(raw.strip().casefold().split())
    if not text:
        raise ValueError("Keyword cannot be blank")
    if not _KEYWORD_PATTERN.match(text):
        raise ValueError(f"Invalid keyword: {raw}")
    return text


@dataclass(frozen=True, slots=True)
class KeyStroke:
    """One pressed combination such as ``Ctrl+Shift+P``."""

    key: str
    modifiers: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "key", canonical_key(self.key))
        object.__setattr__(self, "modifiers", canonical_modifiers(self.modifiers))
        if "mod" in self.modifiers and {"ctrl", "meta"} & set(self.modifiers):
            raise ValueError("Mod cannot be combined with Ctrl or Meta")

    @classmethod
    def parse(cls, text: str) -> KeyStroke:
        """Parse a stroke such as ``Mod+K`` or ``ctrl+shift+p``."""
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Key stroke cannot be blank")
        parts = [part.strip() for part in text.split("+")]
        if any(not part for part in parts):
            raise ValueError(f"Invalid key stroke: {text}")
        modifiers: list[str] = []
        key = ""
        for position, part in enumerate(parts):
            is_last = position == len(parts) - 1
            if not is_last:
                modifiers.append(canonical_modifier(part))
            else:
                lowered = part.casefold()
                if lowered in _MODIFIER_ALIASES and len(parts) > 1:
                    raise ValueError(f"Key stroke has no key: {text}")
                key = part
        return cls(key=key, modifiers=tuple(modifiers))

    @classmethod
    def from_mapping(cls, raw: Mapping[str, object]) -> KeyStroke:
        """Build a stroke from a decoded mapping."""
        return cls(
            key=str(raw.get("key", "")),
            modifiers=tuple(str(item) for item in _as_sequence(raw.get("modifiers", ()))),
        )

    def resolved(self, platform: Platform | str) -> KeyStroke:
        """Return a copy with ``Mod`` replaced by the platform modifier."""
        target = Platform.parse(platform)
        modifiers: list[str] = []
        for modifier in self.modifiers:
            if modifier == "mod":
                modifiers.append(target.primary_modifier)
            elif modifier not in modifiers:
                modifiers.append(modifier)
        return KeyStroke(key=self.key, modifiers=tuple(modifiers))

    def matches(
        self,
        *,
        key: str,
        ctrl: bool = False,
        meta: bool = False,
        alt: bool = False,
        shift: bool = False,
    ) -> bool:
        """Return whether a raw keyboard event matches this stroke."""
        pressed = {
            "ctrl": ctrl,
            "meta": meta,
            "alt": alt,
            "shift": shift,
        }
        expected = set(self.modifiers)
        if "mod" in expected:
            raise ValueError("Resolve Mod before matching a stroke")
        if any(pressed[modifier] != (modifier in expected) for modifier in pressed):
            return False
        try:
            candidate = canonical_key(key)
        except ValueError:
            return False
        return candidate == self.key

    def label(self, platform: Platform | str = Platform.LINUX) -> str:
        """Return a human-readable, platform-aware label."""
        target = Platform.parse(platform)
        stroke = self.resolved(target)
        if target is Platform.MAC:
            symbols = {"ctrl": "⌃", "meta": "⌘", "alt": "⌥", "shift": "⇧"}
            prefix = "".join(
                symbols[modifier]
                for modifier in ("ctrl", "alt", "shift", "meta")
                if modifier in stroke.modifiers
            )
            return f"{prefix}{_key_label(stroke.key, target)}"
        names = {"ctrl": "Ctrl", "meta": "Meta", "alt": "Alt", "shift": "Shift"}
        parts = [
            names[modifier]
            for modifier in ("ctrl", "meta", "alt", "shift")
            if modifier in stroke.modifiers
        ]
        parts.append(_key_label(stroke.key, target))
        return "+".join(parts)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"key": self.key, "modifiers": list(self.modifiers)}

    def canonical(self) -> str:
        """Return a stable, platform-independent identity string."""
        return "+".join((*self.modifiers, self.key.casefold()))


def _key_label(key: str, platform: Platform) -> str:
    """Render one key for a platform."""
    if platform is Platform.MAC:
        arrows = {
            "ArrowUp": "↑",
            "ArrowDown": "↓",
            "ArrowLeft": "←",
            "ArrowRight": "→",
            "Enter": "↩",
            "Tab": "⇥",
            "Backspace": "⌫",
            "Delete": "⌦",
            "Escape": "⎋",
            "Space": "Space",
        }
        return arrows.get(key, key)
    return key


@dataclass(frozen=True, slots=True)
class KeyChord:
    """A sequence of one or more strokes, e.g. ``Mod+K`` or ``g g``."""

    strokes: tuple[KeyStroke, ...]

    def __post_init__(self) -> None:
        strokes = tuple(self.strokes)
        if not strokes:
            raise ValueError("A key chord needs at least one stroke")
        if len(strokes) > MAX_CHORD_STROKES:
            raise ValueError(f"A key chord supports at most {MAX_CHORD_STROKES} strokes")
        for stroke in strokes:
            if not isinstance(stroke, KeyStroke):
                raise ValueError("Chord strokes must be KeyStroke values")
        object.__setattr__(self, "strokes", strokes)

    @classmethod
    def parse(cls, text: str) -> KeyChord:
        """Parse whitespace-separated strokes into a chord."""
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Key chord cannot be blank")
        return cls(strokes=tuple(KeyStroke.parse(part) for part in text.split()))

    @classmethod
    def from_sequence(cls, raw: Sequence[str | KeyStroke]) -> KeyChord:
        """Parse a mix of stroke text and stroke values."""
        strokes: list[KeyStroke] = []
        for entry in raw:
            strokes.append(KeyStroke.parse(entry) if isinstance(entry, str) else entry)
        return cls(strokes=tuple(strokes))

    @property
    def is_chord(self) -> bool:
        """Return whether the binding needs more than one stroke."""
        return len(self.strokes) > 1

    def resolved(self, platform: Platform | str) -> KeyChord:
        """Return a copy with every ``Mod`` resolved for a platform."""
        target = Platform.parse(platform)
        return KeyChord(strokes=tuple(stroke.resolved(target) for stroke in self.strokes))

    def label(self, platform: Platform | str = Platform.LINUX) -> str:
        """Return a human-readable, platform-aware label."""
        target = Platform.parse(platform)
        return " ".join(stroke.label(target) for stroke in self.strokes)

    def canonical(self, platform: Platform | str = Platform.LINUX) -> str:
        """Return a stable identity string after platform resolution."""
        return " ".join(stroke.canonical() for stroke in self.resolved(platform).strokes)

    def matches_event(
        self,
        *,
        key: str,
        ctrl: bool = False,
        meta: bool = False,
        alt: bool = False,
        shift: bool = False,
    ) -> bool:
        """Return whether an event matches the first stroke of this chord."""
        return self.strokes[0].matches(key=key, ctrl=ctrl, meta=meta, alt=alt, shift=shift)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"strokes": [stroke.as_dict() for stroke in self.strokes]}


@dataclass(frozen=True, slots=True)
class CommandArgument:
    """One typed argument accepted by a command."""

    name: str
    kind: ArgumentKind = ArgumentKind.STRING
    required: bool = False
    default: object = None
    choices: tuple[str, ...] = ()
    description: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _ARGUMENT_PATTERN.match(self.name):
            raise ValueError(f"Invalid argument name: {self.name}")
        object.__setattr__(self, "kind", ArgumentKind.parse(self.kind))
        if not isinstance(self.required, bool):
            raise ValueError("Argument required flag must be a boolean")
        choices = tuple(self.choices)
        if len(choices) > MAX_ARGUMENT_CHOICES:
            raise ValueError(f"Argument supports at most {MAX_ARGUMENT_CHOICES} choices")
        if len(set(choices)) != len(choices):
            raise ValueError("Argument choices must be unique")
        for choice in choices:
            if not isinstance(choice, str) or not choice:
                raise ValueError("Argument choices must be non-empty strings")
        object.__setattr__(self, "choices", choices)
        if self.kind is ArgumentKind.CHOICE and not choices:
            raise ValueError("Choice arguments require choices")
        if self.kind is not ArgumentKind.CHOICE and choices:
            raise ValueError("Only choice arguments may declare choices")
        if len(self.description) > MAX_DESCRIPTION_LENGTH:
            raise ValueError("Argument description is too long")
        if self.default is not None:
            if self.required:
                raise ValueError("Required arguments cannot have a default")
            self.coerce(self.default)

    def coerce(self, raw: object) -> object:
        """Validate and normalize one value for this argument."""
        if raw is None:
            if self.required:
                raise ValueError(f"Argument {self.name} is required")
            return self.default
        if self.kind is ArgumentKind.STRING:
            if not isinstance(raw, str):
                raise ValueError(f"Argument {self.name} must be a string")
            return raw
        if self.kind is ArgumentKind.NUMBER:
            if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                raise ValueError(f"Argument {self.name} must be a number")
            return raw
        if self.kind is ArgumentKind.BOOLEAN:
            if isinstance(raw, bool):
                return raw
            if isinstance(raw, str) and raw.strip().casefold() in {"true", "false"}:
                return raw.strip().casefold() == "true"
            raise ValueError(f"Argument {self.name} must be a boolean")
        if self.kind is ArgumentKind.CHOICE:
            text = str(raw)
            if text not in self.choices:
                raise ValueError(f"Argument {self.name} must be one of: {', '.join(self.choices)}")
            return text
        if self.kind is ArgumentKind.ENTITY:
            if not isinstance(raw, str) or ":" not in raw:
                raise ValueError(f"Argument {self.name} must be a kind:value entity id")
            return raw.strip()
        raise ValueError(f"Unsupported argument kind: {self.kind}")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "kind": self.kind.value,
            "required": self.required,
            "default": self.default,
            "choices": list(self.choices),
            "description": self.description,
        }


@dataclass(frozen=True, slots=True)
class HandlerDescriptor:
    """Data-only description of what a command would invoke.

    Nothing in this package executes the descriptor; the service resolves it
    to a documented target so a host application can act on it.
    """

    kind: str = "service"
    target: str = ""
    payload: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        kind = self.kind.strip().casefold()
        if kind not in HANDLER_KINDS:
            raise ValueError(f"Unknown handler kind: {self.kind}")
        object.__setattr__(self, "kind", kind)
        if not self.target:
            if kind != "noop":
                raise ValueError("Handler target cannot be blank")
            object.__setattr__(self, "target", "noop")
        if not isinstance(self.payload, Mapping):
            raise ValueError("Handler payload must be a mapping")
        object.__setattr__(self, "payload", dict(self.payload))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"kind": self.kind, "target": self.target, "payload": dict(self.payload)}


def _default_handler() -> HandlerDescriptor:
    """Return the inert handler used when none is declared."""
    return HandlerDescriptor(kind="noop", target="noop")


@dataclass(frozen=True, slots=True)
class CommandDefinition:
    """A registered command, its metadata, bindings and handler descriptor."""

    id: str
    title: str
    category: str = "General"
    keywords: tuple[str, ...] = ()
    bindings: tuple[KeyChord, ...] = ()
    when: str = ""
    enabled: bool = True
    handler: HandlerDescriptor = field(default_factory=_default_handler)
    arguments: tuple[CommandArgument, ...] = ()
    description: str = ""
    hidden: bool = False
    priority: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not _COMMAND_ID_PATTERN.match(self.id):
            raise ValueError(f"Invalid command id: {self.id}")
        if len(self.id) > MAX_COMMAND_ID:
            raise ValueError(f"Command id exceeds {MAX_COMMAND_ID} characters")
        title = self.title.strip() if isinstance(self.title, str) else ""
        if not title:
            raise ValueError("Command title cannot be blank")
        if len(title) > MAX_TITLE_LENGTH:
            raise ValueError(f"Command title exceeds {MAX_TITLE_LENGTH} characters")
        object.__setattr__(self, "title", title)
        category = self.category.strip() if isinstance(self.category, str) else ""
        if not category or not _CATEGORY_PATTERN.match(category):
            raise ValueError(f"Invalid command category: {self.category}")
        if len(category) > MAX_CATEGORY_LENGTH:
            raise ValueError(f"Command category exceeds {MAX_CATEGORY_LENGTH} characters")
        object.__setattr__(self, "category", category)
        keywords = tuple(normalize_keyword(keyword) for keyword in self.keywords)
        if len(set(keywords)) != len(keywords):
            raise ValueError("Command keywords must be unique")
        if len(keywords) > MAX_KEYWORDS:
            raise ValueError(f"Command supports at most {MAX_KEYWORDS} keywords")
        object.__setattr__(self, "keywords", keywords)
        raw_bindings = cast("Sequence[KeyChord | str]", self.bindings)
        bindings = tuple(
            KeyChord.parse(entry) if isinstance(entry, str) else entry for entry in raw_bindings
        )
        if len(bindings) > MAX_BINDINGS:
            raise ValueError(f"Command supports at most {MAX_BINDINGS} bindings")
        if len({binding.canonical() for binding in bindings}) != len(bindings):
            raise ValueError("Command bindings must be unique")
        object.__setattr__(self, "bindings", bindings)
        when = self.when.strip() if isinstance(self.when, str) else ""
        if len(when) > MAX_WHEN_LENGTH:
            raise ValueError(f"When clause exceeds {MAX_WHEN_LENGTH} characters")
        object.__setattr__(self, "when", when)
        if not isinstance(self.enabled, bool) or not isinstance(self.hidden, bool):
            raise ValueError("Command flags must be booleans")
        if not isinstance(self.handler, HandlerDescriptor):
            raise ValueError("Command handler must be a HandlerDescriptor")
        arguments = tuple(self.arguments)
        if len(arguments) > MAX_ARGUMENTS:
            raise ValueError(f"Command supports at most {MAX_ARGUMENTS} arguments")
        names = [argument.name for argument in arguments]
        if len(set(names)) != len(names):
            raise ValueError("Command argument names must be unique")
        object.__setattr__(self, "arguments", arguments)
        if len(self.description) > MAX_DESCRIPTION_LENGTH:
            raise ValueError("Command description is too long")
        if isinstance(self.priority, bool) or not isinstance(self.priority, int):
            raise ValueError("Command priority must be an integer")

    @property
    def has_handler(self) -> bool:
        """Return whether the command points at an invocable target."""
        return self.handler.kind != "noop"

    def argument(self, name: str) -> CommandArgument | None:
        """Return one declared argument by name."""
        return next((argument for argument in self.arguments if argument.name == name), None)

    def bind_arguments(self, values: Mapping[str, object]) -> dict[str, object]:
        """Validate and fill arguments from a raw mapping."""
        unknown = sorted(set(values) - {argument.name for argument in self.arguments})
        if unknown:
            raise ValueError(f"Unknown arguments: {', '.join(unknown)}")
        resolved: dict[str, object] = {}
        for argument in self.arguments:
            resolved[argument.name] = argument.coerce(values.get(argument.name))
        return resolved

    def search_text(self) -> str:
        """Return the lowercase text used by fuzzy search."""
        parts = (self.id, self.title, self.category, self.description, *self.keywords)
        return " ".join(part for part in parts if part).casefold()

    def with_enabled(self, enabled: bool) -> CommandDefinition:
        """Return a copy toggled on or off."""
        return _replace_command(self, enabled=enabled)

    def with_when(self, when: str) -> CommandDefinition:
        """Return a copy with a different when clause."""
        return _replace_command(self, when=when)

    def with_bindings(self, bindings: tuple[KeyChord, ...]) -> CommandDefinition:
        """Return a copy with different key bindings."""
        return _replace_command(self, bindings=bindings)

    def with_priority(self, priority: int) -> CommandDefinition:
        """Return a copy with a different search priority."""
        return _replace_command(self, priority=priority)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "title": self.title,
            "category": self.category,
            "keywords": list(self.keywords),
            "bindings": [binding.as_dict() for binding in self.bindings],
            "when": self.when,
            "enabled": self.enabled,
            "handler": self.handler.as_dict(),
            "arguments": [argument.as_dict() for argument in self.arguments],
            "description": self.description,
            "hidden": self.hidden,
            "priority": self.priority,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> CommandDefinition:
        """Build a command from a decoded payload."""
        if not isinstance(raw, Mapping):
            raise ValueError("Command payload must be a mapping")
        handler_raw = raw.get("handler", {})
        handler = (
            HandlerDescriptor(
                kind=str(handler_raw.get("kind", "noop")),
                target=str(handler_raw.get("target", "noop")),
                payload=_as_mapping(handler_raw.get("payload", {})),
            )
            if isinstance(handler_raw, Mapping)
            else _default_handler()
        )
        bindings = raw.get("bindings", ())
        binding_entries: list[KeyChord] = []
        if isinstance(bindings, str):
            binding_entries.append(KeyChord.parse(bindings))
        elif isinstance(bindings, Sequence):
            for entry in bindings:
                if isinstance(entry, KeyChord):
                    binding_entries.append(entry)
                elif isinstance(entry, str):
                    binding_entries.append(KeyChord.parse(entry))
                elif isinstance(entry, Mapping):
                    binding_entries.append(_chord_from_wire(entry))
                else:
                    raise ValueError(f"Unsupported binding entry: {entry!r}")
        arguments_raw = raw.get("arguments", ())
        arguments: list[CommandArgument] = []
        if isinstance(arguments_raw, Sequence):
            for entry in arguments_raw:
                if not isinstance(entry, Mapping):
                    raise ValueError("Argument entries must be mappings")
                arguments.append(
                    CommandArgument(
                        name=str(entry.get("name", "")),
                        kind=ArgumentKind.parse(str(entry.get("kind", "string"))),
                        required=bool(entry.get("required", False)),
                        default=entry.get("default"),
                        choices=tuple(str(item) for item in _as_sequence(entry.get("choices", ()))),
                        description=str(entry.get("description", "")),
                    )
                )
        return cls(
            id=str(raw.get("id", "")),
            title=str(raw.get("title", "")),
            category=str(raw.get("category", "General")),
            keywords=tuple(str(item) for item in _as_sequence(raw.get("keywords", ()))),
            bindings=tuple(binding_entries),
            when=str(raw.get("when", "")),
            enabled=bool(raw.get("enabled", True)),
            handler=handler,
            arguments=tuple(arguments),
            description=str(raw.get("description", "")),
            hidden=bool(raw.get("hidden", False)),
            priority=int(raw.get("priority", 0)),
        )


def _replace_command(command: CommandDefinition, **changes: object) -> CommandDefinition:
    """Return a copy of a command with selected fields replaced."""
    values: dict[str, object] = {
        "id": command.id,
        "title": command.title,
        "category": command.category,
        "keywords": command.keywords,
        "bindings": command.bindings,
        "when": command.when,
        "enabled": command.enabled,
        "handler": command.handler,
        "arguments": command.arguments,
        "description": command.description,
        "hidden": command.hidden,
        "priority": command.priority,
    }
    values.update(changes)
    return CommandDefinition(**cast("Any", values))


def _chord_from_wire(raw: Mapping[str, object]) -> KeyChord:
    """Build a chord from a decoded wire mapping."""
    if isinstance(raw.get("text"), str):
        return KeyChord.parse(str(raw["text"]))
    strokes = raw.get("strokes", ())
    if not isinstance(strokes, Sequence) or isinstance(strokes, (str, bytes)):
        raise ValueError("Binding strokes must be a sequence")
    parsed: list[KeyStroke] = []
    for stroke in cast("Sequence[object]", strokes):
        if isinstance(stroke, KeyStroke):
            parsed.append(stroke)
        elif isinstance(stroke, str):
            parsed.append(KeyStroke.parse(stroke))
        elif isinstance(stroke, Mapping):
            parsed.append(KeyStroke.from_mapping(stroke))
        else:
            raise ValueError(f"Unsupported stroke entry: {stroke!r}")
    return KeyChord(strokes=tuple(parsed))


@dataclass(frozen=True, slots=True)
class MacroStep:
    """One command invocation inside a macro chain."""

    command_id: str
    arguments: Mapping[str, str] = field(default_factory=dict)
    label: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.command_id, str) or not _COMMAND_ID_PATTERN.match(self.command_id):
            raise ValueError(f"Invalid macro step command: {self.command_id}")
        if not isinstance(self.arguments, Mapping):
            raise ValueError("Macro step arguments must be a mapping")
        arguments: dict[str, str] = {}
        for key, value in self.arguments.items():
            if not isinstance(key, str) or not _ARGUMENT_PATTERN.match(key):
                raise ValueError(f"Invalid macro argument name: {key}")
            if not isinstance(value, str):
                raise ValueError("Macro argument templates must be strings")
            arguments[key] = value
        object.__setattr__(self, "arguments", arguments)
        if len(self.label) > MAX_TITLE_LENGTH:
            raise ValueError("Macro step label is too long")

    def input_refs(self) -> tuple[str, ...]:
        """Return referenced macro input names in declaration order."""
        names: list[str] = []
        for value in self.arguments.values():
            match = _TEMPLATE_INPUT.match(value)
            if match and match.group(1) not in names:
                names.append(match.group(1))
        return tuple(names)

    def step_refs(self) -> tuple[tuple[int, str], ...]:
        """Return referenced step positions and argument names."""
        refs: list[tuple[int, str]] = []
        for value in self.arguments.values():
            match = _TEMPLATE_STEP.match(value)
            if match:
                refs.append((int(match.group(1)), match.group(2)))
        return tuple(refs)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "command_id": self.command_id,
            "arguments": dict(self.arguments),
            "label": self.label,
        }


@dataclass(frozen=True, slots=True)
class MacroDefinition:
    """A named, ordered chain of command invocations."""

    name: str
    title: str
    steps: tuple[MacroStep, ...]
    description: str = ""
    inputs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _MACRO_NAME_PATTERN.match(self.name):
            raise ValueError(f"Invalid macro name: {self.name}")
        if not self.title.strip():
            raise ValueError("Macro title cannot be blank")
        steps = tuple(self.steps)
        if not steps:
            raise ValueError("A macro needs at least one step")
        if len(steps) > MAX_MACRO_STEPS:
            raise ValueError(f"A macro supports at most {MAX_MACRO_STEPS} steps")
        object.__setattr__(self, "steps", steps)
        inputs = tuple(self.inputs)
        if len(inputs) > MAX_MACRO_INPUTS:
            raise ValueError(f"A macro supports at most {MAX_MACRO_INPUTS} inputs")
        for name in inputs:
            if not isinstance(name, str) or not _ARGUMENT_PATTERN.match(name):
                raise ValueError(f"Invalid macro input name: {name}")
        if len(set(inputs)) != len(inputs):
            raise ValueError("Macro inputs must be unique")
        object.__setattr__(self, "inputs", inputs)
        if len(self.description) > MAX_DESCRIPTION_LENGTH:
            raise ValueError("Macro description is too long")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "title": self.title,
            "steps": [step.as_dict() for step in self.steps],
            "description": self.description,
            "inputs": list(self.inputs),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> MacroDefinition:
        """Build a macro from a decoded payload."""
        if not isinstance(raw, Mapping):
            raise ValueError("Macro payload must be a mapping")
        raw_steps = raw.get("steps", ())
        if not isinstance(raw_steps, Sequence):
            raise ValueError("Macro steps must be a sequence")
        steps: list[MacroStep] = []
        for entry in raw_steps:
            if not isinstance(entry, Mapping):
                raise ValueError("Macro steps must be mappings")
            arguments = entry.get("arguments", {})
            if not isinstance(arguments, Mapping):
                raise ValueError("Macro step arguments must be a mapping")
            steps.append(
                MacroStep(
                    command_id=str(entry.get("command_id", "")),
                    arguments={str(key): str(value) for key, value in arguments.items()},
                    label=str(entry.get("label", "")),
                )
            )
        return cls(
            name=str(raw.get("name", "")),
            title=str(raw.get("title", "")),
            steps=tuple(steps),
            description=str(raw.get("description", "")),
            inputs=tuple(str(item) for item in _as_sequence(raw.get("inputs", ()))),
        )


@dataclass(frozen=True, slots=True)
class InvocationRecord:
    """One sequenced command invocation kept by the history log."""

    sequence: int
    command_id: str
    arguments: Mapping[str, object] = field(default_factory=dict)
    status: InvocationStatus = InvocationStatus.OK
    source: str = "palette"
    macro: str = ""

    def __post_init__(self) -> None:
        if isinstance(self.sequence, bool) or not isinstance(self.sequence, int):
            raise ValueError("Invocation sequence must be an integer")
        if self.sequence < 1:
            raise ValueError("Invocation sequence must be positive")
        if not isinstance(self.command_id, str) or not _COMMAND_ID_PATTERN.match(self.command_id):
            raise ValueError(f"Invalid invocation command id: {self.command_id}")
        object.__setattr__(self, "status", InvocationStatus.parse(self.status))
        source = self.source.strip().casefold()
        if source not in INVOCATION_SOURCES:
            raise ValueError(f"Unknown invocation source: {self.source}")
        object.__setattr__(self, "source", source)
        if self.macro and not _MACRO_NAME_PATTERN.match(self.macro):
            raise ValueError(f"Invalid invocation macro: {self.macro}")
        if not isinstance(self.arguments, Mapping):
            raise ValueError("Invocation arguments must be a mapping")
        object.__setattr__(self, "arguments", dict(self.arguments))

    def key(self) -> str:
        """Return a deduplication key for the invocation."""
        return canonical_json(
            {
                "command": self.command_id,
                "arguments": self.arguments,
                "macro": self.macro,
            }
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "command_id": self.command_id,
            "arguments": dict(self.arguments),
            "status": self.status.value,
            "source": self.source,
            "macro": self.macro,
        }


def _as_sequence(value: object) -> Sequence[object]:
    """Return a sequence view of a value, treating scalars as singletons."""
    if value is None:
        return ()
    if isinstance(value, (str, bytes)):
        return (value,)
    if isinstance(value, Sequence):
        return value
    return (value,)


def _as_mapping(value: object) -> Mapping[str, object]:
    """Return a string-keyed mapping view of a value."""
    if isinstance(value, Mapping):
        return {str(key): item for key, item in value.items()}
    return {}


def platform_from_system(system: str) -> Platform:
    """Map a ``sys.platform``-style string onto a supported platform."""
    text = system.strip().casefold()
    if text.startswith("darwin") or text.startswith("mac"):
        return Platform.MAC
    if text.startswith("win"):
        return Platform.WINDOWS
    return Platform.LINUX


def binding_template(text: str) -> tuple[str, ...]:
    """Split a macro argument template into its referenced symbols."""
    match = _TEMPLATE_INPUT.match(text)
    if match:
        return (f"input:{match.group(1)}",)
    match = _TEMPLATE_STEP.match(text)
    if match:
        return (f"step:{match.group(1)}:{match.group(2)}",)
    return ()


def is_command_id(value: object) -> bool:
    """Return whether a value is a well-formed command identifier."""
    return isinstance(value, str) and _COMMAND_ID_PATTERN.match(value) is not None


def first_issue(issues: Iterable[ValidationIssue]) -> ValidationIssue | None:
    """Return the first issue of an iterable, if any."""
    for entry in issues:
        return entry
    return None
