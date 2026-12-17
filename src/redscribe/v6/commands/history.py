"""Sequenced invocation history with recency weighting and dedupe views.

The log keeps every invocation with a monotonic integer id. Ranking helpers
collapse the log to the most recent invocation per command and derive a small
decaying weight, so the palette can float recently used commands without ever
depending on wall-clock time.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from redscribe.v6.commands.types import (
    MAX_HISTORY,
    InvocationRecord,
    InvocationStatus,
)

MAX_RECENCY_WEIGHT = 6


class HistoryError(RuntimeError):
    """Raised for invalid history operations or payloads."""


@dataclass(slots=True)
class HistoryLog:
    """An append-only invocation log with a bounded retention window."""

    limit: int = MAX_HISTORY
    _records: list[InvocationRecord] = field(default_factory=list)

    def __post_init__(self) -> None:
        if isinstance(self.limit, bool) or not isinstance(self.limit, int):
            raise HistoryError("History limit must be an integer")
        if not 1 <= self.limit <= MAX_HISTORY:
            raise HistoryError(f"History limit must be between 1 and {MAX_HISTORY}")

    def __len__(self) -> int:
        """Return the number of retained invocations."""
        return len(self._records)

    @property
    def next_sequence(self) -> int:
        """Return the id the next invocation will receive."""
        return self._records[-1].sequence + 1 if self._records else 1

    def record(
        self,
        command_id: str,
        *,
        arguments: Mapping[str, object] | None = None,
        status: InvocationStatus | str = InvocationStatus.OK,
        source: str = "palette",
        macro: str = "",
    ) -> InvocationRecord:
        """Append one invocation and return the sequenced record."""
        record = InvocationRecord(
            sequence=self.next_sequence,
            command_id=command_id,
            arguments={} if arguments is None else dict(arguments),
            status=InvocationStatus.parse(status),
            source=source,
            macro=macro,
        )
        self._records.append(record)
        if len(self._records) > self.limit:
            del self._records[: len(self._records) - self.limit]
        return record

    def entries(self) -> tuple[InvocationRecord, ...]:
        """Return every retained invocation in sequence order."""
        return tuple(self._records)

    def latest(self) -> InvocationRecord | None:
        """Return the most recent invocation, if any."""
        return self._records[-1] if self._records else None

    def for_command(self, command_id: str) -> tuple[InvocationRecord, ...]:
        """Return invocations of one command in sequence order."""
        return tuple(record for record in self._records if record.command_id == command_id)

    def deduplicated(self) -> tuple[InvocationRecord, ...]:
        """Return the latest invocation per command, most recent first."""
        seen: dict[str, InvocationRecord] = {}
        for record in reversed(self._records):
            seen.setdefault(record.command_id, record)
        return tuple(seen.values())

    def recent_commands(self, limit: int = 10) -> tuple[str, ...]:
        """Return recently invoked command ids, newest first."""
        if limit < 0:
            raise HistoryError("Limit cannot be negative")
        return tuple(record.command_id for record in self.deduplicated()[:limit])

    def recency_weight(self, command_id: str) -> int:
        """Return a decaying weight for a command, newest highest."""
        for position, record in enumerate(self.deduplicated()):
            if record.command_id == command_id:
                return max(1, MAX_RECENCY_WEIGHT - position)
        return 0

    def recency_weights(self) -> dict[str, int]:
        """Return weights for every command present in the log."""
        return {
            record.command_id: max(1, MAX_RECENCY_WEIGHT - position)
            for position, record in enumerate(self.deduplicated())
        }

    def counts(self) -> dict[str, int]:
        """Return invocation counts per command, sorted by id."""
        counts: dict[str, int] = {}
        for record in self._records:
            counts[record.command_id] = counts.get(record.command_id, 0) + 1
        return dict(sorted(counts.items()))

    def failures(self) -> tuple[InvocationRecord, ...]:
        """Return invocations that did not succeed."""
        return tuple(record for record in self._records if record.status is not InvocationStatus.OK)

    def clear(self) -> int:
        """Drop every invocation and return how many were removed."""
        removed = len(self._records)
        self._records.clear()
        return removed

    def snapshot(self) -> dict[str, object]:
        """Return a JSON-safe history snapshot."""
        return {
            "limit": self.limit,
            "records": [record.as_dict() for record in self._records],
        }

    def restore(self, payload: Mapping[str, object]) -> None:
        """Replace the log from a snapshot, validating sequence order."""
        if not isinstance(payload, Mapping):
            raise HistoryError("History snapshot must be a mapping")
        raw_records = payload.get("records", ())
        if not isinstance(raw_records, (list, tuple)):
            raise HistoryError("History records must be a sequence")
        limit = payload.get("limit", self.limit)
        if isinstance(limit, bool) or not isinstance(limit, int):
            raise HistoryError("History limit must be an integer")
        if not 1 <= limit <= MAX_HISTORY:
            raise HistoryError(f"History limit must be between 1 and {MAX_HISTORY}")
        records: list[InvocationRecord] = []
        previous = 0
        for entry in raw_records:
            if not isinstance(entry, Mapping):
                raise HistoryError("History records must be mappings")
            arguments = entry.get("arguments", {})
            if not isinstance(arguments, Mapping):
                raise HistoryError("History arguments must be a mapping")
            try:
                record = InvocationRecord(
                    sequence=int(entry.get("sequence", 0)),
                    command_id=str(entry.get("command_id", "")),
                    arguments=dict(arguments),
                    status=InvocationStatus.parse(str(entry.get("status", "ok"))),
                    source=str(entry.get("source", "palette")),
                    macro=str(entry.get("macro", "")),
                )
            except (TypeError, ValueError) as error:
                raise HistoryError(f"Invalid history record: {error}") from error
            if record.sequence <= previous:
                raise HistoryError("History sequence must be strictly increasing")
            previous = record.sequence
            records.append(record)
        if len(records) > limit:
            raise HistoryError("History snapshot exceeds its limit")
        self.limit = limit
        self._records = records

    def validate(self) -> tuple[str, ...]:
        """Return stable problems found in the current log."""
        problems: list[str] = []
        previous = 0
        for record in self._records:
            if record.sequence <= previous:
                problems.append(f"sequence-not-increasing:{record.sequence}")
            previous = record.sequence
        if len(self._records) > self.limit:
            problems.append("over-limit")
        return tuple(problems)
