from __future__ import annotations

import pytest

from redscribe.v6.vault.retention import (
    RetentionError,
    enforce,
    evaluate_policy,
    is_within_quota,
    plan_prune,
    policy_from_dict,
    projected_usage_after_prune,
    quota_report,
)
from redscribe.v6.vault.types import (
    DocumentId,
    DocumentKind,
    RetentionPolicy,
    Revision,
    Snapshot,
    SnapshotEntry,
    SnapshotKind,
)


def rev(n: int, size: int = 10) -> Revision:
    return Revision(
        DocumentId(DocumentKind.NOTE, "n1"), n, f"c{n}", size, n - 1 if n > 1 else None, n
    )


def snap(sid: str, tick: int, size: int = 5) -> Snapshot:
    return Snapshot(
        sid,
        SnapshotKind.MANUAL,
        sid,
        tick,
        (SnapshotEntry("objects/note/n1/1.json", "c1", size, 1),),
        f"chk{sid}",
        size,
    )


def test_evaluate_policy_and_plan() -> None:
    policy = RetentionPolicy(
        max_revisions=2, max_snapshot_age_ticks=10, keep_snapshots=1, max_bytes=100
    )
    decision = evaluate_policy(
        [rev(1), rev(2), rev(3)],
        [snap("s1", 1), snap("s2", 20)],
        policy,
        now_tick=25,
        used_bytes=30,
    )
    assert decision.prune_revisions == (1,)
    assert "s1" in decision.prune_snapshots
    plan = plan_prune(
        [rev(1, 10), rev(2, 10), rev(3, 10)], [snap("s1", 1, 5)], policy, now_tick=25, used_bytes=30
    )
    assert plan.bytes_to_reclaim >= 10


def test_quota_report_enforce_and_helpers() -> None:
    policy = RetentionPolicy(2, 0, 1, 100)
    usage = quota_report(used_bytes=50, max_bytes=100, document_count=2)
    assert usage.remaining_bytes == 50
    plan = enforce([rev(1), rev(2), rev(3)], [], policy, now_tick=1, used_bytes=30)
    assert plan.revisions_to_prune == (1,)
    assert is_within_quota(100, policy)
    assert not is_within_quota(101, policy)
    assert projected_usage_after_prune(30, plan) >= 0
    p2 = policy_from_dict(
        {"max_revisions": 2, "max_snapshot_age_ticks": 0, "keep_snapshots": 1, "max_bytes": 100}
    )
    assert p2.max_bytes == 100
    with pytest.raises(RetentionError):
        policy_from_dict({"max_revisions": 2})
