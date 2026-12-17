"""Tests for deterministic sync validation."""

from __future__ import annotations

import pytest

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.sync.types import (
    ChangeEntry,
    Checkpoint,
    ReplicaId,
    VersionVector,
    content_digest,
    payload_digest,
    state_digest,
)
from redscribe.v6.sync.validation import (
    CODE_DUPLICATE,
    CODE_INVALID_CHECKPOINT,
    CODE_INVALID_COUNTER,
    CODE_INVALID_DIGEST,
    CODE_INVALID_ENTITY,
    CODE_INVALID_KIND,
    CODE_INVALID_LAMPORT,
    CODE_INVALID_PAYLOAD,
    CODE_INVALID_REPLICA,
    CODE_INVALID_SEQUENCE,
    CODE_INVALID_STRATEGY,
    CODE_INVALID_VECTOR,
    digest_of_entries,
    first_issue_code,
    validate_change_entry,
    validate_change_list,
    validate_change_payload,
    validate_checkpoint,
    validate_checkpoint_payload,
    validate_counter,
    validate_digest,
    validate_entity_id,
    validate_entity_payload,
    validate_entries,
    validate_kind,
    validate_lamport,
    validate_payload,
    validate_replica_id,
    validate_resolution_request,
    validate_restore_request,
    validate_sequence,
    validate_state_digest,
    validate_strategy,
    validate_sync_request,
    validate_vector,
)

DIGEST = "c" * 64


def change_dict(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "replica": "alpha",
        "sequence": 1,
        "entity_id": "note-1",
        "kind": "put",
        "revision": {"alpha": 1},
        "lamport": 1,
        "payload": {"title": "hello"},
    }
    base.update(overrides)
    return base


def change_entry(**overrides: object) -> ChangeEntry:
    return ChangeEntry.from_dict(change_dict(**overrides))


def codes(issues: tuple[ValidationIssue, ...]) -> list[str]:
    return [issue.code for issue in issues]


class TestScalarValidators:
    def test_replica(self) -> None:
        assert validate_replica_id("alpha") == ()
        assert validate_replica_id(ReplicaId("alpha")) == ()
        assert codes(validate_replica_id(7)) == ["invalid_type"]
        assert codes(validate_replica_id("")) == [CODE_INVALID_REPLICA]
        assert codes(validate_replica_id("bad id")) == [CODE_INVALID_REPLICA]
        assert codes(validate_replica_id("x" * 65)) == ["too_long"]

    def test_entity(self) -> None:
        assert validate_entity_id("note-1") == ()
        assert codes(validate_entity_id(7)) == ["invalid_type"]
        assert codes(validate_entity_id("")) == [CODE_INVALID_ENTITY]
        assert codes(validate_entity_id("bad id")) == [CODE_INVALID_ENTITY]
        assert codes(validate_entity_id("x" * 129)) == ["too_long"]

    def test_kind(self) -> None:
        assert validate_kind("put") == ()
        assert validate_kind("DELETE") == ()
        assert codes(validate_kind(7)) == ["invalid_type"]
        assert codes(validate_kind("patch")) == [CODE_INVALID_KIND]

    def test_strategy(self) -> None:
        assert validate_strategy("field_merge") == ()
        assert codes(validate_strategy(7)) == ["invalid_type"]
        assert codes(validate_strategy("magic")) == [CODE_INVALID_STRATEGY]

    def test_sequence(self) -> None:
        assert validate_sequence(1) == ()
        assert codes(validate_sequence(0)) == [CODE_INVALID_SEQUENCE]
        assert codes(validate_sequence(True)) == ["invalid_type"]
        assert codes(validate_sequence(1.5)) == ["invalid_type"]

    def test_lamport(self) -> None:
        assert validate_lamport(0) == ()
        assert codes(validate_lamport(-1)) == [CODE_INVALID_LAMPORT]
        assert codes(validate_lamport(10**12)) == [CODE_INVALID_LAMPORT]
        assert codes(validate_lamport("x")) == ["invalid_type"]

    def test_counter(self) -> None:
        assert validate_counter(0) == ()
        assert codes(validate_counter(-1)) == [CODE_INVALID_COUNTER]
        assert codes(validate_counter(10**12)) == [CODE_INVALID_COUNTER]
        assert codes(validate_counter(False)) == ["invalid_type"]


class TestVectorValidator:
    def test_valid_mapping_and_value(self) -> None:
        assert validate_vector({"alpha": 2}) == ()
        assert validate_vector(VersionVector.of({"alpha": 2})) == ()
        assert validate_vector({"alpha": 1}, require="alpha") == ()

    def test_invalid_type(self) -> None:
        assert codes(validate_vector(7)) == ["invalid_type"]

    def test_invalid_members(self) -> None:
        found = codes(validate_vector({"bad id": 1, "beta": -1}))
        assert CODE_INVALID_REPLICA in found
        assert CODE_INVALID_COUNTER in found

    def test_requirement(self) -> None:
        found = codes(validate_vector({"alpha": 0}, require="alpha"))
        assert CODE_INVALID_VECTOR in found
        assert codes(validate_vector({"alpha": 2}, require="alpha", require_at_least=3)) == [
            CODE_INVALID_VECTOR
        ]

    def test_too_many_replicas(self) -> None:
        raw = {f"r{index}": 1 for index in range(33)}
        assert "too_many" in codes(validate_vector(raw))


class TestDigestValidators:
    def test_digest(self) -> None:
        assert validate_digest(DIGEST) == ()
        assert codes(validate_digest(7)) == ["invalid_type"]
        assert codes(validate_digest("short")) == [CODE_INVALID_DIGEST]
        assert codes(validate_digest(DIGEST, expected="d" * 64)) == [CODE_INVALID_DIGEST]

    def test_state_digest(self) -> None:
        expected = content_digest({"a": 1})
        assert validate_state_digest(expected, expected) == ()
        assert codes(validate_state_digest(DIGEST, expected)) == [CODE_INVALID_DIGEST]
        assert codes(validate_state_digest("bad", expected)) == [CODE_INVALID_DIGEST]

    def test_digest_of_entries(self) -> None:
        entries = (change_entry(),)
        assert digest_of_entries(entries) == content_digest([entry.as_dict() for entry in entries])
        assert digest_of_entries(()) == content_digest([])


class TestPayloadValidators:
    def test_payload_ok(self) -> None:
        report = validate_payload({"title": "t", "n": 1})
        assert report.ok

    def test_delete_payload_must_be_empty(self) -> None:
        report = validate_payload({"a": 1}, kind="delete")
        assert not report.ok
        assert CODE_INVALID_PAYLOAD in [issue.code for issue in report.issues]
        assert validate_payload({}, kind="delete").ok
        assert validate_payload(None, kind="delete").ok

    def test_payload_type(self) -> None:
        assert not validate_payload([1]).ok

    def test_payload_json_safety(self) -> None:
        report = validate_payload({"bad": object()})
        assert not report.ok


class TestChangePayload:
    def test_valid(self) -> None:
        report = validate_change_payload(change_dict())
        assert report.ok, report.as_dict()

    def test_missing_fields(self) -> None:
        report = validate_change_payload({"replica": "alpha"})
        found = [issue.code for issue in report.issues]
        assert found.count("missing_field") == 2

    def test_unknown_field(self) -> None:
        report = validate_change_payload(change_dict(extra=1))
        assert "unknown_field" in [issue.code for issue in report.issues]

    def test_type_is_not_mapping(self) -> None:
        assert not validate_change_payload([1]).ok

    def test_bad_members(self) -> None:
        report = validate_change_payload(
            change_dict(sequence=0, entity_id="bad id", kind="patch", lamport=-1)
        )
        found = [issue.code for issue in report.issues]
        assert CODE_INVALID_SEQUENCE in found
        assert CODE_INVALID_ENTITY in found
        assert CODE_INVALID_KIND in found
        assert CODE_INVALID_LAMPORT in found

    def test_revision_requirement(self) -> None:
        report = validate_change_payload(change_dict(revision={"beta": 1}))
        assert not report.ok
        assert any(issue.code == CODE_INVALID_VECTOR for issue in report.issues)

    def test_delete_with_payload(self) -> None:
        report = validate_change_payload(change_dict(kind="delete", payload={"a": 1}))
        assert not report.ok


class TestChangeEntryValidation:
    def test_valid(self) -> None:
        report = validate_change_entry(change_entry())
        assert report.ok, report.as_dict()

    def test_digest_matches(self) -> None:
        entry = change_entry()
        assert entry.digest == payload_digest("put", {"title": "hello"})


class TestEntityPayload:
    def test_valid(self) -> None:
        assert validate_entity_payload({"entity_id": "note-1", "payload": {"a": 1}}).ok
        assert validate_entity_payload({"entity_id": "note-1", "kind": "delete"}).ok

    def test_missing_entity(self) -> None:
        report = validate_entity_payload({"payload": {}})
        assert not report.ok
        assert any(issue.code == "missing_field" for issue in report.issues)

    def test_invalid(self) -> None:
        assert not validate_entity_payload([1]).ok
        assert not validate_entity_payload({"entity_id": "bad id"}).ok
        assert not validate_entity_payload(
            {"entity_id": "note-1", "kind": "delete", "payload": {"a": 1}}
        ).ok


class TestCheckpointValidation:
    def checkpoint_dict(self) -> dict[str, object]:
        return {
            "checkpoint_id": "ckpt-000001",
            "sequence": 2,
            "entry_count": 2,
            "state_digest": DIGEST,
            "log_digest": DIGEST,
            "label": "before merge",
            "vector": {"alpha": 2},
        }

    def test_valid(self) -> None:
        report = validate_checkpoint_payload(self.checkpoint_dict())
        assert report.ok, report.as_dict()

    def test_missing_and_unknown(self) -> None:
        report = validate_checkpoint_payload({"checkpoint_id": "ckpt-000001", "extra": 1})
        found = [issue.code for issue in report.issues]
        assert found.count("missing_field") == 4
        assert "unknown_field" in found

    def test_invalid_members(self) -> None:
        raw = self.checkpoint_dict()
        raw.update(
            {
                "checkpoint_id": "backup-1",
                "sequence": -1,
                "entry_count": True,
                "state_digest": "nope",
                "log_digest": 7,
                "label": "x" * 200,
                "vector": {"bad id": 1},
            }
        )
        report = validate_checkpoint_payload(raw)
        found = [issue.code for issue in report.issues]
        assert CODE_INVALID_CHECKPOINT in found
        assert CODE_INVALID_DIGEST in found
        assert CODE_INVALID_REPLICA in found

    def test_built_checkpoint(self) -> None:
        checkpoint = Checkpoint(
            checkpoint_id="ckpt-000001",
            sequence=0,
            entry_count=0,
            state_digest=DIGEST,
            log_digest=DIGEST,
        )
        assert validate_checkpoint(checkpoint).ok
        assert not validate_checkpoint("nope").ok  # type: ignore[arg-type]


class TestRequestValidation:
    def test_sync_request(self) -> None:
        assert validate_sync_request({"source": "alpha", "target": "beta"}).ok
        assert validate_sync_request(
            {"source": "alpha", "target": "beta", "strategy": "keep_both"}
        ).ok
        assert not validate_sync_request({"source": "alpha"}).ok
        assert not validate_sync_request(
            {"source": "alpha", "target": "bad id", "strategy": "magic"}
        ).ok
        assert not validate_sync_request("nope").ok

    def test_resolution_request(self) -> None:
        valid = {"replica": "alpha", "conflict_id": "conflict-1", "strategy": "manual"}
        assert validate_resolution_request(valid).ok
        assert not validate_resolution_request({"replica": "alpha"}).ok
        assert not validate_resolution_request(
            {"replica": "alpha", "conflict_id": "", "strategy": "magic"}
        ).ok
        assert not validate_resolution_request([]).ok

    def test_restore_request(self) -> None:
        valid = {"replica": "alpha", "checkpoint_id": "ckpt-000001"}
        assert validate_restore_request(valid).ok
        assert not validate_restore_request({"replica": "alpha"}).ok
        assert not validate_restore_request({"replica": "alpha", "checkpoint_id": "backup-1"}).ok
        assert not validate_restore_request(7).ok

    def test_change_list(self) -> None:
        assert validate_change_list(None).ok
        assert validate_change_list({"replica": "alpha", "limit": 5, "offset": 0}).ok
        assert not validate_change_list({"replica": "alpha", "limit": -1}).ok
        assert not validate_change_list({"wat": 1}).ok
        assert not validate_change_list(7).ok


class TestEntriesValidation:
    def test_valid_entries(self) -> None:
        report = validate_entries([change_entry(), change_entry(sequence=2)])
        assert report.ok, report.as_dict()

    def test_duplicates(self) -> None:
        report = validate_entries([change_entry(), change_entry()])
        assert not report.ok
        assert any(issue.code == CODE_DUPLICATE for issue in report.issues)

    def test_mixed_mappings(self) -> None:
        report = validate_entries([change_dict()])
        assert report.ok, report.as_dict()

    def test_invalid_entries(self) -> None:
        report = validate_entries("nope")  # type: ignore[arg-type]
        assert not report.ok
        report = validate_entries([7])
        assert not report.ok

    def test_first_issue_code(self) -> None:
        assert first_issue_code(()) == ""
        assert first_issue_code(validate_replica_id("bad id")) == CODE_INVALID_REPLICA


def test_validation_report_helpers() -> None:
    report = ValidationReport()
    assert report.ok
    report.error("x", "boom", "a.b")
    assert not report.ok
    assert report.first() is not None
    assert report.as_error().details["issues"][0]["path"] == "a.b"


def test_state_digest_matches_snapshots() -> None:
    from redscribe.v6.sync.types import EntitySnapshot

    entities = (
        EntitySnapshot(entity_id="a", payload={"x": 1}),
        EntitySnapshot(entity_id="b", deleted=True),
    )
    expected = state_digest(entities)
    assert validate_state_digest(expected, expected) == ()


@pytest.mark.parametrize("bad", ["", " ", "has space", "-leading"])
def test_entity_ids_are_consistent_with_types(bad: str) -> None:
    assert validate_entity_id(bad) != ()
