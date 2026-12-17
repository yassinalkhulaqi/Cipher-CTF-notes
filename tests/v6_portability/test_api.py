"""Tests for the portability API envelope facade."""

from __future__ import annotations

import pytest

from redscribe.v6.portability.api import (
    ROUTE_ARCHIVE_EXPORT,
    ROUTE_ARCHIVE_IMPORT,
    ROUTE_ARCHIVE_MERGE,
    ROUTE_ARCHIVE_MIGRATE,
    ROUTE_ARCHIVE_VERIFY,
    ROUTE_DOCUMENTS_LIST,
    ROUTE_HEALTH,
    ROUTE_RESTORE_APPLY,
    ROUTE_RESTORE_PLAN,
    ROUTE_SNAPSHOT_CREATE,
    ROUTE_SNAPSHOT_LIST,
    ROUTE_SNAPSHOT_PRUNE,
    ROUTE_SNAPSHOT_VERIFY,
    ROUTE_VALIDATE,
    STATUS_BAD_REQUEST,
    STATUS_CONFLICT,
    STATUS_CREATED,
    STATUS_NOT_FOUND,
    STATUS_OK,
    PortabilityApi,
    PortabilityReply,
    create_api,
)
from redscribe.v6.portability.service import create_service
from redscribe.v6.portability.storage import encode_archive
from redscribe.v6.portability.types import LocalDocument


def build_api() -> PortabilityApi:
    service = create_service(
        [
            LocalDocument(
                path="notes/a.json",
                body={"text": "hello", "token": "abc"},
                collection="notes",
                revision=2,
            ),
            LocalDocument(
                path="findings/b.json",
                body={"title": "ssrf"},
                collection="findings",
            ),
        ]
    )
    return PortabilityApi(service)


def archive_payload(api: PortabilityApi, **export: object) -> dict[str, object]:
    reply = api.handle(ROUTE_ARCHIVE_EXPORT, dict(export))
    assert reply.ok
    data = reply.data()
    assert isinstance(data, dict)
    archive = data["archive"]
    assert isinstance(archive, dict)
    return archive


class TestReplyShape:
    def test_success_envelope(self) -> None:
        api = build_api()
        reply = api.handle(ROUTE_HEALTH)
        assert reply.status == STATUS_OK
        assert reply.ok
        assert reply.request_id == "req-000001"
        assert reply.etag.startswith('W/"')
        assert isinstance(reply.data(), dict)
        assert reply.error() == {}

    def test_error_envelope(self) -> None:
        reply = build_api().handle("nope")
        assert reply.status == STATUS_NOT_FOUND
        assert not reply.ok
        assert reply.data() is None
        assert reply.error()["code"] == "unknown_route"

    def test_reply_validation(self) -> None:
        with pytest.raises(ValueError, match="status"):
            PortabilityReply(status=99)
        with pytest.raises(ValueError, match="mapping"):
            PortabilityReply(status=200, body=[])  # type: ignore[arg-type]

    def test_as_dict(self) -> None:
        payload = build_api().handle(ROUTE_HEALTH).as_dict()
        assert payload["status"] == 200
        assert isinstance(payload["body"], dict)


class TestRouting:
    def test_routes_are_complete_and_sorted(self) -> None:
        routes = build_api().routes()
        assert routes == tuple(sorted(routes))
        assert {
            ROUTE_ARCHIVE_EXPORT,
            ROUTE_ARCHIVE_IMPORT,
            ROUTE_ARCHIVE_MERGE,
            ROUTE_ARCHIVE_MIGRATE,
            ROUTE_ARCHIVE_VERIFY,
            ROUTE_DOCUMENTS_LIST,
            ROUTE_HEALTH,
            ROUTE_RESTORE_APPLY,
            ROUTE_RESTORE_PLAN,
            ROUTE_SNAPSHOT_CREATE,
            ROUTE_SNAPSHOT_LIST,
            ROUTE_SNAPSHOT_PRUNE,
            ROUTE_SNAPSHOT_VERIFY,
            ROUTE_VALIDATE,
        } <= set(routes)

    def test_describe(self) -> None:
        manifest = build_api().describe()
        assert manifest["version"] == "6.0"
        entries = manifest["routes"]
        assert isinstance(entries, list)
        assert all(entry["summary"] for entry in entries)  # type: ignore[index]

    def test_non_mapping_payload(self) -> None:
        reply = build_api().handle(ROUTE_ARCHIVE_EXPORT, [1, 2])
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"

    def test_request_id_passthrough_keeps_counter(self) -> None:
        api = build_api()
        first = api.handle(ROUTE_HEALTH, request_id="req-000042")
        assert first.request_id == "req-000042"
        assert api.handle(ROUTE_HEALTH).request_id == "req-000043"

    def test_monotonic_request_ids(self) -> None:
        api = build_api()
        ids = [api.handle(ROUTE_HEALTH).request_id for _ in range(3)]
        assert ids == ["req-000001", "req-000002", "req-000003"]


class TestArchiveRoutes:
    def test_export(self) -> None:
        api = build_api()
        reply = api.handle(ROUTE_ARCHIVE_EXPORT, {"collections": ["notes"], "label": "notes"})
        assert reply.ok
        data = reply.data()
        assert isinstance(data, dict)
        assert data["summary"]["documents"] == 1  # type: ignore[index]

    def test_export_with_redaction(self) -> None:
        api = build_api()
        reply = api.handle(ROUTE_ARCHIVE_EXPORT, {"redact": True})
        assert reply.ok
        data = reply.data()
        assert isinstance(data, dict)
        archive = data["archive"]
        documents = archive["documents"]  # type: ignore[index]
        bodies = {entry["path"]: entry["body"] for entry in documents}
        assert bodies["notes/a.json"]["token"] == "[REDACTED]"

    def test_export_unknown_collection(self) -> None:
        reply = build_api().handle(ROUTE_ARCHIVE_EXPORT, {"collections": ["reports"]})
        assert reply.status == STATUS_CONFLICT
        assert reply.error()["code"] == "export_selection"

    def test_export_invalid_sequence(self) -> None:
        reply = build_api().handle(ROUTE_ARCHIVE_EXPORT, {"sequence": -1})
        assert reply.status == STATUS_BAD_REQUEST

    def test_verify(self) -> None:
        api = build_api()
        reply = api.handle(ROUTE_ARCHIVE_VERIFY, {"archive": archive_payload(api)})
        assert reply.ok
        data = reply.data()
        assert data["ok"] is True  # type: ignore[index]

    def test_verify_corrupted_archive(self) -> None:
        api = build_api()
        archive = archive_payload(api)
        documents = archive["documents"]
        documents[0]["body"] = {"tampered": True}  # type: ignore[index]
        reply = api.handle(ROUTE_ARCHIVE_VERIFY, {"archive": archive})
        assert reply.status == STATUS_CONFLICT
        assert reply.error()["code"] == "archive_integrity"

    def test_import(self) -> None:
        source = build_api()
        archive = archive_payload(source)
        target = build_api()
        reply = target.handle(ROUTE_ARCHIVE_IMPORT, {"archive": archive})
        assert reply.ok
        data = reply.data()
        assert data["result"]["touched"] == 0  # all duplicates identical or renamed
        assert data["summary"]["documents"] >= 2  # type: ignore[index]

    def test_import_invalid_policy(self) -> None:
        api = build_api()
        reply = api.handle(
            ROUTE_ARCHIVE_IMPORT,
            {"archive": archive_payload(api), "duplicates": "merge"},
        )
        assert reply.status == STATUS_BAD_REQUEST
        assert reply.error()["code"] == "invalid_request"

    def test_merge(self) -> None:
        api = build_api()
        left = api.handle(ROUTE_ARCHIVE_EXPORT, {"collections": ["notes"]}).data()
        right = api.handle(ROUTE_ARCHIVE_EXPORT, {"collections": ["findings"]}).data()
        assert isinstance(left, dict)
        assert isinstance(right, dict)
        reply = api.handle(
            ROUTE_ARCHIVE_MERGE,
            {"left": left["archive"], "right": right["archive"], "strategy": "keep-both"},
        )
        assert reply.ok
        data = reply.data()
        assert data["merged"] == 2  # type: ignore[index]

    def test_migrate(self) -> None:
        legacy = {
            "format_version": 1,
            "documents": [{"id": "notes/a.json", "content": {"a": 1}}],
        }
        reply = build_api().handle(ROUTE_ARCHIVE_MIGRATE, {"archive": legacy})
        assert reply.ok
        data = reply.data()
        assert data["source"] == "v1"  # type: ignore[index]
        assert len(data["steps"]) == 2  # type: ignore[index]

    def test_migrate_invalid_payload(self) -> None:
        reply = build_api().handle(ROUTE_ARCHIVE_MIGRATE, {"archive": 5})
        assert reply.status == STATUS_BAD_REQUEST


class TestRestoreRoutes:
    def test_plan(self) -> None:
        api = build_api()
        archive = archive_payload(api)
        api.service.vault.put("notes/a.json", {"text": "local"}, revision=9)
        reply = api.handle(ROUTE_RESTORE_PLAN, {"archive": archive, "strategy": "keep-local"})
        assert reply.ok
        data = reply.data()
        assert data["counts"]["conflict"] == 1  # type: ignore[index]

    def test_plan_with_removed_kept(self) -> None:
        api = build_api()
        archive = archive_payload(api)
        api.service.vault.put("extra.json", {"e": 1})
        reply = api.handle(ROUTE_RESTORE_PLAN, {"archive": archive})
        assert reply.ok
        data = reply.data()
        assert data["counts"]["removed"] == 1  # type: ignore[index]

    def test_apply(self) -> None:
        api = build_api()
        archive = archive_payload(api)
        api.service.vault.put("notes/a.json", {"text": "local"}, revision=9)
        reply = api.handle(
            ROUTE_RESTORE_APPLY,
            {"archive": archive, "strategy": "keep-archive"},
        )
        assert reply.ok
        assert api.service.vault.require("notes/a.json").body["text"] == "hello"
        data = reply.data()
        assert data["outcome"]["applied"]  # type: ignore[index]


class TestSnapshotRoutes:
    def test_create_list_verify_prune(self) -> None:
        api = build_api()
        created = api.handle(ROUTE_SNAPSHOT_CREATE, {"label": "nightly", "tags": ["golden"]})
        assert created.status == STATUS_CREATED
        data = created.data()
        assert isinstance(data, dict)
        assert data["snapshot_id"] == "snap-000001"

        second = api.handle(ROUTE_SNAPSHOT_CREATE, {})
        assert second.status == STATUS_CREATED

        listed = api.handle(ROUTE_SNAPSHOT_LIST)
        assert listed.ok
        listing = listed.data()
        assert listing["count"] == 2  # type: ignore[index]

        verified = api.handle(ROUTE_SNAPSHOT_VERIFY, {"id": "snap-000001"})
        assert verified.ok
        assert verified.data()["ok"] is True  # type: ignore[index]

        pruned = api.handle(
            ROUTE_SNAPSHOT_PRUNE,
            {
                "max_snapshots": 1,
                "min_snapshots": 1,
                "keep_tagged": False,
                "keep_labeled": False,
            },
        )
        assert pruned.ok
        outcome = pruned.data()
        assert outcome["removed"] == ["snap-000001"]  # type: ignore[index]
        assert outcome["remaining"] == 1  # type: ignore[index]

    def test_verify_unknown_snapshot(self) -> None:
        reply = build_api().handle(ROUTE_SNAPSHOT_VERIFY, {"id": "snap-000099"})
        assert reply.status == STATUS_NOT_FOUND
        assert reply.error()["code"] == "not_found"

    def test_prune_invalid_policy(self) -> None:
        reply = build_api().handle(ROUTE_SNAPSHOT_PRUNE, {"max_snapshots": 0})
        assert reply.status == STATUS_BAD_REQUEST


class TestDocumentAndSystemRoutes:
    def test_documents_list(self) -> None:
        api = build_api()
        reply = api.handle(ROUTE_DOCUMENTS_LIST)
        assert reply.ok
        data = reply.data()
        assert data["total"] == 2  # type: ignore[index]
        assert data["collections"] == ["findings", "notes"]  # type: ignore[index]

    def test_documents_list_filtered(self) -> None:
        reply = build_api().handle(ROUTE_DOCUMENTS_LIST, {"collection": "notes"})
        data = reply.data()
        assert data["total"] == 1  # type: ignore[index]

    def test_validate(self) -> None:
        reply = build_api().handle(ROUTE_VALIDATE)
        assert reply.ok
        data = reply.data()
        assert data["ok"] is True  # type: ignore[index]

    def test_health(self) -> None:
        reply = build_api().handle(ROUTE_HEALTH)
        assert reply.ok
        data = reply.data()
        assert data["status"] == "ok"  # type: ignore[index]

    def test_helpers_delegate(self) -> None:
        api = build_api()
        assert api.health().ok
        assert api.validate().ok
        exported = api.export_archive(collections=["notes"])
        assert exported.ok
        imported = api.import_archive(exported.data()["archive"])  # type: ignore[index]
        assert imported.ok
        verified = api.verify_archive(exported.data()["archive"])  # type: ignore[index]
        assert verified.ok
        planned = api.plan_restore(exported.data()["archive"], strategy="keep-local")  # type: ignore[index]
        assert planned.ok
        applied = api.apply_restore(exported.data()["archive"], strategy="keep-local")  # type: ignore[index]
        assert applied.ok
        merged = api.merge_archives(
            exported.data()["archive"],  # type: ignore[index]
            exported.data()["archive"],  # type: ignore[index]
        )
        assert merged.ok

    def test_create_api_factory(self) -> None:
        api = create_api([LocalDocument(path="a.json", body={"a": 1})])
        reply = api.handle(ROUTE_DOCUMENTS_LIST)
        assert reply.ok
        assert reply.data()["total"] == 1  # type: ignore[index]

    def test_serialized_archive_text_is_accepted(self) -> None:
        api = build_api()
        archive_text = encode_archive(api.service.export())
        reply = api.handle(ROUTE_ARCHIVE_VERIFY, {"archive": archive_text})
        assert reply.ok
