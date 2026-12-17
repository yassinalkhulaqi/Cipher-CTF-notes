"""Tests for the checksummed playbook store."""

from __future__ import annotations

import pytest

from redscribe.v6.foundation.types import canonical_json
from redscribe.v6.playbooks import (
    ExecutionTrace,
    Playbook,
    PlaybookIntegrityError,
    PlaybookRevision,
    PlaybookStore,
    RunRecord,
    RunStatus,
    Schedule,
    changed_fields,
    decode_playbook,
    decode_snapshot,
    document_checksum,
    encode_playbook,
    encode_snapshot,
    execute_dry_run,
    revision_labels,
    run_status_counts,
)

from .helpers import diamond_playbook, linear_playbook, make_playbook, make_step


def store_with_playbook() -> PlaybookStore:
    """Build a store holding one diamond playbook."""
    store = PlaybookStore()
    store.put(diamond_playbook())
    return store


def record_trace(store: PlaybookStore, playbook: Playbook) -> RunRecord:
    """Execute a playbook with the store's next run id and record it."""
    result = execute_dry_run(playbook, run_id=store.next_run_id())
    return store.record_run(result.trace, variables={"mode": "fast"})


class TestDocuments:
    def test_put_get_require(self) -> None:
        store = PlaybookStore()
        playbook = diamond_playbook()
        revision = store.put(playbook)
        assert revision.version == 1
        assert revision.changes == tuple(sorted(playbook.as_dict()))
        assert store.get("triage") == playbook
        assert store.require("triage") == playbook
        assert "triage" in store
        assert store.get("ghost") is None
        with pytest.raises(KeyError):
            store.require("ghost")
        assert len(store) == 1
        assert store.ids() == ("triage",)

    def test_put_rejects_non_playbook(self) -> None:
        with pytest.raises(ValueError):
            PlaybookStore().put("nope")  # type: ignore[arg-type]

    def test_second_put_appends_revision_with_changes(self) -> None:
        store = PlaybookStore()
        playbook = make_playbook((make_step("a"),))
        store.put(playbook)
        updated = playbook.with_step(make_step("b"))
        revision = store.put(updated, label="add-b")
        assert revision.sequence == 2
        assert revision.version == 2
        assert revision.label == "add-b"
        assert revision.changes == ("steps",)
        assert len(store.versions("triage")) == 2

    def test_history_is_globally_sequenced(self) -> None:
        store = PlaybookStore()
        store.put(make_playbook((make_step("a"),), playbook_id="alpha"))
        store.put(make_playbook((make_step("b"),), playbook_id="beta"))
        store.put(make_playbook((make_step("c"),), playbook_id="alpha"))
        sequences = [revision.sequence for revision in store.history()]
        assert sequences == [1, 2, 3]
        assert [revision.version for revision in store.versions("alpha")] == [1, 2]

    def test_delete(self) -> None:
        store = store_with_playbook()
        assert store.delete("triage")
        assert not store.delete("triage")
        assert store.get("triage") is None
        history = store.versions("triage")
        assert history[-1].checksum == "deleted"
        assert store.is_valid()

    def test_list_is_sorted(self) -> None:
        store = PlaybookStore()
        store.put(make_playbook((make_step("a"),), playbook_id="zeta"))
        store.put(make_playbook((make_step("b"),), playbook_id="alpha"))
        assert store.ids() == ("alpha", "zeta")
        assert [entry.id for entry in store.list()] == ["alpha", "zeta"]

    def test_search(self) -> None:
        store = PlaybookStore()
        store.put(make_playbook((make_step("a"),), playbook_id="alpha", tags=("web",)))
        store.put(make_playbook((make_step("b"),), playbook_id="beta"))
        assert [entry.id for entry in store.search("alpha")] == ["alpha"]
        assert [entry.id for entry in store.search("WEB")] == ["alpha"]
        assert [entry.id for entry in store.search("step b")] == ["beta"]
        assert store.search("   ") == ()

    def test_clear(self) -> None:
        store = store_with_playbook()
        store.clear()
        assert len(store) == 0
        assert store.history() == ()
        assert store.counters()["revision_sequence"] == 0


class TestRuns:
    def test_record_run(self) -> None:
        store = store_with_playbook()
        record = record_trace(store, diamond_playbook())
        assert record.sequence == 1
        assert record.run_id == "run-000001"
        assert record.status is RunStatus.SUCCEEDED
        assert record.variables == {"mode": "fast"}
        assert store.run_count == 1
        assert store.run_sequence == 1
        assert store.run("run-000001") == record
        assert store.last_run("triage") == record

    def test_run_ids_are_monotonic(self) -> None:
        store = store_with_playbook()
        first = record_trace(store, diamond_playbook())
        second = record_trace(store, diamond_playbook())
        assert (first.run_id, second.run_id) == ("run-000001", "run-000002")
        assert store.next_run_id() == "run-000003"

    def test_out_of_order_run_is_rejected(self) -> None:
        store = store_with_playbook()
        trace = execute_dry_run(diamond_playbook(), run_id="run-000005").trace
        with pytest.raises(PlaybookIntegrityError, match="monotonic"):
            store.record_run(trace)

    def test_running_trace_is_rejected(self) -> None:
        store = PlaybookStore()
        trace = ExecutionTrace(run_id="run-000001", playbook_id="triage")
        assert trace.status is RunStatus.RUNNING
        with pytest.raises(PlaybookIntegrityError, match="still running"):
            store.record_run(trace)

    def test_record_run_rejects_non_trace(self) -> None:
        with pytest.raises(ValueError):
            PlaybookStore().record_run("nope")  # type: ignore[arg-type]

    def test_runs_can_be_filtered(self) -> None:
        store = PlaybookStore()
        store.put(make_playbook((make_step("a"),), playbook_id="alpha"))
        store.put(make_playbook((make_step("b"),), playbook_id="beta"))
        record_trace(store, store.require("alpha"))
        record_trace(store, store.require("beta"))
        assert len(store.runs()) == 2
        assert len(store.runs("alpha")) == 1
        assert store.last_run("ghost") is None


class TestSchedules:
    def test_put_requires_playbook(self) -> None:
        store = PlaybookStore()
        schedule = Schedule(id="hourly", playbook_id="triage", interval_ticks=5)
        with pytest.raises(KeyError):
            store.put_schedule(schedule)

    def test_schedule_lifecycle(self) -> None:
        store = store_with_playbook()
        schedule = Schedule(id="hourly", playbook_id="triage", interval_ticks=5, next_tick=10)
        assert store.put_schedule(schedule) == schedule
        assert store.schedule("hourly") == schedule
        assert store.schedules() == (schedule,)
        assert store.schedules("triage") == (schedule,)
        assert store.schedules("other") == ()
        assert store.due_schedules(9) == ()
        assert store.due_schedules(10) == (schedule,)
        advanced = store.advance_schedules(12)
        assert advanced[0].next_tick == 15
        assert store.schedule("hourly").next_tick == 15  # type: ignore[union-attr]
        assert store.delete_schedule("hourly")
        assert not store.delete_schedule("hourly")

    def test_put_schedule_rejects_non_schedule(self) -> None:
        store = store_with_playbook()
        with pytest.raises(ValueError):
            store.put_schedule("nope")  # type: ignore[arg-type]


class TestSnapshot:
    def test_round_trip(self) -> None:
        store = store_with_playbook()
        record_trace(store, diamond_playbook())
        store.put_schedule(Schedule(id="hourly", playbook_id="triage", interval_ticks=5))
        snapshot = store.snapshot()
        restored = PlaybookStore()
        restored.restore(snapshot)
        assert restored.snapshot() == snapshot
        assert restored.counters() == store.counters()
        assert restored.is_valid()

    def test_checksum_tampering_is_rejected(self) -> None:
        store = store_with_playbook()
        snapshot = dict(store.snapshot())
        snapshot["run_sequence"] = 99
        with pytest.raises(PlaybookIntegrityError, match="checksum"):
            PlaybookStore().restore(snapshot)

    def test_restore_without_checksum_is_allowed(self) -> None:
        store = store_with_playbook()
        snapshot = {key: value for key, value in store.snapshot().items() if key != "checksum"}
        restored = PlaybookStore()
        restored.restore(snapshot)
        assert len(restored) == 1

    def test_restore_rejects_non_mapping(self) -> None:
        with pytest.raises(PlaybookIntegrityError):
            PlaybookStore().restore(["nope"])  # type: ignore[arg-type]

    def test_restore_rejects_bad_sections(self) -> None:
        with pytest.raises(PlaybookIntegrityError):
            PlaybookStore().restore({"documents": "nope"})


class TestIntegrity:
    def test_clean_store(self) -> None:
        store = store_with_playbook()
        record_trace(store, diamond_playbook())
        assert store.integrity_check() == ()
        assert store.is_valid()

    def test_run_id_mismatch_is_detected(self) -> None:
        store = store_with_playbook()
        record_trace(store, diamond_playbook())
        snapshot = dict(store.snapshot())
        runs = [dict(entry) for entry in snapshot["runs"]]  # type: ignore[union-attr]
        runs[0]["run_id"] = "run-000009"
        snapshot["runs"] = runs
        body = {key: value for key, value in snapshot.items() if key != "checksum"}
        snapshot["checksum"] = canonical_json(body)
        tampered = PlaybookStore()
        tampered.restore(snapshot)
        codes = {issue.code for issue in tampered.integrity_check()}
        assert "invalid_value" in codes

    def test_unknown_schedule_reference_is_detected(self) -> None:
        store = store_with_playbook()
        store.put_schedule(Schedule(id="hourly", playbook_id="triage", interval_ticks=5))
        store.delete("triage")
        issues = store.integrity_check()
        assert any(entry.code == "unknown_reference" for entry in issues)

    def test_missing_head_revision_is_detected(self) -> None:
        store = store_with_playbook()
        snapshot = dict(store.snapshot())
        snapshot["history"] = []
        body = {key: value for key, value in snapshot.items() if key != "checksum"}
        snapshot["checksum"] = canonical_json(body)
        tampered = PlaybookStore()
        tampered.restore(snapshot)
        codes = {issue.code for issue in tampered.integrity_check()}
        assert "missing_revision" in codes

    def test_deleted_document_without_marker(self) -> None:
        store = store_with_playbook()
        store.delete("triage")
        snapshot = dict(store.snapshot())
        history = [dict(entry) for entry in snapshot["history"]]  # type: ignore[union-attr]
        history[-1]["checksum"] = "changed"
        snapshot["history"] = history
        body = {key: value for key, value in snapshot.items() if key != "checksum"}
        snapshot["checksum"] = canonical_json(body)
        tampered = PlaybookStore()
        tampered.restore(snapshot)
        codes = {issue.code for issue in tampered.integrity_check()}
        assert "invalid_value" in codes


class TestCodecs:
    def test_playbook_round_trip(self) -> None:
        playbook = diamond_playbook()
        text = encode_playbook(playbook)
        assert text == canonical_json(playbook.as_dict())
        assert decode_playbook(text) == playbook

    def test_decode_playbook_errors(self) -> None:
        with pytest.raises(PlaybookIntegrityError):
            decode_playbook("{not json")
        with pytest.raises(PlaybookIntegrityError):
            decode_playbook("[]")
        with pytest.raises(PlaybookIntegrityError):
            decode_playbook('{"id": ""}')
        with pytest.raises(PlaybookIntegrityError):
            decode_playbook(3)  # type: ignore[arg-type]

    def test_snapshot_round_trip(self) -> None:
        store = store_with_playbook()
        text = encode_snapshot(store.snapshot())
        decoded = decode_snapshot(text)
        restored = PlaybookStore()
        restored.restore(decoded)
        assert len(restored) == 1

    def test_decode_snapshot_errors(self) -> None:
        with pytest.raises(PlaybookIntegrityError):
            decode_snapshot("{bad")
        with pytest.raises(PlaybookIntegrityError):
            decode_snapshot("[]")
        with pytest.raises(PlaybookIntegrityError):
            decode_snapshot(3)  # type: ignore[arg-type]


class TestHelpers:
    def test_changed_fields(self) -> None:
        playbook = make_playbook((make_step("a"),))
        assert changed_fields(None, playbook) == tuple(sorted(playbook.as_dict()))
        assert changed_fields(playbook, playbook) == ()
        renamed = Playbook(
            id=playbook.id,
            title="Renamed",
            description=playbook.description,
            steps=playbook.steps,
            variables=playbook.variables,
            policy=playbook.policy,
            tags=playbook.tags,
            version=playbook.version,
        )
        assert changed_fields(playbook, renamed) == ("title",)

    def test_document_checksum(self) -> None:
        playbook = linear_playbook()
        assert document_checksum(playbook) == playbook.checksum()

    def test_revision_labels(self) -> None:
        store = PlaybookStore()
        store.put(make_playbook((make_step("a"),)), label="first")
        store.put(make_playbook((make_step("b"),)), label="second")
        assert revision_labels(store, "triage") == ("first", "second")
        assert revision_labels(store, "ghost") == ()

    def test_run_status_counts(self) -> None:
        store = store_with_playbook()
        record_trace(store, diamond_playbook())
        counts = run_status_counts(store.runs())
        assert counts["succeeded"] == 1
        assert counts["failed"] == 0

    def test_counters(self) -> None:
        store = store_with_playbook()
        counters = store.counters()
        assert counters["playbooks"] == 1
        assert counters["revisions"] == 1
        assert counters["runs"] == 0

    def test_revision_validation(self) -> None:
        with pytest.raises(ValueError):
            PlaybookRevision(sequence=0, playbook_id="a", checksum="x")
        with pytest.raises(ValueError):
            PlaybookRevision(sequence=1, playbook_id="", checksum="x")
        with pytest.raises(ValueError):
            PlaybookRevision(sequence=1, playbook_id="a", checksum="")
        revision = PlaybookRevision(
            sequence=1,
            playbook_id="a",
            checksum="x",
            changes=("title",),
        )
        assert PlaybookRevision.from_dict(revision.as_dict()) == revision
