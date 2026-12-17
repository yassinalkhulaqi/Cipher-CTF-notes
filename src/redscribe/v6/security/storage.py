"""In-memory stores for the security layer with snapshot support.

:class:`SecretStore` owns every persisted fact: key slots (wrapped data keys),
sealed records, hashed recovery codes and the audit chain. Identifiers come
from monotonic counters (``ks-000001``, ``sec-000001`` ...) and one global
sequence orders events, so snapshots are reproducible byte for byte.

The snapshot format stores only sealed envelopes, hashes and counters. It never
contains a passphrase, a data key or a recovery code in plaintext.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping

from redscribe.v6.foundation.types import ValidationIssue, canonical_json
from redscribe.v6.security.audit import AuditLog
from redscribe.v6.security.errors import (
    ConflictError,
    RecordNotFoundError,
    StorageIntegrityError,
)
from redscribe.v6.security.types import (
    KEY_SLOT_PREFIX,
    RECORD_PREFIX,
    RECOVERY_PREFIX,
    DataKey,
    KeySlot,
    RecoveryRecord,
    SealedEnvelope,
    SealedRecord,
    issue,
)

SNAPSHOT_VERSION = 1
COUNTER_NAMES = ("key", "slot", "record", "recovery")


class SequenceAllocator:
    """A monotonic integer allocator that survives snapshot round trips."""

    def __init__(self, value: int = 0) -> None:
        if value < 0:
            raise ValueError("Sequence cannot be negative")
        self._value = value

    @property
    def value(self) -> int:
        """Return the last allocated value."""
        return self._value

    def next(self) -> int:
        """Allocate and return the next value."""
        self._value += 1
        return self._value

    def observe(self, value: int) -> None:
        """Ensure the allocator is at least at a value."""
        if value < 0:
            raise ValueError("Sequence cannot be negative")
        self._value = max(self._value, value)

    def reset(self, value: int = 0) -> None:
        """Reset the allocator, for restore operations."""
        self._value = value


class IdAllocator:
    """A prefixing identifier allocator backed by a counter."""

    def __init__(self, prefix: str, count: int = 0) -> None:
        if not prefix:
            raise ValueError("Id prefix cannot be blank")
        if count < 0:
            raise ValueError("Id counter cannot be negative")
        self.prefix = prefix
        self._count = count

    @property
    def count(self) -> int:
        """Return the last allocated number."""
        return self._count

    def next(self) -> str:
        """Allocate the next identifier."""
        self._count += 1
        return f"{self.prefix}-{self._count:06d}"

    def observe(self, identifier: str) -> None:
        """Advance the counter so an existing identifier is not reused."""
        prefix, _, tail = identifier.partition("-")
        if prefix != self.prefix or not tail.isdigit():
            return
        self._count = max(self._count, int(tail))

    def reset(self, count: int = 0) -> None:
        """Restore the counter from a snapshot."""
        if count < 0:
            raise ValueError("Id counter cannot be negative")
        self._count = count


class SecretStore:
    """The sealed-material store used by the security service."""

    def __init__(self, audit: AuditLog | None = None) -> None:
        self.sequence = SequenceAllocator()
        self.key_ids = IdAllocator("dk")
        self.slot_ids = IdAllocator(KEY_SLOT_PREFIX)
        self.record_ids = IdAllocator(RECORD_PREFIX)
        self.recovery_ids = IdAllocator(RECOVERY_PREFIX)
        self.audit = AuditLog() if audit is None else audit
        self._slots: dict[str, KeySlot] = {}
        self._records: dict[str, SealedRecord] = {}
        self._recovery: dict[str, RecoveryRecord] = {}

    def __len__(self) -> int:
        """Return the number of sealed records."""
        return len(self._records)

    def allocate_sequence(self) -> int:
        """Return the next global sequence."""
        return self.sequence.next()

    def new_key_id(self) -> str:
        """Allocate a data key identifier."""
        return self.key_ids.next()

    def add_slot(
        self,
        sealed_key: SealedEnvelope,
        key_id: str,
        *,
        generation: int | None = None,
    ) -> KeySlot:
        """Insert a wrapped data key as a new slot."""
        resolved = self.next_generation(key_id) if generation is None else generation
        slot = KeySlot(
            id=self.slot_ids.next(),
            generation=resolved,
            key_id=key_id,
            sealed_key=sealed_key,
            created_sequence=self.allocate_sequence(),
        )
        self.key_ids.observe(key_id)
        self._slots[slot.id] = slot
        return slot

    def next_generation(self, key_id: str) -> int:
        """Return the generation a new slot for a key should use."""
        generations = [slot.generation for slot in self._slots.values() if slot.key_id == key_id]
        return 1 if not generations else max(generations) + 1

    def slots(self) -> tuple[KeySlot, ...]:
        """Return slots in insertion order."""
        return tuple(self._slots.values())

    def slot(self, slot_id: str) -> KeySlot | None:
        """Return one slot by identifier."""
        return self._slots.get(slot_id)

    def active_slot(self) -> KeySlot | None:
        """Return the newest non-retired slot."""
        active = [slot for slot in self._slots.values() if not slot.retired]
        return active[-1] if active else None

    def active_slots(self) -> tuple[KeySlot, ...]:
        """Return every non-retired slot."""
        return tuple(slot for slot in self._slots.values() if not slot.retired)

    def retire_slot(self, slot_id: str) -> KeySlot:
        """Mark a slot retired, refusing unknown identifiers."""
        slot = self._slots.get(slot_id)
        if slot is None:
            raise StorageIntegrityError(f"Unknown key slot: {slot_id}")
        retired = KeySlot(
            id=slot.id,
            generation=slot.generation,
            key_id=slot.key_id,
            sealed_key=slot.sealed_key,
            created_sequence=slot.created_sequence,
            retired=True,
        )
        self._slots[slot.id] = retired
        return retired

    def replace_slot(self, slot: KeySlot) -> KeySlot:
        """Replace a slot wholesale, used by rotation."""
        if slot.id not in self._slots:
            raise StorageIntegrityError(f"Unknown key slot: {slot.id}")
        self._slots[slot.id] = slot
        return slot

    def put_record(
        self,
        name: str,
        envelope: SealedEnvelope,
        key_id: str,
    ) -> SealedRecord:
        """Insert or revise a record; names are unique."""
        existing = self.record_by_name(name)
        sequence = self.allocate_sequence()
        if existing is not None:
            updated = existing.with_revision(envelope, sequence)
            self._records[updated.id] = updated
            return updated
        record = SealedRecord(
            id=self.record_ids.next(),
            name=name,
            key_id=key_id,
            envelope=envelope,
            created_sequence=sequence,
            updated_sequence=sequence,
        )
        self._records[record.id] = record
        return record

    def record(self, record_id: str) -> SealedRecord | None:
        """Return one record by identifier."""
        return self._records.get(record_id)

    def require_record(self, record_id: str) -> SealedRecord:
        """Return one record or raise a not-found error."""
        record = self.record(record_id)
        if record is None:
            raise RecordNotFoundError(f"Unknown sealed record: {record_id}")
        return record

    def record_by_name(self, name: str) -> SealedRecord | None:
        """Return one record by unique name."""
        return next(
            (record for record in self._records.values() if record.name == name),
            None,
        )

    def records(self) -> tuple[SealedRecord, ...]:
        """Return records in identifier order."""
        return tuple(self._records[key] for key in sorted(self._records))

    def record_names(self) -> tuple[str, ...]:
        """Return sorted record names."""
        return tuple(sorted(record.name for record in self._records.values()))

    def delete_record(self, record_id: str) -> bool:
        """Delete a record by identifier."""
        return self._records.pop(record_id, None) is not None

    def add_recovery(self, digest: str) -> RecoveryRecord:
        """Store a hashed recovery code, rejecting duplicates."""
        if any(entry.digest == digest for entry in self._recovery.values()):
            raise ConflictError("Recovery code digest is already stored")
        record = RecoveryRecord(
            id=self.recovery_ids.next(),
            digest=digest,
            sequence=self.allocate_sequence(),
        )
        self._recovery[record.id] = record
        return record

    def recovery_records(self) -> tuple[RecoveryRecord, ...]:
        """Return recovery records in identifier order."""
        return tuple(self._recovery[key] for key in sorted(self._recovery))

    def recovery_by_digest(self, digest: str) -> RecoveryRecord | None:
        """Return the record matching a digest."""
        return next(
            (entry for entry in self._recovery.values() if entry.digest == digest),
            None,
        )

    def consume_recovery(self, digest: str) -> RecoveryRecord:
        """Mark a recovery code consumed exactly once."""
        record = self.recovery_by_digest(digest)
        if record is None:
            raise RecordNotFoundError("Recovery code is not known")
        consumed = record.consume(self.allocate_sequence())
        self._recovery[record.id] = consumed
        return consumed

    def remaining_recovery(self) -> int:
        """Return how many recovery codes are still usable."""
        return sum(1 for record in self._recovery.values() if not record.consumed)

    def has_keyring(self) -> bool:
        """Return whether any slot exists."""
        return bool(self._slots)

    def integrity_check(self) -> tuple[ValidationIssue, ...]:
        """Validate identifiers, references, uniqueness and the audit chain."""
        issues: list[ValidationIssue] = []
        issues.extend(self.audit.verify_chain())
        generations: dict[str, list[int]] = {}
        active: dict[str, int] = {}
        for slot in self._slots.values():
            generations.setdefault(slot.key_id, []).append(slot.generation)
            if not slot.retired:
                active[slot.key_id] = active.get(slot.key_id, 0) + 1
        for key_id, values in sorted(generations.items()):
            ordered = sorted(values)
            if ordered != list(range(1, ordered[-1] + 1)):
                issues.append(
                    issue("invalid_generation", "Key slot generations are not contiguous", key_id)
                )
            if active.get(key_id, 0) > 1:
                issues.append(
                    issue("multiple_active_slots", "More than one active slot for a key", key_id)
                )
        known_keys = set(generations)
        names: set[str] = set()
        for record in self._records.values():
            if record.key_id not in known_keys:
                issues.append(
                    issue(
                        "orphan_record",
                        "Record references an unknown data key",
                        record.id,
                    )
                )
            if record.name in names:
                issues.append(issue("duplicate_name", "Record names must be unique", record.name))
            names.add(record.name)
        digests: set[str] = set()
        for entry in self._recovery.values():
            if entry.digest in digests:
                issues.append(
                    issue("duplicate_recovery", "Recovery digests must be unique", entry.id)
                )
            digests.add(entry.digest)
        highest = max(
            [self.sequence.value]
            + [slot.created_sequence for slot in self._slots.values()]
            + [record.updated_sequence for record in self._records.values()]
            + [entry.sequence for entry in self._recovery.values()],
        )
        if highest > self.sequence.value:
            issues.append(
                issue(
                    "sequence_drift",
                    "Stored sequences exceed the allocator",
                    str(highest),
                )
            )
        return tuple(issues)

    def is_valid(self) -> bool:
        """Return whether the integrity check passes."""
        return not self.integrity_check()

    def snapshot(self) -> dict[str, object]:
        """Return a serializable snapshot with a checksum."""
        payload = {
            "version": SNAPSHOT_VERSION,
            "sequence": self.sequence.value,
            "counters": {
                "key": self.key_ids.count,
                "slot": self.slot_ids.count,
                "record": self.record_ids.count,
                "recovery": self.recovery_ids.count,
            },
            "slots": [slot.as_dict() for slot in self._slots.values()],
            "records": [record.as_dict() for record in self._records.values()],
            "recovery": [entry.as_dict() for entry in self._recovery.values()],
            "audit": self.audit.snapshot(),
        }
        return {
            **payload,
            "checksum": hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest(),
        }

    def restore(self, payload: Mapping[str, object]) -> None:
        """Restore the store from a snapshot, validating every section."""
        if not isinstance(payload, Mapping):
            raise StorageIntegrityError("Snapshot must be a mapping")
        if int(str(payload.get("version", SNAPSHOT_VERSION))) != SNAPSHOT_VERSION:
            raise StorageIntegrityError("Unsupported snapshot version")
        body = {key: value for key, value in payload.items() if key != "checksum"}
        expected = hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()
        if str(payload.get("checksum", "")) != expected:
            raise StorageIntegrityError("Snapshot checksum does not match its content")
        counters = payload.get("counters", {})
        if not isinstance(counters, Mapping):
            raise StorageIntegrityError("Snapshot counters must be a mapping")
        slots, records, recovery = self._decode_sections(payload)
        audit = AuditLog()
        audit_payload = payload.get("audit", {})
        if not isinstance(audit_payload, Mapping):
            raise StorageIntegrityError("Snapshot audit section must be a mapping")
        try:
            audit.restore(audit_payload)
        except ValueError as error:
            raise StorageIntegrityError(f"Invalid audit snapshot: {error}") from error
        self._slots = {slot.id: slot for slot in slots}
        self._records = {record.id: record for record in records}
        self._recovery = {entry.id: entry for entry in recovery}
        self.audit = audit
        self.sequence.reset(int(str(payload.get("sequence", 0))))
        for name, allocator in (
            ("key", self.key_ids),
            ("slot", self.slot_ids),
            ("record", self.record_ids),
            ("recovery", self.recovery_ids),
        ):
            allocator.reset(int(str(counters.get(name, 0))))
        for identifier in self._slots:
            self.slot_ids.observe(identifier)
        for identifier in self._records:
            self.record_ids.observe(identifier)
        for identifier in self._recovery:
            self.recovery_ids.observe(identifier)
        for slot in self._slots.values():
            self.key_ids.observe(slot.key_id)
        problems = self.integrity_check()
        if problems:
            raise StorageIntegrityError(problems[0].message)

    def _decode_sections(
        self,
        payload: Mapping[str, object],
    ) -> tuple[list[KeySlot], list[SealedRecord], list[RecoveryRecord]]:
        """Decode and validate the three entity sections of a snapshot."""
        slots_value = payload.get("slots", ())
        records_value = payload.get("records", ())
        recovery_value = payload.get("recovery", ())
        if not isinstance(slots_value, (list, tuple)):
            raise StorageIntegrityError("Snapshot slots must be a sequence")
        if not isinstance(records_value, (list, tuple)):
            raise StorageIntegrityError("Snapshot records must be a sequence")
        if not isinstance(recovery_value, (list, tuple)):
            raise StorageIntegrityError("Snapshot recovery must be a sequence")
        slots_raw: list[object] | tuple[object, ...] = slots_value
        records_raw: list[object] | tuple[object, ...] = records_value
        recovery_raw: list[object] | tuple[object, ...] = recovery_value
        try:
            slots = [KeySlot.from_dict(entry) for entry in slots_raw if isinstance(entry, Mapping)]
            records = [
                SealedRecord.from_dict(entry) for entry in records_raw if isinstance(entry, Mapping)
            ]
            recovery = [
                RecoveryRecord.from_dict(entry)
                for entry in recovery_raw
                if isinstance(entry, Mapping)
            ]
        except (KeyError, TypeError, ValueError) as error:
            raise StorageIntegrityError(f"Invalid snapshot entry: {error}") from error
        if len(slots) != len(slots_raw) or len(records) != len(records_raw):
            raise StorageIntegrityError("Snapshot contains malformed entries")
        if len(recovery) != len(recovery_raw):
            raise StorageIntegrityError("Snapshot contains malformed recovery entries")
        return slots, records, recovery

    def clear(self) -> None:
        """Remove all stored material and reset counters."""
        self._slots.clear()
        self._records.clear()
        self._recovery.clear()
        self.audit.clear()
        self.sequence.reset()
        self.key_ids.reset()
        self.slot_ids.reset()
        self.record_ids.reset()
        self.recovery_ids.reset()

    def record_checksums(self) -> dict[str, str]:
        """Return a mapping of record id to envelope digest."""
        return {record.id: record.envelope.digest for record in self._records.values()}

    def slot_checksums(self) -> dict[str, str]:
        """Return a mapping of slot id to wrapped-key digest."""
        return {slot.id: slot.sealed_key.digest for slot in self._slots.values()}

    def all_envelopes(self) -> tuple[SealedEnvelope, ...]:
        """Return every stored envelope for structural validation."""
        return tuple(slot.sealed_key for slot in self._slots.values()) + tuple(
            record.envelope for record in self._records.values()
        )

    def data_key_ids(self) -> tuple[str, ...]:
        """Return sorted data key identifiers referenced by slots."""
        return tuple(sorted({slot.key_id for slot in self._slots.values()}))

    def describe(self) -> dict[str, object]:
        """Return a deterministic store description."""
        return {
            "slots": len(self._slots),
            "records": len(self._records),
            "recovery": len(self._recovery),
            "recovery_remaining": self.remaining_recovery(),
            "audit": len(self.audit),
            "sequence": self.sequence.value,
            "data_keys": list(self.data_key_ids()),
            "checksum": hashlib.sha256(canonical_json(self.snapshot()).encode("utf-8")).hexdigest()[
                :16
            ],
        }

    def import_slots(self, slots: Iterable[KeySlot]) -> int:
        """Insert slots that are not present yet; return how many were added."""
        added = 0
        for slot in slots:
            if slot.id in self._slots:
                continue
            self._slots[slot.id] = slot
            self.slot_ids.observe(slot.id)
            self.key_ids.observe(slot.key_id)
            self.sequence.observe(slot.created_sequence)
            added += 1
        return added

    def import_data_key(self, key: DataKey) -> str:
        """Register a data key identifier without storing its material."""
        self.key_ids.observe(key.id)
        return key.id
