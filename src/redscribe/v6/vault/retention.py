"""Retention policy evaluation and non-destructive prune planning.

Retention never deletes anything by itself.  The functions in this module turn
a policy plus the current revision and snapshot inventory into a deterministic
:class:`PrunePlan`, which the storage layer may apply only when the caller
explicitly requests compaction.  This separation keeps surprise deletions out
of ordinary reads and makes policy changes reviewable before they take effect.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .types import (
    QuotaUsage,
    RetentionDecision,
    RetentionPolicy,
    Revision,
    Snapshot,
    SnapshotKind,
    ensure_size,
    ensure_tick,
    validate_snapshot_kind,
)


class RetentionError(ValueError):
    """Raised when retention inputs are inconsistent or invalid."""


@dataclass(frozen=True, slots=True)
class PrunePlan:
    """A proposed set of deletions with the bytes and reasons behind them."""

    revisions_to_prune: tuple[int, ...]
    snapshots_to_prune: tuple[str, ...]
    bytes_to_reclaim: int
    reasons: tuple[str, ...]

    def __post_init__(self) -> None:
        ensure_size(self.bytes_to_reclaim, "bytes_to_reclaim")
        object.__setattr__(self, "revisions_to_prune", tuple(sorted(set(self.revisions_to_prune))))
        object.__setattr__(self, "snapshots_to_prune", tuple(sorted(set(self.snapshots_to_prune))))
        object.__setattr__(self, "reasons", tuple(sorted(set(self.reasons))))

    @property
    def has_work(self) -> bool:
        """Return whether the plan proposes any deletion."""

        return bool(self.revisions_to_prune or self.snapshots_to_prune)

    @property
    def deletion_count(self) -> int:
        """Return the number of revisions and snapshots to remove."""

        return len(self.revisions_to_prune) + len(self.snapshots_to_prune)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""

        return {
            "revisions_to_prune": list(self.revisions_to_prune),
            "snapshots_to_prune": list(self.snapshots_to_prune),
            "bytes_to_reclaim": self.bytes_to_reclaim,
            "reasons": list(self.reasons),
            "has_work": self.has_work,
            "deletion_count": self.deletion_count,
        }


def default_policy() -> RetentionPolicy:
    """Return the package default retention policy."""

    return RetentionPolicy.default()


def policy_from_dict(payload: dict[str, Any]) -> RetentionPolicy:
    """Build a policy from a mapping, validating required fields."""

    required = ("max_revisions", "max_snapshot_age_ticks", "keep_snapshots", "max_bytes")
    for key in required:
        if key not in payload:
            raise RetentionError(f"missing policy field: {key}")
        value = payload[key]
        if not isinstance(value, int) or isinstance(value, bool):
            raise RetentionError(f"policy field must be an int: {key}")
    try:
        return RetentionPolicy(
            max_revisions=payload["max_revisions"],
            max_snapshot_age_ticks=payload["max_snapshot_age_ticks"],
            keep_snapshots=payload["keep_snapshots"],
            max_bytes=payload["max_bytes"],
        )
    except (TypeError, ValueError) as exc:
        raise RetentionError(str(exc)) from exc


def policy_to_dict(policy: RetentionPolicy) -> dict[str, int]:
    """Return a policy mapping suitable for JSON."""

    return policy.as_dict()


def validate_policy(policy: RetentionPolicy | dict[str, Any]) -> RetentionPolicy:
    """Return a validated policy from either a policy object or mapping."""

    if isinstance(policy, RetentionPolicy):
        return policy
    if isinstance(policy, dict):
        return policy_from_dict(policy)
    raise TypeError("policy must be a RetentionPolicy or mapping")


def merge_policies(base: RetentionPolicy, override: RetentionPolicy) -> RetentionPolicy:
    """Return the stricter of two policies field by field."""

    if not isinstance(base, RetentionPolicy) or not isinstance(override, RetentionPolicy):
        raise TypeError("policies must be RetentionPolicy instances")
    return RetentionPolicy(
        max_revisions=min(base.max_revisions, override.max_revisions),
        max_snapshot_age_ticks=min(
            _positive_or_zero(base.max_snapshot_age_ticks),
            _positive_or_zero(override.max_snapshot_age_ticks),
        ),
        keep_snapshots=min(base.keep_snapshots, override.keep_snapshots),
        max_bytes=min(base.max_bytes, override.max_bytes),
    )


def _positive_or_zero(value: int) -> int:
    return value if value > 0 else 0


def snapshot_age(snapshot: Snapshot, *, now_tick: int) -> int:
    """Return the non-negative age of a snapshot at ``now_tick``."""

    ensure_tick(now_tick, "now_tick")
    return max(0, now_tick - snapshot.created_tick)


def is_expired_snapshot(
    snapshot: Snapshot,
    policy: RetentionPolicy,
    *,
    now_tick: int,
) -> bool:
    """Return whether a snapshot exceeds the policy's maximum age."""

    if policy.max_snapshot_age_ticks == 0:
        return False
    return snapshot_age(snapshot, now_tick=now_tick) > policy.max_snapshot_age_ticks


def select_revisions(
    revisions: list[Revision] | tuple[Revision, ...],
    policy: RetentionPolicy,
) -> tuple[tuple[Revision, ...], tuple[Revision, ...]]:
    """Return ``(keep, prune)`` revisions under the revision-count limit."""

    ordered = sorted(revisions, key=lambda item: (item.created_tick, item.number))
    keep_count = min(len(ordered), policy.max_revisions)
    if keep_count == 0:
        return (), tuple(ordered)
    split = len(ordered) - keep_count
    return tuple(ordered[split:]), tuple(ordered[:split])


def select_snapshots(
    snapshots: list[Snapshot] | tuple[Snapshot, ...],
    policy: RetentionPolicy,
    *,
    now_tick: int,
) -> tuple[tuple[Snapshot, ...], tuple[Snapshot, ...]]:
    """Return ``(keep, prune)`` snapshots under age and count limits.

    Newer snapshots win when the count limit is exceeded.  Manual snapshots are
    ordered after automatic snapshots at the same tick so that an operator's
    deliberate checkpoint survives longer.
    """

    ordered = sorted(
        snapshots,
        key=lambda item: (
            item.created_tick,
            item.kind is not SnapshotKind.MANUAL,
            item.kind.priority,
            item.id,
        ),
    )
    keep_ids: list[str] = []
    prune_ids: list[str] = []
    for snapshot in ordered:
        if is_expired_snapshot(snapshot, policy, now_tick=now_tick):
            prune_ids.append(snapshot.id)
        else:
            keep_ids.append(snapshot.id)
    if len(keep_ids) > policy.keep_snapshots:
        overflow = len(keep_ids) - policy.keep_snapshots
        prune_ids.extend(keep_ids[:overflow])
        keep_ids = keep_ids[overflow:]
    by_id = {snapshot.id: snapshot for snapshot in ordered}
    keep = tuple(by_id[identifier] for identifier in keep_ids if identifier in by_id)
    prune = tuple(by_id[identifier] for identifier in prune_ids if identifier in by_id)
    return keep, prune


def evaluate_policy(
    revisions: list[Revision] | tuple[Revision, ...],
    snapshots: list[Snapshot] | tuple[Snapshot, ...],
    policy: RetentionPolicy,
    *,
    now_tick: int,
    used_bytes: int,
) -> RetentionDecision:
    """Evaluate a policy and return the keep/prune decision.

    Revision limits are applied globally to the supplied list.  Callers that
    manage multiple documents should evaluate each document's chain
    separately, which is what the storage engine does during compaction.
    """

    policy = validate_policy(policy)
    ensure_tick(now_tick, "now_tick")
    ensure_size(used_bytes, "used_bytes")
    keep_revisions, prune_revisions = select_revisions(revisions, policy)
    keep_snapshots, prune_snapshots = select_snapshots(snapshots, policy, now_tick=now_tick)
    reasons: list[str] = []
    if prune_revisions:
        reasons.append("max_revisions")
    if prune_snapshots:
        reasons.append("snapshot_retention")
    if used_bytes > policy.max_bytes:
        reasons.append("max_bytes")
    reason = ",".join(reasons) if reasons else "within_policy"
    return RetentionDecision(
        keep_revisions=tuple(revision.number for revision in keep_revisions),
        prune_revisions=tuple(revision.number for revision in prune_revisions),
        keep_snapshots=tuple(snapshot.id for snapshot in keep_snapshots),
        prune_snapshots=tuple(snapshot.id for snapshot in prune_snapshots),
        reason=reason,
    )


def plan_prune(
    revisions: list[Revision] | tuple[Revision, ...],
    snapshots: list[Snapshot] | tuple[Snapshot, ...],
    policy: RetentionPolicy,
    *,
    now_tick: int,
    used_bytes: int,
) -> PrunePlan:
    """Return a prune plan derived from :func:`evaluate_policy`."""

    decision = evaluate_policy(
        revisions,
        snapshots,
        policy,
        now_tick=now_tick,
        used_bytes=used_bytes,
    )
    prune_numbers = set(decision.prune_revisions)
    prune_snapshot_ids = set(decision.prune_snapshots)
    bytes_to_reclaim = sum(
        revision.size for revision in revisions if revision.number in prune_numbers
    )
    bytes_to_reclaim += sum(
        snapshot.size for snapshot in snapshots if snapshot.id in prune_snapshot_ids
    )
    reasons = tuple(decision.reason.split(",")) if decision.reason else ()
    return PrunePlan(
        revisions_to_prune=decision.prune_revisions,
        snapshots_to_prune=decision.prune_snapshots,
        bytes_to_reclaim=bytes_to_reclaim,
        reasons=reasons,
    )


def explain_decision(
    revisions: list[Revision] | tuple[Revision, ...],
    snapshots: list[Snapshot] | tuple[Snapshot, ...],
    policy: RetentionPolicy,
    *,
    now_tick: int,
    used_bytes: int,
) -> dict[str, Any]:
    """Return a human-readable audit record for a retention evaluation."""

    decision = evaluate_policy(
        revisions,
        snapshots,
        policy,
        now_tick=now_tick,
        used_bytes=used_bytes,
    )
    plan = plan_prune(
        revisions,
        snapshots,
        policy,
        now_tick=now_tick,
        used_bytes=used_bytes,
    )
    return {
        "policy": policy.as_dict(),
        "now_tick": now_tick,
        "used_bytes": used_bytes,
        "over_quota": used_bytes > policy.max_bytes,
        "decision": decision.as_dict(),
        "plan": plan.as_dict(),
    }


def quota_report(
    *,
    used_bytes: int,
    max_bytes: int,
    document_count: int,
) -> QuotaUsage:
    """Return a validated quota usage snapshot."""

    return QuotaUsage(
        used_bytes=used_bytes,
        max_bytes=max_bytes,
        document_count=document_count,
    )


def quota_from_policy(used_bytes: int, document_count: int, policy: RetentionPolicy) -> QuotaUsage:
    """Return quota usage using a policy's byte ceiling."""

    return quota_report(
        used_bytes=used_bytes,
        max_bytes=policy.max_bytes,
        document_count=document_count,
    )


def is_within_quota(used_bytes: int, policy: RetentionPolicy) -> bool:
    """Return whether ``used_bytes`` fits within the policy ceiling."""

    ensure_size(used_bytes, "used_bytes")
    return used_bytes <= policy.max_bytes


def remaining_quota(used_bytes: int, policy: RetentionPolicy) -> int:
    """Return the number of bytes remaining before the quota is exceeded."""

    ensure_size(used_bytes, "used_bytes")
    return max(0, policy.max_bytes - used_bytes)


def quota_pressure(used_bytes: int, policy: RetentionPolicy) -> float:
    """Return usage as a fraction of the policy byte ceiling."""

    ensure_size(used_bytes, "used_bytes")
    return used_bytes / policy.max_bytes


def projected_usage_after_prune(used_bytes: int, plan: PrunePlan) -> int:
    """Return the expected usage after applying a prune plan."""

    ensure_size(used_bytes, "used_bytes")
    if not isinstance(plan, PrunePlan):
        raise TypeError("plan must be a PrunePlan")
    return max(0, used_bytes - plan.bytes_to_reclaim)


def enforce(
    revisions: list[Revision] | tuple[Revision, ...],
    snapshots: list[Snapshot] | tuple[Snapshot, ...],
    policy: RetentionPolicy,
    *,
    now_tick: int,
    used_bytes: int,
) -> PrunePlan:
    """Return a prune plan without mutating any state."""

    return plan_prune(
        revisions,
        snapshots,
        policy,
        now_tick=now_tick,
        used_bytes=used_bytes,
    )


def document_decision(
    revisions: list[Revision] | tuple[Revision, ...],
    policy: RetentionPolicy,
) -> tuple[int, ...]:
    """Return revision numbers to prune for a single document chain."""

    _, prune = select_revisions(revisions, policy)
    return tuple(revision.number for revision in prune)


def snapshot_decision(
    snapshots: list[Snapshot] | tuple[Snapshot, ...],
    policy: RetentionPolicy,
    *,
    now_tick: int,
) -> tuple[str, ...]:
    """Return snapshot identifiers to prune."""

    _, prune = select_snapshots(snapshots, policy, now_tick=now_tick)
    return tuple(snapshot.id for snapshot in prune)


def kind_priority(kind: SnapshotKind | str) -> int:
    """Return the retention priority for a snapshot kind."""

    return validate_snapshot_kind(kind).priority
