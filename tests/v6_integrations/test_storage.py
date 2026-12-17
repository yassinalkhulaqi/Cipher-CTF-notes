"""Tests for integration storage, snapshots and integrity checks."""

from __future__ import annotations

import pytest

from redscribe.v6.integrations.service import markdown_exporter_manifest
from redscribe.v6.integrations.storage import (
    SNAPSHOT_VERSION,
    IntegrationStore,
    StoreError,
    audit_digest,
    checksum_state,
    consent_counts,
    consent_digest,
    decode_snapshot,
    encode_snapshot,
    grant_map,
    latest_consent_map,
    secret_names_for,
    validate_snapshot,
)
from redscribe.v6.integrations.types import (
    AdapterCapability,
    AdapterInstallation,
    AuditAction,
    AuditOutcome,
    ConsentDecision,
    ConsentRecord,
    GrantRecord,
)


def consent(store: IntegrationStore, adapter_id: str = "demo-adapter") -> ConsentRecord:
    return ConsentRecord(
        consent_id=store.next_consent_id(),
        adapter_id=adapter_id,
        capabilities=frozenset({AdapterCapability.READ}),
        decision=ConsentDecision.GRANTED,
        sequence=store.next_sequence(),
    )


def installed(store: IntegrationStore) -> AdapterInstallation:
    manifest = markdown_exporter_manifest()
    store.put_manifest(manifest)
    installation = AdapterInstallation(manifest.id, manifest, installed_sequence=1)
    store.put_installation(installation)
    return installation


class TestSequences:
    def test_general_sequence(self) -> None:
        store = IntegrationStore()
        assert store.sequence == 0
        assert store.next_sequence() == 1
        assert store.next_sequence() == 2
        assert store.sequence == 2

    def test_consent_and_handoff_ids(self) -> None:
        store = IntegrationStore()
        assert store.next_consent_id() == "consent-000001"
        assert store.next_consent_id() == "consent-000002"
        assert store.next_handoff_id() == "handoff-000001"
        assert store.handoff_sequence == 1

    def test_grant_revision(self) -> None:
        store = IntegrationStore()
        assert store.next_grant_revision() == 1
        assert store.next_grant_revision() == 2


class TestManifestStore:
    def test_put_get_remove(self) -> None:
        store = IntegrationStore()
        manifest = markdown_exporter_manifest()
        assert store.put_manifest(manifest) is manifest
        assert store.get_manifest(manifest.id) is manifest
        assert store.manifest_ids() == (manifest.id,)
        assert store.manifests() == (manifest,)
        assert store.remove_manifest(manifest.id)
        assert not store.remove_manifest(manifest.id)
        assert store.get_manifest(manifest.id) is None

    def test_rejects_wrong_type(self) -> None:
        store = IntegrationStore()
        with pytest.raises(StoreError, match="AdapterManifest"):
            store.put_manifest("nope")  # type: ignore[arg-type]

    def test_installation_lifecycle(self) -> None:
        store = IntegrationStore()
        installation = installed(store)
        assert len(store) == 1
        assert store.get_installation(installation.adapter_id) == installation
        assert store.installations() == (installation,)
        assert store.remove_installation(installation.adapter_id)
        assert len(store) == 0

    def test_installation_wrong_type(self) -> None:
        store = IntegrationStore()
        with pytest.raises(StoreError, match="AdapterInstallation"):
            store.put_installation({})  # type: ignore[arg-type]


class TestConsentStore:
    def test_append_and_filter(self) -> None:
        store = IntegrationStore()
        first = consent(store)
        second = consent(store, "other-adapter")
        store.record_consent(first)
        store.record_consent(second)
        assert store.consents() == (first, second)
        assert store.consents("demo-adapter") == (first,)

    def test_contiguous_ids(self) -> None:
        store = IntegrationStore()
        records = []
        for _ in range(3):
            record = consent(store)
            store.record_consent(record)
            records.append(record)
        assert [entry.consent_id for entry in store.consents()] == [
            "consent-000001",
            "consent-000002",
            "consent-000003",
        ]

    def test_gap_rejected(self) -> None:
        store = IntegrationStore()
        store.record_consent(consent(store))
        skip = ConsentRecord(
            "consent-000005",
            "demo-adapter",
            frozenset({"read"}),
            ConsentDecision.GRANTED,
        )
        with pytest.raises(StoreError, match="contiguous"):
            store.record_consent(skip)

    def test_latest_consent(self) -> None:
        store = IntegrationStore()
        granted = consent(store)
        store.record_consent(granted)
        denied = ConsentRecord(
            store.next_consent_id(),
            "demo-adapter",
            frozenset({"read"}),
            ConsentDecision.DENIED,
            sequence=store.next_sequence(),
        )
        store.record_consent(denied)
        latest = store.latest_consent("demo-adapter", AdapterCapability.READ)
        assert latest == denied
        assert store.latest_consent("demo-adapter") == denied
        assert store.latest_consent("other-adapter") is None

    def test_wrong_type(self) -> None:
        store = IntegrationStore()
        with pytest.raises(StoreError, match="ConsentRecord"):
            store.record_consent("nope")  # type: ignore[arg-type]


class TestGrantStore:
    def test_put_get_remove(self) -> None:
        store = IntegrationStore()
        record = GrantRecord(
            "demo-adapter",
            AdapterCapability.READ,
            True,
            "consent-000001",
            sequence=2,
        )
        store.put_grant(record)
        assert store.get_grant("demo-adapter", "read") == record
        assert store.grants() == (record,)
        assert store.grants("other") == ()
        assert store.remove_grant("demo-adapter", "read")
        assert not store.remove_grant("demo-adapter", "read")

    def test_wrong_type(self) -> None:
        store = IntegrationStore()
        with pytest.raises(StoreError, match="GrantRecord"):
            store.put_grant({})  # type: ignore[arg-type]


class TestAuditStore:
    def test_append(self) -> None:
        store = IntegrationStore()
        first = store.append_audit(AuditAction.INSTALL, adapter_id="demo-adapter")
        second = store.append_audit(
            "invoke",
            outcome="ok",
            adapter_id="demo-adapter",
            command_id="run",
            message="done",
            fields={"capability": "read"},
        )
        assert first.sequence == 1
        assert second.sequence == 2
        assert store.audit_entries() == (first, second)
        assert store.audit_entries("demo-adapter") == (first, second)
        assert store.audit_entries("other") == ()
        assert store.audit_tail(1) == (second,)
        assert store.audit_tail(0) == ()

    def test_outcome_default(self) -> None:
        store = IntegrationStore()
        entry = store.append_audit(AuditAction.ENABLE)
        assert entry.outcome is AuditOutcome.INFO


class TestSecrets:
    def test_memory_only(self) -> None:
        store = IntegrationStore()
        store.set_secret("demo-adapter", "token", "hunter2")
        assert store.get_secret("demo-adapter", "token") == "hunter2"
        assert store.secret_names("demo-adapter") == ("token",)
        snapshot = store.snapshot()
        assert "hunter2" not in encode_snapshot(snapshot)
        store.drop_secret("demo-adapter", "token")
        assert store.get_secret("demo-adapter", "token") is None
        store.set_secret("demo-adapter", "token", "again")
        store.drop_secret("demo-adapter")
        assert store.secret_names("demo-adapter") == ()

    def test_rejects_empty(self) -> None:
        store = IntegrationStore()
        with pytest.raises(StoreError, match="non-empty"):
            store.set_secret("demo-adapter", "token", "")

    def test_clear(self) -> None:
        store = IntegrationStore()
        store.set_secret("demo-adapter", "token", "x")
        store.clear_secrets()
        assert store.get_secret("demo-adapter", "token") is None

    def test_secret_names_for_installations(self) -> None:
        manifest = markdown_exporter_manifest()
        first = AdapterInstallation(manifest.id, manifest, secret_refs=("b", "a"))
        second = AdapterInstallation(manifest.id, manifest, secret_refs=("c",))
        assert secret_names_for([first, second]) == ("a", "b", "c")


class TestSnapshot:
    def _populated(self) -> IntegrationStore:
        store = IntegrationStore()
        installation = installed(store)
        record = consent(store)
        store.record_consent(record)
        store.put_grant(
            GrantRecord(
                installation.adapter_id,
                AdapterCapability.READ,
                True,
                record.consent_id,
                sequence=store.next_sequence(),
            )
        )
        store.append_audit(AuditAction.GRANT, adapter_id=installation.adapter_id)
        store.set_secret(installation.adapter_id, "token", "hidden")
        store.put_installation(installation.bumped(secret_refs=("token",)))
        return store

    def test_snapshot_shape(self) -> None:
        store = self._populated()
        snapshot = store.snapshot()
        assert snapshot["version"] == SNAPSHOT_VERSION
        assert snapshot["checksum"] == checksum_state(snapshot)
        assert snapshot["secret_refs"] == {"markdown-exporter": ["token"]}
        assert store.checksum() == snapshot["checksum"]

    def test_round_trip(self) -> None:
        store = self._populated()
        snapshot = store.snapshot()
        restored = IntegrationStore()
        restored.restore(snapshot)
        assert restored.snapshot() == snapshot
        assert restored.get_installation("markdown-exporter") is not None
        assert restored.consents() == store.consents()
        assert restored.grants() == store.grants()
        assert restored.audit_entries() == store.audit_entries()
        assert restored.get_secret("markdown-exporter", "token") is None

    def test_tampered_checksum(self) -> None:
        store = self._populated()
        snapshot = dict(store.snapshot())
        snapshot["sequence"] = 999
        with pytest.raises(StoreError, match="checksum"):
            IntegrationStore().restore(snapshot)

    def test_invalid_version(self) -> None:
        store = IntegrationStore()
        snapshot = dict(store.snapshot())
        snapshot["version"] = "99"
        snapshot["checksum"] = checksum_state(snapshot)
        report = validate_snapshot(snapshot)
        assert not report.ok
        with pytest.raises(StoreError, match="version"):
            IntegrationStore().restore(snapshot)

    def test_validate_snapshot_sections(self) -> None:
        store = IntegrationStore()
        snapshot = dict(store.snapshot())
        snapshot["audit"] = "nope"
        snapshot["sequence"] = -1
        snapshot["checksum"] = checksum_state(snapshot)
        report = validate_snapshot(snapshot)
        assert len(report.issues) == 2

    def test_encode_decode(self) -> None:
        store = self._populated()
        text = encode_snapshot(store.snapshot())
        decoded = decode_snapshot(text)
        assert decoded["checksum"] == store.snapshot()["checksum"]

    def test_decode_rejects(self) -> None:
        with pytest.raises(StoreError, match="Invalid snapshot JSON"):
            decode_snapshot("{")
        with pytest.raises(StoreError, match="must be an object"):
            decode_snapshot("[]")

    def test_clear(self) -> None:
        store = self._populated()
        store.clear()
        assert len(store) == 0
        assert store.audit_entries() == ()
        assert store.sequence == 0


class TestIntegrity:
    def test_valid_store(self) -> None:
        store = IntegrationStore()
        installation = installed(store)
        record = consent(store)
        store.record_consent(record)
        store.put_grant(GrantRecord(installation.adapter_id, "read", True, record.consent_id))
        store.append_audit(AuditAction.INSTALL)
        assert store.integrity_check() == ()
        assert store.is_valid()

    def test_grant_without_consent(self) -> None:
        store = IntegrationStore()
        installation = installed(store)
        store.put_grant(GrantRecord(installation.adapter_id, "read", True, "consent-000001"))
        codes = [entry.code for entry in store.integrity_check()]
        assert "dangling_reference" in codes

    def test_grant_without_manifest(self) -> None:
        store = IntegrationStore()
        store.put_grant(GrantRecord("ghost", "read", True, "consent-000001"))
        codes = [entry.code for entry in store.integrity_check()]
        assert codes.count("dangling_reference") >= 2

    def test_grant_not_covered(self) -> None:
        store = IntegrationStore()
        installation = installed(store)
        record = consent(store)
        store.record_consent(record)
        store.put_grant(GrantRecord(installation.adapter_id, "write", True, record.consent_id))
        codes = [entry.code for entry in store.integrity_check()]
        assert "dangling_reference" in codes

    def test_installation_manifest_mismatch(self) -> None:
        store = IntegrationStore()
        installation = installed(store)
        other = markdown_exporter_manifest()
        changed = AdapterInstallation(
            installation.adapter_id,
            other.__class__(
                id=other.id,
                name=other.name,
                version=other.version,
                description="changed",
                capabilities=other.capabilities,
                input_schema=other.input_schema,
                output_schema=other.output_schema,
                config_fields=other.config_fields,
                commands=other.commands,
            ),
        )
        store.put_installation(changed)
        codes = [entry.code for entry in store.integrity_check()]
        assert "invalid_checksum" in codes

    def test_installation_without_manifest(self) -> None:
        store = IntegrationStore()
        manifest = markdown_exporter_manifest()
        store.put_installation(AdapterInstallation(manifest.id, manifest))
        codes = [entry.code for entry in store.integrity_check()]
        assert "dangling_reference" in codes

    def test_secret_reference_warning(self) -> None:
        store = IntegrationStore()
        manifest = markdown_exporter_manifest()
        store.put_manifest(manifest)
        store.put_installation(AdapterInstallation(manifest.id, manifest, secret_refs=("token",)))
        entries = store.integrity_check()
        assert entries
        assert entries[0].code == "warning"

    def test_audit_sequence_gap_detected(self) -> None:
        store = IntegrationStore()
        store.append_audit(AuditAction.INSTALL)
        snapshot = dict(store.snapshot())
        audit = [dict(entry) for entry in snapshot["audit"]]
        audit[0]["sequence"] = 5
        snapshot["audit"] = audit
        snapshot["checksum"] = checksum_state(snapshot)
        restored = IntegrationStore()
        restored.restore(snapshot)
        codes = [entry.code for entry in restored.integrity_check()]
        assert "sequence_gap" in codes


class TestDigests:
    def test_audit_digest(self) -> None:
        store = IntegrationStore()
        store.append_audit(AuditAction.INSTALL)
        store.append_audit(AuditAction.ENABLE)
        digest = audit_digest(store.audit_entries())
        assert len(digest) == 16
        assert digest == audit_digest(store.audit_entries())
        store.append_audit(AuditAction.DISABLE)
        assert digest != audit_digest(store.audit_entries())

    def test_consent_digest(self) -> None:
        store = IntegrationStore()
        record = consent(store)
        store.record_consent(record)
        assert len(consent_digest(store.consents())) == 16

    def test_grant_map(self) -> None:
        entries = (
            GrantRecord("a", "read", True, "consent-000001"),
            GrantRecord("a", "write", False, "consent-000001"),
            GrantRecord("b", "import", True, "consent-000002"),
        )
        assert grant_map(entries) == {"a": ("read",), "b": ("import",)}

    def test_latest_consent_map(self) -> None:
        store = IntegrationStore()
        first = consent(store)
        store.record_consent(first)
        second = consent(store)
        store.record_consent(second)
        assert latest_consent_map(store.consents()) == {"demo-adapter": "consent-000002"}

    def test_consent_counts(self) -> None:
        store = IntegrationStore()
        store.record_consent(consent(store))
        denied = ConsentRecord(
            store.next_consent_id(),
            "demo-adapter",
            frozenset({"read"}),
            ConsentDecision.DENIED,
        )
        store.record_consent(denied)
        assert consent_counts(store.consents()) == {
            "granted": 1,
            "denied": 1,
            "revoked": 0,
        }
