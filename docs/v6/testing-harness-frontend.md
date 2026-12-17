# RedScribe v6 — testing-harness frontend

This document describes the TypeScript/React half of the
`dev/v6-23-testing-harness` branch. The Python half lives in
`src/redscribe/v6/harness/` and is documented in
`testing-harness-backend.md`. Both halves share the same vocabulary:
deterministic generators, shrinking, fixtures, golden files, snapshot
approvals, reports and coverage budgets.

## Scope

The frontend half is additive. Every module lives under
`frontend/src/features/v6-testing-harness/`, with one test entry point in
`frontend/scripts/v6-testing-harness.test.ts` and a suite manifest in
`frontend/scripts/test-suites/v6-23.json`. The stylesheet
`testing-harness.css` is self-contained and consumes the existing `--v6-*`
token names with fallbacks; no shared file is edited.

Dependencies are limited to what `frontend/package.json` already provides:
React, Zustand and lucide-react icons.

## Module map

### `types.ts`

The shared vocabulary and pure helpers with no imports:

- Closed value sets as `as const` objects with string-union types:
  `CaseStatus`, `CaseKind`, `GoldenStatus`, `ApprovalStatus`, `ReportFormat`,
  `GeneratorKind` and `FixtureKind`, plus their parsed arrays and
  `parse*`/`is*` helpers.
- `JsonValue`/`JsonRecord`, canonical serialization (`jsonNormalize`,
  `canonicalJson`), FNV-1a checksums (`stableChecksum`, `textChecksum`) and
  relative path normalization/validation.
- `ValidationIssue` helpers (`validationIssue`, `formatIssue`, `issuesAt`,
  `firstIssue`, `issueCodes`).
- Diff model: `DiffLine`, `GoldenDiff`, the LCS-based `diffLines`, `renderDiff`
  and `diffLineKind`.
- Result models: `GoldenEntry`, `GoldenResult`, `SnapshotApproval`,
  `TestFailure`, `CaseResult`, `SuiteResult`, `ReportSummary`, `TestReport`,
  their constructors (`makeFailure`, `makeCaseResult`, `makeSuiteResult`,
  `makeReport`), aggregations (`suiteTicks`, `suiteCounts`, `suiteStatus`,
  `summarizeReport`, `reportFailures`, `findCase`, `findSuite`,
  `mergeReports`) and the wire projection `reportToWire`.

### `property.ts`

The deterministic PRNG and property engine:

- `PrngState` is a splitmix64 seed (`bigint`) plus a counter. `prng`,
  `nextU64`, `nextBelow`, `nextInt`, `choice`, `shuffle`, `fork` and
  `formatPrng` mirror the Python implementation exactly, so the same seed
  yields the same sequence in both languages for the same draw order.
- Generator specs form a discriminated union: `IntRangeSpec`, `TextSpec`,
  `ListSpec`, `ChoiceSpec`, `MappingSpec`, `ConstantSpec`. Constructors are
  `intRange`, `textGen`, `listGen`, `choiceGen`, `mappingGen`, `constantGen`.
  `generateValue`, `shrinkCandidates`, `generatorDepth`, `describeGenerator`,
  `parseGenerator`, `generatorToWire`, `validateGenerator` and
  `validateGeneratorSet` complete the surface.
- `makePropertySpec` validates a property definition.
  `runProperty(spec, predicate)` draws bounded examples, evaluates the
  predicate (`false` or a thrown error fails, `DISCARD` skips), greedily
  shrinks the first failure and returns a `PropertyOutcome` with
  `PropertyStats`, a minimal `Counterexample` and a capped trace.

### `fixtures.ts`

Declarative fixture specs with deterministic sequence ids. Per-kind defaults
live in `FIXTURE_DEFAULTS`; `makeFixtureSpec` validates ranges and pinned
overrides; `buildFixtures` merges defaults, template, shared overrides and
pinned overrides; `fixtureIds`, `fixtureEnd`, `overridesFor`, `fixtureById`,
`fixturesByKind`, `withField`, `fixtureChecksum` and `fixtureToWire` expose the
result. `FixtureFactory` adds a spec registry and per-kind counters for
`buildOne`, and `validateFixtureSpec` reports structured issues.

### `golden.ts`

`GoldenState` holds a mode plus approved and received text mappings.
`checkGolden`/`checkGoldenText` always record received content and either
compare (never mutating the baseline) or write through in `update` mode;
`updateGolden`, `approveGolden`, `rejectGolden`, `pendingGolden`,
`staleGolden`, `goldenEntries`, `goldenChecksum` and `goldenSummary` complete
the manager.

### `snapshots.ts`

`SnapshotState` holds approved and received mappings.
`assertSnapshot`/`assertSnapshotText` record received content and return an
`ApprovalStatus` of `approved`, `received` or `missing` with a diff when it
changed. `approveSnapshot`, `approveAllSnapshots`, `rejectSnapshot`,
`pendingSnapshots` and `staleSnapshots` manage the baselines.

### `report.ts`

Renderers and presentation helpers built on the report models:
`renderReportText`, `renderReportJson`, `renderReportMarkdown` and the
`renderReport` dispatcher, plus `failureLine`, `failureLines`,
`failingCaseIds`, `summaryBadge`, `passPercent`, `emptyReport`, `failedCase`
and `erroredCase`.

### `coverage.ts`

The coverage budget calculator: `ModuleLines`, `CoverageShare`,
`CoverageBudget`, constructors and metrics (`makeModuleLines`,
`makeCoverageBudget`, `moduleRatio`, `moduleUncovered`, `budgetTotal`,
`budgetCovered`, `budgetRatio`, `budgetRemaining`, `budgetOver`,
`budgetMeetsFloor`), `coverageShares` (sorted by descending share),
`coverageViolations`, `rankedModules`, `withModule`, `budgetSummary` and
`validateCoverageBudget`.

### `runner.ts`

`CaseSpec`/`SuiteSpec` declarations with `makeCaseSpec`/`makeSuiteSpec`, a
`RunnerContext` holding targets, a `FixtureFactory` and property specs, and
`runSuite`/`runAll` which execute cases in declaration order. Assertion cases
support an expected canonical output, fixture cases run over every record, and
property cases surface counterexamples. `runStatus`, `runOk`, `runTicks`,
`failingRecords`, `runsSummary` and `suiteDeclaredTicks` summarize outcomes.

### `api.ts`

A local, transport-free engine that mirrors the backend routes.
`HarnessEngineState` holds specs, targets, runs, golden and snapshot state,
request and run counters. `dispatchRoute(state, route, payload)` returns the
next state and a `HarnessReply` envelope; `successReply`/`errorReply`,
`replyData`/`replyError`/`replyOk`, `replyRequestId`/`replyEtag` and
`describeReply` are the helpers. `createHarnessEngine` starts empty and
`createDemoHarnessEngine` registers demo fixtures, properties, suites and
targets and records two runs. Routes are listed in `HARNESS_ROUTES` with
summaries in `ROUTE_SUMMARIES`.

### `state.ts`

The Zustand store `useHarnessStore` holds the engine, the selected suite and
case, the status filter, the report format and a sequenced status message.
Actions dispatch engine routes (`runSuite`, `runAll`, `approveSnapshot`,
`updateGolden`, `checkGolden`) and update the selection to the first failing
case. Pure selectors (`filterCases`, `nextSelection`, `casesForRun`,
`filterLabel`, `STATUS_FILTERS`) are exported for tests and components.

### Components and stylesheet

- `HarnessPanel.tsx` — the layout: header with live status, `StatsBar`,
  toolbar (run suite, run all, reset, report format), the three-column body and
  the report preview.
- `StatsBar.tsx` — case counters plus a `progressbar` with `aria-valuenow`.
- `SuiteTree.tsx` — `role="tree"` with `treeitem` entries, roving `tabIndex`,
  arrow/Home/End keyboard navigation and per-suite last status badges.
- `ResultExplorer.tsx` — a status `radiogroup` filter and a `listbox` of case
  results with arrow/Home/End navigation and per-case ticks and messages.
- `FailureDiffViewer.tsx` — expected/actual values and a line diff with
  screen-reader labels for each changed line.
- `testing-harness.css` — the `.v6h-*` styles, focus-visible outlines and a
  reduced-motion override.

All components use semantic headings, labelled controls, roles and keyboard
handlers; nothing relies on color alone.

## Invariants

1. No module reads the clock or `Math.random`; seeds and counters are explicit.
2. State transitions return new objects; inputs are never mutated.
3. The same seed and draw order reproduce the same generator values as the
   Python implementation.
4. Shrinking only proposes values produced by the generator's own `shrink`
   candidates, and each accepted candidate strictly simplifies the input.
5. Golden comparisons in `compare` mode never mutate the approved baseline.
6. A run's records preserve the suite's declaration order with 1-based
   sequences.

## Usage

```ts
import {
  CaseSpec,
  HarnessPanel,
  createDemoHarnessEngine,
  dispatchRoute,
  intRange,
  makePropertySpec,
  runProperty,
  useHarnessStore,
} from "./features/v6-testing-harness";

// Pure property run with shrinking.
const outcome = runProperty(
  makePropertySpec({
    name: "sum.bounded",
    target: "sum",
    generators: { left: intRange(0, 12), right: intRange(0, 12) },
    maxExamples: 25,
  }),
  (params) => Number(params.left) + Number(params.right) <= 8,
);
console.log(outcome.counterexample?.params); // minimal failing input

// Engine dispatch without a transport.
const state = createDemoHarnessEngine();
const next = dispatchRoute(state, "suite.run", { id: "demo.smoke" });

// React surface.
function App() {
  return <HarnessPanel />;
}
```

## Testing

The node:test suite covers the pure logic: PRNG replay and bounds, generator
draws and shrinking, property outcomes, fixture building, golden and snapshot
state transitions, renderers, coverage budgets, the runner, and engine route
dispatch.

```bash
cd frontend
npm run typecheck
npm test
```
