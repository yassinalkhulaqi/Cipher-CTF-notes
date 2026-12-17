import type { ReactElement } from "react";

import {
  formatNumber,
  type ChartGeometry,
  type ChartType,
  type MetricUnit,
} from "./types";

export interface MetricChartProps {
  chart: ChartType;
  geometry: ChartGeometry | null;
  value: number;
  unit: MetricUnit;
  label: string;
}

export function MetricChart({
  chart,
  geometry,
  value,
  unit,
  label,
}: MetricChartProps): ReactElement {
  if (chart === "stat" || geometry === null) {
    return (
      <div
        className="da-stat"
        role="status"
        aria-label={`${label}: ${formatNumber(value)} ${unit}`}
      >
        <span className="da-stat-value">{formatNumber(value)}</span>
        <span className="da-stat-unit">{unit}</span>
      </div>
    );
  }
  if (geometry.kind === "bar") {
    return (
      <svg
        className="da-chart"
        role="img"
        aria-label={`${label} bar chart`}
        viewBox={`0 0 ${geometry.width} ${geometry.height}`}
        preserveAspectRatio="none"
      >
        {geometry.bars.map((bar) => (
          <rect
            key={bar.index}
            className="da-bar"
            x={bar.x}
            y={bar.y}
            width={bar.width}
            height={bar.height}
            rx={1}
          >
            <title>{`${bar.key}: ${formatNumber(bar.value)}`}</title>
          </rect>
        ))}
      </svg>
    );
  }
  if (geometry.kind === "donut") {
    return (
      <svg
        className="da-chart"
        role="img"
        aria-label={`${label} donut chart`}
        viewBox={`0 0 ${geometry.centerX * 2} ${geometry.centerY * 2}`}
      >
        {geometry.arcs.map((arc) =>
          arc.path === "" ? null : (
            <path key={arc.index} className="da-arc" d={arc.path}>
              <title>{`${arc.label}: ${formatNumber(arc.value)}`}</title>
            </path>
          ),
        )}
      </svg>
    );
  }
  return (
    <svg
      className="da-chart"
      role="img"
      aria-label={`${label} ${geometry.kind} chart`}
      viewBox={`0 0 ${geometry.width} ${geometry.height}`}
      preserveAspectRatio="none"
    >
      <path className="da-line" d={geometry.path} fill="none" />
      {geometry.kind === "line"
        ? geometry.points.map((point) => (
            <circle
              key={point.index}
              className="da-dot"
              cx={point.x}
              cy={point.y}
              r={2}
            >
              <title>{`${point.key}: ${formatNumber(point.value)}`}</title>
            </circle>
          ))
        : null}
    </svg>
  );
}

export function chartLabel(chart: ChartType): string {
  switch (chart) {
    case "bar":
      return "Bar chart";
    case "line":
      return "Line chart";
    case "sparkline":
      return "Sparkline";
    case "donut":
      return "Donut chart";
    default:
      return "Statistic";
  }
}
