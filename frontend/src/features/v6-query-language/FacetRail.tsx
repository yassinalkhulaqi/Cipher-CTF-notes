/**
 * Facet rail: per-field value counts rendered as an accessible checkbox group.
 */

import type { Facet } from "./types";

export interface FacetRailProps {
  readonly facets: readonly Facet[];
  readonly selected?: Readonly<Record<string, readonly string[]>>;
  readonly onToggle: (field: string, value: string) => void;
  readonly onClear?: (field?: string) => void;
  readonly title?: string;
}

export function FacetRail({
  facets,
  selected = {},
  onToggle,
  onClear,
  title = "Facets",
}: FacetRailProps) {
  const selectedCount = Object.values(selected).reduce(
    (total, values) => total + values.length,
    0,
  );
  return (
    <section className="ql-facet-rail" aria-label={title}>
      <header className="ql-section-header">
        <h3>{title}</h3>
        {selectedCount > 0 && onClear !== undefined && (
          <button type="button" className="ql-link" onClick={() => onClear()}>
            Clear all ({selectedCount})
          </button>
        )}
      </header>
      {facets.length === 0 ? (
        <p className="ql-empty">
          No facets yet. Run a query to aggregate fields.
        </p>
      ) : (
        facets.map((facet) => {
          const chosen = selected[facet.field] ?? [];
          return (
            <fieldset key={facet.field} className="ql-facet">
              <legend>
                {facet.field}
                <span className="ql-muted"> {facet.distinct} distinct</span>
              </legend>
              <ul className="ql-facet-values">
                {facet.values.map((entry) => (
                  <li key={entry.value}>
                    <label className="ql-facet-option">
                      <input
                        type="checkbox"
                        checked={chosen.includes(entry.value)}
                        onChange={() => onToggle(facet.field, entry.value)}
                      />
                      <span className="ql-facet-value">
                        {entry.value === "" ? "(empty)" : entry.value}
                      </span>
                      <span className="ql-count">{entry.count}</span>
                    </label>
                  </li>
                ))}
              </ul>
              {facet.missing > 0 && (
                <p className="ql-muted">{facet.missing} without this field</p>
              )}
              {facet.distinct > facet.values.length && (
                <p className="ql-muted">
                  Showing {facet.values.length} of {facet.distinct}
                </p>
              )}
              {chosen.length > 0 && onClear !== undefined && (
                <button
                  type="button"
                  className="ql-link"
                  onClick={() => onClear(facet.field)}
                >
                  Clear {facet.field}
                </button>
              )}
            </fieldset>
          );
        })
      )}
    </section>
  );
}
