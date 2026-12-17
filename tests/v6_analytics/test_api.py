"""Tests for the typed analytics API facade."""

from __future__ import annotations

import pytest

from redscribe.v6.analytics.api import (
    ROUTE_DASHBOARD_CREATE,
    ROUTE_DASHBOARD_GET,
    ROUTE_DASHBOARD_LIST,
    ROUTE_DASHBOARD_VIEW,
    ROUTE_DASHBOARD_WIDGET_ADD,
    ROUTE_DASHBOARD_WIDGET_MOVE,
    ROUTE_DASHBOARD_WIDGET_REMOVE,
    ROUTE_GOAL_DELETE,
    ROUTE_GOAL_EVALUATE,
    ROUTE_GOAL_LIST,
    ROUTE_GOAL_SET,
    ROUTE_HEALTH,
    ROUTE_RESTORE,
    ROUTE_SERIES_AGGREGATE,
    ROUTE_SERIES_BUCKET,
    ROUTE_SERIES_DELETE,
    ROUTE_SERIES_EXPORT,
    ROUTE_SERIES_GROUP,
    ROUTE_SERIES_LIST,
    ROUTE_SERIES_PUT,
    ROUTE_SERIES_RECORD,
    ROUTE_SERIES_STATS,
    ROUTE_SNAPSHOT,
    ROUTE_SUMMARIES,
    ROUTE_VALIDATE,
    STATUS_BAD_REQUEST,
    STATUS_CREATED,
    STATUS_NOT_FOUND,
    STATUS_OK,
    STATUS_UNPROCESSABLE,
    AnalyticsApi,
    ApiReply,
    api_error_from_report,
    create_api,
    etag_for,
    reply_payload,
    route_names,
)
from redscribe.v6.analytics.service import create_service
from redscribe.v6.analytics.validation import validate_series_payload


@pytest.fixture
def api() -> AnalyticsApi:
    return create_api(create_service(seed=True))


def data(reply: ApiReply) -> dict[str, object]:
    payload = reply.data()
    assert isinstance(payload, dict)
    return payload


class TestRoutes:
    def test_route_manifest(self, api: AnalyticsApi) -> None:
        routes = api.routes()
        assert routes == tuple(sorted(routes))
        assert ROUTE_HEALTH in routes
        assert ROUTE_DASHBOARD_VIEW in routes
        assert len(routes) == 26
        assert route_names(api) == routes
        manifest = api.describe()
        assert manifest["version"] == "6.0"
        entries = manifest["routes"]
        assert isinstance(entries, list)
        assert entries[0]["summary"] == ROUTE_SUMMARIES[entries[0]["name"]]

    def test_unknown_route(self, api: AnalyticsApi) -> None:
        reply = api.handle("analytics.nope")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "unknown_route"
        assert not reply.ok

    def test_non_mapping_payload(self, api: AnalyticsApi) -> None:
        reply = api.handle(ROUTE_HEALTH, ["nope"])
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"

    def test_request_ids_are_monotonic(self, api: AnalyticsApi) -> None:
        first = api.health()
        second = api.health()
        assert first.request_id == "req-000001"
        assert second.request_id == "req-000002"
        third = api.handle(ROUTE_HEALTH, request_id="req-000010")
        assert third.request_id == "req-000010"
        fourth = api.health()
        assert fourth.request_id == "req-000011"

    def test_success_envelope(self, api: AnalyticsApi) -> None:
        reply = api.health()
        assert reply.status == STATUS_OK
        assert reply.ok
        assert reply.etag.startswith('W/"')
        assert reply.as_dict()["status"] == STATUS_OK
        body = reply.body
        meta = body["meta"]
        assert meta["version"] == "6.0"
        assert meta["page"] == 1


class TestSeriesRoutes:
    def test_list_and_get(self, api: AnalyticsApi) -> None:
        reply = api.handle(ROUTE_SERIES_LIST, {"page": 1, "per_page": 2})
        listing = reply.data()
        assert isinstance(listing, list)
        assert len(listing) == 2
        meta = reply.body["meta"]
        assert meta["total"] == 3
        assert meta["per_page"] == 2
        reply = api.series_get("findings")
        assert reply.status == STATUS_OK
        assert data(reply)["name"] == "findings"

    def test_list_filters(self, api: AnalyticsApi) -> None:
        by_unit = api.handle(ROUTE_SERIES_LIST, {"unit": "score"}).data()
        assert isinstance(by_unit, list)
        assert len(by_unit) == 1
        searched = api.handle(ROUTE_SERIES_LIST, {"query": "ticket"}).data()
        assert isinstance(searched, list)
        assert len(searched) == 1

    def test_get_missing(self, api: AnalyticsApi) -> None:
        reply = api.series_get("missing")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "not_found"

    def test_put(self) -> None:
        api = create_api()
        reply = api.handle(
            ROUTE_SERIES_PUT,
            {
                "series": {
                    "name": "latency",
                    "unit": "seconds",
                    "samples": [{"sequence": 0, "value": 1}],
                }
            },
        )
        assert reply.status == STATUS_CREATED
        assert data(reply)["revision"] == 1
        direct = api.handle(
            ROUTE_SERIES_PUT,
            {"name": "direct", "samples": [{"sequence": 0, "value": 2}]},
        )
        assert direct.status == STATUS_CREATED

    def test_put_invalid(self, api: AnalyticsApi) -> None:
        reply = api.handle(ROUTE_SERIES_PUT, {"series": {"name": "Bad Name"}})
        assert reply.status == STATUS_UNPROCESSABLE
        bad_payload = api.handle(ROUTE_SERIES_PUT, {"series": "nope"})
        assert bad_payload.status == STATUS_BAD_REQUEST

    def test_delete(self, api: AnalyticsApi) -> None:
        reply = api.handle(ROUTE_SERIES_DELETE, {"name": "tickets"})
        assert reply.status == STATUS_OK
        assert data(reply)["deleted"] is True
        missing = api.handle(ROUTE_SERIES_DELETE, {"name": "tickets"})
        assert missing.status == STATUS_NOT_FOUND

    def test_record(self, api: AnalyticsApi) -> None:
        reply = api.handle(
            ROUTE_SERIES_RECORD,
            {"name": "tickets", "value": 4, "date": "2026-01-20"},
        )
        assert reply.status == STATUS_OK
        assert data(reply)["samples"][-1]["value"] == 4
        invalid = api.handle(ROUTE_SERIES_RECORD, {"name": "tickets", "value": True})
        assert invalid.status == STATUS_BAD_REQUEST
        missing = api.handle(ROUTE_SERIES_RECORD, {"name": "missing", "value": 1})
        assert missing.status == STATUS_NOT_FOUND
        dimensions = api.handle(
            ROUTE_SERIES_RECORD,
            {"name": "tickets", "value": 1, "dimensions": "nope"},
        )
        assert dimensions.status == STATUS_BAD_REQUEST

    def test_stats(self, api: AnalyticsApi) -> None:
        reply = api.handle(ROUTE_SERIES_STATS, {"name": "findings"})
        payload = data(reply)
        assert payload["series"] == "findings"
        assert payload["unit"] == "count"
        assert payload["count"] == 6
        assert payload["p90"] > payload["p50"]

    def test_aggregate(self, api: AnalyticsApi) -> None:
        reply = api.series_aggregate("findings", "median")
        assert data(reply)["value"] == 4.5
        moving = api.handle(
            ROUTE_SERIES_AGGREGATE,
            {"name": "findings", "kind": "moving-average", "window": 2},
        )
        assert len(data(moving)["points"]) == 5

    def test_aggregate_invalid(self, api: AnalyticsApi) -> None:
        reply = api.handle(ROUTE_SERIES_AGGREGATE, {"name": "findings", "kind": "mode"})
        assert reply.status == STATUS_UNPROCESSABLE
        reply = api.handle(ROUTE_SERIES_AGGREGATE, {"name": "findings", "window": 0})
        assert reply.status == STATUS_BAD_REQUEST

    def test_group(self, api: AnalyticsApi) -> None:
        reply = api.handle(
            ROUTE_SERIES_GROUP,
            {"name": "findings", "dimension": "severity"},
        )
        groups = data(reply)["groups"]
        assert [entry["value"] for entry in groups] == ["high", "low", "medium"]
        missing = api.handle(ROUTE_SERIES_GROUP, {"name": "findings"})
        assert missing.status == STATUS_BAD_REQUEST

    def test_bucket(self, api: AnalyticsApi) -> None:
        reply = api.handle(
            ROUTE_SERIES_BUCKET,
            {
                "name": "findings",
                "granularity": "day",
                "start": "2026-01-05",
                "end": "2026-01-07",
            },
        )
        payload = data(reply)
        assert payload["count"] == 3
        assert payload["total"] == 12
        assert [bucket["filled"] for bucket in payload["buckets"]] == [
            False,
            False,
            False,
        ]
        invalid = api.handle(
            ROUTE_SERIES_BUCKET,
            {"name": "findings", "start": "bad"},
        )
        assert invalid.status == STATUS_UNPROCESSABLE

    def test_export(self, api: AnalyticsApi) -> None:
        reply = api.handle(
            ROUTE_SERIES_EXPORT,
            {"name": "findings", "format": "csv"},
        )
        payload = data(reply)
        assert payload["format"] == "csv"
        assert payload["lines"] == 7
        assert payload["bytes"] == len(str(payload["content"]).encode())
        invalid = api.handle(
            ROUTE_SERIES_EXPORT,
            {"name": "findings", "format": "xml"},
        )
        assert invalid.status == STATUS_UNPROCESSABLE


class TestGoalRoutes:
    def test_list(self, api: AnalyticsApi) -> None:
        reply = api.handle(ROUTE_GOAL_LIST)
        payload = reply.data()
        assert isinstance(payload, list)
        assert len(payload) == 2
        assert payload[0]["id"] == "close-tickets"
        assert reply.body["meta"]["total"] == 2

    def test_set(self, api: AnalyticsApi) -> None:
        reply = api.handle(
            ROUTE_GOAL_SET,
            {"goal": {"id": "new-goal", "metric": "cvss", "target": 7}},
        )
        assert reply.status == STATUS_OK
        assert data(reply)["id"] == "new-goal"
        invalid = api.handle(ROUTE_GOAL_SET, {"goal": {"id": "Bad Id"}})
        assert invalid.status == STATUS_UNPROCESSABLE

    def test_evaluate(self, api: AnalyticsApi) -> None:
        payload = data(api.handle(ROUTE_GOAL_EVALUATE, {"id": "close-tickets"}))
        assert payload["status"] == "at-risk"
        missing = api.handle(ROUTE_GOAL_EVALUATE, {"id": "missing"})
        assert missing.status == STATUS_NOT_FOUND

    def test_delete(self, api: AnalyticsApi) -> None:
        assert api.handle(ROUTE_GOAL_DELETE, {"id": "triage-all"}).status == STATUS_OK
        assert api.handle(ROUTE_GOAL_DELETE, {"id": "triage-all"}).status == STATUS_NOT_FOUND


class TestDashboardRoutes:
    def test_list_and_get(self, api: AnalyticsApi) -> None:
        listing = api.handle(ROUTE_DASHBOARD_LIST).data()
        assert isinstance(listing, list)
        assert len(listing) == 1
        reply = api.handle(ROUTE_DASHBOARD_GET, {"id": "security-overview"})
        assert data(reply)["title"] == "Security overview"
        assert api.handle(ROUTE_DASHBOARD_GET, {"id": "missing"}).status == STATUS_NOT_FOUND

    def test_create(self) -> None:
        api = create_api()
        reply = api.handle(
            ROUTE_DASHBOARD_CREATE,
            {
                "id": "main",
                "title": "Main",
                "columns": 2,
                "widgets": [{"id": "w1", "title": "W", "metric": "latency"}],
            },
        )
        assert reply.status == STATUS_CREATED
        assert data(reply)["id"] == "main"
        invalid = api.handle(ROUTE_DASHBOARD_CREATE, {"id": "main", "title": ""})
        assert invalid.status == STATUS_UNPROCESSABLE
        bad_widgets = api.handle(
            ROUTE_DASHBOARD_CREATE,
            {"id": "main", "title": "Main", "widgets": "nope"},
        )
        assert bad_widgets.status == STATUS_BAD_REQUEST

    def test_widget_lifecycle(self) -> None:
        api = create_api()
        api.handle(ROUTE_DASHBOARD_CREATE, {"id": "main", "title": "Main"})
        added = api.handle(
            ROUTE_DASHBOARD_WIDGET_ADD,
            {
                "id": "main",
                "widget": {"id": "w1", "title": "W", "metric": "latency"},
            },
        )
        assert len(data(added)["widgets"]) == 1
        moved = api.handle(
            ROUTE_DASHBOARD_WIDGET_MOVE,
            {"id": "main", "widget": "w1", "row": 1, "column": 0},
        )
        assert data(moved)["widgets"][0]["row"] == 1
        removed = api.handle(
            ROUTE_DASHBOARD_WIDGET_REMOVE,
            {"id": "main", "widget": "w1"},
        )
        assert data(removed)["widgets"] == []
        missing = api.handle(
            ROUTE_DASHBOARD_WIDGET_ADD,
            {"id": "main", "widget": {"id": "w2", "title": "W", "metric": "latency"}},
        )
        assert missing.status == STATUS_OK
        no_widget = api.handle(ROUTE_DASHBOARD_WIDGET_ADD, {"id": "main"})
        assert no_widget.status == STATUS_BAD_REQUEST
        no_id = api.handle(ROUTE_DASHBOARD_WIDGET_MOVE, {"id": "main", "widget": ""})
        assert no_id.status == STATUS_BAD_REQUEST

    def test_view(self, api: AnalyticsApi) -> None:
        payload = data(api.handle(ROUTE_DASHBOARD_VIEW, {"id": "security-overview"}))
        assert payload["rows"] == 2
        assert len(payload["widgets"]) == 4
        assert payload["checksum"]
        assert api.handle(ROUTE_DASHBOARD_VIEW, {"id": "missing"}).status == STATUS_NOT_FOUND


class TestSnapshotRoutes:
    def test_snapshot_and_restore(self, api: AnalyticsApi) -> None:
        snapshot = data(api.handle(ROUTE_SNAPSHOT))
        assert snapshot["checksum"]
        other = create_api()
        reply = other.handle(ROUTE_RESTORE, {"snapshot": snapshot})
        assert reply.status == STATUS_OK
        assert data(reply)["restored"] is True
        restored = data(other.handle(ROUTE_SNAPSHOT))
        assert restored["series"]["checksum"] == snapshot["series"]["checksum"]
        assert restored["dashboards"]["checksum"] == snapshot["dashboards"]["checksum"]
        assert restored["goals"] == snapshot["goals"]

    def test_restore_invalid(self, api: AnalyticsApi) -> None:
        reply = api.handle(ROUTE_RESTORE, {"snapshot": {"series": "nope"}})
        assert reply.status == STATUS_UNPROCESSABLE

    def test_validate(self, api: AnalyticsApi) -> None:
        payload = data(api.handle(ROUTE_VALIDATE))
        assert payload["ok"] is True
        assert payload["errors"] == 0


class TestHelpers:
    def test_etag_for(self) -> None:
        assert etag_for({"a": 1}) == etag_for({"a": 1})
        assert etag_for({"a": 1}) != etag_for({"a": 2})
        assert etag_for({"a": 1}).startswith('W/"')

    def test_reply_payload(self) -> None:
        assert reply_payload(ApiReply(status=200, body={"data": {"a": 1}})) == {"a": 1}
        assert reply_payload(ApiReply(status=400, body={})) == {}

    def test_error_reply_details(self) -> None:
        api = create_api()
        reply = api.error_reply(
            code="invalid_request",
            message="Bad",
            status=STATUS_BAD_REQUEST,
            details={"field": "name"},
            path="series.name",
        )
        error = reply.error()
        assert error["details"]["field"] == "name"
        assert error["details"]["path"] == "series.name"

    def test_api_error_from_report(self) -> None:
        api = create_api()
        report = validate_series_payload({"name": "Bad Name"})
        reply = api_error_from_report(api, report, status=STATUS_UNPROCESSABLE)
        assert reply.status == STATUS_UNPROCESSABLE
        assert reply.error()["code"] == "invalid_name"
        assert reply.error()["details"]["issues"]
        empty = api_error_from_report(api, validate_series_payload({"name": "ok"}))
        assert empty.error()["code"] == "validation_failed"
