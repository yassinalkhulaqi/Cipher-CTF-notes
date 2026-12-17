"""Tests for archive, plan and merge validators."""

from __future__ import annotations

from redscribe.v6.portability.types import (
    Archive,
    ArchiveDocument,
    ArchiveEntry,
    ArchiveManifest,
    DiffKind,
    ExportOptions,
    LocalDocument,
    MergeConflict,
    MergeResult,
    MergeStrategy,
    RedactionOptions,
    RestoreEntry,
    RestorePlan,
    body_digest,
)
from redscribe.v6.portability.validation import (
    CODE_DUPLICATE_DOCUMENT,
    CODE_DUPLICATE_TARGET,
    CODE_EMPTY_SELECTION,
    CODE_INCOMPATIBLE_SCHEMA,
    CODE_INVALID_DIGEST,
    CODE_INVALID_FORMAT,
    CODE_INVALID_PATH,
    CODE_INVALID_TYPE,
    CODE_MANIFEST_MISMATCH,
    CODE_MISSING_DOCUMENT,
    CODE_ORPHAN_DOCUMENT,
    CODE_SIZE_MISMATCH,
    CODE_UNKNOWN_COLLECTION,
    CODE_UNRESOLVED_CONFLICT,
    check_schema_compatibility,
    collection_names,
    redact_body,
    summarize_report,
    validate_archive_path,
    validate_archive_payload,
    validate_body,
    validate_entry_payload,
    validate_export_selection,
    validate_merge_result,
    validate_restore_plan,
    validate_schema_label,
    validate_sha256,
    verify_archive,
)


def doc(path: str = "notes/a.json", **body: object) -> ArchiveDocument:
    return ArchiveDocument(path=path, body=dict(body) or {"text": "hello"})


def archive_of(*documents: ArchiveDocument) -> Archive:
    return Archive.from_documents(documents)


def codes(report: object) -> set[str]:
    return {issue.code for issue in report.issues}  # type: ignore[attr-defined]


class TestPrimitiveValidators:
    def test_archive_path(self) -> None:
        assert validate_archive_path("notes/a.json") == ()
        assert {issue.code for issue in validate_archive_path("../escape")} == {CODE_INVALID_PATH}
        assert {issue.code for issue in validate_archive_path(1)} == {CODE_INVALID_TYPE}

    def test_sha256(self) -> None:
        assert validate_sha256("0" * 64) == ()
        assert validate_sha256("0" * 63)[0].code == CODE_INVALID_DIGEST
        assert validate_sha256(None)[0].code == CODE_INVALID_TYPE

    def test_schema_label(self) -> None:
        assert validate_schema_label("v8") == ()
        assert validate_schema_label("eight")[0].code == "invalid_value"
        assert validate_schema_label(8)[0].code == CODE_INVALID_TYPE

    def test_body(self) -> None:
        assert validate_body({"a": 1}).ok
        assert not validate_body([]).ok
        assert not validate_body({}).ok
        assert not validate_body({"a": object()}).ok
        assert validate_body({"password": "x"}).ok

    def test_entry_payload(self) -> None:
        entry = ArchiveEntry.of("a.json", {"a": 1})
        assert validate_entry_payload(entry.as_dict()).ok
        report = validate_entry_payload({"path": "../x", "sha256": "nope", "size": -1})
        assert {CODE_INVALID_PATH, CODE_INVALID_DIGEST} <= codes(report)
        assert validate_entry_payload([]).issues[0].code == CODE_INVALID_TYPE

    def test_entry_payload_missing_fields(self) -> None:
        report = validate_entry_payload({})
        assert sum(1 for issue in report.issues if issue.code == "missing_field") == 3


class TestArchivePayloadValidation:
    def test_valid_payload(self) -> None:
        assert validate_archive_payload(archive_of(doc()).as_dict()).ok

    def test_rejects_non_mapping(self) -> None:
        assert validate_archive_payload([]).issues[0].code == CODE_INVALID_TYPE

    def test_rejects_unknown_format(self) -> None:
        payload = archive_of(doc()).as_dict()
        payload["format"] = "other.archive"
        assert CODE_INVALID_FORMAT in codes(validate_archive_payload(payload))

    def test_requires_manifest(self) -> None:
        payload = archive_of(doc()).as_dict()
        del payload["manifest"]
        assert "missing_field" in codes(validate_archive_payload(payload))

    def test_manifest_entries_must_be_sequence(self) -> None:
        payload = archive_of(doc()).as_dict()
        payload["manifest"] = {"entries": "nope"}  # type: ignore[dict-item]
        assert CODE_INVALID_TYPE in codes(validate_archive_payload(payload))

    def test_duplicate_manifest_paths(self) -> None:
        entry = ArchiveEntry.of("a.json", {"a": 1})
        payload = {
            "format": "redscribe.archive",
            "manifest": {"entries": [entry.as_dict(), entry.as_dict()]},
            "documents": [],
        }
        assert "duplicate_path" in codes(validate_archive_payload(payload))

    def test_documents_must_be_sequence(self) -> None:
        payload = archive_of(doc()).as_dict()
        payload["documents"] = {"a.json": {}}  # type: ignore[dict-item]
        assert CODE_INVALID_TYPE in codes(validate_archive_payload(payload))

    def test_duplicate_documents(self) -> None:
        item = doc("a.json")
        payload = {
            "format": "redscribe.archive",
            "manifest": {"entries": []},
            "documents": [item.as_dict(), item.as_dict()],
        }
        assert CODE_DUPLICATE_DOCUMENT in codes(validate_archive_payload(payload))

    def test_invalid_document_body(self) -> None:
        payload = {
            "format": "redscribe.archive",
            "manifest": {"entries": []},
            "documents": [{"path": "a.json", "body": 1}],
        }
        assert CODE_INVALID_TYPE in codes(validate_archive_payload(payload))


class TestVerifyArchive:
    def test_valid_archive(self) -> None:
        report = verify_archive(archive_of(doc("a.json"), doc("b.json", x=2)))
        assert report.ok
        assert report.issues == ()

    def test_missing_document(self) -> None:
        entry = ArchiveEntry.of("a.json", {"a": 1})
        other = ArchiveEntry.of("b.json", {"b": 2})
        archive = Archive(
            manifest=ArchiveManifest(entries=(entry, other)),
            documents=(doc("a.json", a=1),),
        )
        assert CODE_MISSING_DOCUMENT in codes(verify_archive(archive))

    def test_orphan_document(self) -> None:
        entry = ArchiveEntry.of("a.json", {"a": 1})
        archive = Archive(
            manifest=ArchiveManifest(entries=(entry,)),
            documents=(doc("a.json", a=1), doc("b.json", b=2)),
        )
        assert CODE_ORPHAN_DOCUMENT in codes(verify_archive(archive))

    def test_digest_mismatch(self) -> None:
        entry = ArchiveEntry.of("a.json", {"a": 1})
        archive = Archive(
            manifest=ArchiveManifest(entries=(entry,)),
            documents=(doc("a.json", a=2),),
        )
        assert CODE_INVALID_DIGEST in codes(verify_archive(archive))

    def test_size_mismatch(self) -> None:
        entry = ArchiveEntry(
            path="a.json",
            sha256=body_digest({"a": 1}),
            size=999,
        )
        archive = Archive(
            manifest=ArchiveManifest(entries=(entry,)),
            documents=(doc("a.json", a=1),),
        )
        assert CODE_SIZE_MISMATCH in codes(verify_archive(archive))

    def test_manifest_checksum_tamper(self) -> None:
        entry = ArchiveEntry.of("a.json", {"a": 1})
        manifest = ArchiveManifest(entries=(entry,))
        object.__setattr__(manifest, "checksum", "0" * 64)
        archive = Archive(manifest=manifest, documents=(doc("a.json", a=1),))
        assert CODE_MANIFEST_MISMATCH in codes(verify_archive(archive))

    def test_newer_schema_is_rejected(self) -> None:
        archive = Archive.from_documents([doc()], schema="v9")
        assert CODE_INCOMPATIBLE_SCHEMA in codes(verify_archive(archive))

    def test_older_schema_is_a_warning(self) -> None:
        archive = Archive.from_documents([doc()], schema="v7")
        report = verify_archive(archive)
        assert not report.errors
        assert report.warnings

    def test_empty_archive_warns(self) -> None:
        archive = Archive(manifest=ArchiveManifest(entries=()), documents=())
        assert verify_archive(archive).warnings


class TestSchemaCompatibility:
    def test_equal(self) -> None:
        assert check_schema_compatibility("v8").ok

    def test_older_is_upgradeable(self) -> None:
        report = check_schema_compatibility("v7")
        assert not report.errors
        assert report.warnings[0].code == "warning"

    def test_older_strict(self) -> None:
        report = check_schema_compatibility("v7", allow_upgrade=False)
        assert CODE_INCOMPATIBLE_SCHEMA in codes(report)

    def test_newer_is_rejected(self) -> None:
        assert CODE_INCOMPATIBLE_SCHEMA in codes(check_schema_compatibility("v9"))

    def test_invalid(self) -> None:
        assert check_schema_compatibility("nine").issues[0].code == "invalid_value"
        assert check_schema_compatibility(9).issues[0].code == CODE_INVALID_TYPE


class TestExportSelection:
    def _documents(self) -> tuple[LocalDocument, ...]:
        return (
            LocalDocument(path="notes/a.json", body={"a": 1}, collection="notes"),
            LocalDocument(path="findings/b.json", body={"b": 2}, collection="findings"),
        )

    def test_unknown_collection(self) -> None:
        report = validate_export_selection(
            self._documents(), ExportOptions(collections=("reports",))
        )
        assert CODE_UNKNOWN_COLLECTION in codes(report)

    def test_empty_selection(self) -> None:
        documents = (LocalDocument(path="notes/a.json", body={"a": 1}, collection="notes"),)
        report = validate_export_selection(documents, ExportOptions(collections=("findings",)))
        assert CODE_EMPTY_SELECTION in codes(report)

    def test_valid_selection(self) -> None:
        report = validate_export_selection(self._documents(), ExportOptions(collections=("notes",)))
        assert report.ok

    def test_collection_names(self) -> None:
        assert collection_names(self._documents()) == ("findings", "notes")


class TestRestorePlanValidation:
    def _conflict(self, path: str = "a.json") -> RestoreEntry:
        return RestoreEntry(
            path=path,
            kind=DiffKind.CONFLICT,
            local_sha256="a" * 64,
            archive_sha256="b" * 64,
        )

    def test_unresolved_conflict(self) -> None:
        report = validate_restore_plan(RestorePlan(entries=(self._conflict(),)))
        assert CODE_UNRESOLVED_CONFLICT in codes(report)

    def test_resolved_conflict(self) -> None:
        plan = RestorePlan(entries=(self._conflict(),)).with_defaults()
        assert validate_restore_plan(plan).ok

    def test_duplicate_targets(self) -> None:
        first = self._conflict("a.json").with_resolution("rename-both", target_path="shared.json")
        second = self._conflict("b.json").with_resolution("rename-both", target_path="shared.json")
        report = validate_restore_plan(RestorePlan(entries=(first, second)))
        assert CODE_DUPLICATE_TARGET in codes(report)

    def test_rename_target_collides_with_plan_path(self) -> None:
        entry = self._conflict("a.json").with_resolution("rename-both", target_path="b.json")
        other = RestoreEntry(path="b.json", kind=DiffKind.ADDED, archive_sha256="c" * 64)
        report = validate_restore_plan(RestorePlan(entries=(entry, other)))
        assert CODE_DUPLICATE_TARGET in codes(report)

    def test_invalid_rows(self) -> None:
        added = RestoreEntry(path="a.json", kind=DiffKind.ADDED, local_sha256="a" * 64)
        assert validate_restore_plan(RestorePlan(entries=(added,))).issues
        removed = RestoreEntry(path="b.json", kind=DiffKind.REMOVED, archive_sha256="a" * 64)
        assert validate_restore_plan(RestorePlan(entries=(removed,))).issues
        changed = RestoreEntry(path="c.json", kind=DiffKind.CHANGED, local_sha256="a" * 64)
        assert validate_restore_plan(RestorePlan(entries=(changed,))).issues


class TestMergeValidation:
    def _archive(self) -> Archive:
        return archive_of(doc("a.json", a=1))

    def test_valid_merge(self) -> None:
        result = MergeResult(archive=self._archive(), merged=1)
        assert validate_merge_result(result).ok

    def test_inconsistent_conflicts(self) -> None:
        conflict = MergeConflict(
            path="a.json",
            left_sha256="a" * 64,
            right_sha256="b" * 64,
            resolution=MergeStrategy.PREFER_LEFT,
            left_path="a.json",
            right_path="b.json",
        )
        assert not validate_merge_result(
            MergeResult(archive=self._archive(), conflicts=(conflict,))
        ).ok

    def test_duplicate_conflicts(self) -> None:
        conflict = MergeConflict(
            path="a.json",
            left_sha256="a" * 64,
            right_sha256="b" * 64,
            resolution=MergeStrategy.KEEP_BOTH,
            left_path="a.json",
            right_path="a.archive.json",
        )
        report = validate_merge_result(
            MergeResult(archive=self._archive(), conflicts=(conflict, conflict))
        )
        assert not report.ok


class TestRedaction:
    def test_nested_redaction(self) -> None:
        body = {
            "title": "note",
            "password": "hunter2",
            "nested": {"api_key": "k", "items": [{"token": "t"}, {"safe": "s"}]},
        }
        rendered = redact_body(body, RedactionOptions())
        assert rendered["title"] == "note"
        assert rendered["password"] == "[REDACTED]"
        nested = rendered["nested"]
        assert isinstance(nested, dict)
        assert nested["api_key"] == "[REDACTED]"
        assert nested["items"] == [{"token": "[REDACTED]"}, {"safe": "s"}]

    def test_disabled_still_copies(self) -> None:
        body = {"password": "x"}
        rendered = redact_body(body, RedactionOptions(enabled=False))
        assert rendered == body
        assert rendered is not body

    def test_custom_replacement(self) -> None:
        rendered = redact_body(
            {"secret": "x"},
            RedactionOptions(replacement="***"),
        )
        assert rendered == {"secret": "***"}


class TestSummaries:
    def test_summarize_report(self) -> None:
        report = verify_archive(Archive.from_documents([doc()], schema="v7"))
        summary = summarize_report(report)
        assert summary["ok"] is True
        assert summary["warnings"] >= 1
        assert "warning" in summary["codes"]

    def test_digest_helper_matches_entry(self) -> None:
        entry = ArchiveEntry.of("a.json", {"a": 1})
        assert entry.sha256 == body_digest({"a": 1})
