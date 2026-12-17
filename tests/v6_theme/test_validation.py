"""Tests for structured theme validation."""

from __future__ import annotations

import math

import pytest

from redscribe.v6.theme.palette import audit_palette, derive_palette
from redscribe.v6.theme.service import build_theme
from redscribe.v6.theme.types import (
    DEFAULT_TOKEN_SPECS,
    ColorRole,
    ThemeMode,
    Token,
    TokenGroup,
    TokenKind,
    base_token_values,
)
from redscribe.v6.theme.validation import (
    CODE_INVALID_COLOR,
    CODE_INVALID_DENSITY,
    CODE_INVALID_MANIFEST,
    CODE_INVALID_MODE,
    CODE_INVALID_MOTION,
    CODE_INVALID_TOKEN,
    CODE_MISSING_TOKEN,
    CODE_TOKEN_GROUP,
    CODE_UNKNOWN_FIELD,
    CODE_UNKNOWN_TOKEN,
    CODE_UNSUPPORTED_SCHEMA,
    contrast_issues,
    finite_number,
    manifest_from_payload,
    theme_from_payload,
    transition_from_payload,
    validate_density,
    validate_manifest_payload,
    validate_mode,
    validate_motion_policy,
    validate_palette,
    validate_palette_payload,
    validate_theme_payload,
    validate_theme_spec,
    validate_token,
    validate_token_map,
    validate_token_name,
    validate_token_payload,
    validate_token_value,
    validate_transition_payload,
)


def full_token_map() -> dict[str, str]:
    values = base_token_values()
    palette = derive_palette("#3366ff", ThemeMode.DARK)
    for role in ColorRole:
        values[role.token_name] = palette.color(role)
    return values


def theme_payload() -> dict[str, object]:
    return {
        "id": "theme-dark-3366ff",
        "name": "Payload Theme",
        "mode": "dark",
        "seed": "#3366ff",
        "density": "comfortable",
        "motion": "full",
        "version": 1,
        "tokens": full_token_map(),
    }


def manifest_payload() -> dict[str, object]:
    return {
        "schema": "redscribe.theme/1",
        "id": "theme-dark-3366ff",
        "name": "Manifest Theme",
        "mode": "dark",
        "seed": "#3366ff",
        "density": "compact",
        "motion": "subtle",
        "tokens": full_token_map(),
    }


class TestTokenValidation:
    @pytest.mark.parametrize(
        "name",
        ["color.text", "spacing.4", "motion.duration.fast", "typography.size.2xl", "z.modal"],
    )
    def test_good_names(self, name: str) -> None:
        assert validate_token_name(name) is None

    @pytest.mark.parametrize(
        "name",
        ["", "Color.Text", "color", "color..text", ".color", "color.text!", "1color.text"],
    )
    def test_bad_names(self, name: str) -> None:
        issue = validate_token_name(name)
        assert issue is not None
        assert issue.code in {CODE_INVALID_TOKEN, "invalid_value"}

    def test_name_type(self) -> None:
        issue = validate_token_name(12)
        assert issue is not None
        assert issue.code == "invalid_type"

    def test_name_too_long(self) -> None:
        issue = validate_token_name("a." + "b" * 200)
        assert issue is not None
        assert issue.code == "too_long"

    @pytest.mark.parametrize(
        ("value", "kind"),
        [
            ("#aabbcc", TokenKind.COLOR),
            ("120ms", TokenKind.DURATION),
            ("12px", TokenKind.DIMENSION),
            ("4", TokenKind.INTEGER),
            ("1.5", TokenKind.NUMBER),
            ("cubic-bezier(0,0,1,1)", TokenKind.EASING),
            ("system-ui, sans-serif", TokenKind.FONT_FAMILY),
        ],
    )
    def test_good_values(self, value: str, kind: TokenKind) -> None:
        assert validate_token_value(value, kind) is None

    def test_bad_values(self) -> None:
        assert validate_token_value("red", TokenKind.COLOR) is not None
        assert validate_token_value("fast", TokenKind.DURATION) is not None
        assert validate_token_value("4.2", TokenKind.INTEGER) is not None
        assert validate_token_value("many", TokenKind.NUMBER) is not None
        assert validate_token_value("12", TokenKind.DIMENSION) is not None
        assert validate_token_value("", TokenKind.COLOR) is not None
        assert validate_token_value(4, TokenKind.INTEGER) is not None
        unsafe = validate_token_value("red; }", TokenKind.FONT_FAMILY)
        assert unsafe is not None

    def test_color_must_be_lowercase(self) -> None:
        issue = validate_token_value("#AABBCC", TokenKind.COLOR)
        assert issue is not None
        assert issue.code == CODE_INVALID_COLOR

    def test_token(self) -> None:
        good = Token(
            name="spacing.4", group=TokenGroup.SPACING, kind=TokenKind.DIMENSION, value="16px"
        )
        assert validate_token(good).ok
        wrong_group = Token(
            name="spacing.4", group=TokenGroup.COLOR, kind=TokenKind.DIMENSION, value="16px"
        )
        report = validate_token(wrong_group)
        assert any(issue.code == CODE_TOKEN_GROUP for issue in report.issues)
        wrong_kind = Token(
            name="spacing.4", group=TokenGroup.SPACING, kind=TokenKind.COLOR, value="16px"
        )
        assert not validate_token(wrong_kind).ok

    def test_token_payload(self) -> None:
        payload = {
            "name": "color.text",
            "group": "color",
            "kind": "color",
            "value": "#aabbcc",
            "description": "Ink",
        }
        assert validate_token_payload(payload).ok
        extra = {**payload, "bogus": 1}
        assert any(
            issue.code == CODE_UNKNOWN_FIELD for issue in validate_token_payload(extra).issues
        )
        missing = {"name": "color.text"}
        codes = {issue.code for issue in validate_token_payload(missing).issues}
        assert "missing_field" in codes
        invalid = {**payload, "group": "nope"}
        assert not validate_token_payload(invalid).ok
        assert not validate_token_payload("nope").ok


class TestTokenMapValidation:
    def test_ok(self) -> None:
        assert validate_token_map({"spacing.1": "4px", "custom.thing": "1px"}).ok

    def test_non_mapping(self) -> None:
        assert not validate_token_map([]).ok

    def test_bad_entry(self) -> None:
        report = validate_token_map({"Bad Name": "4px"})
        assert not report.ok

    def test_allowed(self) -> None:
        report = validate_token_map({"spacing.1": "4px", "other.x": "1px"}, allowed={"spacing.1"})
        assert any(issue.code == CODE_UNKNOWN_TOKEN for issue in report.issues)

    def test_require_specs(self) -> None:
        report = validate_token_map({"spacing.1": "4px"}, require_specs=True)
        missing = [issue for issue in report.issues if issue.code == CODE_MISSING_TOKEN]
        assert len(missing) == len(DEFAULT_TOKEN_SPECS) - 1


class TestPaletteValidation:
    def test_payload(self) -> None:
        palette = derive_palette("#3366ff", ThemeMode.DARK)
        payload = palette.as_dict()
        assert validate_palette_payload(payload).ok
        assert not validate_palette_payload({**payload, "seed": "blue"}).ok
        assert not validate_palette_payload({**payload, "mode": "sepia"}).ok
        assert not validate_palette_payload({**payload, "extra": 1}).ok
        assert not validate_palette_payload("nope").ok
        colors = dict(payload["colors"])  # type: ignore[arg-type]
        colors["nope"] = "#ffffff"
        assert not validate_palette_payload({**payload, "colors": colors}).ok
        colors = {"text": "not-a-color"}
        report = validate_palette_payload({**payload, "colors": colors})
        assert any(issue.code == CODE_INVALID_COLOR for issue in report.issues)
        assert not validate_palette_payload({**payload, "colors": []}).ok

    def test_missing_roles(self) -> None:
        palette = derive_palette("#3366ff", ThemeMode.DARK)
        trimmed = palette.__class__(
            seed=palette.seed,
            mode=palette.mode,
            swatches=tuple(
                swatch for swatch in palette.swatches if swatch.role is not ColorRole.FOCUS
            ),
        )
        report = validate_palette(trimmed)
        assert any(issue.code == CODE_MISSING_TOKEN for issue in report.issues)
        assert validate_palette(palette).ok


class TestEnumValidation:
    def test_mode(self) -> None:
        assert validate_mode("dark") is None
        issue = validate_mode("sepia")
        assert issue is not None
        assert issue.code == CODE_INVALID_MODE

    def test_density(self) -> None:
        assert validate_density("compact") is None
        issue = validate_density("tiny")
        assert issue is not None
        assert issue.code == CODE_INVALID_DENSITY

    def test_motion(self) -> None:
        assert validate_motion_policy("off") is None
        issue = validate_motion_policy("hyper")
        assert issue is not None
        assert issue.code == CODE_INVALID_MOTION


class TestTransitionValidation:
    def test_payload(self) -> None:
        payload = {
            "name": "fade-in",
            "kind": "enter",
            "duration_ms": 180,
            "easing": "standard",
            "reduced_duration_ms": 0,
        }
        assert validate_transition_payload(payload).ok
        assert not validate_transition_payload({}).ok
        assert not validate_transition_payload("nope").ok
        assert not validate_transition_payload(
            {**payload, "duration_ms": -1, "kind": "nope", "easing": "nope", "extra": 1}
        ).ok
        assert not validate_transition_payload({**payload, "duration_ms": "fast"}).ok
        assert not validate_transition_payload({**payload, "reduced_duration_ms": 999}).ok

    def test_parse(self) -> None:
        payload = {
            "name": "custom",
            "kind": "layout",
            "duration_ms": 100,
            "easing": "linear",
            "reduced_duration_ms": 40,
            "reduced_easing": "linear",
            "description": "custom",
        }
        spec, report = transition_from_payload(payload)
        assert report.ok
        assert spec is not None
        assert spec.reduced_duration_ms == 40
        parsed, report = transition_from_payload({"name": "x"})
        assert parsed is None
        assert not report.ok


class TestThemePayloadValidation:
    def test_theme(self) -> None:
        payload = theme_payload()
        assert validate_theme_payload(payload).ok
        theme, report = theme_from_payload(payload)
        assert report.ok
        assert theme is not None
        assert theme.theme_id == "theme-dark-3366ff"
        assert theme.token_value("spacing.4") == "16px"

    def test_theme_rejections(self) -> None:
        payload = theme_payload()
        assert not validate_theme_payload("nope").ok
        for key, bad in (
            ("id", "Bad Id"),
            ("name", ""),
            ("mode", "sepia"),
            ("seed", "blue"),
            ("density", "tiny"),
            ("motion", "hyper"),
            ("version", 0),
            ("builtin", "yes"),
            ("extra", 1),
        ):
            assert not validate_theme_payload({**payload, key: bad}).ok, key
        missing = {key: value for key, value in payload.items() if key != "tokens"}
        codes = {issue.code for issue in validate_theme_payload(missing).issues}
        assert "missing_field" in codes

    def test_theme_parse_failure(self) -> None:
        theme, report = theme_from_payload({**theme_payload(), "tokens": {"nonsense": "1px"}})
        assert theme is None
        assert not report.ok

    def test_manifest(self) -> None:
        payload = manifest_payload()
        assert validate_manifest_payload(payload).ok
        manifest, report = manifest_from_payload(payload)
        assert report.ok
        assert manifest is not None
        assert manifest.density.value == "compact"
        assert not validate_manifest_payload("nope").ok
        assert not validate_manifest_payload({**payload, "schema": "other/1"}).ok
        assert not validate_manifest_payload({**payload, "checksum": 4}).ok
        assert not validate_manifest_payload({**payload, "description": 4}).ok
        schema_issue = validate_manifest_payload({**payload, "schema": "other/1"}).first()
        assert schema_issue is not None
        assert schema_issue.code == CODE_UNSUPPORTED_SCHEMA
        manifest, report = manifest_from_payload({**payload, "tokens": []})
        assert manifest is None
        assert not report.ok
        manifest, report = manifest_from_payload({**payload, "id": "Bad Id"})
        assert manifest is None
        assert report.first() is not None

    def test_manifest_default_schema(self) -> None:
        payload = manifest_payload()
        del payload["schema"]
        assert validate_manifest_payload(payload).ok

    def test_manifest_parse_error(self) -> None:
        manifest, report = manifest_from_payload({**manifest_payload(), "mode": "sepia"})
        assert manifest is None
        assert not report.ok

    def test_theme_spec(self) -> None:
        theme = build_theme("theme-dark-3366ff", "Spec", "#3366ff", ThemeMode.DARK)
        assert validate_theme_spec(theme).ok
        trimmed = theme.with_tokens(
            theme.tokens.__class__.of(
                token for token in theme.tokens if token.name != "color.focus"
            )
        )
        report = validate_theme_spec(trimmed)
        codes = {issue.code for issue in report.issues}
        assert CODE_MISSING_TOKEN in codes
        assert any("color.focus" in str(issue.path) for issue in report.issues)


class TestHelpers:
    def test_contrast_issues(self) -> None:
        report = audit_palette(derive_palette("#3366ff", ThemeMode.LIGHT))
        assert contrast_issues(report.samples).ok
        from redscribe.v6.theme.types import ContrastSample, WcagLevel

        failing = ContrastSample(
            foreground="#777777",
            background="#888888",
            ratio=1.1,
            level=WcagLevel.FAIL,
            required=4.5,
            pair="muted",
        )
        issues = contrast_issues([failing])
        assert not issues.ok
        assert issues.first() is not None
        assert issues.first().code == "contrast_failure"

    def test_finite_number(self) -> None:
        assert finite_number(1)
        assert finite_number(1.5)
        assert not finite_number(math.inf)
        assert not finite_number(math.nan)
        assert not finite_number(True)
        assert not finite_number("1")


def test_invalid_manifest_code_is_exported() -> None:
    assert CODE_INVALID_MANIFEST == "invalid_manifest"
