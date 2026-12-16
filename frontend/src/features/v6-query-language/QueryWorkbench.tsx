/**
 * Composed query workbench wiring the reducer, API client and presentational
 * components together.
 */

import { useEffect, useId, useReducer, useState } from "react";

import type { QueryClient } from "./api";
import { initialQueryState, queryReducer, selectedFacetCount } from "./state";
import type { FieldVocabulary, QueryRecord, SavedSearch } from "./types";
import { ClusterList } from "./ClusterList";
import { FacetRail } from "./FacetRail";
import { QueryBar } from "./QueryBar";
import { SavedSearchChips } from "./SavedSearchChips";

const EMPTY_VOCABULARY: FieldVocabulary = {};

export interface QueryWorkbenchProps {
  readonly client: QueryClient;
  readonly records: readonly QueryRecord[];
  readonly vocabulary?: FieldVocabulary;
  readonly initialText?: string;
  readonly title?: string;
}

function resultTitle(record: QueryRecord): string {
  const candidate = record.title ?? record.name ?? record.id;
  return candidate === undefined || candidate === null
    ? "(untitled)"
    : String(candidate);
}

export function QueryWorkbench({
  client,
  records,
  vocabulary = EMPTY_VOCABULARY,
  initialText = "",
  title = "Query workbench",
}: QueryWorkbenchProps) {
  const [state, dispatch] = useReducer(
    queryReducer,
    initialQueryState({ text: initialText, vocabulary, records }),
  );
  const [saveName, setSaveName] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const saveId = useId();
  const clusterId = useId();

  useEffect(() => {
    let cancelled = false;
    client
      .savedList()
      .then((response) => {
        if (!cancelled) dispatch({ type: "saved/set", saved: response.items });
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setNotice(
            error instanceof Error
              ? error.message
              : "Failed to load saved searches",
          );
        }
      });
    return () => {
      cancelled = true;
    };
  }, [client]);

  useEffect(() => {
    dispatch({ type: "vocabulary/set", vocabulary });
  }, [vocabulary]);

  function run(): void {
    dispatch({ type: "query/run", records });
  }

  function save(): void {
    if (!saveName.trim() || state.document === null) return;
    setBusy(true);
    client
      .savedSave(saveName.trim(), state.text)
      .then((saved) => {
        dispatch({ type: "saved/upsert", saved });
        setSaveName("");
        setNotice(`Saved "${saved.name}"`);
      })
      .catch((error: unknown) => {
        setNotice(error instanceof Error ? error.message : "Save failed");
      })
      .finally(() => setBusy(false));
  }

  function togglePin(saved: SavedSearch): void {
    dispatch({ type: "saved/pin", id: saved.id });
    client
      .savedPin(saved.id, !saved.pinned)
      .then((updated) => {
        dispatch({ type: "saved/upsert", saved: updated });
      })
      .catch(() => {
        dispatch({ type: "saved/pin", id: saved.id });
      });
  }

  function remove(saved: SavedSearch): void {
    dispatch({ type: "saved/delete", id: saved.id });
    client.savedDelete(saved.id).catch(() => {
      client
        .savedList()
        .then((response) =>
          dispatch({ type: "saved/set", saved: response.items }),
        )
        .catch(() => undefined);
    });
  }

  const facetSelections = selectedFacetCount(state);

  return (
    <section className="ql-workbench" aria-label={title}>
      <header className="ql-workbench-header">
        <h2>{title}</h2>
        <p className="ql-muted">
          Structured filters over {records.length} records
          {facetSelections > 0
            ? `, ${facetSelections} facet values selected`
            : ""}
          .
        </p>
      </header>
      <QueryBar
        value={state.text}
        error={state.error}
        suggestions={state.suggestions}
        onChange={(text) => dispatch({ type: "text/set", text })}
        onSubmit={run}
        onClear={() => dispatch({ type: "text/set", text: "" })}
        onSuggestionAccept={(suggestion) =>
          dispatch({
            type: "suggestion/accept",
            index: state.suggestions.indexOf(suggestion),
          })
        }
      />
      <div className="ql-save-row">
        <label htmlFor={saveId}>Save search</label>
        <input
          id={saveId}
          className="ql-input ql-input-small"
          value={saveName}
          placeholder="Name"
          onChange={(event) => setSaveName(event.target.value)}
        />
        <button
          type="button"
          className="ql-button"
          onClick={save}
          disabled={busy || !saveName.trim() || state.document === null}
        >
          Save
        </button>
      </div>
      {notice !== "" && (
        <p className="ql-notice" role="status" aria-live="polite">
          {notice}
        </p>
      )}
      <div className="ql-columns">
        <div className="ql-main">
          <SavedSearchChips
            searches={state.saved}
            activeId={state.activeSavedId}
            onApply={(saved) => dispatch({ type: "saved/apply", saved })}
            onTogglePin={togglePin}
            onDelete={remove}
          />
          <section className="ql-results" aria-label="Results">
            <header className="ql-section-header">
              <h3>Results</h3>
              <span className="ql-muted" aria-live="polite">
                {state.message}
              </span>
            </header>
            {state.result === null ? (
              <p className="ql-empty">Run a query to see matches.</p>
            ) : state.result.matches.length === 0 ? (
              <p className="ql-empty">No records matched.</p>
            ) : (
              <ol className="ql-result-list">
                {state.result.matches.slice(0, 50).map((match) => (
                  <li key={match.index} className="ql-result">
                    <span className="ql-result-index">#{match.index}</span>
                    <span className="ql-result-title">
                      {resultTitle(match.record)}
                    </span>
                  </li>
                ))}
              </ol>
            )}
          </section>
        </div>
        <div className="ql-side">
          <FacetRail
            facets={state.facets}
            selected={state.selectedFacets}
            onToggle={(field, value) =>
              dispatch({ type: "facet/toggle", field, value })
            }
            onClear={(field) => dispatch({ type: "facet/clear", field })}
          />
          <div className="ql-cluster-field">
            <label htmlFor={clusterId}>Cluster by</label>
            <input
              id={clusterId}
              className="ql-input ql-input-small"
              value={state.clusterField}
              placeholder="field name"
              onChange={(event) =>
                dispatch({ type: "cluster/field", field: event.target.value })
              }
            />
          </div>
          <ClusterList
            report={state.clusters}
            activeKey={null}
            onSelect={(key) =>
              dispatch({
                type: "facet/toggle",
                field: state.clusterField,
                value: key,
              })
            }
            onClear={() =>
              dispatch({ type: "facet/clear", field: state.clusterField })
            }
          />
        </div>
      </div>
    </section>
  );
}
