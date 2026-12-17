"""Calendar bucketing for metric series.

Buckets are derived exclusively from the ISO date strings carried by samples
(or from an explicit inclusive range). Nothing here reads the wall clock, so a
given series and granularity always produce the same bucket list. Missing
calendar buckets between the range bounds are filled with zero-valued entries
flagged ``filled`` so charts keep a continuous axis.
"""

from __future__ import annotations

from datetime import date, timedelta

from redscribe.v6.analytics.types import (
    BucketGranularity,
    BucketResult,
    MetricSeries,
    Sample,
    TimeBucket,
    parse_date_text,
)


def bucket_start(day: date, granularity: BucketGranularity | str) -> date:
    """Return the first day of the bucket containing a date."""
    resolved = BucketGranularity.parse(granularity)
    if resolved is BucketGranularity.DAY:
        return day
    if resolved is BucketGranularity.WEEK:
        return day - timedelta(days=day.weekday())
    return day.replace(day=1)


def bucket_end(day: date, granularity: BucketGranularity | str) -> date:
    """Return the last day of the bucket containing a date."""
    resolved = BucketGranularity.parse(granularity)
    start = bucket_start(day, resolved)
    if resolved is BucketGranularity.DAY:
        return start
    if resolved is BucketGranularity.WEEK:
        return start + timedelta(days=6)
    return _next_month(start) - timedelta(days=1)


def bucket_key(day: date, granularity: BucketGranularity | str) -> str:
    """Return the canonical key of the bucket containing a date."""
    resolved = BucketGranularity.parse(granularity)
    if resolved is BucketGranularity.DAY:
        return day.isoformat()
    if resolved is BucketGranularity.WEEK:
        iso = day.isocalendar()
        return f"{iso.year}-W{iso.week:02d}"
    return f"{day.year}-{day.month:02d}"


def advance(day: date, granularity: BucketGranularity | str) -> date:
    """Return the first day of the bucket after the one containing a date."""
    resolved = BucketGranularity.parse(granularity)
    start = bucket_start(day, resolved)
    if resolved is BucketGranularity.DAY:
        return start + timedelta(days=1)
    if resolved is BucketGranularity.WEEK:
        return start + timedelta(days=7)
    return _next_month(start)


def bucket_dates(
    start: date,
    end: date,
    granularity: BucketGranularity | str,
) -> tuple[date, ...]:
    """Return bucket start dates covering an inclusive date range."""
    if start > end:
        raise ValueError("Bucket range start must not be after end")
    resolved = BucketGranularity.parse(granularity)
    entries: list[date] = []
    cursor = bucket_start(start, resolved)
    while cursor <= end:
        entries.append(cursor)
        cursor = advance(cursor, resolved)
    return tuple(entries)


def _next_month(day: date) -> date:
    """Return the first day of the following month."""
    if day.month == 12:
        return date(day.year + 1, 1, 1)
    return date(day.year, day.month + 1, 1)


def _range_bounds(
    series: MetricSeries,
    start: str,
    end: str,
) -> tuple[date, date]:
    """Resolve the inclusive range from explicit text or observed dates."""
    dated = [parse_date_text(sample.date) for sample in series.samples if sample.date]
    if any(not sample.date for sample in series.samples):
        raise ValueError("Every sample must carry a date to be bucketed")
    if start:
        first = parse_date_text(start)
    elif dated:
        first = min(dated)
    else:
        raise ValueError("An empty series requires an explicit start date")
    if end:
        last = parse_date_text(end)
    elif dated:
        last = max(dated)
    else:
        raise ValueError("An empty series requires an explicit end date")
    if first > last:
        raise ValueError("Bucket range start must not be after end")
    return (first, last)


def bucket_series(
    series: MetricSeries,
    granularity: BucketGranularity | str = BucketGranularity.DAY,
    *,
    start: str = "",
    end: str = "",
    fill_gaps: bool = True,
) -> BucketResult:
    """Bucket a dated series, optionally filling missing calendar buckets."""
    if not isinstance(series, MetricSeries):
        raise ValueError("Bucket input must be a MetricSeries")
    resolved = BucketGranularity.parse(granularity)
    first, last = _range_bounds(series, start, end)
    grouped: dict[str, list[float]] = {}
    for sample in series.samples:
        if not sample.date:
            continue
        sample_day = parse_date_text(sample.date)
        if sample_day < first or sample_day > last:
            continue
        grouped.setdefault(bucket_key(sample_day, resolved), []).append(sample.value)
    buckets: list[TimeBucket] = []
    for cursor in bucket_dates(first, last, resolved):
        key = bucket_key(cursor, resolved)
        entries = grouped.get(key, [])
        begin = bucket_start(cursor, resolved)
        finish = bucket_end(cursor, resolved)
        if entries:
            buckets.append(
                TimeBucket(
                    key=key,
                    start=begin.isoformat(),
                    end=finish.isoformat(),
                    count=len(entries),
                    total=float(sum(entries)),
                    mean=float(sum(entries)) / len(entries),
                    minimum=min(entries),
                    maximum=max(entries),
                )
            )
        elif fill_gaps:
            buckets.append(
                TimeBucket(
                    key=key,
                    start=begin.isoformat(),
                    end=finish.isoformat(),
                    count=0,
                    total=0.0,
                    mean=0.0,
                    minimum=0.0,
                    maximum=0.0,
                    filled=True,
                )
            )
    if not buckets:
        return BucketResult(
            series=series.name,
            granularity=resolved,
            start=first.isoformat(),
            end=last.isoformat(),
            buckets=(),
        )
    return BucketResult(
        series=series.name,
        granularity=resolved,
        start=buckets[0].start,
        end=buckets[-1].end,
        buckets=tuple(buckets),
    )


def bucket_keys(
    series: MetricSeries,
    granularity: BucketGranularity | str = BucketGranularity.DAY,
    *,
    start: str = "",
    end: str = "",
) -> tuple[str, ...]:
    """Return the ordered bucket keys of a bucketed series."""
    result = bucket_series(series, granularity, start=start, end=end)
    return tuple(bucket.key for bucket in result.buckets)


def bucket_totals(
    series: MetricSeries,
    granularity: BucketGranularity | str = BucketGranularity.DAY,
    *,
    start: str = "",
    end: str = "",
) -> tuple[float, ...]:
    """Return the per-bucket totals of a bucketed series."""
    return tuple(
        bucket.total for bucket in bucket_series(series, granularity, start=start, end=end).buckets
    )


def gap_keys(result: BucketResult) -> tuple[str, ...]:
    """Return the keys of the gap-filled buckets."""
    return tuple(bucket.key for bucket in result.gaps)


def densify(
    series: MetricSeries,
    granularity: BucketGranularity | str = BucketGranularity.DAY,
    *,
    start: str = "",
    end: str = "",
) -> MetricSeries:
    """Turn a bucketed series into a dense sample series of bucket totals."""
    result = bucket_series(series, granularity, start=start, end=end, fill_gaps=True)
    samples = tuple(
        Sample(
            sequence=index,
            value=bucket.total,
            date=bucket.start,
            label="gap" if bucket.filled else "",
        )
        for index, bucket in enumerate(result.buckets)
    )
    return MetricSeries(
        name=series.name,
        unit=series.unit,
        samples=samples,
        description=series.description,
        revision=series.revision,
    )
