"""Integrity scanning and quarantine repair for vault objects.

The scanner walks a list of expected object targets and compares the on-disk
size and content digest with the metadata recorded in the manifest.  Findings
are reported as :class:`IntegrityIssue` values and are never fixed implicitly.
A caller that wants repair must first inspect the plan and then explicitly ask
the scanner to quarantine damaged files.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .checksum import ChecksumError, digest_file, verify_file
from .types import (
    ChecksumAlgorithm,
    IntegrityIssue,
    IntegrityReport,
    SnapshotEntry,
    normalize_path,
)


class IntegrityError(RuntimeError):
    """Raised when an integrity operation cannot be completed safely."""


@dataclass(frozen=True, slots=True)
class ScanTarget:
    """An expected file with its recorded size, checksum, and algorithm."""

    path: str
    checksum: str
    size: int
    algorithm: ChecksumAlgorithm = ChecksumAlgorithm.SHA256

    def __post_init__(self) -> None:
        path = normalize_path(self.path)
        checksum = self.checksum.strip().lower()
        if not checksum:
            raise ValueError("scan target checksum must not be empty")
        if self.size < 0:
            raise ValueError("scan target size must be non-negative")
        object.__setattr__(self, "path", path)
        object.__setattr__(self, "checksum", checksum)

    @classmethod
    def from_entry(cls, entry: SnapshotEntry) -> ScanTarget:
        """Build a scan target from a snapshot entry."""

        return cls(path=entry.path, checksum=entry.checksum, size=entry.size)

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "path": self.path,
            "checksum": self.checksum,
            "size": self.size,
            "algorithm": self.algorithm.value,
        }


def deduplicate_targets(targets: list[ScanTarget] | tuple[ScanTarget, ...]) -> list[ScanTarget]:
    """Return targets sorted by path with later duplicates replacing earlier ones."""

    by_path: dict[str, ScanTarget] = {}
    for target in targets:
        by_path[target.path] = target
    return [by_path[path] for path in sorted(by_path)]


class IntegrityScanner:
    """Compare expected object metadata against a real directory tree."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def _resolve(self, path: str) -> Path:
        normalized = normalize_path(path)
        candidate = (self.root / normalized).resolve()
        root = self.root.resolve()
        if candidate == root:
            raise IntegrityError(f"target resolves to the vault root: {path}")
        if not candidate.is_relative_to(root):
            raise IntegrityError(f"target escapes the vault root: {path}")
        return candidate

    def scan(self, targets: list[ScanTarget] | tuple[ScanTarget, ...]) -> IntegrityReport:
        """Scan every target and return an aggregate report."""

        issues: list[IntegrityIssue] = []
        checked = 0
        for target in deduplicate_targets(targets):
            checked += 1
            try:
                file_path = self._resolve(target.path)
            except IntegrityError as exc:
                issues.append(
                    IntegrityIssue(
                        code="unsafe_path",
                        path=target.path,
                        detail=str(exc),
                        severity="critical",
                    )
                )
                continue
            if not file_path.exists():
                issues.append(
                    IntegrityIssue(
                        code="missing",
                        path=target.path,
                        detail="file missing from vault",
                        severity="error",
                    )
                )
                continue
            if not file_path.is_file():
                issues.append(
                    IntegrityIssue(
                        code="not_file",
                        path=target.path,
                        detail="expected a regular file",
                        severity="error",
                    )
                )
                continue
            actual_size = file_path.stat().st_size
            if actual_size != target.size:
                issues.append(
                    IntegrityIssue(
                        code="size_mismatch",
                        path=target.path,
                        detail=f"expected {target.size} bytes, got {actual_size}",
                        severity="error",
                    )
                )
            try:
                matches = verify_file(
                    file_path,
                    target.checksum,
                    algorithm=target.algorithm,
                )
            except (OSError, ChecksumError) as exc:
                issues.append(
                    IntegrityIssue(
                        code="read_error",
                        path=target.path,
                        detail=str(exc),
                        severity="critical",
                    )
                )
                continue
            if not matches:
                try:
                    actual_checksum = digest_file(file_path, algorithm=target.algorithm)
                except OSError as exc:
                    issues.append(
                        IntegrityIssue(
                            code="read_error",
                            path=target.path,
                            detail=str(exc),
                            severity="critical",
                        )
                    )
                    continue
                issues.append(
                    IntegrityIssue(
                        code="checksum_mismatch",
                        path=target.path,
                        detail=f"expected {target.checksum}, got {actual_checksum}",
                        severity="critical",
                    )
                )
        return IntegrityReport(
            checked=checked,
            issues=tuple(issues),
            healthy=False,
            repaired=(),
        )

    def scan_paths(
        self,
        targets: dict[str, tuple[str, int]],
        algorithm: ChecksumAlgorithm = ChecksumAlgorithm.SHA256,
    ) -> IntegrityReport:
        """Scan a mapping of path to ``(checksum, size)`` pairs."""

        materialized = [
            ScanTarget(path=path, checksum=checksum, size=size, algorithm=algorithm)
            for path, (checksum, size) in targets.items()
        ]
        return self.scan(materialized)

    def verify_target(self, target: ScanTarget) -> IntegrityReport:
        """Scan a single target."""

        return self.scan([target])

    def missing(self, targets: list[ScanTarget] | tuple[ScanTarget, ...]) -> list[str]:
        """Return the paths of missing targets."""

        result: list[str] = []
        for target in deduplicate_targets(targets):
            try:
                path = self._resolve(target.path)
            except IntegrityError:
                result.append(target.path)
                continue
            if not path.exists():
                result.append(target.path)
        return sorted(result)

    def orphans(
        self,
        targets: list[ScanTarget] | tuple[ScanTarget, ...],
        base: str = "objects",
    ) -> list[str]:
        """Return object files under ``base`` that no target references."""

        known = {target.path for target in targets}
        base_path = self.root / normalize_path(base)
        if not base_path.exists() or not base_path.is_dir():
            return []
        found: list[str] = []
        for path in sorted(base_path.rglob("*")):
            if path.is_symlink() or not path.is_file():
                continue
            rel = path.relative_to(self.root).as_posix()
            if rel not in known:
                found.append(rel)
        return found

    def damaged(self, targets: list[ScanTarget] | tuple[ScanTarget, ...]) -> list[IntegrityIssue]:
        """Return only issues that indicate damaged or unreadable content."""

        report = self.scan(targets)
        codes = {"checksum_mismatch", "size_mismatch", "read_error", "not_file"}
        return [issue for issue in report.issues if issue.code in codes]

    def corrupt(self, targets: list[ScanTarget] | tuple[ScanTarget, ...]) -> list[IntegrityIssue]:
        """Alias for :meth:`damaged` kept for callers that use the older name."""

        return self.damaged(targets)

    def repair_plan(
        self, targets: list[ScanTarget] | tuple[ScanTarget, ...]
    ) -> list[dict[str, str]]:
        """Return a proposed action for every issue without changing state."""

        report = self.scan(targets)
        plan: list[dict[str, str]] = []
        for issue in report.issues:
            if issue.code == "missing":
                plan.append({"action": "restore", "path": issue.path, "reason": issue.detail})
            elif issue.code in {"checksum_mismatch", "size_mismatch", "read_error", "not_file"}:
                plan.append({"action": "quarantine", "path": issue.path, "reason": issue.detail})
            elif issue.code == "unsafe_path":
                plan.append({"action": "reject", "path": issue.path, "reason": issue.detail})
            else:
                plan.append({"action": "inspect", "path": issue.path, "reason": issue.detail})
        return plan

    def _quarantine_destination(self, quarantine_dir: Path, relative: str) -> Path:
        candidate = quarantine_dir / relative
        if not candidate.exists():
            return candidate
        index = 1
        while True:
            suffix = f".{index}"
            alternative = candidate.with_name(candidate.name + suffix)
            if not alternative.exists():
                return alternative
            index += 1

    def repair(
        self,
        targets: list[ScanTarget] | tuple[ScanTarget, ...],
        *,
        quarantine_dir: str = "quarantine",
    ) -> IntegrityReport:
        """Quarantine damaged files and return the remaining issues.

        Missing files and unsafe paths are left untouched because the scanner
        has no authoritative copy to restore them from.  The caller can obtain
        those bytes from a snapshot and call the store's restore operation.
        """

        report = self.scan(targets)
        repaired: list[str] = []
        remaining: list[IntegrityIssue] = []
        quarantine_root = self.root / normalize_path(quarantine_dir)
        for issue in report.issues:
            if issue.code in {"checksum_mismatch", "size_mismatch", "read_error", "not_file"}:
                try:
                    source = self._resolve(issue.path)
                except IntegrityError:
                    remaining.append(issue)
                    continue
                if source.exists() and source.is_file():
                    destination = self._quarantine_destination(quarantine_root, issue.path)
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    source.replace(destination)
                    repaired.append(issue.path)
                    continue
            remaining.append(issue)
        return IntegrityReport(
            checked=report.checked,
            issues=tuple(remaining),
            healthy=False,
            repaired=tuple(sorted(repaired)),
        )

    def quarantine(
        self,
        path: str,
        *,
        quarantine_dir: str = "quarantine",
    ) -> Path:
        """Move a single file into quarantine and return its new path."""

        source = self._resolve(path)
        if not source.exists():
            raise IntegrityError(f"cannot quarantine missing file: {path}")
        destination = self._quarantine_destination(
            self.root / normalize_path(quarantine_dir),
            normalize_path(path),
        )
        destination.parent.mkdir(parents=True, exist_ok=True)
        source.replace(destination)
        return destination

    def count_healthy(self, targets: list[ScanTarget] | tuple[ScanTarget, ...]) -> int:
        """Return the number of targets that pass all checks."""

        report = self.scan(targets)
        return report.checked - len({issue.path for issue in report.issues})

    def issue_paths(self, targets: list[ScanTarget] | tuple[ScanTarget, ...]) -> list[str]:
        """Return the sorted paths that produced at least one issue."""

        report = self.scan(targets)
        return sorted({issue.path for issue in report.issues})


def report_from_issues(
    checked: int,
    issues: list[IntegrityIssue] | tuple[IntegrityIssue, ...],
    repaired: list[str] | tuple[str, ...] = (),
) -> IntegrityReport:
    """Build an integrity report from precomputed issues."""

    return IntegrityReport(
        checked=checked,
        issues=tuple(issues),
        healthy=False,
        repaired=tuple(repaired),
    )


def merge_reports(left: IntegrityReport, right: IntegrityReport) -> IntegrityReport:
    """Combine two integrity reports into one."""

    return left.merge(right)
