"""Tests for the workbench activity timeline."""

from __future__ import annotations

from redscribe.v5.workbench.activity import (
    ActivityDigest,
    ActivityStore,
    collapse_entries,
    severity_counts,
)
from redscribe.v5.workbench.types import ActivityCursor, ActivitySeverity


def seeded() -> ActivityStore:
    store = ActivityStore()
    store.append("finding.created", "user", "Added F-1", "F-1", tags=("finding",))
    store.append("note.saved", "user", "Saved note", "N-1", ActivitySeverity.SUCCESS)
    store.append("export.failed", "system", "Export failed", "R-1", ActivitySeverity.ERROR)
    store.append("note.saved", "user", "Saved note", "N-1", ActivitySeverity.SUCCESS)
    return store


def test_append_assigns_monotonic_sequences() -> None:
    store = seeded()
    assert [entry.sequence for entry in store.entries] == [1, 2, 3, 4]
    assert store.sequence == 4
    assert store.latest is not None
    assert store.latest.summary == "Saved note"
    assert store.append("x.y", "user", "More").sequence == 5


def test_append_rejects_blank_fields_and_bounded_store_trims() -> None:
    store = ActivityStore(limit=3)
    for index in range(6):
        store.append("tick", "system", f"Event {index}")
    assert [entry.sequence for entry in store.entries] == [4, 5, 6]
    assert store.latest is not None
    assert store.latest.sequence == 6
    try:
        store.append(" ", "user", "bad")
    except ValueError:
        pass
    else:
        raise AssertionError("blank kind should be rejected")


def test_query_cursor_and_severity_filters() -> None:
    store = seeded()
    assert [entry.sequence for entry in store.query(ActivityCursor(sequence=1, limit=2))] == [2, 3]
    assert [entry.sequence for entry in store.since(3)] == [4]
    assert len(store.by_severity(ActivitySeverity.SUCCESS)) == 2
    assert len(store.by_severity(ActivitySeverity.WARNING)) == 0
    assert [entry.sequence for entry in store.by_tag("FINDING")] == [1]


def test_search_matches_summary_actor_and_target() -> None:
    store = seeded()
    assert len(store.search("saved")) == 2
    assert len(store.search("system")) == 1
    assert len(store.search("F-1")) == 1
    assert len(store.search("")) == 4
    assert len(store.search("missing")) == 0


def test_digest_counts_and_latest() -> None:
    store = seeded()
    digest = store.digest()
    assert isinstance(digest, ActivityDigest)
    assert digest.total == 4
    assert digest.counts["success"] == 2
    assert digest.counts["error"] == 1
    assert digest.counts["warning"] == 0
    assert digest.latest is not None
    assert digest.latest.sequence == 4
    assert digest.oldest is not None
    assert digest.oldest.sequence == 1
    assert "latest #4" in digest.describe()
    assert store.digest(()).describe() == "no activity"


def test_severity_counts_helper() -> None:
    counts = severity_counts(seeded().entries)
    assert set(counts) == {"info", "success", "warning", "error"}
    assert sum(counts.values()) == 4


def test_collapse_consecutive_entries() -> None:
    store = ActivityStore()
    store.append("note.saved", "user", "Saved note", "N-1", ActivitySeverity.SUCCESS)
    store.append("note.saved", "user", "Saved note", "N-1", ActivitySeverity.SUCCESS)
    store.append("note.saved", "user", "Saved note", "N-1", ActivitySeverity.SUCCESS)
    store.append("other.event", "user", "Other")
    collapsed = collapse_entries(store.entries)
    assert len(collapsed) == 2
    assert collapsed[0].summary == "Saved note (×3)"
    assert collapsed[0].sequence == 3
    assert collapse_entries(()) == ()


def test_redaction_does_not_mutate_store() -> None:
    store = seeded()
    safe = store.redact(frozenset({"F-1"}))
    assert safe[0].target == "[redacted]"
    assert "[redacted]" in safe[0].summary
    assert store.entries[0].target == "F-1"


def test_trending_tags_ordered_by_frequency() -> None:
    store = seeded()
    store.append("finding.created", "user", "Another", tags=("finding",))
    tags = store.trending_tags(2)
    assert tags[0] == ("finding", 2)
    assert store.trending_tags(0) == ()
