/**
 * Shared contracts for the v6 command center.
 *
 * The module mirrors the Python package: closed string unions for every enum,
 * readonly interfaces for the wire models, and pure helpers for validation,
 * canonical JSON and deterministic checksums. Nothing here touches the DOM.
 */

export const API_VERSION = "6.0";

export const MAX_COMMAND_ID = 96;
export const MAX_TITLE_LENGTH = 160;
export const MAX_CATEGORY_LENGTH = 48;
export const MAX_DESCRIPTION_LENGTH = 512;
export const MAX_KEYWORDS = 12;
export const MAX_BINDINGS = 8;
export const MAX_CHORD_STROKES = 4;
export const MAX_ARGUMENTS = 16;
export const MAX_MACRO_STEPS = 32;
export const MAX_HISTORY = 200;
export const MAX_WHEN_LENGTH = 256;
export const DEFAULT_LIMIT = 20;

export const Platform = {
  MAC: "mac",
  WINDOWS: "windows",
  LINUX: "linux",
} as const;
export type Platform = (typeof Platform)[keyof typeof Platform];

export const MatchKind = {
  EXACT: "exact",
  PREFIX: "prefix",
  SUBSTRING: "substring",
  KEYWORD: "keyword",
  ACRONYM: "acronym",
  RECENT: "recent",
  NONE: "none",
} as const;
export type MatchKind = (typeof MatchKind)[keyof typeof MatchKind];

export const ArgumentKind = {
  STRING: "string",
  NUMBER: "number",
  BOOLEAN: "boolean",
  CHOICE: "choice",
  ENTITY: "entity",
} as const;
export type ArgumentKind = (typeof ArgumentKind)[keyof typeof ArgumentKind];

export const InvocationStatus = {
  OK: "ok",
  FAILED: "failed",
  DENIED: "denied",
  CANCELLED: "cancelled",
} as const;
export type InvocationStatus =
  (typeof InvocationStatus)[keyof typeof InvocationStatus];

export const HandlerKind = {
  SERVICE: "service",
  ROUTE: "route",
  MACRO: "macro",
  EXTERNAL: "external",
  NOOP: "noop",
} as const;
export type HandlerKind = (typeof HandlerKind)[keyof typeof HandlerKind];

export const PLATFORMS: readonly Platform[] = Object.values(Platform);
export const MATCH_KINDS: readonly MatchKind[] = Object.values(MatchKind);
export const ARGUMENT_KINDS: readonly ArgumentKind[] =
  Object.values(ArgumentKind);
export const INVOCATION_STATUSES: readonly InvocationStatus[] =
  Object.values(InvocationStatus);

const COMMAND_ID_PATTERN = /^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$/;
const CATEGORY_PATTERN = /^[A-Za-z][A-Za-z0-9 _-]*$/;
const ARGUMENT_PATTERN = /^[a-z][a-z0-9_]*$/;
const KEYWORD_PATTERN = /^[a-z0-9][a-z0-9 _.-]*$/;

export interface KeyStroke {
  readonly key: string;
  readonly modifiers: readonly string[];
}

export interface KeyChord {
  readonly strokes: readonly KeyStroke[];
}

export interface CommandArgument {
  readonly name: string;
  readonly kind: ArgumentKind;
  readonly required: boolean;
  readonly defaultValue: unknown;
  readonly choices: readonly string[];
  readonly description: string;
}

export interface HandlerDescriptor {
  readonly kind: HandlerKind;
  readonly target: string;
  readonly payload: Readonly<Record<string, unknown>>;
}

export interface CommandDefinition {
  readonly id: string;
  readonly title: string;
  readonly category: string;
  readonly keywords: readonly string[];
  readonly bindings: readonly KeyChord[];
  readonly when: string;
  readonly enabled: boolean;
  readonly handler: HandlerDescriptor;
  readonly arguments: readonly CommandArgument[];
  readonly description: string;
  readonly hidden: boolean;
  readonly priority: number;
}

export interface MacroStep {
  readonly commandId: string;
  readonly arguments: Readonly<Record<string, string>>;
  readonly label: string;
}

export interface MacroDefinition {
  readonly name: string;
  readonly title: string;
  readonly steps: readonly MacroStep[];
  readonly description: string;
  readonly inputs: readonly string[];
}

export interface ResolvedStep {
  readonly step: number;
  readonly commandId: string;
  readonly arguments: Readonly<Record<string, string>>;
  readonly label: string;
}

export interface InvocationRecord {
  readonly sequence: number;
  readonly commandId: string;
  readonly arguments: Readonly<Record<string, unknown>>;
  readonly status: InvocationStatus;
  readonly source: string;
  readonly macro: string;
}

export interface InvocationOutcome {
  readonly commandId: string;
  readonly status: InvocationStatus;
  readonly handler: HandlerDescriptor;
  readonly arguments: Readonly<Record<string, unknown>>;
  readonly sequence: number;
  readonly macroSteps: readonly ResolvedStep[];
  readonly reason: string;
}

export interface SearchMatch {
  readonly commandId: string;
  readonly title: string;
  readonly score: number;
  readonly kinds: readonly MatchKind[];
}

export interface BindingConflict {
  readonly binding: string;
  readonly commandIds: readonly string[];
  readonly whens: readonly string[];
  readonly platform: Platform;
  readonly definite: boolean;
  readonly severity: "error" | "warning";
}

export interface ShortcutEntry {
  readonly commandId: string;
  readonly title: string;
  readonly category: string;
  readonly binding: string;
  readonly when: string;
  readonly description: string;
  readonly enabled: boolean;
}

export interface ShortcutGroup {
  readonly category: string;
  readonly entries: readonly ShortcutEntry[];
}

export interface PaletteItem {
  readonly commandId: string;
  readonly title: string;
  readonly category: string;
  readonly binding: string;
  readonly when: string;
  readonly enabled: boolean;
  readonly score: number;
  readonly kinds: readonly MatchKind[];
}

export interface PaletteGroup {
  readonly category: string;
  readonly items: readonly PaletteItem[];
}

export interface PaletteResult {
  readonly query: string;
  readonly platform: Platform;
  readonly matches: readonly SearchMatch[];
  readonly groups: readonly PaletteGroup[];
  readonly total: number;
}

export interface ValidationIssue {
  readonly code: string;
  readonly message: string;
  readonly path: string;
}

export interface ApiMeta {
  readonly requestId: string;
  readonly page: number;
  readonly perPage: number;
  readonly total: number;
  readonly etag: string;
  readonly version: string;
}

export interface ApiEnvelope<T> {
  readonly data: T;
  readonly meta: ApiMeta;
}

export interface ApiErrorBody {
  readonly code: string;
  readonly message: string;
  readonly details: Readonly<Record<string, unknown>>;
}

export interface ApiFailure {
  readonly error: ApiErrorBody;
}

export type JsonValue =
  | string
  | number
  | boolean
  | null
  | JsonValue[]
  | { [key: string]: JsonValue };

export function isPlatform(value: unknown): value is Platform {
  return (
    typeof value === "string" &&
    (PLATFORMS as readonly string[]).includes(value)
  );
}

export function parsePlatform(value: unknown): Platform {
  const text = typeof value === "string" ? value.trim().toLowerCase() : "";
  const aliases: Record<string, Platform> = {
    mac: Platform.MAC,
    macos: Platform.MAC,
    darwin: Platform.MAC,
    osx: Platform.MAC,
    windows: Platform.WINDOWS,
    win: Platform.WINDOWS,
    win32: Platform.WINDOWS,
    linux: Platform.LINUX,
    unix: Platform.LINUX,
  };
  const resolved = aliases[text];
  if (resolved === undefined) {
    throw new Error(`Unknown platform: ${String(value)}`);
  }
  return resolved;
}

export function isMatchKind(value: unknown): value is MatchKind {
  return (
    typeof value === "string" &&
    (MATCH_KINDS as readonly string[]).includes(value)
  );
}

export function isArgumentKind(value: unknown): value is ArgumentKind {
  return (
    typeof value === "string" &&
    (ARGUMENT_KINDS as readonly string[]).includes(value)
  );
}

export function isInvocationStatus(value: unknown): value is InvocationStatus {
  return (
    typeof value === "string" &&
    (INVOCATION_STATUSES as readonly string[]).includes(value)
  );
}

export function isCommandId(value: unknown): value is string {
  return typeof value === "string" && COMMAND_ID_PATTERN.test(value);
}

export function requireCommandId(value: unknown, label = "command id"): string {
  if (!isCommandId(value)) {
    throw new Error(`Invalid ${label}: ${String(value)}`);
  }
  return value;
}

export function normalizeKeyword(raw: string): string {
  const text = raw.trim().toLowerCase().split(/\s+/).join(" ");
  if (text.length === 0 || !KEYWORD_PATTERN.test(text)) {
    throw new Error(`Invalid keyword: ${raw}`);
  }
  return text;
}

export function normalizeKeywords(values: readonly string[]): string[] {
  const normalized = values.map((value) => normalizeKeyword(value));
  if (new Set(normalized).size !== normalized.length) {
    throw new Error("Command keywords must be unique");
  }
  if (normalized.length > MAX_KEYWORDS) {
    throw new Error(`Command supports at most ${MAX_KEYWORDS} keywords`);
  }
  return normalized;
}

export function isCategory(value: unknown): value is string {
  if (typeof value !== "string") return false;
  const text = value.trim();
  return (
    text.length > 0 &&
    text.length <= MAX_CATEGORY_LENGTH &&
    CATEGORY_PATTERN.test(text)
  );
}

export function makeArgument(
  name: string,
  overrides: Partial<Omit<CommandArgument, "name">> = {},
): CommandArgument {
  if (!ARGUMENT_PATTERN.test(name)) {
    throw new Error(`Invalid argument name: ${name}`);
  }
  const kind = overrides.kind ?? ArgumentKind.STRING;
  if (!isArgumentKind(kind)) {
    throw new Error(`Unknown argument kind: ${String(kind)}`);
  }
  const choices = [...(overrides.choices ?? [])];
  if (new Set(choices).size !== choices.length) {
    throw new Error("Argument choices must be unique");
  }
  if (kind === ArgumentKind.CHOICE && choices.length === 0) {
    throw new Error("Choice arguments require choices");
  }
  if (kind !== ArgumentKind.CHOICE && choices.length > 0) {
    throw new Error("Only choice arguments may declare choices");
  }
  const required = overrides.required ?? false;
  const defaultValue = overrides.defaultValue ?? null;
  if (required && defaultValue !== null) {
    throw new Error("Required arguments cannot have a default");
  }
  const argument: CommandArgument = {
    name,
    kind,
    required,
    defaultValue,
    choices,
    description: overrides.description ?? "",
  };
  if (defaultValue !== null) {
    coerceArgumentValue(argument, defaultValue);
  }
  return argument;
}

export function coerceArgumentValue(
  argument: CommandArgument,
  raw: unknown,
): unknown {
  if (raw === null || raw === undefined) {
    if (argument.required) {
      throw new Error(`Argument ${argument.name} is required`);
    }
    return argument.defaultValue;
  }
  switch (argument.kind) {
    case ArgumentKind.STRING:
      if (typeof raw !== "string") {
        throw new Error(`Argument ${argument.name} must be a string`);
      }
      return raw;
    case ArgumentKind.NUMBER:
      if (typeof raw !== "number" || !Number.isFinite(raw)) {
        throw new Error(`Argument ${argument.name} must be a number`);
      }
      return raw;
    case ArgumentKind.BOOLEAN:
      if (typeof raw === "boolean") return raw;
      if (
        typeof raw === "string" &&
        ["true", "false"].includes(raw.trim().toLowerCase())
      ) {
        return raw.trim().toLowerCase() === "true";
      }
      throw new Error(`Argument ${argument.name} must be a boolean`);
    case ArgumentKind.CHOICE:
      if (!argument.choices.includes(String(raw))) {
        throw new Error(
          `Argument ${argument.name} must be one of: ${argument.choices.join(", ")}`,
        );
      }
      return String(raw);
    case ArgumentKind.ENTITY:
      if (typeof raw !== "string" || !raw.includes(":")) {
        throw new Error(
          `Argument ${argument.name} must be a kind:value entity id`,
        );
      }
      return raw.trim();
  }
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
  return issue.path.length > 0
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
    const record = value as Record<string, unknown>;
    for (const key of Object.keys(record).sort()) {
      result[key] = jsonNormalize(record[key]);
    }
    return result;
  }
  if (value === undefined) {
    return null;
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

export function makeEnvelope<T>(
  data: T,
  overrides: Partial<ApiMeta> = {},
): ApiEnvelope<T> {
  return { data, meta: makeApiMeta(overrides) };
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

export function compareIds(left: string, right: string): number {
  return left < right ? -1 : left > right ? 1 : 0;
}

export function clampLimit(limit: number, maximum = MAX_HISTORY): number {
  if (!Number.isFinite(limit)) return DEFAULT_LIMIT;
  return Math.min(maximum, Math.max(1, Math.round(limit)));
}
