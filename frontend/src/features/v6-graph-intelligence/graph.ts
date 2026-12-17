/**
 * Pure graph algorithms for the graph intelligence feature.
 *
 * `buildIndex` validates a document once and produces immutable adjacency maps.
 * Every traversal visits identifiers in sorted order and every tie is broken
 * lexicographically, so callers get identical results for identical input.
 */

import {
  DEFAULT_LAYOUT,
  MAX_CYCLES,
  MAX_EXPANSIONS,
  NodeKind,
  compareEdges,
  compareNodes,
  duplicateNodeIds,
  edgeKey,
  emptyFilter,
  edgeMatchesFilter,
  isSelfLoop,
  makeDocument,
  nodeMatchesFilter,
  type Component,
  type Cycle,
  type GraphAnalysis,
  type GraphDocument,
  type GraphEdge,
  type GraphFilter,
  type GraphNode,
  type GraphStats,
  type LayoutDirection,
  type LayoutOptions,
  type NodeKind as NodeKindType,
  type PathResult,
  type RankingEntry,
  type Relation as RelationType,
  type ValidationIssue,
  type ValidationReport,
} from "./types";

export interface GraphIndex {
  readonly document: GraphDocument;
  readonly nodes: readonly GraphNode[];
  readonly edges: readonly GraphEdge[];
  readonly nodeMap: ReadonlyMap<string, GraphNode>;
  readonly outgoing: ReadonlyMap<string, readonly GraphEdge[]>;
  readonly incoming: ReadonlyMap<string, readonly GraphEdge[]>;
}

export interface ValidationOptions {
  readonly selfLoopPolicy?: "allow" | "warn" | "reject";
  readonly allowIsolatedNodes?: boolean;
  readonly requireConnected?: boolean;
  readonly allowEmpty?: boolean;
}

export interface NeighborReport {
  readonly nodeId: string;
  readonly outgoing: readonly string[];
  readonly incoming: readonly string[];
  readonly selfLoops: number;
  readonly total: number;
}

export interface Condensation {
  readonly components: readonly (readonly string[])[];
  readonly indexOf: ReadonlyMap<string, number>;
  readonly edges: readonly (readonly [number, number])[];
  readonly levels: readonly number[];
  readonly levelCount: number;
  readonly acyclic: boolean;
}

export interface DegreeEntry {
  readonly nodeId: string;
  readonly inDegree: number;
  readonly outDegree: number;
  readonly degree: number;
}

function compareEdgeOut(left: GraphEdge, right: GraphEdge): number {
  if (left.target !== right.target) return left.target < right.target ? -1 : 1;
  if (left.relation !== right.relation)
    return left.relation < right.relation ? -1 : 1;
  return left.weight - right.weight;
}

function compareEdgeIn(left: GraphEdge, right: GraphEdge): number {
  if (left.source !== right.source) return left.source < right.source ? -1 : 1;
  if (left.relation !== right.relation)
    return left.relation < right.relation ? -1 : 1;
  return left.weight - right.weight;
}

function compareTuples(
  left: readonly string[],
  right: readonly string[],
): number {
  const length = Math.min(left.length, right.length);
  for (let index = 0; index < length; index += 1) {
    if (left[index] < right[index]) return -1;
    if (left[index] > right[index]) return 1;
  }
  return left.length - right.length;
}

export function buildIndex(document: GraphDocument): GraphIndex {
  const normalized = makeDocument(document);
  const report = validateGraph(normalized, { selfLoopPolicy: "allow" });
  if (!report.ok) {
    throw new Error(
      `Invalid graph: ${report.issues[0]?.message ?? "unknown problem"}`,
    );
  }
  const nodes = [...normalized.nodes].sort(compareNodes);
  const edges = [...normalized.edges].sort(compareEdges);
  const nodeMap = new Map<string, GraphNode>();
  for (const node of nodes)
    if (!nodeMap.has(node.id)) nodeMap.set(node.id, node);
  const outgoing = new Map<string, GraphEdge[]>();
  const incoming = new Map<string, GraphEdge[]>();
  for (const id of [...nodeMap.keys()].sort()) {
    outgoing.set(id, []);
    incoming.set(id, []);
  }
  for (const edge of edges) {
    outgoing.get(edge.source)?.push(edge);
    incoming.get(edge.target)?.push(edge);
  }
  for (const items of outgoing.values()) items.sort(compareEdgeOut);
  for (const items of incoming.values()) items.sort(compareEdgeIn);
  return { document: normalized, nodes, edges, nodeMap, outgoing, incoming };
}

export function nodeIds(index: GraphIndex): string[] {
  return [...index.nodeMap.keys()].sort();
}

export function hasNode(index: GraphIndex, nodeId: string): boolean {
  return index.nodeMap.has(nodeId);
}

export function requireNode(index: GraphIndex, nodeId: string): GraphNode {
  const node = index.nodeMap.get(nodeId);
  if (!node) throw new Error(`Unknown node: ${nodeId}`);
  return node;
}

export function neighborsOf(
  index: GraphIndex,
  nodeId: string,
  direction: "out" | "in" | "both" = "out",
): NeighborReport {
  requireNode(index, nodeId);
  const outgoing = new Set<string>();
  const incoming = new Set<string>();
  let selfLoops = 0;
  if (direction === "out" || direction === "both") {
    for (const edge of index.outgoing.get(nodeId) ?? []) {
      outgoing.add(edge.target);
      if (isSelfLoop(edge)) selfLoops += 1;
    }
  }
  if (direction === "in" || direction === "both") {
    for (const edge of index.incoming.get(nodeId) ?? []) {
      incoming.add(edge.source);
      if (direction === "in" && isSelfLoop(edge)) selfLoops += 1;
    }
  }
  const out = [...outgoing].sort();
  const inc = [...incoming].sort();
  return {
    nodeId,
    outgoing: out,
    incoming: inc,
    selfLoops,
    total: new Set([...out, ...inc]).size,
  };
}

export function degreeOf(index: GraphIndex, nodeId: string): DegreeEntry {
  requireNode(index, nodeId);
  const inDegree = index.incoming.get(nodeId)?.length ?? 0;
  const outDegree = index.outgoing.get(nodeId)?.length ?? 0;
  return { nodeId, inDegree, outDegree, degree: inDegree + outDegree };
}

export function degreeTable(index: GraphIndex): DegreeEntry[] {
  return nodeIds(index).map((nodeId) => degreeOf(index, nodeId));
}

export function edgesBetween(
  index: GraphIndex,
  source: string,
  target: string,
): GraphEdge[] {
  return (index.outgoing.get(source) ?? [])
    .filter((edge) => edge.target === target)
    .sort((left, right) =>
      left.weight === right.weight
        ? left.relation.localeCompare(right.relation)
        : left.weight - right.weight,
    );
}

export function pathWeight(index: GraphIndex, path: readonly string[]): number {
  let total = 0;
  for (let position = 0; position < path.length - 1; position += 1) {
    const candidates = edgesBetween(index, path[position], path[position + 1]);
    if (candidates.length === 0) {
      throw new Error(
        `No edge between ${path[position]} and ${path[position + 1]}`,
      );
    }
    total += candidates[0].weight;
  }
  return total;
}

export function shortestPath(
  index: GraphIndex,
  source: string,
  target: string,
): PathResult {
  if (!index.nodeMap.has(source) || !index.nodeMap.has(target)) {
    return {
      source,
      target,
      found: false,
      path: [],
      hops: 0,
      totalWeight: 0,
      visited: 0,
    };
  }
  if (source === target) {
    return {
      source,
      target,
      found: true,
      path: [source],
      hops: 0,
      totalWeight: 0,
      visited: 1,
    };
  }
  const paths = new Map<string, readonly string[]>([[source, [source]]]);
  let frontier: string[] = [source];
  while (frontier.length > 0) {
    const candidates = new Map<string, readonly string[]>();
    for (const nodeId of frontier) {
      const prefix = paths.get(nodeId) ?? [];
      for (const edge of index.outgoing.get(nodeId) ?? []) {
        if (paths.has(edge.target)) continue;
        const candidate = [...prefix, edge.target];
        const current = candidates.get(edge.target);
        if (!current || compareTuples(candidate, current) < 0) {
          candidates.set(edge.target, candidate);
        }
      }
    }
    for (const key of [...candidates.keys()].sort()) {
      paths.set(key, candidates.get(key) ?? []);
    }
    if (candidates.has(target)) break;
    frontier = [...candidates.keys()].sort();
  }
  const path = paths.get(target);
  if (!path) {
    return {
      source,
      target,
      found: false,
      path: [],
      hops: 0,
      totalWeight: 0,
      visited: paths.size,
    };
  }
  return {
    source,
    target,
    found: true,
    path,
    hops: path.length - 1,
    totalWeight: pathWeight(index, path),
    visited: paths.size,
  };
}

export function reachable(
  index: GraphIndex,
  source: string,
  maxHops?: number,
): string[] {
  requireNode(index, source);
  if (maxHops !== undefined && maxHops < 0)
    throw new Error("maxHops must be non-negative");
  const seen = new Set<string>([source]);
  let frontier = [source];
  let hops = 0;
  while (frontier.length > 0 && (maxHops === undefined || hops < maxHops)) {
    const discovered: string[] = [];
    for (const nodeId of frontier) {
      for (const edge of index.outgoing.get(nodeId) ?? []) {
        if (!seen.has(edge.target)) {
          seen.add(edge.target);
          discovered.push(edge.target);
        }
      }
    }
    frontier = [...new Set(discovered)].sort();
    hops += 1;
  }
  return [...seen].filter((entry) => entry !== source).sort();
}

export function weakComponents(index: GraphIndex): Component[] {
  const adjacency = new Map<string, Set<string>>();
  for (const id of index.nodeMap.keys()) adjacency.set(id, new Set());
  for (const edge of index.edges) {
    adjacency.get(edge.source)?.add(edge.target);
    adjacency.get(edge.target)?.add(edge.source);
  }
  const seen = new Set<string>();
  const members: string[][] = [];
  for (const root of [...adjacency.keys()].sort()) {
    if (seen.has(root)) continue;
    const stack = [root];
    seen.add(root);
    const group: string[] = [];
    while (stack.length > 0) {
      const current = stack.pop() as string;
      group.push(current);
      const targets = [...(adjacency.get(current) ?? [])].sort().reverse();
      for (const neighbor of targets) {
        if (!seen.has(neighbor)) {
          seen.add(neighbor);
          stack.push(neighbor);
        }
      }
    }
    members.push(group.sort());
  }
  const groupOf = new Map<string, number>();
  members.forEach((group, position) =>
    group.forEach((id) => groupOf.set(id, position)),
  );
  const counts = new Array<number>(members.length).fill(0);
  for (const edge of index.edges) {
    const position = groupOf.get(edge.source);
    if (position !== undefined && position === groupOf.get(edge.target))
      counts[position] += 1;
  }
  return members.map((group, position) => ({
    index: position,
    nodeIds: group,
    edgeCount: counts[position],
  }));
}

export function strongComponents(index: GraphIndex): string[][] {
  const indices = new Map<string, number>();
  const low = new Map<string, number>();
  const onStack = new Set<string>();
  const stack: string[] = [];
  const components: string[][] = [];
  let counter = 0;
  for (const root of nodeIds(index)) {
    if (indices.has(root)) continue;
    indices.set(root, counter);
    low.set(root, counter);
    counter += 1;
    stack.push(root);
    onStack.add(root);
    const work: Array<{
      node: string;
      edges: readonly GraphEdge[];
      position: number;
    }> = [{ node: root, edges: index.outgoing.get(root) ?? [], position: 0 }];
    while (work.length > 0) {
      const frame = work[work.length - 1];
      if (frame.position < frame.edges.length) {
        const edge = frame.edges[frame.position];
        frame.position += 1;
        if (!indices.has(edge.target)) {
          indices.set(edge.target, counter);
          low.set(edge.target, counter);
          counter += 1;
          stack.push(edge.target);
          onStack.add(edge.target);
          work.push({
            node: edge.target,
            edges: index.outgoing.get(edge.target) ?? [],
            position: 0,
          });
          continue;
        }
        if (onStack.has(edge.target)) {
          low.set(
            frame.node,
            Math.min(low.get(frame.node) ?? 0, indices.get(edge.target) ?? 0),
          );
        }
        continue;
      }
      work.pop();
      if (work.length > 0) {
        const parent = work[work.length - 1].node;
        low.set(
          parent,
          Math.min(low.get(parent) ?? 0, low.get(frame.node) ?? 0),
        );
      }
      if (low.get(frame.node) === indices.get(frame.node)) {
        const group: string[] = [];
        for (;;) {
          const member = stack.pop() as string;
          onStack.delete(member);
          group.push(member);
          if (member === frame.node) break;
        }
        components.push(group.sort());
      }
    }
  }
  return components.sort((left, right) => left[0].localeCompare(right[0]));
}

export function isDag(index: GraphIndex): boolean {
  if (index.edges.some((edge) => isSelfLoop(edge))) return false;
  return strongComponents(index).every((component) => component.length === 1);
}

export function topologicalOrder(index: GraphIndex): string[] {
  const indegree = new Map<string, number>();
  for (const id of index.nodeMap.keys())
    indegree.set(id, index.incoming.get(id)?.length ?? 0);
  const ready = [...indegree.entries()]
    .filter(([, count]) => count === 0)
    .map(([id]) => id)
    .sort();
  const ordered: string[] = [];
  while (ready.length > 0) {
    const current = ready.shift() as string;
    ordered.push(current);
    for (const edge of index.outgoing.get(current) ?? []) {
      const remaining = (indegree.get(edge.target) ?? 1) - 1;
      indegree.set(edge.target, remaining);
      if (remaining === 0) {
        ready.push(edge.target);
        ready.sort();
      }
    }
  }
  if (ordered.length !== index.nodeMap.size) {
    throw new Error("Graph contains cycles; topological order is undefined");
  }
  return ordered;
}

export function condensation(index: GraphIndex): Condensation {
  const components = strongComponents(index);
  const indexOf = new Map<string, number>();
  components.forEach((component, position) =>
    component.forEach((id) => indexOf.set(id, position)),
  );
  const edgeSet = new Set<string>();
  const edges: Array<readonly [number, number]> = [];
  for (const edge of index.edges) {
    const left = indexOf.get(edge.source) ?? 0;
    const right = indexOf.get(edge.target) ?? 0;
    if (left === right) continue;
    const key = `${left}:${right}`;
    if (!edgeSet.has(key)) {
      edgeSet.add(key);
      edges.push([left, right]);
    }
  }
  edges.sort((left, right) => left[0] - right[0] || left[1] - right[1]);
  const adjacency = new Map<number, number[]>();
  const indegree = new Map<number, number>();
  components.forEach((_, position) => {
    adjacency.set(position, []);
    indegree.set(position, 0);
  });
  for (const [left, right] of edges) {
    adjacency.get(left)?.push(right);
    indegree.set(right, (indegree.get(right) ?? 0) + 1);
  }
  const levels = new Map<number, number>();
  components.forEach((_, position) => levels.set(position, 0));
  const ready = [...indegree.entries()]
    .filter(([, count]) => count === 0)
    .map(([position]) => position)
    .sort((left, right) =>
      components[left][0].localeCompare(components[right][0]),
    );
  while (ready.length > 0) {
    const current = ready.shift() as number;
    const targets = [...(adjacency.get(current) ?? [])].sort((left, right) =>
      components[left][0].localeCompare(components[right][0]),
    );
    for (const target of targets) {
      levels.set(
        target,
        Math.max(levels.get(target) ?? 0, (levels.get(current) ?? 0) + 1),
      );
      const remaining = (indegree.get(target) ?? 1) - 1;
      indegree.set(target, remaining);
      if (remaining === 0) {
        ready.push(target);
        ready.sort((left, right) =>
          components[left][0].localeCompare(components[right][0]),
        );
      }
    }
  }
  const levelList = components.map((_, position) => levels.get(position) ?? 0);
  return {
    components,
    indexOf,
    edges,
    levels: levelList,
    levelCount: levelList.length === 0 ? 0 : Math.max(...levelList) + 1,
    acyclic: components.every((component) => component.length === 1),
  };
}

export function findCycles(index: GraphIndex, limit = MAX_CYCLES): Cycle[] {
  if (limit < 1) return [];
  const targets = new Map<string, readonly string[]>();
  for (const id of index.nodeMap.keys()) {
    targets.set(
      id,
      [
        ...new Set((index.outgoing.get(id) ?? []).map((edge) => edge.target)),
      ].sort(),
    );
  }
  const found: Cycle[] = [];
  const seen = new Set<string>();
  let steps = 0;
  for (const start of nodeIds(index)) {
    if (found.length >= limit || steps >= MAX_EXPANSIONS) break;
    const path: string[] = [start];
    const onPath = new Set<string>([start]);
    const stack: Array<{ node: string; position: number }> = [
      { node: start, position: 0 },
    ];
    while (stack.length > 0 && found.length < limit && steps < MAX_EXPANSIONS) {
      const frame = stack[stack.length - 1];
      const options = targets.get(frame.node) ?? [];
      if (frame.position >= options.length) {
        stack.pop();
        onPath.delete(path.pop() as string);
        continue;
      }
      const candidate = options[frame.position];
      frame.position += 1;
      steps += 1;
      if (candidate === start) {
        const key = path.join("\u0000");
        if (!seen.has(key)) {
          seen.add(key);
          found.push({ nodes: [...path], length: path.length });
        }
        continue;
      }
      if (candidate < start || onPath.has(candidate)) continue;
      path.push(candidate);
      onPath.add(candidate);
      stack.push({ node: candidate, position: 0 });
    }
  }
  return found;
}

export function pageRank(
  index: GraphIndex,
  damping = 0.85,
  iterations = 20,
): Map<string, number> {
  if (!(damping >= 0 && damping < 1))
    throw new Error("Damping must be in [0, 1)");
  if (!Number.isInteger(iterations) || iterations < 1) {
    throw new Error("Iterations must be a positive integer");
  }
  const ids = nodeIds(index);
  const count = ids.length;
  const scores = new Map<string, number>();
  if (count === 0) return scores;
  for (const id of ids) scores.set(id, 1 / count);
  const outWeight = new Map<string, number>();
  for (const id of ids) {
    outWeight.set(
      id,
      (index.outgoing.get(id) ?? []).reduce(
        (sum, edge) => sum + edge.weight,
        0,
      ),
    );
  }
  for (let iteration = 0; iteration < iterations; iteration += 1) {
    const updated = new Map<string, number>();
    for (const id of ids) updated.set(id, (1 - damping) / count);
    let dangling = 0;
    for (const id of ids) {
      if ((outWeight.get(id) ?? 0) <= 0) dangling += scores.get(id) ?? 0;
    }
    const share = (damping * dangling) / count;
    if (share > 0) {
      for (const id of ids) updated.set(id, (updated.get(id) ?? 0) + share);
    }
    for (const id of ids) {
      const total = outWeight.get(id) ?? 0;
      if (total <= 0) continue;
      const base = (damping * (scores.get(id) ?? 0)) / total;
      for (const edge of index.outgoing.get(id) ?? []) {
        updated.set(
          edge.target,
          (updated.get(edge.target) ?? 0) + base * edge.weight,
        );
      }
    }
    let totalScore = 0;
    for (const id of ids) totalScore += updated.get(id) ?? 0;
    if (totalScore <= 0) break;
    for (const id of ids) scores.set(id, (updated.get(id) ?? 0) / totalScore);
  }
  return scores;
}

export function ranking(index: GraphIndex): RankingEntry[] {
  const influence = pageRank(index);
  const rows = nodeIds(index).map((nodeId) => {
    const inDegree = index.incoming.get(nodeId)?.length ?? 0;
    const outDegree = index.outgoing.get(nodeId)?.length ?? 0;
    const weightedDegree = [
      ...(index.incoming.get(nodeId) ?? []),
      ...(index.outgoing.get(nodeId) ?? []),
    ].reduce((sum, edge) => sum + edge.weight, 0);
    const score = Math.min(1, Math.max(0, influence.get(nodeId) ?? 0));
    return { nodeId, inDegree, outDegree, weightedDegree, influence: score };
  });
  rows.sort((left, right) => {
    if (right.influence !== left.influence)
      return right.influence - left.influence;
    if (right.weightedDegree !== left.weightedDegree) {
      return right.weightedDegree - left.weightedDegree;
    }
    const leftDegree = left.inDegree + left.outDegree;
    const rightDegree = right.inDegree + right.outDegree;
    if (rightDegree !== leftDegree) return rightDegree - leftDegree;
    return left.nodeId.localeCompare(right.nodeId);
  });
  return rows.map((row, position) => ({
    nodeId: row.nodeId,
    rank: position + 1,
    degree: row.inDegree + row.outDegree,
    inDegree: row.inDegree,
    outDegree: row.outDegree,
    weightedDegree: row.weightedDegree,
    influence: row.influence,
  }));
}

export function graphStats(index: GraphIndex): GraphStats {
  const nodeCount = index.nodes.length;
  const edgeCount = index.edges.length;
  const selfLoops = index.edges.filter((edge) => isSelfLoop(edge)).length;
  const nonLoops = edgeCount - selfLoops;
  const maxPairs = nodeCount > 1 ? nodeCount * (nodeCount - 1) : 1;
  const density =
    nodeCount > 1 ? Math.min(1, Math.max(0, nonLoops / maxPairs)) : 0;
  const degrees = degreeTable(index);
  return {
    nodeCount,
    edgeCount,
    componentCount: weakComponents(index).length,
    density,
    isolatedNodes: degrees.filter((entry) => entry.degree === 0).length,
    selfLoops,
    averageDegree: nodeCount === 0 ? 0 : (2 * edgeCount) / nodeCount,
    maxDegree: degrees.reduce(
      (maximum, entry) => Math.max(maximum, entry.degree),
      0,
    ),
    totalWeight: index.edges.reduce((sum, edge) => sum + edge.weight, 0),
  };
}

export function filterGraph(
  index: GraphIndex,
  filter: GraphFilter,
): GraphDocument {
  let nodes = index.nodes.filter((node) => nodeMatchesFilter(node, filter));
  const allowed = new Set(nodes.map((node) => node.id));
  const edges = index.edges.filter(
    (edge) =>
      allowed.has(edge.source) &&
      allowed.has(edge.target) &&
      edgeMatchesFilter(edge, filter),
  );
  if (filter.relations.length > 0 || filter.minWeight > 0) {
    const incident = new Set<string>();
    for (const edge of edges) {
      incident.add(edge.source);
      incident.add(edge.target);
    }
    nodes = nodes.filter((node) => incident.has(node.id));
  }
  return makeDocument({
    id: index.document.id,
    title: index.document.title,
    nodes,
    edges,
    tags: index.document.tags,
    revision: index.document.revision,
  });
}

export function subgraph(
  index: GraphIndex,
  seeds: readonly string[],
  radius = 0,
): GraphDocument {
  if (!Number.isInteger(radius) || radius < 0)
    throw new Error("radius must be non-negative");
  const missing = seeds.filter((seed) => !index.nodeMap.has(seed)).sort();
  if (missing.length > 0)
    throw new Error(`Unknown nodes: ${missing.join(", ")}`);
  let selected = new Set(seeds);
  for (let step = 0; step < radius; step += 1) {
    const expanded = new Set(selected);
    for (const id of selected) {
      for (const edge of index.outgoing.get(id) ?? [])
        expanded.add(edge.target);
      for (const edge of index.incoming.get(id) ?? [])
        expanded.add(edge.source);
    }
    if (expanded.size === selected.size) break;
    selected = expanded;
  }
  const nodes = [...selected]
    .sort()
    .map((id) => index.nodeMap.get(id) as GraphNode);
  const edges = index.edges.filter(
    (edge) => selected.has(edge.source) && selected.has(edge.target),
  );
  return makeDocument({
    id: index.document.id,
    title: index.document.title,
    nodes,
    edges,
    tags: index.document.tags,
    revision: index.document.revision,
  });
}

export function analyzeGraph(
  index: GraphIndex,
  cycleLimit = MAX_CYCLES,
): GraphAnalysis {
  const cycles = findCycles(index, cycleLimit);
  return {
    graphId: index.document.id,
    stats: graphStats(index),
    components: weakComponents(index),
    cycles,
    ranking: ranking(index),
    hasCycles: cycles.length > 0,
  };
}

export function validateGraph(
  document: GraphDocument,
  options: ValidationOptions = {},
): ValidationReport {
  const policy = options.selfLoopPolicy ?? "warn";
  const allowIsolated = options.allowIsolatedNodes ?? true;
  const allowEmpty = options.allowEmpty ?? true;
  const issues: ValidationIssue[] = [];
  const add = (code: string, message: string, path = ""): void => {
    issues.push({ code, message, path });
  };
  if (document.nodes.length === 0) {
    if (!allowEmpty)
      add("empty_graph", "Graph must contain at least one node", "nodes");
    document.edges.forEach((edge, position) => {
      add(
        "dangling_source",
        `Edge source does not exist: ${edge.source}`,
        `edges[${position}].source`,
      );
      add(
        "dangling_target",
        `Edge target does not exist: ${edge.target}`,
        `edges[${position}].target`,
      );
    });
    return makeReport(issues);
  }
  for (const id of duplicateNodeIds(document)) {
    add("duplicate_node", `Duplicate node id: ${id}`, `nodes[${id}]`);
  }
  const known = new Set(document.nodes.map((node) => node.id));
  const incident = new Map<string, number>();
  for (const id of known) incident.set(id, 0);
  const seenEdges = new Set<string>();
  document.edges.forEach((edge, position) => {
    const path = `edges[${position}]`;
    if (!known.has(edge.source)) {
      add(
        "dangling_source",
        `Edge source does not exist: ${edge.source}`,
        `${path}.source`,
      );
    } else {
      incident.set(edge.source, (incident.get(edge.source) ?? 0) + 1);
    }
    if (!known.has(edge.target)) {
      add(
        "dangling_target",
        `Edge target does not exist: ${edge.target}`,
        `${path}.target`,
      );
    } else {
      incident.set(edge.target, (incident.get(edge.target) ?? 0) + 1);
    }
    if (isSelfLoop(edge)) {
      if (policy === "reject")
        add("self_loop", `Self loop rejected by policy: ${edge.source}`, path);
      else if (policy === "warn") {
        add("warning.self_loop", `Self loop detected on ${edge.source}`, path);
      }
    }
    const key = edgeKey(edge);
    if (seenEdges.has(key)) {
      add(
        "duplicate_edge",
        `Duplicate edge ${edge.source}->${edge.target} (${edge.relation})`,
        path,
      );
    } else {
      seenEdges.add(key);
    }
  });
  for (const id of [...incident.keys()].sort()) {
    if ((incident.get(id) ?? 0) === 0) {
      if (allowIsolated)
        add("warning.isolated_node", `Isolated node: ${id}`, `nodes[${id}]`);
      else
        add(
          "invalid_value",
          `Isolated node not allowed: ${id}`,
          `nodes[${id}]`,
        );
    }
  }
  if (options.requireConnected && known.size > 1) {
    const parent = new Map<string, string>();
    for (const id of known) parent.set(id, id);
    const find = (id: string): string => {
      let root = id;
      while (parent.get(root) !== root) root = parent.get(root) as string;
      return root;
    };
    for (const edge of document.edges) {
      if (!known.has(edge.source) || !known.has(edge.target)) continue;
      const left = find(edge.source);
      const right = find(edge.target);
      if (left !== right) {
        const [low, high] = left < right ? [left, right] : [right, left];
        parent.set(high, low);
      }
    }
    const roots = new Set([...known].map(find));
    if (roots.size > 1) {
      add(
        "disconnected_graph",
        `Graph has ${roots.size} disconnected components`,
        "edges",
      );
    }
  }
  return makeReport(issues);
}

export function makeReport(
  issues: readonly ValidationIssue[],
): ValidationReport {
  const warnings = issues.filter((entry) =>
    entry.code.startsWith("warning."),
  ).length;
  const errors = issues.length - warnings;
  return { ok: errors === 0, issues, errors, warnings };
}

export function ensureValid(
  document: GraphDocument,
  options?: ValidationOptions,
): GraphDocument {
  const report = validateGraph(document, options);
  if (!report.ok)
    throw new Error(`Invalid graph: ${report.issues[0]?.message ?? "unknown"}`);
  return document;
}

export function nodesOfKind(
  index: GraphIndex,
  kind: NodeKindType,
): GraphNode[] {
  return index.nodes.filter((node) => node.kind === kind);
}

export function edgesOfRelation(
  index: GraphIndex,
  relation: RelationType,
): GraphEdge[] {
  return index.edges.filter((edge) => edge.relation === relation);
}

export function kindCounts(index: GraphIndex): Map<NodeKindType, number> {
  const counts = new Map<NodeKindType, number>();
  for (const node of index.nodes)
    counts.set(node.kind, (counts.get(node.kind) ?? 0) + 1);
  return counts;
}

export function relationCounts(index: GraphIndex): Map<RelationType, number> {
  const counts = new Map<RelationType, number>();
  for (const edge of index.edges) {
    counts.set(edge.relation, (counts.get(edge.relation) ?? 0) + 1);
  }
  return counts;
}

export function withNode(
  document: GraphDocument,
  node: GraphNode,
): GraphDocument {
  const others = document.nodes.filter((entry) => entry.id !== node.id);
  return makeDocument({ ...document, nodes: [...others, node] });
}

export function withoutNode(
  document: GraphDocument,
  nodeId: string,
): GraphDocument {
  return makeDocument({
    ...document,
    nodes: document.nodes.filter((node) => node.id !== nodeId),
    edges: document.edges.filter(
      (edge) => edge.source !== nodeId && edge.target !== nodeId,
    ),
  });
}

export function withEdge(
  document: GraphDocument,
  edge: GraphEdge,
): GraphDocument {
  const known = new Set(document.nodes.map((node) => node.id));
  if (!known.has(edge.source) || !known.has(edge.target)) {
    throw new Error("Edge endpoints must exist");
  }
  const others = document.edges.filter(
    (entry) => edgeKey(entry) !== edgeKey(edge),
  );
  return makeDocument({ ...document, edges: [...others, edge] });
}

export function withoutEdge(
  document: GraphDocument,
  edge: GraphEdge,
): GraphDocument {
  const key = edgeKey(edge);
  return makeDocument({
    ...document,
    edges: document.edges.filter((entry) => edgeKey(entry) !== key),
  });
}

export function sortedIds(index: GraphIndex): string[] {
  return [...index.nodeMap.keys()].sort();
}

export function defaultFilter(): GraphFilter {
  return emptyFilter();
}

export function defaultLayoutOptions(): LayoutOptions {
  return { ...DEFAULT_LAYOUT };
}

export function layoutDirectionLabel(direction: LayoutDirection): string {
  return direction === "vertical" ? "Top to bottom" : "Left to right";
}

export function relationTone(relation: RelationType): string {
  return `var(--gi-rel-${relation})`;
}

export function kindTone(kind: NodeKindType): string {
  return kind === NodeKind.OTHER ? "neutral" : `var(--gi-kind-${kind})`;
}
