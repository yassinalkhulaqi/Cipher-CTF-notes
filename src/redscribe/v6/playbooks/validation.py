"""Structured validation for playbook documents.

Every validator is deterministic and reports ``ValidationIssue`` values with a
stable code and dotted path instead of raising from deep helpers. Advisory
findings carry a ``warning.`` code prefix so callers can distinguish them from
hard failures (duplicate ids, dangling dependencies, cycles).

The DAG checks are the heart of the module: a playbook is only executable when
its dependency edges are known, acyclic and consistent with the outputs its
steps consume.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.foundation.types import ApiError, ValidationIssue
from redscribe.v6.playbooks.dag import StepGraph
from redscribe.v6.playbooks.expression import (
    expression_names,
    template_refs,
    validate_expression,
    validate_template,
)
from redscribe.v6.playbooks.types import (
    FailureMode,
    InputSource,
    Playbook,
    Schedule,
    StepSpec,
    VariableScope,
)

CODE_INVALID_TYPE = "invalid_type"
CODE_INVALID_VALUE = "invalid_value"
CODE_INVALID_ID = "invalid_id"
CODE_MISSING_FIELD = "missing_field"
CODE_UNKNOWN_FIELD = "unknown_field"
CODE_TOO_LONG = "too_long"
CODE_TOO_MANY = "too_many"
CODE_DUPLICATE_STEP = "duplicate_step"
CODE_UNKNOWN_DEPENDENCY = "unknown_dependency"
CODE_SELF_DEPENDENCY = "self_dependency"
CODE_CYCLIC = "cyclic_dependency"
CODE_EMPTY_PLAYBOOK = "empty_playbook"
CODE_UNKNOWN_VARIABLE = "unknown_variable"
CODE_UNKNOWN_OUTPUT_STEP = "unknown_output_step"
CODE_UNKNOWN_OUTPUT = "unknown_output"
CODE_OUTPUT_NOT_DEPENDENCY = "output_not_dependency"
CODE_INVALID_SCOPE = "invalid_scope"
CODE_INVALID_EXPRESSION = "invalid_expression"
CODE_INVALID_TEMPLATE = "invalid_template"
CODE_RETRY_WITHOUT_ATTEMPTS = "retry_without_attempts"
CODE_INVALID_REFERENCE = "invalid_reference"

WARNING_PREFIX = "warning."
WARNING_UNKNOWN_VARIABLE = f"{WARNING_PREFIX}unknown_variable"
WARNING_RETRY_WITHOUT_ATTEMPTS = f"{WARNING_PREFIX}retry_without_attempts"
WARNING_ORPHAN_OUTPUT = f"{WARNING_PREFIX}orphan_output"
WARNING_UNUSED_VARIABLE = f"{WARNING_PREFIX}unused_variable"

PLAYBOOK_FIELDS: frozenset[str] = frozenset(
    {
        "id",
        "title",
        "description",
        "steps",
        "variables",
        "policy",
        "tags",
        "version",
    }
)
STEP_FIELDS: frozenset[str] = frozenset(
    {
        "id",
        "title",
        "action",
        "inputs",
        "outputs",
        "depends_on",
        "when",
        "variables",
        "fail_attempts",
    }
)
ACTION_FIELDS: frozenset[str] = frozenset({"kind", "target", "params"})
INPUT_FIELDS: frozenset[str] = frozenset({"name", "source", "ref", "required", "default"})
VARIABLE_FIELDS: frozenset[str] = frozenset({"name", "value", "scope"})
POLICY_FIELDS: frozenset[str] = frozenset({"mode", "max_attempts"})
SCHEDULE_FIELDS: frozenset[str] = frozenset(
    {"id", "playbook_id", "interval_ticks", "enabled", "next_tick"}
)


class PlaybookValidationError(ValueError):
    """Raised when a playbook fails hard validation."""

    def __init__(self, report: PlaybookValidationReport) -> None:
        first = report.first()
        super().__init__("" if first is None else first.message)
        self.report = report


@dataclass(frozen=True, slots=True)
class PlaybookValidationOptions:
    """Policy switches applied while validating a playbook."""

    require_steps: bool = True
    strict_variables: bool = False
    allow_self_dependency: bool = False
    require_dependency_for_outputs: bool = True
    max_cycles: int = 10

    def __post_init__(self) -> None:
        if self.max_cycles < 1:
            raise ValueError("max_cycles must be positive")

    @classmethod
    def strict(cls) -> PlaybookValidationOptions:
        """Return options that treat unknown variables as failures."""
        return cls(strict_variables=True)


@dataclass(slots=True)
class PlaybookValidationReport:
    """An accumulator of validation issues with severity views."""

    _issues: list[ValidationIssue] = field(default_factory=list)

    @classmethod
    def of(cls, issues: Iterable[ValidationIssue]) -> PlaybookValidationReport:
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

    @property
    def errors(self) -> tuple[ValidationIssue, ...]:
        """Return hard failures (codes without the warning prefix)."""
        return tuple(issue for issue in self._issues if not issue.code.startswith(WARNING_PREFIX))

    @property
    def warnings(self) -> tuple[ValidationIssue, ...]:
        """Return advisory issues (codes with the warning prefix)."""
        return tuple(issue for issue in self._issues if issue.code.startswith(WARNING_PREFIX))

    @property
    def has_errors(self) -> bool:
        """Return whether any hard failure was recorded."""
        return bool(self.errors)

    def add(self, issue: ValidationIssue) -> PlaybookValidationReport:
        """Append one issue and return this report."""
        self._issues.append(issue)
        return self

    def error(self, code: str, message: str, path: str = "") -> PlaybookValidationReport:
        """Append an error issue."""
        return self.add(ValidationIssue(code=code, message=message, path=path))

    def warning(self, code: str, message: str, path: str = "") -> PlaybookValidationReport:
        """Append a warning issue, prefixing the code when needed."""
        normalized = code if code.startswith(WARNING_PREFIX) else f"{WARNING_PREFIX}{code}"
        return self.add(ValidationIssue(code=normalized, message=message, path=path))

    def extend(self, issues: Iterable[ValidationIssue]) -> PlaybookValidationReport:
        """Append several issues."""
        self._issues.extend(issues)
        return self

    def merge(self, other: PlaybookValidationReport) -> PlaybookValidationReport:
        """Append every issue from another report."""
        return self.extend(other.issues)

    def first(self) -> ValidationIssue | None:
        """Return the first recorded issue, if any."""
        return self._issues[0] if self._issues else None

    def first_error(self) -> ValidationIssue | None:
        """Return the first hard failure, if any."""
        errors = self.errors
        return errors[0] if errors else None

    def codes(self) -> tuple[str, ...]:
        """Return issue codes in insertion order, deduplicated."""
        return tuple(dict.fromkeys(issue.code for issue in self._issues))

    def paths(self) -> tuple[str, ...]:
        """Return issue paths in insertion order, deduplicated."""
        return tuple(dict.fromkeys(issue.path for issue in self._issues if issue.path))

    def as_error(self, code: str = "invalid_playbook") -> ApiError:
        """Convert the report into an API error body."""
        first = self.first()
        return ApiError(
            code=code,
            message="Validation failed" if first is None else first.message,
            details={"issues": [issue.as_dict() for issue in self._issues]},
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "ok": self.ok,
            "errors": len(self.errors),
            "warnings": len(self.warnings),
            "issues": [issue.as_dict() for issue in self._issues],
        }


def issue(code: str, message: str, path: str = "") -> ValidationIssue:
    """Build one validation issue."""
    return ValidationIssue(code=code, message=message, path=path)


def _check_keys(
    raw: Mapping[str, Any],
    allowed: frozenset[str],
    path: str,
    report: PlaybookValidationReport,
) -> None:
    """Report every unexpected key of a payload mapping."""
    for key in sorted(set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown field: {key}", f"{path}.{key}")


def _check_sequence(value: object, label: str, path: str, report: PlaybookValidationReport) -> bool:
    """Report a value that is not a sequence (text excluded)."""
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        report.error(CODE_INVALID_TYPE, f"{label} must be a sequence", path)
        return False
    return True


def validate_playbook(
    playbook: object,
    options: PlaybookValidationOptions | None = None,
) -> PlaybookValidationReport:
    """Validate the DAG structure, bindings and conditions of a playbook."""
    if not isinstance(playbook, Playbook):
        return PlaybookValidationReport.of(
            (ValidationIssue(CODE_INVALID_TYPE, "Playbook must be a Playbook", "playbook"),)
        )
    active = PlaybookValidationOptions() if options is None else options
    report = PlaybookValidationReport()
    if not playbook.steps:
        if active.require_steps:
            report.error(CODE_EMPTY_PLAYBOOK, "Playbook has no steps", "steps")
        return report
    seen: set[str] = set()
    for position, step in enumerate(playbook.steps):
        if step.id in seen:
            report.error(
                CODE_DUPLICATE_STEP,
                f"Duplicate step id: {step.id}",
                f"steps[{position}].id",
            )
        seen.add(step.id)
    if len(seen) != len(playbook.steps):
        return report
    graph = StepGraph.from_steps(playbook.steps)
    for step_id, dependency in graph.unknown_dependencies():
        report.error(
            CODE_UNKNOWN_DEPENDENCY,
            f"Step {step_id} depends on unknown step {dependency}",
            f"steps.{step_id}.depends_on",
        )
    for step_id in graph.self_dependencies():
        if active.allow_self_dependency:
            report.warning(
                CODE_SELF_DEPENDENCY,
                f"Step {step_id} depends on itself",
                f"steps.{step_id}.depends_on",
            )
        else:
            report.error(
                CODE_SELF_DEPENDENCY,
                f"Step {step_id} depends on itself",
                f"steps.{step_id}.depends_on",
            )
    for cycle in graph.cycles(limit=active.max_cycles):
        if len(cycle) == 1 and active.allow_self_dependency:
            continue
        report.error(
            CODE_CYCLIC,
            f"Dependency cycle: {' -> '.join((*cycle, cycle[0]))}",
            f"steps.{cycle[0]}.depends_on",
        )
    if report.has_errors:
        return report
    known_variables = set(playbook.variable_names())
    for step in playbook.steps:
        known_variables.update(variable.name for variable in step.variables)
    for step in playbook.steps:
        step_known = set(playbook.variable_names())
        step_known.update(variable.name for variable in step.variables)
        report.merge(
            _validate_step(
                step,
                graph,
                active,
                step_known,
            )
        )
    if playbook.policy.mode is FailureMode.RETRY and playbook.policy.max_attempts < 2:
        report.warning(
            CODE_RETRY_WITHOUT_ATTEMPTS,
            "Retry policy has a single attempt; failures will not be retried",
            "policy.max_attempts",
        )
    declared = set(known_variables)
    referenced = _referenced_variables(playbook)
    for name in sorted(declared - referenced):
        report.warning(
            WARNING_UNUSED_VARIABLE,
            f"Variable is never referenced: {name}",
            f"variables.{name}",
        )
    produced = {step.output_ref(output) for step in playbook.steps for output in step.outputs}
    consumed = {
        binding.ref
        for step in playbook.steps
        for binding in step.inputs
        if binding.source is InputSource.OUTPUT and binding.ref
    }
    for reference in sorted(produced - consumed):
        report.warning(
            WARNING_ORPHAN_OUTPUT,
            f"Output is never consumed: {reference}",
            "outputs",
        )
    return report


def _validate_step(
    step: StepSpec,
    graph: StepGraph,
    options: PlaybookValidationOptions,
    known_variables: set[str],
) -> PlaybookValidationReport:
    """Validate one step against the graph and the variable environment."""
    report = PlaybookValidationReport()
    path = f"steps.{step.id}"
    for variable in step.variables:
        if variable.scope is not VariableScope.STEP:
            report.error(
                CODE_INVALID_SCOPE,
                "Step variables must use the step scope",
                f"{path}.variables.{variable.name}",
            )
    for binding in step.inputs:
        binding_path = f"{path}.inputs.{binding.name}"
        if binding.source is InputSource.OUTPUT:
            reference = binding.output_ref
            if reference is None:
                report.error(
                    CODE_INVALID_REFERENCE,
                    "Output input requires a step.output reference",
                    binding_path,
                )
                continue
            source_step, output_name = reference
            target = graph.get(source_step)
            if target is None:
                report.error(
                    CODE_UNKNOWN_OUTPUT_STEP,
                    f"Input references unknown step: {source_step}",
                    binding_path,
                )
                continue
            if output_name not in target.outputs:
                report.error(
                    CODE_UNKNOWN_OUTPUT,
                    f"Step {source_step} does not declare output {output_name}",
                    binding_path,
                )
            if options.require_dependency_for_outputs and source_step not in step.depends_on:
                report.error(
                    CODE_OUTPUT_NOT_DEPENDENCY,
                    f"Step {step.id} consumes {binding.ref} but does not depend on {source_step}",
                    binding_path,
                )
        elif binding.source is InputSource.VARIABLE:
            if not binding.ref:
                report.error(
                    CODE_INVALID_REFERENCE,
                    "Variable input requires a variable name",
                    binding_path,
                )
            elif binding.ref not in known_variables and not binding.required:
                report.warning(
                    WARNING_UNKNOWN_VARIABLE,
                    f"Input references undeclared variable: {binding.ref}",
                    binding_path,
                )
            elif binding.ref not in known_variables and options.strict_variables:
                report.error(
                    CODE_UNKNOWN_VARIABLE,
                    f"Input references undeclared variable: {binding.ref}",
                    binding_path,
                )
    if step.has_condition:
        for entry in validate_expression(step.when, known_variables, path=f"{path}.when"):
            if entry.code == CODE_UNKNOWN_VARIABLE and not options.strict_variables:
                report.warning(WARNING_UNKNOWN_VARIABLE, entry.message, entry.path)
            else:
                report.add(entry)
    report.extend(
        _validate_templates(
            step.action.target,
            known_variables,
            f"{path}.action.target",
            strict=options.strict_variables,
        )
    )
    for key in sorted(step.action.params):
        value = step.action.params[key]
        if isinstance(value, str):
            report.extend(
                _validate_templates(
                    value,
                    known_variables,
                    f"{path}.action.params.{key}",
                    strict=options.strict_variables,
                )
            )
    return report


def _validate_templates(
    text: str,
    known: set[str],
    path: str,
    *,
    strict: bool = False,
) -> tuple[ValidationIssue, ...]:
    """Validate one template string, mapping unknown refs to warnings."""
    results: list[ValidationIssue] = []
    for entry in validate_template(text, known, path=path):
        if entry.code == "unknown_template_ref":
            code = CODE_UNKNOWN_VARIABLE if strict else WARNING_UNKNOWN_VARIABLE
            results.append(ValidationIssue(code, entry.message, entry.path))
        else:
            results.append(entry)
    return tuple(results)


def _referenced_variables(playbook: Playbook) -> set[str]:
    """Collect every variable name referenced by conditions, templates or inputs."""
    names: set[str] = set()
    for step in playbook.steps:
        for binding in step.inputs:
            if binding.source is InputSource.VARIABLE and binding.ref:
                names.add(binding.ref)
        if step.has_condition:
            try:
                names.update(expression_names(step.when))
            except ValueError:
                continue
        texts = [step.action.target]
        texts.extend(value for value in step.action.params.values() if isinstance(value, str))
        for text in texts:
            names.update(template_refs(text))
    return names


def validate_playbook_payload(
    raw: object,
    options: PlaybookValidationOptions | None = None,
) -> PlaybookValidationReport:
    """Validate a decoded playbook payload before constructing a document."""
    report = PlaybookValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Playbook payload must be a mapping", "playbook")
    _check_keys(raw, PLAYBOOK_FIELDS, "playbook", report)
    for name in ("id", "title"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"playbook.{name}")
    steps = raw.get("steps", ())
    if not _check_sequence(steps, "steps", "playbook.steps", report):
        return report
    for position, entry in enumerate(steps):
        report.merge(_validate_step_payload(entry, f"playbook.steps[{position}]"))
    variables = raw.get("variables", ())
    if _check_sequence(variables, "variables", "playbook.variables", report):
        for position, entry in enumerate(variables):
            report.merge(_validate_variable_payload(entry, f"playbook.variables[{position}]"))
    policy = raw.get("policy", {})
    if isinstance(policy, Mapping):
        _check_keys(policy, POLICY_FIELDS, "playbook.policy", report)
    elif policy is not None:
        report.error(CODE_INVALID_TYPE, "Policy must be a mapping", "playbook.policy")
    if report.has_errors:
        return report
    try:
        playbook = Playbook.from_dict(raw)
    except (KeyError, TypeError, ValueError) as error:
        report.error(CODE_INVALID_VALUE, str(error), "playbook")
        return report
    report.merge(validate_playbook(playbook, options))
    return report


def _validate_step_payload(raw: object, path: str) -> PlaybookValidationReport:
    """Validate one step mapping."""
    report = PlaybookValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Step payload must be a mapping", path)
    _check_keys(raw, STEP_FIELDS, path, report)
    action = raw.get("action")
    if not isinstance(action, Mapping):
        report.error(CODE_INVALID_TYPE, "Step action must be a mapping", f"{path}.action")
    else:
        _check_keys(action, ACTION_FIELDS, f"{path}.action", report)
    inputs = raw.get("inputs", ())
    if _check_sequence(inputs, "inputs", f"{path}.inputs", report):
        for position, entry in enumerate(inputs):
            entry_path = f"{path}.inputs[{position}]"
            if not isinstance(entry, Mapping):
                report.error(CODE_INVALID_TYPE, "Input must be a mapping", entry_path)
                continue
            _check_keys(entry, INPUT_FIELDS, entry_path, report)
    for name in ("outputs", "depends_on"):
        if name in raw:
            _check_sequence(raw[name], name, f"{path}.{name}", report)
    variables = raw.get("variables", ())
    if _check_sequence(variables, "variables", f"{path}.variables", report):
        for position, entry in enumerate(variables):
            report.merge(_validate_variable_payload(entry, f"{path}.variables[{position}]"))
    return report


def _validate_variable_payload(raw: object, path: str) -> PlaybookValidationReport:
    """Validate one variable mapping."""
    report = PlaybookValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Variable must be a mapping", path)
    _check_keys(raw, VARIABLE_FIELDS, path, report)
    if "name" not in raw:
        report.error(CODE_MISSING_FIELD, "Variable requires a name", f"{path}.name")
    scope = raw.get("scope", VariableScope.PLAYBOOK)
    try:
        VariableScope.parse(scope)
    except ValueError as error:
        report.error(CODE_INVALID_SCOPE, str(error), f"{path}.scope")
    return report


def validate_schedule_payload(raw: object, path: str = "schedule") -> PlaybookValidationReport:
    """Validate a schedule mapping before constructing it."""
    report = PlaybookValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Schedule must be a mapping", path)
    _check_keys(raw, SCHEDULE_FIELDS, path, report)
    try:
        Schedule.from_dict(raw)
    except (KeyError, TypeError, ValueError) as error:
        report.error(CODE_INVALID_VALUE, str(error), path)
    return report


def validate_step_ids(playbook: Playbook, step_ids: Iterable[str]) -> PlaybookValidationReport:
    """Validate that a set of step ids all exist in a playbook."""
    report = PlaybookValidationReport()
    known = set(playbook.step_ids())
    for step_id in step_ids:
        if step_id not in known:
            report.error(CODE_UNKNOWN_DEPENDENCY, f"Unknown step: {step_id}", "steps")
    return report


def ensure_valid(
    playbook: Playbook,
    options: PlaybookValidationOptions | None = None,
) -> Playbook:
    """Return the playbook when it has no hard failures, else raise."""
    report = validate_playbook(playbook, options)
    if report.has_errors:
        raise PlaybookValidationError(report)
    return playbook


def first_issue_code(issues: Iterable[ValidationIssue]) -> str:
    """Return the code of the first issue, if present."""
    for entry in issues:
        return entry.code
    return ""


def issue_paths(issues: Iterable[ValidationIssue]) -> tuple[str, ...]:
    """Return the non-empty paths of issues in order."""
    return tuple(entry.path for entry in issues if entry.path)


def merge_reports(*reports: PlaybookValidationReport) -> PlaybookValidationReport:
    """Merge several reports into a new one."""
    merged = PlaybookValidationReport()
    for report in reports:
        merged.merge(report)
    return merged
