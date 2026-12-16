/**
 * Deterministic layered layout for the SVG graph canvas.
 *
 * Levels come from the condensation of strongly connected components, so a
 * cycle occupies one shared layer instead of inflating levels forever. Nodes
 * inside a layer are ordered by identifier and each layer is centered against
 * the widest layer. Coordinates are integers derived only from the options and
 * the graph, which keeps snapshots and visual regression checks stable.
 */

import { condensation, type GraphIndex } from "./graph";
import {
  DEFAULT_LAYOUT,
  stableChecksum,
  type GraphLayout,
  type LayoutDirection,
  type LayoutEdge,
  type LayoutNode,
  type LayoutOptions,
} from "./types";

const DIRECTIONS: readonly LayoutDirection[] = ["vertical", "horizontal"];

export function normalizeLayoutOptions(
  options: Partial<LayoutOptions> = {},
): LayoutOptions {
  const merged: LayoutOptions = { ...DEFAULT_LAYOUT, ...options };
  if (!DIRECTIONS.includes(merged.direction)) {
    throw new Error(`Unknown layout direction: ${merged.direction}`);
  }
  for (const key of [
    "nodeWidth",
    "nodeHeight",
    "gapX",
    "gapY",
    "margin",
  ] as const) {
    const value = merged[key];
    if (!Number.isInteger(value) || value < 0) {
      throw new Error(`Layout ${key} must be a non-negative integer`);
    }
  }
  if (merged.nodeWidth < 1 || merged.nodeHeight < 1) {
    throw new Error("Layout nodes must have a positive size");
  }
  return merged;
}

export function layoutGraph(
  index: GraphIndex,
  options: Partial<LayoutOptions> = {},
): GraphLayout {
  const opts = normalizeLayoutOptions(options);
  if (index.nodes.length === 0) {
    return {
      graphId: index.document.id,
      nodes: [],
      edges: [],
      width: 0,
      height: 0,
      levels: 0,
      direction: opts.direction,
    };
  }
  const collapsed = condensation(index);
  const layers = new Map<number, string[]>();
  for (const id of [...index.nodeMap.keys()].sort()) {
    const level = collapsed.levels[collapsed.indexOf.get(id) ?? 0] ?? 0;
    const group = layers.get(level) ?? [];
    group.push(id);
    layers.set(level, group);
  }
  const levelKeys = [...layers.keys()].sort((left, right) => left - right);
  for (const level of levelKeys) layers.get(level)?.sort();
  const widest = Math.max(
    ...levelKeys.map((level) => layers.get(level)?.length ?? 0),
  );
  const positions = new Map<string, LayoutNode>();
  for (const level of levelKeys) {
    const group = layers.get(level) ?? [];
    const offset = Math.floor(
      ((widest - group.length) * (opts.nodeWidth + opts.gapX)) / 2,
    );
    group.forEach((id, order) => {
      const node = index.nodeMap.get(id);
      if (!node) return;
      const x =
        opts.direction === "vertical"
          ? opts.margin + offset + order * (opts.nodeWidth + opts.gapX)
          : opts.margin + level * (opts.nodeWidth + opts.gapX);
      const y =
        opts.direction === "vertical"
          ? opts.margin + level * (opts.nodeHeight + opts.gapY)
          : opts.margin + offset + order * (opts.nodeHeight + opts.gapY);
      positions.set(id, {
        id,
        label: node.label,
        kind: node.kind,
        level,
        order,
        x,
        y,
        width: opts.nodeWidth,
        height: opts.nodeHeight,
      });
    });
  }
  const layoutNodes = [...index.nodeMap.keys()]
    .sort()
    .map((id) => positions.get(id))
    .filter((node): node is LayoutNode => node !== undefined);
  const layoutEdges: LayoutEdge[] = [];
  for (const edge of index.edges) {
    const source = positions.get(edge.source);
    const target = positions.get(edge.target);
    if (!source || !target) continue;
    layoutEdges.push({
      source: edge.source,
      target: edge.target,
      relation: edge.relation,
      weight: edge.weight,
      x1: centerX(source),
      y1: centerY(source),
      x2: centerX(target),
      y2: centerY(target),
    });
  }
  const levelCount = levelKeys.length;
  const width =
    opts.direction === "vertical"
      ? opts.margin * 2 + widest * (opts.nodeWidth + opts.gapX) - opts.gapX
      : opts.margin * 2 + levelCount * (opts.nodeWidth + opts.gapX) - opts.gapX;
  const height =
    opts.direction === "vertical"
      ? opts.margin * 2 + levelCount * (opts.nodeHeight + opts.gapY) - opts.gapY
      : opts.margin * 2 + widest * (opts.nodeHeight + opts.gapY) - opts.gapY;
  return {
    graphId: index.document.id,
    nodes: layoutNodes,
    edges: layoutEdges,
    width: Math.max(0, width),
    height: Math.max(0, height),
    levels: levelCount,
    direction: opts.direction,
  };
}

export function centerX(node: LayoutNode): number {
  return node.x + node.width / 2;
}

export function centerY(node: LayoutNode): number {
  return node.y + node.height / 2;
}

export function nodeAt(
  layout: GraphLayout,
  nodeId: string,
): LayoutNode | undefined {
  return layout.nodes.find((node) => node.id === nodeId);
}

export function nodesAtLevel(layout: GraphLayout, level: number): LayoutNode[] {
  return layout.nodes
    .filter((node) => node.level === level)
    .sort((left, right) => left.order - right.order);
}

export function layoutLevels(layout: GraphLayout): number[][] {
  const levels: number[][] = [];
  for (let level = 0; level < layout.levels; level += 1) {
    levels.push(nodesAtLevel(layout, level).map((node) => node.order));
  }
  return levels;
}

export function layoutEdgeKey(edge: LayoutEdge): string {
  return `${edge.source}\u0000${edge.target}\u0000${edge.relation}`;
}

export function layoutChecksum(layout: GraphLayout): string {
  return stableChecksum({
    graph_id: layout.graphId,
    direction: layout.direction,
    levels: layout.levels,
    width: layout.width,
    height: layout.height,
    nodes: layout.nodes,
    edges: layout.edges,
  });
}

export function nextNodeId(
  layout: GraphLayout,
  current: string | null,
  delta: number,
): string | null {
  if (layout.nodes.length === 0) return null;
  const ordered = [...layout.nodes].sort((left, right) =>
    left.level === right.level
      ? left.order - right.order
      : left.level - right.level,
  );
  const position =
    current === null ? -1 : ordered.findIndex((node) => node.id === current);
  const next = (position + delta + ordered.length) % ordered.length;
  return ordered[Math.max(0, Math.min(ordered.length - 1, next))].id;
}

export function edgeLabel(edge: LayoutEdge): string {
  return `${edge.source} ${edge.relation} ${edge.target} (${edge.weight})`;
}
