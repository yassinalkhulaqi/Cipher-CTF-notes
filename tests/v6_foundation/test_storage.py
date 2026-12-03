"""Tests for checksummed documents, revisions and transactions."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from typing import Any

import pytest

from redscribe.v6.foundation.storage import (
    Document,
    IntegrityError,
    Revision,
    VaultStore,
    checksum_snapshot,
    decode_document,
    decode_json,
    document_refs,
    encode_document,
    encode_json,
    merge_bodies,
    render_checksum,
    revisions_between,
    validate_document_body,
)
from redscribe.v6.foundation.types import ValueChange
from redscribe.v6.foundation.validation import (
    CODE_INVALID_CHECKSUM,
    CODE_INVALID_TYPE,
    CODE_INVALID_VALUE,
    compute_checksum,
)


def doc(identifier: str = "settings", **body: object) -> Document:
    return Document(id=identifier, version=1, body=dict(body))


class TestDocument:
    def test_defaults(self) -> None:
        item = doc("settings", theme="dark")
        assert item.version == 1
        assert item.body == {"theme": "dark"}
        assert item.checksum == compute_checksum({"theme": "dark"})
        assert item.keys == ("theme",)
        assert item.value("theme") == "dark"
        assert item.value("missing", 7) == 7

    def test_body_is_copied(self) -> None:
        source = {"theme": "dark"}
        item = Document(id="settings", version=1, body=source)
        source["theme"] = "light"
        assert item.body["theme"] == "dark"

    @pytest.mark.parametrize(
        ("identifier", "version", "body"),
        [
            ("", 1, {"a": 1}),
            ("bad id", 1, {"a": 1}),
            ("settings", 0, {"a": 1}),
            ("settings", -1, {"a": 1}),
            ("settings", 1, {}),
            ("settings", 1, [1, 2]),
            ("settings", 1, {"a": float("nan")}),
        ],
    )
    def test_invalid_documents(self, identifier: str, version: int, body: object) -> None:
        with pytest.raises(ValueError):
            Document(id=identifier, version=version, body=body)

    def test_checksum_mismatch(self) -> None:
        with pytest.raises(IntegrityError, match="Checksum mismatch"):
            Document(id="settings", version=1, body={"a": 1}, checksum="0" * 64)

    def test_checksum_optional(self) -> None:
        expected = compute_checksum({"a": 1})
        assert Document(id="settings", version=1, body={"a": 1}, checksum=expected).verify()

    def test_with_body(self) -> None:
        original = doc("settings", theme="dark")
        updated = original.with_body({"theme": "light"})
        assert updated.version == 2
        assert original.version == 1
        assert updated.checksum != original.checksum

    def test_diff(self) -> None:
        left = doc("settings", theme="dark", density="compact")
        right = left.with_body({"theme": "light", "locale": "en"})
        changes = left.diff(right)
        assert tuple(change.field for change in changes) == ("density", "locale", "theme")
        assert all(isinstance(change, ValueChange) for change in changes)
        assert changes[0].after is None

    def test_diff_rejects_other_document(self) -> None:
        with pytest.raises(ValueError, match="different documents"):
            doc("a", x=1).diff(doc("b", x=1))

    def test_verify(self) -> None:
        assert doc("settings", theme="dark").verify()

    def test_as_dict(self) -> None:
        payload = doc("settings", theme="dark").as_dict()
        assert payload["id"] == "settings"
        assert payload["version"] == 1
        assert payload["body"] == {"theme": "dark"}
        assert payload["checksum"] == compute_checksum({"theme": "dark"})

    def test_from_dict(self) -> None:
        original = doc("settings", theme="dark")
        assert Document.from_dict(original.as_dict()) == original

    def test_immutable(self) -> None:
        item = doc("settings", theme="dark")
        with pytest.raises(FrozenInstanceError):
            item.version = 2
        assert not hasattr(item, "__dict__")


class TestRevision:
    def test_defaults(self) -> None:
        revision = Revision("settings", 1, "abc")
        assert revision.label == ""
        assert revision.changes == ()

    def test_invalid(self) -> None:
        with pytest.raises(ValueError, match="positive"):
            Revision("settings", 0, "abc")
        with pytest.raises(ValueError, match="blank"):
            Revision("settings", 1, "")

    def test_changes_are_frozen(self) -> None:
        change = ValueChange("theme", "dark", "light")
        revision = Revision("settings", 2, "abc", "update", (change,))
        assert revision.changes == (change,)
        assert revision.as_dict()["label"] == "update"

    def test_immutable(self) -> None:
        revision = Revision("settings", 1, "abc")
        with pytest.raises(FrozenInstanceError):
            revision.version = 2


class TestJsonCodec:
    def test_encode_json_is_stable(self) -> None:
        assert encode_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'

    def test_decode_json(self) -> None:
        assert decode_json('{"a":[1,2]}') == {"a": [1, 2]}

    @pytest.mark.parametrize("text", ["", "{", "not json", '{"a":}'])
    def test_decode_json_errors(self, text: str) -> None:
        with pytest.raises(IntegrityError, match="Invalid JSON"):
            decode_json(text)

    def test_decode_json_requires_text(self) -> None:
        with pytest.raises(IntegrityError, match="must be text"):
            decode_json(123)

    def test_document_round_trip(self) -> None:
        original = doc("settings", theme="dark")
        assert decode_document(encode_document(original)) == original

    def test_decode_document_rejects_array(self) -> None:
        with pytest.raises(IntegrityError, match="must be an object"):
            decode_document("[1,2]")

    def test_decode_document_rejects_invalid(self) -> None:
        with pytest.raises(IntegrityError, match="Invalid document"):
            decode_document('{"id":"x"}')


class TestVaultStoreBasics:
    def test_empty(self) -> None:
        store = VaultStore()
        assert len(store) == 0
        assert store.list() == ()
        assert store.get("settings") is None
        assert store.ids() == ()
        assert store.history() == ()
        assert store.is_valid()

    def test_put_and_get(self) -> None:
        store = VaultStore()
        stored = store.put("settings", {"theme": "dark"})
        assert stored.version == 1
        assert store.get("settings") == stored
        assert store.require("settings") is stored
        assert store.versions("settings")[0].version == 1

    def test_put_updates_version_and_history(self) -> None:
        store = VaultStore()
        store.put("settings", {"theme": "dark"}, label="create")
        updated = store.put("settings", {"theme": "light"}, label="update")
        assert updated.version == 2
        history = store.versions("settings")
        assert tuple(revision.version for revision in history) == (1, 2)
        assert history[0].label == "create"
        assert history[1].label == "update"
        assert history[1].changes[0].field == "theme"
        assert store.is_valid()

    def test_require_missing(self) -> None:
        with pytest.raises(KeyError, match="Unknown document"):
            VaultStore().require("settings")

    def test_delete(self) -> None:
        store = VaultStore()
        store.put("settings", {"theme": "dark"})
        assert store.delete("settings", label="remove")
        assert store.get("settings") is None
        assert store.versions("settings")[-1].checksum == "deleted"
        assert store.is_valid()
        assert not store.delete("settings")

    def test_recreate_after_delete_has_contiguous_history(self) -> None:
        store = VaultStore()
        store.put("settings", {"theme": "dark"})
        store.delete("settings")
        recreated = store.put("settings", {"theme": "light"})
        assert recreated.version == 3
        assert tuple(rev.version for rev in store.versions("settings")) == (1, 2, 3)
        assert store.is_valid()

    def test_list_and_ids(self) -> None:
        store = VaultStore()
        store.put("zeta", {"v": 1})
        store.put("alpha", {"v": 2})
        assert store.ids() == ("alpha", "zeta")
        assert tuple(item.id for item in store.list()) == ("alpha", "zeta")

    def test_history_order(self) -> None:
        store = VaultStore()
        store.put("zeta", {"v": 1})
        store.put("alpha", {"v": 2})
        assert tuple(rev.document_id for rev in store.history()) == ("alpha", "zeta")

    def test_search(self) -> None:
        store = VaultStore()
        store.put("settings", {"theme": "dark"})
        store.put("creds", {"user": "admin"})
        assert tuple(item.id for item in store.search("settings")) == ("settings",)
        assert tuple(item.id for item in store.search("admin")) == ("creds",)
        assert store.search("") == ()
        assert store.search("missing") == ()

    def test_clear(self) -> None:
        store = VaultStore()
        store.put("settings", {"theme": "dark"})
        store.clear()
        assert len(store) == 0
        assert store.history() == ()


class TestVaultStoreTransactions:
    def test_commit_applies_staged_writes(self) -> None:
        store = VaultStore()
        store.begin("batch")
        assert store.in_transaction
        first = store.put("a", {"v": 1})
        second = store.put("b", {"v": 2})
        assert store.staged() == ("a", "b")
        assert store.get("a") is None
        applied = store.commit()
        assert applied == (first, second)
        assert store.get("a") == first
        assert not store.in_transaction
        assert store.staged() == ()

    def test_rollback_discards(self) -> None:
        store = VaultStore()
        store.put("a", {"v": 1})
        store.begin()
        store.put("a", {"v": 2})
        store.put("b", {"v": 3})
        assert store.rollback() == 2
        assert store.get("a").value("v") == 1
        assert store.get("b") is None
        assert len(store.history()) == 1

    def test_commit_staged_delete(self) -> None:
        store = VaultStore()
        store.put("a", {"v": 1})
        store.begin("remove")
        assert store.delete("a")
        assert store.staged() == ("a",)
        assert store.commit() == ()
        assert store.get("a") is None
        assert store.versions("a")[-1].label == "remove"

    def test_staged_delete_of_new_document_is_noop(self) -> None:
        store = VaultStore()
        store.begin()
        store.put("a", {"v": 1})
        store.delete("a")
        assert store.commit() == ()
        assert store.get("a") is None
        assert tuple(rev.version for rev in store.versions("a")) == (1, 2)

    def test_staged_update_uses_staged_base(self) -> None:
        store = VaultStore()
        store.put("a", {"v": 1})
        store.begin()
        store.put("a", {"v": 2})
        updated = store.put("a", {"v": 3})
        assert updated.version == 3
        store.commit()
        assert store.require("a").value("v") == 3
        assert tuple(rev.version for rev in store.versions("a")) == (1, 2, 3)

    def test_nested_begin_rejected(self) -> None:
        store = VaultStore()
        store.begin()
        with pytest.raises(IntegrityError, match="already open"):
            store.begin()

    def test_commit_without_transaction(self) -> None:
        with pytest.raises(IntegrityError, match="No transaction"):
            VaultStore().commit()

    def test_rollback_without_transaction(self) -> None:
        with pytest.raises(IntegrityError, match="No transaction"):
            VaultStore().rollback()

    def test_delete_unknown_in_transaction(self) -> None:
        store = VaultStore()
        store.begin()
        assert not store.delete("missing")

    def test_labels_recorded(self) -> None:
        store = VaultStore()
        store.begin("batch")
        store.put("a", {"v": 1})
        store.commit()
        assert store.versions("a")[0].label == "batch"


class TestVaultStoreIntegrity:
    def test_valid_store(self) -> None:
        store = VaultStore()
        store.put("a", {"v": 1})
        store.put("a", {"v": 2})
        assert store.integrity_check() == ()
        assert store.is_valid()

    def test_tampered_body_detected(self) -> None:
        store = VaultStore()
        store.put("a", {"v": 1})
        original = store.require("a")
        tampered = Document(id="a", version=1, body={"v": 2})
        object.__setattr__(tampered, "checksum", original.checksum)
        store._documents["a"] = tampered
        issues = store.integrity_check()
        assert any(issue.code == CODE_INVALID_CHECKSUM for issue in issues)
        assert store._documents["a"] != original

    def test_missing_history_detected(self) -> None:
        store = VaultStore()
        store.put("a", {"v": 1})
        store._history.clear()
        issues = store.integrity_check()
        assert any(issue.code == "missing_field" for issue in issues)

    def test_head_mismatch_detected(self) -> None:
        store = VaultStore()
        store.put("a", {"v": 1})
        store._history["a"] = (
            Revision("a", 1, compute_checksum({"v": 1})),
            Revision("a", 2, "deadbeef"),
        )
        issues = store.integrity_check()
        assert any(issue.code == CODE_INVALID_VALUE for issue in issues)

    def test_history_without_deletion_marker(self) -> None:
        store = VaultStore()
        store.put("a", {"v": 1})
        store._documents.clear()
        issues = store.integrity_check()
        assert any(issue.code == CODE_INVALID_VALUE for issue in issues)

    def test_snapshot_round_trip(self) -> None:
        store = VaultStore()
        store.put("a", {"v": 1})
        store.put("b", {"v": 2})
        store.put("a", {"v": 3})
        snapshot = store.snapshot()
        restored = VaultStore()
        restored.restore(snapshot)
        assert restored.list() == store.list()
        assert restored.history() == store.history()
        assert restored.is_valid()
        assert checksum_snapshot(snapshot) == snapshot["checksum"]

    def test_restore_rejects_invalid(self) -> None:
        with pytest.raises(IntegrityError, match="must be a mapping"):
            VaultStore().restore([])
        with pytest.raises(IntegrityError, match="must be sequences"):
            VaultStore().restore({"documents": 1, "history": 2})

    def test_restore_clears_transaction(self) -> None:
        store = VaultStore()
        store.begin()
        store.put("a", {"v": 1})
        store.restore(store.snapshot())
        assert not store.in_transaction


class TestStorageHelpers:
    def test_checksum_snapshot_missing(self) -> None:
        assert checksum_snapshot({}) == ""

    def test_validate_document_body(self) -> None:
        assert validate_document_body({"a": 1}).ok
        for body in ([], {}, {1: "x"}, {"a": float("inf")}):
            assert not validate_document_body(body).ok

    def test_validate_document_body_codes(self) -> None:
        report = validate_document_body([])
        assert any(issue.code == CODE_INVALID_TYPE for issue in report.issues)
        report = validate_document_body({})
        assert any(issue.code == CODE_INVALID_VALUE for issue in report.issues)

    def test_revisions_between(self) -> None:
        revisions = (
            Revision("a", 1, "x"),
            Revision("a", 2, "x"),
            Revision("a", 3, "x"),
        )
        assert tuple(rev.version for rev in revisions_between(revisions, 2, 3)) == (2, 3)
        assert revisions_between(revisions, 9, 10) == ()

    def test_render_checksum(self) -> None:
        assert render_checksum({"a": 1}) == compute_checksum({"a": 1})

    def test_document_refs(self) -> None:
        documents = [doc("b", x=1), doc("a", x=2)]
        assert document_refs(documents) == ("a@1", "b@1")

    def test_merge_bodies(self) -> None:
        assert merge_bodies({"a": 1}, {"b": 2}, {"a": 3}) == {"a": 3, "b": 2}
        assert merge_bodies() == {}

    def test_body_size_limit(self) -> None:
        with pytest.raises(ValueError, match="exceeds"):
            Document(id="large", version=1, body={"blob": "x" * 1_100_000})

    def test_nested_payload_validation(self) -> None:
        nested: dict[str, Any] = {"level": {"items": [{"name": "value"}]}}
        assert Document(id="nested", version=1, body=nested).verify()
