"""CSV and JSON export of computed analytics values.

Rows are built in a fixed column order (``sequence``, ``date``, ``value``,
``label`` followed by sorted dimension keys) so two exports of the same series
are byte-identical. The CSV writer quotes only when a field needs it and the
JSON writer reuses canonical JSON.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from redscribe.v6.analytics.types import (
    AggregateResult,
    BucketResult,
    ExportFormat,
    GroupResult,
    MetricSeries,
)
from redscribe.v6.foundation.types import canonical_json

BASE_COLUMNS: tuple[str, ...] = ("sequence", "date", "value", "label")


def series_columns(series: MetricSeries) -> tuple[str, ...]:
    """Return the CSV columns for a series."""
    return (*BASE_COLUMNS, *series.dimension_keys())


def series_rows(series: MetricSeries) -> tuple[dict[str, object], ...]:
    """Return one mapping per sample with stable columns."""
    keys = series.dimension_keys()
    rows: list[dict[str, object]] = []
    for sample in series.samples:
        row: dict[str, object] = {
            "sequence": sample.sequence,
            "date": sample.date,
            "value": sample.value,
            "label": sample.label,
        }
        for key in keys:
            row[key] = sample.dimensions.get(key, "")
        rows.append(row)
    return tuple(rows)


def escape_csv(value: object) -> str:
    """Render one CSV field, quoting only when required."""
    text = "" if value is None else str(value)
    if any(character in text for character in (",", '"', "\n", "\r")):
        return f'"{text.replace(chr(34), chr(34) * 2)}"'
    return text


def rows_to_csv(
    rows: Sequence[Mapping[str, object]],
    columns: Sequence[str],
) -> str:
    """Render rows with an explicit column order as CSV text."""
    header = ",".join(escape_csv(column) for column in columns)
    lines = [header]
    for row in rows:
        lines.append(",".join(escape_csv(row.get(column, "")) for column in columns))
    return "\n".join(lines) + "\n"


def to_csv(series: MetricSeries) -> str:
    """Export a metric series as CSV."""
    return rows_to_csv(series_rows(series), series_columns(series))


def to_json(series: MetricSeries) -> str:
    """Export a metric series as canonical JSON."""
    return canonical_json(series)


def export_series(
    series: MetricSeries,
    export_format: ExportFormat | str = ExportFormat.JSON,
) -> str:
    """Export a series in the requested format."""
    resolved = ExportFormat.parse(export_format)
    if resolved is ExportFormat.CSV:
        return to_csv(series)
    return to_json(series)


def aggregate_row(result: AggregateResult) -> dict[str, object]:
    """Flatten an aggregate result into one export row."""
    return {
        "series": result.series,
        "kind": result.kind.value,
        "value": result.value,
        "count": result.count,
        "window": result.window,
    }


def export_aggregate(
    result: AggregateResult,
    export_format: ExportFormat | str = ExportFormat.JSON,
) -> str:
    """Export an aggregate result as CSV or JSON."""
    resolved = ExportFormat.parse(export_format)
    if resolved is ExportFormat.CSV:
        row = aggregate_row(result)
        return rows_to_csv((row,), tuple(row))
    return canonical_json(result)


def bucket_rows(result: BucketResult) -> tuple[dict[str, object], ...]:
    """Flatten a bucket result into export rows."""
    return tuple(
        {
            "key": bucket.key,
            "start": bucket.start,
            "end": bucket.end,
            "count": bucket.count,
            "total": bucket.total,
            "mean": bucket.mean,
            "min": bucket.minimum,
            "max": bucket.maximum,
            "filled": bucket.filled,
        }
        for bucket in result.buckets
    )


def export_buckets(
    result: BucketResult,
    export_format: ExportFormat | str = ExportFormat.JSON,
) -> str:
    """Export a bucket result as CSV or JSON."""
    resolved = ExportFormat.parse(export_format)
    if resolved is ExportFormat.CSV:
        rows = bucket_rows(result)
        columns = tuple(rows[0]) if rows else ("key", "start", "end", "count", "total")
        return rows_to_csv(rows, columns)
    return canonical_json(result)


def group_rows(result: GroupResult) -> tuple[dict[str, object], ...]:
    """Flatten a group result into export rows."""
    return tuple(
        {
            "dimension": group.dimension,
            "value": group.value,
            "count": group.count,
            "total": group.total,
            "mean": group.mean,
            "min": group.minimum,
            "max": group.maximum,
        }
        for group in result.groups
    )


def export_groups(
    result: GroupResult,
    export_format: ExportFormat | str = ExportFormat.JSON,
) -> str:
    """Export a group result as CSV or JSON."""
    resolved = ExportFormat.parse(export_format)
    if resolved is ExportFormat.CSV:
        rows = group_rows(result)
        columns = (
            tuple(rows[0])
            if rows
            else ("dimension", "value", "count", "total", "mean", "min", "max")
        )
        return rows_to_csv(rows, columns)
    return canonical_json(result)


def parse_csv(text: str) -> tuple[dict[str, str], ...]:
    """Parse the simple CSV dialect produced by this module."""
    if not isinstance(text, str):
        raise ValueError("CSV input must be text")
    lines = [line for line in text.replace("\r\n", "\n").split("\n") if line]
    if not lines:
        return ()
    header = _split_csv_line(lines[0])
    rows: list[dict[str, str]] = []
    for line in lines[1:]:
        fields = _split_csv_line(line)
        if len(fields) != len(header):
            raise ValueError("CSV row does not match the header width")
        rows.append(dict(zip(header, fields, strict=True)))
    return tuple(rows)


def _split_csv_line(line: str) -> tuple[str, ...]:
    """Split one CSV line honoring double-quoted fields."""
    fields: list[str] = []
    current: list[str] = []
    quoted = False
    index = 0
    while index < len(line):
        character = line[index]
        if quoted:
            if character == '"':
                if index + 1 < len(line) and line[index + 1] == '"':
                    current.append('"')
                    index += 1
                else:
                    quoted = False
            else:
                current.append(character)
        elif character == '"':
            quoted = True
        elif character == ",":
            fields.append("".join(current))
            current = []
        else:
            current.append(character)
        index += 1
    fields.append("".join(current))
    return tuple(fields)
