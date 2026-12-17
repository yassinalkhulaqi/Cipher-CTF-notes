"""Tests for the command-center API routing and envelopes."""

from __future__ import annotations

import pytest

from redscribe.v6.commands.api import (
    ROUTE_HEALTH,
    STATUS_BAD_REQUEST,
    STATUS_CONFLICT,
    STATUS_CREATED,
    STATUS_NOT_FOUND,
    STATUS_OK,
    STATUS_UNPROCESSABLE,
    ApiReply,
    CommandCenterApi,
    api_error_from_report,
    conflict_payload,
)
from redscribe.v6.commands.service import default_center
from redscribe.v6.commands.types import KeyChord
from redscribe.v6.foundation.validation import ValidationReport


def api() -> CommandCenterApi:
    return CommandCenterApi(default_center())


class TestEnvelope:
    def test_routes_sorted(self) -> None:
        routes = api().routes()
        assert routes == tuple(sorted(routes))
        assert ROUTE_HEALTH in routes
        assert len(routes) == 20

    def test_describe(self) -> None:
        manifest = api().describe()
        assert manifest["version"] == "6.0"
        entries = manifest["routes"]
        assert isinstance(entries, list)
        assert entries[0]["name"] == "bindings.conflicts"
        assert entries[0]["summary"]

    def test_request_ids_monotonic(self) -> None:
        instance = api()
        first = instance.handle(ROUTE_HEALTH)
        second = instance.handle(ROUTE_HEALTH)
        assert first.request_id == "req-000001"
        assert second.request_id == "req-000002"

    def test_explicit_request_id_advances_counter(self) -> None:
        instance = api()
        instance.handle(ROUTE_HEALTH, request_id="req-000042")
        assert instance.handle(ROUTE_HEALTH).request_id == "req-000043"

    def test_unknown_route(self) -> None:
        reply = api().handle("nope.nope")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "unknown_route"

    def test_non_mapping_payload(self) -> None:
        reply = api().handle(ROUTE_HEALTH, [])
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"

    def test_etag_is_deterministic(self) -> None:
        first = api().handle(ROUTE_HEALTH)
        second = CommandCenterApi(default_center()).handle(ROUTE_HEALTH)
        assert first.etag == second.etag
        assert first.etag.startswith('W/"')

    def test_success_envelope(self) -> None:
        reply = api().handle(ROUTE_HEALTH)
        assert reply.ok
        assert reply.status == STATUS_OK
        payload = reply.data()
        assert isinstance(payload, dict)
        assert payload["status"] == "ok"

    def test_reply_helpers(self) -> None:
        reply = ApiReply(status=200, body={"data": {"x": 1}, "meta": {"request_id": "r"}})
        assert reply.data() == {"x": 1}
        assert reply.request_id == "r"
        assert reply.error() == {}
        failure = ApiReply(status=400, body={"error": {"code": "x"}})
        assert failure.data() is None
        assert failure.error() == {"code": "x"}

    def test_reply_validates_status(self) -> None:
        with pytest.raises(ValueError, match="status"):
            ApiReply(status=99)

    def test_reply_validates_body(self) -> None:
        with pytest.raises(ValueError, match="mapping"):
            ApiReply(status=200, body=[])  # type: ignore[arg-type]

    def test_as_dict(self) -> None:
        assert ApiReply(status=200, body={}).as_dict() == {"status": 200, "body": {}}


class TestCommands:
    def test_list(self) -> None:
        reply = api().commands_list(per_page=3)
        assert reply.ok
        assert reply.body["meta"]["total"] == 7  # type: ignore[index]
        assert len(reply.data()) == 3

    def test_list_paginates(self) -> None:
        payload = api().commands_list(page=2, per_page=3).data()
        assert payload[0]["id"] == "note.create"

    def test_list_filters_category(self) -> None:
        payload = api().commands_list(category="Security").data()
        assert [entry["id"] for entry in payload] == ["vault.lock"]

    def test_list_hidden(self) -> None:
        instance = api()
        instance.service.register_command({"id": "hidden.cmd", "title": "Hidden", "hidden": True})
        visible = instance.commands_list().data()
        hidden = instance.commands_list(include_hidden=True).data()
        assert "hidden.cmd" not in [entry["id"] for entry in visible]
        assert "hidden.cmd" in [entry["id"] for entry in hidden]

    def test_list_invalid_page(self) -> None:
        reply = api().commands_list(page=0)
        assert reply.status == STATUS_BAD_REQUEST

    def test_get(self) -> None:
        reply = api().commands_get("palette.open")
        assert reply.ok
        assert reply.data()["title"] == "Open command palette"

    def test_get_unknown(self) -> None:
        reply = api().commands_get("missing.cmd")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "unknown_command"

    def test_search(self) -> None:
        reply = api().commands_search("create", limit=5)
        assert reply.ok
        entries = reply.data()
        assert entries[0]["command_id"] in {"note.create", "finding.create"}

    def test_search_invalid_limit(self) -> None:
        assert api().commands_search("x", limit=0).status == STATUS_BAD_REQUEST

    def test_register_created(self) -> None:
        reply = api().commands_register({"id": "x.new", "title": "New"})
        assert reply.status == STATUS_CREATED
        assert reply.data()["id"] == "x.new"

    def test_register_invalid(self) -> None:
        reply = api().commands_register({"id": "Bad", "title": ""})
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["details"]["issues"]  # type: ignore[index]

    def test_register_non_mapping(self) -> None:
        reply = api().handle("commands.register", {"command": []})
        assert reply.status == STATUS_BAD_REQUEST

    def test_register_duplicate(self) -> None:
        reply = api().commands_register({"id": "palette.open", "title": "Dup"})
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_command"

    def test_enable(self) -> None:
        reply = api().commands_enable("palette.open", False)
        assert reply.ok
        assert reply.data()["enabled"] is False

    def test_enable_requires_boolean(self) -> None:
        assert api().handle("commands.enable", {"id": "palette.open", "enabled": 1}).status == 400

    def test_when(self) -> None:
        reply = api().commands_when("palette.open", "editor.focused")
        assert reply.data()["when"] == "editor.focused"

    def test_when_invalid(self) -> None:
        reply = api().commands_when("palette.open", "(")
        assert reply.status == STATUS_BAD_REQUEST

    def test_when_requires_text(self) -> None:
        assert api().handle("commands.when", {"id": "palette.open", "when": 3}).status == 400


class TestPalette:
    def test_query(self) -> None:
        reply = api().palette_query("note", limit=10)
        assert reply.ok
        payload = reply.data()
        assert payload["query"] == "note"
        assert payload["total"] == len(payload["matches"])

    def test_query_empty(self) -> None:
        payload = api().palette_query().data()
        assert payload["total"] == 7

    def test_query_rejects_context(self) -> None:
        reply = api().handle("palette.query", {"context": []})
        assert reply.status == STATUS_BAD_REQUEST


class TestBindings:
    def test_map(self) -> None:
        payload = api().bindings_map().data()
        assert payload["platform"] == "linux"
        assert payload["total"] == 6
        assert payload["groups"][0]["category"] == "Editor"

    def test_map_mac(self) -> None:
        payload = api().bindings_map("mac").data()
        bindings = [
            entry["binding"]
            for group in payload["groups"]  # type: ignore[union-attr]
            for entry in group["entries"]
        ]
        assert "⌘K" in bindings

    def test_map_invalid_platform(self) -> None:
        assert api().bindings_map("amiga").status == STATUS_BAD_REQUEST

    def test_conflicts(self) -> None:
        payload = api().bindings_conflicts().data()
        assert payload == {"platform": "linux", "conflicts": [], "total": 0}

    def test_resolve(self) -> None:
        payload = api().bindings_resolve("Mod+K").data()
        assert payload["command"]["id"] == "palette.open"

    def test_resolve_unknown(self) -> None:
        reply = api().bindings_resolve("Ctrl+Q")
        assert reply.status == STATUS_NOT_FOUND

    def test_resolve_invalid(self) -> None:
        reply = api().handle("bindings.resolve", {"binding": "Ctrl+"})
        assert reply.status == STATUS_BAD_REQUEST

    def test_conflict_payload(self) -> None:
        assert conflict_payload(()) == []


class TestMacros:
    def test_list(self) -> None:
        payload = api().macros_list().data()
        assert payload["total"] == 1
        assert payload["macros"][0]["name"] == "triage"

    def test_register_created(self) -> None:
        reply = api().macros_register(
            {
                "name": "quick",
                "title": "Quick",
                "steps": [{"command_id": "editor.toggle_focus"}],
            }
        )
        assert reply.status == STATUS_CREATED
        assert reply.data()["name"] == "quick"

    def test_register_invalid(self) -> None:
        assert api().macros_register({"name": "bad"}).status == STATUS_BAD_REQUEST

    def test_register_non_mapping(self) -> None:
        assert api().handle("macros.register", {"macro": 3}).status == STATUS_BAD_REQUEST

    def test_expand(self) -> None:
        payload = api().macros_expand("triage", {"title": "x"}).data()
        assert len(payload["steps"]) == 3

    def test_expand_unknown(self) -> None:
        reply = api().macros_expand("missing")
        assert reply.status == STATUS_BAD_REQUEST

    def test_expand_inputs_must_be_mapping(self) -> None:
        assert api().handle("macros.expand", {"name": "triage", "inputs": 3}).status == 400


class TestHistory:
    def test_record_and_list(self) -> None:
        instance = api()
        recorded = instance.history_record({"command_id": "palette.open"})
        assert recorded.ok
        assert recorded.data()["sequence"] == 1
        listed = instance.history_list().data()
        assert len(listed) == 1
        assert listed[0]["command_id"] == "palette.open"

    def test_record_invalid(self) -> None:
        reply = api().history_record({"command_id": ""})
        assert reply.status == STATUS_BAD_REQUEST

    def test_record_non_mapping(self) -> None:
        assert api().handle("history.record", {"invocation": []}).status == 400

    def test_record_unknown_command(self) -> None:
        reply = api().history_record({"command_id": "missing.cmd"})
        assert reply.status == STATUS_NOT_FOUND

    def test_list_pagination(self) -> None:
        instance = api()
        for _ in range(3):
            instance.history_record({"command_id": "palette.open"})
        payload = instance.history_list(page=2, per_page=2).data()
        assert len(payload) == 1
        assert instance.history_list(limit=0).data() == []

    def test_list_invalid_limit(self) -> None:
        assert api().handle("history.list", {"limit": -1}).status == STATUS_BAD_REQUEST


class TestDocsAndState:
    def test_docs_markdown(self) -> None:
        payload = api().docs_shortcuts().data()
        assert payload["style"] == "markdown"
        assert payload["text"].startswith("# Keyboard shortcuts")

    def test_docs_text(self) -> None:
        payload = api().docs_shortcuts("mac", "text").data()
        assert "macOS" in payload["text"]

    def test_docs_invalid_style(self) -> None:
        reply = api().docs_shortcuts(style="html")
        assert reply.status == STATUS_BAD_REQUEST

    def test_snapshot(self) -> None:
        payload = api().snapshot().data()
        assert payload["version"] == "6.0"
        assert len(payload["commands"]) == 7

    def test_restore(self) -> None:
        instance = api()
        snapshot = instance.snapshot().data()
        restored = instance.restore(snapshot)  # type: ignore[arg-type]
        assert restored.data() == {"restored": True, "commands": 7}

    def test_restore_invalid(self) -> None:
        reply = api().restore({})
        assert reply.status == STATUS_UNPROCESSABLE
        assert reply.error()["code"] == "invalid_snapshot"

    def test_restore_non_mapping(self) -> None:
        assert api().handle("restore", {"snapshot": []}).status == STATUS_BAD_REQUEST

    def test_validate(self) -> None:
        payload = api().validate().data()
        assert payload["ok"] is True

    def test_health(self) -> None:
        reply = api().health()
        assert reply.data()["status"] == "ok"  # type: ignore[index]


class TestErrorHelpers:
    def test_api_error_from_report(self) -> None:
        report = ValidationReport()
        report.error("invalid_value", "Bad value", "field")
        reply = api_error_from_report(api(), report)
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_value"

    def test_api_error_from_empty_report(self) -> None:
        reply = api_error_from_report(api(), ValidationReport())
        assert reply.error()["code"] == "validation_failed"

    def test_error_status_codes(self) -> None:
        instance = api()
        assert instance.error_reply(code="x", message="y", status=STATUS_CONFLICT).status == 409
        assert STATUS_OK == 200
        assert STATUS_CREATED == 201
        assert STATUS_NOT_FOUND == 404
        assert STATUS_UNPROCESSABLE == 422

    def test_binding_resolution_platform(self) -> None:
        reply = api().bindings_resolve("Meta+K", "mac")
        assert reply.ok
        assert reply.data()["binding"] == "Meta+K"
        assert KeyChord.parse("Meta+K").label() == "Meta+K"
