"""Deterministic output formatters for automation command results.

Every renderer is pure and locale-independent. Table widths are measured in
terminal cells using Unicode east-asian width rules, so CJK labels line up and
combining marks never consume a column. JSON output is canonical, and CSV
follows RFC 4180 quoting.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping, Sequence

from redscribe.v6.automation_cli.types import (
    MAX_TABLE_COLUMNS,
    MAX_TABLE_ROWS,
    MAX_TABLE_WIDTH,
    Alignment,
    OutputFormat,
    canonical_json,
)

Cell = object
Row = Sequence[Cell]
Rows = Sequence[Row | Mapping[str, Cell]]


def char_width(char: str) -> int:
    """Return the terminal cell width of one character."""
    if unicodedata.combining(char):
        return 0
    category = unicodedata.category(char)
    if category in {"Mn", "Me", "Cf", "Cc"}:
        return 0
    if unicodedata.east_asian_width(char) in {"W", "F"}:
        return 2
    return 1


def display_width(text: str) -> int:
    """Return the terminal cell width of a string."""
    return sum(char_width(char) for char in text)


def truncate(text: str, width: int, ellipsis: str = "\u2026") -> str:
    """Truncate text to a display width without splitting wide characters."""
    if width <= 0:
        return ""
    if display_width(text) <= width:
        return text
    marker = ellipsis if display_width(ellipsis) < width else ""
    budget = width - display_width(marker)
    kept: list[str] = []
    used = 0
    for char in text:
        size = char_width(char)
        if used + size > budget:
            break
        kept.append(char)
        used += size
    return "".join(kept) + marker


def pad(text: str, width: int, align: Alignment | str = Alignment.LEFT) -> str:
    """Pad text to a display width using an alignment."""
    resolved = Alignment.parse(align)
    gap = max(0, width - display_width(text))
    if resolved is Alignment.RIGHT:
        return " " * gap + text
    if resolved is Alignment.CENTER:
        left = gap // 2
        return " " * left + text + " " * (gap - left)
    return text + " " * gap


def render_cell(value: Cell) -> str:
    """Render one scalar cell deterministically."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    return str(value)


def normalize_rows(
    headers: Sequence[str],
    rows: Rows,
) -> tuple[tuple[str, ...], tuple[tuple[str, ...], ...]]:
    """Validate headers and rows, returning rendered string tuples."""
    head = tuple(str(header) for header in headers)
    if not head:
        raise ValueError("At least one column is required")
    if len(head) > MAX_TABLE_COLUMNS:
        raise ValueError(f"At most {MAX_TABLE_COLUMNS} columns are supported")
    if len(set(head)) != len(head):
        raise ValueError("Column names must be unique")
    materialized = list(rows)
    if len(materialized) > MAX_TABLE_ROWS:
        raise ValueError(f"At most {MAX_TABLE_ROWS} rows are supported")
    rendered: list[tuple[str, ...]] = []
    for index, row in enumerate(materialized):
        if isinstance(row, Mapping):
            values = tuple(render_cell(row.get(name)) for name in head)
            unknown = set(row) - set(head)
            if unknown:
                raise ValueError(f"Row {index} has unknown columns: {sorted(unknown)}")
        else:
            values = tuple(render_cell(cell) for cell in row)
            if len(values) != len(head):
                raise ValueError(f"Row {index} has {len(values)} cells for {len(head)} columns")
        rendered.append(values)
    return head, tuple(rendered)


def format_table(
    headers: Sequence[str],
    rows: Rows,
    *,
    align: Sequence[Alignment | str] = (),
    max_width: int = 0,
) -> str:
    """Render an aligned text table with two-space gutters."""
    head, body = normalize_rows(headers, rows)
    width_limit = MAX_TABLE_WIDTH if max_width <= 0 else min(max_width, MAX_TABLE_WIDTH)
    cells = [head, *body]
    widths = [
        min(
            max(display_width(row[column]) for row in cells),
            width_limit,
        )
        for column in range(len(head))
    ]
    alignments = [Alignment.parse(item) for item in align]
    while len(alignments) < len(head):
        alignments.append(Alignment.LEFT)
    lines: list[str] = []
    for position, row in enumerate(cells):
        rendered = [
            pad(truncate(value, widths[column]), widths[column], alignments[column])
            for column, value in enumerate(row)
        ]
        lines.append("  ".join(rendered).rstrip())
        if position == 0 and body:
            lines.append("  ".join("-" * width for width in widths).rstrip())
    return "\n".join(lines)


def format_csv(
    headers: Sequence[str],
    rows: Rows,
    *,
    delimiter: str = ",",
) -> str:
    """Render RFC 4180 CSV with a header row."""
    if not delimiter:
        raise ValueError("Delimiter cannot be blank")
    head, body = normalize_rows(headers, rows)
    lines = [delimiter.join(_csv_field(value, delimiter) for value in head)]
    for row in body:
        lines.append(delimiter.join(_csv_field(value, delimiter) for value in row))
    return "\n".join(lines)


def _csv_field(value: str, delimiter: str) -> str:
    """Quote one CSV field when required."""
    needs_quote = (
        delimiter in value
        or '"' in value
        or "\n" in value
        or "\r" in value
        or value != value.strip()
    )
    if not needs_quote:
        return value
    return '"' + value.replace('"', '""') + '"'


def format_markdown(headers: Sequence[str], rows: Rows) -> str:
    """Render a GitHub-flavoured Markdown table."""
    head, body = normalize_rows(headers, rows)
    lines = [
        "| " + " | ".join(_markdown_field(value) for value in head) + " |",
        "| " + " | ".join("---" for _ in head) + " |",
    ]
    for row in body:
        lines.append("| " + " | ".join(_markdown_field(value) for value in row) + " |")
    return "\n".join(lines)


def _markdown_field(value: str) -> str:
    """Escape a Markdown table cell."""
    return value.replace("\\", "\\\\").replace("|", "\\|").replace("\n", "<br>").replace("\r", "")


def format_json(headers: Sequence[str], rows: Rows) -> str:
    """Render canonical JSON records keyed by header."""
    head, body = normalize_rows(headers, rows)
    records = [dict(zip(head, row, strict=True)) for row in body]
    return canonical_json(records)


def format_plain(headers: Sequence[str], rows: Rows) -> str:
    """Render one ``key=value`` record per line without alignment padding."""
    head, body = normalize_rows(headers, rows)
    lines: list[str] = []
    for row in body:
        pairs = [f"{name}={_plain_field(value)}" for name, value in zip(head, row, strict=True)]
        lines.append(" ".join(pairs))
    return "\n".join(lines)


def _plain_field(value: str) -> str:
    """Quote a plain field when it contains whitespace or an equals sign."""
    if value and not any(char.isspace() for char in value) and "=" not in value:
        return value
    return canonical_json(value)


def format_output(
    headers: Sequence[str],
    rows: Rows,
    output_format: OutputFormat | str,
    *,
    align: Sequence[Alignment | str] = (),
    max_width: int = 0,
) -> str:
    """Dispatch to the renderer selected by an output format."""
    resolved = OutputFormat.parse(output_format)
    if resolved is OutputFormat.TABLE:
        return format_table(headers, rows, align=align, max_width=max_width)
    if resolved is OutputFormat.JSON:
        return format_json(headers, rows)
    if resolved is OutputFormat.CSV:
        return format_csv(headers, rows)
    if resolved is OutputFormat.MARKDOWN:
        return format_markdown(headers, rows)
    return format_plain(headers, rows)


def format_key_values(values: Mapping[str, object]) -> str:
    """Render a mapping as aligned ``key: value`` lines."""
    keys = sorted(values)
    width = max((display_width(key) for key in keys), default=0)
    return "\n".join(f"{pad(key, width)}  {render_cell(values[key])}" for key in keys)
