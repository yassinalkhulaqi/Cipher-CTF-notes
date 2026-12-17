"""Tests for the portability value objects and their invariants."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from redscribe.v6.portability.types import (
    DEFAULT_COLLECTION,
    DEFAULT_REDACTION_KEYS,
    FORMAT_NAME,
    VAULT_SCHEMA,
    Archive,
    ArchiveDocument,
    ArchiveEntry,
    ArchiveIntegrityError,
    ArchiveManifest,
    ArchiveVersion,
    DiffKind,
    DuplicatePolicy,
    ExportOptions,
    ImportOptions,
    ImportResult,
    LocalDocument,
    MergeConflict,
    MergeStrategy,
    MigrationOutcome,
    MigrationStep,
    PortabilityEvent,
    RedactionOptions,
    ResolutionStrategy,
    RestoreEntry,
    RestoreOutcome,
    RestorePlan,
    RestorePolicy,
    RetentionPolicy,
    SnapshotRecord,
    body_digest,
    body_size,
    is_sha256,
    manifest_checksum,
    normalize_archive_path,
    normalize_collection,
    normalize_label,
    parse_schema_generation,
    render_schema,
    sha256_text,
)


def document(path: str = "notes/alpha.json", **body: object) -> ArchiveDocument:
    return ArchiveDocument(path=path, body=dict(body) or {"text": "hello"})


def archive_of(*documents: ArchiveDocument, label: str = "") -> Archive:
    return Archive.from_documents(documents, label=label)


class TestPathNormalization:
    def test_relative_paths_are_normalized(self) -> None:
        assert normalize_archive_path(" notes/alpha.json ") == "notes/alpha.json"
        assert normalize_archive_path("/notes//alpha.json/") == "notes/alpha.json"
        assert normalize_archive_path("./notes/alpha.json") == "notes/alpha.json"
        assert normalize_archive_path("notes\\alpha.json") == "notes/alpha.json"

    @pytest.mark.parametrize(
        "raw",
        ["", "   ", "/", "../etc/passwd", "notes/../alpha.json", "notes//../x", ".hidden"],
    )
    def test_rejected_paths(self, raw: str) -> None:
        with pytest.raises(ValueError):
            normalize_archive_path(raw)

    def test_path_length_limit(self) -> None:
        with pytest.raises(ValueError, match="exceeds"):
            normalize_archive_path("a" * 300)

    def test_non_text(self) -> None:
        with pytest.raises(ValueError, match="text"):
            normalize_archive_path(42)  # type: ignore[arg-type]

    def test_collection_normalization(self) -> None:
        assert normalize_collection(" Notes ") == "notes"
        assert normalize_collection("Findings 2024") == "findings-2024"
        with pytest.raises(ValueError, match="Invalid collection"):
            normalize_collection("bad/name")
        with pytest.raises(ValueError, match="1-"):
            normalize_collection("")

    def test_label_normalization(self) -> None:
        assert normalize_label("  nightly   backup ") == "nightly backup"
        with pytest.raises(ValueError, match="exceeds"):
            normalize_label("x" * 200)
        with pytest.raises(ValueError, match="text"):
            normalize_label(1)  # type: ignore[arg-type]


class TestDigests:
    def test_body_digest_is_canonical(self) -> None:
        assert body_digest({"a": 1, "b": 2}) == body_digest({"b": 2, "a": 1})
        assert body_digest({"a": 1}) != body_digest({"a": 2})

    def test_body_size_matches_digest_input(self) -> None:
        assert body_size({"a": 1}) == len('{"a":1}')

    def test_sha256_text(self) -> None:
        assert sha256_text("abc") == (
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        )

    def test_is_sha256(self) -> None:
        assert is_sha256("0" * 64)
        assert not is_sha256("0" * 63)
        assert not is_sha256("A" * 64)
        assert not is_sha256(None)

    def test_manifest_checksum_is_order_insensitive(self) -> None:
        first = ArchiveEntry.of("a.json", {"a": 1})
        second = ArchiveEntry.of("b.json", {"b": 2})
        left = manifest_checksum(ArchiveVersion.V3, VAULT_SCHEMA, (first, second))
        right = manifest_checksum(ArchiveVersion.V3, VAULT_SCHEMA, (second, first))
        assert left == right
        assert left != manifest_checksum(ArchiveVersion.V2, VAULT_SCHEMA, (first, second))


class TestEnums:
    def test_archive_version_parse(self) -> None:
        assert ArchiveVersion.parse(1) is ArchiveVersion.V1
        assert ArchiveVersion.parse("2") is ArchiveVersion.V2
        assert ArchiveVersion.parse(" v3 ") is ArchiveVersion.V3
        assert ArchiveVersion.V2.number == 2
        with pytest.raises(ValueError, match="Unsupported"):
            ArchiveVersion.parse(9)

    def test_entry_kind_parse(self) -> None:
        from redscribe.v6.portability.types import EntryKind

        assert EntryKind.parse(" DOCUMENT ") is EntryKind.DOCUMENT
        with pytest.raises(ValueError, match="Unknown entry kind"):
            EntryKind.parse("blob")

    def test_diff_kind_parse(self) -> None:
        assert DiffKind.parse("Conflict") is DiffKind.CONFLICT
        with pytest.raises(ValueError, match="Unknown diff kind"):
            DiffKind.parse("merged")

    def test_resolution_strategy_parse(self) -> None:
        assert ResolutionStrategy.parse("keep_archive") is ResolutionStrategy.KEEP_ARCHIVE
        assert ResolutionStrategy.parse("Rename-Both") is ResolutionStrategy.RENAME_BOTH
        with pytest.raises(ValueError, match="Unknown resolution"):
            ResolutionStrategy.parse("delete")

    def test_duplicate_policy_parse(self) -> None:
        assert DuplicatePolicy.parse("Skip") is DuplicatePolicy.SKIP
        with pytest.raises(ValueError, match="Unknown duplicate"):
            DuplicatePolicy.parse("merge")

    def test_merge_strategy_parse(self) -> None:
        assert MergeStrategy.parse("prefer_left") is MergeStrategy.PREFER_LEFT
        with pytest.raises(ValueError, match="Unknown merge"):
            MergeStrategy.parse("prefer-both")

    def test_schema_helpers(self) -> None:
        assert parse_schema_generation("v8") == 8
        assert parse_schema_generation("7") == 7
        assert render_schema(9) == "v9"
        with pytest.raises(ValueError, match="Invalid schema"):
            parse_schema_generation("eight")
        with pytest.raises(ValueError, match="positive"):
            render_schema(0)


class TestArchiveEntry:
    def test_of_derives_digest_and_size(self) -> None:
        entry = ArchiveEntry.of("notes/a.json", {"a": 1}, collection="notes", revision=3)
        assert entry.sha256 == body_digest({"a": 1})
        assert entry.size == body_size({"a": 1})
        assert entry.collection == "notes"
        assert entry.revision == 3
        assert entry.matches_body({"a": 1})
        assert not entry.matches_body({"a": 2})

    @pytest.mark.parametrize(
        ("digest", "size", "revision"),
        [
            ("x", 1, 1),
            ("0" * 64, -1, 1),
            ("0" * 64, 1, 0),
        ],
    )
    def test_invalid_entries(self, digest: str, size: int, revision: int) -> None:
        with pytest.raises(ValueError):
            ArchiveEntry(path="a.json", sha256=digest, size=size, revision=revision)

    def test_round_trip(self) -> None:
        entry = ArchiveEntry.of("a.json", {"a": 1})
        assert ArchiveEntry.from_dict(entry.as_dict()) == entry

    def test_from_dict_rejects_non_mapping(self) -> None:
        with pytest.raises(ValueError, match="mapping"):
            ArchiveEntry.from_dict([])  # type: ignore[arg-type]

    def test_immutable(self) -> None:
        entry = ArchiveEntry.of("a.json", {"a": 1})
        with pytest.raises(FrozenInstanceError):
            entry.size = 0  # type: ignore[misc]
        assert not hasattr(entry, "__dict__")


class TestArchiveManifest:
    def _entries(self) -> tuple[ArchiveEntry, ...]:
        return (
            ArchiveEntry.of("b.json", {"b": 2}),
            ArchiveEntry.of("a.json", {"a": 1}),
        )

    def test_entries_are_sorted(self) -> None:
        manifest = ArchiveManifest(entries=self._entries())
        assert manifest.paths == ("a.json", "b.json")
        assert manifest.generation == 3
        assert manifest.schema_generation == 8
        assert manifest.total_size == body_size({"a": 1}) + body_size({"b": 2})

    def test_checksum_is_computed_and_stable(self) -> None:
        first = ArchiveManifest(entries=self._entries())
        second = ArchiveManifest(entries=tuple(reversed(self._entries())))
        assert first.checksum == second.checksum
        assert is_sha256(first.checksum)

    def test_checksum_mismatch(self) -> None:
        with pytest.raises(ArchiveIntegrityError, match="Manifest checksum"):
            ArchiveManifest(entries=self._entries(), checksum="0" * 64)

    def test_duplicate_paths(self) -> None:
        entry = ArchiveEntry.of("a.json", {"a": 1})
        with pytest.raises(ValueError, match="Duplicate archive path"):
            ArchiveManifest(entries=(entry, entry))

    def test_lookup_helpers(self) -> None:
        manifest = ArchiveManifest(
            entries=(
                ArchiveEntry.of("notes/a.json", {"a": 1}, collection="notes"),
                ArchiveEntry.of("findings/b.json", {"b": 2}, collection="findings"),
            )
        )
        assert manifest.entry("notes/a.json") is not None
        assert manifest.entry("missing.json") is None
        assert manifest.collections() == ("findings", "notes")
        assert tuple(entry.path for entry in manifest.by_collection("notes")) == ("notes/a.json",)
        assert manifest.digest_map()["notes/a.json"] == body_digest({"a": 1})

    def test_with_label_keeps_checksum(self) -> None:
        manifest = ArchiveManifest(entries=self._entries())
        relabeled = manifest.with_label("nightly")
        assert relabeled.label == "nightly"
        assert relabeled.checksum == manifest.checksum

    def test_round_trip(self) -> None:
        manifest = ArchiveManifest(entries=self._entries(), label="backup", sequence=4)
        restored = ArchiveManifest.from_dict(manifest.as_dict())
        assert restored == manifest

    def test_invalid_sequence(self) -> None:
        with pytest.raises(ValueError, match="sequence"):
            ArchiveManifest(entries=(), sequence=-1)

    def test_from_dict_rejects_bad_entries(self) -> None:
        with pytest.raises(ValueError, match="sequence"):
            ArchiveManifest.from_dict({"entries": "nope"})


class TestArchiveDocuments:
    def test_document_digest_and_size(self) -> None:
        item = document("a.json", text="x")
        assert item.sha256 == body_digest({"text": "x"})
        assert item.size == body_size({"text": "x"})

    def test_body_is_copied(self) -> None:
        source = {"text": "x"}
        item = ArchiveDocument(path="a.json", body=source)
        source["text"] = "y"
        assert item.body == {"text": "x"}

    def test_invalid_body(self) -> None:
        with pytest.raises(ValueError, match="mapping"):
            ArchiveDocument(path="a.json", body=["x"])  # type: ignore[arg-type]

    def test_from_dict_errors(self) -> None:
        with pytest.raises(ValueError, match="mapping"):
            ArchiveDocument.from_dict([])  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="body"):
            ArchiveDocument.from_dict({"path": "a.json", "body": 1})

    def test_round_trip(self) -> None:
        item = document("a.json", text="x")
        assert ArchiveDocument.from_dict(item.as_dict()) == item


class TestArchive:
    def test_from_documents_builds_manifest(self) -> None:
        archive = Archive.from_documents(
            [document("b.json", b=2), document("a.json", a=1)],
            collections={"a.json": "notes"},
            revisions={"a.json": 4},
            label="backup",
        )
        assert archive.paths == ("a.json", "b.json")
        assert archive.collection_of("a.json") == "notes"
        assert archive.collection_of("b.json") == DEFAULT_COLLECTION
        assert archive.revision_of("a.json") == 4
        assert archive.entry("a.json") is not None
        assert archive.entry("missing") is None
        assert archive.get("a.json") == document("a.json", a=1)
        assert archive.get("missing") is None
        assert archive.collections() == ("documents", "notes")
        assert archive.checksum == archive.manifest.checksum
        assert archive.total_size == archive.manifest.total_size

    def test_duplicate_documents_rejected(self) -> None:
        with pytest.raises(ValueError, match="Duplicate archive document"):
            Archive(
                manifest=ArchiveManifest(entries=()),
                documents=(document("a.json"), document("a.json")),
            )

    def test_manifest_must_be_typed(self) -> None:
        with pytest.raises(ValueError, match="manifest"):
            Archive(manifest={})  # type: ignore[arg-type]

    def test_with_label_and_sequence(self) -> None:
        archive = archive_of(document(), label="one")
        assert archive.with_label("two").manifest.label == "two"
        stamped = archive.with_sequence(7)
        assert stamped.manifest.sequence == 7
        assert stamped.checksum == archive.checksum

    def test_summary_is_json_safe(self) -> None:
        summary = archive_of(document("a.json", text="x"), label="b").summary()
        assert summary["documents"] == 1
        assert summary["entries"] == 1
        assert summary["version"] == "v3"
        assert summary["schema"] == VAULT_SCHEMA
        assert summary["collections"] == [DEFAULT_COLLECTION]

    def test_as_dict_shape(self) -> None:
        payload = archive_of(document()).as_dict()
        assert payload["format"] == FORMAT_NAME
        assert isinstance(payload["manifest"], dict)
        assert isinstance(payload["documents"], list)


class TestLocalDocument:
    def test_defaults(self) -> None:
        item = LocalDocument(path="a.json", body={"a": 1})
        assert item.collection == DEFAULT_COLLECTION
        assert item.revision == 1
        assert item.sha256 == body_digest({"a": 1})
        assert item.size == body_size({"a": 1})

    def test_with_body_bumps_revision(self) -> None:
        item = LocalDocument(path="a.json", body={"a": 1}, revision=3)
        updated = item.with_body({"a": 2})
        assert updated.revision == 4
        assert item.revision == 3

    def test_invalid_revision(self) -> None:
        with pytest.raises(ValueError, match="revision"):
            LocalDocument(path="a.json", body={"a": 1}, revision=0)

    def test_round_trip(self) -> None:
        item = LocalDocument(path="a.json", body={"a": 1}, collection="notes", revision=2)
        assert LocalDocument.from_dict(item.as_dict()) == item

    def test_from_dict_errors(self) -> None:
        with pytest.raises(ValueError, match="mapping"):
            LocalDocument.from_dict([])  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="body"):
            LocalDocument.from_dict({"path": "a.json"})

    def test_archive_projection(self) -> None:
        item = LocalDocument(path="a.json", body={"a": 1})
        assert item.as_archive_document() == ArchiveDocument(path="a.json", body={"a": 1})


class TestRedactionOptions:
    def test_keys_are_normalized(self) -> None:
        options = RedactionOptions(keys=("Secret", " token ", "secret"))
        assert options.keys == ("secret", "token")
        assert options.matches("client_secret")
        assert options.matches("API_TOKEN")
        assert not options.matches("title")

    def test_requires_keys(self) -> None:
        with pytest.raises(ValueError, match="at least one key"):
            RedactionOptions(keys=())

    def test_replacement_rules(self) -> None:
        with pytest.raises(ValueError, match="blank"):
            RedactionOptions(replacement="  ")
        with pytest.raises(ValueError, match="too long"):
            RedactionOptions(replacement="x" * 65)

    def test_default_keys_cover_credentials(self) -> None:
        options = RedactionOptions()
        for key in ("password", "api_key", "authorization", "private_key"):
            assert key in DEFAULT_REDACTION_KEYS
            assert options.matches(key)

    def test_as_dict(self) -> None:
        payload = RedactionOptions().as_dict()
        assert payload["enabled"] is True
        assert isinstance(payload["keys"], list)


class TestExportOptions:
    def test_collections_are_normalized(self) -> None:
        options = ExportOptions(collections=(" Notes ", "notes", "Findings"))
        assert options.collections == ("findings", "notes")
        assert options.selects("notes")
        assert not options.selects("reports")

    def test_empty_selection_selects_everything(self) -> None:
        assert ExportOptions().selects("anything")

    def test_invalid_sequence(self) -> None:
        with pytest.raises(ValueError, match="sequence"):
            ExportOptions(sequence=-1)

    def test_redaction_must_be_typed(self) -> None:
        with pytest.raises(ValueError, match="Redaction"):
            ExportOptions(redaction="yes")  # type: ignore[arg-type]

    def test_as_dict(self) -> None:
        payload = ExportOptions(collections=("notes",), redaction=RedactionOptions()).as_dict()
        assert payload["collections"] == ["notes"]
        assert payload["redaction"] is not None


class TestImportOptionsAndResult:
    def test_policy_is_parsed(self) -> None:
        assert ImportOptions(duplicates="SKIP").duplicates is DuplicatePolicy.SKIP

    def test_allow_upgrade_must_be_bool(self) -> None:
        with pytest.raises(ValueError, match="boolean"):
            ImportOptions(allow_schema_upgrade=1)  # type: ignore[arg-type]

    def test_result_touched(self) -> None:
        result = ImportResult(
            imported=("a",),
            overwritten=("b",),
            renamed={"c": "c.archive"},
        )
        assert result.touched == 3
        assert result.as_dict()["renamed"] == {"c": "c.archive"}

    def test_result_defaults(self) -> None:
        result = ImportResult()
        assert result.touched == 0
        assert result.issues == ()


class TestRestoreTypes:
    def test_policy_defaults(self) -> None:
        policy = RestorePolicy()
        assert policy.default_strategy is ResolutionStrategy.KEEP_LOCAL
        assert policy.delete_extra is False
        with pytest.raises(ValueError, match="boolean"):
            RestorePolicy(delete_extra=1)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="suffix"):
            RestorePolicy(rename_suffix="")

    def test_entry_resolution(self) -> None:
        entry = RestoreEntry(
            path="a.json",
            kind=DiffKind.CONFLICT,
            local_sha256="a" * 64,
            archive_sha256="b" * 64,
        )
        assert entry.needs_resolution
        resolved = entry.with_resolution("keep-archive")
        assert resolved.resolution is ResolutionStrategy.KEEP_ARCHIVE
        assert resolved.target_path == "a.json"
        with pytest.raises(ValueError, match="not a conflict"):
            RestoreEntry(path="b.json", kind=DiffKind.ADDED).with_resolution("keep-local")

    def test_entry_validates_digests(self) -> None:
        with pytest.raises(ValueError, match="local_sha256"):
            RestoreEntry(path="a.json", kind=DiffKind.ADDED, local_sha256="zz")

    def test_plan_counts_and_readiness(self) -> None:
        plan = RestorePlan(
            entries=(
                RestoreEntry(path="a.json", kind=DiffKind.ADDED, archive_sha256="a" * 64),
                RestoreEntry(
                    path="b.json",
                    kind=DiffKind.CONFLICT,
                    local_sha256="b" * 64,
                    archive_sha256="c" * 64,
                ),
            )
        )
        assert plan.total == 2
        assert plan.counts()["conflict"] == 1
        assert not plan.is_ready
        assert len(plan.pending()) == 1
        assert "unresolved" in plan.summary()
        resolved = plan.with_defaults()
        assert resolved.is_ready
        assert resolved.checksum != plan.checksum

    def test_plan_entries_are_sorted(self) -> None:
        plan = RestorePlan(
            entries=(
                RestoreEntry(path="b.json", kind=DiffKind.ADDED, archive_sha256="a" * 64),
                RestoreEntry(path="a.json", kind=DiffKind.ADDED, archive_sha256="a" * 64),
            )
        )
        assert tuple(entry.path for entry in plan.entries) == ("a.json", "b.json")

    def test_plan_duplicate_paths(self) -> None:
        entry = RestoreEntry(path="a.json", kind=DiffKind.ADDED, archive_sha256="a" * 64)
        with pytest.raises(ValueError, match="Duplicate plan path"):
            RestorePlan(entries=(entry, entry))

    def test_plan_unknown_resolution(self) -> None:
        with pytest.raises(KeyError, match="Unknown plan path"):
            RestorePlan().with_resolution("missing.json", "keep-local")

    def test_plan_checksum_tamper(self) -> None:
        plan = RestorePlan(
            entries=(RestoreEntry(path="a.json", kind=DiffKind.ADDED, archive_sha256="a" * 64),)
        )
        with pytest.raises(ArchiveIntegrityError, match="plan checksum"):
            RestorePlan(entries=plan.entries, checksum="0" * 64)

    def test_outcome_normalizes(self) -> None:
        left = LocalDocument(path="b.json", body={"b": 1})
        right = LocalDocument(path="a.json", body={"a": 1})
        outcome = RestoreOutcome(documents=(left, right), renamed={"a.json": "a.archive.json"})
        assert tuple(item.path for item in outcome.documents) == ("a.json", "b.json")
        assert outcome.as_dict()["documents"] == 2

    def test_plan_as_dict(self) -> None:
        plan = RestorePlan(
            entries=(RestoreEntry(path="a.json", kind=DiffKind.ADDED, archive_sha256="a" * 64),)
        )
        payload = plan.as_dict()
        assert payload["ready"] is True
        assert payload["counts"]["added"] == 1
        assert payload["schema"] == VAULT_SCHEMA


class TestMergeTypes:
    def test_conflict_kept_both(self) -> None:
        conflict = MergeConflict(
            path="a.json",
            left_sha256="a" * 64,
            right_sha256="b" * 64,
            left_path="a.json",
            right_path="a.archive.json",
        )
        assert conflict.kept_both
        assert conflict.as_dict()["kept_both"] is True
        prefer = MergeConflict(
            path="a.json",
            left_sha256="a" * 64,
            right_sha256="b" * 64,
            resolution=MergeStrategy.PREFER_LEFT,
            left_path="a.json",
            right_path="",
        )
        assert not prefer.kept_both
        assert prefer.right_path == ""

    def test_conflict_validates_digest(self) -> None:
        with pytest.raises(ValueError, match="left_sha256"):
            MergeConflict(path="a.json", left_sha256="nope", right_sha256="b" * 64)


class TestRetentionAndSnapshots:
    def _snapshot(self, identifier: str, sequence: int, **kwargs: object) -> SnapshotRecord:
        archive = archive_of(document(f"{identifier}.json", id=identifier))
        return SnapshotRecord(
            snapshot_id=identifier,
            sequence=sequence,
            archive=archive,
            **kwargs,  # type: ignore[arg-type]
        )

    def test_should_keep_respects_floor_and_cap(self) -> None:
        policy = RetentionPolicy(max_snapshots=3, min_snapshots=1, keep_tagged=False)
        record = self._snapshot("snap-000004", 4)
        assert policy.should_keep(record, 0)
        assert policy.should_keep(record, 2)
        assert not policy.should_keep(record, 3)

    def test_labeled_and_tagged_survive_beyond_cap(self) -> None:
        policy = RetentionPolicy(max_snapshots=2, min_snapshots=1)
        labeled = self._snapshot("snap-000001", 1, label="keep")
        tagged = self._snapshot("snap-000002", 2, tags=("golden",))
        plain = self._snapshot("snap-000003", 3)
        assert policy.should_keep(labeled, 5)
        assert policy.should_keep(tagged, 6)
        assert not policy.should_keep(plain, 7)

    def test_invalid_policies(self) -> None:
        with pytest.raises(ValueError, match="positive integer"):
            RetentionPolicy(max_snapshots=0)
        with pytest.raises(ValueError, match="cannot exceed"):
            RetentionPolicy(max_snapshots=2, min_snapshots=3)
        with pytest.raises(ValueError, match="100"):
            RetentionPolicy(max_snapshots=101)

    def test_record_normalizes_tags(self) -> None:
        record = self._snapshot("snap-000001", 1, tags=("Gold", " gold ", "nightly"))
        assert record.tags == ("gold", "nightly")
        assert record.as_dict()["documents"] == 1

    def test_record_validates_id(self) -> None:
        with pytest.raises(ValueError, match="snapshot id"):
            SnapshotRecord(snapshot_id="bad id", sequence=1, archive=archive_of(document()))

    def test_record_requires_positive_sequence(self) -> None:
        with pytest.raises(ValueError, match="sequence"):
            SnapshotRecord(snapshot_id="snap-000001", sequence=0, archive=archive_of(document()))


class TestMigrationAndEvents:
    def test_step_must_move_forward(self) -> None:
        step = MigrationStep(ArchiveVersion.V1, ArchiveVersion.V2, "wrap documents")
        assert step.as_dict()["target"] == "v2"
        with pytest.raises(ValueError, match="forward"):
            MigrationStep(ArchiveVersion.V2, ArchiveVersion.V1, "backwards")
        with pytest.raises(ValueError, match="description"):
            MigrationStep(ArchiveVersion.V1, ArchiveVersion.V2, " ")

    def test_outcome_already_current(self) -> None:
        outcome = MigrationOutcome(
            archive=archive_of(document()),
            source=ArchiveVersion.V3,
            target=ArchiveVersion.V3,
        )
        assert outcome.already_current
        assert outcome.as_dict()["steps"] == []

    def test_event_validation(self) -> None:
        event = PortabilityEvent(sequence=1, action="archive.export", detail={"documents": 1})
        assert event.as_dict()["detail"] == {"documents": 1}
        with pytest.raises(ValueError, match="sequence"):
            PortabilityEvent(sequence=0, action="x")
        with pytest.raises(ValueError, match="action"):
            PortabilityEvent(sequence=1, action=" ")
