import {
  EMPTY_RETENTION,
  isApiFailure,
  isDiffEntry,
  isDocument,
  isIntegrityReport,
  isJournalEntry,
  isQuotaUsage,
  isRetentionPolicy,
  isRevisionChain,
  isSnapshot,
  isSnapshotDiff,
  isStoreStats,
  makeEnvelope,
  type DiffEntry,
  type Document,
  type DocumentKind,
  type IntegrityReport,
  type JournalEntry,
  type RetentionPolicy,
  type RevisionChain,
  type Snapshot,
  type SnapshotDiff,
  type SnapshotKind,
  type StoreStats,
  type VaultEnvelope,
  type VaultFailure,
  type VaultMeta,
  type WritePlan,
} from "./types";

export type VaultHttpMethod = "GET" | "POST" | "PUT" | "DELETE";

export interface VaultQueryValue {
  [key: string]: string | number | boolean | undefined | null;
}

export interface VaultListQuery extends VaultQueryValue {
  kind?: DocumentKind;
  tag?: string;
  query?: string;
  page?: number;
  perPage?: number;
}

export interface VaultRequestOptions {
  method?: VaultHttpMethod;
  query?: VaultQueryValue;
  body?: unknown;
  etag?: string;
  cache?: boolean;
}

export interface LocalVaultClientOptions {
  request?: (request: Request) => Promise<Response>;
  version?: string;
  base?: string;
}

export const VAULT_ERROR_CODES = [
  "NOT_FOUND",
  "CONFLICT",
  "INVALID",
  "LOCKED",
  "QUOTA",
  "CHECKSUM",
  "INTERNAL",
  "NOT_MODIFIED",
] as const;

export type VaultErrorCode = (typeof VAULT_ERROR_CODES)[number];

export interface VaultClientFailure {
  code: VaultErrorCode;
  message: string;
  details: string[];
  requestId: string;
  status: number;
}

export class VaultClientError extends Error {
  readonly code: VaultErrorCode;
  readonly details: string[];
  readonly requestId: string;
  readonly status: number;

  constructor(failure: VaultClientFailure) {
    super(failure.message);
    this.name = "VaultClientError";
    this.code = failure.code;
    this.details = [...failure.details];
    this.requestId = failure.requestId;
    this.status = failure.status;
  }
}

export class VaultNotFoundError extends VaultClientError {
  constructor(
    message: string,
    details: string[] = [],
    requestId = "",
    status = 404,
  ) {
    super({ code: "NOT_FOUND", message, details, requestId, status });
    this.name = "VaultNotFoundError";
  }
}

export class VaultConflictError extends VaultClientError {
  constructor(
    message: string,
    details: string[] = [],
    requestId = "",
    status = 409,
  ) {
    super({ code: "CONFLICT", message, details, requestId, status });
    this.name = "VaultConflictError";
  }
}

export class VaultValidationError extends VaultClientError {
  constructor(
    message: string,
    details: string[] = [],
    requestId = "",
    status = 400,
  ) {
    super({ code: "INVALID", message, details, requestId, status });
    this.name = "VaultValidationError";
  }
}

export class VaultLockedError extends VaultClientError {
  constructor(
    message: string,
    details: string[] = [],
    requestId = "",
    status = 423,
  ) {
    super({ code: "LOCKED", message, details, requestId, status });
    this.name = "VaultLockedError";
  }
}

export function normalizeBase(base: string | undefined): string {
  const value = (base ?? "local://vault").replace(/\/+$/, "");
  return value.length === 0 ? "local://vault" : value;
}

export function buildQuery(query: VaultQueryValue = {}): string {
  const params = new URLSearchParams();
  for (const key of Object.keys(query).sort()) {
    const value = query[key];
    if (value === undefined || value === null || value === "") continue;
    params.set(key, String(value));
  }
  const text = params.toString();
  return text.length === 0 ? "" : `?${text}`;
}

export function requestPath(
  base: string,
  path: string,
  query: VaultQueryValue = {},
): string {
  return `${normalizeBase(base)}/${path.replace(/^\/+/, "")}${buildQuery(query)}`;
}

export function formatRequestId(version: string, counter: number): string {
  return `${version}-${String(counter).padStart(6, "0")}`;
}

export function isVaultErrorCode(value: string): value is VaultErrorCode {
  return (VAULT_ERROR_CODES as readonly string[]).includes(value);
}

export function normalizeErrorCode(code: string): VaultErrorCode {
  const upper = code
    .trim()
    .toUpperCase()
    .replace(/[\s-]+/g, "_");
  if (isVaultErrorCode(upper)) return upper;
  if (upper.includes("NOT_FOUND") || upper === "MISSING") return "NOT_FOUND";
  if (upper.includes("CONFLICT") || upper.includes("ETAG")) return "CONFLICT";
  if (upper.includes("LOCK")) return "LOCKED";
  if (upper.includes("QUOTA") || upper.includes("LIMIT")) return "QUOTA";
  if (upper.includes("CHECKSUM") || upper.includes("DIGEST")) return "CHECKSUM";
  if (upper.includes("INVALID") || upper.includes("VALIDATION"))
    return "INVALID";
  return "INTERNAL";
}

export function defaultStatusForCode(code: VaultErrorCode): number {
  switch (code) {
    case "NOT_FOUND":
      return 404;
    case "CONFLICT":
      return 409;
    case "INVALID":
      return 400;
    case "LOCKED":
      return 423;
    case "QUOTA":
      return 413;
    case "CHECKSUM":
      return 422;
    case "NOT_MODIFIED":
      return 304;
    default:
      return 500;
  }
}

export function isRetryableError(error: VaultClientError): boolean {
  return error.code === "LOCKED" || error.status >= 500;
}

export function retryDelay(attempt: number, baseDelay = 25): number {
  const bounded = Math.max(0, Math.min(attempt, 8));
  return baseDelay * 2 ** bounded;
}

export function errorFromPayload(
  payload: unknown,
  requestId = "",
  status = 400,
): VaultClientError {
  if (isApiFailure(payload)) {
    const failure = payload as VaultFailure;
    const code = normalizeErrorCode(failure.error.code);
    const message = failure.error.message;
    switch (code) {
      case "NOT_FOUND":
        return new VaultNotFoundError(
          message,
          failure.error.details,
          requestId,
          status,
        );
      case "CONFLICT":
        return new VaultConflictError(
          message,
          failure.error.details,
          requestId,
          status,
        );
      case "INVALID":
        return new VaultValidationError(
          message,
          failure.error.details,
          requestId,
          status,
        );
      case "LOCKED":
        return new VaultLockedError(
          message,
          failure.error.details,
          requestId,
          status,
        );
      default:
        return new VaultClientError({
          code,
          message,
          details: failure.error.details,
          requestId,
          status,
        });
    }
  }
  return new VaultClientError({
    code: "INTERNAL",
    message: "Unrecognized vault response",
    details: [],
    requestId,
    status,
  });
}

export function isSuccessEnvelope<T>(
  payload: unknown,
): payload is VaultEnvelope<T> {
  if (typeof payload !== "object" || payload === null) return false;
  const candidate = payload as {
    data?: unknown;
    meta?: { etag?: unknown; requestId?: unknown };
  };
  return (
    "data" in candidate &&
    typeof candidate.meta === "object" &&
    candidate.meta !== null &&
    typeof candidate.meta.etag === "string" &&
    typeof candidate.meta.requestId === "string"
  );
}

export function normalizeMeta(
  meta: VaultMeta | undefined,
  requestId: string,
): VaultMeta {
  return {
    requestId: meta?.requestId ?? requestId,
    page: meta?.page ?? 1,
    perPage: meta?.perPage ?? 50,
    total: meta?.total ?? 0,
    etag: meta?.etag ?? "",
    version: meta?.version ?? "v6",
  };
}

export function encodeEtag(etag: string): string {
  return etag.replace(/^"|"$/g, "").replace(/^W\//, "");
}

export function decodeEtag(etag: string): string {
  if (etag.length === 0) return etag;
  if (etag.startsWith('"') && etag.endsWith('"')) return etag;
  return `"${encodeEtag(etag)}"`;
}

export function clientSummary(client: LocalVaultClient): string {
  return `${client.baseUrl()} · ${client.requestCount()} requests · ${client.etagCount()} etags`;
}

export function describeError(error: VaultClientError): string {
  return `${error.code} (${error.status}): ${error.message}${error.details.length > 0 ? ` — ${error.details.join("; ")}` : ""}`;
}

export function validateDocumentPayload(document: Document): string[] {
  const issues: string[] = [];
  if (document.title.trim().length === 0) issues.push("title is required");
  if (document.id.value.trim().length === 0)
    issues.push("id value is required");
  if (!Number.isInteger(document.revision) || document.revision < 1) {
    issues.push("revision must be positive");
  }
  if (!Number.isInteger(document.size) || document.size < 0) {
    issues.push("size must be non-negative");
  }
  if (document.checksum.length === 0) issues.push("checksum is required");
  return issues;
}

export function validateSnapshotRequest(
  kind: SnapshotKind,
  label: string,
): string[] {
  const issues: string[] = [];
  if (!["manual", "automatic", "pre_restore"].includes(kind)) {
    issues.push("unknown snapshot kind");
  }
  if (label.trim().length === 0) issues.push("label is required");
  if (label.length > 200) issues.push("label is too long");
  return issues;
}

export function methodForPath(path: string): VaultHttpMethod {
  if (path.includes("/restore") || path.includes("/snapshot")) return "POST";
  return "GET";
}

export function pathForDocument(id: string): string {
  return `documents/${encodeURIComponent(id)}`;
}

export function pathForRevisions(id: string): string {
  return `documents/${encodeURIComponent(id)}/revisions`;
}

export function pathForSnapshot(id: string): string {
  return `snapshots/${encodeURIComponent(id)}`;
}

export function operations(): string[] {
  return [
    "list",
    "get",
    "put",
    "delete",
    "revisions",
    "snapshot",
    "snapshots",
    "restore",
    "diff",
    "verify",
    "stats",
    "retention",
    "journal",
  ];
}

export class LocalVaultClient {
  private readonly requestFn: (request: Request) => Promise<Response>;
  private readonly version: string;
  private readonly base: string;
  private counter = 0;
  private readonly etags = new Map<string, string>();
  private readonly cached = new Map<string, unknown>();
  private readonly issuedIds: string[] = [];
  private readonly paths: string[] = [];

  constructor(options: LocalVaultClientOptions = {}) {
    this.version = options.version ?? "v6";
    this.base = normalizeBase(options.base);
    this.requestFn =
      options.request ??
      (() => {
        const payload = makeEnvelope(
          [],
          formatRequestId(this.version, this.counter + 1),
        );
        return Promise.resolve({
          ok: true,
          status: 200,
          json: () => Promise.resolve(payload),
        } as Response);
      });
  }

  baseUrl(): string {
    return this.base;
  }

  requestCount(): number {
    return this.issuedIds.length;
  }

  requestIds(): string[] {
    return [...this.issuedIds];
  }

  lastRequestId(): string | undefined {
    return this.issuedIds[this.issuedIds.length - 1];
  }

  requestedPaths(): string[] {
    return [...this.paths];
  }

  etagCount(): number {
    return this.etags.size;
  }

  etagFor(path: string): string | undefined {
    return this.etags.get(path);
  }

  clearEtags(): void {
    this.etags.clear();
    this.cached.clear();
  }

  resetCounters(): void {
    this.counter = 0;
    this.issuedIds.length = 0;
    this.paths.length = 0;
    this.clearEtags();
  }

  private nextId(): string {
    this.counter += 1;
    return formatRequestId(this.version, this.counter);
  }

  private async call<T>(
    path: string,
    options: VaultRequestOptions = {},
  ): Promise<VaultEnvelope<T>> {
    const method = options.method ?? "GET";
    const url = requestPath(this.base, path, options.query);
    const requestId = this.nextId();
    const headers: Record<string, string> = {
      accept: "application/json",
      "x-v6-request-id": requestId,
    };
    if (options.body !== undefined)
      headers["content-type"] = "application/json";
    if (options.etag !== undefined)
      headers["if-none-match"] = decodeEtag(options.etag);
    this.paths.push(path);
    this.issuedIds.push(requestId);
    const request = new Request(url, {
      method,
      headers,
      body:
        options.body === undefined ? undefined : JSON.stringify(options.body),
    });
    const response = await this.requestFn(request);
    if (response.status === 304) {
      const cached = this.cached.get(path);
      if (cached === undefined) {
        throw new VaultClientError({
          code: "NOT_MODIFIED",
          message: `No cached body for ${path}`,
          details: [],
          requestId,
          status: 304,
        });
      }
      return cached as VaultEnvelope<T>;
    }
    let payload: unknown;
    try {
      payload = await response.json();
    } catch {
      throw new VaultClientError({
        code: "INTERNAL",
        message: `Invalid JSON from ${path}`,
        details: [],
        requestId,
        status: response.status,
      });
    }
    if (isApiFailure(payload))
      throw errorFromPayload(payload, requestId, response.status);
    if (!isSuccessEnvelope<T>(payload)) {
      throw new VaultClientError({
        code: "INTERNAL",
        message: `Malformed envelope from ${path}`,
        details: [],
        requestId,
        status: response.status,
      });
    }
    const envelope: VaultEnvelope<T> = {
      data: payload.data,
      meta: normalizeMeta(payload.meta, requestId),
    };
    this.etags.set(path, envelope.meta.etag);
    if (options.cache !== false) this.cached.set(path, envelope);
    return envelope;
  }

  async list(query: VaultListQuery = {}): Promise<Document[]> {
    const envelope = await this.call<Document[]>("list", { query });
    return envelope.data.filter(isDocument);
  }

  async listPage(query: VaultListQuery = {}): Promise<{
    rows: Document[];
    meta: VaultMeta;
  }> {
    const envelope = await this.call<Document[]>("list", { query });
    return {
      rows: envelope.data.filter(isDocument),
      meta: envelope.meta,
    };
  }

  async get(id: string): Promise<Document> {
    const envelope = await this.call<Document>(pathForDocument(id));
    if (!isDocument(envelope.data)) {
      throw new VaultValidationError(
        "Malformed document payload",
        [],
        envelope.meta.requestId,
      );
    }
    return envelope.data;
  }

  async getWithEtag(id: string): Promise<{ document: Document; etag: string }> {
    const path = pathForDocument(id);
    const envelope = await this.call<Document>(path, {
      etag: this.etagFor(path),
    });
    return { document: envelope.data, etag: envelope.meta.etag };
  }

  async put(document: Document, expectedEtag?: string): Promise<WritePlan> {
    const issues = validateDocumentPayload(document);
    if (issues.length > 0) {
      throw new VaultValidationError(
        "Invalid document",
        issues,
        this.lastRequestId(),
      );
    }
    const envelope = await this.call<WritePlan>(
      pathForDocument(documentKeyOf(document)),
      {
        method: "PUT",
        body: document,
        etag: expectedEtag,
      },
    );
    return envelope.data;
  }

  async delete(id: string): Promise<{ id: string; deleted: boolean }> {
    const envelope = await this.call<{ id: string; deleted: boolean }>(
      pathForDocument(id),
      { method: "DELETE" },
    );
    this.etags.delete(pathForDocument(id));
    return envelope.data;
  }

  async revisions(id: string): Promise<RevisionChain> {
    const envelope = await this.call<RevisionChain>(pathForRevisions(id));
    if (!isRevisionChain(envelope.data)) {
      throw new VaultValidationError(
        "Malformed revision chain",
        [],
        envelope.meta.requestId,
      );
    }
    return envelope.data;
  }

  async snapshot(kind: SnapshotKind, label: string): Promise<Snapshot> {
    const issues = validateSnapshotRequest(kind, label);
    if (issues.length > 0) {
      throw new VaultValidationError(
        "Invalid snapshot request",
        issues,
        this.lastRequestId(),
      );
    }
    const envelope = await this.call<Snapshot>("snapshot", {
      method: "POST",
      body: { kind, label },
    });
    if (!isSnapshot(envelope.data)) {
      throw new VaultValidationError(
        "Malformed snapshot",
        [],
        envelope.meta.requestId,
      );
    }
    return envelope.data;
  }

  async snapshots(): Promise<Snapshot[]> {
    const envelope = await this.call<Snapshot[]>("snapshots");
    return envelope.data.filter(isSnapshot);
  }

  async restore(id: string): Promise<{ restored: number; snapshotId: string }> {
    const envelope = await this.call<{ restored: number; snapshotId: string }>(
      `${pathForSnapshot(id)}/restore`,
      { method: "POST" },
    );
    this.clearEtags();
    return envelope.data;
  }

  async diff(id: string, against?: string): Promise<SnapshotDiff> {
    const query: VaultQueryValue = {};
    if (against !== undefined) query.against = against;
    const envelope = await this.call<SnapshotDiff>(
      `${pathForSnapshot(id)}/diff`,
      {
        query,
      },
    );
    if (!isSnapshotDiff(envelope.data)) {
      throw new VaultValidationError(
        "Malformed diff",
        [],
        envelope.meta.requestId,
      );
    }
    return envelope.data;
  }

  async diffEntries(id: string, against?: string): Promise<DiffEntry[]> {
    const diff = await this.diff(id, against);
    return [
      ...diff.added,
      ...diff.removed,
      ...diff.changed,
      ...diff.unchanged,
    ].filter(isDiffEntry);
  }

  async verify(): Promise<IntegrityReport> {
    const envelope = await this.call<IntegrityReport>("verify", {
      method: "POST",
    });
    if (!isIntegrityReport(envelope.data)) {
      throw new VaultValidationError(
        "Malformed integrity report",
        [],
        envelope.meta.requestId,
      );
    }
    return envelope.data;
  }

  async stats(): Promise<StoreStats> {
    const envelope = await this.call<StoreStats>("stats");
    if (!isStoreStats(envelope.data) || !isQuotaUsage(envelope.data.quota)) {
      throw new VaultValidationError(
        "Malformed stats",
        [],
        envelope.meta.requestId,
      );
    }
    return envelope.data;
  }

  async retention(): Promise<RetentionPolicy> {
    const envelope = await this.call<RetentionPolicy>("retention");
    return isRetentionPolicy(envelope.data)
      ? envelope.data
      : { ...EMPTY_RETENTION };
  }

  async setRetention(policy: RetentionPolicy): Promise<RetentionPolicy> {
    if (
      !isRetentionPolicy(policy) ||
      policy.maxRevisions < 1 ||
      policy.keepSnapshots < 1 ||
      policy.maxBytes < 1 ||
      policy.maxSnapshotAgeTicks < 0
    ) {
      throw new VaultValidationError("Invalid retention policy");
    }
    const envelope = await this.call<RetentionPolicy>("retention", {
      method: "PUT",
      body: policy,
    });
    return isRetentionPolicy(envelope.data) ? envelope.data : { ...policy };
  }

  async journal(limit = 50): Promise<JournalEntry[]> {
    const envelope = await this.call<JournalEntry[]>("journal", {
      query: { limit },
    });
    return envelope.data.filter(isJournalEntry);
  }

  async health(): Promise<{ ok: boolean; checks: string[] }> {
    const envelope = await this.call<{ ok: boolean; checks: string[] }>(
      "health",
    );
    return envelope.data;
  }

  async exportBundle(): Promise<{ version: string; bytes: number }> {
    const envelope = await this.call<{ version: string; bytes: number }>(
      "export",
      {
        method: "POST",
      },
    );
    return envelope.data;
  }

  async requestOnce(
    path: string,
    options: VaultRequestOptions = {},
  ): Promise<VaultMeta> {
    const envelope = await this.call<unknown>(path, options);
    return envelope.meta;
  }
}

function documentKeyOf(document: Document): string {
  return `${document.id.kind}/${encodeURIComponent(document.id.value)}`;
}

export function stubResponse(payload: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: () => Promise.resolve(payload),
  } as Response;
}

export function failingResponse(
  code: string,
  message: string,
  details: string[] = [],
  status = 400,
): Response {
  return stubResponse({ error: { code, message, details } }, status);
}

export function snapshotEnvelope<T>(
  data: T,
  requestId = "test-000001",
  etag = "etag-1",
  meta: Partial<VaultMeta> = {},
): VaultEnvelope<T> {
  return makeEnvelope(data, requestId, { etag, ...meta });
}

export function clientOperationNames(): string[] {
  return operations();
}
