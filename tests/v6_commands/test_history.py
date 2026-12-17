"""Tests for the sequenced invocation history."""

from __future__ import annotations

import pytest

from redscribe.v6.commands.history import (
    MAX_RECENCY_WEIGHT,
    HistoryError,
    HistoryLog,
)
from redscribe.v6.commands.types import InvocationStatus


class TestRecording:
    def test_monotonic_sequences(self) -> None:
        log = HistoryLog()
        first = log.record("note.create")
        second = log.record("note.search")
        assert (first.sequence, second.sequence) == (1, 2)
        assert log.next_sequence == 3
        assert len(log) == 2

    def test_arguments_and_status(self) -> None:
        record = HistoryLog().record(
            "note.create",
            arguments={"title": "x"},
            status="failed",
            source="api",
        )
        assert record.arguments == {"title": "x"}
        assert record.status is InvocationStatus.FAILED
        assert record.source == "api"

    def test_invalid_status(self) -> None:
        with pytest.raises(ValueError, match="Unknown invocation status"):
            HistoryLog().record("note.create", status="exploded")

    def test_invalid_source(self) -> None:
        with pytest.raises(ValueError, match="source"):
            HistoryLog().record("note.create", source="robot")

    def test_retention_window(self) -> None:
        log = HistoryLog(limit=3)
        for index in range(5):
            log.record(f"cmd.{index}")
        assert [record.command_id for record in log.entries()] == [
            "cmd.2",
            "cmd.3",
            "cmd.4",
        ]
        assert log.next_sequence == 6

    @pytest.mark.parametrize("limit", [0, -1, 201, True, 1.5])
    def test_invalid_limit(self, limit: object) -> None:
        with pytest.raises(HistoryError, match="limit"):
            HistoryLog(limit=limit)  # type: ignore[arg-type]


class TestViews:
    def populated(self) -> HistoryLog:
        log = HistoryLog()
        log.record("a.one")
        log.record("b.two")
        log.record("a.one")
        return log

    def test_latest(self) -> None:
        assert HistoryLog().latest() is None
        assert self.populated().latest() == self.populated().entries()[-1]

    def test_for_command(self) -> None:
        entries = self.populated().for_command("a.one")
        assert [record.sequence for record in entries] == [1, 3]

    def test_deduplicated(self) -> None:
        deduped = self.populated().deduplicated()
        assert [record.command_id for record in deduped] == ["a.one", "b.two"]
        assert [record.sequence for record in deduped] == [3, 2]

    def test_recent_commands(self) -> None:
        log = self.populated()
        assert log.recent_commands() == ("a.one", "b.two")
        assert log.recent_commands(1) == ("a.one",)
        with pytest.raises(HistoryError, match="negative"):
            log.recent_commands(-1)

    def test_recency_weights(self) -> None:
        log = self.populated()
        weights = log.recency_weights()
        assert weights["a.one"] == MAX_RECENCY_WEIGHT
        assert weights["b.two"] == MAX_RECENCY_WEIGHT - 1
        assert log.recency_weight("a.one") == MAX_RECENCY_WEIGHT
        assert log.recency_weight("missing.cmd") == 0

    def test_weight_floor(self) -> None:
        log = HistoryLog()
        for index in range(10):
            log.record(f"cmd.{index}")
        assert log.recency_weight("cmd.0") == 1

    def test_counts_and_failures(self) -> None:
        log = self.populated()
        log.record("b.two", status="denied")
        assert log.counts() == {"a.one": 2, "b.two": 2}
        assert [record.status for record in log.failures()] == [InvocationStatus.DENIED]

    def test_clear(self) -> None:
        log = self.populated()
        assert log.clear() == 3
        assert len(log) == 0
        assert log.clear() == 0


class TestPersistence:
    def test_snapshot_round_trip(self) -> None:
        log = HistoryLog()
        log.record("a.one", arguments={"x": 1})
        log.record("b.two", status="denied")
        snapshot = log.snapshot()
        restored = HistoryLog()
        restored.restore(snapshot)
        assert restored.entries() == log.entries()
        assert restored.limit == log.limit

    def test_restore_rejects_unsorted(self) -> None:
        log = HistoryLog()
        with pytest.raises(HistoryError, match="strictly increasing"):
            log.restore(
                {
                    "records": [
                        {"sequence": 2, "command_id": "a.b"},
                        {"sequence": 1, "command_id": "a.b"},
                    ]
                }
            )

    def test_restore_rejects_over_limit(self) -> None:
        log = HistoryLog(limit=1)
        with pytest.raises(HistoryError, match="exceeds"):
            log.restore(
                {
                    "limit": 1,
                    "records": [
                        {"sequence": 1, "command_id": "a.b"},
                        {"sequence": 2, "command_id": "a.b"},
                    ],
                }
            )

    def test_restore_rejects_bad_shape(self) -> None:
        log = HistoryLog()
        with pytest.raises(HistoryError, match="mapping"):
            log.restore([])  # type: ignore[arg-type]
        with pytest.raises(HistoryError, match="sequence"):
            log.restore({"records": "nope"})
        with pytest.raises(HistoryError, match="mappings"):
            log.restore({"records": [3]})
        with pytest.raises(HistoryError, match="arguments"):
            log.restore({"records": [{"sequence": 1, "command_id": "a.b", "arguments": 3}]})
        with pytest.raises(HistoryError, match="Invalid history record"):
            log.restore({"records": [{"sequence": 1, "command_id": "Bad"}]})

    def test_restore_rejects_bad_limit(self) -> None:
        with pytest.raises(HistoryError, match="limit"):
            HistoryLog().restore({"limit": 0, "records": []})

    def test_validate(self) -> None:
        log = HistoryLog()
        log.record("a.one")
        assert log.validate() == ()
