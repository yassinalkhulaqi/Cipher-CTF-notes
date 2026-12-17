export const ThemeName = {
  LIGHT: "light",
  DARK: "dark",
  SLATE: "slate",
  CONTRAST: "contrast",
} as const;
export type ThemeName = (typeof ThemeName)[keyof typeof ThemeName];

export const Density = {
  COMPACT: "compact",
  COMFORTABLE: "comfortable",
  SPACIOUS: "spacious",
} as const;
export type Density = (typeof Density)[keyof typeof Density];

export const MotionPolicy = {
  REDUCED: "reduced",
  NORMAL: "normal",
  FULL: "full",
} as const;
export type MotionPolicy = (typeof MotionPolicy)[keyof typeof MotionPolicy];

export const Locale = {
  EN: "en",
  FR: "fr",
  DE: "de",
  ES: "es",
  AR: "ar",
} as const;
export type Locale = (typeof Locale)[keyof typeof Locale];

export const Direction = {
  LTR: "ltr",
  RTL: "rtl",
} as const;
export type Direction = (typeof Direction)[keyof typeof Direction];

export const EventKind = {
  DOMAIN: "domain",
  COMMAND: "command",
  PREFERENCE: "preference",
  STORAGE: "storage",
  SECURITY: "security",
  SYSTEM: "system",
  AUDIT: "audit",
} as const;
export type EventKind = (typeof EventKind)[keyof typeof EventKind];

export const Severity = {
  INFO: "info",
  SUCCESS: "success",
  WARNING: "warning",
  ERROR: "error",
} as const;
export type Severity = (typeof Severity)[keyof typeof Severity];

export const EntityKind = {
  NOTE: "note",
  FINDING: "finding",
  EVIDENCE: "evidence",
  ENGAGEMENT: "engagement",
  REPORT: "report",
  PLAYBOOK: "playbook",
  USER: "user",
  TAG: "tag",
  ARTIFACT: "artifact",
} as const;
export type EntityKind = (typeof EntityKind)[keyof typeof EntityKind];

export const Capability = {
  READ: "read",
  WRITE: "write",
  EXPORT: "export",
  VAULT: "vault",
  AUTOMATION: "automation",
  GRAPH: "graph",
  ADMIN: "admin",
} as const;
export type Capability = (typeof Capability)[keyof typeof Capability];

export const CommandStatus = {
  OK: "ok",
  DENIED: "denied",
  MISSING: "missing",
  AMBIGUOUS: "ambiguous",
  FAILED: "failed",
} as const;
export type CommandStatus = (typeof CommandStatus)[keyof typeof CommandStatus];

export const THEMES: readonly ThemeName[] = Object.values(ThemeName);
export const DENSITIES: readonly Density[] = Object.values(Density);
export const MOTIONS: readonly MotionPolicy[] = Object.values(MotionPolicy);
export const LOCALES: readonly Locale[] = Object.values(Locale);
export const DIRECTIONS: readonly Direction[] = Object.values(Direction);
export const EVENT_KINDS: readonly EventKind[] = Object.values(EventKind);
export const SEVERITIES: readonly Severity[] = Object.values(Severity);
export const ENTITY_KINDS: readonly EntityKind[] = Object.values(EntityKind);
export const CAPABILITIES: readonly Capability[] = Object.values(Capability);
export const COMMAND_STATUSES: readonly CommandStatus[] =
  Object.values(CommandStatus);

export const API_VERSION = "6.0";
export const MAX_ID_LENGTH = 128;
export const MAX_TITLE_LENGTH = 256;
export const MAX_TOPIC_LENGTH = 160;
export const MAX_TOPIC_SEGMENTS = 8;
export const MAX_FIELD_KEYS = 64;
export const MAX_KEYWORDS = 12;
export const MAX_HISTORY = 50;
export const DEFAULT_LIMIT = 50;
export const MAX_LIMIT = 1000;

const SEVERITY_RANK: Record<Severity, number> = {
  [Severity.INFO]: 0,
  [Severity.SUCCESS]: 1,
  [Severity.WARNING]: 2,
  [Severity.ERROR]: 3,
};

const ID_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;
const TOPIC_SEGMENT_PATTERN = /^[a-z0-9][a-z0-9_-]*$/;
const RELATION_PATTERN = /^[a-z0-9]+(?:_[a-z0-9]+)*$/;

export interface EntityId {
  value: string;
  kind: EntityKind;
}

export interface EntityRef {
  id: EntityId;
  title: string;
  kind: EntityKind;
}

export interface EntityLink {
  source: EntityId;
  target: EntityId;
  relation: string;
  weight: number;
}

export interface EventRecord {
  sequence: number;
  kind: EventKind;
  topic: string;
  severity: Severity;
  entity: EntityId | null;
  fields: Record<string, unknown>;
  revision: number;
}

export interface EventCursor {
  sequence: number;
  limit: number;
  severity: Severity | null;
}

export interface EventDigest {
  count: number;
  byKind: Record<string, number>;
  bySeverity: Record<string, number>;
  firstSequence: number;
  lastSequence: number;
  checksum: string;
}

export interface EventSnapshot {
  version: string;
  sequence: number;
  records: readonly EventRecord[];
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

export interface Preference {
  theme: ThemeName;
  density: Density;
  motion: MotionPolicy;
  locale: Locale;
  direction: Direction;
  scale: number;
  reducedMotion: boolean;
  highContrast: boolean;
}

export interface ValidationIssue {
  code: string;
  message: string;
  path: string;
}

export interface CommandSpec {
  id: string;
  title: string;
  category: string;
  summary: string;
  binding: string;
  keywords: string[];
  requires: Capability[];
  icon: string;
  priority: number;
  hidden: boolean;
  danger: boolean;
}

export interface CommandResult {
  commandId: string;
  status: CommandStatus;
  reason: string;
  data: unknown;
}

export interface KeyBinding {
  modifiers: ("ctrl" | "meta" | "alt" | "shift")[];
  key: string;
}

export interface TokenDefinition {
  name: string;
  value: string;
  group: TokenGroup;
}

export type TokenGroup =
  | "color"
  | "space"
  | "type"
  | "radius"
  | "border"
  | "elevation"
  | "motion"
  | "layout"
  | "z-index";

export type TokenMap = Record<string, string>;

export interface ContrastPair {
  label: string;
  foreground: string;
  background: string;
  ratio: number;
  level: "AAA" | "AA" | "AA Large" | "Fail";
  pass: boolean;
}

export type JsonValue =
  | string
  | number
  | boolean
  | null
  | JsonValue[]
  | { [key: string]: JsonValue };

export const DEFAULT_PREFERENCE: Preference = {
  theme: ThemeName.DARK,
  density: Density.COMFORTABLE,
  motion: MotionPolicy.NORMAL,
  locale: Locale.EN,
  direction: Direction.LTR,
  scale: 1,
  reducedMotion: false,
  highContrast: false,
};

export function isThemeName(value: unknown): value is ThemeName {
  return typeof value === "string" && THEMES.includes(value as ThemeName);
}

export function parseThemeName(value: unknown): ThemeName {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isThemeName(normalized)) {
    throw new Error(`Unknown theme: ${String(value)}`);
  }
  return normalized;
}

export function isDensity(value: unknown): value is Density {
  return typeof value === "string" && DENSITIES.includes(value as Density);
}

export function parseDensity(value: unknown): Density {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isDensity(normalized)) {
    throw new Error(`Unknown density: ${String(value)}`);
  }
  return normalized;
}

export function isMotionPolicy(value: unknown): value is MotionPolicy {
  return typeof value === "string" && MOTIONS.includes(value as MotionPolicy);
}

export function parseMotionPolicy(value: unknown): MotionPolicy {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isMotionPolicy(normalized)) {
    throw new Error(`Unknown motion policy: ${String(value)}`);
  }
  return normalized;
}

export function isLocale(value: unknown): value is Locale {
  return typeof value === "string" && LOCALES.includes(value as Locale);
}

export function parseLocale(value: unknown): Locale {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isLocale(normalized)) {
    throw new Error(`Unknown locale: ${String(value)}`);
  }
  return normalized;
}

export function isDirection(value: unknown): value is Direction {
  return typeof value === "string" && DIRECTIONS.includes(value as Direction);
}

export function parseDirection(value: unknown): Direction {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isDirection(normalized)) {
    throw new Error(`Unknown direction: ${String(value)}`);
  }
  return normalized;
}

export function directionForLocale(locale: Locale): Direction {
  return locale === Locale.AR ? Direction.RTL : Direction.LTR;
}

export function isRtlLocale(locale: Locale): boolean {
  return directionForLocale(locale) === Direction.RTL;
}

export function localeLabel(locale: Locale): string {
  const labels: Record<Locale, string> = {
    [Locale.EN]: "English",
    [Locale.FR]: "Français",
    [Locale.DE]: "Deutsch",
    [Locale.ES]: "Español",
    [Locale.AR]: "العربية",
  };
  return labels[locale];
}

export function isEventKind(value: unknown): value is EventKind {
  return typeof value === "string" && EVENT_KINDS.includes(value as EventKind);
}

export function parseEventKind(value: unknown): EventKind {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isEventKind(normalized)) {
    throw new Error(`Unknown event kind: ${String(value)}`);
  }
  return normalized;
}

export function isSeverity(value: unknown): value is Severity {
  return typeof value === "string" && SEVERITIES.includes(value as Severity);
}

export function parseSeverity(value: unknown): Severity {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isSeverity(normalized)) {
    throw new Error(`Unknown severity: ${String(value)}`);
  }
  return normalized;
}

export function severityRank(severity: Severity): number {
  return SEVERITY_RANK[severity];
}

export function severityDominates(
  candidate: Severity,
  minimum: Severity,
): boolean {
  return severityRank(candidate) >= severityRank(minimum);
}

export function highestSeverity(severities: readonly Severity[]): Severity {
  return severities.reduce<Severity>(
    (best, current) =>
      severityRank(current) > severityRank(best) ? current : best,
    Severity.INFO,
  );
}

export function isEntityKind(value: unknown): value is EntityKind {
  return (
    typeof value === "string" && ENTITY_KINDS.includes(value as EntityKind)
  );
}

export function parseEntityKind(value: unknown): EntityKind {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isEntityKind(normalized)) {
    throw new Error(`Unknown entity kind: ${String(value)}`);
  }
  return normalized;
}

export function isCapability(value: unknown): value is Capability {
  return (
    typeof value === "string" && CAPABILITIES.includes(value as Capability)
  );
}

export function parseCapability(value: unknown): Capability {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isCapability(normalized)) {
    throw new Error(`Unknown capability: ${String(value)}`);
  }
  return normalized;
}

export function parseCapabilities(values: readonly unknown[]): Capability[] {
  const unique = new Set<Capability>();
  for (const value of values) {
    unique.add(parseCapability(value));
  }
  return [...unique].sort((left, right) => left.localeCompare(right));
}

export function isCommandStatus(value: unknown): value is CommandStatus {
  return (
    typeof value === "string" &&
    COMMAND_STATUSES.includes(value as CommandStatus)
  );
}

export function commandSucceeded(status: CommandStatus): boolean {
  return status === CommandStatus.OK;
}

export function makeEntityId(
  value: string,
  kind: EntityKind | string = EntityKind.NOTE,
): EntityId {
  const resolved = parseEntityKind(kind);
  const trimmed = value.trim();
  if (
    trimmed.length === 0 ||
    trimmed.length > MAX_ID_LENGTH ||
    !ID_PATTERN.test(trimmed)
  ) {
    throw new Error(`Invalid entity id value: ${value}`);
  }
  return { value: trimmed, kind: resolved };
}

export function parseEntityId(raw: string): EntityId {
  const trimmed = raw.trim();
  const separator = trimmed.indexOf(":");
  if (separator < 1) {
    throw new Error(`Invalid entity id: ${raw}`);
  }
  const kind = parseEntityKind(trimmed.slice(0, separator));
  const value = trimmed.slice(separator + 1);
  return makeEntityId(value, kind);
}

export function formatEntityId(id: EntityId): string {
  return `${id.kind}:${id.value}`;
}

export function entityIdEquals(
  left: EntityId,
  right: EntityId | string | null,
): boolean {
  if (right === null) return false;
  const resolved = typeof right === "string" ? parseEntityId(right) : right;
  return left.kind === resolved.kind && left.value === resolved.value;
}

export function withEntityKind(id: EntityId, kind: EntityKind): EntityId {
  return { value: id.value, kind };
}

export function makeEntityRef(
  kind: EntityKind,
  value: string,
  title: string,
): EntityRef {
  const trimmed = title.trim();
  if (trimmed.length === 0 || trimmed.length > MAX_TITLE_LENGTH) {
    throw new Error(`Invalid entity ref title: ${title}`);
  }
  const id = makeEntityId(value, kind);
  return { id, title: trimmed, kind: id.kind };
}

export function renameEntityRef(ref: EntityRef, title: string): EntityRef {
  return { ...ref, title: makeEntityRef(ref.kind, ref.id.value, title).title };
}

export function entityRefKey(ref: EntityRef): string {
  return formatEntityId(ref.id);
}

export function makeEntityLink(
  source: EntityId,
  target: EntityId,
  relation = "relates",
  weight = 1,
): EntityLink {
  const normalized = relation
    .trim()
    .toLowerCase()
    .replace(/[\s-]+/g, "_")
    .replace(/_+/g, "_")
    .replace(/^_+|_+$/g, "");
  if (
    normalized.length === 0 ||
    normalized.length > 48 ||
    !RELATION_PATTERN.test(normalized)
  ) {
    throw new Error(`Invalid link relation: ${relation}`);
  }
  if (!Number.isFinite(weight) || weight < 0 || weight > 1) {
    throw new Error(`Invalid link weight: ${weight}`);
  }
  return { source, target, relation: normalized, weight };
}

export function linkKey(link: EntityLink): string {
  return [
    formatEntityId(link.source),
    formatEntityId(link.target),
    link.relation,
  ].join("|");
}

export function isSelfLink(link: EntityLink): boolean {
  return entityIdEquals(link.source, link.target);
}

export function reverseLink(link: EntityLink): EntityLink {
  return {
    source: link.target,
    target: link.source,
    relation: link.relation,
    weight: link.weight,
  };
}

export function withLinkWeight(link: EntityLink, weight: number): EntityLink {
  return {
    ...link,
    weight: makeEntityLink(link.source, link.target, link.relation, weight)
      .weight,
  };
}

export function canonicalTopic(raw: string): string {
  const normalized = raw
    .trim()
    .toLowerCase()
    .replace(/[\s/]+/g, ".")
    .replace(/\.{2,}/g, ".")
    .replace(/^\.+|\.+$/g, "");
  if (normalized === "*") return normalized;
  const wildcard = normalized.endsWith(".*");
  const body = wildcard ? normalized.slice(0, -2) : normalized;
  const segments = body.split(".");
  if (
    segments.length === 0 ||
    segments.length > MAX_TOPIC_SEGMENTS ||
    normalized.length > MAX_TOPIC_LENGTH ||
    segments.some((segment) => !TOPIC_SEGMENT_PATTERN.test(segment))
  ) {
    throw new Error(`Invalid event topic: ${raw}`);
  }
  return normalized;
}

export function topicMatches(pattern: string, topic: string): boolean {
  const normalized = canonicalTopic(pattern);
  if (normalized === "*") return true;
  if (normalized === topic) return true;
  if (normalized.endsWith(".*")) {
    const prefix = normalized.slice(0, -2);
    return topic === prefix || topic.startsWith(`${prefix}.`);
  }
  return false;
}

export function canonicalJson(value: unknown): string {
  return JSON.stringify(jsonNormalize(value));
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

export function withEtag(meta: ApiMeta, etag: string): ApiMeta {
  return { ...meta, etag };
}

export function makeEnvelope<T>(
  data: T,
  meta: Partial<ApiMeta> = {},
): ApiEnvelope<T> {
  return { data, meta: makeApiMeta({ ...meta, total: meta.total ?? 1 }) };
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

export function issuesAt(
  issues: readonly ValidationIssue[],
  path: string,
): ValidationIssue[] {
  return issues.filter((issue) => issue.path === path);
}

export function firstIssue(
  issues: readonly ValidationIssue[],
): ValidationIssue | null {
  return issues.length === 0 ? null : issues[0];
}

export function clampScale(scale: number): number {
  if (!Number.isFinite(scale)) return 1;
  return Math.min(1.5, Math.max(0.75, scale));
}

export function clampLimit(limit: number): number {
  if (!Number.isFinite(limit)) return DEFAULT_LIMIT;
  return Math.min(MAX_LIMIT, Math.max(1, Math.round(limit)));
}

export function clampSequence(sequence: number): number {
  if (!Number.isFinite(sequence)) return 0;
  return Math.max(0, Math.floor(sequence));
}

export function makePreference(
  overrides: Partial<Preference> = {},
): Preference {
  const candidate: Preference = { ...DEFAULT_PREFERENCE, ...overrides };
  parseThemeName(candidate.theme);
  parseDensity(candidate.density);
  parseMotionPolicy(candidate.motion);
  parseLocale(candidate.locale);
  if (!isDirection(candidate.direction)) {
    throw new Error(`Unknown direction: ${String(candidate.direction)}`);
  }
  if (
    typeof candidate.reducedMotion !== "boolean" ||
    typeof candidate.highContrast !== "boolean"
  ) {
    throw new Error("Preference flags must be booleans");
  }
  return {
    ...candidate,
    scale: clampScale(candidate.scale),
    direction: overrides.direction ?? directionForLocale(candidate.locale),
  };
}

export function preferenceFromWire(raw: Record<string, unknown>): Preference {
  return makePreference({
    theme: isThemeName(raw.theme) ? raw.theme : DEFAULT_PREFERENCE.theme,
    density: isDensity(raw.density) ? raw.density : DEFAULT_PREFERENCE.density,
    motion: isMotionPolicy(raw.motion) ? raw.motion : DEFAULT_PREFERENCE.motion,
    locale: isLocale(raw.locale) ? raw.locale : DEFAULT_PREFERENCE.locale,
    direction: isDirection(raw.direction)
      ? raw.direction
      : DEFAULT_PREFERENCE.direction,
    scale: typeof raw.scale === "number" ? raw.scale : DEFAULT_PREFERENCE.scale,
    reducedMotion:
      typeof raw.reduced_motion === "boolean"
        ? raw.reduced_motion
        : DEFAULT_PREFERENCE.reducedMotion,
    highContrast:
      typeof raw.high_contrast === "boolean"
        ? raw.high_contrast
        : DEFAULT_PREFERENCE.highContrast,
  });
}

export function preferenceToWire(
  preference: Preference,
): Record<string, unknown> {
  return {
    theme: preference.theme,
    density: preference.density,
    motion: preference.motion,
    locale: preference.locale,
    direction: preference.direction,
    scale: preference.scale,
    reduced_motion: preference.reducedMotion,
    high_contrast: preference.highContrast,
  };
}

export function preferenceDifferences(
  before: Preference,
  after: Preference,
): string[] {
  const fields: (keyof Preference)[] = [
    "theme",
    "density",
    "motion",
    "locale",
    "direction",
    "scale",
    "reducedMotion",
    "highContrast",
  ];
  return fields.filter((field) => before[field] !== after[field]);
}

export function validatePreference(
  raw: Record<string, unknown>,
): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  if (raw.theme !== undefined && !isThemeName(raw.theme)) {
    issues.push(validationIssue("invalid_theme", "Unsupported theme", "theme"));
  }
  if (raw.density !== undefined && !isDensity(raw.density)) {
    issues.push(
      validationIssue("invalid_density", "Unsupported density", "density"),
    );
  }
  if (raw.motion !== undefined && !isMotionPolicy(raw.motion)) {
    issues.push(
      validationIssue("invalid_motion", "Unsupported motion policy", "motion"),
    );
  }
  if (raw.locale !== undefined && !isLocale(raw.locale)) {
    issues.push(
      validationIssue("invalid_locale", "Unsupported locale", "locale"),
    );
  }
  if (raw.direction !== undefined && !isDirection(raw.direction)) {
    issues.push(
      validationIssue(
        "invalid_direction",
        "Unsupported direction",
        "direction",
      ),
    );
  }
  if (
    raw.scale !== undefined &&
    (typeof raw.scale !== "number" || !Number.isFinite(raw.scale))
  ) {
    issues.push(
      validationIssue("invalid_scale", "Scale must be numeric", "scale"),
    );
  }
  return issues;
}

export function validateEntityIdValue(
  raw: unknown,
  path = "id",
): ValidationIssue[] {
  if (typeof raw !== "string") {
    return [
      validationIssue("invalid_type", "Identifier must be a string", path),
    ];
  }
  try {
    parseEntityId(raw);
    return [];
  } catch {
    return [
      validationIssue("invalid_id", "Identifier must be kind:value", path),
    ];
  }
}

export function validateEventTopic(
  raw: unknown,
  path = "topic",
): ValidationIssue[] {
  if (typeof raw !== "string") {
    return [validationIssue("invalid_type", "Topic must be a string", path)];
  }
  try {
    canonicalTopic(raw);
    return [];
  } catch {
    return [validationIssue("invalid_topic", "Topic is not canonical", path)];
  }
}

export function validateCommandSpec(spec: CommandSpec): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  if (spec.id.trim().length === 0) {
    issues.push(
      validationIssue("blank_id", "Command id cannot be blank", "id"),
    );
  }
  if (spec.title.trim().length === 0) {
    issues.push(
      validationIssue("blank_title", "Command title cannot be blank", "title"),
    );
  }
  if (spec.keywords.length > MAX_KEYWORDS) {
    issues.push(
      validationIssue(
        "too_many_keywords",
        `Commands support at most ${MAX_KEYWORDS} keywords`,
        "keywords",
      ),
    );
  }
  if (new Set(spec.keywords).size !== spec.keywords.length) {
    issues.push(
      validationIssue(
        "duplicate_keywords",
        "Command keywords must be unique",
        "keywords",
      ),
    );
  }
  for (const capability of spec.requires) {
    if (!isCapability(capability)) {
      issues.push(
        validationIssue(
          "invalid_capability",
          `Unsupported capability: ${String(capability)}`,
          "requires",
        ),
      );
    }
  }
  return issues;
}

export function commandSearchText(spec: CommandSpec): string {
  return [spec.id, spec.title, spec.category, spec.summary, ...spec.keywords]
    .join(" ")
    .toLowerCase();
}

export function commandAllows(
  spec: CommandSpec,
  granted: readonly Capability[],
): boolean {
  const available = new Set(granted);
  return spec.requires.every((capability) => available.has(capability));
}

export function renderCommandResult(result: CommandResult): string {
  return `${result.commandId}: ${result.status}${result.reason ? ` (${result.reason})` : ""}`;
}

export function asArray<T>(value: T | readonly T[] | null | undefined): T[] {
  if (value === null || value === undefined) return [];
  return Array.isArray(value) ? [...value] : [value as T];
}

export function uniqueStrings(values: readonly string[]): string[] {
  return [...new Set(values)];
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

export function padRequestId(value: number, prefix = "v6"): string {
  return `${prefix}-${String(value).padStart(6, "0")}`;
}
