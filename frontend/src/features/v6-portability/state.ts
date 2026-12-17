/**
 * Portability state: a pure reducer plus a zustand vanilla store.
 *
 * `reducePortability` is the single source of truth for transitions and is
 * framework free, which keeps it testable under node:test. The store wraps it
 * so React components subscribe to slices without prop drilling. Every action
 * bumps a monotonic `revision`, mirroring the v6 search console.
 */

import { createStore, type StoreApi } from "zustand/vanilla";

import {
  buildPlan,
  diffManifest,
  pendingConflicts,
  resolveAll,
  resolveEntry,
} from "./archive";
import {
  INITIAL_WIZARD,
  advance,
  canAdvance,
  canRetreat,
  retreat,
  type WizardState,
} from "./wizard";
import {
  DEFAULT_RESTORE_POLICY,
  TransferStatus,
  WizardStep,
  type Archive,
  type ImportResult,
  type LocalDocument,
  type ResolutionStrategy,
  type RestorePlan,
} from "./types";

export interface PortabilityCore extends WizardState {
  readonly archive: Archive | null;
  readonly result: ImportResult | null;
  readonly revision: number;
}

export type PortabilityAction =
  | {
      readonly type: "archive/loaded";
      readonly archive: Archive;
      readonly local: readonly LocalDocument[];
    }
  | { readonly type: "archive/failed"; readonly message: string }
  | {
      readonly type: "plan/resolved";
      readonly path: string;
      readonly strategy: ResolutionStrategy;
      readonly targetPath?: string;
    }
  | { readonly type: "plan/resolve-all"; readonly strategy: ResolutionStrategy }
  | { readonly type: "wizard/advance" }
  | { readonly type: "wizard/back" }
  | { readonly type: "apply/started" }
  | { readonly type: "apply/progress"; readonly progress: number }
  | { readonly type: "apply/succeeded"; readonly result: ImportResult }
  | { readonly type: "apply/failed"; readonly message: string }
  | { readonly type: "wizard/reset" };

export const initialPortabilityCore: PortabilityCore = {
  ...INITIAL_WIZARD,
  archive: null,
  result: null,
  revision: 0,
};

function withRevision(
  state: PortabilityCore,
  patch: Partial<PortabilityCore>,
): PortabilityCore {
  return { ...state, ...patch, revision: state.revision + 1 };
}

/** Apply one action to the core state. */
export function reducePortability(
  state: PortabilityCore,
  action: PortabilityAction,
): PortabilityCore {
  switch (action.type) {
    case "archive/loaded": {
      const plan = buildPlan(
        diffManifest(action.local, action.archive.manifest),
        state.plan?.policy ?? DEFAULT_RESTORE_POLICY,
        action.archive.manifest.schema,
      );
      return withRevision(state, {
        archive: action.archive,
        plan,
        status: TransferStatus.READY,
        error: "",
        result: null,
        progress: 0,
      });
    }
    case "archive/failed":
      return withRevision(state, {
        status: TransferStatus.ERROR,
        error: action.message,
      });
    case "plan/resolved": {
      if (state.plan === null) return state;
      const plan = resolveEntry(
        state.plan,
        action.path,
        action.strategy,
        action.targetPath,
      );
      return withRevision(state, { plan });
    }
    case "plan/resolve-all": {
      if (state.plan === null) return state;
      return withRevision(state, {
        plan: resolveAll(state.plan, action.strategy),
      });
    }
    case "wizard/advance": {
      const next = advance(state);
      if (next === state) return state;
      const step = next.step;
      const status =
        step === WizardStep.CONFIRM && state.status === TransferStatus.READY
          ? TransferStatus.READY
          : state.status;
      return withRevision(state, { step, status });
    }
    case "wizard/back": {
      const next = retreat(state);
      if (next === state) return state;
      return withRevision(state, { step: next.step });
    }
    case "apply/started":
      return withRevision(state, {
        status: TransferStatus.APPLYING,
        progress: 0,
        error: "",
      });
    case "apply/progress":
      return withRevision(state, {
        progress: Math.min(100, Math.max(0, Math.round(action.progress))),
      });
    case "apply/succeeded":
      return withRevision(state, {
        status: TransferStatus.DONE,
        step: WizardStep.DONE,
        result: action.result,
        progress: 100,
        error: "",
      });
    case "apply/failed":
      return withRevision(state, {
        status: TransferStatus.ERROR,
        error: action.message,
      });
    case "wizard/reset":
      return {
        ...initialPortabilityCore,
        revision: state.revision + 1,
      };
  }
}

export interface PortabilityStore extends PortabilityCore {
  readonly dispatch: (action: PortabilityAction) => void;
}

/** Create a zustand vanilla store backed by the reducer. */
export function createPortabilityStore(
  initial: Partial<PortabilityCore> = {},
): StoreApi<PortabilityStore> {
  return createStore<PortabilityStore>((set) => ({
    ...initialPortabilityCore,
    ...initial,
    dispatch: (action: PortabilityAction) =>
      set((state) => ({ ...reducePortability(state, action) })),
  }));
}

export function selectPlan(state: PortabilityCore): RestorePlan | null {
  return state.plan;
}

export function selectStep(state: PortabilityCore): WizardStep {
  return state.step;
}

export function selectStatus(state: PortabilityCore): TransferStatus {
  return state.status;
}

export function selectArchive(state: PortabilityCore): Archive | null {
  return state.archive;
}

export function selectPendingCount(state: PortabilityCore): number {
  return state.plan === null ? 0 : pendingConflicts(state.plan).length;
}

export function selectCanAdvance(state: PortabilityCore): boolean {
  return canAdvance(state);
}

export function selectCanRetreat(state: PortabilityCore): boolean {
  return canRetreat(state);
}
