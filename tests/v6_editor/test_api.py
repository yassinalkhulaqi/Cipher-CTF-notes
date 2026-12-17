"""Tests for the editor API envelope facade."""

from __future__ import annotations

import pytest

from redscribe.v6.editor.api import (
    ROUTE_APPLY,
    ROUTE_AUTOSAVE,
    ROUTE_DIFF,
    ROUTE_HEALTH,
    ROUTE_HISTORY,
    ROUTE_PARSE,
    ROUTE_REDO,
    ROUTE_RENDER,
    ROUTE_RESTORE,
    ROUTE_SLASH,
    ROUTE_SNAPSHOTS,
    ROUTE_STATE,
    ROUTE_UNDO,
    ROUTE_VALIDATE,
    STATUS_BAD_REQUEST,
    STATUS_CONFLICT,
    STATUS_CREATED,
    STATUS_NOT_FOUND,
    STATUS_OK,
    STATUS_UNPROCESSABLE,
    ApiReply,
    EditorApi,
    PayloadError,
    optional_int,
    optional_mapping,
    optional_text,
    require_int,
    require_mapping_field,
    require_text,
)
from redscribe.v6.editor.service import EditorService
from redscribe.v6.editor.types import Block, BlockDocument


def api() -> EditorApi:
    return EditorApi(
        EditorService(
            BlockDocument.of(
                [
                    Block.paragraph("b1", "hello"),
                    Block.paragraph("b2", "world"),
                ]
            )
        )
    )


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
        reply = ApiReply(404, {"error": {"code": "x", "message": "y"}})
        assert not reply.ok
        assert reply.error()["code"] == "x"
        assert reply.as_dict() == {"status": 404, "body": reply.body}


class TestPayloadHelpers:
    def test_require_text(self) -> None:
        assert require_text({"a": "x"}, "a") == "x"
        with pytest.raises(PayloadError, match="must be a string"):
            require_text({"a": 1}, "a")
        with pytest.raises(PayloadError, match="cannot be blank"):
            require_text({"a": " "}, "a")
        assert require_text({"a": ""}, "a", allow_empty=True) == ""

    def test_optional_text(self) -> None:
        assert optional_text({}, "a") == ""
        assert optional_text({"a": "x"}, "a") == "x"
        with pytest.raises(PayloadError):
            optional_text({"a": 1}, "a")

    def test_require_int(self) -> None:
        assert require_int({"a": 3}, "a") == 3
        with pytest.raises(PayloadError, match="integer"):
            require_int({"a": "3"}, "a")
        with pytest.raises(PayloadError, match="integer"):
            require_int({"a": True}, "a")

    def test_optional_int(self) -> None:
        assert optional_int({}, "a", 5) == 5
        assert optional_int({"a": 2}, "a", 5) == 2
        with pytest.raises(PayloadError):
            optional_int({"a": "2"}, "a", 5)

    def test_optional_mapping(self) -> None:
        assert optional_mapping({}, "a") is None
        assert optional_mapping({"a": {"b": 1}}, "a") == {"b": 1}
        with pytest.raises(PayloadError):
            optional_mapping({"a": []}, "a")

    def test_require_mapping_field(self) -> None:
        assert require_mapping_field({"a": {"b": 1}}, "a") == {"b": 1}
        with pytest.raises(PayloadError):
            require_mapping_field({"a": 1}, "a")


class TestRouting:
    def test_routes_are_sorted(self) -> None:
        routes = api().routes()
        assert routes == tuple(sorted(routes))
        assert ROUTE_STATE in routes
        assert len(routes) == 14

    def test_describe(self) -> None:
        manifest = api().describe()
        assert manifest["version"] == "6.0"
        entries = manifest["routes"]
        assert isinstance(entries, list)
        assert all(entry["summary"] for entry in entries)

    def test_request_ids_are_monotonic(self) -> None:
        router = api()
        first = router.handle(ROUTE_STATE)
        second = router.handle(ROUTE_STATE)
        assert first.request_id == "req-000001"
        assert second.request_id == "req-000002"

    def test_explicit_request_id(self) -> None:
        router = api()
        reply = router.handle(ROUTE_STATE, request_id="req-000010")
        assert reply.request_id == "req-000010"
        assert router.handle(ROUTE_STATE).request_id == "req-000011"

    def test_unknown_route(self) -> None:
        reply = api().handle("editor.nope")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "unknown_route"

    def test_invalid_payload(self) -> None:
        reply = api().handle(ROUTE_STATE, payload=["bad"])
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"

    def test_state_envelope(self) -> None:
        reply = api().handle(ROUTE_STATE)
        assert reply.status == STATUS_OK
        data = reply.data()
        assert data["revision"] == 0
        assert len(data["document"]["blocks"]) == 2
        assert reply.etag
        assert reply.body["meta"]["version"] == "6.0"

    def test_etag_is_stable(self) -> None:
        router = api()
        first = router.handle(ROUTE_STATE)
        second = router.handle(ROUTE_STATE)
        assert first.etag == second.etag


class TestApplyRoutes:
    def test_apply(self) -> None:
        router = api()
        reply = router.handle(
            ROUTE_APPLY,
            {"operation": {"kind": "delete", "block_id": "b1"}, "label": "remove"},
        )
        assert reply.status == STATUS_OK
        assert reply.data()["changed"] is True
        assert reply.data()["label"] == "remove"

    def test_apply_invalid_operation_body(self) -> None:
        reply = api().handle(ROUTE_APPLY, {"operation": {"kind": "explode"}})
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"

    def test_apply_structurally_invalid_operation(self) -> None:
        reply = api().handle(ROUTE_APPLY, {"operation": {"kind": "delete"}})
        assert reply.status == STATUS_UNPROCESSABLE
        assert reply.error()["code"] == "invalid_operation"

    def test_apply_operation_failure(self) -> None:
        reply = api().handle(
            ROUTE_APPLY,
            {"operation": {"kind": "delete", "block_id": "zz"}},
        )
        assert reply.status == STATUS_UNPROCESSABLE
        assert reply.error()["code"] == "invalid_operation"
        assert reply.error()["details"]["issues"]

    def test_apply_missing_operation(self) -> None:
        reply = api().handle(ROUTE_APPLY, {})
        assert reply.status == STATUS_BAD_REQUEST

    def test_undo_redo(self) -> None:
        router = api()
        conflict = router.handle(ROUTE_UNDO)
        assert conflict.status == STATUS_CONFLICT
        assert conflict.error()["code"] == "empty_history"
        router.handle(ROUTE_APPLY, {"operation": {"kind": "delete", "block_id": "b1"}})
        undone = router.handle(ROUTE_UNDO)
        assert undone.status == STATUS_OK
        assert undone.data()["revision"] == 0
        redone = router.handle(ROUTE_REDO)
        assert redone.status == STATUS_OK
        assert router.handle(ROUTE_REDO).status == STATUS_CONFLICT

    def test_history(self) -> None:
        router = api()
        router.handle(ROUTE_APPLY, {"operation": {"kind": "delete", "block_id": "b1"}})
        router.handle(ROUTE_UNDO)
        data = router.handle(ROUTE_HISTORY).data()
        assert data["can_undo"] is False
        assert data["can_redo"] is True
        assert data["redo"] == ["delete"]


class TestDocumentRoutes:
    def test_parse(self) -> None:
        reply = api().handle(ROUTE_PARSE, {"markdown": "# Title\n\nbody", "title": "T"})
        assert reply.status == STATUS_OK
        assert reply.data()["title"] == "T"
        assert reply.data()["blocks"][0]["kind"] == "heading"

    def test_parse_requires_markdown(self) -> None:
        reply = api().handle(ROUTE_PARSE, {})
        assert reply.status == STATUS_BAD_REQUEST

    def test_parse_allows_empty_markdown(self) -> None:
        reply = api().handle(ROUTE_PARSE, {"markdown": ""})
        assert reply.status == STATUS_OK
        assert reply.data()["blocks"] == []

    def test_render_working_document(self) -> None:
        reply = api().handle(ROUTE_RENDER)
        assert reply.data()["markdown"] == "hello\n\nworld"
        assert len(reply.data()["checksum"]) == 64

    def test_render_explicit_document(self) -> None:
        document = BlockDocument.of([Block.heading("b1", "T", 2)])
        reply = api().handle(ROUTE_RENDER, {"document": document.as_dict()})
        assert reply.data()["markdown"] == "## T"

    def test_restore(self) -> None:
        router = api()
        router.handle(ROUTE_AUTOSAVE)
        router.handle(ROUTE_APPLY, {"operation": {"kind": "delete", "block_id": "b1"}})
        reply = router.handle(ROUTE_RESTORE, {"revision": 1})
        assert reply.status == STATUS_OK
        assert len(reply.data()["document"]["blocks"]) == 2

    def test_restore_unknown_revision(self) -> None:
        reply = api().handle(ROUTE_RESTORE, {"revision": 9})
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "unknown_revision"

    def test_restore_requires_int(self) -> None:
        reply = api().handle(ROUTE_RESTORE, {"revision": "1"})
        assert reply.status == STATUS_BAD_REQUEST


class TestSnapshotRoutes:
    def test_autosave_created_then_ok(self) -> None:
        router = api()
        first = router.handle(ROUTE_AUTOSAVE, {"label": "one"})
        assert first.status == STATUS_CREATED
        assert first.data()["changed"] is True
        second = router.handle(ROUTE_AUTOSAVE)
        assert second.status == STATUS_OK
        assert second.data()["changed"] is False

    def test_snapshots_listing(self) -> None:
        router = api()
        router.handle(ROUTE_AUTOSAVE, {"label": "one"})
        router.handle(ROUTE_APPLY, {"operation": {"kind": "delete", "block_id": "b1"}})
        router.handle(ROUTE_AUTOSAVE)
        entries = router.handle(ROUTE_SNAPSHOTS).data()
        assert [entry["revision"] for entry in entries] == [1, 2]
        assert entries[0]["label"] == "one"
        assert entries[0]["blocks"] == 2


class TestDiffRoutes:
    def test_diff_since(self) -> None:
        router = api()
        router.handle(ROUTE_AUTOSAVE)
        router.handle(ROUTE_APPLY, {"operation": {"kind": "delete", "block_id": "b1"}})
        reply = router.handle(ROUTE_DIFF, {"since": 1})
        assert reply.data()["counts"]["removed"] == 1

    def test_diff_between(self) -> None:
        router = api()
        router.handle(ROUTE_AUTOSAVE)
        router.handle(ROUTE_APPLY, {"operation": {"kind": "delete", "block_id": "b1"}})
        router.handle(ROUTE_AUTOSAVE)
        reply = router.handle(ROUTE_DIFF, {"before": 1, "after": 2})
        assert reply.data()["counts"]["removed"] == 1

    def test_diff_last(self) -> None:
        reply = api().handle(ROUTE_DIFF)
        assert reply.data()["changes"] == []

    def test_diff_since_requires_int(self) -> None:
        reply = api().handle(ROUTE_DIFF, {"since": "1"})
        assert reply.status == STATUS_BAD_REQUEST

    def test_diff_between_requires_both(self) -> None:
        reply = api().handle(ROUTE_DIFF, {"before": 1})
        assert reply.status == STATUS_BAD_REQUEST


class TestSlashRoutes:
    def test_search(self) -> None:
        reply = api().handle(ROUTE_SLASH, {"prefix": "/head"})
        data = reply.data()
        assert data["prefix"] == "/head"
        assert data["matches"][0]["command"]["id"].startswith("heading")
        assert "basic" in data["categories"]

    def test_search_category_and_limit(self) -> None:
        reply = api().handle(ROUTE_SLASH, {"category": "lists", "limit": 2})
        matches = reply.data()["matches"]
        assert len(matches) == 2
        assert all(match["command"]["category"] == "lists" for match in matches)

    def test_invalid_category(self) -> None:
        reply = api().handle(ROUTE_SLASH, {"category": 3})
        assert reply.status == STATUS_BAD_REQUEST


class TestDiagnosticRoutes:
    def test_validate(self) -> None:
        data = api().handle(ROUTE_VALIDATE).data()
        assert data["ok"] is True
        assert data["count"] == 0

    def test_health(self) -> None:
        data = api().handle(ROUTE_HEALTH).data()
        assert data["blocks"] == 2
        assert data["valid"] is True
        assert data["slash_commands"] > 0

    def test_error_envelope_has_meta(self) -> None:
        reply = api().handle("editor.nope")
        meta = reply.body["meta"]
        assert meta["request_id"] == "req-000001"
        assert meta["version"] == "6.0"
