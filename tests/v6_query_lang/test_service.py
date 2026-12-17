"""Tests for the query service facade."""

from __future__ import annotations

import pytest

from redscribe.v6.query_lang.service import (
    QueryService,
    QueryServiceError,
    create_service,
    service_snapshot,
)
from redscribe.v6.query_lang.storage import QueryStore, QueryStoreError
from redscribe.v6.query_lang.types import (
    FieldVocabulary,
    QueryParseError,
    QueryValidationError,
    SuggestionKind,
)

RECORDS = [
    {"title": "SQL injection playbook", "tag": "web", "score": 9, "open": True},
    {"title": "XSS notes", "tag": "web", "score": 4, "open": False},
    {"title": "RSA attack", "tag": "crypto", "score": 7, "open": True},
    {"title": "Untitled"},
]


def service_with_vocabulary() -> QueryService:
    service = QueryService()
    service.set_vocabulary("status", ["open", "closed"])
    service.set_vocabulary("tag", ["web", "crypto"])
    return service


class TestParsing:
    def test_parse_and_try_parse(self) -> None:
        service = QueryService()
        assert service.parse("a = 1").term_count == 1
        with pytest.raises(QueryParseError):
            service.parse("a =")
        outcome = service.try_parse("a =")
        assert not outcome.ok
        assert outcome.error is not None
        assert service.try_parse("a = 1").ok

    def test_validate_query(self) -> None:
        service = QueryService()
        assert service.validate_query("a = 1").ok
        report = service.validate_query("a =")
        assert not report.ok
        assert report.issues[0].code == "expected_value"
        assert not service.validate_query(1).ok


class TestEvaluation:
    def test_evaluate_by_text_and_query(self) -> None:
        service = QueryService()
        by_text = service.evaluate("tag = web", RECORDS)
        by_query = service.evaluate(service.parse("tag = web"), RECORDS)
        assert by_text == by_query
        assert by_text.total == 2

    def test_invalid_records_raise(self) -> None:
        service = QueryService()
        with pytest.raises(QueryValidationError):
            service.evaluate("a = 1", [{"a": ["nested"]}])  # type: ignore[list-item]

    def test_execute_without_summaries(self) -> None:
        execution = QueryService().execute("open = TRUE", RECORDS)
        assert execution.result.total == 2
        assert execution.facets == ()
        assert execution.clusters is None
        payload = execution.as_dict()
        assert payload["clusters"] is None

    def test_execute_with_facets_and_clusters(self) -> None:
        execution = QueryService().execute(
            "score > 3 OR title ~ untitled",
            RECORDS,
            facet_fields=("tag",),
            cluster_field="tag",
        )
        assert execution.result.total == 4
        assert [facet.field for facet in execution.facets] == ["tag"]
        assert execution.facets[0].values[0].value == "web"
        assert execution.facets[0].missing == 1
        clusters = execution.clusters
        assert clusters is not None
        assert clusters.clusters[0].key == "web"
        assert clusters.missing == 1

    def test_empty_facet_fields_means_all(self) -> None:
        execution = QueryService().execute("tag = web", RECORDS, facet_fields=())
        assert {facet.field for facet in execution.facets} == {"title", "tag", "score", "open"}

    def test_facets_and_clusters_helpers(self) -> None:
        service = QueryService()
        facets = service.facets("tag = web", RECORDS, ("tag",))
        assert facets[0].values[0].value == "web"
        report = service.clusters("tag = web", RECORDS, "tag")
        assert report.clusters[0].count == 2


class TestSuggestions:
    def test_empty_vocabulary(self) -> None:
        assert QueryService().suggest("st") == ()

    def test_field_prefix(self) -> None:
        suggestions = service_with_vocabulary().suggest("st")
        assert suggestions[0].field == "status"
        assert suggestions[0].kind is SuggestionKind.FIELD
        assert suggestions[0].score == 3

    def test_empty_prefix_lists_fields_only(self) -> None:
        suggestions = service_with_vocabulary().suggest("")
        assert all(entry.kind is SuggestionKind.FIELD for entry in suggestions)
        assert [entry.field for entry in suggestions] == ["status", "tag"]

    def test_value_prefix_across_fields(self) -> None:
        suggestions = service_with_vocabulary().suggest("web")
        assert [(entry.field, entry.value) for entry in suggestions] == [("tag", "web")]

    def test_explicit_field(self) -> None:
        suggestions = service_with_vocabulary().suggest("status:")
        assert {entry.value for entry in suggestions} == {"open", "closed"}
        assert all(entry.kind is SuggestionKind.VALUE for entry in suggestions)
        narrowed = service_with_vocabulary().suggest("status:o")
        assert [entry.value for entry in narrowed] == ["open"]
        equals = service_with_vocabulary().suggest('status = "o')
        assert [entry.value for entry in equals] == ["open"]

    def test_unknown_field_and_limit(self) -> None:
        service = service_with_vocabulary()
        assert service.suggest("nope:o") == ()
        assert len(service.suggest("", limit=1)) == 1
        with pytest.raises(QueryServiceError):
            service.suggest(1)  # type: ignore[arg-type]
        with pytest.raises(QueryServiceError):
            service.suggest("x", limit=0)


class TestSavedSearches:
    def test_save_validates(self) -> None:
        service = QueryService()
        saved = service.save_search(" Web ", " tag = web ", pinned=True)
        assert saved.name == "Web"
        assert saved.query == "tag = web"
        assert saved.pinned
        with pytest.raises(QueryValidationError):
            service.save_search("", "tag = web")
        with pytest.raises(QueryValidationError):
            service.save_search("Web", "tag =")
        with pytest.raises(QueryStoreError):
            service.save_search("web", "tag = crypto")

    def test_update(self) -> None:
        service = QueryService()
        saved = service.save_search("Web", "tag = web")
        updated = service.update_search(saved.id, {"name": "Webs", "pinned": True})
        assert updated.name == "Webs"
        assert updated.pinned
        with pytest.raises(QueryValidationError):
            service.update_search(saved.id, {"query": "tag ="})
        with pytest.raises(QueryValidationError):
            service.update_search(saved.id, {})
        with pytest.raises(KeyError):
            service.update_search(99, {"name": "x"})

    def test_delete_and_pin(self) -> None:
        service = QueryService()
        saved = service.save_search("Web", "tag = web")
        pinned = service.pin_search(saved.id)
        assert pinned.pinned
        assert not service.pin_search(saved.id).pinned
        assert service.pin_search(saved.id, True).pinned
        with pytest.raises(QueryServiceError):
            service.pin_search(saved.id, "yes")  # type: ignore[arg-type]
        assert service.delete_search(saved.id)
        assert not service.delete_search(saved.id)

    def test_ordering_and_lookup(self) -> None:
        service = QueryService()
        service.save_search("zeta", "a = 1")
        service.save_search("Alpha", "a = 2")
        service.save_search("beta", "a = 3", pinned=True)
        assert [entry.name for entry in service.saved_searches()] == [
            "beta",
            "Alpha",
            "zeta",
        ]
        assert [entry.name for entry in service.saved_searches(pinned_first=False)] == [
            "zeta",
            "Alpha",
            "beta",
        ]
        assert service.get_search(1).name == "zeta"
        with pytest.raises(KeyError):
            service.get_search(99)

    def test_run_saved(self) -> None:
        service = QueryService()
        saved = service.save_search("Web", "tag = web")
        execution = service.run_saved(saved.id, RECORDS, cluster_field="tag")
        assert execution.result.total == 2
        assert execution.clusters is not None
        with pytest.raises(KeyError):
            service.run_saved(99, RECORDS)


class TestVocabularyAndHistory:
    def test_vocabulary(self) -> None:
        service = QueryService()
        assert service.set_vocabulary("tag", ["b", "a"]) == ("a", "b")
        assert service.vocabulary().values_for("tag") == ("a", "b")

    def test_constructor_seeds_vocabulary(self) -> None:
        service = QueryService(vocabulary=FieldVocabulary(fields={"status": ("open", "closed")}))
        assert service.vocabulary().values_for("status") == ("closed", "open")

    def test_history(self) -> None:
        service = QueryService()
        service.record_query("a = 1")
        service.record_query("a = 1")
        service.record_query("b = 2")
        assert service.history() == ("a = 1", "b = 2")
        assert service.recent(1) == ("b = 2",)


class TestHealthAndSnapshots:
    def test_health(self) -> None:
        service = QueryService()
        health = service.health()
        assert health["status"] == "ok"
        assert health["saved"] == 0
        assert health["next_id"] == 1
        service.save_search("Web", "tag = web")
        service.set_vocabulary("tag", ["web"])
        service.record_query("tag = web")
        health = service.health()
        assert health["saved"] == 1
        assert health["vocabulary_fields"] == 1
        assert health["vocabulary_values"] == 1
        assert health["history"] == 1

    def test_snapshot_restore(self) -> None:
        service = QueryService()
        service.save_search("Web", "tag = web")
        service.set_vocabulary("tag", ["web"])
        payload = service.snapshot()
        restored = QueryService()
        restored.restore(payload)
        assert restored.saved_searches() == service.saved_searches()
        assert restored.vocabulary().as_dict() == service.vocabulary().as_dict()

    def test_service_snapshot_is_canonical(self) -> None:
        service = QueryService()
        service.save_search("Web", "tag = web")
        rendered = service_snapshot(service)
        assert rendered.startswith('{"checksum"')
        assert rendered == service_snapshot(service)

    def test_create_service(self) -> None:
        service = create_service()
        assert isinstance(service, QueryService)
        assert isinstance(service.store, QueryStore)
        assert service.health()["status"] == "ok"
