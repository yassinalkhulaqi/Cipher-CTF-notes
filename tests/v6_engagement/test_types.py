"""Tests for the immutable v6 engagement domain types."""

from __future__ import annotations

import pytest

from redscribe.v6.engagement.types import (
    ISSUE_WARNING,
    ActivityEntry,
    Engagement,
    EngagementDigest,
    EngagementKind,
    EngagementQuery,
    EngagementSnapshot,
    EngagementState,
    EvidenceRef,
    FindingRef,
    Milestone,
    MilestoneState,
    Objective,
    ObjectiveStatus,
    Priority,
    ReportLink,
    ScopeEntry,
    ScopeKind,
    Stakeholder,
    StateTransition,
    ValidationIssue,
    checksum_of,
    coerce_kind,
    coerce_milestone_state,
    coerce_objective_status,
    coerce_priority,
    coerce_scope_kind,
    coerce_state,
    default_query,
    format_tick,
    is_active_state,
    is_terminal_state,
    kind_label,
    normalize_tags,
    normalize_token,
    priority_weight,
    state_label,
    state_rank,
    valid_kinds,
    valid_states,
)


def test_enum_labels_are_human_readable() -> None:
    assert EngagementKind.PENTEST.label == "Penetration test"
    assert EngagementState.REPORTING.label == "Reporting"
    assert ScopeKind.IP_RANGE.label == "IP range"
    assert ObjectiveStatus.BLOCKED.label == "Blocked"
    assert MilestoneState.MISSED.label == "Missed"
    assert Priority.CRITICAL.label == "Critical"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("pentest", EngagementKind.PENTEST),
        ("PENTEST", EngagementKind.PENTEST),
        (EngagementKind.CTF, EngagementKind.CTF),
        ("unknown", EngagementKind.RESEARCH),
        (None, EngagementKind.RESEARCH),
    ],
)
def test_coerce_kind(raw: object, expected: EngagementKind) -> None:
    assert coerce_kind(raw) is expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("active", EngagementState.ACTIVE),
        ("ARCHIVED", EngagementState.ARCHIVED),
        (EngagementState.DRAFT, EngagementState.DRAFT),
        ("nonsense", EngagementState.DRAFT),
    ],
)
def test_coerce_state(raw: object, expected: EngagementState) -> None:
    assert coerce_state(raw) is expected


def test_coerce_remaining_enums() -> None:
    assert coerce_scope_kind("Domain") is ScopeKind.DOMAIN
    assert coerce_scope_kind(42) is ScopeKind.HOST
    assert coerce_objective_status("done") is ObjectiveStatus.DONE
    assert coerce_objective_status("") is ObjectiveStatus.PLANNED
    assert coerce_milestone_state("complete") is MilestoneState.COMPLETE
    assert coerce_milestone_state("x") is MilestoneState.UPCOMING
    assert coerce_priority("high") is Priority.HIGH
    assert coerce_priority("x") is Priority.MEDIUM


def test_enum_flags_and_weights() -> None:
    assert EngagementKind.PENTEST.requires_signed_scope
    assert not EngagementKind.CTF.requires_signed_scope
    assert EngagementState.CLOSED.is_terminal
    assert not EngagementState.DRAFT.is_terminal
    assert EngagementState.ACTIVE.is_working
    assert ScopeKind.DOMAIN.supports_children
    assert ScopeKind.NETWORK.supports_ranges
    assert ObjectiveStatus.DONE.counts_as_progress
    assert ObjectiveStatus.BLOCKED.allows_activity
    assert MilestoneState.UPCOMING.is_open
    assert Priority.HIGH.is_urgent
    assert priority_weight(Priority.CRITICAL) == 4


def test_valid_state_and_kind_lists_are_ordered() -> None:
    assert valid_states() == (
        EngagementState.DRAFT,
        EngagementState.ACTIVE,
        EngagementState.PAUSED,
        EngagementState.REPORTING,
        EngagementState.CLOSED,
        EngagementState.ARCHIVED,
    )
    assert valid_kinds() == tuple(sorted(EngagementKind, key=lambda item: item.name))
    assert state_label(EngagementState.DRAFT) == "Draft"
    assert kind_label(EngagementKind.BUG_BOUNTY) == "Bug bounty"
    assert state_rank(EngagementState.ARCHIVED) == 5
    assert is_terminal_state(EngagementState.ARCHIVED)
    assert is_active_state(EngagementState.PAUSED)


def test_normalization_helpers() -> None:
    assert normalize_token("  Hello-World  ") == "hello_world"
    assert normalize_tags([" Alpha ", "alpha", "Beta", ""]) == ("alpha", "beta")
    assert format_tick(12) == "T000012"
    assert checksum_of({"a": 1}) == checksum_of({"a": 1})
    assert checksum_of({"a": 1}) != checksum_of({"a": 2})


def test_stakeholder_normalizes_and_round_trips() -> None:
    stakeholder = Stakeholder(
        " sh-1 ", " Alice ", " Lead ", "Alice@Example.COM ", True, " primary "
    )
    assert stakeholder.id == "sh-1"
    assert stakeholder.role == "lead"
    assert stakeholder.email == "alice@example.com"
    assert stakeholder.primary
    assert stakeholder.display == "Alice (lead)"
    copied = Stakeholder.from_dict(stakeholder.to_dict())
    assert copied == stakeholder
    assert stakeholder.with_role("client").role == "client"


def test_scope_entry_normalizes_and_round_trips() -> None:
    entry = ScopeEntry(
        " sc-1 ",
        "domain",
        " Example.COM ",
        "prod",
        ("API ", "api"),
        (" staging ",),
        "high",
        7,
    )
    assert entry.kind is ScopeKind.DOMAIN
    assert entry.priority is Priority.HIGH
    assert entry.includes == ("api",)
    assert entry.excludes == ("staging",)
    assert entry.label == "Domain: Example.COM"
    assert entry.has_exclusions
    assert ScopeEntry.from_dict(entry.to_dict()) == entry
    assert entry.with_exclusion(" dev ").excludes == ("staging", "dev")


def test_objective_status_transitions_and_evidence() -> None:
    objective = Objective("obj-1", "Recon", priority="high", created_tick=3)
    assert not objective.is_done
    assert objective.needs_attention
    assert objective.evidence_count == 0
    started = objective.with_status(ObjectiveStatus.ACTIVE, 4)
    assert started.status is ObjectiveStatus.ACTIVE
    assert started.completed_tick is None
    done = started.with_status(ObjectiveStatus.DONE, 9)
    assert done.is_done
    assert done.completed_tick == 9
    reopened = done.with_status(ObjectiveStatus.PLANNED, 10)
    assert reopened.completed_tick is None
    with_evidence = started.with_evidence("ev-1").with_evidence("ev-1")
    assert with_evidence.evidence == ("ev-1",)
    assert Objective.from_dict(objective.to_dict()) == objective


def test_objective_normalizes_dependencies_and_blocked_reason() -> None:
    objective = Objective(
        "obj-2",
        " Scan ",
        depends_on=(" obj-1 ", "obj-1", ""),
        owner="Alice",
        tags=(" Web ", "web"),
        blocked_reason=" waiting ",
    )
    assert objective.title == "Scan"
    assert objective.depends_on == ("obj-1",)
    assert objective.owner == "alice"
    assert objective.tags == ("web",)
    assert objective.blocked_reason == "waiting"
    blocked = objective.with_status(ObjectiveStatus.BLOCKED, 4, "needs token")
    assert blocked.blocked_reason == "needs token"
    unblocked = blocked.with_status(ObjectiveStatus.ACTIVE, 5)
    assert unblocked.blocked_reason == ""


def test_milestone_state_and_completion_bookkeeping() -> None:
    milestone = Milestone("ms-1", "Report", due_tick=20, reminder_ticks=3)
    assert milestone.state is MilestoneState.UPCOMING
    assert milestone.is_open
    assert milestone.ticks_remaining == 20
    due = milestone.with_state(MilestoneState.DUE, 18)
    assert due.state is MilestoneState.DUE
    assert due.completed_tick is None
    complete = due.with_state(MilestoneState.COMPLETE, 19)
    assert complete.completed_tick == 19
    assert not complete.is_open
    assert Milestone.from_dict(milestone.to_dict()) == milestone


def test_finding_evidence_and_report_references() -> None:
    finding = FindingRef("f-1", " XSS ", "critical", "obj-1", 5, " note ")
    assert finding.is_high_impact
    assert finding.objective_id == "obj-1"
    assert FindingRef.from_dict(finding.to_dict()) == finding
    evidence = EvidenceRef("ev-1", "Screenshot", " /tmp/shot.png ", "abc", "obj-1", 6)
    assert evidence.kind == "screenshot"
    assert evidence.display_name == "shot.png"
    assert not evidence.has_hash
    hashed = EvidenceRef("ev-2", "log", "log.txt", "a" * 64)
    assert hashed.has_hash
    assert EvidenceRef.from_dict(evidence.to_dict()) == evidence
    report = ReportLink("r-1", " Final ", "report.md", " Findings ", 8, "draft")
    assert not report.is_final
    assert report.with_status("accepted").is_final
    assert ReportLink.from_dict(report.to_dict()) == report


def test_activity_entry_metadata_and_serialization() -> None:
    activity = ActivityEntry(
        "act-1", 4, " alice ", " state_transition ", " moved ", "req-1", (("a", "b"),)
    )
    assert activity.actor == "alice"
    assert activity.action == "state_transition"
    assert activity.metadata_value("a") == "b"
    assert activity.metadata_value("missing") == ""
    assert "T000004" in activity.label
    updated = activity.with_metadata("a", "c").with_metadata("d", "e")
    assert updated.metadata_value("a") == "c"
    assert updated.metadata_value("d") == "e"
    assert ActivityEntry.from_dict(activity.to_dict()) == activity


def test_state_transition_serialization() -> None:
    transition = StateTransition(
        "tr-1",
        "eng-1",
        EngagementState.DRAFT,
        EngagementState.ACTIVE,
        5,
        "alice",
        "scope signed",
        True,
        "req-5",
    )
    assert transition.label == "draft => active"
    assert transition.is_forced
    assert StateTransition.from_dict(transition.to_dict()) == transition
    plain = StateTransition("tr-2", "eng-1", EngagementState.DRAFT, EngagementState.ACTIVE, 6)
    assert plain.label == "draft -> active"
    assert plain.actor == "system"


def test_validation_issue_normalization() -> None:
    issue = ValidationIssue(" BAD CODE ", " id ", " message ", "nonsense", 4)
    assert issue.code == "bad_code"
    assert issue.severity == "error"
    assert issue.is_error
    assert not issue.is_warning
    assert issue.label == "error: id bad_code"
    warning = ValidationIssue("x", "y", "z", ISSUE_WARNING)
    assert warning.is_warning
    assert ValidationIssue.from_dict(issue.to_dict()) == issue


@pytest.fixture
def engagement() -> Engagement:
    return Engagement(
        id="eng-1",
        title="Assessment",
        kind=EngagementKind.PENTEST,
        state=EngagementState.ACTIVE,
        owner="Alice",
        tags=(" web ", "Web", "api"),
        created_tick=1,
        updated_tick=9,
        stakeholders=(Stakeholder("sh-1", "Alice", "lead"),),
        scope=(ScopeEntry("sc-1", ScopeKind.DOMAIN, "example.com"),),
        objectives=(
            Objective("obj-1", "Recon", status=ObjectiveStatus.DONE, completed_tick=4),
            Objective("obj-2", "Scan", priority=Priority.HIGH),
        ),
        milestones=(Milestone("ms-1", "Report", due_tick=12),),
        findings=(FindingRef("f-1", "XSS", Priority.CRITICAL, "obj-2"),),
        evidence=(EvidenceRef("ev-1", "log", "a.txt"),),
        reports=(ReportLink("r-1", "Draft", "r.md", status="final"),),
    )


def test_engagement_normalizes_collections(engagement: Engagement) -> None:
    assert engagement.owner == "alice"
    assert engagement.tags == ("web", "api")
    assert engagement.updated_tick == 9
    assert engagement.revision == 1
    assert engagement.scope_count == 1
    assert engagement.objective_count == 2


def test_engagement_lookup_helpers(engagement: Engagement) -> None:
    assert engagement.objective_by_id("obj-1") is not None
    assert engagement.objective_by_id("missing") is None
    assert engagement.scope_by_id("sc-1") is not None
    assert engagement.milestone_by_id("ms-1") is not None
    assert engagement.finding_by_id("f-1") is not None
    assert engagement.has_tag(" web ")
    assert not engagement.has_tag("absent")
    assert engagement.metadata_value("none") == ""


def test_engagement_derived_properties(engagement: Engagement) -> None:
    assert engagement.done_objectives == (engagement.objectives[0],)
    assert engagement.open_objectives == (engagement.objectives[1],)
    assert engagement.high_severity_findings == (engagement.findings[0],)
    assert engagement.latest_activity is None
    assert engagement.age_ticks == 8
    assert engagement.progress_ratio == 0.5
    assert engagement.risk_score > 0
    assert not engagement.is_archived


def test_engagement_copy_helpers_preserve_children(engagement: Engagement) -> None:
    stated = engagement.with_state(EngagementState.CLOSED)
    assert stated.state is EngagementState.CLOSED
    assert stated.scope == engagement.scope
    renamed = engagement.with_fields(title="Renamed", tags=("new",))
    assert renamed.title == "Renamed"
    assert renamed.tags == ("new",)
    extra = engagement.with_collections(
        metadata={"key": "value"}, scope=(*engagement.scope, ScopeEntry("sc-2", "host", "h1"))
    )
    assert extra.metadata_value("key") == "value"
    assert extra.scope_count == 2


def test_engagement_with_committed_adds_activity(engagement: Engagement) -> None:
    activity = ActivityEntry("act-1", 10, "alice", "note", "detail")
    transition = StateTransition(
        "tr-1", "eng-1", EngagementState.ACTIVE, EngagementState.CLOSED, 10
    )
    audit = ActivityEntry("act-2", 10, "alice", "guard_override", "forced")
    updated = engagement.with_committed(10, activity, transition, (audit,))
    assert updated.updated_tick == 10
    assert updated.revision == 2
    assert len(updated.activity) == 2
    assert len(updated.transitions) == 1


def test_engagement_serialization_round_trip(engagement: Engagement) -> None:
    decoded = Engagement.from_dict(engagement.to_dict())
    assert decoded == engagement
    assert decoded.objectives[0].status is ObjectiveStatus.DONE
    assert decoded.findings[0].severity is Priority.CRITICAL


def test_digest_from_engagement(engagement: Engagement) -> None:
    digest = EngagementDigest.from_engagement(engagement)
    assert digest.engagement_id == "eng-1"
    assert digest.objectives_done == 1
    assert digest.objectives_blocked == 0
    assert digest.progress_percent == 50
    assert digest.high_severity_count == 1
    assert digest.last_tick == 9
    assert not digest.is_stale
    assert digest.state_label == "Active"
    assert digest.kind_label == "Penetration test"


def test_digest_flags_and_serialization(engagement: Engagement) -> None:
    digest = EngagementDigest.from_engagement(engagement, generated_tick=2)
    assert digest.is_stale
    assert not digest.has_blockers
    assert EngagementDigest.from_dict(digest.to_dict()) == digest
    empty = EngagementDigest("x", EngagementState.DRAFT, EngagementKind.CTF)
    assert empty.objective_count == 0
    assert empty.state is EngagementState.DRAFT


def test_query_default_and_matching(engagement: Engagement) -> None:
    query = default_query()
    assert query.limit == 50
    assert not query.has_filters
    assert query.matches(engagement)
    assert query.page == 0
    assert EngagementQuery(states=(EngagementState.ACTIVE,)).matches(engagement)
    assert not EngagementQuery(states=(EngagementState.DRAFT,)).matches(engagement)
    assert EngagementQuery(tags=("web", "api"), require_all_tags=True).matches(engagement)
    assert not EngagementQuery(tags=("web", "missing"), require_all_tags=True).matches(engagement)
    assert EngagementQuery(tags=("missing", "web")).matches(engagement)
    assert EngagementQuery(search="assessment").matches(engagement)
    assert not EngagementQuery(search="unknown").matches(engagement)
    assert EngagementQuery(min_tick=9, max_tick=9).matches(engagement)
    assert not EngagementQuery(max_tick=8).matches(engagement)
    assert not EngagementQuery(include_archived=False).matches(
        engagement.with_state(EngagementState.ARCHIVED)
    )


def test_query_copy_helpers_and_serialization() -> None:
    query = EngagementQuery(sort_by="title", descending=False, limit=10, offset=0)
    paged = query.with_page(3)
    assert paged.offset == 20
    assert paged.limit == 10
    assert paged.page == 2
    sorted_query = query.with_sort("risk")
    assert sorted_query.sort_by == "risk"
    assert not sorted_query.descending
    assert EngagementQuery.from_dict(query.to_dict()) == query
    capped = EngagementQuery(limit=10_000, offset=-5)
    assert capped.limit == 250
    assert capped.offset == 0


def test_snapshot_checksum_and_metrics(engagement: Engagement) -> None:
    digest = EngagementDigest.from_engagement(engagement)
    snapshot = EngagementSnapshot(engagement, digest, 11, "req-1", {"source": "test"})
    assert snapshot.verify()
    assert snapshot.engagement_id == "eng-1"
    assert snapshot.checksum == snapshot.compute_checksum()
    assert snapshot.with_metric("actor", "alice").metrics_value("actor") == "alice"
    assert EngagementSnapshot.from_dict(snapshot.to_dict()).verify()
    tampered = EngagementSnapshot(
        engagement.with_fields(title="Tampered"), digest, 11, "req-1", checksum=snapshot.checksum
    )
    assert not tampered.verify()


def test_empty_engagement_round_trip() -> None:
    engagement = Engagement("eng-empty", "Empty")
    decoded = Engagement.from_dict(engagement.to_dict())
    assert decoded == engagement
    assert decoded.progress_ratio == 0.0
    assert decoded.risk_score == 0
