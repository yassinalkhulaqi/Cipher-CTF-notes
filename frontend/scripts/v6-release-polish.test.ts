import assert from "node:assert/strict";
import test from "node:test";

import {
  BUCKET_COUNT,
  DEFAULT_FLAGS,
  FlagError,
  archiveFlag,
  bucketDistribution,
  changedFlagKeys,
  defaultFlagSet,
  denySubject,
  enabledKeys,
  evaluateAll,
  evaluateFlag,
  evaluateInSet,
  evaluationRow,
  flagExplanation,
  flagFromWire,
  flagSetKeys,
  flagToWire,
  getFlag,
  makeFlagDefinition,
  makeFlagSet,
  requireFlag,
  rolloutBucket,
  rolloutRatio,
  rolloutShare,
  validateFlagSet,
  withFlag,
  withRollout,
  withoutFlag,
  allowSubject,
} from "../src/features/v6-release-polish/flags";
import {
  API_VERSION,
  BudgetOutcome,
  CompletionRule,
  EMPTY_SURFACES,
  EmptySurface,
  ErrorDomain,
  ErrorSeverity,
  FlagReason as FlagReasonEnum,
  Placement,
  RELEASE_SECTIONS,
  RegressionVerdict,
  ReleaseSection,
  RetryPolicy,
  SkeletonKind,
  TourStatus,
  canonicalJson,
  domainOfCode,
  flagReasonExplanation,
  formatIssue,
  fnv1a32,
  isErrorCode,
  isMachineKey,
  isRefKey,
  isSemanticVersion,
  issueCodes,
  issuesAt,
  parseMember,
  ratio,
  requireInt,
  requireKey,
  requireRefKey,
  requireText,
  retryHint,
  sectionHeading,
  sectionPosition,
  severityRank,
  stableChecksum,
  titleCase,
  truncateText,
  uniqueStrings,
  validationIssue,
  type ValidationIssue,
} from "../src/features/v6-release-polish/types";
import {
  DEFAULT_ERRORS,
  ErrorCatalog,
  EXCEPTION_ERROR_CODES,
  FALLBACK_ERROR_CODE,
  TaxonomyError,
  defaultErrorCatalog,
  describeError,
  domainOfError,
  errorCodeForException,
  errorFromWire,
  errorStatusHint,
  errorSummary,
  errorToWire,
  isAppError,
  isRetryable,
  makeAppError,
  retryEntries,
  retryFor,
  severityCounts,
  withCause,
  withRetry,
  type AppError,
} from "../src/features/v6-release-polish/errors";
import {
  DEFAULT_BUDGETS,
  BudgetSuite,
  allocationRatio,
  baselineFromWire,
  baselineToWire,
  budgetFromWire,
  budgetToWire,
  compareToBaseline,
  comparisonAllocationRatio,
  comparisonTickRatio,
  comparisonVerdict,
  defaultBudgetSuite,
  evaluateBudget,
  evaluationBreached,
  evaluationFailures,
  evaluationPassed,
  formatEvaluation,
  makeBaseline,
  makeBudget,
  makeComparison,
  makeMeasurement,
  measurementFromWire,
  measurementToWire,
  reportImprovements,
  reportOk,
  reportRegressions,
  reportSummary,
  summarizeEvaluations,
  tickRatio,
  withLimits,
  worstOutcome,
  type Measurement,
} from "../src/features/v6-release-polish/budgets";
import {
  DEFAULT_TOURS,
  completeStep,
  findStep,
  isTourComplete,
  makeProgress,
  makeTour,
  makeTourStep,
  nextStep,
  progressFromWire,
  progressRatio,
  progressToWire,
  requiredSteps,
  resetProgress,
  resumeProgress,
  skipProgress,
  startProgress,
  stepCount,
  stepFromWire,
  stepIndex,
  stepRequiresInteraction,
  stepToWire,
  summarizeTour,
  tourAnchors,
  tourFromWire,
  tourStatus,
  tourToWire,
  validateTour,
  withPlacement,
  withStep,
  withoutStep,
  requireStep,
  toursById,
} from "../src/features/v6-release-polish/onboarding";
import {
  DEFAULT_EMPTY_STATES,
  DEFAULT_SKELETONS,
  EmptyStateCatalog,
  SkeletonLibrary,
  actionKind,
  actionTarget,
  blockArea,
  defaultEmptyCatalog,
  defaultSkeletonLibrary,
  describeEmptyState,
  describeIllustration,
  describeSkeleton,
  emptyStateActions,
  emptyStateFromWire,
  groupStatesByTone,
  makeEmptyAction,
  makeEmptyState,
  makeIllustration,
  makeSkeletonBlock,
  makeSkeletonLayout,
  skeletonFromWire,
  skeletonHeight,
  skeletonKinds,
} from "../src/features/v6-release-polish/surfaces";
import {
  DEFAULT_NOTES,
  allLinks,
  allTickets,
  breakingCount,
  compareVersions,
  entriesOf,
  entryCount,
  formatCounts,
  groupEntriesByTicket,
  isTicket,
  linkHost,
  makeReleaseEntry,
  makeReleaseLink,
  makeReleaseNotes,
  makeSectionNotes,
  noteCounts,
  notesFromWire,
  notesToWire,
  parseVersion,
  renderEntryLine,
  renderMarkdown,
  sectionOf,
  sectionTitles,
  sortReleases,
  validateNotes,
} from "../src/features/v6-release-polish/notes";
import {
  RELEASE_ROUTE_LIST,
  RELEASE_ROUTES,
  ReleaseClient,
  ReleaseClientError,
  createReleaseClient,
  describeIssues,
  envelopeFromBody,
  failureError,
  failureReply,
  isEnvelope,
  isFailure,
  makeEnvelope,
  makeMeta,
  memoryTransport,
  okReply,
  parseMeta,
  type ReleaseRequest,
} from "../src/features/v6-release-polish/api";
import {
  RELEASE_TABS,
  ReleaseTab,
  activeTour,
  currentStatus,
  defaultReleaseState,
  effectiveEvaluation,
  evaluationsFor,
  filteredErrors,
  progressFor,
  resetStore,
  selectedEmptyState,
  selectedTour,
  statusFor,
  useReleasePolishStore,
} from "../src/features/v6-release-polish/state";

test("types: predicates and parsers", () => {
  assert.equal(isErrorCode("validation.invalid_value"), true);
  assert.equal(isErrorCode("Validation"), false);
  assert.equal(isMachineKey("first-run"), true);
  assert.equal(isRefKey("note.create"), true);
  assert.equal(isRefKey("note..create"), false);
  assert.equal(isSemanticVersion("6.0.0-rc.1"), true);
  assert.equal(isSemanticVersion("6.0"), false);
  assert.equal(
    parseMember(RELEASE_SECTIONS, "SECURITY", "section"),
    ReleaseSection.SECURITY,
  );
  assert.throws(
    () => parseMember(RELEASE_SECTIONS, "nope", "section"),
    /Unknown section/,
  );
  assert.equal(domainOfCode("flags.invalid_definition"), ErrorDomain.FLAGS);
  assert.equal(domainOfCode("mystery.code"), ErrorDomain.RELEASE);
  assert.equal(severityRank(ErrorSeverity.CRITICAL), 3);
  assert.equal(retryHint(RetryPolicy.BACKOFF), "Wait a moment, then retry.");
  assert.equal(
    flagReasonExplanation(FlagReasonEnum.ALLOWLIST),
    "The subject is explicitly allowed.",
  );
  assert.equal(sectionHeading(ReleaseSection.FIXED), "Fixed");
  assert.equal(sectionPosition(ReleaseSection.ADDED), 0);
  assert.deepEqual(
    RELEASE_SECTIONS.map((section) => section),
    ["added", "changed", "fixed", "security"],
  );
});

test("types: text and number guards", () => {
  assert.equal(requireText("  hi ", "label", 10), "hi");
  assert.throws(() => requireText("", "label", 10), /cannot be blank/);
  assert.throws(() => requireText("abc", "label", 2), /exceeds/);
  assert.equal(requireKey("First-Run", "id"), "first-run");
  assert.throws(
    () => requireKey("has space", "id"),
    /must start with a letter/,
  );
  assert.equal(requireRefKey("note.Create", "command"), "note.create");
  assert.throws(() => requireRefKey(".bad", "command"), /dotted key/);
  assert.equal(requireInt(3, "n", 1, 5), 3);
  assert.throws(() => requireInt(1.5, "n"), /integer/);
  assert.throws(() => requireInt(true, "n"), /integer/);
  assert.equal(ratio(1, 4), 0.25);
  assert.equal(ratio(3, 0), 3);
  assert.equal(titleCase("rollout-percentage"), "Rollout Percentage");
  assert.equal(truncateText("abcdef", 4), "abc…");
  assert.deepEqual(uniqueStrings(["a", "b", "a"]), ["a", "b"]);
});

test("types: json and checksum helpers", () => {
  assert.equal(canonicalJson({ b: 1, a: 2 }), '{"a":2,"b":1}');
  assert.equal(canonicalJson([1, "x", null]), '[1,"x",null]');
  assert.equal(fnv1a32("a"), 0xe40c292c);
  assert.equal(fnv1a32(""), 2166136261);
  assert.equal(stableChecksum({ a: 1 }), stableChecksum({ a: 1 }));
  assert.notEqual(stableChecksum({ a: 1 }), stableChecksum({ a: 2 }));
});

test("types: validation issue helpers", () => {
  const issue = validationIssue("invalid_value", "Bad", "field");
  assert.deepEqual(issue, {
    code: "invalid_value",
    message: "Bad",
    path: "field",
  });
  assert.equal(formatIssue(issue), "field: invalid_value (Bad)");
  assert.deepEqual(issueCodes([issue]), ["invalid_value"]);
  assert.deepEqual(issuesAt([issue], "field"), [issue]);
  assert.deepEqual(issuesAt([issue], "other"), []);
  assert.equal(API_VERSION, "6.0");
  assert.equal(SkeletonKind.TEXT, "text");
  assert.equal(Placement.CENTER, "center");
  assert.equal(CompletionRule.INTERACT, "interact");
  assert.equal(EMPTY_SURFACES.length, 10);
});

test("errors: construction and rendering", () => {
  const error = makeAppError({
    code: "validation.invalid_value",
    domain: ErrorDomain.VALIDATION,
    severity: ErrorSeverity.WARNING,
    message: "Not valid",
    remediation: "Try again.",
  });
  assert.equal(error.code, "validation.invalid_value");
  assert.equal(isRetryable(error), false);
  assert.equal(errorSummary(error), "validation.invalid_value: Not valid");
  assert.equal(
    describeError(error),
    "validation.invalid_value: Not valid Fix: Try again.",
  );
  const retried = withRetry(error, RetryPolicy.BACKOFF);
  assert.equal(isRetryable(retried), true);
  assert.match(retryFor(retried), /Wait a moment/);
  const caused = withCause(error, "TypeError: nope");
  assert.equal(caused.cause, "TypeError: nope");
  assert.equal(error.cause, "");
});

test("errors: rejects invalid input", () => {
  assert.throws(
    () => makeAppError({ code: "bad", message: "m" }),
    /Invalid error code/,
  );
  assert.throws(
    () =>
      makeAppError({
        code: "flags.x",
        domain: ErrorDomain.VALIDATION,
        message: "m",
      }),
    /namespaced/,
  );
  assert.throws(
    () => makeAppError({ code: "validation.x", domain: "nope", message: "m" }),
    /Unknown error domain/,
  );
  assert.throws(
    () =>
      makeAppError({
        code: "validation.x",
        domain: ErrorDomain.VALIDATION,
        severity: "loud",
        message: "m",
      }),
    /Unknown error severity/,
  );
  assert.throws(
    () =>
      makeAppError({
        code: "validation.x",
        domain: ErrorDomain.VALIDATION,
        retry: "maybe",
        message: "m",
      }),
    /Unknown retry policy/,
  );
});

test("errors: wire round trip", () => {
  const error = makeAppError({
    code: "network.timeout",
    domain: ErrorDomain.NETWORK,
    message: "Timed out",
    retry: RetryPolicy.BACKOFF,
  });
  const wire = errorToWire(error);
  assert.equal(wire.retryable, true);
  assert.deepEqual(errorFromWire(wire), error);
  assert.equal(isAppError(error), true);
  assert.equal(isAppError({}), false);
});

test("errors: catalog behaviour", () => {
  const catalog = defaultErrorCatalog();
  assert.equal(catalog.size, DEFAULT_ERRORS.length);
  assert.equal(catalog.codes().length, catalog.size);
  assert.deepEqual(catalog.codes(), [...catalog.codes()].sort());
  assert.ok(catalog.get("network.timeout"));
  assert.equal(catalog.get("nope.nope"), null);
  assert.ok(catalog.has("release.unknown"));
  assert.throws(() => catalog.require("nope.nope"), /Unknown error code/);
  const grouped = catalog.grouped();
  assert.ok(grouped.validation.length >= 1);
  assert.deepEqual(Object.keys(grouped), catalog.domains());
  assert.ok(
    catalog.byDomain("flags").every((entry) => entry.domain === "flags"),
  );
  assert.ok(
    catalog
      .bySeverity("critical")
      .every((entry) => entry.severity === "critical"),
  );
  const counts = catalog.counts();
  assert.ok((counts.validation ?? 0) >= 1);
  assert.deepEqual(
    catalog.search("timeout").map((entry) => entry.code),
    ["network.timeout"],
  );
  assert.equal(catalog.search("   ").length, catalog.size);
  assert.deepEqual(catalog.search("zzz-nothing"), []);
  assert.deepEqual(catalog.validate(), []);
});

test("errors: catalog registration refuses duplicates", () => {
  const catalog = new ErrorCatalog();
  const error = makeAppError({ code: "release.thing", message: "Thing" });
  catalog.register(error);
  assert.throws(() => catalog.register(error), TaxonomyError);
  catalog.register({ ...error, retry: RetryPolicy.IMMEDIATE }, true);
  assert.equal(catalog.get(error.code)?.retry, RetryPolicy.IMMEDIATE);
  assert.equal(catalog.unregister(error.code), true);
  assert.equal(catalog.unregister(error.code), false);
});

test("errors: catalog validation reports gaps", () => {
  assert.deepEqual(
    new ErrorCatalog().validate().map((issue) => issue.code),
    ["release.error.empty_catalog"],
  );
  const lonely = new ErrorCatalog([
    makeAppError({ code: "release.lonely", message: "Lonely" }),
  ]);
  assert.deepEqual(
    lonely.validate().map((issue) => issue.code),
    ["release.error.missing_remediation"],
  );
});

test("errors: exception mapping", () => {
  const cases: Array<[unknown, string]> = [
    [new TypeError("x"), "validation.invalid_type"],
    [new RangeError("x"), "validation.invalid_value"],
    [new Error("x"), "release.internal"],
    ["plain", FALLBACK_ERROR_CODE],
  ];
  for (const [exception, code] of cases) {
    assert.equal(errorCodeForException(exception), code);
  }
  const timeout = new Error("slow");
  timeout.name = "TimeoutError";
  const explained = defaultErrorCatalog().explain(timeout);
  assert.equal(explained.code, "network.timeout");
  assert.equal(explained.cause, "TimeoutError: slow");
  assert.equal(EXCEPTION_ERROR_CODES.length > 0, true);
});

test("errors: summaries and hints", () => {
  const catalog = defaultErrorCatalog();
  assert.equal(severityCounts([...catalog]).error >= 1, true);
  assert.ok(retryEntries([...catalog]).every((entry) => isRetryable(entry)));
  assert.equal(errorStatusHint(catalog.require("storage.missing")), 404);
  assert.equal(errorStatusHint(catalog.require("storage.io_failure")), 409);
  assert.equal(errorStatusHint(catalog.require("auth.denied")), 403);
  assert.equal(
    errorStatusHint(catalog.require("flags.invalid_definition")),
    422,
  );
  assert.equal(errorStatusHint(catalog.require("network.timeout")), 502);
  assert.equal(domainOfError(catalog.require("notes.insecure_link")), "notes");
});

test("budgets: construction and ratios", () => {
  const budget = makeBudget({
    name: "vault_read",
    operation: "vault.read",
    maxTicks: 40,
    maxAllocations: 8,
  });
  assert.equal(tickRatio(budget, 20), 0.5);
  assert.equal(allocationRatio(budget, 4), 0.5);
  const tightened = withLimits(budget, 5, 1);
  assert.equal(tightened.maxTicks, 5);
  assert.equal(tightened.maxAllocations, 1);
  assert.deepEqual(budgetFromWire(budgetToWire(budget)), budget);
  assert.throws(
    () =>
      makeBudget({
        name: "Bad Name",
        operation: "x",
        maxTicks: 1,
        maxAllocations: 0,
      }),
    /budget name/,
  );
  assert.throws(
    () =>
      makeBudget({ name: "x", operation: "x", maxTicks: 0, maxAllocations: 0 }),
    /max ticks/,
  );
  assert.throws(
    () =>
      makeBudget({
        name: "x",
        operation: "x",
        maxTicks: 1,
        maxAllocations: 0,
        warnRatio: 1.5,
      }),
    /warn ratio/,
  );
});

function measurement(
  ticks: number,
  allocations: number,
  sequence = 1,
): Measurement {
  return makeMeasurement({
    budget: "vault_read",
    ticks,
    allocations,
    sequence,
  });
}

test("budgets: evaluation outcomes", () => {
  const budget = makeBudget({
    name: "vault_read",
    operation: "vault.read",
    maxTicks: 40,
    maxAllocations: 8,
  });
  const cases: Array<[number, number, BudgetOutcome]> = [
    [10, 2, BudgetOutcome.PASS],
    [32, 2, BudgetOutcome.WARN],
    [41, 2, BudgetOutcome.FAIL],
    [10, 9, BudgetOutcome.FAIL],
  ];
  for (const [ticks, allocations, expected] of cases) {
    const evaluation = evaluateBudget(budget, measurement(ticks, allocations));
    assert.equal(evaluation.outcome, expected);
    assert.equal(evaluationPassed(evaluation), expected !== BudgetOutcome.FAIL);
    assert.equal(
      evaluationBreached(evaluation),
      expected === BudgetOutcome.FAIL,
    );
  }
  const broken = evaluateBudget(budget, measurement(50, 10));
  assert.deepEqual(evaluationFailures(broken), ["ticks", "allocations"]);
  assert.equal(
    formatEvaluation(evaluateBudget(budget, measurement(10, 2))),
    "vault_read: pass (ticks 10/40, allocations 2/8)",
  );
  assert.throws(
    () =>
      evaluateBudget(
        budget,
        makeMeasurement({ budget: "search_query", ticks: 1, allocations: 0 }),
      ),
    /cannot be evaluated/,
  );
});

test("budgets: measurement guards", () => {
  assert.throws(
    () => makeMeasurement({ budget: "vault_read", ticks: -1, allocations: 0 }),
    /ticks/,
  );
  const measurementValue = measurement(3, 1, 4);
  assert.deepEqual(
    measurementFromWire(measurementToWire(measurementValue)),
    measurementValue,
  );
});

test("budgets: baselines and comparisons", () => {
  const baseline = makeBaseline(
    [measurement(10, 2, 1), measurement(12, 3, 2)],
    "nightly",
  );
  assert.deepEqual(baseline.entries.vault_read, [12, 3]);
  assert.equal(baseline.label, "nightly");
  assert.deepEqual(baselineFromWire(baselineToWire(baseline)), baseline);
  assert.throws(
    () => baselineFromWire({ entries: { vault_read: [1] } }),
    /pair/,
  );

  const stable = makeComparison({
    name: "vault_read",
    baselineTicks: 10,
    currentTicks: 10,
    baselineAllocations: 2,
    currentAllocations: 2,
  });
  const regressed = makeComparison({
    name: "vault_read",
    baselineTicks: 10,
    currentTicks: 13,
    baselineAllocations: 2,
    currentAllocations: 2,
  });
  const improved = makeComparison({
    name: "vault_read",
    baselineTicks: 10,
    currentTicks: 8,
    baselineAllocations: 2,
    currentAllocations: 1,
  });
  assert.equal(comparisonVerdict(stable), RegressionVerdict.STABLE);
  assert.equal(comparisonVerdict(regressed), RegressionVerdict.REGRESSED);
  assert.equal(comparisonVerdict(improved), RegressionVerdict.IMPROVED);
  assert.equal(comparisonTickRatio(improved), 0.8);
  assert.equal(comparisonAllocationRatio(improved), 0.5);
});

test("budgets: regression reports", () => {
  const budget = makeBudget({
    name: "vault_read",
    operation: "vault.read",
    maxTicks: 40,
    maxAllocations: 8,
  });
  const baseline = makeBaseline([measurement(10, 2)]);
  const report = compareToBaseline(baseline, [
    evaluateBudget(budget, measurement(11, 2, 2)),
  ]);
  assert.equal(reportOk(report), true);
  assert.deepEqual(reportSummary(report), {
    total: 1,
    improved: 0,
    stable: 1,
    regressed: 0,
  });
  const worse = compareToBaseline(baseline, [
    evaluateBudget(budget, measurement(40, 8, 3)),
  ]);
  assert.equal(reportOk(worse), false);
  assert.equal(reportRegressions(worse).length, 1);
  assert.equal(reportImprovements(worse).length, 0);
  assert.throws(
    () =>
      compareToBaseline(makeBaseline([]), [
        evaluateBudget(budget, measurement(1, 0)),
      ]),
    /no entry/,
  );
  const evaluation = evaluateBudget(budget, measurement(1, 0));
  assert.throws(
    () => compareToBaseline(baseline, [evaluation, evaluation]),
    /Duplicate/,
  );
});

test("budgets: suites and summaries", () => {
  const suite = defaultBudgetSuite();
  assert.equal(suite.size, DEFAULT_BUDGETS.length);
  assert.deepEqual(suite.names(), [...suite.names()].sort());
  assert.deepEqual(suite.validate(), []);
  assert.ok(suite.get("vault_read"));
  assert.equal(suite.get("nope"), null);
  assert.throws(() => suite.require("nope"), /Unknown budget/);
  assert.throws(() => suite.register(suite.require("vault_read")), /Duplicate/);
  suite.register(
    makeBudget({
      name: "vault_read",
      operation: "vault.read",
      maxTicks: 5,
      maxAllocations: 1,
    }),
    true,
  );
  assert.equal(suite.require("vault_read").maxTicks, 5);
  assert.equal(suite.unregister("vault_read"), true);
  assert.equal(suite.unregister("vault_read"), false);
  const evaluations = suite.evaluateAll([
    makeMeasurement({ budget: "search_query", ticks: 1, allocations: 0 }),
  ]);
  assert.deepEqual(summarizeEvaluations(evaluations), {
    pass: 1,
    warn: 0,
    fail: 0,
  });
  assert.equal(worstOutcome(evaluations), BudgetOutcome.PASS);
  const duplicateSuite = new BudgetSuite([
    makeBudget({
      name: "one",
      operation: "same.op",
      maxTicks: 1,
      maxAllocations: 0,
    }),
    makeBudget({
      name: "two",
      operation: "same.op",
      maxTicks: 1,
      maxAllocations: 0,
    }),
  ]);
  assert.deepEqual(
    duplicateSuite.validate().map((issue) => issue.code),
    ["release.budget.duplicate_operation"],
  );
  assert.equal(
    new BudgetSuite().validate()[0]?.code,
    "release.budget.empty_suite",
  );
});

test("onboarding: step and tour construction", () => {
  const step = makeTourStep({
    id: "Welcome",
    anchor: "#shell",
    title: "Hi",
    body: "Body",
  });
  assert.equal(step.id, "welcome");
  assert.equal(step.placement, Placement.AUTO);
  assert.equal(stepRequiresInteraction(step), false);
  assert.equal(withPlacement(step, "bottom").placement, Placement.BOTTOM);
  assert.deepEqual(stepFromWire(stepToWire(step)), step);
  assert.throws(
    () => makeTourStep({ id: "x", anchor: "#a b", title: "T", body: "B" }),
    /whitespace/,
  );
  assert.throws(
    () => makeTourStep({ id: "1bad", anchor: "#a", title: "T", body: "B" }),
    /step id/,
  );

  const tour = makeTour({
    id: "demo",
    title: "Demo",
    steps: [
      { id: "a", anchor: "#a", title: "A", body: "A" },
      { id: "b", anchor: "#b", title: "B", body: "B", optional: true },
    ],
  });
  assert.equal(stepCount(tour), 2);
  assert.deepEqual(
    requiredSteps(tour).map((entry) => entry.id),
    ["a"],
  );
  assert.deepEqual(tourAnchors(tour), ["#a", "#b"]);
  assert.equal(findStep(tour, "b")?.id, "b");
  assert.equal(findStep(tour, "z"), null);
  assert.equal(requireStep(tour, "a").id, "a");
  assert.throws(() => requireStep(tour, "z"), /Unknown tour step/);
  assert.equal(stepIndex(tour, "b"), 1);
  assert.equal(stepIndex(tour, "z"), -1);
  assert.deepEqual(tourFromWire(tourToWire(tour)), tour);
  assert.deepEqual(toursById([tour]).demo, tour);

  assert.throws(
    () =>
      makeTour({
        id: "demo",
        title: "Demo",
        steps: [
          { id: "a", anchor: "#a", title: "A", body: "A" },
          { id: "a", anchor: "#b", title: "B", body: "B" },
        ],
      }),
    /ids must be unique/,
  );
  assert.throws(
    () =>
      makeTour({
        id: "demo",
        title: "Demo",
        steps: [
          { id: "a", anchor: "#a", title: "A", body: "A" },
          { id: "b", anchor: "#a", title: "B", body: "B" },
        ],
      }),
    /anchors must be unique/,
  );
});

test("onboarding: tour editing", () => {
  const tour = DEFAULT_TOURS[0];
  const extended = withStep(
    tour,
    makeTourStep({ id: "extra", anchor: "#extra", title: "E", body: "E" }),
  );
  assert.equal(stepCount(extended), stepCount(tour) + 1);
  assert.equal(
    withStep(
      tour,
      makeTourStep({ id: "first", anchor: "#first", title: "F", body: "F" }),
      0,
    ).steps[0]?.id,
    "first",
  );
  assert.equal(stepCount(withoutStep(extended, "extra")), stepCount(tour));
  assert.throws(() => withoutStep(tour, "extra"), /Unknown tour step/);
});

test("onboarding: progress lifecycle", () => {
  const tour = makeTour({
    id: "demo",
    title: "Demo",
    steps: [
      { id: "a", anchor: "#a", title: "A", body: "A" },
      { id: "b", anchor: "#b", title: "B", body: "B" },
    ],
  });
  const start = startProgress(tour);
  assert.equal(tourStatus(tour, start), TourStatus.NOT_STARTED);
  assert.equal(progressRatio(tour, start), 0);
  assert.equal(nextStep(tour, start)?.id, "a");
  const after = completeStep(tour, start, "a");
  assert.deepEqual(after.completed, ["a"]);
  assert.equal(after.lastStep, "a");
  assert.equal(tourStatus(tour, after), TourStatus.IN_PROGRESS);
  assert.equal(completeStep(tour, after, "a"), after);
  const done = completeStep(tour, after, "b");
  assert.equal(isTourComplete(tour, done), true);
  assert.equal(tourStatus(tour, done), TourStatus.COMPLETED);
  assert.equal(nextStep(tour, done), null);
  assert.equal(tourStatus(tour, skipProgress(start)), TourStatus.SKIPPED);
  assert.equal(resumeProgress(skipProgress(start)).skipped, false);
  assert.deepEqual(resetProgress(done).completed, []);
  assert.deepEqual(progressFromWire(progressToWire(done)), done);
  assert.throws(
    () => progressFromWire({ tour_id: "demo", completed: "a" }),
    /sequence/,
  );
  assert.throws(() => completeStep(tour, start, "z"), /Unknown tour step/);
});

test("onboarding: interaction gate", () => {
  const tour = makeTour({
    id: "demo",
    title: "Demo",
    steps: [
      { id: "a", anchor: "#a", title: "A", body: "A", completion: "interact" },
    ],
  });
  const start = startProgress(tour);
  assert.throws(() => completeStep(tour, start, "a"), /requires interaction/);
  assert.deepEqual(completeStep(tour, start, "a", true).completed, ["a"]);
});

test("onboarding: progress validation and summaries", () => {
  assert.throws(
    () => makeProgress({ tourId: "t", completed: ["a", "a"] }),
    /unique/,
  );
  const tour = DEFAULT_TOURS[0];
  assert.equal(progressFor({}, tour).tourId, tour.id);
  assert.equal(statusFor({}, tour), TourStatus.NOT_STARTED);
  const summary = summarizeTour(tour);
  assert.equal(summary.status, TourStatus.NOT_STARTED);
  assert.equal(summary.progress, 0);
  assert.equal(summary.stepCount, stepCount(tour));
  const progressed = summarizeTour(
    tour,
    completeStep(tour, startProgress(tour), "welcome"),
  );
  assert.equal(progressed.status, TourStatus.IN_PROGRESS);
  assert.ok(progressed.progress > 0);
  assert.deepEqual(validateTour(tour), []);
  const optionalOnly = makeTour({
    id: "t",
    title: "T",
    steps: [{ id: "a", anchor: "#a", title: "A", body: "A", optional: true }],
  });
  assert.deepEqual(
    validateTour(optionalOnly).map((issue) => issue.code),
    ["release.tour.no_required_steps"],
  );
});

test("surfaces: illustrations and actions", () => {
  const illustration = makeIllustration({
    name: "Shield",
    kind: "outline",
    glyph: "⚑",
    tone: "warning",
  });
  assert.equal(illustration.name, "shield");
  assert.equal(describeIllustration(illustration), "outline:⚑ (warning)");
  assert.throws(() => makeIllustration({ name: "x", tone: "purple" }), /tone/);

  const command = makeEmptyAction({ label: "Create", command: "note.create" });
  assert.equal(actionKind(command), "command");
  assert.equal(actionTarget(command), "note.create");
  const href = makeEmptyAction({
    label: "Docs",
    href: "https://example.invalid",
  });
  assert.equal(actionKind(href), "href");
  assert.equal(
    makeEmptyAction({ label: "Local", href: "#help" }).href,
    "#help",
  );
  assert.throws(
    () => makeEmptyAction({ label: "Bad", href: "javascript:alert(1)" }),
    /href/,
  );
  assert.throws(
    () => makeEmptyAction({ label: "Both", command: "a.b", href: "#x" }),
    /exactly one/,
  );
});

test("surfaces: empty state catalog", () => {
  const catalog = defaultEmptyCatalog();
  assert.equal(catalog.size, DEFAULT_EMPTY_STATES.length);
  assert.deepEqual(catalog.missing(), []);
  assert.deepEqual(catalog.validate(), []);
  assert.deepEqual(catalog.surfaces(), EMPTY_SURFACES);
  assert.ok(catalog.actions().length >= 10);
  const state = catalog.require("notes");
  assert.equal(emptyStateActions(state).length, 2);
  assert.equal(
    describeEmptyState(state),
    "[notes] No notes yet -> note.create",
  );
  assert.deepEqual(
    emptyStateFromWire(state as unknown as Record<string, unknown>).surface,
    "notes",
  );
  assert.equal(catalog.get("graph")?.illustration.tone, "accent");
  const replaceable = new EmptyStateCatalog([state]);
  assert.equal(replaceable.validate().length, EMPTY_SURFACES.length - 1);
  assert.throws(() => replaceable.register(state), /already/);
  replaceable.register(
    makeEmptyState({
      surface: "notes",
      title: "Again",
      message: "Again",
      illustration: makeIllustration({ name: "box" }),
    }),
    true,
  );
  assert.equal(replaceable.require("notes").title, "Again");
  assert.equal(replaceable.unregister("notes"), true);
  assert.equal(replaceable.unregister("notes"), false);
  assert.throws(() => replaceable.require("notes"), /No empty state/);
  const grouped = groupStatesByTone(DEFAULT_EMPTY_STATES);
  assert.ok(grouped.accent.length >= 1);
  assert.deepEqual(Object.keys(grouped), [...Object.keys(grouped)].sort());
});

test("surfaces: skeleton layouts", () => {
  const block = makeSkeletonBlock({
    kind: "text",
    width: 80,
    height: 12,
    lines: 2,
    label: "Line",
  });
  assert.equal(blockArea(block), 80 * 12 * 2);
  assert.throws(() => makeSkeletonBlock({ kind: "block", width: 0 }), /width/);
  assert.throws(() => makeSkeletonBlock({ kind: "sparkle" }), /skeleton kind/);

  const layout = makeSkeletonLayout({
    name: "notes_list",
    surface: "notes",
    blocks: [
      makeSkeletonBlock({ kind: "card", width: 100, height: 72 }),
      makeSkeletonBlock({ kind: "text", width: 90, height: 12, lines: 2 }),
    ],
  });
  assert.equal(skeletonHeight(layout), 96);
  assert.deepEqual(skeletonKinds(layout), [
    SkeletonKind.CARD,
    SkeletonKind.TEXT,
  ]);
  assert.equal(describeSkeleton(layout), "notes: 2 blocks, 96px (card, text)");
  assert.deepEqual(
    skeletonFromWire(
      DEFAULT_SKELETONS[0] as unknown as Record<string, unknown>,
    ),
    DEFAULT_SKELETONS[0],
  );
  assert.throws(
    () => makeSkeletonLayout({ name: "x", surface: "notes", blocks: [] }),
    /at least one block/,
  );

  const library = defaultSkeletonLibrary();
  assert.equal(library.size, DEFAULT_SKELETONS.length);
  assert.deepEqual(library.names(), [...library.names()].sort());
  assert.ok(library.get("notes_list"));
  assert.equal(library.get("nope"), null);
  assert.throws(() => library.require("nope"), /Unknown skeleton/);
  assert.deepEqual(
    library.bySurface("notes").map((entry) => entry.name),
    ["notes_list"],
  );
  assert.deepEqual(library.validate(), []);
  assert.throws(
    () => library.register(library.require("notes_list")),
    /Duplicate/,
  );
  assert.equal(library.unregister("notes_list"), true);
  assert.equal(library.unregister("notes_list"), false);
  const varied = new SkeletonLibrary([
    makeSkeletonLayout({
      name: "varied",
      surface: "notes",
      blocks: [10, 20, 30, 40].map((width) =>
        makeSkeletonBlock({ kind: "text", width }),
      ),
    }),
  ]);
  assert.deepEqual(
    varied.validate().map((issue) => issue.code),
    ["release.surfaces.skeleton_too_varied"],
  );
});

test("notes: links and entries", () => {
  const link = makeReleaseLink({
    label: "Docs",
    url: "https://example.invalid/docs",
  });
  assert.equal(linkHost(link), "example.invalid");
  assert.throws(
    () => makeReleaseLink({ label: "Docs", url: "http://example.invalid" }),
    /https/,
  );
  assert.throws(
    () => makeReleaseLink({ label: "", url: "https://example.invalid" }),
    /label/,
  );
  assert.throws(
    () => makeReleaseLink({ label: "x", url: "https://example.invalid/a b" }),
    /whitespace/,
  );

  const entry = makeReleaseEntry({
    summary: "Fixed a bug",
    links: [link],
    ticket: "rs-1",
  });
  assert.equal(entry.ticket, "RS-1");
  assert.equal(
    renderEntryLine(entry),
    "- Fixed a bug (RS-1) [Docs](https://example.invalid/docs)",
  );
  assert.equal(
    renderEntryLine(
      makeReleaseEntry({ summary: "Dropped v5", breaking: true }),
    ),
    "- **Breaking:** Dropped v5",
  );
  assert.equal(isTicket("RS-12"), true);
  assert.equal(isTicket("rs-12"), false);
  assert.throws(
    () => makeReleaseEntry({ summary: "x", ticket: "nope" }),
    /ticket/,
  );
  assert.throws(
    () =>
      makeReleaseEntry({
        summary: "x",
        links: [link, { ...link, label: "Again" }],
      }),
    /unique/,
  );
  assert.throws(() => makeReleaseEntry({ summary: " " }), /summary/);
});

test("notes: documents and markdown", () => {
  const notes = makeReleaseNotes({
    version: "6.1.0",
    title: "RedScribe 6.1",
    summary: "A polish release.",
    sections: [
      makeSectionNotes({
        section: "fixed",
        entries: [makeReleaseEntry({ summary: "Fixed a crash" })],
      }),
      makeSectionNotes({
        section: "added",
        entries: [
          makeReleaseEntry({
            summary: "Added polish",
            ticket: "RS-1",
            links: [
              makeReleaseLink({
                label: "Docs",
                url: "https://example.invalid/docs",
              }),
            ],
          }),
        ],
      }),
    ],
  });
  assert.deepEqual(
    notes.sections.map((section) => section.section),
    [ReleaseSection.ADDED, ReleaseSection.FIXED],
  );
  assert.equal(entryCount(notes), 2);
  assert.equal(breakingCount(notes), 0);
  assert.equal(sectionOf(notes, "added")?.entries.length, 1);
  assert.equal(sectionOf(notes, "security"), null);
  assert.deepEqual(entriesOf(notes, "security"), []);
  assert.deepEqual(noteCounts(notes), { added: 1, fixed: 1 });
  assert.deepEqual(
    allLinks(notes).map((item) => item.url),
    ["https://example.invalid/docs"],
  );
  assert.deepEqual(allTickets(notes), ["RS-1"]);
  assert.equal(formatCounts(notes), "added: 1, fixed: 1");
  assert.deepEqual(sectionTitles(notes), ["Added", "Fixed"]);
  assert.deepEqual(notesFromWire(notesToWire(notes)), notes);
  assert.equal(
    renderMarkdown(notes),
    [
      "# RedScribe 6.1",
      "",
      "A polish release.",
      "",
      "## 6.1.0",
      "",
      "### Added",
      "",
      "- Added polish (RS-1) [Docs](https://example.invalid/docs)",
      "",
      "### Fixed",
      "",
      "- Fixed a crash",
      "",
    ].join("\n"),
  );
});

test("notes: construction guards and validation", () => {
  assert.throws(
    () =>
      makeReleaseNotes({
        version: "6.1",
        sections: [
          makeSectionNotes({
            section: "added",
            entries: [makeReleaseEntry({ summary: "x" })],
          }),
        ],
      }),
    /semantic version/,
  );
  assert.throws(
    () => makeReleaseNotes({ version: "6.1.0", sections: [] }),
    /at least one section/,
  );
  const section = makeSectionNotes({
    section: "added",
    entries: [makeReleaseEntry({ summary: "x" })],
  });
  assert.throws(
    () => makeReleaseNotes({ version: "6.1.0", sections: [section, section] }),
    /unique/,
  );

  const duplicated = makeReleaseNotes({
    version: "6.1.0",
    sections: [
      makeSectionNotes({
        section: "added",
        entries: [
          makeReleaseEntry({ summary: "Same" }),
          makeReleaseEntry({ summary: "same" }),
        ],
      }),
    ],
  });
  assert.deepEqual(
    validateNotes(duplicated).map((issue) => issue.code),
    ["release.notes.duplicate_entry"],
  );
  const noAdded = makeReleaseNotes({
    version: "6.1.0",
    sections: [
      makeSectionNotes({
        section: "fixed",
        entries: [makeReleaseEntry({ summary: "x" })],
      }),
    ],
  });
  assert.deepEqual(
    validateNotes(noAdded).map((issue) => issue.code),
    ["release.notes.missing_added"],
  );
  assert.deepEqual(validateNotes(DEFAULT_NOTES), []);
});

test("notes: versions", () => {
  assert.deepEqual(parseVersion("6.1.2-rc.1"), [6, 1, 2, "rc.1"]);
  assert.throws(() => parseVersion("6.1"), /semantic version/);
  assert.equal(compareVersions("6.0.0", "6.0.0"), 0);
  assert.equal(compareVersions("6.1.0", "6.0.0"), 1);
  assert.equal(compareVersions("6.0.0", "6.0.1"), -1);
  assert.equal(compareVersions("6.0.0", "6.0.0-rc.1"), 1);
  assert.equal(compareVersions("6.0.0-rc.1", "6.0.0-rc.2"), -1);
  const releases = [
    makeReleaseNotes({
      version: "6.0.0",
      sections: [
        makeSectionNotes({
          section: "added",
          entries: [makeReleaseEntry({ summary: "x" })],
        }),
      ],
    }),
    makeReleaseNotes({
      version: "6.1.0",
      sections: [
        makeSectionNotes({
          section: "added",
          entries: [makeReleaseEntry({ summary: "x" })],
        }),
      ],
    }),
  ];
  assert.deepEqual(
    sortReleases(releases).map((entry) => entry.version),
    ["6.1.0", "6.0.0"],
  );
  assert.deepEqual(
    sortReleases(releases, false).map((entry) => entry.version),
    ["6.0.0", "6.1.0"],
  );
});

test("notes: grouping", () => {
  const notes = makeReleaseNotes({
    version: "6.1.0",
    sections: [
      makeSectionNotes({
        section: "added",
        entries: [
          makeReleaseEntry({ summary: "A", ticket: "RS-1" }),
          makeReleaseEntry({ summary: "B" }),
          makeReleaseEntry({ summary: "C", ticket: "RS-1" }),
        ],
      }),
    ],
  });
  const grouped = groupEntriesByTicket(notes);
  assert.deepEqual(
    grouped["RS-1"]?.map((entry) => entry.summary),
    ["A", "C"],
  );
  assert.equal(grouped[""]?.[0]?.summary, "B");
});

test("flags: buckets match the Python implementation", () => {
  assert.equal(BUCKET_COUNT, 100);
  assert.equal(rolloutBucket("release.tour", "user-42"), 72);
  assert.equal(rolloutBucket("release.skeletons", "user-42"), 70);
  assert.equal(rolloutBucket(" Release.Tour ", " user-42 "), 72);
  assert.ok(rolloutBucket("release.tour", "user-42") < BUCKET_COUNT);
  assert.throws(() => rolloutBucket("release.tour", " "), /subject/);
  assert.throws(() => rolloutBucket("..bad", "user-42"), /flag key/i);
});

test("flags: definitions", () => {
  const definition = makeFlagDefinition({ key: "release.tour" });
  assert.equal(definition.rollout, 0);
  assert.equal(rolloutRatio(definition), 0);
  assert.equal(withRollout(definition, 100).rollout, 100);
  assert.equal(allowSubject(definition, "u1").allowlist[0], "u1");
  assert.equal(denySubject(definition, "u2").denylist[0], "u2");
  assert.equal(archiveFlag(definition).archived, true);
  assert.deepEqual(flagFromWire(flagToWire(definition)), definition);
  assert.throws(
    () => makeFlagDefinition({ key: "x", allowlist: ["u"], denylist: ["u"] }),
    /both allowed and denied/,
  );
  assert.throws(
    () => makeFlagDefinition({ key: "x", rollout: 101 }),
    /rollout/,
  );
  assert.throws(
    () => makeFlagDefinition({ key: "1bad" }),
    /start with a letter/,
  );
});

test("flags: evaluation reasons", () => {
  const base = makeFlagDefinition({ key: "release.tour" });
  assert.equal(evaluateFlag(base, "u1").reason, FlagReasonEnum.DEFAULT);
  assert.equal(
    evaluateFlag({ ...base, defaultEnabled: true }, "u1").enabled,
    true,
  );
  assert.equal(
    evaluateFlag(archiveFlag(base), "u1").reason,
    FlagReasonEnum.DISABLED,
  );
  assert.equal(
    evaluateFlag(allowSubject(base, "u1"), "u1").reason,
    FlagReasonEnum.ALLOWLIST,
  );
  assert.equal(
    evaluateFlag(denySubject(base, "u2"), "u2").reason,
    FlagReasonEnum.DENYLIST,
  );
  assert.equal(
    evaluateFlag(withRollout(base, 100), "u1").reason,
    FlagReasonEnum.ROLLOUT_FULL,
  );
  const partial = withRollout(base, 50);
  const bucket = rolloutBucket(partial.key, "user-42");
  const evaluation = evaluateFlag(partial, "user-42");
  assert.equal(evaluation.bucket, bucket);
  assert.equal(
    evaluation.reason,
    bucket < 50
      ? FlagReasonEnum.ROLLOUT_INCLUDED
      : FlagReasonEnum.ROLLOUT_EXCLUDED,
  );
  assert.equal(evaluation.enabled, bucket < 50);
  assert.equal(
    flagExplanation(evaluation),
    flagReasonExplanation(evaluation.reason),
  );
  assert.deepEqual(evaluationRow(evaluateFlag(withRollout(base, 100), "u1")), [
    "release.tour",
    "on",
    "rollout_full",
  ]);
});

test("flags: sets", () => {
  const flags = defaultFlagSet();
  assert.equal(flags.definitions.length, DEFAULT_FLAGS.length);
  assert.deepEqual(flagSetKeys(flags), [...flagSetKeys(flags)].sort());
  assert.ok(getFlag(flags, "release.polish"));
  assert.equal(getFlag(flags, "missing"), null);
  assert.throws(() => requireFlag(flags, "missing"), FlagError);
  assert.equal(evaluateInSet(flags, "release.polish", "user-42").enabled, true);
  assert.equal(evaluateAll(flags, "user-42").length, DEFAULT_FLAGS.length);
  assert.ok(enabledKeys(flags, "user-42").includes("release.polish"));
  const added = withFlag(flags, makeFlagDefinition({ key: "extra.flag" }));
  assert.ok(flagSetKeys(added).includes("extra.flag"));
  assert.deepEqual(changedFlagKeys(flags, added), ["extra.flag"]);
  assert.equal(
    withoutFlag(added, "extra.flag").definitions.length,
    flags.definitions.length,
  );
  assert.throws(() => withoutFlag(flags, "missing"), FlagError);
  assert.deepEqual(validateFlagSet(flags), []);
  assert.deepEqual(validateFlagSet(makeFlagSet()), [
    {
      code: "release.flags.empty_set",
      message: "The flag set has no definitions",
      path: "flags",
    },
  ]);
  const distribution = bucketDistribution("release.tour", [
    "user-1",
    "user-2",
    "user-3",
  ]);
  assert.equal(
    Object.values(distribution).reduce((sum, count) => sum + count, 0),
    3,
  );
  assert.ok(rolloutShare("release.tour", ["user-1", "user-2"], 50) <= 1);
});

test("state: store actions", () => {
  resetStore();
  const initial = useReleasePolishStore.getState();
  assert.equal(initial.tab, ReleaseTab.ONBOARDING);
  assert.equal(initial.tours.length, DEFAULT_TOURS.length);
  assert.equal(selectedTour(initial)?.id, "first-run");
  assert.equal(currentStatus(initial), TourStatus.NOT_STARTED);
  assert.ok(selectedEmptyState(initial, EmptySurface.NOTES));
  assert.deepEqual(RELEASE_TABS, [
    "onboarding",
    "surfaces",
    "errors",
    "flags",
    "notes",
  ]);

  initial.setTab(ReleaseTab.ERRORS);
  assert.equal(useReleasePolishStore.getState().tab, "errors");
  initial.setErrorQuery("timeout");
  initial.setErrorDomain(ErrorDomain.NETWORK);
  const filtered = filteredErrors(
    useReleasePolishStore.getState().errors,
    useReleasePolishStore.getState().errorQuery,
    useReleasePolishStore.getState().errorDomain,
  );
  assert.deepEqual(
    filtered.map((entry) => entry.code),
    ["network.timeout"],
  );
  initial.clearErrorFilters();
  assert.equal(useReleasePolishStore.getState().errorQuery, "");

  initial.startTour("first-run");
  useReleasePolishStore.getState().completeStep("welcome");
  assert.deepEqual(
    progressFor(useReleasePolishStore.getState().progress, DEFAULT_TOURS[0])
      .completed,
    ["welcome"],
  );
  useReleasePolishStore.getState().skipTour();
  assert.equal(
    statusFor(useReleasePolishStore.getState().progress, DEFAULT_TOURS[0]),
    TourStatus.SKIPPED,
  );
  useReleasePolishStore.getState().resumeTour();
  assert.equal(
    statusFor(useReleasePolishStore.getState().progress, DEFAULT_TOURS[0]),
    TourStatus.IN_PROGRESS,
  );
  useReleasePolishStore.getState().resetTour();
  assert.equal(
    statusFor(useReleasePolishStore.getState().progress, DEFAULT_TOURS[0]),
    TourStatus.NOT_STARTED,
  );

  useReleasePolishStore.getState().setFlagSubject("user-42");
  const before = effectiveEvaluation(
    useReleasePolishStore.getState().flags,
    useReleasePolishStore.getState().overrides,
    "release.polish",
    "user-42",
  );
  assert.equal(before.enabled, true);
  useReleasePolishStore.getState().toggleFlagOverride("release.polish");
  const overridden = evaluationsFor(
    useReleasePolishStore.getState().flags,
    useReleasePolishStore.getState().overrides,
    "user-42",
  );
  assert.equal(
    overridden.find((entry) => entry.key === "release.polish")?.enabled,
    false,
  );
  useReleasePolishStore.getState().clearOverrides();
  assert.deepEqual(useReleasePolishStore.getState().overrides, {});

  const defaults = defaultReleaseState();
  assert.equal(
    activeTour(defaults.tours, defaults.activeTourId)?.id,
    "first-run",
  );
  assert.equal(progressFor({}, DEFAULT_TOURS[0]).completed.length, 0);
  assert.throws(
    () => effectiveEvaluation(makeFlagSet(), {}, "missing.flag", "user-42"),
    FlagError,
  );

  useReleasePolishStore.getState().setStatus("Saved", "success");
  assert.equal(useReleasePolishStore.getState().status.tone, "success");
  useReleasePolishStore.getState().replaceEmptyState(
    makeEmptyState({
      surface: "notes",
      title: "Replaced",
      message: "Replaced message",
      illustration: makeIllustration({ name: "box" }),
    }),
  );
  assert.equal(
    useReleasePolishStore.getState().emptyStates.get("notes")?.title,
    "Replaced",
  );
  useReleasePolishStore.getState().selectTour("power-user");
  assert.equal(
    selectedTour(useReleasePolishStore.getState())?.id,
    "power-user",
  );
  useReleasePolishStore.getState().selectTour("missing");
  assert.equal(
    selectedTour(useReleasePolishStore.getState())?.id,
    "power-user",
  );
  resetStore();
});

test("api: meta, envelopes and failures", () => {
  assert.deepEqual(makeMeta(), {
    requestId: "",
    page: 1,
    perPage: 50,
    total: 0,
    etag: "",
    version: API_VERSION,
  });
  assert.equal(parseMeta({ request_id: "rel-1", total: 3 }).requestId, "rel-1");
  assert.equal(parseMeta(undefined).page, 1);
  const envelope = makeEnvelope({ a: 1 });
  assert.equal(envelope.meta.total, 1);
  assert.ok(envelope.meta.etag.startsWith('W/"'));
  assert.equal(makeEnvelope({ a: 1 }).meta.etag, envelope.meta.etag);
  assert.equal(isEnvelope(envelope), true);
  assert.equal(isEnvelope({ data: 1 }), false);
  assert.deepEqual(
    envelopeFromBody<{ a: number }>(
      envelope as unknown as Record<string, unknown>,
    ),
    envelope,
  );
  assert.throws(() => envelopeFromBody({}), ReleaseClientError);

  const failure = failureReply("flags.unknown_flag", "Unknown", 422, {
    flag: "x",
  });
  assert.equal(isFailure(failure.body), true);
  const parsed = failureError(failure.body, failure.status);
  assert.equal(parsed.code, "flags.unknown_flag");
  assert.equal(parsed.status, 422);
  assert.equal(failureError({}, 500).code, "release.unknown");
  assert.deepEqual(RELEASE_ROUTE_LIST, [...RELEASE_ROUTE_LIST].sort());
  assert.ok(RELEASE_ROUTE_LIST.includes(RELEASE_ROUTES.HEALTH));
  assert.deepEqual(describeIssues([]), "No issues");
  assert.equal(
    describeIssues([validationIssue("invalid_value", "Bad", "x")]),
    "invalid_value at x",
  );
  type Issue = ValidationIssue;
  const issue: Issue = validationIssue("invalid_value", "Bad", "x");
  assert.equal(issue.code, "invalid_value");
});

test("api: client lifecycle", async () => {
  const requests: ReleaseRequest[] = [];
  const transport = memoryTransport((request) => {
    requests.push(request);
    if (request.route === RELEASE_ROUTES.HEALTH) {
      return okReply({ status: "ok" }, request.requestId);
    }
    if (request.route === RELEASE_ROUTES.ERROR_LOOKUP) {
      return failureReply("storage.missing", "Missing", 404);
    }
    return okReply({ route: request.route }, request.requestId);
  });
  const client = createReleaseClient(transport);
  assert.ok(client instanceof ReleaseClient);
  const health = await client.health();
  assert.deepEqual(health.data, { status: "ok" });
  assert.equal(health.meta.requestId, "rel-000001");
  await assert.rejects(
    () => client.lookupError("nope"),
    (error: unknown) => {
      assert.ok(error instanceof ReleaseClientError);
      assert.equal(error.code, "storage.missing");
      assert.equal(error.status, 404);
      return true;
    },
  );
  assert.equal(requests.length, 2);
  assert.equal(requests[0]?.requestId, "rel-000001");
  assert.equal(requests[1]?.requestId, "rel-000002");
  assert.equal(requests[1]?.payload.code, "nope");
  await client.measure("vault_read", 3, 1);
  assert.equal(requests[2]?.payload.ticks, 3);
  await client.compareBudgets(0.2);
  assert.equal(requests[3]?.payload.threshold, 0.2);
  assert.equal(client.nextRequestId(), "rel-000005");
});
