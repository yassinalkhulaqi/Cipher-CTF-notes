"""Tests for the activity API envelope facade."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest

from redscribe.v6.activity.api import (
    ROUTE_SUMMARIES,
    STATUS_BAD_REQUEST,
    STATUS_CONFLICT,
    STATUS_CREATED,
    STATUS_NOT_FOUND,
    STATUS_OK,
    ActivityApi,
    ActivityReply,
    create_api,
    reply_issues,
)
from redscribe.v6.activity.service import ActivityService
from redscribe.v6.activity.types import ActivityEvent


def api(count: int = 4) -> ActivityApi:
    service = ActivityService()
    for index in range(1, count + 1):
        service.record(
            kind="created" if index % 2 else "updated",
            actor="alice" if index <= 2 else "bob",
            subject=f"finding:web-{index:02d}",
            payload={"index": index},
            severity="warning" if index == 3 else "info",
            date=f"2026-01-0{index}",
        )
    return ActivityApi(service)


def data(reply: ActivityReply) -> Mapping[str, Any]:
    payload = reply.data()
    assert isinstance(payload, Mapping)
    return payload


class TestRouting:
    def test_routes_and_manifest(self) -> None:
        instance = api(0)
        routes = instance.routes()
        assert len(routes) == 18
        assert routes == tuple(sorted(routes))
        assert "activity.event.page" in routes
        assert all(ROUTE_SUMMARIES.get(name) for name in routes)
        manifest = instance.describe()
        assert manifest["version"] == "6.0"
        entries = manifest["routes"]
        assert isinstance(entries, list)
        assert len(entries) == 18

    def test_unknown_route(self) -> None:
        reply = api(0).handle("activity.nope")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "unknown_route"
        assert not reply.ok
        assert reply.data() is None

    def test_payload_must_be_mapping(self) -> None:
        reply = api(0).handle("activity.health", [1, 2])
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"

    def test_request_ids_are_monotonic(self) -> None:
        instance = api(0)
        first = instance.health()
        second = instance.health()
        assert first.request_id == "req-000001"
        assert second.request_id == "req-000002"
        assert instance.next_request_id() == "req-000003"
        explicit = instance.handle("activity.health", request_id="req-000020")
        assert explicit.request_id == "req-000020"
        assert instance.next_request_id() == "req-000021"

    def test_etag_is_content_addressed(self) -> None:
        left = api(2).health()
        right = api(2).health()
        assert left.etag == right.etag
        assert left.etag.startswith('W/"')
        assert api(3).health().etag != left.etag

    def test_reply_helpers(self) -> None:
        reply = ActivityReply(status=STATUS_OK, body={"data": 1})
        assert reply.ok
        assert reply.data() == 1
        assert reply.error() == {}
        assert reply.as_dict() == {"status": 200, "body": {"data": 1}}
        with pytest.raises(ValueError):
            ActivityReply(status=99)


class TestEventRoutes:
    def test_append(self) -> None:
        instance = api(0)
        reply = instance.append(
            "created", "alice", "note:intro", {"title": "Intro"}, date="2026-01-05"
        )
        assert reply.status == STATUS_CREATED
        payload = data(reply)
        assert payload["sequence"] == 1
        assert payload["actor"] == "alice"
        assert payload["date"] == "2026-01-05"
        assert reply.etag

    def test_append_invalid(self) -> None:
        instance = api(0)
        reply = instance.append("nope", "alice", "note:a")
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_kind"
        assert reply_issues(reply)

    def test_get(self) -> None:
        instance = api(2)
        reply = instance.get(1)
        assert reply.status == STATUS_OK
        assert data(reply)["sequence"] == 1
        missing = instance.get(99)
        assert missing.status == STATUS_NOT_FOUND
        assert missing.error()["code"] == "not_found"

    def test_get_requires_sequence(self) -> None:
        reply = api(1).handle("activity.event.get", {})
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "missing_field"

    def test_page(self) -> None:
        instance = api(4)
        reply = instance.page(limit=2)
        assert reply.status == STATUS_OK
        payload = data(reply)
        assert payload["returned"] == 2
        assert payload["has_more"] is True
        assert payload["next"] == {"after": 2, "before": None, "limit": 2}
        meta = reply.body["meta"]
        assert isinstance(meta, Mapping)
        assert meta["per_page"] == 2
        assert meta["total"] == 4

    def test_page_last_page(self) -> None:
        reply = api(4).page(after=2, limit=10)
        payload = data(reply)
        assert payload["returned"] == 2
        assert payload["has_more"] is False
        assert payload["next"] is None

    def test_page_before(self) -> None:
        reply = api(4).page(before=4, limit=2)
        payload = data(reply)
        assert [item["sequence"] for item in payload["items"]] == [1, 2]

    def test_page_with_filter(self) -> None:
        reply = api(4).page(limit=10, criteria={"actor": "bob"})
        payload = data(reply)
        assert payload["returned"] == 2
        assert all(item["actor"] == "bob" for item in payload["items"])

    def test_page_invalid_cursor(self) -> None:
        reply = api(2).page(limit=0)
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_cursor"

    def test_page_invalid_filter(self) -> None:
        reply = api(2).page(criteria={"kinds": ["nope"]})
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_kind"

    def test_filter_route(self) -> None:
        reply = api(4).filter_events({"min_severity": "warning"})
        payload = data(reply)
        assert payload["total"] == 1
        assert payload["filter"]["min_severity"] == "warning"
        all_events = api(4).filter_events()
        assert data(all_events)["total"] == 4

    def test_describe_route_summaries_are_unique(self) -> None:
        instance = api(0)
        assert len(set(instance.routes())) == len(instance.routes())
        assert ROUTE_SUMMARIES["activity.digest"] == "Deterministic period digest"


class TestDerivedRoutes:
    def test_group(self) -> None:
        reply = api(4).group("kind")
        payload = data(reply)
        assert payload["field"] == "kind"
        assert payload["total"] == 4
        groups = {entry["key"]: entry["count"] for entry in payload["groups"]}
        assert groups == {"created": 2, "updated": 2}

    def test_group_invalid_field(self) -> None:
        reply = api(1).group("payload")
        assert reply.status == STATUS_BAD_REQUEST

    def test_heatmap(self) -> None:
        payload = data(api(3).heatmap())
        assert payload["days"] == 3
        assert payload["peak_date"] == "2026-01-01"
        assert len(payload["weeks"]) == 1

    def test_digest(self) -> None:
        reply = api(4).digest(period="week", top=2)
        payload = data(reply)
        assert payload["period"] == "week"
        assert payload["count"] == 4
        assert len(payload["top_actors"]) == 2
        assert "Activity digest" in str(payload["text"])
        ranged = data(api(4).digest(since="2026-01-02", until="2026-01-03"))
        assert ranged["count"] == 2

    def test_gaps(self) -> None:
        instance = api(0)
        instance.append("created", "alice", "note:a")
        instance.append("created", "alice", "note:b")
        instance.service.store.append(
            ActivityEvent(sequence=5, kind="created", actor="alice", subject="note:c")
        )
        payload = data(instance.gaps())
        assert payload["count"] == 1
        assert payload["gaps"][0]["start"] == 3
        bounded = data(instance.gaps(start=1, end=7))
        assert bounded["count"] == 2

    def test_stats_and_subjects(self) -> None:
        stats = data(api(4).stats())
        assert stats["count"] == 4
        assert stats["actors"] == 2
        subjects = data(api(4).subjects())
        assert subjects["subjects"] == ["finding"]
        assert subjects["count"] == 1

    def test_validate(self) -> None:
        payload = data(api(2).validate())
        assert payload["ok"] is True
        assert payload["issues"] == []


class TestStreamRoutes:
    def test_replay(self) -> None:
        instance = api(0)
        reply = instance.replay(
            [
                {"sequence": 2, "kind": "created", "actor": "alice", "subject": "note:b"},
                {"sequence": 1, "kind": "created", "actor": "alice", "subject": "note:a"},
                {"sequence": 2, "kind": "created", "actor": "alice", "subject": "note:b"},
            ]
        )
        payload = data(reply)
        assert [event["sequence"] for event in payload["events"]] == [1, 2]
        assert payload["duplicates"] == 1
        assert len(instance.service.store) == 0

    def test_replay_invalid(self) -> None:
        reply = api(0).replay([{"kind": "created", "actor": "alice", "subject": "note:a"}])
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "missing_field"

    def test_replay_apply(self) -> None:
        instance = api(0)
        reply = instance.replay(
            [{"sequence": 1, "kind": "created", "actor": "alice", "subject": "note:a"}],
            apply=True,
        )
        assert reply.status == STATUS_OK
        assert len(instance.service.store) == 1

    def test_merge(self) -> None:
        instance = api(2)
        reply = instance.merge(
            [
                {"sequence": 2, "kind": "auth", "actor": "bob", "subject": "user:bob"},
                {"sequence": 3, "kind": "auth", "actor": "bob", "subject": "user:bob"},
            ]
        )
        payload = data(reply)
        assert [event["sequence"] for event in payload["events"]] == [1, 2, 3]
        assert payload["duplicates"] == 1
        assert len(payload["conflicts"]) == 1

    def test_merge_apply(self) -> None:
        instance = api(1)
        instance.merge(
            [{"sequence": 2, "kind": "auth", "actor": "bob", "subject": "user:bob"}],
            apply=True,
        )
        assert len(instance.service.store) == 2

    def test_merge_invalid(self) -> None:
        reply = api(0).merge([{"sequence": 1, "kind": "nope", "actor": "a", "subject": "b"}])
        assert reply.status == STATUS_BAD_REQUEST

    def test_compact(self) -> None:
        instance = api(4)
        reply = instance.compact(keep_last=1, segment_size=2)
        payload = data(reply)
        assert payload["removed"] == 3
        assert payload["preserved"] == 3
        assert payload["total"] == 4
        assert instance.service.store.total_count == 4

    def test_compact_invalid(self) -> None:
        reply = api(2).compact(keep_last=-1)
        assert reply.status == STATUS_BAD_REQUEST

    def test_retention_read_and_write(self) -> None:
        instance = api(2)
        current = data(instance.retention())
        assert current["keep_last"] == 100
        updated = data(instance.retention({"keep_last": 5, "max_events": 20}))
        assert updated["keep_last"] == 5
        assert updated["max_events"] == 20
        assert instance.service.retention.max_events == 20

    def test_retention_invalid(self) -> None:
        reply = api(2).retention({"max_events": 0})
        assert reply.status == STATUS_BAD_REQUEST


class TestSnapshotRoutes:
    def test_snapshot_and_restore(self) -> None:
        source = api(3)
        snapshot = data(source.snapshot())
        assert "store" in snapshot
        assert "retention" in snapshot
        target = api(0)
        reply = target.restore(snapshot)
        assert reply.status == STATUS_OK
        assert data(reply)["restored"] is True
        assert len(target.service.store) == 3
        assert data(target.page(limit=10))["returned"] == 3

    def test_restore_missing_snapshot(self) -> None:
        reply = api(0).handle("activity.restore", {})
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"

    def test_restore_conflict(self) -> None:
        instance = api(2)
        snapshot = data(instance.snapshot())
        store = snapshot["store"]
        assert isinstance(store, Mapping)
        broken = dict(store)
        broken["sequence"] = 99
        reply = instance.restore({"store": broken})
        assert reply.status == STATUS_CONFLICT
        assert reply.error()["code"] == "integrity_error"

    def test_snapshot_is_stable(self) -> None:
        assert data(api(2).snapshot()) == data(api(2).snapshot())


class TestReplyEnvelope:
    def test_success_envelope_shape(self) -> None:
        reply = api(1).health()
        assert reply.status == STATUS_OK
        assert set(reply.body) == {"data", "meta"}
        meta = reply.body["meta"]
        assert isinstance(meta, Mapping)
        assert meta["version"] == "6.0"
        assert meta["etag"] == reply.etag

    def test_error_envelope_shape(self) -> None:
        reply = api(0).get(1)
        assert set(reply.body) == {"error", "meta"}
        error = reply.error()
        assert error["code"] == "not_found"
        assert error["details"] == {}

    def test_error_reply_custom_details(self) -> None:
        instance = api(0)
        reply = instance.error_reply(
            code="custom",
            message="Custom failure",
            status=STATUS_BAD_REQUEST,
            details={"hint": "x"},
        )
        assert reply.error()["details"] == {"hint": "x"}
        assert reply.request_id == "req-000001"

    def test_create_api_factory(self) -> None:
        instance = create_api()
        assert isinstance(instance, ActivityApi)
        assert len(instance.routes()) == 18
