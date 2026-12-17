"""Repository interfaces and in-memory implementation for findings."""

from __future__ import annotations

import builtins
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Protocol

from redscribe.v6.findings.query import query_findings
from redscribe.v6.findings.types import Finding, FindingDigest, FindingQuery, FindingRevision


class FindingRepository(Protocol):
    """Storage contract for findings."""

    def get(self, finding_id: str) -> Finding | None: ...

    def list(self, query: FindingQuery | None = None) -> builtins.list[Finding]: ...

    def save(self, finding: Finding) -> Finding: ...

    def delete(self, finding_id: str) -> bool: ...

    def list_revisions(self, finding_id: str) -> builtins.list[FindingRevision]: ...

    def add_revision(self, revision: FindingRevision) -> FindingRevision: ...

    def count(self, query: FindingQuery | None = None) -> int: ...

    def exists(self, finding_id: str) -> bool: ...


class InMemoryFindingRepository:
    """Simple in-memory repository.

    Designed for tests and local CLI/API usage. It is not thread-safe.
    """

    def __init__(self, findings: Sequence[Finding] | None = None) -> None:
        self._findings: dict[str, Finding] = {}
        self._revisions: dict[str, builtins.list[FindingRevision]] = {}
        if findings:
            for finding in findings:
                self.save(finding)

    def get(self, finding_id: str) -> Finding | None:
        return self._findings.get(finding_id)

    def list(self, query: FindingQuery | None = None) -> builtins.list[Finding]:
        findings = list(self._findings.values())
        if query is None:
            return sorted(findings, key=lambda item: (item.updated_at, item.id))
        return query_findings(findings, query).items

    def save(self, finding: Finding) -> Finding:
        self._findings[finding.id] = finding
        self._revisions.setdefault(finding.id, [])
        return finding

    def delete(self, finding_id: str) -> bool:
        existed = finding_id in self._findings
        self._findings.pop(finding_id, None)
        self._revisions.pop(finding_id, None)
        return existed

    def list_revisions(self, finding_id: str) -> builtins.list[FindingRevision]:
        revisions = list(self._revisions.get(finding_id, []))
        return sorted(revisions, key=lambda rev: rev.revision)

    def add_revision(self, revision: FindingRevision) -> FindingRevision:
        revisions = self._revisions.setdefault(revision.finding_id, [])
        if any(existing.revision_id == revision.revision_id for existing in revisions):
            # idempotent: return stored revision
            for existing in revisions:
                if existing.revision_id == revision.revision_id:
                    return existing
        revisions.append(revision)
        revisions.sort(key=lambda rev: rev.revision)
        return revision

    def count(self, query: FindingQuery | None = None) -> int:
        if query is None:
            return len(self._findings)
        return query_findings(list(self._findings.values()), query).total

    def exists(self, finding_id: str) -> bool:
        return finding_id in self._findings

    def upsert_many(self, findings: Sequence[Finding]) -> builtins.list[Finding]:
        stored: builtins.list[Finding] = []
        for finding in findings:
            stored.append(self.save(finding))
        return stored

    def list_digests(self, query: FindingQuery | None = None) -> builtins.list[FindingDigest]:
        return [finding.to_digest() for finding in self.list(query)]

    def replace(self, finding_id: str, finding: Finding) -> Finding:
        if finding_id != finding.id and finding_id in self._findings:
            # move id
            old_revisions = self._revisions.pop(finding_id, [])
            self._findings.pop(finding_id, None)
            migrated: builtins.list[FindingRevision] = []
            for rev in old_revisions:
                migrated.append(replace(rev, finding_id=finding.id))
            self._revisions[finding.id] = migrated
        return self.save(finding)

    def snapshot(self) -> dict[str, object]:
        """Return a serializable snapshot (for tests/debugging)."""
        return {
            "findings": [finding.as_dict() for finding in self.list()],
            "revisions": {
                finding_id: [rev.as_dict() for rev in revs]
                for finding_id, revs in sorted(self._revisions.items())
            },
        }

    @classmethod
    def from_snapshot(cls, snapshot: Mapping[str, object]) -> InMemoryFindingRepository:
        repo = cls()
        findings = snapshot.get("findings", [])
        if isinstance(findings, list):
            for item in findings:
                if isinstance(item, dict):
                    repo.save(Finding.from_dict(item))
        revisions = snapshot.get("revisions", {})
        if isinstance(revisions, dict):
            for _finding_id, items in revisions.items():
                if not isinstance(items, list):
                    continue
                for item in items:
                    if isinstance(item, dict):
                        repo.add_revision(FindingRevision.from_dict(item))
        return repo


class RepositoryError(RuntimeError):
    """Repository-level error."""


class NotFoundError(RepositoryError):
    """Raised when a finding is missing."""

    def __init__(self, finding_id: str) -> None:
        self.finding_id = finding_id
        super().__init__(f"finding not found: {finding_id}")


class DuplicateIdError(RepositoryError):
    """Raised when creating a finding with an existing id."""

    def __init__(self, finding_id: str) -> None:
        self.finding_id = finding_id
        super().__init__(f"finding already exists: {finding_id}")


def ensure_found(repo: FindingRepository, finding_id: str) -> Finding:
    finding = repo.get(finding_id)
    if finding is None:
        raise NotFoundError(finding_id)
    return finding
