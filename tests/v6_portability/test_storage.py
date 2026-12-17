"""Tests for archive codecs, legacy migration, the vault and snapshots."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest

from redscribe.v6.foundation.types import canonical_json
from redscribe.v6.portability.storage import (
    DocumentVault,
    SnapshotStore,
    archive_matches_vault,
    decode_archive,
    decode_archive_payload,
    detect_version,
    encode_archive,
    migrate_payload,
    unique_path,
    upgrade_payload,
    vaults_equivalent,
)
from redscribe.v6.portability.types import (
    Archive,
    ArchiveDocument,
    ArchiveIntegrityError,
    ArchiveManifest,
    ArchiveVersion,
    LocalDocument,
    RetentionPolicy,
)


def doc(path: str = "notes/a.json", **body: object) -> ArchiveDocument:
    return ArchiveDocument(path=path, body=dict(body) or {"text": "hello"})


def archive_of(*documents: ArchiveDocument, label: str = "") -> Archive:
    return Archive.from_documents(documents, label=label)


class TestArchiveCodec:
    def test_round_trip(self) -> None:
        archive = Archive.from_documents(
            [doc("notes/a.json", a=1), doc("findings/b.json", b=2)],
            collections={"notes/a.json": "notes", "findings/b.json": "findings"},
            revisions={"notes/a.json": 3},
            label="backup",
            sequence=2,
        )
        text = encode_archive(archive)
        assert text == canonical_json(archive.as_dict())
        restored = decode_archive(text)
        assert restored == archive

    def test_encode_requires_archive(self) -> None:
        from redscribe.v6.portability.types import PortabilityError

        with pytest.raises(PortabilityError, match="Archive"):
            encode_archive({"manifest": {}})  # type: ignore[arg-type]

    def test_invalid_json(self) -> None:
        with pytest.raises(ArchiveIntegrityError, match="Invalid archive JSON"):
            decode_archive("{")

    def test_non_object_json(self) -> None:
        with pytest.raises(ArchiveIntegrityError, match="JSON object"):
            decode_archive("[1, 2]")

    def test_non_text_input(self) -> None:
        with pytest.raises(ArchiveIntegrityError, match="must be text"):
            decode_archive(1)  # type: ignore[arg-type]

    def test_tampered_manifest_digest(self) -> None:
        archive = archive_of(doc("a.json", a=1))
        text = encode_archive(archive)
        expected = archive.manifest.entries[0].sha256
        with pytest.raises(ArchiveIntegrityError, match="Manifest checksum"):
            decode_archive(text.replace(expected, "0" * 64))

    def test_tampered_body(self) -> None:
        archive = archive_of(doc("a.json", text="hello"))
        text = encode_archive(archive)
        with pytest.raises(ArchiveIntegrityError, match="digest"):
            decode_archive(text.replace("hello", "hullo"))

    def test_missing_document(self) -> None:
        archive = archive_of(doc("a.json", a=1))
        payload = archive.as_dict()
        payload["documents"] = []
        with pytest.raises(ArchiveIntegrityError, match="no document"):
            decode_archive_payload(payload)

    def test_duplicate_documents(self) -> None:
        item = doc("a.json", a=1)
        payload = {
            "format": "redscribe.archive",
            "manifest": ArchiveManifest(entries=(_entry_for(item),)).as_dict(),
            "documents": [item.as_dict(), item.as_dict()],
        }
        with pytest.raises(ArchiveIntegrityError, match="Duplicate archive document"):
            decode_archive_payload(payload)

    def test_schema_newer_than_vault(self) -> None:
        archive = Archive.from_documents([doc()], schema="v9")
        with pytest.raises(ArchiveIntegrityError, match="newer"):
            decode_archive_payload(archive.as_dict())


def _entry_for(item: ArchiveDocument) -> Any:
    from redscribe.v6.portability.types import ArchiveEntry

    return ArchiveEntry.of(item.path, item.body)


class TestLegacyMigration:
    def _v1(self) -> dict[str, Any]:
        return {
            "format_version": 1,
            "schema": "v7",
            "documents": [
                {"id": "notes/alpha", "content": {"text": "one"}},
                {"id": "findings:beta.json", "content": {"title": "two"}},
            ],
        }

    def test_detect_versions(self) -> None:
        assert detect_version(self._v1()) is ArchiveVersion.V1
        assert detect_version({"entries": [], "documents": {}}) is ArchiveVersion.V2
        assert detect_version(archive_of(doc()).as_dict()) is ArchiveVersion.V3

    def test_v1_upgrades_to_v3(self) -> None:
        outcome = migrate_payload(self._v1())
        assert outcome.source is ArchiveVersion.V1
        assert outcome.target is ArchiveVersion.V3
        assert tuple(step.target for step in outcome.steps) == (
            ArchiveVersion.V2,
            ArchiveVersion.V3,
        )
        assert outcome.archive.paths == ("findings/beta.json", "notes/alpha")
        assert outcome.archive.collection_of("notes/alpha") == "notes"
        assert outcome.archive.manifest.schema == "v7"

    def test_v1_documents_mapping(self) -> None:
        payload = {"format_version": 1, "documents": {"notes/a.json": {"a": 1}}}
        archive = decode_archive_payload(payload)
        assert archive.paths == ("notes/a.json",)

    def test_v2_renames_digest_fields(self) -> None:
        body = {"text": "one"}
        payload = {
            "format_version": 2,
            "schema": "v7",
            "entries": [
                {
                    "path": "notes/a.json",
                    "hash": "0" * 64,
                    "bytes": 99,
                    "collection": "notes",
                }
            ],
            "documents": {"notes/a.json": body},
        }
        with pytest.raises(ArchiveIntegrityError, match="digest"):
            decode_archive_payload(payload)
        upgraded, steps, source = upgrade_payload(payload)
        assert source is ArchiveVersion.V2
        assert len(steps) == 1
        manifest = upgraded["manifest"]
        assert isinstance(manifest, Mapping)
        assert manifest["entries"][0]["sha256"] == "0" * 64  # type: ignore[index]

    def test_v2_without_entries_computes_manifest(self) -> None:
        payload = {
            "format_version": 2,
            "documents": [{"path": "notes/a.json", "body": {"a": 1}}],
        }
        archive = decode_archive_payload(payload)
        entry = archive.manifest.entries[0]
        assert entry.size > 0
        assert entry.collection == "notes"

    def test_unsupported_future_version(self) -> None:
        with pytest.raises(ArchiveIntegrityError, match="Unsupported archive format"):
            upgrade_payload({"format_version": 9})

    def test_invalid_legacy_documents(self) -> None:
        with pytest.raises(ArchiveIntegrityError, match="mapping or a sequence"):
            upgrade_payload({"format_version": 1, "documents": 5})
        with pytest.raises(ArchiveIntegrityError, match="incomplete"):
            upgrade_payload({"format_version": 1, "documents": [{"id": "a", "content": "text"}]})

    def test_current_payload_has_no_steps(self) -> None:
        archive = archive_of(doc())
        outcome = migrate_payload(archive.as_dict())
        assert outcome.already_current
        assert outcome.archive == archive


class TestUniquePath:
    def test_free_path_is_returned(self) -> None:
        assert unique_path("notes/a.json", ["notes/b.json"]) == "notes/a.json"

    def test_collision_inserts_suffix(self) -> None:
        assert unique_path("notes/a.json", ["notes/a.json"]) == "notes/a.archive.json"

    def test_repeated_collisions_counter(self) -> None:
        taken = ["notes/a.json", "notes/a.archive.json"]
        assert unique_path("notes/a.json", taken) == "notes/a.archive-1.json"

    def test_extensionless(self) -> None:
        assert unique_path("notes/a", ["notes/a"]) == "notes/a.archive"

    def test_directory_with_dot(self) -> None:
        assert unique_path("dir.v2/a", ["dir.v2/a"]) == "dir.v2/a.archive"


class TestDocumentVault:
    def test_empty(self) -> None:
        vault = DocumentVault()
        assert len(vault) == 0
        assert vault.list() == ()
        assert vault.paths() == ()
        assert vault.collections() == ()
        assert vault.is_valid()

    def test_put_assigns_monotonic_revisions(self) -> None:
        vault = DocumentVault()
        first = vault.put("a.json", {"a": 1}, collection="notes")
        second = vault.put("a.json", {"a": 2})
        assert first.revision == 1
        assert second.revision == 2
        assert vault.require("a.json") == second
        assert vault.get("a.json") == second

    def test_explicit_revision_is_respected(self) -> None:
        vault = DocumentVault()
        vault.put("a.json", {"a": 1}, revision=5)
        assert vault.require("a.json").revision == 5
        assert vault.put("a.json", {"a": 2}).revision == 6

    def test_invalid_revision(self) -> None:
        with pytest.raises(ValueError, match="Revision"):
            DocumentVault().put("a.json", {"a": 1}, revision=0)

    def test_get_tolerates_bad_paths(self) -> None:
        assert DocumentVault().get("../x") is None

    def test_require_missing(self) -> None:
        with pytest.raises(KeyError, match="Unknown document"):
            DocumentVault().require("a.json")

    def test_remove_keeps_revision_floor(self) -> None:
        vault = DocumentVault()
        vault.put("a.json", {"a": 1})
        vault.put("a.json", {"a": 2})
        assert vault.remove("a.json")
        assert not vault.remove("a.json")
        assert vault.put("a.json", {"a": 3}).revision == 3

    def test_collections_and_filtering(self) -> None:
        vault = DocumentVault(
            [
                LocalDocument(path="notes/a.json", body={"a": 1}, collection="notes"),
                LocalDocument(path="findings/b.json", body={"b": 2}, collection="findings"),
            ]
        )
        assert vault.collections() == ("findings", "notes")
        assert tuple(item.path for item in vault.by_collection("notes")) == ("notes/a.json",)

    def test_replace_all_and_clear(self) -> None:
        vault = DocumentVault([LocalDocument(path="a.json", body={"a": 1})])
        vault.replace_all(
            [
                LocalDocument(path="c.json", body={"c": 3}),
                LocalDocument(path="b.json", body={"b": 2}),
            ]
        )
        assert vault.paths() == ("b.json", "c.json")
        vault.clear()
        assert len(vault) == 0
        assert vault.put("a.json", {"a": 1}).revision == 1

    def test_integrity_check_flags_invalid_bodies(self) -> None:
        vault = DocumentVault()
        vault.put("good.json", {"a": 1})
        assert vault.integrity_check() == ()
        bad = LocalDocument(path="bad.json", body={"nested": object()})  # type: ignore[dict-item]
        vault.replace_all([bad])
        issues = vault.integrity_check()
        assert issues
        assert not vault.is_valid()

    def test_as_mapping_is_fresh(self) -> None:
        vault = DocumentVault([LocalDocument(path="a.json", body={"a": 1})])
        mapping = vault.as_mapping()
        mapping.clear()
        assert len(vault) == 1


class TestSnapshotStore:
    def _store(self) -> SnapshotStore:
        return SnapshotStore(RetentionPolicy(max_snapshots=2, min_snapshots=1))

    def test_create_assigns_sequences(self) -> None:
        store = self._store()
        first = store.create(archive_of(doc("a.json", a=1)))
        second = store.create(archive_of(doc("b.json", b=2)), label="nightly")
        assert first.snapshot_id == "snap-000001"
        assert second.snapshot_id == "snap-000002"
        assert store.sequence == 2
        assert store.newest() == second
        assert store.get(first.snapshot_id) == first
        assert store.require(second.snapshot_id) == second

    def test_create_rejects_invalid_archive(self) -> None:
        entry = _entry_for(doc("a.json", a=1))
        broken = Archive(
            manifest=ArchiveManifest(entries=(entry,)),
            documents=(),
        )
        with pytest.raises(ArchiveIntegrityError, match="no document"):
            self._store().create(broken)

    def test_require_missing(self) -> None:
        with pytest.raises(KeyError, match="Unknown snapshot"):
            self._store().require("snap-000009")

    def test_prune_keeps_recent_and_labeled(self) -> None:
        store = self._store()
        store.create(archive_of(doc("a.json", a=1)), tags=("golden",))
        store.create(archive_of(doc("b.json", b=2)))
        store.create(archive_of(doc("c.json", c=3)), label="release")
        store.create(archive_of(doc("d.json", d=4)))
        removed = store.prune()
        assert removed == ("snap-000002",)
        assert tuple(record.snapshot_id for record in store.list()) == (
            "snap-000001",
            "snap-000003",
            "snap-000004",
        )

    def test_prune_with_explicit_policy(self) -> None:
        store = SnapshotStore()
        for index in range(4):
            store.create(archive_of(doc(f"{index}.json", index=index)))
        removed = store.prune(RetentionPolicy(max_snapshots=1, min_snapshots=1))
        assert removed == ("snap-000001", "snap-000002", "snap-000003")

    def test_verify_and_integrity(self) -> None:
        store = self._store()
        record = store.create(archive_of(doc("a.json", a=1)))
        assert store.verify(record.snapshot_id).ok
        assert store.integrity_check() == ()
        assert store.is_valid()

    def test_remove_and_clear(self) -> None:
        store = self._store()
        record = store.create(archive_of(doc()))
        assert store.remove(record.snapshot_id)
        assert not store.remove(record.snapshot_id)
        store.create(archive_of(doc()))
        store.clear()
        assert len(store) == 0
        assert store.sequence == 0

    def test_as_dict(self) -> None:
        store = self._store()
        store.create(archive_of(doc()))
        payload = store.as_dict()
        assert payload["count"] == 1
        assert isinstance(payload["snapshots"], list)


class TestEquivalence:
    def _vault(self, revision: int = 1) -> DocumentVault:
        return DocumentVault(
            [
                LocalDocument(path="a.json", body={"a": 1}, revision=revision),
                LocalDocument(path="b.json", body={"b": 2}, collection="notes"),
            ]
        )

    def test_equivalent_ignores_revisions(self) -> None:
        assert vaults_equivalent(self._vault(1), self._vault(9))

    def test_revision_comparison(self) -> None:
        assert not vaults_equivalent(self._vault(1), self._vault(9), compare_revisions=True)

    def test_body_difference(self) -> None:
        other = DocumentVault([LocalDocument(path="a.json", body={"a": 2})])
        assert not vaults_equivalent(self._vault(), other)

    def test_collection_difference(self) -> None:
        left = DocumentVault([LocalDocument(path="a.json", body={"a": 1})])
        right = DocumentVault([LocalDocument(path="a.json", body={"a": 1}, collection="notes")])
        assert not vaults_equivalent(left, right)
        assert vaults_equivalent(left, right, compare_collections=False)

    def test_mapping_inputs(self) -> None:
        left = {"a.json": LocalDocument(path="a.json", body={"a": 1})}
        right = {"a.json": LocalDocument(path="a.json", body={"a": 1})}
        assert vaults_equivalent(left, right)

    def test_archive_matches_vault(self) -> None:
        vault = DocumentVault([LocalDocument(path="a.json", body={"a": 1}, collection="notes")])
        archive = Archive.from_documents(
            [doc("a.json", a=1)],
            collections={"a.json": "notes"},
        )
        assert archive_matches_vault(archive, vault)
        assert not archive_matches_vault(archive_of(doc("b.json", b=2)), vault)
