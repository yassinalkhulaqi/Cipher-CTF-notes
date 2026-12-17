/**
 * Store-connected sync console.
 *
 * Selection and strategy changes are local decisions, so they dispatch
 * straight into the reducer. Operations with side effects (pull, backup,
 * restore, resolve) are forwarded to the caller, which owns the client and can
 * load the response back into the store.
 */

import { useStore } from "zustand/react";
import type { StoreApi } from "zustand/vanilla";

import { SyncConsole } from "./SyncConsole";
import type { SyncConsoleStore } from "./state";
import type { ResolutionStrategy } from "./types";

export interface SyncConsolePanelProps {
  readonly store: StoreApi<SyncConsoleStore>;
  readonly onPull?: (replica: string) => void;
  readonly onCheckpoint?: (replica: string) => void;
  readonly onRestore?: (checkpointId: string) => void;
  readonly onResolve?: (
    conflictId: string,
    strategy: ResolutionStrategy,
  ) => void;
}

export function SyncConsolePanel({
  store,
  onPull,
  onCheckpoint,
  onRestore,
  onResolve,
}: SyncConsolePanelProps): JSX.Element {
  const core = useStore(store);
  const dispatch = core.dispatch;
  return (
    <SyncConsole
      core={core}
      onSelectReplica={(replica) =>
        dispatch({ type: "replica/select", replica })
      }
      onSelectConflict={(conflictId) =>
        dispatch({ type: "conflict/select", conflictId })
      }
      onStrategyChange={(strategy) =>
        dispatch({ type: "strategy/set", strategy })
      }
      onResolve={(conflictId, strategy) => onResolve?.(conflictId, strategy)}
      onPull={(replica) => onPull?.(replica)}
      onCheckpoint={(replica) => onCheckpoint?.(replica)}
      onRestore={(checkpointId) => onRestore?.(checkpointId)}
    />
  );
}
