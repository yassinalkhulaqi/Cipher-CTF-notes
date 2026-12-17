/**
 * Result-list derivations: pagination, grouping, keyboard navigation and
 * score comparison. All functions are pure and operate on immutable arrays.
 */

import {
  PAGE_SIZE,
  clamp,
  type GroupBy,
  type Page,
  type SearchHit,
  type SearchResult,
} from "./types";

export interface ResultSummary {
  readonly query: string;
  readonly shown: number;
  readonly total: number;
  readonly hasMore: boolean;
  readonly revision: number;
  readonly facetCount: number;
  readonly suggestionCount: number;
}

export interface RankedHit {
  readonly hit: SearchHit;
  readonly rank: number;
  readonly scoreDelta: number;
  readonly share: number;
}

export interface HitGroup {
  readonly key: string;
  readonly label: string;
  readonly hits: readonly SearchHit[];
}

export function paginate<T>(
  items: readonly T[],
  page: number,
  perPage = PAGE_SIZE,
): Page<T> {
  const size = Math.max(1, Math.trunc(perPage));
  const total = items.length;
  const pageCount = Math.max(1, Math.ceil(total / size));
  const current = clamp(Math.trunc(page), 1, pageCount);
  const start = (current - 1) * size;
  return {
    items: items.slice(start, start + size),
    page: current,
    perPage: size,
    total,
    pageCount,
    hasNext: current < pageCount,
    hasPrevious: current > 1,
  };
}

export function scoreShare(score: number, topScore: number): number {
  if (!Number.isFinite(score) || !Number.isFinite(topScore) || topScore <= 0) {
    return 0;
  }
  return clamp(score / topScore, 0, 1);
}

export function rankedHits(hits: readonly SearchHit[]): readonly RankedHit[] {
  const topScore = hits.length ? Math.max(...hits.map((hit) => hit.score)) : 0;
  return hits.map((hit, index) => ({
    hit,
    rank: index + 1,
    scoreDelta: index === 0 ? 0 : (hits[index - 1]?.score ?? 0) - hit.score,
    share: scoreShare(hit.score, topScore),
  }));
}

export function summarizeResult(
  result: SearchResult,
  shown: number,
): ResultSummary {
  return {
    query: result.query,
    shown,
    total: result.total,
    hasMore: result.total > shown,
    revision: result.revision,
    facetCount: result.facets.length,
    suggestionCount: result.suggestions.length,
  };
}

export function groupHits(
  hits: readonly SearchHit[],
  groupBy: GroupBy,
): readonly HitGroup[] {
  if (groupBy === "none") {
    return [{ key: "all", label: "All results", hits }];
  }
  const buckets = new Map<string, SearchHit[]>();
  for (const hit of hits) {
    const values = groupBy === "tag" ? hit.tags : hit.fields;
    const keys = values.length ? values : ["(none)"];
    for (const key of keys) {
      const bucket = buckets.get(key) ?? [];
      bucket.push(hit);
      buckets.set(key, bucket);
    }
  }
  return [...buckets.entries()]
    .sort((left, right) =>
      left[0] < right[0] ? -1 : left[0] > right[0] ? 1 : 0,
    )
    .map(([key, grouped]) => ({
      key,
      label: key === "(none)" ? "No value" : key,
      hits: grouped,
    }));
}

export function hitKey(hit: SearchHit): string {
  return `${hit.docId}@${hit.revision}`;
}

export function nextSelectedId(
  hits: readonly SearchHit[],
  currentId: string | null,
  delta: number,
): string | null {
  if (hits.length === 0) return null;
  const currentIndex = currentId
    ? hits.findIndex((hit) => hit.docId === currentId)
    : -1;
  const start = currentIndex < 0 ? (delta > 0 ? -1 : 0) : currentIndex;
  const next = (start + delta + hits.length) % hits.length;
  return hits[next]?.docId ?? null;
}

export function topMatchedTerms(
  hits: readonly SearchHit[],
  limit = 8,
): readonly { term: string; count: number }[] {
  const counts = new Map<string, number>();
  for (const hit of hits) {
    for (const term of hit.matchedTerms) {
      counts.set(term, (counts.get(term) ?? 0) + 1);
    }
  }
  return [...counts.entries()]
    .sort((left, right) =>
      right[1] === left[1] ? (left[0] < right[0] ? -1 : 1) : right[1] - left[1],
    )
    .slice(0, Math.max(0, limit))
    .map(([term, count]) => ({ term, count }));
}

export function hitMatchesField(hit: SearchHit, field: string): boolean {
  if (field === "title") return true;
  if (field === "body") return true;
  if (field === "tags") return hit.tags.length > 0;
  return hit.fields.includes(field);
}
