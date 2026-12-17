"""Tests for the change log and backup storage."""

from __future__ import annotations

import pytest

from redscribe.v6.sync.storage import (
    BackupIntegrityError,
    BackupStore,
    ChangeLog,
    ChangeLogError,
    LogCursor,
    StoredCheckpoint,
    checksum_text,
    decode_change,
    decode_entries,
    encode_change,
    encode_entries,
)
from redscribe.v6.sync.types import (
    ChangeEntry,
    ChangeKind,
    Checkpoint,
    EntitySnapshot,
    ReplicaId,
    VersionVector,
    log_digest,
    state_digest,
)


def change(
    replica: str = "alpha",
    sequence: int = 1,
    entity: str = "note-1",
    lamport: int | None = None,
    payload: dict[str, object] | None = None,
    kind: str = "put",
) -> ChangeEntry:
    return ChangeEntry(
        replica=ReplicaId.parse(replica),
        sequence=sequence,
        entity_id=entity,
        revision=VersionVector.of({replica: sequence}),
        lamport=sequence if lamport is None else lamport,
        kind=ChangeKind.parse(kind),
        payload={} if payload is None else payload,
    )


def build_log(*entries: ChangeEntry) -> ChangeLog:
    log = ChangeLog()
    log.extend(entries)
    return log


class TestChangeLog:
    def test_append_and_access(self) -> None:
        first = change(sequence=1)
        second = change(sequence=2, payload={"title": "t"})
        log = build_log(first, second)
        assert len(log) == 2
        assert list(log) == [first, second]
        assert "alpha@1" in log
        assert "alpha@9" not in log
        assert log.get("alpha@1") == first
        assert log.get("alpha@9") is None
        assert log.require("alpha@2") == second
        with pytest.raises(KeyError, match="Unknown change"):
            log.require("alpha@9")
        assert log.position_of("alpha@1") == 1
        assert log.position_of("alpha@9") is None
        assert log.head_position == 2
        assert log.base_position == 0
        assert not log.is_compacted

    def test_duplicate_rejected(self) -> None:
        log = build_log(change(sequence=1))
        with pytest.raises(ChangeLogError, match="Duplicate"):
            log.append(change(sequence=1))

    def test_sequence_must_increase(self) -> None:
        log = build_log(change(sequence=2))
        with pytest.raises(ChangeLogError, match="must increase"):
            log.append(change(sequence=1))

    def test_non_change_rejected(self) -> None:
        with pytest.raises(ChangeLogError, match="ChangeEntry"):
            ChangeLog().append({"replica": "alpha"})  # type: ignore[arg-type]

    def test_filters(self) -> None:
        log = build_log(
            change(sequence=1, entity="note-1"),
            change(sequence=2, entity="note-2"),
            change(replica="beta", sequence=1, entity="note-1"),
        )
        assert [entry.change_id for entry in log.for_entity("note-1")] == [
            "alpha@1",
            "beta@1",
        ]
        assert [entry.change_id for entry in log.for_replica("beta")] == ["beta@1"]
        assert log.entities() == ("note-1", "note-2")
        assert log.replicas() == ("alpha", "beta")
        assert log.last_sequence("alpha") == 2
        assert log.last_sequence("gamma") == 0

    def test_vector(self) -> None:
        log = build_log(
            change(sequence=1),
            change(replica="beta", sequence=1),
            change(sequence=2),
        )
        assert log.vector().as_dict() == {"alpha": 2, "beta": 1}

    def test_pages(self) -> None:
        log = build_log(*[change(sequence=index) for index in range(1, 6)])
        assert [entry.sequence for entry in log.entries(offset=1, limit=2)] == [2, 3]
        assert len(log.entries(offset=4)) == 1
        assert len(log.entries()) == 5
        assert [entry.sequence for entry in log.since(2)] == [3, 4, 5]
        assert log.since(0) == log.entries()

    def test_digest_matches_log_digest(self) -> None:
        entries = (change(sequence=1), change(sequence=2))
        log = build_log(*entries)
        assert log.digest() == log_digest(entries)
        assert log.prefix_digest(1) == log_digest(entries[:1])

    def test_compact(self) -> None:
        log = build_log(*[change(sequence=index) for index in range(1, 5)])
        prefix_digest = log.prefix_digest(2)
        assert log.compact(2) == 2
        assert len(log) == 2
        assert log.base_position == 2
        assert log.is_compacted
        assert log.position_of("alpha@3") == 3
        assert log.position_of("alpha@1") is None
        assert log.digest() == log.prefix_digest(4)
        assert log.prefix_digest(2) == prefix_digest
        assert log.compact(2) == 0
        with pytest.raises(ChangeLogError, match="compacted"):
            log.prefix_entries(1)
        assert [entry.sequence for entry in log.prefix_entries()] == [3, 4]
        assert [entry.sequence for entry in log.since(1)] == [3, 4]

    def test_compact_clamps_to_head(self) -> None:
        log = build_log(change(sequence=1))
        assert log.compact(99) == 1
        assert len(log) == 0
        assert log.base_position == 1

    def test_jsonl_roundtrip(self) -> None:
        log = build_log(
            change(sequence=1, payload={"title": "a"}),
            change(replica="beta", sequence=1, kind="delete"),
        )
        text = log.to_jsonl()
        assert len(text.splitlines()) == 2
        restored = ChangeLog.from_jsonl(text)
        assert restored.entries() == log.entries()
        assert ChangeLog.from_jsonl("\n\n" + text + "\n").entries() == log.entries()
        with pytest.raises(ChangeLogError, match="Invalid change JSON"):
            ChangeLog.from_jsonl("{")

    def test_snapshot_roundtrip_with_base(self) -> None:
        log = build_log(*[change(sequence=index) for index in range(1, 4)])
        log.compact(2)
        snapshot = log.snapshot()
        assert snapshot["base_position"] == 2
        restored = ChangeLog()
        restored.restore(snapshot)
        assert restored.base_position == 2
        assert restored.entries() == log.entries()
        assert restored.digest() == log.digest()

    def test_restore_rejects_bad_payloads(self) -> None:
        log = ChangeLog()
        with pytest.raises(ChangeLogError, match="mapping"):
            log.restore([])  # type: ignore[arg-type]
        with pytest.raises(ChangeLogError, match="sequence"):
            log.restore({"entries": "nope"})
        with pytest.raises(ChangeLogError, match="base position"):
            log.restore({"base_position": -1})
        with pytest.raises(ChangeLogError, match="mappings"):
            log.restore({"entries": [7]})

    def test_validate(self) -> None:
        log = build_log(change(sequence=1), change(sequence=2))
        assert log.validate() == ()
        broken = ChangeLog()
        broken.restore({"base_position": 0, "base_digest": "abc", "entries": []})
        codes = [issue.code for issue in broken.validate()]
        assert "invalid_value" in codes

    def test_clear(self) -> None:
        log = build_log(change(sequence=1))
        log.compact(1)
        log.clear()
        assert len(log) == 0
        assert log.base_position == 0
        assert not log.is_compacted


class TestBackupStore:
    def entities(self) -> tuple[EntitySnapshot, ...]:
        return (
            EntitySnapshot(entity_id="a", payload={"x": 1}),
            EntitySnapshot(entity_id="b", deleted=True),
        )

    def entries(self) -> tuple[ChangeEntry, ...]:
        return (change(sequence=1, payload={"x": 1}),)

    def checkpoint(self, checkpoint_id: str = "ckpt-000001") -> Checkpoint:
        entries = self.entries()
        entities = self.entities()
        return Checkpoint(
            checkpoint_id=checkpoint_id,
            sequence=len(entries),
            entry_count=len(entries),
            state_digest=state_digest(entities),
            log_digest=log_digest(entries),
            label="test",
            vector=VersionVector.of({"alpha": 1}),
        )

    def test_create_and_read(self) -> None:
        store = BackupStore()
        assert len(store) == 0
        assert store.latest() is None
        assert store.next_id() == "ckpt-000001"
        checkpoint = store.create(self.checkpoint(), self.entries(), self.entities())
        assert "ckpt-000001" in store
        assert store.get("ckpt-000001") == checkpoint
        assert store.get("ckpt-999999") is None
        assert store.next_id() == "ckpt-000002"
        assert store.list() == (checkpoint,)
        assert store.latest() == checkpoint
        payload = store.payload("ckpt-000001")
        assert payload.entity_count == 2
        assert payload.entity("a") is not None
        assert payload.entity("z") is None
        assert store.verify("ckpt-000001")
        assert not store.verify("missing")
        assert store.restore("ckpt-000001") == payload

    def test_duplicate_rejected(self) -> None:
        store = BackupStore()
        store.create(self.checkpoint(), self.entries(), self.entities())
        with pytest.raises(BackupIntegrityError, match="already exists"):
            store.create(self.checkpoint(), self.entries(), self.entities())

    def test_digest_mismatch_rejected(self) -> None:
        store = BackupStore()
        checkpoint = self.checkpoint()
        with pytest.raises(BackupIntegrityError, match="entry count"):
            store.create(checkpoint, (), self.entities())
        wrong_log = Checkpoint(
            checkpoint_id="ckpt-000002",
            sequence=1,
            entry_count=1,
            state_digest=state_digest(self.entities()),
            log_digest="d" * 64,
        )
        with pytest.raises(BackupIntegrityError, match="log digest"):
            store.create(wrong_log, self.entries(), self.entities())
        wrong_state = Checkpoint(
            checkpoint_id="ckpt-000003",
            sequence=1,
            entry_count=1,
            state_digest="e" * 64,
            log_digest=log_digest(self.entries()),
        )
        with pytest.raises(BackupIntegrityError, match="state digest"):
            store.create(wrong_state, self.entries(), self.entities())
        with pytest.raises(BackupIntegrityError, match="entry count"):
            store.create(
                Checkpoint(
                    checkpoint_id="ckpt-000004",
                    sequence=2,
                    entry_count=2,
                    state_digest=state_digest(self.entities()),
                    log_digest=log_digest(self.entries()),
                ),
                self.entries(),
                self.entities(),
            )

    def test_require_unknown(self) -> None:
        with pytest.raises(KeyError, match="Unknown checkpoint"):
            BackupStore().require("ckpt-000001")

    def test_remove(self) -> None:
        store = BackupStore()
        store.create(self.checkpoint(), self.entries(), self.entities())
        assert store.remove("ckpt-000001")
        assert not store.remove("ckpt-000001")
        assert len(store) == 0

    def test_next_id_skips_gaps(self) -> None:
        store = BackupStore()
        store.create(self.checkpoint("ckpt-000005"), self.entries(), self.entities())
        assert store.next_id() == "ckpt-000006"

    def test_snapshot_roundtrip(self) -> None:
        store = BackupStore()
        store.create(self.checkpoint(), self.entries(), self.entities())
        snapshot = store.snapshot()
        assert snapshot["schema"] == "sync.backups.v1"
        restored = BackupStore()
        records = restored.from_snapshot(snapshot)
        assert records == store.list()
        assert restored.verify("ckpt-000001")
        assert restored.payload("ckpt-000001").entities == self.entities()

    def test_from_snapshot_rejects_bad_payloads(self) -> None:
        store = BackupStore()
        with pytest.raises(BackupIntegrityError, match="mapping"):
            store.from_snapshot([])  # type: ignore[arg-type]
        with pytest.raises(BackupIntegrityError, match="sequence"):
            store.from_snapshot({"checkpoints": "nope"})
        with pytest.raises(BackupIntegrityError, match="mappings"):
            store.from_snapshot({"checkpoints": [7]})
        with pytest.raises(BackupIntegrityError, match="record"):
            store.from_snapshot({"checkpoints": [{"checkpoint": 7}]})

    def test_integrity_check(self) -> None:
        store = BackupStore()
        store.create(self.checkpoint(), self.entries(), self.entities())
        assert store.integrity_check() == ()
        store.clear()
        assert len(store) == 0


class TestStoredCheckpoint:
    def test_requires_values(self) -> None:
        checkpoint = Checkpoint(
            checkpoint_id="ckpt-000001",
            sequence=0,
            entry_count=0,
            state_digest=state_digest(()),
            log_digest=log_digest(()),
        )
        stored = StoredCheckpoint(checkpoint=checkpoint)
        assert stored.checkpoint_id == "ckpt-000001"
        assert stored.entity_count == 0
        assert stored.as_dict()["entries"] == []
        with pytest.raises(ValueError, match="Checkpoint record"):
            StoredCheckpoint(checkpoint="nope")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="entries"):
            StoredCheckpoint(checkpoint=checkpoint, entries=(7,))  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="snapshots"):
            StoredCheckpoint(checkpoint=checkpoint, entities=(7,))  # type: ignore[arg-type]


class TestSerialization:
    def test_change_roundtrip(self) -> None:
        entry = change(sequence=3, payload={"title": "t"})
        text = encode_change(entry)
        assert decode_change(text) == entry
        assert text.startswith('{"change_id"')

    def test_bad_change_json(self) -> None:
        with pytest.raises(ChangeLogError, match="Invalid change JSON"):
            decode_change("{")
        with pytest.raises(ChangeLogError, match="must be an object"):
            decode_change("[]")
        with pytest.raises(ChangeLogError, match="Invalid change"):
            decode_change('{"replica": "alpha"}')

    def test_entries_roundtrip(self) -> None:
        entries = (change(sequence=1), change(sequence=2, kind="delete"))
        assert decode_entries(encode_entries(entries)) == entries
        with pytest.raises(ChangeLogError, match="Invalid entries JSON"):
            decode_entries("{")
        with pytest.raises(ChangeLogError, match="must be a list"):
            decode_entries("{}")

    def test_checksum_text(self) -> None:
        assert checksum_text("hello") == checksum_text("hello")
        assert checksum_text("hello") != checksum_text("world")
        assert len(checksum_text("hello")) == 64


class TestLogCursor:
    def test_read_pages(self) -> None:
        log = build_log(*[change(sequence=index) for index in range(1, 6)])
        cursor = LogCursor(limit=2)
        assert [entry.sequence for entry in cursor.read(log)] == [1, 2]
        assert [entry.sequence for entry in cursor.read(log)] == [3, 4]
        assert [entry.sequence for entry in cursor.read(log)] == [5]
        assert cursor.read(log) == ()
        assert cursor.seen() == ("alpha@1", "alpha@2", "alpha@3", "alpha@4", "alpha@5")
        cursor.reset()
        assert cursor.position == 0
        assert cursor.seen() == ()
