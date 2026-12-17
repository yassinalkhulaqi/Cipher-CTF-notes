"""Tests for the command-center service facade."""

from __future__ import annotations

import pytest

from redscribe.v6.commands.service import (
    CommandCenterError,
    CommandCenterService,
    default_center,
)
from redscribe.v6.commands.types import (
    CommandArgument,
    CommandDefinition,
    HandlerDescriptor,
    InvocationStatus,
    MacroDefinition,
    MacroStep,
    Platform,
)


def macro_command() -> CommandDefinition:
    return CommandDefinition(
        id="macro.triage",
        title="Run triage",
        category="Macros",
        handler=HandlerDescriptor(kind="macro", target="triage"),
        arguments=(CommandArgument(name="title", required=True),),
    )


class TestRegistration:
    def test_register_definition(self) -> None:
        service = CommandCenterService()
        stored = service.register_command(
            CommandDefinition(id="a.one", title="A", handler=HandlerDescriptor(target="a"))
        )
        assert stored.id == "a.one"
        assert len(service.registry) == 1

    def test_register_mapping(self) -> None:
        service = CommandCenterService()
        stored = service.register_command({"id": "a.one", "title": "A"})
        assert stored.handler.kind == "noop"

    def test_register_rejects_duplicate(self) -> None:
        service = CommandCenterService()
        service.register_command({"id": "a.one", "title": "A"})
        with pytest.raises(CommandCenterError, match="already registered"):
            service.register_command({"id": "a.one", "title": "A"})

    def test_register_rejects_invalid(self) -> None:
        service = CommandCenterService()
        with pytest.raises(CommandCenterError) as info:
            service.register_command({"id": "Bad", "title": ""})
        assert info.value.code == "invalid_command"
        assert info.value.issues

    def test_register_rejects_non_command(self) -> None:
        with pytest.raises(CommandCenterError, match="definition or a mapping"):
            CommandCenterService().register_command("nope")  # type: ignore[arg-type]

    def test_replace(self) -> None:
        service = CommandCenterService()
        service.register_command({"id": "a.one", "title": "Old"})
        updated = service.replace_command({"id": "a.one", "title": "New"})
        assert updated.title == "New"
        assert len(service.registry) == 1

    def test_unregister(self) -> None:
        service = default_center()
        assert service.unregister_command("palette.open")
        assert not service.unregister_command("palette.open")

    def test_set_enabled(self) -> None:
        service = default_center()
        assert service.set_enabled("palette.open", False).enabled is False

    def test_set_enabled_unknown(self) -> None:
        with pytest.raises(CommandCenterError) as info:
            CommandCenterService().set_enabled("missing", True)
        assert info.value.code == "unknown_command"

    def test_set_when(self) -> None:
        service = default_center()
        assert service.set_when("palette.open", "editor.focused").when == "editor.focused"

    def test_set_when_invalid(self) -> None:
        with pytest.raises(CommandCenterError):
            default_center().set_when("palette.open", "(")

    def test_set_bindings(self) -> None:
        service = default_center()
        updated = service.set_bindings("palette.open", ("Mod+Shift+K",))
        assert updated.bindings[0].label() == "Ctrl+Shift+K"

    def test_command_lookup(self) -> None:
        service = default_center()
        assert service.command("palette.open").id == "palette.open"
        with pytest.raises(CommandCenterError, match="Unknown command"):
            service.command("missing.cmd")


class TestSearch:
    def test_search_ranks(self) -> None:
        service = default_center()
        matches = service.search("create", limit=5)
        assert matches
        assert matches[0].command_id in {"note.create", "finding.create"}

    def test_search_uses_recency(self) -> None:
        service = default_center()
        for command_id in ("vault.lock", "vault.lock", "vault.lock"):
            service.record_invocation(command_id)
        matches = service.search("", limit=1)
        assert matches[0].command_id == "vault.lock"

    def test_palette_groups(self) -> None:
        service = default_center()
        palette = service.palette("note", limit=10)
        assert palette["total"] == len(palette["matches"])
        groups = palette["groups"]
        assert isinstance(groups, list)
        categories = [group["category"] for group in groups if isinstance(group, dict)]
        assert "Notes" in categories
        notes = next(group for group in groups if group["category"] == "Notes")  # type: ignore[index]
        assert notes["items"][0]["binding"]

    def test_palette_context_filters(self) -> None:
        service = default_center()
        without = [match.command_id for match in service.search("finding", context={})]
        with_context = [
            match.command_id
            for match in service.search(
                "finding",
                context={"engagement": {"active": True}},
            )
        ]
        assert "finding.create" not in without
        assert "finding.create" in with_context

    def test_palette_empty(self) -> None:
        palette = CommandCenterService().palette()
        assert palette["total"] == 0
        assert palette["groups"] == []


class TestBindings:
    def test_resolve_binding(self) -> None:
        service = default_center()
        command = service.resolve_binding("Mod+K")
        assert command is not None
        assert command.id == "palette.open"

    def test_resolve_missing(self) -> None:
        assert default_center().resolve_binding("Ctrl+Q") is None

    def test_conflicts(self) -> None:
        service = default_center()
        assert service.conflicts() == ()
        service.register_command(
            {
                "id": "palette.alt",
                "title": "Alt palette",
                "bindings": ["Mod+K"],
            }
        )
        conflicts = service.conflicts()
        assert len(conflicts) == 1

    def test_shortcut_map(self) -> None:
        groups = default_center().shortcut_map()
        assert [group.category for group in groups] == [
            "Editor",
            "Help",
            "Navigation",
            "Notes",
            "Security",
        ]

    def test_render_shortcuts(self) -> None:
        text = default_center().render_shortcuts("text")
        assert "Keyboard shortcuts (Linux)" in text

    def test_platform_switch(self) -> None:
        service = default_center()
        assert service.set_platform("mac") is Platform.MAC
        assert "⌘K" in service.render_shortcuts()


class TestInvoke:
    def test_success(self) -> None:
        service = default_center()
        outcome = service.invoke("palette.open")
        assert outcome.ok
        assert outcome.status is InvocationStatus.OK
        assert outcome.sequence == 1
        assert outcome.handler.kind == "route"
        assert outcome.as_dict()["command_id"] == "palette.open"

    def test_arguments_bound(self) -> None:
        service = default_center()
        outcome = service.invoke("note.create", {"title": "Recon"})
        assert outcome.arguments == {"title": "Recon"}

    def test_invalid_arguments(self) -> None:
        service = default_center()
        with pytest.raises(CommandCenterError) as info:
            service.invoke("note.create", {})
        assert info.value.code == "invalid_arguments"

    def test_unknown_arguments(self) -> None:
        service = default_center()
        with pytest.raises(CommandCenterError, match="Unknown arguments"):
            service.invoke("note.create", {"title": "x", "bogus": 1})

    def test_disabled_denied(self) -> None:
        service = default_center()
        service.set_enabled("palette.open", False)
        outcome = service.invoke("palette.open")
        assert outcome.status is InvocationStatus.DENIED
        assert "disabled" in outcome.reason

    def test_when_denied(self) -> None:
        service = default_center()
        outcome = service.invoke("finding.create", {"title": "x"})
        assert outcome.status is InvocationStatus.DENIED
        assert "When clause" in outcome.reason

    def test_when_allowed(self) -> None:
        service = default_center()
        outcome = service.invoke(
            "finding.create",
            {"title": "x"},
            context={"engagement": {"active": True}},
        )
        assert outcome.ok

    def test_unknown_command(self) -> None:
        with pytest.raises(CommandCenterError, match="Unknown command"):
            CommandCenterService().invoke("missing.cmd")

    def test_macro_invocation(self) -> None:
        service = default_center()
        service.register_command(macro_command())
        outcome = service.invoke("macro.triage", {"title": "Auth bug"})
        assert outcome.ok
        assert [step.command_id for step in outcome.macro_steps] == [
            "finding.create",
            "note.search",
            "editor.toggle_focus",
        ]
        assert outcome.macro_steps[0].arguments == {"title": "Auth bug"}

    def test_history_records_every_invocation(self) -> None:
        service = default_center()
        service.invoke("palette.open")
        service.invoke("palette.open")
        assert len(service.history) == 2
        assert [record.sequence for record in service.history.entries()] == [1, 2]

    def test_record_invocation(self) -> None:
        service = default_center()
        record = service.record_invocation("palette.open", status="failed", source="api")
        assert record.status is InvocationStatus.FAILED
        with pytest.raises(CommandCenterError, match="Unknown command"):
            service.record_invocation("missing.cmd")

    def test_history_entries_limit(self) -> None:
        service = default_center()
        for _ in range(3):
            service.record_invocation("palette.open")
        assert len(service.history_entries()) == 3
        assert len(service.history_entries(2)) == 2
        assert service.history_entries(0) == ()
        with pytest.raises(CommandCenterError, match="negative"):
            service.history_entries(-1)

    def test_recent_commands(self) -> None:
        service = default_center()
        service.record_invocation("palette.open")
        service.record_invocation("vault.lock")
        assert service.recent_commands(1) == ("vault.lock",)


class TestMacros:
    def test_register_valid(self) -> None:
        service = default_center()
        registered = service.register_macro(
            {
                "name": "quick",
                "title": "Quick",
                "steps": [{"command_id": "note.create", "arguments": {"title": "x"}}],
            }
        )
        assert registered.name == "quick"

    def test_register_invalid_payload(self) -> None:
        with pytest.raises(CommandCenterError) as info:
            default_center().register_macro({"name": "bad"})
        assert info.value.code == "invalid_macro"

    def test_register_non_macro(self) -> None:
        with pytest.raises(CommandCenterError, match="definition or mapping"):
            default_center().register_macro("nope")  # type: ignore[arg-type]

    def test_register_unknown_command(self) -> None:
        service = default_center()
        with pytest.raises(CommandCenterError) as info:
            service.register_macro(
                {
                    "name": "quick",
                    "title": "Quick",
                    "steps": [{"command_id": "missing.cmd"}],
                }
            )
        assert info.value.code == "invalid_macro"

    def test_register_duplicate(self) -> None:
        service = default_center()
        with pytest.raises(CommandCenterError, match="already registered"):
            service.register_macro(
                {
                    "name": "triage",
                    "title": "Triage",
                    "steps": [{"command_id": "editor.toggle_focus"}],
                }
            )

    def test_register_cycle_rejected(self) -> None:
        service = default_center()
        for target in ("alpha", "beta"):
            service.register_command(
                CommandDefinition(
                    id=f"run.{target}",
                    title=f"Run {target}",
                    handler=HandlerDescriptor(kind="macro", target=target),
                )
            )
        service.macros.add(
            MacroDefinition(
                name="beta",
                title="Beta",
                steps=(MacroStep(command_id="editor.toggle_focus"),),
            )
        )
        service.register_macro(
            {
                "name": "alpha",
                "title": "Alpha",
                "steps": [{"command_id": "run.beta"}],
            }
        )
        service.macros.remove("beta")
        with pytest.raises(CommandCenterError) as info:
            service.register_macro(
                {
                    "name": "beta",
                    "title": "Beta",
                    "steps": [{"command_id": "run.alpha"}],
                }
            )
        assert info.value.code == "macro_cycle"
        assert service.macros.get("beta") is None

    def test_expand(self) -> None:
        steps = default_center().expand_macro("triage", {"title": "x"})
        assert len(steps) == 3
        assert steps[0].arguments == {"title": "x"}

    def test_expand_unknown(self) -> None:
        with pytest.raises(CommandCenterError, match="Unknown macro"):
            default_center().expand_macro("missing")

    def test_expand_missing_input(self) -> None:
        with pytest.raises(CommandCenterError, match="Missing macro input"):
            default_center().expand_macro("triage")


class TestState:
    def test_snapshot_round_trip(self) -> None:
        service = default_center()
        service.invoke("palette.open")
        snapshot = service.snapshot()
        restored = CommandCenterService()
        restored.restore(snapshot)
        assert restored.snapshot() == snapshot
        assert len(restored.history) == 1

    def test_restore_rejects_invalid(self) -> None:
        with pytest.raises(CommandCenterError) as info:
            CommandCenterService().restore({})
        assert info.value.code == "invalid_snapshot"

    def test_restore_history_must_be_mapping(self) -> None:
        service = default_center()
        snapshot = service.snapshot()
        snapshot["history"] = []
        with pytest.raises(CommandCenterError):
            CommandCenterService().restore(snapshot)

    def test_save_and_load(self) -> None:
        service = default_center()
        state = service.save_state()
        assert state.revision == 1
        service.set_enabled("palette.open", False)
        service.save_state()
        loaded = service.load_state(1)
        assert loaded is not None
        assert service.command("palette.open").enabled is True
        assert service.store.head_revision == 1

    def test_load_missing(self) -> None:
        assert CommandCenterService().load_state() is None

    def test_health_ok(self) -> None:
        report = default_center().health_report()
        assert report["status"] == "ok"
        assert report["counts"] == {
            "commands": 7,
            "enabled": 7,
            "macros": 1,
            "history": 0,
            "categories": 6,
            "stored_revisions": 0,
        }
        assert report["store_revision"] == 0

    def test_health_degraded_on_conflict(self) -> None:
        service = default_center()
        service.register_command({"id": "palette.alt", "title": "Alt", "bindings": ["Mod+K"]})
        report = service.health_report()
        assert report["status"] == "degraded"
        assert report["conflicts"]

    def test_validate(self) -> None:
        service = default_center()
        assert service.validate().ok

    def test_validate_reports_cycle(self) -> None:
        service = default_center()
        service.register_command(
            CommandDefinition(
                id="run.alpha",
                title="Run alpha",
                handler=HandlerDescriptor(kind="macro", target="alpha"),
            )
        )
        service.macros.add(
            MacroDefinition(
                name="alpha",
                title="Alpha",
                steps=(MacroStep(command_id="run.alpha"),),
            )
        )
        report = service.validate()
        assert not report.ok
        assert any(issue.code == "macro_cycle" for issue in report.issues)
