export { HarnessPanel } from "./HarnessPanel";
export { StatsBar } from "./StatsBar";
export type { StatsBarProps } from "./StatsBar";
export { SuiteTree } from "./SuiteTree";
export type { SuiteTreeProps } from "./SuiteTree";
export { ResultExplorer } from "./ResultExplorer";
export type { ResultExplorerProps } from "./ResultExplorer";
export { FailureDiffViewer } from "./FailureDiffViewer";
export type { FailureDiffViewerProps } from "./FailureDiffViewer";

export {
  HARNESS_ROUTES,
  ROUTE_SUMMARIES,
  RouteError,
  combinedReport,
  combinedSummary,
  createDemoHarnessEngine,
  createHarnessEngine,
  describeEngine,
  describeReply,
  dispatchAll,
  dispatchMany,
  dispatchRoute,
  engineChecksum,
  engineRunList,
  engineRunNames,
  engineRoutes,
  engineSeed,
  engineSuites,
  engineWithRuns,
  errorReply,
  goldenEntriesOf,
  latestRun,
  nextRunSequence,
  propertyRunFrom,
  registerFixtureSpec,
  registerPropertySpec,
  registerSuiteSpec,
  registerTarget,
  replyData,
  replyError,
  replyEtag,
  replyOk,
  replyRequestId,
  replyToWire,
  reportText,
  requestIdFor,
  runAllSuites,
  runAllSuitesReport,
  successReply,
  suiteRunFrom,
  totalRunTicks,
} from "./api";
export type {
  ApiEnvelope,
  ApiErrorBody,
  ApiMeta,
  HarnessEngineState,
  HarnessReply,
} from "./api";

export {
  FixtureFactory,
  FIXTURE_DEFAULTS,
  buildFixtures,
  fixtureById,
  fixtureCanonical,
  fixtureChecksum,
  fixtureDefaults,
  fixtureEnd,
  fixtureIds,
  fixtureKindNames,
  fixtureToWire,
  fixturesByKind,
  makeFixtureSpec,
  overridesFor,
  recordToWire,
  validateFixtureSpec,
  withField,
} from "./fixtures";
export type {
  FixtureRecord,
  FixtureSet,
  FixtureSpec,
  PinnedOverride,
} from "./fixtures";

export {
  approveGolden,
  checkGolden,
  checkGoldenText,
  emptyGoldenState,
  goldenChecksum,
  goldenEntries,
  goldenMode,
  goldenOk,
  goldenSummary,
  pendingGolden,
  rejectGolden,
  staleGolden,
  updateGolden,
} from "./golden";
export type { GoldenMode, GoldenState } from "./golden";

export {
  approveAllSnapshots,
  approveSnapshot,
  assertSnapshot,
  assertSnapshotText,
  emptySnapshotState,
  pendingSnapshots,
  rejectSnapshot,
  snapshotOk,
  snapshotSummary,
  staleSnapshots,
} from "./snapshots";
export type { SnapshotState } from "./snapshots";

export {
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
  DISCARD,
} from "./property";
export type {
  ChoiceSpec,
  ConstantSpec,
  Counterexample,
  GeneratorSpec,
  IntRangeSpec,
  ListSpec,
  MappingSpec,
  PredicateResult,
  PropertyOutcome,
  PropertyPredicate,
  PropertySpec,
  PropertyStats,
  PrngState,
  ShrinkStep,
  TextSpec,
} from "./property";

export {
  makeCaseSpec,
  makeSuiteSpec,
  normalizeRunRecord,
  propertyOutcomeFor,
  runAll,
  runOk,
  runStatus,
  runSuite,
  runTicks,
  runsSummary,
  suiteDeclaredTicks,
} from "./runner";
export type {
  CaseSpec,
  HarnessRun,
  PropertyTargetFn,
  RunRecord,
  RunnerContext,
  SuiteSpec,
  TargetFn,
} from "./runner";

export {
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
} from "./coverage";
export type { CoverageBudget, CoverageShare, ModuleLines } from "./coverage";

export {
  emptyReport,
  erroredCase,
  failedCase,
  failureLine,
  failureLines,
  failingCaseIds,
  passPercent,
  renderReport,
  renderReportJson,
  renderReportMarkdown,
  renderReportText,
  summaryBadge,
} from "./report";
export type { CaseInput } from "./report";

export {
  STATUS_FILTERS,
  casesForRun,
  filterCases,
  filterLabel,
  nextSelection,
  selectCaseResult,
  selectReport,
  selectVisibleCases,
  useHarnessStore,
} from "./state";
export type { HarnessUiState, StatusFilter, StatusMessage } from "./state";

export * from "./types";
