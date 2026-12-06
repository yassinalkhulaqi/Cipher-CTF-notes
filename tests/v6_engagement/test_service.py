"""Tests for engagement service orchestration and audit metadata."""

from __future__ import annotations

import pytest

from redscribe.v6.engagement.repository import EngagementRepository
from redscribe.v6.engagement.service import EngagementService
from redscribe.v6.engagement.state import StateMachine
from redscribe.v6.engagement.types import (
    Engagement,
    EngagementState,
    MilestoneState,
    ObjectiveStatus,
    Priority,
)
from redscribe.v6.engagement.validation import EngagementValidationError


@pytest.fixture
def service() -> EngagementService:
    return EngagementService()


@pytest.fixture
def engagement(service: EngagementService):
    created = service.create(
        "pentest", "ACME Web", owner="alice", description="prod", engagement_id="eng-acme"
    )
    return created


def seed_scope(service: EngagementService, engagement_id: str) -> None:
    service.add_scope(engagement_id, "sc-web", "domain", "example.com")
    service.add_scope(engagement_id, "sc-ip", "ip_range", "10.0.0.0/24")


def seed_objectives(service: EngagementService, engagement_id: str) -> None:
    service.add_objective(engagement_id, "obj-one", "Recon", priority="high")
    service.add_objective(engagement_id, "obj-two", "Scanning", depends_on=("obj-one",))


def test_service_defaults_and_monotonic_ticks(service: EngagementService) -> None:
    assert service.tick == 0
    assert service.sequence == 0
    assert service.request_count == 0
    first = service.next_tick()
    second = service.next_tick()
    assert second == first + 1
    request = service.next_request_id("custom_action")
    assert request.startswith("req-")
    assert request.endswith("custom_action")
    assert service.next_id("thing") == "thing-000001"


def test_service_initializes_from_repository_latest_tick() -> None:
    repo = EngagementRepository.from_engagements(
        [Engagement("eng-old", "Old", created_tick=1, updated_tick=40)]
    )
    service = EngagementService(repository=repo)
    assert service.tick == 40
    assert service.next_tick() == 41


def test_create_engagement(engagement, service: EngagementService) -> None:
    assert engagement.id == "eng-acme"
    assert engagement.title == "ACME Web"
    assert engagement.owner == "alice"
    assert engagement.description == "prod"
    assert engagement.state is EngagementState.DRAFT
    assert engagement.revision == 1
    assert engagement.updated_tick == 1
    assert engagement.activity[0].action == "engagement_created"
    assert len(service.list_all()) == 1
    assert service.get("eng-acme") == engagement


def test_create_rejects_duplicate_and_bad_ids(service: EngagementService) -> None:
    service.create("ctf", "First", engagement_id="eng-first")
    with pytest.raises(EngagementValidationError, match="already exists") as excinfo:
        service.create("ctf", "Second", engagement_id="eng-first")
    assert excinfo.value.report.has_code("id_duplicate")


def test_create_rejects_empty_title(service: EngagementService) -> None:
    with pytest.raises(EngagementValidationError, match="title") as excinfo:
        service.create("ctf", "  ", engagement_id="eng-bad")
    assert excinfo.value.report.has_code("title_missing")


def test_relaxed_validation_allows_errors(service: EngagementService) -> None:
    relaxed = EngagementService(strict_validation=False)
    created = relaxed.create("ctf", "", engagement_id="eng-loose")
    assert created.title == ""


def test_update_and_descriptive_helpers(engagement, service: EngagementService) -> None:
    updated = service.update(engagement.id, "alice", title="Renamed", reason="client rename")
    assert updated.title == "Renamed"
    assert updated.activity[-1].action == "engagement_updated"
    assert service.rename(updated.id, "Second").title == "Second"
    assert service.set_description(updated.id, "new desc").description == "new desc"
    assert service.set_owner(updated.id, "bob").owner == "bob"
    assert service.set_kind(updated.id, "bug_bounty").kind.value == "bug_bounty"


def test_tag_and_metadata_operations(engagement, service: EngagementService) -> None:
    tagged = service.add_tag(engagement.id, " Web App ")
    assert tagged.tags == ("web_app",)
    untagged = service.remove_tag(tagged.id, "web_app")
    assert untagged.tags == ()
    with_meta = service.set_metadata(untagged.id, "client", "ACME")
    assert with_meta.metadata_value("client") == "ACME"
    assert service.find(engagement.id) is not None
    assert service.find("missing") is None


def test_stakeholder_operations(engagement, service: EngagementService) -> None:
    with_stakeholder = service.add_stakeholder(
        engagement.id, "sh-lead", "Alice", "lead", "alice@example.com", True
    )
    assert len(with_stakeholder.stakeholders) == 1
    assert with_stakeholder.stakeholders[0].primary
    replaced = service.add_stakeholder(engagement.id, "sh-lead", "Alice Two", "manager")
    assert len(replaced.stakeholders) == 1
    assert replaced.stakeholders[0].name == "Alice Two"
    removed = service.remove_stakeholder(engagement.id, "sh-lead")
    assert removed.stakeholders == ()


def test_stakeholder_validation(service: EngagementService, engagement) -> None:
    with pytest.raises(EngagementValidationError, match="email") as excinfo:
        service.add_stakeholder(engagement.id, "sh-bad", "Bob", email="not-an-email")
    assert excinfo.value.report.has_code("stakeholder_email_invalid")


def test_scope_lifecycle(engagement, service: EngagementService) -> None:
    seed_scope(service, engagement.id)
    registry = service.scope_registry(engagement.id)
    assert registry.count == 2
    assert service.scope_match(engagement.id, "api.example.com").matched
    assert service.scope_match(engagement.id, "192.168.0.1").matched is False
    assert service.scope_report(engagement.id)["entries"] == "2"
    removed = service.remove_scope(engagement.id, "sc-ip")
    assert len(removed.scope) == 1


def test_scope_validation_and_duplicates(engagement, service: EngagementService) -> None:
    with pytest.raises(EngagementValidationError, match="IPv4") as excinfo:
        service.add_scope(engagement.id, "sc-bad", "ip_range", "999.1.1.1")
    assert excinfo.value.report.has_code("scope_invalid_ipv4")
    service.add_scope(engagement.id, "sc-web", "domain", "example.com")
    with pytest.raises(EngagementValidationError, match="already exists") as excinfo:
        service.add_scope(engagement.id, "sc-web", "domain", "example.com")
    assert excinfo.value.report.has_code("scope_id_duplicate")


def test_objective_lifecycle(engagement, service: EngagementService) -> None:
    seed_objectives(service, engagement.id)
    store = service.objective_store(engagement.id)
    assert store.count == 2
    assert "obj-one" in service.objective_ready(engagement.id).ready_ids
    assert service.objective_progress(engagement.id).total == 2
    assert service.objective_critical_path(engagement.id).depth == 2
    completed = service.complete_objective(engagement.id, "obj-one", "alice")
    assert "obj-two" in service.objective_ready(engagement.id).ready_ids
    assert completed.objectives[0].status is ObjectiveStatus.DONE
    blocked = service.block_objective(engagement.id, "obj-two", "waiting on token")
    assert blocked.objectives[1].status is ObjectiveStatus.BLOCKED
    assert service.objective(engagement.id, "obj-two").blocked_reason == "waiting on token"
    unblocked = service.unblock_objective(engagement.id, "obj-two")
    assert unblocked.objectives[1].status is ObjectiveStatus.ACTIVE
    activated = service.activate_objective(engagement.id, "obj-two")
    assert activated.objectives[1].status is ObjectiveStatus.ACTIVE
    skipped = service.skip_objective(engagement.id, "obj-two", "out of scope")
    assert skipped.objectives[1].status is ObjectiveStatus.SKIPPED


def test_objective_dependency_cycle_rejected(engagement, service: EngagementService) -> None:
    seed_objectives(service, engagement.id)
    with pytest.raises(EngagementValidationError, match="cycle") as excinfo:
        service.add_dependency(engagement.id, "obj-one", "obj-two")
    assert excinfo.value.report.has_code("dependency_cycle")
    removed = service.remove_dependency(engagement.id, "obj-two", "obj-one")
    assert removed.objectives[1].depends_on == ()


def test_objective_validation_and_removal(engagement, service: EngagementService) -> None:
    with pytest.raises(EngagementValidationError, match="prerequisite") as excinfo:
        service.add_objective(engagement.id, "obj-bad", "Bad", depends_on=("missing",))
    assert excinfo.value.report.has_code("dependency_unknown")
    service.add_objective(engagement.id, "obj-temp", "Temp")
    updated = service.update_objective(engagement.id, "obj-temp", title="Changed")
    assert updated.objectives[-1].title == "Changed"
    removed = service.remove_objective(engagement.id, "obj-temp")
    assert len(removed.objectives) == 0
    with pytest.raises(EngagementValidationError, match="does not exist") as excinfo:
        service.remove_objective(engagement.id, "obj-temp")
    assert excinfo.value.report.has_code("objective_unknown")
    with pytest.raises(EngagementValidationError, match="reason") as excinfo:
        service.block_objective(engagement.id, "obj-temp", "  ")
    assert excinfo.value.report.has_code("block_reason_missing")


def test_objective_update_due_tick(engagement, service: EngagementService) -> None:
    service.add_objective(engagement.id, "obj-date", "Dated")
    updated = service.update_objective(engagement.id, "obj-date", due_tick=25)
    assert updated.objectives[0].due_tick == 25
    cleared = service.update_objective(engagement.id, "obj-date", clear_due=True)
    assert cleared.objectives[0].due_tick is None


def test_milestone_lifecycle(engagement, service: EngagementService) -> None:
    service.add_milestone(engagement.id, "ms-kick", "Kickoff", 10, owner="alice")
    service.add_milestone(engagement.id, "ms-report", "Report", 30)
    assert service.milestone_tracker(engagement.id).count == 2
    assert service.milestone(engagement.id, "ms-kick").title == "Kickoff"
    completed = service.complete_milestone(engagement.id, "ms-kick")
    assert completed.milestones[0].state is MilestoneState.COMPLETE
    deferred = service.defer_milestone(engagement.id, "ms-report", 50)
    assert deferred.milestones[1].due_tick == 50
    reopened = service.reopen_milestone(engagement.id, "ms-kick", 60)
    assert reopened.milestones[0].state is MilestoneState.UPCOMING
    removed = service.remove_milestone(engagement.id, "ms-report")
    assert len(removed.milestones) == 1


def test_milestone_clock_and_refresh(engagement, service: EngagementService) -> None:
    service.add_milestone(engagement.id, "ms-kick", "Kickoff", 5)
    advanced = service.advance_milestone_clock(engagement.id, 40)
    assert advanced.milestones[0].state is MilestoneState.MISSED
    assert advanced.updated_tick >= 40
    refreshed = service.refresh_milestones(engagement.id)
    assert refreshed.milestones[0].state is MilestoneState.MISSED


def test_milestone_validation(engagement, service: EngagementService) -> None:
    service.add_milestone(engagement.id, "ms-one", "One", 10)
    with pytest.raises(EngagementValidationError, match="already exists") as excinfo:
        service.add_milestone(engagement.id, "ms-one", "Two", 12)
    assert excinfo.value.report.has_code("milestone_duplicate_id")
    with pytest.raises(EngagementValidationError, match="negative") as excinfo:
        service.add_milestone(engagement.id, "ms-neg", "Neg", -1)
    assert excinfo.value.report.has_code("milestone_due_negative")
    with pytest.raises(EngagementValidationError, match="does not exist") as excinfo:
        service.remove_milestone(engagement.id, "ms-missing")
    assert excinfo.value.report.has_code("milestone_unknown")


def test_finding_evidence_and_report_links(engagement, service: EngagementService) -> None:
    seed_objectives(service, engagement.id)
    with_finding = service.link_finding(
        engagement.id, "f-xss", "Stored XSS", Priority.CRITICAL, "obj-one", "note"
    )
    assert len(with_finding.findings) == 1
    assert with_finding.findings[0].objective_id == "obj-one"
    assert service.findings_for(engagement.id, "obj-one") == with_finding.findings
    with_evidence = service.link_evidence(
        engagement.id,
        "ev-shot",
        "screenshot",
        "evidence/shot.png",
        "a" * 64,
        "obj-one",
        size_bytes=128,
    )
    assert with_evidence.evidence[0].has_hash
    assert service.evidence_for(engagement.id, "obj-one") == with_evidence.evidence
    assert with_evidence.objectives[0].evidence == ("ev-shot",)
    with_report = service.link_report(engagement.id, "r-final", "Report", "report.md")
    assert not with_report.reports[0].is_final
    finalized = service.finalize_report(engagement.id, "r-final")
    assert finalized.reports[0].is_final
    assert service.reports_for(engagement.id) == finalized.reports


def test_link_validation(engagement, service: EngagementService) -> None:
    with pytest.raises(EngagementValidationError, match="unknown objective") as excinfo:
        service.link_finding(engagement.id, "f-bad", "Bug", objective_id="obj-missing")
    assert excinfo.value.report.has_code("finding_objective_unknown")
    with pytest.raises(EngagementValidationError, match="checksum") as excinfo:
        service.link_evidence(engagement.id, "ev-bad", "log", "log.txt", "abc")
    assert excinfo.value.report.has_code("evidence_bad_checksum")


def test_practical_full_lifecycle(service: EngagementService) -> None:
    engagement = service.create("pentest", "Full test", owner="alice", engagement_id="eng-full")
    seed_scope(service, engagement.id)
    seed_objectives(service, engagement.id)
    service.link_finding(engagement.id, "f-sql", "SQL injection", Priority.CRITICAL, "obj-one")
    active = service.transition(engagement.id, "active", "alice", "scope signed")
    assert active.engagement.state is EngagementState.ACTIVE
    service.complete_objective(engagement.id, "obj-one")
    service.complete_objective(engagement.id, "obj-two")
    service.link_report(engagement.id, "r-one", "Report", "r.md")
    service.finalize_report(engagement.id, "r-one")
    reporting = service.transition(engagement.id, "reporting", "alice", "findings ready")
    assert reporting.engagement.state is EngagementState.REPORTING
    closed = service.transition(engagement.id, "closed", "alice", "report accepted")
    assert closed.engagement.state is EngagementState.CLOSED
    archived = service.transition(engagement.id, "archived", "bob", "retention")
    assert archived.engagement.is_archived
    assert len(archived.engagement.transitions) == 4
    assert len(service.audit_trail(engagement.id)) == 4


def test_transition_forcing_and_validation(service: EngagementService, engagement) -> None:
    with pytest.raises(EngagementValidationError, match="guard") as excinfo:
        service.transition(engagement.id, "active", "alice", "go")
    assert excinfo.value.report.has_code("transition_denied")
    with pytest.raises(EngagementValidationError, match="reason") as excinfo:
        service.force_transition(engagement.id, "active", "  ")
    assert excinfo.value.report.has_code("force_reason_missing")
    forced = service.force_transition(engagement.id, "active", "emergency")
    assert forced.forced
    assert len(forced.audit) == 2
    assert len(service.audit_trail(engagement.id)) == 3


def test_activity_digest_snapshot_health(engagement, service: EngagementService) -> None:
    seed_objectives(service, engagement.id)
    activity = service.activity(engagement.id, "note", "manual note", "alice", {"k": "v"})
    assert activity.activity[-1].metadata_value("k") == "v"
    digest = service.digest(engagement.id)
    assert digest.objective_count == 2
    snapshot = service.snapshot(engagement.id)
    assert snapshot.verify()
    assert snapshot.request_id.startswith("req-")
    assert snapshot.metrics
    health = service.health(engagement.id)
    assert health["state"] == "draft"
    assert health["risk_score"].isdigit()
    assert len(service.history(engagement.id)) == len(activity.activity)
    assert service.issues(engagement.id) == service.validation_report(engagement.id).issues


def test_reporting_guard_blocks_unlinked_findings(service: EngagementService, engagement) -> None:
    service.add_scope(engagement.id, "sc-web", "domain", "example.com")
    service.add_objective(engagement.id, "obj-one", "Recon")
    service.link_finding(engagement.id, "f-orphan", "Bug", objective_id="")
    forced = service.transition(engagement.id, "active", "alice", "go", True)
    assert forced.engagement.state is EngagementState.ACTIVE
    with pytest.raises(EngagementValidationError, match="every finding") as excinfo:
        service.transition(engagement.id, "reporting", "alice", "go")
    assert excinfo.value.report.has_code("transition_denied")


def test_delete_and_repository_interaction(service: EngagementService, engagement) -> None:
    assert service.delete(engagement.id)
    assert service.list_all() == ()
    assert service.find(engagement.id) is None
    restored = service.create("ctf", "New", engagement_id="eng-new")
    assert service.repository.contains("eng-new")
    assert service.get("eng-new") == restored


def test_service_summary(service: EngagementService, engagement) -> None:
    seed_scope(service, engagement.id)
    summary = service.summary()
    assert summary["engagements"] == "1"
    assert summary["requests"].isdigit()
    assert summary["service_tick"].startswith("T")


def test_service_uses_injected_machine() -> None:
    machine = StateMachine(strict_ticks=False)
    service = EngagementService(machine=machine)
    assert service.machine is machine
    created = service.create("ctf", "Custom", engagement_id="eng-custom")
    check = machine.can_transition(created, "active", "alice", "go", created.updated_tick)
    assert not check.allowed
    assert len(check.reasons) >= 2


def test_priority_coercion_in_service(engagement, service: EngagementService) -> None:
    updated = service.add_objective(engagement.id, "obj-crit", "Critical", priority="critical")
    assert updated.objectives[0].priority is Priority.CRITICAL
