"""Integration services: capability broker, adapter registry and handoff runtime.

The framework is deliberately inert. Installing an adapter only records a
manifest; capabilities are brokered behind explicit consent records; and data
moves through registered pure Python handlers with validated input and output
schemas. Nothing here spawns processes, opens sockets or touches the clock.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue, canonical_json
from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.integrations.storage import IntegrationStore, StoreError
from redscribe.v6.integrations.types import (
    PROTOCOL_VERSION,
    AdapterCapability,
    AdapterCommand,
    AdapterInstallation,
    AdapterManifest,
    AdapterSummary,
    AuditAction,
    AuditEntry,
    AuditOutcome,
    CapabilityDecision,
    ConfigField,
    ConsentDecision,
    ConsentRecord,
    FieldType,
    GrantRecord,
    HandoffRequest,
    HandoffResponse,
    HandoffStatus,
    SchemaField,
    SchemaSpec,
    SemanticVersion,
    VersionRange,
    capability_rank,
    capability_values,
    describe_capabilities,
    redact_value,
    requires_consent,
    sorted_capabilities,
)
from redscribe.v6.integrations.validation import (
    command_schema,
    describe_report,
    redact_config,
    resolve_config,
    split_secrets,
    validate_config_values,
    validate_invoke_payload,
    validate_manifest,
    validate_manifest_payload,
    validate_schema_value,
)

Handler = Callable[[Mapping[str, Any], Mapping[str, Any]], object]
Catalog = Callable[[str], "frozenset[AdapterCapability] | None"]

CODE_UNKNOWN_ADAPTER = "unknown_adapter"
CODE_DUPLICATE_ADAPTER = "duplicate_adapter"
CODE_CAPABILITY_DENIED = "capability_denied"
CODE_CONSENT_REQUIRED = "consent_required"
CODE_ADAPTER_DISABLED = "adapter_disabled"
CODE_HANDLER_MISSING = "handler_missing"
CODE_HANDOFF_FAILED = "handoff_failed"
CODE_INVALID_REQUEST = "invalid_request"
CODE_INVALID_MANIFEST = "invalid_manifest"
CODE_INVALID_CONFIG = "invalid_config"


class IntegrationsError(RuntimeError):
    """Base class for integration failures carrying a stable code."""

    code = "integrations_error"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        if code is not None:
            self.code = code
        self.details: dict[str, Any] = {} if details is None else dict(details)


class UnknownAdapterError(IntegrationsError, KeyError):
    """Raised when an adapter id is not installed."""

    code = CODE_UNKNOWN_ADAPTER

    def __init__(self, adapter_id: str) -> None:
        super().__init__(f"Unknown adapter: {adapter_id}", code=CODE_UNKNOWN_ADAPTER)
        self.adapter_id = adapter_id


class DuplicateAdapterError(IntegrationsError):
    """Raised when installing an adapter that already exists."""

    code = CODE_DUPLICATE_ADAPTER

    def __init__(self, adapter_id: str) -> None:
        super().__init__(
            f"Adapter already installed: {adapter_id}",
            code=CODE_DUPLICATE_ADAPTER,
        )
        self.adapter_id = adapter_id


class CapabilityDeniedError(IntegrationsError):
    """Raised when a capability check fails."""

    code = CODE_CAPABILITY_DENIED

    def __init__(self, adapter_id: str, capability: AdapterCapability, reason: str) -> None:
        super().__init__(
            f"Capability {capability.value} denied for {adapter_id}: {reason}",
            code=CODE_CAPABILITY_DENIED,
            details={"adapter_id": adapter_id, "capability": capability.value},
        )


class ConsentRequiredError(IntegrationsError):
    """Raised when a grant has no covering consent record."""

    code = CODE_CONSENT_REQUIRED

    def __init__(self, adapter_id: str, capability: AdapterCapability) -> None:
        super().__init__(
            f"Explicit consent is required before granting {capability.value} to {adapter_id}",
            code=CODE_CONSENT_REQUIRED,
            details={"adapter_id": adapter_id, "capability": capability.value},
        )


class AdapterDisabledError(IntegrationsError):
    """Raised when invoking a disabled adapter."""

    code = CODE_ADAPTER_DISABLED

    def __init__(self, adapter_id: str) -> None:
        super().__init__(f"Adapter is disabled: {adapter_id}", code=CODE_ADAPTER_DISABLED)


class HandoffError(IntegrationsError):
    """Raised when a handoff cannot be dispatched at all."""

    code = CODE_HANDOFF_FAILED


def _report_details(report: ValidationReport) -> dict[str, Any]:
    """Render a validation report into error details."""
    return {"issues": [entry.as_dict() for entry in report.issues]}


class CapabilityBroker:
    """Grants adapter capabilities behind explicit, auditable user consent."""

    def __init__(self, store: IntegrationStore, catalog: Catalog | None = None) -> None:
        self.store = store
        self.catalog = catalog

    def _requested(self, adapter_id: str) -> frozenset[AdapterCapability] | None:
        """Return the capabilities an adapter declared, when known."""
        if self.catalog is None:
            return None
        return self.catalog(adapter_id)

    def _require_known(self, adapter_id: str) -> frozenset[AdapterCapability]:
        """Return declared capabilities or raise for unknown adapters."""
        requested = self._requested(adapter_id)
        if requested is None:
            raise UnknownAdapterError(adapter_id)
        return requested

    def _check_least_privilege(
        self,
        adapter_id: str,
        capabilities: Iterable[AdapterCapability],
    ) -> tuple[AdapterCapability, ...]:
        """Reject capabilities the adapter never requested."""
        requested = self._require_known(adapter_id)
        values = tuple(capabilities)
        extra = [entry for entry in values if entry not in requested]
        if extra:
            raise CapabilityDeniedError(
                adapter_id,
                extra[0],
                f"Adapter did not request {describe_capabilities(extra)}",
            )
        return values

    def record_consent(
        self,
        adapter_id: str,
        capabilities: Iterable[AdapterCapability | str],
        decision: ConsentDecision | str = ConsentDecision.GRANTED,
        reason: str = "",
    ) -> ConsentRecord:
        """Record an explicit consent decision without granting capabilities."""
        parsed = sorted_capabilities(AdapterCapability.parse(entry) for entry in capabilities)
        if not parsed:
            raise IntegrationsError(
                "Consent must cover at least one capability",
                code=CODE_INVALID_REQUEST,
            )
        self._check_least_privilege(adapter_id, parsed)
        resolved = ConsentDecision.parse(decision)
        record = ConsentRecord(
            consent_id=self.store.next_consent_id(),
            adapter_id=adapter_id,
            capabilities=frozenset(parsed),
            decision=resolved,
            reason=reason,
            sequence=self.store.next_sequence(),
            revision=1,
        )
        self.store.record_consent(record)
        action = {
            ConsentDecision.GRANTED: AuditAction.CONSENT_GRANTED,
            ConsentDecision.DENIED: AuditAction.CONSENT_DENIED,
            ConsentDecision.REVOKED: AuditAction.CONSENT_REVOKED,
        }[resolved]
        outcome = AuditOutcome.OK if resolved is ConsentDecision.GRANTED else AuditOutcome.DENIED
        self.store.append_audit(
            action,
            outcome=outcome,
            adapter_id=adapter_id,
            message=reason,
            fields={"consent_id": record.consent_id, "capabilities": capability_values(parsed)},
        )
        return record

    def apply_consent(
        self,
        adapter_id: str,
        capabilities: Iterable[AdapterCapability | str],
        decision: ConsentDecision | str = ConsentDecision.GRANTED,
        reason: str = "",
    ) -> tuple[ConsentRecord, tuple[GrantRecord, ...]]:
        """Record consent and materialize grants or revocations for it."""
        parsed = tuple(AdapterCapability.parse(entry) for entry in capabilities)
        record = self.record_consent(adapter_id, parsed, decision, reason)
        resolved = ConsentDecision.parse(decision)
        changes: list[GrantRecord] = []
        if resolved is ConsentDecision.GRANTED:
            for capability in sorted(parsed, key=lambda entry: entry.value):
                changes.append(self.grant(adapter_id, capability, record.consent_id))
        else:
            for capability in sorted(parsed, key=lambda entry: entry.value):
                if self.revoke(adapter_id, capability, reason=reason):
                    changes.append(
                        GrantRecord(
                            adapter_id=adapter_id,
                            capability=capability,
                            granted=False,
                            consent_id=record.consent_id,
                            sequence=self.store.next_sequence(),
                            revision=self.store.next_grant_revision(),
                        )
                    )
        return record, tuple(changes)

    def grant(
        self,
        adapter_id: str,
        capability: AdapterCapability | str,
        consent_id: str = "",
    ) -> GrantRecord:
        """Grant one capability backed by a granted consent record."""
        parsed = AdapterCapability.parse(capability)
        self._check_least_privilege(adapter_id, (parsed,))
        consent = (
            self.store.latest_consent(adapter_id, parsed)
            if not consent_id
            else next(
                (
                    entry
                    for entry in self.store.consents(adapter_id)
                    if entry.consent_id == consent_id
                ),
                None,
            )
        )
        if consent is None or not consent.covers(parsed):
            raise ConsentRequiredError(adapter_id, parsed)
        if consent.decision is not ConsentDecision.GRANTED:
            raise ConsentRequiredError(adapter_id, parsed)
        previous = self.store.get_grant(adapter_id, parsed)
        record = GrantRecord(
            adapter_id=adapter_id,
            capability=parsed,
            granted=True,
            consent_id=consent.consent_id,
            sequence=self.store.next_sequence(),
            revision=1 if previous is None else previous.revision + 1,
        )
        self.store.put_grant(record)
        self.store.append_audit(
            AuditAction.GRANT,
            outcome=AuditOutcome.OK,
            adapter_id=adapter_id,
            fields={
                "capability": parsed.value,
                "consent_id": consent.consent_id,
                "revision": record.revision,
            },
        )
        return record

    def revoke(
        self,
        adapter_id: str,
        capability: AdapterCapability | str,
        reason: str = "",
    ) -> bool:
        """Revoke a granted capability."""
        parsed = AdapterCapability.parse(capability)
        existing = self.store.get_grant(adapter_id, parsed)
        if existing is None or not existing.granted:
            return False
        self.store.remove_grant(adapter_id, parsed)
        self.store.append_audit(
            AuditAction.REVOKE,
            outcome=AuditOutcome.INFO,
            adapter_id=adapter_id,
            message=reason,
            fields={"capability": parsed.value, "consent_id": existing.consent_id},
        )
        return True

    def revoke_all(self, adapter_id: str, reason: str = "") -> tuple[AdapterCapability, ...]:
        """Revoke every granted capability of an adapter."""
        revoked: list[AdapterCapability] = []
        for entry in self.store.grants(adapter_id):
            if entry.granted and self.revoke(adapter_id, entry.capability, reason):
                revoked.append(entry.capability)
        return tuple(revoked)

    def check(
        self,
        adapter_id: str,
        capability: AdapterCapability | str,
    ) -> CapabilityDecision:
        """Return whether one capability is currently granted."""
        parsed = AdapterCapability.parse(capability)
        if self._requested(adapter_id) is None:
            return CapabilityDecision(
                adapter_id=adapter_id,
                capability=parsed,
                allowed=False,
                reason="Adapter is not installed",
            )
        grant = self.store.get_grant(adapter_id, parsed)
        if grant is None or not grant.granted:
            return CapabilityDecision(
                adapter_id=adapter_id,
                capability=parsed,
                allowed=False,
                reason="No active grant",
            )
        latest = self.store.latest_consent(adapter_id, parsed)
        if latest is None or latest.decision is not ConsentDecision.GRANTED:
            return CapabilityDecision(
                adapter_id=adapter_id,
                capability=parsed,
                allowed=False,
                reason="Consent is no longer granted",
            )
        if not latest.covers(parsed):
            return CapabilityDecision(
                adapter_id=adapter_id,
                capability=parsed,
                allowed=False,
                reason="Latest consent does not cover capability",
            )
        return CapabilityDecision(
            adapter_id=adapter_id,
            capability=parsed,
            allowed=True,
            reason="Granted",
            consent_id=latest.consent_id,
        )

    def check_all(
        self,
        adapter_id: str,
        capabilities: Iterable[AdapterCapability | str],
    ) -> tuple[CapabilityDecision, ...]:
        """Check several capabilities at once."""
        return tuple(self.check(adapter_id, entry) for entry in capabilities)

    def granted(self, adapter_id: str) -> frozenset[AdapterCapability]:
        """Return the capabilities currently granted to an adapter."""
        return frozenset(
            entry.capability
            for entry in self.store.grants(adapter_id)
            if entry.granted and self.check(adapter_id, entry.capability).allowed
        )

    def pending(self, adapter_id: str) -> frozenset[AdapterCapability]:
        """Return declared capabilities that are not granted yet."""
        requested = self._requested(adapter_id) or frozenset()
        return frozenset(requested) - self.granted(adapter_id)

    def consents(self, adapter_id: str | None = None) -> tuple[ConsentRecord, ...]:
        """Return recorded consents."""
        return self.store.consents(adapter_id)

    def grants(self, adapter_id: str | None = None) -> tuple[GrantRecord, ...]:
        """Return recorded grants."""
        return self.store.grants(adapter_id)

    def summary(self, adapter_id: str) -> dict[str, object]:
        """Return a deterministic capability summary for one adapter."""
        requested = self._requested(adapter_id) or frozenset()
        granted = self.granted(adapter_id)
        latest = self.store.latest_consent(adapter_id)
        return {
            "adapter_id": adapter_id,
            "requested": capability_values(requested),
            "granted": capability_values(granted),
            "pending": capability_values(frozenset(requested) - granted),
            "requires_consent": requires_consent(requested),
            "latest_consent": None if latest is None else latest.as_dict(),
        }


class AdapterRegistry:
    """Installs, configures and enables adapters with revision tracking."""

    def __init__(self, store: IntegrationStore) -> None:
        self.store = store

    def install(
        self,
        manifest: AdapterManifest | Mapping[str, Any],
        *,
        config: Mapping[str, Any] | None = None,
        secrets: Mapping[str, str] | None = None,
        enable: bool = True,
    ) -> AdapterInstallation:
        """Install an adapter manifest and optionally its configuration."""
        resolved = self._coerce_manifest(manifest)
        if self.store.get_installation(resolved.id) is not None:
            raise DuplicateAdapterError(resolved.id)
        values = {} if config is None else dict(config)
        secret_values = {} if secrets is None else dict(secrets)
        merged = {**values, **secret_values}
        public, secret_map = split_secrets(merged, resolved.config_fields)
        report = validate_config_values(public, resolved.config_fields)
        for name in secret_map:
            entry = resolved.config_field(name)
            if entry is None:
                report.error(
                    "unknown_field",
                    f"Unknown config field: {name}",
                    f"config.{name}",
                )
        for entry in resolved.config_fields:
            if entry.is_secret and entry.required and entry.name not in secret_map:
                report.error(
                    "missing_field",
                    f"Missing secret config value: {entry.name}",
                    f"config.{entry.name}",
                )
        if not report.ok:
            raise IntegrationsError(
                describe_report(report),
                code=CODE_INVALID_CONFIG,
                details=_report_details(report),
            )
        self.store.put_manifest(resolved)
        for name, value in secret_map.items():
            self.store.set_secret(resolved.id, name, value)
        installation = AdapterInstallation(
            adapter_id=resolved.id,
            manifest=resolved,
            enabled=enable,
            revision=1,
            installed_sequence=self.store.next_sequence(),
            config=public,
            secret_refs=tuple(sorted(secret_map)),
        )
        self.store.put_installation(installation)
        self.store.append_audit(
            AuditAction.INSTALL,
            outcome=AuditOutcome.OK,
            adapter_id=resolved.id,
            fields={
                "version": str(resolved.version),
                "capabilities": [entry.value for entry in resolved.capability_values],
                "config": redact_config(merged, resolved.config_fields),
                "enabled": enable,
            },
        )
        return installation

    def _coerce_manifest(
        self,
        manifest: AdapterManifest | Mapping[str, Any],
    ) -> AdapterManifest:
        """Validate and normalize a manifest input."""
        if isinstance(manifest, AdapterManifest):
            report = validate_manifest(manifest)
            if report.errors:
                raise IntegrationsError(
                    describe_report(report),
                    code=CODE_INVALID_MANIFEST,
                    details=_report_details(report),
                )
            return manifest
        if not isinstance(manifest, Mapping):
            raise IntegrationsError(
                "Manifest must be a mapping or AdapterManifest",
                code=CODE_INVALID_MANIFEST,
            )
        structural = validate_manifest_payload(manifest)
        if not structural.ok:
            raise IntegrationsError(
                describe_report(structural),
                code=CODE_INVALID_MANIFEST,
                details=_report_details(structural),
            )
        try:
            candidate = AdapterManifest.from_dict(manifest)
        except (ValueError, TypeError, KeyError) as error:
            raise IntegrationsError(str(error), code=CODE_INVALID_MANIFEST) from error
        report = validate_manifest(candidate)
        if report.errors:
            raise IntegrationsError(
                describe_report(report),
                code=CODE_INVALID_MANIFEST,
                details=_report_details(report),
            )
        return candidate

    def uninstall(self, adapter_id: str) -> bool:
        """Remove an adapter, its manifest and its stored secrets."""
        installation = self.store.get_installation(adapter_id)
        if installation is None:
            return False
        self.store.remove_installation(adapter_id)
        self.store.remove_manifest(adapter_id)
        self.store.drop_secret(adapter_id)
        self.store.append_audit(
            AuditAction.UNINSTALL,
            outcome=AuditOutcome.INFO,
            adapter_id=adapter_id,
            fields={"revision": installation.revision},
        )
        return True

    def enable(self, adapter_id: str) -> AdapterInstallation:
        """Enable an installed adapter."""
        return self._set_enabled(adapter_id, True)

    def disable(self, adapter_id: str) -> AdapterInstallation:
        """Disable an installed adapter without uninstalling it."""
        return self._set_enabled(adapter_id, False)

    def _set_enabled(self, adapter_id: str, enabled: bool) -> AdapterInstallation:
        installation = self.require(adapter_id)
        if installation.enabled is enabled:
            return installation
        updated = installation.bumped(enabled=enabled)
        self.store.put_installation(updated)
        self.store.append_audit(
            AuditAction.ENABLE if enabled else AuditAction.DISABLE,
            outcome=AuditOutcome.INFO,
            adapter_id=adapter_id,
            fields={"revision": updated.revision},
        )
        return updated

    def configure(
        self,
        adapter_id: str,
        values: Mapping[str, Any],
        *,
        secrets: Mapping[str, str] | None = None,
    ) -> AdapterInstallation:
        """Patch configuration values and secrets with validation."""
        installation = self.require(adapter_id)
        manifest = installation.manifest
        secret_values = {} if secrets is None else dict(secrets)
        merged = {**installation.config, **values}
        report = validate_config_values(merged, manifest.config_fields)
        for name in secret_values:
            if manifest.config_field(name) is None:
                report.error("unknown_field", f"Unknown config field: {name}", f"config.{name}")
        if not report.ok:
            raise IntegrationsError(
                describe_report(report),
                code=CODE_INVALID_CONFIG,
                details=_report_details(report),
            )
        public, secret_map = split_secrets(merged, manifest.config_fields)
        for name, value in secret_map.items():
            self.store.set_secret(adapter_id, name, value)
        for name, value in secret_values.items():
            self.store.set_secret(adapter_id, name, value)
        updated = installation.bumped(
            config=public,
            secret_refs=tuple(sorted(set(installation.secret_refs) | set(secret_values))),
        )
        self.store.put_installation(updated)
        self.store.append_audit(
            AuditAction.CONFIGURE,
            outcome=AuditOutcome.INFO,
            adapter_id=adapter_id,
            fields={
                "revision": updated.revision,
                "config": redact_config({**public, **secret_values}, manifest.config_fields),
            },
        )
        return updated

    def get(self, adapter_id: str) -> AdapterInstallation | None:
        """Return an installation by id."""
        return self.store.get_installation(adapter_id)

    def require(self, adapter_id: str) -> AdapterInstallation:
        """Return an installation or raise."""
        installation = self.get(adapter_id)
        if installation is None:
            raise UnknownAdapterError(adapter_id)
        return installation

    def all(self) -> tuple[AdapterInstallation, ...]:
        """Return every installation in identifier order."""
        return self.store.installations()

    def enabled(self) -> tuple[AdapterInstallation, ...]:
        """Return enabled installations."""
        return tuple(entry for entry in self.all() if entry.enabled)

    def by_capability(
        self,
        capability: AdapterCapability | str,
    ) -> tuple[AdapterInstallation, ...]:
        """Return installations whose manifest requests a capability."""
        parsed = AdapterCapability.parse(capability)
        return tuple(entry for entry in self.all() if parsed in entry.manifest.capabilities)

    def manifest(self, adapter_id: str) -> AdapterManifest | None:
        """Return the manifest of an installed adapter."""
        installation = self.get(adapter_id)
        return None if installation is None else installation.manifest

    def requested_capabilities(self, adapter_id: str) -> frozenset[AdapterCapability] | None:
        """Return declared capabilities for the broker catalog."""
        manifest = self.manifest(adapter_id)
        return None if manifest is None else frozenset(manifest.capabilities)

    def summaries(self) -> tuple[AdapterSummary, ...]:
        """Return gallery cards for every installation."""
        return tuple(AdapterSummary.from_installation(entry) for entry in self.all())

    def revision(self, adapter_id: str) -> int:
        """Return the current revision of an adapter."""
        return self.require(adapter_id).revision

    def count(self) -> int:
        """Return the number of installed adapters."""
        return len(self.all())

    def enable_all(self) -> tuple[AdapterInstallation, ...]:
        """Enable every installed adapter."""
        return tuple(self.enable(entry.adapter_id) for entry in self.all())


class AdapterRuntime:
    """Dispatches validated handoff requests to registered pure handlers."""

    def __init__(
        self,
        registry: AdapterRegistry,
        broker: CapabilityBroker,
        store: IntegrationStore,
    ) -> None:
        self.registry = registry
        self.broker = broker
        self.store = store
        self._handlers: dict[tuple[str, str], Handler] = {}

    def register(self, adapter_id: str, command_id: str, handler: Handler) -> Handler:
        """Bind a command to a pure handler after checking the manifest."""
        installation = self.registry.require(adapter_id)
        if installation.manifest.command(command_id) is None:
            raise IntegrationsError(
                f"Adapter {adapter_id} has no command {command_id}",
                code=CODE_INVALID_REQUEST,
            )
        if not callable(handler):
            raise IntegrationsError("Handler must be callable", code=CODE_INVALID_REQUEST)
        self._handlers[(adapter_id, command_id)] = handler
        return handler

    def unregister(self, adapter_id: str, command_id: str) -> bool:
        """Remove a handler binding."""
        return self._handlers.pop((adapter_id, command_id), None) is not None

    def handlers(self) -> tuple[str, ...]:
        """Return registered handler keys as ``adapter:command``."""
        return tuple(f"{adapter}:{command}" for adapter, command in sorted(self._handlers))

    def handler(self, adapter_id: str, command_id: str) -> Handler | None:
        """Return a registered handler."""
        return self._handlers.get((adapter_id, command_id))

    def missing_handlers(self) -> tuple[str, ...]:
        """Return commands of enabled adapters without a bound handler."""
        missing: list[str] = []
        for installation in self.registry.enabled():
            for command in installation.manifest.commands:
                if (installation.adapter_id, command.id) not in self._handlers:
                    missing.append(f"{installation.adapter_id}:{command.id}")
        return tuple(missing)

    def invoke(self, raw: HandoffRequest | Mapping[str, Any]) -> HandoffResponse:
        """Validate, authorize, dispatch and audit one handoff."""
        request, parse_error = self._coerce_request(raw)
        if parse_error is not None:
            return self._failure(
                request_id=self.store.next_handoff_id(),
                adapter_id=str(raw.get("adapter_id", "")) if isinstance(raw, Mapping) else "",
                command_id=str(raw.get("command_id", "")) if isinstance(raw, Mapping) else "",
                status=HandoffStatus.INVALID_INPUT,
                code=CODE_INVALID_REQUEST,
                message=describe_report(parse_error),
                issues=parse_error.issues,
            )
        assert request is not None
        installation = self.registry.get(request.adapter_id)
        if installation is None:
            return self._failure(
                request_id=request.request_id,
                adapter_id=request.adapter_id,
                command_id=request.command_id,
                status=HandoffStatus.UNKNOWN_ADAPTER,
                code=CODE_UNKNOWN_ADAPTER,
                message=f"Unknown adapter: {request.adapter_id}",
            )
        manifest = installation.manifest
        if not installation.enabled:
            return self._failure(
                request_id=request.request_id,
                adapter_id=request.adapter_id,
                command_id=request.command_id,
                status=HandoffStatus.DISABLED,
                code=CODE_ADAPTER_DISABLED,
                message=f"Adapter is disabled: {request.adapter_id}",
                revision=installation.revision,
            )
        command = manifest.command(request.command_id)
        if command is None:
            return self._failure(
                request_id=request.request_id,
                adapter_id=request.adapter_id,
                command_id=request.command_id,
                status=HandoffStatus.UNKNOWN_COMMAND,
                code="unknown_command",
                message=f"Unknown command: {request.command_id}",
                revision=installation.revision,
            )
        denied = tuple(
            decision
            for decision in self.broker.check_all(request.adapter_id, command.requires)
            if not decision.allowed
        )
        if denied:
            entry = self.store.append_audit(
                AuditAction.INVOKE_DENIED,
                outcome=AuditOutcome.DENIED,
                adapter_id=request.adapter_id,
                command_id=request.command_id,
                message=denied[0].reason,
                fields={
                    "missing": [decision.capability.value for decision in denied],
                    "request_id": request.request_id,
                },
            )
            return self._failure(
                request_id=request.request_id,
                adapter_id=request.adapter_id,
                command_id=request.command_id,
                status=HandoffStatus.DENIED,
                code=CODE_CAPABILITY_DENIED,
                message=(
                    "Missing capabilities: "
                    + ", ".join(decision.capability.value for decision in denied)
                ),
                revision=installation.revision,
                audit_sequence=entry.sequence,
            )
        handler = self._handlers.get((request.adapter_id, request.command_id))
        if handler is None:
            return self._failure(
                request_id=request.request_id,
                adapter_id=request.adapter_id,
                command_id=request.command_id,
                status=HandoffStatus.FAILED,
                code=CODE_HANDLER_MISSING,
                message=f"No handler registered for {request.adapter_id}:{request.command_id}",
                revision=installation.revision,
            )
        input_schema, output_schema = command_schema(manifest, command)
        input_report = validate_schema_value(request.payload, input_schema, "payload")
        if not input_report.ok:
            entry = self.store.append_audit(
                AuditAction.INVOKE_FAILED,
                outcome=AuditOutcome.FAILED,
                adapter_id=request.adapter_id,
                command_id=request.command_id,
                message="Input validation failed",
                fields={"request_id": request.request_id, "stage": "input"},
            )
            return self._failure(
                request_id=request.request_id,
                adapter_id=request.adapter_id,
                command_id=request.command_id,
                status=HandoffStatus.INVALID_INPUT,
                code="invalid_input",
                message=describe_report(input_report),
                issues=input_report.issues,
                revision=installation.revision,
                audit_sequence=entry.sequence,
            )
        merged_config: dict[str, Any] = dict(installation.config)
        for name in installation.secret_refs:
            secret = self.store.get_secret(request.adapter_id, name)
            if secret is not None:
                merged_config[name] = secret
        merged_config.update(request.config)
        resolved_config, config_report = resolve_config(merged_config, manifest.config_fields)
        if not config_report.ok:
            entry = self.store.append_audit(
                AuditAction.INVOKE_FAILED,
                outcome=AuditOutcome.FAILED,
                adapter_id=request.adapter_id,
                command_id=request.command_id,
                message="Config validation failed",
                fields={"request_id": request.request_id, "stage": "config"},
            )
            return self._failure(
                request_id=request.request_id,
                adapter_id=request.adapter_id,
                command_id=request.command_id,
                status=HandoffStatus.INVALID_INPUT,
                code=CODE_INVALID_CONFIG,
                message=describe_report(config_report),
                issues=config_report.issues,
                revision=installation.revision,
                audit_sequence=entry.sequence,
            )
        try:
            result = handler(dict(request.payload), resolved_config)
        except IntegrationsError as error:
            entry = self.store.append_audit(
                AuditAction.INVOKE_FAILED,
                outcome=AuditOutcome.FAILED,
                adapter_id=request.adapter_id,
                command_id=request.command_id,
                message=str(error),
                fields={"request_id": request.request_id, "code": error.code},
            )
            return self._failure(
                request_id=request.request_id,
                adapter_id=request.adapter_id,
                command_id=request.command_id,
                status=HandoffStatus.FAILED,
                code=error.code,
                message=str(error),
                revision=installation.revision,
                audit_sequence=entry.sequence,
            )
        except (KeyError, TypeError, ValueError) as error:
            entry = self.store.append_audit(
                AuditAction.INVOKE_FAILED,
                outcome=AuditOutcome.FAILED,
                adapter_id=request.adapter_id,
                command_id=request.command_id,
                message=f"{type(error).__name__}: {error}",
                fields={"request_id": request.request_id, "code": CODE_HANDOFF_FAILED},
            )
            return self._failure(
                request_id=request.request_id,
                adapter_id=request.adapter_id,
                command_id=request.command_id,
                status=HandoffStatus.FAILED,
                code=CODE_HANDOFF_FAILED,
                message=f"{type(error).__name__}: {error}",
                revision=installation.revision,
                audit_sequence=entry.sequence,
            )
        if not isinstance(result, Mapping):
            output_report = ValidationReport().error(
                "invalid_type",
                "Handler output must be a mapping",
                "output",
            )
            entry = self.store.append_audit(
                AuditAction.INVOKE_FAILED,
                outcome=AuditOutcome.FAILED,
                adapter_id=request.adapter_id,
                command_id=request.command_id,
                message="Handler returned a non-mapping output",
                fields={"request_id": request.request_id, "stage": "output"},
            )
            return self._failure(
                request_id=request.request_id,
                adapter_id=request.adapter_id,
                command_id=request.command_id,
                status=HandoffStatus.INVALID_OUTPUT,
                code="invalid_output",
                message=describe_report(output_report),
                issues=output_report.issues,
                revision=installation.revision,
                audit_sequence=entry.sequence,
            )
        output = dict(result)
        output_report = validate_schema_value(output, output_schema, "output")
        if not output_report.ok:
            entry = self.store.append_audit(
                AuditAction.INVOKE_FAILED,
                outcome=AuditOutcome.FAILED,
                adapter_id=request.adapter_id,
                command_id=request.command_id,
                message="Output validation failed",
                fields={"request_id": request.request_id, "stage": "output"},
            )
            return self._failure(
                request_id=request.request_id,
                adapter_id=request.adapter_id,
                command_id=request.command_id,
                status=HandoffStatus.INVALID_OUTPUT,
                code="invalid_output",
                message=describe_report(output_report),
                issues=output_report.issues,
                revision=installation.revision,
                audit_sequence=entry.sequence,
            )
        entry = self.store.append_audit(
            AuditAction.INVOKE,
            outcome=AuditOutcome.OK,
            adapter_id=request.adapter_id,
            command_id=request.command_id,
            fields={
                "request_id": request.request_id,
                "capabilities": capability_values(command.requires),
                "config": redact_config(resolved_config, manifest.config_fields),
                "output_keys": sorted(output),
            },
        )
        return HandoffResponse(
            request_id=request.request_id,
            adapter_id=request.adapter_id,
            command_id=request.command_id,
            status=HandoffStatus.OK,
            output=output,
            adapter_revision=installation.revision,
            audit_sequence=entry.sequence,
        )

    def _coerce_request(
        self,
        raw: object,
    ) -> tuple[HandoffRequest | None, ValidationReport | None]:
        """Parse a request and assign a monotonic id when absent."""
        if isinstance(raw, HandoffRequest):
            return raw, None
        if not isinstance(raw, Mapping):
            return None, ValidationReport().error(
                CODE_INVALID_REQUEST,
                "Handoff request must be a mapping",
                "request",
            )
        report = validate_invoke_payload(raw)
        if not report.ok:
            return None, report
        payload = dict(raw)
        if not payload.get("request_id"):
            payload["request_id"] = self.store.next_handoff_id()
        try:
            return HandoffRequest.from_dict(payload), None
        except (ValueError, TypeError) as error:
            return None, ValidationReport().error(
                CODE_INVALID_REQUEST,
                str(error),
                "request",
            )

    def _failure(
        self,
        *,
        request_id: str,
        adapter_id: str,
        command_id: str,
        status: HandoffStatus,
        code: str,
        message: str,
        issues: Sequence[ValidationIssue] = (),
        revision: int = 0,
        audit_sequence: int = 0,
    ) -> HandoffResponse:
        """Build a failure response with a stable shape."""
        if not adapter_id:
            adapter_id = "unknown"
        if not command_id:
            command_id = "unknown"
        safe_adapter = adapter_id if len(adapter_id) <= 128 else adapter_id[:128]
        safe_command = command_id if len(command_id) <= 128 else command_id[:128]
        if not request_id or not request_id.startswith("handoff-"):
            request_id = self.store.next_handoff_id()
        return HandoffResponse(
            request_id=request_id,
            adapter_id=safe_adapter,
            command_id=safe_command,
            status=status,
            issues=tuple(issues),
            error_code=code,
            error_message=message,
            adapter_revision=revision,
            audit_sequence=audit_sequence,
        )

    def dispatch(
        self,
        adapter_id: str,
        command_id: str,
        payload: Mapping[str, Any],
        config: Mapping[str, Any] | None = None,
    ) -> HandoffResponse:
        """Convenience wrapper that builds and invokes a request."""
        return self.invoke(
            HandoffRequest(
                request_id=self.store.next_handoff_id(),
                adapter_id=adapter_id,
                command_id=command_id,
                payload=payload,
                config={} if config is None else config,
            )
        )


class IntegrationService:
    """Facade coordinating the registry, broker, runtime and audit log."""

    def __init__(self, store: IntegrationStore | None = None) -> None:
        self.store = IntegrationStore() if store is None else store
        self.registry = AdapterRegistry(self.store)
        self.broker = CapabilityBroker(self.store, self.registry.requested_capabilities)
        self.runtime = AdapterRuntime(self.registry, self.broker, self.store)

    def install(
        self,
        manifest: AdapterManifest | Mapping[str, Any],
        *,
        config: Mapping[str, Any] | None = None,
        secrets: Mapping[str, str] | None = None,
        enable: bool = True,
    ) -> AdapterInstallation:
        """Install an adapter through the registry."""
        return self.registry.install(manifest, config=config, secrets=secrets, enable=enable)

    def uninstall(self, adapter_id: str) -> bool:
        """Revoke capabilities and remove an adapter."""
        self.broker.revoke_all(adapter_id, reason="adapter uninstalled")
        return self.registry.uninstall(adapter_id)

    def consent(
        self,
        adapter_id: str,
        capabilities: Iterable[AdapterCapability | str],
        decision: ConsentDecision | str = ConsentDecision.GRANTED,
        reason: str = "",
    ) -> tuple[ConsentRecord, tuple[GrantRecord, ...]]:
        """Record consent and apply the resulting grants."""
        return self.broker.apply_consent(adapter_id, capabilities, decision, reason)

    def grant(
        self,
        adapter_id: str,
        capability: AdapterCapability | str,
        consent_id: str = "",
    ) -> GrantRecord:
        """Grant one capability."""
        return self.broker.grant(adapter_id, capability, consent_id)

    def revoke(
        self,
        adapter_id: str,
        capability: AdapterCapability | str,
        reason: str = "",
    ) -> bool:
        """Revoke one capability."""
        return self.broker.revoke(adapter_id, capability, reason)

    def invoke(self, raw: HandoffRequest | Mapping[str, Any]) -> HandoffResponse:
        """Dispatch a handoff through the runtime."""
        return self.runtime.invoke(raw)

    def invoke_command(
        self,
        adapter_id: str,
        command_id: str,
        payload: Mapping[str, Any],
        config: Mapping[str, Any] | None = None,
    ) -> HandoffResponse:
        """Dispatch a handoff by adapter and command id."""
        return self.runtime.dispatch(adapter_id, command_id, payload, config)

    def register_handler(self, adapter_id: str, command_id: str, handler: Handler) -> Handler:
        """Register a pure handler for a command."""
        return self.runtime.register(adapter_id, command_id, handler)

    def audit(
        self,
        adapter_id: str | None = None,
        *,
        limit: int | None = None,
    ) -> tuple[AuditEntry, ...]:
        """Return audit entries, optionally filtered and truncated."""
        entries = self.store.audit_entries(adapter_id)
        if limit is None or limit >= len(entries):
            return entries
        return tuple(entries[-limit:]) if limit > 0 else ()

    def health_report(self) -> dict[str, object]:
        """Return a deterministic health summary."""
        report = self.validate()
        summary = self.store.summary()
        return {
            "status": "ok" if report.ok else "degraded",
            "protocol": PROTOCOL_VERSION,
            "counts": summary,
            "granted": {
                adapter_id: capability_values(capabilities)
                for adapter_id, capabilities in sorted(
                    (
                        (entry.adapter_id, self.broker.granted(entry.adapter_id))
                        for entry in self.registry.all()
                    ),
                    key=lambda pair: pair[0],
                )
            },
            "missing_handlers": list(self.runtime.missing_handlers()),
            "issues": [entry.as_dict() for entry in report.issues],
        }

    def snapshot(self) -> dict[str, object]:
        """Return a complete snapshot of integration state."""
        return self.store.snapshot()

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Restore integration state from a snapshot."""
        self.store.restore(payload)

    def validate(self) -> ValidationReport:
        """Validate stored state, manifests, configs and handler coverage."""
        report = ValidationReport()
        report.extend(self.store.integrity_check())
        for installation in self.registry.all():
            manifest_report = validate_manifest(installation.manifest)
            for entry in manifest_report.issues:
                report.add(
                    ValidationIssue(
                        code=entry.code,
                        message=entry.message,
                        path=f"adapters.{installation.adapter_id}.{entry.path}".rstrip("."),
                    )
                )
            config_report = validate_config_values(
                installation.config,
                installation.manifest.config_fields,
                f"adapters.{installation.adapter_id}.config",
            )
            report.merge(config_report)
            for name in installation.secret_refs:
                if self.store.get_secret(installation.adapter_id, name) is None:
                    report.warning(
                        f"Secret {name} is not loaded",
                        f"adapters.{installation.adapter_id}.{name}",
                    )
        for missing in self.runtime.missing_handlers():
            report.warning(f"No handler registered: {missing}", "handlers")
        return report

    def example_manifests(self) -> tuple[AdapterManifest, ...]:
        """Return the bundled example adapter manifests."""
        return example_manifests()

    def install_examples(self) -> tuple[AdapterInstallation, ...]:
        """Install and bind the bundled example adapters idempotently."""
        installed: list[AdapterInstallation] = []
        for manifest in example_manifests():
            existing = self.registry.get(manifest.id)
            if existing is None:
                existing = self.registry.install(manifest)
            installed.append(existing)
        for adapter_id, command_id, handler in example_handlers():
            if (adapter_id, command_id) not in self.runtime._handlers:
                self.runtime.register(adapter_id, command_id, handler)
        return tuple(installed)


def _schema(name: str, fields: Sequence[SchemaField]) -> SchemaSpec:
    """Build a schema from field definitions."""
    return SchemaSpec(name=name, fields=tuple(fields))


def markdown_exporter_manifest() -> AdapterManifest:
    """Return the manifest of the bundled Markdown exporter."""
    input_schema = _schema(
        "markdown_input",
        (
            SchemaField("title", FieldType.STRING, required=True, description="Note title"),
            SchemaField("body", FieldType.TEXT, description="Note body"),
            SchemaField("tags", FieldType.JSON, description="Optional tag list"),
        ),
    )
    output_schema = _schema(
        "markdown_output",
        (
            SchemaField("markdown", FieldType.TEXT, required=True, description="Rendered note"),
            SchemaField("line_count", FieldType.INTEGER, required=True),
            SchemaField("tag_count", FieldType.INTEGER, required=True),
        ),
    )
    return AdapterManifest(
        id="markdown-exporter",
        name="Markdown exporter",
        version=SemanticVersion(1, 0, 0),
        description="Render a note as a portable Markdown document.",
        capabilities=frozenset({AdapterCapability.READ, AdapterCapability.EXPORT}),
        input_schema=input_schema,
        output_schema=output_schema,
        config_fields=(
            ConfigField(
                "heading",
                FieldType.ENUM,
                choices=("h1", "h2"),
                default="h1",
                description="Title heading level",
            ),
            ConfigField(
                "include_tags",
                FieldType.BOOLEAN,
                default=True,
                description="Append a tag line",
            ),
        ),
        commands=(
            AdapterCommand(
                id="export",
                name="Export note",
                summary="Render one note as Markdown",
                input_schema=input_schema,
                output_schema=output_schema,
                requires=frozenset({AdapterCapability.READ, AdapterCapability.EXPORT}),
                handler="export_markdown",
            ),
        ),
        tags=("export", "markdown"),
    )


def json_transformer_manifest() -> AdapterManifest:
    """Return the manifest of the bundled JSON transformer."""
    input_schema = _schema(
        "json_input",
        (
            SchemaField("document", FieldType.JSON, required=True, description="JSON value"),
            SchemaField(
                "operation",
                FieldType.ENUM,
                required=True,
                choices=("sort_keys", "uppercase_keys", "compact"),
                description="Transformation to apply",
            ),
        ),
    )
    output_schema = _schema(
        "json_output",
        (
            SchemaField("result", FieldType.JSON, required=True),
            SchemaField("changed_keys", FieldType.INTEGER, required=True),
        ),
    )
    return AdapterManifest(
        id="json-transformer",
        name="JSON transformer",
        version=SemanticVersion(1, 2, 0),
        description="Apply deterministic key transformations to JSON documents.",
        capabilities=frozenset({AdapterCapability.READ, AdapterCapability.WRITE}),
        input_schema=input_schema,
        output_schema=output_schema,
        config_fields=(
            ConfigField(
                "indent",
                FieldType.INTEGER,
                default=0,
                minimum=0,
                maximum=8,
                description="Indentation for compact=false rendering",
            ),
        ),
        commands=(
            AdapterCommand(
                id="transform",
                name="Transform document",
                summary="Rewrite JSON keys deterministically",
                input_schema=input_schema,
                output_schema=output_schema,
                requires=frozenset({AdapterCapability.READ, AdapterCapability.WRITE}),
                handler="transform_json",
            ),
        ),
        tags=("transform", "json"),
    )


def csv_importer_manifest() -> AdapterManifest:
    """Return the manifest of the bundled CSV importer."""
    input_schema = _schema(
        "csv_input",
        (
            SchemaField("csv", FieldType.TEXT, required=True, description="CSV text"),
            SchemaField("has_header", FieldType.BOOLEAN, description="First row is a header"),
        ),
    )
    output_schema = _schema(
        "csv_output",
        (
            SchemaField("rows", FieldType.JSON, required=True),
            SchemaField("column_count", FieldType.INTEGER, required=True),
            SchemaField("row_count", FieldType.INTEGER, required=True),
        ),
    )
    return AdapterManifest(
        id="csv-importer",
        name="CSV importer",
        version=SemanticVersion(1, 1, 0),
        description="Parse CSV text into structured rows for notes.",
        capabilities=frozenset({AdapterCapability.READ, AdapterCapability.IMPORT}),
        input_schema=input_schema,
        output_schema=output_schema,
        config_fields=(
            ConfigField(
                "delimiter",
                FieldType.STRING,
                default=",",
                description="Column delimiter",
            ),
            ConfigField(
                "skip_empty",
                FieldType.BOOLEAN,
                default=True,
                description="Drop blank rows",
            ),
        ),
        commands=(
            AdapterCommand(
                id="import",
                name="Import CSV",
                summary="Parse CSV text into rows",
                input_schema=input_schema,
                output_schema=output_schema,
                requires=frozenset({AdapterCapability.READ, AdapterCapability.IMPORT}),
                handler="import_csv",
            ),
        ),
        tags=("import", "csv"),
    )


def example_manifests() -> tuple[AdapterManifest, ...]:
    """Return every bundled example manifest in stable order."""
    return (
        markdown_exporter_manifest(),
        json_transformer_manifest(),
        csv_importer_manifest(),
    )


def export_markdown(
    payload: Mapping[str, Any],
    config: Mapping[str, Any],
) -> Mapping[str, Any]:
    """Render a note payload as Markdown."""
    title = str(payload.get("title", "")).strip()
    if not title:
        raise ValueError("Title is required")
    heading = str(config.get("heading", "h1"))
    prefix = "#" if heading == "h1" else "##"
    body = str(payload.get("body", ""))
    tags_raw = payload.get("tags")
    tags: list[str] = []
    if isinstance(tags_raw, list):
        tags = [str(entry) for entry in tags_raw if str(entry).strip()]
    lines = [f"{prefix} {title}", ""]
    if body:
        lines.extend([body.rstrip(), ""])
    if tags and bool(config.get("include_tags", True)):
        lines.append(" ".join(f"`#{tag}`" for tag in tags))
        lines.append("")
    markdown = "\n".join(lines).rstrip() + "\n"
    return {
        "markdown": markdown,
        "line_count": len(markdown.splitlines()),
        "tag_count": len(tags),
    }


def _transform_keys(value: object, operation: str) -> tuple[object, int]:
    """Recursively transform mapping keys, counting changes."""
    if isinstance(value, Mapping):
        changed = 0
        result: dict[str, object] = {}
        for key in value:
            name = str(key)
            if operation == "uppercase_keys":
                new_name = name.upper()
            elif operation == "sort_keys":
                new_name = name
            else:
                new_name = name
            child, child_changes = _transform_keys(value[key], operation)
            if new_name != name:
                changed += 1
            changed += child_changes
            result[new_name] = child
        if operation == "sort_keys":
            result = {key: result[key] for key in sorted(result)}
        return result, changed
    if isinstance(value, list):
        changed = 0
        items: list[object] = []
        for entry in value:
            child, child_changes = _transform_keys(entry, operation)
            changed += child_changes
            items.append(child)
        return items, changed
    return value, 0


def transform_json(
    payload: Mapping[str, Any],
    config: Mapping[str, Any],
) -> Mapping[str, Any]:
    """Apply a deterministic transformation to a JSON document."""
    operation = str(payload.get("operation", ""))
    if operation not in {"sort_keys", "uppercase_keys", "compact"}:
        raise ValueError(f"Unsupported operation: {operation}")
    document = payload.get("document")
    result, changed = _transform_keys(document, operation)
    if operation == "compact":
        text = canonical_json(document)
        result = text
        changed = 0 if text == canonical_json(result) else 1
    return {"result": result, "changed_keys": changed}


def import_csv(
    payload: Mapping[str, Any],
    config: Mapping[str, Any],
) -> Mapping[str, Any]:
    """Parse CSV text into a list of row mappings."""
    text = str(payload.get("csv", ""))
    if not text.strip():
        raise ValueError("CSV text is empty")
    delimiter = str(config.get("delimiter", ",")) or ","
    if len(delimiter) != 1:
        raise ValueError("Delimiter must be a single character")
    has_header = payload.get("has_header")
    if has_header is None:
        has_header = True
    skip_empty = bool(config.get("skip_empty", True))
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    raw_rows = [
        list(row) for row in reader if not (skip_empty and not any(cell.strip() for cell in row))
    ]
    if not raw_rows:
        return {"rows": [], "column_count": 0, "row_count": 0}
    headers: list[str]
    data_rows: list[list[str]]
    if bool(has_header):
        headers = [cell.strip() or f"column_{index + 1}" for index, cell in enumerate(raw_rows[0])]
        data_rows = raw_rows[1:]
    else:
        width = max(len(row) for row in raw_rows)
        headers = [f"column_{index + 1}" for index in range(width)]
        data_rows = raw_rows
    rows = [
        {
            (headers[index] if index < len(headers) else f"column_{index + 1}"): cell
            for index, cell in enumerate(row)
        }
        for row in data_rows
    ]
    column_count = max((len(row) for row in raw_rows), default=0)
    return {
        "rows": rows,
        "column_count": column_count,
        "row_count": len(rows),
    }


def example_handlers() -> tuple[tuple[str, str, Handler], ...]:
    """Return handler bindings for the bundled example adapters."""
    return (
        ("markdown-exporter", "export", export_markdown),
        ("json-transformer", "transform", transform_json),
        ("csv-importer", "import", import_csv),
    )


def build_example_service() -> IntegrationService:
    """Build a service with the example adapters installed and bound."""
    service = IntegrationService()
    service.install_examples()
    return service


def grant_all(service: IntegrationService, adapter_id: str) -> tuple[GrantRecord, ...]:
    """Grant every declared capability with a single consent decision."""
    requested = service.registry.requested_capabilities(adapter_id)
    if not requested:
        return ()
    ordered = sorted(requested, key=capability_rank)
    _, grants = service.consent(adapter_id, ordered)
    return grants


def describe_adapter(installation: AdapterInstallation) -> str:
    """Render a one-line adapter description."""
    manifest = installation.manifest
    state = "enabled" if installation.enabled else "disabled"
    return (
        f"{manifest.name} ({manifest.id}) v{manifest.version} "
        f"[{state}] caps={describe_capabilities(manifest.capabilities)}"
    )


def audit_line(entry: AuditEntry) -> str:
    """Render one audit entry as a stable single line."""
    parts = [f"#{entry.sequence:04d}", entry.action.value, entry.outcome.value]
    if entry.adapter_id:
        parts.append(entry.adapter_id)
    if entry.command_id:
        parts.append(entry.command_id)
    if entry.message:
        parts.append(entry.message)
    return " ".join(parts)


def manifest_summary(manifest: AdapterManifest) -> dict[str, object]:
    """Return a compact manifest summary for listing routes."""
    return {
        "id": manifest.id,
        "name": manifest.name,
        "version": str(manifest.version),
        "description": manifest.description,
        "capabilities": [entry.value for entry in manifest.capability_values],
        "command_ids": list(manifest.command_ids),
        "config_fields": [entry.name for entry in manifest.config_fields],
        "secret_fields": list(manifest.secret_fields),
        "tags": list(manifest.tags),
        "checksum": manifest.checksum(),
    }


def installation_summary(installation: AdapterInstallation) -> dict[str, object]:
    """Return a compact installation summary for listing routes."""
    return {
        "adapter_id": installation.adapter_id,
        "enabled": installation.enabled,
        "revision": installation.revision,
        "installed_sequence": installation.installed_sequence,
        "config": dict(installation.config),
        "secret_refs": list(installation.secret_refs),
        "manifest": manifest_summary(installation.manifest),
    }


def capability_matrix(
    installations: Iterable[AdapterInstallation],
) -> dict[str, tuple[str, ...]]:
    """Group adapter ids by requested capability."""
    grouped: dict[str, list[str]] = {entry.value: [] for entry in AdapterCapability}
    for installation in installations:
        for capability in installation.manifest.capability_values:
            grouped[capability.value].append(installation.adapter_id)
    return {key: tuple(sorted(value)) for key, value in sorted(grouped.items())}


def merge_handoff_issues(*responses: HandoffResponse) -> tuple[ValidationIssue, ...]:
    """Flatten issues from several handoff responses."""
    return tuple(entry for response in responses for entry in response.issues)


def handoff_ok(response: HandoffResponse) -> bool:
    """Return whether a handoff succeeded."""
    return response.status is HandoffStatus.OK


def handoff_line(response: HandoffResponse) -> str:
    """Render a handoff response as a stable single line."""
    suffix = f": {response.error_message}" if response.error_message else ""
    return (
        f"{response.request_id} {response.adapter_id}:{response.command_id} "
        f"{response.status.value}{suffix}"
    )


def config_field_names(fields: Sequence[ConfigField]) -> tuple[str, ...]:
    """Return config field names in declaration order."""
    return tuple(entry.name for entry in fields)


def secret_field_names(fields: Sequence[ConfigField]) -> tuple[str, ...]:
    """Return secret config field names in declaration order."""
    return tuple(entry.name for entry in fields if entry.is_secret)


def default_config(fields: Sequence[ConfigField]) -> dict[str, object]:
    """Return the default configuration for a field list."""
    return {
        entry.name: entry.default
        for entry in fields
        if entry.default is not None and not entry.is_secret
    }


def normalize_reason(reason: str) -> str:
    """Trim and bound a free-text reason before storing it."""
    return reason.strip()[:500]


def redact_handoff_request(request: HandoffRequest) -> dict[str, object]:
    """Render a request without secret config values."""
    return {
        **request.as_dict(),
        "config": redact_value(dict(request.config)),
    }


def store_valid(store: IntegrationStore) -> bool:
    """Return whether a store passes its integrity check."""
    return store.is_valid()


def store_error_code(error: Exception) -> str:
    """Return a stable code for a store failure."""
    if isinstance(error, StoreError):
        return "storage_error"
    return "integrations_error"


def version_range_label(version_range: VersionRange) -> str:
    """Render a version range label."""
    return version_range.describe()


def manifest_version(manifest: AdapterManifest) -> SemanticVersion:
    """Return a manifest version."""
    return manifest.version


def adapter_state(installation: AdapterInstallation) -> str:
    """Return the installation state as a wire string."""
    return "enabled" if installation.enabled else "disabled"
