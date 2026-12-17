"""Tests for the theme service orchestration."""

from __future__ import annotations

import pytest

from redscribe.v6.theme.service import (
    BUILTIN_CONTRAST_ID,
    BUILTIN_DARK_ID,
    BUILTIN_LIGHT_ID,
    ThemeError,
    ThemeService,
    build_theme,
    builtin_themes,
    default_service,
    parse_theme_json,
    tokens_for_palette,
)
from redscribe.v6.theme.types import (
    ColorRole,
    Density,
    MotionPolicy,
    ThemeMode,
)


@pytest.fixture
def service() -> ThemeService:
    return ThemeService()


class TestBoot:
    def test_builtins(self, service: ThemeService) -> None:
        summaries = service.themes()
        assert {summary.theme_id for summary in summaries} == {
            BUILTIN_LIGHT_ID,
            BUILTIN_DARK_ID,
            BUILTIN_CONTRAST_ID,
        }
        assert all(summary.builtin for summary in summaries)
        assert service.active_id == BUILTIN_LIGHT_ID
        assert service.active_theme.mode is ThemeMode.LIGHT

    def test_builtin_themes_are_complete(self) -> None:
        for theme in builtin_themes():
            assert theme.builtin
            for role in ColorRole:
                assert theme.tokens.get(role.token_name) is not None

    def test_events_are_sequenced(self, service: ThemeService) -> None:
        events = service.events
        assert len(events) == 1
        assert events[0].action == "theme.ready"
        assert events[0].sequence == 1
        assert service.sequence == 1
        assert service.revision == 0

    def test_default_service(self) -> None:
        assert default_service().active_id == BUILTIN_LIGHT_ID

    def test_tokens_for_palette(self) -> None:
        from redscribe.v6.theme.palette import derive_palette

        palette = derive_palette("#3366ff", ThemeMode.DARK)
        tokens = tokens_for_palette(palette)
        assert tokens.value("color.background") == palette.color(ColorRole.BACKGROUND)
        assert tokens.value("spacing.4") == "16px"


class TestActivation:
    def test_activate_adopts_preferences(self, service: ThemeService) -> None:
        theme = service.activate(BUILTIN_DARK_ID)
        assert theme.mode is ThemeMode.DARK
        assert service.active_id == BUILTIN_DARK_ID
        assert service.density is Density.COMFORTABLE
        assert service.motion_policy is MotionPolicy.FULL
        assert service.events[-1].action == "theme.activate"

    def test_activate_contrast(self, service: ThemeService) -> None:
        service.activate(BUILTIN_CONTRAST_ID)
        assert service.motion_policy is MotionPolicy.SUBTLE

    def test_activate_unknown(self, service: ThemeService) -> None:
        with pytest.raises(ThemeError) as info:
            service.activate("nope")
        assert info.value.code == "not_found"
        assert info.value.as_api_error().code == "not_found"

    def test_density(self, service: ThemeService) -> None:
        theme = service.set_density(Density.COMPACT)
        assert theme.density is Density.COMPACT
        assert service.density_profile().row_height == 28
        assert service.events[-1].detail["density"] == "compact"

    def test_density_invalid(self, service: ThemeService) -> None:
        with pytest.raises(ThemeError) as info:
            service.set_density("tiny")
        assert info.value.code == "invalid_density"

    def test_motion(self, service: ThemeService) -> None:
        service.set_motion_policy(MotionPolicy.OFF)
        assert service.motion_policy is MotionPolicy.OFF
        assert service.motion_plan().animated() == ()
        with pytest.raises(ThemeError) as info:
            service.set_motion_policy("hyper")
        assert info.value.code == "invalid_motion"


class TestRegistry:
    def test_register(self, service: ThemeService) -> None:
        theme = build_theme("theme-custom-aa00ff", "Custom", "#aa00ff", ThemeMode.DARK)
        stored = service.register(theme, label="test")
        assert stored.revision == 1
        assert service.theme("theme-custom-aa00ff").name == "Custom"
        assert service.events[-1].action == "theme.register"

    def test_register_bumps_revision(self, service: ThemeService) -> None:
        theme = build_theme("theme-custom-aa00ff", "Custom", "#aa00ff", ThemeMode.DARK)
        service.register(theme)
        second = service.register(theme.with_tokens(theme.tokens.merged({"spacing.4": "21px"})))
        assert second.revision == 2

    def test_register_invalid(self, service: ThemeService) -> None:
        theme = build_theme("theme-custom-aa00ff", "Custom", "#aa00ff", ThemeMode.DARK)
        trimmed = theme.with_tokens(
            theme.tokens.__class__.of(
                token for token in theme.tokens if token.name != "color.focus"
            )
        )
        with pytest.raises(ThemeError) as info:
            service.register(trimmed)
        assert info.value.code == "invalid_theme"
        assert info.value.issues
        payload = info.value.as_dict()
        assert payload["code"] == "invalid_theme"
        assert isinstance(payload["issues"], list)

    def test_theme_unknown(self, service: ThemeService) -> None:
        with pytest.raises(ThemeError) as info:
            service.theme("nope")
        assert info.value.code == "not_found"

    def test_derive(self, service: ThemeService) -> None:
        theme = service.derive("#aa00ff", "dark")
        assert theme.theme_id == "theme-dark-aa00ff"
        assert theme.name.startswith("Derived dark")
        assert service.theme(theme.theme_id) == theme

    def test_derive_unregistered(self, service: ThemeService) -> None:
        before = len(service.themes())
        theme = service.derive("#aa00ff", "dark", register=False)
        assert len(service.themes()) == before
        with pytest.raises(ThemeError):
            service.theme(theme.theme_id)

    def test_derive_named(self, service: ThemeService) -> None:
        theme = service.derive("#aa00ff", "light", "Brand")
        assert theme.name == "Brand"

    def test_derive_invalid(self, service: ThemeService) -> None:
        with pytest.raises(ThemeError) as info:
            service.derive("not-a-color", "dark")
        assert info.value.code == "invalid_seed"

    def test_checksum(self, service: ThemeService) -> None:
        assert len(service.checksum()) == 64
        assert service.checksum(BUILTIN_DARK_ID) != service.checksum(BUILTIN_LIGHT_ID)

    def test_summary(self, service: ThemeService) -> None:
        summary = service.summary()
        assert summary["active"] == BUILTIN_LIGHT_ID
        assert len(summary["themes"]) == 3


class TestDerivedViews:
    def test_palette(self, service: ThemeService) -> None:
        palette = service.palette()
        assert palette.mode is ThemeMode.LIGHT
        assert set(palette.roles()) == set(ColorRole)
        assert service.palette(BUILTIN_DARK_ID).mode is ThemeMode.DARK

    def test_palette_payload(self, service: ThemeService) -> None:
        payload = service.palette_payload()
        assert payload["palette"]["mode"] == "light"  # type: ignore[index]
        contrast = payload["contrast"]
        assert isinstance(contrast, dict)
        assert contrast["passed"] is True

    def test_contrast(self, service: ThemeService) -> None:
        report = service.contrast()
        assert report.passed
        assert report.worst is not None

    def test_tokens(self, service: ThemeService) -> None:
        assert service.tokens().value("spacing.4") == "16px"
        assert service.tokens(BUILTIN_DARK_ID).value("spacing.4") == "16px"

    def test_stylesheet(self, service: ThemeService) -> None:
        css = service.stylesheet()
        assert css.startswith("/* RedScribe theme: redscribe-light")
        assert "--rs-color-background:" in css
        alternate = service.stylesheet(BUILTIN_DARK_ID, selector='[data-theme="dark"]')
        assert '[data-theme="dark"] {' in alternate

    def test_css_variables(self, service: ThemeService) -> None:
        variables = service.css_variables()
        assert variables["--rs-spacing-4"] == "16px"
        assert "--rs-motion-fade-in-duration" in variables


class TestManifests:
    def test_export(self, service: ThemeService) -> None:
        manifest = service.manifest()
        assert manifest.theme_id == BUILTIN_LIGHT_ID
        text = service.export_manifest()
        assert '"schema":"redscribe.theme/1"' in text

    def test_import_text(self, service: ThemeService) -> None:
        text = service.export_manifest(BUILTIN_DARK_ID)
        imported = service.import_manifest(text)
        assert imported.theme_id == BUILTIN_DARK_ID
        assert service.events[-1].action == "theme.import"
        assert service.events[-2].action == "theme.register"

    def test_import_mapping(self, service: ThemeService) -> None:
        manifest = service.manifest(BUILTIN_DARK_ID)
        imported = service.import_manifest(manifest.as_dict())
        assert imported.theme_id == BUILTIN_DARK_ID

    def test_import_invalid(self, service: ThemeService) -> None:
        with pytest.raises(ThemeError) as info:
            service.import_manifest("{")
        assert info.value.code == "invalid_manifest"
        with pytest.raises(ThemeError):
            service.import_manifest({})
        with pytest.raises(ThemeError):
            service.import_manifest(42)  # type: ignore[arg-type]


class TestHistory:
    def test_diff(self, service: ThemeService) -> None:
        diff = service.diff(BUILTIN_LIGHT_ID, BUILTIN_DARK_ID)
        assert not diff.identical
        assert diff.counts()["changed"] > 0
        with pytest.raises(ThemeError) as info:
            service.diff(BUILTIN_LIGHT_ID, "nope")
        assert info.value.code == "not_found"

    def test_revisions(self, service: ThemeService) -> None:
        revisions = service.revisions(BUILTIN_LIGHT_ID)
        assert len(revisions) == 1
        assert revisions[0].revision == 1
        with pytest.raises(ThemeError):
            service.revisions("nope")

    def test_rollback(self, service: ThemeService) -> None:
        theme = build_theme("theme-custom-aa00ff", "Custom", "#aa00ff", ThemeMode.DARK)
        service.register(theme)
        changed = theme.with_tokens(theme.tokens.merged({"spacing.4": "21px"}))
        service.register(changed)
        stored = service.rollback("theme-custom-aa00ff", 1)
        assert stored.revision == 3
        assert service.theme("theme-custom-aa00ff").token_value("spacing.4") == "16px"
        assert service.events[-1].action == "theme.rollback"
        with pytest.raises(ThemeError):
            service.rollback("theme-custom-aa00ff", 99)


class TestSnapshotAndValidation:
    def test_snapshot_round_trip(self, service: ThemeService) -> None:
        service.activate(BUILTIN_DARK_ID)
        service.set_density("spacious")
        service.set_motion_policy("subtle")
        snapshot = service.snapshot()
        other = ThemeService()
        other.restore(snapshot)
        assert other.active_id == BUILTIN_DARK_ID
        assert other.density is Density.SPACIOUS
        assert other.motion_policy is MotionPolicy.SUBTLE
        assert other.themes() == service.themes()

    def test_restore_rejects(self, service: ThemeService) -> None:
        with pytest.raises(ThemeError) as info:
            service.restore({})
        assert info.value.code == "invalid_snapshot"
        snapshot = service.snapshot()
        snapshot["active"] = "nope"
        with pytest.raises(ThemeError):
            service.restore(snapshot)
        snapshot = service.snapshot()
        snapshot["density"] = "tiny"
        with pytest.raises(ThemeError):
            service.restore(snapshot)

    def test_validate_and_health(self, service: ThemeService) -> None:
        assert service.validate().ok
        health = service.health()
        assert health["themes"] == 3
        assert health["active"] == BUILTIN_LIGHT_ID
        assert health["contrast_passed"] is True
        assert health["integrity"] == 0
        assert health["transitions"] == 10
        assert health["density"] == "comfortable"
        assert health["motion"] == "full"


class TestJsonParsing:
    def test_parse_theme_json(self) -> None:
        theme = build_theme("theme-dark-3366ff", "JSON", "#3366ff", ThemeMode.DARK)
        import json

        parsed = parse_theme_json(json.dumps(theme.as_dict()))
        assert parsed.theme_id == theme.theme_id

    def test_parse_theme_json_rejects(self) -> None:
        with pytest.raises(ThemeError) as info:
            parse_theme_json("{")
        assert info.value.code == "invalid_theme"
        with pytest.raises(ThemeError):
            parse_theme_json("{}")
