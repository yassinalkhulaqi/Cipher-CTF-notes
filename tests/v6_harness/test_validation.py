"""Tests for structured validation of harness payloads."""

from __future__ import annotations

from typing import Any

import pytest

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.harness.types import (
    MAX_SEED,
    CaseKind,
    CaseSpec,
    CaseStatus,
    FixtureSpec,
    IntRange,
    PropertySpec,
    SuiteReport,
    SuiteSpec,
)
from redscribe.v6.harness.types import (
    TestCaseResult as CaseResult,
)
from redscribe.v6.harness.types import (
    TestReport as Report,
)
from redscribe.v6.harness.validation import (
    HarnessValidationError,
    first_issue_code,
    raise_for_report,
    validate_coverage_budget,
    validate_fixture_spec,
    validate_format,
    validate_generator,
    validate_generator_set,
    validate_name,
    validate_path,
    validate_path_value_payload,
    validate_property_spec,
    validate_report_payload,
    validate_run_payload,
    validate_seed,
    validate_status,
    validate_suite_spec,
    validate_version_payload,
)


def codes(report: ValidationReport) -> list[str]:
    """Return issue codes in order."""
    return [issue.code for issue in report.issues]


class TestScalarValidation:
    @pytest.mark.parametrize("raw", ["unit.core", "math", "a.b-c_d", "x1"])
    def test_name_accepts(self, raw: str) -> None:
        assert validate_name(raw) == ()

    @pytest.mark.parametrize(
        ("raw", "code"),
        [
            ("", "invalid_name"),
            ("Upper", "invalid_name"),
            ("-leading", "invalid_name"),
            ("has space", "invalid_name"),
            (5, "invalid_type"),
            ("a" * 200, "invalid_name"),
        ],
    )
    def test_name_rejects(self, raw: object, code: str) -> None:
        issues = validate_name(raw)
        assert issues
        assert issues[0].code == code
        assert issues[0].path == "name"

    @pytest.mark.parametrize("raw", [0, 1, MAX_SEED])
    def test_seed_accepts(self, raw: int) -> None:
        assert validate_seed(raw) == ()

    @pytest.mark.parametrize(
        ("raw", "code"),
        [
            (-1, "invalid_seed"),
            (MAX_SEED + 1, "invalid_seed"),
            ("7", "invalid_type"),
            (True, "invalid_type"),
        ],
    )
    def test_seed_rejects(self, raw: object, code: str) -> None:
        issues = validate_seed(raw, "property.seed")
        assert issues[0].code == code
        assert issues[0].path == "property.seed"

    @pytest.mark.parametrize("raw", ["a.txt", "docs/v6/report.md", "./a//b.json"])
    def test_path_accepts(self, raw: str) -> None:
        assert validate_path(raw) == ()

    @pytest.mark.parametrize(
        ("raw", "code"),
        [
            ("/absolute.txt", "invalid_path"),
            ("../escape.txt", "invalid_path"),
            ("", "invalid_path"),
            (3, "invalid_type"),
        ],
    )
    def test_path_rejects(self, raw: object, code: str) -> None:
        assert validate_path(raw)[0].code == code

    @pytest.mark.parametrize("raw", ["passed", CaseStatus.SKIPPED])
    def test_status_accepts(self, raw: object) -> None:
        assert validate_status(raw) == ()

    @pytest.mark.parametrize(
        ("raw", "code"),
        [("pending", "invalid_status"), (1, "invalid_type")],
    )
    def test_status_rejects(self, raw: object, code: str) -> None:
        assert validate_status(raw)[0].code == code

    def test_format(self) -> None:
        assert validate_format("text") == ()
        assert validate_format("json") == ()
        assert validate_format("yaml")[0].code == "invalid_format"
        assert validate_format(1)[0].code == "invalid_type"

    def test_version(self) -> None:
        assert validate_version_payload(None) == ()
        assert validate_version_payload("6.0") == ()
        assert validate_version_payload("5.0")[0].code == "invalid_value"
        assert validate_version_payload(6)[0].code == "invalid_type"


class TestGeneratorValidation:
    def test_each_kind_is_valid(self) -> None:
        specs = (
            {"kind": "int_range", "minimum": 1, "maximum": 3},
            {"kind": "text", "alphabet": "abc", "min_length": 1, "max_length": 2},
            {"kind": "choice", "options": ["a", "b"]},
            {"kind": "constant", "value": "x"},
            {"kind": "list", "element": {"kind": "int_range"}, "min_size": 0, "max_size": 2},
            {
                "kind": "mapping",
                "fields": {
                    "alpha": {"kind": "int_range"},
                    "beta": {"kind": "choice", "options": ["x"]},
                },
            },
        )
        for raw in specs:
            report = validate_generator(raw)
            assert report.ok, (raw, report.issues)

    def test_missing_kind(self) -> None:
        report = validate_generator({})
        assert codes(report) == ["missing_field"]
        assert report.issues[0].path == "generator.kind"

    def test_unknown_kind(self) -> None:
        assert codes(validate_generator({"kind": "tuple"})) == ["invalid_kind"]

    def test_non_mapping(self) -> None:
        assert codes(validate_generator("text")) == ["invalid_type"]

    def test_unknown_fields(self) -> None:
        report = validate_generator({"kind": "int_range", "bogus": 1})
        assert codes(report) == ["unknown_field"]

    def test_int_range_bounds(self) -> None:
        report = validate_generator({"kind": "int_range", "minimum": 5, "maximum": 1})
        assert codes(report) == ["invalid_range"]

    def test_int_range_types(self) -> None:
        report = validate_generator({"kind": "int_range", "minimum": "low"})
        assert codes(report) == ["invalid_type"]

    def test_text_alphabet_and_lengths(self) -> None:
        assert codes(validate_generator({"kind": "text", "alphabet": "aa"})) == ["invalid_value"]
        assert codes(validate_generator({"kind": "text", "alphabet": ""})) == ["invalid_value"]
        report = validate_generator({"kind": "text", "min_length": 5, "max_length": 2})
        assert codes(report) == ["invalid_range"]

    def test_text_too_long(self) -> None:
        report = validate_generator({"kind": "text", "max_length": 500})
        assert codes(report) == ["invalid_range"]

    def test_choice_options(self) -> None:
        assert codes(validate_generator({"kind": "choice", "options": []})) == ["invalid_value"]
        assert codes(validate_generator({"kind": "choice", "options": ["a", "a"]})) == [
            "duplicate_entry"
        ]
        assert codes(validate_generator({"kind": "choice", "options": ["a", ""]})) == [
            "invalid_value"
        ]
        assert codes(validate_generator({"kind": "choice", "options": "ab"})) == ["invalid_type"]

    def test_constant_value(self) -> None:
        assert validate_generator({"kind": "constant", "value": "x"}).ok
        assert codes(validate_generator({"kind": "constant", "value": 1})) == ["invalid_type"]

    def test_list_requires_element(self) -> None:
        report = validate_generator({"kind": "list"})
        assert codes(report) == ["missing_field"]

    def test_list_recurses_and_checks_sizes(self) -> None:
        report = validate_generator(
            {
                "kind": "list",
                "element": {"kind": "text", "alphabet": "aa"},
                "min_size": 3,
                "max_size": 1,
            }
        )
        assert "invalid_value" in codes(report)
        assert "invalid_range" in codes(report)

    def test_list_depth_limit(self) -> None:
        raw: dict[str, Any] = {"kind": "int_range"}
        for _ in range(8):
            raw = {"kind": "list", "element": raw}
        assert codes(validate_generator(raw)) == ["too_deep"]

    def test_mapping_fields(self) -> None:
        assert codes(validate_generator({"kind": "mapping", "fields": {}})) == ["missing_field"]
        report = validate_generator(
            {"kind": "mapping", "fields": {"Bad Name": {"kind": "int_range"}}}
        )
        assert "invalid_name" in codes(report)
        report = validate_generator({"kind": "mapping", "fields": {"a": {"kind": "nope"}}})
        assert "invalid_kind" in codes(report)
        report = validate_generator({"kind": "mapping", "fields": {"a": 1}})
        assert "invalid_type" in codes(report)

    def test_mapping_too_many(self) -> None:
        fields = {f"field{index}": {"kind": "int_range"} for index in range(20)}
        report = validate_generator({"kind": "mapping", "fields": fields})
        assert "too_many" in codes(report)

    def test_generator_set(self) -> None:
        assert validate_generator_set({"left": {"kind": "int_range"}}).ok
        assert codes(validate_generator_set({})) == ["invalid_type"]
        report = validate_generator_set({"Bad": {"kind": "int_range"}})
        assert "invalid_name" in codes(report)


class TestSpecValidation:
    def test_fixture_valid(self) -> None:
        spec = FixtureSpec(
            name="notes",
            count=2,
            start=1,
            template={"title": "x"},
            overrides={"tags": ["a"]},
            pinned=((1, {"title": "y"}),),
        )
        assert validate_fixture_spec(spec.as_dict()).ok

    def test_fixture_minimal(self) -> None:
        assert validate_fixture_spec({"name": "notes"}).ok

    def test_fixture_non_mapping(self) -> None:
        assert codes(validate_fixture_spec([])) == ["invalid_type"]

    def test_fixture_missing_name(self) -> None:
        report = validate_fixture_spec({})
        assert codes(report) == ["missing_field"]
        assert report.issues[0].path == "fixture.name"

    def test_fixture_unknown_field(self) -> None:
        assert codes(validate_fixture_spec({"name": "notes", "extra": 1})) == ["unknown_field"]

    def test_fixture_bad_kind(self) -> None:
        assert codes(validate_fixture_spec({"name": "notes", "kind": "vault"})) == ["invalid_kind"]

    def test_fixture_count_bounds(self) -> None:
        assert codes(validate_fixture_spec({"name": "notes", "count": 0})) == ["invalid_range"]
        assert codes(validate_fixture_spec({"name": "notes", "count": 10000})) == ["invalid_range"]

    def test_fixture_template_payload(self) -> None:
        report = validate_fixture_spec({"name": "notes", "template": {"bad": {1, 2}}})
        assert "invalid_type" in codes(report)
        assert codes(validate_fixture_spec({"name": "notes", "template": []})) == ["invalid_type"]

    def test_fixture_pinned(self) -> None:
        report = validate_fixture_spec(
            {"name": "notes", "count": 2, "pinned": [{"index": 9, "overrides": {}}]}
        )
        assert "invalid_range" in codes(report)
        report = validate_fixture_spec(
            {
                "name": "notes",
                "count": 2,
                "pinned": [
                    {"index": 1, "overrides": {}},
                    {"index": 1, "overrides": {}},
                ],
            }
        )
        assert "duplicate_entry" in codes(report)
        assert codes(validate_fixture_spec({"name": "notes", "pinned": [1]})) == ["invalid_type"]

    def test_property_valid(self) -> None:
        spec = PropertySpec(
            name="math.commutes",
            target="math.add",
            generators=(("left", IntRange(0, 5)), ("right", IntRange(0, 5))),
            tags=("fast",),
        )
        assert validate_property_spec(spec.as_dict()).ok

    def test_property_requires_generators(self) -> None:
        report = validate_property_spec({"name": "p", "target": "t"})
        assert codes(report) == ["missing_field"]

    def test_property_bad_names(self) -> None:
        report = validate_property_spec(
            {"name": "Bad", "target": "t", "generators": {"a": {"kind": "int_range"}}}
        )
        assert "invalid_name" in codes(report)

    def test_property_bad_seed(self) -> None:
        report = validate_property_spec(
            {
                "name": "p",
                "target": "t",
                "generators": {"a": {"kind": "int_range"}},
                "seed": -1,
            }
        )
        assert codes(report) == ["invalid_seed"]

    def test_property_tags(self) -> None:
        report = validate_property_spec(
            {
                "name": "p",
                "target": "t",
                "generators": {"a": {"kind": "int_range"}},
                "tags": ["a", "a"],
            }
        )
        assert codes(report) == ["duplicate_entry"]
        report = validate_property_spec(
            {
                "name": "p",
                "target": "t",
                "generators": {"a": {"kind": "int_range"}},
                "tags": "fast",
            }
        )
        assert codes(report) == ["invalid_type"]


class TestSuiteValidation:
    def test_case_valid(self) -> None:
        assert validate_suite_spec(
            {
                "id": "unit.core",
                "name": "Core",
                "cases": [
                    {"name": "adds", "target": "math.add"},
                    {
                        "name": "builds",
                        "target": "fixture.accept",
                        "mode": "fixture",
                        "fixture": "notes",
                    },
                    {
                        "name": "prop",
                        "target": "prop.check",
                        "mode": "property",
                        "property": "math.commutes",
                    },
                ],
            }
        ).ok

    def test_case_mode_consistency(self) -> None:
        report = validate_suite_spec(
            {"id": "a", "name": "A", "cases": [{"name": "x", "target": "t", "mode": "fixture"}]}
        )
        assert "missing_field" in codes(report)
        report = validate_suite_spec(
            {
                "id": "a",
                "name": "A",
                "cases": [{"name": "x", "target": "t", "mode": "assertion", "fixture": "notes"}],
            }
        )
        assert "invalid_value" in codes(report)

    def test_case_bad_mode(self) -> None:
        report = validate_suite_spec(
            {"id": "a", "name": "A", "cases": [{"name": "x", "target": "t", "mode": "custom"}]}
        )
        assert "invalid_kind" in codes(report)

    def test_case_ticks_and_skip(self) -> None:
        report = validate_suite_spec(
            {
                "id": "a",
                "name": "A",
                "cases": [{"name": "x", "target": "t", "ticks": 0, "skip": "yes"}],
            }
        )
        assert "invalid_range" in codes(report)
        assert "invalid_type" in codes(report)

    def test_suite_requires_cases(self) -> None:
        assert "invalid_type" in codes(validate_suite_spec({"id": "a", "name": "A"}))
        assert "invalid_value" in codes(validate_suite_spec({"id": "a", "name": "A", "cases": []}))

    def test_suite_duplicate_case(self) -> None:
        report = validate_suite_spec(
            {
                "id": "a",
                "name": "A",
                "cases": [
                    {"name": "x", "target": "t"},
                    {"name": "x", "target": "u"},
                ],
            }
        )
        assert "duplicate_entry" in codes(report)

    def test_suite_blank_name(self) -> None:
        report = validate_suite_spec(
            {"id": "a", "name": " ", "cases": [{"name": "x", "target": "t"}]}
        )
        assert "invalid_value" in codes(report)

    def test_suite_tags_type(self) -> None:
        report = validate_suite_spec(
            {"id": "a", "name": "A", "cases": [{"name": "x", "target": "t"}], "tags": "fast"}
        )
        assert "invalid_type" in codes(report)


def _report() -> Report:
    case = CaseResult(
        id="unit.a",
        suite="unit",
        name="a",
        status=CaseStatus.PASSED,
        ticks=2,
    )
    return Report(sequence=1, seed=7, suites=(SuiteReport(id="unit", name="Unit", cases=(case,)),))


class TestReportValidation:
    def test_report_valid(self) -> None:
        assert validate_report_payload(_report().as_dict()).ok

    def test_report_non_mapping(self) -> None:
        assert codes(validate_report_payload(1)) == ["invalid_type"]

    def test_report_bad_sequence(self) -> None:
        payload = _report().as_dict()
        payload["sequence"] = 0
        assert codes(validate_report_payload(payload)) == ["invalid_range"]

    def test_report_bad_seed(self) -> None:
        payload = _report().as_dict()
        payload["seed"] = -1
        assert codes(validate_report_payload(payload)) == ["invalid_seed"]

    def test_report_bad_suites(self) -> None:
        assert codes(validate_report_payload({"sequence": 1, "suites": "nope"})) == ["invalid_type"]

    def test_report_duplicate_suite(self) -> None:
        payload = _report().as_dict()
        payload["suites"] = [payload["suites"][0], payload["suites"][0]]
        assert "duplicate_entry" in codes(validate_report_payload(payload))

    def test_report_case_issues(self) -> None:
        payload = _report().as_dict()
        case = payload["suites"][0]["cases"][0]
        case["status"] = "pending"
        case["suite"] = "other"
        case["ticks"] = -1
        case["failure"] = {"message": ""}
        found = codes(validate_report_payload(payload))
        assert "invalid_status" in found
        assert "invalid_value" in found
        assert "invalid_range" in found

    def test_report_bad_case_entry(self) -> None:
        payload = _report().as_dict()
        payload["suites"][0]["cases"] = [1]
        assert codes(validate_report_payload(payload)) == ["invalid_type"]

    def test_report_missing_case_fields(self) -> None:
        payload = _report().as_dict()
        payload["suites"][0]["cases"][0].pop("name")
        found = codes(validate_report_payload(payload))
        assert found.count("missing_field") >= 1

    def test_run_valid(self) -> None:
        from redscribe.v6.harness.types import HarnessRun, RunRecord

        run = HarnessRun(
            sequence=1,
            seed=3,
            suite="unit",
            records=(
                RunRecord(sequence=1, suite="unit", case="a", status=CaseStatus.PASSED, ticks=1),
            ),
            report=_report(),
        )
        assert validate_run_payload(run.as_dict()).ok

    def test_run_invalid(self) -> None:
        payload = {
            "sequence": 0,
            "seed": -1,
            "suite": "",
            "records": [{"suite": "other", "status": "pending", "ticks": -1}],
            "report": {"sequence": 0, "suites": "nope"},
        }
        found = codes(validate_run_payload(payload))
        for code in (
            "invalid_range",
            "invalid_seed",
            "missing_field",
            "invalid_status",
            "invalid_type",
        ):
            assert code in found

    def test_run_non_mapping_and_bad_records(self) -> None:
        assert codes(validate_run_payload([])) == ["invalid_type"]
        assert codes(validate_run_payload({"sequence": 1, "suite": "s", "records": "x"})) == [
            "invalid_type"
        ]
        assert codes(validate_run_payload({"sequence": 1, "suite": "s", "records": [1]})) == [
            "invalid_type"
        ]


class TestCoverageValidation:
    def _payload(self) -> dict[str, Any]:
        return {
            "total_budget": 10,
            "minimum_ratio": 0.8,
            "modules": [{"module": "alpha", "total": 10, "covered": 8}],
        }

    def test_valid(self) -> None:
        assert validate_coverage_budget(self._payload()).ok

    def test_non_mapping(self) -> None:
        assert codes(validate_coverage_budget("budget")) == ["invalid_type"]

    def test_unknown_field(self) -> None:
        payload = self._payload()
        payload["extra"] = 1
        assert codes(validate_coverage_budget(payload)) == ["unknown_field"]

    def test_bad_ratio(self) -> None:
        payload = self._payload()
        payload["minimum_ratio"] = 2
        assert codes(validate_coverage_budget(payload)) == ["invalid_range"]
        payload["minimum_ratio"] = "high"
        assert codes(validate_coverage_budget(payload)) == ["invalid_type"]

    def test_bad_budget(self) -> None:
        payload = self._payload()
        payload["total_budget"] = -1
        assert codes(validate_coverage_budget(payload)) == ["invalid_range"]

    def test_module_issues(self) -> None:
        payload = {
            "total_budget": 1,
            "modules": [
                {"module": "Bad Name", "total": 1, "covered": 2},
                {"module": "Bad Name", "total": 1, "covered": 0},
            ],
        }
        found = codes(validate_coverage_budget(payload))
        assert "invalid_name" in found
        assert "invalid_range" in found
        assert "duplicate_entry" in found

    def test_modules_type(self) -> None:
        assert codes(validate_coverage_budget({"total_budget": 1, "modules": "x"})) == [
            "invalid_type"
        ]
        assert codes(validate_coverage_budget({"total_budget": 1, "modules": [1]})) == [
            "invalid_type"
        ]


class TestPathValueValidation:
    def test_value_valid(self) -> None:
        assert validate_path_value_payload({"path": "reports/a.json", "value": {"a": 1}}).ok

    def test_content_valid(self) -> None:
        assert validate_path_value_payload({"path": "a.txt", "content": "hello"}).ok

    def test_missing_content(self) -> None:
        report = validate_path_value_payload({"path": "a.txt"})
        assert codes(report) == ["missing_field"]

    def test_bad_content(self) -> None:
        assert codes(validate_path_value_payload({"path": "a.txt", "content": 5})) == [
            "invalid_type"
        ]

    def test_bad_path(self) -> None:
        assert codes(validate_path_value_payload({"path": "../a", "value": 1})) == ["invalid_path"]

    def test_unknown_field(self) -> None:
        assert codes(validate_path_value_payload({"path": "a", "value": 1, "extra": True})) == [
            "unknown_field"
        ]

    def test_non_mapping(self) -> None:
        assert codes(validate_path_value_payload(5)) == ["invalid_type"]

    def test_invalid_value_payload(self) -> None:
        assert "invalid_type" in codes(validate_path_value_payload({"path": "a", "value": {1, 2}}))


class TestValidationError:
    def test_raise_for_report(self) -> None:
        raise_for_report(ValidationReport())
        report = ValidationReport.of(
            [ValidationIssue(code="invalid_value", message="Bad value", path="x")]
        )
        with pytest.raises(HarnessValidationError) as captured:
            raise_for_report(report, "bad_payload")
        error = captured.value
        assert error.code == "bad_payload"
        assert str(error) == "Bad value"
        assert error.issues == report.issues
        assert error.as_dict()["issues"] == [report.issues[0].as_dict()]

    def test_empty_error(self) -> None:
        error = HarnessValidationError(())
        assert str(error) == "Validation failed"

    def test_first_issue_code(self) -> None:
        assert first_issue_code([]) == ""
        assert (
            first_issue_code(
                [ValidationIssue(code="a", message="A"), ValidationIssue(code="b", message="B")]
            )
            == "a"
        )

    def test_case_kind_import_used(self) -> None:
        assert CaseKind.parse("assertion") is CaseKind.ASSERTION
        assert CaseSpec(name="a", target="t").mode is CaseKind.ASSERTION
        assert SuiteSpec(id="a", name="A", cases=(CaseSpec(name="a", target="t"),)).seed >= 0
