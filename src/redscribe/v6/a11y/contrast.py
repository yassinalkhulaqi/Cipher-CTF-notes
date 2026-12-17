"""WCAG 2.x contrast math and palette auditing.

Relative luminance follows the WCAG definition: each sRGB channel is
linearized, then weighted 0.2126 / 0.7152 / 0.0722. The contrast ratio is
``(lighter + 0.05) / (darker + 0.05)`` and always lands in ``[1, 21]``.

All functions are pure and deterministic. Colors are ``#rgb`` or ``#rrggbb``
hex strings (an alpha channel is accepted where compositing is involved), and
parsing errors raise :class:`ContrastError` with the offending value.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping

from redscribe.v6.a11y.types import (
    AA_LARGE,
    AA_NORMAL,
    AAA_LARGE,
    AAA_NORMAL,
    UI_COMPONENT,
    ContrastSample,
    meets_aa,
    meets_aaa,
    wcag_level,
)

Rgb = tuple[int, int, int]

_HEX_CHARS = frozenset("0123456789abcdef")


class ContrastError(ValueError):
    """Raised when a color value cannot be parsed as hex."""


def _expand_hex(raw: str) -> str:
    """Normalize short hex forms into eight digits."""
    text = raw.strip().lower()
    if text.startswith("#"):
        text = text[1:]
    if len(text) == 3:
        text = "".join(char * 2 for char in text) + "ff"
    elif len(text) == 4:
        text = "".join(char * 2 for char in text)
    elif len(text) == 6:
        text = f"{text}ff"
    if len(text) != 8 or any(char not in _HEX_CHARS for char in text):
        raise ContrastError(f"Invalid hex color: {raw}")
    return text


def parse_hex_color(value: str) -> Rgb:
    """Parse a hex color into an opaque RGB triple."""
    channels, _ = parse_hex_alpha(value)
    return channels


def parse_hex_alpha(value: str) -> tuple[Rgb, float]:
    """Parse a hex color into an RGB triple plus an alpha in ``[0, 1]``."""
    if not isinstance(value, str):
        raise ContrastError(f"Invalid hex color: {value}")
    text = _expand_hex(value)
    red = int(text[0:2], 16)
    green = int(text[2:4], 16)
    blue = int(text[4:6], 16)
    alpha = int(text[6:8], 16) / 255.0
    return (red, green, blue), alpha


def format_hex_color(channels: Iterable[float]) -> str:
    """Format three color channels as lowercase ``#rrggbb``."""
    values = tuple(channels)
    if len(values) != 3:
        raise ContrastError("Expected exactly three color channels")
    parts = []
    for channel in values:
        bounded = min(255, max(0, round(channel)))
        parts.append(f"{bounded:02x}")
    return f"#{''.join(parts)}"


def linearize(channel: float) -> float:
    """Convert one sRGB channel (0-255) into a linear luminance component."""
    if not math.isfinite(channel):
        raise ContrastError("Channel must be finite")
    value = min(1.0, max(0.0, channel / 255.0))
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def relative_luminance(color: str) -> float:
    """Return the WCAG relative luminance of a color."""
    red, green, blue = parse_hex_color(color)
    return 0.2126 * linearize(red) + 0.7152 * linearize(green) + 0.0722 * linearize(blue)


def contrast_ratio(first: str, second: str) -> float:
    """Return the WCAG contrast ratio between two colors."""
    left = relative_luminance(first)
    right = relative_luminance(second)
    lighter = max(left, right)
    darker = min(left, right)
    return (lighter + 0.05) / (darker + 0.05)


def is_dark_color(color: str) -> bool:
    """Return whether a color is perceptually dark."""
    return relative_luminance(color) < 0.35


def mix(first: str, second: str, weight: float) -> str:
    """Linearly mix two colors in sRGB space."""
    if not math.isfinite(weight):
        raise ContrastError("Mix weight must be finite")
    amount = min(1.0, max(0.0, weight))
    left = parse_hex_color(first)
    right = parse_hex_color(second)
    return format_hex_color(
        (
            left[0] * (1 - amount) + right[0] * amount,
            left[1] * (1 - amount) + right[1] * amount,
            left[2] * (1 - amount) + right[2] * amount,
        )
    )


def composite(foreground: str, background: str, alpha: float | None = None) -> str:
    """Alpha-composite a foreground over a background."""
    channels, parsed_alpha = parse_hex_alpha(foreground)
    amount = parsed_alpha if alpha is None else alpha
    if not math.isfinite(amount) or not 0.0 <= amount <= 1.0:
        raise ContrastError(f"Invalid alpha: {amount}")
    behind = parse_hex_color(background)
    return format_hex_color(
        (
            channels[0] * amount + behind[0] * (1 - amount),
            channels[1] * amount + behind[1] * (1 - amount),
            channels[2] * amount + behind[2] * (1 - amount),
        )
    )


def required_ratio(*, large: bool = False, ui_component: bool = False) -> float:
    """Return the AA ratio required for a text or component context."""
    if ui_component:
        return UI_COMPONENT
    return AA_LARGE if large else AA_NORMAL


def audit_pair(
    label: str,
    foreground: str,
    background: str,
    *,
    large: bool = False,
    minimum: float | None = None,
) -> ContrastSample:
    """Measure one foreground/background pair into a contrast sample."""
    ratio = contrast_ratio(foreground, background)
    return ContrastSample(
        label=label,
        foreground=foreground,
        background=background,
        ratio=ratio,
        large=large,
        minimum=minimum,
    )


def audit_palette(
    pairs: Iterable[tuple[str, str] | tuple[str, str, str]],
    *,
    large: bool = False,
) -> tuple[ContrastSample, ...]:
    """Audit labeled color pairs, returning samples sorted by label."""
    samples: list[ContrastSample] = []
    for entry in pairs:
        if len(entry) == 2:
            foreground, background = entry
            label = f"{foreground}/{background}"
        elif len(entry) == 3:
            label, foreground, background = entry
        else:
            raise ContrastError("Palette pairs are (foreground, background) or (label, fg, bg)")
        samples.append(audit_pair(label, foreground, background, large=large))
    return tuple(sorted(samples, key=lambda sample: sample.label))


def palette_matrix(
    colors: Mapping[str, str],
) -> tuple[tuple[str, str, float], ...]:
    """Return every ordered-once color pair with its contrast ratio."""
    if not isinstance(colors, Mapping):
        raise ContrastError("Palette must be a mapping of names to colors")
    names = sorted(colors)
    for name in names:
        parse_hex_color(colors[name])
    rows: list[tuple[str, str, float]] = []
    for position, first in enumerate(names):
        for second in names[position + 1 :]:
            rows.append((first, second, contrast_ratio(colors[first], colors[second])))
    return tuple(rows)


def failing_samples(
    samples: Iterable[ContrastSample],
) -> tuple[ContrastSample, ...]:
    """Return samples that miss their required threshold."""
    return tuple(sample for sample in samples if not sample.passes)


def contrast_summary(samples: Iterable[ContrastSample]) -> str:
    """Return a compact pass count such as ``5/7 pairs pass AA``."""
    materialized = tuple(samples)
    passing = sum(1 for sample in materialized if sample.passes)
    return f"{passing}/{len(materialized)} pairs pass AA"


def worst_sample(samples: Iterable[ContrastSample]) -> ContrastSample | None:
    """Return the lowest-ratio sample, or ``None`` for an empty input."""
    materialized = tuple(samples)
    if not materialized:
        return None
    return min(materialized, key=lambda sample: (sample.ratio, sample.label))


def best_foreground(background: str, candidates: Iterable[str] = ("#ffffff", "#000000")) -> str:
    """Pick the candidate with the highest contrast against a background."""
    options = tuple(candidates)
    if not options:
        raise ContrastError("At least one candidate color is required")
    for candidate in options:
        parse_hex_color(candidate)
    return max(options, key=lambda candidate: contrast_ratio(candidate, background))


def adjust_foreground(
    foreground: str,
    background: str,
    *,
    target: float = AA_NORMAL,
    steps: int = 24,
) -> str:
    """Darken or lighten a foreground until it reaches a target ratio.

    The direction is chosen from the background luminance, and the search is a
    deterministic linear ramp toward black or white. When no step reaches the
    target the best measured candidate is returned.
    """
    if steps < 1:
        raise ContrastError("steps must be positive")
    if target < 1 or target > 21:
        raise ContrastError("target must be between 1 and 21")
    pole = "#000000" if relative_luminance(background) >= 0.5 else "#ffffff"
    best = foreground
    best_ratio = contrast_ratio(foreground, background)
    for step in range(1, steps + 1):
        candidate = mix(foreground, pole, step / steps)
        ratio = contrast_ratio(candidate, background)
        if ratio >= target:
            return candidate
        if ratio > best_ratio:
            best, best_ratio = candidate, ratio
    return best


def describe_ratio(ratio: float, large: bool = False) -> str:
    """Render a ratio with its WCAG level, e.g. ``4.83:1 (AA)``."""
    if not math.isfinite(ratio) or ratio < 1 or ratio > 21:
        raise ContrastError(f"Invalid contrast ratio: {ratio}")
    return f"{ratio:.2f}:1 ({wcag_level(ratio, large)})"


def passes_aa(ratio: float, large: bool = False) -> bool:
    """Return whether a ratio meets WCAG AA."""
    return meets_aa(ratio, large)


def passes_aaa(ratio: float, large: bool = False) -> bool:
    """Return whether a ratio meets WCAG AAA."""
    return meets_aaa(ratio, large)


def threshold_for(level: str, large: bool = False) -> float:
    """Return the ratio threshold for a named WCAG level."""
    normalized = str(level).strip().upper()
    if normalized == "AAA":
        return AAA_LARGE if large else AAA_NORMAL
    if normalized == "AA":
        return AA_LARGE if large else AA_NORMAL
    if normalized in {"AA LARGE", "UI"}:
        return AA_LARGE
    raise ContrastError(f"Unknown WCAG level: {level}")
