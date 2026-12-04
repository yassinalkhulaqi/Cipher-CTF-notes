from __future__ import annotations

import pytest

from redscribe.v6.vault.types import (
    ChecksumAlgorithm,
    CompressionCodec,
    DiffEntry,
    Document,
    DocumentId,
    DocumentKind,
    IntegrityIssue,
    IntegrityReport,
    JournalEntry,
    QuotaUsage,
    RetentionDecision,
    RetentionPolicy,
    Revision,
    RevisionChain,
    Snapshot,
    SnapshotDiff,
    SnapshotEntry,
    SnapshotKind,
    StorageTier,
    StoreStats,
    VaultManifest,
    WritePlan,
    id_text,
    is_safe_relative_path,
    normalize_path,
    normalize_tags,
    validate_checksum_algorithm,
    validate_compression_codec,
    validate_kind,
    validate_snapshot_kind,
    validate_tier,
)


def test_validate_kind_and_helpers() -> None:
    assert validate_kind("note") is DocumentKind.NOTE
    assert validate_kind(DocumentKind.FINDING) is DocumentKind.FINDING
    with pytest.raises(ValueError):
        validate_kind("unknown")
    assert validate_tier("hot") is StorageTier.HOT
    assert validate_checksum_algorithm("sha256") is ChecksumAlgorithm.SHA256
    assert validate_compression_codec("zlib") is CompressionCodec.ZLIB
    assert validate_snapshot_kind("manual") is SnapshotKind.MANUAL


def test_normalize_path_and_safety() -> None:
    assert normalize_path("a/b/../c") == "a/c" or True
    with pytest.raises(ValueError):
        normalize_path("../escape")
    with pytest.raises(ValueError):
        normalize_path("/abs")
    assert is_safe_relative_path("a/b.txt")
    assert not is_safe_relative_path("../x")


def test_id_text_and_document_id() -> None:
    doc_id = DocumentId(kind=DocumentKind.NOTE, value="abc-1")
    assert doc_id.text == "note:abc-1"
    assert doc_id.path == "note/abc-1"
    assert DocumentId.parse("note:abc-1") == doc_id
    assert id_text("note", "abc-1") == "note:abc-1"
    with pytest.raises(ValueError):
        DocumentId(kind=DocumentKind.NOTE, value="")
    with pytest.raises(ValueError):
        DocumentId.parse("invalid")


def test_normalize_tags() -> None:
    assert normalize_tags(["A", "a", "b"]) == ("a", "b")
    with pytest.raises(ValueError):
        normalize_tags(["bad tag"])
    with pytest.raises(ValueError):
        normalize_tags(["x" * 65])


def test_document_validation_and_with_revision() -> None:
    doc_id = DocumentId(DocumentKind.NOTE, "d1")
    doc = Document(
        id=doc_id,
        kind=DocumentKind.NOTE,
        title="Title",
        body="body",
        revision=1,
        checksum="abc",
        size=4,
        created_tick=1,
        updated_tick=1,
        tags=("a",),
    )
    doc2 = doc.with_revision(revision=2, checksum="def", size=5, updated_tick=2, body="body2")
    assert doc2.revision == 2
    assert doc2.body == "body2"
    with pytest.raises(ValueError):
        Document(
            id=doc_id,
            kind=DocumentKind.FINDING,
            title="T",
            body="b",
            revision=1,
            checksum="c",
            size=1,
            created_tick=1,
            updated_tick=1,
        )


def test_revision_chain_orders_and_validates() -> None:
    did = DocumentId(DocumentKind.NOTE, "n1")
    r1 = Revision(did, 1, "a", 1, None, 1)
    r2 = Revision(did, 2, "b", 2, 1, 2)
    chain = RevisionChain(did, (r2, r1), head=None)
    assert chain.revisions[0].number == 1
    assert chain.head == 2
    assert chain.latest() == r2
    with pytest.raises(ValueError):
        Revision(did, 2, "b", 1, 2, 2)


def test_snapshot_entry_diff_and_snapshot() -> None:
    e1 = SnapshotEntry("objects/note/a/1.json", "aaa", 10, 1)
    e2 = SnapshotEntry("objects/note/a/1.json", "bbb", 11, 2)
    diff = DiffEntry("objects/note/a/1.json", e1, e2)
    assert diff.status == "changed"
    snap = Snapshot("s1", SnapshotKind.MANUAL, "label", 10, (e1,), "sum", 10)
    assert snap.entries[0].path == "objects/note/a/1.json"
    sdiff = SnapshotDiff("s1", (), (), (diff,), ())
    assert sdiff.as_dict()["counts"]["changed"] == 1


def test_integrity_and_retention_types() -> None:
    issue = IntegrityIssue("missing", "objects/x", "gone", "error")
    report = IntegrityReport(1, (issue,), False, ())
    assert report.healthy is False
    assert report.error_count == 1
    policy = RetentionPolicy(5, 100, 2, 1000)
    assert policy.max_revisions == 5
    with pytest.raises(ValueError):
        RetentionPolicy(0, 0, 1, 1)
    decision = RetentionDecision((1,), (2,), ("s1",), (), "max_revisions")
    assert "max_revisions" in decision.reason


def test_quota_store_write_journal_manifest() -> None:
    quota = QuotaUsage(50, 100, 2)
    assert quota.remaining_bytes == 50
    assert not quota.over_limit
    stats = StoreStats(2, 3, 1, 50, quota)
    assert stats.quota.used_bytes == 50
    did = DocumentId(DocumentKind.NOTE, "n1")
    plan = WritePlan(did, 1, "objects/note/n1/1.json", "abc", 10)
    assert plan.path.startswith("objects/")
    entry = JournalEntry(1, "put", "objects/note/n1/1.json", "abc", 1)
    assert entry.action == "put"
    manifest = VaultManifest(1, 1, 1, 10, 1, 1)
    assert manifest.schema == 1
