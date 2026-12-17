"""Tests for the revisioned macro store."""

from __future__ import annotations

import json
from dataclasses import FrozenInstanceError

import pytest

from redscribe.v6.automation_cli.storage import (
    OP_DELETE,
    OP_PUT,
    MacroRevision,
    MacroStore,
    MacroStoreError,
    macro_from_dict,
)
from redscribe.v6.automation_cli.types import MacroDefinition, MacroVariable


def macro(name: str = "triage", step: str = "note.list") -> MacroDefinition:
    return MacroDefinition(
        name=name,
        summary=f"Macro {name}",
        steps=(step,),
        variables=(MacroVariable(name="target", default="note-0001"),),
    )


class TestStoreCore:
    def test_empty(self) -> None:
        store = MacroStore()
        assert store.revision == 0
        assert store.all() == ()
        assert store.names() == ()
        assert len(store) == 0
        assert store.get("x") is None

    def test_put_records_revision(self) -> None:
        store = MacroStore()
        revision = store.put(macro())
        assert revision.revision == 1
        assert revision.op == OP_PUT
        assert revision.macro is not None
        assert store.revision == 1
        assert store.get("triage") == macro()
        assert store.names() == ("triage",)

    def test_put_replaces_and_versions(self) -> None:
        store = MacroStore()
        store.put(macro(step="note.list"))
        second = store.put(macro(step="note.show x"))
        assert second.revision == 2
        assert len(store) == 1
        assert store.get("triage").steps == ("note.show x",)  # type: ignore[union-attr]

    def test_delete(self) -> None:
        store = MacroStore()
        store.put(macro())
        revision = store.delete("triage")
        assert revision is not None
        assert revision.op == OP_DELETE
        assert revision.macro is None
        assert store.get("triage") is None
        assert store.delete("triage") is None
        assert store.revision == 2

    def test_require(self) -> None:
        store = MacroStore()
        store.put(macro())
        assert store.require("triage").name == "triage"
        with pytest.raises(MacroStoreError, match="Unknown macro") as caught:
            store.require("ghost")
        assert caught.value.code == "not_found"
        assert caught.value.issues[0].code == "not_found"

    def test_rejects_non_macro(self) -> None:
        with pytest.raises(MacroStoreError, match="Only MacroDefinition"):
            MacroStore().put("nope")  # type: ignore[arg-type]

    def test_initial_macros(self) -> None:
        store = MacroStore({"b": macro("b"), "a": macro("a")})
        assert store.names() == ("a", "b")
        assert store.revision == 2

    def test_history(self) -> None:
        store = MacroStore()
        store.put(macro())
        store.put(macro(step="note.show x"))
        store.delete("triage")
        assert len(store.history()) == 3
        assert len(store.history("triage")) == 3
        assert store.history("ghost") == ()

    def test_as_mapping_is_copy(self) -> None:
        store = MacroStore({"a": macro("a")})
        mapping = store.as_mapping()
        mapping.clear()
        assert store.names() == ("a",)

    def test_revision_frozen(self) -> None:
        revision = MacroStore().put(macro())
        with pytest.raises(FrozenInstanceError):
            revision.name = "x"  # type: ignore[misc]
        assert revision.as_dict()["op"] == OP_PUT


class TestSerialization:
    def test_snapshot_shape(self) -> None:
        store = MacroStore({"a": macro("a")})
        snapshot = store.snapshot()
        assert snapshot["version"] == "6.0"
        assert snapshot["revision"] == 1
        assert len(snapshot["macros"]) == 1  # type: ignore[arg-type]
        assert len(str(snapshot["checksum"])) == 64

    def test_round_trip(self) -> None:
        store = MacroStore({"a": macro("a"), "b": macro("b")})
        restored = MacroStore()
        count = restored.restore(store.snapshot())
        assert count == 2
        assert restored.as_mapping() == store.as_mapping()
        assert restored.revision == store.revision

    def test_encode_decode(self) -> None:
        store = MacroStore({"a": macro("a")})
        encoded = store.encode()
        assert encoded == json.dumps(json.loads(encoded), sort_keys=True, separators=(",", ":"))
        decoded = MacroStore.decode(encoded)
        assert decoded.as_mapping() == store.as_mapping()

    def test_decode_without_restore(self) -> None:
        decoded = MacroStore.decode(MacroStore({"a": macro("a")}).encode(), restore=False)
        assert decoded.all() == ()

    def test_restore_checksum_mismatch(self) -> None:
        snapshot = MacroStore({"a": macro("a")}).snapshot()
        snapshot["revision"] = 999
        with pytest.raises(MacroStoreError, match="checksum") as caught:
            MacroStore().restore(snapshot)
        assert caught.value.code == "invalid_checksum"

    def test_restore_requires_mapping(self) -> None:
        with pytest.raises(MacroStoreError, match="must be a mapping"):
            MacroStore().restore([])

    def test_restore_bad_revision(self) -> None:
        from redscribe.v6.automation_cli.types import checksum

        payload = {"version": "6.0", "revision": -1, "macros": []}
        with pytest.raises(MacroStoreError, match="revision"):
            MacroStore().restore({**payload, "checksum": checksum(payload)})

    def test_restore_bad_macros(self) -> None:
        from redscribe.v6.automation_cli.types import checksum

        payload = {"version": "6.0", "revision": 0, "macros": "nope"}
        with pytest.raises(MacroStoreError, match="macros"):
            MacroStore().restore({**payload, "checksum": checksum(payload)})

    def test_restore_duplicate_macro(self) -> None:
        from redscribe.v6.automation_cli.types import checksum

        entry = macro("a").as_dict()
        payload = {"version": "6.0", "revision": 1, "macros": [entry, entry]}
        with pytest.raises(MacroStoreError, match="Duplicate macro"):
            MacroStore().restore({**payload, "checksum": checksum(payload)})

    def test_decode_invalid_json(self) -> None:
        with pytest.raises(MacroStoreError, match="Invalid store JSON"):
            MacroStore.decode("{nope")

    def test_decode_non_string(self) -> None:
        with pytest.raises(MacroStoreError, match="must be a string"):
            MacroStore.decode(None)  # type: ignore[arg-type]

    def test_as_dict(self) -> None:
        store = MacroStore({"a": macro("a")})
        assert store.as_dict() == store.snapshot()


class TestMacroFromDict:
    def test_valid(self) -> None:
        raw = macro().as_dict()
        assert macro_from_dict(raw) == macro()

    def test_minimal(self) -> None:
        parsed = macro_from_dict({"name": "m", "summary": "M", "steps": ["note.list"]})
        assert parsed.variables == ()

    def test_not_mapping(self) -> None:
        with pytest.raises(MacroStoreError, match="must be a mapping"):
            macro_from_dict([])

    def test_variables_not_list(self) -> None:
        with pytest.raises(MacroStoreError, match="variables must be a list"):
            macro_from_dict({"name": "m", "summary": "M", "steps": [], "variables": "x"})

    def test_variable_not_mapping(self) -> None:
        with pytest.raises(MacroStoreError, match="variable must be a mapping"):
            macro_from_dict({"name": "m", "summary": "M", "steps": [], "variables": [1]})

    def test_steps_not_list(self) -> None:
        with pytest.raises(MacroStoreError, match="steps must be a list"):
            macro_from_dict({"name": "m", "summary": "M", "steps": "note.list"})

    def test_invalid_definition(self) -> None:
        with pytest.raises(MacroStoreError, match="at least one step"):
            macro_from_dict({"name": "m", "summary": "M", "steps": []})

    def test_non_string_default_ignored(self) -> None:
        parsed = macro_from_dict(
            {
                "name": "m",
                "summary": "M",
                "steps": ["note.list"],
                "variables": [{"name": "x", "default": 3}],
            }
        )
        assert parsed.variables[0].default is None

    def test_revision_dict(self) -> None:
        revision = MacroRevision(revision=1, name="a", op=OP_PUT, checksum="x", macro=macro("a"))
        payload = revision.as_dict()
        assert payload["name"] == "a"
        assert payload["macro"] is not None
        tombstone = MacroRevision(revision=2, name="a", op=OP_DELETE, checksum="y")
        assert tombstone.as_dict()["macro"] is None
