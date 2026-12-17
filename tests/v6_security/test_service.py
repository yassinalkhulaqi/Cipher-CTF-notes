"""Tests for the security service facade."""

from __future__ import annotations

import pytest

from redscribe.v6.security import (
    DeterministicByteSource,
    SecurityService,
)
from redscribe.v6.security.errors import (
    CapabilityDeniedError,
    ConflictError,
    EnvelopeIntegrityError,
    KeyringError,
    PrivacyLockedError,
    RecordNotFoundError,
    RecoveryCodeError,
    WeakPassphraseError,
)
from redscribe.v6.security.types import (
    AuditKind,
    PrivacyCapability,
    PrivacyMode,
    RecoveryStatus,
    SecretKind,
)

PASSPHRASE = "correct horse battery staple!"
NEW_PASSPHRASE = "a brand new passphrase 42!"
SECRET_VALUE = "AKIAIOSFODNN7EXAMPLE"


def seeded(seed: bytes = b"service") -> SecurityService:
    return SecurityService(
        byte_source=DeterministicByteSource(seed=seed),
        iterations=10_000,
    )


class TestKeyring:
    def test_create_keyring(self) -> None:
        service = seeded()
        assert not service.has_keyring()
        slot = service.create_keyring(PASSPHRASE)
        assert service.has_keyring()
        assert slot.generation == 1
        assert slot.id == "ks-000001"
        assert slot.key_id == "dk-000001"
        assert service.slots() == (slot,)
        assert service.active_slot() is not None

    def test_duplicate_keyring_is_conflict(self) -> None:
        service = seeded()
        service.create_keyring(PASSPHRASE)
        with pytest.raises(ConflictError):
            service.create_keyring(PASSPHRASE)

    def test_weak_passphrase_rejected(self) -> None:
        service = seeded()
        with pytest.raises(WeakPassphraseError, match="Passphrase"):
            service.create_keyring("short")

    def test_rotation_rewraps_without_touching_records(self) -> None:
        service = seeded()
        service.create_keyring(PASSPHRASE)
        record = service.seal_secret(PASSPHRASE, "api-key", SECRET_VALUE)
        before = service.store.record_checksums()
        result = service.rotate_keyring(PASSPHRASE, NEW_PASSPHRASE)
        after = service.store.record_checksums()
        assert result.generation == 2
        assert result.rewrapped_keys == 1
        assert result.records_untouched == 1
        assert before == after
        assert service.open_secret(NEW_PASSPHRASE, record.id).value == SECRET_VALUE
        with pytest.raises(EnvelopeIntegrityError):
            service.open_secret(PASSPHRASE, record.id)

    def test_rotation_without_keyring(self) -> None:
        with pytest.raises(KeyringError):
            seeded().rotate_keyring(PASSPHRASE, NEW_PASSPHRASE)

    def test_rotation_with_wrong_old_passphrase(self) -> None:
        service = seeded()
        service.create_keyring(PASSPHRASE)
        with pytest.raises(EnvelopeIntegrityError):
            service.rotate_keyring(NEW_PASSPHRASE + " wrong", NEW_PASSPHRASE)
        assert service.posture().active_generation == 1

    def test_rotation_rejects_same_passphrase(self) -> None:
        service = seeded()
        service.create_keyring(PASSPHRASE)
        with pytest.raises(ValueError, match="differ"):
            service.rotate_keyring(PASSPHRASE, PASSPHRASE)


class TestSecrets:
    def test_seal_and_open(self) -> None:
        service = seeded()
        service.create_keyring(PASSPHRASE)
        summary = service.seal_secret(PASSPHRASE, "api-key", SECRET_VALUE)
        assert summary.name == "api-key"
        assert service.records() == (summary,)
        access = service.open_secret(PASSPHRASE, summary.id)
        assert access.value == SECRET_VALUE
        assert not access.redacted
        assert access.mode is PrivacyMode.NORMAL

    def test_open_with_wrong_passphrase(self) -> None:
        service = seeded()
        service.create_keyring(PASSPHRASE)
        record = service.seal_secret(PASSPHRASE, "api-key", SECRET_VALUE)
        with pytest.raises(EnvelopeIntegrityError):
            service.open_secret(NEW_PASSPHRASE + " nope", record.id)

    def test_open_unknown_record(self) -> None:
        service = seeded()
        service.create_keyring(PASSPHRASE)
        with pytest.raises(RecordNotFoundError, match="Unknown sealed record"):
            service.open_secret(PASSPHRASE, "sec-999999")

    def test_revision_on_same_name(self) -> None:
        service = seeded()
        service.create_keyring(PASSPHRASE)
        first = service.seal_secret(PASSPHRASE, "api-key", "one")
        second = service.seal_secret(PASSPHRASE, "api-key", "two")
        assert first.id == second.id
        assert second.revision == 2
        assert service.open_secret(PASSPHRASE, first.id).value == "two"
        assert service.record_by_name("api-key") == second

    def test_seal_requires_keyring(self) -> None:
        with pytest.raises(KeyringError):
            seeded().seal_secret(PASSPHRASE, "api-key", "value")

    def test_seal_validates_payload(self) -> None:
        service = seeded()
        service.create_keyring(PASSPHRASE)
        with pytest.raises(WeakPassphraseError, match="Secret name"):
            service.seal_secret(PASSPHRASE, "", "value")
        with pytest.raises(WeakPassphraseError, match="Secret value"):
            service.seal_secret(PASSPHRASE, "name", "")

    def test_envelope_for(self) -> None:
        service = seeded()
        service.create_keyring(PASSPHRASE)
        record = service.seal_secret(PASSPHRASE, "api-key", SECRET_VALUE)
        wire = service.envelope_for(record.id)
        assert wire is not None
        assert wire["v"] == 1
        assert service.envelope_for("sec-9") is None


class TestRecovery:
    def test_issue_and_consume(self) -> None:
        service = seeded()
        issued = service.issue_recovery_codes(3)
        assert issued.count == 3
        assert all(code.count("-") == 3 for code in issued.codes)
        assert len(service.recovery_records()) == 3
        outcome = service.consume_recovery_code(issued.codes[0])
        assert outcome.status is RecoveryStatus.CONSUMED
        assert outcome.remaining == 2
        again = service.consume_recovery_code(issued.codes[0])
        assert again.status is RecoveryStatus.ALREADY_USED
        unknown = service.consume_recovery_code("ABCD-EFGH-JKLM-NPQR")
        assert unknown.status is RecoveryStatus.UNKNOWN

    def test_codes_are_not_stored_in_plaintext(self) -> None:
        service = seeded()
        issued = service.issue_recovery_codes(1)
        snapshot_text = str(service.snapshot())
        assert issued.codes[0] not in snapshot_text
        assert issued.codes[0].replace("-", "") not in snapshot_text

    def test_malformed_code_raises(self) -> None:
        service = seeded()
        with pytest.raises(RecoveryCodeError):
            service.consume_recovery_code("not-a-code")

    def test_count_bounds(self) -> None:
        service = seeded()
        with pytest.raises(ValueError):
            service.issue_recovery_codes(0)
        with pytest.raises(ValueError):
            service.issue_recovery_codes(21)

    def test_verify_without_consuming(self) -> None:
        service = seeded()
        issued = service.issue_recovery_codes(1)
        assert service.verify_recovery_code(issued.codes[0])
        assert not service.verify_recovery_code("ABCD-EFGH-JKLM-NPQR")
        service.consume_recovery_code(issued.codes[0])
        assert not service.verify_recovery_code(issued.codes[0])

    def test_codes_deterministic_for_a_seed(self) -> None:
        first = seeded(b"same").issue_recovery_codes(2)
        second = seeded(b"same").issue_recovery_codes(2)
        assert first.codes == second.codes


class TestPrivacyModes:
    def test_redacted_mode_never_decrypts(self) -> None:
        service = seeded()
        service.create_keyring(PASSPHRASE)
        record = service.seal_secret(PASSPHRASE, "api-key", SECRET_VALUE)
        service.set_mode(PrivacyMode.REDACTED)
        access = service.open_secret("wrong passphrase entirely", record.id)
        assert access.redacted
        assert access.value == "[redacted]"
        assert SECRET_VALUE not in access.value
        assert PrivacyCapability.READ_SECRET.value not in service.capabilities()

    def test_locked_mode_denies_reads(self) -> None:
        service = seeded()
        service.create_keyring(PASSPHRASE)
        record = service.seal_secret(PASSPHRASE, "api-key", SECRET_VALUE)
        service.set_mode(PrivacyMode.LOCKED)
        assert service.mode is PrivacyMode.LOCKED
        with pytest.raises(PrivacyLockedError):
            service.open_secret(PASSPHRASE, record.id)
        with pytest.raises(CapabilityDeniedError):
            service.scan_text("text")
        assert [entry.kind for entry in service.audit_entries(limit=2)][
            -1
        ] is AuditKind.SECRET_OPEN_DENIED

    def test_unlock_with_passphrase(self) -> None:
        service = seeded()
        service.create_keyring(PASSPHRASE)
        service.set_mode(PrivacyMode.LOCKED)
        with pytest.raises(PrivacyLockedError):
            service.set_mode(PrivacyMode.NORMAL)
        with pytest.raises(PrivacyLockedError):
            service.set_mode(PrivacyMode.NORMAL, proof="wrong passphrase value")
        state = service.set_mode(PrivacyMode.NORMAL, proof=PASSPHRASE)
        assert state.mode is PrivacyMode.NORMAL

    def test_unlock_with_recovery_code_does_not_consume(self) -> None:
        service = seeded()
        issued = service.issue_recovery_codes(1)
        service.set_mode(PrivacyMode.LOCKED)
        service.set_mode(PrivacyMode.NORMAL, proof=issued.codes[0])
        assert service.recovery_records()[0].consumed is False

    def test_locking_needs_no_proof(self) -> None:
        service = seeded()
        service.set_mode(PrivacyMode.LOCKED)
        assert service.mode is PrivacyMode.LOCKED

    def test_unlock_without_material_is_allowed(self) -> None:
        service = seeded()
        service.set_mode(PrivacyMode.LOCKED)
        assert service.set_mode(PrivacyMode.NORMAL).mode is PrivacyMode.NORMAL

    def test_same_mode_is_noop(self) -> None:
        service = seeded()
        state = service.set_mode(PrivacyMode.NORMAL)
        assert state.revision == 0

    def test_invalid_mode_payload(self) -> None:
        with pytest.raises(ValueError):
            seeded().set_mode("open")
        with pytest.raises(ValueError):
            seeded().set_mode(PrivacyMode.NORMAL, reason=5)  # type: ignore[arg-type]


class TestScanningAndRedaction:
    def test_scan(self) -> None:
        service = seeded()
        result = service.scan_text(f"aws {SECRET_VALUE}")
        assert result.summary.total >= 1
        assert SECRET_VALUE not in str(result.as_dict())
        assert result.as_dict()["summary"]["highest"] == "high"

    def test_scan_by_kind(self) -> None:
        service = seeded()
        result = service.scan_text("token ghp_" + "a1B2c3D4e5" * 4, include_entropy=False)
        assert result.by_kind(SecretKind.TOKEN)
        assert result.highest().value == "high"

    def test_redact(self) -> None:
        service = seeded()
        result = service.redact_text("password=hunter2hunter2")
        assert "hunter2hunter2" not in result.text
        assert result.replacements == 1

    def test_preview(self) -> None:
        service = seeded()
        preview = service.preview(f"key {SECRET_VALUE}")
        assert SECRET_VALUE not in preview

    def test_findings_preview_is_masked(self) -> None:
        service = seeded()
        result = service.scan_text(f"aws {SECRET_VALUE}")
        rendered = service.findings_preview(result.findings)
        assert SECRET_VALUE not in rendered
        assert "aws.access_key" in rendered


class TestPostureAndAudit:
    def test_posture_is_deterministic(self) -> None:
        first = seeded()
        second = seeded()
        assert first.posture() == second.posture()
        assert first.posture().checksum == second.posture().checksum
        assert first.posture().as_dict()["mode"] == "normal"

    def test_posture_counts(self) -> None:
        service = seeded()
        service.create_keyring(PASSPHRASE)
        service.seal_secret(PASSPHRASE, "api-key", SECRET_VALUE)
        service.issue_recovery_codes(2)
        posture = service.posture()
        assert posture.records == 1
        assert posture.recovery_issued == 2
        assert posture.recovery_available == 2
        assert posture.active_generation == 1
        assert posture.audit_events >= 3
        assert posture.audit_head

    def test_audit_filters(self) -> None:
        service = seeded()
        service.create_keyring(PASSPHRASE)
        service.seal_secret(PASSPHRASE, "api-key", SECRET_VALUE)
        entries = service.audit_entries(kind=AuditKind.SECRET_SEALED)
        assert len(entries) == 1
        assert entries[0].subject == "sec-000001"
        assert service.audit_digest()["count"] == len(service.store.audit)

    def test_audit_never_contains_secrets(self) -> None:
        service = seeded()
        service.create_keyring(PASSPHRASE)
        service.seal_secret(PASSPHRASE, "api-key", SECRET_VALUE)
        issued = service.issue_recovery_codes(1)
        rendered = str([entry.as_dict() for entry in service.audit_entries()])
        assert PASSPHRASE not in rendered
        assert SECRET_VALUE not in rendered
        assert issued.codes[0] not in rendered

    def test_integrity_check(self) -> None:
        service = seeded()
        service.create_keyring(PASSPHRASE)
        service.seal_secret(PASSPHRASE, "api-key", SECRET_VALUE)
        report = service.verify_integrity()
        assert report.ok, report.issues
        assert service.store.is_valid()

    def test_integrity_check_after_restore(self) -> None:
        service = seeded()
        service.create_keyring(PASSPHRASE)
        snapshot = service.snapshot()
        restored = seeded()
        restored.restore(snapshot)
        assert restored.verify_integrity().ok
        assert restored.posture().records == 0

    def test_describe(self) -> None:
        description = seeded().describe()
        assert description["mode"] == "normal"
        assert "secret.read" in description["capabilities"]  # type: ignore[operator]
        assert description["policy"]  # type: ignore[index]


class TestSnapshotAndReset:
    def test_roundtrip_preserves_everything(self) -> None:
        service = seeded()
        service.create_keyring(PASSPHRASE)
        record = service.seal_secret(PASSPHRASE, "api-key", SECRET_VALUE)
        service.issue_recovery_codes(1)
        service.set_mode(PrivacyMode.REDACTED)
        snapshot = service.snapshot()
        restored = seeded(b"other")
        restored.restore(snapshot)
        assert restored.mode is PrivacyMode.REDACTED
        assert restored.records()[0].id == record.id
        assert restored.posture().records == 1
        assert restored.store.record_checksums() == service.store.record_checksums()

    def test_snapshot_requires_export_capability(self) -> None:
        service = seeded()
        service.set_mode(PrivacyMode.LOCKED)
        with pytest.raises(CapabilityDeniedError):
            service.snapshot()

    def test_restore_rejects_bad_payloads(self) -> None:
        service = seeded()
        with pytest.raises(ValueError):
            service.restore("text")  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            service.restore({})
        with pytest.raises(ValueError):
            service.restore({"store": {}, "privacy": "text"})

    def test_reset(self) -> None:
        service = seeded()
        service.create_keyring(PASSPHRASE)
        service.set_mode(PrivacyMode.LOCKED)
        service.reset()
        assert service.mode is PrivacyMode.NORMAL
        assert not service.has_keyring()
        assert service.posture().audit_events == 0

    def test_meta_and_envelope_helpers(self) -> None:
        service = seeded()
        meta = service.meta("req-1", total=2)
        assert meta.request_id == "req-1"
        assert meta.total == 2
        envelope = service.envelope({"ok": True}, "req-1")
        assert envelope.as_dict()["data"] == {"ok": True}
        assert service.issues_for_mode("open")


class TestDeterminism:
    def test_same_seed_same_snapshot(self) -> None:
        def build() -> dict[str, object]:
            service = seeded(b"deterministic")
            service.create_keyring(PASSPHRASE)
            service.seal_secret(PASSPHRASE, "api-key", SECRET_VALUE)
            service.rotate_keyring(PASSPHRASE, NEW_PASSPHRASE)
            service.issue_recovery_codes(1)
            return service.snapshot()

        assert build() == build()

    def test_different_seed_different_envelope(self) -> None:
        first = seeded(b"one")
        second = seeded(b"two")
        first.create_keyring(PASSPHRASE)
        second.create_keyring(PASSPHRASE)
        assert first.slots()[0].fingerprint != second.slots()[0].fingerprint
