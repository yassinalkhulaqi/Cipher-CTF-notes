"""Tests for remediation planning and progress helpers."""

from __future__ import annotations

import pytest

from redscribe.v6.findings.remediation import (
    RemediationError,
    RemediationPlan,
    apply_template,
    blockers,
    build_plan,
    mark_step,
    merge_steps,
    next_action,
    plan_progress,
    remediation_template_for_category,
    set_step_owner,
    summarize_plan,
    validate_plan,
)
from redscribe.v6.findings.types import (
    Finding,
    RemediationState,
    RemediationStep,
)


def step(
    step_id: str,
    state: RemediationState | str = RemediationState.PLANNED,
    *,
    description: str = "Do the work",
    owner: str = "",
    due_date: str | None = None,
    notes: str = "",
    blocked_reason: str = "",
) -> RemediationStep:
    return RemediationStep(
        id=step_id,
        description=description,
        state=state,
        owner=owner,
        due_date=due_date,
        notes=notes,
        blocked_reason=blocked_reason,
    )


def finding_with_steps(*steps: RemediationStep, **overrides: object) -> Finding:
    data: dict[str, object] = {
        "id": "f1",
        "title": "Finding title",
        "summary": "A sufficiently detailed summary.",
        "owner": "alice",
        "category": "xss",
        "remediation_steps": [item.as_dict() for item in steps],
    }
    data.update(overrides)
    return Finding.from_dict(data)


class TestRemediationPlan:
    def test_empty_plan(self) -> None:
        plan = RemediationPlan(finding_id="f1")
        assert plan.total == 0
        assert plan.completed == 0
        assert plan.is_complete is False
        assert plan.percent_complete == 0.0
        assert plan.has_blockers is False

    def test_counts(self) -> None:
        plan = RemediationPlan(
            finding_id="f1",
            steps=(
                step("a", RemediationState.VERIFIED),
                step("b", RemediationState.IN_PROGRESS),
                step("c", RemediationState.READY),
                step("d", RemediationState.PLANNED),
                step("e", RemediationState.BLOCKED, blocked_reason="vendor"),
            ),
        )
        assert plan.total == 5
        assert plan.completed == 1
        assert len(plan.pending) == 1
        assert len(plan.in_progress) == 1
        assert len(plan.ready) == 1
        assert len(plan.blocked) == 1
        assert len(plan.active) == 3
        assert plan.has_blockers is True

    def test_is_complete(self) -> None:
        plan = RemediationPlan(
            finding_id="f1",
            steps=(step("a", RemediationState.VERIFIED), step("b", RemediationState.VERIFIED)),
        )
        assert plan.is_complete is True
        assert plan.percent_complete == 100.0

    def test_percent_complete(self) -> None:
        plan = RemediationPlan(
            finding_id="f1",
            steps=(step("a", RemediationState.VERIFIED), step("b", RemediationState.PLANNED)),
        )
        assert plan.percent_complete == 50.0

    def test_as_dict(self) -> None:
        plan = RemediationPlan(
            finding_id="f1",
            steps=(step("a", RemediationState.BLOCKED, blocked_reason="x"),),
            owner="alice",
        )
        data = plan.as_dict()
        assert data["finding_id"] == "f1"
        assert data["owner"] == "alice"
        assert data["has_blockers"] is True
        assert data["blocked_step_ids"] == ["a"]


class TestBuildPlan:
    def test_build_from_finding(self) -> None:
        finding = finding_with_steps(step("a"), step("b"))
        plan = build_plan(finding)
        assert plan.finding_id == finding.id
        assert plan.owner == "alice"
        assert plan.steps == finding.remediation_steps

    def test_build_empty(self) -> None:
        plan = build_plan(finding_with_steps())
        assert plan.total == 0


class TestPlanProgress:
    def test_progress_shape(self) -> None:
        finding = finding_with_steps(
            step("a", RemediationState.VERIFIED),
            step("b", RemediationState.IN_PROGRESS),
            step("c", RemediationState.BLOCKED, blocked_reason="vendor"),
        )
        progress = plan_progress(finding)
        assert progress["finding_id"] == "f1"
        assert progress["total"] == 3
        assert progress["completed"] == 1
        assert progress["blocked_count"] == 1
        assert progress["owner"] == "alice"
        by_state = progress["by_state"]
        assert isinstance(by_state, dict)
        assert by_state["verified"] == 1
        assert by_state["in_progress"] == 1
        assert by_state["blocked"] == 1

    def test_progress_accepts_plan(self) -> None:
        plan = RemediationPlan(finding_id="f2", steps=(step("a"),))
        assert plan_progress(plan)["finding_id"] == "f2"

    def test_next_action_priority(self) -> None:
        finding = finding_with_steps(
            step("a", RemediationState.PLANNED),
            step("b", RemediationState.READY),
            step("c", RemediationState.IN_PROGRESS),
        )
        progress = plan_progress(finding)
        assert progress["next_action_ids"] == ["c", "b", "a"]

    def test_blocked_not_next(self) -> None:
        finding = finding_with_steps(step("a", RemediationState.BLOCKED, blocked_reason="x"))
        assert plan_progress(finding)["next_action_ids"] == []


class TestSummarizePlan:
    def test_no_steps(self) -> None:
        assert "no remediation steps" in summarize_plan(finding_with_steps())

    def test_partial(self) -> None:
        finding = finding_with_steps(
            step("a", RemediationState.VERIFIED),
            step("b", RemediationState.PLANNED),
        )
        summary = summarize_plan(finding)
        assert "1/2 verified" in summary
        assert "50%" in summary

    def test_blocked(self) -> None:
        finding = finding_with_steps(step("a", RemediationState.BLOCKED, blocked_reason="vendor"))
        assert "blocked: a" in summarize_plan(finding)

    def test_complete(self) -> None:
        finding = finding_with_steps(
            step("a", RemediationState.VERIFIED),
            step("b", RemediationState.VERIFIED),
        )
        assert "ready for retest" in summarize_plan(finding)

    def test_accepts_plan(self) -> None:
        plan = RemediationPlan(finding_id="f", steps=(step("a", RemediationState.VERIFIED),))
        assert "1/1 verified" in summarize_plan(plan)


class TestNextAction:
    def test_none_when_complete(self) -> None:
        finding = finding_with_steps(step("a", RemediationState.VERIFIED))
        assert next_action(finding) is None

    def test_picks_in_progress(self) -> None:
        finding = finding_with_steps(
            step("a", RemediationState.PLANNED),
            step("b", RemediationState.IN_PROGRESS),
        )
        action = next_action(finding)
        assert action is not None
        assert action.id == "b"

    def test_ready_before_planned(self) -> None:
        finding = finding_with_steps(
            step("a", RemediationState.PLANNED),
            step("b", RemediationState.READY),
        )
        action = next_action(finding)
        assert action is not None
        assert action.id == "b"


class TestMarkStep:
    def test_marks_state(self) -> None:
        steps = (step("a"), step("b"))
        updated = mark_step(steps, "b", RemediationState.IN_PROGRESS)
        assert updated[1].state is RemediationState.IN_PROGRESS
        assert updated[0].state is RemediationState.PLANNED
        assert steps[1].state is RemediationState.PLANNED

    def test_accepts_state_string(self) -> None:
        updated = mark_step((step("a"),), "a", "verified")
        assert updated[0].state is RemediationState.VERIFIED

    def test_unknown_step(self) -> None:
        with pytest.raises(RemediationError):
            mark_step((step("a"),), "missing", RemediationState.VERIFIED)

    def test_unknown_state(self) -> None:
        with pytest.raises(RemediationError):
            mark_step((step("a"),), "a", "nonsense")

    def test_block_requires_reason(self) -> None:
        with pytest.raises(RemediationError):
            mark_step((step("a"),), "a", RemediationState.BLOCKED)

    def test_block_with_reason(self) -> None:
        updated = mark_step((step("a"),), "a", RemediationState.BLOCKED, blocked_reason="vendor")
        assert updated[0].is_blocked is True
        assert updated[0].blocked_reason == "vendor"

    def test_unblock_clears_reason(self) -> None:
        steps = (step("a", RemediationState.BLOCKED, blocked_reason="vendor"),)
        updated = mark_step(steps, "a", RemediationState.IN_PROGRESS)
        assert updated[0].blocked_reason == ""

    def test_updates_owner_and_notes(self) -> None:
        updated = mark_step(
            (step("a"),), "a", RemediationState.IN_PROGRESS, owner="bob", notes="working"
        )
        assert updated[0].owner == "bob"
        assert updated[0].notes == "working"

    def test_preserves_when_empty(self) -> None:
        steps = (step("a", owner="alice", notes="old"),)
        updated = mark_step(steps, "a", RemediationState.IN_PROGRESS)
        assert updated[0].owner == "alice"
        assert updated[0].notes == "old"


class TestSetStepOwner:
    def test_sets_owner(self) -> None:
        updated = set_step_owner((step("a"),), "a", "  bob  ")
        assert updated[0].owner == "bob"

    def test_empty_owner(self) -> None:
        with pytest.raises(RemediationError):
            set_step_owner((step("a"),), "a", "   ")

    def test_unknown_step(self) -> None:
        with pytest.raises(RemediationError):
            set_step_owner((step("a"),), "missing", "bob")

    def test_preserves_other_fields(self) -> None:
        updated = set_step_owner(
            (step("a", RemediationState.READY, due_date="2026-01-01"),), "a", "bob"
        )
        assert updated[0].state is RemediationState.READY
        assert updated[0].due_date == "2026-01-01"


class TestBlockers:
    def test_returns_blocked(self) -> None:
        finding = finding_with_steps(
            step("a", RemediationState.BLOCKED, blocked_reason="x"),
            step("b"),
        )
        blocked = blockers(finding)
        assert [item.id for item in blocked] == ["a"]


class TestValidatePlan:
    def test_valid(self) -> None:
        assert validate_plan((step("a"), step("b"))) == []

    def test_duplicate_ids(self) -> None:
        issues = validate_plan((step("a"), step("a", RemediationState.VERIFIED)))
        assert any(issue.code == "duplicate" for issue in issues)

    def test_short_due_date(self) -> None:
        issues = validate_plan((step("a", due_date="2026"),))
        assert any(issue.code == "invalid_date" for issue in issues)

    def test_valid_due_date(self) -> None:
        assert validate_plan((step("a", due_date="2026-01-01"),)) == []


class TestMergeSteps:
    def test_updates_existing_in_place(self) -> None:
        existing = (step("a"), step("b"))
        updates = (step("a", RemediationState.VERIFIED),)
        merged = merge_steps(existing, updates)
        assert [item.id for item in merged] == ["a", "b"]
        assert merged[0].state is RemediationState.VERIFIED

    def test_appends_unknown(self) -> None:
        merged = merge_steps((step("a"),), (step("b"),))
        assert [item.id for item in merged] == ["a", "b"]

    def test_empty_updates(self) -> None:
        assert merge_steps((step("a"),), ()) == (step("a"),)


class TestTemplates:
    @pytest.mark.parametrize(
        "category",
        ["xss", "cross-site scripting", "sqli", "sql injection", "ssrf", "idor", "access control"],
    )
    def test_known_categories(self, category: str) -> None:
        template = remediation_template_for_category(category)
        assert len(template) == 3
        assert [item.id for item in template] == ["plan-1", "plan-2", "plan-3"]

    def test_default_template(self) -> None:
        template = remediation_template_for_category("unknown-category")
        assert len(template) == 3
        assert all(item.state is RemediationState.PLANNED for item in template)

    def test_case_insensitive(self) -> None:
        assert remediation_template_for_category("XSS") == remediation_template_for_category("xss")

    def test_sqli_mentions_parameterized(self) -> None:
        template = remediation_template_for_category("sqli")
        assert "parameterized" in template[0].description

    def test_ssrf_mentions_allowlist(self) -> None:
        template = remediation_template_for_category("ssrf")
        assert "allowlist" in template[0].description


class TestApplyTemplate:
    def test_applies_when_empty(self) -> None:
        finding = finding_with_steps()
        updated = apply_template(finding)
        assert len(updated.remediation_steps) == 3
        assert updated.id == finding.id

    def test_does_not_overwrite_by_default(self) -> None:
        finding = finding_with_steps(step("custom"))
        updated = apply_template(finding)
        assert [item.id for item in updated.remediation_steps] == ["custom"]

    def test_overwrite(self) -> None:
        finding = finding_with_steps(step("custom"))
        updated = apply_template(finding, overwrite=True)
        assert [item.id for item in updated.remediation_steps] == ["plan-1", "plan-2", "plan-3"]

    def test_category_specific_template(self) -> None:
        finding = finding_with_steps()
        updated = apply_template(finding)
        assert "output encoding" in updated.remediation_steps[1].description
