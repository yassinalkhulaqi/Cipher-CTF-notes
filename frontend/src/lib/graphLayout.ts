/**
 * Deterministic, dependency-free graph layout for the vault graph modal.
 *
 * The previous layout lived inside the React component and its spring force
 * multiplied the full distance vector by an effective coefficient around 70,
 * which made every tick overshoot and positions grow exponentially (the SVG
 * viewBox reached values such as 4e226 and was rejected by the parser, leaving
 * a blank graph). This module keeps the force-directed look but bounds every
 * quantity, guarantees finite coordinates, and exposes the viewBox origin so
 * negative-coordinate nodes are no longer clipped.
 */

export interface GraphPoint {
  x: number;
  y: number;
}

export interface GraphLayoutNode {
  id: number;
}

export interface GraphLayoutEdge {
  source: number;
  target: number;
  /** Unresolved wikilinks are drawn as references but not used as springs. */
  resolved?: boolean;
}

export interface GraphBounds {
  minX: number;
  minY: number;
  width: number;
  height: number;
  /** Ready-to-use SVG viewBox, always integer tokens (never scientific notation). */
  viewBox: string;
}

export const GRAPH_REST_LENGTH = 130;

/** Above this many nodes the O(n^2) force pass is replaced by a circular layout. */
export const GRAPH_FORCE_LIMIT = 320;

const ITERATIONS = 240;
const REPULSION = 15000;
const SPRING = 0.025;
const CENTER = 0.012;
const DAMPING = 0.82;
const MAX_VELOCITY = 24;
const COORD_LIMIT = 50_000;
const MIN_DISTANCE = 28;
const BOUNDS_PADDING = 64;

interface MutablePoint extends GraphPoint {
  vx: number;
  vy: number;
}

/** Golden-angle spiral seed so the first frame is already spread out. */
export function initialGraphPosition(index: number): GraphPoint {
  const angle = index * 2.399963 + 0.7;
  const radius = 40 + ((index * 97) % 140);
  return { x: Math.cos(angle) * radius, y: Math.sin(angle) * radius };
}

/** O(n) deterministic fallback for large vaults. */
export function circularGraphPosition(
  index: number,
  total: number,
): GraphPoint {
  const radius = Math.max(190, total * 15);
  const angle = (index / Math.max(total, 1)) * Math.PI * 2 - Math.PI / 2;
  return { x: Math.cos(angle) * radius, y: Math.sin(angle) * radius };
}

function finitePoint(point: MutablePoint | undefined): point is MutablePoint {
  return (
    !!point &&
    Number.isFinite(point.x) &&
    Number.isFinite(point.y) &&
    Number.isFinite(point.vx) &&
    Number.isFinite(point.vy)
  );
}

function forceStep(
  positions: Map<number, MutablePoint>,
  nodes: readonly GraphLayoutNode[],
  edges: readonly GraphLayoutEdge[],
  alpha: number,
): void {
  // Pairwise repulsion.
  for (let i = 0; i < nodes.length; i += 1) {
    for (let j = i + 1; j < nodes.length; j += 1) {
      const a = positions.get(nodes[i].id);
      const b = positions.get(nodes[j].id);
      if (!finitePoint(a) || !finitePoint(b)) continue;
      let dx = a.x - b.x;
      let dy = a.y - b.y;
      let distance = Math.hypot(dx, dy);
      if (!Number.isFinite(distance) || distance < 0.001) {
        // Coincident seeds: nudge deterministically instead of dividing by ~0.
        dx = ((i * 37 + j * 17) % 11) - 5 || 1;
        dy = ((i * 13 + j * 29) % 11) - 5 || 1;
        distance = 1;
      }
      const safeDistance = Math.max(distance, MIN_DISTANCE);
      const force = (REPULSION * alpha) / (safeDistance * safeDistance);
      const ux = dx / distance;
      const uy = dy / distance;
      a.vx += ux * force;
      a.vy += uy * force;
      b.vx -= ux * force;
      b.vy -= uy * force;
    }
  }

  // Edge springs pull connected nodes toward the rest length.
  for (const edge of edges) {
    if (edge.resolved === false) continue;
    const a = positions.get(edge.source);
    const b = positions.get(edge.target);
    if (!finitePoint(a) || !finitePoint(b)) continue;
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const distance = Math.max(Math.hypot(dx, dy), 0.001);
    const pull = (distance - GRAPH_REST_LENGTH) * SPRING * alpha;
    const ux = dx / distance;
    const uy = dy / distance;
    a.vx += ux * pull;
    a.vy += uy * pull;
    b.vx -= ux * pull;
    b.vy -= uy * pull;
  }

  // Gentle gravity toward the centroid keeps the component centered.
  let centroidX = 0;
  let centroidY = 0;
  for (const node of nodes) {
    const point = positions.get(node.id);
    if (point) {
      centroidX += point.x;
      centroidY += point.y;
    }
  }
  centroidX /= Math.max(nodes.length, 1);
  centroidY /= Math.max(nodes.length, 1);

  for (const node of nodes) {
    const point = positions.get(node.id);
    if (!finitePoint(point)) continue;
    point.vx += (centroidX - point.x) * CENTER * alpha;
    point.vy += (centroidY - point.y) * CENTER * alpha;
  }

  // Integrate with damping, velocity clamping and a hard coordinate guard.
  for (const node of nodes) {
    const point = positions.get(node.id);
    if (!finitePoint(point)) continue;
    point.vx *= DAMPING;
    point.vy *= DAMPING;
    const speed = Math.hypot(point.vx, point.vy);
    if (speed > MAX_VELOCITY) {
      point.vx = (point.vx / speed) * MAX_VELOCITY;
      point.vy = (point.vy / speed) * MAX_VELOCITY;
    }
    point.x += point.vx;
    point.y += point.vy;
    if (!Number.isFinite(point.x) || !Number.isFinite(point.y)) {
      const seed = initialGraphPosition(node.id);
      point.x = seed.x;
      point.y = seed.y;
      point.vx = 0;
      point.vy = 0;
    }
    point.x = Math.max(-COORD_LIMIT, Math.min(COORD_LIMIT, point.x));
    point.y = Math.max(-COORD_LIMIT, Math.min(COORD_LIMIT, point.y));
  }
}

/**
 * Compute settled positions for every node. The result is deterministic for a
 * given graph and always contains finite coordinates.
 */
export function layoutGraph<N extends GraphLayoutNode>(
  nodes: readonly N[],
  edges: readonly GraphLayoutEdge[],
): Map<number, GraphPoint> {
  const positions = new Map<number, MutablePoint>();
  const useCircle = nodes.length > GRAPH_FORCE_LIMIT;
  nodes.forEach((node, index) => {
    const seed = useCircle
      ? circularGraphPosition(index, nodes.length)
      : initialGraphPosition(index);
    positions.set(node.id, { x: seed.x, y: seed.y, vx: 0, vy: 0 });
  });

  if (!useCircle && nodes.length > 1) {
    for (let iteration = 0; iteration < ITERATIONS; iteration += 1) {
      // Linear cooling from 1 -> ~0 across the run.
      const alpha = 1 - iteration / ITERATIONS;
      forceStep(positions, nodes, edges, alpha);
    }
  }

  const result = new Map<number, GraphPoint>();
  positions.forEach((point, id) => {
    result.set(id, { x: point.x, y: point.y });
  });
  return result;
}

/** Fit a finite, integer-valued viewBox around the visible nodes. */
export function graphBounds(
  positions: ReadonlyMap<number, GraphPoint>,
  visibleNodes: readonly GraphLayoutNode[],
  padding: number = BOUNDS_PADDING,
): GraphBounds {
  let minX = Number.POSITIVE_INFINITY;
  let minY = Number.POSITIVE_INFINITY;
  let maxX = Number.NEGATIVE_INFINITY;
  let maxY = Number.NEGATIVE_INFINITY;
  let found = false;

  for (const node of visibleNodes) {
    const point = positions.get(node.id);
    if (!point || !Number.isFinite(point.x) || !Number.isFinite(point.y))
      continue;
    found = true;
    minX = Math.min(minX, point.x);
    minY = Math.min(minY, point.y);
    maxX = Math.max(maxX, point.x);
    maxY = Math.max(maxY, point.y);
  }

  if (!found) {
    return {
      minX: -200,
      minY: -150,
      width: 400,
      height: 300,
      viewBox: "-200 -150 400 300",
    };
  }

  const x0 = Math.floor(minX - padding);
  const y0 = Math.floor(minY - padding);
  const x1 = Math.ceil(maxX + padding);
  const y1 = Math.ceil(maxY + padding);
  const width = Math.max(x1 - x0, 10);
  const height = Math.max(y1 - y0, 10);
  return {
    minX: x0,
    minY: y0,
    width,
    height,
    viewBox: `${x0} ${y0} ${width} ${height}`,
  };
}
