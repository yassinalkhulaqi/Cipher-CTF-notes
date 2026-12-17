/**
 * Diff gutter: a compact, readable list of block changes next to the editor.
 */

import type { ReactElement } from "react";

import { countsOf, summaryOf, type DocumentDiff } from "./diff";
import { ChangeKind } from "./types";

export interface DiffGutterProps {
  diff: DocumentDiff;
  visible?: boolean;
}

const GLYPHS: Record<ChangeKind, string> = {
  [ChangeKind.ADDED]: "+",
  [ChangeKind.REMOVED]: "-",
  [ChangeKind.CHANGED]: "~",
  [ChangeKind.MOVED]: ">",
};

const LABELS: Record<ChangeKind, string> = {
  [ChangeKind.ADDED]: "Added",
  [ChangeKind.REMOVED]: "Removed",
  [ChangeKind.CHANGED]: "Changed",
  [ChangeKind.MOVED]: "Moved",
};

export function DiffGutter({
  diff,
  visible = true,
}: DiffGutterProps): ReactElement | null {
  if (!visible) return null;
  const counts = countsOf(diff);
  return (
    <aside className="editor-gutter" aria-label="Document changes">
      <h2 className="editor-gutter-title">Changes</h2>
      <p className="editor-gutter-summary">{summaryOf(diff)}</p>
      <ul className="editor-gutter-counts" aria-label="Change counts">
        {(Object.keys(counts) as ChangeKind[]).map((kind) => (
          <li key={kind} className={`editor-gutter-count is-${kind}`}>
            <span aria-hidden="true">{GLYPHS[kind]}</span> {counts[kind]}{" "}
            {LABELS[kind].toLowerCase()}
          </li>
        ))}
      </ul>
      <ol className="editor-gutter-list" aria-label="Changed blocks">
        {diff.changes.length === 0 ? (
          <li className="editor-gutter-empty">
            No changes since the last snapshot
          </li>
        ) : (
          diff.changes.map((change, index) => (
            <li
              key={`${change.blockId}-${index}`}
              className={`editor-gutter-change is-${change.kind}`}
              aria-label={`${LABELS[change.kind]} block ${change.blockId}`}
            >
              <span className="editor-gutter-glyph" aria-hidden="true">
                {GLYPHS[change.kind]}
              </span>
              <span className="editor-gutter-id">{change.blockId}</span>
              {change.fields.length > 0 ? (
                <span className="editor-gutter-fields">
                  {change.fields.join(", ")}
                </span>
              ) : null}
            </li>
          ))
        )}
      </ol>
    </aside>
  );
}
