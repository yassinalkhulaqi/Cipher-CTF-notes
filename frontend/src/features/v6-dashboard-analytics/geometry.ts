import {
  ChartType,
  formatNumber,
  type BarGeometry,
  type BarRect,
  type ChartGeometry,
  type ChartPoint,
  type DonutArc,
  type DonutGeometry,
  type LineGeometry,
  type MetricSeries,
  type SparklineGeometry,
} from "./types";

export const DEFAULT_CHART_WIDTH = 320;
export const DEFAULT_CHART_HEIGHT = 180;
export const DEFAULT_SPARK_WIDTH = 120;
export const DEFAULT_SPARK_HEIGHT = 28;
export const DEFAULT_DONUT_RADIUS = 48;
export const DEFAULT_DONUT_THICKNESS = 16;

export interface ChartOptions {
  keys?: readonly string[];
  width?: number;
  height?: number;
  padding?: number;
  gap?: number;
}

export interface DonutOptions {
  labels?: readonly string[];
  radius?: number;
  thickness?: number;
  centerX?: number;
  centerY?: number;
  startAngle?: number;
}

function numbers(values: readonly number[]): number[] {
  return values.map((value) => {
    if (!Number.isFinite(value)) throw new Error("Chart value must be finite");
    return value;
  });
}

function labelsFor(count: number, keys: readonly string[]): string[] {
  return keys.length === count
    ? keys.map((key) => String(key))
    : Array.from({ length: count }, (_, index) => String(index));
}

function extent(values: readonly number[]): [number, number] {
  if (values.length === 0) return [0, 0];
  return [Math.min(0, ...values), Math.max(0, ...values)];
}

function scale(value: number, low: number, high: number, size: number): number {
  const span = high - low;
  return span <= 1e-9 ? size / 2 : ((value - low) / span) * size;
}

function positive(value: number, label: string): number {
  if (!Number.isFinite(value) || value <= 0) {
    throw new Error(`${label} must be positive`);
  }
  return value;
}

export function barGeometry(
  values: readonly number[],
  options: ChartOptions = {},
): BarGeometry {
  const entries = numbers(values);
  const width = positive(options.width ?? DEFAULT_CHART_WIDTH, "Chart width");
  const height = positive(
    options.height ?? DEFAULT_CHART_HEIGHT,
    "Chart height",
  );
  const padding = options.padding ?? 8;
  const gap = options.gap ?? 4;
  if (padding < 0 || padding * 2 >= height) {
    throw new Error("Chart padding must leave a positive plotting area");
  }
  const [low, high] = extent(entries);
  const plotHeight = height - 2 * padding;
  const baseline = padding + plotHeight - scale(0, low, high, plotHeight);
  if (entries.length === 0) {
    return {
      kind: ChartType.BAR,
      bars: [],
      width,
      height,
      maxValue: 0,
      baseline,
    };
  }
  const plotWidth = width - 2 * padding;
  const slot = plotWidth / entries.length;
  const barWidth = Math.max(1, slot - gap);
  const peak = Math.max(...entries.map((entry) => Math.abs(entry))) || 1;
  const keys = labelsFor(entries.length, options.keys ?? []);
  const bars: BarRect[] = entries.map((entry, index) => {
    const top =
      padding + plotHeight - scale(Math.max(entry, 0), low, high, plotHeight);
    const bottom =
      padding + plotHeight - scale(Math.min(entry, 0), low, high, plotHeight);
    return {
      index,
      key: keys[index],
      value: entry,
      x: padding + index * slot + gap / 2,
      y: Math.min(top, bottom),
      width: barWidth,
      height: Math.abs(bottom - top),
      ratio: Math.abs(entry) / peak,
    };
  });
  return { kind: ChartType.BAR, bars, width, height, maxValue: high, baseline };
}

function linePoints(
  values: readonly number[],
  keys: readonly string[],
  width: number,
  height: number,
  padding: number,
): { points: ChartPoint[]; low: number; high: number } {
  const [low, high] = extent(values);
  const plotWidth = width - 2 * padding;
  const plotHeight = height - 2 * padding;
  const points = values.map((value, index) => ({
    index,
    key: keys[index],
    value,
    x:
      values.length === 1
        ? padding + plotWidth / 2
        : padding + (index * plotWidth) / (values.length - 1),
    y: padding + plotHeight - scale(value, low, high, plotHeight),
  }));
  return { points, low, high };
}

export function pathFromPoints(points: readonly ChartPoint[]): string {
  if (points.length === 0) return "";
  const [first, ...rest] = points;
  return [
    `M ${formatNumber(first.x)},${formatNumber(first.y)}`,
    ...rest.map(
      (point) => `L ${formatNumber(point.x)},${formatNumber(point.y)}`,
    ),
  ].join(" ");
}

export function lineGeometry(
  values: readonly number[],
  options: ChartOptions = {},
): LineGeometry {
  const entries = numbers(values);
  const width = positive(options.width ?? DEFAULT_CHART_WIDTH, "Chart width");
  const height = positive(
    options.height ?? DEFAULT_CHART_HEIGHT,
    "Chart height",
  );
  const padding = options.padding ?? 8;
  if (padding < 0 || padding * 2 >= width || padding * 2 >= height) {
    throw new Error("Chart padding must leave a positive plotting area");
  }
  const { points, low, high } = linePoints(
    entries,
    labelsFor(entries.length, options.keys ?? []),
    width,
    height,
    padding,
  );
  return {
    kind: ChartType.LINE,
    points,
    path: pathFromPoints(points),
    width,
    height,
    minValue: low,
    maxValue: high,
  };
}

export function sparklineGeometry(
  values: readonly number[],
  options: ChartOptions = {},
): SparklineGeometry {
  const entries = numbers(values);
  const width = positive(
    options.width ?? DEFAULT_SPARK_WIDTH,
    "Sparkline width",
  );
  const height = positive(
    options.height ?? DEFAULT_SPARK_HEIGHT,
    "Sparkline height",
  );
  const padding = options.padding ?? 2;
  if (padding < 0 || padding * 2 >= width || padding * 2 >= height) {
    throw new Error("Sparkline padding must leave a positive plotting area");
  }
  const { points, low, high } = linePoints(
    entries,
    labelsFor(entries.length, options.keys ?? []),
    width,
    height,
    padding,
  );
  return {
    kind: ChartType.SPARKLINE,
    points,
    path: pathFromPoints(points),
    width,
    height,
    minValue: low,
    maxValue: high,
  };
}

export function polarPoint(
  centerX: number,
  centerY: number,
  radius: number,
  angle: number,
): [number, number] {
  const radians = (angle * Math.PI) / 180;
  return [
    centerX + radius * Math.cos(radians),
    centerY + radius * Math.sin(radians),
  ];
}

function fullRing(
  centerX: number,
  centerY: number,
  outer: number,
  inner: number,
): string {
  const outerRing =
    `M ${formatNumber(centerX + outer)},${formatNumber(centerY)} ` +
    `A ${formatNumber(outer)},${formatNumber(outer)} 0 1,1 ` +
    `${formatNumber(centerX - outer)},${formatNumber(centerY)} ` +
    `A ${formatNumber(outer)},${formatNumber(outer)} 0 1,1 ` +
    `${formatNumber(centerX + outer)},${formatNumber(centerY)}`;
  const innerRing =
    `L ${formatNumber(centerX + inner)},${formatNumber(centerY)} ` +
    `A ${formatNumber(inner)},${formatNumber(inner)} 0 1,0 ` +
    `${formatNumber(centerX - inner)},${formatNumber(centerY)} ` +
    `A ${formatNumber(inner)},${formatNumber(inner)} 0 1,0 ` +
    `${formatNumber(centerX + inner)},${formatNumber(centerY)} Z`;
  return `${outerRing} ${innerRing}`;
}

export function ringSegmentPath(
  centerX: number,
  centerY: number,
  outer: number,
  inner: number,
  startAngle: number,
  endAngle: number,
): string {
  if (inner <= 0 || outer <= inner) {
    throw new Error("Ring radii must satisfy 0 < inner < outer");
  }
  const sweep = endAngle - startAngle;
  if (sweep >= 359.999) return fullRing(centerX, centerY, outer, inner);
  const large = sweep > 180 ? 1 : 0;
  const [x1o, y1o] = polarPoint(centerX, centerY, outer, startAngle);
  const [x2o, y2o] = polarPoint(centerX, centerY, outer, endAngle);
  const [x1i, y1i] = polarPoint(centerX, centerY, inner, startAngle);
  const [x2i, y2i] = polarPoint(centerX, centerY, inner, endAngle);
  const outerArc =
    `A ${formatNumber(outer)},${formatNumber(outer)} 0 ${large},1 ` +
    `${formatNumber(x2o)},${formatNumber(y2o)}`;
  const innerArc =
    `A ${formatNumber(inner)},${formatNumber(inner)} 0 ${large},0 ` +
    `${formatNumber(x1i)},${formatNumber(y1i)}`;
  return (
    `M ${formatNumber(x1o)},${formatNumber(y1o)} ${outerArc} ` +
    `L ${formatNumber(x2i)},${formatNumber(y2i)} ${innerArc} Z`
  );
}

export function donutGeometry(
  values: readonly number[],
  options: DonutOptions = {},
): DonutGeometry {
  const entries = numbers(values);
  if (entries.some((entry) => entry < 0)) {
    throw new Error("Donut values must be non-negative");
  }
  const radius = positive(
    options.radius ?? DEFAULT_DONUT_RADIUS,
    "Donut radius",
  );
  const thickness = positive(
    options.thickness ?? DEFAULT_DONUT_THICKNESS,
    "Donut thickness",
  );
  if (thickness >= radius) {
    throw new Error("Donut thickness must be smaller than the radius");
  }
  const centerX = options.centerX ?? 60;
  const centerY = options.centerY ?? 60;
  const startAngle = options.startAngle ?? -90;
  const total = entries.reduce((sum, entry) => sum + entry, 0);
  const labels = labelsFor(entries.length, options.labels ?? []);
  const inner = radius - thickness;
  let cursor = startAngle;
  const arcs: DonutArc[] = entries.map((entry, index) => {
    const ratio = total <= 0 ? 0 : entry / total;
    const end = cursor + ratio * 360;
    const arc: DonutArc = {
      index,
      label: labels[index],
      value: entry,
      ratio,
      startAngle: cursor,
      endAngle: end,
      largeArc: ratio > 0.5,
      path:
        ratio <= 0
          ? ""
          : ringSegmentPath(centerX, centerY, radius, inner, cursor, end),
    };
    cursor = end;
    return arc;
  });
  return {
    kind: ChartType.DONUT,
    arcs,
    total,
    radius,
    thickness,
    centerX,
    centerY,
  };
}

export function geometryFor(
  chart: ChartType,
  values: readonly number[],
  options: ChartOptions & DonutOptions = {},
): ChartGeometry {
  switch (chart) {
    case ChartType.BAR:
      return barGeometry(values, options);
    case ChartType.LINE:
      return lineGeometry(values, options);
    case ChartType.SPARKLINE:
      return sparklineGeometry(values, options);
    case ChartType.DONUT:
      return donutGeometry(values, options);
    default:
      throw new Error("Stat widgets render a value, not geometry");
  }
}

export function keysForSeries(series: MetricSeries): string[] {
  return series.samples.map((sample) =>
    sample.label === "" ? String(sample.sequence) : sample.label,
  );
}

export function chartExtent(geometry: ChartGeometry): [number, number] {
  switch (geometry.kind) {
    case ChartType.BAR:
      return [0, geometry.maxValue];
    case ChartType.DONUT:
      return [0, geometry.total];
    default:
      return [geometry.minValue, geometry.maxValue];
  }
}

export function pointCount(geometry: ChartGeometry): number {
  switch (geometry.kind) {
    case ChartType.BAR:
      return geometry.bars.length;
    case ChartType.DONUT:
      return geometry.arcs.length;
    default:
      return geometry.points.length;
  }
}

export function geometrySummary(geometry: ChartGeometry | null): string {
  if (geometry === null) return "No geometry";
  switch (geometry.kind) {
    case ChartType.BAR:
      return `${geometry.bars.length} bars`;
    case ChartType.DONUT:
      return `${geometry.arcs.length} arcs`;
    default:
      return `${geometry.points.length} points`;
  }
}
