"""Tests for immutable v5 kernel value types."""

from __future__ import annotations

import pytest

from redscribe.v5.kernel.types import (
    Capability,
    CommandContext,
    CommandId,
    CommandResult,
    CommandSpec,
    CommandStatus,
    Density,
    Direction,
    EventKind,
    FocusRegion,
    InterfaceEvent,
    KeyBinding,
    MotionPolicy,
    SurfaceId,
    ThemeName,
    ThemePreference,
    TokenDefinition,
    TokenGroup,
    command_id,
    normalize_token,
    surface_id,
    validate_command_spec,
)


def test_density_scale_is_linear() -> None:
    assert Density.COMPACT.row_height == 26
    assert Density.DEFAULT.row_height == 34
    assert Density.COMFORTABLE.row_height == 44
    assert Density.COMPACT.scale(3) == 26 * 3 + 2 * 2
    assert Density.DEFAULT.scale(1) == 34
    assert Density.COMFORTABLE.scale(0) == 0
    assert Density.COMFORTABLE.scale(-2) == 0


def test_motion_policy_duration_and_factor() -> None:
    assert MotionPolicy.FULL.duration(200) == 200
    assert MotionPolicy.SUBTLE.duration(200) == 80
    assert MotionPolicy.OFF.duration(200) == 0
    assert MotionPolicy.OFF.factor == 0.0


def test_theme_metadata() -> None:
    assert ThemeName.LIGHT.label == "Paper"
    assert ThemeName.LIGHT.dark is False
    assert ThemeName.GRAPHITE.dark is True
    assert ThemeName.OCEAN.dark is True
    assert ThemeName.EMBER.label == "Ember"


def test_direction_mirroring() -> None:
    assert Direction.LTR.mirrored is False
    assert Direction.RTL.mirrored is True


def test_identifier_validation() -> None:
    assert command_id(" File.Save ") == "file.save"
    assert surface_id("workbench.main") == "workbench.main"
    with pytest.raises(ValueError, match="must not be empty"):
        command_id("   ")
    with pytest.raises(ValueError, match="invalid segment"):
        surface_id("workbench..main")
    with pytest.raises(ValueError, match="invalid segment"):
        command_id("file.save!")


def test_surface_and_command_ids_expose_segments() -> None:
    surface = SurfaceId("workbench.notes")
    assert surface.segments == ("workbench", "notes")
    assert surface.namespace == "workbench"
    assert str(surface) == "workbench.notes"
    command = CommandId("file.save")
    assert command.group == "file"
    assert command.action == "save"
    assert str(command) == "file.save"


def test_key_binding_parsing_and_ordering() -> None:
    binding = KeyBinding.parse("Ctrl+Shift+K")
    assert binding.modifiers == ("Ctrl", "Shift")
    assert binding.key == "k"
    assert str(binding) == "Ctrl+Shift+K"
    assert binding.display("mac") == "⌃⇧K"
    assert binding.display("desktop") == "Ctrl+Shift+K"


def test_key_binding_aliases_and_duplicates() -> None:
    assert KeyBinding.parse("control+command+alt+escape").modifiers == (
        "Ctrl",
        "Cmd",
        "Alt",
    )
    with pytest.raises(ValueError, match="duplicate modifier"):
        KeyBinding.parse("Ctrl+Control+K")
    with pytest.raises(ValueError, match="unsupported modifier"):
        KeyBinding.parse("Hyper+K")
    with pytest.raises(ValueError, match="unsupported key"):
        KeyBinding.parse("Ctrl+F13")


def test_key_binding_matches_is_symmetric() -> None:
    first = KeyBinding.parse("Shift+Ctrl+A")
    second = KeyBinding.parse("Ctrl+Shift+a")
    assert first.matches(second)
    assert second.matches(first)
    assert not first.matches(KeyBinding.parse("Ctrl+A"))


def test_command_spec_search_text_and_capabilities() -> None:
    spec = CommandSpec(
        id=CommandId("file.save"),
        title="Save note",
        category="File",
        summary="Persist",
        keywords=("write",),
        requires=frozenset({Capability.EDIT}),
    )
    haystack = spec.search_text()
    assert "save note" in haystack
    assert "write" in haystack
    assert spec.allowed_for(frozenset({Capability.EDIT, Capability.SEARCH}))
    assert not spec.allowed_for(frozenset({Capability.SEARCH}))
    assert spec.with_priority(9).priority == 9
    assert spec.priority == 0


def test_validate_command_spec_reports_stable_problems() -> None:
    spec = CommandSpec(
        id=CommandId("x.y"),
        title=" ",
        category="",
        summary="s" * 241,
        keywords=("ok", " "),
        priority=101,
    )
    problems = [
        "title must not be blank",
        "category must not be blank",
        "summary must be at most 240 characters",
        "priority must be between -100 and 100",
        "keywords must not contain blank values",
    ]
    assert list(validate_command_spec(spec)) == problems


def test_theme_preference_immutable_updaters() -> None:
    base = ThemePreference()
    themed = base.with_theme(ThemeName.OCEAN)
    assert themed.theme is ThemeName.OCEAN
    assert base.theme is ThemeName.LIGHT
    dense = themed.with_density(Density.COMPACT)
    assert dense.density is Density.COMPACT
    assert dense.theme is ThemeName.OCEAN
    assert dense.with_motion(MotionPolicy.SUBTLE).motion is MotionPolicy.SUBTLE
    assert dense.with_focus(FocusRegion.NAV).focus_region is FocusRegion.NAV
    with pytest.raises(ValueError, match="scale"):
        ThemePreference(scale=2.0)


def test_theme_preference_css_attributes() -> None:
    attributes = ThemePreference(
        theme=ThemeName.GRAPHITE,
        density=Density.COMPACT,
        motion=MotionPolicy.SUBTLE,
        direction=Direction.RTL,
        high_contrast=True,
        focus_region=FocusRegion.INSPECTOR,
    ).css_attributes()
    assert attributes["data-v5-theme"] == "graphite"
    assert attributes["data-v5-density"] == "compact"
    assert attributes["data-v5-motion"] == "subtle"
    assert attributes["data-v5-contrast"] == "high"
    assert attributes["dir"] == "rtl"


def test_command_context_helpers() -> None:
    context = CommandContext(
        surface=SurfaceId("palette.root"),
        focus=FocusRegion.COMMAND,
        capabilities=frozenset({Capability.SEARCH}),
        selection=("a", "b"),
        payload={"key": "value"},
    )
    assert context.has(Capability.SEARCH)
    assert not context.has(Capability.VAULT)
    assert context.with_query("save").query == "save"
    assert context.query == ""
    assert context.selection == ("a", "b")


def test_command_result_factories() -> None:
    ok = CommandResult.success(CommandId("file.save"), "saved", ("effect",))
    assert ok.ok
    assert ok.effects == ("effect",)
    assert ok.status is CommandStatus.OK
    failure = CommandResult.failure(CommandId("file.save"), CommandStatus.FORBIDDEN, "no")
    assert not failure.ok
    assert failure.message == "no"


def test_interface_event_field_lookup_and_redaction() -> None:
    event = InterfaceEvent(
        sequence=1,
        kind=EventKind.COMMAND_INVOKED,
        topic="command",
        fields=(("command", "vault.unlock"), ("token", "supersecret")),
    )
    assert event.field("command") == "vault.unlock"
    assert event.field("missing") is None
    redacted = event.redacted(frozenset({"secret"}))
    assert redacted.field("token") == "[redacted]"
    assert redacted.field("command") == "vault.unlock"
    assert event.field("token") == "supersecret"


def test_token_definition_normalization_and_resolution() -> None:
    token = TokenDefinition(
        name="Color_Accent",
        value="#ffffff",
        group=TokenGroup.COLOR,
        dark_value="#000000",
    )
    assert token.name == "color-accent"
    assert token.css_name() == "--v5-color-accent"
    assert token.resolve(dark=False) == "#ffffff"
    assert token.resolve(dark=True) == "#000000"
    with pytest.raises(ValueError, match="must not be empty"):
        TokenDefinition(name="---", value="x", group=TokenGroup.COLOR)


def test_normalize_token_handles_mixed_separators() -> None:
    assert normalize_token(" Layout_Row Height ") == "layout-row-height"
    assert normalize_token("---") == ""
