# v6 query language — frontend

This document describes the TypeScript/React half of the
`dev/v6-07-query-language` branch. The Python half lives in
`src/redscribe/v6/query_lang/` and is documented in
`query-language-backend.md`. Both halves share the same vocabulary: token
kinds, AST shapes, Kleene truth values, parse codes, wire field names and API
envelope conventions.

## Scope

The frontend half is additive. Every module lives under
`frontend/src/features/v6-query-language/`, with a single test entry point in
`frontend/scripts/v6-query-language.test.ts` and a suite manifest in
`frontend/scripts/test-suites/v6-07.json`. No shared file is modified: the
feature ships its own `query-language.css`, scoped to `.ql-*` selectors, and
consumers opt in by importing it.

The feature can tokenize, parse, evaluate, facet, cluster and suggest entirely
in the browser. `api.ts` additionally mirrors the loopback JSON API for when
the workbench talks to the Python service.

## Module map

### `types.ts`

The contract layer: constants (`MAX_QUERY_LENGTH`, `MAX_TERMS`,
`MAX_IN_VALUES`, `MAX_NAME_LENGTH`, `MAX_FACET_VALUES`, `MAX_SUGGESTIONS`,
`MAX_HISTORY`, `MAX_CLUSTERS`, `MAX_CLUSTER_SAMPLES`), the `Token`/`TokenKind`
pair, the AST node interfaces (`ComparisonNode`, `MembershipNode`,
`BooleanNode`, `NotNode` and the `QueryNode` union), `QueryDocument`,
`QueryStats`, `ParseError`, `QueryParseError`, `PARSE_CODES`, the `Truth`
string union with `truthFrom`/`truthNot`/`truthAnd`/`truthOr`/`truthMatches`,
result and aggregation shapes (`Match`, `EvaluationResult`, `Facet`,
`ClusterReport`), `Suggestion`, `FieldVocabulary`, `SavedSearch`,
`ValidationIssue` and the API envelope types.

Pure helpers include `isFieldName`, `isNumber`, `isScalar`, `isRecordValue`,
`formatScalar`, `canonicalJson`, `paginate`, `countNodes`, `nodeFields` and
`walkNode`.

### `tokenize.ts`

`tokenize(text)` scans identifiers (including `a.b-c` segments), quoted strings
with escapes, signed integers and decimals, booleans, comparison operators
(longest match first), `IN`, `AND`, `OR`, `NOT`, parentheses and commas. Every
token carries its start position and end offset. `scan(text)` wraps the scanner
without raising and returns `{ tokens, error }`.

### `parse.ts`

A recursive-descent parser over the token stream:

- `parseQuery(text)` returns a `QueryDocument` with expression, normalized
  text, term count, referenced fields, structural `stats` and the AST.
- `parseExpression(text)` returns only the AST root.
- `tryParse(text)` returns `{ ok, query, error }` instead of raising.
- `normalizeQuery(text)` returns the canonical rendering.
- `renderQuery(node)` re-emits canonical text with minimal parentheses.
- `queryStats(node)` counts terms, comparisons, memberships, boolean operators,
  negations and depth.

`AND` binds tighter than `OR`, `NOT` is right-associative, and same-operator
chains are flattened. Errors carry stable codes and character positions.

### `evaluate.ts`

The local evaluator mirrors the Python engine:

- `resolveField` prefers an exact key and then folds case.
- `scalarEqual` keeps booleans and numbers strictly typed; `compareValues`
  implements `=`, `!=`, case-insensitive `~`, and ordered comparisons that are
  `false` for incomparable types.
- `evaluateNode`, `matches` and `evaluate` implement Kleene logic with
  short-circuiting; missing or null fields are `unknown`.
- `facetMatches`/`facetRecords` aggregate per-field counts (count descending,
  then value), with `missing`, `distinct` and `total`, truncating values to a
  limit without changing `distinct`.
- `clusterMatches`/`clusterRecords` group by a field with sampled indices.
- `profileRecords` reports presence and scalar kinds; `matchingFieldValues`
  returns sorted distinct values.

Invalid records or fields raise `QueryEvaluationError`.

### `suggest.ts`

`splitPrefix` separates a committed `field:`/`field =` prefix from the value
part, `normalizeVocabulary` trims, dedupes and sorts vocabulary entries,
`scoreCandidate` ranks prefix (3), segment prefix (2) and contains (1), and
`suggestFromVocabulary` returns deterministic, capped suggestions whose
`insertText` completes a full comparison.

### `saved.ts`

Pure saved-search collection operations: `validateSavedSearch` returns
structured issues (name length, query syntax with position, pinned type),
`nextSavedId` allocates monotonic ids, `sortSavedSearches` orders pinned first
then folded name then id, `findSavedByName` is case-insensitive, and
`addSavedSearch`/`updateSavedSearch`/`deleteSavedSearch`/`pinSavedSearch`/
`upsertSavedSearch` are copy-on-write. Invalid operations raise
`SavedSearchError` with the underlying issues.

### `state.ts`

A pure `queryReducer` plus a Zustand store. The reducer owns query text, the
parsed document or parse error, records, the last result, facets, clusters,
selected facet values, suggestions and their active index, saved searches,
history and a status message. Actions cover text edits, running, facet toggles,
cluster fields, suggestion navigation/acceptance, saved-search apply/pin/delete
and hydration. History is bounded and de-duplicates consecutive entries. The
reducer is exported separately from `useQueryStore` so tests never render
React.

### `api.ts`

A transport-agnostic client. `QueryTransport` maps a `{ route, payload }`
request to an `ApiReply`; `createQueryClient(transport)` then returns a
`QueryClient` with one typed method per backend route. Decoders rebuild
documents, evaluation results, facets, clusters, suggestions and saved searches
from snake_case payloads, and `QueryApiError` carries the backend's status,
stable code, details and structured issues. `QUERY_ROUTES`, `requestId`,
`decodeMeta`, `unwrapReply` and `createMemoryTransport` are exported for
embedding.

### Components

- `QueryBar.tsx` — labelled combobox input with a suggestion listbox, live
  error alert, caret line and keyboard handling (arrows, Enter, Escape).
- `FacetRail.tsx` — per-field checkbox groups with counts, missing counts,
  truncation notices and per-field/all clearing.
- `ClusterList.tsx` — grouped matches as pressed-state buttons with sample
  indices.
- `SavedSearchChips.tsx` — apply, pin and delete affordances with pressed
  states and accessible labels.
- `QueryWorkbench.tsx` — composes the reducer, API client and presentational
  components; saving, pinning and deleting round-trip through the client.

## Invariants

1. Parsing, evaluation and aggregation are pure and deterministic; no module
   reads the clock or generates random ids.
2. Missing and null fields are `unknown`, never `false`, so negation is
   consistent with inequality.
3. Facet and cluster ordering is total: count descending, then canonical value
   ascending, so equal inputs always produce equal output.
4. Every error surface is structured: parse errors carry a code and position,
   API errors carry a code and details, saved-search errors carry issues.
5. The TypeScript engine agrees with the Python engine on canonical text
   (`formatScalar`), equality semantics and ordering rules.

## Usage

```tsx
import { QueryWorkbench } from "./features/v6-query-language/QueryWorkbench";
import { createQueryClient, createMemoryTransport } from "./features/v6-query-language/api";
import "./features/v6-query-language/query-language.css";

const client = createQueryClient(createMemoryTransport(handleRoute));

<QueryWorkbench
  client={client}
  records={records}
  vocabulary={{ severity: ["high", "low"], tag: ["web", "api"] }}
  initialText='severity = "high" AND score > 3'
/>;
```

## Verification

```bash
cd frontend
npm run typecheck
npm test
```
