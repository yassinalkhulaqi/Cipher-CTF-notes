"""Monotonic document journal for the v6 search index.

The store is the authority on document identity, per-document revisions and
the global operation sequence. Every mutation bumps a single counter, so the
sequence is a deterministic stand-in for time: two stores fed the same
operations in the same order produce identical snapshots and checksums.

The store also owns snapshot restore. A snapshot is validated structurally
before any state is replaced, and integrity failures (duplicate ids,
non-monotonic sequences, checksum mismatches) raise
:class:`SearchIntegrityError` instead of silently corrupting the journal.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from redscribe.v6.search.types import (
    DocumentInput,
    IndexSnapshot,
    SearchDocument,
    snapshot_checksum,
)
from redscribe.v6.search.validation import (
    SearchValidationError,
    document_issues,
    parse_snapshot,
)


class SearchStoreError(RuntimeError):
    """Base class for store-level failures."""


class SearchIntegrityError(SearchStoreError):
    """Raised when journal invariants are violated."""


class SearchStore:
    """An ordered, revisioned collection of search documents."""

    def __init__(self, documents: Iterable[SearchDocument] = ()) -> None:
        self._documents: dict[str, SearchDocument] = {}
        self._sequence = 0
        collected: list[SearchDocument] = []
        for document in documents:
            if not isinstance(document, SearchDocument):
                raise SearchIntegrityError("Journal only accepts SearchDocument values")
            collected.append(document)
        for document in sorted(collected, key=lambda item: item.sequence):
            self._adopt(document)

    def _adopt(self, document: SearchDocument) -> None:
        """Insert a restored document while checking journal invariants."""
        if not isinstance(document, SearchDocument):
            raise SearchIntegrityError("Journal only accepts SearchDocument values")
        if document.id in self._documents:
            raise SearchIntegrityError(f"Duplicate document id: {document.id}")
        if document.sequence <= self._sequence:
            raise SearchIntegrityError(f"Document sequence must be monotonic: {document.id}")
        self._documents[document.id] = document
        self._sequence = document.sequence

    @property
    def revision(self) -> int:
        """Return the global operation sequence."""
        return self._sequence

    @property
    def document_count(self) -> int:
        """Return the number of stored documents."""
        return len(self._documents)

    def ids(self) -> tuple[str, ...]:
        """Return document ids in sorted order."""
        return tuple(sorted(self._documents))

    def get(self, doc_id: str) -> SearchDocument | None:
        """Return one document or ``None``."""
        return self._documents.get(doc_id)

    def require(self, doc_id: str) -> SearchDocument:
        """Return one document or raise ``KeyError``."""
        document = self._documents.get(doc_id)
        if document is None:
            raise KeyError(doc_id)
        return document

    def documents(self) -> tuple[SearchDocument, ...]:
        """Return every document sorted by id."""
        return tuple(self._documents[doc_id] for doc_id in self.ids())

    def by_sequence(self) -> tuple[SearchDocument, ...]:
        """Return every document in operation order."""
        return tuple(sorted(self._documents.values(), key=lambda document: document.sequence))

    def put(self, payload: DocumentInput | Mapping[str, object]) -> SearchDocument:
        """Insert or update a document, assigning the next revision and sequence."""
        if isinstance(payload, DocumentInput):
            document_input = payload
        elif isinstance(payload, Mapping):
            issues = document_issues(payload)
            if issues:
                raise SearchValidationError(issues)
            document_input = DocumentInput.from_dict(dict(payload))
        else:
            raise SearchStoreError("Document payload must be a mapping or DocumentInput")
        existing = self._documents.get(document_input.id)
        revision = 1 if existing is None else existing.revision + 1
        self._sequence += 1
        document = SearchDocument(
            id=document_input.id,
            title=document_input.title,
            body=document_input.body,
            tags=document_input.tags,
            fields=document_input.fields,
            revision=revision,
            sequence=self._sequence,
        )
        self._documents[document.id] = document
        return document

    def delete(self, doc_id: str) -> bool:
        """Delete a document, bumping the sequence when something was removed."""
        if doc_id not in self._documents:
            return False
        del self._documents[doc_id]
        self._sequence += 1
        return True

    def clear(self) -> int:
        """Delete every document and return how many were removed."""
        removed = len(self._documents)
        if removed:
            self._documents.clear()
            self._sequence += 1
        return removed

    def checksum(self) -> str:
        """Return the deterministic checksum of the stored documents."""
        return snapshot_checksum(self._documents.values())

    def snapshot(self) -> IndexSnapshot:
        """Return an immutable snapshot of the journal."""
        return IndexSnapshot(
            revision=self._sequence,
            documents=self.documents(),
            checksum=self.checksum(),
        )

    def restore(self, raw: IndexSnapshot | Mapping[str, object]) -> tuple[SearchDocument, ...]:
        """Replace the journal from a snapshot and return the restored documents."""
        if isinstance(raw, IndexSnapshot):
            snapshot = raw
        elif isinstance(raw, Mapping):
            snapshot = parse_snapshot(raw)
        else:
            raise SearchStoreError("Snapshot payload must be a mapping or IndexSnapshot")
        expected = snapshot_checksum(snapshot.documents)
        if snapshot.checksum != expected:
            raise SearchIntegrityError("Snapshot checksum does not match its documents")
        restored: dict[str, SearchDocument] = {}
        sequence = 0
        for document in sorted(snapshot.documents, key=lambda item: item.sequence):
            if document.id in restored:
                raise SearchIntegrityError(f"Duplicate document id: {document.id}")
            if document.sequence <= sequence:
                raise SearchIntegrityError(f"Document sequence must be monotonic: {document.id}")
            restored[document.id] = document
            sequence = document.sequence
        if snapshot.revision < sequence:
            raise SearchIntegrityError("Snapshot revision precedes a document sequence")
        self._documents = restored
        self._sequence = snapshot.revision
        return self.documents()

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe snapshot payload."""
        return self.snapshot().as_dict()
