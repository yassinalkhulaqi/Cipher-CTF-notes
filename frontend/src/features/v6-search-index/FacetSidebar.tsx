/**
 * Facet sidebar: tag and field buckets with counts and toggle buttons.
 *
 * Each bucket is a pressed-state button (`aria-pressed`) inside a labelled
 * group, so keyboard users can filter without a pointer. Selected values are
 * summarized at the top with a single clear action.
 */

import { facetShare, groupFacets, isFacetSelected } from "./facets";
import {
  FacetKind,
  facetSelectionCount,
  facetSelectionIsEmpty,
  type Facet,
  type FacetSelection,
} from "./types";

export interface FacetSidebarProps {
  readonly facets: readonly Facet[];
  readonly selection: FacetSelection;
  readonly onToggle: (kind: FacetKind, value: string) => void;
  readonly onClear: (kind?: FacetKind) => void;
  readonly busy?: boolean;
}

export function FacetSidebar({
  facets,
  selection,
  onToggle,
  onClear,
  busy = false,
}: FacetSidebarProps): JSX.Element {
  const groups = groupFacets(facets);
  const selectedCount = facetSelectionCount(selection);
  return (
    <aside className="si-facets" aria-label="Facets">
      <header className="si-facets__header">
        <h3 className="si-facets__title">Refine</h3>
        <button
          type="button"
          className="si-link"
          onClick={() => onClear()}
          disabled={busy || facetSelectionIsEmpty(selection)}
        >
          Clear{selectedCount > 0 ? ` (${selectedCount})` : ""}
        </button>
      </header>
      {groups.length === 0 ? (
        <p className="si-empty si-empty--small">
          No facets for this result set.
        </p>
      ) : (
        groups.map((group) => (
          <section
            key={group.kind}
            className="si-facets__group"
            aria-labelledby={`si-facet-${group.kind}`}
          >
            <h4 id={`si-facet-${group.kind}`} className="si-facets__heading">
              {group.label}
              <span className="si-facets__total">{group.total}</span>
            </h4>
            <ul className="si-facets__list">
              {group.values.map((value) => {
                const active = isFacetSelected(
                  selection,
                  group.kind,
                  value.value,
                );
                const share = facetShare(value, group.total);
                return (
                  <li key={value.value}>
                    <button
                      type="button"
                      className={`si-facet${active ? " si-facet--active" : ""}`}
                      aria-pressed={active}
                      disabled={busy}
                      onClick={() => onToggle(group.kind, value.value)}
                    >
                      <span className="si-facet__label">{value.value}</span>
                      <span className="si-facet__count">{value.count}</span>
                      <span className="si-facet__bar" aria-hidden="true">
                        <span
                          style={{ width: `${Math.round(share * 100)}%` }}
                        />
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
            {selection[group.kind].length > 0 ? (
              <button
                type="button"
                className="si-link si-link--small"
                onClick={() => onClear(group.kind)}
              >
                Clear {group.label.toLowerCase()}
              </button>
            ) : null}
          </section>
        ))
      )}
    </aside>
  );
}
