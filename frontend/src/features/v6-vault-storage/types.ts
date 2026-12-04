export const STORAGE_TIERS = ["hot", "warm", "cold", "archive"] as const;

export type StorageTier = (typeof STORAGE_TIERS)[number];

export const DOCUMENT_KINDS = [
  "note",
  "finding",
  "evidence",
  "engagement",
  "report",
  "playbook",
  "artifact",
] as const;

export type DocumentKind = (typeof DOCUMENT_KINDS)[number];

export const CHECKSUM_ALGORITHMS = ["sha256", "sha1", "blake2b"] as const;

export type ChecksumAlgorithm = (typeof CHECKSUM_ALGORITHMS)[number];

export const COMPRESSION_CODECS = ["none", "zlib"] as const;

export type CompressionCodec = (typeof COMPRESSION_CODECS)[number];

export const SNAPSHOT_KINDS = ["manual", "automatic", "pre_restore"] as const;

export type SnapshotKind = (typeof SNAPSHOT_KINDS)[number];

export const DIFF_STATUSES = [
  "added",
  "removed",
  "changed",
  "unchanged",
] as const;

export type DiffStatus = (typeof DIFF_STATUSES)[number];

export const SEVERITIES = ["info", "warning", "error", "critical"] as const;

export type Severity = (typeof SEVERITIES)[number];

export const DIFF_FIELDS = [
  "path",
  "status",
  "sizeDelta",
  "checksum",
  "revision",
] as const;

export type DiffSortField = (typeof DIFF_FIELDS)[number];

export const SORT_FIELDS = [
  "title",
  "kind",
  "tier",
  "revision",
  "size",
  "updatedTick",
  "checksum",
] as const;

export type VaultSortField = (typeof SORT_FIELDS)[number];

export type SortDirection = "asc" | "desc";

export const VAULT_DIALOGS = [
  "none",
  "create",
  "restore",
  "retention",
  "verify",
  "shortcuts",
] as const;

export type VaultDialog = (typeof VAULT_DIALOGS)[number];

export const VAULT_REGIONS = [
  "none",
  "search",
  "browser",
  "detail",
  "inspector",
  "dialog",
] as const;

export type VaultRegion = (typeof VAULT_REGIONS)[number];

export const INSPECTOR_PANELS = [
  "quota",
  "integrity",
  "revisions",
  "journal",
] as const;

export type InspectorPanel = (typeof INSPECTOR_PANELS)[number];

export const DETAIL_TABS = [
  "overview",
  "body",
  "history",
  "integrity",
] as const;

export type DetailTab = (typeof DETAIL_TABS)[number];

export const MAX_DOCUMENT_BYTES = 5 * 1024 * 1024;
export const MAX_TITLE_LENGTH = 240;
export const MAX_TAG_LENGTH = 64;
export const MAX_TAGS = 32;
export const MAX_NOTE_LENGTH = 500;
export const MAX_ID_VALUE_LENGTH = 128;
export const MAX_PATH_LENGTH = 512;
export const MAX_SNAPSHOT_LABEL_LENGTH = 200;
export const MAX_SNAPSHOT_ID_LENGTH = 128;
export const MAX_REASON_LENGTH = 240;
export const MAX_DETAIL_LENGTH = 2000;
export const MAX_CHECKSUM_LENGTH = 128;
export const SCHEMA_VERSION = 1;

const ID_ALPHABET = new Set(["-", "_", "."]);

export interface TierMeta {
  rank: number;
  label: string;
  cold: boolean;
  description: string;
}

export const TIER_META: Record<StorageTier, TierMeta> = {
  hot: {
    rank: 0,
    label: "Hot",
    cold: false,
    description: "Active work, read eagerly and kept close.",
  },
  warm: {
    rank: 1,
    label: "Warm",
    cold: false,
    description: "Recently touched, indexed but less frequently opened.",
  },
  cold: {
    rank: 2,
    label: "Cold",
    cold: true,
    description: "Long-lived records, read on demand only.",
  },
  archive: {
    rank: 3,
    label: "Archive",
    cold: true,
    description: "Retained for compliance, excluded from eager reads.",
  },
};

export interface KindMeta {
  rank: number;
  label: string;
  structured: boolean;
  glyph: string;
}

export const KIND_META: Record<DocumentKind, KindMeta> = {
  engagement: {
    rank: 0,
    label: "Engagement",
    structured: true,
    glyph: "◆",
  },
  note: { rank: 1, label: "Note", structured: false, glyph: "▤" },
  finding: { rank: 2, label: "Finding", structured: true, glyph: "◇" },
  evidence: { rank: 3, label: "Evidence", structured: true, glyph: "▣" },
  artifact: { rank: 4, label: "Artifact", structured: true, glyph: "▧" },
  playbook: { rank: 5, label: "Playbook", structured: false, glyph: "▥" },
  report: { rank: 6, label: "Report", structured: false, glyph: "▦" },
};

export interface AlgorithmMeta {
  bytes: number;
  secure: boolean;
  label: string;
}

export const ALGORITHM_META: Record<ChecksumAlgorithm, AlgorithmMeta> = {
  sha256: { bytes: 32, secure: true, label: "SHA-256" },
  sha1: { bytes: 20, secure: false, label: "SHA-1" },
  blake2b: { bytes: 64, secure: true, label: "BLAKE2b" },
};

export interface CodecMeta {
  compressed: boolean;
  label: string;
}

export const CODEC_META: Record<CompressionCodec, CodecMeta> = {
  none: { compressed: false, label: "Uncompressed" },
  zlib: { compressed: true, label: "ZLIB" },
};

export interface SnapshotKindMeta {
  priority: number;
  system: boolean;
  label: string;
}

export const SNAPSHOT_KIND_META: Record<SnapshotKind, SnapshotKindMeta> = {
  manual: { priority: 3, system: false, label: "Manual" },
  pre_restore: { priority: 2, system: true, label: "Pre-restore" },
  automatic: { priority: 1, system: true, label: "Automatic" },
};

export interface SeverityMeta {
  rank: number;
  label: string;
  glyph: string;
}

export const SEVERITY_META: Record<Severity, SeverityMeta> = {
  info: { rank: 0, label: "Info", glyph: "i" },
  warning: { rank: 1, label: "Warning", glyph: "!" },
  error: { rank: 2, label: "Error", glyph: "×" },
  critical: { rank: 3, label: "Critical", glyph: "▲" },
};

export interface DocumentId {
  kind: DocumentKind;
  value: string;
}

export interface Document {
  id: DocumentId;
  kind: DocumentKind;
  title: string;
  body: string;
  revision: number;
  checksum: string;
  size: number;
  createdTick: number;
  updatedTick: number;
  tags: string[];
  tier: StorageTier;
  compression: CompressionCodec;
  algorithm: ChecksumAlgorithm;
  note?: string;
}

export interface Revision {
  documentId: DocumentId;
  number: number;
  checksum: string;
  size: number;
  parent: number | null;
  createdTick: number;
  note: string;
}

export interface RevisionChain {
  documentId: DocumentId;
  revisions: Revision[];
  head: number | null;
}

export interface VaultManifest {
  schema: number;
  documentCount: number;
  revisionCount: number;
  totalBytes: number;
  headRevision: number | null;
  createdTick: number;
}

export interface SnapshotEntry {
  path: string;
  checksum: string;
  size: number;
  revision: number | null;
}

export interface Snapshot {
  id: string;
  kind: SnapshotKind;
  label: string;
  createdTick: number;
  entries: SnapshotEntry[];
  checksum: string;
  size: number;
}

export interface DiffEntry {
  path: string;
  before: SnapshotEntry | null;
  after: SnapshotEntry | null;
  status: DiffStatus;
}

export interface SnapshotDiff {
  snapshotId: string;
  added: DiffEntry[];
  removed: DiffEntry[];
  changed: DiffEntry[];
  unchanged: DiffEntry[];
}

export interface IntegrityIssue {
  code: string;
  path: string;
  detail: string;
  severity: Severity;
}

export interface IntegrityReport {
  checked: number;
  issues: IntegrityIssue[];
  healthy: boolean;
  repaired: string[];
}

export interface RetentionPolicy {
  maxRevisions: number;
  maxSnapshotAgeTicks: number;
  keepSnapshots: number;
  maxBytes: number;
}

export interface QuotaUsage {
  usedBytes: number;
  maxBytes: number;
  documentCount: number;
}

export interface StoreStats {
  documentCount: number;
  revisionCount: number;
  snapshotCount: number;
  totalBytes: number;
  quota: QuotaUsage;
  tierBytes?: Partial<Record<StorageTier, number>>;
  journalCount?: number;
}

export interface WritePlan {
  documentId: DocumentId;
  revision: number;
  path: string;
  checksum: string;
  size: number;
}

export interface JournalEntry {
  sequence: number;
  action: string;
  path: string;
  checksum: string;
  tick: number;
}

export interface VaultMeta {
  requestId: string;
  page: number;
  perPage: number;
  total: number;
  etag: string;
  version: string;
}

export interface VaultEnvelope<T> {
  data: T;
  meta: VaultMeta;
}

export interface VaultFailure {
  error: {
    code: string;
    message: string;
    details: string[];
  };
  meta?: Partial<VaultMeta>;
}

export interface RetentionDraftIssue {
  field: keyof RetentionPolicy;
  message: string;
}

export function isStorageTier(value: unknown): value is StorageTier {
  return (
    typeof value === "string" &&
    (STORAGE_TIERS as readonly string[]).includes(value)
  );
}

export function parseStorageTier(value: string): StorageTier {
  const normalized = value.trim().toLowerCase();
  if (!isStorageTier(normalized)) {
    throw new Error(
      `unknown storage tier: ${value}; allowed: ${STORAGE_TIERS.join(", ")}`,
    );
  }
  return normalized;
}

export function tierRank(tier: StorageTier): number {
  return TIER_META[tier].rank;
}

export function isColdTier(tier: StorageTier): boolean {
  return TIER_META[tier].cold;
}

export function nextCooler(tier: StorageTier): StorageTier {
  return STORAGE_TIERS[Math.min(tierRank(tier) + 1, STORAGE_TIERS.length - 1)];
}

export function tierForAge(
  ageTicks: number,
  warmAfter = 10,
  coldAfter = 100,
  archiveAfter = 1000,
): StorageTier {
  const age = ensureTick(ageTicks, "ageTicks");
  if (warmAfter > coldAfter || coldAfter > archiveAfter) {
    throw new Error("tier thresholds must be ordered");
  }
  if (age >= archiveAfter) return "archive";
  if (age >= coldAfter) return "cold";
  if (age >= warmAfter) return "warm";
  return "hot";
}

export function isDocumentKind(value: unknown): value is DocumentKind {
  return (
    typeof value === "string" &&
    (DOCUMENT_KINDS as readonly string[]).includes(value)
  );
}

export function parseDocumentKind(value: string): DocumentKind {
  const normalized = value.trim().toLowerCase();
  if (!isDocumentKind(normalized)) {
    throw new Error(
      `unknown document kind: ${value}; allowed: ${DOCUMENT_KINDS.join(", ")}`,
    );
  }
  return normalized;
}

export function kindRank(kind: DocumentKind): number {
  return KIND_META[kind].rank;
}

export function isStructuredKind(kind: DocumentKind): boolean {
  return KIND_META[kind].structured;
}

export function kindGlyph(kind: DocumentKind): string {
  return KIND_META[kind].glyph;
}

export function isChecksumAlgorithm(
  value: unknown,
): value is ChecksumAlgorithm {
  return (
    typeof value === "string" &&
    (CHECKSUM_ALGORITHMS as readonly string[]).includes(value)
  );
}

export function parseChecksumAlgorithm(value: string): ChecksumAlgorithm {
  const normalized = value.trim().toLowerCase();
  if (!isChecksumAlgorithm(normalized)) {
    throw new Error(
      `unknown checksum algorithm: ${value}; allowed: ${CHECKSUM_ALGORITHMS.join(", ")}`,
    );
  }
  return normalized;
}

export function digestSize(algorithm: ChecksumAlgorithm): number {
  return ALGORITHM_META[algorithm].bytes;
}

export function digestHexLength(algorithm: ChecksumAlgorithm): number {
  return digestSize(algorithm) * 2;
}

export function isSecureAlgorithm(algorithm: ChecksumAlgorithm): boolean {
  return ALGORITHM_META[algorithm].secure;
}

export function defaultAlgorithm(): ChecksumAlgorithm {
  return "sha256";
}

export function isCompressionCodec(value: unknown): value is CompressionCodec {
  return (
    typeof value === "string" &&
    (COMPRESSION_CODECS as readonly string[]).includes(value)
  );
}

export function parseCompressionCodec(value: string): CompressionCodec {
  const normalized = value.trim().toLowerCase();
  if (!isCompressionCodec(normalized)) {
    throw new Error(
      `unknown compression codec: ${value}; allowed: ${COMPRESSION_CODECS.join(", ")}`,
    );
  }
  return normalized;
}

export function isCompressed(codec: CompressionCodec): boolean {
  return CODEC_META[codec].compressed;
}

export function isSnapshotKind(value: unknown): value is SnapshotKind {
  return (
    typeof value === "string" &&
    (SNAPSHOT_KINDS as readonly string[]).includes(value)
  );
}

export function parseSnapshotKind(value: string): SnapshotKind {
  const normalized = value.trim().toLowerCase();
  if (!isSnapshotKind(normalized)) {
    throw new Error(
      `unknown snapshot kind: ${value}; allowed: ${SNAPSHOT_KINDS.join(", ")}`,
    );
  }
  return normalized;
}

export function snapshotPriority(kind: SnapshotKind): number {
  return SNAPSHOT_KIND_META[kind].priority;
}

export function isSystemSnapshot(kind: SnapshotKind): boolean {
  return SNAPSHOT_KIND_META[kind].system;
}

export function isDiffStatus(value: unknown): value is DiffStatus {
  return (
    typeof value === "string" &&
    (DIFF_STATUSES as readonly string[]).includes(value)
  );
}

export function parseDiffStatus(value: string): DiffStatus {
  const normalized = value.trim().toLowerCase();
  if (!isDiffStatus(normalized)) {
    throw new Error(
      `unknown diff status: ${value}; allowed: ${DIFF_STATUSES.join(", ")}`,
    );
  }
  return normalized;
}

export function isSeverity(value: unknown): value is Severity {
  return (
    typeof value === "string" &&
    (SEVERITIES as readonly string[]).includes(value)
  );
}

export function parseSeverity(value: string): Severity {
  const normalized = value.trim().toLowerCase();
  if (!isSeverity(normalized)) {
    throw new Error(
      `unknown severity: ${value}; allowed: ${SEVERITIES.join(", ")}`,
    );
  }
  return normalized;
}

export function severityRank(severity: Severity): number {
  return SEVERITY_META[severity].rank;
}

export function isVaultDialog(value: unknown): value is VaultDialog {
  return (
    typeof value === "string" &&
    (VAULT_DIALOGS as readonly string[]).includes(value)
  );
}

export function isVaultRegion(value: unknown): value is VaultRegion {
  return (
    typeof value === "string" &&
    (VAULT_REGIONS as readonly string[]).includes(value)
  );
}

export function isInspectorPanel(value: unknown): value is InspectorPanel {
  return (
    typeof value === "string" &&
    (INSPECTOR_PANELS as readonly string[]).includes(value)
  );
}

export function isDetailTab(value: unknown): value is DetailTab {
  return (
    typeof value === "string" &&
    (DETAIL_TABS as readonly string[]).includes(value)
  );
}

export function isSortDirection(value: unknown): value is SortDirection {
  return value === "asc" || value === "desc";
}

export function isVaultSortField(value: unknown): value is VaultSortField {
  return (
    typeof value === "string" &&
    (SORT_FIELDS as readonly string[]).includes(value)
  );
}

export function isDiffSortField(value: unknown): value is DiffSortField {
  return (
    typeof value === "string" &&
    (DIFF_FIELDS as readonly string[]).includes(value)
  );
}

export function isApiFailure(value: unknown): value is VaultFailure {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as { error?: unknown };
  if (typeof candidate.error !== "object" || candidate.error === null) {
    return false;
  }
  const error = candidate.error as {
    code?: unknown;
    message?: unknown;
    details?: unknown;
  };
  return (
    typeof error.code === "string" &&
    typeof error.message === "string" &&
    Array.isArray(error.details) &&
    error.details.every((item) => typeof item === "string")
  );
}

export function ensureTick(value: number, label: string): number {
  if (!Number.isInteger(value) || value < 0) {
    throw new Error(`${label} must be a non-negative integer`);
  }
  return value;
}

export function clamp(value: number, min: number, max: number): number {
  if (max < min) throw new Error("clamp max must be at least min");
  return Math.min(Math.max(value, min), max);
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function isIdValueValid(value: string): boolean {
  if (value.length === 0 || value.length > MAX_ID_VALUE_LENGTH) return false;
  for (const char of value) {
    if (char === "/" || char === "\\" || char === "\0") return false;
    if (!/[\w-]/.test(char) && !ID_ALPHABET.has(char)) return false;
  }
  return true;
}

export function normalizeIdValue(value: string): string {
  const normalized = value.trim().toLowerCase().replace(/\s+/g, "-");
  if (!isIdValueValid(normalized)) {
    throw new Error(`invalid document id value: ${value}`);
  }
  return normalized;
}

export function isTagValid(value: string): boolean {
  return (
    value.length > 0 && value.length <= MAX_TAG_LENGTH && isIdValueValid(value)
  );
}

export function normalizeTags(value: string[] | string | undefined): string[] {
  const source = Array.isArray(value)
    ? value
    : typeof value === "string"
      ? value.split(",")
      : [];
  const seen = new Set<string>();
  const tags: string[] = [];
  for (const item of source) {
    const tag = item.trim().toLowerCase();
    if (!isTagValid(tag) || seen.has(tag)) continue;
    seen.add(tag);
    tags.push(tag);
    if (tags.length >= MAX_TAGS) break;
  }
  return tags;
}

export function isSafeRelativePath(value: string): boolean {
  if (value.length === 0 || value.length > MAX_PATH_LENGTH) return false;
  if (value.startsWith("/") || value.includes("\\")) return false;
  if (/^[a-zA-Z]:/.test(value)) return false;
  const segments = value.split("/");
  return segments.every(
    (segment) => segment.length > 0 && segment !== "." && segment !== "..",
  );
}

export function normalizeRelativePath(
  kind: DocumentKind,
  value: string,
): string {
  const normalized = value.trim().replace(/^\.\/+/, "");
  const segments = normalized.split("/").filter(Boolean);
  const path = segments.join("/");
  if (!isSafeRelativePath(path)) {
    throw new Error(`unsafe relative path: ${value}`);
  }
  return `${kind}/${path}`;
}

export function documentKey(id: DocumentId): string {
  return `${id.kind}/${id.value}`;
}

export function documentIdText(id: DocumentId): string {
  return `${id.kind}:${id.value}`;
}

export function parseDocumentKey(value: string): DocumentId {
  const separator = value.indexOf("/");
  if (separator <= 0) throw new Error(`invalid document key: ${value}`);
  const kind = value.slice(0, separator);
  const idValue = value.slice(separator + 1);
  if (!isDocumentKind(kind) || !isIdValueValid(idValue)) {
    throw new Error(`invalid document key: ${value}`);
  }
  return { kind, value: idValue };
}

export function makeDocumentId(kind: DocumentKind, value: string): DocumentId {
  return { kind, value: normalizeIdValue(value) };
}

export function isDocumentId(value: unknown): value is DocumentId {
  if (!isRecord(value)) return false;
  return (
    isDocumentKind(value.kind) &&
    typeof value.value === "string" &&
    isIdValueValid(value.value)
  );
}

export function isDocument(value: unknown): value is Document {
  if (!isRecord(value)) return false;
  return (
    isDocumentId(value.id) &&
    isDocumentKind(value.kind) &&
    typeof value.title === "string" &&
    typeof value.body === "string" &&
    typeof value.revision === "number" &&
    typeof value.checksum === "string" &&
    typeof value.size === "number" &&
    typeof value.createdTick === "number" &&
    typeof value.updatedTick === "number" &&
    Array.isArray(value.tags) &&
    value.tags.every((tag) => typeof tag === "string") &&
    isStorageTier(value.tier) &&
    isCompressionCodec(value.compression) &&
    isChecksumAlgorithm(value.algorithm)
  );
}

export function isRevision(value: unknown): value is Revision {
  if (!isRecord(value)) return false;
  return (
    isDocumentId(value.documentId) &&
    typeof value.number === "number" &&
    typeof value.checksum === "string" &&
    typeof value.size === "number" &&
    (value.parent === null || typeof value.parent === "number") &&
    typeof value.createdTick === "number" &&
    typeof value.note === "string"
  );
}

export function isRevisionChain(value: unknown): value is RevisionChain {
  if (!isRecord(value)) return false;
  return (
    isDocumentId(value.documentId) &&
    Array.isArray(value.revisions) &&
    value.revisions.every(isRevision) &&
    (value.head === null || typeof value.head === "number")
  );
}

export function isVaultManifest(value: unknown): value is VaultManifest {
  if (!isRecord(value)) return false;
  return (
    typeof value.schema === "number" &&
    typeof value.documentCount === "number" &&
    typeof value.revisionCount === "number" &&
    typeof value.totalBytes === "number" &&
    (value.headRevision === null || typeof value.headRevision === "number") &&
    typeof value.createdTick === "number"
  );
}

export function isSnapshotEntry(value: unknown): value is SnapshotEntry {
  if (!isRecord(value)) return false;
  return (
    typeof value.path === "string" &&
    typeof value.checksum === "string" &&
    typeof value.size === "number" &&
    (value.revision === null || typeof value.revision === "number")
  );
}

export function isSnapshot(value: unknown): value is Snapshot {
  if (!isRecord(value)) return false;
  return (
    typeof value.id === "string" &&
    isSnapshotKind(value.kind) &&
    typeof value.label === "string" &&
    typeof value.createdTick === "number" &&
    Array.isArray(value.entries) &&
    value.entries.every(isSnapshotEntry) &&
    typeof value.checksum === "string" &&
    typeof value.size === "number"
  );
}

export function isDiffEntry(value: unknown): value is DiffEntry {
  if (!isRecord(value)) return false;
  return (
    typeof value.path === "string" &&
    (value.before === null || isSnapshotEntry(value.before)) &&
    (value.after === null || isSnapshotEntry(value.after)) &&
    isDiffStatus(value.status)
  );
}

export function isSnapshotDiff(value: unknown): value is SnapshotDiff {
  if (!isRecord(value)) return false;
  return (
    typeof value.snapshotId === "string" &&
    Array.isArray(value.added) &&
    value.added.every(isDiffEntry) &&
    Array.isArray(value.removed) &&
    value.removed.every(isDiffEntry) &&
    Array.isArray(value.changed) &&
    value.changed.every(isDiffEntry) &&
    Array.isArray(value.unchanged) &&
    value.unchanged.every(isDiffEntry)
  );
}

export function isIntegrityIssue(value: unknown): value is IntegrityIssue {
  if (!isRecord(value)) return false;
  return (
    typeof value.code === "string" &&
    typeof value.path === "string" &&
    typeof value.detail === "string" &&
    isSeverity(value.severity)
  );
}

export function isIntegrityReport(value: unknown): value is IntegrityReport {
  if (!isRecord(value)) return false;
  return (
    typeof value.checked === "number" &&
    Array.isArray(value.issues) &&
    value.issues.every(isIntegrityIssue) &&
    typeof value.healthy === "boolean" &&
    Array.isArray(value.repaired) &&
    value.repaired.every((item) => typeof item === "string")
  );
}

export function isRetentionPolicy(value: unknown): value is RetentionPolicy {
  if (!isRecord(value)) return false;
  return (
    typeof value.maxRevisions === "number" &&
    typeof value.maxSnapshotAgeTicks === "number" &&
    typeof value.keepSnapshots === "number" &&
    typeof value.maxBytes === "number"
  );
}

export function isQuotaUsage(value: unknown): value is QuotaUsage {
  if (!isRecord(value)) return false;
  return (
    typeof value.usedBytes === "number" &&
    typeof value.maxBytes === "number" &&
    typeof value.documentCount === "number"
  );
}

export function isStoreStats(value: unknown): value is StoreStats {
  if (!isRecord(value)) return false;
  return (
    typeof value.documentCount === "number" &&
    typeof value.revisionCount === "number" &&
    typeof value.snapshotCount === "number" &&
    typeof value.totalBytes === "number" &&
    isQuotaUsage(value.quota)
  );
}

export function isWritePlan(value: unknown): value is WritePlan {
  if (!isRecord(value)) return false;
  return (
    isDocumentId(value.documentId) &&
    typeof value.revision === "number" &&
    typeof value.path === "string" &&
    typeof value.checksum === "string" &&
    typeof value.size === "number"
  );
}

export function isJournalEntry(value: unknown): value is JournalEntry {
  if (!isRecord(value)) return false;
  return (
    typeof value.sequence === "number" &&
    typeof value.action === "string" &&
    typeof value.path === "string" &&
    typeof value.checksum === "string" &&
    typeof value.tick === "number"
  );
}

export function validateRetentionDraft(
  draft: RetentionPolicy,
): RetentionDraftIssue[] {
  const issues: RetentionDraftIssue[] = [];
  if (!Number.isInteger(draft.maxRevisions) || draft.maxRevisions < 1) {
    issues.push({
      field: "maxRevisions",
      message: "Keep at least one revision.",
    });
  }
  if (
    !Number.isInteger(draft.maxSnapshotAgeTicks) ||
    draft.maxSnapshotAgeTicks < 0
  ) {
    issues.push({
      field: "maxSnapshotAgeTicks",
      message: "Snapshot age must be a non-negative tick count.",
    });
  }
  if (!Number.isInteger(draft.keepSnapshots) || draft.keepSnapshots < 1) {
    issues.push({
      field: "keepSnapshots",
      message: "Keep at least one snapshot.",
    });
  }
  if (!Number.isInteger(draft.maxBytes) || draft.maxBytes < 1) {
    issues.push({ field: "maxBytes", message: "Quota must be positive." });
  }
  return issues;
}

export function revisionChainHead(chain: RevisionChain): Revision | undefined {
  if (chain.head === null) return undefined;
  return chain.revisions.find((item) => item.number === chain.head);
}

export function revisionNumbers(chain: RevisionChain): number[] {
  return chain.revisions
    .map((item) => item.number)
    .sort((left, right) => left - right);
}

export function snapshotEntryMap(
  snapshot: Snapshot,
): Map<string, SnapshotEntry> {
  return new Map(snapshot.entries.map((entry) => [entry.path, entry]));
}

export function snapshotById(
  snapshots: Snapshot[],
  id: string,
): Snapshot | undefined {
  return snapshots.find((item) => item.id === id);
}

export function latestSnapshot(snapshots: Snapshot[]): Snapshot | undefined {
  return [...snapshots].sort(
    (left, right) => right.createdTick - left.createdTick,
  )[0];
}

export function newestFirstDocuments(documents: Document[]): Document[] {
  return [...documents].sort(
    (left, right) => right.updatedTick - left.updatedTick,
  );
}

export function documentsByKind(
  documents: Document[],
): Map<DocumentKind, Document[]> {
  const groups = new Map<DocumentKind, Document[]>();
  for (const kind of DOCUMENT_KINDS) groups.set(kind, []);
  for (const document of documents) {
    groups.get(document.kind)?.push(document);
  }
  return groups;
}

export function documentsByTier(
  documents: Document[],
): Map<StorageTier, Document[]> {
  const groups = new Map<StorageTier, Document[]>();
  for (const tier of STORAGE_TIERS) groups.set(tier, []);
  for (const document of documents) {
    groups.get(document.tier)?.push(document);
  }
  return groups;
}

export function documentMatchesQuery(
  document: Document,
  query: string,
): boolean {
  const needle = query.trim().toLowerCase();
  if (needle.length === 0) return true;
  return (
    document.title.toLowerCase().includes(needle) ||
    document.body.toLowerCase().includes(needle) ||
    document.id.value.includes(needle) ||
    document.tags.some((tag) => tag.includes(needle)) ||
    document.checksum.includes(needle)
  );
}

export function cloneDocument(document: Document): Document {
  return {
    ...document,
    id: { ...document.id },
    tags: [...document.tags],
  };
}

export function cloneRevision(revision: Revision): Revision {
  return { ...revision, documentId: { ...revision.documentId } };
}

export function journalActions(entries: JournalEntry[]): string[] {
  return [...new Set(entries.map((item) => item.action))].sort();
}

export function journalBySequence(entries: JournalEntry[]): JournalEntry[] {
  const seen = new Set<number>();
  return [...entries]
    .sort((left, right) => left.sequence - right.sequence)
    .filter((entry) => {
      if (seen.has(entry.sequence)) return false;
      seen.add(entry.sequence);
      return true;
    });
}

export function makeEnvelope<T>(
  data: T,
  requestId: string,
  options: Partial<VaultMeta> = {},
): VaultEnvelope<T> {
  return {
    data,
    meta: {
      requestId,
      page: options.page ?? 1,
      perPage: options.perPage ?? 50,
      total: options.total ?? 0,
      etag: options.etag ?? "",
      version: options.version ?? "v6",
    },
  };
}

export function makeFailure(
  code: string,
  message: string,
  details: string[] = [],
): VaultFailure {
  return { error: { code, message, details } };
}

export const EMPTY_RETENTION: RetentionPolicy = {
  maxRevisions: 12,
  maxSnapshotAgeTicks: 1000,
  keepSnapshots: 5,
  maxBytes: 1024 * 1024 * 1024,
};

export const EMPTY_QUOTA: QuotaUsage = {
  usedBytes: 0,
  maxBytes: EMPTY_RETENTION.maxBytes,
  documentCount: 0,
};

export const EMPTY_STATS: StoreStats = {
  documentCount: 0,
  revisionCount: 0,
  snapshotCount: 0,
  totalBytes: 0,
  quota: EMPTY_QUOTA,
  tierBytes: {},
  journalCount: 0,
};

export const EMPTY_INTEGRITY: IntegrityReport = {
  checked: 0,
  issues: [],
  healthy: true,
  repaired: [],
};

export const EMPTY_DIFF: SnapshotDiff = {
  snapshotId: "",
  added: [],
  removed: [],
  changed: [],
  unchanged: [],
};
