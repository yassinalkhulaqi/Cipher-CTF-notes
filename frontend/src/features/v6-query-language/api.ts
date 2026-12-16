/**
 * Typed API client for the v6 query-language routes.
 *
 * The client is transport-agnostic: hand it a function that turns a
 * {@link QueryRequest} into an {@link ApiReply} (loopback HTTP, an in-memory
 * router, or a test double) and it validates and decodes the wire payloads.
 * Error replies become {@link QueryApiError} with the backend's stable code,
 * details and structured issues.
 */

import {
  API_VERSION,
  MAX_QUERY_LENGTH,
  type ApiErrorBody,
  type ApiMeta,
  type ApiReply,
  type Cluster,
  type ClusterReport,
  type ComparisonOperator,
  type EvaluationResult,
  type Facet,
  type FacetValue,
  type FieldVocabulary,
  type Match,
  type QueryDocument,
  type QueryNode,
  type QueryRecord,
  type QueryStats,
  type RecordValue,
  type SavedSearch,
  type ScalarValue,
  type Suggestion,
  type ValidationIssue,
} from "./types";
import { COMPARISON_OPERATORS, isFieldName, isScalar } from "./types";

export const QUERY_ROUTES = {
  parse: "query.parse",
  execute: "query.execute",
  facets: "query.facets",
  cluster: "query.cluster",
  suggest: "query.suggest",
  savedList: "query.saved.list",
  savedSave: "query.saved.save",
  savedUpdate: "query.saved.update",
  savedDelete: "query.saved.delete",
  savedPin: "query.saved.pin",
  savedRun: "query.saved.run",
  vocabularyList: "query.vocabulary.list",
  vocabularySet: "query.vocabulary.set",
  history: "query.history",
  health: "query.health",
  validate: "query.validate",
} as const;

export type QueryRoute = (typeof QUERY_ROUTES)[keyof typeof QUERY_ROUTES];

export interface QueryRequest {
  readonly route: QueryRoute | string;
  readonly payload: Readonly<Record<string, unknown>>;
}

/** A transport resolves one request into one API reply. */
export type QueryTransport = (
  request: QueryRequest,
) => ApiReply | Promise<ApiReply>;

/** Raised when the backend replies with an error envelope. */
export class QueryApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Readonly<Record<string, unknown>>;
  readonly issues: readonly ValidationIssue[];

  constructor(
    status: number,
    code: string,
    message: string,
    details: Readonly<Record<string, unknown>> = {},
  ) {
    super(message);
    this.name = "QueryApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.issues = decodeIssues(details);
  }

  asBody(): ApiErrorBody {
    return { code: this.code, message: this.message, details: this.details };
  }
}

export interface ExecuteResponse {
  readonly result: EvaluationResult;
  readonly facets: readonly Facet[];
  readonly clusters: ClusterReport | null;
}

export interface FacetsResponse {
  readonly expression: string;
  readonly facets: readonly Facet[];
}

export interface ClusterResponse {
  readonly expression: string;
  readonly clusters: ClusterReport;
}

export interface SuggestResponse {
  readonly prefix: string;
  readonly suggestions: readonly Suggestion[];
}

export interface SavedListResponse {
  readonly items: readonly SavedSearch[];
  readonly page: number;
  readonly perPage: number;
  readonly total: number;
}

export interface HistoryResponse {
  readonly history: readonly string[];
  readonly recent: readonly string[];
}

export interface HealthResponse {
  readonly status: string;
  readonly saved: number;
  readonly pinned: number;
  readonly nextId: number;
  readonly vocabularyFields: number;
  readonly vocabularyValues: number;
  readonly history: number;
  readonly maxQueryLength: number;
}

export interface ExecuteOptions {
  readonly facetFields?: readonly string[];
  readonly clusterField?: string;
}

/** The typed surface consumed by React components. */
export interface QueryClient {
  parse(query: string): Promise<QueryDocument>;
  execute(
    query: string,
    records: readonly QueryRecord[],
    options?: ExecuteOptions,
  ): Promise<ExecuteResponse>;
  facets(
    query: string,
    records: readonly QueryRecord[],
    fields?: readonly string[],
  ): Promise<FacetsResponse>;
  cluster(
    query: string,
    records: readonly QueryRecord[],
    field: string,
  ): Promise<ClusterResponse>;
  suggest(prefix: string, limit?: number): Promise<SuggestResponse>;
  savedList(page?: number, perPage?: number): Promise<SavedListResponse>;
  savedSave(
    name: string,
    query: string,
    pinned?: boolean,
  ): Promise<SavedSearch>;
  savedUpdate(
    id: number,
    patch: Readonly<Record<string, unknown>>,
  ): Promise<SavedSearch>;
  savedDelete(
    id: number,
  ): Promise<{ readonly id: number; readonly deleted: boolean }>;
  savedPin(id: number, pinned?: boolean): Promise<SavedSearch>;
  savedRun(
    id: number,
    records: readonly QueryRecord[],
    options?: ExecuteOptions,
  ): Promise<ExecuteResponse>;
  vocabularyList(): Promise<FieldVocabulary>;
  vocabularySet(
    field: string,
    values: readonly string[],
  ): Promise<{
    readonly field: string;
    readonly values: readonly string[];
  }>;
  history(limit?: number): Promise<HistoryResponse>;
  health(): Promise<HealthResponse>;
  validate(query: unknown): Promise<unknown>;
}

type JsonObject = Record<string, unknown>;

function isObject(value: unknown): value is JsonObject {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function asString(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

function asNumber(value: unknown, fallback = 0): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function asArray(value: unknown): readonly unknown[] {
  return Array.isArray(value) ? value : [];
}

function asObject(value: unknown, label: string): JsonObject {
  if (!isObject(value))
    throw new QueryApiError(
      0,
      "invalid_envelope",
      `${label} must be an object`,
    );
  return value;
}

/** Format a monotonic request id. */
export function requestId(sequence: number): string {
  if (!Number.isInteger(sequence) || sequence < 1) {
    throw new RangeError("request sequence must be a positive integer");
  }
  return `req-${String(sequence).padStart(6, "0")}`;
}

/** Decode snake_case metadata into the camelCase client shape. */
export function decodeMeta(raw: unknown): ApiMeta {
  const source = asObject(raw, "meta");
  return {
    requestId: asString(source.request_id),
    version: asString(source.version, API_VERSION),
    page: asNumber(source.page, 1),
    perPage: asNumber(source.per_page, 50),
    total: asNumber(source.total, 0),
    etag: asString(source.etag),
  };
}

/** Decode the metadata of a reply. */
export function decodeReplyMeta(reply: ApiReply): ApiMeta {
  return decodeMeta(reply.body.meta);
}

function decodeIssues(
  details: Readonly<Record<string, unknown>>,
): readonly ValidationIssue[] {
  return asArray(details.issues).flatMap((entry) => {
    if (!isObject(entry)) return [];
    const position =
      typeof entry.position === "number" ? entry.position : undefined;
    const base: ValidationIssue = {
      code: asString(entry.code, "invalid"),
      message: asString(entry.message, "Invalid value"),
      path: asString(entry.path),
    };
    return [position === undefined ? base : { ...base, position }];
  });
}

/** Unwrap a success envelope or throw a typed error. */
export function unwrapReply<T>(reply: ApiReply): T {
  if (reply.status < 200 || reply.status >= 300) {
    const error = reply.body.error;
    if (isObject(error)) {
      throw new QueryApiError(
        reply.status,
        asString(error.code, "error"),
        asString(error.message, "Request failed"),
        isObject(error.details) ? error.details : {},
      );
    }
    throw new QueryApiError(reply.status, "error", "Request failed");
  }
  if (!("data" in reply.body)) {
    throw new QueryApiError(
      reply.status,
      "invalid_envelope",
      "Reply has no data",
    );
  }
  return reply.body.data as T;
}

/** Wrap a synchronous route handler as a transport. */
export function createMemoryTransport(
  handler: (
    route: string,
    payload: Readonly<Record<string, unknown>>,
  ) => ApiReply,
): QueryTransport {
  return (request) => handler(request.route, request.payload);
}

function decodeScalar(value: unknown): ScalarValue {
  if (isScalar(value)) return value;
  throw new QueryApiError(0, "invalid_envelope", "Expected a scalar value");
}

function decodeNode(raw: unknown): QueryNode {
  const source = asObject(raw, "ast");
  const kind = asString(source.kind);
  if (kind === "comparison") {
    const operator = asString(source.operator) as ComparisonOperator;
    if (!COMPARISON_OPERATORS.includes(operator)) {
      throw new QueryApiError(
        0,
        "invalid_envelope",
        `Unknown operator: ${operator}`,
      );
    }
    const field = asString(source.field);
    if (!isFieldName(field))
      throw new QueryApiError(0, "invalid_envelope", "Invalid field");
    return {
      kind: "comparison",
      field,
      operator,
      value: decodeScalar(source.value),
      position: asNumber(source.position),
    };
  }
  if (kind === "membership") {
    const field = asString(source.field);
    if (!isFieldName(field))
      throw new QueryApiError(0, "invalid_envelope", "Invalid field");
    return {
      kind: "membership",
      field,
      values: asArray(source.values).map(decodeScalar),
      position: asNumber(source.position),
    };
  }
  if (kind === "boolean") {
    const operator = asString(source.operator);
    if (operator !== "and" && operator !== "or") {
      throw new QueryApiError(
        0,
        "invalid_envelope",
        "Invalid boolean operator",
      );
    }
    return {
      kind: "boolean",
      operator,
      operands: asArray(source.operands).map(decodeNode),
    };
  }
  if (kind === "not") {
    return {
      kind: "not",
      operand: decodeNode(source.operand),
      position: asNumber(source.position),
    };
  }
  throw new QueryApiError(0, "invalid_envelope", `Unknown AST node: ${kind}`);
}

function decodeStats(raw: unknown): QueryStats {
  const source = asObject(raw, "stats");
  return {
    terms: asNumber(source.terms),
    comparisons: asNumber(source.comparisons),
    memberships: asNumber(source.memberships),
    booleanOps: asNumber(source.boolean_ops),
    negations: asNumber(source.negations),
    depth: asNumber(source.depth),
    fields: asArray(source.fields).map((entry) => asString(entry)),
  };
}

/** Decode a parse-route payload into a query document. */
export function decodeQueryDocument(raw: unknown): QueryDocument {
  const source = asObject(raw, "query");
  return {
    expression: asString(source.expression),
    normalized: asString(source.normalized),
    termCount: asNumber(source.term_count),
    fields: asArray(source.fields).map((entry) => asString(entry)),
    stats: decodeStats(source.stats),
    ast: decodeNode(source.ast),
  };
}

function decodeRecord(raw: unknown): QueryRecord {
  const source = asObject(raw, "record");
  const record: Record<string, RecordValue> = {};
  for (const [key, value] of Object.entries(source)) {
    if (value === null) {
      record[key] = null;
      continue;
    }
    if (!isScalar(value)) {
      throw new QueryApiError(
        0,
        "invalid_envelope",
        `Unsupported record value: ${key}`,
      );
    }
    record[key] = value;
  }
  return record;
}

function decodeMatch(raw: unknown): Match {
  const source = asObject(raw, "match");
  return { index: asNumber(source.index), record: decodeRecord(source.record) };
}

/** Decode an evaluation result payload. */
export function decodeEvaluationResult(raw: unknown): EvaluationResult {
  const source = asObject(raw, "result");
  return {
    expression: asString(source.expression),
    normalized: asString(source.normalized),
    scanned: asNumber(source.scanned),
    matches: asArray(source.matches).map(decodeMatch),
  };
}

function decodeFacetValue(raw: unknown): FacetValue {
  const source = asObject(raw, "facet value");
  return { value: asString(source.value), count: asNumber(source.count) };
}

/** Decode one facet payload. */
export function decodeFacet(raw: unknown): Facet {
  const source = asObject(raw, "facet");
  return {
    field: asString(source.field),
    values: asArray(source.values).map(decodeFacetValue),
    missing: asNumber(source.missing),
    distinct: asNumber(source.distinct),
    total: asNumber(source.total),
  };
}

function decodeCluster(raw: unknown): Cluster {
  const source = asObject(raw, "cluster");
  return {
    key: asString(source.key),
    count: asNumber(source.count),
    samples: asArray(source.samples).map((entry) => asNumber(entry)),
  };
}

/** Decode a cluster report payload. */
export function decodeClusterReport(raw: unknown): ClusterReport {
  const source = asObject(raw, "clusters");
  return {
    field: asString(source.field),
    clusters: asArray(source.clusters).map(decodeCluster),
    missing: asNumber(source.missing),
    distinct: asNumber(source.distinct),
    total: asNumber(source.total),
  };
}

/** Decode one suggestion payload. */
export function decodeSuggestion(raw: unknown): Suggestion {
  const source = asObject(raw, "suggestion");
  const kind = asString(source.kind) === "value" ? "value" : "field";
  return {
    field: asString(source.field),
    kind,
    value: typeof source.value === "string" ? source.value : null,
    label: asString(source.label),
    insertText: asString(source.insert_text),
    score: asNumber(source.score),
  };
}

/** Decode one saved-search payload. */
export function decodeSavedSearch(raw: unknown): SavedSearch {
  const source = asObject(raw, "saved search");
  return {
    id: asNumber(source.id),
    name: asString(source.name),
    query: asString(source.query),
    pinned: source.pinned === true,
  };
}

function decodeVocabulary(raw: unknown): FieldVocabulary {
  const source = asObject(raw, "vocabulary");
  const fields = isObject(source.fields) ? source.fields : source;
  const vocabulary: Record<string, readonly string[]> = {};
  for (const [key, value] of Object.entries(fields)) {
    vocabulary[key] = asArray(value).map((entry) => asString(entry));
  }
  return vocabulary;
}

function decodeExecution(raw: unknown): ExecuteResponse {
  const source = asObject(raw, "execution");
  return {
    result: decodeEvaluationResult(source.result),
    facets: asArray(source.facets).map(decodeFacet),
    clusters:
      source.clusters === null ? null : decodeClusterReport(source.clusters),
  };
}

function optionalFields(options: ExecuteOptions | undefined): JsonObject {
  const payload: JsonObject = {};
  if (options?.facetFields !== undefined)
    payload.facet_fields = [...options.facetFields];
  if (options?.clusterField !== undefined)
    payload.cluster_field = options.clusterField;
  return payload;
}

/** Build a typed client over any transport. */
export function createQueryClient(transport: QueryTransport): QueryClient {
  const send = async <T>(
    route: QueryRoute,
    payload: Readonly<Record<string, unknown>> = {},
  ): Promise<{ readonly data: T; readonly reply: ApiReply }> => {
    const reply = await transport({ route, payload });
    return { data: unwrapReply<T>(reply), reply };
  };

  return {
    async parse(query) {
      const { data } = await send<unknown>(QUERY_ROUTES.parse, { query });
      return decodeQueryDocument(data);
    },
    async execute(query, records, options) {
      const { data } = await send<unknown>(QUERY_ROUTES.execute, {
        query,
        records,
        ...optionalFields(options),
      });
      return decodeExecution(data);
    },
    async facets(query, records, fields = []) {
      const { data } = await send<unknown>(QUERY_ROUTES.facets, {
        query,
        records,
        fields,
      });
      const source = asObject(data, "facets");
      return {
        expression: asString(source.expression),
        facets: asArray(source.facets).map(decodeFacet),
      };
    },
    async cluster(query, records, field) {
      const { data } = await send<unknown>(QUERY_ROUTES.cluster, {
        query,
        records,
        field,
      });
      const source = asObject(data, "clusters");
      return {
        expression: asString(source.expression),
        clusters: decodeClusterReport(source.clusters),
      };
    },
    async suggest(prefix, limit = 10) {
      const { data } = await send<unknown>(QUERY_ROUTES.suggest, {
        prefix,
        limit,
      });
      const source = asObject(data, "suggestions");
      return {
        prefix: asString(source.prefix),
        suggestions: asArray(source.suggestions).map(decodeSuggestion),
      };
    },
    async savedList(page = 1, perPage = 50) {
      const { data, reply } = await send<readonly unknown[]>(
        QUERY_ROUTES.savedList,
        {
          page,
          per_page: perPage,
        },
      );
      const meta = decodeReplyMeta(reply);
      return {
        items: data.map(decodeSavedSearch),
        page: meta.page,
        perPage: meta.perPage,
        total: meta.total,
      };
    },
    async savedSave(name, query, pinned = false) {
      const { data } = await send<unknown>(QUERY_ROUTES.savedSave, {
        name,
        query,
        pinned,
      });
      return decodeSavedSearch(data);
    },
    async savedUpdate(id, patch) {
      const { data } = await send<unknown>(QUERY_ROUTES.savedUpdate, {
        id,
        patch,
      });
      return decodeSavedSearch(data);
    },
    async savedDelete(id) {
      const { data } = await send<unknown>(QUERY_ROUTES.savedDelete, { id });
      const source = asObject(data, "deleted");
      return { id: asNumber(source.id), deleted: source.deleted === true };
    },
    async savedPin(id, pinned) {
      const payload: JsonObject = { id };
      if (pinned !== undefined) payload.pinned = pinned;
      const { data } = await send<unknown>(QUERY_ROUTES.savedPin, payload);
      return decodeSavedSearch(data);
    },
    async savedRun(id, records, options) {
      const { data } = await send<unknown>(QUERY_ROUTES.savedRun, {
        id,
        records,
        ...optionalFields(options),
      });
      return decodeExecution(data);
    },
    async vocabularyList() {
      const { data } = await send<unknown>(QUERY_ROUTES.vocabularyList);
      return decodeVocabulary(data);
    },
    async vocabularySet(field, values) {
      const { data } = await send<unknown>(QUERY_ROUTES.vocabularySet, {
        field,
        values,
      });
      const source = asObject(data, "vocabulary");
      return {
        field: asString(source.field),
        values: asArray(source.values).map((entry) => asString(entry)),
      };
    },
    async history(limit = 10) {
      const { data } = await send<unknown>(QUERY_ROUTES.history, { limit });
      const source = asObject(data, "history");
      return {
        history: asArray(source.history).map((entry) => asString(entry)),
        recent: asArray(source.recent).map((entry) => asString(entry)),
      };
    },
    async health() {
      const { data } = await send<unknown>(QUERY_ROUTES.health);
      const source = asObject(data, "health");
      return {
        status: asString(source.status),
        saved: asNumber(source.saved),
        pinned: asNumber(source.pinned),
        nextId: asNumber(source.next_id),
        vocabularyFields: asNumber(source.vocabulary_fields),
        vocabularyValues: asNumber(source.vocabulary_values),
        history: asNumber(source.history),
        maxQueryLength: asNumber(source.max_query_length, MAX_QUERY_LENGTH),
      };
    },
    async validate(query) {
      const { data } = await send<unknown>(QUERY_ROUTES.validate, { query });
      return data;
    },
  };
}
