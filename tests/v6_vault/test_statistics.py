from __future__ import annotations

import pytest

from redscribe.v6.vault.statistics import (
    HistogramBucket,
    KindBreakdown,
    NumericSummary,
    TagFrequency,
    VaultStatistics,
    compare_statistics,
    compute_statistics,
    size_histogram,
    statistics_summary,
    summarize,
)
from redscribe.v6.vault.types import (
    Document,
    DocumentId,
    DocumentKind,
    Snapshot,
    SnapshotEntry,
    SnapshotKind,
)


def make_doc(
    value: str,
    *,
    kind: DocumentKind = DocumentKind.NOTE,
    title: str = "Title",
    body: str = "body",
    revision: int = 1,
    size: int = 10,
    created: int = 1,
    updated: int | None = None,
    tags: tuple[str, ...] = (),
) -> Document:
    return Document(
        id=DocumentId(kind=kind, value=value),
        kind=kind,
        title=title,
        body=body,
        revision=revision,
        checksum="aa",
        size=size,
        created_tick=created,
        updated_tick=created if updated is None else updated,
        tags=tags,
    )


def make_snapshot(identifier: str = "s1", *, tick: int = 1) -> Snapshot:
    entries = (
        SnapshotEntry("objects/note/a/1.json", "aaa", 10, 1),
        SnapshotEntry("objects/note/b/1.json", "bbb", 20, 1),
    )
    return Snapshot(
        id=identifier,
        kind=SnapshotKind.MANUAL,
        label="baseline",
        created_tick=tick,
        entries=entries,
        checksum="aa",
        size=30,
    )


def test_summarize_empty_and_values() -> None:
    empty = summarize(())
    assert empty.count == 0
    assert empty.total == 0
    assert empty.mean == 0.0
    assert empty.spread == 0

    summary = summarize([1, 2, 3, 4])
    assert summary.count == 4
    assert summary.total == 10
    assert summary.minimum == 1
    assert summary.maximum == 4
    assert summary.mean == 2.5
    assert summary.median == 2.5
    assert summary.p90 == pytest.approx(3.7)
    assert summary.p95 == pytest.approx(3.85)
    assert summary.spread == 3

    with pytest.raises(ValueError):
        summarize([1, -1])


def test_numeric_summary_roundtrip_and_validation() -> None:
    summary = NumericSummary(
        count=3,
        total=9,
        minimum=1,
        maximum=5,
        mean=3.0,
        median=3.0,
        p90=4.6,
        p95=4.8,
    )
    assert summary.as_dict()["spread"] == 4
    assert NumericSummary.from_dict(summary.as_dict()) == summary

    with pytest.raises(ValueError):
        NumericSummary(
            count=0,
            total=1,
            minimum=0,
            maximum=0,
            mean=0.0,
            median=0.0,
            p90=0.0,
            p95=0.0,
        )
    with pytest.raises(ValueError):
        NumericSummary(
            count=1,
            total=1,
            minimum=5,
            maximum=1,
            mean=1.0,
            median=1.0,
            p90=1.0,
            p95=1.0,
        )


def test_kind_breakdown_and_tag_frequency() -> None:
    breakdown = KindBreakdown(
        kind=DocumentKind.NOTE,
        document_count=2,
        revision_count=5,
        total_bytes=30,
    )
    assert breakdown.average_bytes == 15.0
    assert breakdown.revision_average == 2.5
    assert KindBreakdown.from_dict(breakdown.as_dict()) == breakdown

    empty = KindBreakdown(
        kind="finding",
        document_count=0,
        revision_count=0,
        total_bytes=0,
    )
    assert empty.average_bytes == 0.0
    assert empty.revision_average == 0.0

    frequency = TagFrequency(tag=" Alpha ", count=3, total_bytes=30)
    assert frequency.tag == "alpha"
    assert frequency.average_bytes == 10.0
    assert TagFrequency.from_dict(frequency.as_dict()) == frequency

    empty_frequency = TagFrequency(tag="beta", count=0, total_bytes=0)
    assert empty_frequency.average_bytes == 0.0
    with pytest.raises(ValueError):
        TagFrequency(tag=" ", count=1, total_bytes=1)


def test_histogram_bucket_contains_and_labels() -> None:
    bucket = HistogramBucket(lower=10, upper=20, count=3)
    assert bucket.contains(10)
    assert bucket.contains(19)
    assert not bucket.contains(20)
    assert not bucket.contains(9)
    assert bucket.label == "10-19"
    assert bucket.as_dict()["label"] == "10-19"

    tail = HistogramBucket(lower=30, upper=None, count=1)
    assert tail.contains(1000)
    assert not tail.contains(29)
    assert tail.label == ">=30"

    with pytest.raises(ValueError):
        HistogramBucket(lower=5, upper=5, count=0)
    with pytest.raises(ValueError):
        HistogramBucket(lower=-1, upper=None, count=0)


def test_size_histogram_shapes() -> None:
    assert size_histogram([]) == ()
    assert size_histogram([make_doc("a", size=0), make_doc("b", size=0)]) == (
        HistogramBucket(lower=0, upper=None, count=2),
    )

    documents = [make_doc(f"d{index}", size=index) for index in range(10)]
    histogram = size_histogram(documents, buckets=4)
    assert len(histogram) == 4
    assert sum(bucket.count for bucket in histogram) == 10
    assert histogram[0].lower == 0
    assert histogram[-1].upper is None

    with pytest.raises(ValueError):
        size_histogram(documents, buckets=0)


def test_compute_statistics_counts_and_breakdowns() -> None:
    documents = [
        make_doc(
            "a",
            kind=DocumentKind.NOTE,
            revision=1,
            size=10,
            created=2,
            updated=3,
            tags=("alpha", "beta"),
        ),
        make_doc(
            "b",
            kind=DocumentKind.NOTE,
            revision=3,
            size=20,
            created=1,
            updated=5,
            tags=("alpha",),
        ),
        make_doc(
            "c",
            kind=DocumentKind.FINDING,
            revision=2,
            size=30,
            created=4,
            updated=4,
            tags=("gamma",),
        ),
    ]
    statistics = compute_statistics(documents, [make_snapshot(tick=1)], top_tags=2)

    assert statistics.document_count == 3
    assert statistics.revision_count == 6
    assert statistics.snapshot_count == 1
    assert statistics.snapshot_bytes == 30
    assert statistics.total_bytes == 60
    assert statistics.unique_tags == 3
    assert statistics.average_document_bytes == 20.0
    assert statistics.average_revisions == 2.0
    assert statistics.newest_tick == 5
    assert statistics.oldest_tick == 1

    assert [item.kind for item in statistics.kinds] == [
        DocumentKind.FINDING,
        DocumentKind.NOTE,
    ]
    note = statistics.kind_for("note")
    assert note is not None
    assert note.document_count == 2
    assert note.revision_count == 4
    assert note.total_bytes == 30
    assert note.average_bytes == 15.0
    assert statistics.kind_for(DocumentKind.REPORT) is None

    assert [(item.tag, item.count) for item in statistics.top_tags] == [
        ("alpha", 2),
        ("beta", 1),
    ]
    assert statistics.tag_for("alpha") is not None
    assert statistics.tag_for("missing") is None

    assert statistics.sizes.total == 60
    assert statistics.sizes.maximum == 30
    assert statistics.revisions.maximum == 3
    assert statistics.created_ticks.minimum == 1
    assert statistics.updated_ticks.maximum == 5
    assert sum(bucket.count for bucket in statistics.histogram) == 3

    payload = statistics.as_dict()
    assert payload["document_count"] == 3
    assert payload["kinds"][0]["kind"] == "finding"
    assert payload["top_tags"][0]["tag"] == "alpha"


def test_compute_statistics_empty_and_limits() -> None:
    statistics = compute_statistics((), ())
    assert statistics.document_count == 0
    assert statistics.unique_tags == 0
    assert statistics.average_document_bytes == 0.0
    assert statistics.average_revisions == 0.0
    assert statistics.newest_tick is None
    assert statistics.oldest_tick is None
    assert statistics.kinds == ()
    assert statistics.top_tags == ()
    assert statistics.histogram == ()

    no_tags = compute_statistics([make_doc("a", tags=("alpha",))], top_tags=0)
    assert no_tags.unique_tags == 1
    assert no_tags.top_tags == ()

    with pytest.raises(ValueError):
        compute_statistics([], top_tags=-1)
    with pytest.raises(ValueError):
        compute_statistics([], histogram_buckets=0)


def test_compare_and_summary() -> None:
    before = compute_statistics([make_doc("a", revision=1, size=10)], ())
    after = compute_statistics(
        [make_doc("a", revision=2, size=15), make_doc("b", size=5)], (make_snapshot(),)
    )
    delta = compare_statistics(before, after)
    assert delta["document_count"] == 1
    assert delta["revision_count"] == 2
    assert delta["snapshot_count"] == 1
    assert delta["total_bytes"] == 10
    assert delta["unique_tags"] == 0
    assert delta["average_document_bytes"] == pytest.approx(0.0)
    assert delta["average_revisions"] == pytest.approx(0.5)

    summary = statistics_summary(after)
    assert summary["documents"] == 2
    assert summary["snapshots"] == 1
    assert summary["kinds"] == 1

    assert VaultStatistics.__dataclass_fields__["document_count"].name == "document_count"
