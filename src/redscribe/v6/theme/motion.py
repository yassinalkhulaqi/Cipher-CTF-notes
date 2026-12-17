"""Motion choreography: named transitions, easing curves and policy resolution.

Transitions are declarative: a name, a choreography class (enter, exit,
emphasis, layout), a duration in milliseconds, an easing token and a
reduced-motion fallback. :func:`resolve_motion` applies a :class:`MotionPolicy`
without mutating the catalog:

- ``full`` plays every transition at its authored duration.
- ``subtle`` halves durations (rounding down) and drops emphasis motion to a
  single short beat.
- ``off`` keeps the transition names but zeroes their duration, so consumers
  can still query a stable plan and CSS renders instantly.

All functions are pure and deterministic.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping

from redscribe.v6.theme.types import (
    Easing,
    MotionKind,
    MotionPlan,
    MotionPolicy,
    ResolvedTransition,
    TransitionSpec,
)

EASING_CURVES: Mapping[Easing, str] = {
    Easing.STANDARD: "cubic-bezier(0.2,0,0,1)",
    Easing.DECELERATE: "cubic-bezier(0,0,0.2,1)",
    Easing.ACCELERATE: "cubic-bezier(0.4,0,1,1)",
    Easing.EMPHASIS: "cubic-bezier(0.2,0,0,0.8)",
    Easing.LINEAR: "linear",
}

SUBTLE_SCALE = 0.5
EMPHASIS_CAP_MS = 120


class MotionError(ValueError):
    """Raised for invalid motion definitions or unknown transitions."""


def _transition(
    name: str,
    kind: MotionKind,
    duration_ms: int,
    easing: Easing,
    reduced_duration_ms: int,
    description: str,
) -> TransitionSpec:
    """Build one transition specification."""
    return TransitionSpec(
        name=name,
        kind=kind,
        duration_ms=duration_ms,
        easing=easing,
        reduced_duration_ms=reduced_duration_ms,
        reduced_easing=Easing.LINEAR,
        description=description,
    )


BUILTIN_TRANSITIONS: tuple[TransitionSpec, ...] = (
    _transition("fade-in", MotionKind.ENTER, 180, Easing.STANDARD, 0, "Opacity enter"),
    _transition("slide-up", MotionKind.ENTER, 240, Easing.DECELERATE, 0, "Slide and fade in"),
    _transition("scale-in", MotionKind.ENTER, 160, Easing.EMPHASIS, 0, "Scale from 0.96"),
    _transition("fade-out", MotionKind.EXIT, 140, Easing.ACCELERATE, 0, "Opacity exit"),
    _transition("slide-down", MotionKind.EXIT, 180, Easing.ACCELERATE, 0, "Slide and fade out"),
    _transition("pulse", MotionKind.EMPHASIS, 320, Easing.EMPHASIS, 0, "Attention pulse"),
    _transition("shake", MotionKind.EMPHASIS, 260, Easing.STANDARD, 0, "Error shake"),
    _transition("expand", MotionKind.LAYOUT, 220, Easing.DECELERATE, 0, "Disclosure expand"),
    _transition("collapse", MotionKind.LAYOUT, 200, Easing.ACCELERATE, 0, "Disclosure collapse"),
    _transition("reorder", MotionKind.LAYOUT, 260, Easing.STANDARD, 0, "List reorder"),
)

_TRANSITION_INDEX: Mapping[str, TransitionSpec] = {spec.name: spec for spec in BUILTIN_TRANSITIONS}


def transition_spec(name: str) -> TransitionSpec:
    """Return a built-in transition by name."""
    try:
        return _TRANSITION_INDEX[name]
    except KeyError as error:
        raise MotionError(f"Unknown transition: {name}") from error


def easing_curve(easing: Easing | str) -> str:
    """Return the CSS timing function for an easing token."""
    return EASING_CURVES[Easing.parse(easing)]


def motion_policies() -> tuple[MotionPolicy, ...]:
    """Return the supported motion policies."""
    return (MotionPolicy.FULL, MotionPolicy.SUBTLE, MotionPolicy.OFF)


def _scale_duration(duration_ms: int, policy: MotionPolicy) -> int:
    """Apply a policy's duration scaling to one transition."""
    if policy is MotionPolicy.OFF:
        return 0
    if policy is MotionPolicy.SUBTLE:
        return math.floor(duration_ms * SUBTLE_SCALE)
    return duration_ms


def resolve_transition(
    spec: TransitionSpec,
    policy: MotionPolicy | str = MotionPolicy.FULL,
) -> ResolvedTransition:
    """Resolve one transition under a motion policy."""
    parsed = MotionPolicy.parse(policy)
    duration = _scale_duration(spec.duration_ms, parsed)
    easing = spec.easing
    if parsed is MotionPolicy.SUBTLE and spec.kind is MotionKind.EMPHASIS:
        duration = min(duration, EMPHASIS_CAP_MS)
    if parsed is MotionPolicy.OFF:
        duration = 0
        easing = Easing.LINEAR
    return ResolvedTransition(
        name=spec.name,
        kind=spec.kind,
        duration_ms=duration,
        easing=easing,
        animate=parsed.animates and duration > 0,
        policy=parsed,
    )


def resolve_motion(
    policy: MotionPolicy | str = MotionPolicy.FULL,
    transitions: Iterable[TransitionSpec] = BUILTIN_TRANSITIONS,
) -> MotionPlan:
    """Resolve a full choreography plan for one policy."""
    parsed = MotionPolicy.parse(policy)
    return MotionPlan(
        policy=parsed,
        transitions=tuple(resolve_transition(spec, parsed) for spec in transitions),
    )


def motion_css_variables(plan: MotionPlan) -> dict[str, str]:
    """Render a motion plan as ``--rs-motion-*`` custom property values."""
    variables: dict[str, str] = {
        f"--rs-motion-easing-{easing.value}": curve for easing, curve in EASING_CURVES.items()
    }
    for transition in plan.transitions:
        prefix = f"--rs-motion-{transition.name}"
        variables[f"{prefix}-duration"] = transition.css_duration
        variables[f"{prefix}-easing"] = easing_curve(transition.easing)
        variables[f"{prefix}-play"] = "running" if transition.animate else "paused"
    return dict(sorted(variables.items()))


def motion_summary(plan: MotionPlan) -> str:
    """Return a short deterministic description of a plan."""
    animated = len(plan.animated())
    total = len(plan.transitions)
    return f"{plan.policy.value}: {animated}/{total} transitions animate"


def describe_transition(spec: TransitionSpec) -> str:
    """Return a one-line description of a transition."""
    curve = easing_curve(spec.easing)
    return f"{spec.name} [{spec.kind.value}] {spec.duration_ms}ms {curve}"


def transition_names(
    transitions: Iterable[TransitionSpec] = BUILTIN_TRANSITIONS,
) -> tuple[str, ...]:
    """Return transition names in sorted order."""
    return tuple(sorted(spec.name for spec in transitions))


def validate_transition(spec: TransitionSpec) -> tuple[str, ...]:
    """Return human readable problems with a transition, if any."""
    problems: list[str] = []
    if spec.duration_ms > 2000:
        problems.append("duration exceeds two seconds")
    if spec.reduced_duration_ms > spec.duration_ms:
        problems.append("reduced duration exceeds the full duration")
    if spec.kind is MotionKind.EMPHASIS and spec.duration_ms > 500:
        problems.append("emphasis motion should stay under 500ms")
    return tuple(problems)


__all__: tuple[str, ...] = (
    "BUILTIN_TRANSITIONS",
    "EASING_CURVES",
    "EMPHASIS_CAP_MS",
    "SUBTLE_SCALE",
    "MotionError",
    "describe_transition",
    "easing_curve",
    "motion_css_variables",
    "motion_policies",
    "motion_summary",
    "resolve_motion",
    "resolve_transition",
    "transition_names",
    "transition_spec",
    "validate_transition",
)
