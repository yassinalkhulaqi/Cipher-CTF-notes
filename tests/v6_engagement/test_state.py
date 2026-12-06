"""Tests for the engagement state machine and its audit behaviour."""

from __future__ import annotations

import pytest

from redscribe.v6.engagement.state import (
    GUARDS,
    TRANSITIONS,
    StateMachine,
    TransitionContext,
    TransitionError,
    TransitionRule,
    evaluate_guard_expression,
    forced_audit_entries,
    guard_names,
    transition_matrix,
)
from redscribe.v6.engagement.types import (
    Engagement,
    EngagementState,
    FindingRef,
    Milestone,
    MilestoneState,
    Objective,
    ObjectiveStatus,
    Priority,
    ReportLink,
    ScopeEntry,
    ScopeKind,
    StateTransition,
)


@pytest.fixture
def empty() -> Engagement:
    return Engagement("eng-1", "Test", owner="alice")


@pytest.fixture
def ready() -> Engagement:
    return Engagement(
        "eng-2",
        "Ready",
        owner="alice",
        state=EngagementState.DRAFT,
        scope=(ScopeEntry("sc-1", ScopeKind.DOMAIN, "example.com"),),
        objectives=(Objective("obj-1", "Recon"),),
        findings=(FindingRef("f-1", "XSS", Priority.HIGH, "obj-1"),),
        reports=(ReportLink("r-1", "Final", "r.md", status="final"),),
    )


def test_transition_rules_are_well_formed() -> None:
    assert len(TRANSITIONS) >= 20
    assert all(rule.from_state in EngagementState for rule in TRANSITIONS)
    assert all(rule.to_state in EngagementState for rule in TRANSITIONS)
    assert any(rule.force_only for rule in TRANSITIONS)
    assert any(rule.is_self_transition for rule in TRANSITIONS)
    assert TRANSITIONS[0].label == "draft->active"
    assert TRANSITIONS[0].guard_names == ("has_scope", "has_objectives", "has_owner")


def test_rule_serialization_round_trip() -> None:
    rule = TRANSITIONS[0]
    assert TransitionRule.from_dict(rule.to_dict()) == rule
    assert rule.label.startswith("draft")


def test_guard_registry_is_complete() -> None:
    names = guard_names()
    assert "always" in names
    assert "has_reports" in names
    assert names == tuple(sorted(names))
    assert all(name in GUARDS for name in names)


def test_transition_context_properties(ready: Engagement) -> None:
    context = TransitionContext(
        ready, EngagementState.ACTIVE, " alice ", " scope signed ", 12, False
    )
    assert context.actor == "alice"
    assert context.reason == "scope signed"
    assert context.from_state is EngagementState.DRAFT
    assert context.has_reason
    assert context.is_forward
    assert "draft->active" in context.label


def test_guard_expressions_all_of_semantics(ready: Engagement) -> None:
    context = TransitionContext(ready, EngagementState.ACTIVE, "alice", "reason", 12, False)
    passed = evaluate_guard_expression("has_scope+has_objectives+has_owner", context)
    assert len(passed) == 3
    assert all(item.passed for item in passed)
    assert all(item.symbol == "ok" for item in passed)
    failed = evaluate_guard_expression("has_evidence+unknown_guard", context)
    assert [item.name for item in failed] == ["has_evidence", "unknown_guard"]
    assert all(not item.passed for item in failed)
    always = evaluate_guard_expression("", context)
    assert len(always) == 1
    assert always[0].passed


def test_machine_finds_rules_and_matrix() -> None:
    machine = StateMachine()
    assert machine.find_rule(EngagementState.DRAFT, EngagementState.ACTIVE) is not None
    assert machine.find_rule(EngagementState.CLOSED, EngagementState.ACTIVE) is None
    assert machine.find_rule(EngagementState.CLOSED, EngagementState.ACTIVE, True) is not None
    assert machine.find_rule(EngagementState.DRAFT, EngagementState.ACTIVE, True) is not None
    matrix = transition_matrix()
    assert EngagementState.ACTIVE in matrix[EngagementState.DRAFT]
    assert EngagementState.ARCHIVED not in matrix[EngagementState.ACTIVE]


def test_machine_rule_queries() -> None:
    machine = StateMachine()
    leaving = machine.rules_from(EngagementState.DRAFT)
    entering = machine.rules_to(EngagementState.ACTIVE)
    assert leaving
    assert entering
    assert all(item.from_state is EngagementState.DRAFT for item in leaving)
    assert all(item.to_state is EngagementState.ACTIVE for item in entering)
    assert "Draft: " in machine.describe(EngagementState.DRAFT)


def test_required_guards_block_start(empty: Engagement) -> None:
    machine = StateMachine()
    check = machine.can_transition(empty, EngagementState.ACTIVE, "alice", "go", 2)
    assert not check.allowed
    assert check.denied
    assert check.rule is not None
    assert check.evaluation is not None
    assert "guard has_scope failed" in check.explanation
    assert len(check.lines()) >= 2


def test_ready_engagement_can_start(ready: Engagement) -> None:
    machine = StateMachine()
    check = machine.can_transition(ready, EngagementState.ACTIVE, "alice", "go", 10)
    assert check.allowed
    assert not check.forced
    assert check.explanation == "allowed"


def test_no_rule_produces_explanation(empty: Engagement) -> None:
    machine = StateMachine()
    check = machine.can_transition(empty, EngagementState.ARCHIVED, "alice", "reason", 2)
    assert check.allowed
    denied = machine.can_transition(empty, EngagementState.CLOSED, "alice", "reason", 2)
    assert denied.rule is None
    assert "no rule" in denied.explanation
    assert len(denied.lines()) == 1


def test_transition_commits_audit_records(ready: Engagement) -> None:
    machine = StateMachine()
    result = machine.transition(ready, EngagementState.ACTIVE, "alice", "scope signed", 11, "req-1")
    assert result.engagement.state is EngagementState.ACTIVE
    assert result.engagement.updated_tick == 11
    assert result.engagement.revision == 2
    assert result.transition.tick == 11
    assert result.transition.actor == "alice"
    assert result.check.allowed
    assert not result.forced
    assert len(result.engagement.transitions) == 1
    assert len(result.engagement.activity) == 1
    assert result.label == "draft -> active"


def test_transition_rejects_unknown_edge(empty: Engagement) -> None:
    machine = StateMachine()
    with pytest.raises(TransitionError, match="no rule") as excinfo:
        machine.transition(empty, EngagementState.REPORTING, "alice", "reason", 2)
    assert excinfo.value.reasons


def test_transition_rejects_failed_guards(empty: Engagement) -> None:
    machine = StateMachine()
    with pytest.raises(TransitionError, match="guard") as excinfo:
        machine.transition(empty, EngagementState.ACTIVE, "alice", "reason", 2)
    assert excinfo.value.detail


def test_forced_transition_emits_extra_audit(empty: Engagement) -> None:
    machine = StateMachine()
    result = machine.transition(
        empty,
        EngagementState.ACTIVE,
        "alice",
        "emergency override",
        3,
        "req-9",
        forced=True,
    )
    assert result.forced
    assert result.transition.is_forced
    assert len(result.audit) == 2
    assert len(result.all_activity) == 3
    assert len(result.engagement.activity) == 3
    actions = {item.action for item in result.audit}
    assert actions == {"guard_override", "forced_review_required"}
    assert "guards bypassed" in result.check.explanation
    assert "guards bypassed" in result.check.reasons[0]


def test_forced_audit_entries_include_reason(ready: Engagement) -> None:
    context = TransitionContext(ready, EngagementState.ACTIVE, "bob", "because", 7, True)
    entries = forced_audit_entries(ready, context, 7, "req-1")
    assert all(item.tick == 7 for item in entries)
    assert any("because" in item.detail for item in entries)
    assert all(item.request_id == "req-1" for item in entries)


def test_guard_evaluation_helpers(ready: Engagement) -> None:
    machine = StateMachine()
    evaluation = machine.guard_evaluation(ready, EngagementState.ACTIVE, "alice", "reason", 9)
    assert evaluation is not None
    assert evaluation.passed
    assert evaluation.effective
    assert evaluation.failed == ()
    assert evaluation.failed_names() == ()
    assert all("pass" in line for line in evaluation.lines())
    missing = machine.guard_evaluation(ready, EngagementState.CLOSED, "alice", "reason", 9)
    assert missing is None


def test_guard_evaluation_failure_names(empty: Engagement) -> None:
    machine = StateMachine()
    evaluation = machine.guard_evaluation(empty, EngagementState.ACTIVE, "alice", "reason", 2)
    assert evaluation is not None
    assert not evaluation.passed
    assert "has_scope" in evaluation.failed_names()
    assert len(evaluation.failed) == 2


def test_tick_regression_is_rejected(ready: Engagement) -> None:
    machine = StateMachine()
    check = machine.can_transition(ready, EngagementState.ACTIVE, "alice", "go", -1)
    assert not check.allowed
    assert any("tick" in reason for reason in check.reasons)


def test_weak_tick_machine_allows_regression(ready: Engagement) -> None:
    machine = StateMachine(strict_ticks=False)
    check = machine.can_transition(ready, EngagementState.ACTIVE, "alice", "go", -1)
    assert check.allowed


def test_force_only_rules_require_override(ready: Engagement) -> None:
    machine = StateMachine()
    check = machine.can_transition(ready, EngagementState.ACTIVE, "alice", "reason", 10)
    assert check.allowed
    active = ready.with_state(EngagementState.ACTIVE)
    closed_check = machine.can_transition(active, EngagementState.ARCHIVED, "alice", "reason", 11)
    assert not closed_check.allowed
    forced_check = machine.can_transition(
        active, EngagementState.ARCHIVED, "alice", "reason", 11, True
    )
    assert forced_check.allowed
    assert forced_check.forced


def test_explain_and_available(ready: Engagement) -> None:
    machine = StateMachine()
    lines = machine.explain(ready, EngagementState.ACTIVE, "alice", "reason", 9)
    assert lines[0].startswith("transition")
    available = machine.available(ready)
    assert any(target is EngagementState.ACTIVE for target, _ in available)
    assert EngagementState.ARCHIVED in machine.next_states(ready)
    assert EngagementState.CLOSED not in machine.next_states(ready)
    assert EngagementState.REPORTING in machine.next_states(ready, True)


def test_history_and_last_transition(ready: Engagement) -> None:
    machine = StateMachine()
    first = machine.transition(ready, EngagementState.ACTIVE, "alice", "go", 5).engagement
    second = machine.transition(first, EngagementState.PAUSED, "alice", "wait", 7).engagement
    history = machine.history(second)
    assert tuple(item.to_state for item in history) == (
        EngagementState.ACTIVE,
        EngagementState.PAUSED,
    )
    last = machine.last_transition(second)
    assert last is not None
    assert last.to_state is EngagementState.PAUSED
    assert machine.replay(second) == (
        EngagementState.DRAFT,
        EngagementState.ACTIVE,
        EngagementState.PAUSED,
    )


def test_history_validation_detects_gaps(ready: Engagement) -> None:
    machine = StateMachine()
    broken = ready.with_collections(
        transitions=(
            StateTransition(
                "tr-1", "wrong-id", EngagementState.DRAFT, EngagementState.ACTIVE, 2, "alice"
            ),
        )
    )
    issues = machine.validate_history(broken)
    codes = {item.code for item in issues}
    assert "transition_foreign_engagement" in codes
    assert "transition_chain_gap" in codes


def test_history_validation_accepts_coherent_history(ready: Engagement) -> None:
    machine = StateMachine()
    committed = machine.transition(ready, EngagementState.ACTIVE, "alice", "go", 5).engagement
    assert machine.validate_history(committed) == ()


def test_transition_path_bfs() -> None:
    machine = StateMachine()
    path = machine.transition_path(EngagementState.DRAFT, EngagementState.CLOSED)
    assert path[0] is EngagementState.DRAFT
    assert path[-1] is EngagementState.CLOSED
    assert machine.transition_path(EngagementState.DRAFT, EngagementState.DRAFT) == (
        EngagementState.DRAFT,
    )
    assert machine.transition_path(EngagementState.ARCHIVED, EngagementState.DRAFT) == ()
    forced_path = machine.transition_path(EngagementState.ARCHIVED, EngagementState.DRAFT, True)
    assert forced_path[-1] is EngagementState.DRAFT


def test_audit_lines_and_summary(ready: Engagement) -> None:
    machine = StateMachine()
    result = machine.transition(ready, EngagementState.ACTIVE, "alice", "go", 5)
    audit = machine.audit_lines(result.engagement)
    assert len(audit) == 1
    summary = machine.summary(result.engagement)
    assert summary["state"] == "active"
    assert summary["history"] == "1"
    assert summary["last_tick"] == "T000005"


def test_reporting_requires_linked_findings() -> None:
    unlinked = Engagement(
        "eng-3",
        "Test",
        owner="alice",
        state=EngagementState.ACTIVE,
        findings=(FindingRef("f-1", "Bug", Priority.HIGH),),
    )
    machine = StateMachine()
    check = machine.can_transition(unlinked, EngagementState.REPORTING, "alice", "go", 5)
    assert not check.allowed
    assert any("findings_linked" in reason for reason in check.reasons)


def test_close_requires_final_reports_and_done_objectives() -> None:
    incomplete = Engagement(
        "eng-4",
        "Test",
        owner="alice",
        state=EngagementState.ACTIVE,
        reports=(ReportLink("r-1", "Report", "r.md"),),
        objectives=(Objective("obj-1", "Recon", status=ObjectiveStatus.ACTIVE),),
    )
    machine = StateMachine()
    check = machine.can_transition(incomplete, EngagementState.CLOSED, "alice", "go", 5)
    assert not check.allowed
    assert len(check.reasons) >= 2


def test_no_missed_milestone_guard() -> None:
    missed = Engagement(
        "eng-5",
        "Test",
        owner="alice",
        state=EngagementState.ACTIVE,
        milestones=(Milestone("ms-1", "Report", due_tick=2, state=MilestoneState.MISSED),),
    )
    context = TransitionContext(missed, EngagementState.PAUSED, "alice", "reason", 5, False)
    assert not evaluate_guard_expression("no_missed_milestones", context)[0].passed
    assert evaluate_guard_expression("reason_present", context)[0].passed
    anonymous = TransitionContext(missed, EngagementState.PAUSED, "system", "reason", 5)
    assert not evaluate_guard_expression("actor_present", anonymous)[0].passed


def test_state_machine_custom_rule_set() -> None:
    custom = TransitionRule(EngagementState.DRAFT, EngagementState.ARCHIVED, "always", "custom")
    machine = StateMachine((custom,))
    assert machine.rules == (custom,)
    assert machine.available(Engagement("eng-x", "X")) == ((EngagementState.ARCHIVED, custom),)
    check = machine.can_transition(Engagement("eng-x", "X"), EngagementState.ACTIVE)
    assert not check.allowed
