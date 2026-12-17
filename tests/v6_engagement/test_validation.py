"""Tests for validation rules, reports, and transition checks."""

from __future__ import annotations

import pytest

from redscribe.v6.engagement.state import StateMachine
from redscribe.v6.engagement.types import (
    ISSUE_INFO,
    ISSUE_WARNING,
    ActivityEntry,
    Engagement,
    EngagementState,
    EvidenceRef,
    FindingRef,
    Milestone,
    MilestoneState,
    Objective,
    ObjectiveStatus,
    ReportLink,
    ScopeEntry,
    ScopeKind,
    Stakeholder,
    ValidationIssue,
)
from redscribe.v6.engagement.validation import (
    RESERVED_IDS,
    EngagementValidationError,
    ValidationReport,
    ValidationSeverity,
    validate_activity,
    validate_all,
    validate_dependency,
    validate_description,
    validate_engagement,
    validate_evidence,
    validate_finding,
    validate_id,
    validate_milestone,
    validate_objective,
    validate_report,
    validate_scope_entry,
    validate_scope_value,
    validate_stakeholder,
    validate_tags,
    validate_tick_order,
    validate_title,
    validate_transition,
    validation_summary,
)


def test_validation_severity_enum() -> None:
    assert ValidationSeverity.ERROR.blocks
    assert not ValidationSeverity.WARNING.blocks
    assert ValidationSeverity.WARNING.label == "Warning"
    assert ValidationSeverity.coerce("info") is ValidationSeverity.INFO
    assert ValidationSeverity.coerce("nonsense") is ValidationSeverity.ERROR
    assert ValidationSeverity.coerce(ValidationSeverity.WARNING) is ValidationSeverity.WARNING
    assert "new" in RESERVED_IDS


def test_validation_report_properties() -> None:
    report = ValidationReport(
        "subject",
        (
            ValidationIssue("err", "a", "error text"),
            ValidationIssue("warn", "b", "warn text", ISSUE_WARNING),
            ValidationIssue("info", "c", "info text", ISSUE_INFO),
        ),
        4,
        ("scope", "scope"),
    )
    assert not report.ok
    assert report.failed
    assert len(report.errors) == 1
    assert len(report.warnings) == 1
    assert len(report.infos) == 1
    assert report.count == 3
    assert not report.is_empty
    assert report.has_code("err")
    assert not report.has_code("missing")
    assert report.first() is not None
    assert report.first_error().code == "err"
    assert "subject" in report.summary_line
    assert report.codes == ("err", "warn", "info")
    assert len(report.lines()) == 3
    assert report.tags == ("scope",)
    assert ValidationReport.from_dict(report.to_dict()) == report
    assert ValidationReport().is_empty
    assert ValidationReport().ok
    assert ValidationReport().first() is None
    assert ValidationReport().first_error() is None


def test_report_merge_filter_and_require() -> None:
    first = ValidationReport("a", (ValidationIssue("x", "p", "m"),), 2, ("one",))
    second = ValidationReport("b", (ValidationIssue("y", "q", "n", ISSUE_WARNING),), 5, ("two",))
    merged = first.merge(second)
    assert merged.count == 2
    assert merged.subject == "a"
    assert merged.tick == 5
    assert merged.tags == ("one", "two")
    assert merged.filtered("warning").codes == ("y",)
    with pytest.raises(EngagementValidationError, match="m") as excinfo:
        merged.require_ok()
    assert len(excinfo.value.issues) == 1
    ValidationReport("ok", (ValidationIssue("y", "q", "n", ISSUE_WARNING),)).require_ok()
    assert validation_summary(merged)["errors"] == "1"


def test_report_with_issue() -> None:
    report = ValidationReport("x").with_issue("bad", "field", "message", ValidationSeverity.WARNING)
    assert report.codes == ("bad",)
    assert report.warnings
    assert ValidationReport("x").with_issue("bad", "field", "message").errors


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("eng-valid_1:a", ()),
        ("", ("id_missing",)),
        ("ab", ("id_too_short",)),
        ("UPPER", ("id_unsafe_characters", "id_not_normalized")),
        ("new", ("id_reserved",)),
    ],
)
def test_validate_id(value: str, expected: tuple[str, ...]) -> None:
    report = validate_id(value)
    assert report.codes == expected


def test_validate_id_length_limit() -> None:
    assert validate_id("a" * 81).has_code("id_too_long")


def test_validate_title_description_and_tags() -> None:
    assert validate_title("Good title").ok
    assert validate_title("").has_code("title_missing")
    assert validate_title("line\nbreak").has_code("title_multiline")
    assert validate_title(" x ").has_code("title_untrimmed")
    assert validate_title("x" * 161).has_code("title_too_long")
    assert validate_description("x" * 4001).has_code("description_too_long")
    tag_report = validate_tags(("x" * 41, "BadTag"))
    assert tag_report.has_code("tag_too_long")
    assert "tag_not_normalized" in tag_report.codes


@pytest.mark.parametrize(
    ("kind", "value", "expected_code"),
    [
        (ScopeKind.DOMAIN, "example.com", ""),
        (ScopeKind.DOMAIN, "localhost", "scope_domain_requires_dot"),
        (ScopeKind.HOST, "bad..host", "scope_invalid_domain"),
        (ScopeKind.IP_RANGE, "10.0.0.0/24", ""),
        (ScopeKind.IP_RANGE, "999.0.0.1", "scope_invalid_ipv4"),
        (ScopeKind.NETWORK, "10.0.0.1-10.0.0.9", ""),
        (ScopeKind.REPOSITORY, "acme/web", ""),
        (ScopeKind.REPOSITORY, "!!!", "scope_invalid_repository"),
        (ScopeKind.APPLICATION, "Web App", ""),
        (ScopeKind.DOMAIN, "", "scope_value_missing"),
        (ScopeKind.DOMAIN, "*.example.com", "scope_wildcard"),
    ],
)
def test_validate_scope_value(kind: ScopeKind, value: str, expected_code: str) -> None:
    report = validate_scope_value(kind, value)
    if expected_code:
        assert report.has_code(expected_code)
    else:
        assert not report.has_code("scope_value_missing")


def test_validate_scope_entry() -> None:
    entry = ScopeEntry("sc-1", ScopeKind.DOMAIN, "example.com", excludes=("bad..host",))
    report = validate_scope_entry(entry)
    assert report.has_code("scope_invalid_domain")
    assert validate_scope_entry(ScopeEntry("sc-2", ScopeKind.HOST, "host.local")).ok


def test_validate_tick_order() -> None:
    assert validate_tick_order(1, 5).ok
    assert validate_tick_order(5, 1).has_code("tick_order_inverted")
    assert validate_tick_order(-1, 0).has_code("tick_negative")
    assert validate_tick_order(1, 2, due_tick=-1).has_code("due_tick_negative")
    assert validate_tick_order(1, 2, completed_tick=0).has_code("completed_before_creation")
    late = validate_tick_order(1, 2, due_tick=3, completed_tick=5)
    assert late.has_code("completed_after_due")


def test_validate_dependency() -> None:
    report = validate_dependency(
        "obj-a", ("obj-a", "missing", "obj-b", "obj-b"), ("obj-a", "obj-b")
    )
    codes = report.codes
    assert "dependency_self_reference" in codes
    assert "dependency_unknown" in codes
    assert "dependency_duplicate" in codes
    assert validate_dependency("obj-a", ("obj-b",), ("obj-b",)).ok


def test_validate_stakeholder() -> None:
    good = Stakeholder("sh-1", "Alice", "lead", "alice@example.com", True)
    assert validate_stakeholder(good).ok
    bad = validate_stakeholder(Stakeholder("sh-2", "", "", "nope"))
    codes = bad.codes
    assert "stakeholder_name_missing" in codes
    assert "stakeholder_role_missing" in codes
    assert "stakeholder_email_invalid" in codes
    assert "stakeholder_email_missing" in codes


def test_validate_objective() -> None:
    objective = Objective(
        "obj-a",
        "Good",
        priority="high",
        depends_on=("obj-b",),
        created_tick=1,
        status=ObjectiveStatus.DONE,
        completed_tick=3,
    )
    report = validate_objective(objective, ("obj-a", "obj-b"))
    assert report.ok
    unknown = validate_objective(objective, ("obj-a",))
    assert unknown.has_code("dependency_unknown")
    blocked = Objective("obj-b", "B", status=ObjectiveStatus.BLOCKED)
    assert validate_objective(blocked).has_code("objective_block_reason_missing")
    missing_completion = Objective("obj-c", "C", status=ObjectiveStatus.SKIPPED)
    assert validate_objective(missing_completion).ok


def test_validate_milestone() -> None:
    assert validate_milestone(Milestone("ms-1", "Good", due_tick=5)).ok
    assert validate_milestone(Milestone("ms-2", "", due_tick=-1)).has_code("title_missing")
    complete_missing = Milestone("ms-3", "Done", due_tick=5, state=MilestoneState.COMPLETE)
    assert validate_milestone(complete_missing).ok
    missed_with_completion = Milestone(
        "ms-4", "Missed", due_tick=5, state=MilestoneState.MISSED, completed_tick=4
    )
    assert validate_milestone(missed_with_completion).has_code("milestone_missed_with_completion")


def test_validate_finding_evidence_report_activity() -> None:
    finding = FindingRef("f-1", "Bug", "high", "obj-a")
    assert validate_finding(finding).ok
    assert validate_finding(finding, ("obj-b",)).has_code("finding_objective_unknown")
    assert validate_finding(FindingRef("f-2", "Bug", "low")).has_code("finding_objective_missing")
    evidence = EvidenceRef("ev-1", "log", "a.txt", "a" * 64, size_bytes=5)
    assert validate_evidence(evidence).ok
    bad_codes = validate_evidence(EvidenceRef("ev-2", "log", "", "abc", size_bytes=-1)).codes
    assert {"evidence_path_missing", "evidence_bad_checksum"}.issubset(bad_codes)
    report_link = ReportLink("r-1", "Report", "r.md", status="final")
    assert validate_report(report_link).ok
    bad_codes = validate_report(ReportLink("r-2", "", "", status="weird")).codes
    assert {"report_path_missing", "report_status_unknown"}.issubset(bad_codes)
    activity = ActivityEntry("act-1", 1, "alice", "note", "detail")
    assert validate_activity(activity).ok
    assert validate_activity(ActivityEntry("act-2", 1, "", "")).has_code("activity_action_missing")


def test_validate_transition() -> None:
    engagement = Engagement("eng-a", "A", owner="alice")
    report = validate_transition(engagement, "active", actor="alice", reason="go", tick=2)
    assert report.has_code("transition_denied")
    assert len(report.errors) == 2
    ready = Engagement(
        "eng-b",
        "B",
        owner="alice",
        scope=(ScopeEntry("sc-1", ScopeKind.DOMAIN, "example.com"),),
        objectives=(Objective("obj-1", "One"),),
    )
    allowed = validate_transition(ready, "active", actor="alice", reason="go", tick=2)
    assert allowed.ok
    forced = validate_transition(
        engagement, "active", actor="alice", reason="override", tick=2, forced=True
    )
    assert forced.ok
    assert forced.has_code("transition_forced")
    paused = validate_transition(ready, "paused", actor="alice", tick=2)
    assert not paused.ok
    assert paused.has_code("transition_reason_missing")
    assert paused.has_code("transition_denied")


def test_validate_engagement_composes_all_sections() -> None:
    engagement = Engagement(
        "eng-full",
        "Full",
        owner="alice",
        state=EngagementState.ACTIVE,
        tags=("web",),
        created_tick=1,
        updated_tick=4,
        stakeholders=(Stakeholder("sh-1", "Alice", "lead", "alice@example.com"),),
        scope=(ScopeEntry("sc-1", ScopeKind.DOMAIN, "example.com"),),
        objectives=(Objective("obj-1", "Recon", status=ObjectiveStatus.DONE, completed_tick=2),),
        milestones=(Milestone("ms-1", "Report", due_tick=10),),
        findings=(FindingRef("f-1", "Bug", "high", "obj-1"),),
        evidence=(EvidenceRef("ev-1", "log", "a.txt", "a" * 64),),
        reports=(ReportLink("r-1", "Report", "r.md", status="final"),),
        activity=(ActivityEntry("act-1", 4, "alice", "note"),),
    )
    report = validate_engagement(engagement, machine=StateMachine())
    assert report.ok
    invalid = engagement.with_fields(title="")
    assert validate_engagement(invalid).has_code("title_missing")
    no_owner = Engagement("eng-no-owner", "No owner")
    assert validate_engagement(no_owner).has_code("owner_missing")


def test_validate_engagement_checks_history_when_machine_supplied() -> None:
    engagement = Engagement(
        "eng-history",
        "History",
        created_tick=1,
        updated_tick=5,
        transitions=(),
    )
    assert validate_engagement(engagement, machine=StateMachine()).ok


def test_validate_all() -> None:
    good = Engagement("eng-good", "Good", owner="alice")
    bad = Engagement("eng-bad", "")
    report = validate_all((good, bad), tick=3)
    assert report.subject == "engagements"
    assert report.tick == 3
    assert report.has_code("title_missing")
    assert len(report.errors) >= 1
