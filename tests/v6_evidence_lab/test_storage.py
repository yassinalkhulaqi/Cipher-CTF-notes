"""Tests for the custody chain and evidence store."""

from __future__ import annotations

from dataclasses import replace

import pytest

from redscribe.v6.evidence_lab.storage import (
    CustodyIntegrityError,
    CustodyLog,
    EvidenceStore,
    bundle_items_by_name,
    custody_from_items,
)
from redscribe.v6.evidence_lab.types import (
    GENESIS_CHAIN,
    CustodyAction,
    EvidenceBundle,
)

DIGEST_A = "a" * 64
DIGEST_B = "b" * 64


def make_log() -> CustodyLog:
    return (
        CustodyLog.empty()
        .append("analyst", CustodyAction.REGISTERED, DIGEST_A, "collected")
        .append("analyst", CustodyAction.HASHED, DIGEST_A)
        .append("reviewer", CustodyAction.VERIFIED, DIGEST_A, "ok")
    )


class TestCustodyLog:
    def test_empty_state(self) -> None:
        log = CustodyLog.empty()
        assert log.is_empty
        assert log.size == 0
        assert log.head == GENESIS_CHAIN
        assert log.sequence == 0
        assert log.last is None
        assert log.event(1) is None
        assert log.verify().ok
        assert log.verify().checked == 0
        assert log.actors() == ()

    def test_append_builds_chain(self) -> None:
        log = make_log()
        assert log.size == 3
        assert log.sequence == 3
        assert log.last is not None
        assert log.last.sequence == 3
        assert log.event(2) is not None
        assert log.event(2).action is CustodyAction.HASHED  # type: ignore[union-attr]
        assert log.events[0].previous == GENESIS_CHAIN
        assert log.events[1].previous == log.events[0].chain
        assert log.events[2].previous == log.events[1].chain
        assert log.head == log.events[2].chain
        assert log.verify().ok
        assert log.verify().head == log.head

    def test_append_validation(self) -> None:
        log = CustodyLog.empty()
        with pytest.raises(CustodyIntegrityError):
            log.append("", CustodyAction.REGISTERED, DIGEST_A)
        with pytest.raises(CustodyIntegrityError):
            log.append("analyst", CustodyAction.REGISTERED, "short")
        with pytest.raises(CustodyIntegrityError):
            log.append("analyst", "teleport", DIGEST_A)
        with pytest.raises(CustodyIntegrityError):
            log.append("analyst", CustodyAction.REGISTERED, DIGEST_A, "x" * 3000)

    def test_structural_validation(self) -> None:
        log = make_log()
        with pytest.raises(CustodyIntegrityError, match="Non-contiguous"):
            CustodyLog(events=(replace(log.events[1], sequence=9),))
        with pytest.raises(CustodyIntegrityError, match="does not link"):
            CustodyLog(events=(replace(log.events[0], previous="f" * 64),))
        with pytest.raises(CustodyIntegrityError, match="CustodyEvent"):
            CustodyLog(events=(None,))  # type: ignore[arg-type]

    def test_tampering_breaks_verification(self) -> None:
        log = make_log()
        tampered = CustodyLog(
            events=(log.events[0], replace(log.events[1], note="edited"), log.events[2])
        )
        result = tampered.verify()
        assert not result.ok
        assert result.broken_at == 2
        assert "Chain digest" in result.reason
        assert result.checked == 1
        with pytest.raises(CustodyIntegrityError):
            tampered.require_valid()

    def test_previous_link_defense_in_depth(self) -> None:
        log = make_log()
        object.__setattr__(
            log,
            "events",
            (log.events[0], replace(log.events[1], previous="f" * 64), log.events[2]),
        )
        result = log.verify()
        assert not result.ok
        assert result.broken_at == 2
        assert "Previous link" in result.reason

    def test_sequence_defense_in_depth(self) -> None:
        log = make_log()
        object.__setattr__(log, "events", (replace(log.events[0], sequence=5),))
        result = log.verify()
        assert not result.ok
        assert "Unexpected sequence" in result.reason

    def test_queries(self) -> None:
        log = make_log()
        assert len(log.by_action(CustodyAction.HASHED)) == 1
        assert len(log.by_action("registered")) == 1
        assert len(log.by_actor("ANALYST")) == 2
        assert log.by_actor("nobody") == ()
        assert log.actors() == ("analyst", "reviewer")
        assert len(log.digest()) == 64
        assert log.digest() == make_log().digest()
        assert log.digest() != log.append("x", "sealed", DIGEST_B).digest()

    def test_json_round_trip(self) -> None:
        log = make_log()
        text = log.to_json()
        restored = CustodyLog.from_json(text)
        assert restored == log
        assert restored.verify().ok
        assert restored.as_dict() == log.as_dict()

    def test_from_json_rejects_tampering(self) -> None:
        log = make_log()
        payload = log.as_dict()
        events = payload["events"]
        assert isinstance(events, list)
        events[1]["note"] = "edited"  # type: ignore[index]
        from redscribe.v6.evidence_lab.types import canonical_json

        with pytest.raises(CustodyIntegrityError):
            CustodyLog.from_json(canonical_json(payload))

    def test_from_json_rejects_garbage(self) -> None:
        with pytest.raises(CustodyIntegrityError, match="Invalid custody JSON"):
            CustodyLog.from_json("{")
        with pytest.raises(CustodyIntegrityError, match="must be an object"):
            CustodyLog.from_json("[]")
        with pytest.raises(CustodyIntegrityError):
            CustodyLog.from_dict({"events": [{"sequence": 1}]})
        with pytest.raises(CustodyIntegrityError):
            CustodyLog.from_dict({"events": "nope"})

    def test_from_events_helper(self) -> None:
        log = make_log()
        assert CustodyLog.from_events(log.events) == log


class TestEvidenceStore:
    def test_records_and_bundles(self) -> None:
        store = EvidenceStore()
        assert len(store) == 0
        assert store.names() == ()
        assert store.bundles() == ()
        assert store.bundle("x") is None
        with pytest.raises(KeyError):
            store.require("x")
        event = store.record("analyst", "registered", DIGEST_A, "first")
        assert event.sequence == 1
        assert store.custody.size == 1
        bundle = EvidenceBundle(name="case")
        assert store.register(bundle) is bundle
        assert store.bundle("case") == bundle
        assert store.require("case") == bundle
        assert store.names() == ("case",)
        assert store.bundles() == (bundle,)
        assert len(store) == 1
        assert store.verify().ok

    def test_register_rejects_non_bundle(self) -> None:
        store = EvidenceStore()
        with pytest.raises(CustodyIntegrityError):
            store.register("nope")  # type: ignore[arg-type]

    def test_snapshot_round_trip(self) -> None:
        store = EvidenceStore()
        store.record("analyst", "registered", DIGEST_A)
        store.record("reviewer", "verified", DIGEST_A)
        store.register(EvidenceBundle(name="case"))
        snapshot = store.snapshot()
        assert snapshot["custody_digest"] == store.custody.digest()
        restored = EvidenceStore.from_snapshot(snapshot)
        assert restored.names() == ("case",)
        assert restored.custody == store.custody
        assert restored.verify().ok
        assert restored.snapshot() == snapshot

    def test_snapshot_rejects_corruption(self) -> None:
        store = EvidenceStore()
        store.record("analyst", "registered", DIGEST_A)
        snapshot = store.snapshot()
        snapshot["custody_digest"] = "f" * 64
        with pytest.raises(CustodyIntegrityError, match="digest"):
            EvidenceStore.from_snapshot(snapshot)
        with pytest.raises(CustodyIntegrityError):
            EvidenceStore.from_snapshot({"custody": "nope"})
        with pytest.raises(CustodyIntegrityError):
            EvidenceStore.from_snapshot({"bundles": "nope"})
        with pytest.raises(CustodyIntegrityError):
            EvidenceStore.from_snapshot({"bundles": [{"name": ""}]})

    def test_custody_from_items(self) -> None:
        log = custody_from_items("analyst", [("a.bin", b"one"), ("b.bin", b"two")])
        assert log.size == 2
        assert log.verify().ok
        assert log.events[0].note == "registered a.bin (3 bytes)"
        assert log.events[0].action is CustodyAction.REGISTERED

    def test_bundle_items_by_name(self) -> None:
        from redscribe.v6.evidence_lab.types import BundleItem

        bundle = EvidenceBundle(
            name="case",
            items=(BundleItem(name="a", digest=DIGEST_A, size=1),),
        )
        index = bundle_items_by_name(bundle)
        assert set(index) == {"a"}
        assert index["a"].size == 1
