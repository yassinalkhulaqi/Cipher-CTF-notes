/**
 * Query composer: text input, live clause preview, history and suggestions.
 *
 * The input is a labelled search box inside a `role="search"` form. History is
 * reachable from the keyboard (ArrowUp/ArrowDown while the field is empty) and
 * from a list of buttons; suggestions render as a listbox the input points at
 * with `aria-controls`. Structural query problems are announced through
 * `aria-describedby` instead of blocking typing.
 */

import { useMemo, useRef, useState, type KeyboardEvent } from "react";

import { parseQueryDraft, querySummary } from "./query";
import { SearchStatus, type FacetKind } from "./types";

export interface SearchConsoleProps {
  readonly query: string;
  readonly status?: SearchStatus;
  readonly history?: readonly string[];
  readonly suggestions?: readonly string[];
  readonly activeFacets?: readonly { kind: FacetKind; value: string }[];
  readonly disabled?: boolean;
  readonly onQueryChange: (query: string) => void;
  readonly onSubmit: (query: string) => void;
  readonly onClear?: () => void;
  readonly onHistorySelect?: (query: string) => void;
  readonly onSuggestionSelect?: (term: string) => void;
  readonly onFacetRemove?: (kind: FacetKind, value: string) => void;
}

export function SearchConsole({
  query,
  status = SearchStatus.IDLE,
  history = [],
  suggestions = [],
  activeFacets = [],
  disabled = false,
  onQueryChange,
  onSubmit,
  onClear,
  onHistorySelect,
  onSuggestionSelect,
  onFacetRemove,
}: SearchConsoleProps): JSX.Element {
  const inputRef = useRef<HTMLInputElement>(null);
  const [historyIndex, setHistoryIndex] = useState(-1);
  const draft = useMemo(() => parseQueryDraft(query), [query]);
  const summary = useMemo(() => querySummary(query), [query]);
  const issueText = draft.issues.map((issue) => issue.message).join("; ");
  const busy = status === SearchStatus.LOADING;

  const handleKeyDown = (event: KeyboardEvent<HTMLInputElement>): void => {
    if (event.key === "Escape") {
      event.preventDefault();
      onClear?.();
      setHistoryIndex(-1);
      return;
    }
    if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
    if (history.length === 0 || query.trim()) return;
    event.preventDefault();
    const direction = event.key === "ArrowUp" ? 1 : -1;
    const next = Math.min(
      history.length - 1,
      Math.max(-1, historyIndex + direction),
    );
    setHistoryIndex(next);
    if (next >= 0) onHistorySelect?.(history[next] ?? "");
  };

  return (
    <section className="si-console" aria-label="Search console">
      <form
        role="search"
        className="si-console__form"
        onSubmit={(event) => {
          event.preventDefault();
          onSubmit(query);
          setHistoryIndex(-1);
        }}
      >
        <label className="si-console__label" htmlFor="si-query-input">
          Search the vault
        </label>
        <div className="si-console__row">
          <input
            ref={inputRef}
            id="si-query-input"
            className="si-console__input"
            type="search"
            value={query}
            placeholder='sql AND (title:xss OR "prepared statements") web*'
            autoComplete="off"
            spellCheck={false}
            disabled={disabled}
            aria-describedby="si-query-help si-query-issues"
            aria-controls="si-suggestions"
            aria-keyshortcuts="Enter Escape"
            onChange={(event) => onQueryChange(event.target.value)}
            onKeyDown={handleKeyDown}
          />
          <button
            type="submit"
            className="si-button si-button--primary"
            disabled={disabled || busy}
            aria-busy={busy}
          >
            {busy ? "Searching…" : "Search"}
          </button>
          <button
            type="button"
            className="si-button"
            onClick={() => {
              onClear?.();
              inputRef.current?.focus();
            }}
            disabled={disabled || (!query && history.length === 0)}
          >
            Clear
          </button>
        </div>
        <p id="si-query-help" className="si-console__hint">
          Operators: <code>AND</code> <code>OR</code> <code>NOT</code> ·{" "}
          <code>"phrase"</code> · <code>term*</code> · <code>title:term</code>
        </p>
        {issueText ? (
          <p id="si-query-issues" className="si-console__issue" role="alert">
            {issueText}
          </p>
        ) : (
          <p id="si-query-issues" className="si-console__hint">
            {summary.clauseCount} clause{summary.clauseCount === 1 ? "" : "s"}
            {summary.negated ? ` · ${summary.negated} negated` : ""}
          </p>
        )}
      </form>

      {activeFacets.length > 0 ? (
        <div className="si-console__chips" aria-label="Active facet filters">
          {activeFacets.map((facet) => (
            <button
              key={`${facet.kind}:${facet.value}`}
              type="button"
              className="si-chip si-chip--active"
              onClick={() => onFacetRemove?.(facet.kind, facet.value)}
              aria-label={`Remove ${facet.kind} filter ${facet.value}`}
            >
              {facet.kind === "tag" ? "tag" : "field"}:{facet.value}
              <span aria-hidden="true"> ×</span>
            </button>
          ))}
        </div>
      ) : null}

      {suggestions.length > 0 ? (
        <div className="si-console__suggestions">
          <span id="si-suggestions-label" className="si-console__hint">
            Did you mean
          </span>
          <ul
            id="si-suggestions"
            className="si-list"
            aria-labelledby="si-suggestions-label"
          >
            {suggestions.map((term) => (
              <li key={term}>
                <button
                  type="button"
                  className="si-link"
                  onClick={() => onSuggestionSelect?.(term)}
                >
                  {term}
                </button>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {history.length > 0 ? (
        <div className="si-console__history">
          <span className="si-console__hint">Recent queries</span>
          <ul className="si-list si-list--inline" aria-label="Search history">
            {history.map((entry, index) => (
              <li key={`${entry}-${index}`}>
                <button
                  type="button"
                  className="si-chip"
                  onClick={() => onHistorySelect?.(entry)}
                >
                  {entry}
                </button>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}
