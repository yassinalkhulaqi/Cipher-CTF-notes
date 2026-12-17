"""The triage state machine for inbox items.

States and transitions are declared once in :data:`TRANSITIONS`; the rest of
the system (service, API, frontend) derives its behaviour from that table.
Every transition is deterministic and returns a :class:`TriageOutcome` with a
stable code instead of raising from deep helpers.

::

    new ──accept──▶ accepted ──convert──▶ converted (terminal)
     │  │              │  │
     │  └──reject──▶ rejected ──reopen──▶ new
     │  └──snooze──▶ snoozed ──wake──▶ new
     └─────snooze──▶ snoozed ──accept──▶ accepted

Rejecting requires a non-blank reason; every other transition records an
optional reason verbatim in the audit trail.
"""

from __future__ import annotations

from redscribe.v6.capture_inbox.types import (
    MAX_REASON_LENGTH,
    TransitionRule,
    TriageAction,
    TriageOutcome,
    TriageState,
)

CODE_APPLIED = "applied"
CODE_INVALID_TRANSITION = "invalid_transition"
CODE_TERMINAL_STATE = "terminal_state"
CODE_REASON_REQUIRED = "reason_required"
CODE_REASON_TOO_LONG = "reason_too_long"

TRANSITIONS: tuple[TransitionRule, ...] = (
    TransitionRule(TriageState.NEW, TriageAction.ACCEPT, TriageState.ACCEPTED),
    TransitionRule(
        TriageState.NEW, TriageAction.REJECT, TriageState.REJECTED, reason_required=True
    ),
    TransitionRule(TriageState.NEW, TriageAction.SNOOZE, TriageState.SNOOZED),
    TransitionRule(TriageState.ACCEPTED, TriageAction.CONVERT, TriageState.CONVERTED),
    TransitionRule(
        TriageState.ACCEPTED, TriageAction.REJECT, TriageState.REJECTED, reason_required=True
    ),
    TransitionRule(TriageState.ACCEPTED, TriageAction.SNOOZE, TriageState.SNOOZED),
    TransitionRule(TriageState.SNOOZED, TriageAction.WAKE, TriageState.NEW),
    TransitionRule(TriageState.SNOOZED, TriageAction.ACCEPT, TriageState.ACCEPTED),
    TransitionRule(
        TriageState.SNOOZED, TriageAction.REJECT, TriageState.REJECTED, reason_required=True
    ),
    TransitionRule(TriageState.REJECTED, TriageAction.REOPEN, TriageState.NEW),
)


def transition_table() -> dict[tuple[TriageState, TriageAction], TransitionRule]:
    """Return the transition rules keyed by state and action."""
    return {rule.key: rule for rule in TRANSITIONS}


def find_transition(state: TriageState | str, action: TriageAction | str) -> TransitionRule | None:
    """Return the rule for a state/action pair, if one exists."""
    key = (TriageState.parse(state), TriageAction.parse(action))
    return transition_table().get(key)


def is_allowed(state: TriageState | str, action: TriageAction | str) -> bool:
    """Return whether an action is legal from a state."""
    return find_transition(state, action) is not None


def target_state(state: TriageState | str, action: TriageAction | str) -> TriageState | None:
    """Return the state an action leads to, if allowed."""
    rule = find_transition(state, action)
    return None if rule is None else rule.target


def allowed_actions(state: TriageState | str) -> tuple[TriageAction, ...]:
    """Return every action legal from a state, in declaration order."""
    resolved = TriageState.parse(state)
    return tuple(rule.action for rule in TRANSITIONS if rule.state is resolved)


def reachable_states(state: TriageState | str) -> tuple[TriageState, ...]:
    """Return every state directly reachable from a state."""
    resolved = TriageState.parse(state)
    return tuple(rule.target for rule in TRANSITIONS if rule.state is resolved)


def terminal_states() -> tuple[TriageState, ...]:
    """Return the states with no outgoing transition."""
    outgoing = {rule.state for rule in TRANSITIONS}
    return tuple(state for state in TriageState if state not in outgoing)


def resolve(
    state: TriageState | str,
    action: TriageAction | str,
    *,
    reason: str = "",
    item_id: str = "",
) -> TriageOutcome:
    """Resolve one triage attempt without mutating any item.

    The returned outcome always carries the originating state; ``to_state``
    equals it when the action was refused.
    """
    origin = TriageState.parse(state)
    resolved_action = TriageAction.parse(action)
    text = reason.strip()
    if len(text) > MAX_REASON_LENGTH:
        return TriageOutcome(
            item_id=item_id,
            action=resolved_action,
            from_state=origin,
            to_state=origin,
            ok=False,
            code=CODE_REASON_TOO_LONG,
            message=f"Reason exceeds {MAX_REASON_LENGTH} characters",
            reason=text[:MAX_REASON_LENGTH],
        )
    if origin.terminal:
        return TriageOutcome(
            item_id=item_id,
            action=resolved_action,
            from_state=origin,
            to_state=origin,
            ok=False,
            code=CODE_TERMINAL_STATE,
            message=f"Item is in terminal state: {origin.value}",
            reason=text,
        )
    rule = find_transition(origin, resolved_action)
    if rule is None:
        return TriageOutcome(
            item_id=item_id,
            action=resolved_action,
            from_state=origin,
            to_state=origin,
            ok=False,
            code=CODE_INVALID_TRANSITION,
            message=f"Cannot {resolved_action.value} an item in state {origin.value}",
            reason=text,
        )
    if rule.reason_required and not text:
        return TriageOutcome(
            item_id=item_id,
            action=resolved_action,
            from_state=origin,
            to_state=origin,
            ok=False,
            code=CODE_REASON_REQUIRED,
            message=f"{resolved_action.label} requires a reason",
            reason=text,
        )
    return TriageOutcome(
        item_id=item_id,
        action=resolved_action,
        from_state=origin,
        to_state=rule.target,
        ok=True,
        code=CODE_APPLIED,
        reason=text,
    )


def describe_table() -> tuple[dict[str, object], ...]:
    """Return the transition table as JSON-safe rows."""
    return tuple(rule.as_dict() for rule in TRANSITIONS)
