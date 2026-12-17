import { create } from "zustand";

import {
  AggregationKind,
  ChartType,
  DEFAULT_GRID_COLUMNS,
  MAX_GRID_COLUMNS,
  makeDashboard,
  makeGoal,
  makeSeries,
  makeWidget,
  parseAggregationKind,
  parseChartType,
  parseSeriesName,
  recordSample,
  type AggregationKind as AggregationKindType,
  type ChartType as ChartTypeType,
  seriesWindow,
  type AggregateResult,
  type ChartGeometry,
  type Dashboard,
  type Goal,
  type GoalProgress,
  type GridPlacement,
  type MetricSeries,
  type Widget,
} from "./types";
import {
  dashboardMovedWidget,
  dashboardResizedWidget,
  dashboardWithWidget,
  dashboardWithoutWidget,
  placeWidgets,
  placementMap,
} from "./layout";
import { aggregate, valuesOf } from "./aggregate";
import { geometryFor, keysForSeries } from "./geometry";
import { evaluateGoal } from "./goals";

export const MAX_HISTORY = 50;

export interface AnalyticsSnapshot {
  series: Record<string, MetricSeries>;
  order: string[];
  dashboard: Dashboard;
  goals: Record<string, Goal>;
  selected: string | null;
  aggregation: AggregationKindType;
  chart: ChartTypeType;
}

export interface AnalyticsState extends AnalyticsSnapshot {
  revision: number;
  past: AnalyticsSnapshot[];
  future: AnalyticsSnapshot[];
}

export type AnalyticsAction =
  | { type: "series/add"; series: MetricSeries }
  | { type: "series/remove"; name: string }
  | { type: "series/select"; name: string | null }
  | { type: "series/record"; name: string; value: number; date?: string }
  | { type: "aggregation/set"; kind: AggregationKindType }
  | { type: "chart/set"; chart: ChartTypeType }
  | { type: "dashboard/columns"; columns: number }
  | { type: "widget/add"; widget: Widget }
  | { type: "widget/remove"; id: string }
  | { type: "widget/move"; id: string; row: number; column: number }
  | { type: "widget/span"; id: string; span: number }
  | { type: "goal/set"; goal: Goal }
  | { type: "goal/remove"; id: string }
  | { type: "history/undo" }
  | { type: "history/redo" }
  | { type: "state/hydrate"; snapshot: AnalyticsSnapshot }
  | { type: "state/reset" };

export function makeDashboardSeed(
  dashboard?: Partial<Dashboard> & { id?: string; title?: string },
): Dashboard {
  return makeDashboard({
    id: dashboard?.id ?? "main",
    title: dashboard?.title ?? "Analytics",
    columns: dashboard?.columns ?? DEFAULT_GRID_COLUMNS,
    widgets: dashboard?.widgets ?? [],
    revision: dashboard?.revision ?? 1,
  });
}

export function initialAnalyticsState(
  series: readonly MetricSeries[] = [],
  dashboard?: Partial<Dashboard> & { id?: string; title?: string },
  goals: readonly Goal[] = [],
): AnalyticsState {
  const entries: Record<string, MetricSeries> = {};
  for (const item of series) entries[item.name] = item;
  const goalEntries: Record<string, Goal> = {};
  for (const goal of goals) goalEntries[goal.id] = goal;
  return {
    series: entries,
    order: Object.keys(entries).sort(),
    dashboard: makeDashboardSeed(dashboard),
    goals: goalEntries,
    selected: Object.keys(entries).sort()[0] ?? null,
    aggregation: AggregationKind.MEAN,
    chart: ChartType.LINE,
    revision: 0,
    past: [],
    future: [],
  };
}

export function snapshotOf(state: AnalyticsState): AnalyticsSnapshot {
  return {
    series: state.series,
    order: state.order,
    dashboard: state.dashboard,
    goals: state.goals,
    selected: state.selected,
    aggregation: state.aggregation,
    chart: state.chart,
  };
}

function commit(
  state: AnalyticsState,
  snapshot: AnalyticsSnapshot,
  historical = true,
): AnalyticsState {
  return {
    ...snapshot,
    revision: state.revision + 1,
    past: historical
      ? [...state.past, snapshotOf(state)].slice(-MAX_HISTORY)
      : state.past,
    future: historical ? [] : state.future,
  };
}

export function reduceAnalytics(
  state: AnalyticsState,
  action: AnalyticsAction,
): AnalyticsState {
  switch (action.type) {
    case "series/add": {
      const series = makeSeries(action.series);
      const entries = { ...state.series, [series.name]: series };
      return commit(state, {
        ...snapshotOf(state),
        series: entries,
        order: Object.keys(entries).sort(),
        selected: series.name,
      });
    }
    case "series/remove": {
      const name = action.name.trim().toLowerCase();
      if (state.series[name] === undefined) return state;
      const entries = { ...state.series };
      delete entries[name];
      const order = Object.keys(entries).sort();
      const goals = Object.fromEntries(
        Object.entries(state.goals).filter(([, goal]) => goal.metric !== name),
      );
      return commit(state, {
        ...snapshotOf(state),
        series: entries,
        order,
        goals,
        selected: state.selected === name ? (order[0] ?? null) : state.selected,
      });
    }
    case "series/select": {
      const name =
        action.name === null ? null : action.name.trim().toLowerCase();
      if (name !== null && state.series[name] === undefined) return state;
      if (name === state.selected) return state;
      return commit(state, { ...snapshotOf(state), selected: name }, false);
    }
    case "series/record": {
      const name = action.name.trim().toLowerCase();
      const current = state.series[name];
      if (current === undefined) return state;
      const updated = recordSample(current, action.value, {
        date: action.date ?? "",
      });
      return commit(state, {
        ...snapshotOf(state),
        series: { ...state.series, [name]: updated },
      });
    }
    case "aggregation/set": {
      const kind = parseAggregationKind(action.kind);
      if (kind === state.aggregation) return state;
      return commit(state, { ...snapshotOf(state), aggregation: kind }, false);
    }
    case "chart/set": {
      const chart = parseChartType(action.chart);
      if (chart === state.chart) return state;
      return commit(state, { ...snapshotOf(state), chart }, false);
    }
    case "dashboard/columns": {
      if (action.columns === state.dashboard.columns) return state;
      if (action.columns < 1 || action.columns > MAX_GRID_COLUMNS) {
        throw new Error(`Columns must be between 1 and ${MAX_GRID_COLUMNS}`);
      }
      return commit(state, {
        ...snapshotOf(state),
        dashboard: makeDashboard({
          ...state.dashboard,
          columns: action.columns,
        }),
      });
    }
    case "widget/add": {
      const widget = makeWidget(action.widget);
      return commit(state, {
        ...snapshotOf(state),
        dashboard: dashboardWithWidget(state.dashboard, widget),
      });
    }
    case "widget/remove": {
      return commit(state, {
        ...snapshotOf(state),
        dashboard: dashboardWithoutWidget(state.dashboard, action.id),
      });
    }
    case "widget/move": {
      return commit(state, {
        ...snapshotOf(state),
        dashboard: dashboardMovedWidget(
          state.dashboard,
          action.id,
          action.row,
          action.column,
        ),
      });
    }
    case "widget/span": {
      return commit(state, {
        ...snapshotOf(state),
        dashboard: dashboardResizedWidget(
          state.dashboard,
          action.id,
          action.span,
        ),
      });
    }
    case "goal/set": {
      const goal = makeGoal(action.goal);
      return commit(state, {
        ...snapshotOf(state),
        goals: { ...state.goals, [goal.id]: goal },
      });
    }
    case "goal/remove": {
      const id = action.id.trim().toLowerCase();
      if (state.goals[id] === undefined) return state;
      const goals = { ...state.goals };
      delete goals[id];
      return commit(state, { ...snapshotOf(state), goals });
    }
    case "history/undo": {
      if (state.past.length === 0) return state;
      const previous = state.past[state.past.length - 1];
      return {
        ...previous,
        revision: state.revision + 1,
        past: state.past.slice(0, -1),
        future: [snapshotOf(state), ...state.future].slice(0, MAX_HISTORY),
      };
    }
    case "history/redo": {
      if (state.future.length === 0) return state;
      const next = state.future[0];
      return {
        ...next,
        revision: state.revision + 1,
        past: [...state.past, snapshotOf(state)].slice(-MAX_HISTORY),
        future: state.future.slice(1),
      };
    }
    case "state/hydrate": {
      return {
        ...action.snapshot,
        revision: state.revision + 1,
        past: [],
        future: [],
      };
    }
    case "state/reset":
      return initialAnalyticsState();
    default:
      return state;
  }
}

export function seriesList(state: AnalyticsState): MetricSeries[] {
  return state.order
    .map((name) => state.series[name])
    .filter((entry): entry is MetricSeries => entry !== undefined);
}

export function selectedSeries(state: AnalyticsState): MetricSeries | null {
  return state.selected === null
    ? null
    : (state.series[state.selected] ?? null);
}

export function goalList(state: AnalyticsState): Goal[] {
  return Object.keys(state.goals)
    .sort()
    .map((id) => state.goals[id]);
}

export function canUndo(state: AnalyticsState): boolean {
  return state.past.length > 0;
}

export function canRedo(state: AnalyticsState): boolean {
  return state.future.length > 0;
}

export function seriesMetric(state: AnalyticsState, name: string): number {
  const series = state.series[name.trim().toLowerCase()];
  if (series === undefined || series.samples.length === 0) return 0;
  return series.samples[series.samples.length - 1].value;
}

export interface AnalyticsStore {
  state: AnalyticsState;
  dispatch: (action: AnalyticsAction) => void;
  undo: () => void;
  redo: () => void;
  reset: () => void;
}

export const useAnalyticsStore = create<AnalyticsStore>((set) => ({
  state: initialAnalyticsState(),
  dispatch: (action) =>
    set((current) => ({ state: reduceAnalytics(current.state, action) })),
  undo: () =>
    set((current) => ({
      state: reduceAnalytics(current.state, { type: "history/undo" }),
    })),
  redo: () =>
    set((current) => ({
      state: reduceAnalytics(current.state, { type: "history/redo" }),
    })),
  reset: () =>
    set((current) => ({
      state: reduceAnalytics(current.state, { type: "state/reset" }),
    })),
}));

export function dispatchAnalytics(action: AnalyticsAction): void {
  useAnalyticsStore.getState().dispatch(action);
}

export function selectAnalyticsSeries(name: string): void {
  dispatchAnalytics({ type: "series/select", name: parseSeriesName(name) });
}

export interface WidgetMetrics {
  widget: Widget;
  placement: GridPlacement;
  aggregate: AggregateResult;
  geometry: ChartGeometry | null;
  available: boolean;
  error: string;
}

function emptyAggregate(widget: Widget): AggregateResult {
  return {
    series: widget.metric,
    kind: widget.aggregation,
    value: 0,
    count: 0,
    window: 0,
    points: [],
  };
}

export function dashboardMetrics(state: AnalyticsState): WidgetMetrics[] {
  const placements = placeWidgets(
    state.dashboard.widgets,
    state.dashboard.columns,
  );
  const positions = placementMap(placements);
  return state.dashboard.widgets.map((widget) => {
    const placement = positions.get(widget.id) ?? {
      id: widget.id,
      row: widget.row,
      column: widget.column,
      span: widget.span,
      moved: false,
    };
    const series = state.series[widget.metric];
    if (series === undefined) {
      return {
        widget,
        placement,
        aggregate: emptyAggregate(widget),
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
}

export function goalProgress(state: AnalyticsState): GoalProgress[] {
  return goalList(state)
    .filter((goal) => state.series[goal.metric] !== undefined)
    .map((goal) => evaluateGoal(goal, seriesMetric(state, goal.metric)));
}
