"""Tests for the revisioned report studio store."""

from __future__ import annotations

import pytest

from redscribe.v6.report_studio.storage import (
    RECORD_KINDS,
    SNAPSHOT_VERSION,
    RecordEntry,
    ReportStore,
    StoreIntegrityError,
    payload_checksum,
)
from redscribe.v6.report_studio.types import ReportDocument, ReportTemplate


def template_payload(name: str = "Template") -> dict[str, object]:
    return ReportTemplate(id="tpl", name=name).as_dict()


def document_payload() -> dict[str, object]:
    return ReportDocument(id="doc-1", title="Report", template_id="blank-report").as_dict()


class TestPayloadChecksum:
    def test_deterministic(self) -> None:
        assert payload_checksum({"b": 1, "a": 2}) == payload_checksum({"a": 2, "b": 1})
        assert len(payload_checksum([])) == 64

    def test_record_kinds(self) -> None:
        assert RECORD_KINDS == ("template", "document")


class TestRecordEntry:
    def test_roundtrip_and_verification(self) -> None:
        entry = RecordEntry(
            kind="template",
            id="tpl",
            revision=1,
            sequence=1,
            checksum=payload_checksum(template_payload()),
            payload=template_payload(),
        )
        assert entry.verified()
        assert entry.key == ("template", "tpl")
        assert RecordEntry.from_dict(entry.as_dict()) == entry
        assert not RecordEntry(
            kind="template",
            id="tpl",
            revision=1,
            sequence=1,
            checksum="0" * 64,
            payload=template_payload(),
        ).verified()

    @pytest.mark.parametrize(
        "overrides",
        [
            {"kind": "other"},
            {"id": ""},
            {"revision": 0},
            {"sequence": 0},
            {"checksum": "short"},
            {"payload": []},
        ],
    )
    def test_rejects_invalid_fields(self, overrides: dict[str, object]) -> None:
        values: dict[str, object] = {
            "kind": "template",
            "id": "tpl",
            "revision": 1,
            "sequence": 1,
            "checksum": payload_checksum({}),
            "payload": {},
            **overrides,
        }
        with pytest.raises(ValueError):
            RecordEntry(**values)  # type: ignore[arg-type]


class TestReportStore:
    def test_put_and_get(self) -> None:
        store = ReportStore()
        assert len(store) == 0
        entry = store.put("template", "tpl", template_payload())
        assert entry.revision == 1
        assert entry.sequence == 1
        assert store.sequence == 1
        assert store.get("template", "tpl") == entry
        assert store.get("template", "missing") is None
        assert store.require("template", "tpl") == entry
        with pytest.raises(KeyError):
            store.require("template", "missing")
        assert store.ids("template") == ("tpl",)
        assert store.entries("template") == (entry,)

    def test_revisions_and_history(self) -> None:
        store = ReportStore()
        first = store.put("template", "tpl", template_payload("One"))
        second = store.put("template", "tpl", template_payload("Two"))
        third = store.put("document", "doc-1", document_payload())
        assert (first.revision, second.revision, third.revision) == (1, 2, 1)
        assert store.revisions("template", "tpl") == (first, second)
        assert store.history(kind="template") == (first, second)
        assert store.history(record_id="doc-1") == (third,)
        assert store.history_size == 3
        assert store.stats()["revisions"] == 3

    def test_remove_keeps_history(self) -> None:
        store = ReportStore()
        entry = store.put("template", "tpl", template_payload())
        assert store.remove("template", "tpl")
        assert not store.remove("template", "tpl")
        assert store.get("template", "tpl") is None
        assert store.history() == (entry,)

    def test_sorted_ids(self) -> None:
        store = ReportStore()
        for name in ("b", "a", "c"):
            store.put("template", name, {"id": name})
        assert store.ids("template") == ("a", "b", "c")
        assert [entry.id for entry in store.entries("template")] == ["a", "b", "c"]

    def test_unknown_kind(self) -> None:
        store = ReportStore()
        with pytest.raises(ValueError, match="Unknown record kind"):
            store.put("theme", "x", {})
        with pytest.raises(ValueError, match="Unknown record kind"):
            store.get("theme", "x")
        with pytest.raises(ValueError, match="Unknown record kind"):
            store.ids("theme")

    def test_snapshot_restore_roundtrip(self) -> None:
        store = ReportStore()
        store.put("template", "tpl", template_payload())
        store.put("document", "doc-1", document_payload())
        snapshot = store.snapshot()
        assert snapshot["version"] == SNAPSHOT_VERSION
        assert snapshot["sequence"] == 2
        restored = ReportStore()
        restored.restore(snapshot)
        assert restored.ids("template") == ("tpl",)
        assert restored.ids("document") == ("doc-1",)
        assert restored.history_size == 2
        assert restored.sequence == 2
        assert restored.snapshot() == snapshot

    def test_snapshot_is_canonical_json(self) -> None:
        from redscribe.v6.report_studio.types import canonical_json

        store = ReportStore()
        store.put("template", "tpl", template_payload())
        assert canonical_json(store.snapshot()) == canonical_json(store.snapshot())

    def test_restore_rejects_tampered_payload(self) -> None:
        store = ReportStore()
        store.put("template", "tpl", template_payload())
        snapshot = store.snapshot()
        entries = snapshot["entries"]
        assert isinstance(entries, list)
        entries[0]["payload"] = template_payload("Tampered")
        with pytest.raises(StoreIntegrityError, match="Checksum mismatch"):
            ReportStore().restore(snapshot)

    def test_restore_rejects_invalid_snapshot(self) -> None:
        with pytest.raises(StoreIntegrityError):
            ReportStore().restore({"version": 1})

    def test_integrity_check_clean(self) -> None:
        store = ReportStore()
        store.put("template", "tpl", template_payload())
        store.put("template", "tpl", template_payload())
        assert store.integrity_check() == ()

    def test_integrity_check_detects_reordering(self) -> None:
        store = ReportStore()
        store.put("template", "tpl", template_payload())
        store.put("document", "doc-1", document_payload())
        snapshot = store.snapshot()
        history = snapshot["history"]
        assert isinstance(history, list)
        history.reverse()
        restored = ReportStore()
        restored.restore(snapshot)
        problems = restored.integrity_check()
        assert any("Out-of-order" in problem for problem in problems)

    def test_clear(self) -> None:
        store = ReportStore()
        store.put("template", "tpl", template_payload())
        store.clear()
        assert len(store) == 0
        assert store.sequence == 0
        assert store.history_size == 0
