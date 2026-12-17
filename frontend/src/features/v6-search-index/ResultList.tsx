/**
 * Ranked result list with keyboard navigation and safe highlighted snippets.
 *
 * The list implements the listbox pattern: one option per hit, roving
 * `aria-selected`, ArrowUp/ArrowDown/Home/End movement and Enter to open. Each
 * row shows the rank, score, matched terms, tag chips and the snippet rendered
 * from backend-provided ranges.
 */

import { useEffect, useRef, type KeyboardEvent } from "react";

import { HighlightedText } from "./HighlightedText";
import { snippetPlainText } from "./highlight";
import { rankedHits, type RankedHit } from "./results";
import { formatScore, type SearchHit, type SearchResult } from "./types";

export interface ResultListProps {
  readonly result: SearchResult | null;
  readonly hits: readonly SearchHit[];
  readonly selectedId?: string | null;
  readonly emptyLabel?: string;
  readonly onSelect?: (id: string) => void;
  readonly onOpen?: (hit: SearchHit) => void;
  readonly onMove?: (delta: number) => void;
}

export function ResultList({
  result,
  hits,
  selectedId = null,
  emptyLabel = "No documents match this query yet.",
  onSelect,
  onOpen,
  onMove,
}: ResultListProps): JSX.Element {
  const listRef = useRef<HTMLOListElement>(null);
  const rows: readonly RankedHit[] = rankedHits(hits);

  useEffect(() => {
    if (!selectedId || !listRef.current) return;
    const row = listRef.current.querySelector<HTMLElement>(
      `[data-doc-id="${selectedId}"]`,
    );
    row?.scrollIntoView?.({ block: "nearest" });
  }, [selectedId]);

  const handleKeyDown = (event: KeyboardEvent<HTMLOListElement>): void => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      onMove?.(event.key === "ArrowDown" ? 1 : -1);
      return;
    }
    if (event.key === "Home" || event.key === "End") {
      event.preventDefault();
      onMove?.(event.key === "Home" ? -hits.length : hits.length);
      return;
    }
    if (event.key === "Enter" && selectedId) {
      const hit = hits.find((entry) => entry.docId === selectedId);
      if (hit) onOpen?.(hit);
    }
  };

  if (hits.length === 0) {
    return (
      <section className="si-results" aria-label="Search results">
        <p className="si-empty" role="status">
          {result && result.total > 0
            ? "Every result is hidden by the active facet filters."
            : emptyLabel}
        </p>
      </section>
    );
  }

  return (
    <section className="si-results" aria-label="Search results">
      <header className="si-results__header">
        <h3 className="si-results__title">Results</h3>
        <span className="si-results__count" role="status">
          {hits.length} of {result?.total ?? hits.length} shown
        </span>
      </header>
      <ol
        ref={listRef}
        className="si-results__list"
        role="listbox"
        aria-label="Ranked results"
        aria-activedescendant={selectedId ? `si-hit-${selectedId}` : undefined}
        tabIndex={0}
        onKeyDown={handleKeyDown}
      >
        {rows.map(({ hit, rank, share, scoreDelta }) => {
          const selected = hit.docId === selectedId;
          return (
            <li
              key={hit.docId}
              id={`si-hit-${hit.docId}`}
              role="option"
              aria-selected={selected}
              data-doc-id={hit.docId}
              className={`si-hit${selected ? " si-hit--selected" : ""}`}
              onClick={() => onSelect?.(hit.docId)}
              onDoubleClick={() => onOpen?.(hit)}
            >
              <div className="si-hit__head">
                <span className="si-hit__rank" aria-hidden="true">
                  #{rank}
                </span>
                <button
                  type="button"
                  className="si-hit__title"
                  onClick={() => onOpen?.(hit)}
                  tabIndex={-1}
                >
                  {hit.title || hit.docId}
                </button>
                <span className="si-hit__score" title="Relevance score">
                  {formatScore(hit.score)}
                  {rank > 1 && scoreDelta >= 0 ? (
                    <span
                      className="si-hit__delta"
                      aria-label="score gap to previous"
                    >
                      {" "}
                      −{formatScore(scoreDelta)}
                    </span>
                  ) : null}
                </span>
              </div>
              <p className="si-hit__snippet">
                <HighlightedText
                  text={snippetPlainText(hit.snippet)}
                  spans={hit.snippet.spans}
                />
              </p>
              <div className="si-hit__meta">
                <span className="si-hit__id">{hit.docId}</span>
                <span className="si-hit__revision">rev {hit.revision}</span>
                {hit.tags.map((tag) => (
                  <span key={tag} className="si-tag">
                    {tag}
                  </span>
                ))}
                {hit.fields.map((fieldName) => (
                  <span key={fieldName} className="si-tag si-tag--field">
                    {fieldName}
                  </span>
                ))}
              </div>
              <div className="si-hit__meter" aria-hidden="true">
                <span style={{ width: `${Math.round(share * 100)}%` }} />
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
