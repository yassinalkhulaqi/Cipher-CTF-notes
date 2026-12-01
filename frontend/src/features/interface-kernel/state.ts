/** Reducer for the command palette overlay. */

import {
  EMPTY_PALETTE_STATE,
  type CommandContext,
  type PaletteAction,
  type PaletteState,
  type ScoredCommand,
} from "./types";
import { rankCommands } from "./commands";

export function initialPaletteState(recent: string[] = []): PaletteState {
  return { ...EMPTY_PALETTE_STATE, recent: [...recent] };
}

export function reducePalette(
  state: PaletteState,
  action: PaletteAction,
): PaletteState {
  switch (action.type) {
    case "open":
      return { ...state, open: true, query: "", activeIndex: 0, pending: null };
    case "close":
      return { ...state, open: false, pending: null };
    case "query":
      return { ...state, query: action.value, activeIndex: 0, pending: null };
    case "results":
      return {
        ...state,
        rows: action.rows,
        activeIndex: Math.min(
          state.activeIndex,
          Math.max(0, action.rows.length - 1),
        ),
      };
    case "move": {
      if (state.rows.length === 0) return state;
      const size = state.rows.length;
      const next = (state.activeIndex + action.delta + size) % size;
      return { ...state, activeIndex: next };
    }
    case "activate": {
      const row =
        state.rows[Math.min(state.activeIndex, state.rows.length - 1)];
      const id = row?.spec.id ?? action.id;
      return {
        ...state,
        pending: id,
        recent: [id, ...state.recent.filter((item) => item !== id)].slice(0, 8),
      };
    }
    case "commit":
      return {
        ...state,
        open: false,
        pending: null,
        query: "",
        activeIndex: 0,
      };
    default:
      return state;
  }
}

export function refreshPalette(
  state: PaletteState,
  context: CommandContext,
): PaletteState {
  const recentIds = state.recent;
  const rows = rankCommands(state.query, context);
  rows.sort((left, right) => {
    const leftRecent = recentIds.indexOf(left.spec.id);
    const rightRecent = recentIds.indexOf(right.spec.id);
    const leftRank = leftRecent < 0 ? Number.MAX_SAFE_INTEGER : leftRecent;
    const rightRank = rightRecent < 0 ? Number.MAX_SAFE_INTEGER : rightRecent;
    return leftRank - rightRank || right.score - left.score;
  });
  return reducePalette(state, { type: "results", rows });
}

export function activeCommand(state: PaletteState): ScoredCommand | undefined {
  return state.rows[state.activeIndex];
}

export function paletteSummary(state: PaletteState): string {
  const selected = activeCommand(state);
  return [
    state.open ? "open" : "closed",
    `${state.rows.length} results`,
    selected ? selected.spec.id : "none",
  ].join(" | ");
}

export function recentCommands(state: PaletteState): string[] {
  return state.recent.slice(0, 5);
}
