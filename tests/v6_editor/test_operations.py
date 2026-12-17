"""Tests for the block operation engine."""

from __future__ import annotations

from redscribe.v6.editor.operations import (
    apply_operation,
    apply_operations,
    convert_block,
    delete_block,
    insert_block,
    merge_blocks,
    move_block,
    split_block,
    transform_block,
)
from redscribe.v6.editor.types import (
    Block,
    BlockDocument,
    BlockKind,
    BlockOperation,
    Inline,
)


def document() -> BlockDocument:
    return BlockDocument.of(
        [
            Block.paragraph("b1", "hello"),
            Block.paragraph("b2", "world"),
            Block.paragraph("b3", "tail"),
        ]
    )


class TestInsert:
    def test_insert_at_index(self) -> None:
        result = apply_operation(document(), BlockOperation.insert(1, Block.paragraph("b9", "new")))
        assert result.ok
        assert result.changed
        assert result.document.ids() == ("b1", "b9", "b2", "b3")
        assert result.document.revision == 1

    def test_insert_appends_with_negative_index(self) -> None:
        result = insert_block(document(), Block.paragraph("b9", "new"), -1)
        assert result.document.ids()[-1] == "b9"

    def test_insert_clamps_index(self) -> None:
        result = insert_block(document(), Block.paragraph("b9", "new"), 99)
        assert result.document.ids()[-1] == "b9"

    def test_insert_requires_block(self) -> None:
        result = apply_operation(document(), BlockOperation(kind="insert", index=0))
        assert not result.ok
        assert not result.changed
        assert result.issues[0].code == "invalid_operation"

    def test_insert_rejects_duplicate_id(self) -> None:
        result = insert_block(document(), Block.paragraph("b2", "dup"), 0)
        assert not result.ok
        assert result.issues[0].code == "duplicate_id"


class TestSplit:
    def test_split_paragraph(self) -> None:
        block = Block(
            id="b1",
            kind=BlockKind.PARAGRAPH,
            inlines=(
                Inline.text_token("a"),
                Inline.text_token("b"),
                Inline.text_token("c"),
            ),
        )
        result = split_block(BlockDocument.of([block]), "b1", 1)
        assert result.ok
        left, right = result.document.blocks
        assert left.text == "a"
        assert right.text == "bc"
        assert right.id == "b2"

    def test_split_clamps_offset(self) -> None:
        result = split_block(document(), "b1", 99)
        assert result.document.blocks[0].text == "hello"
        assert result.document.blocks[1].text == ""

    def test_split_code_by_characters(self) -> None:
        block = Block.code("b1", "abcdef")
        result = split_block(BlockDocument.of([block]), "b1", 2)
        assert result.document.blocks[0].literal == "ab"
        assert result.document.blocks[1].literal == "cdef"
        assert result.document.blocks[1].kind is BlockKind.CODE

    def test_split_table_unsupported(self) -> None:
        block = Block(
            id="t1",
            kind=BlockKind.TABLE,
            attributes={"columns": ("a",), "rows": ()},
        )
        result = split_block(BlockDocument.of([block]), "t1", 0)
        assert not result.ok
        assert result.issues[0].code == "unsupported_operation"

    def test_split_unknown_block(self) -> None:
        result = split_block(document(), "zz", 0)
        assert result.issues[0].code == "invalid_id"


class TestMerge:
    def test_merge_rich_blocks(self) -> None:
        result = merge_blocks(document(), "b1")
        assert result.ok
        assert result.document.ids() == ("b1", "b3")
        assert result.document.blocks[0].text == "helloworld"

    def test_merge_code_blocks(self) -> None:
        first = Block.code("b1", "a")
        second = Block.code("b2", "b")
        result = merge_blocks(BlockDocument.of([first, second]), "b1")
        assert result.document.blocks[0].literal == "a\nb"

    def test_merge_empty_code(self) -> None:
        first = Block.code("b1", "")
        second = Block.code("b2", "b")
        merged = merge_blocks(BlockDocument.of([first, second]), "b1")
        assert merged.document.blocks[0].literal == "b"

    def test_merge_heading_into_paragraph_keeps_left_kind(self) -> None:
        heading = Block.heading("b1", "title", 2)
        paragraph = Block.paragraph("b2", "body")
        result = merge_blocks(BlockDocument.of([heading, paragraph]), "b1")
        assert result.document.blocks[0].kind is BlockKind.HEADING
        assert result.document.blocks[0].attribute("level") == 2
        assert result.document.blocks[0].text == "titlebody"

    def test_merge_last_block_fails(self) -> None:
        result = merge_blocks(document(), "b3")
        assert not result.ok
        assert result.issues[0].code == "invalid_operation"

    def test_merge_incompatible_kinds(self) -> None:
        code = Block.code("b1", "x")
        paragraph = Block.paragraph("b2", "y")
        result = merge_blocks(BlockDocument.of([code, paragraph]), "b1")
        assert not result.ok
        assert result.issues[0].code == "unsupported_operation"


class TestMove:
    def test_move_forward(self) -> None:
        result = move_block(document(), "b1", 2)
        assert result.document.ids() == ("b2", "b3", "b1")

    def test_move_backward(self) -> None:
        result = move_block(document(), "b3", 0)
        assert result.document.ids() == ("b3", "b1", "b2")

    def test_move_same_position_is_unchanged(self) -> None:
        result = move_block(document(), "b2", 1)
        assert result.changed is False
        assert result.document.revision == 0

    def test_move_clamps(self) -> None:
        result = move_block(document(), "b1", 99)
        assert result.document.ids() == ("b2", "b3", "b1")


class TestIndent:
    def test_indent_and_outdent(self) -> None:
        item = Block(
            id="b1",
            kind=BlockKind.LIST_ITEM,
            attributes={"ordered": False, "checked": None, "indent": 0},
        )
        document_with_item = BlockDocument.of([item])
        indented = apply_operation(document_with_item, BlockOperation.indent("b1", 2))
        assert indented.document.blocks[0].attribute("indent") == 2
        outdented = apply_operation(indented.document, BlockOperation.indent("b1", -1))
        assert outdented.document.blocks[0].attribute("indent") == 1

    def test_indent_clamps_to_maximum(self) -> None:
        item = Block(
            id="b1",
            kind=BlockKind.LIST_ITEM,
            attributes={"ordered": False, "checked": None, "indent": 8},
        )
        result = apply_operation(BlockDocument.of([item]), BlockOperation.indent("b1"))
        assert result.changed is False
        assert result.document.blocks[0].attribute("indent") == 8

    def test_outdent_at_zero_is_unchanged(self) -> None:
        item = Block(
            id="b1",
            kind=BlockKind.LIST_ITEM,
            attributes={"ordered": False, "checked": None, "indent": 0},
        )
        result = apply_operation(BlockDocument.of([item]), BlockOperation.indent("b1", -1))
        assert result.changed is False

    def test_indent_rejects_non_list(self) -> None:
        result = apply_operation(document(), BlockOperation.indent("b1"))
        assert not result.ok
        assert result.issues[0].code == "unsupported_operation"


class TestTransform:
    def test_paragraph_to_heading(self) -> None:
        result = transform_block(document(), "b1", BlockKind.HEADING)
        block = result.document.blocks[0]
        assert block.kind is BlockKind.HEADING
        assert block.attribute("level") == 1
        assert block.text == "hello"

    def test_paragraph_to_code(self) -> None:
        block = Block(
            id="b1",
            kind=BlockKind.PARAGRAPH,
            inlines=(Inline.text_token("x = 1"),),
        )
        result = transform_block(BlockDocument.of([block]), "b1", BlockKind.CODE)
        assert result.document.blocks[0].literal == "x = 1"
        assert result.document.blocks[0].inlines == ()

    def test_code_to_paragraph(self) -> None:
        result = transform_block(BlockDocument.of([Block.code("b1", "x = 1")]), "b1", "paragraph")
        assert result.document.blocks[0].text == "x = 1"

    def test_to_table_builds_single_column(self) -> None:
        result = transform_block(BlockDocument.of([Block.code("b1", "a\nb")]), "b1", "table")
        block = result.document.blocks[0]
        assert block.attribute("columns") == ("Text",)
        assert block.attribute("rows") == (("a",), ("b",))

    def test_to_divider_drops_content(self) -> None:
        result = transform_block(document(), "b1", "divider")
        block = result.document.blocks[0]
        assert block.kind is BlockKind.DIVIDER
        assert block.inlines == ()

    def test_same_kind_is_unchanged(self) -> None:
        result = transform_block(document(), "b1", "paragraph")
        assert result.changed is False

    def test_requires_target(self) -> None:
        result = apply_operation(document(), BlockOperation(kind="transform", block_id="b1"))
        assert not result.ok

    def test_convert_block_merges_attributes(self) -> None:
        block = Block.paragraph("b1", "x")
        converted = convert_block(block, BlockKind.HEADING, {"level": 4})
        assert converted.attribute("level") == 4


class TestDelete:
    def test_delete_middle(self) -> None:
        result = delete_block(document(), "b2")
        assert result.document.ids() == ("b1", "b3")

    def test_delete_last_block_leaves_paragraph(self) -> None:
        result = delete_block(BlockDocument.of([Block.paragraph("b1", "only")]), "b1")
        assert len(result.document.blocks) == 1
        assert result.document.blocks[0].kind is BlockKind.PARAGRAPH
        assert result.document.blocks[0].id == "b2"
        assert result.document.blocks[0].is_empty

    def test_delete_unknown(self) -> None:
        result = delete_block(document(), "zz")
        assert not result.ok


class TestSetText:
    def test_set_rich_text(self) -> None:
        result = apply_operation(document(), BlockOperation.set_text("b1", "**new**"))
        assert result.document.blocks[0].inlines[0].kind.value == "bold"

    def test_set_code_text(self) -> None:
        result = apply_operation(
            BlockDocument.of([Block.code("b1", "old")]),
            BlockOperation.set_text("b1", "new"),
        )
        assert result.document.blocks[0].literal == "new"

    def test_identical_text_is_unchanged(self) -> None:
        result = apply_operation(document(), BlockOperation.set_text("b1", "hello"))
        assert result.changed is False
        assert result.document.revision == 0

    def test_set_text_on_table_unsupported(self) -> None:
        block = Block(
            id="t1",
            kind=BlockKind.TABLE,
            attributes={"columns": ("a",), "rows": ()},
        )
        result = apply_operation(
            BlockDocument.of([block]),
            BlockOperation.set_text("t1", "x"),
        )
        assert not result.ok
        assert result.issues[0].code == "unsupported_operation"


class TestFold:
    def test_apply_operations(self) -> None:
        operations = [
            BlockOperation.insert(0, Block.paragraph("b9", "first")),
            BlockOperation.delete("b2"),
        ]
        result = apply_operations(document(), operations)
        assert result.document.ids() == ("b9", "b1", "b3")
        assert result.changed

    def test_apply_operations_stops_on_failure(self) -> None:
        operations = [
            BlockOperation.delete("zz"),
            BlockOperation.delete("b1"),
        ]
        result = apply_operations(document(), operations)
        assert not result.ok
        assert result.document == document()

    def test_empty_operation_list(self) -> None:
        result = apply_operations(document(), [])
        assert result.document == document()
        assert result.changed is False

    def test_rejects_non_document(self) -> None:
        import pytest

        with pytest.raises(TypeError, match="BlockDocument"):
            apply_operation("nope", BlockOperation.delete("b1"))  # type: ignore[arg-type]
