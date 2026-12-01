/** Live activity timeline with severity filtering. */

import { useMemo, useState } from "react";

import { activityWindow, severityLabel, sortBySeverity } from "./grid";
import type { ActivityEntry, ActivitySeverity } from "./types";

export interface ActivityTimelineProps {
  entries: ActivityEntry[];
  limit?: number;
  onSelect?: (entry: ActivityEntry) => void;
  title?: string;
}

export interface TimelineGroup {
  day: string;
  entries: ActivityEntry[];
}

export function severityCounts(
  entries: ActivityEntry[],
): Record<ActivitySeverity, number> {
  const counts: Record<ActivitySeverity, number> = {
    info: 0,
    success: 0,
    warning: 0,
    error: 0,
  };
  for (const entry of entries) counts[entry.severity] += 1;
  return counts;
}

export function groupBySequence(
  entries: ActivityEntry[],
  bucket = 10,
): TimelineGroup[] {
  const groups = new Map<number, ActivityEntry[]>();
  for (const entry of entries) {
    const key = Math.floor(entry.sequence / bucket);
    const rows = groups.get(key) ?? [];
    rows.push(entry);
    groups.set(key, rows);
  }
  return [...groups.entries()]
    .sort(([left], [right]) => right - left)
    .map(([key, rows]) => ({
      day: `seq ${key * bucket}–${key * bucket + bucket - 1}`,
      entries: rows,
    }));
}

function SeverityChip({
  severity,
  active,
  count,
  onClick,
}: {
  severity: ActivitySeverity;
  active: boolean;
  count: number;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      className={`v5-tl-chip v5-tl-chip--${severity}${active ? " is-active" : ""}`}
      aria-pressed={active}
      onClick={onClick}
    >
      {severityLabel(severity)}
      <span className="v5-tl-chip-count">{count}</span>
    </button>
  );
}

function EntryRow({
  entry,
  onSelect,
}: {
  entry: ActivityEntry;
  onSelect?: (entry: ActivityEntry) => void;
}) {
  return (
    <li className={`v5-tl-entry v5-tl-entry--${entry.severity}`}>
      <button
        type="button"
        className="v5-tl-entry-button"
        onClick={() => onSelect?.(entry)}
      >
        <span className="v5-tl-seq" aria-hidden="true">
          #{entry.sequence}
        </span>
        <span className="v5-tl-copy">
          <span className="v5-tl-summary">{entry.summary}</span>
          <span className="v5-tl-meta">
            {entry.actor}
            {entry.target ? ` → ${entry.target}` : ""}
          </span>
          {entry.tags.length > 0 && (
            <span className="v5-tl-tags">
              {entry.tags.map((tag) => (
                <span className="v5-tl-tag" key={tag}>
                  {tag}
                </span>
              ))}
            </span>
          )}
        </span>
        <span className="v5-tl-dot" aria-hidden="true" />
      </button>
    </li>
  );
}

export function ActivityTimeline({
  entries,
  limit = 50,
  onSelect,
  title = "Activity",
}: ActivityTimelineProps) {
  const [severity, setSeverity] = useState<ActivitySeverity | undefined>(
    undefined,
  );
  const [sortLoudest, setSortLoudest] = useState(false);
  const counts = useMemo(() => severityCounts(entries), [entries]);
  const lastSequence = entries.reduce(
    (max, entry) => Math.max(max, entry.sequence),
    0,
  );
  const window = useMemo(
    () =>
      activityWindow(entries, {
        sequence: Math.max(0, lastSequence - limit),
        limit,
        severity,
      }),
    [entries, lastSequence, limit, severity],
  );
  const ordered = sortLoudest ? sortBySeverity(window) : window;
  const groups = groupBySequence(ordered);

  return (
    <div className="v5-tl-root">
      <header className="v5-tl-head">
        <strong>{title}</strong>
        <button
          type="button"
          className="v5-tl-sort"
          aria-pressed={sortLoudest}
          onClick={() => setSortLoudest(!sortLoudest)}
        >
          {sortLoudest ? "Loudest first" : "Newest first"}
        </button>
      </header>
      <div className="v5-tl-filters">
        {(Object.keys(counts) as ActivitySeverity[]).map((key) => (
          <SeverityChip
            key={key}
            severity={key}
            active={severity === key}
            count={counts[key]}
            onClick={() => setSeverity(severity === key ? undefined : key)}
          />
        ))}
      </div>
      <div className="v5-tl-body v5-scroll">
        {groups.map((group) => (
          <section className="v5-tl-group" key={group.day}>
            <h4 className="v5-tl-group-title">{group.day}</h4>
            <ol className="v5-tl-list">
              {group.entries.map((entry) => (
                <EntryRow
                  key={entry.sequence}
                  entry={entry}
                  onSelect={onSelect}
                />
              ))}
            </ol>
          </section>
        ))}
        {ordered.length === 0 && (
          <div className="v5-tl-empty">
            <strong>No activity</strong>
            <span>Events appear here as you work.</span>
          </div>
        )}
      </div>
      <footer className="v5-tl-foot">
        Showing {ordered.length} of {entries.length} events
      </footer>
    </div>
  );
}

export function loudestSeverity(
  entries: ActivityEntry[],
): ActivitySeverity | undefined {
  const counts = severityCounts(entries);
  return (Object.keys(counts) as ActivitySeverity[]).sort(
    (left, right) => counts[right] - counts[left],
  )[0];
}

export function timelineSummary(entries: ActivityEntry[]): string {
  const counts = severityCounts(entries);
  return `${entries.length} events · ${counts.warning} warnings · ${counts.error} errors`;
}
