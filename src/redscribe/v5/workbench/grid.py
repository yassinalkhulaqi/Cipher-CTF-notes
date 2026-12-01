"""Grid query execution and virtualization math.

Sorting, filtering, grouping, and pagination are pure functions over immutable
rows. The virtual window function computes which rows a scroller should render
from scroll offset and viewport height; it never depends on the DOM, so it can
be tested independently of React.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cmp_to_key
from typing import Any

from .types import (
    FilterSpec,
    GridColumn,
    GridKind,
    GridPage,
    GridQuery,
    GridRow,
    SortDirection,
    TextAlign,
)

__all__ = [
    "GridEngine",
    "apply_filters",
    "cell_display",
    "column_widths",
    "group_rows",
    "paginate",
    "sort_rows",
    "virtual_window",
]


def _typed_value(value: str, kind: GridKind) -> Any:
    """Convert a cell to a comparable value for its column kind."""
    if kind is GridKind.NUMBER:
        try:
            return float(value)
        except ValueError:
            return float("-inf")
    if kind is GridKind.BOOLEAN:
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return value.strip().lower()


def apply_filters(rows: Sequence[GridRow], query: GridQuery) -> tuple[GridRow, ...]:
    """Keep rows matching every filter and the free-text search."""
    predicates: tuple[FilterSpec, ...] = query.filters
    results: list[GridRow] = []
    for row in rows:
        if not row.contains(query.search):
            continue
        if all(predicate.matches(row.cell(predicate.column)) for predicate in predicates):
            results.append(row)
    return tuple(results)


def sort_rows(
    rows: Sequence[GridRow],
    query: GridQuery,
    columns: Sequence[GridColumn],
) -> tuple[GridRow, ...]:
    """Sort rows by the query's column and direction."""
    if query.sort is None:
        return tuple(rows)
    kinds = {column.key: column.kind for column in columns}
    column_key = query.sort.column
    kind = kinds.get(column_key, GridKind.TEXT)
    descending = query.sort.direction is SortDirection.DESCENDING

    def compare(left: GridRow, right: GridRow) -> int:
        a = _typed_value(left.cell(column_key), kind)
        b = _typed_value(right.cell(column_key), kind)
        if a < b:
            result = -1
        elif a > b:
            result = 1
        else:
            result = (left.key > right.key) - (left.key < right.key)
        return -result if descending else result

    return tuple(sorted(rows, key=cmp_to_key(compare)))


def group_rows(
    rows: Sequence[GridRow],
    column: str | None,
) -> tuple[tuple[str, int], ...]:
    """Count rows by a grouping column, in first-seen order."""
    if not column:
        return ()
    counts: dict[str, int] = {}
    for row in rows:
        label = row.cell(column) or "—"
        counts[label] = counts.get(label, 0) + 1
    return tuple(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


def paginate(
    rows: Sequence[GridRow],
    query: GridQuery,
    groups: tuple[tuple[str, int], ...] = (),
) -> GridPage:
    """Slice a sorted row sequence into one page."""
    total = len(rows)
    size = min(200, max(1, query.per_page))
    page = max(1, min(query.page, max(1, (total + size - 1) // size)))
    start = (page - 1) * size
    return GridPage(tuple(rows[start : start + size]), total, page, size, groups)


def virtual_window(
    total: int,
    scroll_top: int,
    viewport_height: int,
    row_height: int,
    overscan: int = 4,
) -> tuple[int, int]:
    """Return ``[first, last)`` row indices to render for a scroller."""
    if total <= 0 or row_height <= 0 or viewport_height <= 0:
        return (0, 0)
    first = max(0, scroll_top // row_height - max(0, overscan))
    visible = (viewport_height + row_height - 1) // row_height
    last = min(total, first + visible + max(0, overscan) * 2)
    return first, last


def column_widths(
    columns: Sequence[GridColumn],
    available: int,
    minimum: int = 80,
) -> tuple[int, ...]:
    """Distribute available width across columns proportionally to their widths."""
    if not columns:
        return ()
    total = max(0, available)
    declared = sum(column.width for column in columns) or 1
    raw = [max(minimum, int(total * column.width / declared)) for column in columns]
    used = sum(raw)
    if used > total:
        scale = total / used
        raw = [max(minimum, int(value * scale)) for value in raw]
    return tuple(raw)


def cell_display(row: GridRow, column: GridColumn) -> str:
    """Format one cell for display."""
    value = row.cell(column.key)
    if column.kind is GridKind.BOOLEAN:
        return "✓" if value.strip().lower() in {"1", "true", "yes", "on"} else "—"
    if column.kind is GridKind.NUMBER:
        try:
            return f"{float(value):,.0f}"
        except ValueError:
            return value
    return value or "—"


@dataclass(frozen=True, slots=True)
class GridEngine:
    """Executes grid queries against a row set with a fixed column schema."""

    columns: tuple[GridColumn, ...]
    rows: tuple[GridRow, ...]

    @classmethod
    def create(cls, columns: Sequence[GridColumn], rows: Sequence[GridRow]) -> GridEngine:
        """Build an engine from sequences."""
        return cls(tuple(columns), tuple(rows))

    def column_map(self) -> Mapping[str, GridColumn]:
        """Index columns by key."""
        return {column.key: column for column in self.columns}

    def run(self, query: GridQuery) -> GridPage:
        """Filter, sort, group, and paginate."""
        filtered = apply_filters(self.rows, query)
        ordered = sort_rows(filtered, query, self.columns)
        groups = group_rows(ordered, query.group_by)
        return paginate(ordered, query, groups)

    def with_rows(self, rows: Sequence[GridRow]) -> GridEngine:
        """Return a copy with a different row set."""
        return GridEngine(self.columns, tuple(rows))

    def searchable_columns(self) -> tuple[GridColumn, ...]:
        """Columns that can be used as filters."""
        return tuple(column for column in self.columns if column.filterable)

    def sortable_columns(self) -> tuple[GridColumn, ...]:
        """Columns that can be sorted."""
        return tuple(column for column in self.columns if column.sortable)

    def summary(self, page: GridPage) -> str:
        """One-line status description."""
        return f"{page.describe()} · {len(self.columns)} columns"


def align_class(column: GridColumn) -> str:
    """CSS utility class for a column's alignment."""
    return {
        TextAlign.START: "v5-align-start",
        TextAlign.CENTER: "v5-align-center",
        TextAlign.END: "v5-align-end",
    }[column.align]
