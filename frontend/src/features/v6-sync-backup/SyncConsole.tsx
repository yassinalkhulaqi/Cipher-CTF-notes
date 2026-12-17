/**
 * Sync console layout: replica switcher, catch-up plan, conflict cards,
 * pending changes and the backup timeline.
 *
 * The component is controlled: all state arrives through `core` and every
 * interaction leaves through a callback. That keeps it renderable in tests and
 * in the shell without a store, while `SyncConsolePanel` wires the zustand
 * store for production use.
 */

import { useId } from "react";

import { BackupHistory } from "./BackupHistory";
import { ConflictCard } from "./ConflictCard";
import { PendingChanges } from "./PendingChanges";
import { ReplicaList } from "./ReplicaList";
import {
  selectBackupTimeline,
  selectConflictPreview,
  selectDivergedReplicas,
  selectOpenConflicts,
  selectPendingChanges,
  selectSelectedConflict,
  selectSelectedReplica,
  type SyncConsoleCore,
} from "./state";
import { SyncStatus, type ResolutionStrategy } from "./types";
import { formatVector } from "./vectors";

export interface SyncConsoleProps {
  readonly core: SyncConsoleCore;
  readonly onSelectReplica: (replica: string) => void;
  readonly onSelectConflict: (conflictId: string) => void;
  readonly onStrategyChange: (strategy: ResolutionStrategy) => void;
  readonly onResolve: (
    conflictId: string,
    strategy: ResolutionStrategy,
  ) => void;
  readonly onPull: (replica: string) => void;
  readonly onCheckpoint: (replica: string) => void;
  readonly onRestore: (checkpointId: string) => void;
}

export function SyncConsole({
  core,
  onSelectReplica,
  onSelectConflict,
  onStrategyChange,
  onResolve,
  onPull,
  onCheckpoint,
  onRestore,
}: SyncConsoleProps): JSX.Element {
  const summaryTitle = useId();
  const conflictsTitle = useId();
  const selected = selectSelectedReplica(core);
  const pending = selectPendingChanges(core);
  const openConflicts = selectOpenConflicts(core);
  const selectedConflict = selectSelectedConflict(core);
  const preview = selectConflictPreview(core);
  const timeline = selectBackupTimeline(core);
  const diverged = selectDivergedReplicas(core);
  const busy = core.status === SyncStatus.LOADING;

  return (
    <div
      className="sb-console"
      role="region"
      aria-label="Sync and backup console"
    >
      <header className="sb-console__header">
        <div>
          <h2 className="sb-console__title">Sync console</h2>
          <p className="sb-console__subtitle">
            Local-first convergence between notebook replicas.
          </p>
        </div>
        <div className="sb-actions">
          <button
            type="button"
            className="sb-button"
            disabled={selected === null || busy}
            onClick={() => {
              if (selected !== null) onPull(selected.replica);
            }}
          >
            Pull pending
          </button>
          <button
            type="button"
            className="sb-button sb-button--quiet"
            disabled={selected === null}
            onClick={() => {
              if (selected !== null) onCheckpoint(selected.replica);
            }}
          >
            Create backup
          </button>
        </div>
      </header>

      {core.error ? (
        <p className="sb-error" role="alert">
          {core.error}
        </p>
      ) : null}

      <div className="sb-grid">
        <ReplicaList
          replicas={core.replicas}
          selected={core.selectedReplica}
          onSelect={onSelectReplica}
        />

        <section className="sb-panel" aria-labelledby={summaryTitle}>
          <h3 className="sb-panel__title" id={summaryTitle}>
            Replica state
          </h3>
          {selected === null ? (
            <p className="sb-empty">Select a replica to inspect it.</p>
          ) : (
            <>
              <dl className="sb-facts">
                <div>
                  <dt>Replica</dt>
                  <dd>{selected.replica}</dd>
                </div>
                <div>
                  <dt>Vector</dt>
                  <dd>{formatVector(selected.vector)}</dd>
                </div>
                <div>
                  <dt>Lamport clock</dt>
                  <dd>{selected.clock}</dd>
                </div>
                <div>
                  <dt>Entities</dt>
                  <dd>
                    {selected.entities} live · {selected.tombstones} deleted
                  </dd>
                </div>
                <div>
                  <dt>Pending</dt>
                  <dd>{selected.pending}</dd>
                </div>
                <div>
                  <dt>Open conflicts</dt>
                  <dd>{selected.openConflicts}</dd>
                </div>
              </dl>
              {core.plan === null ? null : (
                <div className="sb-plan" role="status">
                  <h4 className="sb-plan__title">Catch-up plan</h4>
                  <p>
                    {core.plan.count} change
                    {core.plan.count === 1 ? "" : "s"} from{" "}
                    <code>{formatVector(core.plan.fromVector)}</code> to{" "}
                    <code>{formatVector(core.plan.toVector)}</code>
                  </p>
                  {core.plan.needsCheckpoint ? (
                    <p className="sb-warning">
                      Restore backup {core.plan.checkpointId} before pulling.
                    </p>
                  ) : null}
                </div>
              )}
              {core.report === null ? null : (
                <p className="sb-hint" role="status">
                  Last sync moved {core.report.transferred} change
                  {core.report.transferred === 1 ? "" : "s"} and resolved{" "}
                  {core.report.resolved} conflict
                  {core.report.resolved === 1 ? "" : "s"}.
                </p>
              )}
            </>
          )}
          {diverged.length > 0 ? (
            <p className="sb-warning" role="status">
              {diverged.length} replica
              {diverged.length === 1 ? "" : "s"} holding open conflicts.
            </p>
          ) : null}
        </section>

        <PendingChanges changes={pending} />

        <section className="sb-panel" aria-labelledby={conflictsTitle}>
          <h3 className="sb-panel__title" id={conflictsTitle}>
            Conflicts ({openConflicts.length})
          </h3>
          {openConflicts.length === 0 ? (
            <p className="sb-empty">No concurrent edits need a decision.</p>
          ) : (
            <div className="sb-conflict-list" role="list">
              {openConflicts.map((conflict) => (
                <div role="listitem" key={conflict.conflictId}>
                  <div
                    className={
                      conflict.conflictId === core.selectedConflict
                        ? "sb-conflict-wrap sb-conflict-wrap--active"
                        : "sb-conflict-wrap"
                    }
                  >
                    <button
                      type="button"
                      className="sb-conflict__select"
                      aria-pressed={
                        conflict.conflictId === core.selectedConflict
                      }
                      onClick={() => onSelectConflict(conflict.conflictId)}
                    >
                      Inspect {conflict.entityId}
                    </button>
                    {conflict.conflictId === core.selectedConflict ||
                    conflict.conflictId === selectedConflict?.conflictId ? (
                      <ConflictCard
                        conflict={conflict}
                        strategy={core.strategy}
                        preview={preview}
                        onStrategyChange={onStrategyChange}
                        onResolve={onResolve}
                      />
                    ) : null}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        <BackupHistory checkpoints={timeline} onRestore={onRestore} />
      </div>
    </div>
  );
}
