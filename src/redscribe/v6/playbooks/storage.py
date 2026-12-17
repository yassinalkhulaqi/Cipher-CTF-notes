"""In-memory, checksummed storage for playbooks, runs and schedules.

The store is the persistence boundary of the orchestrator: documents keep an
append-only revision history, runs are numbered by a monotonic sequence and
schedules are keyed by identifier. Snapshots are canonical JSON with an
embedded checksum, so an export can be verified before it is restored.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue, canonical_json
from redscribe.v6.playbooks.executor import format_run_id
from redscribe.v6.playbooks.types import (
    PLAYBOOK_SCHEMA_VERSION,
    ExecutionTrace,
    Playbook,
    RunRecord,
    RunStatus,
    Schedule,
)


class PlaybookIntegrityError(RuntimeError):
    """Raised when stored state fails a checksum or sequence invariant."""


@dataclass(frozen=True, slots=True)
class PlaybookRevision:
    """One immutable entry in a playbook's revision history."""

    sequence: int
    playbook_id: str
    checksum: str
    version: int = 1
    label: str = ""
    changes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if (
            not isinstance(self.sequence, int)
            or isinstance(self.sequence, bool)
            or self.sequence < 1
        ):
            raise ValueError("Revision sequence must be a positive integer")
        if not isinstance(self.playbook_id, str) or not self.playbook_id:
            raise ValueError("Revision playbook id cannot be blank")
        if not isinstance(self.checksum, str) or not self.checksum:
            raise ValueError("Revision checksum cannot be blank")
        if not isinstance(self.version, int) or isinstance(self.version, bool) or self.version < 1:
            raise ValueError("Revision version must be a positive integer")
        object.__setattr__(self, "changes", tuple(self.changes))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "playbook_id": self.playbook_id,
            "checksum": self.checksum,
            "version": self.version,
            "label": self.label,
            "changes": list(self.changes),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> PlaybookRevision:
        """Build a revision from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Revision payload must be a mapping")
        changes = raw.get("changes", ())
        if not isinstance(changes, Sequence) or isinstance(changes, (str, bytes)):
            raise ValueError("Revision changes must be a sequence")
        return cls(
            sequence=int(raw.get("sequence", 1)),
            playbook_id=str(raw.get("playbook_id", "")),
            checksum=str(raw.get("checksum", "")),
            version=int(raw.get("version", 1)),
            label=str(raw.get("label", "")),
            changes=tuple(str(change) for change in changes),
        )


def changed_fields(previous: Playbook | None, current: Playbook) -> tuple[str, ...]:
    """Return the sorted top-level fields that differ between two documents."""
    if previous is None:
        return tuple(sorted(current.as_dict()))
    before = previous.as_dict()
    after = current.as_dict()
    return tuple(
        sorted(
            key
            for key in after
            if canonical_json(before.get(key)) != canonical_json(after.get(key))
        )
    )


class PlaybookStore:
    """A deterministic store for playbooks, their history, runs and schedules."""

    def __init__(self) -> None:
        self._documents: dict[str, Playbook] = {}
        self._history: dict[str, tuple[PlaybookRevision, ...]] = {}
        self._runs: list[RunRecord] = []
        self._schedules: dict[str, Schedule] = {}
        self._revision_sequence = 0
        self._run_sequence = 0

    def __len__(self) -> int:
        """Return the number of stored playbooks."""
        return len(self._documents)

    def __contains__(self, playbook_id: object) -> bool:
        """Return whether a playbook id is stored."""
        return playbook_id in self._documents

    def put(self, playbook: Playbook, *, label: str = "") -> PlaybookRevision:
        """Store a playbook and append a revision."""
        if not isinstance(playbook, Playbook):
            raise ValueError("Store accepts Playbook documents only")
        previous = self._documents.get(playbook.id)
        self._revision_sequence += 1
        history = self._history.get(playbook.id, ())
        revision = PlaybookRevision(
            sequence=self._revision_sequence,
            playbook_id=playbook.id,
            checksum=playbook.checksum(),
            version=len(history) + 1,
            label=label,
            changes=changed_fields(previous, playbook),
        )
        self._documents[playbook.id] = playbook
        self._history[playbook.id] = (*history, revision)
        return revision

    def get(self, playbook_id: str) -> Playbook | None:
        """Return a stored playbook, if present."""
        return self._documents.get(playbook_id)

    def require(self, playbook_id: str) -> Playbook:
        """Return a stored playbook or raise."""
        document = self.get(playbook_id)
        if document is None:
            raise KeyError(f"Unknown playbook: {playbook_id}")
        return document

    def delete(self, playbook_id: str, *, label: str = "") -> bool:
        """Delete a playbook and record a deletion revision."""
        if playbook_id not in self._documents:
            return False
        del self._documents[playbook_id]
        self._revision_sequence += 1
        history = self._history.get(playbook_id, ())
        revision = PlaybookRevision(
            sequence=self._revision_sequence,
            playbook_id=playbook_id,
            checksum="deleted",
            version=len(history) + 1,
            label=label or "delete",
            changes=("deleted",),
        )
        self._history[playbook_id] = (*history, revision)
        return True

    def list(self) -> tuple[Playbook, ...]:
        """Return all playbooks in identifier order."""
        return tuple(self._documents[key] for key in sorted(self._documents))

    def ids(self) -> tuple[str, ...]:
        """Return stored playbook identifiers in sorted order."""
        return tuple(sorted(self._documents))

    def versions(self, playbook_id: str) -> tuple[PlaybookRevision, ...]:
        """Return the revision history of one playbook."""
        return self._history.get(playbook_id, ())

    def history(self) -> tuple[PlaybookRevision, ...]:
        """Return every revision across documents, ordered by sequence."""
        entries = [revision for revisions in self._history.values() for revision in revisions]
        return tuple(sorted(entries, key=lambda revision: revision.sequence))

    def search(self, term: str) -> tuple[Playbook, ...]:
        """Return playbooks whose id, title, tags or canonical body contain a term."""
        needle = term.strip().casefold()
        if not needle:
            return ()
        return tuple(
            document
            for document in self.list()
            if needle in document.id.casefold()
            or needle in document.title.casefold()
            or any(needle in tag for tag in document.tags)
            or needle in canonical_json(document.as_dict()).casefold()
        )

    def next_run_id(self) -> str:
        """Return the identifier the next recorded run will receive."""
        return format_run_id(self._run_sequence + 1)

    @property
    def run_sequence(self) -> int:
        """Return the last assigned run sequence."""
        return self._run_sequence

    def record_run(
        self,
        trace: ExecutionTrace,
        *,
        variables: Mapping[str, Any] | None = None,
    ) -> RunRecord:
        """Append a run record, enforcing monotonic identifiers."""
        if not isinstance(trace, ExecutionTrace):
            raise ValueError("record_run requires an ExecutionTrace")
        expected = self.next_run_id()
        if trace.run_id != expected:
            raise PlaybookIntegrityError(
                f"Run id {trace.run_id} does not match the next monotonic id {expected}"
            )
        if trace.status is RunStatus.RUNNING:
            raise PlaybookIntegrityError("Cannot record a run that is still running")
        self._run_sequence += 1
        record = RunRecord(
            sequence=self._run_sequence,
            run_id=trace.run_id,
            playbook_id=trace.playbook_id,
            status=trace.status,
            variables={} if variables is None else dict(variables),
            trace=trace,
        )
        self._runs.append(record)
        return record

    def runs(self, playbook_id: str | None = None) -> tuple[RunRecord, ...]:
        """Return recorded runs in sequence order, optionally filtered."""
        if playbook_id is None:
            return tuple(self._runs)
        return tuple(record for record in self._runs if record.playbook_id == playbook_id)

    def run(self, run_id: str) -> RunRecord | None:
        """Return one run record by identifier."""
        return next((record for record in self._runs if record.run_id == run_id), None)

    def last_run(self, playbook_id: str | None = None) -> RunRecord | None:
        """Return the most recent run, optionally for one playbook."""
        records = self.runs(playbook_id)
        return records[-1] if records else None

    @property
    def run_count(self) -> int:
        """Return the number of recorded runs."""
        return len(self._runs)

    def put_schedule(self, schedule: Schedule) -> Schedule:
        """Store or replace a schedule, requiring its playbook to exist."""
        if not isinstance(schedule, Schedule):
            raise ValueError("Store accepts Schedule values only")
        if schedule.playbook_id not in self._documents:
            raise KeyError(f"Unknown playbook for schedule: {schedule.playbook_id}")
        self._schedules[schedule.id] = schedule
        return schedule

    def schedule(self, schedule_id: str) -> Schedule | None:
        """Return one schedule by identifier."""
        return self._schedules.get(schedule_id)

    def schedules(self, playbook_id: str | None = None) -> tuple[Schedule, ...]:
        """Return schedules in identifier order, optionally filtered."""
        entries = tuple(self._schedules[key] for key in sorted(self._schedules))
        if playbook_id is None:
            return entries
        return tuple(entry for entry in entries if entry.playbook_id == playbook_id)

    def due_schedules(self, tick: int) -> tuple[Schedule, ...]:
        """Return enabled schedules due at a tick, in identifier order."""
        return tuple(entry for entry in self.schedules() if entry.due(tick))

    def delete_schedule(self, schedule_id: str) -> bool:
        """Delete a schedule."""
        return self._schedules.pop(schedule_id, None) is not None

    def advance_schedules(self, tick: int) -> tuple[Schedule, ...]:
        """Advance every due schedule past a tick and return the new values."""
        advanced: list[Schedule] = []
        for entry in self.due_schedules(tick):
            updated = entry.skip_to(tick)
            self._schedules[entry.id] = updated
            advanced.append(updated)
        return tuple(advanced)

    def snapshot(self) -> dict[str, object]:
        """Return a fully serializable store snapshot."""
        payload: dict[str, object] = {
            "schema": PLAYBOOK_SCHEMA_VERSION,
            "documents": [document.as_dict() for document in self.list()],
            "history": [revision.as_dict() for revision in self.history()],
            "runs": [record.as_dict() for record in self.runs()],
            "schedules": [entry.as_dict() for entry in self.schedules()],
            "revision_sequence": self._revision_sequence,
            "run_sequence": self._run_sequence,
        }
        return {**payload, "checksum": canonical_json(payload)}

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Restore the store from a snapshot, verifying its checksum."""
        if not isinstance(payload, Mapping):
            raise PlaybookIntegrityError("Snapshot must be a mapping")
        stored = payload.get("checksum")
        body = {key: value for key, value in payload.items() if key != "checksum"}
        if stored is not None and stored != canonical_json(body):
            raise PlaybookIntegrityError("Snapshot checksum mismatch")
        documents = payload.get("documents", ())
        history = payload.get("history", ())
        runs = payload.get("runs", ())
        schedules = payload.get("schedules", ())
        for name, value in (
            ("documents", documents),
            ("history", history),
            ("runs", runs),
            ("schedules", schedules),
        ):
            if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
                raise PlaybookIntegrityError(f"Snapshot {name} must be a sequence")
        restored_documents: dict[str, Playbook] = {}
        for entry in documents:
            document = Playbook.from_dict(entry)
            restored_documents[document.id] = document
        restored_history: dict[str, tuple[PlaybookRevision, ...]] = {}
        for entry in history:
            revision = PlaybookRevision.from_dict(entry)
            restored_history[revision.playbook_id] = (
                *restored_history.get(revision.playbook_id, ()),
                revision,
            )
        restored_runs = tuple(RunRecord.from_dict(entry) for entry in runs)
        restored_schedules = {
            entry.id: entry for entry in (Schedule.from_dict(raw) for raw in schedules)
        }
        self._documents = restored_documents
        self._history = restored_history
        self._runs = list(restored_runs)
        self._schedules = restored_schedules
        self._revision_sequence = int(payload.get("revision_sequence", 0))
        self._run_sequence = int(payload.get("run_sequence", 0))

    def integrity_check(self) -> tuple[ValidationIssue, ...]:
        """Validate checksums, revision continuity and run sequences."""
        issues: list[ValidationIssue] = []
        for document in self.list():
            history = self._history.get(document.id, ())
            if not history:
                issues.append(
                    ValidationIssue(
                        code="missing_revision",
                        message="Playbook has no revision",
                        path=document.id,
                    )
                )
                continue
            versions = [revision.version for revision in history]
            if versions != list(range(1, len(versions) + 1)):
                issues.append(
                    ValidationIssue(
                        code="invalid_value",
                        message="Revision versions are not contiguous",
                        path=document.id,
                    )
                )
            if history[-1].checksum != document.checksum():
                issues.append(
                    ValidationIssue(
                        code="invalid_checksum",
                        message="Head revision checksum does not match the document",
                        path=document.id,
                    )
                )
        for playbook_id in sorted(self._history):
            if playbook_id in self._documents:
                continue
            if self._history[playbook_id][-1].checksum != "deleted":
                issues.append(
                    ValidationIssue(
                        code="invalid_value",
                        message="History has no deletion marker",
                        path=playbook_id,
                    )
                )
        sequences = [revision.sequence for revision in self.history()]
        if sequences != sorted(set(sequences)):
            issues.append(
                ValidationIssue(
                    code="invalid_value",
                    message="Revision sequences must be unique and increasing",
                    path="history",
                )
            )
        for position, record in enumerate(self._runs, start=1):
            if record.sequence != position:
                issues.append(
                    ValidationIssue(
                        code="invalid_value",
                        message="Run sequences must be contiguous",
                        path=f"runs[{position - 1}]",
                    )
                )
            if record.run_id != format_run_id(position):
                issues.append(
                    ValidationIssue(
                        code="invalid_value",
                        message="Run id does not match its sequence",
                        path=f"runs[{position - 1}]",
                    )
                )
        for entry in self.schedules():
            if entry.playbook_id not in self._documents:
                issues.append(
                    ValidationIssue(
                        code="unknown_reference",
                        message=f"Schedule references unknown playbook: {entry.playbook_id}",
                        path=f"schedules.{entry.id}",
                    )
                )
        return tuple(issues)

    def is_valid(self) -> bool:
        """Return whether the integrity check passes."""
        return not self.integrity_check()

    def counters(self) -> dict[str, int]:
        """Return a deterministic set of store counters."""
        return {
            "playbooks": len(self._documents),
            "revisions": len(self.history()),
            "runs": len(self._runs),
            "schedules": len(self._schedules),
            "revision_sequence": self._revision_sequence,
            "run_sequence": self._run_sequence,
        }

    def clear(self) -> None:
        """Drop every stored document, run and schedule."""
        self._documents.clear()
        self._history.clear()
        self._runs.clear()
        self._schedules.clear()
        self._revision_sequence = 0
        self._run_sequence = 0


def encode_playbook(playbook: Playbook) -> str:
    """Encode one playbook as canonical JSON text."""
    return canonical_json(playbook.as_dict())


def decode_playbook(text: str) -> Playbook:
    """Decode one playbook from canonical JSON text."""
    import json

    if not isinstance(text, str):
        raise PlaybookIntegrityError("Playbook JSON must be text")
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as error:
        raise PlaybookIntegrityError(f"Invalid playbook JSON: {error.msg}") from error
    if not isinstance(raw, Mapping):
        raise PlaybookIntegrityError("Playbook JSON must be an object")
    try:
        return Playbook.from_dict(raw)
    except (KeyError, TypeError, ValueError) as error:
        raise PlaybookIntegrityError(f"Invalid playbook: {error}") from error


def encode_snapshot(snapshot: Mapping[str, Any]) -> str:
    """Encode a store snapshot as canonical JSON text."""
    return canonical_json(snapshot)


def decode_snapshot(text: str) -> Mapping[str, Any]:
    """Decode a store snapshot from canonical JSON text."""
    import json

    if not isinstance(text, str):
        raise PlaybookIntegrityError("Snapshot JSON must be text")
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as error:
        raise PlaybookIntegrityError(f"Invalid snapshot JSON: {error.msg}") from error
    if not isinstance(raw, Mapping):
        raise PlaybookIntegrityError("Snapshot JSON must be an object")
    return raw


def document_checksum(playbook: Playbook) -> str:
    """Return the checksum stored for a playbook revision."""
    return playbook.checksum()


def revision_labels(store: PlaybookStore, playbook_id: str) -> tuple[str, ...]:
    """Return the revision labels of one playbook in order."""
    return tuple(revision.label for revision in store.versions(playbook_id))


def run_status_counts(records: Sequence[RunRecord]) -> dict[str, int]:
    """Count runs by status, including zero entries."""
    counts = {member.value: 0 for member in RunStatus}
    for record in records:
        counts[record.status.value] += 1
    return counts
