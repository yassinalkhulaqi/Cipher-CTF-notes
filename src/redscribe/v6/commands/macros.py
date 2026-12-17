"""Macro chains: named command sequences with argument binding.

A macro is an ordered list of steps. Each step names a command and maps
argument names to literal values or templates (``$input.query``,
``${step1.id}``). Registration validates that referenced commands, inputs and
earlier steps exist; a depth-first walk rejects cycles across macros.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from redscribe.v6.commands.types import (
    MAX_MACROS,
    CommandDefinition,
    MacroDefinition,
    MacroStep,
    binding_template,
)
from redscribe.v6.foundation.types import ValidationIssue

CODE_MACRO_CYCLE = "macro_cycle"
CODE_MACRO_UNKNOWN_COMMAND = "macro_unknown_command"
CODE_MACRO_UNKNOWN_INPUT = "macro_unknown_input"
CODE_MACRO_MISSING_INPUT = "macro_missing_input"
CODE_MACRO_BAD_REFERENCE = "macro_bad_reference"
CODE_MACRO_DUPLICATE = "macro_duplicate"
CODE_MACRO_UNKNOWN = "macro_unknown"
CODE_MACRO_INVALID_TEMPLATE = "macro_invalid_template"

_TEMPLATE_PREFIX = re.compile(r"^\$(?:\{|input)")
MAX_MACRO_DEPTH = 8


class MacroError(ValueError):
    """Raised for invalid macro registration or expansion."""

    def __init__(self, code: str, message: str, name: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.name = name

    def as_issue(self, path: str = "") -> ValidationIssue:
        """Render the failure as a structured validation issue."""
        return ValidationIssue(
            code=self.code,
            message=str(self),
            path=path or (f"macro.{self.name}" if self.name else "macro"),
        )


@dataclass(frozen=True, slots=True)
class ResolvedStep:
    """One macro step after template substitution."""

    step: int
    command_id: str
    arguments: Mapping[str, str] = field(default_factory=dict)
    label: str = ""

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "step": self.step,
            "command_id": self.command_id,
            "arguments": dict(self.arguments),
            "label": self.label,
        }


class MacroRegistry:
    """An ordered registry of validated macro definitions."""

    def __init__(self) -> None:
        self._macros: dict[str, MacroDefinition] = {}

    def __len__(self) -> int:
        """Return the number of registered macros."""
        return len(self._macros)

    def names(self) -> tuple[str, ...]:
        """Return registered macro names in sorted order."""
        return tuple(sorted(self._macros))

    def all(self) -> tuple[MacroDefinition, ...]:
        """Return registered macros sorted by name."""
        return tuple(self._macros[name] for name in self.names())

    def get(self, name: str) -> MacroDefinition | None:
        """Return a macro by name, if registered."""
        return self._macros.get(name)

    def require(self, name: str) -> MacroDefinition:
        """Return a macro by name or raise a structured error."""
        macro = self.get(name)
        if macro is None:
            raise MacroError(CODE_MACRO_UNKNOWN, f"Unknown macro: {name}", name)
        return macro

    def add(self, macro: MacroDefinition) -> MacroDefinition:
        """Register a macro without replacement."""
        return self.register(macro, replace=False)

    def register(self, macro: MacroDefinition, *, replace: bool = False) -> MacroDefinition:
        """Register or replace a macro definition."""
        if not isinstance(macro, MacroDefinition):
            raise MacroError(CODE_MACRO_DUPLICATE, "Only MacroDefinition values can be registered")
        if macro.name in self._macros and not replace:
            raise MacroError(
                CODE_MACRO_DUPLICATE,
                f"Macro already registered: {macro.name}",
                macro.name,
            )
        if len(self._macros) >= MAX_MACROS and macro.name not in self._macros:
            raise MacroError(CODE_MACRO_DUPLICATE, f"At most {MAX_MACROS} macros are supported")
        self._macros[macro.name] = macro
        return macro

    def remove(self, name: str) -> bool:
        """Remove a macro by name."""
        return self._macros.pop(name, None) is not None

    def validate(
        self,
        macro: MacroDefinition,
        commands: Mapping[str, CommandDefinition],
    ) -> tuple[ValidationIssue, ...]:
        """Validate one macro against the command registry and other macros."""
        issues: list[ValidationIssue] = []
        known_inputs = set(macro.inputs)
        for position, step in enumerate(macro.steps, start=1):
            path = f"{macro.name}.steps[{position - 1}]"
            command = commands.get(step.command_id)
            if command is None:
                issues.append(
                    ValidationIssue(
                        code=CODE_MACRO_UNKNOWN_COMMAND,
                        message=f"Unknown macro step command: {step.command_id}",
                        path=f"{path}.command_id",
                    )
                )
                continue
            allowed = {argument.name for argument in command.arguments}
            if command.handler.kind == "macro":
                target = self._macros.get(command.handler.target)
                allowed = set() if target is None else set(target.inputs)
            for name, template in step.arguments.items():
                if name not in allowed:
                    issues.append(
                        ValidationIssue(
                            code=CODE_MACRO_BAD_REFERENCE,
                            message=f"Command {step.command_id} has no argument: {name}",
                            path=f"{path}.arguments.{name}",
                        )
                    )
                issues.extend(
                    self._validate_template(
                        template,
                        path=f"{path}.arguments.{name}",
                        known_inputs=known_inputs,
                        previous_steps=macro.steps[: position - 1],
                    )
                )
        return tuple(issues)

    def _validate_template(
        self,
        template: str,
        *,
        path: str,
        known_inputs: set[str],
        previous_steps: Sequence[MacroStep],
    ) -> list[ValidationIssue]:
        """Validate one template string against the enclosing macro."""
        symbols = binding_template(template)
        if not symbols:
            if _TEMPLATE_PREFIX.match(template):
                return [
                    ValidationIssue(
                        code=CODE_MACRO_INVALID_TEMPLATE,
                        message=f"Malformed macro template: {template}",
                        path=path,
                    )
                ]
            return []
        symbol = symbols[0]
        parts = symbol.split(":")
        if parts[0] == "input":
            if parts[1] not in known_inputs:
                return [
                    ValidationIssue(
                        code=CODE_MACRO_UNKNOWN_INPUT,
                        message=f"Macro does not declare input: {parts[1]}",
                        path=path,
                    )
                ]
            return []
        position = int(parts[1])
        argument = parts[2]
        if position < 1 or position > len(previous_steps):
            return [
                ValidationIssue(
                    code=CODE_MACRO_BAD_REFERENCE,
                    message=f"Step reference ${position} does not point to an earlier step",
                    path=path,
                )
            ]
        referenced = previous_steps[position - 1]
        if argument not in referenced.arguments:
            return [
                ValidationIssue(
                    code=CODE_MACRO_BAD_REFERENCE,
                    message=f"Step {position} has no argument: {argument}",
                    path=path,
                )
            ]
        return []

    def expand(
        self,
        name: str,
        inputs: Mapping[str, str] | None = None,
        commands: Mapping[str, CommandDefinition] | None = None,
        _depth: int = 0,
    ) -> tuple[ResolvedStep, ...]:
        """Expand a macro into concrete steps, binding inputs and step outputs."""
        if _depth > MAX_MACRO_DEPTH:
            raise MacroError(
                CODE_MACRO_CYCLE,
                f"Macro expansion exceeded depth {MAX_MACRO_DEPTH}",
                name,
            )
        macro = self.require(name)
        values = dict(inputs or {})
        unknown = sorted(set(values) - set(macro.inputs))
        if unknown:
            raise MacroError(
                CODE_MACRO_UNKNOWN_INPUT,
                f"Unknown macro inputs: {', '.join(unknown)}",
                name,
            )
        registry = commands or {}
        resolved: list[ResolvedStep] = []
        for position, step in enumerate(macro.steps, start=1):
            bound: dict[str, str] = {}
            for argument, template in step.arguments.items():
                bound[argument] = self._substitute(
                    template,
                    values=values,
                    resolved=resolved,
                    macro=macro,
                )
            command = registry.get(step.command_id)
            if registry and command is None:
                raise MacroError(
                    CODE_MACRO_UNKNOWN_COMMAND,
                    f"Unknown macro step command: {step.command_id}",
                    name,
                )
            if command is not None and command.handler.kind == "macro":
                nested = self.expand(
                    command.handler.target,
                    bound,
                    registry,
                    _depth=_depth + 1,
                )
                resolved.extend(
                    ResolvedStep(
                        step=position,
                        command_id=nested_step.command_id,
                        arguments=nested_step.arguments,
                        label=nested_step.label or step.label,
                    )
                    for nested_step in nested
                )
                continue
            resolved.append(
                ResolvedStep(
                    step=position,
                    command_id=step.command_id,
                    arguments=bound,
                    label=step.label,
                )
            )
        return tuple(resolved)

    def _substitute(
        self,
        template: str,
        *,
        values: Mapping[str, str],
        resolved: Sequence[ResolvedStep],
        macro: MacroDefinition,
    ) -> str:
        """Substitute one template string using inputs and earlier steps."""
        symbols = binding_template(template)
        if not symbols:
            if _TEMPLATE_PREFIX.match(template):
                raise MacroError(
                    CODE_MACRO_INVALID_TEMPLATE,
                    f"Malformed macro template: {template}",
                    macro.name,
                )
            return template
        parts = symbols[0].split(":")
        if parts[0] == "input":
            input_name = parts[1]
            if input_name not in values:
                raise MacroError(
                    CODE_MACRO_MISSING_INPUT,
                    f"Missing macro input: {input_name}",
                    macro.name,
                )
            return values[input_name]
        position = int(parts[1])
        argument = parts[2]
        if position < 1 or position > len(resolved):
            raise MacroError(
                CODE_MACRO_BAD_REFERENCE,
                f"Step reference ${position} does not point to an earlier step",
                macro.name,
            )
        source = resolved[position - 1]
        if argument not in source.arguments:
            raise MacroError(
                CODE_MACRO_BAD_REFERENCE,
                f"Step {position} has no argument: {argument}",
                macro.name,
            )
        return source.arguments[argument]

    def cycles(self, commands: Mapping[str, CommandDefinition]) -> tuple[tuple[str, ...], ...]:
        """Return every macro dependency cycle, each rotated to its smallest name."""
        edges: dict[str, tuple[str, ...]] = {}
        for macro in self._macros.values():
            targets: list[str] = []
            for step in macro.steps:
                command = commands.get(step.command_id)
                if command is not None and command.handler.kind == "macro":
                    target = command.handler.target
                    if target in self._macros and target not in targets:
                        targets.append(target)
            edges[macro.name] = tuple(sorted(targets))
        found: list[tuple[str, ...]] = []
        seen: set[tuple[str, ...]] = set()
        for start in sorted(edges):
            stack: list[str] = []
            self._walk(start, edges, stack, found, seen)
        return tuple(found)

    def _walk(
        self,
        name: str,
        edges: Mapping[str, tuple[str, ...]],
        stack: list[str],
        found: list[tuple[str, ...]],
        seen: set[tuple[str, ...]],
    ) -> None:
        """Depth-first search for cycles, recording each once."""
        if name in stack:
            cycle = stack[stack.index(name) :]
            smallest = min(cycle)
            rotation = cycle[cycle.index(smallest) :] + cycle[: cycle.index(smallest)]
            key = tuple(rotation)
            if key not in seen:
                seen.add(key)
                found.append(key)
            return
        stack.append(name)
        for target in edges.get(name, ()):
            self._walk(target, edges, stack, found, seen)
        stack.pop()

    def snapshot(self) -> dict[str, object]:
        """Return a JSON-safe snapshot of every macro."""
        return {"macros": [macro.as_dict() for macro in self.all()]}

    def restore(self, payload: Mapping[str, object]) -> None:
        """Replace the registry from a snapshot."""
        if not isinstance(payload, Mapping):
            raise MacroError(CODE_MACRO_DUPLICATE, "Macro snapshot must be a mapping")
        raw = payload.get("macros", ())
        if not isinstance(raw, (list, tuple)):
            raise MacroError(CODE_MACRO_DUPLICATE, "Macro snapshot entries must be a sequence")
        macros: dict[str, MacroDefinition] = {}
        for entry in raw:
            if not isinstance(entry, Mapping):
                raise MacroError(CODE_MACRO_DUPLICATE, "Macro entries must be mappings")
            macro = MacroDefinition.from_dict(entry)
            if macro.name in macros:
                raise MacroError(CODE_MACRO_DUPLICATE, f"Duplicate macro: {macro.name}")
            macros[macro.name] = macro
        self._macros = macros
