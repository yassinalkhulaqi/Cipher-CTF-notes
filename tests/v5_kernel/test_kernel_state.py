"""Tests for undoable preference state and grouped transactions."""

from __future__ import annotations

import pytest

from redscribe.v5.kernel.state import PreferenceState, StateError, TransactionRecord
from redscribe.v5.kernel.types import (
    Density,
    Direction,
    FocusRegion,
    MotionPolicy,
    ThemeName,
    ThemePreference,
)


def test_initial_state_is_canonical() -> None:
    state = PreferenceState()
    assert state.current == ThemePreference()
    assert state.revision == 0
    assert state.can_undo is False
    assert state.can_redo is False
    assert state.in_transaction is False


def test_setters_mutate_and_increment_revision() -> None:
    state = PreferenceState()
    state.set_theme(ThemeName.OCEAN)
    assert state.current.theme is ThemeName.OCEAN
    assert state.revision == 1
    assert state.can_undo
    state.set_density(Density.COMFORTABLE)
    state.set_motion(MotionPolicy.SUBTLE)
    state.set_scale(1.25)
    state.set_high_contrast(True)
    state.set_direction(Direction.RTL)
    state.set_focus(FocusRegion.INSPECTOR)
    assert state.revision == 7
    assert state.current.scale == 1.25
    assert state.current.high_contrast is True
    assert state.current.direction is Direction.RTL
    assert state.current.focus_region is FocusRegion.INSPECTOR


def test_no_op_setter_does_not_create_history() -> None:
    state = PreferenceState()
    state.set_theme(ThemeName.LIGHT)
    assert state.revision == 0
    assert state.can_undo is False


def test_undo_redo_round_trip() -> None:
    state = PreferenceState()
    state.set_theme(ThemeName.EMBER)
    state.set_density(Density.COMPACT)
    first = state.undo()
    assert first is not None
    assert state.current.theme is ThemeName.EMBER
    assert state.current.density is Density.DEFAULT
    assert state.can_redo
    second = state.undo()
    assert second is not None
    assert state.current.theme is ThemeName.LIGHT
    assert state.undo() is None
    assert state.redo() is not None
    assert state.redo() is not None
    assert state.current.density is Density.COMPACT
    assert state.redo() is None


def test_transaction_groups_multiple_changes() -> None:
    state = PreferenceState()
    state.begin("accessible preset")
    assert state.in_transaction
    with pytest.raises(StateError, match="already open"):
        state.begin("nested")
    state.set_theme(ThemeName.GRAPHITE)
    state.set_density(Density.COMFORTABLE)
    state.set_motion(MotionPolicy.OFF)
    record = state.commit("applied")
    assert isinstance(record, TransactionRecord)
    assert record.name == "accessible preset"
    assert set(record.changed_fields()) == {"theme", "density", "motion"}
    assert state.revision == 1
    assert len(state.history()) == 1
    state.undo()
    assert state.current.theme is ThemeName.LIGHT
    assert state.current.density is Density.DEFAULT


def test_empty_transaction_is_harmless() -> None:
    state = PreferenceState()
    state.begin("noop")
    record = state.commit()
    assert record.fields == ()
    assert state.revision == 0
    assert "no change" in record.describe()


def test_rollback_restores_before_value() -> None:
    state = PreferenceState()
    state.set_theme(ThemeName.OCEAN)
    state.begin("temporary")
    state.set_theme(ThemeName.EMBER)
    state.set_density(Density.COMPACT)
    restored = state.rollback()
    assert restored.theme is ThemeName.OCEAN
    assert state.current.theme is ThemeName.OCEAN
    assert state.current.density is Density.DEFAULT
    assert state.revision == 1
    with pytest.raises(StateError, match="no transaction"):
        state.commit()
    with pytest.raises(StateError, match="no transaction"):
        state.rollback()


def test_history_limit_is_enforced() -> None:
    state = PreferenceState(history_limit=3)
    for density in (Density.COMPACT, Density.DEFAULT, Density.COMFORTABLE, Density.COMPACT):
        state.set_density(density)
    assert len(state.history()) == 3
    with pytest.raises(ValueError, match="at least 1"):
        PreferenceState(history_limit=0)


def test_apply_preset_is_one_undo_step() -> None:
    state = PreferenceState()
    preset = ThemePreference(
        theme=ThemeName.EMBER,
        density=Density.COMPACT,
        motion=MotionPolicy.SUBTLE,
        direction=Direction.RTL,
        high_contrast=True,
    )
    record = state.apply_preset("night reading", preset)
    assert state.current == preset
    assert state.revision == 1
    assert len(record.fields) == 5
    assert len(state.recent()) == 1
    assert state.recent()[0].name == "night reading"
    assert state.recent(0) == ()


def test_snapshot_labels_and_tags() -> None:
    state = PreferenceState()
    state.set_theme(ThemeName.OCEAN)
    snapshot = state.snapshot("baseline", ("v5", "test"))
    assert snapshot.label == "baseline"
    assert snapshot.tags == ("v5", "test")
    assert "r1" in snapshot.describe()
    assert "baseline" in snapshot.describe()
