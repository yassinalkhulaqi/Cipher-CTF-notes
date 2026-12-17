"""Deterministic aggregations over metric series.

Every function is pure: it reads a :class:`MetricSeries` and returns fresh
immutable values. Percentiles use linear interpolation between order
statistics, standard deviation is the population form (``ddof=0``) and windowed
aggregations emit one point per completed window, anchored to the sequence of
the window's final sample.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence

from redscribe.v6.analytics.types import (
    DEFAULT_MOVING_WINDOW,
    MAX_MOVING_WINDOW,
    UNASSIGNED_DIMENSION,
    AggregateResult,
    AggregationKind,
    GroupResult,
    GroupSummary,
    MetricSeries,
    SeriesPoint,
    SeriesStats,
    as_finite_float,
    parse_dimension_key,
)


def values_of(series: MetricSeries) -> tuple[float, ...]:
    """Return the sample values of a series."""
    return series.values()


def sorted_values(values: Iterable[float]) -> tuple[float, ...]:
    """Validate and sort numeric values."""
    entries = [as_finite_float(value, "Aggregation value") for value in values]
    entries.sort()
    return tuple(entries)


def total(values: Sequence[float]) -> float:
    """Return the sum of values."""
    return float(sum(as_finite_float(value, "Aggregation value") for value in values))


def mean(values: Sequence[float]) -> float:
    """Return the arithmetic mean, or zero for an empty sequence."""
    entries = [as_finite_float(value, "Aggregation value") for value in values]
    return 0.0 if not entries else math.fsum(entries) / len(entries)


def median(values: Sequence[float]) -> float:
    """Return the median with linear interpolation for even counts."""
    return percentile(values, 50)


def percentile(values: Sequence[float], rank: float) -> float:
    """Return a linearly interpolated percentile for a rank in ``[0, 100]``."""
    score = as_finite_float(rank, "Percentile rank")
    if not 0 <= score <= 100:
        raise ValueError("Percentile rank must be between 0 and 100")
    entries = sorted_values(values)
    if not entries:
        return 0.0
    if score <= 0:
        return entries[0]
    if score >= 100:
        return entries[-1]
    position = (len(entries) - 1) * score / 100
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return entries[lower]
    weight = position - lower
    return entries[lower] * (1 - weight) + entries[upper] * weight


def stddev(values: Sequence[float]) -> float:
    """Return the population standard deviation."""
    entries = [as_finite_float(value, "Aggregation value") for value in values]
    if not entries:
        return 0.0
    average = math.fsum(entries) / len(entries)
    variance = math.fsum((entry - average) ** 2 for entry in entries) / len(entries)
    return math.sqrt(variance)


def minimum(values: Sequence[float]) -> float:
    """Return the smallest value, or zero for an empty sequence."""
    entries = sorted_values(values)
    return 0.0 if not entries else entries[0]


def maximum(values: Sequence[float]) -> float:
    """Return the largest value, or zero for an empty sequence."""
    entries = sorted_values(values)
    return 0.0 if not entries else entries[-1]


def normalize_window(window: int) -> int:
    """Validate a moving window size."""
    if not isinstance(window, int) or isinstance(window, bool) or window < 1:
        raise ValueError("Window must be a positive integer")
    if window > MAX_MOVING_WINDOW:
        raise ValueError(f"Window cannot exceed {MAX_MOVING_WINDOW}")
    return window


def moving_average(
    series: MetricSeries,
    window: int = DEFAULT_MOVING_WINDOW,
) -> tuple[SeriesPoint, ...]:
    """Return a trailing moving average, one point per completed window."""
    size = normalize_window(window)
    values = series.values()
    if size > len(values):
        return ()
    points: list[SeriesPoint] = []
    running = math.fsum(values[:size])
    points.append(SeriesPoint(sequence=series.samples[size - 1].sequence, value=running / size))
    for index in range(size, len(values)):
        running += values[index] - values[index - size]
        points.append(SeriesPoint(sequence=series.samples[index].sequence, value=running / size))
    return tuple(points)


def rate_of_change(series: MetricSeries) -> tuple[SeriesPoint, ...]:
    """Return the relative change between consecutive samples."""
    points: list[SeriesPoint] = []
    values = series.values()
    for index in range(1, len(values)):
        previous = values[index - 1]
        current = values[index]
        change = 0.0 if previous == 0 else (current - previous) / abs(previous)
        points.append(SeriesPoint(sequence=series.samples[index].sequence, value=change))
    return tuple(points)


def cumulative_sum(series: MetricSeries) -> tuple[SeriesPoint, ...]:
    """Return the running total anchored to each sample sequence."""
    points: list[SeriesPoint] = []
    running = 0.0
    for sample in series.samples:
        running += sample.value
        points.append(SeriesPoint(sequence=sample.sequence, value=running))
    return tuple(points)


def aggregate(
    series: MetricSeries,
    kind: AggregationKind | str = AggregationKind.MEAN,
    *,
    window: int = DEFAULT_MOVING_WINDOW,
) -> AggregateResult:
    """Reduce a series with one aggregation kind."""
    if not isinstance(series, MetricSeries):
        raise ValueError("Aggregate input must be a MetricSeries")
    resolved = AggregationKind.parse(kind)
    values = series.values()
    if resolved is AggregationKind.COUNT:
        return AggregateResult(
            series=series.name,
            kind=resolved,
            value=float(len(values)),
            count=len(values),
        )
    if resolved is AggregationKind.SUM:
        return AggregateResult(
            series=series.name,
            kind=resolved,
            value=total(values),
            count=len(values),
        )
    if resolved is AggregationKind.MEAN:
        return AggregateResult(
            series=series.name,
            kind=resolved,
            value=mean(values),
            count=len(values),
        )
    if resolved is AggregationKind.MEDIAN:
        return AggregateResult(
            series=series.name,
            kind=resolved,
            value=median(values),
            count=len(values),
        )
    if resolved is AggregationKind.MIN:
        return AggregateResult(
            series=series.name,
            kind=resolved,
            value=minimum(values),
            count=len(values),
        )
    if resolved is AggregationKind.MAX:
        return AggregateResult(
            series=series.name,
            kind=resolved,
            value=maximum(values),
            count=len(values),
        )
    if resolved is AggregationKind.STDDEV:
        return AggregateResult(
            series=series.name,
            kind=resolved,
            value=stddev(values),
            count=len(values),
        )
    rank = resolved.percentile
    if rank is not None:
        return AggregateResult(
            series=series.name,
            kind=resolved,
            value=percentile(values, float(rank)),
            count=len(values),
        )
    points = _points_for(series, resolved, window)
    return AggregateResult(
        series=series.name,
        kind=resolved,
        value=points[-1].value if points else 0.0,
        count=len(points),
        window=normalize_window(window) if resolved.windowed else 0,
        points=points,
    )


def _points_for(
    series: MetricSeries,
    kind: AggregationKind,
    window: int,
) -> tuple[SeriesPoint, ...]:
    """Return the point series for a windowed aggregation."""
    if kind is AggregationKind.MOVING_AVERAGE:
        return moving_average(series, window)
    if kind is AggregationKind.RATE_OF_CHANGE:
        return rate_of_change(series)
    if kind is AggregationKind.CUMULATIVE_SUM:
        return cumulative_sum(series)
    return ()


def aggregate_many(
    series: MetricSeries,
    kinds: Iterable[AggregationKind | str],
    *,
    window: int = DEFAULT_MOVING_WINDOW,
) -> tuple[AggregateResult, ...]:
    """Aggregate one series with several kinds in the requested order."""
    return tuple(aggregate(series, kind, window=window) for kind in kinds)


def summary(series: MetricSeries) -> SeriesStats:
    """Return a descriptive summary of a series."""
    values = series.values()
    return SeriesStats(
        count=len(values),
        total=total(values),
        mean=mean(values),
        median=median(values),
        minimum=minimum(values),
        maximum=maximum(values),
        p50=percentile(values, 50),
        p90=percentile(values, 90),
        p95=percentile(values, 95),
        p99=percentile(values, 99),
        stddev=stddev(values),
    )


def group_by(
    series: MetricSeries,
    dimension: str,
) -> GroupResult:
    """Group samples by one dimension with deterministic value ordering."""
    key = parse_dimension_key(dimension)
    buckets: dict[str, list[float]] = {}
    unassigned = 0
    for sample in series.samples:
        value = sample.dimensions.get(key)
        if value is None:
            unassigned += 1
            continue
        buckets.setdefault(value, []).append(sample.value)
    groups = tuple(
        GroupSummary(
            dimension=key,
            value=value,
            count=len(buckets[value]),
            total=total(buckets[value]),
            mean=mean(buckets[value]),
            minimum=minimum(buckets[value]),
            maximum=maximum(buckets[value]),
        )
        for value in sorted(buckets)
    )
    return GroupResult(
        series=series.name,
        dimension=key,
        groups=groups,
        unassigned=unassigned,
    )


def group_counts(series: MetricSeries, dimension: str) -> tuple[tuple[str, int], ...]:
    """Return ``(value, count)`` pairs for a dimension, sorted by value."""
    grouped = group_by(series, dimension)
    return tuple((group.value, group.count) for group in grouped.groups)


def group_value(result: GroupResult, value: str) -> float:
    """Return the mean of one group, or zero when the group is absent."""
    entry = result.group(value)
    return 0.0 if entry is None else entry.mean


def unassigned_label() -> str:
    """Return the label used for samples without a grouping dimension."""
    return UNASSIGNED_DIMENSION


def min_max_scale(values: Sequence[float]) -> tuple[float, ...]:
    """Scale values into ``[0, 1]``; constant input maps to zero."""
    entries = [as_finite_float(value, "Scale value") for value in values]
    if not entries:
        return ()
    low = min(entries)
    high = max(entries)
    if high == low:
        return tuple(0.0 for _ in entries)
    return tuple((entry - low) / (high - low) for entry in entries)


def z_scores(values: Sequence[float]) -> tuple[float, ...]:
    """Return population z-scores; constant input maps to zero."""
    entries = [as_finite_float(value, "Score value") for value in values]
    if not entries:
        return ()
    average = math.fsum(entries) / len(entries)
    deviation = math.sqrt(math.fsum((entry - average) ** 2 for entry in entries) / len(entries))
    if deviation == 0:
        return tuple(0.0 for _ in entries)
    return tuple((entry - average) / deviation for entry in entries)


def outliers(values: Sequence[float]) -> tuple[int, ...]:
    """Return indices whose z-score exceeds two standard deviations."""
    return tuple(index for index, score in enumerate(z_scores(values)) if abs(score) > 2)


def aggregate_series(
    series: MetricSeries,
    kind: AggregationKind | str,
    *,
    window: int = DEFAULT_MOVING_WINDOW,
) -> float:
    """Return just the headline value of one aggregation."""
    return aggregate(series, kind, window=window).value
