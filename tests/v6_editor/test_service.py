"""Tests for the editor service facade."""

from __future__ import annotations

import pytest

from redscribe.v6.editor.service import EditorError, EditorService
from redscribe.v6.editor.storage import SnapshotStore
from redscribe.v6.editor.types import (
    Block,
    BlockDocument,
    BlockKind,
    BlockOperation,
)


def service() -> EditorService:
    return EditorService(
        BlockDocument.of(
            [
                Block.paragraph("b1", "hello"),
                Block.paragraph("b2", "world"),
            ]
        )
    )


class TestConstruction:
    def test_defaults(self) -> None:
        empty = EditorService()
        assert empty.document == BlockDocument()
        assert empty.store.revisions() == ()
        assert empty.slash.get("code") is not None
        assert empty.can_undo is False
        assert empty.can_redo is False

    def test_uses_provided_store(self) -> None:
        store = SnapshotStore()
        editor = EditorService(store=store)
        assert editor.store is store

    def test_invalid_history_limit(self) -> None:
        with pytest.raises(EditorError, match="history_limit"):
            EditorService(history_limit=0)
        with pytest.raises(EditorError, match="history_limit"):
            EditorService(history_limit=True)  # type: ignore[arg-type]

    def test_invalid_document(self) -> None:
        with pytest.raises(EditorError, match="Duplicate block id"):
            EditorService(BlockDocument.of([Block.paragraph("b1"), Block.paragraph("b1")]))


class TestOperationsAndHistory:
    def test_apply_records_history(self) -> None:
        editor = service()
        result = editor.insert(0, Block.paragraph("b9", "new"))
        assert result.ok
        assert editor.document.ids() == ("b9", "b1", "b2")
        assert editor.can_undo
        assert editor.undo_depth() == 1
        assert editor.undo_labels() == ("insert",)

    def test_undo_redo(self) -> None:
        editor = service()
        editor.delete("b1")
        undone = editor.undo()
        assert undone is not None
        assert editor.document.ids() == ("b1", "b2")
        assert editor.can_redo
        redone = editor.redo()
        assert redone is not None
        assert editor.document.ids() == ("b2",)

    def test_undo_empty(self) -> None:
        assert service().undo() is None
        assert service().redo() is None

    def test_new_operation_clears_redo(self) -> None:
        editor = service()
        editor.delete("b1")
        editor.undo()
        assert editor.can_redo
        editor.delete("b2")
        assert not editor.can_redo

    def test_failed_operation_does_not_record(self) -> None:
        editor = service()
        result = editor.delete("zz")
        assert not result.ok
        assert not editor.can_undo

    def test_unsupported_operation_does_not_record(self) -> None:
        editor = service()
        result = editor.split("b1", 0)
        assert result.ok
        editor.undo()
        editor.transform("b1", BlockKind.DIVIDER)
        editor.undo()
        before = editor.undo_depth()
        table = Block(
            id="t1",
            kind=BlockKind.TABLE,
            attributes={"columns": ("a",), "rows": ()},
        )
        editor.insert(0, table)
        result = editor.split("t1", 0)
        assert not result.ok
        assert editor.undo_depth() == before + 1

    def test_history_limit_drops_oldest(self) -> None:
        editor = EditorService(history_limit=2)
        editor.insert(0, Block.paragraph("b1"))
        editor.insert(0, Block.paragraph("b2"))
        editor.insert(0, Block.paragraph("b3"))
        assert editor.undo_depth() == 2
        assert editor.undo_labels() == ("insert", "insert")

    def test_convenience_methods(self) -> None:
        editor = service()
        assert editor.merge("b1").ok
        assert editor.document.ids() == ("b1",)
        assert editor.set_text("b1", "changed").ok
        assert editor.transform("b1", "heading").ok
        assert editor.document.blocks[0].kind is BlockKind.HEADING

    def test_indent_requires_list(self) -> None:
        editor = service()
        assert not editor.indent("b1").ok

    def test_move(self) -> None:
        editor = service()
        assert editor.move("b1", 1).ok
        assert editor.document.ids() == ("b2", "b1")

    def test_apply_all_stops_at_failure(self) -> None:
        editor = service()
        result = editor.apply_all(
            [
                BlockOperation.delete("zz"),
                BlockOperation.delete("b1"),
            ],
            label="batch",
        )
        assert not result.ok
        assert editor.document.ids() == ("b1", "b2")

    def test_clear_history(self) -> None:
        editor = service()
        editor.delete("b1")
        editor.clear_history()
        assert not editor.can_undo
        assert not editor.can_redo

    def test_revision_is_monotonic(self) -> None:
        editor = service()
        editor.delete("b1")
        first = editor.revision
        editor.undo()
        editor.delete("b2")
        assert editor.revision > first


class TestAutosave:
    def test_first_autosave_is_changed(self) -> None:
        editor = service()
        receipt = editor.autosave("first")
        assert receipt.changed is True
        assert receipt.revision == 1
        assert editor.revision == 1

    def test_second_autosave_is_unchanged(self) -> None:
        editor = service()
        editor.autosave("first")
        receipt = editor.autosave("again")
        assert receipt.changed is False
        assert receipt.revision == 1

    def test_autosave_after_edit(self) -> None:
        editor = service()
        editor.autosave()
        editor.delete("b1")
        receipt = editor.autosave("after delete")
        assert receipt.changed is True
        assert receipt.revision == 2

    def test_restore(self) -> None:
        editor = service()
        editor.autosave()
        original = editor.document
        editor.delete("b1")
        editor.autosave()
        restored = editor.restore(1)
        assert restored.ids() == original.ids()
        assert editor.can_undo
        assert editor.undo_labels()[0] == "restore:1"

    def test_restore_unknown_revision(self) -> None:
        from redscribe.v6.editor.storage import SnapshotError

        with pytest.raises(SnapshotError):
            service().restore(99)

    def test_snapshots(self) -> None:
        editor = service()
        editor.autosave()
        editor.delete("b1")
        editor.autosave()
        assert [snapshot.revision for snapshot in editor.snapshots()] == [1, 2]


class TestDiff:
    def test_diff_since(self) -> None:
        editor = service()
        editor.autosave()
        editor.delete("b1")
        diff = editor.diff_since(1)
        assert diff.counts()["removed"] == 1

    def test_diff_last(self) -> None:
        editor = service()
        assert editor.diff_last().is_empty
        editor.autosave()
        editor.delete("b1")
        assert not editor.diff_last().is_empty

    def test_diff_between(self) -> None:
        editor = service()
        editor.autosave()
        editor.delete("b1")
        editor.autosave()
        assert editor.diff_between(1, 2).counts()["removed"] == 1


class TestMarkdownIntegration:
    def test_load_and_render(self) -> None:
        editor = EditorService()
        document = editor.load_markdown("# Title\n\nbody")
        assert document.blocks[0].kind is BlockKind.HEADING
        assert editor.render_markdown() == "# Title\n\nbody"

    def test_load_records_history(self) -> None:
        editor = service()
        editor.load_markdown("plain")
        assert editor.can_undo
        assert editor.undo_labels() == ("load",)

    def test_load_invalid_raises(self) -> None:
        editor = service()
        with pytest.raises(EditorError, match="Duplicate block id"):
            editor.load(BlockDocument.of([Block.paragraph("b1"), Block.paragraph("b1")]))


class TestRegistryAndHealth:
    def test_slash_search(self) -> None:
        editor = service()
        matches = editor.slash_search("code")
        assert matches[0].command.id == "code"
        assert editor.slash_command("code") is not None
        assert editor.slash_command("missing") is None

    def test_slash_category(self) -> None:
        matches = service().slash_search("", category="lists")
        assert matches
        assert all(match.command.category == "lists" for match in matches)

    def test_validate(self) -> None:
        assert service().validate().ok

    def test_health(self) -> None:
        editor = service()
        editor.autosave()
        health = editor.health()
        assert health["blocks"] == 2
        assert health["snapshots"] == 1
        assert health["valid"] is True
        assert health["checksum"] == editor.document.checksum()

    def test_state(self) -> None:
        editor = service()
        editor.delete("b1")
        state = editor.state()
        assert state["can_undo"] is True
        assert state["can_redo"] is False
        assert state["undo_labels"] == ["delete"]
        assert isinstance(state["document"], dict)
        assert editor.snapshot_state()["blocks"]
