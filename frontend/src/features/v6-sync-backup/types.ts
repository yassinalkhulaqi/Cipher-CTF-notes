/**
 * Shared contracts for the v6 sync and backup console.
 *
 * The wire shapes mirror the Python API: snake-case keys, string digests and
 * version vectors as plain replica-to-counter records. Values are parsed once
 * at the boundary so the rest of the feature works with validated, camel-case
 * structures. No wall-clock time is ever stored: ordering comes from Lamport
 * clocks and per-replica sequences.
 */

import { vectorFromWire } from "./vectors";

export const SYNC_API_VERSION = "6.0";
export const SYNC_SCHEMA = "sync.v1";
export const DEFAULT_LIMIT = 50;
export const MAX_LIMIT = 200;
export const MAX_HEADS = 64;
export const MAX_REPLICA_ID_LENGTH = 64;
export const MAX_ENTITY_ID_LENGTH = 128;
export const DIGEST_LENGTH = 64;

const REPLICA_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;
const ENTITY_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/;
const CHANGE_ID_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}@[1-9][0-9]*$/;
const DIGEST_PATTERN = /^[0-9a-f]{64}$/;

export const ChangeKind = {
  PUT: "put",
  DELETE: "delete",
} as const;
export type ChangeKind = (typeof ChangeKind)[keyof typeof ChangeKind];

export const VersionRelation = {
  EQUAL: "equal",
  BEFORE: "before",
  AFTER: "after",
  CONCURRENT: "concurrent",
} as const;
export type VersionRelation =
  (typeof VersionRelation)[keyof typeof VersionRelation];

export const ResolutionStrategy = {
  LAMPORT_LAST_WRITER: "lamport_last_writer",
  KEEP_BOTH: "keep_both",
  FIELD_MERGE: "field_merge",
  MANUAL: "manual",
} as const;
export type ResolutionStrategy =
  (typeof ResolutionStrategy)[keyof typeof ResolutionStrategy];

export const ConflictStatus = {
  OPEN: "open",
  RESOLVED: "resolved",
} as const;
export type ConflictStatus =
  (typeof ConflictStatus)[keyof typeof ConflictStatus];

export const ConflictKind = {
  UPDATE_UPDATE: "update_update",
  UPDATE_DELETE: "update_delete",
  DELETE_DELETE: "delete_delete",
} as const;
export type ConflictKind = (typeof ConflictKind)[keyof typeof ConflictKind];

export const SyncStatus = {
  IDLE: "idle",
  LOADING: "loading",
  READY: "ready",
  ERROR: "error",
} as const;
export type SyncStatus = (typeof SyncStatus)[keyof typeof SyncStatus];

export const SyncRoute = {
  HEALTH: "health",
  REPLICA_LIST: "replica.list",
  REPLICA_CREATE: "replica.create",
  REPLICA_GET: "replica.get",
  CHANGE_RECORD: "change.record",
  CHANGE_APPEND: "change.append",
  CHANGE_LIST: "change.list",
  CHANGE_GET: "change.get",
  SYNC_PLAN: "sync.plan",
  SYNC_PULL: "sync.pull",
  SYNC_PUSH: "sync.push",
  SYNC_COMPARE: "sync.compare",
  CONFLICT_LIST: "conflict.list",
  CONFLICT_RESOLVE: "conflict.resolve",
  CHECKPOINT_CREATE: "checkpoint.create",
  CHECKPOINT_LIST: "checkpoint.list",
  CHECKPOINT_RESTORE: "checkpoint.restore",
  LOG_COMPACT: "log.compact",
  STATE_GET: "state.get",
  VALIDATE: "validate",
} as const;
export type SyncRoute = (typeof SyncRoute)[keyof typeof SyncRoute];

export const STRATEGIES: readonly ResolutionStrategy[] =
  Object.values(ResolutionStrategy);

export type JsonValue =
  | string
  | number
  | boolean
  | null
  | JsonValue[]
  | { [key: string]: JsonValue };

export type VersionVector = Readonly<Record<string, number>>;

export interface ChangeEntry {
  readonly changeId: string;
  readonly replica: string;
  readonly sequence: number;
  readonly entityId: string;
  readonly kind: ChangeKind;
  readonly revision: VersionVector;
  readonly lamport: number;
  readonly payload: Readonly<Record<string, unknown>>;
  readonly digest: string;
}

export interface EntitySnapshot {
  readonly entityId: string;
  readonly payload: Readonly<Record<string, unknown>>;
  readonly deleted: boolean;
  readonly revision: VersionVector;
  readonly lamport: number;
  readonly heads: readonly string[];
  readonly digest: string;
}

export interface ConflictRecord {
  readonly conflictId: string;
  readonly entityId: string;
  readonly kind: ConflictKind;
  readonly heads: readonly string[];
  readonly baseDigest: string;
  readonly headDigests: readonly string[];
  readonly overlappingFields: readonly string[];
  readonly strategy: ResolutionStrategy;
  readonly status: ConflictStatus;
  readonly resolvedPayload: Readonly<Record<string, unknown>>;
  readonly unresolvedFields: readonly string[];
  readonly winner: string;
  readonly discarded: readonly string[];
}

export interface ReplicaSummary {
  readonly replica: string;
  readonly clock: number;
  readonly vector: VersionVector;
  readonly frontier: VersionVector;
  readonly pending: number;
  readonly entities: number;
  readonly tombstones: number;
  readonly conflicts: number;
  readonly openConflicts: number;
  readonly strategy: ResolutionStrategy;
}

export interface CheckpointRecord {
  readonly checkpointId: string;
  readonly sequence: number;
  readonly entryCount: number;
  readonly stateDigest: string;
  readonly logDigest: string;
  readonly label: string;
  readonly vector: VersionVector;
}

export interface CatchUpPlan {
  readonly replica: string;
  readonly count: number;
  readonly fromVector: VersionVector;
  readonly toVector: VersionVector;
  readonly needsCheckpoint: boolean;
  readonly checkpointId: string;
  readonly changeIds: readonly string[];
}

export interface SyncReport {
  readonly source: string;
  readonly target: string;
  readonly strategy: ResolutionStrategy;
  readonly transferred: number;
  readonly skipped: number;
  readonly conflicts: number;
  readonly resolved: number;
  readonly before: VersionVector;
  readonly after: VersionVector;
  readonly changed: boolean;
}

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
  readonly details: Readonly<Record<string, unknown>>;
}

export interface ApiFailure {
  readonly error: ApiErrorBody;
}

export interface ValidationIssue {
  readonly code: string;
  readonly message: string;
  readonly path: string;
}

export const EMPTY_VECTOR: VersionVector = Object.freeze({});

export function validationIssue(
  code: string,
  message: string,
  path = "",
): ValidationIssue {
  if (code.trim().length === 0 || message.trim().length === 0) {
    throw new Error("Validation issue code and message cannot be blank");
  }
  return { code, message, path };
}

export function isReplicaId(value: unknown): value is string {
  return typeof value === "string" && REPLICA_PATTERN.test(value);
}

export function parseReplicaId(value: unknown): string {
  if (!isReplicaId(value)) {
    throw new Error(`Invalid replica id: ${String(value)}`);
  }
  return value;
}

export function isEntityId(value: unknown): value is string {
  return typeof value === "string" && ENTITY_PATTERN.test(value);
}

export function parseEntityId(value: unknown): string {
  if (!isEntityId(value)) {
    throw new Error(`Invalid entity id: ${String(value)}`);
  }
  return value;
}

export function isChangeId(value: unknown): value is string {
  return typeof value === "string" && CHANGE_ID_PATTERN.test(value);
}

export function isDigest(value: unknown): value is string {
  return typeof value === "string" && DIGEST_PATTERN.test(value);
}

export function parseChangeKind(value: unknown): ChangeKind {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (normalized === ChangeKind.PUT) return ChangeKind.PUT;
  if (normalized === ChangeKind.DELETE) return ChangeKind.DELETE;
  throw new Error(`Unknown change kind: ${String(value)}`);
}

export function parseVersionRelation(value: unknown): VersionRelation {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  for (const member of Object.values(VersionRelation)) {
    if (member === normalized) return member;
  }
  throw new Error(`Unknown version relation: ${String(value)}`);
}

export function parseResolutionStrategy(value: unknown): ResolutionStrategy {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  for (const member of STRATEGIES) {
    if (member === normalized) return member;
  }
  throw new Error(`Unknown resolution strategy: ${String(value)}`);
}

export function parseConflictStatus(value: unknown): ConflictStatus {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (normalized === ConflictStatus.OPEN) return ConflictStatus.OPEN;
  if (normalized === ConflictStatus.RESOLVED) return ConflictStatus.RESOLVED;
  throw new Error(`Unknown conflict status: ${String(value)}`);
}

export function parseConflictKind(value: unknown): ConflictKind {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  for (const member of Object.values(ConflictKind)) {
    if (member === normalized) return member;
  }
  throw new Error(`Unknown conflict kind: ${String(value)}`);
}

export function strategyLabel(strategy: ResolutionStrategy): string {
  const labels: Record<ResolutionStrategy, string> = {
    [ResolutionStrategy.LAMPORT_LAST_WRITER]: "Last writer wins",
    [ResolutionStrategy.KEEP_BOTH]: "Keep both copies",
    [ResolutionStrategy.FIELD_MERGE]: "Merge fields",
    [ResolutionStrategy.MANUAL]: "Decide manually",
  };
  return labels[strategy];
}

export function conflictKindLabel(kind: ConflictKind): string {
  const labels: Record<ConflictKind, string> = {
    [ConflictKind.UPDATE_UPDATE]: "Both sides edited",
    [ConflictKind.UPDATE_DELETE]: "Edited while deleted",
    [ConflictKind.DELETE_DELETE]: "Both sides deleted",
  };
  return labels[kind];
}

export function jsonNormalize(value: unknown): JsonValue {
  if (
    value === null ||
    typeof value === "boolean" ||
    typeof value === "string"
  ) {
    return value;
  }
  if (typeof value === "number") {
    return Number.isFinite(value) ? value : null;
  }
  if (Array.isArray(value)) {
    return value.map((entry) => jsonNormalize(entry));
  }
  if (typeof value === "object") {
    const result: { [key: string]: JsonValue } = {};
    for (const key of Object.keys(value as Record<string, unknown>).sort()) {
      result[key] = jsonNormalize((value as Record<string, unknown>)[key]);
    }
    return result;
  }
  return String(value);
}

export function canonicalJson(value: unknown): string {
  return JSON.stringify(jsonNormalize(value));
}

export function stableChecksum(value: unknown): string {
  const text = canonicalJson(value);
  let first = 2166136261;
  let second = 84696351;
  for (let index = 0; index < text.length; index += 1) {
    const code = text.charCodeAt(index);
    first ^= code;
    first = Math.imul(first, 16777619);
    second ^= code + index;
    second = Math.imul(second, 16777619);
  }
  const head = (first >>> 0).toString(16).padStart(8, "0");
  const tail = (second >>> 0).toString(16).padStart(8, "0");
  return `${head}${tail}${head}${tail}`;
}

export function shortDigest(value: string, length = 12): string {
  if (length < 1) return "";
  return value.slice(0, length);
}

export function clampLimit(value: unknown): number {
  if (typeof value !== "number" || !Number.isFinite(value))
    return DEFAULT_LIMIT;
  return Math.min(MAX_LIMIT, Math.max(1, Math.round(value)));
}

export function clampOffset(value: unknown): number {
  if (typeof value !== "number" || !Number.isFinite(value)) return 0;
  return Math.max(0, Math.floor(value));
}

export function makeApiMeta(overrides: Partial<ApiMeta> = {}): ApiMeta {
  const page = overrides.page ?? 1;
  const perPage = overrides.perPage ?? DEFAULT_LIMIT;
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
    version: overrides.version ?? SYNC_API_VERSION,
  };
}

export function apiMetaFromWire(raw: Record<string, unknown>): ApiMeta {
  return makeApiMeta({
    requestId: typeof raw.request_id === "string" ? raw.request_id : "",
    page: typeof raw.page === "number" ? raw.page : 1,
    perPage: typeof raw.per_page === "number" ? raw.per_page : DEFAULT_LIMIT,
    total: typeof raw.total === "number" ? raw.total : 0,
    etag: typeof raw.etag === "string" ? raw.etag : "",
    version: typeof raw.version === "string" ? raw.version : SYNC_API_VERSION,
  });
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

export function isApiEnvelope(value: unknown): value is ApiEnvelope<unknown> {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as Record<string, unknown>;
  return (
    "data" in candidate &&
    typeof candidate.meta === "object" &&
    candidate.meta !== null
  );
}

export function makeApiFailure(
  code: string,
  message: string,
  details: Record<string, unknown> = {},
): ApiFailure {
  if (code.trim().length === 0 || message.trim().length === 0) {
    throw new Error("API error code and message cannot be blank");
  }
  return { error: { code, message, details } };
}

export function isApiFailure(value: unknown): value is ApiFailure {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as Record<string, unknown>;
  if (typeof candidate.error !== "object" || candidate.error === null) {
    return false;
  }
  const error = candidate.error as Record<string, unknown>;
  return typeof error.code === "string" && typeof error.message === "string";
}

function readString(
  raw: Record<string, unknown>,
  key: string,
  fallback = "",
): string {
  return typeof raw[key] === "string" ? (raw[key] as string) : fallback;
}

function readNumber(
  raw: Record<string, unknown>,
  key: string,
  fallback = 0,
): number {
  const value = raw[key];
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function readBoolean(raw: Record<string, unknown>, key: string): boolean {
  return raw[key] === true;
}

function readStringArray(raw: Record<string, unknown>, key: string): string[] {
  const value = raw[key];
  if (!Array.isArray(value)) return [];
  return value.map((entry) => String(entry));
}

function readRecord(
  raw: Record<string, unknown>,
  key: string,
): Record<string, unknown> {
  const value = raw[key];
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? { ...(value as Record<string, unknown>) }
    : {};
}

export function changeFromWire(raw: Record<string, unknown>): ChangeEntry {
  const replica = readString(raw, "replica");
  const sequence = readNumber(raw, "sequence");
  const changeId = readString(raw, "change_id", `${replica}@${sequence}`);
  return {
    changeId,
    replica,
    sequence,
    entityId: readString(raw, "entity_id"),
    kind: parseChangeKind(raw.kind ?? ChangeKind.PUT),
    revision: vectorFromWire(raw.revision),
    lamport: readNumber(raw, "lamport"),
    payload: readRecord(raw, "payload"),
    digest: readString(raw, "digest"),
  };
}

export function entityFromWire(raw: Record<string, unknown>): EntitySnapshot {
  return {
    entityId: readString(raw, "entity_id"),
    payload: readRecord(raw, "payload"),
    deleted: readBoolean(raw, "deleted"),
    revision: vectorFromWire(raw.revision),
    lamport: readNumber(raw, "lamport"),
    heads: readStringArray(raw, "heads"),
    digest: readString(raw, "digest"),
  };
}

export function conflictFromWire(raw: Record<string, unknown>): ConflictRecord {
  return {
    conflictId: readString(raw, "conflict_id"),
    entityId: readString(raw, "entity_id"),
    kind:
      raw.kind === undefined
        ? ConflictKind.UPDATE_UPDATE
        : parseConflictKind(raw.kind),
    heads: readStringArray(raw, "heads"),
    baseDigest: readString(raw, "base_digest"),
    headDigests: readStringArray(raw, "head_digests"),
    overlappingFields: readStringArray(raw, "overlapping_fields"),
    strategy:
      raw.strategy === undefined
        ? ResolutionStrategy.LAMPORT_LAST_WRITER
        : parseResolutionStrategy(raw.strategy),
    status:
      raw.status === undefined
        ? ConflictStatus.OPEN
        : parseConflictStatus(raw.status),
    resolvedPayload: readRecord(raw, "resolved_payload"),
    unresolvedFields: readStringArray(raw, "unresolved_fields"),
    winner: readString(raw, "winner"),
    discarded: readStringArray(raw, "discarded"),
  };
}

export function replicaFromWire(raw: Record<string, unknown>): ReplicaSummary {
  return {
    replica: readString(raw, "replica"),
    clock: readNumber(raw, "clock"),
    vector: vectorFromWire(raw.vector),
    frontier: vectorFromWire(raw.frontier),
    pending: readNumber(raw, "pending"),
    entities: readNumber(raw, "entities"),
    tombstones: readNumber(raw, "tombstones"),
    conflicts: readNumber(raw, "conflicts"),
    openConflicts: readNumber(raw, "open_conflicts"),
    strategy: parseResolutionStrategy(
      raw.strategy ?? ResolutionStrategy.LAMPORT_LAST_WRITER,
    ),
  };
}

export function checkpointFromWire(
  raw: Record<string, unknown>,
): CheckpointRecord {
  return {
    checkpointId: readString(raw, "checkpoint_id"),
    sequence: readNumber(raw, "sequence"),
    entryCount: readNumber(raw, "entry_count"),
    stateDigest: readString(raw, "state_digest"),
    logDigest: readString(raw, "log_digest"),
    label: readString(raw, "label"),
    vector: vectorFromWire(raw.vector),
  };
}

export function planFromWire(raw: Record<string, unknown>): CatchUpPlan {
  const entries = Array.isArray(raw.entries) ? raw.entries : [];
  return {
    replica: readString(raw, "replica"),
    count: readNumber(raw, "count", entries.length),
    fromVector: vectorFromWire(raw.from_vector),
    toVector: vectorFromWire(raw.to_vector),
    needsCheckpoint: readBoolean(raw, "needs_checkpoint"),
    checkpointId: readString(raw, "checkpoint_id"),
    changeIds: entries.map((entry) =>
      typeof entry === "object" && entry !== null
        ? readString(entry as Record<string, unknown>, "change_id")
        : String(entry),
    ),
  };
}

export function reportFromWire(raw: Record<string, unknown>): SyncReport {
  return {
    source: readString(raw, "source"),
    target: readString(raw, "target"),
    strategy: parseResolutionStrategy(
      raw.strategy ?? ResolutionStrategy.LAMPORT_LAST_WRITER,
    ),
    transferred: readNumber(raw, "transferred"),
    skipped: readNumber(raw, "skipped"),
    conflicts: readNumber(raw, "conflicts"),
    resolved: readNumber(raw, "resolved"),
    before: vectorFromWire(raw.before),
    after: vectorFromWire(raw.after),
    changed: readBoolean(raw, "changed"),
  };
}
