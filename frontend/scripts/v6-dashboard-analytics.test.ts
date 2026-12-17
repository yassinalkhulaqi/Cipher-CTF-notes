import assert from "node:assert/strict";
import test from "node:test";

import {
  AggregationKind,
  BucketGranularity,
  ChartType,
  ExportFormat,
  GoalDirection,
  GoalStatus,
  MetricUnit,
  addDays,
  appendSample,
  bestGoalStatus,
  canonicalJson,
  clamp,
  dayNumber,
  daysInMonth,
  dimensionKeys,
  dimensionValues,
  filterDimension,
  firstIssue,
  formatIssue,
  formatNumber,
  goalStatusRank,
  isApiEnvelope,
  isApiFailure,
  isLeapYear,
  isoWeek,
  issuesAt,
  latestSample,
  makeApiFailure,
  makeDashboard,
  makeEnvelope,
  makeGoal,
  makeSample,
  makeSeries,
  makeWidget,
  nextSequence,
  normalizeDimensions,
  padRequestId,
  parseAggregationKind,
  parseBucketGranularity,
  parseChartType,
  parseDateText,
  parseDimensionKey,
  parseExportFormat,
  parseMetricUnit,
  parseSeriesName,
  parseWidgetId,
  recordSample,
  seriesChecksum,
  seriesRange,
  seriesSequences,
  seriesValues,
  seriesWindow,
  stableChecksum,
  truncateText,
  uniqueStrings,
  validationIssue,
  weekdayIndex,
  type MetricSeries,
} from "../src/features/v6-dashboard-analytics/types";
import {
  aggregate,
  aggregateMany,
  aggregateValue,
  cumulativeSum,
  groupBy,
  groupCounts,
  groupValue,
  maximum,
  mean,
  median,
  minMaxScale,
  minimum,
  movingAverage,
  normalizeWindow,
  outliers,
  percentile,
  rateOfChange,
  sortedValues,
  stddev,
  summary,
  total,
  unassignedLabel,
  valuesOf,
  zScores,
} from "../src/features/v6-dashboard-analytics/aggregate";
import {
  advanceBucket,
  bucketDates,
  bucketEnd,
  bucketKey,
  bucketKeys,
  bucketSeries,
  bucketStart,
  bucketTotals,
  densify,
  gapKeys,
} from "../src/features/v6-dashboard-analytics/buckets";
import {
  barGeometry,
  chartExtent,
  donutGeometry,
  geometryFor,
  geometrySummary,
  keysForSeries,
  lineGeometry,
  pathFromPoints,
  pointCount,
  polarPoint,
  ringSegmentPath,
  sparklineGeometry,
} from "../src/features/v6-dashboard-analytics/geometry";
import {
  dashboardLayout,
  dashboardMovedWidget,
  dashboardResizedWidget,
  dashboardWithWidget,
  dashboardWithoutWidget,
  findWidget,
  layoutCollisions,
  layoutRows,
  nextFreeSlot,
  placeWidgets,
  placementCells,
  placementMap,
  validateDashboardLayout,
  widgetIds,
  widgetWithChart,
  widgetWithPosition,
  widgetWithSpan,
  widgetsUsingMetric,
} from "../src/features/v6-dashboard-analytics/layout";
import {
  achievedCount,
  bestOfStatuses,
  evaluateGoal,
  evaluateGoals,
  goalDirectionLabel,
  goalProgressLabel,
  goalStatusLabel,
  sortGoals,
  worstGoalStatus,
} from "../src/features/v6-dashboard-analytics/goals";
import {
  aggregateRow,
  bucketRows,
  escapeCsv,
  exportAggregate,
  exportBuckets,
  exportGroups,
  exportSeries,
  groupRows,
  parseCsv,
  rowsToCsv,
  seriesColumns,
  seriesRows,
  toCsv,
  toJson,
} from "../src/features/v6-dashboard-analytics/export";
import {
  canRedo,
  canUndo,
  dashboardMetrics,
  goalList,
  goalProgress,
  initialAnalyticsState,
  reduceAnalytics,
  selectedSeries,
  seriesList,
  seriesMetric,
  snapshotOf,
} from "../src/features/v6-dashboard-analytics/state";
import {
  AnalyticsClient,
  AnalyticsClientError,
  LocalAnalyticsService,
  createAnalyticsClient,
  createLocalTransport,
  dashboardFromWire,
  dashboardToWire,
  defaultDashboard,
  defaultGoal,
  failureCode,
  goalFromWire,
  goalToWire,
  queryString,
  replyEtag,
  routeUrl,
  seriesFromWire,
  seriesToWire,
  widgetFromWire,
  widgetToWire,
} from "../src/features/v6-dashboard-analytics/api";

function numbered(values: readonly number[], name = "latency"): MetricSeries {
  return makeSeries({
    name,
    samples: values.map((value, index) =>
      makeSample({ sequence: index, value }),
    ),
  });
}

function dimensioned(): MetricSeries {
  return makeSeries({
    name: "findings",
    samples: [
      makeSample({
        sequence: 0,
        value: 1,
        date: "2026-01-05",
        dimensions: { severity: "low" },
      }),
      makeSample({
        sequence: 1,
        value: 3,
        date: "2026-01-05",
        dimensions: { severity: "high" },
      }),
      makeSample({
        sequence: 2,
        value: 5,
        date: "2026-01-07",
        dimensions: { severity: "high" },
      }),
      makeSample({ sequence: 3, value: 7, date: "2026-01-08" }),
    ],
  });
}

test("series names, dimension keys and widget ids normalize", () => {
  assert.equal(parseSeriesName("  Latency "), "latency");
  assert.throws(() => parseSeriesName("bad name"));
  assert.throws(() => parseSeriesName(""));
  assert.equal(parseDimensionKey("Severity"), "severity");
  assert.throws(() => parseDimensionKey("9lives"));
  assert.equal(parseWidgetId(" Widget-1 "), "widget-1");
  assert.throws(() => parseWidgetId("Bad Id"));
});

test("date helpers are deterministic and overflow-safe", () => {
  assert.deepEqual(parseDateText("2026-01-07"), {
    year: 2026,
    month: 1,
    day: 7,
  });
  assert.throws(() => parseDateText("2026-02-30"));
  assert.throws(() => parseDateText("07/01/2026"));
  assert.equal(daysInMonth(2024, 2), 29);
  assert.equal(daysInMonth(2026, 2), 28);
  assert.equal(isLeapYear(2024), true);
  assert.equal(isLeapYear(2100), false);
  assert.equal(addDays("2026-01-31", 1), "2026-02-01");
  assert.equal(addDays("2026-01-01", -1), "2025-12-31");
  assert.equal(weekdayIndex("2026-01-05"), 0);
  assert.deepEqual(isoWeek("2026-01-07"), { year: 2026, week: 2 });
  assert.equal(
    dayNumber({ year: 2026, month: 1, day: 6 }),
    dayNumber({ year: 2026, month: 1, day: 5 }) + 1,
  );
});

test("samples normalize dates and dimensions", () => {
  const sample = makeSample({
    sequence: 2,
    value: 4,
    date: "2026-01-05",
    dimensions: { Tag: " Web " },
  });
  assert.equal(sample.value, 4);
  assert.deepEqual(sample.dimensions, { tag: "Web" });
  assert.throws(() => makeSample({ sequence: -1, value: 1 }));
  assert.throws(() => makeSample({ sequence: 0, value: Number.NaN }));
  assert.throws(() => makeSample({ sequence: 0, value: 1, date: "nope" }));
  assert.deepEqual(normalizeDimensions({ b: "2", a: "1" }), { a: "1", b: "2" });
  assert.throws(() => normalizeDimensions({ tag: " " }));
});

test("series enforce monotonic sequences and immutable updates", () => {
  const series = makeSeries({
    name: "latency",
    unit: "seconds",
    samples: [makeSample({ sequence: 0, value: 1 })],
  });
  assert.equal(latestSample(series)?.value, 1);
  assert.equal(nextSequence(series), 1);
  const recorded = recordSample(series, 2.5, { date: "2026-01-06" });
  assert.equal(recorded.samples.length, 2);
  assert.equal(recorded.revision, 2);
  assert.equal(recorded.samples[1].date, "2026-01-06");
  assert.throws(() =>
    appendSample(recorded, makeSample({ sequence: 1, value: 1 })),
  );
  assert.throws(() =>
    makeSeries({
      name: "latency",
      samples: [
        makeSample({ sequence: 1, value: 1 }),
        makeSample({ sequence: 0, value: 2 }),
      ],
    }),
  );
  assert.deepEqual(seriesSequences(recorded), [0, 1]);
  assert.deepEqual(seriesValues(recorded), [1, 2.5]);
  assert.equal(seriesWindow(recorded, 1).samples[0].sequence, 1);
  assert.equal(seriesChecksum(series), seriesChecksum(series));
});

test("dimension helpers filter and enumerate", () => {
  const series = dimensioned();
  assert.deepEqual(dimensionKeys(series), ["severity"]);
  assert.deepEqual(dimensionValues(series, "severity"), ["high", "low"]);
  assert.equal(filterDimension(series, "severity", "high").samples.length, 2);
  assert.deepEqual(seriesRange(series), [1, 7]);
  assert.equal(seriesRange(makeSeries({ name: "empty" })), null);
});

test("canonical JSON and checksums are stable", () => {
  assert.equal(canonicalJson({ b: 1, a: 2 }), '{"a":2,"b":1}');
  assert.equal(stableChecksum({ a: 1 }), stableChecksum({ a: 1 }));
  assert.notEqual(stableChecksum({ a: 1 }), stableChecksum({ a: 2 }));
  assert.equal(formatNumber(3), "3");
  assert.equal(formatNumber(Math.PI), "3.14");
  assert.equal(formatNumber(Number.NaN), "0");
  assert.equal(clamp(5, 0, 3), 3);
  assert.equal(truncateText("abcdef", 4), "abc…");
  assert.equal(truncateText("abc", 4), "abc");
  assert.deepEqual(uniqueStrings(["a", "a", "b"]), ["a", "b"]);
  assert.equal(padRequestId(7), "v6-000007");
});

test("enum parsers accept case variants and reject unknown values", () => {
  assert.equal(parseMetricUnit("COUNT"), "count");
  assert.equal(parseAggregationKind("Moving_Average"), "moving-average");
  assert.equal(parseBucketGranularity("WEEK"), "week");
  assert.equal(parseChartType("DONUT"), "donut");
  assert.equal(parseExportFormat("csv"), "csv");
  assert.throws(() => parseAggregationKind("mode"));
  assert.throws(() => parseChartType("pie"));
  assert.equal(bestGoalStatus(["at-risk", "met"]), "met");
  assert.equal(goalStatusRank("met"), 3);
  assert.equal(goalStatusRank("off-track"), 0);
});

test("goals, widgets and dashboards validate their invariants", () => {
  const goal = makeGoal({ id: "g1", metric: "findings", target: 10 });
  assert.equal(goal.direction, GoalDirection.INCREASE);
  assert.equal(goal.warningRatio, 0.8);
  assert.throws(() => makeGoal({ id: "g", metric: "m", target: 0 }));
  assert.throws(() =>
    makeGoal({ id: "g", metric: "m", target: 1, warningRatio: 2 }),
  );
  const widget = makeWidget({ id: "w1", title: " W ", metric: "Latency" });
  assert.equal(widget.title, "W");
  assert.equal(widget.metric, "latency");
  assert.throws(() =>
    makeWidget({ id: "w", title: "W", metric: "m", span: 13 }),
  );
  const dashboard = makeDashboard({ id: "Main", title: "Main" });
  assert.equal(dashboard.id, "main");
  assert.throws(() => makeDashboard({ id: "main", title: "Main", columns: 0 }));
});

test("validation and API envelope helpers", () => {
  const issue = validationIssue("a", "b", "p");
  assert.equal(formatIssue(issue), "p: a (b)");
  assert.equal(issuesAt([issue], "p").length, 1);
  assert.equal(firstIssue([]), null);
  assert.equal(firstIssue([issue]), issue);
  const envelope = makeEnvelope([1, 2], { total: 2 });
  assert.equal(isApiEnvelope(envelope), true);
  assert.equal(isApiEnvelope({ data: [] }), false);
  assert.equal(isApiFailure(makeApiFailure("x", "y")), true);
  assert.equal(isApiFailure({}), false);
  assert.equal(unassignedLabel(), "__unassigned__");
});

test("aggregations cover every scalar kind", () => {
  const series = numbered([1, 2, 3, 4]);
  assert.equal(mean(valuesOf(series)), 2.5);
  assert.equal(median(valuesOf(series)), 2.5);
  assert.equal(total([1, 2, 3]), 6);
  assert.deepEqual(sortedValues([3, 1, 2]), [1, 2, 3]);
  assert.equal(minimum([3, 1, 2]), 1);
  assert.equal(maximum([3, 1, 2]), 3);
  assert.equal(stddev([1, 2, 3, 4]), Math.sqrt(1.25));
  assert.equal(percentile([1, 2, 3, 4, 5], 25), 2);
  assert.equal(percentile([1, 2, 3, 4, 5], 90), 4.6);
  assert.equal(percentile([], 90), 0);
  assert.throws(() => percentile([1], 101));
  assert.equal(aggregate(series, AggregationKind.COUNT).value, 4);
  assert.equal(aggregate(series, AggregationKind.SUM).value, 10);
  assert.equal(aggregate(series, AggregationKind.MEAN).value, 2.5);
  assert.equal(aggregate(series, AggregationKind.MEDIAN).value, 2.5);
  assert.equal(aggregate(series, AggregationKind.MIN).value, 1);
  assert.equal(aggregate(series, AggregationKind.MAX).value, 4);
  assert.equal(
    aggregate(series, AggregationKind.STDDEV).value,
    Math.sqrt(1.25),
  );
  assert.equal(aggregate(series, AggregationKind.P99).value, 3.97);
  assert.equal(
    aggregateMany(series, [AggregationKind.MIN, AggregationKind.MAX]).length,
    2,
  );
  assert.equal(aggregateValue(series, AggregationKind.MAX), 4);
});

test("windowed aggregations emit points", () => {
  const series = numbered([1, 2, 3, 4]);
  assert.deepEqual(
    movingAverage(series, 2).map((point) => point.value),
    [1.5, 2.5, 3.5],
  );
  assert.deepEqual(
    rateOfChange(numbered([10, 15, 12])).map((point) => point.value),
    [0.5, -0.2],
  );
  assert.deepEqual(
    cumulativeSum(series).map((point) => point.value),
    [1, 3, 6, 10],
  );
  const moving = aggregate(series, AggregationKind.MOVING_AVERAGE, 2);
  assert.equal(moving.window, 2);
  assert.equal(moving.count, 3);
  assert.equal(moving.value, 3.5);
  assert.equal(aggregate(series, AggregationKind.CUMULATIVE_SUM).value, 10);
  assert.equal(aggregate(series, AggregationKind.RATE_OF_CHANGE).count, 3);
  assert.equal(normalizeWindow(3), 3);
  assert.throws(() => normalizeWindow(0));
  assert.throws(() => normalizeWindow(1000));
});

test("summaries and grouping are deterministic", () => {
  const stats = summary(numbered([1, 2, 3, 4]));
  assert.equal(stats.count, 4);
  assert.equal(stats.total, 10);
  assert.ok(Math.abs(stats.p90 - 3.7) < 1e-9);
  const grouped = groupBy(dimensioned(), "severity");
  assert.deepEqual(
    grouped.groups.map((group) => group.value),
    ["high", "low"],
  );
  assert.equal(grouped.groups[0].count, 2);
  assert.equal(grouped.groups[0].total, 8);
  assert.equal(grouped.unassigned, 1);
  assert.equal(grouped.count, 4);
  assert.deepEqual(groupCounts(dimensioned(), "severity"), [
    ["high", 2],
    ["low", 1],
  ]);
  assert.equal(groupValue(grouped, "low"), 1);
  assert.equal(groupValue(grouped, "missing"), 0);
  assert.deepEqual(minMaxScale([2, 4, 6]), [0, 0.5, 1]);
  assert.deepEqual(zScores([1, 1, 1]), [0, 0, 0]);
  assert.deepEqual(outliers([0, 0, 0, 0, 0, 100]), [5]);
});

test("bucket keys derive from dates without a clock", () => {
  assert.equal(bucketStart("2026-01-07", BucketGranularity.DAY), "2026-01-07");
  assert.equal(bucketStart("2026-01-07", BucketGranularity.WEEK), "2026-01-05");
  assert.equal(
    bucketStart("2026-01-07", BucketGranularity.MONTH),
    "2026-01-01",
  );
  assert.equal(bucketEnd("2026-01-07", BucketGranularity.WEEK), "2026-01-11");
  assert.equal(bucketEnd("2026-01-07", BucketGranularity.MONTH), "2026-01-31");
  assert.equal(bucketKey("2026-01-07", BucketGranularity.DAY), "2026-01-07");
  assert.equal(bucketKey("2026-01-07", BucketGranularity.WEEK), "2026-W02");
  assert.equal(bucketKey("2026-01-07", BucketGranularity.MONTH), "2026-01");
  assert.equal(
    advanceBucket("2026-01-31", BucketGranularity.DAY),
    "2026-02-01",
  );
  assert.equal(
    advanceBucket("2026-01-07", BucketGranularity.WEEK),
    "2026-01-12",
  );
  assert.equal(
    advanceBucket("2026-12-07", BucketGranularity.MONTH),
    "2027-01-01",
  );
  assert.deepEqual(
    bucketDates("2026-01-05", "2026-01-07", BucketGranularity.DAY),
    ["2026-01-05", "2026-01-06", "2026-01-07"],
  );
  assert.throws(() =>
    bucketDates("2026-01-07", "2026-01-05", BucketGranularity.DAY),
  );
});

test("bucketing fills calendar gaps", () => {
  const result = bucketSeries(dimensioned(), BucketGranularity.DAY);
  assert.deepEqual(
    result.buckets.map((bucket) => bucket.key),
    ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"],
  );
  assert.equal(result.buckets[0].total, 4);
  assert.equal(result.buckets[1].filled, true);
  assert.equal(result.count, 4);
  assert.equal(result.total, 16);
  assert.deepEqual(gapKeys(result), ["2026-01-06"]);
  assert.equal(
    bucketSeries(dimensioned(), BucketGranularity.DAY, { fillGaps: false })
      .buckets.length,
    3,
  );
  assert.equal(
    bucketSeries(dimensioned(), BucketGranularity.MONTH).buckets.length,
    1,
  );
  assert.deepEqual(bucketKeys(dimensioned()), [
    "2026-01-05",
    "2026-01-06",
    "2026-01-07",
    "2026-01-08",
  ]);
  assert.deepEqual(bucketTotals(dimensioned()), [4, 0, 5, 7]);
});

test("bucketing validates inputs", () => {
  assert.throws(() =>
    bucketSeries(
      makeSeries({
        name: "x",
        samples: [makeSample({ sequence: 0, value: 1 })],
      }),
    ),
  );
  const empty = makeSeries({ name: "x" });
  assert.throws(() => bucketSeries(empty));
  const filled = bucketSeries(empty, BucketGranularity.DAY, {
    start: "2026-01-01",
    end: "2026-01-02",
  });
  assert.equal(filled.buckets.length, 2);
  assert.ok(filled.buckets.every((bucket) => bucket.filled));
  assert.throws(() =>
    bucketSeries(dimensioned(), BucketGranularity.DAY, {
      start: "2026-02-01",
      end: "2026-01-01",
    }),
  );
});

test("densify turns buckets into a dense series", () => {
  const dense = densify(dimensioned());
  assert.deepEqual(
    dense.samples.map((sample) => sample.value),
    [4, 0, 5, 7],
  );
  assert.equal(dense.samples[1].label, "gap");
  assert.deepEqual(
    dense.samples.map((sample) => sample.sequence),
    [0, 1, 2, 3],
  );
});

test("bar geometry inverts the y axis", () => {
  const geometry = barGeometry([1, 2, 3], {
    width: 100,
    height: 50,
    padding: 5,
    gap: 2,
  });
  assert.equal(geometry.bars.length, 3);
  assert.equal(geometry.maxValue, 3);
  assert.ok(Math.abs(geometry.bars[2].height - 40) < 1e-9);
  assert.ok(Math.abs(geometry.bars[2].y - 5) < 1e-9);
  assert.ok(Math.abs(geometry.baseline - 45) < 1e-9);
  assert.ok(Math.abs(geometry.bars[0].ratio - 1 / 3) < 1e-9);
  const negative = barGeometry([-2, 2], { width: 100, height: 50 });
  assert.ok(negative.bars[0].y > negative.bars[1].y);
  assert.equal(
    barGeometry([], { width: 10, height: 10, padding: 1 }).bars.length,
    0,
  );
  assert.deepEqual(
    barGeometry([1, 2], { keys: ["a", "b"] }).bars.map((bar) => bar.key),
    ["a", "b"],
  );
  assert.throws(() => barGeometry([1], { width: 0 }));
});

test("line and sparkline geometry emit stable paths", () => {
  const line = lineGeometry([0, 5, 10], { width: 110, height: 50, padding: 5 });
  assert.equal(line.points[0].x, 5);
  assert.equal(line.points[1].x, 55);
  assert.equal(line.points[2].x, 105);
  assert.ok(line.path.startsWith("M "));
  assert.equal(line.minValue, 0);
  assert.equal(line.maxValue, 10);
  assert.equal(lineGeometry([4], { width: 100, height: 50 }).points[0].x, 50);
  const spark = sparklineGeometry([1, 3, 2]);
  assert.equal(spark.points.length, 3);
  assert.equal(spark.width, 120);
  assert.equal(pathFromPoints([]), "");
  assert.equal(pathFromPoints(line.points), line.path);
});

test("donut geometry builds ring segments", () => {
  const donut = donutGeometry([1, 1, 4], {
    labels: ["a", "b", "c"],
    radius: 40,
    thickness: 10,
  });
  assert.equal(donut.total, 6);
  assert.ok(Math.abs(donut.arcs[2].ratio - 2 / 3) < 1e-9);
  assert.equal(donut.arcs[0].startAngle, -90);
  assert.ok(Math.abs(donut.arcs[2].endAngle - 270) < 1e-9);
  assert.equal(donut.arcs[2].largeArc, true);
  assert.ok(donut.arcs[2].path.startsWith("M "));
  const empty = donutGeometry([0, 0]);
  assert.equal(empty.total, 0);
  assert.ok(empty.arcs.every((arc) => arc.path === ""));
  const full = donutGeometry([5], { radius: 20, thickness: 5 });
  assert.equal(full.arcs[0].path.split("A").length - 1, 4);
  assert.throws(() => donutGeometry([-1]));
  assert.throws(() => donutGeometry([1], { radius: 10, thickness: 10 }));
});

test("polar points and ring paths", () => {
  assert.deepEqual(polarPoint(0, 0, 10, 0), [10, 0]);
  const path = ringSegmentPath(50, 50, 20, 10, 0, 90);
  assert.ok(path.startsWith("M "));
  assert.ok(path.endsWith("Z"));
  assert.throws(() => ringSegmentPath(0, 0, 10, 10, 0, 90));
});

test("geometry dispatch and measures", () => {
  assert.equal(geometryFor(ChartType.BAR, [1]).kind, "bar");
  assert.equal(geometryFor(ChartType.LINE, [1]).kind, "line");
  assert.equal(geometryFor(ChartType.SPARKLINE, [1]).kind, "sparkline");
  assert.equal(geometryFor(ChartType.DONUT, [1]).kind, "donut");
  assert.throws(() => geometryFor(ChartType.STAT, [1]));
  assert.deepEqual(chartExtent(barGeometry([1, 2])), [0, 2]);
  assert.deepEqual(chartExtent(donutGeometry([1, 2])), [0, 3]);
  assert.equal(pointCount(barGeometry([1, 2])), 2);
  assert.equal(pointCount(donutGeometry([1, 2])), 2);
  assert.equal(pointCount(lineGeometry([1, 2])), 2);
  assert.equal(geometrySummary(null), "No geometry");
  assert.equal(geometrySummary(barGeometry([1])), "1 bars");
  assert.deepEqual(
    keysForSeries(
      makeSeries({
        name: "x",
        samples: [
          makeSample({ sequence: 0, value: 1 }),
          makeSample({ sequence: 1, value: 2, label: "b" }),
        ],
      }),
    ),
    ["0", "b"],
  );
});

test("grid placement is first-fit and collision-free", () => {
  const widgets = [
    makeWidget({ id: "a", title: "A", metric: "m", span: 2 }),
    makeWidget({ id: "b", title: "B", metric: "m", column: 1 }),
  ];
  const placements = placeWidgets(widgets, 4);
  assert.deepEqual(
    placements.map((entry) => [entry.id, entry.row, entry.column, entry.moved]),
    [
      ["a", 0, 0, false],
      ["b", 0, 2, true],
    ],
  );
  assert.equal(layoutRows(placements), 1);
  assert.deepEqual(layoutCollisions(placements), []);
  assert.deepEqual(placementCells(placements[0]), ["0:0", "0:1"]);
  assert.equal(placementMap(placements).get("b")?.column, 2);
  assert.deepEqual(nextFreeSlot(new Set(["0:0"]), 2, 1), [0, 1]);
  assert.equal(
    placeWidgets(
      [makeWidget({ id: "a", title: "A", metric: "m", span: 8 })],
      2,
    )[0].span,
    2,
  );
  assert.throws(() => placeWidgets([widgets[0], widgets[0]], 2));
});

test("layout collisions stack widgets on later rows", () => {
  const widgets = [
    makeWidget({ id: "a", title: "A", metric: "m", span: 2 }),
    makeWidget({ id: "b", title: "B", metric: "m", column: 1 }),
    makeWidget({ id: "c", title: "C", metric: "m", span: 4 }),
  ];
  const placements = placeWidgets(widgets, 4);
  const positions = placementMap(placements);
  assert.equal(positions.get("c")?.row, 1);
  assert.deepEqual(layoutCollisions(placements), []);
});

test("dashboard mutations keep widget sets valid", () => {
  const dashboard = makeDashboard({ id: "main", title: "Main", columns: 2 });
  const widget = makeWidget({ id: "w1", title: "W", metric: "latency" });
  const added = dashboardWithWidget(dashboard, widget);
  assert.equal(added.widgets.length, 1);
  assert.equal(added.revision, 2);
  assert.equal(findWidget(added, "w1")?.id, "w1");
  assert.equal(findWidget(added, "missing"), null);
  assert.deepEqual(widgetIds(added), ["w1"]);
  const moved = dashboardMovedWidget(added, "w1", 2, 1);
  assert.equal(moved.widgets[0].row, 2);
  const resized = dashboardResizedWidget(moved, "w1", 2);
  assert.equal(resized.widgets[0].span, 2);
  assert.equal(dashboardWithoutWidget(resized, "w1").widgets.length, 0);
  assert.throws(() => dashboardMovedWidget(added, "missing", 0, 0));
  assert.equal(widgetWithPosition(widget, 1, 1).row, 1);
  assert.equal(widgetWithSpan(widget, 2).span, 2);
  assert.equal(widgetWithChart(widget, ChartType.DONUT).chart, "donut");
  assert.equal(widgetsUsingMetric(added, "latency").length, 1);
  const layout = dashboardLayout(added);
  assert.equal(layout.placements.length, 1);
  assert.equal(layout.rows, 1);
});

test("layout validation warns when widgets are moved", () => {
  const dashboard = makeDashboard({
    id: "main",
    title: "Main",
    columns: 2,
    widgets: [
      makeWidget({ id: "a", title: "A", metric: "m", span: 2 }),
      makeWidget({ id: "b", title: "B", metric: "m", column: 1 }),
    ],
  });
  const issues = validateDashboardLayout(dashboard);
  assert.equal(issues.length, 1);
  assert.equal(issues[0].code, "warning");
  assert.equal(issues[0].path, "widgets.b");
});

test("goal evaluation tracks direction and status", () => {
  const goal = makeGoal({ id: "g", metric: "m", target: 100 });
  assert.equal(evaluateGoal(goal, 120).status, GoalStatus.MET);
  assert.equal(evaluateGoal(goal, 90).status, GoalStatus.ON_TRACK);
  assert.equal(evaluateGoal(goal, 50).status, GoalStatus.AT_RISK);
  assert.equal(evaluateGoal(goal, 10).status, GoalStatus.OFF_TRACK);
  assert.ok(Math.abs(evaluateGoal(goal, 90).remaining - 10) < 1e-9);
  const decrease = makeGoal({
    id: "d",
    metric: "m",
    target: 5,
    direction: GoalDirection.DECREASE,
  });
  assert.equal(evaluateGoal(decrease, 4).status, GoalStatus.MET);
  assert.equal(evaluateGoal(decrease, 6).status, GoalStatus.ON_TRACK);
  assert.equal(evaluateGoal(decrease, 10).status, GoalStatus.AT_RISK);
  assert.equal(evaluateGoal(decrease, 20).status, GoalStatus.OFF_TRACK);
  const results = evaluateGoals(
    [goal, makeGoal({ id: "o", metric: "missing", target: 1 })],
    (metric) => (metric === "m" ? 50 : null),
  );
  assert.equal(results.length, 1);
  assert.equal(
    worstGoalStatus([evaluateGoal(goal, 90), evaluateGoal(goal, 50)]),
    "at-risk",
  );
  assert.equal(
    bestOfStatuses([evaluateGoal(goal, 90), evaluateGoal(goal, 50)]),
    "on-track",
  );
  assert.equal(goalStatusLabel(GoalStatus.AT_RISK), "At risk");
  assert.ok(goalProgressLabel(evaluateGoal(goal, 50)).includes("50%"));
  assert.equal(
    goalDirectionLabel(GoalDirection.DECREASE),
    "Decrease to target",
  );
  assert.equal(achievedCount([evaluateGoal(goal, 120)]), 1);
  assert.equal(
    sortGoals([
      makeGoal({ id: "b", metric: "m", target: 1 }),
      makeGoal({ id: "a", metric: "m", target: 1 }),
    ])[0].id,
    "a",
  );
});

test("series exports produce stable CSV and JSON", () => {
  const series = makeSeries({
    name: "findings",
    samples: [
      makeSample({
        sequence: 0,
        value: 1,
        date: "2026-01-05",
        dimensions: { severity: "low" },
      }),
      makeSample({ sequence: 1, value: 2 }),
    ],
  });
  assert.deepEqual(seriesColumns(series), [
    "sequence",
    "date",
    "value",
    "label",
    "severity",
  ]);
  assert.equal(seriesRows(series)[0].severity, "low");
  assert.equal(seriesRows(series)[1].severity, "");
  assert.equal(escapeCsv("plain"), "plain");
  assert.equal(escapeCsv("a,b"), '"a,b"');
  assert.equal(escapeCsv('say "hi"'), '"say ""hi"""');
  assert.equal(escapeCsv(null), "");
  const csv = toCsv(series);
  assert.equal(csv.split("\n")[0], "sequence,date,value,label,severity");
  assert.equal(csv.endsWith("\n"), true);
  assert.equal(toJson(series).startsWith('{"description":""'), true);
  assert.equal(exportSeries(series, ExportFormat.CSV), csv);
  assert.equal(exportSeries(series, ExportFormat.JSON), toJson(series));
  assert.deepEqual(parseCsv('a,b\n1,"x,y"\n'), [{ a: "1", b: "x,y" }]);
  assert.throws(() => parseCsv("a,b\n1\n"));
  assert.equal(rowsToCsv([{ b: 1 }], ["a", "b"]), "a,b\n,1\n");
});

test("aggregate, bucket and group exports work", () => {
  const series = numbered([1, 2, 3]);
  const result = aggregate(series, AggregationKind.MEAN);
  assert.equal(aggregateRow(result).value, 2);
  assert.ok(
    exportAggregate(result, ExportFormat.CSV).startsWith(
      "series,kind,value,count,window",
    ),
  );
  assert.ok(exportAggregate(result, ExportFormat.JSON).startsWith("{"));
  const buckets = bucketSeries(
    makeSeries({
      name: "s",
      samples: [makeSample({ sequence: 0, value: 1, date: "2026-01-05" })],
    }),
  );
  assert.equal(bucketRows(buckets)[0].key, "2026-01-05");
  assert.ok(
    exportBuckets(buckets, ExportFormat.CSV).startsWith("key,start,end"),
  );
  assert.ok(exportBuckets(buckets, ExportFormat.JSON).startsWith("{"));
  const grouped = groupBy(dimensioned(), "severity");
  assert.equal(groupRows(grouped)[0].value, "high");
  assert.ok(
    exportGroups(grouped, ExportFormat.CSV).startsWith("dimension,value,count"),
  );
  assert.ok(exportGroups(grouped, ExportFormat.JSON).startsWith("{"));
});

test("state reducer handles series, widgets, goals and history", () => {
  let state = initialAnalyticsState();
  assert.equal(state.revision, 0);
  assert.equal(state.selected, null);
  assert.equal(canUndo(state), false);
  state = reduceAnalytics(state, {
    type: "series/add",
    series: makeSeries({
      name: "latency",
      samples: [makeSample({ sequence: 0, value: 1 })],
    }),
  });
  assert.equal(state.selected, "latency");
  assert.equal(state.revision, 1);
  assert.equal(seriesList(state).length, 1);
  assert.equal(selectedSeries(state)?.name, "latency");
  assert.equal(seriesMetric(state, "latency"), 1);
  const unchanged = reduceAnalytics(state, {
    type: "series/select",
    name: "missing",
  });
  assert.equal(unchanged, state);
  state = reduceAnalytics(state, {
    type: "series/record",
    name: "latency",
    value: 3,
  });
  assert.equal(seriesMetric(state, "latency"), 3);
  state = reduceAnalytics(state, {
    type: "aggregation/set",
    kind: AggregationKind.MEDIAN,
  });
  assert.equal(state.aggregation, "median");
  state = reduceAnalytics(state, { type: "chart/set", chart: ChartType.DONUT });
  assert.equal(state.chart, "donut");
  state = reduceAnalytics(state, {
    type: "widget/add",
    widget: makeWidget({ id: "w1", title: "W", metric: "latency" }),
  });
  assert.equal(state.dashboard.widgets.length, 1);
  state = reduceAnalytics(state, {
    type: "widget/move",
    id: "w1",
    row: 2,
    column: 1,
  });
  assert.equal(state.dashboard.widgets[0].row, 2);
  state = reduceAnalytics(state, { type: "widget/span", id: "w1", span: 2 });
  assert.equal(state.dashboard.widgets[0].span, 2);
  state = reduceAnalytics(state, {
    type: "goal/set",
    goal: makeGoal({ id: "g1", metric: "latency", target: 5 }),
  });
  assert.equal(goalList(state).length, 1);
  assert.equal(goalProgress(state)[0].status, "at-risk");
  assert.equal(dashboardMetrics(state).length, 1);
  assert.equal(dashboardMetrics(state)[0].available, true);
  state = reduceAnalytics(state, { type: "dashboard/columns", columns: 2 });
  assert.equal(state.dashboard.columns, 2);
  const undone = reduceAnalytics(state, { type: "history/undo" });
  assert.equal(canRedo(undone), true);
  assert.equal(undone.dashboard.columns, 4);
  state = reduceAnalytics(undone, { type: "history/redo" });
  assert.equal(state.dashboard.columns, 2);
  state = reduceAnalytics(state, { type: "series/remove", name: "latency" });
  assert.equal(seriesList(state).length, 0);
  assert.equal(goalList(state).length, 0);
  state = reduceAnalytics(state, { type: "widget/remove", id: "w1" });
  assert.equal(state.dashboard.widgets.length, 0);
  state = reduceAnalytics(state, { type: "state/reset" });
  assert.equal(Object.keys(state.series).length, 0);
  const hydrated = reduceAnalytics(state, {
    type: "state/hydrate",
    snapshot: snapshotOf(initialAnalyticsState([makeSeries({ name: "x" })])),
  });
  assert.equal(Object.keys(hydrated.series).length, 1);
});

test("state exposes a missing-series widget error", () => {
  let state = initialAnalyticsState();
  state = reduceAnalytics(state, {
    type: "widget/add",
    widget: makeWidget({ id: "w1", title: "W", metric: "ghost" }),
  });
  const entry = dashboardMetrics(state)[0];
  assert.equal(entry.available, false);
  assert.ok(entry.error.includes("Unknown series"));
  assert.equal(goalProgress(state).length, 0);
});

test("API query helpers build stable URLs", () => {
  assert.equal(queryString({ b: 2, a: 1, c: undefined }), "?a=1&b=2");
  assert.equal(queryString(), "");
  assert.equal(
    routeUrl("local://analytics/", "/analytics.health"),
    "local://analytics/analytics.health",
  );
  assert.equal(replyEtag({ a: 1 }), replyEtag({ a: 1 }));
  assert.notEqual(replyEtag({ a: 1 }), replyEtag({ a: 2 }));
  assert.equal(failureCode({ error: { code: "x" } }), "x");
  assert.equal(failureCode({}), "");
  assert.equal(defaultDashboard().id, "main");
  assert.equal(defaultGoal().metric, "findings");
  assert.equal(createAnalyticsClient().requestCount(), 0);
});

test("wire conversions round-trip domain models", () => {
  const series = dimensioned();
  assert.equal(seriesFromWire(seriesToWire(series)).name, series.name);
  assert.deepEqual(
    seriesFromWire(seriesToWire(series)).samples[0].dimensions,
    series.samples[0].dimensions,
  );
  const goal = makeGoal({
    id: "g1",
    metric: "findings",
    target: 5,
    direction: GoalDirection.DECREASE,
  });
  assert.deepEqual(goalFromWire(goalToWire(goal)), goal);
  const widget = makeWidget({
    id: "w1",
    title: "W",
    metric: "findings",
    chart: ChartType.DONUT,
    span: 2,
  });
  assert.deepEqual(widgetFromWire(widgetToWire(widget)), widget);
  const dashboard = makeDashboard({
    id: "main",
    title: "Main",
    widgets: [widget],
  });
  assert.deepEqual(dashboardFromWire(dashboardToWire(dashboard)), dashboard);
});

test("analytics client talks to the local service", async () => {
  const service = new LocalAnalyticsService(true);
  const client = new AnalyticsClient({
    transport: createLocalTransport(service),
  });
  const health = await client.health();
  assert.equal(health.status, "ok");
  assert.equal(health.version, "6.0");
  assert.equal(health.counts.series, 2);
  assert.deepEqual(service.seriesNames(), ["cvss", "findings"]);
  assert.deepEqual(service.dashboardIds(), ["security-overview"]);
  assert.deepEqual(service.goalIds(), ["triage-all"]);
  const series = await client.series();
  assert.deepEqual(
    series.map((entry) => entry.name),
    ["cvss", "findings"],
  );
  assert.equal((await client.series(MetricUnit.SCORE)).length, 1);
  const findings = await client.seriesOne("findings");
  assert.equal(findings.samples.length, 3);
  const aggregated = await client.aggregate("findings", AggregationKind.MEAN);
  assert.ok(Math.abs(aggregated.value - 17 / 3) < 1e-9);
  const grouped = await client.group("findings", "severity");
  assert.deepEqual(
    grouped.groups.map((group) => group.value),
    ["high", "medium"],
  );
  const bucketed = await client.bucket("findings", BucketGranularity.DAY);
  assert.equal(bucketed.buckets.length, 4);
  assert.equal(bucketed.buckets[2].filled, true);
  const exported = await client.exportSeries("findings", ExportFormat.CSV);
  assert.equal(exported.format, "csv");
  assert.ok(exported.content.startsWith("sequence,date,value"));
  const goals = await client.goals();
  assert.equal(goals.length, 1);
  const evaluated = await client.evaluateGoal("triage-all");
  assert.equal(evaluated.current, 9);
  assert.equal(evaluated.status, "off-track");
  const view = await client.dashboardView("security-overview");
  assert.equal(view.rows, 1);
  assert.equal(view.widgets.length, 2);
  assert.equal(view.widgets[0].geometry?.kind, "bar");
  assert.equal(view.goals.length, 1);
  assert.ok(view.checksum.length > 0);
  const snapshot = await client.snapshot();
  assert.equal(snapshot.version, "6.0");
  assert.ok(snapshot.checksum.length > 0);
});

test("client writes series and records samples", async () => {
  const client = new AnalyticsClient({
    transport: createLocalTransport(new LocalAnalyticsService()),
  });
  const created = await client.putSeries(
    makeSeries({
      name: "latency",
      unit: MetricUnit.SECONDS,
      samples: [makeSample({ sequence: 0, value: 1 })],
    }),
  );
  assert.equal(created.revision, 1);
  const recorded = await client.record("latency", 2.5, "2026-01-09");
  assert.equal(recorded.samples[1].value, 2.5);
  assert.equal(recorded.revision, 2);
  await assert.rejects(
    () => client.seriesOne("missing"),
    (error: unknown) =>
      error instanceof AnalyticsClientError &&
      error.code === "not_found" &&
      error.status === 404,
  );
});

test("client caches ETags and replays cached envelopes", async () => {
  const client = new AnalyticsClient({
    transport: createLocalTransport(new LocalAnalyticsService(true)),
  });
  const first = await client.series();
  assert.ok(client.etagFor("analytics.series.list")?.startsWith('W/"'));
  const second = await client.series();
  assert.deepEqual(second, first);
  assert.equal(client.requestCount(), 2);
  assert.equal(
    client.lastRequest()?.headers.get("if-none-match"),
    client.etagFor("analytics.series.list"),
  );
  assert.equal(client.clearEtag("analytics.series.list"), true);
  client.reset();
  assert.equal(client.requestCount(), 0);
  assert.equal(client.lastRequest(), null);
});

test("client translates transport failures", async () => {
  const denied = new AnalyticsClient({
    transport: async () =>
      new Response(
        JSON.stringify({
          error: {
            code: "denied",
            message: "No access",
            details: { scope: "admin" },
          },
        }),
        { status: 403 },
      ),
  });
  await assert.rejects(
    () => denied.health(),
    (error: unknown) =>
      error instanceof AnalyticsClientError &&
      error.code === "denied" &&
      error.details.scope === "admin",
  );
  const malformed = new AnalyticsClient({
    transport: async () =>
      new Response(JSON.stringify({ data: [] }), { status: 200 }),
  });
  await assert.rejects(
    () => malformed.health(),
    (error: unknown) =>
      error instanceof AnalyticsClientError &&
      error.code === "invalid_envelope",
  );
  const stale = new AnalyticsClient({
    transport: async () => new Response(null, { status: 304 }),
  });
  await assert.rejects(
    () => stale.health(),
    (error: unknown) =>
      error instanceof AnalyticsClientError && error.code === "missing_cache",
  );
});
