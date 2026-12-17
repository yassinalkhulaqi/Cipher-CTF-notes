"""Tests for inbox storage, the fingerprint index and the audit log."""

from __future__ import annotations

import pytest

from redscribe.v6.capture_inbox.fingerprints import fingerprint_text
from redscribe.v6.capture_inbox.storage import (
    AuditLog,
    InboxStore,
    InboxStoreError,
)
from redscribe.v6.capture_inbox.types import (
    AuditAction,
    TriageAction,
    TriageState,
    checksum_value,
)


def ingest_note(store: InboxStore, text: str, **kwargs: object) -> str:
    entry = store.ingest(
        "note",
        text,
        fingerprint_text("note", text),
        **kwargs,  # type: ignore[arg-type]
    )
    return entry.item_id or entry.duplicate_of


class TestAuditLog:
    def test_append_is_monotonic(self) -> None:
        log = AuditLog()
        assert log.sequence == 0
        assert log.head is None
        first = log.append("captured", item_id="cap-000001")
        second = log.append(AuditAction.TRIAGED, item_id="cap-000001")
        assert (first.sequence, second.sequence) == (1, 2)
        assert log.sequence == 2
        assert log.head == second
        assert len(log) == 2

    def test_entries_pagination_and_filters(self) -> None:
        log = AuditLog()
        for index in range(5):
            log.append("triaged", item_id=f"cap-{index + 1:06d}")
        assert [entry.sequence for entry in log.entries()] == [1, 2, 3, 4, 5]
        assert [entry.sequence for entry in log.entries(since=2)] == [3, 4, 5]
        assert [entry.sequence for entry in log.entries(since=2, limit=1)] == [3]
        assert [entry.sequence for entry in log.entries(item_id="cap-000003")] == [3]
        assert log.by_item("cap-000002")[0].sequence == 2
        assert len(log.by_action("triaged")) == 5
        assert log.actions() == {"triaged": 5}
        with pytest.raises(ValueError):
            log.entries(since=-1)
        with pytest.raises(ValueError):
            log.entries(limit=0)

    def test_snapshot_roundtrip(self) -> None:
        log = AuditLog()
        log.append("captured", item_id="cap-000001")
        log.append(
            "triaged",
            item_id="cap-000001",
            from_state=TriageState.NEW,
            to_state=TriageState.ACCEPTED,
        )
        snapshot = log.snapshot()
        restored = AuditLog()
        restored.restore(snapshot)
        assert restored.snapshot() == snapshot

    def test_restore_rejects_gaps(self) -> None:
        log = AuditLog()
        with pytest.raises(InboxStoreError, match="contiguous"):
            log.restore({"entries": [{"sequence": 2, "action": "captured"}], "head": 1})
        with pytest.raises(InboxStoreError, match="head"):
            log.restore({"entries": [{"sequence": 1, "action": "captured"}], "head": 5})

    def test_clear(self) -> None:
        log = AuditLog()
        log.append("captured")
        log.clear()
        assert len(log) == 0
        assert log.sequence == 0


class TestInboxStore:
    def test_ingest_and_deduplicate(self) -> None:
        store = InboxStore()
        first = store.ingest("url", "https://x", fingerprint_text("url", "https://x"))
        assert first.stored is True
        assert first.item_id == "cap-000001"
        assert store.sequence == 1
        duplicate = store.ingest("url", "https://X/", fingerprint_text("url", "https://x"))
        assert duplicate.duplicate is True
        assert duplicate.duplicate_of == "cap-000001"
        assert store.sequence == 2
        assert len(store) == 1
        assert store.ids() == ("cap-000001",)
        assert len(store.duplicates()) == 1
        assert store.duplicate_counts() == {"cap-000001": 1}
        assert store.fingerprint_for(fingerprint_text("url", "https://x").digest) == "cap-000001"
        assert store.fingerprint_index()
        assert store.audit.actions() == {"captured": 1, "duplicate": 1}

    def test_ingest_rejects_kind_mismatch(self) -> None:
        store = InboxStore()
        with pytest.raises(ValueError, match="kind"):
            store.ingest("note", "x", fingerprint_text("url", "https://x"))
        with pytest.raises(ValueError, match="Fingerprint"):
            store.ingest("note", "x", "nope")  # type: ignore[arg-type]

    def test_read_and_filters(self) -> None:
        store = InboxStore()
        ingest_note(store, "alpha")
        ingest_note(store, "beta")
        entry = store.ingest("flag", "flag{x}", fingerprint_text("flag", "flag{x}"))
        assert store.get("cap-000003") == store.require("cap-000003")
        assert store.get("cap-999999") is None
        with pytest.raises(KeyError):
            store.require("cap-999999")
        assert [item.text for item in store.by_kind("note")] == ["alpha", "beta"]
        assert [item.id for item in store.by_state("new")] == [
            "cap-000001",
            "cap-000002",
            "cap-000003",
        ]
        assert len(store.open_items()) == 3
        assert entry.item_id == "cap-000003"

    def test_set_state_updates_item_and_audit(self) -> None:
        store = InboxStore()
        ingest_note(store, "alpha")
        updated, entry = store.set_state(
            "cap-000001",
            TriageState.ACCEPTED,
            action=TriageAction.ACCEPT,
        )
        assert updated.state is TriageState.ACCEPTED
        assert updated.revision == 2
        assert entry.from_state is TriageState.NEW
        assert entry.to_state is TriageState.ACCEPTED
        assert store.audit.by_item("cap-000001")[-1] == entry
        snoozed, snooze_entry = store.set_state(
            "cap-000001", "snoozed", action="snooze", reason="later"
        )
        assert snoozed.snooze_count == 1
        assert snooze_entry.reason == "later"
        with pytest.raises(KeyError):
            store.set_state("cap-999999", "accepted", action="accept")

    def test_batch_and_template_audit(self) -> None:
        store = InboxStore()
        batch = store.record_batch("accept", requested=2, applied=1, skipped=1)
        assert batch.action is AuditAction.BATCH
        assert batch.detail["requested"] == "2"
        template = store.record_template("url.note", replaced=False)
        assert template.action is AuditAction.TEMPLATE_REGISTERED
        assert template.detail["replaced"] == "false"

    def test_snapshot_restore_roundtrip(self) -> None:
        store = InboxStore()
        ingest_note(store, "alpha")
        ingest_note(store, "alpha")
        store.set_state("cap-000001", "accepted", action="accept")
        snapshot = store.snapshot()
        restored = InboxStore()
        restored.restore(snapshot)
        assert restored.ids() == store.ids()
        assert restored.duplicates() == store.duplicates()
        assert restored.sequence == store.sequence
        assert restored.audit.sequence == store.audit.sequence + 1
        assert restored.audit.head is not None
        assert restored.audit.head.action is AuditAction.RESTORED
        assert restored.is_valid() is True
        assert restored.snapshot()["checksum"] != snapshot["checksum"]

    def test_restore_rejects_bad_checksum(self) -> None:
        store = InboxStore()
        ingest_note(store, "alpha")
        snapshot = dict(store.snapshot())
        snapshot["checksum"] = "0" * 64
        target = InboxStore()
        with pytest.raises(InboxStoreError, match="checksum"):
            target.restore(snapshot)

    def test_restore_rejects_invalid_payload(self) -> None:
        with pytest.raises(InboxStoreError):
            InboxStore().restore("nope")  # type: ignore[arg-type]
        with pytest.raises(InboxStoreError):
            InboxStore().restore({"sequence": 0})

    def test_restore_rejects_duplicate_for_unknown_item(self) -> None:
        store = InboxStore()
        ingest_note(store, "alpha")
        snapshot = dict(store.snapshot())
        content = {key: value for key, value in snapshot.items() if key != "checksum"}
        content["duplicates"] = [
            {
                "sequence": 2,
                "fingerprint": "a" * 64,
                "kind": "note",
                "text": "alpha",
                "original_id": "cap-000042",
            }
        ]
        content["sequence"] = 2
        content["checksum"] = checksum_value(content)
        with pytest.raises(InboxStoreError, match="unknown item"):
            InboxStore().restore(content)

    def test_validate_detects_duplicate_fingerprint_mismatch(self) -> None:
        store = InboxStore()
        ingest_note(store, "alpha")
        snapshot = dict(store.snapshot())
        content = {key: value for key, value in snapshot.items() if key != "checksum"}
        content["duplicates"] = [
            {
                "sequence": 2,
                "fingerprint": "b" * 64,
                "kind": "note",
                "text": "alpha",
                "original_id": "cap-000001",
            }
        ]
        content["sequence"] = 2
        content["checksum"] = checksum_value(content)
        store.restore(content)
        issues = store.validate()
        assert any(issue.code == "invalid_fingerprint" for issue in issues)

    def test_clear(self) -> None:
        store = InboxStore()
        ingest_note(store, "alpha")
        store.clear()
        assert len(store) == 0
        assert store.sequence == 0
        assert store.duplicates() == ()
        assert store.audit.sequence == 1
        assert store.audit.head is not None
        assert store.audit.head.action is AuditAction.CLEARED
        assert store.validate() == ()
