"""Tests for the workbench session service."""

from __future__ import annotations

import pytest

from redscribe.v5.workbench.layout import PanelCatalog
from redscribe.v5.workbench.service import (
    WorkbenchError,
    WorkbenchService,
    snapshot_checksum,
)
from redscribe.v5.workbench.types import (
    ActivityCursor,
    ActivitySeverity,
    DockLayout,
    DockSide,
    FilterOp,
    FilterSpec,
    GridColumn,
    GridKind,
    GridQuery,
    GridRow,
    InspectorField,
    PanelId,
    PanelKind,
    PanelSpec,
    TabSpec,
)


def catalog() -> PanelCatalog:
    return PanelCatalog.from_specs(
        (
            PanelSpec(PanelId("nav.files"), PanelKind.NAV, "Files", DockSide.LEFT, pinned=True),
            PanelSpec(PanelId("nav.tags"), PanelKind.NAV, "Tags", DockSide.LEFT),
            PanelSpec(PanelId("workbench.editor"), PanelKind.EDITOR, "Editor", DockSide.CENTER),
            PanelSpec(PanelId("workbench.graph"), PanelKind.GRAPH, "Graph", DockSide.CENTER),
            PanelSpec(
                PanelId("inspector.root"), PanelKind.INSPECTOR, "Inspector", DockSide.RIGHT, 220
            ),
        )
    )


def columns() -> tuple[GridColumn, ...]:
    return (
        GridColumn("title", "Title", GridKind.TEXT, 300),
        GridColumn("count", "Count", GridKind.NUMBER, 120),
    )


def rows() -> tuple[GridRow, ...]:
    return (
        GridRow("a", {"title": "Alpha", "count": "5"}),
        GridRow("b", {"title": "Beta", "count": "12"}),
    )


def service() -> WorkbenchService:
    return WorkbenchService(catalog(), columns(), rows())


def test_service_starts_with_a_valid_layout() -> None:
    session = service()
    assert session.validate() == ()
    assert session.revision == 0
    assert session.tabs == ()
    assert session.inspector == ()
    assert "L2" in session.describe()


def test_panel_operations_are_recorded() -> None:
    session = service()
    before = session.revision
    layout = session.toggle_panel("nav.tags")
    assert "nav.tags" not in layout.left
    assert session.revision == before + 1
    session.move_panel("nav.tags", DockSide.RIGHT)
    session.resize_panel(DockSide.RIGHT, 999)
    assert session.layout.right_width == 640
    session.activate_panel("workbench.graph")
    assert session.layout.active_center == "workbench.graph"
    assert session.digest().total == 4
    assert isinstance(session.validate(), tuple)


def test_tabs_open_dedupe_close_and_save() -> None:
    session = service()
    first = session.open_tab("t1", "Alpha", "workbench.editor", "notes/a")
    again = session.open_tab("t2", "Alpha", "workbench.editor", "notes/a")
    assert again.id == first.id
    assert len(session.tabs) == 1
    assert session.tabs[0].dirty
    assert len(session.tabs_for("workbench.editor")) == 1
    assert session.tabs_for("inspector.root") == ()
    assert session.mark_clean("t1")
    assert not session.tabs[0].dirty
    assert not session.mark_clean("missing")
    assert session.close_tab("t1") is not None
    assert session.close_tab("t1") is None
    with pytest.raises(ValueError):
        session.open_tab(" ", "Title", "workbench.editor", "x")


def test_inspector_masks_by_default() -> None:
    session = service()
    session.set_inspector(
        (
            InspectorField("Title", "Alpha"),
            InspectorField("Token", "secret", "Security", sensitive=True),
        )
    )
    masked = dict(session.visible_inspector())
    revealed = dict(session.visible_inspector(True))
    assert masked["Token"] == "••••••••"
    assert revealed["Token"] == "secret"
    assert len(session.inspector) == 2


def test_grid_and_activity_delegation() -> None:
    session = service()
    session.set_rows(
        (
            GridRow("a", {"title": "Alpha", "count": "5"}),
            GridRow("b", {"title": "Beta", "count": "12"}),
            GridRow("c", {"title": "Gamma", "count": "3"}),
        )
    )
    page = session.run_grid(
        GridQuery(filters=(FilterSpec("count", FilterOp.GREATER, "4"),), per_page=1)
    )
    assert page.total == 2
    assert len(page.rows) == 1
    entry = session.log("manual", "Checked evidence", "analyst", "E-1", ActivitySeverity.WARNING)
    assert entry.sequence > 0
    assert len(session.activity_since(ActivityCursor(sequence=0, limit=10))) >= 1
    assert session.digest().counts["warning"] == 1


def test_snapshot_checksum_is_stable_and_detects_change() -> None:
    session = service()
    first = session.snapshot("main")
    assert first.checksum == snapshot_checksum(first)
    assert session.snapshot("main").checksum == first.checksum
    session.toggle_panel("nav.tags")
    assert session.snapshot("main").checksum != first.checksum


def test_workspace_save_load_and_list() -> None:
    session = service()
    session.open_tab("t1", "Alpha", "workbench.editor", "notes/a")
    saved = session.save_workspace("focused")
    assert saved.name == "focused"
    assert [record.name for record in session.workspaces()] == ["focused"]
    session.toggle_panel("nav.tags")
    session.close_tab("t1")
    loaded = session.load_workspace("focused")
    assert loaded.checksum == saved.checksum
    assert len(session.tabs) == 1
    assert "focused" in session.workspaces()[0].describe()
    with pytest.raises(WorkbenchError, match="unknown workspace"):
        session.load_workspace("missing")
    with pytest.raises(ValueError, match="name"):
        session.save_workspace("  ")


def test_load_rejects_tampered_snapshot() -> None:
    session = service()
    saved = session.save_workspace("main")
    tampered = saved.__class__(
        saved.name,
        saved.layout.with_size(DockSide.LEFT, 400),
        saved.tabs,
        saved.activity_count,
        saved.checksum,
    )
    session._workspaces["main"] = session._workspaces["main"].__class__(
        "main", tampered, session.revision
    )
    with pytest.raises(WorkbenchError, match="checksum"):
        session.load_workspace("main")


def test_mapping_export_is_serializable() -> None:
    session = service()
    session.save_workspace("main")
    data = session.to_mapping()
    assert data["revision"] == session.revision
    assert data["workspaces"] == ["main"]
    assert isinstance(data["layout"], dict)


def test_initial_layout_uses_catalog_panels() -> None:
    session = service()
    assert isinstance(session.layout, DockLayout)
    assert set(session.layout.all_panels()) == set(catalog().keys())


def test_tab_spec_is_used_directly() -> None:
    tab = TabSpec("x", "X", PanelId("workbench.editor"), "resource")
    assert tab.resource == "resource"
