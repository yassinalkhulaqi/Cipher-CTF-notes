/** Public surface of the v6 search index console feature. */

export * from "./types";

export {
  DEFAULT_STOP_WORDS,
  analyzeTerms,
  analyzeTokens,
  prefixOf,
  splitIdentifier,
  stem,
  termFrequencies,
  termPositions,
  termSet,
  tokenize,
  type AnalyzedToken,
  type AnalyzerOptions,
} from "./analyzer";

export {
  ClauseKind,
  LexemeKind,
  draftIssuesToMessages,
  lexQuery,
  normalizeField,
  parseQueryDraft,
  querySummary,
  serializeClause,
  serializeClauses,
  withField,
  withNegated,
  withoutClause,
  type QueryClause,
  type QueryDraft,
  type QueryIssue,
  type QueryLexeme,
  type QuerySummary,
} from "./query";

export {
  highlightTerms,
  segmentsForTerms,
  snippetPlainText,
  snippetSegments,
  snippetTerms,
  spanAtOffset,
  spanCoverage,
} from "./highlight";

export {
  appendFacetQuery,
  availableFacetValues,
  facetSelectionToQuery,
  facetShare,
  filterHits,
  groupFacets,
  isFacetSelected,
  pruneFacetSelection,
  selectedValues,
  type FacetGroup,
} from "./facets";

export {
  groupHits,
  hitKey,
  hitMatchesField,
  nextSelectedId,
  paginate,
  rankedHits,
  scoreShare,
  summarizeResult,
  topMatchedTerms,
  type HitGroup,
  type RankedHit,
  type ResultSummary,
} from "./results";

export {
  checksumMatches,
  facetDistribution,
  postingsPerTerm,
  shortChecksum,
  statsFootnote,
  statsHealth,
  statsRows,
  tokensPerDocument,
  vocabularyRatio,
  type StatsHealth,
  type StatsRow,
} from "./stats";

export {
  SearchClient,
  SearchClientError,
  SearchRoute,
  SEARCH_ROUTES,
  apiMetaFromWire,
  apiMetaToWire,
  documentFromWire,
  documentInputToWire,
  facetFromWire,
  hitFromWire,
  parseEnvelope,
  parseFailure,
  queryOptionsToWire,
  rankingFromWire,
  rankingToWire,
  resultFromWire,
  snippetFromWire,
  statsFromWire,
  suggestionFromWire,
  validationIssueFromWire,
  type DocumentInput,
  type DocumentListResult,
  type FacetReply,
  type QueryOptions,
  type RestoreReceipt,
  type SearchClientOptions,
  type SearchHealth,
  type SnapshotPayload,
  type SuggestReply,
  type Transport,
  type ValidateReply,
} from "./api";

export {
  MAX_HISTORY,
  applySearchAction,
  createSearchConsoleStore,
  initialSearchCore,
  selectActiveFacetCount,
  selectHasResults,
  selectPage,
  selectSelectedHit,
  selectVisibleHits,
  type SearchConsoleAction,
  type SearchConsoleCore,
  type SearchConsoleStore,
} from "./state";

export { HighlightedText, type HighlightedTextProps } from "./HighlightedText";
export { SearchConsole, type SearchConsoleProps } from "./SearchConsole";
export { ResultList, type ResultListProps } from "./ResultList";
export { FacetSidebar, type FacetSidebarProps } from "./FacetSidebar";
export { StatsPanel, type StatsPanelProps } from "./StatsPanel";
export {
  SearchIndexWorkbench,
  type SearchIndexWorkbenchProps,
} from "./SearchIndexWorkbench";
