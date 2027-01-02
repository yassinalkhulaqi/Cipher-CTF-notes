"""The v6 integration gateway: discovery-backed routing for feature facades.

A request arrives as ``/api/v6/<slug>/<route>`` (or as the in-process method
``v6:<slug>:<route>``). The gateway resolves the slug through the feature
registry, asks the matching adapter to invoke the facade, and normalizes the
reply into the project's ``data``/``error`` + ``meta`` envelope with a
monotonic request id and a content ETag.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from redscribe.v6.integration.adapters import adapter_for
from redscribe.v6.integration.registry import (
    FeatureRegistry,
    FeatureSpec,
    GatewayContext,
    default_registry,
)
from redscribe.v6.integration.types import (
    GatewayError,
    GatewayReply,
    GatewayRequest,
    UnknownRouteError,
    ValidationError,
    etag_for,
)

LOGGER = logging.getLogger(__name__)

V6_METHOD_PREFIX = "v6:"
V6_PATH_PREFIX = "/api/v6/"
_RESERVED_BODY_KEYS = frozenset({"method", "query", "body", "request_id", "slug", "route", "path"})

Dispatcher = Callable[[str, dict[str, Any]], Any]


def normalize_slug(value: str) -> str:
    """Normalize a feature slug (underscores become hyphens)."""
    return value.strip().strip("/").replace("_", "-").lower()


def split_gateway_path(path: str) -> tuple[str, str]:
    """Split a gateway path into ``(slug, route)``.

    Accepts ``/api/v6/<slug>/<route>``, ``api/v6/<slug>/<route>``, and the
    shorter ``<slug>/<route>`` form used by in-process callers. The route may
    itself contain slashes (path-style facades rely on that).
    """
    raw = path.split("?", 1)[0].strip().strip("/")
    if raw.startswith("api/v6/"):
        raw = raw[len("api/v6/") :]
    elif raw == "api/v6":
        raw = ""
    slug, separator, route = raw.partition("/")
    slug = normalize_slug(slug)
    route = route.strip("/")
    if not separator or not slug or not route:
        raise UnknownRouteError("Route must look like /api/v6/<feature>/<route>")
    return slug, route


def gateway_request_from_method(
    method: str,
    body: Mapping[str, Any] | None = None,
    *,
    request_id: str = "",
) -> GatewayRequest:
    """Build a request from an in-process ``v6:<slug>:<route>`` method call."""
    values: Mapping[str, Any] = body or {}
    normalized = method.strip()
    if normalized == "v6":
        slug = str(values.get("slug", ""))
        route = str(values.get("route", ""))
    elif normalized.startswith(V6_METHOD_PREFIX):
        _, separator, remainder = normalized.partition(V6_METHOD_PREFIX)
        slug, separator, route = remainder.partition(":")
        if not separator:
            raise ValueError("v6 methods must look like v6:<feature>:<route>")
    else:
        raise ValueError(f"Not a v6 gateway method: {method}")
    slug = normalize_slug(slug)
    route = route.strip("/")
    if not slug or not route:
        raise ValueError("v6 methods must name both a feature and a route")

    raw_query = values.get("query", {})
    if raw_query is None:
        raw_query = {}
    if not isinstance(raw_query, Mapping):
        raise ValueError("query must be a mapping")

    if "body" in values:
        raw_body = values["body"]
        if raw_body is None:
            raw_body = {}
        if not isinstance(raw_body, Mapping):
            raise ValueError("body must be a mapping")
        payload = dict(raw_body)
    else:
        payload = {
            str(key): value for key, value in values.items() if key not in _RESERVED_BODY_KEYS
        }

    verb = str(values.get("method", "POST") or "POST").upper()
    return GatewayRequest(
        method=verb,
        path=f"/api/v6/{slug}/{route}",
        query={str(key): str(value) for key, value in raw_query.items()},
        body=payload,
        request_id=request_id,
    )


class V6Gateway:
    """A discovery-backed dispatcher over every mounted v6 feature."""

    def __init__(
        self,
        registry: FeatureRegistry | None = None,
        *,
        version: str = "v6",
        role: str = "viewer",
        data_dir: Path | None = None,
        cache_facades: bool = True,
    ) -> None:
        self.registry = default_registry() if registry is None else registry
        self.version = version
        self.role = role
        self.data_dir = data_dir
        self.cache_facades = cache_facades
        self._counter = 0
        self._facades: dict[str, object] = {}
        self._lock = threading.Lock()

    def next_request_id(self) -> str:
        """Return a monotonic gateway request id."""
        with self._lock:
            self._counter += 1
            return f"v6-{self._counter:06d}"

    def dispatch(self, request: GatewayRequest) -> GatewayReply:
        """Route one request and always return an envelope."""
        identifier = request.request_id or self.next_request_id()
        if request.request_id:
            with self._lock:
                self._counter = max(self._counter, _request_number(identifier))
        try:
            slug, route = split_gateway_path(request.path)
            spec = self.registry.require(slug)
            adapter = adapter_for(spec.adapter)
            facade = self._facade(spec, request)
            reply = adapter.dispatch(facade, request.with_path(route))
        except GatewayError as error:
            return self.error_reply(error, request_id=identifier)
        except KeyError as error:
            missing = error.args[0] if error.args else "unknown"
            return self.error_reply(
                UnknownRouteError(f"Missing resource: {missing}"),
                request_id=identifier,
            )
        except (ValueError, TypeError) as error:
            return self.error_reply(ValidationError(str(error)), request_id=identifier)
        except Exception:
            LOGGER.exception("v6 gateway dispatch failed")
            return self.error_reply(
                GatewayError("Internal gateway error"),
                request_id=identifier,
            )
        return self._finalize(reply, identifier)

    def dispatch_method(
        self,
        method: str,
        body: Mapping[str, Any] | None = None,
    ) -> GatewayReply:
        """Route an in-process ``v6:<slug>:<route>`` call."""
        raw_id = body.get("request_id") if body else None
        identifier = str(raw_id).strip() if raw_id else self.next_request_id()
        try:
            request = gateway_request_from_method(method, body, request_id=identifier)
        except (ValueError, TypeError) as error:
            return self.error_reply(ValidationError(str(error)), request_id=identifier)
        return self.dispatch(request)

    def error_reply(self, error: GatewayError, *, request_id: str = "") -> GatewayReply:
        """Render a gateway error as an envelope."""
        identifier = request_id or self.next_request_id()
        body = {
            "error": {
                "code": error.code,
                "message": error.message,
                "details": dict(error.details),
            },
            "meta": {"request_id": identifier, "version": self.version},
        }
        etag = etag_for(body["error"])
        return GatewayReply(
            status=error.status,
            body=body,
            request_id=identifier,
            etag=etag,
        )

    def describe(self) -> dict[str, Any]:
        """Return a manifest of mounted features and their routes."""
        features: list[dict[str, Any]] = []
        for spec in self.registry.specs():
            entry = spec.as_dict()
            entry["mounted"] = False
            if not spec.available:
                entry["reason"] = "no API factory registered"
                features.append(entry)
                continue
            try:
                facade = self._facade(spec, GatewayRequest())
                entry["routes"] = list(adapter_for(spec.adapter).routes(spec, facade))
                entry["mounted"] = True
            except GatewayError as error:
                entry["reason"] = error.message
            features.append(entry)
        return {
            "version": self.version,
            "route_pattern": "/api/v6/<slug>/<route>",
            "features": features,
        }

    def _facade(self, spec: FeatureSpec, request: GatewayRequest) -> object:
        """Return a cached facade, constructing it on first use."""
        with self._lock:
            cached = self._facades.get(spec.slug)
        if cached is not None:
            return cached
        context = GatewayContext(request=request, data_dir=self.data_dir, role=self.role)
        facade = spec.build(context)
        if self.cache_facades:
            with self._lock:
                self._facades.setdefault(spec.slug, facade)
        return facade

    def _finalize(self, reply: GatewayReply, identifier: str) -> GatewayReply:
        """Normalize a facade reply into the gateway envelope."""
        body = dict(reply.body)
        raw_meta = body.get("meta")
        meta = dict(raw_meta) if isinstance(raw_meta, Mapping) else {}
        facade_id = str(meta.get("request_id", ""))
        if facade_id and facade_id != identifier:
            meta.setdefault("facade_request_id", facade_id)
        meta["request_id"] = identifier
        meta.setdefault("version", self.version)
        etag = reply.etag or str(meta.get("etag", ""))
        if not etag:
            etag = etag_for(body.get("data", body))
        meta["etag"] = etag
        if "data" not in body and "error" not in body:
            body = {"data": body}
        status = reply.status
        if status == 400 and _looks_like_validation(body):
            status = 422
        body["meta"] = meta
        return GatewayReply(
            status=status,
            body=body,
            request_id=identifier,
            etag=etag,
            headers=reply.headers,
        )


class GatewayDispatcher:
    """Wrap an existing dispatcher and intercept ``v6:`` methods."""

    def __init__(self, dispatcher: Dispatcher, gateway: V6Gateway | None = None) -> None:
        self.dispatcher = dispatcher
        self.gateway = gateway if gateway is not None else V6Gateway()

    def __call__(self, method: str, body: dict[str, Any]) -> Any:
        if method == "v6" or method.startswith(V6_METHOD_PREFIX):
            return self.gateway.dispatch_method(method, body).envelope()
        return self.dispatcher(method, body)

    def handle(self, method: str, body: dict[str, Any]) -> Any:
        """Alias for ``__call__`` matching the app's ``handle`` convention."""
        return self(method, body)


def install_v6_gateway(
    dispatcher: Dispatcher,
    gateway: V6Gateway | None = None,
) -> GatewayDispatcher:
    """Return a dispatcher with the v6 gateway installed additively.

    Non-v6 methods are delegated to ``dispatcher`` unchanged, so this can wrap
    the app dispatcher without touching its route table.
    """
    return GatewayDispatcher(dispatcher, gateway)


def _request_number(request_id: str) -> int:
    """Return the numeric tail of a request id, or zero."""
    tail = request_id.rsplit("-", 1)[-1]
    return int(tail) if tail.isdigit() else 0


def _looks_like_validation(body: Mapping[str, Any]) -> bool:
    """Return whether an error envelope describes a validation failure."""
    error = body.get("error")
    if not isinstance(error, Mapping):
        return False
    code = str(error.get("code", "")).lower()
    return code.startswith(("invalid", "validation", "malformed", "missing", "required"))
