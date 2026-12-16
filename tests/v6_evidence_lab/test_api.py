"""Tests for the typed evidence lab API facade."""

from __future__ import annotations

import pytest

from redscribe.v6.evidence_lab.api import (
    ROUTE_BUNDLE_BUILD,
    ROUTE_BUNDLE_DIFF,
    ROUTE_BUNDLE_GET,
    ROUTE_BUNDLE_LIST,
    ROUTE_CUSTODY_APPEND,
    ROUTE_CUSTODY_LOG,
    ROUTE_CUSTODY_VERIFY,
    ROUTE_DIGEST,
    ROUTE_ENTROPY,
    ROUTE_HEALTH,
    ROUTE_HEXDUMP,
    ROUTE_INSPECT,
    ROUTE_PREVIEW,
    ROUTE_SNIFF,
    ROUTE_STRINGS,
    ROUTE_SUMMARIES,
    ROUTE_VALIDATE,
    STATUS_BAD_REQUEST,
    STATUS_CONFLICT,
    STATUS_CREATED,
    STATUS_INTERNAL,
    STATUS_NOT_FOUND,
    STATUS_OK,
    STATUS_UNPROCESSABLE,
    ApiEnvelope,
    ApiError,
    ApiMeta,
    ApiReply,
    EvidenceApi,
    api_error_from_report,
    create_api,
    etag_for,
)
from redscribe.v6.evidence_lab.types import EvidenceBundle, canonical_json
from redscribe.v6.evidence_lab.validation import ValidationReport

DIGEST = "a" * 64


@pytest.fixture
def api() -> EvidenceApi:
    return create_api()


def payload_of(reply: ApiReply) -> dict[str, object]:
    data = reply.data()
    assert isinstance(data, dict)
    return data


class TestEnvelopeModels:
    def test_meta_and_envelope(self) -> None:
        meta = ApiMeta(request_id="req-1", route="x", etag="abc")
        assert meta.as_dict() == {
            "request_id": "req-1",
            "route": "x",
            "version": "v6",
            "etag": "abc",
        }
        envelope = ApiEnvelope(data={"a": 1}, meta=meta)
        assert envelope.as_dict()["data"] == {"a": 1}
        with pytest.raises(ValueError):
            ApiMeta(request_id="", route="x")
        with pytest.raises(ValueError):
            ApiMeta(request_id="req", route="")

    def test_reply_properties(self) -> None:
        meta = ApiMeta(request_id="req-2", route="x", etag="tag")
        ok = ApiReply(status=200, body=ApiEnvelope(data=[1], meta=meta).as_dict())
        assert ok.ok
        assert ok.request_id == "req-2"
        assert ok.etag == "tag"
        assert ok.data() == [1]
        assert ok.error() is None
        assert ok.meta == meta
        failure = ApiReply(
            status=404,
            body={
                "error": ApiError(code="missing", message="Gone").as_dict(),
                "meta": meta.as_dict(),
            },
        )
        assert not failure.ok
        assert failure.data() is None
        error = failure.error()
        assert error is not None
        assert error.code == "missing"
        assert failure.meta == meta
        with pytest.raises(ValueError):
            ApiReply(status=99)

    def test_error_details_round_trip(self) -> None:
        report = ValidationReport().error("bad", "Bad value", "a.b")
        error = api_error_from_report(report)
        assert error.code == "validation_failed"
        assert error.details[0].path == "a.b"
        reply = ApiReply(status=422, body={"error": error.as_dict()})
        parsed = reply.error()
        assert parsed is not None
        assert parsed.details[0].code == "bad"
        assert api_error_from_report(ValidationReport()).message == "Validation failed"
        with pytest.raises(ValueError):
            ApiError(code="", message="x")
        enriched = ApiError(code="c", message="m").with_issue(report.issues[0])
        assert len(enriched.details) == 1

    def test_etag_is_stable(self) -> None:
        assert etag_for({"a": 1, "b": 2}) == etag_for({"b": 2, "a": 1})
        assert etag_for({"a": 1}) != etag_for({"a": 2})
        assert len(etag_for(None)) == 32


class TestDispatch:
    def test_routes_are_complete(self, api: EvidenceApi) -> None:
        assert api.routes == tuple(sorted(ROUTE_SUMMARIES))
        assert ROUTE_INSPECT in api.routes

    def test_request_ids_are_monotonic(self, api: EvidenceApi) -> None:
        first = api.handle(ROUTE_HEALTH, {})
        second = api.handle(ROUTE_HEALTH, {})
        assert first.request_id == "req-000001"
        assert second.request_id == "req-000002"

    def test_unknown_route(self, api: EvidenceApi) -> None:
        reply = api.handle("nope.route", {})
        assert reply.status == STATUS_NOT_FOUND
        error = reply.error()
        assert error is not None
        assert error.code == "unknown_route"

    def test_health(self, api: EvidenceApi) -> None:
        reply = api.handle(ROUTE_HEALTH, {})
        assert reply.status == STATUS_OK
        data = payload_of(reply)
        assert data["service"] == "evidence-lab"
        assert data["routes"] == len(ROUTE_SUMMARIES)
        assert data["custody_events"] == 0
        assert data["custody_ok"] is True
        assert reply.etag

    def test_invalid_payload_type(self, api: EvidenceApi) -> None:
        reply = api.handle(ROUTE_HEALTH, "nope")  # type: ignore[arg-type]
        assert reply.status == STATUS_BAD_REQUEST
        error = reply.error()
        assert error is not None
        assert error.code == "invalid_payload"

    def test_internal_error_is_wrapped(self, api: EvidenceApi) -> None:
        def explode(payload: dict[str, object]) -> object:
            raise RuntimeError("boom")

        api._handlers = lambda: {ROUTE_HEALTH: explode}  # type: ignore[method-assign]
        reply = api.handle(ROUTE_HEALTH, {})
        assert reply.status == STATUS_INTERNAL
        error = reply.error()
        assert error is not None
        assert error.code == "internal_error"
        assert "RuntimeError" in error.message


class TestEvidenceRoutes:
    def test_inspect_text(self, api: EvidenceApi) -> None:
        reply = api.handle(ROUTE_INSPECT, {"text": "hello evidence", "name": "note.txt"})
        assert reply.status == STATUS_OK
        data = payload_of(reply)
        assert data["name"] == "note.txt"
        assert data["size"] == 14
        summary = data["summary"]
        assert isinstance(summary, dict)
        assert summary["kind"] == "text"

    def test_inspect_hex_and_options(self, api: EvidenceApi) -> None:
        reply = api.handle(
            ROUTE_INSPECT,
            {"hex": "000102030405", "width": 4, "entropy_window": 16, "preview_limit": 4},
        )
        assert reply.status == STATUS_OK
        data = payload_of(reply)
        hex_dump = data["hex_dump"]
        assert isinstance(hex_dump, dict)
        assert hex_dump["width"] == 4
        rows = hex_dump["rows"]
        assert isinstance(rows, list)
        assert len(rows) == 2

    def test_inspect_invalid_source(self, api: EvidenceApi) -> None:
        reply = api.handle(ROUTE_INSPECT, {"hex": "zz"})
        assert reply.status == STATUS_UNPROCESSABLE
        error = reply.error()
        assert error is not None
        assert error.code == "invalid_value"

    def test_inspect_missing_source(self, api: EvidenceApi) -> None:
        reply = api.handle(ROUTE_INSPECT, {"width": 8})
        assert reply.status == STATUS_UNPROCESSABLE

    def test_inspect_out_of_range(self, api: EvidenceApi) -> None:
        reply = api.handle(ROUTE_INSPECT, {"text": "abc", "offset": 9})
        assert reply.status == STATUS_UNPROCESSABLE

    def test_hexdump(self, api: EvidenceApi) -> None:
        reply = api.handle(ROUTE_HEXDUMP, {"text": "0123456789abcdef", "width": 8})
        data = payload_of(reply)
        assert data["width"] == 8
        rendered = data["rendered"]
        assert isinstance(rendered, str)
        assert rendered.splitlines()[0].startswith("00000000  30 31 32")
        assert len(data["rows"]) == 2  # type: ignore[arg-type]

    def test_strings(self, api: EvidenceApi) -> None:
        reply = api.handle(ROUTE_STRINGS, {"text": "ab\x00hello\x00", "min_length": 4})
        data = payload_of(reply)
        assert data["count"] == 1
        entries = data["strings"]
        assert isinstance(entries, list)
        assert entries[0]["text"] == "hello"
        assert entries[0]["offset"] == 3
        bad = api.handle(ROUTE_STRINGS, {"text": "x", "min_length": 1})
        assert bad.status == STATUS_UNPROCESSABLE

    def test_entropy(self, api: EvidenceApi) -> None:
        reply = api.handle(ROUTE_ENTROPY, {"text": "aaaaaaaa", "window": 16})
        data = payload_of(reply)
        assert data["overall"] == 0.0
        assert data["window_size"] == 16
        assert data["windows"][0]["entropy"] == 0.0  # type: ignore[index]

    def test_digest_and_etag_stability(self, api: EvidenceApi) -> None:
        first = api.handle(ROUTE_DIGEST, {"text": "abc"})
        second = api.handle(ROUTE_DIGEST, {"text": "abc"})
        assert first.etag == second.etag
        assert first.request_id != second.request_id
        data = payload_of(first)
        assert data["sha256"] == (
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        )

    @pytest.mark.parametrize(
        ("payload", "kind"),
        [
            ({"hex": "89504e470d0a1a0a"}, "png"),
            ({"hex": "7f454c46"}, "elf"),
            ({"hex": "504b0304"}, "zip"),
            ({"text": "plain"}, "text"),
        ],
    )
    def test_sniff(self, api: EvidenceApi, payload: dict[str, object], kind: str) -> None:
        reply = api.handle(ROUTE_SNIFF, payload)
        data = payload_of(reply)
        assert data["kind"] == kind

    def test_preview(self, api: EvidenceApi) -> None:
        reply = api.handle(ROUTE_PREVIEW, {"text": "AKIAIOSFODNN7EXAMPLE"})
        data = payload_of(reply)
        assert data["redacted"] is True
        assert "AKIAIOSFODNN7EXAMPLE" not in str(data["text"])
        assert len(data["hits"]) == 1  # type: ignore[arg-type]
        raw = api.handle(ROUTE_PREVIEW, {"text": "AKIAIOSFODNN7EXAMPLE", "redact": False})
        assert payload_of(raw)["text"] == "AKIAIOSFODNN7EXAMPLE"


class TestCustodyRoutes:
    def test_append_log_and_verify(self, api: EvidenceApi) -> None:
        first = api.handle(
            ROUTE_CUSTODY_APPEND,
            {"actor": "analyst", "action": "registered", "digest": DIGEST, "note": "start"},
        )
        assert first.status == STATUS_CREATED
        event = payload_of(first)
        assert event["sequence"] == 1
        second = api.handle(
            ROUTE_CUSTODY_APPEND,
            {"actor": "reviewer", "action": "verified", "digest": DIGEST},
        )
        assert payload_of(second)["sequence"] == 2
        log = payload_of(api.handle(ROUTE_CUSTODY_LOG, {}))
        assert log["size"] == 2
        verification = log["verification"]
        assert isinstance(verification, dict)
        assert verification["ok"] is True
        assert payload_of(api.handle(ROUTE_CUSTODY_VERIFY, {}))["ok"] is True

    def test_append_invalid(self, api: EvidenceApi) -> None:
        reply = api.handle(
            ROUTE_CUSTODY_APPEND,
            {"actor": "", "action": "registered", "digest": "short"},
        )
        assert reply.status == STATUS_CONFLICT
        error = reply.error()
        assert error is not None
        assert error.code == "custody_broken"

    def test_verify_supplied_log(self, api: EvidenceApi) -> None:
        api.handle(
            ROUTE_CUSTODY_APPEND,
            {"actor": "analyst", "action": "registered", "digest": DIGEST},
        )
        log = payload_of(api.handle(ROUTE_CUSTODY_LOG, {}))
        events = log["events"]
        assert isinstance(events, list)
        tampered = [dict(entry) for entry in events]
        tampered[0]["note"] = "edited"
        reply = api.handle(
            ROUTE_CUSTODY_VERIFY,
            {"log": {"events": tampered}},
        )
        data = payload_of(reply)
        assert data["ok"] is False
        assert data["broken_at"] == 1
        invalid = api.handle(ROUTE_CUSTODY_VERIFY, {"log": {"events": [{"sequence": 1}]}})
        assert invalid.status == STATUS_UNPROCESSABLE
        not_mapping = api.handle(ROUTE_CUSTODY_VERIFY, {"log": "nope"})
        assert not_mapping.status == STATUS_UNPROCESSABLE


class TestBundleRoutes:
    def test_build_list_get(self, api: EvidenceApi) -> None:
        reply = api.handle(
            ROUTE_BUNDLE_BUILD,
            {
                "name": "case-1",
                "items": {"a.txt": {"text": "hello"}, "b.bin": {"hex": "00010203"}},
            },
        )
        assert reply.status == STATUS_CREATED
        bundle = payload_of(reply)
        assert bundle["name"] == "case-1"
        assert len(bundle["items"]) == 2  # type: ignore[arg-type]
        assert bundle["manifest_digest"]
        listed = payload_of(api.handle(ROUTE_BUNDLE_LIST, {}))
        assert listed["count"] == 1
        fetched = payload_of(api.handle(ROUTE_BUNDLE_GET, {"name": "case-1"}))
        assert fetched["manifest_digest"] == bundle["manifest_digest"]
        assert payload_of(api.handle(ROUTE_CUSTODY_LOG, {}))["size"] == 1

    def test_build_with_item_sequence(self, api: EvidenceApi) -> None:
        reply = api.handle(
            ROUTE_BUNDLE_BUILD,
            {
                "name": "case-2",
                "items": [{"name": "x", "digest": DIGEST, "size": 1, "kind": "png"}],
            },
        )
        assert reply.status == STATUS_CREATED
        assert payload_of(reply)["items"][0]["kind"] == "png"  # type: ignore[index]

    def test_build_invalid(self, api: EvidenceApi) -> None:
        reply = api.handle(ROUTE_BUNDLE_BUILD, {"name": "x", "items": "nope"})
        assert reply.status == STATUS_UNPROCESSABLE
        assert api.handle(ROUTE_BUNDLE_GET, {"name": "missing"}).status == STATUS_NOT_FOUND

    def test_diff_by_name_and_inline(self, api: EvidenceApi) -> None:
        api.handle(
            ROUTE_BUNDLE_BUILD,
            {"name": "before", "items": {"kept": {"text": "same"}, "gone": {"text": "old"}}},
        )
        api.handle(
            ROUTE_BUNDLE_BUILD,
            {"name": "after", "items": {"kept": {"text": "same"}, "new": {"text": "new"}}},
        )
        reply = api.handle(ROUTE_BUNDLE_DIFF, {"before": "before", "after": "after"})
        data = payload_of(reply)
        assert data["counts"] == {"added": 1, "removed": 1, "changed": 0}
        inline = api.handle(
            ROUTE_BUNDLE_DIFF,
            {
                "before": {
                    "name": "x",
                    "items": [{"name": "a", "digest": DIGEST, "size": 1}],
                },
                "after": {
                    "name": "y",
                    "items": [{"name": "a", "digest": "b" * 64, "size": 2}],
                },
            },
        )
        inline_data = payload_of(inline)
        assert inline_data["counts"] == {"added": 0, "removed": 0, "changed": 1}
        bad = api.handle(ROUTE_BUNDLE_DIFF, {"before": 1, "after": 2})
        assert bad.status == STATUS_UNPROCESSABLE

    def test_diff_invalid_bundle_mapping(self, api: EvidenceApi) -> None:
        reply = api.handle(ROUTE_BUNDLE_DIFF, {"before": {"name": ""}, "after": {"name": "x"}})
        assert reply.status == STATUS_UNPROCESSABLE


class TestValidateRoute:
    def test_targets(self, api: EvidenceApi) -> None:
        inspect = payload_of(
            api.handle(ROUTE_VALIDATE, {"target": "inspect", "value": {"data": b"x"}})
        )
        assert inspect["ok"] is True
        bad_inspect = payload_of(api.handle(ROUTE_VALIDATE, {"target": "inspect", "value": {}}))
        assert bad_inspect["ok"] is False
        strings = payload_of(api.handle(ROUTE_VALIDATE, {"target": "strings"}))
        assert strings["ok"] is True
        bundle_pair = payload_of(
            api.handle(
                ROUTE_VALIDATE,
                {
                    "target": "bundle_pair",
                    "value": {"before": {"name": "a"}, "after": {"name": "b"}},
                },
            )
        )
        assert bundle_pair["ok"] is True
        custody = payload_of(
            api.handle(ROUTE_VALIDATE, {"target": "custody", "value": {"events": []}})
        )
        assert custody["ok"] is True

    def test_unknown_target(self, api: EvidenceApi) -> None:
        reply = api.handle(ROUTE_VALIDATE, {"target": "nope"})
        assert reply.status == STATUS_UNPROCESSABLE
        error = reply.error()
        assert error is not None
        assert error.code == "invalid_target"


class TestFacadeEdges:
    def test_create_api_defaults(self) -> None:
        api = create_api()
        assert isinstance(api.store.snapshot(), dict)
        assert api.service.rules

    def test_reply_body_is_copied(self) -> None:
        body = {"data": 1}
        reply = ApiReply(status=200, body=body)
        assert reply.body == body
        assert reply.as_dict() == {"status": 200, "body": body}

    def test_bundle_registry_round_trip(self, api: EvidenceApi) -> None:
        bundle = EvidenceBundle(name="direct")
        api.store.register(bundle)
        reply = api.handle(ROUTE_BUNDLE_GET, {"name": "direct"})
        assert payload_of(reply)["name"] == "direct"
        assert canonical_json(bundle.as_dict()) == canonical_json(payload_of(reply))


class TestStatuses:
    def test_status_constants_are_distinct(self) -> None:
        statuses = {
            STATUS_OK,
            STATUS_CREATED,
            STATUS_BAD_REQUEST,
            STATUS_NOT_FOUND,
            STATUS_CONFLICT,
            STATUS_UNPROCESSABLE,
            STATUS_INTERNAL,
        }
        assert len(statuses) == 7
        assert STATUS_OK == 200
        assert STATUS_CREATED == 201
