"""Tests for structured playbook validation."""

from __future__ import annotations

import pytest

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.playbooks import (
    FailurePolicy,
    InputBinding,
    Variable,
)
from redscribe.v6.playbooks.validation import (
    CODE_CYCLIC,
    CODE_DUPLICATE_STEP,
    CODE_EMPTY_PLAYBOOK,
    CODE_INVALID_EXPRESSION,
    CODE_INVALID_SCOPE,
    CODE_OUTPUT_NOT_DEPENDENCY,
    CODE_SELF_DEPENDENCY,
    CODE_UNKNOWN_DEPENDENCY,
    CODE_UNKNOWN_OUTPUT,
    CODE_UNKNOWN_OUTPUT_STEP,
    CODE_UNKNOWN_VARIABLE,
    WARNING_ORPHAN_OUTPUT,
    WARNING_RETRY_WITHOUT_ATTEMPTS,
    WARNING_UNKNOWN_VARIABLE,
    WARNING_UNUSED_VARIABLE,
    PlaybookValidationError,
    PlaybookValidationOptions,
    PlaybookValidationReport,
    ensure_valid,
    first_issue_code,
    issue,
    issue_paths,
    merge_reports,
    validate_playbook,
    validate_playbook_payload,
    validate_schedule_payload,
    validate_step_ids,
)

from .helpers import diamond_steps, make_playbook, make_step


def codes(report: PlaybookValidationReport) -> set[str]:
    """Return the set of issue codes in a report."""
    return {entry.code for entry in report.issues}


class TestValidDocuments:
    def test_diamond_is_valid(self) -> None:
        report = validate_playbook(make_playbook(diamond_steps()))
        assert report.ok
        assert not report.has_errors

    def test_empty_playbook_by_policy(self) -> None:
        playbook = make_playbook(())
        report = validate_playbook(playbook)
        assert codes(report) == {CODE_EMPTY_PLAYBOOK}
        relaxed = validate_playbook(playbook, PlaybookValidationOptions(require_steps=False))
        assert relaxed.ok


class TestGraphIssues:
    def test_duplicate_step_ids(self) -> None:
        report = validate_playbook(make_playbook((make_step("a"), make_step("a"))))
        assert CODE_DUPLICATE_STEP in codes(report)

    def test_unknown_dependency(self) -> None:
        report = validate_playbook(make_playbook((make_step("a", depends_on=("ghost",)),)))
        assert CODE_UNKNOWN_DEPENDENCY in codes(report)
        assert "steps.a.depends_on" in report.paths()

    def test_self_dependency_is_an_error(self) -> None:
        report = validate_playbook(make_playbook((make_step("a", depends_on=("a",)),)))
        assert CODE_SELF_DEPENDENCY in codes(report)
        assert report.has_errors

    def test_self_dependency_can_be_downgraded(self) -> None:
        report = validate_playbook(
            make_playbook((make_step("a", depends_on=("a",)),)),
            PlaybookValidationOptions(allow_self_dependency=True),
        )
        assert not report.has_errors
        assert any(entry.code.endswith(CODE_SELF_DEPENDENCY) for entry in report.warnings)

    def test_cycle_is_reported_with_path(self) -> None:
        report = validate_playbook(
            make_playbook(
                (
                    make_step("a", depends_on=("c",)),
                    make_step("b", depends_on=("a",)),
                    make_step("c", depends_on=("b",)),
                )
            )
        )
        assert CODE_CYCLIC in codes(report)
        message = next(entry.message for entry in report.issues if entry.code == CODE_CYCLIC)
        assert "a -> b -> c -> a" in message


class TestBindingIssues:
    def test_unknown_output_step(self) -> None:
        step = make_step(
            "consumer",
            inputs=(InputBinding(name="x", source="output", ref="ghost.value"),),
        )
        report = validate_playbook(make_playbook((step,)))
        assert CODE_UNKNOWN_OUTPUT_STEP in codes(report)

    def test_unknown_output_name(self) -> None:
        report = validate_playbook(
            make_playbook(
                (
                    make_step("source", outputs=("real",)),
                    make_step(
                        "consumer",
                        depends_on=("source",),
                        inputs=(InputBinding(name="x", source="output", ref="source.fake"),),
                    ),
                )
            )
        )
        assert CODE_UNKNOWN_OUTPUT in codes(report)

    def test_output_must_be_a_dependency(self) -> None:
        playbook = make_playbook(
            (
                make_step("source", outputs=("real",)),
                make_step(
                    "consumer",
                    inputs=(InputBinding(name="x", source="output", ref="source.real"),),
                ),
            )
        )
        report = validate_playbook(playbook)
        assert CODE_OUTPUT_NOT_DEPENDENCY in codes(report)
        relaxed = validate_playbook(
            playbook,
            PlaybookValidationOptions(require_dependency_for_outputs=False),
        )
        assert CODE_OUTPUT_NOT_DEPENDENCY not in codes(relaxed)

    def test_variable_input_strictness(self) -> None:
        playbook = make_playbook(
            (
                make_step(
                    "step",
                    inputs=(InputBinding(name="x", source="variable", ref="mystery"),),
                ),
            )
        )
        assert validate_playbook(playbook).ok
        strict = validate_playbook(playbook, PlaybookValidationOptions.strict())
        assert CODE_UNKNOWN_VARIABLE in codes(strict)

    def test_optional_variable_input_warns(self) -> None:
        playbook = make_playbook(
            (
                make_step(
                    "step",
                    inputs=(
                        InputBinding(
                            name="x",
                            source="variable",
                            ref="mystery",
                            required=False,
                        ),
                    ),
                ),
            )
        )
        report = validate_playbook(playbook)
        assert WARNING_UNKNOWN_VARIABLE in codes(report)
        assert not report.has_errors

    def test_declared_variable_is_known(self) -> None:
        playbook = make_playbook(
            (
                make_step(
                    "step",
                    inputs=(InputBinding(name="x", source="variable", ref="mode"),),
                ),
            ),
            variables=(Variable(name="mode", value="fast"),),
        )
        assert validate_playbook(playbook, PlaybookValidationOptions.strict()).ok


class TestConditionAndTemplateIssues:
    def test_invalid_condition(self) -> None:
        report = validate_playbook(make_playbook((make_step("a", when="risk >"),)))
        assert CODE_INVALID_EXPRESSION in codes(report)

    def test_condition_unknown_variable_is_a_warning(self) -> None:
        report = validate_playbook(make_playbook((make_step("a", when="mystery > 1"),)))
        assert WARNING_UNKNOWN_VARIABLE in codes(report)

    def test_condition_known_variable(self) -> None:
        playbook = make_playbook(
            (make_step("a", when="risk > 1"),),
            variables=(Variable(name="risk", value=2),),
        )
        report = validate_playbook(playbook, PlaybookValidationOptions.strict())
        assert report.ok

    def test_template_unknown_reference_warns(self) -> None:
        step = make_step("a", target="host {{ nope }}")
        report = validate_playbook(make_playbook((step,)))
        assert WARNING_UNKNOWN_VARIABLE in codes(report)

    def test_template_in_params_is_checked(self) -> None:
        step = make_step("a", params={"url": "https://{{ host }}"})
        report = validate_playbook(make_playbook((step,)))
        assert WARNING_UNKNOWN_VARIABLE in codes(report)


class TestPolicyAndAdvisoryIssues:
    def test_retry_without_attempts_warns(self) -> None:
        report = validate_playbook(
            make_playbook(
                (make_step("a"),),
                policy=FailurePolicy(mode="retry", max_attempts=1),
            )
        )
        assert WARNING_RETRY_WITHOUT_ATTEMPTS in codes(report)

    def test_unused_variable_warns(self) -> None:
        report = validate_playbook(
            make_playbook(
                (make_step("a"),),
                variables=(Variable(name="spare", value=1),),
            )
        )
        assert WARNING_UNUSED_VARIABLE in codes(report)

    def test_orphan_output_warns(self) -> None:
        report = validate_playbook(make_playbook((make_step("a", outputs=("x",)),)))
        assert WARNING_ORPHAN_OUTPUT in codes(report)

    def test_step_variables_must_be_step_scoped(self) -> None:
        step = make_step(
            "a",
            variables=(Variable(name="local", value=1, scope="playbook"),),
        )
        report = validate_playbook(make_playbook((step,)))
        assert CODE_INVALID_SCOPE in codes(report)

    def test_step_scoped_variable_is_visible_to_its_step(self) -> None:
        step = make_step(
            "a",
            when="local > 0",
            variables=(Variable(name="local", value=1, scope="step"),),
        )
        report = validate_playbook(
            make_playbook((step,)),
            PlaybookValidationOptions.strict(),
        )
        assert report.ok


class TestPayloadValidation:
    def test_valid_payload(self) -> None:
        playbook = make_playbook(diamond_steps())
        report = validate_playbook_payload(playbook.as_dict())
        assert not report.has_errors

    def test_non_mapping(self) -> None:
        report = validate_playbook_payload(["nope"])
        assert codes(report) == {"invalid_type"}

    def test_unknown_top_level_field(self) -> None:
        payload = make_playbook((make_step("a"),)).as_dict()
        payload["surprise"] = True
        report = validate_playbook_payload(payload)
        assert "unknown_field" in codes(report)

    def test_missing_required_fields(self) -> None:
        report = validate_playbook_payload({"steps": []})
        assert "missing_field" in codes(report)

    def test_steps_must_be_a_sequence(self) -> None:
        report = validate_playbook_payload({"id": "a", "title": "A", "steps": "nope"})
        assert "invalid_type" in codes(report)

    def test_step_shape_issues(self) -> None:
        report = validate_playbook_payload(
            {
                "id": "a",
                "title": "A",
                "steps": [
                    {
                        "id": "a",
                        "title": "A",
                        "action": {"kind": "scan", "extra": 1},
                        "inputs": [{"name": "x", "surprise": True}],
                        "outputs": "nope",
                        "variables": [{"name": "v", "scope": "galaxy"}],
                    }
                ],
            }
        )
        assert "unknown_field" in codes(report)
        assert "invalid_scope" in codes(report)

    def test_invalid_step_value_is_reported(self) -> None:
        report = validate_playbook_payload(
            {
                "id": "a",
                "title": "A",
                "steps": [{"id": "bad id", "title": "A", "action": {"kind": "scan"}}],
            }
        )
        assert "invalid_value" in codes(report)

    def test_policy_must_be_mapping(self) -> None:
        payload = make_playbook((make_step("a"),)).as_dict()
        payload["policy"] = "stop"
        report = validate_playbook_payload(payload)
        assert "invalid_type" in codes(report)


class TestScheduleAndStepIds:
    def test_valid_schedule(self) -> None:
        report = validate_schedule_payload(
            {"id": "hourly", "playbook_id": "triage", "interval_ticks": 5}
        )
        assert report.ok

    def test_invalid_schedule(self) -> None:
        assert validate_schedule_payload([]).issues[0].code == "invalid_type"
        assert "invalid_value" in codes(
            validate_schedule_payload({"id": "x", "playbook_id": "p", "interval_ticks": 0})
        )
        assert "unknown_field" in codes(
            validate_schedule_payload(
                {"id": "x", "playbook_id": "p", "interval_ticks": 1, "surprise": 1}
            )
        )

    def test_validate_step_ids(self) -> None:
        playbook = make_playbook((make_step("a"),))
        assert validate_step_ids(playbook, ["a"]).ok
        report = validate_step_ids(playbook, ["a", "ghost"])
        assert report.issues[0].code == CODE_UNKNOWN_DEPENDENCY
        assert "ghost" in report.issues[0].message


class TestReportApi:
    def test_severity_views(self) -> None:
        report = PlaybookValidationReport()
        report.error("bad", "Bad value", "a.b")
        report.warning("odd", "Odd value", "c")
        assert not report.ok
        assert report.has_errors
        assert len(report.errors) == 1
        assert len(report.warnings) == 1
        assert report.first() is not None
        assert report.first_error() is not None
        assert report.first_error().code == "bad"  # type: ignore[union-attr]
        assert report.codes() == ("bad", "warning.odd")
        assert report.paths() == ("a.b", "c")

    def test_as_error(self) -> None:
        report = PlaybookValidationReport.of((ValidationIssue(code="x", message="X"),))
        error = report.as_error()
        assert error.code == "invalid_playbook"
        assert error.message == "X"
        assert error.details["issues"] == [{"code": "x", "message": "X", "path": ""}]

    def test_as_error_defaults(self) -> None:
        error = PlaybookValidationReport().as_error("custom")
        assert error.code == "custom"
        assert error.message == "Validation failed"

    def test_as_dict(self) -> None:
        report = PlaybookValidationReport.of((ValidationIssue(code="warning.a", message="A"),))
        payload = report.as_dict()
        assert payload["ok"] is False
        assert payload["errors"] == 0
        assert payload["warnings"] == 1

    def test_of_and_merge(self) -> None:
        left = PlaybookValidationReport.of((ValidationIssue(code="a", message="A"),))
        right = PlaybookValidationReport.of((ValidationIssue(code="b", message="B"),))
        merged = merge_reports(left, right)
        assert len(merged.issues) == 2
        assert len(left.issues) == 1

    def test_ensure_valid(self) -> None:
        playbook = make_playbook((make_step("a"),))
        assert ensure_valid(playbook) is playbook
        with pytest.raises(PlaybookValidationError) as caught:
            ensure_valid(make_playbook(()))
        assert caught.value.report.has_errors
        assert str(caught.value) == "Playbook has no steps"

    def test_ensure_valid_accepts_options(self) -> None:
        playbook = make_playbook(())
        assert ensure_valid(playbook, PlaybookValidationOptions(require_steps=False)) is playbook

    def test_issue_helpers(self) -> None:
        assert issue("a", "A", "p") == ValidationIssue(code="a", message="A", path="p")
        assert first_issue_code(()) == ""
        assert first_issue_code((ValidationIssue(code="a", message="A"),)) == "a"
        assert issue_paths(
            (
                ValidationIssue(code="a", message="A", path="x"),
                ValidationIssue(code="b", message="B"),
                ValidationIssue(code="c", message="C", path="y"),
            )
        ) == ("x", "y")

    def test_validate_non_playbook(self) -> None:
        report = validate_playbook("not a playbook")
        assert codes(report) == {"invalid_type"}
