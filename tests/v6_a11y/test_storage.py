"""Tests for the checksummed accessibility document store."""

from __future__ import annotations

import pytest

from redscribe.v6.a11y.storage import (
    A11yStore,
    StorageError,
    StoredDocument,
    checksum_of,
    decode_document,
    encode_document,
    validate_store_payload,
)


class TestDocuments:
    def test_checksum_roundtrip(self) -> None:
        document = StoredDocument(name="settings", version=1, body={"locale": "en"})
        assert document.verify()
        assert document.checksum == checksum_of({"locale": "en"})
        assert document.keys() == ("locale",)
        assert document.value("locale") == "en"
        assert document.value("missing", "x") == "x"
        assert document.as_dict()["version"] == 1

    def test_rejects_bad_checksum(self) -> None:
        with pytest.raises(StorageError, match="Checksum mismatch"):
            StoredDocument(
                name="settings",
                version=1,
                body={"locale": "en"},
                checksum="0" * 64,
            )

    def test_rejects_bad_shapes(self) -> None:
        with pytest.raises(ValueError):
            StoredDocument(name="Bad Name", version=1, body={"a": 1})
        with pytest.raises(ValueError):
            StoredDocument(name="ok", version=0, body={"a": 1})
        with pytest.raises(ValueError):
            StoredDocument(name="ok", version=1, body={})
        with pytest.raises(ValueError):
            StoredDocument(name="ok", version=1, body={"a": object()})

    def test_with_body_and_diff(self) -> None:
        first = StoredDocument(name="settings", version=1, body={"locale": "en", "mode": "std"})
        second = first.with_body({"locale": "ar", "mode": "std"}, label="switch")
        assert second.version == 2
        assert second.label == "switch"
        changes = first.diff(second)
        assert len(changes) == 1
        assert changes[0].field == "locale"
        assert changes[0].before == "en"
        assert changes[0].after == "ar"
        with pytest.raises(ValueError):
            first.diff(StoredDocument(name="other", version=1, body={"a": 1}))

    def test_codecs(self) -> None:
        document = StoredDocument(name="settings", version=2, body={"locale": "ar"})
        text = encode_document(document)
        assert decode_document(text) == document
        with pytest.raises(StorageError):
            decode_document("{not json")
        with pytest.raises(StorageError):
            decode_document("[]")

    def test_from_dict_rejects(self) -> None:
        with pytest.raises(StorageError):
            StoredDocument.from_dict({"name": "x"})
        with pytest.raises(StorageError):
            StoredDocument.from_dict({"name": "x", "body": []})


class TestStore:
    def test_versions(self) -> None:
        store = A11yStore()
        first = store.put("settings", {"locale": "en"})
        second = store.put("settings", {"locale": "ar"}, label="switch")
        assert first.version == 1
        assert second.version == 2
        assert store.get("settings") == second
        assert store.require("settings") is second
        assert store.names() == ("settings",)
        assert len(store) == 1
        assert [revision.version for revision in store.history("settings")] == [1, 2]
        assert store.is_valid()
        with pytest.raises(KeyError):
            store.require("missing")

    def test_delete(self) -> None:
        store = A11yStore()
        store.put("settings", {"locale": "en"})
        assert store.delete("settings")
        assert not store.delete("settings")
        assert store.get("settings") is None
        history = store.history("settings")
        assert history[-1].deleted
        assert store.is_valid()
        assert store.integrity_check() == ()

    def test_snapshot_roundtrip(self) -> None:
        store = A11yStore()
        store.put("settings", {"locale": "en"})
        store.put("catalogs", {"en": {"hello": "Hello"}}, label="catalog")
        snapshot = store.snapshot()
        assert "checksum" in snapshot
        restored = A11yStore()
        restored.restore(snapshot)
        assert restored.snapshot() == snapshot
        assert restored.as_dict()["valid"] is True
        assert len(restored.history()) == 2

    def test_restore_rejects(self) -> None:
        store = A11yStore()
        with pytest.raises(StorageError):
            store.restore({"documents": "nope"})
        with pytest.raises(StorageError):
            store.restore({"documents": [{"name": "x"}]})
        with pytest.raises(StorageError):
            store.restore({"history": [{"name": "x"}]})

    def test_integrity_detects_tampering(self) -> None:
        store = A11yStore()
        store.put("settings", {"locale": "en"})
        document = store.get("settings")
        assert document is not None
        tampered = StoredDocument(
            name=document.name,
            version=document.version,
            body={"locale": "ar"},
        )
        store._documents["settings"] = tampered
        codes = [issue.code for issue in store.integrity_check()]
        assert "invalid_checksum" in codes

    def test_clear(self) -> None:
        store = A11yStore()
        store.put("settings", {"locale": "en"})
        store.clear()
        assert len(store) == 0
        assert store.history() == ()

    def test_validate_payload(self) -> None:
        store = A11yStore()
        store.put("settings", {"locale": "en"})
        assert validate_store_payload(store.snapshot()).ok
        assert not validate_store_payload({"documents": "nope"}).ok
        assert not validate_store_payload([]).ok
        assert not validate_store_payload({"documents": [{"name": "x"}]}).ok

    def test_checksum_deterministic(self) -> None:
        left = checksum_of({"b": 2, "a": 1})
        right = checksum_of({"a": 1, "b": 2})
        assert left == right
        assert len(left) == 64
