"""Milestone scheduling and derived due-state tracking.

Milestones are dated deliverables. Their state is not stored blindly: the
tracker derives UPCOMING, DUE, and MISSED from the current monotonic tick and the
milestone's due tick, while COMPLETE is sticky once recorded. Deferring a
milestone clears a missed state and restarts the reminder window. Everything is
offline and deterministic, so the same tick sequence yields the same board in a
test, a CLI run, and an API reply.
"""

from __future__ import annotations

import builtins
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from .types import (
    ISSUE_WARNING,
    Milestone,
    MilestoneState,
    ValidationIssue,
    format_tick,
    normalize_tags,
    normalize_token,
    read_int,
    read_object_map,
    read_records,
    read_str,
)

__all__ = [
    "MilestoneDigest",
    "MilestoneTracker",
    "MilestoneUpdate",
    "ScheduleShift",
    "derive_milestone_state",
    "due_window",
]

REMINDER_DEFAULT: Final[int] = 2


def derive_milestone_state(
    milestone: Milestone, tick: int, reminder_ticks: int | None = None
) -> MilestoneState:
    """Derive a milestone state from the current tick."""
    if milestone.state == MilestoneState.COMPLETE:
        return MilestoneState.COMPLETE
    window = milestone.reminder_ticks if reminder_ticks is None else reminder_ticks
    if tick > milestone.due_tick:
        return MilestoneState.MISSED
    if tick >= milestone.due_tick - max(0, window):
        return MilestoneState.DUE
    return MilestoneState.UPCOMING


def due_window(milestone: Milestone, tick: int) -> int:
    """Return ticks remaining before the due tick, clamped at zero."""
    return max(0, milestone.due_tick - tick)


@dataclass(frozen=True, slots=True)
class ScheduleShift:
    """A recorded change to a milestone's due tick."""

    milestone_id: str
    old_due_tick: int
    new_due_tick: int
    tick: int

    @property
    def delta(self) -> int:
        """Return the signed shift in ticks."""
        return self.new_due_tick - self.old_due_tick

    @property
    def is_deferral(self) -> bool:
        """Return whether the deadline moved later."""
        return self.delta > 0

    @property
    def is_advance(self) -> bool:
        """Return whether the deadline moved earlier."""
        return self.delta < 0

    @property
    def label(self) -> str:
        """Return a compact shift description."""
        return (
            f"{self.milestone_id}: {format_tick(self.old_due_tick)} -> "
            f"{format_tick(self.new_due_tick)} ({self.delta:+d})"
        )

    def to_dict(self) -> dict[str, object]:
        """Serialize this shift to a dictionary."""
        return {
            "milestone_id": self.milestone_id,
            "old_due_tick": self.old_due_tick,
            "new_due_tick": self.new_due_tick,
            "tick": self.tick,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ScheduleShift:
        """Rebuild a shift from a decoded dictionary."""
        return cls(
            milestone_id=read_str(raw.get("milestone_id")),
            old_due_tick=read_int(raw.get("old_due_tick")),
            new_due_tick=read_int(raw.get("new_due_tick")),
            tick=read_int(raw.get("tick")),
        )


@dataclass(frozen=True, slots=True)
class MilestoneDigest:
    """Aggregate schedule statistics for a milestone board."""

    upcoming: int = 0
    due: int = 0
    complete: int = 0
    missed: int = 0
    total: int = 0
    next_due_tick: int | None = None
    next_milestone_id: str = ""
    on_time_completions: int = 0
    late_completions: int = 0
    health_percent: int = 0
    generated_tick: int = 0

    @property
    def open_count(self) -> int:
        """Return the number of open milestones."""
        return self.upcoming + self.due

    @property
    def has_missed(self) -> bool:
        """Return whether any milestone is missed."""
        return self.missed > 0

    @property
    def is_empty(self) -> bool:
        """Return whether the board has no milestones."""
        return self.total == 0

    @property
    def label(self) -> str:
        """Return a compact digest label."""
        return f"{self.complete}/{self.total} complete, {self.due} due, {self.missed} missed"

    def count(self, state: MilestoneState) -> int:
        """Return the count for one milestone state."""
        return {
            MilestoneState.UPCOMING: self.upcoming,
            MilestoneState.DUE: self.due,
            MilestoneState.COMPLETE: self.complete,
            MilestoneState.MISSED: self.missed,
        }[MilestoneState.coerce(state)]

    def to_dict(self) -> dict[str, object]:
        """Serialize this digest to a dictionary."""
        return {
            "upcoming": self.upcoming,
            "due": self.due,
            "complete": self.complete,
            "missed": self.missed,
            "total": self.total,
            "next_due_tick": self.next_due_tick,
            "next_milestone_id": self.next_milestone_id,
            "on_time_completions": self.on_time_completions,
            "late_completions": self.late_completions,
            "health_percent": self.health_percent,
            "generated_tick": self.generated_tick,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> MilestoneDigest:
        """Rebuild a digest from a decoded dictionary."""
        due_tick = raw.get("next_due_tick")
        return cls(
            upcoming=read_int(raw.get("upcoming")),
            due=read_int(raw.get("due")),
            complete=read_int(raw.get("complete")),
            missed=read_int(raw.get("missed")),
            total=read_int(raw.get("total")),
            next_due_tick=(
                read_int(due_tick)
                if isinstance(due_tick, int) and not isinstance(due_tick, bool)
                else None
            ),
            next_milestone_id=read_str(raw.get("next_milestone_id")),
            on_time_completions=read_int(raw.get("on_time_completions")),
            late_completions=read_int(raw.get("late_completions")),
            health_percent=read_int(raw.get("health_percent")),
            generated_tick=read_int(raw.get("generated_tick")),
        )


@dataclass(frozen=True, slots=True)
class MilestoneUpdate:
    """A milestone mutation together with its schedule context."""

    tracker: MilestoneTracker
    milestone: Milestone
    action: str
    tick: int
    reason: str = ""
    shift: ScheduleShift | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "action", normalize_token(self.action))
        object.__setattr__(self, "tick", max(0, self.tick))
        object.__setattr__(self, "reason", self.reason.strip())

    @property
    def label(self) -> str:
        """Return a compact update description."""
        return f"{format_tick(self.tick)} {self.action} {self.milestone.id}"

    def to_dict(self) -> dict[str, object]:
        """Serialize this update to a dictionary."""
        return {
            "tracker": self.tracker.to_dict(),
            "milestone": self.milestone.to_dict(),
            "action": self.action,
            "tick": self.tick,
            "reason": self.reason,
            "shift": self.shift.to_dict() if self.shift is not None else None,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> MilestoneUpdate:
        """Rebuild an update from a decoded dictionary."""
        shift = raw.get("shift")
        return cls(
            tracker=MilestoneTracker.from_dict(read_records(raw.get("tracker"))),
            milestone=Milestone.from_dict(read_object_map(raw.get("milestone"))),
            action=read_str(raw.get("action")),
            tick=read_int(raw.get("tick")),
            reason=read_str(raw.get("reason")),
            shift=(
                ScheduleShift.from_dict(read_object_map(shift))
                if isinstance(shift, Mapping)
                else None
            ),
        )


@dataclass(frozen=True, slots=True)
class MilestoneTracker:
    """An immutable board of milestones with tick-based state derivation."""

    _milestones: tuple[Milestone, ...] = ()
    current_tick: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "current_tick", max(0, self.current_tick))

    @classmethod
    def from_milestones(cls, milestones: Sequence[Milestone], tick: int = 0) -> MilestoneTracker:
        """Build a tracker from milestones and a starting tick."""
        return cls(tuple(milestones), tick)

    @property
    def milestones(self) -> tuple[Milestone, ...]:
        """Return all milestones in insertion order."""
        return self._milestones

    @property
    def count(self) -> int:
        """Return the number of milestones."""
        return len(self._milestones)

    def list(self) -> tuple[Milestone, ...]:
        """Return all milestones."""
        return self.milestones

    def get(self, milestone_id: str) -> Milestone | None:
        """Return a milestone by identifier."""
        for milestone in self.milestones:
            if milestone.id == milestone_id.strip():
                return milestone
        return None

    def has(self, milestone_id: str) -> bool:
        """Return whether a milestone identifier exists."""
        return self.get(milestone_id) is not None

    def ids(self) -> tuple[str, ...]:
        """Return all milestone identifiers."""
        return tuple(item.id for item in self.milestones)

    def replace(self, milestone: Milestone) -> MilestoneTracker:
        """Return a tracker with one milestone replaced."""
        updated = tuple(milestone if item.id == milestone.id else item for item in self.milestones)
        return MilestoneTracker(updated, self.current_tick)

    def add(
        self,
        milestone_id: str,
        title: str,
        due_tick: int,
        tick: int | None = None,
        description: str = "",
        owner: str = "",
        tags: Sequence[str] = (),
        reminder_ticks: int = REMINDER_DEFAULT,
    ) -> MilestoneUpdate:
        """Add a milestone and derive its initial state."""
        resolved = self.current_tick if tick is None else tick
        draft = Milestone(
            milestone_id,
            title,
            description,
            due_tick,
            MilestoneState.UPCOMING,
            None,
            owner,
            normalize_tags(tags),
            reminder_ticks,
        )
        state = derive_milestone_state(draft, resolved)
        milestone = draft.with_state(state, resolved)
        if state != MilestoneState.COMPLETE:
            milestone = Milestone(
                milestone.id,
                milestone.title,
                milestone.description,
                milestone.due_tick,
                state,
                None,
                milestone.owner,
                milestone.tags,
                milestone.reminder_ticks,
            )
        tracker = MilestoneTracker((*self.milestones, milestone), max(self.current_tick, resolved))
        return MilestoneUpdate(tracker, milestone, "milestone_added", resolved)

    def update(
        self,
        milestone_id: str,
        tick: int,
        title: str | None = None,
        description: str | None = None,
        owner: str | None = None,
        tags: Sequence[str] | None = None,
        reminder_ticks: int | None = None,
    ) -> MilestoneUpdate:
        """Replace selected descriptive fields of a milestone."""
        current = self.get(milestone_id)
        if current is None:
            raise KeyError(f"unknown milestone: {milestone_id}")
        updated = Milestone(
            current.id,
            current.title if title is None else title,
            current.description if description is None else description,
            current.due_tick,
            current.state,
            current.completed_tick,
            current.owner if owner is None else owner,
            current.tags if tags is None else normalize_tags(tags),
            current.reminder_ticks if reminder_ticks is None else reminder_ticks,
        )
        return MilestoneUpdate(self.replace(updated), updated, "milestone_updated", tick)

    def set_due(self, milestone_id: str, new_due_tick: int, tick: int) -> MilestoneUpdate:
        """Shift a milestone deadline and re-derive its state."""
        current = self.get(milestone_id)
        if current is None:
            raise KeyError(f"unknown milestone: {milestone_id}")
        draft = Milestone(
            current.id,
            current.title,
            current.description,
            new_due_tick,
            MilestoneState.UPCOMING,
            None,
            current.owner,
            current.tags,
            current.reminder_ticks,
        )
        state = derive_milestone_state(draft, tick)
        completed = current.completed_tick if state == MilestoneState.COMPLETE else None
        updated = Milestone(
            current.id,
            current.title,
            current.description,
            new_due_tick,
            state,
            completed,
            current.owner,
            current.tags,
            current.reminder_ticks,
        )
        shift = ScheduleShift(current.id, current.due_tick, new_due_tick, tick)
        return MilestoneUpdate(
            self.replace(updated), updated, "milestone_rescheduled", tick, "due tick changed", shift
        )

    def complete(self, milestone_id: str, tick: int) -> MilestoneUpdate:
        """Mark a milestone complete at a tick."""
        current = self.get(milestone_id)
        if current is None:
            raise KeyError(f"unknown milestone: {milestone_id}")
        updated = current.with_state(MilestoneState.COMPLETE, tick)
        was_late = tick > current.due_tick
        return MilestoneUpdate(
            self.replace(updated),
            updated,
            "milestone_completed",
            tick,
            "completed late" if was_late else "completed on time",
        )

    def defer(self, milestone_id: str, new_due_tick: int, tick: int) -> MilestoneUpdate:
        """Defer a milestone to a later due tick."""
        resolved = max(new_due_tick, tick + 1)
        return self.set_due(milestone_id, resolved, tick)

    def miss(self, milestone_id: str, tick: int) -> MilestoneUpdate:
        """Explicitly mark an open milestone missed."""
        current = self.get(milestone_id)
        if current is None:
            raise KeyError(f"unknown milestone: {milestone_id}")
        updated = current.with_state(MilestoneState.MISSED, tick)
        return MilestoneUpdate(self.replace(updated), updated, "milestone_missed", tick)

    def reopen(self, milestone_id: str, new_due_tick: int, tick: int) -> MilestoneUpdate:
        """Reopen a missed or completed milestone with a new deadline."""
        current = self.get(milestone_id)
        if current is None:
            raise KeyError(f"unknown milestone: {milestone_id}")
        draft = Milestone(
            current.id,
            current.title,
            current.description,
            new_due_tick,
            MilestoneState.UPCOMING,
            None,
            current.owner,
            current.tags,
            current.reminder_ticks,
        )
        state = derive_milestone_state(draft, tick)
        updated = Milestone(
            current.id,
            current.title,
            current.description,
            new_due_tick,
            state,
            None,
            current.owner,
            current.tags,
            current.reminder_ticks,
        )
        shift = ScheduleShift(current.id, current.due_tick, new_due_tick, tick)
        return MilestoneUpdate(
            self.replace(updated), updated, "milestone_reopened", tick, "reopened", shift
        )

    def remove(self, milestone_id: str, tick: int) -> MilestoneUpdate | None:
        """Remove a milestone from the board."""
        current = self.get(milestone_id)
        if current is None:
            return None
        updated = tuple(item for item in self.milestones if item.id != milestone_id)
        return MilestoneUpdate(
            MilestoneTracker(updated, self.current_tick),
            current,
            "milestone_removed",
            tick,
            milestone_id,
        )

    def advance(self, tick: int) -> MilestoneTracker:
        """Return a tracker at a later tick with states refreshed."""
        if tick < self.current_tick:
            raise ValueError(f"tick regression: {tick} < {self.current_tick}")
        return MilestoneTracker(self.refresh_states(tick), tick)

    def refresh(self, tick: int | None = None) -> MilestoneTracker:
        """Refresh derived states at the current or supplied tick."""
        return MilestoneTracker(self.refresh_states(tick), self.current_tick)

    def refresh_states(self, tick: int | None = None) -> tuple[Milestone, ...]:
        """Derive all milestone states at a tick without changing the tracker tick."""
        resolved = self.current_tick if tick is None else tick
        result: list[Milestone] = []
        for milestone in self.milestones:
            state = derive_milestone_state(milestone, resolved)
            if state == milestone.state:
                result.append(milestone)
                continue
            completed = milestone.completed_tick if state == MilestoneState.COMPLETE else None
            result.append(
                Milestone(
                    milestone.id,
                    milestone.title,
                    milestone.description,
                    milestone.due_tick,
                    state,
                    completed,
                    milestone.owner,
                    milestone.tags,
                    milestone.reminder_ticks,
                )
            )
        return tuple(result)

    def by_state(self, state: MilestoneState) -> tuple[Milestone, ...]:
        """Return milestones in a given state."""
        resolved = MilestoneState.coerce(state)
        return tuple(item for item in self.milestones if item.state == resolved)

    def by_owner(self, owner: str) -> tuple[Milestone, ...]:
        """Return milestones assigned to an owner."""
        token = owner.strip().lower()
        return tuple(item for item in self.milestones if item.owner == token)

    def by_tag(self, tag: str) -> tuple[Milestone, ...]:
        """Return milestones carrying a tag."""
        token = normalize_token(tag)
        return tuple(item for item in self.milestones if token in item.tags)

    def upcoming(self, tick: int | None = None, limit: int | None = None) -> tuple[Milestone, ...]:
        """Return open milestones sorted by deadline."""
        resolved = self.current_tick if tick is None else tick
        items = [
            milestone
            for milestone in self.milestones
            if derive_milestone_state(milestone, resolved)
            in {
                MilestoneState.UPCOMING,
                MilestoneState.DUE,
            }
        ]
        items.sort(key=lambda item: (item.due_tick, item.id))
        if limit is not None:
            items = items[: max(0, limit)]
        return tuple(items)

    def due(self, tick: int | None = None) -> tuple[Milestone, ...]:
        """Return milestones currently in the due window."""
        resolved = self.current_tick if tick is None else tick
        return tuple(
            item
            for item in self.milestones
            if derive_milestone_state(item, resolved) == MilestoneState.DUE
        )

    def overdue(self, tick: int | None = None) -> tuple[Milestone, ...]:
        """Return milestones past their deadline and not complete."""
        resolved = self.current_tick if tick is None else tick
        return tuple(
            item
            for item in self.milestones
            if item.state != MilestoneState.COMPLETE and resolved > item.due_tick
        )

    def completed(self) -> tuple[Milestone, ...]:
        """Return completed milestones in deadline order."""
        items = self.by_state(MilestoneState.COMPLETE)
        return tuple(sorted(items, key=lambda item: (item.due_tick, item.id)))

    def missed(self) -> tuple[Milestone, ...]:
        """Return milestones in the missed state."""
        return self.by_state(MilestoneState.MISSED)

    def next_deadline(self, tick: int | None = None) -> Milestone | None:
        """Return the next open milestone by deadline."""
        upcoming = self.upcoming(tick, 1)
        return upcoming[0] if upcoming else None

    def ticks_until(self, milestone_id: str, tick: int | None = None) -> int | None:
        """Return ticks remaining before a milestone's deadline."""
        current = self.get(milestone_id)
        if current is None:
            return None
        return due_window(current, self.current_tick if tick is None else tick)

    def digest(self, tick: int | None = None) -> MilestoneDigest:
        """Compute aggregate schedule statistics."""
        resolved = self.current_tick if tick is None else tick
        states = {
            state: sum(
                1 for item in self.milestones if derive_milestone_state(item, resolved) == state
            )
            for state in MilestoneState
        }
        next_milestone = self.next_deadline(resolved)
        on_time = sum(
            1
            for item in self.milestones
            if item.state == MilestoneState.COMPLETE
            and item.completed_tick is not None
            and item.completed_tick <= item.due_tick
        )
        late = max(
            0,
            sum(1 for item in self.milestones if item.state == MilestoneState.COMPLETE) - on_time,
        )
        health = round(100 * on_time / len(self.milestones)) if self.milestones else 100
        return MilestoneDigest(
            upcoming=states[MilestoneState.UPCOMING],
            due=states[MilestoneState.DUE],
            complete=states[MilestoneState.COMPLETE],
            missed=states[MilestoneState.MISSED],
            total=len(self.milestones),
            next_due_tick=None if next_milestone is None else next_milestone.due_tick,
            next_milestone_id="" if next_milestone is None else next_milestone.id,
            on_time_completions=on_time,
            late_completions=late,
            health_percent=health,
            generated_tick=resolved,
        )

    def validate(self, tick: int | None = None) -> tuple[ValidationIssue, ...]:
        """Check the board for duplicate ids, invalid dues, and stale states."""
        resolved = self.current_tick if tick is None else tick
        issues: list[ValidationIssue] = []
        seen: set[str] = set()
        for milestone in self.milestones:
            if milestone.id in seen:
                issues.append(
                    ValidationIssue(
                        "milestone_duplicate_id",
                        f"milestones[{milestone.id}]",
                        "duplicate milestone identifier",
                        ISSUE_WARNING,
                        resolved,
                    )
                )
            seen.add(milestone.id)
            if not milestone.title:
                issues.append(
                    ValidationIssue(
                        "milestone_empty_title",
                        f"milestones[{milestone.id}].title",
                        "milestone title must not be empty",
                        ISSUE_WARNING,
                        resolved,
                    )
                )
            derived = derive_milestone_state(milestone, resolved)
            if derived != milestone.state and milestone.state != MilestoneState.COMPLETE:
                issues.append(
                    ValidationIssue(
                        "milestone_state_stale",
                        f"milestones[{milestone.id}].state",
                        f"stored state {milestone.state.value} differs from {derived.value}",
                        ISSUE_WARNING,
                        resolved,
                    )
                )
        return tuple(issues)

    def summary(self, tick: int | None = None) -> Mapping[str, str]:
        """Return a compact board summary."""
        digest = self.digest(tick)
        return {
            "milestones": str(digest.total),
            "status": digest.label,
            "next": format_tick(digest.next_due_tick or 0),
            "health": f"{digest.health_percent}%",
            "current_tick": format_tick(self.current_tick),
        }

    def to_dict(self) -> builtins.list[dict[str, object]]:
        """Serialize the board to a list of milestone dictionaries."""
        return [item.to_dict() for item in self.milestones]

    @classmethod
    def from_dict(cls, raw: Sequence[Mapping[str, object]], tick: int = 0) -> MilestoneTracker:
        """Rebuild a board from decoded milestone dictionaries."""
        return cls(tuple(Milestone.from_dict(item) for item in raw), tick)
