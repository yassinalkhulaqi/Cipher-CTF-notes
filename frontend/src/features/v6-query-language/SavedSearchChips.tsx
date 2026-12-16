/**
 * Saved-search chips with apply, pin and delete affordances.
 */

import type { SavedSearch } from "./types";

export interface SavedSearchChipsProps {
  readonly searches: readonly SavedSearch[];
  readonly activeId?: number | null;
  readonly onApply: (saved: SavedSearch) => void;
  readonly onTogglePin: (saved: SavedSearch) => void;
  readonly onDelete: (saved: SavedSearch) => void;
  readonly emptyLabel?: string;
}

export function SavedSearchChips({
  searches,
  activeId = null,
  onApply,
  onTogglePin,
  onDelete,
  emptyLabel = "No saved searches yet.",
}: SavedSearchChipsProps) {
  return (
    <section className="ql-saved" aria-label="Saved searches">
      <header className="ql-section-header">
        <h3>Saved searches</h3>
        <span className="ql-muted">{searches.length}</span>
      </header>
      {searches.length === 0 ? (
        <p className="ql-empty">{emptyLabel}</p>
      ) : (
        <ul className="ql-chips">
          {searches.map((saved) => (
            <li
              key={saved.id}
              className={saved.pinned ? "ql-chip ql-chip-pinned" : "ql-chip"}
            >
              <button
                type="button"
                className="ql-chip-apply"
                aria-pressed={saved.id === activeId}
                title={saved.query}
                onClick={() => onApply(saved)}
              >
                {saved.name}
              </button>
              <button
                type="button"
                className="ql-chip-action"
                aria-pressed={saved.pinned}
                aria-label={
                  saved.pinned ? `Unpin ${saved.name}` : `Pin ${saved.name}`
                }
                onClick={() => onTogglePin(saved)}
              >
                {saved.pinned ? "Pinned" : "Pin"}
              </button>
              <button
                type="button"
                className="ql-chip-action ql-chip-delete"
                aria-label={`Delete ${saved.name}`}
                onClick={() => onDelete(saved)}
              >
                Delete
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
