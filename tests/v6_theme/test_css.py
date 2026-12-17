"""Tests for deterministic CSS custom-property generation."""

from __future__ import annotations

import pytest

from redscribe.v6.theme.css import (
    CssError,
    count_declarations,
    css_variable_name,
    declaration,
    density_css,
    easing_variables,
    escape_css_value,
    escape_identifier,
    minify_css,
    motion_css,
    palette_css,
    theme_stylesheet,
    theme_variables,
    tokens_to_css,
    validate_selector,
    values_to_css,
)
from redscribe.v6.theme.motion import resolve_motion
from redscribe.v6.theme.service import build_theme
from redscribe.v6.theme.types import (
    Density,
    ThemeMode,
    TokenSet,
    density_profile,
)


@pytest.fixture
def theme():  # type: ignore[no-untyped-def]
    return build_theme("theme-dark-3366ff", "Test", "#3366ff", ThemeMode.DARK)


class TestEscaping:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("color.text", "color-text"),
            ("  Spacing 4 ", "spacing-4"),
            ("a--b", "a-b"),
            ("Color/Text", "color-text"),
            ("4px", "_4px"),
        ],
    )
    def test_identifier(self, raw: str, expected: str) -> None:
        assert escape_identifier(raw) == expected

    def test_identifier_rejects_empty(self) -> None:
        with pytest.raises(CssError, match="Cannot build an identifier"):
            escape_identifier("!!!")
        with pytest.raises(CssError):
            escape_identifier("   ")

    def test_value_accepts(self) -> None:
        assert escape_css_value("  #aabbcc  ") == "#aabbcc"
        assert escape_css_value("0 1px 2px rgba(0,0,0,0.2)") == "0 1px 2px rgba(0,0,0,0.2)"
        assert escape_css_value("cubic-bezier(0.2,0,0,1)") == "cubic-bezier(0.2,0,0,1)"
        assert escape_css_value("system-ui, sans-serif") == "system-ui, sans-serif"

    @pytest.mark.parametrize(
        "bad",
        [
            "red; background: blue",
            "red } body { color: red",
            "url(<script>)",
            "back\\slash",
            'quo"te',
            "line\nbreak",
            "   ",
        ],
    )
    def test_value_rejects(self, bad: str) -> None:
        with pytest.raises(CssError):
            escape_css_value(bad)

    def test_value_rejects_non_string(self) -> None:
        with pytest.raises(CssError, match="must be a string"):
            escape_css_value(42)  # type: ignore[arg-type]

    def test_variable_name(self) -> None:
        assert css_variable_name("color.text-muted") == "--rs-color-text-muted"
        assert css_variable_name("spacing.4", prefix="app") == "--app-spacing-4"
        with pytest.raises(CssError, match="cannot be blank"):
            css_variable_name(" ")

    def test_selector(self) -> None:
        assert validate_selector(":root") == ":root"
        assert validate_selector('[data-theme="dark"]') == '[data-theme="dark"]'
        assert validate_selector("  .app-dark  ") == ".app-dark"
        for bad in ("", "body { color: red }", "a;b", "</style>"):
            with pytest.raises(CssError, match="Unsafe CSS selector"):
                validate_selector(bad)

    def test_declaration(self) -> None:
        assert declaration("color.text", "#aabbcc") == "  --rs-color-text: #aabbcc;"


class TestRendering:
    def make_tokens(self) -> TokenSet:
        return TokenSet.from_values(
            {
                "spacing.2": "8px",
                "color.text": "#eeeeee",
                "color.background": "#101010",
                "radius.md": "8px",
            }
        )

    def test_tokens_to_css(self) -> None:
        css = tokens_to_css(self.make_tokens(), header="demo")
        assert css.startswith("/* demo */\n:root {\n")
        assert css.endswith("}\n")
        lines = css.splitlines()
        color_lines = [line for line in lines if line.startswith("  --rs-color")]
        assert color_lines == [
            "  --rs-color-background: #101010;",
            "  --rs-color-text: #eeeeee;",
        ]
        assert "  /* color */" in lines
        assert "  /* spacing */" in lines
        assert css.index("/* color */") < css.index("/* spacing */") < css.index("/* radius */")

    def test_tokens_to_css_custom_selector(self) -> None:
        css = tokens_to_css(self.make_tokens(), selector='[data-theme="x"]', prefix="app")
        assert css.startswith('[data-theme="x"] {')
        assert "--app-color-text:" in css

    def test_values_to_css(self) -> None:
        css = values_to_css({"b.two": "2px", "a.one": "1px"})
        assert css.index("--rs-a-one") < css.index("--rs-b-two")
        assert count_declarations(css) == 2

    def test_palette_css(self, theme) -> None:  # type: ignore[no-untyped-def]
        from redscribe.v6.theme.palette import derive_palette

        palette = derive_palette(theme.seed, theme.mode)
        css = palette_css(palette)
        assert css.startswith(f"/* dark palette derived from {palette.seed} */")
        assert "--rs-color-primary:" in css
        assert count_declarations(css) == len(palette.swatches)

    def test_density_css(self) -> None:
        css = density_css(density_profile(Density.COMPACT))
        assert css.startswith("/* density: compact */")
        assert "--rs-spacing-4: 12px;" in css

    def test_motion_css(self) -> None:
        css = motion_css(resolve_motion("full"))
        assert css.startswith("/* motion: full */")
        assert "--rs-motion-fade-in-duration: 180ms;" in css

    def test_theme_variables(self, theme) -> None:  # type: ignore[no-untyped-def]
        variables = theme_variables(theme)
        assert list(variables) == sorted(variables)
        assert variables["--rs-color-background"].startswith("#")
        assert variables["--rs-spacing-4"] == "16px"
        assert "--rs-motion-fade-in-duration" in variables
        without_motion = theme_variables(theme, motion_variables=False)
        assert "--rs-motion-fade-in-duration" not in without_motion

    def test_theme_stylesheet(self, theme) -> None:  # type: ignore[no-untyped-def]
        css = theme_stylesheet(theme)
        assert css.startswith(f"/* RedScribe theme: {theme.theme_id} (dark, comfortable) */")
        assert css.rstrip().endswith("}")
        assert css == theme_stylesheet(theme)
        assert count_declarations(css) > len(theme.tokens)
        assert "  /* motion */" in css

    def test_stylesheet_compact_density(self, theme) -> None:  # type: ignore[no-untyped-def]
        compact = theme.with_density("compact")
        assert "--rs-spacing-4: 12px;" in theme_stylesheet(compact)
        assert "--rs-spacing-4: 16px;" in theme_stylesheet(theme)

    def test_minify(self) -> None:
        css = ":root {\n  /* c */\n  --a: 1px;\n  --b: 2px;\n}\n"
        assert minify_css(css) == ":root{--a:1px;--b:2px;}"

    def test_count_declarations(self) -> None:
        assert count_declarations(":root { --a: 1; --b: 2; }") == 2
        assert count_declarations("") == 0

    def test_easing_variables(self) -> None:
        variables = easing_variables()
        assert variables["--rs-motion-easing-standard"] == "cubic-bezier(0.2,0,0,1)"
        assert len(variables) == 5
