"""Deterministic in-memory storage for integration state.

The store owns the durable parts of the framework: installed adapter
manifests, installation metadata, consent decisions, capability grants and the
append-only audit log. Secret configuration values live in a parallel
in-memory vault that is deliberately excluded from snapshots; only the names of
stored secrets are persisted so a restore can prompt for them again.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue, canonical_json
from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.integrations.types import (
    AdapterCapability,
    AdapterInstallation,
    AdapterManifest,
    AuditAction,
    AuditEntry,
    AuditOutcome,
    ConsentDecision,
    ConsentRecord,
    GrantRecord,
    sequence_id,
    sequence_number,
)

SNAPSHOT_VERSION = "1"
CODE_SEQUENCE_GAP = "sequence_gap"
CODE_INVALID_CHECKSUM = "invalid_checksum"
CODE_DANGLING_REFERENCE = "dangling_reference"
CODE_DUPLICATE = "duplicate"


class StoreError(RuntimeError):
    """Raised for invalid store operations such as restoring a bad snapshot."""


@dataclass(slots=True)
class _SecretVault:
    """Non-persisted secret configuration keyed by adapter id."""

    values: dict[str, dict[str, str]] = field(default_factory=dict)

    def set(self, adapter_id: str, name: str, value: str) -> None:
        entries = self.values.setdefault(adapter_id, {})
        entries[name] = value

    def get(self, adapter_id: str, name: str) -> str | None:
        return self.values.get(adapter_id, {}).get(name)

    def names(self, adapter_id: str) -> tuple[str, ...]:
        return tuple(sorted(self.values.get(adapter_id, {})))

    def drop(self, adapter_id: str, name: str | None = None) -> None:
        if adapter_id not in self.values:
            return
        if name is None:
            del self.values[adapter_id]
            return
        self.values[adapter_id].pop(name, None)
        if not self.values[adapter_id]:
            del self.values[adapter_id]

    def clear(self) -> None:
        self.values.clear()


class IntegrationStore:
    """A deterministic container for manifests, grants, consents and audit."""

    def __init__(self) -> None:
        self._manifests: dict[str, AdapterManifest] = {}
        self._installations: dict[str, AdapterInstallation] = {}
        self._consents: list[ConsentRecord] = []
        self._grants: dict[tuple[str, str], GrantRecord] = {}
        self._audit: list[AuditEntry] = []
        self._secrets = _SecretVault()
        self._sequence = 0
        self._consent_sequence = 0
        self._grant_sequence = 0
        self._handoff_sequence = 0

    def __len__(self) -> int:
        """Return the number of installed adapters."""
        return len(self._installations)

    @property
    def sequence(self) -> int:
        """Return the last issued general sequence number."""
        return self._sequence

    @property
    def handoff_sequence(self) -> int:
        """Return the last issued handoff sequence number."""
        return self._handoff_sequence

    def next_sequence(self) -> int:
        """Issue the next monotonic general sequence number."""
        self._sequence += 1
        return self._sequence

    def next_consent_id(self) -> str:
        """Issue the next consent identifier."""
        self._consent_sequence += 1
        return sequence_id("consent", self._consent_sequence)

    def next_handoff_id(self) -> str:
        """Issue the next handoff request identifier."""
        self._handoff_sequence += 1
        return sequence_id("handoff", self._handoff_sequence)

    def next_grant_revision(self) -> int:
        """Issue the next grant revision number."""
        self._grant_sequence += 1
        return self._grant_sequence

    def put_manifest(self, manifest: AdapterManifest) -> AdapterManifest:
        """Store or replace a manifest by id."""
        if not isinstance(manifest, AdapterManifest):
            raise StoreError("Manifest must be an AdapterManifest")
        self._manifests[manifest.id] = manifest
        return manifest

    def get_manifest(self, adapter_id: str) -> AdapterManifest | None:
        """Return a stored manifest."""
        return self._manifests.get(adapter_id)

    def manifest_ids(self) -> tuple[str, ...]:
        """Return stored manifest ids in sorted order."""
        return tuple(sorted(self._manifests))

    def manifests(self) -> tuple[AdapterManifest, ...]:
        """Return stored manifests in identifier order."""
        return tuple(self._manifests[key] for key in sorted(self._manifests))

    def remove_manifest(self, adapter_id: str) -> bool:
        """Remove a manifest by id."""
        return self._manifests.pop(adapter_id, None) is not None

    def put_installation(self, installation: AdapterInstallation) -> AdapterInstallation:
        """Store or replace an installation."""
        if not isinstance(installation, AdapterInstallation):
            raise StoreError("Installation must be an AdapterInstallation")
        self._installations[installation.adapter_id] = installation
        return installation

    def get_installation(self, adapter_id: str) -> AdapterInstallation | None:
        """Return an installation by adapter id."""
        return self._installations.get(adapter_id)

    def installations(self) -> tuple[AdapterInstallation, ...]:
        """Return installations in identifier order."""
        return tuple(self._installations[key] for key in sorted(self._installations))

    def remove_installation(self, adapter_id: str) -> bool:
        """Remove an installation by adapter id."""
        return self._installations.pop(adapter_id, None) is not None

    def record_consent(self, record: ConsentRecord) -> ConsentRecord:
        """Append a consent record, enforcing monotonic ids."""
        if not isinstance(record, ConsentRecord):
            raise StoreError("Consent must be a ConsentRecord")
        number = sequence_number(record.consent_id, "consent")
        expected = len(self._consents) + 1
        if number != expected:
            raise StoreError(f"Consent ids must be contiguous: expected consent-{expected:06d}")
        self._consents.append(record)
        self._consent_sequence = max(self._consent_sequence, number)
        return record

    def consents(self, adapter_id: str | None = None) -> tuple[ConsentRecord, ...]:
        """Return consent records, optionally filtered by adapter."""
        entries = [
            entry
            for entry in self._consents
            if adapter_id is None or entry.adapter_id == adapter_id
        ]
        return tuple(entries)

    def latest_consent(
        self,
        adapter_id: str,
        capability: AdapterCapability | None = None,
    ) -> ConsentRecord | None:
        """Return the most recent consent covering a capability."""
        for entry in reversed(self._consents):
            if entry.adapter_id != adapter_id:
                continue
            if capability is None or entry.covers(capability):
                return entry
        return None

    def put_grant(self, record: GrantRecord) -> GrantRecord:
        """Store or replace a grant record."""
        if not isinstance(record, GrantRecord):
            raise StoreError("Grant must be a GrantRecord")
        self._grants[record.key] = record
        return record

    def get_grant(
        self,
        adapter_id: str,
        capability: AdapterCapability | str,
    ) -> GrantRecord | None:
        """Return the grant for an adapter capability pair."""
        parsed = AdapterCapability.parse(capability)
        return self._grants.get((adapter_id, parsed.value))

    def remove_grant(
        self,
        adapter_id: str,
        capability: AdapterCapability | str,
    ) -> bool:
        """Remove a grant record."""
        parsed = AdapterCapability.parse(capability)
        return self._grants.pop((adapter_id, parsed.value), None) is not None

    def grants(self, adapter_id: str | None = None) -> tuple[GrantRecord, ...]:
        """Return grant records in stable order."""
        keys = sorted(self._grants)
        return tuple(
            self._grants[key] for key in keys if adapter_id is None or key[0] == adapter_id
        )

    def append_audit(
        self,
        action: AuditAction | str,
        *,
        outcome: AuditOutcome | str = AuditOutcome.INFO,
        adapter_id: str = "",
        command_id: str = "",
        message: str = "",
        fields: Mapping[str, Any] | None = None,
    ) -> AuditEntry:
        """Append one audit entry with the next monotonic sequence."""
        entry = AuditEntry(
            sequence=len(self._audit) + 1,
            action=AuditAction.parse(action),
            outcome=AuditOutcome.parse(outcome),
            adapter_id=adapter_id,
            command_id=command_id,
            message=message,
            fields={} if fields is None else dict(fields),
        )
        self._audit.append(entry)
        return entry

    def audit_entries(self, adapter_id: str | None = None) -> tuple[AuditEntry, ...]:
        """Return audit entries, optionally filtered by adapter."""
        if adapter_id is None:
            return tuple(self._audit)
        return tuple(entry for entry in self._audit if entry.adapter_id == adapter_id)

    def audit_tail(self, limit: int = 20) -> tuple[AuditEntry, ...]:
        """Return the most recent audit entries in chronological order."""
        if limit < 1:
            return ()
        return tuple(self._audit[-limit:])

    def set_secret(self, adapter_id: str, name: str, value: str) -> None:
        """Store a secret value outside the persisted snapshot."""
        if not isinstance(value, str) or not value:
            raise StoreError("Secret values must be non-empty strings")
        self._secrets.set(adapter_id, name, value)

    def get_secret(self, adapter_id: str, name: str) -> str | None:
        """Return a stored secret value."""
        return self._secrets.get(adapter_id, name)

    def secret_names(self, adapter_id: str) -> tuple[str, ...]:
        """Return stored secret names for an adapter."""
        return self._secrets.names(adapter_id)

    def drop_secret(self, adapter_id: str, name: str | None = None) -> None:
        """Forget one secret or every secret of an adapter."""
        self._secrets.drop(adapter_id, name)

    def clear_secrets(self) -> None:
        """Forget every secret value."""
        self._secrets.clear()

    def snapshot(self) -> dict[str, object]:
        """Return a deterministic snapshot with no secret values."""
        payload: dict[str, object] = {
            "version": SNAPSHOT_VERSION,
            "sequence": self._sequence,
            "consent_sequence": self._consent_sequence,
            "grant_sequence": self._grant_sequence,
            "handoff_sequence": self._handoff_sequence,
            "installations": [entry.as_dict() for entry in self.installations()],
            "manifests": [entry.as_dict() for entry in self.manifests()],
            "consents": [entry.as_dict() for entry in self.consents()],
            "grants": [entry.as_dict() for entry in self.grants()],
            "audit": [entry.as_dict() for entry in self.audit_entries()],
            "secret_refs": {
                entry.adapter_id: list(entry.secret_refs)
                for entry in self.installations()
                if entry.secret_refs
            },
        }
        return {**payload, "checksum": checksum_state(payload)}

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Replace all state from a snapshot, verifying its checksum."""
        if not isinstance(payload, Mapping):
            raise StoreError("Snapshot must be a mapping")
        report = validate_snapshot(payload)
        if not report.ok:
            first = report.first()
            raise StoreError(first.message if first is not None else "Invalid snapshot")
        manifests = [AdapterManifest.from_dict(entry) for entry in payload.get("manifests", ())]
        installations = [
            AdapterInstallation.from_dict(entry) for entry in payload.get("installations", ())
        ]
        consents = [ConsentRecord.from_dict(entry) for entry in payload.get("consents", ())]
        grants = [GrantRecord.from_dict(entry) for entry in payload.get("grants", ())]
        audit = [AuditEntry.from_dict(entry) for entry in payload.get("audit", ())]
        self._manifests = {entry.id: entry for entry in manifests}
        self._installations = {entry.adapter_id: entry for entry in installations}
        self._consents = consents
        self._grants = {entry.key: entry for entry in grants}
        self._audit = audit
        self._sequence = int(payload.get("sequence", 0))
        self._consent_sequence = int(payload.get("consent_sequence", 0))
        self._grant_sequence = int(payload.get("grant_sequence", 0))
        self._handoff_sequence = int(payload.get("handoff_sequence", 0))
        self._secrets.clear()

    def clear(self) -> None:
        """Remove every stored value."""
        self._manifests.clear()
        self._installations.clear()
        self._consents.clear()
        self._grants.clear()
        self._audit.clear()
        self._secrets.clear()
        self._sequence = 0
        self._consent_sequence = 0
        self._grant_sequence = 0
        self._handoff_sequence = 0

    def checksum(self) -> str:
        """Return a checksum of the current snapshot."""
        return str(self.snapshot()["checksum"])

    def integrity_check(self) -> tuple[ValidationIssue, ...]:
        """Validate sequence continuity, references and checksums."""
        report = ValidationReport()
        for position, entry in enumerate(self._audit, start=1):
            if entry.sequence != position:
                report.error(
                    CODE_SEQUENCE_GAP,
                    f"Audit sequence {entry.sequence} should be {position}",
                    f"audit[{position - 1}]",
                )
        for position, consent in enumerate(self._consents, start=1):
            expected = sequence_id("consent", position)
            if consent.consent_id != expected:
                report.error(
                    CODE_SEQUENCE_GAP,
                    f"Consent id {consent.consent_id} should be {expected}",
                    f"consents[{position - 1}]",
                )
        for grant in self.grants():
            if self.get_manifest(grant.adapter_id) is None:
                report.error(
                    CODE_DANGLING_REFERENCE,
                    f"Grant references unknown adapter: {grant.adapter_id}",
                    f"grants.{grant.adapter_id}.{grant.capability.value}",
                )
            covering = next(
                (entry for entry in self._consents if entry.consent_id == grant.consent_id),
                None,
            )
            if covering is None:
                report.error(
                    CODE_DANGLING_REFERENCE,
                    f"Grant references unknown consent: {grant.consent_id}",
                    f"grants.{grant.adapter_id}.{grant.capability.value}",
                )
            elif not covering.covers(grant.capability):
                report.error(
                    CODE_DANGLING_REFERENCE,
                    "Grant capability is not covered by its consent",
                    f"grants.{grant.adapter_id}.{grant.capability.value}",
                )
        for installation in self.installations():
            manifest = self.get_manifest(installation.adapter_id)
            if manifest is None:
                report.error(
                    CODE_DANGLING_REFERENCE,
                    "Installation has no stored manifest",
                    f"installations.{installation.adapter_id}",
                )
            elif manifest.checksum() != installation.manifest.checksum():
                report.error(
                    CODE_INVALID_CHECKSUM,
                    "Installation manifest differs from stored manifest",
                    f"installations.{installation.adapter_id}.manifest",
                )
            for name in installation.secret_refs:
                if self.get_secret(installation.adapter_id, name) is None:
                    report.warning(
                        f"Secret {name} is not loaded in memory",
                        f"installations.{installation.adapter_id}.{name}",
                    )
        return report.issues

    def is_valid(self) -> bool:
        """Return whether the integrity check passes."""
        return not self.integrity_check()

    def summary(self) -> dict[str, object]:
        """Return deterministic counts for health reports."""
        return {
            "adapters": len(self._installations),
            "manifests": len(self._manifests),
            "consents": len(self._consents),
            "grants": sum(1 for entry in self._grants.values() if entry.granted),
            "audit": len(self._audit),
            "sequence": self._sequence,
            "handoff_sequence": self._handoff_sequence,
            "checksum": self.checksum(),
        }


def checksum_state(payload: Mapping[str, Any]) -> str:
    """Return a deterministic checksum of a snapshot payload."""
    body = {key: value for key, value in payload.items() if key != "checksum"}
    return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()


def validate_snapshot(payload: Mapping[str, Any]) -> ValidationReport:
    """Validate the shape and checksum of an integration snapshot."""
    report = ValidationReport()
    if str(payload.get("version", "")) != SNAPSHOT_VERSION:
        report.error(
            "invalid_version",
            f"Unsupported snapshot version: {payload.get('version')}",
            "snapshot.version",
        )
    for section in ("manifests", "installations", "consents", "grants", "audit"):
        value = payload.get(section, ())
        if not isinstance(value, (list, tuple)):
            report.error("invalid_type", f"{section} must be a sequence", f"snapshot.{section}")
    for counter in ("sequence", "consent_sequence", "grant_sequence", "handoff_sequence"):
        value = payload.get(counter, 0)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            report.error("invalid_type", f"{counter} must be a non-negative integer", counter)
    expected = checksum_state(payload)
    if str(payload.get("checksum", "")) != expected:
        report.error(CODE_INVALID_CHECKSUM, "Snapshot checksum does not match", "snapshot.checksum")
    return report


def decode_snapshot(text: str) -> dict[str, Any]:
    """Decode snapshot JSON text produced by canonical encoding."""
    import json

    try:
        decoded = json.loads(text)
    except json.JSONDecodeError as error:
        raise StoreError(f"Invalid snapshot JSON: {error.msg}") from error
    if not isinstance(decoded, dict):
        raise StoreError("Snapshot JSON must be an object")
    return decoded


def encode_snapshot(payload: Mapping[str, Any]) -> str:
    """Encode a snapshot with canonical JSON."""
    return canonical_json(payload)


def secret_names_for(
    installations: Iterable[AdapterInstallation],
) -> tuple[str, ...]:
    """Return every secret name referenced by installations."""
    names: set[str] = set()
    for entry in installations:
        names.update(entry.secret_refs)
    return tuple(sorted(names))


def audit_digest(entries: Iterable[AuditEntry]) -> str:
    """Return a deterministic digest of audit entries."""
    values = [entry.as_dict() for entry in entries]
    return hashlib.sha256(canonical_json(values).encode("utf-8")).hexdigest()[:16]


def consent_digest(entries: Iterable[ConsentRecord]) -> str:
    """Return a deterministic digest of consent records."""
    values = [entry.as_dict() for entry in entries]
    return hashlib.sha256(canonical_json(values).encode("utf-8")).hexdigest()[:16]


def grant_map(entries: Iterable[GrantRecord]) -> dict[str, tuple[str, ...]]:
    """Group granted capabilities by adapter id."""
    grouped: dict[str, list[str]] = {}
    for entry in entries:
        if entry.granted:
            grouped.setdefault(entry.adapter_id, []).append(entry.capability.value)
    return {key: tuple(sorted(value)) for key, value in sorted(grouped.items())}


def latest_consent_map(entries: Iterable[ConsentRecord]) -> dict[str, str]:
    """Return the latest consent id per adapter."""
    result: dict[str, str] = {}
    for entry in entries:
        result[entry.adapter_id] = entry.consent_id
    return result


def consent_counts(entries: Iterable[ConsentRecord]) -> dict[str, int]:
    """Count consent records per decision."""
    counts = {decision.value: 0 for decision in ConsentDecision}
    for entry in entries:
        counts[entry.decision.value] += 1
    return counts
