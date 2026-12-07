"""Tests for deterministic dedupe, clustering, and merge helpers."""

from __future__ import annotations

import pytest

from redscribe.v6.findings.dedupe import (
    STOP_WORDS,
    DuplicateCluster,
    MergeSuggestion,
    SimilarityBreakdown,
    choose_primary,
    cluster_findings,
    duplicates_by_identity,
    find_potential_duplicates,
    index_by_identity,
    merge_finding,
    similarity_breakdown,
    similarity_score,
    string_similarity,
    suggest_merge,
    tokenize,
)
from redscribe.v6.findings.types import (
    Confidence,
    CvssScore,
    EvidenceLink,
    Finding,
    RemediationStep,
    ReproductionStep,
    Severity,
)


def finding(
    finding_id: str,
    *,
    title: str = "SQL injection in login form",
    summary: str = "User input is concatenated into a database query.",
    asset: str = "app.example.com",
    category: str = "sqli",
    tags: tuple[str, ...] = ("web", "sqli"),
    severity: str = "high",
    state: str = "open",
    owner: str = "",
    score: float | None = None,
    evidence: tuple[EvidenceLink, ...] = (),
    reproduction: bool = False,
    remediation: int = 0,
    affected_assets: tuple[str, ...] = (),
    references: tuple[str, ...] = (),
    related: tuple[str, ...] = (),
) -> Finding:
    cvss = None
    if score is not None:
        cvss = CvssScore(
            score=score,
            severity=Severity.HIGH,
            vector="CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:H/VI:H/VA:H/SC:N/SI:N/SA:N",
        )
    steps = tuple(
        RemediationStep(id=f"s{index}", description="step") for index in range(remediation)
    )
    repro = (ReproductionStep(order=1, instruction="Send payload"),) if reproduction else ()
    return Finding(
        id=finding_id,
        title=title,
        summary=summary,
        asset=asset,
        category=category,
        tags=tags,
        severity=severity,
        state=state,
        owner=owner,
        cvss=cvss,
        evidence=evidence,
        reproduction_steps=repro,
        remediation_steps=steps,
        affected_assets=affected_assets,
        references=references,
        related_finding_ids=related,
    )


class TestTokenize:
    def test_lowercases_and_splits(self) -> None:
        assert tokenize("SQL Injection") == ("sql", "injection")

    def test_removes_stop_words(self) -> None:
        assert tokenize("SQL injection in the login form") == ("sql", "injection", "login", "form")

    def test_removes_short_tokens(self) -> None:
        assert tokenize("a b cc ddd") == ("cc", "ddd")

    def test_punctuation_normalized(self) -> None:
        assert tokenize("cross-site: scripting!") == ("cross", "site", "scripting")

    def test_empty(self) -> None:
        assert tokenize("   ") == ()

    def test_stop_words_are_lowercase(self) -> None:
        assert all(word == word.lower() for word in STOP_WORDS)


class TestStringSimilarity:
    def test_identical(self) -> None:
        assert string_similarity("SQL injection", "SQL injection") == 1.0

    def test_case_and_space_insensitive(self) -> None:
        assert string_similarity("SQL Injection", "sql   injection") == 1.0

    def test_empty(self) -> None:
        assert string_similarity("", "anything") == 0.0
        assert string_similarity("anything", "") == 0.0

    def test_similar(self) -> None:
        score = string_similarity("SQL injection in login", "SQL injection in sign-in")
        assert 0.3 < score < 1.0

    def test_dissimilar(self) -> None:
        score = string_similarity("SQL injection", "Open redirect")
        assert score < 0.3

    def test_symmetric(self) -> None:
        left = "Stored cross-site scripting"
        right = "Reflected cross-site scripting"
        assert string_similarity(left, right) == string_similarity(right, left)

    @pytest.mark.parametrize(
        ("left", "right"),
        [("abc", "xyz"), ("sql injection", "sqli"), ("", ""), ("a", "ab")],
    )
    def test_in_range(self, left: str, right: str) -> None:
        assert 0.0 <= string_similarity(left, right) <= 1.0


class TestSimilarityBreakdown:
    def test_identical_findings(self) -> None:
        left = finding("a")
        right = finding("b")
        breakdown = similarity_breakdown(left, right)
        assert breakdown.title == 1.0
        assert breakdown.summary == 1.0
        assert breakdown.asset == 1.0
        assert breakdown.category == 1.0
        assert breakdown.tags == 1.0
        assert breakdown.severity == 1.0
        assert breakdown.total >= 0.92

    def test_identity_key_floor(self) -> None:
        left = finding("a", summary="short", severity="low")
        right = finding("b", summary="a much longer summary here", severity="info")
        breakdown = similarity_breakdown(left, right)
        assert breakdown.total >= 0.92

    def test_hard_mismatch_guard(self) -> None:
        left = finding("a", title="Alpha", asset="one", category="cat-one")
        right = finding("b", title="Zulu", asset="two", category="cat-two")
        breakdown = similarity_breakdown(left, right)
        assert breakdown.total <= 0.35

    def test_tag_overlap(self) -> None:
        left = finding("a", tags=("web", "sqli"))
        right = finding("b", tags=("web",))
        assert similarity_breakdown(left, right).tags == pytest.approx(0.5)

    def test_severity_distance(self) -> None:
        left = finding("a", severity="high")
        right = finding("b", severity="critical")
        assert similarity_breakdown(left, right).severity == 0.6

    def test_severity_far(self) -> None:
        left = finding("a", severity="info")
        right = finding("b", severity="critical")
        assert similarity_breakdown(left, right).severity == 0.0

    def test_evidence_overlap(self) -> None:
        shared = EvidenceLink(id="e1", kind="log", uri="file://a", hash_sha256="a" * 64)
        extra = EvidenceLink(id="e2", kind="log", uri="file://b", hash_sha256="b" * 64)
        left = finding("a", evidence=(shared,))
        right = finding("b", evidence=(shared, extra))
        assert similarity_breakdown(left, right).evidence == pytest.approx(0.5)

    def test_evidence_uses_uri_without_hash(self) -> None:
        left_ev = EvidenceLink(id="e1", kind="log", uri="file://same")
        right_ev = EvidenceLink(id="e2", kind="log", uri="file://same")
        left = finding("a", evidence=(left_ev,))
        right = finding("b", evidence=(right_ev,))
        assert similarity_breakdown(left, right).evidence == 1.0

    def test_total_is_max_of_components_and_identity(self) -> None:
        left = finding("a")
        right = finding("b")
        breakdown = similarity_breakdown(left, right)
        assert breakdown.total >= 0.9
        assert breakdown.total <= 1.0

    def test_as_dict(self) -> None:
        data = similarity_breakdown(finding("a"), finding("b")).as_dict()
        assert set(data) == {
            "title",
            "summary",
            "asset",
            "category",
            "tags",
            "severity",
            "evidence",
            "total",
        }

    def test_score_matches_breakdown(self) -> None:
        left = finding("a")
        right = finding("b", tags=("web",))
        assert similarity_score(left, right) == similarity_breakdown(left, right).total


class TestChoosePrimary:
    def test_actionable_wins(self) -> None:
        draft = finding("a", state="draft")
        opened = finding("b", state="open")
        assert choose_primary(draft, opened).id == "b"

    def test_evidence_wins(self) -> None:
        evidence = EvidenceLink(id="e", kind="log", uri="file://x")
        plain = finding("a", owner="x")
        rich = finding("b", owner="x", evidence=(evidence,))
        assert choose_primary(plain, rich).id == "b"

    def test_reproduction_wins(self) -> None:
        plain = finding("a")
        repro = finding("b", reproduction=True)
        assert choose_primary(plain, repro).id == "b"

    def test_more_remediation_wins(self) -> None:
        few = finding("a", remediation=1)
        many = finding("b", remediation=3)
        assert choose_primary(few, many).id == "b"

    def test_severity_wins(self) -> None:
        low = finding("a", severity="low")
        high = finding("b", severity="critical")
        assert choose_primary(low, high).id == "b"

    def test_score_wins(self) -> None:
        low = finding("a", severity="high", score=5.0)
        high = finding("b", severity="high", score=9.0)
        assert choose_primary(low, high).id == "b"

    def test_tie_breaks_on_id(self) -> None:
        first = finding("a")
        second = finding("b")
        assert choose_primary(first, second).id == "a"
        assert choose_primary(second, first).id == "a"


class TestSuggestMerge:
    def test_same_id_returns_none(self) -> None:
        item = finding("a")
        assert suggest_merge(item, item) is None

    def test_similar_findings(self) -> None:
        suggestion = suggest_merge(finding("a"), finding("b"))
        assert suggestion is not None
        assert suggestion.primary_id in {"a", "b"}
        assert suggestion.duplicate_id != suggestion.primary_id
        assert suggestion.score >= 0.72

    def test_below_threshold(self) -> None:
        left = finding("a", title="Alpha", asset="one", category="c1")
        right = finding("b", title="Zulu", asset="two", category="c2")
        assert suggest_merge(left, right, threshold=0.9) is None

    def test_threshold_boundary(self) -> None:
        left = finding("a")
        right = finding("b")
        breakdown = similarity_breakdown(left, right)
        assert suggest_merge(left, right, threshold=breakdown.total) is not None
        assert suggest_merge(left, right, threshold=breakdown.total + 0.001) is None

    def test_reasons_include_fields(self) -> None:
        suggestion = suggest_merge(finding("a"), finding("b"))
        assert suggestion is not None
        assert "same asset" in suggestion.reason
        assert "same category" in suggestion.reason
        assert "titles are highly similar" in suggestion.reason

    def test_shared_evidence_reason(self) -> None:
        evidence = EvidenceLink(id="e", kind="log", uri="file://x")
        suggestion = suggest_merge(
            finding("a", evidence=(evidence,)),
            finding("b", evidence=(evidence,)),
        )
        assert suggestion is not None
        assert "shared evidence" in suggestion.reason

    def test_fallback_reason(self) -> None:
        left = finding("a", title="Alpha beta gamma", tags=(), severity="high")
        right = finding("b", title="Alpha beta delta", tags=(), severity="high")
        right = Finding.from_dict({**right.as_dict(), "asset": "", "category": ""})
        suggestion = suggest_merge(left, right, threshold=0.1)
        assert suggestion is not None
        assert suggestion.reason

    def test_as_dict(self) -> None:
        suggestion = suggest_merge(finding("a"), finding("b"))
        assert suggestion is not None
        data = suggestion.as_dict()
        assert data["primary_id"] == suggestion.primary_id
        assert data["duplicate_id"] == suggestion.duplicate_id
        assert isinstance(data["breakdown"], dict)

    def test_breakdown_instance(self) -> None:
        suggestion = suggest_merge(finding("a"), finding("b"))
        assert suggestion is not None
        assert isinstance(suggestion.breakdown, SimilarityBreakdown)


class TestClusterFindings:
    def test_empty(self) -> None:
        assert cluster_findings(()) == ()

    def test_single_not_clustered(self) -> None:
        assert cluster_findings((finding("a"),)) == ()

    def test_two_similar(self) -> None:
        clusters = cluster_findings((finding("a"), finding("b")))
        assert len(clusters) == 1
        cluster = clusters[0]
        assert cluster.cluster_id == "dup-001"
        assert set(cluster.finding_ids) == {"a", "b"}
        assert cluster.primary_id in {"a", "b"}
        assert len(cluster.duplicate_ids) == 1

    def test_transitive_union(self) -> None:
        clusters = cluster_findings((finding("a"), finding("b"), finding("c")))
        assert len(clusters) == 1
        assert set(clusters[0].finding_ids) == {"a", "b", "c"}

    def test_separate_clusters(self) -> None:
        left = (finding("a"), finding("b"))
        right = (
            finding("c", title="Open redirect", asset="other", category="redirect"),
            finding("d", title="Open redirect", asset="other", category="redirect"),
        )
        clusters = cluster_findings((*left, *right))
        assert len(clusters) == 2
        assert {cluster.cluster_id for cluster in clusters} == {"dup-001", "dup-002"}

    def test_singletons_excluded(self) -> None:
        clusters = cluster_findings(
            (
                finding("a"),
                finding("b"),
                finding("c", title="Open redirect", asset="other", category="redirect"),
            )
        )
        assert len(clusters) == 1
        assert set(clusters[0].finding_ids) == {"a", "b"}

    def test_average_score(self) -> None:
        clusters = cluster_findings((finding("a"), finding("b")))
        assert 0.0 < clusters[0].average_score <= 1.0

    def test_edges_belong_to_cluster(self) -> None:
        clusters = cluster_findings((finding("a"), finding("b")))
        members = set(clusters[0].finding_ids)
        for edge in clusters[0].edges:
            assert edge.primary_id in members
            assert edge.duplicate_id in members

    def test_deterministic(self) -> None:
        items = (finding("b"), finding("a"), finding("c"))
        first = cluster_findings(items)
        second = cluster_findings(tuple(reversed(items)))
        assert [cluster.finding_ids for cluster in first] == [
            cluster.finding_ids for cluster in second
        ]

    def test_threshold(self) -> None:
        left = finding("a", title="Alpha", asset="one", category="c1")
        right = finding("b", title="Beta", asset="one", category="c1")
        assert cluster_findings((left, right), threshold=0.99) == ()

    def test_cluster_as_dict(self) -> None:
        clusters = cluster_findings((finding("a"), finding("b")))
        data = clusters[0].as_dict()
        assert data["cluster_id"] == "dup-001"
        assert isinstance(data["edges"], list)
        assert isinstance(data["finding_ids"], list)


class TestFindPotentialDuplicates:
    def test_excludes_self(self) -> None:
        target = finding("a")
        suggestions = find_potential_duplicates(target, (target,))
        assert suggestions == ()

    def test_returns_suggestions(self) -> None:
        target = finding("a")
        suggestions = find_potential_duplicates(target, (target, finding("b")))
        assert len(suggestions) == 1
        assert isinstance(suggestions[0], MergeSuggestion)

    def test_sorted_by_score(self) -> None:
        target = finding("a")
        near = finding("b")
        far = finding("c", title="Something else", asset="other", category="other")
        suggestions = find_potential_duplicates(target, (target, far, near))
        scores = [item.score for item in suggestions]
        assert scores == sorted(scores, reverse=True)

    def test_limit(self) -> None:
        target = finding("a")
        candidates = (target, finding("b"), finding("c"), finding("d"))
        assert len(find_potential_duplicates(target, candidates, limit=2)) == 2

    def test_threshold(self) -> None:
        target = finding("a")
        other = finding("b", title="Alpha", asset="other", category="other")
        assert find_potential_duplicates(target, (target, other), threshold=0.99) == ()


class TestMergeFinding:
    def test_unions_tags(self) -> None:
        primary = finding("a", tags=("web",))
        duplicate = finding("b", tags=("api",))
        merged = merge_finding(primary, duplicate)
        assert merged.tags == ("api", "web")

    def test_unions_assets(self) -> None:
        primary = finding("a", affected_assets=("x",))
        duplicate = finding("b", affected_assets=("y",))
        merged = merge_finding(primary, duplicate)
        assert set(merged.affected_assets) >= {"x", "y", "app.example.com"}

    def test_unions_references(self) -> None:
        primary = finding("a", references=("https://one",))
        duplicate = finding("b", references=("https://two",))
        merged = merge_finding(primary, duplicate)
        assert merged.references == ("https://one", "https://two")

    def test_related_ids_include_duplicate(self) -> None:
        merged = merge_finding(finding("a", related=("z",)), finding("b"))
        assert "b" in merged.related_finding_ids
        assert "z" in merged.related_finding_ids

    def test_evidence_deduped(self) -> None:
        shared = EvidenceLink(id="e1", kind="log", uri="file://a", hash_sha256="a" * 64)
        primary = finding("a", evidence=(shared,))
        duplicate = finding("b", evidence=(shared,))
        merged = merge_finding(primary, duplicate)
        assert len(merged.evidence) == 1

    def test_evidence_by_uri(self) -> None:
        first = EvidenceLink(id="e1", kind="log", uri="file://a")
        second = EvidenceLink(id="e2", kind="log", uri="file://a")
        merged = merge_finding(finding("a", evidence=(first,)), finding("b", evidence=(second,)))
        assert len(merged.evidence) == 1

    def test_higher_severity(self) -> None:
        merged = merge_finding(finding("a", severity="low"), finding("b", severity="critical"))
        assert merged.severity is Severity.CRITICAL

    def test_higher_confidence(self) -> None:
        primary = finding("a")
        primary = Finding.from_dict({**primary.as_dict(), "confidence": "low"})
        duplicate = Finding.from_dict({**finding("b").as_dict(), "confidence": "confirmed"})
        assert merge_finding(primary, duplicate).confidence is Confidence.CONFIRMED

    def test_higher_cvss(self) -> None:
        merged = merge_finding(
            finding("a", score=4.0),
            finding("b", score=9.0),
        )
        assert merged.cvss is not None
        assert merged.cvss.score == 9.0

    def test_longer_summary_replaces(self) -> None:
        primary = finding("a", summary="short")
        duplicate = finding("b", summary="a much longer and more detailed summary")
        merged = merge_finding(primary, duplicate)
        assert merged.summary == duplicate.summary

    def test_summary_substring_preserved(self) -> None:
        primary = finding("a", summary="short")
        duplicate = finding("b", summary="short")
        merged = merge_finding(primary, duplicate)
        assert merged.summary == "short"

    def test_reproduction_fallback(self) -> None:
        merged = merge_finding(finding("a"), finding("b", reproduction=True))
        assert len(merged.reproduction_steps) == 1

    def test_remediation_fallback(self) -> None:
        merged = merge_finding(finding("a"), finding("b", remediation=2))
        assert len(merged.remediation_steps) == 2

    def test_primary_reproduction_preferred(self) -> None:
        primary = finding("a", reproduction=True)
        merged = merge_finding(primary, finding("b", reproduction=True))
        assert merged.reproduction_steps == primary.reproduction_steps

    def test_clears_duplicate_of(self) -> None:
        primary = Finding.from_dict({**finding("a").as_dict(), "duplicate_of": "z"})
        merged = merge_finding(primary, finding("b"))
        assert merged.duplicate_of is None

    def test_does_not_mutate_inputs(self) -> None:
        primary = finding("a", tags=("web",))
        duplicate = finding("b", tags=("api",))
        merge_finding(primary, duplicate)
        assert primary.tags == ("web",)
        assert duplicate.tags == ("api",)


class TestIdentityIndex:
    def test_index(self) -> None:
        items = (finding("a"), finding("b"), finding("c", title="Different"))
        index = index_by_identity(items)
        keys = list(index)
        assert len(keys) == 2
        assert len(index[items[0].identity_key]) == 2

    def test_duplicates_by_identity(self) -> None:
        groups = duplicates_by_identity((finding("a"), finding("b"), finding("c", title="X")))
        assert groups == (("a", "b"),)

    def test_no_duplicates(self) -> None:
        assert duplicates_by_identity((finding("a"),)) == ()

    def test_sorted_ids(self) -> None:
        groups = duplicates_by_identity((finding("b"), finding("a")))
        assert groups == (("a", "b"),)


class TestDuplicateClusterType:
    def test_duplicate_ids_property(self) -> None:
        cluster = DuplicateCluster(
            cluster_id="dup-001",
            primary_id="a",
            finding_ids=("a", "b", "c"),
            average_score=0.9,
            edges=(),
        )
        assert cluster.duplicate_ids == ("b", "c")

    def test_as_dict(self) -> None:
        cluster = DuplicateCluster(
            cluster_id="dup-001",
            primary_id="a",
            finding_ids=("a", "b"),
            average_score=0.9,
            edges=(),
        )
        data = cluster.as_dict()
        assert data["duplicate_ids"] == ["b"]
