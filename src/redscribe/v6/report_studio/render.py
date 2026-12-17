"""Self-contained renderers for the three report studio export formats.

Every renderer escapes user content:

* Markdown escapes the punctuation that would otherwise start emphasis,
  links, headings or tables, and code fences are sized past any backtick run
  already present in a listing.
* HTML escapes text and attributes with :func:`html.escape`, never embeds
  external assets and builds its stylesheet exclusively from validated theme
  tokens (hex colors, numeric sizes), so user text can never reach CSS.
* Plain text renders to a fixed character grid with no markup at all.

The HTML and text previews follow the pagination produced by
:mod:`redscribe.v6.report_studio.layout`: each content page becomes a page
wrapper and blocks split across pages are shown as continuations.
"""

from __future__ import annotations

import html
import math
import re
from collections.abc import Iterable, Mapping, Sequence

from redscribe.v6.report_studio.layout import body_width_chars, hard_wrap, wrap_text
from redscribe.v6.report_studio.types import (
    BlockLike,
    CodeBlock,
    Composition,
    DividerBlock,
    ExportFormat,
    FindingsBlock,
    HeadingBlock,
    ImageBlock,
    ListBlock,
    Page,
    PageBreakBlock,
    PageKind,
    PageLayout,
    Pagination,
    ParagraphBlock,
    PlacedBlock,
    QuoteBlock,
    RenderedReport,
    ReportDocument,
    TableBlock,
    Theme,
    TocEntry,
    canonical_json,
)

MAX_TEXT_WIDTH = 100
MIN_TEXT_WIDTH = 24
CODE_INDENT = "  "
QUOTE_PREFIX = "> "
CONTINUATION_LABEL = "(continued)"
IMAGE_BOX_MAX = 60

_MARKDOWN_SPECIALS = frozenset("\\`*_{}[]()#+-.!|>~<")
_BACKTICK_RUN = re.compile(r"`+")


def escape_markdown(text: str) -> str:
    """Escape Markdown control punctuation in user text."""
    return "".join(f"\\{char}" if char in _MARKDOWN_SPECIALS else char for char in text)


def escape_html(text: str) -> str:
    """Escape text for HTML element content and quoted attributes."""
    return html.escape(text, quote=True)


def code_fence(code: str) -> str:
    """Return a backtick fence longer than any run inside the code."""
    longest = max((len(run) for run in _BACKTICK_RUN.findall(code)), default=0)
    return "`" * max(3, longest + 1)


def slugify(text: str) -> str:
    """Return a stable lowercase anchor slug."""
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.strip().casefold()).strip("-")
    return cleaned or "section"


def page_anchor(section_id: str) -> str:
    """Return the HTML anchor for a section."""
    return f"section-{section_id}"


def _align_class(align: object) -> str:
    value = getattr(align, "value", str(align))
    return value if value in {"left", "center", "right", "justify"} else "left"


def _image_meta(block: ImageBlock) -> str:
    dimensions = f"{block.width_px}x{block.height_px}" if block.has_dimensions else "size unknown"
    return f"{block.mime} - {dimensions}"


def render_block_markdown(block: BlockLike, level_offset: int = 0) -> str:
    """Render one block as Markdown with all user text escaped."""
    if isinstance(block, HeadingBlock):
        level = max(1, min(6, block.level + level_offset))
        return f"{'#' * level} {escape_markdown(block.text)}"
    if isinstance(block, ParagraphBlock):
        return escape_markdown(block.text)
    if isinstance(block, CodeBlock):
        fence = code_fence(block.code)
        caption = f"*{escape_markdown(block.caption)}*\n\n" if block.caption else ""
        language = block.language.strip()
        return f"{caption}{fence}{language}\n{block.code}\n{fence}"
    if isinstance(block, TableBlock):
        lines: list[str] = []
        if block.caption:
            lines.extend([f"*{escape_markdown(block.caption)}*", ""])
        header = " | ".join(escape_markdown(column) for column in block.columns)
        lines.append(f"| {header} |")
        lines.append(f"| {' | '.join('---' for _ in block.columns)} |")
        for row in block.rows:
            cells = " | ".join(escape_markdown(cell) for cell in row)
            lines.append(f"| {cells} |")
        return "\n".join(lines)
    if isinstance(block, ImageBlock):
        lines = [f"**Image:** {escape_markdown(block.alt)}"]
        lines.append(f"`{block.mime}` - {_image_meta(block)}")
        if block.caption:
            lines.append(f"*{escape_markdown(block.caption)}*")
        return "\n".join(lines)
    if isinstance(block, FindingsBlock):
        lines = [f"### {escape_markdown(block.title)}", ""]
        lines.append("| Severity | CVSS | Finding | Status |")
        lines.append("| --- | --- | --- | --- |")
        for finding in block.findings:
            summary = (
                f"{escape_markdown(finding.title)} - {escape_markdown(finding.summary)}"
                if finding.summary
                else escape_markdown(finding.title)
            )
            lines.append(
                f"| {escape_markdown(finding.severity_label)} | {finding.cvss:.1f} "
                f"| {summary} | {escape_markdown(finding.status)} |"
            )
        if block.caption:
            lines.extend(["", f"*{escape_markdown(block.caption)}*"])
        return "\n".join(lines)
    if isinstance(block, QuoteBlock):
        quoted = "\n".join(f"> {escape_markdown(line)}" for line in block.text.splitlines())
        if block.attribution:
            quoted += f"\n> -- {escape_markdown(block.attribution)}"
        return quoted
    if isinstance(block, ListBlock):
        rows = []
        for index, item in enumerate(block.items):
            marker = f"{index + 1}." if block.ordered else "-"
            rows.append(f"{marker} {escape_markdown(item)}")
        return "\n".join(rows)
    if isinstance(block, PageBreakBlock):
        label = f" {escape_markdown(block.label)}" if block.label else ""
        return f"<!-- page-break{label} -->"
    if isinstance(block, DividerBlock):
        return "---"
    return ""


def render_block_html(block: BlockLike, *, anchor: str = "") -> str:
    """Render one block as escaped, asset-free HTML."""
    if isinstance(block, HeadingBlock):
        level = max(1, min(6, block.level + 1))
        attribute = f' id="{escape_html(anchor)}"' if anchor else ""
        return (
            f'<h{level} class="rs-heading rs-heading--{level}"{attribute}>'
            f"{escape_html(block.text)}</h{level}>"
        )
    if isinstance(block, ParagraphBlock):
        return (
            f'<p class="rs-paragraph rs-align-{_align_class(block.align)}">'
            f"{escape_html(block.text)}</p>"
        )
    if isinstance(block, CodeBlock):
        caption = f"<figcaption>{escape_html(block.caption)}</figcaption>" if block.caption else ""
        language = block.language.strip() or "text"
        return (
            f'<figure class="rs-code">{caption}<pre><code class="language-'
            f'{escape_html(language)}">{escape_html(block.code)}</code></pre></figure>'
        )
    if isinstance(block, TableBlock):
        caption = f"<caption>{escape_html(block.caption)}</caption>" if block.caption else ""
        head = "".join(f'<th scope="col">{escape_html(column)}</th>' for column in block.columns)
        body = "".join(
            "<tr>" + "".join(f"<td>{escape_html(cell)}</td>" for cell in row) + "</tr>"
            for row in block.rows
        )
        return (
            f'<table class="rs-table">{caption}<thead><tr>{head}</tr></thead>'
            f"<tbody>{body}</tbody></table>"
        )
    if isinstance(block, ImageBlock):
        meta = escape_html(_image_meta(block))
        caption = f"<figcaption>{escape_html(block.caption)}</figcaption>" if block.caption else ""
        return (
            f'<figure class="rs-image" role="img" aria-label="{escape_html(block.alt)}">'
            f'<div class="rs-image-placeholder" aria-hidden="true">'
            f'<span class="rs-image-alt">{escape_html(block.alt)}</span>'
            f'<span class="rs-image-meta">{meta}</span></div>{caption}</figure>'
        )
    if isinstance(block, FindingsBlock):
        rows = []
        for finding in block.findings:
            rows.append(
                "<tr>"
                f'<td><span class="rs-severity rs-severity--{finding.severity.value}">'
                f"{escape_html(finding.severity_label)}</span></td>"
                f"<td>{finding.cvss:.1f}</td>"
                f"<td><strong>{escape_html(finding.title)}</strong>"
                f"{(': ' + escape_html(finding.summary)) if finding.summary else ''}</td>"
                f"<td>{escape_html(finding.status)}</td>"
                "</tr>"
            )
        caption = f"<caption>{escape_html(block.caption)}</caption>" if block.caption else ""
        return (
            f'<section class="rs-findings"><h3>{escape_html(block.title)}</h3>'
            f'<table class="rs-table rs-findings-table">{caption}'
            '<thead><tr><th scope="col">Severity</th><th scope="col">CVSS</th>'
            '<th scope="col">Finding</th><th scope="col">Status</th></tr></thead>'
            f"<tbody>{''.join(rows)}</tbody></table></section>"
        )
    if isinstance(block, QuoteBlock):
        attribution = (
            f"<footer>{escape_html(block.attribution)}</footer>" if block.attribution else ""
        )
        return (
            f'<blockquote class="rs-quote"><p>{escape_html(block.text)}</p>'
            f"{attribution}</blockquote>"
        )
    if isinstance(block, ListBlock):
        tag = "ol" if block.ordered else "ul"
        items = "".join(f"<li>{escape_html(item)}</li>" for item in block.items)
        return f'<{tag} class="rs-list">{items}</{tag}>'
    if isinstance(block, PageBreakBlock):
        label = escape_html(block.label or "Page break")
        return f'<div class="rs-page-break" role="separator" aria-label="{label}"></div>'
    if isinstance(block, DividerBlock):
        return '<hr class="rs-divider">'
    return ""


def render_block_text(block: BlockLike, width: int = 80) -> tuple[str, ...]:
    """Render one block as plain text lines on a fixed character grid."""
    limit = max(MIN_TEXT_WIDTH, width)
    if isinstance(block, HeadingBlock):
        title = block.text.strip()
        if block.level == 1:
            title = title.upper()
        heading_lines = wrap_text(title, limit)
        underline_char = {1: "=", 2: "-", 3: "~"}.get(block.level, "-")
        return (*heading_lines, underline_char * min(limit, max(4, len(title))))
    if isinstance(block, ParagraphBlock):
        return wrap_text(block.text, limit)
    if isinstance(block, CodeBlock):
        caption = wrap_text(block.caption, limit) if block.caption else ()
        body: list[str] = []
        for line in block.code.splitlines() or [""]:
            body.extend(CODE_INDENT + chunk for chunk in hard_wrap(line, limit - len(CODE_INDENT)))
        return (*caption, *body)
    if isinstance(block, TableBlock):
        return _render_table_text(block, limit)
    if isinstance(block, ImageBlock):
        box_width = min(limit, max(30, IMAGE_BOX_MAX))
        inner = box_width - 4
        alt = wrap_text(block.alt, inner)
        meta = wrap_text(_image_meta(block), inner)
        border = "+" + "-" * (box_width - 2) + "+"
        rows = [border, f"| {'[image]'.ljust(inner)} |"]
        rows.extend(f"| {line.ljust(inner)} |" for line in alt)
        rows.extend(f"| {line.ljust(inner)} |" for line in meta)
        rows.append(border)
        caption = wrap_text(block.caption, limit) if block.caption else ()
        return (*rows, *caption)
    if isinstance(block, FindingsBlock):
        finding_lines = [*wrap_text(block.title.upper(), limit)]
        for finding in block.findings:
            finding_meta = (
                f"[{finding.severity_label}] {finding.cvss:.1f} {finding.title} ({finding.status})"
            )
            finding_lines.extend(wrap_text(finding_meta, limit))
            if finding.summary:
                finding_lines.extend("  " + line for line in wrap_text(finding.summary, limit - 2))
        if block.caption:
            finding_lines.extend(wrap_text(block.caption, limit))
        return tuple(finding_lines)
    if isinstance(block, QuoteBlock):
        quote_lines = [QUOTE_PREFIX + line for line in wrap_text(block.text, limit - 2)]
        if block.attribution:
            quote_lines.append(f"{QUOTE_PREFIX}-- {block.attribution}")
        return tuple(quote_lines)
    if isinstance(block, ListBlock):
        list_lines: list[str] = []
        for index, item in enumerate(block.items):
            marker = f"{index + 1}." if block.ordered else "-"
            wrapped = wrap_text(item, max(4, limit - len(marker) - 1))
            list_lines.append(f"{marker} {wrapped[0]}")
            list_lines.extend(" " * (len(marker) + 1) + line for line in wrapped[1:])
        return tuple(list_lines)
    if isinstance(block, PageBreakBlock):
        return (f"-- page break{': ' + block.label if block.label else ''} --",)
    if isinstance(block, DividerBlock):
        return ("-" * min(limit, 40),)
    return ()


def _column_widths(
    columns: Sequence[str],
    rows: Sequence[Sequence[str]],
    budget: int,
) -> tuple[int, ...]:
    """Distribute a character budget across table columns."""
    desired = [max(3, len(column)) for column in columns]
    for row in rows:
        for index, cell in enumerate(row[: len(columns)]):
            desired[index] = max(desired[index], len(cell))
    separators = 3 * (len(columns) - 1)
    available = max(len(columns) * 3, budget - separators)
    total = sum(desired)
    if total <= available:
        return tuple(desired)
    widths = [max(3, math.floor(width * available / total)) for width in desired]
    while sum(widths) > available:
        widest = widths.index(max(widths))
        if widths[widest] <= 3:
            break
        widths[widest] -= 1
    return tuple(widths)


def _render_table_text(block: TableBlock, width: int) -> tuple[str, ...]:
    """Render a table with aligned columns into text lines."""
    widths = _column_widths(block.columns, block.rows, width)
    lines: list[str] = []
    if block.caption:
        lines.extend(wrap_text(block.caption, width))
    header = [column.ljust(width) for column, width in zip(block.columns, widths, strict=False)]
    lines.append(" | ".join(header))
    lines.append("-+-".join("-" * width for width in widths))
    for row in block.rows:
        wrapped = [
            wrap_text(cell, column_width) for cell, column_width in zip(row, widths, strict=False)
        ]
        height = max((len(cell_lines) for cell_lines in wrapped), default=1)
        for offset in range(height):
            cells = [
                (cell_lines[offset] if offset < len(cell_lines) else "").ljust(column_width)
                for cell_lines, column_width in zip(wrapped, widths, strict=False)
            ]
            lines.append(" | ".join(cells).rstrip())
    return tuple(lines)


def _cover_markdown(document: ReportDocument) -> tuple[str, ...]:
    cover = document.cover_page()
    lines = [f"# {escape_markdown(cover.title)}"]
    if cover.subtitle:
        lines.append(f"*{escape_markdown(cover.subtitle)}*")
    for label, value in (
        ("Author", cover.author),
        ("Organization", cover.organization),
        ("Classification", cover.classification),
        ("Date", cover.date_label),
    ):
        if value:
            lines.append(f"- {label}: {escape_markdown(value)}")
    return tuple(lines)


def _toc_markdown(entries: Sequence[TocEntry], title: str = "Contents") -> tuple[str, ...]:
    if not entries:
        return ()
    width = 72
    lines = [f"## {escape_markdown(title)}", ""]
    for entry in entries:
        indent = "  " * (entry.level - 1)
        label = f"{indent}{escape_markdown(entry.title)}"
        dots = max(2, width - len(indent) - len(entry.title) - len(str(entry.page)))
        lines.append(f"{label} {'.' * dots} {entry.page}")
    return tuple(lines)


def compose_markdown(document: ReportDocument, pagination: Pagination) -> str:
    """Render a complete Markdown export in document order."""
    lines: list[str] = []
    if document.include_cover:
        lines.extend(_cover_markdown(document))
        lines.append("")
    if document.include_toc:
        lines.extend(_toc_markdown(pagination.toc))
        lines.append("")
    for section in document.sections:
        marker = pagination.page_for(section.id)
        if marker is not None:
            lines.append(f"<!-- page {marker} -->")
        lines.append(f"{'#' * section.level} {escape_markdown(section.title)}")
        lines.append("")
        for block in section.blocks:
            rendered = render_block_markdown(block, level_offset=section.level)
            if rendered:
                lines.extend([rendered, ""])
    if document.appendix:
        lines.append(f"# {escape_markdown(document.appendix_title)}")
        lines.append("")
        for section in document.appendix:
            marker = pagination.page_for(section.id)
            if marker is not None:
                lines.append(f"<!-- page {marker} -->")
            lines.append(f"{'#' * max(1, min(6, section.level))} {escape_markdown(section.title)}")
            lines.append("")
            for block in section.blocks:
                rendered = render_block_markdown(block, level_offset=section.level)
                if rendered:
                    lines.extend([rendered, ""])
    return "\n".join(lines).rstrip() + "\n"


def _font_stack() -> str:
    return 'Georgia, "Times New Roman", serif'


def _mono_stack() -> str:
    return 'ui-monospace, "SFMono-Regular", Menlo, Consolas, "Liberation Mono", monospace'


def theme_css(theme: Theme, layout: PageLayout) -> str:
    """Build a print stylesheet from validated theme tokens only."""
    variables = theme.css_variables()
    declarations = "\n".join(f"  {name}: {value};" for name, value in sorted(variables.items()))
    orientation = layout.orientation.value
    return f""":root {{
{declarations}
  --rs-page-width: {layout.width_pt}pt;
  --rs-page-height: {layout.height_pt}pt;
  --rs-margin-top: {layout.margins.top}pt;
  --rs-margin-right: {layout.margins.right}pt;
  --rs-margin-bottom: {layout.margins.bottom}pt;
  --rs-margin-left: {layout.margins.left}pt;
}}
@page {{
  size: {layout.size.label} {orientation};
  margin: {layout.margins.top}pt {layout.margins.right}pt
          {layout.margins.bottom}pt {layout.margins.left}pt;
}}
* {{ box-sizing: border-box; }}
body.rs-export {{
  margin: 0;
  padding: 0;
  color: var(--rs-color-ink);
  background: var(--rs-color-surface);
  font-family: {_font_stack()};
  font-size: var(--rs-font-body);
  line-height: var(--rs-leading-body);
}}
.rs-page {{
  width: var(--rs-page-width);
  min-height: var(--rs-page-height);
  padding: var(--rs-margin-top) var(--rs-margin-right)
           var(--rs-margin-bottom) var(--rs-margin-left);
  position: relative;
  page-break-after: always;
  break-after: page;
  background: var(--rs-color-surface);
}}
.rs-page:last-of-type {{ page-break-after: auto; break-after: auto; }}
.rs-page-header, .rs-page-footer {{
  position: absolute;
  left: var(--rs-margin-left);
  right: var(--rs-margin-right);
  color: var(--rs-color-muted);
  font-size: 8pt;
  display: flex;
  justify-content: space-between;
  gap: 8pt;
}}
.rs-page-header {{ top: calc(var(--rs-margin-top) / 2); }}
.rs-page-footer {{ bottom: calc(var(--rs-margin-bottom) / 2); }}
.rs-cover {{
  display: flex;
  flex-direction: column;
  gap: 16pt;
  justify-content: center;
  min-height: calc(var(--rs-page-height) - var(--rs-margin-top) - var(--rs-margin-bottom));
  background: var(--rs-color-cover-background);
  padding: 24pt;
  border: 1pt solid var(--rs-color-rule);
}}
.rs-cover-title {{ margin: 0; font-size: 28pt; line-height: 1.15; color: var(--rs-color-ink); }}
.rs-cover-subtitle {{ margin: 0; font-size: 14pt; color: var(--rs-color-muted); }}
.rs-cover-meta {{
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 4pt 12pt;
  font-size: 10pt;
}}
.rs-cover-meta dt {{ color: var(--rs-color-muted); }}
.rs-cover-meta dd {{ margin: 0; }}
.rs-cover-classification {{
  align-self: flex-start;
  padding: 2pt 8pt;
  border: 1pt solid var(--rs-color-danger);
  color: var(--rs-color-danger);
  font-size: 9pt;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}}
.rs-toc {{ padding: 12pt 0; }}
.rs-toc h2 {{ margin: 0 0 8pt; font-size: 16pt; }}
.rs-toc ol {{ list-style: none; margin: 0; padding: 0; }}
.rs-toc li {{ display: flex; align-items: baseline; gap: 6pt; padding: 1.5pt 0; }}
.rs-toc li.rs-toc-level-2 {{ padding-left: 12pt; }}
.rs-toc li.rs-toc-level-3 {{ padding-left: 24pt; }}
.rs-toc a {{ color: inherit; text-decoration: none; }}
.rs-toc .rs-toc-leader {{ flex: 1; border-bottom: 1pt dotted var(--rs-color-rule); }}
.rs-toc-page {{ font-variant-numeric: tabular-nums; color: var(--rs-color-muted); }}
.rs-heading {{
  margin: 10pt 0 4pt;
  color: var(--rs-color-ink);
  page-break-after: avoid;
  break-after: avoid;
}}
.rs-heading--2 {{ font-size: 18pt; }}
.rs-heading--3 {{ font-size: 14pt; }}
.rs-heading--4, .rs-heading--5, .rs-heading--6 {{ font-size: 12pt; }}
.rs-paragraph {{ margin: 0 0 6pt; text-align: justify; }}
.rs-align-left {{ text-align: left; }}
.rs-align-center {{ text-align: center; }}
.rs-align-right {{ text-align: right; }}
.rs-align-justify {{ text-align: justify; }}
.rs-code {{ margin: 6pt 0; }}
.rs-code figcaption {{ font-size: 8pt; color: var(--rs-color-muted); }}
.rs-code pre {{
  margin: 0;
  padding: 6pt 8pt;
  background: var(--rs-color-code-background);
  color: var(--rs-color-code-ink);
  border-left: 2pt solid var(--rs-color-rule);
  font-family: {_mono_stack()};
  font-size: var(--rs-font-code);
  white-space: pre-wrap;
  word-break: break-word;
}}
.rs-table {{ width: 100%; border-collapse: collapse; margin: 6pt 0; font-size: 9pt; }}
.rs-table caption {{
  caption-side: top;
  text-align: left;
  color: var(--rs-color-muted);
  font-size: 8pt;
  padding-bottom: 2pt;
}}
.rs-table th, .rs-table td {{
  border: 0.5pt solid var(--rs-color-rule);
  padding: 2.5pt 4pt;
  text-align: left;
  vertical-align: top;
}}
.rs-table th {{ background: var(--rs-color-code-background); }}
.rs-image {{ margin: 8pt 0; }}
.rs-image-placeholder {{
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4pt;
  min-height: 80pt;
  border: 1pt dashed var(--rs-color-rule);
  color: var(--rs-color-muted);
  background: var(--rs-color-code-background);
  padding: 12pt;
}}
.rs-image-alt {{ font-weight: 600; color: var(--rs-color-ink); }}
.rs-image-meta {{ font-size: 8pt; font-family: {_mono_stack()}; }}
.rs-image figcaption {{ margin-top: 3pt; font-size: 8pt; color: var(--rs-color-muted); }}
.rs-severity {{
  display: inline-block;
  padding: 0.5pt 4pt;
  border-radius: 2pt;
  font-size: 7.5pt;
  font-weight: 700;
  letter-spacing: 0.04em;
}}
.rs-severity--info {{ background: #e8f0f8; color: var(--rs-color-accent); }}
.rs-severity--low {{ background: #eef4e8; color: var(--rs-color-success); }}
.rs-severity--medium {{ background: #fdf3e0; color: var(--rs-color-warning); }}
.rs-severity--high {{ background: #fbe9e2; color: var(--rs-color-danger); }}
.rs-severity--critical {{ background: var(--rs-color-danger); color: var(--rs-color-surface); }}
.rs-quote {{
  margin: 6pt 0 6pt 12pt;
  padding-left: 8pt;
  border-left: 2pt solid var(--rs-color-accent);
  color: var(--rs-color-muted);
}}
.rs-quote footer {{ font-size: 8pt; margin-top: 2pt; }}
.rs-list {{ margin: 4pt 0 6pt 16pt; padding: 0; }}
.rs-list li {{ margin: 1pt 0; }}
.rs-divider {{ border: 0; border-top: 0.5pt solid var(--rs-color-rule); margin: 8pt 0; }}
.rs-continuation {{ color: var(--rs-color-muted); font-style: italic; font-size: 8pt; }}
.rs-page-break {{ display: none; }}
@media print {{
  body.rs-export {{ background: none; }}
  .rs-page {{ box-shadow: none; }}
}}
"""


def _block_index(composition: Composition) -> dict[tuple[str, str], BlockLike]:
    index: dict[tuple[str, str], BlockLike] = {}
    for section in composition.sections:
        index[(section.section_id, f"section-title-{section.section_id}")] = HeadingBlock(
            block_id=f"section-title-{section.section_id}",
            text=section.title,
            level=section.level,
        )
        for block in section.blocks:
            index[(section.section_id, block.block_id)] = block
    return index


def _cover_html(document: ReportDocument) -> str:
    cover = document.cover_page()
    meta_rows = []
    for label, value in (
        ("Author", cover.author),
        ("Organization", cover.organization),
        ("Date", cover.date_label),
    ):
        if value:
            meta_rows.append(f"<dt>{escape_html(label)}</dt><dd>{escape_html(value)}</dd>")
    classification = (
        f'<p class="rs-cover-classification">{escape_html(cover.classification)}</p>'
        if cover.classification
        else ""
    )
    subtitle = (
        f'<p class="rs-cover-subtitle">{escape_html(cover.subtitle)}</p>' if cover.subtitle else ""
    )
    return (
        '<section class="rs-cover" aria-label="Cover page">'
        f'<h1 class="rs-cover-title">{escape_html(cover.title)}</h1>'
        f"{subtitle}{classification}"
        f'<dl class="rs-cover-meta">{"".join(meta_rows)}</dl>'
        "</section>"
    )


def _toc_html(entries: Sequence[TocEntry], title: str = "Contents") -> str:
    if not entries:
        return ""
    rows = []
    for entry in entries:
        rows.append(
            f'<li class="rs-toc-level-{entry.level}">'
            f'<a href="#{escape_html(page_anchor(entry.section_id))}">'
            f"{escape_html(entry.title)}</a>"
            '<span class="rs-toc-leader" aria-hidden="true"></span>'
            f'<span class="rs-toc-page">{entry.page}</span></li>'
        )
    return (
        f'<nav class="rs-toc" aria-label="{escape_html(title)}">'
        f"<h2>{escape_html(title)}</h2><ol>{''.join(rows)}</ol></nav>"
    )


def _page_html(
    page: Page,
    document: ReportDocument,
    index: Mapping[tuple[str, str], BlockLike],
) -> str:
    header = ""
    if document.layout.show_header:
        header_text = document.layout.header_text or document.title
        header = (
            f'<header class="rs-page-header"><span>{escape_html(header_text)}</span>'
            f"<span>{escape_html(document.organization)}</span></header>"
        )
    footer_text = document.layout.footer_text or document.classification
    number = str(page.number) if document.layout.page_numbers and page.numbered else ""
    footer = (
        f'<footer class="rs-page-footer"><span>{escape_html(footer_text)}</span>'
        f"<span>{number}</span></footer>"
        if document.layout.show_footer
        else ""
    )
    body: list[str] = []
    for placed in page.blocks:
        block = index.get((placed.section_id, placed.block_id))
        if block is None:
            continue
        if placed.part > 1:
            body.append(
                f'<p class="rs-continuation" data-block="{escape_html(placed.block_id)}">'
                f"{CONTINUATION_LABEL}</p>"
            )
            continue
        anchor = (
            page_anchor(placed.section_id)
            if placed.block_id == f"section-title-{placed.section_id}"
            else ""
        )
        body.append(render_block_html(block, anchor=anchor))
    return (
        f'<section class="rs-page rs-page--{page.kind.value}" id="page-{page.number}" '
        f'aria-label="Page {page.number}">'
        f"{header}{''.join(body)}{footer}</section>"
    )


def compose_html(
    document: ReportDocument,
    composition: Composition,
    pagination: Pagination,
) -> str:
    """Render a complete, self-contained HTML export."""
    theme = composition.theme
    layout = composition.layout
    index = _block_index(composition)
    chunks: list[str] = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{escape_html(document.title)}</title>",
        f"<style>{theme_css(theme, layout)}</style>",
        "</head>",
        '<body class="rs-export">',
        '<main class="rs-document">',
    ]
    if document.include_cover:
        chunks.append(_cover_html(document))
    if document.include_toc:
        chunks.append(_toc_html(pagination.toc))
    for page in pagination.pages:
        if page.kind in {PageKind.COVER, PageKind.TOC}:
            continue
        chunks.append(_page_html(page, document, index))
    chunks.extend(["</main>", "</body>", "</html>"])
    return "\n".join(chunks) + "\n"


def _dot_leader(title: str, page: int, width: int) -> str:
    suffix = f" {page}"
    dots = max(2, width - len(title) - len(suffix))
    return f"{title} {'.' * dots}{suffix}"


def _text_toc(entries: Sequence[TocEntry], width: int) -> tuple[str, ...]:
    if not entries:
        return ()
    lines = ["CONTENTS", "=" * min(width, 8)]
    for entry in entries:
        indent = "  " * (entry.level - 1)
        lines.extend(wrap_text(_dot_leader(indent + entry.title, entry.page, width), width))
    return tuple(lines)


def _block_text_groups(
    blocks: Iterable[BlockLike],
    width: int,
) -> dict[str, tuple[str, ...]]:
    groups: dict[str, tuple[str, ...]] = {}
    for block in blocks:
        groups[block.block_id] = render_block_text(block, width)
    return groups


def _allocate_text(
    pages: Sequence[Page],
    groups: Mapping[str, tuple[str, ...]],
) -> dict[tuple[int, int], tuple[str, ...]]:
    """Slice each block's rendered text across its fragments, page by page."""
    positions: dict[str, list[tuple[int, int, PlacedBlock]]] = {}
    for page in pages:
        for position, fragment in enumerate(page.blocks):
            positions.setdefault(fragment.block_id, []).append((page.number, position, fragment))
    allocated: dict[tuple[int, int], tuple[str, ...]] = {}
    for block_id, entries in positions.items():
        lines = groups.get(block_id, ())
        total_units = sum(fragment.lines for _, _, fragment in entries) or 1
        consumed = 0
        for index, (number, position, fragment) in enumerate(entries):
            if index == len(entries) - 1:
                take = len(lines) - consumed
            else:
                take = round(len(lines) * fragment.lines / total_units)
            take = max(0, min(take, len(lines) - consumed))
            chunk = list(lines[consumed : consumed + take])
            consumed += take
            if index < len(entries) - 1 and consumed < len(lines):
                chunk.append("  " + CONTINUATION_LABEL)
            allocated[(number, position)] = tuple(chunk)
    return allocated


def compose_text(
    document: ReportDocument,
    composition: Composition,
    pagination: Pagination,
) -> str:
    """Render a page-aware plain-text preview."""
    width = min(
        MAX_TEXT_WIDTH, max(MIN_TEXT_WIDTH, body_width_chars(composition.theme, composition.layout))
    )
    lines: list[str] = []
    if document.include_cover:
        cover = document.cover_page()
        lines.extend([cover.title.upper(), "=" * min(width, max(8, len(cover.title)))])
        for value in (cover.subtitle, cover.organization, cover.author, cover.date_label):
            if value:
                lines.append(value)
        if cover.classification:
            lines.append(f"[{cover.classification}]")
        lines.append("")
    if document.include_toc:
        lines.extend(_text_toc(pagination.toc, width))
        lines.append("")
    block_groups = _block_text_groups(
        (
            HeadingBlock(f"section-title-{section.section_id}", section.title, section.level)
            for section in composition.sections
        ),
        width,
    )
    for section in composition.sections:
        block_groups.update(_block_text_groups(section.blocks, width))
    content_pages = tuple(
        page for page in pagination.pages if page.kind not in {PageKind.COVER, PageKind.TOC}
    )
    allocated = _allocate_text(content_pages, block_groups)
    for page in content_pages:
        rule = f"-- page {page.number} ({page.kind.value}) " + "-" * max(4, width - 20)
        lines.append(rule)
        for position in range(len(page.blocks)):
            lines.extend(allocated.get((page.number, position), ()))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_report(
    document: ReportDocument,
    composition: Composition,
    pagination: Pagination,
) -> RenderedReport:
    """Render every export format for one paginated document."""
    return RenderedReport(
        document_id=document.id,
        pagination=pagination,
        markdown=compose_markdown(document, pagination),
        html=compose_html(document, composition, pagination),
        text=compose_text(document, composition, pagination),
    )


def export_body(rendered: RenderedReport, format_name: ExportFormat | str) -> str:
    """Return one rendered body by format name."""
    return rendered.body(format_name)


def rendered_checksum(rendered: RenderedReport) -> str:
    """Return a deterministic checksum over every rendered body."""
    import hashlib

    payload = {
        "markdown": rendered.markdown,
        "html": rendered.html,
        "text": rendered.text,
    }
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


__all__ = [
    "code_fence",
    "compose_html",
    "compose_markdown",
    "compose_text",
    "escape_html",
    "escape_markdown",
    "export_body",
    "page_anchor",
    "render_block_html",
    "render_block_markdown",
    "render_block_text",
    "render_report",
    "rendered_checksum",
    "slugify",
    "theme_css",
]
