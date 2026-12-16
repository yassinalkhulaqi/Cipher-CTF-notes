import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  GraphClient,
  GraphClientError,
  GraphRoute,
  filterToWire,
  graphAnalysisFromWire,
  graphLayoutFromWire,
  layoutOptionsToWire,
  parseEnvelope,
  parseFailure,
  pathResultFromWire,
  validationReportFromWire,
  type Transport,
} from "../src/features/v6-graph-intelligence/api";
import {
  analyzeGraph,
  buildIndex,
  condensation,
  degreeOf,
  degreeTable,
  edgesBetween,
  edgesOfRelation,
  filterGraph,
  findCycles,
  graphStats,
  isDag,
  neighborsOf,
  nodesOfKind,
  pageRank,
  pathWeight,
  ranking,
  reachable,
  shortestPath,
  strongComponents,
  subgraph,
  topologicalOrder,
  validateGraph,
  weakComponents,
  withEdge,
  withNode,
  withoutEdge,
  withoutNode,
} from "../src/features/v6-graph-intelligence/graph";
import {
  layoutChecksum,
  layoutGraph,
  nextNodeId,
  nodeAt,
  nodesAtLevel,
  normalizeLayoutOptions,
} from "../src/features/v6-graph-intelligence/layout";
import {
  applyGraphAction,
  canRedo,
  canUndo,
  createGraphWorkbenchStore,
  initialWorkbenchCore,
  selectFilteredDocument,
  selectIndex,
  selectLayout,
  selectSelectedNode,
  selectVisibleIds,
  type GraphWorkbenchAction,
  type GraphWorkbenchCore,
} from "../src/features/v6-graph-intelligence/state";
import {
  DEFAULT_LAYOUT,
  NodeKind,
  Relation,
  apiMetaFromWire,
  canonicalJson,
  documentChecksum,
  documentFromWire,
  documentToWire,
  duplicateEdges,
  duplicateNodeIds,
  edgeKey,
  edgeMatchesFilter,
  emptyDocument,
  emptyFilter,
  filterDescription,
  formatWeight,
  isApiEnvelope,
  isApiFailure,
  isFilterEmpty,
  isNodeKind,
  isRelation,
  isValidNodeId,
  makeApiMeta,
  makeDocument,
  makeEdge,
  makeNode,
  nodeMatchesFilter,
  normalizeTag,
  normalizeTags,
  parseNodeKind,
  parseRelation,
  relationLabel,
  stableChecksum,
  summarizeIssues,
  toggleValue,
  truncate,
  type GraphDocument,
} from "../src/features/v6-graph-intelligence/types";

function sample(): GraphDocument {
  return makeDocument({
    id: "sample",
    title: "Sample engagement graph",
    nodes: [
      makeNode({
        id: "host-a",
        kind: NodeKind.HOST,
        label: "Jump host",
        tags: ["prod", "edge"],
      }),
      makeNode({
        id: "svc-b",
        kind: NodeKind.SERVICE,
        label: "Directory",
        tags: ["prod"],
      }),
      makeNode({ id: "cred-c", kind: NodeKind.CREDENTIAL, tags: ["secret"] }),
      makeNode({ id: "user-d", kind: NodeKind.USER, label: "Analyst" }),
      makeNode({ id: "lonely", kind: NodeKind.OTHER }),
    ],
    edges: [
      makeEdge({
        source: "host-a",
        target: "svc-b",
        relation: Relation.EXPOSES,
        weight: 2,
      }),
      makeEdge({
        source: "svc-b",
        target: "cred-c",
        relation: Relation.OWNS,
        weight: 1,
      }),
      makeEdge({
        source: "cred-c",
        target: "host-a",
        relation: Relation.AUTHENTICATES,
        weight: 0.5,
      }),
      makeEdge({
        source: "host-a",
        target: "user-d",
        relation: Relation.CONNECTS,
        weight: 1,
      }),
    ],
  });
}

function diamond(): GraphDocument {
  return makeDocument({
    id: "diamond",
    title: "Diamond",
    nodes: ["root", "a", "b", "c", "d"].map((id) => makeNode({ id })),
    edges: [
      makeEdge({ source: "root", target: "a", relation: Relation.CONTAINS }),
      makeEdge({ source: "root", target: "b", relation: Relation.CONTAINS }),
      makeEdge({ source: "a", target: "c", relation: Relation.DEPENDS_ON }),
      makeEdge({ source: "b", target: "c", relation: Relation.DEPENDS_ON }),
      makeEdge({ source: "c", target: "d", relation: Relation.MENTIONS }),
    ],
  });
}

function envelope(
  data: unknown,
  meta: Record<string, unknown> = {},
): Record<string, unknown> {
  return {
    data,
    meta: {
      request_id: "req-000001",
      page: 1,
      per_page: 50,
      total: 0,
      etag: 'W/"abc"',
      version: "6.0",
      ...meta,
    },
  };
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

describe("types", () => {
  it("parses node kinds and relations", () => {
    assert.equal(parseNodeKind("HOST"), NodeKind.HOST);
    assert.equal(parseNodeKind(" service "), NodeKind.SERVICE);
    assert.throws(() => parseNodeKind("wizard"), /Unknown node kind/);
    assert.equal(parseRelation("Depends On"), Relation.DEPENDS_ON);
    assert.equal(parseRelation("depends-on"), Relation.DEPENDS_ON);
    assert.throws(() => parseRelation("friend_of"), /Unknown relation/);
    assert.equal(isNodeKind("host"), true);
    assert.equal(isNodeKind("wizard"), false);
    assert.equal(isRelation("owns"), true);
    assert.equal(isRelation("befriends"), false);
  });

  it("normalizes tags", () => {
    assert.equal(normalizeTag(" Prod Edge "), "prod-edge");
    assert.deepEqual(normalizeTags(["b", "A", "a", " c "]), ["a", "b", "c"]);
    assert.throws(() => normalizeTag("bad/tag"), /unsupported characters/);
    assert.throws(() => normalizeTag(""), /1-/);
  });

  it("validates node ids", () => {
    assert.equal(isValidNodeId("host-a"), true);
    assert.equal(isValidNodeId("10.0.0.1:443"), true);
    assert.equal(isValidNodeId("-bad"), false);
    assert.equal(isValidNodeId(""), false);
    assert.equal(isValidNodeId(4), false);
  });

  it("builds nodes with defaults", () => {
    const node = makeNode({ id: "n1" });
    assert.equal(node.kind, NodeKind.OTHER);
    assert.equal(node.label, "n1");
    assert.deepEqual(node.tags, []);
    const rich = makeNode({
      id: "n2",
      kind: NodeKind.USER,
      label: " Alice ",
      tags: ["Z", "a"],
    });
    assert.equal(rich.kind, NodeKind.USER);
    assert.equal(rich.label, "Alice");
    assert.deepEqual(rich.tags, ["a", "z"]);
    assert.throws(
      () => makeNode({ id: "n3", label: "x".repeat(201) }),
      /exceeds/,
    );
  });

  it("builds edges and keys", () => {
    const edge = makeEdge({ source: "a", target: "b" });
    assert.equal(edge.relation, Relation.RELATES);
    assert.equal(edge.weight, 1);
    assert.equal(edgeKey(edge), "a\u0000b\u0000relates");
    assert.throws(
      () => makeEdge({ source: "a", target: "b", weight: Number.NaN }),
      /finite/,
    );
    assert.throws(
      () => makeEdge({ source: "a", target: "b", weight: -1 }),
      /non-negative/,
    );
  });

  it("canonicalizes JSON and checksums", () => {
    assert.equal(canonicalJson({ b: 1, a: [3, 2] }), '{"a":[3,2],"b":1}');
    assert.equal(
      stableChecksum({ a: 1, b: 2 }),
      stableChecksum({ b: 2, a: 1 }),
    );
    assert.notEqual(stableChecksum({ a: 1 }), stableChecksum({ a: 2 }));
    assert.equal(stableChecksum({ a: 1 }).length, 8);
  });

  it("normalizes documents deterministically", () => {
    const forward = makeDocument({
      id: "g",
      nodes: [makeNode({ id: "b" }), makeNode({ id: "a" })],
      edges: [
        makeEdge({ source: "b", target: "a" }),
        makeEdge({ source: "a", target: "b" }),
      ],
    });
    const backward = makeDocument({
      id: "g",
      nodes: [makeNode({ id: "a" }), makeNode({ id: "b" })],
      edges: [
        makeEdge({ source: "a", target: "b" }),
        makeEdge({ source: "b", target: "a" }),
      ],
    });
    assert.deepEqual(
      forward.nodes.map((node) => node.id),
      ["a", "b"],
    );
    assert.equal(documentChecksum(forward), documentChecksum(backward));
    assert.equal(emptyDocument("x").title, "Untitled graph");
  });

  it("round-trips the wire format", () => {
    const original = sample();
    assert.deepEqual(documentFromWire(documentToWire(original)), original);
    assert.throws(() => documentFromWire({ nodes: [] }), /requires an id/);
    assert.throws(
      () => documentFromWire({ id: "g", extra: 1 }),
      /Unknown graph fields/,
    );
    assert.throws(
      () => documentFromWire({ id: "g", revision: 0 }),
      /positive integer/,
    );
  });

  it("detects duplicates", () => {
    const document = makeDocument({
      id: "g",
      nodes: [makeNode({ id: "a" }), makeNode({ id: "a" })],
      edges: [makeEdge({ source: "a", target: "a" })],
    });
    assert.deepEqual(duplicateNodeIds(document), ["a"]);
    const twice = makeDocument({
      id: "g",
      nodes: [makeNode({ id: "a" })],
      edges: [
        makeEdge({ source: "a", target: "a" }),
        makeEdge({ source: "a", target: "a" }),
      ],
    });
    assert.equal(duplicateEdges(twice).length, 2);
  });

  it("matches filters", () => {
    const node = makeNode({
      id: "host-a",
      kind: NodeKind.HOST,
      label: "Jump host",
      tags: ["prod"],
    });
    const filter = {
      kinds: [NodeKind.HOST],
      relations: [],
      minWeight: 0,
      tags: ["prod"],
      query: "jump",
    };
    assert.equal(nodeMatchesFilter(node, filter), true);
    assert.equal(
      nodeMatchesFilter(node, { ...filter, kinds: [NodeKind.USER] }),
      false,
    );
    assert.equal(nodeMatchesFilter(node, { ...filter, tags: ["dev"] }), false);
    assert.equal(nodeMatchesFilter(node, { ...filter, query: "svc" }), false);
    const edge = makeEdge({
      source: "a",
      target: "b",
      relation: Relation.OWNS,
      weight: 2,
    });
    assert.equal(
      edgeMatchesFilter(edge, { ...emptyFilter(), relations: [Relation.OWNS] }),
      true,
    );
    assert.equal(
      edgeMatchesFilter(edge, { ...emptyFilter(), minWeight: 3 }),
      false,
    );
  });

  it("manages filters", () => {
    assert.equal(isFilterEmpty(emptyFilter()), true);
    assert.equal(isFilterEmpty({ ...emptyFilter(), query: "x" }), false);
    assert.deepEqual(toggleValue(["a"], "b"), ["a", "b"]);
    assert.deepEqual(toggleValue(["a", "b"], "a"), ["b"]);
    assert.equal(filterDescription(emptyFilter()), "All nodes and edges");
    const described = filterDescription({
      kinds: [NodeKind.HOST],
      relations: [Relation.OWNS],
      minWeight: 1,
      tags: ["prod"],
      query: "jump",
    });
    assert.match(described, /kinds: host/);
    assert.match(described, /weight ≥ 1/);
  });

  it("formats small helpers", () => {
    assert.equal(formatWeight(2), "2");
    assert.equal(formatWeight(0.5), "0.5");
    assert.equal(formatWeight(1.25), "1.25");
    assert.equal(truncate("abcdef", 4), "abc…");
    assert.equal(truncate("abc", 10), "abc");
    assert.equal(relationLabel(Relation.DEPENDS_ON), "Depends on");
    assert.equal(summarizeIssues([]), "No issues");
    assert.equal(
      summarizeIssues([
        { code: "a", message: "first", path: "" },
        { code: "b", message: "second", path: "" },
      ]),
      "first (+1 more)",
    );
  });

  it("parses API metadata", () => {
    const snake = apiMetaFromWire({
      request_id: "req-1",
      page: 2,
      per_page: 10,
      total: 33,
      etag: "e",
      version: "6.0",
    });
    assert.deepEqual(snake, {
      requestId: "req-1",
      page: 2,
      perPage: 10,
      total: 33,
      etag: "e",
      version: "6.0",
    });
    assert.equal(apiMetaFromWire({ page: 0, per_page: -5 }).page, 1);
    assert.equal(apiMetaFromWire(undefined).version, "6.0");
    assert.equal(makeApiMeta({ page: 3 }).page, 3);
    assert.throws(() => makeApiMeta({ page: 0 }), /Invalid API metadata/);
  });

  it("guards API envelopes and failures", () => {
    const meta = {
      requestId: "r",
      page: 1,
      perPage: 10,
      total: 0,
      etag: "",
      version: "6.0",
    };
    assert.equal(isApiEnvelope({ data: {}, meta }), true);
    assert.equal(isApiEnvelope({ meta }), false);
    assert.equal(
      isApiFailure({ error: { code: "x", message: "y" }, meta }),
      true,
    );
    assert.equal(isApiFailure({ error: { code: "x" }, meta }), false);
  });
});

describe("graph algorithms", () => {
  it("builds a sorted index", () => {
    const index = buildIndex(sample());
    assert.deepEqual(
      index.nodes.map((node) => node.id),
      ["cred-c", "host-a", "lonely", "svc-b", "user-d"],
    );
    assert.deepEqual(
      index.outgoing.get("host-a")?.map((edge) => edge.target),
      ["svc-b", "user-d"],
    );
    assert.deepEqual(
      index.incoming.get("host-a")?.map((edge) => edge.source),
      ["cred-c"],
    );
  });

  it("rejects invalid documents", () => {
    const broken = makeDocument({
      id: "broken",
      nodes: [makeNode({ id: "a" }), makeNode({ id: "a" })],
      edges: [makeEdge({ source: "a", target: "a" })],
    });
    assert.throws(() => buildIndex(broken), /Invalid graph/);
    const dangling = makeDocument({
      id: "dangling",
      nodes: [makeNode({ id: "a" })],
      edges: [makeEdge({ source: "a", target: "ghost" })],
    });
    assert.throws(() => buildIndex(dangling), /Invalid graph/);
  });

  it("reports neighbors", () => {
    const index = buildIndex(sample());
    const both = neighborsOf(index, "host-a", "both");
    assert.deepEqual(both.outgoing, ["svc-b", "user-d"]);
    assert.deepEqual(both.incoming, ["cred-c"]);
    assert.equal(both.total, 3);
    assert.deepEqual(neighborsOf(index, "host-a", "in").outgoing, []);
  });

  it("computes degrees", () => {
    const index = buildIndex(sample());
    assert.deepEqual(degreeOf(index, "host-a"), {
      nodeId: "host-a",
      inDegree: 1,
      outDegree: 2,
      degree: 3,
    });
    assert.equal(degreeTable(index).length, 5);
  });

  it("finds the lexicographically smallest shortest path", () => {
    const index = buildIndex(diamond());
    const result = shortestPath(index, "root", "c");
    assert.equal(result.found, true);
    assert.deepEqual(result.path, ["root", "a", "c"]);
    assert.equal(result.hops, 2);
    assert.equal(result.totalWeight, 2);
    const direct = shortestPath(index, "c", "d");
    assert.deepEqual(direct.path, ["c", "d"]);
    const same = shortestPath(index, "a", "a");
    assert.deepEqual(same.path, ["a"]);
    assert.equal(same.hops, 0);
  });

  it("handles unreachable and unknown nodes", () => {
    const index = buildIndex(sample());
    const unreachable = shortestPath(index, "lonely", "host-a");
    assert.equal(unreachable.found, false);
    assert.deepEqual(unreachable.path, []);
    assert.equal(unreachable.visited, 1);
    const unknown = shortestPath(index, "ghost", "host-a");
    assert.equal(unknown.visited, 0);
  });

  it("measures path weight with the lightest parallel edge", () => {
    const document = makeDocument({
      id: "g",
      nodes: [makeNode({ id: "a" }), makeNode({ id: "b" })],
      edges: [
        makeEdge({
          source: "a",
          target: "b",
          relation: Relation.OWNS,
          weight: 2,
        }),
        makeEdge({
          source: "a",
          target: "b",
          relation: Relation.TRUSTS,
          weight: 0.5,
        }),
      ],
    });
    const index = buildIndex(document);
    assert.equal(pathWeight(index, ["a", "b"]), 0.5);
    assert.equal(edgesBetween(index, "a", "b").length, 2);
    assert.throws(() => pathWeight(index, ["b", "a"]), /No edge/);
  });

  it("walks reachable nodes", () => {
    const index = buildIndex(diamond());
    assert.deepEqual(reachable(index, "root"), ["a", "b", "c", "d"]);
    assert.deepEqual(reachable(index, "root", 1), ["a", "b"]);
    assert.deepEqual(reachable(index, "root", 0), []);
    assert.deepEqual(reachable(index, "d"), []);
    assert.throws(() => reachable(index, "root", -1), /non-negative/);
  });

  it("finds weak and strong components", () => {
    const index = buildIndex(sample());
    const weak = weakComponents(index);
    assert.equal(weak.length, 2);
    assert.deepEqual(weak[0].nodeIds, ["cred-c", "host-a", "svc-b", "user-d"]);
    assert.equal(weak[0].edgeCount, 4);
    assert.deepEqual(weak[1].nodeIds, ["lonely"]);
    assert.deepEqual(strongComponents(index), [
      ["cred-c", "host-a", "svc-b"],
      ["lonely"],
      ["user-d"],
    ]);
  });

  it("detects DAGs and orders them", () => {
    const index = buildIndex(diamond());
    assert.equal(isDag(index), true);
    assert.deepEqual(topologicalOrder(index), ["root", "a", "b", "c", "d"]);
    const cyclic = buildIndex(sample());
    assert.equal(isDag(cyclic), false);
    assert.throws(() => topologicalOrder(cyclic), /cycles/);
    const loop = buildIndex(
      makeDocument({
        id: "loop",
        nodes: [makeNode({ id: "a" })],
        edges: [makeEdge({ source: "a", target: "a" })],
      }),
    );
    assert.equal(isDag(loop), false);
  });

  it("condenses strongly connected components into levels", () => {
    const dag = condensation(buildIndex(diamond()));
    assert.equal(dag.acyclic, true);
    assert.equal(dag.levelCount, 4);
    assert.equal(dag.levels[dag.indexOf.get("root") ?? 0], 0);
    assert.equal(dag.levels[dag.indexOf.get("a") ?? 0], 1);
    assert.equal(dag.levels[dag.indexOf.get("d") ?? 0], 3);
    const cyclic = condensation(buildIndex(sample()));
    assert.equal(cyclic.acyclic, false);
    const host = cyclic.levels[cyclic.indexOf.get("host-a") ?? 0];
    assert.equal(host, cyclic.levels[cyclic.indexOf.get("cred-c") ?? 0]);
    assert.equal(cyclic.levels[cyclic.indexOf.get("user-d") ?? 0], host + 1);
  });

  it("enumerates cycles deterministically", () => {
    const cycles = findCycles(buildIndex(sample()));
    assert.equal(cycles.length, 1);
    assert.deepEqual(cycles[0].nodes, ["cred-c", "host-a", "svc-b"]);
    assert.equal(cycles[0].length, 3);
    assert.deepEqual(findCycles(buildIndex(diamond())), []);
    assert.deepEqual(findCycles(buildIndex(sample()), 0), []);
    const selfLoop = buildIndex(
      makeDocument({
        id: "loop",
        nodes: [makeNode({ id: "a" })],
        edges: [makeEdge({ source: "a", target: "a" })],
      }),
    );
    assert.deepEqual(
      findCycles(selfLoop).map((cycle) => cycle.nodes),
      [["a"]],
    );
  });

  it("ranks by weighted PageRank", () => {
    const index = buildIndex(sample());
    const scores = pageRank(index);
    const total = [...scores.values()].reduce((sum, value) => sum + value, 0);
    assert.ok(Math.abs(total - 1) < 1e-9);
    const rows = ranking(index);
    assert.deepEqual(
      rows.map((row) => row.rank),
      [1, 2, 3, 4, 5],
    );
    const host = rows.find((row) => row.nodeId === "host-a");
    assert.equal(host?.degree, 3);
    assert.equal(host?.weightedDegree, 3.5);
    const influences = rows.map((row) => row.influence);
    assert.deepEqual(
      influences,
      [...influences].sort((left, right) => right - left),
    );
    const hub = buildIndex(
      makeDocument({
        id: "star",
        nodes: [
          makeNode({ id: "hub" }),
          makeNode({ id: "s1" }),
          makeNode({ id: "s2" }),
        ],
        edges: [
          makeEdge({ source: "s1", target: "hub" }),
          makeEdge({ source: "s2", target: "hub" }),
        ],
      }),
    );
    const hubScore = pageRank(hub).get("hub") ?? 0;
    assert.equal(Math.max(...pageRank(hub).values()), hubScore);
    assert.throws(() => pageRank(index, 1), /Damping/);
    assert.throws(() => pageRank(index, 0.5, 0), /Iterations/);
  });

  it("computes statistics", () => {
    const stats = graphStats(buildIndex(sample()));
    assert.equal(stats.nodeCount, 5);
    assert.equal(stats.edgeCount, 4);
    assert.equal(stats.componentCount, 2);
    assert.equal(stats.isolatedNodes, 1);
    assert.equal(stats.selfLoops, 0);
    assert.equal(stats.density, 4 / 20);
    assert.equal(stats.averageDegree, 8 / 5);
    assert.equal(stats.maxDegree, 3);
    assert.equal(stats.totalWeight, 4.5);
  });

  it("filters documents", () => {
    const index = buildIndex(sample());
    const hosts = filterGraph(index, {
      ...emptyFilter(),
      kinds: [NodeKind.HOST],
    });
    assert.deepEqual(
      hosts.nodes.map((node) => node.id),
      ["host-a"],
    );
    assert.equal(hosts.edges.length, 0);
    const exposes = filterGraph(index, {
      ...emptyFilter(),
      relations: [Relation.EXPOSES],
    });
    assert.deepEqual(
      exposes.nodes.map((node) => node.id),
      ["host-a", "svc-b"],
    );
    assert.equal(exposes.edges.length, 1);
    const heavy = filterGraph(index, { ...emptyFilter(), minWeight: 1 });
    assert.equal(heavy.edges.length, 3);
    assert.equal(
      heavy.nodes.some((node) => node.id === "lonely"),
      false,
    );
  });

  it("extracts subgraphs", () => {
    const index = buildIndex(sample());
    assert.deepEqual(
      subgraph(index, ["host-a"]).nodes.map((node) => node.id),
      ["host-a"],
    );
    const radius = subgraph(index, ["host-a"], 1);
    assert.deepEqual(
      radius.nodes.map((node) => node.id),
      ["cred-c", "host-a", "svc-b", "user-d"],
    );
    assert.equal(radius.edges.length, 4);
    assert.deepEqual(subgraph(index, ["host-a"], 10), radius);
    assert.throws(() => subgraph(index, ["ghost"]), /Unknown nodes/);
    assert.throws(() => subgraph(index, ["host-a"], -1), /non-negative/);
  });

  it("validates documents", () => {
    const clean = validateGraph(diamond());
    assert.equal(clean.ok, true);
    assert.equal(clean.warnings, 0);
    const empty = validateGraph(makeDocument({ id: "empty" }), {
      allowEmpty: false,
    });
    assert.equal(empty.ok, false);
    assert.ok(empty.issues.some((issue) => issue.code === "empty_graph"));
    const dangling = validateGraph(
      makeDocument({
        id: "g",
        nodes: [makeNode({ id: "a" })],
        edges: [makeEdge({ source: "a", target: "ghost" })],
      }),
    );
    assert.equal(dangling.ok, false);
    assert.ok(
      dangling.issues.some((issue) => issue.code === "dangling_target"),
    );
    const loop = makeDocument({
      id: "g",
      nodes: [makeNode({ id: "a" })],
      edges: [makeEdge({ source: "a", target: "a" })],
    });
    assert.equal(validateGraph(loop, { selfLoopPolicy: "allow" }).ok, true);
    assert.equal(validateGraph(loop, { selfLoopPolicy: "warn" }).warnings, 1);
    assert.equal(validateGraph(loop, { selfLoopPolicy: "reject" }).ok, false);
    const isolated = validateGraph(
      makeDocument({ id: "g", nodes: [makeNode({ id: "a" })] }),
    );
    assert.equal(isolated.ok, true);
    assert.equal(isolated.warnings, 1);
    assert.equal(
      validateGraph(makeDocument({ id: "g", nodes: [makeNode({ id: "a" })] }), {
        allowIsolatedNodes: false,
      }).ok,
      false,
    );
    const split = makeDocument({
      id: "g",
      nodes: [
        makeNode({ id: "a" }),
        makeNode({ id: "b" }),
        makeNode({ id: "c" }),
      ],
      edges: [makeEdge({ source: "a", target: "b" })],
    });
    assert.equal(validateGraph(split, { requireConnected: true }).ok, false);
    const duplicate = validateGraph(
      makeDocument({
        id: "g",
        nodes: [makeNode({ id: "a" }), makeNode({ id: "a" })],
        edges: [
          makeEdge({ source: "a", target: "a" }),
          makeEdge({ source: "a", target: "a" }),
        ],
      }),
    );
    assert.ok(
      duplicate.issues.some((issue) => issue.code === "duplicate_node"),
    );
    assert.ok(
      duplicate.issues.some((issue) => issue.code === "duplicate_edge"),
    );
  });

  it("bundles analysis", () => {
    const analysis = analyzeGraph(buildIndex(sample()));
    assert.equal(analysis.graphId, "sample");
    assert.equal(analysis.hasCycles, true);
    assert.equal(analysis.cycles.length, 1);
    assert.equal(analysis.components.length, 2);
    assert.equal(analysis.ranking.length, 5);
    assert.equal(analysis.stats.nodeCount, 5);
  });

  it("edits documents", () => {
    const base = makeDocument({ id: "g", nodes: [makeNode({ id: "a" })] });
    const grown = withNode(base, makeNode({ id: "b" }));
    assert.deepEqual(
      grown.nodes.map((node) => node.id),
      ["a", "b"],
    );
    const linked = withEdge(grown, makeEdge({ source: "a", target: "b" }));
    assert.equal(linked.edges.length, 1);
    assert.throws(
      () => withEdge(base, makeEdge({ source: "a", target: "ghost" })),
      /endpoints/,
    );
    assert.equal(withoutEdge(linked, linked.edges[0]).edges.length, 0);
    assert.deepEqual(
      withoutNode(linked, "a").nodes.map((node) => node.id),
      ["b"],
    );
    assert.equal(withoutNode(linked, "a").edges.length, 0);
  });

  it("slices by kind and relation", () => {
    const index = buildIndex(sample());
    assert.deepEqual(
      nodesOfKind(index, NodeKind.HOST).map((node) => node.id),
      ["host-a"],
    );
    assert.equal(edgesOfRelation(index, Relation.CONNECTS).length, 1);
  });
});

describe("layout", () => {
  it("assigns topological levels", () => {
    const layout = layoutGraph(buildIndex(diamond()));
    assert.equal(layout.levels, 4);
    const byId = new Map(layout.nodes.map((node) => [node.id, node]));
    assert.equal(byId.get("root")?.level, 0);
    assert.equal(byId.get("a")?.level, 1);
    assert.equal(byId.get("b")?.level, 1);
    assert.equal(byId.get("c")?.level, 2);
    assert.equal(byId.get("d")?.level, 3);
    assert.equal(byId.get("a")?.order, 0);
    assert.equal(byId.get("b")?.order, 1);
    assert.ok(layout.width > 0);
    assert.ok(layout.height > 0);
    assert.equal(layout.edges.length, 5);
  });

  it("is deterministic", () => {
    const first = layoutGraph(buildIndex(diamond()));
    const second = layoutGraph(buildIndex(diamond()));
    assert.deepEqual(first, second);
    assert.equal(layoutChecksum(first), layoutChecksum(second));
    assert.equal(nodeAt(first, "a")?.id, "a");
    assert.equal(nodeAt(first, "zzz"), undefined);
    assert.equal(nodesAtLevel(first, 1).length, 2);
  });

  it("keeps cycle members on one level", () => {
    const layout = layoutGraph(buildIndex(sample()));
    const byId = new Map(layout.nodes.map((node) => [node.id, node]));
    assert.equal(byId.get("host-a")?.level, byId.get("svc-b")?.level);
    assert.equal(byId.get("host-a")?.level, byId.get("cred-c")?.level);
  });

  it("supports horizontal direction", () => {
    const vertical = layoutGraph(buildIndex(diamond()));
    const horizontal = layoutGraph(buildIndex(diamond()), {
      direction: "horizontal",
    });
    assert.equal(horizontal.direction, "horizontal");
    const byId = new Map(horizontal.nodes.map((node) => [node.id, node]));
    assert.ok((byId.get("root")?.x ?? 0) < (byId.get("a")?.x ?? 0));
    assert.equal(byId.get("a")?.x, byId.get("b")?.x);
    assert.notDeepEqual(vertical.nodes, horizontal.nodes);
  });

  it("lays out an empty graph", () => {
    const layout = layoutGraph(buildIndex(makeDocument({ id: "empty" })));
    assert.equal(layout.nodes.length, 0);
    assert.equal(layout.width, 0);
    assert.equal(layout.height, 0);
    assert.equal(layout.levels, 0);
  });

  it("normalizes options", () => {
    assert.deepEqual(normalizeLayoutOptions(), DEFAULT_LAYOUT);
    assert.equal(normalizeLayoutOptions({ gapX: 10 }).gapX, 10);
    assert.throws(
      () => normalizeLayoutOptions({ direction: "diagonal" as never }),
      /direction/,
    );
    assert.throws(() => normalizeLayoutOptions({ gapX: -1 }), /non-negative/);
    assert.throws(() => normalizeLayoutOptions({ nodeWidth: 0 }), /positive/);
  });

  it("moves through the layout with arrow keys", () => {
    const layout = layoutGraph(buildIndex(diamond()));
    assert.equal(nextNodeId(layout, null, 1), "root");
    assert.equal(nextNodeId(layout, "root", 1), "a");
    assert.equal(nextNodeId(layout, "d", 1), "root");
    assert.equal(nextNodeId(layout, "root", -1), "d");
    assert.equal(
      nextNodeId(layoutGraph(buildIndex(makeDocument({ id: "e" }))), null, 1),
      null,
    );
  });
});

describe("state", () => {
  it("starts empty and selected", () => {
    const core = initialWorkbenchCore(sample());
    assert.equal(core.selectedId, null);
    assert.equal(core.revision, 0);
    assert.equal(core.direction, "vertical");
    assert.equal(canUndo(core), false);
    assert.equal(canRedo(core), false);
  });

  it("applies selection actions", () => {
    let core = initialWorkbenchCore(sample());
    core = apply(core, { type: "selection/set", id: "host-a" });
    assert.equal(core.selectedId, "host-a");
    core = apply(core, { type: "selection/set", id: "ghost" });
    assert.equal(core.selectedId, "host-a");
    core = apply(core, { type: "selection/cycle", delta: 1 });
    assert.equal(core.selectedId, "lonely");
    core = apply(core, { type: "selection/cycle", delta: -1 });
    assert.equal(core.selectedId, "host-a");
    core = apply(core, { type: "selection/set", id: null });
    assert.equal(core.selectedId, null);
  });

  it("applies filter actions", () => {
    let core = initialWorkbenchCore(sample());
    core = apply(core, { type: "filter/toggle-kind", kind: NodeKind.HOST });
    assert.deepEqual(core.filter.kinds, [NodeKind.HOST]);
    core = apply(core, { type: "filter/toggle-kind", kind: NodeKind.HOST });
    assert.deepEqual(core.filter.kinds, []);
    core = apply(core, {
      type: "filter/toggle-relation",
      relation: Relation.OWNS,
    });
    assert.deepEqual(core.filter.relations, [Relation.OWNS]);
    core = apply(core, { type: "filter/min-weight", minWeight: -3 });
    assert.equal(core.filter.minWeight, 0);
    core = apply(core, { type: "filter/min-weight", minWeight: 1.5 });
    assert.equal(core.filter.minWeight, 1.5);
    core = apply(core, { type: "filter/tag", tag: " PROD " });
    assert.deepEqual(core.filter.tags, ["prod"]);
    core = apply(core, { type: "filter/tag", tag: "prod" });
    assert.deepEqual(core.filter.tags, []);
    core = apply(core, { type: "filter/query", query: "jump" });
    assert.equal(core.filter.query, "jump");
    core = apply(core, { type: "filter/reset" });
    assert.equal(isFilterEmpty(core.filter), true);
    const explicit = apply(core, {
      type: "filter/set",
      filter: { ...emptyFilter(), query: "x" },
    });
    assert.equal(explicit.filter.query, "x");
  });

  it("mutates the graph with history", () => {
    let core = initialWorkbenchCore(sample());
    core = apply(core, {
      type: "graph/add-node",
      node: makeNode({ id: "new" }),
    });
    assert.equal(core.graph.nodes.length, 6);
    assert.equal(core.selectedId, "new");
    assert.equal(core.revision, 1);
    assert.equal(canUndo(core), true);
    core = apply(core, {
      type: "graph/add-edge",
      edge: makeEdge({ source: "new", target: "host-a" }),
    });
    assert.equal(core.graph.edges.length, 5);
    core = apply(core, { type: "history/undo" });
    assert.equal(core.graph.edges.length, 4);
    assert.equal(canRedo(core), true);
    core = apply(core, { type: "history/redo" });
    assert.equal(core.graph.edges.length, 5);
    core = apply(core, { type: "history/redo" });
    assert.equal(core.graph.edges.length, 5);
  });

  it("removes nodes and their edges", () => {
    let core = initialWorkbenchCore(sample());
    core = apply(core, { type: "selection/set", id: "host-a" });
    core = apply(core, { type: "graph/remove-node", id: "host-a" });
    assert.equal(core.selectedId, null);
    assert.equal(
      core.graph.nodes.some((node) => node.id === "host-a"),
      false,
    );
    assert.equal(
      core.graph.edges.some(
        (edge) => edge.source === "host-a" || edge.target === "host-a",
      ),
      false,
    );
    const untouched = apply(core, { type: "graph/remove-node", id: "ghost" });
    assert.equal(untouched, core);
  });

  it("clears the graph", () => {
    const core = apply(initialWorkbenchCore(sample()), { type: "graph/clear" });
    assert.equal(core.graph.nodes.length, 0);
    assert.equal(core.selectedId, null);
  });

  it("replaces the graph", () => {
    const core = apply(initialWorkbenchCore(sample()), {
      type: "graph/replace",
      graph: diamond(),
    });
    assert.equal(core.graph.id, "diamond");
    assert.equal(core.revision, 1);
  });

  it("caps history", () => {
    let core = initialWorkbenchCore(makeDocument({ id: "g" }));
    for (let step = 0; step < 60; step += 1) {
      core = apply(core, {
        type: "graph/add-node",
        node: makeNode({ id: `n${step}` }),
      });
    }
    assert.equal(core.past.length, 50);
  });

  it("toggles direction", () => {
    const core = apply(initialWorkbenchCore(sample()), {
      type: "layout/direction",
      direction: "horizontal",
    });
    assert.equal(core.direction, "horizontal");
  });

  it("drives a zustand store", () => {
    const store = createGraphWorkbenchStore(sample());
    store.getState().dispatch({ type: "selection/set", id: "svc-b" });
    assert.equal(store.getState().selectedId, "svc-b");
    store
      .getState()
      .dispatch({ type: "graph/add-node", node: makeNode({ id: "new" }) });
    assert.equal(store.getState().graph.nodes.length, 6);
    store.getState().dispatch({ type: "history/undo" });
    assert.equal(store.getState().graph.nodes.length, 5);
    store
      .getState()
      .dispatch({ type: "filter/toggle-kind", kind: NodeKind.USER });
    assert.deepEqual(selectVisibleIds(store.getState()), ["user-d"]);
    assert.equal(selectSelectedNode(store.getState())?.id, "svc-b");
    assert.equal(selectIndex(store.getState()).nodes.length, 5);
    assert.equal(selectFilteredDocument(store.getState()).nodes.length, 1);
    assert.equal(selectLayout(store.getState()).graphId, "sample");
  });

  it("sets hover", () => {
    const core = apply(initialWorkbenchCore(sample()), {
      type: "hover/set",
      id: "host-a",
    });
    assert.equal(core.hoveredId, "host-a");
    assert.equal(apply(core, { type: "hover/set", id: null }).hoveredId, null);
  });
});

function apply(
  core: GraphWorkbenchCore,
  action: GraphWorkbenchAction,
): GraphWorkbenchCore {
  return applyGraphAction(core, action);
}

describe("api", () => {
  it("decodes wire payloads", () => {
    const path = pathResultFromWire({
      source: "a",
      target: "b",
      found: true,
      path: ["a", "b"],
      hops: 1,
      total_weight: 2.5,
      visited: 4,
    });
    assert.deepEqual(path.path, ["a", "b"]);
    assert.equal(path.totalWeight, 2.5);
    const report = validationReportFromWire({
      ok: true,
      errors: 0,
      warnings: 1,
      issues: [
        {
          code: "warning.isolated_node",
          message: "Isolated node: a",
          path: "nodes[a]",
        },
      ],
    });
    assert.equal(report.ok, true);
    assert.equal(report.warnings, 1);
    assert.equal(report.issues[0].code, "warning.isolated_node");
    const layout = graphLayoutFromWire({
      graph_id: "g",
      nodes: [
        {
          id: "a",
          label: "A",
          kind: "host",
          level: 0,
          order: 0,
          x: 1,
          y: 2,
          width: 10,
          height: 4,
        },
      ],
      edges: [],
      width: 100,
      height: 50,
      levels: 1,
      direction: "horizontal",
    });
    assert.equal(layout.graphId, "g");
    assert.equal(layout.nodes[0].kind, "host");
    assert.equal(layout.direction, "horizontal");
    const analysis = graphAnalysisFromWire({
      graph_id: "g",
      stats: { node_count: 2, edge_count: 1, density: 0.5 },
      components: [{ index: 0, node_ids: ["a", "b"], edge_count: 1 }],
      cycles: [{ nodes: ["a"], length: 1 }],
      ranking: [
        {
          node_id: "a",
          rank: 1,
          degree: 2,
          in_degree: 1,
          out_degree: 1,
          weighted_degree: 2,
          influence: 0.5,
        },
      ],
      has_cycles: true,
    });
    assert.equal(analysis.graphId, "g");
    assert.equal(analysis.stats.nodeCount, 2);
    assert.equal(analysis.components[0].nodeIds.length, 2);
    assert.equal(analysis.cycles[0].length, 1);
    assert.equal(analysis.ranking[0].nodeId, "a");
    assert.equal(analysis.hasCycles, true);
  });

  it("encodes query payloads", () => {
    assert.deepEqual(
      filterToWire({ ...emptyFilter(), kinds: [NodeKind.HOST], minWeight: 2 }),
      {
        kinds: ["host"],
        relations: [],
        min_weight: 2,
        tags: [],
        query: "",
      },
    );
    assert.deepEqual(
      layoutOptionsToWire({ direction: "horizontal", gapX: 4, margin: 0 }),
      { direction: "horizontal", gap_x: 4, margin: 0 },
    );
  });

  it("parses envelopes and failures", () => {
    const parsed = parseEnvelope(envelope({ value: 1 }));
    assert.deepEqual(parsed.data, { value: 1 });
    assert.equal(parsed.meta.requestId, "req-000001");
    assert.throws(() => parseEnvelope({ meta: {} }), /data field/);
    const failure = parseFailure({
      error: { code: "not_found", message: "Missing", details: { path: "id" } },
      meta: { request_id: "r" },
    });
    assert.equal(failure.error.code, "not_found");
    assert.equal(failure.error.details.path, "id");
    assert.equal(failure.meta.requestId, "r");
    assert.throws(() => parseFailure({ meta: {} }), /error/);
  });

  it("calls routes through a transport", async () => {
    const calls: Request[] = [];
    const transport: Transport = async (request) => {
      calls.push(request);
      const body = (await request.json()) as Record<string, unknown>;
      assert.equal(body.id, "sample");
      return jsonResponse(envelope(documentToWire(sample())));
    };
    const client = new GraphClient({
      transport,
      baseUrl: "http://loopback/v6/",
    });
    const reply = await client.get("sample");
    assert.equal(reply.data.id, "sample");
    assert.equal(calls.length, 1);
    assert.equal(calls[0].url, "http://loopback/v6/graph.get");
    assert.equal(calls[0].method, "POST");
    assert.equal(calls[0].headers.get("x-request-id"), "web-000001");
    assert.equal(client.nextRequestId(), "web-000002");
    assert.equal(
      client.requestUrl(GraphRoute.HEALTH),
      "http://loopback/v6/graph.health",
    );
  });

  it("decodes list and health replies", async () => {
    const transport: Transport = async (request) => {
      const body = (await request.json()) as Record<string, unknown>;
      if (request.url.endsWith("graph.list")) {
        assert.equal(body.page, 2);
        assert.equal(body.per_page, 10);
        return jsonResponse(
          envelope([documentToWire(sample())], {
            page: 2,
            per_page: 10,
            total: 11,
          }),
        );
      }
      return jsonResponse(
        envelope({ status: "ok", graphs: 3, sequence: 7, routes: 17 }),
      );
    };
    const client = new GraphClient({ transport });
    const listed = await client.list(2, 10);
    assert.equal(listed.data.documents.length, 1);
    assert.equal(listed.data.page, 2);
    assert.equal(listed.data.total, 11);
    const health = await client.health();
    assert.equal(health.data.graphs, 3);
    assert.equal(health.data.sequence, 7);
  });

  it("maps failures to typed errors", async () => {
    const transport: Transport = async () =>
      jsonResponse(
        {
          error: {
            code: "not_found",
            message: "Missing resource",
            details: { path: "id" },
          },
          meta: { request_id: "req-9" },
        },
        404,
      );
    const client = new GraphClient({ transport });
    await assert.rejects(
      () => client.get("missing"),
      (error: unknown) => {
        assert.ok(error instanceof GraphClientError);
        assert.equal(error.code, "not_found");
        assert.equal(error.status, 404);
        assert.equal(error.details.path, "id");
        return true;
      },
    );
  });

  it("rejects malformed replies", async () => {
    const notJson: Transport = async () =>
      new Response("nope", { status: 200 });
    await assert.rejects(
      () => new GraphClient({ transport: notJson }).health(),
      /not JSON/,
    );
    const badEnvelope: Transport = async () => jsonResponse({ meta: {} });
    await assert.rejects(
      () => new GraphClient({ transport: badEnvelope }).health(),
      /data field/,
    );
  });

  it("creates documents through the client", async () => {
    const transport: Transport = async (request) => {
      const body = (await request.json()) as Record<string, unknown>;
      const graph = body.graph as Record<string, unknown>;
      assert.equal(graph.id, "sample");
      return jsonResponse(envelope(documentToWire(sample())), 201);
    };
    const client = new GraphClient({ transport });
    const reply = await client.create(sample());
    assert.equal(reply.data.title, "Sample engagement graph");
  });
});
