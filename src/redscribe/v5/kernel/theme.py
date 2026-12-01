"""Palette math and design-token generation for the v5 interface.

The kernel never hard-codes a CSS declaration in feature code. Instead it derives
a flat token map from a :class:`~redscribe.v5.kernel.types.ThemePreference`, and
the frontend applies that map as CSS custom properties on the document root.
Because derivation is a pure function, two sessions with the same preferences
always produce byte-identical styles.

Color utilities implement WCAG 2.1 relative luminance and contrast ratio so
accessibility can be asserted numerically instead of eyeballed.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Final

from .types import (
    Density,
    MotionPolicy,
    ThemeName,
    ThemePreference,
    TokenDefinition,
    TokenGroup,
    normalize_token,
)

__all__ = [
    "PALETTES",
    "ContrastLevel",
    "Palette",
    "build_token_set",
    "contrast_ratio",
    "contrast_report",
    "css_variables",
    "darken",
    "derive_palette",
    "format_hex",
    "lighten",
    "mix",
    "parse_hex",
    "relative_luminance",
    "token_map",
    "wcag_level",
]

RGB = tuple[int, int, int]

_HEX_DIGITS: Final[str] = "0123456789abcdef"


class ContrastLevel(Enum):
    """WCAG 2.1 conformance buckets for normal-size text."""

    AAA = "AAA"
    AA = "AA"
    AA_LARGE = "AA Large"
    FAIL = "Fail"


def parse_hex(value: str) -> RGB:
    """Parse ``#abc`` or ``#aabbcc`` into an RGB triple.

    Raises ``ValueError`` for any other input. Uppercase digits are accepted;
    the canonical output of :func:`format_hex` is always lowercase.
    """
    raw = value.strip().lstrip("#")
    if len(raw) == 3:
        raw = "".join(char * 2 for char in raw)
    if len(raw) != 6 or any(char not in _HEX_DIGITS for char in raw.lower()):
        raise ValueError(f"invalid hex color: {value!r}")
    return (
        int(raw[0:2], 16),
        int(raw[2:4], 16),
        int(raw[4:6], 16),
    )


def format_hex(rgb: RGB) -> str:
    """Format an RGB triple as a lowercase ``#rrggbb`` string."""
    return "#" + "".join(_HEX_DIGITS[value >> 4] + _HEX_DIGITS[value & 15] for value in rgb)


def _channel(value: float) -> int:
    """Clamp and round a channel to the 0–255 byte range."""
    return max(0, min(255, round(value)))


def mix(first: str, second: str, weight: float) -> str:
    """Blend two colors; ``weight`` is the proportion of ``second`` (0..1)."""
    clamped = max(0.0, min(1.0, weight))
    left = parse_hex(first)
    right = parse_hex(second)
    channels = tuple(
        _channel(a * (1.0 - clamped) + b * clamped) for a, b in zip(left, right, strict=True)
    )
    return format_hex((channels[0], channels[1], channels[2]))


def lighten(color: str, amount: float) -> str:
    """Blend a color toward white."""
    return mix(color, "#ffffff", amount)


def darken(color: str, amount: float) -> str:
    """Blend a color toward black."""
    return mix(color, "#000000", amount)


def _linearize(channel: int) -> float:
    """Convert an sRGB byte to a linear-light component."""
    value = channel / 255.0
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def relative_luminance(color: str) -> float:
    """WCAG relative luminance of a hex color, from 0.0 to 1.0."""
    red, green, blue = (_linearize(channel) for channel in parse_hex(color))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_ratio(first: str, second: str) -> float:
    """WCAG contrast ratio between two hex colors, from 1.0 to 21.0."""
    lighter = max(relative_luminance(first), relative_luminance(second))
    darker = min(relative_luminance(first), relative_luminance(second))
    return (lighter + 0.05) / (darker + 0.05)


def wcag_level(ratio: float, large: bool = False) -> ContrastLevel:
    """Classify a contrast ratio for normal or large text."""
    if ratio >= (4.5 if large else 7.0):
        return ContrastLevel.AAA
    if ratio >= (3.0 if large else 4.5):
        return ContrastLevel.AA
    if ratio >= 3.0:
        return ContrastLevel.AA_LARGE
    return ContrastLevel.FAIL


@dataclass(frozen=True, slots=True)
class Palette:
    """Semantic color roles for one named theme."""

    name: ThemeName
    bg: str
    surface: str
    surface_2: str
    surface_3: str
    text: str
    muted: str
    faint: str
    accent: str
    success: str
    warning: str
    danger: str
    info: str
    border: str
    border_strong: str
    focus: str

    @property
    def dark(self) -> bool:
        """True when the palette paints dark surfaces."""
        return self.name.dark

    def token_definitions(self, high_contrast: bool = False) -> tuple[TokenDefinition, ...]:
        """Convert semantic roles into color tokens."""
        accent = "#5c40c9" if high_contrast and not self.dark else self.accent
        text = "#000000" if high_contrast and not self.dark else self.text
        border = self.border_strong if high_contrast else self.border
        roles: tuple[tuple[str, str], ...] = (
            ("color-bg", self.bg),
            ("color-surface", self.surface),
            ("color-surface-2", self.surface_2),
            ("color-surface-3", self.surface_3),
            ("color-text", text),
            ("color-muted", self.muted),
            ("color-faint", self.faint),
            ("color-accent", accent),
            ("color-accent-soft", mix(accent, self.surface, 0.86)),
            ("color-success", self.success),
            ("color-success-soft", mix(self.success, self.surface, 0.88)),
            ("color-warning", self.warning),
            ("color-warning-soft", mix(self.warning, self.surface, 0.88)),
            ("color-danger", self.danger),
            ("color-danger-soft", mix(self.danger, self.surface, 0.88)),
            ("color-info", self.info),
            ("color-border", border),
            ("color-border-strong", self.border_strong),
            ("color-focus", self.focus),
        )
        return tuple(
            TokenDefinition(name=name, value=value, group=TokenGroup.COLOR) for name, value in roles
        )


def _palette(
    name: ThemeName,
    bg: str,
    surface: str,
    surface_2: str,
    surface_3: str,
    text: str,
    muted: str,
    faint: str,
    accent: str,
    success: str,
    warning: str,
    danger: str,
    info: str,
    border: str,
    border_strong: str,
    focus: str,
) -> Palette:
    """Constructor helper that keeps palette declarations readable."""
    return Palette(
        name=name,
        bg=bg,
        surface=surface,
        surface_2=surface_2,
        surface_3=surface_3,
        text=text,
        muted=muted,
        faint=faint,
        accent=accent,
        success=success,
        warning=warning,
        danger=danger,
        info=info,
        border=border,
        border_strong=border_strong,
        focus=focus,
    )


PALETTES: Final[Mapping[ThemeName, Palette]] = {
    ThemeName.LIGHT: _palette(
        ThemeName.LIGHT,
        "#f5f3ee",
        "#fffdf9",
        "#efece4",
        "#e5e0d5",
        "#1e1c1a",
        "#5c5750",
        "#8b8579",
        "#4b3bc5",
        "#1d7a52",
        "#9a5b00",
        "#b32d2e",
        "#1d6489",
        "#d8d2c6",
        "#b9b1a2",
        "#4b3bc5",
    ),
    ThemeName.GRAPHITE: _palette(
        ThemeName.GRAPHITE,
        "#111318",
        "#191c23",
        "#22262f",
        "#2c313c",
        "#eef1f7",
        "#aab2c2",
        "#7b8496",
        "#9d8cff",
        "#5fd6a1",
        "#f0b45c",
        "#ff7b7b",
        "#6cc4f5",
        "#343a47",
        "#4b5364",
        "#9d8cff",
    ),
    ThemeName.OCEAN: _palette(
        ThemeName.OCEAN,
        "#081a24",
        "#0d2634",
        "#123344",
        "#194154",
        "#e6f5fb",
        "#a8c7d6",
        "#7599ab",
        "#57d6c4",
        "#5ee0a0",
        "#f4c45d",
        "#ff8080",
        "#62bdf0",
        "#1d4353",
        "#2c5b6e",
        "#57d6c4",
    ),
    ThemeName.EMBER: _palette(
        ThemeName.EMBER,
        "#1b1210",
        "#281a17",
        "#35221d",
        "#442c24",
        "#fbede7",
        "#cba99d",
        "#98786c",
        "#ff9b66",
        "#79d69a",
        "#ffc46b",
        "#ff7a67",
        "#8cc9f2",
        "#4a3129",
        "#684438",
        "#ff9b66",
    ),
}


def derive_palette(theme: ThemeName, high_contrast: bool = False) -> Palette:
    """Return the named palette, optionally boosted for high contrast."""
    base = PALETTES[theme]
    if not high_contrast:
        return base
    surface = base.surface
    text = "#ffffff" if base.dark else "#000000"
    muted = "#ffffff" if base.dark else "#111111"
    accent = "#ffd166" if base.dark else "#3a1fa8"
    return Palette(
        name=base.name,
        bg=darken(base.bg, 0.12) if not base.dark else base.bg,
        surface=surface,
        surface_2=lighten(surface, 0.06) if base.dark else darken(surface, 0.05),
        surface_3=lighten(surface, 0.12) if base.dark else darken(surface, 0.1),
        text=text,
        muted=muted,
        faint=muted,
        accent=accent,
        success=lighten(base.success, 0.1),
        warning=lighten(base.warning, 0.1),
        danger=lighten(base.danger, 0.1),
        info=lighten(base.info, 0.1),
        border=base.border_strong,
        border_strong=text,
        focus=accent,
    )


def _layout_tokens(preferences: ThemePreference) -> tuple[TokenDefinition, ...]:
    """Dimension tokens that depend on density and scale."""
    density: Density = preferences.density
    scale = preferences.scale
    header = round(48 * scale)
    rail = round(64 * scale)
    sidebar = round(264 * scale)
    return tuple(
        TokenDefinition(name=name, value=value, group=TokenGroup.LAYOUT)
        for name, value in (
            ("layout-header-h", f"{header}px"),
            ("layout-rail-w", f"{rail}px"),
            ("layout-sidebar-w", f"{sidebar}px"),
            ("layout-row-h", f"{density.row_height}px"),
            ("layout-row-gap", f"{density.gap}px"),
            ("layout-content-max", f"{round(1440 * scale)}px"),
            ("layout-overlay-w", f"{round(720 * scale)}px"),
        )
    )


def _space_tokens(preferences: ThemePreference) -> tuple[TokenDefinition, ...]:
    """Four-pixel spacing scale adjusted by the global scale factor."""
    base = 4 * preferences.scale
    return tuple(
        TokenDefinition(name=f"space-{step}", value=f"{base * step:g}px", group=TokenGroup.SPACE)
        for step in range(1, 17)
    )


def _type_tokens(preferences: ThemePreference) -> tuple[TokenDefinition, ...]:
    """Type ramp expressed in scaled rem-free pixels."""
    scale = preferences.scale
    sizes = {
        "xs": 11,
        "sm": 12,
        "md": 13,
        "lg": 15,
        "xl": 18,
        "2xl": 24,
        "3xl": 32,
    }
    entries: list[TokenDefinition] = [
        TokenDefinition(
            name=f"text-{name}",
            value=f"{round(size * scale)}px",
            group=TokenGroup.TYPE,
        )
        for name, size in sizes.items()
    ]
    entries.append(
        TokenDefinition(
            name="font-ui",
            value="Inter, ui-sans-serif, system-ui, sans-serif",
            group=TokenGroup.TYPE,
        )
    )
    entries.append(
        TokenDefinition(
            name="font-mono",
            value="'JetBrains Mono', ui-monospace, SFMono-Regular, monospace",
            group=TokenGroup.TYPE,
        )
    )
    return tuple(entries)


def _shape_tokens() -> tuple[TokenDefinition, ...]:
    """Radii, borders, and elevation tokens shared by every panel."""
    groups = (
        (
            TokenGroup.RADIUS,
            (
                ("radius-xs", "3px"),
                ("radius-sm", "6px"),
                ("radius-md", "10px"),
                ("radius-lg", "16px"),
                ("radius-pill", "999px"),
            ),
        ),
        (
            TokenGroup.BORDER,
            (
                ("border-hairline", "1px"),
                ("border-thick", "2px"),
                ("focus-ring-width", "2px"),
            ),
        ),
        (
            TokenGroup.ELEVATION,
            (
                ("shadow-sm", "0 1px 2px rgba(0, 0, 0, 0.12)"),
                ("shadow-md", "0 6px 20px rgba(0, 0, 0, 0.16)"),
                ("shadow-lg", "0 18px 48px rgba(0, 0, 0, 0.24)"),
                ("shadow-focus", "0 0 0 3px rgba(110, 90, 240, 0.28)"),
            ),
        ),
    )
    return tuple(
        TokenDefinition(name=name, value=value, group=group)
        for group, entries in groups
        for name, value in entries
    )


def _motion_tokens(preferences: ThemePreference) -> tuple[TokenDefinition, ...]:
    """Durations scaled by the active motion policy."""
    policy: MotionPolicy = preferences.motion
    entries: list[TokenDefinition] = [
        TokenDefinition(
            name=f"duration-{name}",
            value=f"{policy.duration(ms)}ms",
            group=TokenGroup.MOTION,
        )
        for name, ms in (("instant", 60), ("fast", 120), ("medium", 220), ("slow", 380))
    ]
    entries.append(
        TokenDefinition(
            name="ease-standard",
            value="cubic-bezier(0.2, 0, 0, 1)",
            group=TokenGroup.MOTION,
        )
    )
    entries.append(
        TokenDefinition(
            name="ease-emphasis",
            value="cubic-bezier(0.34, 1.56, 0.64, 1)",
            group=TokenGroup.MOTION,
        )
    )
    return tuple(entries)


def build_token_set(preferences: ThemePreference) -> tuple[TokenDefinition, ...]:
    """Build a complete, sorted token set for a preference object."""
    palette = derive_palette(preferences.theme, preferences.high_contrast)
    tokens: tuple[TokenDefinition, ...] = (
        palette.token_definitions(preferences.high_contrast)
        + _space_tokens(preferences)
        + _type_tokens(preferences)
        + _shape_tokens()
        + _motion_tokens(preferences)
        + _layout_tokens(preferences)
    )
    return tuple(sorted(tokens, key=lambda token: token.name))


def token_map(preferences: ThemePreference) -> dict[str, str]:
    """Map canonical CSS property names to resolved values."""
    dark = preferences.theme.dark
    return {token.css_name(): token.resolve(dark) for token in build_token_set(preferences)}


def css_variables(preferences: ThemePreference, selector: str = ":root") -> str:
    """Render a stylesheet block declaring every token."""
    lines = [selector, "{"]
    lines.extend(f"  {name}: {value};" for name, value in sorted(token_map(preferences).items()))
    lines.append("}")
    return "\n".join(lines)


def contrast_report(preferences: ThemePreference) -> tuple[tuple[str, float, ContrastLevel], ...]:
    """Check the important foreground/background pairs of a theme."""
    palette = derive_palette(preferences.theme, preferences.high_contrast)
    pairs: Sequence[tuple[str, str, str]] = (
        ("text/surface", palette.text, palette.surface),
        ("muted/surface", palette.muted, palette.surface),
        ("accent/surface", palette.accent, palette.surface),
        ("success/surface", palette.success, palette.surface),
        ("danger/surface", palette.danger, palette.surface),
        ("text/surface-2", palette.text, palette.surface_2),
    )
    return tuple(
        (label, ratio, wcag_level(ratio))
        for label, foreground, background in pairs
        for ratio in (contrast_ratio(foreground, background),)
    )


_PREFIX_GROUPS: Final[Mapping[str, TokenGroup]] = {
    "color": TokenGroup.COLOR,
    "space": TokenGroup.SPACE,
    "text": TokenGroup.TYPE,
    "font": TokenGroup.TYPE,
    "radius": TokenGroup.RADIUS,
    "shadow": TokenGroup.ELEVATION,
    "border": TokenGroup.BORDER,
    "focus": TokenGroup.BORDER,
    "duration": TokenGroup.MOTION,
    "ease": TokenGroup.MOTION,
    "layout": TokenGroup.LAYOUT,
}


def token_group(name: str) -> TokenGroup | None:
    """Return the group implied by a token name, if recognized."""
    canonical = normalize_token(name)
    prefix = canonical.split("-", 1)[0] if canonical else ""
    return _PREFIX_GROUPS.get(prefix)
