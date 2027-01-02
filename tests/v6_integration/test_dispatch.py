"""Tests for dispatcher installation, the in-memory dispatcher, and HTTP."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.client import HTTPConnection
from typing import Any

import pytest

from redscribe.storage.db import Vault
from redscribe.ui.web.api import Api, ApiError
from redscribe.ui.web.server import ApiServer
from redscribe.v6.integration import (
    FeatureSpec,
    GatewayEnvelope,
    InMemoryDispatcher,
    V6Gateway,
    default_registry,
    install_v6_gateway,
)

_TOKEN = "v6-test-token"


def _base_dispatch(method: str, body: dict[str, Any]) -> Any:
    if method == "boot":
        return {"version": "test"}
    raise ApiError("Not found", status=404)


def test_install_wraps_without_touching_other_methods() -> None:
    wrapped = install_v6_gateway(_base_dispatch, V6Gateway(cache_facades=False))
    assert wrapped("boot", {}) == {"version": "test"}
    envelope = wrapped("v6:theme:theme.health", {"method": "GET"})
    assert isinstance(envelope, GatewayEnvelope)
    assert envelope.status == 200
    assert envelope["meta"]["request_id"] == envelope.request_id
    assert envelope.etag


def test_install_keeps_base_errors() -> None:
    wrapped = install_v6_gateway(_base_dispatch, V6Gateway(cache_facades=False))
    with pytest.raises(ApiError):
        wrapped("nope", {})


def test_memory_dispatcher_routes_v6_and_custom_methods() -> None:
    dispatcher = InMemoryDispatcher(V6Gateway(cache_facades=False))
    envelope = dispatcher("v6:theme:theme.health", {"method": "GET"})
    assert envelope["data"]["themes"] >= 3
    dispatcher.register("echo", lambda body: body)
    assert dispatcher("echo", {"a": 1}) == {"a": 1}
    with pytest.raises(KeyError):
        dispatcher("missing", {})


def test_real_app_dispatcher_handles_v6(vault: Vault) -> None:
    api = Api(vault)
    wrapped = install_v6_gateway(api.handle, V6Gateway(cache_facades=False))
    envelope = wrapped("v6:theme:theme.health", {"method": "GET"})
    assert envelope.status == 200
    assert envelope["data"]["themes"] >= 3
    boot = wrapped("boot", {})
    assert isinstance(boot, dict)


def _request(
    port: int,
    method: str,
    path: str,
    *,
    body: dict[str, Any] | None = None,
    token: str | None = None,
) -> tuple[int, dict[str, str], bytes]:
    connection = HTTPConnection("127.0.0.1", port, timeout=5)
    headers: dict[str, str] = {}
    if method == "POST":
        headers["Content-Type"] = "application/json"
    if token is not None:
        headers["X-RedScribe-Token"] = token
    payload = json.dumps(body).encode("utf-8") if body is not None else None
    connection.request(method, path, body=payload, headers=headers)
    response = connection.getresponse()
    status = response.status
    response_headers = dict(response.getheaders())
    data = response.read()
    connection.close()
    return status, response_headers, data


@contextmanager
def _running(server: ApiServer) -> Iterator[int]:
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.bound_port
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


class _EchoFacade:
    def routes(self) -> tuple[str, ...]:
        return ("fake.echo",)

    def handle(self, route: str, payload: dict[str, Any]) -> object:
        return {"data": {"route": route, "payload": payload}, "meta": {}}


def _gateway() -> V6Gateway:
    registry = default_registry()
    registry.register(FeatureSpec(slug="fake", module="redscribe.v6.fake", facade="FakeApi"))
    registry.register_factory("fake", lambda context: _EchoFacade())
    return V6Gateway(registry, cache_facades=False)


@pytest.fixture
def gateway_server() -> Iterator[int]:
    dispatch = install_v6_gateway(_base_dispatch, _gateway())
    with _running(ApiServer(("127.0.0.1", 0), dispatch, token=_TOKEN)) as port:
        yield port


def test_http_post_dispatches_v6(gateway_server: int) -> None:
    status, headers, data = _request(
        gateway_server,
        "POST",
        "/api/v6/theme/theme.health",
        body={"method": "GET"},
        token=_TOKEN,
    )
    assert status == 200
    payload = json.loads(data)
    assert payload["data"]["themes"] >= 3
    assert headers["X-Request-ID"] == payload["meta"]["request_id"]
    assert headers["ETag"] == payload["meta"]["etag"]


def test_http_get_dispatches_v6(gateway_server: int) -> None:
    status, headers, data = _request(
        gateway_server,
        "GET",
        f"/api/v6/theme/theme.health?token={_TOKEN}",
    )
    assert status == 200
    payload = json.loads(data)
    assert payload["meta"]["request_id"]
    assert headers["ETag"]


def test_http_query_parameters_reach_the_facade(gateway_server: int) -> None:
    status, _, data = _request(
        gateway_server,
        "GET",
        f"/api/v6/fake/fake.echo?a=1&token={_TOKEN}",
    )
    assert status == 200
    payload = json.loads(data)
    assert payload["data"]["payload"] == {"a": "1"}


def test_http_v6_requires_the_session_token(gateway_server: int) -> None:
    status, _, _ = _request(
        gateway_server,
        "POST",
        "/api/v6/theme/theme.health",
        body={"method": "GET"},
    )
    assert status == 403


def test_http_v6_error_status_is_preserved(gateway_server: int) -> None:
    status, headers, data = _request(
        gateway_server,
        "POST",
        "/api/v6/theme/theme.nope",
        body={"method": "GET"},
        token=_TOKEN,
    )
    assert status == 404
    payload = json.loads(data)
    assert payload["error"]["code"] == "unknown_route"
    assert headers["X-Request-ID"] == payload["meta"]["request_id"]


def test_http_v6_rejects_unknown_feature(gateway_server: int) -> None:
    status, _, data = _request(
        gateway_server,
        "POST",
        "/api/v6/nope/health",
        body={},
        token=_TOKEN,
    )
    assert status == 404
    assert json.loads(data)["error"]["code"] == "unknown_feature"
