import { create } from "zustand";

import {
  ROUTE_GOLDEN_CHECK,
  ROUTE_GOLDEN_UPDATE,
  ROUTE_SNAPSHOT_APPROVE,
  ROUTE_SUITE_RUN,
  combinedReport,
  createDemoHarnessEngine,
  dispatchRoute,
  replyData,
  type HarnessEngineState,
} from "./api";
import {
  CaseStatus,
  findCase,
  parseReportFormat,
  type CaseResult,
  type ReportFormat,
  type TestReport,
} from "./types";
import { runOk, type HarnessRun } from "./runner";

export type StatusFilter = CaseStatus | "all";

export interface StatusMessage {
  text: string;
  tone: "info" | "success" | "warning" | "error";
  sequence: number;
}

export interface HarnessUiState {
  engine: HarnessEngineState;
  selectedSuite: string | null;
  selectedCase: string | null;
  filter: StatusFilter;
  format: ReportFormat;
  status: StatusMessage;
  sequence: number;
  runSuite: (id: string) => void;
  runAll: () => void;
  selectSuite: (id: string | null) => void;
  selectCase: (id: string | null) => void;
  setFilter: (filter: StatusFilter) => void;
  setFormat: (format: ReportFormat | string) => void;
  approveSnapshot: (path: string) => void;
  updateGolden: (path: string, value: unknown) => void;
  checkGolden: (path: string, value: unknown) => void;
  reset: () => void;
}

export const STATUS_FILTERS: readonly StatusFilter[] = [
  "all",
  CaseStatus.PASSED,
  CaseStatus.FAILED,
  CaseStatus.SKIPPED,
  CaseStatus.ERROR,
];

export function filterLabel(filter: StatusFilter): string {
  return filter === "all"
    ? "All"
    : filter.charAt(0).toUpperCase() + filter.slice(1);
}

export function filterCases(
  cases: readonly CaseResult[],
  filter: StatusFilter,
): CaseResult[] {
  return filter === "all"
    ? [...cases]
    : cases.filter((entry) => entry.status === filter);
}

export function nextSelection(
  ids: readonly string[],
  current: string | null,
  delta: number,
): string | null {
  if (ids.length === 0) return null;
  const index = current === null ? -1 : ids.indexOf(current);
  const base = index < 0 ? (delta > 0 ? -1 : 0) : index;
  const next = Math.min(ids.length - 1, Math.max(0, base + delta));
  return ids[next];
}

export function casesForRun(run: HarnessRun | null): CaseResult[] {
  if (run === null) return [];
  return run.report.suites.flatMap((suite) => suite.cases);
}

function latestRunOf(engine: HarnessEngineState): HarnessRun | null {
  return engine.runs.length === 0 ? null : engine.runs[engine.runs.length - 1];
}

function withSequence(
  state: HarnessUiState,
  text: string,
  tone: StatusMessage["tone"],
): Partial<HarnessUiState> {
  const sequence = state.sequence + 1;
  return { sequence, status: { text, tone, sequence } };
}

export const useHarnessStore = create<HarnessUiState>()((set, get) => ({
  engine: createDemoHarnessEngine(),
  selectedSuite: "demo.smoke",
  selectedCase: null,
  filter: "all",
  format: "text",
  status: { text: "Harness ready", tone: "info", sequence: 0 },
  sequence: 0,
  runSuite: (id: string) => {
    const state = get();
    const outcome = dispatchRoute(state.engine, ROUTE_SUITE_RUN, { id });
    const run = replyData<HarnessRun>(outcome.reply);
    const cases = casesForRun(run);
    const firstFailure = cases.find(
      (entry) =>
        entry.status === CaseStatus.FAILED || entry.status === CaseStatus.ERROR,
    );
    set({
      engine: outcome.state,
      selectedSuite: id,
      selectedCase: firstFailure?.id ?? cases[0]?.id ?? null,
      ...withSequence(
        state,
        run === null
          ? `Suite ${id} could not run`
          : `Ran ${id}: ${run.records.length} cases`,
        run !== null && runOk(run) ? "success" : "warning",
      ),
    });
  },
  runAll: () => {
    const state = get();
    const ids = Object.keys(state.engine.suites).sort();
    let engine = state.engine;
    for (const id of ids) {
      engine = dispatchRoute(engine, ROUTE_SUITE_RUN, { id }).state;
    }
    const run = latestRunOf(engine);
    set({
      engine,
      selectedSuite: run?.suite ?? state.selectedSuite,
      selectedCase: casesForRun(run)[0]?.id ?? null,
      ...withSequence(state, `Ran ${ids.length} suites`, "success"),
    });
  },
  selectSuite: (id: string | null) => {
    set({ selectedSuite: id });
  },
  selectCase: (id: string | null) => {
    set({ selectedCase: id });
  },
  setFilter: (filter: StatusFilter) => {
    set({ filter });
  },
  setFormat: (format: ReportFormat | string) => {
    set({ format: parseReportFormat(format) });
  },
  approveSnapshot: (path: string) => {
    const state = get();
    const outcome = dispatchRoute(state.engine, ROUTE_SNAPSHOT_APPROVE, {
      path,
    });
    set({
      engine: outcome.state,
      ...withSequence(state, `Approved snapshot ${path}`, "success"),
    });
  },
  updateGolden: (path: string, value: unknown) => {
    const state = get();
    const outcome = dispatchRoute(state.engine, ROUTE_GOLDEN_UPDATE, {
      path,
      value,
    });
    set({
      engine: outcome.state,
      ...withSequence(state, `Updated golden ${path}`, "success"),
    });
  },
  checkGolden: (path: string, value: unknown) => {
    const state = get();
    const outcome = dispatchRoute(state.engine, ROUTE_GOLDEN_CHECK, {
      path,
      value,
    });
    set({
      engine: outcome.state,
      ...withSequence(state, `Checked golden ${path}`, "info"),
    });
  },
  reset: () => {
    const state = get();
    set({
      engine: createDemoHarnessEngine(),
      selectedSuite: "demo.smoke",
      selectedCase: null,
      filter: "all",
      format: "text",
      ...withSequence(state, "Harness reset", "info"),
    });
  },
}));

export function selectReport(state: HarnessUiState): TestReport {
  return combinedReport(state.engine);
}

export function selectVisibleCases(state: HarnessUiState): CaseResult[] {
  const run = latestRunOf(state.engine);
  return filterCases(casesForRun(run), state.filter);
}

export function selectCaseResult(state: HarnessUiState): CaseResult | null {
  return state.selectedCase === null
    ? null
    : findCase(combinedReport(state.engine), state.selectedCase);
}
