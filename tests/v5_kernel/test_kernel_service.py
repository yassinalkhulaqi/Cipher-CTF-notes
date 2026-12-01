"""Tests for interface kernel dispatch, events, and history."""

from __future__ import annotations

from redscribe.v5.kernel.registry import BUILTIN_COMMANDS, RegistryBundle
from redscribe.v5.kernel.service import InterfaceKernel, KernelSnapshot, builtin_capabilities
from redscribe.v5.kernel.state import PreferenceState
from redscribe.v5.kernel.types import (
    Capability,
    CommandId,
    CommandSpec,
    CommandStatus,
    Density,
    Direction,
    EventKind,
    FocusRegion,
    KeyBinding,
    MotionPolicy,
    SurfaceId,
    ThemeName,
    ThemePreference,
)


def make_kernel() -> InterfaceKernel:
    return InterfaceKernel(
        registries=RegistryBundle(),
        state=PreferenceState(),
        capabilities=builtin_capabilities(),
    )


def test_kernel_starts_on_default_surface() -> None:
    kernel = make_kernel()
    assert kernel.surface == SurfaceId("workbench.main")
    assert kernel.preferences.theme is ThemeName.LIGHT
    assert len(kernel.capabilities) == 7
    assert kernel.validate() == ()


def test_context_includes_session_state() -> None:
    kernel = make_kernel()
    context = kernel.context(selection=("a", "b"), payload={"k": "v"})
    assert context.surface == kernel.surface
    assert context.capabilities == kernel.capabilities
    assert context.selection == ("a", "b")
    assert context.payload["k"] == "v"
    assert context.revision == kernel.state.revision


def test_dispatch_success_and_recents() -> None:
    kernel = make_kernel()
    outcome = kernel.dispatch("file.save")
    assert outcome.ok
    assert outcome.result.id == CommandId("file.save")
    assert outcome.result.effects == ("file-save",)
    assert outcome.event_count == 2
    assert kernel.recents() == ("file.save",)
    kernel.dispatch("file.new")
    assert kernel.recents(limit=1) == ("file.new",)
    assert kernel.recents(0) == ()


def test_dispatch_unknown_command_returns_result_not_exception() -> None:
    kernel = make_kernel()
    outcome = kernel.dispatch("does.not.exist")
    assert not outcome.ok
    assert outcome.result.status is CommandStatus.UNKNOWN
    assert outcome.events[0].kind is EventKind.COMMAND_REJECTED
    assert kernel.recents() == ()


def test_dispatch_forbidden_command() -> None:
    kernel = InterfaceKernel(capabilities=frozenset({Capability.SEARCH}))
    outcome = kernel.dispatch("file.save")
    assert outcome.result.status is CommandStatus.FORBIDDEN
    assert outcome.events[0].field("reason") == "forbidden"


def test_palette_command_moves_focus() -> None:
    kernel = make_kernel()
    outcome = kernel.dispatch("view.command-palette")
    assert outcome.ok
    assert kernel.preferences.focus_region is FocusRegion.COMMAND
    assert outcome.preference_changed


def test_theme_cycle_and_density_cycle() -> None:
    kernel = make_kernel()
    first = kernel.dispatch("theme.next")
    assert kernel.preferences.theme is ThemeName.GRAPHITE
    assert first.preference_changed
    kernel.dispatch("theme.next")
    kernel.dispatch("theme.next")
    kernel.dispatch("theme.next")
    assert kernel.preferences.theme is ThemeName.LIGHT
    kernel.dispatch("theme.density")
    assert kernel.preferences.density is Density.COMFORTABLE


def test_reduce_motion_and_focus_toggle() -> None:
    kernel = make_kernel()
    kernel.dispatch("a11y.reduced-motion")
    assert kernel.preferences.motion is MotionPolicy.OFF
    kernel.dispatch("a11y.reduced-motion")
    assert kernel.preferences.motion is MotionPolicy.FULL
    kernel.dispatch("view.focus-mode")
    assert kernel.preferences.focus_region is FocusRegion.CONTENT
    kernel.dispatch("view.focus-mode")
    assert kernel.preferences.focus_region is FocusRegion.NONE


def test_vault_lock_revokes_capabilities() -> None:
    kernel = make_kernel()
    outcome = kernel.dispatch("vault.lock")
    assert outcome.ok
    assert Capability.EDIT not in kernel.capabilities
    assert Capability.SEARCH in kernel.capabilities
    assert kernel.preferences.focus_region is FocusRegion.NAV
    assert kernel.dispatch("file.save").result.status is CommandStatus.FORBIDDEN


def test_resolve_binding_uses_registry() -> None:
    kernel = make_kernel()
    spec = kernel.resolve_binding(KeyBinding.parse("Ctrl+S"))
    assert spec is not None
    assert spec.id == CommandId("file.save")
    assert kernel.resolve_binding(KeyBinding.parse("F12")) is None


def test_palette_ranking_respects_context() -> None:
    kernel = make_kernel()
    context = kernel.context(query="palette")
    rows = kernel.palette("palette", context, limit=3)
    assert rows
    assert rows[0].spec.id == CommandId("view.command-palette")
    assert all(row.spec.allowed_for(context.capabilities) for row in rows)


def test_theme_direction_scale_and_contrast_setters_emit_events() -> None:
    kernel = make_kernel()
    kernel.set_direction(Direction.RTL)
    kernel.set_scale(1.1)
    kernel.set_high_contrast(True)
    events = kernel.events(kind=EventKind.PREFERENCE_CHANGED)
    assert len(events) == 3
    assert events[0].topic == "preferences.direction"
    assert events[-1].field("value") == "high"


def test_undo_redo_through_kernel() -> None:
    kernel = make_kernel()
    kernel.set_theme(ThemeName.EMBER)
    assert kernel.undo()
    assert kernel.preferences.theme is ThemeName.LIGHT
    assert kernel.events(kind=EventKind.TRANSACTION_ROLLED_BACK)
    assert kernel.redo()
    assert kernel.preferences.theme is ThemeName.EMBER
    assert not kernel.redo()


def test_apply_preset_records_transaction() -> None:
    kernel = make_kernel()
    preset = ThemePreference(theme=ThemeName.OCEAN, density=Density.COMPACT)
    record = kernel.apply_preset("focused", preset)
    assert record.name == "focused"
    assert kernel.preferences == preset
    assert kernel.events(kind=EventKind.TRANSACTION_COMMITTED)


def test_navigate_and_events_filters() -> None:
    kernel = make_kernel()
    assert kernel.navigate("nonexistent") is None
    record = kernel.navigate("workbench.graph")
    assert record is not None
    assert kernel.surface == SurfaceId("workbench.graph")
    navigation = kernel.events(kind=EventKind.SURFACE_CHANGED)
    assert len(navigation) == 1
    assert navigation[0].field("id") == "workbench.graph"
    assert kernel.events(since=navigation[0].sequence) == ()
    assert kernel.events(limit=0) == ()
    assert len(kernel.events(since=0)) >= 1


def test_event_redaction_does_not_mutate_original() -> None:
    kernel = make_kernel()
    kernel.dispatch("vault.unknown")
    raw = kernel.events()
    assert raw
    masked = kernel.redacted_events(frozenset({"vault"}))
    assert masked[0].field("command") == "[redacted]"
    assert raw[0].field("command") == "vault.unknown"


def test_snapshot_is_serializable_view() -> None:
    kernel = make_kernel()
    kernel.dispatch("theme.next")
    snapshot = kernel.snapshot()
    assert isinstance(snapshot, KernelSnapshot)
    assert snapshot.revision == 1
    assert snapshot.preferences.theme is ThemeName.GRAPHITE
    assert snapshot.event_sequence >= 2
    assert "graphite" in snapshot.describe()


def test_validate_detects_conflicting_bindings() -> None:
    registry = RegistryBundle()
    registry.commands.register(
        CommandSpec(
            id=CommandId("file.save.alias"),
            title="Save alias",
            category="File",
            binding=KeyBinding.parse("Ctrl+S"),
            requires=frozenset({Capability.EDIT}),
        )
    )
    kernel = InterfaceKernel(registries=registry)
    problems = kernel.validate()
    assert any("keybinding conflict" in problem for problem in problems)


def test_builtin_command_count() -> None:
    assert len(BUILTIN_COMMANDS) == 20
    kernel = make_kernel()
    assert len(kernel.command_registry) == 20
