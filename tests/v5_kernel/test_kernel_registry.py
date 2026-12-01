"""Tests for the additive command, surface, and theme registries."""

from __future__ import annotations

import pytest

from redscribe.v5.kernel.registry import (
    BUILTIN_COMMANDS,
    BUILTIN_SURFACES,
    CommandRegistry,
    DuplicateRegistrationError,
    RegistryBundle,
    ScoredCommand,
    SurfaceRecord,
    SurfaceRegistry,
    ThemeRegistry,
    UnknownRegistrationError,
    builtin_commands,
    fuzzy_score,
)
from redscribe.v5.kernel.types import (
    Capability,
    CommandContext,
    CommandId,
    CommandSpec,
    KeyBinding,
    SurfaceId,
    ThemeName,
)


def test_builtin_commands_are_valid_and_unique() -> None:
    keys = [str(spec.id) for spec in BUILTIN_COMMANDS]
    assert len(keys) == len(set(keys))
    assert builtin_commands() == BUILTIN_COMMANDS
    for spec in BUILTIN_COMMANDS:
        assert spec.title.strip()
        assert spec.category.strip()


def test_fuzzy_score_tiers_are_ordered() -> None:
    exact = fuzzy_score("save", "save")[0]
    prefix = fuzzy_score("save", "save note")[0]
    word = fuzzy_score("save", "file save note")[0]
    contains = fuzzy_score("ave", "save note")[0]
    subsequence = fuzzy_score("s n", "save note")[0]
    none = fuzzy_score("zzz", "save note")[0]
    assert exact > prefix > word > contains > subsequence > none
    assert fuzzy_score("", "anything") == (1, ())
    assert fuzzy_score("xyz", "abc")[1] == ()


def test_command_registration_and_lookup() -> None:
    registry = CommandRegistry(BUILTIN_COMMANDS[:3])
    assert len(registry) == 3
    assert "file.save" in registry
    assert registry.require("file.save").title == "Save note"
    assert "missing.key" not in registry
    assert registry.get("missing.key") is None
    with pytest.raises(UnknownRegistrationError):
        registry.require("missing.key")


def test_duplicate_command_registration_is_rejected() -> None:
    registry = CommandRegistry()
    spec = BUILTIN_COMMANDS[0]
    registry.register(spec)
    with pytest.raises(DuplicateRegistrationError, match="already registered"):
        registry.register(spec)
    removed = registry.unregister(spec.id)
    assert removed is spec
    assert registry.unregister(spec.id) is None


def test_invalid_command_registration_is_rejected() -> None:
    bad = CommandSpec(id=CommandId("x.y"), title="", category="")
    with pytest.raises(ValueError, match="title must not be blank"):
        CommandRegistry().register(bad)


def test_grouping_is_deterministic() -> None:
    groups = CommandRegistry(BUILTIN_COMMANDS).by_group()
    assert list(groups) == sorted(groups)
    assert "file" in groups
    assert "view" in groups
    assert all(spec.id.group == group for group, rows in groups.items() for spec in rows)


def test_binding_match_prefers_priority_and_respects_capabilities() -> None:
    registry = CommandRegistry()
    low = CommandSpec(
        id=CommandId("demo.low"),
        title="Low",
        category="Demo",
        binding=KeyBinding.parse("Ctrl+K"),
        priority=1,
    )
    high = CommandSpec(
        id=CommandId("demo.high"),
        title="High",
        category="Demo",
        binding=KeyBinding.parse("Ctrl+K"),
        priority=10,
        requires=frozenset({Capability.EXPORT}),
    )
    registry.register(low)
    registry.register(high)
    plain = CommandContext(SurfaceId("workbench.main"))
    assert registry.match_binding(KeyBinding.parse("Ctrl+K"), plain) is low
    capable = CommandContext(
        SurfaceId("workbench.main"), capabilities=frozenset({Capability.EXPORT})
    )
    assert registry.match_binding(KeyBinding.parse("Ctrl+K"), capable) is high
    assert registry.match_binding(KeyBinding.parse("Ctrl+J"), capable) is None


def test_search_ranking_and_capability_filtering() -> None:
    registry = CommandRegistry(BUILTIN_COMMANDS)
    context = CommandContext(SurfaceId("palette.root"), capabilities=frozenset({Capability.EDIT}))
    rows = registry.search("save note", context, limit=5)
    assert rows
    assert all(isinstance(row, ScoredCommand) for row in rows)
    assert rows[0].spec.id == CommandId("file.save")
    assert rows[0].score >= rows[-1].score
    assert all(row.spec.allowed_for(context.capabilities) for row in rows)
    assert registry.search("save", context, limit=0) == ()
    assert len(registry.search("", context, limit=3)) == 3


def test_hidden_commands_are_not_suggested() -> None:
    hidden = CommandSpec(
        id=CommandId("debug.secret"),
        title="Secret",
        category="Debug",
        hidden=True,
    )
    registry = CommandRegistry([*BUILTIN_COMMANDS, hidden])
    context = CommandContext(SurfaceId("palette.root"), capabilities=frozenset(Capability))
    assert all(row.spec.id != hidden.id for row in registry.search("secret", context))


def test_conflict_detection_groups_by_binding_and_capabilities() -> None:
    first = CommandSpec(
        id=CommandId("a.one"),
        title="One",
        category="A",
        binding=KeyBinding.parse("Ctrl+K"),
    )
    second = CommandSpec(
        id=CommandId("b.two"),
        title="Two",
        category="B",
        binding=KeyBinding.parse("Control+k"),
    )
    unique = CommandSpec(
        id=CommandId("c.three"),
        title="Three",
        category="C",
        binding=KeyBinding.parse("Ctrl+J"),
    )
    registry = CommandRegistry([first, second, unique])
    assert registry.conflicts() == ((first.id, second.id),)


def test_surface_registry_order_namespace_and_default() -> None:
    registry = SurfaceRegistry.from_definitions(BUILTIN_SURFACES)
    assert len(registry) == len(BUILTIN_SURFACES)
    assert registry.default().id == SurfaceId("workbench.main")
    assert registry.namespace("workbench")[0].id == SurfaceId("workbench.main")
    assert registry.namespace("palette")[0].title == "Command palette"
    assert registry.get("missing.surface") is None
    assert next(iter(registry.titles().values())) == "Workbench"
    with pytest.raises(DuplicateRegistrationError):
        registry.register(registry.default())


def test_surface_record_requires_title() -> None:
    with pytest.raises(ValueError, match="title"):
        SurfaceRecord(SurfaceId("a.b"), "  ", "icon", 0)


def test_theme_registry_cycles_and_resolves() -> None:
    registry = ThemeRegistry(ThemeName)
    assert len(registry) == 4
    assert registry.resolve("GRAPHITE") is ThemeName.GRAPHITE
    assert registry.resolve("unknown") is ThemeName.LIGHT
    assert registry.cycle(ThemeName.LIGHT) is ThemeName.GRAPHITE
    assert registry.cycle(ThemeName.LIGHT, step=-1) is ThemeName.EMBER
    assert registry.labels()["light"] == "Paper"
    with pytest.raises(DuplicateRegistrationError):
        registry.register(ThemeName.LIGHT)


def test_empty_theme_registry_cycle_is_safe() -> None:
    registry = ThemeRegistry()
    assert registry.cycle(ThemeName.OCEAN) is ThemeName.OCEAN
    assert len(registry.all()) == 0


def test_bundle_seeds_everything_once() -> None:
    bundle = RegistryBundle()
    assert bundle.seed_defaults() == len(BUILTIN_COMMANDS)
    assert len(bundle.themes) == 4
    assert list(bundle.command_keys()) == sorted(bundle.command_keys())
    assert list(bundle.surface_keys()) == sorted(bundle.surface_keys())
    assert bundle.commands.get("theme.next") is not None
