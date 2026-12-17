/**
 * Deterministic layered layout for the playbook DAG canvas.
 *
 * Levels come from the DAG's longest-path depth. Nodes inside a level are
 * ordered by identifier and each level is centered against the widest one.
 * Coordinates are integers derived only from the options and the graph, which
 * keeps snapshots and visual regression checks stable.
 */

import { DagIndex, levelOf } from "./dag";
import {
  DEFAULT_NODE_HEIGHT,
  DEFAULT_NODE_WIDTH,
  StepSpec,
  truncate,
} from "./types";

export type LayoutDirection = "vertical" | "horizontal";

export interface LayoutOptions {
  readonly direction: LayoutDirection;
  readonly nodeWidth: number;
  readonly nodeHeight: number;
  readonly gapX: number;
  readonly gapY: number;
  readonly margin: number;
}

export const DEFAULT_LAYOUT: LayoutOptions = {
  direction: "vertical",
  nodeWidth: DEFAULT_NODE_WIDTH,
  nodeHeight: DEFAULT_NODE_HEIGHT,
  gapX: 32,
  gapY: 56,
  margin: 24,
};

export interface LayoutNode {
  readonly id: string;
  readonly label: string;
  readonly level: number;
  readonly order: number;
  readonly x: number;
  readonly y: number;
  readonly width: number;
  readonly height: number;
  readonly dependencies: readonly string[];
  readonly outputs: readonly string[];
}

export interface LayoutEdge {
  readonly source: string;
  readonly target: string;
  readonly x1: number;
  readonly y1: number;
  readonly x2: number;
  readonly y2: number;
}

export interface PlaybookLayout {
  readonly playbookId: string;
  readonly nodes: readonly LayoutNode[];
  readonly edges: readonly LayoutEdge[];
  readonly width: number;
  readonly height: number;
  readonly levels: number;
  readonly direction: LayoutDirection;
}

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

function nodeLabel(step: StepSpec): string {
  return truncate(step.title, 28);
}

export function layoutPlaybook(
  index: DagIndex,
  playbookId: string,
  options: Partial<LayoutOptions> = {},
): PlaybookLayout {
  const opts = normalizeLayoutOptions(options);
  if (index.steps.length === 0) {
    return {
      playbookId,
      nodes: [],
      edges: [],
      width: 0,
      height: 0,
      levels: 0,
      direction: opts.direction,
    };
  }
  const layers = new Map<number, string[]>();
  for (const step of index.steps) {
    const level = Math.max(0, levelOf(index, step.id));
    const group = layers.get(level) ?? [];
    group.push(step.id);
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
      const step = index.stepMap.get(id);
      if (step === undefined) return;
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
        label: nodeLabel(step),
        level,
        order,
        x,
        y,
        width: opts.nodeWidth,
        height: opts.nodeHeight,
        dependencies: [...step.dependsOn],
        outputs: [...step.outputs],
      });
    });
  }
  const nodes = [...index.stepMap.keys()]
    .sort()
    .map((id) => positions.get(id))
    .filter((node): node is LayoutNode => node !== undefined);
  const edges: LayoutEdge[] = [];
  for (const edge of index.edges) {
    const source = positions.get(edge.source);
    const target = positions.get(edge.target);
    if (source === undefined || target === undefined) continue;
    edges.push({
      source: edge.source,
      target: edge.target,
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
    playbookId,
    nodes,
    edges,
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
  layout: PlaybookLayout,
  nodeId: string,
): LayoutNode | undefined {
  return layout.nodes.find((node) => node.id === nodeId);
}

export function nodesAtLevel(
  layout: PlaybookLayout,
  level: number,
): LayoutNode[] {
  return layout.nodes
    .filter((node) => node.level === level)
    .sort((left, right) => left.order - right.order);
}

export function orderedNodes(layout: PlaybookLayout): LayoutNode[] {
  return [...layout.nodes].sort((left, right) =>
    left.level === right.level
      ? left.order - right.order
      : left.level - right.level,
  );
}

export function edgeKey(edge: LayoutEdge): string {
  return `${edge.source}\u0000${edge.target}`;
}

export function layoutChecksum(layout: PlaybookLayout): string {
  let hash = 2166136261;
  const text = JSON.stringify({
    playbook: layout.playbookId,
    direction: layout.direction,
    levels: layout.levels,
    width: layout.width,
    height: layout.height,
    nodes: layout.nodes,
    edges: layout.edges,
  });
  for (let index = 0; index < text.length; index += 1) {
    hash ^= text.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return (hash >>> 0).toString(16).padStart(8, "0");
}

export function nextNodeId(
  layout: PlaybookLayout,
  current: string | null,
  delta: number,
): string | null {
  const ordered = orderedNodes(layout);
  if (ordered.length === 0) return null;
  const position =
    current === null ? -1 : ordered.findIndex((node) => node.id === current);
  const next = (position + delta + ordered.length) % ordered.length;
  return ordered[Math.max(0, Math.min(ordered.length - 1, next))].id;
}

export function edgeLabel(edge: LayoutEdge): string {
  return `${edge.source} → ${edge.target}`;
}
