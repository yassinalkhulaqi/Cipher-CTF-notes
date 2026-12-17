"""Structured validation for analytics payloads.

Validators never raise for bad user input: they accumulate
:class:`redscribe.v6.foundation.types.ValidationIssue` entries with stable codes
and dotted paths, so one API call can report every problem at once. Model
constructors stay strict and raise ``ValueError``; services convert a failed
report into a single :class:`AnalyticsError`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

from redscribe.v6.analytics.types import (
    MAX_DIMENSION_VALUE,
    MAX_DIMENSIONS,
    MAX_GOALS,
    MAX_GRID_COLUMNS,
    MAX_GRID_ROWS,
    MAX_LABEL_LENGTH,
    MAX_SAMPLES,
    MAX_SERIES_NAME,
    MAX_WIDGETS,
    AggregationKind,
    BucketGranularity,
    ChartType,
    Dashboard,
    ExportFormat,
    GoalDirection,
    MetricUnit,
    parse_date_text,
    parse_dimension_key,
    parse_series_name,
    parse_widget_id,
)
from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.foundation.validation import ValidationReport

CODE_INVALID_TYPE = "invalid_type"
CODE_INVALID_VALUE = "invalid_value"
CODE_INVALID_NAME = "invalid_name"
CODE_INVALID_DATE = "invalid_date"
CODE_INVALID_UNIT = "invalid_unit"
CODE_INVALID_CHART = "invalid_chart"
CODE_INVALID_AGGREGATION = "invalid_aggregation"
CODE_INVALID_GRANULARITY = "invalid_granularity"
CODE_INVALID_FORMAT = "invalid_format"
CODE_INVALID_DIRECTION = "invalid_direction"
CODE_MISSING_FIELD = "missing_field"
CODE_UNKNOWN_FIELD = "unknown_field"
CODE_DUPLICATE = "duplicate"
CODE_NOT_MONOTONIC = "not_monotonic"
CODE_TOO_MANY = "too_many"
CODE_TOO_LONG = "too_long"
CODE_OUT_OF_RANGE = "out_of_range"

SERIES_FIELDS: frozenset[str] = frozenset({"name", "unit", "samples", "description", "revision"})
SAMPLE_FIELDS: frozenset[str] = frozenset({"sequence", "value", "date", "label", "dimensions"})
GOAL_FIELDS: frozenset[str] = frozenset(
    {"id", "goal_id", "metric", "target", "direction", "warning_ratio", "title"}
)
WIDGET_FIELDS: frozenset[str] = frozenset(
    {
        "id",
        "widget_id",
        "title",
        "metric",
        "chart",
        "span",
        "row",
        "column",
        "aggregation",
        "limit",
    }
)
DASHBOARD_FIELDS: frozenset[str] = frozenset(
    {"id", "dashboard_id", "title", "columns", "widgets", "revision"}
)


def issue(code: str, message: str, path: str = "") -> ValidationReport:
    """Build a report containing one issue."""
    return ValidationReport().error(code, message, path)


def _finite_number(value: object) -> float | None:
    """Return a finite float for numeric input, otherwise ``None``."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _is_number(value: object) -> bool:
    """Return whether a value is a finite, non-boolean number."""
    return _finite_number(value) is not None


def _check_text(
    report: ValidationReport,
    value: object,
    path: str,
    maximum: int,
    *,
    allow_blank: bool = True,
) -> None:
    """Validate an optional bounded string."""
    if value is None:
        return
    if not isinstance(value, str):
        report.error(CODE_INVALID_TYPE, "Value must be a string", path)
        return
    if not allow_blank and not value.strip():
        report.error(CODE_INVALID_VALUE, "Value cannot be blank", path)
    if len(value) > maximum:
        report.error(CODE_TOO_LONG, f"Value exceeds {maximum} characters", path)


def _check_unknown(
    report: ValidationReport,
    raw: Mapping[object, object],
    allowed: frozenset[str],
    path: str,
) -> None:
    """Report keys outside an allowlist."""
    for key in sorted(str(key) for key in set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown field: {key}", f"{path}.{key}")


def validate_dimensions(raw: object, path: str = "dimensions") -> ValidationReport:
    """Validate a sample dimension mapping."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Dimensions must be a mapping", path)
    if len(raw) > MAX_DIMENSIONS:
        report.error(
            CODE_TOO_MANY,
            f"A sample supports at most {MAX_DIMENSIONS} dimensions",
            path,
        )
    for key in sorted(raw):
        child = f"{path}.{key}"
        try:
            parse_dimension_key(key)
        except ValueError as error:
            report.error(CODE_INVALID_VALUE, str(error), child)
            continue
        value = raw[key]
        if not isinstance(value, str) or not value.strip():
            report.error(CODE_INVALID_TYPE, "Dimension value must be text", child)
        elif len(value.strip()) > MAX_DIMENSION_VALUE:
            report.error(
                CODE_TOO_LONG,
                f"Dimension value exceeds {MAX_DIMENSION_VALUE} characters",
                child,
            )
    return report


def validate_sample_payload(raw: object, path: str = "sample") -> ValidationReport:
    """Validate one sample mapping."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Sample must be a mapping", path)
    _check_unknown(report, raw, SAMPLE_FIELDS, path)
    sequence = raw.get("sequence", 0)
    if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 0:
        report.error(
            CODE_INVALID_VALUE,
            "Sequence must be a non-negative integer",
            f"{path}.sequence",
        )
    if "value" not in raw:
        report.error(CODE_MISSING_FIELD, "Missing field: value", f"{path}.value")
    elif not _is_number(raw.get("value")):
        report.error(CODE_INVALID_VALUE, "Value must be a finite number", f"{path}.value")
    if raw.get("date"):
        try:
            parse_date_text(raw.get("date"))
        except ValueError as error:
            report.error(CODE_INVALID_DATE, str(error), f"{path}.date")
    _check_text(report, raw.get("label", ""), f"{path}.label", MAX_LABEL_LENGTH)
    if "dimensions" in raw:
        report.merge(validate_dimensions(raw.get("dimensions"), f"{path}.dimensions"))
    return report


def validate_series_payload(raw: object, path: str = "series") -> ValidationReport:
    """Validate a metric series mapping, including sample ordering."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Series must be a mapping", path)
    _check_unknown(report, raw, SERIES_FIELDS, path)
    if "name" not in raw:
        report.error(CODE_MISSING_FIELD, "Missing field: name", f"{path}.name")
    else:
        try:
            parse_series_name(raw.get("name"))
        except ValueError as error:
            report.error(CODE_INVALID_NAME, str(error), f"{path}.name")
    try:
        MetricUnit.parse(raw.get("unit", MetricUnit.COUNT))
    except ValueError as error:
        report.error(CODE_INVALID_UNIT, str(error), f"{path}.unit")
    _check_text(report, raw.get("description", ""), f"{path}.description", MAX_LABEL_LENGTH)
    revision = raw.get("revision", 1)
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 1:
        report.error(
            CODE_INVALID_VALUE,
            "Revision must be a positive integer",
            f"{path}.revision",
        )
    samples = raw.get("samples", ())
    if isinstance(samples, (str, bytes)) or not isinstance(samples, Sequence):
        report.error(CODE_INVALID_TYPE, "Samples must be a sequence", f"{path}.samples")
        return report
    if len(samples) > MAX_SAMPLES:
        report.error(
            CODE_TOO_MANY,
            f"A series supports at most {MAX_SAMPLES} samples",
            f"{path}.samples",
        )
    previous: int | None = None
    seen: set[int] = set()
    for position, entry in enumerate(samples):
        child = f"{path}.samples[{position}]"
        report.merge(validate_sample_payload(entry, child))
        if not isinstance(entry, Mapping):
            continue
        sequence = entry.get("sequence", 0)
        if not isinstance(sequence, int) or isinstance(sequence, bool):
            continue
        if sequence in seen:
            report.error(CODE_DUPLICATE, "Duplicate sample sequence", f"{child}.sequence")
        elif previous is not None and sequence <= previous:
            report.error(
                CODE_NOT_MONOTONIC,
                "Sample sequences must be strictly increasing",
                f"{child}.sequence",
            )
        seen.add(sequence)
        previous = sequence
    return report


def validate_goal_payload(raw: object, path: str = "goal") -> ValidationReport:
    """Validate a goal mapping."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Goal must be a mapping", path)
    _check_unknown(report, raw, GOAL_FIELDS, path)
    identifier = raw.get("id", raw.get("goal_id"))
    if identifier is None:
        report.error(CODE_MISSING_FIELD, "Missing field: id", f"{path}.id")
    else:
        try:
            parse_widget_id(identifier)
        except ValueError as error:
            report.error(CODE_INVALID_VALUE, str(error), f"{path}.id")
    if "metric" not in raw:
        report.error(CODE_MISSING_FIELD, "Missing field: metric", f"{path}.metric")
    else:
        try:
            parse_series_name(raw.get("metric"))
        except ValueError as error:
            report.error(CODE_INVALID_NAME, str(error), f"{path}.metric")
    target = _finite_number(raw.get("target"))
    if raw.get("target") is None:
        report.error(CODE_MISSING_FIELD, "Missing field: target", f"{path}.target")
    elif target is None or target <= 0:
        report.error(
            CODE_INVALID_VALUE,
            "Target must be a positive finite number",
            f"{path}.target",
        )
    try:
        GoalDirection.parse(raw.get("direction", GoalDirection.INCREASE))
    except ValueError as error:
        report.error(CODE_INVALID_DIRECTION, str(error), f"{path}.direction")
    ratio = _finite_number(raw.get("warning_ratio", 0.8))
    if ratio is None or not 0 < ratio <= 1:
        report.error(
            CODE_OUT_OF_RANGE,
            "Warning ratio must be in (0, 1]",
            f"{path}.warning_ratio",
        )
    _check_text(report, raw.get("title", ""), f"{path}.title", MAX_LABEL_LENGTH)
    return report


def validate_widget_payload(raw: object, path: str = "widget") -> ValidationReport:
    """Validate a dashboard widget mapping."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Widget must be a mapping", path)
    _check_unknown(report, raw, WIDGET_FIELDS, path)
    identifier = raw.get("id", raw.get("widget_id"))
    if identifier is None:
        report.error(CODE_MISSING_FIELD, "Missing field: id", f"{path}.id")
    else:
        try:
            parse_widget_id(identifier)
        except ValueError as error:
            report.error(CODE_INVALID_VALUE, str(error), f"{path}.id")
    _check_text(report, raw.get("title", ""), f"{path}.title", MAX_LABEL_LENGTH, allow_blank=False)
    try:
        parse_series_name(raw.get("metric", ""))
    except ValueError as error:
        report.error(CODE_INVALID_NAME, str(error), f"{path}.metric")
    try:
        ChartType.parse(raw.get("chart", ChartType.BAR))
    except ValueError as error:
        report.error(CODE_INVALID_CHART, str(error), f"{path}.chart")
    span = raw.get("span", 1)
    if not isinstance(span, int) or isinstance(span, bool) or not 1 <= span <= MAX_GRID_COLUMNS:
        report.error(
            CODE_OUT_OF_RANGE,
            f"Span must be between 1 and {MAX_GRID_COLUMNS}",
            f"{path}.span",
        )
    for name in ("row", "column"):
        value = raw.get(name, 0)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            report.error(
                CODE_INVALID_VALUE,
                f"{name} must be a non-negative integer",
                f"{path}.{name}",
            )
    try:
        AggregationKind.parse(raw.get("aggregation", AggregationKind.MEAN))
    except ValueError as error:
        report.error(CODE_INVALID_AGGREGATION, str(error), f"{path}.aggregation")
    limit = raw.get("limit", 24)
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 1000:
        report.error(
            CODE_OUT_OF_RANGE,
            "Limit must be between 1 and 1000",
            f"{path}.limit",
        )
    return report


def validate_dashboard_payload(raw: object, path: str = "dashboard") -> ValidationReport:
    """Validate a dashboard mapping and its widget grid."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Dashboard must be a mapping", path)
    _check_unknown(report, raw, DASHBOARD_FIELDS, path)
    identifier = raw.get("id", raw.get("dashboard_id"))
    if identifier is None:
        report.error(CODE_MISSING_FIELD, "Missing field: id", f"{path}.id")
    else:
        try:
            parse_widget_id(identifier)
        except ValueError as error:
            report.error(CODE_INVALID_VALUE, str(error), f"{path}.id")
    _check_text(report, raw.get("title", ""), f"{path}.title", MAX_LABEL_LENGTH, allow_blank=False)
    columns = raw.get("columns", 4)
    if (
        not isinstance(columns, int)
        or isinstance(columns, bool)
        or not 1 <= columns <= MAX_GRID_COLUMNS
    ):
        report.error(
            CODE_OUT_OF_RANGE,
            f"Columns must be between 1 and {MAX_GRID_COLUMNS}",
            f"{path}.columns",
        )
    widgets = raw.get("widgets", ())
    if isinstance(widgets, (str, bytes)) or not isinstance(widgets, Sequence):
        report.error(CODE_INVALID_TYPE, "Widgets must be a sequence", f"{path}.widgets")
        return report
    if len(widgets) > MAX_WIDGETS:
        report.error(
            CODE_TOO_MANY,
            f"A dashboard supports at most {MAX_WIDGETS} widgets",
            f"{path}.widgets",
        )
    seen: set[str] = set()
    for position, entry in enumerate(widgets):
        child = f"{path}.widgets[{position}]"
        report.merge(validate_widget_payload(entry, child))
        if not isinstance(entry, Mapping):
            continue
        identifier = entry.get("id", entry.get("widget_id"))
        if isinstance(identifier, str):
            normalized = identifier.strip().casefold()
            if normalized in seen:
                report.error(CODE_DUPLICATE, "Duplicate widget id", f"{child}.id")
            seen.add(normalized)
        if isinstance(columns, int) and not isinstance(columns, bool):
            span = entry.get("span", 1)
            column = entry.get("column", 0)
            if isinstance(span, int) and isinstance(column, int) and column + span > columns:
                report.error(
                    CODE_OUT_OF_RANGE,
                    "Widget span exceeds the dashboard width",
                    f"{child}.span",
                )
    return report


def validate_aggregate_request(raw: object, path: str = "aggregate") -> ValidationReport:
    """Validate an aggregation request."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Request must be a mapping", path)
    try:
        parse_series_name(raw.get("series", raw.get("name", "")))
    except ValueError as error:
        report.error(CODE_INVALID_NAME, str(error), f"{path}.series")
    try:
        kind = AggregationKind.parse(raw.get("kind", AggregationKind.MEAN))
    except ValueError as error:
        return report.error(CODE_INVALID_AGGREGATION, str(error), f"{path}.kind")
    window = raw.get("window", 3)
    if kind.requires_window and (
        not isinstance(window, int) or isinstance(window, bool) or window < 1
    ):
        report.error(
            CODE_INVALID_VALUE,
            "Window must be a positive integer",
            f"{path}.window",
        )
    return report


def validate_bucket_request(raw: object, path: str = "bucket") -> ValidationReport:
    """Validate a time bucketing request."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Request must be a mapping", path)
    try:
        parse_series_name(raw.get("series", raw.get("name", "")))
    except ValueError as error:
        report.error(CODE_INVALID_NAME, str(error), f"{path}.series")
    try:
        BucketGranularity.parse(raw.get("granularity", BucketGranularity.DAY))
    except ValueError as error:
        report.error(CODE_INVALID_GRANULARITY, str(error), f"{path}.granularity")
    parsed: dict[str, object] = {}
    for name in ("start", "end"):
        value = raw.get(name, "")
        if value:
            try:
                parsed[name] = parse_date_text(value)
            except ValueError as error:
                report.error(CODE_INVALID_DATE, str(error), f"{path}.{name}")
    fill = raw.get("fill_gaps", True)
    if not isinstance(fill, bool):
        report.error(CODE_INVALID_TYPE, "fill_gaps must be a boolean", f"{path}.fill_gaps")
    start_day = parsed.get("start")
    end_day = parsed.get("end")
    if start_day is not None and end_day is not None and str(start_day) > str(end_day):
        report.error(
            CODE_OUT_OF_RANGE,
            "Start must not be after end",
            f"{path}.start",
        )
    return report


def validate_export_request(raw: object, path: str = "export") -> ValidationReport:
    """Validate an export request."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Request must be a mapping", path)
    try:
        parse_series_name(raw.get("series", raw.get("name", "")))
    except ValueError as error:
        report.error(CODE_INVALID_NAME, str(error), f"{path}.series")
    try:
        ExportFormat.parse(raw.get("format", ExportFormat.JSON))
    except ValueError as error:
        report.error(CODE_INVALID_FORMAT, str(error), f"{path}.format")
    return report


def validate_goal_collection(raw: object, path: str = "goals") -> ValidationReport:
    """Validate a sequence of goals with unique identifiers."""
    report = ValidationReport()
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        return report.error(CODE_INVALID_TYPE, "Goals must be a sequence", path)
    if len(raw) > MAX_GOALS:
        report.error(CODE_TOO_MANY, f"At most {MAX_GOALS} goals are supported", path)
    seen: set[str] = set()
    for position, entry in enumerate(raw):
        child = f"{path}[{position}]"
        report.merge(validate_goal_payload(entry, child))
        if isinstance(entry, Mapping):
            identifier = entry.get("id", entry.get("goal_id"))
            if isinstance(identifier, str):
                normalized = identifier.strip().casefold()
                if normalized in seen:
                    report.error(CODE_DUPLICATE, "Duplicate goal id", f"{child}.id")
                seen.add(normalized)
    return report


def validate_dashboard_layout(dashboard: Dashboard) -> ValidationReport:
    """Validate a built dashboard's resolved grid."""
    report = ValidationReport()
    placements = dashboard.placements()
    moved = tuple(placement.widget_id for placement in placements if placement.moved)
    for widget_id in moved:
        report.add(
            ValidationIssue(
                code="warning",
                message="Widget was moved to avoid a collision",
                path=f"widgets.{widget_id}",
            )
        )
    if dashboard.rows() > MAX_GRID_ROWS:
        report.error(
            CODE_OUT_OF_RANGE,
            f"Dashboard exceeds {MAX_GRID_ROWS} rows",
            "rows",
        )
    return report


def require_valid(report: ValidationReport, label: str = "payload") -> None:
    """Raise ``ValueError`` when a report contains issues."""
    if report.ok:
        return
    first = report.first()
    message = first.message if first is not None else "Validation failed"
    raise ValueError(f"Invalid {label}: {message}")


def series_name_error(value: object) -> str:
    """Return the validation message for a series name, or an empty string."""
    try:
        parse_series_name(value)
    except ValueError as error:
        return str(error)
    return ""


def max_series_name_length() -> int:
    """Return the maximum series name length."""
    return MAX_SERIES_NAME
