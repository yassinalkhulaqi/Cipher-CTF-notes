"""Tests for the query-language API router and envelopes."""

from __future__ import annotations

import pytest

from redscribe.v6.query_lang.api import (
    ROUTE_CLUSTER,
    ROUTE_EXECUTE,
    ROUTE_FACETS,
    ROUTE_HEALTH,
    ROUTE_HISTORY,
    ROUTE_PARSE,
    ROUTE_SAVED_DELETE,
    ROUTE_SAVED_LIST,
    ROUTE_SAVED_PIN,
    ROUTE_SAVED_RUN,
    ROUTE_SAVED_SAVE,
    ROUTE_SAVED_UPDATE,
    ROUTE_SUGGEST,
    ROUTE_SUMMARIES,
    ROUTE_VALIDATE,
    ROUTE_VOCABULARY_LIST,
    ROUTE_VOCABULARY_SET,
    STATUS_BAD_REQUEST,
    STATUS_CONFLICT,
    STATUS_CREATED,
    STATUS_NOT_FOUND,
    STATUS_OK,
    STATUS_UNPROCESSABLE,
    QueryApi,
)
from redscribe.v6.query_lang.service import QueryService

RECORDS = [
    {"title": "SQL injection", "tag": "web", "score": 9},
    {"title": "XSS", "tag": "web", "score": 4},
    {"title": "RSA", "tag": "crypto", "score": 7},
    {"title": "Untitled"},
]


@pytest.fixture
def api() -> QueryApi:
    return QueryApi(QueryService())


class TestRouting:
    def test_routes_and_manifest(self, api: QueryApi) -> None:
        routes = api.routes()
        assert routes == tuple(sorted(routes))
        assert ROUTE_PARSE in routes
        assert len(routes) == 16
        manifest = api.describe()
        assert manifest["version"] == "6.0"
        entries = manifest["routes"]
        assert isinstance(entries, list)
        assert entries[0]["name"] == routes[0]
        assert ROUTE_SUMMARIES[ROUTE_PARSE] in {entry["summary"] for entry in entries}

    def test_unknown_route(self, api: QueryApi) -> None:
        reply = api.handle("query.nope")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "unknown_route"

    def test_payload_must_be_mapping(self, api: QueryApi) -> None:
        reply = api.handle(ROUTE_PARSE, [1])  # type: ignore[arg-type]
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"

    def test_monotonic_request_ids(self, api: QueryApi) -> None:
        first = api.parse("a = 1")
        second = api.parse("a = 2")
        assert first.request_id == "req-000001"
        assert second.request_id == "req-000002"
        explicit = api.handle(ROUTE_PARSE, {"query": "a = 3"}, request_id="req-000010")
        assert explicit.request_id == "req-000010"
        assert api.parse("a = 4").request_id == "req-000011"

    def test_success_envelope(self, api: QueryApi) -> None:
        reply = api.parse("a = 1")
        assert reply.status == STATUS_OK
        assert reply.ok
        data = reply.data()
        assert isinstance(data, dict)
        assert data["term_count"] == 1
        body = reply.body
        meta = body["meta"]
        assert isinstance(meta, dict)
        assert meta["version"] == "6.0"
        assert len(reply.etag) == 64
        again = api.parse("a = 1")
        assert again.etag == reply.etag

    def test_explicit_request_id_only(self, api: QueryApi) -> None:
        reply = api.handle(ROUTE_PARSE, {"query": "a = 1"}, request_id="custom")
        assert reply.request_id == "custom"


class TestErrorMapping:
    def test_parse_error(self, api: QueryApi) -> None:
        reply = api.parse("status =")
        assert reply.status == STATUS_BAD_REQUEST
        error = reply.error()
        assert error["code"] == "expected_value"
        details = error["details"]
        assert isinstance(details, dict)
        assert details["position"] == 8
        assert details["path"] == "query"

    def test_validation_error(self, api: QueryApi) -> None:
        reply = api.execute("a = 1", [{"a": ["nested"]}])  # type: ignore[list-item]
        assert reply.status == STATUS_UNPROCESSABLE
        error = reply.error()
        assert error["code"] == "validation_failed"
        details = error["details"]
        assert isinstance(details, dict)
        assert details["issues"][0]["path"] == "records[0].a"

    def test_missing_resource(self, api: QueryApi) -> None:
        reply = api.saved_delete(99)
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "not_found"

    def test_conflict(self, api: QueryApi) -> None:
        assert api.saved_save("Web", "tag = web").status == STATUS_CREATED
        duplicate = api.saved_save("web", "tag = crypto")
        assert duplicate.status == STATUS_CONFLICT
        assert duplicate.error()["code"] == "conflict"

    def test_invalid_request(self, api: QueryApi) -> None:
        reply = api.cluster("tag = web", RECORDS, "")
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"


class TestQueryRoutes:
    def test_execute(self, api: QueryApi) -> None:
        reply = api.execute(
            "tag = web",
            RECORDS,
            facet_fields=("tag",),
            cluster_field="tag",
        )
        assert reply.status == STATUS_OK
        data = reply.data()
        assert isinstance(data, dict)
        result = data["result"]
        assert result["total"] == 2
        assert data["facets"][0]["field"] == "tag"
        assert data["clusters"]["clusters"][0]["key"] == "web"
        assert api.service.history() == ("tag = web",)

    def test_facets(self, api: QueryApi) -> None:
        reply = api.facets("score > 3", RECORDS, ("tag",))
        data = reply.data()
        assert isinstance(data, dict)
        facet = data["facets"][0]
        assert facet["values"][0] == {"value": "web", "count": 2}

    def test_cluster(self, api: QueryApi) -> None:
        reply = api.cluster("score > 3", RECORDS, "tag")
        data = reply.data()
        assert isinstance(data, dict)
        assert data["clusters"]["distinct"] == 2

    def test_suggest(self, api: QueryApi) -> None:
        api.vocabulary_set("tag", ["web", "crypto"])
        reply = api.suggest("we")
        data = reply.data()
        assert isinstance(data, dict)
        assert data["prefix"] == "we"
        assert data["suggestions"][0]["value"] == "web"

    def test_suggest_rejects_bad_prefix(self, api: QueryApi) -> None:
        reply = api.handle(ROUTE_SUGGEST, {"prefix": 1})
        assert reply.status == STATUS_BAD_REQUEST

    def test_validate_route_always_succeeds(self, api: QueryApi) -> None:
        good = api.validate("a = 1")
        assert good.status == STATUS_OK
        bad = api.validate("a =")
        assert bad.status == STATUS_OK
        data = bad.data()
        assert isinstance(data, dict)
        assert data["ok"] is False
        assert data["issues"][0]["code"] == "expected_value"


class TestSavedRoutes:
    def test_lifecycle(self, api: QueryApi) -> None:
        empty = api.saved_list()
        assert empty.data() == []
        assert empty.body["meta"]["total"] == 0  # type: ignore[index]

        created = api.saved_save("Web", "tag = web", pinned=True)
        assert created.status == STATUS_CREATED
        saved = created.data()
        assert isinstance(saved, dict)
        assert saved["id"] == 1
        assert saved["pinned"] is True

        listed = api.saved_list()
        assert len(listed.data()) == 1  # type: ignore[arg-type]

        updated = api.saved_update(1, {"name": "Webs"})
        assert updated.data()["name"] == "Webs"  # type: ignore[index]

        pinned = api.saved_pin(1)
        assert pinned.data()["pinned"] is False  # type: ignore[index]

        run = api.saved_run(1, RECORDS, cluster_field="tag")
        assert run.data()["result"]["total"] == 2  # type: ignore[index]

        deleted = api.saved_delete(1)
        assert deleted.data() == {"id": 1, "deleted": True}
        assert api.saved_delete(1).status == STATUS_NOT_FOUND

    def test_pagination_metadata(self, api: QueryApi) -> None:
        for index in range(3):
            api.saved_save(f"q{index}", "a = 1")
        reply = api.saved_list(page=2, per_page=2)
        assert len(reply.data()) == 1  # type: ignore[arg-type]
        meta = reply.body["meta"]
        assert isinstance(meta, dict)
        assert (meta["page"], meta["per_page"], meta["total"]) == (2, 2, 3)

    def test_update_validation(self, api: QueryApi) -> None:
        api.saved_save("Web", "tag = web")
        reply = api.saved_update(1, {"query": "tag ="})
        assert reply.status == STATUS_UNPROCESSABLE
        assert reply.error()["code"] == "validation_failed"
        bad_patch = api.handle(ROUTE_SAVED_UPDATE, {"id": 1, "patch": []})
        assert bad_patch.status == STATUS_BAD_REQUEST

    def test_pin_with_explicit_value(self, api: QueryApi) -> None:
        api.saved_save("Web", "tag = web")
        reply = api.saved_pin(1, True)
        assert reply.data()["pinned"] is True  # type: ignore[index]
        bad = api.handle(ROUTE_SAVED_PIN, {"id": 1, "pinned": "yes"})
        assert bad.status == STATUS_BAD_REQUEST

    def test_saved_run_unknown(self, api: QueryApi) -> None:
        reply = api.saved_run(9, RECORDS)
        assert reply.status == STATUS_NOT_FOUND


class TestVocabularyAndHistory:
    def test_vocabulary_routes(self, api: QueryApi) -> None:
        empty = api.vocabulary_list()
        assert empty.data() == {"fields": {}}
        stored = api.vocabulary_set("tag", ["web", "crypto"])
        assert stored.data() == {"field": "tag", "values": ["crypto", "web"]}
        listed = api.vocabulary_list()
        assert listed.data() == {"fields": {"tag": ["crypto", "web"]}}
        bad = api.vocabulary_set("bad field", ["x"])
        assert bad.status == STATUS_BAD_REQUEST
        bad_values = api.handle(ROUTE_VOCABULARY_SET, {"field": "tag", "values": [1]})
        assert bad_values.status == STATUS_BAD_REQUEST

    def test_history_route(self, api: QueryApi) -> None:
        api.execute("tag = web", RECORDS)
        api.execute("score > 3", RECORDS)
        reply = api.history()
        data = reply.data()
        assert isinstance(data, dict)
        assert data["history"] == ["tag = web", "score > 3"]
        assert data["recent"] == ["score > 3", "tag = web"]
        limited = api.handle(ROUTE_HISTORY, {"limit": 1})
        assert limited.data()["recent"] == ["score > 3"]  # type: ignore[index]

    def test_health_route(self, api: QueryApi) -> None:
        reply = api.health()
        assert reply.status == STATUS_OK
        data = reply.data()
        assert isinstance(data, dict)
        assert data["status"] == "ok"


class TestRouterInternals:
    """Guard the route constants against accidental drift."""

    def test_route_constants_are_unique(self) -> None:
        routes = [
            ROUTE_PARSE,
            ROUTE_EXECUTE,
            ROUTE_FACETS,
            ROUTE_CLUSTER,
            ROUTE_SUGGEST,
            ROUTE_SAVED_LIST,
            ROUTE_SAVED_SAVE,
            ROUTE_SAVED_UPDATE,
            ROUTE_SAVED_DELETE,
            ROUTE_SAVED_PIN,
            ROUTE_SAVED_RUN,
            ROUTE_VOCABULARY_LIST,
            ROUTE_VOCABULARY_SET,
            ROUTE_HISTORY,
            ROUTE_HEALTH,
            ROUTE_VALIDATE,
        ]
        assert len(set(routes)) == 16
        assert set(routes) == set(ROUTE_SUMMARIES)
