import { isValidName, type ValidationIssue } from "./types";

export interface ModuleLines {
  module: string;
  total: number;
  covered: number;
}

export interface CoverageShare {
  module: string;
  total: number;
  covered: number;
  share: number;
  ratio: number;
  withinFloor: boolean;
}

export interface CoverageBudget {
  totalBudget: number;
  minimumRatio: number;
  modules: readonly ModuleLines[];
}

export function makeModuleLines(
  module: string,
  total: number,
  covered: number,
): ModuleLines {
  if (!isValidName(module)) {
    throw new Error(`Invalid module name: ${module}`);
  }
  if (!Number.isInteger(total) || total < 0) {
    throw new Error("Module total must be a non-negative integer");
  }
  if (!Number.isInteger(covered) || covered < 0 || covered > total) {
    throw new Error("Module covered lines must be between 0 and total");
  }
  return { module, total, covered };
}

export function makeCoverageBudget(input: {
  totalBudget: number;
  minimumRatio?: number;
  modules?: readonly ModuleLines[];
}): CoverageBudget {
  const totalBudget = input.totalBudget;
  if (!Number.isInteger(totalBudget) || totalBudget < 0) {
    throw new Error("Coverage budget must be a non-negative integer");
  }
  const minimumRatio = input.minimumRatio ?? 0.8;
  if (!Number.isFinite(minimumRatio) || minimumRatio < 0 || minimumRatio > 1) {
    throw new Error("Coverage minimum ratio must be between 0 and 1");
  }
  const modules = [...(input.modules ?? [])];
  const names = modules.map((entry) => entry.module);
  if (new Set(names).size !== names.length) {
    throw new Error("Coverage modules must be unique");
  }
  return { totalBudget, minimumRatio, modules };
}

export function moduleUncovered(module: ModuleLines): number {
  return module.total - module.covered;
}

export function moduleRatio(module: ModuleLines): number {
  return module.total === 0
    ? 1
    : Math.round((module.covered / module.total) * 10000) / 10000;
}

export function budgetTotal(budget: CoverageBudget): number {
  return budget.modules.reduce((sum, entry) => sum + entry.total, 0);
}

export function budgetCovered(budget: CoverageBudget): number {
  return budget.modules.reduce((sum, entry) => sum + entry.covered, 0);
}

export function budgetRatio(budget: CoverageBudget): number {
  const total = budgetTotal(budget);
  return total === 0
    ? 1
    : Math.round((budgetCovered(budget) / total) * 10000) / 10000;
}

export function budgetRemaining(budget: CoverageBudget): number {
  return Math.max(0, budget.totalBudget - budgetCovered(budget));
}

export function budgetOver(budget: CoverageBudget): boolean {
  return budgetCovered(budget) > budget.totalBudget;
}

export function budgetMeetsFloor(budget: CoverageBudget): boolean {
  return budgetRatio(budget) >= budget.minimumRatio;
}

export function coverageShares(budget: CoverageBudget): CoverageShare[] {
  const covered = budgetCovered(budget);
  const shares = budget.modules.map<CoverageShare>((entry) => ({
    module: entry.module,
    total: entry.total,
    covered: entry.covered,
    share:
      covered === 0 ? 0 : Math.round((entry.covered / covered) * 10000) / 10000,
    ratio: moduleRatio(entry),
    withinFloor: moduleRatio(entry) >= budget.minimumRatio,
  }));
  return shares.sort(
    (left, right) =>
      right.share - left.share || left.module.localeCompare(right.module),
  );
}

export function coverageViolations(budget: CoverageBudget): string[] {
  const messages: string[] = [];
  if (budgetOver(budget)) {
    messages.push(
      `covered lines ${budgetCovered(budget)} exceed budget ${budget.totalBudget}`,
    );
  }
  if (!budgetMeetsFloor(budget)) {
    messages.push(
      `ratio ${budgetRatio(budget)} is below the floor ${Math.round(budget.minimumRatio * 10000) / 10000}`,
    );
  }
  for (const entry of [...budget.modules].sort((left, right) =>
    left.module.localeCompare(right.module),
  )) {
    if (moduleRatio(entry) < budget.minimumRatio) {
      messages.push(
        `module ${entry.module} ratio ${moduleRatio(entry)} is below floor`,
      );
    }
  }
  return messages;
}

export function rankedModules(budget: CoverageBudget): ModuleLines[] {
  return [...budget.modules].sort(
    (left, right) =>
      moduleUncovered(right) - moduleUncovered(left) ||
      left.module.localeCompare(right.module),
  );
}

export function withModule(
  budget: CoverageBudget,
  module: ModuleLines,
): CoverageBudget {
  return makeCoverageBudget({
    totalBudget: budget.totalBudget,
    minimumRatio: budget.minimumRatio,
    modules: [
      ...budget.modules.filter((entry) => entry.module !== module.module),
      module,
    ],
  });
}

export function budgetSummary(budget: CoverageBudget): string {
  return `${budgetCovered(budget)}/${budgetTotal(budget)} lines (${budgetRatio(budget)}) of budget ${budget.totalBudget}`;
}

export function validateCoverageBudget(
  raw: unknown,
  path = "budget",
): ValidationIssue[] {
  if (raw === null || typeof raw !== "object" || Array.isArray(raw)) {
    return [
      {
        code: "invalid_type",
        message: "Coverage budget must be a mapping",
        path,
      },
    ];
  }
  const record = raw as Record<string, unknown>;
  const issues: ValidationIssue[] = [];
  const budget = record.total_budget ?? record.totalBudget ?? 0;
  if (!Number.isInteger(budget) || Number(budget) < 0) {
    issues.push({
      code: "invalid_range",
      message: "total_budget must be a non-negative integer",
      path: `${path}.total_budget`,
    });
  }
  const ratio = record.minimum_ratio ?? record.minimumRatio ?? 0.8;
  if (
    typeof ratio !== "number" ||
    !Number.isFinite(ratio) ||
    ratio < 0 ||
    ratio > 1
  ) {
    issues.push({
      code: "invalid_range",
      message: "minimum_ratio must be between 0 and 1",
      path: `${path}.minimum_ratio`,
    });
  }
  const modules = record.modules ?? [];
  if (!Array.isArray(modules)) {
    issues.push({
      code: "invalid_type",
      message: "modules must be a sequence",
      path: `${path}.modules`,
    });
    return issues;
  }
  const seen = new Set<string>();
  modules.forEach((entry, index) => {
    const child = `${path}.modules[${index}]`;
    if (entry === null || typeof entry !== "object" || Array.isArray(entry)) {
      issues.push({
        code: "invalid_type",
        message: "Module entry must be a mapping",
        path: child,
      });
      return;
    }
    const module = entry as Record<string, unknown>;
    if (!isValidName(module.module)) {
      issues.push({
        code: "invalid_name",
        message: `Invalid module name: ${String(module.module)}`,
        path: `${child}.module`,
      });
    }
    if (typeof module.module === "string") {
      if (seen.has(module.module)) {
        issues.push({
          code: "duplicate_entry",
          message: `Duplicate module: ${module.module}`,
          path: `${child}.module`,
        });
      } else {
        seen.add(module.module);
      }
    }
    const total = module.total ?? 0;
    const covered = module.covered ?? 0;
    if (!Number.isInteger(total) || Number(total) < 0) {
      issues.push({
        code: "invalid_range",
        message: "total must be a non-negative integer",
        path: `${child}.total`,
      });
    }
    if (!Number.isInteger(covered) || Number(covered) < 0) {
      issues.push({
        code: "invalid_range",
        message: "covered must be a non-negative integer",
        path: `${child}.covered`,
      });
    } else if (Number.isInteger(total) && Number(covered) > Number(total)) {
      issues.push({
        code: "invalid_range",
        message: "covered cannot exceed total",
        path: `${child}.covered`,
      });
    }
  });
  return issues;
}
