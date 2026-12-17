"""Reading-mode token sets and motion policy resolution.

Reading modes are pure token bundles rather than component variants: a
consumer applies the tokens to a reading surface and every child inherits the
typography. Motion is resolved from the user preference plus the operating
system's reduced-motion flag, with a documented floor for essential animation.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import fields

from redscribe.v6.a11y.types import (
    MotionContext,
    MotionLevel,
    MotionPreference,
    ReadingMode,
    ReadingTokens,
)

READING_TOKENS: Mapping[ReadingMode, ReadingTokens] = {
    ReadingMode.STANDARD: ReadingTokens(
        font_family="Inter, ui-sans-serif, system-ui, sans-serif",
        font_size=15.0,
        line_height=1.55,
        letter_spacing=0.0,
        word_spacing=0.0,
        paragraph_spacing=12.0,
        max_width=760,
    ),
    ReadingMode.DYSLEXIA: ReadingTokens(
        font_family='"Atkinson Hyperlegible", "OpenDyslexic", Verdana, sans-serif',
        font_size=17.0,
        line_height=1.8,
        letter_spacing=0.35,
        word_spacing=1.6,
        paragraph_spacing=18.0,
        max_width=680,
    ),
    ReadingMode.HIGH_CONTRAST: ReadingTokens(
        font_family="Inter, ui-sans-serif, system-ui, sans-serif",
        font_size=16.0,
        line_height=1.7,
        letter_spacing=0.2,
        word_spacing=0.8,
        paragraph_spacing=16.0,
        max_width=720,
    ),
}

READING_MODE_LABELS: Mapping[ReadingMode, str] = {
    ReadingMode.STANDARD: "Standard",
    ReadingMode.DYSLEXIA: "Dyslexia friendly",
    ReadingMode.HIGH_CONTRAST: "High contrast",
}

READING_MODE_DESCRIPTIONS: Mapping[ReadingMode, str] = {
    ReadingMode.STANDARD: "Default UI typography with a comfortable measure.",
    ReadingMode.DYSLEXIA: "Wider spacing, larger text and a shorter line length.",
    ReadingMode.HIGH_CONTRAST: "Denser text with stronger contrast-oriented spacing.",
}

MOTION_LEVEL_LABELS: Mapping[MotionLevel, str] = {
    MotionLevel.FULL: "Full motion",
    MotionLevel.SUBTLE: "Subtle motion",
    MotionLevel.OFF: "No motion",
}


def reading_tokens(mode: ReadingMode | str) -> ReadingTokens:
    """Return the token set for a reading mode."""
    return READING_TOKENS[ReadingMode.parse(mode)]


def available_reading_modes() -> tuple[ReadingMode, ...]:
    """Return reading modes in declaration order."""
    return tuple(ReadingMode)


def reading_mode_label(mode: ReadingMode | str) -> str:
    """Return the human label of a reading mode."""
    return READING_MODE_LABELS[ReadingMode.parse(mode)]


def reading_mode_description(mode: ReadingMode | str) -> str:
    """Return the human description of a reading mode."""
    return READING_MODE_DESCRIPTIONS[ReadingMode.parse(mode)]


def merge_reading_tokens(
    base: ReadingTokens,
    overrides: Mapping[str, object],
) -> ReadingTokens:
    """Return a token set with validated overrides applied."""
    if not isinstance(base, ReadingTokens):
        raise ValueError("Base tokens must be a ReadingTokens value")
    known = {item.name for item in fields(ReadingTokens)}
    unknown = sorted(set(overrides) - known)
    if unknown:
        raise ValueError(f"Unknown reading token overrides: {', '.join(unknown)}")
    merged: dict[str, object] = {**base.as_dict(), **dict(overrides)}
    return ReadingTokens(
        font_family=str(merged["font_family"]),
        font_size=_number(merged["font_size"], "font_size"),
        line_height=_number(merged["line_height"], "line_height"),
        letter_spacing=_number(merged["letter_spacing"], "letter_spacing"),
        word_spacing=_number(merged["word_spacing"], "word_spacing"),
        paragraph_spacing=_number(merged["paragraph_spacing"], "paragraph_spacing"),
        max_width=_integer(merged["max_width"], "max_width"),
    )


def _number(value: object, name: str) -> float:
    """Coerce a numeric override, rejecting booleans and text."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"{name} must be numeric")
    return float(value)


def _integer(value: object, name: str) -> int:
    """Coerce an integer override, rejecting booleans and text."""
    if isinstance(value, bool):
        raise ValueError(f"{name} must be an integer")
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    raise ValueError(f"{name} must be an integer")


def resolve_motion(context: MotionContext) -> MotionLevel:
    """Resolve the motion level from preference and environment.

    - An explicit ``off`` preference disables all non-essential motion.
    - The OS reduced-motion flag disables all non-essential motion.
    - Essential motion is never fully disabled; it degrades to ``subtle``.
    - Otherwise the preference passes through.
    """
    if not isinstance(context, MotionContext):
        raise ValueError("Motion context must be a MotionContext value")
    if context.preference is MotionPreference.OFF or context.reduced_motion:
        return MotionLevel.SUBTLE if context.essential else MotionLevel.OFF
    if context.preference is MotionPreference.SUBTLE:
        return MotionLevel.SUBTLE
    return MotionLevel.FULL


def resolve_motion_from(
    preference: MotionPreference | str = MotionPreference.FULL,
    *,
    reduced_motion: bool = False,
    essential: bool = False,
) -> MotionLevel:
    """Resolve motion from loose arguments."""
    return resolve_motion(
        MotionContext(
            reduced_motion=reduced_motion,
            preference=MotionPreference.parse(preference),
            essential=essential,
        )
    )


def motion_scale(level: MotionLevel | str) -> float:
    """Return the animation scale factor for a level."""
    return MotionLevel.parse(level).scale


def motion_duration(base_ms: int, level: MotionLevel | str) -> int:
    """Scale a base duration by a motion level, rounding to milliseconds."""
    if not isinstance(base_ms, int) or isinstance(base_ms, bool) or base_ms < 0:
        raise ValueError("Base duration must be a non-negative integer")
    return round(base_ms * motion_scale(level))


def should_animate(level: MotionLevel | str) -> bool:
    """Return whether non-essential animation may run."""
    return MotionLevel.parse(level).animates


def motion_label(level: MotionLevel | str) -> str:
    """Return the human label of a motion level."""
    return MOTION_LEVEL_LABELS[MotionLevel.parse(level)]


def reading_css(mode: ReadingMode | str, prefix: str = "--v6-a11y") -> dict[str, str]:
    """Render a reading mode as CSS custom properties."""
    return reading_tokens(mode).css_variables(prefix)


def motion_css(
    level: MotionLevel | str,
    base_ms: int = 220,
    prefix: str = "--v6-a11y",
) -> dict[str, str]:
    """Render a motion level as CSS custom properties."""
    resolved = MotionLevel.parse(level)
    return {
        f"{prefix}-motion-level": resolved.value,
        f"{prefix}-motion-scale": str(resolved.scale),
        f"{prefix}-motion-duration": f"{motion_duration(base_ms, resolved)}ms",
    }
