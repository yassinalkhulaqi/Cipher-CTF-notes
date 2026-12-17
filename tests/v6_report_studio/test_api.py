"""Tests for the typed report studio API facade."""

from __future__ import annotations

import pytest

from redscribe.v6.report_studio.api import (
    ROUTE_DOCUMENT_CREATE,
    ROUTE_DOCUMENT_EXPORT,
    ROUTE_DOCUMENT_GET,
    ROUTE_DOCUMENT_LIST,
    ROUTE_DOCUMENT_OUTLINE,
    ROUTE_DOCUMENT_PAGE,
    ROUTE_DOCUMENT_PAGINATE,
    ROUTE_DOCUMENT_RENDER,
    ROUTE_DOCUMENT_SECTION_ADD,
    ROUTE_DOCUMENT_SECTION_REMOVE,
    ROUTE_DOCUMENT_UPDATE,
    ROUTE_HEALTH,
    ROUTE_RESTORE,
    ROUTE_SNAPSHOT,
    ROUTE_STATS,
    ROUTE_SUMMARIES,
    ROUTE_TEMPLATE_GET,
    ROUTE_TEMPLATE_LIST,
    ROUTE_TEMPLATE_REGISTER,
    ROUTE_TEMPLATE_REMOVE,
    ROUTE_TEMPLATE_VALIDATE,
    ROUTE_THEME_GET,
    ROUTE_THEME_LIST,
    ROUTE_THEME_REGISTER,
    ROUTE_VALIDATE,
    STATUS_BAD_REQUEST,
    STATUS_CONFLICT,
    STATUS_CREATED,
    STATUS_NOT_FOUND,
    STATUS_OK,
    STATUS_UNPROCESSABLE,
    ApiEnvelope,
    ApiError,
    ApiMeta,
    ApiReply,
    ReportApi,
    api_error_from_report,
    create_api,
    etag_for,
)
from redscribe.v6.report_studio.service import ReportStudioService, create_service
from redscribe.v6.report_studio.types import (
    ParagraphBlock,
    ReportTemplate,
    Section,
    Theme,
)
from redscribe.v6.report_studio.validation import ValidationReport


@pytest.fixture
def service() -> ReportStudioService:
    return create_service()


@pytest.fixture
def api(service: ReportStudioService) -> ReportApi:
    return create_api(service)


def payload_of(reply: ApiReply) -> dict[str, object]:
    data = reply.data()
    assert isinstance(data, dict)
    return data


def create_document(api: ReportApi, title: str = "Report") -> str:
    reply = api.handle(
        ROUTE_DOCUMENT_CREATE,
        {
            "title": title,
            "author": "Ada",
            "sections": [
                {
                    "id": "one",
                    "title": "One",
                    "blocks": [{"kind": "paragraph", "block_id": "p1", "text": "Body"}],
                }
            ],
        },
    )
    assert reply.status == STATUS_CREATED
    return str(payload_of(reply)["id"])


class TestEnvelopeModels:
    def test_meta(self) -> None:
        meta = ApiMeta(request_id="req-1", route="report.health")
        assert meta.as_dict()["version"] == "6.0"
        with pytest.raises(ValueError):
            ApiMeta(page=0)
        with pytest.raises(ValueError):
            ApiMeta(total=-1)

    def test_error(self) -> None:
        error = ApiError("bad", "Broken").with_detail("path", "x")
        assert error.as_dict()["details"] == {"path": "x"}
        with pytest.raises(ValueError):
            ApiError("", "Broken")

    def test_reply(self) -> None:
        reply = ApiReply(200, {"data": 1, "meta": {"request_id": "r", "etag": "e"}})
        assert reply.ok
        assert reply.request_id == "r"
        assert reply.etag == "e"
        assert reply.data() == 1
        assert reply.error() == {}
        failure = ApiReply(404, {"error": {"code": "not_found", "message": "missing"}})
        assert not failure.ok
        assert failure.data() is None
        assert failure.error()["code"] == "not_found"
        with pytest.raises(ValueError):
            ApiReply(99)
        with pytest.raises(ValueError):
            ApiReply(200, [])

    def test_envelope(self) -> None:
        envelope = ApiEnvelope(data={"a": 1}, meta=ApiMeta(request_id="r"))
        body = envelope.as_dict()
        assert body["data"] == {"a": 1}
        assert body["meta"]["request_id"] == "r"  # type: ignore[index]

    def test_etag(self) -> None:
        assert etag_for({"a": 1}) == etag_for({"a": 1})
        assert etag_for({"a": 1}) != etag_for({"a": 2})
        assert etag_for({}).startswith('W/"')

    def test_error_from_report(self) -> None:
        report = ValidationReport.of([])
        report.error("bad", "First", "a")
        reply = api_error_from_report(create_api(), report)
        assert reply.status == STATUS_UNPROCESSABLE
        assert reply.error()["code"] == "bad"
        empty = api_error_from_report(create_api(), ValidationReport())
        assert empty.error()["code"] == "validation_failed"


class TestRouting:
    def test_manifest(self, api: ReportApi) -> None:
        routes = api.routes()
        assert len(routes) == 26
        assert routes == tuple(sorted(routes))
        assert ROUTE_HEALTH in routes
        assert set(ROUTE_SUMMARIES) == set(routes)
        manifest = api.describe()
        assert manifest["version"] == "6.0"
        assert len(manifest["routes"]) == 26

    def test_request_ids(self, api: ReportApi) -> None:
        assert api.health().request_id == "req-000001"
        assert api.health().request_id == "req-000002"
        reply = api.handle(ROUTE_HEALTH, {}, request_id="req-000100")
        assert reply.request_id == "req-000100"
        assert api.health().request_id == "req-000101"

    def test_unknown_route(self, api: ReportApi) -> None:
        reply = api.handle("report.nope")
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "unknown_route"

    def test_non_mapping_payload(self, api: ReportApi) -> None:
        reply = api.handle(ROUTE_HEALTH, ["bad"])
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["message"] == "Payload must be a mapping"

    def test_etag_stability(self, api: ReportApi) -> None:
        first = api.health()
        second = create_api().health()
        assert first.etag == second.etag
        before = api.handle(ROUTE_DOCUMENT_LIST).etag
        create_document(api)
        assert api.handle(ROUTE_DOCUMENT_LIST).etag != before

    def test_success_envelope(self, api: ReportApi) -> None:
        reply = api.health()
        assert reply.status == STATUS_OK
        data = payload_of(reply)
        assert data["status"] == "ok"
        meta = reply.body["meta"]
        assert isinstance(meta, dict)
        assert meta["route"] == ROUTE_HEALTH
        assert meta["version"] == "6.0"

    def test_health_and_stats(self, api: ReportApi) -> None:
        health = payload_of(api.handle(ROUTE_HEALTH))
        assert health["documents"] == 0
        assert health["integrity"] == []
        stats = payload_of(api.handle(ROUTE_STATS))
        assert stats["templates"] == 3
        assert stats["themes"] == 3


class TestThemeRoutes:
    def test_list(self, api: ReportApi) -> None:
        reply = api.handle(ROUTE_THEME_LIST)
        items = reply.data()
        assert isinstance(items, list)
        assert [item["id"] for item in items] == ["print-classic", "print-contrast", "print-mono"]
        assert reply.body["meta"]["total"] == 3  # type: ignore[index]

    def test_get(self, api: ReportApi) -> None:
        theme = payload_of(api.handle(ROUTE_THEME_GET, {"id": "print-mono"}))
        assert theme["monochrome"] is True

    def test_get_missing(self, api: ReportApi) -> None:
        reply = api.handle(ROUTE_THEME_GET, {"id": "nope"})
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "unknown_theme"
        assert api.handle(ROUTE_THEME_GET, {}).status == STATUS_BAD_REQUEST

    def test_register(self, api: ReportApi) -> None:
        payload = Theme(id="custom", name="Custom").as_dict()
        reply = api.handle(ROUTE_THEME_REGISTER, {"theme": payload})
        assert reply.status == STATUS_OK
        assert payload_of(reply)["id"] == "custom"
        assert len(api.handle(ROUTE_THEME_LIST).data()) == 4  # type: ignore[arg-type]

    def test_register_invalid(self, api: ReportApi) -> None:
        reply = api.handle(ROUTE_THEME_REGISTER, {"theme": {"id": "", "name": ""}})
        assert reply.status == STATUS_UNPROCESSABLE
        assert reply.error()["code"] == "invalid_theme"
        assert api.handle(ROUTE_THEME_REGISTER, {}).status == STATUS_BAD_REQUEST


class TestTemplateRoutes:
    def test_list_and_get(self, api: ReportApi) -> None:
        reply = api.handle(ROUTE_TEMPLATE_LIST, {"page": 1, "per_page": 2})
        assert len(reply.data()) == 2  # type: ignore[arg-type]
        assert reply.body["meta"]["total"] == 3  # type: ignore[index]
        template = payload_of(api.handle(ROUTE_TEMPLATE_GET, {"id": "pentest-standard"}))
        assert template["include_appendix"] is True

    def test_get_missing(self, api: ReportApi) -> None:
        assert api.handle(ROUTE_TEMPLATE_GET, {"id": "nope"}).error()["code"] == "unknown_template"

    def test_register_and_remove(self, api: ReportApi) -> None:
        template = ReportTemplate(id="custom", name="Custom")
        reply = api.handle(ROUTE_TEMPLATE_REGISTER, {"template": template.as_dict()})
        assert payload_of(reply)["id"] == "custom"
        removed = payload_of(api.handle(ROUTE_TEMPLATE_REMOVE, {"id": "custom"}))
        assert removed["removed"] is True
        assert api.handle(ROUTE_TEMPLATE_REMOVE, {"id": "custom"}).data()["removed"] is False  # type: ignore[index]

    def test_validate(self, api: ReportApi) -> None:
        good = payload_of(
            api.handle(ROUTE_TEMPLATE_VALIDATE, {"template": {"id": "x", "name": "X"}})
        )
        assert good["ok"] is True
        bad = payload_of(api.handle(ROUTE_TEMPLATE_VALIDATE, {"template": {"id": ""}}))
        assert bad["ok"] is False
        assert bad["issues"]

    def test_register_invalid(self, api: ReportApi) -> None:
        reply = api.handle(ROUTE_TEMPLATE_REGISTER, {"template": {"id": "bad", "name": ""}})
        assert reply.status == STATUS_UNPROCESSABLE


class TestDocumentRoutes:
    def test_create_get_list(self, api: ReportApi) -> None:
        document_id = create_document(api)
        assert document_id == "doc-0001"
        document = payload_of(api.handle(ROUTE_DOCUMENT_GET, {"id": document_id}))
        assert document["title"] == "Report"
        assert document["sections"][0]["id"] == "one"  # type: ignore[index]
        listing = api.handle(ROUTE_DOCUMENT_LIST, {"page": 1, "per_page": 10})
        assert listing.data()[0]["id"] == document_id  # type: ignore[index]
        assert listing.body["meta"]["total"] == 1  # type: ignore[index]

    def test_create_requires_title(self, api: ReportApi) -> None:
        reply = api.handle(ROUTE_DOCUMENT_CREATE, {})
        assert reply.status == STATUS_BAD_REQUEST
        assert "title is required" in reply.error()["message"]

    def test_create_invalid_sections(self, api: ReportApi) -> None:
        reply = api.handle(ROUTE_DOCUMENT_CREATE, {"title": "T", "sections": "bad"})
        assert reply.status == STATUS_BAD_REQUEST
        reply = api.handle(ROUTE_DOCUMENT_CREATE, {"title": "T", "sections": [{"id": "x"}]})
        assert reply.status == STATUS_BAD_REQUEST

    def test_create_with_layout_and_cover(self, api: ReportApi) -> None:
        document = payload_of(
            api.handle(
                ROUTE_DOCUMENT_CREATE,
                {
                    "title": "T",
                    "layout": {"size": "letter", "margins": {"top": 10}},
                    "cover": {"title": "T", "author": "Ada"},
                    "metadata": {"client": "ACME"},
                    "include_cover": True,
                    "include_toc": False,
                },
            )
        )
        assert document["layout"]["size"] == "letter"  # type: ignore[index]
        assert document["cover"]["author"] == "Ada"  # type: ignore[index]
        assert document["metadata"] == {"client": "ACME"}

    def test_get_missing(self, api: ReportApi) -> None:
        reply = api.handle(ROUTE_DOCUMENT_GET, {"id": "doc-9999"})
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "unknown_document"

    def test_update(self, api: ReportApi) -> None:
        document_id = create_document(api)
        reply = api.handle(
            ROUTE_DOCUMENT_UPDATE,
            {"id": document_id, "patch": {"title": "Renamed", "theme_id": "print-mono"}},
        )
        updated = payload_of(reply)
        assert updated["title"] == "Renamed"
        assert updated["revision"] == 2
        assert updated["cover"]["title"] == "Renamed"  # type: ignore[index]

    def test_update_invalid(self, api: ReportApi) -> None:
        document_id = create_document(api)
        reply = api.handle(
            ROUTE_DOCUMENT_UPDATE, {"id": document_id, "patch": {"theme_id": "nope"}}
        )
        assert reply.status == STATUS_UNPROCESSABLE
        assert reply.error()["code"] == "invalid_document"

    def test_delete(self, api: ReportApi) -> None:
        document_id = create_document(api)
        assert api.handle(ROUTE_DOCUMENT_GET, {"id": document_id}).ok
        assert api.handle("report.document.delete", {"id": document_id}).data()["deleted"] is True  # type: ignore[index]
        assert api.handle(ROUTE_DOCUMENT_GET, {"id": document_id}).status == STATUS_NOT_FOUND

    def test_clone(self, api: ReportApi) -> None:
        document_id = create_document(api)
        clone = payload_of(
            api.handle("report.document.clone", {"id": document_id, "title": "Copy"})
        )
        assert clone["id"] == "doc-0002"
        assert clone["title"] == "Copy"
        assert clone["sections"][0]["id"] == "one"  # type: ignore[index]

    def test_section_add_and_remove(self, api: ReportApi) -> None:
        document_id = create_document(api)
        section = Section("two", "Two", (ParagraphBlock("p2", "More"),)).as_dict()
        added = payload_of(
            api.handle(ROUTE_DOCUMENT_SECTION_ADD, {"id": document_id, "section": section})
        )
        assert [entry["id"] for entry in added["sections"]] == ["one", "two"]  # type: ignore[union-attr,index]
        removed = payload_of(
            api.handle(ROUTE_DOCUMENT_SECTION_REMOVE, {"id": document_id, "section_id": "one"})
        )
        assert [entry["id"] for entry in removed["sections"]] == ["two"]  # type: ignore[union-attr,index]

    def test_section_add_invalid(self, api: ReportApi) -> None:
        document_id = create_document(api)
        reply = api.handle(ROUTE_DOCUMENT_SECTION_ADD, {"id": document_id, "section": {"id": "x"}})
        assert reply.status == STATUS_BAD_REQUEST


class TestRenderingRoutes:
    def test_outline(self, api: ReportApi) -> None:
        document_id = create_document(api)
        outline = payload_of(api.handle(ROUTE_DOCUMENT_OUTLINE, {"id": document_id}))
        entries = outline["entries"]
        assert isinstance(entries, list)
        assert entries[0]["section_id"] == "one"
        assert entries[0]["page"] is not None
        assert outline["tree"]

    def test_paginate(self, api: ReportApi) -> None:
        document_id = create_document(api)
        pagination = payload_of(api.handle(ROUTE_DOCUMENT_PAGINATE, {"id": document_id}))
        pages = pagination["pages"]
        assert isinstance(pages, list)
        assert pages[0]["kind"] == "cover"
        assert pagination["toc"]

    def test_page(self, api: ReportApi) -> None:
        document_id = create_document(api)
        reply = api.handle(ROUTE_DOCUMENT_PAGE, {"id": document_id, "number": 1})
        data = payload_of(reply)
        assert data["page"]["kind"] == "cover"  # type: ignore[index]
        assert data["total_pages"] >= 3
        missing = api.handle(ROUTE_DOCUMENT_PAGE, {"id": document_id, "number": 999})
        assert missing.status == STATUS_NOT_FOUND
        assert missing.error()["code"] == "unknown_page"

    def test_render(self, api: ReportApi) -> None:
        document_id = create_document(api)
        summary = payload_of(api.handle(ROUTE_DOCUMENT_RENDER, {"id": document_id}))
        assert "markdown" not in summary
        assert summary["line_counts"]["html"] > 0  # type: ignore[index]
        full = payload_of(
            api.handle(ROUTE_DOCUMENT_RENDER, {"id": document_id, "include_bodies": True})
        )
        assert full["markdown"].startswith("# Report")  # type: ignore[union-attr]
        assert "<!DOCTYPE html>" in full["html"]  # type: ignore[operator]

    def test_render_invalid_flag(self, api: ReportApi) -> None:
        document_id = create_document(api)
        reply = api.handle(ROUTE_DOCUMENT_RENDER, {"id": document_id, "include_bodies": "yes"})
        assert reply.status == STATUS_BAD_REQUEST

    def test_export(self, api: ReportApi) -> None:
        document_id = create_document(api)
        reply = api.handle(ROUTE_DOCUMENT_EXPORT, {"id": document_id, "format": "html"})
        data = payload_of(reply)
        assert data["format"] == "html"
        assert str(data["body"]).startswith("<!DOCTYPE html>")
        bad = api.handle(ROUTE_DOCUMENT_EXPORT, {"id": document_id, "format": "pdf"})
        assert bad.status == STATUS_UNPROCESSABLE
        assert bad.error()["code"] == "invalid_enum"

    def test_validate(self, api: ReportApi) -> None:
        create_document(api)
        report = payload_of(api.handle(ROUTE_VALIDATE))
        assert report["ok"] is True
        assert report["documents"] == 1

    def test_snapshot_and_restore(self, api: ReportApi) -> None:
        document_id = create_document(api)
        snapshot = api.handle(ROUTE_SNAPSHOT).data()
        assert isinstance(snapshot, dict)
        other = create_api()
        reply = other.handle(ROUTE_RESTORE, {"snapshot": snapshot})
        assert payload_of(reply)["documents"] == 1
        assert other.handle(ROUTE_DOCUMENT_GET, {"id": document_id}).ok
        assert other.handle(ROUTE_RESTORE, {"snapshot": {"version": 1}}).status == STATUS_CONFLICT
        assert other.handle(ROUTE_RESTORE, {}).status == STATUS_BAD_REQUEST

    def test_no_shared_state_between_facades(self) -> None:
        first = create_api()
        second = create_api()
        create_document(first)
        assert second.handle(ROUTE_DOCUMENT_LIST).body["meta"]["total"] == 0  # type: ignore[index]
