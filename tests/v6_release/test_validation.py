"""Tests for release polish payload validators."""

from __future__ import annotations

import pytest

from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.release.budgets import default_budget_suite
from redscribe.v6.release.flags import default_flag_set
from redscribe.v6.release.notes import DEFAULT_NOTES
from redscribe.v6.release.onboarding import DEFAULT_TOURS
from redscribe.v6.release.surfaces import (
    default_empty_catalog,
    default_skeleton_library,
)
from redscribe.v6.release.taxonomy import default_error_catalog
from redscribe.v6.release.types import ErrorDomain
from redscribe.v6.release.validation import (
    CODE_DUPLICATE,
    CODE_INVALID_TYPE,
    CODE_INVALID_URL,
    CODE_MISSING_FIELD,
    first_message,
    require_text_field,
    summarize_issues,
    validate_baseline_payload,
    validate_budget_payload,
    validate_budget_suite,
    validate_domain_coverage,
    validate_empty_catalog,
    validate_empty_state_payload,
    validate_error_catalog,
    validate_error_payload,
    validate_flag_definition_payload,
    validate_flag_set,
    validate_measurement_payload,
    validate_release_notes_payload,
    validate_skeleton_layout_payload,
    validate_skeleton_library,
    validate_tour_payload,
    validate_tour_progress_payload,
    validate_tour_step_payload,
)


def codes(report: ValidationReport) -> list[str]:
    return [issue.code for issue in report.issues]


class TestErrorValidation:
    def test_valid_payload(self) -> None:
        entry = default_error_catalog().require("network.timeout")
        report = validate_error_payload(entry.as_dict())
        assert report.ok

    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            ({}, CODE_MISSING_FIELD),
            ({"code": 1, "domain": "network", "severity": "error", "message": "m"}, None),
            ({"code": "network.x", "message": "m", "extra": 1}, CODE_MISSING_FIELD),
        ],
    )
    def test_invalid_payloads(self, payload: dict[str, object], expected: str | None) -> None:
        report = validate_error_payload(payload)
        assert not report.ok
        if expected is not None:
            assert expected in codes(report)

    def test_non_mapping(self) -> None:
        assert codes(validate_error_payload([])) == [CODE_INVALID_TYPE]

    def test_catalog_object(self) -> None:
        report = validate_error_catalog(default_error_catalog())
        assert report.ok

    def test_catalog_sequence(self) -> None:
        entries = [entry.as_dict() for entry in default_error_catalog()]
        assert validate_error_catalog(entries).ok

    def test_catalog_duplicates(self) -> None:
        entry = default_error_catalog().require("release.internal").as_dict()
        report = validate_error_catalog([entry, entry])
        assert CODE_DUPLICATE in codes(report)

    def test_catalog_empty(self) -> None:
        report = validate_error_catalog([])
        assert any(issue.code == "empty_sequence" for issue in report.issues)

    def test_catalog_invalid_type(self) -> None:
        assert codes(validate_error_catalog("nope")) == [CODE_INVALID_TYPE]

    def test_domain_coverage(self) -> None:
        catalog = default_error_catalog()
        assert validate_domain_coverage(catalog, [ErrorDomain.FLAGS, ErrorDomain.NETWORK]).ok
        report = validate_domain_coverage(catalog, [ErrorDomain.RENDER, ErrorDomain.PLUGIN])
        assert report.ok
        empty = type(catalog)()
        assert not validate_domain_coverage(empty, [ErrorDomain.FLAGS]).ok


class TestBudgetValidation:
    def test_budget(self) -> None:
        budget = default_budget_suite().require("vault_read")
        assert validate_budget_payload(budget.as_dict()).ok
        bad = validate_budget_payload({"name": "x", "operation": "op", "max_ticks": 0})
        assert not bad.ok

    def test_measurement(self) -> None:
        payload = {"budget": "vault_read", "ticks": 3, "allocations": 1}
        assert validate_measurement_payload(payload).ok
        assert not validate_measurement_payload({"budget": "vault_read"}).ok

    def test_baseline(self) -> None:
        assert validate_baseline_payload({"entries": {"a": [1, 2]}}).ok
        report = validate_baseline_payload({"entries": {"a": [1]}})
        assert not report.ok
        assert any(issue.code == "invalid_value" for issue in report.issues)

    def test_baseline_non_mapping_entries(self) -> None:
        report = validate_baseline_payload({"entries": []})
        assert codes(report) == [CODE_INVALID_TYPE]

    def test_suite(self) -> None:
        assert validate_budget_suite(default_budget_suite()).ok
        suite = default_budget_suite()
        tight = suite.require("vault_read").with_limits(max_ticks=1, max_allocations=1)
        suite.register(tight, replace=True)
        report = validate_budget_suite(suite)
        assert report.ok


class TestTourValidation:
    def test_valid_step(self) -> None:
        step = DEFAULT_TOURS[0].steps[0]
        assert validate_tour_step_payload(step.as_dict()).ok

    def test_step_invalid(self) -> None:
        report = validate_tour_step_payload({"id": "x", "anchor": "#a b"})
        assert CODE_MISSING_FIELD in codes(report)
        assert "invalid_value" in codes(report)

    def test_valid_tour(self) -> None:
        for tour in DEFAULT_TOURS:
            assert validate_tour_payload(tour.as_dict()).ok

    def test_tour_duplicates(self) -> None:
        payload = DEFAULT_TOURS[0].as_dict()
        steps = list(payload["steps"])  # type: ignore[arg-type]
        steps.append(steps[0])
        payload = {**payload, "steps": steps}
        report = validate_tour_payload(payload)
        assert CODE_DUPLICATE in codes(report)

    def test_tour_empty_steps(self) -> None:
        report = validate_tour_payload({"id": "t", "title": "T", "steps": []})
        assert any(issue.code == "empty_sequence" for issue in report.issues)

    def test_progress(self) -> None:
        assert validate_tour_progress_payload({"tour_id": "first-run"}).ok
        report = validate_tour_progress_payload({"tour_id": "first-run", "completed": ["a", "a"]})
        assert CODE_DUPLICATE in codes(report)
        assert not validate_tour_progress_payload({"tour_id": "t", "completed": "a"}).ok


class TestSurfaceValidation:
    def test_empty_state(self) -> None:
        state = default_empty_catalog().get("notes")
        assert state is not None
        assert validate_empty_state_payload(state.as_dict()).ok
        assert not validate_empty_state_payload({"surface": "notes"}).ok
        assert not validate_empty_state_payload(
            {"surface": "notes", "title": "T", "message": "M", "illustration": "x"}
        ).ok

    def test_empty_catalog(self) -> None:
        assert validate_empty_catalog(default_empty_catalog()).ok

    def test_skeleton(self) -> None:
        layout = default_skeleton_library().require("notes_list")
        assert validate_skeleton_layout_payload(layout.as_dict()).ok
        report = validate_skeleton_layout_payload(
            {"name": "x", "surface": "notes", "blocks": [{"width": 0}]}
        )
        assert "invalid_value" in codes(report)

    def test_skeleton_blocks_type(self) -> None:
        report = validate_skeleton_layout_payload(
            {"name": "x", "surface": "notes", "blocks": "nope"}
        )
        assert CODE_INVALID_TYPE in codes(report)

    def test_skeleton_library(self) -> None:
        assert validate_skeleton_library(default_skeleton_library()).ok


class TestNotesValidation:
    def test_valid(self) -> None:
        assert validate_release_notes_payload(DEFAULT_NOTES.as_dict()).ok

    def test_invalid_link(self) -> None:
        payload = DEFAULT_NOTES.as_dict()
        sections = payload["sections"]
        assert isinstance(sections, list)
        entry = sections[0]["entries"][0]  # type: ignore[index]
        entry["links"] = [{"label": "x", "url": "http://insecure.invalid"}]
        report = validate_release_notes_payload(payload)
        assert CODE_INVALID_URL in codes(report)

    def test_duplicate_sections(self) -> None:
        section = DEFAULT_NOTES.as_dict()["sections"][0]  # type: ignore[index]
        report = validate_release_notes_payload(
            {"version": "6.0.0", "sections": [section, section]}
        )
        assert CODE_DUPLICATE in codes(report)

    def test_missing_fields(self) -> None:
        report = validate_release_notes_payload({})
        assert codes(report).count(CODE_MISSING_FIELD) == 2

    def test_entry_without_summary(self) -> None:
        report = validate_release_notes_payload(
            {
                "version": "6.0.0",
                "sections": [
                    {"section": "added", "entries": [{"summary": " "}]},
                ],
            }
        )
        assert CODE_MISSING_FIELD in codes(report)

    def test_non_mapping_section(self) -> None:
        report = validate_release_notes_payload({"version": "6.0.0", "sections": ["nope"]})
        assert CODE_INVALID_TYPE in codes(report)


class TestFlagValidation:
    def test_valid(self) -> None:
        definition = default_flag_set().require("release.tour")
        assert validate_flag_definition_payload(definition.as_dict()).ok

    def test_invalid_rollout(self) -> None:
        report = validate_flag_definition_payload({"key": "a.b", "rollout": 101})
        assert "invalid_value" in codes(report)

    def test_overlap(self) -> None:
        report = validate_flag_definition_payload(
            {"key": "a.b", "allowlist": ["u"], "denylist": ["u"]}
        )
        assert "invalid_value" in codes(report)

    def test_missing_key(self) -> None:
        assert CODE_MISSING_FIELD in codes(validate_flag_definition_payload({}))

    def test_flag_set(self) -> None:
        assert validate_flag_set(default_flag_set()).ok


class TestReportHelpers:
    def test_summarize_issues(self) -> None:
        report = validate_error_payload({})
        counts = summarize_issues(report.issues)
        assert counts[CODE_MISSING_FIELD] == 4

    def test_first_message(self) -> None:
        assert first_message(ValidationReport()) == "Validation failed"
        report = ValidationReport().error("x", "First")
        assert first_message(report) == "First"

    def test_require_text_field(self) -> None:
        report = ValidationReport()
        assert require_text_field(report, {"name": " ok "}, "name", "body") == "ok"
        assert report.ok
        assert require_text_field(report, {}, "name", "body") == ""
        assert not report.ok
        missing = require_text_field(ValidationReport(), {}, "x", "body")
        assert missing == ""
