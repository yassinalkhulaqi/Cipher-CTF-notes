"""Macro definitions, variable substitution and recursive expansion.

A macro is a named sequence of command templates. Templates may reference
variables as ``${name}`` or ``$name``; ``$$`` produces a literal dollar sign.
Expansion substitutes bindings, parses every step through the command registry,
and follows nested ``macro.run`` steps while guarding against cycles and
unbounded depth.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from redscribe.v6.automation_cli.parse import parse_argv
from redscribe.v6.automation_cli.registry import CommandRegistry
from redscribe.v6.automation_cli.types import (
    MACRO_CYCLE,
    MACRO_MISSING_VARIABLE,
    MACRO_TOO_DEEP,
    MACRO_TOO_MANY_STEPS,
    MACRO_UNKNOWN_BINDING,
    MACRO_UNKNOWN_VARIABLE,
    MAX_MACRO_DEPTH,
    MAX_MACRO_STEPS,
    Invocation,
    MacroDefinition,
    MacroExpansion,
    ValidationIssue,
)

MACRO_RUN_COMMAND = "macro.run"

_VARIABLE_REFERENCE = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")
_MACRO_CALL = re.compile(r"\bmacro\.run\s+([a-z][a-z0-9]*(?:[._-][a-z0-9]+)*)")
_BINDING = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.DOTALL)


def issue(code: str, message: str, path: str = "") -> ValidationIssue:
    """Build one validation issue."""
    return ValidationIssue(code=code, message=message, path=path)


def referenced_variables(template: str) -> tuple[str, ...]:
    """Return variable names referenced by a template in first-seen order."""
    names: list[str] = []
    for match in _VARIABLE_REFERENCE.finditer(template):
        name = match.group(1) or match.group(2)
        if name not in names:
            names.append(name)
    return tuple(names)


def substitute_variables(
    template: str,
    bindings: Mapping[str, str],
) -> tuple[str, tuple[ValidationIssue, ...]]:
    """Substitute ``$name`` and ``${name}`` references, reporting unknown names."""
    pieces: list[str] = []
    issues: list[ValidationIssue] = []
    index = 0
    while index < len(template):
        char = template[index]
        if char != "$":
            pieces.append(char)
            index += 1
            continue
        if index + 1 < len(template) and template[index + 1] == "$":
            pieces.append("$")
            index += 2
            continue
        match = _VARIABLE_REFERENCE.match(template, index)
        if match is None:
            pieces.append("$")
            index += 1
            continue
        name = match.group(1) or match.group(2)
        if name in bindings:
            pieces.append(bindings[name])
        else:
            issues.append(
                issue(
                    MACRO_UNKNOWN_VARIABLE,
                    f"Unknown macro variable: {name}",
                    f"variables.{name}",
                )
            )
            pieces.append(match.group(0))
        index = match.end()
    return "".join(pieces), tuple(issues)


def resolve_bindings(
    macro: MacroDefinition,
    provided: Mapping[str, str],
) -> tuple[dict[str, str], tuple[ValidationIssue, ...]]:
    """Merge supplied bindings with macro defaults and validate them."""
    issues: list[ValidationIssue] = []
    declared = {variable.name: variable for variable in macro.variables}
    resolved: dict[str, str] = {}
    for name in sorted(provided):
        if name not in declared:
            issues.append(
                issue(
                    MACRO_UNKNOWN_BINDING,
                    f"Macro {macro.name} has no variable named {name}",
                    f"{macro.name}.bindings.{name}",
                )
            )
        else:
            resolved[name] = str(provided[name])
    for name, variable in declared.items():
        if name in resolved:
            continue
        if variable.default is not None:
            resolved[name] = variable.default
        else:
            issues.append(
                issue(
                    MACRO_MISSING_VARIABLE,
                    f"Missing value for macro variable: {name}",
                    f"{macro.name}.bindings.{name}",
                )
            )
    return resolved, tuple(issues)


def parse_binding(raw: str) -> tuple[str, str] | None:
    """Parse one ``name=value`` binding, returning ``None`` when malformed."""
    match = _BINDING.match(raw)
    if match is None:
        return None
    return match.group(1), match.group(2)


def binding_map(raw_values: Sequence[str]) -> tuple[dict[str, str], tuple[ValidationIssue, ...]]:
    """Parse repeated ``--set name=value`` values into a mapping."""
    bindings: dict[str, str] = {}
    issues: list[ValidationIssue] = []
    for raw in raw_values:
        parsed = parse_binding(raw)
        if parsed is None:
            issues.append(
                issue(
                    "invalid_binding",
                    f"Expected name=value, got: {raw}",
                    "bindings",
                )
            )
            continue
        name, value = parsed
        bindings[name] = value
    return bindings, tuple(issues)


def macro_references(macro: MacroDefinition) -> tuple[str, ...]:
    """Return the names of macros invoked by ``macro.run`` steps."""
    names: list[str] = []
    for step in macro.steps:
        for match in _MACRO_CALL.finditer(step):
            name = match.group(1)
            if name not in names:
                names.append(name)
    return tuple(names)


def validate_macro(macro: MacroDefinition) -> tuple[ValidationIssue, ...]:
    """Return structural issues for one macro definition."""
    issues: list[ValidationIssue] = []
    declared = {variable.name for variable in macro.variables}
    for index, step in enumerate(macro.steps):
        for name in referenced_variables(step):
            if name not in declared:
                issues.append(
                    issue(
                        MACRO_UNKNOWN_VARIABLE,
                        f"Step {index} references undeclared variable: {name}",
                        f"{macro.name}.steps.{index}",
                    )
                )
    if len(macro.steps) > MAX_MACRO_STEPS:
        issues.append(
            issue(
                MACRO_TOO_MANY_STEPS,
                f"Macro exceeds {MAX_MACRO_STEPS} steps",
                f"{macro.name}.steps",
            )
        )
    return tuple(issues)


def validate_macro_set(
    macros: Mapping[str, MacroDefinition],
) -> tuple[ValidationIssue, ...]:
    """Validate every macro and detect reference cycles between them."""
    issues: list[ValidationIssue] = []
    for name in sorted(macros):
        issues.extend(validate_macro(macros[name]))
    visiting: list[str] = []
    done: set[str] = set()

    def visit(name: str) -> None:
        """Depth-first walk of macro references."""
        if name in done:
            return
        if name in visiting:
            cycle = (*visiting[visiting.index(name) :], name)
            issues.append(
                issue(
                    MACRO_CYCLE,
                    f"Macro cycle detected: {' -> '.join(cycle)}",
                    f"macros.{name}",
                )
            )
            return
        macro = macros.get(name)
        if macro is None:
            return
        visiting.append(name)
        for reference in macro_references(macro):
            if reference in macros:
                visit(reference)
        visiting.pop()
        done.add(name)

    for name in sorted(macros):
        visit(name)
    return tuple(issues)


def expand_macro(
    macro: MacroDefinition,
    provided: Mapping[str, str],
    registry: CommandRegistry,
    *,
    macros: Mapping[str, MacroDefinition] | None = None,
    max_depth: int = MAX_MACRO_DEPTH,
    stack: tuple[str, ...] = (),
) -> MacroExpansion:
    """Expand a macro into validated invocations.

    Nested ``macro.run`` steps are expanded recursively when the target is
    present in ``macros``. Cycles and excessive depth are reported as issues
    instead of recursing forever.
    """
    if isinstance(max_depth, bool) or not isinstance(max_depth, int) or max_depth < 1:
        raise ValueError("max_depth must be a positive integer")
    if macro.name in stack:
        cycle = (*stack[stack.index(macro.name) :], macro.name)
        return MacroExpansion(
            macro=macro.name,
            issues=(
                issue(
                    MACRO_CYCLE,
                    f"Macro cycle detected: {' -> '.join(cycle)}",
                    f"macros.{macro.name}",
                ),
            ),
        )
    if len(stack) >= max_depth:
        return MacroExpansion(
            macro=macro.name,
            issues=(
                issue(
                    MACRO_TOO_DEEP,
                    f"Macro expansion exceeds depth {max_depth}",
                    f"macros.{macro.name}",
                ),
            ),
        )
    bindings, issues = resolve_bindings(macro, provided)
    invocations: list[Invocation] = []
    collected: list[ValidationIssue] = list(issues)
    for index, template in enumerate(macro.steps):
        if len(invocations) >= MAX_MACRO_STEPS:
            collected.append(
                issue(
                    MACRO_TOO_MANY_STEPS,
                    f"Expansion exceeds {MAX_MACRO_STEPS} invocations",
                    f"{macro.name}.steps",
                )
            )
            break
        text, substitution_issues = substitute_variables(template, bindings)
        if substitution_issues:
            collected.extend(
                entry.at(f"{macro.name}.steps.{index}") for entry in substitution_issues
            )
            continue
        result = parse_argv(text, registry)
        if not result.ok or result.invocation is None:
            collected.extend(
                entry.at(f"{macro.name}.steps.{index}.{entry.path}".rstrip("."))
                for entry in result.issues
            )
            continue
        invocation = result.invocation
        nested = _nested_macro(invocation, macros)
        if nested is None:
            invocations.append(invocation)
            continue
        target_macro, nested_bindings = nested
        child = expand_macro(
            target_macro,
            nested_bindings,
            registry,
            macros=macros,
            max_depth=max_depth,
            stack=(*stack, macro.name),
        )
        invocations.extend(child.invocations)
        collected.extend(child.issues)
    return MacroExpansion(macro=macro.name, invocations=tuple(invocations), issues=tuple(collected))


def _nested_macro(
    invocation: Invocation,
    macros: Mapping[str, MacroDefinition] | None,
) -> tuple[MacroDefinition, dict[str, str]] | None:
    """Return the nested macro and bindings for a ``macro.run`` step."""
    if macros is None or invocation.command != MACRO_RUN_COMMAND:
        return None
    target = macros.get(invocation.argument(0))
    if target is None:
        return None
    bindings, _ = binding_map([str(value) for value in invocation.flag_values("set")])
    return target, bindings
