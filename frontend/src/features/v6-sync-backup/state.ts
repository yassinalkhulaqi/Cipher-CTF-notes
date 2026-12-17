/**
 * Sync console state: a pure reducer plus a zustand vanilla store.
 *
 * `applySyncAction` is the single source of truth for transitions and has no
 * framework dependency, which keeps it directly testable under node:test. The
 * store wraps it with zustand so React components subscribe to slices without
 * prop drilling. Loading payloads replaces whole collections; selection
 * actions never mutate them.
 */

import { createStore, type StoreApi } from "zustand/vanilla";

import {
  previewResolution,
  sortChanges,
  type ResolutionPreview,
} from "./merge";
import {
  ResolutionStrategy,
  SyncStatus,
  type CatchUpPlan,
  type ChangeEntry,
  type CheckpointRecord,
  type ConflictRecord,
  type ReplicaSummary,
  type SyncReport,
} from "./types";

export interface SyncConsoleCore {
  readonly replicas: readonly ReplicaSummary[];
  readonly changes: readonly ChangeEntry[];
  readonly conflicts: readonly ConflictRecord[];
  readonly checkpoints: readonly CheckpointRecord[];
  readonly plan: CatchUpPlan | null;
  readonly report: SyncReport | null;
  readonly selectedReplica: string;
  readonly selectedConflict: string;
  readonly strategy: ResolutionStrategy;
  readonly status: SyncStatus;
  readonly error: string;
  readonly revision: number;
}

export type SyncConsoleAction =
  | {
      readonly type: "replicas/loaded";
      readonly replicas: readonly ReplicaSummary[];
    }
  | {
      readonly type: "changes/loaded";
      readonly changes: readonly ChangeEntry[];
    }
  | {
      readonly type: "conflicts/loaded";
      readonly conflicts: readonly ConflictRecord[];
    }
  | {
      readonly type: "checkpoints/loaded";
      readonly checkpoints: readonly CheckpointRecord[];
    }
  | { readonly type: "plan/loaded"; readonly plan: CatchUpPlan | null }
  | { readonly type: "report/loaded"; readonly report: SyncReport | null }
  | { readonly type: "replica/select"; readonly replica: string }
  | { readonly type: "conflict/select"; readonly conflictId: string }
  | { readonly type: "strategy/set"; readonly strategy: ResolutionStrategy }
  | { readonly type: "status/loading" }
  | { readonly type: "status/ready" }
  | { readonly type: "status/error"; readonly message: string }
  | { readonly type: "console/reset" };

export interface SyncConsoleStore extends SyncConsoleCore {
  readonly dispatch: (action: SyncConsoleAction) => void;
}

export const initialSyncCore: SyncConsoleCore = {
  replicas: [],
  changes: [],
  conflicts: [],
  checkpoints: [],
  plan: null,
  report: null,
  selectedReplica: "",
  selectedConflict: "",
  strategy: ResolutionStrategy.LAMPORT_LAST_WRITER,
  status: SyncStatus.IDLE,
  error: "",
  revision: 0,
};

function firstOpenConflict(conflicts: readonly ConflictRecord[]): string {
  const open = conflicts.find((conflict) => conflict.status === "open");
  return open?.conflictId ?? "";
}

export function applySyncAction(
  core: SyncConsoleCore,
  action: SyncConsoleAction,
): SyncConsoleCore {
  switch (action.type) {
    case "replicas/loaded": {
      const replicas = [...action.replicas].sort((left, right) =>
        left.replica.localeCompare(right.replica),
      );
      const selected = replicas.some(
        (replica) => replica.replica === core.selectedReplica,
      )
        ? core.selectedReplica
        : (replicas[0]?.replica ?? "");
      return {
        ...core,
        replicas,
        selectedReplica: selected,
        revision: core.revision + 1,
      };
    }
    case "changes/loaded":
      return {
        ...core,
        changes: sortChanges(action.changes),
        revision: core.revision + 1,
      };
    case "conflicts/loaded": {
      const conflicts = [...action.conflicts].sort((left, right) =>
        left.conflictId.localeCompare(right.conflictId),
      );
      const selected = conflicts.some(
        (conflict) => conflict.conflictId === core.selectedConflict,
      )
        ? core.selectedConflict
        : firstOpenConflict(conflicts);
      return {
        ...core,
        conflicts,
        selectedConflict: selected,
        revision: core.revision + 1,
      };
    }
    case "checkpoints/loaded": {
      const checkpoints = [...action.checkpoints].sort((left, right) =>
        left.checkpointId.localeCompare(right.checkpointId),
      );
      return { ...core, checkpoints, revision: core.revision + 1 };
    }
    case "plan/loaded":
      return { ...core, plan: action.plan, revision: core.revision + 1 };
    case "report/loaded":
      return { ...core, report: action.report, revision: core.revision + 1 };
    case "replica/select":
      return {
        ...core,
        selectedReplica: action.replica,
        selectedConflict: "",
        plan: null,
        report: null,
        revision: core.revision + 1,
      };
    case "conflict/select":
      return {
        ...core,
        selectedConflict: action.conflictId,
        revision: core.revision + 1,
      };
    case "strategy/set":
      return {
        ...core,
        strategy: action.strategy,
        revision: core.revision + 1,
      };
    case "status/loading":
      return { ...core, status: SyncStatus.LOADING, error: "" };
    case "status/ready":
      return { ...core, status: SyncStatus.READY, error: "" };
    case "status/error":
      return { ...core, status: SyncStatus.ERROR, error: action.message };
    case "console/reset":
      return {
        ...initialSyncCore,
        replicas: core.replicas,
        revision: core.revision + 1,
      };
    default: {
      const exhaustive: never = action;
      return exhaustive;
    }
  }
}

export function createSyncConsoleStore(
  seed: Partial<SyncConsoleCore> = {},
): StoreApi<SyncConsoleStore> {
  const initial: SyncConsoleCore = { ...initialSyncCore, ...seed };
  return createStore<SyncConsoleStore>()((set) => ({
    ...initial,
    dispatch: (action: SyncConsoleAction) =>
      set((current) => applySyncAction(current, action)),
  }));
}

export function selectReplica(
  core: SyncConsoleCore,
  replicaId: string,
): ReplicaSummary | null {
  return core.replicas.find((replica) => replica.replica === replicaId) ?? null;
}

export function selectSelectedReplica(
  core: SyncConsoleCore,
): ReplicaSummary | null {
  return selectReplica(core, core.selectedReplica);
}

export function selectOpenConflicts(
  core: SyncConsoleCore,
): readonly ConflictRecord[] {
  return core.conflicts.filter((conflict) => conflict.status === "open");
}

export function selectSelectedConflict(
  core: SyncConsoleCore,
): ConflictRecord | null {
  return (
    core.conflicts.find(
      (conflict) => conflict.conflictId === core.selectedConflict,
    ) ?? null
  );
}

export function selectPendingChanges(
  core: SyncConsoleCore,
): readonly ChangeEntry[] {
  if (!core.selectedReplica) return [];
  const summary = selectReplica(core, core.selectedReplica);
  const frontier = summary?.frontier ?? {};
  return core.changes.filter((change) => {
    const applied = frontier[change.replica] ?? 0;
    return change.sequence > applied;
  });
}

export function selectConflictPreview(
  core: SyncConsoleCore,
): ResolutionPreview | null {
  const conflict = selectSelectedConflict(core);
  if (conflict === null) return null;
  const changes = core.changes.filter(
    (change) => change.entityId === conflict.entityId,
  );
  if (changes.length === 0) return null;
  return previewResolution(conflict.entityId, changes, core.strategy);
}

export function selectBackupTimeline(
  core: SyncConsoleCore,
): readonly CheckpointRecord[] {
  return [...core.checkpoints].sort((left, right) =>
    right.checkpointId.localeCompare(left.checkpointId),
  );
}

export function selectHasPending(core: SyncConsoleCore): boolean {
  return selectPendingChanges(core).length > 0;
}

export function selectDivergedReplicas(
  core: SyncConsoleCore,
): readonly ReplicaSummary[] {
  return core.replicas.filter((replica) => replica.openConflicts > 0);
}
