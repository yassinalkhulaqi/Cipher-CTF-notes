/**
 * Pending change table for the selected replica.
 *
 * The table has a caption and scoped headers; each change renders its causal
 * context as a readable vector instead of a raw blob. Rows that can be acted on
 * expose a button so the whole table stays keyboard navigable.
 */

import { useId } from "react";

import { ChangeKind, shortDigest, type ChangeEntry } from "./types";
import { formatVector } from "./vectors";

export interface PendingChangesProps {
  readonly changes: readonly ChangeEntry[];
  readonly onSelect?: (change: ChangeEntry) => void;
}

export function PendingChanges({
  changes,
  onSelect,
}: PendingChangesProps): JSX.Element {
  const captionId = useId();
  return (
    <section className="sb-panel" aria-labelledby={captionId}>
      <h3 className="sb-panel__title" id={captionId}>
        Pending changes
      </h3>
      {changes.length === 0 ? (
        <p className="sb-empty">This replica has nothing to pull.</p>
      ) : (
        <div className="sb-table-wrap">
          <table className="sb-table">
            <caption className="sb-visually-hidden">
              Changes not yet applied by the selected replica
            </caption>
            <thead>
              <tr>
                <th scope="col">Change</th>
                <th scope="col">Entity</th>
                <th scope="col">Kind</th>
                <th scope="col">Clock</th>
                <th scope="col">Revision</th>
                <th scope="col">Digest</th>
                {onSelect === undefined ? null : (
                  <th scope="col">
                    <span className="sb-visually-hidden">Actions</span>
                  </th>
                )}
              </tr>
            </thead>
            <tbody>
              {changes.map((change) => (
                <tr key={change.changeId}>
                  <th scope="row" className="sb-table__id">
                    {change.changeId}
                  </th>
                  <td>{change.entityId}</td>
                  <td>
                    <span
                      className={
                        change.kind === ChangeKind.DELETE
                          ? "sb-tag sb-tag--danger"
                          : "sb-tag"
                      }
                    >
                      {change.kind}
                    </span>
                  </td>
                  <td>{change.lamport}</td>
                  <td className="sb-table__vector">
                    {formatVector(change.revision)}
                  </td>
                  <td title={change.digest}>
                    <code>{shortDigest(change.digest, 10)}</code>
                  </td>
                  {onSelect === undefined ? null : (
                    <td>
                      <button
                        type="button"
                        className="sb-button sb-button--quiet"
                        onClick={() => onSelect(change)}
                      >
                        Inspect
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
