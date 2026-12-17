"""Canonical Markdown codec for v6 editor documents.

Parsing turns Markdown text into blocks; rendering turns blocks back into
canonical Markdown. The codec is lossless for the supported syntax: parsing the
rendering of a normalized document reproduces it exactly. A document is
normalized by :func:`normalize_document`, which drops empty blocks that carry no
Markdown representation (an empty paragraph is not expressible).

Supported block syntax: ATX headings, paragraphs, bullet/ordered/task list
items with space indentation, fenced code, block quotes, GitHub-style callouts,
pipe tables and thematic breaks. Inline markup is delegated to
:mod:`redscribe.v6.editor.inline` so the parser and renderer share one grammar.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from redscribe.v6.editor.inline import render_inline, tokenize_inline
from redscribe.v6.editor.types import (
    MAX_INDENT,
    Block,
    BlockDocument,
    BlockKind,
    CalloutTone,
    Inline,
    clamp,
    plain_text,
)

_FENCE_OPEN = re.compile(r"^ {0,3}(`{3,})([A-Za-z0-9_+.-]*)\s*$")
_FENCE_CLOSE = re.compile(r"^ {0,3}(`{3,})\s*$")
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_LIST = re.compile(r"^( {0,24})([-*+]|\d{1,9}[.)])(?:\s+(\[( |x|X)\]))?\s+(.*)$")
_QUOTE = re.compile(r"^ {0,3}>\s?(.*)$")
_DIVIDER = re.compile(r"^ {0,3}(?:-{3,}|\*{3,}|_{3,})\s*$")
_CALLOUT = re.compile(r"^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*$", re.IGNORECASE)
_CELL_SEPARATOR = re.compile(r"^:?-{2,}:?$")


class MarkdownError(ValueError):
    """Raised when Markdown content cannot be represented as blocks."""


def _representable(block: Block) -> bool:
    """Return whether a block has a non-empty Markdown representation."""
    if block.kind is BlockKind.TABLE:
        return bool(block.attribute("columns", ()))
    if block.kind.is_rich:
        return not block.is_empty
    return True


def normalize_document(document: BlockDocument) -> BlockDocument:
    """Drop empty blocks that have no Markdown representation."""
    return document.with_blocks(tuple(block for block in document.blocks if _representable(block)))


def _single_line(text: str) -> str:
    """Collapse newlines and tabs so inline text stays on one line."""
    return text.replace("\r", " ").replace("\n", " ").replace("\t", " ")


def _inline_markdown(tokens: Iterable[Inline]) -> str:
    """Render inline tokens as a single Markdown line."""
    return _single_line(render_inline(tokens))


def _is_block_start(line: str) -> bool:
    """Return whether a line would start a block construct."""
    if not line:
        return False
    return bool(
        _FENCE_OPEN.match(line)
        or _HEADING.match(line)
        or _QUOTE.match(line)
        or _LIST.match(line)
        or _DIVIDER.match(line)
    ) or line.startswith("|")


def _guard_start(rendered: str) -> str:
    """Escape a paragraph line that would otherwise start a block."""
    return f"\\{rendered}" if _is_block_start(rendered) else rendered


def _unguard(line: str) -> str:
    """Strip the block-start guard added by :func:`_guard_start`."""
    if line.startswith("\\") and _is_block_start(line[1:]):
        return line[1:]
    return line


def split_table_row(line: str) -> tuple[str, ...]:
    """Split a pipe-delimited table row honoring backslash escapes."""
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|") and not text.endswith("\\|"):
        text = text[:-1]
    cells: list[str] = []
    current: list[str] = []
    escaped = False
    for char in text:
        if escaped:
            current.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
            current.append("\\")
        elif char == "|":
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    if escaped:
        current.append("\\")
    cells.append("".join(current).strip())
    return tuple(_unescape_cell(cell) for cell in cells)


def _unescape_cell(cell: str) -> str:
    """Resolve the backslash escapes the renderer emits inside table cells."""
    out: list[str] = []
    position = 0
    while position < len(cell):
        char = cell[position]
        if char == "\\" and position + 1 < len(cell) and cell[position + 1] in "|\\":
            out.append(cell[position + 1])
            position += 2
            continue
        out.append(char)
        position += 1
    return "".join(out)


def _escape_cell(cell: str) -> str:
    """Escape pipes and backslashes inside a table cell."""
    return _single_line(cell).replace("\\", "\\\\").replace("|", "\\|")


def _is_table_separator(line: str, columns: int) -> bool:
    """Return whether a line is a table separator matching a column count."""
    if columns < 1 or "|" not in line:
        return False
    cells = split_table_row(line)
    return len(cells) == columns and all(_CELL_SEPARATOR.match(cell) for cell in cells)


def _longest_backtick_run(text: str) -> int:
    """Return the longest run of backticks in text."""
    longest = 0
    run = 0
    for char in text:
        run = run + 1 if char == "`" else 0
        longest = max(longest, run)
    return longest


def _next_id(counter: list[int], prefix: str) -> str:
    """Return the next deterministic block identifier."""
    counter[0] += 1
    return f"{prefix}{counter[0]}"


def parse_markdown(
    text: str,
    *,
    title: str = "",
    id_prefix: str = "b",
    revision: int = 0,
) -> BlockDocument:
    """Parse Markdown text into a block document.

    Block identifiers are assigned deterministically as ``<prefix>1``,
    ``<prefix>2``, ... in document order.
    """
    if not isinstance(text, str):
        raise MarkdownError("Markdown input must be a string")
    if not re.match(r"^[A-Za-z][A-Za-z0-9_-]{0,31}$", id_prefix):
        raise MarkdownError(f"Invalid id prefix: {id_prefix!r}")
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[Block] = []
    counter = [0]
    paragraph: list[str] = []

    def flush() -> None:
        if not paragraph:
            return
        joined = " ".join(paragraph).strip()
        paragraph.clear()
        if not joined:
            return
        blocks.append(
            Block(
                id=_next_id(counter, id_prefix),
                kind=BlockKind.PARAGRAPH,
                inlines=tokenize_inline(joined),
            )
        )

    position = 0
    while position < len(lines):
        line = lines[position]
        if not line.strip():
            flush()
            position += 1
            continue
        fence = _FENCE_OPEN.match(line)
        if fence:
            flush()
            marker, language = fence.group(1), fence.group(2)
            position += 1
            code_lines: list[str] = []
            closed = False
            while position < len(lines):
                closing = _FENCE_CLOSE.match(lines[position])
                if closing and len(closing.group(1)) >= len(marker):
                    position += 1
                    closed = True
                    break
                code_lines.append(lines[position])
                position += 1
            if not closed and code_lines and not code_lines[-1]:
                code_lines.pop()
            blocks.append(
                Block(
                    id=_next_id(counter, id_prefix),
                    kind=BlockKind.CODE,
                    literal="\n".join(code_lines),
                    attributes={"language": language},
                )
            )
            continue
        heading = _HEADING.match(line)
        if heading:
            flush()
            blocks.append(
                Block(
                    id=_next_id(counter, id_prefix),
                    kind=BlockKind.HEADING,
                    inlines=tokenize_inline(heading.group(2).strip()),
                    attributes={"level": len(heading.group(1))},
                )
            )
            position += 1
            continue
        quote = _QUOTE.match(line)
        if quote:
            flush()
            content_lines: list[str] = []
            while position < len(lines):
                current = _QUOTE.match(lines[position])
                if current is None:
                    break
                content_lines.append(current.group(1))
                position += 1
            blocks.append(_quote_block(content_lines, _next_id(counter, id_prefix)))
            continue
        if line.lstrip().startswith("|") and position + 1 < len(lines):
            header = split_table_row(line)
            if _is_table_separator(lines[position + 1], len(header)):
                flush()
                position += 2
                rows: list[tuple[str, ...]] = []
                while position < len(lines):
                    candidate = lines[position]
                    if not candidate.strip() or "|" not in candidate:
                        break
                    if _FENCE_OPEN.match(candidate) or _HEADING.match(candidate):
                        break
                    rows.append(_resize_row(split_table_row(candidate), len(header)))
                    position += 1
                blocks.append(
                    Block(
                        id=_next_id(counter, id_prefix),
                        kind=BlockKind.TABLE,
                        attributes={
                            "columns": header,
                            "rows": tuple(rows),
                        },
                    )
                )
                continue
        if _DIVIDER.match(line):
            flush()
            blocks.append(Block(id=_next_id(counter, id_prefix), kind=BlockKind.DIVIDER))
            position += 1
            continue
        item = _LIST.match(line)
        if item:
            flush()
            spaces, marker = len(item.group(1)), item.group(2)
            checkbox = item.group(3)
            content = item.group(5)
            checked: bool | None = None
            if checkbox is not None:
                checked = item.group(4) in ("x", "X")
            blocks.append(
                Block(
                    id=_next_id(counter, id_prefix),
                    kind=BlockKind.LIST_ITEM,
                    inlines=tokenize_inline(content),
                    attributes={
                        "ordered": marker[0].isdigit(),
                        "checked": checked,
                        "indent": clamp(spaces // 2, 0, MAX_INDENT),
                    },
                )
            )
            position += 1
            continue
        paragraph.append(_unguard(line).strip())
        position += 1
    flush()
    return BlockDocument(blocks=tuple(blocks), title=title, revision=revision)


def _quote_block(lines: Sequence[str], block_id: str) -> Block:
    """Build a quote or callout block from quoted content lines."""
    if lines:
        tone_match = _CALLOUT.match(lines[0].strip())
        if tone_match:
            tone = CalloutTone.parse(tone_match.group(1))
            body = " ".join(part.strip() for part in lines[1:]).strip()
            return Block(
                id=block_id,
                kind=BlockKind.CALLOUT,
                inlines=tokenize_inline(body) if body else (),
                attributes={"tone": tone.value},
            )
    body = " ".join(part.strip() for part in lines).strip()
    return Block(
        id=block_id,
        kind=BlockKind.QUOTE,
        inlines=tokenize_inline(body) if body else (),
    )


def _resize_row(cells: Sequence[str], width: int) -> tuple[str, ...]:
    """Pad or truncate a row so every row matches the header width."""
    values = list(cells[:width])
    values.extend("" for _ in range(width - len(values)))
    return tuple(values)


def _render_list_item(block: Block, counters: dict[int, int]) -> str:
    """Render one list item, tracking ordered-list numbering per indent."""
    indent = int(block.attribute("indent", 0))
    for level in tuple(counters):
        if level > indent:
            del counters[level]
    ordered = bool(block.attribute("ordered", False))
    if ordered:
        counters[indent] = counters.get(indent, 0) + 1
        marker = f"{counters[indent]}."
    else:
        counters.pop(indent, None)
        marker = "-"
    checked = block.attribute("checked", None)
    box = ""
    if checked is True:
        box = "[x] "
    elif checked is False:
        box = "[ ] "
    content = _inline_markdown(block.inlines)
    body = f"{'  ' * indent}{marker} {box}{content}".rstrip()
    return body


def render_block(block: Block, counters: dict[int, int] | None = None) -> str:
    """Render one block as canonical Markdown."""
    kind = block.kind
    if kind is BlockKind.PARAGRAPH:
        return _guard_start(_inline_markdown(block.inlines))
    if kind is BlockKind.HEADING:
        level = clamp(int(block.attribute("level", 1)), 1, 6)
        return f"{'#' * level} {_inline_markdown(block.inlines)}".rstrip()
    if kind is BlockKind.LIST_ITEM:
        return _render_list_item(block, {} if counters is None else counters)
    if kind is BlockKind.CODE:
        language = str(block.attribute("language", ""))
        fence = "`" * max(3, _longest_backtick_run(block.literal) + 1)
        opening = f"{fence}{language}"
        if not block.literal:
            return f"{opening}\n{fence}"
        return f"{opening}\n{block.literal}\n{fence}"
    if kind is BlockKind.QUOTE:
        content = _inline_markdown(block.inlines)
        return f"> {content}".rstrip() if content else ">"
    if kind is BlockKind.CALLOUT:
        tone = CalloutTone.parse(str(block.attribute("tone", "note")))
        content = _inline_markdown(block.inlines)
        header = f"> [!{tone.value.upper()}]"
        return f"{header}\n> {content}".rstrip() if content else header
    if kind is BlockKind.TABLE:
        columns = block.attribute("columns", ())
        rows = block.attribute("rows", ())
        column_names = [str(cell) for cell in columns] if isinstance(columns, tuple) else []
        if not column_names:
            return ""
        header = "| " + " | ".join(_escape_cell(cell) for cell in column_names) + " |"
        separator = "| " + " | ".join("---" for _ in column_names) + " |"
        body: list[str] = [header, separator]
        for row in rows if isinstance(rows, tuple) else ():
            cells = [str(cell) for cell in row] if isinstance(row, tuple) else []
            padded = _resize_row(cells, len(column_names))
            body.append("| " + " | ".join(_escape_cell(cell) for cell in padded) + " |")
        return "\n".join(body)
    if kind is BlockKind.DIVIDER:
        return "---"
    raise MarkdownError(f"Unsupported block kind: {kind}")


def render_markdown(document: BlockDocument) -> str:
    """Render a document as canonical Markdown.

    Empty rich blocks are skipped because Markdown has no representation for
    them; :func:`normalize_document` performs the same reduction on documents.
    """
    if not isinstance(document, BlockDocument):
        raise MarkdownError("Document must be a BlockDocument")
    parts: list[str] = []
    counters: dict[int, int] = {}
    for block in document.blocks:
        if not _representable(block):
            continue
        rendered = render_block(block, counters)
        if rendered:
            parts.append(rendered)
    return "\n\n".join(parts)


def document_from_markdown(text: str, *, title: str = "") -> BlockDocument:
    """Parse Markdown and normalize it for canonical round-trips."""
    return normalize_document(parse_markdown(text, title=title))


def document_to_markdown(document: BlockDocument) -> str:
    """Render a document and guarantee a parseable trailing newline."""
    rendered = render_markdown(document)
    return f"{rendered}\n" if rendered else ""


def block_plain_text(block: Block) -> str:
    """Return the readable text of one block."""
    return block.text


def markdown_blocks(text: str) -> tuple[BlockKind, ...]:
    """Return the block kinds recognized in a Markdown text, in order."""
    return tuple(block.kind for block in parse_markdown(text).blocks)


def code_fence(literal: str, language: str = "") -> str:
    """Render a fenced code block without constructing a Block."""
    fence = "`" * max(3, _longest_backtick_run(literal) + 1)
    opening = f"{fence}{language}"
    return f"{opening}\n{literal}\n{fence}" if literal else f"{opening}\n{fence}"


def default_document(title: str = "") -> BlockDocument:
    """Return a document with a single empty paragraph."""
    block = Block(id="b1", kind=BlockKind.PARAGRAPH)
    return BlockDocument(blocks=(block,), title=title)


def inline_markdown(tokens: Iterable[Inline]) -> str:
    """Render inline tokens as a single Markdown line."""
    return _inline_markdown(tokens)


def inline_plain(tokens: Iterable[Inline]) -> str:
    """Return the readable text of inline tokens."""
    return plain_text(tokens)
