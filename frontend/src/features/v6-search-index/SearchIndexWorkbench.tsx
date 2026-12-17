/**
 * Search workbench: composes the console, result list, facet sidebar and
 * statistics panel around a per-instance zustand store.
 *
 * The component is client-optional. With a `SearchClient` it runs queries and
 * refreshes stats through the JSON API; without one it renders an existing
 * result set and still supports facet filtering, grouping and keyboard
 * navigation locally, which keeps it embeddable in tests and static shells.
 */

import { useEffect, useMemo, useState } from "react";
import { useStore } from "zustand";

import { FacetSidebar } from "./FacetSidebar";
import { ResultList } from "./ResultList";
import { SearchConsole } from "./SearchConsole";
import { StatsPanel } from "./StatsPanel";
import { SearchClient, type SearchClientError } from "./api";
import { appendFacetQuery } from "./facets";
import { groupHits, paginate } from "./results";
import { createSearchConsoleStore, selectVisibleHits } from "./state";
import {
  FacetKind,
  GroupBy,
  RankingMode,
  SearchStatus,
  type FacetSelection,
  type IndexStats,
  type RankingConfig,
  type SearchHit,
  type SearchResult,
} from "./types";

export interface SearchIndexWorkbenchProps {
  readonly client?: SearchClient;
  readonly initialQuery?: string;
  readonly initialResult?: SearchResult;
  readonly initialStats?: IndexStats;
  readonly title?: string;
  readonly className?: string;
  readonly onOpen?: (hit: SearchHit) => void;
}

function facetEntries(
  selection: FacetSelection,
): { kind: FacetKind; value: string }[] {
  return [
    ...selection.tag.map((value) => ({ kind: FacetKind.TAG, value })),
    ...selection.field.map((value) => ({ kind: FacetKind.FIELD, value })),
  ];
}

export function SearchIndexWorkbench({
  client,
  initialQuery = "",
  initialResult,
  initialStats,
  title = "Search index",
  className,
  onOpen,
}: SearchIndexWorkbenchProps): JSX.Element {
  const [store] = useState(() =>
    createSearchConsoleStore({
      query: initialQuery,
      submitted: initialQuery,
      result: initialResult ?? null,
      stats: initialStats ?? null,
      status: initialResult ? SearchStatus.READY : SearchStatus.IDLE,
    }),
  );
  const state = useStore(store);

  useEffect(() => {
    if (!client) return;
    let cancelled = false;
    client
      .stats()
      .then((reply) => {
        if (!cancelled)
          store
            .getState()
            .dispatch({ type: "stats/success", stats: reply.data });
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [client, store]);

  const runSearch = (text: string): void => {
    store.getState().dispatch({ type: "query/submit", query: text });
    if (!client) return;
    const ranking = store.getState().ranking;
    client
      .query(text, {
        limit: store.getState().limit,
        ranking,
        snippetLength: store.getState().snippetLength,
      })
      .then((reply) => {
        store
          .getState()
          .dispatch({ type: "results/success", result: reply.data });
      })
      .catch((error: unknown) => {
        const message =
          error instanceof Error
            ? error.message
            : ((error as SearchClientError | undefined)?.code ??
              "Search failed");
        store.getState().dispatch({ type: "results/error", message });
      });
  };

  const visible = selectVisibleHits(state);
  const page = useMemo(
    () => paginate(visible, state.page, state.perPage),
    [visible, state.page, state.perPage],
  );
  const activeFacets = facetEntries(state.facetSelection);
  const effectiveQuery = appendFacetQuery(
    state.submitted,
    state.facetSelection,
  );
  const facets = state.result?.facets ?? [];

  const changeRanking = (mode: RankingMode): void => {
    const ranking: RankingConfig = { ...state.ranking, mode };
    store.getState().dispatch({ type: "ranking/set", ranking });
    if (client && state.submitted) runSearch(state.submitted);
  };

  return (
    <section
      className={`si-workbench${className ? ` ${className}` : ""}`}
      aria-label={title}
    >
      <header className="si-workbench__header">
        <div>
          <h2 className="si-workbench__title">{title}</h2>
          <p className="si-workbench__subtitle">
            {state.result
              ? `${state.result.total} matching document${state.result.total === 1 ? "" : "s"} · revision ${state.result.revision}`
              : "Full-text search across titles, bodies, tags and custom fields."}
          </p>
        </div>
        <div className="si-workbench__controls">
          <label className="si-workbench__control">
            Rank
            <select
              value={state.ranking.mode}
              onChange={(event) =>
                changeRanking(event.target.value as RankingMode)
              }
              aria-label="Ranking mode"
            >
              <option value={RankingMode.BM25}>BM25</option>
              <option value={RankingMode.TFIDF}>TF-IDF</option>
            </select>
          </label>
          <label className="si-workbench__control">
            Group
            <select
              value={state.groupBy}
              onChange={(event) =>
                store.getState().dispatch({
                  type: "group/set",
                  groupBy: event.target.value as GroupBy,
                })
              }
              aria-label="Group results"
            >
              <option value={GroupBy.NONE}>None</option>
              <option value={GroupBy.TAG}>Tag</option>
              <option value={GroupBy.FIELD}>Field</option>
            </select>
          </label>
          <label className="si-workbench__control">
            Page size
            <select
              value={state.perPage}
              onChange={(event) =>
                store.getState().dispatch({
                  type: "page/size",
                  perPage: Number(event.target.value),
                })
              }
              aria-label="Results per page"
            >
              {[5, 10, 20, 50].map((size) => (
                <option key={size} value={size}>
                  {size}
                </option>
              ))}
            </select>
          </label>
        </div>
      </header>

      <SearchConsole
        query={state.query}
        status={state.status}
        history={state.history}
        suggestions={state.result?.suggestions ?? []}
        activeFacets={activeFacets}
        onQueryChange={(query) =>
          store.getState().dispatch({ type: "query/set", query })
        }
        onSubmit={runSearch}
        onClear={() => store.getState().dispatch({ type: "query/clear" })}
        onHistorySelect={(query) =>
          store.getState().dispatch({ type: "query/set", query })
        }
        onSuggestionSelect={(term) =>
          runSearch(`${state.query} ${term}`.trim())
        }
        onFacetRemove={(kind, value) =>
          store.getState().dispatch({ type: "facet/toggle", kind, value })
        }
      />

      {state.error ? (
        <p className="si-error" role="alert">
          {state.error}
        </p>
      ) : null}

      <div className="si-workbench__body">
        <FacetSidebar
          facets={facets}
          selection={state.facetSelection}
          onToggle={(kind, value) =>
            store.getState().dispatch({ type: "facet/toggle", kind, value })
          }
          onClear={(kind) =>
            store.getState().dispatch({ type: "facet/clear", kind })
          }
          busy={state.status === SearchStatus.LOADING}
        />
        <div className="si-workbench__results">
          {state.groupBy !== GroupBy.NONE && visible.length > 0 ? (
            <div
              className="si-groups"
              aria-label={`Groups by ${state.groupBy}`}
            >
              {groupHits(visible, state.groupBy).map((group) => (
                <button
                  key={group.key}
                  type="button"
                  className="si-chip"
                  onClick={() => {
                    const first = group.hits[0];
                    if (first) {
                      store
                        .getState()
                        .dispatch({ type: "selection/set", id: first.docId });
                    }
                  }}
                >
                  {group.label}{" "}
                  <span className="si-chip__count">{group.hits.length}</span>
                </button>
              ))}
            </div>
          ) : null}
          <ResultList
            result={state.result}
            hits={page.items}
            selectedId={state.selectedId}
            onSelect={(id) =>
              store.getState().dispatch({ type: "selection/set", id })
            }
            onMove={(delta) =>
              store.getState().dispatch({ type: "selection/move", delta })
            }
            onOpen={onOpen}
          />
          <nav className="si-pager" aria-label="Result pages">
            <button
              type="button"
              className="si-button"
              disabled={!page.hasPrevious}
              onClick={() =>
                store
                  .getState()
                  .dispatch({ type: "page/set", page: page.page - 1 })
              }
            >
              Previous
            </button>
            <span aria-live="polite">
              Page {page.page} of {page.pageCount}
            </span>
            <button
              type="button"
              className="si-button"
              disabled={!page.hasNext}
              onClick={() =>
                store
                  .getState()
                  .dispatch({ type: "page/set", page: page.page + 1 })
              }
            >
              Next
            </button>
          </nav>
          {effectiveQuery && effectiveQuery !== state.submitted ? (
            <p className="si-workbench__effective">
              Effective query: <code>{effectiveQuery}</code>
            </p>
          ) : null}
        </div>
        <StatsPanel
          stats={state.stats}
          facets={facets}
          expectedChecksum={state.stats?.checksum}
        />
      </div>
    </section>
  );
}
