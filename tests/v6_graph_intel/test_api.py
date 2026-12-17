"""Tests for the graph API envelope facade."""

from __future__ import annotations

from typing import Any

import pytest

from redscribe.v6.graph_intel.api import (
    ROUTE_ANALYZE,
    ROUTE_CREATE,
    ROUTE_FILTER,
    ROUTE_GET,
    ROUTE_HEALTH,
    ROUTE_IMPORT,
    ROUTE_LAYOUT,
    ROUTE_RANKING,
    ROUTE_SUBGRAPH,
    ROUTE_VALIDATE,
    GraphApi,
    GraphApiError,
    graph_reply_json,
    index_summary,
)
from redscribe.v6.graph_intel.service import GraphService
from redscribe.v6.graph_intel.types import GraphDocument, GraphEdge, GraphNode


def payload(graph_id: str = "g1") -> dict[str, Any]:
    return {
        "id": graph_id,
        "title": "Test graph",
        "nodes": [
            {"id": "a", "kind": "host", "label": "Host A"},
            {"id": "b", "kind": "service"},
            {"id": "c", "kind": "user"},
        ],
        "edges": [
            {"source": "a", "target": "b", "relation": "exposes", "weight": 2.0},
            {"source": "b", "target": "c", "relation": "owns", "weight": 1.0},
        ],
    }


def document() -> GraphDocument:
    return GraphDocument(
        id="g1",
        nodes=(GraphNode(id="a"), GraphNode(id="b", kind="user")),
        edges=(GraphEdge(source="a", target="b", relation="owns"),),
    )


@pytest.fixture
def api() -> GraphApi:
    service = GraphService()
    service.put(document())
    return GraphApi(service)


class TestManifest:
    def test_routes(self, api: GraphApi) -> None:
        routes = api.routes()
        assert routes == tuple(sorted(routes))
        assert ROUTE_HEALTH in routes
        assert ROUTE_IMPORT in routes
        assert len(routes) == 17

    def test_describe(self, api: GraphApi) -> None:
        described = api.describe()
        assert described["version"] == "6.0"
        entries = described["routes"]
        assert isinstance(entries, list)
        assert entries[0]["name"] == ROUTE_ANALYZE  # type: ignore[index]

    def test_request_ids_are_monotonic(self, api: GraphApi) -> None:
        first = api.handle(ROUTE_HEALTH)
        second = api.handle(ROUTE_HEALTH)
        assert first.request_id == "req-000001"
        assert second.request_id == "req-000002"
        third = api.handle(ROUTE_HEALTH, request_id="req-000010")
        assert third.request_id == "req-000010"
        assert api.handle(ROUTE_HEALTH).request_id == "req-000011"


class TestHealth:
    def test_health(self, api: GraphApi) -> None:
        reply = api.health()
        assert reply.ok
        assert reply.status == 200
        data = reply.data()
        assert data["status"] == "ok"
        assert data["graphs"] == 1
        assert data["routes"] == 17
        assert reply.etag.startswith('W/"')

    def test_envelope_shape(self, api: GraphApi) -> None:
        body = api.health().body
        assert set(body) == {"data", "meta"}
        meta = body["meta"]
        assert meta["version"] == "6.0"
        assert meta["request_id"] == "req-000001"


class TestCreateAndRead:
    def test_create(self, api: GraphApi) -> None:
        reply = api.create(payload("g2"))
        assert reply.status == 201
        data = reply.data()
        assert data["id"] == "g2"
        assert data["revision"] == 1
        assert len(data["nodes"]) == 3

    def test_create_validates(self, api: GraphApi) -> None:
        broken = payload()
        broken["edges"] = [{"source": "a", "target": "missing"}]
        reply = api.create(broken)
        assert reply.status == 422
        error = reply.error()
        assert error["code"] == "validation_failed"
        issues = error["details"]["issues"]
        assert any(item["code"] == "dangling_target" for item in issues)

    def test_create_rejects_non_mapping(self, api: GraphApi) -> None:
        reply = api.handle(ROUTE_CREATE, {"graph": 3})
        assert reply.status == 400
        assert reply.error()["code"] == "invalid_request"

    def test_get(self, api: GraphApi) -> None:
        reply = api.get("g1")
        assert reply.ok
        assert reply.data()["id"] == "g1"

    def test_get_missing(self, api: GraphApi) -> None:
        reply = api.get("missing")
        assert reply.status == 404
        assert reply.error()["code"] == "not_found"

    def test_list_pagination(self, api: GraphApi) -> None:
        api.create(payload("g2"))
        reply = api.list_graphs(page=1, per_page=1)
        assert reply.ok
        assert len(reply.data()) == 1
        meta = reply.body["meta"]
        assert meta["page"] == 1
        assert meta["per_page"] == 1
        assert meta["total"] == 2

    def test_delete(self, api: GraphApi) -> None:
        assert api.delete("g1").data() == {"id": "g1", "deleted": True}
        reply = api.delete("g1")
        assert reply.status == 404


class TestAnalysisRoutes:
    def test_validate(self, api: GraphApi) -> None:
        reply = api.validate("g1")
        assert reply.ok
        assert reply.data()["ok"] is True

    def test_validate_with_options(self, api: GraphApi) -> None:
        reply = api.validate("g1", {"self_loop_policy": "reject", "require_connected": True})
        assert reply.ok

    def test_validate_bad_options(self, api: GraphApi) -> None:
        reply = api.handle(ROUTE_VALIDATE, {"id": "g1", "options": 3})
        assert reply.status == 400

    def test_analyze(self, api: GraphApi) -> None:
        reply = api.analyze("g1")
        assert reply.ok
        assert reply.data()["graph_id"] == "g1"
        assert reply.data()["stats"]["node_count"] == 2

    def test_path(self, api: GraphApi) -> None:
        reply = api.path("g1", "a", "b")
        assert reply.ok
        assert reply.data()["path"] == ["a", "b"]
        missing = api.path("g1", "b", "a")
        assert missing.ok
        assert missing.data()["found"] is False

    def test_cycles(self, api: GraphApi) -> None:
        reply = api.cycles("g1")
        assert reply.ok
        assert reply.data()["count"] == 0

    def test_components(self, api: GraphApi) -> None:
        reply = api.components("g1")
        assert reply.data()["count"] == 1

    def test_ranking(self, api: GraphApi) -> None:
        reply = api.ranking("g1", limit=1)
        assert reply.ok
        assert reply.data()["count"] == 1
        assert reply.data()["ranking"][0]["rank"] == 1  # type: ignore[index]

    def test_bad_limit(self, api: GraphApi) -> None:
        reply = api.handle(ROUTE_RANKING, {"id": "g1", "limit": 0})
        assert reply.status == 400


class TestGraphRoutes:
    def test_filter(self, api: GraphApi) -> None:
        reply = api.filter_graph("g1", {"kinds": ["user"]})
        assert reply.ok
        assert len(reply.data()["nodes"]) == 1

    def test_filter_invalid(self, api: GraphApi) -> None:
        reply = api.handle(ROUTE_FILTER, {"id": "g1", "filter": {"kinds": ["wizard"]}})
        assert reply.status == 400
        assert reply.error()["code"] == "invalid_filter"

    def test_filter_non_mapping(self, api: GraphApi) -> None:
        assert api.handle(ROUTE_FILTER, {"id": "g1", "filter": 3}).status == 400

    def test_subgraph(self, api: GraphApi) -> None:
        reply = api.subgraph("g1", ["a"], radius=1)
        assert reply.ok
        assert len(reply.data()["nodes"]) == 2

    def test_subgraph_invalid(self, api: GraphApi) -> None:
        assert api.handle(ROUTE_SUBGRAPH, {"id": "g1", "nodes": "a"}).status == 400
        assert api.handle(ROUTE_SUBGRAPH, {"id": "g1", "nodes": ["a"], "radius": -1}).status == 400

    def test_layout(self, api: GraphApi) -> None:
        reply = api.layout("g1")
        assert reply.ok
        assert reply.data()["levels"] == 2
        horizontal = api.layout("g1", {"direction": "horizontal"})
        assert horizontal.data()["direction"] == "horizontal"

    def test_layout_invalid(self, api: GraphApi) -> None:
        reply = api.handle(ROUTE_LAYOUT, {"id": "g1", "options": {"direction": "diagonal"}})
        assert reply.status == 400
        assert reply.error()["code"] == "invalid_layout"

    def test_neighbors(self, api: GraphApi) -> None:
        reply = api.neighbors("g1", "a")
        assert reply.data()["outgoing"] == ["b"]
        incoming = api.neighbors("g1", "b", direction="in")
        assert incoming.data()["incoming"] == ["a"]

    def test_neighbors_unknown_node(self, api: GraphApi) -> None:
        reply = api.neighbors("g1", "ghost")
        assert reply.status == 404


class TestExportImport:
    def test_export(self, api: GraphApi) -> None:
        reply = api.export("g1")
        assert reply.ok
        data = reply.data()
        assert data["id"] == "g1"
        assert data["text"].startswith('{"edges"')
        assert len(data["checksum"]) == 64

    def test_import(self, api: GraphApi) -> None:
        exported = api.export("g1").data()
        reply = api.import_text(exported["text"])
        assert reply.status == 201
        assert reply.data()["revision"] == 2

    def test_import_invalid(self, api: GraphApi) -> None:
        assert api.import_text("{").status == 409
        assert api.import_text("").status == 400


class TestErrors:
    def test_unknown_route(self, api: GraphApi) -> None:
        reply = api.handle("graph.nope")
        assert reply.status == 404
        assert reply.error()["code"] == "unknown_route"

    def test_payload_must_be_mapping(self, api: GraphApi) -> None:
        reply = api.handle(ROUTE_HEALTH, [1, 2])
        assert reply.status == 400
        assert reply.error()["code"] == "invalid_request"

    def test_missing_text_field(self, api: GraphApi) -> None:
        reply = api.handle(ROUTE_GET, {})
        assert reply.status == 400

    def test_error_reply_has_meta(self, api: GraphApi) -> None:
        reply = api.get("missing")
        assert set(reply.body) == {"error", "meta"}
        assert reply.body["meta"]["request_id"] == "req-000001"

    def test_error_reply_with_path(self, api: GraphApi) -> None:
        reply = api.error_reply(code="bad", message="Bad", status=400, path="a.b")
        assert reply.error()["details"]["path"] == "a.b"

    def test_api_error_model(self) -> None:
        error = GraphApiError("bad", "Bad request", status=422, details={"x": 1})
        assert error.as_dict()["status"] == 422
        assert error.as_dict()["details"] == {"x": 1}

    def test_etag_is_content_addressed(self, api: GraphApi) -> None:
        first = api.get("g1")
        second = api.get("g1")
        assert first.etag == second.etag
        assert first.request_id != second.request_id


class TestHelpers:
    def test_graph_reply_json(self, api: GraphApi) -> None:
        text = graph_reply_json(api.health())
        assert text.startswith('{"data"')

    def test_index_summary(self, api: GraphApi) -> None:
        summary = index_summary(api.service.index("g1"))
        assert summary["graph_id"] == "g1"
        assert summary["nodes"] == 2
        assert summary["edges"] == 1
