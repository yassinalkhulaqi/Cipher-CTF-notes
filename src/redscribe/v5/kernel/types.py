"""Core types for the v5 interface kernel.

Everything in this module is immutable by convention. The kernel treats interface
state as a value: commands receive a :class:`CommandContext`, return a
:class:`CommandResult`, and never mutate the context they were given. This makes
dispatch deterministic and trivially testable, and it keeps the frontend model
and the backend model in lockstep.

Wall-clock time is deliberately absent. Ordering is expressed with monotonic
integer sequences so snapshots and event streams replay identically in tests,
in a local session, and in a CI runner.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Final

__all__ = [
    "Capability",
    "CommandContext",
    "CommandId",
    "CommandResult",
    "CommandSpec",
    "CommandStatus",
    "Density",
    "Direction",
    "EventKind",
    "FocusRegion",
    "InterfaceEvent",
    "KeyBinding",
    "MotionPolicy",
    "PreferenceSnapshot",
    "SurfaceId",
    "ThemeName",
    "ThemePreference",
    "TokenDefinition",
    "TokenGroup",
    "command_id",
    "normalize_token",
    "surface_id",
    "validate_command_spec",
]

_MODIFIER_ALIASES: Final[Mapping[str, str]] = {
    "ctrl": "Ctrl",
    "control": "Ctrl",
    "cmd": "Cmd",
    "meta": "Cmd",
    "command": "Cmd",
    "alt": "Alt",
    "option": "Alt",
    "shift": "Shift",
    "super": "Super",
}

_MODIFIER_ORDER: Final[tuple[str, ...]] = ("Ctrl", "Cmd", "Alt", "Shift", "Super")

_ALLOWED_KEYS: Final[frozenset[str]] = frozenset(
    set("abcdefghijklmnopqrstuvwxyz0123456789")
    | {
        "escape",
        "enter",
        "space",
        "tab",
        "backspace",
        "delete",
        "home",
        "end",
        "pageup",
        "pagedown",
        "arrowup",
        "arrowdown",
        "arrowleft",
        "arrowright",
        "slash",
        "question",
        "plus",
        "minus",
        "equal",
        "comma",
        "period",
        "f1",
        "f2",
        "f3",
        "f4",
        "f5",
        "f6",
        "f7",
        "f8",
        "f9",
        "f10",
        "f11",
        "f12",
    }
)


class ThemeName(Enum):
    """Named palettes shipped with the interface kernel."""

    LIGHT = "light"
    GRAPHITE = "graphite"
    OCEAN = "ocean"
    EMBER = "ember"

    @property
    def label(self) -> str:
        """Human-readable label for pickers and menus."""
        return {
            ThemeName.LIGHT: "Paper",
            ThemeName.GRAPHITE: "Graphite",
            ThemeName.OCEAN: "Ocean",
            ThemeName.EMBER: "Ember",
        }[self]

    @property
    def dark(self) -> bool:
        """True when the palette paints dark surfaces behind light text."""
        return self in (ThemeName.GRAPHITE, ThemeName.OCEAN, ThemeName.EMBER)


class Density(Enum):
    """Vertical rhythm presets shared by every panel."""

    COMPACT = "compact"
    DEFAULT = "default"
    COMFORTABLE = "comfortable"

    @property
    def row_height(self) -> int:
        """Canonical row height in CSS pixels."""
        return {
            Density.COMPACT: 26,
            Density.DEFAULT: 34,
            Density.COMFORTABLE: 44,
        }[self]

    @property
    def gap(self) -> int:
        """Canonical gap between adjacent rows in CSS pixels."""
        return {Density.COMPACT: 2, Density.DEFAULT: 6, Density.COMFORTABLE: 10}[self]

    def scale(self, lines: int) -> int:
        """Height for a block spanning ``lines`` rows, including gaps."""
        if lines < 1:
            return 0
        return lines * self.row_height + (lines - 1) * self.gap


class MotionPolicy(Enum):
    """How much animation the interface is allowed to use."""

    FULL = "full"
    SUBTLE = "subtle"
    OFF = "off"

    @property
    def factor(self) -> float:
        """Multiplier applied to every declared duration."""
        return {MotionPolicy.FULL: 1.0, MotionPolicy.SUBTLE: 0.4, MotionPolicy.OFF: 0.0}[self]

    def duration(self, milliseconds: int) -> int:
        """Scale a base duration without ever producing a negative value."""
        return int(max(0, milliseconds) * self.factor)


class Direction(Enum):
    """Document writing direction."""

    LTR = "ltr"
    RTL = "rtl"

    @property
    def mirrored(self) -> bool:
        """True when start/end edges are reversed."""
        return self is Direction.RTL


class FocusRegion(Enum):
    """Named regions that can own keyboard focus."""

    NONE = "none"
    NAV = "nav"
    COMMAND = "command"
    CONTENT = "content"
    INSPECTOR = "inspector"
    OVERLAY = "overlay"
    INPUT = "input"


class Capability(Enum):
    """Coarse permissions used to gate command availability."""

    SEARCH = "search"
    EDIT = "edit"
    EXPORT = "export"
    VAULT = "vault"
    AUTOMATION = "automation"
    GRAPH = "graph"
    SETTINGS = "settings"


class EventKind(Enum):
    """Interface events emitted by the kernel."""

    COMMAND_INVOKED = "command.invoked"
    COMMAND_REJECTED = "command.rejected"
    PREFERENCE_CHANGED = "preference.changed"
    FOCUS_CHANGED = "focus.changed"
    SURFACE_CHANGED = "surface.changed"
    TRANSACTION_COMMITTED = "transaction.committed"
    TRANSACTION_ROLLED_BACK = "transaction.rolled_back"


class CommandStatus(Enum):
    """Outcome categories for command dispatch."""

    OK = "ok"
    DISABLED = "disabled"
    FORBIDDEN = "forbidden"
    UNKNOWN = "unknown"
    INVALID = "invalid"
    FAILED = "failed"


class TokenGroup(Enum):
    """Token buckets exposed to stylesheets."""

    COLOR = "color"
    SPACE = "space"
    TYPE = "type"
    RADIUS = "radius"
    ELEVATION = "elevation"
    MOTION = "motion"
    LAYOUT = "layout"
    BORDER = "border"


def normalize_token(name: str) -> str:
    """Normalize a token name to lowercase kebab-case.

    Mixed separators are accepted on input so hand-written CSS keeps working,
    but the canonical form is always ``group-item-variant``.
    """
    cleaned = name.strip().lower().replace("_", "-").replace(" ", "-")
    parts = [part for part in cleaned.split("-") if part]
    if not parts:
        return ""
    return "-".join(parts)


def _identifier(value: str, label: str) -> str:
    """Validate and canonicalize a dotted identifier."""
    cleaned = value.strip().lower()
    if not cleaned:
        raise ValueError(f"{label} must not be empty")
    parts = cleaned.split(".")
    if any(not part or not part.replace("-", "").replace("_", "").isalnum() for part in parts):
        raise ValueError(f"{label} has an invalid segment: {value!r}")
    return cleaned


def surface_id(value: str) -> str:
    """Return a canonical surface identifier such as ``workbench.main``."""
    return _identifier(value, "surface id")


def command_id(value: str) -> str:
    """Return a canonical command identifier such as ``file.save``."""
    return _identifier(value, "command id")


@dataclass(frozen=True, slots=True)
class SurfaceId:
    """A validated reference to a named UI surface."""

    value: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "value", surface_id(self.value))

    @property
    def segments(self) -> tuple[str, ...]:
        """Dot-separated parts of the identifier."""
        return tuple(self.value.split("."))

    @property
    def namespace(self) -> str:
        """First segment, used for grouping in navigation."""
        return self.segments[0]

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class CommandId:
    """A validated reference to a command."""

    value: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "value", command_id(self.value))

    @property
    def segments(self) -> tuple[str, ...]:
        """Dot-separated parts of the identifier."""
        return tuple(self.value.split("."))

    @property
    def group(self) -> str:
        """First segment, e.g. ``file`` in ``file.save``."""
        return self.segments[0]

    @property
    def action(self) -> str:
        """Last segment, e.g. ``save`` in ``file.save``."""
        return self.segments[-1]

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class KeyBinding:
    """A parsed keyboard chord.

    ``parse`` is intentionally strict: an unknown modifier or key is an error,
    never a silently ignored token, because a mistyped shortcut in a
    keyboard-first product is a usability bug.
    """

    modifiers: tuple[str, ...] = ()
    key: str = "k"

    def __post_init__(self) -> None:
        object.__setattr__(self, "key", self.key.strip().lower())
        if self.key not in _ALLOWED_KEYS:
            raise ValueError(f"unsupported key: {self.key!r}")
        ordered = tuple(
            modifier
            for modifier in _MODIFIER_ORDER
            if modifier.lower() in {item.lower() for item in self.modifiers}
        )
        object.__setattr__(self, "modifiers", ordered)

    @classmethod
    def parse(cls, text: str) -> KeyBinding:
        """Parse a chord such as ``Ctrl+Shift+K`` or ``Escape``."""
        parts = [part.strip() for part in text.split("+") if part.strip()]
        if not parts:
            raise ValueError("keybinding must contain a key")
        modifiers = parts[:-1]
        key = parts[-1].lower()
        normalized: list[str] = []
        for modifier in modifiers:
            alias = _MODIFIER_ALIASES.get(modifier.lower())
            if alias is None:
                raise ValueError(f"unsupported modifier: {modifier!r}")
            normalized.append(alias)
        if len(set(normalized)) != len(normalized):
            raise ValueError(f"duplicate modifier in {text!r}")
        return cls(modifiers=tuple(normalized), key=key)

    def matches(self, other: KeyBinding) -> bool:
        """True when both chords describe the same key and modifiers."""
        return self.key == other.key and self.modifiers == other.modifiers

    def display(self, platform: str = "desktop") -> str:
        """Render a chord with platform-appropriate modifier glyphs."""
        glyphs = {
            "Ctrl": "⌃" if platform == "mac" else "Ctrl",
            "Cmd": "⌘" if platform == "mac" else "Meta",
            "Alt": "⌥" if platform == "mac" else "Alt",
            "Shift": "⇧" if platform == "mac" else "Shift",
            "Super": "◆",
        }
        pieces = [glyphs[item] for item in self.modifiers]
        pieces.append(self.key.upper())
        return ("+" if platform != "mac" else "").join(pieces)

    def __str__(self) -> str:
        return "+".join([*self.modifiers, self.key.upper()])


@dataclass(frozen=True, slots=True)
class CommandSpec:
    """Registration record for one command."""

    id: CommandId
    title: str
    category: str
    summary: str = ""
    binding: KeyBinding | None = None
    keywords: tuple[str, ...] = ()
    requires: frozenset[Capability] = frozenset()
    icon: str = "circle"
    priority: int = 0
    hidden: bool = False
    danger: bool = False

    def search_text(self) -> str:
        """Concatenated haystack used by the palette fuzzy matcher."""
        words = [self.title, self.category, self.summary, str(self.id)]
        words.extend(self.keywords)
        return " ".join(word for word in words if word).lower()

    def allowed_for(self, capabilities: frozenset[Capability]) -> bool:
        """True when the caller holds every required capability."""
        return self.requires.issubset(capabilities)

    def with_priority(self, priority: int) -> CommandSpec:
        """Return a copy with a different display priority."""
        return CommandSpec(
            id=self.id,
            title=self.title,
            category=self.category,
            summary=self.summary,
            binding=self.binding,
            keywords=self.keywords,
            requires=self.requires,
            icon=self.icon,
            priority=priority,
            hidden=self.hidden,
            danger=self.danger,
        )


def validate_command_spec(spec: CommandSpec) -> tuple[str, ...]:
    """Return every validation problem with a spec, in stable order."""
    problems: list[str] = []
    if not spec.title.strip():
        problems.append("title must not be blank")
    if not spec.category.strip():
        problems.append("category must not be blank")
    if len(spec.title) > 80:
        problems.append("title must be at most 80 characters")
    if len(spec.summary) > 240:
        problems.append("summary must be at most 240 characters")
    if spec.priority < -100 or spec.priority > 100:
        problems.append("priority must be between -100 and 100")
    if any(not keyword.strip() for keyword in spec.keywords):
        problems.append("keywords must not contain blank values")
    return tuple(problems)


@dataclass(frozen=True, slots=True)
class ThemePreference:
    """User-controlled interface preferences."""

    theme: ThemeName = ThemeName.LIGHT
    density: Density = Density.DEFAULT
    motion: MotionPolicy = MotionPolicy.FULL
    direction: Direction = Direction.LTR
    scale: float = 1.0
    high_contrast: bool = False
    focus_region: FocusRegion = FocusRegion.NONE

    def __post_init__(self) -> None:
        if not 0.75 <= self.scale <= 1.5:
            raise ValueError("scale must be between 0.75 and 1.5")

    def with_theme(self, theme: ThemeName) -> ThemePreference:
        """Return a copy with a different palette."""
        return ThemePreference(
            theme=theme,
            density=self.density,
            motion=self.motion,
            direction=self.direction,
            scale=self.scale,
            high_contrast=self.high_contrast,
            focus_region=self.focus_region,
        )

    def with_density(self, density: Density) -> ThemePreference:
        """Return a copy with a different vertical rhythm."""
        return ThemePreference(
            theme=self.theme,
            density=density,
            motion=self.motion,
            direction=self.direction,
            scale=self.scale,
            high_contrast=self.high_contrast,
            focus_region=self.focus_region,
        )

    def with_motion(self, motion: MotionPolicy) -> ThemePreference:
        """Return a copy with a different motion policy."""
        return ThemePreference(
            theme=self.theme,
            density=self.density,
            motion=motion,
            direction=self.direction,
            scale=self.scale,
            high_contrast=self.high_contrast,
            focus_region=self.focus_region,
        )

    def with_focus(self, region: FocusRegion) -> ThemePreference:
        """Return a copy with a different focused region."""
        return ThemePreference(
            theme=self.theme,
            density=self.density,
            motion=self.motion,
            direction=self.direction,
            scale=self.scale,
            high_contrast=self.high_contrast,
            focus_region=region,
        )

    def css_attributes(self) -> Mapping[str, str]:
        """Document attributes applied by the frontend theme provider."""
        return {
            "data-v5-theme": self.theme.value,
            "data-v5-density": self.density.value,
            "data-v5-motion": self.motion.value,
            "data-v5-contrast": "high" if self.high_contrast else "normal",
            "data-v5-focus": self.focus_region.value,
            "dir": self.direction.value,
        }


@dataclass(frozen=True, slots=True)
class CommandContext:
    """Everything a command handler may inspect."""

    surface: SurfaceId
    focus: FocusRegion = FocusRegion.NONE
    capabilities: frozenset[Capability] = frozenset()
    query: str = ""
    selection: tuple[str, ...] = ()
    payload: Mapping[str, str] = field(default_factory=dict)
    revision: int = 0

    def with_query(self, query: str) -> CommandContext:
        """Return a copy with a new palette query."""
        return CommandContext(
            surface=self.surface,
            focus=self.focus,
            capabilities=self.capabilities,
            query=query,
            selection=self.selection,
            payload=self.payload,
            revision=self.revision,
        )

    def has(self, capability: Capability) -> bool:
        """True when a capability is present in this context."""
        return capability in self.capabilities


@dataclass(frozen=True, slots=True)
class CommandResult:
    """Normalized outcome of a command invocation."""

    id: CommandId
    status: CommandStatus
    message: str = ""
    surface: SurfaceId | None = None
    focus: FocusRegion | None = None
    effects: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        """True when the command succeeded."""
        return self.status is CommandStatus.OK

    @classmethod
    def success(
        cls,
        command: CommandId,
        message: str = "",
        effects: Sequence[str] = (),
    ) -> CommandResult:
        """Build a successful result."""
        return cls(id=command, status=CommandStatus.OK, message=message, effects=tuple(effects))

    @classmethod
    def failure(cls, command: CommandId, status: CommandStatus, message: str) -> CommandResult:
        """Build a non-successful result."""
        return cls(id=command, status=status, message=message)


@dataclass(frozen=True, slots=True)
class InterfaceEvent:
    """One durable, ordered interface event."""

    sequence: int
    kind: EventKind
    topic: str
    fields: tuple[tuple[str, str], ...] = ()

    def field(self, key: str) -> str | None:
        """Look up a string field by key."""
        for name, value in self.fields:
            if name == key:
                return value
        return None

    def redacted(self, secrets: frozenset[str]) -> InterfaceEvent:
        """Return a copy with secret values replaced by ``[redacted]``."""
        safe: list[tuple[str, str]] = []
        for name, value in self.fields:
            if any(secret and secret in value for secret in secrets):
                safe.append((name, "[redacted]"))
            else:
                safe.append((name, value))
        return InterfaceEvent(self.sequence, self.kind, self.topic, tuple(safe))


@dataclass(frozen=True, slots=True)
class TokenDefinition:
    """A single design token resolved for one theme."""

    name: str
    value: str
    group: TokenGroup
    dark_value: str | None = None

    def __post_init__(self) -> None:
        canonical = normalize_token(self.name)
        if not canonical:
            raise ValueError("token name must not be empty")
        object.__setattr__(self, "name", canonical)

    def css_name(self) -> str:
        """Custom property name, e.g. ``--v5-color-accent``."""
        return f"--v5-{self.name}"

    def resolve(self, dark: bool) -> str:
        """Pick the light or dark value."""
        if dark and self.dark_value is not None:
            return self.dark_value
        return self.value


@dataclass(frozen=True, slots=True)
class PreferenceSnapshot:
    """Immutable preference state at one revision."""

    revision: int
    preferences: ThemePreference
    label: str = ""
    tags: tuple[str, ...] = ()

    def describe(self) -> str:
        """One-line summary for history lists."""
        suffix = f" — {self.label}" if self.label else ""
        return (
            f"r{self.revision}: {self.preferences.theme.value}/"
            f"{self.preferences.density.value}{suffix}"
        )
