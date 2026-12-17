"""Pure merge algebra for concurrent change sets.

Every function here is deterministic and free of side effects. The central
idea is that a replica's materialized state is a *pure function of the set of
changes it knows*: applying the same changes in any order therefore converges
to the same entities. Ordering enters only through the total order
``(lamport, replica, sequence)`` used to break ties, never through arrival
order or wall-clock time.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.foundation.types import canonical_json
from redscribe.v6.sync.types import (
    MAX_ENTITY_ID_LENGTH,
    ChangeEntry,
    ConflictKind,
    ConflictRecord,
    ConflictStatus,
    EntityResolution,
    EntitySnapshot,
    ResolutionStrategy,
    VersionVector,
    change_ids,
    content_digest,
    sort_changes,
)


class _Missing:
    """Sentinel distinguishing an absent field from a null value."""

    __slots__ = ()

    def __repr__(self) -> str:
        return "MISSING"


MISSING: Any = _Missing()


def _same(left: object, right: object) -> bool:
    """Compare two field values structurally, treating MISSING as a value."""
    if left is MISSING or right is MISSING:
        return left is right
    return canonical_json(left) == canonical_json(right)


def heads_of(changes: Iterable[ChangeEntry]) -> tuple[ChangeEntry, ...]:
    """Return the maximal changes of a causal set.

    A change is dropped when another change causally dominates it. When two
    changes carry the same revision vector (possible after a fork-and-replay)
    the one with the greater sort key survives so the result is unique.
    """
    unique: dict[str, ChangeEntry] = {}
    for change in changes:
        unique[change.change_id] = change
    ordered = sort_changes(unique.values())
    heads: list[ChangeEntry] = []
    for candidate in ordered:
        dominated = False
        for other in ordered:
            if other.change_id == candidate.change_id:
                continue
            if other.revision.dominates(candidate.revision) and (
                other.revision != candidate.revision or other.sort_key > candidate.sort_key
            ):
                dominated = True
                break
        if not dominated:
            heads.append(candidate)
    return tuple(heads)


def common_ancestor(
    changes: Iterable[ChangeEntry],
    heads: Iterable[ChangeEntry] | None = None,
) -> ChangeEntry | None:
    """Return the latest change in the common causal past of every head."""
    materialized = tuple(changes)
    active = heads_of(materialized) if heads is None else tuple(heads)
    if not active:
        return None
    head_ids = {head.change_id for head in active}
    candidates = [
        change
        for change in materialized
        if change.change_id not in head_ids
        and all(head.revision.strictly_dominates(change.revision) for head in active)
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda change: change.sort_key)


def conflict_kind(heads: Iterable[ChangeEntry]) -> ConflictKind:
    """Classify a concurrent head set by its delete/update mix."""
    kinds = {head.kind for head in heads}
    if len(kinds) == 1:
        only = next(iter(kinds))
        return ConflictKind.DELETE_DELETE if only.is_delete else ConflictKind.UPDATE_UPDATE
    return ConflictKind.UPDATE_DELETE


def _head_field(head: ChangeEntry, name: str) -> Any:
    """Return the value a head assigns to a field, MISSING for deletes."""
    if head.is_delete:
        return MISSING
    return head.payload.get(name, MISSING)


def changed_fields(
    base: Mapping[str, Any],
    heads: Iterable[ChangeEntry],
) -> tuple[tuple[str, tuple[tuple[ChangeEntry, Any], ...]], ...]:
    """Return per-field changes against a common ancestor.

    Each item pairs a field name with the heads that changed it and the value
    they assigned (``MISSING`` means removed). Fields nobody changed are
    omitted. Results are sorted by field name.
    """
    active = tuple(heads)
    names: set[str] = set(base)
    for head in active:
        names.update(head.payload)
    result: list[tuple[str, tuple[tuple[ChangeEntry, Any], ...]]] = []
    for name in sorted(names):
        base_value = base.get(name, MISSING)
        entries = tuple(
            (head, _head_field(head, name))
            for head in active
            if not _same(_head_field(head, name), base_value)
        )
        if entries:
            result.append((name, entries))
    return tuple(result)


def overlapping_fields(
    base: Mapping[str, Any],
    heads: Iterable[ChangeEntry],
) -> tuple[str, ...]:
    """Return fields that two or more heads changed to different values."""
    overlaps: list[str] = []
    for name, entries in changed_fields(base, heads):
        if len(entries) < 2:
            continue
        first = entries[0][1]
        if any(not _same(value, first) for _, value in entries[1:]):
            overlaps.append(name)
    return tuple(overlaps)


@dataclass(frozen=True, slots=True)
class FieldMerge:
    """The payload produced by a multi-head field-level merge."""

    payload: Mapping[str, Any] = field(default_factory=dict)
    resolved_fields: tuple[str, ...] = ()
    conflicting_fields: tuple[str, ...] = ()
    winners: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "payload", dict(self.payload))
        object.__setattr__(self, "resolved_fields", tuple(sorted(set(self.resolved_fields))))
        object.__setattr__(self, "conflicting_fields", tuple(sorted(set(self.conflicting_fields))))
        object.__setattr__(self, "winners", dict(self.winners))

    @property
    def clean(self) -> bool:
        """Return whether no field needed a tie-break."""
        return not self.conflicting_fields

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "payload": dict(self.payload),
            "resolved_fields": list(self.resolved_fields),
            "conflicting_fields": list(self.conflicting_fields),
            "winners": dict(self.winners),
        }


def field_merge(
    base: Mapping[str, Any],
    heads: Iterable[ChangeEntry],
) -> FieldMerge:
    """Merge concurrent heads field by field against a common ancestor.

    Non-overlapping changes combine cleanly: a field changed by exactly one
    head takes that head's value, and a field every changing head agrees on
    takes the shared value. Overlapping fields are recorded as conflicts and
    resolved deterministically in favour of the greatest head sort key, so the
    result never depends on iteration order.
    """
    active = tuple(heads)
    payload: dict[str, Any] = {}
    resolved: list[str] = []
    conflicting: list[str] = []
    winners: dict[str, str] = {}
    for name, entries in changed_fields(base, active):
        first = entries[0][1]
        if all(_same(value, first) for _, value in entries[1:]):
            if first is not MISSING:
                payload[name] = first
            resolved.append(name)
            continue
        winner, value = max(entries, key=lambda item: item[0].sort_key)
        conflicting.append(name)
        winners[name] = winner.change_id
        if value is not MISSING:
            payload[name] = value
    for name, value in base.items():
        if name not in payload and name not in conflicting and name not in resolved:
            payload[name] = value
    return FieldMerge(
        payload=payload,
        resolved_fields=tuple(resolved),
        conflicting_fields=tuple(conflicting),
        winners=winners,
    )


@dataclass(frozen=True, slots=True)
class ThreeWayResult:
    """The result of a two-sided three-way merge."""

    payload: Mapping[str, Any] = field(default_factory=dict)
    added: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()
    updated: tuple[str, ...] = ()
    conflicting: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "payload", dict(self.payload))
        for name in ("added", "removed", "updated", "conflicting"):
            object.__setattr__(self, name, tuple(sorted(set(getattr(self, name)))))

    @property
    def clean(self) -> bool:
        """Return whether both sides merged without overlap."""
        return not self.conflicting

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "payload": dict(self.payload),
            "added": list(self.added),
            "removed": list(self.removed),
            "updated": list(self.updated),
            "conflicting": list(self.conflicting),
        }


def three_way_merge(
    base: Mapping[str, Any],
    left: Mapping[str, Any],
    right: Mapping[str, Any],
) -> ThreeWayResult:
    """Merge two edits relative to a common ancestor.

    When both sides changed a field to different values the field is reported
    as conflicting and the left value is kept; callers with richer metadata
    (Lamport clocks) should use :func:`field_merge` instead.
    """
    payload: dict[str, Any] = {}
    added: list[str] = []
    removed: list[str] = []
    updated: list[str] = []
    conflicting: list[str] = []
    names = sorted(set(base) | set(left) | set(right))
    for name in names:
        base_value = base.get(name, MISSING)
        left_value = left.get(name, MISSING)
        right_value = right.get(name, MISSING)
        if _same(left_value, right_value):
            chosen = left_value
        elif _same(left_value, base_value):
            chosen = right_value
        elif _same(right_value, base_value):
            chosen = left_value
        else:
            conflicting.append(name)
            chosen = left_value
        if chosen is not MISSING:
            payload[name] = chosen
        if _same(base_value, MISSING) and not _same(chosen, MISSING):
            added.append(name)
        elif not _same(base_value, MISSING) and _same(chosen, MISSING):
            removed.append(name)
        elif not _same(chosen, base_value):
            updated.append(name)
    return ThreeWayResult(
        payload=payload,
        added=tuple(added),
        removed=tuple(removed),
        updated=tuple(updated),
        conflicting=tuple(conflicting),
    )


def conflict_id_for(entity_id: str, heads: Iterable[ChangeEntry]) -> str:
    """Return the deterministic identity of a conflict."""
    return f"conflict-{content_digest({'entity_id': entity_id, 'heads': change_ids(heads)})[:16]}"


def renamed_entity_id(
    entity_id: str,
    replica: object,
    taken: Iterable[str] = (),
) -> str:
    """Return a deterministic, unused sibling id for a kept-both copy."""
    used = set(taken)
    suffix = f"--{replica}"
    room = MAX_ENTITY_ID_LENGTH - len(suffix)
    base = f"{entity_id[:room]}{suffix}"
    candidate = base
    counter = 2
    while candidate in used:
        tail = f"-{counter}"
        candidate = f"{base[: MAX_ENTITY_ID_LENGTH - len(tail)]}{tail}"
        counter += 1
    return candidate


def _merged_vector(heads: Iterable[ChangeEntry]) -> VersionVector:
    """Return the component-wise maximum revision of several heads."""
    vector = VersionVector.empty()
    for head in heads:
        vector = vector.merged(head.revision)
    return vector


def _snapshot_from(change: ChangeEntry, entity_id: str) -> EntitySnapshot:
    """Materialize one head as an entity snapshot."""
    return EntitySnapshot(
        entity_id=entity_id,
        payload={} if change.is_delete else dict(change.payload),
        deleted=change.is_delete,
        revision=change.revision,
        lamport=change.lamport,
        heads=(change.change_id,),
    )


def _resolved_snapshot(
    entity_id: str,
    payload: Mapping[str, Any],
    *,
    deleted: bool,
    heads: tuple[ChangeEntry, ...],
) -> EntitySnapshot:
    """Materialize a merged payload with the combined causal metadata."""
    return EntitySnapshot(
        entity_id=entity_id,
        payload={} if deleted else dict(payload),
        deleted=deleted,
        revision=_merged_vector(heads),
        lamport=max(head.lamport for head in heads),
        heads=tuple(head.change_id for head in heads),
    )


def resolve_entity(
    entity_id: str,
    changes: Iterable[ChangeEntry],
    strategy: ResolutionStrategy | str = ResolutionStrategy.LAMPORT_LAST_WRITER,
    taken: Iterable[str] = (),
    *,
    confirmed: bool = False,
) -> EntityResolution:
    """Resolve every known change of one entity into materialized state.

    The result is a pure function of ``changes`` (plus the ``taken`` id set),
    so two replicas holding the same changes always produce the same entities
    regardless of the order the changes arrived in. ``confirmed`` marks the
    strategy as an explicit operator decision: only then is the conflict record
    reported as resolved. An automatic preview merge keeps the record open so
    the console can still offer resolution choices.
    """
    policy = ResolutionStrategy.parse(strategy)
    unique: dict[str, ChangeEntry] = {}
    for change in changes:
        if change.entity_id != entity_id:
            raise ValueError(f"Change {change.change_id} belongs to {change.entity_id}")
        unique[change.change_id] = change
    heads = heads_of(unique.values())
    if not heads:
        return EntityResolution(entity_id=entity_id)
    ancestor = common_ancestor(unique.values(), heads)
    base: Mapping[str, Any] = {} if ancestor is None or ancestor.is_delete else ancestor.payload
    base_digest = "" if ancestor is None else ancestor.digest
    if len(heads) == 1:
        return EntityResolution(
            entity_id=entity_id,
            entities=(_snapshot_from(heads[0], entity_id),),
        )
    winner = heads[-1]
    overlap = overlapping_fields(base, heads)
    kind = conflict_kind(heads)
    discarded = tuple(head.change_id for head in heads if head is not winner)
    entities: list[EntitySnapshot] = []
    status = ConflictStatus.RESOLVED
    unresolved: tuple[str, ...] = ()
    merge = FieldMerge()
    if policy is ResolutionStrategy.LAMPORT_LAST_WRITER:
        entities.append(_snapshot_from(winner, entity_id))
        resolved_payload: Mapping[str, Any] = {} if winner.is_delete else dict(winner.payload)
    elif policy is ResolutionStrategy.KEEP_BOTH:
        updaters = [head for head in heads if not head.is_delete]
        if updaters:
            winner = updaters[-1]
        discarded = tuple(head.change_id for head in heads if head is not winner)
        used = set(taken) | {entity_id}
        kept: list[EntitySnapshot] = []
        for head in heads:
            if head is winner:
                kept.append(_snapshot_from(head, entity_id))
                continue
            if head.is_delete:
                continue
            sibling = renamed_entity_id(entity_id, head.replica, used)
            used.add(sibling)
            kept.append(_snapshot_from(head, sibling))
        if not kept:
            kept.append(_snapshot_from(winner, entity_id))
        entities.extend(kept)
        resolved_payload = {} if winner.is_delete else dict(winner.payload)
    elif policy is ResolutionStrategy.FIELD_MERGE:
        merge = field_merge(base, heads)
        deleted = not merge.payload and any(head.is_delete for head in heads)
        entities.append(
            _resolved_snapshot(
                entity_id,
                merge.payload,
                deleted=deleted,
                heads=heads,
            )
        )
        resolved_payload = {} if deleted else dict(merge.payload)
        unresolved = merge.conflicting_fields
        status = ConflictStatus.RESOLVED if merge.clean else ConflictStatus.OPEN
    else:
        entities.append(
            _resolved_snapshot(
                entity_id,
                {} if winner.is_delete else winner.payload,
                deleted=winner.is_delete,
                heads=heads,
            )
        )
        resolved_payload = {} if winner.is_delete else dict(winner.payload)
        unresolved = overlap
    if not confirmed or unresolved or policy is ResolutionStrategy.MANUAL:
        status = ConflictStatus.OPEN
    conflict = ConflictRecord(
        conflict_id=conflict_id_for(entity_id, heads),
        entity_id=entity_id,
        kind=kind,
        heads=tuple(head.change_id for head in heads),
        base_digest=base_digest,
        head_digests=tuple(head.digest for head in heads),
        overlapping_fields=overlap,
        strategy=policy,
        status=status,
        resolved_payload=resolved_payload,
        unresolved_fields=unresolved,
        winner=winner.change_id,
        discarded=discarded,
    )
    return EntityResolution(
        entity_id=entity_id,
        entities=tuple(sorted(entities, key=lambda entity: entity.entity_id)),
        conflicts=(conflict,),
    )
