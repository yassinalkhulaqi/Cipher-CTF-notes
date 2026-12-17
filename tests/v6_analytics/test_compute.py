"""Tests for aggregations, buckets, chart geometry and exports."""

from __future__ import annotations

from datetime import date

import pytest

from redscribe.v6.analytics.aggregate import (
    aggregate,
    aggregate_many,
    aggregate_series,
    cumulative_sum,
    group_by,
    group_counts,
    group_value,
    mean,
    median,
    min_max_scale,
    moving_average,
    normalize_window,
    outliers,
    percentile,
    rate_of_change,
    sorted_values,
    stddev,
    summary,
    total,
    unassigned_label,
    z_scores,
)
from redscribe.v6.analytics.aggregate import (
    maximum as max_value,
)
from redscribe.v6.analytics.aggregate import (
    minimum as min_value,
)
from redscribe.v6.analytics.buckets import (
    advance,
    bucket_dates,
    bucket_end,
    bucket_key,
    bucket_keys,
    bucket_series,
    bucket_start,
    bucket_totals,
    densify,
    gap_keys,
)
from redscribe.v6.analytics.charts import (
    bar_geometry,
    chart_extent,
    donut_geometry,
    geometry_for,
    keys_for,
    line_geometry,
    path_from_points,
    point_count,
    polar_point,
    ring_segment_path,
    sparkline_geometry,
)
from redscribe.v6.analytics.exports import (
    aggregate_row,
    bucket_rows,
    escape_csv,
    export_aggregate,
    export_buckets,
    export_groups,
    export_series,
    group_rows,
    parse_csv,
    rows_to_csv,
    series_columns,
    series_rows,
    to_csv,
    to_json,
)
from redscribe.v6.analytics.types import (
    AggregationKind,
    ExportFormat,
    MetricSeries,
    MetricUnit,
    Sample,
)


def series(*values: float, name: str = "latency") -> MetricSeries:
    samples = tuple(
        Sample(sequence=index, value=value, date=f"2026-01-{5 + index:02d}")
        for index, value in enumerate(values)
    )
    return MetricSeries(name=name, unit=MetricUnit.SECONDS, samples=samples)


def dimensioned_series() -> MetricSeries:
    return MetricSeries(
        name="findings",
        samples=(
            Sample(sequence=0, value=1, date="2026-01-05", dimensions={"severity": "low"}),
            Sample(sequence=1, value=3, date="2026-01-05", dimensions={"severity": "high"}),
            Sample(sequence=2, value=5, date="2026-01-07", dimensions={"severity": "high"}),
            Sample(sequence=3, value=7, date="2026-01-08"),
        ),
    )


class TestAggregate:
    def test_basic_reductions(self) -> None:
        entry = series(1, 2, 3, 4)
        assert total(entry.values()) == 10
        assert mean(entry.values()) == pytest.approx(2.5)
        assert median(entry.values()) == pytest.approx(2.5)
        assert min_value(entry.values()) == 1
        assert max_value(entry.values()) == 4
        assert stddev(entry.values()) == pytest.approx(1.118033988749895)

    def test_empty_reductions(self) -> None:
        assert total(()) == 0
        assert mean(()) == 0
        assert median(()) == 0
        assert min_value(()) == 0
        assert max_value(()) == 0
        assert stddev(()) == 0
        assert percentile((), 90) == 0

    def test_percentiles_interpolate(self) -> None:
        values = (1, 2, 3, 4, 5)
        assert percentile(values, 0) == 1
        assert percentile(values, 100) == 5
        assert percentile(values, 50) == 3
        assert percentile(values, 25) == pytest.approx(2)
        assert percentile(values, 90) == pytest.approx(4.6)
        with pytest.raises(ValueError):
            percentile(values, 101)

    def test_sorted_values_rejects_bad(self) -> None:
        with pytest.raises(ValueError):
            sorted_values((1, "x"))  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("kind", "expected"),
        [
            (AggregationKind.COUNT, 4.0),
            (AggregationKind.SUM, 10.0),
            (AggregationKind.MEAN, 2.5),
            (AggregationKind.MEDIAN, 2.5),
            (AggregationKind.MIN, 1.0),
            (AggregationKind.MAX, 4.0),
            (AggregationKind.P50, 2.5),
            (AggregationKind.STDDEV, 1.118033988749895),
        ],
    )
    def test_aggregate_kinds(self, kind: AggregationKind, expected: float) -> None:
        result = aggregate(series(1, 2, 3, 4), kind)
        assert result.value == pytest.approx(expected)
        assert result.count == 4
        assert result.points == ()

    def test_moving_average(self) -> None:
        points = moving_average(series(1, 2, 3, 4), 3)
        assert tuple(point.sequence for point in points) == (2, 3)
        assert tuple(point.value for point in points) == pytest.approx((2.0, 3.0))
        result = aggregate(series(1, 2, 3, 4), AggregationKind.MOVING_AVERAGE, window=2)
        assert result.window == 2
        assert result.value == pytest.approx(3.5)
        assert result.count == 3

    def test_moving_average_short_series(self) -> None:
        assert moving_average(series(1), 3) == ()

    def test_rate_of_change(self) -> None:
        points = rate_of_change(series(10, 15, 12))
        assert tuple(point.value for point in points) == pytest.approx((0.5, -0.2))
        assert points[0].sequence == 1
        assert rate_of_change(series(0, 5))[0].value == 0

    def test_cumulative_sum(self) -> None:
        points = cumulative_sum(series(1, 2, 3))
        assert tuple(point.value for point in points) == (1, 3, 6)
        result = aggregate(series(1, 2, 3), AggregationKind.CUMULATIVE_SUM)
        assert result.value == 6
        assert result.count == 3

    def test_window_validation(self) -> None:
        assert normalize_window(2) == 2
        with pytest.raises(ValueError):
            normalize_window(0)
        with pytest.raises(ValueError):
            normalize_window(1000)

    def test_aggregate_many_and_series(self) -> None:
        results = aggregate_many(series(1, 2), ("count", "sum"))
        assert tuple(result.kind for result in results) == (
            AggregationKind.COUNT,
            AggregationKind.SUM,
        )
        assert aggregate_series(series(1, 2), "max") == 2

    def test_aggregate_rejects_non_series(self) -> None:
        with pytest.raises(ValueError):
            aggregate("nope")  # type: ignore[arg-type]

    def test_summary(self) -> None:
        stats = summary(series(1, 2, 3, 4))
        assert stats.count == 4
        assert stats.total == 10
        assert stats.p50 == pytest.approx(2.5)
        assert stats.p99 == pytest.approx(3.97)
        assert stats.as_dict()["min"] == 1

    def test_group_by(self) -> None:
        result = group_by(dimensioned_series(), "severity")
        assert result.dimension == "severity"
        assert tuple(group.value for group in result.groups) == ("high", "low")
        assert result.group("high").count == 2
        assert result.group("high").total == 8
        assert result.group("missing") is None
        assert result.unassigned == 1
        assert result.count == 4
        assert group_counts(dimensioned_series(), "severity") == (("high", 2), ("low", 1))
        assert group_value(result, "low") == 1
        assert group_value(result, "missing") == 0
        assert unassigned_label() == "__unassigned__"

    def test_scaling_helpers(self) -> None:
        assert min_max_scale((2, 4, 6)) == (0, 0.5, 1)
        assert min_max_scale((3, 3)) == (0, 0)
        assert min_max_scale(()) == ()
        assert z_scores((1, 1, 1)) == (0, 0, 0)
        assert z_scores((1, 2, 3))[1] == pytest.approx(0)
        assert outliers((0, 0, 0, 0, 0, 100)) == (5,)


class TestBuckets:
    def test_bucket_helpers(self) -> None:
        day = date(2026, 1, 7)
        assert bucket_start(day, "day") == day
        assert bucket_end(day, "day") == day
        assert bucket_start(day, "week") == date(2026, 1, 5)
        assert bucket_end(day, "week") == date(2026, 1, 11)
        assert bucket_start(day, "month") == date(2026, 1, 1)
        assert bucket_end(day, "month") == date(2026, 1, 31)
        assert bucket_key(day, "day") == "2026-01-07"
        assert bucket_key(day, "week") == "2026-W02"
        assert bucket_key(day, "month") == "2026-01"

    def test_advance_across_boundaries(self) -> None:
        assert advance(date(2026, 1, 31), "day") == date(2026, 2, 1)
        assert advance(date(2026, 1, 7), "week") == date(2026, 1, 12)
        assert advance(date(2026, 12, 7), "month") == date(2027, 1, 1)

    def test_bucket_dates(self) -> None:
        assert bucket_dates(date(2026, 1, 5), date(2026, 1, 7), "day") == (
            date(2026, 1, 5),
            date(2026, 1, 6),
            date(2026, 1, 7),
        )
        with pytest.raises(ValueError):
            bucket_dates(date(2026, 1, 7), date(2026, 1, 5), "day")

    def test_bucket_series_fills_gaps(self) -> None:
        result = bucket_series(dimensioned_series(), "day")
        assert result.start == "2026-01-05"
        assert result.end == "2026-01-08"
        assert tuple(bucket.key for bucket in result.buckets) == (
            "2026-01-05",
            "2026-01-06",
            "2026-01-07",
            "2026-01-08",
        )
        assert result.buckets[1].filled
        assert result.count == 4
        assert result.total == 16
        assert gap_keys(result) == ("2026-01-06",)
        assert result.bucket("2026-01-05").count == 2

    def test_bucket_series_without_gaps(self) -> None:
        result = bucket_series(dimensioned_series(), "day", fill_gaps=False)
        assert tuple(bucket.key for bucket in result.buckets) == (
            "2026-01-05",
            "2026-01-07",
            "2026-01-08",
        )

    def test_bucket_series_explicit_range(self) -> None:
        result = bucket_series(
            dimensioned_series(),
            "day",
            start="2026-01-04",
            end="2026-01-06",
        )
        assert tuple(bucket.key for bucket in result.buckets) == (
            "2026-01-04",
            "2026-01-05",
            "2026-01-06",
        )
        assert result.buckets[0].filled
        assert result.buckets[1].count == 2

    def test_bucket_series_month(self) -> None:
        result = bucket_series(dimensioned_series(), "month")
        assert tuple(bucket.key for bucket in result.buckets) == ("2026-01",)
        assert result.buckets[0].count == 4

    def test_bucket_series_requires_dates(self) -> None:
        undated = MetricSeries(name="x", samples=(Sample(sequence=0, value=1),))
        with pytest.raises(ValueError):
            bucket_series(undated)

    def test_bucket_series_empty(self) -> None:
        empty = MetricSeries(name="x")
        with pytest.raises(ValueError):
            bucket_series(empty)
        result = bucket_series(empty, start="2026-01-01", end="2026-01-02")
        assert len(result.buckets) == 2
        assert all(bucket.filled for bucket in result.buckets)

    def test_bucket_series_rejects_bad_range(self) -> None:
        with pytest.raises(ValueError):
            bucket_series(dimensioned_series(), start="2026-02-01", end="2026-01-01")

    def test_bucket_helpers_on_series(self) -> None:
        assert bucket_keys(dimensioned_series()) == (
            "2026-01-05",
            "2026-01-06",
            "2026-01-07",
            "2026-01-08",
        )
        assert bucket_totals(dimensioned_series()) == (4, 0, 5, 7)
        dense = densify(dimensioned_series())
        assert dense.sequences() == (0, 1, 2, 3)
        assert dense.values() == (4, 0, 5, 7)
        assert dense.samples[1].label == "gap"


class TestCharts:
    def test_bar_geometry(self) -> None:
        geometry = bar_geometry((1, 2, 3), width=100, height=50, padding=5, gap=2)
        assert len(geometry.bars) == 3
        assert geometry.width == 100
        assert geometry.max_value == 3
        assert geometry.bars[0].ratio == pytest.approx(1 / 3)
        assert geometry.bars[2].height == pytest.approx(40)
        assert geometry.bars[2].y == pytest.approx(5)
        assert geometry.baseline == pytest.approx(45)

    def test_bar_geometry_negative(self) -> None:
        geometry = bar_geometry((-2, 2), width=100, height=50)
        assert geometry.bars[0].y > geometry.bars[1].y
        assert geometry.bars[0].y == pytest.approx(geometry.baseline)
        assert geometry.bars[1].y + geometry.bars[1].height == pytest.approx(geometry.baseline)

    def test_bar_geometry_empty(self) -> None:
        geometry = bar_geometry((), width=10, height=10, padding=1)
        assert geometry.bars == ()
        assert geometry.baseline == 5

    def test_bar_geometry_keys(self) -> None:
        geometry = bar_geometry((1, 2), keys=("a", "b"))
        assert tuple(bar.key for bar in geometry.bars) == ("a", "b")
        geometry = bar_geometry((1, 2), keys=("only",))
        assert tuple(bar.key for bar in geometry.bars) == ("0", "1")

    def test_bar_geometry_rejects_bad_size(self) -> None:
        with pytest.raises(ValueError):
            bar_geometry((1,), width=0)
        with pytest.raises(ValueError):
            bar_geometry((1,), padding=100)

    def test_line_geometry(self) -> None:
        geometry = line_geometry((0, 5, 10), width=110, height=50, padding=5)
        assert geometry.points[0].x == 5
        assert geometry.points[1].x == 55
        assert geometry.points[2].x == 105
        assert geometry.points[2].y == pytest.approx(5)
        assert geometry.path.startswith("M ")
        assert geometry.min_value == 0
        assert geometry.max_value == 10

    def test_line_geometry_single_point(self) -> None:
        geometry = line_geometry((4,), width=100, height=50)
        assert geometry.points[0].x == 50

    def test_line_geometry_constant(self) -> None:
        geometry = line_geometry((4, 4), width=100, height=50, padding=10)
        assert geometry.points[0].y == geometry.points[1].y

    def test_sparkline_geometry(self) -> None:
        geometry = sparkline_geometry((1, 3, 2))
        assert geometry.width == 120
        assert geometry.height == 28
        assert len(geometry.points) == 3

    def test_path_from_points(self) -> None:
        assert path_from_points(()) == ""
        geometry = line_geometry((1, 2), width=10, height=10, padding=1)
        assert path_from_points(geometry.points) == geometry.path

    def test_donut_geometry(self) -> None:
        geometry = donut_geometry((1, 1, 4), labels=("a", "b", "c"), radius=40, thickness=10)
        assert geometry.total == 6
        assert tuple(arc.ratio for arc in geometry.arcs) == pytest.approx((1 / 6, 1 / 6, 2 / 3))
        assert geometry.arcs[0].start_angle == -90
        assert geometry.arcs[-1].end_angle == pytest.approx(270)
        assert all(arc.path for arc in geometry.arcs)
        assert geometry.arcs[2].large_arc

    def test_donut_geometry_zero_and_full(self) -> None:
        geometry = donut_geometry((0, 0))
        assert geometry.total == 0
        assert all(arc.path == "" for arc in geometry.arcs)
        full = donut_geometry((5,), radius=20, thickness=5)
        assert full.arcs[0].path.startswith("M ")
        assert full.arcs[0].path.count("A") == 4

    def test_donut_rejects_invalid(self) -> None:
        with pytest.raises(ValueError):
            donut_geometry((-1,))
        with pytest.raises(ValueError):
            donut_geometry((1,), radius=10, thickness=10)

    def test_polar_point(self) -> None:
        x, y = polar_point(0, 0, 10, 0)
        assert (x, y) == pytest.approx((10, 0))
        x, y = polar_point(0, 0, 10, 90)
        assert (x, y) == pytest.approx((0, 10), abs=1e-9)

    def test_ring_segment_path(self) -> None:
        path = ring_segment_path(50, 50, 20, 10, 0, 90)
        assert path.startswith("M ")
        assert path.endswith("Z")
        with pytest.raises(ValueError):
            ring_segment_path(0, 0, 10, 10, 0, 90)

    def test_geometry_for_dispatch(self) -> None:
        assert geometry_for("bar", (1,)).as_dict()["kind"] == "bar"
        assert geometry_for("line", (1,)).as_dict()["kind"] == "line"
        assert geometry_for("sparkline", (1,)).as_dict()["kind"] == "sparkline"
        assert geometry_for("donut", (1,)).as_dict()["kind"] == "donut"
        with pytest.raises(ValueError):
            geometry_for("stat", (1,))

    def test_keys_for(self) -> None:
        entry = MetricSeries(
            name="x",
            samples=(Sample(sequence=0, value=1), Sample(sequence=1, value=2, label="b")),
        )
        assert keys_for(entry) == ("0", "b")

    def test_extent_and_count(self) -> None:
        assert chart_extent(bar_geometry((1, 2))) == (0, 2)
        assert chart_extent(line_geometry((1, 2))) == (0, 2)
        assert chart_extent(donut_geometry((1, 2))) == (0, 3)
        assert point_count(bar_geometry((1, 2))) == 2
        assert point_count(donut_geometry((1, 2))) == 2
        assert point_count(line_geometry((1, 2))) == 2


class TestExports:
    def test_series_rows_and_columns(self) -> None:
        entry = dimensioned_series()
        assert series_columns(entry) == ("sequence", "date", "value", "label", "severity")
        rows = series_rows(entry)
        assert rows[0]["severity"] == "low"
        assert rows[3]["severity"] == ""

    def test_to_csv(self) -> None:
        text = to_csv(dimensioned_series())
        lines = text.splitlines()
        assert lines[0] == "sequence,date,value,label,severity"
        assert lines[1] == "0,2026-01-05,1.0,,low"
        assert text.endswith("\n")

    def test_escape_csv(self) -> None:
        assert escape_csv("plain") == "plain"
        assert escape_csv("a,b") == '"a,b"'
        assert escape_csv('say "hi"') == '"say ""hi"""'
        assert escape_csv(None) == ""

    def test_rows_to_csv_with_missing_column(self) -> None:
        assert rows_to_csv(({"b": 1},), ("a", "b")) == "a,b\n,1\n"

    def test_to_json_is_canonical(self) -> None:
        entry = dimensioned_series()
        assert to_json(entry).startswith('{"description":"","name":"findings"')

    def test_export_series(self) -> None:
        entry = dimensioned_series()
        assert export_series(entry, "csv") == to_csv(entry)
        assert export_series(entry, ExportFormat.JSON) == to_json(entry)

    def test_parse_csv_round_trip(self) -> None:
        text = 'a,b\n1,"x,y"\n2,"say ""hi"""\n'
        rows = parse_csv(text)
        assert rows[0] == {"a": "1", "b": "x,y"}
        assert rows[1]["b"] == 'say "hi"'
        assert parse_csv("") == ()
        assert parse_csv("\n\n") == ()

    def test_parse_csv_rejects_width(self) -> None:
        with pytest.raises(ValueError):
            parse_csv("a,b\n1\n")

    def test_aggregate_export(self) -> None:
        result = aggregate(series(1, 2, 3), "mean")
        row = aggregate_row(result)
        assert row["value"] == 2
        assert export_aggregate(result, "csv").splitlines()[0] == ("series,kind,value,count,window")
        assert export_aggregate(result, "json").startswith("{")

    def test_bucket_export(self) -> None:
        result = bucket_series(dimensioned_series(), "day")
        rows = bucket_rows(result)
        assert rows[0]["key"] == "2026-01-05"
        assert export_buckets(result, "csv").splitlines()[0].startswith("key,start,end")
        assert export_buckets(result, "json").startswith("{")
        empty = bucket_series(MetricSeries(name="x"), start="2026-01-01", end="2026-01-01")
        assert export_buckets(empty, "csv").startswith("key,start,end")

    def test_group_export(self) -> None:
        result = group_by(dimensioned_series(), "severity")
        rows = group_rows(result)
        assert rows[0]["value"] == "high"
        assert export_groups(result, "csv").splitlines()[0] == (
            "dimension,value,count,total,mean,min,max"
        )
        assert export_groups(result, "json").startswith("{")
