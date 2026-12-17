"""Tests for the immutable theme domain contracts."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from redscribe.v6.theme.types import (
    DEFAULT_TOKEN_SPECS,
    MANIFEST_SCHEMA,
    ChangeKind,
    ColorRole,
    ContrastReport,
    ContrastSample,
    Density,
    Easing,
    MotionKind,
    MotionPlan,
    MotionPolicy,
    Palette,
    ResolvedTransition,
    Swatch,
    ThemeManifest,
    ThemeMode,
    ThemeSpec,
    Token,
    TokenGroup,
    TokenKind,
    TokenSet,
    TransitionSpec,
    WcagLevel,
    base_token_values,
    density_overrides,
    density_profile,
    is_hex_color,
    level_for_ratio,
    normalize_hex,
    normalize_theme_id,
    required_ratio,
    theme_id_for,
    token_group_from_name,
    token_kind_from_value,
    token_spec,
)


def make_tokens() -> TokenSet:
    return TokenSet.from_values(
        {
            "color.background": "#101010",
            "color.text": "#f5f5f5",
            "spacing.1": "4px",
            "spacing.2": "8px",
            "motion.duration.fast": "120ms",
        }
    )


class TestEnums:
    def test_token_group(self) -> None:
        assert TokenGroup.parse("COLOR") is TokenGroup.COLOR
        assert TokenGroup.parse(TokenGroup.MOTION) is TokenGroup.MOTION
        assert TokenGroup.Z_INDEX.value == "z"
        with pytest.raises(ValueError, match="Unknown token group"):
            TokenGroup.parse("nope")

    def test_token_kind(self) -> None:
        assert TokenKind.parse("font-family") is TokenKind.FONT_FAMILY
        with pytest.raises(ValueError, match="Unknown token kind"):
            TokenKind.parse("blob")

    def test_color_role(self) -> None:
        assert ColorRole.parse("TEXT_MUTED") is ColorRole.TEXT_MUTED
        assert ColorRole.parse("surface-raised") is ColorRole.SURFACE_RAISED
        assert ColorRole.PRIMARY.token_name == "color.primary"
        with pytest.raises(ValueError, match="Unknown color role"):
            ColorRole.parse("splunge")

    def test_theme_mode(self) -> None:
        assert ThemeMode.parse("LIGHT") is ThemeMode.LIGHT
        assert ThemeMode.LIGHT.opposite() is ThemeMode.DARK
        assert ThemeMode.DARK.opposite() is ThemeMode.LIGHT
        with pytest.raises(ValueError):
            ThemeMode.parse("sepia")

    def test_density(self) -> None:
        assert Density.parse("Compact") is Density.COMPACT
        with pytest.raises(ValueError):
            Density.parse("tiny")

    def test_motion_policy(self) -> None:
        assert MotionPolicy.parse("FULL") is MotionPolicy.FULL
        assert MotionPolicy.FULL.scale == 1.0
        assert MotionPolicy.SUBTLE.scale == 0.5
        assert MotionPolicy.OFF.scale == 0.0
        assert MotionPolicy.SUBTLE.animates
        assert not MotionPolicy.OFF.animates
        with pytest.raises(ValueError):
            MotionPolicy.parse("hyper")

    def test_motion_kind(self) -> None:
        assert MotionKind.parse("ENTER") is MotionKind.ENTER
        with pytest.raises(ValueError):
            MotionKind.parse("bounce")

    def test_easing(self) -> None:
        assert Easing.parse("Standard") is Easing.STANDARD
        with pytest.raises(ValueError):
            Easing.parse("wobbly")

    def test_wcag_level(self) -> None:
        assert WcagLevel.parse("aa-large") is WcagLevel.AA_LARGE
        assert WcagLevel.AAA.rank > WcagLevel.AA.rank > WcagLevel.AA_LARGE.rank
        assert WcagLevel.AA.at_least(WcagLevel.AA_LARGE)
        assert not WcagLevel.AA_LARGE.at_least(WcagLevel.AA)
        assert WcagLevel.AAA.label == "AAA"
        with pytest.raises(ValueError):
            WcagLevel.parse("zzz")

    def test_change_kind(self) -> None:
        assert ChangeKind.parse("ADDED") is ChangeKind.ADDED
        with pytest.raises(ValueError):
            ChangeKind.parse("mutated")


class TestColorHelpers:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("#abc", "#aabbcc"),
            ("#AABBCC", "#aabbcc"),
            ("aabbcc", "#aabbcc"),
            ("  #123456 ", "#123456"),
        ],
    )
    def test_normalize_hex(self, raw: str, expected: str) -> None:
        assert normalize_hex(raw) == expected

    @pytest.mark.parametrize("raw", ["", "#12", "#12345", "#gggggg", "red"])
    def test_normalize_hex_rejects(self, raw: str) -> None:
        with pytest.raises(ValueError, match="Invalid hex color"):
            normalize_hex(raw)

    def test_is_hex_color(self) -> None:
        assert is_hex_color("#aabbcc")
        assert not is_hex_color("#AABBCC")
        assert not is_hex_color(123)

    def test_normalize_theme_id(self) -> None:
        assert normalize_theme_id("My Theme!!") == "my-theme"
        assert normalize_theme_id("123") == "theme-123"
        assert normalize_theme_id("") == "theme"
        assert len(normalize_theme_id("a" * 200)) <= 64

    def test_theme_id_for(self) -> None:
        assert theme_id_for("#3366FF", "dark") == "theme-dark-3366ff"
        assert theme_id_for("#3366ff", ThemeMode.LIGHT) == "theme-light-3366ff"

    def test_token_group_from_name(self) -> None:
        assert token_group_from_name("color.text") is TokenGroup.COLOR
        assert token_group_from_name("font.size") is TokenGroup.TYPOGRAPHY
        assert token_group_from_name("z.modal") is TokenGroup.Z_INDEX
        assert token_group_from_name("unknown.thing") is None

    def test_token_kind_from_value(self) -> None:
        assert token_kind_from_value("#aabbcc") is TokenKind.COLOR
        assert token_kind_from_value("120ms") is TokenKind.DURATION
        assert token_kind_from_value("cubic-bezier(0,0,1,1)") is TokenKind.EASING
        assert token_kind_from_value("12px") is TokenKind.DIMENSION
        assert token_kind_from_value("4") is TokenKind.INTEGER
        assert token_kind_from_value("1.5") is TokenKind.NUMBER
        assert token_kind_from_value("0 1px 2px rgba(0,0,0,0.2)") is TokenKind.SHADOW
        assert token_kind_from_value("system-ui, sans-serif") is TokenKind.FONT_FAMILY

    def test_level_for_ratio(self) -> None:
        assert level_for_ratio(8.0) is WcagLevel.AAA
        assert level_for_ratio(5.0) is WcagLevel.AA
        assert level_for_ratio(3.5, large_text=True) is WcagLevel.AA_LARGE
        assert level_for_ratio(2.0) is WcagLevel.FAIL
        assert level_for_ratio(2.0, large_text=True) is WcagLevel.FAIL
        with pytest.raises(ValueError):
            level_for_ratio(0.5)

    def test_required_ratio(self) -> None:
        assert required_ratio(WcagLevel.AAA) == 7.0
        assert required_ratio("aa") == 4.5
        assert required_ratio("aa-large") == 3.0


class TestTokenModels:
    def test_spec_rejects_bad_name(self) -> None:
        with pytest.raises(ValueError, match="Invalid token name"):
            Token(name="Bad Name", group=TokenGroup.COLOR, kind=TokenKind.COLOR, value="#fff")

    def test_token(self) -> None:
        token = Token(
            name="color.text", group=TokenGroup.COLOR, kind=TokenKind.COLOR, value="#aabbcc"
        )
        payload = token.as_dict()
        assert payload["name"] == "color.text"
        assert payload["group"] == "color"
        with pytest.raises(ValueError, match="cannot be blank"):
            Token(name="color.text", group=TokenGroup.COLOR, kind=TokenKind.COLOR, value="  ")
        with pytest.raises(FrozenInstanceError):
            token.value = "#000000"  # type: ignore[misc]

    def test_token_set_is_sorted(self) -> None:
        tokens = make_tokens()
        assert tokens.names == tuple(sorted(tokens.names))
        assert len(tokens) == 5
        assert "color.text" in tokens
        assert "color.nope" not in tokens
        assert [token.name for token in tokens] == list(tokens.names)

    def test_duplicates_rejected(self) -> None:
        token = Token(
            name="color.text", group=TokenGroup.COLOR, kind=TokenKind.COLOR, value="#ffffff"
        )
        with pytest.raises(ValueError, match="Duplicate token"):
            TokenSet(tokens=(token, token))

    def test_lookup(self) -> None:
        tokens = make_tokens()
        assert tokens.get("spacing.1") is not None
        assert tokens.get("spacing.9") is None
        assert tokens.require("spacing.1").value == "4px"
        with pytest.raises(KeyError):
            tokens.require("spacing.9")
        assert tokens.value("spacing.2") == "8px"
        assert tokens.value("spacing.9", "0px") == "0px"

    def test_groups(self) -> None:
        tokens = make_tokens()
        assert tokens.groups == (TokenGroup.COLOR, TokenGroup.MOTION, TokenGroup.SPACING)
        assert [token.name for token in tokens.by_group("color")] == [
            "color.background",
            "color.text",
        ]

    def test_with_token(self) -> None:
        tokens = make_tokens()
        updated = tokens.with_token(
            Token(name="spacing.1", group=TokenGroup.SPACING, kind=TokenKind.DIMENSION, value="6px")
        )
        assert updated.value("spacing.1") == "6px"
        assert tokens.value("spacing.1") == "4px"
        inserted = tokens.with_token(
            Token(
                name="spacing.9", group=TokenGroup.SPACING, kind=TokenKind.DIMENSION, value="36px"
            )
        )
        assert inserted.value("spacing.9") == "36px"
        assert len(inserted) == len(tokens) + 1

    def test_merged(self) -> None:
        tokens = make_tokens()
        merged = tokens.merged({"spacing.1": "6px", "color.new": "#123456"})
        assert merged.value("spacing.1") == "6px"
        assert merged.require("color.new").kind is TokenKind.COLOR
        with pytest.raises(ValueError, match="Cannot infer token group"):
            tokens.merged({"nonsense": "1px"})

    def test_diff(self) -> None:
        left = make_tokens()
        right = left.merged({"spacing.1": "6px"}).with_token(
            Token(name="radius.md", group=TokenGroup.RADIUS, kind=TokenKind.DIMENSION, value="8px")
        )
        removed = TokenSet.of(token for token in left if token.name != "spacing.2")
        changes = left.diff(removed)
        assert [change.name for change in changes] == ["spacing.2"]
        assert changes[0].kind is ChangeKind.REMOVED
        changes = left.diff(right)
        kinds = {change.name: change.kind for change in changes}
        assert kinds == {"radius.md": ChangeKind.ADDED, "spacing.1": ChangeKind.CHANGED}
        assert left.diff(left) == ()

    def test_canonical(self) -> None:
        tokens = make_tokens()
        assert tokens.canonical() == tokens.canonical()
        assert '"color.text":"#f5f5f5"' in tokens.canonical().replace(", ", ",")


class TestPalette:
    def make_palette(self) -> Palette:
        return Palette(
            seed="#3366ff",
            mode=ThemeMode.DARK,
            swatches=(
                Swatch(role=ColorRole.BACKGROUND, value="#101014"),
                Swatch(role=ColorRole.TEXT, value="#f2f4f8"),
            ),
        )

    def test_sorted_and_unique(self) -> None:
        palette = self.make_palette()
        assert palette.roles() == (ColorRole.BACKGROUND, ColorRole.TEXT)
        assert palette.seed == "#3366ff"
        with pytest.raises(ValueError, match="duplicate"):
            Palette(
                seed="#3366ff",
                mode=ThemeMode.DARK,
                swatches=(
                    Swatch(role=ColorRole.TEXT, value="#ffffff"),
                    Swatch(role=ColorRole.TEXT, value="#000000"),
                ),
            )

    def test_lookup(self) -> None:
        palette = self.make_palette()
        assert palette.color("text") == "#f2f4f8"
        assert palette.has(ColorRole.BACKGROUND)
        assert not palette.has(ColorRole.ACCENT)
        with pytest.raises(KeyError):
            palette.color(ColorRole.ACCENT)

    def test_with_color(self) -> None:
        palette = self.make_palette()
        updated = palette.with_color(ColorRole.ACCENT, "#ff8800")
        assert updated.color(ColorRole.ACCENT) == "#ff8800"
        assert not palette.has(ColorRole.ACCENT)
        replaced = palette.with_color(ColorRole.TEXT, "#eeeeee")
        assert replaced.color(ColorRole.TEXT) == "#eeeeee"

    def test_to_tokens(self) -> None:
        tokens = self.make_palette().to_tokens()
        assert tokens.value("color.background") == "#101014"
        assert tokens.require("color.text").kind is TokenKind.COLOR

    def test_as_dict(self) -> None:
        payload = self.make_palette().as_dict()
        assert payload["mode"] == "dark"
        colors = payload["colors"]
        assert isinstance(colors, dict)
        assert colors["text"] == "#f2f4f8"


class TestContrastModels:
    def test_sample(self) -> None:
        sample = ContrastSample(
            foreground="#ffffff",
            background="#000000",
            ratio=21.0,
            level=WcagLevel.AAA,
            required=4.5,
            pair="text on background",
        )
        assert sample.passed
        payload = sample.as_dict()
        assert payload["ratio"] == 21.0
        assert payload["passed"] is True
        failing = ContrastSample(
            foreground="#777777",
            background="#888888",
            ratio=1.2,
            level=WcagLevel.FAIL,
            required=4.5,
        )
        assert not failing.passed
        with pytest.raises(ValueError):
            ContrastSample(
                foreground="#ffffff",
                background="#000000",
                ratio=0.5,
                level=WcagLevel.FAIL,
                required=4.5,
            )

    def test_report(self) -> None:
        passed = ContrastSample(
            foreground="#ffffff",
            background="#101010",
            ratio=15.0,
            level=WcagLevel.AAA,
            required=4.5,
            pair="text",
        )
        failed = ContrastSample(
            foreground="#666666",
            background="#555555",
            ratio=1.4,
            level=WcagLevel.FAIL,
            required=4.5,
            pair="muted",
        )
        report = ContrastReport(samples=(passed, failed))
        assert not report.passed
        assert report.failures == (failed,)
        assert report.worst == failed
        assert report.by_level(WcagLevel.AAA) == (passed,)
        assert "1/2 pairs pass" in report.summary()
        assert ContrastReport().worst is None
        payload = report.as_dict()
        assert payload["passed"] is False


class TestDensity:
    def test_profiles(self) -> None:
        compact = density_profile("compact")
        comfortable = density_profile("comfortable")
        spacious = density_profile("spacious")
        assert compact.row_height < comfortable.row_height < spacious.row_height
        assert compact.control_height < comfortable.control_height
        assert compact.spacing_multiplier < comfortable.spacing_multiplier
        assert comfortable.spacing_multiplier == 1.0
        assert spacious.font_scale > 1.0

    def test_overrides_scale_spacing(self) -> None:
        base = density_overrides("comfortable")
        compact = density_overrides("compact")
        assert base["spacing.4"] == "16px"
        assert compact["spacing.4"] == "12px"
        assert base["spacing.0"] == "0px"

    def test_profile_rejects(self) -> None:
        with pytest.raises(ValueError):
            density_profile("compact").__class__(
                density=Density.COMPACT,
                row_height=0,
                control_height=24,
                spacing_multiplier=1.0,
                font_scale=1.0,
            )


class TestMotionModels:
    def test_transition_spec(self) -> None:
        spec = TransitionSpec(
            name="fade-in",
            kind=MotionKind.ENTER,
            duration_ms=180,
            easing=Easing.STANDARD,
        )
        assert spec.reduced_duration_ms == 0
        payload = spec.as_dict()
        assert payload["duration_ms"] == 180
        with pytest.raises(ValueError, match="Invalid transition name"):
            TransitionSpec(
                name="Bad Name", kind=MotionKind.ENTER, duration_ms=10, easing=Easing.LINEAR
            )
        with pytest.raises(ValueError, match="Reduced duration"):
            TransitionSpec(
                name="fade-in",
                kind=MotionKind.ENTER,
                duration_ms=100,
                easing=Easing.LINEAR,
                reduced_duration_ms=200,
            )

    def test_resolved_transition(self) -> None:
        transition = ResolvedTransition(
            name="fade-in",
            kind=MotionKind.ENTER,
            duration_ms=90,
            easing=Easing.STANDARD,
            animate=True,
            policy=MotionPolicy.SUBTLE,
        )
        assert transition.css_duration == "90ms"
        assert transition.css_easing == "var(--rs-motion-easing-standard)"

    def test_motion_plan(self) -> None:
        enter = ResolvedTransition(
            name="fade-in",
            kind=MotionKind.ENTER,
            duration_ms=180,
            easing=Easing.STANDARD,
            animate=True,
            policy=MotionPolicy.FULL,
        )
        exit_ = ResolvedTransition(
            name="fade-out",
            kind=MotionKind.EXIT,
            duration_ms=0,
            easing=Easing.LINEAR,
            animate=False,
            policy=MotionPolicy.FULL,
        )
        plan = MotionPlan(policy=MotionPolicy.FULL, transitions=(exit_, enter))
        assert [item.name for item in plan.transitions] == ["fade-in", "fade-out"]
        assert plan.transition("fade-in") == enter
        assert plan.by_kind("enter") == (enter,)
        assert plan.animated() == (enter,)
        with pytest.raises(KeyError):
            plan.transition("scale-in")
        with pytest.raises(ValueError, match="duplicate"):
            MotionPlan(policy=MotionPolicy.FULL, transitions=(enter, enter))
        payload = plan.as_dict()
        assert payload["policy"] == "full"


class TestThemeModels:
    def make_theme(self, theme_id: str = "theme-dark-3366ff") -> ThemeSpec:
        return ThemeSpec(
            theme_id=theme_id,
            name="Test Theme",
            mode=ThemeMode.DARK,
            seed="#3366ff",
            tokens=make_tokens(),
        )

    def test_theme(self) -> None:
        theme = self.make_theme()
        assert theme.token_value("spacing.2") == "8px"
        assert theme.token("color.text").value == "#f5f5f5"
        with pytest.raises(KeyError):
            theme.token("color.nope")
        with pytest.raises(ValueError, match="Invalid theme id"):
            self.make_theme("Bad Id")
        with pytest.raises(ValueError, match="at least one token"):
            ThemeSpec(
                theme_id="theme-empty",
                name="Empty",
                mode=ThemeMode.LIGHT,
                seed="#ffffff",
                tokens=TokenSet(tokens=()),
            )

    def test_transformations(self) -> None:
        theme = self.make_theme()
        denser = theme.with_density("compact")
        assert denser.density is Density.COMPACT
        assert denser.theme_id == theme.theme_id
        quieter = theme.with_motion("subtle")
        assert quieter.motion is MotionPolicy.SUBTLE
        retokenized = theme.with_tokens(theme.tokens.merged({"spacing.1": "6px"}))
        assert retokenized.token_value("spacing.1") == "6px"
        assert theme.token_value("spacing.1") == "4px"

    def test_summary(self) -> None:
        summary = self.make_theme().summary()
        assert summary.token_count == 5
        assert summary.as_dict()["id"] == "theme-dark-3366ff"

    def test_as_dict(self) -> None:
        payload = self.make_theme().as_dict()
        assert payload["mode"] == "dark"
        tokens = payload["tokens"]
        assert isinstance(tokens, dict)
        assert tokens["color.background"] == "#101010"


class TestThemeManifest:
    def make_manifest(self) -> ThemeManifest:
        return ThemeManifest(
            theme_id="theme-dark-3366ff",
            name="Manifest Theme",
            mode=ThemeMode.DARK,
            seed="#3366ff",
            tokens={"color.background": "#101014", "spacing.1": "4px"},
        )

    def test_manifest(self) -> None:
        manifest = self.make_manifest()
        assert manifest.schema == MANIFEST_SCHEMA
        theme = manifest.to_theme()
        assert theme.theme_id == manifest.theme_id
        assert theme.token_value("spacing.1") == "4px"
        with pytest.raises(ValueError, match="Unsupported manifest schema"):
            ThemeManifest(
                theme_id="theme-dark-3366ff",
                name="Manifest Theme",
                mode=ThemeMode.DARK,
                seed="#3366ff",
                tokens={"spacing.1": "4px"},
                schema="redscribe.theme/9",
            )
        with pytest.raises(ValueError, match="must carry tokens"):
            ThemeManifest(
                theme_id="theme-dark-3366ff",
                name="Manifest Theme",
                mode=ThemeMode.DARK,
                seed="#3366ff",
                tokens={},
            )

    def test_as_dict(self) -> None:
        manifest = self.make_manifest()
        payload = manifest.as_dict()
        assert "checksum" not in payload
        stamped = manifest.as_dict(checksum="sha256:abc")
        assert stamped["checksum"] == "sha256:abc"


class TestTokenVocabulary:
    def test_specs_are_unique_and_sorted(self) -> None:
        names = [spec.name for spec in DEFAULT_TOKEN_SPECS]
        assert len(names) == len(set(names))
        assert token_spec("color.text") is not None
        assert token_spec("color.text").group is TokenGroup.COLOR  # type: ignore[union-attr]
        assert token_spec("nope.nope") is None

    def test_base_values_cover_specs(self) -> None:
        values = base_token_values()
        spec_names = {
            spec.name for spec in DEFAULT_TOKEN_SPECS if spec.group is not TokenGroup.COLOR
        }
        assert spec_names == set(values)
        for name, value in values.items():
            assert value
            assert token_spec(name) is not None
