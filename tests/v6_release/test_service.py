"""Tests for the release polish service facade."""

from __future__ import annotations

import pytest

from redscribe.v6.release.budgets import BudgetBaseline, Measurement
from redscribe.v6.release.flags import FlagDefinition
from redscribe.v6.release.notes import DEFAULT_NOTES, ReleaseEntry, ReleaseNotes, SectionNotes
from redscribe.v6.release.onboarding import Tour, TourStep
from redscribe.v6.release.service import (
    MAX_EVENTS,
    SNAPSHOT_VERSION,
    ReleaseError,
    ReleaseService,
    create_service,
    describe_service,
    explain_storage_error,
    issue_codes,
    service_signature,
)
from redscribe.v6.release.storage import StorageError
from redscribe.v6.release.surfaces import EmptyState, Illustration
from redscribe.v6.release.taxonomy import AppError
from redscribe.v6.release.types import ErrorDomain, ErrorSeverity, TourStatus


class TestDefaults:
    def test_initial_state(self) -> None:
        service = ReleaseService()
        assert service.revision == 0
        assert service.sequence == 0
        assert service.events() == ()
        assert len(service.catalog) == 22
        assert len(service.budgets) == 4
        assert len(service.tours) == 2
        assert len(service.notes) == 1
        assert len(service.flags) == 4
        assert len(service.empty) == 10
        assert len(service.skeletons) == 5
        assert len(service.store) == 0

    def test_create_service(self) -> None:
        assert isinstance(create_service(), ReleaseService)

    def test_signature_is_deterministic(self) -> None:
        assert service_signature(create_service()) == service_signature(create_service())
        changed = create_service()
        changed.define_flag(FlagDefinition(key="extra.flag"))
        assert service_signature(changed) != service_signature(create_service())

    def test_health_report(self) -> None:
        health = create_service().health_report()
        assert health["status"] == "ok"
        assert health["version"] == SNAPSHOT_VERSION
        counts = health["counts"]
        assert isinstance(counts, dict)
        assert counts["tours"] == 2
        assert health["budget_outcomes"] == {"pass": 0, "warn": 0, "fail": 0}
        assert "validation" in health

    def test_describe_service(self) -> None:
        description = describe_service(create_service())
        assert description.startswith("release ok")
        assert "tours=2" in description

    def test_validate_defaults(self) -> None:
        report = create_service().validate()
        assert report.ok, report.as_dict()


class TestEventsAndRevisions:
    def test_mutations_bump_revision(self) -> None:
        service = ReleaseService()
        service.define_flag(FlagDefinition(key="a.flag"))
        assert service.revision == 1
        assert service.sequence == 1
        event = service.events()[-1]
        assert event.topic == "flags.defined"
        assert event.fields["flag"] == "a.flag"
        assert event.revision == 1
        service.define_flag(FlagDefinition(key="b.flag"))
        assert [event.sequence for event in service.events()] == [1, 2]

    def test_event_log_is_bounded(self) -> None:
        service = ReleaseService()
        for index in range(MAX_EVENTS + 10):
            service.register_error(
                AppError(
                    code=f"release.custom{index}",
                    domain="release",
                    severity="info",
                    message="Custom",
                )
            )
        assert len(service.events()) == MAX_EVENTS
        assert service.events()[-1].sequence == MAX_EVENTS + 10

    def test_issue_codes(self) -> None:
        report = create_service().validate()
        assert issue_codes(report.issues) == ()


class TestErrorOperations:
    def test_lookup(self) -> None:
        service = ReleaseService()
        assert service.lookup_error("network.timeout") is not None
        assert service.lookup_error("nope.nope") is None
        assert service.require_error("network.timeout").domain is ErrorDomain.NETWORK

    def test_require_missing(self) -> None:
        with pytest.raises(ReleaseError) as caught:
            ReleaseService().require_error("nope.nope")
        assert caught.value.code == "storage.missing"
        assert caught.value.details["code"] == "nope.nope"

    def test_register(self) -> None:
        service = ReleaseService()
        error = AppError(
            code="release.custom_thing",
            domain="release",
            severity="warning",
            message="Custom",
            remediation="Do something.",
        )
        assert service.register_error(error) == error
        assert service.lookup_error("release.custom_thing") is not None
        with pytest.raises(ReleaseError) as caught:
            service.register_error(error)
        assert caught.value.code == "validation.duplicate_code"
        assert caught.value.as_dict()["details"]["code"] == "release.custom_thing"

    def test_explain_exception(self) -> None:
        explained = ReleaseService().explain_exception(TimeoutError("slow"))
        assert explained.code == "network.timeout"
        assert explained.domain is ErrorDomain.NETWORK
        assert explained.severity is ErrorSeverity.WARNING

    def test_errors_by_domain(self) -> None:
        service = ReleaseService()
        entries = service.errors_by_domain("flags")
        assert entries
        assert all(entry.domain is ErrorDomain.FLAGS for entry in entries)


class TestBudgetOperations:
    def test_measure_and_evaluate(self) -> None:
        service = ReleaseService()
        measurement = service.record_measurement("vault_read", 20, 4, label="cold")
        assert measurement.sequence == 1
        assert service.measurements() == (measurement,)
        assert service.latest_measurement("vault_read") == measurement
        evaluation = service.evaluate_budget("vault_read")
        assert evaluation.passed
        assert evaluation.outcome.value == "pass"
        assert service.budget_summary()["pass"] == 1

    def test_sequences_are_monotonic(self) -> None:
        service = ReleaseService()
        first = service.record_measurement("vault_read", 1, 0)
        second = service.record_measurement("vault_read", 2, 0)
        other = service.record_measurement("search_query", 3, 0)
        assert (first.sequence, second.sequence, other.sequence) == (1, 2, 3)
        assert service.latest_measurement("vault_read") == second
        assert len(service.measurements("vault_read")) == 2
        assert len(service.measurements()) == 3

    def test_measure_unknown_budget(self) -> None:
        with pytest.raises(KeyError):
            ReleaseService().record_measurement("nope", 1, 0)

    def test_evaluate_without_measurement(self) -> None:
        with pytest.raises(ReleaseError) as caught:
            ReleaseService().evaluate_budget("vault_read")
        assert caught.value.code == "storage.missing"

    def test_add_budget(self) -> None:
        service = ReleaseService()
        budget = service.budgets.require("vault_read").with_limits(max_ticks=5, max_allocations=1)
        service.budgets.unregister("vault_read")
        added = service.add_budget(budget)
        assert added.max_ticks == 5
        assert service.budget("vault_read") is added
        assert service.budget("nope") is None

    def test_baseline_and_compare(self) -> None:
        service = ReleaseService()
        service.record_measurement("vault_read", 10, 2)
        baseline = service.baseline(label="test")
        assert isinstance(baseline, BudgetBaseline)
        assert baseline.get("vault_read") == (10, 2)
        assert baseline.label == "test"
        report = service.compare_against(baseline)
        assert report.ok
        service.record_measurement("vault_read", 40, 8)
        assert not service.compare_against(baseline).ok

    def test_evaluate_all(self) -> None:
        service = ReleaseService()
        service.record_measurement("vault_read", 1, 0)
        service.record_measurement("search_query", 1, 0)
        assert len(service.evaluate_all()) == 2

    def test_measurement_payload_round_trip(self) -> None:
        measurement = Measurement(budget="vault_read", ticks=1, allocations=2, sequence=3)
        assert Measurement.from_dict(measurement.as_dict()) == measurement


class TestTourOperations:
    def test_start_and_complete(self) -> None:
        service = ReleaseService()
        progress = service.start_tour("first-run")
        assert progress.tour_id == "first-run"
        assert service.start_tour("first-run") == progress
        assert service.tour_status("first-run") is TourStatus.NOT_STARTED
        assert service.next_step("first-run") == "welcome"
        updated = service.complete_step("first-run", "welcome")
        assert updated.completed == ("welcome",)
        assert service.tour_status("first-run") is TourStatus.IN_PROGRESS
        assert service.next_step("first-run") == "notes"

    def test_interaction_gate(self) -> None:
        service = ReleaseService()
        service.start_tour("first-run")
        with pytest.raises(ReleaseError) as caught:
            service.complete_step("first-run", "vault")
        assert caught.value.code == "onboarding.invalid_tour"
        done = service.complete_step("first-run", "vault", interacted=True)
        assert "vault" in done.completed

    def test_unknown_step(self) -> None:
        service = ReleaseService()
        with pytest.raises(ReleaseError) as caught:
            service.complete_step("first-run", "nope")
        assert caught.value.code == "onboarding.step_missing"

    def test_unknown_tour(self) -> None:
        with pytest.raises(ReleaseError) as caught:
            ReleaseService().start_tour("nope")
        assert caught.value.code == "storage.missing"

    def test_skip_resume_reset(self) -> None:
        service = ReleaseService()
        assert service.skip_tour("first-run").skipped
        assert service.tour_status("first-run") is TourStatus.SKIPPED
        assert not service.resume_tour("first-run").skipped
        assert service.reset_tour("first-run").completed == ()

    def test_complete_to_end(self) -> None:
        service = ReleaseService()
        tour = service.require_tour("first-run")
        for step in tour.steps:
            service.complete_step("first-run", step.id, interacted=True)
        assert service.tour_status("first-run") is TourStatus.COMPLETED
        assert service.next_step("first-run") == ""

    def test_summaries(self) -> None:
        service = ReleaseService()
        service.complete_step("first-run", "welcome")
        summaries = service.tour_summaries()
        assert [summary.id for summary in summaries] == ["first-run", "power-user"]
        assert summaries[0].status is TourStatus.IN_PROGRESS
        assert summaries[1].status is TourStatus.NOT_STARTED

    def test_put_tour(self) -> None:
        service = ReleaseService()
        tour = Tour(
            id="custom",
            title="Custom",
            steps=(TourStep(id="one", anchor="#one", title="One", body="Body"),),
        )
        assert service.put_tour(tour) == tour
        assert service.tour("custom") is tour
        assert service.tour("nope") is None
        assert service.tour_ids() == ("custom", "first-run", "power-user")

    def test_put_invalid_tour(self) -> None:
        service = ReleaseService()
        tour = Tour(
            id="custom",
            title="Custom",
            steps=(TourStep(id="one", anchor="#one", title="One", body="Body", optional=True),),
        )
        with pytest.raises(ReleaseError) as caught:
            service.put_tour(tour)
        assert caught.value.code == "onboarding.invalid_tour"
        assert caught.value.details["issues"][0]["code"] == "release.tour.no_required_steps"


class TestSurfaceOperations:
    def test_put_empty_state(self) -> None:
        service = ReleaseService()
        state = EmptyState(
            surface="notes",
            title="Fresh title",
            message="Fresh message",
            illustration=Illustration(name="box"),
        )
        stored = service.put_empty_state(state)
        assert stored.title == "Fresh title"
        assert service.empty_state("notes") == stored
        assert service.empty_state("graph") is not None

    def test_put_skeleton(self) -> None:
        service = ReleaseService()
        layout = service.skeleton("notes_list")
        assert layout is not None
        stored = service.put_skeleton(layout)
        assert stored.name == "notes_list"
        assert service.skeleton("nope") is None


class TestNotesOperations:
    def test_publish_and_list(self) -> None:
        service = ReleaseService()
        notes = ReleaseNotes(
            version="6.1.0",
            sections=(
                SectionNotes(
                    section="added",
                    entries=(ReleaseEntry(summary="New thing"),),
                ),
            ),
        )
        assert service.publish_notes(notes) == notes
        assert service.notes_for("6.1.0") is notes
        assert [entry.version for entry in service.release_list()] == ["6.1.0", "6.0.0"]
        assert service.latest_notes() == notes

    def test_publish_rejects_invalid(self) -> None:
        service = ReleaseService()
        notes = ReleaseNotes(
            version="6.1.0",
            sections=(
                SectionNotes(
                    section="added",
                    entries=(ReleaseEntry(summary="Same"), ReleaseEntry(summary="same")),
                ),
            ),
        )
        with pytest.raises(ReleaseError) as caught:
            service.publish_notes(notes)
        assert caught.value.code == "notes.invalid_version"
        assert caught.value.details["issues"][0]["code"] == "release.notes.duplicate_entry"

    def test_render(self) -> None:
        service = ReleaseService()
        markdown = service.render_notes("6.0.0")
        assert markdown.startswith("# RedScribe 6.0")
        assert markdown == DEFAULT_NOTES.render_markdown()
        with pytest.raises(ReleaseError) as caught:
            service.render_notes("9.9.9")
        assert caught.value.code == "storage.missing"


class TestFlagOperations:
    def test_define_and_evaluate(self) -> None:
        service = ReleaseService()
        definition = FlagDefinition(key="custom.flag", rollout=100)
        assert service.define_flag(definition) == definition
        assert service.flag("custom.flag") == definition
        assert service.flag("nope") is None
        evaluation = service.evaluate_flag("custom.flag", "user-1")
        assert evaluation.enabled
        assert evaluation.reason.value == "rollout_full"
        assert service.events()[-1].topic == "flags.evaluated"

    def test_evaluate_unknown(self) -> None:
        with pytest.raises(ReleaseError) as caught:
            ReleaseService().evaluate_flag("nope", "user-1")
        assert caught.value.code == "flags.unknown_flag"

    def test_evaluate_all(self) -> None:
        evaluations = ReleaseService().evaluate_flags("user-42")
        assert len(evaluations) == 4
        assert all(evaluation.subject == "user-42" for evaluation in evaluations)


class TestSnapshot:
    def test_round_trip(self) -> None:
        service = ReleaseService()
        service.record_measurement("vault_read", 12, 3)
        service.start_tour("first-run")
        service.complete_step("first-run", "welcome")
        service.evaluate_flag("release.tour", "user-42")
        service.publish_notes(
            ReleaseNotes(
                version="6.1.0",
                sections=(
                    SectionNotes(
                        section="fixed",
                        entries=(ReleaseEntry(summary="Fix"),),
                    ),
                ),
            )
        )
        snapshot = service.snapshot()
        assert snapshot["version"] == SNAPSHOT_VERSION
        restored = ReleaseService()
        restored.restore(snapshot)
        assert service_signature(restored) == service_signature(service)
        assert [m.ticks for m in restored.measurements()] == [12]
        assert restored.tour_status("first-run") is TourStatus.IN_PROGRESS
        assert restored.evaluate_flag("release.tour", "user-42") == service.evaluate_flag(
            "release.tour", "user-42"
        )

    def test_restore_requires_sections(self) -> None:
        with pytest.raises(ReleaseError) as caught:
            ReleaseService().restore({"version": "6.0"})
        assert caught.value.code == "validation.missing_field"
        assert "errors" in caught.value.details["missing"]

    def test_restore_rejects_invalid_payload(self) -> None:
        snapshot = ReleaseService().snapshot()
        snapshot["errors"] = [{"code": "bad"}]
        with pytest.raises(ReleaseError) as caught:
            ReleaseService().restore(snapshot)
        assert caught.value.code == "validation.invalid_value"

    def test_restore_rejects_non_mapping(self) -> None:
        with pytest.raises(ReleaseError) as caught:
            ReleaseService().restore([])  # type: ignore[arg-type]
        assert caught.value.code == "validation.invalid_type"


class TestHelpers:
    def test_explain_storage_error(self) -> None:
        assert explain_storage_error(StorageError("Disk full")) == "Disk full"
