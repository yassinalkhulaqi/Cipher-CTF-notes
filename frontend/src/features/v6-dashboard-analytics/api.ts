import {
  AggregationKind,
  ANALYTICS_VERSION,
  BucketGranularity,
  ChartType,
  DEFAULT_GRID_COLUMNS,
  ExportFormat,
  GoalDirection,
  MetricUnit,
  canonicalJson,
  dimensionKeys,
  makeApiFailure,
  makeDashboard,
  isApiEnvelope,
  makeEnvelope,
  makeGoal,
  makeSample,
  makeSeries,
  makeWidget,
  padRequestId,
  parseAggregationKind,
  parseBucketGranularity,
  parseChartType,
  parseExportFormat,
  parseGoalDirection,
  parseMetricUnit,
  parseSeriesName,
  recordSample,
  seriesWindow,
  stableChecksum,
  type AggregateResult,
  type ApiEnvelope,
  type BucketResult,
  type ChartGeometry,
  type Dashboard,
  type Goal,
  type GoalProgress,
  type GridPlacement,
  type GroupResult,
  type MetricSeries,
  type Widget,
} from "./types";
import { aggregate, groupBy, summary, valuesOf } from "./aggregate";
import { bucketSeries } from "./buckets";
import { exportSeries } from "./export";
import { geometryFor, keysForSeries } from "./geometry";
import { evaluateGoal } from "./goals";
import { placeWidgets, placementMap } from "./layout";

export const ANALYTICS_ROUTES = [
  "analytics.health",
  "analytics.series.list",
  "analytics.series.get",
  "analytics.series.put",
  "analytics.series.delete",
  "analytics.series.record",
  "analytics.series.stats",
  "analytics.series.aggregate",
  "analytics.series.group",
  "analytics.series.bucket",
  "analytics.series.export",
  "analytics.goal.list",
  "analytics.goal.set",
  "analytics.goal.delete",
  "analytics.goal.evaluate",
  "analytics.dashboard.list",
  "analytics.dashboard.create",
  "analytics.dashboard.get",
  "analytics.dashboard.delete",
  "analytics.dashboard.widget.add",
  "analytics.dashboard.widget.move",
  "analytics.dashboard.widget.remove",
  "analytics.dashboard.view",
  "analytics.validate",
  "analytics.snapshot",
  "analytics.restore",
] as const;
export type AnalyticsRoute = (typeof ANALYTICS_ROUTES)[number];

export type Transport = (request: Request) => Promise<Response>;

export interface ClientOptions {
  transport?: Transport;
  baseUrl?: string;
  version?: string;
  requestPrefix?: string;
}

export interface CallOptions {
  method?: "GET" | "POST" | "PUT" | "DELETE";
  query?: Record<string, string | number | boolean | undefined>;
  body?: unknown;
  useEtag?: boolean;
}

export class AnalyticsClientError extends Error {
  readonly code: string;
  readonly status: number;
  readonly details: Record<string, unknown>;

  constructor(
    code: string,
    message: string,
    status = 0,
    details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "AnalyticsClientError";
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

export interface WidgetView {
  widget: Widget;
  placement: GridPlacement;
  aggregate: AggregateResult;
  geometry: ChartGeometry | null;
  available: boolean;
  error: string;
}

export interface DashboardView {
  dashboard: Dashboard;
  placements: GridPlacement[];
  rows: number;
  widgets: WidgetView[];
  goals: GoalProgress[];
  checksum: string;
}

export interface HealthPayload {
  status: string;
  version: string;
  counts: Record<string, number>;
  issues: unknown[];
}

export interface SnapshotPayload {
  version: string;
  series: Record<string, unknown>;
  dashboards: Record<string, unknown>;
  goals: Record<string, unknown>[];
  sequence: number;
  checksum: string;
}

export function queryString(
  query: Record<string, string | number | boolean | undefined> = {},
): string {
  const parts: string[] = [];
  for (const key of Object.keys(query).sort()) {
    const value = query[key];
    if (value === undefined) continue;
    parts.push(
      `${encodeURIComponent(key)}=${encodeURIComponent(String(value))}`,
    );
  }
  return parts.length === 0 ? "" : `?${parts.join("&")}`;
}

export function routeUrl(
  baseUrl: string,
  route: string,
  query: Record<string, string | number | boolean | undefined> = {},
): string {
  return `${baseUrl.replace(/\/$/, "")}/${route.replace(/^\//, "")}${queryString(query)}`;
}

export function seriesToWire(series: MetricSeries): Record<string, unknown> {
  return {
    name: series.name,
    unit: series.unit,
    description: series.description,
    revision: series.revision,
    samples: series.samples.map((sample) => ({
      sequence: sample.sequence,
      value: sample.value,
      date: sample.date,
      label: sample.label,
      dimensions: { ...sample.dimensions },
    })),
  };
}

export function seriesFromWire(raw: Record<string, unknown>): MetricSeries {
  const samples = Array.isArray(raw.samples) ? raw.samples : [];
  return makeSeries({
    name: String(raw.name ?? ""),
    unit: parseMetricUnit(raw.unit ?? MetricUnit.COUNT),
    description: typeof raw.description === "string" ? raw.description : "",
    revision: typeof raw.revision === "number" ? raw.revision : 1,
    samples: samples.map((entry) => {
      const sample = (entry ?? {}) as Record<string, unknown>;
      return makeSample({
        sequence: Number(sample.sequence ?? 0),
        value: Number(sample.value ?? 0),
        date: typeof sample.date === "string" ? sample.date : "",
        label: typeof sample.label === "string" ? sample.label : "",
        dimensions:
          typeof sample.dimensions === "object" && sample.dimensions !== null
            ? Object.fromEntries(
                Object.entries(
                  sample.dimensions as Record<string, unknown>,
                ).map(([key, value]) => [key, String(value)]),
              )
            : {},
      });
    }),
  });
}

export function goalToWire(goal: Goal): Record<string, unknown> {
  return {
    id: goal.id,
    metric: goal.metric,
    target: goal.target,
    direction: goal.direction,
    warning_ratio: goal.warningRatio,
    title: goal.title,
  };
}

export function goalFromWire(raw: Record<string, unknown>): Goal {
  return makeGoal({
    id: String(raw.id ?? raw.goal_id ?? ""),
    metric: String(raw.metric ?? ""),
    target: Number(raw.target ?? 0),
    direction: parseGoalDirection(raw.direction ?? GoalDirection.INCREASE),
    warningRatio:
      typeof raw.warning_ratio === "number" ? raw.warning_ratio : 0.8,
    title: typeof raw.title === "string" ? raw.title : "",
  });
}

export function widgetToWire(widget: Widget): Record<string, unknown> {
  return {
    id: widget.id,
    title: widget.title,
    metric: widget.metric,
    chart: widget.chart,
    span: widget.span,
    row: widget.row,
    column: widget.column,
    aggregation: widget.aggregation,
    limit: widget.limit,
  };
}

export function widgetFromWire(raw: Record<string, unknown>): Widget {
  return makeWidget({
    id: String(raw.id ?? raw.widget_id ?? ""),
    title: String(raw.title ?? ""),
    metric: String(raw.metric ?? ""),
    chart: parseChartType(raw.chart ?? ChartType.BAR),
    span: Number(raw.span ?? 1),
    row: Number(raw.row ?? 0),
    column: Number(raw.column ?? 0),
    aggregation: parseAggregationKind(raw.aggregation ?? AggregationKind.MEAN),
    limit: Number(raw.limit ?? 24),
  });
}

export function dashboardToWire(dashboard: Dashboard): Record<string, unknown> {
  return {
    id: dashboard.id,
    title: dashboard.title,
    columns: dashboard.columns,
    revision: dashboard.revision,
    widgets: dashboard.widgets.map(widgetToWire),
  };
}

export function dashboardFromWire(raw: Record<string, unknown>): Dashboard {
  const widgets = Array.isArray(raw.widgets) ? raw.widgets : [];
  return makeDashboard({
    id: String(raw.id ?? raw.dashboard_id ?? ""),
    title: String(raw.title ?? ""),
    columns: Number(raw.columns ?? DEFAULT_GRID_COLUMNS),
    revision: Number(raw.revision ?? 1),
    widgets: widgets.map((entry) =>
      widgetFromWire((entry ?? {}) as Record<string, unknown>),
    ),
  });
}

function successResponse(
  request: Request,
  data: unknown,
  overrides: Parameters<typeof makeEnvelope>[1] = {},
  status = 200,
): Response {
  const envelope = makeEnvelope(data, overrides);
  const etag = `W/"${stableChecksum(data)}"`;
  if (request.headers.get("if-none-match") === etag) {
    return new Response(null, { status: 304 });
  }
  const body = {
    data: envelope.data,
    meta: { ...envelope.meta, etag },
  };
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", etag },
  });
}

function failureResponse(
  code: string,
  message: string,
  status: number,
  details: Record<string, unknown> = {},
): Response {
  const failure = makeApiFailure(code, message, details);
  return new Response(JSON.stringify({ error: failure.error }), {
    status,
    headers: { "content-type": "application/json" },
  });
}

export class LocalAnalyticsService {
  private series = new Map<string, MetricSeries>();
  private dashboards = new Map<string, Dashboard>();
  private goals = new Map<string, Goal>();
  private sequence = 0;
  private audit: string[] = [];

  constructor(seed = false) {
    if (seed) this.seed();
  }

  private seed(): void {
    this.putSeries(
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
            value: 9,
            date: "2026-01-08",
            dimensions: { severity: "high" },
          }),
        ],
      }),
    );
    this.putSeries(
      makeSeries({
        name: "cvss",
        unit: MetricUnit.SCORE,
        description: "Mean CVSS",
        samples: [
          makeSample({ sequence: 0, value: 5.4, date: "2026-01-05" }),
          makeSample({ sequence: 1, value: 6.1, date: "2026-01-06" }),
          makeSample({ sequence: 2, value: 7.2, date: "2026-01-08" }),
        ],
      }),
    );
    this.goals.set(
      "triage-all",
      makeGoal({ id: "triage-all", metric: "findings", target: 30 }),
    );
    this.dashboards.set(
      "security-overview",
      makeDashboard({
        id: "security-overview",
        title: "Security overview",
        columns: 4,
        widgets: [
          makeWidget({
            id: "findings-bar",
            title: "Findings by day",
            metric: "findings",
            chart: ChartType.BAR,
            span: 2,
          }),
          makeWidget({
            id: "cvss-line",
            title: "Mean CVSS",
            metric: "cvss",
            chart: ChartType.LINE,
            span: 2,
          }),
        ],
      }),
    );
  }

  async handle(request: Request): Promise<Response> {
    const url = new URL(request.url);
    const route = url.pathname.replace(/^\/+/, "");
    const method = request.method;
    const body: unknown =
      method === "GET" || method === "DELETE"
        ? null
        : await request.json().catch(() => null);
    const payload: Record<string, unknown> =
      typeof body === "object" && body !== null
        ? { ...(body as Record<string, unknown>) }
        : {};
    for (const [key, value] of url.searchParams) {
      if (!(key in payload)) payload[key] = value;
    }
    try {
      return this.dispatch(request, route, payload, url);
    } catch (error) {
      if (error instanceof Error && error.name === "NotFound") {
        return failureResponse("not_found", error.message, 404);
      }
      if (error instanceof Error) {
        return failureResponse("invalid_request", error.message, 400);
      }
      return failureResponse("internal_error", "Unexpected failure", 500);
    }
  }

  private dispatch(
    request: Request,
    route: string,
    payload: Record<string, unknown>,
    url: URL,
  ): Response {
    switch (route) {
      case "analytics.health":
        return successResponse(request, this.health());
      case "analytics.series.list": {
        const unit = url.searchParams.get("unit");
        const entries = [...this.series.values()]
          .filter(
            (entry) => unit === null || entry.unit === parseMetricUnit(unit),
          )
          .sort((left, right) => left.name.localeCompare(right.name));
        return successResponse(request, entries.map(seriesToWire), {
          total: entries.length,
        });
      }
      case "analytics.series.get":
        return successResponse(
          request,
          seriesToWire(this.requireSeries(String(payload.name ?? ""))),
        );
      case "analytics.series.put": {
        const raw = (payload.series ?? payload) as Record<string, unknown>;
        const stored = this.putSeries(seriesFromWire(raw));
        return successResponse(request, seriesToWire(stored), {}, 201);
      }
      case "analytics.series.delete": {
        const name = parseSeriesName(payload.name);
        if (!this.series.delete(name))
          throw notFound(`Unknown series: ${name}`);
        return successResponse(request, { name, deleted: true });
      }
      case "analytics.series.record": {
        const name = parseSeriesName(payload.name);
        const current = this.requireSeries(name);
        const value = Number(payload.value);
        if (!Number.isFinite(value))
          throw new Error("Value must be a finite number");
        const stored = this.putSeries(
          recordSample(current, value, {
            date: typeof payload.date === "string" ? payload.date : "",
          }),
        );
        return successResponse(request, seriesToWire(stored));
      }
      case "analytics.series.stats": {
        const entry = this.requireSeries(String(payload.name ?? ""));
        return successResponse(request, {
          series: entry.name,
          unit: entry.unit,
          ...summary(entry),
        });
      }
      case "analytics.series.aggregate": {
        const entry = this.requireSeries(String(payload.name ?? ""));
        const kind = parseAggregationKind(payload.kind ?? AggregationKind.MEAN);
        const window = Number(payload.window ?? 3);
        return successResponse(request, aggregate(entry, kind, window));
      }
      case "analytics.series.group": {
        const entry = this.requireSeries(String(payload.name ?? ""));
        return successResponse(
          request,
          groupBy(entry, String(payload.dimension ?? "")),
        );
      }
      case "analytics.series.bucket": {
        const entry = this.requireSeries(String(payload.name ?? ""));
        const result = bucketSeries(
          entry,
          parseBucketGranularity(payload.granularity ?? BucketGranularity.DAY),
          {
            start: typeof payload.start === "string" ? payload.start : "",
            end: typeof payload.end === "string" ? payload.end : "",
            fillGaps: payload.fill_gaps !== false,
          },
        );
        return successResponse(request, result);
      }
      case "analytics.series.export": {
        const entry = this.requireSeries(String(payload.name ?? ""));
        const format = parseExportFormat(payload.format ?? ExportFormat.JSON);
        const content = exportSeries(entry, format);
        return successResponse(request, {
          series: entry.name,
          format,
          content,
          lines: content.split("\n").filter((line) => line.length > 0).length,
          bytes: content.length,
        });
      }
      case "analytics.goal.list": {
        const goals = [...this.goals.values()].sort((left, right) =>
          left.id.localeCompare(right.id),
        );
        return successResponse(request, goals.map(goalToWire), {
          total: goals.length,
        });
      }
      case "analytics.goal.set": {
        const raw = (payload.goal ?? payload) as Record<string, unknown>;
        const goal = goalFromWire(raw);
        this.goals.set(goal.id, goal);
        this.record(`goal.set:${goal.id}`);
        return successResponse(request, goalToWire(goal));
      }
      case "analytics.goal.delete": {
        const id = String(payload.id ?? "")
          .trim()
          .toLowerCase();
        if (!this.goals.delete(id)) throw notFound(`Unknown goal: ${id}`);
        return successResponse(request, { id, deleted: true });
      }
      case "analytics.goal.evaluate": {
        const id = String(payload.id ?? "")
          .trim()
          .toLowerCase();
        const goal = this.goals.get(id);
        if (goal === undefined) throw notFound(`Unknown goal: ${id}`);
        const series = this.series.get(goal.metric);
        const latest =
          series === undefined || series.samples.length === 0
            ? 0
            : series.samples[series.samples.length - 1].value;
        return successResponse(request, evaluateGoal(goal, latest));
      }
      case "analytics.dashboard.list": {
        const entries = [...this.dashboards.values()].sort((left, right) =>
          left.id.localeCompare(right.id),
        );
        return successResponse(request, entries.map(dashboardToWire), {
          total: entries.length,
        });
      }
      case "analytics.dashboard.create": {
        const dashboard = makeDashboard({
          id: String(payload.id ?? ""),
          title: String(payload.title ?? ""),
          columns: Number(payload.columns ?? DEFAULT_GRID_COLUMNS),
          widgets: Array.isArray(payload.widgets)
            ? payload.widgets.map((entry) =>
                widgetFromWire((entry ?? {}) as Record<string, unknown>),
              )
            : [],
        });
        this.dashboards.set(dashboard.id, dashboard);
        this.record(`dashboard.create:${dashboard.id}`);
        return successResponse(request, dashboardToWire(dashboard), {}, 201);
      }
      case "analytics.dashboard.get": {
        const dashboard = this.dashboards.get(String(payload.id ?? ""));
        if (dashboard === undefined) throw notFound("Unknown dashboard");
        return successResponse(request, dashboardToWire(dashboard));
      }
      case "analytics.dashboard.delete": {
        const id = String(payload.id ?? "");
        if (!this.dashboards.delete(id))
          throw notFound(`Unknown dashboard: ${id}`);
        return successResponse(request, { id, deleted: true });
      }
      case "analytics.dashboard.widget.add": {
        const dashboard = this.requireDashboard(String(payload.id ?? ""));
        const widget = widgetFromWire(
          (payload.widget ?? {}) as Record<string, unknown>,
        );
        const updated = makeDashboard({
          ...dashboard,
          revision: dashboard.revision + 1,
          widgets: [
            ...dashboard.widgets.filter((entry) => entry.id !== widget.id),
            widget,
          ],
        });
        this.dashboards.set(updated.id, updated);
        return successResponse(request, dashboardToWire(updated));
      }
      case "analytics.dashboard.widget.move": {
        const dashboard = this.requireDashboard(String(payload.id ?? ""));
        const widgetId = String(payload.widget ?? "")
          .trim()
          .toLowerCase();
        const updated = makeDashboard({
          ...dashboard,
          revision: dashboard.revision + 1,
          widgets: dashboard.widgets.map((entry) =>
            entry.id === widgetId
              ? makeWidget({
                  ...entry,
                  row: Number(payload.row ?? 0),
                  column: Number(payload.column ?? 0),
                })
              : entry,
          ),
        });
        this.dashboards.set(updated.id, updated);
        return successResponse(request, dashboardToWire(updated));
      }
      case "analytics.dashboard.widget.remove": {
        const dashboard = this.requireDashboard(String(payload.id ?? ""));
        const widgetId = String(payload.widget ?? "")
          .trim()
          .toLowerCase();
        const updated = makeDashboard({
          ...dashboard,
          revision: dashboard.revision + 1,
          widgets: dashboard.widgets.filter((entry) => entry.id !== widgetId),
        });
        this.dashboards.set(updated.id, updated);
        return successResponse(request, dashboardToWire(updated));
      }
      case "analytics.dashboard.view": {
        const dashboard = this.requireDashboard(String(payload.id ?? ""));
        return successResponse(request, this.view(dashboard));
      }
      case "analytics.validate":
        return successResponse(request, { ok: true, issues: [] });
      case "analytics.snapshot":
        return successResponse(request, this.snapshot());
      case "analytics.restore": {
        const raw = (payload.snapshot ?? payload) as Record<string, unknown>;
        this.restore(raw);
        return successResponse(request, { restored: true });
      }
      default:
        return failureResponse("unknown_route", `Unknown route: ${route}`, 404);
    }
  }

  private putSeries(series: MetricSeries): MetricSeries {
    const previous = this.series.get(series.name);
    const stored = makeSeries({
      ...series,
      revision: previous === undefined ? 1 : previous.revision + 1,
    });
    this.series.set(stored.name, stored);
    this.record(`series.put:${stored.name}`);
    return stored;
  }

  private requireSeries(name: string): MetricSeries {
    const key = parseSeriesName(name);
    const found = this.series.get(key);
    if (found === undefined) throw notFound(`Unknown series: ${name}`);
    return found;
  }

  private requireDashboard(id: string): Dashboard {
    const found = this.dashboards.get(id.trim().toLowerCase());
    if (found === undefined) throw notFound(`Unknown dashboard: ${id}`);
    return found;
  }

  private health(): HealthPayload {
    return {
      status: "ok",
      version: ANALYTICS_VERSION,
      counts: {
        series: this.series.size,
        dashboards: this.dashboards.size,
        goals: this.goals.size,
        audit: this.audit.length,
      },
      issues: [],
    };
  }

  private view(dashboard: Dashboard): DashboardView {
    const placements = placeWidgets(dashboard.widgets, dashboard.columns);
    const positions = placementMap(placements);
    const widgets: WidgetView[] = dashboard.widgets.map((widget) => {
      const placement = positions.get(widget.id);
      if (placement === undefined) {
        throw new Error(`Widget was not placed: ${widget.id}`);
      }
      const series = this.series.get(widget.metric);
      if (series === undefined) {
        return {
          widget,
          placement,
          aggregate: {
            series: widget.metric,
            kind: widget.aggregation,
            value: 0,
            count: 0,
            window: 0,
            points: [],
          },
          geometry: null,
          available: false,
          error: `Unknown series: ${widget.metric}`,
        };
      }
      const limited = seriesWindow(series, widget.limit);
      const result = aggregate(limited, widget.aggregation);
      const values =
        result.points.length > 0
          ? result.points.map((point) => point.value)
          : valuesOf(limited);
      let geometry: ChartGeometry | null = null;
      let error = "";
      if (widget.chart !== ChartType.STAT) {
        try {
          geometry = geometryFor(widget.chart, values, {
            keys: keysForSeries(limited),
          });
        } catch (caught) {
          error = caught instanceof Error ? caught.message : "Geometry failed";
        }
      }
      return {
        widget,
        placement,
        aggregate: result,
        geometry,
        available: true,
        error,
      };
    });
    const goals = [...this.goals.values()]
      .filter((goal) => this.series.has(goal.metric))
      .sort((left, right) => left.id.localeCompare(right.id))
      .map((goal) => {
        const series = this.series.get(goal.metric);
        const latest =
          series === undefined || series.samples.length === 0
            ? 0
            : series.samples[series.samples.length - 1].value;
        return evaluateGoal(goal, latest);
      });
    const rows =
      placements.length === 0
        ? 0
        : Math.max(...placements.map((entry) => entry.row)) + 1;
    const payload = { dashboard, placements, rows, widgets, goals };
    return { ...payload, checksum: stableChecksum(payload) };
  }

  private snapshot(): SnapshotPayload {
    const series = [...this.series.values()]
      .sort((left, right) => left.name.localeCompare(right.name))
      .map((entry) => seriesToWire(entry));
    const dashboards = [...this.dashboards.values()]
      .sort((left, right) => left.id.localeCompare(right.id))
      .map((entry) => dashboardToWire(entry));
    const goals = [...this.goals.values()]
      .sort((left, right) => left.id.localeCompare(right.id))
      .map((entry) => goalToWire(entry));
    const payload = {
      version: ANALYTICS_VERSION,
      series: { series },
      dashboards: { dashboards },
      goals,
      sequence: this.sequence,
    };
    return { ...payload, checksum: stableChecksum(payload) };
  }

  private restore(raw: Record<string, unknown>): void {
    const seriesSection = raw.series as Record<string, unknown> | undefined;
    const dashboardSection = raw.dashboards as
      | Record<string, unknown>
      | undefined;
    const rawSeries = Array.isArray(seriesSection?.series)
      ? (seriesSection?.series as unknown[])
      : [];
    const rawDashboards = Array.isArray(dashboardSection?.dashboards)
      ? (dashboardSection?.dashboards as unknown[])
      : [];
    const rawGoals = Array.isArray(raw.goals) ? raw.goals : [];
    const series = new Map<string, MetricSeries>();
    for (const entry of rawSeries) {
      const parsed = seriesFromWire((entry ?? {}) as Record<string, unknown>);
      series.set(parsed.name, parsed);
    }
    const dashboards = new Map<string, Dashboard>();
    for (const entry of rawDashboards) {
      const parsed = dashboardFromWire(
        (entry ?? {}) as Record<string, unknown>,
      );
      dashboards.set(parsed.id, parsed);
    }
    const goals = new Map<string, Goal>();
    for (const entry of rawGoals) {
      const parsed = goalFromWire((entry ?? {}) as Record<string, unknown>);
      goals.set(parsed.id, parsed);
    }
    this.series = series;
    this.dashboards = dashboards;
    this.goals = goals;
    this.sequence =
      typeof raw.sequence === "number" && raw.sequence >= 0 ? raw.sequence : 0;
    this.record("restore");
  }

  private record(action: string): void {
    this.sequence += 1;
    this.audit.push(action);
  }

  seriesNames(): string[] {
    return [...this.series.keys()].sort();
  }

  dashboardIds(): string[] {
    return [...this.dashboards.keys()].sort();
  }

  goalIds(): string[] {
    return [...this.goals.keys()].sort();
  }
}

function notFound(message: string): Error {
  const error = new Error(message);
  error.name = "NotFound";
  return error;
}

export class AnalyticsClient {
  private readonly transport: Transport;
  private readonly baseUrl: string;
  private readonly version: string;
  private readonly prefix: string;
  private readonly etags = new Map<string, string>();
  private readonly cache = new Map<string, unknown>();
  private readonly requests: Request[] = [];
  private counter = 0;

  constructor(options: ClientOptions = {}) {
    const service = new LocalAnalyticsService();
    this.transport =
      options.transport ?? ((request) => service.handle(request));
    this.baseUrl = options.baseUrl ?? "local://analytics";
    this.version = options.version ?? ANALYTICS_VERSION;
    this.prefix = options.requestPrefix ?? "v6";
  }

  private nextId(): string {
    this.counter += 1;
    return padRequestId(this.counter, this.prefix);
  }

  private async call<T>(
    route: AnalyticsRoute,
    options: CallOptions = {},
  ): Promise<T> {
    const method = options.method ?? "GET";
    const url = routeUrl(this.baseUrl, route, options.query);
    const headers: Record<string, string> = {
      "content-type": "application/json",
      "x-v6-request-id": this.nextId(),
      "x-v6-version": this.version,
    };
    const etag = options.useEtag === false ? undefined : this.etags.get(route);
    if (etag !== undefined) headers["if-none-match"] = etag;
    const request = new Request(url, {
      method,
      headers,
      body:
        options.body === undefined ? undefined : JSON.stringify(options.body),
    });
    this.requests.push(request);
    const response = await this.transport(request);
    if (response.status === 304) {
      if (!this.cache.has(route)) {
        throw new AnalyticsClientError(
          "missing_cache",
          `No cached response for ${route}`,
          304,
        );
      }
      return this.cache.get(route) as T;
    }
    const payload: unknown = await response.json().catch(() => null);
    if (!response.ok) {
      const failure =
        typeof payload === "object" && payload !== null && "error" in payload
          ? (
              payload as {
                error: {
                  code: string;
                  message: string;
                  details?: Record<string, unknown>;
                };
              }
            ).error
          : {
              code: "http_error",
              message: `Request failed with status ${response.status}`,
              details: { route },
            };
      throw new AnalyticsClientError(
        failure.code,
        failure.message,
        response.status,
        failure.details ?? {},
      );
    }
    if (!isApiEnvelope(payload)) {
      throw new AnalyticsClientError(
        "invalid_envelope",
        `Response for ${route} is not an envelope`,
        response.status,
      );
    }
    const envelope = payload as ApiEnvelope<T>;
    this.cache.set(route, envelope.data);
    const meta = envelope.meta as unknown as Record<string, unknown>;
    if (typeof meta.etag === "string" && meta.etag !== "") {
      this.etags.set(route, meta.etag);
    }
    return envelope.data;
  }

  async health(): Promise<HealthPayload> {
    return this.call<HealthPayload>("analytics.health");
  }

  async series(unit?: MetricUnit): Promise<MetricSeries[]> {
    const entries = await this.call<Record<string, unknown>[]>(
      "analytics.series.list",
      { query: { unit } },
    );
    return entries.map(seriesFromWire);
  }

  async seriesOne(name: string): Promise<MetricSeries> {
    return seriesFromWire(
      await this.call<Record<string, unknown>>("analytics.series.get", {
        query: { name },
      }),
    );
  }

  async putSeries(series: MetricSeries): Promise<MetricSeries> {
    return seriesFromWire(
      await this.call<Record<string, unknown>>("analytics.series.put", {
        method: "POST",
        body: { series: seriesToWire(series) },
        useEtag: false,
      }),
    );
  }

  async record(name: string, value: number, date = ""): Promise<MetricSeries> {
    return seriesFromWire(
      await this.call<Record<string, unknown>>("analytics.series.record", {
        method: "POST",
        body: { name, value, date },
        useEtag: false,
      }),
    );
  }

  async aggregate(
    name: string,
    kind: AggregationKind = AggregationKind.MEAN,
    window = 3,
  ): Promise<AggregateResult> {
    return this.call<AggregateResult>("analytics.series.aggregate", {
      query: { name, kind, window },
    });
  }

  async group(name: string, dimension: string): Promise<GroupResult> {
    return this.call<GroupResult>("analytics.series.group", {
      query: { name, dimension },
    });
  }

  async bucket(
    name: string,
    granularity: BucketGranularity = BucketGranularity.DAY,
    options: { start?: string; end?: string } = {},
  ): Promise<BucketResult> {
    return this.call<BucketResult>("analytics.series.bucket", {
      query: { name, granularity, start: options.start, end: options.end },
    });
  }

  async exportSeries(
    name: string,
    format: ExportFormat = ExportFormat.JSON,
  ): Promise<{ series: string; format: ExportFormat; content: string }> {
    return this.call("analytics.series.export", {
      query: { name, format },
    });
  }

  async goals(): Promise<Goal[]> {
    const entries = await this.call<Record<string, unknown>[]>(
      "analytics.goal.list",
    );
    return entries.map(goalFromWire);
  }

  async setGoal(goal: Goal): Promise<Goal> {
    return goalFromWire(
      await this.call<Record<string, unknown>>("analytics.goal.set", {
        method: "POST",
        body: { goal: goalToWire(goal) },
        useEtag: false,
      }),
    );
  }

  async evaluateGoal(id: string): Promise<GoalProgress> {
    return this.call<GoalProgress>("analytics.goal.evaluate", {
      query: { id },
    });
  }

  async dashboards(): Promise<Dashboard[]> {
    const entries = await this.call<Record<string, unknown>[]>(
      "analytics.dashboard.list",
    );
    return entries.map(dashboardFromWire);
  }

  async createDashboard(dashboard: Dashboard): Promise<Dashboard> {
    return dashboardFromWire(
      await this.call<Record<string, unknown>>("analytics.dashboard.create", {
        method: "POST",
        body: dashboardToWire(dashboard),
        useEtag: false,
      }),
    );
  }

  async dashboard(id: string): Promise<Dashboard> {
    return dashboardFromWire(
      await this.call<Record<string, unknown>>("analytics.dashboard.get", {
        query: { id },
      }),
    );
  }

  async dashboardView(id: string): Promise<DashboardView> {
    return this.call<DashboardView>("analytics.dashboard.view", {
      query: { id },
    });
  }

  async snapshot(): Promise<SnapshotPayload> {
    return this.call<SnapshotPayload>("analytics.snapshot");
  }

  requestCount(): number {
    return this.requests.length;
  }

  lastRequest(): Request | null {
    return this.requests[this.requests.length - 1] ?? null;
  }

  etagFor(route: AnalyticsRoute): string | undefined {
    return this.etags.get(route);
  }

  clearEtag(route: AnalyticsRoute): boolean {
    this.cache.delete(route);
    return this.etags.delete(route);
  }

  reset(): void {
    this.etags.clear();
    this.cache.clear();
    this.requests.length = 0;
    this.counter = 0;
  }
}

export function createLocalTransport(
  service: LocalAnalyticsService,
): Transport {
  return (request) => service.handle(request);
}

export function createAnalyticsClient(
  options: ClientOptions = {},
): AnalyticsClient {
  return new AnalyticsClient(options);
}

export function wireSeriesName(raw: Record<string, unknown>): string {
  return parseSeriesName(raw.name);
}

export function wireDimensions(raw: Record<string, unknown>): string[] {
  const entry = seriesFromWire(raw);
  return dimensionKeys(entry);
}

export function envelopeMeta<T>(
  envelope: ApiEnvelope<T>,
): Record<string, unknown> {
  return { ...apiMetaToWireLocal(envelope) };
}

function apiMetaToWireLocal<T>(
  envelope: ApiEnvelope<T>,
): Record<string, unknown> {
  return {
    request_id: envelope.meta.requestId,
    page: envelope.meta.page,
    per_page: envelope.meta.perPage,
    total: envelope.meta.total,
    etag: envelope.meta.etag,
    version: envelope.meta.version,
  };
}

export function failureCode(value: unknown): string {
  if (typeof value !== "object" || value === null) return "";
  const error = (value as Record<string, unknown>).error;
  if (typeof error !== "object" || error === null) return "";
  const code = (error as Record<string, unknown>).code;
  return typeof code === "string" ? code : "";
}

export function replyEtag(data: unknown): string {
  return `W/"${stableChecksum(data)}"`;
}

export function canonicalBody(data: unknown): string {
  return canonicalJson(data);
}

export function defaultDashboard(): Dashboard {
  return makeDashboard({ id: "main", title: "Analytics" });
}

export function defaultGoal(metric = "findings"): Goal {
  return makeGoal({ id: "goal", metric, target: 10 });
}
