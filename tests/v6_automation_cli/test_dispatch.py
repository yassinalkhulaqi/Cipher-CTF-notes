"""Tests for the dry-run dispatcher and simulated context."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from redscribe.v6.automation_cli.dispatch import (
    DEFAULT_COMMANDS,
    ContextSnapshot,
    Dispatcher,
    Note,
    SimulatedContext,
    context_checksum,
    context_from_snapshot,
    seed_context,
)
from redscribe.v6.automation_cli.registry import CommandRegistry
from redscribe.v6.automation_cli.types import (
    FlagValue,
    Invocation,
    MacroDefinition,
    MacroVariable,
)


def registry() -> CommandRegistry:
    commands = CommandRegistry()
    for spec in DEFAULT_COMMANDS:
        commands.register(spec)
    return commands


def dispatcher(**kwargs: object) -> Dispatcher:
    options = {"registry": registry(), "context": SimulatedContext()}
    options.update(kwargs)
    return Dispatcher(**options)  # type: ignore[arg-type]


def run(text: str, *, dry_run: bool = True, client: Dispatcher | None = None) -> object:
    return (client or dispatcher()).dispatch_line(text, dry_run=dry_run)


class TestContext:
    def test_empty_snapshot(self) -> None:
        snapshot = SimulatedContext().snapshot()
        assert snapshot.notes == ()
        assert snapshot.findings == ()
        assert snapshot.next_note == 1
        assert len(snapshot.digest) == 64

    def test_seed_is_deterministic(self) -> None:
        first = seed_context().snapshot()
        second = seed_context().snapshot()
        assert first == second
        assert len(first.notes) == 2
        assert len(first.findings) == 2

    def test_add_and_update_note(self) -> None:
        context = SimulatedContext()
        note = context.add_note("Title", tags=("a", "a", "b"))
        assert note.id == "note-0001"
        assert note.tags == ("a", "b")
        updated = context.update_note(Note(id=note.id, title="changed"))
        assert updated.title == "changed"
        assert context.note("note-0001") == updated
        assert context.notes() == (updated,)

    def test_update_missing_note(self) -> None:
        with pytest.raises(KeyError):
            SimulatedContext().update_note(Note(id="note-9999", title="changed"))

    def test_delete_note(self) -> None:
        context = SimulatedContext()
        note = context.add_note("Title")
        assert context.delete_note(note.id)
        assert not context.delete_note(note.id)
        assert context.note(note.id) is None

    def test_clone_is_independent(self) -> None:
        context = seed_context()
        clone = context.clone()
        clone.add_note("New")
        assert len(clone.notes()) == len(context.notes()) + 1
        assert context.note("note-0003") is None

    def test_frozen_note(self) -> None:
        note = SimulatedContext().add_note("Title")
        with pytest.raises(FrozenInstanceError):
            note.title = "other"  # type: ignore[misc]

    def test_snapshot_round_trip(self) -> None:
        original = seed_context()
        restored = context_from_snapshot(original.snapshot().as_dict())
        assert restored.snapshot() == original.snapshot()
        assert context_checksum(restored) == context_checksum(original)

    def test_from_snapshot_rejects_bad_shapes(self) -> None:
        with pytest.raises(ValueError, match="notes must be a list"):
            context_from_snapshot({"notes": "bad"})
        with pytest.raises(ValueError, match="findings must be a list"):
            context_from_snapshot({"findings": 3})
        with pytest.raises(ValueError, match="note must be a mapping"):
            context_from_snapshot({"notes": [1]})
        with pytest.raises(ValueError, match="finding must be a mapping"):
            context_from_snapshot({"findings": [1]})

    def test_from_snapshot_defaults(self) -> None:
        context = context_from_snapshot({"notes": [], "findings": [], "next_note": -3})
        assert context.snapshot().next_note == 1


class TestDispatchCore:
    def test_sequence_is_monotonic(self) -> None:
        client = dispatcher()
        first = client.dispatch_line("note.list")
        second = client.dispatch_line("note.list")
        assert first.sequence == 1
        assert second.sequence == 2
        assert client.sequence == 2

    def test_parse_error_consumes_sequence(self) -> None:
        result = run("nope")
        assert result.sequence == 1  # type: ignore[attr-defined]
        assert not result.ok  # type: ignore[attr-defined]
        assert result.issues[0].code == "unknown_command"  # type: ignore[attr-defined]

    def test_unknown_handler(self) -> None:
        result = dispatcher().dispatch(Invocation(command="ghost.command"))
        assert not result.ok
        assert result.issues[0].code == "dispatch_unknown_command"

    def test_dry_run_does_not_mutate(self) -> None:
        client = dispatcher()
        before = client.context.snapshot()
        result = client.dispatch_line("note.create Title", dry_run=True)
        assert result.ok
        assert result.dry_run
        assert client.context.snapshot() == before
        assert result.payload["id"] == "note-0001"

    def test_apply_mutates(self) -> None:
        client = dispatcher()
        result = client.dispatch_line("note.create Title", dry_run=False)
        assert result.ok
        assert not result.dry_run
        assert client.context.note("note-0001") is not None

    def test_failed_handler_does_not_mutate_even_when_applied(self) -> None:
        client = dispatcher()
        client.dispatch_line("note.create First", dry_run=False)
        before = client.context.snapshot()
        result = client.dispatch_line("note.tag note-9999 --tag x", dry_run=False)
        assert not result.ok
        assert client.context.snapshot() == before

    def test_script(self) -> None:
        client = dispatcher()
        results = client.dispatch_script(
            "note.create A\nnote.create B\nnote.show note-0001",
            dry_run=False,
        )
        assert len(results) == 3
        assert all(result.ok for result in results)
        assert client.context.note("note-0002") is not None


class TestNoteCommands:
    def test_create(self) -> None:
        result = dispatcher().dispatch_line(
            "note.create 'Recon plan' --tag recon --tag web --body details"
        )
        assert result.ok
        assert result.payload == {
            "id": "note-0001",
            "title": "Recon plan",
            "body": "details",
            "tags": ["recon", "web"],
        }

    def test_create_missing_title_direct(self) -> None:
        result = dispatcher().dispatch(Invocation(command="note.create"))
        assert result.issues[0].code == "missing_positional"

    def test_list(self) -> None:
        client = dispatcher(context=seed_context())
        result = client.dispatch_line("note.list")
        assert result.ok
        assert result.payload["count"] == 2
        ids = [item["id"] for item in result.payload["items"]]  # type: ignore[union-attr]
        assert ids == ["note-0001", "note-0002"]

    def test_list_filter_by_tag(self) -> None:
        client = dispatcher(context=seed_context())
        result = client.dispatch_line("note.list --tag recon")
        assert [item["id"] for item in result.payload["items"]] == ["note-0002"]  # type: ignore[union-attr]

    def test_list_limit(self) -> None:
        client = dispatcher(context=seed_context())
        result = client.dispatch_line("note.list --limit 1")
        assert len(result.payload["items"]) == 1  # type: ignore[arg-type]

    def test_list_negative_limit_direct(self) -> None:
        result = dispatcher().dispatch(
            Invocation(command="note.list", flags=(FlagValue("limit", -1),))
        )
        assert result.issues[0].code == "invalid_state"

    def test_show(self) -> None:
        client = dispatcher(context=seed_context())
        result = client.dispatch_line("note.show note-0001")
        assert result.ok
        assert result.payload["title"] == "Kickoff"

    def test_show_missing(self) -> None:
        result = dispatcher().dispatch_line("note.show note-0001")
        assert result.issues[0].code == "resource_not_found"

    def test_tag(self) -> None:
        client = dispatcher(context=seed_context())
        result = client.dispatch_line("note.tag note-0001 --tag triage --tag triage", dry_run=False)
        assert result.ok
        assert result.payload["tags"] == ["admin", "triage"]  # type: ignore[index]

    def test_tag_missing_note(self) -> None:
        result = dispatcher().dispatch_line("note.tag note-9999 --tag x")
        assert result.issues[0].code == "resource_not_found"

    def test_tag_without_tag_direct(self) -> None:
        result = dispatcher().dispatch(Invocation(command="note.tag", positionals=("note-0001",)))
        assert result.issues[0].code == "resource_not_found"

    def test_tag_requires_tag_direct(self) -> None:
        client = dispatcher()
        client.dispatch_line("note.create T", dry_run=False)
        result = client.dispatch(Invocation(command="note.tag", positionals=("note-0001",)))
        assert result.issues[0].code == "invalid_state"

    def test_delete(self) -> None:
        client = dispatcher(context=seed_context())
        result = client.dispatch_line("note.delete note-0001", dry_run=False)
        assert result.ok
        assert result.payload == {"deleted": "note-0001"}
        assert client.context.note("note-0001") is None

    def test_delete_missing(self) -> None:
        result = dispatcher().dispatch_line("note.delete note-0001")
        assert result.issues[0].code == "resource_not_found"


class TestFindingCommands:
    def test_create_default_severity(self) -> None:
        client = dispatcher(context=seed_context())
        result = client.dispatch_line("finding.create 'New finding'")
        assert result.ok
        assert result.payload["severity"] == "medium"
        assert result.payload["id"] == "finding-0003"

    def test_create_explicit(self) -> None:
        client = dispatcher(context=seed_context())
        result = client.dispatch_line(
            "finding.create 'IDOR' --severity high --note note-0002", dry_run=False
        )
        assert result.ok
        assert result.payload["severity"] == "high"

    def test_create_missing_note(self) -> None:
        result = dispatcher().dispatch_line("finding.create x --note note-9999")
        assert result.issues[0].code == "resource_not_found"

    def test_create_missing_title_direct(self) -> None:
        result = dispatcher().dispatch(Invocation(command="finding.create"))
        assert result.issues[0].code == "missing_positional"

    def test_list(self) -> None:
        client = dispatcher(context=seed_context())
        result = client.dispatch_line("finding.list")
        assert result.payload["count"] == 2

    def test_list_by_severity(self) -> None:
        client = dispatcher(context=seed_context())
        result = client.dispatch_line("finding.list --severity high")
        assert result.payload["count"] == 1
        assert result.payload["items"][0]["title"] == "Exposed admin panel"  # type: ignore[index]


class TestSearch:
    def test_search_notes(self) -> None:
        client = dispatcher(context=seed_context())
        result = client.dispatch_line("search recon")
        assert result.payload["count"] == 1
        assert result.payload["items"][0]["kind"] == "note"  # type: ignore[index]

    def test_search_findings(self) -> None:
        client = dispatcher(context=seed_context())
        result = client.dispatch_line("search dns")
        assert result.payload["items"][0]["kind"] == "finding"  # type: ignore[index]

    def test_search_restricted_kind(self) -> None:
        client = dispatcher(context=seed_context())
        result = client.dispatch_line("search admin --kind finding")
        assert result.payload["count"] == 1
        result = client.dispatch_line("search kickoff --kind finding")
        assert result.payload["count"] == 0

    def test_search_case_insensitive(self) -> None:
        client = dispatcher(context=seed_context())
        result = client.dispatch_line("search KICKOFF")
        assert result.payload["count"] == 1


class TestExport:
    def test_table(self) -> None:
        client = dispatcher(context=seed_context())
        result = client.dispatch_line("export")
        assert result.ok
        assert result.payload["format"] == "table"
        assert "Kickoff" in str(result.payload["text"])

    def test_json(self) -> None:
        client = dispatcher(context=seed_context())
        result = client.dispatch_line("export --format json --kind finding")
        text = str(result.payload["text"])
        assert text.startswith("[")
        assert '"severity":"high"' in text

    def test_unknown_kind_direct(self) -> None:
        result = dispatcher().dispatch(
            Invocation(command="export", flags=(FlagValue("kind", "ghost"),))
        )
        assert result.issues[0].code == "invalid_state"


class TestMacroRun:
    def test_run(self) -> None:
        client = dispatcher(context=seed_context())
        macro = MacroDefinition(
            name="triage",
            summary="Triage",
            steps=("note.show note-0001", "note.tag note-0001 --tag triaged"),
            variables=(),
        )
        client.set_macros({"triage": macro})
        result = client.dispatch_line("macro.run triage", dry_run=False)
        assert result.ok
        assert result.payload["count"] == 2
        assert client.context.note("note-0001").tags == ("admin", "triaged")  # type: ignore[union-attr]

    def test_unknown_macro(self) -> None:
        result = dispatcher().dispatch_line("macro.run ghost")
        assert result.issues[0].code == "resource_not_found"

    def test_macro_failure_marks_error(self) -> None:
        client = dispatcher()
        macro = MacroDefinition(name="bad", summary="Bad", steps=("note.show note-9999",))
        client.set_macros({"bad": macro})
        result = client.dispatch_line("macro.run bad")
        assert not result.ok
        assert result.payload["count"] == 1

    def test_macro_with_bindings(self) -> None:
        client = dispatcher(context=seed_context())
        macro = MacroDefinition(
            name="show",
            summary="Show",
            steps=("note.show ${target}",),
            variables=(MacroVariable(name="target"),),
        )
        client.set_macros({"show": macro})
        result = client.dispatch_line("macro.run show --set target=note-0002")
        assert result.ok
        assert result.payload["bindings"] == {"target": "note-0002"}

    def test_macro_cycle(self) -> None:
        client = dispatcher()
        a = MacroDefinition(name="a", summary="A", steps=("macro.run b",))
        b = MacroDefinition(name="b", summary="B", steps=("macro.run a",))
        client.set_macros({"a": a, "b": b})
        result = client.dispatch_line("macro.run a")
        assert not result.ok
        assert any(entry.code == "macro_cycle" for entry in result.issues)

    def test_invalid_binding_reported(self) -> None:
        client = dispatcher(context=seed_context())
        macro = MacroDefinition(name="m", summary="M", steps=("note.show note-0001",))
        client.set_macros({"m": macro})
        result = client.dispatch_line("macro.run m --set broken")
        assert result.payload["binding_issues"]  # type: ignore[index]


class TestSnapshotType:
    def test_frozen(self) -> None:
        snapshot = ContextSnapshot()
        with pytest.raises(FrozenInstanceError):
            snapshot.next_note = 2  # type: ignore[misc]

    def test_as_dict(self) -> None:
        payload = seed_context().snapshot().as_dict()
        assert len(payload["notes"]) == 2  # type: ignore[arg-type]
        assert payload["next_note"] == 3
