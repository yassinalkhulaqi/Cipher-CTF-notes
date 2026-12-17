/**
 * Typed transport client for the playbook orchestrator API.
 *
 * The client builds requests through an injectable transport (so tests can
 * answer with canned envelopes), keeps an ETag cache per route, and decodes
 * wire payloads into the domain model. Errors always surface as
 * `PlaybookClientError` carrying the structured code and details returned by
 * the backend.
 */

import {
  API_VERSION,
  ExecutionPlan,
  ExecutionTrace,
  Playbook,
  RunRecord,
  Schedule,
  ValidationIssue,
  canonicalJson,
  executionPlanFromWire,
  executionTraceFromWire,
  issueFromWire,
  playbookFromWire,
  playbookToWire,
  runRecordFromWire,
  scheduleFromWire,
  stableChecksum,
} from "./types";

export type Transport = (request: Request) => Promise<Response>;

export const Method = {
  GET: "GET",
  POST: "POST",
  PUT: "PUT",
  DELETE: "DELETE",
} as const;
export type Method = (typeof Method)[keyof typeof Method];

export interface ApiMeta {
  readonly requestId: string;
  readonly page: number;
  readonly perPage: number;
  readonly total: number;
  readonly etag: string;
  readonly version: string;
}

export interface ApiEnvelope<T> {
  readonly data: T;
  readonly meta: ApiMeta;
}

export interface ApiErrorBody {
  readonly code: string;
  readonly message: string;
  readonly details: Record<string, unknown>;
}

export interface ApiFailure {
  readonly error: ApiErrorBody;
}

export interface PlaybookClientOptions {
  readonly transport?: Transport;
  readonly baseUrl?: string;
  readonly version?: string;
  readonly requestPrefix?: string;
}

export interface CallOptions {
  readonly method?: Method;
  readonly query?: Record<string, string | number | boolean | undefined>;
  readonly body?: unknown;
  readonly useEtag?: boolean;
}

export interface PlaybookRevisionWire {
  readonly sequence: number;
  readonly playbook_id: string;
  readonly checksum: string;
  readonly version: number;
  readonly label: string;
  readonly changes: readonly string[];
}

export interface RollbackWire {
  readonly run_id: string;
  readonly steps: readonly {
    readonly step_id: string;
    readonly action_kind: string;
    readonly target: string;
    readonly reason: string;
  }[];
}

export class PlaybookClientError extends Error {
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
    this.name = "PlaybookClientError";
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

export function makeMeta(overrides: Partial<ApiMeta> = {}): ApiMeta {
  const page = overrides.page ?? 1;
  const perPage = overrides.perPage ?? 50;
  const total = overrides.total ?? 0;
  if (page < 1 || perPage < 1 || total < 0) {
    throw new Error("Invalid API metadata");
  }
  return {
    requestId: overrides.requestId ?? "",
    page,
    perPage,
    total,
    etag: overrides.etag ?? "",
    version: overrides.version ?? API_VERSION,
  };
}

export function metaFromWire(raw: Record<string, unknown>): ApiMeta {
  return makeMeta({
    requestId: typeof raw.request_id === "string" ? raw.request_id : "",
    page: typeof raw.page === "number" ? raw.page : 1,
    perPage: typeof raw.per_page === "number" ? raw.per_page : 50,
    total: typeof raw.total === "number" ? raw.total : 0,
    etag: typeof raw.etag === "string" ? raw.etag : "",
    version: typeof raw.version === "string" ? raw.version : API_VERSION,
  });
}

export function metaToWire(meta: ApiMeta): Record<string, unknown> {
  return {
    request_id: meta.requestId,
    page: meta.page,
    per_page: meta.perPage,
    total: meta.total,
    etag: meta.etag,
    version: meta.version,
  };
}

export function etagFor(value: unknown): string {
  return `W/"${stableChecksum(value)}"`;
}

export function envelopeOf<T>(
  data: T,
  overrides: Partial<ApiMeta> = {},
): ApiEnvelope<T> {
  return {
    data,
    meta: makeMeta({
      requestId: overrides.requestId ?? "",
      page: overrides.page ?? 1,
      perPage: overrides.perPage ?? 50,
      total: overrides.total ?? 1,
      etag: overrides.etag ?? etagFor(data),
      version: overrides.version ?? API_VERSION,
    }),
  };
}

export function isEnvelope(value: unknown): value is ApiEnvelope<unknown> {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as Record<string, unknown>;
  return (
    "data" in candidate &&
    typeof candidate.meta === "object" &&
    candidate.meta !== null
  );
}

export function failureOf(
  code: string,
  message: string,
  details: Record<string, unknown> = {},
): ApiFailure {
  if (code.trim().length === 0 || message.trim().length === 0) {
    throw new Error("API error code and message cannot be blank");
  }
  return { error: { code, message, details } };
}

export function isFailure(value: unknown): value is ApiFailure {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as Record<string, unknown>;
  if (typeof candidate.error !== "object" || candidate.error === null)
    return false;
  const error = candidate.error as Record<string, unknown>;
  return typeof error.code === "string" && typeof error.message === "string";
}

export function successResponse<T>(
  data: T,
  overrides: Partial<ApiMeta> = {},
  status = 200,
): Response {
  return new Response(JSON.stringify(envelopeOf(data, overrides)), {
    status,
    headers: { "content-type": "application/json" },
  });
}

export function failureResponse(
  code: string,
  message: string,
  status: number,
  details: Record<string, unknown> = {},
): Response {
  return new Response(JSON.stringify(failureOf(code, message, details)), {
    status,
    headers: { "content-type": "application/json" },
  });
}

export function queryString(
  query: Record<string, string | number | boolean | undefined> = {},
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
  query: Record<string, string | number | boolean | undefined> = {},
): string {
  return `${baseUrl.replace(/\/$/, "")}/${route.replace(/^\//, "")}${queryString(query)}`;
}

export function padRequestId(value: number, prefix = "v6"): string {
  return `${prefix}-${String(value).padStart(6, "0")}`;
}

export function issuesFromWire(raw: unknown): ValidationIssue[] {
  return Array.isArray(raw) ? raw.map(issueFromWire) : [];
}

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null
    ? (value as Record<string, unknown>)
    : {};
}

function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

interface CachedResponse {
  readonly envelope: ApiEnvelope<unknown>;
  readonly status: number;
}

export class PlaybookClient {
  private readonly transport: Transport;
  private readonly baseUrl: string;
  private readonly version: string;
  private readonly prefix: string;
  private readonly etags = new Map<string, string>();
  private readonly cache = new Map<string, CachedResponse>();
  private readonly requests: Request[] = [];
  private counter = 0;

  constructor(options: PlaybookClientOptions = {}) {
    this.transport =
      options.transport ??
      (async () =>
        failureResponse("no_transport", "No transport configured", 501));
    this.baseUrl = options.baseUrl ?? "local://playbooks";
    this.version = options.version ?? API_VERSION;
    this.prefix = options.requestPrefix ?? "v6";
  }

  private nextId(): string {
    this.counter += 1;
    return padRequestId(this.counter, this.prefix);
  }

  private async call<T>(route: string, options: CallOptions = {}): Promise<T> {
    const method = options.method ?? Method.GET;
    const url = routeUrl(this.baseUrl, route, options.query);
    const headers: Record<string, string> = {
      "content-type": "application/json",
      "x-v6-request-id": this.nextId(),
      "x-v6-version": this.version,
    };
    const etag = options.useEtag === false ? undefined : this.etags.get(route);
    if (etag !== undefined) headers["if-none-match"] = etag;
    const request = new Request(url, {
      method,
      headers,
      body:
        options.body === undefined ? undefined : JSON.stringify(options.body),
    });
    this.requests.push(request);
    const response = await this.transport(request);
    if (response.status === 304) {
      const cached = this.cache.get(route);
      if (cached === undefined) {
        throw new PlaybookClientError(
          "missing_cache",
          `No cached response for ${route}`,
          304,
        );
      }
      return cached.envelope.data as T;
    }
    if (!response.ok) {
      let failure: ApiErrorBody = {
        code: "http_error",
        message: `Request failed with status ${response.status}`,
        details: { route },
      };
      const payload: unknown = await response.json().catch(() => null);
      if (isFailure(payload)) failure = payload.error;
      throw new PlaybookClientError(
        failure.code,
        failure.message,
        response.status,
        failure.details,
      );
    }
    const payload: unknown = await response.json();
    if (isFailure(payload)) {
      throw new PlaybookClientError(
        payload.error.code,
        payload.error.message,
        response.status,
        payload.error.details,
      );
    }
    if (!isEnvelope(payload)) {
      throw new PlaybookClientError(
        "invalid_envelope",
        `Response for ${route} is not an envelope`,
        response.status,
      );
    }
    const envelope = payload as ApiEnvelope<T>;
    this.cache.set(route, {
      envelope: envelope as ApiEnvelope<unknown>,
      status: response.status,
    });
    if (envelope.meta.etag) this.etags.set(route, envelope.meta.etag);
    return envelope.data;
  }

  async health(): Promise<Record<string, unknown>> {
    return asRecord(await this.call<unknown>("playbook.health"));
  }

  async create(playbook: Playbook): Promise<PlaybookRevisionWire> {
    const data = asRecord(
      await this.call<unknown>("playbook.create", {
        method: "POST",
        body: playbookToWire(playbook),
        useEtag: false,
      }),
    );
    return {
      sequence: typeof data.sequence === "number" ? data.sequence : 1,
      playbook_id: String(data.playbook_id ?? ""),
      checksum: String(data.checksum ?? ""),
      version: typeof data.version === "number" ? data.version : 1,
      label: String(data.label ?? ""),
      changes: asArray(data.changes).map((entry) => String(entry)),
    };
  }

  async get(playbookId: string): Promise<Playbook> {
    return playbookFromWire(
      await this.call<unknown>("playbook.get", { query: { id: playbookId } }),
    );
  }

  async list(page = 1, perPage = 50): Promise<Playbook[]> {
    const data = await this.call<unknown>("playbook.list", {
      query: { page, per_page: perPage },
    });
    return asArray(data).map(playbookFromWire);
  }

  async validate(playbookId: string): Promise<ValidationIssue[]> {
    const data = asRecord(
      await this.call<unknown>("playbook.validate", {
        query: { id: playbookId },
      }),
    );
    return issuesFromWire(data.issues);
  }

  async plan(playbookId: string): Promise<ExecutionPlan> {
    return executionPlanFromWire(
      await this.call<unknown>("playbook.plan", { query: { id: playbookId } }),
    );
  }

  async preview(
    playbookId: string,
    variables: Record<string, unknown> = {},
  ): Promise<ExecutionTrace> {
    const data = asRecord(
      await this.call<unknown>("playbook.preview", {
        method: "POST",
        body: { id: playbookId, variables },
        useEtag: false,
      }),
    );
    return executionTraceFromWire(data.trace);
  }

  async run(
    playbookId: string,
    variables: Record<string, unknown> = {},
  ): Promise<RunRecord> {
    return runRecordFromWire(
      await this.call<unknown>("playbook.run", {
        method: "POST",
        body: { id: playbookId, variables },
        useEtag: false,
      }),
    );
  }

  async runs(playbookId?: string, limit = 20): Promise<RunRecord[]> {
    const data = await this.call<unknown>("playbook.runs", {
      query: { playbook_id: playbookId, limit },
    });
    return asArray(data).map(runRecordFromWire);
  }

  async runGet(runId: string): Promise<RunRecord> {
    return runRecordFromWire(
      await this.call<unknown>("playbook.run.get", {
        query: { run_id: runId },
      }),
    );
  }

  async rollback(runId: string): Promise<RollbackWire> {
    const data = asRecord(
      await this.call<unknown>("playbook.rollback", {
        query: { run_id: runId },
      }),
    );
    return {
      run_id: String(data.run_id ?? ""),
      steps: asArray(data.steps).map((entry) => {
        const record = asRecord(entry);
        return {
          step_id: String(record.step_id ?? ""),
          action_kind: String(record.action_kind ?? ""),
          target: String(record.target ?? ""),
          reason: String(record.reason ?? ""),
        };
      }),
    };
  }

  async schedule(schedule: Schedule): Promise<Schedule> {
    return scheduleFromWire(
      await this.call<unknown>("playbook.schedule", {
        method: "POST",
        body: {
          id: schedule.id,
          playbook_id: schedule.playbookId,
          interval_ticks: schedule.intervalTicks,
          enabled: schedule.enabled,
          next_tick: schedule.nextTick,
        },
        useEtag: false,
      }),
    );
  }

  async schedules(playbookId?: string): Promise<Schedule[]> {
    const data = await this.call<unknown>("playbook.schedules", {
      query: { playbook_id: playbookId },
    });
    return asArray(data).map(scheduleFromWire);
  }

  async snapshot(): Promise<Record<string, unknown>> {
    return asRecord(await this.call<unknown>("playbook.snapshot"));
  }

  etagFor(route: string): string | undefined {
    return this.etags.get(route);
  }

  hasEtag(route: string): boolean {
    return this.etags.has(route);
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

  clearEtag(route: string): boolean {
    this.cache.delete(route);
    return this.etags.delete(route);
  }

  reset(): void {
    this.etags.clear();
    this.cache.clear();
    this.requests.length = 0;
    this.counter = 0;
  }
}

export function describeClientError(error: PlaybookClientError): string {
  return `${error.code} (${error.status}): ${error.message}`;
}

export function canonicalBody(value: unknown): string {
  return canonicalJson(value);
}
