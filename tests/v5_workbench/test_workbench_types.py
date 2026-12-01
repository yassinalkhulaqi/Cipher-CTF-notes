"""Tests for immutable workbench value types."""

from __future__ import annotations

import pytest

from redscribe.v5.workbench.types import (
    ActivityCursor,
    ActivityEntry,
    ActivitySeverity,
    DockLayout,
    DockSide,
    FilterOp,
    FilterSpec,
    GridColumn,
    GridKind,
    GridPage,
    GridQuery,
    GridRow,
    InspectorField,
    PanelId,
    PanelKind,
    PanelSpec,
    SortDirection,
    SortSpec,
    TabSpec,
    TextAlign,
    WorkspaceSnapshot,
    panel_id,
    validate_columns,
)


def test_panel_ids_validate_and_normalize() -> None:
    assert panel_id(" Workbench.Editor ") == "workbench.editor"
    assert PanelId("workbench.notes").namespace == "workbench"
    assert str(PanelId("workbench.notes")) == "workbench.notes"
    with pytest.raises(ValueError, match="must not be empty"):
        panel_id(" ")
    with pytest.raises(ValueError, match="invalid panel id"):
        panel_id("workbench..editor")


def test_dock_sides_and_panel_kinds() -> None:
    assert DockSide.LEFT.is_rail
    assert DockSide.RIGHT.is_rail
    assert not DockSide.BOTTOM.is_rail
    assert DockSide.CENTER.css_name == "v5-dock-center"
    assert PanelKind.NAV.icon == "≡"
    assert PanelKind.CUSTOM.icon == "□"
    assert len(PanelKind) == 9


def test_severity_and_sort_direction() -> None:
    assert ActivitySeverity.INFO.rank < ActivitySeverity.ERROR.rank
    assert SortDirection.ASCENDING.reversed is SortDirection.DESCENDING
    assert SortDirection.DESCENDING.reversed is SortDirection.ASCENDING


def test_panel_spec_validation_and_glyph() -> None:
    spec = PanelSpec(PanelId("workbench.editor"), PanelKind.EDITOR, "Editor", DockSide.CENTER)
    assert spec.glyph == "✎"
    assert spec.key == "workbench.editor"
    assert (
        PanelSpec(PanelId("a.b"), PanelKind.CUSTOM, "Custom", DockSide.RIGHT, icon="★").glyph == "★"
    )
    with pytest.raises(ValueError, match="title"):
        PanelSpec(PanelId("a.b"), PanelKind.NAV, " ", DockSide.LEFT)
    with pytest.raises(ValueError, match="minimum size"):
        PanelSpec(PanelId("a.b"), PanelKind.NAV, "Nav", DockSide.LEFT, min_width=40)


def test_tab_spec_helpers() -> None:
    tab = TabSpec("t1", "Notes", PanelId("workbench.editor"), "notes/1", "✎", True)
    assert tab.mark_clean().dirty is False
    assert tab.dirty is True
    assert tab.rename("Renamed").title == "Renamed"
    with pytest.raises(ValueError, match="must not be blank"):
        TabSpec(" ", "Title", PanelId("a.b"), "x")


def test_dock_layout_is_immutable_and_queryable() -> None:
    layout = DockLayout(left=("nav",), center=("editor",), right=("inspector",))
    assert layout.panels_on(DockSide.LEFT) == ("nav",)
    assert layout.all_panels() == ("nav", "editor", "inspector")
    assert layout.duplicates() == ()
    assert "L1" in layout.describe()
    resized = layout.with_size(DockSide.LEFT, 10_000)
    assert resized.left_width == 640
    assert layout.left_width == 248
    assert layout.with_panel("nav", DockSide.RIGHT).left == ()
    assert "nav" in layout.with_panel("nav", DockSide.RIGHT, before="inspector").right
    assert layout.without_panel("editor").active_center == "workbench.editor"


def test_dock_layout_duplicate_detection() -> None:
    layout = DockLayout(left=("a.b",), right=("a.b",))
    assert layout.duplicates() == ("a.b",)


def test_columns_validate_keys_and_widths() -> None:
    columns = (
        GridColumn("title", "Title"),
        GridColumn("count", "Count", GridKind.NUMBER, align=TextAlign.END),
    )
    assert validate_columns(columns) == ()
    assert "at least one" in validate_columns(())[0]
    assert "unique" in validate_columns((columns[0], columns[0]))[0]
    assert "unreadable" in validate_columns((GridColumn("x", "X", width=60),))[0]
    with pytest.raises(ValueError, match="between 48 and 640"):
        GridColumn("x", "X", width=1000)


def test_filters_evaluate_all_operators() -> None:
    assert FilterSpec("title", FilterOp.CONTAINS, "alpha").matches("ALPHA note")
    assert FilterSpec("title", FilterOp.EQUALS, "alpha").matches(" Alpha ")
    assert not FilterSpec("title", FilterOp.EQUALS, "beta").matches("alpha")
    assert FilterSpec("title", FilterOp.NOT_EQUALS, "beta").matches("alpha")
    assert FilterSpec("title", FilterOp.STARTS, "alp").matches("alpha")
    assert FilterSpec("n", FilterOp.GREATER, "3").matches("10")
    assert FilterSpec("n", FilterOp.LESS, "3").matches("2")
    assert not FilterSpec("n", FilterOp.GREATER, "3").matches("n/a")


def test_grid_query_helpers_are_immutable() -> None:
    query = GridQuery(page=2, per_page=10, search="x")
    assert query.with_page(3).page == 3
    assert query.page == 2
    first = query.with_sort("title")
    second = first.with_sort("title")
    assert first.sort is not None
    assert first.sort.direction is SortDirection.ASCENDING
    assert second.sort is not None
    assert second.sort.direction is SortDirection.DESCENDING
    filtered = query.with_filter(FilterSpec("title", FilterOp.CONTAINS, "a"))
    assert len(filtered.filters) == 1
    assert len(filtered.with_filter(FilterSpec("title", FilterOp.EQUALS, "b")).filters) == 1
    assert "page=2" in query.describe()
    with pytest.raises(ValueError, match="positive"):
        GridQuery(page=0)


def test_grid_row_and_page_behaviour() -> None:
    row = GridRow("r1", {"title": "Alpha"})
    assert row.cell("title") == "Alpha"
    assert row.cell("missing") == ""
    assert row.contains("ALP")
    assert row.contains("")
    assert not row.contains("zzz")
    page = GridPage((row,), total=5, page=2, per_page=2)
    assert page.start == 3
    assert page.end == 4
    assert page.page_count == 3
    assert "3-4 of 5" in page.describe()
    empty = GridPage((), total=0, page=1, per_page=10)
    assert empty.start == 0


def test_activity_entries_and_cursors() -> None:
    entry = ActivityEntry(1, "finding.created", "user", "Added F-1", "F-1", tags=("v5",))
    assert entry.has_tag("V5")
    assert not entry.has_tag("none")
    assert entry.label() == "#1 Added F-1 → F-1"
    cursor = ActivityCursor(sequence=4, limit=10, severity=ActivitySeverity.ERROR)
    assert cursor.advanced(2).sequence == 4
    assert cursor.advanced(9).sequence == 9
    with pytest.raises(ValueError, match="positive"):
        ActivityCursor(limit=0)


def test_inspector_fields_mask_sensitive_values() -> None:
    field = InspectorField("API token", "secret123", "Security", sensitive=True)
    assert field.display_value() == "••••••••"
    assert field.display_value(True) == "secret123"
    plain = InspectorField("Title", "Note")
    assert plain.display_value() == "Note"


def test_workspace_snapshot_validation() -> None:
    snapshot = WorkspaceSnapshot("main", DockLayout(), (), 0, "abc")
    assert "main" in snapshot.describe()
    with pytest.raises(ValueError, match="name"):
        WorkspaceSnapshot(" ", DockLayout(), (), 0)


def test_sort_spec_reversal() -> None:
    spec = SortSpec("title", SortDirection.ASCENDING)
    assert spec.reversed().direction is SortDirection.DESCENDING
    assert spec.direction is SortDirection.ASCENDING


def test_grid_kind_and_alignment_members() -> None:
    assert {kind.value for kind in GridKind} == {"text", "number", "date", "boolean"}
    assert {align.value for align in TextAlign} == {"start", "center", "end"}
