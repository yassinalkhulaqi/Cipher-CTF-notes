# RedScribe v6 — Dashboard analytics (frontend)

This document describes the TypeScript/React half of the
`dev/v6-19-dashboard-analytics` branch. It owns
`frontend/src/features/v6-dashboard-analytics/`, the node:test suite
`frontend/scripts/v6-dashboard-analytics.test.ts` and the manifest
`frontend/scripts/test-suites/v6-19.json`.

## Design rules

- Only dependencies already declared by the frontend are used: `react`,
  `react-dom`, `zustand` and `lucide-react`.
- Domain logic lives in pure modules with no React imports so node:test can
  exercise it without a DOM or a transport.
- No clock, randomness, network access or external assets. Dates are parsed
  from strings with `Date.UTC` arithmetic and never from the current time.
- The feature owns `dashboard-analytics.css`; no shared stylesheet is edited.
- Components are accessible: labelled form controls, `aria-pressed` series
  toggles, `role="img"` SVGs with labels and per-element titles, a
  `progressbar` role for goals, live status regions, visible `:focus-visible`
  outlines and reduced-motion support.

## Module map

### `types.ts`

The shared vocabulary and pure helpers, mirroring the Python models:

- Closed enumerations (`MetricUnit`, `AggregationKind`, `BucketGranularity`,
  `GoalDirection`, `GoalStatus`, `ChartType`, `ExportFormat`) with
  `parse*`/`is*` guards.
- Samples and series: `Sample`, `MetricSeries`, `makeSample`, `makeSeries`,
  `appendSample`, `recordSample`, `seriesWindow`, dimension helpers and
  `seriesChecksum`.
- Dates: `parseDateText`, `formatDateParts`, `dayNumber`,
  `dateFromDayNumber`, `addDays`, `weekdayIndex`, `isoWeek`, `daysInMonth`,
  `isLeapYear`.
- Goals, widgets, dashboards and grid placements (`makeGoal`, `makeWidget`,
  `makeDashboard`).
- Aggregate/bucket/geometry result interfaces.
- Validation and API helpers: `ValidationIssue`, `formatIssue`, `issuesAt`,
  `firstIssue`, `canonicalJson`, `stableChecksum`, `ApiMeta`, `ApiEnvelope`,
  `makeEnvelope`, `isApiEnvelope`, `ApiFailure`, `makeApiFailure`,
  `isApiFailure`.

### `aggregate.ts`

Mirrors the backend reductions: `mean`, `median`, `percentile`, `stddev`,
`minimum`, `maximum`, `total`, `movingAverage`, `rateOfChange`,
`cumulativeSum`, `aggregate`, `aggregateMany`, `summary`, `groupBy`,
`groupCounts`, `groupValue`, `minMaxScale`, `zScores` and `outliers`.

### `buckets.ts`

`bucketStart`, `bucketEnd`, `bucketKey`, `advanceBucket`, `bucketDates`,
`bucketSeries` (gap filling on by default), `bucketKeys`, `bucketTotals`,
`gapKeys` and `densify`.

### `geometry.ts`

Deterministic SVG-ready geometry for `bar`, `line`, `sparkline` and `donut`
charts, plus `pathFromPoints`, `ringSegmentPath`, `polarPoint`,
`geometryFor`, `keysForSeries`, `chartExtent`, `pointCount` and
`geometrySummary`.

### `layout.ts`

First-fit grid placement with collision handling: `placeWidgets`,
`nextFreeSlot`, `layoutRows`, `layoutCollisions`, `placementMap`,
`placementCells`, widget copy helpers and dashboard mutations
(`dashboardWithWidget`, `dashboardWithoutWidget`, `dashboardMovedWidget`,
`dashboardResizedWidget`). `validateDashboardLayout` reports moved widgets as
warnings.

### `goals.ts`

`evaluateGoal` computes progress, remaining distance and status for increase
and decrease goals; `evaluateGoals`, `worstGoalStatus`, `bestOfStatuses`,
`goalStatusLabel`, `goalProgressLabel`, `goalDirectionLabel`, `achievedCount`
and `sortGoals` support the goal cards.

### `export.ts`

CSV/JSON export mirroring the backend: `seriesColumns`, `seriesRows`,
`escapeCsv`, `rowsToCsv`, `toCsv`, `toJson`, `exportSeries`,
`exportAggregate`, `exportBuckets`, `exportGroups` and `parseCsv`.

### `state.ts`

A pure reducer (`reduceAnalytics`) over series, dashboard, goals, selection,
aggregation, chart and undo/redo history, wrapped in a zustand store
(`useAnalyticsStore`). Selectors (`seriesList`, `selectedSeries`, `goalList`,
`dashboardMetrics`, `goalProgress`, `canUndo`, `canRedo`) derive view data
without side effects.

### `api.ts`

`AnalyticsClient` speaks the same dotted routes over a fetch-like `Transport`
with request ids, ETag caching and typed `AnalyticsClientError` failures.
`LocalAnalyticsService` is an in-memory loopback implementation used by tests
and stories; `seriesToWire`/`seriesFromWire`, `goalToWire`/`goalFromWire`,
`widgetToWire`/`widgetFromWire` and `dashboardToWire`/`dashboardFromWire` map
domain models to JSON.

### Components

- `DashboardAnalytics.tsx` composes the toolbar, series panel, widget grid,
  goal cards, editor and export preview.
- `WidgetCard.tsx` renders one widget with its aggregate and actions.
- `MetricChart.tsx` renders bar, line, sparkline, donut and stat views from
  geometry.
- `WidgetEditor.tsx` is a labelled form for creating and editing widgets.
- `GoalCard.tsx` renders goal progress with a `progressbar` role.
- `SeriesPanel.tsx` lists series and records new samples.
- `dashboard-analytics.css` styles the whole feature.

## Usage

```tsx
import { DashboardAnalytics } from "./features/v6-dashboard-analytics/DashboardAnalytics";

export function AnalyticsRoute() {
  return <DashboardAnalytics />;
}
```

The component starts empty and offers a deterministic demo dataset. Programmatic
use goes through the pure reducer:

```ts
import { initialAnalyticsState, reduceAnalytics } from "./state";
import { makeSeries } from "./types";

let state = initialAnalyticsState();
state = reduceAnalytics(state, {
  type: "series/add",
  series: makeSeries({ name: "latency", samples: [] }),
});
```

## Testing

`frontend/scripts/v6-dashboard-analytics.test.ts` is registered in
`frontend/scripts/test-suites/v6-19.json`. It covers types, aggregations,
buckets, geometry, grid layout, goals, exports, the state reducer and the API
client against the local service.

```sh
cd frontend
npm run typecheck
npm test
```
