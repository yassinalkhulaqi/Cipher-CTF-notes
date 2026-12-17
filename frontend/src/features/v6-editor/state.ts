/**
 * Pure reducer and Zustand store for the editor workbench.
 *
 * Every transition is deterministic: operations are applied locally, history is
 * a bounded list, and slash-menu navigation is derived from the registry. The
 * reducer is exported separately from the hook so node:test suites can exercise
 * it without rendering React.
 */

import { create } from "zustand";

import { diffDocuments, type DocumentDiff } from "./diff";
import { applyOperation, type BlockOperation } from "./operations";
import {
  DEFAULT_SLASH_COMMANDS,
  SlashRegistry,
  applySlashCommand,
  type SlashMatch,
} from "./slash";
import {
  MAX_HISTORY,
  MAX_SNAPSHOTS,
  clamp,
  defaultDocument,
  documentChecksum,
  type BlockDocument,
} from "./types";
import { makeSnapshot, type EditorSnapshot } from "./snapshots";

export const SLASH_RESULT_LIMIT = 8;

const slashRegistry = new SlashRegistry(DEFAULT_SLASH_COMMANDS);

export interface EditorHistoryEntry {
  label: string;
  document: BlockDocument;
}

export interface EditorState {
  document: BlockDocument;
  activeBlockId: string;
  focusMode: boolean;
  slashOpen: boolean;
  slashQuery: string;
  slashIndex: number;
  diffMode: boolean;
  diff: DocumentDiff;
  undo: EditorHistoryEntry[];
  redo: EditorHistoryEntry[];
  snapshots: EditorSnapshot[];
  status: string;
}

export type EditorAction =
  | { type: "document/set"; document: BlockDocument }
  | { type: "active/set"; id: string }
  | { type: "active/move"; delta: number }
  | { type: "focus/toggle" }
  | { type: "slash/open" }
  | { type: "slash/query"; query: string }
  | { type: "slash/move"; delta: number }
  | { type: "slash/close" }
  | { type: "slash/apply" }
  | { type: "operation/apply"; operation: BlockOperation; label?: string }
  | { type: "history/undo" }
  | { type: "history/redo" }
  | { type: "snapshot/save"; label?: string }
  | { type: "snapshot/restore"; revision: number }
  | { type: "diff/toggle" }
  | { type: "diff/set"; diff: DocumentDiff }
  | { type: "status/set"; status: string }
  | { type: "state/reset"; document?: BlockDocument };

export function initialEditorState(
  document: BlockDocument = defaultDocument(),
): EditorState {
  return {
    document,
    activeBlockId: document.blocks[0]?.id ?? "",
    focusMode: false,
    slashOpen: false,
    slashQuery: "",
    slashIndex: 0,
    diffMode: false,
    diff: { changes: [] },
    undo: [],
    redo: [],
    snapshots: [],
    status: "ready",
  };
}

export function slashMatches(query: string): SlashMatch[] {
  return slashRegistry.search(query, { limit: SLASH_RESULT_LIMIT });
}

export function activeSlashMatch(state: EditorState): SlashMatch | undefined {
  const matches = slashMatches(state.slashQuery);
  return matches[clamp(state.slashIndex, 0, Math.max(0, matches.length - 1))];
}

function pushHistory(
  entries: readonly EditorHistoryEntry[],
  entry: EditorHistoryEntry,
): EditorHistoryEntry[] {
  return [...entries, entry].slice(-MAX_HISTORY);
}

function pruneSnapshots(
  snapshots: readonly EditorSnapshot[],
): EditorSnapshot[] {
  return snapshots.slice(-MAX_SNAPSHOTS);
}

export function editorReducer(
  state: EditorState,
  action: EditorAction,
): EditorState {
  switch (action.type) {
    case "document/set":
      return {
        ...state,
        document: action.document,
        activeBlockId: action.document.blocks[0]?.id ?? "",
        diff: { changes: [] },
      };
    case "active/set":
      return state.document.blocks.some((block) => block.id === action.id)
        ? { ...state, activeBlockId: action.id }
        : state;
    case "active/move": {
      const index = state.document.blocks.findIndex(
        (block) => block.id === state.activeBlockId,
      );
      const target = clamp(
        index + action.delta,
        0,
        state.document.blocks.length - 1,
      );
      const block = state.document.blocks[target];
      return block ? { ...state, activeBlockId: block.id } : state;
    }
    case "focus/toggle":
      return { ...state, focusMode: !state.focusMode };
    case "slash/open":
      return { ...state, slashOpen: true, slashQuery: "", slashIndex: 0 };
    case "slash/query":
      return { ...state, slashQuery: action.query, slashIndex: 0 };
    case "slash/move": {
      const total = slashMatches(state.slashQuery).length;
      if (total === 0) return state;
      const next = (state.slashIndex + action.delta + total) % total;
      return { ...state, slashIndex: next };
    }
    case "slash/close":
      return { ...state, slashOpen: false };
    case "slash/apply": {
      const match = activeSlashMatch(state);
      const index = state.document.blocks.findIndex(
        (block) => block.id === state.activeBlockId,
      );
      if (!match || index < 0) {
        return { ...state, slashOpen: false };
      }
      const block = state.document.blocks[index];
      const converted = applySlashCommand(block, match.command);
      if (JSON.stringify(converted) === JSON.stringify(block)) {
        return { ...state, slashOpen: false };
      }
      const blocks = [...state.document.blocks];
      blocks[index] = converted;
      return {
        ...state,
        document: {
          ...state.document,
          blocks,
          revision: state.document.revision + 1,
        },
        undo: pushHistory(state.undo, {
          label: `slash:${match.command.id}`,
          document: state.document,
        }),
        redo: [],
        slashOpen: false,
        status: match.command.title,
      };
    }
    case "operation/apply": {
      const result = applyOperation(state.document, action.operation);
      if (!result.changed) {
        const message = result.issues[0]?.message ?? state.status;
        return { ...state, status: message };
      }
      const label = action.label ?? result.label;
      const next: EditorState = {
        ...state,
        document: result.document,
        undo: pushHistory(state.undo, { label, document: state.document }),
        redo: [],
        status: label,
      };
      if (state.diffMode) {
        next.diff = diffDocuments(
          state.snapshots.at(-1)?.document ?? state.document,
          result.document,
        );
      }
      return next;
    }
    case "history/undo": {
      const entry = state.undo.at(-1);
      if (!entry) return state;
      return {
        ...state,
        document: entry.document,
        undo: state.undo.slice(0, -1),
        redo: pushHistory(state.redo, {
          label: entry.label,
          document: state.document,
        }),
        status: `undo ${entry.label}`,
      };
    }
    case "history/redo": {
      const entry = state.redo.at(-1);
      if (!entry) return state;
      return {
        ...state,
        document: entry.document,
        redo: state.redo.slice(0, -1),
        undo: pushHistory(state.undo, {
          label: entry.label,
          document: state.document,
        }),
        status: `redo ${entry.label}`,
      };
    }
    case "snapshot/save": {
      const latest = state.snapshots.at(-1);
      if (
        latest &&
        documentChecksum(latest.document) === documentChecksum(state.document)
      ) {
        return { ...state, status: "no changes" };
      }
      const revision =
        Math.max(0, ...state.snapshots.map((entry) => entry.revision)) + 1;
      const snapshot = makeSnapshot(
        revision,
        state.document,
        action.label ?? "",
      );
      return {
        ...state,
        snapshots: pruneSnapshots([...state.snapshots, snapshot]),
        status: `saved r${revision}`,
      };
    }
    case "snapshot/restore": {
      const snapshot = state.snapshots.find(
        (entry) => entry.revision === action.revision,
      );
      if (!snapshot) return { ...state, status: `missing r${action.revision}` };
      return {
        ...state,
        document: snapshot.document,
        undo: pushHistory(state.undo, {
          label: `restore:${action.revision}`,
          document: state.document,
        }),
        redo: [],
        status: `restored r${action.revision}`,
      };
    }
    case "diff/toggle": {
      const diffMode = !state.diffMode;
      return {
        ...state,
        diffMode,
        diff: diffMode
          ? diffDocuments(
              state.snapshots.at(-1)?.document ?? state.document,
              state.document,
            )
          : { changes: [] },
      };
    }
    case "diff/set":
      return { ...state, diff: action.diff, diffMode: true };
    case "status/set":
      return { ...state, status: action.status };
    case "state/reset":
      return initialEditorState(action.document ?? defaultDocument());
    default:
      return state;
  }
}

export function documentIsSaved(state: EditorState): boolean {
  const latest = state.snapshots.at(-1);
  return (
    latest !== undefined &&
    documentChecksum(latest.document) === documentChecksum(state.document)
  );
}

export function canUndo(state: EditorState): boolean {
  return state.undo.length > 0;
}

export function canRedo(state: EditorState): boolean {
  return state.redo.length > 0;
}

export interface EditorStore extends EditorState {
  dispatch: (action: EditorAction) => void;
}

export const useEditorStore = create<EditorStore>()((set) => ({
  ...initialEditorState(),
  dispatch: (action) => set((state) => editorReducer(state, action)),
}));
