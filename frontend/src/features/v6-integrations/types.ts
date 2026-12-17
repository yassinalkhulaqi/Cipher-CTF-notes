export const AdapterCapability = {
  READ: "read",
  WRITE: "write",
  EXPORT: "export",
  IMPORT: "import",
} as const;
export type AdapterCapability =
  (typeof AdapterCapability)[keyof typeof AdapterCapability];

export const FieldType = {
  STRING: "string",
  TEXT: "text",
  INTEGER: "integer",
  NUMBER: "number",
  BOOLEAN: "boolean",
  ENUM: "enum",
  SECRET: "secret",
  JSON: "json",
} as const;
export type FieldType = (typeof FieldType)[keyof typeof FieldType];

export const ConsentDecision = {
  GRANTED: "granted",
  DENIED: "denied",
  REVOKED: "revoked",
} as const;
export type ConsentDecision =
  (typeof ConsentDecision)[keyof typeof ConsentDecision];

export const HandoffStatus = {
  OK: "ok",
  DENIED: "denied",
  INVALID_INPUT: "invalid_input",
  INVALID_OUTPUT: "invalid_output",
  FAILED: "failed",
  UNKNOWN_ADAPTER: "unknown_adapter",
  UNKNOWN_COMMAND: "unknown_command",
  DISABLED: "disabled",
} as const;
export type HandoffStatus = (typeof HandoffStatus)[keyof typeof HandoffStatus];

export const AuditAction = {
  INSTALL: "install",
  UNINSTALL: "uninstall",
  ENABLE: "enable",
  DISABLE: "disable",
  CONFIGURE: "configure",
  CONSENT_GRANTED: "consent_granted",
  CONSENT_DENIED: "consent_denied",
  CONSENT_REVOKED: "consent_revoked",
  GRANT: "grant",
  REVOKE: "revoke",
  INVOKE: "invoke",
  INVOKE_DENIED: "invoke_denied",
  INVOKE_FAILED: "invoke_failed",
} as const;
export type AuditAction = (typeof AuditAction)[keyof typeof AuditAction];

export const AuditOutcome = {
  OK: "ok",
  DENIED: "denied",
  FAILED: "failed",
  INFO: "info",
} as const;
export type AuditOutcome = (typeof AuditOutcome)[keyof typeof AuditOutcome];

export const CAPABILITIES: readonly AdapterCapability[] =
  Object.values(AdapterCapability);
export const FIELD_TYPES: readonly FieldType[] = Object.values(FieldType);
export const CONSENT_DECISIONS: readonly ConsentDecision[] =
  Object.values(ConsentDecision);
export const HANDOFF_STATUSES: readonly HandoffStatus[] =
  Object.values(HandoffStatus);
export const AUDIT_ACTIONS: readonly AuditAction[] = Object.values(AuditAction);
export const AUDIT_OUTCOMES: readonly AuditOutcome[] =
  Object.values(AuditOutcome);

export const API_VERSION = "6.0";
export const PROTOCOL_VERSION = "1.0.0";
export const MANIFEST_VERSION = "1.0";
export const MAX_ID_LENGTH = 128;
export const MAX_NAME_LENGTH = 120;
export const MAX_DESCRIPTION_LENGTH = 500;
export const MAX_COMMANDS = 32;
export const MAX_CONFIG_FIELDS = 32;
export const MAX_SCHEMA_FIELDS = 64;
export const MAX_CAPABILITIES = 4;
export const MAX_CHOICES = 32;
export const MAX_TAGS = 12;
export const MAX_TEXT_VALUE = 8192;
export const MAX_AUDIT_ENTRIES = 500;

export interface SemanticVersion {
  major: number;
  minor: number;
  patch: number;
}

export interface VersionRange {
  minimum: string;
  maximum: string | null;
  minimumInclusive: boolean;
  maximumInclusive: boolean;
}

export interface SchemaField {
  name: string;
  fieldType: FieldType;
  required: boolean;
  description: string;
  choices: string[];
  minimum: number | null;
  maximum: number | null;
}

export interface SchemaSpec {
  name: string;
  fields: SchemaField[];
  description: string;
  allowUnknown: boolean;
}

export interface ConfigField {
  name: string;
  fieldType: FieldType;
  required: boolean;
  defaultValue: unknown;
  secret: boolean;
  description: string;
  choices: string[];
  minimum: number | null;
  maximum: number | null;
}

export interface AdapterCommand {
  id: string;
  name: string;
  summary: string;
  inputSchema: SchemaSpec | null;
  outputSchema: SchemaSpec | null;
  requires: AdapterCapability[];
  handler: string;
}

export interface AdapterManifest {
  id: string;
  name: string;
  version: string;
  description: string;
  capabilities: AdapterCapability[];
  inputSchema: SchemaSpec;
  outputSchema: SchemaSpec;
  configFields: ConfigField[];
  commands: AdapterCommand[];
  protocolRange: VersionRange;
  tags: string[];
}

export interface ValidationIssue {
  code: string;
  message: string;
  path: string;
}

export interface ConsentRecord {
  consentId: string;
  adapterId: string;
  capabilities: AdapterCapability[];
  decision: ConsentDecision;
  reason: string;
  sequence: number;
  revision: number;
}

export interface GrantRecord {
  adapterId: string;
  capability: AdapterCapability;
  granted: boolean;
  consentId: string;
  sequence: number;
  revision: number;
}

export interface CapabilityDecision {
  adapterId: string;
  capability: AdapterCapability;
  allowed: boolean;
  reason: string;
  consentId: string;
}

export interface AdapterInstallation {
  adapterId: string;
  manifest: AdapterManifest;
  enabled: boolean;
  revision: number;
  installedSequence: number;
  config: Record<string, unknown>;
  secretRefs: string[];
}

export interface AdapterSummary {
  id: string;
  name: string;
  version: string;
  description: string;
  capabilities: AdapterCapability[];
  enabled: boolean;
  revision: number;
  commandIds: string[];
  tags: string[];
}

export interface HandoffRequest {
  requestId: string;
  adapterId: string;
  commandId: string;
  payload: Record<string, unknown>;
  config: Record<string, unknown>;
}

export interface HandoffResponse {
  requestId: string;
  adapterId: string;
  commandId: string;
  status: HandoffStatus;
  output: Record<string, unknown> | null;
  issues: ValidationIssue[];
  errorCode: string;
  errorMessage: string;
  adapterRevision: number;
  auditSequence: number;
}

export interface AuditEntry {
  sequence: number;
  action: AuditAction;
  outcome: AuditOutcome;
  adapterId: string;
  commandId: string;
  message: string;
  fields: Record<string, unknown>;
  revision: number;
}

export interface AuditDraft {
  action: AuditAction;
  outcome: AuditOutcome;
  adapterId?: string;
  commandId?: string;
  message?: string;
  fields?: Record<string, unknown>;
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
}

const ID_PATTERN = /^[a-z0-9][a-z0-9._-]{0,127}$/;
const COMMAND_PATTERN = /^[a-z0-9][a-z0-9._-]{0,63}$/;
const FIELD_PATTERN = /^[a-z][a-z0-9_]{0,63}$/;
const VERSION_PATTERN = /^(\d{1,6})\.(\d{1,6})\.(\d{1,6})$/;
const CONSENT_PATTERN = /^consent-\d{6}$/;
const HANDOFF_PATTERN = /^handoff-\d{6}$/;

export function isCapability(value: unknown): value is AdapterCapability {
  return (
    typeof value === "string" &&
    CAPABILITIES.includes(value as AdapterCapability)
  );
}

export function parseCapability(value: unknown): AdapterCapability {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isCapability(normalized)) {
    throw new Error(`Unknown adapter capability: ${String(value)}`);
  }
  return normalized;
}

export function parseCapabilities(
  values: readonly unknown[],
): AdapterCapability[] {
  const unique = new Set<AdapterCapability>();
  for (const value of values) unique.add(parseCapability(value));
  return sortCapabilities([...unique]);
}

export function capabilityRank(capability: AdapterCapability): number {
  return CAPABILITIES.indexOf(capability);
}

export function sortCapabilities(
  values: readonly AdapterCapability[],
): AdapterCapability[] {
  return [...values].sort((left, right) => left.localeCompare(right));
}

export function describeCapabilities(
  values: readonly AdapterCapability[],
): string {
  return sortCapabilities(values).join(", ") || "none";
}

export function requiresConsent(values: readonly AdapterCapability[]): boolean {
  return values.some(
    (entry) =>
      entry === AdapterCapability.WRITE || entry === AdapterCapability.IMPORT,
  );
}

export function isFieldType(value: unknown): value is FieldType {
  return typeof value === "string" && FIELD_TYPES.includes(value as FieldType);
}

export function parseFieldType(value: unknown): FieldType {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isFieldType(normalized)) {
    throw new Error(`Unknown field type: ${String(value)}`);
  }
  return normalized;
}

export function isConsentDecision(value: unknown): value is ConsentDecision {
  return (
    typeof value === "string" &&
    CONSENT_DECISIONS.includes(value as ConsentDecision)
  );
}

export function parseConsentDecision(value: unknown): ConsentDecision {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isConsentDecision(normalized)) {
    throw new Error(`Unknown consent decision: ${String(value)}`);
  }
  return normalized;
}

export function isHandoffStatus(value: unknown): value is HandoffStatus {
  return (
    typeof value === "string" &&
    HANDOFF_STATUSES.includes(value as HandoffStatus)
  );
}

export function parseHandoffStatus(value: unknown): HandoffStatus {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isHandoffStatus(normalized)) {
    throw new Error(`Unknown handoff status: ${String(value)}`);
  }
  return normalized;
}

export function isAuditAction(value: unknown): value is AuditAction {
  return (
    typeof value === "string" && AUDIT_ACTIONS.includes(value as AuditAction)
  );
}

export function isAuditOutcome(value: unknown): value is AuditOutcome {
  return (
    typeof value === "string" && AUDIT_OUTCOMES.includes(value as AuditOutcome)
  );
}

export function isAdapterId(value: unknown): value is string {
  return typeof value === "string" && ID_PATTERN.test(value);
}

export function isCommandId(value: unknown): value is string {
  return typeof value === "string" && COMMAND_PATTERN.test(value);
}

export function isFieldName(value: unknown): value is string {
  return typeof value === "string" && FIELD_PATTERN.test(value);
}

export function isConsentId(value: unknown): value is string {
  return typeof value === "string" && CONSENT_PATTERN.test(value);
}

export function isHandoffId(value: unknown): value is string {
  return typeof value === "string" && HANDOFF_PATTERN.test(value);
}

export function sequenceId(prefix: string, number: number): string {
  if (!/^[a-z][a-z0-9_]*$/.test(prefix)) {
    throw new Error(`Invalid sequence prefix: ${prefix}`);
  }
  if (!Number.isInteger(number) || number < 1) {
    throw new Error("Sequence number must be a positive integer");
  }
  return `${prefix}-${String(number).padStart(6, "0")}`;
}

export function parseSemanticVersion(value: unknown): SemanticVersion {
  const text = typeof value === "string" ? value.trim() : "";
  const match = VERSION_PATTERN.exec(text);
  if (match === null) {
    throw new Error(`Invalid semantic version: ${String(value)}`);
  }
  return {
    major: Number(match[1]),
    minor: Number(match[2]),
    patch: Number(match[3]),
  };
}

export function formatVersion(value: SemanticVersion): string {
  return `${value.major}.${value.minor}.${value.patch}`;
}

export function compareVersions(
  left: SemanticVersion | string,
  right: SemanticVersion | string,
): number {
  const a = typeof left === "string" ? parseSemanticVersion(left) : left;
  const b = typeof right === "string" ? parseSemanticVersion(right) : right;
  if (a.major !== b.major) return a.major - b.major;
  if (a.minor !== b.minor) return a.minor - b.minor;
  return a.patch - b.patch;
}

export function versionAtLeast(
  value: SemanticVersion | string,
  minimum: SemanticVersion | string,
): boolean {
  return compareVersions(value, minimum) >= 0;
}

export function makeVersionRange(
  overrides: Partial<VersionRange> = {},
): VersionRange {
  const minimum = overrides.minimum ?? PROTOCOL_VERSION;
  const maximum = overrides.maximum === undefined ? "2.0.0" : overrides.maximum;
  parseSemanticVersion(minimum);
  if (maximum !== null) parseSemanticVersion(maximum);
  if (maximum !== null && compareVersions(minimum, maximum) > 0) {
    throw new Error("Version range maximum precedes its minimum");
  }
  return {
    minimum,
    maximum,
    minimumInclusive: overrides.minimumInclusive ?? true,
    maximumInclusive: overrides.maximumInclusive ?? false,
  };
}

export function normalizeVersionRange(raw: unknown): VersionRange {
  if (typeof raw === "string") {
    const text = raw.trim();
    if (!text.includes("..")) {
      const exact = formatVersion(parseSemanticVersion(text));
      return makeVersionRange({
        minimum: exact,
        maximum: exact,
        maximumInclusive: true,
      });
    }
    const [lower, upper] = text.split("..");
    return makeVersionRange({
      minimum: lower,
      maximum: upper === "" ? null : upper,
      maximumInclusive: upper !== "",
    });
  }
  if (typeof raw === "object" && raw !== null) {
    const record = raw as Record<string, unknown>;
    if (typeof record.minimum !== "string") {
      throw new Error("Version range requires a minimum");
    }
    const maximum =
      typeof record.maximum === "string" && record.maximum.length > 0
        ? record.maximum
        : null;
    return makeVersionRange({
      minimum: record.minimum,
      maximum,
      minimumInclusive: record.minimum_inclusive !== false,
      maximumInclusive: record.maximum_inclusive !== false,
    });
  }
  throw new Error(`Invalid version range: ${String(raw)}`);
}

export function versionRangeContains(
  range: VersionRange,
  version: SemanticVersion | string,
): boolean {
  const order = compareVersions(version, range.minimum);
  if (order < 0 || (order === 0 && !range.minimumInclusive)) return false;
  if (range.maximum === null) return true;
  const upper = compareVersions(version, range.maximum);
  if (upper > 0 || (upper === 0 && !range.maximumInclusive)) return false;
  return true;
}

export function describeVersionRange(range: VersionRange): string {
  if (
    range.maximum !== null &&
    range.minimum === range.maximum &&
    range.minimumInclusive &&
    range.maximumInclusive
  ) {
    return range.minimum;
  }
  const lower = `${range.minimumInclusive ? ">=" : ">"}${range.minimum}`;
  if (range.maximum === null) return lower;
  return `${lower} ${range.maximumInclusive ? "<=" : "<"}${range.maximum}`;
}

export function fieldIsSecret(field: ConfigField): boolean {
  return field.secret || field.fieldType === FieldType.SECRET;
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
  return issues.filter((issue) => issue.path === path);
}

export function sortIssues(
  issues: readonly ValidationIssue[],
): ValidationIssue[] {
  return [...issues].sort(
    (left, right) =>
      left.path.localeCompare(right.path) ||
      left.code.localeCompare(right.code),
  );
}

export function issueCodes(issues: readonly ValidationIssue[]): string[] {
  return [...new Set(issues.map((issue) => issue.code))].sort();
}

export function jsonNormalize(value: unknown): unknown {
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
    const source = value as Record<string, unknown>;
    const result: Record<string, unknown> = {};
    for (const key of Object.keys(source).sort()) {
      result[key] = jsonNormalize(source[key]);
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

export function makeEnvelope<T>(
  data: T,
  meta: Partial<ApiMeta> = {},
): ApiEnvelope<T> {
  return {
    data,
    meta: makeApiMeta({
      ...meta,
      etag: meta.etag ?? `W/"${stableChecksum(data)}"`,
    }),
  };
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

export function isApiEnvelope(value: unknown): value is ApiEnvelope<unknown> {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as Record<string, unknown>;
  return "data" in candidate && typeof candidate.meta === "object";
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

export function redactValue(
  value: unknown,
  replacement = "[REDACTED]",
): unknown {
  if (Array.isArray(value))
    return value.map((entry) => redactValue(entry, replacement));
  if (typeof value === "object" && value !== null) {
    const result: Record<string, unknown> = {};
    for (const [key, entry] of Object.entries(
      value as Record<string, unknown>,
    )) {
      result[key] = looksSecret(key)
        ? replacement
        : redactValue(entry, replacement);
    }
    return result;
  }
  return value;
}

function looksSecret(name: string): boolean {
  const lowered = name.toLowerCase();
  return [
    "secret",
    "token",
    "password",
    "passwd",
    "api_key",
    "apikey",
    "credential",
  ].some((token) => lowered.includes(token));
}

export function truncateText(value: string, length: number): string {
  if (length < 1) return "";
  return value.length <= length ? value : `${value.slice(0, length - 1)}…`;
}

export function titleCase(value: string): string {
  return value
    .split(/[\s_-]+/)
    .filter((part) => part.length > 0)
    .map((part) => part[0].toUpperCase() + part.slice(1).toLowerCase())
    .join(" ");
}

export function uniqueStrings(values: readonly string[]): string[] {
  return [...new Set(values)];
}

export function asArray<T>(value: T | readonly T[] | null | undefined): T[] {
  if (value === null || value === undefined) return [];
  return Array.isArray(value) ? [...value] : [value as T];
}

export function capabilityBadge(capability: AdapterCapability): string {
  return capability.toUpperCase();
}

export function statusTone(
  status: HandoffStatus,
): "success" | "danger" | "warning" | "info" {
  if (status === HandoffStatus.OK) return "success";
  if (status === HandoffStatus.DENIED) return "danger";
  if (
    status === HandoffStatus.INVALID_INPUT ||
    status === HandoffStatus.INVALID_OUTPUT
  ) {
    return "warning";
  }
  return "info";
}
