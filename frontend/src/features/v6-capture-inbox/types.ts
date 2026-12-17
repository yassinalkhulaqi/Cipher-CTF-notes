/**
 * Shared vocabulary for the v6 capture inbox frontend.
 *
 * The TypeScript models mirror the Python dataclasses in
 * `redscribe.v6.capture_inbox`: the same kind/state/action names, the same
 * score-based confidence, and the same canonical JSON used for fingerprints
 * and draft checksums. Everything here is immutable data plus pure helpers so
 * node:test can exercise it without React.
 */

export const CaptureKind = {
  URL: "url",
  FLAG: "flag",
  HASH: "hash",
  IP: "ip",
  CODE: "code",
  CREDENTIAL: "credential",
  NOTE: "note",
} as const;
export type CaptureKind = (typeof CaptureKind)[keyof typeof CaptureKind];

export const HashAlgorithm = {
  MD5: "md5",
  SHA1: "sha1",
  SHA256: "sha256",
} as const;
export type HashAlgorithm = (typeof HashAlgorithm)[keyof typeof HashAlgorithm];

export const IpScope = {
  LOOPBACK: "loopback",
  PRIVATE: "private",
  LINK_LOCAL: "link-local",
  MULTICAST: "multicast",
  RESERVED: "reserved",
  PUBLIC: "public",
} as const;
export type IpScope = (typeof IpScope)[keyof typeof IpScope];

export const TriageState = {
  NEW: "new",
  ACCEPTED: "accepted",
  CONVERTED: "converted",
  REJECTED: "rejected",
  SNOOZED: "snoozed",
} as const;
export type TriageState = (typeof TriageState)[keyof typeof TriageState];

export const TriageAction = {
  ACCEPT: "accept",
  REJECT: "reject",
  SNOOZE: "snooze",
  WAKE: "wake",
  CONVERT: "convert",
  REOPEN: "reopen",
} as const;
export type TriageAction = (typeof TriageAction)[keyof typeof TriageAction];

export const AuditAction = {
  CAPTURED: "captured",
  DUPLICATE: "duplicate",
  TRIAGED: "triaged",
  CONVERTED: "converted",
  BATCH: "batch",
  TEMPLATE_REGISTERED: "template_registered",
  RESTORED: "restored",
  CLEARED: "cleared",
} as const;
export type AuditAction = (typeof AuditAction)[keyof typeof AuditAction];

export const SortOrder = {
  RECENT: "recent",
  OLDEST: "oldest",
  KIND: "kind",
  STATE: "state",
} as const;
export type SortOrder = (typeof SortOrder)[keyof typeof SortOrder];

export const CAPTURE_KINDS: readonly CaptureKind[] = Object.values(CaptureKind);
export const TRIAGE_STATES: readonly TriageState[] = Object.values(TriageState);
export const TRIAGE_ACTIONS: readonly TriageAction[] =
  Object.values(TriageAction);
export const AUDIT_ACTIONS: readonly AuditAction[] = Object.values(AuditAction);
export const SORT_ORDERS: readonly SortOrder[] = Object.values(SortOrder);

export const API_VERSION = "6.0";
export const MAX_TEXT_LENGTH = 65536;
export const MAX_ITEM_TEXT = 8192;
export const MAX_TITLE_LENGTH = 256;
export const MAX_TAG_LENGTH = 64;
export const MAX_TAGS = 24;
export const MAX_REASON_LENGTH = 240;
export const MAX_FLAG_LENGTH = 256;
export const MAX_URL_LENGTH = 2048;
export const MAX_BATCH = 200;
export const DEFAULT_PAGE_SIZE = 50;
export const MAX_PAGE_SIZE = 200;
export const FINGERPRINT_LENGTH = 64;
export const SHORT_DIGEST_LENGTH = 12;
export const MAX_PREVIEW_LENGTH = 160;

export const KIND_LABELS: Readonly<Record<CaptureKind, string>> = {
  [CaptureKind.URL]: "URL",
  [CaptureKind.FLAG]: "Flag",
  [CaptureKind.HASH]: "Hash",
  [CaptureKind.IP]: "IP address",
  [CaptureKind.CODE]: "Code",
  [CaptureKind.CREDENTIAL]: "Credential",
  [CaptureKind.NOTE]: "Note",
};

export const KIND_PRIORITY: Readonly<Record<CaptureKind, number>> = {
  [CaptureKind.FLAG]: 10,
  [CaptureKind.URL]: 20,
  [CaptureKind.HASH]: 30,
  [CaptureKind.IP]: 40,
  [CaptureKind.CODE]: 50,
  [CaptureKind.CREDENTIAL]: 60,
  [CaptureKind.NOTE]: 90,
};

export const STATE_LABELS: Readonly<Record<TriageState, string>> = {
  [TriageState.NEW]: "New",
  [TriageState.ACCEPTED]: "Accepted",
  [TriageState.CONVERTED]: "Converted",
  [TriageState.REJECTED]: "Rejected",
  [TriageState.SNOOZED]: "Snoozed",
};

export const ACTION_LABELS: Readonly<Record<TriageAction, string>> = {
  [TriageAction.ACCEPT]: "Accept",
  [TriageAction.REJECT]: "Reject",
  [TriageAction.SNOOZE]: "Snooze",
  [TriageAction.WAKE]: "Wake",
  [TriageAction.CONVERT]: "Convert",
  [TriageAction.REOPEN]: "Reopen",
};

export const ACTION_SHORTCUTS: Readonly<Record<string, TriageAction>> = {
  a: TriageAction.ACCEPT,
  r: TriageAction.REJECT,
  s: TriageAction.SNOOZE,
  w: TriageAction.WAKE,
  c: TriageAction.CONVERT,
  o: TriageAction.REOPEN,
};

export const TERMINAL_STATES: readonly TriageState[] = [TriageState.CONVERTED];

const HASH_LENGTHS: Readonly<Record<HashAlgorithm, number>> = {
  [HashAlgorithm.MD5]: 32,
  [HashAlgorithm.SHA1]: 40,
  [HashAlgorithm.SHA256]: 64,
};

export interface Span {
  readonly start: number;
  readonly end: number;
}

export interface UrlParts {
  readonly raw: string;
  readonly scheme: string;
  readonly host: string;
  readonly port: number | null;
  readonly path: string;
  readonly query: string;
  readonly fragment: string;
}

export interface FlagToken {
  readonly raw: string;
  readonly prefix: string;
  readonly body: string;
  readonly valid: boolean;
  readonly issue: string;
}

export interface HashToken {
  readonly raw: string;
  readonly algorithm: HashAlgorithm;
  readonly value: string;
}

export interface IpToken {
  readonly raw: string;
  readonly address: string;
  readonly version: 4 | 6;
  readonly scope: IpScope;
}

export interface CodeSnippet {
  readonly raw: string;
  readonly language: string;
  readonly fenced: boolean;
  readonly closed: boolean;
  readonly lineCount: number;
}

export interface CredentialPair {
  readonly raw: string;
  readonly identity: string;
  readonly secret: string;
  readonly source: "pair" | "key-value";
}

export interface ShapeScore {
  readonly kind: CaptureKind;
  readonly score: number;
  readonly evidence: readonly string[];
}

export interface Classification {
  readonly kind: CaptureKind;
  readonly score: number;
  readonly evidence: readonly string[];
  readonly alternatives: readonly ShapeScore[];
}

export interface Candidate {
  readonly span: Span;
  readonly text: string;
  readonly classification: Classification;
  readonly metadata: Readonly<Record<string, string>>;
}

export interface CaptureItem {
  readonly id: string;
  readonly kind: CaptureKind;
  readonly text: string;
  readonly sequence: number;
  readonly score: number;
  readonly fingerprint: string;
  readonly state: TriageState;
  readonly source: string;
  readonly tags: readonly string[];
  readonly evidence: readonly string[];
  readonly metadata: Readonly<Record<string, string>>;
  readonly revision: number;
  readonly snoozeCount: number;
}

export interface IngestEntry {
  readonly kind: CaptureKind;
  readonly text: string;
  readonly fingerprint: string;
  readonly score: number;
  readonly itemId: string;
  readonly duplicateOf: string;
}

export interface CaptureResult {
  readonly entries: readonly IngestEntry[];
}

export interface DuplicateRecord {
  readonly sequence: number;
  readonly fingerprint: string;
  readonly kind: CaptureKind;
  readonly text: string;
  readonly originalId: string;
  readonly source: string;
}

export interface TransitionRule {
  readonly state: TriageState;
  readonly action: TriageAction;
  readonly target: TriageState;
  readonly reasonRequired: boolean;
}

export interface AuditEntry {
  readonly sequence: number;
  readonly action: AuditAction;
  readonly itemId: string;
  readonly fromState: TriageState | null;
  readonly toState: TriageState | null;
  readonly reason: string;
  readonly detail: Readonly<Record<string, string>>;
}

export interface TemplateSection {
  readonly label: string;
  readonly field: string;
  readonly required: boolean;
}

export interface NoteTemplate {
  readonly id: string;
  readonly name: string;
  readonly kind: CaptureKind | null;
  readonly title: string;
  readonly tags: readonly string[];
  readonly sections: readonly TemplateSection[];
  readonly description: string;
}

export interface NoteDraft {
  readonly title: string;
  readonly body: string;
  readonly tags: readonly string[];
  readonly kind: CaptureKind;
  readonly templateId: string;
  readonly checksum: string;
}

export interface ValidationIssue {
  readonly code: string;
  readonly message: string;
  readonly path: string;
}

export interface ExpansionResult {
  readonly draft: NoteDraft | null;
  readonly issues: readonly ValidationIssue[];
}

export interface TriageOutcome {
  readonly itemId: string;
  readonly action: TriageAction;
  readonly fromState: TriageState;
  readonly toState: TriageState;
  readonly ok: boolean;
  readonly code: string;
  readonly message: string;
  readonly reason: string;
  readonly draft: NoteDraft | null;
  readonly audit: AuditEntry | null;
}

export interface ApiMeta {
  readonly request_id: string;
  readonly page: number;
  readonly per_page: number;
  readonly total: number;
  readonly etag: string;
  readonly version: string;
}

export interface ApiEnvelope<T> {
  readonly data: T;
  readonly meta: ApiMeta;
}

export interface ApiErrorBody {
  readonly error: {
    readonly code: string;
    readonly message: string;
    readonly details: Readonly<Record<string, unknown>>;
  };
  readonly meta: ApiMeta;
}

export interface InboxStats {
  readonly total: number;
  readonly byState: Readonly<Record<string, number>>;
  readonly byKind: Readonly<Record<string, number>>;
  readonly duplicates: number;
  readonly auditHead: number;
  readonly fingerprints: number;
  readonly pending: number;
  readonly converted: number;
}

export interface ItemPage {
  readonly items: readonly CaptureItem[];
  readonly page: number;
  readonly perPage: number;
  readonly total: number;
}

export interface InboxFilters {
  readonly kind: CaptureKind | "all";
  readonly state: TriageState | "all";
  readonly sort: SortOrder;
  readonly query: string;
}

export const DEFAULT_FILTERS: InboxFilters = {
  kind: "all",
  state: "all",
  sort: SortOrder.RECENT,
  query: "",
};

export function isCaptureKind(value: unknown): value is CaptureKind {
  return (
    typeof value === "string" &&
    (CAPTURE_KINDS as readonly string[]).includes(value)
  );
}

export function parseKind(value: string): CaptureKind | null {
  const normalized = value.trim().toLowerCase();
  return isCaptureKind(normalized) ? normalized : null;
}

export function isTriageState(value: unknown): value is TriageState {
  return (
    typeof value === "string" &&
    (TRIAGE_STATES as readonly string[]).includes(value)
  );
}

export function isTriageAction(value: unknown): value is TriageAction {
  return (
    typeof value === "string" &&
    (TRIAGE_ACTIONS as readonly string[]).includes(value)
  );
}

export function hashLength(algorithm: HashAlgorithm): number {
  return HASH_LENGTHS[algorithm];
}

export function hashAlgorithmForLength(length: number): HashAlgorithm | null {
  for (const algorithm of Object.values(HashAlgorithm)) {
    if (HASH_LENGTHS[algorithm] === length) return algorithm;
  }
  return null;
}

export function isTerminalState(state: TriageState): boolean {
  return TERMINAL_STATES.includes(state);
}

export function confidenceOf(score: number): number {
  return Math.round(score) / 100;
}

export function clamp(value: number, low: number, high: number): number {
  return Math.min(high, Math.max(low, value));
}

export function truncateText(
  text: string,
  limit = 120,
  suffix = "...",
): string {
  if (limit < 1) throw new Error("Truncation limit must be positive");
  if (text.length <= limit) return text;
  if (limit <= suffix.length) return text.slice(0, limit);
  return text.slice(0, limit - suffix.length) + suffix;
}

export function collapseWhitespace(text: string): string {
  return text.split(/\s+/).filter(Boolean).join(" ");
}

export function normalizeNewlines(text: string): string {
  return text.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
}

export function countBy(values: readonly string[]): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const value of values) counts[value] = (counts[value] ?? 0) + 1;
  const sorted: Record<string, number> = {};
  for (const key of Object.keys(counts).sort()) sorted[key] = counts[key];
  return sorted;
}

export function dedupePreservingOrder(values: readonly string[]): string[] {
  return [...new Set(values)];
}

export function shortDigest(
  digest: string,
  length = SHORT_DIGEST_LENGTH,
): string {
  if (length < 1) throw new Error("Digest length must be positive");
  return digest.slice(0, length);
}

export function maskSecret(secret: string): string {
  if (!secret) return "";
  if (secret.length <= 4) return "*".repeat(secret.length);
  const keep = Math.min(8, secret.length - 2);
  return `${secret[0]}${"*".repeat(keep)}${secret[secret.length - 1]}`;
}

export function normalizeTag(raw: string): string | null {
  const tag = raw.trim().toLowerCase();
  if (!tag || tag.length > MAX_TAG_LENGTH) return null;
  if (!/^[a-z0-9][a-z0-9._:-]*$/.test(tag)) return null;
  return tag;
}

export function normalizeTags(values: readonly string[]): string[] {
  const tags = dedupePreservingOrder(
    values.map(normalizeTag).filter((tag): tag is string => tag !== null),
  );
  return tags.slice(0, MAX_TAGS);
}

function jsonString(text: string): string {
  return JSON.stringify(text).replace(
    /[\u007f-\uffff]/g,
    (character) =>
      `\\u${character.charCodeAt(0).toString(16).padStart(4, "0")}`,
  );
}

/**
 * Serialize a value with sorted keys and compact separators, mirroring
 * Python's `json.dumps(..., sort_keys=True, separators=(",", ":"))` with
 * `ensure_ascii=True`.
 */
export function canonicalJson(value: unknown): string {
  if (value === null || value === undefined) return "null";
  if (typeof value === "string") return jsonString(value);
  if (typeof value === "number") {
    if (!Number.isFinite(value))
      throw new Error("Cannot serialize non-finite number");
    return JSON.stringify(value);
  }
  if (typeof value === "boolean") return value ? "true" : "false";
  if (Array.isArray(value)) return `[${value.map(canonicalJson).join(",")}]`;
  if (typeof value === "object") {
    const entries = Object.entries(value as Record<string, unknown>)
      .filter(([, entry]) => entry !== undefined)
      .sort(([left], [right]) => (left < right ? -1 : left > right ? 1 : 0));
    return `{${entries
      .map(([key, entry]) => `${jsonString(key)}:${canonicalJson(entry)}`)
      .join(",")}}`;
  }
  throw new Error(`Unsupported canonical value: ${typeof value}`);
}

export function itemPreview(text: string, limit = 120): string {
  return truncateText(collapseWhitespace(text), limit);
}

export function displayText(item: CaptureItem): string {
  if (item.kind !== CaptureKind.CREDENTIAL) return item.text;
  const identity = item.metadata["identity"] ?? "";
  const masked = item.metadata["masked"] ?? "***";
  return identity ? `${identity}:${masked}` : masked;
}

export function itemIsOpen(item: CaptureItem): boolean {
  return (
    item.state !== TriageState.CONVERTED && item.state !== TriageState.REJECTED
  );
}
