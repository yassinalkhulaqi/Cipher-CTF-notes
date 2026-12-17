"""Tests for the typed integrations API facade."""

from __future__ import annotations

import pytest

from redscribe.v6.foundation.api import STATUS_BAD_REQUEST, STATUS_CONFLICT, STATUS_CREATED
from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.integrations.api import (
    ROUTE_AUDIT,
    ROUTE_GET,
    ROUTE_HEALTH,
    ROUTE_INSTALL,
    ROUTE_INVOKE,
    ROUTE_LIST,
    IntegrationsApi,
    api_error_from_report,
    audit_entries,
    consent_grants,
    grant_examples,
    handoff_payload,
)
from redscribe.v6.integrations.service import (
    IntegrationService,
    build_example_service,
    markdown_exporter_manifest,
)
from redscribe.v6.integrations.types import HandoffRequest, HandoffStatus


def api() -> IntegrationsApi:
    return IntegrationsApi(build_example_service())


def empty_api() -> IntegrationsApi:
    return IntegrationsApi(IntegrationService())


class TestRoutes:
    def test_route_manifest(self) -> None:
        client = api()
        routes = client.routes()
        assert len(routes) == 15
        assert routes == tuple(sorted(routes))
        assert ROUTE_HEALTH in routes
        manifest = client.describe()
        assert manifest["version"] == "6.0"
        assert len(manifest["routes"]) == 15
        assert all(entry["summary"] for entry in manifest["routes"])  # type: ignore[index]

    def test_requires_service(self) -> None:
        with pytest.raises(ValueError, match="IntegrationService"):
            IntegrationsApi("nope")  # type: ignore[arg-type]

    def test_request_ids_monotonic(self) -> None:
        client = empty_api()
        assert client.health().request_id == "ireq-000001"
        assert client.health().request_id == "ireq-000002"

    def test_explicit_request_id(self) -> None:
        client = empty_api()
        reply = client.handle(ROUTE_HEALTH, {}, request_id="ireq-000100")
        assert reply.request_id == "ireq-000100"
        assert client.health().request_id == "ireq-000101"

    def test_unknown_route(self) -> None:
        reply = empty_api().handle("integrations.teleport")
        assert reply.status == 404
        assert reply.error()["code"] == "unknown_route"

    def test_non_mapping_payload(self) -> None:
        reply = empty_api().handle(ROUTE_HEALTH, ["nope"])
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"

    def test_etag_stable_and_quoted(self) -> None:
        first = empty_api().health()
        second = empty_api().health()
        assert first.etag == second.etag
        assert first.etag.startswith('W/"')

    def test_etag_changes_with_data(self) -> None:
        client = empty_api()
        before = client.list_adapters().etag
        client.install(markdown_exporter_manifest().as_dict())
        assert client.list_adapters().etag != before


class TestAdapterRoutes:
    def test_list_empty(self) -> None:
        reply = empty_api().list_adapters()
        assert reply.ok
        assert reply.data() == []
        assert reply.body["meta"]["total"] == 0  # type: ignore[index]

    def test_list_examples(self) -> None:
        reply = api().list_adapters()
        data = reply.data()
        assert isinstance(data, list)
        assert len(data) == 3

    def test_list_filters(self) -> None:
        client = api()
        disabled = client.handle(ROUTE_LIST, {"enabled": True})
        assert len(disabled.data()) == 3  # type: ignore[arg-type]
        by_capability = client.handle(ROUTE_LIST, {"capability": "import"})
        assert len(by_capability.data()) == 1  # type: ignore[arg-type]

    def test_list_rejects_bad_filter(self) -> None:
        reply = api().handle(ROUTE_LIST, {"enabled": "yes"})
        assert reply.status == STATUS_BAD_REQUEST

    def test_get(self) -> None:
        reply = api().get_adapter("markdown-exporter")
        assert reply.ok
        data = reply.data()
        assert isinstance(data, dict)
        assert data["installation"]["adapter_id"] == "markdown-exporter"  # type: ignore[index]
        assert data["handlers"] == ["export"]

    def test_get_unknown(self) -> None:
        reply = empty_api().get_adapter("ghost")
        assert reply.status == 404
        assert reply.error()["code"] == "unknown_adapter"

    def test_get_requires_id(self) -> None:
        reply = empty_api().handle(ROUTE_GET, {})
        assert reply.status == STATUS_BAD_REQUEST

    def test_install(self) -> None:
        client = empty_api()
        reply = client.install(markdown_exporter_manifest().as_dict())
        assert reply.status == STATUS_CREATED
        data = reply.data()
        assert isinstance(data, dict)
        assert data["installation"]["enabled"] is True  # type: ignore[index]

    def test_install_duplicate(self) -> None:
        client = api()
        reply = client.install(markdown_exporter_manifest().as_dict())
        assert reply.status == STATUS_CONFLICT
        assert reply.error()["code"] == "duplicate_adapter"

    def test_install_invalid_manifest(self) -> None:
        reply = empty_api().install({"id": "Bad Id"})
        assert reply.status == 422
        assert reply.error()["code"] == "invalid_manifest"

    def test_install_non_mapping(self) -> None:
        reply = empty_api().handle(ROUTE_INSTALL, {"manifest": "nope"})
        assert reply.status == STATUS_BAD_REQUEST

    def test_install_bad_config(self) -> None:
        reply = empty_api().handle(
            ROUTE_INSTALL,
            {"manifest": markdown_exporter_manifest().as_dict(), "config": "nope"},
        )
        assert reply.status == STATUS_BAD_REQUEST

    def test_uninstall(self) -> None:
        client = api()
        reply = client.uninstall("markdown-exporter")
        assert reply.ok
        assert reply.data() == {"adapter_id": "markdown-exporter", "deleted": True}
        again = client.uninstall("markdown-exporter")
        assert again.status == 404

    def test_enable_disable(self) -> None:
        client = api()
        disabled = client.disable("markdown-exporter")
        assert disabled.ok
        data = disabled.data()
        assert data["installation"]["enabled"] is False  # type: ignore[index]
        enabled = client.enable("markdown-exporter")
        assert enabled.data()["installation"]["enabled"] is True  # type: ignore[index]

    def test_configure(self) -> None:
        client = api()
        reply = client.configure("markdown-exporter", {"heading": "h2"})
        assert reply.ok
        assert reply.data()["installation"]["config"]["heading"] == "h2"  # type: ignore[index]
        invalid = client.configure("markdown-exporter", {"heading": "h9"})
        assert invalid.status == 422

    def test_configure_unknown_adapter(self) -> None:
        reply = empty_api().configure("ghost", {})
        assert reply.status == 404


class TestConsentRoutes:
    def test_consent(self) -> None:
        client = api()
        reply = client.consent("markdown-exporter", ["read", "export"], reason="ok")
        assert reply.ok
        data = reply.data()
        assert isinstance(data, dict)
        consent = data["consent"]
        assert consent["decision"] == "granted"  # type: ignore[index]
        assert len(data["grants"]) == 2  # type: ignore[arg-type]
        assert data["capabilities"]["granted"] == ["export", "read"]  # type: ignore[index]

    def test_consent_invalid(self) -> None:
        reply = api().consent("markdown-exporter", ["import"])
        assert reply.status == 403
        assert reply.error()["code"] == "capability_denied"

    def test_consent_unknown_adapter(self) -> None:
        reply = api().consent("ghost", ["read"])
        assert reply.status == 404

    def test_consent_denied(self) -> None:
        client = api()
        client.consent("markdown-exporter", ["read"])
        reply = client.consent("markdown-exporter", ["read"], decision="denied")
        assert reply.ok
        data = reply.data()
        assert data["capabilities"]["granted"] == []  # type: ignore[index]

    def test_grant_requires_consent(self) -> None:
        reply = api().grant("markdown-exporter", "read")
        assert reply.status == 403
        assert reply.error()["code"] == "consent_required"

    def test_grant_after_consent(self) -> None:
        client = api()
        client.consent("markdown-exporter", ["read"])
        reply = client.grant("markdown-exporter", "export")
        assert reply.status == 403
        client.consent("markdown-exporter", ["export"])
        granted = client.grant("markdown-exporter", "export")
        assert granted.ok
        assert granted.data()["grant"]["granted"] is True  # type: ignore[index]

    def test_grant_least_privilege(self) -> None:
        reply = api().grant("markdown-exporter", "import")
        assert reply.status == 403
        assert reply.error()["code"] == "capability_denied"

    def test_revoke(self) -> None:
        client = api()
        client.consent("markdown-exporter", ["read"])
        reply = client.revoke("markdown-exporter", "read", reason="done")
        assert reply.ok
        data = reply.data()
        assert data["revoked"] is True  # type: ignore[index]
        again = client.revoke("markdown-exporter", "read")
        assert again.data()["revoked"] is False  # type: ignore[index]


class TestInvokeRoute:
    def test_invoke_denied(self) -> None:
        reply = api().invoke("markdown-exporter", "export", {"title": "x"})
        assert reply.ok
        response = handoff_payload(reply)
        assert response is not None
        assert response.status is HandoffStatus.DENIED

    def test_invoke_success(self) -> None:
        client = api()
        client.consent("markdown-exporter", ["read", "export"])
        reply = client.invoke("markdown-exporter", "export", {"title": "x"})
        response = handoff_payload(reply)
        assert response is not None
        assert response.ok
        assert response.output is not None
        data = reply.data()
        assert data["line"].startswith("handoff-")  # type: ignore[index]

    def test_invoke_invalid_payload(self) -> None:
        reply = api().handle(ROUTE_INVOKE, {"adapter_id": "markdown-exporter"})
        assert reply.status == 422

    def test_invoke_handoff_preserves_request_id(self) -> None:
        client = api()
        client.consent("markdown-exporter", ["read", "export"])
        request = HandoffRequest(
            "handoff-000099",
            "markdown-exporter",
            "export",
            payload={"title": "x"},
        )
        response = handoff_payload(client.invoke_handoff(request))
        assert response is not None
        assert response.request_id == "handoff-000099"

    def test_invoke_unknown_adapter(self) -> None:
        reply = empty_api().invoke("ghost", "run", {})
        response = handoff_payload(reply)
        assert response is not None
        assert response.status is HandoffStatus.UNKNOWN_ADAPTER


class TestAuditAndSystemRoutes:
    def test_audit(self) -> None:
        client = api()
        reply = client.audit(limit=2)
        assert reply.ok
        entries = audit_entries(reply)
        assert len(entries) == 2
        filtered = client.audit("markdown-exporter")
        assert len(audit_entries(filtered)) == 1

    def test_audit_invalid_limit(self) -> None:
        reply = api().handle(ROUTE_AUDIT, {"limit": -1})
        assert reply.status == STATUS_BAD_REQUEST

    def test_health(self) -> None:
        reply = api().health()
        data = reply.data()
        assert isinstance(data, dict)
        assert data["status"] == "ok"  # type: ignore[index]

    def test_validate(self) -> None:
        reply = api().validate()
        data = reply.data()
        assert isinstance(data, dict)
        assert data["ok"] is True  # type: ignore[index]

    def test_snapshot(self) -> None:
        reply = api().snapshot()
        data = reply.data()
        assert isinstance(data, dict)
        assert data["version"] == "1"  # type: ignore[index]
        assert "checksum" in data  # type: ignore[operator]


class TestHelpers:
    def test_api_error_from_report(self) -> None:
        client = empty_api()
        report = ValidationReport().error("bad_field", "Broken", "x")
        reply = api_error_from_report(client, report)
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "bad_field"
        details = reply.error()["details"]
        assert details["issues"][0]["path"] == "x"  # type: ignore[index]

    def test_api_error_from_empty_report(self) -> None:
        reply = api_error_from_report(empty_api(), ValidationReport())
        assert reply.error()["code"] == "validation_failed"

    def test_consent_grants_helper(self) -> None:
        client = api()
        reply = client.consent("markdown-exporter", ["read"])
        grants = consent_grants(reply)
        assert len(grants) == 1
        assert consent_grants(client.health()) == ()

    def test_grant_examples_helper(self) -> None:
        client = api()
        reply = grant_examples(client, "json-transformer")
        assert reply.ok
        data = reply.data()
        assert len(data["grants"]) == 2  # type: ignore[index]

    def test_audit_entries_helper_on_non_list(self) -> None:
        assert audit_entries(api().health()) == ()

    def test_handoff_payload_helper_on_non_invoke(self) -> None:
        assert handoff_payload(api().health()) is None
