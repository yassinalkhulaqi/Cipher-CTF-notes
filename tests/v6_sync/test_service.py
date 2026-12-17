"""Tests for replicas and the sync engine."""

from __future__ import annotations

import itertools

import pytest

from redscribe.v6.sync.service import (
    Replica,
    SyncEngine,
    SyncError,
    concurrent_heads,
    create_engine,
    engine_digest,
    pending_count,
)
from redscribe.v6.sync.storage import ChangeLogError
from redscribe.v6.sync.types import (
    ApplyResult,
    ChangeEntry,
    ChangeKind,
    ReplicaId,
    ResolutionStrategy,
    VersionRelation,
    VersionVector,
    state_digest,
)


def change(
    replica: str = "alpha",
    sequence: int = 1,
    entity: str = "note-1",
    lamport: int = 1,
    revision: dict[str, int] | None = None,
    payload: dict[str, object] | None = None,
    kind: str = "put",
) -> ChangeEntry:
    return ChangeEntry(
        replica=ReplicaId.parse(replica),
        sequence=sequence,
        entity_id=entity,
        revision=VersionVector.of(revision or {replica: sequence}),
        lamport=lamport,
        kind=ChangeKind.parse(kind),
        payload={} if payload is None else payload,
    )


class TestReplicaBasics:
    def test_defaults(self) -> None:
        replica = Replica("alpha")
        assert replica.id == ReplicaId("alpha")
        assert replica.clock == 0
        assert replica.vector == VersionVector.empty()
        assert replica.strategy is ResolutionStrategy.LAMPORT_LAST_WRITER
        assert replica.change_count == 0
        assert replica.entity_ids == ()
        assert "alpha" in repr(replica)

    def test_strategies(self) -> None:
        replica = Replica("alpha", strategy="field_merge")
        assert replica.strategy is ResolutionStrategy.FIELD_MERGE
        assert replica.set_strategy("keep_both") is ResolutionStrategy.KEEP_BOTH
        assert replica.strategy_for("note-1") is ResolutionStrategy.KEEP_BOTH
        replica.set_entity_strategy("note-1", "manual")
        assert replica.strategy_for("note-1") is ResolutionStrategy.MANUAL
        assert replica.strategy_for("note-2") is ResolutionStrategy.KEEP_BOTH


class TestReplicaChanges:
    def test_prepare_change_is_pure(self) -> None:
        replica = Replica("alpha")
        prepared = replica.prepare_change("note-1", {"title": "t"})
        assert prepared.sequence == 1
        assert prepared.lamport == 1
        assert prepared.revision.as_dict() == {"alpha": 1}
        assert replica.clock == 0
        assert replica.change_count == 0
        second = replica.prepare_change("note-1", {"title": "t"})
        assert second == prepared

    def test_apply_and_duplicate(self) -> None:
        replica = Replica("alpha")
        entry = change(sequence=1, payload={"title": "t"})
        first = replica.apply(entry)
        assert isinstance(first, ApplyResult)
        assert first.applied
        assert first.reason == "accepted"
        assert replica.clock == 1
        assert replica.vector.as_dict() == {"alpha": 1}
        assert replica.change_count == 1
        second = replica.apply(entry)
        assert not second.applied
        assert second.reason == "duplicate"

    def test_apply_rejects_non_change(self) -> None:
        with pytest.raises(SyncError, match="ChangeEntry"):
            Replica("alpha").apply({"replica": "alpha"})  # type: ignore[arg-type]

    def test_clock_observes_remote(self) -> None:
        replica = Replica("alpha")
        replica.apply(change(replica="beta", lamport=9))
        assert replica.clock == 9
        prepared = replica.prepare_change("note-1")
        assert prepared.lamport == 10

    def test_sequence_continues_after_restore(self) -> None:
        replica = Replica("alpha")
        replica.apply(change(sequence=1))
        replica.apply(change(sequence=3))
        prepared = replica.prepare_change("note-1")
        assert prepared.sequence == 4

    def test_lookups(self) -> None:
        replica = Replica("alpha")
        first = replica.apply(change(sequence=1, payload={"title": "a"})).change_id
        second = replica.apply(change(sequence=2, payload={"title": "b"})).change_id
        assert [entry.change_id for entry in replica.changes_for("note-1")] == [
            first,
            second,
        ]
        assert len(replica.all_changes()) == 2
        assert replica.entity_ids == ("note-1",)
        assert replica.pending([change(sequence=3)])[0].sequence == 3
        assert replica.pending([change(sequence=1)]) == ()

    def test_applied_log(self) -> None:
        replica = Replica("alpha")
        replica.apply(change(sequence=1))
        replica.apply(change(sequence=3))
        applied = replica.applied_log()
        assert applied.as_dict() == {"alpha": [1, 3]}
        assert applied.frontier("alpha") == 1
        assert replica.applied_count() == 2


class TestReplicaMaterialization:
    def test_single_entity(self) -> None:
        replica = Replica("alpha")
        replica.apply(change(payload={"title": "t"}))
        entities = replica.materialize()
        assert len(entities) == 1
        assert entities[0].payload == {"title": "t"}
        assert replica.live_entities() == entities
        assert replica.entity("note-1") == entities[0]
        assert replica.entity("missing") is None

    def test_tombstone_filtered_from_live(self) -> None:
        replica = Replica("alpha")
        replica.apply(change(sequence=1, payload={"title": "t"}))
        replica.apply(change(sequence=2, kind="delete", revision={"alpha": 2}))
        assert len(replica.materialize()) == 1
        assert replica.materialize()[0].is_tombstone
        assert replica.live_entities() == ()

    def test_conflict_and_resolution(self) -> None:
        replica = Replica("alpha")
        replica.apply(change(replica="alpha", lamport=1, payload={"title": "A"}))
        replica.apply(change(replica="beta", lamport=2, payload={"title": "B"}))
        conflicts = replica.conflicts()
        assert len(conflicts) == 1
        conflict = conflicts[0]
        assert conflict.kind.value == "update_update"
        assert replica.conflict("missing") is None
        outcome = replica.resolve_conflict(conflict.conflict_id, "field_merge")
        assert outcome.strategy is ResolutionStrategy.FIELD_MERGE
        assert outcome.unresolved_fields == ("title",)
        assert replica.strategy_for("note-1") is ResolutionStrategy.FIELD_MERGE
        with pytest.raises(KeyError, match="Unknown conflict"):
            replica.resolve_conflict("conflict-missing", "manual")

    def test_keep_both_ids_are_unique(self) -> None:
        replica = Replica("alpha", strategy="keep_both")
        replica.apply(change(replica="alpha", lamport=1, payload={"title": "A"}))
        replica.apply(change(replica="beta", lamport=2, payload={"title": "B"}))
        replica.apply(change(replica="alpha", sequence=2, lamport=3, payload={"title": "C"}))
        ids = [entity.entity_id for entity in replica.materialize()]
        assert len(ids) == len(set(ids))

    def test_summary(self) -> None:
        replica = Replica("alpha")
        replica.apply(change(payload={"title": "t"}))
        summary = replica.summary(pending=2)
        assert summary.pending == 2
        assert summary.entities == 1
        assert summary.tombstones == 0
        assert summary.clock == 1
        assert summary.as_dict()["replica"] == "alpha"


class TestReplicaSnapshot:
    def test_roundtrip(self) -> None:
        replica = Replica("alpha", strategy="field_merge")
        replica.apply(change(sequence=1, payload={"title": "t"}))
        replica.apply(change(replica="beta", lamport=4))
        replica.set_entity_strategy("note-1", "keep_both")
        snapshot = replica.snapshot()
        restored = Replica.from_snapshot(snapshot)
        assert restored.vector == replica.vector
        assert restored.clock == replica.clock
        assert restored.strategy_for("note-1") is ResolutionStrategy.KEEP_BOTH
        assert state_digest(restored.materialize()) == state_digest(replica.materialize())
        assert restored.snapshot() == snapshot

    def test_rejects_inconsistent_applied(self) -> None:
        replica = Replica("alpha")
        replica.apply(change(sequence=1))
        snapshot = replica.snapshot()
        snapshot["applied"] = {"alpha": [2]}
        with pytest.raises(SyncError, match="Applied log"):
            Replica.from_snapshot(snapshot)

    def test_rejects_short_vector(self) -> None:
        replica = Replica("alpha")
        replica.apply(change(sequence=1))
        snapshot = replica.snapshot()
        snapshot["vector"] = {}
        with pytest.raises(SyncError, match="vector"):
            Replica.from_snapshot(snapshot)

    def test_rejects_clock_regression(self) -> None:
        replica = Replica("alpha")
        replica.apply(change(sequence=1, lamport=5))
        snapshot = replica.snapshot()
        snapshot["clock"] = 1
        with pytest.raises(SyncError, match="clock"):
            Replica.from_snapshot(snapshot)

    def test_restore_from(self) -> None:
        replica = Replica("alpha")
        entries = (change(sequence=1, payload={"a": 1}), change(sequence=2))
        replica.restore_from(entries)
        assert replica.change_count == 2
        replica.restore_from(())
        assert replica.change_count == 0
        assert replica.vector.is_empty


class TestEngineReplicas:
    def test_registration(self) -> None:
        engine = SyncEngine()
        replica = engine.add_replica("alpha")
        assert engine.has_replica("alpha")
        assert not engine.has_replica("beta")
        assert engine.replica_ids() == ("alpha",)
        assert engine.replicas() == (replica,)
        assert engine.replica("alpha") is replica
        with pytest.raises(SyncError, match="already registered"):
            engine.add_replica("alpha")
        with pytest.raises(KeyError, match="Unknown replica"):
            engine.replica("beta")

    def test_create_engine_helper(self) -> None:
        engine = create_engine("alpha", "beta")
        assert engine.replica_ids() == ("alpha", "beta")


class TestEngineChanges:
    def test_record_local(self) -> None:
        engine = create_engine("alpha")
        entry = engine.record("alpha", "note-1", {"title": "t"})
        assert entry.change_id == "alpha@1"
        assert engine.log.get("alpha@1") == entry
        assert engine.replica("alpha").has_applied(entry)
        assert engine.change("alpha@1") == entry

    def test_record_delete(self) -> None:
        engine = create_engine("alpha")
        engine.record("alpha", "note-1", {"title": "t"})
        deleted = engine.record_delete("alpha", "note-1")
        assert deleted.kind is ChangeKind.DELETE
        assert deleted.payload == {}
        assert deleted.sequence == 2

    def test_record_invalid(self) -> None:
        engine = create_engine("alpha")
        with pytest.raises(SyncError, match="Entity id must start"):
            engine.record("alpha", "bad id")
        with pytest.raises(SyncError, match="Delete changes cannot carry"):
            engine.record("alpha", "note-1", kind="delete", payload={"a": 1})
        with pytest.raises(KeyError, match="Unknown replica"):
            engine.record("beta", "note-1")

    def test_append_mapping_and_entry(self) -> None:
        engine = create_engine("alpha")
        entry = change(replica="beta")
        assert engine.append(entry) == entry
        raw = change(replica="gamma").as_dict()
        assert engine.append(raw).change_id == "gamma@1"
        with pytest.raises(SyncError, match="Missing field"):
            engine.append({"replica": "delta"})
        with pytest.raises(SyncError, match="ChangeEntry or mapping"):
            engine.append(7)  # type: ignore[arg-type]
        with pytest.raises(ChangeLogError, match="Duplicate"):
            engine.append(entry)

    def test_ingest_alias(self) -> None:
        engine = create_engine("alpha")
        entry = engine.ingest(change(replica="beta"))
        assert engine.log.get(entry.change_id) == entry

    def test_apply_change(self) -> None:
        engine = create_engine("alpha")
        engine.append(change(replica="beta", payload={"title": "t"}))
        result = engine.apply_change("alpha", "beta@1")
        assert result.applied
        with pytest.raises(KeyError):
            engine.apply_change("alpha", "beta@9")

    def test_push_is_idempotent(self) -> None:
        engine = create_engine("alpha")
        entries = [change(replica="beta", sequence=1), change(replica="beta", sequence=2)]
        first = engine.push("alpha", entries)
        assert [result.applied for result in first] == [True, True]
        second = engine.push("alpha", entries)
        assert [result.applied for result in second] == [False, False]
        assert len(engine.log) == 2

    def test_query_changes(self) -> None:
        engine = create_engine("alpha")
        engine.record("alpha", "note-1")
        engine.record("alpha", "note-2")
        engine.record("alpha", "note-1")
        assert len(engine.changes()) == 3
        assert len(engine.changes(entity_id="note-1")) == 2
        assert len(engine.changes(replica_id="alpha")) == 3
        assert [entry.entity_id for entry in engine.changes(offset=1, limit=2)] == [
            "note-2",
            "note-1",
        ]


class TestEngineSync:
    def test_plan_and_pull(self) -> None:
        engine = create_engine("alpha", "beta")
        engine.record("alpha", "note-1", {"title": "t"})
        plan = engine.plan_catch_up("beta")
        assert plan.count == 1
        assert plan.change_ids == ("alpha@1",)
        assert not plan.needs_checkpoint
        assert plan.from_vector.is_empty
        assert plan.to_vector.as_dict() == {"alpha": 1}
        results = engine.pull("beta")
        assert [result.applied for result in results] == [True]
        assert engine.plan_catch_up("beta").is_empty
        assert engine.pull("beta") == ()

    def test_sync_report(self) -> None:
        engine = create_engine("alpha", "beta")
        engine.record("alpha", "note-1", {"title": "t"})
        report = engine.sync("alpha", "beta")
        assert report.transferred == 1
        assert report.skipped == 0
        assert report.changed
        assert report.before.is_empty
        assert report.after.as_dict() == {"alpha": 1}
        with pytest.raises(SyncError, match="itself"):
            engine.sync("alpha", "alpha")

    def test_sync_strategy_override(self) -> None:
        engine = create_engine("alpha", "beta")
        engine.record("alpha", "note-1", {"title": "t"})
        report = engine.sync("alpha", "beta", strategy="keep_both")
        assert report.strategy is ResolutionStrategy.KEEP_BOTH
        assert engine.replica("beta").strategy is ResolutionStrategy.KEEP_BOTH

    def test_compare(self) -> None:
        engine = create_engine("alpha", "beta")
        engine.record("alpha", "note-1")
        assert engine.compare("alpha", "beta") is VersionRelation.AFTER
        assert engine.compare("beta", "alpha") is VersionRelation.BEFORE
        engine.pull("beta")
        assert engine.compare("alpha", "beta") is VersionRelation.EQUAL

    def test_materialize_and_entity(self) -> None:
        engine = create_engine("alpha")
        engine.record("alpha", "note-1", {"title": "t"})
        entities = engine.materialize("alpha")
        assert len(entities) == 1
        assert engine.entity("alpha", "note-1") == entities[0]
        assert engine.entity("alpha", "missing") is None

    def test_conflict_resolution(self) -> None:
        engine = create_engine("alpha", "beta")
        engine.record("alpha", "note-1", {"title": "A"})
        engine.record("beta", "note-1", {"title": "B"})
        engine.pull("beta")
        conflicts = engine.conflicts("beta")
        assert len(conflicts) == 1
        assert len(engine.conflicts("beta", open_only=True)) == 1
        outcome = engine.resolve_conflict("beta", conflicts[0].conflict_id, "keep_both")
        assert outcome.strategy is ResolutionStrategy.KEEP_BOTH
        assert engine.conflicts("beta", open_only=True) == ()

    def test_concurrent_vectors(self) -> None:
        engine = create_engine("alpha", "beta")
        engine.record("alpha", "note-1")
        engine.record("beta", "note-1")
        assert engine.compare("alpha", "beta") is VersionRelation.CONCURRENT
        engine.pull("alpha")
        engine.pull("beta")
        assert engine.compare("alpha", "beta") is VersionRelation.EQUAL
        assert engine.converged("alpha", "beta")

    def test_convergence_is_order_independent(self) -> None:
        engine = create_engine("alpha", "beta", "gamma")
        engine.record("alpha", "note-1", {"title": "A", "body": "x"})
        engine.record("beta", "note-1", {"title": "B"})
        engine.record("gamma", "note-1", {"body": "y"})
        engine.record("alpha", "note-2", {"n": 1})
        entries = engine.log.entries()
        digests = set()
        for order in itertools.permutations(entries):
            replica = Replica("fresh", strategy="field_merge")
            for entry in order:
                replica.apply(entry)
            digests.add(state_digest(replica.materialize()))
        assert len(digests) == 1

    def test_converged_requires_equal_vectors(self) -> None:
        engine = create_engine("alpha", "beta")
        engine.record("alpha", "note-1")
        assert not engine.converged("alpha", "beta")

    def test_concurrent_heads_helper(self) -> None:
        engine = create_engine("alpha", "beta")
        engine.record("alpha", "note-1")
        engine.record("beta", "note-1")
        heads = concurrent_heads(engine.log.entries())
        assert len(heads) == 2

    def test_pending_count(self) -> None:
        engine = create_engine("alpha", "beta")
        engine.record("alpha", "note-1")
        engine.record("alpha", "note-2")
        assert pending_count(engine, "beta") == 2
        engine.pull("beta")
        assert pending_count(engine, "beta") == 0

    def test_engine_digest(self) -> None:
        engine = create_engine("alpha")
        engine.record("alpha", "note-1", {"title": "t"})
        digest = engine_digest(engine)
        assert digest.replicas["alpha"] == engine.convergence_digest("alpha")
        assert digest.log == engine.log.digest()
        assert digest.as_dict()["log"] == engine.log.digest()


class TestEngineBackups:
    def _engine(self) -> SyncEngine:
        engine = create_engine("alpha", "beta")
        engine.record("alpha", "note-1", {"title": "t"})
        engine.record("alpha", "note-2", {"title": "u"})
        engine.pull("beta")
        return engine

    def test_checkpoint_and_list(self) -> None:
        engine = self._engine()
        checkpoint = engine.checkpoint("alpha", "before edits")
        assert checkpoint.checkpoint_id == "ckpt-000001"
        assert checkpoint.sequence == 2
        assert checkpoint.entry_count == 2
        assert checkpoint.label == "before edits"
        assert engine.checkpoints() == (checkpoint,)
        assert engine.backups.verify("ckpt-000001")

    def test_restore_checkpoint(self) -> None:
        engine = self._engine()
        checkpoint = engine.checkpoint("alpha")
        engine.record("alpha", "note-1", {"title": "changed"})
        engine.record("alpha", "note-2", kind="delete")
        restored = engine.restore_checkpoint("alpha", checkpoint.checkpoint_id)
        assert restored == checkpoint
        entity = engine.entity("alpha", "note-1")
        assert entity is not None
        assert entity.payload == {"title": "t"}
        assert engine.entity("alpha", "note-2") is not None

    def test_restore_unknown_checkpoint(self) -> None:
        engine = self._engine()
        with pytest.raises(KeyError, match="Unknown checkpoint"):
            engine.restore_checkpoint("alpha", "ckpt-999999")

    def test_compact_requires_checkpoint(self) -> None:
        engine = self._engine()
        with pytest.raises(SyncError, match="checkpoint"):
            engine.compact()

    def test_compact(self) -> None:
        engine = self._engine()
        checkpoint = engine.checkpoint("alpha")
        engine.record("alpha", "note-3", {"title": "v"})
        result = engine.compact()
        assert result.checkpoint_id == checkpoint.checkpoint_id
        assert result.dropped == 2
        assert result.kept == 1
        assert result.base_position == 2
        assert engine.log.base_position == 2
        assert engine.log.get("alpha@1") is None
        assert engine.log.get("alpha@3") is not None

    def test_checkpoint_after_compaction(self) -> None:
        engine = self._engine()
        engine.checkpoint("alpha")
        engine.compact()
        second = engine.checkpoint("alpha", "after compaction")
        assert second.entry_count == 2
        assert engine.backups.verify(second.checkpoint_id)

    def test_plan_needs_checkpoint_after_compaction(self) -> None:
        engine = self._engine()
        engine.checkpoint("alpha")
        engine.compact()
        engine.add_replica("gamma")
        plan = engine.plan_catch_up("gamma")
        assert plan.needs_checkpoint
        assert plan.checkpoint_id == "ckpt-000001"
        with pytest.raises(SyncError, match="checkpoint"):
            engine.pull("gamma")
        with pytest.raises(SyncError, match="checkpoint"):
            engine.sync("alpha", "gamma")


class TestEngineValidateAndSnapshot:
    def test_validate_clean(self) -> None:
        engine = create_engine("alpha", "beta")
        engine.record("alpha", "note-1", {"title": "t"})
        engine.pull("beta")
        report = engine.validate()
        assert report.ok, report.as_dict()

    def test_health_report(self) -> None:
        engine = create_engine("alpha")
        engine.record("alpha", "note-1", {"title": "t"})
        health = engine.health_report()
        assert health["status"] == "ok"
        assert health["schema"] == "sync.v1"
        counts = health["counts"]
        assert isinstance(counts, dict)
        assert counts["replicas"] == 1
        assert counts["changes"] == 1
        assert len(health["replicas"]) == 1  # type: ignore[arg-type]
        assert health["vector"] == {"alpha": 1}

    def test_validate_detects_divergence(self) -> None:
        engine = create_engine("alpha", "beta")
        engine.record("alpha", "note-1", {"title": "t"})
        engine.pull("beta")
        forged = ChangeEntry(
            replica=ReplicaId("alpha"),
            sequence=2,
            entity_id="note-1",
            revision=VersionVector.of({"alpha": 1}),
            lamport=2,
            payload={"title": "forged"},
        )
        engine.replica("beta").apply(forged)
        assert engine.compare("alpha", "beta") is VersionRelation.EQUAL
        codes = [issue.code for issue in engine.validate().issues]
        assert "divergent_state" in codes

    def test_snapshot_roundtrip(self) -> None:
        engine = create_engine("alpha", "beta")
        engine.record("alpha", "note-1", {"title": "t"})
        engine.record("beta", "note-1", {"title": "u"})
        engine.pull("beta")
        engine.checkpoint("alpha", "snap")
        signature = engine.signature()
        restored = SyncEngine()
        restored.restore(engine.snapshot())
        assert restored.signature() == signature
        assert restored.replica_ids() == ("alpha", "beta")
        assert len(restored.log) == 2
        assert len(restored.backups) == 1

    def test_restore_rejects_bad_payload(self) -> None:
        engine = SyncEngine()
        with pytest.raises(SyncError, match="mapping"):
            engine.restore([])  # type: ignore[arg-type]
        with pytest.raises(SyncError, match="replicas"):
            engine.restore({"replicas": "nope"})
        with pytest.raises(SyncError, match="log"):
            engine.restore({"log": 7})

    def test_signature_is_deterministic(self) -> None:
        first = create_engine("alpha")
        second = create_engine("alpha")
        assert first.signature() == second.signature()

    def test_encode(self) -> None:
        engine = create_engine("alpha")
        entry = engine.record("alpha", "note-1", {"title": "t"})
        assert engine.encode(entry).startswith('{"change_id"')
