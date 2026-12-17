/**
 * Workbench state: a pure reducer plus a zustand vanilla store.
 *
 * `applyOrchestratorAction` is the single source of truth for transitions and
 * stays framework free, which keeps it directly testable under node:test. The
 * store wraps it with zustand so React components can subscribe to slices
 * without prop drilling. Selection, hover and filters are volatile; the
 * playbook, the active trace and the run history are the durable core.
 */

import { createStore, type StoreApi } from "zustand/vanilla";

import { buildDag, type DagIndex } from "./dag";
import {
  layoutPlaybook,
  type LayoutDirection,
  type PlaybookLayout,
} from "./layout";
import { filterSteps } from "./trace";
import {
  StepStatus,
  WorkbenchTab,
  isWorkbenchTab,
  parseStepStatus,
  type ExecutionTrace,
  type Playbook,
  type RunRecord,
  type StepSpec,
  type StepTrace,
} from "./types";

export interface OrchestratorCore {
  readonly playbook: Playbook | null;
  readonly selectedStepId: string | null;
  readonly hoveredStepId: string | null;
  readonly statusFilter: StepStatus | "all";
  readonly trace: ExecutionTrace | null;
  readonly runs: readonly RunRecord[];
  readonly selectedRunId: string | null;
  readonly direction: LayoutDirection;
  readonly tab: WorkbenchTab;
  readonly revision: number;
}

export type OrchestratorAction =
  | { readonly type: "playbook/set"; readonly playbook: Playbook | null }
  | { readonly type: "step/select"; readonly id: string | null }
  | { readonly type: "step/hover"; readonly id: string | null }
  | { readonly type: "trace/filter"; readonly status: StepStatus | "all" }
  | { readonly type: "trace/set"; readonly trace: ExecutionTrace | null }
  | { readonly type: "run/record"; readonly record: RunRecord }
  | { readonly type: "run/select"; readonly runId: string | null }
  | { readonly type: "layout/direction"; readonly direction: LayoutDirection }
  | { readonly type: "tab/set"; readonly tab: WorkbenchTab }
  | { readonly type: "state/reset" };

export interface OrchestratorStore extends OrchestratorCore {
  readonly dispatch: (action: OrchestratorAction) => void;
}

export function initialOrchestratorCore(
  playbook: Playbook | null = null,
): OrchestratorCore {
  return {
    playbook,
    selectedStepId: null,
    hoveredStepId: null,
    statusFilter: "all",
    trace: null,
    runs: [],
    selectedRunId: null,
    direction: "vertical",
    tab: WorkbenchTab.GRAPH,
    revision: 0,
  };
}

function hasStep(playbook: Playbook | null, id: string | null): boolean {
  return (
    playbook !== null &&
    id !== null &&
    playbook.steps.some((step) => step.id === id)
  );
}

function withRevision(
  core: OrchestratorCore,
  patch: Partial<OrchestratorCore>,
): OrchestratorCore {
  return { ...core, ...patch, revision: core.revision + 1 };
}

export function applyOrchestratorAction(
  core: OrchestratorCore,
  action: OrchestratorAction,
): OrchestratorCore {
  switch (action.type) {
    case "playbook/set": {
      const playbook = action.playbook;
      const selection = hasStep(playbook, core.selectedStepId)
        ? core.selectedStepId
        : null;
      return withRevision(core, {
        playbook,
        selectedStepId: selection,
        hoveredStepId: null,
        trace: null,
        runs: [],
        selectedRunId: null,
        statusFilter: "all",
      });
    }
    case "step/select": {
      if (action.id !== null && !hasStep(core.playbook, action.id)) return core;
      if (action.id === core.selectedStepId) return core;
      return withRevision(core, { selectedStepId: action.id });
    }
    case "step/hover": {
      if (action.id !== null && !hasStep(core.playbook, action.id)) return core;
      if (action.id === core.hoveredStepId) return core;
      return { ...core, hoveredStepId: action.id };
    }
    case "trace/filter": {
      const status =
        action.status === "all" ? "all" : parseStepStatus(action.status);
      if (status === core.statusFilter) return core;
      return { ...core, statusFilter: status };
    }
    case "trace/set": {
      const trace = action.trace;
      return withRevision(core, {
        trace,
        selectedRunId:
          trace === null
            ? null
            : (core.runs.find((record) => record.runId === trace.runId)
                ?.runId ?? core.selectedRunId),
      });
    }
    case "run/record": {
      const record = action.record;
      const existing = core.runs.filter(
        (entry) => entry.runId !== record.runId,
      );
      const runs = [...existing, record].sort(
        (left, right) => left.sequence - right.sequence,
      );
      return withRevision(core, {
        runs,
        selectedRunId: record.runId,
        trace: record.trace ?? core.trace,
      });
    }
    case "run/select": {
      if (action.runId === null) {
        return withRevision(core, { selectedRunId: null, trace: null });
      }
      const record = core.runs.find((entry) => entry.runId === action.runId);
      if (record === undefined) return core;
      return withRevision(core, {
        selectedRunId: record.runId,
        trace: record.trace,
      });
    }
    case "layout/direction": {
      if (
        action.direction !== "vertical" &&
        action.direction !== "horizontal"
      ) {
        return core;
      }
      if (action.direction === core.direction) return core;
      return { ...core, direction: action.direction };
    }
    case "tab/set": {
      if (!isWorkbenchTab(action.tab) || action.tab === core.tab) return core;
      return { ...core, tab: action.tab };
    }
    case "state/reset":
      return initialOrchestratorCore();
    default: {
      const exhaustive: never = action;
      return exhaustive;
    }
  }
}

export function createOrchestratorStore(
  playbook: Playbook | null = null,
): StoreApi<OrchestratorStore> {
  return createStore<OrchestratorStore>((set) => ({
    ...initialOrchestratorCore(playbook),
    dispatch: (action: OrchestratorAction) =>
      set((state) => ({ ...applyOrchestratorAction(state, action) })),
  }));
}

export function selectDag(state: OrchestratorCore): DagIndex {
  return buildDag(state.playbook?.steps ?? []);
}

export function selectLayout(state: OrchestratorCore): PlaybookLayout {
  return layoutPlaybook(selectDag(state), state.playbook?.id ?? "", {
    direction: state.direction,
  });
}

export function selectSelectedStep(state: OrchestratorCore): StepSpec | null {
  if (state.playbook === null || state.selectedStepId === null) return null;
  return (
    state.playbook.steps.find((step) => step.id === state.selectedStepId) ??
    null
  );
}

export function selectVisibleTraceSteps(state: OrchestratorCore): StepTrace[] {
  if (state.trace === null) return [];
  return filterSteps(state.trace, state.statusFilter);
}

export function selectStepStatuses(
  state: OrchestratorCore,
): Record<string, StepStatus> {
  if (state.trace === null) return {};
  return Object.fromEntries(
    state.trace.steps.map((step) => [step.stepId, step.status]),
  );
}

export function selectRun(state: OrchestratorCore): RunRecord | null {
  if (state.selectedRunId === null) return null;
  return (
    state.runs.find((record) => record.runId === state.selectedRunId) ?? null
  );
}

export function selectCanRun(state: OrchestratorCore): boolean {
  return state.playbook !== null && state.playbook.steps.length > 0;
}

export function selectStepTrace(
  state: OrchestratorCore,
  stepId: string,
): StepTrace | null {
  return state.trace?.steps.find((step) => step.stepId === stepId) ?? null;
}

export function actionLabel(action: OrchestratorAction): string {
  switch (action.type) {
    case "playbook/set":
      return action.playbook === null
        ? "Clear playbook"
        : `Load ${action.playbook.id}`;
    case "step/select":
      return action.id === null ? "Clear selection" : `Select ${action.id}`;
    case "trace/filter":
      return `Filter ${action.status}`;
    case "run/record":
      return `Record ${action.record.runId}`;
    case "tab/set":
      return `Open ${action.tab}`;
    default:
      return action.type;
  }
}
