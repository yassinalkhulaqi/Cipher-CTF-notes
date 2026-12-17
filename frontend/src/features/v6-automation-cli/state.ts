/**
 * Pure reducer, selectors and Zustand store for the command reference browser.
 *
 * The reducer is exported separately from the hook so node:test suites can
 * exercise every transition without rendering React.
 */

import { create } from "zustand";

import {
  OutputFormat,
  commandSearchText,
  renderFlagValue,
  type CommandSpec,
  type Invocation,
} from "./types";

export interface CommandBrowserState {
  readonly query: string;
  readonly category: string;
  readonly selected: string;
  readonly format: OutputFormat;
  readonly previewArgv: string;
}

export type CommandBrowserAction =
  | { readonly type: "query/set"; readonly query: string }
  | { readonly type: "category/set"; readonly category: string }
  | { readonly type: "select"; readonly name: string }
  | { readonly type: "format/set"; readonly format: OutputFormat }
  | { readonly type: "preview/set"; readonly argv: string }
  | { readonly type: "state/reset" };

export const INITIAL_BROWSER_STATE: CommandBrowserState = {
  query: "",
  category: "",
  selected: "",
  format: OutputFormat.TABLE,
  previewArgv: "note.create 'Recon plan' --tag recon",
};

export function commandBrowserReducer(
  state: CommandBrowserState,
  action: CommandBrowserAction,
): CommandBrowserState {
  switch (action.type) {
    case "query/set":
      return { ...state, query: action.query, selected: "" };
    case "category/set":
      return { ...state, category: action.category, selected: "" };
    case "select":
      return { ...state, selected: action.name };
    case "format/set":
      return { ...state, format: action.format };
    case "preview/set":
      return { ...state, previewArgv: action.argv };
    case "state/reset":
      return INITIAL_BROWSER_STATE;
    default:
      return state;
  }
}

export interface CommandBrowserStore extends CommandBrowserState {
  readonly dispatch: (action: CommandBrowserAction) => void;
}

export const useCommandBrowser = create<CommandBrowserStore>((set) => ({
  ...INITIAL_BROWSER_STATE,
  dispatch: (action) => set((state) => commandBrowserReducer(state, action)),
}));

export function scoreCommand(spec: CommandSpec, query: string): number {
  const folded = query.trim().toLowerCase();
  if (!folded) return 1;
  const name = spec.name.toLowerCase();
  if (name === folded) return 100;
  if (name.startsWith(folded)) return 80;
  if (spec.aliases.some((alias) => alias.toLowerCase().startsWith(folded))) {
    return 70;
  }
  if (name.includes(folded)) return 60;
  if (commandSearchText(spec).includes(folded)) return 40;
  return 0;
}

export function filterCommands(
  specs: readonly CommandSpec[],
  query: string,
  category = "",
): readonly CommandSpec[] {
  const tokens = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const matches = specs.filter((spec) => {
    if (spec.hidden) return false;
    if (category && spec.category !== category) return false;
    const haystack = commandSearchText(spec);
    return tokens.every((token) => haystack.includes(token));
  });
  const scored = matches.map((spec) => ({
    spec,
    score: scoreCommand(spec, query),
  }));
  scored.sort(
    (a, b) => b.score - a.score || a.spec.name.localeCompare(b.spec.name),
  );
  return scored.map((entry) => entry.spec);
}

export function categoriesOf(specs: readonly CommandSpec[]): readonly string[] {
  const categories = new Set<string>();
  for (const spec of specs) {
    if (!spec.hidden) categories.add(spec.category);
  }
  return [...categories].sort();
}

export function selectedCommand(
  specs: readonly CommandSpec[],
  name: string,
): CommandSpec | null {
  return specs.find((spec) => spec.name === name) ?? null;
}

export function effectiveSelection(
  specs: readonly CommandSpec[],
  selected: string,
): CommandSpec | null {
  return (
    selectedCommand(specs, selected) ?? (specs.length > 0 ? specs[0] : null)
  );
}

export function previewRows(
  invocation: Invocation,
): readonly (readonly string[])[] {
  const rows: string[][] = [["command", invocation.command]];
  if (invocation.source) rows.push(["source", invocation.source]);
  invocation.positionals.forEach((value, index) => {
    rows.push([`argument ${index + 1}`, value]);
  });
  for (const [name, value] of Object.entries(invocation.flags)) {
    rows.push([name, renderFlagValue(value)]);
  }
  return rows;
}

export function moveSelection(
  specs: readonly CommandSpec[],
  selected: string,
  delta: number,
): string {
  if (specs.length === 0) return "";
  const current = specs.findIndex((spec) => spec.name === selected);
  const start = current < 0 ? (delta > 0 ? -1 : 0) : current;
  const next = Math.min(specs.length - 1, Math.max(0, start + delta));
  return specs[next]?.name ?? "";
}
