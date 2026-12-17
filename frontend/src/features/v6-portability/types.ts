/**
 * Shared wire types and pure helpers for the v6 portability feature.
 *
 * The shapes mirror the Python package `redscribe.v6.portability`: archives are
 * canonical JSON bundles with a manifest, restore plans classify path diffs,
 * and every enum parses case-insensitively from wire text. Nothing here reads
 * the clock or generates random identifiers.
 */

export const API_VERSION = "6.0";
export const FORMAT_NAME = "redscribe.archive";
export const FORMAT_VERSION = 3;
export const VAULT_SCHEMA = "v8";
export const DEFAULT_COLLECTION = "documents";
export const MAX_ARCHIVE_ENTRIES = 1000;
export const MAX_PATH_LENGTH = 256;
export const MAX_LABEL_LENGTH = 120;
export const REDACTED_VALUE = "[REDACTED]";

export const DEFAULT_REDACTION_KEYS: readonly string[] = [
  "access_key",
  "api_key",
  "apikey",
  "authorization",
  "cookie",
  "credential",
  "passwd",
  "password",
  "private_key",
  "refresh_token",
  "secret",
  "session",
  "token",
];

export const EntryKind = {
  DOCUMENT: "document",
  METADATA: "metadata",
  COLLECTION: "collection",
} as const;
export type EntryKind = (typeof EntryKind)[keyof typeof EntryKind];

export const DiffKind = {
  ADDED: "added",
  REMOVED: "removed",
  CHANGED: "changed",
  UNCHANGED: "unchanged",
  CONFLICT: "conflict",
} as const;
export type DiffKind = (typeof DiffKind)[keyof typeof DiffKind];

export const ResolutionStrategy = {
  KEEP_LOCAL: "keep-local",
  KEEP_ARCHIVE: "keep-archive",
  RENAME_BOTH: "rename-both",
} as const;
export type ResolutionStrategy =
  (typeof ResolutionStrategy)[keyof typeof ResolutionStrategy];

export const DuplicatePolicy = {
  ERROR: "error",
  SKIP: "skip",
  OVERWRITE: "overwrite",
  RENAME: "rename",
} as const;
export type DuplicatePolicy =
  (typeof DuplicatePolicy)[keyof typeof DuplicatePolicy];

export const MergeStrategy = {
  PREFER_LEFT: "prefer-left",
  PREFER_RIGHT: "prefer-right",
  KEEP_BOTH: "keep-both",
} as const;
export type MergeStrategy = (typeof MergeStrategy)[keyof typeof MergeStrategy];

export const WizardStep = {
  SELECT: "select",
  PREVIEW: "preview",
  RESOLVE: "resolve",
  CONFIRM: "confirm",
  DONE: "done",
} as const;
export type WizardStep = (typeof WizardStep)[keyof typeof WizardStep];

export const TransferStatus = {
  IDLE: "idle",
  LOADING: "loading",
  READY: "ready",
  APPLYING: "applying",
  ERROR: "error",
  DONE: "done",
} as const;
export type TransferStatus =
  (typeof TransferStatus)[keyof typeof TransferStatus];

export const Tone = {
  NEUTRAL: "neutral",
  ACCENT: "accent",
  SUCCESS: "success",
  WARNING: "warning",
  DANGER: "danger",
  INFO: "info",
} as const;
export type Tone = (typeof Tone)[keyof typeof Tone];

export const ENTRY_KINDS: readonly EntryKind[] = Object.values(EntryKind);
export const DIFF_KINDS: readonly DiffKind[] = Object.values(DiffKind);
export const RESOLUTION_STRATEGIES: readonly ResolutionStrategy[] =
  Object.values(ResolutionStrategy);
export const DUPLICATE_POLICIES: readonly DuplicatePolicy[] =
  Object.values(DuplicatePolicy);
export const MERGE_STRATEGIES: readonly MergeStrategy[] =
  Object.values(MergeStrategy);
export const WIZARD_STEPS: readonly WizardStep[] = Object.values(WizardStep);

export interface ValidationIssue {
  code: string;
  message: string;
  path: string;
}

export interface ArchiveEntry {
  path: string;
  sha256: string;
  size: number;
  kind: EntryKind;
  collection: string;
  revision: number;
}

export interface ArchiveManifest {
  format: string;
  version: string;
  schema: string;
  label: string;
  sequence: number;
  entries: readonly ArchiveEntry[];
  checksum: string;
}

export interface ArchiveDocument {
  path: string;
  body: Record<string, unknown>;
}

export interface Archive {
  format: string;
  manifest: ArchiveManifest;
  documents: readonly ArchiveDocument[];
}

export interface ArchiveSummary {
  label: string;
  sequence: number;
  version: string;
  schema: string;
  checksum: string;
  documents: number;
  entries: number;
  collections: readonly string[];
  size: number;
}

export interface LocalDocument {
  path: string;
  body: Record<string, unknown>;
  collection: string;
  revision: number;
  sha256: string;
  size: number;
}

export interface RestorePolicy {
  defaultStrategy: ResolutionStrategy;
  deleteExtra: boolean;
  renameSuffix: string;
}

export interface RestoreEntry {
  path: string;
  kind: DiffKind;
  collection: string;
  localSha256: string;
  archiveSha256: string;
  localRevision: number;
  archiveRevision: number;
  resolution: ResolutionStrategy | null;
  targetPath: string;
}

export interface RestoreCounts {
  added: number;
  removed: number;
  changed: number;
  unchanged: number;
  conflict: number;
}

export interface RestorePlan {
  entries: readonly RestoreEntry[];
  counts: RestoreCounts;
  total: number;
  pending: number;
  ready: boolean;
  hasChanges: boolean;
  summary: string;
  policy: RestorePolicy;
  schema: string;
  checksum: string;
}

export interface ImportResult {
  imported: readonly string[];
  skipped: readonly string[];
  overwritten: readonly string[];
  renamed: Readonly<Record<string, string>>;
  issues: readonly ValidationIssue[];
  checksum: string;
  touched: number;
}

export interface MergeConflict {
  path: string;
  leftSha256: string;
  rightSha256: string;
  resolution: MergeStrategy;
  leftPath: string;
  rightPath: string;
  keptBoth: boolean;
}

export interface SnapshotRecord {
  snapshotId: string;
  sequence: number;
  label: string;
  tags: readonly string[];
  checksum: string;
  documents: number;
  size: number;
  schema: string;
}

export interface ApiMeta {
  requestId: string;
  page: number;
  perPage: number;
  total: number;
  etag: string;
  version: string;
}

export interface ApiEnvelope<T> {
  data: T;
  meta: ApiMeta;
}

export interface ApiErrorBody {
  code: string;
  message: string;
  details: Record<string, unknown>;
}

export interface ApiFailure {
  error: ApiErrorBody;
  meta?: ApiMeta;
}

export interface ExportOptions {
  collections: readonly string[];
  redact: boolean;
  redactionKeys: readonly string[];
  replacement: string;
  label: string;
  sequence: number;
}

export interface PrunePolicy {
  maxSnapshots: number;
  minSnapshots: number;
  keepLabeled: boolean;
  keepTagged: boolean;
}

export const DEFAULT_RESTORE_POLICY: RestorePolicy = {
  defaultStrategy: ResolutionStrategy.KEEP_LOCAL,
  deleteExtra: false,
  renameSuffix: ".archive",
};

export const DEFAULT_EXPORT_OPTIONS: ExportOptions = {
  collections: [],
  redact: false,
  redactionKeys: DEFAULT_REDACTION_KEYS,
  replacement: REDACTED_VALUE,
  label: "",
  sequence: 0,
};

export const DEFAULT_PRUNE_POLICY: PrunePolicy = {
  maxSnapshots: 5,
  minSnapshots: 1,
  keepLabeled: true,
  keepTagged: true,
};

const PATH_SEGMENT = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;
const COLLECTION_PATTERN = /^[a-z0-9][a-z0-9_-]*$/;
const SHA256_PATTERN = /^[0-9a-f]{64}$/;
const SCHEMA_PATTERN = /^v?(\d+)$/;

/** Serialize a value with sorted keys and compact separators. */
export function canonicalJson(value: unknown): string {
  return JSON.stringify(sortValue(value));
}

function sortValue(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(sortValue);
  if (value !== null && typeof value === "object") {
    const source = value as Record<string, unknown>;
    const result: Record<string, unknown> = {};
    for (const key of Object.keys(source).sort())
      result[key] = sortValue(source[key]);
    return result;
  }
  return value;
}

/**
 * A fast deterministic 32-bit FNV-1a checksum for previews.
 *
 * It is intentionally not SHA-256: browser previews only need a stable short
 * fingerprint. Integrity decisions always use the digests in the manifest.
 */
export function previewChecksum(text: string): string {
  let hash = 0x811c9dc5;
  for (let index = 0; index < text.length; index += 1) {
    hash ^= text.charCodeAt(index);
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash.toString(16).padStart(8, "0");
}

/** Return the first 12 characters of a digest for display. */
export function shortDigest(digest: string): string {
  const trimmed = digest.trim();
  if (!trimmed) return "empty";
  return trimmed.length <= 12 ? trimmed : `${trimmed.slice(0, 12)}…`;
}

/** Format a byte count with binary units. */
export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "0 B";
  if (bytes < 1024) return `${Math.round(bytes)} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(value >= 10 ? 0 : 1)} ${units[unit]}`;
}

/** Clamp a number into an inclusive range. */
export function clamp(value: number, minimum: number, maximum: number): number {
  if (!Number.isFinite(value)) return minimum;
  return Math.min(maximum, Math.max(minimum, value));
}

/** Return a percentage 0-100 for a fraction. */
export function percent(done: number, total: number): number {
  if (!Number.isFinite(total) || total <= 0) return 0;
  return Math.round(clamp((done / total) * 100, 0, 100));
}

/** Truncate text with an ellipsis, never splitting mid-marker. */
export function truncate(text: string, limit: number): string {
  const clean = text.trim();
  if (limit <= 1) return clean ? "…" : "";
  return clean.length <= limit ? clean : `${clean.slice(0, limit - 1)}…`;
}

/** Normalize a path the same way the backend does. */
export function normalizePath(raw: string): string {
  const folded = raw.trim().replace(/\\/g, "/");
  const withoutPrefix = folded.replace(/^(\.\/)+/, "");
  const collapsed = withoutPrefix.replace(/\/+/g, "/").replace(/^\/|\/$/g, "");
  if (!collapsed) throw new Error("Archive path cannot be blank");
  if (collapsed.length > MAX_PATH_LENGTH) {
    throw new Error(`Archive path exceeds ${MAX_PATH_LENGTH} characters`);
  }
  for (const segment of collapsed.split("/")) {
    if (segment === "." || segment === "..") {
      throw new Error(`Archive path cannot contain traversal segments: ${raw}`);
    }
    if (!PATH_SEGMENT.test(segment)) {
      throw new Error(`Invalid archive path segment: ${segment}`);
    }
  }
  return collapsed;
}

/** Return whether text is a normalized 64-character lowercase SHA-256 digest. */
export function isSha256(value: unknown): value is string {
  return typeof value === "string" && SHA256_PATTERN.test(value);
}

/** Return whether text is a valid collection name. */
export function isCollectionName(value: string): boolean {
  return COLLECTION_PATTERN.test(value) && value.length <= 64;
}

/** Parse a vault schema label into its numeric generation. */
export function schemaGeneration(raw: string): number {
  const match = SCHEMA_PATTERN.exec(raw.trim());
  if (!match) throw new Error(`Invalid schema version: ${raw}`);
  return Number.parseInt(match[1], 10);
}

/** Render a schema generation as the canonical `vN` label. */
export function renderSchema(generation: number): string {
  if (!Number.isInteger(generation) || generation < 1) {
    throw new Error("Schema generation must be a positive integer");
  }
  return `v${generation}`;
}

function parseMember<T extends string>(
  values: readonly T[],
  raw: string,
  label: string,
): T {
  const normalized = raw.trim().toLowerCase().replace(/_/g, "-");
  const match = values.find((value) => value === normalized);
  if (match === undefined) throw new Error(`Unknown ${label}: ${raw}`);
  return match;
}

export function parseEntryKind(raw: string): EntryKind {
  return parseMember(ENTRY_KINDS, raw, "entry kind");
}

export function parseDiffKind(raw: string): DiffKind {
  return parseMember(DIFF_KINDS, raw, "diff kind");
}

export function parseResolution(raw: string): ResolutionStrategy {
  return parseMember(RESOLUTION_STRATEGIES, raw, "resolution strategy");
}

export function parseDuplicatePolicy(raw: string): DuplicatePolicy {
  return parseMember(DUPLICATE_POLICIES, raw, "duplicate policy");
}

export function parseMergeStrategy(raw: string): MergeStrategy {
  return parseMember(MERGE_STRATEGIES, raw, "merge strategy");
}

export function parseWizardStep(raw: string): WizardStep {
  return parseMember(WIZARD_STEPS, raw, "wizard step");
}

/** Compare two archive paths in locale-independent order. */
export function comparePaths(left: string, right: string): number {
  return left < right ? -1 : left > right ? 1 : 0;
}

/** Sort documents by path without mutating the input. */
export function sortByPath<T extends { path: string }>(
  items: readonly T[],
): T[] {
  return [...items].sort((left, right) => comparePaths(left.path, right.path));
}

/** Normalize an export options object, filling defaults. */
export function makeExportOptions(
  overrides: Partial<ExportOptions> = {},
): ExportOptions {
  const merged = { ...DEFAULT_EXPORT_OPTIONS, ...overrides };
  const collections = [
    ...new Set(merged.collections.map((name) => name.trim().toLowerCase())),
  ]
    .filter(Boolean)
    .sort();
  const redactionKeys = [
    ...new Set(merged.redactionKeys.map((key) => key.trim().toLowerCase())),
  ]
    .filter(Boolean)
    .sort();
  return {
    collections,
    redact: Boolean(merged.redact),
    redactionKeys:
      redactionKeys.length > 0 ? redactionKeys : DEFAULT_REDACTION_KEYS,
    replacement: merged.replacement.trim() || REDACTED_VALUE,
    label: merged.label.trim().slice(0, MAX_LABEL_LENGTH),
    sequence: Math.max(0, Math.trunc(merged.sequence)),
  };
}

/** Normalize a prune policy, clamping it into a valid range. */
export function makePrunePolicy(
  overrides: Partial<PrunePolicy> = {},
): PrunePolicy {
  const merged = { ...DEFAULT_PRUNE_POLICY, ...overrides };
  const maxSnapshots = clamp(Math.trunc(merged.maxSnapshots), 1, 100);
  const minSnapshots = clamp(Math.trunc(merged.minSnapshots), 1, maxSnapshots);
  return {
    maxSnapshots,
    minSnapshots,
    keepLabeled: Boolean(merged.keepLabeled),
    keepTagged: Boolean(merged.keepTagged),
  };
}

/** Return a JSON-safe error body from an unknown thrown value. */
export function errorMessage(error: unknown): string {
  if (error instanceof Error) return error.message;
  if (typeof error === "string") return error;
  return "Unknown portability error";
}

/** Return whether an unknown value has the archive envelope shape. */
export function isArchive(value: unknown): value is Archive {
  if (value === null || typeof value !== "object") return false;
  const candidate = value as Record<string, unknown>;
  return (
    candidate.format === FORMAT_NAME &&
    candidate.manifest !== null &&
    typeof candidate.manifest === "object" &&
    Array.isArray(candidate.documents)
  );
}

/** Return whether an unknown value looks like a success envelope. */
export function isApiEnvelope(value: unknown): value is ApiEnvelope<unknown> {
  if (value === null || typeof value !== "object") return false;
  const candidate = value as Record<string, unknown>;
  return (
    "data" in candidate &&
    typeof candidate.meta === "object" &&
    candidate.meta !== null
  );
}

/** Return whether an unknown value looks like an error envelope. */
export function isApiFailure(value: unknown): value is ApiFailure {
  if (value === null || typeof value !== "object") return false;
  const candidate = value as Record<string, unknown>;
  const error = candidate.error;
  return (
    error !== null &&
    typeof error === "object" &&
    typeof (error as Record<string, unknown>).code === "string" &&
    typeof (error as Record<string, unknown>).message === "string"
  );
}

/** Build a deterministic validation issue. */
export function issue(
  code: string,
  message: string,
  path = "",
): ValidationIssue {
  return { code, message, path };
}
