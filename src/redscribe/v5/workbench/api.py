"""Local API envelope for the v5 workbench surface."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum

from .service import WorkbenchError, WorkbenchService
from .types import (
    ActivityCursor,
    ActivitySeverity,
    DockSide,
    FilterOp,
    FilterSpec,
    GridQuery,
    SortDirection,
    SortSpec,
)

__all__ = [
    "ApiCode",
    "ApiReply",
    "WorkbenchApi",
    "parse_grid_query",
]


class ApiCode(Enum):
    """Machine-readable error categories."""

    INVALID = "invalid_request"
    UNKNOWN = "unknown_action"
    CONFLICT = "conflict"
    INTERNAL = "internal"


@dataclass(frozen=True, slots=True)
class ApiReply:
    """Status plus envelope body."""

    status: int
    body: Mapping[str, object]

    @property
    def ok(self) -> bool:
        """True for successful replies."""
        return 200 <= self.status < 300

    def code(self) -> ApiCode | None:
        """Decode an error code, or ``None`` on success."""
        if self.ok:
            return None
        raw = self.body.get("error")
        if not isinstance(raw, Mapping):
            return None
        try:
            return ApiCode(str(raw.get("code", "internal")))
        except ValueError:
            return ApiCode.INTERNAL


def _etag(data: object) -> str:
    """Stable content hash for an envelope."""
    text = json.dumps(data, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _success(data: object, request_id: str) -> ApiReply:
    """Build a success envelope."""
    return ApiReply(
        200,
        {
            "data": data,
            "meta": {
                "request_id": request_id,
                "version": "v5",
                "etag": _etag(data),
            },
        },
    )


def _error(code: ApiCode, message: str, request_id: str) -> ApiReply:
    """Build an error envelope."""
    status = {
        ApiCode.INVALID: 400,
        ApiCode.UNKNOWN: 404,
        ApiCode.CONFLICT: 409,
        ApiCode.INTERNAL: 500,
    }[code]
    return ApiReply(
        status,
        {
            "error": {"code": code.value, "message": message, "details": []},
            "meta": {"request_id": request_id, "version": "v5", "etag": ""},
        },
    )


def _as_int(raw: Mapping[str, object], key: str, default: int) -> int:
    """Read an integer from a loose mapping, falling back to a default."""
    value = raw.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return default
    try:
        return int(value)
    except ValueError:
        return default


def parse_grid_query(raw: Mapping[str, object]) -> GridQuery:
    """Parse a loose grid request into a validated query."""
    page = _as_int(raw, "page", 1)
    per_page = _as_int(raw, "per_page", 50)
    search = str(raw.get("search", ""))
    group_by = str(raw.get("group_by") or "") or None
    sort_value = str(raw.get("sort") or "")
    sort = None
    if sort_value:
        descending = sort_value.startswith("-")
        column = sort_value.lstrip("-")
        sort = SortSpec(column, SortDirection.DESCENDING if descending else SortDirection.ASCENDING)
    filters: list[FilterSpec] = []
    raw_filters = raw.get("filters", ())
    if isinstance(raw_filters, (list, tuple)):
        for item in raw_filters:
            if not isinstance(item, Mapping):
                continue
            try:
                op = FilterOp(str(item.get("op", "contains")))
            except ValueError:
                continue
            filters.append(FilterSpec(str(item.get("column", "")), op, str(item.get("value", ""))))
    return GridQuery(sort, tuple(filters), group_by, page, per_page, search)


def _layout_row(service: WorkbenchService) -> dict[str, object]:
    """Serialize the current layout."""
    return {
        "left": list(service.layout.left),
        "center": list(service.layout.center),
        "right": list(service.layout.right),
        "bottom": list(service.layout.bottom),
        "left_width": service.layout.left_width,
        "right_width": service.layout.right_width,
        "bottom_height": service.layout.bottom_height,
        "active_center": service.layout.active_center,
        "signature": service.layout.describe(),
    }


def _tab_rows(service: WorkbenchService) -> list[dict[str, object]]:
    """Serialize open tabs."""
    return [
        {
            "id": tab.id,
            "title": tab.title,
            "panel": str(tab.panel),
            "resource": tab.resource,
            "dirty": tab.dirty,
        }
        for tab in service.tabs
    ]


class WorkbenchApi:
    """In-process request facade over :class:`WorkbenchService`."""

    def __init__(self, service: WorkbenchService) -> None:
        self.service = service
        self._counter = 0

    def _next_id(self) -> str:
        self._counter += 1
        return f"v5-wb-{self._counter:06d}"

    def handle(self, raw: Mapping[str, object]) -> ApiReply:
        """Parse and route one action request."""
        action = str(raw.get("action", "")).strip()
        if not action:
            return _error(ApiCode.INVALID, "action is required", self._next_id())
        routes = {
            "layout.toggle": self._toggle,
            "layout.move": self._move,
            "layout.resize": self._resize,
            "layout.activate": self._activate,
            "layout.read": self._layout,
            "tab.open": self._open_tab,
            "tab.close": self._close_tab,
            "tab.list": self._tabs,
            "grid.run": self._grid,
            "activity.query": self._activity,
            "inspector.read": self._inspector,
            "workspace.save": self._save,
            "workspace.load": self._load,
            "workspace.list": self._workspaces,
            "workbench.validate": self._validate,
        }
        handler = routes.get(action)
        if handler is None:
            return _error(ApiCode.UNKNOWN, f"unknown action: {action}", self._next_id())
        try:
            return handler(raw)
        except (ValueError, KeyError) as error:
            return _error(ApiCode.INVALID, str(error), self._next_id())
        except WorkbenchError as error:
            return _error(ApiCode.CONFLICT, str(error), self._next_id())

    def _toggle(self, raw: Mapping[str, object]) -> ApiReply:
        """Toggle a panel."""
        key = str(raw.get("panel", ""))
        side = DockSide(str(raw.get("side", "")).lower()) if raw.get("side") else None
        self.service.toggle_panel(key, side)
        return _success(_layout_row(self.service), self._next_id())

    def _move(self, raw: Mapping[str, object]) -> ApiReply:
        """Move a panel to a new edge."""
        key = str(raw.get("panel", ""))
        side = DockSide(str(raw.get("side", "right")).lower())
        before = str(raw.get("before") or "") or None
        self.service.move_panel(key, side, before)
        return _success(_layout_row(self.service), self._next_id())

    def _resize(self, raw: Mapping[str, object]) -> ApiReply:
        """Resize a dock edge."""
        side = DockSide(str(raw.get("side", "left")).lower())
        size = _as_int(raw, "size", 240)
        self.service.resize_panel(side, size)
        return _success(_layout_row(self.service), self._next_id())

    def _activate(self, raw: Mapping[str, object]) -> ApiReply:
        """Activate a center panel."""
        self.service.activate_panel(str(raw.get("panel", "")))
        return _success(_layout_row(self.service), self._next_id())

    def _layout(self, raw: Mapping[str, object]) -> ApiReply:
        """Read the current layout."""
        return _success(_layout_row(self.service), self._next_id())

    def _open_tab(self, raw: Mapping[str, object]) -> ApiReply:
        """Open a resource tab."""
        tab = self.service.open_tab(
            str(raw.get("id", "")),
            str(raw.get("title", "")),
            str(raw.get("panel", "workbench.editor")),
            str(raw.get("resource", "")),
            str(raw.get("icon", "□")),
        )
        return _success({"id": tab.id, "title": tab.title, "dirty": tab.dirty}, self._next_id())

    def _close_tab(self, raw: Mapping[str, object]) -> ApiReply:
        """Close a resource tab."""
        closed = self.service.close_tab(str(raw.get("id", "")))
        if closed is None:
            return _error(ApiCode.UNKNOWN, "tab not found", self._next_id())
        return _success({"id": closed.id, "closed": True}, self._next_id())

    def _tabs(self, raw: Mapping[str, object]) -> ApiReply:
        """List open tabs."""
        return _success(_tab_rows(self.service), self._next_id())

    def _grid(self, raw: Mapping[str, object]) -> ApiReply:
        """Run a grid query."""
        page = self.service.run_grid(parse_grid_query(raw))
        data = {
            "rows": [{"key": row.key, "cells": dict(row.cells)} for row in page.rows],
            "total": page.total,
            "page": page.page,
            "per_page": page.per_page,
            "start": page.start,
            "end": page.end,
            "groups": [{"label": label, "count": count} for label, count in page.groups],
        }
        return _success(data, self._next_id())

    def _activity(self, raw: Mapping[str, object]) -> ApiReply:
        """Read a timeline window."""
        severity_value = str(raw.get("severity") or "")
        severity = ActivitySeverity(severity_value) if severity_value else None
        cursor = ActivityCursor(
            sequence=_as_int(raw, "since", 0),
            limit=_as_int(raw, "limit", 50),
            severity=severity,
        )
        entries = self.service.activity_since(cursor)
        data = [
            {
                "sequence": entry.sequence,
                "kind": entry.kind,
                "actor": entry.actor,
                "summary": entry.summary,
                "target": entry.target,
                "severity": entry.severity.value,
            }
            for entry in entries
        ]
        return _success(data, self._next_id())

    def _inspector(self, raw: Mapping[str, object]) -> ApiReply:
        """Read masked inspector values."""
        reveal = bool(raw.get("reveal", False))
        data = [
            {"label": label, "value": value}
            for label, value in self.service.visible_inspector(reveal)
        ]
        return _success(data, self._next_id())

    def _save(self, raw: Mapping[str, object]) -> ApiReply:
        """Save a named workspace."""
        snapshot = self.service.save_workspace(str(raw.get("name", "")))
        return _success({"name": snapshot.name, "checksum": snapshot.checksum}, self._next_id())

    def _load(self, raw: Mapping[str, object]) -> ApiReply:
        """Load a named workspace."""
        snapshot = self.service.load_workspace(str(raw.get("name", "")))
        return _success({"name": snapshot.name, "restored": True}, self._next_id())

    def _workspaces(self, raw: Mapping[str, object]) -> ApiReply:
        """List saved workspaces."""
        data = [
            {
                "name": record.name,
                "revision": record.updated,
                "summary": record.snapshot.describe(),
            }
            for record in self.service.workspaces()
        ]
        return _success(data, self._next_id())

    def _validate(self, raw: Mapping[str, object]) -> ApiReply:
        """Return layout validation problems."""
        return _success(list(self.service.validate()), self._next_id())

    def snapshot(self) -> ApiReply:
        """Return a session snapshot."""
        snapshot = self.service.snapshot("current")
        return _success(
            {
                "name": snapshot.name,
                "layout": _layout_row(self.service),
                "tabs": _tab_rows(self.service),
                "activity_count": snapshot.activity_count,
                "checksum": snapshot.checksum,
                "summary": self.service.describe(),
            },
            self._next_id(),
        )

    def recent(self, count: int = 10) -> Sequence[str]:
        """Return recent activity summaries for diagnostics."""
        entries = self.service.activity.entries
        return tuple(entry.summary for entry in entries[-max(0, count) :])
