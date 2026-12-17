/**
 * Calendar heatmap buckets derived from the ISO date strings carried by
 * events. The module never consults the wall clock: weeks span the observed
 * date range only.
 */

import {
  ActivityEvent,
  ActivityHeatmap,
  HEAT_LEVELS,
  HeatCell,
  WEEKDAY_LABELS,
  addDays,
  dateFromDayNumber,
  dayNumber,
  formatDate,
  heatLevel,
  parseDateText,
  weekdayIndex,
} from "./types";
import { sortEvents } from "./timeline";

function sortedRecord(values: Record<string, number>): Record<string, number> {
  const result: Record<string, number> = {};
  for (const key of Object.keys(values).sort()) result[key] = values[key];
  return result;
}

export function buildHeatmap(
  events: readonly ActivityEvent[],
): ActivityHeatmap {
  const ordered = sortEvents(events);
  const buckets = new Map<string, ActivityEvent[]>();
  let undated = 0;
  for (const event of ordered) {
    if (event.date === "") {
      undated += 1;
      continue;
    }
    const bucket = buckets.get(event.date);
    if (bucket === undefined) buckets.set(event.date, [event]);
    else bucket.push(event);
  }
  const dates = [...buckets.keys()].sort();
  const maxCount = dates.reduce(
    (best, key) => Math.max(best, (buckets.get(key) as ActivityEvent[]).length),
    0,
  );
  const weekdayTotals = [0, 0, 0, 0, 0, 0, 0];
  const cells: HeatCell[] = dates.map((date) => {
    const entries = buckets.get(date) as ActivityEvent[];
    const bySeverity: Record<string, number> = {};
    for (const entry of entries) {
      bySeverity[entry.severity] = (bySeverity[entry.severity] ?? 0) + 1;
    }
    weekdayTotals[weekdayIndex(parseDateText(date))] += entries.length;
    return {
      date,
      count: entries.length,
      level: heatLevel(entries.length, maxCount),
      firstSequence: entries[0].sequence,
      lastSequence: entries[entries.length - 1].sequence,
      bySeverity: sortedRecord(bySeverity),
    };
  });
  let peakDate = "";
  let peakCount = 0;
  for (const cell of cells) {
    if (cell.count > peakCount) {
      peakCount = cell.count;
      peakDate = cell.date;
    }
  }
  return {
    cells,
    maxCount,
    total: cells.reduce((sum, cell) => sum + cell.count, 0),
    undated,
    weekdayTotals,
    peakDate,
  };
}

export function calendarWeeks(heatmap: ActivityHeatmap): (string | null)[][] {
  if (heatmap.cells.length === 0) return [];
  const first = parseDateText(heatmap.cells[0].date);
  const last = parseDateText(heatmap.cells[heatmap.cells.length - 1].date);
  const start = addDays(first, -weekdayIndex(first));
  const known = new Set(heatmap.cells.map((cell) => cell.date));
  const rows: (string | null)[][] = [];
  for (let cursor = dayNumber(start); cursor <= dayNumber(last); cursor += 7) {
    const row: (string | null)[] = [];
    for (let offset = 0; offset < 7; offset += 1) {
      const day = dateFromDayNumber(cursor + offset);
      const text = formatDate(day);
      row.push(known.has(text) ? text : null);
    }
    rows.push(row);
  }
  return rows;
}

export function heatmapCell(
  heatmap: ActivityHeatmap,
  date: string,
): HeatCell | null {
  return heatmap.cells.find((cell) => cell.date === date) ?? null;
}

export function heatmapDates(heatmap: ActivityHeatmap): string[] {
  return heatmap.cells.map((cell) => cell.date);
}

export function weekdayLabel(index: number): string {
  return WEEKDAY_LABELS[((index % 7) + 7) % 7];
}

export function intensityLabel(level: number): string {
  const clamped = Math.max(0, Math.min(HEAT_LEVELS, Math.round(level)));
  if (clamped === 0) return "no activity";
  if (clamped === 1) return "low activity";
  if (clamped === 2) return "moderate activity";
  if (clamped === 3) return "high activity";
  return "peak activity";
}

export function busiestWeekday(heatmap: ActivityHeatmap): string {
  let best = 0;
  for (let index = 1; index < heatmap.weekdayTotals.length; index += 1) {
    if (heatmap.weekdayTotals[index] > heatmap.weekdayTotals[best]) {
      best = index;
    }
  }
  return heatmap.weekdayTotals[best] === 0 ? "" : weekdayLabel(best);
}
