import { useState, type ReactElement } from "react";

import "./dashboard-analytics.css";

import { GoalCard } from "./GoalCard";
import { SeriesPanel } from "./SeriesPanel";
import { WidgetCard } from "./WidgetCard";
import { WidgetEditor } from "./WidgetEditor";
import { exportSeries } from "./export";
import {
  canRedo,
  canUndo,
  dashboardMetrics,
  goalProgress,
  seriesList,
  useAnalyticsStore,
} from "./state";
import {
  ExportFormat,
  MetricUnit,
  makeGoal,
  makeSample,
  makeSeries,
  makeWidget,
  type MetricSeries,
  type Widget,
} from "./types";

const DEMO_SERIES: readonly MetricSeries[] = [
  makeSeries({
    name: "findings",
    unit: MetricUnit.COUNT,
    description: "Findings triaged per day",
    samples: [
      makeSample({
        sequence: 0,
        value: 3,
        date: "2026-01-05",
        dimensions: { severity: "high" },
      }),
      makeSample({
        sequence: 1,
        value: 5,
        date: "2026-01-06",
        dimensions: { severity: "medium" },
      }),
      makeSample({
        sequence: 2,
        value: 4,
        date: "2026-01-07",
        dimensions: { severity: "low" },
      }),
      makeSample({
        sequence: 3,
        value: 9,
        date: "2026-01-09",
        dimensions: { severity: "high" },
      }),
      makeSample({
        sequence: 4,
        value: 2,
        date: "2026-01-12",
        dimensions: { severity: "medium" },
      }),
    ],
  }),
  makeSeries({
    name: "cvss",
    unit: MetricUnit.SCORE,
    description: "Mean CVSS",
    samples: [
      makeSample({ sequence: 0, value: 5.4, date: "2026-01-05" }),
      makeSample({ sequence: 1, value: 6.1, date: "2026-01-06" }),
      makeSample({ sequence: 2, value: 4.8, date: "2026-01-07" }),
      makeSample({ sequence: 3, value: 7.2, date: "2026-01-09" }),
      makeSample({ sequence: 4, value: 6.6, date: "2026-01-12" }),
    ],
  }),
  makeSeries({
    name: "tickets",
    unit: MetricUnit.COUNT,
    description: "Open remediation tickets",
    samples: [
      makeSample({ sequence: 0, value: 12, date: "2026-01-05" }),
      makeSample({ sequence: 1, value: 10, date: "2026-01-06" }),
      makeSample({ sequence: 2, value: 9, date: "2026-01-07" }),
      makeSample({ sequence: 3, value: 8, date: "2026-01-09" }),
    ],
  }),
];

const DEMO_WIDGETS: readonly Widget[] = [
  makeWidget({
    id: "findings-bar",
    title: "Findings by day",
    metric: "findings",
    chart: "bar",
    span: 2,
  }),
  makeWidget({
    id: "cvss-line",
    title: "Mean CVSS",
    metric: "cvss",
    chart: "line",
    span: 2,
  }),
  makeWidget({
    id: "tickets-spark",
    title: "Open tickets",
    metric: "tickets",
    chart: "sparkline",
    span: 1,
  }),
  makeWidget({
    id: "findings-donut",
    title: "Findings share",
    metric: "findings",
    chart: "donut",
    span: 1,
  }),
];

const COLUMN_CHOICES: readonly number[] = [1, 2, 3, 4, 6, 8, 12];

export function DashboardAnalytics(): ReactElement {
  const state = useAnalyticsStore((store) => store.state);
  const dispatch = useAnalyticsStore((store) => store.dispatch);
  const undo = useAnalyticsStore((store) => store.undo);
  const redo = useAnalyticsStore((store) => store.redo);
  const [editorOpen, setEditorOpen] = useState(false);
  const [editing, setEditing] = useState<Widget | null>(null);
  const [exportFormat, setExportFormat] = useState<ExportFormat>(
    ExportFormat.CSV,
  );

  const series = seriesList(state);
  const metrics = dashboardMetrics(state);
  const progresses = goalProgress(state);
  const selected =
    state.selected === null ? null : (state.series[state.selected] ?? null);
  const units = new Map(series.map((entry) => [entry.name, entry.unit]));
  const exportPreview =
    selected === null ? "" : exportSeries(selected, exportFormat);

  const openEditor = (widget: Widget | null): void => {
    setEditing(widget);
    setEditorOpen(true);
  };

  const saveWidget = (widget: Widget): void => {
    dispatch({ type: "widget/add", widget });
    setEditorOpen(false);
    setEditing(null);
  };

  const seedDemo = (): void => {
    for (const entry of DEMO_SERIES) {
      dispatch({ type: "series/add", series: entry });
    }
    for (const widget of DEMO_WIDGETS) {
      dispatch({ type: "widget/add", widget });
    }
    dispatch({
      type: "goal/set",
      goal: makeGoal({ id: "triage-all", metric: "findings", target: 20 }),
    });
  };

  const trackSelected = (): void => {
    if (selected === null) return;
    const latest = selected.samples[selected.samples.length - 1];
    const target = Math.max(1, Math.round((latest?.value ?? 1) * 1.2));
    dispatch({
      type: "goal/set",
      goal: makeGoal({
        id: `goal-${selected.name.replace(/[^a-z0-9]+/g, "-")}`,
        metric: selected.name,
        target,
        title: selected.name,
      }),
    });
  };

  return (
    <section className="da-root" aria-label="Dashboard analytics">
      <header className="da-header">
        <div>
          <h2>{state.dashboard.title}</h2>
          <p className="da-subtitle">
            {series.length} series · {metrics.length} widgets ·{" "}
            {progresses.length} goals
          </p>
        </div>
        <div
          className="da-toolbar"
          role="toolbar"
          aria-label="Dashboard controls"
        >
          <div className="da-field">
            <label htmlFor="da-columns">Columns</label>
            <select
              id="da-columns"
              value={state.dashboard.columns}
              onChange={(event) =>
                dispatch({
                  type: "dashboard/columns",
                  columns: Number(event.target.value),
                })
              }
            >
              {COLUMN_CHOICES.map((entry) => (
                <option key={entry} value={entry}>
                  {entry}
                </option>
              ))}
            </select>
          </div>
          <div className="da-field">
            <label htmlFor="da-aggregation">Aggregation</label>
            <select
              id="da-aggregation"
              value={state.aggregation}
              onChange={(event) =>
                dispatch({
                  type: "aggregation/set",
                  kind: event.target.value as typeof state.aggregation,
                })
              }
            >
              {["mean", "median", "sum", "max", "p90", "moving-average"].map(
                (entry) => (
                  <option key={entry} value={entry}>
                    {entry}
                  </option>
                ),
              )}
            </select>
          </div>
          <div className="da-field">
            <label htmlFor="da-chart">Chart</label>
            <select
              id="da-chart"
              value={state.chart}
              onChange={(event) =>
                dispatch({
                  type: "chart/set",
                  chart: event.target.value as typeof state.chart,
                })
              }
            >
              {["bar", "line", "sparkline", "donut", "stat"].map((entry) => (
                <option key={entry} value={entry}>
                  {entry}
                </option>
              ))}
            </select>
          </div>
          <button
            type="button"
            className="da-button"
            onClick={() => openEditor(null)}
            disabled={series.length === 0}
          >
            Add widget
          </button>
          <button
            type="button"
            className="da-button"
            onClick={undo}
            disabled={!canUndo(state)}
          >
            Undo
          </button>
          <button
            type="button"
            className="da-button"
            onClick={redo}
            disabled={!canRedo(state)}
          >
            Redo
          </button>
        </div>
      </header>

      {series.length === 0 ? (
        <div className="da-empty-state" role="status">
          <p>No analytics data loaded.</p>
          <button type="button" className="da-button" onClick={seedDemo}>
            Load demo data
          </button>
        </div>
      ) : (
        <div className="da-body">
          <SeriesPanel
            series={series}
            selected={state.selected}
            onSelect={(name) => dispatch({ type: "series/select", name })}
            onRecord={(name, value) =>
              dispatch({ type: "series/record", name, value })
            }
            onRemove={(name) => dispatch({ type: "series/remove", name })}
          />
          <div className="da-main">
            {editorOpen ? (
              <WidgetEditor
                series={series}
                initial={editing}
                columns={state.dashboard.columns}
                onSave={saveWidget}
                onCancel={() => {
                  setEditorOpen(false);
                  setEditing(null);
                }}
              />
            ) : null}
            <div
              className="da-grid"
              style={{
                gridTemplateColumns: `repeat(${state.dashboard.columns}, minmax(0, 1fr))`,
              }}
              role="list"
              aria-label="Dashboard widgets"
            >
              {metrics.map((entry) => (
                <WidgetCard
                  key={entry.widget.id}
                  entry={entry}
                  unit={units.get(entry.widget.metric) ?? MetricUnit.COUNT}
                  onEdit={(id) => {
                    const widget = state.dashboard.widgets.find(
                      (item) => item.id === id,
                    );
                    openEditor(widget ?? null);
                  }}
                  onRemove={(id) => dispatch({ type: "widget/remove", id })}
                  onMove={(id, row, column) =>
                    dispatch({ type: "widget/move", id, row, column })
                  }
                />
              ))}
            </div>
            {metrics.length === 0 ? (
              <p className="da-empty">No widgets yet. Add one to begin.</p>
            ) : null}

            <section className="da-goals" aria-label="Goals">
              <header className="da-goals-header">
                <h3>Goals</h3>
                <button
                  type="button"
                  className="da-button"
                  onClick={trackSelected}
                  disabled={selected === null}
                >
                  Track selected metric
                </button>
              </header>
              {progresses.length === 0 ? (
                <p className="da-empty">No goals tracked.</p>
              ) : (
                <div className="da-goal-list">
                  {progresses.map((progress) => (
                    <GoalCard key={progress.id} progress={progress} />
                  ))}
                </div>
              )}
            </section>

            <details className="da-export">
              <summary>Export preview</summary>
              <div className="da-field">
                <label htmlFor="da-export-format">Format</label>
                <select
                  id="da-export-format"
                  value={exportFormat}
                  onChange={(event) =>
                    setExportFormat(event.target.value as ExportFormat)
                  }
                >
                  <option value={ExportFormat.CSV}>csv</option>
                  <option value={ExportFormat.JSON}>json</option>
                </select>
              </div>
              <pre aria-label="Export preview">
                {exportPreview === ""
                  ? "Select a series to preview"
                  : exportPreview}
              </pre>
            </details>
          </div>
        </div>
      )}
    </section>
  );
}
