import { useId } from "react";

import { AuditEntry, AuditOutcome, formatIssue } from "./types";
import { formatAuditEntry } from "./audit";

export interface AuditLogProps {
  entries: readonly AuditEntry[];
  adapterFilter: string;
  adapterOptions: readonly string[];
  onFilterChange: (adapterId: string) => void;
  onClear?: () => void;
}

function outcomeLabel(outcome: AuditOutcome): string {
  return outcome.charAt(0).toUpperCase() + outcome.slice(1);
}

export function AuditLog({
  entries,
  adapterFilter,
  adapterOptions,
  onFilterChange,
  onClear,
}: AuditLogProps) {
  const filterId = useId();
  return (
    <section className="v6i-audit" aria-labelledby="v6i-audit-title">
      <header className="v6i-audit__header">
        <h3 id="v6i-audit-title" className="v6i-audit__title">
          Audit log
        </h3>
        <div className="v6i-audit__controls">
          <label htmlFor={filterId} className="v6i-audit__filter-label">
            Filter by adapter
          </label>
          <select
            id={filterId}
            value={adapterFilter}
            onChange={(event) => onFilterChange(event.target.value)}
          >
            <option value="">All adapters</option>
            {adapterOptions.map((adapterId) => (
              <option key={adapterId} value={adapterId}>
                {adapterId}
              </option>
            ))}
          </select>
          {onClear ? (
            <button
              type="button"
              className="v6i-button v6i-button--ghost"
              onClick={onClear}
            >
              Clear filter
            </button>
          ) : null}
        </div>
      </header>
      {entries.length === 0 ? (
        <p className="v6i-empty">No audit entries match this filter.</p>
      ) : (
        <ol className="v6i-audit__list" role="log" aria-live="polite">
          {entries.map((entry) => (
            <li
              key={entry.sequence}
              className={`v6i-audit__entry v6i-audit__entry--${entry.outcome}`}
            >
              <span className="v6i-audit__sequence" aria-hidden="true">
                #{String(entry.sequence).padStart(4, "0")}
              </span>
              <span className="v6i-audit__action">{entry.action}</span>
              <span
                className={`v6i-audit__outcome v6i-audit__outcome--${entry.outcome}`}
              >
                {outcomeLabel(entry.outcome)}
              </span>
              {entry.adapterId ? (
                <span className="v6i-audit__adapter">{entry.adapterId}</span>
              ) : null}
              {entry.commandId ? (
                <span className="v6i-audit__command">{entry.commandId}</span>
              ) : null}
              {entry.message ? (
                <span className="v6i-audit__message">{entry.message}</span>
              ) : null}
              <span className="v6i-audit__sr">{formatAuditEntry(entry)}</span>
            </li>
          ))}
        </ol>
      )}
      <p className="v6i-audit__footer">
        {entries.length} entr{entries.length === 1 ? "y" : "ies"} shown.{" "}
        {formatIssue({
          code: "audit",
          message: "entries are append-only",
          path: "",
        })}
      </p>
    </section>
  );
}
