/**
 * Typed client for the v6 search JSON API.
 *
 * The client owns request-id generation, envelope unwrapping and decoding of
 * wire payloads (snake_case) into the camelCase models from `types`. A
 * transport is injected, so tests and the desktop shell can route requests
 * without a real network stack.
 */

import {
  API_VERSION,
  DEFAULT_LIMIT,
  DEFAULT_SNIPPET_LENGTH,
  FacetKind,
  MAX_SUGGESTIONS,
  parseFacetKind,
  parseRankingMode,
  type ApiEnvelope,
  type ApiFailure,
  type ApiMeta,
  type Facet,
  type IndexStats,
  type RankingConfig,
  type SearchDocument,
  type SearchHit,
  type SearchResult,
  type Snippet,
  type Suggestion,
  type ValidationIssue,
} from "./types";

export const SearchRoute = {
  HEALTH: "search.health",
  DOCUMENT_ADD: "search.document.add",
  DOCUMENT_UPDATE: "search.document.update",
  DOCUMENT_DELETE: "search.document.delete",
  DOCUMENT_GET: "search.document.get",
  DOCUMENT_LIST: "search.document.list",
  QUERY: "search.query",
  SUGGEST: "search.suggest",
  STATS: "search.stats",
  FACETS: "search.facets",
  SNAPSHOT: "search.snapshot",
  RESTORE: "search.restore",
  VALIDATE: "search.validate",
} as const;
export type SearchRoute = (typeof SearchRoute)[keyof typeof SearchRoute];

export const SEARCH_ROUTES: readonly SearchRoute[] = Object.values(SearchRoute);

export type Transport = (request: Request) => Promise<Response>;

export interface SearchClientOptions {
  readonly transport?: Transport;
  readonly baseUrl?: string;
  readonly version?: string;
  readonly requestPrefix?: string;
}

export interface DocumentInput {
  readonly id: string;
  readonly title: string;
  readonly body?: string;
  readonly tags?: readonly string[];
  readonly fields?: Readonly<Record<string, string>>;
}

export interface SearchHealth {
  readonly status: string;
  readonly documentCount: number;
  readonly termCount: number;
  readonly postingCount: number;
  readonly revision: number;
  readonly checksum: string;
  readonly analyzer: Record<string, unknown>;
}

export interface DocumentListResult {
  readonly documents: readonly SearchDocument[];
  readonly page: number;
  readonly perPage: number;
  readonly total: number;
}

export interface FacetReply {
  readonly query: string;
  readonly facets: readonly Facet[];
}

export interface SuggestReply {
  readonly term: string;
  readonly suggestions: readonly Suggestion[];
}

export interface SnapshotPayload {
  readonly schema: string;
  readonly revision: number;
  readonly documents: readonly SearchDocument[];
  readonly checksum: string;
}

export interface RestoreReceipt {
  readonly restored: number;
  readonly revision: number;
}

export interface ValidateReply {
  readonly ok: boolean;
  readonly documentCount: number;
  readonly issues: readonly ValidationIssue[];
}

export interface QueryOptions {
  readonly limit?: number;
  readonly ranking?: RankingConfig;
  readonly facetKinds?: readonly FacetKind[];
  readonly snippetLength?: number;
  readonly snippetField?: string;
}

export class SearchClientError extends Error {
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
    this.name = "SearchClientError";
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

function asRecord(value: unknown, label: string): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new SearchClientError(
      "invalid_payload",
      `${label} must be an object`,
    );
  }
  return value as Record<string, unknown>;
}

function asArray(value: unknown, label: string): unknown[] {
  if (!Array.isArray(value)) {
    throw new SearchClientError("invalid_payload", `${label} must be an array`);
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

function stringMap(value: unknown): Record<string, string> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    return {};
  }
  const entries = Object.entries(value as Record<string, unknown>)
    .filter(([, entry]) => typeof entry === "string")
    .map(([key, entry]) => [key, entry as string] as const);
  return Object.fromEntries(entries);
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

export function apiMetaFromWire(raw: unknown): ApiMeta {
  const record =
    typeof raw === "object" && raw !== null
      ? (raw as Record<string, unknown>)
      : {};
  return {
    requestId: text(record.request_id),
    page: number(record.page, 1),
    perPage: number(record.per_page, 50),
    total: number(record.total),
    etag: text(record.etag),
    version: text(record.version, API_VERSION),
  };
}

export function parseEnvelope(body: unknown): ApiEnvelope<unknown> {
  const record = asRecord(body, "Envelope");
  if (!("data" in record)) {
    throw new SearchClientError(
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

export function snippetFromWire(raw: unknown): Snippet {
  const record = asRecord(raw, "Snippet");
  const spans = Array.isArray(record.spans)
    ? record.spans.map((entry) => {
        const span = asRecord(entry, "Highlight span");
        return {
          start: number(span.start),
          end: number(span.end),
          term: text(span.term),
        };
      })
    : [];
  return {
    text: text(record.text),
    spans,
    truncatedStart: boolean(record.truncated_start),
    truncatedEnd: boolean(record.truncated_end),
  };
}

export function hitFromWire(raw: unknown): SearchHit {
  const record = asRecord(raw, "Search hit");
  const breakdown = asRecord(record.breakdown ?? {}, "Score breakdown");
  return {
    docId: text(record.doc_id),
    title: text(record.title),
    score: number(record.score),
    matchedTerms: textList(record.matched_terms),
    tags: textList(record.tags),
    fields: textList(record.fields),
    snippet: snippetFromWire(record.snippet ?? {}),
    breakdown: {
      bm25: number(breakdown.bm25),
      title: number(breakdown.title),
      tag: number(breakdown.tag),
      field: number(breakdown.field),
      total: number(breakdown.total),
    },
    revision: number(record.revision, 1),
  };
}

export function facetFromWire(raw: unknown): Facet {
  const record = asRecord(raw, "Facet");
  const values = Array.isArray(record.values)
    ? record.values.map((entry) => {
        const value = asRecord(entry, "Facet value");
        return { value: text(value.value), count: number(value.count) };
      })
    : [];
  return {
    name: text(record.name),
    kind: parseFacetKind(text(record.kind, FacetKind.TAG)),
    values,
  };
}

export function resultFromWire(raw: unknown): SearchResult {
  const record = asRecord(raw, "Search result");
  return {
    query: text(record.query),
    hits: Array.isArray(record.hits) ? record.hits.map(hitFromWire) : [],
    total: number(record.total),
    facets: Array.isArray(record.facets)
      ? record.facets.map(facetFromWire)
      : [],
    suggestions: textList(record.suggestions),
    revision: number(record.revision),
  };
}

export function statsFromWire(raw: unknown): IndexStats {
  const record = asRecord(raw, "Index stats");
  return {
    documentCount: number(record.document_count),
    termCount: number(record.term_count),
    postingCount: number(record.posting_count),
    totalTokens: number(record.total_tokens),
    averageLength: number(record.average_length),
    maxLength: number(record.max_length),
    revision: number(record.revision),
    checksum: text(record.checksum),
  };
}

export function documentFromWire(raw: unknown): SearchDocument {
  const record = asRecord(raw, "Document");
  return {
    id: text(record.id),
    title: text(record.title),
    body: text(record.body),
    tags: textList(record.tags),
    fields: stringMap(record.fields),
    revision: number(record.revision, 1),
    sequence: number(record.sequence, 1),
  };
}

export function suggestionFromWire(raw: unknown): Suggestion {
  const record = asRecord(raw, "Suggestion");
  return {
    term: text(record.term),
    distance: number(record.distance),
    documentFrequency: number(record.document_frequency),
    score: number(record.score),
  };
}

export function rankingToWire(ranking: RankingConfig): Record<string, unknown> {
  return {
    mode: ranking.mode,
    k1: ranking.k1,
    b: ranking.b,
    title_boost: ranking.titleBoost,
    tag_boost: ranking.tagBoost,
    field_boost: ranking.fieldBoost,
  };
}

export function rankingFromWire(raw: unknown): RankingConfig {
  const record = asRecord(raw, "Ranking config");
  return {
    mode: parseRankingMode(text(record.mode, "bm25")),
    k1: number(record.k1, 1.2),
    b: number(record.b, 0.75),
    titleBoost: number(record.title_boost, 2),
    tagBoost: number(record.tag_boost, 1.5),
    fieldBoost: number(record.field_boost, 1.2),
  };
}

export function documentInputToWire(
  input: DocumentInput,
): Record<string, unknown> {
  return {
    id: input.id,
    title: input.title,
    body: input.body ?? "",
    tags: [...(input.tags ?? [])],
    fields: { ...(input.fields ?? {}) },
  };
}

export function queryOptionsToWire(
  options: QueryOptions,
): Record<string, unknown> {
  const wire: Record<string, unknown> = {
    limit: options.limit ?? DEFAULT_LIMIT,
    facet_kinds: [...(options.facetKinds ?? [FacetKind.TAG, FacetKind.FIELD])],
    snippet_length: options.snippetLength ?? DEFAULT_SNIPPET_LENGTH,
    snippet_field: options.snippetField ?? "body",
  };
  if (options.ranking) wire.ranking = rankingToWire(options.ranking);
  return wire;
}

export class SearchClient {
  readonly baseUrl: string;
  readonly version: string;
  readonly requestPrefix: string;
  private readonly transport: Transport;
  private counter = 0;

  constructor(options: SearchClientOptions = {}) {
    this.baseUrl = (options.baseUrl ?? "http://127.0.0.1:8765/v6").replace(
      /\/+$/,
      "",
    );
    this.version = options.version ?? API_VERSION;
    this.requestPrefix = options.requestPrefix ?? "web";
    this.transport =
      options.transport ??
      ((request: Request): Promise<Response> => {
        if (typeof fetch !== "function") {
          return Promise.reject(
            new SearchClientError(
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
      throw new SearchClientError(
        "invalid_json",
        "Response body is not JSON",
        response.status,
      );
    }
    if (!response.ok) {
      const failure = parseFailure(body);
      throw new SearchClientError(
        failure.error.code,
        failure.error.message,
        response.status,
        failure.error.details,
      );
    }
    return parseEnvelope(body);
  }

  async health(): Promise<ApiEnvelope<SearchHealth>> {
    const envelope = await this.call(SearchRoute.HEALTH);
    const record = asRecord(envelope.data, "Health");
    return {
      data: {
        status: text(record.status, "ok"),
        documentCount: number(record.document_count),
        termCount: number(record.term_count),
        postingCount: number(record.posting_count),
        revision: number(record.revision),
        checksum: text(record.checksum),
        analyzer:
          typeof record.analyzer === "object" && record.analyzer !== null
            ? (record.analyzer as Record<string, unknown>)
            : {},
      },
      meta: envelope.meta,
    };
  }

  async addDocument(
    input: DocumentInput,
  ): Promise<ApiEnvelope<SearchDocument>> {
    const envelope = await this.call(
      SearchRoute.DOCUMENT_ADD,
      documentInputToWire(input),
    );
    return { data: documentFromWire(envelope.data), meta: envelope.meta };
  }

  async updateDocument(
    id: string,
    patch: Partial<Omit<DocumentInput, "id">>,
  ): Promise<ApiEnvelope<SearchDocument>> {
    const wire: Record<string, unknown> = { id, patch: { ...patch } };
    const envelope = await this.call(SearchRoute.DOCUMENT_UPDATE, wire);
    return { data: documentFromWire(envelope.data), meta: envelope.meta };
  }

  async removeDocument(
    id: string,
  ): Promise<ApiEnvelope<{ id: string; deleted: boolean }>> {
    const envelope = await this.call(SearchRoute.DOCUMENT_DELETE, { id });
    const record = asRecord(envelope.data, "Delete result");
    return {
      data: { id: text(record.id), deleted: boolean(record.deleted) },
      meta: envelope.meta,
    };
  }

  async getDocument(id: string): Promise<ApiEnvelope<SearchDocument>> {
    const envelope = await this.call(SearchRoute.DOCUMENT_GET, { id });
    return { data: documentFromWire(envelope.data), meta: envelope.meta };
  }

  async listDocuments(
    page = 1,
    perPage = 50,
  ): Promise<ApiEnvelope<DocumentListResult>> {
    const envelope = await this.call(SearchRoute.DOCUMENT_LIST, {
      page,
      per_page: perPage,
    });
    return {
      data: {
        documents: asArray(envelope.data, "Document list").map(
          documentFromWire,
        ),
        page: envelope.meta.page,
        perPage: envelope.meta.perPage,
        total: envelope.meta.total,
      },
      meta: envelope.meta,
    };
  }

  async query(
    text: string,
    options: QueryOptions = {},
  ): Promise<ApiEnvelope<SearchResult>> {
    const envelope = await this.call(SearchRoute.QUERY, {
      query: text,
      ...queryOptionsToWire(options),
    });
    return { data: resultFromWire(envelope.data), meta: envelope.meta };
  }

  async suggest(
    term: string,
    maxDistance = 2,
    limit = MAX_SUGGESTIONS,
  ): Promise<ApiEnvelope<SuggestReply>> {
    const envelope = await this.call(SearchRoute.SUGGEST, {
      term,
      max_distance: maxDistance,
      limit,
    });
    const record = asRecord(envelope.data, "Suggestion reply");
    return {
      data: {
        term: text(record.term),
        suggestions: Array.isArray(record.suggestions)
          ? record.suggestions.map(suggestionFromWire)
          : [],
      },
      meta: envelope.meta,
    };
  }

  async stats(): Promise<ApiEnvelope<IndexStats>> {
    const envelope = await this.call(SearchRoute.STATS);
    return { data: statsFromWire(envelope.data), meta: envelope.meta };
  }

  async facets(
    queryText: string,
    kinds: readonly FacetKind[] = [FacetKind.TAG, FacetKind.FIELD],
  ): Promise<ApiEnvelope<FacetReply>> {
    const envelope = await this.call(SearchRoute.FACETS, {
      query: queryText,
      facet_kinds: [...kinds],
    });
    const record = asRecord(envelope.data, "Facet reply");
    return {
      data: {
        query: text(record.query),
        facets: Array.isArray(record.facets)
          ? record.facets.map(facetFromWire)
          : [],
      },
      meta: envelope.meta,
    };
  }

  async snapshot(): Promise<ApiEnvelope<SnapshotPayload>> {
    const envelope = await this.call(SearchRoute.SNAPSHOT);
    const record = asRecord(envelope.data, "Snapshot");
    return {
      data: {
        schema: text(record.schema),
        revision: number(record.revision),
        documents: Array.isArray(record.documents)
          ? record.documents.map(documentFromWire)
          : [],
        checksum: text(record.checksum),
      },
      meta: envelope.meta,
    };
  }

  async restore(
    payload: SnapshotPayload,
  ): Promise<ApiEnvelope<RestoreReceipt>> {
    const envelope = await this.call(SearchRoute.RESTORE, payload);
    const record = asRecord(envelope.data, "Restore receipt");
    return {
      data: {
        restored: number(record.restored),
        revision: number(record.revision),
      },
      meta: envelope.meta,
    };
  }

  async validate(): Promise<ApiEnvelope<ValidateReply>> {
    const envelope = await this.call(SearchRoute.VALIDATE);
    const record = asRecord(envelope.data, "Validation reply");
    return {
      data: {
        ok: boolean(record.ok),
        documentCount: number(record.document_count),
        issues: Array.isArray(record.issues)
          ? record.issues.map(validationIssueFromWire)
          : [],
      },
      meta: envelope.meta,
    };
  }
}
