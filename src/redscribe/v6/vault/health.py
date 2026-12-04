"""Health assessment for a vault.

A health check combines four independent signals: object integrity, byte and
document quota pressure, snapshot freshness, and manifest consistency.  The
result is a small ordered list of findings plus an overall level that maps to an
exit code.  The module is deliberately side-effect free except for the optional
:func:`assess_store` convenience wrapper, which only reads from a store.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from typing import Any

from .types import (
    SCHEMA_VERSION,
    IntegrityReport,
    QuotaUsage,
    RetentionPolicy,
    Snapshot,
    StoreStats,
    VaultManifest,
    ensure_size,
    ensure_tick,
)


class HealthLevel(str, Enum):
    """Severity of an overall health assessment."""

    OK = "ok"
    WARNING = "warning"
    CRITICAL = "critical"

    @property
    def rank(self) -> int:
        """Return a sortable rank for the level."""

        return {"ok": 0, "warning": 1, "critical": 2}[self.value]

    @property
    def is_blocking(self) -> bool:
        """Return whether the level should fail a health gate."""

        return self is HealthLevel.CRITICAL

    @classmethod
    def all_values(cls) -> tuple[str, ...]:
        """Return every level value in escalation order."""

        return tuple(level.value for level in cls)


def validate_health_level(value: HealthLevel | str) -> HealthLevel:
    """Return a :class:`HealthLevel` for ``value``."""

    if isinstance(value, HealthLevel):
        return value
    try:
        return HealthLevel(value.strip().lower())
    except (AttributeError, ValueError) as exc:
        allowed = ", ".join(HealthLevel.all_values())
        raise ValueError(f"unknown health level: {value!r}; allowed: {allowed}") from exc


_LEVEL_RANK = {level.value: level.rank for level in HealthLevel}


@dataclass(frozen=True, slots=True)
class HealthFinding:
    """One observation that contributes to an overall health level."""

    code: str
    level: HealthLevel
    message: str
    path: str | None = None

    def __post_init__(self) -> None:
        code = self.code.strip().lower()
        if not code:
            raise ValueError("health finding code must not be empty")
        level = validate_health_level(self.level)
        message = self.message.strip()
        if not message:
            raise ValueError("health finding message must not be empty")
        path = None if self.path is None else self.path.strip() or None
        object.__setattr__(self, "code", code)
        object.__setattr__(self, "level", level)
        object.__setattr__(self, "message", message)
        object.__setattr__(self, "path", path)

    @property
    def is_blocking(self) -> bool:
        """Return whether this finding blocks a health gate."""

        return self.level.is_blocking

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "code": self.code,
            "level": self.level.value,
            "message": self.message,
            "path": self.path,
            "blocking": self.is_blocking,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> HealthFinding:
        """Build a finding from a serialized mapping."""

        path = payload.get("path")
        return cls(
            code=str(payload["code"]),
            level=validate_health_level(str(payload["level"])),
            message=str(payload["message"]),
            path=None if path is None else str(path),
        )


def overall_level(findings: Iterable[HealthFinding]) -> HealthLevel:
    """Return the highest level present in ``findings``."""

    level = HealthLevel.OK
    for finding in findings:
        if finding.level.rank > level.rank:
            level = finding.level
    return level


@dataclass(frozen=True, slots=True)
class HealthReport:
    """The aggregate result of a vault health assessment."""

    level: HealthLevel
    findings: tuple[HealthFinding, ...]
    checked_documents: int
    checked_snapshots: int
    utilization: float

    def __post_init__(self) -> None:
        ensure_size(self.checked_documents, "checked_documents")
        ensure_size(self.checked_snapshots, "checked_snapshots")
        if self.utilization < 0:
            raise ValueError("utilization must be non-negative")
        findings = tuple(
            sorted(self.findings, key=lambda item: (-item.level.rank, item.code, item.path or ""))
        )
        level = overall_level(findings)
        object.__setattr__(self, "findings", findings)
        object.__setattr__(self, "level", level)

    @property
    def healthy(self) -> bool:
        """Return whether the report has no findings."""

        return not self.findings

    @property
    def blocking(self) -> bool:
        """Return whether the report contains a critical finding."""

        return self.level.is_blocking

    @property
    def exit_code(self) -> int:
        """Return a process-style exit code for the overall level."""

        return {HealthLevel.OK: 0, HealthLevel.WARNING: 1, HealthLevel.CRITICAL: 2}[self.level]

    @property
    def codes(self) -> tuple[str, ...]:
        """Return the finding codes in report order."""

        return tuple(finding.code for finding in self.findings)

    def has_code(self, code: str) -> bool:
        """Return whether a finding with ``code`` is present."""

        wanted = code.strip().lower()
        return any(finding.code == wanted for finding in self.findings)

    def by_level(self) -> dict[str, int]:
        """Return finding counts keyed by level value."""

        counts = dict.fromkeys(HealthLevel.all_values(), 0)
        for finding in self.findings:
            counts[finding.level.value] += 1
        return counts

    def merge(self, other: HealthReport) -> HealthReport:
        """Return a report combining this assessment with ``other``."""

        return HealthReport(
            level=HealthLevel.OK,
            findings=self.findings + other.findings,
            checked_documents=self.checked_documents + other.checked_documents,
            checked_snapshots=self.checked_snapshots + other.checked_snapshots,
            utilization=max(self.utilization, other.utilization),
        )

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "level": self.level.value,
            "healthy": self.healthy,
            "blocking": self.blocking,
            "exit_code": self.exit_code,
            "checked_documents": self.checked_documents,
            "checked_snapshots": self.checked_snapshots,
            "utilization": self.utilization,
            "counts": self.by_level(),
            "findings": [finding.as_dict() for finding in self.findings],
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> HealthReport:
        """Build a report from a serialized mapping."""

        findings_raw = payload.get("findings") or []
        if not isinstance(findings_raw, (list, tuple)):
            raise ValueError("health findings must be a list")
        findings: list[HealthFinding] = []
        for entry in findings_raw:
            if not isinstance(entry, dict):
                raise ValueError("health finding entries must be objects")
            findings.append(HealthFinding.from_dict(entry))
        return cls(
            level=validate_health_level(str(payload.get("level", HealthLevel.OK.value))),
            findings=tuple(findings),
            checked_documents=int(payload.get("checked_documents", 0)),
            checked_snapshots=int(payload.get("checked_snapshots", 0)),
            utilization=float(payload.get("utilization", 0.0)),
        )


def assess_integrity(report: IntegrityReport) -> list[HealthFinding]:
    """Convert integrity issues into health findings."""

    findings: list[HealthFinding] = []
    for issue in report.issues:
        level = HealthLevel.CRITICAL if issue.is_blocking else HealthLevel.WARNING
        findings.append(
            HealthFinding(
                code=f"integrity_{issue.code}",
                level=level,
                message=f"integrity check reported {issue.code}: {issue.detail}",
                path=issue.path,
            )
        )
    return findings


def assess_quota(
    usage: QuotaUsage,
    *,
    warn_utilization: float = 0.8,
    critical_utilization: float = 1.0,
) -> list[HealthFinding]:
    """Return findings describing quota pressure."""

    if not 0.0 < warn_utilization < critical_utilization:
        raise ValueError("utilization thresholds must satisfy 0 < warn < critical")
    findings: list[HealthFinding] = []
    if usage.over_limit or usage.utilization >= critical_utilization:
        findings.append(
            HealthFinding(
                code="quota_exceeded",
                level=HealthLevel.CRITICAL,
                message=(
                    f"quota exceeded: {usage.used_bytes} bytes used of {usage.max_bytes} allowed"
                ),
            )
        )
    elif usage.utilization >= warn_utilization:
        findings.append(
            HealthFinding(
                code="quota_pressure",
                level=HealthLevel.WARNING,
                message=(
                    f"quota pressure at {usage.utilization:.0%}: "
                    f"{usage.remaining_bytes} bytes remaining"
                ),
            )
        )
    return findings


def assess_snapshots(
    snapshots: Iterable[Snapshot],
    *,
    now_tick: int,
    policy: RetentionPolicy | None = None,
) -> list[HealthFinding]:
    """Return findings describing snapshot freshness and count."""

    tick = ensure_tick(now_tick, "now_tick")
    snapshot_list = sorted(snapshots, key=lambda item: (item.created_tick, item.id))
    findings: list[HealthFinding] = []
    if not snapshot_list:
        findings.append(
            HealthFinding(
                code="snapshots_missing",
                level=HealthLevel.WARNING,
                message="vault has no snapshots; create a baseline snapshot",
            )
        )
        return findings
    latest = snapshot_list[-1]
    age = tick - latest.created_tick
    max_age = 0 if policy is None else policy.max_snapshot_age_ticks
    if max_age > 0 and age > max_age:
        findings.append(
            HealthFinding(
                code="snapshots_stale",
                level=HealthLevel.WARNING,
                message=(
                    f"newest snapshot {latest.id} is {age} ticks old; policy allows {max_age}"
                ),
                path=latest.id,
            )
        )
    if policy is not None and len(snapshot_list) > policy.keep_snapshots * 2:
        findings.append(
            HealthFinding(
                code="snapshots_backlog",
                level=HealthLevel.WARNING,
                message=(
                    f"{len(snapshot_list)} snapshots retained; policy keeps {policy.keep_snapshots}"
                ),
            )
        )
    for snapshot in snapshot_list:
        if snapshot.count == 0:
            findings.append(
                HealthFinding(
                    code="snapshot_empty",
                    level=HealthLevel.WARNING,
                    message=f"snapshot {snapshot.id} captures no documents",
                    path=snapshot.id,
                )
            )
    return findings


def assess_retention(policy: RetentionPolicy) -> list[HealthFinding]:
    """Return findings describing retention policy configuration."""

    findings: list[HealthFinding] = []
    if policy.max_revisions < 2:
        findings.append(
            HealthFinding(
                code="retention_revision_floor",
                level=HealthLevel.WARNING,
                message="max_revisions is 1; revision history cannot be compared",
            )
        )
    if policy.max_snapshot_age_ticks == 0:
        findings.append(
            HealthFinding(
                code="retention_unbounded_snapshots",
                level=HealthLevel.WARNING,
                message="max_snapshot_age_ticks is 0; snapshots never expire by age",
            )
        )
    if policy.max_bytes < 4096:
        findings.append(
            HealthFinding(
                code="retention_small_quota",
                level=HealthLevel.WARNING,
                message=f"max_bytes is only {policy.max_bytes} bytes",
            )
        )
    return findings


def assess_manifest(manifest: VaultManifest, stats: StoreStats) -> list[HealthFinding]:
    """Return findings describing manifest and live-state disagreement."""

    findings: list[HealthFinding] = []
    if manifest.schema != SCHEMA_VERSION:
        findings.append(
            HealthFinding(
                code="manifest_schema",
                level=HealthLevel.CRITICAL,
                message=(f"manifest schema {manifest.schema} does not match {SCHEMA_VERSION}"),
                path="manifest.json",
            )
        )
    if manifest.document_count != stats.document_count:
        findings.append(
            HealthFinding(
                code="manifest_document_mismatch",
                level=HealthLevel.CRITICAL,
                message=(
                    f"manifest records {manifest.document_count} documents but "
                    f"store has {stats.document_count}"
                ),
                path="manifest.json",
            )
        )
    if manifest.revision_count != stats.revision_count:
        findings.append(
            HealthFinding(
                code="manifest_revision_mismatch",
                level=HealthLevel.WARNING,
                message=(
                    f"manifest records {manifest.revision_count} revisions but "
                    f"store has {stats.revision_count}"
                ),
                path="manifest.json",
            )
        )
    if manifest.total_bytes != stats.total_bytes:
        findings.append(
            HealthFinding(
                code="manifest_bytes_mismatch",
                level=HealthLevel.WARNING,
                message=(
                    f"manifest records {manifest.total_bytes} bytes but "
                    f"store has {stats.total_bytes}"
                ),
                path="manifest.json",
            )
        )
    return findings


def assess_health(
    stats: StoreStats,
    *,
    integrity: IntegrityReport | None = None,
    snapshots: Iterable[Snapshot] = (),
    now_tick: int = 0,
    manifest: VaultManifest | None = None,
    policy: RetentionPolicy | None = None,
    warn_utilization: float = 0.8,
    critical_utilization: float = 1.0,
) -> HealthReport:
    """Assess vault health from readily available metadata."""

    snapshot_list = list(snapshots)
    findings: list[HealthFinding] = []
    checked_documents = stats.document_count
    if integrity is not None:
        findings.extend(assess_integrity(integrity))
    findings.extend(
        assess_quota(
            stats.quota,
            warn_utilization=warn_utilization,
            critical_utilization=critical_utilization,
        )
    )
    findings.extend(assess_snapshots(snapshot_list, now_tick=now_tick, policy=policy))
    if policy is not None:
        findings.extend(assess_retention(policy))
    if manifest is not None:
        findings.extend(assess_manifest(manifest, stats))
    return HealthReport(
        level=HealthLevel.OK,
        findings=tuple(findings),
        checked_documents=checked_documents,
        checked_snapshots=len(snapshot_list),
        utilization=stats.quota.utilization,
    )


def assess_store(
    store: Any,
    *,
    now_tick: int = 0,
    verify_objects: bool = True,
    warn_utilization: float = 0.8,
    critical_utilization: float = 1.0,
) -> HealthReport:
    """Assess a :class:`VaultStore` by reading its metadata.

    ``store`` is intentionally typed loosely to avoid importing the storage
    engine at module import time; it must expose ``stats``, ``snapshots``,
    ``manifest``, ``verify``, and a ``retention_policy`` attribute.
    """

    stats = store.stats()
    snapshots = store.snapshots()
    manifest = store.manifest()
    integrity = store.verify() if verify_objects else None
    policy = getattr(store, "retention_policy", None)
    return assess_health(
        stats,
        integrity=integrity,
        snapshots=snapshots,
        now_tick=now_tick,
        manifest=manifest,
        policy=policy,
        warn_utilization=warn_utilization,
        critical_utilization=critical_utilization,
    )


def health_summary(report: HealthReport) -> dict[str, Any]:
    """Return a compact summary suitable for an API meta block."""

    return {
        "level": report.level.value,
        "healthy": report.healthy,
        "blocking": report.blocking,
        "exit_code": report.exit_code,
        "findings": len(report.findings),
        "documents": report.checked_documents,
        "snapshots": report.checked_snapshots,
        "utilization": report.utilization,
    }


def blocking_codes(report: HealthReport) -> tuple[str, ...]:
    """Return the codes of blocking findings only."""

    return tuple(finding.code for finding in report.findings if finding.is_blocking)
