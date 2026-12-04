from __future__ import annotations

import pytest

from redscribe.v6.vault.revisions import RevisionError, RevisionStore
from redscribe.v6.vault.types import Document, DocumentId, DocumentKind


def make_doc(rev: int, checksum: str = "c", size: int = 1) -> Document:
    did = DocumentId(DocumentKind.NOTE, "n1")
    return Document(
        id=did,
        kind=DocumentKind.NOTE,
        title="T",
        body="b",
        revision=rev,
        checksum=checksum,
        size=size,
        created_tick=rev,
        updated_tick=rev,
    )


def test_append_head_history_and_get() -> None:
    store = RevisionStore()
    r1 = store.append(make_doc(1, "a", 10), note="first")
    r2 = store.append(make_doc(2, "b", 20), note="second")
    assert store.head("note:n1") == r2
    assert store.get("note:n1", 1) == r1
    history = store.history("note:n1")
    assert [r.number for r in history] == [2, 1]
    assert store.count("note:n1") == 2
    assert store.count() == 2


def test_diff_prune_conflicts() -> None:
    store = RevisionStore()
    store.append(make_doc(1, "a", 10))
    store.append(make_doc(2, "b", 15))
    store.append(make_doc(3, "c", 20))
    diff = store.diff("note:n1", 1, 3)
    assert diff.size_delta == 10
    assert not diff.same_checksum
    assert store.conflicts("note:n1", 2)
    assert not store.conflicts("note:n1", 3)
    pruned = store.prune("note:n1", 2)
    assert [r.number for r in pruned] == [1]
    assert [r.number for r in store.history("note:n1")] == [3, 2]


def test_revision_errors_and_chain() -> None:
    store = RevisionStore()
    store.append(make_doc(2))
    with pytest.raises(RevisionError):
        store.append(make_doc(1))
    with pytest.raises(RevisionError):
        store.prune("note:n1", 0)
    chain = store.chain("note:n1")
    assert chain.head == 2
    assert store.has_document("note:n1")
    store.remove_document("note:n1")
    assert not store.has_document("note:n1")
