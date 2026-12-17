"""Tests for the typed playbook orchestrator API facade."""

from __future__ import annotations

from typing import Any

import pytest

from redscribe.v6.foundation.types import ValidationIssue, canonical_json
from redscribe.v6.playbooks import (
    ROUTE_CREATE,
    ROUTE_GET,
    ROUTE_HEALTH,
    ROUTE_SUMMARIES,
    PlaybookApi,
    PlaybookApiError,
    PlaybookService,
    PlaybookValidationReport,
    api_error_from_report,
    reply_json,
)

from .helpers import diamond_playbook, make_playbook, make_step


def api_with_diamond() -> PlaybookApi:
    """Build an API over a service holding one diamond playbook."""
    service = PlaybookService()
    service.register(diamond_playbook())
    return PlaybookApi(service)


def data_of(reply: Any) -> Any:
    """Return the data payload of a success reply."""
    assert reply.ok, reply.body
    return reply.data()


class TestRouting:
    def test_routes_are_described(self) -> None:
        api = api_with_diamond()
        routes = api.routes()
        assert routes == tuple(sorted(routes))
        assert ROUTE_HEALTH in routes
        assert ROUTE_CREATE in routes
        manifest = api.describe()
        assert manifest["version"] == "6.0"
        entries = manifest["routes"]
        assert isinstance(entries, list)
        assert {"name": ROUTE_HEALTH, "summary": ROUTE_SUMMARIES[ROUTE_HEALTH]} in entries

    def test_unknown_route(self) -> None:
        reply = PlaybookApi().handle("playbook.nope")
        assert reply.status == 404
        assert not reply.ok
        assert reply.error()["code"] == "unknown_route"

    def test_payload_must_be_mapping(self) -> None:
        reply = PlaybookApi().handle(ROUTE_HEALTH, ["nope"])
        assert reply.status == 400
        assert reply.error()["code"] == "invalid_request"

    def test_request_ids_are_monotonic(self) -> None:
        api = PlaybookApi()
        first = api.health()
        second = api.health()
        assert first.request_id == "pb-000001"
        assert second.request_id == "pb-000002"

    def test_explicit_request_id_wins_and_advances_counter(self) -> None:
        api = PlaybookApi()
        reply = api.handle(ROUTE_HEALTH, request_id="pb-000042")
        assert reply.request_id == "pb-000042"
        assert api.next_request_id() == "pb-000043"

    def test_health_envelope(self) -> None:
        reply = api_with_diamond().health()
        assert reply.status == 200
        payload = data_of(reply)
        assert payload["status"] == "ok"
        assert payload["counters"]["playbooks"] == 1
        assert reply.etag.startswith('W/"')

    def test_default_service(self) -> None:
        api = PlaybookApi()
        assert api.service.list() == ()

    def test_service_is_injectable(self) -> None:
        service = PlaybookService()
        api = PlaybookApi(service)
        assert api.service is service


class TestPlaybookRoutes:
    def test_create_and_get(self) -> None:
        api = PlaybookApi()
        created = api.create(diamond_playbook().as_dict())
        assert created.status == 201
        revision = data_of(created)
        assert revision["playbook_id"] == "triage"
        assert revision["version"] == 1
        fetched = api.get("triage")
        assert fetched.status == 200
        assert data_of(fetched)["title"] == "Playbook triage"

    def test_create_nested_payload(self) -> None:
        api = PlaybookApi()
        reply = api.handle(ROUTE_CREATE, {"playbook": diamond_playbook().as_dict()})
        assert reply.status == 201

    def test_create_invalid(self) -> None:
        api = PlaybookApi()
        reply = api.create({"id": "x", "title": "X", "steps": "nope"})
        assert reply.status == 400
        error = reply.error()
        assert error["code"] == "validation_failed"
        details = error["details"]
        assert isinstance(details, dict)
        assert details["issues"]

    def test_create_payload_must_be_mapping(self) -> None:
        api = PlaybookApi()
        reply = api.handle(ROUTE_CREATE, {"playbook": "nope"})
        assert reply.status == 400
        assert reply.error()["code"] == "invalid_request"

    def test_get_unknown(self) -> None:
        reply = PlaybookApi().get("ghost")
        assert reply.status == 404
        assert reply.error()["code"] == "not_found"

    def test_list_pagination(self) -> None:
        api = PlaybookApi()
        for name in ("alpha", "beta", "gamma"):
            api.create(make_playbook((make_step(name),), playbook_id=name).as_dict())
        reply = api.list(page=2, per_page=2)
        assert reply.ok
        items = data_of(reply)
        assert len(items) == 1
        assert items[0]["id"] == "gamma"
        meta = reply.body["meta"]
        assert meta["total"] == 3  # type: ignore[index]
        assert meta["page"] == 2  # type: ignore[index]

    def test_list_rejects_bad_page(self) -> None:
        reply = PlaybookApi().list(page=0)
        assert reply.status == 400
        assert reply.error()["code"] == "invalid_request"

    def test_delete(self) -> None:
        api = api_with_diamond()
        reply = api.delete("triage")
        assert reply.status == 200
        assert data_of(reply) == {"id": "triage", "deleted": True}
        assert api.delete("triage").status == 404

    def test_search(self) -> None:
        api = api_with_diamond()
        reply = api.search("triage")
        assert [entry["id"] for entry in data_of(reply)] == ["triage"]
        assert api.search("nothing").ok


class TestExecutionRoutes:
    def test_validate(self) -> None:
        reply = api_with_diamond().validate("triage")
        assert reply.ok
        assert data_of(reply)["ok"] is True

    def test_validate_unknown(self) -> None:
        assert api_with_diamond().validate("ghost").status == 404

    def test_plan(self) -> None:
        reply = api_with_diamond().plan("triage")
        payload = data_of(reply)
        assert payload["order"] == ["root", "left", "right", "sink"]
        assert payload["levels"] == [["root"], ["left", "right"], ["sink"]]

    def test_preview(self) -> None:
        api = api_with_diamond()
        reply = api.preview("triage")
        assert data_of(reply)["trace"]["run_id"] == "run-000001"  # type: ignore[index]
        assert api.service.store.run_count == 0

    def test_preview_variables_must_be_mapping(self) -> None:
        reply = api_with_diamond().handle("playbook.preview", {"id": "triage", "variables": "nope"})
        assert reply.status == 400

    def test_run_and_history(self) -> None:
        api = api_with_diamond()
        first = api.run("triage")
        assert data_of(first)["run_id"] == "run-000001"
        second = api.run("triage", {"mode": "deep"})
        assert data_of(second)["run_id"] == "run-000002"
        history = api.runs("triage", limit=5)
        records = data_of(history)
        assert [record["run_id"] for record in records] == ["run-000001", "run-000002"]

    def test_runs_requires_positive_limit(self) -> None:
        reply = api_with_diamond().runs(limit=0)
        assert reply.status == 400

    def test_run_get(self) -> None:
        api = api_with_diamond()
        api.run("triage")
        reply = api.run_get("run-000001")
        assert data_of(reply)["status"] == "succeeded"
        assert api.run_get("run-999999").status == 404

    def test_rollback(self) -> None:
        api = api_with_diamond()
        api.run("triage")
        reply = api.rollback("run-000001")
        plan = data_of(reply)
        assert [entry["step_id"] for entry in plan["steps"]] == [
            "sink",
            "right",
            "left",
            "root",
        ]

    def test_rollback_unknown(self) -> None:
        assert api_with_diamond().rollback("run-999999").status == 404


class TestScheduleRoutes:
    def test_schedule_and_tick(self) -> None:
        api = api_with_diamond()
        reply = api.schedule(
            {
                "id": "hourly",
                "playbook_id": "triage",
                "interval_ticks": 5,
                "next_tick": 0,
            }
        )
        assert data_of(reply)["id"] == "hourly"
        schedules = api.schedules()
        assert len(data_of(schedules)) == 1
        tick = api.tick(0)
        runs = data_of(tick)
        assert len(runs) == 1
        assert api.tick(1).ok
        assert data_of(api.tick(1)) == []

    def test_schedule_accepts_model(self) -> None:
        from redscribe.v6.playbooks import Schedule

        api = api_with_diamond()
        reply = api.schedule(Schedule(id="hourly", playbook_id="triage", interval_ticks=2))
        assert reply.ok

    def test_invalid_schedule(self) -> None:
        api = api_with_diamond()
        reply = api.schedule({"id": "hourly", "playbook_id": "triage", "interval_ticks": 0})
        assert reply.status == 400
        assert reply.error()["code"] == "invalid_request"

    def test_tick_requires_integer(self) -> None:
        reply = api_with_diamond().tick("now")  # type: ignore[arg-type]
        assert reply.status == 400

    def test_tick_variables_must_be_mapping(self) -> None:
        reply = api_with_diamond().handle("playbook.tick", {"tick": 0, "variables": "nope"})
        assert reply.status == 400

    def test_schedules_filter(self) -> None:
        api = api_with_diamond()
        api.schedule({"id": "hourly", "playbook_id": "triage", "interval_ticks": 1})
        assert len(data_of(api.schedules("triage"))) == 1
        assert data_of(api.schedules("other")) == []


class TestSnapshotRoutes:
    def test_snapshot_and_restore(self) -> None:
        api = api_with_diamond()
        api.run("triage")
        snapshot = data_of(api.snapshot())
        assert snapshot["run_sequence"] == 1
        fresh = PlaybookApi()
        restored = fresh.restore(snapshot)
        assert data_of(restored)["restored"] is True
        assert fresh.get("triage").ok
        assert fresh.run_get("run-000001").ok

    def test_restore_rejects_non_mapping(self) -> None:
        reply = PlaybookApi().handle("playbook.restore", {"snapshot": "nope"})
        assert reply.status == 400

    def test_restore_conflict(self) -> None:
        api = api_with_diamond()
        snapshot = data_of(api.snapshot())
        snapshot["run_sequence"] = 99
        reply = PlaybookApi().restore(snapshot)
        assert reply.status == 409
        assert reply.error()["code"] == "integrity_error"


class TestReplyHelpers:
    def test_success_with_explicit_request_id(self) -> None:
        api = PlaybookApi()
        reply = api.success({"x": 1}, request_id="pb-000009", total=3)
        assert reply.request_id == "pb-000009"
        assert reply.etag.startswith('W/"')
        assert data_of(reply) == {"x": 1}

    def test_error_reply(self) -> None:
        api = PlaybookApi()
        reply = api.error_reply(code="bad", message="Bad", status=422, details={"a": 1})
        assert reply.status == 422
        assert reply.error() == {"code": "bad", "message": "Bad", "details": {"a": 1}}

    def test_api_error_from_report(self) -> None:
        api = PlaybookApi()
        report = PlaybookValidationReport.of((ValidationIssue(code="x", message="X", path="p"),))
        reply = api_error_from_report(api, report)
        assert reply.status == 422
        assert reply.error()["code"] == "x"

    def test_reply_json_is_canonical(self) -> None:
        api = PlaybookApi()
        reply = api.success({"b": 2, "a": 1})
        encoded = reply_json(reply)
        assert encoded == canonical_json(dict(reply.body))

    def test_api_error_model(self) -> None:
        error = PlaybookApiError("code", "message", status=409, details={"k": 1})
        payload = error.as_dict()
        assert payload == {
            "code": "code",
            "message": "message",
            "status": 409,
            "details": {"k": 1},
        }
        assert str(error) == "message"

    def test_api_error_route_mapping(self) -> None:
        api = PlaybookApi()

        def boom(values: Any) -> Any:
            raise PlaybookApiError("teapot", "Short and stout", status=418)

        api._routes["playbook.boom"] = boom
        reply = api.handle("playbook.boom")
        assert reply.status == 418
        assert reply.error()["code"] == "teapot"


class TestUnhandledValueErrors:
    def test_value_error_becomes_bad_request(self) -> None:
        api = PlaybookApi()

        def boom(values: Any) -> Any:
            raise ValueError("bad value")

        api._routes["playbook.boom"] = boom
        reply = api.handle("playbook.boom")
        assert reply.status == 400
        assert reply.error()["message"] == "bad value"

    def test_key_error_becomes_not_found(self) -> None:
        api = PlaybookApi()

        def boom(values: Any) -> Any:
            raise KeyError("missing")

        api._routes["playbook.boom"] = boom
        reply = api.handle("playbook.boom")
        assert reply.status == 404
        assert "missing" in reply.error()["message"]


class TestRouteConstants:
    @pytest.mark.parametrize("route", sorted(ROUTE_SUMMARIES))
    def test_every_summary_has_a_route(self, route: str) -> None:
        assert route in PlaybookApi().routes()

    def test_get_route_constant(self) -> None:
        assert ROUTE_GET == "playbook.get"
