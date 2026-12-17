"""Tests for the sync JSON API facade."""

from __future__ import annotations

import pytest

from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.sync.api import (
    ROUTE_CHECKPOINT_CREATE,
    ROUTE_CONFLICT_RESOLVE,
    ROUTE_HEALTH,
    ROUTE_LOG_COMPACT,
    ROUTE_REPLICA_LIST,
    ROUTE_STATE_GET,
    ROUTE_SYNC_PLAN,
    ROUTE_VALIDATE,
    STATUS_BAD_REQUEST,
    STATUS_CONFLICT,
    STATUS_CREATED,
    STATUS_NOT_FOUND,
    STATUS_OK,
    ApiReply,
    SyncApi,
    api_error_from_report,
    change_ids_of,
)
from redscribe.v6.sync.service import create_engine
from redscribe.v6.sync.types import ChangeEntry, ReplicaId, VersionVector


def api(*replica_ids: str) -> SyncApi:
    return SyncApi(create_engine(*(replica_ids or ("alpha",))))


def data_of(reply: ApiReply) -> object:
    assert reply.ok, reply.body
    return reply.data()


class TestApiReply:
    def test_defaults(self) -> None:
        reply = ApiReply(200)
        assert reply.ok
        assert reply.body == {}
        assert reply.request_id == ""
        assert reply.etag == ""
        assert reply.data() is None
        assert reply.error() == {}

    @pytest.mark.parametrize("status", [99, 600, -1])
    def test_invalid_status(self, status: int) -> None:
        with pytest.raises(ValueError, match="Invalid HTTP status"):
            ApiReply(status)

    def test_non_mapping_body(self) -> None:
        with pytest.raises(ValueError, match="must be a mapping"):
            ApiReply(200, [])  # type: ignore[arg-type]

    def test_error_accessors(self) -> None:
        reply = ApiReply(404, {"error": {"code": "not_found", "message": "missing"}})
        assert not reply.ok
        assert reply.error()["code"] == "not_found"

    def test_as_dict(self) -> None:
        assert ApiReply(200, {"data": 1}).as_dict() == {"status": 200, "body": {"data": 1}}


class TestRoutes:
    def test_manifest(self) -> None:
        api_ = api()
        routes = api_.routes()
        assert routes == tuple(sorted(routes))
        for expected in (
            ROUTE_HEALTH,
            ROUTE_REPLICA_LIST,
            ROUTE_SYNC_PLAN,
            ROUTE_CONFLICT_RESOLVE,
            ROUTE_CHECKPOINT_CREATE,
            ROUTE_LOG_COMPACT,
            ROUTE_VALIDATE,
            ROUTE_STATE_GET,
        ):
            assert expected in routes
        described = api_.describe()
        assert described["version"] == "6.0"
        entries = described["routes"]
        assert isinstance(entries, list)
        assert all(item["summary"] for item in entries)

    def test_unknown_route(self) -> None:
        reply = api().handle("nope")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "unknown_route"

    def test_payload_must_be_mapping(self) -> None:
        reply = api().handle(ROUTE_HEALTH, [1])
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"

    def test_request_ids_are_monotonic(self) -> None:
        api_ = api()
        assert api_.next_request_id() == "sync-000001"
        assert api_.next_request_id() == "sync-000002"
        reply = api_.handle(ROUTE_HEALTH, request_id="sync-000009")
        assert reply.request_id == "sync-000009"
        assert api_.next_request_id() == "sync-000010"

    def test_success_envelope(self) -> None:
        reply = api().health()
        assert reply.status == STATUS_OK
        assert reply.etag.startswith('W/"')
        body = reply.body
        assert "data" in body
        assert body["meta"]["version"] == "6.0"  # type: ignore[index]


class TestReplicaRoutes:
    def test_create_list_get(self) -> None:
        api_ = SyncApi(create_engine())
        created = api_.replica_create("alpha", strategy="keep_both")
        assert created.status == STATUS_CREATED
        payload = data_of(created)
        assert isinstance(payload, dict)
        assert payload["replica"] == "alpha"
        assert payload["strategy"] == "keep_both"
        listed = data_of(api_.replica_list())
        assert isinstance(listed, list)
        assert len(listed) == 1
        fetched = data_of(api_.replica_get("alpha"))
        assert isinstance(fetched, dict)
        assert fetched["replica"] == "alpha"

    def test_invalid_replica(self) -> None:
        reply = api().replica_create("bad id")
        assert reply.status == STATUS_BAD_REQUEST

    def test_invalid_strategy(self) -> None:
        reply = SyncApi(create_engine()).replica_create("alpha", strategy="magic")
        assert reply.status == STATUS_BAD_REQUEST

    def test_duplicate(self) -> None:
        reply = api().replica_create("alpha")
        assert reply.status == STATUS_CONFLICT
        assert reply.error()["code"] == "conflict"

    def test_get_unknown(self) -> None:
        reply = api().replica_get("beta")
        assert reply.status == STATUS_NOT_FOUND


class TestChangeRoutes:
    def test_record_put_and_delete(self) -> None:
        api_ = api()
        put = api_.change_record("alpha", "note-1", {"title": "t"})
        assert put.status == STATUS_CREATED
        payload = data_of(put)
        assert isinstance(payload, dict)
        assert payload["change_id"] == "alpha@1"
        assert payload["kind"] == "put"
        delete = api_.change_record("alpha", "note-1", kind="delete")
        payload = data_of(delete)
        assert isinstance(payload, dict)
        assert payload["kind"] == "delete"
        assert payload["payload"] == {}

    def test_record_invalid(self) -> None:
        assert api().change_record("alpha", "bad id").status == STATUS_BAD_REQUEST
        assert api().change_record("beta", "note-1").status == STATUS_NOT_FOUND

    def test_append(self) -> None:
        api_ = api()
        foreign = ChangeEntry(
            replica=ReplicaId("beta"),
            sequence=1,
            entity_id="note-1",
            revision=VersionVector.of({"beta": 1}),
            lamport=1,
            payload={"title": "t"},
        )
        reply = api_.change_append({**foreign.as_dict(), "apply_to": "alpha"})
        assert reply.status == STATUS_CREATED
        assert api_.replica_get("alpha").ok
        assert api_.change_append({"replica": "alpha"}).status == STATUS_BAD_REQUEST

    def test_list_pagination_and_filters(self) -> None:
        api_ = api()
        for index in range(3):
            api_.change_record("alpha", f"note-{index}")
        reply = api_.change_list(limit=2, offset=0)
        assert reply.ok
        assert reply.body["meta"]["total"] == 3  # type: ignore[index]
        assert len(data_of(reply)) == 2  # type: ignore[arg-type]
        filtered = api_.change_list(entity_id="note-1")
        assert len(data_of(filtered)) == 1  # type: ignore[arg-type]
        page_two = api_.change_list(limit=2, offset=2)
        assert reply.body["meta"]["page"] == 1  # type: ignore[index]
        assert page_two.body["meta"]["page"] == 2  # type: ignore[index]
        assert api_.change_list(offset=-1).status == STATUS_BAD_REQUEST
        assert api_.change_list(replica="bad id").status == STATUS_BAD_REQUEST

    def test_get(self) -> None:
        api_ = api()
        api_.change_record("alpha", "note-1")
        reply = api_.change_get("alpha@1")
        assert reply.ok
        assert api_.change_get("nope").status == STATUS_BAD_REQUEST
        assert api_.change_get("alpha@9").status == STATUS_NOT_FOUND


class TestSyncRoutes:
    def test_plan_pull(self) -> None:
        api_ = api("alpha", "beta")
        api_.change_record("alpha", "note-1", {"title": "t"})
        plan = data_of(api_.sync_plan("beta"))
        assert isinstance(plan, dict)
        assert plan["count"] == 1
        pulled = data_of(api_.sync_pull("beta"))
        assert isinstance(pulled, list)
        assert pulled[0]["applied"] is True
        assert data_of(api_.sync_plan("beta")) == {
            "replica": "beta",
            "count": 0,
            "from_vector": {"alpha": 1},
            "to_vector": {"alpha": 1},
            "needs_checkpoint": False,
            "checkpoint_id": "",
            "entries": [],
        }

    def test_push(self) -> None:
        api_ = api("alpha", "beta")
        raw = api_.change_record("alpha", "note-1", {"title": "t"}).data()
        assert isinstance(raw, dict)
        pushed = data_of(api_.sync_push("beta", [raw]))
        assert isinstance(pushed, list)
        assert pushed[0]["applied"] is True
        again = data_of(api_.sync_push("beta", [raw]))
        assert again[0]["applied"] is False
        assert api_.sync_push("beta", "nope").status == STATUS_BAD_REQUEST

    def test_compare(self) -> None:
        api_ = api("alpha", "beta")
        api_.change_record("alpha", "note-1")
        reply = data_of(api_.sync_compare("alpha", "beta"))
        assert isinstance(reply, dict)
        assert reply["relation"] == "after"
        assert reply["source_vector"] == {"alpha": 1}
        assert api_.sync_compare("alpha", "missing").status == STATUS_NOT_FOUND
        assert api_.sync_compare("alpha", "bad id").status == STATUS_BAD_REQUEST


class TestConflictRoutes:
    def _conflicted(self) -> tuple[SyncApi, str]:
        api_ = api("alpha", "beta")
        api_.change_record("alpha", "note-1", {"title": "A"})
        api_.change_record("beta", "note-1", {"title": "B"})
        api_.sync_pull("beta")
        listed = data_of(api_.conflict_list("beta"))
        assert isinstance(listed, list)
        return api_, listed[0]["conflict_id"]

    def test_list_and_resolve(self) -> None:
        api_, conflict_id = self._conflicted()
        open_only = data_of(api_.conflict_list("beta", open_only=True))
        assert len(open_only) == 1  # type: ignore[arg-type]
        resolved = data_of(api_.conflict_resolve("beta", conflict_id, "keep_both"))
        assert resolved["strategy"] == "keep_both"
        assert resolved["status"] == "resolved"
        assert len(data_of(api_.conflict_list("beta", open_only=True))) == 0  # type: ignore[arg-type]

    def test_invalid(self) -> None:
        api_, conflict_id = self._conflicted()
        assert api_.conflict_resolve("beta", conflict_id, "magic").status == STATUS_BAD_REQUEST
        assert api_.conflict_resolve("beta", "missing", "manual").status == STATUS_NOT_FOUND

    def test_list_unknown_replica(self) -> None:
        assert api().conflict_list("beta").status == STATUS_NOT_FOUND


class TestBackupRoutes:
    def test_checkpoint_cycle(self) -> None:
        api_ = api()
        api_.change_record("alpha", "note-1", {"title": "t"})
        created = api_.checkpoint_create("alpha", "first")
        assert created.status == STATUS_CREATED
        checkpoint = data_of(created)
        assert isinstance(checkpoint, dict)
        assert checkpoint["checkpoint_id"] == "ckpt-000001"
        listed = data_of(api_.checkpoint_list())
        assert len(listed) == 1  # type: ignore[arg-type]
        api_.change_record("alpha", "note-1", {"title": "changed"})
        restored = data_of(api_.checkpoint_restore("alpha", "ckpt-000001"))
        assert restored["checkpoint_id"] == "ckpt-000001"

    def test_errors(self) -> None:
        api_ = api()
        assert api_.checkpoint_create("beta").status == STATUS_NOT_FOUND
        assert api_.checkpoint_restore("alpha", "ckpt-999999").status == STATUS_NOT_FOUND
        assert api_.checkpoint_restore("alpha", "nope").status == STATUS_BAD_REQUEST

    def test_compact(self) -> None:
        api_ = api()
        api_.change_record("alpha", "note-1")
        assert api_.log_compact().status == STATUS_CONFLICT
        api_.checkpoint_create("alpha")
        reply = api_.log_compact()
        assert reply.ok
        payload = data_of(reply)
        assert isinstance(payload, dict)
        assert payload["base_position"] == 1


class TestStateAndValidate:
    def test_state(self) -> None:
        api_ = api()
        api_.change_record("alpha", "note-1", {"title": "t"})
        state = data_of(api_.state_get("alpha"))
        assert isinstance(state, dict)
        assert state["vector"] == {"alpha": 1}
        assert len(state["entities"]) == 1  # type: ignore[arg-type]
        entity = data_of(api_.state_get("alpha", entity_id="note-1"))
        assert entity["payload"] == {"title": "t"}  # type: ignore[index]
        assert api_.state_get("alpha", entity_id="missing").status == STATUS_NOT_FOUND
        assert api_.state_get("beta").status == STATUS_NOT_FOUND
        assert api_.state_get("bad id").status == STATUS_BAD_REQUEST

    def test_validate(self) -> None:
        api_ = api()
        api_.change_record("alpha", "note-1", {"title": "t"})
        payload = data_of(api_.validate())
        assert isinstance(payload, dict)
        assert payload["ok"] is True
        assert payload["issues"] == []


class TestHelpers:
    def test_error_from_report(self) -> None:
        report = ValidationReport()
        report.error("bad_field", "Field is bad", "payload.title")
        reply = api_error_from_report(api(), report)
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "bad_field"
        assert reply.error()["details"]["issues"][0]["path"] == "payload.title"
        empty = api_error_from_report(api(), ValidationReport())
        assert empty.error()["code"] == "validation_failed"

    def test_change_ids_of(self) -> None:
        reply = api().change_record("alpha", "note-1")
        entry = ChangeEntry.from_dict(reply.data())  # type: ignore[arg-type]
        assert change_ids_of((entry,)) == ("alpha@1",)
