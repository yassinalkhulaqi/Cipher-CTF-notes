"""State machine for the v6 engagement lifecycle.

The machine is intentionally strict: every transition is described by a rule,
every rule names the guards that must hold, and every accepted transition
produces both a :class:`StateTransition` and an :class:`ActivityEntry`. Forced
transitions are allowed, but they are never silent — they carry a reason and
generate extra audit entries so the record always shows that a guard was
bypassed. Guard evaluation is a pure function of an immutable
:class:`GuardContext`, which makes explanations reproducible in the API and CLI.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from .types import (
    ISSUE_WARNING,
    ActivityEntry,
    Engagement,
    EngagementState,
    StateTransition,
    ValidationIssue,
    coerce_state,
    format_tick,
    normalize_token,
    valid_states,
)

__all__ = [
    "GUARDS",
    "TRANSITIONS",
    "StateMachine",
    "TransitionCheck",
    "TransitionContext",
    "TransitionError",
    "TransitionEvaluation",
    "TransitionGuard",
    "TransitionRule",
    "evaluate_guard_expression",
    "forced_audit_entries",
    "guard_names",
    "transition_matrix",
]

GuardFunction = Callable[["TransitionContext"], bool]


@dataclass(frozen=True, slots=True)
class TransitionContext:
    """Everything a guard is allowed to inspect before a transition."""

    engagement: Engagement
    to_state: EngagementState
    actor: str
    reason: str
    tick: int
    forced: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "to_state", EngagementState.coerce(self.to_state))
        object.__setattr__(self, "actor", self.actor.strip() or "system")
        object.__setattr__(self, "reason", self.reason.strip())

    @property
    def from_state(self) -> EngagementState:
        """Return the state the engagement is currently in."""
        return self.engagement.state

    @property
    def has_reason(self) -> bool:
        """Return whether a human-readable reason was supplied."""
        return bool(self.reason)

    @property
    def is_forward(self) -> bool:
        """Return whether the target is later in the lifecycle."""
        return self.to_state.rank > self.from_state.rank

    @property
    def label(self) -> str:
        """Return a compact description of the proposed change."""
        return f"{self.from_state.value}->{self.to_state.value}"


@dataclass(frozen=True, slots=True)
class TransitionRule:
    """One allowed edge in the lifecycle graph."""

    from_state: EngagementState
    to_state: EngagementState
    guard: str = "always"
    description: str = ""
    requires: tuple[str, ...] = ()
    force_only: bool = False
    audit: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "from_state", EngagementState.coerce(self.from_state))
        object.__setattr__(self, "to_state", EngagementState.coerce(self.to_state))
        object.__setattr__(self, "guard", normalize_token(self.guard) or "always")
        object.__setattr__(self, "description", self.description.strip())
        object.__setattr__(self, "requires", tuple(dict.fromkeys(self.requires)))

    @property
    def label(self) -> str:
        """Return a compact edge label."""
        suffix = "!" if self.force_only else ""
        return f"{self.from_state.value}{suffix}->{self.to_state.value}"

    @property
    def is_self_transition(self) -> bool:
        """Return whether the edge leaves the state unchanged."""
        return self.from_state == self.to_state

    @property
    def guard_names(self) -> tuple[str, ...]:
        """Return the individual guards in this rule's expression."""
        return tuple(part for part in self.guard.split("+") if part)

    def to_dict(self) -> dict[str, object]:
        """Serialize this rule to a dictionary."""
        return {
            "from_state": self.from_state.value,
            "to_state": self.to_state.value,
            "guard": self.guard,
            "description": self.description,
            "requires": list(self.requires),
            "force_only": self.force_only,
            "audit": self.audit,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> TransitionRule:
        """Rebuild a rule from a decoded dictionary."""
        from .types import read_bool, read_str, read_str_tuple

        return cls(
            from_state=coerce_state(raw.get("from_state")),
            to_state=coerce_state(raw.get("to_state")),
            guard=read_str(raw.get("guard"), "always"),
            description=read_str(raw.get("description")),
            requires=read_str_tuple(raw.get("requires")),
            force_only=read_bool(raw.get("force_only")),
            audit=read_bool(raw.get("audit"), True),
        )


@dataclass(frozen=True, slots=True)
class TransitionGuard:
    """The outcome of evaluating one named guard."""

    name: str
    passed: bool
    detail: str = ""

    @property
    def symbol(self) -> str:
        """Return a compact pass or fail marker."""
        return "ok" if self.passed else "fail"

    @property
    def label(self) -> str:
        """Return a human-readable guard result."""
        return f"{self.name}: {self.symbol}"


@dataclass(frozen=True, slots=True)
class TransitionEvaluation:
    """All guard results for a proposed transition."""

    rule: TransitionRule
    context: TransitionContext
    guards: tuple[TransitionGuard, ...]
    forced: bool

    @property
    def passed(self) -> bool:
        """Return whether every guard passed."""
        return all(item.passed for item in self.guards)

    @property
    def failed(self) -> tuple[TransitionGuard, ...]:
        """Return the guards that did not pass."""
        return tuple(item for item in self.guards if not item.passed)

    @property
    def effective(self) -> bool:
        """Return whether the transition may proceed as requested."""
        return self.passed or self.forced

    def lines(self) -> tuple[str, ...]:
        """Return one explanation line per guard."""
        return tuple(
            f"{item.name}: {'pass' if item.passed else 'blocked'} - {item.detail}"
            for item in self.guards
        )

    def failed_names(self) -> tuple[str, ...]:
        """Return the names of guards that did not pass."""
        return tuple(item.name for item in self.failed)


@dataclass(frozen=True, slots=True)
class TransitionCheck:
    """The result of asking whether a transition is permitted."""

    allowed: bool
    rule: TransitionRule | None
    evaluation: TransitionEvaluation | None
    reasons: tuple[str, ...] = ()
    forced: bool = False

    @property
    def denied(self) -> bool:
        """Return whether the transition was refused."""
        return not self.allowed

    @property
    def explanation(self) -> str:
        """Return a one-line explanation of the decision."""
        if self.allowed:
            if self.reasons:
                return "; ".join(self.reasons)
            if self.forced:
                return "allowed by forced audit override"
            return "allowed"
        return "; ".join(self.reasons) or "no matching rule"

    def lines(self) -> tuple[str, ...]:
        """Return a multi-line explanation for CLI and API use."""
        header = f"transition {self.explanation}"
        if self.evaluation is None:
            return (header,)
        return (header, *self.evaluation.lines())


@dataclass(frozen=True, slots=True)
class TransitionResult:
    """A committed transition together with its audit records."""

    engagement: Engagement
    transition: StateTransition
    activity: ActivityEntry
    check: TransitionCheck
    audit: tuple[ActivityEntry, ...] = ()

    @property
    def label(self) -> str:
        """Return a compact description of the committed change."""
        return self.transition.label

    @property
    def forced(self) -> bool:
        """Return whether the transition bypassed guards."""
        return self.transition.forced

    @property
    def all_activity(self) -> tuple[ActivityEntry, ...]:
        """Return the main activity line followed by audit lines."""
        return (self.activity, *self.audit)


class TransitionError(ValueError):
    """Raised when a requested transition is not permitted."""

    def __init__(self, message: str, reasons: Sequence[str] = ()) -> None:
        super().__init__(message)
        self.reasons = tuple(reasons)

    @property
    def detail(self) -> str:
        """Return a joined form of the refusal reasons."""
        return "; ".join(self.reasons)


def _guard_always(context: TransitionContext) -> bool:
    del context
    return True


def _guard_has_scope(context: TransitionContext) -> bool:
    return bool(context.engagement.scope)


def _guard_has_objectives(context: TransitionContext) -> bool:
    return bool(context.engagement.objectives)


def _guard_has_stakeholder(context: TransitionContext) -> bool:
    return bool(context.engagement.stakeholders)


def _guard_has_owner(context: TransitionContext) -> bool:
    return bool(context.engagement.owner)


def _guard_has_findings(context: TransitionContext) -> bool:
    return bool(context.engagement.findings)


def _guard_has_evidence(context: TransitionContext) -> bool:
    return bool(context.engagement.evidence)


def _guard_has_reports(context: TransitionContext) -> bool:
    return bool(context.engagement.reports)


def _guard_has_activity(context: TransitionContext) -> bool:
    return bool(context.engagement.activity)


def _guard_all_objectives_done(context: TransitionContext) -> bool:
    return bool(context.engagement.objectives) and all(
        item.status.is_terminal for item in context.engagement.objectives
    )


def _guard_no_blockers(context: TransitionContext) -> bool:
    return not any(item.is_blocked for item in context.engagement.objectives)


def _guard_findings_linked(context: TransitionContext) -> bool:
    return all(bool(item.objective_id) for item in context.engagement.findings)


def _guard_reports_final(context: TransitionContext) -> bool:
    return bool(context.engagement.reports) and all(
        item.is_final for item in context.engagement.reports
    )


def _guard_reason_present(context: TransitionContext) -> bool:
    return context.has_reason


def _guard_actor_present(context: TransitionContext) -> bool:
    return context.actor != "system"


def _guard_progress_half(context: TransitionContext) -> bool:
    return context.engagement.progress_ratio >= 0.5


def _guard_no_missed_milestones(context: TransitionContext) -> bool:
    return not any(item.is_missed for item in context.engagement.milestones)


def _guard_not_archived(context: TransitionContext) -> bool:
    return context.engagement.state != EngagementState.ARCHIVED


GUARDS: Final[dict[str, GuardFunction]] = {
    "always": _guard_always,
    "has_scope": _guard_has_scope,
    "has_objectives": _guard_has_objectives,
    "has_stakeholder": _guard_has_stakeholder,
    "has_owner": _guard_has_owner,
    "has_findings": _guard_has_findings,
    "has_evidence": _guard_has_evidence,
    "has_reports": _guard_has_reports,
    "has_activity": _guard_has_activity,
    "all_objectives_done": _guard_all_objectives_done,
    "no_blockers": _guard_no_blockers,
    "findings_linked": _guard_findings_linked,
    "reports_final": _guard_reports_final,
    "reason_present": _guard_reason_present,
    "actor_present": _guard_actor_present,
    "progress_half": _guard_progress_half,
    "no_missed_milestones": _guard_no_missed_milestones,
    "not_archived": _guard_not_archived,
    "has_reason_or_force": _guard_always,
}

GUARD_DETAILS: Final[Mapping[str, str]] = {
    "always": "no precondition",
    "has_scope": "at least one authorized scope entry is required",
    "has_objectives": "at least one objective is required",
    "has_stakeholder": "at least one stakeholder is required",
    "has_owner": "an owner must be assigned",
    "has_findings": "at least one finding must be recorded",
    "has_evidence": "at least one evidence artifact must be attached",
    "has_reports": "at least one report link must be attached",
    "has_activity": "the engagement must contain activity",
    "all_objectives_done": "every objective must be done or skipped",
    "no_blockers": "no objective may be blocked",
    "findings_linked": "every finding must name an objective",
    "reports_final": "every report must be final",
    "reason_present": "a reason must be supplied",
    "actor_present": "a named actor must be supplied",
    "progress_half": "at least half of objectives must be done",
    "no_missed_milestones": "no milestone may be missed",
    "not_archived": "the engagement must not be archived",
    "has_reason_or_force": "forced override required",
}


TRANSITIONS: Final[tuple[TransitionRule, ...]] = (
    TransitionRule(
        EngagementState.DRAFT,
        EngagementState.ACTIVE,
        "has_scope+has_objectives+has_owner",
        "Begin authorized testing once scope, objectives, and owner are set.",
        ("scope", "objectives", "owner"),
    ),
    TransitionRule(
        EngagementState.DRAFT,
        EngagementState.PAUSED,
        "reason_present",
        "Park a draft while authorization is pending.",
        ("reason",),
    ),
    TransitionRule(
        EngagementState.DRAFT,
        EngagementState.ARCHIVED,
        "always",
        "Archive an engagement that never started.",
    ),
    TransitionRule(
        EngagementState.DRAFT,
        EngagementState.REPORTING,
        "has_findings+has_reports",
        "Move directly to reporting for a pre-written assessment.",
        ("findings", "reports"),
        force_only=True,
    ),
    TransitionRule(
        EngagementState.ACTIVE,
        EngagementState.PAUSED,
        "reason_present",
        "Suspend testing with a documented reason.",
        ("reason",),
    ),
    TransitionRule(
        EngagementState.ACTIVE,
        EngagementState.REPORTING,
        "has_findings+findings_linked+no_blockers",
        "Start reporting when findings exist and objectives are unblocked.",
        ("findings", "linked_findings", "no_blockers"),
    ),
    TransitionRule(
        EngagementState.ACTIVE,
        EngagementState.CLOSED,
        "has_reports+reports_final+all_objectives_done",
        "Close an engagement only after final report and complete objectives.",
        ("final_report", "done_objectives"),
    ),
    TransitionRule(
        EngagementState.ACTIVE,
        EngagementState.ARCHIVED,
        "always",
        "Emergency archive; requires a forced override.",
        (),
        force_only=True,
    ),
    TransitionRule(
        EngagementState.PAUSED,
        EngagementState.ACTIVE,
        "always",
        "Resume testing after the pause reason is resolved.",
    ),
    TransitionRule(
        EngagementState.PAUSED,
        EngagementState.REPORTING,
        "has_findings+has_reports",
        "Write up findings gathered before the pause.",
        ("findings", "reports"),
    ),
    TransitionRule(
        EngagementState.PAUSED,
        EngagementState.CLOSED,
        "has_reports+all_objectives_done",
        "Close a paused engagement whose work is already complete.",
        ("reports", "done_objectives"),
    ),
    TransitionRule(
        EngagementState.PAUSED,
        EngagementState.ARCHIVED,
        "reason_present",
        "Archive a paused engagement with an explicit reason.",
        ("reason",),
    ),
    TransitionRule(
        EngagementState.REPORTING,
        EngagementState.ACTIVE,
        "always",
        "Reopen testing after a review request.",
    ),
    TransitionRule(
        EngagementState.REPORTING,
        EngagementState.PAUSED,
        "reason_present",
        "Pause reporting while waiting for external input.",
        ("reason",),
    ),
    TransitionRule(
        EngagementState.REPORTING,
        EngagementState.CLOSED,
        "has_reports+reports_final",
        "Close once the report has been finalized.",
        ("final_report",),
    ),
    TransitionRule(
        EngagementState.REPORTING,
        EngagementState.ARCHIVED,
        "always",
        "Emergency archive during reporting; requires an override.",
        (),
        force_only=True,
    ),
    TransitionRule(
        EngagementState.CLOSED,
        EngagementState.ARCHIVED,
        "always",
        "Move an accepted engagement into long-term storage.",
    ),
    TransitionRule(
        EngagementState.CLOSED,
        EngagementState.ACTIVE,
        "has_reason_or_force",
        "Reopen a closed engagement; requires an override.",
        (),
        force_only=True,
    ),
    TransitionRule(
        EngagementState.CLOSED,
        EngagementState.REPORTING,
        "always",
        "Return a closed engagement to reporting; requires an override.",
        (),
        force_only=True,
    ),
    TransitionRule(
        EngagementState.ARCHIVED,
        EngagementState.DRAFT,
        "always",
        "Restore an archived record for correction; requires an override.",
        (),
        force_only=True,
    ),
    TransitionRule(
        EngagementState.ARCHIVED,
        EngagementState.ACTIVE,
        "always",
        "Reactivate an archived record; requires an override.",
        (),
        force_only=True,
    ),
    TransitionRule(
        EngagementState.ACTIVE,
        EngagementState.ACTIVE,
        "has_activity",
        "Record a deliberate same-state checkpoint.",
    ),
    TransitionRule(
        EngagementState.REPORTING,
        EngagementState.REPORTING,
        "has_reports",
        "Record a reporting checkpoint.",
    ),
)


def guard_names() -> tuple[str, ...]:
    """Return all registered guard names in stable order."""
    return tuple(sorted(GUARDS))


def evaluate_guard_expression(
    expression: str, context: TransitionContext
) -> tuple[TransitionGuard, ...]:
    """Evaluate an all-of guard expression against a transition context."""
    results: list[TransitionGuard] = []
    names = tuple(part for part in expression.split("+") if part)
    if not names:
        names = ("always",)
    for name in names:
        guard = GUARDS.get(name)
        if guard is None:
            results.append(TransitionGuard(name, False, "unknown guard"))
            continue
        passed = guard(context)
        results.append(TransitionGuard(name, passed, GUARD_DETAILS.get(name, "")))
    return tuple(results)


def transition_matrix() -> Mapping[EngagementState, tuple[EngagementState, ...]]:
    """Return the ordinary adjacency list of the lifecycle graph."""
    matrix: dict[EngagementState, list[EngagementState]] = {state: [] for state in valid_states()}
    for rule in TRANSITIONS:
        if rule.force_only:
            continue
        if rule.to_state not in matrix[rule.from_state]:
            matrix[rule.from_state].append(rule.to_state)
    return {state: tuple(targets) for state, targets in matrix.items()}


def forced_audit_entries(
    engagement: Engagement,
    context: TransitionContext,
    tick: int,
    request_id: str,
) -> tuple[ActivityEntry, ...]:
    """Build the extra audit lines emitted for a forced transition."""
    detail = context.reason or "no reason supplied"
    first = ActivityEntry(
        f"audit-{engagement.id}-{tick}-guard",
        tick,
        context.actor,
        "guard_override",
        f"Bypassed guards for {context.label}: {detail}",
        request_id,
        (("from_state", context.from_state.value), ("to_state", context.to_state.value)),
    )
    second = ActivityEntry(
        f"audit-{engagement.id}-{tick}-review",
        tick,
        context.actor,
        "forced_review_required",
        f"Forced {context.label} requires post-hoc review",
        request_id,
        (("reason", detail),),
    )
    return (first, second)


@dataclass(frozen=True, slots=True)
class StateMachine:
    """Pure evaluator and committer for engagement lifecycle transitions."""

    rules: tuple[TransitionRule, ...] = TRANSITIONS
    strict_ticks: bool = True

    def rules_from(self, state: EngagementState) -> tuple[TransitionRule, ...]:
        """Return all rules leaving a state."""
        resolved = EngagementState.coerce(state)
        return tuple(rule for rule in self.rules if rule.from_state == resolved)

    def rules_to(self, state: EngagementState) -> tuple[TransitionRule, ...]:
        """Return all rules entering a state."""
        resolved = EngagementState.coerce(state)
        return tuple(rule for rule in self.rules if rule.to_state == resolved)

    def find_rule(
        self,
        from_state: EngagementState,
        to_state: EngagementState,
        forced: bool = False,
    ) -> TransitionRule | None:
        """Find the first matching rule between two states."""
        source = EngagementState.coerce(from_state)
        target = EngagementState.coerce(to_state)
        for rule in self.rules:
            if rule.from_state != source or rule.to_state != target:
                continue
            if rule.force_only and not forced:
                continue
            return rule
        return None

    def make_context(
        self,
        engagement: Engagement,
        to_state: EngagementState,
        actor: str = "system",
        reason: str = "",
        tick: int | None = None,
        forced: bool = False,
    ) -> TransitionContext:
        """Build a guard context with a safe default tick."""
        return TransitionContext(
            engagement=engagement,
            to_state=to_state,
            actor=actor,
            reason=reason,
            tick=engagement.updated_tick if tick is None else tick,
            forced=forced,
        )

    def evaluate(
        self,
        engagement: Engagement,
        rule: TransitionRule,
        context: TransitionContext | None = None,
    ) -> TransitionEvaluation:
        """Evaluate every guard named by a rule."""
        resolved = context or self.make_context(engagement, rule.to_state)
        guards = evaluate_guard_expression(rule.guard, resolved)
        return TransitionEvaluation(rule, resolved, guards, resolved.forced)

    def guard_evaluation(
        self,
        engagement: Engagement,
        to_state: EngagementState,
        actor: str = "system",
        reason: str = "",
        tick: int | None = None,
        forced: bool = False,
    ) -> TransitionEvaluation | None:
        """Evaluate the rule for a requested edge, if one exists."""
        context = self.make_context(engagement, to_state, actor, reason, tick, forced)
        rule = self.find_rule(engagement.state, to_state, forced)
        if rule is None:
            return None
        return self.evaluate(engagement, rule, context)

    def can_transition(
        self,
        engagement: Engagement,
        to_state: EngagementState,
        actor: str = "system",
        reason: str = "",
        tick: int | None = None,
        forced: bool = False,
    ) -> TransitionCheck:
        """Decide whether a transition is allowed without changing anything."""
        target = EngagementState.coerce(to_state)
        rule = self.find_rule(engagement.state, target, forced)
        if rule is None:
            known = self.available(engagement, forced)
            names = ", ".join(item.value for item, _ in known) or "none"
            return TransitionCheck(
                False,
                None,
                None,
                (f"no rule from {engagement.state.value} to {target.value}; allowed: {names}",),
                forced,
            )
        context = self.make_context(engagement, target, actor, reason, tick, forced)
        evaluation = self.evaluate(engagement, rule, context)
        if self.strict_ticks and context.tick < engagement.updated_tick:
            reasons = (*evaluation.failed_names(), "tick is older than last update")
            return TransitionCheck(False, rule, evaluation, reasons, forced)
        if rule.force_only and not forced:
            return TransitionCheck(
                False,
                rule,
                evaluation,
                (*evaluation.failed_names(), "transition requires a forced override"),
                forced,
            )
        if not evaluation.passed and not forced:
            reasons = tuple(
                f"guard {item.name} failed: {item.detail}" for item in evaluation.failed
            )
            return TransitionCheck(False, rule, evaluation, reasons, forced)
        reasons = ()
        if forced and not evaluation.passed:
            reasons = ("guards bypassed by forced override",)
        return TransitionCheck(True, rule, evaluation, reasons, forced)

    def transition(
        self,
        engagement: Engagement,
        to_state: EngagementState,
        actor: str = "system",
        reason: str = "",
        tick: int | None = None,
        request_id: str = "",
        forced: bool = False,
    ) -> TransitionResult:
        """Commit a transition, returning the new engagement and audit records."""
        target = EngagementState.coerce(to_state)
        resolved_tick = engagement.updated_tick if tick is None else tick
        check = self.can_transition(engagement, target, actor, reason, resolved_tick, forced)
        if not check.allowed or check.rule is None:
            raise TransitionError(check.explanation, check.reasons)
        transition = StateTransition(
            f"tr-{engagement.id}-{resolved_tick}-{len(engagement.transitions) + 1:03d}",
            engagement.id,
            engagement.state,
            target,
            resolved_tick,
            actor,
            reason,
            forced,
            request_id,
        )
        activity = ActivityEntry(
            f"act-{engagement.id}-{resolved_tick}-transition",
            resolved_tick,
            actor,
            "state_transition",
            f"{transition.label}{' (forced)' if forced else ''}: {reason}".strip(),
            request_id,
            (("from_state", engagement.state.value), ("to_state", target.value)),
        )
        audit: tuple[ActivityEntry, ...] = ()
        if forced or check.rule.audit:
            context = self.make_context(engagement, target, actor, reason, resolved_tick, forced)
            audit = (
                forced_audit_entries(engagement, context, resolved_tick, request_id)
                if forced
                else ()
            )
        updated = engagement.with_state(target).with_committed(
            resolved_tick, activity, transition, audit
        )
        return TransitionResult(updated, transition, activity, check, audit)

    def history(self, engagement: Engagement) -> tuple[StateTransition, ...]:
        """Return the ordered transition history of an engagement."""
        return tuple(sorted(engagement.transitions, key=lambda item: (item.tick, item.id)))

    def explain(
        self,
        engagement: Engagement,
        to_state: EngagementState,
        actor: str = "system",
        reason: str = "",
        tick: int | None = None,
        forced: bool = False,
    ) -> tuple[str, ...]:
        """Return human-readable lines explaining a decision."""
        check = self.can_transition(engagement, to_state, actor, reason, tick, forced)
        return check.lines()

    def available(
        self, engagement: Engagement, forced: bool = False
    ) -> tuple[tuple[EngagementState, TransitionRule], ...]:
        """Return the transitions that have a matching rule from the current state."""
        return tuple(
            (rule.to_state, rule)
            for rule in self.rules_from(engagement.state)
            if forced or not rule.force_only
        )

    def next_states(
        self, engagement: Engagement, forced: bool = False
    ) -> tuple[EngagementState, ...]:
        """Return the distinct target states reachable in one step."""
        return tuple(dict.fromkeys(state for state, _ in self.available(engagement, forced)))

    def validate_history(self, engagement: Engagement) -> tuple[ValidationIssue, ...]:
        """Check transition records for continuity and monotonic ticks."""
        issues: list[ValidationIssue] = []
        ordered = self.history(engagement)
        for index, transition in enumerate(ordered):
            if transition.engagement_id and transition.engagement_id != engagement.id:
                issues.append(
                    ValidationIssue(
                        "transition_foreign_engagement",
                        f"transitions[{index}]",
                        "transition belongs to a different engagement",
                        ISSUE_WARNING,
                        transition.tick,
                    )
                )
            if transition.tick < engagement.created_tick:
                issues.append(
                    ValidationIssue(
                        "transition_before_creation",
                        f"transitions[{index}]",
                        "transition predates engagement creation",
                        ISSUE_WARNING,
                        transition.tick,
                    )
                )
            if index and transition.tick < ordered[index - 1].tick:
                issues.append(
                    ValidationIssue(
                        "transition_tick_regression",
                        f"transitions[{index}]",
                        "transition ticks are not monotonic",
                        ISSUE_WARNING,
                        transition.tick,
                    )
                )
        expected_target = engagement.state
        for index in range(len(ordered) - 1, -1, -1):
            transition = ordered[index]
            if transition.to_state != expected_target:
                issues.append(
                    ValidationIssue(
                        "transition_chain_gap",
                        f"transitions[{index}]",
                        "expected transition into "
                        f"{expected_target.value}, found {transition.to_state.value}",
                        ISSUE_WARNING,
                        transition.tick,
                    )
                )
            expected_target = transition.from_state
        return tuple(issues)

    def replay(self, engagement: Engagement) -> tuple[EngagementState, ...]:
        """Replay the transition history into a sequence of states."""
        states = [engagement.state]
        for transition in reversed(self.history(engagement)):
            states.append(transition.from_state)
        return tuple(reversed(states))

    def transition_path(
        self,
        source: EngagementState,
        target: EngagementState,
        forced: bool = False,
    ) -> tuple[EngagementState, ...]:
        """Find the shortest ordinary path between two lifecycle states."""
        start = EngagementState.coerce(source)
        finish = EngagementState.coerce(target)
        if start == finish:
            return (start,)
        adjacency = transition_matrix()
        if forced:
            for rule in self.rules:
                targets = list(adjacency[rule.from_state])
                if rule.to_state not in targets:
                    targets.append(rule.to_state)
                adjacency = {**adjacency, rule.from_state: tuple(targets)}
        pending: deque[tuple[EngagementState, tuple[EngagementState, ...]]] = deque(
            [(start, (start,))]
        )
        visited: set[EngagementState] = {start}
        while pending:
            current, path = pending.popleft()
            for neighbour in adjacency[current]:
                if neighbour == finish:
                    return (*path, neighbour)
                if neighbour in visited:
                    continue
                visited.add(neighbour)
                pending.append((neighbour, (*path, neighbour)))
        return ()

    def audit_lines(self, engagement: Engagement) -> tuple[ActivityEntry, ...]:
        """Return only activities that look like audit records."""
        audit_actions = {"guard_override", "forced_review_required", "state_transition"}
        return tuple(item for item in engagement.activity if item.action in audit_actions)

    def last_transition(self, engagement: Engagement) -> StateTransition | None:
        """Return the most recent transition, if any."""
        ordered = self.history(engagement)
        return ordered[-1] if ordered else None

    def describe(self, state: EngagementState) -> str:
        """Return a display label paired with its description."""
        resolved = EngagementState.coerce(state)
        return f"{resolved.label}: {resolved.description}"

    def summary(self, engagement: Engagement) -> Mapping[str, str]:
        """Return a compact mapping describing current machine state."""
        return {
            "state": engagement.state.value,
            "state_label": engagement.state.label,
            "rank": str(engagement.state.rank),
            "next": ", ".join(item.value for item in self.next_states(engagement)),
            "history": str(len(engagement.transitions)),
            "last_tick": format_tick(engagement.updated_tick),
        }


def _unused_defaults() -> tuple[str, ...]:
    return tuple(field for field in GUARD_DETAILS if field not in GUARDS)
