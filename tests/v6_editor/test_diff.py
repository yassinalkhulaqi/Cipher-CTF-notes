"""Tests for block-level document diffing."""

from __future__ import annotations

import pytest

from redscribe.v6.editor.diff import (
    added_blocks,
    change_at,
    changed_block_ids,
    changed_blocks,
    changed_fields,
    diff_documents,
    diff_is_empty,
    moved_blocks,
    removed_blocks,
    summarize_changes,
)
from redscribe.v6.editor.types import (
    Block,
    BlockDocument,
    BlockKind,
    ChangeKind,
    DocumentDiff,
    Inline,
)


def document(*blocks: Block) -> BlockDocument:
    return BlockDocument.of(blocks)


class TestChangedFields:
    def test_identical(self) -> None:
        block = Block.paragraph("b1", "x")
        assert changed_fields(block, block) == ()

    def test_each_field(self) -> None:
        base = Block.paragraph("b1", "x")
        assert changed_fields(base, base.with_inlines((Inline.text_token("y"),))) == ("inlines",)
        assert changed_fields(base, base.with_literal("z")) == ("literal",)
        assert changed_fields(base, base.with_kind(BlockKind.HEADING)) == (
            "kind",
            "attributes",
        )
        assert changed_fields(base, base.with_attributes({"level": 2})) == ("attributes",)


class TestDiffDocuments:
    def test_identical_documents(self) -> None:
        before = document(Block.paragraph("b1", "x"), Block.paragraph("b2", "y"))
        diff = diff_documents(before, before)
        assert diff.is_empty
        assert diff.counts() == {"added": 0, "removed": 0, "changed": 0, "moved": 0}

    def test_added_block(self) -> None:
        before = document(Block.paragraph("b1", "x"))
        after = document(Block.paragraph("b1", "x"), Block.paragraph("b2", "y"))
        diff = diff_documents(before, after)
        assert [change.kind for change in diff.changes] == [ChangeKind.ADDED]
        assert diff.changes[0].after_index == 1
        assert added_blocks(diff) == (Block.paragraph("b2", "y"),)

    def test_removed_block(self) -> None:
        before = document(Block.paragraph("b1", "x"), Block.paragraph("b2", "y"))
        after = document(Block.paragraph("b1", "x"))
        diff = diff_documents(before, after)
        assert [change.kind for change in diff.changes] == [ChangeKind.REMOVED]
        assert diff.changes[0].before_index == 1
        assert removed_blocks(diff)[0].id == "b2"

    def test_changed_block(self) -> None:
        before = document(Block.paragraph("b1", "x"))
        after = document(Block.paragraph("b1", "y"))
        diff = diff_documents(before, after)
        assert [change.kind for change in diff.changes] == [ChangeKind.CHANGED]
        assert diff.changes[0].fields == ("inlines",)
        assert changed_blocks(diff)[0].block_id == "b1"

    def test_moved_block(self) -> None:
        before = document(
            Block.paragraph("b1", "x"),
            Block.paragraph("b2", "y"),
            Block.paragraph("b3", "z"),
        )
        after = document(
            Block.paragraph("b3", "z"),
            Block.paragraph("b1", "x"),
            Block.paragraph("b2", "y"),
        )
        diff = diff_documents(before, after)
        moved = moved_blocks(diff)
        assert len(moved) == 1
        assert moved[0].block_id == "b3"
        assert (moved[0].before_index, moved[0].after_index) == (2, 0)
        assert diff.counts()["moved"] == 1

    def test_mixed_changes(self) -> None:
        before = document(
            Block.paragraph("b1", "x"),
            Block.paragraph("b2", "y"),
        )
        after = document(
            Block.paragraph("b1", "x"),
            Block.heading("b3", "new", 2),
        )
        diff = diff_documents(before, after)
        kinds = [change.kind for change in diff.changes]
        assert ChangeKind.ADDED in kinds
        assert ChangeKind.REMOVED in kinds

    def test_replace_range_classification(self) -> None:
        before = document(Block.paragraph("b1", "x"), Block.paragraph("b2", "y"))
        after = document(Block.paragraph("b2", "y"), Block.paragraph("b9", "z"))
        diff = diff_documents(before, after)
        kinds = {change.block_id: change.kind for change in diff.changes}
        assert kinds["b1"] == ChangeKind.REMOVED
        assert kinds["b9"] == ChangeKind.ADDED

    def test_empty_documents(self) -> None:
        assert diff_documents(BlockDocument(), BlockDocument()).is_empty

    def test_rejects_non_documents(self) -> None:
        with pytest.raises(TypeError):
            diff_documents("a", BlockDocument())  # type: ignore[arg-type]


class TestDiffHelpers:
    def _diff(self) -> DocumentDiff:
        before = document(Block.paragraph("b1", "x"), Block.paragraph("b2", "y"))
        after = document(
            Block.paragraph("b2", "changed"),
            Block.paragraph("b3", "z"),
        )
        return diff_documents(before, after)

    def test_changed_block_ids(self) -> None:
        ids = changed_block_ids(self._diff())
        assert "b2" in ids
        assert "b3" in ids

    def test_change_at(self) -> None:
        diff = self._diff()
        assert change_at(diff, "b3") is not None
        assert change_at(diff, "missing") is None

    def test_diff_is_empty(self) -> None:
        assert diff_is_empty(DocumentDiff())
        assert not diff_is_empty(self._diff())

    def test_summarize_changes(self) -> None:
        diff = self._diff()
        assert summarize_changes(diff.changes) == diff.summary()
        assert summarize_changes(()) == "no changes"

    def test_change_counts(self) -> None:
        diff = self._diff()
        counts = diff.counts()
        assert counts["removed"] == 1
        assert counts["changed"] + counts["added"] >= 1
