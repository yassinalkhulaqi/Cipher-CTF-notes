/**
 * Searchable command reference browser with a keyboard-navigable list.
 */

import { useId, type KeyboardEvent } from "react";

import { CommandDetail } from "./CommandDetail";
import {
  categoriesOf,
  effectiveSelection,
  filterCommands,
  moveSelection,
  useCommandBrowser,
} from "./state";
import type { CommandSpec } from "./types";
import "./automation-cli.css";

export interface CommandBrowserProps {
  readonly specs: readonly CommandSpec[];
  readonly title?: string;
}

export function CommandBrowser({
  specs,
  title = "Command reference",
}: CommandBrowserProps) {
  const { query, category, selected, dispatch } = useCommandBrowser();
  const searchId = useId();
  const categoryId = useId();
  const listId = useId();
  const visible = filterCommands(specs, query, category);
  const active = effectiveSelection(visible, selected);
  const categories = categoriesOf(specs);

  const handleKeyDown = (event: KeyboardEvent<HTMLUListElement>) => {
    const current = active?.name ?? "";
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const delta = event.key === "ArrowDown" ? 1 : -1;
      dispatch({
        type: "select",
        name: moveSelection(visible, current, delta),
      });
    } else if (event.key === "Home") {
      event.preventDefault();
      dispatch({ type: "select", name: visible[0]?.name ?? "" });
    } else if (event.key === "End") {
      event.preventDefault();
      dispatch({
        type: "select",
        name: visible[visible.length - 1]?.name ?? "",
      });
    }
  };

  return (
    <section className="ac-browser" aria-label={title}>
      <header className="ac-browser__header">
        <h1 className="ac-browser__title">{title}</h1>
        <p className="ac-browser__count" aria-live="polite">
          {visible.length} of {specs.length} commands
        </p>
      </header>
      <div className="ac-browser__filters">
        <div className="ac-field">
          <label htmlFor={searchId}>Search commands</label>
          <input
            id={searchId}
            type="search"
            value={query}
            placeholder="name, alias, summary or category"
            onChange={(event) =>
              dispatch({ type: "query/set", query: event.target.value })
            }
          />
        </div>
        <div className="ac-field">
          <label htmlFor={categoryId}>Category</label>
          <select
            id={categoryId}
            value={category}
            onChange={(event) =>
              dispatch({ type: "category/set", category: event.target.value })
            }
          >
            <option value="">All categories</option>
            {categories.map((entry) => (
              <option key={entry} value={entry}>
                {entry}
              </option>
            ))}
          </select>
        </div>
      </div>
      <div className="ac-browser__body">
        <nav className="ac-browser__list-panel" aria-label="Commands">
          {visible.length === 0 ? (
            <p className="ac-empty">No commands match the current filters.</p>
          ) : (
            <ul
              id={listId}
              className="ac-list"
              aria-label="Command results"
              onKeyDown={handleKeyDown}
            >
              {visible.map((spec: CommandSpec) => (
                <li key={spec.name}>
                  <button
                    type="button"
                    className="ac-list__item"
                    aria-current={
                      active?.name === spec.name ? "true" : undefined
                    }
                    onClick={() =>
                      dispatch({ type: "select", name: spec.name })
                    }
                  >
                    <span className="ac-list__name">{spec.name}</span>
                    <span className="ac-list__summary">{spec.summary}</span>
                    <span className="ac-list__meta">
                      <span className="ac-badge">{spec.category}</span>
                      {spec.aliases.length > 0 && (
                        <span className="ac-list__aliases">
                          {spec.aliases.join(", ")}
                        </span>
                      )}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </nav>
        <CommandDetail spec={active} />
      </div>
    </section>
  );
}
