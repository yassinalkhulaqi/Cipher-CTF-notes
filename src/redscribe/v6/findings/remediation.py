"""Remediation planning and progress helpers."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from redscribe.v6.findings.types import (
    Finding,
    RemediationState,
    RemediationStep,
    ValidationIssue,
)


class RemediationError(ValueError):
    """Raised for invalid remediation operations."""


@dataclass(frozen=True, slots=True)
class RemediationPlan:
    """Computed remediation summary for a finding."""

    finding_id: str
    steps: tuple[RemediationStep, ...] = ()
    owner: str = ""
    notes: str = ""

    @property
    def total(self) -> int:
        return len(self.steps)

    @property
    def completed(self) -> int:
        return sum(1 for step in self.steps if step.state is RemediationState.VERIFIED)

    @property
    def blocked(self) -> tuple[RemediationStep, ...]:
        return tuple(step for step in self.steps if step.state is RemediationState.BLOCKED)

    @property
    def active(self) -> tuple[RemediationStep, ...]:
        return tuple(step for step in self.steps if step.state.is_active)

    @property
    def pending(self) -> tuple[RemediationStep, ...]:
        return tuple(step for step in self.steps if step.state is RemediationState.PLANNED)

    @property
    def in_progress(self) -> tuple[RemediationStep, ...]:
        return tuple(step for step in self.steps if step.state is RemediationState.IN_PROGRESS)

    @property
    def ready(self) -> tuple[RemediationStep, ...]:
        return tuple(step for step in self.steps if step.state is RemediationState.READY)

    @property
    def is_complete(self) -> bool:
        return self.total > 0 and self.completed == self.total

    @property
    def has_blockers(self) -> bool:
        return bool(self.blocked)

    @property
    def percent_complete(self) -> float:
        if self.total == 0:
            return 0.0
        return round((self.completed / self.total) * 100.0, 2)

    def as_dict(self) -> dict[str, object]:
        return {
            "finding_id": self.finding_id,
            "owner": self.owner,
            "notes": self.notes,
            "total": self.total,
            "completed": self.completed,
            "percent_complete": self.percent_complete,
            "is_complete": self.is_complete,
            "has_blockers": self.has_blockers,
            "steps": [step.as_dict() for step in self.steps],
            "blocked_step_ids": [step.id for step in self.blocked],
        }


def build_plan(finding: Finding) -> RemediationPlan:
    """Build a RemediationPlan from a finding."""
    return RemediationPlan(
        finding_id=finding.id,
        steps=finding.remediation_steps,
        owner=finding.owner,
        notes="",
    )


def plan_progress(plan: RemediationPlan | Finding) -> dict[str, object]:
    """Return a progress summary for a plan or finding."""
    resolved = build_plan(plan) if isinstance(plan, Finding) else plan
    by_state: dict[str, int] = {state.value: 0 for state in RemediationState}
    for step in resolved.steps:
        by_state[step.state.value] += 1
    next_actions = [step.id for step in _next_actions(resolved.steps)]
    return {
        "finding_id": resolved.finding_id,
        "total": resolved.total,
        "completed": resolved.completed,
        "percent_complete": resolved.percent_complete,
        "is_complete": resolved.is_complete,
        "has_blockers": resolved.has_blockers,
        "blocked_count": len(resolved.blocked),
        "by_state": by_state,
        "next_action_ids": next_actions,
        "owner": resolved.owner,
    }


def summarize_plan(plan: RemediationPlan | Finding) -> str:
    """Return a human-readable one-line summary."""
    resolved = build_plan(plan) if isinstance(plan, Finding) else plan
    if resolved.total == 0:
        return f"{resolved.finding_id}: no remediation steps planned"
    base = (
        f"{resolved.finding_id}: {resolved.completed}/{resolved.total} verified "
        f"({resolved.percent_complete:.0f}%)"
    )
    if resolved.has_blockers:
        blocked = ", ".join(step.id for step in resolved.blocked)
        return f"{base}; blocked: {blocked}"
    if resolved.is_complete:
        return f"{base}; ready for retest"
    return base


def _next_actions(steps: Iterable[RemediationStep]) -> list[RemediationStep]:
    candidates: list[RemediationStep] = []
    for step in steps:
        if step.state in {
            RemediationState.PLANNED,
            RemediationState.IN_PROGRESS,
            RemediationState.READY,
        }:
            candidates.append(step)
    # Prefer in-progress, then ready, then planned.
    order = {
        RemediationState.IN_PROGRESS: 0,
        RemediationState.READY: 1,
        RemediationState.PLANNED: 2,
    }
    return sorted(candidates, key=lambda step: (order.get(step.state, 9), step.id))


def next_action(plan: RemediationPlan | Finding) -> RemediationStep | None:
    """Return the next recommended remediation step."""
    resolved = build_plan(plan) if isinstance(plan, Finding) else plan
    actions = _next_actions(resolved.steps)
    return actions[0] if actions else None


def mark_step(
    steps: Iterable[RemediationStep],
    step_id: str,
    state: RemediationState | str,
    *,
    owner: str | None = None,
    notes: str = "",
    blocked_reason: str = "",
) -> tuple[RemediationStep, ...]:
    """Return a new step tuple with one step updated."""
    target_state = _coerce_state(state)
    found = False
    updated: list[RemediationStep] = []
    for step in steps:
        if step.id != step_id:
            updated.append(step)
            continue
        found = True
        updated.append(
            _apply_step_update(
                step, target_state, owner=owner, notes=notes, blocked_reason=blocked_reason
            )
        )
    if not found:
        raise RemediationError(f"unknown remediation step: {step_id}")
    return tuple(updated)


def _coerce_state(state: RemediationState | str) -> RemediationState:
    if isinstance(state, RemediationState):
        return state
    normalized = state.strip().lower()
    for member in RemediationState:
        if member.value == normalized or member.name.lower() == normalized:
            return member
    raise RemediationError(f"unknown remediation state: {state}")


def _apply_step_update(
    step: RemediationStep,
    target_state: RemediationState,
    *,
    owner: str | None,
    notes: str,
    blocked_reason: str,
) -> RemediationStep:
    if target_state is RemediationState.BLOCKED and not (blocked_reason or step.blocked_reason):
        raise RemediationError("blocked_reason is required when blocking a remediation step")
    if (
        target_state is RemediationState.VERIFIED
        and step.state is RemediationState.BLOCKED
        and not notes
    ):
        # allow verify after blocked, but require explicit note elsewhere; keep permissive
        pass
    new_owner = owner if owner is not None else step.owner
    new_notes = notes if notes else step.notes
    new_blocked = blocked_reason if blocked_reason else step.blocked_reason
    if target_state is not RemediationState.BLOCKED:
        new_blocked = ""
    return RemediationStep(
        id=step.id,
        description=step.description,
        state=target_state,
        owner=new_owner,
        due_date=step.due_date,
        notes=new_notes,
        blocked_reason=new_blocked,
    )


def set_step_owner(
    steps: Iterable[RemediationStep],
    step_id: str,
    owner: str,
) -> tuple[RemediationStep, ...]:
    """Assign an owner to a step."""
    owner_clean = owner.strip()
    if not owner_clean:
        raise RemediationError("owner must not be empty")
    updated: list[RemediationStep] = []
    found = False
    for step in steps:
        if step.id == step_id:
            found = True
            updated.append(
                RemediationStep(
                    id=step.id,
                    description=step.description,
                    state=step.state,
                    owner=owner_clean,
                    due_date=step.due_date,
                    notes=step.notes,
                    blocked_reason=step.blocked_reason,
                )
            )
        else:
            updated.append(step)
    if not found:
        raise RemediationError(f"unknown remediation step: {step_id}")
    return tuple(updated)


def blockers(plan: RemediationPlan | Finding) -> tuple[RemediationStep, ...]:
    """Return blocked steps."""
    resolved = build_plan(plan) if isinstance(plan, Finding) else plan
    return resolved.blocked


def validate_plan(steps: Iterable[RemediationStep]) -> list[ValidationIssue]:
    """Validate remediation steps for consistency."""
    issues: list[ValidationIssue] = []
    seen: set[str] = set()
    for index, step in enumerate(steps):
        path = f"remediation_steps[{index}]"
        if step.id in seen:
            issues.append(
                ValidationIssue(
                    path=f"{path}.id",
                    message=f"duplicate remediation step id: {step.id}",
                    code="duplicate",
                )
            )
        seen.add(step.id)
        if step.state is RemediationState.BLOCKED and not step.blocked_reason:
            issues.append(
                ValidationIssue(
                    path=f"{path}.blocked_reason",
                    message="blocked steps must include blocked_reason",
                    code="missing_blocked_reason",
                )
            )
        if step.state is RemediationState.VERIFIED and not step.description:
            issues.append(
                ValidationIssue(
                    path=f"{path}.description", message="description required", code="missing"
                )
            )
        if step.due_date is not None and len(step.due_date) < 8:
            issues.append(
                ValidationIssue(
                    path=f"{path}.due_date",
                    message="due_date must be an ISO-like date string",
                    code="invalid_date",
                )
            )
    return issues


def merge_steps(
    existing: Iterable[RemediationStep],
    updates: Iterable[RemediationStep],
) -> tuple[RemediationStep, ...]:
    """Merge step updates by id; unknown IDs are appended."""
    by_id: dict[str, RemediationStep] = {step.id: step for step in existing}
    order = [step.id for step in existing]
    for step in updates:
        if step.id not in by_id:
            order.append(step.id)
        by_id[step.id] = step
    return tuple(by_id[step_id] for step_id in order)


def remediation_template_for_category(category: str) -> tuple[RemediationStep, ...]:
    """Return a small default remediation plan template for common categories."""
    key = category.strip().lower()
    if key in {"xss", "cross-site scripting"}:
        return (
            RemediationStep(
                id="plan-1", description="Identify all affected render paths and encoding contexts."
            ),
            RemediationStep(
                id="plan-2", description="Apply contextual output encoding and input validation."
            ),
            RemediationStep(
                id="plan-3", description="Add regression tests for reflected/stored payloads."
            ),
        )
    if key in {"sqli", "sql injection"}:
        return (
            RemediationStep(
                id="plan-1",
                description="Replace string-concatenated queries with parameterized statements.",
            ),
            RemediationStep(
                id="plan-2", description="Restrict database account privileges to least privilege."
            ),
            RemediationStep(
                id="plan-3", description="Add injection regression tests and query logging review."
            ),
        )
    if key in {"ssrf"}:
        return (
            RemediationStep(
                id="plan-1", description="Enforce allowlist for outbound destinations and schemes."
            ),
            RemediationStep(
                id="plan-2",
                description="Block internal metadata and link-local ranges at network layer.",
            ),
            RemediationStep(
                id="plan-3", description="Add egress monitoring and SSRF regression tests."
            ),
        )
    if key in {"idor", "access control", "broken access control"}:
        return (
            RemediationStep(
                id="plan-1", description="Enforce object-level authorization checks server-side."
            ),
            RemediationStep(
                id="plan-2",
                description="Add tests for horizontal and vertical access control bypass.",
            ),
            RemediationStep(
                id="plan-3", description="Audit similar endpoints for missing ownership checks."
            ),
        )
    return (
        RemediationStep(id="plan-1", description="Document root cause and affected scope."),
        RemediationStep(id="plan-2", description="Implement and review a targeted fix."),
        RemediationStep(id="plan-3", description="Verify fix and add regression coverage."),
    )


def apply_template(finding: Finding, *, overwrite: bool = False) -> Finding:
    """Attach a default remediation template to a finding."""
    if finding.remediation_steps and not overwrite:
        return finding
    template = remediation_template_for_category(finding.category)
    from dataclasses import replace

    return replace(finding, remediation_steps=template)
