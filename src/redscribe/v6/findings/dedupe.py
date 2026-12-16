"""Finding dedupe and clustering helpers.

The similarity model is deterministic and explainable:
- normalized title token overlap
- category/asset match
- tag overlap
- severity proximity
- evidence fingerprint overlap
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from redscribe.v6.findings.types import Finding

STOP_WORDS: set[str] = {
    "a",
    "an",
    "and",
    "for",
    "in",
    "of",
    "on",
    "or",
    "the",
    "to",
    "via",
    "with",
    "without",
    "missing",
    "improper",
    "insecure",
}


def _normalize_text(value: str) -> str:
    cleaned: list[str] = []
    for char in value.lower():
        cleaned.append(char if char.isalnum() else " ")
    return " ".join("".join(cleaned).split())


def tokenize(value: str) -> tuple[str, ...]:
    """Tokenize text into stable normalized tokens."""
    tokens: list[str] = []
    for token in _normalize_text(value).split():
        if len(token) < 2 or token in STOP_WORDS:
            continue
        tokens.append(token)
    return tuple(tokens)


def _jaccard(left: Sequence[str], right: Sequence[str]) -> float:
    lset = set(left)
    rset = set(right)
    if not lset and not rset:
        return 0.0
    union = lset | rset
    if not union:
        return 0.0
    return len(lset & rset) / len(union)


def _char_ngrams(value: str, size: int = 3) -> tuple[str, ...]:
    normalized = _normalize_text(value).replace(" ", "")
    if len(normalized) < size:
        return (normalized,) if normalized else ()
    return tuple(normalized[index : index + size] for index in range(len(normalized) - size + 1))


def string_similarity(left: str, right: str) -> float:
    """A simple token+ngram similarity for titles/summaries."""
    left_norm = _normalize_text(left)
    right_norm = _normalize_text(right)
    if not left_norm or not right_norm:
        return 0.0
    if left_norm == right_norm:
        return 1.0
    token_score = _jaccard(tokenize(left), tokenize(right))
    ngram_score = _jaccard(_char_ngrams(left_norm), _char_ngrams(right_norm))
    return round((token_score * 0.7) + (ngram_score * 0.3), 4)


def _same_nonempty(left: str, right: str) -> bool:
    left_value = left.strip().lower()
    right_value = right.strip().lower()
    return bool(left_value and right_value and left_value == right_value)


@dataclass(frozen=True, slots=True)
class SimilarityBreakdown:
    """Detailed similarity components."""

    title: float
    summary: float
    asset: float
    category: float
    tags: float
    severity: float
    evidence: float
    total: float

    def as_dict(self) -> dict[str, float]:
        return {
            "title": self.title,
            "summary": self.summary,
            "asset": self.asset,
            "category": self.category,
            "tags": self.tags,
            "severity": self.severity,
            "evidence": self.evidence,
            "total": self.total,
        }


def similarity_breakdown(left: Finding, right: Finding) -> SimilarityBreakdown:
    """Compute similarity components for two findings."""
    title = string_similarity(left.title, right.title)
    summary = string_similarity(left.summary, right.summary)
    asset = 1.0 if _same_nonempty(left.asset, right.asset) else 0.0
    category = 1.0 if _same_nonempty(left.category, right.category) else 0.0
    tags = _jaccard(list(left.tags), list(right.tags))
    sev_distance = abs(left.severity.rank - right.severity.rank)
    severity = {0: 1.0, 1: 0.6, 2: 0.25}.get(sev_distance, 0.0)
    evidence_left = [e.hash_sha256 or e.uri for e in left.evidence]
    evidence_right = [e.hash_sha256 or e.uri for e in right.evidence]
    evidence = _jaccard(evidence_left, evidence_right)

    # Weighted score; title and category/asset matter most.
    total = (
        (title * 0.38)
        + (summary * 0.12)
        + (asset * 0.18)
        + (category * 0.12)
        + (tags * 0.08)
        + (severity * 0.06)
        + (evidence * 0.06)
    )
    # Strong identity key match gets a floor.
    if left.identity_key == right.identity_key:
        total = max(total, 0.92)
    # Hard mismatch guard: completely different asset+category+title should stay low.
    if asset == 0.0 and category == 0.0 and title < 0.2:
        total = min(total, 0.35)
    total = round(max(0.0, min(1.0, total)), 4)
    return SimilarityBreakdown(
        title=round(title, 4),
        summary=round(summary, 4),
        asset=round(asset, 4),
        category=round(category, 4),
        tags=round(tags, 4),
        severity=round(severity, 4),
        evidence=round(evidence, 4),
        total=total,
    )


def similarity_score(left: Finding, right: Finding) -> float:
    """Return overall similarity score (0.0-1.0)."""
    return similarity_breakdown(left, right).total


@dataclass(frozen=True, slots=True)
class MergeSuggestion:
    """Suggested merge between two findings."""

    primary_id: str
    duplicate_id: str
    score: float
    reason: str
    breakdown: SimilarityBreakdown

    def as_dict(self) -> dict[str, object]:
        return {
            "primary_id": self.primary_id,
            "duplicate_id": self.duplicate_id,
            "score": self.score,
            "reason": self.reason,
            "breakdown": self.breakdown.as_dict(),
        }


def _finding_quality(finding: Finding) -> tuple[int, int, int, int, float, str]:
    # Higher is better.
    return (
        1 if finding.state.is_actionable else 0,
        finding.has_evidence.__int__(),
        finding.has_reproduction.__int__(),
        len(finding.remediation_steps),
        finding.score,
        # stable tie-breaker: prefer lexicographically smaller id
        "",
    )


def choose_primary(left: Finding, right: Finding) -> Finding:
    """Choose which finding should survive a merge."""
    left_key = (
        1 if left.state.is_actionable else 0,
        1 if left.has_evidence else 0,
        1 if left.has_reproduction else 0,
        len(left.remediation_steps),
        left.severity.rank,
        round(left.score, 1),
    )
    right_key = (
        1 if right.state.is_actionable else 0,
        1 if right.has_evidence else 0,
        1 if right.has_reproduction else 0,
        len(right.remediation_steps),
        right.severity.rank,
        round(right.score, 1),
    )
    if left_key != right_key:
        return left if left_key > right_key else right
    # older/lexicographically smaller id is primary for determinism
    return left if left.id <= right.id else right


def suggest_merge(
    left: Finding, right: Finding, *, threshold: float = 0.72
) -> MergeSuggestion | None:
    """Return a merge suggestion when similarity is above threshold."""
    if left.id == right.id:
        return None
    breakdown = similarity_breakdown(left, right)
    if breakdown.total < threshold:
        return None
    primary = choose_primary(left, right)
    duplicate = right if primary.id == left.id else left
    reasons: list[str] = []
    if breakdown.title >= 0.8:
        reasons.append("titles are highly similar")
    if breakdown.asset == 1.0:
        reasons.append("same asset")
    if breakdown.category == 1.0:
        reasons.append("same category")
    if breakdown.evidence > 0:
        reasons.append("shared evidence fingerprints")
    if not reasons:
        reasons.append("overall similarity above threshold")
    return MergeSuggestion(
        primary_id=primary.id,
        duplicate_id=duplicate.id,
        score=breakdown.total,
        reason="; ".join(reasons),
        breakdown=breakdown,
    )


@dataclass(frozen=True, slots=True)
class DuplicateCluster:
    """A group of findings considered duplicates."""

    cluster_id: str
    primary_id: str
    finding_ids: tuple[str, ...]
    average_score: float
    edges: tuple[MergeSuggestion, ...]

    @property
    def duplicate_ids(self) -> tuple[str, ...]:
        return tuple(fid for fid in self.finding_ids if fid != self.primary_id)

    def as_dict(self) -> dict[str, object]:
        return {
            "cluster_id": self.cluster_id,
            "primary_id": self.primary_id,
            "finding_ids": list(self.finding_ids),
            "duplicate_ids": list(self.duplicate_ids),
            "average_score": self.average_score,
            "edges": [edge.as_dict() for edge in self.edges],
        }


def cluster_findings(
    findings: Sequence[Finding], *, threshold: float = 0.72
) -> tuple[DuplicateCluster, ...]:
    """Cluster findings using pairwise similarity and union-find."""
    by_id = {finding.id: finding for finding in findings}
    ids = [finding.id for finding in findings]
    parent = {fid: fid for fid in ids}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra == rb:
            return
        if ra < rb:
            parent[rb] = ra
        else:
            parent[ra] = rb

    suggestions: list[MergeSuggestion] = []
    for i, left_id in enumerate(ids):
        for right_id in ids[i + 1 :]:
            suggestion = suggest_merge(by_id[left_id], by_id[right_id], threshold=threshold)
            if suggestion is None:
                continue
            suggestions.append(suggestion)
            union(left_id, right_id)

    groups: dict[str, list[str]] = {}
    for fid in ids:
        root = find(fid)
        groups.setdefault(root, []).append(fid)

    clusters: list[DuplicateCluster] = []
    for index, members in enumerate(
        sorted(groups.values(), key=lambda m: (len(m) * -1, m[0])), start=1
    ):
        if len(members) < 2:
            continue
        member_set = set(members)
        member_findings = [by_id[fid] for fid in members]
        primary = member_findings[0]
        for candidate in member_findings[1:]:
            primary = choose_primary(primary, candidate)
        edges = tuple(
            s for s in suggestions if s.primary_id in member_set and s.duplicate_id in member_set
        )
        avg = 0.0
        if edges:
            avg = round(sum(edge.score for edge in edges) / len(edges), 4)
        clusters.append(
            DuplicateCluster(
                cluster_id=f"dup-{index:03d}",
                primary_id=primary.id,
                finding_ids=tuple(sorted(members)),
                average_score=avg,
                edges=edges,
            )
        )
    return tuple(clusters)


def find_potential_duplicates(
    finding: Finding,
    candidates: Sequence[Finding],
    *,
    threshold: float = 0.72,
    limit: int = 10,
) -> tuple[MergeSuggestion, ...]:
    """Return ranked duplicate suggestions for a finding."""
    suggestions: list[MergeSuggestion] = []
    for candidate in candidates:
        if candidate.id == finding.id:
            continue
        suggestion = suggest_merge(finding, candidate, threshold=threshold)
        if suggestion is not None:
            suggestions.append(suggestion)
    suggestions.sort(key=lambda item: (-item.score, item.duplicate_id, item.primary_id))
    return tuple(suggestions[:limit])


def merge_finding(primary: Finding, duplicate: Finding) -> Finding:
    """Merge duplicate into primary and return updated primary.

    The function does not mutate inputs. It unions evidence, tags, references,
    and related IDs; keeps higher severity/confidence/score; and marks the
    primary as not-a-duplicate while referencing the duplicate.
    """
    merged_tags = tuple(sorted(set(primary.tags) | set(duplicate.tags)))
    merged_assets = tuple(
        sorted(
            set(primary.affected_assets)
            | set(duplicate.affected_assets)
            | ({duplicate.asset} if duplicate.asset else set())
        )
    )
    merged_refs = tuple(sorted(set(primary.references) | set(duplicate.references)))
    merged_related = tuple(
        sorted(
            set(primary.related_finding_ids) | set(duplicate.related_finding_ids) | {duplicate.id}
        )
    )

    evidence_by_key: dict[str, object] = {}
    for item in [*primary.evidence, *duplicate.evidence]:
        key = item.hash_sha256 or f"{item.kind}:{item.uri}"
        evidence_by_key.setdefault(key, item)
    merged_evidence = tuple(evidence_by_key.values())

    repro = primary.reproduction_steps or duplicate.reproduction_steps
    remediation = primary.remediation_steps or duplicate.remediation_steps

    severity = (
        primary.severity if primary.severity.rank >= duplicate.severity.rank else duplicate.severity
    )
    confidence = (
        primary.confidence
        if primary.confidence.rank >= duplicate.confidence.rank
        else duplicate.confidence
    )
    cvss = primary.cvss
    if duplicate.cvss and (cvss is None or duplicate.cvss.score > cvss.score):
        cvss = duplicate.cvss

    summary = primary.summary
    if (
        duplicate.summary
        and duplicate.summary not in primary.summary
        and len(duplicate.summary) > len(primary.summary)
    ):
        summary = duplicate.summary

    from dataclasses import replace

    return replace(
        primary,
        summary=summary,
        severity=severity,
        confidence=confidence,
        cvss=cvss,
        evidence=merged_evidence,  # type: ignore[arg-type]
        reproduction_steps=repro,
        remediation_steps=remediation,
        tags=merged_tags,
        affected_assets=merged_assets,
        references=merged_refs,
        related_finding_ids=merged_related,
        duplicate_of=None,
    )


def index_by_identity(findings: Sequence[Finding]) -> dict[str, list[str]]:
    """Group finding IDs by identity key."""
    grouped: dict[str, list[str]] = {}
    for finding in findings:
        grouped.setdefault(finding.identity_key, []).append(finding.id)
    return grouped


def duplicates_by_identity(findings: Sequence[Finding]) -> tuple[tuple[str, ...], ...]:
    """Return groups where identity key matches exactly."""
    groups: list[tuple[str, ...]] = []
    for ids in index_by_identity(findings).values():
        if len(ids) > 1:
            groups.append(tuple(sorted(ids)))
    return tuple(sorted(groups))
