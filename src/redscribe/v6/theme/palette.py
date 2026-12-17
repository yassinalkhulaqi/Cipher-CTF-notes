"""Deterministic palette derivation and WCAG contrast auditing.

A palette is derived from one seed color by rotating and clamping its HSL
components with fixed role recipes. There is no randomness: the same seed and
mode always produce the same swatches, which keeps themes diffable and
snapshots reproducible.

Contrast math follows WCAG 2.x: sRGB channels are linearized, weighted
0.2126 / 0.7152 / 0.0722, and the ratio is ``(lighter + 0.05) / (darker +
0.05)``.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence

from redscribe.v6.theme.types import (
    ColorRole,
    ContrastReport,
    ContrastSample,
    Palette,
    Swatch,
    ThemeMode,
    WcagLevel,
    level_for_ratio,
    normalize_hex,
    required_ratio,
)

Rgb = tuple[int, int, int]
Hsl = tuple[float, float, float]

AA_NORMAL = 4.5
AA_LARGE = 3.0
AAA_NORMAL = 7.0
AAA_LARGE = 4.5

DEFAULT_CONTRAST_PAIRS: tuple[tuple[ColorRole, ColorRole, bool], ...] = (
    (ColorRole.TEXT, ColorRole.BACKGROUND, False),
    (ColorRole.TEXT, ColorRole.SURFACE, False),
    (ColorRole.TEXT_MUTED, ColorRole.BACKGROUND, False),
    (ColorRole.TEXT_MUTED, ColorRole.SURFACE, False),
    (ColorRole.PRIMARY_CONTRAST, ColorRole.PRIMARY, False),
    (ColorRole.TEXT_INVERSE, ColorRole.PRIMARY, True),
    (ColorRole.FOCUS, ColorRole.BACKGROUND, True),
    (ColorRole.BORDER_STRONG, ColorRole.BACKGROUND, True),
)


class PaletteError(ValueError):
    """Raised when a color value cannot be parsed or derived."""


def _channels(value: str) -> Rgb:
    """Parse a hex color into an RGB triple."""
    text = normalize_hex(value)
    return (int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16))


def hex_to_rgb(value: str) -> Rgb:
    """Parse a hex color into an RGB triple."""
    try:
        return _channels(value)
    except ValueError as error:
        raise PaletteError(str(error)) from error


def rgb_to_hex(channels: Iterable[float]) -> str:
    """Format three channels as a lowercase hex color."""
    values = tuple(channels)
    if len(values) != 3:
        raise PaletteError("Expected exactly three color channels")
    parts: list[str] = []
    for channel in values:
        if not math.isfinite(channel):
            raise PaletteError("Color channel must be finite")
        parts.append(f"{min(255, max(0, round(channel))):02x}")
    return f"#{''.join(parts)}"


def rgb_to_hsl(channels: Rgb) -> Hsl:
    """Convert an RGB triple to hue (degrees), saturation and lightness (0-1)."""
    red, green, blue = (component / 255.0 for component in channels)
    maximum = max(red, green, blue)
    minimum = min(red, green, blue)
    delta = maximum - minimum
    lightness = (maximum + minimum) / 2.0
    if delta == 0:
        return (0.0, 0.0, lightness)
    saturation = delta / (1 - abs(2 * lightness - 1))
    if maximum == red:
        hue = ((green - blue) / delta) % 6
    elif maximum == green:
        hue = (blue - red) / delta + 2
    else:
        hue = (red - green) / delta + 4
    return (hue * 60.0, min(1.0, saturation), lightness)


def hsl_to_rgb(hsl: Hsl) -> Rgb:
    """Convert hue (degrees), saturation and lightness into an RGB triple."""
    hue, saturation, lightness = hsl
    if not all(math.isfinite(component) for component in hsl):
        raise PaletteError("HSL components must be finite")
    normalized_hue = hue % 360.0
    bounded_saturation = min(1.0, max(0.0, saturation))
    bounded_lightness = min(1.0, max(0.0, lightness))
    chroma = (1 - abs(2 * bounded_lightness - 1)) * bounded_saturation
    second = chroma * (1 - abs((normalized_hue / 60.0) % 2 - 1))
    match = normalized_hue // 60
    if match == 0:
        base = (chroma, second, 0.0)
    elif match == 1:
        base = (second, chroma, 0.0)
    elif match == 2:
        base = (0.0, chroma, second)
    elif match == 3:
        base = (0.0, second, chroma)
    elif match == 4:
        base = (second, 0.0, chroma)
    else:
        base = (chroma, 0.0, second)
    offset = bounded_lightness - chroma / 2
    return (
        round((base[0] + offset) * 255),
        round((base[1] + offset) * 255),
        round((base[2] + offset) * 255),
    )


def hex_to_hsl(value: str) -> Hsl:
    """Convert a hex color to HSL."""
    return rgb_to_hsl(hex_to_rgb(value))


def hsl_to_hex(hsl: Hsl) -> str:
    """Convert HSL to a hex color."""
    return rgb_to_hex(hsl_to_rgb(hsl))


def shift_hsl(
    value: str,
    *,
    hue_delta: float = 0.0,
    saturation: float | None = None,
    saturation_scale: float = 1.0,
    lightness: float | None = None,
    lightness_delta: float = 0.0,
) -> str:
    """Return a hex color with adjusted HSL components."""
    hue, sat, light = hex_to_hsl(value)
    new_sat = sat * saturation_scale if saturation is None else saturation
    new_light = light if lightness is None else lightness
    return hsl_to_hex((hue + hue_delta, new_sat, new_light + lightness_delta))


def clamp(value: float, low: float, high: float) -> float:
    """Clamp a value into an inclusive range."""
    if not math.isfinite(value):
        raise PaletteError("Cannot clamp a non-finite value")
    return min(high, max(low, value))


def linearize(channel: float) -> float:
    """Linearize one sRGB channel expressed in 0-255."""
    if not math.isfinite(channel):
        raise PaletteError("Channel must be finite")
    value = clamp(channel, 0.0, 255.0) / 255.0
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def relative_luminance(value: str) -> float:
    """Return the WCAG relative luminance of a color."""
    red, green, blue = hex_to_rgb(value)
    return 0.2126 * linearize(red) + 0.7152 * linearize(green) + 0.0722 * linearize(blue)


def contrast_ratio(first: str, second: str) -> float:
    """Return the WCAG contrast ratio between two colors."""
    left = relative_luminance(first)
    right = relative_luminance(second)
    lighter = max(left, right)
    darker = min(left, right)
    return (lighter + 0.05) / (darker + 0.05)


def best_foreground(background: str, candidates: Sequence[str] = ()) -> str:
    """Pick the candidate with the highest contrast against a background."""
    options = tuple(candidates) or ("#000000", "#ffffff")
    return max(options, key=lambda candidate: (contrast_ratio(candidate, background), candidate))


def _role_recipes(mode: ThemeMode) -> Mapping[ColorRole, tuple[float, float, float]]:
    """Return per-role (hue delta, saturation, lightness) recipes."""
    if mode is ThemeMode.DARK:
        return {
            ColorRole.BACKGROUND: (0.0, 0.16, 0.08),
            ColorRole.SURFACE: (0.0, 0.14, 0.12),
            ColorRole.SURFACE_RAISED: (0.0, 0.12, 0.16),
            ColorRole.SURFACE_SUNKEN: (0.0, 0.18, 0.05),
            ColorRole.OVERLAY: (0.0, 0.10, 0.03),
            ColorRole.BORDER: (0.0, 0.10, 0.24),
            ColorRole.BORDER_STRONG: (0.0, 0.12, 0.44),
            ColorRole.TEXT: (0.0, 0.08, 0.96),
            ColorRole.TEXT_MUTED: (0.0, 0.08, 0.72),
            ColorRole.TEXT_INVERSE: (0.0, 0.10, 0.10),
            ColorRole.PRIMARY: (0.0, 0.72, 0.62),
            ColorRole.PRIMARY_HOVER: (0.0, 0.78, 0.70),
            ColorRole.PRIMARY_CONTRAST: (0.0, 0.0, 0.02),
            ColorRole.SECONDARY: (32.0, 0.42, 0.55),
            ColorRole.ACCENT: (-42.0, 0.68, 0.64),
            ColorRole.SUCCESS: (-115.0, 0.52, 0.52),
            ColorRole.WARNING: (-8.0, 0.86, 0.56),
            ColorRole.DANGER: (180.0, 0.68, 0.56),
            ColorRole.INFO: (-160.0, 0.66, 0.58),
            ColorRole.FOCUS: (0.0, 0.92, 0.68),
            ColorRole.SELECTION: (0.0, 0.52, 0.32),
            ColorRole.SHADOW: (0.0, 0.20, 0.02),
        }
    return {
        ColorRole.BACKGROUND: (0.0, 0.22, 0.985),
        ColorRole.SURFACE: (0.0, 0.20, 0.995),
        ColorRole.SURFACE_RAISED: (0.0, 0.22, 1.0),
        ColorRole.SURFACE_SUNKEN: (0.0, 0.24, 0.95),
        ColorRole.OVERLAY: (0.0, 0.18, 0.20),
        ColorRole.BORDER: (0.0, 0.18, 0.86),
        ColorRole.BORDER_STRONG: (0.0, 0.22, 0.50),
        ColorRole.TEXT: (0.0, 0.24, 0.12),
        ColorRole.TEXT_MUTED: (0.0, 0.14, 0.40),
        ColorRole.TEXT_INVERSE: (0.0, 0.10, 0.98),
        ColorRole.PRIMARY: (0.0, 0.78, 0.36),
        ColorRole.PRIMARY_HOVER: (0.0, 0.82, 0.30),
        ColorRole.PRIMARY_CONTRAST: (0.0, 0.0, 0.99),
        ColorRole.SECONDARY: (32.0, 0.52, 0.38),
        ColorRole.ACCENT: (-42.0, 0.62, 0.42),
        ColorRole.SUCCESS: (-115.0, 0.56, 0.30),
        ColorRole.WARNING: (-8.0, 0.82, 0.34),
        ColorRole.DANGER: (180.0, 0.66, 0.40),
        ColorRole.INFO: (-160.0, 0.62, 0.38),
        ColorRole.FOCUS: (0.0, 0.90, 0.34),
        ColorRole.SELECTION: (0.0, 0.62, 0.86),
        ColorRole.SHADOW: (0.0, 0.24, 0.10),
    }


def derive_palette(seed: str, mode: ThemeMode | str = ThemeMode.DARK) -> Palette:
    """Derive every semantic color role from a seed color.

    The seed supplies the hue; each role applies a fixed saturation and
    lightness recipe plus an optional hue rotation. ``primary-contrast`` is
    chosen from black or white by measured contrast, not by a lightness
    threshold.
    """
    normalized_seed = normalize_hex(seed)
    parsed_mode = ThemeMode.parse(mode)
    seed_hue, _, _ = hex_to_hsl(normalized_seed)
    recipes = _role_recipes(parsed_mode)
    swatches: list[Swatch] = []
    for role in ColorRole:
        if role is ColorRole.PRIMARY_CONTRAST:
            continue
        hue_delta, saturation, lightness = recipes[role]
        color = hsl_to_hex(
            (
                (seed_hue + hue_delta) % 360.0,
                clamp(saturation, 0.0, 1.0),
                clamp(lightness, 0.0, 1.0),
            )
        )
        swatches.append(Swatch(role=role, value=color))
    partial = Palette(seed=normalized_seed, mode=parsed_mode, swatches=tuple(swatches))
    contrast = best_foreground(partial.color(ColorRole.PRIMARY))
    return partial.with_color(ColorRole.PRIMARY_CONTRAST, contrast)


def light_palette(seed: str) -> Palette:
    """Derive the light variant of a palette."""
    return derive_palette(seed, ThemeMode.LIGHT)


def dark_palette(seed: str) -> Palette:
    """Derive the dark variant of a palette."""
    return derive_palette(seed, ThemeMode.DARK)


def palette_matrix(seed: str) -> tuple[Palette, Palette]:
    """Return the light and dark palettes for one seed."""
    return (light_palette(seed), dark_palette(seed))


def audit_pair(
    foreground: str,
    background: str,
    *,
    pair: str = "",
    large_text: bool = False,
    minimum: WcagLevel | str | None = None,
) -> ContrastSample:
    """Measure one foreground/background pair against a WCAG minimum."""
    ratio = contrast_ratio(foreground, background)
    level = level_for_ratio(ratio, large_text=large_text)
    if minimum is None:
        required = AA_LARGE if large_text else AA_NORMAL
    else:
        required = required_ratio(minimum)
    return ContrastSample(
        foreground=foreground,
        background=background,
        ratio=ratio,
        level=level,
        required=required,
        pair=pair,
        large_text=large_text,
    )


def audit_palette(
    palette: Palette,
    pairs: Iterable[tuple[ColorRole, ColorRole, bool]] = DEFAULT_CONTRAST_PAIRS,
) -> ContrastReport:
    """Audit a palette against semantic role pairs."""
    samples: list[ContrastSample] = []
    for foreground_role, background_role, large_text in pairs:
        if not palette.has(foreground_role) or not palette.has(background_role):
            continue
        label = f"{foreground_role.value} on {background_role.value}"
        samples.append(
            audit_pair(
                palette.color(foreground_role),
                palette.color(background_role),
                pair=label,
                large_text=large_text,
            )
        )
    return ContrastReport(samples=tuple(samples))


def describe_ratio(ratio: float) -> str:
    """Return a short human readable contrast description."""
    level = level_for_ratio(ratio)
    return f"{ratio:.2f}:1 ({level.label})"


def failing_samples(report: ContrastReport) -> tuple[ContrastSample, ...]:
    """Return only the failing samples of a report."""
    return report.failures


def worst_sample(report: ContrastReport) -> ContrastSample | None:
    """Return the lowest-contrast sample of a report."""
    return report.worst


def composite(foreground: str, background: str, alpha: float) -> str:
    """Composite a foreground color over a background with an alpha in 0-1."""
    if not math.isfinite(alpha):
        raise PaletteError("Alpha must be finite")
    amount = clamp(alpha, 0.0, 1.0)
    front = hex_to_rgb(foreground)
    back = hex_to_rgb(background)
    return rgb_to_hex(front[index] * amount + back[index] * (1.0 - amount) for index in range(3))


def mix(first: str, second: str, weight: float) -> str:
    """Linearly mix two colors in sRGB space."""
    if not math.isfinite(weight):
        raise PaletteError("Mix weight must be finite")
    amount = clamp(weight, 0.0, 1.0)
    left = hex_to_rgb(first)
    right = hex_to_rgb(second)
    return rgb_to_hex(left[index] * (1.0 - amount) + right[index] * amount for index in range(3))


__all__: tuple[str, ...] = (
    "AAA_LARGE",
    "AAA_NORMAL",
    "AA_LARGE",
    "AA_NORMAL",
    "DEFAULT_CONTRAST_PAIRS",
    "Hsl",
    "PaletteError",
    "Rgb",
    "audit_pair",
    "audit_palette",
    "best_foreground",
    "clamp",
    "composite",
    "contrast_ratio",
    "dark_palette",
    "derive_palette",
    "describe_ratio",
    "failing_samples",
    "hex_to_hsl",
    "hex_to_rgb",
    "hsl_to_hex",
    "hsl_to_rgb",
    "light_palette",
    "linearize",
    "mix",
    "palette_matrix",
    "relative_luminance",
    "rgb_to_hex",
    "rgb_to_hsl",
    "shift_hsl",
    "worst_sample",
)
