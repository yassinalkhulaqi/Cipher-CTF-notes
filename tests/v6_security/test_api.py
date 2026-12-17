"""Tests for the security API router and envelopes."""

from __future__ import annotations

from redscribe.v6.security.api import (
    ROUTE_AUDIT_QUERY,
    ROUTE_DESCRIBE,
    ROUTE_INTEGRITY,
    ROUTE_KEYRING_CREATE,
    ROUTE_MODE_SET,
    ROUTE_POSTURE,
    ROUTE_RECOVERY_ISSUE,
    ROUTE_SCAN,
    ROUTE_SECRET_SEAL,
    ROUTE_SUMMARIES,
    ROUTE_VALIDATE,
    SecurityApi,
    reply_data,
    reply_error_code,
    reply_issues,
)
from redscribe.v6.security.crypto import DeterministicByteSource
from redscribe.v6.security.service import SecurityService
from redscribe.v6.security.types import PrivacyMode

PASSPHRASE = "correct horse battery staple!"
SECRET_VALUE = "AKIAIOSFODNN7EXAMPLE"


def make_api(seed: bytes = b"api") -> SecurityApi:
    service = SecurityService(
        byte_source=DeterministicByteSource(seed=seed),
        iterations=10_000,
    )
    return SecurityApi(service)


def make_sealed_api() -> tuple[SecurityApi, str]:
    api = make_api()
    created = api.create_keyring(PASSPHRASE)
    assert created.ok
    sealed = api.seal_secret(PASSPHRASE, "api-key", SECRET_VALUE)
    assert sealed.ok
    data = reply_data(sealed)
    assert isinstance(data, dict)
    return api, str(data["id"])


class TestManifest:
    def test_routes_sorted_and_described(self) -> None:
        api = make_api()
        routes = api.routes()
        assert routes == tuple(sorted(routes))
        assert ROUTE_POSTURE in routes
        manifest = api.describe()
        names = [entry["name"] for entry in manifest["routes"]]  # type: ignore[index]
        assert names == list(routes)
        assert all(entry["summary"] for entry in manifest["routes"])  # type: ignore[index]

    def test_every_route_is_summarized(self) -> None:
        api = make_api()
        assert set(ROUTE_SUMMARIES) == set(api.routes())

    def test_unsupported_version(self) -> None:
        import pytest

        with pytest.raises(ValueError):
            SecurityApi(make_api().service, version="5.0")


class TestEnvelopes:
    def test_success_envelope(self) -> None:
        api = make_api()
        reply = api.posture()
        assert reply.ok
        assert reply.status == 200
        body = reply.as_dict()["body"]
        assert isinstance(body, dict)
        assert set(body) == {"data", "meta"}
        meta = body["meta"]
        assert meta["request_id"] == "sec-000001"
        assert meta["version"] == "6.0"
        assert meta["etag"].startswith('W/"')
        assert api.posture().request_id == "sec-000002"

    def test_created_status(self) -> None:
        api = make_api()
        assert api.create_keyring(PASSPHRASE).status == 201
        assert api.issue_recovery(1).status == 201
        assert api.posture().status == 200

    def test_unknown_route(self) -> None:
        reply = make_api().handle("security.nope")
        assert reply.status == 404
        assert reply_error_code(reply) == "unknown_route"
        assert not reply.ok
        assert reply.data() is None

    def test_invalid_payload_shape(self) -> None:
        reply = make_api().handle(ROUTE_POSTURE, payload="text")
        assert reply.status == 400
        assert reply_error_code(reply) == "invalid_request"

    def test_request_id_override(self) -> None:
        api = make_api()
        reply = api.handle(ROUTE_POSTURE, request_id="req-9")
        assert reply.request_id == "req-9"

    def test_error_reply_details(self) -> None:
        reply = make_api().error_reply(
            code="bad",
            message="Bad request",
            status=400,
            details={"field": "mode"},
        )
        assert reply.error()["details"] == {"field": "mode"}


class TestRoutes:
    def test_describe_route(self) -> None:
        reply = make_api().handle(ROUTE_DESCRIBE)
        assert reply.ok
        assert reply_data(reply)["mode"] == "normal"  # type: ignore[index]

    def test_mode_route_and_change(self) -> None:
        api = make_api()
        assert reply_data(api.mode())["mode"] == "normal"  # type: ignore[index]
        changed = api.set_mode(PrivacyMode.REDACTED, reason="demo")
        assert changed.ok
        assert reply_data(changed)["mode"] == "redacted"  # type: ignore[index]

    def test_mode_invalid(self) -> None:
        reply = make_api().handle(ROUTE_MODE_SET, {"mode": "open"})
        assert reply.status == 400

    def test_keyring_and_secret_routes(self) -> None:
        api = make_api()
        created = api.handle(ROUTE_KEYRING_CREATE, {"passphrase": PASSPHRASE})
        assert created.status == 201
        sealed = api.handle(
            ROUTE_SECRET_SEAL,
            {"passphrase": PASSPHRASE, "name": "api-key", "value": SECRET_VALUE},
        )
        assert sealed.ok
        record_id = reply_data(sealed)["id"]  # type: ignore[index]
        listed = api.secrets()
        assert reply_data(listed)[0]["id"] == record_id  # type: ignore[index]
        opened = api.open_secret(PASSPHRASE, str(record_id))
        assert reply_data(opened)["value"] == SECRET_VALUE  # type: ignore[index]

    def test_weak_passphrase_maps_to_400(self) -> None:
        reply = make_api().create_keyring("short")
        assert reply.status == 400
        assert reply_error_code(reply) == "weak_passphrase"

    def test_wrong_passphrase_maps_to_409(self) -> None:
        api, record_id = make_sealed_api()
        reply = api.open_secret("wrong passphrase entirely", record_id)
        assert reply.status == 409
        assert reply_error_code(reply) == "envelope_integrity"

    def test_locked_maps_to_403(self) -> None:
        api, record_id = make_sealed_api()
        api.set_mode(PrivacyMode.LOCKED)
        reply = api.open_secret(PASSPHRASE, record_id)
        assert reply.status == 403
        assert reply_error_code(reply) == "privacy_locked"
        denied = api.scan("text")
        assert denied.status == 403
        assert reply_error_code(denied) == "capability_denied"

    def test_missing_record_maps_to_404(self) -> None:
        api = make_api()
        api.create_keyring(PASSPHRASE)
        reply = api.open_secret(PASSPHRASE, "sec-999999")
        assert reply.status == 404
        assert reply_error_code(reply) == "not_found"

    def test_scan_route(self) -> None:
        api = make_api()
        reply = api.handle(ROUTE_SCAN, {"text": f"aws {SECRET_VALUE}"})
        assert reply.ok
        assert SECRET_VALUE not in str(reply.as_dict())

    def test_scan_route_rejects_bad_types(self) -> None:
        api = make_api()
        assert api.handle(ROUTE_SCAN, {"text": 5}).status == 400
        assert api.handle(ROUTE_SCAN, {"text": "x", "include_entropy": "yes"}).status == 400

    def test_recovery_routes(self) -> None:
        api = make_api()
        issued = api.handle(ROUTE_RECOVERY_ISSUE, {"count": 2})
        assert issued.ok
        codes = reply_data(issued)["codes"]  # type: ignore[index]
        consumed = api.consume_recovery(codes[0])
        assert consumed.ok
        assert reply_data(consumed)["status"] == "consumed"  # type: ignore[index]
        again = api.consume_recovery(codes[0])
        assert again.ok
        assert reply_data(again)["status"] == "already_used"  # type: ignore[index]
        assert api.handle(ROUTE_RECOVERY_ISSUE, {"count": "many"}).status == 400

    def test_audit_route(self) -> None:
        api, _ = make_sealed_api()
        reply = api.handle(ROUTE_AUDIT_QUERY, {"limit": 5})
        assert reply.ok
        data = reply_data(reply)
        assert data["entries"]  # type: ignore[index]
        assert data["digest"]["count"] >= 2  # type: ignore[index]
        assert api.handle(ROUTE_AUDIT_QUERY, {"limit": 0}).status == 400

    def test_integrity_and_validate_routes(self) -> None:
        api, _ = make_sealed_api()
        integrity = api.handle(ROUTE_INTEGRITY)
        assert integrity.ok
        assert reply_data(integrity)["ok"] is True  # type: ignore[index]
        validated = api.handle(ROUTE_VALIDATE)
        assert validated.ok

    def test_snapshot_and_restore(self) -> None:
        api, _ = make_sealed_api()
        exported = api.snapshot()
        assert exported.ok
        snapshot = reply_data(exported)
        other = make_api(b"other")
        restored = other.restore(snapshot)  # type: ignore[arg-type]
        assert restored.ok
        assert reply_data(restored)["restored"] is True  # type: ignore[index]
        assert other.secrets().ok

    def test_restore_requires_mapping(self) -> None:
        api = make_api()
        from redscribe.v6.security.api import ROUTE_RESTORE

        assert api.handle(ROUTE_RESTORE, {"snapshot": "text"}).status == 400

    def test_rotation_route(self) -> None:
        api, _ = make_sealed_api()
        reply = api.rotate_keyring(PASSPHRASE, "a brand new passphrase 42!")
        assert reply.ok
        assert reply_data(reply)["generation"] == 2  # type: ignore[index]


class TestReplyHelpers:
    def test_reply_error_code_and_data(self) -> None:
        api = make_api()
        failure = api.handle("missing.route")
        assert reply_error_code(failure) == "unknown_route"
        assert reply_data(failure) is None
        assert reply_issues(failure) == ()

    def test_reply_issues_extracts_details(self) -> None:
        api = make_api()
        reply = api.error_reply(
            code="validation_failed",
            message="Failed",
            status=400,
            details={
                "issues": [
                    {"code": "weak", "message": "Too short", "path": "passphrase"},
                    "ignored",
                ]
            },
        )
        issues = reply_issues(reply)
        assert len(issues) == 1
        assert issues[0].code == "weak"

    def test_reply_issues_ignores_bad_details(self) -> None:
        api = make_api()
        assert reply_issues(api.handle("missing.route")) == ()

    def test_audit_kind_names(self) -> None:
        names = make_api().audit_kind_names()
        assert names == tuple(sorted(names))
        assert "mode.changed" in names
