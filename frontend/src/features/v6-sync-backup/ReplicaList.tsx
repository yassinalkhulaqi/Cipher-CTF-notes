/**
 * Replica switcher: a list of toggle buttons with vector and pending badges.
 *
 * Each entry is a native button (`aria-pressed` marks the active replica) so
 * Enter and Space work for free; ArrowUp/ArrowDown move the selection while
 * focus stays on the list. Badges carry explicit aria-labels because "3" alone
 * means nothing to a screen reader.
 */

import { useId, type KeyboardEvent } from "react";

import { formatVector } from "./vectors";
import { ResolutionStrategy, type ReplicaSummary } from "./types";

export interface ReplicaListProps {
  readonly replicas: readonly ReplicaSummary[];
  readonly selected: string;
  readonly onSelect: (replica: string) => void;
}

export function ReplicaList({
  replicas,
  selected,
  onSelect,
}: ReplicaListProps): JSX.Element {
  const titleId = useId();
  const move = (
    event: KeyboardEvent<HTMLButtonElement>,
    index: number,
  ): void => {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    if (replicas.length === 0) return;
    event.preventDefault();
    const offset = event.key === "ArrowDown" ? 1 : -1;
    const next = replicas[(index + offset + replicas.length) % replicas.length];
    if (next !== undefined) onSelect(next.replica);
  };
  return (
    <section className="sb-panel" aria-labelledby={titleId}>
      <h3 className="sb-panel__title" id={titleId}>
        Replicas
      </h3>
      {replicas.length === 0 ? (
        <p className="sb-empty">No replicas registered yet.</p>
      ) : (
        <ul className="sb-replica-list" role="list">
          {replicas.map((replica, index) => {
            const active = replica.replica === selected;
            return (
              <li key={replica.replica}>
                <button
                  type="button"
                  className="sb-replica"
                  aria-pressed={active}
                  onClick={() => onSelect(replica.replica)}
                  onKeyDown={(event) => move(event, index)}
                >
                  <span className="sb-replica__name">{replica.replica}</span>
                  <span className="sb-replica__vector">
                    {formatVector(replica.vector)}
                  </span>
                  <span className="sb-replica__badges">
                    <span
                      className="sb-badge"
                      aria-label={`${replica.pending} pending changes`}
                    >
                      {replica.pending} pending
                    </span>
                    {replica.openConflicts > 0 ? (
                      <span
                        className="sb-badge sb-badge--warn"
                        aria-label={`${replica.openConflicts} open conflicts`}
                      >
                        {replica.openConflicts} conflicts
                      </span>
                    ) : null}
                    {replica.strategy !==
                    ResolutionStrategy.LAMPORT_LAST_WRITER ? (
                      <span className="sb-badge sb-badge--muted">
                        {replica.strategy.replace(/_/g, " ")}
                      </span>
                    ) : null}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
