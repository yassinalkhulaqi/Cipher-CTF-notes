/**
 * Typed client for the graph intelligence JSON API.
 *
 * The client owns request id generation, envelope unwrapping and decoding of
 * wire payloads (snake_case) into the camelCase models from `types`. A
 * transport is injected so tests and the desktop shell can route requests
 * without a real network stack.
 */

import {
  apiMetaFromWire,
  documentFromWire,
  documentToWire,
  makeApiMeta,
  parseDirection,
  type ApiEnvelope,
  type ApiFailure,
  type ApiMeta,
  type Component,
  type Cycle,
  type Direction,
  type GraphAnalysis,
  type GraphDocument,
  type GraphFilter,
  type GraphLayout,
  type GraphStats,
  type LayoutDirection,
  type LayoutEdge,
  type LayoutNode,
  type LayoutOptions,
  type PathResult,
  type RankingEntry,
  type ValidationIssue,
  type ValidationReport,
} from "./types";

export const GraphRoute = {
  HEALTH: "graph.health",
  CREATE: "graph.create",
  GET: "graph.get",
  LIST: "graph.list",
  DELETE: "graph.delete",
  VALIDATE: "graph.validate",
  ANALYZE: "graph.analyze",
  PATH: "graph.path",
  CYCLES: "graph.cycles",
  COMPONENTS: "graph.components",
  RANKING: "graph.ranking",
  FILTER: "graph.filter",
  SUBGRAPH: "graph.subgraph",
  LAYOUT: "graph.layout",
  NEIGHBORS: "graph.neighbors",
  EXPORT: "graph.export",
  IMPORT: "graph.import",
} as const;
export type GraphRoute = (typeof GraphRoute)[keyof typeof GraphRoute];

export const GRAPH_ROUTES: readonly GraphRoute[] = Object.values(GraphRoute);

export type Transport = (request: Request) => Promise<Response>;

export interface GraphClientOptions {
  readonly transport?: Transport;
  readonly baseUrl?: string;
  readonly version?: string;
  readonly requestPrefix?: string;
}

export interface GraphHealth {
  readonly status: string;
  readonly graphs: number;
  readonly sequence: number;
  readonly routes: number;
}

export interface GraphListResult {
  readonly documents: readonly GraphDocument[];
  readonly page: number;
  readonly perPage: number;
  readonly total: number;
}

export interface CycleReport {
  readonly cycles: readonly Cycle[];
  readonly count: number;
}

export interface ComponentReport {
  readonly components: readonly Component[];
  readonly count: number;
}

export interface RankingReport {
  readonly ranking: readonly RankingEntry[];
  readonly count: number;
}

export interface GraphExport {
  readonly id: string;
  readonly text: string;
  readonly checksum: string;
}

export interface NeighborReport {
  readonly nodeId: string;
  readonly outgoing: readonly string[];
  readonly incoming: readonly string[];
  readonly selfLoops: number;
  readonly total: number;
}

export class GraphClientError extends Error {
  readonly code: string;
  readonly status: number;
  readonly details: Record<string, unknown>;

  constructor(
    code: string,
    message: string,
    status = 0,
    details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "GraphClientError";
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

function asRecord(value: unknown, label: string): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new GraphClientError("invalid_payload", `${label} must be an object`);
  }
  return value as Record<string, unknown>;
}

function asArray(value: unknown, label: string): unknown[] {
  if (!Array.isArray(value)) {
    throw new GraphClientError("invalid_payload", `${label} must be an array`);
  }
  return value;
}

function text(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

function number(value: unknown, fallback = 0): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function boolean(value: unknown, fallback = false): boolean {
  return typeof value === "boolean" ? value : fallback;
}

function textList(value: unknown): string[] {
  return Array.isArray(value) ? value.map((entry) => String(entry)) : [];
}

export function apiMetaToWire(meta: ApiMeta): Record<string, unknown> {
  return {
    request_id: meta.requestId,
    page: meta.page,
    per_page: meta.perPage,
    total: meta.total,
    etag: meta.etag,
    version: meta.version,
  };
}

export function parseEnvelope(body: unknown): ApiEnvelope<unknown> {
  const record = asRecord(body, "Envelope");
  if (!("data" in record)) {
    throw new GraphClientError(
      "invalid_envelope",
      "Envelope requires a data field",
    );
  }
  return { data: record.data, meta: apiMetaFromWire(record.meta) };
}

export function parseFailure(body: unknown): ApiFailure {
  const record = asRecord(body, "Failure");
  const error = asRecord(record.error, "Failure error");
  return {
    error: {
      code: text(error.code, "unknown_error"),
      message: text(error.message, "Request failed"),
      details:
        typeof error.details === "object" && error.details !== null
          ? (error.details as Record<string, unknown>)
          : {},
    },
    meta: apiMetaFromWire(record.meta),
  };
}

export function validationIssueFromWire(raw: unknown): ValidationIssue {
  const record = asRecord(raw, "Validation issue");
  return {
    code: text(record.code, "invalid"),
    message: text(record.message, "Invalid value"),
    path: text(record.path),
  };
}

export function validationReportFromWire(raw: unknown): ValidationReport {
  const record = asRecord(raw, "Validation report");
  const issues = Array.isArray(record.issues)
    ? record.issues.map(validationIssueFromWire)
    : [];
  const warnings =
    typeof record.warnings === "number"
      ? record.warnings
      : issues.filter((entry) => entry.code.startsWith("warning.")).length;
  return {
    ok: boolean(record.ok, issues.length === warnings),
    issues,
    errors: number(record.errors, issues.length - warnings),
    warnings,
  };
}

export function pathResultFromWire(raw: unknown): PathResult {
  const record = asRecord(raw, "Path result");
  return {
    source: text(record.source),
    target: text(record.target),
    found: boolean(record.found),
    path: textList(record.path),
    hops: number(record.hops),
    totalWeight: number(record.total_weight),
    visited: number(record.visited),
  };
}

export function componentFromWire(raw: unknown): Component {
  const record = asRecord(raw, "Component");
  return {
    index: number(record.index),
    nodeIds: textList(record.node_ids),
    edgeCount: number(record.edge_count),
  };
}

export function cycleFromWire(raw: unknown): Cycle {
  const record = asRecord(raw, "Cycle");
  const nodes = textList(record.nodes);
  return { nodes, length: number(record.length, nodes.length) };
}

export function rankingEntryFromWire(raw: unknown): RankingEntry {
  const record = asRecord(raw, "Ranking entry");
  return {
    nodeId: text(record.node_id),
    rank: number(record.rank),
    degree: number(record.degree),
    inDegree: number(record.in_degree),
    outDegree: number(record.out_degree),
    weightedDegree: number(record.weighted_degree),
    influence: number(record.influence),
  };
}

export function graphStatsFromWire(raw: unknown): GraphStats {
  const record = asRecord(raw, "Graph stats");
  return {
    nodeCount: number(record.node_count),
    edgeCount: number(record.edge_count),
    componentCount: number(record.component_count),
    density: number(record.density),
    isolatedNodes: number(record.isolated_nodes),
    selfLoops: number(record.self_loops),
    averageDegree: number(record.average_degree),
    maxDegree: number(record.max_degree),
    totalWeight: number(record.total_weight),
  };
}

export function graphAnalysisFromWire(raw: unknown): GraphAnalysis {
  const record = asRecord(raw, "Graph analysis");
  return {
    graphId: text(record.graph_id),
    stats: graphStatsFromWire(record.stats),
    components: Array.isArray(record.components)
      ? record.components.map(componentFromWire)
      : [],
    cycles: Array.isArray(record.cycles)
      ? record.cycles.map(cycleFromWire)
      : [],
    ranking: Array.isArray(record.ranking)
      ? record.ranking.map(rankingEntryFromWire)
      : [],
    hasCycles: boolean(record.has_cycles),
  };
}

export function layoutNodeFromWire(raw: unknown): LayoutNode {
  const record = asRecord(raw, "Layout node");
  return {
    id: text(record.id),
    label: text(record.label),
    kind: text(record.kind, "other") as LayoutNode["kind"],
    level: number(record.level),
    order: number(record.order),
    x: number(record.x),
    y: number(record.y),
    width: number(record.width),
    height: number(record.height),
  };
}

export function layoutEdgeFromWire(raw: unknown): LayoutEdge {
  const record = asRecord(raw, "Layout edge");
  return {
    source: text(record.source),
    target: text(record.target),
    relation: text(record.relation, "relates") as LayoutEdge["relation"],
    weight: number(record.weight),
    x1: number(record.x1),
    y1: number(record.y1),
    x2: number(record.x2),
    y2: number(record.y2),
  };
}

export function graphLayoutFromWire(raw: unknown): GraphLayout {
  const record = asRecord(raw, "Graph layout");
  return {
    graphId: text(record.graph_id),
    nodes: Array.isArray(record.nodes)
      ? record.nodes.map(layoutNodeFromWire)
      : [],
    edges: Array.isArray(record.edges)
      ? record.edges.map(layoutEdgeFromWire)
      : [],
    width: number(record.width),
    height: number(record.height),
    levels: number(record.levels),
    direction: text(record.direction, "vertical") as LayoutDirection,
  };
}

export function neighborReportFromWire(raw: unknown): NeighborReport {
  const record = asRecord(raw, "Neighbor report");
  return {
    nodeId: text(record.node_id),
    outgoing: textList(record.outgoing),
    incoming: textList(record.incoming),
    selfLoops: number(record.self_loops),
    total: number(record.total),
  };
}

export function filterToWire(filter: GraphFilter): Record<string, unknown> {
  return {
    kinds: [...filter.kinds],
    relations: [...filter.relations],
    min_weight: filter.minWeight,
    tags: [...filter.tags],
    query: filter.query,
  };
}

export function layoutOptionsToWire(
  options: Partial<LayoutOptions>,
): Record<string, unknown> {
  const wire: Record<string, unknown> = {};
  if (options.direction !== undefined) wire.direction = options.direction;
  if (options.nodeWidth !== undefined) wire.node_width = options.nodeWidth;
  if (options.nodeHeight !== undefined) wire.node_height = options.nodeHeight;
  if (options.gapX !== undefined) wire.gap_x = options.gapX;
  if (options.gapY !== undefined) wire.gap_y = options.gapY;
  if (options.margin !== undefined) wire.margin = options.margin;
  return wire;
}

export class GraphClient {
  readonly baseUrl: string;
  readonly version: string;
  readonly requestPrefix: string;
  private readonly transport: Transport;
  private counter = 0;

  constructor(options: GraphClientOptions = {}) {
    this.baseUrl = (options.baseUrl ?? "http://127.0.0.1:8765/v6").replace(
      /\/+$/,
      "",
    );
    this.version = options.version ?? "6.0";
    this.requestPrefix = options.requestPrefix ?? "web";
    this.transport =
      options.transport ??
      ((request: Request): Promise<Response> => {
        if (typeof fetch !== "function") {
          return Promise.reject(
            new GraphClientError(
              "no_transport",
              "No fetch implementation is available",
            ),
          );
        }
        return fetch(request);
      });
  }

  nextRequestId(): string {
    this.counter += 1;
    return `${this.requestPrefix}-${String(this.counter).padStart(6, "0")}`;
  }

  requestUrl(route: string): string {
    return `${this.baseUrl}/${route}`;
  }

  buildRequest(
    route: string,
    payload: unknown = {},
    requestId = this.nextRequestId(),
  ): Request {
    return new Request(this.requestUrl(route), {
      method: "POST",
      headers: {
        "content-type": "application/json",
        accept: "application/json",
        "x-request-id": requestId,
      },
      body: JSON.stringify(payload ?? {}),
    });
  }

  async call(
    route: string,
    payload: unknown = {},
  ): Promise<ApiEnvelope<unknown>> {
    const response = await this.transport(this.buildRequest(route, payload));
    let body: unknown;
    try {
      body = await response.json();
    } catch {
      throw new GraphClientError(
        "invalid_json",
        "Response body is not JSON",
        response.status,
      );
    }
    if (!response.ok) {
      const failure = parseFailure(body);
      throw new GraphClientError(
        failure.error.code,
        failure.error.message,
        response.status,
        failure.error.details,
      );
    }
    return parseEnvelope(body);
  }

  async health(): Promise<ApiEnvelope<GraphHealth>> {
    const envelope = await this.call(GraphRoute.HEALTH);
    const record = asRecord(envelope.data, "Health");
    return {
      data: {
        status: text(record.status, "ok"),
        graphs: number(record.graphs),
        sequence: number(record.sequence),
        routes: number(record.routes),
      },
      meta: envelope.meta,
    };
  }

  async create(document: GraphDocument): Promise<ApiEnvelope<GraphDocument>> {
    const envelope = await this.call(GraphRoute.CREATE, {
      graph: documentToWire(document),
    });
    return { data: documentFromWire(envelope.data), meta: envelope.meta };
  }

  async get(graphId: string): Promise<ApiEnvelope<GraphDocument>> {
    const envelope = await this.call(GraphRoute.GET, { id: graphId });
    return { data: documentFromWire(envelope.data), meta: envelope.meta };
  }

  async list(page = 1, perPage = 50): Promise<ApiEnvelope<GraphListResult>> {
    const envelope = await this.call(GraphRoute.LIST, {
      page,
      per_page: perPage,
    });
    return {
      data: {
        documents: asArray(envelope.data, "Graph list").map(documentFromWire),
        page: envelope.meta.page,
        perPage: envelope.meta.perPage,
        total: envelope.meta.total,
      },
      meta: envelope.meta,
    };
  }

  async remove(
    graphId: string,
  ): Promise<ApiEnvelope<{ id: string; deleted: boolean }>> {
    const envelope = await this.call(GraphRoute.DELETE, { id: graphId });
    const record = asRecord(envelope.data, "Delete result");
    return {
      data: { id: text(record.id), deleted: boolean(record.deleted) },
      meta: envelope.meta,
    };
  }

  async validate(
    graphId: string,
    options: Record<string, unknown> = {},
  ): Promise<ApiEnvelope<ValidationReport>> {
    const envelope = await this.call(GraphRoute.VALIDATE, {
      id: graphId,
      options,
    });
    return {
      data: validationReportFromWire(envelope.data),
      meta: envelope.meta,
    };
  }

  async analyze(
    graphId: string,
    cycleLimit = 100,
  ): Promise<ApiEnvelope<GraphAnalysis>> {
    const envelope = await this.call(GraphRoute.ANALYZE, {
      id: graphId,
      cycle_limit: cycleLimit,
    });
    return { data: graphAnalysisFromWire(envelope.data), meta: envelope.meta };
  }

  async path(
    graphId: string,
    source: string,
    target: string,
  ): Promise<ApiEnvelope<PathResult>> {
    const envelope = await this.call(GraphRoute.PATH, {
      id: graphId,
      source,
      target,
    });
    return { data: pathResultFromWire(envelope.data), meta: envelope.meta };
  }

  async cycles(
    graphId: string,
    limit = 100,
  ): Promise<ApiEnvelope<CycleReport>> {
    const envelope = await this.call(GraphRoute.CYCLES, { id: graphId, limit });
    const record = asRecord(envelope.data, "Cycle report");
    const cycles = Array.isArray(record.cycles)
      ? record.cycles.map(cycleFromWire)
      : [];
    return {
      data: { cycles, count: number(record.count, cycles.length) },
      meta: envelope.meta,
    };
  }

  async components(graphId: string): Promise<ApiEnvelope<ComponentReport>> {
    const envelope = await this.call(GraphRoute.COMPONENTS, { id: graphId });
    const record = asRecord(envelope.data, "Component report");
    const components = Array.isArray(record.components)
      ? record.components.map(componentFromWire)
      : [];
    return {
      data: { components, count: number(record.count, components.length) },
      meta: envelope.meta,
    };
  }

  async ranking(
    graphId: string,
    limit = 50,
  ): Promise<ApiEnvelope<RankingReport>> {
    const envelope = await this.call(GraphRoute.RANKING, {
      id: graphId,
      limit,
    });
    const record = asRecord(envelope.data, "Ranking report");
    const ranking = Array.isArray(record.ranking)
      ? record.ranking.map(rankingEntryFromWire)
      : [];
    return {
      data: { ranking, count: number(record.count, ranking.length) },
      meta: envelope.meta,
    };
  }

  async filter(
    graphId: string,
    filter: GraphFilter,
  ): Promise<ApiEnvelope<GraphDocument>> {
    const envelope = await this.call(GraphRoute.FILTER, {
      id: graphId,
      filter: filterToWire(filter),
    });
    return { data: documentFromWire(envelope.data), meta: envelope.meta };
  }

  async subgraph(
    graphId: string,
    nodes: readonly string[],
    radius = 0,
  ): Promise<ApiEnvelope<GraphDocument>> {
    const envelope = await this.call(GraphRoute.SUBGRAPH, {
      id: graphId,
      nodes,
      radius,
    });
    return { data: documentFromWire(envelope.data), meta: envelope.meta };
  }

  async layout(
    graphId: string,
    options: Partial<LayoutOptions> = {},
  ): Promise<ApiEnvelope<GraphLayout>> {
    const envelope = await this.call(GraphRoute.LAYOUT, {
      id: graphId,
      options: layoutOptionsToWire(options),
    });
    return { data: graphLayoutFromWire(envelope.data), meta: envelope.meta };
  }

  async neighbors(
    graphId: string,
    node: string,
    direction: Direction = "out",
  ): Promise<ApiEnvelope<NeighborReport>> {
    const envelope = await this.call(GraphRoute.NEIGHBORS, {
      id: graphId,
      node,
      direction: parseDirection(direction),
    });
    return { data: neighborReportFromWire(envelope.data), meta: envelope.meta };
  }

  async exportGraph(graphId: string): Promise<ApiEnvelope<GraphExport>> {
    const envelope = await this.call(GraphRoute.EXPORT, { id: graphId });
    const record = asRecord(envelope.data, "Export");
    return {
      data: {
        id: text(record.id),
        text: text(record.text),
        checksum: text(record.checksum),
      },
      meta: envelope.meta,
    };
  }

  async importText(textValue: string): Promise<ApiEnvelope<GraphDocument>> {
    const envelope = await this.call(GraphRoute.IMPORT, { text: textValue });
    return { data: documentFromWire(envelope.data), meta: envelope.meta };
  }
}

export function defaultGraphMeta(): ApiMeta {
  return makeApiMeta();
}
