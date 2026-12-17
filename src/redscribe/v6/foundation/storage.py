"""Checksummed document storage with revision history and transactions.

Every stored body is validated and checksummed with deterministic JSON. The
vault keeps an append-only revision log so snapshots can be restored and
verified without relying on filesystem timestamps.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.foundation.types import (
    ValidationIssue,
    ValueChange,
    canonical_json,
)
from redscribe.v6.foundation.validation import (
    CODE_INVALID_CHECKSUM,
    CODE_INVALID_TYPE,
    CODE_INVALID_VALUE,
    CODE_MISSING_FIELD,
    ValidationReport,
    compute_checksum,
    validate_checksum,
    validate_id_value,
    validate_payload,
    validate_payload_size,
    verify_checksum,
)

MAX_DOCUMENT_ID = 128


class IntegrityError(RuntimeError):
    """Raised when a stored document fails a checksum or sequence invariant."""


@dataclass(frozen=True, slots=True)
class Document:
    """An immutable, checksummed document body."""

    id: str
    version: int
    body: Mapping[str, Any]
    checksum: str = ""

    def __post_init__(self) -> None:
        issues = validate_id_value(self.id, "id")
        if issues:
            raise ValueError(issues[0].message)
        if not isinstance(self.version, int) or isinstance(self.version, bool) or self.version < 1:
            raise ValueError("Document version must be a positive integer")
        if not isinstance(self.body, Mapping):
            raise ValueError("Document body must be a mapping")
        if not self.body:
            raise ValueError("Document body cannot be empty")
        object.__setattr__(self, "body", dict(self.body))
        payload_report = validate_payload(self.body, path=f"{self.id}.body")
        size_report = validate_payload_size(self.body, f"{self.id}.body")
        if not payload_report.ok or not size_report.ok:
            report = payload_report.merge(size_report)
            first = report.first()
            raise ValueError(first.message if first is not None else "Invalid document")
        expected = compute_checksum(self.body)
        if self.checksum and self.checksum != expected:
            raise IntegrityError(f"Checksum mismatch for document: {self.id}")
        object.__setattr__(self, "checksum", self.checksum or expected)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Document:
        """Build a document from a decoded snapshot entry."""
        if not isinstance(raw, Mapping):
            raise ValueError("Document payload must be a mapping")
        return cls(
            id=str(raw["id"]),
            version=int(raw.get("version", 1)),
            body=dict(raw["body"]),
            checksum=str(raw.get("checksum", "")),
        )

    @property
    def keys(self) -> tuple[str, ...]:
        """Return the sorted body keys."""
        return tuple(sorted(self.body))

    def value(self, key: str, default: Any = None) -> Any:
        """Return one body value."""
        return self.body.get(key, default)

    def with_body(self, body: Mapping[str, Any]) -> Document:
        """Return a new document with a body and an incremented version."""
        return Document(id=self.id, version=self.version + 1, body=body)

    def diff(self, other: Document) -> tuple[ValueChange, ...]:
        """Return field-level differences against another document."""
        if self.id != other.id:
            raise ValueError("Cannot compare different documents")
        changes: list[ValueChange] = []
        for key in sorted(set(self.body) | set(other.body)):
            before = self.body.get(key)
            after = other.body.get(key)
            if canonical_json(before) != canonical_json(after):
                changes.append(ValueChange(field=key, before=before, after=after))
        return tuple(changes)

    def verify(self) -> bool:
        """Return whether the body still matches its checksum."""
        return verify_checksum(self.body, self.checksum)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "version": self.version,
            "body": dict(self.body),
            "checksum": self.checksum,
        }


@dataclass(frozen=True, slots=True)
class Revision:
    """One immutable entry in a document's history."""

    document_id: str
    version: int
    checksum: str
    label: str = ""
    changes: tuple[ValueChange, ...] = ()

    def __post_init__(self) -> None:
        if self.version < 1:
            raise ValueError("Revision version must be positive")
        if not self.checksum:
            raise ValueError("Revision checksum cannot be blank")
        object.__setattr__(self, "changes", tuple(self.changes))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "document_id": self.document_id,
            "version": self.version,
            "checksum": self.checksum,
            "label": self.label,
            "changes": [change.as_dict() for change in self.changes],
        }


@dataclass(slots=True)
class _Transaction:
    """Staged writes for one open vault transaction."""

    label: str
    staged: dict[str, list[Document | None]] = field(default_factory=dict)

    def keys(self) -> tuple[str, ...]:
        """Return staged document ids in stable order."""
        return tuple(sorted(self.staged))


def encode_json(value: object) -> str:
    """Encode a value with stable key ordering and no incidental whitespace."""
    return canonical_json(value)


def decode_json(text: str) -> object:
    """Decode text produced by :func:`encode_json`."""
    import json

    if not isinstance(text, str):
        raise IntegrityError("JSON input must be text")
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise IntegrityError(f"Invalid JSON payload: {error.msg}") from error


def encode_document(document: Document) -> str:
    """Encode one document as JSON text."""
    return encode_json(document.as_dict())


def decode_document(text: str) -> Document:
    """Decode one document from JSON text."""
    decoded = decode_json(text)
    if not isinstance(decoded, dict):
        raise IntegrityError("Document JSON must be an object")
    try:
        return Document.from_dict(decoded)
    except (KeyError, TypeError, ValueError) as error:
        raise IntegrityError(f"Invalid document: {error}") from error


class VaultStore:
    """An in-memory document vault with revisions and atomic transactions."""

    def __init__(self) -> None:
        self._documents: dict[str, Document] = {}
        self._history: dict[str, tuple[Revision, ...]] = {}
        self._transaction: _Transaction | None = None

    def __len__(self) -> int:
        """Return the number of stored documents."""
        return len(self._documents)

    @property
    def in_transaction(self) -> bool:
        """Return whether a transaction is open."""
        return self._transaction is not None

    def put(
        self,
        document_id: str,
        body: Mapping[str, Any],
        *,
        label: str = "",
    ) -> Document:
        """Store a document or stage it inside an open transaction."""
        previous = self._documents.get(document_id)
        if self._transaction is not None:
            entries = self._transaction.staged.setdefault(document_id, [])
            staged_previous = entries[-1] if entries else previous
            base = previous if staged_previous is None else staged_previous
            candidate = self._candidate(document_id, body, base)
            entries.append(candidate)
            return candidate
        candidate = self._candidate(document_id, body, previous)
        self._commit_one(candidate, previous, label)
        return candidate

    def _candidate(
        self,
        document_id: str,
        body: Mapping[str, Any],
        previous: Document | None,
    ) -> Document:
        """Build the document that a write would produce."""
        if previous is None:
            version = self._next_version(document_id)
            return Document(id=document_id, version=version, body=body)
        return previous.with_body(body)

    def _commit_one(
        self,
        candidate: Document,
        previous: Document | None,
        label: str,
    ) -> None:
        """Commit a document and append its revision."""
        changes = () if previous is None else previous.diff(candidate)
        self._documents[candidate.id] = candidate
        revision = Revision(
            document_id=candidate.id,
            version=candidate.version,
            checksum=candidate.checksum,
            label=label,
            changes=changes,
        )
        self._history[candidate.id] = (*self._history.get(candidate.id, ()), revision)

    def get(self, document_id: str) -> Document | None:
        """Return a stored document, if present."""
        return self._documents.get(document_id)

    def require(self, document_id: str) -> Document:
        """Return a stored document or raise."""
        document = self.get(document_id)
        if document is None:
            raise KeyError(f"Unknown document: {document_id}")
        return document

    def delete(self, document_id: str, *, label: str = "") -> bool:
        """Delete a document, or stage the deletion in a transaction."""
        if self._transaction is not None:
            if document_id not in self._documents and document_id not in self._transaction.staged:
                return False
            self._transaction.staged.setdefault(document_id, []).append(None)
            return True
        return self._commit_delete(document_id, label)

    def _commit_delete(self, document_id: str, label: str) -> bool:
        """Remove a document and append its deletion revision."""
        if document_id not in self._documents:
            return False
        del self._documents[document_id]
        revision = Revision(
            document_id=document_id,
            version=self._next_version(document_id),
            checksum="deleted",
            label=label or "delete",
        )
        self._history[document_id] = (*self._history.get(document_id, ()), revision)
        return True

    def _next_version(self, document_id: str) -> int:
        """Return the next revision version for a document."""
        history = self._history.get(document_id, ())
        return history[-1].version + 1 if history else 1

    def list(self) -> tuple[Document, ...]:
        """Return all documents in identifier order."""
        return tuple(self._documents[key] for key in sorted(self._documents))

    def ids(self) -> tuple[str, ...]:
        """Return stored document identifiers."""
        return tuple(sorted(self._documents))

    def versions(self, document_id: str) -> tuple[Revision, ...]:
        """Return the revision history of a document."""
        return self._history.get(document_id, ())

    def history(self) -> tuple[Revision, ...]:
        """Return every revision across all documents, in stable order."""
        entries = [
            revision
            for document_id in sorted(self._history)
            for revision in self._history[document_id]
        ]
        return tuple(entries)

    def begin(self, label: str = "") -> None:
        """Open a transaction, raising when one is already active."""
        if self._transaction is not None:
            raise IntegrityError("A transaction is already open")
        self._transaction = _Transaction(label=label)

    def commit(self) -> tuple[Document, ...]:
        """Apply staged writes and return the resulting documents."""
        if self._transaction is None:
            raise IntegrityError("No transaction is open")
        staged = self._transaction.staged
        for document_id in sorted(staged):
            previous = self._documents.get(document_id)
            for candidate in staged[document_id]:
                if candidate is None:
                    if previous is not None:
                        self._commit_delete(document_id, self._transaction.label)
                        previous = None
                    continue
                self._commit_one(candidate, previous, self._transaction.label)
                previous = candidate
        applied = tuple(
            self._documents[document_id]
            for document_id in sorted(staged)
            if document_id in self._documents
        )
        self._transaction = None
        return applied

    def rollback(self) -> int:
        """Discard staged writes and return how many were dropped."""
        if self._transaction is None:
            raise IntegrityError("No transaction is open")
        count = len(self._transaction.staged)
        self._transaction = None
        return count

    def staged(self) -> tuple[str, ...]:
        """Return staged document ids for the open transaction."""
        if self._transaction is None:
            return ()
        return self._transaction.keys()

    def snapshot(self) -> dict[str, object]:
        """Return a fully serializable vault snapshot."""
        documents = [document.as_dict() for document in self.list()]
        history = [revision.as_dict() for revision in self.history()]
        payload = {"documents": documents, "history": history}
        return {**payload, "checksum": canonical_json(payload)}

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Restore documents and history from a snapshot."""
        if not isinstance(payload, Mapping):
            raise IntegrityError("Snapshot must be a mapping")
        raw_documents = payload.get("documents", ())
        raw_history = payload.get("history", ())
        if not isinstance(raw_documents, Sequence) or not isinstance(raw_history, Sequence):
            raise IntegrityError("Snapshot sections must be sequences")
        documents: dict[str, Document] = {}
        for entry in raw_documents:
            document = Document.from_dict(entry)
            documents[document.id] = document
        history: dict[str, tuple[Revision, ...]] = {}
        for entry in raw_history:
            if not isinstance(entry, Mapping):
                raise IntegrityError("Revision entries must be mappings")
            changes = tuple(
                ValueChange(
                    field=str(change["field"]),
                    before=change.get("before"),
                    after=change.get("after"),
                )
                for change in entry.get("changes", ())
                if isinstance(change, Mapping)
            )
            revision = Revision(
                document_id=str(entry["document_id"]),
                version=int(entry["version"]),
                checksum=str(entry["checksum"]),
                label=str(entry.get("label", "")),
                changes=changes,
            )
            history[revision.document_id] = (*history.get(revision.document_id, ()), revision)
        self._documents = documents
        self._history = history
        self._transaction = None

    def integrity_check(self) -> tuple[ValidationIssue, ...]:
        """Validate snapshots, checksums and revision continuity."""
        report = ValidationReport()
        for document in self.list():
            report.extend(
                validate_checksum(
                    document.body,
                    document.checksum,
                    f"{document.id}.checksum",
                )
            )
            history = self._history.get(document.id, ())
            if not history:
                report.error(CODE_MISSING_FIELD, "Document has no revision", document.id)
                continue
            versions = [revision.version for revision in history]
            if versions != list(range(1, versions[-1] + 1)):
                report.error(
                    CODE_INVALID_VALUE,
                    "Revision versions are not contiguous",
                    document.id,
                )
            if history[-1].version != document.version:
                report.error(
                    CODE_INVALID_VALUE,
                    "Head revision does not match document",
                    document.id,
                )
            if history[-1].checksum != document.checksum:
                report.error(CODE_INVALID_CHECKSUM, "Head revision checksum mismatch", document.id)
        for document_id in sorted(self._history):
            if document_id not in self._documents:
                last = self._history[document_id][-1]
                if last.checksum != "deleted":
                    report.error(CODE_INVALID_VALUE, "History has no deletion marker", document_id)
        return report.issues

    def is_valid(self) -> bool:
        """Return whether the integrity check passes."""
        return not self.integrity_check()

    def clear(self) -> None:
        """Remove all documents, history and staged writes."""
        self._documents.clear()
        self._history.clear()
        self._transaction = None

    def search(self, term: str) -> tuple[Document, ...]:
        """Return documents whose identifier or body contains text."""
        needle = term.strip().casefold()
        if not needle:
            return ()
        return tuple(
            document
            for document in self.list()
            if needle in document.id.casefold()
            or needle in canonical_json(document.body).casefold()
        )


def checksum_snapshot(snapshot: Mapping[str, Any]) -> str:
    """Return the checksum stored in a vault snapshot."""
    return str(snapshot.get("checksum", ""))


def validate_document_body(body: object) -> ValidationReport:
    """Validate a candidate document body."""
    report = ValidationReport()
    if not isinstance(body, Mapping):
        return report.error(CODE_INVALID_TYPE, "Document body must be a mapping", "body")
    if not body:
        return report.error(CODE_INVALID_VALUE, "Document body cannot be empty", "body")
    report.merge(validate_payload(body, path="body"))
    report.merge(validate_payload_size(body, "body"))
    return report


def revisions_between(
    revisions: Iterable[Revision],
    start: int,
    end: int,
) -> tuple[Revision, ...]:
    """Return revisions with versions in an inclusive range."""
    return tuple(revision for revision in revisions if start <= revision.version <= end)


def render_checksum(value: object) -> str:
    """Render the checksum used by documents and snapshots."""
    return compute_checksum(value)


def document_refs(documents: Iterable[Document]) -> tuple[str, ...]:
    """Return sorted document identifiers with their versions."""
    return tuple(
        f"{document.id}@{document.version}"
        for document in sorted(documents, key=lambda item: item.id)
    )


def merge_bodies(*bodies: Mapping[str, Any]) -> dict[str, Any]:
    """Merge document bodies from left to right."""
    merged: dict[str, Any] = {}
    for body in bodies:
        merged.update(body)
    return dict(merged)
