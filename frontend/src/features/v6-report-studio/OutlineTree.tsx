/**
 * Accessible outline tree for report sections.
 *
 * Implements the WAI-ARIA tree pattern: a single roving tab stop, arrow-key
 * navigation between visible rows, Right/Left to expand, collapse or move
 * between levels, Enter/Space to select, and Home/End jumps.
 */

import { useEffect, useRef, useState, type KeyboardEvent } from "react";

import {
  buildOutline,
  flattenOutline,
  type FlatOutlineEntry,
  type OutlineNode,
} from "./outline";
import type { ReportDocument } from "./types";

export interface OutlineTreeProps {
  readonly document: ReportDocument;
  readonly selectedId: string | null;
  readonly expanded: readonly string[];
  readonly onSelect: (sectionId: string) => void;
  readonly onToggle: (sectionId: string) => void;
  readonly onExpandAll: () => void;
  readonly onMove: (sectionId: string, delta: number) => void;
}

function visibleEntries(
  document: ReportDocument,
  expanded: readonly string[],
): FlatOutlineEntry[] {
  return flattenOutline(buildOutline(document), new Set(expanded));
}

export function OutlineTree({
  document,
  selectedId,
  expanded,
  onSelect,
  onToggle,
  onExpandAll,
  onMove,
}: OutlineTreeProps): JSX.Element {
  const entries = visibleEntries(document, expanded);
  const [focusIndex, setFocusIndex] = useState(0);
  const rowRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const boundedIndex = Math.min(focusIndex, Math.max(0, entries.length - 1));

  useEffect(() => {
    rowRefs.current[boundedIndex]?.focus({ preventScroll: false });
  }, [boundedIndex]);

  const parentIndex = (index: number): number => {
    const depth = entries[index]?.depth ?? 0;
    for (let cursor = index - 1; cursor >= 0; cursor -= 1) {
      if (entries[cursor].depth < depth) return cursor;
    }
    return index;
  };

  const handleKeyDown = (
    event: KeyboardEvent<HTMLUListElement>,
    index: number,
  ): void => {
    const entry = entries[index];
    switch (event.key) {
      case "ArrowDown":
        event.preventDefault();
        setFocusIndex(Math.min(entries.length - 1, index + 1));
        break;
      case "ArrowUp":
        event.preventDefault();
        setFocusIndex(Math.max(0, index - 1));
        break;
      case "Home":
        event.preventDefault();
        setFocusIndex(0);
        break;
      case "End":
        event.preventDefault();
        setFocusIndex(entries.length - 1);
        break;
      case "ArrowRight":
        event.preventDefault();
        if (entry.hasChildren && !entry.expanded) {
          onToggle(entry.sectionId);
        } else if (entry.hasChildren) {
          setFocusIndex(Math.min(entries.length - 1, index + 1));
        }
        break;
      case "ArrowLeft":
        event.preventDefault();
        if (entry.expanded && entry.hasChildren) {
          onToggle(entry.sectionId);
        } else {
          setFocusIndex(parentIndex(index));
        }
        break;
      case "Enter":
      case " ":
        event.preventDefault();
        onSelect(entry.sectionId);
        break;
      default:
        break;
    }
  };

  return (
    <section className="rs-outline" aria-label="Report outline">
      <header className="rs-panel-header">
        <h2>Outline</h2>
        <button
          type="button"
          className="rs-button rs-button--ghost"
          onClick={onExpandAll}
        >
          Expand all
        </button>
      </header>
      {entries.length === 0 ? (
        <p className="rs-muted">No sections yet.</p>
      ) : (
        <ul
          className="rs-tree"
          role="tree"
          aria-label="Sections"
          onKeyDown={(event) => handleKeyDown(event, boundedIndex)}
        >
          {entries.map((entry, index) => (
            <li
              key={entry.sectionId}
              role="treeitem"
              aria-level={entry.depth + 1}
              aria-selected={entry.sectionId === selectedId}
              aria-expanded={entry.hasChildren ? entry.expanded : undefined}
              className="rs-tree-item"
              onFocus={() => setFocusIndex(index)}
            >
              <div
                className={`rs-tree-row${entry.sectionId === selectedId ? " is-selected" : ""}`}
                style={{ paddingInlineStart: `${8 + entry.depth * 16}px` }}
              >
                {entry.hasChildren ? (
                  <button
                    type="button"
                    className="rs-tree-toggle"
                    aria-label={`${entry.expanded ? "Collapse" : "Expand"} ${entry.title}`}
                    tabIndex={-1}
                    onClick={() => onToggle(entry.sectionId)}
                  >
                    <span aria-hidden="true">{entry.expanded ? "▾" : "▸"}</span>
                  </button>
                ) : (
                  <span
                    className="rs-tree-toggle rs-tree-toggle--empty"
                    aria-hidden="true"
                  >
                    •
                  </span>
                )}
                <button
                  ref={(node) => {
                    rowRefs.current[index] = node;
                  }}
                  type="button"
                  className="rs-tree-label"
                  tabIndex={index === boundedIndex ? 0 : -1}
                  onClick={() => onSelect(entry.sectionId)}
                >
                  <span className="rs-tree-title">{entry.title}</span>
                  <span className="rs-tree-meta">
                    {entry.appendix ? "appendix · " : ""}
                    {entry.blockCount} blocks
                  </span>
                </button>
                <span className="rs-tree-actions">
                  <button
                    type="button"
                    className="rs-icon-button"
                    aria-label={`Move ${entry.title} up`}
                    tabIndex={-1}
                    disabled={entry.appendix}
                    onClick={() => onMove(entry.sectionId, -1)}
                  >
                    ↑
                  </button>
                  <button
                    type="button"
                    className="rs-icon-button"
                    aria-label={`Move ${entry.title} down`}
                    tabIndex={-1}
                    disabled={entry.appendix}
                    onClick={() => onMove(entry.sectionId, 1)}
                  >
                    ↓
                  </button>
                </span>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function outlineTitles(nodes: readonly OutlineNode[]): string[] {
  return nodes.flatMap((node) => [node.title, ...outlineTitles(node.children)]);
}
