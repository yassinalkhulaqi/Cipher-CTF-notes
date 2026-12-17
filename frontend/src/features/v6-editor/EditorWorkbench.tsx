/**
 * Composed editor workbench: toolbar, block picker, surface and diff gutter.
 *
 * The component is store-connected; every child receives plain props so the
 * pieces stay independently renderable.
 */

import type { ReactElement } from "react";

import { BlockPicker } from "./BlockPicker";
import { DiffGutter } from "./DiffGutter";
import { EditorSurface } from "./EditorSurface";
import { EditorToolbar } from "./EditorToolbar";
import { canRedo, canUndo, documentIsSaved, useEditorStore } from "./state";
import { BlockKind, OperationKind } from "./types";

export function EditorWorkbench(): ReactElement {
  const state = useEditorStore();
  const active =
    state.document.blocks.find((block) => block.id === state.activeBlockId) ??
    state.document.blocks[0];
  return (
    <div className={`editor-workbench${state.focusMode ? " is-focus" : ""}`}>
      <header className="editor-header">
        <h1 className="editor-title">Block editor</h1>
        <p className="editor-subtitle">
          Markdown-native blocks with history, diffing and autosave snapshots.
        </p>
      </header>
      <EditorToolbar
        canUndo={canUndo(state)}
        canRedo={canRedo(state)}
        focusMode={state.focusMode}
        diffMode={state.diffMode}
        saved={documentIsSaved(state)}
        status={state.status}
        snapshots={state.snapshots.map((snapshot) => snapshot.revision)}
        onUndo={() => state.dispatch({ type: "history/undo" })}
        onRedo={() => state.dispatch({ type: "history/redo" })}
        onToggleFocus={() => state.dispatch({ type: "focus/toggle" })}
        onToggleDiff={() => state.dispatch({ type: "diff/toggle" })}
        onSave={() =>
          state.dispatch({ type: "snapshot/save", label: "manual" })
        }
        onRestore={(revision) =>
          state.dispatch({ type: "snapshot/restore", revision })
        }
      />
      <div className="editor-layout">
        <main className="editor-main">
          <BlockPicker
            kind={active?.kind ?? BlockKind.PARAGRAPH}
            disabled={active === undefined}
            onChange={(kind) => {
              if (!active) return;
              state.dispatch({
                type: "operation/apply",
                operation: {
                  kind: OperationKind.TRANSFORM,
                  blockId: active.id,
                  targetKind: kind,
                },
                label: `transform:${kind}`,
              });
            }}
          />
          <EditorSurface />
        </main>
        <DiffGutter diff={state.diff} visible={state.diffMode} />
      </div>
    </div>
  );
}
