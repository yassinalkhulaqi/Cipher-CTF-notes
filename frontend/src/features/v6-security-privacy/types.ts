/**
 * Contracts for the v6 security & privacy surface.
 *
 * The module mirrors the Python wire vocabulary (`redscribe.v6.security`)
 * with `as const` enum objects plus matching string unions, discriminated
 * wire interfaces, and intentionally pure helpers. Every helper that renders
 * secret-adjacent data goes through `maskSecret` first, so no preview can
 * ever contain a full secret.
 */

export const PrivacyMode = {
  NORMAL: "normal",
  REDACTED: "redacted",
  LOCKED: "locked",
} as const;
export type PrivacyMode = (typeof PrivacyMode)[keyof typeof PrivacyMode];

export const PrivacyCapability = {
  READ_SECRET: "secret.read",
  WRITE_SECRET: "secret.write",
  LIST_SECRET: "secret.list",
  SCAN: "scan",
  REDACT: "redact",
  ROTATE_KEY: "key.rotate",
  MANAGE_RECOVERY: "recovery.manage",
  CHANGE_MODE: "mode.change",
  VIEW_AUDIT: "audit.view",
  EXPORT: "export",
} as const;
export type PrivacyCapability =
  (typeof PrivacyCapability)[keyof typeof PrivacyCapability];

export const SecretKind = {
  API_KEY: "api_key",
  PRIVATE_KEY: "private_key",
  JWT: "jwt",
  PASSWORD: "password",
  TOKEN: "token",
  RECOVERY_CODE: "recovery_code",
  HIGH_ENTROPY: "high_entropy",
  GENERIC: "generic",
} as const;
export type SecretKind = (typeof SecretKind)[keyof typeof SecretKind];

export const Confidence = {
  LOW: "low",
  MEDIUM: "medium",
  HIGH: "high",
} as const;
export type Confidence = (typeof Confidence)[keyof typeof Confidence];

export const AuditKind = {
  KEYRING_CREATED: "keyring.created",
  KEY_ROTATED: "keyring.rotated",
  SECRET_SEALED: "secret.sealed",
  SECRET_OPENED: "secret.opened",
  SECRET_OPEN_DENIED: "secret.denied",
  RECOVERY_ISSUED: "recovery.issued",
  RECOVERY_CONSUMED: "recovery.consumed",
  RECOVERY_REJECTED: "recovery.rejected",
  MODE_CHANGED: "mode.changed",
  SCAN_RUN: "scan.run",
  TEXT_REDACTED: "text.redacted",
  SNAPSHOT_EXPORTED: "snapshot.exported",
  SNAPSHOT_IMPORTED: "snapshot.imported",
  INTEGRITY_CHECKED: "integrity.checked",
} as const;
export type AuditKind = (typeof AuditKind)[keyof typeof AuditKind];

export const RecoveryStatus = {
  CONSUMED: "consumed",
  UNKNOWN: "unknown",
  ALREADY_USED: "already_used",
} as const;
export type RecoveryStatus =
  (typeof RecoveryStatus)[keyof typeof RecoveryStatus];

export const Severity = {
  INFO: "info",
  SUCCESS: "success",
  WARNING: "warning",
  ERROR: "error",
} as const;
export type Severity = (typeof Severity)[keyof typeof Severity];

export const PRIVACY_MODES: readonly PrivacyMode[] = Object.values(PrivacyMode);
export const PRIVACY_CAPABILITIES: readonly PrivacyCapability[] =
  Object.values(PrivacyCapability);
export const SECRET_KINDS: readonly SecretKind[] = Object.values(SecretKind);
export const CONFIDENCES: readonly Confidence[] = Object.values(Confidence);
export const AUDIT_KINDS: readonly AuditKind[] = Object.values(AuditKind);
export const RECOVERY_STATUSES: readonly RecoveryStatus[] =
  Object.values(RecoveryStatus);

export const API_VERSION = "6.0";
export const MASK_CHAR = "*";
export const REDACTED_VALUE = "[redacted]";
export const RECOVERY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
export const RECOVERY_GROUP_SIZE = 4;
export const RECOVERY_GROUPS = 4;
export const RECOVERY_LENGTH = RECOVERY_GROUP_SIZE * RECOVERY_GROUPS;
export const DEFAULT_LIMIT = 50;
export const MAX_LIMIT = 500;
export const MAX_PREVIEW = 160;
export const MAX_FINDINGS = 512;

const CONFIDENCE_RANK: Record<Confidence, number> = {
  [Confidence.LOW]: 0,
  [Confidence.MEDIUM]: 1,
  [Confidence.HIGH]: 2,
};

const SEVERITY_RANK: Record<Severity, number> = {
  [Severity.INFO]: 0,
  [Severity.SUCCESS]: 1,
  [Severity.WARNING]: 2,
  [Severity.ERROR]: 3,
};

const ID_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,95}$/;
const HEX_DIGEST = /^[0-9a-f]{64}$/;
const RECOVERY_GROUPS_PATTERN = /^[A-Z2-9]{4}(?:-[A-Z2-9]{4}){3}$/;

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
}

export interface ValidationIssue {
  code: string;
  message: string;
  path: string;
}

export interface SealedEnvelopeWire {
  v: number;
  alg: string;
  kdf: string;
  i: number;
  salt: string;
  nonce: string;
  ct: string;
  tag: string;
}

export interface KeySlotSummary {
  id: string;
  generation: number;
  key_id: string;
  iterations: number;
  retired: boolean;
  created_sequence: number;
  fingerprint: string;
}

export interface SecretRecordSummary {
  id: string;
  name: string;
  key_id: string;
  revision: number;
  created_sequence: number;
  updated_sequence: number;
  envelope_fingerprint: string;
  size_bytes: number;
}

export interface SecretAccessWire {
  record_id: string;
  name: string;
  value: string;
  redacted: boolean;
  mode: PrivacyMode;
}

export interface RecoverySummary {
  id: string;
  sequence: number;
  consumed: boolean;
  consumed_sequence: number | null;
  digest_hint: string;
}

export interface RecoveryIssueWire {
  count: number;
  first_sequence: number;
  last_sequence: number;
  summaries: RecoverySummary[];
  codes?: string[];
}

export interface RecoveryOutcomeWire {
  status: RecoveryStatus;
  record_id: string;
  remaining: number;
  message: string;
}

export interface ScanFindingWire {
  rule_id: string;
  kind: SecretKind;
  confidence: Confidence;
  start: number;
  end: number;
  line: number;
  preview: string;
}

export interface ScanSummaryWire {
  total: number;
  by_kind: Record<string, number>;
  by_confidence: Record<string, number>;
  highest: Confidence;
}

export interface ScanResultWire {
  findings: ScanFindingWire[];
  summary: ScanSummaryWire;
  redacted_preview: string;
  text_length: number;
}

export interface RedactionSpanWire {
  start: number;
  end: number;
  rule_id: string;
  replacement: string;
  original_length: number;
}

export interface RedactionResultWire {
  text?: string;
  spans: RedactionSpanWire[];
  counts: Record<string, number>;
  replacements: number;
}

export interface PrivacyStateWire {
  mode: PrivacyMode;
  capabilities: PrivacyCapability[];
  revision: number;
  reason: string;
  since_sequence: number;
}

export interface RotationResultWire {
  key_id: string;
  old_slot: string;
  new_slot: string;
  generation: number;
  rewrapped_keys: number;
  records_untouched: number;
  audit_sequence: number;
}

export interface PrivacyPostureWire {
  mode: PrivacyMode;
  capabilities: string[];
  locked: boolean;
  slots: number;
  active_generation: number;
  records: number;
  recovery_issued: number;
  recovery_available: number;
  audit_events: number;
  audit_head: string;
  checksum: string;
}

export interface AuditEntryWire {
  sequence: number;
  kind: AuditKind;
  subject: string;
  details: Record<string, string | number | boolean>;
  severity: Severity;
  previous: string;
  checksum: string;
}

export interface AuditQueryWire {
  entries: AuditEntryWire[];
  digest: {
    count: number;
    by_kind: Record<string, number>;
    by_severity: Record<string, number>;
    first_sequence: number;
    last_sequence: number;
    head: string;
  };
}

export function isPrivacyMode(value: unknown): value is PrivacyMode {
  return (
    typeof value === "string" &&
    (PRIVACY_MODES as readonly string[]).includes(value)
  );
}

export function parsePrivacyMode(value: unknown): PrivacyMode {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isPrivacyMode(normalized)) {
    throw new Error(`Unknown privacy mode: ${String(value)}`);
  }
  return normalized;
}

export function isPrivacyCapability(
  value: unknown,
): value is PrivacyCapability {
  return (
    typeof value === "string" &&
    (PRIVACY_CAPABILITIES as readonly string[]).includes(value)
  );
}

export function isSecretKind(value: unknown): value is SecretKind {
  return (
    typeof value === "string" &&
    (SECRET_KINDS as readonly string[]).includes(value)
  );
}

export function isConfidence(value: unknown): value is Confidence {
  return (
    typeof value === "string" &&
    (CONFIDENCES as readonly string[]).includes(value)
  );
}

export function parseConfidence(value: unknown): Confidence {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isConfidence(normalized)) {
    throw new Error(`Unknown confidence: ${String(value)}`);
  }
  return normalized;
}

export function confidenceRank(confidence: Confidence): number {
  return CONFIDENCE_RANK[confidence];
}

export function confidenceDominates(
  candidate: Confidence,
  minimum: Confidence,
): boolean {
  return confidenceRank(candidate) >= confidenceRank(minimum);
}

export function highestConfidence(values: readonly Confidence[]): Confidence {
  return values.reduce<Confidence>(
    (best, current) =>
      confidenceRank(current) > confidenceRank(best) ? current : best,
    Confidence.LOW,
  );
}

export function isAuditKind(value: unknown): value is AuditKind {
  return (
    typeof value === "string" &&
    (AUDIT_KINDS as readonly string[]).includes(value)
  );
}

export function parseAuditKind(value: unknown): AuditKind {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isAuditKind(normalized)) {
    throw new Error(`Unknown audit kind: ${String(value)}`);
  }
  return normalized;
}

export function isRecoveryStatus(value: unknown): value is RecoveryStatus {
  return (
    typeof value === "string" &&
    (RECOVERY_STATUSES as readonly string[]).includes(value)
  );
}

export function isSeverity(value: unknown): value is Severity {
  return (
    typeof value === "string" &&
    (Object.values(Severity) as readonly string[]).includes(value)
  );
}

export function severityRank(severity: Severity): number {
  return SEVERITY_RANK[severity];
}

export function severityForConfidence(confidence: Confidence): Severity {
  if (confidence === Confidence.HIGH) return Severity.ERROR;
  if (confidence === Confidence.MEDIUM) return Severity.WARNING;
  return Severity.INFO;
}

/**
 * The capability grants for each mode, mirroring the Python default policy.
 * `redacted` keeps every write-side capability but removes plaintext reads;
 * `locked` keeps only mode changes and audit access.
 */
const MODE_CAPABILITIES: Record<PrivacyMode, readonly PrivacyCapability[]> = {
  [PrivacyMode.NORMAL]: [...PRIVACY_CAPABILITIES],
  [PrivacyMode.REDACTED]: [
    PrivacyCapability.WRITE_SECRET,
    PrivacyCapability.LIST_SECRET,
    PrivacyCapability.SCAN,
    PrivacyCapability.REDACT,
    PrivacyCapability.ROTATE_KEY,
    PrivacyCapability.MANAGE_RECOVERY,
    PrivacyCapability.CHANGE_MODE,
    PrivacyCapability.VIEW_AUDIT,
    PrivacyCapability.EXPORT,
  ],
  [PrivacyMode.LOCKED]: [
    PrivacyCapability.CHANGE_MODE,
    PrivacyCapability.VIEW_AUDIT,
  ],
};

export function capabilitiesForMode(
  mode: PrivacyMode,
): readonly PrivacyCapability[] {
  return [...MODE_CAPABILITIES[mode]].sort((left, right) =>
    left.localeCompare(right),
  );
}

export function allowsCapability(
  mode: PrivacyMode,
  capability: PrivacyCapability,
): boolean {
  return MODE_CAPABILITIES[mode].includes(capability);
}

export function modeLabel(mode: PrivacyMode): string {
  const labels: Record<PrivacyMode, string> = {
    [PrivacyMode.NORMAL]: "Normal",
    [PrivacyMode.REDACTED]: "Redacted",
    [PrivacyMode.LOCKED]: "Locked",
  };
  return labels[mode];
}

export function modeDescription(mode: PrivacyMode): string {
  const descriptions: Record<PrivacyMode, string> = {
    [PrivacyMode.NORMAL]:
      "Secrets can be opened in plaintext after a passphrase check.",
    [PrivacyMode.REDACTED]:
      "Plaintext reads are replaced with a marker; writes and scans still work.",
    [PrivacyMode.LOCKED]:
      "Only audit access and unlocking are allowed until proof is provided.",
  };
  return descriptions[mode];
}

export function modeRestricted(mode: PrivacyMode): boolean {
  return mode !== PrivacyMode.NORMAL;
}

export function auditLabel(kind: AuditKind): string {
  const labels: Record<AuditKind, string> = {
    [AuditKind.KEYRING_CREATED]: "Keyring created",
    [AuditKind.KEY_ROTATED]: "Key rotated",
    [AuditKind.SECRET_SEALED]: "Secret sealed",
    [AuditKind.SECRET_OPENED]: "Secret opened",
    [AuditKind.SECRET_OPEN_DENIED]: "Secret open denied",
    [AuditKind.RECOVERY_ISSUED]: "Recovery codes issued",
    [AuditKind.RECOVERY_CONSUMED]: "Recovery code consumed",
    [AuditKind.RECOVERY_REJECTED]: "Recovery code rejected",
    [AuditKind.MODE_CHANGED]: "Privacy mode changed",
    [AuditKind.SCAN_RUN]: "Secret scan run",
    [AuditKind.TEXT_REDACTED]: "Text redacted",
    [AuditKind.SNAPSHOT_EXPORTED]: "Snapshot exported",
    [AuditKind.SNAPSHOT_IMPORTED]: "Snapshot imported",
    [AuditKind.INTEGRITY_CHECKED]: "Integrity checked",
  };
  return labels[kind];
}

/** Mask a secret for display: keep a short prefix and suffix, never the whole value. */
export function maskSecret(
  value: string,
  visible = 2,
  mask = MASK_CHAR,
): string {
  if (typeof value !== "string") {
    throw new Error("Only text can be masked");
  }
  if (!Number.isInteger(visible) || visible < 0) {
    throw new Error("Visible character count must be a non-negative integer");
  }
  if (value.length === 0) return "";
  if (value.length <= visible * 2 + 2) return mask.repeat(4);
  return `${value.slice(0, visible)}${mask.repeat(4)}${value.slice(-visible)}`;
}

export function normalizeRecoveryCode(raw: string): string {
  if (typeof raw !== "string") {
    throw new Error("Recovery code must be text");
  }
  const compact = raw.replace(/[\s-]+/g, "").toUpperCase();
  if (compact.length !== RECOVERY_LENGTH) {
    throw new Error(`Recovery code must contain ${RECOVERY_LENGTH} symbols`);
  }
  for (const char of compact) {
    if (!RECOVERY_ALPHABET.includes(char)) {
      throw new Error(`Recovery code contains an invalid symbol: ${char}`);
    }
  }
  return compact;
}

export function groupRecoveryCode(raw: string): string {
  if (raw.length !== RECOVERY_LENGTH) {
    throw new Error("Recovery code has an invalid shape");
  }
  const groups: string[] = [];
  for (let index = 0; index < raw.length; index += RECOVERY_GROUP_SIZE) {
    groups.push(raw.slice(index, index + RECOVERY_GROUP_SIZE));
  }
  return groups.join("-");
}

export function isRecoveryCode(raw: string): boolean {
  return (
    typeof raw === "string" &&
    RECOVERY_GROUPS_PATTERN.test(raw.trim().toUpperCase())
  );
}

export function redactRecoveryCode(code: string): string {
  const groups = groupRecoveryCode(normalizeRecoveryCode(code)).split("-");
  return [groups[0], ...groups.slice(1).map(() => "****")].join("-");
}

export function isValidId(value: string): boolean {
  return ID_PATTERN.test(value);
}

export function isValidDigest(value: string): boolean {
  return HEX_DIGEST.test(value);
}

export function truncateText(value: string, length: number): string {
  if (length < 1) return "";
  return value.length <= length ? value : `${value.slice(0, length - 1)}…`;
}

export function formatBytes(value: number): string {
  if (!Number.isFinite(value) || value < 0) return "0 B";
  if (value < 1024) return `${Math.round(value)} B`;
  const units = ["KB", "MB", "GB"];
  let scaled = value / 1024;
  let unit = units[0];
  for (const candidate of units) {
    unit = candidate;
    if (scaled < 1024) break;
    scaled /= 1024;
  }
  return `${scaled.toFixed(1)} ${unit}`;
}

export function clampLimit(limit: number): number {
  if (!Number.isFinite(limit)) return DEFAULT_LIMIT;
  return Math.min(MAX_LIMIT, Math.max(1, Math.round(limit)));
}

export type JsonValue =
  | string
  | number
  | boolean
  | null
  | JsonValue[]
  | { [key: string]: JsonValue };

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
  let hash = 2166136261;
  for (let index = 0; index < text.length; index += 1) {
    hash ^= text.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return (hash >>> 0).toString(16).padStart(8, "0");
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
    version: overrides.version ?? API_VERSION,
  };
}

export function apiMetaFromWire(raw: Record<string, unknown>): ApiMeta {
  return makeApiMeta({
    requestId: typeof raw.request_id === "string" ? raw.request_id : "",
    page: typeof raw.page === "number" ? raw.page : 1,
    perPage: typeof raw.per_page === "number" ? raw.per_page : DEFAULT_LIMIT,
    total: typeof raw.total === "number" ? raw.total : 0,
    etag: typeof raw.etag === "string" ? raw.etag : "",
    version: typeof raw.version === "string" ? raw.version : API_VERSION,
  });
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

export function isApiFailure(value: unknown): value is ApiFailure {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as Record<string, unknown>;
  if (typeof candidate.error !== "object" || candidate.error === null) {
    return false;
  }
  const error = candidate.error as Record<string, unknown>;
  return typeof error.code === "string" && typeof error.message === "string";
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

export function formatIssue(issue: ValidationIssue): string {
  return issue.path
    ? `${issue.path}: ${issue.code} (${issue.message})`
    : `${issue.code}: ${issue.message}`;
}

export function firstIssue(
  issues: readonly ValidationIssue[],
): ValidationIssue | null {
  return issues.length === 0 ? null : issues[0];
}

export function issuesAt(
  issues: readonly ValidationIssue[],
  path: string,
): ValidationIssue[] {
  return issues.filter(
    (issue) => issue.path === path || issue.path.startsWith(`${path}.`),
  );
}

export function validatePrivacyMode(raw: unknown): ValidationIssue[] {
  if (raw === undefined) return [];
  if (!isPrivacyMode(raw)) {
    return [
      validationIssue("invalid_mode", "Unsupported privacy mode", "mode"),
    ];
  }
  return [];
}

export function validateRecoveryCodeInput(raw: unknown): ValidationIssue[] {
  if (typeof raw !== "string") {
    return [
      validationIssue("invalid_type", "Recovery code must be text", "code"),
    ];
  }
  try {
    normalizeRecoveryCode(raw);
  } catch (error) {
    return [
      validationIssue(
        "invalid_recovery_code",
        error instanceof Error ? error.message : "Invalid recovery code",
        "code",
      ),
    ];
  }
  return [];
}

export function validatePassphrasePolicy(raw: unknown): ValidationIssue[] {
  if (typeof raw !== "string") {
    return [
      validationIssue("invalid_type", "Passphrase must be text", "passphrase"),
    ];
  }
  const issues: ValidationIssue[] = [];
  if (raw.length < 12) {
    issues.push(
      validationIssue(
        "weak_passphrase",
        "Passphrase must contain at least 12 characters",
        "passphrase",
      ),
    );
  }
  if (raw.length > 256) {
    issues.push(
      validationIssue(
        "too_long",
        "Passphrase must contain at most 256 characters",
        "passphrase",
      ),
    );
  }
  if (raw.length > 0 && new Set(raw).size < 4) {
    issues.push(
      validationIssue(
        "weak_passphrase",
        "Passphrase repeats too few distinct characters",
        "passphrase",
      ),
    );
  }
  return issues;
}

export function passphraseScore(passphrase: string): number {
  if (typeof passphrase !== "string" || passphrase.length === 0) return 0;
  const classes = [
    /[a-z]/.test(passphrase),
    /[A-Z]/.test(passphrase),
    /[0-9]/.test(passphrase),
    /[^A-Za-z0-9]/.test(passphrase),
  ].filter(Boolean).length;
  const length = passphrase.length;
  const lengthTier = length < 8 ? 0 : length < 12 ? 1 : length < 24 ? 2 : 3;
  if (lengthTier === 0) return 0;
  return Math.min(
    4,
    lengthTier + (classes >= 2 ? 1 : 0) + (classes >= 3 ? 1 : 0),
  );
}

export function validateSealedEnvelope(raw: unknown): ValidationIssue[] {
  if (typeof raw !== "object" || raw === null) {
    return [
      validationIssue("invalid_type", "Envelope must be an object", "envelope"),
    ];
  }
  const candidate = raw as Record<string, unknown>;
  const issues: ValidationIssue[] = [];
  const known = ["v", "alg", "kdf", "i", "salt", "nonce", "ct", "tag"];
  for (const key of known) {
    if (!(key in candidate)) {
      issues.push(
        validationIssue("missing_field", `Missing envelope field: ${key}`, key),
      );
    }
  }
  for (const key of Object.keys(candidate)) {
    if (!known.includes(key)) {
      issues.push(
        validationIssue("unknown_field", `Unknown envelope field: ${key}`, key),
      );
    }
  }
  if (candidate.v !== 1) {
    issues.push(
      validationIssue(
        "unsupported_version",
        "Envelope version is unsupported",
        "v",
      ),
    );
  }
  if (typeof candidate.i !== "number" || candidate.i < 10_000) {
    issues.push(
      validationIssue("invalid_iterations", "Iterations are too low", "i"),
    );
  }
  return issues;
}

export function summarizePosture(posture: PrivacyPostureWire): string {
  const recovery = `${posture.recovery_available}/${posture.recovery_issued}`;
  return `${modeLabel(posture.mode)} · ${posture.records} sealed · recovery ${recovery} · audit ${posture.audit_events}`;
}

export function postureIsHealthy(posture: PrivacyPostureWire): boolean {
  return !posture.locked && posture.checksum.length > 0;
}

export function describeFinding(finding: ScanFindingWire): string {
  return `${finding.rule_id} at line ${finding.line} (${finding.confidence}) ${finding.preview}`;
}

export function auditEntryLabel(entry: AuditEntryWire): string {
  const subject = entry.subject ? ` · ${entry.subject}` : "";
  return `#${entry.sequence} ${auditLabel(entry.kind)}${subject}`;
}
