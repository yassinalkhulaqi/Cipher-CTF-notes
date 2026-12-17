"""Tests for the command registry, shortcut maps and documentation."""

from __future__ import annotations

import pytest

from redscribe.v6.commands.registry import (
    CommandRegistry,
    RegistryError,
    ShortcutEntry,
    ShortcutGroup,
)
from redscribe.v6.commands.types import CommandDefinition, KeyChord, Platform


def command(command_id: str, **overrides: object) -> CommandDefinition:
    values: dict[str, object] = {
        "id": command_id,
        "title": command_id.replace(".", " ").title(),
        "category": "General",
        "bindings": (),
    }
    values.update(overrides)
    return CommandDefinition(**values)  # type: ignore[arg-type]


def populated() -> CommandRegistry:
    registry = CommandRegistry()
    registry.register_many(
        (
            command(
                "note.create",
                category="Notes",
                bindings=(KeyChord.parse("Mod+N"),),
                priority=5,
            ),
            command("note.search", category="Notes", bindings=(KeyChord.parse("Mod+Shift+F"),)),
            command("vault.lock", category="Security", bindings=(KeyChord.parse("Mod+L"),)),
            command(
                "finding.create",
                category="Findings",
                when="engagement.active",
                bindings=(KeyChord.parse("Mod+Shift+F"),),
            ),
        )
    )
    return registry


class TestRegistration:
    def test_add_and_len(self) -> None:
        registry = CommandRegistry()
        registry.add(command("a.one"))
        assert len(registry) == 1
        assert "a.one" in registry
        assert "b.two" not in registry
        assert registry.ids() == ("a.one",)

    def test_duplicate(self) -> None:
        registry = CommandRegistry()
        registry.add(command("a.one"))
        with pytest.raises(RegistryError, match="already registered"):
            registry.add(command("a.one"))

    def test_replace(self) -> None:
        registry = CommandRegistry()
        registry.add(command("a.one", title="Old"))
        registry.register(command("a.one", title="New"), replace=True)
        assert registry.require("a.one").title == "New"

    def test_register_rejects_non_command(self) -> None:
        with pytest.raises(RegistryError, match="CommandDefinition"):
            CommandRegistry().register("nope")  # type: ignore[arg-type]

    def test_register_rejects_invalid_when(self) -> None:
        with pytest.raises(RegistryError):
            CommandRegistry().register(command("a.one", when="("))

    def test_require_unknown(self) -> None:
        with pytest.raises(RegistryError, match="Unknown command"):
            CommandRegistry().require("missing")

    def test_get_unknown(self) -> None:
        assert CommandRegistry().get("missing") is None

    def test_remove(self) -> None:
        registry = populated()
        assert registry.remove("note.create")
        assert not registry.remove("note.create")

    def test_register_many(self) -> None:
        registry = CommandRegistry()
        stored = registry.register_many((command("a.one"), command("b.two")))
        assert len(stored) == 2
        assert len(registry) == 2


class TestUpdates:
    def test_update_enabled(self) -> None:
        registry = populated()
        assert registry.update_enabled("note.create", False).enabled is False
        assert registry.require("note.create").enabled is False
        with pytest.raises(RegistryError, match="boolean"):
            registry.update_enabled("note.create", "no")  # type: ignore[arg-type]

    def test_update_when(self) -> None:
        registry = populated()
        assert registry.update_when("note.create", "editor.focused").when == "editor.focused"
        with pytest.raises(RegistryError):
            registry.update_when("note.create", "(")

    def test_update_bindings(self) -> None:
        registry = populated()
        updated = registry.update_bindings("note.create", ("Mod+Shift+N",))
        assert updated.bindings[0].label() == "Ctrl+Shift+N"

    def test_update_unknown(self) -> None:
        registry = CommandRegistry()
        with pytest.raises(RegistryError, match="Unknown command"):
            registry.update_enabled("missing", True)


class TestQueries:
    def test_by_category(self) -> None:
        groups = populated().by_category()
        assert list(groups) == ["Findings", "Notes", "Security"]
        assert [entry.id for entry in groups["Notes"]] == ["note.create", "note.search"]

    def test_categories(self) -> None:
        assert populated().categories() == ("Findings", "Notes", "Security")

    def test_enabled(self) -> None:
        registry = populated()
        registry.update_enabled("note.create", False)
        assert "note.create" not in [entry.id for entry in registry.enabled()]

    def test_available_with_context(self) -> None:
        registry = populated()
        assert "finding.create" not in [entry.id for entry in registry.available()]
        assert "finding.create" in [
            entry.id for entry in registry.available({"engagement": {"active": True}})
        ]

    def test_is_available(self) -> None:
        registry = populated()
        assert registry.is_available("note.create")
        assert not registry.is_available("finding.create")
        assert registry.is_available("finding.create", {"engagement": {"active": True}})
        registry.update_enabled("note.create", False)
        assert not registry.is_available("note.create")

    def test_search_with_context(self) -> None:
        registry = populated()
        ids = [match.command_id for match in registry.search("create", limit=10)]
        assert ids[0] == "note.create"
        ids = [
            match.command_id
            for match in registry.search("create", context={"engagement": {"active": True}})
        ]
        assert "finding.create" in ids

    def test_search_excludes_disabled(self) -> None:
        registry = populated()
        registry.update_enabled("note.create", False)
        assert "note.create" not in [match.command_id for match in registry.search("create")]

    def test_search_recency(self) -> None:
        registry = populated()
        ranked = registry.search("", recency={"vault.lock": 6}, limit=1)
        assert ranked[0].command_id == "vault.lock"

    def test_bound_bindings(self) -> None:
        bindings = populated().bound_bindings()
        assert len(bindings) == 4
        assert bindings[0].command_id == "finding.create"


class TestBindings:
    def test_conflicts(self) -> None:
        conflicts = populated().conflicts(Platform.LINUX)
        assert len(conflicts) == 1
        assert conflicts[0].command_ids == ("finding.create", "note.search")
        assert conflicts[0].definite

    def test_resolve_binding(self) -> None:
        registry = populated()
        assert registry.resolve_binding("Mod+N") is not None
        assert registry.resolve_binding("Mod+N").id == "note.create"  # type: ignore[union-attr]
        assert registry.resolve_binding(KeyChord.parse("Ctrl+Q")) is None

    def test_resolve_platform_aware(self) -> None:
        registry = populated()
        assert registry.resolve_binding("Ctrl+N", Platform.MAC) is None
        assert registry.resolve_binding("Meta+N", Platform.MAC) is not None

    def test_shortcut_map(self) -> None:
        groups = populated().shortcut_map(Platform.LINUX)
        assert [group.category for group in groups] == ["Findings", "Notes", "Security"]
        notes = groups[1]
        search = next(entry for entry in notes.entries if entry.command_id == "note.search")
        assert search.binding == "Ctrl+Shift+F"
        assert groups[0].entries[0].when == "engagement.active"

    def test_shortcut_map_mac(self) -> None:
        groups = populated().shortcut_map(Platform.MAC)
        bindings = [entry.binding for group in groups for entry in group.entries]
        assert "⌘N" in bindings

    def test_render_markdown(self) -> None:
        text = populated().render_shortcuts(Platform.LINUX)
        assert text.startswith("# Keyboard shortcuts (Linux)")
        assert "| Shortcut | Command | When |" in text
        assert "engagement.active" in text

    def test_render_text(self) -> None:
        text = populated().render_shortcuts(Platform.MAC, style="text")
        assert text.startswith("Keyboard shortcuts (macOS)")
        assert "[engagement.active]" in text

    def test_render_empty(self) -> None:
        assert CommandRegistry().render_shortcuts() == "No keybindings are registered."

    def test_render_rejects_style(self) -> None:
        with pytest.raises(RegistryError, match="style"):
            populated().render_shortcuts(style="html")

    def test_disabled_marked(self) -> None:
        registry = populated()
        registry.update_enabled("note.create", False)
        text = registry.render_shortcuts()
        assert "Note Create (disabled)" in text


class TestValidation:
    def test_valid(self) -> None:
        registry = CommandRegistry()
        registry.add(command("a.one", bindings=(KeyChord.parse("Ctrl+K"),)))
        assert registry.validate() == ()

    def test_conflict_issue(self) -> None:
        registry = CommandRegistry()
        registry.add(command("a.one", bindings=(KeyChord.parse("Ctrl+K"),)))
        registry.add(command("b.two", bindings=(KeyChord.parse("Ctrl+K"),)))
        issues = registry.validate()
        assert issues[0].code == "binding_conflict"

    def test_invalid_when(self) -> None:
        registry = CommandRegistry()
        registry.add(command("a.one"))
        object.__setattr__(registry.require("a.one"), "when", "(")
        assert registry.validate()[0].code == "missing_operand"


class TestPersistence:
    def test_snapshot_round_trip(self) -> None:
        registry = populated()
        snapshot = registry.snapshot()
        restored = CommandRegistry()
        restored.restore(snapshot)
        assert restored.all() == registry.all()

    def test_restore_rejects_duplicates(self) -> None:
        entry = command("a.one").as_dict()
        with pytest.raises(RegistryError, match="Duplicate"):
            CommandRegistry().restore({"commands": [entry, entry]})

    def test_restore_rejects_bad_shape(self) -> None:
        with pytest.raises(RegistryError, match="mapping"):
            CommandRegistry().restore([])  # type: ignore[arg-type]
        with pytest.raises(RegistryError, match="sequence"):
            CommandRegistry().restore({"commands": "nope"})
        with pytest.raises(RegistryError, match="mappings"):
            CommandRegistry().restore({"commands": [3]})

    def test_shortcut_entry_as_dict(self) -> None:
        entry = ShortcutEntry(
            command_id="a.b",
            title="A",
            category="General",
            binding="Ctrl+K",
        )
        assert entry.as_dict()["binding"] == "Ctrl+K"
        group = ShortcutGroup(category="General", entries=(entry,))
        assert group.as_dict()["entries"] == [entry.as_dict()]
