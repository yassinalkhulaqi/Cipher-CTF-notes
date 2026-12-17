export const API_VERSION = "6.0";

export const MAX_CODE_LENGTH = 96;
export const MAX_MESSAGE_LENGTH = 512;
export const MAX_TITLE_LENGTH = 160;
export const MAX_BODY_LENGTH = 2000;
export const MAX_KEY_LENGTH = 96;
export const MAX_SUBJECT_LENGTH = 128;
export const MAX_STEPS = 24;
export const MAX_ENTRIES = 200;
export const MAX_LINKS = 8;
export const MAX_FLAGS = 128;

export const ErrorDomain = {
  VALIDATION: "validation",
  STORAGE: "storage",
  NETWORK: "network",
  AUTH: "auth",
  RELEASE: "release",
  PERFORMANCE: "performance",
  ONBOARDING: "onboarding",
  SURFACES: "surfaces",
  NOTES: "notes",
  FLAGS: "flags",
  PLUGIN: "plugin",
  RENDER: "render",
} as const;
export type ErrorDomain = (typeof ErrorDomain)[keyof typeof ErrorDomain];

export const ErrorSeverity = {
  INFO: "info",
  WARNING: "warning",
  ERROR: "error",
  CRITICAL: "critical",
} as const;
export type ErrorSeverity = (typeof ErrorSeverity)[keyof typeof ErrorSeverity];

export const RetryPolicy = {
  NONE: "none",
  IMMEDIATE: "immediate",
  BACKOFF: "backoff",
  USER_ACTION: "user_action",
} as const;
export type RetryPolicy = (typeof RetryPolicy)[keyof typeof RetryPolicy];

export const FlagReason = {
  DEFAULT: "default",
  DISABLED: "disabled",
  ALLOWLIST: "allowlist",
  DENYLIST: "denylist",
  ROLLOUT_FULL: "rollout_full",
  ROLLOUT_ZERO: "rollout_zero",
  ROLLOUT_INCLUDED: "rollout_included",
  ROLLOUT_EXCLUDED: "rollout_excluded",
} as const;
export type FlagReason = (typeof FlagReason)[keyof typeof FlagReason];

export const TourStatus = {
  NOT_STARTED: "not_started",
  IN_PROGRESS: "in_progress",
  COMPLETED: "completed",
  SKIPPED: "skipped",
} as const;
export type TourStatus = (typeof TourStatus)[keyof typeof TourStatus];

export const Placement = {
  AUTO: "auto",
  TOP: "top",
  BOTTOM: "bottom",
  LEFT: "left",
  RIGHT: "right",
  CENTER: "center",
} as const;
export type Placement = (typeof Placement)[keyof typeof Placement];

export const CompletionRule = {
  ACKNOWLEDGE: "acknowledge",
  INTERACT: "interact",
  AUTO_ADVANCE: "auto_advance",
} as const;
export type CompletionRule =
  (typeof CompletionRule)[keyof typeof CompletionRule];

export const EmptySurface = {
  NOTES: "notes",
  FINDINGS: "findings",
  EVIDENCE: "evidence",
  GRAPH: "graph",
  SEARCH: "search",
  REPORTS: "reports",
  ACTIVITY: "activity",
  PLAYBOOKS: "playbooks",
  FLAGS: "flags",
  TOURS: "tours",
} as const;
export type EmptySurface = (typeof EmptySurface)[keyof typeof EmptySurface];

export const IllustrationKind = {
  GLYPH: "glyph",
  OUTLINE: "outline",
  PATTERN: "pattern",
} as const;
export type IllustrationKind =
  (typeof IllustrationKind)[keyof typeof IllustrationKind];

export const SkeletonKind = {
  BLOCK: "block",
  TEXT: "text",
  TABLE: "table",
  CHART: "chart",
  LIST: "list",
  CARD: "card",
  AVATAR: "avatar",
} as const;
export type SkeletonKind = (typeof SkeletonKind)[keyof typeof SkeletonKind];

export const ReleaseSection = {
  ADDED: "added",
  CHANGED: "changed",
  FIXED: "fixed",
  SECURITY: "security",
} as const;
export type ReleaseSection =
  (typeof ReleaseSection)[keyof typeof ReleaseSection];

export const BudgetOutcome = {
  PASS: "pass",
  WARN: "warn",
  FAIL: "fail",
} as const;
export type BudgetOutcome = (typeof BudgetOutcome)[keyof typeof BudgetOutcome];

export const RegressionVerdict = {
  IMPROVED: "improved",
  STABLE: "stable",
  REGRESSED: "regressed",
} as const;
export type RegressionVerdict =
  (typeof RegressionVerdict)[keyof typeof RegressionVerdict];

export const ERROR_DOMAINS: readonly ErrorDomain[] = Object.values(ErrorDomain);
export const ERROR_SEVERITIES: readonly ErrorSeverity[] =
  Object.values(ErrorSeverity);
export const RETRY_POLICIES: readonly RetryPolicy[] =
  Object.values(RetryPolicy);
export const FLAG_REASONS: readonly FlagReason[] = Object.values(FlagReason);
export const TOUR_STATUSES: readonly TourStatus[] = Object.values(TourStatus);
export const PLACEMENTS: readonly Placement[] = Object.values(Placement);
export const COMPLETION_RULES: readonly CompletionRule[] =
  Object.values(CompletionRule);
export const EMPTY_SURFACES: readonly EmptySurface[] =
  Object.values(EmptySurface);
export const ILLUSTRATION_KINDS: readonly IllustrationKind[] =
  Object.values(IllustrationKind);
export const SKELETON_KINDS: readonly SkeletonKind[] =
  Object.values(SkeletonKind);
export const RELEASE_SECTIONS: readonly ReleaseSection[] = [
  ReleaseSection.ADDED,
  ReleaseSection.CHANGED,
  ReleaseSection.FIXED,
  ReleaseSection.SECURITY,
];
export const BUDGET_OUTCOMES: readonly BudgetOutcome[] =
  Object.values(BudgetOutcome);

export const SEVERITY_RANK: Record<ErrorSeverity, number> = {
  [ErrorSeverity.INFO]: 0,
  [ErrorSeverity.WARNING]: 1,
  [ErrorSeverity.ERROR]: 2,
  [ErrorSeverity.CRITICAL]: 3,
};

export const OUTCOME_RANK: Record<BudgetOutcome, number> = {
  [BudgetOutcome.PASS]: 0,
  [BudgetOutcome.WARN]: 1,
  [BudgetOutcome.FAIL]: 2,
};

export const CODE_PATTERN = /^[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+$/;
export const KEY_PATTERN = /^[a-z][a-z0-9_-]*$/;
export const REF_KEY_PATTERN = /^[a-z][a-z0-9_-]*(?:\.[a-z0-9_-]+)*$/;
export const VERSION_PATTERN = /^(\d+)\.(\d+)\.(\d+)(?:-([a-z0-9.]+))?$/;

export interface ValidationIssue {
  code: string;
  message: string;
  path: string;
}

export type JsonValue =
  | string
  | number
  | boolean
  | null
  | JsonValue[]
  | { [key: string]: JsonValue };

export function parseMember<T extends string>(
  values: readonly T[],
  raw: unknown,
  label: string,
): T {
  const normalized = typeof raw === "string" ? raw.trim().toLowerCase() : "";
  const found = values.find((value) => value === normalized);
  if (found === undefined) {
    throw new Error(`Unknown ${label}: ${String(raw)}`);
  }
  return found;
}

export function isOneOf<T extends string>(
  values: readonly T[],
  raw: unknown,
): raw is T {
  return (
    typeof raw === "string" && values.includes(raw.trim().toLowerCase() as T)
  );
}

export function isErrorCode(value: unknown): value is string {
  return typeof value === "string" && CODE_PATTERN.test(value);
}

export function isMachineKey(value: unknown): value is string {
  return typeof value === "string" && KEY_PATTERN.test(value);
}

export function isRefKey(value: unknown): value is string {
  return typeof value === "string" && REF_KEY_PATTERN.test(value);
}

export function isSemanticVersion(value: unknown): value is string {
  return typeof value === "string" && VERSION_PATTERN.test(value);
}

export function domainOfCode(code: string): ErrorDomain {
  const prefix = code.split(".")[0] ?? "";
  return ERROR_DOMAINS.includes(prefix as ErrorDomain)
    ? (prefix as ErrorDomain)
    : ErrorDomain.RELEASE;
}

export function severityRank(severity: ErrorSeverity): number {
  return SEVERITY_RANK[severity];
}

export function outcomeRank(outcome: BudgetOutcome): number {
  return OUTCOME_RANK[outcome];
}

export function retryHint(policy: RetryPolicy): string {
  switch (policy) {
    case RetryPolicy.IMMEDIATE:
      return "Retry the action now.";
    case RetryPolicy.BACKOFF:
      return "Wait a moment, then retry.";
    case RetryPolicy.USER_ACTION:
      return "Fix the input or permission, then retry.";
    default:
      return "This action cannot be retried.";
  }
}

export function flagReasonExplanation(reason: FlagReason): string {
  switch (reason) {
    case FlagReason.DISABLED:
      return "The flag is archived and evaluates off.";
    case FlagReason.ALLOWLIST:
      return "The subject is explicitly allowed.";
    case FlagReason.DENYLIST:
      return "The subject is explicitly denied.";
    case FlagReason.ROLLOUT_FULL:
      return "The rollout covers every subject.";
    case FlagReason.ROLLOUT_ZERO:
      return "The rollout covers no subject.";
    case FlagReason.ROLLOUT_INCLUDED:
      return "The subject falls inside the rollout bucket.";
    case FlagReason.ROLLOUT_EXCLUDED:
      return "The subject falls outside the rollout bucket.";
    default:
      return "The flag is at its default state.";
  }
}

export function sectionHeading(section: ReleaseSection): string {
  switch (section) {
    case ReleaseSection.CHANGED:
      return "Changed";
    case ReleaseSection.FIXED:
      return "Fixed";
    case ReleaseSection.SECURITY:
      return "Security";
    default:
      return "Added";
  }
}

export function sectionPosition(section: ReleaseSection): number {
  return RELEASE_SECTIONS.indexOf(section);
}

export function requireText(
  value: unknown,
  label: string,
  maxLength: number,
): string {
  if (typeof value !== "string") {
    throw new Error(`${label} must be text`);
  }
  const text = value.trim();
  if (text.length === 0) {
    throw new Error(`${label} cannot be blank`);
  }
  if (text.length > maxLength) {
    throw new Error(`${label} exceeds ${maxLength} characters`);
  }
  return text;
}

export function requireKey(value: unknown, label: string): string {
  const text = requireText(value, label, MAX_KEY_LENGTH).toLowerCase();
  if (!KEY_PATTERN.test(text)) {
    throw new Error(
      `${label} must start with a letter and use lowercase letters, digits, dashes or underscores: ${text}`,
    );
  }
  return text;
}

export function requireRefKey(value: unknown, label: string): string {
  const text = requireText(value, label, MAX_KEY_LENGTH).toLowerCase();
  if (!REF_KEY_PATTERN.test(text)) {
    throw new Error(`${label} must be a lowercase dotted key: ${text}`);
  }
  return text;
}

export function requireInt(
  value: unknown,
  label: string,
  minimum = 0,
  maximum?: number,
): number {
  if (typeof value !== "number" || !Number.isInteger(value)) {
    throw new Error(`${label} must be an integer`);
  }
  if (value < minimum) {
    throw new Error(`${label} must be at least ${minimum}`);
  }
  if (maximum !== undefined && value > maximum) {
    throw new Error(`${label} must be at most ${maximum}`);
  }
  return value;
}

export function ratio(value: number, limit: number): number {
  if (limit <= 0) return value <= 0 ? 0 : value;
  return value / limit;
}

export function clamp(value: number, low: number, high: number): number {
  if (!Number.isFinite(value)) return low;
  return Math.min(high, Math.max(low, value));
}

export function titleCase(raw: string): string {
  return raw
    .split(/[\s_.-]+/)
    .filter((part) => part.length > 0)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

export function truncateText(value: string, limit: number): string {
  if (limit < 1) return "";
  return value.length <= limit ? value : `${value.slice(0, limit - 1)}…`;
}

export function uniqueStrings(values: readonly string[]): string[] {
  return [...new Set(values)];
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

export function fnv1a32(text: string): number {
  let hash = 2166136261;
  const bytes = new TextEncoder().encode(text);
  for (const byte of bytes) {
    hash ^= byte;
    hash = Math.imul(hash, 16777619) >>> 0;
  }
  return hash >>> 0;
}

export function stableChecksum(value: unknown): string {
  return fnv1a32(canonicalJson(value)).toString(16).padStart(8, "0");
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

export function issueCodes(issues: readonly ValidationIssue[]): string[] {
  return issues.map((issue) => issue.code);
}
