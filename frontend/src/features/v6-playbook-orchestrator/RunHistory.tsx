/**
 * Run history list: monotonic run records with status, ticks and a summary of
 * aggregate outcomes. Selecting a run restores its trace in the viewer.
 */

import { RunStatus, runStatusLabel, type RunRecord } from "./types";
import { runCounts } from "./trace";

export interface RunHistoryProps {
  readonly runs: readonly RunRecord[];
  readonly selectedRunId?: string | null;
  readonly onSelect?: (runId: string) => void;
  readonly onClear?: () => void;
  readonly ariaLabel?: string;
}

const RUN_STATUS_ORDER: readonly RunStatus[] = [
  RunStatus.SUCCEEDED,
  RunStatus.PARTIAL,
  RunStatus.FAILED,
  RunStatus.RUNNING,
];

function statusTone(status: RunStatus): string {
  switch (status) {
    case RunStatus.SUCCEEDED:
      return "success";
    case RunStatus.PARTIAL:
      return "warning";
    case RunStatus.FAILED:
      return "danger";
    default:
      return "active";
  }
}

export function RunHistory({
  runs,
  selectedRunId = null,
  onSelect,
  onClear,
  ariaLabel = "Run history",
}: RunHistoryProps): JSX.Element {
  const counts = runCounts(runs);
  const ordered = [...runs].sort(
    (left, right) => right.sequence - left.sequence,
  );
  return (
    <section className="po-history" aria-label={ariaLabel}>
      <header className="po-history__header">
        <div>
          <h3 className="po-history__title">Runs</h3>
          <p className="po-history__subtitle">
            {RUN_STATUS_ORDER.filter((status) => counts[status] > 0)
              .map((status) => `${runStatusLabel(status)}: ${counts[status]}`)
              .join(" · ") || "No runs recorded"}
          </p>
        </div>
        <button
          type="button"
          className="po-button"
          onClick={onClear}
          disabled={onClear === undefined || runs.length === 0}
        >
          Clear
        </button>
      </header>
      {ordered.length === 0 ? (
        <p className="po-history__empty" role="status">
          Executed dry runs will appear here with monotonic ids.
        </p>
      ) : (
        <ol className="po-history__list">
          {ordered.map((record) => {
            const tone = statusTone(record.status);
            const ticks = record.trace?.ticks ?? 0;
            return (
              <li key={record.runId} className="po-history__item">
                <button
                  type="button"
                  className="po-history__select"
                  aria-pressed={record.runId === selectedRunId}
                  onClick={() => onSelect?.(record.runId)}
                  disabled={onSelect === undefined}
                >
                  <span className="po-history__sequence">
                    #{record.sequence}
                  </span>
                  <span className="po-history__id">{record.runId}</span>
                  <span className={`po-badge po-badge--${tone}`}>
                    {runStatusLabel(record.status)}
                  </span>
                  <span className="po-history__ticks">{ticks} tick(s)</span>
                </button>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
