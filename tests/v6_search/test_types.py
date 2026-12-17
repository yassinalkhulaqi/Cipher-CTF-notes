"""Tests for the immutable search index contracts."""

from __future__ import annotations

import pytest

from redscribe.v6.search.types import (
    AnalyzerConfig,
    AndQuery,
    DocumentInput,
    EmptyQuery,
    Facet,
    FacetKind,
    FacetValue,
    FieldQuery,
    HighlightSpan,
    IndexSnapshot,
    IndexStats,
    NotQuery,
    OrQuery,
    PhraseQuery,
    Posting,
    PrefixQuery,
    RankingConfig,
    RankingMode,
    ScoreBreakdown,
    SearchDocument,
    SearchHit,
    SearchResult,
    Snippet,
    Suggestion,
    TermQuery,
    clamp_limit,
    clamp_snippet_length,
    document_checksum,
    is_query_node,
    merge_spans,
    normalize_field_name,
    normalize_tag,
    query_children,
    query_terms,
    render_query,
    snapshot_checksum,
    summarize_issues,
    walk_query,
)


def document(doc_id: str = "n1", **overrides: object) -> SearchDocument:
    values: dict[str, object] = {
        "id": doc_id,
        "title": "SQL injection notes",
        "body": "Prepared statements stop injection.",
        "tags": ("web", "sqli"),
        "fields": {"target": "example.com"},
        "revision": 1,
        "sequence": 1,
    }
    values.update(overrides)
    return SearchDocument(**values)  # type: ignore[arg-type]


class TestNormalization:
    def test_tags_are_lowercased_trimmed_and_sorted(self) -> None:
        assert normalize_tag("  Web ") == "web"
        assert normalize_tag("OSINT") == "osint"

    @pytest.mark.parametrize("raw", ["", "  ", "bad tag", "x" * 49, "a!"])
    def test_invalid_tags(self, raw: str) -> None:
        with pytest.raises(ValueError):
            normalize_tag(raw)

    def test_field_names(self) -> None:
        assert normalize_field_name("Target Host") == "target_host"
        assert normalize_field_name("CVSS") == "cvss"

    @pytest.mark.parametrize("raw", ["", "title", "body", "tags", "1bad", "bad name!"])
    def test_invalid_field_names(self, raw: str) -> None:
        with pytest.raises(ValueError):
            normalize_field_name(raw)


class TestHighlightSpan:
    def test_valid_span(self) -> None:
        span = HighlightSpan(start=2, end=5, term="sql")
        assert span.length == 3
        assert span.as_dict() == {"start": 2, "end": 5, "term": "sql"}

    @pytest.mark.parametrize(
        ("start", "end"),
        [(-1, 2), (3, 3), (4, 2)],
    )
    def test_invalid_ranges(self, start: int, end: int) -> None:
        with pytest.raises(ValueError):
            HighlightSpan(start=start, end=end)

    def test_non_integer_range(self) -> None:
        with pytest.raises(ValueError):
            HighlightSpan(start="0", end=2)  # type: ignore[arg-type]

    def test_overlap_and_merge(self) -> None:
        left = HighlightSpan(0, 4, "sql")
        right = HighlightSpan(3, 7, "injection")
        assert left.overlaps(right)
        merged = left.merge(right)
        assert (merged.start, merged.end) == (0, 7)
        assert merged.term == "sql"

    def test_non_overlapping(self) -> None:
        left = HighlightSpan(0, 3)
        right = HighlightSpan(4, 7)
        assert not left.overlaps(right)

    def test_clipped(self) -> None:
        span = HighlightSpan(5, 15, "term")
        clipped = span.clipped(10, 20)
        assert clipped == HighlightSpan(0, 5, "term")
        assert span.clipped(20, 30) is None

    def test_merge_spans_sorts_and_joins_adjacent(self) -> None:
        spans = (
            HighlightSpan(6, 10),
            HighlightSpan(0, 3),
            HighlightSpan(3, 5),
            HighlightSpan(9, 12),
        )
        merged = merge_spans(spans)
        assert [(span.start, span.end) for span in merged] == [(0, 5), (6, 12)]


class TestSnippet:
    def test_empty(self) -> None:
        snippet = Snippet(text="")
        assert snippet.is_empty
        assert not snippet.spans

    def test_spans_are_merged_and_ordered(self) -> None:
        snippet = Snippet(
            text="hello world",
            spans=(
                HighlightSpan(6, 11, "world"),
                HighlightSpan(0, 2, "he"),
                HighlightSpan(1, 3, "el"),
            ),
        )
        assert [(span.start, span.end) for span in snippet.spans] == [(0, 3), (6, 11)]
        assert snippet.highlighted_text == "hel world"

    def test_span_outside_text(self) -> None:
        with pytest.raises(ValueError):
            Snippet(text="short", spans=(HighlightSpan(3, 9),))

    def test_round_trip(self) -> None:
        snippet = Snippet(
            text="alpha beta",
            spans=(HighlightSpan(0, 5, "alpha"),),
            truncated_start=True,
        )
        restored = Snippet.from_dict(snippet.as_dict())
        assert restored == snippet


class TestPosting:
    def test_valid(self) -> None:
        posting = Posting(doc_id="n1", frequency=2, positions=(0, 3))
        assert posting.term_frequency == 2
        assert posting.has_position(3)
        assert posting.as_dict()["positions"] == [0, 3]

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"doc_id": "", "frequency": 1},
            {"doc_id": "bad id", "frequency": 1},
            {"doc_id": "n1", "frequency": 0},
            {"doc_id": "n1", "frequency": 1, "positions": (2, 1)},
            {"doc_id": "n1", "frequency": 1, "positions": (-1,)},
        ],
    )
    def test_invalid(self, kwargs: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            Posting(**kwargs)  # type: ignore[arg-type]


class TestDocumentInput:
    def test_defaults_and_normalization(self) -> None:
        payload = DocumentInput(
            id=" n1 ",
            title="  Title  ",
            tags=("Web", "web", "SQLi"),
            fields={"Target": "example.com"},
        )
        assert payload.id == "n1"
        assert payload.title == "Title"
        assert payload.tags == ("sqli", "web")
        assert payload.fields == {"target": "example.com"}
        assert payload.as_dict()["tags"] == ["sqli", "web"]

    def test_from_dict(self) -> None:
        payload = DocumentInput.from_dict(
            {"id": "n2", "title": "T", "tags": ["a"], "fields": {"k": "v"}}
        )
        assert payload.id == "n2"
        assert payload.body == ""

    @pytest.mark.parametrize(
        "raw",
        [
            {"id": "", "title": "T"},
            {"id": "bad id", "title": "T"},
            {"id": "n1", "title": " "},
            {"id": "n1", "title": "T", "body": 5},
            {"id": "n1", "title": "T", "tags": "web"},
            {"id": "n1", "title": "T", "fields": {"title": "x"}},
        ],
    )
    def test_invalid(self, raw: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            DocumentInput.from_dict(raw)


class TestSearchDocument:
    def test_defaults(self) -> None:
        stored = document()
        assert stored.field_text("title") == "SQL injection notes"
        assert stored.field_text("body").startswith("Prepared")
        assert stored.field_text("tags") == "sqli web"
        assert stored.field_text("target") == "example.com"
        assert stored.field_text("missing") == ""
        assert stored.has_field("tags")
        assert stored.field_names == ("title", "body", "tags", "target")

    def test_checksum_is_content_deterministic(self) -> None:
        left = document()
        right = document()
        assert left.checksum == right.checksum == document_checksum(left)
        changed = document(title="Different")
        assert changed.checksum != left.checksum

    def test_with_content_bumps_revision(self) -> None:
        stored = document(revision=2, sequence=4)
        payload = DocumentInput(id="n1", title="New title")
        updated = stored.with_content(payload)
        assert updated.revision == 3
        assert updated.sequence == 5
        assert updated.title == "New title"
        explicit = stored.with_content(payload, revision=9, sequence=11)
        assert (explicit.revision, explicit.sequence) == (9, 11)

    @pytest.mark.parametrize(
        "overrides",
        [
            {"revision": 0},
            {"sequence": 0},
            {"revision": True},
            {"sequence": "1"},
        ],
    )
    def test_invalid_counters(self, overrides: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            document(**overrides)

    def test_round_trip(self) -> None:
        stored = document()
        restored = SearchDocument.from_dict(stored.as_dict())
        assert restored == stored


class TestAnalyzerConfig:
    def test_defaults(self) -> None:
        config = AnalyzerConfig()
        assert config.accepts("sql")
        assert not config.accepts("the")
        assert not config.accepts("")
        assert not config.accepts("x" * 65)

    def test_normalizes_stop_words(self) -> None:
        config = AnalyzerConfig(stop_words=frozenset({" The ", "AND"}))
        assert config.stop_words == frozenset({"the", "and"})
        assert config.as_dict()["stop_words"] == ["and", "the"]

    def test_from_dict(self) -> None:
        config = AnalyzerConfig.from_dict({"stop_words": "the, and", "stem": False})
        assert config.stop_words == frozenset({"the", "and"})
        assert not config.stem
        listed = AnalyzerConfig.from_dict({"stop_words": ["a", "b"]})
        assert listed.stop_words == frozenset({"a", "b"})

    @pytest.mark.parametrize(
        "raw",
        [
            {"min_length": 0},
            {"max_length": 65},
            {"min_length": 5, "max_length": 2},
            {"stem": "yes"},
            {"stop_words": 5},
        ],
    )
    def test_invalid(self, raw: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            AnalyzerConfig.from_dict(raw)


class TestRankingConfig:
    def test_defaults(self) -> None:
        config = RankingConfig()
        assert config.mode is RankingMode.BM25
        assert config.boost_for("title") == 2.0
        assert config.boost_for("tags") == 1.5
        assert config.boost_for("body") == 1.0
        assert config.boost_for("target") == 1.2

    def test_parse_mode_and_round_trip(self) -> None:
        config = RankingConfig.from_dict({"mode": "TFIDF", "k1": 2, "b": 0.5})
        assert config.mode is RankingMode.TFIDF
        assert config.as_dict()["k1"] == 2.0
        restored = RankingConfig.from_dict(config.as_dict())
        assert restored == config

    @pytest.mark.parametrize(
        "raw",
        [
            {"k1": -1},
            {"b": 1.5},
            {"title_boost": -2},
            {"mode": "cosine"},
            {"k1": "many"},
        ],
    )
    def test_invalid(self, raw: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            RankingConfig.from_dict(raw)


class TestQueryNodes:
    def test_leaf_nodes(self) -> None:
        assert TermQuery("sql").as_dict() == {"type": "term", "term": "sql"}
        phrase = PhraseQuery(("sql", "injection"))
        assert phrase.as_dict()["terms"] == ["sql", "injection"]
        assert PrefixQuery("sec").as_dict() == {"type": "prefix", "prefix": "sec"}
        assert EmptyQuery().as_dict() == {"type": "empty"}

    @pytest.mark.parametrize("factory", [lambda: TermQuery(""), lambda: PhraseQuery(())])
    def test_invalid_leaves(self, factory: object) -> None:
        with pytest.raises(ValueError):
            factory()  # type: ignore[operator]

    def test_children_and_walk(self) -> None:
        tree = AndQuery(
            (
                OrQuery((TermQuery("sql"), TermQuery("xss"))),
                NotQuery(FieldQuery("title", TermQuery("nmap"))),
            )
        )
        assert len(query_children(tree)) == 2
        walked = walk_query(tree)
        assert isinstance(walked[0], AndQuery)
        assert len(walked) == 7
        assert all(is_query_node(node) for node in walked)
        assert query_terms(tree) == ("sql", "xss")
        assert query_terms(tree, include_negated=True) == ("sql", "xss", "nmap")

    def test_render_round_trip(self) -> None:
        tree = AndQuery(
            (
                FieldQuery("title", OrQuery((TermQuery("sql"), TermQuery("xss")))),
                NotQuery(TermQuery("nmap")),
                PrefixQuery("web"),
                PhraseQuery(("prepared", "statement")),
            )
        )
        rendered = render_query(tree)
        assert rendered == 'title:(sql OR xss) AND NOT nmap AND web* AND "prepared statement"'

    def test_render_not_group(self) -> None:
        assert render_query(NotQuery(OrQuery((TermQuery("a"), TermQuery("b"))))) == "NOT (a OR b)"

    @pytest.mark.parametrize(
        "factory",
        [
            lambda: AndQuery(()),
            lambda: OrQuery(()),
            lambda: FieldQuery("", TermQuery("x")),
        ],
    )
    def test_invalid_composites(self, factory: object) -> None:
        with pytest.raises(ValueError):
            factory()  # type: ignore[operator]

    def test_is_query_node_rejects_other_values(self) -> None:
        assert not is_query_node("sql")
        assert not is_query_node(None)


class TestFacets:
    def test_value(self) -> None:
        value = FacetValue("web", 3)
        assert value.as_dict() == {"value": "web", "count": 3}

    @pytest.mark.parametrize(("value", "count"), [("", 1), ("web", -1), ("web", True)])
    def test_invalid_value(self, value: str, count: int) -> None:
        with pytest.raises(ValueError):
            FacetValue(value, count)

    def test_facet(self) -> None:
        facet = Facet("tags", FacetKind.TAG, (FacetValue("web", 2), FacetValue("sqli", 1)))
        assert facet.total == 3
        assert facet.get("web") == FacetValue("web", 2)
        assert facet.get("missing") is None
        assert facet.as_dict()["kind"] == "tag"


class TestScoreAndResults:
    def test_breakdown_total(self) -> None:
        breakdown = ScoreBreakdown(bm25=1.5, title=0.5, tag=0.25, field=0.1)
        assert breakdown.total == pytest.approx(2.35)
        assert breakdown.as_dict()["total"] == pytest.approx(2.35)

    def test_hit(self) -> None:
        hit = SearchHit(
            doc_id="n1",
            title="T",
            score=2,
            matched_terms=("sql",),
            snippet=Snippet("sql text", (HighlightSpan(0, 3, "sql"),)),
            breakdown=ScoreBreakdown(bm25=2.0),
        )
        assert hit.score == 2.0
        assert hit.as_dict()["matched_terms"] == ["sql"]

    @pytest.mark.parametrize(
        "overrides",
        [
            {"doc_id": ""},
            {"score": "high"},
            {"revision": 0},
            {"snippet": "text"},
            {"breakdown": {}},
        ],
    )
    def test_invalid_hit(self, overrides: dict[str, object]) -> None:
        values: dict[str, object] = {
            "doc_id": "n1",
            "title": "T",
            "score": 1.0,
            **overrides,
        }
        with pytest.raises(ValueError):
            SearchHit(**values)  # type: ignore[arg-type]

    def test_result(self) -> None:
        hit = SearchHit(doc_id="n1", title="T", score=1.0)
        facet = Facet("tags", FacetKind.TAG, (FacetValue("web", 1),))
        result = SearchResult(
            query="web",
            hits=(hit,),
            total=1,
            facets=(facet,),
            suggestions=("wob",),
            revision=3,
        )
        assert result.doc_ids == ("n1",)
        assert not result.is_empty
        assert result.facet("tags") == facet
        assert result.facet("fields") is None
        assert result.as_dict()["suggestions"] == ["wob"]

    def test_empty_result(self) -> None:
        result = SearchResult(query="nothing")
        assert result.is_empty
        assert result.doc_ids == ()

    def test_total_smaller_than_hits(self) -> None:
        hit = SearchHit(doc_id="n1", title="T", score=1.0)
        with pytest.raises(ValueError):
            SearchResult(query="q", hits=(hit,), total=0)

    def test_suggestion(self) -> None:
        suggestion = Suggestion("injection", 1, document_frequency=4, score=2.0)
        assert suggestion.as_dict()["distance"] == 1
        with pytest.raises(ValueError):
            Suggestion("", 1)
        with pytest.raises(ValueError):
            Suggestion("x", -1)


class TestStatsAndSnapshots:
    def test_stats(self) -> None:
        stats = IndexStats(
            document_count=4,
            term_count=10,
            posting_count=40,
            total_tokens=100,
            average_length=25.0,
            max_length=40,
            revision=7,
            checksum="a" * 64,
        )
        assert stats.terms_per_document == 2.5
        assert stats.postings_per_term == 4.0
        assert stats.as_dict()["average_length"] == 25.0

    def test_empty_stats_ratios(self) -> None:
        stats = IndexStats()
        assert stats.terms_per_document == 0.0
        assert stats.postings_per_term == 0.0

    @pytest.mark.parametrize("field", ["document_count", "term_count", "revision"])
    def test_invalid_stats(self, field: str) -> None:
        with pytest.raises(ValueError):
            IndexStats(**{field: -1})

    def test_snapshot(self) -> None:
        documents = (document("n2", sequence=2), document("n1", sequence=1))
        snapshot = IndexSnapshot(revision=2, documents=documents)
        assert snapshot.document_count == 2
        assert snapshot.checksum == snapshot_checksum(documents)
        restored = IndexSnapshot(
            revision=2,
            documents=documents,
            checksum=snapshot.checksum,
        )
        assert restored == snapshot
        payload = snapshot.as_dict()
        assert payload["schema"] == "search.v1"

    def test_snapshot_rejects_bad_revision(self) -> None:
        with pytest.raises(ValueError):
            IndexSnapshot(revision=0, documents=(document(sequence=2),))

    def test_snapshot_rejects_checksum_mismatch(self) -> None:
        with pytest.raises(ValueError):
            IndexSnapshot(revision=1, documents=(document(),), checksum="0" * 64)


class TestHelpers:
    def test_clamp_limit(self) -> None:
        assert clamp_limit(0) == 1
        assert clamp_limit(500) == 100
        assert clamp_limit(5) == 5
        assert clamp_limit(True) == 20
        assert clamp_limit("7") == 20  # type: ignore[arg-type]

    def test_clamp_snippet(self) -> None:
        assert clamp_snippet_length(2) == 16
        assert clamp_snippet_length(500) == 320
        assert clamp_snippet_length(80) == 80
        assert clamp_snippet_length(False) == 160

    def test_summarize_issues(self) -> None:
        from redscribe.v6.foundation.types import ValidationIssue

        assert summarize_issues(()) == "No issues"
        assert summarize_issues((ValidationIssue("code", "Bad value", "doc.id"),)) == (
            "Bad value at doc.id"
        )
        summary = summarize_issues(
            (
                ValidationIssue("code", "Bad value"),
                ValidationIssue("other", "Second"),
            )
        )
        assert summary == "Bad value (+1 more)"
