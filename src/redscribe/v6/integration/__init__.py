"""The v6 integration gateway.

The gateway makes every discovered v6 feature facade reachable through one
stable URL shape (``/api/v6/<slug>/<route>``) or one in-process method shape
(``v6:<slug>:<route>``). Features are discovered from ``redscribe.v6``
subpackages, mapped to kebab-case slugs, and constructed lazily from optional
factories; a feature without a factory is listed as unavailable instead of
breaking the rest of the surface.
"""

from __future__ import annotations

from redscribe.v6.integration.gateway import (
    V6_METHOD_PREFIX,
    V6_PATH_PREFIX,
    GatewayDispatcher,
    V6Gateway,
    gateway_request_from_method,
    install_v6_gateway,
    normalize_slug,
    split_gateway_path,
)
from redscribe.v6.integration.memory import InMemoryDispatcher
from redscribe.v6.integration.registry import (
    DEFAULT_FACTORIES,
    Factory,
    FeatureRegistry,
    FeatureSpec,
    GatewayContext,
    default_registry,
    discover_features,
    slug_for_module,
)
from redscribe.v6.integration.types import (
    CapabilityError,
    ConflictError,
    FeatureUnavailableError,
    GatewayEnvelope,
    GatewayError,
    GatewayReply,
    GatewayRequest,
    UnknownFeatureError,
    UnknownRouteError,
    ValidationError,
    canonical_json,
    etag_for,
)

__all__ = [
    "DEFAULT_FACTORIES",
    "V6_METHOD_PREFIX",
    "V6_PATH_PREFIX",
    "CapabilityError",
    "ConflictError",
    "Factory",
    "FeatureRegistry",
    "FeatureSpec",
    "FeatureUnavailableError",
    "GatewayContext",
    "GatewayDispatcher",
    "GatewayEnvelope",
    "GatewayError",
    "GatewayReply",
    "GatewayRequest",
    "InMemoryDispatcher",
    "UnknownFeatureError",
    "UnknownRouteError",
    "V6Gateway",
    "ValidationError",
    "canonical_json",
    "default_registry",
    "discover_features",
    "etag_for",
    "gateway_request_from_method",
    "install_v6_gateway",
    "normalize_slug",
    "slug_for_module",
    "split_gateway_path",
]
