/**
 * Toolbar for history, autosave, focus mode and the diff gutter.
 *
 * Every control is a native button or select with a visible label, so the
 * toolbar works with keyboard navigation and screen readers out of the box.
 */

import type { ReactElement } from "react";

export interface EditorToolbarProps {
  canUndo: boolean;
  canRedo: boolean;
  focusMode: boolean;
  diffMode: boolean;
  saved: boolean;
  status: string;
  snapshots: readonly number[];
  onUndo: () => void;
  onRedo: () => void;
  onToggleFocus: () => void;
  onToggleDiff: () => void;
  onSave: () => void;
  onRestore: (revision: number) => void;
}

export function EditorToolbar({
  canUndo,
  canRedo,
  focusMode,
  diffMode,
  saved,
  status,
  snapshots,
  onUndo,
  onRedo,
  onToggleFocus,
  onToggleDiff,
  onSave,
  onRestore,
}: EditorToolbarProps): ReactElement {
  return (
    <div className="editor-toolbar" role="toolbar" aria-label="Editor controls">
      <div className="editor-toolbar-group">
        <button
          type="button"
          className="editor-button"
          onClick={onUndo}
          disabled={!canUndo}
          aria-label="Undo"
        >
          Undo
        </button>
        <button
          type="button"
          className="editor-button"
          onClick={onRedo}
          disabled={!canRedo}
          aria-label="Redo"
        >
          Redo
        </button>
      </div>
      <div className="editor-toolbar-group">
        <button
          type="button"
          className="editor-button"
          onClick={onToggleFocus}
          aria-pressed={focusMode}
          aria-label="Toggle focus mode"
        >
          Focus
        </button>
        <button
          type="button"
          className="editor-button"
          onClick={onToggleDiff}
          aria-pressed={diffMode}
          aria-label="Toggle diff gutter"
        >
          Diff
        </button>
      </div>
      <div className="editor-toolbar-group">
        <button
          type="button"
          className="editor-button"
          onClick={onSave}
          aria-label="Save snapshot"
        >
          {saved ? "Saved" : "Save"}
        </button>
        <label className="editor-restore">
          <span>Snapshot</span>
          <select
            className="editor-restore-select"
            value=""
            disabled={snapshots.length === 0}
            onChange={(event) => {
              const revision = Number.parseInt(event.target.value, 10);
              if (Number.isInteger(revision)) onRestore(revision);
            }}
          >
            <option value="">Restore...</option>
            {snapshots.map((revision) => (
              <option key={revision} value={revision}>
                Revision {revision}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p className="editor-toolbar-status" role="status" aria-live="polite">
        {status}
      </p>
    </div>
  );
}
