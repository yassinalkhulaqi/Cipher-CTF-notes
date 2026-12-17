"""Tests for structured analytics validation."""

from __future__ import annotations

import pytest

from redscribe.v6.analytics.types import Dashboard, Widget
from redscribe.v6.analytics.validation import (
    CODE_DUPLICATE,
    CODE_INVALID_AGGREGATION,
    CODE_INVALID_CHART,
    CODE_INVALID_DATE,
    CODE_INVALID_FORMAT,
    CODE_INVALID_GRANULARITY,
    CODE_INVALID_NAME,
    CODE_INVALID_UNIT,
    CODE_MISSING_FIELD,
    CODE_NOT_MONOTONIC,
    CODE_OUT_OF_RANGE,
    CODE_TOO_LONG,
    CODE_UNKNOWN_FIELD,
    require_valid,
    series_name_error,
    validate_aggregate_request,
    validate_bucket_request,
    validate_dashboard_layout,
    validate_dashboard_payload,
    validate_dimensions,
    validate_export_request,
    validate_goal_collection,
    validate_goal_payload,
    validate_sample_payload,
    validate_series_payload,
    validate_widget_payload,
)


def codes(report: object) -> list[str]:
    return [issue.code for issue in report.issues]  # type: ignore[attr-defined]


def series_payload() -> dict[str, object]:
    return {
        "name": "latency",
        "unit": "seconds",
        "description": "Request latency",
        "samples": [
            {"sequence": 0, "value": 1.5, "date": "2026-01-05"},
            {"sequence": 1, "value": 2.0, "dimensions": {"severity": "high"}},
        ],
    }


class TestSampleValidation:
    def test_valid_sample(self) -> None:
        report = validate_sample_payload({"sequence": 0, "value": 1})
        assert report.ok

    def test_missing_value(self) -> None:
        report = validate_sample_payload({"sequence": 0})
        assert CODE_MISSING_FIELD in codes(report)

    def test_bad_value(self) -> None:
        assert not validate_sample_payload({"value": "x"}).ok
        assert not validate_sample_payload({"value": float("nan")}).ok

    def test_bad_sequence(self) -> None:
        assert not validate_sample_payload({"value": 1, "sequence": -1}).ok
        assert not validate_sample_payload({"value": 1, "sequence": True}).ok

    def test_bad_date(self) -> None:
        report = validate_sample_payload({"value": 1, "date": "05/01/2026"})
        assert CODE_INVALID_DATE in codes(report)

    def test_bad_label_and_unknown_field(self) -> None:
        report = validate_sample_payload({"value": 1, "label": "x" * 200, "extra": 1})
        assert CODE_TOO_LONG in codes(report)
        assert CODE_UNKNOWN_FIELD in codes(report)

    def test_dimensions(self) -> None:
        assert validate_dimensions({}).ok
        assert not validate_dimensions({"Bad Key": "x"}).ok
        assert not validate_dimensions({"tag": " "}).ok
        assert not validate_dimensions({"tag": 1}).ok
        assert not validate_dimensions([("tag", "x")]).ok
        overflow = {f"key{index}": "v" for index in range(9)}
        assert not validate_dimensions(overflow).ok

    def test_non_mapping_sample(self) -> None:
        assert not validate_sample_payload([1]).ok


class TestSeriesValidation:
    def test_valid_series(self) -> None:
        assert validate_series_payload(series_payload()).ok

    def test_non_mapping(self) -> None:
        assert not validate_series_payload([]).ok

    def test_missing_name(self) -> None:
        payload = series_payload()
        del payload["name"]
        assert CODE_MISSING_FIELD in codes(validate_series_payload(payload))

    def test_bad_name(self) -> None:
        payload = series_payload()
        payload["name"] = "Bad Name"
        assert CODE_INVALID_NAME in codes(validate_series_payload(payload))

    def test_bad_unit(self) -> None:
        payload = series_payload()
        payload["unit"] = "furlongs"
        assert CODE_INVALID_UNIT in codes(validate_series_payload(payload))

    def test_unknown_field(self) -> None:
        payload = series_payload()
        payload["colour"] = "red"
        assert CODE_UNKNOWN_FIELD in codes(validate_series_payload(payload))

    def test_bad_description_revision(self) -> None:
        payload = series_payload()
        payload["description"] = "x" * 200
        payload["revision"] = 0
        report = validate_series_payload(payload)
        assert CODE_TOO_LONG in codes(report)
        assert "invalid_value" in codes(report)

    def test_samples_not_sequence(self) -> None:
        payload = series_payload()
        payload["samples"] = "nope"
        assert not validate_series_payload(payload).ok

    def test_duplicate_sequence(self) -> None:
        payload = series_payload()
        payload["samples"] = [
            {"sequence": 1, "value": 1},
            {"sequence": 1, "value": 2},
        ]
        assert CODE_DUPLICATE in codes(validate_series_payload(payload))

    def test_non_monotonic_sequence(self) -> None:
        payload = series_payload()
        payload["samples"] = [
            {"sequence": 2, "value": 1},
            {"sequence": 1, "value": 2},
        ]
        assert CODE_NOT_MONOTONIC in codes(validate_series_payload(payload))

    def test_invalid_sample_inside(self) -> None:
        payload = series_payload()
        payload["samples"] = [{"sequence": 0, "value": float("inf")}]
        assert not validate_series_payload(payload).ok


class TestGoalValidation:
    def goal(self) -> dict[str, object]:
        return {
            "id": "g1",
            "metric": "findings",
            "target": 10,
            "direction": "increase",
            "warning_ratio": 0.8,
        }

    def test_valid_goal(self) -> None:
        assert validate_goal_payload(self.goal()).ok

    def test_goal_id_alias(self) -> None:
        payload = self.goal()
        del payload["id"]
        payload["goal_id"] = "g1"
        assert validate_goal_payload(payload).ok

    def test_missing_fields(self) -> None:
        report = validate_goal_payload({})
        assert codes(report).count(CODE_MISSING_FIELD) == 3

    @pytest.mark.parametrize(
        "patch",
        [
            {"id": "Bad Id"},
            {"metric": "Bad Metric"},
            {"target": 0},
            {"target": "ten"},
            {"direction": "sideways"},
            {"warning_ratio": 0},
            {"warning_ratio": 2},
            {"title": "x" * 200},
            {"unknown": 1},
        ],
    )
    def test_invalid_goal(self, patch: dict[str, object]) -> None:
        payload = self.goal()
        payload.update(patch)
        assert not validate_goal_payload(payload).ok

    def test_goal_collection(self) -> None:
        assert validate_goal_collection([self.goal()]).ok
        assert not validate_goal_collection("nope").ok
        assert CODE_DUPLICATE in codes(validate_goal_collection([self.goal(), self.goal()]))


class TestWidgetValidation:
    def widget(self) -> dict[str, object]:
        return {"id": "w1", "title": "Latency", "metric": "latency", "chart": "bar"}

    def test_valid_widget(self) -> None:
        assert validate_widget_payload(self.widget()).ok

    @pytest.mark.parametrize(
        ("patch", "code"),
        [
            ({"id": "Bad Id"}, "invalid_value"),
            ({"title": ""}, "invalid_value"),
            ({"metric": "Bad Metric"}, CODE_INVALID_NAME),
            ({"chart": "pie"}, CODE_INVALID_CHART),
            ({"aggregation": "mode"}, CODE_INVALID_AGGREGATION),
            ({"span": 0}, CODE_OUT_OF_RANGE),
            ({"span": 13}, CODE_OUT_OF_RANGE),
            ({"row": -1}, "invalid_value"),
            ({"column": -1}, "invalid_value"),
            ({"limit": 0}, CODE_OUT_OF_RANGE),
            ({"limit": 5000}, CODE_OUT_OF_RANGE),
        ],
    )
    def test_invalid_widget(self, patch: dict[str, object], code: str) -> None:
        payload = self.widget()
        payload.update(patch)
        assert code in codes(validate_widget_payload(payload))

    def test_missing_id_and_non_mapping(self) -> None:
        assert CODE_MISSING_FIELD in codes(validate_widget_payload({"title": "t"}))
        assert not validate_widget_payload("nope").ok


class TestDashboardValidation:
    def dashboard(self) -> dict[str, object]:
        return {
            "id": "main",
            "title": "Main",
            "columns": 4,
            "widgets": [
                {"id": "a", "title": "A", "metric": "latency", "span": 2},
                {"id": "b", "title": "B", "metric": "latency", "span": 2, "column": 2},
            ],
        }

    def test_valid_dashboard(self) -> None:
        assert validate_dashboard_payload(self.dashboard()).ok

    def test_duplicate_widget(self) -> None:
        payload = self.dashboard()
        widgets = payload["widgets"]
        assert isinstance(widgets, list)
        widgets.append({"id": "a", "title": "A", "metric": "latency"})
        assert CODE_DUPLICATE in codes(validate_dashboard_payload(payload))

    def test_span_exceeds_columns(self) -> None:
        payload = self.dashboard()
        payload["columns"] = 2
        assert CODE_OUT_OF_RANGE in codes(validate_dashboard_payload(payload))

    def test_bad_columns_and_widgets(self) -> None:
        payload = self.dashboard()
        payload["columns"] = 0
        payload["widgets"] = "nope"
        report = validate_dashboard_payload(payload)
        assert CODE_OUT_OF_RANGE in codes(report)
        assert "invalid_type" in codes(report)

    def test_missing_id(self) -> None:
        payload = self.dashboard()
        del payload["id"]
        assert CODE_MISSING_FIELD in codes(validate_dashboard_payload(payload))

    def test_layout_warning_for_moved_widget(self) -> None:
        dashboard = Dashboard(
            dashboard_id="main",
            title="Main",
            columns=2,
            widgets=(
                Widget(widget_id="a", title="A", metric="m", span=2),
                Widget(widget_id="b", title="B", metric="m", column=1),
            ),
        )
        report = validate_dashboard_layout(dashboard)
        assert not report.ok
        assert report.issues[0].code == "warning"
        assert "b" in report.issues[0].path


class TestRequestValidation:
    def test_aggregate_request(self) -> None:
        assert validate_aggregate_request({"series": "latency", "kind": "mean"}).ok
        assert CODE_INVALID_NAME in codes(validate_aggregate_request({"series": "Bad Name"}))
        assert CODE_INVALID_AGGREGATION in codes(
            validate_aggregate_request({"series": "latency", "kind": "mode"})
        )
        assert not validate_aggregate_request(
            {"series": "latency", "kind": "moving-average", "window": 0}
        ).ok
        assert not validate_aggregate_request("nope").ok

    def test_bucket_request(self) -> None:
        assert validate_bucket_request({"series": "latency", "granularity": "day"}).ok
        assert CODE_INVALID_GRANULARITY in codes(
            validate_bucket_request({"series": "latency", "granularity": "hour"})
        )
        assert CODE_INVALID_DATE in codes(
            validate_bucket_request({"series": "latency", "start": "05/01/2026"})
        )
        assert CODE_OUT_OF_RANGE in codes(
            validate_bucket_request(
                {"series": "latency", "start": "2026-02-01", "end": "2026-01-01"}
            )
        )
        assert "invalid_type" in codes(
            validate_bucket_request({"series": "latency", "fill_gaps": "yes"})
        )
        assert not validate_bucket_request([]).ok

    def test_export_request(self) -> None:
        assert validate_export_request({"series": "latency", "format": "csv"}).ok
        assert CODE_INVALID_FORMAT in codes(
            validate_export_request({"series": "latency", "format": "xml"})
        )
        assert CODE_INVALID_NAME in codes(validate_export_request({"series": "Bad Name"}))
        assert not validate_export_request(1).ok


class TestRequireValid:
    def test_require_valid_passes(self) -> None:
        require_valid(validate_sample_payload({"value": 1}), "sample")

    def test_require_valid_raises(self) -> None:
        with pytest.raises(ValueError, match="Invalid sample"):
            require_valid(validate_sample_payload({}), "sample")

    def test_series_name_error(self) -> None:
        assert series_name_error("latency") == ""
        assert "Invalid series name" in series_name_error("Bad Name")
