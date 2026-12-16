"""Tests for the in-memory and file-backed engagement repository."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from redscribe.v6.engagement.repository import (
    MANIFEST_NAME,
    REPOSITORY_VERSION,
    EngagementRepository,
    RepositoryDecodeError,
    RepositoryError,
    StoredManifest,
    decode_engagement,
    encode_engagement,
    safe_filename,
)
from redscribe.v6.engagement.types import (
    Engagement,
    EngagementKind,
    EngagementState,
    Objective,
    ObjectiveStatus,
)


@pytest.fixture
def engagements() -> tuple[Engagement, ...]:
    return (
        Engagement(
            "eng-one",
            "First",
            kind=EngagementKind.PENTEST,
            state=EngagementState.ACTIVE,
            owner="alice",
            created_tick=1,
            updated_tick=7,
            objectives=(Objective("obj-one", "Recon", status=ObjectiveStatus.DONE),),
        ),
        Engagement(
            "eng-two",
            "Second",
            kind=EngagementKind.CTF,
            state=EngagementState.DRAFT,
            owner="bob",
            created_tick=2,
            updated_tick=5,
        ),
        Engagement(
            "eng-three",
            "Third",
            kind=EngagementKind.PENTEST,
            state=EngagementState.ARCHIVED,
            created_tick=3,
            updated_tick=9,
        ),
    )


@pytest.fixture
def repository(engagements: tuple[Engagement, ...]) -> EngagementRepository:
    return EngagementRepository.from_engagements(engagements)


def test_repository_basics(repository: EngagementRepository) -> None:
    assert repository.count == 3
    assert not repository.is_empty
    assert repository.ids() == ("eng-one", "eng-two", "eng-three")
    assert len(repository.values()) == 3
    assert repository.get("eng-one") is not None
    assert repository.get("missing") is None
    assert repository.contains("eng-two")
    assert EngagementRepository.empty().is_empty


def test_repository_require_errors(repository: EngagementRepository) -> None:
    with pytest.raises(RepositoryError, match="unknown engagement") as excinfo:
        repository.require("missing")
    assert excinfo.value.path == "missing"


def test_save_replace_delete_and_clone(
    repository: EngagementRepository, engagements: tuple[Engagement, ...]
) -> None:
    extra = Engagement("eng-four", "Fourth", created_tick=4, updated_tick=4)
    saved = repository.save(extra)
    assert saved.count == 4
    assert repository.count == 3
    assert saved.ids()[-1] == "eng-four"
    replaced = saved.replace("eng-four", Engagement("eng-four", "Renamed"))
    assert replaced.get("eng-four").title == "Renamed"
    with pytest.raises(RepositoryError, match="unknown engagement") as excinfo:
        repository.replace("missing", extra)
    assert excinfo.value.path == "missing"
    deleted = saved.delete("eng-four")
    assert deleted.count == 3
    assert saved.count == 4
    cloned = repository.clone()
    assert cloned == repository
    assert cloned is not repository


def test_save_all_merge_and_clear(repository: EngagementRepository) -> None:
    other = EngagementRepository.from_engagements(
        [Engagement("eng-five", "Fifth"), Engagement("eng-one", "Overwritten")]
    )
    merged = repository.merge(other)
    assert merged.count == 4
    assert merged.get("eng-one").title == "Overwritten"
    assert repository.clear().is_empty
    saved_all = EngagementRepository.empty().save_all(repository.values())
    assert saved_all.count == 3


def test_find_queries(repository: EngagementRepository) -> None:
    assert repository.find_by_prefix("eng-on") == (repository.get("eng-one"),)
    assert len(repository.find_by_state(EngagementState.ACTIVE)) == 1
    assert len(repository.find_by_kind(EngagementKind.PENTEST)) == 2
    assert repository.find_by_owner("alice") == (repository.get("eng-one"),)
    assert repository.find_by_owner("nobody") == ()


def test_ticks_checksum_and_summaries(repository: EngagementRepository) -> None:
    assert repository.latest_tick() == 9
    assert repository.oldest_tick() == 1
    assert len(repository.checksum()) == 64
    summary = repository.summary()
    assert summary["engagements"] == "3"
    assert summary["last_tick"] == "T000009"
    assert len(summary["checksum"]) == 12
    assert repository.encoding_size() > 0


def test_state_and_kind_counts(repository: EngagementRepository) -> None:
    states = repository.state_counts()
    assert states[EngagementState.ACTIVE] == 1
    assert states[EngagementState.DRAFT] == 1
    assert states[EngagementState.ARCHIVED] == 1
    kinds = repository.kind_counts()
    assert kinds[EngagementKind.PENTEST] == 2
    assert kinds[EngagementKind.CTF] == 1


def test_validate_repository() -> None:
    broken = EngagementRepository.from_engagements(
        [
            Engagement("eng-a", "", created_tick=5, updated_tick=2),
            Engagement("eng-b", "Duplicate", created_tick=1, updated_tick=2),
        ]
    )
    codes = {item.code for item in broken.validate()}
    assert "repository_empty_title" in codes
    duplicate_docs = [{"id": "eng-a"}, {"id": "eng-a"}]
    assert EngagementRepository.empty().validate_documents(duplicate_docs)[0].code == (
        "repository_duplicate_id"
    )
    assert EngagementRepository.empty().validate() == ()


def test_json_encode_decode_one(engagements: tuple[Engagement, ...]) -> None:
    payload = encode_engagement(engagements[0])
    parsed = json.loads(payload)
    assert parsed["id"] == "eng-one"
    assert decode_engagement(payload) == engagements[0]
    assert decode_engagement(parsed) == engagements[0]
    assert decode_engagement(engagements[0].to_dict()) == engagements[0]


def test_decode_rejects_bad_payloads() -> None:
    with pytest.raises(RepositoryDecodeError, match="invalid JSON") as excinfo:
        decode_engagement("{not json")
    assert excinfo.value is not None
    with pytest.raises(RepositoryDecodeError, match="must be an object") as excinfo:
        decode_engagement("[]")
    assert excinfo.value is not None
    with pytest.raises(RepositoryDecodeError, match="no id") as excinfo:
        decode_engagement("{}")
    assert excinfo.value is not None
    with pytest.raises(RepositoryDecodeError, match="no title") as excinfo:
        decode_engagement('{"id": "eng-x", "title": ""}')
    assert excinfo.value is not None


def test_repository_encode_decode_all(repository: EngagementRepository) -> None:
    payload = repository.encode()
    decoded = repository.decode(payload)
    assert decoded == repository
    assert decoded.ids() == repository.ids()
    with pytest.raises(RepositoryDecodeError, match="must be an array") as excinfo:
        repository.decode("{}")
    assert excinfo.value is not None
    with pytest.raises(RepositoryDecodeError, match="invalid JSON") as excinfo:
        repository.decode("oops")
    assert excinfo.value is not None


def test_repository_dict_round_trip(repository: EngagementRepository) -> None:
    decoded = EngagementRepository.from_dict(repository.to_dict())
    assert decoded == repository
    records = [item.to_dict() for item in repository.values()]
    assert EngagementRepository.empty().decode_records(records) == repository


def test_repository_checked_decode(repository: EngagementRepository) -> None:
    assert repository.decode_checked(repository.encode()) == repository
    invalid = Engagement("eng-x", "Valid")
    payload = json.dumps([invalid.to_dict(), invalid.to_dict()])
    with pytest.raises(RepositoryDecodeError, match="failed validation") as excinfo:
        repository.decode_checked(payload)
    assert excinfo.value is not None


def test_manifest_round_trip(repository: EngagementRepository) -> None:
    manifest = repository.manifest()
    assert manifest.version == REPOSITORY_VERSION
    assert manifest.count == 3
    assert manifest.ids == repository.ids()
    assert not manifest.is_empty
    assert "v6-engagement-1" in manifest.label
    assert StoredManifest.from_dict(manifest.to_dict()) == manifest
    assert repository.manifest_matches(manifest)


def test_save_and_load_single_file(
    repository: EngagementRepository, engagements: tuple[Engagement, ...], tmp_path: Path
) -> None:
    destination = repository.save_file(tmp_path / "one.json", engagements[0])
    assert destination.is_file()
    assert repository.load_file(destination) == engagements[0]
    with pytest.raises(RepositoryError, match="not found") as excinfo:
        repository.load_file(tmp_path / "missing.json")
    assert excinfo.value.path.endswith("missing.json")


def test_directory_bundle_round_trip(repository: EngagementRepository, tmp_path: Path) -> None:
    directory = tmp_path / "bundle"
    manifest = repository.export_bundle(directory)
    assert directory.is_dir()
    assert (directory / MANIFEST_NAME).is_file()
    assert len(list(directory.glob("*.json"))) == 4
    assert manifest.count == 3
    assert repository.verify_manifest(directory)
    loaded = repository.import_bundle(directory)
    assert loaded == repository
    assert repository.load_manifest(directory) == manifest


def test_safe_filename() -> None:
    assert safe_filename("eng/acme:web") == "eng_acme_web"
    assert safe_filename("  ") == "engagement"
    assert safe_filename("ENG-1") == "eng-1"


def test_path_for_and_manifest_errors(repository: EngagementRepository, tmp_path: Path) -> None:
    path = repository.path_for(tmp_path, "eng-one")
    assert path.name == "eng-one.json"
    with pytest.raises(RepositoryError, match="manifest not found") as excinfo:
        repository.load_manifest(tmp_path)
    assert excinfo.value.path.endswith(MANIFEST_NAME)
    with pytest.raises(RepositoryError, match="directory not found") as excinfo:
        repository.load_directory(tmp_path / "missing")
    assert excinfo.value is not None
    with pytest.raises(RepositoryError, match="directory not found") as excinfo:
        repository.save_manifest(tmp_path / "missing")
    assert excinfo.value is not None


def test_import_bundle_rejects_manifest_mismatch(
    repository: EngagementRepository, tmp_path: Path
) -> None:
    directory = tmp_path / "bundle"
    repository.save_directory(directory)
    path = directory / MANIFEST_NAME
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["count"] = 99
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(RepositoryDecodeError, match="manifest count") as excinfo:
        repository.import_bundle(directory)
    assert excinfo.value is not None


def test_corrupted_manifest_json(repository: EngagementRepository, tmp_path: Path) -> None:
    directory = tmp_path / "bundle"
    directory.mkdir()
    (directory / MANIFEST_NAME).write_text("not json", encoding="utf-8")
    with pytest.raises(RepositoryDecodeError, match="invalid manifest JSON") as excinfo:
        repository.load_manifest(directory)
    assert excinfo.value.path.endswith(MANIFEST_NAME)


def test_sorting_and_pruning(repository: EngagementRepository) -> None:
    assert repository.sorted_by_tick()[0].id == "eng-three"
    assert repository.sorted_by_tick(False)[0].id == "eng-two"
    assert [item.id for item in repository.sorted_by_title()] == [
        "eng-one",
        "eng-two",
        "eng-three",
    ]
    assert repository.prune_archived().count == 2


def test_describe_lookup_fingerprint_and_replay(
    repository: EngagementRepository,
) -> None:
    assert "eng-one" in repository.describe("eng-one")
    assert repository.lookup("eng-one")["state"] == "active"
    fingerprints = repository.fingerprint()
    assert len(fingerprints) == 3
    assert all(len(value) == 12 for value in fingerprints.values())
    assert len(repository.replay_ids(("eng-one", "eng-two"))) == 2
    assert repository.coerce_states([{"state": "active"}]) == (EngagementState.ACTIVE,)
    assert repository.coerce_kinds([{"kind": "ctf"}]) == (EngagementKind.CTF,)


def test_reconcile_and_rekey(repository: EngagementRepository) -> None:
    subset = EngagementRepository.from_engagements([repository.get("eng-one")])
    assert len(repository.reconcile(subset)) == 2
    rekeyed = repository.rekey("eng-renamed", "eng-one")
    assert not rekeyed.contains("eng-one")
    assert rekeyed.get("eng-renamed").title == "First"
    tap_repo, tap_manifest = repository.tap()
    assert tap_repo == repository
    assert tap_manifest.count == 3


def test_read_map_field(repository: EngagementRepository) -> None:
    assert repository.read_map_field({"meta": {"a": "b"}}, "meta") == {"a": "b"}
    assert repository.decode_map(repository.to_dict()) == repository
    assert repository.describe("eng-one").endswith("T000007")
