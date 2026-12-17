"""The local sync engine: replicas, change exchange and checkpoints.

:class:`Replica` owns the knowledge of one notebook instance. Its materialized
state is a pure function of the change set it has applied, which is what makes
convergence order independent: two replicas that applied the same changes in a
different order resolve to the same entities. :class:`SyncEngine` coordinates
replicas, the shared change log and the backup store, and exposes the
operations the JSON API and the CLI call.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.foundation.types import canonical_json
from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.sync.merge import heads_of, renamed_entity_id, resolve_entity
from redscribe.v6.sync.storage import (
    BackupIntegrityError,
    BackupStore,
    ChangeLog,
    StoredCheckpoint,
    encode_change,
)
from redscribe.v6.sync.types import (
    REASON_ACCEPTED,
    REASON_DUPLICATE,
    AppliedLog,
    ApplyResult,
    CatchUpPlan,
    ChangeEntry,
    ChangeKind,
    Checkpoint,
    CompactionResult,
    ConflictRecord,
    EntityResolution,
    EntitySnapshot,
    ReplicaId,
    ReplicaSummary,
    ResolutionOutcome,
    ResolutionStrategy,
    SyncReport,
    VersionRelation,
    VersionVector,
    clamp_limit,
    clamp_offset,
    content_digest,
    log_digest,
    sort_changes,
    state_digest,
)
from redscribe.v6.sync.validation import (
    validate_change_entry,
    validate_change_payload,
    validate_entity_payload,
)


class SyncError(RuntimeError):
    """Raised for invalid engine-level sync operations."""


class Replica:
    """One replica's knowledge: applied changes, vectors and merge policy."""

    def __init__(
        self,
        replica_id: ReplicaId | str,
        *,
        strategy: ResolutionStrategy | str = ResolutionStrategy.LAMPORT_LAST_WRITER,
    ) -> None:
        self._id = ReplicaId.parse(replica_id)
        self._strategy = ResolutionStrategy.parse(strategy)
        self._strategies: dict[str, ResolutionStrategy] = {}
        self._clock = 0
        self._vector = VersionVector.empty()
        self._changes: dict[str, dict[str, ChangeEntry]] = {}
        self._applied: dict[str, set[int]] = {}
        self._revision = 0

    def __repr__(self) -> str:
        return f"Replica({self._id.value!r}, changes={self.change_count})"

    @property
    def id(self) -> ReplicaId:
        """Return the replica identifier."""
        return self._id

    @property
    def clock(self) -> int:
        """Return the Lamport clock."""
        return self._clock

    @property
    def vector(self) -> VersionVector:
        """Return the replica's version vector."""
        return self._vector

    @property
    def strategy(self) -> ResolutionStrategy:
        """Return the default resolution strategy."""
        return self._strategy

    def set_strategy(self, strategy: ResolutionStrategy | str) -> ResolutionStrategy:
        """Replace the default resolution strategy."""
        self._strategy = ResolutionStrategy.parse(strategy)
        self._touch()
        return self._strategy

    def strategy_for(self, entity_id: str) -> ResolutionStrategy:
        """Return the strategy governing one entity."""
        return self._strategies.get(entity_id, self._strategy)

    def set_entity_strategy(
        self,
        entity_id: str,
        strategy: ResolutionStrategy | str,
    ) -> ResolutionStrategy:
        """Pin one entity to a resolution strategy."""
        resolved = ResolutionStrategy.parse(strategy)
        self._strategies[entity_id] = resolved
        self._touch()
        return resolved

    @property
    def change_count(self) -> int:
        """Return how many distinct changes were applied."""
        return sum(len(bucket) for bucket in self._changes.values())

    @property
    def entity_ids(self) -> tuple[str, ...]:
        """Return every entity id the replica knows, sorted."""
        return tuple(sorted(self._changes))

    def has_applied(self, change: ChangeEntry) -> bool:
        """Return whether a change was already applied."""
        return change.sequence in self._applied.get(change.replica.value, set())

    def applied_log(self) -> AppliedLog:
        """Return the immutable applied-sequence tracker."""
        return AppliedLog(
            positions={
                replica: tuple(sorted(values))
                for replica, values in self._applied.items()
                if values
            }
        )

    def applied_count(self) -> int:
        """Return the number of applied changes."""
        return sum(len(values) for values in self._applied.values())

    def changes_for(self, entity_id: str) -> tuple[ChangeEntry, ...]:
        """Return every change known for one entity in merge order."""
        return sort_changes(self._changes.get(entity_id, {}).values())

    def all_changes(self) -> tuple[ChangeEntry, ...]:
        """Return every known change in deterministic order."""
        return sort_changes(entry for bucket in self._changes.values() for entry in bucket.values())

    def prepare_change(
        self,
        entity_id: str,
        payload: Mapping[str, Any] | None = None,
        *,
        kind: ChangeKind | str = ChangeKind.PUT,
    ) -> ChangeEntry:
        """Build the next local change without mutating the replica."""
        resolved = ChangeKind.parse(kind)
        own = self._applied.get(self._id.value, set())
        sequence = (max(own) if own else 0) + 1
        return ChangeEntry(
            replica=self._id,
            sequence=sequence,
            entity_id=entity_id,
            revision=self._vector.incremented(self._id),
            lamport=self._clock + 1,
            kind=resolved,
            payload={} if resolved.is_delete else dict(payload or {}),
        )

    def apply(self, change: ChangeEntry) -> ApplyResult:
        """Apply one change and report whether it was new."""
        if not isinstance(change, ChangeEntry):
            raise SyncError("Only ChangeEntry values can be applied")
        bucket = self._applied.setdefault(change.replica.value, set())
        if change.sequence in bucket:
            return ApplyResult(
                replica=self._id,
                change_id=change.change_id,
                applied=False,
                reason=REASON_DUPLICATE,
                conflicts=self._conflict_ids(change.entity_id),
            )
        bucket.add(change.sequence)
        self._changes.setdefault(change.entity_id, {})[change.change_id] = change
        self._clock = max(self._clock, change.lamport)
        self._vector = self._vector.merged(change.revision)
        self._touch()
        return ApplyResult(
            replica=self._id,
            change_id=change.change_id,
            applied=True,
            reason=REASON_ACCEPTED,
            conflicts=self._conflict_ids(change.entity_id),
        )

    def pending(self, entries: Iterable[ChangeEntry]) -> tuple[ChangeEntry, ...]:
        """Return the entries this replica has not applied yet."""
        return tuple(entry for entry in entries if not self.has_applied(entry))

    def _touch(self) -> None:
        """Bump the internal revision so caches recompute."""
        self._revision += 1

    def _conflict_ids(self, entity_id: str) -> tuple[str, ...]:
        """Return conflict ids for one entity under its current strategy."""
        resolution = resolve_entity(
            entity_id,
            self._changes.get(entity_id, {}).values(),
            self.strategy_for(entity_id),
        )
        return tuple(conflict.conflict_id for conflict in resolution.conflicts)

    def resolutions(self) -> tuple[EntityResolution, ...]:
        """Resolve every known entity, keeping kept-both ids unique."""
        taken: set[str] = set()
        results: list[EntityResolution] = []
        for entity_id in self.entity_ids:
            resolution = resolve_entity(
                entity_id,
                self._changes[entity_id].values(),
                self.strategy_for(entity_id),
                taken,
                confirmed=entity_id in self._strategies,
            )
            adjusted: list[EntitySnapshot] = []
            for entity in resolution.entities:
                candidate = entity
                if entity.entity_id in taken:
                    candidate = EntitySnapshot(
                        entity_id=renamed_entity_id(entity.entity_id, "dup", taken),
                        payload=entity.payload,
                        deleted=entity.deleted,
                        revision=entity.revision,
                        lamport=entity.lamport,
                        heads=entity.heads,
                    )
                taken.add(candidate.entity_id)
                adjusted.append(candidate)
            results.append(
                EntityResolution(
                    entity_id=entity_id,
                    entities=tuple(adjusted),
                    conflicts=resolution.conflicts,
                )
            )
        return tuple(results)

    def materialize(self) -> tuple[EntitySnapshot, ...]:
        """Return the full materialized state, sorted by entity id."""
        entities = [entity for resolution in self.resolutions() for entity in resolution.entities]
        return tuple(sorted(entities, key=lambda entity: entity.entity_id))

    def live_entities(self) -> tuple[EntitySnapshot, ...]:
        """Return materialized entities that are not tombstones."""
        return tuple(entity for entity in self.materialize() if not entity.is_tombstone)

    def entity(self, entity_id: str) -> EntitySnapshot | None:
        """Return one materialized entity by id."""
        return next(
            (entity for entity in self.materialize() if entity.entity_id == entity_id),
            None,
        )

    def conflicts(self, *, open_only: bool = False) -> tuple[ConflictRecord, ...]:
        """Return conflict records across every entity."""
        records = [
            conflict
            for resolution in self.resolutions()
            for conflict in resolution.conflicts
            if not open_only or conflict.is_open
        ]
        return tuple(sorted(records, key=lambda record: record.conflict_id))

    def conflict(self, conflict_id: str) -> ConflictRecord | None:
        """Return one conflict record by id."""
        return next(
            (record for record in self.conflicts() if record.conflict_id == conflict_id),
            None,
        )

    def resolve_conflict(
        self,
        conflict_id: str,
        strategy: ResolutionStrategy | str,
    ) -> ResolutionOutcome:
        """Apply a strategy to the entity behind a conflict."""
        conflict = self.conflict(conflict_id)
        if conflict is None:
            raise KeyError(f"Unknown conflict: {conflict_id}")
        policy = self.set_entity_strategy(conflict.entity_id, strategy)
        resolution = resolve_entity(
            conflict.entity_id,
            self._changes[conflict.entity_id].values(),
            policy,
            confirmed=True,
        )
        updated = resolution.conflict(conflict_id) or conflict
        primary = resolution.primary
        payload_fields = set() if primary is None else set(primary.payload)
        unresolved = set(updated.unresolved_fields)
        return ResolutionOutcome(
            conflict_id=conflict_id,
            entity_id=conflict.entity_id,
            strategy=policy,
            entities=resolution.primary_ids,
            resolved_fields=tuple(sorted(payload_fields - unresolved)),
            unresolved_fields=updated.unresolved_fields,
            discarded=updated.discarded,
            status=updated.status,
        )

    def summary(self, *, pending: int = 0) -> ReplicaSummary:
        """Return a compact report of this replica."""
        entities = self.materialize()
        conflicts = self.conflicts()
        return ReplicaSummary(
            replica=self._id,
            clock=self._clock,
            vector=self._vector,
            applied=self.applied_log(),
            pending=pending,
            entities=sum(1 for entity in entities if not entity.is_tombstone),
            tombstones=sum(1 for entity in entities if entity.is_tombstone),
            conflicts=len(conflicts),
            open_conflicts=sum(1 for conflict in conflicts if conflict.is_open),
            strategy=self._strategy,
        )

    def restore_from(self, entries: Iterable[ChangeEntry]) -> None:
        """Reset and replay a complete change history."""
        self._changes.clear()
        self._applied.clear()
        self._strategies.clear()
        self._clock = 0
        self._vector = VersionVector.empty()
        self._touch()
        for entry in sort_changes(entries):
            self.apply(entry)

    def snapshot(self) -> dict[str, object]:
        """Return a fully serializable replica snapshot."""
        return {
            "replica": self._id.value,
            "clock": self._clock,
            "vector": self._vector.as_dict(),
            "strategy": self._strategy.value,
            "strategies": {key: value.value for key, value in sorted(self._strategies.items())},
            "applied": self.applied_log().as_dict(),
            "changes": [entry.as_dict() for entry in self.all_changes()],
        }

    @classmethod
    def from_snapshot(cls, payload: Mapping[str, Any]) -> Replica:
        """Rebuild a replica from a snapshot, verifying the applied tracker."""
        if not isinstance(payload, Mapping):
            raise SyncError("Replica snapshot must be a mapping")
        replica = cls(
            str(payload["replica"]),
            strategy=str(payload.get("strategy", ResolutionStrategy.LAMPORT_LAST_WRITER.value)),
        )
        raw_changes = payload.get("changes", ())
        if isinstance(raw_changes, (str, bytes)) or not isinstance(raw_changes, Iterable):
            raise SyncError("Replica snapshot changes must be a sequence")
        for item in raw_changes:
            if not isinstance(item, Mapping):
                raise SyncError("Replica snapshot changes must be mappings")
            replica.apply(ChangeEntry.from_dict(item))
        for entity_id, strategy in dict(payload.get("strategies", {})).items():
            replica._strategies[str(entity_id)] = ResolutionStrategy.parse(str(strategy))
        stored_applied = payload.get("applied")
        if isinstance(stored_applied, Mapping):
            expected = AppliedLog(
                positions={
                    str(key): tuple(int(value) for value in values)
                    for key, values in stored_applied.items()
                }
            )
            if expected != replica.applied_log():
                raise SyncError("Applied log does not match the stored changes")
        vector_raw = payload.get("vector")
        if isinstance(vector_raw, Mapping):
            stored_vector = VersionVector.of(
                {str(key): int(value) for key, value in vector_raw.items()}
            )
            if not stored_vector.dominates(replica._vector):
                raise SyncError("Stored vector does not cover the stored changes")
            replica._vector = stored_vector
        clock = payload.get("clock")
        if isinstance(clock, int) and not isinstance(clock, bool):
            if clock < replica._clock:
                raise SyncError("Stored clock is behind the stored changes")
            replica._clock = clock
        return replica


class SyncEngine:
    """Coordinates replicas, the shared change log and backups."""

    def __init__(
        self,
        *,
        log: ChangeLog | None = None,
        backups: BackupStore | None = None,
    ) -> None:
        self.log = ChangeLog() if log is None else log
        self.backups = BackupStore() if backups is None else backups
        self._replicas: dict[str, Replica] = {}
        self._history_base: tuple[ChangeEntry, ...] = ()
        self._base_checkpoint = ""

    def add_replica(
        self,
        replica_id: ReplicaId | str,
        *,
        strategy: ResolutionStrategy | str = ResolutionStrategy.LAMPORT_LAST_WRITER,
    ) -> Replica:
        """Register a replica, rejecting duplicates."""
        replica = Replica(replica_id, strategy=strategy)
        if replica.id.value in self._replicas:
            raise SyncError(f"Replica already registered: {replica.id.value}")
        self._replicas[replica.id.value] = replica
        return replica

    def replica(self, replica_id: ReplicaId | str) -> Replica:
        """Return a registered replica or raise ``KeyError``."""
        key = str(ReplicaId.parse(replica_id))
        found = self._replicas.get(key)
        if found is None:
            raise KeyError(f"Unknown replica: {key}")
        return found

    def has_replica(self, replica_id: ReplicaId | str) -> bool:
        """Return whether a replica is registered."""
        return str(replica_id) in self._replicas

    def replicas(self) -> tuple[Replica, ...]:
        """Return registered replicas sorted by id."""
        return tuple(self._replicas[key] for key in sorted(self._replicas))

    def replica_ids(self) -> tuple[str, ...]:
        """Return registered replica ids, sorted."""
        return tuple(sorted(self._replicas))

    def append(self, entry: ChangeEntry | Mapping[str, Any]) -> ChangeEntry:
        """Validate and append a change to the shared log."""
        candidate = self._coerce_change(entry)
        return self.log.append(candidate)

    def _coerce_change(self, entry: ChangeEntry | Mapping[str, Any]) -> ChangeEntry:
        """Validate a change value or mapping without storing it."""
        if isinstance(entry, ChangeEntry):
            candidate = entry
        elif isinstance(entry, Mapping):
            raw = dict(entry)
            declared = raw.pop("change_id", None)
            report = validate_change_payload(raw)
            if not report.ok:
                raise SyncError(_report_message(report, "Invalid change"))
            candidate = ChangeEntry.from_dict(raw)
            if declared is not None and str(declared) != candidate.change_id:
                raise SyncError(
                    f"Declared change id {declared} does not match {candidate.change_id}"
                )
        else:
            raise SyncError("Change must be a ChangeEntry or mapping")
        report = validate_change_entry(candidate)
        if not report.ok:
            raise SyncError(_report_message(report, "Invalid change"))
        return candidate

    def ingest(self, entry: ChangeEntry | Mapping[str, Any]) -> ChangeEntry:
        """Alias of :meth:`append` for changes received from a peer."""
        return self.append(entry)

    def record(
        self,
        replica_id: ReplicaId | str,
        entity_id: str,
        payload: Mapping[str, Any] | None = None,
        *,
        kind: ChangeKind | str = ChangeKind.PUT,
    ) -> ChangeEntry:
        """Record a local change: build it, log it, then apply it."""
        raw = {
            "entity_id": entity_id,
            "payload": {} if payload is None else dict(payload),
            "kind": ChangeKind.parse(kind).value,
        }
        report = validate_entity_payload(raw)
        if not report.ok:
            raise SyncError(_report_message(report, "Invalid entity change"))
        replica = self.replica(replica_id)
        entry = replica.prepare_change(entity_id, payload, kind=kind)
        self.log.append(entry)
        replica.apply(entry)
        return entry

    def record_delete(self, replica_id: ReplicaId | str, entity_id: str) -> ChangeEntry:
        """Record a deletion of one entity."""
        return self.record(replica_id, entity_id, kind=ChangeKind.DELETE)

    def apply_change(self, replica_id: ReplicaId | str, change_id: str) -> ApplyResult:
        """Apply one logged change to a replica."""
        replica = self.replica(replica_id)
        return replica.apply(self.log.require(change_id))

    def push(
        self,
        replica_id: ReplicaId | str,
        entries: Iterable[ChangeEntry | Mapping[str, Any]],
    ) -> tuple[ApplyResult, ...]:
        """Receive changes from a peer: log new ones, then apply them all."""
        replica = self.replica(replica_id)
        results: list[ApplyResult] = []
        for raw in entries:
            candidate = self._coerce_change(raw)
            existing = self.log.get(candidate.change_id)
            entry = self.log.append(candidate) if existing is None else existing
            results.append(replica.apply(entry))
        return tuple(results)

    def plan_catch_up(self, replica_id: ReplicaId | str) -> CatchUpPlan:
        """Return the changes a replica still needs, in merge order."""
        replica = self.replica(replica_id)
        pending = replica.pending(self.log.entries())
        ordered = sort_changes(pending)
        to_vector = replica.vector
        for entry in ordered:
            to_vector = to_vector.merged(entry.revision)
        needs_checkpoint = (
            self.log.is_compacted and replica.applied_count() < self.log.base_position
        )
        return CatchUpPlan(
            replica=replica.id,
            entries=ordered,
            from_vector=replica.vector,
            to_vector=to_vector,
            needs_checkpoint=needs_checkpoint,
            checkpoint_id=self._base_checkpoint if needs_checkpoint else "",
        )

    def pull(self, replica_id: ReplicaId | str) -> tuple[ApplyResult, ...]:
        """Apply every pending logged change to a replica."""
        plan = self.plan_catch_up(replica_id)
        if plan.needs_checkpoint:
            raise SyncError(
                f"Replica {plan.replica.value} needs checkpoint {plan.checkpoint_id} first"
            )
        replica = self.replica(replica_id)
        return tuple(replica.apply(entry) for entry in plan.entries)

    def sync(
        self,
        source_id: ReplicaId | str,
        target_id: ReplicaId | str,
        *,
        strategy: ResolutionStrategy | str | None = None,
    ) -> SyncReport:
        """Bring a target replica up to date with the shared log."""
        source = self.replica(source_id)
        target = self.replica(target_id)
        if source.id == target.id:
            raise SyncError("Cannot sync a replica with itself")
        policy = target.strategy if strategy is None else target.set_strategy(strategy)
        before = target.vector
        open_before = len(target.conflicts(open_only=True))
        plan = self.plan_catch_up(target.id)
        if plan.needs_checkpoint:
            raise SyncError(
                f"Replica {target.id.value} needs checkpoint {plan.checkpoint_id} first"
            )
        results = tuple(target.apply(entry) for entry in plan.entries)
        open_after = len(target.conflicts(open_only=True))
        transferred = sum(1 for result in results if result.applied)
        return SyncReport(
            source=source.id,
            target=target.id,
            strategy=policy,
            transferred=transferred,
            skipped=len(results) - transferred,
            conflicts=open_after,
            resolved=max(0, open_before - open_after),
            before=before,
            after=target.vector,
        )

    def compare(
        self,
        source_id: ReplicaId | str,
        target_id: ReplicaId | str,
    ) -> VersionRelation:
        """Compare two replica version vectors."""
        return self.replica(source_id).vector.compare(self.replica(target_id).vector)

    def materialize(self, replica_id: ReplicaId | str) -> tuple[EntitySnapshot, ...]:
        """Return a replica's materialized state."""
        return self.replica(replica_id).materialize()

    def entity(self, replica_id: ReplicaId | str, entity_id: str) -> EntitySnapshot | None:
        """Return one materialized entity."""
        return self.replica(replica_id).entity(entity_id)

    def conflicts(
        self,
        replica_id: ReplicaId | str,
        *,
        open_only: bool = False,
    ) -> tuple[ConflictRecord, ...]:
        """Return a replica's conflict records."""
        return self.replica(replica_id).conflicts(open_only=open_only)

    def resolve_conflict(
        self,
        replica_id: ReplicaId | str,
        conflict_id: str,
        strategy: ResolutionStrategy | str,
    ) -> ResolutionOutcome:
        """Resolve one conflict on a replica."""
        return self.replica(replica_id).resolve_conflict(conflict_id, strategy)

    def changes(
        self,
        *,
        replica_id: ReplicaId | str | None = None,
        entity_id: str | None = None,
        offset: int = 0,
        limit: int | None = None,
    ) -> tuple[ChangeEntry, ...]:
        """Query the shared change log with filters and pagination."""
        entries = self.log.entries()
        if replica_id is not None:
            key = str(ReplicaId.parse(replica_id))
            entries = tuple(entry for entry in entries if entry.replica.value == key)
        if entity_id is not None:
            entries = tuple(entry for entry in entries if entry.entity_id == entity_id)
        start = clamp_offset(offset)
        size = None if limit is None else clamp_limit(limit)
        return entries[start:] if size is None else entries[start : start + size]

    def change(self, change_id: str) -> ChangeEntry:
        """Return one logged change by id."""
        return self.log.require(change_id)

    def checkpoint(self, replica_id: ReplicaId | str, label: str = "") -> Checkpoint:
        """Capture a replica's state plus the full logical log as a backup."""
        replica = self.replica(replica_id)
        entries = self._history_base + self.log.prefix_entries()
        entities = replica.materialize()
        checkpoint = Checkpoint(
            checkpoint_id=self.backups.next_id(),
            sequence=self.log.head_position,
            entry_count=len(entries),
            state_digest=state_digest(entities),
            log_digest=log_digest(entries),
            label=label,
            vector=replica.vector,
        )
        return self.backups.create(checkpoint, entries, entities)

    def checkpoints(self) -> tuple[Checkpoint, ...]:
        """Return every stored checkpoint."""
        return self.backups.list()

    def restore_checkpoint(
        self,
        replica_id: ReplicaId | str,
        checkpoint_id: str,
    ) -> Checkpoint:
        """Restore a replica to a checkpoint and verify the state digest."""
        replica = self.replica(replica_id)
        stored: StoredCheckpoint = self.backups.restore(checkpoint_id)
        replica.restore_from(stored.entries)
        actual = state_digest(replica.materialize())
        if actual != stored.checkpoint.state_digest:
            raise BackupIntegrityError(f"Restored state digest mismatch for {checkpoint_id}")
        if self.log.is_compacted and len(stored.entries) >= self.log.base_position:
            self._history_base = stored.entries[: self.log.base_position]
        return stored.checkpoint

    def compact(self) -> CompactionResult:
        """Drop the log prefix protected by the latest checkpoint."""
        latest = self.backups.latest()
        if latest is None:
            raise SyncError("A checkpoint is required before compaction")
        stored = self.backups.restore(latest.checkpoint_id)
        if latest.sequence > self.log.head_position:
            raise SyncError("Checkpoint is ahead of the change log")
        prefix = self._history_base + self.log.prefix_entries(latest.sequence)
        if log_digest(prefix) != latest.log_digest:
            raise SyncError("Checkpoint does not match the current change log")
        dropped = self.log.compact(latest.sequence)
        self._history_base = stored.entries
        self._base_checkpoint = latest.checkpoint_id
        return CompactionResult(
            checkpoint_id=latest.checkpoint_id,
            dropped=dropped,
            kept=len(self.log),
            base_position=self.log.base_position,
            state_digest=latest.state_digest,
        )

    def summary(self, replica_id: ReplicaId | str) -> ReplicaSummary:
        """Return a replica summary including pending change count."""
        replica = self.replica(replica_id)
        pending = len(replica.pending(self.log.entries()))
        return replica.summary(pending=pending)

    def convergence_digest(self, replica_id: ReplicaId | str) -> str:
        """Return the state digest of a replica's materialized view."""
        return state_digest(self.materialize(replica_id))

    def converged(self, left_id: ReplicaId | str, right_id: ReplicaId | str) -> bool:
        """Return whether two replicas agree on state when vectors are equal."""
        left = self.replica(left_id)
        right = self.replica(right_id)
        if left.vector.compare(right.vector) is not VersionRelation.EQUAL:
            return False
        return self.convergence_digest(left.id) == self.convergence_digest(right.id)

    def validate(self) -> ValidationReport:
        """Validate the log, backups and every replica's invariants."""
        report = ValidationReport()
        report.extend(self.log.validate())
        for issue in self.backups.integrity_check():
            report.add(issue)
        digests: dict[str, str] = {}
        for replica in self.replicas():
            entities = replica.materialize()
            seen: set[str] = set()
            for entity in entities:
                if entity.entity_id in seen:
                    report.error(
                        "duplicate_entity",
                        f"Duplicate materialized entity: {entity.entity_id}",
                        replica.id.value,
                    )
                seen.add(entity.entity_id)
            digest = state_digest(entities)
            vector_key = canonical_json(replica.vector.as_dict())
            previous = digests.get(vector_key)
            if previous is not None and previous != digest:
                report.error(
                    "divergent_state",
                    "Replicas with equal vectors have different state",
                    replica.id.value,
                )
            digests[vector_key] = digest
            for entry in replica.all_changes():
                if not replica.vector.dominates(entry.revision):
                    report.error(
                        "vector_gap",
                        f"Vector does not cover {entry.change_id}",
                        replica.id.value,
                    )
        if self._base_checkpoint and self.backups.get(self._base_checkpoint) is None:
            report.error(
                "missing_checkpoint",
                f"Base checkpoint is not stored: {self._base_checkpoint}",
                "checkpoint",
            )
        return report

    def health_report(self) -> dict[str, object]:
        """Return a deterministic health summary."""
        report = self.validate()
        return {
            "status": "ok" if report.ok else "degraded",
            "schema": "sync.v1",
            "counts": {
                "replicas": len(self._replicas),
                "changes": len(self.log),
                "checkpoints": len(self.backups),
            },
            "base_position": self.log.base_position,
            "head_position": self.log.head_position,
            "digest": self.log.digest(),
            "vector": self.log.vector().as_dict(),
            "replicas": [self.summary(key).as_dict() for key in self.replica_ids()],
            "issues": [issue.as_dict() for issue in report.issues],
        }

    def snapshot(self) -> dict[str, object]:
        """Return a fully serializable engine snapshot."""
        return {
            "schema": "sync.engine.v1",
            "replicas": [replica.snapshot() for replica in self.replicas()],
            "log": self.log.snapshot(),
            "backups": self.backups.snapshot(),
            "history_base": [entry.as_dict() for entry in self._history_base],
            "base_checkpoint": self._base_checkpoint,
        }

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Rebuild replicas, log and backups from a snapshot."""
        if not isinstance(payload, Mapping):
            raise SyncError("Engine snapshot must be a mapping")
        raw_replicas = payload.get("replicas", ())
        if isinstance(raw_replicas, (str, bytes)) or not isinstance(raw_replicas, Iterable):
            raise SyncError("Engine snapshot replicas must be a sequence")
        replicas = [
            Replica.from_snapshot(item) for item in raw_replicas if isinstance(item, Mapping)
        ]
        raw_log = payload.get("log", {})
        if not isinstance(raw_log, Mapping):
            raise SyncError("Engine snapshot log must be a mapping")
        log = ChangeLog()
        log.restore(raw_log)
        backups = BackupStore()
        raw_backups = payload.get("backups", {})
        if isinstance(raw_backups, Mapping):
            backups.from_snapshot(raw_backups)
        history: list[ChangeEntry] = []
        for item in payload.get("history_base", ()):
            if isinstance(item, Mapping):
                history.append(ChangeEntry.from_dict(item))
        self._replicas = {replica.id.value: replica for replica in replicas}
        self.log = log
        self.backups = backups
        self._history_base = tuple(history)
        self._base_checkpoint = str(payload.get("base_checkpoint", ""))

    def signature(self) -> str:
        """Return a deterministic digest of the engine snapshot."""
        return content_digest(self.snapshot())

    def encode(self, change: ChangeEntry) -> str:
        """Encode one change for transport."""
        return encode_change(change)


def _report_message(report: ValidationReport, fallback: str) -> str:
    """Return the first issue message of a report."""
    first = report.first()
    return first.message if first is not None else fallback


def create_engine(*replica_ids: str) -> SyncEngine:
    """Build an engine with one replica per given id."""
    engine = SyncEngine()
    for replica_id in replica_ids:
        engine.add_replica(replica_id)
    return engine


def concurrent_heads(changes: Iterable[ChangeEntry]) -> tuple[ChangeEntry, ...]:
    """Return the maximal changes of a causal set."""
    return heads_of(changes)


@dataclass(frozen=True, slots=True)
class SyncDigest:
    """A compact digest of an engine's vectors and state."""

    replicas: Mapping[str, str] = field(default_factory=dict)
    log: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "replicas", dict(self.replicas))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"replicas": dict(self.replicas), "log": self.log}


def engine_digest(engine: SyncEngine) -> SyncDigest:
    """Return per-replica state digests plus the log digest."""
    return SyncDigest(
        replicas={
            replica.id.value: engine.convergence_digest(replica.id) for replica in engine.replicas()
        },
        log=engine.log.digest(),
    )


def pending_count(engine: SyncEngine, replica_id: ReplicaId | str) -> int:
    """Return how many logged changes a replica has not applied."""
    replica = engine.replica(replica_id)
    return len(replica.pending(engine.log.entries()))
