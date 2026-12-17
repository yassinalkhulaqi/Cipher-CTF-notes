/**
 * Facet aggregation and filtering for the search sidebar.
 *
 * Facet buckets arrive from the backend already counted. The sidebar owns two
 * extra pieces of logic: turning the current selection into extra query text
 * (tag selections are searchable server-side) and filtering the visible hits
 * by tag/field membership (field selections are applied client-side because a
 * field-name facet has no term to search for).
 */

import {
  FacetKind,
  facetSelectionCount,
  normalizeFacetSelection,
  type Facet,
  type FacetSelection,
  type FacetValue,
  type SearchHit,
} from "./types";

export interface FacetGroup {
  readonly kind: FacetKind;
  readonly label: string;
  readonly values: readonly FacetValue[];
  readonly total: number;
}

export function groupFacets(facets: readonly Facet[]): readonly FacetGroup[] {
  const order: FacetKind[] = [FacetKind.TAG, FacetKind.FIELD];
  const groups: FacetGroup[] = [];
  for (const kind of order) {
    const facet = facets.find((entry) => entry.kind === kind);
    if (!facet) continue;
    groups.push({
      kind,
      label: kind === FacetKind.TAG ? "Tags" : "Fields",
      values: facet.values,
      total: facet.values.reduce((sum, value) => sum + value.count, 0),
    });
  }
  return groups;
}

export function selectedValues(
  selection: FacetSelection,
  kind: FacetKind,
): readonly string[] {
  return selection[kind];
}

export function isFacetSelected(
  selection: FacetSelection,
  kind: FacetKind,
  value: string,
): boolean {
  return selection[kind].includes(value);
}

export function availableFacetValues(
  facets: readonly Facet[],
  kind: FacetKind,
): readonly string[] {
  const facet = facets.find((entry) => entry.kind === kind);
  return facet ? facet.values.map((value) => value.value) : [];
}

export function pruneFacetSelection(
  selection: FacetSelection,
  facets: readonly Facet[],
): FacetSelection {
  const normalized = normalizeFacetSelection(selection);
  return normalizeFacetSelection({
    tag: normalized.tag.filter((value) =>
      availableFacetValues(facets, FacetKind.TAG).includes(value),
    ),
    field: normalized.field.filter((value) =>
      availableFacetValues(facets, FacetKind.FIELD).includes(value),
    ),
  });
}

/** Render tag selections as query text; field selections are client-side. */
export function facetSelectionToQuery(selection: FacetSelection): string {
  const normalized = normalizeFacetSelection(selection);
  if (normalized.tag.length === 0) return "";
  const clauses = normalized.tag.map((value) => `tag:${value}`);
  return clauses.length === 1 ? clauses[0] : `(${clauses.join(" OR ")})`;
}

export function appendFacetQuery(
  query: string,
  selection: FacetSelection,
): string {
  const extra = facetSelectionToQuery(selection);
  const trimmed = query.trim();
  if (!extra) return trimmed;
  return trimmed ? `${trimmed} AND ${extra}` : extra;
}

export function filterHits(
  hits: readonly SearchHit[],
  selection: FacetSelection,
): readonly SearchHit[] {
  const normalized = normalizeFacetSelection(selection);
  if (facetSelectionCount(normalized) === 0) return hits;
  return hits.filter((hit) => {
    const tagsMatch =
      normalized.tag.length === 0 ||
      normalized.tag.every((value) => hit.tags.includes(value));
    const fieldsMatch =
      normalized.field.length === 0 ||
      normalized.field.every((value) => hit.fields.includes(value));
    return tagsMatch && fieldsMatch;
  });
}

export function facetShare(value: FacetValue, total: number): number {
  if (total <= 0) return 0;
  return Math.min(1, Math.max(0, value.count / total));
}
