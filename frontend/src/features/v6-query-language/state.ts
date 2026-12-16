/**
 * Pure reducer and Zustand store for the query workbench.
 *
 * All transitions are deterministic: parsing is local, evaluation is pure, and
 * history is a bounded list with consecutive de-duplication. The reducer is
 * exported separately from the hook so node:test suites can exercise it
 * without rendering React.
 */

import { create } from "zustand";

import { clusterMatches, evaluate, facetMatches } from "./evaluate";
import { tryParse } from "./parse";
import { suggestFromVocabulary } from "./suggest";
import {
  MAX_HISTORY,
  type ClusterReport,
  type EvaluationResult,
  type Facet,
  type FieldVocabulary,
  type Match,
  type ParseError,
  type QueryDocument,
  type QueryRecord,
  type SavedSearch,
  type Suggestion,
  formatScalar,
} from "./types";

export type QueryStatus = "idle" | "ok" | "error";

export interface QueryState {
  readonly text: string;
  readonly document: QueryDocument | null;
  readonly error: ParseError | null;
  readonly records: readonly QueryRecord[];
  readonly result: EvaluationResult | null;
  readonly facets: readonly Facet[];
  readonly clusters: ClusterReport | null;
  readonly clusterField: string;
  readonly saved: readonly SavedSearch[];
  readonly activeSavedId: number | null;
  readonly selectedFacets: Readonly<Record<string, readonly string[]>>;
  readonly suggestions: readonly Suggestion[];
  readonly suggestionIndex: number;
  readonly history: readonly string[];
  readonly vocabulary: FieldVocabulary;
  readonly status: QueryStatus;
  readonly message: string;
}

export type QueryAction =
  | { readonly type: "text/set"; readonly text: string }
  | {
      readonly type: "query/run";
      readonly records?: readonly QueryRecord[];
      readonly clusterField?: string;
      readonly facetFields?: readonly string[];
    }
  | { readonly type: "records/set"; readonly records: readonly QueryRecord[] }
  | { readonly type: "vocabulary/set"; readonly vocabulary: FieldVocabulary }
  | { readonly type: "saved/set"; readonly saved: readonly SavedSearch[] }
  | { readonly type: "saved/upsert"; readonly saved: SavedSearch }
  | { readonly type: "saved/apply"; readonly saved: SavedSearch }
  | { readonly type: "saved/delete"; readonly id: number }
  | { readonly type: "saved/pin"; readonly id: number }
  | {
      readonly type: "facet/toggle";
      readonly field: string;
      readonly value: string;
    }
  | { readonly type: "facet/clear"; readonly field?: string }
  | { readonly type: "cluster/field"; readonly field: string }
  | { readonly type: "suggestion/move"; readonly delta: number }
  | { readonly type: "suggestion/accept"; readonly index?: number }
  | { readonly type: "history/push"; readonly query: string }
  | { readonly type: "state/hydrate"; readonly state: Partial<QueryState> }
  | { readonly type: "state/reset" };

const DEFAULT_STATE: QueryState = {
  text: "",
  document: null,
  error: null,
  records: [],
  result: null,
  facets: [],
  clusters: null,
  clusterField: "",
  saved: [],
  activeSavedId: null,
  selectedFacets: {},
  suggestions: [],
  suggestionIndex: 0,
  history: [],
  vocabulary: {},
  status: "idle",
  message: "",
};

/** Build a fresh state, optionally overriding fields. */
export function initialQueryState(
  overrides: Partial<QueryState> = {},
): QueryState {
  return { ...DEFAULT_STATE, ...overrides };
}

function applyText(state: QueryState, text: string): QueryState {
  const trimmed = text.trim();
  const outcome = trimmed
    ? tryParse(text)
    : { ok: true, query: null, error: null };
  return {
    ...state,
    text,
    document: outcome.query,
    error: outcome.error,
    suggestions: suggestFromVocabulary(state.vocabulary, text),
    suggestionIndex: 0,
    result: null,
    facets: [],
    clusters: null,
    status: trimmed === "" ? "idle" : outcome.error === null ? "ok" : "error",
    message: outcome.error === null ? "" : outcome.error.message,
  };
}

function applyFacetSelection(
  matches: readonly Match[],
  selected: Readonly<Record<string, readonly string[]>>,
): readonly Match[] {
  const active = Object.entries(selected).filter(
    ([, values]) => values.length > 0,
  );
  if (active.length === 0) return matches;
  return matches.filter((match) =>
    active.every(([fieldName, values]) => {
      const entry = Object.keys(match.record)
        .filter((key) => key.toLowerCase() === fieldName.toLowerCase())
        .map((key) => match.record[key])
        .find((value) => value !== null && value !== undefined);
      return (
        entry !== undefined &&
        entry !== null &&
        values.includes(formatScalar(entry))
      );
    }),
  );
}

function pushHistory(
  history: readonly string[],
  query: string,
): readonly string[] {
  const text = query.trim();
  if (!text || history[history.length - 1] === text) return history;
  return [...history, text].slice(-MAX_HISTORY);
}

function runQuery(
  state: QueryState,
  records: readonly QueryRecord[],
  facetFields: readonly string[] | undefined,
  clusterField: string | undefined,
): QueryState {
  if (state.document === null || state.error !== null) {
    return {
      ...state,
      records,
      status: "error",
      message: state.error?.message ?? "Query is empty",
      result: null,
      facets: [],
      clusters: null,
    };
  }
  const raw = evaluate(state.document, records);
  const matches = applyFacetSelection(raw.matches, state.selectedFacets);
  const result: EvaluationResult = {
    expression: raw.expression,
    normalized: raw.normalized,
    scanned: raw.scanned,
    matches,
  };
  const field = clusterField ?? state.clusterField;
  return {
    ...state,
    records,
    result,
    facets: facetMatches(matches, facetFields ?? []),
    clusters: field.trim() ? clusterMatches(matches, field) : null,
    clusterField: field,
    history: pushHistory(state.history, state.text),
    status: "ok",
    message: `${matches.length} of ${raw.scanned} records matched`,
  };
}

/** Apply one action to the query state. */
export function queryReducer(
  state: QueryState,
  action: QueryAction,
): QueryState {
  switch (action.type) {
    case "text/set":
      return applyText(state, action.text);
    case "query/run":
      return runQuery(
        state,
        action.records ?? state.records,
        action.facetFields,
        action.clusterField,
      );
    case "records/set":
      return { ...state, records: [...action.records] };
    case "vocabulary/set":
      return {
        ...state,
        vocabulary: action.vocabulary,
        suggestions: suggestFromVocabulary(action.vocabulary, state.text),
        suggestionIndex: 0,
      };
    case "saved/set":
      return { ...state, saved: [...action.saved] };
    case "saved/upsert":
      return {
        ...state,
        saved: state.saved
          .filter((entry) => entry.id !== action.saved.id)
          .concat(action.saved)
          .sort((left, right) => left.id - right.id),
      };
    case "saved/apply":
      return {
        ...applyText(state, action.saved.query),
        activeSavedId: action.saved.id,
      };
    case "saved/delete":
      return {
        ...state,
        saved: state.saved.filter((entry) => entry.id !== action.id),
        activeSavedId:
          state.activeSavedId === action.id ? null : state.activeSavedId,
      };
    case "saved/pin":
      return {
        ...state,
        saved: state.saved.map((entry) =>
          entry.id === action.id ? { ...entry, pinned: !entry.pinned } : entry,
        ),
      };
    case "facet/toggle": {
      const current = state.selectedFacets[action.field] ?? [];
      const next = current.includes(action.value)
        ? current.filter((entry) => entry !== action.value)
        : [...current, action.value];
      const selectedFacets: Record<string, readonly string[]> = {
        ...state.selectedFacets,
      };
      if (next.length === 0) delete selectedFacets[action.field];
      else selectedFacets[action.field] = next;
      return runQuery(
        { ...state, selectedFacets },
        state.records,
        undefined,
        undefined,
      );
    }
    case "facet/clear": {
      if (action.field === undefined) {
        return runQuery(
          { ...state, selectedFacets: {} },
          state.records,
          undefined,
          undefined,
        );
      }
      const selectedFacets: Record<string, readonly string[]> = {
        ...state.selectedFacets,
      };
      delete selectedFacets[action.field];
      return runQuery(
        { ...state, selectedFacets },
        state.records,
        undefined,
        undefined,
      );
    }
    case "cluster/field":
      return {
        ...state,
        clusterField: action.field,
        clusters:
          state.result === null || !action.field.trim()
            ? null
            : clusterMatches(state.result.matches, action.field),
      };
    case "suggestion/move": {
      const count = state.suggestions.length;
      if (count === 0) return state;
      const index =
        (((state.suggestionIndex + action.delta) % count) + count) % count;
      return { ...state, suggestionIndex: index };
    }
    case "suggestion/accept": {
      const index = action.index ?? state.suggestionIndex;
      const suggestion = state.suggestions[index];
      if (suggestion === undefined) return state;
      return applyText(state, suggestion.insertText);
    }
    case "history/push":
      return { ...state, history: pushHistory(state.history, action.query) };
    case "state/hydrate":
      return { ...initialQueryState(), ...action.state };
    case "state/reset":
      return initialQueryState();
  }
}

/** Count selected facet values across every field. */
export function selectedFacetCount(state: QueryState): number {
  return Object.values(state.selectedFacets).reduce(
    (total, values) => total + values.length,
    0,
  );
}

/** Return the active suggestion, if any. */
export function activeSuggestion(state: QueryState): Suggestion | null {
  return state.suggestions[state.suggestionIndex] ?? null;
}

/** Store shape used by React components. */
export interface QueryStore extends QueryState {
  readonly dispatch: (action: QueryAction) => void;
}

/** Zustand hook wrapping the pure reducer. */
export const useQueryStore = create<QueryStore>()((set) => ({
  ...initialQueryState(),
  dispatch: (action) => set((state) => queryReducer(state, action)),
}));
