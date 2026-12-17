import {
  CaseKind,
  CaseStatus,
  canonicalJson,
  isValidName,
  worstStatus,
  makeCaseResult,
  makeFailure,
  makeReport,
  makeSuiteResult,
  parseCaseKind,
  parseCaseStatus,
  type CaseResult,
  type JsonRecord,
  type SuiteResult,
  type TestReport,
} from "./types";
import { FixtureFactory, type FixtureRecord } from "./fixtures";
import {
  runProperty,
  type PropertyOutcome,
  type PropertySpec,
} from "./property";

export type TargetFn = (input?: unknown) => unknown;
export type PropertyTargetFn = (params: JsonRecord) => boolean | void;

export interface RunnerContext {
  targets: Record<string, TargetFn>;
  fixtures: FixtureFactory;
  properties: Record<string, PropertySpec>;
  propertyTargets?: Record<string, PropertyTargetFn>;
}

export interface CaseSpec {
  name: string;
  target: string;
  mode: CaseKind;
  fixture: string;
  property: string;
  ticks: number;
  skip: boolean;
  expected: string;
}

export interface SuiteSpec {
  id: string;
  name: string;
  cases: readonly CaseSpec[];
  seed: number;
  tags: readonly string[];
}

export interface RunRecord {
  sequence: number;
  suite: string;
  case: string;
  status: CaseStatus;
  ticks: number;
  message: string;
}

export interface HarnessRun {
  sequence: number;
  seed: number;
  suite: string;
  records: readonly RunRecord[];
  report: TestReport;
}

export function makeCaseSpec(
  input: Partial<CaseSpec> & { name: string; target: string },
): CaseSpec {
  if (!isValidName(input.name)) {
    throw new Error(`Invalid case name: ${input.name}`);
  }
  if (!isValidName(input.target)) {
    throw new Error(`Invalid case target: ${input.target}`);
  }
  const mode = parseCaseKind(input.mode ?? CaseKind.ASSERTION);
  const fixture = input.fixture ?? "";
  const property = input.property ?? "";
  const ticks = input.ticks ?? 1;
  if (!Number.isInteger(ticks) || ticks < 1) {
    throw new Error("Case ticks must be a positive integer");
  }
  if (mode === CaseKind.FIXTURE && fixture.length === 0) {
    throw new Error("Fixture cases require a fixture name");
  }
  if (mode === CaseKind.PROPERTY && property.length === 0) {
    throw new Error("Property cases require a property name");
  }
  if (mode === CaseKind.ASSERTION && (fixture || property)) {
    throw new Error("Assertion cases cannot name fixtures or properties");
  }
  return {
    name: input.name,
    target: input.target,
    mode,
    fixture,
    property,
    ticks,
    skip: input.skip ?? false,
    expected: input.expected ?? "",
  };
}

export function makeSuiteSpec(
  input: Partial<SuiteSpec> & {
    id: string;
    name: string;
    cases: readonly CaseSpec[];
  },
): SuiteSpec {
  if (!isValidName(input.id)) {
    throw new Error(`Invalid suite id: ${input.id}`);
  }
  if (input.name.trim().length === 0) {
    throw new Error("Suite name cannot be blank");
  }
  if (input.cases.length === 0) {
    throw new Error("Suite requires at least one case");
  }
  const names = input.cases.map((entry) => entry.name);
  if (new Set(names).size !== names.length) {
    throw new Error("Suite case names must be unique");
  }
  const seed = input.seed ?? 20260101;
  if (!Number.isInteger(seed) || seed < 0) {
    throw new Error("Suite seed must be a non-negative integer");
  }
  return {
    id: input.id,
    name: input.name,
    cases: [...input.cases],
    seed,
    tags: [...new Set(input.tags ?? [])],
  };
}

function isAssertionError(error: unknown): boolean {
  return (
    error instanceof Error &&
    (error.name === "AssertionError" || error.name === "AssertionFailedError")
  );
}

function describeError(error: unknown): string {
  if (error instanceof Error) {
    return `${error.name}: ${error.message}`;
  }
  return String(error);
}

interface CaseOutcome {
  status: CaseStatus;
  ticks: number;
  failure: ReturnType<typeof makeFailure> | null;
}

function runAssertion(spec: CaseSpec, target: TargetFn): CaseOutcome {
  let value: unknown;
  try {
    value = target();
  } catch (error) {
    if (isAssertionError(error)) {
      return {
        status: CaseStatus.FAILED,
        ticks: spec.ticks,
        failure: makeFailure(
          error instanceof Error && error.message
            ? error.message
            : "assertion failed",
        ),
      };
    }
    return {
      status: CaseStatus.ERROR,
      ticks: spec.ticks,
      failure: makeFailure(describeError(error)),
    };
  }
  if (value === false) {
    return {
      status: CaseStatus.FAILED,
      ticks: spec.ticks,
      failure: makeFailure("target returned false"),
    };
  }
  if (spec.expected.length > 0) {
    const actual = canonicalJson(value);
    if (actual !== spec.expected) {
      return {
        status: CaseStatus.FAILED,
        ticks: spec.ticks,
        failure: makeFailure("output does not match the expected text", {
          expected: spec.expected,
          actual,
        }),
      };
    }
  }
  return { status: CaseStatus.PASSED, ticks: spec.ticks, failure: null };
}

function runFixture(
  spec: CaseSpec,
  target: TargetFn,
  fixtures: FixtureFactory,
): CaseOutcome {
  let records: readonly FixtureRecord[];
  try {
    records = fixtures.build(spec.fixture).records;
  } catch (error) {
    return {
      status: CaseStatus.ERROR,
      ticks: spec.ticks,
      failure: makeFailure(describeError(error)),
    };
  }
  let ticks = 0;
  for (const record of records) {
    ticks += spec.ticks;
    try {
      const value = target(record);
      if (value === false) {
        return {
          status: CaseStatus.FAILED,
          ticks,
          failure: makeFailure(`target rejected fixture ${record.id}`, {
            actual: record.id,
          }),
        };
      }
    } catch (error) {
      if (isAssertionError(error)) {
        return {
          status: CaseStatus.FAILED,
          ticks,
          failure: makeFailure(
            error instanceof Error && error.message
              ? error.message
              : `fixture ${record.id} failed`,
            { actual: record.id },
          ),
        };
      }
      return {
        status: CaseStatus.ERROR,
        ticks,
        failure: makeFailure(describeError(error)),
      };
    }
  }
  return { status: CaseStatus.PASSED, ticks, failure: null };
}

export function propertyOutcomeFor(
  spec: PropertySpec,
  predicate: PropertyTargetFn,
): PropertyOutcome {
  return runProperty(spec, predicate);
}

function runPropertyCase(spec: CaseSpec, context: RunnerContext): CaseOutcome {
  const property = context.properties[spec.property];
  if (property === undefined) {
    return {
      status: CaseStatus.ERROR,
      ticks: spec.ticks,
      failure: makeFailure(`Unknown property: ${spec.property}`),
    };
  }
  const propertyTarget = context.propertyTargets?.[spec.target];
  const target = context.targets[spec.target];
  if (propertyTarget === undefined && target === undefined) {
    return {
      status: CaseStatus.ERROR,
      ticks: spec.ticks,
      failure: makeFailure(`Unknown target: ${spec.target}`, {
        path: "target",
      }),
    };
  }
  const outcome = runProperty(property, (params) =>
    propertyTarget !== undefined
      ? propertyTarget(params)
      : target !== undefined && target(params) !== false,
  );
  if (outcome.status === CaseStatus.PASSED) {
    return {
      status: CaseStatus.PASSED,
      ticks: outcome.stats.ticks,
      failure: null,
    };
  }
  const minimal =
    outcome.counterexample === null
      ? ""
      : canonicalJson(outcome.counterexample.params);
  return {
    status: CaseStatus.FAILED,
    ticks: outcome.stats.ticks,
    failure: makeFailure(outcome.counterexample?.message ?? "property failed", {
      expected: property.name,
      actual: minimal,
      path: "counterexample",
    }),
  };
}

function runCase(spec: CaseSpec, context: RunnerContext): CaseOutcome {
  if (spec.skip) {
    return { status: CaseStatus.SKIPPED, ticks: 0, failure: null };
  }
  if (spec.mode === CaseKind.PROPERTY) {
    return runPropertyCase(spec, context);
  }
  const target = context.targets[spec.target];
  if (target === undefined) {
    return {
      status: CaseStatus.ERROR,
      ticks: spec.ticks,
      failure: makeFailure(`Unknown target: ${spec.target}`, {
        path: "target",
      }),
    };
  }
  if (spec.mode === CaseKind.FIXTURE) {
    return runFixture(spec, target, context.fixtures);
  }
  return runAssertion(spec, target);
}

export function runSuite(
  suite: SuiteSpec,
  context: RunnerContext,
  options: { sequence?: number; seed?: number } = {},
): HarnessRun {
  const sequence = options.sequence ?? 1;
  const seed = options.seed ?? suite.seed;
  const results: CaseResult[] = [];
  const records: RunRecord[] = [];
  suite.cases.forEach((entry, index) => {
    const outcome = runCase(entry, context);
    const id = `${suite.id}.${entry.name}`;
    results.push(
      makeCaseResult({
        id,
        suite: suite.id,
        name: entry.name,
        status: outcome.status,
        ticks: outcome.ticks,
        failure: outcome.failure,
      }),
    );
    records.push({
      sequence: index + 1,
      suite: suite.id,
      case: entry.name,
      status: outcome.status,
      ticks: outcome.ticks,
      message: outcome.failure?.message ?? "",
    });
  });
  const suiteResult = makeSuiteResult(suite.id, suite.name, results);
  const report = makeReport(sequence, [suiteResult], seed);
  return { sequence, seed, suite: suite.id, records, report };
}

export function runAll(
  suites: readonly SuiteSpec[],
  context: RunnerContext,
  options: { startSequence?: number; seed?: number } = {},
): HarnessRun[] {
  const start = options.startSequence ?? 1;
  return suites.map((suite, index) =>
    runSuite(suite, context, {
      sequence: start + index,
      seed: options.seed,
    }),
  );
}

export function runStatus(run: HarnessRun): CaseStatus {
  return worstStatus(run.records.map((record) => record.status));
}

export function runOk(run: HarnessRun): boolean {
  const status = runStatus(run);
  return status === CaseStatus.PASSED || status === CaseStatus.SKIPPED;
}

export function runTicks(run: HarnessRun): number {
  return run.records.reduce((total, record) => total + record.ticks, 0);
}

export function failingRecords(run: HarnessRun): RunRecord[] {
  return run.records.filter(
    (record) =>
      record.status === CaseStatus.FAILED || record.status === CaseStatus.ERROR,
  );
}

export function runsSummary(runs: readonly HarnessRun[]): {
  runs: number;
  cases: number;
  passed: number;
  failed: number;
  skipped: number;
  errors: number;
  ticks: number;
  ok: boolean;
} {
  const records = runs.flatMap((run) => run.records);
  const passed = records.filter(
    (entry) => entry.status === CaseStatus.PASSED,
  ).length;
  const failed = records.filter(
    (entry) => entry.status === CaseStatus.FAILED,
  ).length;
  const skipped = records.filter(
    (entry) => entry.status === CaseStatus.SKIPPED,
  ).length;
  const errors = records.filter(
    (entry) => entry.status === CaseStatus.ERROR,
  ).length;
  return {
    runs: runs.length,
    cases: records.length,
    passed,
    failed,
    skipped,
    errors,
    ticks: records.reduce((total, entry) => total + entry.ticks, 0),
    ok: failed === 0 && errors === 0,
  };
}

export function suiteDeclaredTicks(suite: SuiteSpec): number {
  return suite.cases.reduce((total, entry) => total + entry.ticks, 0);
}

export function caseStatusOf(run: HarnessRun, name: string): CaseStatus | null {
  return run.records.find((record) => record.case === name)?.status ?? null;
}

export function runToSuite(run: HarnessRun): SuiteResult {
  return run.report.suites[0];
}

export function normalizeRunRecord(raw: Record<string, unknown>): RunRecord {
  return {
    sequence: Number(raw.sequence ?? 0),
    suite: String(raw.suite ?? ""),
    case: String(raw.case ?? ""),
    status: parseCaseStatus(raw.status),
    ticks: Number(raw.ticks ?? 0),
    message: String(raw.message ?? ""),
  };
}
