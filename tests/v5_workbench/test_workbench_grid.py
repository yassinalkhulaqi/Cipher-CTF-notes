"""Tests for grid execution and virtualization math."""

from __future__ import annotations

import pytest

from redscribe.v5.workbench.grid import (
    GridEngine,
    align_class,
    apply_filters,
    cell_display,
    column_widths,
    group_rows,
    paginate,
    sort_rows,
    virtual_window,
)
from redscribe.v5.workbench.types import (
    FilterOp,
    FilterSpec,
    GridColumn,
    GridKind,
    GridQuery,
    GridRow,
    SortDirection,
    SortSpec,
    TextAlign,
)


def columns() -> tuple[GridColumn, ...]:
    return (
        GridColumn("title", "Title", GridKind.TEXT, 300),
        GridColumn("count", "Count", GridKind.NUMBER, 120, TextAlign.END),
        GridColumn("done", "Done", GridKind.BOOLEAN, 80, TextAlign.CENTER),
    )


def rows() -> tuple[GridRow, ...]:
    return (
        GridRow("a", {"title": "Alpha", "count": "5", "done": "true"}),
        GridRow("b", {"title": "beta note", "count": "12", "done": "false"}),
        GridRow("c", {"title": "Gamma", "count": "3", "done": "yes"}),
        GridRow("d", {"title": "Delta", "count": "bad", "done": "0"}),
    )


def test_filters_compose_with_free_text() -> None:
    query = GridQuery(search="note", filters=(FilterSpec("done", FilterOp.EQUALS, "false"),))
    assert [row.key for row in apply_filters(rows(), query)] == ["b"]
    assert len(apply_filters(rows(), GridQuery())) == 4
    assert (
        apply_filters(rows(), GridQuery(filters=(FilterSpec("title", FilterOp.CONTAINS, "z"),)))
        == ()
    )


def test_sorting_is_type_aware_and_stable() -> None:
    query = GridQuery(sort=SortSpec("count"))
    assert [row.key for row in sort_rows(rows(), query, columns())] == ["d", "c", "a", "b"]
    descending = GridQuery(sort=SortSpec("count", SortDirection.DESCENDING))
    assert [row.key for row in sort_rows(rows(), descending, columns())] == ["b", "a", "c", "d"]
    boolean = GridQuery(sort=SortSpec("done"))
    assert sort_rows(rows(), boolean, columns())[0].key == "b"
    assert sort_rows(rows(), GridQuery(), columns()) == rows()


def test_grouping_counts_rows() -> None:
    groups = group_rows(rows(), "done")
    assert len(groups) == 4
    assert all(count == 1 for _, count in groups)
    assert groups == tuple(sorted(groups, key=lambda item: (-item[1], item[0])))
    assert group_rows(rows(), None) == ()
    assert group_rows(rows(), "missing") == (("—", 4),)


def test_pagination_clamps_bounds() -> None:
    page = paginate(rows(), GridQuery(page=2, per_page=2), (("true", 2),))
    assert [row.key for row in page.rows] == ["c", "d"]
    assert page.start == 3
    assert page.end == 4
    assert page.groups == (("true", 2),)
    assert paginate(rows(), GridQuery(page=99, per_page=2)).page == 2
    assert paginate(rows(), GridQuery(per_page=10_000)).per_page == 200


def test_virtual_window_bounds() -> None:
    assert virtual_window(100, 0, 340, 34, 4) == (0, 18)
    assert virtual_window(100, 3400, 340, 34, 4)[1] == 100
    assert virtual_window(0, 0, 340, 34) == (0, 0)
    assert virtual_window(100, 0, 340, 0) == (0, 0)
    assert virtual_window(10, 0, 34, 34, 0) == (0, 1)


def test_column_widths_fit_available_space() -> None:
    widths = column_widths(columns(), 800)
    assert len(widths) == 3
    assert sum(widths) >= 800 - 10
    assert min(widths) >= 80
    assert column_widths((), 800) == ()
    assert min(column_widths(columns(), 100)) >= 80


def test_cell_display_formats_types() -> None:
    assert cell_display(rows()[0], columns()[1]) == "5"
    assert cell_display(rows()[1], columns()[2]) == "—"
    assert cell_display(rows()[2], columns()[2]) == "✓"
    assert cell_display(GridRow("x", {}), columns()[0]) == "—"
    assert cell_display(rows()[3], columns()[1]) == "bad"
    assert align_class(columns()[1]) == "v5-align-end"


def test_grid_engine_end_to_end() -> None:
    engine = GridEngine.create(columns(), rows())
    assert len(engine.column_map()) == 3
    assert len(engine.searchable_columns()) == 3
    assert len(engine.sortable_columns()) == 3
    query = GridQuery(sort=SortSpec("count"), group_by="done", per_page=2)
    page = engine.run(query)
    assert [row.key for row in page.rows] == ["d", "c"]
    assert page.total == 4
    assert engine.summary(page).startswith("1-2 of 4")
    replaced = engine.with_rows(rows()[:2])
    assert replaced.run(GridQuery()).total == 2
    assert engine.run(GridQuery()).total == 4


def test_grid_engine_handles_empty_columns() -> None:
    engine = GridEngine.create((), rows())
    assert engine.run(GridQuery()).total == 4
    assert engine.column_map() == {}


def test_invalid_filter_operator_raises() -> None:
    with pytest.raises(ValueError, match="not a valid FilterOp"):
        FilterSpec("title", "between", "a")  # type: ignore[arg-type]
