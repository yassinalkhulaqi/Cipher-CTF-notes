"""Tests for Markdown, HTML and text report rendering."""

from __future__ import annotations

from redscribe.v6.report_studio.layout import paginate
from redscribe.v6.report_studio.render import (
    code_fence,
    compose_html,
    compose_markdown,
    compose_text,
    escape_html,
    escape_markdown,
    export_body,
    page_anchor,
    render_block_html,
    render_block_markdown,
    render_block_text,
    render_report,
    rendered_checksum,
    slugify,
    theme_css,
)
from redscribe.v6.report_studio.types import (
    THEME_PRINT_CLASSIC,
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
    sections: tuple[Section, ...] | None = None,
    *,
    appendix: tuple[Section, ...] = (),
    include_cover: bool = True,
    include_toc: bool = True,
    layout: PageLayout = LAYOUT,
) -> Composition:
    document = ReportDocument(
        id="doc-1",
        title="Security report",
        template_id="blank-report",
        subtitle="Q4 engagement",
        author="Ada Lovelace",
        organization="RedScribe",
        classification="INTERNAL",
        date_label="2026-12-17",
        layout=layout,
        include_cover=include_cover,
        include_toc=include_toc,
        sections=sections
        if sections is not None
        else (
            Section(
                "one",
                "First section",
                (
                    ParagraphBlock("p1", "Body text with <script>alert(1)</script> and *stars*."),
                    CodeBlock("c1", "print('hi')\n```nested```", language="python", caption="Demo"),
                    TableBlock("t1", ("Name", "Value"), (("alpha|beta", "1"),), caption="Grid"),
                    ImageBlock(
                        "i1", "Architecture", caption="Figure 1", width_px=640, height_px=480
                    ),
                    FindingsBlock(
                        "f1",
                        "Findings",
                        (
                            FindingSummary("F-1", "XSS", "high", 8.2, "open", "Escape output."),
                            FindingSummary("F-2", "Headers", "low", 2.1, "triaged"),
                        ),
                    ),
                    QuoteBlock("q1", "Measure twice.", "Carpenter"),
                    ListBlock("l1", ("First", "Second"), ordered=True),
                    DividerBlock("d1"),
                    PageBreakBlock("b1", label="Appendix"),
                    HeadingBlock("h1", "Nested heading", level=2),
                ),
            ),
        ),
        appendix=appendix,
    )
    composed = tuple(
        ComposedSection(s.id, s.title, s.level, PageKind.CONTENT, s.blocks, s.page_break_before)
        for s in document.sections
    ) + tuple(
        ComposedSection(s.id, s.title, s.level, PageKind.APPENDIX, s.blocks, True)
        for s in document.appendix
    )
    return Composition(document=document, theme=THEME, layout=layout, sections=composed)


class TestEscaping:
    def test_markdown(self) -> None:
        assert escape_markdown("*bold*") == "\\*bold\\*"
        assert escape_markdown("plain text") == "plain text"
        assert escape_markdown("[link](url)") == "\\[link\\]\\(url\\)"
        assert escape_markdown("a_b `c` #d") == "a\\_b \\`c\\` \\#d"

    def test_html(self) -> None:
        assert escape_html("<script>") == "&lt;script&gt;"
        assert escape_html('a "b" & c') == "a &quot;b&quot; &amp; c"
        assert escape_html("'quoted'") == "&#x27;quoted&#x27;"

    def test_code_fence(self) -> None:
        assert code_fence("plain") == "```"
        assert code_fence("```") == "````"
        assert code_fence("a ``` b ```` c") == "`````"

    def test_slugify(self) -> None:
        assert slugify("Hello, World!") == "hello-world"
        assert slugify("  ") == "section"
        assert slugify("Über") == "ber"
        assert page_anchor("s1") == "section-s1"


class TestMarkdownBlocks:
    def test_heading(self) -> None:
        assert render_block_markdown(HeadingBlock("h1", "Title", level=1)) == "# Title"
        assert render_block_markdown(HeadingBlock("h1", "Title", level=2), 1) == "### Title"

    def test_paragraph_escaped(self) -> None:
        assert render_block_markdown(ParagraphBlock("p1", "a *b* [c]")) == "a \\*b\\* \\[c\\]"

    def test_code(self) -> None:
        rendered = render_block_markdown(CodeBlock("c1", "```\nx", language="python"))
        assert rendered.startswith("````python")
        assert rendered.endswith("````")
        with_caption = render_block_markdown(CodeBlock("c1", "x", caption="Cap"))
        assert with_caption.startswith("*Cap*")

    def test_table(self) -> None:
        rendered = render_block_markdown(
            TableBlock("t1", ("A", "B"), (("1|2", "3"),), caption="Cap")
        )
        assert "*Cap*" in rendered
        assert "| A | B |" in rendered
        assert "| --- | --- |" in rendered
        assert "1\\|2" in rendered

    def test_image_placeholder(self) -> None:
        rendered = render_block_markdown(ImageBlock("i1", "Diagram", caption="Cap"))
        assert "**Image:** Diagram" in rendered
        assert "image/png" in rendered
        assert "*Cap*" in rendered
        assert "![" not in rendered

    def test_findings(self) -> None:
        block = FindingsBlock(
            "f1",
            "Findings",
            (FindingSummary("F-1", "XSS <b>", "high", 8.2, "open", "Escape *output*."),),
        )
        rendered = render_block_markdown(block)
        assert "### Findings" in rendered
        assert "| HIGH | 8.2 |" in rendered
        assert "\\<b\\>" in rendered
        assert "Escape \\*output\\*" in rendered

    def test_quote_list_divider_break(self) -> None:
        assert render_block_markdown(QuoteBlock("q1", "One\nTwo", "Me")) == "> One\n> Two\n> -- Me"
        assert render_block_markdown(ListBlock("l1", ("a", "b"))) == "- a\n- b"
        assert render_block_markdown(ListBlock("l1", ("a",), ordered=True)) == "1. a"
        assert render_block_markdown(DividerBlock("d1")) == "---"
        assert (
            render_block_markdown(PageBreakBlock("b1", label="Next")) == "<!-- page-break Next -->"
        )


class TestHtmlBlocks:
    def test_heading_and_anchor(self) -> None:
        rendered = render_block_html(HeadingBlock("h1", "Title", level=1), anchor="section-one")
        assert rendered == '<h2 class="rs-heading rs-heading--2" id="section-one">Title</h2>'

    def test_paragraph_escaped(self) -> None:
        rendered = render_block_html(ParagraphBlock("p1", "<script>alert(1)</script>"))
        assert "<script>" not in rendered
        assert "&lt;script&gt;" in rendered
        assert 'class="rs-paragraph rs-align-left"' in rendered

    def test_code(self) -> None:
        rendered = render_block_html(CodeBlock("c1", "<b>", language="html", caption="Cap"))
        assert "<figcaption>Cap</figcaption>" in rendered
        assert "&lt;b&gt;" in rendered
        assert "language-html" in rendered

    def test_table(self) -> None:
        rendered = render_block_html(TableBlock("t1", ("A",), (("<td>",),), caption="Cap"))
        assert "<caption>Cap</caption>" in rendered
        assert '<th scope="col">A</th>' in rendered
        assert "&lt;td&gt;" in rendered

    def test_image_placeholder_has_no_source(self) -> None:
        rendered = render_block_html(ImageBlock("i1", "Alt <text>", width_px=10, height_px=20))
        assert "<img" not in rendered
        assert "src=" not in rendered
        assert 'role="img"' in rendered
        assert 'aria-label="Alt &lt;text&gt;"' in rendered
        assert "image/png - 10x20" in rendered

    def test_findings_severity(self) -> None:
        rendered = render_block_html(
            FindingsBlock("f1", "Findings", (FindingSummary("F-1", "XSS", "critical", 9.8),))
        )
        assert "rs-severity--critical" in rendered
        assert "CRITICAL" in rendered
        assert "<strong>XSS</strong>" in rendered

    def test_quote_list_divider_break(self) -> None:
        assert "<footer>Me</footer>" in render_block_html(QuoteBlock("q1", "Hi", "Me"))
        assert '<ol class="rs-list">' in render_block_html(ListBlock("l1", ("a",), ordered=True))
        assert '<ul class="rs-list">' in render_block_html(ListBlock("l2", ("a",)))
        assert 'class="rs-divider"' in render_block_html(DividerBlock("d1"))
        assert 'role="separator"' in render_block_html(PageBreakBlock("b1"))


class TestTextBlocks:
    def test_heading(self) -> None:
        lines = render_block_text(HeadingBlock("h1", "Title", level=1), 20)
        assert lines[0] == "TITLE"
        assert lines[1] == "=" * 5

    def test_paragraph_wraps(self) -> None:
        lines = render_block_text(ParagraphBlock("p1", "word " * 30), 30)
        assert len(lines) > 1
        assert all(len(line) <= 30 for line in lines)
        assert render_block_text(ParagraphBlock("p1", "abc"), 1) == ("abc",)

    def test_code_indented(self) -> None:
        lines = render_block_text(CodeBlock("c1", "abcdefghij", caption="Cap"), 24)
        assert lines[0] == "Cap"
        assert lines[1] == "  abcdefghij"

    def test_table_aligned(self) -> None:
        lines = render_block_text(TableBlock("t1", ("A", "B"), (("1", "22"),)), 40)
        assert lines[0].startswith("A")
        assert " | " in lines[0]
        assert set(lines[1]) <= {"-", "+"}

    def test_image_box(self) -> None:
        lines = render_block_text(ImageBlock("i1", "Alt", caption="Cap"), 40)
        assert lines[0].startswith("+")
        assert any("[image]" in line for line in lines)
        assert lines[-1] == "Cap"

    def test_findings(self) -> None:
        lines = render_block_text(
            FindingsBlock(
                "f1",
                "Findings",
                (FindingSummary("F-1", "XSS", "high", 8.2, "open", "Escape output now."),),
            ),
            60,
        )
        assert lines[0] == "FINDINGS"
        assert any("[HIGH] 8.2 XSS (open)" in line for line in lines)
        assert any(line.startswith("  Escape") for line in lines)

    def test_quote_list_divider(self) -> None:
        assert render_block_text(QuoteBlock("q1", "Hi", "Me"), 20) == ("> Hi", "> -- Me")
        lines = render_block_text(ListBlock("l1", ("one", "two"), ordered=True), 20)
        assert lines[0].startswith("1. one")
        assert lines[1].startswith("2. two")
        assert render_block_text(DividerBlock("d1"), 20) == ("-" * 24,)
        assert "page break" in render_block_text(PageBreakBlock("b1", "Next"), 20)[0]

    def test_minimum_width(self) -> None:
        lines = render_block_text(ParagraphBlock("p1", "abc"), 1)
        assert lines == ("abc",)
        assert len(render_block_text(ParagraphBlock("p1", "word " * 10), 1)[0]) >= 12


class TestThemeCss:
    def test_contains_tokens_and_page(self) -> None:
        css = theme_css(THEME, LAYOUT)
        assert "--rs-color-ink:" in css
        assert "@page" in css
        assert "size: A4 portrait" in css
        assert "margin: 56.0pt" in css
        assert "http" not in css
        assert "</style>" not in css
        assert ".rs-page" in css

    def test_reflects_layout(self) -> None:
        css = theme_css(THEME, PageLayout(size=LAYOUT.size, margins=Margins.uniform(20)))
        assert "--rs-margin-top: 20.0pt" in css
        assert "margin: 20.0pt" in css


class TestCompose:
    def _composed(self) -> tuple[Composition, object]:
        composition = make_composition()
        pagination = paginate(composition)
        return composition, pagination

    def test_markdown(self) -> None:
        composition, pagination = self._composed()
        text = compose_markdown(composition.document, pagination)  # type: ignore[arg-type]
        assert text.startswith("# Security report")
        assert "*Q4 engagement*" in text
        assert "## Contents" in text
        assert "<!-- page " in text
        assert "# First section" in text
        assert "\\<script\\>" in text
        assert text.endswith("\n")

    def test_html(self) -> None:
        composition, pagination = self._composed()
        text = compose_html(composition.document, composition, pagination)  # type: ignore[arg-type]
        assert text.startswith("<!DOCTYPE html>")
        assert '<html lang="en">' in text
        assert "<style>" in text
        assert "</style>" in text
        assert 'class="rs-cover"' in text
        assert 'class="rs-toc"' in text
        assert 'href="#section-one"' in text
        assert "<script>" not in text
        assert "&lt;script&gt;" in text
        assert "src=" not in text
        assert text.count('class="rs-page ') >= 1

    def test_text(self) -> None:
        composition, pagination = self._composed()
        text = compose_text(composition.document, composition, pagination)  # type: ignore[arg-type]
        assert "SECURITY REPORT" in text
        assert "CONTENTS" in text
        assert "-- page " in text
        assert "First section" in text or "FIRST SECTION" in text

    def test_text_shows_continuation(self) -> None:
        tight = PageLayout(margins=Margins.uniform(220))
        long_section = Section("long", "Long", (ParagraphBlock("p1", "word " * 3000),))
        composition = make_composition(
            (long_section,), include_cover=False, include_toc=False, layout=tight
        )
        pagination = paginate(composition)
        text = compose_text(composition.document, composition, pagination)
        assert "(continued)" in text

    def test_render_report(self) -> None:
        composition, pagination = self._composed()
        rendered = render_report(composition.document, composition, pagination)  # type: ignore[arg-type]
        assert rendered.document_id == "doc-1"
        assert rendered.pagination is pagination
        assert export_body(rendered, "md") == rendered.markdown
        assert len(rendered_checksum(rendered)) == 64
        assert rendered_checksum(rendered) == rendered_checksum(rendered)


class TestPageProjection:
    def test_html_has_one_wrapper_per_content_page(self) -> None:
        composition = make_composition()
        pagination = paginate(composition)
        text = compose_html(composition.document, composition, pagination)
        content_pages = [
            page for page in pagination.pages if page.kind.value not in {"cover", "toc"}
        ]
        assert text.count('class="rs-page rs-page--') == len(content_pages)
        for page in content_pages:
            assert f'id="page-{page.number}"' in text

    def test_cover_and_toc_render_once(self) -> None:
        composition = make_composition()
        pagination = paginate(composition)
        text = compose_html(composition.document, composition, pagination)
        assert text.count('class="rs-cover"') == 1
        assert text.count('class="rs-toc"') == 1

    def test_text_table_truncates_wide_cells(self) -> None:
        block = TableBlock(
            "t1",
            ("A", "B"),
            (("x" * 200, "y" * 200),),
        )
        lines = render_block_text(block, 30)
        assert all(len(line) <= 34 for line in lines)
        assert any("x" in line and "y" in line for line in lines)
