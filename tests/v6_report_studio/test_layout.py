"""Tests for measurement and deterministic pagination."""

from __future__ import annotations

from redscribe.v6.report_studio.layout import (
    BlockMeasure,
    FlowEntry,
    body_width_chars,
    build_flow,
    chars_per_line,
    flow_pages,
    hard_wrap,
    measure_block,
    page_capacity,
    paginate,
    pagination_checksum,
    split_plan,
    toc_entries_for,
    toc_line_count,
    toc_page_count,
    wrap_text,
)
from redscribe.v6.report_studio.types import (
    THEME_PRINT_CLASSIC,
    THEME_PRINT_CONTRAST,
    CodeBlock,
    ComposedSection,
    Composition,
    DividerBlock,
    FindingsBlock,
    FindingSummary,
    HeadingBlock,
    ImageBlock,
    ListBlock,
    Margins,
    PageBreakBlock,
    PageKind,
    PageLayout,
    ParagraphBlock,
    QuoteBlock,
    ReportDocument,
    Section,
    TableBlock,
)

THEME = THEME_PRINT_CLASSIC
LAYOUT = PageLayout()


def make_composition(
    blocks: tuple[object, ...] = (),
    *,
    sections: int = 1,
    layout: PageLayout = LAYOUT,
    include_cover: bool = False,
    include_toc: bool = False,
    appendix: bool = False,
) -> Composition:
    document = ReportDocument(
        id="doc-1",
        title="Report",
        template_id="blank-report",
        layout=layout,
        include_cover=include_cover,
        include_toc=include_toc,
    )
    composed = tuple(
        ComposedSection(
            section_id=f"s{index}",
            title=f"Section {index}",
            level=1,
            page_kind=PageKind.APPENDIX if appendix and index == sections - 1 else PageKind.CONTENT,
            blocks=blocks if index == 0 else (),  # type: ignore[arg-type]
        )
        for index in range(sections)
    )
    return Composition(document=document, theme=THEME, layout=layout, sections=composed)


class TestWrapText:
    def test_basic(self) -> None:
        assert wrap_text("alpha beta gamma", 10) == ("alpha beta", "gamma")

    def test_exact_fit(self) -> None:
        assert wrap_text("alpha beta", 10) == ("alpha beta",)

    def test_long_word_is_hard_wrapped(self) -> None:
        assert wrap_text("abcdefghij", 4) == ("abcd", "efgh", "ij")

    def test_blank_lines_preserved(self) -> None:
        assert wrap_text("one\n\nthree", 20) == ("one", "", "three")

    def test_empty_text(self) -> None:
        assert wrap_text("", 10) == ("",)

    def test_zero_width_clamped(self) -> None:
        assert wrap_text("abc", 0) == ("a", "b", "c")

    def test_hard_wrap(self) -> None:
        assert hard_wrap("abcdef", 2) == ("ab", "cd", "ef")
        assert hard_wrap("", 5) == ("",)
        assert hard_wrap("abc", 10) == ("abc",)


class TestMetrics:
    def test_chars_per_line(self) -> None:
        assert chars_per_line(100, 10) == 20
        assert chars_per_line(1, 10) == 1
        assert chars_per_line(100, 0) == 1

    def test_body_width_and_capacity(self) -> None:
        width = body_width_chars(THEME, LAYOUT)
        assert width > 50
        capacity = page_capacity(THEME, LAYOUT)
        assert capacity > 30
        assert page_capacity(THEME_PRINT_CONTRAST, LAYOUT) < capacity

    def test_measure_paragraph_grows(self) -> None:
        short = measure_block(ParagraphBlock("p1", "short"), THEME, LAYOUT)
        long = measure_block(ParagraphBlock("p2", "word " * 400), THEME, LAYOUT)
        assert short.lines == 1
        assert long.lines > short.lines
        assert long.splittable

    def test_measure_heading_keeps_with_next(self) -> None:
        measure = measure_block(HeadingBlock("h1", "Title", level=1), THEME, LAYOUT)
        assert measure.keep_with_next
        assert not measure.splittable
        assert measure.lines >= 1

    def test_measure_code(self) -> None:
        single = measure_block(CodeBlock("c1", "x = 1"), THEME, LAYOUT)
        many = measure_block(CodeBlock("c2", "x = 1\n" * 100), THEME, LAYOUT)
        assert many.lines > single.lines
        assert many.splittable

    def test_measure_table(self) -> None:
        table = TableBlock(
            "t1",
            ("Column A", "Column B"),
            tuple((f"row {index}", "value " * 4) for index in range(20)),
        )
        measure = measure_block(table, THEME, LAYOUT)
        assert measure.lines > 8
        assert measure.splittable

    def test_measure_image_uses_aspect_ratio(self) -> None:
        wide = measure_block(ImageBlock("i1", "Wide", width_px=1600, height_px=100), THEME, LAYOUT)
        tall = measure_block(ImageBlock("i2", "Tall", width_px=100, height_px=1600), THEME, LAYOUT)
        assert tall.lines > wide.lines
        assert not wide.splittable
        with_caption = measure_block(ImageBlock("i3", "Alt", caption="Caption"), THEME, LAYOUT)
        assert with_caption.lines >= measure_block(ImageBlock("i4", "Alt"), THEME, LAYOUT).lines

    def test_measure_findings(self) -> None:
        findings = FindingsBlock(
            "f1",
            "Findings",
            (
                FindingSummary("F-1", "One", "high", 8.0, summary="Summary text " * 6),
                FindingSummary("F-2", "Two", "low", 2.0),
            ),
        )
        measure = measure_block(findings, THEME, LAYOUT)
        assert measure.lines > 4
        assert measure.splittable

    def test_measure_quote_list_divider_break(self) -> None:
        assert measure_block(QuoteBlock("q1", "Quote " * 40), THEME, LAYOUT).splittable
        assert measure_block(ListBlock("l1", ("a", "b")), THEME, LAYOUT).lines >= 2
        assert measure_block(DividerBlock("d1"), THEME, LAYOUT).lines == 1
        page_break = measure_block(PageBreakBlock("b1"), THEME, LAYOUT)
        assert page_break.lines == 0
        assert page_break.is_break

    def test_measure_rejects_negative_lines(self) -> None:
        import pytest

        with pytest.raises(ValueError):
            BlockMeasure("b1", "paragraph", -1)


class TestSplitPlan:
    def test_fits_on_first_page(self) -> None:
        assert split_plan(5, 10, 10, 2, 2) == (5,)

    def test_splits_across_pages(self) -> None:
        assert split_plan(25, 10, 10, 2, 2) == (10, 10, 5)

    def test_no_room_for_orphan(self) -> None:
        assert split_plan(15, 1, 10, 2, 3) == ()

    def test_widow_moves_lines(self) -> None:
        plan = split_plan(11, 10, 10, 3, 2)
        assert plan == (8, 3)

    def test_degenerate(self) -> None:
        assert split_plan(0, 10, 10, 2, 2) == ()
        assert split_plan(5, 10, 0, 2, 2) == ()

    def test_policy_clamped_to_capacity(self) -> None:
        assert split_plan(6, 2, 3, 10, 10) == ()
        assert split_plan(6, 3, 3, 10, 10) == (3, 3)


class TestFlowPages:
    def test_single_page(self) -> None:
        result = flow_pages(
            build_flow(make_composition((ParagraphBlock("p1", "Hi"),))), THEME, LAYOUT
        )
        assert result.page_count == 1
        assert result.pages[0].block_ids() == ("section-title-s0", "p1")
        assert result.section_pages == {"s0": 1}

    def test_page_break_splits(self) -> None:
        blocks = (
            ParagraphBlock("p1", "Before"),
            PageBreakBlock("b1"),
            ParagraphBlock("p2", "After"),
        )
        result = flow_pages(build_flow(make_composition(blocks)), THEME, LAYOUT)
        assert result.page_count == 2
        assert result.pages[0].block_ids() == ("section-title-s0", "p1")
        assert result.pages[1].block_ids() == ("p2",)

    def test_page_break_before_section(self) -> None:
        composition = make_composition(sections=2)
        flow = tuple(
            FlowEntry(entry.section_id, entry.page_kind, entry.block, entry.starts_section, True)
            for entry in build_flow(composition)
        )
        result = flow_pages(flow, THEME, LAYOUT)
        assert result.page_count == 2
        assert result.section_pages == {"s0": 1, "s1": 2}

    def test_appendix_starts_new_page(self) -> None:
        composition = make_composition((ParagraphBlock("p1", "Body"),), sections=2, appendix=True)
        result = flow_pages(build_flow(composition), THEME, LAYOUT)
        assert result.page_count == 2
        assert result.pages[1].kind is PageKind.APPENDIX

    def test_long_paragraph_is_split(self) -> None:
        long_text = "word " * 3000
        result = flow_pages(
            build_flow(make_composition((ParagraphBlock("p1", long_text),))), THEME, LAYOUT
        )
        assert result.page_count > 1
        fragments = [
            block for page in result.pages for block in page.blocks if block.block_id == "p1"
        ]
        assert len(fragments) == result.page_count
        assert fragments[0].part == 1
        assert fragments[0].continued
        assert fragments[-1].part == fragments[-1].parts
        assert not fragments[-1].continued
        assert all(page.used_lines <= page.capacity for page in result.pages)

    def test_overflow_for_oversized_unsplittable(self) -> None:
        tight = PageLayout(margins=Margins.uniform(280))
        image = ImageBlock("i1", "Huge", width_px=10, height_px=10_000)
        result = flow_pages(build_flow(make_composition((image,), layout=tight)), THEME, tight)
        assert len(result.overflow) == 1
        notice = result.overflow[0]
        assert notice.block_id == "i1"
        assert notice.lines > notice.capacity

    def test_heading_keeps_with_next(self) -> None:
        capacity = page_capacity(THEME, LAYOUT)
        filler = ParagraphBlock("f1", " ".join(["word"] * (capacity * 6)))
        heading = HeadingBlock("h1", "Kept heading", level=2)
        body = ParagraphBlock("p1", "Body text")
        result = flow_pages(build_flow(make_composition((filler, heading, body))), THEME, LAYOUT)
        for page in result.pages:
            ids = page.block_ids()
            if "h1" in ids:
                position = ids.index("h1")
                assert position + 1 < len(ids) or page.number < result.page_count

    def test_empty_flow(self) -> None:
        empty = make_composition()
        empty = Composition(document=empty.document, theme=empty.theme, layout=empty.layout)
        result = flow_pages(build_flow(empty), THEME, LAYOUT)
        assert result.page_count == 0
        assert result.total_lines == 0


class TestTocMeasure:
    def test_toc_lines_and_pages(self) -> None:
        composition = make_composition(sections=3)
        flow = flow_pages(build_flow(composition), THEME, LAYOUT)
        entries = toc_entries_for(composition, flow.section_pages, offset=0)
        lines = toc_line_count(entries, THEME, LAYOUT)
        assert lines > len(entries)
        assert toc_page_count(entries, THEME, LAYOUT) == 1
        assert toc_page_count((), THEME, LAYOUT) == 0


class TestPaginate:
    def test_cover_toc_and_content(self) -> None:
        composition = make_composition(
            (ParagraphBlock("p1", "Body"),), include_cover=True, include_toc=True
        )
        pagination = paginate(composition)
        assert [page.kind for page in pagination.pages] == [
            PageKind.COVER,
            PageKind.TOC,
            PageKind.CONTENT,
        ]
        assert not pagination.pages[0].numbered
        assert pagination.pages[0].is_empty
        assert pagination.toc[0].page == 3
        assert pagination.page_for("s0") == 3

    def test_no_cover_or_toc(self) -> None:
        pagination = paginate(make_composition())
        assert pagination.page_count == 1
        assert pagination.toc == ()
        assert pagination.pages[0].kind is PageKind.CONTENT

    def test_toc_offset_with_multiple_toc_pages(self) -> None:
        tight = PageLayout(margins=Margins.uniform(250))
        composition = make_composition(
            sections=30, layout=tight, include_cover=True, include_toc=True
        )
        pagination = paginate(composition)
        toc_pages = len(pagination.pages_of_kind(PageKind.TOC))
        assert toc_pages >= 2
        first_content = pagination.pages_of_kind(PageKind.CONTENT)[0]
        assert first_content.number == 2 + toc_pages
        assert pagination.toc[0].page == first_content.number

    def test_section_pages_are_physical(self) -> None:
        composition = make_composition(sections=3, include_cover=True, include_toc=True)
        pagination = paginate(composition)
        for entry in pagination.toc:
            assert pagination.page_for(entry.section_id) == entry.page
            assert pagination.page(entry.page) is not None

    def test_deterministic(self) -> None:
        composition = make_composition(
            (ParagraphBlock("p1", "word " * 500), TableBlock("t1", ("A",), (("1",),))),
            include_cover=True,
            include_toc=True,
        )
        first = paginate(composition)
        second = paginate(composition)
        assert first.as_dict() == second.as_dict()
        assert pagination_checksum(first) == pagination_checksum(second)

    def test_checksum_changes_with_layout(self) -> None:
        composition = make_composition(include_cover=True)
        other = make_composition(
            layout=PageLayout(size=composition.layout.size), include_cover=False
        )
        assert pagination_checksum(paginate(composition)) != pagination_checksum(paginate(other))

    def test_appendix_pages_and_toc(self) -> None:
        document = ReportDocument(
            id="doc-1",
            title="Report",
            template_id="blank-report",
            sections=(Section("main", "Main", (ParagraphBlock("p1", "Body"),)),),
            appendix=(Section("extra", "Extra data", (ParagraphBlock("p2", "More"),)),),
            include_toc=True,
        )
        composition = Composition(
            document=document,
            theme=THEME,
            layout=document.layout,
            sections=(
                ComposedSection("main", "Main", 1, "content", document.sections[0].blocks),
                ComposedSection("extra", "Extra data", 1, "appendix", document.appendix[0].blocks),
            ),
        )
        pagination = paginate(composition)
        appendix_pages = pagination.pages_of_kind(PageKind.APPENDIX)
        assert len(appendix_pages) == 1
        entry = pagination.toc_entry("extra")
        assert entry is not None
        assert entry.appendix
        assert entry.page == appendix_pages[0].number


class TestPolicyPlacement:
    def _tight(self) -> PageLayout:
        return PageLayout(margins=Margins.uniform(240))

    def test_fragments_respect_widow_and_orphan(self) -> None:
        layout = self._tight()
        long_text = " ".join(["word"] * 900)
        composition = make_composition((ParagraphBlock("p1", long_text),), layout=layout)
        result = flow_pages(
            build_flow(composition),
            THEME,
            layout,
            widow_lines=3,
            orphan_lines=3,
        )
        fragments = [
            block for page in result.pages for block in page.blocks if block.block_id == "p1"
        ]
        assert len(fragments) > 1
        for position, fragment in enumerate(fragments):
            if position < len(fragments) - 1:
                assert fragment.lines >= 3
            if position > 0:
                assert fragment.lines >= 3

    def test_widow_never_strands_one_line(self) -> None:
        assert split_plan(11, 10, 10, 3, 2) == (8, 3)
        assert all(chunk >= 3 for chunk in split_plan(31, 10, 10, 3, 2)[1:])

    def test_narrow_page_has_fewer_chars(self) -> None:
        wide = body_width_chars(THEME, PageLayout())
        narrow = body_width_chars(THEME, self._tight())
        assert narrow < wide

    def test_section_pages_recorded_for_every_section(self) -> None:
        composition = make_composition(sections=4, include_toc=True)
        pagination = paginate(composition)
        assert set(pagination.section_pages) == {f"s{index}" for index in range(4)}
