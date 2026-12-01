"""Deterministic dock-layout engine.

A layout is a pure value: given a panel catalog and a ``DockLayout``, every
function here returns a new layout. No widget is created and no DOM is touched.
That makes layout changes unit-testable and lets the same snapshot be restored
in a desktop shell or a browser tab.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from .types import DockLayout, DockSide, PanelId, PanelKind, PanelSpec, panel_id

__all__ = [
    "LayoutCatalogError",
    "LayoutEngine",
    "PanelCatalog",
    "compute_columns",
    "fit_layout",
    "layout_signature",
]


class LayoutCatalogError(ValueError):
    """Raised for invalid panel registration or layout data."""


@dataclass(frozen=True, slots=True)
class PanelCatalog:
    """Immutable collection of dockable panel definitions."""

    specs: tuple[PanelSpec, ...] = ()

    @classmethod
    def from_specs(cls, specs: Iterable[PanelSpec]) -> PanelCatalog:
        """Build a catalog from an iterable of specs."""
        return cls(tuple(specs))

    def register(self, spec: PanelSpec) -> PanelCatalog:
        """Return a new catalog with one more spec."""
        if self.get(spec.id) is not None:
            raise LayoutCatalogError(f"duplicate panel: {spec.key}")
        return PanelCatalog((*self.specs, spec))

    def get(self, key: str | PanelId) -> PanelSpec | None:
        """Look up a spec by id."""
        target = str(key)
        return next((spec for spec in self.specs if spec.key == target), None)

    def require(self, key: str | PanelId) -> PanelSpec:
        """Look up a spec, raising when absent."""
        spec = self.get(key)
        if spec is None:
            raise LayoutCatalogError(f"unknown panel: {key}")
        return spec

    def by_side(self, side: DockSide) -> tuple[PanelSpec, ...]:
        """Return specs for an edge in declared order."""
        rows = [spec for spec in self.specs if spec.side is side]
        return tuple(sorted(rows, key=lambda spec: (spec.order, spec.key)))

    def all(self) -> tuple[PanelSpec, ...]:
        """Return every spec in deterministic order."""
        return tuple(
            sorted(
                self.specs,
                key=lambda spec: (spec.side.value, spec.order, spec.key),
            )
        )

    def keys(self) -> tuple[str, ...]:
        """Return all registered panel ids in deterministic order."""
        return tuple(spec.key for spec in self.all())


def _as_int(raw: Mapping[str, object], key: str, default: int) -> int:
    """Read an integer from a loose mapping, falling back to a default."""
    value = raw.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return default
    try:
        return int(value)
    except ValueError:
        return default


def _side_from_value(value: str) -> DockSide:
    """Parse a dock side from serialized text."""
    try:
        return DockSide(value.strip().lower())
    except ValueError as error:
        raise LayoutCatalogError(f"unknown dock side: {value!r}") from error


class LayoutEngine:
    """Pure transformations over dock layouts."""

    def __init__(self, catalog: PanelCatalog) -> None:
        self.catalog = catalog

    def initial(self) -> DockLayout:
        """Build the catalog's default layout."""
        layout = DockLayout()
        for spec in self.catalog.all():
            layout = layout.with_panel(spec.key, spec.side)
        editor = next((spec for spec in self.catalog.all() if spec.kind is PanelKind.EDITOR), None)
        if editor is not None:
            layout = layout.with_active(editor.key)
        return layout

    def toggle(self, layout: DockLayout, key: str, side: DockSide | None = None) -> DockLayout:
        """Show a panel when hidden, hide it when visible."""
        target = panel_id(key)
        spec = self.catalog.require(target)
        destination = side or spec.side
        if target in layout.panels_on(destination):
            return layout.without_panel(target)
        return layout.with_panel(target, destination)

    def move(
        self, layout: DockLayout, key: str, side: DockSide, before: str | None = None
    ) -> DockLayout:
        """Move a panel to another edge."""
        target = panel_id(key)
        self.catalog.require(target)
        return layout.with_panel(target, side, before)

    def resize(self, layout: DockLayout, side: DockSide, size: int) -> DockLayout:
        """Resize an edge, respecting the largest minimum panel size on it."""
        if side is DockSide.CENTER:
            return layout
        panels = [self.catalog.require(key) for key in layout.panels_on(side)]
        minimum = (
            max((spec.min_width for spec in panels), default=80)
            if side.is_rail
            else max((spec.min_height for spec in panels), default=80)
        )
        return layout.with_size(side, max(minimum, size))

    def activate(self, layout: DockLayout, key: str) -> DockLayout:
        """Select a center panel, validating the choice."""
        target = panel_id(key)
        self.catalog.require(target)
        if target not in layout.center:
            raise LayoutCatalogError(f"panel is not docked in the center: {target}")
        return layout.with_active(target)

    def validate(self, layout: DockLayout) -> tuple[str, ...]:
        """Return every problem with a layout, in stable order."""
        problems: list[str] = []
        all_keys = layout.all_panels()
        for key in all_keys:
            if self.catalog.get(key) is None:
                problems.append(f"unknown panel docked: {key}")
        for key in layout.duplicates():
            problems.append(f"panel docked twice: {key}")
        for spec in self.catalog.specs:
            if spec.pinned and spec.key not in all_keys:
                problems.append(f"pinned panel missing: {spec.key}")
        if not layout.center:
            problems.append("center dock must contain at least one panel")
        if layout.active_center not in layout.center:
            problems.append(f"active panel not docked: {layout.active_center}")
        return tuple(problems)

    def serialize(self, layout: DockLayout) -> dict[str, object]:
        """Convert a layout into a portable mapping."""
        return {
            "left": list(layout.left),
            "center": list(layout.center),
            "right": list(layout.right),
            "bottom": list(layout.bottom),
            "left_width": layout.left_width,
            "right_width": layout.right_width,
            "bottom_height": layout.bottom_height,
            "active_center": layout.active_center,
        }

    def deserialize(self, raw: Mapping[str, object]) -> DockLayout:
        """Rebuild a layout from a mapping, rejecting unknown dock edges."""
        edges: dict[str, tuple[str, ...]] = {}
        for edge in ("left", "center", "right", "bottom"):
            value = raw.get(edge, ())
            if not isinstance(value, (list, tuple)):
                raise LayoutCatalogError(f"{edge} must be a list of panel ids")
            edges[edge] = tuple(str(item) for item in value)
        return DockLayout(
            left=edges["left"],
            center=edges["center"],
            right=edges["right"],
            bottom=edges["bottom"],
            left_width=_as_int(raw, "left_width", 248),
            right_width=_as_int(raw, "right_width", 296),
            bottom_height=_as_int(raw, "bottom_height", 176),
            active_center=str(raw.get("active_center", "workbench.editor")),
        )

    def differences(self, before: DockLayout, after: DockLayout) -> tuple[str, ...]:
        """Describe changes between two layouts."""
        changes: list[str] = []
        for side in DockSide:
            old = before.panels_on(side)
            new = after.panels_on(side)
            if old != new:
                changes.append(f"{side.value}: {','.join(old) or '-'} -> {','.join(new) or '-'}")
        if before.active_center != after.active_center:
            changes.append(f"active: {before.active_center} -> {after.active_center}")
        if (
            before.left_width != after.left_width
            or before.right_width != after.right_width
            or before.bottom_height != after.bottom_height
        ):
            changes.append(
                f"sizes: {before.left_width}/{before.right_width}/{before.bottom_height} "
                f"-> {after.left_width}/{after.right_width}/{after.bottom_height}"
            )
        return tuple(changes)


def compute_columns(
    viewport_width: int,
    layout: DockLayout,
    rail: int = 56,
    gap: int = 2,
) -> tuple[int, int, int]:
    """Compute ``(left, center, right)`` pixel widths for a viewport."""
    total = max(0, viewport_width)
    left = min(layout.left_width, max(0, total // 3))
    right = min(layout.right_width, max(0, total // 3))
    center = max(0, total - rail - left - right - gap * 2)
    return left, center, right


def fit_layout(layout: DockLayout, viewport_width: int, viewport_height: int) -> DockLayout:
    """Clamp edge sizes so a small viewport never collapses the center."""
    max_side = max(80, viewport_width // 3)
    max_bottom = max(80, viewport_height // 3)
    return DockLayout(
        left=tuple(layout.left),
        center=tuple(layout.center),
        right=tuple(layout.right),
        bottom=tuple(layout.bottom),
        left_width=min(layout.left_width, max_side),
        right_width=min(layout.right_width, max_side),
        bottom_height=min(layout.bottom_height, max_bottom),
        active_center=layout.active_center,
    )


def layout_signature(layout: DockLayout) -> str:
    """Stable content hash of a layout."""
    encoded = json.dumps(
        {
            "left": list(layout.left),
            "center": list(layout.center),
            "right": list(layout.right),
            "bottom": list(layout.bottom),
            "left_width": layout.left_width,
            "right_width": layout.right_width,
            "bottom_height": layout.bottom_height,
            "active_center": layout.active_center,
        },
        sort_keys=True,
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]


def sorted_panels(specs: Sequence[PanelSpec]) -> tuple[PanelSpec, ...]:
    """Return specs sorted by dock, order, and id."""
    return tuple(sorted(specs, key=lambda spec: (spec.side.value, spec.order, spec.key)))
