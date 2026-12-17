import { useState, type FormEvent, type ReactElement } from "react";

import {
  AGGREGATION_KINDS,
  CHART_TYPES,
  DEFAULT_WIDGET_LIMIT,
  MAX_GRID_COLUMNS,
  makeWidget,
  type AggregationKind,
  type ChartType,
  type MetricSeries,
  type Widget,
} from "./types";

export interface WidgetEditorProps {
  series: readonly MetricSeries[];
  initial: Widget | null;
  columns: number;
  onSave: (widget: Widget) => void;
  onCancel: () => void;
}

export function WidgetEditor({
  series,
  initial,
  columns,
  onSave,
  onCancel,
}: WidgetEditorProps): ReactElement {
  const [title, setTitle] = useState(initial?.title ?? "");
  const [metric, setMetric] = useState(
    initial?.metric ?? series[0]?.name ?? "",
  );
  const [chart, setChart] = useState<ChartType>(initial?.chart ?? "bar");
  const [aggregation, setAggregation] = useState<AggregationKind>(
    initial?.aggregation ?? "mean",
  );
  const [span, setSpan] = useState(initial?.span ?? 1);
  const [limit, setLimit] = useState(initial?.limit ?? DEFAULT_WIDGET_LIMIT);
  const [error, setError] = useState("");

  const submit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    try {
      const widget = makeWidget({
        id: initial?.id ?? `widget-${series.length + 1}`,
        title,
        metric,
        chart,
        aggregation,
        span,
        limit,
        row: initial?.row ?? 0,
        column: initial?.column ?? 0,
      });
      onSave(widget);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Invalid widget");
    }
  };

  return (
    <form className="da-editor" onSubmit={submit} aria-label="Widget editor">
      <h3>{initial === null ? "New widget" : `Edit ${initial.title}`}</h3>
      <div className="da-editor-grid">
        <div className="da-field">
          <label htmlFor="da-widget-title">Title</label>
          <input
            id="da-widget-title"
            value={title}
            required
            onChange={(event) => setTitle(event.target.value)}
          />
        </div>
        <div className="da-field">
          <label htmlFor="da-widget-metric">Metric</label>
          <select
            id="da-widget-metric"
            value={metric}
            onChange={(event) => setMetric(event.target.value)}
          >
            {series.length === 0 ? <option value="">No series</option> : null}
            {series.map((entry) => (
              <option key={entry.name} value={entry.name}>
                {entry.name}
              </option>
            ))}
          </select>
        </div>
        <div className="da-field">
          <label htmlFor="da-widget-chart">Chart</label>
          <select
            id="da-widget-chart"
            value={chart}
            onChange={(event) => setChart(event.target.value as ChartType)}
          >
            {CHART_TYPES.map((entry) => (
              <option key={entry} value={entry}>
                {entry}
              </option>
            ))}
          </select>
        </div>
        <div className="da-field">
          <label htmlFor="da-widget-aggregation">Aggregation</label>
          <select
            id="da-widget-aggregation"
            value={aggregation}
            onChange={(event) =>
              setAggregation(event.target.value as AggregationKind)
            }
          >
            {AGGREGATION_KINDS.map((entry) => (
              <option key={entry} value={entry}>
                {entry}
              </option>
            ))}
          </select>
        </div>
        <div className="da-field">
          <label htmlFor="da-widget-span">Span</label>
          <input
            id="da-widget-span"
            type="number"
            min={1}
            max={Math.min(columns, MAX_GRID_COLUMNS)}
            value={span}
            onChange={(event) => setSpan(Number(event.target.value))}
          />
        </div>
        <div className="da-field">
          <label htmlFor="da-widget-limit">Sample limit</label>
          <input
            id="da-widget-limit"
            type="number"
            min={1}
            max={1000}
            value={limit}
            onChange={(event) => setLimit(Number(event.target.value))}
          />
        </div>
      </div>
      {error === "" ? null : (
        <p className="da-error" role="alert">
          {error}
        </p>
      )}
      <div className="da-editor-actions">
        <button type="submit" className="da-button">
          Save widget
        </button>
        <button type="button" className="da-button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
