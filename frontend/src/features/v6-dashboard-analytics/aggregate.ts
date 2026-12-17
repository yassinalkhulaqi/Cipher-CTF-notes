import {
  AggregationKind,
  DEFAULT_MOVING_WINDOW,
  MAX_MOVING_WINDOW,
  UNASSIGNED_DIMENSION,
  aggregationPercentile,
  asFiniteNumber,
  isWindowedAggregation,
  parseDimensionKey,
  type AggregateResult,
  type GroupResult,
  type GroupSummary,
  type MetricSeries,
  type SeriesPoint,
  type SeriesStats,
} from "./types";

export function valuesOf(series: MetricSeries): number[] {
  return series.samples.map((sample) => sample.value);
}

export function sortedValues(values: readonly number[]): number[] {
  return values.map((value) => asFiniteNumber(value)).sort((a, b) => a - b);
}

export function total(values: readonly number[]): number {
  return values.reduce((sum, value) => sum + asFiniteNumber(value), 0);
}

export function mean(values: readonly number[]): number {
  return values.length === 0 ? 0 : total(values) / values.length;
}

export function percentile(values: readonly number[], rank: number): number {
  const score = asFiniteNumber(rank, "Percentile rank");
  if (score < 0 || score > 100) {
    throw new Error("Percentile rank must be between 0 and 100");
  }
  const entries = sortedValues(values);
  if (entries.length === 0) return 0;
  if (score <= 0) return entries[0];
  if (score >= 100) return entries[entries.length - 1];
  const position = ((entries.length - 1) * score) / 100;
  const lower = Math.floor(position);
  const upper = Math.ceil(position);
  if (lower === upper) return entries[lower];
  const weight = position - lower;
  return entries[lower] * (1 - weight) + entries[upper] * weight;
}

export function median(values: readonly number[]): number {
  return percentile(values, 50);
}

export function stddev(values: readonly number[]): number {
  if (values.length === 0) return 0;
  const average = mean(values);
  const variance =
    values.reduce((sum, value) => sum + (value - average) ** 2, 0) /
    values.length;
  return Math.sqrt(variance);
}

export function minimum(values: readonly number[]): number {
  const entries = sortedValues(values);
  return entries.length === 0 ? 0 : entries[0];
}

export function maximum(values: readonly number[]): number {
  const entries = sortedValues(values);
  return entries.length === 0 ? 0 : entries[entries.length - 1];
}

export function normalizeWindow(window: number): number {
  if (!Number.isInteger(window) || window < 1) {
    throw new Error("Window must be a positive integer");
  }
  if (window > MAX_MOVING_WINDOW) {
    throw new Error(`Window cannot exceed ${MAX_MOVING_WINDOW}`);
  }
  return window;
}

export function movingAverage(
  series: MetricSeries,
  window = DEFAULT_MOVING_WINDOW,
): SeriesPoint[] {
  const size = normalizeWindow(window);
  const values = valuesOf(series);
  if (size > values.length) return [];
  const points: SeriesPoint[] = [];
  for (let index = size - 1; index < values.length; index += 1) {
    const slice = values.slice(index - size + 1, index + 1);
    points.push({
      sequence: series.samples[index].sequence,
      value: mean(slice),
    });
  }
  return points;
}

export function rateOfChange(series: MetricSeries): SeriesPoint[] {
  const values = valuesOf(series);
  const points: SeriesPoint[] = [];
  for (let index = 1; index < values.length; index += 1) {
    const previous = values[index - 1];
    const current = values[index];
    points.push({
      sequence: series.samples[index].sequence,
      value: previous === 0 ? 0 : (current - previous) / Math.abs(previous),
    });
  }
  return points;
}

export function cumulativeSum(series: MetricSeries): SeriesPoint[] {
  const points: SeriesPoint[] = [];
  let running = 0;
  for (const sample of series.samples) {
    running += sample.value;
    points.push({ sequence: sample.sequence, value: running });
  }
  return points;
}

function pointsFor(
  series: MetricSeries,
  kind: AggregationKind,
  window: number,
): SeriesPoint[] {
  switch (kind) {
    case AggregationKind.MOVING_AVERAGE:
      return movingAverage(series, window);
    case AggregationKind.RATE_OF_CHANGE:
      return rateOfChange(series);
    case AggregationKind.CUMULATIVE_SUM:
      return cumulativeSum(series);
    default:
      return [];
  }
}

export function aggregate(
  series: MetricSeries,
  kind: AggregationKind = AggregationKind.MEAN,
  window = DEFAULT_MOVING_WINDOW,
): AggregateResult {
  const values = valuesOf(series);
  const rank = aggregationPercentile(kind);
  if (isWindowedAggregation(kind) || rank === null) {
    if (
      kind === AggregationKind.MOVING_AVERAGE ||
      kind === AggregationKind.RATE_OF_CHANGE ||
      kind === AggregationKind.CUMULATIVE_SUM
    ) {
      const points = pointsFor(series, kind, window);
      return {
        series: series.name,
        kind,
        value: points.length === 0 ? 0 : points[points.length - 1].value,
        count: points.length,
        window: isWindowedAggregation(kind) ? normalizeWindow(window) : 0,
        points,
      };
    }
  }
  let value: number;
  switch (kind) {
    case AggregationKind.COUNT:
      value = values.length;
      break;
    case AggregationKind.SUM:
      value = total(values);
      break;
    case AggregationKind.MEAN:
      value = mean(values);
      break;
    case AggregationKind.MEDIAN:
      value = median(values);
      break;
    case AggregationKind.MIN:
      value = minimum(values);
      break;
    case AggregationKind.MAX:
      value = maximum(values);
      break;
    case AggregationKind.STDDEV:
      value = stddev(values);
      break;
    default:
      value = rank === null ? 0 : percentile(values, rank);
      break;
  }
  return {
    series: series.name,
    kind,
    value,
    count: values.length,
    window: 0,
    points: [],
  };
}

export function aggregateMany(
  series: MetricSeries,
  kinds: readonly AggregationKind[],
  window = DEFAULT_MOVING_WINDOW,
): AggregateResult[] {
  return kinds.map((kind) => aggregate(series, kind, window));
}

export function aggregateValue(
  series: MetricSeries,
  kind: AggregationKind,
  window = DEFAULT_MOVING_WINDOW,
): number {
  return aggregate(series, kind, window).value;
}

export function summary(series: MetricSeries): SeriesStats {
  const values = valuesOf(series);
  return {
    count: values.length,
    total: total(values),
    mean: mean(values),
    median: median(values),
    min: minimum(values),
    max: maximum(values),
    p50: percentile(values, 50),
    p90: percentile(values, 90),
    p95: percentile(values, 95),
    p99: percentile(values, 99),
    stddev: stddev(values),
  };
}

export function groupBy(series: MetricSeries, dimension: string): GroupResult {
  const key = parseDimensionKey(dimension);
  const buckets = new Map<string, number[]>();
  let unassigned = 0;
  for (const sample of series.samples) {
    const value = sample.dimensions[key];
    if (value === undefined) {
      unassigned += 1;
      continue;
    }
    const entries = buckets.get(value) ?? [];
    entries.push(sample.value);
    buckets.set(value, entries);
  }
  const groups: GroupSummary[] = [...buckets.keys()].sort().map((value) => {
    const entries = buckets.get(value) ?? [];
    return {
      dimension: key,
      value,
      count: entries.length,
      total: total(entries),
      mean: mean(entries),
      min: minimum(entries),
      max: maximum(entries),
    };
  });
  return {
    series: series.name,
    dimension: key,
    groups,
    unassigned,
    count: groups.reduce((sum, group) => sum + group.count, unassigned),
  };
}

export function groupCounts(
  series: MetricSeries,
  dimension: string,
): Array<[string, number]> {
  return groupBy(series, dimension).groups.map((group) => [
    group.value,
    group.count,
  ]);
}

export function groupValue(result: GroupResult, value: string): number {
  const group = result.groups.find((entry) => entry.value === value);
  return group === undefined ? 0 : group.mean;
}

export function unassignedLabel(): string {
  return UNASSIGNED_DIMENSION;
}

export function minMaxScale(values: readonly number[]): number[] {
  if (values.length === 0) return [];
  const low = Math.min(...values);
  const high = Math.max(...values);
  if (high === low) return values.map(() => 0);
  return values.map((value) => (value - low) / (high - low));
}

export function zScores(values: readonly number[]): number[] {
  if (values.length === 0) return [];
  const average = mean(values);
  const deviation = stddev(values);
  if (deviation === 0) return values.map(() => 0);
  return values.map((value) => (value - average) / deviation);
}

export function outliers(values: readonly number[]): number[] {
  return zScores(values)
    .map((score, index) => (Math.abs(score) > 2 ? index : -1))
    .filter((index) => index >= 0);
}

export function bucketMean(values: readonly number[]): number {
  return mean(values);
}
