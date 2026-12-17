"""Tests for the automation API envelope facade."""

from __future__ import annotations

from typing import Any

from redscribe.v6.automation_cli.api import (
    ROUTE_COMMANDS_GET,
    ROUTE_COMMANDS_LIST,
    ROUTE_COMMANDS_SEARCH,
    ROUTE_COMPLETE,
    ROUTE_CONTEXT,
    ROUTE_CONTEXT_RESET,
    ROUTE_DESCRIBE,
    ROUTE_DISPATCH,
    ROUTE_FORMAT,
    ROUTE_HEALTH,
    ROUTE_HELP,
    ROUTE_MACRO_DELETE,
    ROUTE_MACRO_EXPAND,
    ROUTE_MACRO_GET,
    ROUTE_MACRO_LIST,
    ROUTE_MACRO_SAVE,
    ROUTE_PARSE,
    ROUTE_PARSE_SCRIPT,
    ROUTE_RESTORE,
    ROUTE_SCRIPT_RUN,
    ROUTE_SNAPSHOT,
    ROUTE_VALIDATE,
    ROUTE_VALIDATE_SCRIPT,
    STATUS_BAD_REQUEST,
    STATUS_CONFLICT,
    STATUS_CREATED,
    STATUS_NOT_FOUND,
    STATUS_OK,
    AutomationApi,
    Page,
    api_error_from_report,
    create_api,
)
from redscribe.v6.automation_cli.service import create_service
from redscribe.v6.automation_cli.validation import ValidationReport


def api() -> AutomationApi:
    return AutomationApi(create_service())


def ok(reply: Any) -> Any:
    assert reply.status == STATUS_OK, reply.body
    return reply.data()


class TestBasics:
    def test_route_manifest(self) -> None:
        client = api()
        routes = client.routes()
        assert routes == tuple(sorted(routes))
        assert len(routes) == 23
        assert ROUTE_HEALTH in routes
        manifest = client.describe()
        assert manifest["version"] == "6.0"
        assert len(manifest["routes"]) == 23  # type: ignore[arg-type]

    def test_request_ids_monotonic(self) -> None:
        client = api()
        assert client.handle(ROUTE_HEALTH).request_id == "req-000001"
        assert client.handle(ROUTE_HEALTH).request_id == "req-000002"

    def test_explicit_request_id(self) -> None:
        client = api()
        reply = client.handle(ROUTE_HEALTH, {}, request_id="req-000100")
        assert reply.request_id == "req-000100"
        assert client.handle(ROUTE_HEALTH).request_id == "req-000101"

    def test_etag_is_stable(self) -> None:
        first = api().handle(ROUTE_HEALTH)
        second = api().handle(ROUTE_HEALTH)
        assert first.etag == second.etag
        assert first.etag.startswith('W/"')

    def test_unknown_route(self) -> None:
        reply = api().handle("automation.nope")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "unknown_route"

    def test_non_mapping_payload(self) -> None:
        reply = api().handle(ROUTE_HEALTH, ["bad"])
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["message"] == "Payload must be a mapping"

    def test_default_payload(self) -> None:
        assert api().handle(ROUTE_HEALTH, None).ok

    def test_page_as_dict(self) -> None:
        page = Page(items=(1, 2), page=2, per_page=1, total=5)
        assert page.as_dict() == {"items": [1, 2], "page": 2, "per_page": 1, "total": 5}

    def test_error_from_report(self) -> None:
        body = api_error_from_report(ValidationReport().error("bad", "Broke"))
        assert body.code == "validation_failed"
        assert body.message == "Broke"
        assert body.issues[0].code == "bad"
        empty = api_error_from_report(ValidationReport())
        assert empty.message == "Validation failed"

    def test_create_api(self) -> None:
        assert create_api().routes()


class TestDescribeAndHealth:
    def test_describe(self) -> None:
        data = ok(api().handle(ROUTE_DESCRIBE))
        assert data["version"] == "6.0"
        assert "note.create" in data["commands"]
        assert data["context"] == "simulated"
        assert data["routes"]

    def test_health(self) -> None:
        data = ok(api().handle(ROUTE_HEALTH))
        assert data["status"] == "ok"
        assert data["commands"] >= 10

    def test_etag_changes_with_data(self) -> None:
        client = api()
        before = client.handle(ROUTE_CONTEXT).etag
        client.handle(ROUTE_DISPATCH, {"argv": "note.create X", "dry_run": False})
        assert client.handle(ROUTE_CONTEXT).etag != before


class TestCommandRoutes:
    def test_list(self) -> None:
        reply = api().handle(ROUTE_COMMANDS_LIST, {"per_page": 3})
        data = ok(reply)
        assert len(data["items"]) == 3
        assert data["total"] >= 10
        assert reply.body["meta"]["total"] == data["total"]  # type: ignore[index]

    def test_list_pagination(self) -> None:
        client = api()
        first = ok(client.handle(ROUTE_COMMANDS_LIST, {"per_page": 2, "page": 1}))
        second = ok(client.handle(ROUTE_COMMANDS_LIST, {"per_page": 2, "page": 2}))
        assert first["items"] != second["items"]

    def test_list_category(self) -> None:
        data = ok(api().handle(ROUTE_COMMANDS_LIST, {"category": "notes"}))
        assert data["items"]
        assert all(item["category"] == "notes" for item in data["items"])

    def test_list_query(self) -> None:
        data = ok(api().handle(ROUTE_COMMANDS_LIST, {"query": "export"}))
        assert [item["name"] for item in data["items"]] == ["export"]

    def test_list_invalid_page(self) -> None:
        reply = api().handle(ROUTE_COMMANDS_LIST, {"page": 0})
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"

    def test_list_invalid_type(self) -> None:
        assert api().handle(ROUTE_COMMANDS_LIST, {"page": "one"}).status == STATUS_BAD_REQUEST

    def test_get(self) -> None:
        data = ok(api().handle(ROUTE_COMMANDS_GET, {"name": "note.create"}))
        assert data["name"] == "note.create"
        alias = ok(api().handle(ROUTE_COMMANDS_GET, {"name": "nc"}))
        assert alias["name"] == "note.create"

    def test_get_missing(self) -> None:
        reply = api().handle(ROUTE_COMMANDS_GET, {"name": "ghost"})
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "not_found"

    def test_get_blank(self) -> None:
        assert api().handle(ROUTE_COMMANDS_GET, {"name": " "}).status == STATUS_BAD_REQUEST

    def test_search(self) -> None:
        data = ok(api().handle(ROUTE_COMMANDS_SEARCH, {"query": "note", "limit": 2}))
        assert data["query"] == "note"
        assert len(data["matches"]) <= 2
        assert data["matches"][0]["summary"]


class TestParseRoutes:
    def test_parse_ok(self) -> None:
        data = ok(api().handle(ROUTE_PARSE, {"argv": "note.create Hello"}))
        assert data["ok"]
        assert data["invocation"]["command"] == "note.create"

    def test_parse_error(self) -> None:
        data = ok(api().handle(ROUTE_PARSE, {"argv": "ghost"}))
        assert not data["ok"]
        assert data["issues"][0]["code"] == "unknown_command"

    def test_parse_requires_argv(self) -> None:
        assert api().handle(ROUTE_PARSE, {}).status == STATUS_BAD_REQUEST

    def test_parse_script(self) -> None:
        data = ok(api().handle(ROUTE_PARSE_SCRIPT, {"text": "note.list; ghost"}))
        assert len(data["results"]) == 2
        assert data["results"][0]["ok"]
        assert not data["results"][1]["ok"]

    def test_parse_script_requires_text(self) -> None:
        assert api().handle(ROUTE_PARSE_SCRIPT, {}).status == STATUS_BAD_REQUEST


class TestCompletionRoute:
    def test_complete(self) -> None:
        data = ok(api().handle(ROUTE_COMPLETE, {"argv": "export --format "}))
        assert [entry["value"] for entry in data["suggestions"]] == [
            "csv",
            "json",
            "markdown",
            "plain",
            "table",
        ]

    def test_complete_limit(self) -> None:
        data = ok(api().handle(ROUTE_COMPLETE, {"argv": "", "limit": 2}))
        assert len(data["suggestions"]) == 2

    def test_complete_empty_argv(self) -> None:
        data = ok(api().handle(ROUTE_COMPLETE, {}))
        assert data["suggestions"]

    def test_complete_invalid_limit(self) -> None:
        assert api().handle(ROUTE_COMPLETE, {"limit": 0}).status == STATUS_BAD_REQUEST


class TestHelpRoute:
    def test_overview(self) -> None:
        data = ok(api().handle(ROUTE_HELP))
        assert "automation command reference" in data["text"]

    def test_command(self) -> None:
        data = ok(api().handle(ROUTE_HELP, {"command": "note.create"}))
        assert "Usage: redscribe note.create" in data["text"]

    def test_structured(self) -> None:
        data = ok(api().handle(ROUTE_HELP, {"command": "note.create", "structured": True}))
        assert data["title"].startswith("note.create")
        assert data["sections"]

    def test_width_too_small(self) -> None:
        assert api().handle(ROUTE_HELP, {"width": 10}).status == STATUS_BAD_REQUEST

    def test_unknown_command(self) -> None:
        assert api().handle(ROUTE_HELP, {"command": "ghost"}).status == STATUS_CONFLICT

    def test_invalid_boolean(self) -> None:
        assert api().handle(ROUTE_HELP, {"structured": "yes"}).status == STATUS_BAD_REQUEST


class TestFormatRoute:
    def test_table(self) -> None:
        data = ok(
            api().handle(
                ROUTE_FORMAT,
                {"headers": ["id", "title"], "rows": [["1", "One"]]},
            )
        )
        assert data["format"] == "table"
        assert data["rows"] == 1
        assert "One" in data["text"]

    def test_json_with_mappings(self) -> None:
        data = ok(
            api().handle(
                ROUTE_FORMAT,
                {
                    "headers": ["a", "b"],
                    "rows": [{"b": "2", "a": "1"}],
                    "format": "json",
                },
            )
        )
        assert data["text"] == '[{"a":"1","b":"2"}]'

    def test_alignment_and_width(self) -> None:
        data = ok(
            api().handle(
                ROUTE_FORMAT,
                {
                    "headers": ["n"],
                    "rows": [["1234"]],
                    "align": ["right"],
                    "max_width": 10,
                },
            )
        )
        assert "1234" in data["text"]

    def test_requires_headers(self) -> None:
        assert api().handle(ROUTE_FORMAT, {"rows": []}).status == STATUS_BAD_REQUEST

    def test_invalid_headers(self) -> None:
        assert api().handle(ROUTE_FORMAT, {"headers": "id"}).status == STATUS_BAD_REQUEST
        assert api().handle(ROUTE_FORMAT, {"headers": [1]}).status == STATUS_BAD_REQUEST

    def test_invalid_rows(self) -> None:
        reply = api().handle(ROUTE_FORMAT, {"headers": ["a"], "rows": "bad"})
        assert reply.status == STATUS_BAD_REQUEST

    def test_invalid_row_entry(self) -> None:
        reply = api().handle(ROUTE_FORMAT, {"headers": ["a"], "rows": [3]})
        assert reply.status == STATUS_BAD_REQUEST

    def test_unknown_format(self) -> None:
        reply = api().handle(ROUTE_FORMAT, {"headers": ["a"], "rows": [], "format": "yaml"})
        assert reply.status == STATUS_BAD_REQUEST


class TestMacroRoutes:
    def test_save_list_get_delete(self) -> None:
        client = api()
        reply = client.handle(
            ROUTE_MACRO_SAVE,
            {"macro": {"name": "m", "summary": "M", "steps": ["note.list"]}},
        )
        assert reply.status == STATUS_CREATED
        assert reply.data()["revision"] == 1

        listed = ok(client.handle(ROUTE_MACRO_LIST))
        assert listed["count"] == 1
        assert listed["macros"][0]["name"] == "m"

        fetched = ok(client.handle(ROUTE_MACRO_GET, {"name": "m"}))
        assert fetched["steps"] == ["note.list"]

        deleted = ok(client.handle(ROUTE_MACRO_DELETE, {"name": "m"}))
        assert deleted["op"] == "delete"
        assert client.handle(ROUTE_MACRO_GET, {"name": "m"}).status == STATUS_NOT_FOUND

    def test_save_requires_macro(self) -> None:
        assert api().handle(ROUTE_MACRO_SAVE, {}).status == STATUS_BAD_REQUEST

    def test_save_invalid_macro(self) -> None:
        reply = api().handle(
            ROUTE_MACRO_SAVE,
            {"macro": {"name": "m", "summary": "M", "steps": ["ghost.command"]}},
        )
        assert reply.status == STATUS_CONFLICT

    def test_delete_missing(self) -> None:
        assert api().handle(ROUTE_MACRO_DELETE, {"name": "ghost"}).status == STATUS_NOT_FOUND

    def test_expand(self) -> None:
        client = api()
        client.handle(
            ROUTE_MACRO_SAVE,
            {
                "macro": {
                    "name": "m",
                    "summary": "M",
                    "steps": ["note.show ${target}"],
                    "variables": [{"name": "target", "default": "note-0001"}],
                }
            },
        )
        data = ok(client.handle(ROUTE_MACRO_EXPAND, {"name": "m"}))
        assert data["ok"]
        assert data["invocations"][0]["positionals"] == ["note-0001"]

    def test_expand_with_bindings(self) -> None:
        client = api()
        client.handle(
            ROUTE_MACRO_SAVE,
            {
                "macro": {
                    "name": "m",
                    "summary": "M",
                    "steps": ["note.show ${target}"],
                    "variables": [{"name": "target"}],
                }
            },
        )
        data = ok(
            client.handle(ROUTE_MACRO_EXPAND, {"name": "m", "bindings": {"target": "note-0002"}})
        )
        assert data["invocations"][0]["positionals"] == ["note-0002"]

    def test_expand_missing(self) -> None:
        reply = api().handle(ROUTE_MACRO_EXPAND, {"name": "ghost"})
        assert reply.status == STATUS_NOT_FOUND

    def test_bindings_must_be_mapping(self) -> None:
        client = api()
        client.handle(
            ROUTE_MACRO_SAVE, {"macro": {"name": "m", "summary": "M", "steps": ["note.list"]}}
        )
        assert client.handle(ROUTE_MACRO_EXPAND, {"name": "m", "bindings": []}).status == 400


class TestDispatchRoutes:
    def test_dry_run_default(self) -> None:
        client = api()
        before = ok(client.handle(ROUTE_CONTEXT))
        data = ok(client.handle(ROUTE_DISPATCH, {"argv": "note.create X"}))
        assert data["dry_run"] is True
        assert data["ok"]
        assert ok(client.handle(ROUTE_CONTEXT)) == before

    def test_apply(self) -> None:
        client = api()
        data = ok(client.handle(ROUTE_DISPATCH, {"argv": "note.create X", "dry_run": False}))
        assert data["ok"]
        context = ok(client.handle(ROUTE_CONTEXT))
        assert context["notes"][-1]["title"] == "X"

    def test_requires_argv(self) -> None:
        assert api().handle(ROUTE_DISPATCH, {}).status == STATUS_BAD_REQUEST

    def test_invalid_dry_run(self) -> None:
        assert api().handle(ROUTE_DISPATCH, {"argv": "note.list", "dry_run": "yes"}).status == 400

    def test_dispatch_error_payload(self) -> None:
        data = ok(api().handle(ROUTE_DISPATCH, {"argv": "note.show note-9999"}))
        assert not data["ok"]
        assert data["issues"][0]["code"] == "resource_not_found"

    def test_script_run(self) -> None:
        client = api()
        data = ok(
            client.handle(
                ROUTE_SCRIPT_RUN,
                {"text": "note.create A; note.create B", "dry_run": False},
            )
        )
        assert data["ok"]
        assert len(data["results"]) == 2
        assert len(data["context"]["notes"]) == 4

    def test_script_run_requires_text(self) -> None:
        assert api().handle(ROUTE_SCRIPT_RUN, {}).status == STATUS_BAD_REQUEST


class TestContextRoutes:
    def test_context(self) -> None:
        data = ok(api().handle(ROUTE_CONTEXT))
        assert len(data["notes"]) == 2
        assert len(data["findings"]) == 2

    def test_reset(self) -> None:
        client = api()
        client.handle(ROUTE_DISPATCH, {"argv": "note.delete note-0001", "dry_run": False})
        data = ok(client.handle(ROUTE_CONTEXT_RESET))
        assert len(data["notes"]) == 2


class TestValidationRoutes:
    def test_validate(self) -> None:
        data = ok(api().handle(ROUTE_VALIDATE))
        assert data["ok"]

    def test_validate_script(self) -> None:
        data = ok(api().handle(ROUTE_VALIDATE_SCRIPT, {"text": "note.list; ghost"}))
        assert not data["ok"]
        assert data["issues"][0]["path"].startswith("script.1")

    def test_validate_script_requires_text(self) -> None:
        assert api().handle(ROUTE_VALIDATE_SCRIPT, {}).status == STATUS_BAD_REQUEST


class TestSnapshotRoutes:
    def test_round_trip(self) -> None:
        client = api()
        client.handle(
            ROUTE_MACRO_SAVE, {"macro": {"name": "m", "summary": "M", "steps": ["note.list"]}}
        )
        client.handle(ROUTE_DISPATCH, {"argv": "note.create X", "dry_run": False})
        snapshot = ok(client.handle(ROUTE_SNAPSHOT))
        other = api()
        restored = ok(other.handle(ROUTE_RESTORE, {"snapshot": snapshot}))
        assert restored["restored"] == 1
        assert ok(other.handle(ROUTE_CONTEXT)) == ok(client.handle(ROUTE_CONTEXT))

    def test_restore_requires_snapshot(self) -> None:
        assert api().handle(ROUTE_RESTORE, {}).status == STATUS_BAD_REQUEST

    def test_restore_tampered(self) -> None:
        snapshot = ok(api().handle(ROUTE_SNAPSHOT))
        snapshot["version"] = "0.0"
        assert api().handle(ROUTE_RESTORE, {"snapshot": snapshot}).status == STATUS_CONFLICT
