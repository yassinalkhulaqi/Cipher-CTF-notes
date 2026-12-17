# RedScribe v6 — Search index (frontend)

This document describes the TypeScript half of `dev/v6-13-search-index`. It
owns `frontend/src/features/v6-search-index/`, the node:test suite
`frontend/scripts/v6-search-index.test.ts` and the suite manifest
`frontend/scripts/test-suites/v6-13.json`. The Python half lives in
`src/redscribe/v6/search/` and is documented in `search-index-backend.md`.

## Design rules

- **Mirror the backend.** Field names are the same in camelCase, the analyzer
  rules are identical, and facet/ranking vocabulary matches the Python enums.
  A reply decoded here renders without a second interpretation layer.
- **Pure logic first.** Every module except the React components exports pure
  functions and is exercised directly under node:test. The reducer is a plain
  function; zustand only wraps it.
- **Safe highlighting.** The client never builds HTML. Backend ranges become
  merged spans, spans become segments, and segments become React text nodes.
- **Accessible by construction.** Inputs are labelled, lists use the listbox
  or list patterns, toggles use `aria-pressed`, status text uses
  `role="status"`/`aria-live`, and every interactive element keeps a visible
  focus ring.
- **No new dependencies.** React, zustand and lucide-react are already in
  `package.json`; this feature imports only React and zustand.

## Module map

### types.ts

Constants (`DEFAULT_LIMIT`, `MAX_LIMIT`, `PAGE_SIZE`, reserved field names,
facet and ranking enums, `SearchStatus`, `GroupBy`) and wire models
(`SearchHit`, `Facet`, `SearchResult`, `IndexStats`, `SearchDocument`,
`RankingConfig`, `FacetSelection`, `TextSegment`, `Page<T>`). Helpers:

- `canonicalJson` (sorted keys, compact separators) and `stableChecksum`
  (FNV-1a) with `documentChecksum`.
- `clamp`, `clampLimit`, `clampSnippetLength`, `formatCount`, `formatScore`,
  `formatPercent`, `formatBytes`, `truncatedId`.
- `mergeSpans` and `spanSegments`: clip, merge and split ranges into plain and
  highlighted text segments.
- Facet selection: `emptyFacetSelection`, `normalizeFacetSelection`,
  `toggleFacetSelection`, `clearFacetSelection`, `facetSelectionCount`,
  `facetSelectionIsEmpty`, `facetSelectionKey`, `sortFacetValues`,
  `topFacetValues`.
- Enum parsing (`parseFacetKind`, `parseRankingMode`, `isFacetKind`,
  `isRankingMode`) and display labels.

### analyzer.ts

The browser-side copy of the Python analyzer: `DEFAULT_STOP_WORDS`,
`tokenize` (identifier and camel splitting with offsets), `splitIdentifier`,
`stem`, `analyzeTokens`, `analyzeTerms`, `termSet`, `prefixOf`,
`termFrequencies` and `termPositions`. The console uses it to preview query
terms and to highlight terms in titles and tags; it never indexes documents
locally.

### query.ts

The editable query model. `lexQuery` produces words, phrases, parentheses and
operators. `parseQueryDraft` flattens the text into `QueryClause` values
(`kind`, `text`, `field`, `negated`, `position`) and collects
`QueryIssue` values for dangling fields/negations and unbalanced parentheses
instead of throwing. `serializeClause`/`serializeClauses` render the draft
back into the canonical text accepted by the Python parser.
`withNegated`, `withField` and `withoutClause` are immutable edits used by the
chip editor. `querySummary` reports terms, phrases, prefixes, fields, negated
count and clause count. `normalizeField` maps the `tag`/`text` aliases.

### highlight.ts

`highlightTerms(text, terms)` re-analyzes short strings and returns merged
ranges. `segmentsForTerms` composes the two. `snippetSegments` converts a
backend snippet into segments. `spanCoverage`, `spanAtOffset`,
`snippetPlainText` (adds ellipses for truncated snippets) and `snippetTerms`
support measurement and rendering.

### facets.ts

`groupFacets` orders facet groups by kind and computes bucket totals.
`selectedValues`, `isFacetSelected`, `availableFacetValues` and
`pruneFacetSelection` keep the sidebar consistent when a new result arrives.
`facetSelectionToQuery`/`appendFacetQuery` render tag selections as query
text (field selections are applied client-side because a field-name facet has
no term to search for). `filterHits` applies both selections to a hit list and
`facetShare` computes bar widths.

### results.ts

Pagination (`paginate` clamps the page and reports `pageCount`, `hasNext`,
`hasPrevious`), score comparison (`scoreShare`, `rankedHits` with rank and gap
to the previous row), `summarizeResult`, `groupHits` (by tag or field with a
deterministic sort), keyboard selection (`nextSelectedId` with wraparound),
`topMatchedTerms`, `hitKey` and `hitMatchesField`.

### stats.ts

Formatting for the statistics panel: `statsRows` (seven labelled counters),
`statsHealth`, `postingsPerTerm`, `tokensPerDocument`, `vocabularyRatio`,
`facetDistribution`, `shortChecksum`, `checksumMatches` and `statsFootnote`.
The panel, tests and docs share these labels.

### api.ts

`SearchRoute`/`SEARCH_ROUTES`, the `Transport` contract and `SearchClient`.
The client generates monotonic request ids (`web-000001`), builds `Request`
objects, unwraps envelopes and decodes snake_case wire payloads with
`hitFromWire`, `facetFromWire`, `resultFromWire`, `statsFromWire`,
`documentFromWire`, `suggestionFromWire`, `snippetFromWire` and
`validationIssueFromWire`. `parseEnvelope`/`parseFailure` validate replies and
`SearchClientError` carries `code`, `status` and `details`. Methods cover every
route: `health`, `addDocument`, `updateDocument`, `removeDocument`,
`getDocument`, `listDocuments`, `query`, `suggest`, `stats`, `facets`,
`snapshot`, `restore` and `validate`.

### state.ts

`SearchConsoleCore` holds query, submitted text, status, result, stats,
facet selection, selection, paging, grouping, limit, snippet length, ranking,
history, error and a local revision. `applySearchAction` is the pure reducer:

- `query/set`, `query/submit` (deduplicates and bounds history, resets the
  page, enters `loading`), `query/clear` (keeps stats, history and settings).
- `results/loading`, `results/success` (prunes vanished facet selections and
  keeps a surviving selection), `results/error`.
- `stats/success`, `facet/toggle`, `facet/clear`.
- `selection/set`, `selection/move` (wraparound over visible hits).
- `page/set`, `page/size`, `group/set`, `limit/set`, `snippet/set`,
  `ranking/set`, `history/recall`, `history/clear`.

`createSearchConsoleStore` wraps it with zustand. Selectors: `selectVisibleHits`
(facet-filtered), `selectPage`, `selectSelectedHit`, `selectActiveFacetCount`
and `selectHasResults`.

### Components

- `SearchConsole`: labelled search input in a `role="search"` form, submit
  and clear buttons, live clause summary, structural issue alert, active
  facet chips, suggestion listbox and history chips. ArrowUp/ArrowDown recall
  history when the field is empty; Escape clears.
- `ResultList`: `role="listbox"` of ranked hits with rank, title, score, gap
  to the previous row, safe snippet, id/revision, tag and field chips and a
  score meter. ArrowUp/ArrowDown/Home/End move the selection; Enter opens.
- `FacetSidebar`: labelled groups of pressed-state facet buttons with counts
  and share bars, per-group and global clear actions.
- `StatsPanel`: definition-list grid of counters, ratio summary, checksum with
  optional verification badge and per-facet top values.
- `HighlightedText`: renders ranges as `<mark>` around plain text.
- `SearchIndexWorkbench`: composes everything around one store. With a
  `SearchClient` it runs queries and loads stats; without one it still
  supports facet filtering, grouping and keyboard navigation over a supplied
  result. It shows the effective query when facet selections extend the
  submitted text.

### search-index.css

Scoped `.si-*` styles: a three-column workbench that collapses at 1180px and
980px, focus-visible rings, reduced-motion and forced-colors handling.

## Data flow

```
SearchConsole --(query/submit)--> state reducer
      |                               |
      |                        SearchClient (optional)
      |                               |
      v                               v
ResultList <--(results/success)-- API envelope
      |
FacetSidebar --(facet/toggle)--> selection --> filterHits --> visible hits
      |
StatsPanel <--(stats/success)--- SearchClient.stats()
```

## Testing

`frontend/scripts/v6-search-index.test.ts` is registered in
`scripts/test-suites/v6-13.json` and covers the type helpers, analyzer,
query draft, highlights, facets, results, stats, reducer, selectors and the
API client with an injected transport. It has no DOM dependency, so it runs
under plain node:test bundled by esbuild:

```
cd frontend && npm test
```

## Usage

```tsx
import {
  SearchClient,
  SearchIndexWorkbench,
} from "./features/v6-search-index";

const client = new SearchClient({ baseUrl: "http://127.0.0.1:8765/v6" });

export function SearchPage(): JSX.Element {
  return (
    <SearchIndexWorkbench
      client={client}
      initialQuery="web AND title:sql"
      onOpen={(hit) => console.log("open", hit.docId)}
    />
  );
}
```

Remember to import `search-index.css` from the shell that mounts the
workbench; the shared stylesheet is owned by another module.
