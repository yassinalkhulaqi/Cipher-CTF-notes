"""Tests for v6 gateway routing, error mapping, and request ids."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import pytest

from redscribe.v6.integration import (
    CapabilityError,
    ConflictError,
    FeatureRegistry,
    FeatureSpec,
    GatewayRequest,
    V6Gateway,
)


class _FakeFacade:
    """A minimal facade with a pluggable handler."""

    def __init__(self, handler: Any) -> None:
        self.handler = handler

    def routes(self) -> tuple[str, ...]:
        return ("fake.echo", "fake.reply")

    def handle(self, route: str, payload: Mapping[str, Any]) -> object:
        return self.handler(route, payload)


@dataclass(frozen=True, slots=True)
class _Reply:
    status: int
    body: dict[str, Any]


def _gateway(handler: Any) -> V6Gateway:
    registry = FeatureRegistry(
        [FeatureSpec(slug="fake", module="redscribe.v6.fake", facade="FakeApi")]
    )
    registry.register_factory("fake", lambda context: _FakeFacade(handler))
    return V6Gateway(registry, cache_facades=False)


def _echo(route: str, payload: Mapping[str, Any]) -> _Reply:
    return _Reply(200, {"data": {"route": route, "payload": dict(payload)}, "meta": {}})


def test_theme_health_route() -> None:
    gateway = V6Gateway(cache_facades=False)
    reply = gateway.dispatch(GatewayRequest(method="GET", path="/api/v6/theme/theme.health"))
    assert reply.ok
    assert reply.status == 200
    assert isinstance(reply.data, Mapping)
    assert int(reply.data["themes"]) >= 3
    assert reply.request_id
    assert reply.meta["request_id"] == reply.request_id
    assert reply.etag
    assert reply.meta["etag"] == reply.etag


def test_evidence_lab_route_through_real_facade() -> None:
    gateway = V6Gateway(cache_facades=False)
    reply = gateway.dispatch(
        GatewayRequest(method="GET", path="/api/v6/evidence-lab/evidence.health")
    )
    assert reply.ok
    assert reply.meta["request_id"] == reply.request_id


def test_findings_path_style_route() -> None:
    gateway = V6Gateway(cache_facades=False)
    reply = gateway.dispatch(GatewayRequest(method="GET", path="/api/v6/findings/findings"))
    assert reply.ok
    assert reply.status == 200


def test_engagement_request_object_route() -> None:
    gateway = V6Gateway(cache_facades=False)
    reply = gateway.dispatch(GatewayRequest(method="GET", path="/api/v6/engagement/engagements"))
    assert reply.ok
    assert reply.meta["request_id"] == reply.request_id


def test_unknown_feature_is_404() -> None:
    gateway = V6Gateway(cache_facades=False)
    reply = gateway.dispatch(GatewayRequest(path="/api/v6/nope/health"))
    assert reply.status == 404
    assert reply.error["code"] == "unknown_feature"


def test_unknown_route_is_404() -> None:
    gateway = V6Gateway(cache_facades=False)
    reply = gateway.dispatch(GatewayRequest(path="/api/v6/theme/theme.nope"))
    assert reply.status == 404
    assert reply.error["code"] == "unknown_route"


def test_malformed_path_is_404() -> None:
    gateway = V6Gateway(cache_facades=False)
    reply = gateway.dispatch(GatewayRequest(path="/api/v6/theme"))
    assert reply.status == 404
    assert reply.error["code"] == "unknown_route"


def test_unavailable_feature_is_503() -> None:
    gateway = V6Gateway(cache_facades=False)
    reply = gateway.dispatch(GatewayRequest(path="/api/v6/vault/documents.list"))
    assert reply.status == 503
    assert reply.error["code"] == "feature_unavailable"
    assert reply.meta["request_id"] == reply.request_id


def test_request_ids_are_monotonic() -> None:
    gateway = V6Gateway(cache_facades=False)
    first = gateway.dispatch(GatewayRequest(path="/api/v6/theme/theme.health"))
    second = gateway.dispatch(GatewayRequest(path="/api/v6/theme/theme.health"))
    assert first.request_id == "v6-000001"
    assert second.request_id == "v6-000002"
    explicit = gateway.dispatch(
        GatewayRequest(path="/api/v6/theme/theme.health", request_id="v6-000009")
    )
    assert explicit.request_id == "v6-000009"
    after = gateway.dispatch(GatewayRequest(path="/api/v6/theme/theme.health"))
    assert after.request_id == "v6-000010"


def test_validation_error_maps_to_422() -> None:
    def boom(route: str, payload: Mapping[str, Any]) -> object:
        raise ValueError("bad payload")

    reply = _gateway(boom).dispatch(GatewayRequest(path="/api/v6/fake/fake.echo"))
    assert reply.status == 422
    assert reply.error["code"] == "validation_failed"


def test_facade_400_validation_reply_is_normalized_to_422() -> None:
    def invalid(route: str, payload: Mapping[str, Any]) -> _Reply:
        return _Reply(
            400,
            {"error": {"code": "invalid_request", "message": "nope"}, "meta": {}},
        )

    reply = _gateway(invalid).dispatch(GatewayRequest(path="/api/v6/fake/fake.echo"))
    assert reply.status == 422


def test_conflict_error_maps_to_409() -> None:
    def conflict(route: str, payload: Mapping[str, Any]) -> object:
        raise ConflictError("already exists")

    reply = _gateway(conflict).dispatch(GatewayRequest(path="/api/v6/fake/fake.echo"))
    assert reply.status == 409
    assert reply.error["code"] == "conflict"


def test_capability_error_maps_to_403() -> None:
    def denied(route: str, payload: Mapping[str, Any]) -> object:
        raise CapabilityError("not allowed")

    reply = _gateway(denied).dispatch(GatewayRequest(path="/api/v6/fake/fake.echo"))
    assert reply.status == 403
    assert reply.error["code"] == "capability_denied"


def test_unexpected_error_is_redacted() -> None:
    def explode(route: str, payload: Mapping[str, Any]) -> object:
        raise RuntimeError("secret-token-abc")

    reply = _gateway(explode).dispatch(GatewayRequest(path="/api/v6/fake/fake.echo"))
    assert reply.status == 500
    assert reply.error["code"] == "gateway_error"
    assert "secret-token-abc" not in str(reply.body)


def test_missing_resource_key_error_is_404() -> None:
    def missing(route: str, payload: Mapping[str, Any]) -> object:
        raise KeyError("finding-1")

    reply = _gateway(missing).dispatch(GatewayRequest(path="/api/v6/fake/fake.echo"))
    assert reply.status == 404
    assert "finding-1" in reply.error["message"]


def test_facade_request_id_is_preserved_as_detail() -> None:
    def echoed(route: str, payload: Mapping[str, Any]) -> _Reply:
        return _Reply(200, {"data": {"ok": True}, "meta": {"request_id": "theme-000042"}})

    reply = _gateway(echoed).dispatch(GatewayRequest(path="/api/v6/fake/fake.echo"))
    assert reply.meta["request_id"] == reply.request_id
    assert reply.meta["facade_request_id"] == "theme-000042"


def test_identical_payloads_share_an_etag() -> None:
    gateway = _gateway(_echo)
    first = gateway.dispatch(
        GatewayRequest(method="POST", path="/api/v6/fake/fake.echo", body={"a": 1})
    )
    second = gateway.dispatch(
        GatewayRequest(method="POST", path="/api/v6/fake/fake.echo", body={"a": 1})
    )
    assert first.etag == second.etag
    assert first.request_id != second.request_id


@pytest.mark.parametrize("path", ["/api/v6", "api/v6/theme"])
def test_incomplete_paths_are_rejected(path: str) -> None:
    reply = V6Gateway(cache_facades=False).dispatch(GatewayRequest(path=path))
    assert reply.status == 404
