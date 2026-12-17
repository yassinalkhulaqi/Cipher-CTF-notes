"""Tests for the canonical Markdown codec."""

from __future__ import annotations

import pytest

from redscribe.v6.editor.markdown import (
    MarkdownError,
    block_plain_text,
    code_fence,
    default_document,
    document_from_markdown,
    document_to_markdown,
    inline_markdown,
    inline_plain,
    markdown_blocks,
    normalize_document,
    parse_markdown,
    render_block,
    render_markdown,
    split_table_row,
)
from redscribe.v6.editor.types import Block, BlockDocument, BlockKind, Inline


class TestParseBlocks:
    def test_heading_levels(self) -> None:
        document = parse_markdown("# one\n\n## two\n\n###### six\n")
        levels = [block.attribute("level") for block in document.blocks]
        assert levels == [1, 2, 6]
        assert all(block.kind is BlockKind.HEADING for block in document.blocks)

    def test_heading_requires_space(self) -> None:
        document = parse_markdown("#hashtag\n")
        assert document.blocks[0].kind is BlockKind.PARAGRAPH
        assert document.blocks[0].text == "#hashtag"

    def test_paragraph_joins_lines(self) -> None:
        document = parse_markdown("a\nb\nc\n")
        assert len(document.blocks) == 1
        assert document.blocks[0].text == "a b c"

    def test_blank_lines_split_paragraphs(self) -> None:
        document = parse_markdown("a\n\nb\n")
        assert [block.text for block in document.blocks] == ["a", "b"]

    def test_bullet_list(self) -> None:
        document = parse_markdown("- a\n* b\n+ c\n")
        assert all(block.kind is BlockKind.LIST_ITEM for block in document.blocks)
        assert [block.attribute("ordered") for block in document.blocks] == [
            False,
            False,
            False,
        ]

    def test_ordered_list(self) -> None:
        document = parse_markdown("1. a\n2) b\n")
        assert [block.attribute("ordered") for block in document.blocks] == [True, True]

    def test_task_list(self) -> None:
        document = parse_markdown("- [x] done\n- [ ] todo\n- plain\n")
        assert [block.attribute("checked") for block in document.blocks] == [
            True,
            False,
            None,
        ]

    def test_list_indent(self) -> None:
        document = parse_markdown("- a\n  - b\n    - c\n")
        assert [block.attribute("indent") for block in document.blocks] == [0, 1, 2]

    def test_code_fence_with_language(self) -> None:
        document = parse_markdown("```python\nx = 1\ny = 2\n```\n")
        block = document.blocks[0]
        assert block.kind is BlockKind.CODE
        assert block.attribute("language") == "python"
        assert block.literal == "x = 1\ny = 2"

    def test_code_fence_preserves_blank_lines(self) -> None:
        document = parse_markdown("```\na\n\nb\n```\n")
        assert document.blocks[0].literal == "a\n\nb"

    def test_unclosed_fence_consumes_rest(self) -> None:
        document = parse_markdown("```\na\nb\n")
        assert document.blocks[0].literal == "a\nb"

    def test_quote_merges_lines(self) -> None:
        document = parse_markdown("> one\n> two\n")
        block = document.blocks[0]
        assert block.kind is BlockKind.QUOTE
        assert block.text == "one two"

    @pytest.mark.parametrize(
        ("marker", "tone"),
        [
            ("[!NOTE]", "note"),
            ("[!tip]", "tip"),
            ("[!IMPORTANT]", "important"),
            ("[!WARNING]", "warning"),
            ("[!CAUTION]", "caution"),
        ],
    )
    def test_callout_tones(self, marker: str, tone: str) -> None:
        document = parse_markdown(f"> {marker}\n> body\n")
        block = document.blocks[0]
        assert block.kind is BlockKind.CALLOUT
        assert block.attribute("tone") == tone
        assert block.text == "body"

    def test_table(self) -> None:
        document = parse_markdown("| a | b |\n| --- | --- |\n| 1 | 2 |\n")
        block = document.blocks[0]
        assert block.kind is BlockKind.TABLE
        assert block.attribute("columns") == ("a", "b")
        assert block.attribute("rows") == (("1", "2"),)

    def test_table_rows_are_resized(self) -> None:
        document = parse_markdown("| a | b |\n| --- | --- |\n| 1 |\n| 1 | 2 | 3 |\n")
        assert document.blocks[0].attribute("rows") == (("1", ""), ("1", "2"))

    def test_table_without_separator_is_paragraph(self) -> None:
        document = parse_markdown("| a | b |\nplain\n")
        assert document.blocks[0].kind is BlockKind.PARAGRAPH

    def test_divider(self) -> None:
        document = parse_markdown("---\n\n***\n\n___\n")
        assert all(block.kind is BlockKind.DIVIDER for block in document.blocks)
        assert len(document.blocks) == 3

    def test_ids_are_sequential(self) -> None:
        document = parse_markdown("# a\n\nb\n\n- c\n")
        assert document.ids() == ("b1", "b2", "b3")

    def test_custom_prefix(self) -> None:
        document = parse_markdown("# a\n\nb\n", id_prefix="x")
        assert document.ids() == ("x1", "x2")

    def test_title_and_revision(self) -> None:
        document = parse_markdown("a", title="Notes", revision=4)
        assert document.title == "Notes"
        assert document.revision == 4

    def test_rejects_non_string(self) -> None:
        with pytest.raises(MarkdownError, match="must be a string"):
            parse_markdown(None)  # type: ignore[arg-type]

    def test_rejects_bad_prefix(self) -> None:
        with pytest.raises(MarkdownError, match="Invalid id prefix"):
            parse_markdown("a", id_prefix="1bad")

    def test_guarded_paragraph(self) -> None:
        document = parse_markdown("\\# not a heading\n")
        assert document.blocks[0].kind is BlockKind.PARAGRAPH
        assert document.blocks[0].text == "# not a heading"


class TestRender:
    def test_paragraph_guard(self) -> None:
        block = Block.paragraph("b1", "# not a heading")
        assert render_block(block) == "\\# not a heading"
        assert parse_markdown(render_block(block)).blocks[0].kind is BlockKind.PARAGRAPH

    def test_heading_render(self) -> None:
        block = Block.heading("b1", "Title", 3)
        assert render_block(block) == "### Title"

    def test_code_render(self) -> None:
        block = Block.code("b1", "x = 1", "python")
        assert render_block(block) == "```python\nx = 1\n```"

    def test_code_render_grows_fence(self) -> None:
        block = Block.code("b1", "```")
        rendered = render_block(block)
        assert rendered.startswith("````")
        assert parse_markdown(rendered).blocks[0].literal == "```"

    def test_quote_render(self) -> None:
        assert render_block(Block(id="b1", kind=BlockKind.QUOTE)) == ">"

    def test_callout_render(self) -> None:
        block = Block(
            id="b1",
            kind=BlockKind.CALLOUT,
            inlines=(Inline.text_token("careful"),),
            attributes={"tone": "warning"},
        )
        assert render_block(block) == "> [!WARNING]\n> careful"

    def test_table_render_escapes_pipes(self) -> None:
        block = Block(
            id="t1",
            kind=BlockKind.TABLE,
            attributes={"columns": ("a|b",), "rows": (("c\\d",),)},
        )
        rendered = render_block(block)
        assert "a\\|b" in rendered
        assert parse_markdown(rendered).blocks[0].attribute("columns") == ("a|b",)
        assert parse_markdown(rendered).blocks[0].attribute("rows") == (("c\\d",),)

    def test_empty_table_renders_nothing(self) -> None:
        block = Block(id="t1", kind=BlockKind.TABLE)
        assert render_block(block) == ""

    def test_ordered_list_numbering(self) -> None:
        items = [
            Block(
                id=f"b{index}",
                kind=BlockKind.LIST_ITEM,
                inlines=(Inline.text_token("item"),),
                attributes={"ordered": True},
            )
            for index in (1, 2, 3)
        ]
        assert render_markdown(BlockDocument.of(items)).split("\n\n") == [
            "1. item",
            "2. item",
            "3. item",
        ]

    def test_nested_list_indentation(self) -> None:
        block = Block(
            id="b1",
            kind=BlockKind.LIST_ITEM,
            inlines=(Inline.text_token("nested"),),
            attributes={"indent": 2},
        )
        assert render_block(block, {}).startswith("    - nested")

    def test_rejects_non_document(self) -> None:
        with pytest.raises(MarkdownError, match="BlockDocument"):
            render_markdown("nope")  # type: ignore[arg-type]


SAMPLES: tuple[str, ...] = (
    "# Title\n\nHello **bold** _italic_ `code` ~~gone~~ [x](https://a.b/c).\n",
    "| a | b |\n| --- | --- |\n| 1 | 2 |\n",
    "> quote line\n> second\n",
    "> [!WARNING]\n> careful\n",
    "1. one\n2. two\n   - nested\n",
    "- [x] done\n- [ ] todo\n",
    "```py\nx = 1\n\n```\n",
    "---\n\nplain\n",
    "\\# not a heading\n",
    "para with | pipe\n",
    "```\n```\n",
    "a\nb\n\nc\n",
)


class TestRoundTrip:
    @pytest.mark.parametrize("text", SAMPLES)
    def test_render_is_stable(self, text: str) -> None:
        document = parse_markdown(text)
        once = render_markdown(document)
        assert render_markdown(parse_markdown(once)) == once

    @pytest.mark.parametrize("text", SAMPLES)
    def test_parse_render_parse_round_trip(self, text: str) -> None:
        document = parse_markdown(text)
        assert parse_markdown(render_markdown(document)) == document

    @pytest.mark.parametrize("text", SAMPLES)
    def test_normalized_round_trip(self, text: str) -> None:
        document = normalize_document(parse_markdown(text))
        assert parse_markdown(render_markdown(document)) == document

    def test_empty_paragraph_is_dropped(self) -> None:
        document = BlockDocument.of(
            [
                Block.paragraph("b1", "kept"),
                Block.paragraph("b2"),
                Block.paragraph("b3", "also"),
            ]
        )
        normalized = normalize_document(document)
        assert normalized.ids() == ("b1", "b3")
        assert parse_markdown(render_markdown(document)).ids() == ("b1", "b2")

    def test_empty_code_block_is_kept(self) -> None:
        document = BlockDocument.of([Block.code("b1", "")])
        assert normalize_document(document) == document
        assert parse_markdown(render_markdown(document)) == document

    def test_callout_tone_survives_empty_content(self) -> None:
        document = BlockDocument.of(
            [
                Block(
                    id="b1",
                    kind=BlockKind.CALLOUT,
                    attributes={"tone": "tip"},
                )
            ]
        )
        assert parse_markdown(render_markdown(document)) == document


class TestHelpers:
    def test_document_to_markdown_trailing_newline(self) -> None:
        document = BlockDocument.of([Block.paragraph("b1", "x")])
        assert document_to_markdown(document) == "x\n"
        assert document_to_markdown(BlockDocument()) == ""

    def test_document_from_markdown_normalizes(self) -> None:
        document = document_from_markdown("a\n\n\n\nb")
        assert len(document.blocks) == 2

    def test_markdown_blocks(self) -> None:
        assert markdown_blocks("# a\n\n- b\n\n```\nc\n```") == (
            BlockKind.HEADING,
            BlockKind.LIST_ITEM,
            BlockKind.CODE,
        )

    def test_split_table_row(self) -> None:
        assert split_table_row("| a | b |") == ("a", "b")
        assert split_table_row("a | b") == ("a", "b")
        assert split_table_row("| a \\| b | c |") == ("a | b", "c")
        assert split_table_row("| a \\\\| b |") == ("a \\", "b")

    def test_code_fence(self) -> None:
        assert code_fence("x") == "```\nx\n```"
        assert code_fence("", "py") == "```py\n```"
        assert code_fence("```").startswith("````")

    def test_default_document(self) -> None:
        document = default_document("T")
        assert document.title == "T"
        assert document.ids() == ("b1",)
        assert document.blocks[0].kind is BlockKind.PARAGRAPH

    def test_block_plain_text(self) -> None:
        assert block_plain_text(Block.paragraph("b1", "hello")) == "hello"

    def test_inline_markdown_and_plain(self) -> None:
        tokens = (Inline.text_token("a"),)
        assert inline_markdown(tokens) == "a"
        assert inline_plain(tokens) == "a"

    def test_inline_markdown_flattens_newlines(self) -> None:
        assert inline_markdown((Inline.text_token("a\nb"),)) == "a b"
