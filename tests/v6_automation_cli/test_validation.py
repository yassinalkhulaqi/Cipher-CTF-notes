"""Tests for structured validation helpers."""

from __future__ import annotations

from redscribe.v6.automation_cli.dispatch import ContextSnapshot, Finding, Note, seed_context
from redscribe.v6.automation_cli.registry import CommandRegistry
from redscribe.v6.automation_cli.types import (
    CommandSpec,
    ExampleSpec,
    FlagSpec,
    FlagType,
    FlagValue,
    Invocation,
    MacroDefinition,
    MacroVariable,
    PositionalSpec,
    ValidationIssue,
)
from redscribe.v6.automation_cli.validation import (
    ValidationReport,
    issue,
    validate_command_spec,
    validate_context,
    validate_flag_values,
    validate_invocation,
    validate_macro,
    validate_macros,
    validate_script,
)


def registry() -> CommandRegistry:
    commands = CommandRegistry()
    commands.register(
        CommandSpec(
            name="note.create",
            summary="Create",
            positionals=(PositionalSpec(name="title"),),
            flags=(
                FlagSpec(name="tag", short="t", repeatable=True),
                FlagSpec(name="format", type=FlagType.CHOICE, choices=("json", "table")),
            ),
            examples=(ExampleSpec("note.create Hello"),),
        )
    )
    commands.register(
        CommandSpec(
            name="note.show",
            summary="Show",
            positionals=(PositionalSpec(name="id"),),
        )
    )
    return commands


class TestReport:
    def test_empty(self) -> None:
        report = ValidationReport()
        assert report.ok
        assert report.issues == ()
        assert report.first() is None
        assert report.codes() == ()
        assert report.as_dict() == {"ok": True, "count": 0, "issues": []}

    def test_accumulates(self) -> None:
        report = ValidationReport()
        report.error("a", "first", "p.1").add(ValidationIssue(code="b", message="second"))
        assert not report.ok
        assert report.codes() == ("a", "b")
        assert report.first() is not None
        assert report.first().message == "first"  # type: ignore[union-attr]
        assert report.at("p.1")[0].code == "a"

    def test_extend_merge_of(self) -> None:
        left = ValidationReport.of([issue("a", "one")])
        right = ValidationReport().error("b", "two")
        left.merge(right)
        assert left.codes() == ("a", "b")
        assert ValidationReport.of([]).ok

    def test_as_error(self) -> None:
        report = ValidationReport().error("bad", "Broke")
        payload = report.as_error("custom")
        assert payload["code"] == "custom"
        assert payload["message"] == "Broke"
        assert payload["issues"][0]["code"] == "bad"  # type: ignore[index]

    def test_as_error_defaults(self) -> None:
        payload = ValidationReport().as_error()
        assert payload["code"] == "validation_failed"
        assert payload["message"] == "Validation failed"


class TestCommandSpec:
    def test_clean(self) -> None:
        spec = registry().require("note.create")
        assert validate_command_spec(spec, registry()).ok

    def test_without_registry_skips_examples(self) -> None:
        spec = CommandSpec(
            name="x",
            summary="X",
            examples=(ExampleSpec("x"),),
        )
        assert validate_command_spec(spec).ok

    def test_required_repeatable_is_allowed(self) -> None:
        spec = CommandSpec(
            name="x",
            summary="X",
            flags=(FlagSpec(name="a", required=True, repeatable=True),),
        )
        assert validate_command_spec(spec).ok

    def test_optional_before_required(self) -> None:
        spec = CommandSpec(
            name="x",
            summary="X",
            positionals=(
                PositionalSpec(name="a", required=False),
                PositionalSpec(name="b"),
            ),
        )
        report = validate_command_spec(spec)
        assert report.codes() == ("invalid_value",)
        assert report.first().path == "commands.x.arguments.b"  # type: ignore[union-attr]

    def test_bad_example(self) -> None:
        spec = CommandSpec(
            name="x",
            summary="X",
            examples=(ExampleSpec("ghost.command"),),
        )
        commands = CommandRegistry()
        commands.register(spec)
        report = validate_command_spec(spec, commands)
        assert report.codes() == ("unknown_command",)
        assert report.first().path.startswith("commands.x.examples.0")  # type: ignore[union-attr]


class TestInvocation:
    def test_clean(self) -> None:
        spec = registry().require("note.create")
        invocation = Invocation(command="note.create", positionals=("T",))
        assert validate_invocation(invocation, spec).ok

    def test_wrong_command(self) -> None:
        spec = registry().require("note.create")
        invocation = Invocation(command="note.list")
        report = validate_invocation(invocation, spec)
        assert report.codes()[0] == "invalid_value"
        assert "missing_field" in report.codes()

    def test_unknown_flag(self) -> None:
        spec = registry().require("note.create")
        invocation = Invocation(
            command="note.create", positionals=("T",), flags=(FlagValue("nope", 1),)
        )
        assert validate_invocation(invocation, spec).codes() == ("unknown_field",)

    def test_invalid_flag_value(self) -> None:
        spec = registry().require("note.create")
        invocation = Invocation(
            command="note.create",
            positionals=("T",),
            flags=(FlagValue("format", "yaml"),),
        )
        assert validate_invocation(invocation, spec).codes() == ("invalid_value",)

    def test_missing_required_flag(self) -> None:
        spec = CommandSpec(
            name="x",
            summary="X",
            flags=(FlagSpec(name="tag", required=True),),
        )
        report = validate_invocation(Invocation(command="x", flags=()), spec)
        assert report.codes() == ("missing_field",)

    def test_missing_positionals(self) -> None:
        spec = registry().require("note.create")
        report = validate_invocation(Invocation(command="note.create"), spec)
        assert report.codes() == ("missing_field",)

    def test_too_many_positionals(self) -> None:
        spec = registry().require("note.create")
        report = validate_invocation(
            Invocation(command="note.create", positionals=("a", "b")), spec
        )
        assert report.codes() == ("invalid_value",)

    def test_positional_choice(self) -> None:
        spec = CommandSpec(
            name="x",
            summary="X",
            positionals=(PositionalSpec(name="kind", type=FlagType.CHOICE, choices=("a",)),),
        )
        report = validate_invocation(Invocation(command="x", positionals=("z",)), spec)
        assert report.codes() == ("invalid_value",)


class TestMacroValidation:
    def test_clean(self) -> None:
        definition = MacroDefinition(name="m", summary="M", steps=("note.show note-0001",))
        assert validate_macro(definition, registry()).ok

    def test_undeclared_variable(self) -> None:
        definition = MacroDefinition(name="m", summary="M", steps=("note.show ${x}",))
        report = validate_macro(definition)
        assert report.codes() == ("unknown_variable",)

    def test_parse_failure_with_registry(self) -> None:
        definition = MacroDefinition(name="m", summary="M", steps=("ghost.command",))
        report = validate_macro(definition, registry())
        assert "unknown_command" in report.codes()

    def test_comment_only_step_is_empty(self) -> None:
        definition = MacroDefinition(name="m", summary="M", steps=("# only a comment",))
        report = validate_macro(definition, registry())
        assert report.codes() == ("empty_command",)

    def test_variable_sample_uses_default(self) -> None:
        definition = MacroDefinition(
            name="m",
            summary="M",
            steps=("note.show ${target}",),
            variables=(MacroVariable(name="target", default="note-0001"),),
        )
        assert validate_macro(definition, registry()).ok

    def test_macros_key_mismatch(self) -> None:
        definition = MacroDefinition(name="other", summary="M", steps=("note.show x",))
        report = validate_macros({"m": definition})
        assert report.codes() == ("invalid_value",)

    def test_macros_cycle(self) -> None:
        a = MacroDefinition(name="a", summary="A", steps=("macro.run b",))
        b = MacroDefinition(name="b", summary="B", steps=("macro.run a",))
        report = validate_macros({"a": a, "b": b})
        assert "macro_cycle" in report.codes()


class TestScript:
    def test_clean(self) -> None:
        assert validate_script("note.create A; note.create B", registry()).ok

    def test_paths_are_anchored(self) -> None:
        report = validate_script("note.create A; nope", registry())
        assert report.codes() == ("unknown_command",)
        assert report.first().path.startswith("script.1")  # type: ignore[union-attr]


class TestContext:
    def test_seed_is_valid(self) -> None:
        assert validate_context(seed_context().snapshot()).ok

    def test_wrong_type(self) -> None:
        assert validate_context({}).codes() == ("invalid_value",)

    def test_bad_severity(self) -> None:
        snapshot = ContextSnapshot(
            findings=(Finding(id="finding-0001", title="x", severity="urgent"),)
        )
        assert validate_context(snapshot).codes() == ("invalid_value",)

    def test_missing_note_reference(self) -> None:
        snapshot = ContextSnapshot(
            findings=(Finding(id="finding-0001", title="x", note="note-9999"),)
        )
        assert validate_context(snapshot).codes() == ("missing_field",)

    def test_duplicate_tags(self) -> None:
        snapshot = ContextSnapshot(notes=(Note(id="note-0001", title="x", tags=("a", "a")),))
        assert validate_context(snapshot).codes() == ("duplicate",)

    def test_bad_note_id(self) -> None:
        snapshot = ContextSnapshot(notes=(Note(id="bad", title="x"),))
        assert validate_context(snapshot).codes() == ("invalid_value",)

    def test_bad_counters(self) -> None:
        snapshot = ContextSnapshot(next_note=0)
        assert validate_context(snapshot).codes() == ("invalid_value",)


class TestFlagValues:
    def test_clean(self) -> None:
        spec = registry().require("note.create")
        assert validate_flag_values(spec, {"tag": ["a", "b"], "format": "json"}).ok

    def test_unknown(self) -> None:
        spec = registry().require("note.create")
        assert validate_flag_values(spec, {"nope": 1}).codes() == ("unknown_field",)

    def test_invalid(self) -> None:
        spec = registry().require("note.create")
        assert validate_flag_values(spec, {"format": "yaml"}).codes() == ("invalid_value",)

    def test_integer(self) -> None:
        spec = CommandSpec(
            name="x",
            summary="X",
            flags=(FlagSpec(name="limit", type=FlagType.INTEGER),),
        )
        report = validate_flag_values(spec, {"limit": "many"})
        assert report.codes() == ("invalid_value",)
