import {
  API_VERSION,
  DEFAULT_LIMIT,
  EventKind,
  Severity,
  canonicalTopic,
  clampLimit,
  clampSequence,
  commandSucceeded,
  formatEntityId,
  isApiEnvelope,
  isApiFailure,
  makeApiFailure,
  makeApiMeta,
  padRequestId,
  parseEntityId,
  parseEventKind,
  parseSeverity,
  preferenceFromWire,
  preferenceToWire,
  stableChecksum,
  validateEntityIdValue,
  type ApiEnvelope,
  type ApiMeta,
  type Capability,
  type CommandResult,
  type CommandSpec,
  type EntityId,
  type EntityKind as EntityKindType,
  type EventKind as EventKindType,
  type EventRecord,
  type Preference,
  type Severity as SeverityType,
  type ValidationIssue,
} from "./types";
import {
  eventFromWire,
  eventToWire,
  normalizeEvent,
  queryEvents,
  type AppendEventInput,
  type EventQuery,
} from "./events";
import { commandFromWire, commandToWire } from "./registry";

export type Transport = (request: Request) => Promise<Response>;

export interface ClientOptions {
  transport?: Transport;
  baseUrl?: string;
  version?: string;
  requestPrefix?: string;
  defaultLimit?: number;
}

export interface CallOptions {
  method?: "GET" | "POST" | "PUT" | "DELETE";
  query?: Record<string, string | number | boolean | undefined>;
  body?: unknown;
  useEtag?: boolean;
}

export interface HealthPayload {
  status: "ok" | "degraded";
  version: string;
  uptime: number;
  checks: Record<string, boolean>;
}

export interface EntityRecordWire {
  id: string;
  kind: EntityKindType;
  title: string;
  updated: string;
  tags: string[];
}

export interface EntityQuery {
  kind?: EntityKindType;
  q?: string;
  limit?: number;
  offset?: number;
}

export interface EntityInput {
  id: string;
  title: string;
  kind?: EntityKindType;
  tags?: readonly string[];
  updated?: string;
}

export interface EventQueryWire {
  since?: number;
  limit?: number;
  kind?: EventKindType;
  severity?: SeverityType;
  topic?: string;
}

export interface CommandQuery {
  query?: string;
  category?: string;
  granted?: readonly Capability[];
  limit?: number;
}

export interface SnapshotPayload {
  version: string;
  preference: Record<string, unknown>;
  entities: EntityRecordWire[];
  events: Record<string, unknown>[];
  commands: Record<string, unknown>[];
  sequence: number;
}

export interface ValidationPayload {
  target: string;
  issues: ValidationIssue[];
}

export interface CachedResponse {
  envelope: ApiEnvelope<unknown>;
  status: number;
}

export class FoundationClientError extends Error {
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
    this.name = "FoundationClientError";
    this.code = code;
    this.status = status;
    this.details = details;
  }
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

export function etagForValue(value: unknown): string {
  return `W/"${stableChecksum(value)}"`;
}

export function envelopeOf<T>(
  data: T,
  overrides: Partial<ApiMeta> = {},
): ApiEnvelope<T> {
  return {
    data,
    meta: makeApiMeta({
      requestId: overrides.requestId ?? "",
      page: overrides.page ?? 1,
      perPage: overrides.perPage ?? DEFAULT_LIMIT,
      total: overrides.total ?? 1,
      etag: overrides.etag ?? etagForValue(data),
      version: overrides.version ?? API_VERSION,
    }),
  };
}

export function failureResponse(
  code: string,
  message: string,
  status: number,
  details: Record<string, unknown> = {},
): Response {
  return new Response(
    JSON.stringify({ error: makeApiFailure(code, message, details).error }),
    {
      status,
      headers: { "content-type": "application/json" },
    },
  );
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

export function describeClientError(error: FoundationClientError): string {
  return `${error.code} (${error.status}): ${error.message}`;
}

function entityToWire(entity: EntityInput): EntityRecordWire {
  const id = parseEntityId(entity.id);
  return {
    id: formatEntityId(id),
    kind: id.kind,
    title: entity.title,
    updated: entity.updated ?? "2026-01-01T00:00:00Z",
    tags: [...(entity.tags ?? [])].sort(),
  };
}

function entityFromWire(raw: Record<string, unknown>): EntityRecordWire {
  const id = parseEntityId(String(raw.id ?? ""));
  return {
    id: formatEntityId(id),
    kind: id.kind,
    title: String(raw.title ?? ""),
    updated: String(raw.updated ?? ""),
    tags: Array.isArray(raw.tags) ? raw.tags.map((tag) => String(tag)) : [],
  };
}

export function healthFromWire(raw: Record<string, unknown>): HealthPayload {
  const checks: Record<string, boolean> = {};
  if (typeof raw.checks === "object" && raw.checks !== null) {
    for (const [key, value] of Object.entries(
      raw.checks as Record<string, unknown>,
    )) {
      checks[key] = value === true;
    }
  }
  return {
    status: raw.status === "degraded" ? "degraded" : "ok",
    version: typeof raw.version === "string" ? raw.version : API_VERSION,
    uptime: typeof raw.uptime === "number" ? raw.uptime : 0,
    checks,
  };
}

function snapshotFromWire(raw: Record<string, unknown>): SnapshotPayload {
  return {
    version: typeof raw.version === "string" ? raw.version : API_VERSION,
    preference:
      typeof raw.preference === "object" && raw.preference !== null
        ? (raw.preference as Record<string, unknown>)
        : {},
    entities: Array.isArray(raw.entities)
      ? raw.entities.map((entry) =>
          entityFromWire(entry as Record<string, unknown>),
        )
      : [],
    events: Array.isArray(raw.events)
      ? raw.events.map((entry) => ({ ...(entry as Record<string, unknown>) }))
      : [],
    commands: Array.isArray(raw.commands)
      ? raw.commands.map((entry) => ({ ...(entry as Record<string, unknown>) }))
      : [],
    sequence: typeof raw.sequence === "number" ? raw.sequence : 0,
  };
}

function issuesFromWire(raw: unknown): ValidationIssue[] {
  if (!Array.isArray(raw)) return [];
  return raw.map((entry) => {
    const issue = entry as Record<string, unknown>;
    return {
      code: String(issue.code ?? "unknown"),
      message: String(issue.message ?? "Invalid value"),
      path: String(issue.path ?? ""),
    };
  });
}

export interface LocalServiceOptions {
  preference?: Preference;
  entities?: readonly EntityInput[];
  events?: readonly EventRecord[];
  commands?: readonly CommandSpec[];
  uptime?: number;
}

export class LocalFoundationService {
  private preference: Preference;
  private entities: EntityRecordWire[];
  private events: EventRecord[];
  private commands: CommandSpec[];
  private readonly uptime: number;
  private sequence: number;

  constructor(options: LocalServiceOptions = {}) {
    this.preference = options.preference ?? preferenceFromWire({});
    this.entities = (options.entities ?? DEFAULT_ENTITIES).map(entityToWire);
    this.events = [...(options.events ?? [])];
    this.commands = (options.commands ?? []).map((spec) =>
      commandFromWire(commandToWire(spec)),
    );
    this.uptime = options.uptime ?? 3600;
    this.sequence =
      this.events.length === 0
        ? 0
        : Math.max(...this.events.map((event) => event.sequence)) + 1;
  }

  async handle(request: Request): Promise<Response> {
    const url = new URL(request.url);
    const route =
      url.pathname
        .split("/")
        .filter((part) => part.length > 0)
        .pop() ?? "";
    const method = request.method;
    if (
      method !== "GET" &&
      method !== "POST" &&
      method !== "PUT" &&
      method !== "DELETE"
    ) {
      return failureResponse("method_not_allowed", "Unsupported method", 405);
    }
    const body =
      method === "GET" || method === "DELETE"
        ? null
        : await request.json().catch(() => null);
    let response: Response;
    switch (route) {
      case "health":
        response = this.health(request);
        break;
      case "entities":
        response =
          method === "POST" ? this.addEntity(body) : this.entitiesRoute(url);
        break;
      case "entity":
        response = this.entityRoute(url);
        break;
      case "events":
        response =
          method === "POST" ? this.addEvent(body) : this.eventsRoute(url);
        break;
      case "commands":
        response = this.commandsRoute(url);
        break;
      case "dispatch":
        response = this.dispatchRoute(body);
        break;
      case "preferences":
        response =
          method === "GET"
            ? successResponse(preferenceToWire(this.preference))
            : this.updatePreferences(body);
        break;
      case "snapshot":
        response = successResponse(this.snapshotData());
        break;
      case "validate":
        response = this.validateRoute(body);
        break;
      default:
        response = failureResponse("not_found", `Unknown route: ${route}`, 404);
        break;
    }
    const ifNoneMatch = request.headers.get("if-none-match");
    if (ifNoneMatch !== null && response.status === 200) {
      const payload: unknown = await response
        .clone()
        .json()
        .catch(() => null);
      if (isApiEnvelope(payload) && payload.meta.etag === ifNoneMatch) {
        return new Response(null, { status: 304 });
      }
    }
    return response;
  }

  private health(request: Request): Response {
    const data: HealthPayload = {
      status: "ok",
      version: request.headers.get("x-v6-version") ?? API_VERSION,
      uptime: this.uptime,
      checks: {
        storage: true,
        events: true,
        registry: this.commands.length > 0,
      },
    };
    return successResponse(data);
  }

  private entitiesRoute(url: URL): Response {
    const kind = url.searchParams.get("kind") ?? undefined;
    const query = url.searchParams.get("q")?.toLowerCase() ?? "";
    const offset =
      Number.parseInt(url.searchParams.get("offset") ?? "0", 10) || 0;
    const limit = clampLimit(
      Number.parseInt(
        url.searchParams.get("limit") ?? String(DEFAULT_LIMIT),
        10,
      ) || DEFAULT_LIMIT,
    );
    const filtered = this.entities
      .filter(
        (entity) =>
          (kind === undefined || entity.kind === kind) &&
          entity.title.toLowerCase().includes(query),
      )
      .sort((left, right) => left.id.localeCompare(right.id));
    return successResponse(filtered.slice(offset, offset + limit), {
      page: Math.floor(offset / limit) + 1,
      perPage: limit,
      total: filtered.length,
    });
  }

  private entityRoute(url: URL): Response {
    const id = url.searchParams.get("id") ?? "";
    const issues = validateEntityIdValue(id, "id");
    if (issues.length > 0) {
      return failureResponse("invalid_id", "Entity id is invalid", 400, {
        path: "id",
      });
    }
    const entity = this.entities.find((entry) => entry.id === id);
    if (entity === undefined) {
      return failureResponse("not_found", `Unknown entity: ${id}`, 404);
    }
    return successResponse(entity);
  }

  private addEntity(body: unknown): Response {
    if (typeof body !== "object" || body === null) {
      return failureResponse("invalid_body", "Entity body is required", 400);
    }
    const entity = entityToWire(body as EntityInput);
    const existing = this.entities.findIndex((entry) => entry.id === entity.id);
    if (existing >= 0) this.entities[existing] = entity;
    else this.entities.push(entity);
    return successResponse(entity, {}, 201);
  }

  private addEvent(body: unknown): Response {
    if (typeof body !== "object" || body === null) {
      return failureResponse("invalid_body", "Event body is required", 400);
    }
    try {
      const raw = body as AppendEventInput;
      const event = normalizeEvent(raw, this.sequence);
      this.sequence += 1;
      this.events.push(event);
      return successResponse(eventToWire(event), {}, 201);
    } catch (error) {
      return failureResponse(
        "invalid_event",
        error instanceof Error ? error.message : "Invalid event",
        400,
      );
    }
  }

  private eventsRoute(url: URL): Response {
    const since = clampSequence(
      Number.parseInt(url.searchParams.get("since") ?? "0", 10) || 0,
    );
    const limit = clampLimit(
      Number.parseInt(
        url.searchParams.get("limit") ?? String(DEFAULT_LIMIT),
        10,
      ) || DEFAULT_LIMIT,
    );
    const kindRaw = url.searchParams.get("kind") ?? undefined;
    const severityRaw = url.searchParams.get("severity") ?? undefined;
    const topic = url.searchParams.get("topic") ?? undefined;
    const query: EventQuery = { sequenceMin: since, limit };
    if (kindRaw !== undefined) query.kind = parseEventKind(kindRaw);
    if (severityRaw !== undefined) query.severity = parseSeverity(severityRaw);
    if (topic !== undefined) query.topic = canonicalTopic(topic);
    const page = queryEvents(this.events, query);
    return successResponse(page.map(eventToWire), {
      page: 1,
      perPage: limit,
      total: this.events.filter((event) => event.sequence >= since).length,
    });
  }

  private commandsRoute(url: URL): Response {
    const query = url.searchParams.get("query")?.toLowerCase() ?? "";
    const category = url.searchParams.get("category") ?? undefined;
    const limit = clampLimit(
      Number.parseInt(
        url.searchParams.get("limit") ?? String(DEFAULT_LIMIT),
        10,
      ) || DEFAULT_LIMIT,
    );
    const commands = this.commands
      .filter((spec) => !spec.hidden)
      .filter((spec) => category === undefined || spec.category === category)
      .filter((spec) =>
        `${spec.id} ${spec.title} ${spec.keywords.join(" ")}`
          .toLowerCase()
          .includes(query),
      )
      .sort((left, right) => left.id.localeCompare(right.id))
      .slice(0, limit)
      .map(commandToWire);
    return successResponse(commands, { total: commands.length });
  }

  private dispatchRoute(body: unknown): Response {
    if (typeof body !== "object" || body === null) {
      return failureResponse("invalid_body", "Dispatch body is required", 400);
    }
    const id = String((body as Record<string, unknown>).id ?? "");
    const spec = this.commands.find((command) => command.id === id);
    if (spec === undefined) {
      return failureResponse("unknown_command", `Unknown command: ${id}`, 404);
    }
    const result: CommandResult = {
      commandId: id,
      status: "ok",
      reason: "",
      data: { dispatched: true },
    };
    return successResponse(result);
  }

  private updatePreferences(body: unknown): Response {
    if (typeof body !== "object" || body === null) {
      return failureResponse(
        "invalid_body",
        "Preference body is required",
        400,
      );
    }
    const current = preferenceToWire(this.preference);
    this.preference = preferenceFromWire({
      ...current,
      ...(body as Record<string, unknown>),
    });
    return successResponse(preferenceToWire(this.preference));
  }

  private snapshotData(): SnapshotPayload {
    return {
      version: API_VERSION,
      preference: preferenceToWire(this.preference),
      entities: this.entities.map((entity) => ({ ...entity })),
      events: this.events.map(eventToWire),
      commands: this.commands.map(commandToWire),
      sequence: this.sequence,
    };
  }

  private validateRoute(body: unknown): Response {
    if (typeof body !== "object" || body === null) {
      return failureResponse(
        "invalid_body",
        "Validation body is required",
        400,
      );
    }
    const raw = body as Record<string, unknown>;
    const target = String(raw.target ?? "snapshot");
    const issues = issuesFromWire(raw.issues);
    if (issues.length === 0) {
      return successResponse({ target, ok: true, issues: [] });
    }
    return successResponse(
      { target, ok: false, issues },
      { total: issues.length },
    );
  }
}

export const DEFAULT_ENTITIES: readonly EntityInput[] = [
  { id: "engagement:apollo", title: "Apollo assessment", tags: ["scope"] },
  { id: "note:welcome", title: "Welcome to RedScribe", tags: ["guide"] },
  { id: "finding:auth-01", title: "Weak session rotation", tags: ["web"] },
  { id: "evidence:handshake-01", title: "Captured handshake", tags: ["pcap"] },
];

export class KernelFoundationClient {
  private readonly transport: Transport;
  private readonly baseUrl: string;
  private readonly version: string;
  private readonly prefix: string;
  private readonly defaultLimit: number;
  private readonly etags = new Map<string, string>();
  private readonly cache = new Map<string, CachedResponse>();
  private readonly requests: Request[] = [];
  private counter = 0;

  constructor(options: ClientOptions = {}) {
    const service = new LocalFoundationService();
    this.transport =
      options.transport ?? ((request) => service.handle(request));
    this.baseUrl = options.baseUrl ?? "local://foundation";
    this.version = options.version ?? API_VERSION;
    this.prefix = options.requestPrefix ?? "v6";
    this.defaultLimit = clampLimit(options.defaultLimit ?? DEFAULT_LIMIT);
  }

  private nextId(): string {
    this.counter += 1;
    return padRequestId(this.counter, this.prefix);
  }

  private async call<T>(
    route: string,
    options: CallOptions = {},
  ): Promise<ApiEnvelope<T>> {
    const method = options.method ?? "GET";
    const query = { ...options.query };
    if (
      method === "GET" &&
      query.limit === undefined &&
      (route === "entities" || route === "events" || route === "commands")
    ) {
      query.limit = this.defaultLimit;
    }
    const url = routeUrl(this.baseUrl, route, query);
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
        throw new FoundationClientError(
          "missing_cache",
          `No cached response for ${route}`,
          304,
        );
      }
      return cached.envelope as ApiEnvelope<T>;
    }
    if (!response.ok) {
      let failure: {
        code: string;
        message: string;
        details: Record<string, unknown>;
      } = {
        code: "http_error",
        message: `Request failed with status ${response.status}`,
        details: { route },
      };
      const payload: unknown = await response.json().catch(() => null);
      if (isApiFailure(payload)) failure = payload.error;
      throw new FoundationClientError(
        failure.code,
        failure.message,
        response.status,
        failure.details,
      );
    }
    const payload: unknown = await response.json();
    if (isApiFailure(payload)) {
      throw new FoundationClientError(
        payload.error.code,
        payload.error.message,
        response.status,
        payload.error.details,
      );
    }
    if (!isApiEnvelope(payload)) {
      throw new FoundationClientError(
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
    return envelope;
  }

  async health(): Promise<HealthPayload> {
    const envelope = await this.call<Record<string, unknown>>("health");
    return healthFromWire(envelope.data);
  }

  async entities(query: EntityQuery = {}): Promise<EntityRecordWire[]> {
    const envelope = await this.call<Record<string, unknown>[]>("entities", {
      query: {
        kind: query.kind,
        q: query.q,
        limit: query.limit ?? this.defaultLimit,
        offset: query.offset,
      },
    });
    return envelope.data.map(entityFromWire);
  }

  async entity(id: string): Promise<EntityRecordWire> {
    const envelope = await this.call<Record<string, unknown>>("entity", {
      query: { id },
    });
    return entityFromWire(envelope.data);
  }

  async putEntity(input: EntityInput): Promise<EntityRecordWire> {
    const envelope = await this.call<Record<string, unknown>>("entities", {
      method: "POST",
      body: entityToWire(input),
      useEtag: false,
    });
    return entityFromWire(envelope.data);
  }

  async events(query: EventQueryWire = {}): Promise<EventRecord[]> {
    const envelope = await this.call<Record<string, unknown>[]>("events", {
      query: {
        since: query.since,
        limit: query.limit ?? this.defaultLimit,
        kind: query.kind,
        severity: query.severity,
        topic: query.topic,
      },
    });
    return envelope.data.map((entry) => eventFromWire(entry));
  }

  async appendEvent(input: AppendEventInput): Promise<EventRecord> {
    const envelope = await this.call<Record<string, unknown>>("events", {
      method: "POST",
      body: {
        kind: input.kind,
        topic: input.topic,
        severity: input.severity,
        entity: typeof input.entity === "string" ? input.entity : null,
        fields: input.fields ?? {},
      },
      useEtag: false,
    });
    return eventFromWire(envelope.data);
  }

  async commands(query: CommandQuery = {}): Promise<CommandSpec[]> {
    const envelope = await this.call<Record<string, unknown>[]>("commands", {
      query: {
        query: query.query,
        category: query.category,
        limit: query.limit ?? this.defaultLimit,
      },
    });
    return envelope.data.map((entry) => commandFromWire(entry));
  }

  async dispatch(id: string): Promise<CommandResult> {
    const envelope = await this.call<Record<string, unknown>>("dispatch", {
      method: "POST",
      body: { id },
      useEtag: false,
    });
    const result = envelope.data as unknown as CommandResult;
    return {
      commandId: String(result.commandId ?? id),
      status: result.status,
      reason: String(result.reason ?? ""),
      data: result.data ?? null,
    };
  }

  async preferences(): Promise<Preference> {
    const envelope = await this.call<Record<string, unknown>>("preferences");
    return preferenceFromWire(envelope.data);
  }

  async updatePreferences(patch: Partial<Preference>): Promise<Preference> {
    const envelope = await this.call<Record<string, unknown>>("preferences", {
      method: "PUT",
      body: preferenceToWire({ ...(await this.preferences()), ...patch }),
      useEtag: false,
    });
    return preferenceFromWire(envelope.data);
  }

  async snapshot(): Promise<SnapshotPayload> {
    const envelope = await this.call<Record<string, unknown>>("snapshot");
    return snapshotFromWire(envelope.data);
  }

  async validate(payload: ValidationPayload): Promise<{
    target: string;
    ok: boolean;
    issues: ValidationIssue[];
  }> {
    const envelope = await this.call<Record<string, unknown>>("validate", {
      method: "POST",
      body: {
        target: payload.target,
        issues: payload.issues.map((issue) => ({
          code: issue.code,
          message: issue.message,
          path: issue.path,
        })),
      },
      useEtag: false,
    });
    return {
      target: String(envelope.data.target ?? payload.target),
      ok: envelope.data.ok === true,
      issues: issuesFromWire(envelope.data.issues),
    };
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

export function isHealthOk(payload: HealthPayload): boolean {
  return (
    payload.status === "ok" &&
    Object.values(payload.checks).every((check) => check === true)
  );
}

export function healthLine(payload: HealthPayload): string {
  const checks = Object.entries(payload.checks)
    .map(([name, value]) => `${name}=${value ? "ok" : "down"}`)
    .join(" ");
  return `${payload.status} v${payload.version} uptime=${payload.uptime} ${checks}`;
}

export function dispatchOk(result: CommandResult): boolean {
  return commandSucceeded(result.status);
}

export function wireEventKind(value: unknown): EventKindType {
  return parseEventKind(value ?? EventKind.SYSTEM);
}

export function wireSeverity(value: unknown): SeverityType {
  return parseSeverity(value ?? Severity.INFO);
}

export function commandToDispatchBody(id: string): Record<string, unknown> {
  return { id };
}

export function entityIdFromWire(entity: EntityRecordWire): EntityId {
  return parseEntityId(entity.id);
}

export function snapshotEntityCount(snapshot: SnapshotPayload): number {
  return snapshot.entities.length;
}

export function snapshotSequence(snapshot: SnapshotPayload): number {
  return snapshot.sequence;
}
