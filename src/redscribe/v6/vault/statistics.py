"""Aggregate statistics over vault documents and snapshots.

The storage engine already exposes coarse counters through :class:`StoreStats`.
This module adds the analytical layer used by dashboards and the reporting
front end: per-kind breakdowns, tag frequency tables, size and revision
summaries with percentiles, and a byte histogram that can be rendered without
re-reading every object.

Every function is pure and operates on in-memory value objects, which keeps the
calculations easy to test and free of filesystem side effects.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from .types import Document, DocumentKind, Snapshot, ensure_size, validate_kind


def _percentile(ordered: Sequence[int], fraction: float) -> float:
    """Return a linearly interpolated percentile of an ordered sequence."""

    if not ordered:
        return 0.0
    if fraction <= 0.0:
        return float(ordered[0])
    if fraction >= 1.0:
        return float(ordered[-1])
    rank = (len(ordered) - 1) * fraction
    lower = math.floor(rank)
    upper = math.ceil(rank)
    if lower == upper:
        return float(ordered[lower])
    weight = rank - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


@dataclass(frozen=True, slots=True)
class NumericSummary:
    """Summary statistics for a collection of non-negative integers."""

    count: int
    total: int
    minimum: int
    maximum: int
    mean: float
    median: float
    p90: float
    p95: float

    def __post_init__(self) -> None:
        count = ensure_size(self.count, "count")
        total = ensure_size(self.total, "total")
        minimum = ensure_size(self.minimum, "minimum")
        maximum = ensure_size(self.maximum, "maximum")
        if count == 0 and (total or minimum or maximum):
            raise ValueError("empty summaries must not carry values")
        if count > 0 and minimum > maximum:
            raise ValueError("minimum must not exceed maximum")
        object.__setattr__(self, "minimum", minimum)
        object.__setattr__(self, "maximum", maximum)

    @property
    def spread(self) -> int:
        """Return the difference between the largest and smallest values."""

        return self.maximum - self.minimum

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "count": self.count,
            "total": self.total,
            "minimum": self.minimum,
            "maximum": self.maximum,
            "mean": self.mean,
            "median": self.median,
            "p90": self.p90,
            "p95": self.p95,
            "spread": self.spread,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> NumericSummary:
        """Build a summary from a serialized mapping."""

        return cls(
            count=int(payload["count"]),
            total=int(payload["total"]),
            minimum=int(payload["minimum"]),
            maximum=int(payload["maximum"]),
            mean=float(payload["mean"]),
            median=float(payload["median"]),
            p90=float(payload["p90"]),
            p95=float(payload["p95"]),
        )


def summarize(values: Iterable[int]) -> NumericSummary:
    """Return a :class:`NumericSummary` for ``values``."""

    ordered = sorted(ensure_size(value, "value") for value in values)
    if not ordered:
        return NumericSummary(
            count=0,
            total=0,
            minimum=0,
            maximum=0,
            mean=0.0,
            median=0.0,
            p90=0.0,
            p95=0.0,
        )
    total = sum(ordered)
    count = len(ordered)
    return NumericSummary(
        count=count,
        total=total,
        minimum=ordered[0],
        maximum=ordered[-1],
        mean=total / count,
        median=_percentile(ordered, 0.5),
        p90=_percentile(ordered, 0.9),
        p95=_percentile(ordered, 0.95),
    )


@dataclass(frozen=True, slots=True)
class KindBreakdown:
    """Aggregate counters for one :class:`DocumentKind`."""

    kind: DocumentKind
    document_count: int
    revision_count: int
    total_bytes: int

    def __post_init__(self) -> None:
        kind = validate_kind(self.kind)
        ensure_size(self.document_count, "document_count")
        ensure_size(self.revision_count, "revision_count")
        ensure_size(self.total_bytes, "total_bytes")
        object.__setattr__(self, "kind", kind)

    @property
    def average_bytes(self) -> float:
        """Return the average body size for documents of this kind."""

        if self.document_count == 0:
            return 0.0
        return self.total_bytes / self.document_count

    @property
    def revision_average(self) -> float:
        """Return the average head revision for documents of this kind."""

        if self.document_count == 0:
            return 0.0
        return self.revision_count / self.document_count

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "kind": self.kind.value,
            "document_count": self.document_count,
            "revision_count": self.revision_count,
            "total_bytes": self.total_bytes,
            "average_bytes": self.average_bytes,
            "revision_average": self.revision_average,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> KindBreakdown:
        """Build a breakdown from a serialized mapping."""

        return cls(
            kind=validate_kind(str(payload["kind"])),
            document_count=int(payload["document_count"]),
            revision_count=int(payload["revision_count"]),
            total_bytes=int(payload["total_bytes"]),
        )


@dataclass(frozen=True, slots=True)
class TagFrequency:
    """How often one tag occurs and how many bytes it accounts for."""

    tag: str
    count: int
    total_bytes: int

    def __post_init__(self) -> None:
        tag = self.tag.strip().lower()
        if not tag:
            raise ValueError("tag must not be empty")
        ensure_size(self.count, "count")
        ensure_size(self.total_bytes, "total_bytes")
        object.__setattr__(self, "tag", tag)

    @property
    def average_bytes(self) -> float:
        """Return the average body size for documents carrying the tag."""

        if self.count == 0:
            return 0.0
        return self.total_bytes / self.count

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "tag": self.tag,
            "count": self.count,
            "total_bytes": self.total_bytes,
            "average_bytes": self.average_bytes,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> TagFrequency:
        """Build a tag frequency from a serialized mapping."""

        return cls(
            tag=str(payload["tag"]),
            count=int(payload["count"]),
            total_bytes=int(payload["total_bytes"]),
        )


@dataclass(frozen=True, slots=True)
class HistogramBucket:
    """A half-open byte-size bucket ``[lower, upper)``."""

    lower: int
    upper: int | None
    count: int

    def __post_init__(self) -> None:
        lower = ensure_size(self.lower, "lower")
        if self.upper is not None:
            upper = ensure_size(self.upper, "upper")
            if upper <= lower:
                raise ValueError("histogram upper bound must exceed lower bound")
        ensure_size(self.count, "count")
        object.__setattr__(self, "lower", lower)

    def contains(self, value: int) -> bool:
        """Return whether ``value`` falls inside the bucket."""

        if value < self.lower:
            return False
        return self.upper is None or value < self.upper

    @property
    def label(self) -> str:
        """Return a human readable bucket label."""

        if self.upper is None:
            return f">={self.lower}"
        return f"{self.lower}-{self.upper - 1}"

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {"lower": self.lower, "upper": self.upper, "count": self.count, "label": self.label}


def size_histogram(
    documents: Iterable[Document], *, buckets: int = 8
) -> tuple[HistogramBucket, ...]:
    """Return an equal-width histogram of document body sizes."""

    if buckets < 1:
        raise ValueError("buckets must be >= 1")
    sizes = [document.size for document in documents]
    if not sizes:
        return ()
    largest = max(sizes)
    if largest == 0:
        return (HistogramBucket(0, None, len(sizes)),)
    width = max(1, math.ceil((largest + 1) / buckets))
    edges = list(range(0, (buckets * width) + width, width))
    counters: list[int] = [0 for _ in range(buckets)]
    for size in sizes:
        index = size // width
        if index >= buckets:
            index = buckets - 1
        counters[index] += 1
    result: list[HistogramBucket] = []
    for index, count in enumerate(counters):
        lower = edges[index]
        upper: int | None = edges[index + 1] if index + 1 < buckets else None
        result.append(HistogramBucket(lower, upper, count))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class VaultStatistics:
    """A complete analytical snapshot of a vault's contents."""

    document_count: int
    revision_count: int
    snapshot_count: int
    snapshot_bytes: int
    total_bytes: int
    unique_tags: int
    kinds: tuple[KindBreakdown, ...]
    top_tags: tuple[TagFrequency, ...]
    sizes: NumericSummary
    revisions: NumericSummary
    created_ticks: NumericSummary
    updated_ticks: NumericSummary
    histogram: tuple[HistogramBucket, ...]

    def __post_init__(self) -> None:
        for name in ("document_count", "revision_count", "snapshot_count", "snapshot_bytes"):
            ensure_size(getattr(self, name), name)
        ensure_size(self.total_bytes, "total_bytes")
        ensure_size(self.unique_tags, "unique_tags")
        kinds = tuple(sorted(self.kinds, key=lambda item: item.kind.value))
        tags = tuple(sorted(self.top_tags, key=lambda item: -item.count))
        object.__setattr__(self, "kinds", kinds)
        object.__setattr__(self, "top_tags", tags)

    @property
    def average_document_bytes(self) -> float:
        """Return the average document body size across the vault."""

        if self.document_count == 0:
            return 0.0
        return self.total_bytes / self.document_count

    @property
    def average_revisions(self) -> float:
        """Return the average number of revisions per document."""

        if self.document_count == 0:
            return 0.0
        return self.revision_count / self.document_count

    @property
    def newest_tick(self) -> int | None:
        """Return the most recent update tick, if any documents exist."""

        if self.updated_ticks.count == 0:
            return None
        return self.updated_ticks.maximum

    @property
    def oldest_tick(self) -> int | None:
        """Return the earliest creation tick, if any documents exist."""

        if self.created_ticks.count == 0:
            return None
        return self.created_ticks.minimum

    def kind_for(self, kind: DocumentKind | str) -> KindBreakdown | None:
        """Return the breakdown for ``kind`` if present."""

        wanted = validate_kind(kind)
        for breakdown in self.kinds:
            if breakdown.kind is wanted:
                return breakdown
        return None

    def tag_for(self, tag: str) -> TagFrequency | None:
        """Return the frequency record for ``tag`` if present."""

        wanted = tag.strip().lower()
        for frequency in self.top_tags:
            if frequency.tag == wanted:
                return frequency
        return None

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "document_count": self.document_count,
            "revision_count": self.revision_count,
            "snapshot_count": self.snapshot_count,
            "snapshot_bytes": self.snapshot_bytes,
            "total_bytes": self.total_bytes,
            "unique_tags": self.unique_tags,
            "average_document_bytes": self.average_document_bytes,
            "average_revisions": self.average_revisions,
            "oldest_tick": self.oldest_tick,
            "newest_tick": self.newest_tick,
            "kinds": [item.as_dict() for item in self.kinds],
            "top_tags": [item.as_dict() for item in self.top_tags],
            "sizes": self.sizes.as_dict(),
            "revisions": self.revisions.as_dict(),
            "created_ticks": self.created_ticks.as_dict(),
            "updated_ticks": self.updated_ticks.as_dict(),
            "histogram": [bucket.as_dict() for bucket in self.histogram],
        }


def compute_statistics(
    documents: Iterable[Document],
    snapshots: Iterable[Snapshot] = (),
    *,
    top_tags: int = 10,
    histogram_buckets: int = 8,
) -> VaultStatistics:
    """Compute :class:`VaultStatistics` for ``documents`` and ``snapshots``."""

    if top_tags < 0:
        raise ValueError("top_tags must be non-negative")
    document_list = list(documents)
    snapshot_list = list(snapshots)

    kind_documents: Counter[DocumentKind] = Counter()
    kind_revisions: Counter[DocumentKind] = Counter()
    kind_bytes: Counter[DocumentKind] = Counter()
    tag_counts: Counter[str] = Counter()
    tag_bytes: Counter[str] = Counter()

    for document in document_list:
        kind_documents[document.kind] += 1
        kind_revisions[document.kind] += document.revision
        kind_bytes[document.kind] += document.size
        for tag in document.tags:
            tag_counts[tag] += 1
            tag_bytes[tag] += document.size

    kinds = tuple(
        KindBreakdown(
            kind=kind,
            document_count=kind_documents[kind],
            revision_count=kind_revisions[kind],
            total_bytes=kind_bytes[kind],
        )
        for kind in sorted(kind_documents, key=lambda item: item.value)
    )
    frequencies = [
        TagFrequency(tag=tag, count=count, total_bytes=tag_bytes[tag])
        for tag, count in tag_counts.items()
    ]
    frequencies.sort(key=lambda item: (-item.count, item.tag))
    selected_tags = tuple(frequencies[:top_tags]) if top_tags else ()

    return VaultStatistics(
        document_count=len(document_list),
        revision_count=sum(document.revision for document in document_list),
        snapshot_count=len(snapshot_list),
        snapshot_bytes=sum(snapshot.total_size for snapshot in snapshot_list),
        total_bytes=sum(document.size for document in document_list),
        unique_tags=len(tag_counts),
        kinds=kinds,
        top_tags=selected_tags,
        sizes=summarize(document.size for document in document_list),
        revisions=summarize(document.revision for document in document_list),
        created_ticks=summarize(document.created_tick for document in document_list),
        updated_ticks=summarize(document.updated_tick for document in document_list),
        histogram=size_histogram(document_list, buckets=histogram_buckets),
    )


def compare_statistics(before: VaultStatistics, after: VaultStatistics) -> dict[str, Any]:
    """Return the deltas between two statistics snapshots."""

    return {
        "document_count": after.document_count - before.document_count,
        "revision_count": after.revision_count - before.revision_count,
        "snapshot_count": after.snapshot_count - before.snapshot_count,
        "total_bytes": after.total_bytes - before.total_bytes,
        "unique_tags": after.unique_tags - before.unique_tags,
        "average_document_bytes": after.average_document_bytes - before.average_document_bytes,
        "average_revisions": after.average_revisions - before.average_revisions,
    }


def statistics_summary(statistics: VaultStatistics) -> dict[str, Any]:
    """Return a compact summary suitable for an API meta block."""

    return {
        "documents": statistics.document_count,
        "revisions": statistics.revision_count,
        "snapshots": statistics.snapshot_count,
        "bytes": statistics.total_bytes,
        "tags": statistics.unique_tags,
        "kinds": len(statistics.kinds),
        "newest_tick": statistics.newest_tick,
        "oldest_tick": statistics.oldest_tick,
    }
