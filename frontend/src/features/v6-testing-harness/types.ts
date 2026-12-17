export const CaseStatus = {
  PASSED: "passed",
  FAILED: "failed",
  SKIPPED: "skipped",
  ERROR: "error",
} as const;
export type CaseStatus = (typeof CaseStatus)[keyof typeof CaseStatus];

export const CaseKind = {
  ASSERTION: "assertion",
  FIXTURE: "fixture",
  PROPERTY: "property",
} as const;
export type CaseKind = (typeof CaseKind)[keyof typeof CaseKind];

export const GoldenStatus = {
  MATCH: "match",
  MISMATCH: "mismatch",
  MISSING: "missing",
  STALE: "stale",
  UPDATED: "updated",
} as const;
export type GoldenStatus = (typeof GoldenStatus)[keyof typeof GoldenStatus];

export const ApprovalStatus = {
  APPROVED: "approved",
  RECEIVED: "received",
  MISSING: "missing",
  STALE: "stale",
} as const;
export type ApprovalStatus =
  (typeof ApprovalStatus)[keyof typeof ApprovalStatus];

export const ReportFormat = {
  TEXT: "text",
  JSON: "json",
  MARKDOWN: "markdown",
} as const;
export type ReportFormat = (typeof ReportFormat)[keyof typeof ReportFormat];

export const GeneratorKind = {
  INT_RANGE: "int_range",
  TEXT: "text",
  LIST: "list",
  CHOICE: "choice",
  MAPPING: "mapping",
  CONSTANT: "constant",
} as const;
export type GeneratorKind = (typeof GeneratorKind)[keyof typeof GeneratorKind];

export const FixtureKind = {
  ENTITY: "entity",
  EVENT: "event",
  DOCUMENT: "document",
  COMMAND: "command",
  FINDING: "finding",
} as const;
export type FixtureKind = (typeof FixtureKind)[keyof typeof FixtureKind];

export const CASE_STATUSES: readonly CaseStatus[] = Object.values(CaseStatus);
export const CASE_KINDS: readonly CaseKind[] = Object.values(CaseKind);
export const GOLDEN_STATUSES: readonly GoldenStatus[] =
  Object.values(GoldenStatus);
export const APPROVAL_STATUSES: readonly ApprovalStatus[] =
  Object.values(ApprovalStatus);
export const REPORT_FORMATS: readonly ReportFormat[] =
  Object.values(ReportFormat);
export const GENERATOR_KINDS: readonly GeneratorKind[] =
  Object.values(GeneratorKind);
export const FIXTURE_KINDS: readonly FixtureKind[] = Object.values(FixtureKind);

export const HARNESS_VERSION = "1.0";
export const API_VERSION = "6.0";
export const DEFAULT_SEED = 20260101;
export const DEFAULT_EXAMPLES = 50;
export const DEFAULT_SHRINK_LIMIT = 100;
export const MAX_EXAMPLES = 500;
export const MAX_SHRINK_STEPS = 200;
export const MAX_TEXT_LENGTH = 64;
export const MAX_LIST_SIZE = 32;
export const MAX_PATH_LENGTH = 200;
export const MAX_TAGS = 8;
export const MAX_DIFF_LINES = 200;

export type JsonValue =
  | string
  | number
  | boolean
  | null
  | JsonValue[]
  | { [key: string]: JsonValue };

export type JsonRecord = Record<string, JsonValue>;

const STATUS_RANK: Record<CaseStatus, number> = {
  [CaseStatus.PASSED]: 0,
  [CaseStatus.SKIPPED]: 1,
  [CaseStatus.FAILED]: 2,
  [CaseStatus.ERROR]: 3,
};

const NAME_PATTERN = /^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$/;
const PATH_SEGMENT = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;

export function isCaseStatus(value: unknown): value is CaseStatus {
  return (
    typeof value === "string" && CASE_STATUSES.includes(value as CaseStatus)
  );
}

export function parseCaseStatus(value: unknown): CaseStatus {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isCaseStatus(normalized)) {
    throw new Error(`Unknown case status: ${String(value)}`);
  }
  return normalized;
}

export function isCaseKind(value: unknown): value is CaseKind {
  return typeof value === "string" && CASE_KINDS.includes(value as CaseKind);
}

export function parseCaseKind(value: unknown): CaseKind {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isCaseKind(normalized)) {
    throw new Error(`Unknown case kind: ${String(value)}`);
  }
  return normalized;
}

export function isGoldenStatus(value: unknown): value is GoldenStatus {
  return (
    typeof value === "string" && GOLDEN_STATUSES.includes(value as GoldenStatus)
  );
}

export function parseGoldenStatus(value: unknown): GoldenStatus {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isGoldenStatus(normalized)) {
    throw new Error(`Unknown golden status: ${String(value)}`);
  }
  return normalized;
}

export function isApprovalStatus(value: unknown): value is ApprovalStatus {
  return (
    typeof value === "string" &&
    APPROVAL_STATUSES.includes(value as ApprovalStatus)
  );
}

export function parseApprovalStatus(value: unknown): ApprovalStatus {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isApprovalStatus(normalized)) {
    throw new Error(`Unknown approval status: ${String(value)}`);
  }
  return normalized;
}

export function isReportFormat(value: unknown): value is ReportFormat {
  return (
    typeof value === "string" && REPORT_FORMATS.includes(value as ReportFormat)
  );
}

export function parseReportFormat(value: unknown): ReportFormat {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isReportFormat(normalized)) {
    throw new Error(`Unknown report format: ${String(value)}`);
  }
  return normalized;
}

export function caseStatusRank(status: CaseStatus): number {
  return STATUS_RANK[status];
}

export function worstStatus(statuses: readonly CaseStatus[]): CaseStatus {
  return statuses.reduce<CaseStatus>(
    (worst, status) =>
      caseStatusRank(status) > caseStatusRank(worst) ? status : worst,
    CaseStatus.PASSED,
  );
}

export function goldenStatusOk(status: GoldenStatus): boolean {
  return status === GoldenStatus.MATCH || status === GoldenStatus.UPDATED;
}

export function approvalStatusOk(status: ApprovalStatus): boolean {
  return status === ApprovalStatus.APPROVED;
}

export function statusLabel(status: CaseStatus): string {
  const labels: Record<CaseStatus, string> = {
    [CaseStatus.PASSED]: "Passed",
    [CaseStatus.FAILED]: "Failed",
    [CaseStatus.SKIPPED]: "Skipped",
    [CaseStatus.ERROR]: "Errored",
  };
  return labels[status];
}

export function statusGlyph(status: CaseStatus): string {
  const glyphs: Record<CaseStatus, string> = {
    [CaseStatus.PASSED]: "✓",
    [CaseStatus.FAILED]: "✕",
    [CaseStatus.SKIPPED]: "–",
    [CaseStatus.ERROR]: "!",
  };
  return glyphs[status];
}

export interface ValidationIssue {
  code: string;
  message: string;
  path: string;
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

export function issueCodes(issues: readonly ValidationIssue[]): string[] {
  return [...new Set(issues.map((issue) => issue.code))];
}

export function isValidName(value: unknown): value is string {
  return typeof value === "string" && NAME_PATTERN.test(value);
}

export function validateName(raw: unknown, path = "name"): ValidationIssue[] {
  if (typeof raw !== "string") {
    return [validationIssue("invalid_type", "Name must be a string", path)];
  }
  if (raw.length === 0 || raw.length > 96) {
    return [
      validationIssue("invalid_name", "Name must be 1-96 characters", path),
    ];
  }
  if (!NAME_PATTERN.test(raw)) {
    return [
      validationIssue(
        "invalid_name",
        "Name must start with a letter and use lowercase segments",
        path,
      ),
    ];
  }
  return [];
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
    const record: { [key: string]: JsonValue } = {};
    for (const key of Object.keys(value as Record<string, unknown>).sort()) {
      record[key] = jsonNormalize((value as Record<string, unknown>)[key]);
    }
    return record;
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

export function textChecksum(text: string): string {
  let hash = 2166136261;
  for (let index = 0; index < text.length; index += 1) {
    hash ^= text.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return (hash >>> 0).toString(16).padStart(8, "0");
}

export function normalizeRelativePath(raw: string): string {
  if (typeof raw !== "string") {
    throw new Error("Path must be a string");
  }
  const text = raw.trim().replace(/\\/g, "/");
  if (text.length === 0) {
    throw new Error("Path cannot be blank");
  }
  if (text.startsWith("/") || /^[A-Za-z]:/.test(text)) {
    throw new Error("Path must be relative");
  }
  const parts = text.split("/").filter((part) => part !== "" && part !== ".");
  if (parts.length === 0) {
    throw new Error("Path must name a file");
  }
  for (const part of parts) {
    if (part === "..") {
      throw new Error("Path cannot contain '..'");
    }
    if (!PATH_SEGMENT.test(part)) {
      throw new Error(`Invalid path segment: ${part}`);
    }
  }
  const normalized = parts.join("/");
  if (normalized.length > MAX_PATH_LENGTH) {
    throw new Error(`Path exceeds ${MAX_PATH_LENGTH} characters`);
  }
  return normalized;
}

export function isRelativePath(raw: unknown): raw is string {
  if (typeof raw !== "string") return false;
  try {
    normalizeRelativePath(raw);
    return true;
  } catch {
    return false;
  }
}

export function validatePath(raw: unknown, path = "path"): ValidationIssue[] {
  if (typeof raw !== "string") {
    return [validationIssue("invalid_type", "Path must be a string", path)];
  }
  try {
    normalizeRelativePath(raw);
  } catch (error) {
    return [
      validationIssue(
        "invalid_path",
        error instanceof Error ? error.message : "Invalid path",
        path,
      ),
    ];
  }
  return [];
}

export function sequenceId(prefix: string, value: number, width = 4): string {
  if (prefix.length === 0) {
    throw new Error("Sequence prefix cannot be blank");
  }
  if (!Number.isInteger(value) || value < 0) {
    throw new Error("Sequence value must be a non-negative integer");
  }
  return `${prefix}-${String(value).padStart(width, "0")}`;
}

export function clampInt(
  value: number,
  minimum: number,
  maximum: number,
  fallback = minimum,
): number {
  if (!Number.isFinite(value)) return fallback;
  return Math.min(maximum, Math.max(minimum, Math.round(value)));
}

export type DiffChange = " " | "-" | "+" | "@";

export interface DiffLine {
  change: DiffChange;
  text: string;
}

export interface GoldenDiff {
  path: string;
  lines: readonly DiffLine[];
  added: number;
  removed: number;
}

export function diffLineKind(
  change: DiffChange,
): "context" | "removed" | "added" | "header" {
  if (change === "-") return "removed";
  if (change === "+") return "added";
  if (change === "@") return "header";
  return "context";
}

export function isDiffEmpty(diff: GoldenDiff): boolean {
  return diff.added === 0 && diff.removed === 0;
}

export function diffLines(
  path: string,
  expected: string,
  received: string,
): GoldenDiff {
  let left = expected.split("\n");
  let right = received.split("\n");
  if (left.length > MAX_DIFF_LINES) {
    left = [...left.slice(0, MAX_DIFF_LINES), "… (truncated)"];
  }
  if (right.length > MAX_DIFF_LINES) {
    right = [...right.slice(0, MAX_DIFF_LINES), "… (truncated)"];
  }
  const table: number[][] = Array.from({ length: left.length + 1 }, () =>
    new Array<number>(right.length + 1).fill(0),
  );
  for (let i = left.length - 1; i >= 0; i -= 1) {
    for (let j = right.length - 1; j >= 0; j -= 1) {
      table[i][j] =
        left[i] === right[j]
          ? table[i + 1][j + 1] + 1
          : Math.max(table[i + 1][j], table[i][j + 1]);
    }
  }
  const lines: DiffLine[] = [];
  let i = 0;
  let j = 0;
  while (i < left.length && j < right.length) {
    if (left[i] === right[j]) {
      lines.push({ change: " ", text: left[i] });
      i += 1;
      j += 1;
    } else if (table[i + 1][j] >= table[i][j + 1]) {
      lines.push({ change: "-", text: left[i] });
      i += 1;
    } else {
      lines.push({ change: "+", text: right[j] });
      j += 1;
    }
  }
  while (i < left.length) {
    lines.push({ change: "-", text: left[i] });
    i += 1;
  }
  while (j < right.length) {
    lines.push({ change: "+", text: right[j] });
    j += 1;
  }
  return {
    path,
    lines,
    added: lines.filter((line) => line.change === "+").length,
    removed: lines.filter((line) => line.change === "-").length,
  };
}

export function renderDiff(diff: GoldenDiff): string {
  const body = diff.lines.map((line) => `${line.change}${line.text}`);
  return [`@@ ${diff.path} @@`, ...body].join("\n");
}

export interface GoldenEntry {
  path: string;
  content: string;
  checksum: string;
}

export interface GoldenResult {
  path: string;
  status: GoldenStatus;
  expected: string | null;
  received: string;
  diff: GoldenDiff | null;
}

export interface SnapshotApproval {
  path: string;
  status: ApprovalStatus;
  approved: string | null;
  received: string;
  diff: GoldenDiff | null;
}

export interface TestFailure {
  message: string;
  expected: string;
  actual: string;
  path: string;
}

export interface CaseResult {
  id: string;
  suite: string;
  name: string;
  status: CaseStatus;
  ticks: number;
  failure: TestFailure | null;
}

export interface SuiteResult {
  id: string;
  name: string;
  cases: readonly CaseResult[];
}

export interface ReportSummary {
  suites: number;
  cases: number;
  passed: number;
  failed: number;
  skipped: number;
  errors: number;
  ticks: number;
  ok: boolean;
  passRatio: number;
}

export interface TestReport {
  sequence: number;
  seed: number;
  suites: readonly SuiteResult[];
}

export function makeFailure(
  message: string,
  overrides: Partial<Omit<TestFailure, "message">> = {},
): TestFailure {
  if (message.trim().length === 0) {
    throw new Error("Failure message cannot be blank");
  }
  return {
    message,
    expected: overrides.expected ?? "",
    actual: overrides.actual ?? "",
    path: overrides.path ?? "",
  };
}

export function makeCaseResult(input: {
  id: string;
  suite: string;
  name: string;
  status: CaseStatus;
  ticks?: number;
  failure?: TestFailure | null;
}): CaseResult {
  if (input.id.length === 0) throw new Error("Case id cannot be blank");
  if (input.suite.length === 0) throw new Error("Case suite cannot be blank");
  if (input.name.length === 0) throw new Error("Case name cannot be blank");
  const ticks = input.ticks ?? 0;
  if (!Number.isInteger(ticks) || ticks < 0) {
    throw new Error("Case ticks must be a non-negative integer");
  }
  const status = parseCaseStatus(input.status);
  if (status === CaseStatus.PASSED && input.failure) {
    throw new Error("Passed cases cannot carry a failure");
  }
  return {
    id: input.id,
    suite: input.suite,
    name: input.name,
    status,
    ticks,
    failure: input.failure ?? null,
  };
}

export function makeSuiteResult(
  id: string,
  name: string,
  cases: readonly CaseResult[] = [],
): SuiteResult {
  if (id.length === 0) throw new Error("Suite id cannot be blank");
  if (name.trim().length === 0) throw new Error("Suite name cannot be blank");
  for (const entry of cases) {
    if (entry.suite !== id) {
      throw new Error(`Case ${entry.id} does not belong to suite ${id}`);
    }
  }
  return { id, name, cases: [...cases] };
}

export function makeReport(
  sequence: number,
  suites: readonly SuiteResult[] = [],
  seed = DEFAULT_SEED,
): TestReport {
  if (!Number.isInteger(sequence) || sequence < 1) {
    throw new Error("Report sequence must be a positive integer");
  }
  const ids = suites.map((suite) => suite.id);
  if (new Set(ids).size !== ids.length) {
    throw new Error("Report suites must be unique");
  }
  return { sequence, seed, suites: [...suites] };
}

export function suiteTicks(suite: SuiteResult): number {
  return suite.cases.reduce((total, entry) => total + entry.ticks, 0);
}

export function suiteCounts(suite: SuiteResult): {
  passed: number;
  failed: number;
  skipped: number;
  errors: number;
} {
  return {
    passed: suite.cases.filter((entry) => entry.status === CaseStatus.PASSED)
      .length,
    failed: suite.cases.filter((entry) => entry.status === CaseStatus.FAILED)
      .length,
    skipped: suite.cases.filter((entry) => entry.status === CaseStatus.SKIPPED)
      .length,
    errors: suite.cases.filter((entry) => entry.status === CaseStatus.ERROR)
      .length,
  };
}

export function suiteStatus(suite: SuiteResult): CaseStatus {
  return worstStatus(suite.cases.map((entry) => entry.status));
}

export function summarizeReport(report: TestReport): ReportSummary {
  const cases = report.suites.flatMap((suite) => suite.cases);
  const passed = cases.filter(
    (entry) => entry.status === CaseStatus.PASSED,
  ).length;
  const failed = cases.filter(
    (entry) => entry.status === CaseStatus.FAILED,
  ).length;
  const skipped = cases.filter(
    (entry) => entry.status === CaseStatus.SKIPPED,
  ).length;
  const errors = cases.filter(
    (entry) => entry.status === CaseStatus.ERROR,
  ).length;
  return {
    suites: report.suites.length,
    cases: cases.length,
    passed,
    failed,
    skipped,
    errors,
    ticks: report.suites.reduce((total, suite) => total + suiteTicks(suite), 0),
    ok: failed === 0 && errors === 0,
    passRatio:
      cases.length === 0
        ? 1
        : Math.round((passed / cases.length) * 10000) / 10000,
  };
}

export function reportFailures(report: TestReport): CaseResult[] {
  return report.suites.flatMap((suite) =>
    suite.cases.filter(
      (entry) =>
        entry.status === CaseStatus.FAILED || entry.status === CaseStatus.ERROR,
    ),
  );
}

export function findCase(
  report: TestReport,
  caseId: string,
): CaseResult | null {
  for (const suite of report.suites) {
    const found = suite.cases.find((entry) => entry.id === caseId);
    if (found) return found;
  }
  return null;
}

export function findSuite(
  report: TestReport,
  suiteId: string,
): SuiteResult | null {
  return report.suites.find((suite) => suite.id === suiteId) ?? null;
}

export function mergeReports(reports: readonly TestReport[]): TestReport {
  if (reports.length === 0) return makeReport(1);
  const suites: SuiteResult[] = [];
  const known = new Set<string>();
  for (const report of reports) {
    for (const suite of report.suites) {
      if (known.has(suite.id)) continue;
      known.add(suite.id);
      suites.push(suite);
    }
  }
  const last = reports[reports.length - 1];
  return makeReport(last.sequence, suites, last.seed);
}

export function caseIsFailure(entry: CaseResult): boolean {
  return (
    entry.status === CaseStatus.FAILED || entry.status === CaseStatus.ERROR
  );
}

export function reportToWire(report: TestReport): JsonRecord {
  return {
    sequence: report.sequence,
    seed: report.seed,
    suites: report.suites.map((suite) => ({
      id: suite.id,
      name: suite.name,
      ticks: suiteTicks(suite),
      cases: suite.cases.map((entry) => ({
        id: entry.id,
        suite: entry.suite,
        name: entry.name,
        status: entry.status,
        ticks: entry.ticks,
        failure: entry.failure
          ? {
              message: entry.failure.message,
              expected: entry.failure.expected,
              actual: entry.failure.actual,
              path: entry.failure.path,
            }
          : null,
      })),
    })),
  };
}
