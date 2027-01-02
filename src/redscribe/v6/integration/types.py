"""Typed request, reply, and error primitives for the v6 gateway.

The gateway speaks one vocabulary regardless of which v6 feature owns the
facade behind it: a :class:`GatewayRequest` goes in, a :class:`GatewayReply`
comes out, and every failure is expressed as a :class:`GatewayError` carrying
an HTTP-ish status and a stable machine-readable code.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

STATUS_OK = 200
STATUS_CREATED = 201
STATUS_BAD_REQUEST = 400
STATUS_FORBIDDEN = 403
STATUS_NOT_FOUND = 404
STATUS_CONFLICT = 409
STATUS_UNPROCESSABLE = 422
STATUS_INTERNAL = 500
STATUS_UNAVAILABLE = 503

METHODS: tuple[str, ...] = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")


@dataclass(frozen=True, slots=True)
class GatewayRequest:
    """One feature request: method, route path, query parameters, and body."""

    method: str = "GET"
    path: str = "/"
    query: Mapping[str, str] = field(default_factory=dict)
    body: Mapping[str, Any] = field(default_factory=dict)
    request_id: str = ""

    def __post_init__(self) -> None:
        method = self.method.strip().upper() or "GET"
        object.__setattr__(self, "method", method)
        object.__setattr__(self, "path", self.path.strip() or "/")
        query = {str(key): str(value) for key, value in self.query.items()}
        object.__setattr__(self, "query", query)
        object.__setattr__(self, "body", dict(self.body))
        object.__setattr__(self, "request_id", self.request_id.strip())

    def payload(self) -> dict[str, Any]:
        """Merge query parameters and body, letting the body win."""
        merged: dict[str, Any] = dict(self.query)
        merged.update(self.body)
        return merged

    def with_path(self, path: str) -> GatewayRequest:
        """Return a copy routed to a different feature-relative path."""
        return GatewayRequest(
            method=self.method,
            path=path,
            query=self.query,
            body=self.body,
            request_id=self.request_id,
        )

    def with_request_id(self, request_id: str) -> GatewayRequest:
        """Return a copy carrying a request id."""
        return GatewayRequest(
            method=self.method,
            path=self.path,
            query=self.query,
            body=self.body,
            request_id=request_id,
        )

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "method": self.method,
            "path": self.path,
            "query": dict(self.query),
            "body": dict(self.body),
            "request_id": self.request_id,
        }


class GatewayEnvelope(dict[str, Any]):
    """A JSON envelope that also carries transport hints.

    It is a plain ``dict`` (so it serializes like any other envelope) with
    ``status``, ``etag``, ``request_id`` and ``headers`` attributes that the
    HTTP layer can read without re-parsing the body.
    """

    def __init__(
        self,
        body: Mapping[str, Any],
        *,
        status: int = STATUS_OK,
        request_id: str = "",
        etag: str = "",
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(dict(body))
        self.status = status
        self.request_id = request_id
        self.etag = etag
        self.headers: dict[str, str] = dict(headers or {})


@dataclass(frozen=True, slots=True)
class GatewayReply:
    """A normalized feature reply with an optional ETag and transport headers."""

    status: int
    body: Mapping[str, Any] = field(default_factory=dict)
    request_id: str = ""
    etag: str = ""
    headers: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not 100 <= self.status <= 599:
            raise ValueError(f"Invalid status: {self.status}")
        if not isinstance(self.body, Mapping):
            raise ValueError("Reply body must be a mapping")
        object.__setattr__(self, "body", dict(self.body))
        object.__setattr__(self, "headers", dict(self.headers))

    @property
    def ok(self) -> bool:
        """Return whether the reply indicates success."""
        return 200 <= self.status < 300

    @property
    def data(self) -> Any:
        """Return the success payload, if any."""
        return self.body.get("data")

    @property
    def error(self) -> dict[str, Any]:
        """Return the error payload, or an empty mapping."""
        value = self.body.get("error")
        return dict(value) if isinstance(value, Mapping) else {}

    @property
    def meta(self) -> dict[str, Any]:
        """Return the envelope metadata, or an empty mapping."""
        value = self.body.get("meta")
        return dict(value) if isinstance(value, Mapping) else {}

    def envelope(self) -> GatewayEnvelope:
        """Return the body as a transport-aware envelope."""
        return GatewayEnvelope(
            self.body,
            status=self.status,
            request_id=self.request_id,
            etag=self.etag,
            headers=self.headers,
        )

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "status": self.status,
            "body": dict(self.body),
            "request_id": self.request_id,
            "etag": self.etag,
        }


class GatewayError(Exception):
    """A gateway failure that maps to a status code and a stable code."""

    status: int = STATUS_INTERNAL
    code: str = "gateway_error"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status: int | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status is not None:
            self.status = status
        self.details: dict[str, Any] = dict(details or {})


class ValidationError(GatewayError):
    """The request or payload was malformed."""

    status = STATUS_UNPROCESSABLE
    code = "validation_failed"


class UnknownFeatureError(GatewayError):
    """No v6 feature is registered under the requested slug."""

    status = STATUS_NOT_FOUND
    code = "unknown_feature"


class UnknownRouteError(GatewayError):
    """The feature exists but the requested route is not part of it."""

    status = STATUS_NOT_FOUND
    code = "unknown_route"


class ConflictError(GatewayError):
    """The request collides with the current state of a resource."""

    status = STATUS_CONFLICT
    code = "conflict"


class CapabilityError(GatewayError):
    """The caller lacks the capability required for the request."""

    status = STATUS_FORBIDDEN
    code = "capability_denied"


class FeatureUnavailableError(GatewayError):
    """The feature is discovered but cannot be constructed right now."""

    status = STATUS_UNAVAILABLE
    code = "feature_unavailable"


def canonical_json(value: object) -> str:
    """Serialize a value to deterministic JSON for hashing."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str, ensure_ascii=False)


def etag_for(value: object) -> str:
    """Return a weak content hash suitable for an ``ETag`` header."""
    digest = hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()[:24]
    return f'W/"{digest}"'
