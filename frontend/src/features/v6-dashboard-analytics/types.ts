export const MetricUnit = {
  COUNT: "count",
  PERCENT: "percent",
  RATIO: "ratio",
  SECONDS: "seconds",
  BYTES: "bytes",
  SCORE: "score",
} as const;
export type MetricUnit = (typeof MetricUnit)[keyof typeof MetricUnit];
export const METRIC_UNITS: readonly MetricUnit[] = Object.values(MetricUnit);

export const AggregationKind = {
  COUNT: "count",
  SUM: "sum",
  MEAN: "mean",
  MEDIAN: "median",
  MIN: "min",
  MAX: "max",
  P50: "p50",
  P90: "p90",
  P95: "p95",
  P99: "p99",
  STDDEV: "stddev",
  MOVING_AVERAGE: "moving-average",
  RATE_OF_CHANGE: "rate-of-change",
  CUMULATIVE_SUM: "cumulative-sum",
} as const;
export type AggregationKind =
  (typeof AggregationKind)[keyof typeof AggregationKind];
export const AGGREGATION_KINDS: readonly AggregationKind[] =
  Object.values(AggregationKind);

export const BucketGranularity = {
  DAY: "day",
  WEEK: "week",
  MONTH: "month",
} as const;
export type BucketGranularity =
  (typeof BucketGranularity)[keyof typeof BucketGranularity];
export const BUCKET_GRANULARITIES: readonly BucketGranularity[] =
  Object.values(BucketGranularity);

export const GoalDirection = {
  INCREASE: "increase",
  DECREASE: "decrease",
} as const;
export type GoalDirection = (typeof GoalDirection)[keyof typeof GoalDirection];

export const GoalStatus = {
  OFF_TRACK: "off-track",
  AT_RISK: "at-risk",
  ON_TRACK: "on-track",
  MET: "met",
} as const;
export type GoalStatus = (typeof GoalStatus)[keyof typeof GoalStatus];

export const ChartType = {
  BAR: "bar",
  LINE: "line",
  SPARKLINE: "sparkline",
  DONUT: "donut",
  STAT: "stat",
} as const;
export type ChartType = (typeof ChartType)[keyof typeof ChartType];
export const CHART_TYPES: readonly ChartType[] = Object.values(ChartType);

export const ExportFormat = {
  CSV: "csv",
  JSON: "json",
} as const;
export type ExportFormat = (typeof ExportFormat)[keyof typeof ExportFormat];

export const ANALYTICS_VERSION = "6.0";
export const MAX_SERIES_NAME = 64;
export const MAX_SAMPLES = 10_000;
export const MAX_DIMENSIONS = 8;
export const MAX_DIMENSION_VALUE = 64;
export const MAX_LABEL_LENGTH = 120;
export const MAX_WIDGETS = 64;
export const MAX_GRID_COLUMNS = 12;
export const MAX_GRID_ROWS = 100;
export const DEFAULT_GRID_COLUMNS = 4;
export const DEFAULT_WIDGET_LIMIT = 24;
export const DEFAULT_MOVING_WINDOW = 3;
export const MAX_MOVING_WINDOW = 100;
export const UNASSIGNED_DIMENSION = "__unassigned__";

const SERIES_PATTERN = /^[a-z0-9][a-z0-9._-]{0,63}$/;
const DIMENSION_PATTERN = /^[a-z][a-z0-9_]{0,31}$/;
const WIDGET_PATTERN = /^[a-z0-9][a-z0-9-]{0,47}$/;
const DATE_PATTERN = /^\d{4}-\d{2}-\d{2}$/;

export interface ValidationIssue {
  code: string;
  message: string;
  path: string;
}

export function validationIssue(
  code: string,
  message: string,
  path = "",
): ValidationIssue {
  if (code.trim().length === 0 || message.trim().length === 0) {
    throw new Error("Validation issue code and message cannot be blank");
  }
  return { code, message, path };
}

export function formatIssue(issue: ValidationIssue): string {
  return issue.path
    ? `${issue.path}: ${issue.code} (${issue.message})`
    : `${issue.code}: ${issue.message}`;
}

export function issuesAt(
  issues: readonly ValidationIssue[],
  path: string,
): ValidationIssue[] {
  return issues.filter((issue) => issue.path === path);
}

export function firstIssue(
  issues: readonly ValidationIssue[],
): ValidationIssue | null {
  return issues.length === 0 ? null : issues[0];
}

export function issuesSummary(issues: readonly ValidationIssue[]): string {
  const first = firstIssue(issues);
  return first === null
    ? "No issues"
    : `${issues.length} issue${issues.length === 1 ? "" : "s"}: ${formatIssue(first)}`;
}

export type JsonValue =
  | string
  | number
  | boolean
  | null
  | JsonValue[]
  | { [key: string]: JsonValue };

export function jsonNormalize(value: unknown): JsonValue {
  if (
    value === null ||
    typeof value === "boolean" ||
    typeof value === "string"
  ) {
    return value;
  }
  if (typeof value === "number") {
    return Number.isFinite(value) ? value : null;
  }
  if (Array.isArray(value)) {
    return value.map((entry) => jsonNormalize(entry));
  }
  if (typeof value === "object") {
    const result: { [key: string]: JsonValue } = {};
    for (const key of Object.keys(value as Record<string, unknown>).sort()) {
      result[key] = jsonNormalize((value as Record<string, unknown>)[key]);
    }
    return result;
  }
  return String(value);
}

export function canonicalJson(value: unknown): string {
  return JSON.stringify(jsonNormalize(value));
}

export function stableChecksum(value: unknown): string {
  const text = canonicalJson(value);
  let hash = 2166136261;
  for (let index = 0; index < text.length; index += 1) {
    hash ^= text.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return (hash >>> 0).toString(16).padStart(8, "0");
}

export function asFiniteNumber(value: unknown, label = "value"): number {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw new Error(`${label} must be a finite number`);
  }
  return value;
}

export function nonNegativeInt(value: unknown, label: string): number {
  if (typeof value !== "number" || !Number.isInteger(value) || value < 0) {
    throw new Error(`${label} must be a non-negative integer`);
  }
  return value;
}

export function positiveInt(value: unknown, label: string): number {
  if (typeof value !== "number" || !Number.isInteger(value) || value < 1) {
    throw new Error(`${label} must be a positive integer`);
  }
  return value;
}

export function formatNumber(value: number, places = 2): string {
  if (!Number.isFinite(value)) return "0";
  const text = value.toFixed(places).replace(/0+$/, "").replace(/\.$/, "");
  return text === "" || text === "-0" ? "0" : text;
}

export function parseSeriesName(raw: unknown): string {
  if (typeof raw !== "string") {
    throw new Error("Series name must be a string");
  }
  const normalized = raw.trim().toLowerCase();
  if (normalized.length === 0 || normalized.length > MAX_SERIES_NAME) {
    throw new Error(`Series name must be 1-${MAX_SERIES_NAME} characters`);
  }
  if (!SERIES_PATTERN.test(normalized)) {
    throw new Error(`Invalid series name: ${raw}`);
  }
  return normalized;
}

export function parseDimensionKey(raw: unknown): string {
  if (typeof raw !== "string") {
    throw new Error("Dimension key must be a string");
  }
  const normalized = raw.trim().toLowerCase();
  if (!DIMENSION_PATTERN.test(normalized)) {
    throw new Error(`Invalid dimension key: ${raw}`);
  }
  return normalized;
}

export function parseWidgetId(raw: unknown): string {
  if (typeof raw !== "string") {
    throw new Error("Widget id must be a string");
  }
  const normalized = raw.trim().toLowerCase();
  if (!WIDGET_PATTERN.test(normalized)) {
    throw new Error(`Invalid widget id: ${raw}`);
  }
  return normalized;
}

export function isEnumValue<T extends string>(
  values: readonly T[],
  value: unknown,
): value is T {
  return typeof value === "string" && values.includes(value as T);
}

function parseMember<T extends string>(
  values: readonly T[],
  value: unknown,
  label: string,
): T {
  const normalized =
    typeof value === "string"
      ? value.trim().toLowerCase().replace(/_/g, "-")
      : "";
  if (!isEnumValue(values, normalized)) {
    throw new Error(`Unknown ${label}: ${String(value)}`);
  }
  return normalized;
}

export function isMetricUnit(value: unknown): value is MetricUnit {
  return isEnumValue(METRIC_UNITS, value);
}

export function parseMetricUnit(value: unknown): MetricUnit {
  return parseMember(METRIC_UNITS, value, "metric unit");
}

export function isAggregationKind(value: unknown): value is AggregationKind {
  return isEnumValue(AGGREGATION_KINDS, value);
}

export function parseAggregationKind(value: unknown): AggregationKind {
  return parseMember(AGGREGATION_KINDS, value, "aggregation");
}

export function isBucketGranularity(
  value: unknown,
): value is BucketGranularity {
  return isEnumValue(BUCKET_GRANULARITIES, value);
}

export function parseBucketGranularity(value: unknown): BucketGranularity {
  return parseMember(BUCKET_GRANULARITIES, value, "bucket granularity");
}

export function isChartType(value: unknown): value is ChartType {
  return isEnumValue(CHART_TYPES, value);
}

export function parseChartType(value: unknown): ChartType {
  return parseMember(CHART_TYPES, value, "chart type");
}

export function isExportFormat(value: unknown): value is ExportFormat {
  return value === ExportFormat.CSV || value === ExportFormat.JSON;
}

export function parseExportFormat(value: unknown): ExportFormat {
  if (!isExportFormat(value)) {
    throw new Error(`Unknown export format: ${String(value)}`);
  }
  return value;
}

export function isGoalDirection(value: unknown): value is GoalDirection {
  return value === GoalDirection.INCREASE || value === GoalDirection.DECREASE;
}

export function parseGoalDirection(value: unknown): GoalDirection {
  if (!isGoalDirection(value)) {
    throw new Error(`Unknown goal direction: ${String(value)}`);
  }
  return value;
}

export function isGoalStatus(value: unknown): value is GoalStatus {
  return (
    value === GoalStatus.OFF_TRACK ||
    value === GoalStatus.AT_RISK ||
    value === GoalStatus.ON_TRACK ||
    value === GoalStatus.MET
  );
}

const GOAL_STATUS_RANK: Record<GoalStatus, number> = {
  [GoalStatus.OFF_TRACK]: 0,
  [GoalStatus.AT_RISK]: 1,
  [GoalStatus.ON_TRACK]: 2,
  [GoalStatus.MET]: 3,
};

export function goalStatusRank(status: GoalStatus): number {
  return GOAL_STATUS_RANK[status];
}

export function bestGoalStatus(statuses: readonly GoalStatus[]): GoalStatus {
  return statuses.reduce<GoalStatus>(
    (best, current) =>
      goalStatusRank(current) > goalStatusRank(best) ? current : best,
    GoalStatus.OFF_TRACK,
  );
}

export function isWindowedAggregation(kind: AggregationKind): boolean {
  return kind === AggregationKind.MOVING_AVERAGE;
}

export function aggregationPercentile(kind: AggregationKind): number | null {
  switch (kind) {
    case AggregationKind.P50:
      return 50;
    case AggregationKind.P90:
      return 90;
    case AggregationKind.P95:
      return 95;
    case AggregationKind.P99:
      return 99;
    default:
      return null;
  }
}

export interface DateParts {
  year: number;
  month: number;
  day: number;
}

export function parseDateText(raw: unknown): DateParts {
  if (typeof raw !== "string" || !DATE_PATTERN.test(raw.trim())) {
    throw new Error(`Date must use YYYY-MM-DD form: ${String(raw)}`);
  }
  const [year, month, day] = raw
    .trim()
    .split("-")
    .map((part) => Number.parseInt(part, 10));
  if (month < 1 || month > 12 || day < 1 || day > daysInMonth(year, month)) {
    throw new Error(`Invalid date: ${raw}`);
  }
  return { year, month, day };
}

export function formatDateParts(parts: DateParts): string {
  const month = String(parts.month).padStart(2, "0");
  const day = String(parts.day).padStart(2, "0");
  return `${String(parts.year).padStart(4, "0")}-${month}-${day}`;
}

export function isLeapYear(year: number): boolean {
  return (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0;
}

export function daysInMonth(year: number, month: number): number {
  if (month === 2) return isLeapYear(year) ? 29 : 28;
  return [4, 6, 9, 11].includes(month) ? 30 : 31;
}

export function dayNumber(parts: DateParts): number {
  return Math.floor(
    Date.UTC(parts.year, parts.month - 1, parts.day) / 86_400_000,
  );
}

export function dateFromDayNumber(day: number): DateParts {
  const stamp = new Date(day * 86_400_000);
  return {
    year: stamp.getUTCFullYear(),
    month: stamp.getUTCMonth() + 1,
    day: stamp.getUTCDate(),
  };
}

export function normalizeDate(raw: unknown): string {
  return formatDateParts(parseDateText(raw));
}

export function addDays(raw: unknown, days: number): string {
  const parts = parseDateText(raw);
  if (!Number.isInteger(days)) throw new Error("Day offset must be an integer");
  return formatDateParts(dateFromDayNumber(dayNumber(parts) + days));
}

export function weekdayIndex(raw: unknown): number {
  const parts = parseDateText(raw);
  const sundayBased = new Date(
    Date.UTC(parts.year, parts.month - 1, parts.day),
  ).getUTCDay();
  return (sundayBased + 6) % 7;
}

export function isoWeek(raw: unknown): { year: number; week: number } {
  const parts = parseDateText(raw);
  const current = dateFromDayNumber(dayNumber(parts));
  const thursdayDay = dayNumber(current) - weekdayIndex(raw) + 3;
  const thursday = dateFromDayNumber(thursdayDay);
  const jan1 = dayNumber({ year: thursday.year, month: 1, day: 1 });
  return {
    year: thursday.year,
    week: Math.floor((thursdayDay - jan1) / 7) + 1,
  };
}

export function normalizeDimensions(
  values: Record<string, unknown>,
): Record<string, string> {
  const keys = Object.keys(values);
  if (keys.length > MAX_DIMENSIONS) {
    throw new Error(`A sample supports at most ${MAX_DIMENSIONS} dimensions`);
  }
  const result: Record<string, string> = {};
  for (const key of keys.sort()) {
    const name = parseDimensionKey(key);
    const raw = values[key];
    if (typeof raw !== "string" || raw.trim().length === 0) {
      throw new Error(`Dimension ${name} must be a non-empty string`);
    }
    const text = raw.trim();
    if (text.length > MAX_DIMENSION_VALUE) {
      throw new Error(
        `Dimension ${name} exceeds ${MAX_DIMENSION_VALUE} characters`,
      );
    }
    result[name] = text;
  }
  return result;
}

export interface Sample {
  sequence: number;
  value: number;
  date: string;
  label: string;
  dimensions: Record<string, string>;
}

export function makeSample(
  init: Partial<Sample> & { sequence: number; value: number },
): Sample {
  const label = init.label ?? "";
  if (label.length > MAX_LABEL_LENGTH) {
    throw new Error(`Sample label exceeds ${MAX_LABEL_LENGTH} characters`);
  }
  return {
    sequence: nonNegativeInt(init.sequence, "Sample sequence"),
    value: asFiniteNumber(init.value, "Sample value"),
    date: init.date ? normalizeDate(init.date) : "",
    label,
    dimensions: normalizeDimensions(init.dimensions ?? {}),
  };
}

export interface MetricSeries {
  name: string;
  unit: MetricUnit;
  description: string;
  revision: number;
  samples: readonly Sample[];
}

export function makeSeries(
  init: Partial<MetricSeries> & { name: string },
): MetricSeries {
  const samples = [...(init.samples ?? [])];
  if (samples.length > MAX_SAMPLES) {
    throw new Error(`A series supports at most ${MAX_SAMPLES} samples`);
  }
  let previous = -1;
  for (const entry of samples) {
    if (entry.sequence <= previous) {
      throw new Error("Series samples must be strictly increasing by sequence");
    }
    previous = entry.sequence;
  }
  const description = init.description ?? "";
  if (description.length > MAX_LABEL_LENGTH) {
    throw new Error(
      `Series description exceeds ${MAX_LABEL_LENGTH} characters`,
    );
  }
  return {
    name: parseSeriesName(init.name),
    unit: parseMetricUnit(init.unit ?? MetricUnit.COUNT),
    description,
    revision: positiveInt(init.revision ?? 1, "Series revision"),
    samples,
  };
}

export function seriesValues(series: MetricSeries): number[] {
  return series.samples.map((sample) => sample.value);
}

export function seriesSequences(series: MetricSeries): number[] {
  return series.samples.map((sample) => sample.sequence);
}

export function firstSample(series: MetricSeries): Sample | null {
  return series.samples.length === 0 ? null : series.samples[0];
}

export function latestSample(series: MetricSeries): Sample | null {
  return series.samples.length === 0
    ? null
    : series.samples[series.samples.length - 1];
}

export function sampleAt(
  series: MetricSeries,
  sequence: number,
): Sample | null {
  return series.samples.find((sample) => sample.sequence === sequence) ?? null;
}

export function seriesWindow(
  series: MetricSeries,
  limit: number,
): MetricSeries {
  positiveInt(limit, "Window limit");
  return { ...series, samples: series.samples.slice(-limit) };
}

export function nextSequence(series: MetricSeries): number {
  const latest = latestSample(series);
  return latest === null ? 0 : latest.sequence + 1;
}

export function appendSample(
  series: MetricSeries,
  sample: Sample,
): MetricSeries {
  const latest = latestSample(series);
  if (latest !== null && sample.sequence <= latest.sequence) {
    throw new Error("Series samples must be strictly increasing by sequence");
  }
  return makeSeries({
    ...series,
    revision: series.revision + 1,
    samples: [...series.samples, sample],
  });
}

export function recordSample(
  series: MetricSeries,
  value: number,
  options: {
    date?: string;
    label?: string;
    dimensions?: Record<string, string>;
  } = {},
): MetricSeries {
  return appendSample(
    series,
    makeSample({
      sequence: nextSequence(series),
      value,
      date: options.date ?? "",
      label: options.label ?? "",
      dimensions: options.dimensions ?? {},
    }),
  );
}

export function dimensionKeys(series: MetricSeries): string[] {
  const keys = new Set<string>();
  for (const sample of series.samples) {
    for (const key of Object.keys(sample.dimensions)) keys.add(key);
  }
  return [...keys].sort();
}

export function dimensionValues(series: MetricSeries, key: string): string[] {
  const name = parseDimensionKey(key);
  const values = new Set<string>();
  for (const sample of series.samples) {
    const value = sample.dimensions[name];
    if (value !== undefined) values.add(value);
  }
  return [...values].sort();
}

export function filterDimension(
  series: MetricSeries,
  key: string,
  value: string,
): MetricSeries {
  const name = parseDimensionKey(key);
  return {
    ...series,
    samples: series.samples.filter(
      (sample) => sample.dimensions[name] === value,
    ),
  };
}

export function seriesRange(series: MetricSeries): [number, number] | null {
  if (series.samples.length === 0) return null;
  const values = seriesValues(series);
  return [Math.min(...values), Math.max(...values)];
}

export function seriesChecksum(series: MetricSeries): string {
  return stableChecksum(series);
}

export interface SeriesPoint {
  sequence: number;
  value: number;
}

export interface AggregateResult {
  series: string;
  kind: AggregationKind;
  value: number;
  count: number;
  window: number;
  points: readonly SeriesPoint[];
}

export interface SeriesStats {
  count: number;
  total: number;
  mean: number;
  median: number;
  min: number;
  max: number;
  p50: number;
  p90: number;
  p95: number;
  p99: number;
  stddev: number;
}

export interface GroupSummary {
  dimension: string;
  value: string;
  count: number;
  total: number;
  mean: number;
  min: number;
  max: number;
}

export interface GroupResult {
  series: string;
  dimension: string;
  groups: readonly GroupSummary[];
  unassigned: number;
  count: number;
}

export interface TimeBucket {
  key: string;
  start: string;
  end: string;
  count: number;
  total: number;
  mean: number;
  min: number;
  max: number;
  filled: boolean;
}

export interface BucketResult {
  series: string;
  granularity: BucketGranularity;
  start: string;
  end: string;
  count: number;
  total: number;
  buckets: readonly TimeBucket[];
}

export interface Goal {
  id: string;
  metric: string;
  target: number;
  direction: GoalDirection;
  warningRatio: number;
  title: string;
}

export interface GoalProgress {
  id: string;
  metric: string;
  current: number;
  target: number;
  direction: GoalDirection;
  progress: number;
  remaining: number;
  status: GoalStatus;
  achieved: boolean;
}

export function makeGoal(
  init: Partial<Goal> & { id: string; metric: string; target: number },
): Goal {
  if (!Number.isFinite(init.target) || init.target <= 0) {
    throw new Error("Goal target must be positive");
  }
  const warningRatio = init.warningRatio ?? 0.8;
  if (!Number.isFinite(warningRatio) || warningRatio <= 0 || warningRatio > 1) {
    throw new Error("Goal warning ratio must be in (0, 1]");
  }
  const title = init.title ?? "";
  if (title.length > MAX_LABEL_LENGTH) {
    throw new Error(`Goal title exceeds ${MAX_LABEL_LENGTH} characters`);
  }
  return {
    id: parseWidgetId(init.id),
    metric: parseSeriesName(init.metric),
    target: init.target,
    direction: parseGoalDirection(init.direction ?? GoalDirection.INCREASE),
    warningRatio,
    title,
  };
}

export interface Widget {
  id: string;
  title: string;
  metric: string;
  chart: ChartType;
  span: number;
  row: number;
  column: number;
  aggregation: AggregationKind;
  limit: number;
}

export function makeWidget(
  init: Partial<Widget> & { id: string; title: string; metric: string },
): Widget {
  const title = init.title.trim();
  if (title.length === 0 || title.length > MAX_LABEL_LENGTH) {
    throw new Error(`Widget title must be 1-${MAX_LABEL_LENGTH} characters`);
  }
  const span = positiveInt(init.span ?? 1, "Widget span");
  if (span > MAX_GRID_COLUMNS) {
    throw new Error(`Widget span cannot exceed ${MAX_GRID_COLUMNS}`);
  }
  const row = nonNegativeInt(init.row ?? 0, "Widget row");
  const column = nonNegativeInt(init.column ?? 0, "Widget column");
  if (row > MAX_GRID_ROWS) throw new Error("Widget row is too large");
  if (column >= MAX_GRID_COLUMNS) throw new Error("Widget column is too large");
  const limit = positiveInt(init.limit ?? DEFAULT_WIDGET_LIMIT, "Widget limit");
  return {
    id: parseWidgetId(init.id),
    title,
    metric: parseSeriesName(init.metric),
    chart: parseChartType(init.chart ?? ChartType.BAR),
    span,
    row,
    column,
    aggregation: parseAggregationKind(init.aggregation ?? AggregationKind.MEAN),
    limit,
  };
}

export interface GridPlacement {
  id: string;
  row: number;
  column: number;
  span: number;
  moved: boolean;
}

export interface Dashboard {
  id: string;
  title: string;
  columns: number;
  widgets: readonly Widget[];
  revision: number;
}

export function makeDashboard(
  init: Partial<Dashboard> & { id: string; title: string },
): Dashboard {
  const title = init.title.trim();
  if (title.length === 0 || title.length > MAX_LABEL_LENGTH) {
    throw new Error(`Dashboard title must be 1-${MAX_LABEL_LENGTH} characters`);
  }
  const columns = positiveInt(init.columns ?? DEFAULT_GRID_COLUMNS, "Columns");
  if (columns > MAX_GRID_COLUMNS) {
    throw new Error(`Dashboard supports at most ${MAX_GRID_COLUMNS} columns`);
  }
  const widgets = [...(init.widgets ?? [])];
  if (widgets.length > MAX_WIDGETS) {
    throw new Error(`A dashboard supports at most ${MAX_WIDGETS} widgets`);
  }
  const ids = new Set(widgets.map((widget) => widget.id));
  if (ids.size !== widgets.length) {
    throw new Error("Dashboard widget ids must be unique");
  }
  return {
    id: parseWidgetId(init.id),
    title,
    columns,
    widgets,
    revision: positiveInt(init.revision ?? 1, "Dashboard revision"),
  };
}

export interface BarRect {
  index: number;
  key: string;
  value: number;
  x: number;
  y: number;
  width: number;
  height: number;
  ratio: number;
}

export interface BarGeometry {
  kind: typeof ChartType.BAR;
  bars: readonly BarRect[];
  width: number;
  height: number;
  maxValue: number;
  baseline: number;
}

export interface ChartPoint {
  index: number;
  key: string;
  value: number;
  x: number;
  y: number;
}

export interface LineGeometry {
  kind: typeof ChartType.LINE;
  points: readonly ChartPoint[];
  path: string;
  width: number;
  height: number;
  minValue: number;
  maxValue: number;
}

export interface SparklineGeometry {
  kind: typeof ChartType.SPARKLINE;
  points: readonly ChartPoint[];
  path: string;
  width: number;
  height: number;
  minValue: number;
  maxValue: number;
}

export interface DonutArc {
  index: number;
  label: string;
  value: number;
  ratio: number;
  startAngle: number;
  endAngle: number;
  largeArc: boolean;
  path: string;
}

export interface DonutGeometry {
  kind: typeof ChartType.DONUT;
  arcs: readonly DonutArc[];
  total: number;
  radius: number;
  thickness: number;
  centerX: number;
  centerY: number;
}

export type ChartGeometry =
  | BarGeometry
  | LineGeometry
  | SparklineGeometry
  | DonutGeometry;

export interface ApiMeta {
  requestId: string;
  page: number;
  perPage: number;
  total: number;
  etag: string;
  version: string;
}

export interface ApiEnvelope<T> {
  data: T;
  meta: ApiMeta;
}

export interface ApiErrorBody {
  code: string;
  message: string;
  details: Record<string, unknown>;
}

export interface ApiFailure {
  error: ApiErrorBody;
}

export function makeApiMeta(overrides: Partial<ApiMeta> = {}): ApiMeta {
  const page = overrides.page ?? 1;
  const perPage = overrides.perPage ?? 50;
  const total = overrides.total ?? 0;
  if (page < 1 || perPage < 1 || total < 0) {
    throw new Error("Invalid API metadata");
  }
  return {
    requestId: overrides.requestId ?? "",
    page,
    perPage,
    total,
    etag: overrides.etag ?? "",
    version: overrides.version ?? ANALYTICS_VERSION,
  };
}

export function apiMetaFromWire(raw: Record<string, unknown>): ApiMeta {
  return makeApiMeta({
    requestId: typeof raw.request_id === "string" ? raw.request_id : "",
    page: typeof raw.page === "number" ? raw.page : 1,
    perPage: typeof raw.per_page === "number" ? raw.per_page : 50,
    total: typeof raw.total === "number" ? raw.total : 0,
    etag: typeof raw.etag === "string" ? raw.etag : "",
    version: typeof raw.version === "string" ? raw.version : ANALYTICS_VERSION,
  });
}

export function apiMetaToWire(meta: ApiMeta): Record<string, unknown> {
  return {
    request_id: meta.requestId,
    page: meta.page,
    per_page: meta.perPage,
    total: meta.total,
    etag: meta.etag,
    version: meta.version,
  };
}

export function makeEnvelope<T>(
  data: T,
  overrides: Partial<ApiMeta> = {},
): ApiEnvelope<T> {
  return { data, meta: makeApiMeta(overrides) };
}

export function isApiEnvelope(value: unknown): value is ApiEnvelope<unknown> {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as Record<string, unknown>;
  return (
    "data" in candidate &&
    typeof candidate.meta === "object" &&
    candidate.meta !== null
  );
}

export function makeApiFailure(
  code: string,
  message: string,
  details: Record<string, unknown> = {},
): ApiFailure {
  if (code.trim().length === 0 || message.trim().length === 0) {
    throw new Error("API error code and message cannot be blank");
  }
  return { error: { code, message, details } };
}

export function isApiFailure(value: unknown): value is ApiFailure {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as Record<string, unknown>;
  if (typeof candidate.error !== "object" || candidate.error === null) {
    return false;
  }
  const error = candidate.error as Record<string, unknown>;
  return typeof error.code === "string" && typeof error.message === "string";
}

export function clamp(value: number, minimum: number, maximum: number): number {
  if (!Number.isFinite(value)) return minimum;
  return Math.min(maximum, Math.max(minimum, value));
}

export function truncateText(value: string, length: number): string {
  if (length < 1) return "";
  return value.length <= length ? value : `${value.slice(0, length - 1)}…`;
}

export function uniqueStrings(values: readonly string[]): string[] {
  return [...new Set(values)];
}

export function padRequestId(value: number, prefix = "v6"): string {
  return `${prefix}-${String(value).padStart(6, "0")}`;
}
