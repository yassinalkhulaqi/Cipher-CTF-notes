/**
 * Shared contracts for the v6 search index console.
 *
 * The TypeScript model mirrors the Python package in
 * `src/redscribe/v6/search`: same field names in camelCase, same ranking
 * knobs, same facet vocabulary. Everything derived here is a pure function of
 * its input - no clock, no randomness - so the console can render identical
 * output for identical server replies.
 */

export const API_VERSION = "6.0";
export const SEARCH_SCHEMA = "search.v1";

export const DEFAULT_LIMIT = 20;
export const MAX_LIMIT = 100;
export const DEFAULT_SNIPPET_LENGTH = 160;
export const MAX_SNIPPET_LENGTH = 320;
export const MAX_SUGGESTIONS = 10;
export const MAX_QUERY_LENGTH = 512;
export const MAX_FACET_VALUES = 24;
export const PAGE_SIZE = 10;

export const FIELD_TITLE = "title";
export const FIELD_BODY = "body";
export const FIELD_TAGS = "tags";
export const RESERVED_FIELDS: readonly string[] = [
  FIELD_TITLE,
  FIELD_BODY,
  FIELD_TAGS,
];

export const FacetKind = {
  TAG: "tag",
  FIELD: "field",
} as const;
export type FacetKind = (typeof FacetKind)[keyof typeof FacetKind];

export const FACET_KINDS: readonly FacetKind[] = Object.values(FacetKind);

export const RankingMode = {
  BM25: "bm25",
  TFIDF: "tfidf",
} as const;
export type RankingMode = (typeof RankingMode)[keyof typeof RankingMode];

export const RANKING_MODES: readonly RankingMode[] = Object.values(RankingMode);

export const SearchStatus = {
  IDLE: "idle",
  LOADING: "loading",
  READY: "ready",
  ERROR: "error",
} as const;
export type SearchStatus = (typeof SearchStatus)[keyof typeof SearchStatus];

export const GroupBy = {
  NONE: "none",
  TAG: "tag",
  FIELD: "field",
} as const;
export type GroupBy = (typeof GroupBy)[keyof typeof GroupBy];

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

export interface ApiFailure {
  readonly error: {
    readonly code: string;
    readonly message: string;
    readonly details: Record<string, unknown>;
  };
  readonly meta: ApiMeta;
}

export interface HighlightSpan {
  readonly start: number;
  readonly end: number;
  readonly term: string;
}

export interface Snippet {
  readonly text: string;
  readonly spans: readonly HighlightSpan[];
  readonly truncatedStart: boolean;
  readonly truncatedEnd: boolean;
}

export interface ScoreBreakdown {
  readonly bm25: number;
  readonly title: number;
  readonly tag: number;
  readonly field: number;
  readonly total: number;
}

export interface SearchHit {
  readonly docId: string;
  readonly title: string;
  readonly score: number;
  readonly matchedTerms: readonly string[];
  readonly tags: readonly string[];
  readonly fields: readonly string[];
  readonly snippet: Snippet;
  readonly breakdown: ScoreBreakdown;
  readonly revision: number;
}

export interface FacetValue {
  readonly value: string;
  readonly count: number;
}

export interface Facet {
  readonly name: string;
  readonly kind: FacetKind;
  readonly values: readonly FacetValue[];
}

export interface SearchResult {
  readonly query: string;
  readonly hits: readonly SearchHit[];
  readonly total: number;
  readonly facets: readonly Facet[];
  readonly suggestions: readonly string[];
  readonly revision: number;
}

export interface Suggestion {
  readonly term: string;
  readonly distance: number;
  readonly documentFrequency: number;
  readonly score: number;
}

export interface IndexStats {
  readonly documentCount: number;
  readonly termCount: number;
  readonly postingCount: number;
  readonly totalTokens: number;
  readonly averageLength: number;
  readonly maxLength: number;
  readonly revision: number;
  readonly checksum: string;
}

export interface SearchDocument {
  readonly id: string;
  readonly title: string;
  readonly body: string;
  readonly tags: readonly string[];
  readonly fields: Readonly<Record<string, string>>;
  readonly revision: number;
  readonly sequence: number;
}

export interface RankingConfig {
  readonly mode: RankingMode;
  readonly k1: number;
  readonly b: number;
  readonly titleBoost: number;
  readonly tagBoost: number;
  readonly fieldBoost: number;
}

export const DEFAULT_RANKING: RankingConfig = {
  mode: RankingMode.BM25,
  k1: 1.2,
  b: 0.75,
  titleBoost: 2,
  tagBoost: 1.5,
  fieldBoost: 1.2,
};

export interface FacetSelection {
  readonly tag: readonly string[];
  readonly field: readonly string[];
}

export interface TextSegment {
  readonly text: string;
  readonly highlighted: boolean;
  readonly term: string;
  readonly start: number;
  readonly end: number;
}

export interface Page<T> {
  readonly items: readonly T[];
  readonly page: number;
  readonly perPage: number;
  readonly total: number;
  readonly pageCount: number;
  readonly hasNext: boolean;
  readonly hasPrevious: boolean;
}

export function clamp(value: number, lower: number, upper: number): number {
  if (!Number.isFinite(value)) return lower;
  return Math.min(upper, Math.max(lower, value));
}

export function clampLimit(value: number): number {
  if (!Number.isFinite(value)) return DEFAULT_LIMIT;
  return clamp(Math.trunc(value), 1, MAX_LIMIT);
}

export function clampSnippetLength(value: number): number {
  if (!Number.isFinite(value)) return DEFAULT_SNIPPET_LENGTH;
  return clamp(Math.trunc(value), 16, MAX_SNIPPET_LENGTH);
}

export function isFacetKind(value: unknown): value is FacetKind {
  return typeof value === "string" && FACET_KINDS.includes(value as FacetKind);
}

export function parseFacetKind(value: unknown): FacetKind {
  if (!isFacetKind(value)) {
    throw new Error(`Unknown facet kind: ${String(value)}`);
  }
  return value;
}

export function isRankingMode(value: unknown): value is RankingMode {
  return (
    typeof value === "string" && RANKING_MODES.includes(value as RankingMode)
  );
}

export function parseRankingMode(value: unknown): RankingMode {
  if (!isRankingMode(value)) {
    throw new Error(`Unknown ranking mode: ${String(value)}`);
  }
  return value;
}

/**
 * Deterministic JSON with sorted object keys and compact separators. Mirrors
 * the Python `canonical_json` helper so payloads hash reproducibly in the
 * console; the backend keeps SHA-256 for stored documents while
 * `stableChecksum` below is a fast 32-bit FNV-1a for UI keys.
 */
export function canonicalJson(value: unknown): string {
  if (value === null || typeof value !== "object") {
    return JSON.stringify(value) ?? "null";
  }
  if (Array.isArray(value)) {
    return `[${value.map((entry) => canonicalJson(entry)).join(",")}]`;
  }
  const record = value as Record<string, unknown>;
  const keys = Object.keys(record)
    .filter((key) => record[key] !== undefined)
    .sort();
  const entries = keys.map(
    (key) => `${JSON.stringify(key)}:${canonicalJson(record[key])}`,
  );
  return `{${entries.join(",")}}`;
}

/** FNV-1a 32-bit checksum rendered as eight lowercase hex characters. */
export function stableChecksum(text: string): string {
  let hash = 0x811c9dc5;
  for (let index = 0; index < text.length; index += 1) {
    hash ^= text.charCodeAt(index);
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash.toString(16).padStart(8, "0");
}

export function documentChecksum(document: SearchDocument): string {
  return stableChecksum(
    canonicalJson({
      id: document.id,
      title: document.title,
      body: document.body,
      tags: document.tags,
      fields: document.fields,
      revision: document.revision,
    }),
  );
}

export function formatCount(value: number): string {
  const rounded = Math.trunc(Number.isFinite(value) ? value : 0);
  return String(rounded).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

export function formatScore(value: number): string {
  if (!Number.isFinite(value)) return "0.00";
  return value.toFixed(2);
}

export function formatPercent(part: number, total: number): string {
  if (!Number.isFinite(part) || !Number.isFinite(total) || total <= 0) {
    return "0%";
  }
  return `${Math.round(clamp(part / total, 0, 1) * 100)}%`;
}

export function formatBytes(value: number): string {
  const units = ["B", "KB", "MB", "GB"];
  let remaining = Math.max(0, value);
  let unit = 0;
  while (remaining >= 1024 && unit < units.length - 1) {
    remaining /= 1024;
    unit += 1;
  }
  const rendered =
    unit === 0 ? String(Math.trunc(remaining)) : remaining.toFixed(1);
  return `${rendered} ${units[unit]}`;
}

export function truncatedId(value: string, length = 10): string {
  if (value.length <= length) return value;
  return `${value.slice(0, length - 1)}…`;
}

export function mergeSpans(
  spans: readonly HighlightSpan[],
): readonly HighlightSpan[] {
  const ordered = [...spans]
    .filter((span) => span.end > span.start)
    .sort((left, right) =>
      left.start === right.start
        ? left.end - right.end
        : left.start - right.start,
    );
  const merged: HighlightSpan[] = [];
  for (const span of ordered) {
    const last = merged[merged.length - 1];
    if (last && (span.start <= last.end || span.start === last.end)) {
      merged[merged.length - 1] = {
        start: last.start,
        end: Math.max(last.end, span.end),
        term: last.term || span.term,
      };
    } else {
      merged.push(span);
    }
  }
  return merged;
}

/**
 * Split text into plain and highlighted segments. Spans are clipped to the
 * text bounds and merged so overlapping ranges never duplicate characters.
 */
export function spanSegments(
  text: string,
  spans: readonly HighlightSpan[],
): readonly TextSegment[] {
  const merged = mergeSpans(spans);
  const segments: TextSegment[] = [];
  let cursor = 0;
  for (const span of merged) {
    const start = clamp(span.start, 0, text.length);
    const end = clamp(span.end, start, text.length);
    if (start > cursor) {
      segments.push({
        text: text.slice(cursor, start),
        highlighted: false,
        term: "",
        start: cursor,
        end: start,
      });
    }
    if (end > start) {
      segments.push({
        text: text.slice(start, end),
        highlighted: true,
        term: span.term,
        start,
        end,
      });
    }
    cursor = Math.max(cursor, end);
  }
  if (cursor < text.length) {
    segments.push({
      text: text.slice(cursor),
      highlighted: false,
      term: "",
      start: cursor,
      end: text.length,
    });
  }
  return segments;
}

export function emptyFacetSelection(): FacetSelection {
  return { tag: [], field: [] };
}

export function normalizeFacetSelection(
  selection: FacetSelection,
): FacetSelection {
  const unique = (values: readonly string[]): readonly string[] =>
    [...new Set(values.filter((value) => value.trim()))].sort();
  return { tag: unique(selection.tag), field: unique(selection.field) };
}

export function toggleFacetSelection(
  selection: FacetSelection,
  kind: FacetKind,
  value: string,
): FacetSelection {
  const current = selection[kind];
  const next = current.includes(value)
    ? current.filter((entry) => entry !== value)
    : [...current, value];
  return normalizeFacetSelection({ ...selection, [kind]: next });
}

export function clearFacetSelection(kind?: FacetKind): FacetSelection {
  if (kind === undefined) return emptyFacetSelection();
  return normalizeFacetSelection({ ...emptyFacetSelection(), [kind]: [] });
}

export function facetSelectionCount(selection: FacetSelection): number {
  return selection.tag.length + selection.field.length;
}

export function facetSelectionIsEmpty(selection: FacetSelection): boolean {
  return facetSelectionCount(selection) === 0;
}

export function facetSelectionKey(selection: FacetSelection): string {
  const normalized = normalizeFacetSelection(selection);
  return `${normalized.tag.join("|")}::${normalized.field.join("|")}`;
}

export function sortFacetValues(
  values: readonly FacetValue[],
): readonly FacetValue[] {
  return [...values].sort((left, right) => {
    if (right.count !== left.count) return right.count - left.count;
    return left.value < right.value ? -1 : left.value > right.value ? 1 : 0;
  });
}

export function topFacetValues(
  values: readonly FacetValue[],
  limit = MAX_FACET_VALUES,
): readonly FacetValue[] {
  return sortFacetValues(values).slice(0, Math.max(0, limit));
}

export function rankingLabel(mode: RankingMode): string {
  return mode === RankingMode.TFIDF ? "TF-IDF" : "BM25";
}

export function facetLabel(kind: FacetKind): string {
  return kind === FacetKind.TAG ? "Tags" : "Fields";
}
