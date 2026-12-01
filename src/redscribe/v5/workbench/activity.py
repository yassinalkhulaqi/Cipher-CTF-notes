"""Activity timeline aggregation for the workbench."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from .types import ActivityCursor, ActivityEntry, ActivitySeverity

__all__ = [
    "ActivityDigest",
    "ActivityStore",
    "collapse_entries",
    "severity_counts",
]


@dataclass(frozen=True, slots=True)
class ActivityDigest:
    """Aggregated view of a timeline window."""

    total: int
    counts: Mapping[str, int]
    latest: ActivityEntry | None
    oldest: ActivityEntry | None

    def describe(self) -> str:
        """One-line summary."""
        if self.latest is None:
            return "no activity"
        return f"{self.total} events, latest #{self.latest.sequence}"


def severity_counts(entries: Iterable[ActivityEntry]) -> dict[str, int]:
    """Count entries by severity, including zero buckets."""
    counts = {severity.value: 0 for severity in ActivitySeverity}
    for entry in entries:
        counts[entry.severity.value] += 1
    return counts


def collapse_entries(entries: Sequence[ActivityEntry]) -> tuple[ActivityEntry, ...]:
    """Merge consecutive entries with the same kind, actor, and target.

    The surviving entry keeps the newest sequence and a count embedded in its
    summary, so a burst of identical events does not flood the timeline.
    """
    if not entries:
        return ()
    collapsed: list[ActivityEntry] = []
    counts: list[int] = []
    for entry in entries:
        previous = collapsed[-1] if collapsed else None
        if (
            previous is not None
            and previous.kind == entry.kind
            and previous.actor == entry.actor
            and previous.target == entry.target
            and previous.severity is entry.severity
        ):
            counts[-1] += 1
            collapsed[-1] = entry
        else:
            collapsed.append(entry)
            counts.append(1)
    result: list[ActivityEntry] = []
    for entry, count in zip(collapsed, counts, strict=True):
        if count > 1:
            result.append(
                ActivityEntry(
                    entry.sequence,
                    entry.kind,
                    entry.actor,
                    f"{entry.summary} (×{count})",
                    entry.target,
                    entry.severity,
                    entry.tags,
                )
            )
        else:
            result.append(entry)
    return tuple(result)


class ActivityStore:
    """Append-only, bounded activity log with pure query methods."""

    def __init__(self, entries: Iterable[ActivityEntry] = (), limit: int = 500) -> None:
        if limit < 1:
            raise ValueError("limit must be positive")
        self._limit = limit
        self._entries: list[ActivityEntry] = list(entries)
        self._sequence = max((entry.sequence for entry in self._entries), default=0)

    @property
    def entries(self) -> tuple[ActivityEntry, ...]:
        """All retained entries, oldest first."""
        return tuple(self._entries)

    @property
    def sequence(self) -> int:
        """Sequence number of the most recent entry."""
        return self._sequence

    @property
    def latest(self) -> ActivityEntry | None:
        """Most recent entry, if any."""
        return self._entries[-1] if self._entries else None

    def append(
        self,
        kind: str,
        actor: str,
        summary: str,
        target: str = "",
        severity: ActivitySeverity = ActivitySeverity.INFO,
        tags: tuple[str, ...] = (),
    ) -> ActivityEntry:
        """Append an entry, assigning the next sequence number."""
        if not kind.strip() or not summary.strip():
            raise ValueError("kind and summary must not be blank")
        self._sequence += 1
        entry = ActivityEntry(self._sequence, kind, actor, summary, target, severity, tags)
        self._entries.append(entry)
        if len(self._entries) > self._limit:
            self._entries.pop(0)
        return entry

    def query(self, cursor: ActivityCursor) -> tuple[ActivityEntry, ...]:
        """Return entries after a cursor, optionally filtered by severity."""
        matches = [
            entry
            for entry in self._entries
            if entry.sequence > cursor.sequence
            and (cursor.severity is None or entry.severity is cursor.severity)
        ]
        return tuple(matches[: cursor.limit])

    def since(self, sequence: int) -> tuple[ActivityEntry, ...]:
        """Return everything after a sequence number."""
        return tuple(entry for entry in self._entries if entry.sequence > sequence)

    def by_severity(self, severity: ActivitySeverity) -> tuple[ActivityEntry, ...]:
        """Return entries of one severity."""
        return tuple(entry for entry in self._entries if entry.severity is severity)

    def by_tag(self, tag: str) -> tuple[ActivityEntry, ...]:
        """Return entries carrying a tag."""
        needle = tag.strip().lower()
        return tuple(entry for entry in self._entries if entry.has_tag(needle))

    def search(self, needle: str) -> tuple[ActivityEntry, ...]:
        """Case-insensitive search over summary, actor, and target."""
        text = needle.strip().lower()
        if not text:
            return self.entries
        return tuple(
            entry
            for entry in self._entries
            if text in entry.summary.lower()
            or text in entry.actor.lower()
            or text in entry.target.lower()
        )

    def digest(self, entries: Sequence[ActivityEntry] | None = None) -> ActivityDigest:
        """Summarize a window, defaulting to all retained entries."""
        window = tuple(entries) if entries is not None else self.entries
        return ActivityDigest(
            total=len(window),
            counts=severity_counts(window),
            latest=window[-1] if window else None,
            oldest=window[0] if window else None,
        )

    def redact(self, secrets: frozenset[str]) -> tuple[ActivityEntry, ...]:
        """Return entries with secret values masked in summaries and targets."""
        safe: list[ActivityEntry] = []
        for entry in self._entries:
            summary = entry.summary
            target = entry.target
            for secret in secrets:
                if not secret:
                    continue
                summary = summary.replace(secret, "[redacted]")
                target = target.replace(secret, "[redacted]")
            safe.append(
                ActivityEntry(
                    entry.sequence,
                    entry.kind,
                    entry.actor,
                    summary,
                    target,
                    entry.severity,
                    entry.tags,
                )
            )
        return tuple(safe)

    def trending_tags(self, limit: int = 5) -> tuple[tuple[str, int], ...]:
        """Return the most common tags, newest-first on ties."""
        if limit < 1:
            return ()
        counter: Counter[str] = Counter()
        for entry in reversed(self._entries):
            counter.update(entry.tags)
        return tuple(sorted(counter.items(), key=lambda item: (-item[1], item[0]))[:limit])
