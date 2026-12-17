"""Tests for the monotonic document journal."""

from __future__ import annotations

import pytest

from redscribe.v6.search.storage import (
    SearchIntegrityError,
    SearchStore,
    SearchStoreError,
)
from redscribe.v6.search.types import DocumentInput, IndexSnapshot, SearchDocument
from redscribe.v6.search.validation import SearchValidationError


def payload(doc_id: str = "n1", title: str = "Title") -> dict[str, object]:
    return {"id": doc_id, "title": title, "body": "Body text", "tags": ["web"]}


class TestMutations:
    def test_insert_assigns_revision_and_sequence(self) -> None:
        store = SearchStore()
        document = store.put(payload())
        assert document.revision == 1
        assert document.sequence == 1
        assert store.revision == 1
        assert store.document_count == 1

    def test_update_bumps_revision(self) -> None:
        store = SearchStore()
        store.put(payload())
        updated = store.put(payload(title="New"))
        assert updated.revision == 2
        assert updated.sequence == 2
        assert updated.title == "New"
        assert store.document_count == 1

    def test_second_document(self) -> None:
        store = SearchStore()
        store.put(payload("n1"))
        second = store.put(payload("n2"))
        assert second.revision == 1
        assert second.sequence == 2

    def test_accepts_document_input(self) -> None:
        store = SearchStore()
        document = store.put(DocumentInput(id="n1", title="T"))
        assert document.id == "n1"

    def test_rejects_other_types(self) -> None:
        store = SearchStore()
        with pytest.raises(SearchStoreError):
            store.put(5)  # type: ignore[arg-type]

    def test_rejects_invalid_mapping(self) -> None:
        store = SearchStore()
        with pytest.raises(SearchValidationError):
            store.put({"id": "n1"})

    def test_delete(self) -> None:
        store = SearchStore()
        store.put(payload())
        assert store.delete("n1")
        assert store.revision == 2
        assert not store.delete("n1")
        assert store.revision == 2

    def test_clear(self) -> None:
        store = SearchStore()
        store.put(payload("n1"))
        store.put(payload("n2"))
        assert store.clear() == 2
        assert store.revision == 3
        assert store.clear() == 0
        assert store.revision == 3

    def test_ordering_helpers(self) -> None:
        store = SearchStore()
        store.put(payload("b"))
        store.put(payload("a"))
        assert store.ids() == ("a", "b")
        assert [document.id for document in store.documents()] == ["a", "b"]
        assert [document.id for document in store.by_sequence()] == ["b", "a"]

    def test_get_and_require(self) -> None:
        store = SearchStore()
        store.put(payload())
        assert store.get("n1") is not None
        assert store.get("missing") is None
        assert store.require("n1").id == "n1"
        with pytest.raises(KeyError):
            store.require("missing")


class TestChecksumsAndSnapshots:
    def test_checksum_is_stable_and_content_sensitive(self) -> None:
        left = SearchStore()
        right = SearchStore()
        left.put(payload())
        right.put(payload())
        assert left.checksum() == right.checksum()
        right.put(payload(title="Changed"))
        assert left.checksum() != right.checksum()

    def test_snapshot_round_trip(self) -> None:
        store = SearchStore()
        store.put(payload("n1"))
        store.put(payload("n2"))
        snapshot = store.snapshot()
        assert snapshot.document_count == 2
        assert snapshot.revision == 2
        restored = SearchStore()
        documents = restored.restore(snapshot)
        assert len(documents) == 2
        assert restored.checksum() == store.checksum()
        assert restored.revision == 2

    def test_restore_from_mapping(self) -> None:
        store = SearchStore()
        store.put(payload())
        restored = SearchStore()
        restored.restore(store.as_dict())
        assert restored.documents() == store.documents()

    def test_restore_rejects_other_payload(self) -> None:
        with pytest.raises(SearchStoreError):
            SearchStore().restore(5)  # type: ignore[arg-type]

    def test_restore_rejects_duplicate_ids(self) -> None:
        first = SearchDocument(id="n1", title="T", revision=1, sequence=1)
        second = SearchDocument(id="n1", title="T2", revision=2, sequence=2)
        snapshot = IndexSnapshot(revision=2, documents=(first, second))
        with pytest.raises(SearchIntegrityError, match="Duplicate"):
            SearchStore().restore(snapshot)

    def test_restore_rejects_checksum_tampering(self) -> None:
        store = SearchStore()
        store.put(payload())
        snapshot = store.snapshot()
        object.__setattr__(snapshot, "checksum", "0" * 64)
        with pytest.raises(SearchIntegrityError, match="checksum"):
            SearchStore().restore(snapshot)

    def test_constructor_rejects_non_monotonic_documents(self) -> None:
        first = SearchDocument(id="n1", title="T", revision=1, sequence=1)
        second = SearchDocument(id="n2", title="T", revision=1, sequence=1)
        with pytest.raises(SearchIntegrityError, match="monotonic"):
            SearchStore((first, second))

    def test_constructor_rejects_duplicates(self) -> None:
        first = SearchDocument(id="n1", title="T", revision=1, sequence=1)
        second = SearchDocument(id="n1", title="T", revision=2, sequence=2)
        with pytest.raises(SearchIntegrityError, match="Duplicate"):
            SearchStore((first, second))

    def test_constructor_rejects_non_documents(self) -> None:
        with pytest.raises(SearchIntegrityError):
            SearchStore(({"id": "n1"},))  # type: ignore[arg-type]

    def test_snapshot_of_empty_store(self) -> None:
        snapshot = SearchStore().snapshot()
        assert snapshot.revision == 0
        assert snapshot.document_count == 0
        assert snapshot.checksum == IndexSnapshot(revision=0).checksum
