"""Tests for the accessibility API envelope facade."""

from __future__ import annotations

import pytest

from redscribe.v6.a11y.api import (
    ROUTE_AUDIT,
    ROUTE_CATALOG_PUT,
    ROUTE_CONTRAST,
    ROUTE_HEALTH,
    ROUTE_PALETTE,
    ROUTE_READING_MODES,
    ROUTE_RULES,
    STATUS_BAD_REQUEST,
    STATUS_CREATED,
    STATUS_NOT_FOUND,
    STATUS_OK,
    A11yApi,
    A11yReply,
    api_error_from_report,
    default_api,
)
from redscribe.v6.a11y.service import A11yService
from redscribe.v6.foundation.validation import ValidationReport


@pytest.fixture
def api() -> A11yApi:
    return A11yApi(A11yService())


class TestRouting:
    def test_manifest(self, api: A11yApi) -> None:
        routes = api.routes()
        assert len(routes) == 20
        assert routes == tuple(sorted(routes))
        assert ROUTE_HEALTH in routes
        described = api.describe()
        entries = described["routes"]
        assert isinstance(entries, list)
        assert entries[0]["name"] == routes[0]
        assert all(entry["summary"] for entry in entries)

    def test_unknown_route(self, api: A11yApi) -> None:
        reply = api.handle("a11y.nope")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "unknown_route"
        assert not reply.ok
        assert reply.data() is None

    def test_non_mapping_payload(self, api: A11yApi) -> None:
        reply = api.handle(ROUTE_HEALTH, ["nope"])
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"

    def test_request_ids_are_monotonic(self) -> None:
        api = A11yApi(A11yService())
        first = api.health()
        second = api.health()
        assert first.request_id == "a11y-000001"
        assert second.request_id == "a11y-000002"
        explicit = api.handle(ROUTE_HEALTH, request_id="a11y-000042")
        assert explicit.request_id == "a11y-000042"
        assert api.health().request_id == "a11y-000043"

    def test_envelope_shape(self, api: A11yApi) -> None:
        reply = api.health()
        assert reply.status == STATUS_OK
        assert reply.ok
        assert reply.etag.startswith('W/"')
        assert set(reply.body) == {"data", "meta"}
        meta = reply.body["meta"]
        assert isinstance(meta, dict)
        assert meta["version"] == "6.0"
        assert reply.error() == {}

    def test_reply_validation(self) -> None:
        with pytest.raises(ValueError):
            A11yReply(status=999)
        with pytest.raises(ValueError):
            A11yReply(status=200, body=[])  # type: ignore[arg-type]


class TestRoutes:
    def test_health(self, api: A11yApi) -> None:
        reply = api.health()
        data = reply.data()
        assert isinstance(data, dict)
        assert data["status"] == "degraded"
        assert data["counts"]["locales"] == 2

    def test_rules(self, api: A11yApi) -> None:
        reply = api.handle(ROUTE_RULES)
        data = reply.data()
        assert isinstance(data, dict)
        assert len(data["rules"]) == 17

    def test_audit_current(self, api: A11yApi) -> None:
        reply = api.audit()
        data = reply.data()
        assert isinstance(data, dict)
        assert data["passed"] is False
        assert data["issues"]

    def test_audit_payload(self, api: A11yApi) -> None:
        reply = api.audit(
            {
                "id": "root",
                "role": "main",
                "children": [{"id": "b", "role": "button"}],
            }
        )
        data = reply.data()
        assert isinstance(data, dict)
        assert data["issues"][0]["rule"] == "a11y.name.missing"

    def test_audit_invalid_tree(self, api: A11yApi) -> None:
        reply = api.handle(ROUTE_AUDIT, {"tree": {"role": "main"}})
        assert reply.status == STATUS_BAD_REQUEST
        error = reply.error()
        assert error["code"] == "invalid_tree"
        details = error["details"]
        assert details["issues"]

    def test_contrast(self, api: A11yApi) -> None:
        reply = api.contrast("#000000", "#ffffff")
        data = reply.data()
        assert isinstance(data, dict)
        assert data["ratio"] == pytest.approx(21.0)
        assert data["passes"] is True
        assert data["level"] == "AAA"
        bad = api.contrast("nope", "#ffffff")
        assert bad.status == STATUS_BAD_REQUEST
        assert bad.error()["code"] == "invalid_request"

    def test_palette(self, api: A11yApi) -> None:
        reply = api.handle(
            ROUTE_PALETTE,
            {"palette": {"ink": "#000000", "paper": "#ffffff", "gray": "#999999"}},
        )
        data = reply.data()
        assert isinstance(data, dict)
        assert len(data["samples"]) == 3
        assert "pairs pass AA" in data["summary"]
        assert len(data["matrix"]) == 3
        with_pairs = api.handle(
            ROUTE_PALETTE,
            {
                "palette": {"ink": "#000000", "paper": "#ffffff"},
                "pairs": [["body", "#000000", "#ffffff"]],
            },
        )
        assert isinstance(with_pairs.data(), dict)
        assert with_pairs.data()["samples"][0]["label"] == "body"
        invalid = api.handle(ROUTE_PALETTE, {"palette": {"only": "#000000"}})
        assert invalid.status == STATUS_BAD_REQUEST

    def test_locales(self, api: A11yApi) -> None:
        reply = api.handle("a11y.locales")
        data = reply.data()
        assert isinstance(data, dict)
        assert data["active"] == "en"
        assert [entry["locale"] for entry in data["locales"]] == ["ar", "en"]
        assert data["locales"][0]["direction"] == "rtl"

    def test_translate(self, api: A11yApi) -> None:
        reply = api.translate("audit.issues", count=2)
        data = reply.data()
        assert isinstance(data, dict)
        assert data["text"] == "2 issues"
        assert data["key_used"] == "audit.issues.other"
        unknown = api.translate("app.title", locale="zz")
        assert unknown.status == STATUS_NOT_FOUND
        assert unknown.error()["code"] == "unknown_locale"
        missing = api.translate("nothing.here")
        assert missing.status == STATUS_OK
        assert missing.data()["found"] is False

    def test_locale_switch(self, api: A11yApi) -> None:
        reply = api.switch_locale("ar")
        data = reply.data()
        assert isinstance(data, dict)
        assert data["settings"]["locale"] == "ar"
        assert data["direction"] == "rtl"
        assert api.switch_locale("zz").status == STATUS_NOT_FOUND

    def test_catalog_put(self, api: A11yApi) -> None:
        reply = api.handle(
            ROUTE_CATALOG_PUT,
            {"locale": "de", "messages": {"hello": "Hallo"}, "label": "Deutsch"},
        )
        assert reply.status == STATUS_CREATED
        data = reply.data()
        assert isinstance(data, dict)
        assert data["locale"] == "de"
        assert api.translate("hello", locale="de").data()["text"] == "Hallo"
        invalid = api.handle(ROUTE_CATALOG_PUT, {"messages": {}})
        assert invalid.status == STATUS_BAD_REQUEST
        assert invalid.error()["code"] == "invalid_catalog"

    def test_reading(self, api: A11yApi) -> None:
        listing = api.handle(ROUTE_READING_MODES)
        data = listing.data()
        assert isinstance(data, dict)
        assert data["active"] == "standard"
        assert len(data["modes"]) == 3
        switched = api.set_reading_mode("dyslexia")
        assert switched.data()["settings"]["reading_mode"] == "dyslexia"
        assert switched.data()["tokens"]["font_size"] == pytest.approx(17.0)
        assert api.set_reading_mode("comic").status == STATUS_BAD_REQUEST

    def test_motion(self, api: A11yApi) -> None:
        resolved = api.resolve_motion("full", reduced_motion=True)
        data = resolved.data()
        assert data["level"] == "off"
        assert data["duration_ms"] == 0
        subtle = api.resolve_motion("subtle")
        assert subtle.data()["level"] == "subtle"
        assert subtle.data()["scale"] == pytest.approx(0.6)

    def test_shortcuts(self, api: A11yApi) -> None:
        listing = api.shortcuts()
        data = listing.data()
        assert isinstance(data, dict)
        assert len(data["shortcuts"]) == 10
        assert data["conflicts"] == []
        registered = api.register_shortcut(
            {"id": "test.duplicate", "title": "Duplicate", "chord": "ctrl+k"}
        )
        assert registered.status == STATUS_OK
        payload = registered.data()
        assert payload["shortcut"]["id"] == "test.duplicate"
        kinds = [entry["kind"] for entry in payload["conflicts"]]
        assert "duplicate" in kinds
        conflicts = api.conflicts()
        assert conflicts.data()["conflicts"]
        invalid = api.register_shortcut({"id": "x"})
        assert invalid.status == STATUS_BAD_REQUEST

    def test_settings(self, api: A11yApi) -> None:
        current = api.settings()
        assert current.data()["locale"] == "en"
        patched = api.patch_settings({"high_contrast": True})
        assert patched.data()["high_contrast"] is True
        invalid = api.patch_settings({"mystery": 1})
        assert invalid.status == STATUS_BAD_REQUEST
        assert invalid.error()["code"] == "invalid_settings"

    def test_snapshot(self, api: A11yApi) -> None:
        reply = api.snapshot()
        data = reply.data()
        assert isinstance(data, dict)
        assert data["version"] == "6.0"
        assert "checksum" in data

    def test_validate(self, api: A11yApi) -> None:
        reply = api.validate()
        data = reply.data()
        assert isinstance(data, dict)
        assert data["validation"]["ok"] is False
        assert data["health"]["status"] == "degraded"


class TestHelpers:
    def test_error_from_report(self, api: A11yApi) -> None:
        report = ValidationReport()
        report.error("bad_thing", "Something is wrong", "field.path")
        reply = api_error_from_report(api, report)
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "bad_thing"
        assert reply.error()["details"]["issues"][0]["path"] == "field.path"
        empty = api_error_from_report(api, ValidationReport())
        assert empty.error()["code"] == "validation_failed"

    def test_default_api(self) -> None:
        api = default_api()
        assert isinstance(api.service, A11yService)
        assert api.health().ok

    def test_contrast_route_constant(self, api: A11yApi) -> None:
        reply = api.handle(
            ROUTE_CONTRAST,
            {"foreground": "#000000", "background": "#ffffff", "label": "ink"},
        )
        assert reply.data()["label"] == "ink"
