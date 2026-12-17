"""Checksummed persistence for accessibility settings, catalogs and shortcuts.

The store keeps canonical-JSON documents with an append-only revision log. It
is intentionally small: RedScribe is local-first, and the v6 accessibility
layer only needs a handful of named documents (``settings``, ``catalogs``,
``keyboard``). Every write is checksummed with SHA-256 over canonical JSON, so
snapshots can be verified without trusting file timestamps.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from redscribe.v6.foundation.types import ValidationIssue, ValueChange, canonical_json
from redscribe.v6.foundation.validation import (
    CODE_INVALID_CHECKSUM,
    CODE_INVALID_TYPE,
    CODE_INVALID_VALUE,
    CODE_MISSING_FIELD,
    ValidationReport,
    compute_checksum,
    verify_checksum,
)

MAX_DOCUMENTS = 64
MAX_BODY_BYTES = 262_144
DOCUMENT_NAME_PATTERN = r"^[a-z][a-z0-9._-]{0,63}$"


class StorageError(RuntimeError):
    """Raised for invalid store operations or corrupted snapshots."""


@dataclass(frozen=True, slots=True)
class StoredDocument:
    """One immutable, checksummed document body."""

    name: str
    version: int
    body: Mapping[str, object]
    checksum: str = ""
    label: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not re.match(DOCUMENT_NAME_PATTERN, self.name):
            raise ValueError(f"Invalid document name: {self.name}")
        if not isinstance(self.version, int) or isinstance(self.version, bool) or self.version < 1:
            raise ValueError("Document version must be a positive integer")
        if not isinstance(self.body, Mapping):
            raise ValueError("Document body must be a mapping")
        if not self.body:
            raise ValueError("Document body cannot be empty")
        copied = dict(self.body)
        try:
            encoded = canonical_json(copied)
        except (TypeError, ValueError) as error:
            raise ValueError(f"Document body is not serializable: {error}") from error
        if len(encoded.encode("utf-8")) > MAX_BODY_BYTES:
            raise ValueError(f"Document body exceeds {MAX_BODY_BYTES} bytes")
        object.__setattr__(self, "body", copied)
        expected = compute_checksum(copied)
        if self.checksum and self.checksum != expected:
            raise StorageError(f"Checksum mismatch for document: {self.name}")
        object.__setattr__(self, "checksum", self.checksum or expected)
        if not isinstance(self.label, str):
            raise ValueError("Document label must be a string")

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> StoredDocument:
        """Build a document from a decoded snapshot entry."""
        if not isinstance(raw, Mapping):
            raise StorageError("Document entry must be a mapping")
        if "name" not in raw or "body" not in raw:
            raise StorageError("Document entry requires name and body")
        body = raw["body"]
        if not isinstance(body, Mapping):
            raise StorageError("Document body must be a mapping")
        try:
            return cls(
                name=str(raw["name"]),
                version=int(str(raw.get("version", 1))),
                body=dict(body),
                checksum=str(raw.get("checksum", "")),
                label=str(raw.get("label", "")),
            )
        except (TypeError, ValueError) as error:
            raise StorageError(f"Invalid document entry: {error}") from error

    def keys(self) -> tuple[str, ...]:
        """Return the sorted body keys."""
        return tuple(sorted(self.body))

    def value(self, key: str, default: object = None) -> object:
        """Return one body value."""
        return self.body.get(key, default)

    def with_body(self, body: Mapping[str, object], label: str = "") -> StoredDocument:
        """Return a new document version with a replaced body."""
        return StoredDocument(
            name=self.name,
            version=self.version + 1,
            body=body,
            label=label or self.label,
        )

    def diff(self, other: StoredDocument) -> tuple[ValueChange, ...]:
        """Return field-level differences against another version."""
        if self.name != other.name:
            raise ValueError("Cannot compare documents with different names")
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
            "name": self.name,
            "version": self.version,
            "body": dict(self.body),
            "checksum": self.checksum,
            "label": self.label,
        }


@dataclass(frozen=True, slots=True)
class StoredRevision:
    """One append-only revision entry in the document history."""

    name: str
    version: int
    checksum: str
    label: str = ""
    keys: tuple[str, ...] = ()
    deleted: bool = False

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("Revision name cannot be blank")
        if self.version < 1:
            raise ValueError("Revision version must be positive")
        if not self.checksum:
            raise ValueError("Revision checksum cannot be blank")
        object.__setattr__(self, "keys", tuple(self.keys))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "version": self.version,
            "checksum": self.checksum,
            "label": self.label,
            "keys": list(self.keys),
            "deleted": self.deleted,
        }


@dataclass(slots=True)
class A11yStore:
    """An in-memory document store with revision history and integrity checks."""

    _documents: dict[str, StoredDocument] = field(default_factory=dict)
    _history: dict[str, tuple[StoredRevision, ...]] = field(default_factory=dict)

    def __len__(self) -> int:
        """Return the number of live documents."""
        return len(self._documents)

    def put(
        self,
        name: str,
        body: Mapping[str, object],
        *,
        label: str = "",
    ) -> StoredDocument:
        """Store a new document version and append its revision."""
        previous = self._documents.get(name)
        if previous is None:
            if len(self._documents) >= MAX_DOCUMENTS:
                raise StorageError(f"Store supports at most {MAX_DOCUMENTS} documents")
            version = self._next_version(name)
        else:
            version = previous.version + 1
        document = StoredDocument(name=name, version=version, body=body, label=label)
        self._documents[name] = document
        revision = StoredRevision(
            name=name,
            version=document.version,
            checksum=document.checksum,
            label=label,
            keys=document.keys(),
        )
        self._history[name] = (*self._history.get(name, ()), revision)
        return document

    def get(self, name: str) -> StoredDocument | None:
        """Return a stored document, if present."""
        return self._documents.get(name)

    def require(self, name: str) -> StoredDocument:
        """Return a stored document or raise."""
        document = self.get(name)
        if document is None:
            raise KeyError(f"Unknown document: {name}")
        return document

    def delete(self, name: str, *, label: str = "") -> bool:
        """Delete a document and append a deletion revision."""
        if name not in self._documents:
            return False
        del self._documents[name]
        revision = StoredRevision(
            name=name,
            version=self._next_version(name),
            checksum="deleted",
            label=label or "delete",
            deleted=True,
        )
        self._history[name] = (*self._history.get(name, ()), revision)
        return True

    def names(self) -> tuple[str, ...]:
        """Return live document names in sorted order."""
        return tuple(sorted(self._documents))

    def list(self) -> tuple[StoredDocument, ...]:
        """Return live documents sorted by name."""
        return tuple(self._documents[name] for name in self.names())

    def history(self, name: str | None = None) -> tuple[StoredRevision, ...]:
        """Return revisions for one document, or all revisions in name order."""
        if name is None:
            return tuple(
                revision
                for document_name in sorted(self._history)
                for revision in self._history[document_name]
            )
        return self._history.get(name, ())

    def _next_version(self, name: str) -> int:
        """Return the next version for a document name."""
        entries = self._history.get(name, ())
        return entries[-1].version + 1 if entries else 1

    def snapshot(self) -> dict[str, object]:
        """Return a fully serializable store snapshot."""
        documents = [document.as_dict() for document in self.list()]
        history = [revision.as_dict() for revision in self.history()]
        payload: dict[str, object] = {"documents": documents, "history": history}
        return {**payload, "checksum": compute_checksum(payload)}

    def restore(self, payload: Mapping[str, object]) -> None:
        """Replace the store contents from a snapshot."""
        if not isinstance(payload, Mapping):
            raise StorageError("Store snapshot must be a mapping")
        raw_documents = payload.get("documents", ())
        raw_history = payload.get("history", ())
        if isinstance(raw_documents, (str, bytes)) or not isinstance(raw_documents, Sequence):
            raise StorageError("Snapshot documents must be a sequence")
        if isinstance(raw_history, (str, bytes)) or not isinstance(raw_history, Sequence):
            raise StorageError("Snapshot history must be a sequence")
        documents: dict[str, StoredDocument] = {}
        for entry in raw_documents:
            if not isinstance(entry, Mapping):
                raise StorageError("Document entries must be mappings")
            document = StoredDocument.from_dict(entry)
            documents[document.name] = document
        history: dict[str, tuple[StoredRevision, ...]] = {}
        for entry in raw_history:
            if not isinstance(entry, Mapping):
                raise StorageError("Revision entries must be mappings")
            try:
                revision = StoredRevision(
                    name=str(entry["name"]),
                    version=int(str(entry["version"])),
                    checksum=str(entry["checksum"]),
                    label=str(entry.get("label", "")),
                    keys=tuple(str(key) for key in _sequence(entry.get("keys", ()))),
                    deleted=bool(entry.get("deleted", False)),
                )
            except (KeyError, TypeError, ValueError) as error:
                raise StorageError(f"Invalid revision entry: {error}") from error
            history[revision.name] = (*history.get(revision.name, ()), revision)
        self._documents = documents
        self._history = history

    def integrity_check(self) -> tuple[ValidationIssue, ...]:
        """Validate document checksums and revision continuity."""
        report = ValidationReport()
        for document in self.list():
            if not document.verify():
                report.error(
                    CODE_INVALID_CHECKSUM,
                    "Document checksum does not match its body",
                    document.name,
                )
            revisions = self._history.get(document.name, ())
            if not revisions:
                report.error(CODE_MISSING_FIELD, "Document has no revision", document.name)
                continue
            versions = [revision.version for revision in revisions]
            if versions != list(range(1, versions[-1] + 1)):
                report.error(
                    CODE_INVALID_VALUE,
                    "Revision versions are not contiguous",
                    document.name,
                )
            if revisions[-1].version != document.version:
                report.error(
                    CODE_INVALID_VALUE,
                    "Head revision does not match document version",
                    document.name,
                )
            if revisions[-1].checksum != document.checksum:
                report.error(
                    CODE_INVALID_CHECKSUM,
                    "Head revision checksum mismatch",
                    document.name,
                )
        for name in sorted(self._history):
            if name in self._documents:
                continue
            last = self._history[name][-1]
            if not last.deleted:
                report.error(
                    CODE_INVALID_VALUE,
                    "History has no deletion marker",
                    name,
                )
        return report.issues

    def is_valid(self) -> bool:
        """Return whether the integrity check passes."""
        return not self.integrity_check()

    def clear(self) -> None:
        """Remove all documents and history."""
        self._documents.clear()
        self._history.clear()

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe description of the store."""
        return {
            "documents": [document.as_dict() for document in self.list()],
            "history": [revision.as_dict() for revision in self.history()],
            "valid": self.is_valid(),
        }


def _sequence(value: object) -> Iterable[object]:
    """Return a value as an iterable sequence, rejecting text."""
    if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
        return ()
    return value


def checksum_of(value: object) -> str:
    """Return the checksum of any canonicalizable value."""
    return compute_checksum(value)


def encode_document(document: StoredDocument) -> str:
    """Encode a stored document as canonical JSON text."""
    return canonical_json(document.as_dict())


def decode_document(text: str) -> StoredDocument:
    """Decode a stored document from JSON text."""
    import json

    if not isinstance(text, str):
        raise StorageError("Document input must be text")
    try:
        decoded = json.loads(text)
    except json.JSONDecodeError as error:
        raise StorageError(f"Invalid document JSON: {error.msg}") from error
    if not isinstance(decoded, dict):
        raise StorageError("Document JSON must be an object")
    return StoredDocument.from_dict(decoded)


def validate_store_payload(raw: object, path: str = "store") -> ValidationReport:
    """Validate a decoded store snapshot without mutating anything."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Store snapshot must be a mapping", path)
    documents = raw.get("documents", ())
    history = raw.get("history", ())
    for name, value in (("documents", documents), ("history", history)):
        if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
            report.error(CODE_INVALID_TYPE, f"{name} must be a sequence", f"{path}.{name}")
    if report.ok:
        try:
            A11yStore().restore(raw)
        except StorageError as error:
            report.error(CODE_INVALID_VALUE, str(error), path)
    return report
