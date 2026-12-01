"""Workbench service: workspaces, panels, tabs, grid, and activity."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from .activity import ActivityDigest, ActivityStore
from .grid import GridEngine
from .layout import LayoutEngine, PanelCatalog, layout_signature
from .types import (
    ActivityCursor,
    ActivityEntry,
    ActivitySeverity,
    DockLayout,
    DockSide,
    GridColumn,
    GridPage,
    GridQuery,
    GridRow,
    InspectorField,
    PanelId,
    TabSpec,
    WorkspaceSnapshot,
)

__all__ = [
    "WorkbenchError",
    "WorkbenchService",
    "WorkspaceRecord",
    "snapshot_checksum",
]


class WorkbenchError(RuntimeError):
    """Raised for invalid workbench operations."""


@dataclass(frozen=True, slots=True)
class WorkspaceRecord:
    """A named, restorable workbench snapshot."""

    name: str
    snapshot: WorkspaceSnapshot
    updated: int

    def describe(self) -> str:
        """One-line summary."""
        return f"{self.name} @ r{self.updated}: {self.snapshot.describe()}"


def snapshot_checksum(snapshot: WorkspaceSnapshot) -> str:
    """Compute an integrity checksum for a workspace snapshot."""
    signature = layout_signature(snapshot.layout)
    encoded = repr(snapshot.layout)
    for tab in snapshot.tabs:
        encoded += f"|{tab.id}:{tab.title}:{tab.resource}:{tab.dirty}"
    encoded += f"|{snapshot.activity_count}|{signature}"
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]


class WorkbenchService:
    """Mutable session object with immutable, serializable outputs."""

    def __init__(
        self,
        catalog: PanelCatalog,
        columns: Sequence[GridColumn] = (),
        rows: Sequence[GridRow] = (),
        activity_limit: int = 500,
    ) -> None:
        self.catalog = catalog
        self.layout_engine = LayoutEngine(catalog)
        self._layout = self.layout_engine.initial()
        self._tabs: list[TabSpec] = []
        self._grid = GridEngine.create(columns, rows)
        self._activity = ActivityStore(limit=activity_limit)
        self._workspaces: dict[str, WorkspaceRecord] = {}
        self._revision = 0
        self._inspector: tuple[InspectorField, ...] = ()

    @property
    def layout(self) -> DockLayout:
        """Current dock layout."""
        return self._layout

    @property
    def tabs(self) -> tuple[TabSpec, ...]:
        """Open tabs in declaration order."""
        return tuple(self._tabs)

    @property
    def activity(self) -> ActivityStore:
        """The activity store."""
        return self._activity

    @property
    def revision(self) -> int:
        """Monotonic revision of workbench mutations."""
        return self._revision

    @property
    def inspector(self) -> tuple[InspectorField, ...]:
        """Current inspector fields."""
        return self._inspector

    def _changed(self, kind: str, summary: str, target: str = "") -> None:
        """Advance the revision and append an activity entry."""
        self._revision += 1
        self._activity.append(kind, "workbench", summary, target, tags=("v5", "workbench"))

    def toggle_panel(self, key: str | PanelId, side: DockSide | None = None) -> DockLayout:
        """Show or hide a panel."""
        self._layout = self.layout_engine.toggle(self._layout, str(key), side)
        self._changed("panel.toggle", f"Toggled {key}", str(key))
        return self._layout

    def move_panel(
        self, key: str | PanelId, side: DockSide, before: str | None = None
    ) -> DockLayout:
        """Move a panel to another dock edge."""
        self._layout = self.layout_engine.move(self._layout, str(key), side, before)
        self._changed("panel.move", f"Moved {key} to {side.value}", str(key))
        return self._layout

    def resize_panel(self, side: DockSide, size: int) -> DockLayout:
        """Resize a dock edge."""
        self._layout = self.layout_engine.resize(self._layout, side, size)
        self._changed("panel.resize", f"Resized {side.value} to {size}px")
        return self._layout

    def activate_panel(self, key: str | PanelId) -> DockLayout:
        """Focus a center panel."""
        self._layout = self.layout_engine.activate(self._layout, str(key))
        self._changed("panel.activate", f"Activated {key}", str(key))
        return self._layout

    def open_tab(
        self,
        key: str,
        title: str,
        panel: str | PanelId,
        resource: str,
        icon: str = "□",
    ) -> TabSpec:
        """Open a tab, or return the existing one for the same resource."""
        if not key.strip() or not title.strip():
            raise ValueError("tab key and title must not be blank")
        existing = next((tab for tab in self._tabs if tab.resource == resource), None)
        if existing is not None:
            return existing
        tab = TabSpec(key, title, PanelId(str(panel)), resource, icon, True)
        self._tabs.append(tab)
        self._changed("tab.open", f"Opened {title}", resource)
        return tab

    def close_tab(self, key: str) -> TabSpec | None:
        """Close a tab by id."""
        removed = next((tab for tab in self._tabs if tab.id == key), None)
        if removed is None:
            return None
        self._tabs.remove(removed)
        self._changed("tab.close", f"Closed {removed.title}", removed.resource)
        return removed

    def mark_clean(self, key: str) -> bool:
        """Clear a tab's dirty flag."""
        for index, tab in enumerate(self._tabs):
            if tab.id == key:
                self._tabs[index] = tab.mark_clean()
                self._changed("tab.save", f"Saved {tab.title}", tab.resource)
                return True
        return False

    def tabs_for(self, panel: str | PanelId) -> tuple[TabSpec, ...]:
        """Return tabs belonging to one panel."""
        target = str(panel)
        return tuple(tab for tab in self._tabs if str(tab.panel) == target)

    def set_inspector(self, fields: Iterable[InspectorField]) -> tuple[InspectorField, ...]:
        """Replace the inspector field set."""
        self._inspector = tuple(fields)
        self._changed("inspector.update", f"Inspector now has {len(self._inspector)} fields")
        return self._inspector

    def visible_inspector(self, reveal: bool = False) -> tuple[tuple[str, str], ...]:
        """Return label/value pairs with sensitive fields masked by default."""
        return tuple((field.label, field.display_value(reveal)) for field in self._inspector)

    def set_rows(self, rows: Sequence[GridRow]) -> None:
        """Replace the grid data set."""
        self._grid = self._grid.with_rows(rows)
        self._changed("grid.rows", f"Grid now has {len(rows)} rows")

    def run_grid(self, query: GridQuery) -> GridPage:
        """Execute a grid query."""
        return self._grid.run(query)

    def log(
        self,
        kind: str,
        summary: str,
        actor: str = "user",
        target: str = "",
        severity: ActivitySeverity = ActivitySeverity.INFO,
        tags: tuple[str, ...] = (),
    ) -> ActivityEntry:
        """Append a domain activity entry."""
        self._revision += 1
        return self._activity.append(kind, actor, summary, target, severity, tags)

    def activity_since(self, cursor: ActivityCursor) -> tuple[ActivityEntry, ...]:
        """Return timeline entries after a cursor."""
        return self._activity.query(cursor)

    def digest(self) -> ActivityDigest:
        """Summarize the activity timeline."""
        return self._activity.digest()

    def validate(self) -> tuple[str, ...]:
        """Return layout problems, if any."""
        return self.layout_engine.validate(self._layout)

    def snapshot(self, name: str) -> WorkspaceSnapshot:
        """Capture the current workbench as a portable value."""
        base = WorkspaceSnapshot(
            name=name,
            layout=self._layout,
            tabs=tuple(self._tabs),
            activity_count=len(self._activity.entries),
        )
        checksum = snapshot_checksum(base)
        return WorkspaceSnapshot(name, base.layout, base.tabs, base.activity_count, checksum)

    def save_workspace(self, name: str) -> WorkspaceSnapshot:
        """Persist a named snapshot in memory."""
        if not name.strip():
            raise ValueError("workspace name must not be blank")
        snapshot = self.snapshot(name)
        record = WorkspaceRecord(name, snapshot, self._revision)
        self._workspaces[name] = record
        self._changed("workspace.save", f"Saved workspace {name}", name)
        return snapshot

    def load_workspace(self, name: str) -> WorkspaceSnapshot:
        """Restore a saved workspace after checking its checksum."""
        record = self._workspaces.get(name)
        if record is None:
            raise WorkbenchError(f"unknown workspace: {name}")
        snapshot = record.snapshot
        if snapshot_checksum(snapshot) != snapshot.checksum:
            raise WorkbenchError(f"workspace checksum mismatch: {name}")
        problems = self.layout_engine.validate(snapshot.layout)
        if problems:
            raise WorkbenchError(f"invalid workspace layout: {'; '.join(problems)}")
        self._layout = snapshot.layout
        self._tabs = list(snapshot.tabs)
        self._changed("workspace.load", f"Loaded workspace {name}", name)
        return snapshot

    def workspaces(self) -> tuple[WorkspaceRecord, ...]:
        """List saved workspaces in name order."""
        return tuple(self._workspaces[key] for key in sorted(self._workspaces))

    def describe(self) -> str:
        """One-line session summary."""
        return (
            f"{self._layout.describe()} | {len(self._tabs)} tabs | "
            f"{len(self._activity.entries)} events | r{self._revision}"
        )

    def to_mapping(self) -> Mapping[str, object]:
        """Export a compact diagnostics mapping."""
        return {
            "layout": self.layout_engine.serialize(self._layout),
            "tabs": [tab.id for tab in self._tabs],
            "activity": len(self._activity.entries),
            "revision": self._revision,
            "workspaces": sorted(self._workspaces),
        }
