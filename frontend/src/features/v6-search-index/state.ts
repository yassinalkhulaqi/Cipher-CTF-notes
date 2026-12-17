/**
 * Search console state: a pure reducer plus a zustand vanilla store.
 *
 * `applySearchAction` is the single source of truth for transitions and is
 * framework free, which keeps it directly testable under node:test. The store
 * wraps the reducer with zustand so React components can subscribe to slices
 * without prop drilling. Query submission is undoable through the bounded
 * history list; facet and selection changes are not.
 */

import { createStore, type StoreApi } from "zustand/vanilla";

import { filterHits, pruneFacetSelection } from "./facets";
import { paginate } from "./results";
import {
  DEFAULT_LIMIT,
  DEFAULT_RANKING,
  DEFAULT_SNIPPET_LENGTH,
  GroupBy,
  PAGE_SIZE,
  SearchStatus,
  clampLimit,
  clampSnippetLength,
  emptyFacetSelection,
  normalizeFacetSelection,
  toggleFacetSelection,
  type FacetKind,
  type FacetSelection,
  type IndexStats,
  type RankingConfig,
  type SearchHit,
  type SearchResult,
} from "./types";

export const MAX_HISTORY = 20;

export interface SearchConsoleCore {
  readonly query: string;
  readonly submitted: string;
  readonly status: SearchStatus;
  readonly result: SearchResult | null;
  readonly stats: IndexStats | null;
  readonly facetSelection: FacetSelection;
  readonly selectedId: string | null;
  readonly page: number;
  readonly perPage: number;
  readonly groupBy: GroupBy;
  readonly limit: number;
  readonly snippetLength: number;
  readonly ranking: RankingConfig;
  readonly history: readonly string[];
  readonly error: string;
  readonly revision: number;
}

export type SearchConsoleAction =
  | { readonly type: "query/set"; readonly query: string }
  | { readonly type: "query/submit"; readonly query?: string }
  | { readonly type: "query/clear" }
  | { readonly type: "results/loading" }
  | { readonly type: "results/success"; readonly result: SearchResult }
  | { readonly type: "results/error"; readonly message: string }
  | { readonly type: "stats/success"; readonly stats: IndexStats }
  | {
      readonly type: "facet/toggle";
      readonly kind: FacetKind;
      readonly value: string;
    }
  | { readonly type: "facet/clear"; readonly kind?: FacetKind }
  | { readonly type: "selection/set"; readonly id: string | null }
  | { readonly type: "selection/move"; readonly delta: number }
  | { readonly type: "page/set"; readonly page: number }
  | { readonly type: "page/size"; readonly perPage: number }
  | { readonly type: "group/set"; readonly groupBy: GroupBy }
  | { readonly type: "limit/set"; readonly limit: number }
  | { readonly type: "snippet/set"; readonly snippetLength: number }
  | { readonly type: "ranking/set"; readonly ranking: RankingConfig }
  | { readonly type: "history/recall"; readonly index: number }
  | { readonly type: "history/clear" };

export interface SearchConsoleStore extends SearchConsoleCore {
  readonly dispatch: (action: SearchConsoleAction) => void;
}

export const initialSearchCore: SearchConsoleCore = {
  query: "",
  submitted: "",
  status: SearchStatus.IDLE,
  result: null,
  stats: null,
  facetSelection: emptyFacetSelection(),
  selectedId: null,
  page: 1,
  perPage: PAGE_SIZE,
  groupBy: GroupBy.NONE,
  limit: DEFAULT_LIMIT,
  snippetLength: DEFAULT_SNIPPET_LENGTH,
  ranking: DEFAULT_RANKING,
  history: [],
  error: "",
  revision: 0,
};

function visibleHits(core: SearchConsoleCore): readonly SearchHit[] {
  const hits = core.result?.hits ?? [];
  return filterHits(hits, core.facetSelection);
}

export function applySearchAction(
  core: SearchConsoleCore,
  action: SearchConsoleAction,
): SearchConsoleCore {
  switch (action.type) {
    case "query/set":
      return { ...core, query: action.query, revision: core.revision + 1 };
    case "query/submit": {
      const query = (action.query ?? core.query).trim();
      const history =
        query && core.history[0] !== query
          ? [query, ...core.history.filter((entry) => entry !== query)].slice(
              0,
              MAX_HISTORY,
            )
          : core.history;
      return {
        ...core,
        query,
        submitted: query,
        status: SearchStatus.LOADING,
        page: 1,
        error: "",
        history,
        revision: core.revision + 1,
      };
    }
    case "query/clear":
      return {
        ...initialSearchCore,
        stats: core.stats,
        history: core.history,
        ranking: core.ranking,
        limit: core.limit,
        snippetLength: core.snippetLength,
        revision: core.revision + 1,
      };
    case "results/loading":
      return { ...core, status: SearchStatus.LOADING, error: "" };
    case "results/success": {
      const result = action.result;
      const facetSelection = pruneFacetSelection(
        core.facetSelection,
        result.facets,
      );
      const selectedId = result.hits.some(
        (hit) => hit.docId === core.selectedId,
      )
        ? core.selectedId
        : (result.hits[0]?.docId ?? null);
      return {
        ...core,
        status: SearchStatus.READY,
        result,
        facetSelection,
        selectedId,
        page: 1,
        error: "",
        revision: core.revision + 1,
      };
    }
    case "results/error":
      return {
        ...core,
        status: SearchStatus.ERROR,
        error: action.message,
        result: null,
        revision: core.revision + 1,
      };
    case "stats/success":
      return { ...core, stats: action.stats, revision: core.revision + 1 };
    case "facet/toggle":
      return {
        ...core,
        facetSelection: toggleFacetSelection(
          core.facetSelection,
          action.kind,
          action.value,
        ),
        page: 1,
        revision: core.revision + 1,
      };
    case "facet/clear":
      return {
        ...core,
        facetSelection:
          action.kind === undefined
            ? emptyFacetSelection()
            : normalizeFacetSelection({
                ...core.facetSelection,
                [action.kind]: [],
              }),
        page: 1,
        revision: core.revision + 1,
      };
    case "selection/set":
      return { ...core, selectedId: action.id, revision: core.revision + 1 };
    case "selection/move": {
      const hits = visibleHits(core);
      if (hits.length === 0) return core;
      const currentIndex = core.selectedId
        ? hits.findIndex((hit) => hit.docId === core.selectedId)
        : -1;
      const start =
        currentIndex < 0 ? (action.delta > 0 ? -1 : 0) : currentIndex;
      const next = (start + action.delta + hits.length) % hits.length;
      return {
        ...core,
        selectedId: hits[next]?.docId ?? null,
        revision: core.revision + 1,
      };
    }
    case "page/set":
      return {
        ...core,
        page: Math.max(1, Math.trunc(action.page)),
        revision: core.revision + 1,
      };
    case "page/size":
      return {
        ...core,
        perPage: Math.max(1, Math.trunc(action.perPage)),
        page: 1,
        revision: core.revision + 1,
      };
    case "group/set":
      return { ...core, groupBy: action.groupBy, revision: core.revision + 1 };
    case "limit/set":
      return {
        ...core,
        limit: clampLimit(action.limit),
        revision: core.revision + 1,
      };
    case "snippet/set":
      return {
        ...core,
        snippetLength: clampSnippetLength(action.snippetLength),
        revision: core.revision + 1,
      };
    case "ranking/set":
      return { ...core, ranking: action.ranking, revision: core.revision + 1 };
    case "history/recall": {
      const entry = core.history[action.index];
      if (entry === undefined) return core;
      return { ...core, query: entry, revision: core.revision + 1 };
    }
    case "history/clear":
      return { ...core, history: [], revision: core.revision + 1 };
  }
}

export function createSearchConsoleStore(
  initial: Partial<SearchConsoleCore> = {},
): StoreApi<SearchConsoleStore> {
  return createStore<SearchConsoleStore>((set) => ({
    ...initialSearchCore,
    ...initial,
    dispatch: (action: SearchConsoleAction) =>
      set((state) => ({ ...applySearchAction(state, action) })),
  }));
}

export function selectVisibleHits(
  state: SearchConsoleCore,
): readonly SearchHit[] {
  return visibleHits(state);
}

export function selectPage(
  state: SearchConsoleCore,
): ReturnType<typeof paginate<SearchHit>> {
  return paginate(visibleHits(state), state.page, state.perPage);
}

export function selectSelectedHit(state: SearchConsoleCore): SearchHit | null {
  if (!state.selectedId) return null;
  return (
    visibleHits(state).find((hit) => hit.docId === state.selectedId) ?? null
  );
}

export function selectActiveFacetCount(state: SearchConsoleCore): number {
  return state.facetSelection.tag.length + state.facetSelection.field.length;
}

export function selectHasResults(state: SearchConsoleCore): boolean {
  return (state.result?.total ?? 0) > 0;
}
