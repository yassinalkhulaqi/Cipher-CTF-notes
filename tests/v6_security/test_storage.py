"""Tests for the sealed material store and its snapshots."""

from __future__ import annotations

import hashlib

import pytest

from redscribe.v6.foundation.types import canonical_json
from redscribe.v6.security.errors import (
    ConflictError,
    RecordNotFoundError,
    StorageIntegrityError,
)
from redscribe.v6.security.storage import (
    IdAllocator,
    SecretStore,
    SequenceAllocator,
)
from redscribe.v6.security.types import (
    KEY_LENGTH,
    NONCE_LENGTH,
    SALT_LENGTH,
    TAG_LENGTH,
    AuditKind,
    SealedEnvelope,
)

SALT = b"s" * SALT_LENGTH
NONCE = b"n" * NONCE_LENGTH
TAG = b"t" * TAG_LENGTH


def envelope(payload: bytes = b"payload") -> SealedEnvelope:
    return SealedEnvelope(salt=SALT, nonce=NONCE, ciphertext=payload, tag=TAG)


def wrapped_key() -> SealedEnvelope:
    return SealedEnvelope(salt=SALT, nonce=NONCE, ciphertext=b"k" * KEY_LENGTH, tag=TAG)


class TestAllocators:
    def test_sequence(self) -> None:
        sequence = SequenceAllocator()
        assert sequence.value == 0
        assert [sequence.next(), sequence.next()] == [1, 2]
        sequence.observe(10)
        assert sequence.next() == 11
        sequence.observe(3)
        assert sequence.value == 11
        sequence.reset(5)
        assert sequence.next() == 6
        with pytest.raises(ValueError):
            SequenceAllocator(-1)

    def test_ids(self) -> None:
        ids = IdAllocator("sec")
        assert ids.next() == "sec-000001"
        assert ids.next() == "sec-000002"
        ids.observe("sec-000009")
        assert ids.next() == "sec-000010"
        ids.observe("other-000100")
        ids.observe("sec-nope")
        assert ids.count == 10
        ids.reset(2)
        assert ids.next() == "sec-000003"
        with pytest.raises(ValueError):
            IdAllocator("")


class TestSlots:
    def test_add_and_retire(self) -> None:
        store = SecretStore()
        first = store.add_slot(wrapped_key(), "dk-000001")
        assert first.generation == 1
        assert store.active_slot() == first
        second = store.add_slot(wrapped_key(), "dk-000001")
        assert second.generation == 2
        assert store.active_slot() == second
        store.retire_slot(first.id)
        assert store.active_slot() == second
        assert len(store.active_slots()) == 1
        assert store.has_keyring()
        assert store.data_key_ids() == ("dk-000001",)

    def test_retire_unknown_slot(self) -> None:
        with pytest.raises(StorageIntegrityError):
            SecretStore().retire_slot("ks-999999")

    def test_sequence_is_monotonic(self) -> None:
        store = SecretStore()
        first = store.add_slot(wrapped_key(), "dk-000001")
        second = store.add_slot(wrapped_key(), "dk-000001")
        assert second.created_sequence > first.created_sequence

    def test_generation_continuity_detected(self) -> None:
        store = SecretStore()
        store.add_slot(wrapped_key(), "dk-000001", generation=3)
        codes = {issue.code for issue in store.integrity_check()}
        assert "invalid_generation" in codes

    def test_multiple_active_slots_detected(self) -> None:
        store = SecretStore()
        store.add_slot(wrapped_key(), "dk-000001", generation=1)
        store.add_slot(wrapped_key(), "dk-000001", generation=2)
        codes = {issue.code for issue in store.integrity_check()}
        assert "multiple_active_slots" in codes


class TestRecords:
    def make_store(self) -> SecretStore:
        store = SecretStore()
        store.add_slot(wrapped_key(), "dk-000001")
        return store

    def test_put_and_revise(self) -> None:
        store = self.make_store()
        first = store.put_record("api-key", envelope(b"one"), "dk-000001")
        assert first.id == "sec-000001"
        assert first.revision == 1
        second = store.put_record("api-key", envelope(b"two"), "dk-000001")
        assert second.id == first.id
        assert second.revision == 2
        assert second.updated_sequence > first.updated_sequence
        assert store.record_by_name("api-key") == second
        assert store.record_names() == ("api-key",)

    def test_distinct_names_get_distinct_ids(self) -> None:
        store = self.make_store()
        first = store.put_record("one", envelope(), "dk-000001")
        second = store.put_record("two", envelope(), "dk-000001")
        assert first.id != second.id

    def test_require_unknown(self) -> None:
        store = self.make_store()
        assert store.record("sec-9") is None
        with pytest.raises(RecordNotFoundError):
            store.require_record("sec-9")

    def test_delete(self) -> None:
        store = self.make_store()
        record = store.put_record("one", envelope(), "dk-000001")
        assert store.delete_record(record.id)
        assert not store.delete_record(record.id)
        assert store.records() == ()

    def test_orphan_record_detected(self) -> None:
        store = SecretStore()
        store.put_record("orphan", envelope(), "dk-unknown")
        codes = {issue.code for issue in store.integrity_check()}
        assert "orphan_record" in codes


class TestRecovery:
    def test_add_and_consume_once(self) -> None:
        store = SecretStore()
        digest = "a" * 64
        record = store.add_recovery(digest)
        assert not record.consumed
        assert store.remaining_recovery() == 1
        consumed = store.consume_recovery(digest)
        assert consumed.consumed
        assert store.remaining_recovery() == 0
        with pytest.raises(ValueError):
            store.consume_recovery(digest)

    def test_duplicate_digest_rejected(self) -> None:
        store = SecretStore()
        store.add_recovery("a" * 64)
        with pytest.raises(ConflictError):
            store.add_recovery("a" * 64)

    def test_unknown_digest(self) -> None:
        with pytest.raises(RecordNotFoundError):
            SecretStore().consume_recovery("b" * 64)


class TestSnapshot:
    def populated(self) -> SecretStore:
        store = SecretStore()
        store.add_slot(wrapped_key(), "dk-000001")
        store.put_record("api-key", envelope(b"one"), "dk-000001")
        store.add_recovery("a" * 64)
        store.consume_recovery("a" * 64)
        store.audit.append(AuditKind.KEYRING_CREATED, subject="ks-000001")
        return store

    def test_roundtrip(self) -> None:
        store = self.populated()
        payload = store.snapshot()
        restored = SecretStore()
        restored.restore(payload)
        assert restored.records() == store.records()
        assert restored.slots() == store.slots()
        assert restored.recovery_records() == store.recovery_records()
        assert restored.audit.entries() == store.audit.entries()
        assert restored.sequence.value == store.sequence.value
        assert restored.snapshot() == store.snapshot()

    def test_checksum_tamper_detected(self) -> None:
        store = self.populated()
        payload = store.snapshot()
        payload["sequence"] = 999
        with pytest.raises(StorageIntegrityError, match="checksum"):
            SecretStore().restore(payload)

    def rechecksum(self, payload: dict[str, object]) -> dict[str, object]:
        body = {key: value for key, value in payload.items() if key != "checksum"}
        payload["checksum"] = hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()
        return payload

    def test_missing_sections(self) -> None:
        payload = self.populated().snapshot()
        payload["slots"] = "nope"
        with pytest.raises(StorageIntegrityError, match="slots"):
            SecretStore().restore(self.rechecksum(payload))

    def test_version_check(self) -> None:
        payload = self.populated().snapshot()
        payload["version"] = 99
        with pytest.raises(StorageIntegrityError, match="version"):
            SecretStore().restore(self.rechecksum(payload))

    def test_non_mapping_rejected(self) -> None:
        with pytest.raises(StorageIntegrityError):
            SecretStore().restore("text")  # type: ignore[arg-type]

    def test_checksums_are_stable(self) -> None:
        store = self.populated()
        assert store.record_checksums() == store.record_checksums()
        assert store.slot_checksums() == store.slot_checksums()
        assert len(store.all_envelopes()) == 2
        assert store.describe()["records"] == 1

    def test_clear(self) -> None:
        store = self.populated()
        store.clear()
        assert store.records() == ()
        assert store.slots() == ()
        assert store.audit.entries() == ()
        assert store.sequence.value == 0
        assert store.record_ids.next() == "sec-000001"
