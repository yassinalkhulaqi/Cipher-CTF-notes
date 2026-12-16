# RedScribe v6 — Graph intelligence (backend)

This document describes the Python half of `dev/v6-06-graph-intelligence`. It
owns the package `src/redscribe/v6/graph_intel/` and the test package
`tests/v6_graph_intel/`. The TypeScript client in
`frontend/src/features/v6-graph-intelligence/` mirrors these models and
algorithms.

## Design rules

- **Determinism first.** No wall-clock values, no random identifiers, no
  unordered iteration in any result. Nodes are visited in identifier order,
  equal-length paths are compared as node tuples, PageRank runs a fixed number
  of iterations, and JSON is always encoded with sorted keys and compact
  separators.
- **Frozen slotted models.** Every value object is a `@dataclass(frozen=True,
  slots=True)` with validation in `__post_init__`. Queries return tuples, not
  live views.
- **Structured validation.** Validators never raise from deep helpers; they
  accumulate `ValidationIssue` values with stable codes and dotted paths.
  Warning codes are prefixed with `warning.` so callers can separate advisory
  findings from hard failures.
- **Stdlib only.** `json`, `math`, `re`, `hashlib`, `heapq` and dataclasses are
  the entire dependency surface. No network, no external assets, no telemetry.

## Module map

### types.py

Vocabulary and immutable models:

- `NodeKind`: `host`, `user`, `service`, `domain`, `credential`,
  `vulnerability`, `file`, `process`, `network`, `organization`, `other`.
- `Relation`: `relates`, `contains`, `connects`, `authenticates`, `owns`,
  `exposes`, `runs`, `depends_on`, `communicates`, `trusts`, `derives`,
  `mentions`. Parsing normalizes case, spaces, hyphens and repeated
  underscores.
- `GraphNode(id, kind, label, tags)`: labels default to the id and tags are
  normalized to sorted lowercase tokens.
- `GraphEdge(source, target, relation, weight)`: weights must be finite and
  non-negative; `key` is the `(source, target, relation)` identity.
- `GraphFilter(kinds, relations, min_weight, tags, query)`: an immutable
  predicate with `matches_node`, `matches_edge` and `describe`.
- `GraphDocument(id, title, nodes, edges, tags, revision)`: nodes and edges are
  sorted into a canonical order, but referential problems (duplicate ids,
  dangling edges) are deliberately allowed so validation can report them.
- Derived models: `GraphStats`, `RankingEntry`, `Component`, `PathResult`,
  `Cycle`, `LayoutOptions`, `LayoutNode`, `LayoutEdge`, `GraphLayout`,
  `GraphAnalysis`.
- Helpers: `validate_node_id`, `normalize_tag`, `normalize_tags`,
  `coerce_weight`, `canonical_graph_json`, `digest_text`, sort keys and
  `summarize_issues`.

### validation.py

`GraphValidationOptions` carries policy: `self_loop_policy`
(`allow`/`warn`/`reject`), `allow_isolated_nodes`, `require_connected`,
`allow_empty`, `max_nodes` and `max_edges`. Presets: `strict()` and
`permissive()`.

`GraphValidationReport` accumulates issues and exposes `ok` (no hard errors),
`clean` (no issues at all), `errors`, `warnings`, `codes`, `count`,
`has_code`, `summary`, `as_error` and `raise_if_invalid`.
`GraphValidationError` carries the report.

Validators: `validate_graph` (referential integrity, duplicate ids and edges,
self-loop policy, isolated nodes, connectivity, limits), `validate_graph_payload`
(structural checks on untrusted JSON before construction), `validate_filter_payload`
and `validate_layout_payload`. `ensure_valid` returns the document or raises.

Stable codes include `duplicate_node`, `duplicate_edge`, `dangling_source`,
`dangling_target`, `self_loop`, `empty_graph`, `disconnected_graph`,
`invalid_kind`, `invalid_relation`, `invalid_weight`, `missing_field`,
`unknown_field`, `too_many` and the warnings `warning.isolated_node`,
`warning.self_loop`.

### service.py

`GraphIndex` validates a document once and exposes immutable adjacency:

- `outgoing` / `incoming` / `neighbors` / `degree` / `degree_table`
- `weak_components` (undirected), `strong_components` (iterative Tarjan)
- `is_dag` (self loops count as cycles), `topological_order` (deterministic
  Kahn; raises on cycles), `condensation` (collapsed SCC DAG with levels)
- `shortest_path` (BFS by hops, lexicographic tie-break, minimum parallel-edge
  weight for the reported cost), `path_weight`, `reachable`
- `cycles` (elementary cycles, canonical rotation, bounded by `MAX_EXPANSIONS`)
- `pagerank` (weighted, fixed iterations, dangling redistribution, normalized)
- `ranking` (influence, weighted degree, degree, then id)
- `stats` (counts, density, isolated nodes, self loops, average/max degree)
- `filtered`, `subgraph`, `layout`, `analysis`

`Condensation` is a frozen report of components, indices, condensation edges,
levels and `level_count`. `GraphService` wraps a `GraphStore` and exposes the
same operations by graph id plus `export_text` / `import_text`.

### storage.py

`GraphStore` keeps documents by id with an append-only `GraphRevision` log.
`put` stamps the next revision, keeps a bounded revision cache
(`MAX_REVISIONS`) and returns the stored head. Also: `get`/`require`,
`delete`, `list`, `history`, `latest_revision`, `revision_document`, `restore`,
`snapshot`/`restore_snapshot`, `integrity_check`, `merge` and text import/export.

Codecs: `encode_graph`/`decode_graph` and `encode_snapshot`/`decode_snapshot`
round-trip canonical JSON. `GraphIntegrityError` reports malformed or
checksum-mismatched data. `GraphSnapshot` checksums its sorted document list.

### api.py

`GraphApi` routes 17 operations through `handle(route, payload)` and returns
`ApiReply(status, body)` with a success envelope (`data` + `meta`) or an error
body (`error` + `meta`). Routes:

| Route | Purpose |
| --- | --- |
| `graph.health` | Store counters and sequence |
| `graph.create` | Validate and store a document |
| `graph.get` / `graph.list` / `graph.delete` | Document CRUD |
| `graph.validate` | Policy validation report |
| `graph.analyze` | Stats, components, cycles, ranking |
| `graph.path` | Deterministic shortest path |
| `graph.cycles` / `graph.components` / `graph.ranking` | Focused views |
| `graph.filter` / `graph.subgraph` | Derived documents |
| `graph.layout` | Layered layout |
| `graph.neighbors` | One node's neighborhood |
| `graph.export` / `graph.import` | Canonical JSON text |

Request ids are monotonic (`req-000001`), ETags are SHA-256 tags over the
canonical payload, and paginated routes move `items` into `data` with page
metadata in `meta`. Errors map to `not_found`, `invalid_request`,
`validation_failed`, `invalid_filter`, `invalid_layout`, `integrity_error` and
`unknown_route`.

### cli.py

A deterministic text front end: `CLI_COMMANDS` documents `analyze`, `path`,
`cycles`, `layout`, `filter` and `validate`; `parse_args` accepts
`--flag value` pairs plus a global `--file`; `run_command` renders tables or
canonical JSON; `main` reads a document and writes to stdout/stderr.

## Invariants

1. `GraphDocument` equality is order-independent because nodes and edges are
   sorted in `__post_init__`.
2. `GraphIndex` never sees duplicate ids or dangling edges: they are rejected
   before indexing.
3. `shortest_path` minimizes hops first and the path tuple second.
4. `cycles` reports each elementary cycle once, rotated to its smallest node.
5. `pagerank` scores always sum to one (normalized every iteration).
6. Layout levels are SCC condensation levels, so cycles occupy one layer.
7. `GraphStore.put` is the only place revisions increase.

## Usage

```python
from redscribe.v6.graph_intel import (
    GraphDocument,
    GraphEdge,
    GraphNode,
    GraphIndex,
    GraphService,
)

document = GraphDocument(
    id="eng-1",
    title="Engagement graph",
    nodes=(
        GraphNode(id="host-a", kind="host", tags=("prod",)),
        GraphNode(id="cred-b", kind="credential"),
    ),
    edges=(GraphEdge(source="host-a", target="cred-b", relation="owns", weight=2.0),),
)
index = GraphIndex(document)
assert index.shortest_path("host-a", "cred-b").path == ("host-a", "cred-b")
layout = index.layout()
service = GraphService()
service.put(document)
assert service.ranking("eng-1")[0].node_id == "host-a"
```

## Verification

From the worktree root:

```bash
python3 -m ruff check src/redscribe/v6/graph_intel tests/v6_graph_intel
python3 -m ruff format --check src/redscribe/v6/graph_intel tests/v6_graph_intel
PYTHONPATH=src python3 -m mypy src/redscribe/v6/graph_intel
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib tests/v6_graph_intel
```
