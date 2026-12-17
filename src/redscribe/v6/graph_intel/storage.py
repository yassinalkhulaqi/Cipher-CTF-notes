"""Deterministic storage, revision history and codecs for graph documents.

Documents are kept in memory keyed by identifier with an append-only revision
log. Every revision is checksummed with canonical JSON, snapshots are portable
text, and decoding rejects malformed payloads with ``GraphIntegrityError``
instead of leaking ``json`` exceptions.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from redscribe.v6.graph_intel.types import (
    GRAPH_SCHEMA_VERSION,
    GraphDocument,
    canonical_graph_json,
    digest_text,
)

MAX_REVISIONS = 200


class GraphIntegrityError(RuntimeError):
    """Raised when stored or decoded graph data fails an integrity invariant."""


@dataclass(frozen=True, slots=True)
class GraphRevision:
    """One immutable entry in a graph's revision history."""

    sequence: int
    graph_id: str
    revision: int
    checksum: str
    label: str = ""

    def __post_init__(self) -> None:
        if self.sequence < 1:
            raise ValueError("Revision sequence must be positive")
        if self.revision < 1:
            raise ValueError("Revision number must be positive")
        if not self.checksum:
            raise ValueError("Revision checksum cannot be blank")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "graph_id": self.graph_id,
            "revision": self.revision,
            "checksum": self.checksum,
            "label": self.label,
        }


@dataclass(frozen=True, slots=True)
class GraphSnapshot:
    """A portable set of graph documents with a combined checksum."""

    documents: tuple[GraphDocument, ...] = ()
    checksum: str = ""
    schema: str = GRAPH_SCHEMA_VERSION

    def __post_init__(self) -> None:
        documents = tuple(self.documents)
        for document in documents:
            if not isinstance(document, GraphDocument):
                raise ValueError("Snapshot documents must be GraphDocument values")
        if len({document.id for document in documents}) != len(documents):
            raise ValueError("Snapshot documents must have unique ids")
        ordered = tuple(sorted(documents, key=lambda document: document.id))
        object.__setattr__(self, "documents", ordered)
        expected = digest_text(canonical_graph_json([item.as_dict() for item in ordered]))
        if self.checksum and self.checksum != expected:
            raise GraphIntegrityError("Snapshot checksum mismatch")
        object.__setattr__(self, "checksum", self.checksum or expected)

    @property
    def size(self) -> int:
        """Return the number of documents."""
        return len(self.documents)

    def document(self, graph_id: str) -> GraphDocument | None:
        """Return one document by identifier."""
        for document in self.documents:
            if document.id == graph_id:
                return document
        return None

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "schema": self.schema,
            "documents": [document.as_dict() for document in self.documents],
            "checksum": self.checksum,
        }


@dataclass(frozen=True, slots=True)
class IntegrityReport:
    """The outcome of checking every stored graph against its history."""

    checked: int = 0
    failures: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        """Return whether every document passed."""
        return not self.failures

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "ok": self.ok,
            "checked": self.checked,
            "failures": list(self.failures),
        }


def encode_graph(document: GraphDocument) -> str:
    """Encode a document as canonical JSON text."""
    if not isinstance(document, GraphDocument):
        raise GraphIntegrityError("Only GraphDocument values can be encoded")
    return canonical_graph_json(document.as_dict())


def decode_graph(text: str) -> GraphDocument:
    """Decode canonical JSON text into a document."""
    if not isinstance(text, str):
        raise GraphIntegrityError("Graph JSON must be text")
    try:
        decoded = json.loads(text)
    except json.JSONDecodeError as error:
        raise GraphIntegrityError(f"Invalid graph JSON: {error.msg}") from error
    if not isinstance(decoded, dict):
        raise GraphIntegrityError("Graph JSON must be an object")
    try:
        return GraphDocument.from_dict(decoded)
    except (KeyError, TypeError, ValueError) as error:
        raise GraphIntegrityError(f"Invalid graph document: {error}") from error


def encode_snapshot(snapshot: GraphSnapshot) -> str:
    """Encode a snapshot as canonical JSON text."""
    return canonical_graph_json(snapshot.as_dict())


def decode_snapshot(text: str) -> GraphSnapshot:
    """Decode a snapshot from canonical JSON text."""
    if not isinstance(text, str):
        raise GraphIntegrityError("Snapshot JSON must be text")
    try:
        decoded = json.loads(text)
    except json.JSONDecodeError as error:
        raise GraphIntegrityError(f"Invalid snapshot JSON: {error.msg}") from error
    if not isinstance(decoded, dict):
        raise GraphIntegrityError("Snapshot JSON must be an object")
    documents = decoded.get("documents", [])
    if not isinstance(documents, list):
        raise GraphIntegrityError("Snapshot documents must be a list")
    parsed: list[GraphDocument] = []
    for entry in documents:
        if not isinstance(entry, Mapping):
            raise GraphIntegrityError("Snapshot entries must be objects")
        try:
            parsed.append(GraphDocument.from_dict(entry))
        except (KeyError, TypeError, ValueError) as error:
            raise GraphIntegrityError(f"Invalid snapshot document: {error}") from error
    try:
        return GraphSnapshot(
            documents=tuple(parsed),
            checksum=str(decoded.get("checksum", "")),
            schema=str(decoded.get("schema", GRAPH_SCHEMA_VERSION)),
        )
    except (GraphIntegrityError, ValueError) as error:
        raise GraphIntegrityError(f"Invalid snapshot: {error}") from error


@dataclass(slots=True)
class _StoreState:
    """Mutable internals kept out of the public surface."""

    documents: dict[str, GraphDocument] = field(default_factory=dict)
    history: dict[str, list[GraphRevision]] = field(default_factory=dict)
    versions: dict[str, dict[int, GraphDocument]] = field(default_factory=dict)
    sequence: int = 0


class GraphStore:
    """An in-memory document store with revision history and snapshots."""

    def __init__(self) -> None:
        self._state = _StoreState()

    def __len__(self) -> int:
        """Return the number of stored documents."""
        return len(self._state.documents)

    @property
    def sequence(self) -> int:
        """Return the monotonic revision sequence."""
        return self._state.sequence

    def ids(self) -> tuple[str, ...]:
        """Return stored identifiers in sorted order."""
        return tuple(sorted(self._state.documents))

    def get(self, graph_id: str) -> GraphDocument | None:
        """Return a stored document or ``None``."""
        return self._state.documents.get(graph_id)

    def require(self, graph_id: str) -> GraphDocument:
        """Return a stored document or raise ``KeyError``."""
        document = self._state.documents.get(graph_id)
        if document is None:
            raise KeyError(graph_id)
        return document

    def put(self, document: GraphDocument, label: str = "") -> GraphDocument:
        """Store a document, stamping the next revision number."""
        if not isinstance(document, GraphDocument):
            raise GraphIntegrityError("Store accepts GraphDocument values only")
        existing = self._state.documents.get(document.id)
        revision = 1 if existing is None else existing.revision + 1
        stored = document.with_revision(revision)
        self._state.documents[stored.id] = stored
        self._state.sequence += 1
        entry = GraphRevision(
            sequence=self._state.sequence,
            graph_id=stored.id,
            revision=stored.revision,
            checksum=stored.checksum(),
            label=label,
        )
        self._state.history.setdefault(stored.id, []).append(entry)
        versions = self._state.versions.setdefault(stored.id, {})
        versions[stored.revision] = stored
        if len(versions) > MAX_REVISIONS:
            for stale in sorted(versions)[: len(versions) - MAX_REVISIONS]:
                del versions[stale]
        return stored

    def delete(self, graph_id: str) -> bool:
        """Delete a document, keeping its history for auditing."""
        return self._state.documents.pop(graph_id, None) is not None

    def list(self) -> tuple[GraphDocument, ...]:
        """Return every stored document sorted by identifier."""
        return tuple(self._state.documents[graph_id] for graph_id in self.ids())

    def history(self, graph_id: str) -> tuple[GraphRevision, ...]:
        """Return the revision log of a document."""
        return tuple(self._state.history.get(graph_id, ()))

    def latest_revision(self, graph_id: str) -> GraphRevision | None:
        """Return the newest revision entry of a document."""
        entries = self._state.history.get(graph_id)
        return entries[-1] if entries else None

    def revision_document(self, graph_id: str, revision: int) -> GraphDocument | None:
        """Return one past revision of a document."""
        return self._state.versions.get(graph_id, {}).get(revision)

    def restore(self, graph_id: str, revision: int) -> GraphDocument:
        """Restore a past revision as a new head revision."""
        document = self.revision_document(graph_id, revision)
        if document is None:
            raise KeyError(f"{graph_id}@{revision}")
        return self.put(document, label=f"restore@{revision}")

    def checksum(self, graph_id: str) -> str:
        """Return the content checksum of a stored document."""
        return self.require(graph_id).checksum()

    def snapshot(self) -> GraphSnapshot:
        """Return a portable snapshot of every document."""
        return GraphSnapshot(documents=self.list())

    def restore_snapshot(self, snapshot: GraphSnapshot) -> int:
        """Replace the store contents with a snapshot and return the count."""
        if not isinstance(snapshot, GraphSnapshot):
            raise GraphIntegrityError("restore_snapshot requires a GraphSnapshot")
        self._state.documents = {document.id: document for document in snapshot.documents}
        self._state.history = {}
        self._state.versions = {}
        self._state.sequence = 0
        for document in snapshot.documents:
            self._state.sequence += 1
            entry = GraphRevision(
                sequence=self._state.sequence,
                graph_id=document.id,
                revision=document.revision,
                checksum=document.checksum(),
                label="snapshot",
            )
            self._state.history[document.id] = [entry]
            self._state.versions[document.id] = {document.revision: document}
        return len(snapshot.documents)

    def integrity_check(self) -> IntegrityReport:
        """Verify every document against its latest revision entry."""
        failures: list[str] = []
        for graph_id in self.ids():
            document = self._state.documents[graph_id]
            latest = self.latest_revision(graph_id)
            if latest is None:
                failures.append(f"{graph_id}: missing history")
                continue
            if latest.revision != document.revision:
                failures.append(f"{graph_id}: head revision mismatch")
            if latest.checksum != document.checksum():
                failures.append(f"{graph_id}: checksum mismatch")
        return IntegrityReport(checked=len(self._state.documents), failures=tuple(failures))

    def export_text(self, graph_id: str) -> str:
        """Return canonical JSON text for one document."""
        return encode_graph(self.require(graph_id))

    def import_text(self, text: str, label: str = "import") -> GraphDocument:
        """Decode and store a document from JSON text."""
        document = decode_graph(text)
        return self.put(document, label=label)

    def export_snapshot_text(self) -> str:
        """Return canonical JSON text for every document."""
        return encode_snapshot(self.snapshot())

    def import_snapshot_text(self, text: str) -> int:
        """Decode a snapshot and replace the store contents."""
        return self.restore_snapshot(decode_snapshot(text))

    def documents_of_kind(self, kind: str) -> tuple[GraphDocument, ...]:
        """Return documents whose nodes use a kind."""
        return tuple(
            document
            for document in self.list()
            if any(node.kind.value == kind for node in document.nodes)
        )

    def merge(self, documents: Iterable[GraphDocument]) -> tuple[GraphDocument, ...]:
        """Store several documents and return the stored heads."""
        return tuple(self.put(document) for document in documents)
