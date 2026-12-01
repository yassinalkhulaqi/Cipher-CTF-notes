"""Tests for palette math and token derivation."""

from __future__ import annotations

import pytest

from redscribe.v5.kernel.theme import (
    PALETTES,
    ContrastLevel,
    build_token_set,
    contrast_ratio,
    contrast_report,
    css_variables,
    darken,
    derive_palette,
    format_hex,
    lighten,
    mix,
    parse_hex,
    relative_luminance,
    token_group,
    token_map,
    wcag_level,
)
from redscribe.v5.kernel.types import (
    Density,
    Direction,
    MotionPolicy,
    ThemeName,
    ThemePreference,
    TokenGroup,
)


def test_parse_hex_accepts_short_and_long_forms() -> None:
    assert parse_hex("#abc") == (170, 187, 204)
    assert parse_hex("AABBCC") == (170, 187, 204)
    assert format_hex((170, 187, 204)) == "#aabbcc"
    with pytest.raises(ValueError, match="invalid hex color"):
        parse_hex("#12")
    with pytest.raises(ValueError, match="invalid hex color"):
        parse_hex("#gggggg")


def test_mix_lighten_and_darken_are_bounded() -> None:
    assert mix("#000000", "#ffffff", 0.0) == "#000000"
    assert mix("#000000", "#ffffff", 1.0) == "#ffffff"
    assert mix("#000000", "#ffffff", 2.0) == "#ffffff"
    assert mix("#ffffff", "#000000", -1.0) == "#ffffff"
    assert lighten("#808080", 0.5) == "#c0c0c0"
    assert darken("#808080", 0.5) == "#404040"


def test_relative_luminance_ordering() -> None:
    black = relative_luminance("#000000")
    gray = relative_luminance("#808080")
    white = relative_luminance("#ffffff")
    assert black < gray < white
    assert black == pytest.approx(0.0)
    assert white == pytest.approx(1.0)


def test_contrast_ratio_is_symmetric_and_bounded() -> None:
    ratio = contrast_ratio("#000000", "#ffffff")
    assert ratio == pytest.approx(21.0)
    assert contrast_ratio("#ffffff", "#000000") == pytest.approx(ratio)
    assert contrast_ratio("#777777", "#777777") == pytest.approx(1.0)


def test_wcag_levels() -> None:
    assert wcag_level(7.0) is ContrastLevel.AAA
    assert wcag_level(4.5) is ContrastLevel.AA
    assert wcag_level(3.5) is ContrastLevel.AA_LARGE
    assert wcag_level(2.0) is ContrastLevel.FAIL
    assert wcag_level(4.5, large=True) is ContrastLevel.AAA


def test_all_palettes_have_complete_semantic_roles() -> None:
    assert set(PALETTES) == set(ThemeName)
    for palette in PALETTES.values():
        assert palette.bg.startswith("#")
        assert palette.focus.startswith("#")
        assert len(palette.token_definitions()) == 19
        assert all(token.group is TokenGroup.COLOR for token in palette.token_definitions())


def test_high_contrast_palette_uses_extreme_text() -> None:
    light = derive_palette(ThemeName.LIGHT)
    boosted = derive_palette(ThemeName.LIGHT, high_contrast=True)
    assert boosted.text == "#000000"
    assert boosted.border == light.border_strong
    assert boosted.accent != light.accent
    dark_boosted = derive_palette(ThemeName.GRAPHITE, high_contrast=True)
    assert dark_boosted.text == "#ffffff"


def test_token_set_is_sorted_and_complete() -> None:
    preferences = ThemePreference()
    tokens = build_token_set(preferences)
    names = [token.name for token in tokens]
    assert names == sorted(names)
    assert len(names) == len(set(names))
    assert "--v5-color-accent" in token_map(preferences)
    assert "--v5-layout-row-h" in token_map(preferences)
    assert "--v5-duration-fast" in token_map(preferences)
    assert "--v5-space-16" in token_map(preferences)
    assert "--v5-text-3xl" in token_map(preferences)


def test_density_and_motion_drive_token_values() -> None:
    compact = token_map(ThemePreference(density=Density.COMPACT, motion=MotionPolicy.OFF))
    comfortable = token_map(ThemePreference(density=Density.COMFORTABLE, motion=MotionPolicy.FULL))
    assert compact["--v5-layout-row-h"] == "26px"
    assert comfortable["--v5-layout-row-h"] == "44px"
    assert compact["--v5-duration-medium"] == "0ms"
    assert comfortable["--v5-duration-medium"] == "220ms"


def test_scale_and_direction_do_not_break_tokens() -> None:
    preferences = ThemePreference(
        scale=1.5,
        direction=Direction.RTL,
        high_contrast=True,
        theme=ThemeName.OCEAN,
    )
    values = token_map(preferences)
    assert values["--v5-layout-header-h"] == "72px"
    assert values["--v5-layout-sidebar-w"] == "396px"
    assert values["--v5-color-text"] == "#ffffff"


def test_css_variables_render_a_declaration_block() -> None:
    css = css_variables(ThemePreference(), selector="html[data-v5-theme]")
    assert css.startswith("html[data-v5-theme]")
    assert "--v5-color-bg: #f5f3ee;" in css
    assert css.rstrip().endswith("}")
    assert css.count(":") >= 60


def test_contrast_report_returns_levels_for_every_pair() -> None:
    for theme in ThemeName:
        report = contrast_report(ThemePreference(theme=theme, high_contrast=True))
        assert len(report) == 6
        for label, ratio, level in report:
            assert label
            assert 1.0 <= ratio <= 21.0
            assert isinstance(level, ContrastLevel)
    assert contrast_report(ThemePreference(high_contrast=True))[0][2] is ContrastLevel.AAA


def test_token_group_mapping() -> None:
    assert token_group("color-bg") is TokenGroup.COLOR
    assert token_group("text-xl") is TokenGroup.TYPE
    assert token_group("font-mono") is TokenGroup.TYPE
    assert token_group("shadow-md") is TokenGroup.ELEVATION
    assert token_group("duration-fast") is TokenGroup.MOTION
    assert token_group("layout-row-h") is TokenGroup.LAYOUT
    assert token_group("unknown-thing") is None
