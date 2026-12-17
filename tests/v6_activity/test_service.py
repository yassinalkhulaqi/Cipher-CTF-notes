"""Tests for the activity service facade."""

from __future__ import annotations

from typing import Any

import pytest

from redscribe.v6.activity.service import (
    ActivityError,
    ActivityService,
    create_service,
)
from redscribe.v6.activity.storage import ActivityStore
from redscribe.v6.activity.types import (
    ActivityCursor,
    ActivityEvent,
    ActivityFilter,
    GroupField,
    RetentionPolicy,
)


def service(count: int = 4) -> ActivityService:
    svc = ActivityService()
    for index in range(1, count + 1):
        svc.record(
            kind="created" if index % 2 else "updated",
            actor="alice" if index <= 2 else "bob",
            subject=f"finding:web-{index:02d}",
            payload={"index": index},
            severity="warning" if index == 3 else "info",
            date=f"2026-01-0{index}",
        )
    return svc


class TestRecording:
    def test_seeded_service(self) -> None:
        svc = create_service(seed=True)
        assert len(svc.store) == 8
        assert svc.store.last_sequence == 8
        assert svc.subjects() == (
            "command",
            "engagement",
            "evidence",
            "finding",
            "report",
            "user",
        )

    def test_record(self) -> None:
        svc = ActivityService()
        event = svc.record("created", "Alice", "note:intro", {"title": "Intro"})
        assert event.sequence == 1
        assert event.actor == "alice"
        assert svc.audit_entries()[-1].action == "event.append"
        assert svc.audit_entries()[-1].sequence == 1

    def test_record_invalid(self) -> None:
        svc = ActivityService()
        with pytest.raises(ActivityError):
            svc.record("nope", "alice", "note:a")
        with pytest.raises(ActivityError, match="Invalid ISO date"):
            svc.record("created", "alice", "note:a", date="bad")
        assert len(svc.store) == 0

    def test_record_many(self) -> None:
        svc = ActivityService()
        appended = svc.record_many(
            [
                {"kind": "created", "actor": "alice", "subject": "note:a"},
                {
                    "kind": "auth",
                    "actor": "bob",
                    "subject": "user:bob",
                    "severity": "warning",
                    "date": "2026-01-05",
                },
            ]
        )
        assert [item.sequence for item in appended] == [1, 2]
        assert svc.audit_entries()[-1].action == "event.append_many"

    def test_record_many_is_atomic(self) -> None:
        svc = ActivityService()
        with pytest.raises(ActivityError):
            svc.record_many(
                [
                    {"kind": "created", "actor": "alice", "subject": "note:a"},
                    {"kind": "nope", "actor": "bob", "subject": "note:b"},
                ]
            )
        assert len(svc.store) == 0
        assert svc.store.last_sequence == 0

    def test_record_many_entry_must_be_mapping(self) -> None:
        svc = ActivityService()
        with pytest.raises(ActivityError, match="mapping"):
            svc.record_many(["nope"])  # type: ignore[list-item]

    def test_get(self) -> None:
        svc = service(3)
        assert svc.get(2).sequence == 2
        with pytest.raises(KeyError):
            svc.get(99)

    def test_sequence_continues_after_restore(self) -> None:
        svc = service(2)
        restored = ActivityService()
        restored.restore(svc.snapshot())
        event = restored.record("created", "carol", "note:next")
        assert event.sequence == 3


class TestReads:
    def test_page(self) -> None:
        svc = service(4)
        page = svc.page(ActivityCursor(limit=2))
        assert page.sequences == (1, 2)
        assert page.has_more
        filtered = svc.page(ActivityCursor(limit=10), ActivityFilter(actor="alice"))
        assert filtered.sequences == (1, 2)

    def test_filter_events(self) -> None:
        svc = service(4)
        assert [item.sequence for item in svc.filter_events(ActivityFilter(actor="bob"))] == [
            3,
            4,
        ]
        assert len(svc.filter_events()) == 4

    def test_group(self) -> None:
        svc = service(4)
        grouping = svc.group(GroupField.KIND)
        assert grouping.count_for("created") == 2
        assert grouping.count_for("updated") == 2
        actors = svc.group("actor", ActivityFilter(actor="alice"))
        assert actors.keys() == ("alice",)

    def test_heatmap(self) -> None:
        svc = service(4)
        heatmap = svc.heatmap()
        assert heatmap.days == 4
        assert heatmap.total == 4
        assert heatmap.peak_date == "2026-01-01"

    def test_digest(self) -> None:
        svc = service(4)
        digest = svc.digest()
        assert digest.period == "all"
        assert digest.count == 4
        ranged = svc.digest(since="2026-01-02", until="2026-01-03")
        assert ranged.period == "2026-01-02..2026-01-03"
        assert ranged.count == 2
        open_ended = svc.digest(since="2026-01-03")
        assert open_ended.period == "2026-01-03.."
        assert open_ended.count == 2
        custom = svc.digest(period="custom")
        assert custom.period == "custom"

    def test_digest_rejects_bad_dates(self) -> None:
        svc = service(1)
        with pytest.raises(ValueError):
            svc.digest(since="bad")
        with pytest.raises(ValueError):
            svc.digest(until="bad")

    def test_gaps(self) -> None:
        svc = ActivityService()
        svc.store.append(ActivityEvent(sequence=1, kind="created", actor="alice", subject="note:a"))
        svc.store.append(ActivityEvent(sequence=4, kind="created", actor="alice", subject="note:b"))
        assert len(svc.gaps()) == 1
        assert svc.gaps(start=1, end=6)[0].start == 2

    def test_stats(self) -> None:
        svc = service(4)
        stats = svc.stats()
        assert stats.count == 4
        assert stats.actors == 2
        assert stats.dated == 4

    def test_summaries(self) -> None:
        svc = service(4)
        svc.compact(keep_last=1, segment_size=2)
        assert len(svc.summaries()) == 2
        assert sum(summary.count for summary in svc.summaries()) == 3


class TestReplayAndMerge:
    def test_replay_mappings(self) -> None:
        svc = ActivityService()
        report = svc.replay(
            [
                {"sequence": 2, "kind": "created", "actor": "alice", "subject": "note:b"},
                {"sequence": 1, "kind": "created", "actor": "alice", "subject": "note:a"},
            ]
        )
        assert [item.sequence for item in report.events] == [1, 2]
        assert len(svc.store) == 0

    def test_replay_invalid_mapping(self) -> None:
        svc = ActivityService()
        with pytest.raises(ValueError):
            svc.replay([{"kind": "created", "actor": "alice", "subject": "note:a"}])
        with pytest.raises(ValueError):
            svc.replay([{"sequence": 1, "kind": "nope", "actor": "a", "subject": "b"}])

    def test_replay_apply(self) -> None:
        svc = ActivityService()
        first = ActivityEvent(sequence=1, kind="created", actor="alice", subject="note:a")
        second = ActivityEvent(sequence=3, kind="auth", actor="bob", subject="user:bob")
        report = svc.replay([second, first], apply=True)
        assert len(report.events) == 2
        assert [item.sequence for item in svc.store.events] == [1, 3]
        assert svc.audit_entries()[-1].action == "stream.replay"

    def test_replay_apply_refuses_summaries(self) -> None:
        svc = service(3)
        svc.compact(keep_last=0)
        with pytest.raises(ActivityError, match="summaries"):
            svc.replay([], apply=True)

    def test_merge(self) -> None:
        svc = service(2)
        other = ActivityStore()
        other.append(ActivityEvent(sequence=2, kind="auth", actor="bob", subject="user:bob"))
        other.append(ActivityEvent(sequence=3, kind="auth", actor="bob", subject="user:bob"))
        report = svc.merge(other)
        assert [item.sequence for item in report.events] == [1, 2, 3]
        assert report.duplicates == 1
        assert len(report.conflicts) == 1
        assert len(svc.store) == 2

    def test_merge_apply(self) -> None:
        svc = service(2)
        other = (ActivityEvent(sequence=3, kind="auth", actor="bob", subject="user:bob"),)
        report = svc.merge(other, apply=True)
        assert len(report.events) == 3
        assert len(svc.store) == 3

    def test_merge_apply_refuses_summaries(self) -> None:
        svc = service(3)
        svc.compact(keep_last=0)
        with pytest.raises(ActivityError, match="summaries"):
            svc.merge((), apply=True)


class TestRetention:
    def test_compact_with_defaults(self) -> None:
        svc = service(4)
        result = svc.compact(keep_last=1)
        assert result.removed == 3
        assert svc.store.total_count == 4
        assert svc.audit_entries()[-1].action == "stream.compact"

    def test_compact_options_validate(self) -> None:
        svc = service(2)
        with pytest.raises(ValueError):
            svc.compact(keep_last=-1)

    def test_apply_retention(self) -> None:
        svc = ActivityService(retention=RetentionPolicy(keep_last=1, max_events=2, segment_size=2))
        for index in range(1, 5):
            svc.record("created", "alice", f"note:{index}")
        result = svc.apply_retention()
        assert result is not None
        assert svc.store.total_count == 4
        assert svc.apply_retention() is None
        assert svc.audit_entries()[-1].action == "stream.retention"

    def test_set_retention(self) -> None:
        svc = ActivityService()
        policy = svc.set_retention(RetentionPolicy(keep_last=5, max_events=10))
        assert policy.keep_last == 5
        assert svc.retention.max_events == 10
        with pytest.raises(ActivityError):
            svc.set_retention("nope")  # type: ignore[arg-type]


class TestHealthAndSnapshot:
    def test_health(self) -> None:
        svc = service(3)
        health = svc.health()
        assert health.ok
        assert health.events == 3
        assert health.next_sequence == 4
        payload = health.as_dict()
        assert payload["status"] == "ok"
        assert payload["version"] == "6.0"
        assert payload["gaps"] == 0

    def test_health_degraded(self) -> None:
        svc = service(3)
        object.__setattr__(svc.store._state.events[0], "checksum", "0" * 64)
        health = svc.health()
        assert not health.ok
        assert health.status == "degraded"
        assert health.issues

    def test_validate(self) -> None:
        svc = service(2)
        assert svc.validate().ok
        object.__setattr__(svc.store._state.events[0], "checksum", "0" * 64)
        assert not svc.validate().ok

    def test_snapshot_roundtrip(self) -> None:
        svc = service(4)
        svc.set_retention(RetentionPolicy(keep_last=2, max_events=9))
        svc.compact(keep_last=1, segment_size=2)
        snapshot = svc.snapshot()
        assert set(snapshot) == {"store", "retention", "audit"}
        restored = ActivityService()
        restored.restore(snapshot)
        assert restored.store.events == svc.store.events
        assert restored.store.summaries == svc.store.summaries
        assert restored.retention.max_events == 9
        assert restored.health().total == 4

    def test_restore_requires_store_section(self) -> None:
        svc = ActivityService()
        with pytest.raises(ActivityError, match="store"):
            svc.restore({"retention": {}})
        with pytest.raises(ActivityError, match="mapping"):
            svc.restore("nope")  # type: ignore[arg-type]

    def test_clear(self) -> None:
        svc = service(3)
        svc.clear()
        assert len(svc.store) == 0
        assert svc.audit_entries() == ()
        assert svc.health().total == 0

    def test_cursor_and_filter_validators(self) -> None:
        svc = ActivityService()
        assert svc.validate_cursor({"after": 1}).ok
        assert not svc.validate_cursor({"after": -1}).ok
        assert svc.validate_filter({"actor": "alice"}).ok
        assert not svc.validate_filter({"actor": "-bad"}).ok


class TestAudit:
    def test_audit_sequence_is_monotonic(self) -> None:
        svc = service(2)
        svc.compact(keep_last=1)
        entries = svc.audit_entries()
        assert [entry.sequence for entry in entries] == list(range(1, len(entries) + 1))
        assert entries[0].as_dict()["action"] == "event.append"

    def test_audit_restored_from_snapshot(self) -> None:
        svc = service(1)
        snapshot: dict[str, Any] = svc.snapshot()
        restored = ActivityService()
        restored.restore(snapshot)
        actions = [entry.action for entry in restored.audit_entries()]
        assert actions[0] == "event.append"
        assert actions[-1] == "service.restore"
