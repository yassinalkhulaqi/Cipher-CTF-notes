import type { ReactElement } from "react";

import { MetricChart, chartLabel } from "./MetricChart";
import type { WidgetMetrics } from "./state";
import { formatNumber, type MetricUnit } from "./types";

export interface WidgetCardProps {
  entry: WidgetMetrics;
  unit: MetricUnit;
  onEdit: (id: string) => void;
  onRemove: (id: string) => void;
  onMove: (id: string, row: number, column: number) => void;
}

export function WidgetCard({
  entry,
  unit,
  onEdit,
  onRemove,
  onMove,
}: WidgetCardProps): ReactElement {
  const { widget, placement, aggregate } = entry;
  const titleId = `da-widget-${widget.id}-title`;
  return (
    <article
      className="da-widget"
      aria-labelledby={titleId}
      style={{ gridColumn: `span ${placement.span}` }}
    >
      <header className="da-widget-header">
        <div>
          <h3 id={titleId}>{widget.title}</h3>
          <p className="da-widget-metric">
            {widget.metric} · {chartLabel(widget.chart)}
          </p>
        </div>
        <span className="da-widget-value" aria-label="Aggregate value">
          {formatNumber(aggregate.value)}
        </span>
      </header>
      {entry.available ? (
        <MetricChart
          chart={widget.chart}
          geometry={entry.geometry}
          value={aggregate.value}
          unit={unit}
          label={widget.title}
        />
      ) : (
        <p className="da-empty" role="status">
          {entry.error}
        </p>
      )}
      {entry.error !== "" && entry.available ? (
        <p className="da-error" role="status">
          {entry.error}
        </p>
      ) : null}
      <footer className="da-widget-footer">
        <span className="da-widget-aggregation">
          {aggregate.kind} · {aggregate.count} samples
        </span>
        <div
          className="da-widget-actions"
          role="group"
          aria-label={`${widget.title} actions`}
        >
          <button
            type="button"
            className="da-button"
            onClick={() => onEdit(widget.id)}
            aria-label={`Edit ${widget.title}`}
          >
            Edit
          </button>
          <button
            type="button"
            className="da-button"
            onClick={() =>
              onMove(
                widget.id,
                placement.row,
                Math.max(0, placement.column - 1),
              )
            }
            aria-label={`Move ${widget.title} left`}
          >
            ←
          </button>
          <button
            type="button"
            className="da-button"
            onClick={() =>
              onMove(widget.id, placement.row, placement.column + 1)
            }
            aria-label={`Move ${widget.title} right`}
          >
            →
          </button>
          <button
            type="button"
            className="da-button"
            onClick={() =>
              onMove(widget.id, placement.row + 1, placement.column)
            }
            aria-label={`Move ${widget.title} down`}
          >
            ↓
          </button>
          <button
            type="button"
            className="da-button da-button-danger"
            onClick={() => onRemove(widget.id)}
            aria-label={`Remove ${widget.title}`}
          >
            Remove
          </button>
        </div>
      </footer>
    </article>
  );
}
