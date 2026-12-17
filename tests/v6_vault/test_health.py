from __future__ import annotations

from pathlib import Path

import pytest

from redscribe.v6.vault.health import (
    HealthFinding,
    HealthLevel,
    HealthReport,
    assess_health,
    assess_integrity,
    assess_manifest,
    assess_quota,
    assess_retention,
    assess_snapshots,
    assess_store,
    blocking_codes,
    health_summary,
    overall_level,
    validate_health_level,
)
from redscribe.v6.vault.store import VaultStore
from redscribe.v6.vault.types import (
    SCHEMA_VERSION,
    IntegrityIssue,
    IntegrityReport,
    QuotaUsage,
    RetentionPolicy,
    Snapshot,
    SnapshotEntry,
    SnapshotKind,
    StoreStats,
    VaultManifest,
)


def make_snapshot(
    identifier: str = "s1",
    *,
    tick: int = 1,
    entries: tuple[SnapshotEntry, ...] | None = None,
) -> Snapshot:
    captured = (
        entries if entries is not None else (SnapshotEntry("objects/note/a/1.json", "aaa", 10, 1),)
    )
    return Snapshot(
        id=identifier,
        kind=SnapshotKind.MANUAL,
        label="baseline",
        created_tick=tick,
        entries=captured,
        checksum="aa",
        size=sum(entry.size for entry in captured),
    )


def make_stats(
    *,
    documents: int = 2,
    revisions: int = 3,
    snapshots: int = 1,
    total_bytes: int = 20,
    used_bytes: int = 20,
    max_bytes: int = 100,
) -> StoreStats:
    return StoreStats(
        document_count=documents,
        revision_count=revisions,
        snapshot_count=snapshots,
        total_bytes=total_bytes,
        quota=QuotaUsage(
            used_bytes=used_bytes,
            max_bytes=max_bytes,
            document_count=documents,
        ),
    )


def make_manifest(
    *,
    schema: int = SCHEMA_VERSION,
    documents: int = 2,
    revisions: int = 3,
    total_bytes: int = 20,
    head: int | None = 3,
    created: int = 0,
) -> VaultManifest:
    return VaultManifest(
        schema=schema,
        document_count=documents,
        revision_count=revisions,
        total_bytes=total_bytes,
        head_revision=head,
        created_tick=created,
    )


def test_health_level_ordering_and_validation() -> None:
    assert HealthLevel.OK.rank < HealthLevel.WARNING.rank < HealthLevel.CRITICAL.rank
    assert not HealthLevel.OK.is_blocking
    assert not HealthLevel.WARNING.is_blocking
    assert HealthLevel.CRITICAL.is_blocking
    assert HealthLevel.all_values() == ("ok", "warning", "critical")

    assert validate_health_level(" WARNING ") is HealthLevel.WARNING
    assert validate_health_level(HealthLevel.OK) is HealthLevel.OK
    with pytest.raises(ValueError):
        validate_health_level("bogus")
    with pytest.raises(ValueError):
        validate_health_level(None)  # type: ignore[arg-type]


def test_health_finding_validation_and_roundtrip() -> None:
    finding = HealthFinding(
        code=" Quota_Pressure ",
        level="warning",
        message=" nearly full ",
        path=" manifest.json ",
    )
    assert finding.code == "quota_pressure"
    assert finding.level is HealthLevel.WARNING
    assert finding.message == "nearly full"
    assert finding.path == "manifest.json"
    assert not finding.is_blocking
    payload = finding.as_dict()
    assert payload["blocking"] is False
    assert HealthFinding.from_dict(payload) == finding

    no_path = HealthFinding.from_dict({"code": "x", "level": "ok", "message": "fine", "path": None})
    assert no_path.path is None

    with pytest.raises(ValueError):
        HealthFinding(code=" ", level="ok", message="x")
    with pytest.raises(ValueError):
        HealthFinding(code="x", level="ok", message=" ")
    with pytest.raises(ValueError):
        HealthFinding(code="x", level="bogus", message="x")


def test_overall_level() -> None:
    assert overall_level([]) is HealthLevel.OK
    warning = HealthFinding(code="w", level="warning", message="w")
    critical = HealthFinding(code="c", level="critical", message="c")
    assert overall_level([warning]) is HealthLevel.WARNING
    assert overall_level([warning, critical]) is HealthLevel.CRITICAL
    assert overall_level([critical, warning]) is HealthLevel.CRITICAL


def test_health_report_properties_and_merge() -> None:
    warning = HealthFinding(code="b_warning", level="warning", message="w")
    critical = HealthFinding(code="a_critical", level="critical", message="c")
    report = HealthReport(
        level=HealthLevel.OK,
        findings=(warning, critical),
        checked_documents=2,
        checked_snapshots=1,
        utilization=0.5,
    )
    assert report.level is HealthLevel.CRITICAL
    assert not report.healthy
    assert report.blocking
    assert report.exit_code == 2
    assert report.codes == ("a_critical", "b_warning")
    assert report.has_code("A_CRITICAL")
    assert not report.has_code("missing")
    assert report.by_level() == {"ok": 0, "warning": 1, "critical": 1}
    assert blocking_codes(report) == ("a_critical",)

    empty = HealthReport(
        level=HealthLevel.CRITICAL,
        findings=(),
        checked_documents=0,
        checked_snapshots=0,
        utilization=0.0,
    )
    assert empty.level is HealthLevel.OK
    assert empty.healthy
    assert empty.exit_code == 0

    merged = empty.merge(report)
    assert merged.checked_documents == 2
    assert merged.checked_snapshots == 1
    assert merged.utilization == 0.5
    assert merged.level is HealthLevel.CRITICAL


def test_health_report_serialization() -> None:
    report = HealthReport(
        level=HealthLevel.OK,
        findings=(HealthFinding(code="w", level="warning", message="w"),),
        checked_documents=3,
        checked_snapshots=2,
        utilization=0.25,
    )
    payload = report.as_dict()
    assert payload["level"] == "warning"
    assert payload["exit_code"] == 1
    assert payload["counts"]["warning"] == 1
    restored = HealthReport.from_dict(payload)
    assert restored == report
    assert restored.as_dict() == payload

    assert HealthReport.from_dict({}).level is HealthLevel.OK
    with pytest.raises(ValueError):
        HealthReport.from_dict({"findings": "nope"})
    with pytest.raises(ValueError):
        HealthReport.from_dict({"findings": [1]})


def test_report_validation() -> None:
    with pytest.raises(ValueError):
        HealthReport(
            level=HealthLevel.OK,
            findings=(),
            checked_documents=-1,
            checked_snapshots=0,
            utilization=0.0,
        )
    with pytest.raises(ValueError):
        HealthReport(
            level=HealthLevel.OK,
            findings=(),
            checked_documents=0,
            checked_snapshots=0,
            utilization=-0.1,
        )


def test_assess_integrity() -> None:
    healthy = IntegrityReport(checked=2, issues=(), healthy=True, repaired=())
    assert assess_integrity(healthy) == []

    warning_issue = IntegrityIssue(
        code="checksum_mismatch",
        path="objects/note/a/1.json",
        detail="digest mismatch",
        severity="warning",
    )
    critical_issue = IntegrityIssue(
        code="missing_object",
        path="objects/note/b/1.json",
        detail="object absent",
        severity="error",
    )
    report = IntegrityReport(
        checked=2,
        issues=(warning_issue, critical_issue),
        healthy=False,
        repaired=(),
    )
    findings = assess_integrity(report)
    assert [finding.code for finding in findings] == [
        "integrity_checksum_mismatch",
        "integrity_missing_object",
    ]
    assert findings[0].level is HealthLevel.WARNING
    assert findings[1].level is HealthLevel.CRITICAL
    assert findings[0].path == "objects/note/a/1.json"


def test_assess_quota() -> None:
    assert assess_quota(QuotaUsage(used_bytes=10, max_bytes=100, document_count=1)) == []

    warning = assess_quota(QuotaUsage(used_bytes=80, max_bytes=100, document_count=1))
    assert [finding.code for finding in warning] == ["quota_pressure"]
    assert warning[0].level is HealthLevel.WARNING

    critical = assess_quota(QuotaUsage(used_bytes=100, max_bytes=100, document_count=1))
    assert [finding.code for finding in critical] == ["quota_exceeded"]
    assert critical[0].level is HealthLevel.CRITICAL

    over = assess_quota(QuotaUsage(used_bytes=120, max_bytes=100, document_count=1))
    assert over[0].code == "quota_exceeded"

    custom = assess_quota(
        QuotaUsage(used_bytes=50, max_bytes=100, document_count=1),
        warn_utilization=0.4,
        critical_utilization=0.9,
    )
    assert custom[0].code == "quota_pressure"

    with pytest.raises(ValueError):
        assess_quota(
            QuotaUsage(used_bytes=1, max_bytes=100, document_count=1),
            warn_utilization=0.9,
            critical_utilization=0.8,
        )
    with pytest.raises(ValueError):
        assess_quota(
            QuotaUsage(used_bytes=1, max_bytes=100, document_count=1),
            warn_utilization=0.0,
            critical_utilization=0.8,
        )


def test_assess_snapshots_empty_and_fresh() -> None:
    missing = assess_snapshots((), now_tick=10)
    assert [finding.code for finding in missing] == ["snapshots_missing"]
    assert missing[0].level is HealthLevel.WARNING

    fresh = assess_snapshots(
        [make_snapshot(tick=9)],
        now_tick=10,
        policy=RetentionPolicy(
            max_revisions=10,
            max_snapshot_age_ticks=5,
            keep_snapshots=5,
            max_bytes=1000,
        ),
    )
    assert fresh == []


def test_assess_snapshots_stale_backlog_and_empty() -> None:
    policy = RetentionPolicy(
        max_revisions=10,
        max_snapshot_age_ticks=2,
        keep_snapshots=1,
        max_bytes=1000,
    )
    snapshots = [
        make_snapshot("s1", tick=1),
        make_snapshot("s2", tick=2),
        make_snapshot(
            "s3",
            tick=3,
            entries=(),
        ),
        make_snapshot("s4", tick=4),
    ]
    findings = assess_snapshots(snapshots, now_tick=10, policy=policy)
    codes = [finding.code for finding in findings]
    assert "snapshots_stale" in codes
    assert "snapshots_backlog" in codes
    assert "snapshot_empty" in codes
    assert all(finding.level is HealthLevel.WARNING for finding in findings)

    stale = next(finding for finding in findings if finding.code == "snapshots_stale")
    assert stale.path == "s4"

    empty = next(finding for finding in findings if finding.code == "snapshot_empty")
    assert empty.path == "s3"


def test_assess_snapshots_requires_non_negative_tick() -> None:
    with pytest.raises(ValueError):
        assess_snapshots([], now_tick=-1)


def test_assess_retention() -> None:
    clean = assess_retention(
        RetentionPolicy(
            max_revisions=10,
            max_snapshot_age_ticks=5,
            keep_snapshots=2,
            max_bytes=8192,
        )
    )
    assert clean == []

    policy = RetentionPolicy(
        max_revisions=1,
        max_snapshot_age_ticks=0,
        keep_snapshots=1,
        max_bytes=100,
    )
    codes = [finding.code for finding in assess_retention(policy)]
    assert codes == [
        "retention_revision_floor",
        "retention_unbounded_snapshots",
        "retention_small_quota",
    ]
    assert all(finding.level is HealthLevel.WARNING for finding in assess_retention(policy))


def test_assess_manifest() -> None:
    stats = make_stats()
    assert assess_manifest(make_manifest(), stats) == []

    findings = assess_manifest(
        make_manifest(schema=SCHEMA_VERSION + 1, documents=1, revisions=2, total_bytes=9),
        stats,
    )
    codes = [finding.code for finding in findings]
    assert codes == [
        "manifest_schema",
        "manifest_document_mismatch",
        "manifest_revision_mismatch",
        "manifest_bytes_mismatch",
    ]
    assert findings[0].level is HealthLevel.CRITICAL
    assert findings[1].level is HealthLevel.CRITICAL
    assert findings[2].level is HealthLevel.WARNING
    assert findings[3].level is HealthLevel.WARNING


def test_assess_health_clean_and_warning() -> None:
    stats = make_stats(snapshots=1)
    clean = assess_health(
        stats,
        integrity=IntegrityReport(checked=2, issues=(), healthy=True, repaired=()),
        snapshots=[make_snapshot(tick=1)],
        now_tick=1,
        manifest=make_manifest(),
    )
    assert clean.level is HealthLevel.OK
    assert clean.healthy
    assert clean.checked_documents == 2
    assert clean.checked_snapshots == 1
    assert clean.utilization == pytest.approx(0.2)

    warning = assess_health(
        make_stats(used_bytes=85, max_bytes=100),
        integrity=IntegrityReport(checked=2, issues=(), healthy=True, repaired=()),
        snapshots=[],
        now_tick=1,
        policy=RetentionPolicy(
            max_revisions=1,
            max_snapshot_age_ticks=0,
            keep_snapshots=1,
            max_bytes=100,
        ),
    )
    codes = warning.codes
    assert "snapshots_missing" in codes
    assert "quota_pressure" in codes
    assert "retention_revision_floor" in codes
    assert warning.level is HealthLevel.WARNING
    assert warning.exit_code == 1


def test_assess_health_missing_integrity_uses_stats() -> None:
    report = assess_health(make_stats(documents=4), snapshots=[make_snapshot()])
    assert report.checked_documents == 4
    assert report.checked_snapshots == 1


def test_health_summary() -> None:
    report = HealthReport(
        level=HealthLevel.OK,
        findings=(HealthFinding(code="w", level="warning", message="w"),),
        checked_documents=2,
        checked_snapshots=1,
        utilization=0.5,
    )
    summary = health_summary(report)
    assert summary["level"] == "warning"
    assert summary["findings"] == 1
    assert summary["documents"] == 2
    assert summary["snapshots"] == 1
    assert summary["blocking"] is False


def test_assess_store_reads_real_vault(store: VaultStore, vault_root: Path) -> None:
    store.put(
        kind="note",
        value="a",
        title="Alpha",
        body="body",
        created_tick=1,
        updated_tick=1,
        tags=("alpha",),
        note="init",
    )
    store.snapshot("s1", created_tick=1)
    report = assess_store(store, now_tick=1)
    assert isinstance(report, HealthReport)
    assert report.checked_documents == 1
    assert report.checked_snapshots == 1
    assert report.utilization > 0
    assert "retention_unbounded_snapshots" in report.codes
    assert report.level is HealthLevel.WARNING

    no_verify = assess_store(store, now_tick=1, verify_objects=False)
    assert no_verify.checked_documents == 1
    assert vault_root.exists()
