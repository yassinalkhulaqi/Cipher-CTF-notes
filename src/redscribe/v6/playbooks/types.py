"""Immutable contracts for the v6 playbook orchestrator.

A playbook is a directed acyclic graph of steps. Every step carries an action
descriptor (a pure data record: the engine never executes it), named inputs
bound to variables or to outputs of upstream steps, declared output names and
the identifiers of its dependencies.

The module is deliberately deterministic: no wall clock, no random
identifiers, and no implicit ordering. Collections are frozen tuples, mappings
are copied into plain dicts, and canonical JSON (sorted keys, compact
separators) is the only serialization used for checksums and storage.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue, canonical_json

MAX_STEP_ID = 128
MAX_TITLE_LENGTH = 200
MAX_DESCRIPTION_LENGTH = 2000
MAX_TARGET_LENGTH = 256
MAX_STEPS = 500
MAX_INPUTS = 32
MAX_OUTPUTS = 32
MAX_DEPENDENCIES = 64
MAX_VARIABLES = 128
MAX_VARIABLE_NAME = 64
MAX_VARIABLE_TEXT = 4096
MAX_EXPRESSION_LENGTH = 512
MAX_TEMPLATE_LENGTH = 2048
MAX_ACTION_PARAMS = 32
MAX_TAGS = 16
MAX_TAG_LENGTH = 48
MAX_ATTEMPTS = 10
MAX_INTERVAL_TICKS = 1_000_000
PLAYBOOK_SCHEMA_VERSION = "1.0"

_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_NAME_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]{0,63}$")
_ACTION_KIND = re.compile(r"^[a-z][a-z0-9_]{0,47}$")
_OUTPUT_REF = re.compile(
    r"^(?P<step>[A-Za-z0-9][A-Za-z0-9._-]{0,127})(?:\.|:)(?P<output>[A-Za-z_][A-Za-z0-9_-]{0,63})$"
)
_SEPARATOR = re.compile(r"[\s-]+")
_COLLAPSE = re.compile(r"_+")


class StepStatus(str, Enum):
    """Lifecycle status of one step inside a run trace."""

    PENDING = "pending"
    RUNNING = "running"
    OK = "ok"
    SKIPPED = "skipped"
    FAILED = "failed"

    @classmethod
    def parse(cls, value: StepStatus | str) -> StepStatus:
        """Parse a step status from an enum member or case-insensitive text."""
        if isinstance(value, cls):
            return value
        if not isinstance(value, str):
            raise ValueError(f"Step status must be text: {value!r}")
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown step status: {value}")

    @property
    def is_terminal(self) -> bool:
        """Return whether the status is final."""
        return self in {StepStatus.OK, StepStatus.SKIPPED, StepStatus.FAILED}

    @property
    def is_success(self) -> bool:
        """Return whether the status counts as a successful outcome."""
        return self is StepStatus.OK

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class RunStatus(str, Enum):
    """Aggregate status of a dry-run execution."""

    RUNNING = "running"
    SUCCEEDED = "succeeded"
    PARTIAL = "partial"
    FAILED = "failed"

    @classmethod
    def parse(cls, value: RunStatus | str) -> RunStatus:
        """Parse a run status from text."""
        if isinstance(value, cls):
            return value
        if not isinstance(value, str):
            raise ValueError(f"Run status must be text: {value!r}")
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown run status: {value}")

    @property
    def is_final(self) -> bool:
        """Return whether the run has finished."""
        return self is not RunStatus.RUNNING

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class FailureMode(str, Enum):
    """How the executor reacts when a step exhausts its attempts."""

    STOP = "stop"
    CONTINUE = "continue"
    RETRY = "retry"

    @classmethod
    def parse(cls, value: FailureMode | str) -> FailureMode:
        """Parse a failure mode from text."""
        if isinstance(value, cls):
            return value
        if not isinstance(value, str):
            raise ValueError(f"Failure mode must be text: {value!r}")
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown failure mode: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class VariableScope(str, Enum):
    """Precedence layer of a variable binding, from weakest to strongest."""

    DEFAULT = "default"
    PLAYBOOK = "playbook"
    RUN = "run"
    STEP = "step"

    @classmethod
    def parse(cls, value: VariableScope | str) -> VariableScope:
        """Parse a variable scope from text."""
        if isinstance(value, cls):
            return value
        if not isinstance(value, str):
            raise ValueError(f"Variable scope must be text: {value!r}")
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown variable scope: {value}")

    @property
    def rank(self) -> int:
        """Return the numeric precedence, where step dominates default."""
        return {
            VariableScope.DEFAULT: 0,
            VariableScope.PLAYBOOK: 1,
            VariableScope.RUN: 2,
            VariableScope.STEP: 3,
        }[self]

    def dominates(self, other: VariableScope | str) -> bool:
        """Return whether this scope is at least as strong as another."""
        return self.rank >= VariableScope.parse(other).rank

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class InputSource(str, Enum):
    """Where a step input takes its value from."""

    VARIABLE = "variable"
    OUTPUT = "output"
    LITERAL = "literal"

    @classmethod
    def parse(cls, value: InputSource | str) -> InputSource:
        """Parse an input source from text."""
        if isinstance(value, cls):
            return value
        if not isinstance(value, str):
            raise ValueError(f"Input source must be text: {value!r}")
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown input source: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


def validate_identifier(raw: object, label: str = "id") -> str:
    """Validate a step or playbook identifier."""
    if not isinstance(raw, str):
        raise ValueError(f"{label} must be text")
    if not raw or len(raw) > MAX_STEP_ID:
        raise ValueError(f"{label} must be 1-{MAX_STEP_ID} characters")
    if not _ID_PATTERN.match(raw):
        raise ValueError(f"{label} contains unsupported characters: {raw}")
    return raw


def validate_name(raw: object, label: str = "name") -> str:
    """Validate a variable, input or output name."""
    if not isinstance(raw, str):
        raise ValueError(f"{label} must be text")
    if not raw or len(raw) > MAX_VARIABLE_NAME:
        raise ValueError(f"{label} must be 1-{MAX_VARIABLE_NAME} characters")
    if not _NAME_PATTERN.match(raw):
        raise ValueError(f"{label} contains unsupported characters: {raw}")
    return raw


def normalize_action_kind(raw: object) -> str:
    """Normalize an action kind into a lowercase slug."""
    if not isinstance(raw, str):
        raise ValueError("Action kind must be text")
    normalized = _COLLAPSE.sub("_", _SEPARATOR.sub("_", raw.strip().casefold())).strip("_")
    if not normalized or not _ACTION_KIND.match(normalized):
        raise ValueError(f"Invalid action kind: {raw}")
    return normalized


def normalize_tag(raw: object) -> str:
    """Normalize a tag into lowercase dashed text."""
    if not isinstance(raw, str):
        raise ValueError("Tag must be text")
    normalized = _COLLAPSE.sub("-", _SEPARATOR.sub("-", raw.strip().casefold())).strip("-")
    if not normalized or len(normalized) > MAX_TAG_LENGTH:
        raise ValueError(f"Tag must be 1-{MAX_TAG_LENGTH} characters: {raw}")
    return normalized


def parse_output_ref(raw: object) -> tuple[str, str]:
    """Split a ``step.output`` reference into its two parts."""
    if not isinstance(raw, str):
        raise ValueError("Output reference must be text")
    match = _OUTPUT_REF.match(raw.strip())
    if match is None:
        raise ValueError(f"Output reference must be 'step.output': {raw}")
    return match.group("step"), match.group("output")


def is_json_scalar(value: object) -> bool:
    """Return whether a value is a finite JSON scalar."""
    if value is None or isinstance(value, (str, int, bool)):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    return False


def freeze_value(value: object, label: str = "value") -> Any:
    """Validate a variable value and freeze sequences into tuples.

    Values are limited to JSON scalars and sequences of scalars: the
    orchestrator never stores callables, objects or nested structures it
    cannot render canonically.
    """
    if is_json_scalar(value):
        return value
    if isinstance(value, (list, tuple)):
        items = tuple(value)
        if len(items) > MAX_INPUTS:
            raise ValueError(f"{label} supports at most {MAX_INPUTS} items")
        for position, item in enumerate(items):
            if not is_json_scalar(item):
                raise ValueError(f"{label}[{position}] must be a JSON scalar")
        return items
    raise ValueError(f"{label} must be a JSON scalar or a sequence of scalars")


def checksum_of(value: object) -> str:
    """Return the SHA-256 checksum of a value's canonical JSON."""
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class ActionDescriptor:
    """A pure data description of what a step would do.

    The orchestrator never executes actions: it records them, validates them
    and simulates their effects. ``kind`` is a closed lowercase slug, ``target``
    names the resource the action would touch and ``params`` carries scalar
    configuration.
    """

    kind: str
    target: str = ""
    params: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", normalize_action_kind(self.kind))
        if not isinstance(self.target, str):
            raise ValueError("Action target must be text")
        if len(self.target) > MAX_TARGET_LENGTH:
            raise ValueError(f"Action target exceeds {MAX_TARGET_LENGTH} characters")
        object.__setattr__(self, "target", self.target.strip())
        if not isinstance(self.params, Mapping):
            raise ValueError("Action params must be a mapping")
        if len(self.params) > MAX_ACTION_PARAMS:
            raise ValueError(f"Action supports at most {MAX_ACTION_PARAMS} params")
        frozen: dict[str, Any] = {}
        for key in sorted(self.params):
            if not isinstance(key, str) or not _NAME_PATTERN.match(key):
                raise ValueError(f"Invalid action param name: {key!r}")
            frozen[key] = freeze_value(self.params[key], f"params.{key}")
        object.__setattr__(self, "params", frozen)

    def param(self, key: str, default: Any = None) -> Any:
        """Return one parameter value."""
        return self.params.get(key, default)

    def with_param(self, key: str, value: object) -> ActionDescriptor:
        """Return a copy with one parameter replaced."""
        merged = dict(self.params)
        merged[key] = value
        return ActionDescriptor(kind=self.kind, target=self.target, params=merged)

    def without_param(self, key: str) -> ActionDescriptor:
        """Return a copy with one parameter removed."""
        merged = dict(self.params)
        merged.pop(key, None)
        return ActionDescriptor(kind=self.kind, target=self.target, params=merged)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"kind": self.kind, "target": self.target, "params": dict(self.params)}

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> ActionDescriptor:
        """Build a descriptor from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Action payload must be a mapping")
        return cls(
            kind=str(raw.get("kind", "")),
            target=str(raw.get("target", "")),
            params=raw.get("params", {}),
        )


@dataclass(frozen=True, slots=True)
class InputBinding:
    """One named step input bound to a variable, an upstream output or a literal."""

    name: str
    source: InputSource = InputSource.VARIABLE
    ref: str = ""
    required: bool = True
    default: Any = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", validate_name(self.name, "input name"))
        source = InputSource.parse(self.source)
        object.__setattr__(self, "source", source)
        if not isinstance(self.ref, str):
            raise ValueError("Input reference must be text")
        object.__setattr__(self, "ref", self.ref.strip())
        if source is InputSource.OUTPUT and self.ref:
            parse_output_ref(self.ref)
        if source is InputSource.VARIABLE and self.ref:
            validate_name(self.ref, "variable reference")
        if source is InputSource.LITERAL and self.ref:
            raise ValueError("Literal inputs carry their value in default, not ref")
        if not isinstance(self.required, bool):
            raise ValueError("Input required flag must be boolean")
        if self.default is not None:
            object.__setattr__(self, "default", freeze_value(self.default, "input default"))

    @property
    def output_ref(self) -> tuple[str, str] | None:
        """Return the referenced step and output for output bindings."""
        if self.source is not InputSource.OUTPUT or not self.ref:
            return None
        return parse_output_ref(self.ref)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "source": self.source.value,
            "ref": self.ref,
            "required": self.required,
            "default": self.default,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> InputBinding:
        """Build a binding from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Input payload must be a mapping")
        return cls(
            name=str(raw.get("name", "")),
            source=InputSource.parse(raw.get("source", InputSource.VARIABLE)),
            ref=str(raw.get("ref", "")),
            required=bool(raw.get("required", True)),
            default=raw.get("default"),
        )


@dataclass(frozen=True, slots=True)
class StepSpec:
    """One node of a playbook DAG."""

    id: str
    title: str
    action: ActionDescriptor
    inputs: tuple[InputBinding, ...] = ()
    outputs: tuple[str, ...] = ()
    depends_on: tuple[str, ...] = ()
    when: str = ""
    variables: tuple[Variable, ...] = ()
    fail_attempts: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", validate_identifier(self.id, "step id"))
        if not isinstance(self.title, str) or not self.title.strip():
            raise ValueError("Step title cannot be blank")
        if len(self.title) > MAX_TITLE_LENGTH:
            raise ValueError(f"Step title exceeds {MAX_TITLE_LENGTH} characters")
        object.__setattr__(self, "title", self.title.strip())
        if not isinstance(self.action, ActionDescriptor):
            raise ValueError("Step action must be an ActionDescriptor")
        inputs = tuple(self.inputs)
        if len(inputs) > MAX_INPUTS:
            raise ValueError(f"Step supports at most {MAX_INPUTS} inputs")
        for entry in inputs:
            if not isinstance(entry, InputBinding):
                raise ValueError("Step inputs must be InputBinding values")
        names = [entry.name for entry in inputs]
        if len(set(names)) != len(names):
            raise ValueError(f"Step {self.id} has duplicate input names")
        object.__setattr__(self, "inputs", inputs)
        outputs = tuple(validate_name(name, "output name") for name in self.outputs)
        if len(outputs) > MAX_OUTPUTS:
            raise ValueError(f"Step supports at most {MAX_OUTPUTS} outputs")
        if len(set(outputs)) != len(outputs):
            raise ValueError(f"Step {self.id} has duplicate output names")
        object.__setattr__(self, "outputs", outputs)
        dependencies = tuple(validate_identifier(dep, "dependency") for dep in self.depends_on)
        if len(dependencies) > MAX_DEPENDENCIES:
            raise ValueError(f"Step supports at most {MAX_DEPENDENCIES} dependencies")
        if len(set(dependencies)) != len(dependencies):
            raise ValueError(f"Step {self.id} has duplicate dependencies")
        object.__setattr__(self, "depends_on", dependencies)
        if not isinstance(self.when, str):
            raise ValueError("Step condition must be text")
        if len(self.when) > MAX_EXPRESSION_LENGTH:
            raise ValueError(f"Step condition exceeds {MAX_EXPRESSION_LENGTH} characters")
        variables = tuple(self.variables)
        for variable in variables:
            if not isinstance(variable, Variable):
                raise ValueError("Step variables must be Variable values")
        object.__setattr__(self, "variables", variables)
        if (
            not isinstance(self.fail_attempts, int)
            or isinstance(self.fail_attempts, bool)
            or not 0 <= self.fail_attempts <= MAX_ATTEMPTS
        ):
            raise ValueError(f"fail_attempts must be between 0 and {MAX_ATTEMPTS}")

    @property
    def has_condition(self) -> bool:
        """Return whether the step is conditional."""
        return bool(self.when.strip())

    def input(self, name: str) -> InputBinding | None:
        """Return one input binding by name."""
        return next((entry for entry in self.inputs if entry.name == name), None)

    def output_ref(self, name: str) -> str:
        """Return the canonical reference for one of this step's outputs."""
        validate_name(name, "output name")
        return f"{self.id}.{name}"

    def cost(self) -> int:
        """Return the abstract tick cost of one attempt of this step."""
        return 1 + len(self.inputs) + len(self.outputs)

    def with_dependency(self, step_id: str) -> StepSpec:
        """Return a copy with one more dependency."""
        if step_id in self.depends_on:
            return self
        return StepSpec(
            id=self.id,
            title=self.title,
            action=self.action,
            inputs=self.inputs,
            outputs=self.outputs,
            depends_on=(*self.depends_on, step_id),
            when=self.when,
            variables=self.variables,
            fail_attempts=self.fail_attempts,
        )

    def without_dependency(self, step_id: str) -> StepSpec:
        """Return a copy without one dependency."""
        return StepSpec(
            id=self.id,
            title=self.title,
            action=self.action,
            inputs=self.inputs,
            outputs=self.outputs,
            depends_on=tuple(dep for dep in self.depends_on if dep != step_id),
            when=self.when,
            variables=self.variables,
            fail_attempts=self.fail_attempts,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "title": self.title,
            "action": self.action.as_dict(),
            "inputs": [entry.as_dict() for entry in self.inputs],
            "outputs": list(self.outputs),
            "depends_on": list(self.depends_on),
            "when": self.when,
            "variables": [entry.as_dict() for entry in self.variables],
            "fail_attempts": self.fail_attempts,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> StepSpec:
        """Build a step from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Step payload must be a mapping")
        action = raw.get("action", {})
        if isinstance(action, ActionDescriptor):
            descriptor = action
        elif isinstance(action, Mapping):
            descriptor = ActionDescriptor.from_dict(action)
        else:
            raise ValueError("Step action must be a mapping")
        inputs = raw.get("inputs", ())
        if not isinstance(inputs, Sequence) or isinstance(inputs, (str, bytes)):
            raise ValueError("Step inputs must be a sequence")
        outputs = raw.get("outputs", ())
        if not isinstance(outputs, Sequence) or isinstance(outputs, (str, bytes)):
            raise ValueError("Step outputs must be a sequence")
        dependencies = raw.get("depends_on", ())
        if not isinstance(dependencies, Sequence) or isinstance(dependencies, (str, bytes)):
            raise ValueError("Step dependencies must be a sequence")
        variables = raw.get("variables", ())
        if not isinstance(variables, Sequence) or isinstance(variables, (str, bytes)):
            raise ValueError("Step variables must be a sequence")
        return cls(
            id=str(raw.get("id", "")),
            title=str(raw.get("title", "")),
            action=descriptor,
            inputs=tuple(InputBinding.from_dict(entry) for entry in inputs),
            outputs=tuple(str(name) for name in outputs),
            depends_on=tuple(str(dep) for dep in dependencies),
            when=str(raw.get("when", "")),
            variables=tuple(Variable.from_dict(entry) for entry in variables),
            fail_attempts=int(raw.get("fail_attempts", 0)),
        )


@dataclass(frozen=True, slots=True)
class Variable:
    """One named value at a precedence scope."""

    name: str
    value: Any = None
    scope: VariableScope = VariableScope.PLAYBOOK

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", validate_name(self.name, "variable name"))
        object.__setattr__(self, "scope", VariableScope.parse(self.scope))
        object.__setattr__(self, "value", freeze_value(self.value, "variable value"))
        if isinstance(self.value, str) and len(self.value) > MAX_VARIABLE_TEXT:
            raise ValueError(f"Variable text exceeds {MAX_VARIABLE_TEXT} characters")

    def with_value(self, value: object) -> Variable:
        """Return a copy carrying another value."""
        return Variable(name=self.name, value=value, scope=self.scope)

    def with_scope(self, scope: VariableScope | str) -> Variable:
        """Return a copy at another scope."""
        return Variable(name=self.name, value=self.value, scope=VariableScope.parse(scope))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        value = list(self.value) if isinstance(self.value, tuple) else self.value
        return {"name": self.name, "value": value, "scope": self.scope.value}

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Variable:
        """Build a variable from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Variable payload must be a mapping")
        return cls(
            name=str(raw.get("name", "")),
            value=raw.get("value"),
            scope=VariableScope.parse(raw.get("scope", VariableScope.PLAYBOOK)),
        )


@dataclass(frozen=True, slots=True)
class VariableFrame:
    """A resolved variable environment honouring scope precedence.

    Entries are folded in scope order (default, playbook, run, step); within a
    scope the declaration order decides, so the last binding wins. The frame is
    immutable: merging returns a new frame.
    """

    entries: tuple[Variable, ...] = ()
    values: Mapping[str, Any] = field(default_factory=dict)
    scopes: Mapping[str, VariableScope] = field(default_factory=dict)

    def __post_init__(self) -> None:
        entries = tuple(self.entries)
        for entry in entries:
            if not isinstance(entry, Variable):
                raise ValueError("Frame entries must be Variable values")
        ordered = sorted(enumerate(entries), key=lambda pair: (pair[1].scope.rank, pair[0]))
        values: dict[str, Any] = {}
        scopes: dict[str, VariableScope] = {}
        for _, entry in ordered:
            values[entry.name] = entry.value
            scopes[entry.name] = entry.scope
        object.__setattr__(self, "entries", entries)
        object.__setattr__(self, "values", values)
        object.__setattr__(self, "scopes", scopes)

    @classmethod
    def of(cls, entries: Iterable[Variable] = ()) -> VariableFrame:
        """Build a frame from variable bindings."""
        return cls(entries=tuple(entries))

    @classmethod
    def from_mapping(
        cls,
        values: Mapping[str, Any],
        scope: VariableScope | str = VariableScope.RUN,
    ) -> VariableFrame:
        """Build a frame from a plain mapping at one scope."""
        resolved = VariableScope.parse(scope)
        return cls(
            entries=tuple(
                Variable(name=name, value=value, scope=resolved)
                for name, value in sorted(values.items())
            )
        )

    @classmethod
    def for_playbook(
        cls,
        variables: Iterable[Variable],
        run_values: Mapping[str, Any] | None = None,
    ) -> VariableFrame:
        """Build the base frame of a run: playbook variables plus run overrides."""
        entries = list(variables)
        if run_values:
            entries.extend(
                Variable(name=name, value=value, scope=VariableScope.RUN)
                for name, value in sorted(run_values.items())
            )
        return cls(entries=tuple(entries))

    def merge(self, other: VariableFrame) -> VariableFrame:
        """Return a frame combining both entry sets under scope precedence."""
        return VariableFrame(entries=(*self.entries, *other.entries))

    def with_scope(
        self,
        scope: VariableScope | str,
        values: Mapping[str, Any],
    ) -> VariableFrame:
        """Return a frame with extra bindings at one scope."""
        extra = VariableFrame.from_mapping(values, scope)
        return self.merge(extra)

    def get(self, name: str, default: Any = None) -> Any:
        """Return one resolved value."""
        return self.values.get(name, default)

    def require(self, name: str) -> Any:
        """Return one resolved value or raise."""
        if name not in self.values:
            raise KeyError(f"Unknown variable: {name}")
        return self.values[name]

    def has(self, name: str) -> bool:
        """Return whether a name is bound."""
        return name in self.values

    def names(self) -> tuple[str, ...]:
        """Return bound names in sorted order."""
        return tuple(sorted(self.values))

    def scope_of(self, name: str) -> VariableScope | None:
        """Return the winning scope of a name."""
        return self.scopes.get(name)

    def shadowed(self, name: str) -> tuple[Variable, ...]:
        """Return every binding of a name that lost to the winning scope."""
        winner = self.scopes.get(name)
        if winner is None:
            return ()
        return tuple(
            entry for entry in self.entries if entry.name == name and entry.scope is not winner
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation of resolved values."""
        return {
            "values": {name: self.values[name] for name in self.names()},
            "scopes": {name: self.scopes[name].value for name in self.names()},
        }


@dataclass(frozen=True, slots=True)
class FailurePolicy:
    """How a run reacts to exhausted steps."""

    mode: FailureMode = FailureMode.STOP
    max_attempts: int = 1

    def __post_init__(self) -> None:
        object.__setattr__(self, "mode", FailureMode.parse(self.mode))
        if (
            not isinstance(self.max_attempts, int)
            or isinstance(self.max_attempts, bool)
            or not 1 <= self.max_attempts <= MAX_ATTEMPTS
        ):
            raise ValueError(f"max_attempts must be between 1 and {MAX_ATTEMPTS}")

    @classmethod
    def stop(cls) -> FailurePolicy:
        """Return the default stop-on-failure policy."""
        return cls(mode=FailureMode.STOP)

    @classmethod
    def continue_(cls) -> FailurePolicy:
        """Return a continue-on-failure policy."""
        return cls(mode=FailureMode.CONTINUE)

    @classmethod
    def retry(cls, attempts: int) -> FailurePolicy:
        """Return a retry policy with a total attempt budget."""
        return cls(mode=FailureMode.RETRY, max_attempts=max(1, attempts))

    @property
    def retries(self) -> int:
        """Return how many extra attempts the policy allows."""
        return self.max_attempts - 1 if self.mode is FailureMode.RETRY else 0

    def attempts_for(self, step_attempts: int = 0) -> int:
        """Return the attempt budget for a step with extra retries."""
        return max(1, self.max_attempts if self.mode is FailureMode.RETRY else 1) + step_attempts

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"mode": self.mode.value, "max_attempts": self.max_attempts}

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> FailurePolicy:
        """Build a policy from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Failure policy must be a mapping")
        return cls(
            mode=FailureMode.parse(raw.get("mode", FailureMode.STOP)),
            max_attempts=int(raw.get("max_attempts", 1)),
        )


@dataclass(frozen=True, slots=True)
class Playbook:
    """An immutable, validated playbook document."""

    id: str
    title: str
    description: str = ""
    steps: tuple[StepSpec, ...] = ()
    variables: tuple[Variable, ...] = ()
    policy: FailurePolicy = field(default_factory=FailurePolicy)
    tags: tuple[str, ...] = ()
    version: int = 1

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", validate_identifier(self.id, "playbook id"))
        if not isinstance(self.title, str) or not self.title.strip():
            raise ValueError("Playbook title cannot be blank")
        if len(self.title) > MAX_TITLE_LENGTH:
            raise ValueError(f"Playbook title exceeds {MAX_TITLE_LENGTH} characters")
        object.__setattr__(self, "title", self.title.strip())
        if not isinstance(self.description, str):
            raise ValueError("Playbook description must be text")
        if len(self.description) > MAX_DESCRIPTION_LENGTH:
            raise ValueError(f"Playbook description exceeds {MAX_DESCRIPTION_LENGTH} characters")
        steps = tuple(self.steps)
        if len(steps) > MAX_STEPS:
            raise ValueError(f"Playbook supports at most {MAX_STEPS} steps")
        for step in steps:
            if not isinstance(step, StepSpec):
                raise ValueError("Playbook steps must be StepSpec values")
        object.__setattr__(self, "steps", steps)
        variables = tuple(self.variables)
        if len(variables) > MAX_VARIABLES:
            raise ValueError(f"Playbook supports at most {MAX_VARIABLES} variables")
        seen: set[tuple[str, VariableScope]] = set()
        for entry in variables:
            if not isinstance(entry, Variable):
                raise ValueError("Playbook variables must be Variable values")
            key = (entry.name, entry.scope)
            if key in seen:
                raise ValueError(f"Duplicate variable binding: {entry.name}@{entry.scope.value}")
            seen.add(key)
        object.__setattr__(self, "variables", variables)
        if not isinstance(self.policy, FailurePolicy):
            raise ValueError("Playbook policy must be a FailurePolicy")
        tags = tuple(dict.fromkeys(normalize_tag(tag) for tag in self.tags))
        if len(tags) > MAX_TAGS:
            raise ValueError(f"Playbook supports at most {MAX_TAGS} tags")
        object.__setattr__(self, "tags", tags)
        if not isinstance(self.version, int) or isinstance(self.version, bool) or self.version < 1:
            raise ValueError("Playbook version must be a positive integer")

    def step(self, step_id: str) -> StepSpec | None:
        """Return one step by identifier."""
        return next((step for step in self.steps if step.id == step_id), None)

    def require_step(self, step_id: str) -> StepSpec:
        """Return one step or raise."""
        step = self.step(step_id)
        if step is None:
            raise KeyError(f"Unknown step: {step_id}")
        return step

    def step_ids(self) -> tuple[str, ...]:
        """Return step identifiers in declaration order."""
        return tuple(step.id for step in self.steps)

    def variable_names(self) -> tuple[str, ...]:
        """Return declared variable names in sorted order."""
        return tuple(sorted({entry.name for entry in self.variables}))

    def with_step(self, step: StepSpec) -> Playbook:
        """Return a copy with a step added or replaced."""
        steps = tuple(step if entry.id == step.id else entry for entry in self.steps)
        if not any(entry.id == step.id for entry in self.steps):
            steps = (*steps, step)
        return Playbook(
            id=self.id,
            title=self.title,
            description=self.description,
            steps=steps,
            variables=self.variables,
            policy=self.policy,
            tags=self.tags,
            version=self.version,
        )

    def without_step(self, step_id: str) -> Playbook:
        """Return a copy without a step."""
        return Playbook(
            id=self.id,
            title=self.title,
            description=self.description,
            steps=tuple(step for step in self.steps if step.id != step_id),
            variables=self.variables,
            policy=self.policy,
            tags=self.tags,
            version=self.version,
        )

    def with_variable(self, variable: Variable) -> Playbook:
        """Return a copy with a variable binding added or replaced."""
        variables = tuple(
            entry
            for entry in self.variables
            if not (entry.name == variable.name and entry.scope is variable.scope)
        )
        return Playbook(
            id=self.id,
            title=self.title,
            description=self.description,
            steps=self.steps,
            variables=(*variables, variable),
            policy=self.policy,
            tags=self.tags,
            version=self.version,
        )

    def with_policy(self, policy: FailurePolicy) -> Playbook:
        """Return a copy with another failure policy."""
        return Playbook(
            id=self.id,
            title=self.title,
            description=self.description,
            steps=self.steps,
            variables=self.variables,
            policy=policy,
            tags=self.tags,
            version=self.version,
        )

    def checksum(self) -> str:
        """Return a deterministic checksum of the document."""
        return checksum_of(self.as_dict())

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "steps": [step.as_dict() for step in self.steps],
            "variables": [entry.as_dict() for entry in self.variables],
            "policy": self.policy.as_dict(),
            "tags": list(self.tags),
            "version": self.version,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Playbook:
        """Build a playbook from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Playbook payload must be a mapping")
        steps = raw.get("steps", ())
        if not isinstance(steps, Sequence) or isinstance(steps, (str, bytes)):
            raise ValueError("Playbook steps must be a sequence")
        variables = raw.get("variables", ())
        if not isinstance(variables, Sequence) or isinstance(variables, (str, bytes)):
            raise ValueError("Playbook variables must be a sequence")
        tags = raw.get("tags", ())
        if not isinstance(tags, Sequence) or isinstance(tags, (str, bytes)):
            raise ValueError("Playbook tags must be a sequence")
        policy = raw.get("policy", {})
        if isinstance(policy, FailurePolicy):
            resolved_policy = policy
        elif isinstance(policy, Mapping):
            resolved_policy = FailurePolicy.from_dict(policy)
        else:
            raise ValueError("Playbook policy must be a mapping")
        return cls(
            id=str(raw.get("id", "")),
            title=str(raw.get("title", "")),
            description=str(raw.get("description", "")),
            steps=tuple(StepSpec.from_dict(entry) for entry in steps),
            variables=tuple(Variable.from_dict(entry) for entry in variables),
            policy=resolved_policy,
            tags=tuple(str(tag) for tag in tags),
            version=int(raw.get("version", 1)),
        )


@dataclass(frozen=True, slots=True)
class ResolvedInput:
    """The outcome of binding one step input during a dry run."""

    name: str
    source: InputSource
    ref: str = ""
    value: Any = None
    resolved: bool = True
    note: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", validate_name(self.name, "input name"))
        object.__setattr__(self, "source", InputSource.parse(self.source))
        if not isinstance(self.resolved, bool):
            raise ValueError("Resolved flag must be boolean")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        value = list(self.value) if isinstance(self.value, tuple) else self.value
        return {
            "name": self.name,
            "source": self.source.value,
            "ref": self.ref,
            "value": value,
            "resolved": self.resolved,
            "note": self.note,
        }


@dataclass(frozen=True, slots=True)
class StepTrace:
    """Recorded outcome of one step inside a run."""

    step_id: str
    status: StepStatus = StepStatus.PENDING
    attempts: int = 0
    resolved_inputs: tuple[ResolvedInput, ...] = ()
    outputs: Mapping[str, Any] = field(default_factory=dict)
    ticks: int = 0
    message: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "step_id", validate_identifier(self.step_id, "step id"))
        object.__setattr__(self, "status", StepStatus.parse(self.status))
        if (
            not isinstance(self.attempts, int)
            or isinstance(self.attempts, bool)
            or self.attempts < 0
        ):
            raise ValueError("Attempts must be a non-negative integer")
        inputs = tuple(self.resolved_inputs)
        for entry in inputs:
            if not isinstance(entry, ResolvedInput):
                raise ValueError("Resolved inputs must be ResolvedInput values")
        object.__setattr__(self, "resolved_inputs", inputs)
        object.__setattr__(self, "outputs", dict(self.outputs))
        if not isinstance(self.ticks, int) or isinstance(self.ticks, bool) or self.ticks < 0:
            raise ValueError("Ticks must be a non-negative integer")
        if not isinstance(self.message, str):
            raise ValueError("Trace message must be text")

    @property
    def succeeded(self) -> bool:
        """Return whether the step completed."""
        return self.status is StepStatus.OK

    def input(self, name: str) -> ResolvedInput | None:
        """Return one resolved input by name."""
        return next((entry for entry in self.resolved_inputs if entry.name == name), None)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        outputs = {
            key: list(value) if isinstance(value, tuple) else value
            for key, value in sorted(self.outputs.items())
        }
        return {
            "step_id": self.step_id,
            "status": self.status.value,
            "attempts": self.attempts,
            "resolved_inputs": [entry.as_dict() for entry in self.resolved_inputs],
            "outputs": outputs,
            "ticks": self.ticks,
            "message": self.message,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> StepTrace:
        """Build a step trace from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Step trace must be a mapping")
        inputs = raw.get("resolved_inputs", ())
        if not isinstance(inputs, Sequence) or isinstance(inputs, (str, bytes)):
            raise ValueError("Resolved inputs must be a sequence")
        outputs = raw.get("outputs", {})
        if not isinstance(outputs, Mapping):
            raise ValueError("Step outputs must be a mapping")
        return cls(
            step_id=str(raw.get("step_id", "")),
            status=StepStatus.parse(raw.get("status", StepStatus.PENDING)),
            attempts=int(raw.get("attempts", 0)),
            resolved_inputs=tuple(
                ResolvedInput(
                    name=str(entry.get("name", "")),
                    source=InputSource.parse(entry.get("source", InputSource.VARIABLE)),
                    ref=str(entry.get("ref", "")),
                    value=entry.get("value"),
                    resolved=bool(entry.get("resolved", True)),
                    note=str(entry.get("note", "")),
                )
                for entry in inputs
                if isinstance(entry, Mapping)
            ),
            outputs=dict(outputs),
            ticks=int(raw.get("ticks", 0)),
            message=str(raw.get("message", "")),
        )


@dataclass(frozen=True, slots=True)
class ExecutionTrace:
    """The complete, deterministic record of a dry run."""

    run_id: str
    playbook_id: str
    status: RunStatus = RunStatus.RUNNING
    order: tuple[str, ...] = ()
    levels: tuple[tuple[str, ...], ...] = ()
    steps: tuple[StepTrace, ...] = ()
    ticks: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.run_id, str) or not self.run_id:
            raise ValueError("Run id cannot be blank")
        object.__setattr__(
            self, "playbook_id", validate_identifier(self.playbook_id, "playbook id")
        )
        object.__setattr__(self, "status", RunStatus.parse(self.status))
        object.__setattr__(self, "order", tuple(self.order))
        object.__setattr__(self, "levels", tuple(tuple(level) for level in self.levels))
        steps = tuple(self.steps)
        for entry in steps:
            if not isinstance(entry, StepTrace):
                raise ValueError("Trace steps must be StepTrace values")
        object.__setattr__(self, "steps", steps)
        if not isinstance(self.ticks, int) or isinstance(self.ticks, bool) or self.ticks < 0:
            raise ValueError("Ticks must be a non-negative integer")

    def step(self, step_id: str) -> StepTrace | None:
        """Return the trace of one step."""
        return next((entry for entry in self.steps if entry.step_id == step_id), None)

    def status_of(self, step_id: str) -> StepStatus:
        """Return the status of one step, defaulting to pending."""
        entry = self.step(step_id)
        return StepStatus.PENDING if entry is None else entry.status

    def counts(self) -> dict[str, int]:
        """Return the number of steps per status, including zero entries."""
        report = {member.value: 0 for member in StepStatus}
        for entry in self.steps:
            report[entry.status.value] += 1
        return report

    def by_status(self, status: StepStatus | str) -> tuple[StepTrace, ...]:
        """Return steps matching one status in execution order."""
        wanted = StepStatus.parse(status)
        return tuple(entry for entry in self.steps if entry.status is wanted)

    @property
    def failed(self) -> tuple[StepTrace, ...]:
        """Return failed steps."""
        return self.by_status(StepStatus.FAILED)

    @property
    def succeeded(self) -> tuple[StepTrace, ...]:
        """Return successful steps."""
        return self.by_status(StepStatus.OK)

    @property
    def skipped(self) -> tuple[StepTrace, ...]:
        """Return skipped steps."""
        return self.by_status(StepStatus.SKIPPED)

    @property
    def pending(self) -> tuple[StepTrace, ...]:
        """Return steps that were never scheduled."""
        return self.by_status(StepStatus.PENDING)

    def completed(self) -> tuple[str, ...]:
        """Return ids of successfully completed steps in execution order."""
        return tuple(entry.step_id for entry in self.succeeded)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "run_id": self.run_id,
            "playbook_id": self.playbook_id,
            "status": self.status.value,
            "order": list(self.order),
            "levels": [list(level) for level in self.levels],
            "steps": [entry.as_dict() for entry in self.steps],
            "ticks": self.ticks,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> ExecutionTrace:
        """Build a trace from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Trace payload must be a mapping")
        levels = raw.get("levels", ())
        if not isinstance(levels, Sequence) or isinstance(levels, (str, bytes)):
            raise ValueError("Trace levels must be a sequence")
        steps = raw.get("steps", ())
        if not isinstance(steps, Sequence) or isinstance(steps, (str, bytes)):
            raise ValueError("Trace steps must be a sequence")
        return cls(
            run_id=str(raw.get("run_id", "")),
            playbook_id=str(raw.get("playbook_id", "")),
            status=RunStatus.parse(raw.get("status", RunStatus.RUNNING)),
            order=tuple(str(value) for value in raw.get("order", ())),
            levels=tuple(tuple(str(value) for value in level) for level in levels),
            steps=tuple(StepTrace.from_dict(entry) for entry in steps),
            ticks=int(raw.get("ticks", 0)),
        )


@dataclass(frozen=True, slots=True)
class RunRecord:
    """One entry of the append-only run history."""

    sequence: int
    run_id: str
    playbook_id: str
    status: RunStatus
    variables: Mapping[str, Any] = field(default_factory=dict)
    trace: ExecutionTrace | None = None

    def __post_init__(self) -> None:
        if (
            not isinstance(self.sequence, int)
            or isinstance(self.sequence, bool)
            or self.sequence < 1
        ):
            raise ValueError("Run sequence must be a positive integer")
        if not isinstance(self.run_id, str) or not self.run_id:
            raise ValueError("Run id cannot be blank")
        object.__setattr__(
            self, "playbook_id", validate_identifier(self.playbook_id, "playbook id")
        )
        object.__setattr__(self, "status", RunStatus.parse(self.status))
        if not isinstance(self.variables, Mapping):
            raise ValueError("Run variables must be a mapping")
        object.__setattr__(self, "variables", dict(self.variables))
        if self.trace is not None and not isinstance(self.trace, ExecutionTrace):
            raise ValueError("Run trace must be an ExecutionTrace")

    @property
    def ticks(self) -> int:
        """Return the abstract duration of the run."""
        return 0 if self.trace is None else self.trace.ticks

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "run_id": self.run_id,
            "playbook_id": self.playbook_id,
            "status": self.status.value,
            "variables": dict(self.variables),
            "trace": None if self.trace is None else self.trace.as_dict(),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> RunRecord:
        """Build a run record from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Run record must be a mapping")
        trace = raw.get("trace")
        variables = raw.get("variables", {})
        if not isinstance(variables, Mapping):
            raise ValueError("Run variables must be a mapping")
        return cls(
            sequence=int(raw.get("sequence", 1)),
            run_id=str(raw.get("run_id", "")),
            playbook_id=str(raw.get("playbook_id", "")),
            status=RunStatus.parse(raw.get("status", RunStatus.RUNNING)),
            variables=dict(variables),
            trace=None if trace is None else ExecutionTrace.from_dict(trace),
        )


@dataclass(frozen=True, slots=True)
class Schedule:
    """A deterministic, tick-based schedule for a playbook."""

    id: str
    playbook_id: str
    interval_ticks: int
    enabled: bool = True
    next_tick: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", validate_identifier(self.id, "schedule id"))
        object.__setattr__(
            self, "playbook_id", validate_identifier(self.playbook_id, "playbook id")
        )
        if (
            not isinstance(self.interval_ticks, int)
            or isinstance(self.interval_ticks, bool)
            or not 1 <= self.interval_ticks <= MAX_INTERVAL_TICKS
        ):
            raise ValueError(f"interval_ticks must be between 1 and {MAX_INTERVAL_TICKS}")
        if not isinstance(self.enabled, bool):
            raise ValueError("Schedule enabled flag must be boolean")
        if (
            not isinstance(self.next_tick, int)
            or isinstance(self.next_tick, bool)
            or self.next_tick < 0
        ):
            raise ValueError("Schedule next_tick must be a non-negative integer")

    def due(self, tick: int) -> bool:
        """Return whether the schedule fires at or before a tick."""
        return self.enabled and tick >= self.next_tick

    def advance(self) -> Schedule:
        """Return a copy moved to the next interval."""
        return Schedule(
            id=self.id,
            playbook_id=self.playbook_id,
            interval_ticks=self.interval_ticks,
            enabled=self.enabled,
            next_tick=self.next_tick + self.interval_ticks,
        )

    def skip_to(self, tick: int) -> Schedule:
        """Return a copy whose next tick is strictly after a tick."""
        if tick < self.next_tick:
            return self
        missed = (tick - self.next_tick) // self.interval_ticks + 1
        return Schedule(
            id=self.id,
            playbook_id=self.playbook_id,
            interval_ticks=self.interval_ticks,
            enabled=self.enabled,
            next_tick=self.next_tick + missed * self.interval_ticks,
        )

    def with_enabled(self, enabled: bool) -> Schedule:
        """Return a copy with another enabled flag."""
        return Schedule(
            id=self.id,
            playbook_id=self.playbook_id,
            interval_ticks=self.interval_ticks,
            enabled=enabled,
            next_tick=self.next_tick,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "playbook_id": self.playbook_id,
            "interval_ticks": self.interval_ticks,
            "enabled": self.enabled,
            "next_tick": self.next_tick,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Schedule:
        """Build a schedule from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Schedule payload must be a mapping")
        return cls(
            id=str(raw.get("id", "")),
            playbook_id=str(raw.get("playbook_id", "")),
            interval_ticks=int(raw.get("interval_ticks", 1)),
            enabled=bool(raw.get("enabled", True)),
            next_tick=int(raw.get("next_tick", 0)),
        )


@dataclass(frozen=True, slots=True)
class RollbackStep:
    """One planned compensation step, in reverse execution order."""

    step_id: str
    action_kind: str
    target: str = ""
    reason: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "step_id", validate_identifier(self.step_id, "step id"))
        object.__setattr__(self, "action_kind", normalize_action_kind(self.action_kind))
        if not isinstance(self.target, str):
            raise ValueError("Rollback target must be text")
        if not isinstance(self.reason, str):
            raise ValueError("Rollback reason must be text")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "step_id": self.step_id,
            "action_kind": self.action_kind,
            "target": self.target,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class RollbackPlan:
    """An ordered compensation plan for a completed or failed run."""

    run_id: str
    steps: tuple[RollbackStep, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.run_id, str) or not self.run_id:
            raise ValueError("Rollback run id cannot be blank")
        steps = tuple(self.steps)
        for entry in steps:
            if not isinstance(entry, RollbackStep):
                raise ValueError("Rollback steps must be RollbackStep values")
        object.__setattr__(self, "steps", steps)

    @property
    def size(self) -> int:
        """Return the number of compensation steps."""
        return len(self.steps)

    @property
    def is_empty(self) -> bool:
        """Return whether there is nothing to roll back."""
        return not self.steps

    def step_ids(self) -> tuple[str, ...]:
        """Return compensating step ids in application order."""
        return tuple(entry.step_id for entry in self.steps)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"run_id": self.run_id, "steps": [entry.as_dict() for entry in self.steps]}


@dataclass(frozen=True, slots=True)
class ExecutionPlan:
    """The deterministic ordering of a playbook before execution."""

    playbook_id: str
    order: tuple[str, ...] = ()
    levels: tuple[tuple[str, ...], ...] = ()
    edges: tuple[tuple[str, str], ...] = ()
    estimated_ticks: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "playbook_id", validate_identifier(self.playbook_id, "playbook id")
        )
        object.__setattr__(self, "order", tuple(self.order))
        object.__setattr__(self, "levels", tuple(tuple(level) for level in self.levels))
        edges = tuple((str(source), str(target)) for source, target in self.edges)
        object.__setattr__(self, "edges", edges)
        if (
            not isinstance(self.estimated_ticks, int)
            or isinstance(self.estimated_ticks, bool)
            or self.estimated_ticks < 0
        ):
            raise ValueError("Estimated ticks must be a non-negative integer")

    @property
    def width(self) -> int:
        """Return the widest parallel level."""
        return max((len(level) for level in self.levels), default=0)

    @property
    def depth(self) -> int:
        """Return the number of levels."""
        return len(self.levels)

    def level_of(self, step_id: str) -> int:
        """Return the level index of a step, or -1 when absent."""
        for index, level in enumerate(self.levels):
            if step_id in level:
                return index
        return -1

    def position_of(self, step_id: str) -> int:
        """Return the execution position of a step, or -1 when absent."""
        try:
            return self.order.index(step_id)
        except ValueError:
            return -1

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "playbook_id": self.playbook_id,
            "order": list(self.order),
            "levels": [list(level) for level in self.levels],
            "edges": [list(edge) for edge in self.edges],
            "estimated_ticks": self.estimated_ticks,
        }


def merge_issues(*groups: Iterable[ValidationIssue]) -> tuple[ValidationIssue, ...]:
    """Concatenate issue groups preserving their order."""
    merged: list[ValidationIssue] = []
    for group in groups:
        merged.extend(group)
    return tuple(merged)


def summarize_issues(issues: Iterable[ValidationIssue], limit: int = 5) -> str:
    """Render a short, deterministic summary of validation issues."""
    entries = tuple(issues)
    if not entries:
        return ""
    shown = entries[:limit]
    parts = [f"{entry.code}@{entry.path or '$'}" for entry in shown]
    remainder = len(entries) - len(shown)
    suffix = f" (+{remainder} more)" if remainder > 0 else ""
    return f"{len(entries)} issue(s): {', '.join(parts)}{suffix}"
