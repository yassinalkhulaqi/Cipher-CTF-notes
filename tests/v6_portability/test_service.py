"""Tests for import, restore planning, merge and the portability service."""

from __future__ import annotations

import pytest

from redscribe.v6.foundation.types import canonical_json
from redscribe.v6.portability.service import (
    PortabilityConfig,
    PortabilityService,
    apply_restore_plan,
    create_service,
    diff_vault,
    equivalent_vaults,
    import_into_vault,
    merge_archives,
)
from redscribe.v6.portability.storage import DocumentVault, decode_archive, encode_archive
from redscribe.v6.portability.types import (
    Archive,
    ArchiveDocument,
    ArchiveIntegrityError,
    DiffKind,
    DuplicatePolicy,
    ExportOptions,
    ImportOptions,
    LocalDocument,
    MergeStrategy,
    PortabilityError,
    RedactionOptions,
    ResolutionStrategy,
    RestorePolicy,
    RetentionPolicy,
)


def doc(path: str = "notes/a.json", **body: object) -> ArchiveDocument:
    return ArchiveDocument(path=path, body=dict(body) or {"text": "hello"})


def archive_of(
    *documents: ArchiveDocument,
    collections: dict[str, str] | None = None,
    revisions: dict[str, int] | None = None,
    label: str = "",
    schema: str = "v8",
) -> Archive:
    return Archive.from_documents(
        documents,
        collections=collections,
        revisions=revisions,
        label=label,
        schema=schema,
    )


def vault_of(*documents: LocalDocument) -> DocumentVault:
    return DocumentVault(documents)


class TestImport:
    def test_import_into_empty_vault(self) -> None:
        archive = archive_of(doc("notes/a.json", a=1), doc("findings/b.json", b=2))
        vault = DocumentVault()
        result = import_into_vault(archive, vault)
        assert result.imported == ("findings/b.json", "notes/a.json")
        assert result.skipped == ()
        assert result.checksum == archive.checksum
        assert len(vault) == 2

    def test_import_preserves_revisions(self) -> None:
        archive = archive_of(doc("a.json", a=1), revisions={"a.json": 4})
        vault = DocumentVault()
        import_into_vault(archive, vault)
        assert vault.require("a.json").revision == 4

    def test_identical_duplicate_is_skipped(self) -> None:
        archive = archive_of(doc("a.json", a=1))
        vault = vault_of(LocalDocument(path="a.json", body={"a": 1}))
        result = import_into_vault(archive, vault)
        assert result.skipped == ("a.json",)
        assert result.imported == ()

    def test_differing_duplicate_skip_policy(self) -> None:
        archive = archive_of(doc("a.json", a=2))
        vault = vault_of(LocalDocument(path="a.json", body={"a": 1}))
        result = import_into_vault(archive, vault, ImportOptions(duplicates=DuplicatePolicy.SKIP))
        assert result.skipped == ("a.json",)
        assert vault.require("a.json").body == {"a": 1}

    def test_differing_duplicate_overwrite_policy(self) -> None:
        archive = archive_of(doc("a.json", a=2))
        vault = vault_of(LocalDocument(path="a.json", body={"a": 1}))
        result = import_into_vault(
            archive, vault, ImportOptions(duplicates=DuplicatePolicy.OVERWRITE)
        )
        assert result.overwritten == ("a.json",)
        assert vault.require("a.json").body == {"a": 2}
        assert vault.require("a.json").revision == 2

    def test_differing_duplicate_rename_policy(self) -> None:
        archive = archive_of(doc("notes/a.json", a=2))
        vault = vault_of(LocalDocument(path="notes/a.json", body={"a": 1}))
        result = import_into_vault(archive, vault, ImportOptions(duplicates=DuplicatePolicy.RENAME))
        assert result.renamed == {"notes/a.json": "notes/a.archive.json"}
        assert vault.require("notes/a.archive.json").body == {"a": 2}
        assert vault.require("notes/a.json").body == {"a": 1}

    def test_differing_duplicate_error_policy(self) -> None:
        archive = archive_of(doc("a.json", a=2))
        vault = vault_of(LocalDocument(path="a.json", body={"a": 1}))
        with pytest.raises(PortabilityError, match="overwrite") as captured:
            import_into_vault(archive, vault, ImportOptions(duplicates=DuplicatePolicy.ERROR))
        assert captured.value.code == "duplicate_document"
        assert vault.require("a.json").body == {"a": 1}

    def test_invalid_archive_leaves_vault_untouched(self) -> None:
        entry = archive_of(doc("a.json", a=1)).manifest.entries[0]
        from redscribe.v6.portability.types import ArchiveManifest

        broken = Archive(manifest=ArchiveManifest(entries=(entry,)), documents=())
        vault = DocumentVault()
        with pytest.raises(ArchiveIntegrityError, match="no document"):
            import_into_vault(broken, vault)
        assert len(vault) == 0

    def test_newer_schema_rejected(self) -> None:
        with pytest.raises(ArchiveIntegrityError, match="newer"):
            import_into_vault(archive_of(doc(), schema="v9"), DocumentVault())

    def test_older_schema_imports_with_warning(self) -> None:
        result = import_into_vault(archive_of(doc(), schema="v7"), DocumentVault())
        assert result.touched == 1
        assert any(issue.code == "warning" for issue in result.issues)

    def test_older_schema_strict(self) -> None:
        with pytest.raises(ArchiveIntegrityError, match="upgraded"):
            import_into_vault(
                archive_of(doc(), schema="v7"),
                DocumentVault(),
                ImportOptions(allow_schema_upgrade=False),
            )


class TestRestorePlanning:
    def _local(self) -> DocumentVault:
        return vault_of(
            LocalDocument(path="unchanged.json", body={"v": 1}, revision=1),
            LocalDocument(path="changed.json", body={"v": 1}, revision=1),
            LocalDocument(path="conflict.json", body={"v": 2}, revision=5),
            LocalDocument(path="removed.json", body={"v": 1}, revision=1),
        )

    def _archive(self) -> Archive:
        return archive_of(
            doc("unchanged.json", v=1),
            doc("changed.json", v=2),
            doc("conflict.json", v=9),
            doc("added.json", v=1),
            revisions={"changed.json": 3, "conflict.json": 2, "unchanged.json": 1},
        )

    def test_classification(self) -> None:
        plan = diff_vault(self._archive(), self._local())
        kinds = {entry.path: entry.kind for entry in plan.entries}
        assert kinds["added.json"] is DiffKind.ADDED
        assert kinds["removed.json"] is DiffKind.REMOVED
        assert kinds["unchanged.json"] is DiffKind.UNCHANGED
        assert kinds["changed.json"] is DiffKind.CHANGED
        assert kinds["conflict.json"] is DiffKind.CONFLICT
        assert plan.counts() == {
            "added": 1,
            "removed": 1,
            "changed": 1,
            "unchanged": 1,
            "conflict": 1,
        }
        assert len(plan.pending()) == 1
        assert not plan.is_ready

    def test_collection_is_carried(self) -> None:
        archive = archive_of(
            doc("notes/a.json", a=1),
            collections={"notes/a.json": "notes"},
        )
        plan = diff_vault(archive, DocumentVault())
        assert plan.entries[0].collection == "notes"

    def test_mapping_input(self) -> None:
        local = {"a.json": LocalDocument(path="a.json", body={"a": 1})}
        plan = diff_vault(archive_of(doc("a.json", a=2)), local)
        assert plan.entries[0].kind is DiffKind.CONFLICT

    def test_policy_is_attached(self) -> None:
        policy = RestorePolicy(default_strategy=ResolutionStrategy.KEEP_ARCHIVE)
        plan = diff_vault(self._archive(), self._local(), policy)
        assert plan.policy is policy


class TestRestoreApplication:
    def _archive(self) -> Archive:
        return archive_of(
            doc("added.json", v=1),
            doc("conflict.json", v=9),
            revisions={"added.json": 2, "conflict.json": 1},
        )

    def _local(self) -> DocumentVault:
        return vault_of(
            LocalDocument(path="conflict.json", body={"v": 2}, revision=5),
            LocalDocument(path="removed.json", body={"v": 1}, revision=1),
        )

    def test_added_is_written_and_removed_is_kept(self) -> None:
        archive = self._archive()
        plan = diff_vault(archive, self._local()).with_defaults()
        outcome = apply_restore_plan(plan, archive, self._local())
        paths = tuple(document.path for document in outcome.documents)
        assert "added.json" in paths
        assert "removed.json" in paths
        assert "removed.json" in outcome.kept
        assert "conflict.json" in outcome.kept
        assert "added.json" in outcome.applied

    def test_delete_extra_removes(self) -> None:
        archive = self._archive()
        policy = RestorePolicy(delete_extra=True)
        plan = diff_vault(archive, self._local(), policy).with_defaults()
        outcome = apply_restore_plan(plan, archive, self._local())
        assert outcome.removed == ("removed.json",)

    def test_keep_local(self) -> None:
        archive = self._archive()
        plan = diff_vault(archive, self._local())
        resolved = plan.with_resolution("conflict.json", ResolutionStrategy.KEEP_LOCAL)
        outcome = apply_restore_plan(resolved, archive, self._local())
        local = {document.path: document for document in outcome.documents}
        assert local["conflict.json"].body == {"v": 2}

    def test_keep_archive(self) -> None:
        archive = self._archive()
        plan = diff_vault(archive, self._local())
        resolved = plan.with_resolution("conflict.json", "keep-archive")
        outcome = apply_restore_plan(resolved, archive, self._local())
        local = {document.path: document for document in outcome.documents}
        assert local["conflict.json"].body == {"v": 9}

    def test_rename_both(self) -> None:
        archive = self._archive()
        plan = diff_vault(archive, self._local())
        resolved = plan.with_resolution("conflict.json", "rename-both")
        outcome = apply_restore_plan(resolved, archive, self._local())
        local = {document.path: document for document in outcome.documents}
        assert local["conflict.json"].body == {"v": 2}
        assert local["conflict.archive.json"].body == {"v": 9}
        assert outcome.renamed == {"conflict.json": "conflict.archive.json"}

    def test_rename_both_with_explicit_target(self) -> None:
        archive = self._archive()
        plan = diff_vault(archive, self._local())
        resolved = plan.with_resolution(
            "conflict.json", "rename-both", target_path="kept/local.json"
        )
        outcome = apply_restore_plan(resolved, archive, self._local())
        assert outcome.renamed == {"conflict.json": "kept/local.json"}

    def test_unresolved_conflict_rejected(self) -> None:
        archive = self._archive()
        plan = diff_vault(archive, self._local())
        with pytest.raises(PortabilityError, match=r"unresolved|requires") as captured:
            apply_restore_plan(plan, archive, self._local())
        assert captured.value.code == "invalid_plan"

    def test_vault_untouched_on_failure(self) -> None:
        archive = self._archive()
        vault = self._local()
        before = vault.paths()
        plan = diff_vault(archive, vault)
        with pytest.raises(PortabilityError):
            apply_restore_plan(plan, archive, vault)
        assert vault.paths() == before


class TestMerge:
    def test_disjoint_union(self) -> None:
        left = archive_of(doc("a.json", a=1))
        right = archive_of(doc("b.json", b=2))
        result = merge_archives(left, right)
        assert result.archive.paths == ("a.json", "b.json")
        assert result.conflicts == ()
        assert result.merged == 2

    def test_identical_documents_collapse(self) -> None:
        left = archive_of(doc("a.json", a=1))
        right = archive_of(doc("a.json", a=1))
        result = merge_archives(left, right)
        assert result.archive.paths == ("a.json",)
        assert result.conflicts == ()

    def test_conflict_keep_both(self) -> None:
        left = archive_of(doc("a.json", a=1))
        right = archive_of(doc("a.json", a=2))
        result = merge_archives(left, right, strategy=MergeStrategy.KEEP_BOTH)
        assert result.archive.paths == ("a.archive.json", "a.json")
        assert result.archive.get("a.json").body == {"a": 1}  # type: ignore[union-attr]
        assert result.archive.get("a.archive.json").body == {"a": 2}  # type: ignore[union-attr]
        conflict = result.conflicts[0]
        assert conflict.kept_both
        assert conflict.resolution is MergeStrategy.KEEP_BOTH

    def test_conflict_prefer_left(self) -> None:
        result = merge_archives(
            archive_of(doc("a.json", a=1)),
            archive_of(doc("a.json", a=2)),
            strategy="prefer-left",
        )
        assert result.archive.paths == ("a.json",)
        assert result.archive.get("a.json").body == {"a": 1}  # type: ignore[union-attr]
        assert result.conflicts[0].right_path == ""

    def test_conflict_prefer_right(self) -> None:
        result = merge_archives(
            archive_of(doc("a.json", a=1)),
            archive_of(doc("a.json", a=2)),
            strategy="prefer-right",
        )
        assert result.archive.get("a.json").body == {"a": 2}  # type: ignore[union-attr]
        assert result.conflicts[0].left_path == ""

    def test_deterministic(self) -> None:
        left = archive_of(doc("a.json", a=1), doc("b.json", b=1))
        right = archive_of(doc("a.json", a=2), doc("c.json", c=1))
        first = merge_archives(left, right)
        second = merge_archives(left, right)
        assert canonical_json(first.as_dict()) == canonical_json(second.as_dict())

    def test_label_composition(self) -> None:
        left = archive_of(doc("a.json", a=1), label="one")
        right = archive_of(doc("b.json", b=2), label="two")
        result = merge_archives(left, right)
        assert result.archive.manifest.label == "merge:one+two"
        explicit = merge_archives(left, right, label="custom")
        assert explicit.archive.manifest.label == "custom"

    def test_schema_takes_the_newest_generation(self) -> None:
        left = archive_of(doc("a.json", a=1), schema="v7")
        right = archive_of(doc("b.json", b=2), schema="v8")
        assert merge_archives(left, right).archive.manifest.schema == "v8"

    def test_rename_avoids_reserved_paths(self) -> None:
        left = archive_of(doc("a.json", a=1))
        right = archive_of(doc("a.json", a=2), doc("a.archive.json", other=1))
        result = merge_archives(left, right)
        paths = set(result.archive.paths)
        assert len(paths) == 3
        assert result.conflicts[0].right_path in paths


class TestPortabilityService:
    def _service(self) -> PortabilityService:
        return create_service(
            [
                LocalDocument(
                    path="notes/a.json",
                    body={"text": "hello", "password": "hunter2"},
                    collection="notes",
                    revision=2,
                ),
                LocalDocument(
                    path="findings/b.json",
                    body={"title": "ssrf"},
                    collection="findings",
                ),
            ],
            policy=RetentionPolicy(max_snapshots=2, min_snapshots=1),
        )

    def test_export_selection(self) -> None:
        service = self._service()
        archive = service.export(ExportOptions(collections=("notes",), label="notes-only"))
        assert archive.paths == ("notes/a.json",)
        assert archive.manifest.label == "notes-only"

    def test_export_redaction(self) -> None:
        service = self._service()
        archive = service.export(ExportOptions(redaction=RedactionOptions()))
        assert archive.get("notes/a.json").body["password"] == "[REDACTED]"  # type: ignore[union-attr]
        raw = service.export()
        assert raw.get("notes/a.json").body["password"] == "hunter2"  # type: ignore[union-attr]

    def test_export_unknown_collection(self) -> None:
        with pytest.raises(PortabilityError, match="Unknown collection") as captured:
            self._service().export(ExportOptions(collections=("reports",)))
        assert captured.value.code == "export_selection"

    def test_audit_events_are_monotonic(self) -> None:
        service = self._service()
        service.export()
        service.export()
        events = service.events()
        assert tuple(event.sequence for event in events) == (1, 2)
        assert events[0].action == "archive.export"

    def test_audit_log_is_bounded(self) -> None:
        service = PortabilityService(config=PortabilityConfig(max_events=2))
        for _ in range(3):
            service.export()
        assert len(service.events()) == 2
        assert service.sequence == 3

    def test_round_trip(self) -> None:
        assert self._service().round_trip()

    def test_import_and_summary(self) -> None:
        service = self._service()
        archive = service.export()
        target = create_service()
        result = target.import_archive(encode_archive(archive))
        assert result.touched == 2
        summary = target.summary()
        assert summary["documents"] == 2
        assert summary["vault_valid"] is True

    def test_load_and_serialize(self) -> None:
        service = self._service()
        archive = service.export()
        loaded = service.load(encode_archive(archive))
        assert loaded == archive
        assert decode_archive(service.serialize(loaded)) == archive

    def test_snapshot_creation_and_prune(self) -> None:
        service = self._service()
        for _ in range(3):
            service.create_snapshot(label="")
        assert len(service.snapshots) == 3
        removed = service.prune_snapshots()
        assert removed == ("snap-000001",)
        assert len(service.snapshots) == 2

    def test_validate_and_health(self) -> None:
        service = self._service()
        service.export()
        service.create_snapshot()
        assert service.validate().ok
        health = service.health_report()
        assert health["status"] == "ok"
        assert health["counts"]["snapshots"] == 1

    def test_plan_and_apply(self) -> None:
        service = self._service()
        archive = service.export()
        service.vault.put("notes/a.json", {"text": "local"}, revision=9)
        plan = service.plan_restore(archive)
        conflict = plan.entry("notes/a.json")
        assert conflict is not None
        assert conflict.kind is DiffKind.CONFLICT
        resolved = plan.with_resolution("notes/a.json", "keep-archive")
        service.apply_restore(resolved, archive)
        assert service.vault.require("notes/a.json").body["text"] == "hello"

    def test_merge_through_service(self) -> None:
        service = self._service()
        left = service.export(ExportOptions(collections=("notes",)))
        right = service.export(ExportOptions(collections=("findings",)))
        result = service.merge(left, right)
        assert result.archive.paths == ("findings/b.json", "notes/a.json")
        assert any(event.action == "archive.merge" for event in service.events())

    def test_verify_through_service(self) -> None:
        service = self._service()
        report = service.verify(service.export())
        assert report.ok

    def test_migrate_through_service(self) -> None:
        service = self._service()
        payload = {
            "format_version": 1,
            "documents": [{"id": "notes/a.json", "content": {"a": 1}}],
        }
        outcome = service.migrate(payload)
        assert outcome.archive.paths == ("notes/a.json",)
        assert len(outcome.steps) == 2

    def test_equivalence_signature(self) -> None:
        service = self._service()
        first = service.equivalence_signature()
        service.vault.put("extra.json", {"e": 1})
        assert service.equivalence_signature() != first

    def test_equivalent_vaults_helper(self) -> None:
        left = vault_of(LocalDocument(path="a.json", body={"a": 1}, revision=1))
        right = vault_of(LocalDocument(path="a.json", body={"a": 1}, revision=7))
        assert equivalent_vaults(left, right)
