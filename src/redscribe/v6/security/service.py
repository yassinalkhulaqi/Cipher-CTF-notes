"""The security service: sealing, rotation, recovery and privacy gating.

Every mutating operation is audited with bounded, secret-free details. The
service never keeps a passphrase or a plaintext secret in a field: passphrases
are consumed per call and plaintext lives only in local variables for the
duration of one method.

Privacy gating is deliberately simple to reason about:

* ``normal``   - everything is allowed, secret reads return plaintext.
* ``redacted`` - plaintext reads are refused at the boundary and replaced with a
  fixed marker; nothing is decrypted. Writes, rotation and scanning still work.
* ``locked``   - only changing the mode (with proof) and reading the audit log
  are allowed.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from redscribe.v6.foundation.types import (
    ApiEnvelope,
    ApiMeta,
    Severity,
    ValidationIssue,
    canonical_json,
)
from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.security.audit import AuditEntry
from redscribe.v6.security.crypto import (
    ByteSource,
    SecretsSource,
    digest_code,
    fresh_nonce,
    fresh_salt,
    generate_data_key,
    generate_recovery_code,
    open_sealed,
    passphrase_bytes,
    seal,
)
from redscribe.v6.security.errors import (
    ConflictError,
    EnvelopeIntegrityError,
    KeyringError,
    PrivacyLockedError,
    RecoveryCodeError,
    SecurityError,
    WeakPassphraseError,
)
from redscribe.v6.security.redaction import (
    DEFAULT_REDACTION_RULES,
    RedactionPolicy,
    RedactionRule,
    make_preview,
)
from redscribe.v6.security.scanning import (
    DEFAULT_RULES,
    DetectionRule,
    redact_preview,
    scan_secrets,
    summarize_findings,
)
from redscribe.v6.security.storage import SecretStore
from redscribe.v6.security.types import (
    DEFAULT_ITERATIONS,
    REDACTED_VALUE,
    AuditKind,
    KeySlot,
    KeySlotSummary,
    PrivacyCapability,
    PrivacyMode,
    PrivacyPolicy,
    PrivacyPosture,
    PrivacyState,
    RecoveryIssue,
    RecoveryOutcome,
    RecoveryStatus,
    RecoverySummary,
    RedactionResult,
    RotationResult,
    ScanFinding,
    ScanResult,
    ScanSummary,
    SealedRecord,
    SealedRecordSummary,
    SecretAccess,
    canonical_digest,
    normalize_recovery_code,
)
from redscribe.v6.security.validation import (
    validate_mode_payload,
    validate_passphrase,
    validate_recovery_code,
    validate_rotation_payload,
    validate_seal_payload,
)


def _first_message(report: ValidationReport) -> str:
    """Return the first issue message of a report."""
    first = report.first()
    return "Validation failed" if first is None else first.message


def ensure_passphrase(raw: str | bytes) -> bytes:
    """Validate a passphrase and return its bytes, raising a typed error."""
    report = validate_passphrase(raw)
    if not report.ok:
        raise WeakPassphraseError(_first_message(report))
    return passphrase_bytes(raw)


class SecurityService:
    """Facade over the sealed store, privacy state and audit chain."""

    def __init__(
        self,
        *,
        store: SecretStore | None = None,
        byte_source: ByteSource | None = None,
        policy: PrivacyPolicy | None = None,
        mode: PrivacyMode | str = PrivacyMode.NORMAL,
        iterations: int = DEFAULT_ITERATIONS,
        detection_rules: Iterable[DetectionRule] = DEFAULT_RULES,
        redaction_policy: RedactionPolicy | None = None,
        recovery_pepper: bytes = b"redscribe-recovery-v1",
    ) -> None:
        self.store = SecretStore() if store is None else store
        self.byte_source: ByteSource = SecretsSource() if byte_source is None else byte_source
        self.policy = PrivacyPolicy.default() if policy is None else policy
        self.iterations = iterations
        self.rules = tuple(detection_rules)
        self.redaction_policy = (
            RedactionPolicy(rules=DEFAULT_REDACTION_RULES)
            if redaction_policy is None
            else redaction_policy
        )
        self._pepper = recovery_pepper
        self._state = PrivacyState.for_mode(mode, self.policy)

    # ------------------------------------------------------------------ state

    @property
    def state(self) -> PrivacyState:
        """Return the active privacy state."""
        return self._state

    @property
    def mode(self) -> PrivacyMode:
        """Return the active privacy mode."""
        return self._state.mode

    def capabilities(self) -> tuple[str, ...]:
        """Return the granted capabilities in sorted order."""
        return self._state.capability_names()

    def allows(self, capability: PrivacyCapability | str) -> bool:
        """Return whether the active mode grants a capability."""
        return self._state.allows(capability)

    def _audit(
        self,
        kind: AuditKind,
        *,
        subject: str = "",
        details: Mapping[str, object] | None = None,
        severity: Severity = Severity.INFO,
    ) -> AuditEntry:
        """Append an audit entry with normalized details."""
        return self.store.audit.append(kind, subject=subject, details=details, severity=severity)

    def has_keyring(self) -> bool:
        """Return whether a wrapped data key exists."""
        return self.store.has_keyring()

    def slots(self) -> tuple[KeySlotSummary, ...]:
        """Return display-safe key slot summaries."""
        return tuple(slot.summary() for slot in self.store.slots())

    def active_slot(self) -> KeySlot | None:
        """Return the active wrapped-key slot."""
        return self.store.active_slot()

    def records(self) -> tuple[SealedRecordSummary, ...]:
        """Return display-safe record summaries, gated by the privacy mode."""
        self._state.require(PrivacyCapability.LIST_SECRET)
        return tuple(record.summary() for record in self.store.records())

    def recovery_records(self) -> tuple[RecoverySummary, ...]:
        """Return display-safe recovery summaries."""
        self._state.require(PrivacyCapability.MANAGE_RECOVERY)
        return tuple(record.summary() for record in self.store.recovery_records())

    # ------------------------------------------------------------------ keys

    def create_keyring(self, passphrase: str) -> KeySlotSummary:
        """Generate a data key and wrap it under a passphrase-derived key."""
        self._state.require(PrivacyCapability.WRITE_SECRET)
        if self.store.has_keyring():
            raise ConflictError("A keyring already exists; rotate it instead")
        secret = ensure_passphrase(passphrase)
        key_id = self.store.new_key_id()
        data_key = generate_data_key(self.byte_source, key_id)
        sealed_key = seal(
            secret,
            data_key.material,
            salt=fresh_salt(self.byte_source),
            nonce=fresh_nonce(self.byte_source),
            iterations=self.iterations,
        )
        slot = self.store.add_slot(sealed_key, data_key.id)
        self._audit(
            AuditKind.KEYRING_CREATED,
            subject=slot.id,
            details={
                "key": slot.key_id,
                "generation": slot.generation,
                "iterations": slot.iterations,
                "fingerprint": slot.sealed_key.fingerprint,
            },
            severity=Severity.SUCCESS,
        )
        return slot.summary()

    def rotate_keyring(self, old_passphrase: str, new_passphrase: str) -> RotationResult:
        """Re-wrap the data key under a new passphrase without touching payloads.

        Only the wrapping envelope changes. Every sealed record keeps its
        ciphertext, nonce and tag, which the method verifies by comparing
        envelope digests before and after.
        """
        self._state.require(PrivacyCapability.ROTATE_KEY)
        slot = self.store.active_slot()
        if slot is None:
            raise KeyringError("No active keyring to rotate")
        report = validate_rotation_payload(
            {"old_passphrase": old_passphrase, "new_passphrase": new_passphrase}
        )
        if not report.ok:
            raise ValueError(_first_message(report))
        old_secret = passphrase_bytes(old_passphrase)
        new_secret = passphrase_bytes(new_passphrase)
        data_key = open_sealed(old_secret, slot.sealed_key)
        before = self.store.record_checksums()
        rewrapped = seal(
            new_secret,
            data_key,
            salt=fresh_salt(self.byte_source),
            nonce=fresh_nonce(self.byte_source),
            iterations=self.iterations,
        )
        self.store.retire_slot(slot.id)
        new_slot = self.store.add_slot(rewrapped, slot.key_id)
        after = self.store.record_checksums()
        if before != after:
            raise KeyringError("Rotation modified sealed payloads")
        entry = self._audit(
            AuditKind.KEY_ROTATED,
            subject=new_slot.id,
            details={
                "key": new_slot.key_id,
                "generation": new_slot.generation,
                "records": len(after),
            },
            severity=Severity.WARNING,
        )
        return RotationResult(
            key_id=new_slot.key_id,
            old_slot=slot.id,
            new_slot=new_slot.id,
            generation=new_slot.generation,
            rewrapped_keys=1,
            records_untouched=len(after),
            audit_sequence=entry.sequence,
        )

    def _data_key_for(self, passphrase: str) -> bytes:
        """Unwrap the active data key or raise a keyring error."""
        slot = self.store.active_slot()
        if slot is None:
            raise KeyringError("No keyring exists; create one first")
        return open_sealed(passphrase_bytes(passphrase), slot.sealed_key)

    # ------------------------------------------------------------------ secrets

    def seal_secret(self, passphrase: str, name: str, value: str) -> SealedRecordSummary:
        """Seal a plaintext value under the active data key."""
        self._state.require(PrivacyCapability.WRITE_SECRET)
        report = validate_seal_payload({"passphrase": passphrase, "name": name, "value": value})
        if not report.ok:
            raise WeakPassphraseError(_first_message(report))
        data_key = self._data_key_for(passphrase)
        envelope = seal(
            data_key,
            value.encode("utf-8"),
            salt=fresh_salt(self.byte_source),
            nonce=fresh_nonce(self.byte_source),
            iterations=self.iterations,
        )
        key_id = self.store.active_slot()
        if key_id is None:  # pragma: no cover - _data_key_for already checked
            raise KeyringError("No active keyring")
        record = self.store.put_record(name, envelope, key_id.key_id)
        self._audit(
            AuditKind.SECRET_SEALED,
            subject=record.id,
            details={
                "name": record.name,
                "revision": record.revision,
                "size": record.size_bytes,
            },
            severity=Severity.SUCCESS,
        )
        return record.summary()

    def open_secret(self, passphrase: str, record_id: str) -> SecretAccess:
        """Open a sealed record, honoring the privacy mode.

        In ``redacted`` mode the method returns a fixed marker without ever
        decrypting, so plaintext cannot escape even with a valid passphrase.
        In ``locked`` mode it refuses and audits the attempt.
        """
        record = self.store.require_record(record_id)
        if self._state.locked:
            self._audit(
                AuditKind.SECRET_OPEN_DENIED,
                subject=record_id,
                details={"mode": self._state.mode.value},
                severity=Severity.WARNING,
            )
            raise PrivacyLockedError(
                "Secrets are locked; unlock the privacy mode first",
                details={"mode": self._state.mode.value},
            )
        if self._state.redacted:
            self._audit(
                AuditKind.SECRET_OPENED,
                subject=record_id,
                details={"mode": self._state.mode.value, "redacted": True},
            )
            return SecretAccess(
                record_id=record.id,
                name=record.name,
                value=REDACTED_VALUE,
                redacted=True,
                mode=self._state.mode,
            )
        self._state.require(PrivacyCapability.READ_SECRET)
        data_key = self._data_key_for(passphrase)
        plaintext = open_sealed(data_key, record.envelope).decode("utf-8")
        self._audit(
            AuditKind.SECRET_OPENED,
            subject=record_id,
            details={"mode": self._state.mode.value, "redacted": False},
        )
        return SecretAccess(
            record_id=record.id,
            name=record.name,
            value=plaintext,
            redacted=False,
            mode=self._state.mode,
        )

    def record_by_name(self, name: str) -> SealedRecordSummary | None:
        """Return a record summary by unique name."""
        self._state.require(PrivacyCapability.LIST_SECRET)
        record: SealedRecord | None = self.store.record_by_name(name)
        return None if record is None else record.summary()

    # ------------------------------------------------------------------ recovery

    def issue_recovery_codes(self, count: int = 5) -> RecoveryIssue:
        """Generate single-use recovery codes; plaintext is returned once."""
        self._state.require(PrivacyCapability.MANAGE_RECOVERY)
        if not isinstance(count, int) or isinstance(count, bool) or not 1 <= count <= 20:
            raise ValueError("Recovery count must be between 1 and 20")
        codes: list[str] = []
        summaries: list[RecoverySummary] = []
        for _ in range(count):
            code = generate_recovery_code(self.byte_source)
            record = self.store.add_recovery(digest_code(code, pepper=self._pepper))
            codes.append(code)
            summaries.append(record.summary())
        first = summaries[0].sequence
        last = summaries[-1].sequence
        self._audit(
            AuditKind.RECOVERY_ISSUED,
            details={"count": count, "first": first, "last": last},
            severity=Severity.WARNING,
        )
        return RecoveryIssue(
            codes=tuple(codes),
            summaries=tuple(summaries),
            first_sequence=first,
            last_sequence=last,
        )

    def consume_recovery_code(self, code: str) -> RecoveryOutcome:
        """Consume a recovery code exactly once."""
        self._state.require(PrivacyCapability.MANAGE_RECOVERY)
        report = validate_recovery_code(code)
        if not report.ok:
            self._audit(
                AuditKind.RECOVERY_REJECTED,
                details={"reason": "malformed"},
                severity=Severity.WARNING,
            )
            raise RecoveryCodeError(_first_message(report))
        digest = digest_code(code, pepper=self._pepper)
        record = self.store.recovery_by_digest(digest)
        if record is None:
            self._audit(
                AuditKind.RECOVERY_REJECTED,
                details={"reason": "unknown"},
                severity=Severity.WARNING,
            )
            return RecoveryOutcome(
                status=RecoveryStatus.UNKNOWN,
                remaining=self.store.remaining_recovery(),
                message="Recovery code is not recognized",
            )
        if record.consumed:
            self._audit(
                AuditKind.RECOVERY_REJECTED,
                subject=record.id,
                details={"reason": "already_used"},
                severity=Severity.WARNING,
            )
            return RecoveryOutcome(
                status=RecoveryStatus.ALREADY_USED,
                record_id=record.id,
                remaining=self.store.remaining_recovery(),
                message="Recovery code was already used",
            )
        try:
            consumed = self.store.consume_recovery(digest)
        except ValueError:
            return RecoveryOutcome(
                status=RecoveryStatus.ALREADY_USED,
                record_id=record.id,
                remaining=self.store.remaining_recovery(),
                message="Recovery code was already used",
            )
        self._audit(
            AuditKind.RECOVERY_CONSUMED,
            subject=consumed.id,
            details={"remaining": self.store.remaining_recovery()},
            severity=Severity.WARNING,
        )
        return RecoveryOutcome(
            status=RecoveryStatus.CONSUMED,
            record_id=consumed.id,
            remaining=self.store.remaining_recovery(),
            message="Recovery code consumed",
        )

    def verify_recovery_code(self, code: str) -> bool:
        """Check a recovery code without consuming it, for unlock proofs."""
        try:
            normalized = normalize_recovery_code(code)
        except ValueError:
            return False
        record = self.store.recovery_by_digest(digest_code(normalized, pepper=self._pepper))
        return record is not None and not record.consumed

    # ------------------------------------------------------------------ privacy

    def set_mode(
        self,
        mode: PrivacyMode | str,
        *,
        reason: str = "",
        proof: str | None = None,
    ) -> PrivacyState:
        """Change the privacy mode, requiring proof to leave ``locked``.

        In ``locked`` mode a passphrase or an unused recovery code proves the
        caller may unlock. Verification never consumes the code; consumption is
        a separate, explicit action.
        """
        self._state.require(PrivacyCapability.CHANGE_MODE)
        report = validate_mode_payload({"mode": mode, "reason": reason, "proof": proof})
        if not report.ok:
            raise ValueError(_first_message(report))
        target = PrivacyMode.parse(mode)
        current = self._state.mode
        if target is current:
            return self._state
        if current is PrivacyMode.LOCKED and target is not PrivacyMode.LOCKED:
            self._verify_unlock_proof(proof)
        sequence = self.store.allocate_sequence()
        next_state = self._state.transition(
            target,
            self.policy,
            reason=reason,
            sequence=sequence,
        )
        self._state = next_state
        self._audit(
            AuditKind.MODE_CHANGED,
            details={
                "from": current.value,
                "to": target.value,
                "reason": reason[:120],
            },
            severity=Severity.WARNING,
        )
        return next_state

    def _verify_unlock_proof(self, proof: str | None) -> None:
        """Accept a passphrase, an unused recovery code, or an empty keyring."""
        if not self.store.has_keyring() and not self.store.recovery_records():
            return
        if proof is None or not proof:
            raise PrivacyLockedError("Unlocking requires a passphrase or recovery code")
        if self.verify_recovery_code(proof):
            return
        slot = self.store.active_slot()
        if slot is not None:
            try:
                open_sealed(passphrase_bytes(proof), slot.sealed_key)
            except (EnvelopeIntegrityError, SecurityError):
                pass
            else:
                return
        raise PrivacyLockedError("Unlock proof was rejected")

    # ------------------------------------------------------------------ scanning

    def scan_text(self, text: str, *, include_entropy: bool = True) -> ScanResult:
        """Scan text for secrets and return masked findings."""
        self._state.require(PrivacyCapability.SCAN)
        findings = scan_secrets(
            text,
            self.rules,
            include_entropy=include_entropy,
        )
        summary: ScanSummary = summarize_findings(findings)
        self._audit(
            AuditKind.SCAN_RUN,
            details={
                "findings": summary.total,
                "highest": summary.highest.value,
                "length": len(text),
            },
        )
        return ScanResult(
            findings=findings,
            summary=summary,
            redacted_preview=redact_preview(text, findings),
            text_length=len(text),
        )

    def redact_text(
        self,
        text: str,
        rules: Iterable[RedactionRule] | None = None,
    ) -> RedactionResult:
        """Redact text with the configured or supplied rules."""
        self._state.require(PrivacyCapability.REDACT)
        policy = self.redaction_policy if rules is None else RedactionPolicy(rules=tuple(rules))
        result = policy.redact(text)
        self._audit(
            AuditKind.TEXT_REDACTED,
            details={"replacements": result.replacements, "rules": ",".join(sorted(result.counts))},
        )
        return result

    def preview(self, text: str, *, limit: int = 120) -> str:
        """Return a log-safe redacted preview."""
        return make_preview(text, self.redaction_policy, limit=limit).text

    # ------------------------------------------------------------------ reporting

    def posture(self) -> PrivacyPosture:
        """Return a deterministic posture summary."""
        active = self.store.active_slot()
        digest = self.store.audit.digest()
        recovery = self.store.recovery_records()
        capabilities = list(self._state.capability_names())
        payload: dict[str, object] = {
            "mode": self._state.mode.value,
            "capabilities": capabilities,
            "locked": self._state.locked,
            "slots": len(self.store.slots()),
            "active_generation": 0 if active is None else active.generation,
            "records": len(self.store.records()),
            "recovery_issued": len(recovery),
            "recovery_available": self.store.remaining_recovery(),
            "audit_events": digest.count,
            "audit_head": digest.head,
        }
        return PrivacyPosture(
            mode=self._state.mode,
            capabilities=tuple(capabilities),
            locked=self._state.locked,
            slots=len(self.store.slots()),
            active_generation=0 if active is None else active.generation,
            records=len(self.store.records()),
            recovery_issued=len(recovery),
            recovery_available=self.store.remaining_recovery(),
            audit_events=digest.count,
            audit_head=digest.head,
            checksum=canonical_digest(payload),
        )

    def audit_entries(
        self,
        *,
        kind: AuditKind | str | None = None,
        minimum: Severity | str | None = None,
        limit: int = 50,
    ) -> tuple[AuditEntry, ...]:
        """Return recent audit entries, newest last."""
        self._state.require(PrivacyCapability.VIEW_AUDIT)
        return self.store.audit.query(kind=kind, minimum=minimum, limit=limit)

    def audit_digest(self) -> dict[str, object]:
        """Return the audit digest, gated by the audit capability."""
        self._state.require(PrivacyCapability.VIEW_AUDIT)
        return self.store.audit.digest().as_dict()

    def verify_integrity(self) -> ValidationReport:
        """Validate stores, envelopes and the audit chain, then audit it."""
        report = ValidationReport()
        report.extend(self.store.integrity_check())
        for envelope in self.store.all_envelopes():
            if not envelope.compatible_with(envelope):
                report.error("incompatible_envelope", "Envelope algorithms disagree")
        for slot in self.store.slots():
            if slot.sealed_key.ciphertext and len(slot.sealed_key.ciphertext) != 32:
                report.error("invalid_wrapped_key", "Wrapped key has the wrong size", slot.id)
        if self._state.capabilities != self.policy.capabilities_for(self._state.mode):
            report.error(
                "capability_drift",
                "Privacy capabilities do not match the policy",
                "capabilities",
            )
        self._audit(
            AuditKind.INTEGRITY_CHECKED,
            details={"issues": len(report.issues), "valid": report.ok},
        )
        return report

    # ------------------------------------------------------------------ snapshot

    def snapshot(self) -> dict[str, object]:
        """Export a full snapshot including privacy state."""
        self._state.require(PrivacyCapability.EXPORT)
        payload = {
            "version": 1,
            "store": self.store.snapshot(),
            "privacy": self._state.as_dict(),
            "policy": self.policy.as_dict(),
        }
        self._audit(
            AuditKind.SNAPSHOT_EXPORTED,
            details={"records": len(self.store.records())},
        )
        return payload

    def restore(self, payload: Mapping[str, object]) -> None:
        """Restore a snapshot produced by :meth:`snapshot`.

        Restoring is an administrative action gated by the same capability as
        exporting, so a locked session cannot be replaced by an imported one.
        """
        self._state.require(PrivacyCapability.EXPORT)
        if not isinstance(payload, Mapping):
            raise ValueError("Snapshot must be a mapping")
        store_payload = payload.get("store")
        if not isinstance(store_payload, Mapping):
            raise ValueError("Snapshot is missing its store section")
        privacy_payload = payload.get("privacy", {})
        if not isinstance(privacy_payload, Mapping):
            raise ValueError("Snapshot privacy section must be a mapping")
        self.store.restore(store_payload)
        mode = PrivacyMode.parse(str(privacy_payload.get("mode", PrivacyMode.NORMAL.value)))
        self._state = PrivacyState.for_mode(
            mode,
            self.policy,
            revision=int(str(privacy_payload.get("revision", 0))),
            reason=str(privacy_payload.get("reason", "")),
            since_sequence=int(str(privacy_payload.get("since_sequence", 0))),
        )
        self._audit(
            AuditKind.SNAPSHOT_IMPORTED,
            details={"records": len(self.store.records())},
            severity=Severity.WARNING,
        )

    def reset(self) -> None:
        """Clear all material, audit history and privacy state."""
        self.store.clear()
        self._state = PrivacyState.for_mode(PrivacyMode.NORMAL, self.policy)

    # ------------------------------------------------------------------ metadata

    def describe(self) -> dict[str, object]:
        """Return a deterministic description for clients and docs."""
        return {
            "version": "6.0",
            "mode": self._state.mode.value,
            "capabilities": list(self._state.capability_names()),
            "policy": self.policy.as_dict(),
            "rules": [rule.id for rule in self.rules],
            "redaction_rules": list(self.redaction_policy.ids()),
            "store": self.store.describe(),
        }

    def envelope_for(self, record_id: str) -> dict[str, object] | None:
        """Return the wire envelope of a record without decrypting it."""
        record = self.store.record(record_id)
        return None if record is None else record.envelope.as_dict()

    def meta(self, request_id: str = "", total: int = 0) -> ApiMeta:
        """Build API metadata for a reply."""
        return ApiMeta(request_id=request_id, total=total)

    def envelope(self, data: object, request_id: str = "") -> ApiEnvelope[object]:
        """Wrap data in the shared API envelope."""
        return ApiEnvelope(data=data, meta=self.meta(request_id))

    def issues_for_mode(self, mode: PrivacyMode | str) -> tuple[ValidationIssue, ...]:
        """Return validation issues for a candidate mode."""
        report = validate_mode_payload({"mode": mode})
        return report.issues

    def findings_preview(self, findings: Iterable[ScanFinding]) -> str:
        """Render a compact, masked summary of scan findings."""
        return canonical_json(
            [
                {
                    "rule": finding.rule_id,
                    "line": finding.line,
                    "preview": finding.preview,
                }
                for finding in findings
            ]
        )
