"""Typed domain model for the v5 workbench surface.

The workbench is described entirely as immutable data. Layouts, grid queries,
and timelines are values that can be serialized, hashed, replayed, and compared
— no widget instances leak into the domain. Wall-clock time is intentionally
absent: activity entries carry monotonic sequence numbers instead.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum

__all__ = [
    "ActivityCursor",
    "ActivityEntry",
    "ActivitySeverity",
    "DockLayout",
    "DockSide",
    "FilterOp",
    "FilterSpec",
    "GridColumn",
    "GridKind",
    "GridPage",
    "GridQuery",
    "GridRow",
    "InspectorField",
    "PanelId",
    "PanelKind",
    "PanelSpec",
    "SortDirection",
    "SortSpec",
    "TabSpec",
    "TextAlign",
    "WorkspaceSnapshot",
    "panel_id",
    "validate_columns",
]


def panel_id(value: str) -> str:
    """Canonicalize a dotted panel identifier."""
    cleaned = value.strip().lower()
    if not cleaned:
        raise ValueError("panel id must not be empty")
    parts = cleaned.split(".")
    if any(not part or not part.replace("-", "").replace("_", "").isalnum() for part in parts):
        raise ValueError(f"invalid panel id: {value!r}")
    return cleaned


class DockSide(Enum):
    """Named dock edges."""

    LEFT = "left"
    RIGHT = "right"
    BOTTOM = "bottom"
    CENTER = "center"

    @property
    def is_rail(self) -> bool:
        """True for the vertical navigation edges."""
        return self in (DockSide.LEFT, DockSide.RIGHT)

    @property
    def css_name(self) -> str:
        """Grid-area name used by the stylesheet."""
        return f"v5-dock-{self.value}"


class PanelKind(Enum):
    """Semantic role of a panel."""

    NAV = "nav"
    EDITOR = "editor"
    FINDINGS = "findings"
    EVIDENCE = "evidence"
    GRAPH = "graph"
    INSPECTOR = "inspector"
    ACTIVITY = "activity"
    SETTINGS = "settings"
    CUSTOM = "custom"

    @property
    def icon(self) -> str:
        """Default glyph for the panel header."""
        return {
            PanelKind.NAV: "≡",
            PanelKind.EDITOR: "✎",
            PanelKind.FINDINGS: "◆",
            PanelKind.EVIDENCE: "⬡",
            PanelKind.GRAPH: "⌘",
            PanelKind.INSPECTOR: "◎",
            PanelKind.ACTIVITY: "∿",
            PanelKind.SETTINGS: "⚙",
            PanelKind.CUSTOM: "□",
        }[self]


class ActivitySeverity(Enum):
    """Visual and semantic weight of an activity entry."""

    INFO = "info"
    SUCCESS = "success"
    WARNING = "warning"
    ERROR = "error"

    @property
    def rank(self) -> int:
        """Sort order from calmest to loudest."""
        return {
            ActivitySeverity.INFO: 0,
            ActivitySeverity.SUCCESS: 1,
            ActivitySeverity.WARNING: 2,
            ActivitySeverity.ERROR: 3,
        }[self]


class FilterOp(Enum):
    """Supported grid filter operators."""

    CONTAINS = "contains"
    EQUALS = "equals"
    STARTS = "starts"
    GREATER = "gt"
    LESS = "lt"
    NOT_EQUALS = "neq"


class SortDirection(Enum):
    """Sort order for a grid column."""

    ASCENDING = "asc"
    DESCENDING = "desc"

    @property
    def reversed(self) -> SortDirection:
        """Return the opposite direction."""
        return (
            SortDirection.DESCENDING if self is SortDirection.ASCENDING else SortDirection.ASCENDING
        )


class GridKind(Enum):
    """Cell value type, which drives comparison and alignment."""

    TEXT = "text"
    NUMBER = "number"
    DATE = "date"
    BOOLEAN = "boolean"


class TextAlign(Enum):
    """Column alignment independent of value type."""

    START = "start"
    CENTER = "center"
    END = "end"


@dataclass(frozen=True, slots=True)
class PanelId:
    """Validated panel identifier."""

    value: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "value", panel_id(self.value))

    @property
    def namespace(self) -> str:
        """First dotted segment."""
        return self.value.split(".", 1)[0]

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class PanelSpec:
    """Registration record for one dockable panel."""

    id: PanelId
    kind: PanelKind
    title: str
    side: DockSide
    order: int = 0
    min_width: int = 180
    min_height: int = 120
    closable: bool = True
    pinned: bool = False
    icon: str = ""

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise ValueError("panel title must not be blank")
        if self.min_width < 80 or self.min_height < 60:
            raise ValueError("panel minimum size is too small")

    @property
    def glyph(self) -> str:
        """Explicit icon, falling back to the kind's default."""
        return self.icon or self.kind.icon

    @property
    def key(self) -> str:
        """Stable string identifier."""
        return str(self.id)


@dataclass(frozen=True, slots=True)
class TabSpec:
    """One open resource tab inside a panel."""

    id: str
    title: str
    panel: PanelId
    resource: str
    icon: str = "□"
    dirty: bool = False

    def __post_init__(self) -> None:
        if not self.id.strip() or not self.title.strip():
            raise ValueError("tab id and title must not be blank")

    def mark_clean(self) -> TabSpec:
        """Return a copy with the dirty flag cleared."""
        return TabSpec(self.id, self.title, self.panel, self.resource, self.icon, False)

    def rename(self, title: str) -> TabSpec:
        """Return a copy with a new title."""
        return TabSpec(self.id, title, self.panel, self.resource, self.icon, self.dirty)


@dataclass(frozen=True, slots=True)
class DockLayout:
    """Panel ids assigned to each dock edge, plus edge sizes."""

    left: tuple[str, ...] = ()
    right: tuple[str, ...] = ()
    bottom: tuple[str, ...] = ()
    center: tuple[str, ...] = ()
    left_width: int = 248
    right_width: int = 296
    bottom_height: int = 176
    active_center: str = "workbench.editor"

    def panels_on(self, side: DockSide) -> tuple[str, ...]:
        """Return the panel ids docked on one edge."""
        return {
            DockSide.LEFT: self.left,
            DockSide.RIGHT: self.right,
            DockSide.BOTTOM: self.bottom,
            DockSide.CENTER: self.center,
        }[side]

    def with_size(self, side: DockSide, size: int) -> DockLayout:
        """Return a copy with an edge resized, clamped to 80..640."""
        value = max(80, min(640, size))
        return DockLayout(
            left=self.left,
            right=self.right,
            bottom=self.bottom,
            center=self.center,
            left_width=value if side is DockSide.LEFT else self.left_width,
            right_width=value if side is DockSide.RIGHT else self.right_width,
            bottom_height=value if side is DockSide.BOTTOM else self.bottom_height,
            active_center=self.active_center,
        )

    def with_panel(self, key: str, side: DockSide, before: str | None = None) -> DockLayout:
        """Add or move a panel to an edge, optionally before a sibling."""
        cleaned = {
            DockSide.LEFT: [item for item in self.left if item != key],
            DockSide.RIGHT: [item for item in self.right if item != key],
            DockSide.BOTTOM: [item for item in self.bottom if item != key],
            DockSide.CENTER: [item for item in self.center if item != key],
        }
        target = cleaned[side]
        if before is not None and before in target:
            target.insert(target.index(before), key)
        else:
            target.append(key)
        return DockLayout(
            left=tuple(cleaned[DockSide.LEFT]),
            right=tuple(cleaned[DockSide.RIGHT]),
            bottom=tuple(cleaned[DockSide.BOTTOM]),
            center=tuple(cleaned[DockSide.CENTER]),
            left_width=self.left_width,
            right_width=self.right_width,
            bottom_height=self.bottom_height,
            active_center=self.active_center,
        )

    def without_panel(self, key: str) -> DockLayout:
        """Remove a panel from every edge."""
        return DockLayout(
            left=tuple(item for item in self.left if item != key),
            right=tuple(item for item in self.right if item != key),
            bottom=tuple(item for item in self.bottom if item != key),
            center=tuple(item for item in self.center if item != key),
            left_width=self.left_width,
            right_width=self.right_width,
            bottom_height=self.bottom_height,
            active_center=("workbench.editor" if self.active_center == key else self.active_center),
        )

    def with_active(self, key: str) -> DockLayout:
        """Select the active center panel."""
        return DockLayout(
            left=self.left,
            right=self.right,
            bottom=self.bottom,
            center=self.center,
            left_width=self.left_width,
            right_width=self.right_width,
            bottom_height=self.bottom_height,
            active_center=key,
        )

    def all_panels(self) -> tuple[str, ...]:
        """Every docked panel id, in dock-order."""
        return (*self.left, *self.center, *self.right, *self.bottom)

    def duplicates(self) -> tuple[str, ...]:
        """Panel ids docked more than once."""
        seen: set[str] = set()
        repeated: list[str] = []
        for key in self.all_panels():
            if key in seen and key not in repeated:
                repeated.append(key)
            seen.add(key)
        return tuple(repeated)

    def describe(self) -> str:
        """One-line summary for snapshots."""
        return (
            f"L{len(self.left)} C{len(self.center)} R{len(self.right)} "
            f"B{len(self.bottom)} @ {self.active_center}"
        )


@dataclass(frozen=True, slots=True)
class GridColumn:
    """A single data-grid column definition."""

    key: str
    title: str
    kind: GridKind = GridKind.TEXT
    width: int = 160
    align: TextAlign = TextAlign.START
    sortable: bool = True
    filterable: bool = True

    def __post_init__(self) -> None:
        if not self.key.strip() or not self.title.strip():
            raise ValueError("column key and title must not be blank")
        if self.width < 48 or self.width > 640:
            raise ValueError("column width must be between 48 and 640")


def validate_columns(columns: Sequence[GridColumn]) -> tuple[str, ...]:
    """Return problems with a column set, in stable order."""
    keys = [column.key for column in columns]
    problems: list[str] = []
    if not keys:
        problems.append("at least one column is required")
    if len(keys) != len(set(keys)):
        problems.append("column keys must be unique")
    if any(column.width < 80 for column in columns):
        problems.append("columns narrower than 80px are unreadable")
    return tuple(problems)


@dataclass(frozen=True, slots=True)
class SortSpec:
    """Column sort instruction."""

    column: str
    direction: SortDirection = SortDirection.ASCENDING

    def reversed(self) -> SortSpec:
        """Return the same column sorted the other way."""
        return SortSpec(self.column, self.direction.reversed)


@dataclass(frozen=True, slots=True)
class FilterSpec:
    """One grid filter predicate."""

    column: str
    op: FilterOp
    value: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "op", FilterOp(self.op))

    def matches(self, cell: str) -> bool:
        """Evaluate the predicate against a single cell value."""
        left = cell.strip().lower()
        right = self.value.strip().lower()
        if self.op is FilterOp.CONTAINS:
            return right in left
        if self.op is FilterOp.EQUALS:
            return left == right
        if self.op is FilterOp.NOT_EQUALS:
            return left != right
        if self.op is FilterOp.STARTS:
            return left.startswith(right)
        if self.op is FilterOp.GREATER:
            return _numeric(left) > _numeric(right)
        return _numeric(left) < _numeric(right)


def _numeric(value: str) -> float:
    """Parse a numeric cell, returning negative infinity when invalid."""
    try:
        return float(value)
    except ValueError:
        return float("-inf")


@dataclass(frozen=True, slots=True)
class GridQuery:
    """Complete grid request: sort, filters, grouping, and pagination."""

    sort: SortSpec | None = None
    filters: tuple[FilterSpec, ...] = ()
    group_by: str | None = None
    page: int = 1
    per_page: int = 50
    search: str = ""

    def __post_init__(self) -> None:
        if self.page < 1 or self.per_page < 1:
            raise ValueError("page and per_page must be positive")

    def with_page(self, page: int) -> GridQuery:
        """Return a copy on another page."""
        return GridQuery(self.sort, self.filters, self.group_by, page, self.per_page, self.search)

    def with_sort(self, column: str) -> GridQuery:
        """Toggle sort direction for a column."""
        current = self.sort
        ascending = (
            current.direction is SortDirection.ASCENDING
            if current is not None and current.column == column
            else False
        )
        direction = SortDirection.DESCENDING if ascending else SortDirection.ASCENDING
        return GridQuery(
            SortSpec(column, direction), self.filters, self.group_by, 1, self.per_page, self.search
        )

    def with_filter(self, predicate: FilterSpec) -> GridQuery:
        """Append a filter, replacing one already targeting the same column."""
        kept = tuple(item for item in self.filters if item.column != predicate.column)
        return GridQuery(
            self.sort, (*kept, predicate), self.group_by, 1, self.per_page, self.search
        )

    def describe(self) -> str:
        """One-line summary of the query."""
        sort = self.sort.column if self.sort else "none"
        return f"sort={sort} filters={len(self.filters)} page={self.page}"


@dataclass(frozen=True, slots=True)
class GridRow:
    """One row of cell values keyed by column key."""

    key: str
    cells: Mapping[str, str] = field(default_factory=dict)

    def cell(self, column: str) -> str:
        """Look up a cell, returning an empty string when absent."""
        return self.cells.get(column, "")

    def contains(self, needle: str) -> bool:
        """True when any cell contains the case-insensitive needle."""
        text = needle.strip().lower()
        return not text or any(text in value.lower() for value in self.cells.values())


@dataclass(frozen=True, slots=True)
class GridPage:
    """A stable, bounded slice of grid rows."""

    rows: tuple[GridRow, ...]
    total: int
    page: int
    per_page: int
    groups: tuple[tuple[str, int], ...] = ()

    @property
    def start(self) -> int:
        """One-based index of the first row."""
        return (self.page - 1) * self.per_page + 1 if self.total else 0

    @property
    def end(self) -> int:
        """One-based index of the last row."""
        return min(self.total, self.page * self.per_page)

    @property
    def page_count(self) -> int:
        """Number of available pages."""
        return max(1, (self.total + self.per_page - 1) // self.per_page)

    def describe(self) -> str:
        """One-line summary for status bars."""
        return f"{self.start}-{self.end} of {self.total}"


@dataclass(frozen=True, slots=True)
class ActivityEntry:
    """One immutable timeline entry."""

    sequence: int
    kind: str
    actor: str
    summary: str
    target: str = ""
    severity: ActivitySeverity = ActivitySeverity.INFO
    tags: tuple[str, ...] = ()

    def has_tag(self, tag: str) -> bool:
        """True when a tag is present."""
        return tag.strip().lower() in self.tags

    def label(self) -> str:
        """Compact one-line label."""
        suffix = f" → {self.target}" if self.target else ""
        return f"#{self.sequence} {self.summary}{suffix}"


@dataclass(frozen=True, slots=True)
class ActivityCursor:
    """Cursor for incremental timeline reads."""

    sequence: int = 0
    limit: int = 50
    severity: ActivitySeverity | None = None

    def __post_init__(self) -> None:
        if self.limit < 1:
            raise ValueError("limit must be positive")

    def advanced(self, sequence: int) -> ActivityCursor:
        """Return a cursor positioned after a given sequence."""
        return ActivityCursor(max(self.sequence, sequence), self.limit, self.severity)


@dataclass(frozen=True, slots=True)
class InspectorField:
    """One labeled property in the detail inspector."""

    label: str
    value: str
    group: str = "Details"
    kind: GridKind = GridKind.TEXT
    sensitive: bool = False

    def display_value(self, reveal: bool = False) -> str:
        """Return the value, masking sensitive fields by default."""
        if self.sensitive and not reveal:
            return "••••••••"
        return self.value


@dataclass(frozen=True, slots=True)
class WorkspaceSnapshot:
    """Serializable workbench state with an integrity checksum."""

    name: str
    layout: DockLayout
    tabs: tuple[TabSpec, ...]
    activity_count: int
    checksum: str = ""

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("workspace name must not be blank")

    def describe(self) -> str:
        """One-line summary for a workspace picker."""
        return f"{self.name}: {self.layout.describe()} ({len(self.tabs)} tabs)"
