"""Tests for the append-only activity store."""

from __future__ import annotations

from typing import Any

import pytest

from redscribe.v6.activity.storage import (
    ActivityIntegrityError,
    ActivityStore,
    ActivityStoreError,
)
from redscribe.v6.activity.types import (
    ActivityCursor,
    ActivityEvent,
    ActivityFilter,
    GroupField,
    RetentionPolicy,
    stable_checksum,
)


def event(sequence: int, actor: str = "alice", kind: str = "created") -> ActivityEvent:
    return ActivityEvent(
        sequence=sequence,
        kind=kind,  # type: ignore[arg-type]
        actor=actor,
        subject=f"note:item-{sequence}",
        payload={"index": sequence},
        date="2026-01-05",
    )


def seeded(count: int = 6) -> ActivityStore:
    store = ActivityStore()
    for index in range(1, count + 1):
        store.record(
            kind="created" if index % 2 else "updated",
            actor="alice" if index <= 3 else "bob",
            subject=f"finding:web-{index:02d}",
            payload={"index": index},
            severity="warning" if index == 4 else "info",
            date=f"2026-01-{index:02d}",
        )
    return store


class TestAppend:
    def test_record_assigns_sequences(self) -> None:
        store = ActivityStore()
        first = store.record("created", "alice", "note:a")
        second = store.record("auth", "bob", "user:bob", payload={"mfa": True})
        assert first.sequence == 1
        assert second.sequence == 2
        assert len(store) == 2
        assert store.first_sequence == 1
        assert store.last_sequence == 2
        assert store.next_sequence() == 3
        assert store.latest() == second
        assert store.events == (first, second)

    def test_record_rejects_invalid(self) -> None:
        store = ActivityStore()
        with pytest.raises(ValueError):
            store.record("nope", "alice", "note:a")
        with pytest.raises(ValueError):
            store.record("created", "-bad", "note:a")
        assert len(store) == 0

    def test_append_requires_increasing_sequence(self) -> None:
        store = ActivityStore()
        store.append(event(2))
        with pytest.raises(ActivityStoreError, match="Append requires"):
            store.append(event(2))
        with pytest.raises(ActivityStoreError, match="Append requires"):
            store.append(event(1))
        store.append(event(5))
        assert store.next_sequence() == 6

    def test_append_requires_event(self) -> None:
        store = ActivityStore()
        with pytest.raises(ActivityStoreError):
            store.append({"sequence": 1})  # type: ignore[arg-type]

    def test_extend(self) -> None:
        store = ActivityStore()
        assert store.extend([event(1), event(3)]) == 2
        assert store.last_sequence == 3
        with pytest.raises(ActivityStoreError):
            store.extend([event(4), event(2)])
        assert store.last_sequence == 3
        with pytest.raises(ActivityStoreError):
            store.extend(["nope"])  # type: ignore[list-item]

    def test_get_binary_search(self) -> None:
        store = seeded(6)
        for sequence in range(1, 7):
            found = store.get(sequence)
            assert found is not None
            assert found.sequence == sequence
        assert store.get(0) is None
        assert store.get(7) is None
        assert ActivityStore().get(1) is None

    def test_since(self) -> None:
        store = seeded(4)
        assert [item.sequence for item in store.since(2)] == [3, 4]
        assert store.since(10) == ()

    def test_empty_store(self) -> None:
        store = ActivityStore()
        assert len(store) == 0
        assert store.first_sequence == 0
        assert store.last_sequence == 0
        assert store.latest() is None
        assert store.total_count == 0
        assert store.preserved_count == 0


class TestReads:
    def test_page(self) -> None:
        store = seeded(6)
        page = store.page(ActivityCursor(limit=2))
        assert page.sequences == (1, 2)
        assert page.has_more
        next_page = store.page(page.next_cursor)
        assert next_page.sequences == (3, 4)

    def test_filtered(self) -> None:
        store = seeded(6)
        selected = store.filtered(ActivityFilter(actor="alice"))
        assert [item.sequence for item in selected] == [1, 2, 3]
        assert store.filtered() == store.events

    def test_group(self) -> None:
        store = seeded(6)
        grouping = store.group(GroupField.ACTOR)
        assert grouping.count_for("alice") == 3
        assert grouping.count_for("bob") == 3

    def test_heatmap(self) -> None:
        store = seeded(3)
        heatmap = store.heatmap()
        assert [cell.date for cell in heatmap.cells] == [
            "2026-01-01",
            "2026-01-02",
            "2026-01-03",
        ]
        assert heatmap.total == 3
        assert heatmap.undated == 0

    def test_digest(self) -> None:
        store = seeded(6)
        digest = store.digest(period="test")
        assert digest.period == "test"
        assert digest.count == 6
        assert digest.first_sequence == 1
        assert digest.last_sequence == 6
        assert "test" in digest.render_text()

    def test_gaps(self) -> None:
        store = ActivityStore()
        store.append(event(1))
        store.append(event(4))
        gaps = store.gaps()
        assert len(gaps) == 1
        assert gaps[0].count == 2

    def test_stats(self) -> None:
        stats = seeded(4).stats()
        assert stats.count == 4
        assert stats.actors == 2
        assert stats.dated == 4
        assert not stats.has_gaps


class TestCompaction:
    def test_compact_preserves_total(self) -> None:
        store = seeded(6)
        result = store.compact(keep_last=2, segment_size=2)
        assert len(store) == 2
        assert store.preserved_count == 4
        assert store.total_count == 6
        assert result.removed == 4
        assert result.preserved == 4
        assert len(store.summaries) == 2

    def test_compaction_is_idempotent_when_nothing_to_fold(self) -> None:
        store = seeded(3)
        result = store.compact(keep_last=5)
        assert result.removed == 0
        assert store.total_count == 3
        assert store.summaries == ()

    def test_append_after_compaction_continues_sequence(self) -> None:
        store = seeded(4)
        store.compact(keep_last=0)
        assert len(store) == 0
        assert store.last_sequence == 4
        appended = store.record("created", "carol", "note:new")
        assert appended.sequence == 5
        assert store.total_count == 5

    def test_apply_retention(self) -> None:
        store = seeded(6)
        policy = RetentionPolicy(keep_last=1, max_events=3, segment_size=2)
        result = store.apply_retention(policy)
        assert result is not None
        assert store.total_count == 6
        assert len(store) == 1
        assert store.apply_retention(policy) is None

    def test_summary_for(self) -> None:
        store = seeded(4)
        store.compact(keep_last=1, segment_size=10)
        summary = store.summary_for(2)
        assert summary is not None
        assert summary.covers(2)
        assert store.summary_for(4) is None

    def test_segment(self) -> None:
        store = seeded(4)
        summary = store.segment(2, 3)
        assert summary.count == 2
        assert summary.first_sequence == 2
        with pytest.raises(ActivityStoreError):
            store.segment(10, 20)


class TestReplaceAndMerge:
    def test_replace(self) -> None:
        store = seeded(3)
        store.compact(keep_last=0)
        assert store.replace([event(4), event(5)]) == 2
        assert store.summaries == ()
        assert store.last_sequence == 5
        with pytest.raises(ActivityStoreError, match="unique"):
            store.replace([event(7), event(7)])
        with pytest.raises(ActivityStoreError):
            store.replace(["nope"])  # type: ignore[list-item]

    def test_merge_read_only(self) -> None:
        left = ActivityStore()
        left.append(event(1))
        left.append(event(3))
        right = ActivityStore()
        right.append(event(2))
        right.append(event(3))
        report = left.merge(right)
        assert [item.sequence for item in report.events] == [1, 2, 3]
        assert report.duplicates == 1
        assert len(left) == 2

    def test_merge_into(self) -> None:
        left = ActivityStore()
        left.append(event(1))
        report = left.merge_into([event(2)])
        assert len(report.events) == 2
        assert [item.sequence for item in left.events] == [1, 2]

    def test_merge_into_refuses_summaries(self) -> None:
        store = seeded(3)
        store.compact(keep_last=0)
        with pytest.raises(ActivityStoreError, match="summaries"):
            store.merge_into([event(9)])


class TestSnapshot:
    def test_roundtrip(self) -> None:
        store = seeded(5)
        store.compact(keep_last=2, segment_size=2)
        snapshot = store.snapshot()
        restored = ActivityStore()
        restored.restore(snapshot)
        assert restored.events == store.events
        assert restored.summaries == store.summaries
        assert restored.total_count == 5
        assert restored.last_sequence == 5
        assert restored.is_valid()

    def test_checksum_is_embedded(self) -> None:
        snapshot = seeded(2).snapshot()
        assert len(str(snapshot["checksum"])) == 64

    def test_tampered_checksum(self) -> None:
        snapshot = seeded(2).snapshot()
        snapshot["sequence"] = 99
        with pytest.raises(ActivityIntegrityError, match="checksum"):
            ActivityStore().restore(snapshot)

    def test_restore_accepts_unchecksummed_payload(self) -> None:
        snapshot = seeded(2).snapshot()
        snapshot.pop("checksum")
        restored = ActivityStore()
        restored.restore(snapshot)
        assert len(restored) == 2

    def test_restore_rejects_bad_snapshot(self) -> None:
        with pytest.raises(ActivityStoreError):
            ActivityStore().restore({"events": "nope"})
        with pytest.raises(ActivityStoreError):
            ActivityStore().restore({"events": [{"sequence": 1}], "summaries": []})

    def test_restore_rejects_sequence_regression(self) -> None:
        snapshot = seeded(3).snapshot()
        snapshot["sequence"] = 1
        snapshot.pop("checksum")
        with pytest.raises(ActivityStoreError, match="sequence"):
            ActivityStore().restore(snapshot)

    def test_restore_rejects_overlapping_summary(self) -> None:
        store = seeded(4)
        store.compact(keep_last=1, segment_size=10)
        snapshot = dict(store.snapshot())
        snapshot["sequence"] = 4
        summary = store.summaries[0]
        overlapping = seeded(4).events
        payload: dict[str, Any] = {
            "events": [item.as_dict() for item in overlapping],
            "summaries": [summary.as_dict()],
        }
        with pytest.raises(ActivityStoreError, match="Summaries"):
            ActivityStore().restore(payload)

    def test_restore_rejects_unordered_summaries(self) -> None:
        store = seeded(6)
        store.compact(keep_last=0, segment_size=2)
        snapshot = dict(store.snapshot())
        reversed_summaries = list(reversed(snapshot["summaries"]))
        snapshot["summaries"] = reversed_summaries
        snapshot.pop("checksum")
        with pytest.raises(ActivityStoreError, match="disjoint"):
            ActivityStore().restore(snapshot)


class TestIntegrity:
    def test_valid_store(self) -> None:
        store = seeded(4)
        assert store.integrity_check() == ()
        assert store.is_valid()

    def test_detects_out_of_order_events(self) -> None:
        store = seeded(3)
        store._state.events.reverse()
        codes = [issue.code for issue in store.integrity_check()]
        assert "invalid_sequence" in codes
        assert not store.is_valid()

    def test_detects_duplicate_sequence(self) -> None:
        store = ActivityStore()
        store._state.events.extend([event(1), event(1)])
        codes = [issue.code for issue in store.integrity_check()]
        assert "duplicate_sequence" in codes

    def test_detects_bad_event_checksum(self) -> None:
        store = ActivityStore()
        store.append(event(1))
        object.__setattr__(store._state.events[0], "checksum", "0" * 64)
        codes = [issue.code for issue in store.integrity_check()]
        assert "invalid_checksum" in codes

    def test_detects_bad_summary_checksum(self) -> None:
        store = seeded(3)
        store.compact(keep_last=0)
        object.__setattr__(store._state.summaries[0], "checksum", "0" * 64)
        codes = [issue.code for issue in store.integrity_check()]
        assert "invalid_checksum" in codes

    def test_detects_summary_overlap(self) -> None:
        store = seeded(3)
        store.compact(keep_last=1)
        store._state.events.insert(0, event(1))
        codes = [issue.code for issue in store.integrity_check()]
        assert "invalid_value" in codes

    def test_snapshot_checksum_matches_payload(self) -> None:
        snapshot = seeded(2).snapshot()
        checksum = snapshot.pop("checksum")
        assert checksum == stable_checksum(snapshot)

    def test_clear(self) -> None:
        store = seeded(3)
        store.compact(keep_last=0)
        store.clear()
        assert len(store) == 0
        assert store.summaries == ()
        assert store.last_sequence == 0
        assert store.is_valid()
