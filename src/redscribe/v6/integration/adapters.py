"""Adapters that normalize the heterogeneous v6 facades to one interface.

Three facade shapes exist across v6:

* dotted-route facades expose ``handle(route, payload)``;
* path-style facades expose ``handle(method, path, payload)``;
* request-object facades expose ``dispatch(request)``.

Each adapter converts one shape into a :class:`GatewayReply` so the gateway
itself never needs to know which feature it is talking to.
"""

from __future__ import annotations

import importlib
import inspect
from collections.abc import Callable, Iterable, Mapping
from typing import Any, Protocol, cast

from redscribe.v6.integration.registry import FeatureSpec
from redscribe.v6.integration.types import (
    FeatureUnavailableError,
    GatewayReply,
    GatewayRequest,
    UnknownRouteError,
    etag_for,
)

_STATUS_BY_CODE: Mapping[str, int] = {
    "unknown_route": 404,
    "not_found": 404,
    "missing": 404,
    "validation_failed": 422,
    "invalid_request": 422,
    "invalid_payload": 422,
    "malformed": 422,
    "conflict": 409,
    "duplicate": 409,
    "transition_denied": 409,
    "capability_denied": 403,
    "forbidden": 403,
    "unauthorized": 403,
    "internal": 500,
    "internal_error": 500,
}


class FacadeAdapter(Protocol):
    """The gateway-facing contract every adapter implements."""

    kind: str

    def routes(self, spec: FeatureSpec, facade: object) -> tuple[str, ...]:
        """Return the route names this facade exposes."""
        ...

    def dispatch(self, facade: object, request: GatewayRequest) -> GatewayReply:
        """Invoke the facade and normalize its reply."""
        ...


def coerce_reply(result: object, request_id: str) -> GatewayReply:
    """Normalize any supported facade reply shape into a gateway reply."""
    if isinstance(result, GatewayReply):
        return GatewayReply(
            status=result.status,
            body=result.body,
            request_id=request_id or result.request_id,
            etag=result.etag,
            headers=result.headers,
        )
    status = getattr(result, "status", None)
    body = getattr(result, "body", None)
    if isinstance(status, int) and not isinstance(status, bool) and isinstance(body, Mapping):
        return GatewayReply(
            status=status,
            body=body,
            request_id=request_id,
            etag=_etag_from_body(body),
        )
    to_dict = getattr(result, "to_dict", None)
    if callable(to_dict):
        raw = to_dict()
        if isinstance(raw, Mapping):
            ok = getattr(result, "ok", None)
            status = 200 if ok is not False else _status_from_body(raw)
            return GatewayReply(
                status=status,
                body=raw,
                request_id=request_id,
                etag=_etag_from_body(raw),
            )
    if isinstance(result, Mapping):
        if isinstance(result.get("body"), Mapping) and isinstance(result.get("status"), int):
            return GatewayReply(
                status=int(result["status"]),
                body=cast(Mapping[str, Any], result["body"]),
                request_id=request_id,
            )
        return GatewayReply(
            status=200,
            body=result,
            request_id=request_id,
            etag=_etag_from_body(result),
        )
    raise TypeError(f"Unsupported facade reply: {type(result).__name__}")


def _status_from_body(body: Mapping[str, Any]) -> int:
    """Derive a status code from an error envelope."""
    error = body.get("error")
    code = ""
    if isinstance(error, Mapping):
        code = str(error.get("code", "")).lower()
    for prefix, status in _STATUS_BY_CODE.items():
        if code == prefix or code.startswith(prefix):
            return status
    return 400


def _etag_from_body(body: Mapping[str, Any]) -> str:
    """Return an existing ETag or hash the payload."""
    meta = body.get("meta")
    if isinstance(meta, Mapping):
        etag = str(meta.get("etag", ""))
        if etag:
            return etag
    return etag_for(body.get("data", body))


def _accepts_request_id(handler: Callable[..., Any]) -> bool:
    """Return whether a handler accepts a ``request_id`` keyword."""
    try:
        parameters = inspect.signature(handler).parameters
    except (TypeError, ValueError):  # pragma: no cover - builtins only
        return False
    if "request_id" in parameters:
        return True
    return any(param.kind is param.VAR_KEYWORD for param in parameters.values())


def route_names(facade: object) -> tuple[str, ...]:
    """Best-effort extraction of a facade's route names."""
    value = getattr(facade, "routes", None)
    if callable(value):
        try:
            value = value()
        except Exception:  # pragma: no cover - defensive
            value = None
    names = _names_from(value)
    if names:
        return names
    describe = getattr(facade, "describe", None)
    if callable(describe):
        try:
            manifest = describe()
        except Exception:  # pragma: no cover - defensive
            manifest = None
        if isinstance(manifest, Mapping):
            names = _names_from(manifest.get("routes"))
            if names:
                return names
    return ()


def _names_from(value: object) -> tuple[str, ...]:
    """Normalize route names from mappings, strings, or route records."""
    if isinstance(value, Mapping):
        return tuple(sorted(str(key) for key in value))
    if isinstance(value, str):
        return (value,)
    if not isinstance(value, Iterable):
        return ()
    names: list[str] = []
    for item in value:
        if isinstance(item, str):
            names.append(item)
            continue
        name = getattr(item, "name", None)
        if name is not None:
            names.append(str(name))
    return tuple(names)


class DottedRouteAdapter:
    """Adapter for facades exposing ``handle(route, payload)``."""

    kind = "dotted"

    def routes(self, spec: FeatureSpec, facade: object) -> tuple[str, ...]:
        return route_names(facade)

    def dispatch(self, facade: object, request: GatewayRequest) -> GatewayReply:
        handler = getattr(facade, "handle", None)
        if not callable(handler):
            raise FeatureUnavailableError("Facade does not expose handle()")
        route = request.path.lstrip("/")
        payload = request.payload()
        if request.request_id and _accepts_request_id(handler):
            result = handler(route, payload, request_id=request.request_id)
        else:
            result = handler(route, payload)
        return coerce_reply(result, request.request_id)


class PathRouteAdapter:
    """Adapter for facades exposing ``handle(method, path, payload)``."""

    kind = "path"

    def routes(self, spec: FeatureSpec, facade: object) -> tuple[str, ...]:
        return spec.route_hints

    def dispatch(self, facade: object, request: GatewayRequest) -> GatewayReply:
        handler = getattr(facade, "handle", None)
        if not callable(handler):
            raise FeatureUnavailableError("Facade does not expose handle()")
        path = request.path if request.path.startswith("/") else f"/{request.path}"
        result = handler(request.method, path, request.payload())
        return coerce_reply(result, request.request_id)


class DispatchAdapter:
    """Adapter for facades exposing ``dispatch(request)``."""

    kind = "dispatch"

    def routes(self, spec: FeatureSpec, facade: object) -> tuple[str, ...]:
        routes: list[str] = []
        for route in _route_specs(facade):
            method = str(getattr(route, "method", "GET"))
            path = str(getattr(route, "path", "/"))
            name = str(getattr(route, "name", ""))
            label = f"{method} {path}"
            routes.append(f"{label} -> {name}" if name else label)
        return tuple(routes)

    def dispatch(self, facade: object, request: GatewayRequest) -> GatewayReply:
        handler = getattr(facade, "dispatch", None)
        if not callable(handler):
            raise FeatureUnavailableError("Facade does not expose dispatch()")
        method, path = _resolve_route(facade, request)
        request_type = _request_type(facade)
        values = {
            "method": method,
            "path": path,
            "params": dict(request.query),
            "body": dict(request.body),
            "request_id": request.request_id,
        }
        result = handler(_construct(request_type, values))
        return coerce_reply(result, request.request_id)


class UnsupportedAdapter:
    """Placeholder for a discovered facade the gateway cannot drive yet."""

    kind = "unsupported"

    def routes(self, spec: FeatureSpec, facade: object) -> tuple[str, ...]:
        return ()

    def dispatch(self, facade: object, request: GatewayRequest) -> GatewayReply:
        raise FeatureUnavailableError(
            "Feature facade has no gateway adapter; register one in adapters.py"
        )


def adapter_for(kind: str) -> FacadeAdapter:
    """Return the adapter registered for a kind."""
    adapters: Mapping[str, FacadeAdapter] = {
        "dotted": DottedRouteAdapter(),
        "path": PathRouteAdapter(),
        "dispatch": DispatchAdapter(),
        "unsupported": UnsupportedAdapter(),
    }
    adapter = adapters.get(kind)
    if adapter is None:
        raise UnknownRouteError(f"Unknown adapter kind: {kind}")
    return adapter


def _route_specs(facade: object) -> tuple[object, ...]:
    """Return route records from a facade's ``routes`` member."""
    value = getattr(facade, "routes", None)
    if callable(value):
        try:
            value = value()
        except Exception:  # pragma: no cover - defensive
            return ()
    if isinstance(value, Iterable) and not isinstance(value, (str, bytes, Mapping)):
        return tuple(value)
    return ()


def _resolve_route(facade: object, request: GatewayRequest) -> tuple[str, str]:
    """Resolve a route name or path into a method/path pair."""
    route = request.path.lstrip("/")
    for spec in _route_specs(facade):
        name = str(getattr(spec, "name", ""))
        if route and route == name:
            return str(getattr(spec, "method", request.method)), str(getattr(spec, "path", "/"))
    path = request.path if request.path.startswith("/") else f"/{request.path}"
    return request.method, path


def _request_type(facade: object) -> type[Any]:
    """Find the ``Request`` class declared beside a facade."""
    module = importlib.import_module(type(facade).__module__)
    candidate = getattr(module, "Request", None)
    if not isinstance(candidate, type):
        raise FeatureUnavailableError(
            f"Facade {type(facade).__name__} has no Request type for dispatch"
        )
    return candidate


def _construct(request_type: type[Any], values: Mapping[str, Any]) -> object:
    """Instantiate a request type with only the keywords it accepts."""
    try:
        parameters = inspect.signature(request_type).parameters
    except (TypeError, ValueError):  # pragma: no cover - builtins only
        return request_type()
    if any(param.kind is param.VAR_KEYWORD for param in parameters.values()):
        return request_type(**dict(values))
    accepted = {key: value for key, value in values.items() if key in parameters}
    return request_type(**accepted)
