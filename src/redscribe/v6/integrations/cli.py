"""Deterministic command-line rendering for integrations.

The runner never prints: it returns a :class:`CliOutcome` carrying exit code,
rendered lines and a structured payload, so callers (or tests) decide how to
surface it.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.integrations.api import IntegrationsApi
from redscribe.v6.integrations.service import (
    IntegrationService,
    audit_line,
    describe_adapter,
    example_handlers,
    handoff_line,
)
from redscribe.v6.integrations.types import ConsentDecision

USAGE = (
    "integrations <command> [args]",
    "commands: list, show <id>, install <id>, enable <id>, disable <id>,",
    "          consent <id> <cap...>, revoke <id> <cap>, invoke <id> <command> <json>,",
    "          audit [adapter], health, validate, snapshot",
)


@dataclass(frozen=True, slots=True)
class CliOutcome:
    """The result of one CLI invocation."""

    command: str
    code: int = 0
    lines: tuple[str, ...] = ()
    payload: Mapping[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        """Return whether the command succeeded."""
        return self.code == 0

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "command": self.command,
            "code": self.code,
            "lines": list(self.lines),
            "payload": dict(self.payload),
        }


class CliRunner:
    """Parses integration CLI arguments and renders deterministic output."""

    def __init__(self, service: IntegrationService) -> None:
        self.service = service
        self.api = IntegrationsApi(service)

    def run(self, argv: Sequence[str]) -> CliOutcome:
        """Execute one command line."""
        args = [str(entry) for entry in argv]
        if not args:
            return CliOutcome(command="help", lines=USAGE)
        command, rest = args[0], args[1:]
        if command in {"help", "--help", "-h"}:
            return CliOutcome(command="help", lines=USAGE)
        if command == "list":
            return self._run(self._list(), command)
        if command == "show":
            return self._run(self._show(rest), command)
        if command == "install":
            return self._run(self._install(rest), command)
        if command in {"enable", "disable"}:
            return self._run(self._toggle(command, rest), command)
        if command == "consent":
            return self._run(self._consent(rest), command)
        if command == "revoke":
            return self._run(self._revoke(rest), command)
        if command == "invoke":
            return self._run(self._invoke(rest), command)
        if command == "audit":
            return self._run(self._audit(rest), command)
        if command == "health":
            return self._run(self._health(), command)
        if command == "validate":
            return self._run(self._validate(), command)
        if command == "snapshot":
            return self._run(self._snapshot(), command)
        return CliOutcome(command=command, code=2, lines=(f"Unknown command: {command}", *USAGE))

    def _run(
        self,
        result: tuple[int, tuple[str, ...], Mapping[str, Any]],
        command: str,
    ) -> CliOutcome:
        code, lines, payload = result
        return CliOutcome(command=command, code=code, lines=lines, payload=payload)

    def _list(self) -> tuple[int, tuple[str, ...], Mapping[str, Any]]:
        installations = self.service.registry.all()
        lines = tuple(describe_adapter(entry) for entry in installations) or (
            "No adapters installed",
        )
        return 0, lines, {"count": len(installations)}

    def _show(self, rest: Sequence[str]) -> tuple[int, tuple[str, ...], Mapping[str, Any]]:
        if not rest:
            return 2, ("show requires an adapter id",), {}
        adapter_id = rest[0]
        installation = self.service.registry.get(adapter_id)
        if installation is None:
            return 1, (f"Unknown adapter: {adapter_id}",), {"adapter_id": adapter_id}
        broker = self.service.broker.summary(adapter_id)
        requested = broker["requested"]
        granted = broker["granted"]
        requested_text = (
            ", ".join(str(entry) for entry in requested)
            if isinstance(requested, (list, tuple))
            else "none"
        )
        granted_text = (
            ", ".join(str(entry) for entry in granted)
            if isinstance(granted, (list, tuple))
            else "none"
        )
        lines = (
            describe_adapter(installation),
            f"config: {json.dumps(dict(installation.config), sort_keys=True)}",
            f"requested: {requested_text or 'none'}",
            f"granted: {granted_text or 'none'}",
        )
        return 0, lines, {"installation": installation.as_dict(), "broker": broker}

    def _install(self, rest: Sequence[str]) -> tuple[int, tuple[str, ...], Mapping[str, Any]]:
        if not rest:
            return 2, ("install requires an example adapter id",), {}
        adapter_id = rest[0]
        manifest = next(
            (entry for entry in self.service.example_manifests() if entry.id == adapter_id),
            None,
        )
        if manifest is None:
            return 1, (f"Unknown example adapter: {adapter_id}",), {}
        if self.service.registry.get(adapter_id) is not None:
            return 1, (f"Adapter already installed: {adapter_id}",), {}
        installation = self.service.install(manifest)
        for adapter_id, command_id, handler in example_handlers():
            if adapter_id == installation.adapter_id:
                self.service.register_handler(adapter_id, command_id, handler)
        return (
            0,
            (f"Installed {installation.adapter_id} revision {installation.revision}",),
            {"adapter_id": installation.adapter_id},
        )

    def _toggle(
        self,
        command: str,
        rest: Sequence[str],
    ) -> tuple[int, tuple[str, ...], Mapping[str, Any]]:
        if not rest:
            return 2, (f"{command} requires an adapter id",), {}
        adapter_id = rest[0]
        try:
            installation = (
                self.service.registry.enable(adapter_id)
                if command == "enable"
                else self.service.registry.disable(adapter_id)
            )
        except KeyError:
            return 1, (f"Unknown adapter: {adapter_id}",), {}
        state = "enabled" if installation.enabled else "disabled"
        return (
            0,
            (f"{adapter_id} {state} at revision {installation.revision}",),
            {
                "adapter_id": adapter_id,
                "enabled": installation.enabled,
                "revision": installation.revision,
            },
        )

    def _consent(self, rest: Sequence[str]) -> tuple[int, tuple[str, ...], Mapping[str, Any]]:
        if len(rest) < 2:
            return 2, ("consent requires an adapter id and capabilities",), {}
        adapter_id, capabilities = rest[0], rest[1:]
        try:
            record, grants = self.service.consent(
                adapter_id,
                capabilities,
                ConsentDecision.GRANTED,
            )
        except KeyError:
            return 1, (f"Unknown adapter: {adapter_id}",), {}
        except Exception as error:  # pragma: no cover - mapped by the API
            return 1, (str(error),), {}
        lines: tuple[str, ...] = (
            f"{record.consent_id} granted {', '.join(sorted(capabilities))}",
            *(f"grant {entry.capability.value} revision {entry.revision}" for entry in grants),
        )
        return 0, lines, {"consent": record.as_dict(), "grants": [g.as_dict() for g in grants]}

    def _revoke(self, rest: Sequence[str]) -> tuple[int, tuple[str, ...], Mapping[str, Any]]:
        if len(rest) < 2:
            return 2, ("revoke requires an adapter id and capability",), {}
        adapter_id, capability = rest[0], rest[1]
        revoked = self.service.revoke(adapter_id, capability, reason="cli revoke")
        return (
            0,
            (f"{adapter_id} {capability} {'revoked' if revoked else 'was not granted'}",),
            {
                "adapter_id": adapter_id,
                "capability": capability,
                "revoked": revoked,
            },
        )

    def _invoke(self, rest: Sequence[str]) -> tuple[int, tuple[str, ...], Mapping[str, Any]]:
        if len(rest) < 3:
            return 2, ("invoke requires <adapter> <command> <json-payload>",), {}
        adapter_id, command_id, raw = rest[0], rest[1], rest[2]
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as error:
            return 2, (f"Invalid JSON payload: {error.msg}",), {}
        if not isinstance(payload, Mapping):
            return 2, ("Payload must be a JSON object",), {}
        response = self.service.invoke_command(adapter_id, command_id, payload)
        lines: tuple[str, ...] = (handoff_line(response),)
        if response.output is not None:
            lines += (json.dumps(dict(response.output), sort_keys=True),)
        return (
            0 if response.ok else 1,
            lines,
            response.as_dict(),
        )

    def _audit(self, rest: Sequence[str]) -> tuple[int, tuple[str, ...], Mapping[str, Any]]:
        adapter_id = rest[0] if rest else None
        entries = self.service.audit(adapter_id)
        lines = tuple(audit_line(entry) for entry in entries) or ("No audit entries",)
        return 0, lines, {"count": len(entries), "adapter_id": adapter_id or ""}

    def _health(self) -> tuple[int, tuple[str, ...], Mapping[str, Any]]:
        report = self.service.health_report()
        status = str(report.get("status", "unknown"))
        counts = report.get("counts", {})
        lines = (f"status: {status}", f"counts: {json.dumps(counts, sort_keys=True)}")
        return (0 if status == "ok" else 1), lines, report

    def _validate(self) -> tuple[int, tuple[str, ...], Mapping[str, Any]]:
        report = self.service.validate()
        lines = tuple(f"{entry.code} {entry.path}: {entry.message}" for entry in report.issues) or (
            "Validation passed",
        )
        return (0 if report.ok else 1), lines, report.as_dict()

    def _snapshot(self) -> tuple[int, tuple[str, ...], Mapping[str, Any]]:
        snapshot = self.service.snapshot()
        return 0, ("Snapshot exported",), snapshot


def run_cli(service: IntegrationService, argv: Sequence[str]) -> CliOutcome:
    """Run one CLI invocation against a service."""
    return CliRunner(service).run(argv)


def render_outcome(outcome: CliOutcome) -> str:
    """Render an outcome as deterministic text."""
    if not outcome.lines:
        return ""
    return "\n".join(outcome.lines)
