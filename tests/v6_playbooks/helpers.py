"""Shared builders for the v6 playbook orchestrator tests."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from redscribe.v6.playbooks import (
    ActionDescriptor,
    FailurePolicy,
    InputBinding,
    InputSource,
    Playbook,
    StepSpec,
    Variable,
    VariableScope,
)


def make_step(
    step_id: str,
    *,
    depends_on: Sequence[str] = (),
    outputs: Sequence[str] = (),
    inputs: Sequence[InputBinding] = (),
    when: str = "",
    fail_attempts: int = 0,
    variables: Sequence[Variable] = (),
    kind: str = "collect",
    target: str | None = None,
    params: Mapping[str, Any] | None = None,
) -> StepSpec:
    """Build a compact step specification for tests."""
    return StepSpec(
        id=step_id,
        title=f"Step {step_id}",
        action=ActionDescriptor(
            kind=kind,
            target=f"target/{step_id}" if target is None else target,
            params={} if params is None else params,
        ),
        inputs=tuple(inputs),
        outputs=tuple(outputs),
        depends_on=tuple(depends_on),
        when=when,
        variables=tuple(variables),
        fail_attempts=fail_attempts,
    )


def make_playbook(
    steps: Sequence[StepSpec] = (),
    *,
    variables: Sequence[Variable] = (),
    policy: FailurePolicy | None = None,
    playbook_id: str = "triage",
    tags: Sequence[str] = (),
) -> Playbook:
    """Build a compact playbook for tests."""
    return Playbook(
        id=playbook_id,
        title=f"Playbook {playbook_id}",
        description="Test playbook",
        steps=tuple(steps),
        variables=tuple(variables),
        policy=FailurePolicy.stop() if policy is None else policy,
        tags=tuple(tags),
    )


def linear_steps() -> tuple[StepSpec, ...]:
    """Return three steps chained by output bindings."""
    return (
        make_step("scout", outputs=("hosts",)),
        make_step(
            "scan",
            depends_on=("scout",),
            inputs=(
                InputBinding(
                    name="targets",
                    source=InputSource.OUTPUT,
                    ref="scout.hosts",
                ),
            ),
            outputs=("ports",),
        ),
        make_step(
            "report",
            depends_on=("scan",),
            inputs=(
                InputBinding(
                    name="open_ports",
                    source=InputSource.OUTPUT,
                    ref="scan.ports",
                ),
            ),
        ),
    )


def diamond_steps() -> tuple[StepSpec, ...]:
    """Return a diamond DAG: root -> left/right -> sink."""
    return (
        make_step("root", outputs=("seed",)),
        make_step(
            "left",
            depends_on=("root",),
            inputs=(InputBinding(name="seed", source=InputSource.OUTPUT, ref="root.seed"),),
            outputs=("left_out",),
        ),
        make_step(
            "right",
            depends_on=("root",),
            inputs=(InputBinding(name="seed", source=InputSource.OUTPUT, ref="root.seed"),),
            outputs=("right_out",),
        ),
        make_step(
            "sink",
            depends_on=("left", "right"),
            inputs=(
                InputBinding(name="from_left", source=InputSource.OUTPUT, ref="left.left_out"),
                InputBinding(name="from_right", source=InputSource.OUTPUT, ref="right.right_out"),
            ),
        ),
    )


def linear_playbook() -> Playbook:
    """A three-step linear playbook."""
    return make_playbook(linear_steps())


def diamond_playbook() -> Playbook:
    """A four-step diamond playbook."""
    return make_playbook(diamond_steps())


def variable_playbook() -> Playbook:
    """A playbook driven by variables and a condition."""
    return make_playbook(
        (
            make_step(
                "gate",
                outputs=("decision",),
                when="risk >= threshold and approved",
            ),
            make_step(
                "collect",
                depends_on=("gate",),
                inputs=(
                    InputBinding(name="mode", source=InputSource.VARIABLE, ref="mode"),
                    InputBinding(
                        name="decision",
                        source=InputSource.OUTPUT,
                        ref="gate.decision",
                    ),
                ),
            ),
        ),
        variables=(
            Variable(name="risk", value=3, scope=VariableScope.PLAYBOOK),
            Variable(name="threshold", value=2, scope=VariableScope.DEFAULT),
            Variable(name="approved", value=True, scope=VariableScope.RUN),
            Variable(name="mode", value="fast", scope=VariableScope.PLAYBOOK),
        ),
    )
