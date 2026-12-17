import {
  API_VERSION,
  DEFAULT_SEED,
  HARNESS_VERSION,
  ReportFormat,
  canonicalJson,
  makeReport,
  mergeReports,
  parseReportFormat,
  stableChecksum,
  summarizeReport,
  type JsonRecord,
  type TestReport,
} from "./types";
import {
  FixtureFactory,
  makeFixtureSpec,
  validateFixtureSpec,
  type FixtureSet,
  type FixtureSpec,
} from "./fixtures";
import {
  emptyGoldenState,
  checkGolden,
  updateGolden,
  goldenEntries,
  pendingGolden,
  type GoldenState,
} from "./golden";
import {
  emptySnapshotState,
  assertSnapshot,
  approveSnapshot,
  pendingSnapshots,
  type SnapshotState,
} from "./snapshots";
import {
  makePropertySpec,
  runProperty,
  type PropertyOutcome,
  type PropertySpec,
} from "./property";
import {
  makeCaseSpec,
  makeSuiteSpec,
  runOk,
  runStatus,
  runSuite,
  runTicks,
  type HarnessRun,
  type PropertyTargetFn,
  type RunnerContext,
  type SuiteSpec,
  type TargetFn,
} from "./runner";
import { renderReport } from "./report";
import {
  coverageShares,
  coverageViolations,
  makeCoverageBudget,
  validateCoverageBudget,
  type CoverageBudget,
} from "./coverage";

export interface ApiMeta {
  requestId: string;
  page: number;
  perPage: number;
  total: number;
  etag: string;
  version: string;
}

export interface ApiEnvelope<T> {
  data: T;
  meta: ApiMeta;
}

export interface ApiErrorBody {
  code: string;
  message: string;
  details: Record<string, unknown>;
}

export interface HarnessReply {
  status: number;
  body: ApiEnvelope<unknown> | { error: ApiErrorBody; meta: ApiMeta };
}

export interface HarnessEngineState {
  seed: number;
  requestCounter: number;
  runCounter: number;
  fixtures: Record<string, FixtureSpec>;
  properties: Record<string, PropertySpec>;
  suites: Record<string, SuiteSpec>;
  targets: Record<string, TargetFn>;
  propertyTargets: Record<string, PropertyTargetFn>;
  runs: HarnessRun[];
  golden: GoldenState;
  snapshots: SnapshotState;
}

export const ROUTE_HEALTH = "health";
export const ROUTE_FIXTURE_CREATE = "fixture.create";
export const ROUTE_FIXTURE_BUILD = "fixture.build";
export const ROUTE_PROPERTY_RUN = "property.run";
export const ROUTE_GOLDEN_CHECK = "golden.check";
export const ROUTE_GOLDEN_UPDATE = "golden.update";
export const ROUTE_SNAPSHOT_ASSERT = "snapshot.assert";
export const ROUTE_SNAPSHOT_APPROVE = "snapshot.approve";
export const ROUTE_SUITE_RUN = "suite.run";
export const ROUTE_REPORT_SUMMARY = "report.summary";
export const ROUTE_REPORT_RENDER = "report.render";
export const ROUTE_COVERAGE_BUDGET = "coverage.budget";
export const ROUTE_HISTORY = "history";

export const ROUTE_SUMMARIES: Record<string, string> = {
  [ROUTE_HEALTH]: "Harness engine counts and integrity",
  [ROUTE_FIXTURE_CREATE]: "Register a declarative fixture spec",
  [ROUTE_FIXTURE_BUILD]: "Materialize fixture records",
  [ROUTE_PROPERTY_RUN]: "Run a property with shrinking",
  [ROUTE_GOLDEN_CHECK]: "Compare output with a golden file",
  [ROUTE_GOLDEN_UPDATE]: "Update a golden file",
  [ROUTE_SNAPSHOT_ASSERT]: "Assert a path-based snapshot",
  [ROUTE_SNAPSHOT_APPROVE]: "Approve a received snapshot",
  [ROUTE_SUITE_RUN]: "Run a suite and record the result",
  [ROUTE_REPORT_SUMMARY]: "Summarize recorded reports",
  [ROUTE_REPORT_RENDER]: "Render recorded reports",
  [ROUTE_COVERAGE_BUDGET]: "Compute a coverage budget",
  [ROUTE_HISTORY]: "List recorded harness runs",
};

export const HARNESS_ROUTES: readonly string[] =
  Object.keys(ROUTE_SUMMARIES).sort();

export class RouteError extends Error {
  readonly code: string;
  readonly status: number;
  readonly details: Record<string, unknown>;

  constructor(
    code: string,
    message: string,
    status = 400,
    details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "RouteError";
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

export function createHarnessEngine(
  seed: number = DEFAULT_SEED,
): HarnessEngineState {
  if (!Number.isInteger(seed) || seed < 0) {
    throw new Error("Seed must be a non-negative integer");
  }
  return {
    seed,
    requestCounter: 0,
    runCounter: 0,
    fixtures: {},
    properties: {},
    suites: {},
    targets: {},
    propertyTargets: {},
    runs: [],
    golden: emptyGoldenState(),
    snapshots: emptySnapshotState(),
  };
}

export function routeManifest(): { name: string; summary: string }[] {
  return HARNESS_ROUTES.map((name) => ({
    name,
    summary: ROUTE_SUMMARIES[name] ?? "",
  }));
}

export function requestIdFor(counter: number): string {
  return `req-${String(counter).padStart(6, "0")}`;
}

export function makeApiMeta(
  requestId: string,
  overrides: Partial<Omit<ApiMeta, "requestId">> = {},
): ApiMeta {
  return {
    requestId,
    page: overrides.page ?? 1,
    perPage: overrides.perPage ?? 50,
    total: overrides.total ?? 1,
    etag: overrides.etag ?? "",
    version: overrides.version ?? API_VERSION,
  };
}

export function successReply(
  state: HarnessEngineState,
  data: unknown,
  status = 200,
): { state: HarnessEngineState; reply: HarnessReply } {
  const next = { ...state, requestCounter: state.requestCounter + 1 };
  const meta = makeApiMeta(requestIdFor(next.requestCounter), {
    etag: `W/"${stableChecksum(data)}"`,
  });
  return { state: next, reply: { status, body: { data, meta } } };
}

export function errorReply(
  state: HarnessEngineState,
  code: string,
  message: string,
  status = 400,
  details: Record<string, unknown> = {},
): { state: HarnessEngineState; reply: HarnessReply } {
  const next = { ...state, requestCounter: state.requestCounter + 1 };
  const meta = makeApiMeta(requestIdFor(next.requestCounter));
  return {
    state: next,
    reply: { status, body: { error: { code, message, details }, meta } },
  };
}

export function replyOk(reply: HarnessReply): boolean {
  return reply.status >= 200 && reply.status < 300;
}

export function replyData<T = unknown>(reply: HarnessReply): T | null {
  if (!replyOk(reply)) return null;
  const body = reply.body as ApiEnvelope<T>;
  return body.data;
}

export function replyError(reply: HarnessReply): ApiErrorBody | null {
  if (replyOk(reply)) return null;
  const body = reply.body as { error: ApiErrorBody };
  return body.error;
}

export function replyRequestId(reply: HarnessReply): string {
  return reply.body.meta.requestId;
}

export function replyEtag(reply: HarnessReply): string {
  return reply.body.meta.etag;
}

function requireRecord(payload: unknown): JsonRecord {
  if (
    payload === null ||
    typeof payload !== "object" ||
    Array.isArray(payload)
  ) {
    throw new RouteError("invalid_request", "Payload must be a mapping");
  }
  return payload as JsonRecord;
}

function requireText(record: Record<string, unknown>, key: string): string {
  const value = record[key];
  if (typeof value !== "string" || value.length === 0) {
    throw new RouteError(
      "invalid_request",
      `${key} must be a non-empty string`,
    );
  }
  return value;
}

function fixtureFactoryOf(state: HarnessEngineState): FixtureFactory {
  const factory = new FixtureFactory();
  for (const name of Object.keys(state.fixtures).sort()) {
    factory.register(state.fixtures[name]);
  }
  return factory;
}

function runnerContext(state: HarnessEngineState): RunnerContext {
  return {
    targets: state.targets,
    fixtures: fixtureFactoryOf(state),
    properties: state.properties,
    propertyTargets: state.propertyTargets,
  };
}

export function combinedReport(state: HarnessEngineState): TestReport {
  if (state.runs.length === 0) {
    return { ...makeReport(1, [], state.seed) };
  }
  return mergeReports(state.runs.map((run) => run.report));
}

function routeHealth(state: HarnessEngineState) {
  const report = combinedReport(state);
  return {
    status: "ok",
    version: HARNESS_VERSION,
    seed: state.seed,
    fixtures: Object.keys(state.fixtures).length,
    properties: Object.keys(state.properties).length,
    suites: Object.keys(state.suites).length,
    runs: state.runs.length,
    report: summarizeReport(report),
    golden: {
      approved: Object.keys(state.golden.approved).length,
      pending: pendingGolden(state.golden).length,
    },
    snapshots: {
      approved: Object.keys(state.snapshots.approved).length,
      pending: pendingSnapshots(state.snapshots).length,
    },
  };
}

export function dispatchRoute(
  state: HarnessEngineState,
  route: string,
  payload: unknown = {},
): { state: HarnessEngineState; reply: HarnessReply } {
  try {
    const record = requireRecord(payload);
    switch (route) {
      case ROUTE_HEALTH:
        return successReply(state, routeHealth(state));
      case ROUTE_FIXTURE_CREATE: {
        const issues = validateFixtureSpec(record);
        if (issues.length > 0) {
          throw new RouteError(issues[0].code, issues[0].message, 400, {
            issues,
          });
        }
        const spec = makeFixtureSpec(
          record as unknown as Partial<FixtureSpec> & { name: string },
        );
        const next = {
          ...state,
          fixtures: { ...state.fixtures, [spec.name]: spec },
        };
        return successReply(next, spec, 201);
      }
      case ROUTE_FIXTURE_BUILD: {
        const name = requireText(record, "name");
        const built: FixtureSet = fixtureFactoryOf(state).build(name);
        return successReply(state, {
          spec: built.spec,
          records: built.records,
          ids: built.records.map((entry) => entry.id),
        });
      }
      case ROUTE_PROPERTY_RUN: {
        const name = requireText(record, "name");
        const spec = state.properties[name];
        if (spec === undefined) {
          throw new RouteError("not_found", `Unknown property: ${name}`, 404);
        }
        const predicate =
          state.propertyTargets[spec.target] ?? state.targets[spec.target];
        if (predicate === undefined) {
          throw new RouteError(
            "not_found",
            `Unknown target: ${spec.target}`,
            404,
          );
        }
        const outcome: PropertyOutcome = runProperty(spec, (params) =>
          predicate(params),
        );
        return successReply(state, outcome);
      }
      case ROUTE_GOLDEN_CHECK:
      case ROUTE_GOLDEN_UPDATE: {
        if (typeof record.path !== "string") {
          throw new RouteError("invalid_request", "path must be a string");
        }
        const outcome =
          route === ROUTE_GOLDEN_UPDATE
            ? updateGolden(state.golden, record.path, record.value ?? null)
            : checkGolden(state.golden, record.path, record.value ?? null);
        return successReply(
          { ...state, golden: outcome.state },
          outcome.result,
        );
      }
      case ROUTE_SNAPSHOT_ASSERT: {
        if (typeof record.path !== "string") {
          throw new RouteError("invalid_request", "path must be a string");
        }
        const outcome = assertSnapshot(
          state.snapshots,
          record.path,
          record.value ?? null,
        );
        return successReply(
          { ...state, snapshots: outcome.state },
          outcome.approval,
        );
      }
      case ROUTE_SNAPSHOT_APPROVE: {
        const path = requireText(record, "path");
        const snapshots = approveSnapshot(state.snapshots, path);
        return successReply(
          { ...state, snapshots },
          { path, approved: snapshots.approved[path] !== undefined },
        );
      }
      case ROUTE_SUITE_RUN: {
        const id = requireText(record, "id");
        const suite = state.suites[id];
        if (suite === undefined) {
          throw new RouteError("not_found", `Unknown suite: ${id}`, 404);
        }
        const run = runSuite(suite, runnerContext(state), {
          sequence: state.runCounter + 1,
        });
        const next = {
          ...state,
          runCounter: state.runCounter + 1,
          runs: [...state.runs, run],
        };
        return successReply(next, run);
      }
      case ROUTE_REPORT_SUMMARY: {
        const report = combinedReport(state);
        return successReply(state, {
          sequence: report.sequence,
          seed: report.seed,
          summary: summarizeReport(report),
          ok: summarizeReport(report).ok,
        });
      }
      case ROUTE_REPORT_RENDER: {
        const format = parseReportFormat(record.format ?? ReportFormat.TEXT);
        return successReply(state, {
          format,
          text: renderReport(combinedReport(state), format),
        });
      }
      case ROUTE_COVERAGE_BUDGET: {
        const issues = validateCoverageBudget(record);
        if (issues.length > 0) {
          throw new RouteError(issues[0].code, issues[0].message, 400, {
            issues,
          });
        }
        const budget: CoverageBudget = makeCoverageBudget({
          totalBudget: Number(record.total_budget ?? record.totalBudget ?? 0),
          minimumRatio: Number(
            record.minimum_ratio ?? record.minimumRatio ?? 0.8,
          ),
          modules: Array.isArray(record.modules)
            ? record.modules.map((entry) => {
                const module = entry as Record<string, unknown>;
                return {
                  module: String(module.module ?? ""),
                  total: Number(module.total ?? 0),
                  covered: Number(module.covered ?? 0),
                };
              })
            : [],
        });
        return successReply(state, {
          covered: budget.modules.reduce(
            (sum, entry) => sum + entry.covered,
            0,
          ),
          ratio: budgetRatioOf(budget),
          shares: coverageShares(budget),
          violations: coverageViolations(budget),
        });
      }
      case ROUTE_HISTORY:
        return successReply(state, {
          sequence: state.runCounter,
          runs: state.runs.map((run) => ({
            sequence: run.sequence,
            suite: run.suite,
            status: runStatus(run),
            ok: runOk(run),
            ticks: runTicks(run),
          })),
        });
      default:
        throw new RouteError("unknown_route", `Unknown route: ${route}`, 404);
    }
  } catch (error) {
    if (error instanceof RouteError) {
      return errorReply(
        state,
        error.code,
        error.message,
        error.status,
        error.details,
      );
    }
    return errorReply(
      state,
      "invalid_request",
      error instanceof Error ? error.message : String(error),
    );
  }
}

function budgetRatioOf(budget: CoverageBudget): number {
  const total = budget.modules.reduce((sum, entry) => sum + entry.total, 0);
  const covered = budget.modules.reduce((sum, entry) => sum + entry.covered, 0);
  return total === 0 ? 1 : Math.round((covered / total) * 10000) / 10000;
}

export function dispatchAll(
  state: HarnessEngineState,
  calls: readonly { route: string; payload?: unknown }[],
): { state: HarnessEngineState; replies: HarnessReply[] } {
  let current = state;
  const replies: HarnessReply[] = [];
  for (const call of calls) {
    const outcome = dispatchRoute(current, call.route, call.payload ?? {});
    current = outcome.state;
    replies.push(outcome.reply);
  }
  return { state: current, replies };
}

export function engineWithRuns(
  state: HarnessEngineState,
  suites: readonly string[],
): HarnessEngineState {
  let current = state;
  for (const id of suites) {
    current = dispatchRoute(current, ROUTE_SUITE_RUN, { id }).state;
  }
  return current;
}

export function registerTarget(
  state: HarnessEngineState,
  name: string,
  target: TargetFn,
  propertyTarget?: PropertyTargetFn,
): HarnessEngineState {
  return {
    ...state,
    targets: { ...state.targets, [name]: target },
    propertyTargets: {
      ...state.propertyTargets,
      [name]: propertyTarget ?? ((params) => target(params) !== false),
    },
  };
}

export function registerFixtureSpec(
  state: HarnessEngineState,
  spec: FixtureSpec,
): HarnessEngineState {
  return { ...state, fixtures: { ...state.fixtures, [spec.name]: spec } };
}

export function registerPropertySpec(
  state: HarnessEngineState,
  spec: PropertySpec,
): HarnessEngineState {
  return { ...state, properties: { ...state.properties, [spec.name]: spec } };
}

export function registerSuiteSpec(
  state: HarnessEngineState,
  spec: SuiteSpec,
): HarnessEngineState {
  return { ...state, suites: { ...state.suites, [spec.id]: spec } };
}

export function engineChecksum(state: HarnessEngineState): string {
  return stableChecksum({
    seed: state.seed,
    fixtures: Object.keys(state.fixtures).sort(),
    properties: Object.keys(state.properties).sort(),
    suites: Object.keys(state.suites).sort(),
    runs: state.runs.map((run) => run.sequence),
    golden: state.golden.approved,
    snapshots: state.snapshots.approved,
  });
}

export function engineRoutes(): readonly string[] {
  return HARNESS_ROUTES;
}

export function describeEngine(state: HarnessEngineState): string {
  const report = combinedReport(state);
  const summary = summarizeReport(report);
  return `${summary.cases} cases across ${summary.suites} suites (${summary.passed} passed, ${summary.failed + summary.errors} failing)`;
}

export function createDemoHarnessEngine(): HarnessEngineState {
  let state = createHarnessEngine();
  state = registerTarget(state, "demo.registry", () => ({
    commands: 6,
    routes: 13,
  }));
  state = registerTarget(state, "demo.accept_entity", (input) => {
    const record = input as { kind?: string; fields?: { title?: string } };
    return (
      record.kind === "entity" &&
      typeof record.fields?.title === "string" &&
      record.fields.title.length > 0
    );
  });
  state = registerTarget(
    state,
    "demo.sum",
    (input) => {
      const params = input as { left?: number; right?: number };
      return (params.left ?? 0) + (params.right ?? 0);
    },
    (params) =>
      Number(params.left ?? 0) + Number(params.right ?? 0) ===
      Number(params.right ?? 0) + Number(params.left ?? 0),
  );
  state = registerTarget(
    state,
    "demo.bounded",
    () => false,
    (params) => Number(params.left ?? 0) + Number(params.right ?? 0) <= 8,
  );
  state = registerFixtureSpec(
    state,
    makeFixtureSpec({
      name: "demo.entities",
      kind: "entity",
      count: 3,
      template: { tags: ["demo"] },
      overrides: { revision: 2 },
    }),
  );
  state = registerPropertySpec(
    state,
    makePropertySpec({
      name: "sum.commutes",
      target: "demo.sum",
      generators: {
        left: { kind: "int_range", minimum: 0, maximum: 12 },
        right: { kind: "int_range", minimum: 0, maximum: 12 },
      },
      maxExamples: 25,
    }),
  );
  state = registerPropertySpec(
    state,
    makePropertySpec({
      name: "sum.bounded",
      target: "demo.bounded",
      generators: {
        left: { kind: "int_range", minimum: 0, maximum: 12 },
        right: { kind: "int_range", minimum: 0, maximum: 12 },
      },
      maxExamples: 25,
      shrinkLimit: 50,
    }),
  );
  state = registerSuiteSpec(
    state,
    makeSuiteSpec({
      id: "demo.smoke",
      name: "Demo smoke suite",
      cases: [
        makeCaseSpec({ name: "registry", target: "demo.registry" }),
        makeCaseSpec({
          name: "fixtures",
          target: "demo.accept_entity",
          mode: "fixture",
          fixture: "demo.entities",
        }),
        makeCaseSpec({
          name: "property",
          target: "demo.sum",
          mode: "property",
          property: "sum.commutes",
        }),
        makeCaseSpec({ name: "pending", target: "demo.registry", skip: true }),
      ],
    }),
  );
  state = registerSuiteSpec(
    state,
    makeSuiteSpec({
      id: "demo.regression",
      name: "Demo regression suite",
      cases: [
        makeCaseSpec({
          name: "bounded",
          target: "demo.bounded",
          mode: "property",
          property: "sum.bounded",
        }),
      ],
    }),
  );
  return engineWithRuns(state, ["demo.smoke", "demo.regression"]);
}

export function engineRunNames(state: HarnessEngineState): string[] {
  return state.runs.map((run) => `${run.sequence}:${run.suite}`);
}

export function engineSuites(state: HarnessEngineState): SuiteSpec[] {
  return Object.values(state.suites).sort((left, right) =>
    left.id.localeCompare(right.id),
  );
}

export function engineRunList(state: HarnessEngineState): HarnessRun[] {
  return [...state.runs];
}

export function goldenEntriesOf(state: HarnessEngineState) {
  return goldenEntries(state.golden);
}

export function dispatchMany(
  state: HarnessEngineState,
  route: string,
  payloads: readonly unknown[],
): { state: HarnessEngineState; replies: HarnessReply[] } {
  return dispatchAll(
    state,
    payloads.map((payload) => ({ route, payload })),
  );
}

export function runAllSuites(state: HarnessEngineState): {
  state: HarnessEngineState;
  runs: HarnessRun[];
} {
  const suiteIds = engineSuites(state).map((suite) => suite.id);
  let current = state;
  const runs: HarnessRun[] = [];
  for (const id of suiteIds) {
    const outcome = dispatchRoute(current, ROUTE_SUITE_RUN, { id });
    current = outcome.state;
    const data = replyData<HarnessRun>(outcome.reply);
    if (data) runs.push(data);
  }
  return { state: current, runs };
}

export function suiteRunFrom(state: HarnessEngineState, id: string) {
  return dispatchRoute(state, ROUTE_SUITE_RUN, { id });
}

export function propertyRunFrom(state: HarnessEngineState, name: string) {
  return dispatchRoute(state, ROUTE_PROPERTY_RUN, { name });
}

export function reportText(state: HarnessEngineState): string {
  return renderReport(combinedReport(state), ReportFormat.TEXT);
}

export function combinedSummary(state: HarnessEngineState) {
  return summarizeReport(combinedReport(state));
}

export function nextRunSequence(state: HarnessEngineState): number {
  return state.runCounter + 1;
}

export function latestRun(state: HarnessEngineState): HarnessRun | null {
  return state.runs.length === 0 ? null : state.runs[state.runs.length - 1];
}

export function engineSeed(state: HarnessEngineState): number {
  return state.seed;
}

export function totalRunTicks(state: HarnessEngineState): number {
  return state.runs.reduce((total, run) => total + runTicks(run), 0);
}

export function describeReply(reply: HarnessReply): string {
  if (replyOk(reply)) {
    return `${reply.status} ${canonicalJson(replyData(reply))}`;
  }
  const error = replyError(reply);
  return `${reply.status} ${error?.code ?? "error"}: ${error?.message ?? ""}`;
}

export function replyToWire(reply: HarnessReply): JsonRecord {
  return reply.body as unknown as JsonRecord;
}

export function runAllSuitesReport(state: HarnessEngineState): TestReport {
  const outcome = runAllSuites(state);
  return combinedReport(outcome.state);
}
