"""Immutable contracts for the v6 theme and motion design system.

The theme layer models a design system as typed tokens: semantic color roles,
a spacing scale, radii, typography, elevation, z-index layers and motion
duration/easing pairs. Everything in this module is a frozen slotted
dataclass, values are validated at construction time, and no function reads a
clock or a random source. Rendering (CSS) and persistence live in sibling
modules so the contracts stay dependency free.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from enum import Enum

from redscribe.v6.foundation.types import ValidationIssue, canonical_json

MAX_THEME_ID_LENGTH = 64
MAX_THEME_NAME_LENGTH = 96
MAX_TOKEN_NAME_LENGTH = 96
MAX_TOKEN_VALUE_LENGTH = 256
MAX_TOKENS = 512
MAX_TRANSITIONS = 64
MANIFEST_SCHEMA = "redscribe.theme/1"

THEME_ID_PATTERN = r"^[a-z][a-z0-9-]{0,63}$"
TOKEN_NAME_PATTERN = r"^[a-z][a-z0-9]*(\.[a-z0-9-]+)+$"

_HEX_COLOR = re.compile(r"^#[0-9a-f]{6}$")
_THEME_ID = re.compile(THEME_ID_PATTERN)
_TOKEN_NAME = re.compile(TOKEN_NAME_PATTERN)
_SAFE_ID_CHARS = re.compile(r"[^a-z0-9]+")


class TokenGroup(str, Enum):
    """Coarse classification of a design token."""

    COLOR = "color"
    SPACING = "spacing"
    RADIUS = "radius"
    TYPOGRAPHY = "typography"
    ELEVATION = "elevation"
    Z_INDEX = "z"
    MOTION = "motion"

    @classmethod
    def parse(cls, value: TokenGroup | str) -> TokenGroup:
        """Parse a token group from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown token group: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class TokenKind(str, Enum):
    """The value type a token carries, used for rendering decisions."""

    COLOR = "color"
    DIMENSION = "dimension"
    FONT_FAMILY = "font-family"
    FONT_SIZE = "font-size"
    FONT_WEIGHT = "font-weight"
    LINE_HEIGHT = "line-height"
    NUMBER = "number"
    INTEGER = "integer"
    SHADOW = "shadow"
    DURATION = "duration"
    EASING = "easing"

    @classmethod
    def parse(cls, value: TokenKind | str) -> TokenKind:
        """Parse a token kind from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown token kind: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class ColorRole(str, Enum):
    """Semantic color roles understood by themes and the frontend."""

    BACKGROUND = "background"
    SURFACE = "surface"
    SURFACE_RAISED = "surface-raised"
    SURFACE_SUNKEN = "surface-sunken"
    OVERLAY = "overlay"
    BORDER = "border"
    BORDER_STRONG = "border-strong"
    TEXT = "text"
    TEXT_MUTED = "text-muted"
    TEXT_INVERSE = "text-inverse"
    PRIMARY = "primary"
    PRIMARY_HOVER = "primary-hover"
    PRIMARY_CONTRAST = "primary-contrast"
    SECONDARY = "secondary"
    ACCENT = "accent"
    SUCCESS = "success"
    WARNING = "warning"
    DANGER = "danger"
    INFO = "info"
    FOCUS = "focus"
    SELECTION = "selection"
    SHADOW = "shadow"

    @classmethod
    def parse(cls, value: ColorRole | str) -> ColorRole:
        """Parse a color role from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold().replace("_", "-")
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown color role: {value}")

    @property
    def token_name(self) -> str:
        """Return the canonical token name for this role."""
        return f"color.{self.value}"

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class ThemeMode(str, Enum):
    """Light or dark appearance of a palette."""

    LIGHT = "light"
    DARK = "dark"

    @classmethod
    def parse(cls, value: ThemeMode | str) -> ThemeMode:
        """Parse a theme mode from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown theme mode: {value}")

    def opposite(self) -> ThemeMode:
        """Return the other mode."""
        return ThemeMode.DARK if self is ThemeMode.LIGHT else ThemeMode.LIGHT

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class Density(str, Enum):
    """Interface density presets that scale spacing and control heights."""

    COMPACT = "compact"
    COMFORTABLE = "comfortable"
    SPACIOUS = "spacious"

    @classmethod
    def parse(cls, value: Density | str) -> Density:
        """Parse a density from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown density: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class MotionPolicy(str, Enum):
    """How much motion the interface is allowed to play."""

    FULL = "full"
    SUBTLE = "subtle"
    OFF = "off"

    @classmethod
    def parse(cls, value: MotionPolicy | str) -> MotionPolicy:
        """Parse a motion policy from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown motion policy: {value}")

    @property
    def scale(self) -> float:
        """Return the duration multiplier applied to named transitions."""
        return {MotionPolicy.FULL: 1.0, MotionPolicy.SUBTLE: 0.5, MotionPolicy.OFF: 0.0}[self]

    @property
    def animates(self) -> bool:
        """Return whether any transition plays under this policy."""
        return self is not MotionPolicy.OFF

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class MotionKind(str, Enum):
    """Choreography class of a named transition."""

    ENTER = "enter"
    EXIT = "exit"
    EMPHASIS = "emphasis"
    LAYOUT = "layout"

    @classmethod
    def parse(cls, value: MotionKind | str) -> MotionKind:
        """Parse a motion kind from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown motion kind: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class Easing(str, Enum):
    """Named easing curves shared by transitions and CSS output."""

    STANDARD = "standard"
    DECELERATE = "decelerate"
    ACCELERATE = "accelerate"
    EMPHASIS = "emphasis"
    LINEAR = "linear"

    @classmethod
    def parse(cls, value: Easing | str) -> Easing:
        """Parse an easing from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown easing: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class WcagLevel(str, Enum):
    """WCAG conformance bucket for a contrast measurement."""

    AAA = "aaa"
    AA = "aa"
    AA_LARGE = "aa-large"
    FAIL = "fail"

    @classmethod
    def parse(cls, value: WcagLevel | str) -> WcagLevel:
        """Parse a WCAG level from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown WCAG level: {value}")

    @property
    def rank(self) -> int:
        """Return an ordering rank where AAA is best and FAIL is worst."""
        return {
            WcagLevel.FAIL: 0,
            WcagLevel.AA_LARGE: 1,
            WcagLevel.AA: 2,
            WcagLevel.AAA: 3,
        }[self]

    @property
    def label(self) -> str:
        """Return a human readable label."""
        return {
            WcagLevel.AAA: "AAA",
            WcagLevel.AA: "AA",
            WcagLevel.AA_LARGE: "AA large",
            WcagLevel.FAIL: "Fail",
        }[self]

    def at_least(self, other: WcagLevel | str) -> bool:
        """Return whether this level meets or exceeds another."""
        return self.rank >= WcagLevel.parse(other).rank

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class ChangeKind(str, Enum):
    """How a token changed between two themes."""

    ADDED = "added"
    REMOVED = "removed"
    CHANGED = "changed"

    @classmethod
    def parse(cls, value: ChangeKind | str) -> ChangeKind:
        """Parse a change kind from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown change kind: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


def is_hex_color(value: object) -> bool:
    """Return whether a value is a lowercase ``#rrggbb`` color."""
    return isinstance(value, str) and _HEX_COLOR.match(value) is not None


def normalize_hex(value: str) -> str:
    """Normalize a hex color to lowercase ``#rrggbb``, accepting ``#rgb``."""
    text = value.strip().lower()
    if text.startswith("#"):
        text = text[1:]
    if len(text) == 3:
        text = "".join(char * 2 for char in text)
    if len(text) != 6 or any(char not in "0123456789abcdef" for char in text):
        raise ValueError(f"Invalid hex color: {value}")
    return f"#{text}"


def normalize_theme_id(value: str) -> str:
    """Derive a safe theme identifier from arbitrary text."""
    text = _SAFE_ID_CHARS.sub("-", value.strip().casefold()).strip("-")
    if not text or not text[0].isalpha():
        text = f"theme-{text}" if text else "theme"
    return text[:MAX_THEME_ID_LENGTH].rstrip("-")


def theme_id_for(seed: str, mode: ThemeMode | str) -> str:
    """Return the deterministic identifier of a derived theme."""
    parsed_mode = ThemeMode.parse(mode)
    return normalize_theme_id(f"theme-{parsed_mode.value}-{normalize_hex(seed)[1:]}")


def token_group_from_name(name: str) -> TokenGroup | None:
    """Infer the token group from a token name prefix."""
    prefix = name.split(".", 1)[0]
    mapping = {
        "color": TokenGroup.COLOR,
        "spacing": TokenGroup.SPACING,
        "radius": TokenGroup.RADIUS,
        "typography": TokenGroup.TYPOGRAPHY,
        "font": TokenGroup.TYPOGRAPHY,
        "line": TokenGroup.TYPOGRAPHY,
        "elevation": TokenGroup.ELEVATION,
        "z": TokenGroup.Z_INDEX,
        "motion": TokenGroup.MOTION,
        "duration": TokenGroup.MOTION,
        "easing": TokenGroup.MOTION,
    }
    return mapping.get(prefix)


def token_kind_from_value(value: str) -> TokenKind:
    """Infer a token kind from a raw value string."""
    text = value.strip()
    if is_hex_color(text):
        return TokenKind.COLOR
    if text.endswith("ms"):
        return TokenKind.DURATION
    if text.startswith("cubic-bezier(") or text in {"linear", "ease", "ease-in", "ease-out"}:
        return TokenKind.EASING
    if text.endswith(("px", "rem", "em", "%")):
        return TokenKind.DIMENSION
    if re.fullmatch(r"-?\d+", text):
        return TokenKind.INTEGER
    if re.fullmatch(r"-?\d+\.\d+", text):
        return TokenKind.NUMBER
    if " " in text and any(char.isdigit() for char in text):
        return TokenKind.SHADOW
    if "," in text or any(char == " " for char in text):
        return TokenKind.FONT_FAMILY
    return TokenKind.FONT_FAMILY


def level_for_ratio(ratio: float, *, large_text: bool = False) -> WcagLevel:
    """Bucket a contrast ratio into a WCAG level."""
    if not math.isfinite(ratio) or ratio < 1.0:
        raise ValueError(f"Invalid contrast ratio: {ratio}")
    if ratio >= 7.0:
        return WcagLevel.AAA
    if ratio >= 4.5:
        return WcagLevel.AA
    if large_text and ratio >= 3.0:
        return WcagLevel.AA_LARGE
    return WcagLevel.FAIL


def required_ratio(level: WcagLevel | str) -> float:
    """Return the minimum contrast ratio required for a WCAG level."""
    parsed = WcagLevel.parse(level)
    return {
        WcagLevel.AAA: 7.0,
        WcagLevel.AA: 4.5,
        WcagLevel.AA_LARGE: 3.0,
        WcagLevel.FAIL: 1.0,
    }[parsed]


@dataclass(frozen=True, slots=True)
class TokenSpec:
    """A typed declaration of one token a theme may carry."""

    name: str
    group: TokenGroup
    kind: TokenKind
    description: str = ""
    required: bool = True

    def __post_init__(self) -> None:
        if not _TOKEN_NAME.match(self.name) or len(self.name) > MAX_TOKEN_NAME_LENGTH:
            raise ValueError(f"Invalid token name: {self.name}")
        if not isinstance(self.description, str):
            raise ValueError("Token description must be a string")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "group": self.group.value,
            "kind": self.kind.value,
            "description": self.description,
            "required": self.required,
        }


@dataclass(frozen=True, slots=True)
class Token:
    """One resolved design token with a raw string value."""

    name: str
    group: TokenGroup
    kind: TokenKind
    value: str
    description: str = ""

    def __post_init__(self) -> None:
        if not _TOKEN_NAME.match(self.name) or len(self.name) > MAX_TOKEN_NAME_LENGTH:
            raise ValueError(f"Invalid token name: {self.name}")
        if not isinstance(self.value, str) or not self.value.strip():
            raise ValueError(f"Token value cannot be blank: {self.name}")
        if len(self.value) > MAX_TOKEN_VALUE_LENGTH:
            raise ValueError(f"Token value too long: {self.name}")
        if not isinstance(self.description, str):
            raise ValueError("Token description must be a string")

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "group": self.group.value,
            "kind": self.kind.value,
            "value": self.value,
            "description": self.description,
        }


def _sort_tokens(tokens: Iterable[Token]) -> tuple[Token, ...]:
    """Sort tokens by name and reject duplicates."""
    ordered = tuple(sorted(tokens, key=lambda token: token.name))
    seen: set[str] = set()
    for token in ordered:
        if token.name in seen:
            raise ValueError(f"Duplicate token: {token.name}")
        seen.add(token.name)
    if len(ordered) > MAX_TOKENS:
        raise ValueError(f"A token set holds at most {MAX_TOKENS} tokens")
    return ordered


@dataclass(frozen=True, slots=True)
class TokenSet:
    """An immutable, name-sorted collection of tokens."""

    tokens: tuple[Token, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "tokens", _sort_tokens(self.tokens))

    def __len__(self) -> int:
        return len(self.tokens)

    def __iter__(self) -> Iterator[Token]:
        return iter(self.tokens)

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and any(token.name == name for token in self.tokens)

    @classmethod
    def of(cls, tokens: Iterable[Token]) -> TokenSet:
        """Build a token set from any iterable of tokens."""
        return cls(tokens=tuple(tokens))

    @classmethod
    def from_values(
        cls,
        values: Mapping[str, str],
        *,
        specs: Iterable[TokenSpec] = (),
    ) -> TokenSet:
        """Build a token set from a name/value mapping, consulting specs for metadata."""
        spec_index = {spec.name: spec for spec in specs}
        tokens: list[Token] = []
        for name in sorted(values):
            value = values[name]
            spec = spec_index.get(name)
            group = spec.group if spec else token_group_from_name(name)
            if group is None:
                raise ValueError(f"Cannot infer token group: {name}")
            kind = spec.kind if spec else token_kind_from_value(value)
            description = spec.description if spec else ""
            tokens.append(
                Token(
                    name=name,
                    group=group,
                    kind=kind,
                    value=value,
                    description=description,
                )
            )
        return cls(tokens=tuple(tokens))

    @property
    def names(self) -> tuple[str, ...]:
        """Return token names in sorted order."""
        return tuple(token.name for token in self.tokens)

    @property
    def groups(self) -> tuple[TokenGroup, ...]:
        """Return the groups present, sorted by wire value."""
        return tuple(sorted({token.group for token in self.tokens}, key=lambda item: item.value))

    def get(self, name: str) -> Token | None:
        """Return one token by name, or ``None``."""
        for token in self.tokens:
            if token.name == name:
                return token
        return None

    def require(self, name: str) -> Token:
        """Return one token by name or raise ``KeyError``."""
        token = self.get(name)
        if token is None:
            raise KeyError(name)
        return token

    def value(self, name: str, default: str = "") -> str:
        """Return one token value with an optional default."""
        token = self.get(name)
        return token.value if token else default

    def by_group(self, group: TokenGroup | str) -> tuple[Token, ...]:
        """Return tokens of one group in name order."""
        parsed = TokenGroup.parse(group)
        return tuple(token for token in self.tokens if token.group is parsed)

    def as_map(self) -> dict[str, str]:
        """Return a fresh name/value mapping."""
        return {token.name: token.value for token in self.tokens}

    def with_token(self, token: Token) -> TokenSet:
        """Return a set where one token is inserted or replaced."""
        kept = tuple(existing for existing in self.tokens if existing.name != token.name)
        return TokenSet(tokens=(*kept, token))

    def merged(self, overrides: Mapping[str, str]) -> TokenSet:
        """Return a set with values overridden by name.

        Existing tokens keep their group, kind and description; unknown names
        are added with inferred metadata.
        """
        tokens: dict[str, Token] = {token.name: token for token in self.tokens}
        for name in sorted(overrides):
            value = overrides[name]
            if not isinstance(value, str):
                raise ValueError(f"Token override must be a string: {name}")
            existing = tokens.get(name)
            if existing is not None:
                tokens[name] = Token(
                    name=existing.name,
                    group=existing.group,
                    kind=existing.kind,
                    value=value,
                    description=existing.description,
                )
                continue
            group = token_group_from_name(name)
            if group is None:
                raise ValueError(f"Cannot infer token group: {name}")
            tokens[name] = Token(
                name=name,
                group=group,
                kind=token_kind_from_value(value),
                value=value,
            )
        return TokenSet(tokens=tuple(tokens.values()))

    def diff(self, other: TokenSet) -> tuple[TokenChange, ...]:
        """Return added, removed and changed tokens against another set."""
        left = self.as_map()
        right = other.as_map()
        changes: list[TokenChange] = []
        for name in sorted(set(left) | set(right)):
            before = left.get(name)
            after = right.get(name)
            if before is None and after is not None:
                changes.append(TokenChange(name=name, kind=ChangeKind.ADDED, after=after))
            elif before is not None and after is None:
                changes.append(TokenChange(name=name, kind=ChangeKind.REMOVED, before=before))
            elif before != after:
                changes.append(
                    TokenChange(
                        name=name,
                        kind=ChangeKind.CHANGED,
                        before=before or "",
                        after=after or "",
                    )
                )
        return tuple(changes)

    def canonical(self) -> str:
        """Return the canonical JSON encoding of the token map."""
        return canonical_json(self.as_map())

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return self.as_map()


@dataclass(frozen=True, slots=True)
class Swatch:
    """One semantic color role bound to a concrete hex color."""

    role: ColorRole
    value: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "value", normalize_hex(self.value))

    @property
    def name(self) -> str:
        """Return the token name this swatch backs."""
        return self.role.token_name

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {"role": self.role.value, "name": self.name, "value": self.value}


@dataclass(frozen=True, slots=True)
class Palette:
    """A seed-derived set of semantic colors for one theme mode."""

    seed: str
    mode: ThemeMode
    swatches: tuple[Swatch, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "seed", normalize_hex(self.seed))
        ordered = tuple(sorted(self.swatches, key=lambda swatch: swatch.role.value))
        roles = [swatch.role for swatch in ordered]
        if len(roles) != len(set(roles)):
            raise ValueError("Palette contains duplicate color roles")
        object.__setattr__(self, "swatches", ordered)

    def color(self, role: ColorRole | str) -> str:
        """Return the hex color for a role."""
        parsed = ColorRole.parse(role)
        for swatch in self.swatches:
            if swatch.role is parsed:
                return swatch.value
        raise KeyError(parsed.value)

    def has(self, role: ColorRole | str) -> bool:
        """Return whether the palette defines a role."""
        parsed = ColorRole.parse(role)
        return any(swatch.role is parsed for swatch in self.swatches)

    def roles(self) -> tuple[ColorRole, ...]:
        """Return the defined roles in sorted order."""
        return tuple(swatch.role for swatch in self.swatches)

    def as_map(self) -> dict[str, str]:
        """Return a fresh role/value mapping."""
        return {swatch.role.value: swatch.value for swatch in self.swatches}

    def with_color(self, role: ColorRole | str, value: str) -> Palette:
        """Return a copy with one role replaced."""
        parsed = ColorRole.parse(role)
        swatches = tuple(
            Swatch(role=parsed, value=value) if swatch.role is parsed else swatch
            for swatch in self.swatches
        )
        if not any(swatch.role is parsed for swatch in swatches):
            swatches = (*swatches, Swatch(role=parsed, value=value))
        return Palette(seed=self.seed, mode=self.mode, swatches=swatches)

    def to_tokens(self) -> TokenSet:
        """Return the palette as color tokens."""
        return TokenSet.of(
            Token(
                name=swatch.name,
                group=TokenGroup.COLOR,
                kind=TokenKind.COLOR,
                value=swatch.value,
                description=f"Semantic color: {swatch.role.value}",
            )
            for swatch in self.swatches
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"seed": self.seed, "mode": self.mode.value, "colors": self.as_map()}


@dataclass(frozen=True, slots=True)
class ContrastSample:
    """One measured foreground/background pair."""

    foreground: str
    background: str
    ratio: float
    level: WcagLevel
    required: float
    pair: str = ""
    large_text: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "foreground", normalize_hex(self.foreground))
        object.__setattr__(self, "background", normalize_hex(self.background))
        if not math.isfinite(self.ratio) or self.ratio < 1.0:
            raise ValueError(f"Invalid contrast ratio: {self.ratio}")
        if not math.isfinite(self.required) or self.required < 1.0:
            raise ValueError(f"Invalid required ratio: {self.required}")

    @property
    def passed(self) -> bool:
        """Return whether the measured ratio meets the requirement."""
        return self.ratio + 1e-9 >= self.required

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "pair": self.pair,
            "foreground": self.foreground,
            "background": self.background,
            "ratio": round(self.ratio, 4),
            "level": self.level.value,
            "required": self.required,
            "large_text": self.large_text,
            "passed": self.passed,
        }


@dataclass(frozen=True, slots=True)
class ContrastReport:
    """An aggregate of contrast samples for a palette."""

    samples: tuple[ContrastSample, ...] = ()

    @property
    def passed(self) -> bool:
        """Return whether every sample meets its requirement."""
        return all(sample.passed for sample in self.samples)

    @property
    def failures(self) -> tuple[ContrastSample, ...]:
        """Return the samples that failed."""
        return tuple(sample for sample in self.samples if not sample.passed)

    @property
    def worst(self) -> ContrastSample | None:
        """Return the sample with the lowest ratio."""
        if not self.samples:
            return None
        return min(self.samples, key=lambda sample: (sample.ratio, sample.pair))

    def by_level(self, level: WcagLevel | str) -> tuple[ContrastSample, ...]:
        """Return samples at exactly one WCAG level."""
        parsed = WcagLevel.parse(level)
        return tuple(sample for sample in self.samples if sample.level is parsed)

    def summary(self) -> str:
        """Return a short deterministic summary line."""
        total = len(self.samples)
        failed = len(self.failures)
        worst = self.worst
        worst_text = f"{worst.ratio:.2f}:1" if worst else "n/a"
        return f"{total - failed}/{total} pairs pass (worst {worst_text})"

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "passed": self.passed,
            "summary": self.summary(),
            "samples": [sample.as_dict() for sample in self.samples],
        }


@dataclass(frozen=True, slots=True)
class DensityProfile:
    """Token overrides and metrics applied by a density mode."""

    density: Density
    row_height: int
    control_height: int
    spacing_multiplier: float
    font_scale: float
    overrides: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.row_height < 1 or self.control_height < 1:
            raise ValueError("Density heights must be positive")
        if not math.isfinite(self.spacing_multiplier) or self.spacing_multiplier <= 0:
            raise ValueError("Spacing multiplier must be positive")
        if not math.isfinite(self.font_scale) or self.font_scale <= 0:
            raise ValueError("Font scale must be positive")
        object.__setattr__(self, "overrides", dict(self.overrides))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "density": self.density.value,
            "row_height": self.row_height,
            "control_height": self.control_height,
            "spacing_multiplier": self.spacing_multiplier,
            "font_scale": self.font_scale,
            "overrides": dict(self.overrides),
        }


@dataclass(frozen=True, slots=True)
class TransitionSpec:
    """A named motion transition with a reduced-motion fallback."""

    name: str
    kind: MotionKind
    duration_ms: int
    easing: Easing
    reduced_duration_ms: int = 0
    reduced_easing: Easing = Easing.LINEAR
    description: str = ""

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", self.name):
            raise ValueError(f"Invalid transition name: {self.name}")
        if self.duration_ms < 0 or self.reduced_duration_ms < 0:
            raise ValueError("Transition durations cannot be negative")
        if self.reduced_duration_ms > self.duration_ms:
            raise ValueError("Reduced duration cannot exceed the full duration")
        if not isinstance(self.description, str):
            raise ValueError("Transition description must be a string")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "kind": self.kind.value,
            "duration_ms": self.duration_ms,
            "easing": self.easing.value,
            "reduced_duration_ms": self.reduced_duration_ms,
            "reduced_easing": self.reduced_easing.value,
            "description": self.description,
        }


@dataclass(frozen=True, slots=True)
class ResolvedTransition:
    """A transition after a motion policy has been applied."""

    name: str
    kind: MotionKind
    duration_ms: int
    easing: Easing
    animate: bool
    policy: MotionPolicy

    @property
    def css_duration(self) -> str:
        """Return the CSS duration value."""
        return f"{self.duration_ms}ms"

    @property
    def css_easing(self) -> str:
        """Return the easing token name as a CSS variable reference."""
        return f"var(--rs-motion-easing-{self.easing.value})"

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "kind": self.kind.value,
            "duration_ms": self.duration_ms,
            "easing": self.easing.value,
            "animate": self.animate,
            "policy": self.policy.value,
        }


@dataclass(frozen=True, slots=True)
class MotionPlan:
    """The resolved choreography under one motion policy."""

    policy: MotionPolicy
    transitions: tuple[ResolvedTransition, ...]

    def __post_init__(self) -> None:
        ordered = tuple(sorted(self.transitions, key=lambda item: item.name))
        names = [item.name for item in ordered]
        if len(names) != len(set(names)):
            raise ValueError("Motion plan contains duplicate transitions")
        object.__setattr__(self, "transitions", ordered)

    def transition(self, name: str) -> ResolvedTransition:
        """Return one resolved transition or raise ``KeyError``."""
        for item in self.transitions:
            if item.name == name:
                return item
        raise KeyError(name)

    def by_kind(self, kind: MotionKind | str) -> tuple[ResolvedTransition, ...]:
        """Return transitions of one choreography class."""
        parsed = MotionKind.parse(kind)
        return tuple(item for item in self.transitions if item.kind is parsed)

    def animated(self) -> tuple[ResolvedTransition, ...]:
        """Return transitions that actually animate under the policy."""
        return tuple(item for item in self.transitions if item.animate and item.duration_ms > 0)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "policy": self.policy.value,
            "scale": self.policy.scale,
            "transitions": [item.as_dict() for item in self.transitions],
        }


@dataclass(frozen=True, slots=True)
class ThemeSpec:
    """A complete, immutable theme: palette-backed tokens plus preferences."""

    theme_id: str
    name: str
    mode: ThemeMode
    seed: str
    tokens: TokenSet
    density: Density = Density.COMFORTABLE
    motion: MotionPolicy = MotionPolicy.FULL
    version: int = 1
    description: str = ""
    builtin: bool = False

    def __post_init__(self) -> None:
        if not _THEME_ID.match(self.theme_id):
            raise ValueError(f"Invalid theme id: {self.theme_id}")
        if not self.name.strip() or len(self.name) > MAX_THEME_NAME_LENGTH:
            raise ValueError("Theme name is required and must be short")
        object.__setattr__(self, "seed", normalize_hex(self.seed))
        if self.version < 1:
            raise ValueError("Theme version must be positive")
        if not isinstance(self.description, str):
            raise ValueError("Theme description must be a string")
        if len(self.tokens) == 0:
            raise ValueError("Theme must define at least one token")

    def token(self, name: str) -> Token:
        """Return one token by name."""
        return self.tokens.require(name)

    def token_value(self, name: str, default: str = "") -> str:
        """Return one token value."""
        return self.tokens.value(name, default)

    def with_tokens(self, tokens: TokenSet) -> ThemeSpec:
        """Return a copy carrying a different token set."""
        return ThemeSpec(
            theme_id=self.theme_id,
            name=self.name,
            mode=self.mode,
            seed=self.seed,
            tokens=tokens,
            density=self.density,
            motion=self.motion,
            version=self.version,
            description=self.description,
            builtin=self.builtin,
        )

    def with_density(self, density: Density | str) -> ThemeSpec:
        """Return a copy with another density."""
        return ThemeSpec(
            theme_id=self.theme_id,
            name=self.name,
            mode=self.mode,
            seed=self.seed,
            tokens=self.tokens,
            density=Density.parse(density),
            motion=self.motion,
            version=self.version,
            description=self.description,
            builtin=self.builtin,
        )

    def with_motion(self, motion: MotionPolicy | str) -> ThemeSpec:
        """Return a copy with another motion policy."""
        return ThemeSpec(
            theme_id=self.theme_id,
            name=self.name,
            mode=self.mode,
            seed=self.seed,
            tokens=self.tokens,
            density=self.density,
            motion=MotionPolicy.parse(motion),
            version=self.version,
            description=self.description,
            builtin=self.builtin,
        )

    def summary(self) -> ThemeSummary:
        """Return a compact description of the theme."""
        return ThemeSummary(
            theme_id=self.theme_id,
            name=self.name,
            mode=self.mode,
            version=self.version,
            token_count=len(self.tokens),
            builtin=self.builtin,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.theme_id,
            "name": self.name,
            "mode": self.mode.value,
            "seed": self.seed,
            "density": self.density.value,
            "motion": self.motion.value,
            "version": self.version,
            "description": self.description,
            "builtin": self.builtin,
            "tokens": self.tokens.as_map(),
        }


@dataclass(frozen=True, slots=True)
class ThemeSummary:
    """A short descriptor used by listings."""

    theme_id: str
    name: str
    mode: ThemeMode
    version: int
    token_count: int
    builtin: bool = False

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.theme_id,
            "name": self.name,
            "mode": self.mode.value,
            "version": self.version,
            "token_count": self.token_count,
            "builtin": self.builtin,
        }


@dataclass(frozen=True, slots=True)
class TokenChange:
    """One added, removed or changed token between two themes."""

    name: str
    kind: ChangeKind
    before: str = ""
    after: str = ""

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "kind": self.kind.value,
            "before": self.before,
            "after": self.after,
        }


@dataclass(frozen=True, slots=True)
class ThemeDiff:
    """The token-level difference between two themes."""

    base_id: str
    target_id: str
    changes: tuple[TokenChange, ...] = ()

    @property
    def identical(self) -> bool:
        """Return whether the two themes carry identical tokens."""
        return not self.changes

    def added(self) -> tuple[TokenChange, ...]:
        """Return tokens only present in the target."""
        return tuple(change for change in self.changes if change.kind is ChangeKind.ADDED)

    def removed(self) -> tuple[TokenChange, ...]:
        """Return tokens only present in the base."""
        return tuple(change for change in self.changes if change.kind is ChangeKind.REMOVED)

    def changed(self) -> tuple[TokenChange, ...]:
        """Return tokens whose value differs."""
        return tuple(change for change in self.changes if change.kind is ChangeKind.CHANGED)

    def counts(self) -> dict[str, int]:
        """Return per-kind change counts."""
        return {
            "added": len(self.added()),
            "removed": len(self.removed()),
            "changed": len(self.changed()),
        }

    def summary(self) -> str:
        """Return a short deterministic summary line."""
        counts = self.counts()
        return (
            f"{self.base_id} -> {self.target_id}: "
            f"+{counts['added']} -{counts['removed']} ~{counts['changed']}"
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "base": self.base_id,
            "target": self.target_id,
            "counts": self.counts(),
            "identical": self.identical,
            "changes": [change.as_dict() for change in self.changes],
        }


@dataclass(frozen=True, slots=True)
class ThemeRevision:
    """One append-only revision of a stored theme."""

    theme_id: str
    revision: int
    checksum: str
    label: str = ""
    changes: tuple[TokenChange, ...] = ()

    def __post_init__(self) -> None:
        if self.revision < 1:
            raise ValueError("Revision must be positive")
        if not self.checksum:
            raise ValueError("Revision requires a checksum")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "theme_id": self.theme_id,
            "revision": self.revision,
            "checksum": self.checksum,
            "label": self.label,
            "changes": [change.as_dict() for change in self.changes],
        }


@dataclass(frozen=True, slots=True)
class ThemeManifest:
    """The portable JSON representation of a theme."""

    theme_id: str
    name: str
    mode: ThemeMode
    seed: str
    tokens: Mapping[str, str]
    density: Density = Density.COMFORTABLE
    motion: MotionPolicy = MotionPolicy.FULL
    description: str = ""
    schema: str = MANIFEST_SCHEMA

    def __post_init__(self) -> None:
        if not _THEME_ID.match(self.theme_id):
            raise ValueError(f"Invalid theme id: {self.theme_id}")
        if not self.name.strip() or len(self.name) > MAX_THEME_NAME_LENGTH:
            raise ValueError("Manifest name is required and must be short")
        object.__setattr__(self, "seed", normalize_hex(self.seed))
        if self.schema != MANIFEST_SCHEMA:
            raise ValueError(f"Unsupported manifest schema: {self.schema}")
        copied = {str(key): str(value) for key, value in self.tokens.items()}
        if not copied:
            raise ValueError("Manifest must carry tokens")
        object.__setattr__(self, "tokens", copied)

    def token_set(self) -> TokenSet:
        """Return the manifest tokens as a typed token set."""
        return TokenSet.from_values(self.tokens, specs=DEFAULT_TOKEN_SPECS)

    def to_theme(self) -> ThemeSpec:
        """Materialize the manifest as a theme."""
        return ThemeSpec(
            theme_id=self.theme_id,
            name=self.name,
            mode=self.mode,
            seed=self.seed,
            tokens=self.token_set(),
            density=self.density,
            motion=self.motion,
            description=self.description,
        )

    def as_dict(self, *, checksum: str = "") -> dict[str, object]:
        """Return a JSON-safe representation, optionally with a checksum."""
        payload: dict[str, object] = {
            "schema": self.schema,
            "id": self.theme_id,
            "name": self.name,
            "mode": self.mode.value,
            "seed": self.seed,
            "density": self.density.value,
            "motion": self.motion.value,
            "description": self.description,
            "tokens": dict(self.tokens),
        }
        if checksum:
            payload["checksum"] = checksum
        return payload


@dataclass(frozen=True, slots=True)
class ServiceEvent:
    """One deterministic event emitted by the theme service."""

    action: str
    sequence: int
    detail: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.action:
            raise ValueError("Event action cannot be blank")
        if self.sequence < 1:
            raise ValueError("Event sequence must be positive")
        object.__setattr__(self, "detail", dict(self.detail))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "action": self.action,
            "sequence": self.sequence,
            "detail": dict(self.detail),
        }


def _spec(name: str, group: TokenGroup, kind: TokenKind, description: str) -> TokenSpec:
    """Build one token specification."""
    return TokenSpec(name=name, group=group, kind=kind, description=description)


_COLOR_ROLE_DESCRIPTIONS: Mapping[ColorRole, str] = {
    ColorRole.BACKGROUND: "Application canvas",
    ColorRole.SURFACE: "Default panel surface",
    ColorRole.SURFACE_RAISED: "Raised card surface",
    ColorRole.SURFACE_SUNKEN: "Inset or code surface",
    ColorRole.OVERLAY: "Scrim behind modals",
    ColorRole.BORDER: "Default divider border",
    ColorRole.BORDER_STRONG: "Emphasized border",
    ColorRole.TEXT: "Primary text",
    ColorRole.TEXT_MUTED: "Secondary text",
    ColorRole.TEXT_INVERSE: "Text on filled accents",
    ColorRole.PRIMARY: "Brand action color",
    ColorRole.PRIMARY_HOVER: "Brand action hover",
    ColorRole.PRIMARY_CONTRAST: "Text on the brand color",
    ColorRole.SECONDARY: "Supporting action color",
    ColorRole.ACCENT: "Highlight color",
    ColorRole.SUCCESS: "Positive status",
    ColorRole.WARNING: "Caution status",
    ColorRole.DANGER: "Destructive status",
    ColorRole.INFO: "Informational status",
    ColorRole.FOCUS: "Keyboard focus ring",
    ColorRole.SELECTION: "Text selection",
    ColorRole.SHADOW: "Elevation shadow",
}

_SPACING_STEPS: tuple[tuple[str, str], ...] = (
    ("0", "0px"),
    ("1", "4px"),
    ("2", "8px"),
    ("3", "12px"),
    ("4", "16px"),
    ("5", "20px"),
    ("6", "24px"),
    ("8", "32px"),
    ("10", "40px"),
    ("12", "48px"),
    ("16", "64px"),
)

_RADIUS_STEPS: tuple[tuple[str, str], ...] = (
    ("none", "0px"),
    ("sm", "4px"),
    ("md", "8px"),
    ("lg", "12px"),
    ("xl", "20px"),
    ("pill", "999px"),
)

_Z_LAYERS: tuple[tuple[str, str], ...] = (
    ("base", "0"),
    ("raised", "1"),
    ("dropdown", "100"),
    ("overlay", "200"),
    ("modal", "300"),
    ("toast", "400"),
)

_ELEVATIONS: tuple[tuple[str, str], ...] = (
    ("0", "none"),
    ("1", "0 1px 2px rgba(0,0,0,0.24)"),
    ("2", "0 2px 6px rgba(0,0,0,0.28)"),
    ("3", "0 6px 16px rgba(0,0,0,0.32)"),
    ("4", "0 12px 32px rgba(0,0,0,0.36)"),
)

_MOTION_DURATIONS: tuple[tuple[str, str], ...] = (
    ("instant", "0ms"),
    ("fast", "120ms"),
    ("normal", "200ms"),
    ("slow", "320ms"),
)

_MOTION_EASINGS: tuple[tuple[str, str], ...] = (
    ("standard", "cubic-bezier(0.2,0,0,1)"),
    ("decelerate", "cubic-bezier(0,0,0.2,1)"),
    ("accelerate", "cubic-bezier(0.4,0,1,1)"),
    ("emphasis", "cubic-bezier(0.2,0,0,0.8)"),
    ("linear", "linear"),
)


def _build_token_specs() -> tuple[TokenSpec, ...]:
    """Assemble the canonical token vocabulary."""
    specs: list[TokenSpec] = []
    for role in ColorRole:
        description = _COLOR_ROLE_DESCRIPTIONS[role]
        specs.append(_spec(role.token_name, TokenGroup.COLOR, TokenKind.COLOR, description))
    for step, _ in _SPACING_STEPS:
        specs.append(_spec(f"spacing.{step}", TokenGroup.SPACING, TokenKind.DIMENSION, "Spacing"))
    for step, _ in _RADIUS_STEPS:
        specs.append(_spec(f"radius.{step}", TokenGroup.RADIUS, TokenKind.DIMENSION, "Radius"))
    typography: tuple[tuple[str, TokenKind, str], ...] = (
        ("family.sans", TokenKind.FONT_FAMILY, "UI font stack"),
        ("family.mono", TokenKind.FONT_FAMILY, "Code font stack"),
        ("size.xs", TokenKind.FONT_SIZE, "Extra small text"),
        ("size.sm", TokenKind.FONT_SIZE, "Small text"),
        ("size.md", TokenKind.FONT_SIZE, "Body text"),
        ("size.lg", TokenKind.FONT_SIZE, "Large text"),
        ("size.xl", TokenKind.FONT_SIZE, "Heading text"),
        ("size.2xl", TokenKind.FONT_SIZE, "Display text"),
        ("size.3xl", TokenKind.FONT_SIZE, "Hero text"),
        ("weight.regular", TokenKind.FONT_WEIGHT, "Regular weight"),
        ("weight.medium", TokenKind.FONT_WEIGHT, "Medium weight"),
        ("weight.semibold", TokenKind.FONT_WEIGHT, "Semibold weight"),
        ("weight.bold", TokenKind.FONT_WEIGHT, "Bold weight"),
        ("line.tight", TokenKind.LINE_HEIGHT, "Tight leading"),
        ("line.normal", TokenKind.LINE_HEIGHT, "Normal leading"),
        ("line.relaxed", TokenKind.LINE_HEIGHT, "Relaxed leading"),
    )
    for suffix, kind, description in typography:
        specs.append(_spec(f"typography.{suffix}", TokenGroup.TYPOGRAPHY, kind, description))
    for step, _ in _ELEVATIONS:
        specs.append(_spec(f"elevation.{step}", TokenGroup.ELEVATION, TokenKind.SHADOW, "Shadow"))
    for layer, _ in _Z_LAYERS:
        specs.append(_spec(f"z.{layer}", TokenGroup.Z_INDEX, TokenKind.INTEGER, "Stacking layer"))
    for step, _ in _MOTION_DURATIONS:
        specs.append(
            _spec(f"motion.duration.{step}", TokenGroup.MOTION, TokenKind.DURATION, "Duration")
        )
    for easing, _ in _MOTION_EASINGS:
        specs.append(
            _spec(f"motion.easing.{easing}", TokenGroup.MOTION, TokenKind.EASING, "Easing")
        )
    return tuple(specs)


DEFAULT_TOKEN_SPECS: tuple[TokenSpec, ...] = _build_token_specs()

_SPEC_INDEX: Mapping[str, TokenSpec] = {spec.name: spec for spec in DEFAULT_TOKEN_SPECS}


def token_spec(name: str) -> TokenSpec | None:
    """Return the canonical specification for a token name."""
    return _SPEC_INDEX.get(name)


def base_token_values() -> dict[str, str]:
    """Return the mode-independent token values (everything but colors)."""
    values: dict[str, str] = {}
    for step, value in _SPACING_STEPS:
        values[f"spacing.{step}"] = value
    for step, value in _RADIUS_STEPS:
        values[f"radius.{step}"] = value
    values.update(
        {
            "typography.family.sans": "system-ui, sans-serif",
            "typography.family.mono": "ui-monospace, monospace",
            "typography.size.xs": "12px",
            "typography.size.sm": "13px",
            "typography.size.md": "14px",
            "typography.size.lg": "16px",
            "typography.size.xl": "20px",
            "typography.size.2xl": "24px",
            "typography.size.3xl": "32px",
            "typography.weight.regular": "400",
            "typography.weight.medium": "500",
            "typography.weight.semibold": "600",
            "typography.weight.bold": "700",
            "typography.line.tight": "1.2",
            "typography.line.normal": "1.5",
            "typography.line.relaxed": "1.7",
        }
    )
    for step, value in _ELEVATIONS:
        values[f"elevation.{step}"] = value
    for layer, value in _Z_LAYERS:
        values[f"z.{layer}"] = value
    for step, value in _MOTION_DURATIONS:
        values[f"motion.duration.{step}"] = value
    for easing, value in _MOTION_EASINGS:
        values[f"motion.easing.{easing}"] = value
    return values


DENSITY_METRICS: Mapping[Density, tuple[int, int, float, float]] = {
    Density.COMPACT: (28, 24, 0.75, 0.9375),
    Density.COMFORTABLE: (36, 32, 1.0, 1.0),
    Density.SPACIOUS: (44, 40, 1.25, 1.0625),
}


def _px(value: float) -> str:
    """Render a pixel value without trailing zeros."""
    rounded = round(value, 2)
    if rounded == int(rounded):
        return f"{int(rounded)}px"
    return f"{rounded:g}px"


def density_overrides(density: Density | str) -> dict[str, str]:
    """Return spacing token overrides for a density mode."""
    parsed = Density.parse(density)
    multiplier = DENSITY_METRICS[parsed][2]
    overrides: dict[str, str] = {}
    for step, value in _SPACING_STEPS:
        overrides[f"spacing.{step}"] = _px(float(value.removesuffix("px")) * multiplier)
    return overrides


def density_profile(density: Density | str) -> DensityProfile:
    """Return the full profile for a density mode."""
    parsed = Density.parse(density)
    row_height, control_height, multiplier, font_scale = DENSITY_METRICS[parsed]
    return DensityProfile(
        density=parsed,
        row_height=row_height,
        control_height=control_height,
        spacing_multiplier=multiplier,
        font_scale=font_scale,
        overrides=density_overrides(parsed),
    )


__all__: tuple[str, ...] = (
    "DEFAULT_TOKEN_SPECS",
    "DENSITY_METRICS",
    "MANIFEST_SCHEMA",
    "MAX_THEME_ID_LENGTH",
    "MAX_THEME_NAME_LENGTH",
    "MAX_TOKENS",
    "MAX_TOKEN_NAME_LENGTH",
    "MAX_TOKEN_VALUE_LENGTH",
    "MAX_TRANSITIONS",
    "THEME_ID_PATTERN",
    "TOKEN_NAME_PATTERN",
    "ChangeKind",
    "ColorRole",
    "ContrastReport",
    "ContrastSample",
    "Density",
    "DensityProfile",
    "Easing",
    "MotionKind",
    "MotionPlan",
    "MotionPolicy",
    "Palette",
    "ResolvedTransition",
    "ServiceEvent",
    "Swatch",
    "ThemeDiff",
    "ThemeManifest",
    "ThemeMode",
    "ThemeRevision",
    "ThemeSpec",
    "ThemeSummary",
    "Token",
    "TokenChange",
    "TokenGroup",
    "TokenKind",
    "TokenSet",
    "TokenSpec",
    "TransitionSpec",
    "ValidationIssue",
    "WcagLevel",
    "base_token_values",
    "canonical_json",
    "density_overrides",
    "density_profile",
    "is_hex_color",
    "level_for_ratio",
    "normalize_hex",
    "normalize_theme_id",
    "required_ratio",
    "theme_id_for",
    "token_group_from_name",
    "token_kind_from_value",
    "token_spec",
)
