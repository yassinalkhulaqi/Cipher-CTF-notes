"""Tests for the v5 workbench API envelope."""

from __future__ import annotations

from redscribe.v5.workbench.api import ApiCode, ApiReply, WorkbenchApi, parse_grid_query
from redscribe.v5.workbench.layout import PanelCatalog
from redscribe.v5.workbench.service import WorkbenchService
from redscribe.v5.workbench.types import (
    ActivitySeverity,
    DockSide,
    FilterOp,
    GridColumn,
    GridKind,
    GridRow,
    InspectorField,
    PanelId,
    PanelKind,
    PanelSpec,
)


def make_api() -> WorkbenchApi:
    catalog = PanelCatalog.from_specs(
        (
            PanelSpec(PanelId("nav.files"), PanelKind.NAV, "Files", DockSide.LEFT),
            PanelSpec(PanelId("workbench.editor"), PanelKind.EDITOR, "Editor", DockSide.CENTER),
            PanelSpec(PanelId("inspector.root"), PanelKind.INSPECTOR, "Inspector", DockSide.RIGHT),
        )
    )
    columns = (GridColumn("title", "Title", GridKind.TEXT, 200),)
    rows = (GridRow("a", {"title": "Alpha"}), GridRow("b", {"title": "Beta"}))
    return WorkbenchApi(WorkbenchService(catalog, columns, rows))


def test_grid_query_parser() -> None:
    query = parse_grid_query(
        {
            "page": 2,
            "per_page": 10,
            "sort": "-title",
            "group_by": "title",
            "search": "alpha",
            "filters": [
                {"column": "title", "op": "contains", "value": "a"},
                {"column": "title", "op": "unknown", "value": "b"},
                "not-a-mapping",
            ],
        }
    )
    assert query.page == 2
    assert query.per_page == 10
    assert query.search == "alpha"
    assert query.group_by == "title"
    assert query.sort is not None
    assert query.sort.direction.value == "desc"
    assert len(query.filters) == 1
    assert query.filters[0].op is FilterOp.CONTAINS
    assert parse_grid_query({}).page == 1


def test_layout_read_and_mutation_actions() -> None:
    api = make_api()
    read = api.handle({"action": "layout.read"})
    assert read.ok
    assert read.body["data"]["active_center"] == "workbench.editor"
    toggled = api.handle({"action": "layout.toggle", "panel": "nav.files"})
    assert toggled.ok
    assert toggled.body["data"]["left"] == []
    moved = api.handle({"action": "layout.move", "panel": "nav.files", "side": "right"})
    assert moved.ok
    assert "nav.files" in moved.body["data"]["right"]
    resized = api.handle({"action": "layout.resize", "side": "left", "size": 320})
    assert resized.ok
    assert resized.body["data"]["left_width"] == 320
    activated = api.handle({"action": "layout.activate", "panel": "workbench.editor"})
    assert activated.ok


def test_tab_actions() -> None:
    api = make_api()
    opened = api.handle(
        {
            "action": "tab.open",
            "id": "t1",
            "title": "Alpha",
            "panel": "workbench.editor",
            "resource": "n:1",
        }
    )
    assert opened.ok
    assert opened.body["data"]["dirty"] is True
    listed = api.handle({"action": "tab.list"})
    assert len(listed.body["data"]) == 1
    closed = api.handle({"action": "tab.close", "id": "t1"})
    assert closed.ok
    missing = api.handle({"action": "tab.close", "id": "t1"})
    assert not missing.ok
    assert missing.code() is ApiCode.UNKNOWN


def test_grid_activity_and_inspector_actions() -> None:
    api = make_api()
    page = api.handle({"action": "grid.run", "search": "alpha", "per_page": 1})
    assert page.ok
    assert page.body["data"]["total"] == 1
    assert len(page.body["data"]["rows"]) == 1
    api.service.set_inspector((InspectorField("Token", "secret", sensitive=True),))
    masked = api.handle({"action": "inspector.read"})
    revealed = api.handle({"action": "inspector.read", "reveal": True})
    assert masked.body["data"][0]["value"] == "••••••••"
    assert revealed.body["data"][0]["value"] == "secret"
    api.service.log("manual", "Checked", severity=ActivitySeverity.WARNING)
    events = api.handle({"action": "activity.query", "since": 0, "limit": 10})
    assert events.ok
    assert events.body["data"][-1]["severity"] == "warning"


def test_workspace_actions() -> None:
    api = make_api()
    saved = api.handle({"action": "workspace.save", "name": "main"})
    assert saved.ok
    assert saved.body["data"]["checksum"]
    listed = api.handle({"action": "workspace.list"})
    assert listed.body["data"][0]["name"] == "main"
    loaded = api.handle({"action": "workspace.load", "name": "main"})
    assert loaded.ok
    assert loaded.body["data"]["restored"] is True
    missing = api.handle({"action": "workspace.load", "name": "ghost"})
    assert not missing.ok
    assert missing.code() is ApiCode.CONFLICT


def test_error_paths() -> None:
    api = make_api()
    invalid = api.handle({})
    assert invalid.status == 400
    assert invalid.code() is ApiCode.INVALID
    unknown = api.handle({"action": "nope.nope"})
    assert unknown.status == 404
    assert unknown.code() is ApiCode.UNKNOWN
    bad_side = api.handle({"action": "layout.resize", "side": "middle", "size": 10})
    assert bad_side.status == 400
    assert bad_side.code() is ApiCode.INVALID
    reply = ApiReply(200, {"data": 1})
    assert reply.ok
    assert reply.code() is None


def test_snapshot_and_validation_endpoints() -> None:
    api = make_api()
    snapshot = api.snapshot()
    assert snapshot.ok
    assert snapshot.body["data"]["checksum"]
    assert snapshot.body["data"]["summary"]
    checks = api.handle({"action": "workbench.validate"})
    assert checks.ok
    assert checks.body["data"] == []
    assert len(api.recent()) >= 0
