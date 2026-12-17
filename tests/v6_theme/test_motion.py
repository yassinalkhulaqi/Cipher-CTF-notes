"""Tests for motion choreography and policy resolution."""

from __future__ import annotations

import pytest

from redscribe.v6.theme.motion import (
    BUILTIN_TRANSITIONS,
    EASING_CURVES,
    EMPHASIS_CAP_MS,
    SUBTLE_SCALE,
    MotionError,
    describe_transition,
    easing_curve,
    motion_css_variables,
    motion_policies,
    motion_summary,
    resolve_motion,
    resolve_transition,
    transition_names,
    transition_spec,
    validate_transition,
)
from redscribe.v6.theme.types import Easing, MotionKind, MotionPolicy, TransitionSpec


class TestCatalog:
    def test_names_are_unique(self) -> None:
        names = [spec.name for spec in BUILTIN_TRANSITIONS]
        assert len(names) == len(set(names))
        assert transition_names() == tuple(sorted(names))

    def test_lookup(self) -> None:
        spec = transition_spec("fade-in")
        assert spec.kind is MotionKind.ENTER
        assert spec.duration_ms > 0
        with pytest.raises(MotionError, match="Unknown transition"):
            transition_spec("nope")

    def test_every_kind_is_represented(self) -> None:
        kinds = {spec.kind for spec in BUILTIN_TRANSITIONS}
        assert kinds == set(MotionKind)

    def test_easing_curves(self) -> None:
        assert easing_curve("standard") == EASING_CURVES[Easing.STANDARD]
        assert easing_curve(Easing.LINEAR) == "linear"
        assert set(EASING_CURVES) == set(Easing)

    def test_policies(self) -> None:
        assert motion_policies() == (MotionPolicy.FULL, MotionPolicy.SUBTLE, MotionPolicy.OFF)


class TestResolution:
    def test_full_keeps_durations(self) -> None:
        spec = transition_spec("slide-up")
        resolved = resolve_transition(spec, MotionPolicy.FULL)
        assert resolved.duration_ms == spec.duration_ms
        assert resolved.easing is spec.easing
        assert resolved.animate
        assert resolved.css_duration == f"{spec.duration_ms}ms"

    def test_subtle_halves(self) -> None:
        spec = transition_spec("slide-up")
        resolved = resolve_transition(spec, "subtle")
        assert resolved.duration_ms == int(spec.duration_ms * SUBTLE_SCALE)
        assert resolved.policy is MotionPolicy.SUBTLE

    def test_subtle_caps_emphasis(self) -> None:
        spec = transition_spec("pulse")
        resolved = resolve_transition(spec, MotionPolicy.SUBTLE)
        assert resolved.duration_ms <= EMPHASIS_CAP_MS
        assert resolved.duration_ms > 0

    def test_off_zeroes(self) -> None:
        for spec in BUILTIN_TRANSITIONS:
            resolved = resolve_transition(spec, MotionPolicy.OFF)
            assert resolved.duration_ms == 0
            assert resolved.easing is Easing.LINEAR
            assert not resolved.animate

    def test_plan(self) -> None:
        plan = resolve_motion(MotionPolicy.FULL)
        assert plan.policy is MotionPolicy.FULL
        assert len(plan.transitions) == len(BUILTIN_TRANSITIONS)
        assert [item.name for item in plan.transitions] == list(transition_names())
        assert len(plan.animated()) == len(BUILTIN_TRANSITIONS)
        enters = plan.by_kind(MotionKind.ENTER)
        assert {item.name for item in enters} == {"fade-in", "scale-in", "slide-up"}

    def test_off_plan_keeps_names(self) -> None:
        plan = resolve_motion("off")
        assert len(plan.transitions) == len(BUILTIN_TRANSITIONS)
        assert plan.animated() == ()
        assert all(not item.animate for item in plan.transitions)

    def test_custom_transitions(self) -> None:
        spec = TransitionSpec(
            name="custom-pop",
            kind=MotionKind.EMPHASIS,
            duration_ms=400,
            easing=Easing.EMPHASIS,
        )
        plan = resolve_motion(MotionPolicy.SUBTLE, transitions=(spec,))
        assert len(plan.transitions) == 1
        assert plan.transitions[0].duration_ms == EMPHASIS_CAP_MS

    def test_invalid_policy(self) -> None:
        with pytest.raises(ValueError):
            resolve_motion("hyper")


class TestCssVariables:
    def test_deterministic_and_sorted(self) -> None:
        plan = resolve_motion(MotionPolicy.FULL)
        variables = motion_css_variables(plan)
        assert list(variables) == sorted(variables)
        assert variables == motion_css_variables(resolve_motion(MotionPolicy.FULL))

    def test_contents(self) -> None:
        plan = resolve_motion(MotionPolicy.FULL)
        variables = motion_css_variables(plan)
        assert variables["--rs-motion-easing-standard"] == "cubic-bezier(0.2,0,0,1)"
        spec = transition_spec("fade-in")
        assert variables["--rs-motion-fade-in-duration"] == f"{spec.duration_ms}ms"
        assert variables["--rs-motion-fade-in-play"] == "running"

    def test_off_pauses(self) -> None:
        variables = motion_css_variables(resolve_motion(MotionPolicy.OFF))
        assert variables["--rs-motion-fade-in-play"] == "paused"
        assert variables["--rs-motion-fade-in-duration"] == "0ms"


class TestDescriptions:
    def test_summary(self) -> None:
        assert motion_summary(resolve_motion(MotionPolicy.FULL)).startswith("full: 10/10")
        assert motion_summary(resolve_motion(MotionPolicy.OFF)) == "off: 0/10 transitions animate"

    def test_describe(self) -> None:
        text = describe_transition(transition_spec("fade-in"))
        assert text.startswith("fade-in [enter] 180ms")

    def test_validate(self) -> None:
        assert validate_transition(transition_spec("fade-in")) == ()
        slow = TransitionSpec(
            name="too-slow",
            kind=MotionKind.EMPHASIS,
            duration_ms=2500,
            easing=Easing.LINEAR,
        )
        problems = validate_transition(slow)
        assert "duration exceeds two seconds" in problems
        assert "emphasis motion should stay under 500ms" in problems
