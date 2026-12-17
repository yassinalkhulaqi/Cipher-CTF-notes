"""Tests for the theme API envelope facade."""

from __future__ import annotations

import pytest

from redscribe.v6.theme.api import (
    ROUTE_ACTIVATE,
    ROUTE_DENSITY_SET,
    ROUTE_DIFF,
    ROUTE_HEALTH,
    ROUTE_MANIFEST_PUT,
    ROUTE_MOTION_SET,
    ROUTE_REGISTER,
    ROUTE_REVISIONS,
    ROUTE_ROLLBACK,
    STATUS_BAD_REQUEST,
    STATUS_CREATED,
    STATUS_NOT_FOUND,
    STATUS_OK,
    STATUS_UNPROCESSABLE,
    ThemeApi,
    ThemeReply,
    api_error_from_report,
    default_api,
)
from redscribe.v6.theme.service import BUILTIN_DARK_ID, BUILTIN_LIGHT_ID, build_theme
from redscribe.v6.theme.types import ThemeMode
from redscribe.v6.theme.validation import validate_theme_spec


@pytest.fixture
def api() -> ThemeApi:
    return ThemeApi()


class TestRouting:
    def test_manifest(self, api: ThemeApi) -> None:
        routes = api.routes()
        assert len(routes) == 20
        assert routes == tuple(sorted(routes))
        assert ROUTE_HEALTH in routes
        described = api.describe()
        entries = described["routes"]
        assert isinstance(entries, list)
        assert entries[0]["name"] == routes[0]
        assert all(entry["summary"] for entry in entries)

    def test_unknown_route(self, api: ThemeApi) -> None:
        reply = api.handle("theme.nope")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "unknown_route"
        assert not reply.ok
        assert reply.data() is None

    def test_non_mapping_payload(self, api: ThemeApi) -> None:
        reply = api.handle(ROUTE_HEALTH, [1, 2])
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"

    def test_request_ids_are_monotonic(self, api: ThemeApi) -> None:
        first = api.health()
        second = api.health()
        assert first.request_id == "theme-000001"
        assert second.request_id == "theme-000002"
        explicit = api.handle(ROUTE_HEALTH, request_id="theme-000009")
        assert explicit.request_id == "theme-000009"
        following = api.health()
        assert following.request_id == "theme-000010"

    def test_envelope_shape(self, api: ThemeApi) -> None:
        reply = api.health()
        assert reply.status == STATUS_OK
        assert set(reply.body) == {"data", "meta"}
        meta = reply.body["meta"]
        assert isinstance(meta, dict)
        assert meta["version"] == "6.0"
        assert len(reply.etag) == 64
        assert reply.as_dict()["status"] == STATUS_OK

    def test_default_api(self) -> None:
        assert default_api().health().ok

    def test_error_reply(self, api: ThemeApi) -> None:
        reply = api.error_reply(code="oops", message="bad", status=STATUS_BAD_REQUEST)
        assert reply.error()["code"] == "oops"
        assert reply.data() is None
        with pytest.raises(ValueError):
            ThemeReply(status=99)


class TestReadRoutes:
    def test_health(self, api: ThemeApi) -> None:
        data = api.health().data()
        assert isinstance(data, dict)
        assert data["themes"] == 3
        assert data["active"] == BUILTIN_LIGHT_ID

    def test_list(self, api: ThemeApi) -> None:
        data = api.list_themes().data()
        assert isinstance(data, dict)
        assert data["active"] == BUILTIN_LIGHT_ID
        themes = data["themes"]
        assert isinstance(themes, list)
        assert len(themes) == 3

    def test_get(self, api: ThemeApi) -> None:
        reply = api.get(BUILTIN_DARK_ID)
        assert reply.ok
        data = reply.data()
        assert isinstance(data, dict)
        assert data["id"] == BUILTIN_DARK_ID
        assert data["mode"] == "dark"

    def test_get_unknown(self, api: ThemeApi) -> None:
        reply = api.get("nope")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "not_found"

    def test_tokens(self, api: ThemeApi) -> None:
        reply = api.tokens()
        assert reply.ok
        data = reply.data()
        assert isinstance(data, dict)
        assert data["theme"] == BUILTIN_LIGHT_ID
        tokens = data["tokens"]
        assert isinstance(tokens, dict)
        assert tokens["spacing.4"] == "16px"

    def test_palette(self, api: ThemeApi) -> None:
        reply = api.palette(BUILTIN_DARK_ID)
        assert reply.ok
        data = reply.data()
        assert isinstance(data, dict)
        palette = data["palette"]
        assert isinstance(palette, dict)
        assert palette["mode"] == "dark"
        contrast = data["contrast"]
        assert isinstance(contrast, dict)
        assert contrast["passed"] is True

    def test_contrast(self, api: ThemeApi) -> None:
        reply = api.contrast()
        assert reply.ok
        data = reply.data()
        assert isinstance(data, dict)
        assert data["passed"] is True

    def test_css(self, api: ThemeApi) -> None:
        reply = api.css()
        assert reply.ok
        data = reply.data()
        assert isinstance(data, dict)
        assert data["selector"] == ":root"
        text = data["css"]
        assert isinstance(text, str)
        assert "--rs-color-background:" in text
        dark = api.css(BUILTIN_DARK_ID, "#app")
        assert "#app {" in dark.data()["css"]  # type: ignore[index]

    def test_manifest(self, api: ThemeApi) -> None:
        reply = api.manifest()
        assert reply.ok
        data = reply.data()
        assert isinstance(data, dict)
        manifest = data["manifest"]
        assert isinstance(manifest, dict)
        assert manifest["schema"] == "redscribe.theme/1"
        assert len(str(manifest["checksum"])) == 64

    def test_snapshot(self, api: ThemeApi) -> None:
        data = api.snapshot().data()
        assert isinstance(data, dict)
        assert data["version"] == "6.0"
        store = data["store"]
        assert isinstance(store, dict)
        assert len(store["themes"]) == 3  # type: ignore[arg-type]

    def test_validate(self, api: ThemeApi) -> None:
        data = api.validate().data()
        assert isinstance(data, dict)
        assert data["ok"] is True
        assert data["issues"] == []


class TestWriteRoutes:
    def test_derive(self, api: ThemeApi) -> None:
        reply = api.derive("#aa00ff", "dark", "Brand")
        assert reply.status == STATUS_OK
        data = reply.data()
        assert isinstance(data, dict)
        assert data["id"] == "theme-dark-aa00ff"
        assert api.get("theme-dark-aa00ff").ok

    def test_derive_invalid(self, api: ThemeApi) -> None:
        reply = api.derive("nope")
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_seed"
        assert api.derive("").error()["code"] == "invalid_request"

    def test_register(self, api: ThemeApi) -> None:
        theme = build_theme("theme-custom-aa00ff", "Custom", "#aa00ff", ThemeMode.DARK)
        reply = api.register(theme.as_dict())
        assert reply.status == STATUS_CREATED
        data = reply.data()
        assert isinstance(data, dict)
        assert data["revision"] == 1

    def test_register_invalid(self, api: ThemeApi) -> None:
        assert api.register({}).status == STATUS_UNPROCESSABLE
        reply = api.handle(ROUTE_REGISTER, {"theme": "nope"})
        assert reply.status == STATUS_UNPROCESSABLE
        trimmed = build_theme("theme-custom-aa00ff", "Custom", "#aa00ff", ThemeMode.DARK)
        payload = trimmed.as_dict()
        tokens = dict(payload["tokens"])  # type: ignore[arg-type]
        del tokens["color.focus"]
        payload["tokens"] = tokens
        assert api.register(payload).status == STATUS_UNPROCESSABLE

    def test_manifest_put(self, api: ThemeApi) -> None:
        manifest = api.manifest(BUILTIN_DARK_ID).data()
        assert isinstance(manifest, dict)
        reply = api.import_manifest(manifest["manifest"])
        assert reply.status == STATUS_CREATED
        assert api.import_manifest(api.manifest().data()["manifest"]).ok  # type: ignore[index]
        assert api.import_manifest("{").status == STATUS_UNPROCESSABLE
        assert api.import_manifest(42).status == STATUS_UNPROCESSABLE
        assert api.handle(ROUTE_MANIFEST_PUT, {}).status == STATUS_UNPROCESSABLE

    def test_activate(self, api: ThemeApi) -> None:
        reply = api.activate(BUILTIN_DARK_ID)
        assert reply.ok
        data = reply.data()
        assert isinstance(data, dict)
        assert data["mode"] == "dark"
        assert api.activate("nope").status == STATUS_NOT_FOUND
        assert api.handle(ROUTE_ACTIVATE, {}).error()["code"] == "invalid_request"

    def test_density(self, api: ThemeApi) -> None:
        reply = api.set_density("compact")
        assert reply.ok
        data = reply.data()
        assert isinstance(data, dict)
        profile = data["profile"]
        assert isinstance(profile, dict)
        assert profile["row_height"] == 28
        assert api.set_density("tiny").status == STATUS_BAD_REQUEST
        assert api.handle(ROUTE_DENSITY_SET, {}).error()["code"] == "invalid_request"

    def test_motion(self, api: ThemeApi) -> None:
        resolved = api.resolve_motion()
        assert resolved.ok
        data = resolved.data()
        assert isinstance(data, dict)
        assert data["policy"] == "full"
        subtle = api.resolve_motion("subtle")
        assert subtle.data()["scale"] == 0.5  # type: ignore[index]
        assert api.resolve_motion("hyper").status == STATUS_BAD_REQUEST
        reply = api.set_motion("off")
        assert reply.ok
        payload = reply.data()
        assert isinstance(payload, dict)
        plan = payload["plan"]
        assert isinstance(plan, dict)
        assert plan["policy"] == "off"
        assert api.set_motion("hyper").status == STATUS_BAD_REQUEST
        assert api.handle(ROUTE_MOTION_SET, {}).error()["code"] == "invalid_request"

    def test_diff(self, api: ThemeApi) -> None:
        reply = api.diff(BUILTIN_LIGHT_ID, BUILTIN_DARK_ID)
        assert reply.ok
        data = reply.data()
        assert isinstance(data, dict)
        assert data["identical"] is False
        counts = data["counts"]
        assert isinstance(counts, dict)
        assert counts["changed"] > 0
        assert api.diff(BUILTIN_LIGHT_ID, "nope").status == STATUS_NOT_FOUND
        assert api.handle(ROUTE_DIFF, {}).error()["code"] == "invalid_request"

    def test_revisions(self, api: ThemeApi) -> None:
        reply = api.revisions(BUILTIN_LIGHT_ID)
        assert reply.ok
        data = reply.data()
        assert isinstance(data, dict)
        assert len(data["revisions"]) == 1  # type: ignore[arg-type]
        assert api.revisions("nope").status == STATUS_NOT_FOUND
        assert api.handle(ROUTE_REVISIONS, {}).error()["code"] == "invalid_request"

    def test_rollback(self, api: ThemeApi) -> None:
        reply = api.rollback(BUILTIN_LIGHT_ID, 1)
        assert reply.ok
        data = reply.data()
        assert isinstance(data, dict)
        assert data["revision"] == 2
        assert api.rollback(BUILTIN_LIGHT_ID, 99).status == STATUS_NOT_FOUND
        assert api.handle(ROUTE_ROLLBACK, {"theme": BUILTIN_LIGHT_ID}).error()["code"] == (
            "invalid_request"
        )
        assert api.rollback("nope", 1).status == STATUS_NOT_FOUND


class TestHelpers:
    def test_api_error_from_report(self) -> None:
        theme = build_theme("theme-dark-3366ff", "X", "#3366ff", ThemeMode.DARK)
        report = validate_theme_spec(theme)
        error = api_error_from_report(report, code="bad")
        assert error.code == "bad"
        details = error.details["issues"]
        assert isinstance(details, list)

    def test_reply_accessors(self) -> None:
        reply = ThemeReply(status=STATUS_OK, body={"data": 1, "meta": {"request_id": "x"}})
        assert reply.request_id == "x"
        assert reply.etag == ""
        assert reply.data() == 1
        assert reply.error() == {}
        bare = ThemeReply(status=STATUS_OK)
        assert bare.request_id == ""
        assert bare.etag == ""
