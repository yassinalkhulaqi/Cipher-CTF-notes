/**
 * Backup history: the checkpoint timeline with restore actions.
 *
 * Checkpoints are ordered newest-first and each entry exposes its sequence,
 * entry count and shortened digests. The digest is also available in full via
 * the title attribute for copy/paste, while the visible text stays scannable.
 */

import { useId } from "react";

import { shortDigest, type CheckpointRecord } from "./types";
import { formatVector } from "./vectors";

export interface BackupHistoryProps {
  readonly checkpoints: readonly CheckpointRecord[];
  readonly onRestore: (checkpointId: string) => void;
}

export function BackupHistory({
  checkpoints,
  onRestore,
}: BackupHistoryProps): JSX.Element {
  const titleId = useId();
  return (
    <section className="sb-panel" aria-labelledby={titleId}>
      <h3 className="sb-panel__title" id={titleId}>
        Backup history
      </h3>
      {checkpoints.length === 0 ? (
        <p className="sb-empty">No backups captured yet.</p>
      ) : (
        <ol className="sb-backups" reversed>
          {checkpoints.map((checkpoint) => (
            <li key={checkpoint.checkpointId} className="sb-backup">
              <div className="sb-backup__main">
                <span className="sb-backup__id">{checkpoint.checkpointId}</span>
                <span className="sb-backup__label">
                  {checkpoint.label || "unnamed snapshot"}
                </span>
              </div>
              <dl className="sb-backup__facts">
                <div>
                  <dt>Sequence</dt>
                  <dd>{checkpoint.sequence}</dd>
                </div>
                <div>
                  <dt>Entries</dt>
                  <dd>{checkpoint.entryCount}</dd>
                </div>
                <div>
                  <dt>Vector</dt>
                  <dd>{formatVector(checkpoint.vector)}</dd>
                </div>
                <div>
                  <dt>State digest</dt>
                  <dd title={checkpoint.stateDigest}>
                    <code>{shortDigest(checkpoint.stateDigest, 10)}</code>
                  </dd>
                </div>
              </dl>
              <button
                type="button"
                className="sb-button sb-button--quiet"
                onClick={() => onRestore(checkpoint.checkpointId)}
              >
                Restore
              </button>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
