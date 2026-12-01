"""Tests for the v5 local API envelope."""

from __future__ import annotations

import pytest

from redscribe.v5.kernel.api import (
    API_VERSION,
    ApiError,
    ApiErrorCode,
    ApiReply,
    KernelApi,
    Request,
    error_envelope,
    success_envelope,
)
from redscribe.v5.kernel.service import InterfaceKernel
from redscribe.v5.kernel.types import FocusRegion


def make_api() -> KernelApi:
    return KernelApi(InterfaceKernel())


def test_request_parse_and_validation() -> None:
    request = Request.parse(
        {
            "command": " File.Save ",
            "surface": "palette.root",
            "focus": "command",
            "selection": ["a", "b"],
            "payload": {"key": 7},
        }
    )
    assert request.command == "file.save"
    assert request.surface == "palette.root"
    assert request.focus is FocusRegion.COMMAND
    assert request.selection == ("a", "b")
    assert request.payload == {"key": "7"}


@pytest.mark.parametrize(
    "raw",
    [
        {},
        {"command": " bad..id "},
        {"command": "file.save", "surface": "bad..surface"},
        {"command": "file.save", "focus": "nowhere"},
        {"command": "file.save", "selection": "not-a-list"},
        {"command": "file.save", "payload": []},
    ],
)
def test_request_parse_rejects_invalid_input(raw: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        Request.parse(raw)


def test_envelopes_and_error_decoding() -> None:
    meta = make_api()._meta()
    success = ApiReply(200, success_envelope({"ok": True}, meta))
    assert success.ok
    assert success.error() is None
    assert success.body["meta"]["version"] == API_VERSION
    failure = ApiReply(
        403, error_envelope(ApiError(ApiErrorCode.FORBIDDEN, "denied", ("one", "two")), meta)
    )
    assert not failure.ok
    decoded = failure.error()
    assert decoded is not None
    assert decoded.code is ApiErrorCode.FORBIDDEN
    assert decoded.details == ("one", "two")
    assert "denied" in str(decoded)


def test_error_decoding_handles_malformed_bodies() -> None:
    assert ApiReply(200, {}).error() is None
    decoded = ApiReply(500, {"error": {"code": "mystery", "message": 5}}).error()
    assert decoded is not None
    assert decoded.code is ApiErrorCode.INTERNAL
    assert decoded.message == "5"


def test_handle_invalid_request_returns_400() -> None:
    reply = make_api().handle({"command": ""})
    assert reply.status == 400
    error = reply.error()
    assert error is not None
    assert error.code is ApiErrorCode.INVALID_REQUEST


def test_handle_unknown_and_forbidden_commands() -> None:
    api = make_api()
    unknown = api.handle({"command": "no.such.command"})
    assert unknown.status == 404
    assert unknown.error() is not None
    assert unknown.error().code is ApiErrorCode.UNKNOWN_COMMAND
    api.kernel.set_capabilities(frozenset())
    forbidden = api.handle({"command": "file.save"})
    assert forbidden.status == 403
    assert forbidden.error() is not None
    assert forbidden.error().code is ApiErrorCode.FORBIDDEN


def test_dispatch_success_envelope_and_etag() -> None:
    reply = make_api().handle({"command": "file.save"})
    assert reply.status == 200
    data = reply.body["data"]
    assert isinstance(data, dict)
    assert data["id"] == "file.save"
    assert data["ok"] is True
    assert data["event_count"] == 2
    meta = reply.body["meta"]
    assert isinstance(meta, dict)
    assert meta["request_id"] == "v5-000001"
    assert meta["etag"]


def test_request_ids_are_monotonic() -> None:
    api = make_api()
    api.palette()
    api.snapshot()
    second = api.palette()
    assert second.body["meta"]["request_id"] == "v5-000003"


def test_palette_pagination_and_stable_etag() -> None:
    api = make_api()
    first = api.palette("save", page=1, per_page=2)
    again = api.palette("save", page=1, per_page=2)
    second_page = api.palette("save", page=2, per_page=2)
    assert first.body["meta"]["etag"] == again.body["meta"]["etag"]
    assert first.body["data"] == again.body["data"]
    assert first.body["data"] != second_page.body["data"]
    assert first.body["meta"]["total"] > 2
    assert second_page.body["meta"]["page"] == 2


def test_palette_clamps_page_and_size() -> None:
    reply = make_api().palette("", page=999, per_page=10_000)
    assert reply.body["meta"]["per_page"] == 100
    assert reply.body["meta"]["page"] >= 1


def test_snapshot_preferences_events_and_validate_are_enveloped() -> None:
    api = make_api()
    api.kernel.dispatch("theme.next")
    snapshot = api.snapshot()
    assert snapshot.body["data"]["preferences"]["theme"] == "graphite"
    preferences = api.preferences()
    assert preferences.body["data"]["css_attributes"]["data-v5-theme"] == "graphite"
    events = api.events(limit=5)
    assert len(events.body["data"]) >= 1
    checks = api.validate()
    assert checks.body["data"] == []
    for reply in (snapshot, preferences, events, checks):
        assert reply.ok
        assert reply.body["meta"]["version"] == API_VERSION


def test_event_rows_are_flattened() -> None:
    api = make_api()
    api.kernel.dispatch("file.save")
    events = api.events()
    rows = events.body["data"]
    assert isinstance(rows, list)
    first = rows[0]
    assert isinstance(first, dict)
    assert "sequence" in first
    assert "fields" in first
