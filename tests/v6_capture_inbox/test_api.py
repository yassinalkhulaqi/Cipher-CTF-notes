"""Tests for the capture inbox API facade."""

from __future__ import annotations

from collections.abc import Mapping

import pytest

from redscribe.v6.capture_inbox.api import (
    ROUTE_CAPTURE,
    ROUTE_HEALTH,
    ROUTE_ITEMS_LIST,
    STATUS_BAD_REQUEST,
    STATUS_CONFLICT,
    STATUS_CREATED,
    STATUS_NOT_FOUND,
    STATUS_OK,
    ApiReply,
    CaptureInboxApi,
    api_error_from_report,
)
from redscribe.v6.capture_inbox.service import create_service
from redscribe.v6.capture_inbox.types import ValidationIssue
from redscribe.v6.capture_inbox.validation import ValidationReport

SHA256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


@pytest.fixture
def api() -> CaptureInboxApi:
    return CaptureInboxApi(create_service())


def data(reply: ApiReply) -> Mapping[str, object]:
    payload = reply.data()
    assert isinstance(payload, Mapping)
    return payload


class TestRouting:
    def test_routes_and_describe(self, api: CaptureInboxApi) -> None:
        routes = api.routes()
        assert routes == tuple(sorted(routes))
        assert ROUTE_CAPTURE in routes
        assert ROUTE_HEALTH in routes
        assert len(routes) == 20
        manifest = api.describe()
        assert manifest["version"] == "6.0"
        entries = manifest["routes"]
        assert isinstance(entries, list)
        assert all(entry["summary"] for entry in entries)

    def test_unknown_route(self, api: CaptureInboxApi) -> None:
        reply = api.handle("does.not.exist")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "unknown_route"
        assert reply.request_id == "req-000001"

    def test_invalid_payload(self, api: CaptureInboxApi) -> None:
        assert api.handle("capture", ["x"]).status == STATUS_BAD_REQUEST  # type: ignore[arg-type]
        reply = api.handle("capture", {})
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"

    def test_request_ids_are_monotonic(self, api: CaptureInboxApi) -> None:
        assert api.next_request_id() == "req-000001"
        assert api.next_request_id() == "req-000002"
        assert api.next_request_id() == "req-000003"

    def test_explicit_request_id_advances_counter(self, api: CaptureInboxApi) -> None:
        api.handle("health", request_id="req-000010")
        assert api.next_request_id() == "req-000011"

    def test_reply_helpers(self) -> None:
        reply = ApiReply(
            status=200, body={"data": {"x": 1}, "meta": {"request_id": "r", "etag": "e"}}
        )
        assert reply.ok is True
        assert reply.data() == {"x": 1}
        assert reply.request_id == "r"
        assert reply.etag == "e"
        error = ApiReply(status=400, body={"error": {"code": "x"}})
        assert error.ok is False
        assert error.data() is None
        assert error.error() == {"code": "x"}
        with pytest.raises(ValueError):
            ApiReply(status=999)
        with pytest.raises(ValueError):
            ApiReply(status=200, body=["x"])  # type: ignore[arg-type]


class TestCaptureRoutes:
    def test_capture_envelope(self, api: CaptureInboxApi) -> None:
        reply = api.capture("https://example.com")
        assert reply.status == STATUS_CREATED
        payload = data(reply)
        assert payload["stored"] == 1
        meta = reply.body["meta"]
        assert isinstance(meta, Mapping)
        assert meta["request_id"] == "req-000001"
        assert str(meta["etag"]).startswith('W/"')
        assert meta["version"] == "6.0"

    def test_capture_with_tags(self, api: CaptureInboxApi) -> None:
        reply = api.capture("hello", source="clipboard", tags=("web",))
        assert reply.status == STATUS_CREATED
        assert api.handle("capture", {"text": "x", "tags": "web"}).status == STATUS_BAD_REQUEST

    def test_capture_invalid_text(self, api: CaptureInboxApi) -> None:
        reply = api.capture("   ")
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"

    def test_capture_batch(self, api: CaptureInboxApi) -> None:
        reply = api.handle("capture.batch", {"texts": ["one", "two"]})
        assert reply.status == STATUS_CREATED
        assert len(reply.data()) == 2
        assert api.handle("capture.batch", {"texts": "one"}).status == STATUS_BAD_REQUEST

    def test_classify_and_preview(self, api: CaptureInboxApi) -> None:
        classified = api.classify("flag{hi}")
        assert classified.status == STATUS_OK
        assert data(classified)["kind"] == "flag"
        preview = api.preview("https://x\nnote")
        assert preview.status == STATUS_OK
        assert len(preview.data()) == 2
        assert api.classify("   ").status == STATUS_OK


class TestItemRoutes:
    def test_list_items_meta(self, api: CaptureInboxApi) -> None:
        api.capture("https://example.com")
        api.capture("hello")
        reply = api.list_items(per_page=1)
        assert reply.status == STATUS_OK
        meta = reply.body["meta"]
        assert isinstance(meta, Mapping)
        assert meta["total"] == 2
        assert meta["per_page"] == 1
        assert len(reply.data()) == 1
        assert api.handle(ROUTE_ITEMS_LIST, {"page": 0}).status == STATUS_BAD_REQUEST
        assert api.list_items(kind="note").status == STATUS_OK

    def test_get_item(self, api: CaptureInboxApi) -> None:
        api.capture("hello")
        reply = api.get_item("cap-000001")
        assert reply.status == STATUS_OK
        assert data(reply)["id"] == "cap-000001"
        missing = api.get_item("cap-000042")
        assert missing.status == STATUS_NOT_FOUND
        assert missing.error()["code"] == "not_found"

    def test_triage(self, api: CaptureInboxApi) -> None:
        api.capture("hello")
        refused = api.triage("cap-000001", "convert")
        assert refused.status == STATUS_OK
        assert data(refused)["ok"] is False
        assert data(refused)["code"] == "invalid_transition"
        accepted = api.triage("cap-000001", "accept")
        assert accepted.status == STATUS_OK
        assert data(accepted)["to_state"] == "accepted"
        assert api.triage("cap-000042", "accept").status == STATUS_NOT_FOUND
        assert api.triage("cap-000001", "archive").status == STATUS_BAD_REQUEST

    def test_batch(self, api: CaptureInboxApi) -> None:
        api.capture("one")
        api.capture("two")
        reply = api.batch(("cap-000001", "cap-000002"), "accept")
        assert reply.status == STATUS_OK
        assert data(reply)["applied"] == 2
        empty = api.handle("items.batch", {"ids": [], "action": "accept"})
        assert empty.status == STATUS_OK
        assert data(empty)["issues"]
        assert (
            api.handle("items.batch", {"ids": "x", "action": "accept"}).status == STATUS_BAD_REQUEST
        )

    def test_convert_and_expand(self, api: CaptureInboxApi) -> None:
        api.capture(SHA256)
        preview = api.expand("cap-000001")
        assert data(preview)["ok"] is True
        api.triage("cap-000001", "accept")
        converted = api.convert("cap-000001", template_id="hash.note")
        assert converted.status == STATUS_OK
        draft = data(converted)["draft"]
        assert isinstance(draft, Mapping)
        assert draft["template_id"] == "hash.note"
        assert api.convert("cap-000042").status == STATUS_NOT_FOUND


class TestTemplateAndAuditRoutes:
    def test_templates(self, api: CaptureInboxApi) -> None:
        listing = api.list_templates()
        assert listing.status == STATUS_OK
        assert data(listing)["count"] == 7
        custom = {
            "id": "custom.note",
            "name": "Custom",
            "title": "{preview}",
            "tags": ["capture"],
            "sections": [{"label": "Text", "field": "text"}],
        }
        registered = api.register_template(custom)
        assert registered.status == STATUS_OK
        assert data(registered)["id"] == "custom.note"
        conflict = api.register_template(custom)
        assert conflict.status == STATUS_CONFLICT
        assert conflict.error()["code"] == "conflict"
        assert api.register_template({**custom, "id": "Bad Id"}).status == STATUS_BAD_REQUEST
        assert api.handle("templates.register", {"template": "x"}).status == STATUS_BAD_REQUEST

    def test_duplicates(self, api: CaptureInboxApi) -> None:
        api.capture("hello")
        api.capture("hello")
        reply = api.duplicates()
        assert reply.status == STATUS_OK
        payload = data(reply)
        assert len(payload["duplicates"]) == 1  # type: ignore[arg-type]
        assert payload["counts"] == {"cap-000001": 1}

    def test_audit(self, api: CaptureInboxApi) -> None:
        api.capture("hello")
        reply = api.audit(limit=1)
        assert reply.status == STATUS_OK
        meta = reply.body["meta"]
        assert isinstance(meta, Mapping)
        assert meta["total"] == 1
        assert len(reply.data()) == 1
        assert api.handle("audit.list", {"since": -1}).status == STATUS_BAD_REQUEST

    def test_stats(self, api: CaptureInboxApi) -> None:
        api.capture("hello")
        reply = api.stats()
        assert reply.status == STATUS_OK
        assert data(reply)["total"] == 1

    def test_validate_and_health(self, api: CaptureInboxApi) -> None:
        api.capture("hello")
        validated = api.validate()
        assert data(validated)["ok"] is True
        health = api.health()
        assert data(health)["status"] == "ok"
        assert data(health)["templates"] == 7

    def test_snapshot_restore(self, api: CaptureInboxApi) -> None:
        api.capture("hello")
        snapshot = api.snapshot()
        assert snapshot.status == STATUS_OK
        payload = data(snapshot)
        assert "store" in payload
        restored = api.restore(payload)
        assert restored.status == STATUS_OK
        assert data(restored)["restored"] is True
        assert api.handle("restore", {"snapshot": "x"}).status == STATUS_BAD_REQUEST

    def test_transitions(self, api: CaptureInboxApi) -> None:
        reply = api.transitions()
        assert reply.status == STATUS_OK
        payload = data(reply)
        assert payload["terminal"] == ["converted"]
        assert len(payload["transitions"]) == 10  # type: ignore[arg-type]
        assert payload["states"] == ["new", "accepted", "converted", "rejected", "snoozed"]
        assert payload["actions"] == ["accept", "reject", "snooze", "wake", "convert", "reopen"]


class TestErrorHelpers:
    def test_api_error_from_report(self, api: CaptureInboxApi) -> None:
        report = ValidationReport.of(
            [ValidationIssue("invalid_tag", "Bad tag", "tags[0]"), ValidationIssue("x", "y")]
        )
        reply = api_error_from_report(api, report)
        assert reply.status == STATUS_BAD_REQUEST
        error = reply.error()
        assert error["code"] == "invalid_tag"
        assert error["message"] == "Bad tag"
        details = error["details"]
        assert isinstance(details, Mapping)
        assert len(details["issues"]) == 2

    def test_error_reply_details(self, api: CaptureInboxApi) -> None:
        reply = api.error_reply(
            code="integrity_error",
            message="broken",
            status=STATUS_CONFLICT,
            details={"path": "x"},
        )
        assert reply.status == STATUS_CONFLICT
        assert reply.error()["details"] == {"path": "x"}
        assert reply.request_id == "req-000001"

    def test_success_is_deterministic(self, api: CaptureInboxApi) -> None:
        first = api.success({"b": 2, "a": 1})
        second = api.success({"a": 1, "b": 2})
        assert first.etag == second.etag
        different = api.success({"a": 2, "b": 2})
        assert different.etag != first.etag
