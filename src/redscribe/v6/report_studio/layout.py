"""Deterministic measurement and pagination for composed reports.

The engine is a pure function of a :class:`Composition`: it wraps text with a
deterministic word-wrap, estimates each block's height in *body line units*
(one unit is one line of body text), then flows fragments into pages of a
fixed capacity while honouring widow/orphan policies, keep-with-next headings,
explicit page breaks and section boundaries.

No layout value depends on the clock, the platform or randomness, so two
processes paginate the same document identically.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

from redscribe.v6.report_studio.types import (
    BlockKind,
    BlockLike,
    CodeBlock,
    ComposedSection,
    Composition,
    DividerBlock,
    FindingsBlock,
    HeadingBlock,
    ImageBlock,
    ListBlock,
    OverflowNotice,
    Page,
    PageBreakBlock,
    PageKind,
    PageLayout,
    Pagination,
    ParagraphBlock,
    PlacedBlock,
    QuoteBlock,
    TableBlock,
    Theme,
    TocEntry,
    canonical_json,
)

MIN_COLUMN_CHARS = 4
MAX_IMAGE_LINES = 24
MIN_IMAGE_LINES = 3
IMAGE_HEIGHT_DIVISOR = 2.0
CODE_PADDING_LINES = 2
TOC_TITLE_LINES = 2


def hard_wrap(text: str, width: int) -> tuple[str, ...]:
    """Wrap text at exact character boundaries, preserving empty lines."""
    limit = max(1, width)
    if text == "":
        return ("",)
    return tuple(text[index : index + limit] for index in range(0, len(text), limit))


def wrap_text(text: str, width: int) -> tuple[str, ...]:
    """Greedy word-wrap with explicit newline handling and long-word splitting."""
    limit = max(1, width)
    wrapped: list[str] = []
    for raw_line in text.splitlines() or [""]:
        if not raw_line.strip():
            wrapped.append("")
            continue
        current = ""
        for word in raw_line.split():
            if not current:
                current = word
            elif len(current) + 1 + len(word) <= limit:
                current = f"{current} {word}"
            else:
                wrapped.append(current)
                current = word
        if current:
            wrapped.append(current)
    result: list[str] = []
    for line in wrapped:
        if len(line) <= limit:
            result.append(line)
        else:
            result.extend(hard_wrap(line, limit))
    return tuple(result) or ("",)


def chars_per_line(width_pt: float, font_size: float) -> int:
    """Estimate characters per line for a proportional font at a width."""
    if font_size <= 0:
        return 1
    return max(1, int(width_pt / (font_size * 0.5)))


def body_width_chars(theme: Theme, layout: PageLayout) -> int:
    """Return the body character budget for a layout and theme."""
    return chars_per_line(layout.content_width_pt, theme.typography.body.size)


def page_capacity(theme: Theme, layout: PageLayout) -> int:
    """Return how many body lines fit on one page."""
    return max(1, int(layout.content_height_pt // theme.typography.body.line_pt))


def _units(points: float, body_line_pt: float) -> int:
    """Convert a height in points to whole body line units."""
    if body_line_pt <= 0:
        return 1
    return max(1, math.ceil(points / body_line_pt - 1e-9))


@dataclass(frozen=True, slots=True)
class BlockMeasure:
    """Estimated footprint and break behaviour of one block."""

    block_id: str
    kind: BlockKind
    lines: int
    splittable: bool = False
    keep_with_next: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.lines, int) or self.lines < 0:
            raise ValueError("measure lines must be a non-negative integer")

    @property
    def is_break(self) -> bool:
        """Return whether the block is an explicit page break."""
        return self.kind is BlockKind.PAGE_BREAK

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "block_id": self.block_id,
            "kind": self.kind.value,
            "lines": self.lines,
            "splittable": self.splittable,
            "keep_with_next": self.keep_with_next,
        }


def _table_row_lines(
    columns: tuple[str, ...],
    row: tuple[str, ...],
    column_chars: int,
) -> int:
    """Return the wrapped height of one table row."""
    if not columns:
        return 1
    heights = [len(wrap_text(cell, column_chars)) for cell in row[: len(columns)]] or [1]
    return max(1, max(heights))


def measure_block(block: BlockLike, theme: Theme, layout: PageLayout) -> BlockMeasure:
    """Estimate a block's height in body line units."""
    typography = theme.typography
    body_line = typography.body.line_pt
    width = body_width_chars(theme, layout)
    if isinstance(block, PageBreakBlock):
        return BlockMeasure(block.block_id, block.kind, 0)
    if isinstance(block, HeadingBlock):
        style = typography.heading(block.level)
        chars = chars_per_line(layout.content_width_pt, style.size)
        lines = len(wrap_text(block.text, chars))
        return BlockMeasure(
            block.block_id,
            block.kind,
            _units(lines * style.line_pt, body_line),
            keep_with_next=True,
        )
    if isinstance(block, ParagraphBlock):
        return BlockMeasure(block.block_id, block.kind, len(wrap_text(block.text, width)), True)
    if isinstance(block, CodeBlock):
        chars = chars_per_line(layout.content_width_pt, typography.code.size)
        source_lines = 0
        for line in block.code.splitlines() or [""]:
            source_lines += len(hard_wrap(line, chars))
        caption = len(wrap_text(block.caption, width)) if block.caption else 0
        total = source_lines + CODE_PADDING_LINES + caption
        return BlockMeasure(
            block.block_id,
            block.kind,
            _units(total * typography.code.line_pt, body_line),
            True,
        )
    if isinstance(block, TableBlock):
        column_chars = max(
            MIN_COLUMN_CHARS,
            (width - (3 * block.column_count + 1)) // max(1, block.column_count),
        )
        lines = _table_row_lines(block.columns, block.columns, column_chars)
        lines += sum(_table_row_lines(block.columns, row, column_chars) for row in block.rows)
        if block.caption:
            lines += len(wrap_text(block.caption, width))
        return BlockMeasure(
            block.block_id,
            block.kind,
            _units(lines * typography.table.line_pt, body_line),
            True,
        )
    if isinstance(block, ImageBlock):
        placeholder = min(
            MAX_IMAGE_LINES,
            max(MIN_IMAGE_LINES, round(width / max(0.1, block.aspect_ratio) / 2)),
        )
        caption = len(wrap_text(block.caption, width)) if block.caption else 0
        return BlockMeasure(block.block_id, block.kind, placeholder + caption)
    if isinstance(block, FindingsBlock):
        lines = 1
        for finding in block.findings:
            lines += 1
            lines += 1
            if finding.summary:
                lines += len(wrap_text(finding.summary, width - 2))
        if block.caption:
            lines += len(wrap_text(block.caption, width))
        return BlockMeasure(block.block_id, block.kind, max(1, lines), True)
    if isinstance(block, QuoteBlock):
        lines = len(wrap_text(block.text, max(8, width - 2)))
        if block.attribution:
            lines += 1
        return BlockMeasure(block.block_id, block.kind, lines, True)
    if isinstance(block, ListBlock):
        lines = 0
        for index, item in enumerate(block.items):
            prefix = f"{block.marker(index)} "
            lines += len(wrap_text(prefix + item, width))
        return BlockMeasure(block.block_id, block.kind, max(1, lines), True)
    if isinstance(block, DividerBlock):
        return BlockMeasure(block.block_id, block.kind, 1)
    return BlockMeasure(block.block_id, block.kind, 1)


@dataclass(frozen=True, slots=True)
class FlowEntry:
    """One block in document order, tagged with its section context."""

    section_id: str
    page_kind: PageKind
    block: BlockLike
    starts_section: bool = False
    page_break_before: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "page_kind", PageKind.parse(self.page_kind))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "section_id": self.section_id,
            "page_kind": self.page_kind.value,
            "block": self.block.as_dict(),
            "starts_section": self.starts_section,
            "page_break_before": self.page_break_before,
        }


def section_heading(section: ComposedSection) -> HeadingBlock:
    """Build the synthetic heading that opens a section."""
    return HeadingBlock(
        block_id=f"section-title-{section.section_id}",
        text=section.title,
        level=section.level,
    )


def build_flow(composition: Composition) -> tuple[FlowEntry, ...]:
    """Flatten a composition into an ordered flow with section headings."""
    entries: list[FlowEntry] = []
    for section in composition.sections:
        entries.append(
            FlowEntry(
                section_id=section.section_id,
                page_kind=section.page_kind,
                block=section_heading(section),
                starts_section=True,
                page_break_before=section.page_break_before,
            )
        )
        for block in section.blocks:
            entries.append(
                FlowEntry(section_id=section.section_id, page_kind=section.page_kind, block=block)
            )
    return tuple(entries)


def split_plan(
    lines: int,
    first_available: int,
    capacity: int,
    widow: int,
    orphan: int,
) -> tuple[int, ...]:
    """Plan how a splittable block divides across pages.

    Returns an empty tuple when the first page cannot host at least the
    orphan minimum, signalling that the caller should start a fresh page.
    """
    if lines < 1 or capacity < 1:
        return ()
    effective_widow = max(1, min(widow, capacity))
    effective_orphan = max(1, min(orphan, capacity))
    chunks: list[int] = []
    remaining = lines
    available = first_available
    while remaining > available:
        take = available
        if take < effective_orphan:
            return ()
        rest = remaining - take
        if 0 < rest < effective_widow and take > effective_orphan:
            take = remaining - effective_widow
            rest = effective_widow
        chunks.append(take)
        remaining = rest
        available = capacity
    chunks.append(remaining)
    return tuple(chunks)


@dataclass(frozen=True, slots=True)
class FlowResult:
    """Raw result of flowing blocks into pages before TOC assembly."""

    pages: tuple[Page, ...]
    section_pages: dict[str, int]
    overflow: tuple[OverflowNotice, ...]
    total_lines: int

    @property
    def page_count(self) -> int:
        """Return the number of content pages."""
        return len(self.pages)


def flow_pages(
    flow: Iterable[FlowEntry],
    theme: Theme,
    layout: PageLayout,
    *,
    widow_lines: int = 2,
    orphan_lines: int = 2,
) -> FlowResult:
    """Flow entries into pages, honouring breaks and widow/orphan policies."""
    capacity = page_capacity(theme, layout)
    widow = max(1, min(widow_lines, capacity))
    orphan = max(1, min(orphan_lines, capacity))
    pages: list[Page] = []
    current: list[PlacedBlock] = []
    current_kind = PageKind.CONTENT
    used = 0
    page_number = 1
    section_pages: dict[str, int] = {}
    overflow: list[OverflowNotice] = []
    pending_section: str | None = None
    appendix_started = False
    total_lines = 0

    def flush() -> None:
        nonlocal current, used, page_number, current_kind
        if not current:
            return
        pages.append(
            Page(
                number=page_number,
                kind=current_kind,
                blocks=tuple(current),
                capacity=capacity,
            )
        )
        page_number += 1
        current = []
        used = 0
        current_kind = PageKind.CONTENT

    def place(fragment: PlacedBlock, kind: PageKind) -> None:
        nonlocal used, current_kind, total_lines
        if not current:
            current_kind = kind
        current.append(fragment)
        used += fragment.lines
        total_lines += fragment.lines

    entries = tuple(flow)
    for index, entry in enumerate(entries):
        measure = measure_block(entry.block, theme, layout)
        if measure.is_break:
            flush()
            continue
        if entry.page_break_before or (
            entry.page_kind is PageKind.APPENDIX and not appendix_started
        ):
            flush()
            if entry.page_kind is PageKind.APPENDIX:
                appendix_started = True
        if entry.starts_section:
            pending_section = entry.section_id
        if measure.keep_with_next and index + 1 < len(entries):
            following = measure_block(entries[index + 1].block, theme, layout)
            needed = measure.lines + min(following.lines, 2)
            if used > 0 and used + needed > capacity:
                flush()
        remaining = capacity - used
        if measure.lines <= remaining:
            place(
                PlacedBlock(
                    block_id=measure.block_id,
                    kind=measure.kind,
                    lines=measure.lines,
                    section_id=entry.section_id,
                ),
                entry.page_kind,
            )
        elif not measure.splittable:
            if used > 0:
                flush()
            if measure.lines > capacity:
                overflow.append(
                    OverflowNotice(
                        block_id=measure.block_id,
                        reason="Block exceeds one page and cannot be split",
                        lines=measure.lines,
                        capacity=capacity,
                    )
                )
                place(
                    PlacedBlock(
                        block_id=measure.block_id,
                        kind=measure.kind,
                        lines=capacity,
                        section_id=entry.section_id,
                    ),
                    entry.page_kind,
                )
            else:
                place(
                    PlacedBlock(
                        block_id=measure.block_id,
                        kind=measure.kind,
                        lines=measure.lines,
                        section_id=entry.section_id,
                    ),
                    entry.page_kind,
                )
        else:
            chunks = split_plan(measure.lines, capacity - used, capacity, widow, orphan)
            if not chunks:
                flush()
                chunks = split_plan(measure.lines, capacity, capacity, widow, orphan)
            parts = max(1, len(chunks))
            for part_index, chunk in enumerate(chunks, start=1):
                if used + chunk > capacity and used > 0:
                    flush()
                place(
                    PlacedBlock(
                        block_id=measure.block_id,
                        kind=measure.kind,
                        lines=chunk,
                        section_id=entry.section_id,
                        part=part_index,
                        parts=parts,
                    ),
                    entry.page_kind,
                )
        if pending_section is not None and current:
            section_pages[pending_section] = page_number
            pending_section = None
    flush()
    return FlowResult(
        pages=tuple(pages),
        section_pages=section_pages,
        overflow=tuple(overflow),
        total_lines=total_lines,
    )


def toc_line_count(entries: Iterable[TocEntry], theme: Theme, layout: PageLayout) -> int:
    """Measure the lines consumed by a table of contents."""
    width = body_width_chars(theme, layout)
    lines = TOC_TITLE_LINES
    for entry in entries:
        indent = (entry.level - 1) * 2
        label = f"{entry.title} {entry.page}"
        lines += len(wrap_text(label, max(8, width - indent)))
    return lines


def toc_page_count(
    entries: Iterable[TocEntry],
    theme: Theme,
    layout: PageLayout,
) -> int:
    """Return how many pages a table of contents needs."""
    materialized = tuple(entries)
    if not materialized:
        return 0
    capacity = page_capacity(theme, layout)
    return max(1, math.ceil(toc_line_count(materialized, theme, layout) / capacity))


def toc_entries_for(
    composition: Composition,
    section_pages: dict[str, int],
    offset: int,
) -> tuple[TocEntry, ...]:
    """Build TOC rows with page numbers shifted by cover and TOC pages."""
    entries: list[TocEntry] = []
    for section in composition.sections:
        page = section_pages.get(section.section_id)
        if page is None:
            continue
        entries.append(
            TocEntry(
                section_id=section.section_id,
                title=section.title,
                page=offset + page,
                level=section.level,
                appendix=section.page_kind is PageKind.APPENDIX,
            )
        )
    return tuple(entries)


def paginate(composition: Composition) -> Pagination:
    """Paginate a composition into a complete :class:`Pagination`."""
    theme = composition.theme
    layout = composition.layout
    document = composition.document
    flow = build_flow(composition)
    result = flow_pages(
        flow,
        theme,
        layout,
        widow_lines=document.widow_lines,
        orphan_lines=document.orphan_lines,
    )
    cover_pages = 1 if document.include_cover else 0
    toc_pages = 0
    entries: tuple[TocEntry, ...] = ()
    if document.include_toc:
        for _ in range(8):
            entries = toc_entries_for(composition, result.section_pages, cover_pages + toc_pages)
            needed = toc_page_count(entries, theme, layout)
            if needed == toc_pages:
                break
            toc_pages = needed
        entries = toc_entries_for(composition, result.section_pages, cover_pages + toc_pages)
    offset = cover_pages + toc_pages
    pages: list[Page] = []
    number = 1
    if cover_pages:
        pages.append(
            Page(
                number=number,
                kind=PageKind.COVER,
                blocks=(),
                capacity=page_capacity(theme, layout),
                numbered=False,
            )
        )
        number += 1
    for _ in range(toc_pages):
        pages.append(
            Page(
                number=number,
                kind=PageKind.TOC,
                blocks=(),
                capacity=page_capacity(theme, layout),
            )
        )
        number += 1
    for page in result.pages:
        pages.append(
            Page(
                number=number,
                kind=page.kind,
                blocks=page.blocks,
                capacity=page.capacity,
            )
        )
        number += 1
    section_pages = {section_id: offset + page for section_id, page in result.section_pages.items()}
    return Pagination(
        theme_id=theme.id,
        layout=layout,
        pages=tuple(pages),
        toc=entries,
        section_pages=section_pages,
        capacity_lines=page_capacity(theme, layout),
        total_lines=result.total_lines,
        overflow=result.overflow,
    )


def pagination_checksum(pagination: Pagination) -> str:
    """Return the deterministic checksum of a pagination."""
    import hashlib

    return hashlib.sha256(canonical_json(pagination).encode("utf-8")).hexdigest()
