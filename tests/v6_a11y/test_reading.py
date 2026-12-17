"""Tests for reading-mode tokens and motion resolution."""

from __future__ import annotations

import pytest

from redscribe.v6.a11y.reading import (
    READING_TOKENS,
    available_reading_modes,
    merge_reading_tokens,
    motion_css,
    motion_duration,
    motion_label,
    motion_scale,
    reading_css,
    reading_mode_description,
    reading_mode_label,
    reading_tokens,
    resolve_motion,
    resolve_motion_from,
    should_animate,
)
from redscribe.v6.a11y.types import (
    MotionContext,
    MotionLevel,
    MotionPreference,
    ReadingMode,
)


class TestReadingModes:
    def test_every_mode_has_tokens(self) -> None:
        assert set(READING_TOKENS) == set(ReadingMode)
        assert available_reading_modes() == (
            ReadingMode.STANDARD,
            ReadingMode.DYSLEXIA,
            ReadingMode.HIGH_CONTRAST,
        )
        for mode in ReadingMode:
            assert reading_tokens(mode).font_size > 0
            assert reading_mode_label(mode)
            assert reading_mode_description(mode)

    def test_dyslexia_is_roomier(self) -> None:
        standard = reading_tokens("standard")
        dyslexia = reading_tokens("dyslexia")
        assert dyslexia.font_size > standard.font_size
        assert dyslexia.line_height > standard.line_height
        assert dyslexia.letter_spacing > standard.letter_spacing
        assert dyslexia.word_spacing > standard.word_spacing
        assert dyslexia.max_width < standard.max_width

    def test_high_contrast_has_stronger_spacing(self) -> None:
        standard = reading_tokens("standard")
        high = reading_tokens("high-contrast")
        assert high.letter_spacing > standard.letter_spacing
        assert high.line_height > standard.line_height

    def test_unknown_mode(self) -> None:
        with pytest.raises(ValueError):
            reading_tokens("comic")

    def test_merge(self) -> None:
        base = reading_tokens("standard")
        merged = merge_reading_tokens(base, {"font_size": 22, "max_width": 900})
        assert merged.font_size == pytest.approx(22.0)
        assert merged.max_width == 900
        assert merged.font_family == base.font_family
        with pytest.raises(ValueError, match="Unknown reading token"):
            merge_reading_tokens(base, {"nope": 1})
        with pytest.raises(ValueError):
            merge_reading_tokens(base, {"font_size": "big"})
        with pytest.raises(ValueError):
            merge_reading_tokens(base, {"max_width": 12.5})

    def test_css(self) -> None:
        variables = reading_css("dyslexia")
        assert "--v6-a11y-font-size" in variables
        assert variables["--v6-a11y-letter-spacing"] == "0.35px"


class TestMotion:
    @pytest.mark.parametrize(
        ("preference", "reduced", "essential", "expected"),
        [
            (MotionPreference.FULL, False, False, MotionLevel.FULL),
            (MotionPreference.SUBTLE, False, False, MotionLevel.SUBTLE),
            (MotionPreference.OFF, False, False, MotionLevel.OFF),
            (MotionPreference.FULL, True, False, MotionLevel.OFF),
            (MotionPreference.SUBTLE, True, False, MotionLevel.OFF),
            (MotionPreference.FULL, True, True, MotionLevel.SUBTLE),
            (MotionPreference.OFF, False, True, MotionLevel.SUBTLE),
            (MotionPreference.FULL, False, True, MotionLevel.FULL),
        ],
    )
    def test_resolution(
        self,
        preference: MotionPreference,
        reduced: bool,
        essential: bool,
        expected: MotionLevel,
    ) -> None:
        context = MotionContext(
            reduced_motion=reduced,
            preference=preference,
            essential=essential,
        )
        assert resolve_motion(context) is expected
        assert resolve_motion_from(preference, reduced_motion=reduced, essential=essential) is (
            expected
        )

    def test_scales(self) -> None:
        assert motion_scale("full") == pytest.approx(1.0)
        assert motion_scale("subtle") == pytest.approx(0.6)
        assert motion_scale("off") == pytest.approx(0.0)

    def test_durations(self) -> None:
        assert motion_duration(200, "full") == 200
        assert motion_duration(200, "subtle") == 120
        assert motion_duration(200, "off") == 0
        assert motion_duration(0, "full") == 0
        with pytest.raises(ValueError):
            motion_duration(-5, "full")

    def test_labels_and_css(self) -> None:
        assert should_animate("subtle")
        assert not should_animate("off")
        assert motion_label("off") == "No motion"
        variables = motion_css("subtle")
        assert variables["--v6-a11y-motion-level"] == "subtle"
        assert variables["--v6-a11y-motion-duration"] == "132ms"
        assert motion_css("off")["--v6-a11y-motion-duration"] == "0ms"
