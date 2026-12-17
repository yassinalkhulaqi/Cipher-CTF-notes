"""Tests for the playbook orchestrator service facade."""

from __future__ import annotations

import pytest

from redscribe.v6.playbooks import (
    PlaybookService,
    PlaybookServiceError,
    PlaybookStore,
    PlaybookValidationError,
    Schedule,
    create_service,
    describe_issues,
    describe_plan,
    issues_of,
)

from .helpers import diamond_playbook, make_playbook, make_step, variable_playbook


def service_with_diamond() -> PlaybookService:
    """Build a service holding one valid diamond playbook."""
    service = PlaybookService()
    service.register(diamond_playbook())
    return service


class TestRegistration:
    def test_register_document(self) -> None:
        service = PlaybookService()
        revision = service.register(diamond_playbook())
        assert revision.version == 1
        assert len(service) == 1
        assert service.get("triage") == diamond_playbook()
        assert service.require("triage") == diamond_playbook()
        assert service.list() == (diamond_playbook(),)

    def test_register_mapping(self) -> None:
        service = PlaybookService()
        service.register(diamond_playbook().as_dict())
        assert service.get("triage") is not None

    def test_register_invalid_document(self) -> None:
        service = PlaybookService()
        with pytest.raises(PlaybookValidationError) as caught:
            service.register(make_playbook(()))
        assert caught.value.report.has_errors

    def test_register_invalid_payload(self) -> None:
        service = PlaybookService()
        with pytest.raises(PlaybookValidationError):
            service.register({"id": "x", "title": "X", "steps": [{"id": "bad id"}]})

    def test_register_rejects_other_types(self) -> None:
        with pytest.raises(PlaybookServiceError):
            PlaybookService().register("nope")  # type: ignore[arg-type]

    def test_second_register_bumps_revision(self) -> None:
        service = service_with_diamond()
        revision = service.register(diamond_playbook(), label="again")
        assert revision.version == 2
        assert revision.label == "again"
        assert len(service.versions("triage")) == 2

    def test_search_and_delete(self) -> None:
        service = service_with_diamond()
        assert service.search("triage") == (diamond_playbook(),)
        assert service.search("nothing-matches") == ()
        assert service.delete("triage")
        assert not service.delete("triage")
        assert service.get("triage") is None
        with pytest.raises(KeyError):
            service.require("triage")


class TestPlanning:
    def test_plan(self) -> None:
        service = service_with_diamond()
        plan = service.plan("triage")
        assert plan.order == ("root", "left", "right", "sink")
        assert plan.depth == 3
        summary = service.plan_summary("triage")
        assert summary.steps == 4
        assert summary.edges == 4
        assert summary.width == 2
        assert summary.estimated_ticks == 11
        assert summary.as_dict()["levels"] == [["root"], ["left", "right"], ["sink"]]

    def test_plan_of_invalid_registered_playbook(self) -> None:
        store = PlaybookStore()
        store.put(make_playbook((make_step("a", depends_on=("ghost",)),)))
        service = PlaybookService(store)
        with pytest.raises(PlaybookValidationError):
            service.plan("triage")

    def test_graph(self) -> None:
        graph = service_with_diamond().graph("triage")
        assert graph.edge_count == 4
        assert graph.levels()[1] == ("left", "right")

    def test_describe_plan(self) -> None:
        plan = service_with_diamond().plan("triage")
        line = describe_plan(plan)
        assert "triage: 4 steps" in line
        assert "depth 3" in line
        assert "~11 ticks" in line

    def test_validate(self) -> None:
        service = service_with_diamond()
        assert service.validate("triage").ok
        with pytest.raises(KeyError):
            service.validate("ghost")


class TestRuns:
    def test_preview_does_not_record(self) -> None:
        service = service_with_diamond()
        result = service.preview("triage")
        assert result.trace.run_id == "run-000001"
        assert service.store.run_count == 0

    def test_dry_run_records(self) -> None:
        service = service_with_diamond()
        record = service.dry_run("triage")
        assert record.run_id == "run-000001"
        assert record.sequence == 1
        assert service.store.run_count == 1
        second = service.dry_run("triage", {"mode": "deep"})
        assert second.run_id == "run-000002"
        assert second.variables["mode"] == "deep"

    def test_runs_limits(self) -> None:
        service = service_with_diamond()
        service.dry_run("triage")
        service.dry_run("triage")
        assert len(service.runs()) == 2
        assert service.runs(limit=1)[0].run_id == "run-000002"
        with pytest.raises(PlaybookServiceError):
            service.runs(limit=0)
        assert service.recent_runs()[0].run_id == "run-000002"

    def test_run_accessors(self) -> None:
        service = service_with_diamond()
        service.dry_run("triage")
        assert service.run("run-000001") is not None
        assert service.run("run-999999") is None
        with pytest.raises(KeyError):
            service.require_run("run-999999")
        trace = service.trace("run-000001")
        assert trace.playbook_id == "triage"

    def test_rollback_plan(self) -> None:
        service = service_with_diamond()
        service.dry_run("triage")
        plan = service.rollback_plan("run-000001")
        assert plan.step_ids() == ("sink", "right", "left", "root")

    def test_runs_are_filtered_by_playbook(self) -> None:
        service = service_with_diamond()
        service.register(make_playbook((make_step("solo"),), playbook_id="other"))
        service.dry_run("triage")
        service.dry_run("other")
        assert len(service.runs("triage")) == 1
        assert len(service.runs("other")) == 1

    def test_invalid_playbook_cannot_run(self) -> None:
        store = PlaybookStore()
        store.put(make_playbook((make_step("a", depends_on=("ghost",)),)))
        service = PlaybookService(store)
        with pytest.raises(PlaybookValidationError):
            service.dry_run("triage")
        with pytest.raises(PlaybookValidationError):
            service.preview("triage")


class TestSchedules:
    def test_schedule_lifecycle(self) -> None:
        service = service_with_diamond()
        schedule = service.schedule("hourly", "triage", 5)
        assert schedule.next_tick == 0
        assert service.schedules() == (schedule,)
        assert service.schedules("triage") == (schedule,)
        assert service.due_schedules(0) == (schedule,)
        assert service.due_schedules(-1) == ()

    def test_tick_runs_due_schedules(self) -> None:
        service = service_with_diamond()
        service.schedule("hourly", "triage", 5, start_tick=10)
        assert service.tick(5) == ()
        records = service.tick(10)
        assert len(records) == 1
        assert records[0].run_id == "run-000001"
        assert service.schedules()[0].next_tick == 15
        assert service.tick(12) == ()
        assert len(service.tick(15)) == 1

    def test_tick_skips_deleted_playbooks(self) -> None:
        service = service_with_diamond()
        service.schedule("hourly", "triage", 5)
        service.delete("triage")
        assert service.tick(0) == ()

    def test_invalid_schedule(self) -> None:
        service = service_with_diamond()
        with pytest.raises(PlaybookValidationError):
            service.schedule("bad id!", "triage", 5)
        with pytest.raises(PlaybookValidationError):
            service.schedule("hourly", "triage", 0)
        with pytest.raises(KeyError):
            service.schedule("hourly", "ghost", 5)

    def test_advance_schedules(self) -> None:
        service = service_with_diamond()
        service.schedule("hourly", "triage", 4, start_tick=0)
        advanced = service.advance_schedules(9)
        assert advanced[0].next_tick == 12


class TestHealthAndSnapshot:
    def test_health_report(self) -> None:
        service = service_with_diamond()
        report = service.health_report()
        assert report["status"] == "ok"
        counters = report["counters"]
        assert isinstance(counters, dict)
        assert counters["playbooks"] == 1
        assert report["playbooks"] == ["triage"]

    def test_health_degrades_with_dangling_schedule(self) -> None:
        service = service_with_diamond()
        service.schedule("hourly", "triage", 5)
        service.delete("triage")
        assert service.health_report()["status"] == "degraded"

    def test_snapshot_round_trip(self) -> None:
        service = service_with_diamond()
        service.dry_run("triage")
        snapshot = service.snapshot()
        restored = PlaybookService()
        restored.restore(snapshot)
        assert restored.get("triage") is not None
        assert restored.runs()[0].run_id == "run-000001"

    def test_snapshot_is_deterministic(self) -> None:
        service = service_with_diamond()
        assert service.snapshot() == service.snapshot()


class TestValidationHelpers:
    def test_validate_all(self) -> None:
        service = service_with_diamond()
        report = service.validate_all()
        assert not report.has_errors

    def test_validate_all_reports_bad_documents(self) -> None:
        store = PlaybookStore()
        store.put(make_playbook((make_step("a", depends_on=("ghost",)),)))
        service = PlaybookService(store)
        report = service.validate_all()
        assert report.has_errors

    def test_create_service(self) -> None:
        service = create_service()
        assert len(service) == 0
        service.register(variable_playbook())
        assert service.get("triage") is not None

    def test_issue_helpers(self) -> None:
        report = service_with_diamond().validate_all()
        assert issues_of(report) == report.issues
        assert describe_issues(report.issues) == ""

    def test_store_is_shared(self) -> None:
        store = PlaybookStore()
        service = PlaybookService(store)
        service.register(diamond_playbook())
        assert store.get("triage") is not None

    def test_schedule_model_is_exported(self) -> None:
        schedule = Schedule(id="a", playbook_id="triage", interval_ticks=1)
        assert schedule.due(0)
