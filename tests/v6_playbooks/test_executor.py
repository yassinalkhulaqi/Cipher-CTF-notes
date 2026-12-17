"""Tests for deterministic dry-run execution and rollback planning."""

from __future__ import annotations

import pytest

from redscribe.v6.playbooks import (
    DryRunOptions,
    ExecutionResult,
    FailurePolicy,
    InputBinding,
    StepStatus,
    Variable,
    execute_dry_run,
    format_run_id,
    make_run_record,
    plan_playbook,
    plan_rollback,
    summarize_trace,
)
from redscribe.v6.playbooks.types import RunStatus

from .helpers import (
    diamond_playbook,
    linear_playbook,
    make_playbook,
    make_step,
    variable_playbook,
)


def run(playbook, run_id: str = "run-000001", variables=None) -> ExecutionResult:  # type: ignore[no-untyped-def]
    """Execute a playbook with default options."""
    return execute_dry_run(
        playbook,
        run_id=run_id,
        options=DryRunOptions(variables={} if variables is None else variables),
    )


class TestRunId:
    def test_format(self) -> None:
        assert format_run_id(1) == "run-000001"
        assert format_run_id(42, prefix="play") == "play-000042"

    @pytest.mark.parametrize("sequence", [0, -1, True, 1.5])
    def test_rejects_bad_sequence(self, sequence: object) -> None:
        with pytest.raises(ValueError):
            format_run_id(sequence)  # type: ignore[arg-type]

    def test_rejects_bad_prefix(self) -> None:
        with pytest.raises(ValueError):
            format_run_id(1, prefix="run1")


class TestPlan:
    def test_linear_plan(self) -> None:
        plan = plan_playbook(linear_playbook())
        assert plan.order == ("scout", "scan", "report")
        assert plan.levels == (("scout",), ("scan",), ("report",))
        assert plan.edges == (("scan", "report"), ("scout", "scan"))
        assert plan.estimated_ticks == 7
        assert plan.depth == 3
        assert plan.width == 1

    def test_diamond_plan(self) -> None:
        plan = plan_playbook(diamond_playbook())
        assert plan.order == ("root", "left", "right", "sink")
        assert plan.levels == (("root",), ("left", "right"), ("sink",))
        assert plan.estimated_ticks == 11
        assert plan.width == 2

    def test_retry_multiplies_estimate(self) -> None:
        playbook = make_playbook(
            (make_step("a"), make_step("b")),
            policy=FailurePolicy.retry(3),
        )
        assert plan_playbook(playbook).estimated_ticks == 6

    def test_plan_requires_playbook(self) -> None:
        with pytest.raises(ValueError):
            plan_playbook("nope")  # type: ignore[arg-type]

    def test_plan_rejects_cycles(self) -> None:
        from redscribe.v6.playbooks.dag import DagError

        playbook = make_playbook(
            (
                make_step("a", depends_on=("b",)),
                make_step("b", depends_on=("a",)),
            )
        )
        with pytest.raises(DagError):
            plan_playbook(playbook)


class TestLinearExecution:
    def test_statuses_and_ticks(self) -> None:
        result = run(linear_playbook())
        trace = result.trace
        assert trace.status is RunStatus.SUCCEEDED
        assert trace.ticks == 7
        assert trace.order == ("scout", "scan", "report")
        assert [entry.status for entry in trace.steps] == [
            StepStatus.OK,
            StepStatus.OK,
            StepStatus.OK,
        ]
        assert trace.completed() == ("scout", "scan", "report")
        assert result.succeeded

    def test_outputs_flow_between_steps(self) -> None:
        trace = run(linear_playbook()).trace
        scout = trace.step("scout")
        scan = trace.step("scan")
        assert scout is not None
        assert scan is not None
        assert "hosts" in scout.outputs
        assert scan.input("targets").value == scout.outputs["hosts"]  # type: ignore[union-attr]

    def test_outputs_are_deterministic(self) -> None:
        first = run(linear_playbook()).trace
        second = run(linear_playbook()).trace
        assert first.as_dict() == second.as_dict()

    def test_run_id_is_recorded(self) -> None:
        assert run(linear_playbook(), run_id="run-000007").trace.run_id == "run-000007"

    def test_requires_run_id(self) -> None:
        with pytest.raises(ValueError):
            execute_dry_run(linear_playbook(), run_id="")
        with pytest.raises(ValueError):
            execute_dry_run("nope", run_id="run-000001")  # type: ignore[arg-type]


class TestVariablesAndConditions:
    def test_condition_true_flow(self) -> None:
        result = run(variable_playbook())
        assert result.trace.status is RunStatus.SUCCEEDED
        assert result.trace.status_of("gate") is StepStatus.OK
        collect = result.trace.step("collect")
        assert collect is not None
        assert collect.input("mode").value == "fast"  # type: ignore[union-attr]
        assert collect.input("decision").value.startswith("gate:decision:")  # type: ignore[union-attr]

    def test_run_variables_override_playbook(self) -> None:
        result = run(variable_playbook(), variables={"approved": False})
        assert result.trace.status_of("gate") is StepStatus.SKIPPED
        assert result.trace.status_of("collect") is StepStatus.SKIPPED
        assert result.trace.status is RunStatus.SUCCEEDED
        assert result.trace.ticks == 0
        assert "condition is false" in result.trace.step("gate").message  # type: ignore[union-attr]

    def test_condition_error_fails_step(self) -> None:
        playbook = make_playbook((make_step("a", when="mystery > 1"),))
        result = run(playbook)
        assert result.trace.status_of("a") is StepStatus.FAILED
        assert "condition error" in result.trace.step("a").message  # type: ignore[union-attr]

    def test_step_variables_use_step_scope(self) -> None:
        playbook = make_playbook(
            (
                make_step(
                    "a",
                    inputs=(InputBinding(name="mode", ref="mode"),),
                    variables=(Variable(name="mode", value="local", scope="step"),),
                ),
            ),
            variables=(Variable(name="mode", value="global"),),
        )
        trace = run(playbook).trace
        assert trace.step("a").input("mode").value == "local"  # type: ignore[union-attr]

    def test_missing_variable_input_fails(self) -> None:
        playbook = make_playbook((make_step("a", inputs=(InputBinding(name="x", ref="missing"),)),))
        result = run(playbook)
        entry = result.trace.step("a")
        assert entry is not None
        assert entry.status is StepStatus.FAILED
        assert "input resolution failed" in entry.message
        assert entry.input("x").resolved is False  # type: ignore[union-attr]

    def test_optional_variable_input_defaults(self) -> None:
        playbook = make_playbook(
            (
                make_step(
                    "a",
                    inputs=(InputBinding(name="x", ref="missing", required=False, default=5),),
                ),
            )
        )
        entry = run(playbook).trace.step("a")
        assert entry is not None
        assert entry.status is StepStatus.OK
        assert entry.input("x").value == 5  # type: ignore[union-attr]
        assert entry.input("x").note == "default"  # type: ignore[union-attr]

    def test_output_input_defaults_when_upstream_skipped(self) -> None:
        playbook = make_playbook(
            (
                make_step("a", when="false", outputs=("x",)),
                make_step(
                    "b",
                    inputs=(
                        InputBinding(name="x", source="output", ref="a.x", default="fallback"),
                    ),
                ),
            )
        )
        trace = run(playbook).trace
        assert trace.status_of("a") is StepStatus.SKIPPED
        assert trace.status_of("b") is StepStatus.OK
        assert trace.step("b").input("x").value == "fallback"  # type: ignore[union-attr]

    def test_literal_input(self) -> None:
        playbook = make_playbook(
            (make_step("a", inputs=(InputBinding(name="x", source="literal", default=[1, 2]),)),)
        )
        entry = run(playbook).trace.step("a")
        assert entry is not None
        assert entry.input("x").value == (1, 2)  # type: ignore[union-attr]
        assert entry.input("x").note == "literal"  # type: ignore[union-attr]


class TestFailurePolicies:
    def test_stop_leaves_later_steps_pending(self) -> None:
        playbook = make_playbook(
            (
                make_step("a", fail_attempts=1),
                make_step("b"),
                make_step("c", depends_on=("a",)),
            )
        )
        trace = run(playbook).trace
        assert trace.status_of("a") is StepStatus.FAILED
        assert trace.status_of("b") is StepStatus.PENDING
        assert trace.status_of("c") is StepStatus.PENDING
        assert trace.status is RunStatus.FAILED

    def test_continue_runs_independent_steps(self) -> None:
        playbook = make_playbook(
            (
                make_step("a", fail_attempts=1),
                make_step("b"),
                make_step("c", depends_on=("a",)),
            ),
            policy=FailurePolicy.continue_(),
        )
        trace = run(playbook).trace
        assert trace.status_of("a") is StepStatus.FAILED
        assert trace.status_of("b") is StepStatus.OK
        assert trace.status_of("c") is StepStatus.SKIPPED
        assert "blocked by upstream step: a" in trace.step("c").message  # type: ignore[union-attr]
        assert trace.status is RunStatus.PARTIAL

    def test_retry_recovers(self) -> None:
        playbook = make_playbook((make_step("a", fail_attempts=1),), policy=FailurePolicy.retry(3))
        trace = run(playbook).trace
        entry = trace.step("a")
        assert entry is not None
        assert entry.status is StepStatus.OK
        assert entry.attempts == 2
        assert entry.ticks == 2

    def test_retry_exhausted(self) -> None:
        playbook = make_playbook((make_step("a", fail_attempts=5),), policy=FailurePolicy.retry(2))
        trace = run(playbook).trace
        entry = trace.step("a")
        assert entry is not None
        assert entry.status is StepStatus.FAILED
        assert entry.attempts == 2
        assert "simulated failure after 2 attempt(s)" in entry.message

    def test_condition_failure_honours_continue(self) -> None:
        playbook = make_playbook(
            (
                make_step("a", when="mystery > 1"),
                make_step("b"),
            ),
            policy=FailurePolicy.continue_(),
        )
        trace = run(playbook).trace
        assert trace.status_of("a") is StepStatus.FAILED
        assert trace.status_of("b") is StepStatus.OK
        assert trace.status is RunStatus.PARTIAL


class TestOutputRecording:
    def test_outputs_can_be_disabled(self) -> None:
        result = execute_dry_run(
            linear_playbook(),
            run_id="run-000001",
            options=DryRunOptions(record_outputs=False),
        )
        assert result.trace.step("scout").outputs == {}  # type: ignore[union-attr]
        assert result.trace.status_of("scan") is StepStatus.FAILED

    def test_diamond_all_inputs_resolve(self) -> None:
        trace = run(diamond_playbook()).trace
        sink = trace.step("sink")
        assert sink is not None
        assert sink.status is StepStatus.OK
        assert sink.input("from_left").resolved  # type: ignore[union-attr]
        assert sink.input("from_right").resolved  # type: ignore[union-attr]

    def test_options_require_mapping(self) -> None:
        with pytest.raises(ValueError):
            DryRunOptions(variables=["nope"])  # type: ignore[arg-type]


class TestRollback:
    def test_reverse_order_includes_failed(self) -> None:
        playbook = make_playbook(
            (
                make_step("a"),
                make_step("b", depends_on=("a",)),
                make_step("c", depends_on=("b",), fail_attempts=1),
            )
        )
        result = run(playbook)
        assert result.trace.status_of("c") is StepStatus.FAILED
        plan = result.rollback
        assert plan.run_id == "run-000001"
        assert plan.step_ids() == ("c", "b", "a")
        reasons = {entry.step_id: entry.reason for entry in plan.steps}
        assert reasons == {"c": "failed", "b": "completed", "a": "completed"}

    def test_failed_step_can_be_excluded(self) -> None:
        playbook = make_playbook(
            (
                make_step("a"),
                make_step("b", depends_on=("a",), fail_attempts=1),
            )
        )
        result = execute_dry_run(
            playbook,
            run_id="run-000001",
            options=DryRunOptions(include_failed_in_rollback=False),
        )
        assert result.rollback.step_ids() == ("a",)

    def test_rollback_of_skipped_chain_is_empty(self) -> None:
        playbook = make_playbook((make_step("a", when="false"),))
        assert run(playbook).rollback.is_empty

    def test_plan_rollback_recomputes(self) -> None:
        result = run(linear_playbook())
        recomputed = plan_rollback(result.trace, linear_playbook())
        assert recomputed == result.rollback
        with pytest.raises(ValueError):
            plan_rollback("nope", linear_playbook())  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            plan_rollback(result.trace, "nope")  # type: ignore[arg-type]


class TestRunRecord:
    def test_make_run_record(self) -> None:
        result = run(linear_playbook())
        record = make_run_record(1, result)
        assert record.sequence == 1
        assert record.run_id == "run-000001"
        assert record.status is RunStatus.SUCCEEDED
        assert record.trace == result.trace
        assert record.variables == {}

    def test_make_run_record_explicit_variables(self) -> None:
        result = run(linear_playbook())
        record = make_run_record(2, result, variables={"mode": "fast"})
        assert record.variables == {"mode": "fast"}

    def test_make_run_record_requires_result(self) -> None:
        with pytest.raises(ValueError):
            make_run_record(1, "nope")  # type: ignore[arg-type]


class TestSummaries:
    def test_summarize_trace(self) -> None:
        line = summarize_trace(run(linear_playbook()).trace)
        assert "run-000001" in line
        assert "succeeded" in line
        assert "ticks=7" in line
        assert "ok=3" in line

    def test_summarize_partial(self) -> None:
        playbook = make_playbook(
            (
                make_step("a", fail_attempts=1),
                make_step("b"),
            ),
            policy=FailurePolicy.continue_(),
        )
        line = summarize_trace(run(playbook).trace)
        assert "partial" in line
        assert "failed=1" in line

    def test_result_as_dict(self) -> None:
        result = run(linear_playbook())
        payload = result.as_dict()
        assert set(payload) == {"trace", "rollback", "variables"}
        assert payload["trace"]["run_id"] == "run-000001"  # type: ignore[index]
