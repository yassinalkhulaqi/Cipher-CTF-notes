/**
 * Typed client for the portability JSON API.
 *
 * `requestFor` and the `*Body` builders are pure and unit tested directly; the
 * `PortabilityClient` class only adds transport, envelope parsing and error
 * mapping. Responses use the v6 envelope contract: `{data, meta}` on success
 * and `{error, meta}` on failure.
 */

import {
  API_VERSION,
  canonicalJson,
  isApiEnvelope,
  isApiFailure,
  isArchive,
  type ApiEnvelope,
  type Archive,
  type DuplicatePolicy,
  type ExportOptions,
  type MergeStrategy,
  type PrunePolicy,
  type ResolutionStrategy,
} from "./types";

export type Transport = (request: Request) => Promise<Response>;

export interface ClientOptions {
  transport?: Transport;
  baseUrl?: string;
  version?: string;
}

export interface RequestOptions {
  method?: "GET" | "POST";
  body?: unknown;
}

export interface ExportReply {
  archive: Archive;
  summary: {
    label: string;
    sequence: number;
    version: string;
    schema: string;
    checksum: string;
    documents: number;
    entries: number;
    collections: string[];
    size: number;
  };
}

export interface VerifyReply {
  ok: boolean;
  summary: Record<string, unknown>;
  report: {
    ok: boolean;
    errors: number;
    warnings: number;
    issues: { code: string; message: string; path: string }[];
  };
}

export interface ImportReply {
  result: {
    imported: string[];
    skipped: string[];
    overwritten: string[];
    renamed: Record<string, string>;
    issues: { code: string; message: string; path: string }[];
    checksum: string;
    touched: number;
  };
  summary: Record<string, unknown>;
}

export interface MergeReply {
  manifest: Record<string, unknown>;
  summary: Record<string, unknown>;
  conflicts: {
    path: string;
    leftSha256: string;
    rightSha256: string;
    resolution: MergeStrategy;
    leftPath: string;
    rightPath: string;
    keptBoth: boolean;
  }[];
  merged: number;
}

/** Structured API failure raised by the client. */
export class PortabilityApiError extends Error {
  readonly code: string;
  readonly details: Record<string, unknown>;

  constructor(
    code: string,
    message: string,
    details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "PortabilityApiError";
    this.code = code;
    this.details = details;
  }
}

/** Build the absolute endpoint for a named route. */
export function endpoint(baseUrl: string, route: string): string {
  const base = baseUrl.trim().replace(/\/+$/, "");
  if (!base) throw new Error("Base URL cannot be blank");
  if (!route.trim()) throw new Error("Route cannot be blank");
  return `${base}/api/v6/portability/${route.trim()}`;
}

/** Build a JSON request for one route. */
export function requestFor(
  baseUrl: string,
  route: string,
  options: RequestOptions = {},
): Request {
  const method = options.method ?? "POST";
  const init: RequestInit = {
    method,
    headers: {
      accept: "application/json",
      "content-type": "application/json",
    },
  };
  if (method !== "GET") {
    init.body = canonicalJson(options.body ?? {});
  }
  return new Request(endpoint(baseUrl, route), init);
}

/** Parse a success envelope or throw a typed error. */
export function readEnvelope<T>(payload: unknown): ApiEnvelope<T> {
  if (isApiFailure(payload)) {
    throw new PortabilityApiError(
      payload.error.code,
      payload.error.message,
      payload.error.details,
    );
  }
  if (!isApiEnvelope(payload)) {
    throw new PortabilityApiError(
      "invalid_envelope",
      "Response is not a v6 envelope",
    );
  }
  return payload as ApiEnvelope<T>;
}

/** Return a typed error for a failure payload, if it is one. */
export function readFailure(payload: unknown): PortabilityApiError | null {
  if (!isApiFailure(payload)) return null;
  return new PortabilityApiError(
    payload.error.code,
    payload.error.message,
    payload.error.details,
  );
}

/** Decode an archive supplied as canonical JSON text or already parsed. */
export function parseArchiveInput(raw: string | Archive): Archive {
  if (typeof raw !== "string") return raw;
  const decoded: unknown = JSON.parse(raw);
  if (!isArchive(decoded)) {
    throw new Error("Archive payload must be a JSON object with a manifest");
  }
  return decoded;
}

export function exportBody(options: ExportOptions): Record<string, unknown> {
  return {
    collections: options.collections,
    redact: options.redact,
    redaction_keys: options.redactionKeys,
    replacement: options.replacement,
    label: options.label,
    sequence: options.sequence,
  };
}

export function importBody(
  archive: string | Archive,
  duplicates: DuplicatePolicy,
): Record<string, unknown> {
  return { archive: parseArchiveInput(archive), duplicates };
}

export function mergeBody(
  left: string | Archive,
  right: string | Archive,
  strategy: MergeStrategy,
): Record<string, unknown> {
  return {
    left: parseArchiveInput(left),
    right: parseArchiveInput(right),
    strategy,
  };
}

export function restorePlanBody(
  archive: string | Archive,
  strategy?: ResolutionStrategy,
): Record<string, unknown> {
  const body: Record<string, unknown> = { archive: parseArchiveInput(archive) };
  if (strategy !== undefined) body.strategy = strategy;
  return body;
}

export function restoreApplyBody(
  archive: string | Archive,
  strategy: ResolutionStrategy,
): Record<string, unknown> {
  return { archive: parseArchiveInput(archive), strategy };
}

export function snapshotCreateBody(
  label: string,
  tags: readonly string[],
): Record<string, unknown> {
  return { label, tags };
}

export function snapshotVerifyBody(
  snapshotId: string,
): Record<string, unknown> {
  return { id: snapshotId };
}

export function pruneBody(policy: PrunePolicy): Record<string, unknown> {
  return {
    max_snapshots: policy.maxSnapshots,
    min_snapshots: policy.minSnapshots,
    keep_labeled: policy.keepLabeled,
    keep_tagged: policy.keepTagged,
  };
}

/** A thin HTTP client over a pluggable transport. */
export class PortabilityClient {
  readonly baseUrl: string;
  readonly version: string;
  private readonly transport: Transport;

  constructor(options: ClientOptions = {}) {
    this.baseUrl = options.baseUrl ?? "http://127.0.0.1:8765";
    this.version = options.version ?? API_VERSION;
    this.transport =
      options.transport ??
      ((request) => {
        if (typeof fetch !== "function") {
          return Promise.reject(new Error("No fetch implementation available"));
        }
        return fetch(request);
      });
  }

  private async call<T>(
    route: string,
    body: unknown = {},
    method: "GET" | "POST" = "POST",
  ): Promise<ApiEnvelope<T>> {
    const request = requestFor(this.baseUrl, route, { method, body });
    const response = await this.transport(request);
    const payload: unknown = await response.json();
    if (!response.ok) {
      const failure = readFailure(payload);
      if (failure !== null) throw failure;
      throw new PortabilityApiError(
        "http_error",
        `Request failed with status ${response.status}`,
      );
    }
    return readEnvelope<T>(payload);
  }

  health(): Promise<ApiEnvelope<Record<string, unknown>>> {
    return this.call("health", {}, "GET");
  }

  exportArchive(options: ExportOptions): Promise<ApiEnvelope<ExportReply>> {
    return this.call("archive.export", exportBody(options));
  }

  verifyArchive(archive: string | Archive): Promise<ApiEnvelope<VerifyReply>> {
    return this.call("archive.verify", { archive: parseArchiveInput(archive) });
  }

  importArchive(
    archive: string | Archive,
    duplicates: DuplicatePolicy = "rename",
  ): Promise<ApiEnvelope<ImportReply>> {
    return this.call("archive.import", importBody(archive, duplicates));
  }

  mergeArchives(
    left: string | Archive,
    right: string | Archive,
    strategy: MergeStrategy = "keep-both",
  ): Promise<ApiEnvelope<MergeReply>> {
    return this.call("archive.merge", mergeBody(left, right, strategy));
  }

  planRestore(
    archive: string | Archive,
    strategy?: ResolutionStrategy,
  ): Promise<ApiEnvelope<Record<string, unknown>>> {
    return this.call("restore.plan", restorePlanBody(archive, strategy));
  }

  applyRestore(
    archive: string | Archive,
    strategy: ResolutionStrategy = "keep-local",
  ): Promise<ApiEnvelope<Record<string, unknown>>> {
    return this.call("restore.apply", restoreApplyBody(archive, strategy));
  }

  createSnapshot(
    label = "",
    tags: readonly string[] = [],
  ): Promise<ApiEnvelope<Record<string, unknown>>> {
    return this.call("snapshot.create", snapshotCreateBody(label, tags));
  }

  listSnapshots(): Promise<ApiEnvelope<Record<string, unknown>>> {
    return this.call("snapshot.list", {}, "GET");
  }

  verifySnapshot(
    snapshotId: string,
  ): Promise<ApiEnvelope<Record<string, unknown>>> {
    return this.call("snapshot.verify", snapshotVerifyBody(snapshotId));
  }

  pruneSnapshots(
    policy: PrunePolicy,
  ): Promise<ApiEnvelope<Record<string, unknown>>> {
    return this.call("snapshot.prune", pruneBody(policy));
  }

  listDocuments(
    collection?: string,
  ): Promise<ApiEnvelope<Record<string, unknown>>> {
    const body = collection === undefined ? {} : { collection };
    return this.call("documents.list", body, "GET");
  }
}

/** Create a client with sensible loopback defaults. */
export function createPortabilityClient(
  options: ClientOptions = {},
): PortabilityClient {
  return new PortabilityClient(options);
}
