"""Tests for WCAG contrast math and palette auditing."""

from __future__ import annotations

import pytest

from redscribe.v6.a11y.contrast import (
    ContrastError,
    adjust_foreground,
    audit_pair,
    audit_palette,
    best_foreground,
    composite,
    contrast_ratio,
    contrast_summary,
    describe_ratio,
    failing_samples,
    format_hex_color,
    is_dark_color,
    mix,
    palette_matrix,
    parse_hex_alpha,
    parse_hex_color,
    passes_aa,
    passes_aaa,
    relative_luminance,
    required_ratio,
    threshold_for,
    worst_sample,
)


class TestParsing:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("#000000", (0, 0, 0)),
            ("#fff", (255, 255, 255)),
            ("102030", (16, 32, 48)),
            ("#AbCdEf", (171, 205, 239)),
        ],
    )
    def test_parse(self, raw: str, expected: tuple[int, int, int]) -> None:
        assert parse_hex_color(raw) == expected

    @pytest.mark.parametrize("raw", ["", "#12", "#zzzzzz", "red", "#12345"])
    def test_parse_rejects(self, raw: str) -> None:
        with pytest.raises(ContrastError, match="Invalid hex color"):
            parse_hex_color(raw)

    def test_alpha(self) -> None:
        channels, alpha = parse_hex_alpha("#ff000080")
        assert channels == (255, 0, 0)
        assert alpha == pytest.approx(128 / 255)
        assert parse_hex_alpha("#fff") == ((255, 255, 255), pytest.approx(1.0))

    def test_format(self) -> None:
        assert format_hex_color((0, 0, 0)) == "#000000"
        assert format_hex_color((255.4, 16.6, 128.0)) == "#ff1180"
        with pytest.raises(ContrastError):
            format_hex_color((1, 2))


class TestLuminance:
    def test_extremes(self) -> None:
        assert relative_luminance("#000000") == pytest.approx(0.0)
        assert relative_luminance("#ffffff") == pytest.approx(1.0)
        assert relative_luminance("#808080") == pytest.approx(0.2158, abs=1e-3)

    def test_dark_detection(self) -> None:
        assert is_dark_color("#000000")
        assert not is_dark_color("#ffffff")

    def test_ratio_extremes(self) -> None:
        assert contrast_ratio("#000000", "#ffffff") == pytest.approx(21.0)
        assert contrast_ratio("#ffffff", "#000000") == pytest.approx(21.0)
        assert contrast_ratio("#abcdef", "#abcdef") == pytest.approx(1.0)

    def test_ratio_midpoint(self) -> None:
        ratio = contrast_ratio("#777777", "#ffffff")
        assert ratio == pytest.approx(4.478, abs=1e-3)
        assert not passes_aa(ratio)
        assert passes_aa(ratio, large=True)


class TestComposition:
    def test_mix(self) -> None:
        assert mix("#000000", "#ffffff", 0.5) == "#808080"
        assert mix("#000000", "#ffffff", 0.0) == "#000000"
        assert mix("#000000", "#ffffff", 2.0) == "#ffffff"

    def test_composite(self) -> None:
        assert composite("#ff000080", "#ffffff") == "#ff7f7f"
        assert composite("#000000", "#ffffff", 0.0) == "#ffffff"
        assert composite("#000000", "#ffffff", 1.0) == "#000000"
        with pytest.raises(ContrastError):
            composite("#000000", "#ffffff", 2.0)

    def test_best_foreground(self) -> None:
        assert best_foreground("#ffffff") == "#000000"
        assert best_foreground("#000000") == "#ffffff"
        with pytest.raises(ContrastError):
            best_foreground("#ffffff", ())


class TestAuditing:
    def test_required_ratios(self) -> None:
        assert required_ratio() == 4.5
        assert required_ratio(large=True) == 3.0
        assert required_ratio(ui_component=True) == 3.0

    def test_thresholds(self) -> None:
        assert threshold_for("AAA") == 7.0
        assert threshold_for("AAA", large=True) == 4.5
        assert threshold_for("AA", large=True) == 3.0
        assert threshold_for("ui") == 3.0
        with pytest.raises(ContrastError):
            threshold_for("A+")

    def test_pair(self) -> None:
        sample = audit_pair("body", "#000000", "#ffffff")
        assert sample.ratio == pytest.approx(21.0)
        assert sample.level == "AAA"
        assert sample.passes
        assert audit_pair("ui", "#777777", "#ffffff", minimum=3.0).passes

    def test_palette(self) -> None:
        samples = audit_palette(
            [
                ("muted", "#999999", "#ffffff"),
                ("body", "#000000", "#ffffff"),
                ("#000000", "#ffffff"),
            ]
        )
        assert [sample.label for sample in samples] == [
            "#000000/#ffffff",
            "body",
            "muted",
        ]
        assert contrast_summary(samples) == "2/3 pairs pass AA"
        assert len(failing_samples(samples)) == 1
        worst = worst_sample(samples)
        assert worst is not None
        assert worst.label == "muted"
        with pytest.raises(ContrastError):
            audit_palette([("only-one",)])

    def test_palette_matrix(self) -> None:
        rows = palette_matrix({"ink": "#000000", "paper": "#ffffff", "gray": "#777777"})
        assert rows[0][:2] == ("gray", "ink")
        assert rows[1][:2] == ("gray", "paper")
        assert rows[2][:2] == ("ink", "paper")
        assert rows[2][2] == pytest.approx(21.0)
        with pytest.raises(ContrastError):
            palette_matrix({"bad": "nope"})

    def test_adjust(self) -> None:
        adjusted = adjust_foreground("#777777", "#ffffff")
        assert contrast_ratio(adjusted, "#ffffff") >= 4.5
        already = adjust_foreground("#000000", "#ffffff")
        assert already == "#000000"
        light = adjust_foreground("#000000", "#000000")
        assert contrast_ratio(light, "#000000") >= 4.5
        with pytest.raises(ContrastError):
            adjust_foreground("#777777", "#ffffff", steps=0)

    def test_describe(self) -> None:
        assert describe_ratio(4.83) == "4.83:1 (AA)"
        assert "AAA" in describe_ratio(21)
        with pytest.raises(ContrastError):
            describe_ratio(0.5)

    def test_aaa(self) -> None:
        assert passes_aaa(7.0)
        assert not passes_aaa(4.6)
