import { shortChecksum } from "./format";
import {
  DIFF_STATUSES,
  isDiffSortField,
  isDiffStatus,
  type DiffEntry,
  type DiffStatus,
  type Severity,
  type Snapshot,
  type SnapshotDiff,
  type SnapshotEntry,
} from "./types";

export interface ChecksumRecord {
  checksum: string;
  size: number;
  revision?: number | null;
}

export interface DiffStats {
  total: number;
  added: number;
  removed: number;
  changed: number;
  unchanged: number;
  changedCount: number;
  bytesAdded: number;
  bytesRemoved: number;
  bytesDelta: number;
}

export interface DiffFilter {
  status?: DiffStatus;
  query?: string;
  pathPrefix?: string;
  onlyChanges?: boolean;
  limit?: number;
}

export interface DiffLineParts {
  marker: string;
  path: string;
  beforeText: string;
  afterText: string;
  status: DiffStatus;
}

export function toChecksumMap(
  input: ReadonlyMap<string, ChecksumRecord> | Record<string, ChecksumRecord>,
): Map<string, ChecksumRecord> {
  if (input instanceof Map) {
    return new Map(
      [...input.entries()].map(([path, record]) => [path, { ...record }]),
    );
  }
  return new Map(
    Object.entries(input).map(([path, record]) => [path, { ...record }]),
  );
}

export function toSnapshotEntryMap(
  input: ReadonlyMap<string, ChecksumRecord> | Record<string, ChecksumRecord>,
): Map<string, SnapshotEntry> {
  const records = toChecksumMap(input);
  return new Map(
    [...records.entries()].map(([path, record]) => [
      path,
      {
        path,
        checksum: record.checksum,
        size: record.size,
        revision: record.revision ?? null,
      },
    ]),
  );
}

export function entryStatus(
  before: ChecksumRecord | null | undefined,
  after: ChecksumRecord | null | undefined,
): DiffStatus {
  if (before && !after) return "removed";
  if (!before && after) return "added";
  if (
    before === null ||
    before === undefined ||
    after === null ||
    after === undefined
  ) {
    return "unchanged";
  }
  if (before.checksum !== after.checksum || before.size !== after.size) {
    return "changed";
  }
  return "unchanged";
}

export function computeDiff(
  before: ReadonlyMap<string, ChecksumRecord> | Record<string, ChecksumRecord>,
  after: ReadonlyMap<string, ChecksumRecord> | Record<string, ChecksumRecord>,
): DiffEntry[] {
  const left = toSnapshotEntryMap(before);
  const right = toSnapshotEntryMap(after);
  const paths = [...new Set([...left.keys(), ...right.keys()])].sort();
  const entries: DiffEntry[] = [];
  for (const path of paths) {
    const beforeEntry = left.get(path) ?? null;
    const afterEntry = right.get(path) ?? null;
    const status = entryStatus(
      beforeEntry === null
        ? null
        : {
            checksum: beforeEntry.checksum,
            size: beforeEntry.size,
            revision: beforeEntry.revision,
          },
      afterEntry === null
        ? null
        : {
            checksum: afterEntry.checksum,
            size: afterEntry.size,
            revision: afterEntry.revision,
          },
    );
    entries.push({
      path,
      before: beforeEntry,
      after: afterEntry,
      status,
    });
  }
  return entries;
}

export function computeDiffFromSnapshots(
  before: Snapshot,
  after: Snapshot,
): SnapshotDiff {
  const entries = computeDiff(
    new Map(before.entries.map((entry) => [entry.path, entry])),
    new Map(after.entries.map((entry) => [entry.path, entry])),
  );
  return { ...groupDiff(entries), snapshotId: after.id };
}

export function groupDiff(entries: DiffEntry[], snapshotId = ""): SnapshotDiff {
  const diff: SnapshotDiff = {
    snapshotId,
    added: [],
    removed: [],
    changed: [],
    unchanged: [],
  };
  for (const entry of entries) {
    diff[entry.status].push(entry);
  }
  return diff;
}

export function flattenDiff(diff: SnapshotDiff): DiffEntry[] {
  return [...diff.added, ...diff.removed, ...diff.changed, ...diff.unchanged];
}

export function diffStats(entries: DiffEntry[]): DiffStats {
  const stats: DiffStats = {
    total: entries.length,
    added: 0,
    removed: 0,
    changed: 0,
    unchanged: 0,
    changedCount: 0,
    bytesAdded: 0,
    bytesRemoved: 0,
    bytesDelta: 0,
  };
  for (const entry of entries) {
    stats[entry.status] += 1;
    if (entry.status !== "unchanged") stats.changedCount += 1;
    if (entry.after) stats.bytesAdded += entry.after.size;
    if (entry.before) stats.bytesRemoved += entry.before.size;
  }
  stats.bytesDelta = stats.bytesAdded - stats.bytesRemoved;
  return stats;
}

export function diffStatsForSnapshot(diff: SnapshotDiff): DiffStats {
  return diffStats(flattenDiff(diff));
}

export function filterDiff(
  entries: DiffEntry[],
  filter: DiffFilter = {},
): DiffEntry[] {
  const query = (filter.query ?? "").trim().toLowerCase();
  const prefix = (filter.pathPrefix ?? "").trim().toLowerCase();
  const result = entries.filter((entry) => {
    if (filter.status !== undefined && entry.status !== filter.status) {
      return false;
    }
    if (filter.onlyChanges === true && entry.status === "unchanged") {
      return false;
    }
    if (prefix.length > 0 && !entry.path.toLowerCase().startsWith(prefix)) {
      return false;
    }
    if (query.length > 0) {
      const haystack = [
        entry.path,
        entry.before?.checksum ?? "",
        entry.after?.checksum ?? "",
        entry.status,
      ]
        .join(" ")
        .toLowerCase();
      if (!haystack.includes(query)) return false;
    }
    return true;
  });
  return filter.limit === undefined
    ? result
    : result.slice(0, Math.max(0, filter.limit));
}

export function sortDiff(
  entries: DiffEntry[],
  field: string = "path",
  direction: "asc" | "desc" = "asc",
): DiffEntry[] {
  const key = isDiffSortField(field) ? field : "path";
  const sign = direction === "desc" ? -1 : 1;
  return [...entries].sort((left, right) => {
    let comparison = 0;
    if (key === "path") {
      comparison = left.path.localeCompare(right.path);
    } else if (key === "status") {
      comparison =
        DIFF_STATUSES.indexOf(left.status) -
        DIFF_STATUSES.indexOf(right.status);
    } else if (key === "sizeDelta") {
      comparison = sizeDelta(left) - sizeDelta(right);
    } else if (key === "checksum") {
      const leftDigest = left.after?.checksum ?? left.before?.checksum ?? "";
      const rightDigest = right.after?.checksum ?? right.before?.checksum ?? "";
      comparison = leftDigest.localeCompare(rightDigest);
    } else {
      const leftRevision = left.after?.revision ?? left.before?.revision ?? -1;
      const rightRevision =
        right.after?.revision ?? right.before?.revision ?? -1;
      comparison = leftRevision - rightRevision;
    }
    return sign * (comparison || left.path.localeCompare(right.path));
  });
}

export function sizeDelta(entry: DiffEntry): number {
  return (entry.after?.size ?? 0) - (entry.before?.size ?? 0);
}

export function revisionDelta(entry: DiffEntry): number | null {
  if (entry.before?.revision === null || entry.after?.revision === null)
    return null;
  if (
    entry.before?.revision === undefined ||
    entry.after?.revision === undefined
  ) {
    return null;
  }
  return entry.after.revision - entry.before.revision;
}

export function checksumChanged(entry: DiffEntry): boolean {
  if (entry.before === null || entry.after === null) return true;
  return entry.before.checksum !== entry.after.checksum;
}

export function sizeChanged(entry: DiffEntry): boolean {
  if (entry.before === null || entry.after === null) return true;
  return entry.before.size !== entry.after.size;
}

export function diffLineParts(entry: DiffEntry): DiffLineParts {
  const marker =
    entry.status === "added"
      ? "+"
      : entry.status === "removed"
        ? "−"
        : entry.status === "changed"
          ? "~"
          : " ";
  const beforeText =
    entry.before === null
      ? "(absent)"
      : `${shortChecksum(entry.before.checksum, 8, 0)} ${entry.before.size}B`;
  const afterText =
    entry.after === null
      ? "(absent)"
      : `${shortChecksum(entry.after.checksum, 8, 0)} ${entry.after.size}B`;
  return {
    marker,
    path: entry.path,
    beforeText,
    afterText,
    status: entry.status,
  };
}

export function renderDiffLine(entry: DiffEntry): string {
  const parts = diffLineParts(entry);
  const delta = sizeDelta(entry);
  const suffix =
    entry.status === "changed" ? ` (${delta >= 0 ? "+" : ""}${delta}B)` : "";
  return `${parts.marker} ${parts.path}  ${parts.beforeText} → ${parts.afterText}${suffix}`;
}

export function renderDiffBlock(entries: DiffEntry[], limit = 20): string {
  const shown = entries.slice(0, Math.max(0, limit));
  const lines = shown.map(renderDiffLine);
  if (entries.length > shown.length)
    lines.push(`… ${entries.length - shown.length} more`);
  return lines.join("\n");
}

export function diffPaths(entries: DiffEntry[]): string[] {
  return entries.map((entry) => entry.path).sort();
}

export function changedPaths(entries: DiffEntry[]): string[] {
  return entries
    .filter((entry) => entry.status !== "unchanged")
    .map((entry) => entry.path)
    .sort();
}

export function hasChanges(entries: DiffEntry[]): boolean {
  return entries.some((entry) => entry.status !== "unchanged");
}

export function diffIsNoop(diff: SnapshotDiff): boolean {
  return (
    diff.added.length === 0 &&
    diff.removed.length === 0 &&
    diff.changed.length === 0
  );
}

export function diffCountByStatus(
  entries: DiffEntry[],
): Record<DiffStatus, number> {
  const counts: Record<DiffStatus, number> = {
    added: 0,
    removed: 0,
    changed: 0,
    unchanged: 0,
  };
  for (const entry of entries) counts[entry.status] += 1;
  return counts;
}

export function diffByStatus(
  entries: DiffEntry[],
): Map<DiffStatus, DiffEntry[]> {
  const groups = new Map<DiffStatus, DiffEntry[]>();
  for (const status of DIFF_STATUSES) groups.set(status, []);
  for (const entry of entries) groups.get(entry.status)?.push(entry);
  return groups;
}

export function diffSeverity(entry: DiffEntry): Severity {
  if (entry.status === "removed") return "critical";
  if (entry.status === "changed") {
    if (checksumChanged(entry) && sizeChanged(entry)) return "error";
    return "warning";
  }
  if (entry.status === "added") return "info";
  return "info";
}

export function diffSignature(diff: SnapshotDiff): string {
  const parts = [
    diff.snapshotId,
    ...flattenDiff(diff).map(
      (entry) =>
        `${entry.status}:${entry.path}:${entry.before?.checksum ?? "-"}:${entry.after?.checksum ?? "-"}`,
    ),
  ];
  return parts.join("|");
}

export function mergeDiffs(
  left: SnapshotDiff,
  right: SnapshotDiff,
): SnapshotDiff {
  const grouped = groupDiff(
    [...flattenDiff(left), ...flattenDiff(right)],
    left.snapshotId || right.snapshotId,
  );
  return grouped;
}

export function diffContainsPath(entries: DiffEntry[], path: string): boolean {
  return entries.some((entry) => entry.path === path);
}

export function diffEntryKey(entry: DiffEntry): string {
  return `${entry.status}:${entry.path}`;
}

export function diffUnique(entries: DiffEntry[]): DiffEntry[] {
  const seen = new Set<string>();
  return entries.filter((entry) => {
    const key = diffEntryKey(entry);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

export function diffSummary(entries: DiffEntry[]): string {
  const stats = diffStats(entries);
  const pieces: string[] = [];
  if (stats.added > 0) pieces.push(`${stats.added} added`);
  if (stats.removed > 0) pieces.push(`${stats.removed} removed`);
  if (stats.changed > 0) pieces.push(`${stats.changed} changed`);
  if (stats.unchanged > 0) pieces.push(`${stats.unchanged} unchanged`);
  return pieces.length === 0 ? "no differences" : pieces.join(", ");
}

export function diffByteTotal(entries: DiffEntry[]): {
  before: number;
  after: number;
} {
  return entries.reduce(
    (totals, entry) => ({
      before: totals.before + (entry.before?.size ?? 0),
      after: totals.after + (entry.after?.size ?? 0),
    }),
    { before: 0, after: 0 },
  );
}

export function diffChecksumMap(entries: DiffEntry[]): Map<string, string> {
  const map = new Map<string, string>();
  for (const entry of entries) {
    const digest = entry.after?.checksum ?? entry.before?.checksum;
    if (digest !== undefined) map.set(entry.path, digest);
  }
  return map;
}

export function diffValidate(entries: DiffEntry[]): string[] {
  const issues: string[] = [];
  const seen = new Set<string>();
  for (const entry of entries) {
    if (!isDiffStatus(entry.status)) issues.push(`bad status at ${entry.path}`);
    if (entry.before === null && entry.after === null) {
      issues.push(`empty diff entry at ${entry.path}`);
    }
    if (entry.before && entry.before.path !== entry.path) {
      issues.push(`before path mismatch at ${entry.path}`);
    }
    if (entry.after && entry.after.path !== entry.path) {
      issues.push(`after path mismatch at ${entry.path}`);
    }
    if (entry.before !== null && entry.after !== null) {
      const expected = entryStatus(
        {
          checksum: entry.before.checksum,
          size: entry.before.size,
          revision: entry.before.revision,
        },
        {
          checksum: entry.after.checksum,
          size: entry.after.size,
          revision: entry.after.revision,
        },
      );
      if (expected !== entry.status) {
        issues.push(`status mismatch at ${entry.path}: expected ${expected}`);
      }
    }
    const key = diffEntryKey(entry);
    if (seen.has(key)) issues.push(`duplicate entry at ${entry.path}`);
    seen.add(key);
  }
  return issues;
}

export function diffCompact(entries: DiffEntry[], max: number): DiffEntry[] {
  if (max < 0) throw new Error("max must be non-negative");
  if (entries.length <= max) return [...entries];
  return [...entries.slice(0, max), ...entries.slice(-Math.max(0, max - 1))];
}

export function diffPrefixGroups(
  entries: DiffEntry[],
): Map<string, DiffEntry[]> {
  const groups = new Map<string, DiffEntry[]>();
  for (const entry of entries) {
    const prefix = entry.path.split("/")[0] || "(root)";
    const group = groups.get(prefix) ?? [];
    group.push(entry);
    groups.set(prefix, group);
  }
  return new Map(
    [...groups.entries()].sort(([left], [right]) => left.localeCompare(right)),
  );
}

export function diffLabel(entry: DiffEntry): string {
  const verb =
    entry.status === "added"
      ? "Added"
      : entry.status === "removed"
        ? "Removed"
        : entry.status === "changed"
          ? "Changed"
          : "Unchanged";
  return `${verb} ${entry.path}`;
}

export function diffAriaLabel(
  entry: DiffEntry,
  index: number,
  total: number,
): string {
  return `${diffLabel(entry)}, row ${index + 1} of ${total}, ${diffSeverity(entry)} impact`;
}

export function diffFromEntryMap(
  entries: Map<string, ChecksumRecord>,
  ids: { snapshotId?: string } = {},
): SnapshotDiff {
  return groupDiff(computeDiff(entries, entries), ids.snapshotId ?? "");
}

export function diffApplyFilterGroups(entries: DiffEntry[]): {
  changes: DiffEntry[];
  stable: DiffEntry[];
} {
  return {
    changes: entries.filter((entry) => entry.status !== "unchanged"),
    stable: entries.filter((entry) => entry.status === "unchanged"),
  };
}

export function diffRevisionRange(
  entries: DiffEntry[],
): { min: number; max: number } | null {
  const revisions = entries
    .flatMap((entry) => [entry.before?.revision, entry.after?.revision])
    .filter((value): value is number => typeof value === "number");
  if (revisions.length === 0) return null;
  return { min: Math.min(...revisions), max: Math.max(...revisions) };
}

export function diffChecksumCoverage(entries: DiffEntry[]): number {
  if (entries.length === 0) return 1;
  const covered = entries.filter(
    (entry) =>
      (entry.before === null || entry.before.checksum.length > 0) &&
      (entry.after === null || entry.after.checksum.length > 0),
  ).length;
  return covered / entries.length;
}

export function diffSortOptions(): string[] {
  return [...DIFF_STATUSES, "path", "sizeDelta", "checksum", "revision"];
}

export function diffEntryChecksums(entry: DiffEntry): string[] {
  const values: string[] = [];
  if (entry.before) values.push(entry.before.checksum);
  if (entry.after) values.push(entry.after.checksum);
  return values;
}

export function diffEntrySizes(entry: DiffEntry): [number, number] {
  return [entry.before?.size ?? 0, entry.after?.size ?? 0];
}

export function diffHasStatus(
  entries: DiffEntry[],
  status: DiffStatus,
): boolean {
  return entries.some((entry) => entry.status === status);
}

export function diffWithStatus(
  entries: DiffEntry[],
  status: DiffStatus,
): DiffEntry[] {
  return entries.filter((entry) => entry.status === status);
}

export function diffWithoutStatus(
  entries: DiffEntry[],
  status: DiffStatus,
): DiffEntry[] {
  return entries.filter((entry) => entry.status !== status);
}

export function diffToggleStatus(
  entry: DiffEntry,
  status: DiffStatus,
): DiffEntry {
  return entry.status === status ? entry : { ...entry, status };
}

export function diffRewritePaths(
  entries: DiffEntry[],
  prefix: string,
): DiffEntry[] {
  const clean = prefix.replace(/\/+$/, "");
  return entries.map((entry) => ({
    ...entry,
    path: `${clean}/${entry.path}`.replace(/^\/+/, ""),
    before: entry.before
      ? {
          ...entry.before,
          path: `${clean}/${entry.before.path}`.replace(/^\/+/, ""),
        }
      : null,
    after: entry.after
      ? {
          ...entry.after,
          path: `${clean}/${entry.after.path}`.replace(/^\/+/, ""),
        }
      : null,
  }));
}

export function diffLimitBytes(
  entries: DiffEntry[],
  maxBytes: number,
): DiffEntry[] {
  let used = 0;
  const result: DiffEntry[] = [];
  for (const entry of entries) {
    const bytes = Math.max(entry.before?.size ?? 0, entry.after?.size ?? 0);
    if (used + bytes > maxBytes) break;
    used += bytes;
    result.push(entry);
  }
  return result;
}

export function diffStatusGlyph(status: DiffStatus): string {
  return diffLineParts({
    path: "",
    before: null,
    after: null,
    status,
  }).marker;
}

export function diffEquals(left: DiffEntry, right: DiffEntry): boolean {
  return (
    left.path === right.path &&
    left.status === right.status &&
    left.before?.checksum === right.before?.checksum &&
    left.before?.size === right.before?.size &&
    left.after?.checksum === right.after?.checksum &&
    left.after?.size === right.after?.size
  );
}

export function diffMergeChanges(
  entries: DiffEntry[],
  other: DiffEntry[],
): DiffEntry[] {
  const merged = new Map<string, DiffEntry>();
  for (const entry of [...entries, ...other]) {
    merged.set(entry.path, entry);
  }
  return [...merged.values()].sort((left, right) =>
    left.path.localeCompare(right.path),
  );
}
