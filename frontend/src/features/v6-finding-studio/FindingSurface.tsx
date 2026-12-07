import { useEffect, useMemo, useReducer } from "react";
import type { KeyboardEvent } from "react";

import type { FindingStudioClient } from "./api";
import { findingsToJson } from "./api";
import {
  DedupePanel,
  DetailPane,
  EmptyList,
  FilterBar,
  FindingCard,
  SeverityBadge,
  StudioToolbar,
  surfaceHeaderModel,
  type SurfaceHeaderModel,
} from "./components";
import {
  canRedo,
  canUndo,
  createFinding,
  initialStudioState,
  selectDedupeGroups,
  selectFinding,
  selectPage,
  selectStats,
  selectTransitions,
  studioReducer,
  summaryForState,
  type StudioState,
  type StudioView,
} from "./state";
import {
  FindingState,
  Severity,
  Confidence,
  type DedupeGroup,
  type Finding,
  type FindingPage,
  type StudioStats,
  type WorkflowTransition,
} from "./types";
import { formatNumber, joinLabels, statusCountsLabel } from "./format";
import "./finding-studio.css";

export interface FindingSurfaceProps {
  client?: FindingStudioClient;
  initialFindings?: Finding[];
}

export interface SurfaceTransitionView {
  transition: WorkflowTransition;
  blockers: string[];
  enabled: boolean;
}

export interface SurfaceModel {
  header: SurfaceHeaderModel;
  page: FindingPage;
  stats: StudioStats;
  selected: Finding | null;
  groups: DedupeGroup[];
  transitions: SurfaceTransitionView[];
  canUndo: boolean;
  canRedo: boolean;
  summary: string;
  visibleCount: number;
}

export function buildSurfaceModel(state: StudioState): SurfaceModel {
  const page = selectPage(state);
  const stats = selectStats(state);
  return {
    header: surfaceHeaderModel(stats, state.query),
    page,
    stats,
    selected: selectFinding(state),
    groups: selectDedupeGroups(state),
    transitions: selectTransitions(state),
    canUndo: canUndo(state),
    canRedo: canRedo(state),
    summary: summaryForState(state),
    visibleCount: page.items.length,
  };
}

export function describeSurface(state: StudioState): string {
  const model = buildSurfaceModel(state);
  const selected = model.selected;
  return [
    model.header.title,
    `${model.stats.total} findings`,
    `${model.page.total} matching`,
    `page ${model.page.page} of ${model.page.pageCount}`,
    selected ? `selected ${selected.key}` : "nothing selected",
    model.canUndo ? "undo available" : "no undo",
  ].join(" \u00b7 ");
}

export interface SurfaceKeyBinding {
  action: string;
  description: string;
}

export function handleSurfaceKey(
  state: StudioState,
  key: string,
  modifiers: { meta?: boolean; shift?: boolean } = {},
): SurfaceKeyBinding | null {
  const lower = key.toLowerCase();
  if (
    (modifiers.meta && lower === "z" && modifiers.shift) ||
    (modifiers.meta && lower === "y")
  ) {
    return { action: "redo", description: "Redo the last finding change" };
  }
  if (modifiers.meta && lower === "z") {
    return { action: "undo", description: "Undo the last finding change" };
  }
  if (!modifiers.meta && lower === "j") {
    return { action: "next", description: "Select the next finding" };
  }
  if (!modifiers.meta && lower === "k") {
    return { action: "previous", description: "Select the previous finding" };
  }
  if (lower === "escape") {
    return { action: "clear", description: "Clear the current selection" };
  }
  if (state.view === "detail" && lower === "l") {
    return { action: "list", description: "Switch to the list view" };
  }
  if (state.view === "list" && lower === "d") {
    return { action: "detail", description: "Open the selected finding" };
  }
  return null;
}

export interface SurfacePaneModel {
  view: StudioView;
  showList: boolean;
  showDetail: boolean;
  showCvss: boolean;
  showDedupe: boolean;
  empty: boolean;
}

export function surfacePaneModel(state: StudioState): SurfacePaneModel {
  const page = selectPage(state);
  const selected = selectFinding(state);
  return {
    view: state.view,
    showList: state.view === "list" || state.view === "detail",
    showDetail:
      Boolean(selected) && (state.view === "detail" || state.view === "cvss"),
    showCvss: state.view === "cvss" && Boolean(selected),
    showDedupe: state.view === "dedupe",
    empty: page.items.length === 0,
  };
}

export interface ListSummaryModel {
  total: string;
  visible: string;
  stats: string;
  filters: string;
}

export function listSummaryModel(state: StudioState): ListSummaryModel {
  const stats = selectStats(state);
  const page = selectPage(state);
  return {
    total: formatNumber(stats.total),
    visible: `${formatNumber(page.items.length)} of ${formatNumber(page.total)}`,
    stats: statusCountsLabel(stats),
    filters: joinLabels(
      state.query.tags.map((tag) => `#${tag}`),
      "No tag filters",
    ),
  };
}

export function nextSelectedId(
  state: StudioState,
  direction: "next" | "previous",
): string | null {
  const page = selectPage(state);
  if (page.items.length === 0) return null;
  const index = page.items.findIndex((item) => item.id === state.selectedId);
  const delta = direction === "next" ? 1 : -1;
  const nextIndex =
    index < 0 ? 0 : (index + delta + page.items.length) % page.items.length;
  return page.items[nextIndex].id;
}

export function draftFinding(
  state: StudioState,
  title = "Untitled finding",
): Finding {
  const sequence = state.findings.length + 1;
  const padded = String(sequence).padStart(3, "0");
  return createFinding({
    id: `draft-${padded}`,
    key: `F-${padded}`,
    title,
    severity: Severity.Info,
    confidence: Confidence.Speculative,
    state: FindingState.Draft,
    assignee: "",
    reporter: "",
  });
}

export function exportSummary(state: StudioState): string {
  const findings = state.findings;
  const content = findingsToJson(findings);
  return `${findings.length} findings, ${content.length} bytes of JSON`;
}

export function transitionHint(state: StudioState): string {
  const selected = selectFinding(state);
  if (!selected) return "Select a finding to see workflow actions.";
  const transitions = selectTransitions(state);
  const enabled = transitions.filter((item) => item.enabled).length;
  if (transitions.length === 0) {
    return "This finding has no further workflow actions.";
  }
  return `${enabled} of ${transitions.length} workflow actions are available.`;
}

export function FindingSurface({
  client,
  initialFindings = [],
}: FindingSurfaceProps) {
  const [state, dispatch] = useReducer(
    studioReducer,
    initialFindings,
    initialStudioState,
  );

  useEffect(() => {
    if (initialFindings.length > 0) return;
    if (!client) return;
    const snapshot = client.snapshot();
    if (snapshot.length > 0) {
      dispatch({ type: "hydrate", findings: snapshot });
    }
  }, [client, initialFindings.length]);

  const model = useMemo(() => buildSurfaceModel(state), [state]);
  const pane = useMemo(() => surfacePaneModel(state), [state]);
  const listSummary = useMemo(() => listSummaryModel(state), [state]);
  const selected = model.selected;

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const binding = handleSurfaceKey(state, event.key, {
      meta: event.metaKey || event.ctrlKey,
      shift: event.shiftKey,
    });
    if (!binding) return;
    event.preventDefault();
    switch (binding.action) {
      case "undo":
        dispatch({ type: "undo" });
        break;
      case "redo":
        dispatch({ type: "redo" });
        break;
      case "next":
      case "previous": {
        const id = nextSelectedId(state, binding.action);
        if (id) dispatch({ type: "select", id });
        break;
      }
      case "clear":
        dispatch({ type: "select", id: null });
        break;
      case "list":
        dispatch({ type: "set-view", view: "list" });
        break;
      case "detail":
        dispatch({ type: "set-view", view: "detail" });
        break;
      default:
        break;
    }
  }

  function handleCreate() {
    const finding = draftFinding(state);
    dispatch({ type: "create", finding });
    dispatch({ type: "set-view", view: "detail" });
  }

  function handleExport() {
    const detail = exportSummary(state);
    dispatch({
      type: "notice",
      notice: {
        kind: "info",
        message: "Export prepared",
        detail,
      },
    });
  }

  return (
    <div
      className="v6-studio"
      onKeyDown={handleKeyDown}
      tabIndex={-1}
      data-view={state.view}
    >
      <header className="v6-studio__header">
        <div className="v6-studio__brand">
          <span className="v6-studio__eyebrow">v6 finding studio</span>
          <h1 className="v6-studio__title">{model.header.title}</h1>
          <p className="v6-studio__subtitle">{model.header.subtitle}</p>
        </div>
        <div className="v6-studio__counters">
          <div className="v6-studio__counter">
            <span className="v6-studio__counter-value">
              {model.header.total}
            </span>
            <span className="v6-studio__counter-label">Findings</span>
          </div>
          <div className="v6-studio__counter">
            <span className="v6-studio__counter-value">
              {formatNumber(model.stats.critical)}
            </span>
            <span className="v6-studio__counter-label">Critical</span>
          </div>
          <div className="v6-studio__counter">
            <span className="v6-studio__counter-value">
              {formatNumber(model.stats.validated)}
            </span>
            <span className="v6-studio__counter-label">Validated</span>
          </div>
          <div className="v6-studio__counter">
            <span className="v6-studio__counter-value">
              {model.stats.averageCvss.toFixed(1)}
            </span>
            <span className="v6-studio__counter-label">Avg CVSS</span>
          </div>
        </div>
      </header>

      <StudioToolbar
        stats={model.stats}
        view={state.view}
        onView={(view) => dispatch({ type: "set-view", view })}
        onNew={handleCreate}
        onExport={handleExport}
      />

      {state.notice ? (
        <div
          className={`v6-notice v6-notice--${state.notice.kind}`}
          role="status"
        >
          <strong className="v6-notice__message">{state.notice.message}</strong>
          {state.notice.detail ? (
            <span className="v6-notice__detail">{state.notice.detail}</span>
          ) : null}
          <button
            type="button"
            className="v6-notice__dismiss"
            onClick={() => dispatch({ type: "notice", notice: null })}
          >
            Dismiss
          </button>
        </div>
      ) : null}

      <FilterBar
        query={state.query}
        facets={model.page.facets}
        stats={model.stats}
        onQuery={(patch) => dispatch({ type: "query", patch })}
        onReset={() => dispatch({ type: "reset-query" })}
      />

      <main className="v6-studio__main">
        <section
          className="v6-studio__list"
          aria-label="Finding list"
          hidden={!pane.showList}
        >
          <div className="v6-studio__list-head">
            <div className="v6-studio__list-title">
              <h2>Findings</h2>
              <span className="v6-studio__list-count">
                {listSummary.visible}
              </span>
            </div>
            <div className="v6-studio__list-stats">{listSummary.stats}</div>
            <div className="v6-studio__list-filters">{listSummary.filters}</div>
          </div>

          {pane.empty ? (
            <EmptyList
              variant={state.query.text ? "no-results" : "no-findings"}
              actionLabel={state.query.text ? "Clear filters" : "New finding"}
              onAction={
                state.query.text
                  ? () => dispatch({ type: "reset-query" })
                  : handleCreate
              }
            />
          ) : (
            <div className="v6-studio__cards">
              {model.page.items.map((item) => (
                <FindingCard
                  key={item.id}
                  finding={item}
                  selected={item.id === state.selectedId}
                  checked={state.selectedIds.includes(item.id)}
                  onSelect={(id) => {
                    dispatch({ type: "select", id });
                    if (state.view === "list") {
                      dispatch({ type: "set-view", view: "detail" });
                    }
                  }}
                  onToggle={(id) => dispatch({ type: "toggle-select", id })}
                />
              ))}
            </div>
          )}

          <nav className="v6-studio__pager" aria-label="Pagination">
            <button
              type="button"
              className="v6-btn v6-btn--ghost v6-btn--sm"
              disabled={model.page.page <= 1}
              onClick={() =>
                dispatch({
                  type: "query",
                  patch: { page: Math.max(1, model.page.page - 1) },
                })
              }
            >
              Previous
            </button>
            <span className="v6-studio__pager-label">
              Page {model.page.page} of {model.page.pageCount}
            </span>
            <button
              type="button"
              className="v6-btn v6-btn--ghost v6-btn--sm"
              disabled={model.page.page >= model.page.pageCount}
              onClick={() =>
                dispatch({
                  type: "query",
                  patch: {
                    page: Math.min(model.page.pageCount, model.page.page + 1),
                  },
                })
              }
            >
              Next
            </button>
          </nav>
        </section>

        <section
          className="v6-studio__detail"
          aria-label="Finding workspace"
          hidden={!pane.showList}
        >
          {state.view === "dedupe" ? (
            <DedupePanel
              groups={model.groups}
              onMerge={(primaryId, duplicateIds) =>
                dispatch({
                  type: "dedupe-merge",
                  primaryId,
                  duplicateIds,
                  keepEvidence: true,
                  reason: "Merged from dedupe panel",
                })
              }
              onSelect={(id) => dispatch({ type: "select", id })}
            />
          ) : selected ? (
            <DetailPane
              finding={selected}
              onCvssChange={(score) =>
                dispatch({ type: "cvss", id: selected.id, score })
              }
              onTransition={(to) =>
                dispatch({ type: "transition", id: selected.id, to })
              }
              onRemediationChange={(step) =>
                dispatch({
                  type: "remediation-update",
                  id: selected.id,
                  step,
                })
              }
              onReproductionToggle={(step) =>
                dispatch({
                  type: "reproduction-update",
                  id: selected.id,
                  step: { ...step, complete: !step.complete },
                })
              }
              onUndo={() => dispatch({ type: "undo" })}
              onRedo={() => dispatch({ type: "redo" })}
              canUndo={model.canUndo}
              canRedo={model.canRedo}
            />
          ) : (
            <EmptyList
              variant="no-findings"
              message="Select a finding on the left to open the detail workspace."
            />
          )}
        </section>
      </main>

      <footer className="v6-studio__footer">
        <div className="v6-studio__footer-summary">{model.summary}</div>
        <div className="v6-studio__footer-hint">{transitionHint(state)}</div>
        <div className="v6-studio__footer-history">
          <SeverityBadge severity={Severity.Info} size="sm" />
          <span>{describeSurface(state)}</span>
        </div>
      </footer>
    </div>
  );
}

export default FindingSurface;
