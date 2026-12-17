/**
 * Pure view-model helpers for the inbox: filtering, sorting, keyboard
 * navigation and the counters rendered by badges and summaries.
 */

import {
  ACTION_SHORTCUTS,
  CaptureKind,
  KIND_PRIORITY,
  SortOrder,
  TriageState,
  countBy,
  type CaptureItem,
  type DuplicateRecord,
  type InboxFilters,
  type TriageAction,
} from "./types";

const STATE_ORDER: Readonly<Record<TriageState, number>> = {
  [TriageState.NEW]: 0,
  [TriageState.ACCEPTED]: 1,
  [TriageState.CONVERTED]: 2,
  [TriageState.REJECTED]: 3,
  [TriageState.SNOOZED]: 4,
};

export function sortItems(
  items: readonly CaptureItem[],
  sort: SortOrder,
): CaptureItem[] {
  const copy = [...items];
  switch (sort) {
    case SortOrder.RECENT:
      return copy.sort((left, right) => right.sequence - left.sequence);
    case SortOrder.OLDEST:
      return copy.sort((left, right) => left.sequence - right.sequence);
    case SortOrder.KIND:
      return copy.sort(
        (left, right) =>
          KIND_PRIORITY[left.kind] - KIND_PRIORITY[right.kind] ||
          right.sequence - left.sequence,
      );
    case SortOrder.STATE:
      return copy.sort(
        (left, right) =>
          STATE_ORDER[left.state] - STATE_ORDER[right.state] ||
          right.sequence - left.sequence,
      );
  }
}

export function matchesQuery(item: CaptureItem, query: string): boolean {
  const needle = query.trim().toLowerCase();
  if (!needle) return true;
  return (
    item.text.toLowerCase().includes(needle) ||
    item.kind.includes(needle) ||
    item.state.includes(needle) ||
    item.tags.some((tag) => tag.includes(needle))
  );
}

export function filterItems(
  items: readonly CaptureItem[],
  filters: InboxFilters,
): CaptureItem[] {
  const filtered = items.filter(
    (item) =>
      (filters.kind === "all" || item.kind === filters.kind) &&
      (filters.state === "all" || item.state === filters.state) &&
      matchesQuery(item, filters.query),
  );
  return sortItems(filtered, filters.sort);
}

export const visibleItems = filterItems;

export function clampIndex(index: number, length: number): number {
  if (length <= 0) return 0;
  if (!Number.isFinite(index)) return 0;
  return Math.min(length - 1, Math.max(0, Math.trunc(index)));
}

export function moveSelection(
  index: number,
  delta: number,
  length: number,
): number {
  return clampIndex(index + delta, length);
}

export function selectedItem(
  items: readonly CaptureItem[],
  index: number,
): CaptureItem | null {
  return items[clampIndex(index, items.length)] ?? null;
}

export function shortcutAction(key: string): TriageAction | null {
  return ACTION_SHORTCUTS[key.toLowerCase()] ?? null;
}

export function countKinds(
  items: readonly CaptureItem[],
): Record<string, number> {
  return countBy(items.map((item) => item.kind));
}

export function countStates(
  items: readonly CaptureItem[],
): Record<string, number> {
  return countBy(items.map((item) => item.state));
}

export function duplicateCounts(
  duplicates: readonly DuplicateRecord[],
): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const record of duplicates) {
    counts[record.originalId] = (counts[record.originalId] ?? 0) + 1;
  }
  const sorted: Record<string, number> = {};
  for (const key of Object.keys(counts).sort()) sorted[key] = counts[key];
  return sorted;
}

export function itemBadges(
  item: CaptureItem,
  duplicates: readonly DuplicateRecord[],
): string[] {
  const badges: string[] = [item.kind, item.state];
  const duplicateCount = duplicates.filter(
    (record) => record.originalId === item.id,
  ).length;
  if (duplicateCount) badges.push(`dup:${duplicateCount}`);
  if (item.snoozeCount) badges.push(`snoozed:${item.snoozeCount}`);
  return badges;
}

export function kindOptions(): CaptureKind[] {
  return Object.values(CaptureKind);
}

export function stateOptions(): TriageState[] {
  return Object.values(TriageState);
}
