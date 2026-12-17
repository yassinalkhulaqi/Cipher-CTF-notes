"""Tests for the immutable playbook orchestrator models."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.playbooks import (
    ActionDescriptor,
    ExecutionPlan,
    ExecutionTrace,
    FailureMode,
    FailurePolicy,
    InputBinding,
    InputSource,
    Playbook,
    ResolvedInput,
    RollbackPlan,
    RollbackStep,
    RunRecord,
    RunStatus,
    Schedule,
    StepSpec,
    StepStatus,
    StepTrace,
    Variable,
    VariableFrame,
    VariableScope,
    checksum_of,
    freeze_value,
    is_json_scalar,
    merge_issues,
    normalize_action_kind,
    normalize_tag,
    parse_output_ref,
    summarize_issues,
    validate_identifier,
    validate_name,
)

from .helpers import make_playbook, make_step


class TestEnums:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("pending", StepStatus.PENDING),
            (" RUNNING ", StepStatus.RUNNING),
            ("ok", StepStatus.OK),
            ("Skipped", StepStatus.SKIPPED),
            ("failed", StepStatus.FAILED),
        ],
    )
    def test_step_status_parse(self, raw: str, expected: StepStatus) -> None:
        assert StepStatus.parse(raw) is expected
        assert StepStatus.parse(expected) is expected
        assert expected.as_dict() == expected.value

    def test_step_status_properties(self) -> None:
        assert not StepStatus.PENDING.is_terminal
        assert not StepStatus.RUNNING.is_terminal
        assert StepStatus.OK.is_terminal
        assert StepStatus.SKIPPED.is_terminal
        assert StepStatus.FAILED.is_terminal
        assert StepStatus.OK.is_success
        assert not StepStatus.SKIPPED.is_success

    @pytest.mark.parametrize("raw", ["", "done", "unknown"])
    def test_step_status_rejects_unknown(self, raw: str) -> None:
        with pytest.raises(ValueError, match="Unknown step status"):
            StepStatus.parse(raw)

    def test_run_status(self) -> None:
        assert RunStatus.parse("SUCCEEDED") is RunStatus.SUCCEEDED
        assert not RunStatus.RUNNING.is_final
        assert RunStatus.FAILED.is_final
        assert RunStatus.PARTIAL.as_dict() == "partial"
        with pytest.raises(ValueError, match="Unknown run status"):
            RunStatus.parse("done")

    def test_failure_mode(self) -> None:
        assert FailureMode.parse("Retry") is FailureMode.RETRY
        assert FailureMode.CONTINUE.as_dict() == "continue"
        with pytest.raises(ValueError, match="Unknown failure mode"):
            FailureMode.parse("abort")

    def test_variable_scope_rank(self) -> None:
        assert VariableScope.DEFAULT.rank < VariableScope.PLAYBOOK.rank
        assert VariableScope.PLAYBOOK.rank < VariableScope.RUN.rank
        assert VariableScope.RUN.rank < VariableScope.STEP.rank
        assert VariableScope.STEP.dominates("playbook")
        assert not VariableScope.DEFAULT.dominates("run")
        with pytest.raises(ValueError, match="Unknown variable scope"):
            VariableScope.parse("global")

    def test_input_source(self) -> None:
        assert InputSource.parse(" Output ") is InputSource.OUTPUT
        assert InputSource.LITERAL.as_dict() == "literal"
        with pytest.raises(ValueError, match="Unknown input source"):
            InputSource.parse("file")


class TestIdValidation:
    @pytest.mark.parametrize("raw", ["scout", "step-1", "a.b_c", "A1"])
    def test_identifier_accepts(self, raw: str) -> None:
        assert validate_identifier(raw) == raw

    @pytest.mark.parametrize("raw", ["", "-bad", "has space", "x" * 129, 3])
    def test_identifier_rejects(self, raw: object) -> None:
        with pytest.raises(ValueError):
            validate_identifier(raw)

    @pytest.mark.parametrize("raw", ["mode", "_private", "with-dash"])
    def test_name_accepts(self, raw: str) -> None:
        assert validate_name(raw) == raw

    @pytest.mark.parametrize("raw", ["", "1mode", "has space", "x" * 65])
    def test_name_rejects(self, raw: str) -> None:
        with pytest.raises(ValueError):
            validate_name(raw)

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("Recon Scan", "recon_scan"),
            ("collect-evidence", "collect_evidence"),
            ("  HTTP  Fetch ", "http_fetch"),
        ],
    )
    def test_action_kind_normalization(self, raw: str, expected: str) -> None:
        assert normalize_action_kind(raw) == expected

    @pytest.mark.parametrize("raw", ["", "1bad", "bad kind!", "UPPER CASE IS OK"])
    def test_action_kind_accepts_after_normalization(self, raw: str) -> None:
        if raw == "UPPER CASE IS OK":
            assert normalize_action_kind(raw) == "upper_case_is_ok"
        else:
            with pytest.raises(ValueError):
                normalize_action_kind(raw)

    def test_tag_normalization(self) -> None:
        assert normalize_tag(" Red Team ") == "red-team"
        assert normalize_tag("web_app") == "web-app"
        with pytest.raises(ValueError):
            normalize_tag("")

    def test_output_reference(self) -> None:
        assert parse_output_ref("scout.hosts") == ("scout", "hosts")
        assert parse_output_ref("scan:ports") == ("scan", "ports")
        with pytest.raises(ValueError, match=r"step\.output"):
            parse_output_ref("hosts")

    def test_freeze_value(self) -> None:
        assert freeze_value(None) is None
        assert freeze_value(3) == 3
        assert freeze_value(1.5) == 1.5
        assert freeze_value("text") == "text"
        assert freeze_value([1, "two"]) == (1, "two")
        assert freeze_value((True,)) == (True,)
        with pytest.raises(ValueError):
            freeze_value({"nested": 1})
        with pytest.raises(ValueError):
            freeze_value(float("nan"))
        with pytest.raises(ValueError):
            freeze_value([object()])

    def test_is_json_scalar(self) -> None:
        assert is_json_scalar("text")
        assert is_json_scalar(1.5)
        assert is_json_scalar(None)
        assert not is_json_scalar(float("inf"))
        assert not is_json_scalar([1])

    def test_checksum_is_canonical(self) -> None:
        assert checksum_of({"b": 1, "a": 2}) == checksum_of({"a": 2, "b": 1})
        assert checksum_of({"a": 1}) != checksum_of({"a": 2})
        assert len(checksum_of(None)) == 64


class TestActionDescriptor:
    def test_normalizes_kind_and_freezes_params(self) -> None:
        params = {"z": 1, "a": "text"}
        action = ActionDescriptor(kind=" Recon Scan ", target=" host/1 ", params=params)
        assert action.kind == "recon_scan"
        assert action.target == "host/1"
        assert action.params == {"a": "text", "z": 1}
        params["later"] = True
        assert "later" not in action.params

    def test_param_helpers(self) -> None:
        action = ActionDescriptor(kind="scan", params={"mode": "fast"})
        assert action.param("mode") == "fast"
        assert action.param("missing", 7) == 7
        updated = action.with_param("depth", 2)
        assert updated.params == {"depth": 2, "mode": "fast"}
        assert action.without_param("mode").params == {}
        assert action.without_param("nope").params == {"mode": "fast"}

    def test_rejects_bad_input(self) -> None:
        with pytest.raises(ValueError):
            ActionDescriptor(kind="")
        with pytest.raises(ValueError):
            ActionDescriptor(kind="scan", params={"bad key": 1})
        with pytest.raises(ValueError):
            ActionDescriptor(kind="scan", params={"key": {"nested": 1}})

    def test_round_trip(self) -> None:
        action = ActionDescriptor(kind="collect", target="host", params={"count": 2})
        assert ActionDescriptor.from_dict(action.as_dict()) == action
        with pytest.raises(ValueError):
            ActionDescriptor.from_dict({"kind": ""})  # type: ignore[arg-type]


class TestInputBinding:
    def test_output_binding(self) -> None:
        binding = InputBinding(name="hosts", source="output", ref="scout.hosts")
        assert binding.source is InputSource.OUTPUT
        assert binding.output_ref == ("scout", "hosts")

    def test_variable_binding(self) -> None:
        binding = InputBinding(name="mode", ref="mode", required=False)
        assert binding.source is InputSource.VARIABLE
        assert binding.output_ref is None
        assert binding.as_dict()["required"] is False

    def test_literal_binding(self) -> None:
        binding = InputBinding(name="limit", source="literal", default=[1, 2])
        assert binding.default == (1, 2)

    def test_rejects_invalid(self) -> None:
        with pytest.raises(ValueError):
            InputBinding(name="bad name")
        with pytest.raises(ValueError):
            InputBinding(name="x", source="output", ref="nodot")
        with pytest.raises(ValueError):
            InputBinding(name="x", source="literal", ref="value")

    def test_round_trip(self) -> None:
        binding = InputBinding(name="x", source="literal", default=3)
        assert InputBinding.from_dict(binding.as_dict()) == binding


class TestStepSpec:
    def test_basic_properties(self) -> None:
        step = make_step("scout", outputs=("hosts", "ports"))
        assert step.id == "scout"
        assert step.title == "Step scout"
        assert step.output_ref("hosts") == "scout.hosts"
        assert step.cost() == 3
        assert not step.has_condition

    def test_input_lookup(self) -> None:
        step = make_step("scan", inputs=(InputBinding(name="targets", ref="mode"),))
        assert step.input("targets") is not None
        assert step.input("missing") is None

    def test_dependency_helpers(self) -> None:
        step = make_step("scan", depends_on=("scout",))
        assert step.with_dependency("enum").depends_on == ("scout", "enum")
        assert step.with_dependency("scout") is step
        assert step.without_dependency("scout").depends_on == ()
        assert step.without_dependency("missing").depends_on == ("scout",)

    def test_rejects_invalid(self) -> None:
        with pytest.raises(ValueError):
            StepSpec(id="", title="x", action=ActionDescriptor(kind="scan"))
        with pytest.raises(ValueError):
            StepSpec(id="a", title=" ", action=ActionDescriptor(kind="scan"))
        with pytest.raises(ValueError):
            make_step("a", outputs=("x", "x"))
        with pytest.raises(ValueError):
            make_step("a", depends_on=("b", "b"))
        with pytest.raises(ValueError):
            make_step("a", fail_attempts=-1)
        with pytest.raises(ValueError):
            make_step("a", inputs=(InputBinding(name="x"), InputBinding(name="x")))

    def test_round_trip(self) -> None:
        step = make_step(
            "scan",
            depends_on=("scout",),
            outputs=("ports",),
            inputs=(InputBinding(name="targets", source="output", ref="scout.hosts"),),
            when="mode == 'fast'",
            fail_attempts=1,
            variables=(Variable(name="local", value=1, scope="step"),),
        )
        assert StepSpec.from_dict(step.as_dict()) == step

    def test_from_dict_rejects_bad_shapes(self) -> None:
        with pytest.raises(ValueError):
            StepSpec.from_dict({"id": "a", "title": "A", "action": "scan"})  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            StepSpec.from_dict(
                {"id": "a", "title": "A", "action": {"kind": "scan"}, "inputs": "nope"}  # type: ignore[arg-type]
            )


class TestVariable:
    def test_scope_parsing(self) -> None:
        variable = Variable(name="mode", value="fast", scope="run")
        assert variable.scope is VariableScope.RUN
        assert variable.with_scope("step").scope is VariableScope.STEP
        assert variable.with_value(3).value == 3

    def test_rejects_invalid(self) -> None:
        with pytest.raises(ValueError):
            Variable(name="1bad")
        with pytest.raises(ValueError):
            Variable(name="x", value={"mapping": 1})

    def test_round_trip(self) -> None:
        variable = Variable(name="hosts", value=[1, 2], scope="run")
        restored = Variable.from_dict(variable.as_dict())
        assert restored.name == variable.name
        assert restored.value == (1, 2)
        assert restored.scope is VariableScope.RUN


class TestVariableFrame:
    def test_scope_precedence(self) -> None:
        frame = VariableFrame.of(
            (
                Variable(name="mode", value="default", scope="default"),
                Variable(name="mode", value="playbook", scope="playbook"),
                Variable(name="mode", value="run", scope="run"),
            )
        )
        assert frame.get("mode") == "run"
        assert frame.scope_of("mode") is VariableScope.RUN
        assert len(frame.shadowed("mode")) == 2

    def test_same_scope_last_wins(self) -> None:
        frame = VariableFrame.of(
            (
                Variable(name="x", value=1),
                Variable(name="x", value=2),
            )
        )
        assert frame.get("x") == 2

    def test_precedence_is_order_independent(self) -> None:
        frame = VariableFrame.of(
            (
                Variable(name="x", value="run", scope="run"),
                Variable(name="x", value="default", scope="default"),
            )
        )
        assert frame.get("x") == "run"

    def test_mapping_helpers(self) -> None:
        frame = VariableFrame.from_mapping({"b": 2, "a": 1}, scope="run")
        assert frame.names() == ("a", "b")
        assert frame.has("a")
        assert not frame.has("c")
        assert frame.require("a") == 1
        with pytest.raises(KeyError):
            frame.require("c")
        assert frame.get("c", 9) == 9
        assert frame.as_dict() == {
            "values": {"a": 1, "b": 2},
            "scopes": {"a": "run", "b": "run"},
        }

    def test_merge_and_with_scope(self) -> None:
        base = VariableFrame.from_mapping({"x": 1}, scope="playbook")
        merged = base.merge(VariableFrame.from_mapping({"x": 2}, scope="run"))
        assert merged.get("x") == 2
        overridden = base.with_scope("step", {"x": 3})
        assert overridden.get("x") == 3

    def test_for_playbook(self) -> None:
        frame = VariableFrame.for_playbook(
            (Variable(name="a", value=1),),
            {"a": 2, "b": 3},
        )
        assert frame.get("a") == 2
        assert frame.get("b") == 3
        assert frame.scope_of("b") is VariableScope.RUN


class TestFailurePolicy:
    def test_defaults(self) -> None:
        policy = FailurePolicy()
        assert policy.mode is FailureMode.STOP
        assert policy.retries == 0
        assert policy.attempts_for() == 1
        assert FailurePolicy.continue_().mode is FailureMode.CONTINUE
        assert FailurePolicy.retry(3).retries == 2
        assert FailurePolicy.retry(3).attempts_for(0) == 3

    def test_rejects_invalid(self) -> None:
        with pytest.raises(ValueError):
            FailurePolicy(mode="abort")  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            FailurePolicy(max_attempts=0)
        with pytest.raises(ValueError):
            FailurePolicy(max_attempts=11)

    def test_round_trip(self) -> None:
        policy = FailurePolicy(mode="retry", max_attempts=4)
        assert FailurePolicy.from_dict(policy.as_dict()) == policy


class TestPlaybook:
    def test_step_access(self) -> None:
        playbook = make_playbook((make_step("a"), make_step("b")))
        assert playbook.step("a") is not None
        assert playbook.step("z") is None
        assert playbook.step_ids() == ("a", "b")
        with pytest.raises(KeyError):
            playbook.require_step("z")

    def test_with_step_replaces_and_appends(self) -> None:
        playbook = make_playbook((make_step("a"), make_step("b")))
        replaced = playbook.with_step(make_step("a", outputs=("x",)))
        assert len(replaced.steps) == 2
        assert replaced.require_step("a").outputs == ("x",)
        extended = playbook.with_step(make_step("c"))
        assert extended.step_ids() == ("a", "b", "c")
        assert playbook.without_step("a").step_ids() == ("b",)

    def test_variables(self) -> None:
        playbook = make_playbook(
            (make_step("a"),),
            variables=(
                Variable(name="mode", value="fast", scope="playbook"),
                Variable(name="mode", value="slow", scope="run"),
            ),
        )
        assert playbook.variable_names() == ("mode",)
        updated = playbook.with_variable(Variable(name="mode", value="step", scope="run"))
        assert len(updated.variables) == 2
        assert updated.variables[-1].value == "step"

    def test_with_policy(self) -> None:
        playbook = make_playbook((make_step("a"),))
        assert playbook.with_policy(FailurePolicy.retry(2)).policy.max_attempts == 2

    def test_tags_are_normalized_and_unique(self) -> None:
        playbook = make_playbook((make_step("a"),), tags=("Web App", "web-app", "RED"))
        assert playbook.tags == ("web-app", "red")

    def test_rejects_invalid(self) -> None:
        with pytest.raises(ValueError):
            Playbook(id="", title="x")
        with pytest.raises(ValueError):
            Playbook(id="a", title=" ")
        with pytest.raises(ValueError):
            Playbook(id="a", title="x", version=0)
        with pytest.raises(ValueError):
            make_playbook(
                (make_step("a"),),
                variables=(
                    Variable(name="mode", value=1, scope="run"),
                    Variable(name="mode", value=2, scope="run"),
                ),
            )

    def test_checksum_and_round_trip(self) -> None:
        playbook = make_playbook((make_step("a", outputs=("x",)),))
        assert playbook.checksum() == playbook.checksum()
        restored = Playbook.from_dict(playbook.as_dict())
        assert restored == playbook
        assert restored.checksum() == playbook.checksum()

    def test_from_dict_rejects_bad_shapes(self) -> None:
        with pytest.raises(ValueError):
            Playbook.from_dict({"id": "a", "title": "A", "steps": "nope"})  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            Playbook.from_dict({"id": "a", "title": "A", "policy": "stop"})  # type: ignore[arg-type]


class TestTraceModels:
    def test_resolved_input(self) -> None:
        entry = ResolvedInput(name="x", source="variable", ref="mode", value="fast")
        assert entry.as_dict()["value"] == "fast"
        with pytest.raises(ValueError):
            ResolvedInput(name="x", source="variable", resolved="yes")  # type: ignore[arg-type]

    def test_step_trace(self) -> None:
        trace = StepTrace(
            step_id="a",
            status="ok",
            attempts=2,
            resolved_inputs=(ResolvedInput(name="x", source="literal", value=1),),
            outputs={"out": "value"},
            ticks=4,
        )
        assert trace.succeeded
        assert trace.input("x") is not None
        assert trace.input("y") is None
        restored = StepTrace.from_dict(trace.as_dict())
        assert restored == trace
        with pytest.raises(ValueError):
            StepTrace(step_id="a", attempts=-1)

    def test_execution_trace(self) -> None:
        steps = (
            StepTrace(step_id="a", status="ok", ticks=1),
            StepTrace(step_id="b", status="failed", ticks=2),
            StepTrace(step_id="c", status="skipped"),
            StepTrace(step_id="d", status="pending"),
        )
        trace = ExecutionTrace(
            run_id="run-000001",
            playbook_id="triage",
            status="partial",
            order=("a", "b", "c", "d"),
            levels=(("a",), ("b", "c"), ("d",)),
            steps=steps,
            ticks=3,
        )
        assert trace.status_of("b") is StepStatus.FAILED
        assert trace.status_of("missing") is StepStatus.PENDING
        assert trace.counts() == {
            "pending": 1,
            "running": 0,
            "ok": 1,
            "skipped": 1,
            "failed": 1,
        }
        assert trace.completed() == ("a",)
        assert len(trace.failed) == 1
        assert len(trace.skipped) == 1
        assert len(trace.pending) == 1
        assert trace.by_status("ok")[0].step_id == "a"
        restored = ExecutionTrace.from_dict(trace.as_dict())
        assert restored == trace

    def test_run_record(self) -> None:
        trace = ExecutionTrace(run_id="run-000001", playbook_id="triage", ticks=2)
        record = RunRecord(
            sequence=1,
            run_id="run-000001",
            playbook_id="triage",
            status="running",
            variables={"mode": "fast"},
            trace=trace,
        )
        assert record.ticks == 2
        assert RunRecord.from_dict(record.as_dict()) == record
        with pytest.raises(ValueError):
            RunRecord(sequence=0, run_id="run-000001", playbook_id="triage", status="failed")
        with pytest.raises(ValueError):
            RunRecord(sequence=1, run_id="", playbook_id="triage", status="failed")

    def test_empty_run_record_has_no_ticks(self) -> None:
        record = RunRecord(
            sequence=1,
            run_id="run-000001",
            playbook_id="triage",
            status="succeeded",
        )
        assert record.ticks == 0
        assert record.as_dict()["trace"] is None


class TestSchedule:
    def test_lifecycle(self) -> None:
        schedule = Schedule(id="nightly", playbook_id="triage", interval_ticks=10)
        assert schedule.due(0)
        assert not schedule.due(-1)
        advanced = schedule.advance()
        assert advanced.next_tick == 10
        skipped = schedule.skip_to(25)
        assert skipped.next_tick == 30
        assert schedule.skip_to(5).next_tick == 10
        assert not schedule.with_enabled(False).due(100)

    def test_rejects_invalid(self) -> None:
        with pytest.raises(ValueError):
            Schedule(id="a", playbook_id="triage", interval_ticks=0)
        with pytest.raises(ValueError):
            Schedule(id="a", playbook_id="triage", interval_ticks=1, next_tick=-1)

    def test_round_trip(self) -> None:
        schedule = Schedule(
            id="hourly",
            playbook_id="triage",
            interval_ticks=5,
            enabled=False,
            next_tick=7,
        )
        assert Schedule.from_dict(schedule.as_dict()) == schedule


class TestRollbackAndPlan:
    def test_rollback_models(self) -> None:
        plan = RollbackPlan(
            run_id="run-000001",
            steps=(
                RollbackStep(step_id="b", action_kind="Collect", reason="completed"),
                RollbackStep(step_id="a", action_kind="scan", target="host", reason="failed"),
            ),
        )
        assert plan.size == 2
        assert not plan.is_empty
        assert plan.step_ids() == ("b", "a")
        assert plan.as_dict()["steps"][0]["action_kind"] == "collect"  # type: ignore[index]
        assert RollbackPlan(run_id="run-000001").is_empty

    def test_execution_plan(self) -> None:
        plan = ExecutionPlan(
            playbook_id="triage",
            order=("a", "b", "c"),
            levels=(("a",), ("b", "c")),
            edges=(("a", "b"), ("a", "c")),
            estimated_ticks=6,
        )
        assert plan.depth == 2
        assert plan.width == 2
        assert plan.level_of("c") == 1
        assert plan.level_of("z") == -1
        assert plan.position_of("b") == 1
        assert plan.position_of("z") == -1
        assert plan.as_dict()["levels"] == [["a"], ["b", "c"]]


class TestIssueHelpers:
    def test_merge_and_summarize(self) -> None:
        first = (ValidationIssue(code="a", message="A", path="x"),)
        second = (ValidationIssue(code="b", message="B"),)
        merged = merge_issues(first, second)
        assert tuple(issue.code for issue in merged) == ("a", "b")
        assert summarize_issues(()) == ""
        summary = summarize_issues(merged)
        assert "2 issue(s)" in summary
        assert "a@x" in summary
        assert "b@$" in summary

    def test_summarize_limits(self) -> None:
        issues = tuple(ValidationIssue(code=f"c{i}", message="m") for i in range(7))
        summary = summarize_issues(issues, limit=3)
        assert "(+4 more)" in summary


class TestImmutability:
    def test_frozen(self) -> None:
        step = make_step("a")
        with pytest.raises(FrozenInstanceError):
            step.id = "b"  # type: ignore[misc]
        with pytest.raises((AttributeError, TypeError)):
            step.extra = 1  # type: ignore[attr-defined]
