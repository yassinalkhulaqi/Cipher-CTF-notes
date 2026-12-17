"""Tests for graph storage, revisions, snapshots and codecs."""

from __future__ import annotations

import pytest

from redscribe.v6.graph_intel.storage import (
    GraphIntegrityError,
    GraphRevision,
    GraphSnapshot,
    GraphStore,
    IntegrityReport,
    decode_graph,
    decode_snapshot,
    encode_graph,
    encode_snapshot,
)
from redscribe.v6.graph_intel.types import GraphDocument, GraphEdge, GraphNode


def document(graph_id: str = "g1", revision: int = 1) -> GraphDocument:
    return GraphDocument(
        id=graph_id,
        title=f"Graph {graph_id}",
        nodes=(GraphNode(id="a"), GraphNode(id="b", kind="user")),
        edges=(GraphEdge(source="a", target="b", relation="owns", weight=0.5),),
        tags=("engagement",),
        revision=revision,
    )


class TestRevision:
    def test_invariants(self) -> None:
        entry = GraphRevision(sequence=1, graph_id="g", revision=1, checksum="abc", label="x")
        assert entry.as_dict()["label"] == "x"
        with pytest.raises(ValueError, match="sequence"):
            GraphRevision(sequence=0, graph_id="g", revision=1, checksum="abc")
        with pytest.raises(ValueError, match=r"[Rr]evision"):
            GraphRevision(sequence=1, graph_id="g", revision=0, checksum="abc")
        with pytest.raises(ValueError, match="checksum"):
            GraphRevision(sequence=1, graph_id="g", revision=1, checksum="")


class TestStoreRevisions:
    def test_put_stamps_revisions(self) -> None:
        store = GraphStore()
        first = store.put(document())
        second = store.put(document())
        third = store.put(document())
        assert (first.revision, second.revision, third.revision) == (1, 2, 3)
        assert store.require("g1") is third
        assert store.sequence == 3
        history = store.history("g1")
        assert len(history) == 3
        assert history[-1].revision == 3
        assert store.latest_revision("g1") == history[-1]
        assert store.latest_revision("missing") is None

    def test_get_and_require(self) -> None:
        store = GraphStore()
        assert store.get("g1") is None
        with pytest.raises(KeyError):
            store.require("g1")
        store.put(document())
        assert store.get("g1") is not None

    def test_revision_documents_and_restore(self) -> None:
        store = GraphStore()
        store.put(document().with_title("first"))
        store.put(document().with_title("second"))
        old = store.revision_document("g1", 1)
        assert old is not None
        assert old.title == "first"
        assert store.revision_document("g1", 99) is None
        restored = store.restore("g1", 1)
        assert restored.title == "first"
        assert restored.revision == 3
        assert store.history("g1")[-1].label == "restore@1"
        with pytest.raises(KeyError):
            store.restore("g1", 99)

    def test_delete_keeps_history(self) -> None:
        store = GraphStore()
        store.put(document())
        assert store.delete("g1")
        assert not store.delete("g1")
        assert store.get("g1") is None
        assert len(store.history("g1")) == 1

    def test_list_and_ids(self) -> None:
        store = GraphStore()
        store.put(document("b"))
        store.put(document("a"))
        assert store.ids() == ("a", "b")
        assert tuple(item.id for item in store.list()) == ("a", "b")
        assert len(store) == 2

    def test_put_rejects_non_document(self) -> None:
        with pytest.raises(GraphIntegrityError):
            GraphStore().put({"id": "g"})  # type: ignore[arg-type]

    def test_documents_of_kind_and_merge(self) -> None:
        store = GraphStore()
        store.merge([document("a"), document("b")])
        assert tuple(item.id for item in store.documents_of_kind("user")) == ("a", "b")
        assert store.documents_of_kind("host") == ()

    def test_integrity_check(self) -> None:
        store = GraphStore()
        store.put(document())
        report = store.integrity_check()
        assert isinstance(report, IntegrityReport)
        assert report.ok
        assert report.checked == 1
        assert report.as_dict()["failures"] == []


class TestSnapshot:
    def test_snapshot_checksum(self) -> None:
        store = GraphStore()
        store.put(document("a"))
        store.put(document("b"))
        snapshot = store.snapshot()
        assert snapshot.size == 2
        assert snapshot.document("a") is not None
        assert snapshot.document("z") is None
        assert len(snapshot.checksum) == 64
        assert snapshot == store.snapshot()

    def test_snapshot_rejects_duplicates(self) -> None:
        with pytest.raises(ValueError, match="unique"):
            GraphSnapshot(documents=(document("a"), document("a")))

    def test_restore_snapshot(self) -> None:
        store = GraphStore()
        store.put(document("a"))
        snapshot = store.snapshot()
        store.put(document("b"))
        assert store.ids() == ("a", "b")
        count = store.restore_snapshot(snapshot)
        assert count == 1
        assert store.ids() == ("a",)
        assert store.history("a")[-1].label == "snapshot"

    def test_restore_snapshot_rejects(self) -> None:
        with pytest.raises(GraphIntegrityError):
            GraphStore().restore_snapshot("not a snapshot")  # type: ignore[arg-type]


class TestCodecs:
    def test_document_roundtrip(self) -> None:
        original = document()
        text = encode_graph(original)
        assert text == encode_graph(original)
        assert decode_graph(text) == original

    def test_encode_rejects(self) -> None:
        with pytest.raises(GraphIntegrityError):
            encode_graph({"id": "g"})  # type: ignore[arg-type]

    def test_decode_rejects(self) -> None:
        with pytest.raises(GraphIntegrityError, match="must be text"):
            decode_graph(3)  # type: ignore[arg-type]
        with pytest.raises(GraphIntegrityError, match="Invalid graph JSON"):
            decode_graph("{")
        with pytest.raises(GraphIntegrityError, match="must be an object"):
            decode_graph("[]")
        with pytest.raises(GraphIntegrityError, match="Invalid graph document"):
            decode_graph('{"nodes": []}')

    def test_snapshot_roundtrip(self) -> None:
        store = GraphStore()
        store.put(document("a"))
        store.put(document("b"))
        text = encode_snapshot(store.snapshot())
        decoded = decode_snapshot(text)
        assert decoded == store.snapshot()

    def test_snapshot_decode_rejects(self) -> None:
        with pytest.raises(GraphIntegrityError, match="must be text"):
            decode_snapshot(None)  # type: ignore[arg-type]
        with pytest.raises(GraphIntegrityError, match="Invalid snapshot JSON"):
            decode_snapshot("}")
        with pytest.raises(GraphIntegrityError, match="must be an object"):
            decode_snapshot("[]")
        with pytest.raises(GraphIntegrityError, match="documents must be a list"):
            decode_snapshot('{"documents": {}}')
        with pytest.raises(GraphIntegrityError, match="entries must be objects"):
            decode_snapshot('{"documents": [1]}')
        with pytest.raises(GraphIntegrityError, match="Invalid snapshot document"):
            decode_snapshot('{"documents": [{"nodes": []}]}')

    def test_snapshot_checksum_mismatch(self) -> None:
        with pytest.raises(GraphIntegrityError, match="checksum"):
            GraphSnapshot(documents=(document(),), checksum="0" * 64)

    def test_text_export_import(self) -> None:
        store = GraphStore()
        store.put(document())
        text = store.export_text("g1")
        imported = store.import_text(text)
        assert imported.id == "g1"
        assert imported.revision == 2
        with pytest.raises(KeyError):
            store.export_text("missing")

    def test_snapshot_text_import(self) -> None:
        source = GraphStore()
        source.put(document("a"))
        text = source.export_snapshot_text()
        target = GraphStore()
        assert target.import_snapshot_text(text) == 1
        assert target.ids() == ("a",)
