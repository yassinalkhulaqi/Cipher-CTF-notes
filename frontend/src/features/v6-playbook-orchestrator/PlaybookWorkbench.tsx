/**
 * Workbench shell combining the DAG canvas, step inspector, trace viewer and
 * run history behind an accessible tab list. State lives in a zustand vanilla
 * store so every panel reads the same reducer-owned core.
 */

import { useMemo, type KeyboardEvent } from "react";
import { useStore, type StoreApi } from "zustand";

import { PlaybookCanvas } from "./PlaybookCanvas";
import { RunHistory } from "./RunHistory";
import { StepInspector } from "./StepInspector";
import { TraceViewer } from "./TraceViewer";
import { buildDag, validatePlaybookGraph } from "./dag";
import {
  OrchestratorStore,
  selectLayout,
  selectSelectedStep,
  selectStepStatuses,
  selectStepTrace,
} from "./state";
import { WorkbenchTab, WORKBENCH_TABS, failureModeLabel } from "./types";

export interface PlaybookWorkbenchProps {
  readonly store: StoreApi<OrchestratorStore>;
  readonly ariaLabel?: string;
}

const TAB_LABELS: Record<WorkbenchTab, string> = {
  [WorkbenchTab.GRAPH]: "Graph",
  [WorkbenchTab.TRACE]: "Trace",
  [WorkbenchTab.HISTORY]: "History",
};

export function PlaybookWorkbench({
  store,
  ariaLabel = "Playbook orchestrator",
}: PlaybookWorkbenchProps): JSX.Element {
  const state = useStore(store);
  const dispatch = state.dispatch;
  const playbook = state.playbook;
  const dag = useMemo(() => buildDag(playbook?.steps ?? []), [playbook]);
  const issues = useMemo(
    () => validatePlaybookGraph(playbook?.steps ?? []),
    [playbook],
  );
  const layout = useMemo(() => selectLayout(state), [state]);
  const statuses = useMemo(() => selectStepStatuses(state), [state]);
  const selected = useMemo(() => selectSelectedStep(state), [state]);
  const selectedTrace = useMemo(
    () =>
      state.selectedStepId === null
        ? null
        : selectStepTrace(state, state.selectedStepId),
    [state],
  );

  const moveTab = (current: WorkbenchTab, delta: number): void => {
    const position = WORKBENCH_TABS.indexOf(current);
    const next =
      WORKBENCH_TABS[
        (position + delta + WORKBENCH_TABS.length) % WORKBENCH_TABS.length
      ];
    dispatch({ type: "tab/set", tab: next });
  };

  const handleTabKey = (
    event: KeyboardEvent<HTMLButtonElement>,
    tab: WorkbenchTab,
  ): void => {
    if (event.key === "ArrowRight") {
      event.preventDefault();
      moveTab(tab, 1);
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      moveTab(tab, -1);
    } else if (event.key === "Home") {
      event.preventDefault();
      dispatch({ type: "tab/set", tab: WORKBENCH_TABS[0] });
    } else if (event.key === "End") {
      event.preventDefault();
      dispatch({
        type: "tab/set",
        tab: WORKBENCH_TABS[WORKBENCH_TABS.length - 1],
      });
    }
  };

  return (
    <section className="po-workbench" aria-label={ariaLabel}>
      <header className="po-workbench__header">
        <div className="po-workbench__identity">
          <h2 className="po-workbench__title">
            {playbook?.title ?? "Playbook"}
          </h2>
          <p className="po-workbench__subtitle">
            {playbook === null ? (
              "No playbook loaded"
            ) : (
              <>
                <code>{playbook.id}</code>
                <span>v{playbook.version}</span>
                <span>{playbook.steps.length} steps</span>
                <span>
                  {failureModeLabel(playbook.policy.mode)}
                  {playbook.policy.maxAttempts > 1
                    ? ` ×${playbook.policy.maxAttempts}`
                    : ""}
                </span>
                {dag.levels.length > 0 ? (
                  <span>
                    {dag.levels.length} levels · width{" "}
                    {Math.max(...dag.levels.map((level) => level.length))}
                  </span>
                ) : null}
              </>
            )}
          </p>
        </div>
        <div className="po-workbench__actions">
          <button
            type="button"
            className="po-button"
            onClick={() =>
              dispatch({
                type: "layout/direction",
                direction:
                  state.direction === "vertical" ? "horizontal" : "vertical",
              })
            }
            aria-label="Toggle layout direction"
          >
            {state.direction === "vertical" ? "Horizontal" : "Vertical"} layout
          </button>
          <button
            type="button"
            className="po-button"
            onClick={() => dispatch({ type: "state/reset" })}
          >
            Reset
          </button>
        </div>
      </header>
      {issues.length > 0 ? (
        <div className="po-workbench__issues" role="alert">
          <strong>{issues.length} graph issue(s)</strong>
          <ul>
            {issues.slice(0, 4).map((issue, position) => (
              <li key={`${issue.code}-${position}`}>
                {issue.path}: {issue.message}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className="po-tabs" role="tablist" aria-label="Orchestrator views">
        {WORKBENCH_TABS.map((tab) => (
          <button
            key={tab}
            type="button"
            role="tab"
            id={`po-tab-${tab}`}
            className="po-tab"
            aria-selected={state.tab === tab}
            aria-controls={`po-panel-${tab}`}
            tabIndex={state.tab === tab ? 0 : -1}
            onClick={() => dispatch({ type: "tab/set", tab })}
            onKeyDown={(event) => handleTabKey(event, tab)}
          >
            {TAB_LABELS[tab]}
          </button>
        ))}
      </div>
      <div
        className="po-panel"
        role="tabpanel"
        id={`po-panel-${state.tab}`}
        aria-labelledby={`po-tab-${state.tab}`}
      >
        {state.tab === WorkbenchTab.GRAPH ? (
          <div className="po-graph-view">
            <PlaybookCanvas
              layout={layout}
              selectedId={state.selectedStepId}
              hoveredId={state.hoveredStepId}
              statuses={statuses}
              onSelect={(id) => dispatch({ type: "step/select", id })}
              onHover={(id) => dispatch({ type: "step/hover", id })}
            />
            <StepInspector
              step={selected}
              trace={selectedTrace}
              issues={issues}
            />
          </div>
        ) : null}
        {state.tab === WorkbenchTab.TRACE ? (
          <TraceViewer
            trace={state.trace}
            filter={state.statusFilter}
            onFilter={(status) => dispatch({ type: "trace/filter", status })}
            selectedStepId={state.selectedStepId}
            onSelectStep={(id) => dispatch({ type: "step/select", id })}
          />
        ) : null}
        {state.tab === WorkbenchTab.HISTORY ? (
          <RunHistory
            runs={state.runs}
            selectedRunId={state.selectedRunId}
            onSelect={(runId) => dispatch({ type: "run/select", runId })}
            onClear={() => dispatch({ type: "playbook/set", playbook })}
          />
        ) : null}
      </div>
    </section>
  );
}
