"""Tests for analytics value models and pure helpers."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from redscribe.v6.analytics.types import (
    MAX_DIMENSIONS,
    AggregateResult,
    AggregationKind,
    BarGeometry,
    BucketGranularity,
    ChartType,
    Dashboard,
    ExportFormat,
    Goal,
    GoalDirection,
    GoalProgress,
    GoalStatus,
    GridPlacement,
    MetricSeries,
    MetricUnit,
    Sample,
    SeriesPoint,
    TimeBucket,
    Widget,
    as_finite_float,
    best_goal_status,
    format_number,
    layout_collisions,
    layout_rows,
    normalize_dimensions,
    parse_date_text,
    parse_dimension_key,
    parse_series_name,
    place_widgets,
    placement_map,
)
from redscribe.v6.foundation.types import canonical_json


def sample(
    sequence: int = 0,
    value: float = 1.0,
    *,
    date: str = "",
    label: str = "",
    dimensions: dict[str, str] | None = None,
) -> Sample:
    return Sample(
        sequence=sequence,
        value=value,
        date=date,
        label=label,
        dimensions={} if dimensions is None else dimensions,
    )


def series(*samples: Sample, name: str = "latency") -> MetricSeries:
    return MetricSeries(name=name, unit=MetricUnit.SECONDS, samples=samples)


class TestNames:
    def test_series_name_is_casefolded(self) -> None:
        assert parse_series_name("  Scan.Duration ") == "scan.duration"

    @pytest.mark.parametrize("raw", ["", "-bad", "has space", "ümlaut", "x" * 65])
    def test_series_name_rejects_invalid(self, raw: str) -> None:
        with pytest.raises(ValueError):
            parse_series_name(raw)

    def test_dimension_key_is_normalized(self) -> None:
        assert parse_dimension_key("Severity") == "severity"

    @pytest.mark.parametrize("raw", ["", "9lives", "bad key", "x" * 33])
    def test_dimension_key_rejects_invalid(self, raw: str) -> None:
        with pytest.raises(ValueError):
            parse_dimension_key(raw)

    def test_parse_date_text(self) -> None:
        assert parse_date_text("2026-02-03").isoformat() == "2026-02-03"

    @pytest.mark.parametrize("raw", ["2026-2-3", "03/02/2026", "2026-02-31", 20260203])
    def test_parse_date_text_rejects_invalid(self, raw: object) -> None:
        with pytest.raises(ValueError):
            parse_date_text(raw)


class TestNumbers:
    def test_as_finite_float_accepts_ints(self) -> None:
        assert as_finite_float(3) == 3.0

    @pytest.mark.parametrize("raw", [True, "3", float("nan"), float("inf"), None])
    def test_as_finite_float_rejects_invalid(self, raw: object) -> None:
        with pytest.raises(ValueError):
            as_finite_float(raw)

    def test_format_number_trims_decimals(self) -> None:
        assert format_number(3.0) == "3"
        assert format_number(3.14159) == "3.14"
        assert format_number(-0.0) == "0"
        assert format_number(float("nan")) == "0"

    def test_normalize_dimensions_sorts_keys(self) -> None:
        assert normalize_dimensions({"tag": " web ", "severity": "high"}) == {
            "severity": "high",
            "tag": "web",
        }
        assert list(normalize_dimensions({"tag": "web", "severity": "high"})) == [
            "severity",
            "tag",
        ]

    def test_normalize_dimensions_rejects_overflow(self) -> None:
        values = {f"key{index}": "value" for index in range(MAX_DIMENSIONS + 1)}
        with pytest.raises(ValueError):
            normalize_dimensions(values)

    def test_normalize_dimensions_rejects_blank_value(self) -> None:
        with pytest.raises(ValueError):
            normalize_dimensions({"severity": "  "})


class TestSample:
    def test_sample_normalizes_fields(self) -> None:
        entry = Sample(
            sequence=2,
            value=4,
            date="2026-01-05",
            label="Mon",
            dimensions={"Tag": "Web"},
        )
        assert entry.value == 4.0
        assert entry.date == "2026-01-05"
        assert entry.dimensions == {"tag": "Web"}
        assert entry.dimension("tag") == "Web"
        assert entry.dimension("missing") is None

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"sequence": -1, "value": 1.0},
            {"sequence": True, "value": 1.0},
            {"sequence": 0, "value": float("nan")},
            {"sequence": 0, "value": 1.0, "date": "nope"},
        ],
    )
    def test_sample_rejects_invalid(self, kwargs: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            Sample(**kwargs)  # type: ignore[arg-type]

    def test_sample_round_trip(self) -> None:
        entry = sample(3, 2.5, date="2026-01-06", dimensions={"severity": "high"})
        assert Sample.from_dict(entry.as_dict()) == entry

    def test_sample_from_dict_rejects_dimensions(self) -> None:
        with pytest.raises(ValueError):
            Sample.from_dict({"sequence": 0, "value": 1, "dimensions": [1, 2]})

    def test_sample_is_frozen(self) -> None:
        entry = sample()
        with pytest.raises(FrozenInstanceError):
            entry.value = 2.0  # type: ignore[misc]


class TestMetricSeries:
    def test_series_validation(self) -> None:
        entry = series(sample(0, 1.0), sample(1, 2.0))
        assert len(entry) == 2
        assert entry.sequences() == (0, 1)
        assert entry.values() == (1.0, 2.0)
        assert entry.first() == sample(0, 1.0)
        assert entry.latest() == sample(1, 2.0)
        assert entry.at(1) == sample(1, 2.0)
        assert entry.at(9) is None
        assert entry.value_range() == (1.0, 2.0)

    def test_empty_series(self) -> None:
        entry = MetricSeries(name="empty")
        assert entry.is_empty
        assert entry.first() is None
        assert entry.latest() is None
        assert entry.value_range() is None
        assert entry.next_sequence() == 0

    def test_series_rejects_non_monotonic(self) -> None:
        with pytest.raises(ValueError):
            series(sample(2, 1.0), sample(1, 2.0))

    def test_series_rejects_duplicate_sequence(self) -> None:
        with pytest.raises(ValueError):
            series(sample(1, 1.0), sample(1, 2.0))

    def test_series_rejects_non_sample(self) -> None:
        with pytest.raises(ValueError):
            MetricSeries(name="bad", samples=(1,))  # type: ignore[arg-type]

    def test_with_sample_appends_and_bumps_revision(self) -> None:
        entry = series(sample(0, 1.0))
        updated = entry.with_sample(sample(1, 2.0))
        assert updated.revision == 2
        assert len(entry) == 1
        assert len(updated) == 2

    def test_with_sample_rejects_stale_sequence(self) -> None:
        with pytest.raises(ValueError):
            series(sample(4, 1.0)).with_sample(sample(4, 2.0))

    def test_record_uses_next_sequence(self) -> None:
        entry = series(sample(0, 1.0), sample(1, 2.0))
        updated = entry.record(3.0, date="2026-01-07", dimensions={"tag": "web"})
        assert updated.latest() == sample(
            2,
            3.0,
            date="2026-01-07",
            dimensions={"tag": "web"},
        )

    def test_window_returns_tail(self) -> None:
        entry = series(sample(0, 1.0), sample(1, 2.0), sample(2, 3.0))
        assert entry.window(2).sequences() == (1, 2)
        with pytest.raises(ValueError):
            entry.window(0)

    def test_dimension_helpers(self) -> None:
        entry = series(
            sample(0, 1.0, dimensions={"severity": "high", "tag": "web"}),
            sample(1, 2.0, dimensions={"severity": "low"}),
            sample(2, 3.0),
        )
        assert entry.dimension_keys() == ("severity", "tag")
        assert entry.dimension_values("severity") == ("high", "low")
        filtered = entry.filter_dimension("severity", "high")
        assert filtered.sequences() == (0,)

    def test_unit_and_revision_helpers(self) -> None:
        entry = series(sample(0, 1.0))
        assert entry.with_unit("count").unit is MetricUnit.COUNT
        assert entry.with_revision(7).revision == 7
        assert entry.checksum() == entry.checksum()
        assert len(entry.checksum()) == 64

    def test_series_round_trip(self) -> None:
        entry = series(sample(0, 1.0, date="2026-01-05", dimensions={"tag": "web"}))
        assert MetricSeries.from_dict(entry.as_dict()) == entry

    def test_series_from_dict_rejects_samples(self) -> None:
        with pytest.raises(ValueError):
            MetricSeries.from_dict({"name": "x", "samples": "nope"})

    def test_series_canonical_json_is_stable(self) -> None:
        entry = series(sample(0, 1.0), sample(1, 2.0))
        assert canonical_json(entry) == canonical_json(entry.as_dict())

    def test_series_is_frozen(self) -> None:
        entry = series()
        with pytest.raises(FrozenInstanceError):
            entry.name = "other"  # type: ignore[misc]


class TestEnums:
    @pytest.mark.parametrize(
        ("enum", "text"),
        [
            (MetricUnit, "COUNT"),
            (AggregationKind, "Moving_Average"),
            (BucketGranularity, "WEEK"),
            (GoalDirection, "Decrease"),
            (GoalStatus, "at_risk"),
            (ChartType, "Sparkline"),
            (ExportFormat, "CSV"),
        ],
    )
    def test_parse_accepts_case_variants(self, enum: type, text: str) -> None:
        member = enum.parse(text)  # type: ignore[attr-defined]
        assert member.value == text.strip().casefold().replace("_", "-")

    @pytest.mark.parametrize(
        "enum",
        [
            MetricUnit,
            AggregationKind,
            BucketGranularity,
            GoalDirection,
            GoalStatus,
            ChartType,
            ExportFormat,
        ],
    )
    def test_parse_rejects_unknown(self, enum: type) -> None:
        with pytest.raises(ValueError):
            enum.parse("definitely-not-a-member")  # type: ignore[attr-defined]

    def test_aggregation_properties(self) -> None:
        assert AggregationKind.MOVING_AVERAGE.windowed
        assert AggregationKind.MOVING_AVERAGE.requires_window
        assert not AggregationKind.MEAN.windowed
        assert AggregationKind.P99.percentile == 99
        assert AggregationKind.MEAN.percentile is None

    def test_goal_status_rank(self) -> None:
        assert GoalStatus.MET.rank > GoalStatus.ON_TRACK.rank
        assert GoalStatus.ON_TRACK.rank > GoalStatus.AT_RISK.rank
        assert GoalStatus.AT_RISK.rank > GoalStatus.OFF_TRACK.rank
        assert best_goal_status([]) is GoalStatus.OFF_TRACK
        assert best_goal_status([GoalStatus.AT_RISK, GoalStatus.MET]) is GoalStatus.MET

    def test_chart_uses_geometry(self) -> None:
        assert ChartType.BAR.uses_geometry
        assert not ChartType.STAT.uses_geometry


class TestGoalProgress:
    def test_increase_goal_statuses(self) -> None:
        goal = Goal(goal_id="g1", metric="findings", target=100)
        assert goal.progress(120).status is GoalStatus.MET
        assert goal.progress(90).status is GoalStatus.ON_TRACK
        assert goal.progress(50).status is GoalStatus.AT_RISK
        assert goal.progress(10).status is GoalStatus.OFF_TRACK
        assert goal.progress(90).remaining == pytest.approx(10)
        assert goal.progress(120).progress == 1.0

    def test_decrease_goal_statuses(self) -> None:
        goal = Goal(
            goal_id="g2",
            metric="tickets",
            target=5,
            direction=GoalDirection.DECREASE,
        )
        assert goal.progress(4).status is GoalStatus.MET
        assert goal.progress(5).status is GoalStatus.MET
        assert goal.progress(6).status is GoalStatus.ON_TRACK
        assert goal.progress(10).status is GoalStatus.AT_RISK
        assert goal.progress(20).status is GoalStatus.OFF_TRACK
        assert goal.progress(20).remaining == pytest.approx(15)

    def test_goal_rejects_invalid(self) -> None:
        with pytest.raises(ValueError):
            Goal(goal_id="g", metric="m", target=0)
        with pytest.raises(ValueError):
            Goal(goal_id="g", metric="m", target=1, warning_ratio=0)
        with pytest.raises(ValueError):
            Goal(goal_id="Bad Id", metric="m", target=1)

    def test_goal_round_trip(self) -> None:
        goal = Goal(goal_id="g1", metric="findings", target=3, title="Triage")
        assert Goal.from_dict(goal.as_dict()) == goal

    def test_goal_progress_dict(self) -> None:
        progress = Goal(goal_id="g1", metric="m", target=10).progress(5)
        payload = progress.as_dict()
        assert payload["status"] == "at-risk"
        assert payload["achieved"] is False
        assert GoalProgress.from_goal(Goal(goal_id="g1", metric="m", target=1), 1).achieved


class TestWidgetsAndGrid:
    def test_widget_validation(self) -> None:
        widget = Widget(widget_id="w-1", title="  Chart  ", metric="Latency", span=2)
        assert widget.title == "Chart"
        assert widget.metric == "latency"
        assert widget.key == (0, 0, "w-1")

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"widget_id": "Bad Id", "title": "t", "metric": "m"},
            {"widget_id": "w", "title": " ", "metric": "m"},
            {"widget_id": "w", "title": "t", "metric": "m", "span": 0},
            {"widget_id": "w", "title": "t", "metric": "m", "span": 13},
            {"widget_id": "w", "title": "t", "metric": "m", "row": -1},
            {"widget_id": "w", "title": "t", "metric": "m", "column": 12},
            {"widget_id": "w", "title": "t", "metric": "m", "limit": 0},
        ],
    )
    def test_widget_rejects_invalid(self, kwargs: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            Widget(**kwargs)  # type: ignore[arg-type]

    def test_widget_copy_helpers(self) -> None:
        widget = Widget(widget_id="w", title="t", metric="m")
        assert widget.with_position(2, 3).key == (2, 3, "w")
        assert widget.with_span(4).span == 4
        assert widget.with_chart("donut").chart is ChartType.DONUT
        assert Widget.from_dict(widget.as_dict()) == widget

    def test_place_widgets_keeps_free_positions(self) -> None:
        widgets = (
            Widget(widget_id="a", title="A", metric="m", span=2),
            Widget(widget_id="b", title="B", metric="m", span=1, column=2),
        )
        placements = place_widgets(widgets, 4)
        assert placements == (
            GridPlacement(widget_id="a", row=0, column=0, span=2),
            GridPlacement(widget_id="b", row=0, column=2, span=1),
        )
        assert layout_rows(placements) == 1
        assert layout_collisions(placements) == ()

    def test_place_widgets_moves_collisions(self) -> None:
        widgets = (
            Widget(widget_id="a", title="A", metric="m", span=2),
            Widget(widget_id="b", title="B", metric="m", span=1, column=1),
            Widget(widget_id="c", title="C", metric="m", span=4),
        )
        placements = place_widgets(widgets, 4)
        by_id = placement_map(placements)
        assert by_id["b"].moved
        assert by_id["b"].column == 2
        assert by_id["c"].row == 1
        assert layout_rows(placements) == 2
        assert layout_collisions(placements) == ()

    def test_place_widgets_clamps_span(self) -> None:
        widget = Widget(widget_id="a", title="A", metric="m", span=8)
        placements = place_widgets((widget,), 2)
        assert placements[0].span == 2
        assert placements[0].cells() == ((0, 0), (0, 1))

    def test_place_widgets_rejects_duplicates(self) -> None:
        widget = Widget(widget_id="a", title="A", metric="m")
        with pytest.raises(ValueError):
            place_widgets((widget, widget), 2)

    def test_place_widgets_rejects_bad_columns(self) -> None:
        with pytest.raises(ValueError):
            place_widgets((), 0)


class TestDashboard:
    def test_dashboard_validation(self) -> None:
        dashboard = Dashboard(
            dashboard_id="main",
            title="Main",
            columns=2,
            widgets=(Widget(widget_id="a", title="A", metric="m"),),
        )
        assert dashboard.rows() == 1
        assert dashboard.widget("a") is not None
        assert dashboard.widget("missing") is None

    def test_dashboard_rejects_duplicate_widgets(self) -> None:
        widget = Widget(widget_id="a", title="A", metric="m")
        with pytest.raises(ValueError):
            Dashboard(dashboard_id="main", title="Main", widgets=(widget, widget))

    def test_dashboard_rejects_bad_columns(self) -> None:
        with pytest.raises(ValueError):
            Dashboard(dashboard_id="main", title="Main", columns=0)

    def test_dashboard_widget_mutations(self) -> None:
        dashboard = Dashboard(dashboard_id="main", title="Main")
        widget = Widget(widget_id="a", title="A", metric="m")
        added = dashboard.with_widget(widget)
        assert added.revision == 2
        moved = added.moved_widget("a", 1, 2)
        assert moved.widget("a").key == (1, 2, "a")
        resized = moved.resized_widget("a", 2)
        assert resized.widget("a").span == 2
        removed = resized.without_widget("a")
        assert removed.widgets == ()
        with pytest.raises(KeyError):
            removed.moved_widget("a", 0, 0)

    def test_dashboard_round_trip(self) -> None:
        dashboard = Dashboard(
            dashboard_id="main",
            title="Main",
            widgets=(Widget(widget_id="a", title="A", metric="m"),),
        )
        assert Dashboard.from_dict(dashboard.as_dict()) == dashboard

    def test_dashboard_from_dict_rejects_widgets(self) -> None:
        with pytest.raises(ValueError):
            Dashboard.from_dict({"id": "main", "title": "Main", "widgets": "x"})


class TestGeometryModels:
    def test_bar_geometry_dict(self) -> None:
        geometry = BarGeometry(bars=(), width=10, height=10, max_value=0, baseline=5)
        assert geometry.as_dict()["kind"] == "bar"

    def test_aggregate_result_validation(self) -> None:
        result = AggregateResult(
            series="latency",
            kind="mean",
            value=2,
            count=3,
            points=(SeriesPoint(sequence=0, value=1.0),),
        )
        assert result.count == 3
        assert result.as_dict()["kind"] == "mean"
        assert not result.is_empty
        with pytest.raises(ValueError):
            AggregateResult(series="latency", kind="mean", value=1, count=-1)

    def test_time_bucket_validation(self) -> None:
        bucket = TimeBucket(
            key="2026-01-05",
            start="2026-01-05",
            end="2026-01-05",
            count=1,
            total=2.0,
            mean=2.0,
            minimum=2.0,
            maximum=2.0,
        )
        assert not bucket.is_empty
        assert bucket.as_dict()["filled"] is False
        with pytest.raises(ValueError):
            TimeBucket(
                key="",
                start="2026-01-05",
                end="2026-01-05",
                count=0,
                total=0,
                mean=0,
                minimum=0,
                maximum=0,
            )
