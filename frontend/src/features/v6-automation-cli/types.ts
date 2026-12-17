/**
 * Wire types shared with the v6 automation CLI backend.
 *
 * The Python package `redscribe.v6.automation_cli` is the source of truth:
 * command specifications, invocations, macro definitions and dispatch results
 * are exchanged as plain JSON. This module mirrors those shapes, decodes them
 * defensively, and provides the pure helpers the UI and node:test suites use.
 */

export const API_VERSION = "6.0" as const;

export const FlagType = {
  STRING: "string",
  INTEGER: "integer",
  BOOLEAN: "boolean",
  CHOICE: "choice",
} as const;
export type FlagType = (typeof FlagType)[keyof typeof FlagType];

export const TokenKind = {
  WORD: "word",
  SEPARATOR: "separator",
} as const;
export type TokenKind = (typeof TokenKind)[keyof typeof TokenKind];

export const OutputFormat = {
  TABLE: "table",
  JSON: "json",
  CSV: "csv",
  MARKDOWN: "markdown",
  PLAIN: "plain",
} as const;
export type OutputFormat = (typeof OutputFormat)[keyof typeof OutputFormat];

export const OUTPUT_FORMATS: readonly OutputFormat[] = [
  OutputFormat.TABLE,
  OutputFormat.JSON,
  OutputFormat.CSV,
  OutputFormat.MARKDOWN,
  OutputFormat.PLAIN,
];

export const CompletionKind = {
  COMMAND: "command",
  FLAG: "flag",
  CHOICE: "choice",
  POSITIONAL: "positional",
} as const;
export type CompletionKind =
  (typeof CompletionKind)[keyof typeof CompletionKind];

export const DispatchStatus = {
  OK: "ok",
  ERROR: "error",
} as const;
export type DispatchStatus =
  (typeof DispatchStatus)[keyof typeof DispatchStatus];

export const Alignment = {
  LEFT: "left",
  RIGHT: "right",
  CENTER: "center",
} as const;
export type Alignment = (typeof Alignment)[keyof typeof Alignment];

export const MAX_TABLE_ROWS = 1000;
export const MAX_TABLE_COLUMNS = 24;
export const MAX_COMPLETIONS = 24;

export interface ValidationIssue {
  readonly code: string;
  readonly message: string;
  readonly path: string;
}

export interface FlagSpec {
  readonly name: string;
  readonly type: FlagType;
  readonly short: string;
  readonly summary: string;
  readonly required: boolean;
  readonly default: unknown;
  readonly choices: readonly string[];
  readonly repeatable: boolean;
  readonly metavar: string;
  readonly hidden: boolean;
}

export interface PositionalSpec {
  readonly name: string;
  readonly summary: string;
  readonly required: boolean;
  readonly variadic: boolean;
  readonly type: FlagType;
  readonly choices: readonly string[];
  readonly default: string;
}

export interface ExampleSpec {
  readonly argv: string;
  readonly summary: string;
}

export interface CommandSpec {
  readonly name: string;
  readonly summary: string;
  readonly category: string;
  readonly aliases: readonly string[];
  readonly positionals: readonly PositionalSpec[];
  readonly flags: readonly FlagSpec[];
  readonly examples: readonly ExampleSpec[];
  readonly hidden: boolean;
  readonly usage: string;
}

export interface Token {
  readonly kind: TokenKind;
  readonly value: string;
  readonly raw: string;
  readonly position: number;
  readonly quoted: boolean;
}

export interface FlagValue {
  readonly name: string;
  readonly value: unknown;
}

export interface Invocation {
  readonly command: string;
  readonly positionals: readonly string[];
  readonly flags: Readonly<Record<string, unknown>>;
  readonly source: string;
}

export interface ParseResult {
  readonly ok: boolean;
  readonly invocation: Invocation | null;
  readonly issues: readonly ValidationIssue[];
  readonly tokens: readonly Token[];
}

export interface MacroVariable {
  readonly name: string;
  readonly default: string | null;
  readonly summary: string;
}

export interface MacroDefinition {
  readonly name: string;
  readonly summary: string;
  readonly steps: readonly string[];
  readonly variables: readonly MacroVariable[];
}

export interface MacroExpansion {
  readonly macro: string;
  readonly ok: boolean;
  readonly invocations: readonly Invocation[];
  readonly issues: readonly ValidationIssue[];
}

export interface DispatchResult {
  readonly sequence: number;
  readonly command: string;
  readonly status: DispatchStatus;
  readonly dryRun: boolean;
  readonly ok: boolean;
  readonly payload: Readonly<Record<string, unknown>>;
  readonly issues: readonly ValidationIssue[];
}

export interface Completion {
  readonly kind: CompletionKind;
  readonly value: string;
  readonly label: string;
  readonly detail: string;
}

export interface HelpSection {
  readonly title: string;
  readonly lines: readonly string[];
}

export interface HelpPage {
  readonly title: string;
  readonly usage: string;
  readonly sections: readonly HelpSection[];
}

export interface ApiMeta {
  readonly requestId: string;
  readonly version: string;
  readonly page: number;
  readonly perPage: number;
  readonly total: number;
  readonly etag: string;
}

export interface ApiEnvelope<T> {
  readonly data: T;
  readonly meta: ApiMeta;
}

export interface ApiErrorBody {
  readonly code: string;
  readonly message: string;
  readonly details: Readonly<Record<string, unknown>>;
  readonly issues: readonly ValidationIssue[];
}

export interface ApiReply {
  readonly status: number;
  readonly body: Readonly<Record<string, unknown>>;
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function readString(
  record: Record<string, unknown>,
  key: string,
  fallback = "",
): string {
  const value = record[key];
  return typeof value === "string" ? value : fallback;
}

export function readNumber(
  record: Record<string, unknown>,
  key: string,
  fallback = 0,
): number {
  const value = record[key];
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

export function readBoolean(
  record: Record<string, unknown>,
  key: string,
  fallback = false,
): boolean {
  const value = record[key];
  return typeof value === "boolean" ? value : fallback;
}

export function readArray(
  record: Record<string, unknown>,
  key: string,
): readonly unknown[] {
  const value = record[key];
  return Array.isArray(value) ? value : [];
}

export function readStringArray(
  record: Record<string, unknown>,
  key: string,
): readonly string[] {
  return readArray(record, key).filter(
    (entry): entry is string => typeof entry === "string",
  );
}

export function parseFlagType(value: unknown): FlagType {
  const found = Object.values(FlagType).find((entry) => entry === value);
  return found ?? FlagType.STRING;
}

export function isOutputFormat(value: unknown): value is OutputFormat {
  return OUTPUT_FORMATS.some((entry) => entry === value);
}

export function validationIssueFromWire(raw: unknown): ValidationIssue {
  const record = isRecord(raw) ? raw : {};
  return {
    code: readString(record, "code", "invalid"),
    message: readString(record, "message", "Invalid value"),
    path: readString(record, "path"),
  };
}

export function flagSpecFromWire(raw: unknown): FlagSpec {
  const record = isRecord(raw) ? raw : {};
  return {
    name: readString(record, "name"),
    type: parseFlagType(record["type"]),
    short: readString(record, "short"),
    summary: readString(record, "summary"),
    required: readBoolean(record, "required"),
    default: record["default"] ?? null,
    choices: readStringArray(record, "choices"),
    repeatable: readBoolean(record, "repeatable"),
    metavar: readString(record, "metavar"),
    hidden: readBoolean(record, "hidden"),
  };
}

export function positionalSpecFromWire(raw: unknown): PositionalSpec {
  const record = isRecord(raw) ? raw : {};
  return {
    name: readString(record, "name"),
    summary: readString(record, "summary"),
    required: readBoolean(record, "required", true),
    variadic: readBoolean(record, "variadic"),
    type: parseFlagType(record["type"]),
    choices: readStringArray(record, "choices"),
    default: readString(record, "default"),
  };
}

export function exampleSpecFromWire(raw: unknown): ExampleSpec {
  const record = isRecord(raw) ? raw : {};
  return {
    argv: readString(record, "argv"),
    summary: readString(record, "summary"),
  };
}

export function commandSpecFromWire(raw: unknown): CommandSpec {
  const record = isRecord(raw) ? raw : {};
  const spec: CommandSpec = {
    name: readString(record, "name"),
    summary: readString(record, "summary"),
    category: readString(record, "category", "general"),
    aliases: readStringArray(record, "aliases"),
    positionals: readArray(record, "positionals").map(positionalSpecFromWire),
    flags: readArray(record, "flags").map(flagSpecFromWire),
    examples: readArray(record, "examples").map(exampleSpecFromWire),
    hidden: readBoolean(record, "hidden"),
    usage: readString(record, "usage"),
  };
  return { ...spec, usage: spec.usage || usageLine(spec) };
}

export function invocationFromWire(raw: unknown): Invocation | null {
  if (raw === null || raw === undefined) return null;
  const record = isRecord(raw) ? raw : {};
  const flags = isRecord(record["flags"]) ? record["flags"] : {};
  return {
    command: readString(record, "command"),
    positionals: readStringArray(record, "positionals"),
    flags: flags as Readonly<Record<string, unknown>>,
    source: readString(record, "source"),
  };
}

export function parseResultFromWire(raw: unknown): ParseResult {
  const record = isRecord(raw) ? raw : {};
  return {
    ok: readBoolean(record, "ok"),
    invocation: invocationFromWire(record["invocation"]),
    issues: readArray(record, "issues").map(validationIssueFromWire),
    tokens: readArray(record, "tokens").map(tokenFromWire),
  };
}

export function tokenFromWire(raw: unknown): Token {
  const record = isRecord(raw) ? raw : {};
  const kind =
    record["kind"] === TokenKind.SEPARATOR
      ? TokenKind.SEPARATOR
      : TokenKind.WORD;
  return {
    kind,
    value: readString(record, "value"),
    raw: readString(record, "raw"),
    position: readNumber(record, "position"),
    quoted: readBoolean(record, "quoted"),
  };
}

export function macroDefinitionFromWire(raw: unknown): MacroDefinition {
  const record = isRecord(raw) ? raw : {};
  return {
    name: readString(record, "name"),
    summary: readString(record, "summary"),
    steps: readStringArray(record, "steps"),
    variables: readArray(record, "variables").map(macroVariableFromWire),
  };
}

export function macroVariableFromWire(raw: unknown): MacroVariable {
  const record = isRecord(raw) ? raw : {};
  const fallback = record["default"];
  return {
    name: readString(record, "name"),
    default: typeof fallback === "string" ? fallback : null,
    summary: readString(record, "summary"),
  };
}

export function dispatchResultFromWire(raw: unknown): DispatchResult {
  const record = isRecord(raw) ? raw : {};
  const status =
    record["status"] === DispatchStatus.ERROR
      ? DispatchStatus.ERROR
      : DispatchStatus.OK;
  const payload = isRecord(record["payload"]) ? record["payload"] : {};
  return {
    sequence: readNumber(record, "sequence"),
    command: readString(record, "command"),
    status,
    dryRun: readBoolean(record, "dry_run"),
    ok: readBoolean(record, "ok"),
    payload,
    issues: readArray(record, "issues").map(validationIssueFromWire),
  };
}

export function completionFromWire(raw: unknown): Completion {
  const record = isRecord(raw) ? raw : {};
  const kindValue = record["kind"];
  const kind =
    Object.values(CompletionKind).find((entry) => entry === kindValue) ??
    CompletionKind.COMMAND;
  return {
    kind,
    value: readString(record, "value"),
    label: readString(record, "label"),
    detail: readString(record, "detail"),
  };
}

export function helpPageFromWire(raw: unknown): HelpPage {
  const record = isRecord(raw) ? raw : {};
  return {
    title: readString(record, "title"),
    usage: readString(record, "usage"),
    sections: readArray(record, "sections").map((entry) => {
      const section = isRecord(entry) ? entry : {};
      return {
        title: readString(section, "title"),
        lines: readStringArray(section, "lines"),
      };
    }),
  };
}

export function apiMetaFromWire(raw: unknown): ApiMeta {
  const record = isRecord(raw) ? raw : {};
  return {
    requestId: readString(record, "request_id"),
    version: readString(record, "version", API_VERSION),
    page: readNumber(record, "page", 1),
    perPage: readNumber(record, "per_page", 50),
    total: readNumber(record, "total"),
    etag: readString(record, "etag"),
  };
}

export function apiReplyFromWire(raw: unknown): ApiReply {
  const record = isRecord(raw) ? raw : {};
  const body = isRecord(record["body"]) ? record["body"] : {};
  return { status: readNumber(record, "status", 500), body };
}

export function isApiSuccess(reply: ApiReply): boolean {
  return reply.status >= 200 && reply.status < 300;
}

export function apiErrorFromReply(reply: ApiReply): ApiErrorBody | null {
  const error = reply.body["error"];
  if (!isRecord(error)) return null;
  return {
    code: readString(error, "code", "error"),
    message: readString(error, "message", "Request failed"),
    details: isRecord(error["details"]) ? error["details"] : {},
    issues: readArray(error, "issues").map(validationIssueFromWire),
  };
}

export function apiDataFromReply<T>(
  reply: ApiReply,
  decode: (raw: unknown) => T,
): T {
  return decode(reply.body["data"]);
}

export function canonicalJson(value: unknown): string {
  if (value === null || typeof value !== "object") {
    return JSON.stringify(value) ?? "null";
  }
  if (Array.isArray(value)) {
    return `[${value.map(canonicalJson).join(",")}]`;
  }
  const record = value as Record<string, unknown>;
  const keys = Object.keys(record).sort();
  const entries = keys
    .filter((key) => record[key] !== undefined)
    .map((key) => `${JSON.stringify(key)}:${canonicalJson(record[key])}`);
  return `{${entries.join(",")}}`;
}

export function formatIssue(issue: ValidationIssue): string {
  const path = issue.path ? ` (${issue.path})` : "";
  return `${issue.code}: ${issue.message}${path}`;
}

export function firstIssue(
  issues: readonly ValidationIssue[],
): ValidationIssue | null {
  return issues.length > 0 ? issues[0] : null;
}

export function commandSearchText(spec: CommandSpec): string {
  return [spec.name, ...spec.aliases, spec.summary, spec.category]
    .join(" ")
    .toLowerCase();
}

export function flagLabel(flag: FlagSpec): string {
  const forms = flag.short
    ? `-${flag.short}, --${flag.name}`
    : `--${flag.name}`;
  return flag.type === FlagType.BOOLEAN
    ? forms
    : `${forms} ${flagTypeLabel(flag)}`;
}

export function flagTypeLabel(flag: FlagSpec): string {
  if (flag.metavar) return flag.metavar;
  if (flag.type === FlagType.CHOICE) return flag.choices.join("|");
  return flag.type.toUpperCase();
}

export function usageLine(spec: CommandSpec, prog = "redscribe"): string {
  const parts = [prog, spec.name];
  if (spec.flags.length > 0) parts.push("[options]");
  for (const positional of spec.positionals) {
    const name = positional.choices.length
      ? positional.choices.join("|")
      : positional.name.toUpperCase();
    if (positional.variadic) parts.push(`[${name}...]`);
    else if (positional.required) parts.push(`<${name}>`);
    else parts.push(`[${name}]`);
  }
  return parts.join(" ");
}

export function renderFlagValue(value: unknown): string {
  if (Array.isArray(value))
    return value.map((entry) => String(entry)).join(", ");
  if (value === null || value === undefined) return "";
  if (typeof value === "boolean") return value ? "true" : "false";
  return String(value);
}

export function truncateText(text: string, limit: number): string {
  if (limit <= 0) return "";
  if (text.length <= limit) return text;
  return `${text.slice(0, Math.max(0, limit - 1))}\u2026`;
}

export function clampLimit(
  value: unknown,
  minimum: number,
  maximum: number,
  fallback: number,
): number {
  if (typeof value !== "number" || !Number.isFinite(value)) return fallback;
  return Math.min(maximum, Math.max(minimum, Math.trunc(value)));
}

export function titleCase(text: string): string {
  return text
    .split(/[\s_-]+/)
    .filter(Boolean)
    .map((word) => word[0].toUpperCase() + word.slice(1).toLowerCase())
    .join(" ");
}
