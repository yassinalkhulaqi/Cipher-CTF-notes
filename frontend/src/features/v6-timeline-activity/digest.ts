/**
 * Deterministic digest generation: summary counts, highlights and a stable
 * text rendering for a period of activity.
 */

import {
  ActivityDigest,
  ActivityEvent,
  MAX_HIGHLIGHTS,
  Severity,
  severityRank,
  stableChecksum,
} from "./types";
import { sortEvents } from "./timeline";
import { countsByKind, countsBySeverity, topActors } from "./grouping";
import { buildHeatmap } from "./heatmap";
import { detectGaps } from "./timeline";

export function periodLabel(since = "", until = ""): string {
  if (since && until) return `${since}..${until}`;
  if (since) return `${since}..`;
  if (until) return `..${until}`;
  return "all";
}

export function digestHighlights(events: readonly ActivityEvent[]): string[] {
  const ordered = sortEvents(events);
  if (ordered.length === 0) return ["no events in period"];
  const highlights: string[] = [];
  const actors = new Set(ordered.map((event) => event.actor));
  const subjects = new Set(ordered.map((event) => event.subject));
  highlights.push(
    `${ordered.length} events across ${actors.size} actors and ${subjects.size} subjects`,
  );
  const loudest = ordered.reduce((best, current) => {
    const rank = severityRank(current.severity);
    const bestRank = severityRank(best.severity);
    if (rank !== bestRank) return rank > bestRank ? current : best;
    return current.sequence > best.sequence ? current : best;
  });
  highlights.push(
    `highest severity: ${loudest.severity} at #${loudest.sequence} (${loudest.subject})`,
  );
  const leaders = topActors(ordered, 1);
  if (leaders.length > 0) {
    highlights.push(
      `busiest actor: ${leaders[0].actor} (${leaders[0].count} events)`,
    );
  }
  const heatmap = buildHeatmap(ordered);
  if (heatmap.cells.length > 0) {
    highlights.push(
      `peak day: ${heatmap.peakDate} (${heatmap.maxCount} events)`,
    );
  }
  const gaps = detectGaps(ordered);
  if (gaps.length > 0) {
    const missing = gaps.reduce((sum, entry) => sum + entry.count, 0);
    highlights.push(`${gaps.length} sequence gaps (${missing} missing)`);
  } else {
    highlights.push("sequence is contiguous");
  }
  const first = ordered[0];
  const last = ordered[ordered.length - 1];
  highlights.push(
    `window: #${first.sequence}..#${last.sequence} (${first.kind} -> ${last.kind})`,
  );
  return highlights.slice(0, MAX_HIGHLIGHTS);
}

export function makeDigest(
  events: readonly ActivityEvent[],
  period = "all",
  top = 5,
): ActivityDigest {
  const ordered = sortEvents(events);
  const byKind = countsByKind(ordered);
  const bySeverity = countsBySeverity(ordered);
  const topActorsList = topActors(ordered, top);
  const gapCount = detectGaps(ordered).length;
  const checksum = stableChecksum({
    period,
    count: ordered.length,
    byKind,
    bySeverity,
    topActors: topActorsList,
    firstSequence: ordered.length > 0 ? ordered[0].sequence : 0,
    lastSequence: ordered.length > 0 ? ordered[ordered.length - 1].sequence : 0,
    gapCount,
  });
  return {
    period,
    count: ordered.length,
    byKind,
    bySeverity,
    topActors: topActorsList,
    highlights: digestHighlights(ordered),
    firstSequence: ordered.length > 0 ? ordered[0].sequence : 0,
    lastSequence: ordered.length > 0 ? ordered[ordered.length - 1].sequence : 0,
    gapCount,
    checksum,
  };
}

export function renderDigestText(digest: ActivityDigest): string {
  const lines: string[] = [
    "Activity digest",
    `period: ${digest.period}`,
    `events: ${digest.count}`,
    `range: #${digest.firstSequence}..#${digest.lastSequence}`,
  ];
  const kinds = Object.keys(digest.byKind)
    .sort()
    .map((key) => `${key}=${digest.byKind[key]}`)
    .join(", ");
  const severities = Object.keys(digest.bySeverity)
    .sort()
    .map((key) => `${key}=${digest.bySeverity[key]}`)
    .join(", ");
  lines.push(`kinds: ${kinds || "none"}`);
  lines.push(`severities: ${severities || "none"}`);
  lines.push("top actors:");
  if (digest.topActors.length === 0) lines.push("  none");
  else {
    for (const entry of digest.topActors) {
      lines.push(`  ${entry.actor}: ${entry.count}`);
    }
  }
  lines.push("highlights:");
  if (digest.highlights.length === 0) lines.push("  none");
  else {
    for (const highlight of digest.highlights) {
      lines.push(`  - ${highlight}`);
    }
  }
  lines.push(`checksum: ${digest.checksum}`);
  return lines.join("\n");
}

export function digestSeverity(digest: ActivityDigest): Severity {
  let best: Severity = Severity.INFO;
  for (const name of Object.keys(digest.bySeverity)) {
    const severity = name as Severity;
    if (severityRank(severity) > severityRank(best)) best = severity;
  }
  return best;
}

export function digestDatesInRange(
  events: readonly ActivityEvent[],
  since: string,
  until: string,
): ActivityEvent[] {
  return events.filter((event) => {
    if (event.date === "") return since === "" && until === "";
    if (since !== "" && event.date < since) return false;
    return !(until !== "" && event.date > until);
  });
}
