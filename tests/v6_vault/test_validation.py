from __future__ import annotations

from redscribe.v6.vault.types import RetentionPolicy
from redscribe.v6.vault.validation import (
    validate_body,
    validate_document_id,
    validate_document_payload,
    validate_note,
    validate_path,
    validate_retention_policy,
    validate_snapshot_label,
    validate_tags,
    validate_tick,
    validate_title,
)


def test_validate_path_and_id() -> None:
    assert validate_path("objects/note/a/1.json").ok
    assert not validate_path("../secret").ok
    assert validate_document_id("note", "abc-1").ok
    assert not validate_document_id("note", "../bad").ok


def test_validate_fields() -> None:
    assert validate_title("Title").ok
    assert not validate_title("").ok
    assert validate_body("hello").ok
    assert not validate_body(123).ok  # type: ignore[arg-type]
    assert validate_tags(["a", "b"]).ok
    assert not validate_tags(["bad tag"]).ok
    assert validate_note("ok").ok
    assert validate_snapshot_label("label").ok
    assert validate_tick(1).ok
    assert not validate_tick(-1).ok


def test_validate_policy_and_payload() -> None:
    report = validate_retention_policy(RetentionPolicy(2, 0, 1, 100))
    assert report.ok
    bad = validate_retention_policy(
        {"max_revisions": 0, "max_snapshot_age_ticks": 0, "keep_snapshots": 1, "max_bytes": 100}
    )
    assert not bad.ok
    payload = {"kind": "note", "value": "n1", "title": "T", "body": "B", "tags": ["x"]}
    assert validate_document_payload(payload).ok
    assert not validate_document_payload({"kind": "note"}).ok
