import { useRef, type KeyboardEvent } from "react";

import type { HarnessRun, SuiteSpec } from "./runner";
import { runStatus, suiteDeclaredTicks } from "./runner";
import { CaseStatus, statusLabel } from "./types";

export interface SuiteTreeProps {
  suites: readonly SuiteSpec[];
  runs: readonly HarnessRun[];
  selectedSuite: string | null;
  onSelect: (id: string) => void;
}

function lastStatus(
  runs: readonly HarnessRun[],
  suiteId: string,
): CaseStatus | null {
  for (let index = runs.length - 1; index >= 0; index -= 1) {
    if (runs[index].suite === suiteId) {
      return runStatus(runs[index]);
    }
  }
  return null;
}

export function SuiteTree({
  suites,
  runs,
  selectedSuite,
  onSelect,
}: SuiteTreeProps) {
  const itemRefs = useRef(new Map<string, HTMLLIElement>());
  const ids = suites.map((suite) => suite.id);
  const activeIndex = Math.max(
    0,
    ids.findIndex((id) => id === selectedSuite),
  );

  const focusAndSelect = (index: number) => {
    const id = ids[index];
    if (id === undefined) return;
    onSelect(id);
    itemRefs.current.get(id)?.focus();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLUListElement>) => {
    if (ids.length === 0) return;
    switch (event.key) {
      case "ArrowDown":
        event.preventDefault();
        focusAndSelect(Math.min(ids.length - 1, activeIndex + 1));
        break;
      case "ArrowUp":
        event.preventDefault();
        focusAndSelect(Math.max(0, activeIndex - 1));
        break;
      case "Home":
        event.preventDefault();
        focusAndSelect(0);
        break;
      case "End":
        event.preventDefault();
        focusAndSelect(ids.length - 1);
        break;
      case "Enter":
      case " ":
        event.preventDefault();
        if (selectedSuite !== null) onSelect(selectedSuite);
        break;
      default:
        break;
    }
  };

  return (
    <section className="v6h-tree" aria-labelledby="v6h-tree-title">
      <header className="v6h-tree__header">
        <h3 id="v6h-tree-title" className="v6h-tree__title">
          Suites
        </h3>
        <span
          className="v6h-tree__count"
          aria-label={`${suites.length} suites`}
        >
          {suites.length}
        </span>
      </header>
      {suites.length === 0 ? (
        <p className="v6h-empty">No suites are registered.</p>
      ) : (
        <ul
          role="tree"
          aria-label="Test suites"
          className="v6h-tree__list"
          onKeyDown={handleKeyDown}
        >
          {suites.map((suite) => {
            const status = lastStatus(runs, suite.id);
            const selected = suite.id === selectedSuite;
            return (
              <li
                key={suite.id}
                ref={(element) => {
                  if (element === null) {
                    itemRefs.current.delete(suite.id);
                  } else {
                    itemRefs.current.set(suite.id, element);
                  }
                }}
                role="treeitem"
                aria-selected={selected}
                aria-level={1}
                tabIndex={selected ? 0 : -1}
                className={`v6h-tree__item${selected ? " v6h-tree__item--selected" : ""}`}
                onClick={() => onSelect(suite.id)}
              >
                <span className="v6h-tree__name">{suite.name}</span>
                <span className="v6h-tree__meta">
                  {suite.cases.length} cases · {suiteDeclaredTicks(suite)} ticks
                </span>
                {status === null ? (
                  <span className="v6h-badge v6h-badge--idle">not run</span>
                ) : (
                  <span className={`v6h-badge v6h-badge--${status}`}>
                    {statusLabel(status)}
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
