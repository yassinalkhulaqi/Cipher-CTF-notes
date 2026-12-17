/**
 * Pure timeline operations: ordering, cursor paging, gap detection, replay and
 * merging. Every function returns new arrays and never mutates its inputs.
 */

import {
  ActivityCursor,
  ActivityEvent,
  ActivityFilter,
  ActivityPage,
  MergeConflict,
  MergeReport,
  ReplayReport,
  SequenceGap,
  advanceCursor,
  cursorMatches,
  filterMatches,
  rewindCursor,
} from "./types";

export function sortEvents(events: readonly ActivityEvent[]): ActivityEvent[] {
  return [...events].sort((left, right) => left.sequence - right.sequence);
}

export function filterEvents(
  events: readonly ActivityEvent[],
  filter: ActivityFilter | null,
): ActivityEvent[] {
  const ordered = sortEvents(events);
  if (filter === null) return ordered;
  return ordered.filter((event) => filterMatches(filter, event));
}

function gap(start: number, end: number): SequenceGap {
  if (start < 1 || end < start) {
    throw new Error("Gap requires 1 <= start <= end");
  }
  return { start, end, count: end - start + 1 };
}

export function detectGaps(
  events: readonly ActivityEvent[],
  start: number | null = null,
  end: number | null = null,
): SequenceGap[] {
  const ordered = sortEvents(events);
  const gaps: SequenceGap[] = [];
  let expected: number | null = start;
  for (const event of ordered) {
    if (expected !== null && event.sequence > expected) {
      gaps.push(gap(expected, event.sequence - 1));
    }
    expected = event.sequence + 1;
  }
  if (end !== null && expected !== null && end >= expected) {
    gaps.push(gap(expected, end));
  }
  return gaps;
}

export function replayStream(
  events: readonly ActivityEvent[],
  start: number | null = null,
): ReplayReport {
  const ordered = sortEvents(events);
  const seen = new Set<number>();
  const kept: ActivityEvent[] = [];
  let duplicates = 0;
  let skipped = 0;
  for (const event of ordered) {
    if (start !== null && event.sequence < start) {
      skipped += 1;
      continue;
    }
    if (seen.has(event.sequence)) {
      duplicates += 1;
      continue;
    }
    seen.add(event.sequence);
    kept.push(event);
  }
  return {
    events: kept,
    gaps: detectGaps(kept, start),
    duplicates,
    skipped,
  };
}

export function mergeStreams(
  ...streams: readonly (readonly ActivityEvent[])[]
): MergeReport {
  const merged = new Map<number, ActivityEvent>();
  const conflicts: MergeConflict[] = [];
  let duplicates = 0;
  for (const stream of streams) {
    for (const event of sortEvents(stream)) {
      const existing = merged.get(event.sequence);
      if (existing === undefined) {
        merged.set(event.sequence, event);
        continue;
      }
      duplicates += 1;
      if (existing.checksum !== event.checksum) {
        conflicts.push({
          sequence: event.sequence,
          keptChecksum: existing.checksum,
          droppedChecksum: event.checksum,
        });
      }
    }
  }
  const sequences = [...merged.keys()].sort((left, right) => left - right);
  return {
    events: sequences.map((sequence) => merged.get(sequence) as ActivityEvent),
    duplicates,
    conflicts,
  };
}

export function pageEvents(
  events: readonly ActivityEvent[],
  cursor: ActivityCursor,
): ActivityPage {
  const ordered = sortEvents(events);
  const visible = ordered.filter((event) => cursorMatches(cursor, event));
  const items = visible.slice(0, cursor.limit);
  const hasMore = visible.length > items.length;
  const next: ActivityCursor | null =
    hasMore && items.length > 0
      ? advanceCursor(cursor, items[items.length - 1].sequence)
      : null;
  const previous: ActivityCursor | null =
    items.length > 0 ? rewindCursor(items[0].sequence, cursor.limit) : null;
  return {
    items,
    cursor,
    total: visible.length,
    hasMore,
    next,
    previous,
  };
}

export function pageBefore(
  events: readonly ActivityEvent[],
  before: number,
  limit: number,
): ActivityPage {
  const ordered = sortEvents(events).filter((event) => event.sequence < before);
  const items = ordered.slice(Math.max(0, ordered.length - limit));
  const cursor = rewindCursor(before, limit);
  return {
    items,
    cursor,
    total: items.length,
    hasMore: ordered.length > items.length,
    next: null,
    previous: items.length > 0 ? rewindCursor(items[0].sequence, limit) : null,
  };
}

export function pageAfter(
  events: readonly ActivityEvent[],
  after: number,
  limit: number,
): ActivityPage {
  return pageEvents(events, { after, before: null, limit });
}

export function eventBySequence(
  events: readonly ActivityEvent[],
  sequence: number,
): ActivityEvent | null {
  let low = 0;
  let high = events.length - 1;
  while (low <= high) {
    const middle = Math.floor((low + high) / 2);
    const value = events[middle].sequence;
    if (value === sequence) return events[middle];
    if (value < sequence) low = middle + 1;
    else high = middle - 1;
  }
  return null;
}

export function sequenceSet(events: readonly ActivityEvent[]): Set<number> {
  return new Set(events.map((event) => event.sequence));
}

export function nextSequence(events: readonly ActivityEvent[]): number {
  let last = 0;
  for (const event of events) {
    if (event.sequence > last) last = event.sequence;
  }
  return last + 1;
}
