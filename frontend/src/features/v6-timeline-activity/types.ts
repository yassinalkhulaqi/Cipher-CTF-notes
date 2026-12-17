/**
 * Shared vocabulary and pure helpers for the v6 timeline & activity feature.
 *
 * The module mirrors the Python activity package: events are immutable records
 * ordered by integer sequences, cursors are sequence-based and calendar math
 * works on ISO date strings only. Nothing here reads the wall clock or a random
 * source, so every derived value (page, group, heatmap cell, digest checksum)
 * is reproducible.
 */

export const ActivityKind = {
  CREATED: "created",
  UPDATED: "updated",
  DELETED: "deleted",
  VIEWED: "viewed",
  EXECUTED: "executed",
  FLAGGED: "flagged",
  RESOLVED: "resolved",
  AUTH: "auth",
  EXPORT: "export",
  SYSTEM: "system",
} as const;
export type ActivityKind = (typeof ActivityKind)[keyof typeof ActivityKind];

export const Severity = {
  INFO: "info",
  SUCCESS: "success",
  WARNING: "warning",
  ERROR: "error",
} as const;
export type Severity = (typeof Severity)[keyof typeof Severity];

export const GroupField = {
  ACTOR: "actor",
  KIND: "kind",
  SUBJECT: "subject",
  SEVERITY: "severity",
} as const;
export type GroupField = (typeof GroupField)[keyof typeof GroupField];

export const ACTIVITY_KINDS: readonly ActivityKind[] =
  Object.values(ActivityKind);
export const SEVERITIES: readonly Severity[] = Object.values(Severity);
export const GROUP_FIELDS: readonly GroupField[] = Object.values(GroupField);

export const ACTIVITY_VERSION = "6.0";
export const DEFAULT_PAGE_LIMIT = 50;
export const MAX_PAGE_LIMIT = 500;
export const MAX_SEARCH_LENGTH = 120;
export const MAX_ACTOR_LENGTH = 64;
export const MAX_SUBJECT_LENGTH = 160;
export const MAX_SUMMARY_LENGTH = 160;
export const MAX_HIGHLIGHTS = 6;
export const HEAT_LEVELS = 4;
export const DEFAULT_TOP_ACTORS = 5;
export const MAX_HISTORY = 50;
export const WEEKDAY_LABELS: readonly string[] = [
  "Mon",
  "Tue",
  "Wed",
  "Thu",
  "Fri",
  "Sat",
  "Sun",
];

const SEVERITY_RANK: Record<Severity, number> = {
  [Severity.INFO]: 0,
  [Severity.SUCCESS]: 1,
  [Severity.WARNING]: 2,
  [Severity.ERROR]: 3,
};

const ACTOR_PATTERN = /^[a-z0-9][a-z0-9 ._@-]*$/;
const SUBJECT_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._:/-]*$/;
const DATE_PATTERN = /^\d{4}-\d{2}-\d{2}$/;
const CONTROL_PATTERN = /[\x00-\x1f\x7f]/;

export interface ValidationIssue {
  code: string;
  message: string;
  path: string;
}

export interface ActivityEvent {
  sequence: number;
  kind: ActivityKind;
  actor: string;
  subject: string;
  payload: Record<string, unknown>;
  severity: Severity;
  date: string;
  summary: string;
  checksum: string;
}

export interface ActivityCursor {
  after: number;
  before: number | null;
  limit: number;
}

export interface ActivityPage {
  items: readonly ActivityEvent[];
  cursor: ActivityCursor;
  total: number;
  hasMore: boolean;
  next: ActivityCursor | null;
  previous: ActivityCursor | null;
}

export interface SequenceGap {
  start: number;
  end: number;
  count: number;
}

export interface ActivityFilter {
  kinds: readonly ActivityKind[];
  actor: string;
  minSeverity: Severity | null;
  subjectPrefix: string;
  search: string;
}

export interface GroupCount {
  key: string;
  count: number;
  firstSequence: number;
  lastSequence: number;
  bySeverity: Record<string, number>;
}

export interface ActivityGrouping {
  field: GroupField;
  groups: readonly GroupCount[];
  total: number;
}

export interface HeatCell {
  date: string;
  count: number;
  level: number;
  firstSequence: number;
  lastSequence: number;
  bySeverity: Record<string, number>;
}

export interface ActivityHeatmap {
  cells: readonly HeatCell[];
  maxCount: number;
  total: number;
  undated: number;
  weekdayTotals: readonly number[];
  peakDate: string;
}

export interface DigestTopActor {
  actor: string;
  count: number;
}

export interface ActivityDigest {
  period: string;
  count: number;
  byKind: Record<string, number>;
  bySeverity: Record<string, number>;
  topActors: readonly DigestTopActor[];
  highlights: readonly string[];
  firstSequence: number;
  lastSequence: number;
  gapCount: number;
  checksum: string;
}

export interface MergeConflict {
  sequence: number;
  keptChecksum: string;
  droppedChecksum: string;
}

export interface MergeReport {
  events: readonly ActivityEvent[];
  duplicates: number;
  conflicts: readonly MergeConflict[];
}

export interface ReplayReport {
  events: readonly ActivityEvent[];
  gaps: readonly SequenceGap[];
  duplicates: number;
  skipped: number;
}

export interface ActivityStats {
  count: number;
  firstSequence: number;
  lastSequence: number;
  actors: number;
  subjects: number;
  kinds: Record<string, number>;
  severities: Record<string, number>;
  dated: number;
  undated: number;
}

export interface RetentionPolicy {
  keepLast: number;
  maxEvents: number | null;
  segmentSize: number;
  maxSummaries: number | null;
}

export interface SummaryRecord {
  firstSequence: number;
  lastSequence: number;
  count: number;
  byKind: Record<string, number>;
  byActor: Record<string, number>;
  bySeverity: Record<string, number>;
  checksum: string;
}

export interface CompactionResult {
  kept: readonly ActivityEvent[];
  summaries: readonly SummaryRecord[];
  removed: number;
  preserved: number;
  total: number;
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

export interface CalendarDate {
  year: number;
  month: number;
  day: number;
}

export const DEFAULT_RETENTION: RetentionPolicy = {
  keepLast: 100,
  maxEvents: null,
  segmentSize: 100,
  maxSummaries: null,
};

export const EMPTY_FILTER: ActivityFilter = {
  kinds: [],
  actor: "",
  minSeverity: null,
  subjectPrefix: "",
  search: "",
};

export const DEFAULT_CURSOR: ActivityCursor = {
  after: 0,
  before: null,
  limit: DEFAULT_PAGE_LIMIT,
};

export function isActivityKind(value: unknown): value is ActivityKind {
  return (
    typeof value === "string" && ACTIVITY_KINDS.includes(value as ActivityKind)
  );
}

export function parseActivityKind(value: unknown): ActivityKind {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isActivityKind(normalized)) {
    throw new Error(`Unknown activity kind: ${String(value)}`);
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

export function isGroupField(value: unknown): value is GroupField {
  return (
    typeof value === "string" && GROUP_FIELDS.includes(value as GroupField)
  );
}

export function parseGroupField(value: unknown): GroupField {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isGroupField(normalized)) {
    throw new Error(`Unknown group field: ${String(value)}`);
  }
  return normalized;
}

export function normalizeActor(raw: unknown): string {
  if (typeof raw !== "string") {
    throw new Error("Actor must be a string");
  }
  const normalized = raw.trim().replace(/\s+/g, " ").toLowerCase();
  if (normalized.length === 0 || normalized.length > MAX_ACTOR_LENGTH) {
    throw new Error(`Actor must be 1-${MAX_ACTOR_LENGTH} characters`);
  }
  if (!ACTOR_PATTERN.test(normalized)) {
    throw new Error(`Invalid actor: ${raw}`);
  }
  return normalized;
}

export function normalizeSubject(raw: unknown): string {
  if (typeof raw !== "string") {
    throw new Error("Subject must be a string");
  }
  const normalized = raw.trim();
  if (normalized.length === 0 || normalized.length > MAX_SUBJECT_LENGTH) {
    throw new Error(`Subject must be 1-${MAX_SUBJECT_LENGTH} characters`);
  }
  if (!SUBJECT_PATTERN.test(normalized)) {
    throw new Error(`Invalid subject: ${raw}`);
  }
  return normalized;
}

export function normalizeSubjectPrefix(raw: unknown): string {
  if (raw === null || raw === undefined || raw === "") return "";
  if (typeof raw !== "string") {
    throw new Error("Subject prefix must be a string");
  }
  const normalized = raw.trim();
  if (normalized.length === 0) return "";
  if (
    normalized.length > MAX_SUBJECT_LENGTH ||
    !SUBJECT_PATTERN.test(normalized)
  ) {
    throw new Error(`Invalid subject prefix: ${raw}`);
  }
  return normalized;
}

export function normalizeSearch(raw: unknown): string {
  if (raw === null || raw === undefined || raw === "") return "";
  if (typeof raw !== "string") {
    throw new Error("Search text must be a string");
  }
  const normalized = raw.trim().toLowerCase();
  if (normalized.length === 0) return "";
  if (normalized.length > MAX_SEARCH_LENGTH) {
    throw new Error(
      `Search text must be at most ${MAX_SEARCH_LENGTH} characters`,
    );
  }
  if (CONTROL_PATTERN.test(normalized)) {
    throw new Error("Search text contains control characters");
  }
  return normalized;
}

export function isPlainObject(
  value: unknown,
): value is Record<string, unknown> {
  return (
    typeof value === "object" &&
    value !== null &&
    !Array.isArray(value) &&
    Object.getPrototypeOf(value) === Object.prototype
  );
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
  if (isPlainObject(value)) {
    const result: Record<string, unknown> = {};
    for (const key of Object.keys(value).sort()) {
      result[key] = jsonNormalize(value[key]);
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

function renderScalar(value: unknown): string {
  if (typeof value === "string") {
    const text = value.length <= 40 ? value : `${value.slice(0, 39)}…`;
    return text.replace(/[\r\n]+/g, " ");
  }
  return canonicalJson(value);
}

export function summarizePayload(
  payload: Record<string, unknown>,
  limit = MAX_SUMMARY_LENGTH,
): string {
  if (limit < 1) return "";
  const text = Object.keys(payload)
    .sort()
    .map((key) => `${key}=${renderScalar(payload[key])}`)
    .join(", ");
  return text.length <= limit ? text : `${text.slice(0, limit - 1)}…`;
}

export function eventContent(
  event: Omit<ActivityEvent, "checksum" | "summary">,
): Record<string, unknown> {
  return {
    sequence: event.sequence,
    kind: event.kind,
    actor: event.actor,
    subject: event.subject,
    payload: jsonNormalize(event.payload),
    severity: event.severity,
    date: event.date,
  };
}

export function eventChecksum(
  event: Omit<ActivityEvent, "checksum" | "summary">,
): string {
  return stableChecksum(eventContent(event));
}

export interface EventInput {
  sequence: number;
  kind: ActivityKind | string;
  actor: string;
  subject: string;
  payload?: Record<string, unknown>;
  severity?: Severity | string;
  date?: string;
}

export function makeEvent(input: EventInput): ActivityEvent {
  if (!Number.isInteger(input.sequence) || input.sequence < 1) {
    throw new Error("Event sequence must be a positive integer");
  }
  const actor = normalizeActor(input.actor);
  const subject = normalizeSubject(input.subject);
  const payload = input.payload ?? {};
  if (!isPlainObject(payload)) {
    throw new Error("Event payload must be a plain object");
  }
  const date = input.date ?? "";
  if (date.length > 0) {
    parseDateText(date);
  }
  const base = {
    sequence: input.sequence,
    kind: parseActivityKind(input.kind),
    actor,
    subject,
    payload: { ...payload },
    severity: parseSeverity(input.severity ?? Severity.INFO),
    date,
  };
  return {
    ...base,
    summary: summarizePayload(base.payload),
    checksum: eventChecksum(base),
  };
}

export function eventFromWire(raw: Record<string, unknown>): ActivityEvent {
  return makeEvent({
    sequence: Number(raw.sequence),
    kind: raw.kind as string,
    actor: String(raw.actor ?? ""),
    subject: String(raw.subject ?? ""),
    payload: isPlainObject(raw.payload) ? raw.payload : {},
    severity: raw.severity as string | undefined,
    date: typeof raw.date === "string" ? raw.date : "",
  });
}

export function eventSummaryLine(event: ActivityEvent): string {
  const summary = event.summary.length > 0 ? event.summary : "no payload";
  return `#${event.sequence} ${event.date || "undated"} ${event.severity}/${event.kind} ${event.actor} -> ${event.subject}: ${summary}`;
}

export function clampLimit(limit: number): number {
  if (!Number.isFinite(limit)) return DEFAULT_PAGE_LIMIT;
  return Math.min(MAX_PAGE_LIMIT, Math.max(1, Math.round(limit)));
}

export function clampSequence(sequence: number): number {
  if (!Number.isFinite(sequence)) return 0;
  return Math.max(0, Math.floor(sequence));
}

export function makeCursor(
  overrides: Partial<ActivityCursor> = {},
): ActivityCursor {
  const after = clampSequence(overrides.after ?? 0);
  const limit = clampLimit(overrides.limit ?? DEFAULT_PAGE_LIMIT);
  const before = overrides.before ?? null;
  if (before !== null && (!Number.isInteger(before) || before <= after)) {
    throw new Error("Cursor before must be greater than after");
  }
  return { after, before, limit };
}

export function cursorMatches(
  cursor: ActivityCursor,
  event: ActivityEvent,
): boolean {
  if (event.sequence <= cursor.after) return false;
  return cursor.before === null || event.sequence < cursor.before;
}

export function advanceCursor(
  cursor: ActivityCursor,
  sequence: number,
): ActivityCursor {
  return makeCursor({
    after: Math.max(cursor.after, sequence),
    before: cursor.before,
    limit: cursor.limit,
  });
}

export function rewindCursor(sequence: number, limit: number): ActivityCursor {
  return makeCursor({ after: 0, before: Math.max(1, sequence), limit });
}

export function makeFilter(
  overrides: Partial<ActivityFilter> = {},
): ActivityFilter {
  const kinds = [
    ...new Set((overrides.kinds ?? []).map(parseActivityKind)),
  ].sort();
  return {
    kinds,
    actor:
      overrides.actor !== undefined && overrides.actor !== ""
        ? normalizeActor(overrides.actor)
        : "",
    minSeverity:
      overrides.minSeverity === undefined || overrides.minSeverity === null
        ? null
        : parseSeverity(overrides.minSeverity),
    subjectPrefix: normalizeSubjectPrefix(overrides.subjectPrefix ?? ""),
    search: normalizeSearch(overrides.search ?? ""),
  };
}

export function filterIsEmpty(filter: ActivityFilter): boolean {
  return (
    filter.kinds.length === 0 &&
    filter.actor === "" &&
    filter.minSeverity === null &&
    filter.subjectPrefix === "" &&
    filter.search === ""
  );
}

export function filterMatches(
  filter: ActivityFilter,
  event: ActivityEvent,
): boolean {
  if (filter.kinds.length > 0 && !filter.kinds.includes(event.kind)) {
    return false;
  }
  if (filter.actor !== "" && event.actor !== filter.actor) return false;
  if (
    filter.minSeverity !== null &&
    !severityDominates(event.severity, filter.minSeverity)
  ) {
    return false;
  }
  if (
    filter.subjectPrefix !== "" &&
    !event.subject.startsWith(filter.subjectPrefix)
  ) {
    return false;
  }
  if (
    filter.search !== "" &&
    !event.summary.toLowerCase().includes(filter.search)
  ) {
    return false;
  }
  return true;
}

export function filterToWire(filter: ActivityFilter): Record<string, unknown> {
  return {
    kinds: [...filter.kinds],
    actor: filter.actor,
    min_severity: filter.minSeverity,
    subject_prefix: filter.subjectPrefix,
    search: filter.search,
  };
}

export function filterFromWire(raw: Record<string, unknown>): ActivityFilter {
  const rawKinds = raw.kinds;
  const kinds = Array.isArray(rawKinds)
    ? rawKinds
    : typeof rawKinds === "string"
      ? [rawKinds]
      : [];
  return makeFilter({
    kinds: kinds.map((kind) => parseActivityKind(kind)),
    actor: typeof raw.actor === "string" ? raw.actor : "",
    minSeverity: isSeverity(raw.min_severity) ? raw.min_severity : null,
    subjectPrefix:
      typeof raw.subject_prefix === "string" ? raw.subject_prefix : "",
    search: typeof raw.search === "string" ? raw.search : "",
  });
}

export function filterDescribe(filter: ActivityFilter): string {
  const parts: string[] = [];
  if (filter.kinds.length > 0) parts.push(`kinds=${filter.kinds.join(",")}`);
  if (filter.actor) parts.push(`actor=${filter.actor}`);
  if (filter.minSeverity) parts.push(`severity>=${filter.minSeverity}`);
  if (filter.subjectPrefix) parts.push(`subject=${filter.subjectPrefix}*`);
  if (filter.search) parts.push(`search=${filter.search}`);
  return parts.length > 0 ? parts.join(" ") : "all events";
}

export function parseDateText(raw: unknown): CalendarDate {
  if (typeof raw !== "string" || !DATE_PATTERN.test(raw.trim())) {
    throw new Error(`Invalid ISO date: ${String(raw)}`);
  }
  const text = raw.trim();
  const year = Number(text.slice(0, 4));
  const month = Number(text.slice(5, 7));
  const day = Number(text.slice(8, 10));
  if (month < 1 || month > 12 || day < 1 || day > daysInMonth(year, month)) {
    throw new Error(`Invalid ISO date: ${raw}`);
  }
  return { year, month, day };
}

export function isLeapYear(year: number): boolean {
  return (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0;
}

export function daysInMonth(year: number, month: number): number {
  const lengths = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  if (month < 1 || month > 12) return 0;
  if (month === 2 && isLeapYear(year)) return 29;
  return lengths[month - 1];
}

export function formatDate(value: CalendarDate): string {
  const month = String(value.month).padStart(2, "0");
  const day = String(value.day).padStart(2, "0");
  return `${String(value.year).padStart(4, "0")}-${month}-${day}`;
}

export function compareDates(left: CalendarDate, right: CalendarDate): number {
  return dayNumber(left) - dayNumber(right);
}

/** Days since 1970-01-01 using Howard Hinnant's civil-from-days algorithm. */
export function dayNumber(value: CalendarDate): number {
  const adjustedMonth = value.month <= 2 ? value.month + 9 : value.month - 3;
  const adjustedYear = value.month <= 2 ? value.year - 1 : value.year;
  const era = Math.floor(adjustedYear / 400);
  const yearOfEra = adjustedYear - era * 400;
  const dayOfYear = Math.floor((153 * adjustedMonth + 2) / 5) + value.day - 1;
  const dayOfEra =
    yearOfEra * 365 +
    Math.floor(yearOfEra / 4) -
    Math.floor(yearOfEra / 100) +
    dayOfYear;
  return era * 146097 + dayOfEra - 719468;
}

export function dateFromDayNumber(dayIndex: number): CalendarDate {
  const shifted = dayIndex + 719468;
  const era = Math.floor(shifted / 146097);
  const dayOfEra = shifted - era * 146097;
  const yearOfEra = Math.floor(
    (dayOfEra -
      Math.floor(dayOfEra / 1460) +
      Math.floor(dayOfEra / 36524) -
      Math.floor(dayOfEra / 146096)) /
      365,
  );
  const year = yearOfEra + era * 400;
  const dayOfYear =
    dayOfEra -
    (365 * yearOfEra + Math.floor(yearOfEra / 4) - Math.floor(yearOfEra / 100));
  const monthPart = Math.floor((5 * dayOfYear + 2) / 153);
  const day = dayOfYear - Math.floor((153 * monthPart + 2) / 5) + 1;
  const month = monthPart < 10 ? monthPart + 3 : monthPart - 9;
  return { year: month <= 2 ? year + 1 : year, month, day };
}

export function weekdayIndex(value: CalendarDate): number {
  return ((dayNumber(value) % 7) + 7 + 3) % 7;
}

export function addDays(value: CalendarDate, days: number): CalendarDate {
  return dateFromDayNumber(dayNumber(value) + days);
}

export function daysBetween(start: CalendarDate, end: CalendarDate): number {
  return dayNumber(end) - dayNumber(start);
}

export function datesBetween(since: string, until: string): string[] {
  const start = parseDateText(since);
  const end = parseDateText(until);
  if (compareDates(end, start) < 0) {
    throw new Error("until must not precede since");
  }
  const days: string[] = [];
  for (let cursor = dayNumber(start); cursor <= dayNumber(end); cursor += 1) {
    days.push(formatDate(dateFromDayNumber(cursor)));
  }
  return days;
}

export function heatLevel(count: number, maxCount: number): number {
  if (count <= 0 || maxCount <= 0) return 0;
  if (count >= maxCount) return HEAT_LEVELS;
  const scaled = Math.ceil((count * HEAT_LEVELS) / maxCount);
  return Math.max(1, Math.min(HEAT_LEVELS, scaled));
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

export function makeApiMeta(overrides: Partial<ApiMeta> = {}): ApiMeta {
  const page = overrides.page ?? 1;
  const perPage = overrides.perPage ?? DEFAULT_PAGE_LIMIT;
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
    version: overrides.version ?? ACTIVITY_VERSION,
  };
}

export function makeEnvelope<T>(
  data: T,
  meta: Partial<ApiMeta> = {},
): ApiEnvelope<T> {
  return { data, meta: makeApiMeta(meta) };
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
  if (typeof candidate.error !== "object" || candidate.error === null)
    return false;
  const error = candidate.error as Record<string, unknown>;
  return typeof error.code === "string" && typeof error.message === "string";
}

export function makeRetention(
  overrides: Partial<RetentionPolicy> = {},
): RetentionPolicy {
  const policy: RetentionPolicy = { ...DEFAULT_RETENTION, ...overrides };
  if (policy.keepLast < 0) throw new Error("keepLast must be non-negative");
  if (policy.segmentSize < 1) throw new Error("segmentSize must be positive");
  if (policy.maxEvents !== null && policy.maxEvents < 1) {
    throw new Error("maxEvents must be positive");
  }
  if (policy.maxSummaries !== null && policy.maxSummaries < 1) {
    throw new Error("maxSummaries must be positive");
  }
  return policy;
}

export function retentionShouldApply(
  policy: RetentionPolicy,
  total: number,
): boolean {
  if (total < 0) throw new Error("Stream size cannot be negative");
  return policy.maxEvents !== null && total > policy.maxEvents;
}

export function padRequestId(value: number, prefix = "req"): string {
  return `${prefix}-${String(value).padStart(6, "0")}`;
}
