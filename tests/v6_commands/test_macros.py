"""Tests for macro validation, expansion and cycle detection."""

from __future__ import annotations

import pytest

from redscribe.v6.commands.macros import (
    MacroError,
    MacroRegistry,
    ResolvedStep,
)
from redscribe.v6.commands.types import (
    CommandArgument,
    CommandDefinition,
    HandlerDescriptor,
    MacroDefinition,
    MacroStep,
)


def command(
    command_id: str,
    *,
    arguments: tuple[str, ...] = (),
    macro_target: str = "",
) -> CommandDefinition:
    handler = (
        HandlerDescriptor(kind="macro", target=macro_target)
        if macro_target
        else HandlerDescriptor(kind="service", target=command_id)
    )
    return CommandDefinition(
        id=command_id,
        title=command_id.replace(".", " ").title(),
        arguments=tuple(CommandArgument(name=name) for name in arguments),
        handler=handler,
    )


def commands() -> dict[str, CommandDefinition]:
    return {
        "note.create": command("note.create", arguments=("title",)),
        "note.search": command("note.search", arguments=("query",)),
        "editor.focus": command("editor.focus"),
        "run.alpha": command("run.alpha", macro_target="alpha"),
        "run.beta": command("run.beta", macro_target="beta"),
    }


def macro(name: str = "triage", **overrides: object) -> MacroDefinition:
    values: dict[str, object] = {
        "name": name,
        "title": "Triage",
        "steps": (MacroStep(command_id="note.create", arguments={"title": "x"}),),
        "inputs": (),
    }
    values.update(overrides)
    return MacroDefinition(**values)  # type: ignore[arg-type]


class TestRegistry:
    def test_register_and_lookup(self) -> None:
        registry = MacroRegistry()
        assert len(registry) == 0
        registry.add(macro())
        assert len(registry) == 1
        assert registry.get("triage") is not None
        assert registry.require("triage").title == "Triage"
        assert registry.names() == ("triage",)
        assert len(registry.all()) == 1

    def test_duplicate(self) -> None:
        registry = MacroRegistry()
        registry.add(macro())
        with pytest.raises(MacroError, match="already registered"):
            registry.add(macro())

    def test_replace(self) -> None:
        registry = MacroRegistry()
        registry.add(macro())
        replaced = registry.register(macro(title="New"), replace=True)
        assert replaced.title == "New"
        assert registry.require("triage").title == "New"

    def test_remove(self) -> None:
        registry = MacroRegistry()
        registry.add(macro())
        assert registry.remove("triage")
        assert not registry.remove("triage")

    def test_require_unknown(self) -> None:
        with pytest.raises(MacroError, match="Unknown macro"):
            MacroRegistry().require("missing")

    def test_register_rejects_non_macro(self) -> None:
        with pytest.raises(MacroError, match="MacroDefinition"):
            MacroRegistry().register("nope")  # type: ignore[arg-type]

    def test_snapshot_round_trip(self) -> None:
        registry = MacroRegistry()
        registry.add(macro())
        snapshot = registry.snapshot()
        restored = MacroRegistry()
        restored.restore(snapshot)
        assert restored.all() == registry.all()

    def test_restore_rejects_duplicates(self) -> None:
        entry = macro().as_dict()
        with pytest.raises(MacroError, match="Duplicate"):
            MacroRegistry().restore({"macros": [entry, entry]})

    def test_restore_rejects_bad_shape(self) -> None:
        with pytest.raises(MacroError, match="mapping"):
            MacroRegistry().restore([])  # type: ignore[arg-type]
        with pytest.raises(MacroError, match="sequence"):
            MacroRegistry().restore({"macros": "nope"})
        with pytest.raises(MacroError, match="mappings"):
            MacroRegistry().restore({"macros": [3]})


class TestValidation:
    def test_valid_macro(self) -> None:
        assert MacroRegistry().validate(macro(), commands()) == ()

    def test_unknown_command(self) -> None:
        issues = MacroRegistry().validate(
            macro(steps=(MacroStep(command_id="missing.cmd"),)),
            commands(),
        )
        assert issues[0].code == "macro_unknown_command"

    def test_unknown_argument(self) -> None:
        issues = MacroRegistry().validate(
            macro(steps=(MacroStep(command_id="note.create", arguments={"bogus": "x"}),)),
            commands(),
        )
        assert issues[0].code == "macro_bad_reference"
        assert issues[0].path.endswith("arguments.bogus")

    def test_unknown_input(self) -> None:
        issues = MacroRegistry().validate(
            macro(
                steps=(MacroStep(command_id="note.create", arguments={"title": "$input.query"}),),
                inputs=("title",),
            ),
            commands(),
        )
        assert issues[0].code == "macro_unknown_input"

    def test_malformed_template(self) -> None:
        issues = MacroRegistry().validate(
            macro(
                steps=(
                    MacroStep(command_id="note.create", arguments={"title": "$input.bad-name"}),
                ),
            ),
            commands(),
        )
        assert issues[0].code == "macro_invalid_template"

    def test_step_reference_to_future_step(self) -> None:
        issues = MacroRegistry().validate(
            macro(
                steps=(
                    MacroStep(command_id="note.create", arguments={"title": "${step1.title}"}),
                    MacroStep(command_id="note.search", arguments={"query": "${step2.query}"}),
                ),
            ),
            commands(),
        )
        assert issues[0].code == "macro_bad_reference"

    def test_step_reference_to_missing_argument(self) -> None:
        issues = MacroRegistry().validate(
            macro(
                steps=(
                    MacroStep(command_id="note.create", arguments={"title": "x"}),
                    MacroStep(command_id="note.search", arguments={"query": "${step1.query}"}),
                ),
            ),
            commands(),
        )
        assert issues[0].code == "macro_bad_reference"

    def test_macro_command_inputs_are_allowed(self) -> None:
        registry = MacroRegistry()
        registry.add(
            macro(
                "beta",
                inputs=("title",),
                steps=(MacroStep(command_id="note.create", arguments={"title": "$input.title"}),),
            )
        )
        issues = registry.validate(
            macro("alpha", steps=(MacroStep(command_id="run.beta", arguments={"title": "x"}),)),
            commands(),
        )
        assert issues == ()


class TestExpansion:
    def test_literal_arguments(self) -> None:
        registry = MacroRegistry()
        registry.add(macro())
        resolved = registry.expand("triage", commands=commands())
        assert resolved == (
            ResolvedStep(step=1, command_id="note.create", arguments={"title": "x"}),
        )

    def test_input_substitution(self) -> None:
        registry = MacroRegistry()
        registry.add(
            macro(
                steps=(MacroStep(command_id="note.create", arguments={"title": "$input.title"}),),
                inputs=("title",),
            )
        )
        resolved = registry.expand("triage", {"title": "Roadmap"}, commands())
        assert resolved[0].arguments == {"title": "Roadmap"}

    def test_step_substitution(self) -> None:
        registry = MacroRegistry()
        registry.add(
            macro(
                steps=(
                    MacroStep(command_id="note.create", arguments={"title": "Chapter"}),
                    MacroStep(command_id="note.search", arguments={"query": "${step1.title}"}),
                )
            )
        )
        resolved = registry.expand("triage", commands=commands())
        assert resolved[1].arguments == {"query": "Chapter"}

    def test_missing_input(self) -> None:
        registry = MacroRegistry()
        registry.add(
            macro(
                steps=(MacroStep(command_id="note.create", arguments={"title": "$input.title"}),),
                inputs=("title",),
            )
        )
        with pytest.raises(MacroError, match="Missing macro input"):
            registry.expand("triage", commands=commands())

    def test_unknown_input(self) -> None:
        registry = MacroRegistry()
        registry.add(macro())
        with pytest.raises(MacroError, match="Unknown macro inputs"):
            registry.expand("triage", {"bogus": "x"}, commands())

    def test_bad_step_reference(self) -> None:
        registry = MacroRegistry()
        registry.add(
            macro(
                steps=(MacroStep(command_id="note.search", arguments={"query": "${step1.title}"}),)
            )
        )
        with pytest.raises(MacroError, match="earlier step"):
            registry.expand("triage", commands=commands())

    def test_nested_macro_expands(self) -> None:
        registry = MacroRegistry()
        registry.add(
            macro(
                "beta",
                steps=(MacroStep(command_id="note.create", arguments={"title": "nested"}),),
            )
        )
        registry.add(macro("alpha", steps=(MacroStep(command_id="run.beta"),)))
        resolved = registry.expand("alpha", commands=commands())
        assert [step.command_id for step in resolved] == ["note.create"]
        assert resolved[0].arguments == {"title": "nested"}

    def test_depth_guard(self) -> None:
        registry = MacroRegistry()
        registry.add(macro("alpha", steps=(MacroStep(command_id="run.alpha"),)))
        with pytest.raises(MacroError, match="depth"):
            registry.expand("alpha", commands=commands())

    def test_registry_check_rejects_unknown_nested_command(self) -> None:
        registry = MacroRegistry()
        registry.add(macro("alpha", steps=(MacroStep(command_id="missing.cmd"),)))
        with pytest.raises(MacroError, match="Unknown macro step command"):
            registry.expand("alpha", commands=commands())

    def test_resolved_step_as_dict(self) -> None:
        step = ResolvedStep(step=1, command_id="a.b", arguments={"x": "y"}, label="One")
        assert step.as_dict() == {
            "step": 1,
            "command_id": "a.b",
            "arguments": {"x": "y"},
            "label": "One",
        }


class TestCycles:
    def test_two_macro_cycle(self) -> None:
        registry = MacroRegistry()
        registry.add(macro("alpha", steps=(MacroStep(command_id="run.beta"),)))
        registry.add(macro("beta", steps=(MacroStep(command_id="run.alpha"),)))
        assert registry.cycles(commands()) == (("alpha", "beta"),)

    def test_self_cycle(self) -> None:
        registry = MacroRegistry()
        registry.add(macro("alpha", steps=(MacroStep(command_id="run.alpha"),)))
        assert registry.cycles(commands()) == (("alpha",),)

    def test_no_cycle(self) -> None:
        registry = MacroRegistry()
        registry.add(macro("alpha", steps=(MacroStep(command_id="run.beta"),)))
        registry.add(macro("beta", steps=(MacroStep(command_id="note.create"),)))
        assert registry.cycles(commands()) == ()

    def test_cycle_error_is_issue(self) -> None:
        error = MacroError("macro_cycle", "loop", "alpha")
        issue = error.as_issue()
        assert issue.code == "macro_cycle"
        assert issue.path == "macro.alpha"
