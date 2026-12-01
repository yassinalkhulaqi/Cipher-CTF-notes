"""Tests for the deterministic dock-layout engine."""

from __future__ import annotations

import pytest

from redscribe.v5.workbench.layout import (
    LayoutCatalogError,
    LayoutEngine,
    PanelCatalog,
    compute_columns,
    fit_layout,
    layout_signature,
    sorted_panels,
)
from redscribe.v5.workbench.types import (
    DockLayout,
    DockSide,
    PanelId,
    PanelKind,
    PanelSpec,
)


def catalog() -> PanelCatalog:
    specs = (
        PanelSpec(PanelId("nav.files"), PanelKind.NAV, "Files", DockSide.LEFT, 0, pinned=True),
        PanelSpec(PanelId("nav.tags"), PanelKind.NAV, "Tags", DockSide.LEFT, 1),
        PanelSpec(PanelId("workbench.editor"), PanelKind.EDITOR, "Editor", DockSide.CENTER, 0),
        PanelSpec(PanelId("workbench.graph"), PanelKind.GRAPH, "Graph", DockSide.CENTER, 1),
        PanelSpec(
            PanelId("inspector.root"), PanelKind.INSPECTOR, "Inspector", DockSide.RIGHT, 0, 220
        ),
        PanelSpec(
            PanelId("activity.feed"), PanelKind.ACTIVITY, "Activity", DockSide.BOTTOM, 0, 160
        ),
    )
    return PanelCatalog.from_specs(specs)


def engine() -> LayoutEngine:
    return LayoutEngine(catalog())


def test_catalog_register_get_and_ordering() -> None:
    source = catalog()
    assert len(source.all()) == 6
    assert source.by_side(DockSide.LEFT)[0].title == "Files"
    assert source.require("workbench.editor").kind is PanelKind.EDITOR
    assert source.get("missing") is None
    with pytest.raises(LayoutCatalogError):
        source.require("missing")
    with pytest.raises(LayoutCatalogError, match="duplicate"):
        source.register(source.specs[0])
    assert source.keys() == tuple(spec.key for spec in sorted_panels(source.specs))
    assert [spec.key for spec in sorted_panels(source.specs)] == list(source.keys())


def test_initial_layout_places_every_panel() -> None:
    layout = engine().initial()
    assert layout.left == ("nav.files", "nav.tags")
    assert layout.center == ("workbench.editor", "workbench.graph")
    assert layout.right == ("inspector.root",)
    assert layout.bottom == ("activity.feed",)
    assert layout.active_center == "workbench.editor"
    assert engine().validate(layout) == ()


def test_toggle_shows_hides_and_moves_panels() -> None:
    service = engine()
    layout = service.initial()
    hidden = service.toggle(layout, "nav.tags")
    assert "nav.tags" not in hidden.left
    assert service.toggle(hidden, "nav.tags").left == layout.left
    moved = service.move(layout, "nav.tags", DockSide.RIGHT, before="inspector.root")
    assert moved.left == ("nav.files",)
    assert moved.right == ("nav.tags", "inspector.root")
    with pytest.raises(LayoutCatalogError):
        service.move(layout, "missing.panel", DockSide.RIGHT)


def test_resize_respects_panel_minimums() -> None:
    service = engine()
    layout = service.initial()
    small = service.resize(layout, DockSide.RIGHT, 40)
    assert small.right_width == 220
    assert service.resize(layout, DockSide.BOTTOM, 40).bottom_height == 120
    assert service.resize(layout, DockSide.CENTER, 999) is layout
    assert service.resize(layout, DockSide.LEFT, 500).left_width == 500


def test_activate_validates_center_membership() -> None:
    service = engine()
    layout = service.initial()
    assert service.activate(layout, "workbench.graph").active_center == "workbench.graph"
    with pytest.raises(LayoutCatalogError, match="not docked in the center"):
        service.activate(layout, "nav.files")


def test_validation_reports_all_problems() -> None:
    broken = DockLayout(
        left=("nav.tags", "nav.tags"),
        center=(),
        right=("ghost.panel",),
        bottom=("activity.feed",),
        active_center="workbench.editor",
    )
    problems = engine().validate(broken)
    assert any("docked twice" in item for item in problems)
    assert any("unknown panel" in item for item in problems)
    assert any("center dock" in item for item in problems)
    assert any("active panel" in item for item in problems)
    assert any("pinned panel missing" in item for item in problems)


def test_layout_serialization_round_trip() -> None:
    service = engine()
    layout = service.initial()
    encoded = service.serialize(layout)
    assert encoded["active_center"] == "workbench.editor"
    assert service.deserialize(encoded) == layout
    assert layout_signature(layout) == layout_signature(service.deserialize(encoded))
    assert layout_signature(layout) != layout_signature(layout.with_size(DockSide.LEFT, 300))
    with pytest.raises(LayoutCatalogError, match="must be a list"):
        service.deserialize({"left": "nav.files"})


def test_layout_describe_changes() -> None:
    service = engine()
    layout = service.initial()
    moved = service.move(layout, "nav.tags", DockSide.RIGHT)
    changes = service.differences(layout, moved)
    assert len(changes) >= 2
    assert any(change.startswith("left:") for change in changes)
    assert any(change.startswith("right:") for change in changes)
    assert service.differences(layout, layout) == ()
    assert service.differences(layout, layout.with_active("workbench.graph"))[-1].startswith(
        "active:"
    )


def test_compute_columns_and_fit_layout() -> None:
    layout = DockLayout(left_width=400, right_width=400, bottom_height=400)
    left, center, right = compute_columns(1200, layout)
    assert left == 400
    assert right == 400
    assert center == 1200 - 56 - 400 - 400 - 4
    assert compute_columns(300, layout)[1] >= 0
    fitted = fit_layout(layout, 600, 500)
    assert fitted.left_width == 200
    assert fitted.right_width == 200
    assert fitted.bottom_height == 166
    assert fitted.left == layout.left
