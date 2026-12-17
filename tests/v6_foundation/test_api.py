"""Tests for the typed v6 foundation API."""

from __future__ import annotations

from typing import Any

import pytest

from redscribe.v6.foundation.api import (
    ROUTE_ENTITY_CREATE,
    ROUTE_HEALTH,
    ROUTE_SNAPSHOT,
    ROUTE_VALIDATE,
    STATUS_BAD_REQUEST,
    STATUS_CONFLICT,
    STATUS_CREATED,
    STATUS_NOT_FOUND,
    STATUS_OK,
    ApiReply,
    FoundationApi,
    api_error_from_report,
    capability_names,
    preference_patch,
)
from redscribe.v6.foundation.service import create_service
from redscribe.v6.foundation.types import Capability
from redscribe.v6.foundation.validation import ValidationReport


def api(role: str = "admin") -> FoundationApi:
    return FoundationApi(create_service(role))


class TestApiReply:
    def test_defaults(self) -> None:
        reply = ApiReply(200)
        assert reply.ok
        assert reply.body == {}
        assert reply.request_id == ""
        assert reply.data() is None
        assert reply.error() == {}

    @pytest.mark.parametrize("status", [99, 600, -1])
    def test_invalid_status(self, status: int) -> None:
        with pytest.raises(ValueError, match="Invalid HTTP status"):
            ApiReply(status)

    def test_non_mapping_body(self) -> None:
        with pytest.raises(ValueError, match="must be a mapping"):
            ApiReply(200, [])

    def test_error_reply_accessors(self) -> None:
        reply = ApiReply(404, {"error": {"code": "not_found", "message": "missing"}})
        assert not reply.ok
        assert reply.error()["code"] == "not_found"

    def test_as_dict(self) -> None:
        reply = ApiReply(200, {"data": 1})
        assert reply.as_dict() == {"status": 200, "body": {"data": 1}}


class TestApiBasics:
    def test_route_manifest(self) -> None:
        client = api()
        routes = client.routes()
        assert len(routes) == 17
        assert routes == tuple(sorted(routes))
        assert ROUTE_HEALTH in routes
        manifest = client.describe()
        assert manifest["version"] == "6.0"
        assert len(manifest["routes"]) == 17

    def test_request_ids_are_monotonic(self) -> None:
        client = api()
        first = client.health().request_id
        second = client.health().request_id
        assert first == "req-000001"
        assert second == "req-000002"

    def test_explicit_request_id(self) -> None:
        client = api()
        reply = client.handle(ROUTE_HEALTH, {}, request_id="req-000100")
        assert reply.request_id == "req-000100"
        assert client.health().request_id == "req-000101"

    def test_etag_is_stable_and_quoted(self) -> None:
        first = api().health()
        second = api().health()
        assert first.etag == second.etag
        assert first.etag.startswith('W/"')
        assert first.etag.endswith('"')

    def test_etag_changes_with_data(self) -> None:
        client = api()
        before = client.entity_list().etag
        client.entity_create({"id": "note:n1", "title": "Note"})
        assert client.entity_list().etag != before

    def test_unknown_route(self) -> None:
        reply = api().handle("does.not.exist")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "unknown_route"

    def test_non_mapping_payload(self) -> None:
        reply = api().handle(ROUTE_HEALTH, ["bad"])
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["message"] == "Payload must be a mapping"

    def test_success_envelope(self) -> None:
        reply = api().health()
        assert reply.status == STATUS_OK
        assert reply.body["data"]["status"] == "ok"
        assert reply.body["meta"] == {
            "request_id": "req-000001",
            "page": 1,
            "per_page": 50,
            "total": 0,
            "etag": reply.etag,
            "version": "6.0",
        }

    def test_error_envelope(self) -> None:
        reply = api().error_reply(
            code="bad",
            message="Broken",
            status=STATUS_CONFLICT,
            request_id="req-1",
            details={"field": "x"},
            path="body.x",
        )
        assert reply.body["error"] == {
            "code": "bad",
            "message": "Broken",
            "details": {"field": "x", "path": "body.x"},
        }
        assert reply.body["meta"]["version"] == "6.0"


class TestEntityRoutes:
    def test_create(self) -> None:
        client = api()
        reply = client.entity_create({"id": "note:n1", "title": "Note"})
        assert reply.status == STATUS_CREATED
        assert reply.data()["id"] == "note:n1"
        assert reply.data()["revision"] == 1

    @pytest.mark.parametrize(
        "payload",
        [
            {},
            {"id": "bad id", "title": "Note"},
            {"id": "note:n1", "title": "", "extra": 1},
        ],
    )
    def test_create_invalid(self, payload: dict[str, Any]) -> None:
        reply = api().entity_create(payload)
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"

    def test_get(self) -> None:
        client = api()
        client.entity_create({"id": "note:n1", "title": "Note"})
        reply = client.entity_get("note:n1")
        assert reply.status == STATUS_OK
        assert reply.data()["title"] == "Note"

    def test_get_missing(self) -> None:
        reply = api().entity_get("note:missing")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "not_found"

    def test_list_pagination(self) -> None:
        client = api()
        for index in range(3):
            client.entity_create({"id": f"note:n{index}", "title": f"Note {index}"})
        reply = client.entity_list(page=2, per_page=2)
        assert reply.body["meta"]["page"] == 2
        assert reply.body["meta"]["per_page"] == 2
        assert reply.body["meta"]["total"] == 3
        assert len(reply.data()) == 1
        assert reply.data()[0]["id"] == "note:n2"

    def test_list_filter_by_kind(self) -> None:
        client = api()
        client.entity_create({"id": "note:n1", "title": "Note"})
        client.entity_create({"id": "finding:f1", "title": "Finding"})
        reply = client.handle("entity.list", {"kind": "finding"})
        assert reply.body["meta"]["total"] == 1

    @pytest.mark.parametrize("page", [0, -1, "1"])
    def test_list_invalid_page(self, page: object) -> None:
        reply = api().handle("entity.list", {"page": page})
        assert reply.status == STATUS_BAD_REQUEST

    def test_update(self) -> None:
        client = api()
        client.entity_create({"id": "note:n1", "title": "Old"})
        reply = client.entity_update("note:n1", {"title": "New", "summary": "S"})
        assert reply.ok
        assert reply.data()["title"] == "New"
        assert reply.data()["revision"] == 2
        assert client.entity_get("note:n1").data()["title"] == "New"

    def test_update_unknown_fields(self) -> None:
        client = api()
        client.entity_create({"id": "note:n1", "title": "Old"})
        reply = client.entity_update("note:n1", {"unknown": "x"})
        assert reply.status == STATUS_BAD_REQUEST
        assert "Unknown entity fields" in reply.error()["message"]

    def test_update_missing(self) -> None:
        reply = api().entity_update("note:n1", {"title": "New"})
        assert reply.status == STATUS_NOT_FOUND

    def test_delete(self) -> None:
        client = api()
        client.entity_create({"id": "note:n1", "title": "Note"})
        reply = client.entity_delete("note:n1")
        assert reply.ok
        assert reply.data() == {"id": "note:n1", "deleted": True}
        assert client.entity_get("note:n1").status == STATUS_NOT_FOUND

    def test_delete_missing(self) -> None:
        assert api().entity_delete("note:n1").status == STATUS_NOT_FOUND

    def test_search(self) -> None:
        client = api()
        client.entity_create({"id": "note:n1", "title": "Kickoff"})
        client.entity_create({"id": "note:n2", "title": "Other"})
        reply = client.entity_search("kickoff")
        assert reply.ok
        assert reply.body["meta"]["total"] == 1
        assert len(reply.data()) == 1

    def test_graph(self) -> None:
        client = api()
        client.entity_create({"id": "note:n1", "title": "Note"})
        reply = client.graph()
        assert reply.ok
        assert len(reply.data()["nodes"]) == 1
        assert reply.data()["degrees"][0]["degree"] == 0


class TestEventRoutes:
    def test_query(self) -> None:
        client = api()
        client.entity_create({"id": "note:n1", "title": "Note"})
        reply = client.events_query({"limit": 10})
        assert reply.ok
        assert reply.body["meta"]["total"] == 1
        assert len(reply.data()) == 1

    def test_query_cursor(self) -> None:
        client = api()
        client.service.emit("domain", "a.b")
        client.service.emit("audit", "c.d", severity="warning")
        reply = client.events_query({"sequence": 1, "limit": 10})
        assert [record["sequence"] for record in reply.data()] == [2]

    @pytest.mark.parametrize(
        "payload",
        [{"sequence": -1}, {"limit": 0}, {"limit": "5"}],
    )
    def test_query_invalid(self, payload: dict[str, Any]) -> None:
        assert api().events_query(payload).status == STATUS_BAD_REQUEST


class TestCommandRoutes:
    def test_search(self) -> None:
        reply = api().command_search("health")
        assert reply.ok
        assert reply.data()[0]["command"]["id"] == "health"

    def test_search_role_filter(self) -> None:
        client = api("viewer")
        reply = client.handle("command.search", {"query": "vault", "role": "viewer"})
        assert reply.ok
        assert "vault.put" not in [item["command"]["id"] for item in reply.data()]

    def test_dispatch(self) -> None:
        reply = api().command_dispatch("health")
        assert reply.ok
        assert reply.data()["status"] == "ok"
        assert reply.data()["command_id"] == "health"

    def test_dispatch_missing(self) -> None:
        reply = api().command_dispatch("teleport")
        assert reply.status == STATUS_OK
        assert reply.data()["status"] == "missing"

    def test_dispatch_denied(self) -> None:
        client = api("viewer")
        reply = client.command_dispatch("vault.put")
        assert reply.data()["status"] == "denied"
        assert len(client.service.bus.by_topic("api.command.denied")) == 1

    def test_dispatch_with_params(self) -> None:
        client = api()
        reply = client.command_dispatch(
            "entity.create",
            {"id": "note:n1", "title": "From API"},
        )
        assert reply.data()["status"] == "ok"
        assert client.service.get_entity("note:n1") is not None


class TestPreferenceRoutes:
    def test_get(self) -> None:
        assert api().preferences_get().data()["theme"] == "dark"

    def test_set(self) -> None:
        client = api()
        reply = client.preferences_set({"theme": "light"})
        assert reply.ok
        assert reply.data()["preferences"]["theme"] == "light"
        assert reply.data()["changes"][0]["field"] == "theme"
        assert preference_patch(reply)["theme"] == "light"

    @pytest.mark.parametrize("values", [{"theme": "neon"}, {"font": "serif"}, []])
    def test_set_invalid(self, values: object) -> None:
        reply = api().handle("preferences.set", values)
        assert reply.status == STATUS_BAD_REQUEST


class TestVaultRoutes:
    def test_put_and_get(self) -> None:
        client = api()
        reply = client.vault_put("settings", {"theme": "dark"})
        assert reply.ok
        assert reply.data()["version"] == 1
        assert client.vault_get("settings").data()["body"] == {"theme": "dark"}

    def test_get_missing(self) -> None:
        assert api().vault_get("settings").status == STATUS_NOT_FOUND

    def test_put_invalid_body(self) -> None:
        reply = api().handle("vault.put", {"id": "settings", "body": []})
        assert reply.status == STATUS_BAD_REQUEST

    def test_put_empty_body(self) -> None:
        reply = api().vault_put("settings", {})
        assert reply.status == STATUS_BAD_REQUEST


class TestDiagnosticRoutes:
    def test_health(self) -> None:
        assert api().health().data()["status"] == "ok"

    def test_snapshot(self) -> None:
        client = api()
        client.entity_create({"id": "note:n1", "title": "Note"})
        reply = client.snapshot()
        assert reply.ok
        assert reply.data()["schema"] == "v8"
        assert len(reply.data()["entities"]["entities"]) == 1

    def test_validate(self) -> None:
        reply = api().validate()
        assert reply.ok
        assert reply.data()["ok"] is True

    def test_route_constants(self) -> None:
        assert ROUTE_ENTITY_CREATE == "entity.create"
        assert ROUTE_SNAPSHOT == "snapshot"
        assert ROUTE_VALIDATE == "validate"


class TestApiHelpers:
    def test_api_error_from_report(self) -> None:
        client = api()
        report = ValidationReport().error("custom_code", "Custom problem", "body.x")
        reply = api_error_from_report(client, report, request_id="req-7")
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "custom_code"
        assert reply.error()["details"]["issues"][0]["path"] == "body.x"
        assert reply.request_id == "req-7"

    def test_api_error_from_empty_report(self) -> None:
        reply = api_error_from_report(api(), ValidationReport())
        assert reply.error()["code"] == "validation_failed"

    def test_capability_names(self) -> None:
        assert capability_names([Capability.WRITE, Capability.READ]) == ("read", "write")

    def test_preference_patch_non_envelope(self) -> None:
        assert preference_patch(ApiReply(200)) == {}

    def test_reply_for_page_data(self) -> None:
        client = api()
        reply = client.reply_for(
            {"items": [1, 2], "page": 3, "per_page": 2, "total": 9},
            {},
        )
        assert reply.data() == [1, 2]
        assert reply.body["meta"]["total"] == 9
        assert reply.body["meta"]["page"] == 3

    def test_reply_for_plain_data(self) -> None:
        assert api().reply_for({"a": 1}, {}).data() == {"a": 1}

    def test_success_status_override(self) -> None:
        assert api().success({"a": 1}, status=STATUS_CREATED).status == STATUS_CREATED
