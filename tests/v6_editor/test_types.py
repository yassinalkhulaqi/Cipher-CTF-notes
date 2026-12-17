"""Tests for the immutable editor domain model."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from redscribe.v6.editor.types import (
    MAX_TITLE_LENGTH,
    ApiEnvelope,
    ApiErrorBody,
    ApiMeta,
    Block,
    BlockChange,
    BlockDocument,
    BlockKind,
    BlockOperation,
    CalloutTone,
    ChangeKind,
    DocumentDiff,
    EditorReport,
    EditorSnapshot,
    HistoryEntry,
    Inline,
    InlineKind,
    OperationKind,
    SaveReceipt,
    SlashCommand,
    ValidationIssue,
    canonical_json,
    checksum,
    clamp,
    default_attributes,
    freeze_attributes,
    next_block_id,
    parse_block_id,
    plain_text,
    render_value,
)


class TestEnums:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("paragraph", BlockKind.PARAGRAPH),
            ("HEADING", BlockKind.HEADING),
            ("list-item", BlockKind.LIST_ITEM),
            (" list item ", BlockKind.LIST_ITEM),
            ("Code", BlockKind.CODE),
            ("quote", BlockKind.QUOTE),
            ("table", BlockKind.TABLE),
            ("divider", BlockKind.DIVIDER),
            ("callout", BlockKind.CALLOUT),
        ],
    )
    def test_block_kind_parse(self, raw: str, expected: BlockKind) -> None:
        assert BlockKind.parse(raw) is expected
        assert BlockKind.parse(expected) is expected
        assert expected.as_dict() == expected.value

    def test_block_kind_rejects_unknown(self) -> None:
        with pytest.raises(ValueError, match="Unknown block kind"):
            BlockKind.parse("flashcard")

    @pytest.mark.parametrize(
        ("kind", "rich", "textual"),
        [
            (BlockKind.PARAGRAPH, True, True),
            (BlockKind.HEADING, True, True),
            (BlockKind.LIST_ITEM, True, True),
            (BlockKind.CODE, False, True),
            (BlockKind.QUOTE, True, True),
            (BlockKind.TABLE, False, False),
            (BlockKind.DIVIDER, False, False),
            (BlockKind.CALLOUT, True, True),
        ],
    )
    def test_block_kind_capabilities(
        self,
        kind: BlockKind,
        rich: bool,
        textual: bool,
    ) -> None:
        assert kind.is_rich is rich
        assert kind.is_textual is textual

    def test_inline_kind_parse_and_marks(self) -> None:
        assert InlineKind.parse("bold") is InlineKind.BOLD
        assert InlineKind.BOLD.is_mark
        assert InlineKind.STRIKETHROUGH.is_mark
        assert not InlineKind.LINK.is_mark
        assert not InlineKind.TEXT.is_mark
        with pytest.raises(ValueError, match="Unknown inline kind"):
            InlineKind.parse("blink")

    def test_callout_tone_parse(self) -> None:
        assert CalloutTone.parse("WARNING") is CalloutTone.WARNING
        with pytest.raises(ValueError, match="Unknown callout tone"):
            CalloutTone.parse("shout")

    def test_operation_kind_parse(self) -> None:
        assert OperationKind.parse("set-text") is OperationKind.SET_TEXT
        with pytest.raises(ValueError, match="Unknown operation kind"):
            OperationKind.parse("rewrite")

    def test_change_kind_parse(self) -> None:
        assert ChangeKind.parse("MOVED") is ChangeKind.MOVED
        with pytest.raises(ValueError, match="Unknown change kind"):
            ChangeKind.parse("renamed")


class TestHelpers:
    def test_clamp(self) -> None:
        assert clamp(5, 0, 3) == 3
        assert clamp(-1, 0, 3) == 0
        assert clamp(2, 0, 3) == 2

    def test_parse_block_id(self) -> None:
        assert parse_block_id("b1") == "b1"
        assert parse_block_id("intro-2") == "intro-2"
        for bad in ("", "1abc", "has space", "x" * 65):
            with pytest.raises(ValueError, match="Invalid block id"):
                parse_block_id(bad)

    def test_canonical_json_is_sorted_and_compact(self) -> None:
        assert canonical_json({"b": 1, "a": (2, 3)}) == '{"a":[2,3],"b":1}'
        assert canonical_json({"a": 1}) == canonical_json({"a": 1})

    def test_render_value_handles_enums_and_dataclasses(self) -> None:
        rendered = render_value({"kind": BlockKind.CODE, "inline": Inline.text_token("x")})
        assert rendered == {"kind": "code", "inline": {"kind": "text", "text": "x"}}

    def test_checksum_is_deterministic(self) -> None:
        first = checksum({"a": 1, "b": [2, 3]})
        second = checksum({"b": (2, 3), "a": 1})
        assert first == second
        assert len(first) == 64

    def test_default_attributes_are_fresh_copies(self) -> None:
        first = default_attributes(BlockKind.LIST_ITEM)
        second = default_attributes(BlockKind.LIST_ITEM)
        assert first == {"ordered": False, "checked": None, "indent": 0}
        first["indent"] = 4
        assert second["indent"] == 0

    def test_freeze_attributes(self) -> None:
        frozen = freeze_attributes({"tags": ["a", "b"], "level": 1})
        assert frozen == {"tags": ("a", "b"), "level": 1}
        with pytest.raises(ValueError, match="Unsupported attribute value"):
            freeze_attributes({"bad": {"nested": True}})
        with pytest.raises(ValueError, match="Attribute keys"):
            freeze_attributes({"": 1})


class TestInline:
    def test_text_token(self) -> None:
        token = Inline.text_token("hello")
        assert token.kind is InlineKind.TEXT
        assert token.plain_text() == "hello"
        assert token.is_leaf
        assert token.depth() == 1

    def test_text_token_requires_text(self) -> None:
        with pytest.raises(ValueError, match="require text"):
            Inline(kind=InlineKind.TEXT)

    def test_code_token_cannot_have_children(self) -> None:
        with pytest.raises(ValueError, match="cannot have children"):
            Inline(kind=InlineKind.CODE, text="x", children=(Inline.text_token("y"),))

    def test_mark_requires_children(self) -> None:
        with pytest.raises(ValueError, match="require children"):
            Inline(kind=InlineKind.BOLD)

    def test_mark_rejects_text(self) -> None:
        with pytest.raises(ValueError, match="cannot carry text"):
            Inline(kind=InlineKind.BOLD, text="x", children=(Inline.text_token("y"),))

    def test_link_requires_href(self) -> None:
        with pytest.raises(ValueError, match="require an href"):
            Inline(kind=InlineKind.LINK, children=(Inline.text_token("y"),))

    def test_link_requires_label(self) -> None:
        with pytest.raises(ValueError, match="require text or children"):
            Inline(kind=InlineKind.LINK, href="https://example.com")

    def test_nested_depth_and_descendants(self) -> None:
        token = Inline.mark(
            InlineKind.BOLD,
            (
                Inline.text_token("a"),
                Inline.mark(InlineKind.ITALIC, (Inline.text_token("b"),)),
            ),
        )
        assert token.depth() == 3
        assert token.plain_text() == "ab"
        assert len(token.descendants()) == 3

    def test_as_dict_round_trip(self) -> None:
        token = Inline.link("https://example.com", (Inline.text_token("x"),))
        rebuilt = Inline.from_dict(token.as_dict())
        assert rebuilt == token
        assert rebuilt.href == "https://example.com"

    def test_from_dict_tolerates_bad_children(self) -> None:
        rebuilt = Inline.from_dict({"kind": "text", "text": "x", "children": "nope"})
        assert rebuilt == Inline.text_token("x")

    def test_plain_text_helper(self) -> None:
        tokens = (
            Inline.text_token("a"),
            Inline.mark(InlineKind.BOLD, (Inline.text_token("b"),)),
        )
        assert plain_text(tokens) == "ab"


class TestBlock:
    def test_paragraph(self) -> None:
        block = Block.paragraph("b1", "hello")
        assert block.kind is BlockKind.PARAGRAPH
        assert block.text == "hello"
        assert not block.is_empty
        assert block.attribute("missing", 7) == 7

    def test_empty_paragraph(self) -> None:
        assert Block.paragraph("b1").is_empty

    def test_heading_clamps_level(self) -> None:
        assert Block.heading("b1", "x", level=9).attribute("level") == 6
        assert Block.heading("b1", "x", level=0).attribute("level") == 1

    def test_code_block(self) -> None:
        block = Block.code("b1", "x = 1", "python")
        assert block.text == "x = 1"
        assert block.attribute("language") == "python"
        assert not block.is_empty

    def test_divider_is_never_empty(self) -> None:
        assert not Block.divider("b1").is_empty

    def test_invalid_id(self) -> None:
        with pytest.raises(ValueError, match="Invalid block id"):
            Block(id="bad id", kind=BlockKind.PARAGRAPH)

    def test_invalid_kind(self) -> None:
        with pytest.raises(ValueError, match="Unknown block kind"):
            Block(id="b1", kind="flashcard")  # type: ignore[arg-type]

    def test_attributes_are_frozen(self) -> None:
        block = Block(
            id="b1",
            kind=BlockKind.LIST_ITEM,
            attributes={"ordered": True, "checked": None, "indent": 2},
        )
        with pytest.raises(TypeError):
            block.attributes["indent"] = 3  # type: ignore[index]

    def test_immutability(self) -> None:
        block = Block.paragraph("b1", "x")
        with pytest.raises(FrozenInstanceError):
            block.literal = "y"  # type: ignore[misc]

    def test_derived_blocks(self) -> None:
        block = Block.paragraph("b1", "x")
        assert block.with_inlines((Inline.text_token("y"),)).text == "y"
        assert block.with_attributes({"a": 1}).attribute("a") == 1
        assert block.with_literal("z").literal == "z"
        assert block.renamed("c1").id == "c1"
        assert block.with_kind(BlockKind.HEADING).attribute("level") == 1

    def test_table_text(self) -> None:
        block = Block(
            id="t1",
            kind=BlockKind.TABLE,
            attributes={"columns": ("a", "b"), "rows": (("1", "2"),)},
        )
        assert block.text == "a b 1 2"
        assert not block.is_empty

    def test_as_dict_round_trip(self) -> None:
        block = Block(
            id="b2",
            kind=BlockKind.CALLOUT,
            inlines=(Inline.text_token("careful"),),
            attributes={"tone": "warning"},
        )
        rebuilt = Block.from_dict(block.as_dict())
        assert rebuilt == block

    def test_from_dict_tolerates_bad_inlines(self) -> None:
        rebuilt = Block.from_dict(
            {"id": "b1", "kind": "paragraph", "inlines": "nope", "attributes": []}
        )
        assert rebuilt.inlines == ()
        assert rebuilt.attributes == {}


class TestNextBlockId:
    def test_empty_document(self) -> None:
        assert next_block_id(BlockDocument()) == "b1"

    def test_increments_past_existing(self) -> None:
        document = BlockDocument.of(
            [
                Block.paragraph("b1"),
                Block.paragraph("b7"),
                Block.paragraph("intro"),
            ]
        )
        assert next_block_id(document) == "b8"

    def test_custom_prefix(self) -> None:
        document = BlockDocument.of([Block.paragraph("p2")])
        assert next_block_id(document, "p") == "p3"
        assert next_block_id(document, "x") == "x1"


class TestBlockDocument:
    def test_defaults(self) -> None:
        document = BlockDocument()
        assert document.blocks == ()
        assert document.title == ""
        assert document.revision == 0
        assert document.ids() == ()

    def test_title_limit(self) -> None:
        with pytest.raises(ValueError, match="title exceeds"):
            BlockDocument(title="x" * (MAX_TITLE_LENGTH + 1))

    def test_revision_must_be_non_negative(self) -> None:
        with pytest.raises(ValueError, match="cannot be negative"):
            BlockDocument(revision=-1)

    def test_lookup_helpers(self) -> None:
        document = BlockDocument.of([Block.paragraph("b1"), Block.paragraph("b2")])
        assert document.block("b2") is not None
        assert document.block("zz") is None
        assert document.index_of("b1") == 0
        assert document.index_of("zz") == -1
        assert document.require("b1").id == "b1"
        with pytest.raises(KeyError):
            document.require("zz")

    def test_derived_documents(self) -> None:
        document = BlockDocument.of([Block.paragraph("b1")])
        assert document.with_revision(4).revision == 4
        assert document.with_title("Notes").title == "Notes"
        assert document.with_blocks(()).blocks == ()
        assert document.with_blocks((), revision=9).revision == 9

    def test_checksum_ignores_revision(self) -> None:
        document = BlockDocument.of([Block.paragraph("b1", "x")], title="T")
        assert document.checksum() == document.with_revision(12).checksum()
        changed = document.with_blocks([Block.paragraph("b1", "y")])
        assert changed.checksum() != document.checksum()

    def test_as_dict_round_trip(self) -> None:
        document = BlockDocument.of(
            [
                Block.heading("b1", "Title", 2),
                Block.code("b2", "x", "py"),
            ],
            title="Doc",
            revision=3,
        )
        assert BlockDocument.from_dict(document.as_dict()) == document

    def test_from_dict_tolerates_bad_blocks(self) -> None:
        document = BlockDocument.from_dict({"blocks": "nope", "revision": "2"})
        assert document.blocks == ()
        assert document.revision == 2


class TestEditorSnapshot:
    def _document(self) -> BlockDocument:
        return BlockDocument.of([Block.paragraph("b1", "hello")])

    def test_of_stamps_document_revision(self) -> None:
        snapshot = EditorSnapshot.of(1, self._document(), "first")
        assert snapshot.revision == 1
        assert snapshot.document.revision == 1
        assert snapshot.verify()
        assert len(snapshot.checksum) == 64

    def test_rejects_non_positive_revision(self) -> None:
        with pytest.raises(ValueError, match="must be positive"):
            EditorSnapshot(revision=0, document=self._document())

    def test_rejects_tampered_checksum(self) -> None:
        snapshot = EditorSnapshot.of(1, self._document())
        with pytest.raises(ValueError, match="checksum mismatch"):
            EditorSnapshot(
                revision=1,
                document=self._document().with_revision(1),
                checksum="0" * 64,
            )
        assert snapshot.checksum != "0" * 64

    def test_label_limit(self) -> None:
        with pytest.raises(ValueError, match="label"):
            EditorSnapshot.of(1, self._document(), "x" * 81)

    def test_as_dict_round_trip(self) -> None:
        snapshot = EditorSnapshot.of(2, self._document(), "checkpoint")
        assert EditorSnapshot.from_dict(snapshot.as_dict()) == snapshot

    def test_from_dict_requires_document(self) -> None:
        with pytest.raises(ValueError, match="document must be a mapping"):
            EditorSnapshot.from_dict({"revision": 1, "document": []})


class TestHistoryAndReceipts:
    def test_history_entry_summary(self) -> None:
        entry = HistoryEntry("split", BlockDocument.of([Block.paragraph("b1")]))
        summary = entry.as_dict()
        assert summary["label"] == "split"
        assert summary["blocks"] == 1

    def test_save_receipt(self) -> None:
        receipt = SaveReceipt(revision=3, changed=True, label="auto", checksum="abc")
        assert receipt.as_dict() == {
            "revision": 3,
            "changed": True,
            "label": "auto",
            "checksum": "abc",
        }


class TestBlockOperation:
    def test_factories(self) -> None:
        block = Block.paragraph("b1")
        assert BlockOperation.insert(0, block).kind is OperationKind.INSERT
        assert BlockOperation.split("b1", 2).offset == 2
        assert BlockOperation.merge("b1").kind is OperationKind.MERGE
        assert BlockOperation.move("b1", 3).index == 3
        assert BlockOperation.indent("b1").kind is OperationKind.INDENT
        assert BlockOperation.indent("b1", -1).kind is OperationKind.OUTDENT
        assert BlockOperation.transform("b1", BlockKind.HEADING).target_kind is (BlockKind.HEADING)
        assert BlockOperation.delete("b1").kind is OperationKind.DELETE
        assert BlockOperation.set_text("b1", "x").text == "x"

    def test_as_dict_round_trip(self) -> None:
        operation = BlockOperation.insert(2, Block.paragraph("b9", "hi"))
        assert BlockOperation.from_dict(operation.as_dict()) == operation

    def test_target_kind_parsed(self) -> None:
        operation = BlockOperation(kind="transform", block_id="b1", target_kind="heading")
        assert operation.target_kind is BlockKind.HEADING


class TestDocumentDiff:
    def _changes(self) -> tuple[BlockChange, ...]:
        first = Block.paragraph("b1", "a")
        second = Block.paragraph("b2", "b")
        return (
            BlockChange.added(second, 1),
            BlockChange.removed(first, 0),
            BlockChange.changed(first, second, 1, ("inlines",)),
            BlockChange.moved(first, 0, 2),
        )

    def test_counts_and_summary(self) -> None:
        diff = DocumentDiff(changes=self._changes())
        assert diff.counts() == {"added": 1, "removed": 1, "changed": 1, "moved": 1}
        assert diff.summary() == "1 added, 1 removed, 1 changed, 1 moved"
        assert not diff.is_empty
        assert len(diff.of("added")) == 1

    def test_empty_summary(self) -> None:
        diff = DocumentDiff()
        assert diff.is_empty
        assert diff.summary() == "no changes"

    def test_as_dict(self) -> None:
        diff = DocumentDiff(changes=self._changes())
        payload = diff.as_dict()
        assert len(payload["changes"]) == 4
        assert payload["counts"] == {"added": 1, "removed": 1, "changed": 1, "moved": 1}

    def test_change_requires_known_kind(self) -> None:
        with pytest.raises(ValueError, match="Unknown change kind"):
            BlockChange(kind="renamed", block_id="b1")


class TestSlashCommand:
    def test_valid_command(self) -> None:
        command = SlashCommand(
            id="code",
            title="Code",
            category="basic",
            block_kind=BlockKind.CODE,
        )
        assert command.block_kind is BlockKind.CODE
        assert command.search_terms() == ("code", "Code")

    @pytest.mark.parametrize(
        ("field", "value"),
        [("id", ""), ("title", ""), ("category", "")],
    )
    def test_required_fields(self, field: str, value: str) -> None:
        payload: dict[str, object] = {
            "id": "x",
            "title": "X",
            "category": "basic",
            "block_kind": BlockKind.PARAGRAPH,
        }
        payload[field] = value
        with pytest.raises(ValueError, match="cannot be blank"):
            SlashCommand(**payload)  # type: ignore[arg-type]

    def test_preset_is_frozen(self) -> None:
        command = SlashCommand(
            id="h1",
            title="Heading",
            category="basic",
            block_kind=BlockKind.HEADING,
            preset={"level": [1]},
        )
        assert command.preset == {"level": (1,)}

    def test_priority_must_be_int(self) -> None:
        with pytest.raises(ValueError, match="priority"):
            SlashCommand(
                id="x",
                title="X",
                category="basic",
                block_kind=BlockKind.PARAGRAPH,
                priority=True,
            )

    def test_as_dict_round_trip(self) -> None:
        command = SlashCommand(
            id="h1",
            title="Heading 1",
            category="basic",
            block_kind=BlockKind.HEADING,
            keywords=("title",),
            aliases=("h1",),
            priority=3,
            preset={"level": 1},
        )
        assert SlashCommand.from_dict(command.as_dict()) == command


class TestValidationAndApiTypes:
    def test_issue_requires_text(self) -> None:
        with pytest.raises(ValueError):
            ValidationIssue(code="", message="x")
        issue = ValidationIssue(code="invalid", message="x", path="a.b")
        assert issue.as_dict() == {"code": "invalid", "message": "x", "path": "a.b"}

    def test_report(self) -> None:
        empty = EditorReport()
        assert empty.ok
        assert empty.first() is None
        problem = EditorReport.of([ValidationIssue(code="bad", message="broken")])
        assert not problem.ok
        assert problem.codes() == ("bad",)
        assert problem.first() is not None
        merged = empty.merge(problem)
        assert merged.codes() == ("bad",)
        error = problem.as_error("invalid_document")
        assert error.code == "invalid_document"
        assert error.details["issues"] == [{"code": "bad", "message": "broken", "path": ""}]
        assert problem.as_dict()["count"] == 1

    def test_api_error_body(self) -> None:
        error = ApiErrorBody(code="x", message="y", details={"a": 1})
        assert error.as_dict() == {"error": {"code": "x", "message": "y", "details": {"a": 1}}}
        with pytest.raises(ValueError):
            ApiErrorBody(code="", message="y")

    def test_api_meta_and_envelope(self) -> None:
        meta = ApiMeta(request_id="req-000001", revision=2, etag="abc")
        assert meta.as_dict()["request_id"] == "req-000001"
        envelope = ApiEnvelope(data={"a": 1}, meta=meta)
        rendered = envelope.as_dict()
        assert rendered["data"] == {"a": 1}
        assert rendered["meta"]["revision"] == 2
