/**
 * Grouping and descriptive statistics over activity events.
 */

import {
  ActivityEvent,
  ActivityGrouping,
  ActivityStats,
  DEFAULT_TOP_ACTORS,
  DigestTopActor,
  GroupCount,
  GroupField,
  parseGroupField,
} from "./types";
import { sortEvents } from "./timeline";

export function groupKey(event: ActivityEvent, field: GroupField): string {
  switch (field) {
    case GroupField.ACTOR:
      return event.actor;
    case GroupField.KIND:
      return event.kind;
    case GroupField.SUBJECT:
      return event.subject;
    case GroupField.SEVERITY:
      return event.severity;
  }
}

function sortedRecord(values: Record<string, number>): Record<string, number> {
  const result: Record<string, number> = {};
  for (const key of Object.keys(values).sort()) result[key] = values[key];
  return result;
}

export function groupEvents(
  events: readonly ActivityEvent[],
  field: GroupField | string = GroupField.ACTOR,
): ActivityGrouping {
  const resolved = parseGroupField(field);
  const ordered = sortEvents(events);
  const buckets = new Map<string, ActivityEvent[]>();
  for (const event of ordered) {
    const key = groupKey(event, resolved);
    const bucket = buckets.get(key);
    if (bucket === undefined) buckets.set(key, [event]);
    else bucket.push(event);
  }
  const groups: GroupCount[] = [...buckets.keys()].sort().map((key) => {
    const entries = buckets.get(key) as ActivityEvent[];
    const bySeverity: Record<string, number> = {};
    for (const entry of entries) {
      bySeverity[entry.severity] = (bySeverity[entry.severity] ?? 0) + 1;
    }
    return {
      key,
      count: entries.length,
      firstSequence: entries[0].sequence,
      lastSequence: entries[entries.length - 1].sequence,
      bySeverity: sortedRecord(bySeverity),
    };
  });
  return { field: resolved, groups, total: ordered.length };
}

export function groupTop(
  grouping: ActivityGrouping,
  limit = DEFAULT_TOP_ACTORS,
): GroupCount[] {
  return [...grouping.groups]
    .sort((left, right) =>
      right.count === left.count
        ? left.key.localeCompare(right.key)
        : right.count - left.count,
    )
    .slice(0, Math.max(0, limit));
}

export function groupCountFor(grouping: ActivityGrouping, key: string): number {
  return grouping.groups.find((group) => group.key === key)?.count ?? 0;
}

export function topActors(
  events: readonly ActivityEvent[],
  limit = DEFAULT_TOP_ACTORS,
): DigestTopActor[] {
  return groupTop(groupEvents(events, GroupField.ACTOR), limit).map(
    (group) => ({ actor: group.key, count: group.count }),
  );
}

export function countsByKind(
  events: readonly ActivityEvent[],
): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const event of events) {
    counts[event.kind] = (counts[event.kind] ?? 0) + 1;
  }
  return sortedRecord(counts);
}

export function countsBySeverity(
  events: readonly ActivityEvent[],
): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const event of events) {
    counts[event.severity] = (counts[event.severity] ?? 0) + 1;
  }
  return sortedRecord(counts);
}

export function subjectPrefixes(events: readonly ActivityEvent[]): string[] {
  return [
    ...new Set(events.map((event) => event.subject.split(":")[0])),
  ].sort();
}

export function activityStats(events: readonly ActivityEvent[]): ActivityStats {
  const ordered = sortEvents(events);
  const dated = ordered.filter((event) => event.date !== "").length;
  return {
    count: ordered.length,
    firstSequence: ordered.length > 0 ? ordered[0].sequence : 0,
    lastSequence: ordered.length > 0 ? ordered[ordered.length - 1].sequence : 0,
    actors: new Set(ordered.map((event) => event.actor)).size,
    subjects: new Set(ordered.map((event) => event.subject)).size,
    kinds: countsByKind(ordered),
    severities: countsBySeverity(ordered),
    dated,
    undated: ordered.length - dated,
  };
}
