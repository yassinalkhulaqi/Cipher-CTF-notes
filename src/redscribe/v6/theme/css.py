"""Deterministic CSS custom-property generation for themes.

Every token becomes one custom property under a configurable selector::

    :root {
      /* color */
      --rs-color-background: #0b0d10;
      ...
    }

Names are escaped to a safe identifier alphabet and values are validated so a
token can never terminate a declaration or a rule. Output is sorted by
variable name, which makes stylesheets byte-for-byte reproducible and easy to
diff in review.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

from redscribe.v6.theme.motion import easing_curve, motion_css_variables, resolve_motion
from redscribe.v6.theme.types import (
    DensityProfile,
    Easing,
    MotionPlan,
    Palette,
    ThemeSpec,
    Token,
    TokenGroup,
    TokenSet,
    density_overrides,
)

DEFAULT_PREFIX = "rs"
DEFAULT_SELECTOR = ":root"

_IDENTIFIER_UNSAFE = re.compile(r"[^a-z0-9-]+")
_MULTI_DASH = re.compile(r"-{2,}")
_FORBIDDEN_VALUE_CHARS = frozenset(';{}<>\\\n\r\t"')
_SELECTOR_PATTERN = re.compile(r"^[A-Za-z0-9_:.#\[\]=\"' -]+$")
_GROUP_ORDER: tuple[TokenGroup, ...] = (
    TokenGroup.COLOR,
    TokenGroup.SPACING,
    TokenGroup.RADIUS,
    TokenGroup.TYPOGRAPHY,
    TokenGroup.ELEVATION,
    TokenGroup.Z_INDEX,
    TokenGroup.MOTION,
)


class CssError(ValueError):
    """Raised when a token cannot be rendered safely as CSS."""


def escape_identifier(value: str) -> str:
    """Escape arbitrary text into a lowercase CSS identifier fragment."""
    text = _IDENTIFIER_UNSAFE.sub("-", value.strip().casefold())
    text = _MULTI_DASH.sub("-", text).strip("-")
    if not text:
        raise CssError(f"Cannot build an identifier from: {value!r}")
    if text[0].isdigit():
        text = f"_{text}"
    return text


def escape_css_value(value: str) -> str:
    """Validate and normalize a CSS value.

    Rejects characters that could terminate a declaration or inject a rule
    (``;``, braces, angle brackets, backslashes, quotes and newlines).
    """
    if not isinstance(value, str):
        raise CssError("CSS value must be a string")
    if any(char in _FORBIDDEN_VALUE_CHARS or ord(char) < 32 for char in value):
        raise CssError(f"Unsafe CSS value: {value!r}")
    text = " ".join(value.split())
    if not text:
        raise CssError("CSS value cannot be blank")
    return text


def css_variable_name(token_name: str, prefix: str = DEFAULT_PREFIX) -> str:
    """Return the custom property name for a token name."""
    if not token_name.strip():
        raise CssError("Token name cannot be blank")
    return f"--{escape_identifier(prefix)}-{escape_identifier(token_name)}"


def validate_selector(selector: str) -> str:
    """Validate a CSS selector used for a generated block."""
    text = selector.strip()
    if not text or not _SELECTOR_PATTERN.match(text):
        raise CssError(f"Unsafe CSS selector: {selector!r}")
    return text


def declaration(token_name: str, value: str, prefix: str = DEFAULT_PREFIX) -> str:
    """Render one custom property declaration."""
    return f"  {css_variable_name(token_name, prefix)}: {escape_css_value(value)};"


def _group_comment(group: TokenGroup) -> str:
    """Return the comment line introducing a token group."""
    return f"  /* {group.value} */"


def _ordered_groups(tokens: Iterable[Token]) -> tuple[TokenGroup, ...]:
    """Return the groups present in a stable order."""
    present = {token.group for token in tokens}
    ordered = [group for group in _GROUP_ORDER if group in present]
    ordered.extend(sorted((group for group in present if group not in _GROUP_ORDER), key=str))
    return tuple(ordered)


def tokens_to_css(
    tokens: TokenSet,
    *,
    selector: str = DEFAULT_SELECTOR,
    prefix: str = DEFAULT_PREFIX,
    header: str = "",
) -> str:
    """Render a token set as one CSS rule block."""
    lines: list[str] = []
    if header:
        lines.append(f"/* {header} */")
    lines.append(f"{validate_selector(selector)} {{")
    for group in _ordered_groups(tokens.tokens):
        lines.append(_group_comment(group))
        for token in tokens.by_group(group):
            lines.append(declaration(token.name, token.value, prefix))
    lines.append("}")
    return "\n".join(lines) + "\n"


def values_to_css(
    values: Mapping[str, str],
    *,
    selector: str = DEFAULT_SELECTOR,
    prefix: str = DEFAULT_PREFIX,
    header: str = "",
) -> str:
    """Render a name/value mapping as one CSS rule block."""
    lines: list[str] = []
    if header:
        lines.append(f"/* {header} */")
    lines.append(f"{validate_selector(selector)} {{")
    for name in sorted(values):
        lines.append(declaration(name, values[name], prefix))
    lines.append("}")
    return "\n".join(lines) + "\n"


def palette_css(palette: Palette, *, selector: str = DEFAULT_SELECTOR) -> str:
    """Render a palette as color custom properties."""
    return tokens_to_css(
        palette.to_tokens(),
        selector=selector,
        header=f"{palette.mode.value} palette derived from {palette.seed}",
    )


def density_css(profile: DensityProfile, *, selector: str = ":root") -> str:
    """Render density overrides as custom properties."""
    return values_to_css(
        profile.overrides,
        selector=selector,
        header=f"density: {profile.density.value}",
    )


def motion_css(plan: MotionPlan, *, selector: str = ":root") -> str:
    """Render a resolved motion plan as custom properties."""
    lines: list[str] = [f"/* motion: {plan.policy.value} */", f"{validate_selector(selector)} {{"]
    for name, value in motion_css_variables(plan).items():
        lines.append(f"  {name}: {escape_css_value(value)};")
    lines.append("}")
    return "\n".join(lines) + "\n"


def theme_variables(theme: ThemeSpec, *, motion_variables: bool = True) -> dict[str, str]:
    """Return every custom property a theme renders, keyed by variable name."""
    values = theme.tokens.as_map()
    values.update(density_overrides(theme.density))
    variables = {css_variable_name(name): value for name, value in values.items()}
    if motion_variables:
        plan = resolve_motion(theme.motion)
        for name, value in motion_css_variables(plan).items():
            variables[name] = value
    return dict(sorted(variables.items()))


def theme_stylesheet(
    theme: ThemeSpec,
    *,
    selector: str = DEFAULT_SELECTOR,
    prefix: str = DEFAULT_PREFIX,
) -> str:
    """Render a complete stylesheet for a theme."""
    lines: list[str] = [
        f"/* RedScribe theme: {theme.theme_id} ({theme.mode.value}, {theme.density.value}) */",
        f"{validate_selector(selector)} {{",
    ]
    for group in _ordered_groups(theme.tokens.tokens):
        lines.append(_group_comment(group))
        for token in theme.tokens.by_group(group):
            lines.append(declaration(token.name, token.value, prefix))
    lines.append(_group_comment(TokenGroup.SPACING))
    for name, value in sorted(density_overrides(theme.density).items()):
        lines.append(declaration(name, value, prefix))
    lines.append("  /* motion */")
    plan = resolve_motion(theme.motion)
    for name, value in motion_css_variables(plan).items():
        lines.append(f"  {name}: {escape_css_value(value)};")
    lines.append("}")
    return "\n".join(lines) + "\n"


def minify_css(css: str) -> str:
    """Collapse a generated stylesheet into a single deterministic line."""
    without_comments = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    collapsed = " ".join(without_comments.split())
    return (
        collapsed.replace(" {", "{")
        .replace("{ ", "{")
        .replace(" }", "}")
        .replace("; ", ";")
        .replace(": ", ":")
    )


def count_declarations(css: str) -> int:
    """Count custom property declarations in a stylesheet."""
    return len(re.findall(r"--[a-z0-9-]+\s*:", css))


def easing_variables() -> dict[str, str]:
    """Return the easing custom properties for every easing token."""
    return {f"--rs-motion-easing-{item.value}": easing_curve(item) for item in Easing}


__all__: tuple[str, ...] = (
    "DEFAULT_PREFIX",
    "DEFAULT_SELECTOR",
    "CssError",
    "count_declarations",
    "css_variable_name",
    "declaration",
    "density_css",
    "easing_variables",
    "escape_css_value",
    "escape_identifier",
    "minify_css",
    "motion_css",
    "palette_css",
    "theme_stylesheet",
    "theme_variables",
    "tokens_to_css",
    "validate_selector",
    "values_to_css",
)
