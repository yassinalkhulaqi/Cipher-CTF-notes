"""Tests for the search index engine and service facade."""

from __future__ import annotations

import pytest

from redscribe.v6.search.analysis import Analyzer
from redscribe.v6.search.query import QueryError
from redscribe.v6.search.service import (
    DocumentNotFoundError,
    SearchIndex,
    SearchService,
    SearchServiceError,
    build_snippet,
    create_service,
    levenshtein,
)
from redscribe.v6.search.storage import SearchStore
from redscribe.v6.search.types import (
    DEFAULT_ANALYZER,
    AnalyzerConfig,
    FacetKind,
    RankingConfig,
    RankingMode,
    SearchDocument,
)


def document(
    doc_id: str,
    title: str,
    body: str = "",
    tags: tuple[str, ...] = (),
    fields: dict[str, str] | None = None,
    sequence: int = 1,
) -> SearchDocument:
    return SearchDocument(
        id=doc_id,
        title=title,
        body=body,
        tags=tags,
        fields=fields or {},
        revision=1,
        sequence=sequence,
    )


def populated_index() -> SearchIndex:
    index = SearchIndex()
    index.add(
        document(
            "n1",
            "SQL injection basics",
            "SQL injection happens when input reaches a query. Use prepared statements.",
            ("web", "sqli"),
            {"target": "example.com"},
            sequence=1,
        )
    )
    index.add(
        document(
            "n2",
            "XSS payload notes",
            "Cross site scripting with script tags. Sanitize output.",
            ("web",),
            {"target": "shop.example.com"},
            sequence=2,
        )
    )
    index.add(
        document(
            "n3",
            "Running nmap",
            "Port scanning with nmap gives service banners and versions.",
            ("recon",),
            sequence=3,
        )
    )
    return index


class TestLevenshtein:
    @pytest.mark.parametrize(
        ("left", "right", "expected"),
        [
            ("", "", 0),
            ("abc", "abc", 0),
            ("abc", "abd", 1),
            ("abc", "ab", 1),
            ("kitten", "sitting", 3),
            ("", "abc", 3),
        ],
    )
    def test_distances(self, left: str, right: str, expected: int) -> None:
        assert levenshtein(left, right) == expected
        assert levenshtein(right, left) == expected

    def test_bounded(self) -> None:
        assert levenshtein("kitten", "sitting", 1) == 2
        assert levenshtein("kitten", "sitting", 3) == 3
        assert levenshtein("abc", "abcdef", 2) == 3

    def test_invalid(self) -> None:
        with pytest.raises(ValueError):
            levenshtein(1, "a")  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            levenshtein("a", "b", -1)


class TestSnippetBuilder:
    def test_short_text_is_complete(self) -> None:
        snippet = build_snippet("SQL injection notes", {"sql"}, Analyzer())
        assert snippet.text == "SQL injection notes"
        assert [(span.start, span.end) for span in snippet.spans] == [(0, 3)]
        assert not snippet.truncated_start
        assert not snippet.truncated_end

    def test_empty_text(self) -> None:
        assert build_snippet("", {"sql"}, Analyzer()).is_empty

    def test_long_text_windows_around_match(self) -> None:
        body = ("filler " * 40) + "the sql injection detail " + ("tail " * 40)
        snippet = build_snippet(body, {"sql"}, Analyzer(), width=80)
        assert len(snippet.text) <= 80
        covered = {snippet.text[span.start : span.end] for span in snippet.spans}
        assert covered == {"sql"}
        assert snippet.truncated_start
        assert snippet.truncated_end

    def test_no_match_windows_from_start(self) -> None:
        snippet = build_snippet("x " * 200, {"absent"}, Analyzer(), width=40)
        assert snippet.text.startswith("x x")
        assert not snippet.truncated_start
        assert snippet.truncated_end
        assert snippet.spans == ()

    def test_invalid_source(self) -> None:
        with pytest.raises(ValueError):
            build_snippet(5, set(), Analyzer())  # type: ignore[arg-type]


class TestIndexBasics:
    def test_add_and_counts(self) -> None:
        index = populated_index()
        assert index.document_count == 3
        assert index.revision == 3
        assert index.document("n1") is not None
        assert index.document("missing") is None
        assert [doc.id for doc in index.documents()] == ["n1", "n2", "n3"]
        assert index.total_tokens > 0
        assert index.posting_count > 0
        assert index.average_length() > 0

    def test_add_replaces_existing(self) -> None:
        index = SearchIndex()
        index.add(document("n1", "first", "alpha"))
        index.add(document("n1", "second", "beta", sequence=2))
        assert index.document_count == 1
        assert "beta" in index.vocabulary()
        assert "alpha" not in index.vocabulary()

    def test_remove(self) -> None:
        index = populated_index()
        assert index.remove("n1")
        assert not index.remove("n1")
        assert index.document_count == 2
        assert "prepared" not in index.vocabulary()

    def test_clear(self) -> None:
        index = populated_index()
        assert index.clear() == 3
        assert index.document_count == 0
        assert index.vocabulary() == ()
        assert index.clear() == 0

    def test_add_rejects_other_types(self) -> None:
        with pytest.raises(SearchServiceError):
            SearchIndex().add("nope")  # type: ignore[arg-type]

    def test_vocabulary_field_scope(self) -> None:
        index = populated_index()
        assert "sql" in index.vocabulary("title")
        assert "prepared" not in index.vocabulary("title")
        assert "prepared" in index.vocabulary("body")

    def test_document_frequency(self) -> None:
        index = populated_index()
        assert index.document_frequency("sql") == 1
        assert index.document_frequency("sql", "title") == 1
        assert index.document_frequency("sql", "tags") == 0
        assert index.document_frequency("missing") == 0

    def test_postings_with_field_keeps_positions(self) -> None:
        index = populated_index()
        postings = index.postings("sql", "body")
        assert postings
        assert postings[0].positions
        assert postings[0].frequency == len(postings[0].positions)

    def test_postings_without_field_aggregates(self) -> None:
        index = populated_index()
        postings = index.postings("sql")
        assert len(postings) == 1
        assert postings[0].frequency == 2
        assert postings[0].positions == ()

    def test_lengths(self) -> None:
        index = populated_index()
        assert index.field_length("n1", "title") == 3
        assert index.field_length("n1", "missing") == 0
        assert index.document_length("n1") > 3
        assert index.field_average_length("title") > 0
        assert index.field_average_length("missing") == 0.0
        assert SearchIndex().average_length() == 0.0

    def test_stats_checksum_tracks_content(self) -> None:
        index = populated_index()
        first = index.stats(revision=7)
        second = index.stats(revision=7)
        assert first == second
        assert first.revision == 7
        index.remove("n1")
        assert index.stats().checksum != first.checksum


class TestSearchMatching:
    def test_term(self) -> None:
        result = populated_index().search("sql")
        assert result.doc_ids == ("n1",)
        assert result.total == 1

    def test_multi_term_implicit_and(self) -> None:
        result = populated_index().search("sql injection")
        assert result.doc_ids == ("n1",)

    def test_or(self) -> None:
        result = populated_index().search("nmap OR xss")
        assert set(result.doc_ids) == {"n2", "n3"}

    def test_not(self) -> None:
        result = populated_index().search("NOT web")
        assert result.doc_ids == ("n3",)

    def test_and_not(self) -> None:
        result = populated_index().search("web -xss")
        assert result.doc_ids == ("n1",)

    def test_phrase_requires_adjacency(self) -> None:
        index = populated_index()
        assert index.search('"prepared statements"').doc_ids == ("n1",)
        assert index.search('"statements prepared"').doc_ids == ()

    def test_phrase_across_fields_does_not_match(self) -> None:
        index = SearchIndex()
        index.add(document("n1", "alpha", "beta"))
        assert index.search('"alpha beta"').doc_ids == ()

    def test_prefix(self) -> None:
        index = populated_index()
        assert set(index.search("sta*").doc_ids) == {"n1"}
        assert set(index.search("sca*").doc_ids) == {"n3"}

    def test_prefix_field_scope(self) -> None:
        index = populated_index()
        assert index.search("title:sql*").doc_ids == ("n1",)
        assert index.search("tags:sq*").doc_ids == ("n1",)

    def test_field_scope(self) -> None:
        index = populated_index()
        assert index.search("title:xss").doc_ids == ("n2",)
        assert index.search("title:script").doc_ids == ()
        assert index.search("body:script").doc_ids == ("n2",)

    def test_custom_field_scope(self) -> None:
        index = populated_index()
        assert index.search("target:example").doc_ids == ("n1", "n2")
        assert index.search("target:shop").doc_ids == ("n2",)

    def test_group(self) -> None:
        result = populated_index().search("title:(sql OR xss)")
        assert set(result.doc_ids) == {"n1", "n2"}

    def test_empty_query_matches_nothing(self) -> None:
        result = populated_index().search("")
        assert result.total == 0
        assert result.hits == ()

    def test_no_match_returns_suggestions(self) -> None:
        result = populated_index().search("injecton")
        assert result.total == 0
        assert "injection" in result.suggestions

    def test_limit_and_total(self) -> None:
        result = populated_index().search("web OR nmap OR sql", limit=1)
        assert len(result.hits) == 1
        assert result.total == 3

    def test_invalid_query(self) -> None:
        with pytest.raises(QueryError):
            populated_index().search("(sql")

    def test_invalid_inputs(self) -> None:
        index = populated_index()
        with pytest.raises(SearchServiceError):
            index.search(5)  # type: ignore[arg-type]
        with pytest.raises(SearchServiceError):
            index.search("sql", ranking="bad")  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            index.search("sql", facet_kinds=("nope",))


class TestRanking:
    def test_title_boost_outranks_body(self) -> None:
        index = SearchIndex()
        index.add(
            document(
                "body",
                "Other",
                "sql and then a great many unrelated filler words to grow the length",
                sequence=1,
            )
        )
        index.add(document("title", "sql", "short", sequence=2))
        result = index.search("sql")
        assert result.doc_ids[0] == "title"
        title_hit = result.hits[0]
        assert title_hit.breakdown.title > 0

    def test_tag_boost_component(self) -> None:
        index = SearchIndex()
        index.add(document("n1", "Title", "unrelated", ("sql",), sequence=1))
        hit = index.search("sql").hits[0]
        assert hit.breakdown.tag > 0

    def test_custom_field_component(self) -> None:
        index = SearchIndex()
        index.add(document("n1", "Title", "", (), {"note": "sql"}, sequence=1))
        hit = index.search("sql").hits[0]
        assert hit.breakdown.field > 0

    def test_field_scope_applies_boost(self) -> None:
        index = SearchIndex()
        index.add(document("n1", "sql", "sql", sequence=1))
        scoped_title = index.search("title:sql").hits[0].score
        scoped_body = index.search("body:sql").hits[0].score
        assert scoped_title > scoped_body

    def test_tfidf_mode(self) -> None:
        index = populated_index()
        result = index.search("web", ranking=RankingConfig(mode=RankingMode.TFIDF))
        assert result.doc_ids == ("n1", "n2")
        assert all(hit.score > 0 for hit in result.hits)

    def test_bm25_parameters_change_scores(self) -> None:
        index = populated_index()
        low = index.search("sql", ranking=RankingConfig(k1=0.1)).hits[0].score
        high = index.search("sql", ranking=RankingConfig(k1=3.0)).hits[0].score
        assert low != high

    def test_ties_break_by_document_id(self) -> None:
        index = SearchIndex()
        index.add(document("b", "same", "same body", sequence=1))
        index.add(document("a", "same", "same body", sequence=2))
        assert index.search("same").doc_ids == ("a", "b")

    def test_repeated_search_is_identical(self) -> None:
        index = populated_index()
        first = index.search("web OR nmap", revision=4)
        second = index.search("web OR nmap", revision=4)
        assert first == second
        assert first.revision == 4

    def test_matched_terms_are_deduplicated(self) -> None:
        index = SearchIndex()
        index.add(document("n1", "sql", "sql sql", sequence=1))
        hit = index.search("sql OR sql").hits[0]
        assert hit.matched_terms == ("sql",)


class TestFacetsAndStats:
    def test_tag_facets(self) -> None:
        result = populated_index().search("web OR nmap OR sql")
        tags = result.facet("tags")
        assert tags is not None
        assert tags.kind is FacetKind.TAG
        assert tags.get("web") is not None
        assert tags.get("web").count == 2  # type: ignore[union-attr]

    def test_field_facets(self) -> None:
        result = populated_index().search("example")
        fields = result.facet("fields")
        assert fields is not None
        assert fields.get("target") is not None

    def test_facet_kinds_filter(self) -> None:
        result = populated_index().search("web", facet_kinds=(FacetKind.TAG,))
        assert [facet.name for facet in result.facets] == ["tags"]

    def test_facets_only_count_matches(self) -> None:
        result = populated_index().search("nmap")
        tags = result.facet("tags")
        assert tags is not None
        assert [value.value for value in tags.values] == ["recon"]

    def test_stats(self) -> None:
        stats = populated_index().stats()
        assert stats.document_count == 3
        assert stats.term_count > 0
        assert stats.max_length >= stats.average_length
        assert stats.average_length > 0


class TestSuggestions:
    def test_typo(self) -> None:
        suggestions = populated_index().suggest("injecton")
        assert suggestions[0].term == "injection"
        assert suggestions[0].distance == 1

    def test_prefix(self) -> None:
        suggestions = populated_index().suggest("inje")
        assert suggestions[0].term == "injection"
        assert suggestions[0].distance == 0

    def test_bounded_distance(self) -> None:
        suggestions = populated_index().suggest("zzzz", max_distance=1)
        assert suggestions == ()

    def test_limit(self) -> None:
        suggestions = populated_index().suggest("s", limit=1)
        assert len(suggestions) <= 1

    def test_empty_term(self) -> None:
        assert populated_index().suggest("   ") == ()

    def test_invalid(self) -> None:
        index = populated_index()
        with pytest.raises(SearchServiceError):
            index.suggest(5)  # type: ignore[arg-type]
        with pytest.raises(SearchServiceError):
            index.suggest("x", max_distance=-1)


class TestService:
    def test_create_service_defaults(self) -> None:
        service = create_service()
        assert service.revision == 0
        assert service.ranking == RankingConfig()
        assert service.analyzer.config == DEFAULT_ANALYZER
        assert service.stats().document_count == 0

    def test_create_service_overrides(self) -> None:
        service = create_service(
            analyzer=AnalyzerConfig(stem=False),
            ranking=RankingConfig(k1=2.0),
        )
        assert not service.analyzer.config.stem
        assert service.ranking.k1 == 2.0

    def test_create_service_accepts_analyzer(self) -> None:
        analyzer = Analyzer(AnalyzerConfig(stem=False))
        service = create_service(analyzer=analyzer)
        assert service.analyzer is analyzer

    def test_add_get_list(self) -> None:
        service = create_service()
        first = service.add_document({"id": "n1", "title": "One"})
        second = service.add_document({"id": "n2", "title": "Two"})
        assert first.revision == 1
        assert second.sequence == 2
        assert service.revision == 2
        assert service.get_document("n1") == first
        assert service.get_document("missing") is None
        assert [doc.id for doc in service.documents()] == ["n1", "n2"]
        assert service.search("one").doc_ids == ("n1",)

    def test_update_document(self) -> None:
        service = create_service()
        service.add_document({"id": "n1", "title": "One", "tags": ["a"]})
        updated = service.update_document("n1", {"title": "Two"})
        assert updated.revision == 2
        assert updated.title == "Two"
        assert updated.tags == ("a",)
        assert service.search("one").total == 0
        assert service.search("two").doc_ids == ("n1",)

    def test_update_accepts_document_input(self) -> None:
        from redscribe.v6.search.types import DocumentInput

        service = create_service()
        service.add_document({"id": "n1", "title": "One"})
        updated = service.update_document("n1", DocumentInput(id="n1", title="Three"))
        assert updated.title == "Three"

    def test_update_errors(self) -> None:
        service = create_service()
        with pytest.raises(DocumentNotFoundError):
            service.update_document("missing", {"title": "X"})
        service.add_document({"id": "n1", "title": "One"})
        with pytest.raises(SearchServiceError, match="id cannot change"):
            service.update_document("n1", {"id": "n2"})
        with pytest.raises(SearchServiceError, match="Unknown"):
            service.update_document("n1", {"nope": 1})
        with pytest.raises(SearchServiceError):
            service.update_document("n1", 5)  # type: ignore[arg-type]

    def test_delete(self) -> None:
        service = create_service()
        service.add_document({"id": "n1", "title": "One"})
        assert service.delete_document("n1")
        assert not service.delete_document("n1")
        assert service.search("one").total == 0

    def test_search_options(self) -> None:
        service = create_service()
        service.add_document({"id": "n1", "title": "SQL"})
        result = service.search("sql", limit=1, ranking={"mode": "tfidf"})
        assert result.doc_ids == ("n1",)
        assert service.search("sql", facet_kinds=("tag",)).facets[0].kind is FacetKind.TAG

    def test_search_rejects_bad_snippet_field(self) -> None:
        with pytest.raises(SearchServiceError):
            create_service().search("x", snippet_field="")

    def test_facets_helper(self) -> None:
        service = create_service()
        service.add_document({"id": "n1", "title": "SQL", "tags": ["web"]})
        facets = service.facets("sql")
        assert facets[0].name == "tags"

    def test_suggest_and_stats(self) -> None:
        service = create_service()
        service.add_document({"id": "n1", "title": "injection"})
        assert service.suggest("injecton")[0].term == "injection"
        assert service.stats().document_count == 1
        assert service.stats().revision == 1

    def test_snapshot_restore(self) -> None:
        service = create_service()
        service.add_document({"id": "n1", "title": "One"})
        snapshot = service.snapshot()
        service.add_document({"id": "n2", "title": "Two"})
        assert service.restore(snapshot) == 1
        assert service.get_document("n2") is None
        assert service.search("one").doc_ids == ("n1",)
        assert service.revision == snapshot.revision

    def test_rebuild(self) -> None:
        service = create_service()
        service.add_document({"id": "n1", "title": "One"})
        checksum = service.stats().checksum
        assert service.rebuild() == 1
        assert service.stats().checksum == checksum

    def test_health_report(self) -> None:
        service = create_service()
        service.add_document({"id": "n1", "title": "One"})
        report = service.health_report()
        assert report["status"] == "ok"
        assert report["document_count"] == 1
        assert report["revision"] == 1
        assert "checksum" in report

    def test_service_from_existing_store(self) -> None:
        store = SearchStore()
        store.put({"id": "n1", "title": "One"})
        service = SearchService(store)
        assert service.search("one").doc_ids == ("n1",)
