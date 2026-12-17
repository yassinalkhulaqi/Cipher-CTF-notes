import type { KeyboardEvent } from "react";

import { CaseStatus, statusGlyph, statusLabel, type CaseResult } from "./types";
import {
  STATUS_FILTERS,
  filterCases,
  filterLabel,
  nextSelection,
  type StatusFilter,
} from "./state";

export interface ResultExplorerProps {
  cases: readonly CaseResult[];
  filter: StatusFilter;
  selectedCase: string | null;
  onFilterChange: (filter: StatusFilter) => void;
  onSelectCase: (id: string) => void;
}

export function ResultExplorer({
  cases,
  filter,
  selectedCase,
  onFilterChange,
  onSelectCase,
}: ResultExplorerProps) {
  const filtered = filterCases(cases, filter);
  const ids = filtered.map((entry) => entry.id);

  const handleKeyDown = (event: KeyboardEvent<HTMLUListElement>) => {
    if (ids.length === 0) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const next = nextSelection(
        ids,
        selectedCase,
        event.key === "ArrowDown" ? 1 : -1,
      );
      if (next !== null) onSelectCase(next);
    }
    if (event.key === "Home" || event.key === "End") {
      event.preventDefault();
      const next = event.key === "Home" ? ids[0] : ids[ids.length - 1];
      onSelectCase(next);
    }
  };

  return (
    <section className="v6h-results" aria-labelledby="v6h-results-title">
      <header className="v6h-results__header">
        <h3 id="v6h-results-title" className="v6h-results__title">
          Results
        </h3>
        <div
          role="radiogroup"
          aria-label="Filter results by status"
          className="v6h-filters"
        >
          {STATUS_FILTERS.map((entry) => (
            <button
              key={entry}
              type="button"
              role="radio"
              aria-checked={filter === entry}
              className={`v6h-filters__button${filter === entry ? " v6h-filters__button--active" : ""}`}
              onClick={() => onFilterChange(entry)}
            >
              {filterLabel(entry)}
            </button>
          ))}
        </div>
      </header>
      {filtered.length === 0 ? (
        <p className="v6h-empty">No cases match this filter.</p>
      ) : (
        <ul
          role="listbox"
          aria-label="Case results"
          className="v6h-results__list"
          onKeyDown={handleKeyDown}
        >
          {filtered.map((entry) => {
            const selected = entry.id === selectedCase;
            return (
              <li
                key={entry.id}
                role="option"
                aria-selected={selected}
                tabIndex={selected ? 0 : -1}
                className={`v6h-results__item v6h-results__item--${entry.status}${selected ? " v6h-results__item--selected" : ""}`}
                onClick={() => onSelectCase(entry.id)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    onSelectCase(entry.id);
                  }
                }}
              >
                <span
                  className="v6h-results__glyph"
                  aria-hidden="true"
                  title={statusLabel(entry.status)}
                >
                  {statusGlyph(entry.status)}
                </span>
                <span className="v6h-results__name">{entry.name}</span>
                <span className="v6h-results__status">
                  {statusLabel(entry.status)}
                </span>
                <span className="v6h-results__ticks">{entry.ticks} ticks</span>
                {entry.failure ? (
                  <span className="v6h-results__message">
                    {entry.failure.message}
                  </span>
                ) : null}
                {entry.status === CaseStatus.PASSED ? null : (
                  <span className="v6h-sr-only">
                    {statusLabel(entry.status)} case {entry.name}
                  </span>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
