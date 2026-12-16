export const EVIDENCE_KINDS = [
  "png",
  "jpeg",
  "pdf",
  "elf",
  "pe",
  "zip",
  "gzip",
  "sqlite",
  "text",
  "unknown",
] as const;

export type EvidenceKind = (typeof EVIDENCE_KINDS)[number];

export const KIND_LABELS: Readonly<Record<EvidenceKind, string>> = {
  png: "PNG image",
  jpeg: "JPEG image",
  pdf: "PDF document",
  elf: "ELF executable",
  pe: "PE executable",
  zip: "ZIP archive",
  gzip: "GZIP stream",
  sqlite: "SQLite database",
  text: "Plain text",
  unknown: "Unknown binary",
};

export const KIND_MIME: Readonly<Record<EvidenceKind, string>> = {
  png: "image/png",
  jpeg: "image/jpeg",
  pdf: "application/pdf",
  elf: "application/x-elf",
  pe: "application/vnd.microsoft.portable-executable",
  zip: "application/zip",
  gzip: "application/gzip",
  sqlite: "application/vnd.sqlite3",
  text: "text/plain",
  unknown: "application/octet-stream",
};

export function isEvidenceKind(value: unknown): value is EvidenceKind {
  return (
    typeof value === "string" &&
    (EVIDENCE_KINDS as readonly string[]).includes(value)
  );
}

export function coerceKind(value: unknown): EvidenceKind {
  if (isEvidenceKind(value)) return value;
  if (typeof value === "string") {
    const normalized = value.trim().toLowerCase();
    if (isEvidenceKind(normalized)) return normalized;
  }
  return "unknown";
}

export function kindIsBinary(kind: EvidenceKind): boolean {
  return kind !== "text" && kind !== "unknown";
}

export const CUSTODY_ACTIONS = [
  "registered",
  "inspected",
  "hashed",
  "redacted",
  "bundled",
  "exported",
  "verified",
  "transferred",
  "sealed",
] as const;

export type CustodyAction = (typeof CUSTODY_ACTIONS)[number];

export const ACTION_LABELS: Readonly<Record<CustodyAction, string>> = {
  registered: "Evidence registered",
  inspected: "Inspected",
  hashed: "Digests computed",
  redacted: "Preview redacted",
  bundled: "Added to bundle",
  exported: "Exported",
  verified: "Integrity verified",
  transferred: "Custody transferred",
  sealed: "Sealed",
};

export function isCustodyAction(value: unknown): value is CustodyAction {
  return (
    typeof value === "string" &&
    (CUSTODY_ACTIONS as readonly string[]).includes(value)
  );
}

export function coerceCustodyAction(value: unknown): CustodyAction {
  if (isCustodyAction(value)) return value;
  if (typeof value === "string") {
    const normalized = value.trim().toLowerCase().replaceAll(" ", "_");
    if (isCustodyAction(normalized)) return normalized;
  }
  return "inspected";
}

export interface ValidationIssue {
  readonly code: string;
  readonly message: string;
  readonly path: string;
  readonly severity: "error" | "warning";
}

export interface HexRow {
  readonly offset: number;
  readonly bytes: readonly number[];
  readonly width: number;
}

export interface HexDump {
  readonly baseOffset: number;
  readonly width: number;
  readonly total: number;
  readonly rows: readonly HexRow[];
}

export interface StringHit {
  readonly offset: number;
  readonly text: string;
  readonly encoding: "ascii" | "utf8";
}

export interface EntropyWindow {
  readonly offset: number;
  readonly length: number;
  readonly entropy: number;
}

export interface EntropyReport {
  readonly size: number;
  readonly overall: number;
  readonly windowSize: number;
  readonly windows: readonly EntropyWindow[];
}

export interface DigestSet {
  readonly sha256: string;
  readonly size: number;
}

export interface SignatureMatch {
  readonly kind: EvidenceKind;
  readonly signature: string;
  readonly offset: number;
  readonly description: string;
}

export interface CustodyEvent {
  readonly sequence: number;
  readonly actor: string;
  readonly action: CustodyAction;
  readonly digest: string;
  readonly note: string;
  readonly previous: string;
  readonly chain: string;
}

export interface CustodyVerification {
  readonly ok: boolean;
  readonly checked: number;
  readonly brokenAt: number | null;
  readonly reason: string;
  readonly head: string;
}

export interface BundleItem {
  readonly name: string;
  readonly digest: string;
  readonly size: number;
  readonly kind: EvidenceKind;
}

export interface EvidenceBundle {
  readonly name: string;
  readonly items: readonly BundleItem[];
}

export interface ItemChange {
  readonly name: string;
  readonly before: BundleItem;
  readonly after: BundleItem;
  readonly fields: readonly string[];
}

export interface BundleDiff {
  readonly added: readonly BundleItem[];
  readonly removed: readonly BundleItem[];
  readonly changed: readonly ItemChange[];
}

export interface SecretRule {
  readonly name: string;
  readonly pattern: RegExp;
  readonly replacement: string;
}

export interface RedactionHit {
  readonly rule: string;
  readonly start: number;
  readonly end: number;
  readonly preview: string;
}

export interface InspectionResult {
  readonly name: string;
  readonly size: number;
  readonly kind: EvidenceKind;
  readonly signature: SignatureMatch;
  readonly digest: DigestSet;
  readonly entropy: EntropyReport;
  readonly strings: readonly StringHit[];
  readonly dump: HexDump;
  readonly preview: string;
  readonly redactions: readonly RedactionHit[];
}

export interface ApiMeta {
  readonly requestId: string;
  readonly route: string;
  readonly version: "v6";
}

export interface ApiErrorDetail {
  readonly code: string;
  readonly message: string;
  readonly details: readonly string[];
}

export interface ApiSuccess<T> {
  readonly data: T;
  readonly meta: ApiMeta;
}

export interface ApiFailure {
  readonly error: ApiErrorDetail;
  readonly meta: ApiMeta;
}

export type ApiResult<T> = ApiSuccess<T> | ApiFailure;

export type JsonRecord = Record<string, unknown>;

export const DEFAULT_ROW_WIDTH = 16;
export const MIN_ROW_WIDTH = 1;
export const MAX_ROW_WIDTH = 64;
export const DEFAULT_STRING_MIN = 4;
export const MIN_STRING_MIN = 2;
export const MAX_STRING_MIN = 128;
export const MAX_STRINGS = 4096;
export const DEFAULT_ENTROPY_WINDOW = 256;
export const MIN_ENTROPY_WINDOW = 16;
export const MAX_ENTROPY_WINDOW = 65536;
export const DEFAULT_PREVIEW = 256;
export const MAX_PREVIEW = 4096;
export const MAX_ACTOR_LENGTH = 120;
export const MAX_NOTE_LENGTH = 2000;
export const GENESIS_CHAIN = "0".repeat(64);
export const HEX_DIGEST_LENGTH = 64;

export function clamp(value: number, min: number, max: number): number {
  if (!Number.isFinite(value)) return min;
  return Math.min(max, Math.max(min, Math.trunc(value)));
}

export function isRecord(value: unknown): value is JsonRecord {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function readString(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

export function readNumber(value: unknown, fallback = 0): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

export function readArray(value: unknown): readonly unknown[] {
  return Array.isArray(value) ? value : [];
}

export function uniqueSorted(values: Iterable<string>): string[] {
  return [...new Set(values)].sort((left, right) => left.localeCompare(right));
}

export function utf8Bytes(text: string): Uint8Array {
  return new TextEncoder().encode(text);
}

export function utf8Text(bytes: Uint8Array): string {
  return new TextDecoder().decode(bytes);
}

export function toHex(bytes: Uint8Array, separator = ""): string {
  const parts: string[] = [];
  for (const value of bytes) {
    parts.push(value.toString(16).padStart(2, "0"));
  }
  return parts.join(separator);
}

export function fromHex(text: string): Uint8Array {
  let cleaned = text.trim().replaceAll(/[\s:,_-]/g, "");
  if (cleaned.toLowerCase().startsWith("0x")) cleaned = cleaned.slice(2);
  if (cleaned.length % 2 !== 0) {
    throw new Error("Hex input must have an even number of characters");
  }
  if (!/^[0-9a-fA-F]*$/.test(cleaned)) {
    throw new Error("Hex input contains non-hexadecimal characters");
  }
  const bytes = new Uint8Array(cleaned.length / 2);
  for (let index = 0; index < bytes.length; index += 1) {
    bytes[index] = Number.parseInt(cleaned.slice(index * 2, index * 2 + 2), 16);
  }
  return bytes;
}

export function parseOffset(text: string): number | null {
  const trimmed = text.trim().toLowerCase();
  if (!trimmed) return null;
  const value = /^0x[0-9a-f]+$/.test(trimmed)
    ? Number.parseInt(trimmed.slice(2), 16)
    : /^[0-9]+$/.test(trimmed)
      ? Number.parseInt(trimmed, 10)
      : Number.NaN;
  return Number.isFinite(value) && value >= 0 ? value : null;
}

export function formatOffset(offset: number, pad = 8): string {
  const safe = Math.max(0, Math.trunc(offset));
  return safe.toString(16).padStart(pad, "0");
}

export function formatSize(size: number): string {
  const value = Math.max(0, size);
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KiB`;
  return `${(value / (1024 * 1024)).toFixed(1)} MiB`;
}

export function shortDigest(digest: string, length = 12): string {
  return digest.slice(0, clamp(length, 1, digest.length));
}

export function canonicalJson(value: unknown): string {
  return JSON.stringify(renderJson(value));
}

function renderJson(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(renderJson);
  if (isRecord(value)) {
    const rendered: Record<string, unknown> = {};
    for (const key of Object.keys(value).sort()) {
      rendered[key] = renderJson(value[key]);
    }
    return rendered;
  }
  return value;
}

export function countBy<T, K extends string>(
  values: readonly T[],
  key: (value: T) => K,
): Record<K, number> {
  const counts = {} as Record<K, number>;
  for (const value of values) {
    const label = key(value);
    counts[label] = (counts[label] ?? 0) + 1;
  }
  return counts;
}

export function bytesEqual(left: Uint8Array, right: Uint8Array): boolean {
  if (left.length !== right.length) return false;
  for (let index = 0; index < left.length; index += 1) {
    if (left[index] !== right[index]) return false;
  }
  return true;
}
