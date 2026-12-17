"""Tests for structured editor validation."""

from __future__ import annotations

import pytest

from redscribe.v6.editor.types import (
    Block,
    BlockDocument,
    BlockOperation,
    EditorSnapshot,
    Inline,
    SlashCommand,
    ValidationIssue,
)
from redscribe.v6.editor.validation import (
    first_code,
    issue,
    normalize_block_attributes,
    report_of,
    validate_block,
    validate_document,
    validate_href,
    validate_inline,
    validate_inlines,
    validate_operation,
    validate_slash_command,
    validate_slash_registry,
    validate_snapshot,
)


def codes(issues: tuple[ValidationIssue, ...]) -> tuple[str, ...]:
    return tuple(entry.code for entry in issues)


class TestInlineValidation:
    def test_valid_tokens(self) -> None:
        token = Inline.mark("bold", (Inline.text_token("x"),))
        assert codes(validate_inline(Inline.text_token("x"))) == ()
        assert codes(validate_inline(token)) == ()

    def test_empty_text_is_rejected_by_the_model(self) -> None:
        with pytest.raises(ValueError, match="require text"):
            Inline(kind="text", text="")

    def test_control_characters(self) -> None:
        assert "control_character" in codes(validate_inline(Inline.text_token("a\nb")))
        assert "control_character" in codes(validate_inline(Inline.text_token("a\x00b")))

    def test_link_scheme(self) -> None:
        unsafe = Inline.link("javascript:alert(1)", (Inline.text_token("x"),))
        assert "unsafe_link" in codes(validate_inline(unsafe))
        safe = Inline.link("https://example.com", (Inline.text_token("x"),))
        assert codes(validate_inline(safe)) == ()

    def test_link_without_host(self) -> None:
        token = Inline.link("https://", (Inline.text_token("x"),))
        assert "invalid_link" in codes(validate_inline(token))

    def test_depth_limit(self) -> None:
        token = Inline.text_token("x")
        for _ in range(10):
            token = Inline.mark("bold", (token,))
        assert "too_deep" in codes(validate_inline(token))

    def test_validate_href(self) -> None:
        assert codes(validate_href("mailto:a@b.c")) == ()
        assert codes(validate_href("/relative/path")) == ()
        assert codes(validate_href("#anchor")) == ()
        assert "invalid_link" in codes(validate_href(""))
        assert "invalid_link" in codes(validate_href("https://" + "a" * 3000))
        assert "control_character" in codes(validate_href("https://a\nb"))

    def test_validate_inlines_sequence(self) -> None:
        issues = validate_inlines((Inline.text_token("a"), Inline.text_token("b\nc")))
        assert len(issues) == 1
        assert issues[0].code == "control_character"
        assert issues[0].path == "inlines[1]"


class TestBlockValidation:
    def test_valid_blocks(self) -> None:
        blocks = [
            Block.paragraph("b1", "x"),
            Block.heading("b2", "t", 3),
            Block.code("b3", "x", "py"),
            Block.divider("b4"),
            Block(id="b5", kind="callout", attributes={"tone": "tip"}),
            Block(
                id="b6",
                kind="table",
                attributes={"columns": ("a",), "rows": (("1",),)},
            ),
            Block(
                id="b7",
                kind="list_item",
                attributes={"ordered": True, "checked": None, "indent": 1},
            ),
        ]
        for block in blocks:
            assert codes(validate_block(block)) == (), block

    def test_heading_level(self) -> None:
        block = Block.heading("b1", "x", 2).with_attributes({"level": 9})
        assert "invalid_value" in codes(validate_block(block))

    def test_heading_level_type(self) -> None:
        block = Block.heading("b1", "x").with_attributes({"level": "two"})
        assert "invalid_value" in codes(validate_block(block))

    def test_unknown_attribute(self) -> None:
        block = Block.paragraph("b1", "x").with_attributes({"level": 2})
        assert "unknown_attribute" in codes(validate_block(block))

    def test_missing_attribute(self) -> None:
        block = Block(id="b1", kind="heading", attributes={})
        assert "missing_attribute" in codes(validate_block(block))

    def test_list_attributes(self) -> None:
        block = Block(
            id="b1",
            kind="list_item",
            attributes={"ordered": "yes", "checked": "maybe", "indent": 12},
        )
        found = codes(validate_block(block))
        assert found.count("invalid_value") == 3

    def test_code_language(self) -> None:
        block = Block.code("b1", "x", "python script")
        assert "invalid_value" in codes(validate_block(block))
        block = Block.code("b1", "x").with_attributes({"language": 3})
        assert "invalid_value" in codes(validate_block(block))

    def test_callout_tone(self) -> None:
        block = Block(id="b1", kind="callout", attributes={"tone": "shout"})
        assert "invalid_value" in codes(validate_block(block))

    def test_rich_block_rejects_literal(self) -> None:
        block = Block.paragraph("b1", "x").with_literal("raw")
        assert "invalid_value" in codes(validate_block(block))

    def test_code_rejects_inlines(self) -> None:
        block = Block(id="b1", kind="code", inlines=(Inline.text_token("x"),))
        assert "invalid_value" in codes(validate_block(block))

    def test_divider_rejects_content(self) -> None:
        block = Block(id="b1", kind="divider", inlines=(Inline.text_token("x"),))
        assert "invalid_value" in codes(validate_block(block))
        block = Block(id="b1", kind="divider").with_literal("y")
        assert "invalid_value" in codes(validate_block(block))

    def test_table_issues(self) -> None:
        block = Block(
            id="t1",
            kind="table",
            attributes={"columns": ("a", "a"), "rows": (("1",),)},
        )
        found = codes(validate_block(block))
        assert "invalid_table" in found

    def test_table_columns_type(self) -> None:
        block = Block(id="t1", kind="table", attributes={"columns": "a", "rows": ()})
        assert "invalid_table" in codes(validate_block(block))
        block = Block(id="t1", kind="table", attributes={"columns": ("a",), "rows": "x"})
        assert "invalid_table" in codes(validate_block(block))

    def test_table_row_type(self) -> None:
        block = Block(
            id="t1",
            kind="table",
            attributes={"columns": ("a",), "rows": ("x",)},
        )
        assert "invalid_table" in codes(validate_block(block))


class TestDocumentValidation:
    def test_valid_document(self) -> None:
        document = BlockDocument.of([Block.paragraph("b1", "x"), Block.divider("b2")])
        assert validate_document(document).ok

    def test_duplicate_ids(self) -> None:
        document = BlockDocument.of([Block.paragraph("b1"), Block.paragraph("b1")])
        report = validate_document(document)
        assert "duplicate_id" in report.codes()
        assert report.first() is not None
        assert report.first().path.endswith("id")

    def test_too_many_blocks(self) -> None:
        blocks = tuple(Block.paragraph(f"b{index}") for index in range(2001))
        report = validate_document(BlockDocument.of(blocks))
        assert "too_many" in report.codes()

    def test_negative_revision(self) -> None:
        document = BlockDocument()
        object.__setattr__(document, "revision", -1)
        assert "invalid_value" in validate_document(document).codes()

    def test_nested_block_issue_path(self) -> None:
        document = BlockDocument.of(
            [Block.paragraph("b1"), Block.heading("b2", "x", 2).with_attributes({"level": 9})]
        )
        report = validate_document(document)
        assert report.issues[0].path.startswith("document.blocks[1]")


class TestOperationValidation:
    def test_valid_operations(self) -> None:
        document = BlockDocument.of([Block.paragraph("b1", "x")])
        operations = [
            BlockOperation.insert(0, Block.paragraph("b9")),
            BlockOperation.split("b1", 1),
            BlockOperation.merge("b1"),
            BlockOperation.move("b1", 0),
            BlockOperation.indent("b1"),
            BlockOperation.delete("b1"),
            BlockOperation.set_text("b1", "y"),
            BlockOperation.transform("b1", "heading"),
        ]
        for operation in operations:
            assert validate_operation(operation, document).ok, operation

    def test_insert_requires_block(self) -> None:
        report = validate_operation(BlockOperation(kind="insert", index=0))
        assert "invalid_operation" in report.codes()

    def test_insert_duplicate_id(self) -> None:
        document = BlockDocument.of([Block.paragraph("b1")])
        report = validate_operation(BlockOperation.insert(0, Block.paragraph("b1")), document)
        assert "duplicate_id" in report.codes()

    def test_negative_insert_index(self) -> None:
        operation = BlockOperation(kind="insert", index=-5, block=Block.paragraph("b1"))
        report = validate_operation(operation)
        assert "invalid_operation" in report.codes()

    def test_move_requires_index(self) -> None:
        report = validate_operation(BlockOperation(kind="move", block_id="b1"))
        assert "invalid_operation" in report.codes()

    def test_transform_requires_target(self) -> None:
        report = validate_operation(BlockOperation(kind="transform", block_id="b1"))
        assert "invalid_operation" in report.codes()

    def test_requires_block_id(self) -> None:
        report = validate_operation(BlockOperation(kind="delete"))
        assert "invalid_operation" in report.codes()

    def test_unknown_block(self) -> None:
        document = BlockDocument.of([Block.paragraph("b1")])
        report = validate_operation(BlockOperation.delete("zz"), document)
        assert "invalid_id" in report.codes()

    def test_set_text_size(self) -> None:
        report = validate_operation(BlockOperation.set_text("b1", "x" * 100_001))
        assert "too_many" in report.codes()


class TestSnapshotValidation:
    def test_valid_snapshot(self) -> None:
        snapshot = EditorSnapshot.of(1, BlockDocument.of([Block.paragraph("b1", "x")]))
        assert validate_snapshot(snapshot).ok

    def test_document_issues_are_nested(self) -> None:
        snapshot = EditorSnapshot.of(
            1,
            BlockDocument.of([Block.paragraph("b1"), Block.paragraph("b1")]),
        )
        report = validate_snapshot(snapshot)
        assert "duplicate_id" in report.codes()
        assert report.issues[0].path.startswith("snapshot.document")


class TestSlashValidation:
    def _command(self, **overrides: object) -> SlashCommand:
        payload: dict[str, object] = {
            "id": "code",
            "title": "Code",
            "category": "basic",
            "block_kind": "code",
        }
        payload.update(overrides)
        return SlashCommand(**payload)  # type: ignore[arg-type]

    def test_valid_command(self) -> None:
        assert codes(validate_slash_command(self._command())) == ()

    def test_blank_fields(self) -> None:
        command = self._command()
        object.__setattr__(command, "title", " ")
        object.__setattr__(command, "category", "")
        found = codes(validate_slash_command(command))
        assert found.count("empty") == 2

    def test_whitespace_id(self) -> None:
        command = self._command(id="has space")
        assert "invalid_id" in codes(validate_slash_command(command))

    def test_duplicate_keywords(self) -> None:
        command = self._command(keywords=("Code", "code"))
        assert "invalid_value" in codes(validate_slash_command(command))

    def test_blank_keyword(self) -> None:
        command = self._command(aliases=(" ",))
        assert "empty" in codes(validate_slash_command(command))

    def test_registry(self) -> None:
        registry = {"code": self._command()}
        assert validate_slash_registry(registry).ok
        mismatched = {"other": self._command()}
        assert "invalid_id" in validate_slash_registry(mismatched).codes()


class TestHelpers:
    def test_issue_and_report(self) -> None:
        entry = issue("bad", "broken", "a.b")
        assert entry.as_dict() == {"code": "bad", "message": "broken", "path": "a.b"}
        report = report_of([entry])
        assert not report.ok

    def test_first_code(self) -> None:
        assert first_code(()) == ""
        assert first_code((issue("a", "x"), issue("b", "y"))) == "a"

    def test_normalize_block_attributes(self) -> None:
        normalized = normalize_block_attributes(
            "heading",
            {"level": 4, "ordered": True},
        )
        assert normalized == {"level": 4}
        defaults = normalize_block_attributes("list_item", {})
        assert defaults == {"ordered": False, "checked": None, "indent": 0}
