import {
  ERROR_SEVERITIES,
  ErrorDomain,
  ErrorSeverity,
  MAX_CODE_LENGTH,
  MAX_MESSAGE_LENGTH,
  RetryPolicy,
  domainOfCode,
  isErrorCode,
  requireText,
  retryHint,
  severityRank,
  validationIssue,
  type ValidationIssue,
} from "./types";

export interface AppError {
  code: string;
  domain: ErrorDomain;
  severity: ErrorSeverity;
  message: string;
  remediation: string;
  retry: RetryPolicy;
  cause: string;
}

export const FALLBACK_ERROR_CODE = "release.unknown";

export class TaxonomyError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(message);
    this.name = "TaxonomyError";
    this.code = code;
  }
}

export interface AppErrorInput {
  code: string;
  domain?: ErrorDomain | string;
  severity?: ErrorSeverity | string;
  message: string;
  remediation?: string;
  retry?: RetryPolicy | string;
  cause?: string;
}

function parseDomain(raw: unknown): ErrorDomain {
  const value = String(raw ?? "")
    .trim()
    .toLowerCase();
  const found = Object.values(ErrorDomain).find((domain) => domain === value);
  if (found === undefined)
    throw new Error(`Unknown error domain: ${String(raw)}`);
  return found;
}

function parseSeverity(raw: unknown): ErrorSeverity {
  const value = String(raw ?? "")
    .trim()
    .toLowerCase();
  const found = ERROR_SEVERITIES.find((severity) => severity === value);
  if (found === undefined) {
    throw new Error(`Unknown error severity: ${String(raw)}`);
  }
  return found;
}

function parseRetry(raw: unknown): RetryPolicy {
  const value = String(raw ?? "")
    .trim()
    .toLowerCase();
  const found = Object.values(RetryPolicy).find((policy) => policy === value);
  if (found === undefined)
    throw new Error(`Unknown retry policy: ${String(raw)}`);
  return found;
}

export function makeAppError(input: AppErrorInput): AppError {
  const domain = parseDomain(input.domain ?? ErrorDomain.RELEASE);
  const code = requireText(
    input.code,
    "error code",
    MAX_CODE_LENGTH,
  ).toLowerCase();
  if (!isErrorCode(code)) {
    throw new Error(`Invalid error code: ${input.code}`);
  }
  if (!code.startsWith(`${domain}.`)) {
    throw new Error(
      `Error code ${code} must be namespaced under domain ${domain}`,
    );
  }
  const message = requireText(
    input.message,
    "error message",
    MAX_MESSAGE_LENGTH,
  );
  const remediation =
    input.remediation === undefined || input.remediation.length === 0
      ? ""
      : requireText(input.remediation, "remediation", MAX_MESSAGE_LENGTH);
  const cause =
    input.cause === undefined || input.cause.length === 0
      ? ""
      : requireText(input.cause, "error cause", MAX_MESSAGE_LENGTH);
  return {
    code,
    domain,
    severity: parseSeverity(input.severity ?? ErrorSeverity.ERROR),
    message,
    remediation,
    retry: parseRetry(input.retry ?? RetryPolicy.NONE),
    cause,
  };
}

export function isRetryable(error: AppError): boolean {
  return error.retry !== RetryPolicy.NONE;
}

export function retryFor(error: AppError): string {
  return retryHint(error.retry);
}

export function withCause(error: AppError, cause: string): AppError {
  return {
    ...error,
    cause: requireText(cause, "error cause", MAX_MESSAGE_LENGTH),
  };
}

export function withRetry(
  error: AppError,
  retry: RetryPolicy | string,
): AppError {
  return { ...error, retry: parseRetry(retry) };
}

export function errorSummary(error: AppError): string {
  return `${error.code}: ${error.message}`;
}

export function describeError(error: AppError): string {
  const parts = [errorSummary(error)];
  if (error.remediation) parts.push(`Fix: ${error.remediation}`);
  if (isRetryable(error)) parts.push(retryFor(error));
  return parts.join(" ");
}

export function errorFromWire(raw: Record<string, unknown>): AppError {
  const text = (key: string, fallback = ""): string => {
    const value = raw[key];
    return value === undefined || value === null ? fallback : String(value);
  };
  const code = text("code");
  return makeAppError({
    code,
    domain: text("domain", domainOfCode(code)),
    severity: text("severity", ErrorSeverity.ERROR),
    message: text("message"),
    remediation: text("remediation"),
    retry: text("retry", RetryPolicy.NONE),
    cause: text("cause"),
  });
}

export function errorToWire(error: AppError): Record<string, unknown> {
  return {
    code: error.code,
    domain: error.domain,
    severity: error.severity,
    message: error.message,
    remediation: error.remediation,
    retry: error.retry,
    retryable: isRetryable(error),
    cause: error.cause,
  };
}

export class ErrorCatalog {
  private readonly entries = new Map<string, AppError>();

  constructor(entries: readonly AppError[] = []) {
    for (const entry of entries) this.register(entry);
  }

  get size(): number {
    return this.entries.size;
  }

  register(entry: AppError, replace = false): AppError {
    if (this.entries.has(entry.code) && !replace) {
      throw new TaxonomyError(
        "validation.duplicate_code",
        `Duplicate error code: ${entry.code}`,
      );
    }
    this.entries.set(entry.code, entry);
    return entry;
  }

  unregister(code: string): boolean {
    return this.entries.delete(code);
  }

  get(code: string): AppError | null {
    return this.entries.get(code) ?? null;
  }

  [Symbol.iterator](): IterableIterator<AppError> {
    return this.ordered()[Symbol.iterator]();
  }

  require(code: string): AppError {
    const entry = this.get(code);
    if (entry === null) throw new Error(`Unknown error code: ${code}`);
    return entry;
  }

  has(code: string): boolean {
    return this.entries.has(code);
  }

  codes(): string[] {
    return [...this.entries.keys()].sort();
  }

  ordered(): AppError[] {
    return [...this.entries.values()].sort((left, right) => {
      const domain = left.domain.localeCompare(right.domain);
      if (domain !== 0) return domain;
      const severity =
        severityRank(right.severity) - severityRank(left.severity);
      if (severity !== 0) return severity;
      return left.code.localeCompare(right.code);
    });
  }

  byDomain(domain: ErrorDomain | string): AppError[] {
    const resolved = parseDomain(domain);
    return this.ordered().filter((entry) => entry.domain === resolved);
  }

  bySeverity(severity: ErrorSeverity | string): AppError[] {
    const minimum = severityRank(parseSeverity(severity));
    return this.ordered().filter(
      (entry) => severityRank(entry.severity) >= minimum,
    );
  }

  domains(): ErrorDomain[] {
    const present = new Set(this.ordered().map((entry) => entry.domain));
    return Object.values(ErrorDomain).filter((domain) => present.has(domain));
  }

  grouped(): Record<string, AppError[]> {
    const result: Record<string, AppError[]> = {};
    for (const domain of this.domains()) result[domain] = this.byDomain(domain);
    return result;
  }

  counts(): Record<string, number> {
    const totals: Record<string, number> = {};
    for (const entry of this.ordered()) {
      totals[entry.domain] = (totals[entry.domain] ?? 0) + 1;
      const key = `severity.${entry.severity}`;
      totals[key] = (totals[key] ?? 0) + 1;
    }
    return Object.fromEntries(
      Object.entries(totals).sort(([left], [right]) =>
        left.localeCompare(right),
      ),
    );
  }

  search(query: string): AppError[] {
    const needle = query.trim().toLowerCase();
    if (needle.length === 0) return this.ordered();
    return this.ordered().filter(
      (entry) =>
        entry.code.includes(needle) ||
        entry.message.toLowerCase().includes(needle) ||
        entry.remediation.toLowerCase().includes(needle),
    );
  }

  explain(exception: unknown): AppError {
    const code = errorCodeForException(exception);
    const base =
      this.get(code) ??
      this.get(FALLBACK_ERROR_CODE) ??
      makeAppError({
        code: FALLBACK_ERROR_CODE,
        domain: ErrorDomain.RELEASE,
        severity: ErrorSeverity.ERROR,
        message: "An unexpected error occurred",
        remediation: "Retry the action; if it persists, restart RedScribe.",
      });
    const name = exception instanceof Error ? exception.name : typeof exception;
    const message =
      exception instanceof Error ? exception.message : String(exception);
    return withCause(base, `${name}: ${message}`);
  }

  validate(): ValidationIssue[] {
    const issues: ValidationIssue[] = [];
    if (this.entries.size === 0) {
      issues.push(
        validationIssue(
          "release.error.empty_catalog",
          "The error catalog is empty",
          "catalog",
        ),
      );
    }
    for (const entry of this.ordered()) {
      if (!entry.code.startsWith(`${entry.domain}.`)) {
        issues.push(
          validationIssue(
            "release.error.domain_mismatch",
            `Code ${entry.code} is not namespaced under ${entry.domain}`,
            entry.code,
          ),
        );
      }
      if (entry.remediation.length === 0) {
        issues.push(
          validationIssue(
            "release.error.missing_remediation",
            `Error ${entry.code} has no remediation hint`,
            entry.code,
          ),
        );
      }
    }
    return issues;
  }
}

export const EXCEPTION_ERROR_CODES: ReadonlyArray<readonly [string, string]> = [
  ["FileNotFoundError", "storage.missing"],
  ["ConnectionError", "network.unreachable"],
  ["TimeoutError", "network.timeout"],
  ["AbortError", "network.timeout"],
  ["PermissionError", "auth.denied"],
  ["NotAllowedError", "auth.denied"],
  ["KeyError", "validation.missing_field"],
  ["TypeError", "validation.invalid_type"],
  ["RangeError", "validation.invalid_value"],
  ["SyntaxError", "validation.invalid_value"],
  ["Error", "release.internal"],
];

export function errorCodeForException(exception: unknown): string {
  const name = exception instanceof Error ? exception.name : "";
  const match = EXCEPTION_ERROR_CODES.find(([kind]) => kind === name);
  return match === undefined ? FALLBACK_ERROR_CODE : match[1];
}

function entry(input: AppErrorInput): AppError {
  return makeAppError(input);
}

export const DEFAULT_ERRORS: readonly AppError[] = [
  entry({
    code: "validation.invalid_value",
    domain: ErrorDomain.VALIDATION,
    severity: ErrorSeverity.WARNING,
    message: "The value is not valid",
    remediation: "Check the highlighted field and try again.",
  }),
  entry({
    code: "validation.invalid_type",
    domain: ErrorDomain.VALIDATION,
    severity: ErrorSeverity.WARNING,
    message: "The value has the wrong type",
    remediation: "Send text, numbers or booleans in the expected shape.",
  }),
  entry({
    code: "validation.missing_field",
    domain: ErrorDomain.VALIDATION,
    severity: ErrorSeverity.WARNING,
    message: "A required field is missing",
    remediation: "Fill in every required field before submitting.",
  }),
  entry({
    code: "validation.duplicate_code",
    domain: ErrorDomain.VALIDATION,
    severity: ErrorSeverity.ERROR,
    message: "The code is already registered",
    remediation: "Pick a unique code or replace the existing entry explicitly.",
  }),
  entry({
    code: "storage.missing",
    domain: ErrorDomain.STORAGE,
    severity: ErrorSeverity.WARNING,
    message: "The requested record does not exist",
    remediation: "Refresh the list and choose an existing record.",
  }),
  entry({
    code: "storage.io_failure",
    domain: ErrorDomain.STORAGE,
    severity: ErrorSeverity.ERROR,
    message: "The vault could not be read or written",
    remediation: "Check disk space and permissions, then retry.",
    retry: RetryPolicy.BACKOFF,
  }),
  entry({
    code: "network.timeout",
    domain: ErrorDomain.NETWORK,
    severity: ErrorSeverity.WARNING,
    message: "The request timed out",
    remediation: "Check the connection and retry with a smaller request.",
    retry: RetryPolicy.BACKOFF,
  }),
  entry({
    code: "network.unreachable",
    domain: ErrorDomain.NETWORK,
    severity: ErrorSeverity.ERROR,
    message: "The endpoint could not be reached",
    remediation: "Verify the address and that the service is running.",
    retry: RetryPolicy.BACKOFF,
  }),
  entry({
    code: "auth.denied",
    domain: ErrorDomain.AUTH,
    severity: ErrorSeverity.WARNING,
    message: "You are not allowed to perform this action",
    remediation: "Ask an administrator for the required capability.",
    retry: RetryPolicy.USER_ACTION,
  }),
  entry({
    code: "release.internal",
    domain: ErrorDomain.RELEASE,
    severity: ErrorSeverity.CRITICAL,
    message: "An internal release error occurred",
    remediation: "Retry once, then restart RedScribe and report the issue.",
  }),
  entry({
    code: "release.unknown",
    domain: ErrorDomain.RELEASE,
    severity: ErrorSeverity.ERROR,
    message: "An unexpected error occurred",
    remediation: "Retry the action; if it persists, restart RedScribe.",
  }),
  entry({
    code: "performance.budget_exceeded",
    domain: ErrorDomain.PERFORMANCE,
    severity: ErrorSeverity.WARNING,
    message: "The operation exceeded its performance budget",
    remediation: "Profile the operation and reduce ticks or allocations.",
  }),
  entry({
    code: "onboarding.invalid_tour",
    domain: ErrorDomain.ONBOARDING,
    severity: ErrorSeverity.WARNING,
    message: "The onboarding tour is malformed",
    remediation: "Ensure every step has a unique id, anchor, title and body.",
  }),
  entry({
    code: "onboarding.step_missing",
    domain: ErrorDomain.ONBOARDING,
    severity: ErrorSeverity.WARNING,
    message: "The requested tour step does not exist",
    remediation: "Restart the tour and follow its steps in order.",
    retry: RetryPolicy.USER_ACTION,
  }),
  entry({
    code: "surfaces.duplicate_surface",
    domain: ErrorDomain.SURFACES,
    severity: ErrorSeverity.WARNING,
    message: "The surface already has an empty state",
    remediation: "Replace the existing entry instead of adding another.",
  }),
  entry({
    code: "notes.invalid_version",
    domain: ErrorDomain.NOTES,
    severity: ErrorSeverity.ERROR,
    message: "The release version is not a semantic version",
    remediation: "Use a version such as 6.0.0 or 6.1.0-rc.1.",
  }),
  entry({
    code: "notes.insecure_link",
    domain: ErrorDomain.NOTES,
    severity: ErrorSeverity.ERROR,
    message: "Release notes may only link to secure URLs",
    remediation: "Use an https:// link with a visible label.",
    retry: RetryPolicy.USER_ACTION,
  }),
  entry({
    code: "flags.invalid_definition",
    domain: ErrorDomain.FLAGS,
    severity: ErrorSeverity.ERROR,
    message: "The feature flag definition is invalid",
    remediation: "Check the key, rollout percentage and subject lists.",
  }),
  entry({
    code: "flags.unknown_flag",
    domain: ErrorDomain.FLAGS,
    severity: ErrorSeverity.WARNING,
    message: "The requested feature flag is not defined",
    remediation: "Choose a flag from the list or define it first.",
  }),
  entry({
    code: "render.failed",
    domain: ErrorDomain.RENDER,
    severity: ErrorSeverity.ERROR,
    message: "The view could not be rendered",
    remediation: "Reload the view; reduce the dataset if it persists.",
  }),
];

export function defaultErrorCatalog(): ErrorCatalog {
  return new ErrorCatalog(DEFAULT_ERRORS);
}

export function severityCounts(
  entries: readonly AppError[],
): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const entry of entries) {
    counts[entry.severity] = (counts[entry.severity] ?? 0) + 1;
  }
  return Object.fromEntries(
    Object.entries(counts).sort(([left], [right]) => left.localeCompare(right)),
  );
}

export function retryEntries(entries: readonly AppError[]): AppError[] {
  return entries.filter((entry) => isRetryable(entry));
}

export function errorStatusHint(error: AppError): number {
  switch (error.domain) {
    case ErrorDomain.VALIDATION:
      return 400;
    case ErrorDomain.STORAGE:
      return error.code === "storage.missing" ? 404 : 409;
    case ErrorDomain.NETWORK:
      return 502;
    case ErrorDomain.AUTH:
      return 403;
    case ErrorDomain.FLAGS:
    case ErrorDomain.NOTES:
    case ErrorDomain.ONBOARDING:
    case ErrorDomain.SURFACES:
    case ErrorDomain.PERFORMANCE:
      return 422;
    default:
      return 500;
  }
}

export function domainOfError(error: AppError): ErrorDomain {
  return error.domain || domainOfCode(error.code);
}

export function isAppError(value: unknown): value is AppError {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as Record<string, unknown>;
  return (
    typeof candidate.code === "string" && typeof candidate.message === "string"
  );
}
