/**
 * Retention and compaction: fold old events into count-preserving summaries.
 */

import {
  ActivityEvent,
  CompactionResult,
  RetentionPolicy,
  SummaryRecord,
  retentionShouldApply,
  stableChecksum,
} from "./types";
import { sortEvents } from "./timeline";

function sortedRecord(values: Record<string, number>): Record<string, number> {
  const result: Record<string, number> = {};
  for (const key of Object.keys(values).sort()) result[key] = values[key];
  return result;
}

export function summaryContent(
  summary: Omit<SummaryRecord, "checksum">,
): Record<string, unknown> {
  return {
    firstSequence: summary.firstSequence,
    lastSequence: summary.lastSequence,
    count: summary.count,
    byKind: summary.byKind,
    byActor: summary.byActor,
    bySeverity: summary.bySeverity,
  };
}

export function summarizeSegment(
  events: readonly ActivityEvent[],
): SummaryRecord {
  if (events.length === 0) {
    throw new Error("Cannot summarize an empty segment");
  }
  const ordered = sortEvents(events);
  const byKind: Record<string, number> = {};
  const byActor: Record<string, number> = {};
  const bySeverity: Record<string, number> = {};
  for (const event of ordered) {
    byKind[event.kind] = (byKind[event.kind] ?? 0) + 1;
    byActor[event.actor] = (byActor[event.actor] ?? 0) + 1;
    bySeverity[event.severity] = (bySeverity[event.severity] ?? 0) + 1;
  }
  const content = {
    firstSequence: ordered[0].sequence,
    lastSequence: ordered[ordered.length - 1].sequence,
    count: ordered.length,
    byKind: sortedRecord(byKind),
    byActor: sortedRecord(byActor),
    bySeverity: sortedRecord(bySeverity),
  };
  return { ...content, checksum: stableChecksum(summaryContent(content)) };
}

export function summaryVerifies(summary: SummaryRecord): boolean {
  return summary.checksum === stableChecksum(summaryContent(summary));
}

export function summaryCovers(
  summary: SummaryRecord,
  sequence: number,
): boolean {
  return summary.firstSequence <= sequence && sequence <= summary.lastSequence;
}

export function mergeSummaries(
  left: SummaryRecord,
  right: SummaryRecord,
): SummaryRecord {
  if (right.firstSequence <= left.lastSequence) {
    throw new Error("Summaries must be disjoint and ordered to merge");
  }
  const sum = (
    first: Record<string, number>,
    second: Record<string, number>,
  ): Record<string, number> => {
    const merged: Record<string, number> = { ...first };
    for (const [key, value] of Object.entries(second)) {
      merged[key] = (merged[key] ?? 0) + value;
    }
    return sortedRecord(merged);
  };
  const content = {
    firstSequence: left.firstSequence,
    lastSequence: right.lastSequence,
    count: left.count + right.count,
    byKind: sum(left.byKind, right.byKind),
    byActor: sum(left.byActor, right.byActor),
    bySeverity: sum(left.bySeverity, right.bySeverity),
  };
  return { ...content, checksum: stableChecksum(summaryContent(content)) };
}

function chunks<T>(values: readonly T[], size: number): T[][] {
  const result: T[][] = [];
  for (let index = 0; index < values.length; index += size) {
    result.push(values.slice(index, index + size));
  }
  return result;
}

export function compactEvents(
  events: readonly ActivityEvent[],
  keepLast: number,
  segmentSize = 100,
  existing: readonly SummaryRecord[] = [],
  maxSummaries: number | null = null,
): CompactionResult {
  if (keepLast < 0) throw new Error("keepLast must be non-negative");
  if (segmentSize < 1) throw new Error("segmentSize must be positive");
  if (maxSummaries !== null && maxSummaries < 1) {
    throw new Error("maxSummaries must be positive");
  }
  const ordered = sortEvents(events);
  const split = Math.max(0, ordered.length - keepLast);
  const kept = ordered.slice(split);
  let summaries = [...existing].sort(
    (left, right) => left.firstSequence - right.firstSequence,
  );
  for (const chunk of chunks(ordered.slice(0, split), segmentSize)) {
    summaries.push(summarizeSegment(chunk));
  }
  summaries.sort((left, right) => left.firstSequence - right.firstSequence);
  if (maxSummaries !== null) {
    while (summaries.length > maxSummaries && summaries.length >= 2) {
      const merged = mergeSummaries(summaries[0], summaries[1]);
      summaries = [merged, ...summaries.slice(2)];
    }
  }
  const preserved = summariesTotal(summaries);
  return {
    kept,
    summaries,
    removed: split,
    preserved,
    total: kept.length + preserved,
  };
}

export function summariesTotal(summaries: readonly SummaryRecord[]): number {
  return summaries.reduce((sum, summary) => sum + summary.count, 0);
}

export function applyRetention(
  events: readonly ActivityEvent[],
  summaries: readonly SummaryRecord[],
  policy: RetentionPolicy,
): CompactionResult | null {
  if (!retentionShouldApply(policy, events.length)) return null;
  return compactEvents(
    events,
    policy.keepLast,
    policy.segmentSize,
    summaries,
    policy.maxSummaries,
  );
}
