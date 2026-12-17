/**
 * Invocation history list.
 *
 * Shows the ordered invocation log with status tones and an optional
 * latest-per-command view. Selection is delegated to the caller.
 */

import { useMemo, useState } from "react";

import { dedupeHistory, describeHistory } from "./history";
import { InvocationStatus, MAX_HISTORY, type InvocationRecord } from "./types";

export interface HistoryListProps {
  readonly records: readonly InvocationRecord[];
  readonly onSelect?: (record: InvocationRecord) => void;
  readonly emptyLabel?: string;
  readonly title?: string;
}

const STATUS_TONE: Readonly<Record<InvocationStatus, string>> = {
  ok: "success",
  failed: "error",
  denied: "warning",
  cancelled: "muted",
};

export function HistoryList({
  records,
  onSelect,
  emptyLabel = "No commands have been run yet.",
  title = "Recent commands",
}: HistoryListProps): JSX.Element {
  const [uniqueOnly, setUniqueOnly] = useState(false);
  const visible = useMemo(
    () => (uniqueOnly ? dedupeHistory(records) : records),
    [records, uniqueOnly],
  );
  const toggleId = "v6-cc-history-unique";

  return (
    <section className="v6-cc-history" aria-label={title}>
      <header className="v6-cc-history__header">
        <h2 className="v6-cc-history__title">{title}</h2>
        <p className="v6-cc-history__summary" role="status">
          {describeHistory(records)}
        </p>
        <label className="v6-cc-history__toggle" htmlFor={toggleId}>
          <input
            id={toggleId}
            type="checkbox"
            checked={uniqueOnly}
            onChange={(event) => setUniqueOnly(event.target.checked)}
          />
          Latest per command
        </label>
      </header>

      {visible.length === 0 ? (
        <p className="v6-cc-history__empty">{emptyLabel}</p>
      ) : (
        <ol className="v6-cc-history__list" aria-label={title}>
          {visible.map((record) => (
            <li
              key={`${record.sequence}-${record.commandId}`}
              className="v6-cc-history__item"
              data-v6-status={record.status}
            >
              <button
                type="button"
                className="v6-cc-history__button"
                onClick={() => onSelect?.(record)}
                disabled={onSelect === undefined}
              >
                <span
                  className="v6-cc-history__badge"
                  data-v6-tone={STATUS_TONE[record.status]}
                >
                  {record.status}
                </span>
                <span className="v6-cc-history__command">
                  {record.commandId}
                </span>
                <span className="v6-cc-history__sequence">
                  #{record.sequence}
                </span>
                {record.macro.length > 0 && (
                  <span className="v6-cc-history__macro">
                    via {record.macro}
                  </span>
                )}
                <span className="v6-cc-history__source">{record.source}</span>
              </button>
            </li>
          ))}
        </ol>
      )}

      {records.length > MAX_HISTORY && (
        <p className="v6-cc-history__warning" role="alert">
          History exceeds the retention window and should be compacted.
        </p>
      )}
    </section>
  );
}

export default HistoryList;
