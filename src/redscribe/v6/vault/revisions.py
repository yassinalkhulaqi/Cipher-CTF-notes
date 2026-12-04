"""Revision chain management for vault documents.

A revision is an immutable record describing one historical version of a
document.  The :class:`RevisionStore` keeps chains in memory while the
:class:`redscribe.v6.vault.store.VaultStore` persists the same records next to
the object files.  The two layers share the same validation rules so that a
chain loaded from disk is indistinguishable from one built through the public
API.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .checksum import digest_text
from .types import Document, DocumentId, Revision, RevisionChain, ensure_tick


class RevisionError(ValueError):
    """Raised when a revision operation would violate chain invariants."""


@dataclass(frozen=True, slots=True)
class RevisionDiff:
    """A lightweight comparison between two revisions of one document."""

    left: int
    right: int
    same_checksum: bool
    left_size: int
    right_size: int
    size_delta: int

    @property
    def same_size(self) -> bool:
        """Return whether both revisions have the same byte size."""

        return self.left_size == self.right_size

    @property
    def changed(self) -> bool:
        """Return whether the two revisions differ in content or size."""

        return not self.same_checksum or not self.same_size

    @property
    def direction(self) -> str:
        """Return ``grew``, ``shrank``, or ``same``."""

        if self.size_delta > 0:
            return "grew"
        if self.size_delta < 0:
            return "shrank"
        return "same"

    def as_dict(self) -> dict[str, int | bool | str]:
        """Return a JSON-serializable representation."""

        return {
            "left": self.left,
            "right": self.right,
            "same_checksum": self.same_checksum,
            "same_size": self.same_size,
            "changed": self.changed,
            "left_size": self.left_size,
            "right_size": self.right_size,
            "size_delta": self.size_delta,
            "direction": self.direction,
        }


class RevisionStore:
    """An ordered, validated collection of document revision chains."""

    def __init__(self) -> None:
        self._chains: dict[str, list[Revision]] = {}

    def append(
        self,
        document: Document,
        note: str = "",
        tick: int | None = None,
        *,
        expected_parent: int | None = None,
    ) -> Revision:
        """Append a new revision derived from ``document``.

        The revision number comes from ``document.revision`` and must be
        strictly greater than the current head.  ``expected_parent`` can be
        used by optimistic callers to detect a concurrent writer.
        """

        if not isinstance(document, Document):
            raise TypeError("document must be a Document")
        key = document.id.text
        chain = self._chains.setdefault(key, [])
        parent = chain[-1].number if chain else None
        if expected_parent is not None:
            current = parent if parent is not None else 0
            if current != expected_parent:
                raise RevisionError(
                    f"parent conflict for {document.id.text}: "
                    f"expected {expected_parent}, got {current}"
                )
        number = document.revision
        if chain and number <= chain[-1].number:
            raise RevisionError(
                f"revision number {number} must be greater than head {chain[-1].number}"
            )
        created_tick = document.updated_tick if tick is None else ensure_tick(tick, "tick")
        revision = Revision(
            document_id=document.id,
            number=number,
            checksum=document.checksum,
            size=document.size,
            parent=parent,
            created_tick=created_tick,
            note=note,
        )
        chain.append(revision)
        return revision

    def add_revision(self, revision: Revision) -> Revision:
        """Insert a pre-built revision while preserving chain ordering.

        This is used by the persistence layer when loading metadata from disk.
        Duplicate numbers replace the previous record so that a repair pass can
        rewrite a corrupt entry without rebuilding the whole store.
        """

        if not isinstance(revision, Revision):
            raise TypeError("revision must be a Revision")
        key = revision.document_id.text
        chain = self._chains.setdefault(key, [])
        for index, existing in enumerate(chain):
            if existing.number == revision.number:
                if existing == revision:
                    return existing
                chain[index] = revision
                chain.sort(key=lambda item: item.number)
                return revision
        chain.append(revision)
        chain.sort(key=lambda item: item.number)
        return revision

    def load_chain(self, chain: RevisionChain) -> RevisionChain:
        """Replace the stored chain for ``chain.document_id``."""

        if not isinstance(chain, RevisionChain):
            raise TypeError("chain must be a RevisionChain")
        self._chains[chain.document_id.text] = list(chain.revisions)
        return chain

    def get(self, document_id: DocumentId | str, number: int) -> Revision | None:
        """Return the revision with ``number`` for a document."""

        key = self._key(document_id)
        for revision in self._chains.get(key, []):
            if revision.number == number:
                return revision
        return None

    def head(self, document_id: DocumentId | str) -> Revision | None:
        """Return the newest revision for a document."""

        chain = self._chains.get(self._key(document_id), [])
        if not chain:
            return None
        return chain[-1]

    def latest(self, document_id: DocumentId | str) -> Revision | None:
        """Alias for :meth:`head`."""

        return self.head(document_id)

    def oldest(self, document_id: DocumentId | str) -> Revision | None:
        """Return the oldest revision for a document."""

        chain = self._chains.get(self._key(document_id), [])
        if not chain:
            return None
        return chain[0]

    def history(
        self,
        document_id: DocumentId | str,
        limit: int | None = None,
        *,
        newest_first: bool = True,
    ) -> list[Revision]:
        """Return revisions for a document, newest first by default."""

        chain = list(self._chains.get(self._key(document_id), []))
        chain.sort(key=lambda item: item.number, reverse=newest_first)
        if limit is None:
            return chain
        if limit < 0:
            raise RevisionError("limit must be non-negative")
        return chain[:limit]

    def chain(self, document_id: DocumentId | str) -> RevisionChain:
        """Return a :class:`RevisionChain` snapshot for a document."""

        document = self._doc_id(document_id)
        revisions = tuple(self._chains.get(document.text, []))
        return RevisionChain(document_id=document, revisions=revisions, head=None)

    def diff(self, document_id: DocumentId | str, left: int, right: int) -> RevisionDiff:
        """Compare two revisions of a document."""

        left_revision = self.get(document_id, left)
        right_revision = self.get(document_id, right)
        if left_revision is None or right_revision is None:
            raise RevisionError("both revisions must exist for diff")
        return RevisionDiff(
            left=left_revision.number,
            right=right_revision.number,
            same_checksum=left_revision.checksum == right_revision.checksum,
            left_size=left_revision.size,
            right_size=right_revision.size,
            size_delta=right_revision.size - left_revision.size,
        )

    def prune(self, document_id: DocumentId | str, keep: int) -> list[Revision]:
        """Drop all but the newest ``keep`` revisions and return the removed ones."""

        if keep < 1:
            raise RevisionError("keep must be >= 1")
        key = self._key(document_id)
        chain = self._chains.get(key, [])
        if len(chain) <= keep:
            return []
        pruned = chain[:-keep]
        self._chains[key] = chain[-keep:]
        return list(pruned)

    def prune_numbers(self, document_id: DocumentId | str, numbers: list[int]) -> list[Revision]:
        """Remove revisions identified by number and return the removed ones."""

        key = self._key(document_id)
        wanted = set(numbers)
        chain = self._chains.get(key, [])
        removed = [revision for revision in chain if revision.number in wanted]
        if not removed:
            return []
        self._chains[key] = [revision for revision in chain if revision.number not in wanted]
        return removed

    def conflicts(self, document_id: DocumentId | str, known_head: int) -> bool:
        """Return whether ``known_head`` differs from the stored head."""

        head = self.head(document_id)
        if head is None:
            return known_head != 0
        return head.number != known_head

    def count(self, document_id: DocumentId | str | None = None) -> int:
        """Return the number of stored revisions, optionally for one document."""

        if document_id is None:
            return sum(len(chain) for chain in self._chains.values())
        return len(self._chains.get(self._key(document_id), []))

    def document_ids(self) -> list[str]:
        """Return all known document identifier texts in sorted order."""

        return sorted(self._chains.keys())

    def document_count(self) -> int:
        """Return the number of documents with at least one revision."""

        return len(self._chains)

    def remove_document(self, document_id: DocumentId | str) -> list[Revision]:
        """Forget a document chain and return the revisions that were stored."""

        key = self._key(document_id)
        return self._chains.pop(key, [])

    def has_document(self, document_id: DocumentId | str) -> bool:
        """Return whether the store knows about a document."""

        return self._key(document_id) in self._chains

    def numbers(self, document_id: DocumentId | str) -> tuple[int, ...]:
        """Return revision numbers for a document in ascending order."""

        return tuple(revision.number for revision in self._chains.get(self._key(document_id), []))

    def gaps(self, document_id: DocumentId | str) -> tuple[int, ...]:
        """Return missing revision numbers inside a chain's span."""

        return self.chain(document_id).gaps()

    def ancestors(self, document_id: DocumentId | str, number: int) -> list[Revision]:
        """Return revisions from ``number`` back to the root, inclusive."""

        chain = self._chains.get(self._key(document_id), [])
        by_number = {revision.number: revision for revision in chain}
        current = by_number.get(number)
        if current is None:
            raise RevisionError(f"revision {number} not found")
        result: list[Revision] = []
        seen: set[int] = set()
        while current is not None:
            if current.number in seen:
                raise RevisionError("revision chain contains a cycle")
            seen.add(current.number)
            result.append(current)
            if current.parent is None:
                break
            current = by_number.get(current.parent)
            if current is None:
                raise RevisionError("revision chain is missing a parent")
        result.reverse()
        return result

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation of the whole store."""

        return {
            "documents": {
                key: [revision.as_dict() for revision in revisions]
                for key, revisions in sorted(self._chains.items())
            },
            "document_count": self.document_count(),
            "revision_count": self.count(),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> RevisionStore:
        """Build a store from a serialized mapping."""

        store = cls()
        documents = payload.get("documents", {})
        if not isinstance(documents, dict):
            raise RevisionError("documents must be a mapping")
        for key, revisions_raw in documents.items():
            if not isinstance(key, str):
                raise RevisionError("document keys must be strings")
            if not isinstance(revisions_raw, list):
                raise RevisionError("document revisions must be a list")
            for item in revisions_raw:
                if not isinstance(item, dict):
                    raise RevisionError("revision entries must be mappings")
                store.add_revision(Revision.from_dict(item))
        return store

    def clear(self) -> None:
        """Remove all chains from the store."""

        self._chains.clear()

    @staticmethod
    def checksum_for_body(body: str) -> str:
        """Return the canonical checksum for a document body."""

        return digest_text(body)

    @staticmethod
    def _key(document_id: DocumentId | str) -> str:
        if isinstance(document_id, DocumentId):
            return document_id.text
        return DocumentId.parse(document_id).text

    @staticmethod
    def _doc_id(document_id: DocumentId | str) -> DocumentId:
        if isinstance(document_id, DocumentId):
            return document_id
        return DocumentId.parse(document_id)
