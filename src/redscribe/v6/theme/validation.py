"""Deterministic validation for theme tokens, palettes and manifests.

Following the v6 foundation convention, validators never raise from deep
helpers: they return a :class:`~redscribe.v6.foundation.validation.ValidationReport`
of :class:`~redscribe.v6.foundation.types.ValidationIssue` values with stable
codes and dotted paths. Parser helpers return ``(value, report)`` tuples so a
caller can decide whether to continue with partial input.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.foundation.validation import (
    CODE_INVALID_TYPE,
    CODE_INVALID_VALUE,
    CODE_MISSING_FIELD,
    CODE_TOO_LONG,
    CODE_UNKNOWN_FIELD,
    ValidationReport,
)
from redscribe.v6.theme.types import (
    DEFAULT_TOKEN_SPECS,
    MANIFEST_SCHEMA,
    MAX_THEME_ID_LENGTH,
    MAX_THEME_NAME_LENGTH,
    MAX_TOKEN_NAME_LENGTH,
    MAX_TOKEN_VALUE_LENGTH,
    MAX_TOKENS,
    ColorRole,
    Density,
    Easing,
    MotionKind,
    MotionPolicy,
    Palette,
    ThemeManifest,
    ThemeMode,
    ThemeSpec,
    Token,
    TokenGroup,
    TokenKind,
    TokenSet,
    TransitionSpec,
    is_hex_color,
    token_group_from_name,
    token_kind_from_value,
)

CODE_INVALID_TOKEN = "invalid_token"
CODE_UNKNOWN_TOKEN = "unknown_token"
CODE_MISSING_TOKEN = "missing_token"
CODE_TOKEN_GROUP = "token_group_mismatch"
CODE_TOKEN_KIND = "token_kind_mismatch"
CODE_INVALID_COLOR = "invalid_color"
CODE_INVALID_SEED = "invalid_seed"
CODE_INVALID_MODE = "invalid_mode"
CODE_INVALID_DENSITY = "invalid_density"
CODE_INVALID_MOTION = "invalid_motion"
CODE_INVALID_TRANSITION = "invalid_transition"
CODE_DUPLICATE = "duplicate"
CODE_UNSUPPORTED_SCHEMA = "unsupported_schema"
CODE_CONTRAST = "contrast_failure"
CODE_INVALID_MANIFEST = "invalid_manifest"

MANIFEST_FIELDS: frozenset[str] = frozenset(
    {
        "schema",
        "id",
        "name",
        "mode",
        "seed",
        "density",
        "motion",
        "description",
        "tokens",
        "checksum",
    }
)
THEME_FIELDS: frozenset[str] = frozenset(
    {
        "id",
        "name",
        "mode",
        "seed",
        "density",
        "motion",
        "version",
        "description",
        "builtin",
        "tokens",
    }
)
TRANSITION_FIELDS: frozenset[str] = frozenset(
    {
        "name",
        "kind",
        "duration_ms",
        "easing",
        "reduced_duration_ms",
        "reduced_easing",
        "description",
    }
)
PALETTE_FIELDS: frozenset[str] = frozenset({"seed", "mode", "colors"})

_REQUIRED_SPECS: tuple[str, ...] = tuple(spec.name for spec in DEFAULT_TOKEN_SPECS if spec.required)
_SPEC_INDEX = {spec.name: spec for spec in DEFAULT_TOKEN_SPECS}
_THEME_ID = re.compile(r"^[a-z][a-z0-9-]{0,63}$")


def _issue(code: str, message: str, path: str) -> ValidationIssue:
    """Build one validation issue."""
    return ValidationIssue(code=code, message=message, path=path)


def _check_text(value: object, path: str, *, maximum: int) -> ValidationIssue | None:
    """Validate a non-blank bounded string."""
    if not isinstance(value, str):
        return _issue(CODE_INVALID_TYPE, "Expected a string", path)
    if not value.strip():
        return _issue(CODE_INVALID_VALUE, "Value cannot be blank", path)
    if len(value) > maximum:
        return _issue(CODE_TOO_LONG, f"Value exceeds {maximum} characters", path)
    return None


def validate_token_name(name: object, path: str = "token.name") -> ValidationIssue | None:
    """Validate a token name against the canonical pattern."""
    if not isinstance(name, str):
        return _issue(CODE_INVALID_TYPE, "Token name must be a string", path)
    if len(name) > MAX_TOKEN_NAME_LENGTH:
        return _issue(CODE_TOO_LONG, "Token name is too long", path)
    if re.fullmatch(r"^[a-z][a-z0-9]*(\.[a-z0-9-]+)+$", name) is None:
        return _issue(
            CODE_INVALID_TOKEN,
            "Token names are lowercase dotted segments such as color.text",
            path,
        )
    return None


def validate_token_value(
    value: object, kind: TokenKind, path: str = "token.value"
) -> ValidationIssue | None:
    """Validate that a value fits its declared token kind."""
    if not isinstance(value, str):
        return _issue(CODE_INVALID_TYPE, "Token value must be a string", path)
    text = value.strip()
    if not text:
        return _issue(CODE_INVALID_VALUE, "Token value cannot be blank", path)
    if len(text) > MAX_TOKEN_VALUE_LENGTH:
        return _issue(CODE_TOO_LONG, "Token value is too long", path)
    if kind is TokenKind.COLOR and not is_hex_color(text):
        return _issue(CODE_INVALID_COLOR, "Colors must be lowercase #rrggbb", path)
    if kind is TokenKind.DURATION and re.fullmatch(r"\d+ms", text) is None:
        return _issue(CODE_INVALID_VALUE, "Durations look like 120ms", path)
    if kind is TokenKind.INTEGER and re.fullmatch(r"-?\d+", text) is None:
        return _issue(CODE_INVALID_VALUE, "Expected an integer", path)
    if kind is TokenKind.NUMBER and re.fullmatch(r"-?\d+(\.\d+)?", text) is None:
        return _issue(CODE_INVALID_VALUE, "Expected a number", path)
    if kind is TokenKind.DIMENSION and re.fullmatch(r"-?\d+(\.\d+)?(px|rem|em|%)", text) is None:
        return _issue(CODE_INVALID_VALUE, "Expected a CSS dimension", path)
    if any(char in text for char in ";{}<>\n\r"):
        return _issue(CODE_INVALID_VALUE, "Value contains unsafe CSS characters", path)
    return None


def validate_token(token: Token, path: str = "token") -> ValidationReport:
    """Validate one typed token."""
    report = ValidationReport()
    name_issue = validate_token_name(token.name, f"{path}.name")
    if name_issue:
        report.add(name_issue)
    value_issue = validate_token_value(token.value, token.kind, f"{path}.value")
    if value_issue:
        report.add(value_issue)
    expected_group = token_group_from_name(token.name)
    if expected_group is not None and expected_group is not token.group:
        report.add(
            _issue(
                CODE_TOKEN_GROUP,
                f"Token {token.name} belongs to {expected_group.value}, not {token.group.value}",
                f"{path}.group",
            )
        )
    expected_kind = token_kind_from_value(token.value)
    if expected_kind is TokenKind.COLOR and token.kind is not TokenKind.COLOR:
        report.add(
            _issue(
                CODE_TOKEN_KIND,
                f"Color value {token.value!r} declared as {token.kind.value}",
                f"{path}.kind",
            )
        )
    return report


def validate_token_payload(raw: object, path: str = "token") -> ValidationReport:
    """Validate a decoded token mapping."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Token must be a mapping", path)
    for key in sorted(str(key) for key in raw):
        if key not in {"name", "group", "kind", "value", "description"}:
            report.add(_issue(CODE_UNKNOWN_FIELD, f"Unknown token field: {key}", f"{path}.{key}"))
    for required in ("name", "group", "kind", "value"):
        if required not in raw:
            report.add(
                _issue(CODE_MISSING_FIELD, f"Missing field: {required}", f"{path}.{required}")
            )
    if report.errors:
        return report
    try:
        token = Token(
            name=str(raw["name"]),
            group=TokenGroup.parse(str(raw["group"])),
            kind=TokenKind.parse(str(raw["kind"])),
            value=str(raw["value"]),
            description=str(raw.get("description", "")),
        )
    except (KeyError, ValueError) as error:
        return report.error(CODE_INVALID_TOKEN, str(error), path)
    return validate_token(token, path)


def validate_token_map(
    raw: object,
    path: str = "tokens",
    *,
    require_specs: bool = False,
    allowed: Iterable[str] | None = None,
) -> ValidationReport:
    """Validate a token name/value mapping.

    When ``require_specs`` is set, every required token from
    :data:`DEFAULT_TOKEN_SPECS` must be present. ``allowed`` optionally
    restricts the accepted names.
    """
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Tokens must be a mapping", path)
    if len(raw) > MAX_TOKENS:
        report.add(_issue(CODE_INVALID_VALUE, f"At most {MAX_TOKENS} tokens", path))
    allowed_set = set(allowed) if allowed is not None else None
    for name in sorted(str(key) for key in raw):
        value = raw[name]
        name_issue = validate_token_name(name, f"{path}.{name}")
        if name_issue:
            report.add(name_issue)
            continue
        if allowed_set is not None and name not in allowed_set:
            report.add(_issue(CODE_UNKNOWN_TOKEN, f"Unknown token: {name}", f"{path}.{name}"))
            continue
        spec = _SPEC_INDEX.get(name)
        kind = spec.kind if spec else token_kind_from_value(str(value))
        value_issue = validate_token_value(value, kind, f"{path}.{name}")
        if value_issue:
            report.add(value_issue)
    if require_specs:
        for name in _REQUIRED_SPECS:
            if name not in raw:
                report.add(
                    _issue(CODE_MISSING_TOKEN, f"Missing required token: {name}", f"{path}.{name}")
                )
    return report


def validate_palette_payload(raw: object, path: str = "palette") -> ValidationReport:
    """Validate a decoded palette mapping."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Palette must be a mapping", path)
    for key in sorted(str(key) for key in raw):
        if key not in PALETTE_FIELDS:
            report.add(_issue(CODE_UNKNOWN_FIELD, f"Unknown palette field: {key}", f"{path}.{key}"))
    seed = raw.get("seed")
    if seed is None:
        report.add(_issue(CODE_MISSING_FIELD, "Missing field: seed", f"{path}.seed"))
    elif not is_hex_color(seed):
        report.add(_issue(CODE_INVALID_SEED, "Seed must be lowercase #rrggbb", f"{path}.seed"))
    mode = raw.get("mode")
    if mode is not None:
        try:
            ThemeMode.parse(str(mode))
        except ValueError as error:
            report.add(_issue(CODE_INVALID_MODE, str(error), f"{path}.mode"))
    colors = raw.get("colors")
    if colors is not None:
        if not isinstance(colors, Mapping):
            report.add(_issue(CODE_INVALID_TYPE, "colors must be a mapping", f"{path}.colors"))
        else:
            for role in sorted(str(key) for key in colors):
                try:
                    ColorRole.parse(role)
                except ValueError as error:
                    report.add(_issue(CODE_INVALID_COLOR, str(error), f"{path}.colors.{role}"))
                    continue
                if not is_hex_color(colors[role]):
                    report.add(
                        _issue(
                            CODE_INVALID_COLOR,
                            "Colors must be lowercase #rrggbb",
                            f"{path}.colors.{role}",
                        )
                    )
    return report


def validate_palette(palette: Palette) -> ValidationReport:
    """Validate that a palette defines every semantic role."""
    report = ValidationReport()
    for role in ColorRole:
        if not palette.has(role):
            report.add(
                _issue(
                    CODE_MISSING_TOKEN, f"Palette is missing role: {role.value}", role.token_name
                )
            )
    return report


def validate_mode(value: object, path: str = "mode") -> ValidationIssue | None:
    """Validate a theme mode value."""
    try:
        ThemeMode.parse(str(value))
    except ValueError as error:
        return _issue(CODE_INVALID_MODE, str(error), path)
    return None


def validate_density(value: object, path: str = "density") -> ValidationIssue | None:
    """Validate a density value."""
    try:
        Density.parse(str(value))
    except ValueError as error:
        return _issue(CODE_INVALID_DENSITY, str(error), path)
    return None


def validate_motion_policy(value: object, path: str = "motion") -> ValidationIssue | None:
    """Validate a motion policy value."""
    try:
        MotionPolicy.parse(str(value))
    except ValueError as error:
        return _issue(CODE_INVALID_MOTION, str(error), path)
    return None


def validate_transition_payload(raw: object, path: str = "transition") -> ValidationReport:
    """Validate a decoded transition mapping."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Transition must be a mapping", path)
    for key in sorted(str(key) for key in raw):
        if key not in TRANSITION_FIELDS:
            report.add(
                _issue(CODE_UNKNOWN_FIELD, f"Unknown transition field: {key}", f"{path}.{key}")
            )
    for required in ("name", "kind", "duration_ms", "easing"):
        if required not in raw:
            report.add(
                _issue(CODE_MISSING_FIELD, f"Missing field: {required}", f"{path}.{required}")
            )
    name_issue = _check_text(raw.get("name"), f"{path}.name", maximum=48)
    if name_issue:
        report.add(name_issue)
    try:
        MotionKind.parse(str(raw.get("kind")))
    except ValueError as error:
        report.add(_issue(CODE_INVALID_TRANSITION, str(error), f"{path}.kind"))
    try:
        Easing.parse(str(raw.get("easing")))
    except ValueError as error:
        report.add(_issue(CODE_INVALID_TRANSITION, str(error), f"{path}.easing"))
    duration = raw.get("duration_ms")
    if not isinstance(duration, int) or isinstance(duration, bool) or duration < 0:
        report.add(
            _issue(
                CODE_INVALID_TRANSITION,
                "duration_ms must be a non-negative integer",
                f"{path}.duration_ms",
            )
        )
    reduced = raw.get("reduced_duration_ms", 0)
    if not isinstance(reduced, int) or isinstance(reduced, bool) or reduced < 0:
        report.add(
            _issue(
                CODE_INVALID_TRANSITION,
                "reduced_duration_ms must be a non-negative integer",
                f"{path}.reduced_duration_ms",
            )
        )
    elif isinstance(duration, int) and not isinstance(duration, bool) and reduced > duration:
        report.add(
            _issue(
                CODE_INVALID_TRANSITION,
                "reduced_duration_ms cannot exceed duration_ms",
                f"{path}.reduced_duration_ms",
            )
        )
    return report


def transition_from_payload(raw: object) -> tuple[TransitionSpec | None, ValidationReport]:
    """Parse a transition mapping into a specification."""
    report = validate_transition_payload(raw)
    if not report.ok or not isinstance(raw, Mapping):
        return None, report
    try:
        spec = TransitionSpec(
            name=str(raw["name"]),
            kind=MotionKind.parse(str(raw["kind"])),
            duration_ms=int(raw["duration_ms"]),
            easing=Easing.parse(str(raw["easing"])),
            reduced_duration_ms=int(raw.get("reduced_duration_ms", 0)),
            reduced_easing=Easing.parse(str(raw.get("reduced_easing", "linear"))),
            description=str(raw.get("description", "")),
        )
    except (KeyError, ValueError) as error:
        return None, report.error(CODE_INVALID_TRANSITION, str(error), "transition")
    return spec, report


def _validate_common_fields(
    raw: Mapping[object, object],
    report: ValidationReport,
    *,
    path: str,
    fields: frozenset[str],
) -> None:
    """Check unknown and missing shared fields of a theme-like payload."""
    for key in sorted(str(key) for key in raw):
        if key not in fields:
            report.add(_issue(CODE_UNKNOWN_FIELD, f"Unknown field: {key}", f"{path}.{key}"))
    for required in ("id", "name", "mode", "seed", "tokens"):
        if required not in raw:
            report.add(
                _issue(CODE_MISSING_FIELD, f"Missing field: {required}", f"{path}.{required}")
            )


def validate_manifest_payload(raw: object, path: str = "manifest") -> ValidationReport:
    """Validate a decoded theme manifest mapping."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Manifest must be a mapping", path)
    _validate_common_fields(raw, report, path=path, fields=MANIFEST_FIELDS)
    schema = raw.get("schema", MANIFEST_SCHEMA)
    if schema != MANIFEST_SCHEMA:
        report.add(
            _issue(
                CODE_UNSUPPORTED_SCHEMA, f"Unsupported manifest schema: {schema}", f"{path}.schema"
            )
        )
    identifier = raw.get("id")
    if identifier is not None:
        if not isinstance(identifier, str) or _THEME_ID.match(identifier) is None:
            report.add(
                _issue(
                    CODE_INVALID_VALUE,
                    "Theme ids are lowercase slugs such as theme-dark-3366ff",
                    f"{path}.id",
                )
            )
        elif len(identifier) > MAX_THEME_ID_LENGTH:
            report.add(_issue(CODE_TOO_LONG, "Theme id is too long", f"{path}.id"))
    name_issue = _check_text(raw.get("name"), f"{path}.name", maximum=MAX_THEME_NAME_LENGTH)
    if name_issue and "name" in raw:
        report.add(name_issue)
    mode_issue = validate_mode(raw.get("mode", ""), f"{path}.mode") if "mode" in raw else None
    if mode_issue:
        report.add(mode_issue)
    seed = raw.get("seed")
    if seed is not None and not is_hex_color(seed):
        report.add(_issue(CODE_INVALID_SEED, "Seed must be lowercase #rrggbb", f"{path}.seed"))
    if "density" in raw:
        density_issue = validate_density(raw["density"], f"{path}.density")
        if density_issue:
            report.add(density_issue)
    if "motion" in raw:
        motion_issue = validate_motion_policy(raw["motion"], f"{path}.motion")
        if motion_issue:
            report.add(motion_issue)
    if "description" in raw and not isinstance(raw["description"], str):
        report.add(_issue(CODE_INVALID_TYPE, "description must be a string", f"{path}.description"))
    if "tokens" in raw:
        report.merge(validate_token_map(raw["tokens"], f"{path}.tokens"))
    checksum = raw.get("checksum")
    if checksum is not None and not isinstance(checksum, str):
        report.add(_issue(CODE_INVALID_TYPE, "checksum must be a string", f"{path}.checksum"))
    return report


def manifest_from_payload(raw: object) -> tuple[ThemeManifest | None, ValidationReport]:
    """Parse a manifest mapping into a :class:`ThemeManifest`."""
    report = validate_manifest_payload(raw)
    if not report.ok or not isinstance(raw, Mapping):
        return None, report
    try:
        manifest = ThemeManifest(
            theme_id=str(raw["id"]),
            name=str(raw["name"]),
            mode=ThemeMode.parse(str(raw["mode"])),
            seed=str(raw["seed"]),
            tokens={str(key): str(value) for key, value in dict(raw["tokens"]).items()},
            density=Density.parse(str(raw.get("density", "comfortable"))),
            motion=MotionPolicy.parse(str(raw.get("motion", "full"))),
            description=str(raw.get("description", "")),
            schema=str(raw.get("schema", MANIFEST_SCHEMA)),
        )
    except (KeyError, ValueError) as error:
        return None, report.error(CODE_INVALID_MANIFEST, str(error), "manifest")
    return manifest, report


def validate_theme_payload(raw: object, path: str = "theme") -> ValidationReport:
    """Validate a decoded theme mapping."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Theme must be a mapping", path)
    _validate_common_fields(raw, report, path=path, fields=THEME_FIELDS)
    identifier = raw.get("id")
    if identifier is not None and (
        not isinstance(identifier, str) or _THEME_ID.match(identifier) is None
    ):
        report.add(
            _issue(
                CODE_INVALID_VALUE,
                "Theme ids are lowercase slugs such as theme-dark-3366ff",
                f"{path}.id",
            )
        )
    name_issue = _check_text(raw.get("name"), f"{path}.name", maximum=MAX_THEME_NAME_LENGTH)
    if name_issue and "name" in raw:
        report.add(name_issue)
    if "mode" in raw:
        mode_issue = validate_mode(raw["mode"], f"{path}.mode")
        if mode_issue:
            report.add(mode_issue)
    seed = raw.get("seed")
    if seed is not None and not is_hex_color(seed):
        report.add(_issue(CODE_INVALID_SEED, "Seed must be lowercase #rrggbb", f"{path}.seed"))
    if "density" in raw:
        density_issue = validate_density(raw["density"], f"{path}.density")
        if density_issue:
            report.add(density_issue)
    if "motion" in raw:
        motion_issue = validate_motion_policy(raw["motion"], f"{path}.motion")
        if motion_issue:
            report.add(motion_issue)
    version = raw.get("version", 1)
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        report.add(
            _issue(CODE_INVALID_VALUE, "version must be a positive integer", f"{path}.version")
        )
    if "builtin" in raw and not isinstance(raw["builtin"], bool):
        report.add(_issue(CODE_INVALID_TYPE, "builtin must be a boolean", f"{path}.builtin"))
    if "tokens" in raw:
        report.merge(validate_token_map(raw["tokens"], f"{path}.tokens"))
    return report


def theme_from_payload(raw: object) -> tuple[ThemeSpec | None, ValidationReport]:
    """Parse a theme mapping into a :class:`ThemeSpec`."""
    report = validate_theme_payload(raw)
    if not report.ok or not isinstance(raw, Mapping):
        return None, report
    try:
        token_values = {str(key): str(value) for key, value in dict(raw["tokens"]).items()}
        tokens = TokenSet.from_values(token_values, specs=DEFAULT_TOKEN_SPECS)
        theme = ThemeSpec(
            theme_id=str(raw["id"]),
            name=str(raw["name"]),
            mode=ThemeMode.parse(str(raw["mode"])),
            seed=str(raw["seed"]),
            tokens=tokens,
            density=Density.parse(str(raw.get("density", "comfortable"))),
            motion=MotionPolicy.parse(str(raw.get("motion", "full"))),
            version=int(raw.get("version", 1)),
            description=str(raw.get("description", "")),
            builtin=bool(raw.get("builtin", False)),
        )
    except (KeyError, ValueError) as error:
        return None, report.error(CODE_INVALID_VALUE, str(error), "theme")
    return theme, report


def validate_theme_spec(theme: ThemeSpec) -> ValidationReport:
    """Validate a materialized theme against the token vocabulary."""
    report = ValidationReport()
    for token in theme.tokens:
        report.merge(validate_token(token, f"theme.tokens.{token.name}"))
    for spec in DEFAULT_TOKEN_SPECS:
        if spec.required and theme.tokens.get(spec.name) is None:
            report.add(
                _issue(
                    CODE_MISSING_TOKEN,
                    f"Missing required token: {spec.name}",
                    f"theme.tokens.{spec.name}",
                )
            )
    for role in ColorRole:
        if theme.tokens.get(role.token_name) is None:
            report.add(
                _issue(
                    CODE_MISSING_TOKEN,
                    f"Missing color role: {role.value}",
                    f"theme.tokens.{role.token_name}",
                )
            )
    return report


def contrast_issues(samples: Iterable[object]) -> ValidationReport:
    """Convert failed contrast samples into validation issues."""
    report = ValidationReport()
    for sample in samples:
        pair = getattr(sample, "pair", "")
        ratio = float(getattr(sample, "ratio", 0.0))
        required = float(getattr(sample, "required", 0.0))
        passed = bool(getattr(sample, "passed", False))
        if not passed:
            report.add(
                _issue(
                    CODE_CONTRAST,
                    f"{pair or 'pair'} measures {ratio:.2f}:1, needs {required:.1f}:1",
                    f"contrast.{pair or 'pair'}",
                )
            )
    return report


def finite_number(value: object) -> bool:
    """Return whether a value is a finite number (not a boolean)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value))


__all__: tuple[str, ...] = (
    "CODE_CONTRAST",
    "CODE_DUPLICATE",
    "CODE_INVALID_COLOR",
    "CODE_INVALID_DENSITY",
    "CODE_INVALID_MANIFEST",
    "CODE_INVALID_MODE",
    "CODE_INVALID_MOTION",
    "CODE_INVALID_SEED",
    "CODE_INVALID_TOKEN",
    "CODE_INVALID_TRANSITION",
    "CODE_MISSING_TOKEN",
    "CODE_TOKEN_GROUP",
    "CODE_TOKEN_KIND",
    "CODE_UNKNOWN_TOKEN",
    "CODE_UNSUPPORTED_SCHEMA",
    "MANIFEST_FIELDS",
    "PALETTE_FIELDS",
    "THEME_FIELDS",
    "TRANSITION_FIELDS",
    "contrast_issues",
    "finite_number",
    "manifest_from_payload",
    "theme_from_payload",
    "transition_from_payload",
    "validate_density",
    "validate_manifest_payload",
    "validate_mode",
    "validate_motion_policy",
    "validate_palette",
    "validate_palette_payload",
    "validate_theme_payload",
    "validate_theme_spec",
    "validate_token",
    "validate_token_map",
    "validate_token_name",
    "validate_token_payload",
    "validate_token_value",
)
