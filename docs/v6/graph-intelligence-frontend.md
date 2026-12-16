# RedScribe v6 — Graph intelligence (frontend)

This document describes the TypeScript/React half of
`dev/v6-06-graph-intelligence`. It owns
`frontend/src/features/v6-graph-intelligence/`,
`frontend/scripts/v6-graph-intelligence.test.ts` and the suite manifest
`frontend/scripts/test-suites/v6-06.json`. It mirrors the Python package
`src/redscribe/v6/graph_intel/`.

## Design rules

- **Only existing dependencies.** React, react-dom, zustand and lucide-react
  are already in `frontend/package.json`; nothing new is added.
- **Pure logic first.** `types.ts`, `graph.ts`, `layout.ts` and the reducer in
  `state.ts` are framework-free and covered by the node:test suite. Components
  stay presentational.
- **Determinism.** Canonical JSON sorts keys, checksums are stable FNV-1a
  hashes, BFS breaks ties lexicographically and layouts order nodes by id.
- **Accessibility.** Every control is a labeled native input or a focusable
  SVG node with `role="button"`, `aria-pressed`, arrow-key navigation and a
  visible `:focus-visible` outline.
- **Own styles only.** All rules live in `graph-intelligence.css` under the
  `gi-` prefix with feature-scoped `--gi-*` variables. Shared files
  (`index.css`, `test.mjs`) are untouched.

## Module map

### types.ts

Constants and models shared by every module: `NodeKind`, `Relation`,
`Direction`, `LayoutDirection`, `GraphNode`, `GraphEdge`, `GraphDocument`,
`GraphFilter`, `ValidationIssue`/`ValidationReport`, `RankingEntry`,
`Component`, `Cycle`, `PathResult`, `GraphStats`, `LayoutOptions`, `LayoutNode`,
`LayoutEdge`, `GraphLayout`, `GraphAnalysis`, `KIND_META` and `RELATION_META`.

Helpers: parsing (`parseNodeKind`, `parseRelation`, `parseDirection`),
normalization (`normalizeTag`, `normalizeTags`, `makeNode`, `makeEdge`,
`makeDocument`), canonicalization (`canonicalJson`, `stableChecksum`,
`documentChecksum`), wire codecs (`nodeToWire`, `documentFromWire`, ...),
filter predicates (`nodeMatchesFilter`, `edgeMatchesFilter`,
`filterDescription`) and API metadata (`apiMetaFromWire`, `makeApiMeta`,
`isApiEnvelope`, `isApiFailure`).

### graph.ts

`buildIndex` validates a document and returns `GraphIndex` with `nodeMap`,
sorted `outgoing`/`incoming` adjacency and canonical nodes/edges. Algorithms:

- `neighborsOf`, `degreeOf`, `degreeTable`, `edgesBetween`, `pathWeight`
- `shortestPath` (BFS + lexicographic tie-break), `reachable`
- `weakComponents`, `strongComponents` (iterative Tarjan), `isDag`,
  `topologicalOrder`, `condensation`
- `findCycles` (bounded elementary cycles), `pageRank`, `ranking`,
  `graphStats`, `analyzeGraph`
- `filterGraph` (prunes nodes that lose every edge when edge constraints are
  active), `subgraph`
- `validateGraph` with the same codes as the Python validator,
  `ensureValid`
- Immutable edits: `withNode`, `withoutNode`, `withEdge`, `withoutEdge`

### layout.ts

`layoutGraph(index, options)` computes SCC levels, groups nodes per level,
orders each group by id, centers groups against the widest level and emits
integer coordinates plus SVG edge endpoints. `normalizeLayoutOptions`
validates geometry; `nodeAt`, `nodesAtLevel`, `layoutChecksum` and
`nextNodeId` support the canvas and keyboard navigation.

### state.ts

`GraphWorkbenchCore` holds the graph, filter, selection, hover, direction,
revision and undo/redo stacks. `applyGraphAction` is a pure reducer over
`GraphWorkbenchAction` (graph mutations, filter changes, selection cycling,
history). `createGraphWorkbenchStore` wraps it in a zustand vanilla store, and
selectors (`selectIndex`, `selectFilteredDocument`, `selectLayout`,
`selectSelectedNode`, `selectVisibleIds`) derive memoizable views. Graph
mutations are undoable and capped at `MAX_HISTORY`; selection and filter
changes are not.

### api.ts

`GraphClient` posts JSON to the loopback API through an injectable
`Transport`, generates monotonic request ids (`web-000001`), unwraps success
envelopes and maps failures to `GraphClientError(code, message, status,
details)`. Route constants mirror the backend (`graph.*`). Decoders convert
snake_case wire payloads (path results, components, cycles, ranking, stats,
analysis, layout, neighbors, validation reports) into the camelCase models.

### Components

- `GraphCanvas.tsx` renders the layout as SVG: relation-styled edges with
  arrow markers and weights, kind-styled nodes, self-loop paths, hover/focus
  states and roving arrow-key navigation across nodes.
- `FilterRail.tsx` provides kind and relation checkbox chips with counts, a
  minimum-weight range, tag and search inputs, a reset button and a summary.
- `NodeInspector.tsx` shows the selected node's identity, tags, degree,
  rank/influence and incident edges with jump-to-neighbor buttons.
- `Legend.tsx` maps kinds and relations to their glyphs and line styles.
- `GraphWorkbench.tsx` composes everything around a per-instance zustand
  store, memoizes index/filter/layout/stats/ranking and exposes undo, redo and
  a direction toggle.

### Tests

`frontend/scripts/v6-graph-intelligence.test.ts` is a node:test suite over the
pure modules: model parsing and wire round-trips, every algorithm (paths,
cycles, components, condensation, ranking, stats, filtering, subgraph,
validation), layout determinism and options, the reducer and store, and the
API client with a stub transport. It is registered through
`frontend/scripts/test-suites/v6-06.json`, which `test.mjs` already reads.

## Invariants

1. Documents are canonically ordered, so checksums do not depend on input
   order.
2. `buildIndex` rejects duplicate ids and dangling edges before any traversal.
3. Shortest paths minimize hops first and the node tuple second.
4. Cycles are reported once, rotated to their smallest node.
5. PageRank scores sum to one and ranking is a total order (influence,
   weighted degree, degree, id).
6. Layout levels come from the SCC condensation, so cycles share a layer.
7. The store is per workbench instance; two instances never share history.
8. Edge colors and node colors are CSS variables, never inline hex values.

## Usage

```tsx
import { GraphWorkbench } from "./features/v6-graph-intelligence";
import { makeDocument, makeEdge, makeNode } from "./features/v6-graph-intelligence";

const graph = makeDocument({
  id: "eng-1",
  title: "Engagement graph",
  nodes: [makeNode({ id: "host-a", kind: "host" }), makeNode({ id: "cred-b" })],
  edges: [makeEdge({ source: "host-a", target: "cred-b", relation: "owns" })],
});

export function GraphPage(): JSX.Element {
  return <GraphWorkbench graph={graph} />;
}
```

## Verification

From `frontend/`:

```bash
npm run typecheck
npm test
node node_modules/prettier/bin/prettier.cjs --check \
  src/features/v6-graph-intelligence scripts/v6-graph-intelligence.test.ts
```
