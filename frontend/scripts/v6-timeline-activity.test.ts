import assert from "node:assert/strict";
import test from "node:test";

import {
  ActivityKind,
  DEFAULT_PAGE_LIMIT,
  HEAT_LEVELS,
  Severity,
  GroupField,
  addDays,
  advanceCursor,
  canonicalJson,
  clampLimit,
  clampSequence,
  compareDates,
  cursorMatches,
  dateFromDayNumber,
  datesBetween,
  dayNumber,
  daysInMonth,
  daysBetween,
  eventChecksum,
  eventContent,
  eventFromWire,
  eventSummaryLine,
  filterDescribe,
  filterFromWire,
  filterIsEmpty,
  filterMatches,
  filterToWire,
  firstIssue,
  formatDate,
  formatIssue,
  heatLevel,
  highestSeverity,
  isApiEnvelope,
  isApiFailure,
  isLeapYear,
  issuesAt,
  jsonNormalize,
  makeApiFailure,
  makeApiMeta,
  makeCursor,
  makeEnvelope,
  makeEvent,
  makeFilter,
  makeRetention,
  normalizeActor,
  normalizeSearch,
  normalizeSubject,
  normalizeSubjectPrefix,
  padRequestId,
  parseActivityKind,
  parseDateText,
  parseGroupField,
  parseSeverity,
  retentionShouldApply,
  rewindCursor,
  severityDominates,
  severityRank,
  stableChecksum,
  summarizePayload,
  titleCase,
  truncateText,
  uniqueStrings,
  validationIssue,
  weekdayIndex,
  type ActivityEvent,
} from "../src/features/v6-timeline-activity/types";
import {
  detectGaps,
  eventBySequence,
  filterEvents,
  mergeStreams,
  nextSequence,
  pageAfter,
  pageBefore,
  pageEvents,
  replayStream,
  sequenceSet,
  sortEvents,
} from "../src/features/v6-timeline-activity/timeline";
import {
  activityStats,
  countsByKind,
  countsBySeverity,
  groupCountFor,
  groupEvents,
  groupKey,
  groupTop,
  subjectPrefixes,
  topActors,
} from "../src/features/v6-timeline-activity/grouping";
import {
  buildHeatmap,
  busiestWeekday,
  calendarWeeks,
  heatmapCell,
  heatmapDates,
  intensityLabel,
  weekdayLabel,
} from "../src/features/v6-timeline-activity/heatmap";
import {
  digestDatesInRange,
  digestHighlights,
  digestSeverity,
  makeDigest,
  periodLabel,
  renderDigestText,
} from "../src/features/v6-timeline-activity/digest";
import {
  applyRetention,
  compactEvents,
  mergeSummaries,
  summarizeSegment,
  summariesTotal,
  summaryCovers,
  summaryVerifies,
} from "../src/features/v6-timeline-activity/compaction";
import {
  applyTimelineAction,
  canRedo,
  canUndo,
  currentPage,
  digestView,
  groupedView,
  heatmapView,
  initialTimelineState,
  snapshotOf,
  visibleEvents,
} from "../src/features/v6-timeline-activity/state";
import {
  ActivityClient,
  activityRoute,
  cursorFromWire,
  cursorToWire,
  createLocalTransport,
  envelopeOf,
  isFailure,
  isSuccess,
  responseData,
  responseError,
  summariesAreValid,
  summaryCounts,
  summaryCoverage,
  validateStream,
  wireKinds,
} from "../src/features/v6-timeline-activity/api";

function event(
  sequence: number,
  overrides: Partial<{
    kind: string;
    actor: string;
    subject: string;
    payload: Record<string, unknown>;
    severity: string;
    date: string;
  }> = {},
): ActivityEvent {
  return makeEvent({
    sequence,
    kind: overrides.kind ?? ActivityKind.CREATED,
    actor: overrides.actor ?? "alice",
    subject: overrides.subject ?? `finding:web-${sequence}`,
    payload: overrides.payload ?? { index: sequence },
    severity: overrides.severity ?? Severity.INFO,
    date: overrides.date ?? "",
  });
}

function stream(): ActivityEvent[] {
  return [
    event(1, {
      kind: ActivityKind.CREATED,
      actor: "alice",
      subject: "engagement:acme",
      payload: { title: "ACME" },
      date: "2026-01-05",
    }),
    event(2, {
      kind: ActivityKind.CREATED,
      actor: "alice",
      subject: "finding:web-01",
      payload: { cvss: 6.1 },
      severity: Severity.WARNING,
      date: "2026-01-05",
    }),
    event(3, {
      kind: ActivityKind.EXECUTED,
      actor: "scanner",
      subject: "command:nuclei",
      payload: { templates: 42 },
      date: "2026-01-06",
    }),
    event(4, {
      kind: ActivityKind.UPDATED,
      actor: "bob",
      subject: "finding:web-01",
      payload: { status: "triaged" },
      severity: Severity.SUCCESS,
      date: "2026-01-07",
    }),
    event(5, {
      kind: ActivityKind.FLAGGED,
      actor: "scanner",
      subject: "evidence:capture-2",
      payload: { rule: "bearer" },
      severity: Severity.ERROR,
      date: "2026-01-07",
    }),
    event(6, {
      kind: ActivityKind.RESOLVED,
      actor: "carol",
      subject: "finding:web-01",
      payload: { verified: true },
      severity: Severity.SUCCESS,
      date: "2026-01-09",
    }),
  ];
}

test("enums parse case-insensitively and reject unknown values", () => {
  assert.equal(parseActivityKind(" CREATED "), ActivityKind.CREATED);
  assert.equal(parseActivityKind(ActivityKind.AUTH), ActivityKind.AUTH);
  assert.throws(() => parseActivityKind("teleported"), /Unknown activity kind/);
  assert.equal(parseSeverity("ERROR"), Severity.ERROR);
  assert.throws(() => parseSeverity("loud"), /Unknown severity/);
  assert.equal(parseGroupField("SUBJECT"), GroupField.SUBJECT);
  assert.throws(() => parseGroupField("payload"), /Unknown group field/);
});

test("severity ordering ranks error above info", () => {
  assert.equal(severityRank(Severity.INFO), 0);
  assert.equal(severityRank(Severity.ERROR), 3);
  assert.ok(severityDominates(Severity.ERROR, Severity.WARNING));
  assert.ok(!severityDominates(Severity.SUCCESS, Severity.WARNING));
  assert.equal(
    highestSeverity([Severity.INFO, Severity.ERROR, Severity.SUCCESS]),
    Severity.ERROR,
  );
  assert.equal(highestSeverity([]), Severity.INFO);
});

test("actor, subject and search normalization", () => {
  assert.equal(normalizeActor("  Alice   Smith "), "alice smith");
  assert.throws(() => normalizeActor("-bad"), /Invalid actor/);
  assert.throws(() => normalizeActor(7), /Actor must be a string/);
  assert.equal(normalizeSubject(" finding:web-01 "), "finding:web-01");
  assert.throws(() => normalizeSubject("space inside"), /Invalid subject/);
  assert.equal(normalizeSubjectPrefix(""), "");
  assert.equal(normalizeSubjectPrefix("finding:"), "finding:");
  assert.throws(
    () => normalizeSubjectPrefix("bad prefix"),
    /Invalid subject prefix/,
  );
  assert.equal(normalizeSearch("  Bearer Token "), "bearer token");
  assert.throws(() => normalizeSearch("x".repeat(121)), /at most/);
  assert.throws(() => normalizeSearch("bad\u0000"), /control/);
});

test("date parsing validates calendar dates", () => {
  assert.deepEqual(parseDateText("2026-01-05"), {
    year: 2026,
    month: 1,
    day: 5,
  });
  assert.deepEqual(parseDateText("2024-02-29"), {
    year: 2024,
    month: 2,
    day: 29,
  });
  assert.throws(() => parseDateText("2026-02-30"), /Invalid ISO date/);
  assert.throws(() => parseDateText("2026-13-01"), /Invalid ISO date/);
  assert.throws(() => parseDateText("2026-1-5"), /Invalid ISO date/);
  assert.throws(() => parseDateText(7), /Invalid ISO date/);
  assert.ok(isLeapYear(2024));
  assert.ok(!isLeapYear(2100));
  assert.ok(isLeapYear(2000));
  assert.equal(daysInMonth(2024, 2), 29);
  assert.equal(daysInMonth(2026, 2), 28);
  assert.equal(daysInMonth(2026, 4), 30);
  assert.equal(daysInMonth(2026, 13), 0);
});

test("day numbers, weekdays and date arithmetic agree", () => {
  const epoch = { year: 1970, month: 1, day: 1 };
  assert.equal(dayNumber(epoch), 0);
  assert.equal(weekdayIndex(epoch), 3); // Thursday
  const monday = parseDateText("2026-01-05");
  assert.equal(weekdayIndex(monday), 0);
  assert.equal(formatDate(addDays(monday, 7)), "2026-01-12");
  assert.equal(formatDate(addDays(monday, -5)), "2025-12-31");
  assert.equal(daysBetween(monday, parseDateText("2026-01-12")), 7);
  assert.equal(compareDates(monday, parseDateText("2026-01-06")), -1);
  const roundtrip = dateFromDayNumber(dayNumber(parseDateText("1999-12-31")));
  assert.equal(formatDate(roundtrip), "1999-12-31");
  assert.deepEqual(datesBetween("2026-01-30", "2026-02-02"), [
    "2026-01-30",
    "2026-01-31",
    "2026-02-01",
    "2026-02-02",
  ]);
  assert.throws(() => datesBetween("2026-02-02", "2026-01-30"), /until/);
});

test("payload summaries are sorted, rendered and bounded", () => {
  assert.equal(
    summarizePayload({ zeta: 1, alpha: "text", beta: true }),
    "alpha=text, beta=true, zeta=1",
  );
  const long = summarizePayload({ key: "x".repeat(200) }, 20);
  assert.equal(long.length, 20);
  assert.ok(long.endsWith("…"));
  assert.equal(summarizePayload({ k: 1 }, 0), "");
  assert.equal(summarizePayload({ text: "a\nb" }), "text=a b");
});

test("canonical JSON and checksums are stable", () => {
  assert.equal(canonicalJson({ b: 2, a: 1 }), '{"a":1,"b":2}');
  assert.equal(canonicalJson([1, Number.NaN]), "[1,null]");
  assert.deepEqual(jsonNormalize({ b: [2, 1], a: "x" }), { a: "x", b: [2, 1] });
  assert.equal(stableChecksum({ a: 1, b: 2 }), stableChecksum({ b: 2, a: 1 }));
  assert.notEqual(stableChecksum([1, 2]), stableChecksum([2, 1]));
  assert.equal(stableChecksum("x").length, 8);
});

test("events validate input and derive a checksum", () => {
  const base = event(1);
  assert.equal(base.sequence, 1);
  assert.equal(base.summary, "index=1");
  assert.equal(base.checksum, event(1).checksum);
  assert.notEqual(base.checksum, event(2).checksum);
  assert.equal(
    base.checksum,
    eventChecksum({ ...base, payload: base.payload }),
  );
  assert.equal(eventContent(base).kind, ActivityKind.CREATED);
  assert.throws(
    () => makeEvent({ sequence: 0, kind: "created", actor: "a", subject: "b" }),
    /positive integer/,
  );
  assert.throws(
    () =>
      makeEvent({ sequence: 1.5, kind: "created", actor: "a", subject: "b" }),
    /positive integer/,
  );
  assert.throws(
    () => makeEvent({ sequence: 1, kind: "nope", actor: "a", subject: "b" }),
    /Unknown activity kind/,
  );
  assert.throws(
    () =>
      makeEvent({
        sequence: 1,
        kind: "created",
        actor: "a",
        subject: "b",
        date: "bad",
      }),
    /Invalid ISO date/,
  );
  const fromWire = eventFromWire(base as unknown as Record<string, unknown>);
  assert.equal(fromWire.sequence, base.sequence);
  assert.equal(fromWire.subject, base.subject);
  assert.ok(
    eventSummaryLine(base).startsWith(
      "#1 undated info/created alice -> finding:web-1: ",
    ),
  );
});

test("cursor helpers clamp and match bounds", () => {
  assert.equal(clampLimit(0), 1);
  assert.equal(clampLimit(10_000), 500);
  assert.equal(clampLimit(Number.NaN), DEFAULT_PAGE_LIMIT);
  assert.equal(clampSequence(-3), 0);
  assert.equal(clampSequence(2.9), 2);
  const cursor = makeCursor({ after: 2, before: 5, limit: 10 });
  assert.ok(!cursorMatches(cursor, event(2)));
  assert.ok(cursorMatches(cursor, event(3)));
  assert.ok(!cursorMatches(cursor, event(5)));
  assert.equal(advanceCursor(cursor, 3).after, 3);
  assert.equal(rewindCursor(3, 5).before, 3);
  assert.throws(
    () => makeCursor({ after: 5, before: 5 }),
    /greater than after/,
  );
  assert.deepEqual(cursorFromWire(cursorToWire(cursor)), cursor);
});

test("filters combine kind, actor, severity, prefix and search", () => {
  const empty = makeFilter();
  assert.ok(filterIsEmpty(empty));
  assert.ok(filterMatches(empty, event(1)));
  assert.equal(filterDescribe(empty), "all events");
  const filter = makeFilter({
    kinds: [ActivityKind.CREATED, ActivityKind.CREATED],
    actor: "Alice",
    minSeverity: Severity.WARNING,
    subjectPrefix: "finding:",
    search: "INDEX",
  });
  assert.deepEqual(filter.kinds, [ActivityKind.CREATED]);
  assert.equal(filter.actor, "alice");
  assert.ok(filterMatches(filter, event(3, { severity: Severity.ERROR })));
  assert.ok(!filterMatches(filter, event(3)));
  assert.ok(
    !filterMatches(
      filter,
      event(3, { actor: "bob", severity: Severity.ERROR }),
    ),
  );
  assert.ok(
    !filterMatches(
      filter,
      event(3, { kind: ActivityKind.AUTH, severity: Severity.ERROR }),
    ),
  );
  assert.ok(
    !filterMatches(
      filter,
      event(3, { subject: "note:x", severity: Severity.ERROR }),
    ),
  );
  assert.ok(
    !filterMatches(
      filter,
      event(3, { payload: { other: 1 }, severity: Severity.ERROR }),
    ),
  );
  assert.match(filterDescribe(filter), /kinds=created/);
  assert.deepEqual(filterFromWire(filterToWire(filter)), filter);
});

test("small text helpers behave", () => {
  assert.equal(truncateText("abcdef", 4), "abc…");
  assert.equal(truncateText("abc", 4), "abc");
  assert.equal(truncateText("abc", 0), "");
  assert.equal(titleCase("hello_world-again"), "Hello World Again");
  assert.deepEqual(uniqueStrings(["b", "a", "b"]), ["b", "a"]);
  const issue = validationIssue("invalid_kind", "Unknown kind", "event.kind");
  assert.equal(formatIssue(issue), "event.kind: invalid_kind (Unknown kind)");
  assert.equal(formatIssue(validationIssue("x", "y")), "x: y");
  assert.equal(firstIssue([issue]), issue);
  assert.equal(firstIssue([]), null);
  assert.deepEqual(
    issuesAt([issue, validationIssue("z", "w", "other")], "event.kind"),
    [issue],
  );
  assert.throws(() => validationIssue("", "y"), /blank/);
  assert.equal(padRequestId(3), "req-000003");
});

test("API envelope helpers validate shapes", () => {
  const meta = makeApiMeta({ requestId: "req-000001", total: 2 });
  assert.equal(meta.version, "6.0");
  assert.throws(() => makeApiMeta({ page: 0 }), /Invalid API metadata/);
  const envelope = makeEnvelope({ ok: true }, { requestId: "req-000001" });
  assert.ok(isApiEnvelope(envelope));
  assert.ok(!isApiEnvelope({ data: 1 }));
  const failure = makeApiFailure("nope", "Not found", { id: 1 });
  assert.ok(isApiFailure(failure));
  assert.ok(!isApiFailure({ error: { code: 1 } }));
  assert.throws(() => makeApiFailure("", "x"), /blank/);
});

test("retention policies validate and trigger", () => {
  const policy = makeRetention({ keepLast: 5, maxEvents: 10 });
  assert.ok(retentionShouldApply(policy, 11));
  assert.ok(!retentionShouldApply(policy, 10));
  assert.ok(!retentionShouldApply(makeRetention(), 10_000));
  assert.throws(() => makeRetention({ keepLast: -1 }), /keepLast/);
  assert.throws(() => makeRetention({ segmentSize: 0 }), /segmentSize/);
  assert.throws(() => makeRetention({ maxEvents: 0 }), /maxEvents/);
  assert.throws(() => retentionShouldApply(policy, -1), /negative/);
});

test("heat levels scale from zero to the maximum", () => {
  assert.equal(heatLevel(0, 10), 0);
  assert.equal(heatLevel(1, 10), 1);
  assert.equal(heatLevel(5, 10), 2);
  assert.equal(heatLevel(10, 10), HEAT_LEVELS);
  assert.equal(heatLevel(3, 0), 0);
});

test("timeline sorts, filters and pages by sequence", () => {
  const events = stream();
  assert.deepEqual(
    sortEvents([event(3), event(1)]).map((item) => item.sequence),
    [1, 3],
  );
  assert.deepEqual(
    filterEvents(events, null).map((item) => item.sequence),
    [1, 2, 3, 4, 5, 6],
  );
  const filtered = filterEvents(events, makeFilter({ actor: "alice" }));
  assert.deepEqual(
    filtered.map((item) => item.sequence),
    [1, 2],
  );

  const first = pageEvents(events, makeCursor({ limit: 2 }));
  assert.deepEqual(
    first.items.map((item) => item.sequence),
    [1, 2],
  );
  assert.equal(first.total, 6);
  assert.ok(first.hasMore);
  assert.deepEqual(first.next, makeCursor({ after: 2, limit: 2 }));
  assert.deepEqual(first.previous, makeCursor({ before: 1, limit: 2 }));

  const second = pageEvents(events, first.next!);
  assert.deepEqual(
    second.items.map((item) => item.sequence),
    [3, 4],
  );
  const last = pageEvents(events, makeCursor({ after: 4, limit: 2 }));
  assert.ok(!last.hasMore);
  assert.equal(last.next, null);

  assert.deepEqual(
    pageAfter(events, 4, 10).items.map((item) => item.sequence),
    [5, 6],
  );
  assert.deepEqual(
    pageBefore(events, 4, 2).items.map((item) => item.sequence),
    [2, 3],
  );
  assert.ok(pageBefore(events, 4, 2).hasMore);
  assert.deepEqual(
    pageBefore(events, 10, 10).items.map((item) => item.sequence),
    [1, 2, 3, 4, 5, 6],
  );
  assert.deepEqual(pageEvents([], makeCursor()).items, []);
});

test("gap detection covers internal, leading and trailing ranges", () => {
  assert.deepEqual(detectGaps(stream()), []);
  const sparse = [event(1), event(4), event(5), event(9)];
  assert.deepEqual(detectGaps(sparse), [
    { start: 2, end: 3, count: 2 },
    { start: 6, end: 8, count: 3 },
  ]);
  assert.deepEqual(detectGaps([event(3), event(4)], 1, 6), [
    { start: 1, end: 2, count: 2 },
    { start: 5, end: 6, count: 2 },
  ]);
  assert.deepEqual(detectGaps([], 2, 4), [{ start: 2, end: 4, count: 3 }]);
  assert.deepEqual(detectGaps([]), []);
});

test("replay orders, deduplicates and skips old events", () => {
  const report = replayStream([event(2), event(1), event(2), event(4)]);
  assert.deepEqual(
    report.events.map((item) => item.sequence),
    [1, 2, 4],
  );
  assert.equal(report.duplicates, 1);
  assert.equal(report.skipped, 0);
  assert.deepEqual(report.gaps, [{ start: 3, end: 3, count: 1 }]);

  const fromThree = replayStream([event(1), event(2), event(5)], 3);
  assert.deepEqual(
    fromThree.events.map((item) => item.sequence),
    [5],
  );
  assert.equal(fromThree.skipped, 2);
  assert.deepEqual(fromThree.gaps, [{ start: 3, end: 4, count: 2 }]);
  assert.deepEqual(replayStream([]), {
    events: [],
    gaps: [],
    duplicates: 0,
    skipped: 0,
  });
});

test("merge keeps the first stream and records conflicts", () => {
  const merged = mergeStreams([event(1), event(3)], [event(2), event(4)]);
  assert.deepEqual(
    merged.events.map((item) => item.sequence),
    [1, 2, 3, 4],
  );
  assert.equal(merged.duplicates, 0);
  assert.deepEqual(merged.conflicts, []);

  const identical = mergeStreams(
    [event(1, { payload: { a: 1 } })],
    [event(1, { payload: { a: 1 } })],
  );
  assert.equal(identical.events.length, 1);
  assert.equal(identical.duplicates, 1);
  assert.deepEqual(identical.conflicts, []);

  const left = event(1, { payload: { source: "left" } });
  const right = event(1, { payload: { source: "right" } });
  const conflicted = mergeStreams([left], [right]);
  assert.equal(conflicted.events[0], left);
  assert.equal(conflicted.conflicts.length, 1);
  assert.equal(conflicted.conflicts[0].keptChecksum, left.checksum);
  assert.equal(conflicted.conflicts[0].droppedChecksum, right.checksum);

  const triple = mergeStreams([event(2)], [event(1)], [event(2), event(3)]);
  assert.deepEqual(
    triple.events.map((item) => item.sequence),
    [1, 2, 3],
  );
  assert.equal(triple.duplicates, 1);
});

test("sequence lookup helpers use binary search", () => {
  const ordered = sortEvents(stream());
  assert.equal(eventBySequence(ordered, 3)?.sequence, 3);
  assert.equal(eventBySequence(ordered, 99), null);
  assert.equal(eventBySequence([], 1), null);
  assert.equal(nextSequence(ordered), 7);
  assert.equal(nextSequence([]), 1);
  assert.equal(nextSequence([event(9)]), 10);
  assert.deepEqual(
    [...sequenceSet([event(2), event(2), event(5)])].sort(),
    [2, 5],
  );
});

test("grouping aggregates counts, ranges and severities", () => {
  const events = stream();
  assert.equal(groupKey(events[1], GroupField.ACTOR), "alice");
  assert.equal(groupKey(events[1], GroupField.KIND), ActivityKind.CREATED);
  assert.equal(groupKey(events[1], GroupField.SUBJECT), "finding:web-01");
  assert.equal(groupKey(events[1], GroupField.SEVERITY), Severity.WARNING);

  const grouping = groupEvents(events, GroupField.ACTOR);
  assert.deepEqual(
    grouping.groups.map((group) => group.key),
    ["alice", "bob", "carol", "scanner"],
  );
  assert.equal(grouping.total, 6);
  assert.equal(grouping.groups[0].count, 2);
  assert.equal(grouping.groups[0].firstSequence, 1);
  assert.equal(grouping.groups[0].lastSequence, 2);
  assert.deepEqual(grouping.groups[0].bySeverity, { info: 1, warning: 1 });
  assert.equal(groupCountFor(grouping, "alice"), 2);
  assert.equal(groupCountFor(grouping, "nobody"), 0);

  const byCount = groupTop(grouping, 2);
  assert.deepEqual(
    byCount.map((group) => group.key),
    ["alice", "scanner"],
  );

  assert.deepEqual(topActors(events, 2), [
    { actor: "alice", count: 2 },
    { actor: "scanner", count: 2 },
  ]);
  assert.deepEqual(countsByKind(events), {
    created: 2,
    executed: 1,
    flagged: 1,
    resolved: 1,
    updated: 1,
  });
  assert.deepEqual(countsBySeverity(events), {
    error: 1,
    info: 2,
    success: 2,
    warning: 1,
  });
  assert.deepEqual(subjectPrefixes(events), [
    "command",
    "engagement",
    "evidence",
    "finding",
  ]);
});

test("activity statistics describe the stream", () => {
  const stats = activityStats(stream());
  assert.equal(stats.count, 6);
  assert.equal(stats.firstSequence, 1);
  assert.equal(stats.lastSequence, 6);
  assert.equal(stats.actors, 4);
  assert.equal(stats.subjects, 4);
  assert.equal(stats.dated, 6);
  assert.equal(stats.undated, 0);
  const empty = activityStats([]);
  assert.equal(empty.count, 0);
  assert.equal(empty.firstSequence, 0);
  assert.equal(empty.subjects, 0);
});

test("heatmap buckets dates, weekdays and levels", () => {
  const heatmap = buildHeatmap(stream());
  assert.deepEqual(heatmapDates(heatmap), [
    "2026-01-05",
    "2026-01-06",
    "2026-01-07",
    "2026-01-09",
  ]);
  assert.equal(heatmap.maxCount, 2);
  assert.equal(heatmap.total, 6);
  assert.equal(heatmap.undated, 0);
  assert.equal(heatmap.peakDate, "2026-01-05");
  assert.deepEqual(heatmap.weekdayTotals, [2, 1, 2, 0, 1, 0, 0]);
  assert.equal(heatmap.cells[0].level, 4);
  assert.equal(heatmap.cells[1].level, 2);
  assert.equal(heatmapCell(heatmap, "2026-01-07")?.count, 2);
  assert.equal(heatmapCell(heatmap, "2026-01-08"), null);

  const undated = buildHeatmap([event(1), event(2, { date: "2026-01-05" })]);
  assert.equal(undated.total, 1);
  assert.equal(undated.undated, 1);
  assert.deepEqual(buildHeatmap([]).cells, []);

  const weeks = calendarWeeks(
    buildHeatmap([
      event(1, { date: "2026-01-05" }),
      event(2, { date: "2026-01-20" }),
    ]),
  );
  assert.equal(weeks.length, 3);
  assert.equal(weeks[0][0], "2026-01-05");
  assert.equal(weeks[2][1], "2026-01-20");
  assert.equal(weeks[2][0], null);
  assert.deepEqual(calendarWeeks(buildHeatmap([])), []);

  assert.equal(weekdayLabel(0), "Mon");
  assert.equal(weekdayLabel(-1), "Sun");
  assert.equal(intensityLabel(0), "no activity");
  assert.equal(intensityLabel(1), "low activity");
  assert.equal(intensityLabel(2), "moderate activity");
  assert.equal(intensityLabel(3), "high activity");
  assert.equal(intensityLabel(4), "peak activity");
  assert.equal(busiestWeekday(heatmap), "Mon");
  assert.equal(busiestWeekday(buildHeatmap([])), "");
});

test("digest summarises a period deterministically", () => {
  const digest = makeDigest(stream(), "week-1", 2);
  assert.equal(digest.period, "week-1");
  assert.equal(digest.count, 6);
  assert.equal(digest.firstSequence, 1);
  assert.equal(digest.lastSequence, 6);
  assert.equal(digest.byKind.created, 2);
  assert.equal(digest.bySeverity.success, 2);
  assert.deepEqual(
    digest.topActors.map((entry) => entry.actor),
    ["alice", "scanner"],
  );
  assert.equal(digest.gapCount, 0);
  assert.ok(
    digest.highlights.some((line) =>
      line.includes("highest severity: error at #5"),
    ),
  );
  assert.ok(
    digest.highlights.some((line) => line.includes("peak day: 2026-01-05")),
  );
  assert.ok(digest.highlights.includes("sequence is contiguous"));
  assert.ok(digest.highlights.length <= 6);
  assert.equal(digest.checksum, makeDigest(stream(), "week-1", 2).checksum);

  const gapped = makeDigest([event(1), event(4)]);
  assert.equal(gapped.gapCount, 1);
  assert.ok(
    gapped.highlights.some((line) =>
      line.includes("1 sequence gaps (2 missing)"),
    ),
  );

  const empty = makeDigest([]);
  assert.equal(empty.count, 0);
  assert.deepEqual(empty.highlights, ["no events in period"]);
  assert.ok(renderDigestText(empty).includes("events: 0"));

  const text = renderDigestText(digest);
  assert.equal(text, renderDigestText(digest));
  assert.ok(text.startsWith("Activity digest\n"));
  assert.ok(text.includes("period: week-1"));
  assert.ok(text.includes("kinds: created=2"));
  assert.ok(text.endsWith(`checksum: ${digest.checksum}`));

  assert.deepEqual(digestHighlights([]), ["no events in period"]);
  assert.equal(periodLabel(), "all");
  assert.equal(periodLabel("2026-01-01"), "2026-01-01..");
  assert.equal(periodLabel("", "2026-01-09"), "..2026-01-09");
  assert.equal(
    periodLabel("2026-01-01", "2026-01-09"),
    "2026-01-01..2026-01-09",
  );
  assert.equal(digestSeverity(digest), Severity.ERROR);
  assert.equal(
    digestDatesInRange(stream(), "2026-01-06", "2026-01-07").length,
    3,
  );
});

test("summaries preserve counts and checksums", () => {
  const summary = summarizeSegment(stream().slice(0, 3));
  assert.equal(summary.firstSequence, 1);
  assert.equal(summary.lastSequence, 3);
  assert.equal(summary.count, 3);
  assert.deepEqual(summary.byKind, { created: 2, executed: 1 });
  assert.deepEqual(summary.byActor, { alice: 2, scanner: 1 });
  assert.deepEqual(summary.bySeverity, { info: 2, warning: 1 });
  assert.ok(summaryVerifies(summary));
  assert.ok(summaryCovers(summary, 2));
  assert.ok(!summaryCovers(summary, 4));
  assert.throws(() => summarizeSegment([]), /empty/);

  const left = summarizeSegment(stream().slice(0, 2));
  const right = summarizeSegment(stream().slice(2, 4));
  const merged = mergeSummaries(left, right);
  assert.equal(merged.firstSequence, 1);
  assert.equal(merged.lastSequence, 4);
  assert.equal(merged.count, 4);
  assert.deepEqual(merged.byKind, { created: 2, executed: 1, updated: 1 });
  assert.ok(summaryVerifies(merged));
  assert.throws(() => mergeSummaries(right, left), /disjoint/);
  assert.equal(summariesTotal([left, right]), 4);
  assert.equal(summariesTotal([]), 0);
});

test("compaction folds old events without losing the total", () => {
  const events = stream();
  const result = compactEvents(events, 2, 2);
  assert.deepEqual(
    result.kept.map((item) => item.sequence),
    [5, 6],
  );
  assert.equal(result.removed, 4);
  assert.equal(result.preserved, 4);
  assert.equal(result.total, 6);
  assert.equal(result.summaries.length, 2);
  assert.equal(result.summaries[0].firstSequence, 1);
  assert.equal(result.summaries[1].lastSequence, 4);

  const nothing = compactEvents(events, 10);
  assert.equal(nothing.removed, 0);
  assert.deepEqual(nothing.summaries, []);
  assert.equal(nothing.total, 6);

  const all = compactEvents(events, 0, 4);
  assert.deepEqual(all.kept, []);
  assert.equal(all.preserved, 6);
  assert.equal(all.summaries.length, 2);

  const existing = summarizeSegment(events.slice(0, 2));
  const withExisting = compactEvents(events.slice(2), 1, 100, [existing]);
  assert.equal(withExisting.summaries[0], existing);
  assert.equal(withExisting.preserved, existing.count + 3);

  const capped = compactEvents(events, 0, 1, [], 2);
  assert.equal(capped.summaries.length, 2);
  assert.equal(capped.summaries[0].firstSequence, 1);
  assert.equal(capped.summaries[0].lastSequence, 5);
  assert.equal(capped.preserved, 6);

  assert.throws(() => compactEvents(events, -1), /keepLast/);
  assert.throws(() => compactEvents(events, 0, 0), /segmentSize/);
  assert.throws(() => compactEvents(events, 0, 1, [], 0), /maxSummaries/);

  const policy = makeRetention({ keepLast: 1, maxEvents: 2, segmentSize: 2 });
  const applied = applyRetention(events, [], policy);
  assert.ok(applied !== null);
  assert.equal(applied?.total, 6);
  assert.equal(applyRetention(events.slice(0, 2), [], policy), null);
});

test("state reducer appends, filters, pages and keeps history", () => {
  let state = initialTimelineState(stream());
  assert.equal(state.events.length, 6);
  assert.equal(state.revision, 0);
  assert.ok(!canUndo(state));

  state = applyTimelineAction(state, { type: "event/select", sequence: 2 });
  assert.equal(state.selected, 2);
  assert.equal(state.revision, 1);

  state = applyTimelineAction(state, {
    type: "filter/set",
    filter: { actor: "alice" },
  });
  assert.equal(state.filter.actor, "alice");
  assert.deepEqual(
    visibleEvents(state).map((item) => item.sequence),
    [1, 2],
  );
  assert.ok(canUndo(state));

  state = applyTimelineAction(state, {
    type: "cursor/set",
    cursor: { limit: 1 },
  });
  assert.deepEqual(
    currentPage(state).items.map((item) => item.sequence),
    [1],
  );
  state = applyTimelineAction(state, { type: "page/next" });
  assert.equal(state.cursor.after, 1);
  assert.deepEqual(
    currentPage(state).items.map((item) => item.sequence),
    [2],
  );
  state = applyTimelineAction(state, { type: "page/next" });
  assert.equal(state.cursor.after, 1);
  state = applyTimelineAction(state, { type: "page/previous" });
  assert.equal(state.cursor.after, 0);

  state = applyTimelineAction(state, {
    type: "field/set",
    field: GroupField.KIND,
  });
  assert.equal(groupedView(state).field, GroupField.KIND);
  assert.equal(heatmapView(state).total, 2);
  assert.equal(digestView(state).count, 2);

  const appended = event(7);
  state = applyTimelineAction(state, { type: "event/append", event: appended });
  assert.equal(state.events.length, 7);
  const duplicate = applyTimelineAction(state, {
    type: "event/append",
    event: appended,
  });
  assert.equal(duplicate, state);

  state = applyTimelineAction(state, { type: "filter/reset" });
  assert.ok(filterIsEmpty(state.filter));

  const typing = applyTimelineAction(state, {
    type: "filter/set",
    filter: { actor: "-" },
  });
  assert.equal(typing.filter.actor, "-");
  const validTyping = applyTimelineAction(typing, {
    type: "filter/set",
    filter: { actor: "Alice" },
  });
  assert.equal(validTyping.filter.actor, "alice");

  const before = state.events.length;
  state = applyTimelineAction(state, { type: "stream/compact", keepLast: 1 });
  assert.ok(state.summaries.length > 0);
  assert.equal(state.events.length + summariesTotal(state.summaries), before);

  state = applyTimelineAction(state, {
    type: "retention/set",
    policy: makeRetention({ keepLast: 3 }),
  });
  assert.equal(state.retention.keepLast, 3);

  const merged = applyTimelineAction(state, {
    type: "stream/merge",
    events: [event(99)],
  });
  assert.ok(merged.events.some((item) => item.sequence === 99));

  const undone = applyTimelineAction(merged, { type: "history/undo" });
  assert.ok(!undone.events.some((item) => item.sequence === 99));
  assert.ok(canRedo(undone));
  const redone = applyTimelineAction(undone, { type: "history/redo" });
  assert.ok(redone.events.some((item) => item.sequence === 99));

  const reset = applyTimelineAction(redone, {
    type: "state/reset",
    events: [event(1)],
  });
  assert.equal(reset.events.length, 1);
  assert.equal(reset.revision, 0);
  assert.deepEqual(snapshotOf(reset).events, reset.events);

  const replaced = applyTimelineAction(reset, {
    type: "stream/replace",
    events: stream(),
  });
  assert.equal(replaced.events.length, 6);
});

test("local API routes answer health, append and pages", () => {
  const events = stream();
  const health = activityRoute(events, "activity.health");
  assert.equal(health.status, 200);
  assert.equal(health.error, null);
  const healthData = health.data as Record<string, unknown>;
  assert.equal(healthData.events, 6);
  assert.equal(healthData.next_sequence, 7);
  assert.equal(healthData.gaps, 0);

  const appended = activityRoute(events, "activity.event.append", {
    kind: "created",
    actor: "dave",
    subject: "note:intro",
    payload: { title: "Intro" },
  });
  assert.equal(appended.status, 201);
  assert.equal((appended.data as ActivityEvent).sequence, 7);

  const invalid = activityRoute(events, "activity.event.append", {
    kind: "nope",
  });
  assert.equal(invalid.status, 400);
  assert.equal(invalid.error?.code, "invalid_request");

  const got = activityRoute(events, "activity.event.get", { sequence: 2 });
  assert.equal((got.data as ActivityEvent).sequence, 2);
  const missing = activityRoute(events, "activity.event.get", { sequence: 99 });
  assert.equal(missing.status, 404);
  assert.equal(missing.error?.code, "not_found");
  assert.equal(activityRoute(events, "activity.event.get", {}).status, 400);

  const page = activityRoute(events, "activity.event.page", { limit: 2 });
  assert.equal(page.perPage, 2);
  assert.equal(page.total, 6);
  assert.equal((page.data as Record<string, unknown>).returned, 2);
});

test("local API routes cover derived views", () => {
  const events = stream();
  const filtered = activityRoute(events, "activity.event.filter", {
    filter: { actor: "alice" },
  });
  assert.equal((filtered.data as Record<string, unknown>).total, 2);

  const grouped = activityRoute(events, "activity.group", { field: "kind" });
  assert.equal((grouped.data as Record<string, unknown>).total, 6);

  const heat = activityRoute(events, "activity.heatmap");
  assert.equal((heat.data as Record<string, unknown>).days, 4);

  const digest = activityRoute(events, "activity.digest", {
    period: "demo",
    since: "2026-01-05",
    until: "2026-01-07",
  });
  assert.equal((digest.data as Record<string, unknown>).count, 5);
  assert.ok(
    String((digest.data as Record<string, unknown>).text).startsWith(
      "Activity digest",
    ),
  );

  const gaps = activityRoute([event(1), event(4)], "activity.gaps");
  assert.equal((gaps.data as Record<string, unknown>).count, 1);
  const bounded = activityRoute([event(3)], "activity.gaps", {
    start: 1,
    end: 5,
  });
  assert.equal((bounded.data as Record<string, unknown>).count, 2);

  const stats = activityRoute(events, "activity.stats");
  assert.equal((stats.data as Record<string, unknown>).count, 6);
  const subjects = activityRoute(events, "activity.subjects");
  assert.deepEqual((subjects.data as Record<string, unknown>).subjects, [
    "command",
    "engagement",
    "evidence",
    "finding",
  ]);

  const valid = activityRoute(events, "activity.validate");
  assert.equal((valid.data as Record<string, unknown>).ok, true);
  const snapshot = activityRoute(events, "activity.snapshot");
  assert.equal((snapshot.data as Record<string, unknown>).sequence, 6);
  const restored = activityRoute(events, "activity.restore", {
    snapshot: snapshot.data,
  });
  assert.equal((restored.data as Record<string, unknown>).count, 6);
  const badRestore = activityRoute(events, "activity.restore", { snapshot: 5 });
  assert.equal(badRestore.status, 400);
});

test("local API routes replay, merge, compact and retention", () => {
  const events = stream();
  const replayed = activityRoute(events, "activity.replay", {
    events: [
      { sequence: 2, kind: "created", actor: "alice", subject: "note:b" },
      { sequence: 1, kind: "created", actor: "alice", subject: "note:a" },
      { sequence: 2, kind: "created", actor: "alice", subject: "note:b" },
    ],
  });
  const replayData = replayed.data as Record<string, unknown>;
  assert.equal((replayData.events as unknown[]).length, 2);
  assert.equal(replayData.duplicates, 1);

  const badReplay = activityRoute(events, "activity.replay", {
    events: [{ sequence: 1 }],
  });
  assert.equal(badReplay.status, 400);

  const merged = activityRoute(events, "activity.merge", {
    events: [{ sequence: 2, kind: "auth", actor: "bob", subject: "user:bob" }],
  });
  const mergeData = merged.data as Record<string, unknown>;
  assert.equal((mergeData.events as unknown[]).length, 6);
  assert.equal(mergeData.duplicates, 1);
  assert.equal((mergeData.conflicts as unknown[]).length, 1);

  const compacted = activityRoute(events, "activity.compact", { keep_last: 2 });
  const compactData = compacted.data as Record<string, unknown>;
  assert.equal(compactData.removed, 4);
  assert.equal(compactData.total, 6);

  const policy = activityRoute(events, "activity.retention", {
    policy: { keep_last: 5, max_events: 20 },
  });
  assert.equal((policy.data as Record<string, unknown>).keep_last, 5);
  assert.equal((policy.data as Record<string, unknown>).max_events, 20);
});

test("local transport wraps replies in envelopes with monotonic ids", async () => {
  const events = stream();
  const transport = createLocalTransport(() => events);
  const first = await transport({ route: "activity.health", payload: {} });
  const second = await transport({ route: "activity.health", payload: {} });
  assert.equal(first.status, 200);
  assert.equal(first.body.meta.request_id, "req-000001");
  assert.equal(second.body.meta.request_id, "req-000002");
  assert.ok("data" in first.body);
  const missing = await transport({
    route: "activity.event.get",
    payload: { sequence: 99 },
  });
  assert.equal(missing.status, 404);
  assert.equal(
    (missing.body.error as Record<string, unknown>).code,
    "not_found",
  );
  assert.ok(isApiFailure(missing.body));
});

test("ActivityClient drives the transport with typed helpers", async () => {
  const events = stream();
  const client = new ActivityClient(createLocalTransport(() => events));
  const health = await client.health();
  assert.ok(isSuccess(health));
  assert.equal(responseData<Record<string, unknown>>(health)?.events, 6);
  assert.equal(responseError(health), null);
  assert.ok(!isFailure(health));
  assert.ok(envelopeOf(health) !== null);

  const page = await client.page({ limit: 2, after: 2 });
  const pageData = responseData<Record<string, unknown>>(page);
  assert.equal(pageData?.returned, 2);
  assert.deepEqual(
    (pageData?.items as ActivityEvent[]).map((item) => item.sequence),
    [3, 4],
  );

  const filtered = await client.filterEvents({ actor: "bob" });
  assert.equal(responseData<Record<string, unknown>>(filtered)?.total, 1);

  const grouped = await client.group("actor");
  assert.equal(responseData<Record<string, unknown>>(grouped)?.field, "actor");

  const heat = await client.heatmap();
  assert.equal(responseData<Record<string, unknown>>(heat)?.days, 4);

  const digest = await client.digest("week");
  assert.equal(responseData<Record<string, unknown>>(digest)?.period, "week");

  const gaps = await client.gaps();
  assert.equal(responseData<Record<string, unknown>>(gaps)?.count, 0);

  const replay = await client.replay([
    { sequence: 7, kind: "created", actor: "dave", subject: "note:x" },
  ]);
  assert.equal(
    (responseData<Record<string, unknown>>(replay)?.events as unknown[]).length,
    1,
  );

  const merged = await client.merge([
    { sequence: 8, kind: "auth", actor: "dave", subject: "user:dave" },
  ]);
  assert.equal(
    (responseData<Record<string, unknown>>(merged)?.events as unknown[]).length,
    7,
  );

  const compacted = await client.compact(2, 2, 2);
  assert.equal(responseData<Record<string, unknown>>(compacted)?.preserved, 4);

  const retention = await client.retention({ keepLast: 5 });
  assert.equal(responseData<Record<string, unknown>>(retention)?.keep_last, 5);

  const stats = await client.stats();
  assert.equal(responseData<Record<string, unknown>>(stats)?.count, 6);

  const subjects = await client.subjects();
  assert.equal(responseData<Record<string, unknown>>(subjects)?.count, 4);

  const validate = await client.validate();
  assert.equal(responseData<Record<string, unknown>>(validate)?.ok, true);

  const snapshot = await client.snapshot();
  const snapshotData = responseData<Record<string, unknown>>(snapshot)!;
  const restored = await client.restore(snapshotData);
  assert.equal(responseData<Record<string, unknown>>(restored)?.count, 6);

  const appended = await client.append({
    sequence: 9,
    kind: "created",
    actor: "erin",
    subject: "note:new",
  });
  assert.equal(responseData<ActivityEvent>(appended)?.sequence, 7);
});

test("stream validation finds ordering and duplicates", () => {
  assert.deepEqual(validateStream(stream()), { ok: true, issues: [] });
  const report = validateStream([event(2), event(2), event(1)]);
  assert.ok(!report.ok);
  const codes = report.issues.map((entry) => entry.code);
  assert.ok(codes.includes("duplicate_sequence"));
  assert.ok(codes.includes("non_monotonic"));
});

test("summary and wire helpers stay consistent", () => {
  const summaries = [
    summarizeSegment(stream().slice(0, 2)),
    summarizeSegment(stream().slice(2, 4)),
  ];
  assert.ok(summariesAreValid(summaries));
  assert.equal(summaryCoverage(summaries, 3)?.firstSequence, 3);
  assert.equal(summaryCoverage(summaries, 9), null);
  assert.deepEqual(summaryCounts(summaries), {
    created: 2,
    executed: 1,
    updated: 1,
  });
  assert.deepEqual(wireKinds(stream()), [
    "created",
    "executed",
    "flagged",
    "resolved",
    "updated",
  ]);
  const broken = [{ ...summaries[0], checksum: "deadbeef" }];
  assert.ok(!summariesAreValid(broken));
});
