"""Workflow state machine for findings.

The workflow is intentionally explicit: allowed transitions are listed in one
place and guard functions provide structured reasons for rejection.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from redscribe.v6.findings.types import Finding, FindingState, RemediationState


class TransitionError(ValueError):
    """Raised when a state transition is not allowed."""

    def __init__(self, source: FindingState, target: FindingState, reason: str) -> None:
        self.source = source
        self.target = target
        self.reason = reason
        super().__init__(f"cannot transition {source.value} -> {target.value}: {reason}")


@dataclass(frozen=True, slots=True)
class TransitionRule:
    """Rule describing an allowed transition."""

    source: FindingState
    target: FindingState
    name: str
    description: str
    requires_owner: bool = False
    requires_evidence: bool = False
    requires_reproduction: bool = False
    requires_remediation_steps: bool = False
    requires_all_remediation_done: bool = False
    requires_no_blocked_remediation: bool = False
    requires_risk_acceptance: bool = False

    def as_dict(self) -> dict[str, object]:
        return {
            "source": self.source.value,
            "target": self.target.value,
            "name": self.name,
            "description": self.description,
            "requires_owner": self.requires_owner,
            "requires_evidence": self.requires_evidence,
            "requires_reproduction": self.requires_reproduction,
            "requires_remediation_steps": self.requires_remediation_steps,
            "requires_all_remediation_done": self.requires_all_remediation_done,
            "requires_no_blocked_remediation": self.requires_no_blocked_remediation,
            "requires_risk_acceptance": self.requires_risk_acceptance,
        }


# Allowed transitions. The graph is small but covers common finding lifecycle.
_TRANSITIONS: tuple[TransitionRule, ...] = (
    TransitionRule(
        source=FindingState.DRAFT,
        target=FindingState.OPEN,
        name="publish",
        description="Publish a drafted finding for triage.",
        requires_evidence=False,
    ),
    TransitionRule(
        source=FindingState.DRAFT,
        target=FindingState.CLOSED,
        name="discard",
        description="Close a draft that is invalid or out of scope.",
    ),
    TransitionRule(
        source=FindingState.OPEN,
        target=FindingState.IN_REVIEW,
        name="start_review",
        description="Move an open finding into review.",
        requires_owner=True,
    ),
    TransitionRule(
        source=FindingState.OPEN,
        target=FindingState.REMEDIATION,
        name="accept_for_fix",
        description="Accept an open finding directly into remediation.",
        requires_owner=True,
        requires_reproduction=True,
    ),
    TransitionRule(
        source=FindingState.OPEN,
        target=FindingState.CLOSED,
        name="close_invalid",
        description="Close an open finding as invalid/duplicate/resolved externally.",
    ),
    TransitionRule(
        source=FindingState.OPEN,
        target=FindingState.ACCEPTED,
        name="accept_risk",
        description="Accept risk for an open finding.",
        requires_risk_acceptance=True,
    ),
    TransitionRule(
        source=FindingState.IN_REVIEW,
        target=FindingState.OPEN,
        name="reopen",
        description="Send a reviewed finding back to open.",
    ),
    TransitionRule(
        source=FindingState.IN_REVIEW,
        target=FindingState.REMEDIATION,
        name="approve_fix",
        description="Approve a reviewed finding for remediation.",
        requires_owner=True,
        requires_reproduction=True,
        requires_evidence=True,
    ),
    TransitionRule(
        source=FindingState.IN_REVIEW,
        target=FindingState.CLOSED,
        name="close_reviewed",
        description="Close a reviewed finding without remediation.",
    ),
    TransitionRule(
        source=FindingState.IN_REVIEW,
        target=FindingState.ACCEPTED,
        name="accept_risk_reviewed",
        description="Accept risk after review.",
        requires_risk_acceptance=True,
    ),
    TransitionRule(
        source=FindingState.REMEDIATION,
        target=FindingState.RETEST,
        name="ready_for_retest",
        description="Send remediated finding to retest.",
        requires_owner=True,
        requires_remediation_steps=True,
        requires_all_remediation_done=True,
        requires_no_blocked_remediation=True,
    ),
    TransitionRule(
        source=FindingState.REMEDIATION,
        target=FindingState.IN_REVIEW,
        name="remediation_needs_review",
        description="Return to review for clarification or scope changes.",
    ),
    TransitionRule(
        source=FindingState.REMEDIATION,
        target=FindingState.OPEN,
        name="remediation_rejected",
        description="Return to open when remediation cannot proceed.",
    ),
    TransitionRule(
        source=FindingState.REMEDIATION,
        target=FindingState.ACCEPTED,
        name="accept_risk_during_remediation",
        description="Accept risk instead of remediating.",
        requires_risk_acceptance=True,
    ),
    TransitionRule(
        source=FindingState.RETEST,
        target=FindingState.CLOSED,
        name="verify_fixed",
        description="Close a retested finding as fixed.",
        requires_evidence=True,
    ),
    TransitionRule(
        source=FindingState.RETEST,
        target=FindingState.REMEDIATION,
        name="retest_failed",
        description="Return to remediation after failed retest.",
        requires_owner=True,
    ),
    TransitionRule(
        source=FindingState.RETEST,
        target=FindingState.OPEN,
        name="retest_reopen",
        description="Reopen after retest shows issue not actually addressed.",
    ),
    TransitionRule(
        source=FindingState.CLOSED,
        target=FindingState.OPEN,
        name="reopen_closed",
        description="Reopen a closed finding.",
    ),
    TransitionRule(
        source=FindingState.ACCEPTED,
        target=FindingState.OPEN,
        name="reopen_accepted",
        description="Reopen an accepted-risk finding.",
    ),
    TransitionRule(
        source=FindingState.ACCEPTED,
        target=FindingState.REMEDIATION,
        name="remediate_accepted",
        description="Move accepted-risk finding into remediation.",
        requires_owner=True,
    ),
)

_RULE_INDEX: dict[tuple[FindingState, FindingState], TransitionRule] = {
    (rule.source, rule.target): rule for rule in _TRANSITIONS
}


def _remediation_states(finding: Finding) -> tuple[RemediationState, ...]:
    return tuple(step.state for step in finding.remediation_steps)


def _all_remediation_done(finding: Finding) -> bool:
    states = _remediation_states(finding)
    return bool(states) and all(state is RemediationState.VERIFIED for state in states)


def _any_remediation_blocked(finding: Finding) -> bool:
    return any(state is RemediationState.BLOCKED for state in _remediation_states(finding))


def get_rule(source: FindingState, target: FindingState) -> TransitionRule | None:
    """Return the transition rule for a state pair."""
    return _RULE_INDEX.get((source, target))


def allowed_transitions(source: FindingState) -> tuple[FindingState, ...]:
    """Return allowed target states for source."""
    return tuple(rule.target for rule in _TRANSITIONS if rule.source == source)


def allowed_rules(source: FindingState) -> tuple[TransitionRule, ...]:
    """Return transition rules leaving source."""
    return tuple(rule for rule in _TRANSITIONS if rule.source == source)


def can_transition(
    source: FindingState | Finding,
    target: FindingState,
    *,
    context: Mapping[str, object] | None = None,
) -> bool:
    """Return True when the transition is allowed by graph and guards."""
    return len(transition_issues(source, target, context=context)) == 0


def transition_issues(
    source: FindingState | Finding,
    target: FindingState,
    *,
    context: Mapping[str, object] | None = None,
) -> list[str]:
    """Return guard failures for a transition (empty means allowed)."""
    finding = source if isinstance(source, Finding) else None
    state = source.state if isinstance(source, Finding) else source
    ctx = dict(context or {})
    rule = get_rule(state, target)
    if rule is None:
        return [f"transition {state.value} -> {target.value} is not defined"]
    issues: list[str] = []
    if finding is None:
        # Without a finding we can only validate graph membership.
        return issues

    if rule.requires_owner and not finding.owner:
        issues.append("owner is required")
    if rule.requires_evidence and not finding.has_evidence:
        issues.append("at least one evidence link is required")
    if rule.requires_reproduction and not finding.has_reproduction:
        issues.append("at least one reproduction step is required")
    if rule.requires_remediation_steps and not finding.remediation_steps:
        issues.append("remediation steps are required")
    if rule.requires_all_remediation_done and not _all_remediation_done(finding):
        issues.append("all remediation steps must be verified")
    if rule.requires_no_blocked_remediation and _any_remediation_blocked(finding):
        issues.append("blocked remediation steps must be resolved")
    if rule.requires_risk_acceptance:
        risk_accepted = bool(ctx.get("risk_accepted", finding.risk_accepted))
        reason = str(ctx.get("risk_acceptance_reason", "")).strip()
        if not risk_accepted:
            issues.append("risk acceptance flag is required")
        if not reason:
            issues.append("risk acceptance reason is required")
    # Target-specific sanity checks independent of edge metadata.
    if target is FindingState.RETEST and _any_remediation_blocked(finding):
        issues.append("cannot move to retest while remediation is blocked")
    if target is FindingState.CLOSED and finding.duplicate_of and state is FindingState.DRAFT:
        # closing a duplicate draft is fine but should be explicit.
        pass
    return issues


def transition(
    finding: Finding,
    target: FindingState,
    *,
    updated_at: str,
    context: Mapping[str, object] | None = None,
) -> Finding:
    """Apply a transition and return the updated finding."""
    issues = transition_issues(finding, target, context=context)
    if issues:
        raise TransitionError(finding.state, target, "; ".join(issues))
    risk_accepted = target is FindingState.ACCEPTED
    updated = finding.with_state(target, updated_at=updated_at)
    if updated.risk_accepted != risk_accepted:
        from dataclasses import replace

        updated = replace(updated, risk_accepted=risk_accepted)
    return updated


class Workflow:
    """Convenience wrapper around transition rules for a finding."""

    def __init__(self, finding: Finding) -> None:
        self.finding = finding

    @property
    def state(self) -> FindingState:
        return self.finding.state

    def allowed_targets(self) -> tuple[FindingState, ...]:
        return allowed_transitions(self.finding.state)

    def rules(self) -> tuple[TransitionRule, ...]:
        return allowed_rules(self.finding.state)

    def can(self, target: FindingState, *, context: Mapping[str, object] | None = None) -> bool:
        return can_transition(self.finding, target, context=context)

    def issues(
        self, target: FindingState, *, context: Mapping[str, object] | None = None
    ) -> list[str]:
        return transition_issues(self.finding, target, context=context)

    def transition(
        self,
        target: FindingState,
        *,
        updated_at: str,
        context: Mapping[str, object] | None = None,
    ) -> Finding:
        return transition(self.finding, target, updated_at=updated_at, context=context)

    def describe_targets(self) -> list[dict[str, object]]:
        rows: list[dict[str, object]] = []
        for rule in self.rules():
            rows.append(
                {
                    "target": rule.target.value,
                    "name": rule.name,
                    "description": rule.description,
                    "allowed": self.can(
                        rule.target,
                        context={"risk_accepted": True, "risk_acceptance_reason": "preview"},
                    ),
                    "guard_issues": self.issues(rule.target, context={}),
                }
            )
        return rows


def transition_graph() -> dict[str, list[str]]:
    """Return the transition graph as a serializable mapping."""
    graph: dict[str, list[str]] = {state.value: [] for state in FindingState}
    for rule in _TRANSITIONS:
        graph[rule.source.value].append(rule.target.value)
    return graph


def all_rules() -> tuple[TransitionRule, ...]:
    """Return all transition rules."""
    return _TRANSITIONS


def states() -> tuple[FindingState, ...]:
    """Return all known states in declaration order."""
    return tuple(FindingState)


def terminal_states() -> tuple[FindingState, ...]:
    return tuple(state for state in FindingState if state.is_terminal)


def validate_state_path(path: Iterable[FindingState]) -> list[str]:
    """Validate that each consecutive pair in a path is a known transition."""
    items = list(path)
    if not items:
        return ["path must not be empty"]
    errors: list[str] = []
    for index in range(len(items) - 1):
        source, target = items[index], items[index + 1]
        if get_rule(source, target) is None:
            errors.append(f"invalid transition at {index}: {source.value} -> {target.value}")
    return errors


def can_close(finding: Finding) -> bool:
    """Convenience: whether finding can be closed from current state."""
    return can_transition(finding, FindingState.CLOSED, context={})


def can_accept_risk(finding: Finding, *, reason: str = "") -> bool:
    """Convenience: whether finding can be accepted with a reason."""
    return can_transition(
        finding,
        FindingState.ACCEPTED,
        context={"risk_accepted": True, "risk_acceptance_reason": reason},
    )
