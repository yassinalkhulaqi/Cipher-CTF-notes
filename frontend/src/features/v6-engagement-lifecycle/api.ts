import {
  EngagementKind,
  EngagementState,
  MilestoneState,
  ObjectiveStatus,
  Priority,
  ScopeKind,
  type ActivityEntry,
  type Engagement,
  type EngagementDigest,
  type EngagementQuery,
  type Milestone,
  type Objective,
  type ReportLink,
  type ScopeEntry,
  type StateTransition,
  activityFromJson,
  coerceMilestoneState,
  coerceObjectiveStatus,
  coercePriority,
  coerceScopeKind,
  coerceState,
  digestEngagement,
  digestFromJson,
  engagementFromJson,
  engagementToJson,
  engagementWithActivity,
  engagementWithFields,
  engagementWithMilestones,
  engagementWithObjectives,
  engagementWithScope,
  engagementWithTransition,
  isJsonRecord,
  makeActivityEntry,
  makeEngagement,
  makeMilestone,
  makeObjective,
  makeReportLink,
  makeScopeEntry,
  makeStateTransition,
  milestoneWithState,
  objectiveWithStatus,
  paginateEngagements,
  queryEngagements,
  readCoercedArray,
  readInt,
  readStr,
  readStringMap,
  reportWithStatus,
  scopeEntryFromJson,
  scopeEntryToJson,
  uniqueStrings,
  validKinds,
  validPriorities,
  validStates,
} from "./types";

export interface ApiMeta {
  readonly requestId: string;
  readonly etag: string;
  readonly version: "v6";
  readonly method: string;
  readonly tick: number;
}

export interface ApiSuccess<T> {
  readonly data: T;
  readonly meta: ApiMeta;
}

export interface ApiErrorDetail {
  readonly code: string;
  readonly message: string;
  readonly details: readonly string[];
}

export interface ApiFailure {
  readonly error: ApiErrorDetail;
  readonly meta: ApiMeta;
}

export type ApiEnvelope<T> = ApiSuccess<T> | ApiFailure;

export interface ApiRequest {
  readonly method: string;
  readonly path: string;
  readonly headers: Readonly<Record<string, string>>;
  readonly body: string;
}

export interface ApiResponse {
  readonly status: number;
  readonly body: string;
  readonly headers: Readonly<Record<string, string>>;
}

export type ApiTransport = (request: ApiRequest) => Promise<ApiResponse>;

export interface QueryResult {
  readonly items: readonly Engagement[];
  readonly total: number;
  readonly page: number;
  readonly perPage: number;
  readonly pageCount: number;
  readonly facets: {
    readonly states: readonly string[];
    readonly kinds: readonly string[];
    readonly owners: readonly string[];
  };
}

export interface LocalClientOptions {
  readonly transport?: ApiTransport;
  readonly seed?: readonly Engagement[];
  readonly namespace?: string;
}

export class LocalEngagementClientError extends Error {
  readonly code: string;
  readonly details: readonly string[];
  readonly requestId: string;

  constructor(
    code: string,
    message: string,
    details: readonly string[],
    requestId: string,
  ) {
    super(message);
    this.name = "LocalEngagementClientError";
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }
}

export const API_METHODS = [
  "list",
  "get",
  "create",
  "update",
  "transition",
  "scope",
  "objectives",
  "milestones",
  "activity",
  "digest",
  "query",
] as const;

export type ApiMethod = (typeof API_METHODS)[number];

export function isApiMethod(value: string): value is ApiMethod {
  return API_METHODS.some((method) => method === value);
}

export function methodNames(): readonly string[] {
  return API_METHODS.slice();
}

export function describeMethod(method: ApiMethod): string {
  switch (method) {
    case "list":
      return "read every engagement";
    case "get":
      return "read one engagement";
    case "create":
      return "create a draft engagement";
    case "update":
      return "patch engagement fields";
    case "transition":
      return "move an engagement through its lifecycle";
    case "scope":
      return "add or remove scope entries";
    case "objectives":
      return "list or update objectives";
    case "milestones":
      return "list or update milestones";
    case "activity":
      return "append or list audit lines";
    case "digest":
      return "compute an engagement digest";
    case "query":
      return "filter, sort, and paginate engagements";
    default:
      return "unknown method";
  }
}

export function makeApiMeta(
  requestId: string,
  method: string,
  tick: number,
  etag: string,
): ApiMeta {
  return {
    requestId,
    etag,
    version: "v6",
    method,
    tick,
  };
}

export function successEnvelope<T>(data: T, meta: ApiMeta): ApiSuccess<T> {
  return { data, meta };
}

export function errorEnvelope(
  code: string,
  message: string,
  meta: ApiMeta,
  details: readonly string[] = [],
): ApiFailure {
  return {
    error: { code, message, details: details.slice() },
    meta,
  };
}

export function isApiFailure(value: unknown): value is ApiFailure {
  if (!isJsonRecord(value)) return false;
  if (!isJsonRecord(value.error)) return false;
  if (!isJsonRecord(value.meta)) return false;
  return (
    typeof value.error.code === "string" &&
    typeof value.error.message === "string" &&
    Array.isArray(value.error.details)
  );
}

export function isApiSuccess<T>(value: ApiEnvelope<T>): value is ApiSuccess<T> {
  return !isApiFailure(value);
}

export function apiErrorFromEnvelope(
  envelope: ApiFailure,
): LocalEngagementClientError {
  return new LocalEngagementClientError(
    envelope.error.code,
    envelope.error.message,
    envelope.error.details,
    envelope.meta.requestId,
  );
}

export function parseEnvelope<T>(
  raw: unknown,
  decoder: (value: unknown) => T,
): ApiEnvelope<T> {
  if (!isJsonRecord(raw)) {
    return errorEnvelope(
      "malformed_envelope",
      "response was not an object",
      makeApiMeta("unknown", "unknown", 0, ""),
    );
  }
  const metaRecord = isJsonRecord(raw.meta) ? raw.meta : {};
  const meta = makeApiMeta(
    readStr(metaRecord.requestId || metaRecord.request_id, "unknown"),
    readStr(metaRecord.method, "unknown"),
    readInt(metaRecord.tick),
    readStr(metaRecord.etag),
  );
  if (isApiFailure(raw)) return raw;
  if (!Object.prototype.hasOwnProperty.call(raw, "data")) {
    return errorEnvelope("missing_data", "response did not carry data", meta);
  }
  try {
    return successEnvelope(decoder(raw.data), meta);
  } catch (error) {
    const message = error instanceof Error ? error.message : "decode failed";
    return errorEnvelope("decode_failed", message, meta);
  }
}

export function unwrapEnvelope<T>(envelope: ApiEnvelope<T>): T {
  if (isApiFailure(envelope)) throw apiErrorFromEnvelope(envelope);
  return envelope.data;
}

export function makeRequest(
  method: string,
  params: Record<string, unknown>,
  requestId: string,
  path = "/v6/engagement",
): ApiRequest {
  return {
    method: "POST",
    path,
    headers: {
      "content-type": "application/json",
      "x-v6-method": method,
      "x-v6-request-id": requestId,
    },
    body: JSON.stringify({ method, params }),
  };
}

export function parseRequest(request: ApiRequest): {
  method: string;
  params: Record<string, unknown>;
} {
  let raw: unknown;
  try {
    raw = JSON.parse(request.body);
  } catch {
    return { method: "", params: {} };
  }
  if (!isJsonRecord(raw)) return { method: "", params: {} };
  const params = isJsonRecord(raw.params) ? raw.params : {};
  return { method: readStr(raw.method), params };
}

export function stableStringify(value: unknown): string {
  if (value === null || typeof value !== "object") return JSON.stringify(value);
  if (Array.isArray(value)) return `[${value.map(stableStringify).join(",")}]`;
  const record = value as Record<string, unknown>;
  const keys = Object.keys(record).sort();
  return `{${keys.map((key) => `${JSON.stringify(key)}:${stableStringify(record[key])}`).join(",")}}`;
}

export function etagFor(
  value: unknown,
  tick: number,
  requestId: string,
): string {
  const source = `${stableStringify(value)}|${tick}|${requestId}`;
  let hash = 2166136261;
  for (let index = 0; index < source.length; index += 1) {
    hash ^= source.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return `W/"${(hash >>> 0).toString(16).padStart(8, "0")}"`;
}

export function isFresh(envelope: ApiEnvelope<unknown>, etag: string): boolean {
  return !isApiFailure(envelope) && envelope.meta.etag === etag;
}

export function mergeEtags(
  current: Readonly<Record<string, string>>,
  next: Readonly<Record<string, string>>,
): Record<string, string> {
  return { ...current, ...next };
}

export function nextRequestId(namespace: string, counter: number): string {
  return `${namespace}-${String(counter).padStart(6, "0")}`;
}

function readEngagementId(params: Record<string, unknown>): string {
  return readStr(
    params.id || params.engagement_id || params.engagementId,
  ).trim();
}

function readObjectValue(
  params: Record<string, unknown>,
  key: string,
): Record<string, unknown> {
  const value = params[key];
  return isJsonRecord(value) ? value : {};
}

function readArrayValue(
  params: Record<string, unknown>,
  key: string,
): unknown[] {
  const value = params[key];
  return Array.isArray(value) ? value : [];
}

function readStringArrayValue(
  params: Record<string, unknown>,
  key: string,
): readonly string[] {
  return readArrayValue(params, key).filter(
    (item): item is string => typeof item === "string",
  );
}

function makeGuardActivity(
  engagement: Engagement,
  blockers: readonly string[],
  tick: number,
  requestId: string,
): ActivityEntry {
  return makeActivityEntry({
    id: `guard-${engagement.id}-${tick}`,
    tick,
    actor: "system",
    action: "guard_override",
    detail: blockers.join(", "),
    requestId,
  });
}

function makeForcedReviewActivity(
  engagement: Engagement,
  tick: number,
  requestId: string,
): ActivityEntry {
  return makeActivityEntry({
    id: `review-${engagement.id}-${tick}`,
    tick,
    actor: "system",
    action: "forced_review_required",
    detail: `forced transition from ${engagement.state}`,
    requestId,
  });
}

function makeCreatedActivity(
  engagement: Engagement,
  tick: number,
  requestId: string,
): ActivityEntry {
  return makeActivityEntry({
    id: `created-${engagement.id}-${tick}`,
    tick,
    actor: engagement.owner || "system",
    action: "created",
    detail: engagement.title,
    requestId,
  });
}

function makeUpdatedActivity(
  engagement: Engagement,
  tick: number,
  requestId: string,
): ActivityEntry {
  return makeActivityEntry({
    id: `updated-${engagement.id}-${tick}`,
    tick,
    actor: engagement.owner || "system",
    action: "updated",
    detail: `revision ${engagement.revision}`,
    requestId,
  });
}

export function transitionGuard(
  engagement: Engagement,
  target: EngagementState,
): readonly string[] {
  const blockers: string[] = [];
  if (target === EngagementState.ACTIVE) {
    if (engagement.owner.length === 0) blockers.push("owner_required");
    if (engagement.scope.length === 0) blockers.push("scope_required");
    if (engagement.objectives.length === 0)
      blockers.push("objectives_required");
  }
  if (target === EngagementState.REPORTING) {
    if (engagement.findings.length === 0) blockers.push("findings_required");
  }
  if (target === EngagementState.CLOSED) {
    const reports = engagement.reports.some((item) =>
      ["final", "accepted", "published"].includes(item.status),
    );
    if (!reports) blockers.push("final_report_required");
    if (
      engagement.objectives.length === 0 ||
      engagement.objectives.some(
        (item) =>
          item.status !== ObjectiveStatus.DONE &&
          item.status !== ObjectiveStatus.SKIPPED,
      )
    ) {
      blockers.push("objectives_incomplete");
    }
  }
  if (
    target === EngagementState.ARCHIVED &&
    engagement.state !== EngagementState.CLOSED
  ) {
    blockers.push("close_before_archive");
  }
  return blockers;
}

export interface MemoryStoreOptions {
  readonly seed?: readonly Engagement[];
  readonly namespace?: string;
}

export class MemoryStore {
  private readonly items = new Map<string, Engagement>();
  private tickValue = 0;
  private requestValue = 0;
  private readonly namespace: string;

  constructor(options: MemoryStoreOptions = {}) {
    this.namespace = options.namespace ?? "v6-local";
    for (const engagement of options.seed ?? []) {
      this.items.set(engagement.id, engagement);
      this.tickValue = Math.max(this.tickValue, engagement.updatedTick);
    }
  }

  nextTick(): number {
    this.tickValue += 1;
    return this.tickValue;
  }

  nextRequestId(): string {
    this.requestValue += 1;
    return nextRequestId(this.namespace, this.requestValue);
  }

  values(): readonly Engagement[] {
    return Array.from(this.items.values()).sort((a, b) =>
      a.id.localeCompare(b.id),
    );
  }

  get(id: string): Engagement | null {
    return this.items.get(id) ?? null;
  }

  put(engagement: Engagement): Engagement {
    this.items.set(engagement.id, engagement);
    return engagement;
  }

  remove(id: string): boolean {
    return this.items.delete(id);
  }

  count(): number {
    return this.items.size;
  }

  lastTick(): number {
    return this.tickValue;
  }

  requestCount(): number {
    return this.requestValue;
  }
}

export function createMemoryTransport(
  options: MemoryStoreOptions = {},
): ApiTransport {
  const store = new MemoryStore(options);
  return (request: ApiRequest): Promise<ApiResponse> => {
    const parsed = parseRequest(request);
    const requestId =
      request.headers["x-v6-request-id"] || store.nextRequestId();
    const tick = store.nextTick();
    const meta = makeApiMeta(requestId, parsed.method, tick, "");
    const respond = <T>(data: T): ApiResponse => {
      const withEtag = makeApiMeta(
        requestId,
        parsed.method,
        tick,
        etagFor(data, tick, requestId),
      );
      return {
        status: 200,
        body: JSON.stringify(successEnvelope(data, withEtag)),
        headers: { "content-type": "application/json", etag: withEtag.etag },
      };
    };
    const fail = (
      code: string,
      message: string,
      details: readonly string[] = [],
      status = 400,
    ): ApiResponse => ({
      status,
      body: JSON.stringify(errorEnvelope(code, message, meta, details)),
      headers: { "content-type": "application/json" },
    });

    switch (parsed.method) {
      case "list":
        return Promise.resolve(respond(store.values()));
      case "get": {
        const id = readEngagementId(parsed.params);
        const engagement = store.get(id);
        if (!engagement)
          return Promise.resolve(
            fail("not_found", `no engagement ${id}`, [id], 404),
          );
        return Promise.resolve(respond(engagement));
      }
      case "create": {
        const raw = readObjectValue(parsed.params, "engagement");
        let engagement = engagementFromJson(raw);
        if (engagement.id.length === 0) {
          engagement = makeEngagement({
            ...engagement,
            id: `eng-${String(store.count() + 1).padStart(4, "0")}`,
          });
        }
        if (store.get(engagement.id)) {
          return Promise.resolve(
            fail("duplicate_id", "engagement id already exists", [
              engagement.id,
            ]),
          );
        }
        engagement = makeEngagement({
          ...engagement,
          createdTick: tick,
          updatedTick: tick,
          activity: [makeCreatedActivity(engagement, tick, requestId)],
        });
        store.put(engagement);
        return Promise.resolve(respond(engagement));
      }
      case "update": {
        const id = readEngagementId(parsed.params);
        const existing = store.get(id);
        if (!existing)
          return Promise.resolve(
            fail("not_found", `no engagement ${id}`, [id], 404),
          );
        const raw = readObjectValue(parsed.params, "changes");
        const allowed = new Set([
          "title",
          "description",
          "owner",
          "kind",
          "state",
          "tags",
          "metadata",
        ]);
        const changes: Record<string, unknown> = {};
        for (const [key, value] of Object.entries(raw)) {
          if (allowed.has(key)) changes[key] = value;
        }
        let next = engagementWithFields(existing, {
          ...(typeof changes.title === "string"
            ? { title: changes.title }
            : {}),
          ...(typeof changes.description === "string"
            ? { description: changes.description }
            : {}),
          ...(typeof changes.owner === "string"
            ? { owner: changes.owner }
            : {}),
          ...(typeof changes.kind === "string"
            ? { kind: coerceKindForApi(changes.kind) }
            : {}),
          ...(typeof changes.state === "string"
            ? { state: coerceState(changes.state) }
            : {}),
          ...(Array.isArray(changes.tags)
            ? {
                tags: changes.tags.filter(
                  (item): item is string => typeof item === "string",
                ),
              }
            : {}),
          ...(isJsonRecord(changes.metadata)
            ? { metadata: readStringMap(changes.metadata) }
            : {}),
          updatedTick: tick,
        });
        next = engagementWithActivity(
          next,
          makeUpdatedActivity(next, tick, requestId),
        );
        store.put(next);
        return Promise.resolve(respond(next));
      }
      case "transition": {
        const id = readEngagementId(parsed.params);
        const existing = store.get(id);
        if (!existing)
          return Promise.resolve(
            fail("not_found", `no engagement ${id}`, [id], 404),
          );
        const target = coerceState(
          parsed.params.to_state ?? parsed.params.toState,
        );
        const forced = parsed.params.forced === true;
        const blockers = transitionGuard(existing, target);
        if (blockers.length > 0 && !forced) {
          return Promise.resolve(
            fail("guard_failed", "transition guard rejected", blockers),
          );
        }
        const transition = makeStateTransition({
          id: `transition-${id}-${tick}`,
          engagementId: id,
          fromState: existing.state,
          toState: target,
          tick,
          actor: readStr(parsed.params.actor, "system"),
          reason: readStr(parsed.params.reason),
          forced,
          requestId,
        });
        let next = engagementWithTransition(existing, transition);
        if (forced) {
          next = engagementWithActivity(
            next,
            makeGuardActivity(next, blockers, tick, requestId),
          );
          next = engagementWithActivity(
            next,
            makeForcedReviewActivity(next, tick, requestId),
          );
        }
        store.put(next);
        return Promise.resolve(respond(next));
      }
      case "scope": {
        const id = readEngagementId(parsed.params);
        const existing = store.get(id);
        if (!existing)
          return Promise.resolve(
            fail("not_found", `no engagement ${id}`, [id], 404),
          );
        const op = readStr(parsed.params.op, "list");
        let scope = existing.scope.slice();
        if (op === "add") {
          const entry = scopeEntryFromJson(parsed.params.entry);
          if (entry.value.length === 0)
            return Promise.resolve(
              fail("invalid_scope", "scope value required"),
            );
          scope = [...scope, makeScopeEntry({ ...entry, addedTick: tick })];
        } else if (op === "remove") {
          const scopeId = readStr(
            parsed.params.scope_id || parsed.params.scopeId,
          );
          scope = scope.filter((item) => item.id !== scopeId);
        } else if (op !== "list") {
          return Promise.resolve(fail("unknown_op", `unknown scope op ${op}`));
        }
        if (op !== "list") {
          store.put(
            engagementWithActivity(
              engagementWithScope(existing, scope, tick),
              makeActivityEntry({
                id: `scope-${id}-${tick}`,
                tick,
                actor: readStr(parsed.params.actor, "system"),
                action: `scope_${op}`,
                detail: `${scope.length} entries`,
                requestId,
              }),
            ),
          );
        }
        return Promise.resolve(respond(scope));
      }
      case "objectives": {
        const id = readEngagementId(parsed.params);
        const existing = store.get(id);
        if (!existing)
          return Promise.resolve(
            fail("not_found", `no engagement ${id}`, [id], 404),
          );
        const op = readStr(parsed.params.op, "list");
        if (op === "list") return Promise.resolve(respond(existing.objectives));
        if (op !== "set")
          return Promise.resolve(
            fail("unknown_op", `unknown objective op ${op}`),
          );
        const objectiveId = readStr(
          parsed.params.objective_id || parsed.params.objectiveId,
        );
        const status = coerceObjectiveStatus(parsed.params.status);
        const reason = readStr(parsed.params.reason);
        let found = false;
        const objectives = existing.objectives.map((item) => {
          if (item.id !== objectiveId) return item;
          found = true;
          return objectiveWithStatus(item, status, tick, reason);
        });
        if (!found)
          return Promise.resolve(
            fail(
              "not_found",
              `no objective ${objectiveId}`,
              [objectiveId],
              404,
            ),
          );
        store.put(
          engagementWithActivity(
            engagementWithObjectives(existing, objectives, tick),
            makeActivityEntry({
              id: `objective-${objectiveId}-${tick}`,
              tick,
              actor: readStr(parsed.params.actor, "system"),
              action: "objective_status",
              detail: `${objectiveId} -> ${status}`,
              requestId,
            }),
          ),
        );
        return Promise.resolve(respond(objectives));
      }
      case "milestones": {
        const id = readEngagementId(parsed.params);
        const existing = store.get(id);
        if (!existing)
          return Promise.resolve(
            fail("not_found", `no engagement ${id}`, [id], 404),
          );
        const op = readStr(parsed.params.op, "list");
        if (op === "list") return Promise.resolve(respond(existing.milestones));
        if (op !== "set")
          return Promise.resolve(
            fail("unknown_op", `unknown milestone op ${op}`),
          );
        const milestoneId = readStr(
          parsed.params.milestone_id || parsed.params.milestoneId,
        );
        const state = coerceMilestoneState(parsed.params.state);
        let found = false;
        const milestones = existing.milestones.map((item) => {
          if (item.id !== milestoneId) return item;
          found = true;
          return milestoneWithState(item, state, tick);
        });
        if (!found)
          return Promise.resolve(
            fail(
              "not_found",
              `no milestone ${milestoneId}`,
              [milestoneId],
              404,
            ),
          );
        store.put(
          engagementWithActivity(
            engagementWithMilestones(existing, milestones, tick),
            makeActivityEntry({
              id: `milestone-${milestoneId}-${tick}`,
              tick,
              actor: readStr(parsed.params.actor, "system"),
              action: "milestone_state",
              detail: `${milestoneId} -> ${state}`,
              requestId,
            }),
          ),
        );
        return Promise.resolve(respond(milestones));
      }
      case "activity": {
        const id = readEngagementId(parsed.params);
        const existing = store.get(id);
        if (!existing)
          return Promise.resolve(
            fail("not_found", `no engagement ${id}`, [id], 404),
          );
        const op = readStr(parsed.params.op, "list");
        if (op === "list") {
          const limit = Math.max(0, readInt(parsed.params.limit, 50));
          return Promise.resolve(respond(existing.activity.slice(-limit)));
        }
        if (op !== "append")
          return Promise.resolve(
            fail("unknown_op", `unknown activity op ${op}`),
          );
        const entry = activityFromJson(parsed.params.entry);
        const next = makeActivityEntry({ ...entry, tick, requestId });
        store.put(engagementWithActivity(existing, next));
        return Promise.resolve(respond(next));
      }
      case "digest": {
        const id = readEngagementId(parsed.params);
        const existing = store.get(id);
        if (!existing)
          return Promise.resolve(
            fail("not_found", `no engagement ${id}`, [id], 404),
          );
        return Promise.resolve(respond(digestEngagement(existing)));
      }
      case "query": {
        const raw = readObjectValue(parsed.params, "query");
        const query = queryFromApi(raw);
        const matched = queryEngagements(store.values(), query);
        const result: QueryResult = {
          items: paginateEngagements(matched, query),
          total: matched.length,
          page: query.page,
          perPage: query.perPage,
          pageCount: Math.ceil(matched.length / query.perPage),
          facets: {
            states: uniqueStrings(store.values().map((item) => item.state)),
            kinds: uniqueStrings(store.values().map((item) => item.kind)),
            owners: uniqueStrings(store.values().map((item) => item.owner)),
          },
        };
        return Promise.resolve(respond(result));
      }
      default:
        return Promise.resolve(
          fail("unknown_method", `unknown method ${parsed.method}`, [], 404),
        );
    }
  };
}

export function coerceKindForApi(value: unknown): EngagementKind {
  if (value === EngagementKind.PENTEST) return EngagementKind.PENTEST;
  if (value === EngagementKind.BUG_BOUNTY) return EngagementKind.BUG_BOUNTY;
  if (value === EngagementKind.CTF) return EngagementKind.CTF;
  if (value === EngagementKind.INTERNAL) return EngagementKind.INTERNAL;
  if (value === EngagementKind.RESEARCH) return EngagementKind.RESEARCH;
  return EngagementKind.RESEARCH;
}

export const sortKeysForApi = [
  "updated",
  "created",
  "title",
  "state",
  "kind",
  "owner",
  "risk",
  "progress",
] as const;

export function queryFromApi(raw: Record<string, unknown>): EngagementQuery {
  return {
    search: readStr(raw.search).trim(),
    states: readCoercedArray(raw.states, coerceState, validStates()),
    kinds: readCoercedArray(raw.kinds, coerceKindForApi, validKinds()),
    priorities: readCoercedArray(
      raw.priorities,
      coercePriority,
      validPriorities(),
    ),
    tags: uniqueStrings(readStringArrayValue(raw, "tags")),
    owners: uniqueStrings(readStringArrayValue(raw, "owners")),
    sort: sortKeysForApi.some((item) => item === readStr(raw.sort))
      ? (readStr(raw.sort) as EngagementQuery["sort"])
      : "updated",
    direction: readStr(raw.direction, "desc") === "asc" ? "asc" : "desc",
    page: Math.max(1, readInt(raw.page, 1)),
    perPage: Math.min(
      250,
      Math.max(1, readInt(raw.per_page ?? raw.perPage, 50)),
    ),
    includeArchived:
      raw.include_archived === true || raw.includeArchived === true,
  };
}

export class LocalEngagementClient {
  private readonly transport: ApiTransport;
  private readonly etags = new Map<string, string>();
  private readonly requests: ApiRequest[] = [];
  private counter = 0;
  private currentEnvelope: ApiEnvelope<unknown> | null = null;
  private readonly namespace: string;

  constructor(options: LocalClientOptions = {}) {
    this.namespace = options.namespace ?? "v6-client";
    this.transport = options.transport ?? createMemoryTransport(options);
  }

  private async call<T>(
    method: ApiMethod,
    params: Record<string, unknown>,
    decoder: (value: unknown) => T,
  ): Promise<T> {
    this.counter += 1;
    const request = makeRequest(
      method,
      params,
      nextRequestId(this.namespace, this.counter),
    );
    this.requests.push(request);
    const response = await this.transport(request);
    let raw: unknown;
    try {
      raw = JSON.parse(response.body);
    } catch {
      raw = null;
    }
    const envelope = parseEnvelope(raw, decoder);
    this.currentEnvelope = envelope;
    if (isApiFailure(envelope)) throw apiErrorFromEnvelope(envelope);
    this.etags.set(method, envelope.meta.etag);
    return envelope.data;
  }

  etagFor(method: ApiMethod): string {
    return this.etags.get(method) ?? "";
  }

  allEtags(): Readonly<Record<string, string>> {
    const result: Record<string, string> = {};
    for (const [method, etag] of this.etags.entries()) result[method] = etag;
    return result;
  }

  requestCount(): number {
    return this.requests.length;
  }

  lastRequest(): ApiRequest | null {
    return this.requests.length > 0
      ? this.requests[this.requests.length - 1]
      : null;
  }

  lastEnvelope(): ApiEnvelope<unknown> | null {
    return this.currentEnvelope;
  }

  async list(): Promise<readonly Engagement[]> {
    return this.call("list", {}, (value) =>
      asArray(value).map((item) => engagementFromJson(item)),
    );
  }

  async get(id: string): Promise<Engagement> {
    return this.call("get", { id }, (value) => engagementFromJson(value));
  }

  async create(engagement: Partial<Engagement>): Promise<Engagement> {
    return this.call(
      "create",
      { engagement: engagementToJson(makeEngagement(engagement)) },
      (value) => engagementFromJson(value),
    );
  }

  async update(id: string, changes: Partial<Engagement>): Promise<Engagement> {
    return this.call("update", { id, changes }, (value) =>
      engagementFromJson(value),
    );
  }

  async transition(
    id: string,
    toState: EngagementState,
    options: {
      actor?: string;
      reason?: string;
      forced?: boolean;
    } = {},
  ): Promise<Engagement> {
    return this.call(
      "transition",
      {
        id,
        to_state: toState,
        actor: options.actor ?? "system",
        reason: options.reason ?? "",
        forced: options.forced ?? false,
      },
      (value) => engagementFromJson(value),
    );
  }

  async scope(
    id: string,
    op: "list" | "add" | "remove",
    options: {
      entry?: Partial<ScopeEntry>;
      scopeId?: string;
      actor?: string;
    } = {},
  ): Promise<readonly ScopeEntry[]> {
    return this.call(
      "scope",
      {
        id,
        op,
        entry: options.entry
          ? scopeEntryToJson(makeScopeEntry(options.entry))
          : undefined,
        scope_id: options.scopeId ?? "",
        actor: options.actor ?? "system",
      },
      (value) => asArray(value).map((item) => scopeEntryFromJson(item)),
    );
  }

  async objectives(
    id: string,
    op: "list" | "set" = "list",
    options: {
      objectiveId?: string;
      status?: ObjectiveStatus;
      reason?: string;
      actor?: string;
    } = {},
  ): Promise<readonly Objective[]> {
    return this.call(
      "objectives",
      {
        id,
        op,
        objective_id: options.objectiveId ?? "",
        status: options.status ?? ObjectiveStatus.PLANNED,
        reason: options.reason ?? "",
        actor: options.actor ?? "system",
      },
      (value) =>
        asArray(value).map((item) => makeObjective(item as Partial<Objective>)),
    );
  }

  async milestones(
    id: string,
    op: "list" | "set" = "list",
    options: {
      milestoneId?: string;
      state?: MilestoneState;
      actor?: string;
    } = {},
  ): Promise<readonly Milestone[]> {
    return this.call(
      "milestones",
      {
        id,
        op,
        milestone_id: options.milestoneId ?? "",
        state: options.state ?? MilestoneState.UPCOMING,
        actor: options.actor ?? "system",
      },
      (value) =>
        asArray(value).map((item) => makeMilestone(item as Partial<Milestone>)),
    );
  }

  async activity(
    id: string,
    op: "list" | "append" = "list",
    options: { entry?: Partial<ActivityEntry>; limit?: number } = {},
  ): Promise<readonly ActivityEntry[]> {
    return this.call(
      "activity",
      {
        id,
        op,
        entry: options.entry ?? undefined,
        limit: options.limit ?? 50,
      },
      (value) =>
        op === "append"
          ? [activityFromJson(value)]
          : asArray(value).map((item) => activityFromJson(item)),
    );
  }

  async digest(id: string): Promise<EngagementDigest> {
    return this.call("digest", { id }, (value) => digestFromJson(value));
  }

  async query(query: Partial<EngagementQuery> = {}): Promise<QueryResult> {
    return this.call("query", { query }, (value) => parseQueryResult(value));
  }

  async summary(): Promise<{
    readonly count: number;
    readonly byState: Readonly<Record<string, number>>;
    readonly etags: Readonly<Record<string, string>>;
  }> {
    const values = await this.list();
    const byState: Record<string, number> = {};
    for (const state of validStates()) byState[state] = 0;
    for (const engagement of values) byState[engagement.state] += 1;
    return { count: values.length, byState, etags: this.allEtags() };
  }
}

export function asArray(value: unknown): readonly unknown[] {
  return Array.isArray(value) ? value : [];
}

export function parseQueryResult(raw: unknown): QueryResult {
  const record = isJsonRecord(raw) ? raw : {};
  const facets = isJsonRecord(record.facets) ? record.facets : {};
  return {
    items: asArray(record.items).map((item) => engagementFromJson(item)),
    total: readInt(record.total),
    page: Math.max(1, readInt(record.page, 1)),
    perPage: Math.max(1, readInt(record.per_page ?? record.perPage, 50)),
    pageCount: Math.max(0, readInt(record.page_count ?? record.pageCount)),
    facets: {
      states: readStringArrayValue(facets, "states"),
      kinds: readStringArrayValue(facets, "kinds"),
      owners: readStringArrayValue(facets, "owners"),
    },
  };
}

export function describeEnvelope<T>(envelope: ApiEnvelope<T>): string {
  if (isApiFailure(envelope)) {
    return `${envelope.error.code}: ${envelope.error.message}`;
  }
  return `${envelope.meta.method} ${envelope.meta.etag}`;
}

export function clientSummary(client: LocalEngagementClient): string {
  return `${client.requestCount()} requests · ${Object.keys(client.allEtags()).length} etags`;
}

export function makeSeedEngagements(count = 3): readonly Engagement[] {
  const values: Engagement[] = [];
  for (let index = 0; index < count; index += 1) {
    const state = validStates()[index % validStates().length];
    values.push(
      makeEngagement({
        id: `seed-${String(index + 1).padStart(3, "0")}`,
        title: `Engagement ${index + 1}`,
        kind:
          validStates().length > 0
            ? EngagementKind.PENTEST
            : EngagementKind.RESEARCH,
        state,
        owner: `owner-${index % 2}@local.invalid`,
        createdTick: index * 4,
        updatedTick: index * 4 + 2,
      }),
    );
  }
  return values;
}

export function envelopeStatus(envelope: ApiEnvelope<unknown>): number {
  return isApiFailure(envelope) ? 400 : 200;
}

export function isNotFound(error: unknown): boolean {
  return (
    error instanceof LocalEngagementClientError && error.code === "not_found"
  );
}

export function isGuardFailure(error: unknown): boolean {
  return (
    error instanceof LocalEngagementClientError && error.code === "guard_failed"
  );
}

export function parseReportStatus(raw: unknown): ReportLink {
  return makeReportLink(
    typeof raw === "string" ? { status: raw } : (raw as Partial<ReportLink>),
  );
}

export function reportWithFinalStatus(report: ReportLink): ReportLink {
  return reportWithStatus(report, "final");
}

export function parseScopeKindForApi(raw: unknown): ScopeKind {
  return coerceScopeKind(raw);
}

export function parseMilestoneStateForApi(raw: unknown): MilestoneState {
  return coerceMilestoneState(raw);
}

export function parsePriorityForApi(raw: unknown): Priority {
  return coercePriority(raw);
}

export function parseObjectiveStatusForApi(raw: unknown): ObjectiveStatus {
  return coerceObjectiveStatus(raw);
}

export function parseStateForApi(raw: unknown): EngagementState {
  return coerceState(raw);
}

export function parseEngagementForApi(raw: unknown): Engagement {
  return engagementFromJson(raw);
}

export function serializeEngagementForApi(value: Engagement): string {
  return stableStringify(engagementToJson(value));
}

export function parseActivityForApi(raw: unknown): ActivityEntry {
  return activityFromJson(raw);
}

export function parseTransitionForApi(raw: unknown): StateTransition {
  const record = isJsonRecord(raw) ? raw : {};
  return makeStateTransition({
    id: readStr(record.id),
    engagementId: readStr(record.engagement_id),
    fromState: coerceState(record.from_state),
    toState: coerceState(record.to_state),
    tick: readInt(record.tick),
    actor: readStr(record.actor),
    reason: readStr(record.reason),
    forced: record.forced === true,
    requestId: readStr(record.request_id),
  });
}

export function parseObjectiveForApi(raw: unknown): Objective {
  return makeObjective(raw as Partial<Objective>);
}

export function parseMilestoneForApi(raw: unknown): Milestone {
  return makeMilestone(raw as Partial<Milestone>);
}
