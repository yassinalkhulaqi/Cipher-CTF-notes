"""A self-contained in-memory dispatcher for tests and CLI use.

It mirrors the callable contract of the app dispatcher (``method`` plus a JSON
body) without needing a vault, an HTTP server, or a token. ``v6:`` methods are
routed through a :class:`~redscribe.v6.integration.gateway.V6Gateway`; any
other method can be registered as a plain handler.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from redscribe.v6.integration.gateway import V6Gateway
from redscribe.v6.integration.types import GatewayEnvelope

Handler = Callable[[dict[str, Any]], Any]


class InMemoryDispatcher:
    """A dispatcher backed by a gateway and a dictionary of handlers."""

    def __init__(
        self,
        gateway: V6Gateway | None = None,
        handlers: Mapping[str, Handler] | None = None,
    ) -> None:
        self.gateway = gateway if gateway is not None else V6Gateway()
        self._handlers: dict[str, Handler] = dict(handlers or {})

    def register(self, method: str, handler: Handler) -> None:
        """Register a non-v6 method handler."""
        self._handlers[method] = handler

    def handle(self, method: str, body: dict[str, Any] | None = None) -> Any:
        """Dispatch a v6 method through the gateway or a registered handler."""
        payload = dict(body or {})
        if method == "v6" or method.startswith("v6:"):
            envelope: GatewayEnvelope = self.gateway.dispatch_method(method, payload).envelope()
            return envelope
        handler = self._handlers.get(method)
        if handler is None:
            raise KeyError(f"Unknown method: {method}")
        return handler(payload)

    def __call__(self, method: str, body: dict[str, Any] | None = None) -> Any:
        return self.handle(method, body)
