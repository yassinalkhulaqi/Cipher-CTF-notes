/**
 * Palette state: a pure reducer plus a zustand vanilla store.
 *
 * `reducePalette` is the single source of truth for transitions and is
 * framework free, so node:test can exercise every branch without rendering
 * React. The store wraps the reducer for components. Every action bumps a
 * monotonic `revision`.
 */

import { useStore } from "zustand";
import { createStore, type StoreApi } from "zustand/vanilla";

import { appendInvocation, recencyWeights } from "./history";
import { formatKeyChord } from "./keybindings";
import { rankCommands } from "./search";
import {
  Platform,
  compareIds,
  type CommandDefinition,
  type InvocationRecord,
  type MatchKind,
  type PaletteGroup,
  type PaletteItem,
  type SearchMatch,
} from "./types";
import { evaluateWhen, type WhenContext } from "./when";

export const PaletteScope = {
  ALL: "all",
  RECENT: "recent",
  CATEGORY: "category",
} as const;
export type PaletteScope = (typeof PaletteScope)[keyof typeof PaletteScope];

export interface PaletteState {
  readonly open: boolean;
  readonly query: string;
  readonly activeIndex: number;
  readonly scope: PaletteScope;
  readonly category: string;
  readonly platform: Platform;
  readonly commands: readonly CommandDefinition[];
  readonly history: readonly InvocationRecord[];
  readonly context: WhenContext;
  readonly pendingCommand: string | null;
  readonly pendingArguments: Readonly<Record<string, string>>;
  readonly revision: number;
}

export type PaletteAction =
  | { readonly type: "palette/open"; readonly query?: string }
  | { readonly type: "palette/close" }
  | { readonly type: "palette/toggle" }
  | { readonly type: "palette/activate"; readonly commandId: string }
  | { readonly type: "palette/commit" }
  | { readonly type: "query/set"; readonly query: string }
  | { readonly type: "list/move"; readonly delta: number }
  | { readonly type: "list/set"; readonly index: number }
  | { readonly type: "scope/set"; readonly scope: PaletteScope }
  | { readonly type: "category/set"; readonly category: string }
  | { readonly type: "platform/set"; readonly platform: Platform }
  | {
      readonly type: "commands/set";
      readonly commands: readonly CommandDefinition[];
    }
  | { readonly type: "context/set"; readonly context: WhenContext }
  | {
      readonly type: "argument/set";
      readonly name: string;
      readonly value: string;
    }
  | {
      readonly type: "history/set";
      readonly records: readonly InvocationRecord[];
    }
  | {
      readonly type: "invocation/record";
      readonly commandId: string;
      readonly source?: string;
      readonly macro?: string;
    }
  | { readonly type: "state/reset" };

export const INITIAL_PALETTE_STATE: PaletteState = {
  open: false,
  query: "",
  activeIndex: 0,
  scope: PaletteScope.ALL,
  category: "",
  platform: Platform.LINUX,
  commands: [],
  history: [],
  context: {},
  pendingCommand: null,
  pendingArguments: {},
  revision: 0,
};

export function clampActiveIndex(index: number, length: number): number {
  if (length <= 0) return 0;
  const rounded = Number.isFinite(index) ? Math.trunc(index) : 0;
  return Math.min(length - 1, Math.max(0, rounded));
}

export function reducePalette(
  state: PaletteState,
  action: PaletteAction,
): PaletteState {
  const next = (patch: Partial<PaletteState>): PaletteState => ({
    ...state,
    ...patch,
    revision: state.revision + 1,
  });
  switch (action.type) {
    case "palette/open":
      return next({ open: true, query: action.query ?? "", activeIndex: 0 });
    case "palette/close":
      return next({
        open: false,
        query: "",
        activeIndex: 0,
        pendingCommand: null,
        pendingArguments: {},
      });
    case "palette/toggle":
      return state.open
        ? reducePalette(state, { type: "palette/close" })
        : reducePalette(state, { type: "palette/open" });
    case "palette/activate":
      return next({
        pendingCommand: action.commandId,
        pendingArguments: {},
      });
    case "palette/commit":
      return next({
        open: false,
        pendingCommand: null,
        pendingArguments: {},
        query: "",
        activeIndex: 0,
      });
    case "query/set":
      return next({ query: action.query, activeIndex: 0 });
    case "list/move":
      return next({
        activeIndex: clampActiveIndex(
          state.activeIndex + action.delta,
          paletteItems(state).length,
        ),
      });
    case "list/set":
      return next({
        activeIndex: clampActiveIndex(action.index, paletteItems(state).length),
      });
    case "scope/set":
      return next({ scope: action.scope, activeIndex: 0 });
    case "category/set":
      return next({
        category: action.category,
        scope: action.category ? PaletteScope.CATEGORY : PaletteScope.ALL,
        activeIndex: 0,
      });
    case "platform/set":
      return next({ platform: action.platform });
    case "commands/set":
      return next({ commands: [...action.commands], activeIndex: 0 });
    case "context/set":
      return next({ context: { ...action.context }, activeIndex: 0 });
    case "argument/set":
      return next({
        pendingArguments: {
          ...state.pendingArguments,
          [action.name]: action.value,
        },
      });
    case "history/set":
      return next({ history: [...action.records] });
    case "invocation/record":
      return next({
        history: appendInvocation(state.history, {
          commandId: action.commandId,
          source: action.source,
          macro: action.macro,
        }),
      });
    case "state/reset":
      return { ...INITIAL_PALETTE_STATE, revision: state.revision + 1 };
  }
}

export function availableCommands(state: PaletteState): CommandDefinition[] {
  return state.commands.filter(
    (command) =>
      command.enabled &&
      (command.when.trim().length === 0 ||
        evaluateWhen(command.when, state.context)),
  );
}

export function scopedCommands(state: PaletteState): CommandDefinition[] {
  const available = availableCommands(state);
  if (state.scope === PaletteScope.RECENT) {
    const recent = new Set(state.history.map((record) => record.commandId));
    return available.filter((command) => recent.has(command.id));
  }
  if (state.scope === PaletteScope.CATEGORY && state.category.length > 0) {
    return available.filter((command) => command.category === state.category);
  }
  return available;
}

export function rankedMatches(state: PaletteState, limit = 50): SearchMatch[] {
  return rankCommands(state.query, scopedCommands(state), {
    recency: recencyWeights(state.history),
    limit,
  });
}

export function paletteGroups(state: PaletteState, limit = 50): PaletteGroup[] {
  const matches = rankedMatches(state, limit);
  const groups = new Map<string, PaletteItem[]>();
  for (const match of matches) {
    const command = state.commands.find(
      (entry) => entry.id === match.commandId,
    );
    if (command === undefined) continue;
    const binding = command.bindings.length > 0 ? command.bindings[0] : null;
    const item: PaletteItem = {
      commandId: command.id,
      title: command.title,
      category: command.category,
      binding: binding === null ? "" : formatKeyChord(binding, state.platform),
      when: command.when,
      enabled: command.enabled,
      score: match.score,
      kinds: match.kinds,
    };
    const bucket = groups.get(command.category);
    if (bucket === undefined) {
      groups.set(command.category, [item]);
    } else {
      bucket.push(item);
    }
  }
  return [...groups.entries()]
    .map(([category, items]) => ({ category, items }))
    .sort((left, right) => compareIds(left.category, right.category));
}

export function paletteItems(state: PaletteState, limit = 50): PaletteItem[] {
  return paletteGroups(state, limit).flatMap((group) => group.items);
}

export function activeItem(state: PaletteState): PaletteItem | null {
  const items = paletteItems(state);
  if (items.length === 0) return null;
  return items[clampActiveIndex(state.activeIndex, items.length)];
}

export function isPaletteOpen(state: PaletteState): boolean {
  return state.open;
}

export function paletteQuery(state: PaletteState): string {
  return state.query;
}

export function pendingCommand(state: PaletteState): string | null {
  return state.pendingCommand;
}

export function paletteStatus(state: PaletteState): string {
  const items = paletteItems(state);
  if (!state.open) return "closed";
  if (items.length === 0) return "no matches";
  const active = activeItem(state);
  return `${active?.commandId ?? "none"} (${state.activeIndex + 1}/${items.length})`;
}

export function matchKindLabel(kind: MatchKind): string {
  const labels: Record<MatchKind, string> = {
    exact: "Exact",
    prefix: "Prefix",
    substring: "Contains",
    keyword: "Keyword",
    acronym: "Acronym",
    recent: "Recent",
    none: "No match",
  };
  return labels[kind];
}

export type CommandCenterStore = StoreApi<PaletteState>;

export function createCommandCenterStore(
  initial: Partial<PaletteState> = {},
): CommandCenterStore {
  return createStore<PaletteState>()(() => ({
    ...INITIAL_PALETTE_STATE,
    ...initial,
  }));
}

export const commandCenterStore = createCommandCenterStore();

export function dispatchPalette(action: PaletteAction): void {
  commandCenterStore.setState((state) => reducePalette(state, action));
}

export function useCommandCenter<T>(selector: (state: PaletteState) => T): T {
  return useStore(commandCenterStore, selector);
}
