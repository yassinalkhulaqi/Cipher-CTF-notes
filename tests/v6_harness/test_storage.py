"""Tests for the in-memory stores backing the testing harness."""

from __future__ import annotations

from typing import Any

import pytest

from redscribe.v6.harness.storage import (
    ContentStore,
    RunStore,
    StoredContent,
    StoreError,
    checksum_mapping,
    decode_value,
    encode_mapping,
    encode_value,
    merge_mappings,
)
from redscribe.v6.harness.types import (
    CaseStatus,
    HarnessRun,
    RunRecord,
    SuiteReport,
)
from redscribe.v6.harness.types import (
    TestCaseResult as CaseResult,
)
from redscribe.v6.harness.types import (
    TestReport as Report,
)


class TestStoredContent:
    def test_fields_and_checksum(self) -> None:
        entry = StoredContent(path="./a//b.txt", content="hello", revision=2)
        assert entry.path == "a/b.txt"
        assert entry.revision == 2
        assert len(entry.checksum) == 64
        payload = entry.as_dict()
        assert payload["content"] == "hello"
        assert StoredContent.from_dict(payload) == entry

    def test_explicit_checksum_is_verified(self) -> None:
        good = StoredContent(path="a.txt", content="hello", revision=1).checksum
        assert (
            StoredContent(path="a.txt", content="hello", revision=1, checksum=good).checksum == good
        )
        with pytest.raises(StoreError, match="Checksum mismatch"):
            StoredContent(path="a.txt", content="hello", revision=1, checksum="0" * 64)

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"path": "", "content": "x", "revision": 1}, "Path cannot be blank"),
            ({"path": "a.txt", "content": 5, "revision": 1}, "must be text"),
            ({"path": "a.txt", "content": "x", "revision": 0}, "positive integer"),
            ({"path": "a.txt", "content": "x", "revision": True}, "positive integer"),
        ],
    )
    def test_rejects(self, kwargs: dict[str, Any], match: str) -> None:
        with pytest.raises(StoreError, match=match):
            StoredContent(**kwargs)

    def test_from_dict_requires_mapping(self) -> None:
        with pytest.raises(StoreError, match="must be a mapping"):
            StoredContent.from_dict([])  # type: ignore[arg-type]


class TestContentStore:
    def test_receive_and_approve(self) -> None:
        store = ContentStore()
        assert len(store) == 0
        received = store.receive("reports/a.txt", "first")
        assert received.revision == 1
        assert store.revision == 1
        assert store.received("reports/a.txt") == "first"
        assert store.approved("reports/a.txt") is None
        assert store.approve("reports/a.txt")
        assert store.revision == 2
        assert store.approved("reports/a.txt") == "first"
        assert len(store) == 1

    def test_approve_unknown_path(self) -> None:
        assert not ContentStore().approve("missing.txt")

    def test_receive_updates_revision(self) -> None:
        store = ContentStore()
        store.receive("a.txt", "one")
        second = store.receive("a.txt", "two")
        assert second.revision == 2
        assert store.received("a.txt") == "two"
        assert store.received_entry("a.txt") == second
        assert store.received_entry("missing") is None

    def test_pending_and_stale(self) -> None:
        store = ContentStore()
        assert store.pending() == ()
        store.receive("a.txt", "one")
        assert store.pending() == ("a.txt",)
        store.approve("a.txt")
        assert store.pending() == ()
        store.receive("a.txt", "two")
        assert store.pending() == ("a.txt",)
        assert store.stale() == ()
        store.reject("a.txt")
        assert store.stale() == ("a.txt",)
        assert store.pending() == ("a.txt",)

    def test_reject_and_clear(self) -> None:
        store = ContentStore()
        store.receive("a.txt", "one")
        store.receive("b.txt", "two")
        assert store.reject("a.txt")
        assert not store.reject("a.txt")
        assert store.clear_received() == 1
        assert store.received_mapping() == {}

    def test_approve_all(self) -> None:
        store = ContentStore()
        store.receive("a.txt", "one")
        store.receive("b.txt", "two")
        store.receive("c.txt", "three")
        store.approve("c.txt")
        store.receive("c.txt", "changed")
        assert store.approve_all() == 3
        assert store.pending() == ()
        assert store.approved("c.txt") == "changed"

    def test_mappings_are_sorted(self) -> None:
        store = ContentStore()
        for path in ("z.txt", "a.txt", "m.txt"):
            store.receive(path, path)
            store.approve(path)
        assert list(store.approved_mapping()) == ["a.txt", "m.txt", "z.txt"]
        assert [entry.path for entry in store.approved_entries()] == ["a.txt", "m.txt", "z.txt"]
        assert [entry.path for entry in store.received_entries()] == ["a.txt", "m.txt", "z.txt"]

    def test_limit(self) -> None:
        store = ContentStore(limit=2)
        store.receive("a", "1")
        store.receive("b", "2")
        with pytest.raises(StoreError, match="exceeds"):
            store.receive("c", "3")
        store.receive("a", "updated")
        assert store.received("a") == "updated"
        with pytest.raises(StoreError, match="positive integer"):
            ContentStore(limit=0)

    def test_snapshot_round_trip(self) -> None:
        store = ContentStore()
        store.receive("a.txt", "one")
        store.approve("a.txt")
        store.receive("b.txt", "two")
        payload = store.snapshot()
        restored = ContentStore()
        restored.restore(payload)
        assert restored.approved_mapping() == store.approved_mapping()
        assert restored.received_mapping() == store.received_mapping()
        assert restored.revision == store.revision
        assert restored.pending() == store.pending()

    def test_restore_validation(self) -> None:
        store = ContentStore()
        with pytest.raises(StoreError, match="must be a mapping"):
            store.restore([])  # type: ignore[arg-type]
        with pytest.raises(StoreError, match="approved must be a sequence"):
            store.restore({"approved": "x"})
        with pytest.raises(StoreError, match="entries must be mappings"):
            store.restore({"approved": [1]})
        with pytest.raises(StoreError, match="revision must be a non-negative"):
            store.restore({"revision": -1})

    def test_restore_replaces_state(self) -> None:
        store = ContentStore()
        store.receive("a.txt", "one")
        store.restore({"approved": [], "received": []})
        assert store.received_mapping() == {}
        assert store.pending() == ()

    def test_clear(self) -> None:
        store = ContentStore()
        store.receive("a.txt", "one")
        store.approve("a.txt")
        store.clear()
        assert len(store) == 0
        assert store.received_mapping() == {}


def _run(sequence: int, status: CaseStatus = CaseStatus.PASSED) -> HarnessRun:
    case = CaseResult(
        id=f"unit.case{sequence}",
        suite="unit",
        name=f"case{sequence}",
        status=status,
        ticks=sequence,
    )
    report = Report(
        sequence=sequence,
        suites=(SuiteReport(id="unit", name="Unit", cases=(case,)),),
    )
    return HarnessRun(
        sequence=sequence,
        seed=1,
        suite="unit",
        records=(
            RunRecord(
                sequence=1,
                suite="unit",
                case=case.name,
                status=status,
                ticks=sequence,
            ),
        ),
        report=report,
    )


class TestRunStore:
    def test_record_assigns_sequences(self) -> None:
        store = RunStore()
        assert store.latest() is None
        first = store.record(seed=1, suite="unit", records=(), report=None)
        second = store.record(seed=1, suite="unit", records=(), report=None)
        assert first.sequence == 1
        assert second.sequence == 2
        assert store.sequence == 2
        assert store.latest() == second
        assert store.all() == (first, second)
        assert store.get(1) == first
        assert store.get(9) is None

    def test_by_status_and_failing(self) -> None:
        store = RunStore()
        store.record(seed=1, suite="unit", records=(), report=None)
        store.record(
            seed=1,
            suite="unit",
            records=(RunRecord(sequence=1, suite="unit", case="a", status=CaseStatus.FAILED),),
            report=None,
        )
        assert len(store.by_status("passed")) == 1
        assert len(store.by_status(CaseStatus.FAILED)) == 1
        assert len(store.failing()) == 1
        assert store.failing()[0].sequence == 2

    def test_limit_trims_oldest(self) -> None:
        store = RunStore(limit=2)
        for _ in range(3):
            store.record(seed=1, suite="unit", records=(), report=None)
        assert len(store) == 2
        assert tuple(run.sequence for run in store.all()) == (2, 3)
        assert store.sequence == 3
        with pytest.raises(StoreError, match="positive integer"):
            RunStore(limit=0)

    def test_clear(self) -> None:
        store = RunStore()
        store.record(seed=1, suite="unit", records=(), report=None)
        store.clear()
        assert len(store) == 0
        assert store.sequence == 0

    def test_snapshot_round_trip(self) -> None:
        store = RunStore()
        store.record(seed=1, suite="unit", records=(), report=_run(1).report)
        store.record(
            seed=2,
            suite="unit",
            records=(RunRecord(sequence=1, suite="unit", case="a", status=CaseStatus.FAILED),),
            report=_run(2, CaseStatus.FAILED).report,
        )
        payload = store.snapshot()
        restored = RunStore()
        restored.restore(payload)
        assert restored.sequence == store.sequence
        assert restored.all() == store.all()
        assert restored.latest() == store.latest()

    def test_restore_validation(self) -> None:
        store = RunStore()
        with pytest.raises(StoreError, match="must be a mapping"):
            store.restore([])  # type: ignore[arg-type]
        with pytest.raises(StoreError, match="runs must be a sequence"):
            store.restore({"runs": "x"})
        with pytest.raises(StoreError, match="sequence must be a non-negative"):
            store.restore({"runs": [], "sequence": -1})
        with pytest.raises(ValueError, match="Run must be a mapping"):
            store.restore({"runs": [1]})


class TestEncodingHelpers:
    def test_encode_and_decode(self) -> None:
        value = {"b": 2, "a": [1, 2]}
        encoded = encode_value(value)
        assert encoded == '{"a":[1,2],"b":2}'
        assert decode_value(encoded) == value

    def test_decode_rejects(self) -> None:
        with pytest.raises(StoreError, match="must be text"):
            decode_value(5)  # type: ignore[arg-type]
        with pytest.raises(StoreError, match="Invalid JSON"):
            decode_value("{nope")

    def test_encode_mapping_sorts(self) -> None:
        assert encode_mapping({"b": "2", "a": "1"}) == {"a": "1", "b": "2"}
        with pytest.raises(StoreError, match="Expected a mapping"):
            encode_mapping("nope")  # type: ignore[arg-type]

    def test_merge_mappings(self) -> None:
        merged = merge_mappings({"b": "1", "a": "x"}, {"b": "2", "c": "3"})
        assert merged == {"a": "x", "b": "2", "c": "3"}
        assert list(merged) == ["a", "b", "c"]

    def test_checksum_mapping(self) -> None:
        left = checksum_mapping({"a": "1", "b": "2"})
        right = checksum_mapping({"b": "2", "a": "1"})
        assert left == right
        assert left != checksum_mapping({"a": "1"})
