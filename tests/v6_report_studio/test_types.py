"""Tests for report studio value models."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from redscribe.v6.report_studio.types import (
    BLOCK_TYPES,
    BUILTIN_THEMES,
    DEFAULT_THEME_ID,
    THEME_PRINT_CLASSIC,
    THEME_PRINT_MONO,
    BlockKind,
    CodeBlock,
    ColorPalette,
    ComposedSection,
    Composition,
    CoverPage,
    DividerBlock,
    ExportFormat,
    FindingsBlock,
    FindingSeverity,
    FindingSummary,
    HeadingBlock,
    ImageBlock,
    ListBlock,
    Margins,
    OverflowNotice,
    Page,
    PageBreakBlock,
    PageKind,
    PageLayout,
    PageOrientation,
    PageSize,
    Pagination,
    ParagraphBlock,
    PlacedBlock,
    QuoteBlock,
    RenderedReport,
    ReportDocument,
    ReportTemplate,
    Section,
    SpacingScale,
    TableBlock,
    TemplateSection,
    TextAlign,
    Theme,
    TocEntry,
    TypeStyle,
    TypographyScale,
    ValidationIssue,
    builtin_theme,
    canonical_json,
    parse_block,
    render_value,
    theme_ids,
)


class TestEnums:
    @pytest.mark.parametrize("value", list(BlockKind))
    def test_block_kind_roundtrip(self, value: BlockKind) -> None:
        assert BlockKind.parse(value) is value
        assert BlockKind.parse(value.value.upper()) is value
        assert BlockKind.parse(value.value.replace("_", "-")) is value
        assert value.as_dict() == value.value

    def test_block_kind_unknown(self) -> None:
        with pytest.raises(ValueError, match="Unknown block kind"):
            BlockKind.parse("sandwich")

    def test_page_size_dimensions(self) -> None:
        assert PageSize.A4.dimensions == (595.0, 842.0)
        assert PageSize.LETTER.dimensions == (612.0, 792.0)
        assert PageSize.parse("A4") is PageSize.A4
        assert PageSize.parse(" letter ") is PageSize.LETTER
        with pytest.raises(ValueError, match="Unknown page size"):
            PageSize.parse("legal")

    def test_orientation_and_page_kind(self) -> None:
        assert PageOrientation.parse("Landscape") is PageOrientation.LANDSCAPE
        assert PageKind.parse("APPENDIX") is PageKind.APPENDIX
        with pytest.raises(ValueError, match="Unknown page kind"):
            PageKind.parse("chapter")

    def test_export_format_aliases(self) -> None:
        assert ExportFormat.parse("md") is ExportFormat.MARKDOWN
        assert ExportFormat.parse("HTML") is ExportFormat.HTML
        assert ExportFormat.parse("txt") is ExportFormat.TEXT
        with pytest.raises(ValueError, match="Unknown export format"):
            ExportFormat.parse("pdf")

    def test_finding_severity_ordering(self) -> None:
        assert FindingSeverity.CRITICAL.rank > FindingSeverity.HIGH.rank
        assert FindingSeverity.HIGH.dominates("medium")
        assert not FindingSeverity.LOW.dominates(FindingSeverity.HIGH)
        with pytest.raises(ValueError, match="Unknown finding severity"):
            FindingSeverity.parse("catastrophic")

    def test_text_align(self) -> None:
        assert TextAlign.parse("JUSTIFY") is TextAlign.JUSTIFY
        with pytest.raises(ValueError, match="Unknown text alignment"):
            TextAlign.parse("middle")


class TestCanonicalJson:
    def test_sorted_and_compact(self) -> None:
        assert canonical_json({"b": 1, "a": [2, 3]}) == '{"a":[2,3],"b":1}'

    def test_enum_and_dataclass_rendering(self) -> None:
        margin = Margins.uniform(10)
        assert canonical_json(margin) == '{"bottom":10.0,"left":10.0,"right":10.0,"top":10.0}'
        assert canonical_json(BlockKind.CODE) == '"code"'

    def test_sets_are_sorted(self) -> None:
        assert canonical_json({"x": {"b", "a"}}) == '{"x":["a","b"]}'

    def test_render_value_matches(self) -> None:
        assert render_value({"z": 1, "a": 2}) == {"a": 2, "z": 1}

    def test_non_finite_floats_rejected(self) -> None:
        with pytest.raises(ValueError):
            canonical_json({"x": float("nan")})


class TestValidationIssue:
    def test_roundtrip(self) -> None:
        issue = ValidationIssue("bad", "Something is wrong", "a.b")
        assert issue.at("c").path == "c"
        assert issue.as_dict() == {
            "code": "bad",
            "message": "Something is wrong",
            "path": "a.b",
        }

    @pytest.mark.parametrize(("code", "message"), [("", "m"), ("c", ""), (" ", "m")])
    def test_blank_fields_rejected(self, code: str, message: str) -> None:
        with pytest.raises(ValueError, match="cannot be blank"):
            ValidationIssue(code, message)


class TestMarginsAndLayout:
    def test_uniform_and_geometry(self) -> None:
        margins = Margins.uniform(20)
        assert margins.horizontal == 40
        assert margins.with_side("top", 5).top == 5
        with pytest.raises(ValueError, match="Unknown margin side"):
            margins.with_side("middle", 5)

    @pytest.mark.parametrize("value", [-1, 289, float("inf")])
    def test_margin_bounds(self, value: float) -> None:
        with pytest.raises(ValueError):
            Margins.uniform(value)

    def test_layout_content_box(self) -> None:
        layout = PageLayout(margins=Margins.uniform(50))
        assert layout.width_pt == 595.0
        assert layout.content_width_pt == 495.0
        assert layout.content_height_pt == 842.0 - 100.0 - 48.0

    def test_layout_orientation_and_rotation(self) -> None:
        layout = PageLayout(orientation=PageOrientation.LANDSCAPE)
        assert layout.width_pt == 842.0
        assert layout.height_pt == 595.0
        assert layout.rotated().orientation is PageOrientation.PORTRAIT

    def test_layout_roundtrip(self) -> None:
        layout = PageLayout(
            size=PageSize.LETTER,
            margins=Margins(10, 20, 30, 40),
            header_text="Header",
            page_numbers=False,
        )
        restored = PageLayout.from_dict(layout.as_dict())
        assert restored == layout

    def test_layout_rejects_bad_margins(self) -> None:
        with pytest.raises(ValueError, match="margins must be a Margins"):
            PageLayout(margins="wide")  # type: ignore[arg-type]

    def test_furniture_can_be_disabled(self) -> None:
        shown = PageLayout()
        hidden = PageLayout(show_header=False, show_footer=False)
        assert hidden.content_height_pt > shown.content_height_pt


class TestTypography:
    def test_line_height(self) -> None:
        style = TypeStyle(size=10, line_height=1.5)
        assert style.line_pt == 15
        assert style.scaled(2).size == 20
        assert style.scaled(100).size == 72

    def test_style_validation(self) -> None:
        with pytest.raises(ValueError):
            TypeStyle(size=1)
        with pytest.raises(ValueError, match="multiple of 100"):
            TypeStyle(weight=450)
        with pytest.raises(ValueError):
            TypeStyle(line_height=9)

    def test_scale_and_wrapping(self) -> None:
        scale = TypographyScale()
        assert scale.heading(9) is scale.heading3
        lines = scale.lines_for(scale.body, "alpha beta gamma delta", 10)
        assert lines >= 2
        assert scale.lines_for(scale.body, "", 10) == 1

    def test_scale_roundtrip(self) -> None:
        scale = TypographyScale.from_dict({"body": {"size": 11}, "heading1": {"weight": 800}})
        assert scale.body.size == 11
        assert scale.heading1.weight == 800
        assert scale.heading2 == TypographyScale().heading2


class TestPaletteAndTheme:
    def test_palette_normalizes_colors(self) -> None:
        palette = ColorPalette(ink="#AABBCC")
        assert palette.ink == "#aabbcc"
        with pytest.raises(ValueError, match="palette ink"):
            ColorPalette(ink="black")

    def test_palette_helpers(self) -> None:
        palette = ColorPalette()
        changed = palette.with_color("accent", "#123456")
        assert changed.accent == "#123456"
        with pytest.raises(ValueError, match="Unknown palette color"):
            palette.with_color("sparkle", "#123456")
        tokens = palette.tokens()
        assert tokens["--rs-color-code-background"] == palette.code_background

    def test_spacing_steps(self) -> None:
        spacing = SpacingScale(unit=3)
        assert spacing.steps(3) == (0.0, 3.0, 6.0)
        assert SpacingScale.from_dict({"block_gap": 5}).block_gap == 5

    def test_theme_registry(self) -> None:
        assert theme_ids() == ("print-classic", "print-mono", "print-contrast")
        assert builtin_theme(DEFAULT_THEME_ID) is THEME_PRINT_CLASSIC
        with pytest.raises(KeyError):
            builtin_theme("nope")

    def test_theme_css_variables(self) -> None:
        variables = THEME_PRINT_CLASSIC.css_variables()
        assert variables["--rs-color-ink"] == THEME_PRINT_CLASSIC.palette.ink
        assert variables["--rs-font-body"].endswith("pt")

    def test_theme_roundtrip(self) -> None:
        restored = Theme.from_dict(THEME_PRINT_MONO.as_dict())
        assert restored == THEME_PRINT_MONO
        assert Theme.from_dict({"id": "x", "name": "X"}).palette == ColorPalette()

    def test_theme_validation(self) -> None:
        with pytest.raises(ValueError):
            Theme(id="", name="X")
        with pytest.raises(ValueError):
            Theme(id="ok", name=" ")
        assert len(BUILTIN_THEMES) == 3


class TestBlocks:
    def test_heading(self) -> None:
        block = HeadingBlock("h1", "Title", level=2, anchor="intro")
        assert block.kind is BlockKind.HEADING
        assert HeadingBlock.from_dict(block.as_dict()) == block
        with pytest.raises(ValueError):
            HeadingBlock("h1", "Title", level=4)

    def test_paragraph_alignment(self) -> None:
        block = ParagraphBlock("p1", "Body", align=TextAlign.CENTER)
        assert block.align is TextAlign.CENTER
        assert ParagraphBlock.from_dict(block.as_dict()) == block

    def test_code(self) -> None:
        block = CodeBlock("c1", "print(1)\nprint(2)", language="python", caption="Demo")
        assert block.line_count == 2
        assert CodeBlock.from_dict(block.as_dict()) == block
        with pytest.raises(ValueError):
            CodeBlock("c1", "  ")

    def test_table(self) -> None:
        block = TableBlock("t1", ("A", "B"), (("1", "2"),), caption="Grid")
        assert block.column_count == 2
        assert block.row_count == 1
        assert TableBlock.from_dict(block.as_dict()) == block
        with pytest.raises(ValueError, match="column count"):
            TableBlock("t1", ("A", "B"), (("1",),))
        with pytest.raises(ValueError):
            TableBlock("t1", ())

    def test_image_placeholder(self) -> None:
        block = ImageBlock("i1", "Diagram", width_px=800, height_px=400, source_id="ev-1")
        assert block.aspect_ratio == 2
        assert block.has_dimensions
        assert ImageBlock.from_dict(block.as_dict()) == block
        assert not ImageBlock("i2", "Unknown").has_dimensions
        with pytest.raises(ValueError, match="mime"):
            ImageBlock("i1", "Alt", mime="image/tiff")

    def test_findings(self) -> None:
        low = FindingSummary("F-1", "Low issue", "low", 2.0)
        high = FindingSummary("F-2", "High issue", "high", 8.0, status="triaged")
        block = FindingsBlock("f1", "Findings", (low, high), caption="Summary")
        assert block.highest_severity is FindingSeverity.HIGH
        assert FindingsBlock.from_dict(block.as_dict()) == block
        with pytest.raises(ValueError):
            FindingSummary("F-1", "Title", cvss=11)

    def test_quote_list_divider_break(self) -> None:
        quote = QuoteBlock("q1", "Words", attribution="Someone")
        items = ListBlock("l1", ("one", "two"), ordered=True)
        divider = DividerBlock("d1")
        page_break = PageBreakBlock("b1", label="Next")
        assert items.marker(0) == "1."
        assert ListBlock("l2", ("x",)).marker(0) == "-"
        for block in (quote, items, divider, page_break):
            assert type(block).from_dict(block.as_dict()) == block
        with pytest.raises(ValueError):
            ListBlock("l1", ())

    def test_parse_block_dispatch(self) -> None:
        for block in (
            HeadingBlock("h1", "T"),
            ParagraphBlock("p1", "P"),
            CodeBlock("c1", "x = 1"),
            TableBlock("t1", ("A",), (("1",),)),
            ImageBlock("i1", "Alt"),
            FindingsBlock("f1", "Findings"),
            QuoteBlock("q1", "Quote"),
            ListBlock("l1", ("a",)),
            PageBreakBlock("b1"),
            DividerBlock("d1"),
        ):
            parsed = parse_block(block.as_dict())
            assert parsed.as_dict() == block.as_dict()
        assert len(BLOCK_TYPES) == 10
        with pytest.raises(ValueError):
            parse_block({"kind": "unknown", "block_id": "x"})

    def test_blocks_are_frozen(self) -> None:
        block = ParagraphBlock("p1", "Body")
        with pytest.raises(FrozenInstanceError):
            block.text = "other"  # type: ignore[misc]


class TestSectionsAndTemplates:
    def test_section(self) -> None:
        section = Section(
            id="s1",
            title="Section",
            blocks=(HeadingBlock("h1", "Sub", level=2), ParagraphBlock("p1", "Body")),
        )
        assert section.block_count == 2
        assert section.kinds() == {"heading": 1, "paragraph": 1}
        assert Section.from_dict(section.as_dict()) == section
        assert section.append(DividerBlock("d1")).block_count == 3
        assert section.with_blocks(()).blocks == ()
        with pytest.raises(ValueError, match="Unsupported block"):
            Section("s1", "Title", blocks=("nope",))  # type: ignore[arg-type]

    def test_section_validation(self) -> None:
        with pytest.raises(ValueError):
            Section("", "Title")
        with pytest.raises(ValueError):
            Section("s1", "Title", level=7)

    def test_template(self) -> None:
        template = ReportTemplate(
            id="tpl",
            name="Template",
            sections=(TemplateSection("one", "One", required=True), TemplateSection("two", "Two")),
        )
        assert template.section_ids == ("one", "two")
        assert template.required_section_ids == ("one",)
        assert template.section("one") is not None
        assert template.section("three") is None
        assert template.with_section(TemplateSection("three", "Three")).section_ids == (
            "one",
            "two",
            "three",
        )
        assert template.without_section("one").section_ids == ("two",)
        assert ReportTemplate.from_dict(template.as_dict()) == template
        with pytest.raises(ValueError, match="Duplicate template section"):
            ReportTemplate(
                id="tpl",
                name="T",
                sections=(TemplateSection("one", "A"), TemplateSection("one", "B")),
            )

    def test_cover(self) -> None:
        cover = CoverPage("Title", subtitle="Sub", author="Ada")
        assert CoverPage.from_dict(cover.as_dict()) == cover
        with pytest.raises(ValueError):
            CoverPage("")

    def test_document(self) -> None:
        document = ReportDocument(
            id="doc-1",
            title="Report",
            template_id="blank-report",
            sections=(Section("one", "One", (ParagraphBlock("p1", "Body"),)),),
            appendix=(Section("app", "Appendix", (DividerBlock("d1"),)),),
            metadata={"client": "ACME"},
        )
        assert document.block_count == 2
        assert document.section_ids == ("one", "app")
        assert document.all_sections[1].id == "app"
        assert document.section("app") is not None
        assert document.section("missing") is None
        restored = ReportDocument.from_dict(document.as_dict())
        assert restored == document
        updated = document.with_section(Section("two", "Two"))
        assert updated.section_ids == ("one", "two", "app")
        assert document.without_section("app").section_ids == ("one",)
        assert document.with_theme("print-mono").theme_id == "print-mono"
        assert document.with_layout(PageLayout(size=PageSize.LETTER)).layout.size is PageSize.LETTER
        assert document.next_revision().revision == 2
        assert document.summary()["block_count"] == 2

    def test_document_cover_page_derivation(self) -> None:
        document = ReportDocument(
            id="doc-1",
            title="Report",
            template_id="blank-report",
            subtitle="Sub",
            author="Ada",
        )
        cover = document.cover_page()
        assert cover.title == "Report"
        assert cover.author == "Ada"
        explicit = CoverPage("Report", author="Grace")
        assert (
            ReportDocument(
                id="doc-1", title="Report", template_id="blank-report", cover=explicit
            ).cover_page()
            == explicit
        )

    def test_document_duplicate_sections(self) -> None:
        with pytest.raises(ValueError, match="Duplicate document section"):
            ReportDocument(
                id="doc-1",
                title="Report",
                template_id="blank-report",
                sections=(Section("dup", "A"),),
                appendix=(Section("dup", "B"),),
            )


class TestPaginationModels:
    def test_placed_block(self) -> None:
        whole = PlacedBlock("p1", BlockKind.PARAGRAPH, lines=4)
        assert not whole.continued
        assert not whole.continued_from_previous
        split = PlacedBlock("p1", "paragraph", lines=2, part=1, parts=2)
        assert split.continued
        assert PlacedBlock("p1", "paragraph", 2, part=2, parts=2).continued_from_previous
        with pytest.raises(ValueError):
            PlacedBlock("p1", "paragraph", lines=2, part=3, parts=2)

    def test_page(self) -> None:
        page = Page(
            number=1,
            kind=PageKind.CONTENT,
            blocks=(PlacedBlock("a", "paragraph", 3), PlacedBlock("b", "code", 2)),
            capacity=10,
        )
        assert page.used_lines == 5
        assert page.remaining_lines == 5
        assert not page.is_empty
        assert page.fill_ratio == 0.5
        assert page.block_ids() == ("a", "b")
        assert Page(2, "toc").is_empty
        with pytest.raises(ValueError, match="exceeds its capacity"):
            Page(1, "content", (PlacedBlock("a", "paragraph", 11),), capacity=10)

    def test_overflow_notice(self) -> None:
        notice = OverflowNotice("b1", "Too tall", lines=80, capacity=40)
        assert notice.as_dict()["capacity"] == 40
        with pytest.raises(ValueError):
            OverflowNotice("b1", "Too tall", lines=0, capacity=40)

    def test_toc_entry(self) -> None:
        entry = TocEntry("s1", "Section", 4, level=2, appendix=True)
        assert entry.as_dict()["page"] == 4
        with pytest.raises(ValueError):
            TocEntry("s1", "Section", 0)

    def test_pagination(self) -> None:
        pages = (
            Page(1, PageKind.COVER, (), capacity=10, numbered=False),
            Page(2, PageKind.TOC, (), capacity=10),
            Page(
                3,
                PageKind.CONTENT,
                (PlacedBlock("a", "paragraph", 3),),
                capacity=10,
            ),
        )
        pagination = Pagination(
            theme_id="print-classic",
            layout=PageLayout(),
            pages=pages,
            toc=(TocEntry("s1", "One", 3),),
            section_pages={"s1": 3},
            capacity_lines=10,
            total_lines=3,
        )
        assert pagination.page_count == 3
        assert len(pagination.numbered_pages) == 2
        assert pagination.page(2) == pages[1]
        assert pagination.page(0) is None
        assert pagination.page_for("s1") == 3
        assert pagination.page_for("nope") is None
        assert len(pagination.pages_of_kind("content")) == 1
        assert pagination.toc_entry("s1") == TocEntry("s1", "One", 3)
        assert not pagination.has_overflow
        assert len(pagination.checksum()) == 64

    def test_pagination_requires_contiguous_pages(self) -> None:
        with pytest.raises(ValueError, match="contiguously"):
            Pagination(
                theme_id="print-classic",
                layout=PageLayout(),
                pages=(Page(2, PageKind.CONTENT, (), capacity=10),),
            )

    def test_rendered_report(self) -> None:
        pagination = Pagination(theme_id="print-classic", layout=PageLayout())
        rendered = RenderedReport(
            document_id="doc-1",
            pagination=pagination,
            markdown="# Title\n",
            html="<h1>Title</h1>\n",
            text="TITLE\n",
        )
        assert rendered.body("md") == "# Title\n"
        assert rendered.body(ExportFormat.HTML) == "<h1>Title</h1>\n"
        assert rendered.body("text") == "TITLE\n"
        assert rendered.formats == (
            ExportFormat.MARKDOWN,
            ExportFormat.HTML,
            ExportFormat.TEXT,
        )
        assert rendered.line_counts() == {"markdown": 1, "html": 1, "text": 1}
        assert "markdown" in rendered.as_dict()
        assert "markdown" not in rendered.as_dict(include_bodies=False)

    def test_composed_section_and_composition(self) -> None:
        document = ReportDocument(id="doc-1", title="R", template_id="blank-report")
        composed = ComposedSection(
            "s1",
            "One",
            1,
            "content",
            (ParagraphBlock("p1", "Body"),),
            page_break_before=True,
        )
        assert composed.block_count == 1
        assert composed.as_dict()["page_break_before"] is True
        composition = Composition(
            document=document,
            theme=THEME_PRINT_CLASSIC,
            layout=PageLayout(),
            sections=(composed,),
        )
        assert composition.block_count == 1
        assert composition.section_ids == ("s1",)
        assert composition.as_dict()["theme_id"] == "print-classic"


class TestModelCopies:
    def test_theme_with_palette(self) -> None:
        palette = THEME_PRINT_CLASSIC.palette.with_color("accent", "#abcdef")
        updated = THEME_PRINT_CLASSIC.with_palette(palette)
        assert updated.palette.accent == "#abcdef"
        assert updated.id == THEME_PRINT_CLASSIC.id
        assert THEME_PRINT_CLASSIC.palette.accent != "#abcdef"

    def test_page_and_placed_block_serialization(self) -> None:
        page = Page(1, "content", (PlacedBlock("p1", "paragraph", 2),), capacity=5)
        payload = page.as_dict()
        assert payload["used_lines"] == 2
        assert payload["kind"] == "content"
        assert page.blocks[0].as_dict()["parts"] == 1

    def test_section_with_blocks_and_append_preserve_type(self) -> None:
        section = Section("s1", "One", (ParagraphBlock("p1", "a"),))
        replaced = section.with_blocks((ParagraphBlock("p2", "b"),))
        assert replaced.blocks[0].block_id == "p2"
        assert section.append(DividerBlock("d1")).blocks[-1].kind is BlockKind.DIVIDER
