"""Tests for the release polish API envelope facade."""

from __future__ import annotations

import pytest

from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.release.api import (
    ERROR_STATUS,
    REQUEST_PREFIX,
    ROUTE_BUDGETS,
    ROUTE_ERRORS,
    ROUTE_FLAGS,
    ROUTE_HEALTH,
    ROUTE_NOTES,
    ROUTE_SNAPSHOT,
    ROUTE_TOURS,
    ROUTE_VALIDATE,
    STATUS_BAD_REQUEST,
    STATUS_CONFLICT,
    STATUS_INTERNAL,
    STATUS_NOT_FOUND,
    STATUS_OK,
    STATUS_UNPROCESSABLE,
    ReleaseApi,
    ReleaseReply,
    api_error_from_report,
    baseline_payload,
    default_api,
    group_errors_by_domain,
    retry_hint,
    summarize_reply,
)
from redscribe.v6.release.service import ReleaseService, create_service
from redscribe.v6.release.types import ErrorDomain


@pytest.fixture
def api() -> ReleaseApi:
    return ReleaseApi(create_service())


class TestRouting:
    def test_manifest(self, api: ReleaseApi) -> None:
        routes = api.routes()
        assert len(routes) == 27
        assert routes == tuple(sorted(routes))
        assert ROUTE_HEALTH in routes
        described = api.describe()
        assert described["version"] == "6.0"
        assert described["request_prefix"] == REQUEST_PREFIX
        entries = described["routes"]
        assert isinstance(entries, list)
        assert entries[0]["name"] == routes[0]
        assert all(entry["summary"] for entry in entries)

    def test_unknown_route(self, api: ReleaseApi) -> None:
        reply = api.handle("release.nope")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "release.unknown"
        assert not reply.ok
        assert reply.data() is None

    def test_non_mapping_payload(self, api: ReleaseApi) -> None:
        reply = api.handle(ROUTE_HEALTH, ["nope"])
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "validation.invalid_type"

    def test_request_ids_are_monotonic(self) -> None:
        api = ReleaseApi(ReleaseService())
        first = api.health()
        second = api.health()
        assert first.request_id == "rel-000001"
        assert second.request_id == "rel-000002"
        explicit = api.handle(ROUTE_HEALTH, request_id="rel-000042")
        assert explicit.request_id == "rel-000042"
        assert api.health().request_id == "rel-000043"

    def test_envelope_shape(self, api: ReleaseApi) -> None:
        reply = api.health()
        assert reply.status == STATUS_OK
        assert reply.ok
        assert reply.etag.startswith('W/"')
        assert reply.etag.endswith('"')
        assert set(reply.body) == {"data", "meta"}
        meta = reply.body["meta"]
        assert isinstance(meta, dict)
        assert meta["version"] == "6.0"
        assert meta["page"] == 1
        assert reply.error() == {}

    def test_etag_is_stable(self) -> None:
        assert default_api().health().etag == default_api().health().etag

    def test_reply_validation(self) -> None:
        with pytest.raises(ValueError):
            ReleaseReply(status=999)
        with pytest.raises(ValueError, match="mapping"):
            ReleaseReply(status=200, body=[])

    def test_reply_as_dict(self) -> None:
        reply = ReleaseReply(200, {"data": 1})
        assert reply.as_dict() == {"status": 200, "body": {"data": 1}}


class TestErrorRouting:
    def test_error_envelope(self, api: ReleaseApi) -> None:
        reply = api.error_reply(
            code="flags.invalid_definition",
            message="Bad flag",
            status=STATUS_UNPROCESSABLE,
            request_id="rel-1",
            details={"key": "x"},
        )
        error = reply.error()
        assert error["code"] == "flags.invalid_definition"
        assert error["message"] == "Bad flag"
        details = error["details"]
        assert details["domain"] == "flags"
        assert details["severity"] == "error"
        assert details["retryable"] is False
        assert details["key"] == "x"
        assert reply.body["meta"]["version"] == "6.0"

    def test_unknown_code_falls_back(self, api: ReleaseApi) -> None:
        reply = api.error_reply(code="mystery.code", message="?", status=500)
        assert reply.error()["details"]["domain"] == "release"

    def test_status_mapping_covers_domains(self) -> None:
        assert ERROR_STATUS[ErrorDomain.VALIDATION] == STATUS_BAD_REQUEST
        assert ERROR_STATUS[ErrorDomain.STORAGE] == STATUS_CONFLICT
        assert ERROR_STATUS[ErrorDomain.RELEASE] == STATUS_INTERNAL
        assert ERROR_STATUS[ErrorDomain.FLAGS] == STATUS_UNPROCESSABLE

    def test_api_error_from_report(self, api: ReleaseApi) -> None:
        report = ValidationReport().error("custom_code", "Custom problem", "body.x")
        reply = api_error_from_report(api, report, request_id="rel-7")
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "custom_code"
        assert reply.error()["details"]["issues"][0]["path"] == "body.x"
        assert reply.request_id == "rel-7"

    def test_api_error_from_empty_report(self, api: ReleaseApi) -> None:
        reply = api_error_from_report(api, ValidationReport())
        assert reply.error()["code"] == "validation.invalid_value"


class TestErrorRoutes:
    def test_catalog(self, api: ReleaseApi) -> None:
        reply = api.errors()
        assert reply.ok
        data = reply.data()
        assert len(data["entries"]) == 22
        assert data["issues"] == []
        assert "validation" in data["domains"]

    def test_lookup(self, api: ReleaseApi) -> None:
        reply = api.lookup_error("network.timeout")
        assert reply.ok
        assert reply.data()["code"] == "network.timeout"
        assert reply.data()["retry"] == "backoff"

    def test_lookup_missing(self, api: ReleaseApi) -> None:
        reply = api.lookup_error("nope.nope")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "storage.missing"

    def test_explain(self, api: ReleaseApi) -> None:
        reply = api.explain_error("timeout", "took too long")
        assert reply.ok
        assert reply.data()["code"] == "network.timeout"
        assert reply.data()["cause"] == "TimeoutError: took too long"

    def test_explain_unknown_kind(self, api: ReleaseApi) -> None:
        reply = api.explain_error("teleport")
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "validation.invalid_value"

    def test_group_errors_by_domain(self, api: ReleaseApi) -> None:
        grouped = group_errors_by_domain(api)
        assert "network" in grouped
        assert "network.timeout" in grouped["network"]

    def test_retry_hint(self, api: ReleaseApi) -> None:
        error = api.lookup_error("network.timeout").data()
        assert "retry" in retry_hint(error).lower()


class TestBudgetRoutes:
    def test_list(self, api: ReleaseApi) -> None:
        data = api.budgets().data()
        assert len(data["budgets"]) == 4
        assert data["evaluations"] == []
        assert data["summary"] == {"pass": 0, "warn": 0, "fail": 0}
        assert data["measurements"]["vault_read"] == 0

    def test_measure_evaluate_compare(self, api: ReleaseApi) -> None:
        measured = api.measure("vault_read", 10, 2, label="warm")
        assert measured.ok
        assert measured.data()["sequence"] == 1
        evaluated = api.evaluate_budget("vault_read")
        assert evaluated.ok
        assert evaluated.data()["outcome"] == "pass"
        compared = api.compare_budgets()
        assert compared.ok
        assert compared.data()["ok"] is True
        assert compared.data()["summary"]["stable"] == 1

    def test_measure_unknown(self, api: ReleaseApi) -> None:
        reply = api.measure("nope", 1, 0)
        assert reply.status == STATUS_NOT_FOUND

    def test_measure_invalid(self, api: ReleaseApi) -> None:
        reply = api.handle("budgets.measure", {"name": "vault_read", "ticks": "many"})
        assert reply.status == STATUS_BAD_REQUEST

    def test_evaluate_without_measurement(self, api: ReleaseApi) -> None:
        reply = api.evaluate_budget("vault_read")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "storage.missing"

    def test_baseline_payload(self, api: ReleaseApi) -> None:
        api.measure("vault_read", 4, 1)
        baseline = baseline_payload(api)
        assert baseline.get("vault_read") == (4, 1)


class TestTourRoutes:
    def test_list(self, api: ReleaseApi) -> None:
        tours = api.tours().data()["tours"]
        assert [tour["id"] for tour in tours] == ["first-run", "power-user"]
        assert tours[0]["status"] == "not_started"

    def test_lifecycle(self, api: ReleaseApi) -> None:
        started = api.start_tour("first-run")
        assert started.ok
        assert started.data()["completed"] == []
        completed = api.complete_step("first-run", "welcome")
        assert completed.data()["completed"] == ["welcome"]
        progress = api.tour_progress("first-run")
        assert progress.data()["status"] == "in_progress"
        assert progress.data()["next_step"] == "notes"
        skipped = api.skip_tour("first-run")
        assert skipped.data()["skipped"] is True
        resumed = api.resume_tour("first-run")
        assert resumed.data()["skipped"] is False

    def test_interaction_gate(self, api: ReleaseApi) -> None:
        reply = api.complete_step("first-run", "vault")
        assert reply.status == STATUS_UNPROCESSABLE
        assert reply.error()["code"] == "onboarding.invalid_tour"
        allowed = api.complete_step("first-run", "vault", interacted=True)
        assert allowed.ok

    def test_unknown_tour(self, api: ReleaseApi) -> None:
        assert api.start_tour("nope").status == STATUS_NOT_FOUND

    def test_unknown_step(self, api: ReleaseApi) -> None:
        reply = api.complete_step("first-run", "nope")
        assert reply.status == STATUS_UNPROCESSABLE
        assert reply.error()["code"] == "onboarding.step_missing"


class TestSurfaceRoutes:
    def test_empty_states(self, api: ReleaseApi) -> None:
        data = api.empty_states().data()
        assert len(data["states"]) == 10
        assert data["actions"]
        assert data["issues"] == []

    def test_put_empty_state(self, api: ReleaseApi) -> None:
        payload = api.empty_states().data()["states"][0]
        payload = {**payload, "title": "Replaced title"}
        reply = api.put_empty_state(payload)
        assert reply.ok
        assert reply.data()["title"] == "Replaced title"

    def test_put_invalid_empty_state(self, api: ReleaseApi) -> None:
        reply = api.put_empty_state({"surface": "notes"})
        assert reply.status == STATUS_BAD_REQUEST

    def test_skeletons(self, api: ReleaseApi) -> None:
        layouts = api.skeletons().data()["layouts"]
        assert len(layouts) == 5
        reply = api.put_skeleton(layouts[0])
        assert reply.ok
        assert reply.data()["name"] == layouts[0]["name"]

    def test_put_invalid_skeleton(self, api: ReleaseApi) -> None:
        reply = api.put_skeleton({"name": "x", "surface": "notes", "blocks": []})
        assert reply.status == STATUS_BAD_REQUEST


class TestNotesRoutes:
    def test_list_and_render(self, api: ReleaseApi) -> None:
        releases = api.notes().data()["releases"]
        assert [release["version"] for release in releases] == ["6.0.0"]
        rendered = api.render_notes("6.0.0")
        assert rendered.ok
        markdown = rendered.data()["markdown"]
        assert markdown.startswith("# RedScribe 6.0")
        assert len(rendered.data()["checksum"]) == 64

    def test_render_missing(self, api: ReleaseApi) -> None:
        assert api.render_notes("9.9.9").status == STATUS_NOT_FOUND

    def test_put(self, api: ReleaseApi) -> None:
        payload = {
            "version": "6.1.0",
            "sections": [
                {
                    "section": "fixed",
                    "entries": [{"summary": "Fixed a bug"}],
                }
            ],
        }
        reply = api.put_notes(payload)
        assert reply.ok
        assert api.render_notes("6.1.0").data()["markdown"].startswith("# Release 6.1.0")

    def test_put_invalid(self, api: ReleaseApi) -> None:
        reply = api.put_notes({"version": "nope", "sections": []})
        assert reply.status == STATUS_BAD_REQUEST

    def test_route_constant(self) -> None:
        assert ROUTE_NOTES == "notes.list"
        assert ROUTE_ERRORS == "errors.catalog"
        assert ROUTE_FLAGS == "flags.list"
        assert ROUTE_BUDGETS == "budgets.list"
        assert ROUTE_TOURS == "onboarding.tours"


class TestFlagRoutes:
    def test_list(self, api: ReleaseApi) -> None:
        data = api.flags().data()
        assert len(data["definitions"]) == 4
        assert "rollout_included" in data["reasons"]
        assert data["issues"] == []

    def test_put(self, api: ReleaseApi) -> None:
        reply = api.put_flag({"key": "custom.flag", "rollout": 100, "default_enabled": True})
        assert reply.ok
        assert reply.data()["key"] == "custom.flag"
        assert len(api.flags().data()["definitions"]) == 5

    def test_put_invalid(self, api: ReleaseApi) -> None:
        assert api.put_flag({"key": "bad key"}).status == STATUS_BAD_REQUEST

    def test_evaluate(self, api: ReleaseApi) -> None:
        reply = api.evaluate_flag("release.polish", "user-42")
        assert reply.ok
        assert reply.data()["enabled"] is True
        assert reply.data()["reason"] == "rollout_full"

    def test_evaluate_unknown(self, api: ReleaseApi) -> None:
        reply = api.evaluate_flag("nope", "user-42")
        assert reply.status == STATUS_UNPROCESSABLE
        assert reply.error()["code"] == "flags.unknown_flag"

    def test_evaluate_all(self, api: ReleaseApi) -> None:
        data = api.evaluate_flags("user-42").data()
        assert data["subject"] == "user-42"
        assert len(data["evaluations"]) == 4
        assert data["enabled"]


class TestDiagnostics:
    def test_snapshot(self, api: ReleaseApi) -> None:
        reply = api.snapshot()
        assert reply.ok
        assert reply.data()["version"] == "6.0"
        assert api.handle(ROUTE_SNAPSHOT).data()["flags"]["definitions"]

    def test_validate(self, api: ReleaseApi) -> None:
        reply = api.validate()
        assert reply.ok
        assert reply.data()["ok"] is True
        assert api.handle(ROUTE_VALIDATE).ok

    def test_summarize_reply(self, api: ReleaseApi) -> None:
        assert summarize_reply(api.health()) == "200 ok rel-000001"
        failure = api.lookup_error("nope.nope")
        assert summarize_reply(failure).startswith("404 storage.missing")
