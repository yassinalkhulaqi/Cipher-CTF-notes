"""Query, filter, and sort helpers for findings."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from redscribe.v6.findings.types import Finding, FindingQuery


@dataclass(frozen=True, slots=True)
class QueryResult:
    """Paginated query result."""

    items: list[Finding]
    total: int
    limit: int | None
    offset: int
    sort_by: str
    descending: bool

    @property
    def count(self) -> int:
        return len(self.items)

    @property
    def has_more(self) -> bool:
        if self.limit is None:
            return False
        return self.offset + self.count < self.total

    def as_dict(self) -> dict[str, object]:
        return {
            "items": [item.as_dict() for item in self.items],
            "total": self.total,
            "count": self.count,
            "limit": self.limit,
            "offset": self.offset,
            "sort_by": self.sort_by,
            "descending": self.descending,
            "has_more": self.has_more,
        }


def filter_findings(findings: Iterable[Finding], query: FindingQuery) -> list[Finding]:
    """Filter findings by query."""
    return [finding for finding in findings if query.matches(finding)]


def _sort_key(finding: Finding, sort_by: str) -> tuple[object, ...]:
    if sort_by == "updated_at":
        return (finding.updated_at, finding.id)
    if sort_by == "created_at":
        return (finding.created_at, finding.id)
    if sort_by == "severity":
        return (finding.severity.rank, finding.score, finding.updated_at, finding.id)
    if sort_by == "score":
        return (finding.score, finding.severity.rank, finding.updated_at, finding.id)
    if sort_by == "title":
        return (finding.title.lower(), finding.id)
    if sort_by == "state":
        return (finding.state.value, finding.severity.rank * -1, finding.updated_at, finding.id)
    if sort_by == "owner":
        return (finding.owner.lower(), finding.updated_at, finding.id)
    if sort_by == "asset":
        return (finding.asset.lower(), finding.updated_at, finding.id)
    # defensive fallback (should be prevented by FindingQuery validation)
    return (finding.updated_at, finding.id)


def sort_findings(
    findings: Sequence[Finding], *, sort_by: str = "updated_at", descending: bool = True
) -> list[Finding]:
    """Sort findings deterministically."""
    return sorted(findings, key=lambda item: _sort_key(item, sort_by), reverse=descending)


def paginate_findings(
    findings: Sequence[Finding], *, limit: int | None = None, offset: int = 0
) -> list[Finding]:
    """Slice findings by offset/limit."""
    if offset < 0:
        raise ValueError("offset must be non-negative")
    if limit is not None and limit <= 0:
        raise ValueError("limit must be positive")
    start = offset
    end = None if limit is None else offset + limit
    return list(findings[start:end])


def query_findings(findings: Sequence[Finding], query: FindingQuery) -> QueryResult:
    """Apply filter, sort, and pagination."""
    filtered = filter_findings(findings, query)
    ordered = sort_findings(filtered, sort_by=query.sort_by, descending=query.descending)
    items = paginate_findings(ordered, limit=query.limit, offset=query.offset)
    return QueryResult(
        items=items,
        total=len(ordered),
        limit=query.limit,
        offset=query.offset,
        sort_by=query.sort_by,
        descending=query.descending,
    )


def group_by_severity(findings: Iterable[Finding]) -> dict[str, list[Finding]]:
    """Group findings by severity value."""
    grouped: dict[str, list[Finding]] = {}
    for finding in findings:
        grouped.setdefault(finding.severity.value, []).append(finding)
    return grouped


def group_by_state(findings: Iterable[Finding]) -> dict[str, list[Finding]]:
    """Group findings by state value."""
    grouped: dict[str, list[Finding]] = {}
    for finding in findings:
        grouped.setdefault(finding.state.value, []).append(finding)
    return grouped


def search_suggestions(findings: Sequence[Finding], *, limit: int = 10) -> dict[str, list[str]]:
    """Build simple query suggestions from data."""
    owners = sorted({f.owner for f in findings if f.owner})
    assets = sorted({f.asset for f in findings if f.asset})
    categories = sorted({f.category for f in findings if f.category})
    tags = sorted({tag for finding in findings for tag in finding.tags})
    return {
        "owners": owners[:limit],
        "assets": assets[:limit],
        "categories": categories[:limit],
        "tags": tags[:limit],
    }
