"""Tests for the immutable sync primitives."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from redscribe.v6.sync.types import (
    API_VERSION,
    MAX_COUNTER,
    MAX_VECTOR_REPLICAS,
    SYNC_SCHEMA,
    AppliedLog,
    ApplyResult,
    CatchUpPlan,
    ChangeEntry,
    ChangeKind,
    Checkpoint,
    CompactionResult,
    ConflictKind,
    ConflictRecord,
    ConflictStatus,
    EntitySnapshot,
    ReplicaId,
    ReplicaSummary,
    ResolutionOutcome,
    ResolutionStrategy,
    SyncReport,
    VersionRelation,
    VersionVector,
    change_ids,
    clamp_limit,
    clamp_offset,
    content_digest,
    is_change_id,
    is_digest,
    is_entity_id,
    log_digest,
    payload_digest,
    short_digest,
    sort_changes,
    state_digest,
)

DIGEST = "a" * 64


def vector(**counters: int) -> VersionVector:
    return VersionVector.of(counters)


def change(
    replica: str = "alpha",
    sequence: int = 1,
    entity: str = "note-1",
    lamport: int = 1,
    revision: VersionVector | None = None,
    payload: dict[str, object] | None = None,
    kind: ChangeKind | str = ChangeKind.PUT,
) -> ChangeEntry:
    return ChangeEntry(
        replica=ReplicaId.parse(replica),
        sequence=sequence,
        entity_id=entity,
        revision=revision or VersionVector.of({replica: 1}),
        lamport=lamport,
        kind=ChangeKind.parse(kind),
        payload={} if payload is None else payload,
    )


class TestReplicaId:
    def test_parse_text_and_value(self) -> None:
        replica = ReplicaId.parse("alpha-1")
        assert replica.value == "alpha-1"
        assert ReplicaId.parse(replica) is replica
        assert str(replica) == "alpha-1"
        assert replica.as_dict() == "alpha-1"
        assert ReplicaId.parse(" beta ") == ReplicaId("beta")

    def test_order_is_lexicographic(self) -> None:
        assert ReplicaId("alpha") < ReplicaId("beta")

    @pytest.mark.parametrize("raw", ["", "-bad", "has space", "x" * 65, "bad/slash"])
    def test_rejects_invalid(self, raw: str) -> None:
        with pytest.raises(ValueError, match="Invalid replica id"):
            ReplicaId(raw)

    def test_non_string(self) -> None:
        with pytest.raises(ValueError, match="Invalid replica id"):
            ReplicaId.parse(7)  # type: ignore[arg-type]


class TestVersionVector:
    def test_empty_is_bottom(self) -> None:
        empty = VersionVector.empty()
        assert empty.is_empty
        assert empty.total == 0
        assert empty.replicas == ()
        assert empty.as_dict() == {}
        assert empty.compare(vector(alpha=1)) is VersionRelation.BEFORE
        assert empty.dominates(empty)

    def test_zero_counters_are_dropped(self) -> None:
        assert vector(alpha=0, beta=2).as_dict() == {"beta": 2}
        assert vector(alpha=0) == VersionVector.empty()

    @pytest.mark.parametrize(
        ("left", "right", "relation"),
        [
            ({"a": 1}, {"a": 1}, VersionRelation.EQUAL),
            ({"a": 1}, {"a": 2}, VersionRelation.BEFORE),
            ({"a": 2}, {"a": 1}, VersionRelation.AFTER),
            ({"a": 2}, {"b": 1}, VersionRelation.CONCURRENT),
            ({"a": 1, "b": 1}, {"a": 1}, VersionRelation.AFTER),
            ({}, {"a": 1}, VersionRelation.BEFORE),
            ({}, {}, VersionRelation.EQUAL),
        ],
    )
    def test_compare(
        self,
        left: dict[str, int],
        right: dict[str, int],
        relation: VersionRelation,
    ) -> None:
        assert vector(**left).compare(vector(**right)) is relation

    def test_relation_helpers(self) -> None:
        lower = vector(a=1)
        upper = vector(a=1, b=2)
        side = vector(c=1)
        assert upper.dominates(lower)
        assert lower.dominates(lower)
        assert not lower.dominates(upper)
        assert upper.strictly_dominates(lower)
        assert not upper.strictly_dominates(upper)
        assert lower.concurrent_with(side)
        assert not lower.concurrent_with(upper)

    def test_compare_requires_vector(self) -> None:
        with pytest.raises(ValueError, match="compare version vectors"):
            vector(a=1).compare({"a": 1})  # type: ignore[arg-type]

    def test_merged_is_component_wise_max(self) -> None:
        merged = vector(a=1, b=3).merged(vector(a=4), vector(c=2))
        assert merged.as_dict() == {"a": 4, "b": 3, "c": 2}
        with pytest.raises(ValueError, match="merge version vectors"):
            vector().merged("nope")  # type: ignore[arg-type]

    def test_incremented(self) -> None:
        assert vector(a=1).incremented("a").as_dict() == {"a": 2}
        assert vector().incremented("a", 3).as_dict() == {"a": 3}
        with pytest.raises(ValueError, match="Increment"):
            vector().incremented("a", 0)

    def test_missing_from(self) -> None:
        full = vector(a=3, b=2)
        partial = vector(a=1)
        assert full.missing_from(partial).as_dict() == {"a": 2, "b": 2}
        assert full.missing_from(full).is_empty

    def test_distance(self) -> None:
        assert vector(a=3).distance(vector(a=1)) == 2
        assert vector(a=1, b=2).distance(vector(b=2)) == 1
        assert vector(a=1).distance(vector(a=1)) == 0

    def test_without_and_get(self) -> None:
        original = vector(a=1, b=2)
        assert original.without("a").as_dict() == {"b": 2}
        assert original.get("a") == 1
        assert original.get(ReplicaId("b")) == 2
        assert original.get("missing") == 0
        assert "a" in original
        assert "z" not in original

    def test_from_pairs_keeps_maximum(self) -> None:
        built = VersionVector.from_pairs([("a", 1), ("a", 3), ("b", 2)])
        assert built.as_dict() == {"a": 3, "b": 2}

    def test_digest_is_stable_and_sensitive(self) -> None:
        assert vector(a=1, b=2).digest() == vector(b=2, a=1).digest()
        assert vector(a=1).digest() != vector(a=2).digest()

    @pytest.mark.parametrize("raw", [{"bad/id": 1}, {"a": -1}, {"a": True}, {"a": 1.5}])
    def test_invalid_counters(self, raw: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            VersionVector.of(raw)  # type: ignore[arg-type]

    def test_counter_ceiling(self) -> None:
        with pytest.raises(ValueError, match="exceeds"):
            VersionVector.of({"a": MAX_COUNTER + 1})

    def test_replica_ceiling(self) -> None:
        too_many = {f"r{index}": 1 for index in range(MAX_VECTOR_REPLICAS + 1)}
        with pytest.raises(ValueError, match="exceeds"):
            VersionVector.of(too_many)

    def test_requires_mapping(self) -> None:
        with pytest.raises(ValueError, match="must be a mapping"):
            VersionVector(counters=[])  # type: ignore[arg-type]

    def test_frozen(self) -> None:
        with pytest.raises(FrozenInstanceError):
            vector(a=1).counters = {}  # type: ignore[misc]


class TestChangeKindAndRelation:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [("put", ChangeKind.PUT), ("DELETE", ChangeKind.DELETE), (" Put ", ChangeKind.PUT)],
    )
    def test_parse(self, raw: str, expected: ChangeKind) -> None:
        assert ChangeKind.parse(raw) is expected
        assert ChangeKind.parse(expected) is expected
        assert expected.as_dict() == expected.value

    def test_delete_flag(self) -> None:
        assert ChangeKind.DELETE.is_delete
        assert not ChangeKind.PUT.is_delete

    @pytest.mark.parametrize("raw", ["", "patch", "merge"])
    def test_unknown_kind(self, raw: str) -> None:
        with pytest.raises(ValueError, match="Unknown change kind"):
            ChangeKind.parse(raw)

    def test_relation_parse_and_reverse(self) -> None:
        assert VersionRelation.parse("BEFORE") is VersionRelation.BEFORE
        assert VersionRelation.BEFORE.reversed is VersionRelation.AFTER
        assert VersionRelation.AFTER.reversed is VersionRelation.BEFORE
        assert VersionRelation.EQUAL.reversed is VersionRelation.EQUAL
        assert VersionRelation.CONCURRENT.reversed is VersionRelation.CONCURRENT
        assert VersionRelation.CONCURRENT.ordered is False
        assert VersionRelation.EQUAL.ordered is True
        assert VersionRelation.parse(VersionRelation.AFTER) is VersionRelation.AFTER

    def test_relation_unknown(self) -> None:
        with pytest.raises(ValueError, match="Unknown version relation"):
            VersionRelation.parse("sideways")


class TestChangeEntry:
    def test_build_and_digest(self) -> None:
        entry = change(payload={"title": "hello"})
        assert entry.change_id == "alpha@1"
        assert entry.digest == payload_digest(ChangeKind.PUT, {"title": "hello"})
        assert is_digest(entry.digest)
        assert entry.fields == ("title",)
        assert entry.value("title") == "hello"
        assert entry.value("missing", "fallback") == "fallback"
        assert entry.is_delete is False
        assert entry.sort_key == (1, "alpha", 1)

    def test_digest_is_kind_sensitive(self) -> None:
        put = change(payload={})
        delete = change(kind=ChangeKind.DELETE, sequence=2)
        assert put.digest != delete.digest

    def test_explicit_digest_is_verified(self) -> None:
        digest = payload_digest("put", {"a": 1})
        entry = ChangeEntry(
            replica=ReplicaId("alpha"),
            sequence=1,
            entity_id="note-1",
            revision=vector(alpha=1),
            lamport=1,
            payload={"a": 1},
            digest=digest,
        )
        assert entry.digest == digest
        with pytest.raises(ValueError, match="digest mismatch"):
            ChangeEntry(
                replica=ReplicaId("alpha"),
                sequence=1,
                entity_id="note-1",
                revision=vector(alpha=1),
                lamport=1,
                payload={"a": 1},
                digest=DIGEST,
            )

    def test_delete_cannot_carry_payload(self) -> None:
        with pytest.raises(ValueError, match="cannot carry a payload"):
            change(kind=ChangeKind.DELETE, payload={"a": 1})

    @pytest.mark.parametrize("sequence", [0, -1, True, 1.5])
    def test_invalid_sequence(self, sequence: object) -> None:
        with pytest.raises(ValueError, match="sequence"):
            ChangeEntry(
                replica=ReplicaId("alpha"),
                sequence=sequence,  # type: ignore[arg-type]
                entity_id="note-1",
                revision=vector(alpha=1),
                lamport=1,
            )

    def test_invalid_entity(self) -> None:
        with pytest.raises(ValueError, match="Invalid entity id"):
            change(entity="bad id")

    def test_revision_must_include_replica(self) -> None:
        with pytest.raises(ValueError, match="originating replica"):
            change(revision=vector(beta=1))

    @pytest.mark.parametrize("lamport", [-1, True, 1.5])
    def test_invalid_lamport(self, lamport: object) -> None:
        with pytest.raises(ValueError, match="Lamport"):
            change(lamport=lamport)  # type: ignore[arg-type]

    def test_payload_validation(self) -> None:
        with pytest.raises(ValueError, match="mapping"):
            change(payload=[1])  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="non-empty strings"):
            change(payload={"": 1})
        with pytest.raises(ValueError, match="JSON-serializable"):
            change(payload={"bad": object()})

    def test_roundtrip_and_as_dict(self) -> None:
        entry = change(payload={"title": "t", "n": 1})
        rendered = entry.as_dict()
        assert rendered["change_id"] == "alpha@1"
        assert rendered["replica"] == "alpha"
        assert rendered["revision"] == {"alpha": 1}
        restored = ChangeEntry.from_dict(rendered)
        assert restored == entry

    def test_from_dict_rejects_bad_revision(self) -> None:
        raw = change().as_dict()
        raw["revision"] = 7
        with pytest.raises(ValueError, match="revision"):
            ChangeEntry.from_dict(raw)
        raw = change().as_dict()
        raw["payload"] = 7
        with pytest.raises(ValueError, match="payload"):
            ChangeEntry.from_dict(raw)

    def test_domination_and_concurrency(self) -> None:
        first = change(sequence=1, lamport=1, revision=vector(alpha=1))
        second = change(sequence=2, lamport=2, revision=vector(alpha=2))
        other = change(replica="beta", revision=vector(beta=1))
        assert second.dominates(first)
        assert not first.dominates(second)
        assert first.concurrent_with(other)
        assert second.is_from("alpha")
        assert not second.is_from("beta")


class TestAppliedLog:
    def test_empty(self) -> None:
        applied = AppliedLog.empty()
        assert applied.count == 0
        assert applied.replicas == ()
        assert applied.summary() == {}
        assert applied.frontier("alpha") == 0
        assert applied.highest("alpha") == 0

    def test_marked_and_frontier(self) -> None:
        first = change(sequence=1)
        third = change(sequence=3)
        applied = AppliedLog.empty().marked(first).marked(third)
        assert applied.has("alpha", 1)
        assert applied.has(ReplicaId("alpha"), 3)
        assert applied.has_change(first)
        assert applied.frontier("alpha") == 1
        assert applied.highest("alpha") == 3
        assert applied.count == 2
        assert applied.as_dict() == {"alpha": [1, 3]}
        assert applied.summary() == {"alpha": 1}

    def test_marked_many_and_missing(self) -> None:
        entries = (change(sequence=1), change(sequence=2))
        applied = AppliedLog.empty().marked_many(entries)
        assert applied.count == 2
        assert applied.frontier("alpha") == 2
        assert applied.missing(entries) == ()
        assert applied.missing((change(sequence=3),))[0].sequence == 3

    def test_merge(self) -> None:
        left = AppliedLog.empty().marked(change(sequence=1))
        right = AppliedLog.empty().marked(change(sequence=2))
        merged = left.merge(right)
        assert merged.as_dict() == {"alpha": [1, 2]}
        assert merged.frontier("alpha") == 2

    def test_invalid_positions(self) -> None:
        with pytest.raises(ValueError, match="positive"):
            AppliedLog(positions={"alpha": (0,)})
        with pytest.raises(ValueError, match="mapping"):
            AppliedLog(positions=[])  # type: ignore[arg-type]


class TestEntitySnapshot:
    def test_build(self) -> None:
        snapshot = EntitySnapshot(
            entity_id="note-1",
            payload={"title": "T"},
            revision=vector(alpha=1),
            lamport=2,
            heads=("alpha@1",),
        )
        assert snapshot.fields == ("title",)
        assert snapshot.value("title") == "T"
        assert snapshot.is_tombstone is False
        assert is_digest(snapshot.digest)
        assert snapshot.as_dict()["entity_id"] == "note-1"

    def test_tombstone(self) -> None:
        tombstone = EntitySnapshot(entity_id="note-1", deleted=True)
        assert tombstone.is_tombstone
        assert tombstone.payload == {}

    def test_tombstone_rejects_payload(self) -> None:
        with pytest.raises(ValueError, match="tombstone"):
            EntitySnapshot(entity_id="note-1", payload={"a": 1}, deleted=True)

    def test_heads_are_sorted_and_unique(self) -> None:
        snapshot = EntitySnapshot(
            entity_id="note-1",
            heads=("beta@2", "alpha@1", "beta@2"),
        )
        assert snapshot.heads == ("alpha@1", "beta@2")

    def test_invalid_head(self) -> None:
        with pytest.raises(ValueError, match="head change id"):
            EntitySnapshot(entity_id="note-1", heads=("nope",))

    def test_digest_mismatch(self) -> None:
        with pytest.raises(ValueError, match="digest mismatch"):
            EntitySnapshot(entity_id="note-1", payload={"a": 1}, digest=DIGEST)

    def test_invalid_entity(self) -> None:
        with pytest.raises(ValueError, match="Invalid entity id"):
            EntitySnapshot(entity_id="bad id")


class TestConflictRecord:
    def test_build(self) -> None:
        record = ConflictRecord(
            conflict_id="conflict-1",
            entity_id="note-1",
            kind=ConflictKind.UPDATE_UPDATE,
            heads=("beta@1", "alpha@1"),
            overlapping_fields=("title", "title"),
            strategy=ResolutionStrategy.FIELD_MERGE,
            status=ConflictStatus.OPEN,
            unresolved_fields=("title",),
        )
        assert record.heads == ("alpha@1", "beta@1")
        assert record.is_open
        assert not record.resolved
        assert record.overlapping_fields == ("title",)
        assert record.as_dict()["kind"] == "update_update"

    def test_requires_two_heads(self) -> None:
        with pytest.raises(ValueError, match="two heads"):
            ConflictRecord(
                conflict_id="conflict-1",
                entity_id="note-1",
                kind=ConflictKind.UPDATE_UPDATE,
                heads=("alpha@1",),
            )

    def test_invalid_digests(self) -> None:
        with pytest.raises(ValueError, match="base digest"):
            ConflictRecord(
                conflict_id="conflict-1",
                entity_id="note-1",
                kind=ConflictKind.UPDATE_UPDATE,
                heads=("alpha@1", "beta@1"),
                base_digest="short",
            )
        with pytest.raises(ValueError, match="head digests"):
            ConflictRecord(
                conflict_id="conflict-1",
                entity_id="note-1",
                kind=ConflictKind.UPDATE_UPDATE,
                heads=("alpha@1", "beta@1"),
                head_digests=("short",),
            )

    def test_resolved(self) -> None:
        record = ConflictRecord(
            conflict_id="conflict-1",
            entity_id="note-1",
            kind=ConflictKind.UPDATE_DELETE,
            heads=("alpha@1", "beta@1"),
            status="resolved",
        )
        assert record.resolved
        assert not record.is_open
        assert record.kind is ConflictKind.UPDATE_DELETE


class TestCheckpoint:
    def test_valid(self) -> None:
        checkpoint = Checkpoint(
            checkpoint_id="ckpt-000001",
            sequence=3,
            entry_count=3,
            state_digest=DIGEST,
            log_digest="b" * 64,
            label="pre-compact",
            vector=vector(alpha=3),
        )
        rendered = checkpoint.as_dict()
        assert rendered["checkpoint_id"] == "ckpt-000001"
        assert rendered["vector"] == {"alpha": 3}

    @pytest.mark.parametrize("checkpoint_id", ["ckpt-1", "ckpt-0000001", "backup-000001", ""])
    def test_invalid_id(self, checkpoint_id: str) -> None:
        with pytest.raises(ValueError, match="Invalid checkpoint id"):
            Checkpoint(
                checkpoint_id=checkpoint_id,
                sequence=0,
                entry_count=0,
                state_digest=DIGEST,
                log_digest=DIGEST,
            )

    def test_invalid_digests_and_counts(self) -> None:
        with pytest.raises(ValueError, match="digests"):
            Checkpoint(
                checkpoint_id="ckpt-000001",
                sequence=0,
                entry_count=0,
                state_digest="nope",
                log_digest=DIGEST,
            )
        with pytest.raises(ValueError, match="non-negative"):
            Checkpoint(
                checkpoint_id="ckpt-000001",
                sequence=-1,
                entry_count=0,
                state_digest=DIGEST,
                log_digest=DIGEST,
            )
        with pytest.raises(ValueError, match="label"):
            Checkpoint(
                checkpoint_id="ckpt-000001",
                sequence=0,
                entry_count=0,
                state_digest=DIGEST,
                log_digest=DIGEST,
                label="x" * 121,
            )


class TestReports:
    def test_compaction_result(self) -> None:
        result = CompactionResult(
            checkpoint_id="ckpt-000001",
            dropped=2,
            kept=1,
            base_position=2,
            state_digest=DIGEST,
        )
        assert result.as_dict()["dropped"] == 2
        with pytest.raises(ValueError, match="negative"):
            CompactionResult(checkpoint_id="ckpt-000001", dropped=-1, kept=0, base_position=0)
        with pytest.raises(ValueError, match="checkpoint id"):
            CompactionResult(checkpoint_id="bad", dropped=0, kept=0, base_position=0)

    def test_catch_up_plan(self) -> None:
        plan = CatchUpPlan(
            replica=ReplicaId("alpha"),
            entries=(change(sequence=1), change(sequence=2)),
            from_vector=vector(alpha=1),
            to_vector=vector(alpha=2),
        )
        assert plan.count == 2
        assert not plan.is_empty
        assert plan.change_ids == ("alpha@1", "alpha@2")
        assert plan.as_dict()["count"] == 2
        empty = CatchUpPlan(replica="alpha")
        assert empty.is_empty
        with pytest.raises(ValueError, match="checkpoint id"):
            CatchUpPlan(replica="alpha", needs_checkpoint=True, checkpoint_id="bad")

    def test_sync_report(self) -> None:
        report = SyncReport(
            source="alpha",
            target="beta",
            transferred=2,
            before=vector(beta=1),
            after=vector(beta=3),
        )
        assert report.changed
        assert report.as_dict()["transferred"] == 2
        with pytest.raises(ValueError, match="negative"):
            SyncReport(source="alpha", target="beta", transferred=-1)

    def test_replica_summary(self) -> None:
        summary = ReplicaSummary(
            replica="alpha",
            clock=3,
            vector=vector(alpha=3),
            applied=AppliedLog.empty().marked(change(sequence=1)),
            pending=2,
            entities=1,
            conflicts=1,
            open_conflicts=1,
        )
        rendered = summary.as_dict()
        assert rendered["replica"] == "alpha"
        assert rendered["frontier"] == {"alpha": 1}
        assert rendered["pending"] == 2
        with pytest.raises(ValueError, match="non-negative"):
            ReplicaSummary(replica="alpha", pending=-1)

    def test_apply_result(self) -> None:
        result = ApplyResult(
            replica="alpha",
            change_id="alpha@1",
            applied=True,
            reason="accepted",
            conflicts=("conflict-2", "conflict-1"),
        )
        assert result.is_new
        assert result.conflicts == ("conflict-1", "conflict-2")
        assert result.as_dict()["applied"] is True
        with pytest.raises(ValueError, match="change id"):
            ApplyResult(replica="alpha", change_id="nope", applied=True, reason="accepted")
        with pytest.raises(ValueError, match="reason"):
            ApplyResult(replica="alpha", change_id="alpha@1", applied=True, reason="weird")

    def test_resolution_outcome(self) -> None:
        outcome = ResolutionOutcome(
            conflict_id="conflict-1",
            entity_id="note-1",
            strategy="keep_both",
            entities=("note-1", "note-1--alpha"),
            resolved_fields=("b", "a"),
        )
        assert outcome.strategy is ResolutionStrategy.KEEP_BOTH
        assert outcome.resolved_fields == ("a", "b")
        assert outcome.as_dict()["status"] == "resolved"
        with pytest.raises(ValueError, match="conflict id"):
            ResolutionOutcome(conflict_id="", entity_id="note-1", strategy="manual")


class TestHelpers:
    def test_digests(self) -> None:
        assert content_digest({"b": 1, "a": 2}) == content_digest({"a": 2, "b": 1})
        assert len(content_digest([])) == 64
        assert payload_digest("put", {"a": 1}) != payload_digest("delete", {})
        assert short_digest(DIGEST, 8) == "a" * 8
        assert short_digest(DIGEST, 0) == ""
        assert is_digest(DIGEST)
        assert not is_digest("A" * 64)
        assert not is_digest(DIGEST[:-1])

    def test_change_ids_and_sorting(self) -> None:
        later = change(sequence=2, lamport=5)
        earlier = change(sequence=1, lamport=1)
        other = change(replica="beta", lamport=1)
        ordered = sort_changes([later, other, earlier])
        assert [entry.change_id for entry in ordered] == ["alpha@1", "beta@1", "alpha@2"]
        assert change_ids([later, earlier]) == ("alpha@1", "alpha@2")

    def test_state_and_log_digests(self) -> None:
        first = EntitySnapshot(entity_id="a", payload={"x": 1})
        second = EntitySnapshot(entity_id="b", payload={"x": 2})
        assert state_digest([first, second]) == state_digest([second, first])
        assert state_digest([first]) != state_digest([second])
        left = change(sequence=1, lamport=1)
        right = change(sequence=2, lamport=2)
        assert log_digest([left, right]) != log_digest([right, left])

    def test_predicates(self) -> None:
        assert is_change_id("alpha@1")
        assert not is_change_id("alpha@0")
        assert not is_change_id("alpha")
        assert is_entity_id("note-1")
        assert not is_entity_id("bad id")
        assert not is_entity_id(7)

    def test_clamps(self) -> None:
        assert clamp_limit(0) == 1
        assert clamp_limit(10_000) == 200
        assert clamp_limit("nope") == 50  # type: ignore[arg-type]
        assert clamp_limit(True) == 50
        assert clamp_limit(25) == 25
        assert clamp_offset(-4) == 0
        assert clamp_offset(3) == 3
        assert clamp_offset(True) == 0

    def test_metadata(self) -> None:
        assert API_VERSION == "6.0"
        assert SYNC_SCHEMA == "sync.v1"
