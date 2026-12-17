"""Typed API facade over the v6 integrations service."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping, Sequence
from typing import Any, TypeGuard

from redscribe.v6.foundation.api import (
    STATUS_BAD_REQUEST,
    STATUS_CONFLICT,
    STATUS_CREATED,
    STATUS_FORBIDDEN,
    STATUS_NOT_FOUND,
    STATUS_OK,
    STATUS_UNPROCESSABLE,
    ApiReply,
)
from redscribe.v6.foundation.types import (
    API_VERSION,
    ApiEnvelope,
    ApiError,
    ApiMeta,
    canonical_json,
)
from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.integrations.service import (
    AdapterDisabledError,
    CapabilityDeniedError,
    ConsentRequiredError,
    DuplicateAdapterError,
    IntegrationsError,
    IntegrationService,
    UnknownAdapterError,
    grant_all,
    handoff_line,
    installation_summary,
)
from redscribe.v6.integrations.storage import StoreError
from redscribe.v6.integrations.types import (
    AdapterCapability,
    ConsentDecision,
    HandoffRequest,
    HandoffResponse,
)
from redscribe.v6.integrations.validation import (
    validate_consent_payload,
    validate_grant_payload,
    validate_invoke_payload,
    validate_manifest_payload,
)

RouteHandler = Callable[[Mapping[str, Any]], object]

ROUTE_LIST = "integrations.list"
ROUTE_GET = "integrations.get"
ROUTE_INSTALL = "integrations.install"
ROUTE_UNINSTALL = "integrations.uninstall"
ROUTE_ENABLE = "integrations.enable"
ROUTE_DISABLE = "integrations.disable"
ROUTE_CONFIGURE = "integrations.configure"
ROUTE_CONSENT = "integrations.consent"
ROUTE_GRANT = "integrations.grant"
ROUTE_REVOKE = "integrations.revoke"
ROUTE_INVOKE = "integrations.invoke"
ROUTE_AUDIT = "integrations.audit"
ROUTE_HEALTH = "integrations.health"
ROUTE_VALIDATE = "integrations.validate"
ROUTE_SNAPSHOT = "integrations.snapshot"

ROUTE_SUMMARIES: dict[str, str] = {
    ROUTE_LIST: "List installed adapters",
    ROUTE_GET: "Read one adapter",
    ROUTE_INSTALL: "Install an adapter manifest",
    ROUTE_UNINSTALL: "Uninstall an adapter",
    ROUTE_ENABLE: "Enable an adapter",
    ROUTE_DISABLE: "Disable an adapter",
    ROUTE_CONFIGURE: "Patch adapter configuration",
    ROUTE_CONSENT: "Record a consent decision",
    ROUTE_GRANT: "Grant one capability",
    ROUTE_REVOKE: "Revoke one capability",
    ROUTE_INVOKE: "Invoke an adapter command",
    ROUTE_AUDIT: "Read the audit log",
    ROUTE_HEALTH: "Integration health report",
    ROUTE_VALIDATE: "Validate integration state",
    ROUTE_SNAPSHOT: "Export an integration snapshot",
}

STATUS_DENIED = STATUS_FORBIDDEN


class IntegrationsApi:
    """A stateless router delegating integration work to a service."""

    def __init__(self, service: IntegrationService, *, version: str = API_VERSION) -> None:
        if not isinstance(service, IntegrationService):
            raise ValueError("IntegrationsApi requires an IntegrationService")
        self.service = service
        self.version = version
        self._counter = 0
        self._routes: dict[str, RouteHandler] = {
            ROUTE_LIST: self._route_list,
            ROUTE_GET: self._route_get,
            ROUTE_INSTALL: self._route_install,
            ROUTE_UNINSTALL: self._route_uninstall,
            ROUTE_ENABLE: self._route_enable,
            ROUTE_DISABLE: self._route_disable,
            ROUTE_CONFIGURE: self._route_configure,
            ROUTE_CONSENT: self._route_consent,
            ROUTE_GRANT: self._route_grant,
            ROUTE_REVOKE: self._route_revoke,
            ROUTE_INVOKE: self._route_invoke,
            ROUTE_AUDIT: self._route_audit,
            ROUTE_HEALTH: self._route_health,
            ROUTE_VALIDATE: self._route_validate,
            ROUTE_SNAPSHOT: self._route_snapshot,
        }

    def routes(self) -> tuple[str, ...]:
        """Return route names in stable order."""
        return tuple(sorted(self._routes))

    def describe(self) -> dict[str, object]:
        """Return a route manifest for clients."""
        return {
            "version": self.version,
            "routes": [
                {"name": name, "summary": ROUTE_SUMMARIES.get(name, "")} for name in self.routes()
            ],
        }

    def next_request_id(self) -> str:
        """Return a monotonic request identifier."""
        self._counter += 1
        return f"ireq-{self._counter:06d}"

    def handle(
        self,
        route: str,
        payload: object | None = None,
        *,
        request_id: str = "",
    ) -> ApiReply:
        """Dispatch one route and always return an envelope reply."""
        identifier = request_id or self.next_request_id()
        if request_id:
            self._counter = max(self._counter, _request_number(request_id))
        handler = self._routes.get(route)
        if handler is None:
            return self.error_reply(
                code="unknown_route",
                message=f"Unknown route: {route}",
                status=STATUS_NOT_FOUND,
                request_id=identifier,
            )
        values: object = {} if payload is None else payload
        if not isinstance(values, Mapping):
            return self.error_reply(
                code="invalid_request",
                message="Payload must be a mapping",
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        try:
            data = handler(values)
        except UnknownAdapterError as error:
            return self.error_reply(
                code=error.code,
                message=str(error),
                status=STATUS_NOT_FOUND,
                request_id=identifier,
            )
        except DuplicateAdapterError as error:
            return self.error_reply(
                code=error.code,
                message=str(error),
                status=STATUS_CONFLICT,
                request_id=identifier,
            )
        except (CapabilityDeniedError, ConsentRequiredError, AdapterDisabledError) as error:
            return self.error_reply(
                code=error.code,
                message=str(error),
                status=STATUS_DENIED,
                request_id=identifier,
                details=error.details,
            )
        except IntegrationsError as error:
            return self.error_reply(
                code=error.code,
                message=str(error),
                status=STATUS_UNPROCESSABLE,
                request_id=identifier,
                details=error.details,
            )
        except StoreError as error:
            return self.error_reply(
                code="storage_error",
                message=str(error),
                status=STATUS_CONFLICT,
                request_id=identifier,
            )
        except KeyError as error:
            return self.error_reply(
                code="not_found",
                message=f"Missing resource: {error.args[0] if error.args else 'unknown'}",
                status=STATUS_NOT_FOUND,
                request_id=identifier,
            )
        except (ValueError, TypeError) as error:
            return self.error_reply(
                code="invalid_request",
                message=str(error),
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        status = STATUS_CREATED if route == ROUTE_INSTALL else STATUS_OK
        page, per_page, total = 1, 50, 0
        if _is_page_data(data):
            page = int(data["page"])
            per_page = int(data["per_page"])
            total = int(data["total"])
            data = data["items"]
        return self.success(
            data,
            request_id=identifier,
            status=status,
            page=page,
            per_page=per_page,
            total=total,
        )

    def success(
        self,
        data: object,
        *,
        request_id: str = "",
        status: int = STATUS_OK,
        page: int = 1,
        per_page: int = 50,
        total: int = 0,
    ) -> ApiReply:
        """Build a success reply with an ETag over the canonical payload."""
        identifier = request_id or self.next_request_id()
        rendered = canonical_json(data)
        etag = _hash_tag(rendered)
        meta = ApiMeta.for_page(identifier, page, per_page, total).with_etag(etag)
        envelope = ApiEnvelope(data=data, meta=meta)
        body: dict[str, object] = envelope.as_dict()
        meta_payload: dict[str, object] = meta.as_dict()
        meta_payload["version"] = self.version
        body["meta"] = meta_payload
        return ApiReply(status=status, body=body)

    def error_reply(
        self,
        *,
        code: str,
        message: str,
        status: int,
        request_id: str = "",
        details: Mapping[str, Any] | None = None,
    ) -> ApiReply:
        """Build an error envelope."""
        identifier = request_id or self.next_request_id()
        error = ApiError(
            code=code,
            message=message,
            details={} if details is None else dict(details),
        )
        meta = ApiMeta(request_id=identifier, version=self.version)
        return ApiReply(
            status=status,
            body={"error": error.as_dict(), "meta": meta.as_dict()},
        )

    def list_adapters(self) -> ApiReply:
        """List installed adapters."""
        return self.handle(ROUTE_LIST)

    def get_adapter(self, adapter_id: str) -> ApiReply:
        """Read one adapter."""
        return self.handle(ROUTE_GET, {"adapter_id": adapter_id})

    def install(
        self, manifest: Mapping[str, Any], config: Mapping[str, Any] | None = None
    ) -> ApiReply:
        """Install an adapter."""
        return self.handle(
            ROUTE_INSTALL,
            {"manifest": manifest, "config": {} if config is None else config},
        )

    def uninstall(self, adapter_id: str) -> ApiReply:
        """Uninstall an adapter."""
        return self.handle(ROUTE_UNINSTALL, {"adapter_id": adapter_id})

    def enable(self, adapter_id: str) -> ApiReply:
        """Enable an adapter."""
        return self.handle(ROUTE_ENABLE, {"adapter_id": adapter_id})

    def disable(self, adapter_id: str) -> ApiReply:
        """Disable an adapter."""
        return self.handle(ROUTE_DISABLE, {"adapter_id": adapter_id})

    def configure(
        self,
        adapter_id: str,
        values: Mapping[str, Any],
        secrets: Mapping[str, str] | None = None,
    ) -> ApiReply:
        """Patch adapter configuration."""
        return self.handle(
            ROUTE_CONFIGURE,
            {
                "adapter_id": adapter_id,
                "config": values,
                "secrets": {} if secrets is None else secrets,
            },
        )

    def consent(
        self,
        adapter_id: str,
        capabilities: list[str],
        decision: str = ConsentDecision.GRANTED.value,
        reason: str = "",
    ) -> ApiReply:
        """Record a consent decision."""
        return self.handle(
            ROUTE_CONSENT,
            {
                "adapter_id": adapter_id,
                "capabilities": capabilities,
                "decision": decision,
                "reason": reason,
            },
        )

    def grant(self, adapter_id: str, capability: str, consent_id: str = "") -> ApiReply:
        """Grant one capability."""
        return self.handle(
            ROUTE_GRANT,
            {"adapter_id": adapter_id, "capability": capability, "consent_id": consent_id},
        )

    def revoke(self, adapter_id: str, capability: str, reason: str = "") -> ApiReply:
        """Revoke one capability."""
        return self.handle(
            ROUTE_REVOKE,
            {"adapter_id": adapter_id, "capability": capability, "reason": reason},
        )

    def invoke(
        self,
        adapter_id: str,
        command_id: str,
        payload: Mapping[str, Any],
        config: Mapping[str, Any] | None = None,
    ) -> ApiReply:
        """Invoke an adapter command."""
        return self.handle(
            ROUTE_INVOKE,
            {
                "adapter_id": adapter_id,
                "command_id": command_id,
                "payload": payload,
                "config": {} if config is None else config,
            },
        )

    def invoke_handoff(self, request: HandoffRequest) -> ApiReply:
        """Invoke a pre-built handoff request."""
        return self.handle(
            ROUTE_INVOKE,
            {
                "request_id": request.request_id,
                "adapter_id": request.adapter_id,
                "command_id": request.command_id,
                "payload": dict(request.payload),
                "config": dict(request.config),
            },
        )

    def audit(self, adapter_id: str = "", limit: int = 50) -> ApiReply:
        """Read the audit log."""
        return self.handle(ROUTE_AUDIT, {"adapter_id": adapter_id, "limit": limit})

    def health(self) -> ApiReply:
        """Return the health report."""
        return self.handle(ROUTE_HEALTH)

    def validate(self) -> ApiReply:
        """Validate integration state."""
        return self.handle(ROUTE_VALIDATE)

    def snapshot(self) -> ApiReply:
        """Export an integration snapshot."""
        return self.handle(ROUTE_SNAPSHOT)

    def _route_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        """List route implementation."""
        enabled = values.get("enabled")
        capability = values.get("capability")
        installations = self.service.registry.all()
        if enabled is not None:
            if not isinstance(enabled, bool):
                raise ValueError("enabled must be a boolean")
            installations = tuple(entry for entry in installations if entry.enabled is enabled)
        if capability is not None:
            parsed = AdapterCapability.parse(str(capability))
            installations = tuple(
                entry for entry in installations if parsed in entry.manifest.capabilities
            )
        items = [installation_summary(entry) for entry in installations]
        return self._page_data(items, 1, max(1, len(items)), len(items))

    def _route_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Get route implementation."""
        adapter_id = _require_text(values, "adapter_id")
        installation = self.service.registry.require(adapter_id)
        return {
            "installation": installation_summary(installation),
            "capabilities": self.service.broker.summary(adapter_id),
            "handlers": [
                command_id
                for command_id in installation.manifest.command_ids
                if self.service.runtime.handler(adapter_id, command_id) is not None
            ],
        }

    def _route_install(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Install route implementation."""
        manifest = values.get("manifest")
        if not isinstance(manifest, Mapping):
            raise ValueError("manifest must be a mapping")
        structural = validate_manifest_payload(manifest)
        if not structural.ok:
            raise IntegrationsError(
                _first_message(structural),
                code="invalid_manifest",
                details={"issues": [entry.as_dict() for entry in structural.issues]},
            )
        config = values.get("config", {})
        secrets = values.get("secrets", {})
        if not isinstance(config, Mapping):
            raise ValueError("config must be a mapping")
        if not isinstance(secrets, Mapping):
            raise ValueError("secrets must be a mapping")
        installation = self.service.install(manifest, config=config, secrets=secrets)
        return {"installation": installation_summary(installation)}

    def _route_uninstall(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Uninstall route implementation."""
        adapter_id = _require_text(values, "adapter_id")
        removed = self.service.uninstall(adapter_id)
        if not removed:
            raise UnknownAdapterError(adapter_id)
        return {"adapter_id": adapter_id, "deleted": True}

    def _route_enable(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Enable route implementation."""
        adapter_id = _require_text(values, "adapter_id")
        installation = self.service.registry.enable(adapter_id)
        return {"installation": installation_summary(installation)}

    def _route_disable(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Disable route implementation."""
        adapter_id = _require_text(values, "adapter_id")
        installation = self.service.registry.disable(adapter_id)
        return {"installation": installation_summary(installation)}

    def _route_configure(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Configure route implementation."""
        adapter_id = _require_text(values, "adapter_id")
        config = values.get("config", {})
        secrets = values.get("secrets", {})
        if not isinstance(config, Mapping):
            raise ValueError("config must be a mapping")
        if not isinstance(secrets, Mapping):
            raise ValueError("secrets must be a mapping")
        installation = self.service.registry.configure(adapter_id, config, secrets=secrets)
        return {"installation": installation_summary(installation)}

    def _route_consent(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Consent route implementation."""
        report = validate_consent_payload(values)
        if not report.ok:
            raise IntegrationsError(
                _first_message(report),
                code="invalid_consent",
                details={"issues": [entry.as_dict() for entry in report.issues]},
            )
        adapter_id = _require_text(values, "adapter_id")
        capabilities = values.get("capabilities", ())
        if not isinstance(capabilities, (list, tuple)):
            raise ValueError("capabilities must be a sequence")
        record, grants = self.service.consent(
            adapter_id,
            [str(entry) for entry in capabilities],
            str(values.get("decision", ConsentDecision.GRANTED.value)),
            str(values.get("reason", "")),
        )
        return {
            "consent": record.as_dict(),
            "grants": [entry.as_dict() for entry in grants],
            "capabilities": self.service.broker.summary(adapter_id),
        }

    def _route_grant(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Grant route implementation."""
        report = validate_grant_payload(values)
        if not report.ok:
            raise IntegrationsError(
                _first_message(report),
                code="invalid_grant",
                details={"issues": [entry.as_dict() for entry in report.issues]},
            )
        adapter_id = _require_text(values, "adapter_id")
        capability = _require_text(values, "capability")
        record = self.service.grant(adapter_id, capability, str(values.get("consent_id", "")))
        return {"grant": record.as_dict(), "capabilities": self.service.broker.summary(adapter_id)}

    def _route_revoke(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Revoke route implementation."""
        adapter_id = _require_text(values, "adapter_id")
        capability = _require_text(values, "capability")
        revoked = self.service.revoke(adapter_id, capability, str(values.get("reason", "")))
        return {
            "adapter_id": adapter_id,
            "capability": capability,
            "revoked": revoked,
            "capabilities": self.service.broker.summary(adapter_id),
        }

    def _route_invoke(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Invoke route implementation."""
        report = validate_invoke_payload(values)
        if not report.ok:
            raise IntegrationsError(
                _first_message(report),
                code="invalid_invoke",
                details={"issues": [entry.as_dict() for entry in report.issues]},
            )
        adapter_id = _require_text(values, "adapter_id")
        command_id = _require_text(values, "command_id")
        payload = values.get("payload", {})
        config = values.get("config", {})
        if not isinstance(payload, Mapping) or not isinstance(config, Mapping):
            raise ValueError("payload and config must be mappings")
        request: dict[str, Any] = {
            "adapter_id": adapter_id,
            "command_id": command_id,
            "payload": dict(payload),
            "config": dict(config),
        }
        if values.get("request_id"):
            request["request_id"] = str(values["request_id"])
        response = self.service.invoke(request)
        return {
            "response": response.as_dict(),
            "line": handoff_line(response),
        }

    def _route_audit(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Audit route implementation."""
        adapter_id = values.get("adapter_id")
        limit = values.get("limit", 50)
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 0:
            raise ValueError("limit must be a non-negative integer")
        entries = self.service.audit(
            None if adapter_id in (None, "") else str(adapter_id),
            limit=limit,
        )
        items = [entry.as_dict() for entry in entries]
        return self._page_data(items, 1, max(1, limit), len(items))

    def _route_health(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Health route implementation."""
        return self.service.health_report()

    def _route_validate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Validate route implementation."""
        return self.service.validate().as_dict()

    def _route_snapshot(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Snapshot route implementation."""
        return self.service.snapshot()

    def _page_data(
        self,
        items: Sequence[object],
        page: int,
        per_page: int,
        total: int,
    ) -> dict[str, object]:
        """Build paginated route data with metadata in reserved keys."""
        return {"items": list(items), "page": page, "per_page": per_page, "total": total}

    def reply_for(
        self,
        data: object,
        *,
        request_id: str = "",
        status: int = STATUS_OK,
    ) -> ApiReply:
        """Build a reply using pagination hints carried in route data."""
        if _is_page_data(data):
            return self.success(
                data["items"],
                request_id=request_id,
                status=status,
                page=int(data["page"]),
                per_page=int(data["per_page"]),
                total=int(data["total"]),
            )
        return self.success(data, request_id=request_id, status=status)


def _is_page_data(value: object) -> TypeGuard[Mapping[str, Any]]:
    """Return whether a route result carries pagination metadata."""
    return isinstance(value, Mapping) and {"items", "page", "per_page", "total"} <= set(value)


def _request_number(request_id: str) -> int:
    """Return the numeric component of a request id."""
    tail = request_id.rsplit("-", 1)[-1]
    return int(tail) if tail.isdigit() else 0


def _require_text(values: Mapping[str, Any], key: str) -> str:
    """Read a required non-blank string from a payload."""
    raw = values.get(key)
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"{key} must be a non-empty string")
    return raw.strip()


def _first_message(report: ValidationReport) -> str:
    """Return the first issue message of a report."""
    first = report.first()
    return "Validation failed" if first is None else first.message


def _hash_tag(text: str) -> str:
    """Build a short entity tag for a payload."""
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]
    return f'W/"{digest}"'


def api_error_from_report(
    api: IntegrationsApi,
    report: ValidationReport,
    *,
    status: int = STATUS_BAD_REQUEST,
    request_id: str = "",
) -> ApiReply:
    """Convert a validation report into an error reply."""
    first = report.first()
    return api.error_reply(
        code="validation_failed" if first is None else first.code,
        message="Validation failed" if first is None else first.message,
        status=status,
        request_id=request_id,
        details={"issues": [entry.as_dict() for entry in report.issues]},
    )


def handoff_payload(reply: ApiReply) -> HandoffResponse | None:
    """Extract a handoff response from an invoke reply."""
    data = reply.data()
    if not isinstance(data, Mapping):
        return None
    raw = data.get("response")
    if not isinstance(raw, Mapping):
        return None
    return HandoffResponse.from_dict(raw)


def consent_grants(reply: ApiReply) -> tuple[dict[str, Any], ...]:
    """Extract grant records from a consent reply."""
    data = reply.data()
    if not isinstance(data, Mapping):
        return ()
    grants = data.get("grants", ())
    if not isinstance(grants, (list, tuple)):
        return ()
    return tuple(dict(entry) for entry in grants if isinstance(entry, Mapping))


def audit_entries(reply: ApiReply) -> tuple[dict[str, Any], ...]:
    """Extract audit entries from an audit reply."""
    data = reply.data()
    if not isinstance(data, (list, tuple)):
        return ()
    return tuple(dict(entry) for entry in data if isinstance(entry, Mapping))


def grant_examples(api: IntegrationsApi, adapter_id: str) -> ApiReply:
    """Grant every capability of an installed example through the API."""
    grants = grant_all(api.service, adapter_id)
    return api.success(
        {
            "adapter_id": adapter_id,
            "grants": [entry.as_dict() for entry in grants],
        }
    )
