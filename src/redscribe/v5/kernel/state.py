"""Undoable interface preference state.

The state object is a small command-history engine. It is deliberately not a
global singleton: each session owns its instance, and every mutation produces a
new immutable :class:`~redscribe.v5.kernel.types.PreferenceSnapshot`. Grouped
transactions let a UI action such as "apply accessible preset" become one undo
step even though it touches five fields.
"""

from __future__ import annotations

from dataclasses import dataclass

from .types import (
    Density,
    Direction,
    FocusRegion,
    MotionPolicy,
    PreferenceSnapshot,
    ThemeName,
    ThemePreference,
)

__all__ = [
    "PreferenceState",
    "StateError",
    "TransactionRecord",
]


class StateError(RuntimeError):
    """Raised when a transaction or history operation is invalid."""


@dataclass(frozen=True, slots=True)
class TransactionRecord:
    """One committed group of preference changes."""

    name: str
    before: PreferenceSnapshot
    after: PreferenceSnapshot
    fields: tuple[str, ...]

    def changed_fields(self) -> tuple[str, ...]:
        """Return the field names whose values differ."""
        return self.fields

    def describe(self) -> str:
        """One-line summary for an activity log."""
        joined = ", ".join(self.fields) if self.fields else "no change"
        return f"{self.name}: {joined}"


class PreferenceState:
    """Current preferences plus bounded undo/redo history."""

    def __init__(
        self,
        preferences: ThemePreference | None = None,
        history_limit: int = 50,
    ) -> None:
        if history_limit < 1:
            raise ValueError("history_limit must be at least 1")
        self._current = preferences or ThemePreference()
        self._history: list[PreferenceSnapshot] = []
        self._future: list[PreferenceSnapshot] = []
        self._transactions: list[TransactionRecord] = []
        self._revision = 0
        self._limit = history_limit
        self._tx_name: str | None = None
        self._tx_before: ThemePreference | None = None

    @property
    def current(self) -> ThemePreference:
        """The active preference value."""
        return self._current

    @property
    def revision(self) -> int:
        """Monotonically increasing revision number."""
        return self._revision

    @property
    def in_transaction(self) -> bool:
        """True between ``begin`` and ``commit``/``rollback``."""
        return self._tx_name is not None

    @property
    def can_undo(self) -> bool:
        """True when at least one history entry exists."""
        return bool(self._history) and not self.in_transaction

    @property
    def can_redo(self) -> bool:
        """True when at least one future entry exists."""
        return bool(self._future) and not self.in_transaction

    def _snapshot(self, label: str = "", tags: tuple[str, ...] = ()) -> PreferenceSnapshot:
        """Capture the current value at the current revision."""
        return PreferenceSnapshot(
            revision=self._revision,
            preferences=self._current,
            label=label,
            tags=tags,
        )

    def _apply(self, preferences: ThemePreference) -> None:
        """Install a new value, respecting an open transaction."""
        if preferences == self._current:
            return
        if self._tx_name is None:
            self._history.append(self._snapshot("before change"))
            self._trim()
            self._future.clear()
            self._revision += 1
        self._current = preferences

    def _trim(self) -> None:
        """Keep history bounded, dropping the oldest entries first."""
        while len(self._history) > self._limit:
            self._history.pop(0)

    def begin(self, name: str) -> None:
        """Start a grouped change; nested transactions are rejected."""
        if not name.strip():
            raise ValueError("transaction name must not be blank")
        if self.in_transaction:
            raise StateError(f"transaction already open: {self._tx_name}")
        self._tx_name = name.strip()
        self._tx_before = self._current

    def commit(self, label: str = "") -> TransactionRecord:
        """Close the open transaction and record it as one undo step."""
        if self._tx_name is None or self._tx_before is None:
            raise StateError("no transaction is open")
        name = self._tx_name
        before = self._tx_before
        self._tx_name = None
        self._tx_before = None
        if before == self._current:
            return TransactionRecord(name, self._snapshot("no change"), self._snapshot(label), ())
        before_snapshot = PreferenceSnapshot(
            revision=self._revision, preferences=before, label="before " + name
        )
        self._history.append(before_snapshot)
        self._trim()
        self._future.clear()
        self._revision += 1
        fields = self._differences(before, self._current)
        after = self._snapshot(label)
        record = TransactionRecord(name, before_snapshot, after, fields)
        self._transactions.append(record)
        return record

    def rollback(self) -> ThemePreference:
        """Discard all changes made in the open transaction."""
        if self._tx_name is None or self._tx_before is None:
            raise StateError("no transaction is open")
        restored = self._tx_before
        self._tx_name = None
        self._tx_before = None
        self._current = restored
        return restored

    @staticmethod
    def _differences(before: ThemePreference, after: ThemePreference) -> tuple[str, ...]:
        """Names of fields that changed between two preference objects."""
        pairs = (
            ("theme", before.theme, after.theme),
            ("density", before.density, after.density),
            ("motion", before.motion, after.motion),
            ("direction", before.direction, after.direction),
            ("scale", before.scale, after.scale),
            ("high_contrast", before.high_contrast, after.high_contrast),
            ("focus_region", before.focus_region, after.focus_region),
        )
        return tuple(name for name, left, right in pairs if left != right)

    def set_theme(self, theme: ThemeName) -> None:
        """Apply a palette."""
        self._apply(self._current.with_theme(theme))

    def set_density(self, density: Density) -> None:
        """Apply a density preset."""
        self._apply(self._current.with_density(density))

    def set_motion(self, motion: MotionPolicy) -> None:
        """Apply a motion policy."""
        self._apply(self._current.with_motion(motion))

    def set_direction(self, direction: Direction) -> None:
        """Apply a writing direction."""
        self._apply(
            ThemePreference(
                theme=self._current.theme,
                density=self._current.density,
                motion=self._current.motion,
                direction=direction,
                scale=self._current.scale,
                high_contrast=self._current.high_contrast,
                focus_region=self._current.focus_region,
            )
        )

    def set_scale(self, scale: float) -> None:
        """Apply a global UI scale factor."""
        self._apply(
            ThemePreference(
                theme=self._current.theme,
                density=self._current.density,
                motion=self._current.motion,
                direction=self._current.direction,
                scale=scale,
                high_contrast=self._current.high_contrast,
                focus_region=self._current.focus_region,
            )
        )

    def set_high_contrast(self, enabled: bool) -> None:
        """Enable or disable the high-contrast palette variant."""
        self._apply(
            ThemePreference(
                theme=self._current.theme,
                density=self._current.density,
                motion=self._current.motion,
                direction=self._current.direction,
                scale=self._current.scale,
                high_contrast=enabled,
                focus_region=self._current.focus_region,
            )
        )

    def set_focus(self, region: FocusRegion) -> None:
        """Move the logical focus region."""
        self._apply(self._current.with_focus(region))

    def apply_preset(self, name: str, preferences: ThemePreference) -> TransactionRecord:
        """Apply a whole preference object as a single undo step."""
        self.begin(name)
        self._current = preferences
        return self.commit(name)

    def undo(self) -> PreferenceSnapshot | None:
        """Reverse the most recent change, returning its snapshot."""
        if not self.can_undo:
            return None
        previous = self._history.pop()
        self._future.append(self._snapshot("before redo"))
        self._current = previous.preferences
        self._revision += 1
        return previous

    def redo(self) -> PreferenceSnapshot | None:
        """Reapply the most recently undone change."""
        if not self.can_redo:
            return None
        following = self._future.pop()
        self._history.append(self._snapshot("before undo"))
        self._current = following.preferences
        self._revision += 1
        return following

    def history(self) -> tuple[PreferenceSnapshot, ...]:
        """Return the undo stack, oldest first."""
        return tuple(self._history)

    def recent(self, count: int = 5) -> tuple[TransactionRecord, ...]:
        """Return the most recent committed transactions, newest first."""
        if count < 1:
            return ()
        return tuple(reversed(self._transactions[-count:]))

    def snapshot(self, label: str = "", tags: tuple[str, ...] = ()) -> PreferenceSnapshot:
        """Expose a labeled snapshot of the current value."""
        return self._snapshot(label, tags)
