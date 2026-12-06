"""Tests for the typed in-process engagement API."""

from __future__ import annotations

import pytest

from redscribe.v6.engagement.api import (
    API_VERSION,
    ApiError,
    ApiErrorCode,
    ApiMeta,
    ApiReply,
    EngagementApi,
    EngagementFailure,
    Request,
    RouteSpec,
    error_envelope,
    success_envelope,
)
from redscribe.v6.engagement.service import EngagementService
from redscribe.v6.engagement.types import EngagementKind, EngagementState, ValidationIssue


@pytest.fixture
def api() -> EngagementApi:
    return EngagementApi(service=EngagementService())


def create_one(api: EngagementApi, engagement_id: str = "eng-one") -> dict[str, object]:
    reply = api.dispatch(
        Request(
            "POST",
            "/engagements",
            body={
                "id": engagement_id,
                "kind": "pentest",
                "title": "Example test",
                "owner": "alice",
                "tags": ["web", "api"],
            },
            request_id="req-create",
        )
    )
    assert reply.ok
    data = reply.data
    assert isinstance(data, dict)
    return data


def test_routes_and_help(api: EngagementApi) -> None:
    names = api.route_names()
    assert len(names) == 12
    assert "list_engagements" in names
    assert "query_engagements" in names
    assert len(api.routes) == 12
    assert len(api.help()) == 12
    assert any("GET /engagements" in line for line in api.help())
    assert RouteSpec.from_dict(api.routes[0].to_dict()) == api.routes[0]
    assert "GET" in api.routes[0].label


def test_envelope_shapes_and_serialization() -> None:
    success = success_envelope("req-1", {"ok": True}, "/x", 4, 2, 10, 30)
    payload = success.to_dict()
    assert set(payload) == {"data", "meta"}
    assert payload["meta"]["request_id"] == "req-1"
    assert ApiReply.from_dict(payload).data == {"ok": True}
    failure = error_envelope("req-2", ApiErrorCode.INVALID_REQUEST, "bad", "/x", 5, ("detail",))
    error_payload = failure.to_dict()
    assert set(error_payload) == {"error", "meta"}
    assert not failure.ok
    assert failure.failed
    assert ApiReply.from_dict(error_payload).error is not None
    assert ApiError.from_dict(ApiError(ApiErrorCode.NOT_FOUND, "x").to_dict()).message == "x"
    assert ApiMeta.from_dict(ApiMeta("req-3").to_dict()) == ApiMeta("req-3")
    assert ApiErrorCode.VALIDATION_FAILED.label == "Validation Failed"
    assert failure.error is not None
    assert "bad" in failure.error.label


def test_request_helpers() -> None:
    request = Request(
        "post",
        "/engagements",
        {"id": "eng-1", "action": "add"},
        {"title": "X", "count": 4, "forced": True, "tags": ["a", "b"]},
        "req-1",
    )
    assert request.method == "POST"
    assert request.key == ("POST", "/engagements")
    assert request.param("id") == "eng-1"
    assert request.action == "add"
    assert request.body_str("title") == "X"
    assert request.body_int("count") == 4
    assert request.body_bool("forced")
    assert request.body_list("tags") == ("a", "b")
    assert request.with_request_id("req-2").request_id == "req-2"
    assert Request.from_dict(request.to_dict()) == request


def test_dispatch_unknown_route(api: EngagementApi) -> None:
    reply = api.dispatch(Request("GET", "/missing", request_id="req-x"))
    assert not reply.ok
    assert reply.error is not None
    assert reply.error.code is ApiErrorCode.UNKNOWN_ROUTE
    assert reply.request_id == "req-x"
    assert reply.route == "/missing"


def test_create_and_get(api: EngagementApi) -> None:
    data = create_one(api)
    assert data["id"] == "eng-one"
    reply = api.dispatch(Request("GET", "/engagements/get", {"id": "eng-one"}))
    assert reply.ok
    assert reply.data["title"] == "Example test"
    assert reply.meta.version == API_VERSION


def test_create_validation_failure(api: EngagementApi) -> None:
    reply = api.dispatch(Request("POST", "/engagements", body={"title": ""}, request_id="req-bad"))
    assert not reply.ok
    assert reply.error is not None
    assert reply.error.code is ApiErrorCode.VALIDATION_FAILED
    assert any("title_missing" in detail for detail in reply.error.details)


def test_update_and_transition_routes(api: EngagementApi) -> None:
    create_one(api)
    updated = api.dispatch(
        Request(
            "POST",
            "/engagements/update",
            body={"id": "eng-one", "title": "Renamed", "actor": "alice"},
        )
    )
    assert updated.ok
    assert updated.data["title"] == "Renamed"
    denied = api.dispatch(
        Request(
            "POST",
            "/engagements/transition",
            body={"id": "eng-one", "to_state": "active", "reason": "go"},
        )
    )
    assert not denied.ok
    assert denied.error is not None
    assert denied.error.code is ApiErrorCode.VALIDATION_FAILED
    forced = api.dispatch(
        Request(
            "POST",
            "/engagements/transition",
            body={
                "id": "eng-one",
                "to_state": "active",
                "reason": "override",
                "forced": True,
                "actor": "alice",
            },
        )
    )
    assert forced.ok
    assert forced.data["transition"]["forced"]
    assert forced.data["engagement"]["state"] == "active"
    assert len(forced.data["audit"]) == 2


def test_scope_route_actions(api: EngagementApi) -> None:
    create_one(api)
    added = api.dispatch(
        Request(
            "POST",
            "/engagements/scope",
            body={
                "id": "eng-one",
                "action": "add",
                "scope_id": "sc-web",
                "kind": "domain",
                "value": "example.com",
            },
        )
    )
    assert added.ok
    assert len(added.data["scope"]) == 1
    listed = api.dispatch(Request("GET", "/engagements/scope", {"id": "eng-one"}))
    assert len(listed.data) == 1
    matched = api.dispatch(
        Request(
            "POST",
            "/engagements/scope",
            body={"id": "eng-one", "action": "match", "value": "api.example.com"},
        )
    )
    assert matched.data["matched"]
    reported = api.dispatch(
        Request("POST", "/engagements/scope", body={"id": "eng-one", "action": "report"})
    )
    assert reported.data["generated_tick"] >= 0
    removed = api.dispatch(
        Request(
            "POST",
            "/engagements/scope",
            body={"id": "eng-one", "action": "remove", "scope_id": "sc-web"},
        )
    )
    assert removed.data["scope"] == []


def test_objectives_route_actions(api: EngagementApi) -> None:
    create_one(api)
    added = api.dispatch(
        Request(
            "POST",
            "/engagements/objectives",
            body={
                "id": "eng-one",
                "action": "add",
                "objective_id": "obj-one",
                "title": "Recon",
                "priority": "high",
            },
        )
    )
    assert added.ok
    assert len(added.data["objectives"]) == 1
    ready = api.dispatch(
        Request("GET", "/engagements/objectives", {"id": "eng-one", "action": "ready"})
    )
    assert len(ready.data["ready"]) == 1
    progress = api.dispatch(
        Request("GET", "/engagements/objectives", {"id": "eng-one", "action": "progress"})
    )
    assert progress.data["total"] == 1
    path = api.dispatch(
        Request("GET", "/engagements/objectives", {"id": "eng-one", "action": "path"})
    )
    assert path.data["ids"] == ["obj-one"]
    done = api.dispatch(
        Request(
            "POST",
            "/engagements/objectives",
            body={"id": "eng-one", "action": "complete", "objective_id": "obj-one"},
        )
    )
    assert done.data["objectives"][0]["status"] == "done"
    blocked = api.dispatch(
        Request(
            "POST",
            "/engagements/objectives",
            body={
                "id": "eng-one",
                "action": "block",
                "objective_id": "obj-one",
                "reason": "needs approval",
            },
        )
    )
    assert blocked.data["objectives"][0]["status"] == "blocked"
    unblocked = api.dispatch(
        Request(
            "POST",
            "/engagements/objectives",
            body={"id": "eng-one", "action": "unblock", "objective_id": "obj-one"},
        )
    )
    assert unblocked.data["objectives"][0]["status"] == "active"
    listed = api.dispatch(Request("GET", "/engagements/objectives", {"id": "eng-one"}))
    assert len(listed.data) == 1


def test_milestones_route_actions(api: EngagementApi) -> None:
    create_one(api)
    added = api.dispatch(
        Request(
            "POST",
            "/engagements/milestones",
            body={
                "id": "eng-one",
                "action": "add",
                "milestone_id": "ms-one",
                "title": "Kickoff",
                "due_tick": 10,
            },
        )
    )
    assert added.ok
    digest = api.dispatch(
        Request("GET", "/engagements/milestones", {"id": "eng-one", "action": "digest"})
    )
    assert digest.data["total"] == 1
    upcoming = api.dispatch(
        Request("GET", "/engagements/milestones", {"id": "eng-one", "action": "upcoming"})
    )
    assert len(upcoming.data) == 1
    deferred = api.dispatch(
        Request(
            "POST",
            "/engagements/milestones",
            body={
                "id": "eng-one",
                "action": "defer",
                "milestone_id": "ms-one",
                "due_tick": 20,
            },
        )
    )
    assert deferred.data["milestones"][0]["due_tick"] == 20
    completed = api.dispatch(
        Request(
            "POST",
            "/engagements/milestones",
            body={"id": "eng-one", "action": "complete", "milestone_id": "ms-one"},
        )
    )
    assert completed.data["milestones"][0]["state"] == "complete"
    listed = api.dispatch(Request("GET", "/engagements/milestones", {"id": "eng-one"}))
    assert len(listed.data) == 1


def test_activity_digest_snapshot_routes(api: EngagementApi) -> None:
    create_one(api)
    appended = api.dispatch(
        Request(
            "POST",
            "/engagements/activity",
            body={
                "id": "eng-one",
                "action": "note",
                "detail": "manual note",
                "actor": "alice",
                "metadata": {"key": "value"},
            },
        )
    )
    assert appended.data["action"] == "note"
    listed = api.dispatch(Request("GET", "/engagements/activity", {"id": "eng-one"}))
    assert len(listed.data) == 2
    audit = api.dispatch(Request("GET", "/engagements/activity", {"id": "eng-one", "audit": "1"}))
    assert audit.data == []
    digest = api.dispatch(Request("GET", "/engagements/digest", {"id": "eng-one"}))
    assert digest.data["engagement_id"] == "eng-one"
    snapshot = api.dispatch(Request("GET", "/engagements/snapshot", {"id": "eng-one"}))
    assert snapshot.data["checksum"]
    assert snapshot.data["metrics"]


def test_list_and_query_routes(api: EngagementApi) -> None:
    create_one(api, "eng-two")
    listed = api.dispatch(Request("GET", "/engagements", {"limit": "1"}))
    assert listed.data["total"] == 1
    assert listed.meta.total == 1
    queried = api.dispatch(
        Request(
            "POST",
            "/engagements/query",
            body={"query": {"states": ["draft"], "sort_by": "title", "limit": 5}},
        )
    )
    assert queried.data["total"] == 1
    assert queried.data["items"][0]["id"] == "eng-two"
    simple = api.dispatch(Request("POST", "/engagements/query", body={"search": "example"}))
    assert simple.data["total"] == 1


def test_missing_id_error(api: EngagementApi) -> None:
    reply = api.dispatch(Request("GET", "/engagements/get"))
    assert not reply.ok
    assert reply.error is not None
    assert reply.error.code is ApiErrorCode.NOT_FOUND
    assert reply.error.message == "engagement id is required"


def test_transition_denied_error(api: EngagementApi) -> None:
    create_one(api)
    reply = api.dispatch(
        Request(
            "GET",
            "/engagements/transition",
            request_id="req-1",
        )
    )
    assert not reply.ok
    assert reply.error is not None
    assert reply.error.code is ApiErrorCode.UNKNOWN_ROUTE


def test_typed_failure(api: EngagementApi) -> None:
    issue = ValidationIssue("bad_value", "field", "value is bad")
    failure = EngagementFailure(
        ApiErrorCode.VALIDATION_FAILED, "invalid", (issue,), "req-1", "/x", 9
    )
    assert not failure.ok
    assert failure.has_code("bad_value")
    assert failure.codes == ("bad_value",)
    assert len(failure.lines()) == 1
    payload = failure.to_dict()
    assert "error" in payload
    assert EngagementFailure.from_dict(payload).request_id == "req-1"
    built = api.failure(ApiErrorCode.INVALID_REQUEST, "oops", details=("one", "two"))
    assert len(built.issues) == 2
    plain = api.failure(ApiErrorCode.INTERNAL, "oops")
    assert plain.issues == ()


def test_api_helpers(api: EngagementApi) -> None:
    create_one(api)
    assert api.validate_engagement_request(Request("GET", "/x")) is not None
    assert api.validate_engagement_request(Request("GET", "/x", {"id": "eng-one"})) is None
    assert api.priority_from_request(Request(body={"priority": "critical"})).value == "critical"
    assert api.state_from_request(Request(body={"state": "active"})) is EngagementState.ACTIVE
    assert api.kind_from_request(Request(params={"kind": "ctf"})) is EngagementKind.CTF
    assert api.scope_kind_from_request(Request(params={"kind": "host"})).value == "host"
    assert api.envelope_shape(success_envelope("r", {})) == ("data", "meta")
    assert api.envelope_shape(error_envelope("r", ApiErrorCode.INTERNAL, "x")) == ("error", "meta")
    assert api.engagement_ids() == ("eng-one",)
    assert len(api.digest_all()) == 1
    assert len(api.snapshot_all()) == 1
    assert len(api.find_by_state(EngagementState.DRAFT)) == 1
    assert len(api.find_by_kind(EngagementKind.PENTEST)) == 1


def test_health_and_availability(api: EngagementApi) -> None:
    health = api.health()
    assert health.ok
    assert health.data["version"] == API_VERSION
    assert health.data["routes"] == "12"
    actions = api.available_actions()
    assert "match" in actions["scope"]
    assert "critical_path" not in actions["objectives"]
    assert "path" in actions["objectives"]
    assert "append" in actions["activity"]
    summary = api.summary()
    assert summary["requests"].isdigit()


def test_api_meta_labels_and_version() -> None:
    meta = ApiMeta("req-1", "/x", 3)
    assert "req-1" in meta.label
    assert meta.version == API_VERSION
    assert ApiErrorCode.UNKNOWN_ROUTE.label == "Unknown Route"
