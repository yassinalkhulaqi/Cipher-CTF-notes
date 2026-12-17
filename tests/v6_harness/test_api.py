"""Tests for the typed testing-harness API facade."""

from __future__ import annotations

from typing import Any

import pytest

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.harness.api import (
    ROUTE_COVERAGE_BUDGET,
    ROUTE_FIXTURE_BUILD,
    ROUTE_FIXTURE_CREATE,
    ROUTE_FIXTURE_LIST,
    ROUTE_GOLDEN_CHECK,
    ROUTE_GOLDEN_LIST,
    ROUTE_GOLDEN_UPDATE,
    ROUTE_HEALTH,
    ROUTE_HISTORY,
    ROUTE_PROPERTY_REGISTER,
    ROUTE_PROPERTY_RUN,
    ROUTE_REPORT_RENDER,
    ROUTE_REPORT_SUMMARY,
    ROUTE_SNAPSHOT_APPROVE,
    ROUTE_SNAPSHOT_ASSERT,
    ROUTE_SNAPSHOT_PENDING,
    ROUTE_SUITE_LIST,
    ROUTE_SUITE_REGISTER,
    ROUTE_SUITE_RUN,
    ROUTE_SUMMARIES,
    ROUTE_VALIDATE,
    STATUS_BAD_REQUEST,
    STATUS_CONFLICT,
    STATUS_NOT_FOUND,
    STATUS_OK,
    HarnessApi,
    HarnessReply,
    api_error_from_report,
    envelope_data,
    route_names,
)
from redscribe.v6.harness.service import HarnessService, build_demo_service
from redscribe.v6.harness.types import CoverageBudget, IntRange, PropertySpec


def make_api() -> HarnessApi:
    """Build an API over the demo service."""
    return HarnessApi(build_demo_service())


class TestReply:
    def test_success_reply(self) -> None:
        api = make_api()
        reply = api.success({"answer": 42})
        assert reply.ok
        assert reply.status == STATUS_OK
        assert reply.data() == {"answer": 42}
        assert reply.error() == {}
        assert reply.request_id == "req-000001"
        assert reply.etag.startswith('W/"')
        payload = reply.as_dict()
        assert payload["status"] == STATUS_OK
        assert isinstance(payload["body"], dict)

    def test_error_reply(self) -> None:
        api = make_api()
        reply = api.error_reply(
            code="bad",
            message="Bad request",
            status=STATUS_BAD_REQUEST,
            details={"field": "x"},
            path="a.b",
        )
        assert not reply.ok
        assert reply.data() is None
        error = reply.error()
        assert error["code"] == "bad"
        assert error["message"] == "Bad request"
        assert error["details"] == {"field": "x", "path": "a.b"}
        assert reply.request_id == "req-000001"

    def test_reply_rejects_bad_values(self) -> None:
        with pytest.raises(ValueError, match="Invalid HTTP status"):
            HarnessReply(status=42)
        with pytest.raises(ValueError, match="status must be an integer"):
            HarnessReply(status="200")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="body must be a mapping"):
            HarnessReply(status=200, body=[1])  # type: ignore[arg-type]

    def test_reply_without_meta(self) -> None:
        reply = HarnessReply(status=200, body={"data": 1})
        assert reply.request_id == ""
        assert reply.etag == ""


class TestRouteManifest:
    def test_routes_are_sorted_and_summarized(self) -> None:
        api = make_api()
        routes = api.routes()
        assert routes == tuple(sorted(routes))
        assert len(routes) == 20
        assert ROUTE_HEALTH in routes
        assert ROUTE_HISTORY in routes
        assert route_names(api) == routes
        manifest = api.describe()
        assert manifest["version"] == "6.0"
        entries = manifest["routes"]
        assert isinstance(entries, list)
        assert len(entries) == 20
        for entry in entries:
            assert entry["summary"] == ROUTE_SUMMARIES[entry["name"]]


class TestRequestHandling:
    def test_request_ids_are_monotonic(self) -> None:
        api = make_api()
        first = api.health()
        second = api.health()
        assert first.request_id == "req-000001"
        assert second.request_id == "req-000002"
        explicit = api.handle(ROUTE_HEALTH, request_id="req-000042")
        assert explicit.request_id == "req-000042"
        assert api.next_request_id() == "req-000043"

    def test_unknown_route(self) -> None:
        reply = make_api().handle("missing.route")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "unknown_route"

    def test_non_mapping_payload(self) -> None:
        reply = make_api().handle(ROUTE_HEALTH, [1, 2])
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"

    def test_etag_is_stable_for_equal_data(self) -> None:
        api = make_api()
        assert api.health().etag == api.health().etag

    def test_health_route(self) -> None:
        reply = make_api().handle(ROUTE_HEALTH)
        assert reply.ok
        data = reply.data()
        assert isinstance(data, dict)
        assert data["status"] == "ok"
        assert data["version"]

    def test_validate_route(self) -> None:
        reply = make_api().handle(ROUTE_VALIDATE)
        assert reply.ok
        assert reply.data()["ok"] is True


class TestFixtureRoutes:
    def test_create_list_build(self) -> None:
        api = make_api()
        created = api.handle(
            ROUTE_FIXTURE_CREATE,
            {
                "name": "api.notes",
                "count": 2,
                "overrides": {"title": "api"},
            },
        )
        assert created.ok
        assert created.data()["name"] == "api.notes"
        listed = api.handle(ROUTE_FIXTURE_LIST)
        names = [spec["name"] for spec in listed.data()["specs"]]
        assert "api.notes" in names
        built = api.handle(ROUTE_FIXTURE_BUILD, {"name": "api.notes"})
        records = built.data()["records"]
        assert [record["id"] for record in records] == ["entity-0001", "entity-0002"]
        assert records[0]["fields"]["title"] == "api"

    def test_build_inline_spec(self) -> None:
        reply = make_api().handle(
            ROUTE_FIXTURE_BUILD,
            {"spec": {"name": "inline.events", "kind": "event", "count": 1}},
        )
        assert reply.ok
        assert reply.data()["records"][0]["id"] == "event-0001"

    def test_build_requires_name_or_spec(self) -> None:
        reply = make_api().handle(ROUTE_FIXTURE_BUILD, {})
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"

    def test_build_inline_rejects_non_mapping(self) -> None:
        reply = make_api().handle(ROUTE_FIXTURE_BUILD, {"spec": "notes"})
        assert reply.status == STATUS_BAD_REQUEST

    def test_create_validation_details(self) -> None:
        reply = make_api().handle(ROUTE_FIXTURE_CREATE, {"count": 0})
        assert reply.status == STATUS_BAD_REQUEST
        error = reply.error()
        assert error["code"] == "missing_field"
        issues = error["details"]["issues"]
        assert any(issue["path"] == "fixture.name" for issue in issues)

    def test_create_rejects_bad_payload(self) -> None:
        reply = make_api().handle(ROUTE_FIXTURE_CREATE, {"name": "notes", "count": -2})
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_range"


class TestPropertyRoutes:
    def test_register_and_run(self) -> None:
        api = make_api()
        registered = api.handle(
            ROUTE_PROPERTY_REGISTER,
            {
                "name": "api.sum",
                "target": "demo.sum",
                "generators": {"left": {"kind": "int_range", "minimum": 0, "maximum": 4}},
                "max_examples": 3,
            },
        )
        assert registered.ok
        assert registered.data()["name"] == "api.sum"
        run = api.handle(ROUTE_PROPERTY_RUN, {"name": "api.sum"})
        assert run.ok
        assert run.data()["status"] == "passed"
        assert run.data()["stats"]["examples"] == 3

    def test_run_failing_property(self) -> None:
        reply = make_api().handle(ROUTE_PROPERTY_RUN, {"name": "sum.bounded"})
        assert reply.ok
        data = reply.data()
        assert data["status"] == "failed"
        assert data["counterexample"] is not None

    def test_run_with_explicit_target(self) -> None:
        reply = make_api().handle(
            ROUTE_PROPERTY_RUN,
            {"name": "sum.bounded", "target": "demo.sum_commutes"},
        )
        assert reply.ok
        assert reply.data()["status"] == "passed"

    def test_run_unknown_property_conflicts(self) -> None:
        reply = make_api().handle(ROUTE_PROPERTY_RUN, {"name": "missing.property"})
        assert reply.status == STATUS_CONFLICT
        assert reply.error()["code"] == "conflict"

    def test_run_requires_name(self) -> None:
        reply = make_api().handle(ROUTE_PROPERTY_RUN, {})
        assert reply.status == STATUS_BAD_REQUEST

    def test_register_validation(self) -> None:
        reply = make_api().handle(ROUTE_PROPERTY_REGISTER, {"name": "bad"})
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "missing_field"


class TestGoldenRoutes:
    def test_check_update_list(self) -> None:
        api = make_api()
        payload = {"path": "reports/demo.json", "value": {"b": 2, "a": 1}}
        missing = api.handle(ROUTE_GOLDEN_CHECK, payload)
        assert missing.ok
        assert missing.data()["status"] == "missing"
        assert missing.data()["diff"]["added"] == 1
        updated = api.handle(ROUTE_GOLDEN_UPDATE, payload)
        assert updated.data()["status"] == "updated"
        matched = api.handle(ROUTE_GOLDEN_CHECK, payload)
        assert matched.data()["status"] == "match"
        listed = api.handle(ROUTE_GOLDEN_LIST)
        assert listed.data()["approved"]["reports/demo.json"] == '{"a":1,"b":2}'
        assert listed.data()["checksum"]

    def test_update_with_content(self) -> None:
        reply = make_api().handle(
            ROUTE_GOLDEN_UPDATE,
            {"path": "reports/raw.txt", "content": "hello"},
        )
        assert reply.data()["status"] == "updated"
        assert reply.data()["received"] == "hello"

    def test_invalid_path(self) -> None:
        reply = make_api().handle(ROUTE_GOLDEN_CHECK, {"path": "../escape", "value": 1})
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_path"

    def test_missing_content(self) -> None:
        reply = make_api().handle(ROUTE_GOLDEN_CHECK, {"path": "a.txt"})
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "missing_field"


class TestSnapshotRoutes:
    def test_assert_approve_pending(self) -> None:
        api = make_api()
        payload = {"path": "snapshots/demo.json", "value": {"x": 1}}
        first = api.handle(ROUTE_SNAPSHOT_ASSERT, payload)
        assert first.data()["status"] == "missing"
        approved = api.handle(ROUTE_SNAPSHOT_APPROVE, {"path": "snapshots/demo.json"})
        assert approved.data()["approved"] is True
        second = api.handle(ROUTE_SNAPSHOT_ASSERT, payload)
        assert second.data()["status"] == "approved"
        pending = api.handle(ROUTE_SNAPSHOT_PENDING)
        assert pending.data()["pending"] == []
        assert pending.data()["approved"]["snapshots/demo.json"] == '{"x":1}'

    def test_assert_changed(self) -> None:
        api = make_api()
        api.handle(ROUTE_SNAPSHOT_ASSERT, {"path": "snapshots/a.json", "value": 1})
        api.handle(ROUTE_SNAPSHOT_APPROVE, {"path": "snapshots/a.json"})
        changed = api.handle(ROUTE_SNAPSHOT_ASSERT, {"path": "snapshots/a.json", "value": 2})
        assert changed.data()["status"] == "received"
        assert changed.data()["diff"]["added"] == 1

    def test_approve_requires_path(self) -> None:
        reply = make_api().handle(ROUTE_SNAPSHOT_APPROVE, {})
        assert reply.status == STATUS_BAD_REQUEST

    def test_assert_validation(self) -> None:
        reply = make_api().handle(ROUTE_SNAPSHOT_ASSERT, {"path": "a.txt"})
        assert reply.status == STATUS_BAD_REQUEST


class TestSuiteAndReportRoutes:
    def test_register_list_run(self) -> None:
        api = make_api()
        registered = api.handle(
            ROUTE_SUITE_REGISTER,
            {
                "id": "api.extra",
                "name": "API extra",
                "cases": [{"name": "ok", "target": "demo.registry"}],
            },
        )
        assert registered.ok
        listed = api.handle(ROUTE_SUITE_LIST)
        assert "api.extra" in [suite["id"] for suite in listed.data()["suites"]]
        run = api.handle(ROUTE_SUITE_RUN, {"id": "api.extra"})
        assert run.ok
        assert run.data()["sequence"] == 1
        assert run.data()["status"] == "passed"
        assert run.data()["report"]["summary"]["cases"] == 1

    def test_register_validation(self) -> None:
        reply = make_api().handle(ROUTE_SUITE_REGISTER, {"id": "api.bad", "name": "Bad"})
        assert reply.status == STATUS_BAD_REQUEST

    def test_run_unknown_suite_conflicts(self) -> None:
        reply = make_api().handle(ROUTE_SUITE_RUN, {"id": "missing.suite"})
        assert reply.status == STATUS_CONFLICT

    def test_run_requires_id(self) -> None:
        reply = make_api().handle(ROUTE_SUITE_RUN, {})
        assert reply.status == STATUS_BAD_REQUEST

    def test_summary_and_render(self) -> None:
        api = make_api()
        api.handle(ROUTE_SUITE_RUN, {"id": "demo.smoke"})
        summary = api.handle(ROUTE_REPORT_SUMMARY)
        assert summary.data()["summary"]["cases"] == 4
        assert summary.data()["ok"] is True
        text = api.handle(ROUTE_REPORT_RENDER, {"format": "text"})
        assert text.data()["format"] == "text"
        assert "RESULT: PASS" in text.data()["text"]
        markdown = api.report_render("markdown")
        assert markdown.data()["text"].startswith("# Harness report")
        json_reply = api.report_render("json")
        assert json_reply.data()["text"].startswith("{")

    def test_render_invalid_format(self) -> None:
        reply = make_api().handle(ROUTE_REPORT_RENDER, {"format": "yaml"})
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"


class TestCoverageAndHistoryRoutes:
    def test_coverage_budget(self) -> None:
        reply = make_api().handle(
            ROUTE_COVERAGE_BUDGET,
            {
                "total_budget": 100,
                "minimum_ratio": 0.5,
                "modules": [
                    {"module": "harness.types", "total": 10, "covered": 9},
                    {"module": "harness.api", "total": 10, "covered": 1},
                ],
            },
        )
        assert reply.ok
        data = reply.data()
        assert data["covered"] == 10
        assert data["shares"][0]["module"] == "harness.types"
        assert "module harness.api ratio 0.1 is below floor" in data["violations"]

    def test_coverage_budget_invalid(self) -> None:
        reply = make_api().handle(
            ROUTE_COVERAGE_BUDGET,
            {"total_budget": 1, "modules": [{"module": "a", "total": 1, "covered": 2}]},
        )
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_range"

    def test_history(self) -> None:
        api = make_api()
        empty = api.handle(ROUTE_HISTORY)
        assert empty.data()["runs"] == []
        api.handle(ROUTE_SUITE_RUN, {"id": "demo.smoke"})
        api.handle(ROUTE_SUITE_RUN, {"id": "demo.smoke"})
        history = api.handle(ROUTE_HISTORY).data()
        assert history["sequence"] == 2
        assert [run["sequence"] for run in history["runs"]] == [1, 2]
        assert all(run["suite"] == "demo.smoke" for run in history["runs"])


class TestApiHelpers:
    def test_api_error_from_report(self) -> None:
        api = make_api()
        report = ValidationReport.of(
            [ValidationIssue(code="invalid_value", message="Bad value", path="x")]
        )
        reply = api_error_from_report(api, report)
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_value"
        assert reply.error()["details"]["issues"] == [report.issues[0].as_dict()]

    def test_api_error_from_empty_report(self) -> None:
        reply = api_error_from_report(make_api(), ValidationReport())
        assert reply.error()["code"] == "validation_failed"

    def test_envelope_data(self) -> None:
        api = make_api()
        assert envelope_data(api.success({"x": 1})) == {"x": 1}
        assert envelope_data(api.error_reply(code="e", message="m", status=400)) is None

    def test_convenience_methods(self) -> None:
        api = make_api()
        assert api.fixture_build("demo.entities").ok
        assert api.golden_check("a.txt", 1).ok
        assert api.snapshot_assert("a.txt", 1).ok
        assert api.coverage_budget({"total_budget": 1, "modules": []}).ok
        assert api.suite_register(
            {
                "id": "api.convenience",
                "name": "Convenience",
                "cases": [{"name": "ok", "target": "demo.registry"}],
            }
        ).ok
        assert api.suite_run("api.convenience").ok
        assert api.property_run("sum.commutes").ok
        assert api.fixture_create({"name": "api.convenience"}).ok
        assert api.handle(ROUTE_SUITE_LIST).ok
        assert api.handle(ROUTE_FIXTURE_LIST).ok
        assert api.handle(ROUTE_GOLDEN_LIST).ok
        assert api.handle(ROUTE_SNAPSHOT_PENDING).ok
        assert api.handle(ROUTE_REPORT_SUMMARY).ok

    def test_service_reuse(self) -> None:
        service = HarnessService()
        api = HarnessApi(service)
        reply = api.handle(ROUTE_HEALTH)
        assert reply.data()["suites"] == 0
        assert reply.data()["runs"] == 0

    def test_property_register_with_generator_spec(self) -> None:
        api = make_api()
        spec = PropertySpec(
            name="api.range",
            target="demo.sum",
            generators=(("left", IntRange(0, 2)),),
            max_examples=2,
        )
        reply = api.handle(ROUTE_PROPERTY_REGISTER, spec.as_dict())
        assert reply.ok
        assert reply.data()["generators"]["left"]["minimum"] == 0

    def test_coverage_payload_is_json_safe(self) -> None:
        budget = CoverageBudget(total_budget=5)
        payload: dict[str, Any] = budget.as_dict()
        assert payload["ratio"] == 1.0
        assert payload["shares"] == []
