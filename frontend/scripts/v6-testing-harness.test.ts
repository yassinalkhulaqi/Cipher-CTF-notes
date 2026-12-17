import assert from "node:assert/strict";
import test from "node:test";

import {
  CaseStatus,
  GoldenStatus,
  ReportFormat,
  canonicalJson,
  clampInt,
  diffLineKind,
  diffLines,
  findCase,
  isDiffEmpty,
  makeCaseResult,
  makeReport,
  makeSuiteResult,
  mergeReports,
  normalizeRelativePath,
  parseCaseStatus,
  renderDiff,
  reportFailures,
  reportToWire,
  sequenceId,
  stableChecksum,
  statusGlyph,
  statusLabel,
  summarizeReport,
  suiteCounts,
  suiteStatus,
  suiteTicks,
  textChecksum,
  validatePath,
  worstStatus,
  type CaseResult,
} from "../src/features/v6-testing-harness/types";

import {
  DISCARD,
  choice,
  choiceGen,
  constantGen,
  counterexampleSummary,
  describeGenerator,
  fork,
  formatPrng,
  generateValue,
  generatorDepth,
  generatorToWire,
  intRange,
  listGen,
  makePropertySpec,
  mappingGen,
  nextBelow,
  nextInt,
  nextU64,
  normalizeParams,
  parseGenerator,
  prng,
  runProperty,
  shrinkCandidates,
  shuffle,
  textGen,
  validateGenerator,
  validateGeneratorSet,
} from "../src/features/v6-testing-harness/property";

import {
  FIXTURE_DEFAULTS,
  FixtureFactory,
  buildFixtures,
  fixtureById,
  fixtureChecksum,
  fixtureDefaults,
  fixtureEnd,
  fixtureIds,
  fixtureKindNames,
  fixtureToWire,
  makeFixtureSpec,
  overridesFor,
  validateFixtureSpec,
  withField,
} from "../src/features/v6-testing-harness/fixtures";

import {
  approveGolden,
  checkGolden,
  checkGoldenText,
  emptyGoldenState,
  goldenChecksum,
  goldenEntries,
  goldenMode,
  goldenSummary,
  pendingGolden,
  rejectGolden,
  staleGolden,
  updateGolden,
} from "../src/features/v6-testing-harness/golden";

import {
  approveAllSnapshots,
  approveSnapshot,
  assertSnapshot,
  assertSnapshotText,
  emptySnapshotState,
  pendingSnapshots,
  rejectSnapshot,
  snapshotSummary,
  staleSnapshots,
} from "../src/features/v6-testing-harness/snapshots";

import {
  emptyReport,
  failureLines,
  passPercent,
  renderReport,
  renderReportJson,
  renderReportMarkdown,
  renderReportText,
  summaryBadge,
} from "../src/features/v6-testing-harness/report";

import {
  budgetCovered,
  budgetMeetsFloor,
  budgetOver,
  budgetRatio,
  budgetRemaining,
  budgetSummary,
  budgetTotal,
  coverageShares,
  coverageViolations,
  makeCoverageBudget,
  makeModuleLines,
  moduleRatio,
  moduleUncovered,
  rankedModules,
  validateCoverageBudget,
  withModule,
} from "../src/features/v6-testing-harness/coverage";

import {
  failingRecords,
  makeCaseSpec,
  makeSuiteSpec,
  runAll,
  runOk,
  runStatus,
  runSuite,
  runTicks,
  runsSummary,
  suiteDeclaredTicks,
  type RunnerContext,
} from "../src/features/v6-testing-harness/runner";

import {
  HARNESS_ROUTES,
  ROUTE_COVERAGE_BUDGET,
  ROUTE_FIXTURE_BUILD,
  ROUTE_FIXTURE_CREATE,
  ROUTE_GOLDEN_CHECK,
  ROUTE_GOLDEN_UPDATE,
  ROUTE_HEALTH,
  ROUTE_HISTORY,
  ROUTE_PROPERTY_RUN,
  ROUTE_REPORT_RENDER,
  ROUTE_REPORT_SUMMARY,
  ROUTE_SNAPSHOT_APPROVE,
  ROUTE_SNAPSHOT_ASSERT,
  ROUTE_SUITE_RUN,
  combinedReport,
  createDemoHarnessEngine,
  createHarnessEngine,
  describeEngine,
  describeReply,
  dispatchAll,
  dispatchRoute,
  engineChecksum,
  engineSuites,
  replyData,
  replyError,
  replyEtag,
  replyOk,
  replyRequestId,
  requestIdFor,
  routeManifest,
  runAllSuites,
  type HarnessEngineState,
  type HarnessReply,
} from "../src/features/v6-testing-harness/api";

import {
  filterCases,
  filterLabel,
  nextSelection,
} from "../src/features/v6-testing-harness/state";

function ok(reply: HarnessReply): unknown {
  assert.equal(replyOk(reply), true, describeReply(reply));
  return replyData(reply);
}

function engine(): HarnessEngineState {
  return createDemoHarnessEngine();
}

test("case statuses parse, rank and describe", () => {
  assert.equal(parseCaseStatus(" FAILED "), CaseStatus.FAILED);
  assert.throws(() => parseCaseStatus("pending"), /Unknown case status/);
  assert.equal(
    worstStatus([CaseStatus.PASSED, CaseStatus.ERROR]),
    CaseStatus.ERROR,
  );
  assert.equal(
    worstStatus([CaseStatus.PASSED, CaseStatus.SKIPPED]),
    CaseStatus.SKIPPED,
  );
  assert.equal(worstStatus([]), CaseStatus.PASSED);
  assert.equal(statusLabel(CaseStatus.FAILED), "Failed");
  assert.equal(statusGlyph(CaseStatus.SKIPPED), "–");
});

test("canonical JSON and checksums are deterministic", () => {
  assert.equal(canonicalJson({ b: 2, a: [1, 2] }), '{"a":[1,2],"b":2}');
  assert.equal(canonicalJson(Number.NaN), "null");
  assert.equal(stableChecksum({ b: 2, a: 1 }), stableChecksum({ a: 1, b: 2 }));
  assert.equal(textChecksum("abc"), textChecksum("abc"));
  assert.notEqual(textChecksum("abc"), textChecksum("abd"));
});

test("relative paths normalize and reject escapes", () => {
  assert.equal(
    normalizeRelativePath("./reports//summary.txt"),
    "reports/summary.txt",
  );
  assert.equal(
    normalizeRelativePath("reports\\summary.txt"),
    "reports/summary.txt",
  );
  assert.throws(() => normalizeRelativePath("/etc/passwd"), /must be relative/);
  assert.throws(() => normalizeRelativePath("../escape"), /cannot contain/);
  assert.throws(() => normalizeRelativePath(""), /cannot be blank/);
  assert.deepEqual(validatePath("a/b.txt"), []);
  assert.equal(validatePath("../x")[0].code, "invalid_path");
});

test("sequence ids and clamps are stable", () => {
  assert.equal(sequenceId("entity", 7), "entity-0007");
  assert.equal(sequenceId("req", 0, 6), "req-000000");
  assert.throws(() => sequenceId("", 1), /prefix cannot be blank/);
  assert.equal(clampInt(5, 0, 3), 3);
  assert.equal(clampInt(-1, 0, 3), 0);
  assert.equal(clampInt(Number.NaN, 2, 4), 2);
});

test("diff lines report additions and removals stably", () => {
  const diff = diffLines("a.txt", "one\ntwo\nthree", "one\nTWO\nthree\nfour");
  assert.equal(diff.added, 2);
  assert.equal(diff.removed, 1);
  assert.equal(isDiffEmpty(diff), false);
  const rendered = renderDiff(diff);
  assert.ok(rendered.startsWith("@@ a.txt @@"));
  assert.ok(rendered.includes("-two"));
  assert.ok(rendered.includes("+TWO"));
  assert.ok(rendered.includes("+four"));
  assert.equal(diffLineKind("-"), "removed");
  assert.equal(diffLineKind("+"), "added");
  assert.equal(diffLineKind("@"), "header");
  assert.equal(diffLineKind(" "), "context");
  assert.equal(isDiffEmpty(diffLines("a", "x", "x")), true);
});

test("diff lines are bounded for huge inputs", () => {
  const left = Array.from({ length: 400 }, (_, index) => `line ${index}`).join(
    "\n",
  );
  const right = Array.from(
    { length: 400 },
    (_, index) => `other ${index}`,
  ).join("\n");
  const diff = diffLines("big.txt", left, right);
  assert.ok(diff.lines.some((line) => line.text === "… (truncated)"));
});

test("reports summarize cases and expose failures", () => {
  const passed = makeCaseResult({
    id: "unit.a",
    suite: "unit",
    name: "a",
    status: CaseStatus.PASSED,
    ticks: 2,
  });
  const failed = makeCaseResult({
    id: "unit.b",
    suite: "unit",
    name: "b",
    status: CaseStatus.FAILED,
    ticks: 3,
    failure: { message: "boom", expected: "4", actual: "5", path: "" },
  });
  const skipped = makeCaseResult({
    id: "unit.c",
    suite: "unit",
    name: "c",
    status: CaseStatus.SKIPPED,
  });
  const suite = makeSuiteResult("unit", "Unit", [passed, failed, skipped]);
  assert.equal(suiteTicks(suite), 5);
  assert.deepEqual(suiteCounts(suite), {
    passed: 1,
    failed: 1,
    skipped: 1,
    errors: 0,
  });
  assert.equal(suiteStatus(suite), CaseStatus.FAILED);
  const report = makeReport(2, [suite], 9);
  const summary = summarizeReport(report);
  assert.equal(summary.cases, 3);
  assert.equal(summary.passed, 1);
  assert.equal(summary.failed, 1);
  assert.equal(summary.skipped, 1);
  assert.equal(summary.ticks, 5);
  assert.equal(summary.ok, false);
  assert.equal(summary.passRatio, 0.3333);
  assert.deepEqual(
    reportFailures(report).map((entry) => entry.id),
    ["unit.b"],
  );
  assert.equal(findCase(report, "unit.a"), passed);
  assert.equal(findCase(report, "missing"), null);
});

test("report constructors reject invalid shapes", () => {
  assert.throws(
    () =>
      makeCaseResult({
        id: "unit.a",
        suite: "unit",
        name: "a",
        status: "passed",
        failure: { message: "x", expected: "", actual: "", path: "" },
      }),
    /cannot carry a failure/,
  );
  assert.throws(
    () =>
      makeCaseResult({
        id: "unit.a",
        suite: "unit",
        name: "a",
        status: "passed",
        ticks: -1,
      }),
    /non-negative/,
  );
  assert.throws(() => makeSuiteResult("", "Unit"), /cannot be blank/);
  assert.throws(
    () =>
      makeSuiteResult("unit", "Unit", [
        makeCaseResult({
          id: "other.a",
          suite: "other",
          name: "a",
          status: "passed",
        }),
      ]),
    /does not belong/,
  );
  assert.throws(() => makeReport(0), /positive integer/);
  assert.throws(
    () => makeReport(1, [makeSuiteResult("a", "A"), makeSuiteResult("a", "A")]),
    /must be unique/,
  );
});

test("reports merge suites while keeping later sequences", () => {
  const first = makeReport(
    1,
    [
      makeSuiteResult("a", "A", [
        makeCaseResult({ id: "a.x", suite: "a", name: "x", status: "passed" }),
      ]),
    ],
    1,
  );
  const second = makeReport(
    3,
    [
      makeSuiteResult("a", "A", [
        makeCaseResult({ id: "a.y", suite: "a", name: "y", status: "passed" }),
      ]),
      makeSuiteResult("b", "B"),
    ],
    2,
  );
  const merged = mergeReports([first, second]);
  assert.equal(merged.sequence, 3);
  assert.equal(merged.seed, 2);
  assert.deepEqual(
    merged.suites.map((suite) => suite.id),
    ["a", "b"],
  );
  assert.equal(merged.suites[0].cases[0].id, "a.x");
  assert.deepEqual(mergeReports([]), makeReport(1));
});

test("report renderers cover text, JSON and markdown", () => {
  const suite = makeSuiteResult("unit", "Unit tests", [
    makeCaseResult({
      id: "unit.passes",
      suite: "unit",
      name: "passes",
      status: "passed",
      ticks: 2,
    }),
    makeCaseResult({
      id: "unit.fails",
      suite: "unit",
      name: "fails",
      status: "failed",
      ticks: 3,
      failure: { message: "boom", expected: "4", actual: "5", path: "" },
    }),
  ]);
  const report = makeReport(4, [suite], 9);
  const text = renderReportText(report);
  assert.ok(text.startsWith("RedScribe harness report #4 (seed 9)"));
  assert.ok(text.includes("cases=2 passed=1 failed=1"));
  assert.ok(text.includes("[FAIL] fails (3 ticks)"));
  assert.ok(text.includes("expected: 4"));
  assert.ok(text.endsWith("RESULT: FAIL"));
  const parsed = JSON.parse(renderReportJson(report)) as unknown;
  assert.deepEqual(parsed, reportToWire(report));
  const markdown = renderReportMarkdown(report);
  assert.ok(markdown.startsWith("# Harness report #4"));
  assert.ok(markdown.includes("| unit | fails | failed | 3 |"));
  assert.ok(markdown.includes("## Failures"));
  assert.ok(markdown.includes("- expected: `4`"));
  assert.equal(
    renderReport(report, ReportFormat.JSON),
    renderReportJson(report),
  );
  assert.equal(renderReport(report, "markdown"), markdown);
  assert.throws(() => renderReport(report, "yaml"), /Unknown report format/);
  assert.deepEqual(failureLines(report), ["unit.fails: boom"]);
  assert.equal(passPercent(summarizeReport(report)), 50);
  assert.equal(summaryBadge(summarizeReport(report)), "1 failing of 2");
  assert.equal(summarizeReport(emptyReport()).ok, true);
});

test("PRNG state replays deterministically", () => {
  let left = prng(7);
  let right = prng(7);
  for (let index = 0; index < 10; index += 1) {
    const a = nextU64(left);
    const b = nextU64(right);
    assert.equal(a.value, b.value);
    left = a.state;
    right = b.state;
  }
  assert.equal(left.counter, 10);
  assert.notEqual(nextU64(prng(1)).value, nextU64(prng(2)).value);
  assert.throws(() => prng(-1n), /unsigned 64-bit/);
  assert.equal(formatPrng(prng(255)), "ff:0");
});

test("PRNG draws stay in bounds", () => {
  let state = prng(11);
  const seen = new Set<number>();
  for (let index = 0; index < 60; index += 1) {
    const drawn = nextBelow(state, 4);
    state = drawn.state;
    assert.ok(drawn.value >= 0 && drawn.value < 4);
    seen.add(drawn.value);
  }
  assert.deepEqual([...seen].sort(), [0, 1, 2, 3]);
  const ranged = nextInt(state, 3, 5);
  assert.ok(ranged.value >= 3 && ranged.value <= 5);
  assert.throws(() => nextBelow(state, 0), /Bound must be a positive integer/);
  assert.throws(() => nextInt(state, 5, 4), /Minimum cannot exceed maximum/);
  assert.throws(() => choice(state, []), /empty sequence/);
});

test("PRNG choice, shuffle and fork are stable", () => {
  const options = ["a", "b", "c", "d"] as const;
  const chosen = choice(prng(9), options);
  assert.ok(options.includes(chosen.value));
  const first = shuffle(prng(9), options);
  const second = shuffle(prng(9), options);
  assert.deepEqual(first.value, second.value);
  assert.deepEqual([...first.value].sort(), [...options].sort());
  assert.deepEqual(shuffle(prng(1), []).value, []);
  const base = prng(42);
  assert.notEqual(fork(base, 0).seed, fork(base, 1).seed);
  assert.equal(fork(base, 0).counter, 0);
  assert.throws(() => fork(base, -1), /non-negative/);
});

test("int and text generators draw and shrink", () => {
  const spec = intRange(2, 20);
  const drawn = generateValue(spec, prng(1));
  assert.equal(typeof drawn.value, "number");
  assert.ok(drawn.state.counter > 0);
  const candidates = shrinkCandidates(spec, drawn.value);
  assert.ok(candidates.length > 0);
  assert.equal(candidates[0], 2);
  assert.deepEqual(shrinkCandidates(spec, 1), []);
  assert.equal(describeGenerator(spec), "int[2..20]");
  assert.deepEqual(generatorToWire(spec), {
    kind: "int_range",
    minimum: 2,
    maximum: 20,
  });

  const text = textGen({ alphabet: "ab", minLength: 2, maxLength: 4 });
  const generated = generateValue(text, prng(3));
  const value = String(generated.value);
  assert.ok(value.length >= 2 && value.length <= 4);
  assert.ok(
    [...value].every((character) => character === "a" || character === "b"),
  );
  assert.ok(shrinkCandidates(text, "bbbb").some((entry) => entry === "bb"));
  assert.equal(describeGenerator(text), "text[2..4] of 2 chars");
});

test("list, mapping, choice and constant generators compose", () => {
  const list = listGen(intRange(0, 4), 1, 3);
  const generated = generateValue(list, prng(5));
  const items = generated.value as number[];
  assert.ok(items.length >= 1 && items.length <= 3);
  assert.ok(items.every((entry) => entry >= 0 && entry <= 4));
  assert.ok(
    shrinkCandidates(list, [3, 4, 2]).some(
      (entry) => (entry as number[]).length < 3,
    ),
  );
  assert.equal(generatorDepth(list), 2);

  const mapping = mappingGen({
    alpha: intRange(0, 9),
    beta: choiceGen(["x", "y"]),
  });
  const record = generateValue(mapping, prng(6)).value as Record<
    string,
    unknown
  >;
  assert.deepEqual(Object.keys(record).sort(), ["alpha", "beta"]);
  assert.equal(describeGenerator(mapping), "mapping{alpha,beta}");
  assert.ok(shrinkCandidates(mapping, { alpha: 8, beta: "y" }).length > 0);

  const picked = generateValue(choiceGen(["one", "two"]), prng(2)).value;
  assert.ok(picked === "one" || picked === "two");
  assert.deepEqual(
    shrinkCandidates(choiceGen(["one", "two", "three"]), "three"),
    ["one", "two"],
  );

  const constant = constantGen("fixed");
  const state = prng(4);
  const drawn = generateValue(constant, state);
  assert.equal(drawn.value, "fixed");
  assert.deepEqual(drawn.state, state);
  assert.deepEqual(shrinkCandidates(constant, "fixed"), []);
  assert.equal(generatorDepth(constant), 1);
});

test("generators parse from declarative mappings", () => {
  const specs = [
    intRange(1, 4),
    textGen({ alphabet: "abc", minLength: 1, maxLength: 3 }),
    choiceGen(["a", "b"]),
    constantGen("v"),
    listGen(intRange(0, 2), 1, 2),
    mappingGen({ alpha: intRange(0, 2), beta: choiceGen(["x"]) }),
  ];
  for (const spec of specs) {
    assert.deepEqual(
      parseGenerator(JSON.parse(JSON.stringify(generatorToWire(spec)))),
      spec,
    );
  }
  assert.throws(() => parseGenerator({}), /Unknown generator kind/);
  assert.throws(() => parseGenerator({ kind: "list" }), /must be a mapping/);
  assert.throws(
    () => parseGenerator({ kind: "mapping", fields: {} }),
    /requires fields/,
  );
});

test("generator validation reports structured issues", () => {
  const valid = [
    { kind: "int_range", minimum: 1, maximum: 3 },
    { kind: "text", alphabet: "abc", min_length: 1, max_length: 2 },
    { kind: "choice", options: ["a", "b"] },
    { kind: "constant", value: "x" },
    { kind: "list", element: { kind: "int_range" } },
    { kind: "mapping", fields: { a: { kind: "int_range" } } },
  ];
  for (const raw of valid) {
    assert.deepEqual(validateGenerator(raw), []);
  }
  assert.equal(validateGenerator({})[0].code, "missing_field");
  assert.equal(validateGenerator({ kind: "nope" })[0].code, "invalid_kind");
  assert.equal(validateGenerator("x")[0].code, "invalid_type");
  assert.equal(
    validateGenerator({ kind: "int_range", minimum: 5, maximum: 1 })[0].code,
    "invalid_range",
  );
  assert.equal(
    validateGenerator({ kind: "text", alphabet: "aa" })[0].code,
    "invalid_value",
  );
  assert.equal(
    validateGenerator({ kind: "choice", options: ["a", "a"] })[0].code,
    "duplicate_entry",
  );
  assert.equal(
    validateGenerator({ kind: "choice", options: [] })[0].code,
    "invalid_value",
  );
  assert.equal(
    validateGenerator({
      kind: "list",
      element: { kind: "int_range" },
      min_size: 3,
      max_size: 1,
    })[0].code,
    "invalid_range",
  );
  assert.equal(
    validateGenerator({
      kind: "mapping",
      fields: { Bad: { kind: "int_range" } },
    })[0].code,
    "invalid_name",
  );
  let nested: unknown = { kind: "int_range" };
  for (let index = 0; index < 8; index += 1) {
    nested = { kind: "list", element: nested };
  }
  assert.equal(validateGenerator(nested)[0].code, "too_deep");
  assert.deepEqual(validateGeneratorSet({ left: { kind: "int_range" } }), []);
  assert.equal(validateGeneratorSet({})[0].code, "invalid_type");
});

test("property specs validate their configuration", () => {
  const spec = makePropertySpec({
    name: "math.commutes",
    target: "math.add",
    generators: { left: intRange(0, 5), right: intRange(0, 5) },
    maxExamples: 10,
    tags: ["fast", "fast"],
  });
  assert.deepEqual(spec.tags, ["fast"]);
  assert.equal(spec.maxExamples, 10);
  assert.equal(spec.shrinkLimit, 100);
  assert.throws(
    () =>
      makePropertySpec({
        name: "Bad",
        target: "t",
        generators: { a: intRange() },
      }),
    /Invalid property name/,
  );
  assert.throws(
    () => makePropertySpec({ name: "p", target: "t", generators: {} }),
    /at least one generator/,
  );
  assert.throws(
    () =>
      makePropertySpec({
        name: "p",
        target: "t",
        generators: { a: intRange() },
        maxExamples: 0,
      }),
    /examples must be between/,
  );
  assert.throws(
    () =>
      makePropertySpec({
        name: "p",
        target: "t",
        generators: { a: intRange() },
        shrinkLimit: 1000,
      }),
    /Shrink limit/,
  );
});

test("property runner passes, fails and shrinks", () => {
  const always = makePropertySpec({
    name: "always",
    target: "t",
    generators: { value: intRange(0, 3) },
    maxExamples: 7,
  });
  const passing = runProperty(always, () => true);
  assert.equal(passing.status, CaseStatus.PASSED);
  assert.equal(passing.stats.examples, 7);
  assert.equal(passing.stats.passed, 7);
  assert.equal(passing.stats.ticks, 7);
  assert.equal(passing.trace.length, 7);
  assert.equal(passing.counterexample, null);

  const capped = runProperty(
    makePropertySpec({
      name: "capped",
      target: "t",
      generators: { value: intRange(0, 1) },
      maxExamples: 30,
    }),
    () => true,
  );
  assert.equal(capped.trace.length, 10);

  const failing = runProperty(
    makePropertySpec({
      name: "small",
      target: "t",
      generators: { value: intRange(15, 20) },
      maxExamples: 5,
    }),
    (params) => Number(params.value) < 10,
  );
  assert.equal(failing.status, CaseStatus.FAILED);
  assert.equal(failing.stats.failed, 1);
  assert.deepEqual(failing.counterexample?.params, { value: 15 });
  assert.ok((failing.counterexample?.shrinkSteps.length ?? 0) > 0);
  assert.equal(failing.stats.shrinkAttempts > 0, true);
  assert.ok(counterexampleSummary(failing.counterexample!).includes("value"));

  const returnedFalse = runProperty(
    makePropertySpec({
      name: "never",
      target: "t",
      generators: { value: intRange(0, 1) },
      maxExamples: 2,
    }),
    () => false,
  );
  assert.equal(
    returnedFalse.counterexample?.message,
    "predicate returned false",
  );

  const thrown = runProperty(
    makePropertySpec({
      name: "boom",
      target: "t",
      generators: { value: intRange(0, 1) },
      maxExamples: 2,
    }),
    () => {
      throw new Error("bad");
    },
  );
  assert.equal(thrown.counterexample?.message, "Error: bad");

  const discarded = runProperty(
    makePropertySpec({
      name: "discard",
      target: "t",
      generators: { value: intRange(0, 1) },
      maxExamples: 3,
    }),
    () => DISCARD,
  );
  assert.equal(discarded.status, CaseStatus.PASSED);
  assert.equal(discarded.stats.examples, 0);
  assert.equal(discarded.stats.discarded, 6);

  const noShrink = runProperty(
    makePropertySpec({
      name: "small",
      target: "t",
      generators: { value: intRange(15, 20) },
      maxExamples: 3,
      shrinkLimit: 0,
    }),
    (params) => Number(params.value) < 10,
  );
  assert.equal(noShrink.counterexample?.shrinkSteps.length, 0);
});

test("property helpers normalize params and expose the discard sentinel", () => {
  assert.deepEqual(normalizeParams({ b: undefined, a: 1 }), { a: 1 });
  assert.equal(typeof DISCARD, "symbol");
  assert.equal(intRange().kind, "int_range");
});

test("fixture defaults are isolated copies", () => {
  const first = fixtureDefaults("entity");
  (first.tags as string[]).push("mutated");
  const second = fixtureDefaults("entity");
  assert.deepEqual(second.tags, ["fixture"]);
  assert.deepEqual(FIXTURE_DEFAULTS.entity.tags, ["fixture"]);
  assert.deepEqual(fixtureKindNames(), [
    "entity",
    "event",
    "document",
    "command",
    "finding",
  ]);
});

test("fixture specs merge template, shared and pinned overrides", () => {
  const spec = makeFixtureSpec({
    name: "notes",
    count: 3,
    start: 2,
    template: { title: "template", tags: ["t"] },
    overrides: { title: "shared" },
    pinned: [{ index: 3, overrides: { title: "pinned" } }],
  });
  assert.equal(fixtureEnd(spec), 4);
  assert.deepEqual(fixtureIds(spec), [
    "entity-0002",
    "entity-0003",
    "entity-0004",
  ]);
  assert.deepEqual(overridesFor(spec, 2), { title: "shared", tags: ["t"] });
  assert.deepEqual(overridesFor(spec, 3), { title: "pinned", tags: ["t"] });
});

test("fixture specs reject invalid ranges and pins", () => {
  assert.throws(
    () => makeFixtureSpec({ name: "Bad Name" }),
    /Invalid fixture name/,
  );
  assert.throws(
    () => makeFixtureSpec({ name: "notes", count: 0 }),
    /count must be between/,
  );
  assert.throws(
    () => makeFixtureSpec({ name: "notes", start: 0 }),
    /start must be a positive/,
  );
  assert.throws(
    () =>
      makeFixtureSpec({ name: "notes", pinned: [{ index: 9, overrides: {} }] }),
    /out of range/,
  );
  assert.throws(
    () =>
      makeFixtureSpec({
        name: "notes",
        count: 2,
        pinned: [
          { index: 1, overrides: {} },
          { index: 1, overrides: {} },
        ],
      }),
    /Duplicate pinned/,
  );
});

test("fixture sets build deterministic records", () => {
  const spec = makeFixtureSpec({
    name: "notes",
    count: 2,
    template: { title: "T" },
    overrides: { revision: 2 },
  });
  const set = buildFixtures(spec);
  assert.deepEqual(
    set.records.map((record) => record.id),
    ["entity-0001", "entity-0002"],
  );
  assert.equal(set.records[0].fields.title, "T");
  assert.equal(set.records[0].fields.revision, 2);
  assert.deepEqual(set.records[0].fields.tags, ["fixture"]);
  assert.equal(fixtureById(set, "entity-0002"), set.records[1]);
  assert.equal(fixtureById(set, "missing"), null);
  const changed = withField(set.records[0], "title", "Renamed");
  assert.equal(changed.fields.title, "Renamed");
  assert.equal(set.records[0].fields.title, "T");
  assert.equal(fixtureChecksum(set), fixtureChecksum(buildFixtures(spec)));
  const wire = fixtureToWire(set);
  assert.equal(wire.checksum, fixtureChecksum(set));
  assert.equal((wire.records as unknown[]).length, 2);
});

test("fixture factory tracks sequence counters", () => {
  const factory = new FixtureFactory();
  factory.register(makeFixtureSpec({ name: "b" }));
  factory.register(makeFixtureSpec({ name: "a" }));
  assert.deepEqual(
    factory.specsInOrder().map((spec) => spec.name),
    ["a", "b"],
  );
  assert.equal(factory.requireSpec("a").count, 1);
  assert.throws(() => factory.requireSpec("missing"), /Unknown fixture spec/);
  const first = factory.buildOne("entity");
  const second = factory.buildOne("entity");
  const event = factory.buildOne("event", { severity: "warning" });
  assert.equal(first.id, "entity-0001");
  assert.equal(second.id, "entity-0002");
  assert.equal(event.id, "event-0001");
  assert.equal(event.fields.severity, "warning");
  assert.equal(factory.build("a").records.length, 1);
  assert.equal(factory.unregister("a"), true);
  assert.equal(factory.unregister("a"), false);
  factory.reset();
  assert.equal(factory.buildOne("entity").id, "entity-0001");
});

test("fixture validation catches malformed specs", () => {
  assert.deepEqual(validateFixtureSpec({ name: "notes" }), []);
  assert.equal(validateFixtureSpec("x")[0].code, "invalid_type");
  assert.equal(validateFixtureSpec({})[0].code, "missing_field");
  assert.equal(
    validateFixtureSpec({ name: "notes", extra: 1 })[0].code,
    "unknown_field",
  );
  assert.equal(
    validateFixtureSpec({ name: "notes", kind: "vault" })[0].code,
    "invalid_kind",
  );
  assert.equal(
    validateFixtureSpec({ name: "notes", count: 0 })[0].code,
    "invalid_range",
  );
  assert.equal(
    validateFixtureSpec({ name: "notes", template: [] })[0].code,
    "invalid_type",
  );
});

test("golden state compares, updates and tracks pending entries", () => {
  const empty = emptyGoldenState();
  assert.equal(goldenMode("COMPARE"), "compare");
  assert.throws(() => goldenMode("write"), /Unknown golden mode/);

  const missing = checkGolden(empty, "reports/a.json", { b: 2, a: 1 });
  assert.equal(missing.result.status, GoldenStatus.MISSING);
  assert.equal(missing.result.expected, null);
  assert.equal(missing.result.diff?.added, 1);
  assert.equal(missing.state.received["reports/a.json"], '{"a":1,"b":2}');

  const approved = approveGolden(missing.state, "reports/a.json");
  assert.equal(approved.approved["reports/a.json"], '{"a":1,"b":2}');
  const matched = checkGolden(approved, "reports/a.json", { a: 1, b: 2 });
  assert.equal(matched.result.status, GoldenStatus.MATCH);

  const mismatch = checkGolden(approved, "reports/a.json", { a: 1 });
  assert.equal(mismatch.result.status, GoldenStatus.MISMATCH);
  assert.equal(mismatch.result.diff?.removed, 1);
  assert.deepEqual(pendingGolden(mismatch.state), ["reports/a.json"]);

  const updateMode = checkGolden(
    { ...emptyGoldenState("update"), approved: approved.approved },
    "reports/a.json",
    { a: 2 },
  );
  assert.equal(updateMode.result.status, GoldenStatus.UPDATED);
  assert.equal(updateMode.state.approved["reports/a.json"], '{"a":2}');

  const forced = updateGolden(empty, "b.txt", 1);
  assert.equal(forced.result.status, GoldenStatus.UPDATED);
  assert.equal(
    updateGolden(forced.state, "b.txt", 1).result.status,
    GoldenStatus.MATCH,
  );

  const rejected = rejectGolden(mismatch.state, "reports/a.json");
  assert.equal(rejected.received["reports/a.json"], undefined);
  assert.deepEqual(staleGolden(rejected), ["reports/a.json"]);

  const text = checkGoldenText(empty, "c.txt", "raw");
  assert.equal(text.result.received, "raw");
  assert.equal(goldenEntries(approved).length, 1);
  assert.equal(goldenChecksum(approved), goldenChecksum({ ...approved }));
  assert.ok(
    goldenSummary(missing.result).startsWith("reports/a.json: missing"),
  );
});

test("snapshot state records received content until approved", () => {
  let state = emptySnapshotState();
  const first = assertSnapshot(state, "snap/a.json", { x: 1 });
  state = first.state;
  assert.equal(first.approval.status, "missing");
  assert.deepEqual(pendingSnapshots(state), ["snap/a.json"]);

  state = approveSnapshot(state, "snap/a.json");
  const second = assertSnapshot(state, "snap/a.json", { x: 1 });
  state = second.state;
  assert.equal(second.approval.status, "approved");

  const changed = assertSnapshot(state, "snap/a.json", { x: 2 });
  state = changed.state;
  assert.equal(changed.approval.status, "received");
  assert.equal(changed.approval.diff?.added, 1);
  assert.equal(changed.approval.diff?.removed, 1);

  state = approveAllSnapshots(state);
  assert.deepEqual(pendingSnapshots(state), []);
  assert.equal(
    assertSnapshot(state, "snap/a.json", { x: 2 }).approval.status,
    "approved",
  );

  state = rejectSnapshot(state, "snap/a.json");
  assert.equal(state.received["snap/a.json"], undefined);
  assert.deepEqual(staleSnapshots(state), ["snap/a.json"]);

  const raw = assertSnapshotText(emptySnapshotState(), "snap/b.txt", "hello");
  assert.equal(raw.approval.received, "hello");
  assert.ok(snapshotSummary(raw.approval).startsWith("snap/b.txt: missing"));
});

test("coverage budgets compute shares and violations", () => {
  const module = makeModuleLines("core.engine", 10, 7);
  assert.equal(moduleUncovered(module), 3);
  assert.equal(moduleRatio(module), 0.7);
  assert.equal(moduleRatio(makeModuleLines("empty", 0, 0)), 1);
  assert.throws(() => makeModuleLines("Bad Name", 1, 0), /Invalid module name/);
  assert.throws(() => makeModuleLines("a", 1, 2), /between 0 and total/);

  const budget = makeCoverageBudget({
    totalBudget: 12,
    minimumRatio: 0.6,
    modules: [
      makeModuleLines("alpha", 10, 8),
      makeModuleLines("beta", 10, 2),
      makeModuleLines("gamma", 5, 5),
    ],
  });
  assert.equal(budgetTotal(budget), 25);
  assert.equal(budgetCovered(budget), 15);
  assert.equal(budgetRatio(budget), 0.6);
  assert.equal(budgetRemaining(budget), 0);
  assert.equal(budgetOver(budget), true);
  assert.equal(budgetMeetsFloor(budget), true);
  assert.deepEqual(
    coverageShares(budget).map((entry) => entry.module),
    ["alpha", "gamma", "beta"],
  );
  assert.equal(coverageShares(budget)[0].share, 0.5333);
  const violations = coverageViolations(budget);
  assert.ok(violations.some((entry) => entry.includes("exceed budget")));
  assert.ok(violations.some((entry) => entry.includes("module beta")));
  assert.equal(rankedModules(budget)[0].module, "beta");
  assert.equal(
    withModule(budget, makeModuleLines("beta", 10, 10)).modules.length,
    3,
  );
  assert.ok(budgetSummary(budget).includes("15/25"));
  assert.throws(
    () => makeCoverageBudget({ totalBudget: -1 }),
    /non-negative integer/,
  );
  assert.throws(
    () =>
      makeCoverageBudget({
        totalBudget: 1,
        modules: [makeModuleLines("a", 1, 1), makeModuleLines("a", 1, 1)],
      }),
    /must be unique/,
  );
});

test("coverage validation mirrors the backend rules", () => {
  assert.deepEqual(
    validateCoverageBudget({
      total_budget: 10,
      minimum_ratio: 0.8,
      modules: [{ module: "alpha", total: 10, covered: 8 }],
    }),
    [],
  );
  assert.equal(validateCoverageBudget("x")[0].code, "invalid_type");
  assert.equal(
    validateCoverageBudget({ total_budget: -1 })[0].code,
    "invalid_range",
  );
  assert.equal(
    validateCoverageBudget({ minimum_ratio: 2 })[0].code,
    "invalid_range",
  );
  assert.equal(
    validateCoverageBudget({ modules: "x" })[0].code,
    "invalid_type",
  );
  const issues = validateCoverageBudget({
    modules: [
      { module: "Bad Name", total: 1, covered: 2 },
      { module: "Bad Name", total: 1, covered: 0 },
    ],
  });
  const codes = issues.map((issue) => issue.code);
  assert.ok(codes.includes("invalid_name"));
  assert.ok(codes.includes("invalid_range"));
  assert.ok(codes.includes("duplicate_entry"));
});

test("case and suite specs validate their relationships", () => {
  const assertion = makeCaseSpec({ name: "adds", target: "math.add" });
  assert.equal(assertion.mode, "assertion");
  assert.equal(assertion.ticks, 1);
  assert.throws(
    () => makeCaseSpec({ name: "Bad", target: "t" }),
    /Invalid case name/,
  );
  assert.throws(
    () => makeCaseSpec({ name: "a", target: "t", mode: "fixture" }),
    /require a fixture name/,
  );
  assert.throws(
    () => makeCaseSpec({ name: "a", target: "t", mode: "property" }),
    /require a property name/,
  );
  assert.throws(
    () => makeCaseSpec({ name: "a", target: "t", fixture: "notes" }),
    /cannot name fixtures/,
  );
  assert.throws(
    () => makeCaseSpec({ name: "a", target: "t", ticks: 0 }),
    /positive integer/,
  );

  const suite = makeSuiteSpec({
    id: "unit.core",
    name: "Core",
    cases: [assertion],
  });
  assert.equal(suite.seed, 20260101);
  assert.equal(suiteDeclaredTicks(suite), 1);
  assert.throws(
    () =>
      makeSuiteSpec({
        id: "unit.core",
        name: "Core",
        cases: [assertion, assertion],
      }),
    /must be unique/,
  );
  assert.throws(
    () => makeSuiteSpec({ id: "a", name: " ", cases: [assertion] }),
    /cannot be blank/,
  );
  assert.throws(
    () => makeSuiteSpec({ id: "a", name: "A", cases: [] }),
    /at least one case/,
  );
});

function runnerContext(): RunnerContext {
  const fixtures = new FixtureFactory();
  fixtures.register(makeFixtureSpec({ name: "notes", count: 2 }));
  return {
    fixtures,
    targets: {
      "math.ok": () => true,
      "math.false": () => false,
      "math.boom": () => {
        throw new Error("boom");
      },
      "math.assert": () => {
        const error = new Error("specific");
        error.name = "AssertionError";
        throw error;
      },
      "math.value": () => ({ x: 1 }),
      "fixture.accept": (input) =>
        (input as { kind: string }).kind === "entity",
    },
    properties: {
      always: makePropertySpec({
        name: "always",
        target: "prop.always",
        generators: { value: intRange(0, 2) },
        maxExamples: 3,
      }),
    },
    propertyTargets: {
      "prop.always": () => true,
    },
  };
}

test("runner executes cases in declaration order", () => {
  const suite = makeSuiteSpec({
    id: "unit.core",
    name: "Core",
    cases: [
      makeCaseSpec({ name: "passes", target: "math.ok", ticks: 2 }),
      makeCaseSpec({ name: "fails", target: "math.false" }),
      makeCaseSpec({ name: "errors", target: "math.boom" }),
      makeCaseSpec({ name: "asserts", target: "math.assert" }),
      makeCaseSpec({
        name: "expected",
        target: "math.value",
        expected: '{"x":2}',
      }),
      makeCaseSpec({
        name: "fixtures",
        target: "fixture.accept",
        mode: "fixture",
        fixture: "notes",
      }),
      makeCaseSpec({
        name: "property",
        target: "prop.always",
        mode: "property",
        property: "always",
      }),
      makeCaseSpec({ name: "skipped", target: "math.ok", skip: true }),
    ],
  });
  const run = runSuite(suite, runnerContext());
  assert.deepEqual(
    run.records.map((record) => record.status),
    [
      CaseStatus.PASSED,
      CaseStatus.FAILED,
      CaseStatus.ERROR,
      CaseStatus.FAILED,
      CaseStatus.FAILED,
      CaseStatus.PASSED,
      CaseStatus.PASSED,
      CaseStatus.SKIPPED,
    ],
  );
  assert.deepEqual(
    run.records.map((record) => record.sequence),
    [1, 2, 3, 4, 5, 6, 7, 8],
  );
  assert.equal(run.records[0].ticks, 2);
  assert.equal(run.records[1].message, "target returned false");
  assert.ok(run.records[2].message.includes("Error: boom"));
  assert.equal(run.records[3].message, "specific");
  assert.equal(
    run.records[4].message,
    "output does not match the expected text",
  );
  assert.equal(run.records[5].ticks, 2);
  assert.equal(run.records[7].ticks, 0);
  assert.equal(runStatus(run), CaseStatus.ERROR);
  assert.equal(runOk(run), false);
  assert.equal(
    runTicks(run),
    run.records.reduce((total, record) => total + record.ticks, 0),
  );
  assert.equal(run.report.suites[0].cases.length, 8);
  assert.equal(failingRecords(run).length, 4);
});

test("runner reports unknown targets and missing fixtures as errors", () => {
  const context = runnerContext();
  const suite = makeSuiteSpec({
    id: "unit.core",
    name: "Core",
    cases: [
      makeCaseSpec({ name: "missing", target: "missing.target" }),
      makeCaseSpec({
        name: "fixture",
        target: "fixture.accept",
        mode: "fixture",
        fixture: "missing",
      }),
    ],
  });
  const run = runSuite(suite, context);
  assert.equal(run.records[0].status, CaseStatus.ERROR);
  assert.ok(run.records[0].message.includes("Unknown target"));
  assert.equal(run.records[1].status, CaseStatus.ERROR);
});

test("runner handles fixture rejections and property failures", () => {
  const context = runnerContext();
  context.targets["fixture.reject"] = () => false;
  context.targets["fixture.explode"] = () => {
    throw new Error("kaboom");
  };
  context.properties.failing = makePropertySpec({
    name: "failing",
    target: "prop.failing",
    generators: { value: intRange(15, 20) },
    maxExamples: 3,
  });
  context.propertyTargets = {
    "prop.failing": (params) => Number(params.value) < 10,
  };
  const suite = makeSuiteSpec({
    id: "unit.core",
    name: "Core",
    cases: [
      makeCaseSpec({
        name: "rejected",
        target: "fixture.reject",
        mode: "fixture",
        fixture: "notes",
      }),
      makeCaseSpec({
        name: "explode",
        target: "fixture.explode",
        mode: "fixture",
        fixture: "notes",
      }),
      makeCaseSpec({
        name: "prop",
        target: "prop.failing",
        mode: "property",
        property: "failing",
      }),
    ],
  });
  const run = runSuite(suite, context);
  assert.equal(run.records[0].status, CaseStatus.FAILED);
  assert.equal(run.records[0].message, "target rejected fixture entity-0001");
  assert.equal(run.records[1].status, CaseStatus.ERROR);
  assert.equal(run.records[2].status, CaseStatus.FAILED);
  assert.ok(run.records[2].message.length > 0);
});

test("runner assigns sequences and summarizes multiple runs", () => {
  const context = runnerContext();
  const first = makeSuiteSpec({
    id: "unit.a",
    name: "A",
    cases: [makeCaseSpec({ name: "ok", target: "math.ok" })],
  });
  const second = makeSuiteSpec({
    id: "unit.b",
    name: "B",
    cases: [makeCaseSpec({ name: "fails", target: "math.false" })],
  });
  const runs = runAll([first, second], context, { startSequence: 5 });
  assert.deepEqual(
    runs.map((run) => run.sequence),
    [5, 6],
  );
  const summary = runsSummary(runs);
  assert.equal(summary.runs, 2);
  assert.equal(summary.cases, 2);
  assert.equal(summary.passed, 1);
  assert.equal(summary.failed, 1);
  assert.equal(summary.ok, false);
  const skipped = runSuite(
    makeSuiteSpec({
      id: "unit.c",
      name: "C",
      cases: [makeCaseSpec({ name: "skip", target: "math.ok", skip: true })],
    }),
    context,
  );
  assert.equal(runOk(skipped), true);
  assert.equal(runStatus(skipped), CaseStatus.SKIPPED);
});

test("engine starts empty and counts requests", () => {
  let state = createHarnessEngine();
  assert.equal(engineSuites(state).length, 0);
  const health = dispatchRoute(state, ROUTE_HEALTH);
  state = health.state;
  const data = ok(health.reply) as Record<string, unknown>;
  assert.equal(data.status, "ok");
  assert.equal(data.fixtures, 0);
  assert.equal(data.properties, 0);
  assert.equal(data.suites, 0);
  assert.equal(data.runs, 0);
  assert.equal(replyRequestId(health.reply), "req-000001");
  assert.ok(replyEtag(health.reply).startsWith('W/"'));
  const second = dispatchRoute(state, ROUTE_HEALTH);
  assert.equal(replyRequestId(second.reply), "req-000002");
  assert.equal(replyEtag(second.reply), replyEtag(health.reply));
  assert.equal(requestIdFor(3), "req-000003");
  assert.equal(describeEngine(state).includes("0 cases"), true);
});

test("engine route manifest is stable", () => {
  const manifest = routeManifest();
  assert.equal(manifest.length, HARNESS_ROUTES.length);
  assert.deepEqual(
    manifest.map((entry) => entry.name),
    [...HARNESS_ROUTES],
  );
  assert.ok(manifest.every((entry) => entry.summary.length > 0));
});

test("engine replies carry envelopes and structured errors", () => {
  const outcome = dispatchRoute(createHarnessEngine(), "missing.route");
  assert.equal(outcome.reply.status, 404);
  const error = replyError(outcome.reply);
  assert.equal(error?.code, "unknown_route");
  assert.equal(replyData(outcome.reply), null);
  const invalid = dispatchRoute(outcome.state, ROUTE_HEALTH, [1, 2]);
  assert.equal(invalid.reply.status, 400);
  assert.equal(replyError(invalid.reply)?.code, "invalid_request");
  assert.equal(replyOk(invalid.reply), false);
});

test("engine fixture routes create and build records", () => {
  let state = createHarnessEngine();
  const created = dispatchRoute(state, ROUTE_FIXTURE_CREATE, {
    name: "api.notes",
    count: 2,
    overrides: { title: "api" },
  });
  state = created.state;
  assert.equal(created.reply.status, 201);
  const built = dispatchRoute(state, ROUTE_FIXTURE_BUILD, {
    name: "api.notes",
  });
  const data = ok(built.reply) as {
    records: { id: string; fields: Record<string, unknown> }[];
  };
  assert.deepEqual(
    data.records.map((record) => record.id),
    ["entity-0001", "entity-0002"],
  );
  assert.equal(data.records[0].fields.title, "api");
  const invalid = dispatchRoute(state, ROUTE_FIXTURE_CREATE, { count: 0 });
  assert.equal(invalid.reply.status, 400);
  assert.equal(replyError(invalid.reply)?.code, "missing_field");
  const details = replyError(invalid.reply)?.details as {
    issues: { path: string }[];
  };
  assert.ok(details.issues.some((issue) => issue.path === "fixture.name"));
  const unknown = dispatchRoute(state, ROUTE_FIXTURE_BUILD, {
    name: "missing",
  });
  assert.equal(unknown.reply.status, 400);
});

test("engine property runs pass and shrink", () => {
  const state = engine();
  const passing = dispatchRoute(state, ROUTE_PROPERTY_RUN, {
    name: "sum.commutes",
  });
  assert.equal((ok(passing.reply) as { status: string }).status, "passed");
  const failing = dispatchRoute(state, ROUTE_PROPERTY_RUN, {
    name: "sum.bounded",
  });
  const data = ok(failing.reply) as {
    status: string;
    counterexample: { params: Record<string, number> };
  };
  assert.equal(data.status, "failed");
  assert.ok(
    Number(data.counterexample.params.left) +
      Number(data.counterexample.params.right) >
      8,
  );
  const unknown = dispatchRoute(state, ROUTE_PROPERTY_RUN, { name: "missing" });
  assert.equal(unknown.reply.status, 404);
  assert.equal(replyError(unknown.reply)?.code, "not_found");
});

test("engine golden and snapshot routes persist approvals", () => {
  let state = createHarnessEngine();
  const missing = dispatchRoute(state, ROUTE_GOLDEN_CHECK, {
    path: "reports/demo.json",
    value: { b: 2, a: 1 },
  });
  state = missing.state;
  assert.equal((ok(missing.reply) as { status: string }).status, "missing");
  const updated = dispatchRoute(state, ROUTE_GOLDEN_UPDATE, {
    path: "reports/demo.json",
    value: { b: 2, a: 1 },
  });
  state = updated.state;
  assert.equal((ok(updated.reply) as { status: string }).status, "updated");
  const matched = dispatchRoute(state, ROUTE_GOLDEN_CHECK, {
    path: "reports/demo.json",
    value: { a: 1, b: 2 },
  });
  assert.equal((ok(matched.reply) as { status: string }).status, "match");

  const asserted = dispatchRoute(state, ROUTE_SNAPSHOT_ASSERT, {
    path: "snap/a.json",
    value: { x: 1 },
  });
  state = asserted.state;
  assert.equal((ok(asserted.reply) as { status: string }).status, "missing");
  const approved = dispatchRoute(state, ROUTE_SNAPSHOT_APPROVE, {
    path: "snap/a.json",
  });
  state = approved.state;
  assert.equal((ok(approved.reply) as { approved: boolean }).approved, true);
  const again = dispatchRoute(state, ROUTE_SNAPSHOT_ASSERT, {
    path: "snap/a.json",
    value: { x: 1 },
  });
  assert.equal((ok(again.reply) as { status: string }).status, "approved");
});

test("engine suite runs record reports and history", () => {
  let state = engine();
  const before = engineChecksum(state);
  const run = dispatchRoute(state, ROUTE_SUITE_RUN, { id: "demo.smoke" });
  state = run.state;
  const data = ok(run.reply) as {
    sequence: number;
    records: { status: string }[];
  };
  assert.equal(data.sequence, 3);
  assert.deepEqual(
    data.records.map((record) => record.status),
    ["passed", "passed", "passed", "skipped"],
  );
  assert.notEqual(engineChecksum(state), before);

  const summary = ok(dispatchRoute(state, ROUTE_REPORT_SUMMARY).reply) as {
    summary: { cases: number };
    ok: boolean;
  };
  assert.equal(summary.ok, false);
  assert.ok(summary.summary.cases >= 5);

  const text = ok(
    dispatchRoute(state, ROUTE_REPORT_RENDER, { format: "text" }).reply,
  ) as {
    text: string;
  };
  assert.ok(text.text.includes("RESULT: FAIL"));
  const markdown = ok(
    dispatchRoute(state, ROUTE_REPORT_RENDER, { format: "markdown" }).reply,
  ) as {
    text: string;
  };
  assert.ok(markdown.text.startsWith("# Harness report"));
  const invalid = dispatchRoute(state, ROUTE_REPORT_RENDER, { format: "yaml" });
  assert.equal(invalid.reply.status, 400);

  const history = ok(dispatchRoute(state, ROUTE_HISTORY).reply) as {
    sequence: number;
    runs: { sequence: number }[];
  };
  assert.equal(history.sequence, 3);
  assert.deepEqual(
    history.runs.map((entry) => entry.sequence),
    [1, 2, 3],
  );
  const unknown = dispatchRoute(state, ROUTE_SUITE_RUN, { id: "missing" });
  assert.equal(unknown.reply.status, 404);
});

test("engine coverage budget route computes shares", () => {
  const reply = dispatchRoute(createHarnessEngine(), ROUTE_COVERAGE_BUDGET, {
    total_budget: 100,
    minimum_ratio: 0.5,
    modules: [
      { module: "harness.types", total: 10, covered: 9 },
      { module: "harness.api", total: 10, covered: 1 },
    ],
  });
  const data = ok(reply.reply) as {
    covered: number;
    ratio: number;
    shares: { module: string }[];
    violations: string[];
  };
  assert.equal(data.covered, 10);
  assert.equal(data.ratio, 0.5);
  assert.equal(data.shares[0].module, "harness.types");
  assert.ok(data.violations.some((entry) => entry.includes("harness.api")));
  const invalid = dispatchRoute(createHarnessEngine(), ROUTE_COVERAGE_BUDGET, {
    modules: [{ module: "a", total: 1, covered: 2 }],
  });
  assert.equal(invalid.reply.status, 400);
  assert.equal(replyError(invalid.reply)?.code, "invalid_range");
});

test("engine batch dispatch and run-all helpers are deterministic", () => {
  const batch = dispatchAll(createHarnessEngine(), [
    { route: ROUTE_HEALTH },
    { route: ROUTE_REPORT_SUMMARY },
  ]);
  assert.equal(batch.replies.length, 2);
  assert.equal(replyRequestId(batch.replies[0]), "req-000001");
  assert.equal(replyRequestId(batch.replies[1]), "req-000002");
  const state = engine();
  const all = runAllSuites(state);
  assert.equal(all.runs.length, 2);
  assert.equal(all.state.runCounter, state.runCounter + 2);
  assert.ok(combinedReport(all.state).suites.length >= 2);
});

test("selection helpers filter and move predictably", () => {
  const cases: CaseResult[] = [
    makeCaseResult({ id: "u.a", suite: "u", name: "a", status: "passed" }),
    makeCaseResult({ id: "u.b", suite: "u", name: "b", status: "failed" }),
    makeCaseResult({ id: "u.c", suite: "u", name: "c", status: "passed" }),
  ];
  assert.deepEqual(
    filterCases(cases, "failed").map((entry) => entry.id),
    ["u.b"],
  );
  assert.equal(filterCases(cases, "all").length, 3);
  assert.equal(filterLabel("all"), "All");
  assert.equal(filterLabel("passed"), "Passed");
  assert.equal(nextSelection(["a", "b", "c"], null, 1), "a");
  assert.equal(nextSelection(["a", "b", "c"], "a", 1), "b");
  assert.equal(nextSelection(["a", "b", "c"], "c", 1), "c");
  assert.equal(nextSelection(["a", "b", "c"], "a", -1), "a");
  assert.equal(nextSelection([], "a", 1), null);
});
