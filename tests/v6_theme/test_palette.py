"""Tests for palette derivation and WCAG contrast math."""

from __future__ import annotations

import math

import pytest

from redscribe.v6.theme.palette import (
    DEFAULT_CONTRAST_PAIRS,
    PaletteError,
    audit_pair,
    audit_palette,
    best_foreground,
    composite,
    contrast_ratio,
    dark_palette,
    derive_palette,
    describe_ratio,
    failing_samples,
    hex_to_hsl,
    hex_to_rgb,
    hsl_to_hex,
    hsl_to_rgb,
    light_palette,
    linearize,
    mix,
    palette_matrix,
    relative_luminance,
    rgb_to_hex,
    rgb_to_hsl,
    shift_hsl,
    worst_sample,
)
from redscribe.v6.theme.types import ColorRole, ThemeMode, WcagLevel


class TestColorConversion:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("#000000", (0, 0, 0)),
            ("#ffffff", (255, 255, 255)),
            ("#ff0000", (255, 0, 0)),
            ("#123456", (18, 52, 86)),
        ],
    )
    def test_hex_to_rgb(self, value: str, expected: tuple[int, int, int]) -> None:
        assert hex_to_rgb(value) == expected

    def test_hex_to_rgb_rejects(self) -> None:
        with pytest.raises(PaletteError, match="Invalid hex color"):
            hex_to_rgb("#zzzzzz")

    def test_rgb_to_hex(self) -> None:
        assert rgb_to_hex((0, 0, 0)) == "#000000"
        assert rgb_to_hex((255, 255, 255)) == "#ffffff"
        assert rgb_to_hex((300, -10, 128)) == "#ff0080"
        with pytest.raises(PaletteError, match="three color channels"):
            rgb_to_hex((1, 2))
        with pytest.raises(PaletteError, match="finite"):
            rgb_to_hex((1, math.inf, 2))

    def test_hsl_roundtrip(self) -> None:
        for color in ("#3366ff", "#ff8800", "#2e7d32", "#101014", "#f2f4f8"):
            hue, saturation, lightness = hex_to_hsl(color)
            assert 0.0 <= hue < 360.0
            assert 0.0 <= saturation <= 1.0
            assert 0.0 <= lightness <= 1.0
            assert hsl_to_hex((hue, saturation, lightness)) == color

    def test_primaries(self) -> None:
        assert hsl_to_hex((0, 1, 0.5)) == "#ff0000"
        assert hsl_to_hex((120, 1, 0.5)) == "#00ff00"
        assert hsl_to_hex((240, 1, 0.5)) == "#0000ff"
        assert rgb_to_hsl((255, 0, 0))[0] == pytest.approx(0.0)

    def test_hsl_rejects_non_finite(self) -> None:
        with pytest.raises(PaletteError, match="finite"):
            hsl_to_rgb((math.nan, 0.5, 0.5))

    def test_shift_hsl(self) -> None:
        shifted = shift_hsl("#808080", hue_delta=120, saturation=0.5, lightness=0.4)
        assert shifted != "#808080"
        _hue, saturation, lightness = hex_to_hsl(shifted)
        assert saturation == pytest.approx(0.5, abs=0.01)
        assert lightness == pytest.approx(0.4, abs=0.01)


class TestContrastMath:
    def test_luminance_extremes(self) -> None:
        assert relative_luminance("#000000") == pytest.approx(0.0)
        assert relative_luminance("#ffffff") == pytest.approx(1.0)
        assert linearize(-5) == 0.0
        assert linearize(300) == 1.0
        with pytest.raises(PaletteError, match="finite"):
            linearize(math.nan)

    def test_ratio(self) -> None:
        assert contrast_ratio("#000000", "#ffffff") == pytest.approx(21.0)
        assert contrast_ratio("#ffffff", "#ffffff") == pytest.approx(1.0)
        assert contrast_ratio("#777777", "#777777") == pytest.approx(1.0)
        # Symmetric.
        assert contrast_ratio("#123456", "#abcdef") == pytest.approx(
            contrast_ratio("#abcdef", "#123456")
        )

    def test_best_foreground(self) -> None:
        assert best_foreground("#101010") == "#ffffff"
        assert best_foreground("#fafafa") == "#000000"
        assert best_foreground("#777777", ("#aaaaaa", "#222222")) == "#222222"

    def test_audit_pair(self) -> None:
        sample = audit_pair("#000000", "#ffffff", pair="ink on paper")
        assert sample.level is WcagLevel.AAA
        assert sample.passed
        assert sample.required == 4.5
        large = audit_pair("#777777", "#ffffff", large_text=True)
        assert large.required == 3.0
        strict = audit_pair("#777777", "#ffffff", minimum=WcagLevel.AAA)
        assert strict.required == 7.0
        assert not strict.passed

    def test_describe_ratio(self) -> None:
        assert describe_ratio(21.0) == "21.00:1 (AAA)"
        assert describe_ratio(1.2) == "1.20:1 (Fail)"

    def test_composite(self) -> None:
        assert composite("#ffffff", "#000000", 0.5) == "#808080"
        assert composite("#ffffff", "#000000", 0.0) == "#000000"
        assert composite("#ffffff", "#000000", 1.0) == "#ffffff"
        with pytest.raises(PaletteError, match="finite"):
            composite("#ffffff", "#000000", math.inf)

    def test_mix(self) -> None:
        assert mix("#000000", "#ffffff", 0.5) == "#808080"
        assert mix("#000000", "#ffffff", -1.0) == "#000000"
        assert mix("#000000", "#ffffff", 2.0) == "#ffffff"
        with pytest.raises(PaletteError, match="finite"):
            mix("#000000", "#ffffff", math.nan)


class TestPaletteDerivation:
    def test_covers_every_role(self) -> None:
        for mode in (ThemeMode.LIGHT, ThemeMode.DARK):
            palette = derive_palette("#3366ff", mode)
            assert set(palette.roles()) == set(ColorRole)
            assert palette.mode is mode
            assert palette.seed == "#3366ff"

    def test_deterministic(self) -> None:
        first = derive_palette("#3366ff", ThemeMode.DARK)
        second = derive_palette("#3366ff", ThemeMode.DARK)
        assert first.as_dict() == second.as_dict()

    def test_seed_changes_hue(self) -> None:
        blue = derive_palette("#3366ff", ThemeMode.DARK)
        orange = derive_palette("#ff8800", ThemeMode.DARK)
        assert blue.color(ColorRole.PRIMARY) != orange.color(ColorRole.PRIMARY)

    def test_modes_differ(self) -> None:
        light = light_palette("#3366ff")
        dark = dark_palette("#3366ff")
        assert light.mode is ThemeMode.LIGHT
        assert dark.mode is ThemeMode.DARK
        assert light.color(ColorRole.BACKGROUND) != dark.color(ColorRole.BACKGROUND)
        assert light.color(ColorRole.TEXT) != dark.color(ColorRole.TEXT)
        assert palette_matrix("#3366ff") == (light, dark)

    def test_primary_contrast_is_measured(self) -> None:
        for seed in ("#3366ff", "#ffdd00", "#111111", "#eeeeee"):
            palette = derive_palette(seed, ThemeMode.LIGHT)
            ratio = contrast_ratio(
                palette.color(ColorRole.PRIMARY_CONTRAST),
                palette.color(ColorRole.PRIMARY),
            )
            assert ratio >= 4.5

    @pytest.mark.parametrize("seed", ["#2563eb", "#ff8800", "#000000", "#ffffff", "#2e7d32"])
    @pytest.mark.parametrize("mode", [ThemeMode.LIGHT, ThemeMode.DARK])
    def test_default_pairs_pass(self, seed: str, mode: ThemeMode) -> None:
        report = audit_palette(derive_palette(seed, mode))
        assert len(report.samples) == len(DEFAULT_CONTRAST_PAIRS)
        assert report.passed, [sample.pair for sample in report.failures]
        assert report.worst is not None

    def test_audit_skips_missing_roles(self) -> None:
        palette = light_palette("#3366ff")
        trimmed = palette.__class__(
            seed=palette.seed,
            mode=palette.mode,
            swatches=tuple(
                swatch
                for swatch in palette.swatches
                if swatch.role not in {ColorRole.FOCUS, ColorRole.BORDER_STRONG}
            ),
        )
        report = audit_palette(trimmed)
        assert len(report.samples) == len(DEFAULT_CONTRAST_PAIRS) - 2
        assert failing_samples(report) == ()
        assert worst_sample(report) is not None

    def test_audit_pair_failure(self) -> None:
        report = audit_palette(
            derive_palette("#3366ff", ThemeMode.LIGHT),
            pairs=((ColorRole.TEXT_MUTED, ColorRole.SURFACE_SUNKEN, False),),
        )
        sample = report.samples[0]
        assert sample.pair == "text-muted on surface-sunken"

    def test_audit_invalid_seed(self) -> None:
        with pytest.raises(ValueError):
            derive_palette("not-a-color")

    def test_empty_report(self) -> None:
        from redscribe.v6.theme.types import ContrastReport

        report = ContrastReport()
        assert report.passed
        assert worst_sample(report) is None
        assert "0/0 pairs pass" in report.summary()
