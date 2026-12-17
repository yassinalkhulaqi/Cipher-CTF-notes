"""Revisioned storage for command-center state.

Every saved payload is canonicalized and checksummed, revisions are monotonic
integers, and the head pointer can be rolled back without losing the newer
revisions until the next save. Nothing touches the filesystem or the clock.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from redscribe.v6.foundation.types import ValidationIssue, canonical_json
from redscribe.v6.foundation.validation import (
    CODE_INVALID_CHECKSUM,
    CODE_INVALID_TYPE,
    CODE_INVALID_VALUE,
    ValidationReport,
    compute_checksum,
    verify_checksum,
)

MAX_REVISIONS = 50


class StorageError(RuntimeError):
    """Raised when stored command-center state is invalid."""


@dataclass(frozen=True, slots=True)
class StoredState:
    """One immutable, checksummed snapshot revision."""

    revision: int
    checksum: str
    payload: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if isinstance(self.revision, bool) or not isinstance(self.revision, int):
            raise ValueError("Revision must be an integer")
        if self.revision < 1:
            raise ValueError("Revision must be positive")
        if not isinstance(self.payload, Mapping):
            raise ValueError("Stored payload must be a mapping")
        object.__setattr__(self, "payload", dict(self.payload))
        expected = compute_checksum(self.payload)
        if self.checksum and self.checksum != expected:
            raise StorageError(f"Checksum mismatch for revision {self.revision}")
        object.__setattr__(self, "checksum", self.checksum or expected)

    def verify(self) -> bool:
        """Return whether the payload still matches its checksum."""
        return verify_checksum(self.payload, self.checksum)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "revision": self.revision,
            "checksum": self.checksum,
            "payload": dict(self.payload),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> StoredState:
        """Build a stored state from a decoded snapshot entry."""
        if not isinstance(raw, Mapping):
            raise StorageError("Stored state entries must be mappings")
        payload = raw.get("payload", {})
        if not isinstance(payload, Mapping):
            raise StorageError("Stored payload must be a mapping")
        revision = raw.get("revision", 0)
        if isinstance(revision, bool) or not isinstance(revision, (int, str)):
            raise StorageError("Stored revision must be an integer")
        try:
            parsed_revision = int(revision)
        except ValueError as error:
            raise StorageError("Stored revision must be an integer") from error
        return cls(
            revision=parsed_revision,
            checksum=str(raw.get("checksum", "")),
            payload={str(key): value for key, value in payload.items()},
        )


class CommandCenterStore:
    """A bounded revision log with a movable head pointer."""

    def __init__(self, limit: int = MAX_REVISIONS) -> None:
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise StorageError("Store limit must be a positive integer")
        self._limit = min(limit, MAX_REVISIONS)
        self._states: list[StoredState] = []
        self._head = -1
        self._counter = 0

    def __len__(self) -> int:
        """Return the number of retained revisions."""
        return len(self._states)

    @property
    def limit(self) -> int:
        """Return the revision retention limit."""
        return self._limit

    @property
    def head(self) -> StoredState | None:
        """Return the current head revision, if any."""
        return self._states[self._head] if self._head >= 0 else None

    @property
    def head_revision(self) -> int:
        """Return the head revision number, or zero when empty."""
        current = self.head
        return current.revision if current is not None else 0

    def save(self, payload: Mapping[str, object]) -> StoredState:
        """Checksum and append a payload, dropping any rolled-back future."""
        if not isinstance(payload, Mapping):
            raise StorageError("Store payload must be a mapping")
        try:
            canonical_json(payload)
        except (TypeError, ValueError) as error:
            raise StorageError(f"Store payload is not serializable: {error}") from error
        if self._head + 1 < len(self._states):
            del self._states[self._head + 1 :]
        self._counter += 1
        revision = self._counter
        state = StoredState(
            revision=revision,
            checksum=compute_checksum(payload),
            payload=dict(payload),
        )
        self._states.append(state)
        if len(self._states) > self._limit:
            overflow = len(self._states) - self._limit
            del self._states[:overflow]
        self._head = len(self._states) - 1
        return state

    def load(self) -> StoredState | None:
        """Return the head revision, if any."""
        return self.head

    def revisions(self) -> tuple[int, ...]:
        """Return retained revision numbers in ascending order."""
        return tuple(state.revision for state in self._states)

    def at(self, revision: int) -> StoredState | None:
        """Return one retained revision by number."""
        for state in self._states:
            if state.revision == revision:
                return state
        return None

    def rollback(self, revision: int) -> StoredState:
        """Move the head pointer to an earlier retained revision."""
        for index, state in enumerate(self._states):
            if state.revision == revision:
                self._head = index
                return state
        raise StorageError(f"Unknown revision: {revision}")

    def delete(self) -> bool:
        """Drop every revision and return whether anything was stored."""
        had_state = bool(self._states)
        self._states.clear()
        self._head = -1
        return had_state

    def integrity_check(self) -> tuple[ValidationIssue, ...]:
        """Validate revision ordering and payload checksums."""
        report = ValidationReport()
        previous = 0
        for state in self._states:
            if state.revision <= previous:
                report.error(
                    CODE_INVALID_VALUE,
                    "Store revisions must be strictly increasing",
                    f"state.{state.revision}",
                )
            previous = state.revision
            if not state.verify():
                report.error(
                    CODE_INVALID_CHECKSUM,
                    "Stored payload checksum mismatch",
                    f"state.{state.revision}",
                )
        if self._states and not 0 <= self._head < len(self._states):
            report.error(CODE_INVALID_VALUE, "Head pointer is out of range", "head")
        return report.issues

    def is_valid(self) -> bool:
        """Return whether the integrity check passes."""
        return not self.integrity_check()

    def snapshot(self) -> dict[str, object]:
        """Return a JSON-safe snapshot of every revision and the head."""
        return {
            "head": self.head_revision,
            "states": [state.as_dict() for state in self._states],
        }

    def restore(self, payload: Mapping[str, object]) -> None:
        """Replace the store from a snapshot, verifying every checksum."""
        if not isinstance(payload, Mapping):
            raise StorageError("Store snapshot must be a mapping")
        raw_states = payload.get("states", ())
        if not isinstance(raw_states, (list, tuple)):
            raise StorageError("Store states must be a sequence")
        states: list[StoredState] = []
        previous = 0
        for entry in raw_states:
            if not isinstance(entry, Mapping):
                raise StorageError("Store state entries must be mappings")
            state = StoredState.from_dict(entry)
            if state.revision <= previous:
                raise StorageError("Store revisions must be strictly increasing")
            if not state.verify():
                raise StorageError(f"Checksum mismatch for revision {state.revision}")
            previous = state.revision
            states.append(state)
        if len(states) > self._limit:
            raise StorageError("Store snapshot exceeds the retention limit")
        head = payload.get("head", 0)
        if isinstance(head, bool) or not isinstance(head, int):
            raise StorageError("Store head must be an integer")
        head_index = -1
        for index, state in enumerate(states):
            if state.revision == head:
                head_index = index
        if states and head_index < 0:
            raise StorageError(f"Unknown head revision: {head}")
        self._states = states
        self._head = head_index
        self._counter = states[-1].revision if states else 0

    def validate_payload(self, payload: object) -> tuple[ValidationIssue, ...]:
        """Validate that an arbitrary payload can be stored."""
        report = ValidationReport()
        if not isinstance(payload, Mapping):
            return (ValidationIssue(code=CODE_INVALID_TYPE, message="Payload must be a mapping"),)
        try:
            canonical_json(payload)
        except (TypeError, ValueError) as error:
            report.error(CODE_INVALID_TYPE, f"Payload is not serializable: {error}", "payload")
        return report.issues
