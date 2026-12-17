"""Tests for the triage state machine."""

from __future__ import annotations

import pytest

from redscribe.v6.capture_inbox.triage import (
    CODE_APPLIED,
    CODE_INVALID_TRANSITION,
    CODE_REASON_REQUIRED,
    CODE_REASON_TOO_LONG,
    CODE_TERMINAL_STATE,
    TRANSITIONS,
    allowed_actions,
    describe_table,
    find_transition,
    is_allowed,
    reachable_states,
    resolve,
    target_state,
    terminal_states,
    transition_table,
)
from redscribe.v6.capture_inbox.types import MAX_REASON_LENGTH, TriageAction, TriageState


class TestTransitionTable:
    def test_no_duplicate_keys(self) -> None:
        keys = [rule.key for rule in TRANSITIONS]
        assert len(keys) == len(set(keys))
        assert len(transition_table()) == len(TRANSITIONS)

    def test_allowed_actions_per_state(self) -> None:
        assert allowed_actions(TriageState.NEW) == (
            TriageAction.ACCEPT,
            TriageAction.REJECT,
            TriageAction.SNOOZE,
        )
        assert allowed_actions(TriageState.ACCEPTED) == (
            TriageAction.CONVERT,
            TriageAction.REJECT,
            TriageAction.SNOOZE,
        )
        assert allowed_actions(TriageState.SNOOZED) == (
            TriageAction.WAKE,
            TriageAction.ACCEPT,
            TriageAction.REJECT,
        )
        assert allowed_actions(TriageState.REJECTED) == (TriageAction.REOPEN,)
        assert allowed_actions(TriageState.CONVERTED) == ()

    def test_target_state(self) -> None:
        assert target_state("new", "accept") is TriageState.ACCEPTED
        assert target_state("new", "convert") is None
        assert target_state("accepted", "convert") is TriageState.CONVERTED
        assert target_state("snoozed", "wake") is TriageState.NEW

    def test_is_allowed(self) -> None:
        assert is_allowed("accepted", "convert") is True
        assert is_allowed("converted", "reopen") is False

    def test_find_transition(self) -> None:
        rule = find_transition("new", "reject")
        assert rule is not None
        assert rule.reason_required is True
        assert find_transition("new", "wake") is None

    def test_reachable_and_terminal(self) -> None:
        assert TriageState.ACCEPTED in reachable_states("new")
        assert TriageState.CONVERTED in reachable_states("accepted")
        assert terminal_states() == (TriageState.CONVERTED,)

    def test_describe_table(self) -> None:
        rows = describe_table()
        assert len(rows) == len(TRANSITIONS)
        assert rows[0]["state"] == "new"
        assert set(rows[0]) == {"state", "action", "target", "reason_required"}


class TestResolve:
    def test_applied(self) -> None:
        outcome = resolve("new", "accept", item_id="cap-000001")
        assert outcome.ok is True
        assert outcome.code == CODE_APPLIED
        assert outcome.from_state is TriageState.NEW
        assert outcome.to_state is TriageState.ACCEPTED
        assert outcome.item_id == "cap-000001"

    def test_invalid_transition(self) -> None:
        outcome = resolve("new", "convert")
        assert outcome.ok is False
        assert outcome.code == CODE_INVALID_TRANSITION
        assert outcome.to_state is TriageState.NEW
        assert "convert" in outcome.message

    def test_terminal_state(self) -> None:
        outcome = resolve("converted", "reject", reason="cleanup")
        assert outcome.ok is False
        assert outcome.code == CODE_TERMINAL_STATE
        assert outcome.to_state is TriageState.CONVERTED

    def test_reason_required(self) -> None:
        refused = resolve("new", "reject")
        assert refused.ok is False
        assert refused.code == CODE_REASON_REQUIRED
        accepted = resolve("new", "reject", reason="not relevant")
        assert accepted.ok is True
        assert accepted.to_state is TriageState.REJECTED
        assert accepted.reason == "not relevant"

    def test_reason_too_long(self) -> None:
        outcome = resolve("new", "reject", reason="x" * (MAX_REASON_LENGTH + 1))
        assert outcome.ok is False
        assert outcome.code == CODE_REASON_TOO_LONG

    def test_reason_is_stripped(self) -> None:
        outcome = resolve("new", "accept", reason="  keep  ")
        assert outcome.reason == "keep"

    def test_accepts_enum_and_text(self) -> None:
        assert resolve(TriageState.NEW, TriageAction.ACCEPT).ok is True
        assert resolve("NEW", "ACCEPT").ok is True

    def test_invalid_values_raise(self) -> None:
        with pytest.raises(ValueError):
            resolve("bogus", "accept")
        with pytest.raises(ValueError):
            resolve("new", "archive")
