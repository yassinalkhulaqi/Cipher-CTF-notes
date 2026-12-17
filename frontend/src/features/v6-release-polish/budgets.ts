import {
  BudgetOutcome,
  RegressionVerdict,
  outcomeRank,
  ratio,
  requireInt,
  requireKey,
  requireText,
  type ValidationIssue,
  validationIssue,
  MAX_MESSAGE_LENGTH,
} from "./types";

export interface PerformanceBudget {
  name: string;
  operation: string;
  maxTicks: number;
  maxAllocations: number;
  description: string;
  warnRatio: number;
}

export interface Measurement {
  budget: string;
  ticks: number;
  allocations: number;
  sequence: number;
  label: string;
}

export interface BudgetEvaluation {
  budget: PerformanceBudget;
  measurement: Measurement;
  outcome: BudgetOutcome;
  tickRatio: number;
  allocationRatio: number;
}

export interface BudgetBaseline {
  entries: Record<string, readonly [number, number]>;
  label: string;
}

export interface BudgetComparison {
  name: string;
  baselineTicks: number;
  currentTicks: number;
  baselineAllocations: number;
  currentAllocations: number;
  threshold: number;
}

export interface RegressionReport {
  comparisons: readonly BudgetComparison[];
  threshold: number;
}

export interface BudgetInput {
  name: string;
  operation: string;
  maxTicks: number;
  maxAllocations: number;
  description?: string;
  warnRatio?: number;
}

export interface MeasurementInput {
  budget: string;
  ticks: number;
  allocations: number;
  sequence?: number;
  label?: string;
}

function requireFinite(value: unknown, label: string, minimum = 0): number {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw new Error(`${label} must be a finite number`);
  }
  if (value < minimum) throw new Error(`${label} must be at least ${minimum}`);
  return value;
}

export function makeBudget(input: BudgetInput): PerformanceBudget {
  const warnRatio = requireFinite(input.warnRatio ?? 0.8, "warn ratio");
  if (warnRatio > 1) throw new Error("warn ratio must be between 0 and 1");
  return {
    name: requireKey(input.name, "budget name"),
    operation: requireText(input.operation, "operation", MAX_MESSAGE_LENGTH),
    maxTicks: requireInt(input.maxTicks, "max ticks", 1),
    maxAllocations: requireInt(input.maxAllocations, "max allocations", 0),
    description:
      input.description === undefined
        ? ""
        : input.description.length === 0
          ? ""
          : requireText(
              input.description,
              "budget description",
              MAX_MESSAGE_LENGTH,
            ),
    warnRatio,
  };
}

export function budgetFromWire(
  raw: Record<string, unknown>,
): PerformanceBudget {
  return makeBudget({
    name: String(raw.name ?? ""),
    operation: String(raw.operation ?? ""),
    maxTicks: Number(raw.max_ticks ?? 1),
    maxAllocations: Number(raw.max_allocations ?? 0),
    description: String(raw.description ?? ""),
    warnRatio: Number(raw.warn_ratio ?? 0.8),
  });
}

export function budgetToWire(
  budget: PerformanceBudget,
): Record<string, unknown> {
  return {
    name: budget.name,
    operation: budget.operation,
    max_ticks: budget.maxTicks,
    max_allocations: budget.maxAllocations,
    description: budget.description,
    warn_ratio: budget.warnRatio,
  };
}

export function tickRatio(budget: PerformanceBudget, ticks: number): number {
  return ratio(ticks, budget.maxTicks);
}

export function allocationRatio(
  budget: PerformanceBudget,
  allocations: number,
): number {
  return ratio(allocations, budget.maxAllocations);
}

export function withLimits(
  budget: PerformanceBudget,
  maxTicks: number,
  maxAllocations: number,
): PerformanceBudget {
  return { ...budget, maxTicks, maxAllocations };
}

export function makeMeasurement(input: MeasurementInput): Measurement {
  return {
    budget: requireKey(input.budget, "measurement budget"),
    ticks: requireInt(input.ticks, "ticks", 0),
    allocations: requireInt(input.allocations, "allocations", 0),
    sequence: requireInt(input.sequence ?? 1, "measurement sequence", 1),
    label:
      input.label === undefined || input.label.length === 0
        ? ""
        : requireText(input.label, "measurement label", MAX_MESSAGE_LENGTH),
  };
}

export function measurementFromWire(raw: Record<string, unknown>): Measurement {
  return makeMeasurement({
    budget: String(raw.budget ?? ""),
    ticks: Number(raw.ticks ?? 0),
    allocations: Number(raw.allocations ?? 0),
    sequence: Number(raw.sequence ?? 1),
    label: String(raw.label ?? ""),
  });
}

export function measurementToWire(
  measurement: Measurement,
): Record<string, unknown> {
  return {
    budget: measurement.budget,
    ticks: measurement.ticks,
    allocations: measurement.allocations,
    sequence: measurement.sequence,
    label: measurement.label,
  };
}

export function evaluateBudget(
  budget: PerformanceBudget,
  measurement: Measurement,
): BudgetEvaluation {
  if (measurement.budget !== budget.name) {
    throw new Error(
      `Measurement for ${measurement.budget} cannot be evaluated against ${budget.name}`,
    );
  }
  const ticks = tickRatio(budget, measurement.ticks);
  const allocations = allocationRatio(budget, measurement.allocations);
  const worst = Math.max(ticks, allocations);
  let outcome: BudgetOutcome;
  if (
    measurement.ticks > budget.maxTicks ||
    measurement.allocations > budget.maxAllocations
  ) {
    outcome = BudgetOutcome.FAIL;
  } else if (worst >= budget.warnRatio) {
    outcome = BudgetOutcome.WARN;
  } else {
    outcome = BudgetOutcome.PASS;
  }
  return {
    budget,
    measurement,
    outcome,
    tickRatio: ticks,
    allocationRatio: allocations,
  };
}

export function evaluationPassed(evaluation: BudgetEvaluation): boolean {
  return evaluation.outcome !== BudgetOutcome.FAIL;
}

export function evaluationBreached(evaluation: BudgetEvaluation): boolean {
  return evaluation.outcome === BudgetOutcome.FAIL;
}

export function evaluationFailures(evaluation: BudgetEvaluation): string[] {
  const failures: string[] = [];
  if (evaluation.measurement.ticks > evaluation.budget.maxTicks) {
    failures.push("ticks");
  }
  if (evaluation.measurement.allocations > evaluation.budget.maxAllocations) {
    failures.push("allocations");
  }
  return failures;
}

export function formatEvaluation(evaluation: BudgetEvaluation): string {
  const { budget, measurement } = evaluation;
  return `${budget.name}: ${evaluation.outcome} (ticks ${measurement.ticks}/${budget.maxTicks}, allocations ${measurement.allocations}/${budget.maxAllocations})`;
}

export function makeBaseline(
  measurements: readonly Measurement[],
  label = "",
): BudgetBaseline {
  const entries: Record<string, readonly [number, number]> = {};
  const ordered = [...measurements].sort(
    (left, right) => left.sequence - right.sequence,
  );
  for (const measurement of ordered) {
    entries[measurement.budget] = [measurement.ticks, measurement.allocations];
  }
  return {
    entries,
    label:
      label.length === 0
        ? ""
        : requireText(label, "baseline label", MAX_MESSAGE_LENGTH),
  };
}

export function baselineFromWire(raw: Record<string, unknown>): BudgetBaseline {
  const source = raw.entries;
  if (typeof source !== "object" || source === null || Array.isArray(source)) {
    throw new Error("Baseline entries must be a mapping");
  }
  const entries: Record<string, readonly [number, number]> = {};
  for (const [name, value] of Object.entries(
    source as Record<string, unknown>,
  )) {
    if (!Array.isArray(value) || value.length !== 2) {
      throw new Error(`Baseline entry ${name} must be a pair`);
    }
    entries[requireKey(name, "baseline budget")] = [
      requireInt(value[0], `${name} ticks`, 0),
      requireInt(value[1], `${name} allocations`, 0),
    ];
  }
  return {
    entries,
    label: raw.label === undefined ? "" : String(raw.label),
  };
}

export function baselineToWire(
  baseline: BudgetBaseline,
): Record<string, unknown> {
  return {
    entries: Object.fromEntries(
      Object.entries(baseline.entries)
        .sort(([left], [right]) => left.localeCompare(right))
        .map(([name, pair]) => [name, [pair[0], pair[1]]]),
    ),
    label: baseline.label,
  };
}

export function makeComparison(input: {
  name: string;
  baselineTicks: number;
  currentTicks: number;
  baselineAllocations: number;
  currentAllocations: number;
  threshold?: number;
}): BudgetComparison {
  const threshold = requireFinite(
    input.threshold ?? 0.1,
    "regression threshold",
  );
  if (threshold > 1) {
    throw new Error("regression threshold must be between 0 and 1");
  }
  return {
    name: requireKey(input.name, "comparison budget"),
    baselineTicks: requireInt(input.baselineTicks, "baseline ticks", 0),
    currentTicks: requireInt(input.currentTicks, "current ticks", 0),
    baselineAllocations: requireInt(
      input.baselineAllocations,
      "baseline allocations",
      0,
    ),
    currentAllocations: requireInt(
      input.currentAllocations,
      "current allocations",
      0,
    ),
    threshold,
  };
}

export function tickDelta(comparison: BudgetComparison): number {
  return comparison.currentTicks - comparison.baselineTicks;
}

export function allocationDelta(comparison: BudgetComparison): number {
  return comparison.currentAllocations - comparison.baselineAllocations;
}

export function comparisonTickRatio(comparison: BudgetComparison): number {
  return comparison.baselineTicks === 0
    ? 1
    : ratio(comparison.currentTicks, comparison.baselineTicks);
}

export function comparisonAllocationRatio(
  comparison: BudgetComparison,
): number {
  return comparison.baselineAllocations === 0
    ? 1
    : comparison.currentAllocations / comparison.baselineAllocations;
}

export function comparisonVerdict(
  comparison: BudgetComparison,
): RegressionVerdict {
  const worst = Math.max(
    comparisonTickRatio(comparison),
    comparisonAllocationRatio(comparison),
  );
  const best = Math.min(
    comparisonTickRatio(comparison),
    comparisonAllocationRatio(comparison),
  );
  if (worst > 1 + comparison.threshold) return RegressionVerdict.REGRESSED;
  if (best < 1 - comparison.threshold) return RegressionVerdict.IMPROVED;
  return RegressionVerdict.STABLE;
}

export function compareToBaseline(
  baseline: BudgetBaseline,
  evaluations: readonly BudgetEvaluation[],
  threshold = 0.1,
): RegressionReport {
  const comparisons: BudgetComparison[] = [];
  const seen = new Set<string>();
  for (const evaluation of evaluations) {
    const name = evaluation.budget.name;
    if (seen.has(name))
      throw new Error(`Duplicate evaluation for budget: ${name}`);
    seen.add(name);
    const reference = baseline.entries[name];
    if (reference === undefined) {
      throw new Error(`Baseline has no entry for budget: ${name}`);
    }
    comparisons.push(
      makeComparison({
        name,
        baselineTicks: reference[0],
        currentTicks: evaluation.measurement.ticks,
        baselineAllocations: reference[1],
        currentAllocations: evaluation.measurement.allocations,
        threshold,
      }),
    );
  }
  return { comparisons, threshold };
}

export function reportOk(report: RegressionReport): boolean {
  return report.comparisons.every(
    (comparison) =>
      comparisonVerdict(comparison) !== RegressionVerdict.REGRESSED,
  );
}

export function reportRegressions(
  report: RegressionReport,
): BudgetComparison[] {
  return report.comparisons.filter(
    (comparison) =>
      comparisonVerdict(comparison) === RegressionVerdict.REGRESSED,
  );
}

export function reportImprovements(
  report: RegressionReport,
): BudgetComparison[] {
  return report.comparisons.filter(
    (comparison) =>
      comparisonVerdict(comparison) === RegressionVerdict.IMPROVED,
  );
}

export function reportSummary(
  report: RegressionReport,
): Record<string, number> {
  return {
    total: report.comparisons.length,
    improved: reportImprovements(report).length,
    stable:
      report.comparisons.length -
      reportImprovements(report).length -
      reportRegressions(report).length,
    regressed: reportRegressions(report).length,
  };
}

export function summarizeEvaluations(
  evaluations: readonly BudgetEvaluation[],
): Record<BudgetOutcome, number> {
  const counts: Record<BudgetOutcome, number> = {
    [BudgetOutcome.PASS]: 0,
    [BudgetOutcome.WARN]: 0,
    [BudgetOutcome.FAIL]: 0,
  };
  for (const evaluation of evaluations) counts[evaluation.outcome] += 1;
  return counts;
}

export function worstOutcome(
  evaluations: readonly BudgetEvaluation[],
): BudgetOutcome {
  return evaluations.reduce<BudgetOutcome>(
    (worst, evaluation) =>
      outcomeRank(evaluation.outcome) > outcomeRank(worst)
        ? evaluation.outcome
        : worst,
    BudgetOutcome.PASS,
  );
}

export class BudgetSuite {
  private readonly budgets = new Map<string, PerformanceBudget>();

  constructor(budgets: readonly PerformanceBudget[] = []) {
    for (const budget of budgets) this.register(budget);
  }

  get size(): number {
    return this.budgets.size;
  }

  register(budget: PerformanceBudget, replace = false): PerformanceBudget {
    if (this.budgets.has(budget.name) && !replace) {
      throw new Error(`Duplicate budget: ${budget.name}`);
    }
    this.budgets.set(budget.name, budget);
    return budget;
  }

  unregister(name: string): boolean {
    return this.budgets.delete(name);
  }

  get(name: string): PerformanceBudget | null {
    return this.budgets.get(name) ?? null;
  }

  require(name: string): PerformanceBudget {
    const budget = this.get(name);
    if (budget === null) throw new Error(`Unknown budget: ${name}`);
    return budget;
  }

  has(name: string): boolean {
    return this.budgets.has(name);
  }

  names(): string[] {
    return [...this.budgets.keys()].sort();
  }

  ordered(): PerformanceBudget[] {
    return this.names().map((name) => this.require(name));
  }

  evaluate(name: string, measurement: Measurement): BudgetEvaluation {
    return evaluateBudget(this.require(name), measurement);
  }

  evaluateAll(measurements: readonly Measurement[]): BudgetEvaluation[] {
    return measurements.map((measurement) =>
      this.evaluate(measurement.budget, measurement),
    );
  }

  validate(): ValidationIssue[] {
    const issues: ValidationIssue[] = [];
    if (this.budgets.size === 0) {
      issues.push(
        validationIssue(
          "release.budget.empty_suite",
          "The budget suite has no entries",
          "budgets",
        ),
      );
    }
    const operations = new Map<string, string>();
    for (const budget of this.ordered()) {
      const previous = operations.get(budget.operation);
      if (previous !== undefined) {
        issues.push(
          validationIssue(
            "release.budget.duplicate_operation",
            `Budgets ${previous} and ${budget.name} measure the same operation`,
            budget.name,
          ),
        );
      }
      operations.set(budget.operation, budget.name);
    }
    return issues;
  }
}

export const DEFAULT_BUDGETS: readonly PerformanceBudget[] = [
  makeBudget({
    name: "vault_read",
    operation: "vault.read",
    maxTicks: 40,
    maxAllocations: 8,
    description: "Read one checksummed document from the vault",
  }),
  makeBudget({
    name: "graph_layout",
    operation: "graph.layout",
    maxTicks: 120,
    maxAllocations: 64,
    description: "Lay out an entity graph of one hundred nodes",
  }),
  makeBudget({
    name: "search_query",
    operation: "search.query",
    maxTicks: 60,
    maxAllocations: 16,
    description: "Resolve a full-text search query",
  }),
  makeBudget({
    name: "notes_render",
    operation: "notes.render",
    maxTicks: 30,
    maxAllocations: 12,
    description: "Render release notes markdown",
  }),
];

export function defaultBudgetSuite(): BudgetSuite {
  return new BudgetSuite(DEFAULT_BUDGETS);
}
