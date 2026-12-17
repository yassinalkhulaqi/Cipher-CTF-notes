"""Tests for the typed search JSON API facade."""

from __future__ import annotations

import pytest

from redscribe.v6.search.api import (
    ROUTE_DOCUMENT_ADD,
    ROUTE_HEALTH,
    ROUTE_QUERY,
    STATUS_BAD_REQUEST,
    STATUS_CONFLICT,
    STATUS_CREATED,
    STATUS_NOT_FOUND,
    STATUS_OK,
    STATUS_UNPROCESSABLE,
    ApiReply,
    SearchApi,
    api_error_from_report,
)
from redscribe.v6.search.service import create_service
from redscribe.v6.search.types import ValidationIssue
from redscribe.v6.search.validation import validate_document_payload


def api() -> SearchApi:
    return SearchApi(create_service())


def seeded_api() -> SearchApi:
    instance = api()
    for doc_id, title, tags in (
        ("n1", "SQL injection", ["web", "sqli"]),
        ("n2", "XSS notes", ["web"]),
        ("n3", "Nmap scanning", ["recon"]),
    ):
        reply = instance.add_document(
            {
                "id": doc_id,
                "title": title,
                "body": f"{title} body with prepared statements and payloads",
                "tags": tags,
                "fields": {"target": "example.com"},
            }
        )
        assert reply.ok
    return instance


class TestApiReply:
    def test_defaults(self) -> None:
        reply = ApiReply(200)
        assert reply.ok
        assert reply.body == {}
        assert reply.data() is None
        assert reply.error() == {}
        assert reply.request_id == ""
        assert reply.etag == ""

    @pytest.mark.parametrize("status", [99, 600, -1, True])
    def test_invalid_status(self, status: object) -> None:
        with pytest.raises(ValueError, match="status"):
            ApiReply(status)  # type: ignore[arg-type]

    def test_non_mapping_body(self) -> None:
        with pytest.raises(ValueError, match="mapping"):
            ApiReply(200, [])  # type: ignore[arg-type]

    def test_error_accessors(self) -> None:
        reply = ApiReply(404, {"error": {"code": "not_found", "message": "missing"}})
        assert not reply.ok
        assert reply.data() is None
        assert reply.error()["code"] == "not_found"

    def test_as_dict(self) -> None:
        assert ApiReply(200, {"data": 1}).as_dict() == {"status": 200, "body": {"data": 1}}


class TestRouting:
    def test_routes_are_sorted(self) -> None:
        routes = api().routes()
        assert routes == tuple(sorted(routes))
        assert ROUTE_HEALTH in routes
        assert ROUTE_QUERY in routes
        assert ROUTE_DOCUMENT_ADD in routes

    def test_describe(self) -> None:
        manifest = api().describe()
        assert manifest["version"] == "6.0"
        entries = manifest["routes"]
        assert isinstance(entries, list)
        assert entries[0]["name"] == "search.document.add"
        assert entries[0]["summary"]

    def test_unknown_route(self) -> None:
        reply = api().handle("search.nope")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "unknown_route"

    def test_non_mapping_payload(self) -> None:
        reply = api().handle(ROUTE_HEALTH, [])
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"

    def test_request_ids_are_monotonic(self) -> None:
        instance = api()
        first = instance.health()
        second = instance.health()
        assert first.request_id == "req-000001"
        assert second.request_id == "req-000002"

    def test_explicit_request_id(self) -> None:
        reply = api().handle(ROUTE_HEALTH, request_id="req-000042")
        assert reply.request_id == "req-000042"

    def test_etags_are_content_hashes(self) -> None:
        instance = api()
        first = instance.stats()
        second = instance.stats()
        assert first.etag.startswith('W/"')
        assert first.etag == second.etag
        instance.add_document({"id": "n1", "title": "SQL"})
        assert instance.stats().etag != first.etag


class TestDocumentRoutes:
    def test_add_and_get(self) -> None:
        instance = api()
        reply = instance.add_document({"id": "n1", "title": "SQL injection"})
        assert reply.status == STATUS_CREATED
        data = reply.data()
        assert isinstance(data, dict)
        assert data["revision"] == 1
        fetched = instance.get_document("n1")
        assert fetched.status == STATUS_OK
        assert fetched.data() == data

    def test_add_invalid_payload(self) -> None:
        reply = api().add_document({"id": "n1"})
        assert reply.status == STATUS_UNPROCESSABLE
        assert reply.error()["code"] == "validation_failed"
        details = reply.error()["details"]
        assert isinstance(details, dict)
        assert details["issues"]

    def test_get_missing(self) -> None:
        reply = api().get_document("nope")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "not_found"

    def test_get_invalid_id(self) -> None:
        reply = api().handle("search.document.get", {})
        assert reply.status == STATUS_BAD_REQUEST

    def test_list_pagination(self) -> None:
        instance = seeded_api()
        reply = instance.list_documents(page=2, per_page=2)
        assert reply.status == STATUS_OK
        items = reply.data()
        assert isinstance(items, list)
        assert len(items) == 1
        meta = reply.body["meta"]
        assert isinstance(meta, dict)
        assert meta["page"] == 2
        assert meta["per_page"] == 2
        assert meta["total"] == 3

    def test_list_invalid_page(self) -> None:
        reply = api().list_documents(page=0)
        assert reply.status == STATUS_BAD_REQUEST

    def test_update(self) -> None:
        instance = seeded_api()
        reply = instance.update_document("n1", {"title": "Updated title"})
        assert reply.status == STATUS_OK
        data = reply.data()
        assert isinstance(data, dict)
        assert data["title"] == "Updated title"
        assert data["revision"] == 2
        assert instance.query("updated").data()["total"] == 1  # type: ignore[index]

    def test_update_errors(self) -> None:
        instance = seeded_api()
        assert instance.update_document("missing", {"title": "X"}).status == STATUS_NOT_FOUND
        assert instance.update_document("n1", {"id": "n2"}).status == STATUS_BAD_REQUEST
        assert instance.update_document("n1", {"nope": 1}).status == STATUS_BAD_REQUEST
        assert instance.handle("search.document.update", {"id": "n1", "patch": 5}).status == (
            STATUS_BAD_REQUEST
        )

    def test_delete(self) -> None:
        instance = seeded_api()
        reply = instance.delete_document("n1")
        assert reply.status == STATUS_OK
        assert reply.data() == {"id": "n1", "deleted": True}
        assert instance.delete_document("n1").status == STATUS_NOT_FOUND


class TestQueryRoutes:
    def test_query(self) -> None:
        instance = seeded_api()
        reply = instance.query("sql", limit=5)
        assert reply.status == STATUS_OK
        data = reply.data()
        assert isinstance(data, dict)
        assert data["total"] == 1
        assert data["hits"][0]["doc_id"] == "n1"
        assert data["revision"] == 3

    def test_query_alias_key(self) -> None:
        reply = seeded_api().handle(ROUTE_QUERY, {"q": "xss"})
        assert reply.status == STATUS_OK
        assert reply.data()["total"] == 1  # type: ignore[index]

    def test_query_defaults(self) -> None:
        reply = seeded_api().handle(ROUTE_QUERY, {})
        assert reply.status == STATUS_OK
        assert reply.data()["total"] == 0  # type: ignore[index]

    def test_query_with_ranking_and_facets(self) -> None:
        reply = seeded_api().query(
            "web",
            ranking={"mode": "tfidf", "k1": 2},
            facet_kinds=("tag",),
        )
        assert reply.status == STATUS_OK
        data = reply.data()
        assert isinstance(data, dict)
        assert [facet["name"] for facet in data["facets"]] == ["tags"]

    def test_query_non_text(self) -> None:
        reply = seeded_api().handle(ROUTE_QUERY, {"query": 5})
        assert reply.status == STATUS_BAD_REQUEST

    def test_query_invalid_syntax(self) -> None:
        reply = seeded_api().query("(sql")
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_query"
        details = reply.error()["details"]
        assert isinstance(details, dict)
        assert "position" in details

    def test_query_invalid_options(self) -> None:
        assert seeded_api().query("sql", limit=0).status == STATUS_UNPROCESSABLE
        assert seeded_api().query("sql", facet_kinds=("nope",)).status == STATUS_UNPROCESSABLE
        assert seeded_api().query("sql", ranking={"b": 4}).status == STATUS_UNPROCESSABLE
        assert (
            seeded_api().handle(ROUTE_QUERY, {"query": "sql", "facet_kinds": "tag"}).status
            == STATUS_UNPROCESSABLE
        )

    def test_suggest(self) -> None:
        reply = seeded_api().suggest("injecton")
        assert reply.status == STATUS_OK
        data = reply.data()
        assert isinstance(data, dict)
        assert data["suggestions"][0]["term"] == "injection"

    def test_suggest_invalid(self) -> None:
        assert seeded_api().suggest("sql", max_distance=-1).status == STATUS_BAD_REQUEST
        assert seeded_api().handle("search.suggest", {"term": 5}).status == STATUS_BAD_REQUEST

    def test_stats(self) -> None:
        reply = seeded_api().stats()
        assert reply.status == STATUS_OK
        data = reply.data()
        assert isinstance(data, dict)
        assert data["document_count"] == 3
        assert data["revision"] == 3

    def test_facets(self) -> None:
        reply = seeded_api().facets("web")
        assert reply.status == STATUS_OK
        data = reply.data()
        assert isinstance(data, dict)
        assert data["facets"][0]["values"]

    def test_facets_invalid(self) -> None:
        assert seeded_api().facets("web", kinds=("nope",)).status == STATUS_BAD_REQUEST
        assert seeded_api().handle("search.facets", {"query": 5}).status == STATUS_BAD_REQUEST


class TestSnapshotRoutes:
    def test_round_trip(self) -> None:
        instance = seeded_api()
        snapshot = instance.snapshot()
        assert snapshot.status == STATUS_OK
        payload = snapshot.data()
        assert isinstance(payload, dict)
        assert payload["revision"] == 3
        instance.delete_document("n1")
        restored = instance.restore(payload)
        assert restored.status == STATUS_OK
        data = restored.data()
        assert isinstance(data, dict)
        assert data["restored"] == 3
        assert instance.get_document("n1").status == STATUS_OK

    def test_restore_invalid(self) -> None:
        reply = api().restore({"revision": -1, "documents": []})
        assert reply.status == STATUS_UNPROCESSABLE

    def test_restore_checksum_conflict(self) -> None:
        instance = seeded_api()
        payload = instance.snapshot().data()
        assert isinstance(payload, dict)
        tampered = {**payload, "checksum": "0" * 64}
        reply = instance.restore(tampered)
        assert reply.status == STATUS_UNPROCESSABLE

    def test_validate_route(self) -> None:
        instance = seeded_api()
        reply = instance.validate()
        assert reply.status == STATUS_OK
        data = reply.data()
        assert isinstance(data, dict)
        assert data["ok"] is True
        assert data["document_count"] == 3
        assert data["issues"] == []

    def test_validate_reports_bad_configuration(self) -> None:
        from redscribe.v6.search.analysis import Analyzer
        from redscribe.v6.search.service import SearchService
        from redscribe.v6.search.types import AnalyzerConfig

        service = SearchService(analyzer=Analyzer(AnalyzerConfig(stem=False)))
        service.add_document({"id": "n1", "title": "T"})
        reply = SearchApi(service).validate()
        assert reply.status == STATUS_OK
        assert reply.data()["ok"] is True  # type: ignore[index]


class TestErrorHelpers:
    def test_api_error_from_report(self) -> None:
        instance = api()
        issues = validate_document_payload({"id": "n1"}).issues
        reply = api_error_from_report(instance, issues)
        assert reply.status == STATUS_UNPROCESSABLE
        assert reply.error()["code"] == "missing_field"
        details = reply.error()["details"]
        assert isinstance(details, dict)
        assert len(details["issues"]) == len(issues)  # type: ignore[arg-type]

    def test_api_error_from_empty_report(self) -> None:
        reply = api_error_from_report(api(), ())
        assert reply.error()["code"] == "validation_failed"

    def test_conflict_mapping_unused_but_typed(self) -> None:
        assert STATUS_CONFLICT == 409
        issue = ValidationIssue(code="x", message="y")
        assert issue.as_dict()["code"] == "x"
