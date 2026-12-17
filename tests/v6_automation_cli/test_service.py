"""Tests for the automation service facade."""

from __future__ import annotations

import pytest

from redscribe.v6.automation_cli.dispatch import SimulatedContext
from redscribe.v6.automation_cli.registry import CommandRegistry
from redscribe.v6.automation_cli.service import (
    AutomationError,
    AutomationService,
    DispatchReport,
    create_service,
)
from redscribe.v6.automation_cli.types import (
    Alignment,
    CommandSpec,
    MacroDefinition,
    MacroVariable,
    OutputFormat,
)


def service() -> AutomationService:
    return AutomationService()


def macro(name: str = "triage", step: str = "note.show note-0001") -> MacroDefinition:
    return MacroDefinition(
        name=name,
        summary="Triage a note",
        steps=(step,),
        variables=(MacroVariable(name="target", default="note-0001"),),
    )


class TestConstruction:
    def test_defaults(self) -> None:
        client = service()
        assert len(client) >= 10
        assert client.registry.resolve("note.create") is not None
        assert client.context_snapshot().notes

    def test_custom_registry_is_kept(self) -> None:
        registry = CommandRegistry()
        registry.register(CommandSpec(name="custom.cmd", summary="Custom"))
        client = AutomationService(registry=registry)
        assert client.registry.resolve("custom.cmd") is not None
        assert client.registry.resolve("note.create") is not None

    def test_create_service(self) -> None:
        assert create_service().commands()
        with pytest.raises(AutomationError, match="role"):
            create_service(role="  ")

    def test_initial_macros(self) -> None:
        client = AutomationService(macros={"m": macro("m")})
        assert [entry.name for entry in client.macros] == ["m"]

    def test_custom_context(self) -> None:
        client = AutomationService(context=SimulatedContext())
        assert client.context_snapshot().notes == ()


class TestQueries:
    def test_commands_sorted(self) -> None:
        names = [spec.name for spec in service().commands()]
        assert names == sorted(names)

    def test_command_by_alias(self) -> None:
        client = service()
        assert client.command("nc").name == "note.create"

    def test_unknown_command(self) -> None:
        with pytest.raises(AutomationError, match="Unknown command"):
            service().command("ghost")

    def test_search(self) -> None:
        matches = service().search_commands("note")
        assert matches
        assert all(match.score > 0 for match in matches)

    def test_tokenize_and_parse(self) -> None:
        client = service()
        assert len(client.tokenize("note.list")) == 1
        assert client.parse("note.list").ok
        assert not client.parse("ghost").ok

    def test_parse_script(self) -> None:
        results = service().parse_script("note.list; note.create T")
        assert len(results) == 2
        assert all(result.ok for result in results)


class TestFormatting:
    def test_every_format(self) -> None:
        client = service()
        for output_format in OutputFormat:
            text = client.format(("a", "b"), (("1", "2"),), output_format)
            assert "1" in text

    def test_alignment_and_width(self) -> None:
        text = service().format(
            ("n",),
            (("1234",),),
            OutputFormat.TABLE,
            align=(Alignment.RIGHT,),
            max_width=10,
        )
        assert "1234" in text

    def test_invalid_rows(self) -> None:
        with pytest.raises(ValueError, match="cells for"):
            service().format(("a", "b"), (("1",),))


class TestHelp:
    def test_overview(self) -> None:
        text = service().help()
        assert "note.create" in text
        assert "automation command reference" in text

    def test_command(self) -> None:
        text = service().help("note.create")
        assert "Usage: redscribe note.create" in text

    def test_page(self) -> None:
        page = service().help_page("note.create")
        assert page.usage.startswith("redscribe note.create")
        overview = service().help_page()
        assert overview.sections

    def test_unknown(self) -> None:
        with pytest.raises(AutomationError):
            service().help("ghost")


class TestCompletion:
    def test_commands(self) -> None:
        values = [entry.value for entry in service().complete("note.")]
        assert "note.create" in values

    def test_choices(self) -> None:
        values = [entry.value for entry in service().complete("export --format ")]
        assert values == ["csv", "json", "markdown", "plain", "table"]


class TestMacros:
    def test_define_and_delete(self) -> None:
        client = service()
        revision = client.define_macro(macro())
        assert revision.revision == 1
        assert client.macro("triage") == macro()
        assert client.delete_macro("triage") is not None
        assert client.delete_macro("triage") is None
        assert client.macros == ()

    def test_define_from_mapping(self) -> None:
        client = service()
        client.define_macro({"name": "m", "summary": "M", "steps": ["note.list"]})
        assert client.macro("m").steps == ("note.list",)

    def test_define_invalid(self) -> None:
        client = service()
        with pytest.raises(AutomationError):
            client.define_macro(MacroDefinition(name="m", summary="M", steps=("ghost.command",)))

    def test_define_duplicate_replaces(self) -> None:
        client = service()
        client.define_macro(macro(step="note.list"))
        client.define_macro(macro(step="note.show note-0001"))
        assert client.macro("triage").steps == ("note.show note-0001",)

    def test_expand(self) -> None:
        client = service()
        client.define_macro(macro())
        expansion = client.expand_macro("triage")
        assert expansion.ok
        assert expansion.invocations[0].command == "note.show"

    def test_expand_with_bindings(self) -> None:
        client = service()
        definition = MacroDefinition(
            name="m",
            summary="M",
            steps=("note.show ${target}",),
            variables=(MacroVariable(name="target"),),
        )
        client.define_macro(definition)
        expansion = client.expand_macro("m", {"target": "note-0002"})
        assert expansion.invocations[0].positionals == ("note-0002",)

    def test_expand_missing(self) -> None:
        with pytest.raises(Exception, match="Unknown macro"):
            service().expand_macro("ghost")


class TestDispatch:
    def test_dry_run(self) -> None:
        client = service()
        before = client.context_snapshot()
        result = client.dispatch("note.create New")
        assert result.ok
        assert result.dry_run
        assert client.context_snapshot() == before

    def test_apply(self) -> None:
        client = service()
        result = client.dispatch("note.create New", dry_run=False)
        assert result.ok
        assert client.context_snapshot().notes[-1].title == "New"

    def test_dispatch_invocation(self) -> None:
        client = service()
        parsed = client.parse("note.list")
        assert parsed.invocation is not None
        assert client.dispatch(parsed.invocation).ok

    def test_dispatch_invalid_source(self) -> None:
        with pytest.raises(AutomationError, match="source"):
            service().dispatch(3)  # type: ignore[arg-type]

    def test_run_script(self) -> None:
        client = service()
        results = client.run_script("note.create A; note.create B", dry_run=False)
        assert len(results) == 2
        assert all(result.ok for result in results)

    def test_dispatch_report(self) -> None:
        client = service()
        report = client.dispatch_report("note.list")
        assert isinstance(report, DispatchReport)
        assert report.ok
        assert report.issues() == ()
        payload = report.as_dict()
        assert payload["ok"] is True
        assert "context" in payload

    def test_dispatch_report_failure(self) -> None:
        report = service().dispatch_report("note.show note-9999")
        assert not report.ok
        assert report.issues()

    def test_reset_context(self) -> None:
        client = service()
        client.dispatch("note.delete note-0001", dry_run=False)
        changed = client.context_snapshot()
        restored = client.reset_context()
        assert restored != changed
        assert len(restored.notes) == 2

    def test_reset_with_custom_context(self) -> None:
        client = service()
        snapshot = client.reset_context(SimulatedContext())
        assert snapshot.notes == ()


class TestValidation:
    def test_default_service_is_valid(self) -> None:
        report = service().validate()
        assert report.ok, report.issues

    def test_script_validation(self) -> None:
        assert service().validate_script("note.list; note.create T").ok
        report = service().validate_script("ghost")
        assert not report.ok

    def test_invalid_macro_is_reported(self) -> None:
        client = service()
        client.store.put(MacroDefinition(name="broken", summary="Broken", steps=("ghost.command",)))
        report = client.validate()
        assert not report.ok
        assert any(entry.path.startswith("macros.broken") for entry in report.issues)


class TestHealthAndSnapshot:
    def test_health(self) -> None:
        report = service().health()
        assert report["status"] == "ok"
        assert report["version"] == "6.0"
        assert report["commands"] >= 10
        assert report["notes"] == 2

    def test_describe(self) -> None:
        manifest = service().describe()
        assert manifest["version"] == "6.0"
        assert "note.create" in manifest["commands"]  # type: ignore[operator]
        assert "json" in manifest["formats"]  # type: ignore[operator]
        assert manifest["context"] == "simulated"

    def test_snapshot_round_trip(self) -> None:
        client = service()
        client.define_macro(macro())
        client.dispatch("note.create Extra", dry_run=False)
        snapshot = client.snapshot()
        other = service()
        count = other.restore(snapshot)
        assert count == 1
        assert other.macro("triage") == macro()
        assert other.context_snapshot() == client.context_snapshot()

    def test_restore_rejects_tampering(self) -> None:
        snapshot = service().snapshot()
        snapshot["version"] = "0.0"
        with pytest.raises(AutomationError, match="checksum"):
            service().restore(snapshot)

    def test_restore_rejects_non_mapping(self) -> None:
        with pytest.raises(AutomationError, match="must be a mapping"):
            service().restore([])

    def test_restore_rejects_bad_context(self) -> None:
        from redscribe.v6.automation_cli.types import checksum

        payload = {"version": "6.0", "macros": {}, "context": 3}
        with pytest.raises(AutomationError, match="context"):
            service().restore({**payload, "checksum": checksum(payload)})
