"""Immutable value models for the v6 dashboard analytics engine.

The analytics domain turns raw metric samples into validated series, then into
aggregations, grouped summaries, time buckets, goal progress and dashboard
widgets. Every model is a frozen slotted dataclass, every collection is a tuple
or a freshly copied mapping and every serialized form is JSON-native so it can
be hashed with :func:`redscribe.v6.foundation.types.canonical_json`.

There is no wall clock and no randomness in this module: sample ordering uses
strictly increasing integer sequences, week/month buckets are derived from the
date strings carried by samples, and widget placement is a deterministic
first-fit scan.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue, canonical_json

ANALYTICS_VERSION = "6.0"
MAX_SERIES_NAME = 64
MAX_SAMPLES = 10_000
MAX_DIMENSIONS = 8
MAX_DIMENSION_KEY = 32
MAX_DIMENSION_VALUE = 64
MAX_LABEL_LENGTH = 120
MAX_WIDGETS = 64
MAX_GOALS = 64
MAX_GRID_COLUMNS = 12
MAX_GRID_ROWS = 100
DEFAULT_GRID_COLUMNS = 4
DEFAULT_WIDGET_LIMIT = 24
MAX_WIDGET_LIMIT = 1000
DEFAULT_MOVING_WINDOW = 3
MAX_MOVING_WINDOW = 100
UNASSIGNED_DIMENSION = "__unassigned__"

_SERIES_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_DIMENSION_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_WIDGET_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_series_name(raw: object) -> str:
    """Validate and normalize a metric series name."""
    if not isinstance(raw, str):
        raise ValueError("Series name must be a string")
    normalized = raw.strip().casefold()
    if not normalized or len(normalized) > MAX_SERIES_NAME:
        raise ValueError(f"Series name must be 1-{MAX_SERIES_NAME} characters")
    if not _SERIES_PATTERN.match(normalized):
        raise ValueError(f"Invalid series name: {raw}")
    return normalized


def parse_dimension_key(raw: object) -> str:
    """Validate and normalize a dimension key."""
    if not isinstance(raw, str):
        raise ValueError("Dimension key must be a string")
    normalized = raw.strip().casefold()
    if not normalized or len(normalized) > MAX_DIMENSION_KEY:
        raise ValueError(f"Dimension key must be 1-{MAX_DIMENSION_KEY} characters")
    if not _DIMENSION_KEY_PATTERN.match(normalized):
        raise ValueError(f"Invalid dimension key: {raw}")
    return normalized


def parse_widget_id(raw: object) -> str:
    """Validate and normalize a widget identifier."""
    if not isinstance(raw, str):
        raise ValueError("Widget id must be a string")
    normalized = raw.strip().casefold()
    if not normalized or not _WIDGET_ID_PATTERN.match(normalized):
        raise ValueError(f"Invalid widget id: {raw}")
    return normalized


def parse_date_text(raw: object) -> date:
    """Parse an ISO ``YYYY-MM-DD`` date without consulting the clock."""
    if not isinstance(raw, str):
        raise ValueError("Date must be a string")
    text = raw.strip()
    if not _DATE_PATTERN.match(text):
        raise ValueError(f"Date must use YYYY-MM-DD form: {raw}")
    try:
        return date.fromisoformat(text)
    except ValueError as error:
        raise ValueError(f"Invalid date: {raw}") from error


def as_finite_float(value: object, label: str = "value") -> float:
    """Convert a number to a finite float, rejecting booleans and NaN."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be numeric")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{label} must be finite")
    return number


def format_number(value: float, places: int = 2) -> str:
    """Render a number with trimmed decimals for deterministic SVG paths."""
    if not math.isfinite(value):
        return "0"
    text = f"{value:.{places}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in {"", "-0"} else text


def normalize_dimensions(values: Mapping[str, object]) -> dict[str, str]:
    """Validate a dimension mapping and return it in sorted key order."""
    if not isinstance(values, Mapping):
        raise ValueError("Dimensions must be a mapping")
    if len(values) > MAX_DIMENSIONS:
        raise ValueError(f"A sample supports at most {MAX_DIMENSIONS} dimensions")
    result: dict[str, str] = {}
    for key in sorted(values):
        name = parse_dimension_key(key)
        raw = values[key]
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError(f"Dimension {name} must be a non-empty string")
        text = raw.strip()
        if len(text) > MAX_DIMENSION_VALUE:
            raise ValueError(f"Dimension {name} exceeds {MAX_DIMENSION_VALUE} characters")
        result[name] = text
    return result


def _non_negative_int(value: object, label: str) -> int:
    """Validate a non-negative integer that is not a boolean."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{label} must be a non-negative integer")
    return value


def _positive_int(value: object, label: str) -> int:
    """Validate a positive integer that is not a boolean."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(f"{label} must be a positive integer")
    return value


def _short_text(value: object, label: str, maximum: int) -> str:
    """Validate a bounded text value."""
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a string")
    if len(value) > maximum:
        raise ValueError(f"{label} exceeds {maximum} characters")
    return value


class MetricUnit(str, Enum):
    """Unit rendered next to a metric value."""

    COUNT = "count"
    PERCENT = "percent"
    RATIO = "ratio"
    SECONDS = "seconds"
    BYTES = "bytes"
    SCORE = "score"

    @classmethod
    def parse(cls, value: MetricUnit | str) -> MetricUnit:
        """Parse a unit from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown metric unit: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class AggregationKind(str, Enum):
    """Supported reductions over a metric series."""

    COUNT = "count"
    SUM = "sum"
    MEAN = "mean"
    MEDIAN = "median"
    MIN = "min"
    MAX = "max"
    P50 = "p50"
    P90 = "p90"
    P95 = "p95"
    P99 = "p99"
    STDDEV = "stddev"
    MOVING_AVERAGE = "moving-average"
    RATE_OF_CHANGE = "rate-of-change"
    CUMULATIVE_SUM = "cumulative-sum"

    @classmethod
    def parse(cls, value: AggregationKind | str) -> AggregationKind:
        """Parse an aggregation kind from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold().replace("_", "-")
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown aggregation: {value}")

    @property
    def windowed(self) -> bool:
        """Return whether the aggregation emits one point per input sample."""
        return self is AggregationKind.MOVING_AVERAGE

    @property
    def requires_window(self) -> bool:
        """Return whether the aggregation needs an explicit window size."""
        return self is AggregationKind.MOVING_AVERAGE

    @property
    def percentile(self) -> int | None:
        """Return the percentile rank for ``p*`` aggregations."""
        table = {
            AggregationKind.P50: 50,
            AggregationKind.P90: 90,
            AggregationKind.P95: 95,
            AggregationKind.P99: 99,
        }
        return table.get(self)

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class BucketGranularity(str, Enum):
    """Calendar granularity used by the time bucket engine."""

    DAY = "day"
    WEEK = "week"
    MONTH = "month"

    @classmethod
    def parse(cls, value: BucketGranularity | str) -> BucketGranularity:
        """Parse a granularity from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown bucket granularity: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class GoalDirection(str, Enum):
    """Direction in which a goal target is approached."""

    INCREASE = "increase"
    DECREASE = "decrease"

    @classmethod
    def parse(cls, value: GoalDirection | str) -> GoalDirection:
        """Parse a direction from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown goal direction: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class GoalStatus(str, Enum):
    """Health classification of a tracked goal."""

    OFF_TRACK = "off-track"
    AT_RISK = "at-risk"
    ON_TRACK = "on-track"
    MET = "met"

    @classmethod
    def parse(cls, value: GoalStatus | str) -> GoalStatus:
        """Parse a goal status from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold().replace("_", "-")
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown goal status: {value}")

    @property
    def rank(self) -> int:
        """Return the ordering rank, where met is best."""
        return {
            GoalStatus.OFF_TRACK: 0,
            GoalStatus.AT_RISK: 1,
            GoalStatus.ON_TRACK: 2,
            GoalStatus.MET: 3,
        }[self]

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class ChartType(str, Enum):
    """Rendering strategy for a dashboard widget."""

    BAR = "bar"
    LINE = "line"
    SPARKLINE = "sparkline"
    DONUT = "donut"
    STAT = "stat"

    @classmethod
    def parse(cls, value: ChartType | str) -> ChartType:
        """Parse a chart type from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown chart type: {value}")

    @property
    def uses_geometry(self) -> bool:
        """Return whether the chart renders SVG geometry."""
        return self is not ChartType.STAT

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class ExportFormat(str, Enum):
    """Serialization formats for computed series."""

    CSV = "csv"
    JSON = "json"

    @classmethod
    def parse(cls, value: ExportFormat | str) -> ExportFormat:
        """Parse an export format from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown export format: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


@dataclass(frozen=True, slots=True)
class Sample:
    """One metric measurement at a monotonic sequence position."""

    sequence: int
    value: float
    date: str = ""
    label: str = ""
    dimensions: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _non_negative_int(self.sequence, "Sample sequence")
        object.__setattr__(self, "value", as_finite_float(self.value, "Sample value"))
        if self.date:
            object.__setattr__(self, "date", parse_date_text(self.date).isoformat())
        object.__setattr__(self, "label", _short_text(self.label, "Sample label", MAX_LABEL_LENGTH))
        object.__setattr__(self, "dimensions", normalize_dimensions(self.dimensions))

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Sample:
        """Build a sample from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Sample payload must be a mapping")
        dimensions = raw.get("dimensions", {})
        if not isinstance(dimensions, Mapping):
            raise ValueError("Sample dimensions must be a mapping")
        return cls(
            sequence=raw.get("sequence", 0),
            value=raw.get("value", 0),
            date=str(raw.get("date", "")),
            label=str(raw.get("label", "")),
            dimensions=dimensions,
        )

    def dimension(self, key: str) -> str | None:
        """Return one dimension value, if present."""
        return self.dimensions.get(key)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "value": self.value,
            "date": self.date,
            "label": self.label,
            "dimensions": dict(self.dimensions),
        }


@dataclass(frozen=True, slots=True)
class MetricSeries:
    """An ordered, validated collection of samples sharing a name and unit."""

    name: str
    unit: MetricUnit = MetricUnit.COUNT
    samples: tuple[Sample, ...] = ()
    description: str = ""
    revision: int = 1

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", parse_series_name(self.name))
        object.__setattr__(self, "unit", MetricUnit.parse(self.unit))
        entries = tuple(self.samples)
        if len(entries) > MAX_SAMPLES:
            raise ValueError(f"A series supports at most {MAX_SAMPLES} samples")
        previous = -1
        for entry in entries:
            if not isinstance(entry, Sample):
                raise ValueError("Series samples must be Sample values")
            if entry.sequence <= previous:
                raise ValueError("Series samples must be strictly increasing by sequence")
            previous = entry.sequence
        object.__setattr__(self, "samples", entries)
        object.__setattr__(
            self,
            "description",
            _short_text(self.description, "Series description", MAX_LABEL_LENGTH),
        )
        _positive_int(self.revision, "Series revision")

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> MetricSeries:
        """Build a series from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Series payload must be a mapping")
        entries = raw.get("samples", ())
        if isinstance(entries, (str, bytes)) or not isinstance(entries, Sequence):
            raise ValueError("Series samples must be a sequence")
        return cls(
            name=str(raw.get("name", "")),
            unit=MetricUnit.parse(raw.get("unit", MetricUnit.COUNT)),
            samples=tuple(Sample.from_dict(entry) for entry in entries),
            description=str(raw.get("description", "")),
            revision=int(raw.get("revision", 1)),
        )

    def __len__(self) -> int:
        """Return the number of samples."""
        return len(self.samples)

    @property
    def is_empty(self) -> bool:
        """Return whether the series has no samples."""
        return not self.samples

    def sequences(self) -> tuple[int, ...]:
        """Return sample sequences in order."""
        return tuple(sample.sequence for sample in self.samples)

    def values(self) -> tuple[float, ...]:
        """Return sample values in order."""
        return tuple(sample.value for sample in self.samples)

    def dates(self) -> tuple[str, ...]:
        """Return non-empty sample dates in order."""
        return tuple(sample.date for sample in self.samples if sample.date)

    def first(self) -> Sample | None:
        """Return the earliest sample, if any."""
        return self.samples[0] if self.samples else None

    def latest(self) -> Sample | None:
        """Return the most recent sample, if any."""
        return self.samples[-1] if self.samples else None

    def at(self, sequence: int) -> Sample | None:
        """Return the sample at an exact sequence position."""
        for sample in self.samples:
            if sample.sequence == sequence:
                return sample
        return None

    def window(self, limit: int) -> MetricSeries:
        """Return the last ``limit`` samples as a new series."""
        _positive_int(limit, "Window limit")
        return MetricSeries(
            name=self.name,
            unit=self.unit,
            samples=self.samples[-limit:],
            description=self.description,
            revision=self.revision,
        )

    def next_sequence(self) -> int:
        """Return the sequence a newly recorded sample should use."""
        latest = self.latest()
        return 0 if latest is None else latest.sequence + 1

    def with_sample(self, sample: Sample) -> MetricSeries:
        """Return a copy with one appended sample, preserving monotonic order."""
        if not isinstance(sample, Sample):
            raise ValueError("Series samples must be Sample values")
        if self.samples and sample.sequence <= self.samples[-1].sequence:
            raise ValueError("Series samples must be strictly increasing by sequence")
        return MetricSeries(
            name=self.name,
            unit=self.unit,
            samples=(*self.samples, sample),
            description=self.description,
            revision=self.revision + 1,
        )

    def record(
        self,
        value: float,
        *,
        date: str = "",
        dimensions: Mapping[str, str] | None = None,
        label: str = "",
    ) -> MetricSeries:
        """Append a sample using the next monotonic sequence."""
        return self.with_sample(
            Sample(
                sequence=self.next_sequence(),
                value=value,
                date=date,
                label=label,
                dimensions={} if dimensions is None else dimensions,
            )
        )

    def with_revision(self, revision: int) -> MetricSeries:
        """Return a copy stamped with a different revision."""
        return MetricSeries(
            name=self.name,
            unit=self.unit,
            samples=self.samples,
            description=self.description,
            revision=revision,
        )

    def with_unit(self, unit: MetricUnit | str) -> MetricSeries:
        """Return a copy using a different unit."""
        return MetricSeries(
            name=self.name,
            unit=MetricUnit.parse(unit),
            samples=self.samples,
            description=self.description,
            revision=self.revision,
        )

    def dimension_keys(self) -> tuple[str, ...]:
        """Return every dimension key used by the series, sorted."""
        return tuple(sorted({key for sample in self.samples for key in sample.dimensions}))

    def dimension_values(self, key: str) -> tuple[str, ...]:
        """Return the sorted distinct values of one dimension."""
        name = parse_dimension_key(key)
        found = {sample.dimensions[name] for sample in self.samples if name in sample.dimensions}
        return tuple(sorted(found))

    def filter_dimension(self, key: str, value: str) -> MetricSeries:
        """Return the samples whose dimension equals a value."""
        name = parse_dimension_key(key)
        needle = str(value).strip()
        matched = tuple(sample for sample in self.samples if sample.dimensions.get(name) == needle)
        return MetricSeries(
            name=self.name,
            unit=self.unit,
            samples=matched,
            description=self.description,
            revision=self.revision,
        )

    def value_range(self) -> tuple[float, float] | None:
        """Return the minimum and maximum sample value, if any."""
        if not self.samples:
            return None
        values = self.values()
        return (min(values), max(values))

    def checksum(self) -> str:
        """Return a deterministic checksum of the series content."""
        return hashlib.sha256(canonical_json(self).encode("utf-8")).hexdigest()

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "unit": self.unit.value,
            "description": self.description,
            "revision": self.revision,
            "samples": [sample.as_dict() for sample in self.samples],
        }


@dataclass(frozen=True, slots=True)
class SeriesPoint:
    """One computed point of a windowed aggregation."""

    sequence: int
    value: float

    def __post_init__(self) -> None:
        _non_negative_int(self.sequence, "Point sequence")
        object.__setattr__(self, "value", as_finite_float(self.value, "Point value"))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"sequence": self.sequence, "value": self.value}


@dataclass(frozen=True, slots=True)
class AggregateResult:
    """The outcome of one aggregation over a series."""

    series: str
    kind: AggregationKind
    value: float
    count: int
    window: int = 0
    points: tuple[SeriesPoint, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "series", parse_series_name(self.series))
        object.__setattr__(self, "kind", AggregationKind.parse(self.kind))
        object.__setattr__(self, "value", as_finite_float(self.value, "Aggregate value"))
        _non_negative_int(self.count, "Aggregate count")
        _non_negative_int(self.window, "Aggregate window")
        object.__setattr__(self, "points", tuple(self.points))

    @property
    def is_empty(self) -> bool:
        """Return whether no samples contributed to the result."""
        return self.count == 0

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "series": self.series,
            "kind": self.kind.value,
            "value": self.value,
            "count": self.count,
            "window": self.window,
            "points": [point.as_dict() for point in self.points],
        }


@dataclass(frozen=True, slots=True)
class SeriesStats:
    """A compact descriptive summary of a series."""

    count: int
    total: float
    mean: float
    median: float
    minimum: float
    maximum: float
    p50: float
    p90: float
    p95: float
    p99: float
    stddev: float

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "count": self.count,
            "total": self.total,
            "mean": self.mean,
            "median": self.median,
            "min": self.minimum,
            "max": self.maximum,
            "p50": self.p50,
            "p90": self.p90,
            "p95": self.p95,
            "p99": self.p99,
            "stddev": self.stddev,
        }


@dataclass(frozen=True, slots=True)
class GroupSummary:
    """Aggregate values for one dimension value."""

    dimension: str
    value: str
    count: int
    total: float
    mean: float
    minimum: float
    maximum: float

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "dimension": self.dimension,
            "value": self.value,
            "count": self.count,
            "total": self.total,
            "mean": self.mean,
            "min": self.minimum,
            "max": self.maximum,
        }


@dataclass(frozen=True, slots=True)
class GroupResult:
    """A deterministic grouping of a series by one dimension."""

    series: str
    dimension: str
    groups: tuple[GroupSummary, ...]
    unassigned: int = 0

    @property
    def count(self) -> int:
        """Return the number of samples covered by the grouping."""
        return sum(group.count for group in self.groups) + self.unassigned

    def group(self, value: str) -> GroupSummary | None:
        """Return the summary for one dimension value."""
        for entry in self.groups:
            if entry.value == value:
                return entry
        return None

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "series": self.series,
            "dimension": self.dimension,
            "groups": [group.as_dict() for group in self.groups],
            "unassigned": self.unassigned,
            "count": self.count,
        }


@dataclass(frozen=True, slots=True)
class TimeBucket:
    """One calendar bucket, possibly gap-filled with zeroes."""

    key: str
    start: str
    end: str
    count: int
    total: float
    mean: float
    minimum: float
    maximum: float
    filled: bool = False

    def __post_init__(self) -> None:
        if not self.key:
            raise ValueError("Bucket key cannot be blank")
        object.__setattr__(self, "start", parse_date_text(self.start).isoformat())
        object.__setattr__(self, "end", parse_date_text(self.end).isoformat())
        _non_negative_int(self.count, "Bucket count")
        object.__setattr__(self, "total", as_finite_float(self.total, "Bucket total"))
        object.__setattr__(self, "mean", as_finite_float(self.mean, "Bucket mean"))
        object.__setattr__(self, "minimum", as_finite_float(self.minimum, "Bucket minimum"))
        object.__setattr__(self, "maximum", as_finite_float(self.maximum, "Bucket maximum"))

    @property
    def is_empty(self) -> bool:
        """Return whether the bucket holds no samples."""
        return self.count == 0

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "key": self.key,
            "start": self.start,
            "end": self.end,
            "count": self.count,
            "total": self.total,
            "mean": self.mean,
            "min": self.minimum,
            "max": self.maximum,
            "filled": self.filled,
        }


@dataclass(frozen=True, slots=True)
class BucketResult:
    """A complete, ordered bucketing of a series with gap filling."""

    series: str
    granularity: BucketGranularity
    start: str
    end: str
    buckets: tuple[TimeBucket, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "series", parse_series_name(self.series))
        object.__setattr__(self, "granularity", BucketGranularity.parse(self.granularity))
        object.__setattr__(self, "start", parse_date_text(self.start).isoformat())
        object.__setattr__(self, "end", parse_date_text(self.end).isoformat())
        object.__setattr__(self, "buckets", tuple(self.buckets))

    @property
    def count(self) -> int:
        """Return the number of samples across every bucket."""
        return sum(bucket.count for bucket in self.buckets)

    @property
    def total(self) -> float:
        """Return the sum of every bucket total."""
        return sum(bucket.total for bucket in self.buckets)

    @property
    def gaps(self) -> tuple[TimeBucket, ...]:
        """Return the gap-filled buckets."""
        return tuple(bucket for bucket in self.buckets if bucket.filled)

    def bucket(self, key: str) -> TimeBucket | None:
        """Return one bucket by key."""
        for entry in self.buckets:
            if entry.key == key:
                return entry
        return None

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "series": self.series,
            "granularity": self.granularity.value,
            "start": self.start,
            "end": self.end,
            "count": self.count,
            "total": self.total,
            "buckets": [bucket.as_dict() for bucket in self.buckets],
        }


@dataclass(frozen=True, slots=True)
class Goal:
    """A tracked target for one metric series."""

    goal_id: str
    metric: str
    target: float
    direction: GoalDirection = GoalDirection.INCREASE
    warning_ratio: float = 0.8
    title: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "goal_id", parse_widget_id(self.goal_id))
        object.__setattr__(self, "metric", parse_series_name(self.metric))
        target = as_finite_float(self.target, "Goal target")
        if target <= 0:
            raise ValueError("Goal target must be positive")
        object.__setattr__(self, "target", target)
        object.__setattr__(self, "direction", GoalDirection.parse(self.direction))
        ratio = as_finite_float(self.warning_ratio, "Goal warning ratio")
        if not 0 < ratio <= 1:
            raise ValueError("Goal warning ratio must be in (0, 1]")
        object.__setattr__(self, "warning_ratio", ratio)
        object.__setattr__(self, "title", _short_text(self.title, "Goal title", MAX_LABEL_LENGTH))

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Goal:
        """Build a goal from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Goal payload must be a mapping")
        return cls(
            goal_id=str(raw.get("id", raw.get("goal_id", ""))),
            metric=str(raw.get("metric", "")),
            target=raw.get("target", 0),
            direction=GoalDirection.parse(raw.get("direction", GoalDirection.INCREASE)),
            warning_ratio=raw.get("warning_ratio", 0.8),
            title=str(raw.get("title", "")),
        )

    def progress(self, current: float) -> GoalProgress:
        """Evaluate the goal against a current metric value."""
        return GoalProgress.from_goal(self, current)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.goal_id,
            "metric": self.metric,
            "target": self.target,
            "direction": self.direction.value,
            "warning_ratio": self.warning_ratio,
            "title": self.title,
        }


@dataclass(frozen=True, slots=True)
class GoalProgress:
    """The evaluated state of a goal at one metric value."""

    goal_id: str
    metric: str
    current: float
    target: float
    direction: GoalDirection
    progress: float
    remaining: float
    status: GoalStatus

    @classmethod
    def from_goal(cls, goal: Goal, current: float) -> GoalProgress:
        """Compute progress, remaining distance and status for a goal."""
        value = as_finite_float(current, "Goal current value")
        if goal.direction is GoalDirection.INCREASE:
            achieved = value >= goal.target
            ratio = value / goal.target
            remaining = max(0.0, goal.target - value)
        else:
            achieved = value <= goal.target
            ratio = 1.0 if value <= goal.target else goal.target / value if value > 0 else 0.0
            remaining = max(0.0, value - goal.target)
        progress = max(0.0, min(1.0, ratio))
        if achieved:
            status = GoalStatus.MET
        elif progress >= goal.warning_ratio:
            status = GoalStatus.ON_TRACK
        elif progress >= goal.warning_ratio / 2:
            status = GoalStatus.AT_RISK
        else:
            status = GoalStatus.OFF_TRACK
        return cls(
            goal_id=goal.goal_id,
            metric=goal.metric,
            current=value,
            target=goal.target,
            direction=goal.direction,
            progress=progress,
            remaining=remaining,
            status=status,
        )

    @property
    def achieved(self) -> bool:
        """Return whether the goal target has been met."""
        return self.status is GoalStatus.MET

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.goal_id,
            "metric": self.metric,
            "current": self.current,
            "target": self.target,
            "direction": self.direction.value,
            "progress": self.progress,
            "remaining": self.remaining,
            "status": self.status.value,
            "achieved": self.achieved,
        }


@dataclass(frozen=True, slots=True)
class Widget:
    """A dashboard tile binding a metric to a chart and a grid span."""

    widget_id: str
    title: str
    metric: str
    chart: ChartType = ChartType.BAR
    span: int = 1
    row: int = 0
    column: int = 0
    aggregation: AggregationKind = AggregationKind.MEAN
    limit: int = DEFAULT_WIDGET_LIMIT

    def __post_init__(self) -> None:
        object.__setattr__(self, "widget_id", parse_widget_id(self.widget_id))
        title = self.title.strip()
        if not title or len(title) > MAX_LABEL_LENGTH:
            raise ValueError(f"Widget title must be 1-{MAX_LABEL_LENGTH} characters")
        object.__setattr__(self, "title", title)
        object.__setattr__(self, "metric", parse_series_name(self.metric))
        object.__setattr__(self, "chart", ChartType.parse(self.chart))
        span = _positive_int(self.span, "Widget span")
        if span > MAX_GRID_COLUMNS:
            raise ValueError(f"Widget span cannot exceed {MAX_GRID_COLUMNS}")
        object.__setattr__(self, "span", span)
        _non_negative_int(self.row, "Widget row")
        _non_negative_int(self.column, "Widget column")
        if self.row > MAX_GRID_ROWS:
            raise ValueError(f"Widget row cannot exceed {MAX_GRID_ROWS}")
        if self.column >= MAX_GRID_COLUMNS:
            raise ValueError(f"Widget column cannot exceed {MAX_GRID_COLUMNS - 1}")
        object.__setattr__(self, "aggregation", AggregationKind.parse(self.aggregation))
        limit = _positive_int(self.limit, "Widget limit")
        if limit > MAX_WIDGET_LIMIT:
            raise ValueError(f"Widget limit cannot exceed {MAX_WIDGET_LIMIT}")

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Widget:
        """Build a widget from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Widget payload must be a mapping")
        return cls(
            widget_id=str(raw.get("id", raw.get("widget_id", ""))),
            title=str(raw.get("title", "")),
            metric=str(raw.get("metric", "")),
            chart=ChartType.parse(raw.get("chart", ChartType.BAR)),
            span=int(raw.get("span", 1)),
            row=int(raw.get("row", 0)),
            column=int(raw.get("column", 0)),
            aggregation=AggregationKind.parse(raw.get("aggregation", AggregationKind.MEAN)),
            limit=int(raw.get("limit", DEFAULT_WIDGET_LIMIT)),
        )

    @property
    def key(self) -> tuple[int, int, str]:
        """Return the sort key used for stable widget ordering."""
        return (self.row, self.column, self.widget_id)

    def with_position(self, row: int, column: int) -> Widget:
        """Return a copy at a new grid position."""
        return Widget(
            widget_id=self.widget_id,
            title=self.title,
            metric=self.metric,
            chart=self.chart,
            span=self.span,
            row=row,
            column=column,
            aggregation=self.aggregation,
            limit=self.limit,
        )

    def with_span(self, span: int) -> Widget:
        """Return a copy with a new span."""
        return Widget(
            widget_id=self.widget_id,
            title=self.title,
            metric=self.metric,
            chart=self.chart,
            span=span,
            row=self.row,
            column=self.column,
            aggregation=self.aggregation,
            limit=self.limit,
        )

    def with_chart(self, chart: ChartType | str) -> Widget:
        """Return a copy rendered with a different chart type."""
        return Widget(
            widget_id=self.widget_id,
            title=self.title,
            metric=self.metric,
            chart=ChartType.parse(chart),
            span=self.span,
            row=self.row,
            column=self.column,
            aggregation=self.aggregation,
            limit=self.limit,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.widget_id,
            "title": self.title,
            "metric": self.metric,
            "chart": self.chart.value,
            "span": self.span,
            "row": self.row,
            "column": self.column,
            "aggregation": self.aggregation.value,
            "limit": self.limit,
        }


@dataclass(frozen=True, slots=True)
class GridPlacement:
    """The resolved position of a widget after collision handling."""

    widget_id: str
    row: int
    column: int
    span: int
    moved: bool = False

    def cells(self) -> tuple[tuple[int, int], ...]:
        """Return every grid cell covered by the placement."""
        return tuple((self.row, self.column + offset) for offset in range(self.span))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.widget_id,
            "row": self.row,
            "column": self.column,
            "span": self.span,
            "moved": self.moved,
        }


def _next_free_slot(
    occupied: set[tuple[int, int]],
    columns: int,
    span: int,
) -> tuple[int, int]:
    """Return the first free slot scanning rows top to bottom."""
    row = 0
    while row <= MAX_GRID_ROWS:
        for column in range(columns - span + 1):
            if all((row, column + offset) not in occupied for offset in range(span)):
                return (row, column)
        row += 1
    raise ValueError("Dashboard grid has no free slot")


def place_widgets(
    widgets: Sequence[Widget],
    columns: int = DEFAULT_GRID_COLUMNS,
) -> tuple[GridPlacement, ...]:
    """Resolve widget positions, moving colliding tiles to the next free slot."""
    width = _positive_int(columns, "Grid columns")
    if width > MAX_GRID_COLUMNS:
        raise ValueError(f"Grid supports at most {MAX_GRID_COLUMNS} columns")
    occupied: set[tuple[int, int]] = set()
    placements: list[GridPlacement] = []
    seen: set[str] = set()
    for widget in widgets:
        if not isinstance(widget, Widget):
            raise ValueError("Dashboard widgets must be Widget values")
        if widget.widget_id in seen:
            raise ValueError(f"Duplicate widget id: {widget.widget_id}")
        seen.add(widget.widget_id)
        span = min(widget.span, width)
        row, column = widget.row, widget.column
        collides = column + span > width or any(
            (row, column + offset) in occupied for offset in range(span)
        )
        moved = False
        if collides:
            row, column = _next_free_slot(occupied, width, span)
            moved = True
        for offset in range(span):
            occupied.add((row, column + offset))
        placements.append(
            GridPlacement(
                widget_id=widget.widget_id,
                row=row,
                column=column,
                span=span,
                moved=moved,
            )
        )
    return tuple(sorted(placements, key=lambda item: (item.row, item.column, item.widget_id)))


def layout_rows(placements: Sequence[GridPlacement]) -> int:
    """Return the number of grid rows covered by placements."""
    return 0 if not placements else max(item.row for item in placements) + 1


def layout_collisions(placements: Sequence[GridPlacement]) -> tuple[str, ...]:
    """Return widget ids whose cells overlap earlier placements."""
    occupied: set[tuple[int, int]] = set()
    collisions: list[str] = []
    for placement in placements:
        cells = placement.cells()
        if any(cell in occupied for cell in cells):
            collisions.append(placement.widget_id)
            continue
        occupied.update(cells)
    return tuple(collisions)


@dataclass(frozen=True, slots=True)
class Dashboard:
    """A named grid of analytics widgets."""

    dashboard_id: str
    title: str
    columns: int = DEFAULT_GRID_COLUMNS
    widgets: tuple[Widget, ...] = ()
    revision: int = 1

    def __post_init__(self) -> None:
        object.__setattr__(self, "dashboard_id", parse_widget_id(self.dashboard_id))
        title = self.title.strip()
        if not title or len(title) > MAX_LABEL_LENGTH:
            raise ValueError(f"Dashboard title must be 1-{MAX_LABEL_LENGTH} characters")
        object.__setattr__(self, "title", title)
        columns = _positive_int(self.columns, "Dashboard columns")
        if columns > MAX_GRID_COLUMNS:
            raise ValueError(f"Dashboard supports at most {MAX_GRID_COLUMNS} columns")
        entries = tuple(self.widgets)
        if len(entries) > MAX_WIDGETS:
            raise ValueError(f"A dashboard supports at most {MAX_WIDGETS} widgets")
        if len({widget.widget_id for widget in entries}) != len(entries):
            raise ValueError("Dashboard widget ids must be unique")
        for widget in entries:
            if not isinstance(widget, Widget):
                raise ValueError("Dashboard widgets must be Widget values")
        object.__setattr__(self, "widgets", entries)
        _positive_int(self.revision, "Dashboard revision")

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Dashboard:
        """Build a dashboard from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Dashboard payload must be a mapping")
        entries = raw.get("widgets", ())
        if isinstance(entries, (str, bytes)) or not isinstance(entries, Sequence):
            raise ValueError("Dashboard widgets must be a sequence")
        return cls(
            dashboard_id=str(raw.get("id", raw.get("dashboard_id", ""))),
            title=str(raw.get("title", "")),
            columns=int(raw.get("columns", DEFAULT_GRID_COLUMNS)),
            widgets=tuple(Widget.from_dict(entry) for entry in entries),
            revision=int(raw.get("revision", 1)),
        )

    def widget(self, widget_id: str) -> Widget | None:
        """Return one widget by identifier."""
        needle = str(widget_id).strip().casefold()
        for entry in self.widgets:
            if entry.widget_id == needle:
                return entry
        return None

    def with_widget(self, widget: Widget) -> Dashboard:
        """Return a copy with a widget added or replaced."""
        entries = tuple(entry for entry in self.widgets if entry.widget_id != widget.widget_id)
        return Dashboard(
            dashboard_id=self.dashboard_id,
            title=self.title,
            columns=self.columns,
            widgets=(*entries, widget),
            revision=self.revision + 1,
        )

    def without_widget(self, widget_id: str) -> Dashboard:
        """Return a copy without one widget."""
        needle = str(widget_id).strip().casefold()
        return Dashboard(
            dashboard_id=self.dashboard_id,
            title=self.title,
            columns=self.columns,
            widgets=tuple(entry for entry in self.widgets if entry.widget_id != needle),
            revision=self.revision + 1,
        )

    def moved_widget(self, widget_id: str, row: int, column: int) -> Dashboard:
        """Return a copy with one widget repositioned."""
        current = self.widget(widget_id)
        if current is None:
            raise KeyError(widget_id)
        return self.with_widget(current.with_position(row, column))

    def resized_widget(self, widget_id: str, span: int) -> Dashboard:
        """Return a copy with one widget resized."""
        current = self.widget(widget_id)
        if current is None:
            raise KeyError(widget_id)
        return self.with_widget(current.with_span(span))

    def with_revision(self, revision: int) -> Dashboard:
        """Return a copy stamped with a different revision."""
        return Dashboard(
            dashboard_id=self.dashboard_id,
            title=self.title,
            columns=self.columns,
            widgets=self.widgets,
            revision=revision,
        )

    def placements(self) -> tuple[GridPlacement, ...]:
        """Return collision-free placements for every widget."""
        return place_widgets(self.widgets, self.columns)

    def rows(self) -> int:
        """Return the number of rows used by the resolved layout."""
        return layout_rows(self.placements())

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.dashboard_id,
            "title": self.title,
            "columns": self.columns,
            "revision": self.revision,
            "widgets": [widget.as_dict() for widget in self.widgets],
        }


@dataclass(frozen=True, slots=True)
class BarRect:
    """One bar in a bar chart geometry."""

    index: int
    key: str
    value: float
    x: float
    y: float
    width: float
    height: float
    ratio: float

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "index": self.index,
            "key": self.key,
            "value": self.value,
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
            "ratio": self.ratio,
        }


@dataclass(frozen=True, slots=True)
class BarGeometry:
    """Deterministic geometry for a bar chart."""

    bars: tuple[BarRect, ...]
    width: float
    height: float
    max_value: float
    baseline: float

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": ChartType.BAR.value,
            "bars": [bar.as_dict() for bar in self.bars],
            "width": self.width,
            "height": self.height,
            "max_value": self.max_value,
            "baseline": self.baseline,
        }


@dataclass(frozen=True, slots=True)
class ChartPoint:
    """One plotted point in a line or sparkline geometry."""

    index: int
    key: str
    value: float
    x: float
    y: float

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "index": self.index,
            "key": self.key,
            "value": self.value,
            "x": self.x,
            "y": self.y,
        }


@dataclass(frozen=True, slots=True)
class LineGeometry:
    """Deterministic geometry for a line chart."""

    points: tuple[ChartPoint, ...]
    path: str
    width: float
    height: float
    min_value: float
    max_value: float

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": ChartType.LINE.value,
            "points": [point.as_dict() for point in self.points],
            "path": self.path,
            "width": self.width,
            "height": self.height,
            "min_value": self.min_value,
            "max_value": self.max_value,
        }


@dataclass(frozen=True, slots=True)
class SparklineGeometry:
    """Deterministic geometry for an inline sparkline."""

    points: tuple[ChartPoint, ...]
    path: str
    width: float
    height: float
    min_value: float
    max_value: float

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": ChartType.SPARKLINE.value,
            "points": [point.as_dict() for point in self.points],
            "path": self.path,
            "width": self.width,
            "height": self.height,
            "min_value": self.min_value,
            "max_value": self.max_value,
        }


@dataclass(frozen=True, slots=True)
class DonutArc:
    """One ring segment of a donut chart."""

    index: int
    label: str
    value: float
    ratio: float
    start_angle: float
    end_angle: float
    large_arc: bool
    path: str

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "index": self.index,
            "label": self.label,
            "value": self.value,
            "ratio": self.ratio,
            "start_angle": self.start_angle,
            "end_angle": self.end_angle,
            "large_arc": self.large_arc,
            "path": self.path,
        }


@dataclass(frozen=True, slots=True)
class DonutGeometry:
    """Deterministic geometry for a donut chart."""

    arcs: tuple[DonutArc, ...]
    total: float
    radius: float
    thickness: float
    center_x: float
    center_y: float

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": ChartType.DONUT.value,
            "arcs": [arc.as_dict() for arc in self.arcs],
            "total": self.total,
            "radius": self.radius,
            "thickness": self.thickness,
            "center_x": self.center_x,
            "center_y": self.center_y,
        }


ChartGeometry = BarGeometry | LineGeometry | SparklineGeometry | DonutGeometry


def placement_map(
    placements: Iterable[GridPlacement],
) -> dict[str, GridPlacement]:
    """Index placements by widget id."""
    return {placement.widget_id: placement for placement in placements}


def series_keys(series: Iterable[MetricSeries]) -> tuple[str, ...]:
    """Return sorted series names."""
    return tuple(sorted(entry.name for entry in series))


def best_goal_status(statuses: Iterable[GoalStatus]) -> GoalStatus:
    """Return the best status in a collection, defaulting to off-track."""
    ordered = tuple(statuses)
    if not ordered:
        return GoalStatus.OFF_TRACK
    return max(ordered, key=lambda status: status.rank)


def issue(code: str, message: str, path: str = "") -> ValidationIssue:
    """Build one structured validation issue."""
    return ValidationIssue(code=code, message=message, path=path)
