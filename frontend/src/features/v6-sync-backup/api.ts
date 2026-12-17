/**
 * Typed client for the sync JSON API.
 *
 * The client is transport-agnostic: it builds `Request` objects, hands them to
 * an injected transport (fetch, an IPC bridge, or a test stub) and unwraps the
 * shared `{ data, meta }` / `{ error, meta }` envelope. Failures surface as a
 * typed `SyncClientError` carrying the API code, status and details.
 */

import {
  DEFAULT_LIMIT,
  SYNC_API_VERSION,
  SyncRoute,
  apiMetaFromWire,
  changeFromWire,
  checkpointFromWire,
  conflictFromWire,
  isApiEnvelope,
  isApiFailure,
  parseVersionRelation,
  planFromWire,
  replicaFromWire,
  type ApiEnvelope,
  type CatchUpPlan,
  type ChangeEntry,
  type CheckpointRecord,
  type ConflictRecord,
  type ReplicaSummary,
  type ResolutionStrategy,
  type VersionRelation,
  type VersionVector,
} from "./types";
import { stableChecksum } from "./types";
import { vectorFromWire } from "./vectors";

export type Transport = (request: Request) => Promise<Response>;

export interface ClientOptions {
  readonly transport: Transport;
  readonly baseUrl?: string;
  readonly version?: string;
  readonly requestPrefix?: string;
  readonly defaultLimit?: number;
}

export interface CallOptions {
  readonly method?: "GET" | "POST" | "PUT" | "DELETE";
  readonly query?: Readonly<
    Record<string, string | number | boolean | undefined>
  >;
  readonly body?: unknown;
}

export interface ChangeQuery {
  readonly replica?: string;
  readonly entityId?: string;
  readonly limit?: number;
  readonly offset?: number;
}

export interface CompareResult {
  readonly relation: VersionRelation;
  readonly source: string;
  readonly target: string;
  readonly sourceVector: VersionVector;
  readonly targetVector: VersionVector;
}

export function compareFromWire(raw: Record<string, unknown>): CompareResult {
  return {
    relation: parseVersionRelation(raw.relation ?? "equal"),
    source: String(raw.source ?? ""),
    target: String(raw.target ?? ""),
    sourceVector: vectorFromWire(raw.source_vector),
    targetVector: vectorFromWire(raw.target_vector),
  };
}

export class SyncClientError extends Error {
  readonly code: string;
  readonly status: number;
  readonly details: Readonly<Record<string, unknown>>;

  constructor(
    code: string,
    message: string,
    status = 0,
    details: Readonly<Record<string, unknown>> = {},
  ) {
    super(message);
    this.name = "SyncClientError";
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

export function describeClientError(error: SyncClientError): string {
  return `${error.code} (${error.status}): ${error.message}`;
}

export function queryString(
  query: Readonly<Record<string, string | number | boolean | undefined>> = {},
): string {
  const parts: string[] = [];
  for (const key of Object.keys(query).sort()) {
    const value = query[key];
    if (value === undefined) continue;
    parts.push(
      `${encodeURIComponent(key)}=${encodeURIComponent(String(value))}`,
    );
  }
  return parts.length === 0 ? "" : `?${parts.join("&")}`;
}

export function routeUrl(
  baseUrl: string,
  route: string,
  query: Readonly<Record<string, string | number | boolean | undefined>> = {},
): string {
  return `${baseUrl.replace(/\/$/, "")}/${route.replace(/^\//, "")}${queryString(query)}`;
}

export function etagForValue(value: unknown): string {
  return `W/"${stableChecksum(value)}"`;
}

export function padRequestId(value: number, prefix = "sync"): string {
  return `${prefix}-${String(value).padStart(6, "0")}`;
}

export class SyncClient {
  private readonly transport: Transport;
  private readonly baseUrl: string;
  private readonly version: string;
  private readonly prefix: string;
  private readonly defaultLimit: number;
  private readonly requests: Request[] = [];
  private counter = 0;

  constructor(options: ClientOptions) {
    this.transport = options.transport;
    this.baseUrl = options.baseUrl ?? "local://sync";
    this.version = options.version ?? SYNC_API_VERSION;
    this.prefix = options.requestPrefix ?? "sync";
    this.defaultLimit = options.defaultLimit ?? DEFAULT_LIMIT;
  }

  private nextRequestId(): string {
    this.counter += 1;
    return padRequestId(this.counter, this.prefix);
  }

  private async call<T>(
    route: SyncRoute,
    options: CallOptions = {},
  ): Promise<ApiEnvelope<T>> {
    const method = options.method ?? "GET";
    const url = routeUrl(this.baseUrl, route, options.query ?? {});
    const headers: Record<string, string> = {
      "content-type": "application/json",
      "x-v6-request-id": this.nextRequestId(),
      "x-v6-version": this.version,
    };
    const request = new Request(url, {
      method,
      headers,
      body:
        options.body === undefined ? undefined : JSON.stringify(options.body),
    });
    this.requests.push(request);
    const response = await this.transport(request);
    const payload: unknown = await response.json().catch(() => null);
    if (!response.ok) {
      if (isApiFailure(payload)) {
        throw new SyncClientError(
          payload.error.code,
          payload.error.message,
          response.status,
          payload.error.details,
        );
      }
      throw new SyncClientError(
        "http_error",
        `Request failed with status ${response.status}`,
        response.status,
        { route },
      );
    }
    if (isApiFailure(payload)) {
      throw new SyncClientError(
        payload.error.code,
        payload.error.message,
        response.status,
        payload.error.details,
      );
    }
    if (!isApiEnvelope(payload)) {
      throw new SyncClientError(
        "invalid_envelope",
        `Response for ${route} is not an envelope`,
        response.status,
      );
    }
    const meta = apiMetaFromWire(
      payload.meta as unknown as Record<string, unknown>,
    );
    return { data: payload.data as T, meta };
  }

  async health(): Promise<Record<string, unknown>> {
    const envelope = await this.call<Record<string, unknown>>(SyncRoute.HEALTH);
    return { ...envelope.data };
  }

  async replicas(): Promise<ReplicaSummary[]> {
    const envelope = await this.call<Record<string, unknown>[]>(
      SyncRoute.REPLICA_LIST,
    );
    return envelope.data.map(replicaFromWire);
  }

  async createReplica(
    replica: string,
    strategy?: ResolutionStrategy,
  ): Promise<ReplicaSummary> {
    const envelope = await this.call<Record<string, unknown>>(
      SyncRoute.REPLICA_CREATE,
      { method: "POST", body: { replica, strategy } },
    );
    return replicaFromWire(envelope.data);
  }

  async changes(query: ChangeQuery = {}): Promise<ChangeEntry[]> {
    const envelope = await this.call<Record<string, unknown>[]>(
      SyncRoute.CHANGE_LIST,
      {
        query: {
          replica: query.replica,
          entity_id: query.entityId,
          limit: query.limit ?? this.defaultLimit,
          offset: query.offset,
        },
      },
    );
    return envelope.data.map(changeFromWire);
  }

  async conflicts(
    replica: string,
    openOnly = false,
  ): Promise<ConflictRecord[]> {
    const envelope = await this.call<Record<string, unknown>[]>(
      SyncRoute.CONFLICT_LIST,
      { query: { replica, open_only: openOnly } },
    );
    return envelope.data.map(conflictFromWire);
  }

  async plan(replica: string): Promise<CatchUpPlan> {
    const envelope = await this.call<Record<string, unknown>>(
      SyncRoute.SYNC_PLAN,
      { query: { replica } },
    );
    return planFromWire(envelope.data);
  }

  async pull(replica: string): Promise<Record<string, unknown>[]> {
    const envelope = await this.call<Record<string, unknown>[]>(
      SyncRoute.SYNC_PULL,
      { method: "POST", body: { replica } },
    );
    return envelope.data.map((entry) => ({ ...entry }));
  }

  async push(
    replica: string,
    entries: readonly ChangeEntry[],
  ): Promise<Record<string, unknown>[]> {
    const envelope = await this.call<Record<string, unknown>[]>(
      SyncRoute.SYNC_PUSH,
      {
        method: "POST",
        body: {
          replica,
          entries: entries.map((entry) => ({
            replica: entry.replica,
            sequence: entry.sequence,
            entity_id: entry.entityId,
            kind: entry.kind,
            revision: entry.revision,
            lamport: entry.lamport,
            payload: entry.payload,
            digest: entry.digest,
          })),
        },
      },
    );
    return envelope.data.map((entry) => ({ ...entry }));
  }

  async compare(source: string, target: string): Promise<CompareResult> {
    const envelope = await this.call<Record<string, unknown>>(
      SyncRoute.SYNC_COMPARE,
      { query: { source, target } },
    );
    return compareFromWire(envelope.data);
  }

  async resolve(
    replica: string,
    conflictId: string,
    strategy: ResolutionStrategy,
  ): Promise<Record<string, unknown>> {
    const envelope = await this.call<Record<string, unknown>>(
      SyncRoute.CONFLICT_RESOLVE,
      {
        method: "POST",
        body: { replica, conflict_id: conflictId, strategy },
      },
    );
    return { ...envelope.data };
  }

  async createCheckpoint(
    replica: string,
    label = "",
  ): Promise<CheckpointRecord> {
    const envelope = await this.call<Record<string, unknown>>(
      SyncRoute.CHECKPOINT_CREATE,
      { method: "POST", body: { replica, label } },
    );
    return checkpointFromWire(envelope.data);
  }

  async checkpoints(): Promise<CheckpointRecord[]> {
    const envelope = await this.call<Record<string, unknown>[]>(
      SyncRoute.CHECKPOINT_LIST,
    );
    return envelope.data.map(checkpointFromWire);
  }

  async restoreCheckpoint(
    replica: string,
    checkpointId: string,
  ): Promise<CheckpointRecord> {
    const envelope = await this.call<Record<string, unknown>>(
      SyncRoute.CHECKPOINT_RESTORE,
      {
        method: "POST",
        body: { replica, checkpoint_id: checkpointId },
      },
    );
    return checkpointFromWire(envelope.data);
  }

  async compact(): Promise<Record<string, unknown>> {
    const envelope = await this.call<Record<string, unknown>>(
      SyncRoute.LOG_COMPACT,
      { method: "POST" },
    );
    return { ...envelope.data };
  }

  async state(
    replica: string,
    entityId?: string,
  ): Promise<Record<string, unknown>> {
    const envelope = await this.call<Record<string, unknown>>(
      SyncRoute.STATE_GET,
      { query: { replica, entity_id: entityId } },
    );
    return { ...envelope.data };
  }

  async validate(): Promise<Record<string, unknown>> {
    const envelope = await this.call<Record<string, unknown>>(
      SyncRoute.VALIDATE,
    );
    return { ...envelope.data };
  }

  requestCount(): number {
    return this.requests.length;
  }

  lastRequest(): Request | null {
    return this.requests[this.requests.length - 1] ?? null;
  }

  requestsFor(route: string): Request[] {
    return this.requests.filter(
      (request) => new URL(request.url).pathname.replace(/^\//, "") === route,
    );
  }

  reset(): void {
    this.requests.length = 0;
    this.counter = 0;
  }
}
