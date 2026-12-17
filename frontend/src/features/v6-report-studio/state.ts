/**
 * Pure reducer and Zustand store for the report designer.
 *
 * The reducer is exported separately from the hook so node:test can exercise
 * every transition without React. History is a bounded stack of design
 * snapshots (document, theme and layout); transient view state (zoom, page,
 * selection, export buffer) is never undoable.
 */

import { create } from "zustand";

import {
  createEmptyDocument,
  moveSection,
  type ExportFormat,
  type PageLayout,
  type ReportDocument,
} from "./types";
import { clampZoom } from "./types";
import { DEFAULT_THEME_ID } from "./theme";
import { expandAll, buildOutline } from "./outline";

export const MAX_HISTORY = 50;
export const MAX_EXPORT_BODY = 500_000;

export interface DesignSnapshot {
  readonly document: ReportDocument;
  readonly themeId: string;
  readonly layout: PageLayout;
}

export interface StudioState extends DesignSnapshot {
  readonly selectedSectionId: string | null;
  readonly expanded: readonly string[];
  readonly zoom: number;
  readonly activePage: number;
  readonly exportFormat: ExportFormat;
  readonly exportBody: string;
  readonly status: string;
  readonly past: readonly DesignSnapshot[];
  readonly future: readonly DesignSnapshot[];
}

export type StudioAction =
  | { readonly type: "document/set"; readonly document: ReportDocument }
  | { readonly type: "document/patch"; readonly patch: Partial<ReportDocument> }
  | { readonly type: "section/select"; readonly sectionId: string | null }
  | { readonly type: "section/toggle"; readonly sectionId: string }
  | { readonly type: "section/expandAll" }
  | {
      readonly type: "section/move";
      readonly sectionId: string;
      readonly delta: number;
    }
  | { readonly type: "theme/set"; readonly themeId: string }
  | { readonly type: "layout/patch"; readonly patch: Partial<PageLayout> }
  | { readonly type: "zoom/set"; readonly zoom: number }
  | { readonly type: "zoom/in" }
  | { readonly type: "zoom/out" }
  | { readonly type: "zoom/reset" }
  | { readonly type: "page/set"; readonly page: number }
  | { readonly type: "page/next" }
  | { readonly type: "page/previous" }
  | { readonly type: "export/format"; readonly format: ExportFormat }
  | { readonly type: "export/body"; readonly body: string }
  | { readonly type: "status/set"; readonly status: string }
  | { readonly type: "history/undo" }
  | { readonly type: "history/redo" }
  | { readonly type: "history/clear" }
  | {
      readonly type: "state/reset";
      readonly document: ReportDocument;
      readonly themeId?: string;
      readonly layout?: PageLayout;
    };

export function designSnapshot(state: StudioState): DesignSnapshot {
  return {
    document: state.document,
    themeId: state.themeId,
    layout: state.layout,
  };
}

export function initialStudioState(
  document: ReportDocument = createEmptyDocument(),
  overrides: Partial<StudioState> = {},
): StudioState {
  return {
    document,
    themeId: overrides.themeId ?? document.themeId ?? DEFAULT_THEME_ID,
    layout: overrides.layout ?? document.layout,
    selectedSectionId: overrides.selectedSectionId ?? null,
    expanded: overrides.expanded ?? [],
    zoom: overrides.zoom ?? 1,
    activePage: overrides.activePage ?? 1,
    exportFormat: overrides.exportFormat ?? "markdown",
    exportBody: overrides.exportBody ?? "",
    status: overrides.status ?? "",
    past: overrides.past ?? [],
    future: overrides.future ?? [],
  };
}

function pushHistory(
  state: StudioState,
  next: Partial<DesignSnapshot>,
): Pick<StudioState, "document" | "themeId" | "layout" | "past" | "future"> {
  const past = [...state.past, designSnapshot(state)].slice(-MAX_HISTORY);
  return {
    document: next.document ?? state.document,
    themeId: next.themeId ?? state.themeId,
    layout: next.layout ?? state.layout,
    past,
    future: [],
  };
}

function clampPage(page: number): number {
  if (!Number.isFinite(page)) return 1;
  return Math.max(1, Math.floor(page));
}

export function studioReducer(
  state: StudioState,
  action: StudioAction,
): StudioState {
  switch (action.type) {
    case "document/set":
      return {
        ...state,
        ...pushHistory(state, { document: action.document }),
        layout: action.document.layout,
        themeId: action.document.themeId,
        activePage: 1,
      };
    case "document/patch":
      return {
        ...state,
        ...pushHistory(state, {
          document: { ...state.document, ...action.patch },
        }),
      };
    case "section/select":
      return { ...state, selectedSectionId: action.sectionId };
    case "section/toggle":
      return {
        ...state,
        expanded: state.expanded.includes(action.sectionId)
          ? state.expanded.filter((entry) => entry !== action.sectionId)
          : [...state.expanded, action.sectionId],
      };
    case "section/expandAll":
      return {
        ...state,
        expanded: [...expandAll(buildOutline(state.document))],
      };
    case "section/move":
      return {
        ...state,
        ...pushHistory(state, {
          document: moveSection(state.document, action.sectionId, action.delta),
        }),
      };
    case "theme/set":
      return {
        ...state,
        ...pushHistory(state, { themeId: action.themeId }),
        document: { ...state.document, themeId: action.themeId },
      };
    case "layout/patch":
      return {
        ...state,
        ...pushHistory(state, { layout: { ...state.layout, ...action.patch } }),
      };
    case "zoom/set":
      return { ...state, zoom: clampZoom(action.zoom) };
    case "zoom/in":
      return { ...state, zoom: clampZoom(state.zoom + 0.1) };
    case "zoom/out":
      return { ...state, zoom: clampZoom(state.zoom - 0.1) };
    case "zoom/reset":
      return { ...state, zoom: 1 };
    case "page/set":
      return { ...state, activePage: clampPage(action.page) };
    case "page/next":
      return { ...state, activePage: state.activePage + 1 };
    case "page/previous":
      return { ...state, activePage: clampPage(state.activePage - 1) };
    case "export/format":
      return { ...state, exportFormat: action.format, exportBody: "" };
    case "export/body":
      return { ...state, exportBody: action.body.slice(0, MAX_EXPORT_BODY) };
    case "status/set":
      return { ...state, status: action.status };
    case "history/undo": {
      if (state.past.length === 0) return state;
      const previous = state.past[state.past.length - 1];
      return {
        ...state,
        ...previous,
        past: state.past.slice(0, -1),
        future: [designSnapshot(state), ...state.future].slice(0, MAX_HISTORY),
      };
    }
    case "history/redo": {
      if (state.future.length === 0) return state;
      const [next, ...rest] = state.future;
      return {
        ...state,
        ...next,
        past: [...state.past, designSnapshot(state)].slice(-MAX_HISTORY),
        future: rest,
      };
    }
    case "history/clear":
      return { ...state, past: [], future: [] };
    case "state/reset":
      return initialStudioState(action.document, {
        themeId: action.themeId,
        layout: action.layout,
      });
  }
}

export function canUndo(state: StudioState): boolean {
  return state.past.length > 0;
}

export function canRedo(state: StudioState): boolean {
  return state.future.length > 0;
}

export function selectedSection(state: StudioState) {
  if (state.selectedSectionId === null) return null;
  return (
    [...state.document.sections, ...state.document.appendix].find(
      (section) => section.id === state.selectedSectionId,
    ) ?? null
  );
}

export interface StudioStore extends StudioState {
  readonly dispatch: (action: StudioAction) => void;
  readonly reset: (
    document: ReportDocument,
    themeId?: string,
    layout?: PageLayout,
  ) => void;
}

export const useReportStudioStore = create<StudioStore>()((set) => ({
  ...initialStudioState(),
  dispatch: (action) => set((state) => studioReducer(state, action)),
  reset: (document, themeId, layout) =>
    set(
      studioReducer(initialStudioState(), {
        type: "state/reset",
        document,
        themeId,
        layout,
      }),
    ),
}));
