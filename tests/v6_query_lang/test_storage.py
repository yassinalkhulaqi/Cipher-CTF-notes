"""Tests for the saved-search store: ids, snapshots and integrity."""

from __future__ import annotations

import pytest

from redscribe.v6.query_lang.storage import QueryStore, QueryStoreError
from redscribe.v6.query_lang.types import MAX_HISTORY, MAX_SAVED_SEARCHES


def store_with(*names: str) -> QueryStore:
    store = QueryStore()
    for name in names:
        store.save(name, f"name = {name}")
    return store


class TestSavedSearches:
    def test_monotonic_ids(self) -> None:
        store = QueryStore()
        first = store.save("one", "a = 1")
        second = store.save("two", "a = 2")
        assert (first.id, second.id) == (1, 2)
        assert store.next_id == 3
        assert len(store) == 2
        assert 1 in store
        assert 3 not in store

    def test_ids_are_not_reused(self) -> None:
        store = store_with("one", "two")
        assert store.delete(1)
        assert not store.delete(1)
        third = store.save("three", "a = 3")
        assert third.id == 3

    def test_duplicate_names_rejected_case_insensitively(self) -> None:
        store = store_with("Web")
        with pytest.raises(QueryStoreError, match="already exists"):
            store.save("web", "a = 1")
        assert store.by_name("WEB") is not None

    def test_name_can_be_reused_after_delete(self) -> None:
        store = store_with("Web")
        store.delete(1)
        assert store.save("web", "a = 1").id == 2

    def test_capacity(self) -> None:
        store = QueryStore()
        for index in range(MAX_SAVED_SEARCHES):
            store.save(f"q{index}", "a = 1")
        with pytest.raises(QueryStoreError, match="At most"):
            store.save("overflow", "a = 1")

    def test_get_require_and_by_name(self) -> None:
        store = store_with("one")
        assert store.get(1) is not None
        assert store.get(9) is None
        assert store.require(1).name == "one"
        with pytest.raises(KeyError):
            store.require(9)
        assert store.by_name("  ONE ").id == 1  # type: ignore[union-attr]
        assert store.by_name("missing") is None

    def test_update(self) -> None:
        store = store_with("one", "two")
        updated = store.update(1, name="first", query="b = 2", pinned=True)
        assert updated.as_dict() == {
            "id": 1,
            "name": "first",
            "query": "b = 2",
            "pinned": True,
        }
        partial = store.update(1, pinned=False)
        assert partial.name == "first"
        assert not partial.pinned
        with pytest.raises(QueryStoreError):
            store.update(1, name="two")
        with pytest.raises(KeyError):
            store.update(9, name="x")

    def test_update_can_keep_own_name(self) -> None:
        store = store_with("one")
        assert store.update(1, name="ONE").name == "ONE"

    def test_toggle_pin(self) -> None:
        store = store_with("one")
        assert store.toggle_pin(1).pinned
        assert not store.toggle_pin(1).pinned
        with pytest.raises(KeyError):
            store.toggle_pin(2)

    def test_ordering(self) -> None:
        store = QueryStore()
        store.save("zeta", "a = 1")
        store.save("Alpha", "a = 2")
        store.save("beta", "a = 3", pinned=True)
        assert [entry.name for entry in store.list()] == ["zeta", "Alpha", "beta"]
        assert [entry.name for entry in store.ordered()] == ["beta", "Alpha", "zeta"]
        assert [entry.name for entry in store.ordered(pinned_first=False)] == [
            "zeta",
            "Alpha",
            "beta",
        ]
        assert [entry.name for entry in store.pinned()] == ["beta"]
        assert store.names() == ("zeta", "Alpha", "beta")


class TestVocabulary:
    def test_set_and_replace(self) -> None:
        store = QueryStore()
        assert store.set_vocabulary("tag", ["web", "Web", "crypto"]) == ("crypto", "Web", "web")
        assert store.set_vocabulary("tag", ["x"]) == ("x",)
        vocabulary = store.vocabulary()
        assert vocabulary.field_names() == ("tag",)
        assert vocabulary.values_for("TAG") == ("x",)

    def test_rejects_bad_field(self) -> None:
        with pytest.raises(QueryStoreError):
            QueryStore().set_vocabulary("bad field", ["x"])

    def test_rejects_too_many_values(self) -> None:
        with pytest.raises(QueryStoreError):
            QueryStore().set_vocabulary("tag", [f"v{index}" for index in range(501)])

    def test_capacity_and_removal(self) -> None:
        store = QueryStore()
        for index in range(64):
            store.set_vocabulary(f"f{index}", ["x"])
        with pytest.raises(QueryStoreError, match="At most"):
            store.set_vocabulary("overflow", ["x"])
        assert store.remove_vocabulary("f0")
        assert not store.remove_vocabulary("f0")
        assert store.set_vocabulary("overflow", ["x"]) == ("x",)


class TestHistory:
    def test_deduplicates_consecutive_entries(self) -> None:
        store = QueryStore()
        store.record_history("a = 1")
        store.record_history("a = 1")
        store.record_history("b = 2")
        store.record_history("a = 1")
        assert store.history() == ("a = 1", "b = 2", "a = 1")

    def test_ignores_blank(self) -> None:
        store = QueryStore()
        store.record_history("  ")
        assert store.history() == ()

    def test_bounded_and_recent(self) -> None:
        store = QueryStore()
        for index in range(MAX_HISTORY + 5):
            store.record_history(f"q{index}")
        history = store.history()
        assert len(history) == MAX_HISTORY
        assert history[0] == "q5"
        assert store.recent(2) == (f"q{MAX_HISTORY + 4}", f"q{MAX_HISTORY + 3}")
        assert store.recent(0) == ()
        with pytest.raises(QueryStoreError):
            store.recent(-1)

    def test_clear(self) -> None:
        store = QueryStore()
        store.record_history("a = 1")
        store.clear_history()
        assert store.history() == ()


class TestSnapshots:
    def _populated(self) -> QueryStore:
        store = QueryStore()
        store.save("one", "tag = web", pinned=True)
        store.save("two", "score > 2")
        store.set_vocabulary("tag", ["web", "crypto"])
        store.record_history("tag = web")
        return store

    def test_round_trip(self) -> None:
        store = self._populated()
        payload = store.snapshot()
        restored = QueryStore()
        restored.restore(payload)
        assert restored.snapshot() == payload
        assert restored.next_id == store.next_id
        assert restored.list() == store.list()
        assert restored.history() == store.history()
        assert restored.vocabulary().as_dict() == store.vocabulary().as_dict()

    def test_tampered_snapshot_rejected(self) -> None:
        payload = self._populated().snapshot()
        payload["next_id"] = 99
        with pytest.raises(QueryStoreError, match="checksum"):
            QueryStore().restore(payload)

    def test_accepts_snapshot_without_checksum(self) -> None:
        payload = dict(self._populated().snapshot())
        payload.pop("checksum")
        store = QueryStore()
        store.restore(payload)
        assert len(store) == 2

    def test_rejects_bad_next_id(self) -> None:
        with pytest.raises(QueryStoreError):
            QueryStore().restore({"next_id": 0})

    def test_rejects_bad_sections(self) -> None:
        with pytest.raises(QueryStoreError):
            QueryStore().restore({"saved": "nope"})  # type: ignore[dict-item]
        with pytest.raises(QueryStoreError):
            QueryStore().restore({"vocabulary": []})  # type: ignore[dict-item]
        with pytest.raises(QueryStoreError):
            QueryStore().restore({"history": "nope"})  # type: ignore[dict-item]
        with pytest.raises(QueryStoreError):
            QueryStore().restore([])  # type: ignore[arg-type]

    def test_rejects_duplicate_and_out_of_range_ids(self) -> None:
        entry = {"id": 1, "name": "one", "query": "a = 1"}
        with pytest.raises(QueryStoreError, match="Duplicate saved search id"):
            QueryStore().restore({"next_id": 3, "saved": [entry, entry]})
        with pytest.raises(QueryStoreError, match="below next_id"):
            QueryStore().restore({"next_id": 1, "saved": [entry]})

    def test_rejects_duplicate_names(self) -> None:
        saved = [
            {"id": 1, "name": "same", "query": "a = 1"},
            {"id": 2, "name": "SAME", "query": "a = 2"},
        ]
        with pytest.raises(QueryStoreError, match="Duplicate saved search name"):
            QueryStore().restore({"next_id": 3, "saved": saved})

    def test_rejects_bad_history(self) -> None:
        with pytest.raises(QueryStoreError):
            QueryStore().restore({"history": ["  "]})
        with pytest.raises(QueryStoreError):
            QueryStore().restore({"history": ["q"] * (MAX_HISTORY + 1)})


class TestIntegrity:
    def test_valid_store(self) -> None:
        store = QueryStore()
        assert store.integrity_check() == ()
        assert store.is_valid()
        store.save("one", "a = 1")
        store.set_vocabulary("tag", ["a", "b"])
        store.record_history("a = 1")
        assert store.integrity_check() == ()

    def test_invalid_vocabulary_order(self) -> None:
        store = QueryStore()
        store.restore({"vocabulary": {"tag": ["b", "a"]}})
        issues = store.integrity_check()
        assert issues[0].code == "invalid_vocabulary"
        assert not store.is_valid()

    def test_clear_resets(self) -> None:
        store = store_with("one")
        store.record_history("a = 1")
        store.set_vocabulary("tag", ["a"])
        store.clear()
        assert len(store) == 0
        assert store.next_id == 1
        assert store.history() == ()
        assert store.vocabulary().field_names() == ()
        assert store.is_valid()
