/** Pure dock-layout helpers for the workbench. */

import {
  EMPTY_LAYOUT,
  PANEL_GLYPHS,
  clamp,
  type DockLayout,
  type DockSide,
  type PanelSpec,
} from "./types";

export function cloneLayout(layout: DockLayout): DockLayout {
  return {
    left: [...layout.left],
    center: [...layout.center],
    right: [...layout.right],
    bottom: [...layout.bottom],
    leftWidth: layout.leftWidth,
    rightWidth: layout.rightWidth,
    bottomHeight: layout.bottomHeight,
    activeCenter: layout.activeCenter,
  };
}

export function initialLayout(specs: PanelSpec[]): DockLayout {
  const layout = cloneLayout(EMPTY_LAYOUT);
  layout.left = [];
  layout.center = [];
  layout.right = [];
  layout.bottom = [];
  for (const spec of [...specs].sort(
    (a, b) => a.order - b.order || a.id.localeCompare(b.id),
  )) {
    layout[spec.side].push(spec.id);
  }
  const editor = specs.find((spec) => spec.kind === "editor");
  if (editor) layout.activeCenter = editor.id;
  return layout;
}

export function panelsOn(layout: DockLayout, side: DockSide): string[] {
  return [...layout[side]];
}

export function togglePanel(
  layout: DockLayout,
  id: string,
  side: DockSide = "center",
): DockLayout {
  const next = cloneLayout(layout);
  for (const edge of ["left", "center", "right", "bottom"] as const) {
    next[edge] = next[edge].filter((item) => item !== id);
  }
  if (!layout[side].includes(id)) next[side].push(id);
  return next;
}

export function movePanel(
  layout: DockLayout,
  id: string,
  side: DockSide,
  before?: string,
): DockLayout {
  const next = togglePanel(layout, id, side);
  if (before && next[side].includes(before)) {
    const without = next[side].filter((item) => item !== id);
    without.splice(without.indexOf(before), 0, id);
    next[side] = without;
  }
  return next;
}

export function resizeEdge(
  layout: DockLayout,
  side: DockSide,
  size: number,
): DockLayout {
  const next = cloneLayout(layout);
  const value = clamp(size, 80, 640);
  if (side === "left") next.leftWidth = value;
  if (side === "right") next.rightWidth = value;
  if (side === "bottom") next.bottomHeight = value;
  return next;
}

export function activatePanel(layout: DockLayout, id: string): DockLayout {
  if (!layout.center.includes(id)) return layout;
  return { ...cloneLayout(layout), activeCenter: id };
}

export function computeColumns(
  viewportWidth: number,
  layout: DockLayout,
  rail = 56,
  gap = 2,
): { left: number; center: number; right: number } {
  const total = Math.max(0, viewportWidth);
  const left = Math.min(layout.leftWidth, Math.floor(total / 3));
  const right = Math.min(layout.rightWidth, Math.floor(total / 3));
  const center = Math.max(0, total - rail - left - right - gap * 2);
  return { left, center, right };
}

export function fitLayout(
  layout: DockLayout,
  viewportWidth: number,
  viewportHeight: number,
): DockLayout {
  return {
    ...cloneLayout(layout),
    leftWidth: Math.min(
      layout.leftWidth,
      Math.max(80, Math.floor(viewportWidth / 3)),
    ),
    rightWidth: Math.min(
      layout.rightWidth,
      Math.max(80, Math.floor(viewportWidth / 3)),
    ),
    bottomHeight: Math.min(
      layout.bottomHeight,
      Math.max(80, Math.floor(viewportHeight / 3)),
    ),
  };
}

export function layoutSignature(layout: DockLayout): string {
  const text = JSON.stringify([
    layout.left,
    layout.center,
    layout.right,
    layout.bottom,
    layout.leftWidth,
    layout.rightWidth,
    layout.bottomHeight,
    layout.activeCenter,
  ]);
  let hash = 2166136261;
  for (let index = 0; index < text.length; index += 1) {
    hash ^= text.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return (hash >>> 0).toString(16).padStart(8, "0");
}

export function serializeLayout(layout: DockLayout): Record<string, unknown> {
  return { ...cloneLayout(layout) };
}

export function deserializeLayout(raw: unknown): DockLayout {
  if (typeof raw !== "object" || raw === null) return cloneLayout(EMPTY_LAYOUT);
  const value = raw as Partial<DockLayout>;
  const list = (input: unknown): string[] =>
    Array.isArray(input)
      ? input.filter((item): item is string => typeof item === "string")
      : [];
  return {
    left: list(value.left),
    center: list(value.center),
    right: list(value.right),
    bottom: list(value.bottom),
    leftWidth: clamp(Number(value.leftWidth) || 248, 80, 640),
    rightWidth: clamp(Number(value.rightWidth) || 296, 80, 640),
    bottomHeight: clamp(Number(value.bottomHeight) || 176, 80, 640),
    activeCenter:
      typeof value.activeCenter === "string"
        ? value.activeCenter
        : "workbench.editor",
  };
}

export function panelGlyph(kind: PanelSpec["kind"], icon?: string): string {
  return icon || PANEL_GLYPHS[kind];
}

export function layoutSummary(layout: DockLayout): string {
  return `L${layout.left.length} C${layout.center.length} R${layout.right.length} B${layout.bottom.length} @ ${layout.activeCenter}`;
}

export function validateLayout(
  layout: DockLayout,
  specs: PanelSpec[],
): string[] {
  const problems: string[] = [];
  const known = new Set(specs.map((spec) => spec.id));
  const all = [
    ...layout.left,
    ...layout.center,
    ...layout.right,
    ...layout.bottom,
  ];
  for (const id of all) {
    if (!known.has(id)) problems.push(`unknown panel: ${id}`);
  }
  if (new Set(all).size !== all.length)
    problems.push("panel docked more than once");
  if (layout.center.length === 0) problems.push("center dock is empty");
  if (!layout.center.includes(layout.activeCenter))
    problems.push("active panel is not docked");
  return problems;
}

export function dockKeys(layout: DockLayout): DockSide[] {
  const keys: DockSide[] = [];
  if (layout.left.length) keys.push("left");
  if (layout.center.length) keys.push("center");
  if (layout.right.length) keys.push("right");
  if (layout.bottom.length) keys.push("bottom");
  return keys;
}
