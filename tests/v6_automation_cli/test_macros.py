"""Tests for macro substitution, validation and expansion."""

from __future__ import annotations

import pytest

from redscribe.v6.automation_cli.macros import (
    binding_map,
    expand_macro,
    macro_references,
    parse_binding,
    referenced_variables,
    resolve_bindings,
    substitute_variables,
    validate_macro,
    validate_macro_set,
)
from redscribe.v6.automation_cli.registry import CommandRegistry
from redscribe.v6.automation_cli.types import (
    MAX_MACRO_DEPTH,
    CommandSpec,
    FlagSpec,
    MacroDefinition,
    MacroVariable,
    PositionalSpec,
)


def registry() -> CommandRegistry:
    commands = CommandRegistry()
    commands.register(
        CommandSpec(
            name="note.show",
            summary="Show a note",
            positionals=(PositionalSpec(name="id"),),
        )
    )
    commands.register(
        CommandSpec(
            name="note.tag",
            summary="Tag a note",
            positionals=(PositionalSpec(name="id"),),
        )
    )
    commands.register(
        CommandSpec(
            name="macro.run",
            summary="Run a macro",
            positionals=(PositionalSpec(name="name"),),
            flags=(FlagSpec(name="set", repeatable=True),),
        )
    )
    return commands


def macro(
    name: str = "triage", steps: tuple[str, ...] = ("note.show note-0001",)
) -> MacroDefinition:
    return MacroDefinition(name=name, summary="Triage", steps=steps)


class TestReferences:
    def test_variables(self) -> None:
        assert referenced_variables("$a ${b} $a $$ $") == ("a", "b")

    def test_macros(self) -> None:
        definition = macro(
            steps=("macro.run child", "note.show x", "macro.run child", "macro.run other")
        )
        assert macro_references(definition) == ("child", "other")

    def test_no_references(self) -> None:
        assert macro_references(macro()) == ()


class TestSubstitution:
    def test_braced_and_bare(self) -> None:
        text, issues = substitute_variables(
            "note.show ${target} $other", {"target": "n1", "other": "n2"}
        )
        assert text == "note.show n1 n2"
        assert issues == ()

    def test_dollar_escape(self) -> None:
        text, issues = substitute_variables("cost $$5", {})
        assert text == "cost $5"
        assert issues == ()

    def test_lone_dollar(self) -> None:
        text, issues = substitute_variables("a $ b", {})
        assert text == "a $ b"
        assert issues == ()

    def test_unknown_variable(self) -> None:
        text, issues = substitute_variables("note.show ${missing}", {})
        assert text == "note.show ${missing}"
        assert len(issues) == 1
        assert issues[0].code == "unknown_variable"
        assert issues[0].path == "variables.missing"

    def test_adjacent_variables(self) -> None:
        text, _ = substitute_variables("${a}${b}", {"a": "1", "b": "2"})
        assert text == "12"


class TestBindings:
    def test_parse_binding(self) -> None:
        assert parse_binding("target=note-1") == ("target", "note-1")
        assert parse_binding("target=a=b") == ("target", "a=b")
        assert parse_binding("broken") is None
        assert parse_binding("1bad=x") is None

    def test_binding_map(self) -> None:
        bindings, issues = binding_map(["a=1", "broken", "b=2"])
        assert bindings == {"a": "1", "b": "2"}
        assert len(issues) == 1
        assert issues[0].code == "invalid_binding"

    def test_resolve_defaults(self) -> None:
        definition = MacroDefinition(
            name="m",
            summary="x",
            steps=("note.show x",),
            variables=(MacroVariable(name="a", default="1"), MacroVariable(name="b")),
        )
        bindings, issues = resolve_bindings(definition, {"b": "2"})
        assert bindings == {"a": "1", "b": "2"}
        assert issues == ()

    def test_resolve_missing(self) -> None:
        definition = MacroDefinition(
            name="m",
            summary="x",
            steps=("note.show x",),
            variables=(MacroVariable(name="a"),),
        )
        bindings, issues = resolve_bindings(definition, {})
        assert bindings == {}
        assert issues[0].code == "missing_variable"

    def test_resolve_unknown(self) -> None:
        _, issues = resolve_bindings(macro(), {"nope": "1"})
        assert issues[0].code == "unknown_binding"


class TestValidation:
    def test_clean(self) -> None:
        assert validate_macro(macro()) == ()

    def test_undeclared_variable(self) -> None:
        definition = macro(steps=("note.show ${missing}",))
        issues = validate_macro(definition)
        assert len(issues) == 1
        assert issues[0].code == "unknown_variable"
        assert issues[0].path == "triage.steps.0"

    def test_declared_variable(self) -> None:
        definition = MacroDefinition(
            name="m",
            summary="x",
            steps=("note.show ${target}",),
            variables=(MacroVariable(name="target"),),
        )
        assert validate_macro(definition) == ()

    def test_set_cycle(self) -> None:
        a = macro(name="a", steps=("macro.run b",))
        b = macro(name="b", steps=("macro.run a",))
        issues = validate_macro_set({"a": a, "b": b})
        assert any(entry.code == "macro_cycle" for entry in issues)
        assert any("a -> b -> a" in entry.message for entry in issues)

    def test_set_self_cycle(self) -> None:
        a = macro(name="a", steps=("macro.run a",))
        issues = validate_macro_set({"a": a})
        assert any(entry.code == "macro_cycle" for entry in issues)

    def test_set_acyclic(self) -> None:
        a = macro(name="a", steps=("macro.run b",))
        b = macro(name="b", steps=("note.show x",))
        assert validate_macro_set({"a": a, "b": b}) == ()

    def test_set_missing_reference_is_fine(self) -> None:
        a = macro(name="a", steps=("macro.run ghost",))
        assert validate_macro_set({"a": a}) == ()


class TestExpansion:
    def test_simple(self) -> None:
        expansion = expand_macro(macro(), {}, registry())
        assert expansion.ok
        assert len(expansion.invocations) == 1
        assert expansion.invocations[0].command == "note.show"
        assert expansion.invocations[0].positionals == ("note-0001",)

    def test_variables(self) -> None:
        definition = MacroDefinition(
            name="m",
            summary="x",
            steps=("note.tag ${target}",),
            variables=(MacroVariable(name="target"),),
        )
        expansion = expand_macro(definition, {"target": "note-0009"}, registry())
        assert expansion.ok
        assert expansion.invocations[0].positionals == ("note-0009",)

    def test_nested_macro(self) -> None:
        child = macro(name="child", steps=("note.show note-0002",))
        parent = macro(name="parent", steps=("macro.run child", "note.show note-0001"))
        expansion = expand_macro(parent, {}, registry(), macros={"child": child, "parent": parent})
        assert expansion.ok
        assert [entry.positionals for entry in expansion.invocations] == [
            ("note-0002",),
            ("note-0001",),
        ]

    def test_nested_bindings(self) -> None:
        child = MacroDefinition(
            name="child",
            summary="x",
            steps=("note.show ${target}",),
            variables=(MacroVariable(name="target"),),
        )
        parent = macro(name="parent", steps=("macro.run child --set target=note-0007",))
        expansion = expand_macro(parent, {}, registry(), macros={"child": child, "parent": parent})
        assert expansion.ok
        assert expansion.invocations[0].positionals == ("note-0007",)

    def test_nested_cycle(self) -> None:
        a = macro(name="a", steps=("macro.run b",))
        b = macro(name="b", steps=("macro.run a",))
        expansion = expand_macro(a, {}, registry(), macros={"a": a, "b": b})
        assert not expansion.ok
        assert any(entry.code == "macro_cycle" for entry in expansion.issues)

    def test_self_cycle(self) -> None:
        a = macro(name="a", steps=("macro.run a",))
        expansion = expand_macro(a, {}, registry(), macros={"a": a})
        assert any(entry.code == "macro_cycle" for entry in expansion.issues)

    def test_depth_limit(self) -> None:
        a = macro(name="a", steps=("macro.run b",))
        b = macro(name="b", steps=("macro.run c",))
        c = macro(name="c", steps=("note.show x",))
        expansion = expand_macro(
            a,
            {},
            registry(),
            macros={"a": a, "b": b, "c": c},
            max_depth=2,
        )
        assert any(entry.code == "macro_too_deep" for entry in expansion.issues)

    def test_invalid_depth(self) -> None:
        with pytest.raises(ValueError, match="positive integer"):
            expand_macro(macro(), {}, registry(), max_depth=0)

    def test_parse_failure_reports_path(self) -> None:
        expansion = expand_macro(macro(steps=("ghost.command x",)), {}, registry())
        assert not expansion.ok
        assert expansion.issues[0].code == "unknown_command"
        assert expansion.issues[0].path.startswith("triage.steps.0")

    def test_unknown_variable_issue(self) -> None:
        expansion = expand_macro(macro(steps=("note.show ${nope}",)), {}, registry())
        assert expansion.issues[0].code == "unknown_variable"
        assert expansion.issues[0].path == "triage.steps.0"

    def test_missing_binding_issue(self) -> None:
        definition = MacroDefinition(
            name="m",
            summary="x",
            steps=("note.show ${target}",),
            variables=(MacroVariable(name="target"),),
        )
        expansion = expand_macro(definition, {}, registry())
        assert expansion.issues[0].code == "missing_variable"

    def test_too_many_invocations(self) -> None:
        child = macro(name="child", steps=tuple("note.show x" for _ in range(63)))
        parent = macro(
            name="parent",
            steps=("macro.run child", "note.show a", "note.show b"),
        )
        expansion = expand_macro(parent, {}, registry(), macros={"child": child, "parent": parent})
        assert any(entry.code == "macro_too_many_steps" for entry in expansion.issues)

    def test_default_max_depth_constant(self) -> None:
        assert MAX_MACRO_DEPTH >= 2
