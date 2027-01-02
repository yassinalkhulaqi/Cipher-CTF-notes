import assert from "node:assert/strict";
import test from "node:test";
import {
  GRAPH_FORCE_LIMIT,
  graphBounds,
  initialGraphPosition,
  layoutGraph,
  type GraphLayoutEdge,
  type GraphLayoutNode,
} from "../src/lib/graphLayout";

function makeGraph(count: number): {
  nodes: GraphLayoutNode[];
  edges: GraphLayoutEdge[];
} {
  const nodes = Array.from({ length: count }, (_, index) => ({
    id: index + 1,
  }));
  const edges: GraphLayoutEdge[] = [];
  // A folder-ish tree: node 1 is the root, others have parent edges.
  for (let id = 2; id <= count; id += 1) {
    edges.push({
      source: id,
      target: id === 2 ? 1 : Math.floor(id / 2),
      kind: "parent",
      resolved: true,
    } as GraphLayoutEdge);
  }
  // A few cross links.
  for (let id = 2; id < count; id += 3) {
    edges.push({
      source: id,
      target: Math.min(id + 1, count),
      kind: "link",
      resolved: true,
    });
  }
  // An unresolved edge must be ignored by the spring pass but not crash.
  edges.push({ source: 1, target: 9999, kind: "link", resolved: false });
  return { nodes, edges };
}

test("initial positions are finite and spread around the origin", () => {
  for (let i = 0; i < 50; i += 1) {
    const point = initialGraphPosition(i);
    assert.ok(Number.isFinite(point.x));
    assert.ok(Number.isFinite(point.y));
  }
});

test("layoutGraph returns finite, bounded positions for every node", () => {
  const { nodes, edges } = makeGraph(12);
  const positions = layoutGraph(nodes, edges);
  assert.equal(positions.size, 12);
  for (const node of nodes) {
    const point = positions.get(node.id);
    assert.ok(point, `missing position for ${node.id}`);
    assert.ok(Number.isFinite(point.x) && Number.isFinite(point.y));
    assert.ok(Math.abs(point.x) <= 50_000);
    assert.ok(Math.abs(point.y) <= 50_000);
  }
});

test("layoutGraph is deterministic for the same graph", () => {
  const { nodes, edges } = makeGraph(9);
  const first = layoutGraph(nodes, edges);
  const second = layoutGraph(nodes, edges);
  for (const node of nodes) {
    assert.deepEqual(first.get(node.id), second.get(node.id));
  }
});

test("regression: a small connected graph never explodes to exponential bounds", () => {
  const { nodes, edges } = makeGraph(9);
  const positions = layoutGraph(nodes, edges);
  const bounds = graphBounds(positions, nodes);
  // The bug produced viewBox dimensions such as 4e226.
  assert.ok(bounds.width < 5_000, `width ${bounds.width} should stay bounded`);
  assert.ok(
    bounds.height < 5_000,
    `height ${bounds.height} should stay bounded`,
  );
  assert.match(bounds.viewBox, /^-?\d+ -?\d+ \d+ \d+$/);
});

test("nodes actually spread out instead of collapsing to one point", () => {
  const { nodes, edges } = makeGraph(16);
  const positions = layoutGraph(nodes, edges);
  const bounds = graphBounds(positions, nodes, 0);
  assert.ok(bounds.width > 120, `width ${bounds.width}`);
  assert.ok(bounds.height > 120, `height ${bounds.height}`);
});

test("edges referencing missing nodes do not throw", () => {
  const nodes = [{ id: 1 }, { id: 2 }];
  const edges: GraphLayoutEdge[] = [
    { source: 1, target: 404, resolved: true },
    { source: 404, target: 2, resolved: true },
  ];
  const positions = layoutGraph(nodes, edges);
  assert.equal(positions.size, 2);
});

test("large graphs use the bounded circular fallback", () => {
  const count = GRAPH_FORCE_LIMIT + 200;
  const { nodes, edges } = makeGraph(count);
  const positions = layoutGraph(nodes, edges);
  assert.equal(positions.size, count);
  for (const node of nodes) {
    const point = positions.get(node.id)!;
    assert.ok(Number.isFinite(point.x) && Number.isFinite(point.y));
    assert.ok(Math.abs(point.x) <= count * 15 + 250);
  }
  const bounds = graphBounds(positions, nodes);
  assert.ok(Number.isFinite(bounds.width) && bounds.width < count * 40);
});

test("graphBounds fits every visible point and handles empty input", () => {
  const empty = graphBounds(new Map(), []);
  assert.equal(empty.viewBox, "-200 -150 400 300");

  const positions = new Map<number, { x: number; y: number }>([
    [1, { x: -100, y: -50 }],
    [2, { x: 200, y: 150 }],
  ]);
  const bounds = graphBounds(positions, [{ id: 1 }, { id: 2 }], 10);
  assert.match(bounds.viewBox, /^-?\d+ -?\d+ \d+ \d+$/);
  for (const id of [1, 2]) {
    const point = positions.get(id)!;
    assert.ok(point.x >= bounds.minX && point.x <= bounds.minX + bounds.width);
    assert.ok(point.y >= bounds.minY && point.y <= bounds.minY + bounds.height);
  }
});
