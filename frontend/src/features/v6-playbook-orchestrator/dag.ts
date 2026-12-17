/**
 * Deterministic DAG analysis for playbook steps.
 *
 * The graph is derived from step declarations only: an edge points from a
 * dependency to the step that declares it. Ready nodes are always processed in
 * lexicographic identifier order, levels are longest-path depths, and cycles
 * are normalized to start at their smallest identifier. Two runs over the same
 * steps therefore produce the same order, levels and cycle list.
 */

import {
  InputSource,
  StepSpec,
  ValidationIssue,
  validationIssue,
} from "./types";

export const MAX_CYCLES = 100;

export const DAG_CODES = {
  duplicateStep: "duplicate_step",
  unknownDependency: "unknown_dependency",
  selfDependency: "self_dependency",
  cyclic: "cyclic_dependency",
  unknownOutputStep: "unknown_output_step",
  unknownOutput: "unknown_output",
  outputNotDependency: "output_not_dependency",
} as const;

export class DagError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "DagError";
  }
}

export interface DagEdge {
  readonly source: string;
  readonly target: string;
}

export interface DagIndex {
  readonly steps: readonly StepSpec[];
  readonly stepMap: ReadonlyMap<string, StepSpec>;
  readonly dependencies: ReadonlyMap<string, readonly string[]>;
  readonly dependents: ReadonlyMap<string, readonly string[]>;
  readonly edges: readonly DagEdge[];
  readonly order: readonly string[];
  readonly levels: readonly (readonly string[])[];
  readonly cycles: readonly (readonly string[])[];
  readonly unknownDependencies: readonly (readonly [string, string])[];
  readonly selfDependencies: readonly string[];
  readonly duplicateIds: readonly string[];
}

interface Adjacency {
  readonly dependencies: Map<string, string[]>;
  readonly dependents: Map<string, string[]>;
}

function adjacencyOf(steps: readonly StepSpec[]): Adjacency {
  const dependencies = new Map<string, string[]>();
  const dependents = new Map<string, string[]>();
  for (const step of steps) {
    dependencies.set(step.id, [...new Set(step.dependsOn)]);
    if (!dependents.has(step.id)) dependents.set(step.id, []);
  }
  for (const step of steps) {
    for (const dependency of dependencies.get(step.id) ?? []) {
      const group = dependents.get(dependency) ?? [];
      group.push(step.id);
      dependents.set(dependency, group);
    }
  }
  for (const [key, group] of dependents)
    dependents.set(key, [...new Set(group)].sort());
  return { dependencies, dependents };
}

function kahn(adjacency: Adjacency): string[] {
  const indegree = new Map<string, number>();
  for (const [id, deps] of adjacency.dependencies) {
    indegree.set(
      id,
      deps.filter((dep) => adjacency.dependencies.has(dep)).length,
    );
  }
  const ready = [...indegree.entries()]
    .filter(([, degree]) => degree === 0)
    .map(([id]) => id)
    .sort();
  const order: string[] = [];
  while (ready.length > 0) {
    const current = ready.shift() as string;
    order.push(current);
    for (const dependent of adjacency.dependents.get(current) ?? []) {
      const degree = (indegree.get(dependent) ?? 0) - 1;
      indegree.set(dependent, degree);
      if (degree === 0) {
        const position = ready.findIndex((entry) => entry > dependent);
        if (position < 0) ready.push(dependent);
        else ready.splice(position, 0, dependent);
      }
    }
  }
  if (order.length !== adjacency.dependencies.size) {
    throw new DagError("Graph contains a cycle");
  }
  return order;
}

function normalizeCycle(cycle: readonly string[]): string[] {
  if (cycle.length === 0) return [];
  let pivot = 0;
  for (let index = 1; index < cycle.length; index += 1) {
    if (cycle[index] < cycle[pivot]) pivot = index;
  }
  return [...cycle.slice(pivot), ...cycle.slice(0, pivot)];
}

function cyclesOf(adjacency: Adjacency, limit = MAX_CYCLES): string[][] {
  const color = new Map<string, number>();
  for (const id of adjacency.dependencies.keys()) color.set(id, 0);
  const found = new Map<string, string[]>();
  const stack: string[] = [];
  const positions = new Map<string, number>();

  const visit = (node: string): void => {
    if (found.size >= limit) return;
    color.set(node, 1);
    positions.set(node, stack.length);
    stack.push(node);
    for (const dependent of adjacency.dependents.get(node) ?? []) {
      if (!color.has(dependent)) continue;
      if (color.get(dependent) === 1) {
        const cycle = normalizeCycle(
          stack.slice(positions.get(dependent) ?? 0),
        );
        found.set(cycle.join("\u0000"), cycle);
        if (found.size >= limit) break;
      } else if (color.get(dependent) === 0) {
        visit(dependent);
      }
    }
    stack.pop();
    positions.delete(node);
    color.set(node, 2);
  };

  for (const id of [...adjacency.dependencies.keys()].sort()) {
    if (color.get(id) === 0) visit(id);
  }
  return [...found.values()].sort((left, right) =>
    left.join("\u0000").localeCompare(right.join("\u0000")),
  );
}

function levelsOf(adjacency: Adjacency, order: readonly string[]): string[][] {
  const depth = new Map<string, number>();
  for (const id of order) {
    const deps = (adjacency.dependencies.get(id) ?? []).filter((dep) =>
      depth.has(dep),
    );
    depth.set(
      id,
      deps.length === 0
        ? 0
        : 1 + Math.max(...deps.map((dep) => depth.get(dep) ?? 0)),
    );
  }
  if (depth.size === 0) return [];
  const grouped: string[][] = Array.from(
    { length: Math.max(...depth.values()) + 1 },
    () => [],
  );
  for (const id of [...depth.keys()].sort())
    grouped[depth.get(id) ?? 0].push(id);
  return grouped;
}

export function buildDag(steps: readonly StepSpec[]): DagIndex {
  const seen = new Set<string>();
  const duplicateIds: string[] = [];
  const unique: StepSpec[] = [];
  for (const step of steps) {
    if (seen.has(step.id)) {
      duplicateIds.push(step.id);
      continue;
    }
    seen.add(step.id);
    unique.push(step);
  }
  const adjacency = adjacencyOf(unique);
  const unknownDependencies: [string, string][] = [];
  const selfDependencies: string[] = [];
  for (const id of [...adjacency.dependencies.keys()].sort()) {
    for (const dependency of [
      ...(adjacency.dependencies.get(id) ?? []),
    ].sort()) {
      if (dependency === id) selfDependencies.push(id);
      else if (!adjacency.dependencies.has(dependency)) {
        unknownDependencies.push([id, dependency]);
      }
    }
  }
  const cycles = cyclesOf(adjacency);
  const order =
    cycles.length === 0 &&
    unknownDependencies.length === 0 &&
    duplicateIds.length === 0
      ? kahn(adjacency)
      : [];
  const levels = order.length > 0 ? levelsOf(adjacency, order) : [];
  const edges: DagEdge[] = [];
  for (const id of [...adjacency.dependencies.keys()].sort()) {
    for (const dependency of [
      ...(adjacency.dependencies.get(id) ?? []),
    ].sort()) {
      edges.push({ source: dependency, target: id });
    }
  }
  return {
    steps: unique,
    stepMap: new Map(unique.map((step) => [step.id, step])),
    dependencies: adjacency.dependencies,
    dependents: adjacency.dependents,
    edges,
    order,
    levels,
    cycles,
    unknownDependencies,
    selfDependencies,
    duplicateIds,
  };
}

export function isAcyclic(index: DagIndex): boolean {
  return (
    index.cycles.length === 0 &&
    index.unknownDependencies.length === 0 &&
    index.duplicateIds.length === 0 &&
    index.order.length === index.steps.length
  );
}

export function topologicalOrder(steps: readonly StepSpec[]): string[] {
  const index = buildDag(steps);
  if (!isAcyclic(index)) {
    throw new DagError(
      index.cycles.length > 0
        ? "Graph contains a cycle"
        : "Graph has unknown or duplicate step references",
    );
  }
  return [...index.order];
}

export function parallelLevels(steps: readonly StepSpec[]): string[][] {
  return buildDag(steps).levels.map((level) => [...level]);
}

export function levelOf(index: DagIndex, stepId: string): number {
  return index.levels.findIndex((level) => level.includes(stepId));
}

export function reachable(
  index: DagIndex,
  stepId: string,
  direction: "upstream" | "downstream",
): string[] {
  const relation =
    direction === "upstream" ? index.dependencies : index.dependents;
  const seen = new Set<string>();
  const stack = [...(relation.get(stepId) ?? [])];
  while (stack.length > 0) {
    const current = stack.pop() as string;
    if (seen.has(current) || current === stepId) continue;
    seen.add(current);
    stack.push(...(relation.get(current) ?? []));
  }
  return [...seen].sort();
}

export function ancestorsOf(index: DagIndex, stepId: string): string[] {
  return reachable(index, stepId, "upstream");
}

export function descendantsOf(index: DagIndex, stepId: string): string[] {
  return reachable(index, stepId, "downstream");
}

export function blockedBy(index: DagIndex, failedId: string): string[] {
  return descendantsOf(index, failedId);
}

export function rootsOf(index: DagIndex): string[] {
  return [...index.dependencies.keys()]
    .filter((id) => (index.dependencies.get(id) ?? []).length === 0)
    .sort();
}

export function leavesOf(index: DagIndex): string[] {
  return [...index.dependencies.keys()]
    .filter((id) => (index.dependents.get(id) ?? []).length === 0)
    .sort();
}

export function longestChain(index: DagIndex): string[] {
  if (index.order.length === 0) return [];
  const best = new Map<string, string[]>();
  const key = (chain: readonly string[]): string =>
    `${String(chain.length).padStart(6, "0")}:${[...chain].reverse().join("\u0000")}`;
  for (const id of index.order) {
    const candidates = (index.dependencies.get(id) ?? [])
      .filter((dependency) => best.has(dependency))
      .map((dependency) => [...(best.get(dependency) ?? []), id]);
    const winner =
      candidates.length === 0
        ? [id]
        : candidates.sort((left, right) =>
            key(right).localeCompare(key(left)),
          )[0];
    best.set(id, winner);
  }
  return [...best.values()].sort((left, right) =>
    key(right).localeCompare(key(left)),
  )[0];
}

export function validateDag(steps: readonly StepSpec[]): ValidationIssue[] {
  const index = buildDag(steps);
  const issues: ValidationIssue[] = [];
  for (const id of index.duplicateIds) {
    issues.push(
      validationIssue(
        DAG_CODES.duplicateStep,
        `Duplicate step id: ${id}`,
        `steps.${id}.id`,
      ),
    );
  }
  for (const [stepId, dependency] of index.unknownDependencies) {
    issues.push(
      validationIssue(
        DAG_CODES.unknownDependency,
        `Step ${stepId} depends on unknown step ${dependency}`,
        `steps.${stepId}.depends_on`,
      ),
    );
  }
  for (const id of index.selfDependencies) {
    issues.push(
      validationIssue(
        DAG_CODES.selfDependency,
        `Step ${id} depends on itself`,
        `steps.${id}.depends_on`,
      ),
    );
  }
  for (const cycle of index.cycles) {
    issues.push(
      validationIssue(
        DAG_CODES.cyclic,
        `Dependency cycle: ${[...cycle, cycle[0]].join(" -> ")}`,
        `steps.${cycle[0]}.depends_on`,
      ),
    );
  }
  return issues;
}

export function validateBindings(
  steps: readonly StepSpec[],
): ValidationIssue[] {
  const index = buildDag(steps);
  const issues: ValidationIssue[] = [];
  for (const step of index.steps) {
    for (const input of step.inputs) {
      if (input.source !== InputSource.OUTPUT) continue;
      const path = `steps.${step.id}.inputs.${input.name}`;
      const match =
        /^([A-Za-z0-9][A-Za-z0-9._-]*)[.:]([A-Za-z_][A-Za-z0-9_-]*)$/.exec(
          input.ref,
        );
      if (match === null) {
        issues.push(
          validationIssue(
            "invalid_reference",
            "Output input requires a step.output reference",
            path,
          ),
        );
        continue;
      }
      const [, sourceId, output] = match;
      const source = index.stepMap.get(sourceId);
      if (source === undefined) {
        issues.push(
          validationIssue(
            DAG_CODES.unknownOutputStep,
            `Input references unknown step: ${sourceId}`,
            path,
          ),
        );
        continue;
      }
      if (!source.outputs.includes(output)) {
        issues.push(
          validationIssue(
            DAG_CODES.unknownOutput,
            `Step ${sourceId} does not declare output ${output}`,
            path,
          ),
        );
      }
      if (!step.dependsOn.includes(sourceId)) {
        issues.push(
          validationIssue(
            DAG_CODES.outputNotDependency,
            `Step ${step.id} consumes ${input.ref} but does not depend on ${sourceId}`,
            path,
          ),
        );
      }
    }
  }
  return issues;
}

export function validatePlaybookGraph(
  steps: readonly StepSpec[],
): ValidationIssue[] {
  return [...validateDag(steps), ...validateBindings(steps)];
}

export function dagChecksum(index: DagIndex): string {
  let hash = 2166136261;
  const text = JSON.stringify({
    order: index.order,
    levels: index.levels,
    edges: index.edges.map((edge) => [edge.source, edge.target]),
    cycles: index.cycles,
  });
  for (let position = 0; position < text.length; position += 1) {
    hash ^= text.charCodeAt(position);
    hash = Math.imul(hash, 16777619);
  }
  return (hash >>> 0).toString(16).padStart(8, "0");
}

export function dagSummary(index: DagIndex): {
  steps: number;
  edges: number;
  depth: number;
  width: number;
  roots: string[];
  leaves: string[];
  cyclic: boolean;
} {
  return {
    steps: index.steps.length,
    edges: index.edges.length,
    depth: index.levels.length,
    width: Math.max(0, ...index.levels.map((level) => level.length)),
    roots: rootsOf(index),
    leaves: leavesOf(index),
    cyclic: !isAcyclic(index),
  };
}
