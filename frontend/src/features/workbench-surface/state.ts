/** Reducer for the workbench session state. */

import {
  EMPTY_WORKBENCH_STATE,
  type WorkbenchAction,
  type WorkbenchState,
} from "./types";
import { activatePanel, resizeEdge, togglePanel } from "./layout";

export function initialWorkbenchState(
  overrides: Partial<WorkbenchState> = {},
): WorkbenchState {
  return { ...EMPTY_WORKBENCH_STATE, ...overrides };
}

export function reduceWorkbench(
  state: WorkbenchState,
  action: WorkbenchAction,
): WorkbenchState {
  switch (action.type) {
    case "layout":
      return {
        ...state,
        layout: action.layout,
        revision: state.revision + 1,
      };
    case "resize":
      return {
        ...state,
        layout: resizeEdge(state.layout, action.side, action.size),
        revision: state.revision + 1,
      };
    case "toggle-panel":
      return {
        ...state,
        layout: togglePanel(state.layout, action.id, action.side),
        revision: state.revision + 1,
      };
    case "activate":
      return {
        ...state,
        layout: activatePanel(state.layout, action.id),
        revision: state.revision + 1,
      };
    case "tabs":
      return { ...state, tabs: [...action.tabs], revision: state.revision + 1 };
    case "close-tab":
      return {
        ...state,
        tabs: state.tabs.filter((tab) => tab.id !== action.id),
        revision: state.revision + 1,
      };
    case "clean-tab":
      return {
        ...state,
        tabs: state.tabs.map((tab) =>
          tab.id === action.id ? { ...tab, dirty: false } : tab,
        ),
        revision: state.revision + 1,
      };
    case "activity":
      return {
        ...state,
        activity: [...action.entries],
        revision: state.revision + 1,
      };
    case "inspector":
      return {
        ...state,
        inspector: [...action.fields],
        revision: state.revision + 1,
      };
    case "focus":
      return { ...state, focusMode: action.enabled };
    case "select-row":
      return { ...state, selectedRow: action.key };
    case "reveal":
      return { ...state, revealSensitive: action.enabled };
    default:
      return state;
  }
}

export function activeTab(state: WorkbenchState) {
  return state.tabs.find((tab) => tab.panel === state.layout.activeCenter);
}

export function dirtyCount(state: WorkbenchState): number {
  return state.tabs.filter((tab) => tab.dirty).length;
}

export function workbenchSummary(state: WorkbenchState): string {
  return `r${state.revision} ${state.layout.activeCenter} | ${state.tabs.length} tabs | ${dirtyCount(state)} dirty`;
}

export function sideVisibility(
  state: WorkbenchState,
): Record<"left" | "right" | "bottom", boolean> {
  return {
    left: state.layout.left.length > 0 && !state.focusMode,
    right: state.layout.right.length > 0 && !state.focusMode,
    bottom: state.layout.bottom.length > 0 && !state.focusMode,
  };
}
