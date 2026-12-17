"""Tests for the explicit finding workflow state machine."""

from __future__ import annotations

import pytest

from redscribe.v6.findings.types import (
    EvidenceLink,
    Finding,
    FindingState,
    RemediationState,
    RemediationStep,
    ReproductionStep,
)
from redscribe.v6.findings.workflow import (
    TransitionError,
    TransitionRule,
    Workflow,
    all_rules,
    allowed_rules,
    allowed_transitions,
    can_accept_risk,
    can_close,
    can_transition,
    get_rule,
    states,
    terminal_states,
    transition,
    transition_graph,
    transition_issues,
    validate_state_path,
)


def evidence() -> EvidenceLink:
    return EvidenceLink(id="e1", kind="log", uri="file://evidence")


def step(state: RemediationState = RemediationState.VERIFIED) -> RemediationStep:
    return RemediationStep(id="s1", description="Fix it", state=state)


def finding(
    *,
    state: str = "open",
    owner: str = "alice",
    with_evidence: bool = True,
    with_reproduction: bool = True,
    remediation: tuple[RemediationStep, ...] = (),
    risk_accepted: bool = False,
    duplicate_of: str | None = None,
) -> Finding:
    return Finding.from_dict(
        {
            "id": "f1",
            "title": "Finding",
            "summary": "A sufficiently long summary.",
            "state": state,
            "owner": owner,
            "evidence": [evidence().as_dict()] if with_evidence else [],
            "reproduction_steps": (
                [ReproductionStep(order=1, instruction="Reproduce").as_dict()]
                if with_reproduction
                else []
            ),
            "remediation_steps": [item.as_dict() for item in remediation],
            "risk_accepted": risk_accepted,
            "duplicate_of": duplicate_of,
        }
    )


TS = "2026-01-02T00:00:00Z"


class TestTransitionError:
    def test_attributes(self) -> None:
        error = TransitionError(FindingState.OPEN, FindingState.CLOSED, "nope")
        assert error.source is FindingState.OPEN
        assert error.target is FindingState.CLOSED
        assert error.reason == "nope"

    def test_message(self) -> None:
        error = TransitionError(FindingState.OPEN, FindingState.CLOSED, "nope")
        assert "open -> closed" in str(error)
        assert "nope" in str(error)

    def test_is_value_error(self) -> None:
        assert issubclass(TransitionError, ValueError)


class TestTransitionRule:
    def test_defaults(self) -> None:
        rule = TransitionRule(
            source=FindingState.OPEN,
            target=FindingState.CLOSED,
            name="close",
            description="Close it",
        )
        assert rule.requires_owner is False
        assert rule.requires_evidence is False
        assert rule.requires_risk_acceptance is False

    def test_as_dict(self) -> None:
        rule = TransitionRule(
            source=FindingState.OPEN,
            target=FindingState.CLOSED,
            name="close",
            description="Close it",
        )
        data = rule.as_dict()
        assert data["source"] == "open"
        assert data["target"] == "closed"
        assert data["name"] == "close"
        assert data["description"] == "Close it"


class TestLookups:
    def test_get_rule_defined(self) -> None:
        rule = get_rule(FindingState.DRAFT, FindingState.OPEN)
        assert rule is not None
        assert rule.name == "publish"

    def test_get_rule_undefined(self) -> None:
        assert get_rule(FindingState.DRAFT, FindingState.RETEST) is None

    def test_allowed_transitions(self) -> None:
        assert allowed_transitions(FindingState.DRAFT) == (
            FindingState.OPEN,
            FindingState.CLOSED,
        )

    def test_allowed_transitions_terminal(self) -> None:
        assert allowed_transitions(FindingState.CLOSED) == (FindingState.OPEN,)

    def test_allowed_rules(self) -> None:
        names = [rule.name for rule in allowed_rules(FindingState.OPEN)]
        assert names == [
            "start_review",
            "accept_for_fix",
            "close_invalid",
            "accept_risk",
        ]

    def test_all_rules_read_only(self) -> None:
        rules = all_rules()
        assert len(rules) == 20
        assert isinstance(rules, tuple)

    def test_states(self) -> None:
        assert states() == tuple(FindingState)

    def test_terminal_states(self) -> None:
        assert terminal_states() == (FindingState.CLOSED, FindingState.ACCEPTED)


class TestCanTransitionGraphOnly:
    def test_defined_edge_without_finding(self) -> None:
        assert can_transition(FindingState.DRAFT, FindingState.OPEN) is True

    def test_undefined_edge_without_finding(self) -> None:
        assert can_transition(FindingState.DRAFT, FindingState.RETEST) is False

    def test_issues_for_undefined(self) -> None:
        issues = transition_issues(FindingState.DRAFT, FindingState.RETEST)
        assert issues == ["transition draft -> retest is not defined"]


class TestTransitionIssues:
    def test_defined_and_guards_ok(self) -> None:
        item = finding(state="draft", owner="", with_evidence=False, with_reproduction=False)
        assert transition_issues(item, FindingState.OPEN) == []

    def test_requires_owner(self) -> None:
        item = finding(state="open", owner="")
        assert "owner is required" in transition_issues(item, FindingState.IN_REVIEW)

    def test_requires_reproduction(self) -> None:
        item = finding(state="open", with_reproduction=False)
        assert "at least one reproduction step is required" in transition_issues(
            item, FindingState.REMEDIATION
        )

    def test_requires_evidence(self) -> None:
        item = finding(state="in_review", with_evidence=False)
        assert "at least one evidence link is required" in transition_issues(
            item, FindingState.REMEDIATION
        )

    def test_requires_remediation_steps(self) -> None:
        item = finding(state="remediation")
        assert "remediation steps are required" in transition_issues(item, FindingState.RETEST)

    def test_requires_all_verified(self) -> None:
        item = finding(
            state="remediation",
            remediation=(step(RemediationState.IN_PROGRESS),),
        )
        assert "all remediation steps must be verified" in transition_issues(
            item, FindingState.RETEST
        )

    def test_requires_no_blocked(self) -> None:
        item = finding(
            state="remediation",
            remediation=(
                step(RemediationState.VERIFIED),
                RemediationStep(
                    id="s2",
                    description="Blocked",
                    state=RemediationState.BLOCKED,
                    blocked_reason="vendor",
                ),
            ),
        )
        issues = transition_issues(item, FindingState.RETEST)
        assert "blocked remediation steps must be resolved" in issues
        assert "cannot move to retest while remediation is blocked" in issues

    def test_retest_guard_independent_of_edge(self) -> None:
        item = finding(
            state="remediation",
            remediation=(
                RemediationStep(
                    id="s1",
                    description="x",
                    state=RemediationState.BLOCKED,
                    blocked_reason="vendor",
                ),
            ),
        )
        issues = transition_issues(item, FindingState.RETEST)
        assert "cannot move to retest while remediation is blocked" in issues

    def test_risk_acceptance_flag_required(self) -> None:
        item = finding(state="open", risk_accepted=False)
        assert "risk acceptance flag is required" in transition_issues(item, FindingState.ACCEPTED)

    def test_risk_acceptance_reason_required(self) -> None:
        item = finding(state="open", risk_accepted=True)
        issues = transition_issues(item, FindingState.ACCEPTED)
        assert issues == ["risk acceptance reason is required"]

    def test_risk_acceptance_context(self) -> None:
        item = finding(state="open", risk_accepted=False)
        issues = transition_issues(
            item,
            FindingState.ACCEPTED,
            context={"risk_accepted": True, "risk_acceptance_reason": "tracked in JIRA"},
        )
        assert issues == []

    def test_context_overrides_finding_flag(self) -> None:
        item = finding(state="open", risk_accepted=True)
        issues = transition_issues(
            item,
            FindingState.ACCEPTED,
            context={"risk_accepted": False, "risk_acceptance_reason": "reason"},
        )
        assert "risk acceptance flag is required" in issues

    def test_duplicate_draft_closes(self) -> None:
        item = finding(state="draft", duplicate_of="other")
        assert transition_issues(item, FindingState.CLOSED) == []


class TestTransition:
    def test_success(self) -> None:
        updated = transition(finding(state="draft"), FindingState.OPEN, updated_at=TS)
        assert updated.state is FindingState.OPEN
        assert updated.updated_at == TS
        assert updated.risk_accepted is False

    def test_failure(self) -> None:
        with pytest.raises(TransitionError):
            transition(finding(state="draft"), FindingState.RETEST, updated_at=TS)

    def test_sets_risk_accepted(self) -> None:
        updated = transition(
            finding(state="open"),
            FindingState.ACCEPTED,
            updated_at=TS,
            context={"risk_accepted": True, "risk_acceptance_reason": "accepted"},
        )
        assert updated.state is FindingState.ACCEPTED
        assert updated.risk_accepted is True
        assert updated.closed_at == TS

    def test_clears_risk_accepted_on_reopen(self) -> None:
        accepted = transition(
            finding(state="open"),
            FindingState.ACCEPTED,
            updated_at=TS,
            context={"risk_accepted": True, "risk_acceptance_reason": "accepted"},
        )
        reopened = transition(accepted, FindingState.OPEN, updated_at="2026-02-01T00:00:00Z")
        assert reopened.risk_accepted is False
        assert reopened.closed_at is None

    def test_does_not_mutate(self) -> None:
        original = finding(state="draft")
        transition(original, FindingState.OPEN, updated_at=TS)
        assert original.state is FindingState.DRAFT

    def test_full_remediation_path(self) -> None:
        reviewed = transition(finding(state="draft"), FindingState.OPEN, updated_at=TS)
        reviewed = transition(reviewed, FindingState.IN_REVIEW, updated_at=TS)
        reviewed = transition(reviewed, FindingState.REMEDIATION, updated_at=TS)
        retest = transition(
            finding(
                state="remediation",
                remediation=(step(RemediationState.VERIFIED),),
            ),
            FindingState.RETEST,
            updated_at=TS,
        )
        closed = transition(retest, FindingState.CLOSED, updated_at=TS)
        assert closed.state is FindingState.CLOSED
        assert reviewed.state is FindingState.REMEDIATION


class TestWorkflowWrapper:
    def test_state(self) -> None:
        assert Workflow(finding(state="open")).state is FindingState.OPEN

    def test_allowed_targets(self) -> None:
        assert Workflow(finding(state="draft")).allowed_targets() == (
            FindingState.OPEN,
            FindingState.CLOSED,
        )

    def test_rules(self) -> None:
        rules = Workflow(finding(state="draft")).rules()
        assert [rule.name for rule in rules] == ["publish", "discard"]

    def test_can(self) -> None:
        workflow = Workflow(finding(state="open", owner=""))
        assert workflow.can(FindingState.IN_REVIEW) is False
        assert workflow.can(FindingState.CLOSED) is True

    def test_issues(self) -> None:
        workflow = Workflow(finding(state="open", owner=""))
        assert workflow.issues(FindingState.IN_REVIEW) == ["owner is required"]

    def test_transition(self) -> None:
        workflow = Workflow(finding(state="draft"))
        updated = workflow.transition(FindingState.OPEN, updated_at=TS)
        assert updated.state is FindingState.OPEN
        assert workflow.finding.state is FindingState.DRAFT

    def test_describe_targets(self) -> None:
        rows = Workflow(finding(state="open")).describe_targets()
        assert len(rows) == 4
        by_target = {row["target"]: row for row in rows}
        assert by_target["in_review"]["allowed"] is True
        assert by_target["accepted"]["allowed"] is True
        assert by_target["accepted"]["guard_issues"] == [
            "risk acceptance flag is required",
            "risk acceptance reason is required",
        ]

    def test_describe_targets_blocked_guard(self) -> None:
        rows = Workflow(finding(state="open", owner="")).describe_targets()
        by_target = {row["target"]: row for row in rows}
        assert by_target["in_review"]["allowed"] is False
        assert by_target["in_review"]["guard_issues"] == ["owner is required"]


class TestGraph:
    def test_graph_covers_all_states(self) -> None:
        graph = transition_graph()
        assert set(graph) == {state.value for state in FindingState}

    def test_graph_edges(self) -> None:
        graph = transition_graph()
        assert graph["draft"] == ["open", "closed"]
        assert graph["open"] == ["in_review", "remediation", "closed", "accepted"]
        assert graph["closed"] == ["open"]
        assert graph["accepted"] == ["open", "remediation"]

    def test_every_edge_matches_rule(self) -> None:
        graph = transition_graph()
        for source, targets in graph.items():
            for target in targets:
                assert get_rule(FindingState(source), FindingState(target)) is not None


class TestValidateStatePath:
    def test_empty(self) -> None:
        assert validate_state_path(()) == ["path must not be empty"]

    def test_single(self) -> None:
        assert validate_state_path((FindingState.OPEN,)) == []

    def test_valid_path(self) -> None:
        path = [
            FindingState.DRAFT,
            FindingState.OPEN,
            FindingState.IN_REVIEW,
            FindingState.REMEDIATION,
            FindingState.RETEST,
            FindingState.CLOSED,
        ]
        assert validate_state_path(path) == []

    def test_invalid_path(self) -> None:
        errors = validate_state_path([FindingState.DRAFT, FindingState.RETEST])
        assert errors == ["invalid transition at 0: draft -> retest"]


class TestConvenience:
    def test_can_close_retest_with_evidence(self) -> None:
        assert can_close(finding(state="retest", with_evidence=True)) is True

    def test_cannot_close_retest_without_evidence(self) -> None:
        assert can_close(finding(state="retest", with_evidence=False)) is False

    def test_can_close_draft(self) -> None:
        assert can_close(finding(state="draft")) is True

    def test_can_accept_risk(self) -> None:
        assert can_accept_risk(finding(state="open"), reason="tracked") is True

    def test_cannot_accept_risk_without_reason(self) -> None:
        assert can_accept_risk(finding(state="open"), reason="") is False

    def test_cannot_accept_risk_from_unsupported_state(self) -> None:
        assert can_accept_risk(finding(state="draft"), reason="tracked") is False
