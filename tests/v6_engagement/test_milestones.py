"""Tests for milestone derivation, scheduling, and digest aggregation."""

from __future__ import annotations

import pytest

from redscribe.v6.engagement.milestones import (
    MilestoneDigest,
    MilestoneTracker,
    MilestoneUpdate,
    ScheduleShift,
    derive_milestone_state,
    due_window,
)
from redscribe.v6.engagement.types import Milestone, MilestoneState


@pytest.fixture
def tracker() -> MilestoneTracker:
    return MilestoneTracker.from_milestones(
        (
            Milestone("ms-early", "Kickoff", due_tick=5, reminder_ticks=2),
            Milestone("ms-mid", "Scan", due_tick=12, reminder_ticks=3),
            Milestone("ms-late", "Report", due_tick=30, reminder_ticks=1, tags=("report",)),
            Milestone(
                "ms-done",
                "Setup",
                due_tick=4,
                state=MilestoneState.COMPLETE,
                completed_tick=3,
            ),
        ),
        0,
    )


@pytest.mark.parametrize(
    ("due", "tick", "reminder", "expected"),
    [
        (10, 0, 2, MilestoneState.UPCOMING),
        (10, 8, 2, MilestoneState.DUE),
        (10, 10, 2, MilestoneState.DUE),
        (10, 11, 2, MilestoneState.MISSED),
        (10, 0, 0, MilestoneState.UPCOMING),
        (10, 9, 0, MilestoneState.UPCOMING),
    ],
)
def test_derive_milestone_state(
    due: int, tick: int, reminder: int, expected: MilestoneState
) -> None:
    milestone = Milestone("ms-x", "X", due_tick=due, reminder_ticks=reminder)
    assert derive_milestone_state(milestone, tick) is expected


def test_complete_state_is_sticky() -> None:
    complete = Milestone("ms-x", "X", due_tick=5, state=MilestoneState.COMPLETE, completed_tick=4)
    assert derive_milestone_state(complete, 100) is MilestoneState.COMPLETE
    assert derive_milestone_state(complete, 0, 0) is MilestoneState.COMPLETE


def test_due_window() -> None:
    milestone = Milestone("ms-x", "X", due_tick=9)
    assert due_window(milestone, 4) == 5
    assert due_window(milestone, 9) == 0
    assert due_window(milestone, 12) == 0


def test_tracker_basics(tracker: MilestoneTracker) -> None:
    assert tracker.count == 4
    assert len(tracker.list()) == 4
    assert tracker.get("ms-early") is not None
    assert tracker.get("missing") is None
    assert tracker.has("ms-mid")
    assert tracker.ids() == ("ms-early", "ms-mid", "ms-late", "ms-done")
    assert tracker.current_tick == 0
    assert MilestoneTracker.from_dict(tracker.to_dict(), 0) == tracker


def test_add_milestone_derives_state() -> None:
    tracker = MilestoneTracker()
    update = tracker.add("ms-1", "Report", 10, tick=9, owner="Alice", tags=(" report ",))
    assert update.action == "milestone_added"
    assert update.milestone.state is MilestoneState.DUE
    assert update.milestone.owner == "alice"
    assert update.milestone.tags == ("report",)
    assert update.tracker.count == 1
    assert tracker.count == 0
    late = tracker.add("ms-2", "Late", 2, tick=9)
    assert late.milestone.state is MilestoneState.MISSED


def test_replace_and_update(tracker: MilestoneTracker) -> None:
    updated = tracker.update("ms-early", 3, title="New", owner="bob", tags=("new",))
    assert updated.milestone.title == "New"
    assert updated.milestone.owner == "bob"
    assert updated.milestone.tags == ("new",)
    assert updated.milestone.due_tick == 5
    with pytest.raises(KeyError, match="unknown milestone") as excinfo:
        tracker.update("missing", 3)
    assert excinfo.value is not None
    replaced = tracker.replace(Milestone("ms-early", "Replaced", due_tick=6))
    assert replaced.get("ms-early").title == "Replaced"


def test_complete_and_reopen(tracker: MilestoneTracker) -> None:
    completed = tracker.complete("ms-mid", 12)
    assert completed.milestone.state is MilestoneState.COMPLETE
    assert completed.milestone.completed_tick == 12
    assert "on time" in completed.reason
    late = tracker.complete("ms-early", 9)
    assert "late" in late.reason
    reopened = late.tracker.reopen("ms-early", 20, 10)
    assert reopened.milestone.state is MilestoneState.UPCOMING
    assert reopened.milestone.completed_tick is None
    assert reopened.shift is not None
    assert reopened.shift.delta == 15


def test_defer_sets_future_deadline(tracker: MilestoneTracker) -> None:
    deferred = tracker.defer("ms-early", 30, tick=10)
    assert deferred.milestone.due_tick == 30
    assert deferred.milestone.state is MilestoneState.UPCOMING
    assert deferred.shift is not None
    assert deferred.shift.is_deferral
    assert "T000005" in deferred.shift.label
    forced = tracker.defer("ms-early", 5, tick=10)
    assert forced.milestone.due_tick == 11
    assert forced.shift is not None
    assert forced.shift.is_deferral


def test_set_due_rederives_state(tracker: MilestoneTracker) -> None:
    earlier = tracker.set_due("ms-late", 9, tick=8)
    assert earlier.milestone.state is MilestoneState.DUE
    assert earlier.shift is not None
    assert earlier.shift.is_advance


def test_miss_and_remove(tracker: MilestoneTracker) -> None:
    missed = tracker.miss("ms-late", 31)
    assert missed.milestone.state is MilestoneState.MISSED
    assert missed.milestone.completed_tick is None
    removed = tracker.remove("ms-early", 5)
    assert removed is not None
    assert removed.tracker.count == 3
    assert tracker.remove("missing", 5) is None
    with pytest.raises(KeyError, match="unknown milestone") as excinfo:
        tracker.set_due("missing", 5, 5)
    assert excinfo.value is not None
    with pytest.raises(KeyError, match="unknown milestone") as excinfo:
        tracker.miss("missing", 5)
    assert excinfo.value is not None
    with pytest.raises(KeyError, match="unknown milestone") as excinfo:
        tracker.reopen("missing", 5, 5)
    assert excinfo.value is not None


def test_advance_and_refresh(tracker: MilestoneTracker) -> None:
    advanced = tracker.advance(9)
    assert advanced.current_tick == 9
    assert advanced.get("ms-early").state is MilestoneState.MISSED
    assert advanced.get("ms-mid").state is MilestoneState.DUE
    assert advanced.get("ms-late").state is MilestoneState.UPCOMING
    assert advanced.get("ms-done").state is MilestoneState.COMPLETE
    with pytest.raises(ValueError, match="tick regression") as excinfo:
        advanced.advance(8)
    assert excinfo.value is not None
    refreshed = tracker.refresh(13)
    assert refreshed.current_tick == 0
    assert refreshed.get("ms-mid").state is not MilestoneState.COMPLETE
    assert refreshed.get("ms-mid").state is MilestoneState.MISSED


def test_sorted_views(tracker: MilestoneTracker) -> None:
    upcoming = tracker.upcoming(0)
    assert upcoming[0].id == "ms-early"
    assert len(upcoming) == 3
    assert tracker.upcoming(0, 2) == upcoming[:2]
    assert tracker.due(8) == ()
    assert len(tracker.due(11)) == 1
    assert len(tracker.overdue(13)) == 2
    assert tracker.by_state(MilestoneState.COMPLETE) == (tracker.get("ms-done"),)
    assert tracker.completed() == (tracker.get("ms-done"),)
    assert tracker.missed() == ()
    assert tracker.by_owner("") == tracker.milestones
    assert tracker.by_tag("report") == (tracker.get("ms-late"),)


def test_next_deadline_and_ticks_until(tracker: MilestoneTracker) -> None:
    next_up = tracker.next_deadline(0)
    assert next_up is not None
    assert next_up.id == "ms-early"
    assert tracker.ticks_until("ms-early", 0) == 5
    assert tracker.ticks_until("missing") is None
    assert MilestoneTracker().next_deadline() is None


def test_digest_counts_and_health(tracker: MilestoneTracker) -> None:
    digest = tracker.digest(9)
    assert digest.total == 4
    assert digest.missed == 1
    assert digest.due == 1
    assert digest.complete == 1
    assert digest.upcoming == 1
    assert digest.next_due_tick == 12
    assert digest.next_milestone_id == "ms-mid"
    assert digest.on_time_completions == 1
    assert digest.late_completions == 0
    assert digest.health_percent == 25
    assert digest.has_missed
    assert digest.open_count == 2
    assert "complete" in digest.label
    assert MilestoneDigest.from_dict(digest.to_dict()) == digest
    assert digest.count(MilestoneState.MISSED) == 1


def test_empty_digest() -> None:
    digest = MilestoneTracker().digest()
    assert digest.is_empty
    assert digest.health_percent == 100
    assert not digest.has_missed


def test_validation_detects_duplicates_and_stale_states() -> None:
    tracker = MilestoneTracker.from_milestones(
        (
            Milestone("ms-1", "", due_tick=10),
            Milestone("ms-1", "Second", due_tick=5),
        ),
        9,
    )
    issues = tracker.validate()
    codes = {item.code for item in issues}
    assert "milestone_duplicate_id" in codes
    assert "milestone_empty_title" in codes
    assert "milestone_state_stale" in codes


def test_validation_of_coherent_board(tracker: MilestoneTracker) -> None:
    assert tracker.advance(9).validate() == ()


def test_schedule_shift_serialization() -> None:
    shift = ScheduleShift("ms-1", 5, 20, 3)
    assert shift.delta == 15
    assert shift.is_deferral
    assert not shift.is_advance
    assert "ms-1" in shift.label
    assert ScheduleShift.from_dict(shift.to_dict()) == shift


def test_milestone_update_serialization(tracker: MilestoneTracker) -> None:
    update = tracker.complete("ms-mid", 12)
    decoded = MilestoneUpdate.from_dict(update.to_dict())
    assert decoded.action == "milestone_completed"
    assert decoded.milestone == update.milestone
    assert decoded.tick == 12
    assert "T000012" in update.label


def test_summary_mapping(tracker: MilestoneTracker) -> None:
    summary = tracker.summary(9)
    assert summary["milestones"] == "4"
    assert summary["health"] == "25%"
    assert summary["next"] == "T000012"
