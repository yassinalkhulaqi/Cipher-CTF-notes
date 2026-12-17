"""Structured validation for specs, invocations, macros, scripts and context.

Every validator is deterministic and reports :class:`ValidationIssue` values
with stable codes and dotted paths instead of raising from deep helpers. The
:class:`ValidationReport` accumulator mirrors the v6 foundation convention so
callers can merge reports and render a single API error body.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from redscribe.v6.automation_cli.macros import (
    expand_macro,
    validate_macro_set,
)
from redscribe.v6.automation_cli.macros import (
    validate_macro as validate_macro_definition,
)
from redscribe.v6.automation_cli.parse import parse_argv, parse_script
from redscribe.v6.automation_cli.registry import CommandRegistry
from redscribe.v6.automation_cli.types import (
    CODE_DUPLICATE,
    CODE_INVALID_VALUE,
    CODE_MISSING_FIELD,
    CODE_UNKNOWN_FIELD,
    CommandSpec,
    Invocation,
    MacroDefinition,
    ValidationIssue,
    coerce_flag_value,
)


def issue(code: str, message: str, path: str = "") -> ValidationIssue:
    """Build one validation issue."""
    return ValidationIssue(code=code, message=message, path=path)


@dataclass(slots=True)
class ValidationReport:
    """An accumulator of validation issues with an API error view."""

    _issues: list[ValidationIssue] = field(default_factory=list)

    @classmethod
    def of(cls, issues: Iterable[ValidationIssue]) -> ValidationReport:
        """Build a report from a sequence of issues."""
        return cls(_issues=list(issues))

    @property
    def issues(self) -> tuple[ValidationIssue, ...]:
        """Return recorded issues in insertion order."""
        return tuple(self._issues)

    @property
    def ok(self) -> bool:
        """Return whether no issues were recorded."""
        return not self._issues

    def add(self, entry: ValidationIssue) -> ValidationReport:
        """Append one issue and return this report."""
        self._issues.append(entry)
        return self

    def error(self, code: str, message: str, path: str = "") -> ValidationReport:
        """Append one error issue."""
        return self.add(issue(code, message, path))

    def extend(self, issues: Iterable[ValidationIssue]) -> ValidationReport:
        """Append several issues."""
        self._issues.extend(issues)
        return self

    def merge(self, other: ValidationReport) -> ValidationReport:
        """Append every issue from another report."""
        return self.extend(other.issues)

    def first(self) -> ValidationIssue | None:
        """Return the first recorded issue, if any."""
        return self._issues[0] if self._issues else None

    def codes(self) -> tuple[str, ...]:
        """Return the recorded codes in order."""
        return tuple(entry.code for entry in self._issues)

    def at(self, path: str) -> tuple[ValidationIssue, ...]:
        """Return issues anchored at a path."""
        return tuple(entry for entry in self._issues if entry.path == path)

    def as_error(self, code: str = "validation_failed") -> dict[str, object]:
        """Render the report as a structured error body."""
        message = self._issues[0].message if self._issues else "Validation failed"
        return {
            "code": code,
            "message": message,
            "issues": [entry.as_dict() for entry in self._issues],
        }

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "ok": self.ok,
            "count": len(self._issues),
            "issues": [entry.as_dict() for entry in self._issues],
        }


def validate_command_spec(
    spec: CommandSpec,
    registry: CommandRegistry | None = None,
) -> ValidationReport:
    """Validate a command specification, optionally parsing its examples."""
    report = ValidationReport()
    path = f"commands.{spec.name}"
    if not spec.summary:
        report.error(CODE_MISSING_FIELD, "Command needs a summary", f"{path}.summary")
    for flag in spec.flags:
        if flag.default is not None:
            try:
                coerce_flag_value(flag, flag.default)
            except ValueError as error:
                report.error(CODE_INVALID_VALUE, str(error), f"{path}.flags.{flag.name}")
    optional_seen = False
    for positional in spec.positionals:
        if not positional.required:
            optional_seen = True
        elif optional_seen:
            report.error(
                CODE_INVALID_VALUE,
                "Required positionals must precede optional ones",
                f"{path}.arguments.{positional.name}",
            )
    if registry is not None:
        for index, example in enumerate(spec.examples):
            result = parse_argv(example.argv, registry)
            if not result.ok:
                for entry in result.issues:
                    report.add(entry.at(f"{path}.examples.{index}.{entry.path}".rstrip(".")))
    return report


def validate_invocation(invocation: Invocation, spec: CommandSpec) -> ValidationReport:
    """Validate a programmatically built invocation against its spec."""
    report = ValidationReport()
    path = f"invocations.{spec.name}"
    if invocation.command != spec.name:
        report.error(
            CODE_INVALID_VALUE,
            f"Invocation targets {invocation.command}, expected {spec.name}",
            f"{path}.command",
        )
    known = {flag.name for flag in spec.flags}
    for entry in invocation.flags:
        if entry.name not in known:
            report.error(CODE_UNKNOWN_FIELD, f"Unknown flag: {entry.name}", f"{path}.flags")
            continue
        flag = spec.flag(entry.name)
        if flag is None:
            continue
        try:
            coerce_flag_value(flag, entry.value)
        except ValueError as error:
            report.error(CODE_INVALID_VALUE, str(error), f"{path}.flags.{entry.name}")
    assigned = {entry.name for entry in invocation.flags}
    for flag in spec.flags:
        if flag.required and flag.name not in assigned:
            report.error(
                CODE_MISSING_FIELD,
                f"Missing required flag: --{flag.name}",
                f"{path}.flags.{flag.name}",
            )
    required = sum(1 for positional in spec.positionals if positional.required)
    if len(invocation.positionals) < required:
        report.error(
            CODE_MISSING_FIELD,
            f"Expected at least {required} positional arguments",
            f"{path}.arguments",
        )
    if spec.variadic is None and len(invocation.positionals) > len(spec.positionals):
        report.error(
            CODE_INVALID_VALUE,
            f"Expected at most {len(spec.positionals)} positional arguments",
            f"{path}.arguments",
        )
    for index, positional in enumerate(spec.positionals):
        if index >= len(invocation.positionals):
            break
        value = invocation.positionals[index]
        if positional.choices and value not in positional.choices:
            report.error(
                CODE_INVALID_VALUE,
                f"{positional.name} must be one of: {', '.join(positional.choices)}",
                f"{path}.arguments.{positional.name}",
            )
    return report


def validate_macro(
    macro: MacroDefinition,
    registry: CommandRegistry | None = None,
) -> ValidationReport:
    """Validate a macro, optionally parsing each step with sample bindings."""
    report = ValidationReport().extend(validate_macro_definition(macro))
    if registry is not None:
        sample = {
            variable.name: variable.default if variable.default is not None else "sample"
            for variable in macro.variables
        }
        expansion = expand_macro(macro, sample, registry)
        for entry in expansion.issues:
            report.add(entry.at(f"macros.{entry.path}" if entry.path else "macros"))
        if not expansion.invocations and not expansion.issues:
            report.error(CODE_MISSING_FIELD, "Macro expands to no invocations", macro.name)
    return report


def validate_macros(macros: Mapping[str, MacroDefinition]) -> ValidationReport:
    """Validate a macro collection including reference cycles."""
    report = ValidationReport().extend(validate_macro_set(macros))
    for name, macro in macros.items():
        if macro.name != name:
            report.error(
                CODE_INVALID_VALUE,
                f"Macro key {name} does not match definition name {macro.name}",
                f"macros.{name}",
            )
    return report


def validate_script(text: str, registry: CommandRegistry) -> ValidationReport:
    """Validate every command in a script."""
    report = ValidationReport()
    for index, parsed in enumerate(parse_script(text, registry)):
        for entry in parsed.issues:
            report.add(entry.at(f"script.{index}.{entry.path}".rstrip(".")))
    return report


def validate_context(context: object) -> ValidationReport:
    """Validate a simulated context snapshot for referential integrity."""
    from redscribe.v6.automation_cli.dispatch import SEVERITIES, ContextSnapshot

    report = ValidationReport()
    if not isinstance(context, ContextSnapshot):
        return report.error(CODE_INVALID_VALUE, "Expected a ContextSnapshot", "context")
    note_ids = {note.id for note in context.notes}
    if len(note_ids) != len(context.notes):
        report.error(CODE_DUPLICATE, "Duplicate note ids", "context.notes")
    finding_ids = {finding.id for finding in context.findings}
    if len(finding_ids) != len(context.findings):
        report.error(CODE_DUPLICATE, "Duplicate finding ids", "context.findings")
    for note in context.notes:
        if not note.id.startswith("note-") or not note.id[5:].isdigit():
            report.error(CODE_INVALID_VALUE, f"Invalid note id: {note.id}", "context.notes")
        if len(set(note.tags)) != len(note.tags):
            report.error(CODE_DUPLICATE, f"Duplicate tags on {note.id}", f"context.notes.{note.id}")
    for finding in context.findings:
        if finding.severity not in SEVERITIES:
            report.error(
                CODE_INVALID_VALUE,
                f"Unknown severity: {finding.severity}",
                f"context.findings.{finding.id}",
            )
        if finding.note and finding.note not in note_ids:
            report.error(
                CODE_MISSING_FIELD,
                f"Finding {finding.id} references missing note {finding.note}",
                f"context.findings.{finding.id}",
            )
    if context.next_note < 1 or context.next_finding < 1:
        report.error(CODE_INVALID_VALUE, "Sequence counters must be positive", "context")
    return report


def validate_flag_values(spec: CommandSpec, values: Mapping[str, object]) -> ValidationReport:
    """Validate raw flag values against a spec without building an invocation."""
    report = ValidationReport()
    for name, value in values.items():
        flag = spec.flag(name)
        if flag is None:
            report.error(CODE_UNKNOWN_FIELD, f"Unknown flag: {name}", f"{spec.name}.flags")
            continue
        items: Sequence[object] = value if isinstance(value, (list, tuple)) else (value,)
        for item in items:
            try:
                coerce_flag_value(flag, item)
            except ValueError as error:
                report.error(CODE_INVALID_VALUE, str(error), f"{spec.name}.flags.{name}")
    return report
