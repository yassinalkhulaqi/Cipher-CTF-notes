"""Deterministic dry-run execution for playbook documents.

The executor never performs an action: it walks the DAG in topological order,
resolves each step's inputs from variables and from the simulated outputs of
upstream steps, evaluates conditions with the safe expression language, and
records everything in an immutable trace.

Durations are abstract ticks (one per attempt plus one per declared input and
output), there is no wall clock and no randomness, so the same playbook and the
same variables always produce the same trace. ``fail_attempts`` on a step is an
explicit fault-injection knob used to exercise retry and rollback planning.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.playbooks.dag import StepGraph
from redscribe.v6.playbooks.expression import (
    ExpressionError,
    evaluate_condition,
)
from redscribe.v6.playbooks.types import (
    ExecutionPlan,
    ExecutionTrace,
    FailureMode,
    InputSource,
    Playbook,
    ResolvedInput,
    RollbackPlan,
    RollbackStep,
    RunRecord,
    RunStatus,
    StepSpec,
    StepStatus,
    StepTrace,
    VariableFrame,
    VariableScope,
    checksum_of,
)

DEFAULT_RUN_PREFIX = "run"


@dataclass(frozen=True, slots=True)
class DryRunOptions:
    """Knobs for one simulated run."""

    variables: Mapping[str, Any] = field(default_factory=dict)
    include_failed_in_rollback: bool = True
    record_outputs: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.variables, Mapping):
            raise ValueError("Run variables must be a mapping")
        object.__setattr__(self, "variables", dict(self.variables))


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    """A finished trace, its rollback plan and the final variable frame."""

    trace: ExecutionTrace
    rollback: RollbackPlan
    variables: VariableFrame

    @property
    def succeeded(self) -> bool:
        """Return whether the run succeeded without failures."""
        return self.trace.status is RunStatus.SUCCEEDED

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "trace": self.trace.as_dict(),
            "rollback": self.rollback.as_dict(),
            "variables": self.variables.as_dict(),
        }


def format_run_id(sequence: int, prefix: str = DEFAULT_RUN_PREFIX) -> str:
    """Return the canonical monotonic run identifier for a sequence."""
    if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 1:
        raise ValueError("Run sequence must be a positive integer")
    if not prefix or not prefix.isalpha():
        raise ValueError("Run prefix must be alphabetic")
    return f"{prefix}-{sequence:06d}"


def plan_playbook(playbook: Playbook) -> ExecutionPlan:
    """Compute the deterministic execution plan of a playbook.

    Raises ``DagError`` when the graph is cyclic or references unknown steps;
    callers should validate first.
    """
    if not isinstance(playbook, Playbook):
        raise ValueError("plan_playbook requires a Playbook")
    graph = StepGraph.from_steps(playbook.steps)
    order = graph.topological_order()
    levels = graph.levels()
    estimate = sum(step.cost() for step in playbook.steps)
    if playbook.policy.mode is FailureMode.RETRY:
        estimate *= playbook.policy.max_attempts
    return ExecutionPlan(
        playbook_id=playbook.id,
        order=order,
        levels=levels,
        edges=graph.edge_pairs(),
        estimated_ticks=estimate,
    )


def _resolve_inputs(
    step: StepSpec,
    frame: VariableFrame,
    traces: Mapping[str, StepTrace],
) -> tuple[tuple[ResolvedInput, ...], tuple[str, ...]]:
    """Bind every input of a step, collecting failure reasons."""
    resolved: list[ResolvedInput] = []
    problems: list[str] = []
    for binding in step.inputs:
        if binding.source is InputSource.VARIABLE:
            if frame.has(binding.ref):
                resolved.append(
                    ResolvedInput(
                        name=binding.name,
                        source=binding.source,
                        ref=binding.ref,
                        value=frame.get(binding.ref),
                    )
                )
            elif binding.default is not None or not binding.required:
                resolved.append(
                    ResolvedInput(
                        name=binding.name,
                        source=binding.source,
                        ref=binding.ref,
                        value=binding.default,
                        note="default",
                    )
                )
            else:
                problems.append(f"unresolved variable input: {binding.name} <- {binding.ref}")
                resolved.append(
                    ResolvedInput(
                        name=binding.name,
                        source=binding.source,
                        ref=binding.ref,
                        resolved=False,
                        note="missing variable",
                    )
                )
        elif binding.source is InputSource.OUTPUT:
            reference = binding.output_ref
            source_step = "" if reference is None else reference[0]
            output_name = "" if reference is None else reference[1]
            upstream = traces.get(source_step)
            if upstream is not None and output_name in upstream.outputs:
                resolved.append(
                    ResolvedInput(
                        name=binding.name,
                        source=binding.source,
                        ref=binding.ref,
                        value=upstream.outputs[output_name],
                    )
                )
            elif binding.default is not None or not binding.required:
                resolved.append(
                    ResolvedInput(
                        name=binding.name,
                        source=binding.source,
                        ref=binding.ref,
                        value=binding.default,
                        note="default",
                    )
                )
            else:
                problems.append(f"unresolved output input: {binding.name} <- {binding.ref}")
                resolved.append(
                    ResolvedInput(
                        name=binding.name,
                        source=binding.source,
                        ref=binding.ref,
                        resolved=False,
                        note="missing output",
                    )
                )
        else:
            resolved.append(
                ResolvedInput(
                    name=binding.name,
                    source=binding.source,
                    ref="",
                    value=binding.default,
                    note="literal",
                )
            )
    return tuple(resolved), tuple(problems)


def _simulate_outputs(
    step: StepSpec,
    resolved: tuple[ResolvedInput, ...],
) -> dict[str, Any]:
    """Derive deterministic output values from a step and its resolved inputs."""
    digest = checksum_of(
        {
            "step": step.id,
            "action": step.action.as_dict(),
            "inputs": [entry.as_dict() for entry in resolved],
        }
    )[:12]
    return {name: f"{step.id}:{name}:{digest}" for name in step.outputs}


def _step_frame(base: VariableFrame, step: StepSpec) -> VariableFrame:
    """Overlay a step's own variables at the step scope."""
    values = {variable.name: variable.value for variable in step.variables}
    return base.with_scope(VariableScope.STEP, values) if values else base


def execute_dry_run(
    playbook: Playbook,
    *,
    run_id: str,
    options: DryRunOptions | None = None,
) -> ExecutionResult:
    """Simulate a playbook run and return its trace, rollback plan and frame."""
    if not isinstance(playbook, Playbook):
        raise ValueError("execute_dry_run requires a Playbook")
    if not isinstance(run_id, str) or not run_id:
        raise ValueError("run_id cannot be blank")
    active = DryRunOptions() if options is None else options
    graph = StepGraph.from_steps(playbook.steps)
    order = graph.topological_order()
    levels = graph.levels()
    frame = VariableFrame.for_playbook(playbook.variables, active.variables)
    policy = playbook.policy
    traces: dict[str, StepTrace] = {}
    failed: set[str] = set()
    stopped = False
    total_ticks = 0
    for step_id in order:
        step = graph.require(step_id)
        if stopped:
            traces[step_id] = StepTrace(step_id=step_id, status=StepStatus.PENDING)
            continue
        blocked = [
            dependency
            for dependency in step.depends_on
            if dependency in traces
            and traces[dependency].status in {StepStatus.FAILED, StepStatus.SKIPPED}
        ]
        if blocked:
            traces[step_id] = StepTrace(
                step_id=step_id,
                status=StepStatus.SKIPPED,
                message=f"blocked by upstream step: {blocked[0]}",
            )
            continue
        step_frame = _step_frame(frame, step)
        if step.has_condition:
            try:
                condition = evaluate_condition(step.when, step_frame.values)
            except ExpressionError as error:
                traces[step_id] = StepTrace(
                    step_id=step_id,
                    status=StepStatus.FAILED,
                    message=f"condition error: {error}",
                )
                failed.add(step_id)
                if policy.mode is not FailureMode.CONTINUE:
                    stopped = True
                continue
            if not condition:
                traces[step_id] = StepTrace(
                    step_id=step_id,
                    status=StepStatus.SKIPPED,
                    message=f"condition is false: {step.when.strip()}",
                )
                continue
        resolved, problems = _resolve_inputs(step, step_frame, traces)
        budget = max(1, policy.attempts_for(0))
        attempts = 0
        ticks = 0
        outputs: dict[str, Any] = {}
        while attempts < budget:
            attempts += 1
            ticks += step.cost()
            if attempts <= step.fail_attempts:
                continue
            outputs = _simulate_outputs(step, resolved) if active.record_outputs else {}
            break
        total_ticks += ticks
        if problems:
            traces[step_id] = StepTrace(
                step_id=step_id,
                status=StepStatus.FAILED,
                attempts=attempts,
                resolved_inputs=resolved,
                ticks=ticks,
                message=f"input resolution failed: {problems[0]}",
            )
            failed.add(step_id)
            if policy.mode is not FailureMode.CONTINUE:
                stopped = True
            continue
        success = attempts > step.fail_attempts
        if not success:
            traces[step_id] = StepTrace(
                step_id=step_id,
                status=StepStatus.FAILED,
                attempts=attempts,
                resolved_inputs=resolved,
                ticks=ticks,
                message=f"simulated failure after {attempts} attempt(s)",
            )
            failed.add(step_id)
            if policy.mode is not FailureMode.CONTINUE:
                stopped = True
            continue
        traces[step_id] = StepTrace(
            step_id=step_id,
            status=StepStatus.OK,
            attempts=attempts,
            resolved_inputs=resolved,
            outputs=outputs,
            ticks=ticks,
        )
    ordered = tuple(traces[step_id] for step_id in order)
    status = _run_status(ordered)
    trace = ExecutionTrace(
        run_id=run_id,
        playbook_id=playbook.id,
        status=status,
        order=order,
        levels=levels,
        steps=ordered,
        ticks=total_ticks,
    )
    rollback = plan_rollback(
        trace,
        playbook,
        include_failed=active.include_failed_in_rollback,
    )
    return ExecutionResult(trace=trace, rollback=rollback, variables=frame)


def _run_status(steps: tuple[StepTrace, ...]) -> RunStatus:
    """Derive the aggregate run status from step outcomes."""
    failed = any(entry.status is StepStatus.FAILED for entry in steps)
    pending = any(entry.status is StepStatus.PENDING for entry in steps)
    if not failed:
        return RunStatus.SUCCEEDED
    return RunStatus.FAILED if pending else RunStatus.PARTIAL


def plan_rollback(
    trace: ExecutionTrace,
    playbook: Playbook,
    *,
    include_failed: bool = True,
) -> RollbackPlan:
    """Plan compensation steps in reverse execution order.

    Successfully completed steps are always undone; a failed step is included
    when ``include_failed`` is set because a dry-run failure may still have
    produced partial state. The plan is ordered by descending execution
    position so it can be applied front to back.
    """
    if not isinstance(trace, ExecutionTrace):
        raise ValueError("plan_rollback requires an ExecutionTrace")
    if not isinstance(playbook, Playbook):
        raise ValueError("plan_rollback requires a Playbook")
    positions = {step_id: index for index, step_id in enumerate(trace.order)}
    wanted = {StepStatus.OK}
    if include_failed:
        wanted.add(StepStatus.FAILED)
    entries: list[tuple[int, RollbackStep]] = []
    for step_trace in trace.steps:
        if step_trace.status not in wanted:
            continue
        step = playbook.step(step_trace.step_id)
        if step is None:
            continue
        reason = "completed" if step_trace.status is StepStatus.OK else "failed"
        entries.append(
            (
                positions.get(step_trace.step_id, -1),
                RollbackStep(
                    step_id=step.id,
                    action_kind=step.action.kind,
                    target=step.action.target,
                    reason=reason,
                ),
            )
        )
    entries.sort(key=lambda pair: (-pair[0], pair[1].step_id))
    return RollbackPlan(run_id=trace.run_id, steps=tuple(entry for _, entry in entries))


def make_run_record(
    sequence: int,
    result: ExecutionResult,
    *,
    variables: Mapping[str, Any] | None = None,
) -> RunRecord:
    """Wrap an execution result into an append-only run record."""
    if not isinstance(result, ExecutionResult):
        raise ValueError("make_run_record requires an ExecutionResult")
    payload = (
        {name: result.variables.get(name) for name in result.variables.names()}
        if variables is None
        else dict(variables)
    )
    return RunRecord(
        sequence=sequence,
        run_id=result.trace.run_id,
        playbook_id=result.trace.playbook_id,
        status=result.trace.status,
        variables=payload,
        trace=result.trace,
    )


def summarize_trace(trace: ExecutionTrace) -> str:
    """Render a one-line deterministic summary of a trace."""
    counts = trace.counts()
    parts = [f"{name}={count}" for name, count in counts.items() if count]
    return f"{trace.run_id} {trace.status.value} ticks={trace.ticks} {' '.join(parts)}".strip()
