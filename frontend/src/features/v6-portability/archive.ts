/**
 * Pure archive logic: manifest inspection, restore diffing, merge previews.
 *
 * Every function is deterministic and side-effect free so the wizard, the
 * components and the node:test suite share exactly one implementation. The
 * classification rules mirror the Python service: archive revisions that are
 * newer than local ones fast-forward, everything else needs a human decision.
 */

import {
  DEFAULT_COLLECTION,
  DEFAULT_RESTORE_POLICY,
  DiffKind,
  FORMAT_NAME,
  FORMAT_VERSION,
  MergeStrategy,
  ResolutionStrategy,
  VAULT_SCHEMA,
  canonicalJson,
  comparePaths,
  isCollectionName,
  isSha256,
  normalizePath,
  parseEntryKind,
  previewChecksum,
  schemaGeneration,
  sortByPath,
  type Archive,
  type ArchiveDocument,
  type ArchiveEntry,
  type ArchiveManifest,
  type ArchiveSummary,
  type LocalDocument,
  type MergeConflict,
  type MergeStrategy as MergeStrategyType,
  type ResolutionStrategy as ResolutionStrategyType,
  type RestoreCounts,
  type RestoreEntry,
  type RestorePlan,
  type RestorePolicy,
  type ValidationIssue,
  issue,
} from "./types";

export interface SchemaCompatibility {
  level: "ok" | "upgrade" | "incompatible";
  message: string;
  source: number;
  target: number;
}

export interface MergeRow {
  path: string;
  outcome: "left-only" | "right-only" | "identical" | "conflict";
  resolution: MergeStrategyType | null;
  leftPath: string;
  rightPath: string;
}

export interface MergePreview {
  rows: readonly MergeRow[];
  conflicts: readonly MergeConflict[];
  paths: readonly string[];
  merged: number;
}

const EMPTY_COUNTS: RestoreCounts = {
  added: 0,
  removed: 0,
  changed: 0,
  unchanged: 0,
  conflict: 0,
};

/** Index manifest entries by path. */
export function manifestIndex(
  manifest: ArchiveManifest,
): Map<string, ArchiveEntry> {
  const index = new Map<string, ArchiveEntry>();
  for (const entry of manifest.entries) {
    if (!index.has(entry.path)) index.set(entry.path, entry);
  }
  return index;
}

/** Index archive documents by path. */
export function documentIndex(archive: Archive): Map<string, ArchiveDocument> {
  const index = new Map<string, ArchiveDocument>();
  for (const document of archive.documents) {
    if (!index.has(document.path)) index.set(document.path, document);
  }
  return index;
}

/** Index local documents by path. */
export function localIndex(
  documents: readonly LocalDocument[],
): Map<string, LocalDocument> {
  const index = new Map<string, LocalDocument>();
  for (const document of documents) {
    if (!index.has(document.path)) index.set(document.path, document);
  }
  return index;
}

/** Return sorted collection names referenced by a manifest. */
export function entryCollections(manifest: ArchiveManifest): string[] {
  return [...new Set(manifest.entries.map((entry) => entry.collection))].sort();
}

/** Return manifest entries filtered by collection selection. */
export function filterEntries(
  manifest: ArchiveManifest,
  collections: readonly string[],
): ArchiveEntry[] {
  if (collections.length === 0) return [...manifest.entries];
  const selected = new Set(collections);
  return manifest.entries.filter((entry) => selected.has(entry.collection));
}

/** Sum the canonical sizes of a manifest's entries. */
export function totalSize(manifest: ArchiveManifest): number {
  return manifest.entries.reduce((sum, entry) => sum + entry.size, 0);
}

/** Return paths that appear more than once in an entry list. */
export function duplicatePaths(entries: readonly ArchiveEntry[]): string[] {
  const seen = new Set<string>();
  const duplicates = new Set<string>();
  for (const entry of entries) {
    if (seen.has(entry.path)) duplicates.add(entry.path);
    seen.add(entry.path);
  }
  return [...duplicates].sort(comparePaths);
}

/** Build the compact summary shown above the diff table. */
export function archiveSummary(archive: Archive): ArchiveSummary {
  return {
    label: archive.manifest.label,
    sequence: archive.manifest.sequence,
    version: archive.manifest.version,
    schema: archive.manifest.schema,
    checksum: archive.manifest.checksum,
    documents: archive.documents.length,
    entries: archive.manifest.entries.length,
    collections: entryCollections(archive.manifest),
    size: totalSize(archive.manifest),
  };
}

/** Compare an archive schema with the vault schema. */
export function schemaCompatibility(
  archiveSchema: string,
  vaultSchema: string = VAULT_SCHEMA,
): SchemaCompatibility {
  const source = schemaGeneration(archiveSchema);
  const target = schemaGeneration(vaultSchema);
  if (source > target) {
    return {
      level: "incompatible",
      message: `Archive schema ${archiveSchema} is newer than vault schema ${vaultSchema}`,
      source,
      target,
    };
  }
  if (source < target) {
    return {
      level: "upgrade",
      message: `Archive schema ${archiveSchema} will be upgraded to ${vaultSchema}`,
      source,
      target,
    };
  }
  return { level: "ok", message: "Schema matches the vault", source, target };
}

/** Validate a manifest as far as the client can without document bodies. */
export function manifestIssues(
  manifest: ArchiveManifest,
  vaultSchema: string = VAULT_SCHEMA,
): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  if (manifest.format !== FORMAT_NAME) {
    issues.push(
      issue(
        "invalid_format",
        `Unknown archive format: ${manifest.format}`,
        "format",
      ),
    );
  }
  if (manifest.version !== `v${FORMAT_VERSION}`) {
    issues.push(
      issue(
        "unsupported_format",
        `Archive version ${manifest.version} is not the current v${FORMAT_VERSION}`,
        "manifest.version",
      ),
    );
  }
  try {
    const compatibility = schemaCompatibility(manifest.schema, vaultSchema);
    if (compatibility.level === "incompatible") {
      issues.push(
        issue("incompatible_schema", compatibility.message, "manifest.schema"),
      );
    } else if (compatibility.level === "upgrade") {
      issues.push(
        issue("schema_upgrade", compatibility.message, "manifest.schema"),
      );
    }
  } catch (error) {
    issues.push(
      issue(
        "invalid_schema",
        error instanceof Error ? error.message : "Invalid schema",
        "manifest.schema",
      ),
    );
  }
  if (!isSha256(manifest.checksum)) {
    issues.push(
      issue(
        "invalid_digest",
        "Manifest checksum must be a SHA-256 digest",
        "manifest.checksum",
      ),
    );
  }
  for (const path of duplicatePaths(manifest.entries)) {
    issues.push(
      issue("duplicate_path", `Duplicate manifest path: ${path}`, path),
    );
  }
  const sorted = [...manifest.entries].sort((left, right) =>
    comparePaths(left.path, right.path),
  );
  if (
    sorted.some((entry, index) => entry.path !== manifest.entries[index]?.path)
  ) {
    issues.push(
      issue(
        "unsorted_entries",
        "Manifest entries are not sorted by path",
        "manifest.entries",
      ),
    );
  }
  for (const entry of manifest.entries) {
    try {
      normalizePath(entry.path);
    } catch (error) {
      issues.push(
        issue(
          "invalid_path",
          error instanceof Error ? error.message : "Invalid path",
          entry.path,
        ),
      );
    }
    if (!isSha256(entry.sha256)) {
      issues.push(
        issue(
          "invalid_digest",
          `Invalid entry digest: ${entry.path}`,
          entry.path,
        ),
      );
    }
    if (!Number.isInteger(entry.size) || entry.size < 0) {
      issues.push(
        issue("invalid_value", `Invalid entry size: ${entry.path}`, entry.path),
      );
    }
    if (!Number.isInteger(entry.revision) || entry.revision < 1) {
      issues.push(
        issue(
          "invalid_value",
          `Invalid entry revision: ${entry.path}`,
          entry.path,
        ),
      );
    }
    if (!isCollectionName(entry.collection)) {
      issues.push(
        issue(
          "invalid_value",
          `Invalid entry collection: ${entry.collection}`,
          entry.path,
        ),
      );
    }
    try {
      parseEntryKind(entry.kind);
    } catch {
      issues.push(
        issue("invalid_value", `Invalid entry kind: ${entry.kind}`, entry.path),
      );
    }
  }
  return issues;
}

/** Return whether a manifest has no blocking issues (upgrade notices allowed). */
export function manifestIsUsable(
  manifest: ArchiveManifest,
  vaultSchema: string = VAULT_SCHEMA,
): boolean {
  return manifestIssues(manifest, vaultSchema).every(
    (entry) => entry.code === "schema_upgrade",
  );
}

/** Classify one path between a local document and a manifest entry. */
export function classifyDiff(
  local: LocalDocument | undefined,
  entry: ArchiveEntry | undefined,
): DiffKind {
  if (local === undefined && entry === undefined) return DiffKind.UNCHANGED;
  if (local === undefined) return DiffKind.ADDED;
  if (entry === undefined) return DiffKind.REMOVED;
  if (local.sha256 === entry.sha256) return DiffKind.UNCHANGED;
  if (entry.revision > local.revision) return DiffKind.CHANGED;
  return DiffKind.CONFLICT;
}

/** Build restore rows between the local vault and an archive manifest. */
export function diffManifest(
  local: readonly LocalDocument[],
  manifest: ArchiveManifest,
): RestoreEntry[] {
  const localMap = localIndex(local);
  const entryMap = manifestIndex(manifest);
  const paths = [...new Set([...localMap.keys(), ...entryMap.keys()])].sort(
    comparePaths,
  );
  return paths.map((path) => {
    const localDocument = localMap.get(path);
    const entry = entryMap.get(path);
    return {
      path,
      kind: classifyDiff(localDocument, entry),
      collection:
        entry?.collection ?? localDocument?.collection ?? DEFAULT_COLLECTION,
      localSha256: localDocument?.sha256 ?? "",
      archiveSha256: entry?.sha256 ?? "",
      localRevision: localDocument?.revision ?? 0,
      archiveRevision: entry?.revision ?? 0,
      resolution: null,
      targetPath: path,
    };
  });
}

function countKinds(entries: readonly RestoreEntry[]): RestoreCounts {
  const counts: RestoreCounts = { ...EMPTY_COUNTS };
  for (const entry of entries) counts[entry.kind] += 1;
  return counts;
}

function summarize(counts: RestoreCounts, pending: number): string {
  const parts = (Object.keys(counts) as (keyof RestoreCounts)[])
    .filter((kind) => counts[kind] > 0)
    .map((kind) => `${counts[kind]} ${kind}`);
  const text = parts.length > 0 ? parts.join(", ") : "empty";
  return pending > 0 ? `${text}; ${pending} unresolved` : text;
}

/** Assemble a RestorePlan value from classified rows. */
export function buildPlan(
  entries: readonly RestoreEntry[],
  policy: RestorePolicy = DEFAULT_RESTORE_POLICY,
  schema: string = VAULT_SCHEMA,
): RestorePlan {
  const sorted = sortByPath(entries);
  const counts = countKinds(sorted);
  const pending = sorted.filter(
    (entry) => entry.kind === DiffKind.CONFLICT && entry.resolution === null,
  ).length;
  const hasChanges = sorted.some(
    (entry) =>
      entry.kind === DiffKind.ADDED ||
      entry.kind === DiffKind.CHANGED ||
      entry.kind === DiffKind.CONFLICT,
  );
  return {
    entries: sorted,
    counts,
    total: sorted.length,
    pending,
    ready: pending === 0,
    hasChanges,
    summary: summarize(counts, pending),
    policy,
    schema,
    checksum: previewChecksum(canonicalJson(sorted)),
  };
}

/** Return the plan row for a path, if any. */
export function planEntry(
  plan: RestorePlan,
  path: string,
): RestoreEntry | undefined {
  return plan.entries.find((entry) => entry.path === path);
}

/** Return conflicting rows, resolved or not. */
export function planConflicts(plan: RestorePlan): RestoreEntry[] {
  return plan.entries.filter((entry) => entry.kind === DiffKind.CONFLICT);
}

/** Return conflicting rows that still need a decision. */
export function pendingConflicts(plan: RestorePlan): RestoreEntry[] {
  return plan.entries.filter(
    (entry) => entry.kind === DiffKind.CONFLICT && entry.resolution === null,
  );
}

/** Resolve one conflict, returning a new plan. */
export function resolveEntry(
  plan: RestorePlan,
  path: string,
  strategy: ResolutionStrategyType,
  targetPath = "",
): RestorePlan {
  if (!plan.entries.some((entry) => entry.path === path)) {
    throw new Error(`Unknown plan path: ${path}`);
  }
  const entries = plan.entries.map((entry) => {
    if (entry.path !== path) return entry;
    if (entry.kind !== DiffKind.CONFLICT) {
      throw new Error(`Entry is not a conflict: ${path}`);
    }
    return {
      ...entry,
      resolution: strategy,
      targetPath: targetPath || entry.path,
    };
  });
  return buildPlan(entries, plan.policy, plan.schema);
}

/** Resolve every pending conflict with one strategy. */
export function resolveAll(
  plan: RestorePlan,
  strategy: ResolutionStrategyType,
): RestorePlan {
  const entries = plan.entries.map((entry) =>
    entry.kind === DiffKind.CONFLICT && entry.resolution === null
      ? { ...entry, resolution: strategy, targetPath: entry.path }
      : entry,
  );
  return buildPlan(entries, plan.policy, plan.schema);
}

/** Suggest the least surprising resolution for a conflict. */
export function suggestResolution(entry: RestoreEntry): ResolutionStrategyType {
  if (entry.localRevision > entry.archiveRevision)
    return ResolutionStrategy.KEEP_LOCAL;
  if (entry.archiveRevision > entry.localRevision)
    return ResolutionStrategy.KEEP_ARCHIVE;
  return ResolutionStrategy.RENAME_BOTH;
}

/** Validate a plan the way the backend will before applying it. */
export function planIssues(plan: RestorePlan): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  const sourcePaths = new Set(plan.entries.map((entry) => entry.path));
  const targets = new Map<string, string>();
  for (const entry of plan.entries) {
    if (
      entry.kind === DiffKind.ADDED &&
      !(entry.archiveSha256 && !entry.localSha256)
    ) {
      issues.push(
        issue(
          "invalid_value",
          "Added rows need an archive digest only",
          entry.path,
        ),
      );
    }
    if (
      entry.kind === DiffKind.REMOVED &&
      !(entry.localSha256 && !entry.archiveSha256)
    ) {
      issues.push(
        issue(
          "invalid_value",
          "Removed rows need a local digest only",
          entry.path,
        ),
      );
    }
    if (
      (entry.kind === DiffKind.CHANGED ||
        entry.kind === DiffKind.UNCHANGED ||
        entry.kind === DiffKind.CONFLICT) &&
      !(entry.localSha256 && entry.archiveSha256)
    ) {
      issues.push(
        issue("invalid_value", "Compared rows need both digests", entry.path),
      );
    }
    if (entry.kind === DiffKind.CONFLICT && entry.resolution === null) {
      issues.push(
        issue(
          "unresolved_conflict",
          `Conflict requires a resolution: ${entry.path}`,
          entry.path,
        ),
      );
    }
    if (entry.resolution !== null && entry.kind !== DiffKind.CONFLICT) {
      issues.push(
        issue("invalid_value", "Only conflicts carry a resolution", entry.path),
      );
    }
    if (
      entry.resolution === ResolutionStrategy.RENAME_BOTH &&
      entry.targetPath !== entry.path &&
      sourcePaths.has(entry.targetPath)
    ) {
      issues.push(
        issue(
          "duplicate_target",
          `Rename target collides with a plan path: ${entry.targetPath}`,
          entry.path,
        ),
      );
    }
    const existing = targets.get(entry.targetPath);
    if (existing !== undefined && existing !== entry.path) {
      issues.push(
        issue(
          "duplicate_target",
          `Two entries target the same path: ${entry.targetPath}`,
          entry.path,
        ),
      );
    }
    targets.set(entry.targetPath, entry.path);
  }
  return issues;
}

/** Return whether a plan can be applied without further input. */
export function canApply(plan: RestorePlan): boolean {
  return plan.ready && planIssues(plan).length === 0;
}

/** Build a free path by inserting a suffix and a counter on collision. */
export function uniquePath(
  path: string,
  taken: Iterable<string>,
  suffix = ".archive",
): string {
  const normalized = normalizePath(path);
  const used = new Set([...taken].map((item) => normalizePath(item)));
  if (!used.has(normalized)) return normalized;
  const dot = normalized.lastIndexOf(".");
  const slash = normalized.lastIndexOf("/");
  const hasExtension = dot > slash;
  const base = hasExtension ? normalized.slice(0, dot) : normalized;
  const tail = hasExtension ? normalized.slice(dot) : "";
  let candidate = `${base}${suffix}${tail}`;
  let counter = 1;
  while (used.has(candidate)) {
    candidate = `${base}${suffix}-${counter}${tail}`;
    counter += 1;
  }
  return candidate;
}

/** Preview a manifest merge without touching any archive. */
export function mergePreview(
  left: ArchiveManifest,
  right: ArchiveManifest,
  strategy: MergeStrategyType = MergeStrategy.KEEP_BOTH,
): MergePreview {
  const leftMap = manifestIndex(left);
  const rightMap = manifestIndex(right);
  const reserved = new Set([...leftMap.keys(), ...rightMap.keys()]);
  const taken = new Set<string>();
  const rows: MergeRow[] = [];
  const conflicts: MergeConflict[] = [];
  const mergedPaths: string[] = [];
  for (const path of [...reserved].sort(comparePaths)) {
    const leftEntry = leftMap.get(path);
    const rightEntry = rightMap.get(path);
    if (leftEntry && rightEntry && leftEntry.sha256 !== rightEntry.sha256) {
      if (strategy === MergeStrategy.PREFER_LEFT) {
        taken.add(path);
        mergedPaths.push(path);
        conflicts.push({
          path,
          leftSha256: leftEntry.sha256,
          rightSha256: rightEntry.sha256,
          resolution: strategy,
          leftPath: path,
          rightPath: "",
          keptBoth: false,
        });
        rows.push({
          path,
          outcome: "conflict",
          resolution: strategy,
          leftPath: path,
          rightPath: "",
        });
      } else if (strategy === MergeStrategy.PREFER_RIGHT) {
        taken.add(path);
        mergedPaths.push(path);
        conflicts.push({
          path,
          leftSha256: leftEntry.sha256,
          rightSha256: rightEntry.sha256,
          resolution: strategy,
          leftPath: "",
          rightPath: path,
          keptBoth: false,
        });
        rows.push({
          path,
          outcome: "conflict",
          resolution: strategy,
          leftPath: "",
          rightPath: path,
        });
      } else {
        taken.add(path);
        const rightTarget = uniquePath(path, new Set([...taken, ...reserved]));
        taken.add(rightTarget);
        mergedPaths.push(path, rightTarget);
        conflicts.push({
          path,
          leftSha256: leftEntry.sha256,
          rightSha256: rightEntry.sha256,
          resolution: strategy,
          leftPath: path,
          rightPath: rightTarget,
          keptBoth: true,
        });
        rows.push({
          path,
          outcome: "conflict",
          resolution: strategy,
          leftPath: path,
          rightPath: rightTarget,
        });
      }
      continue;
    }
    const single = leftEntry ?? rightEntry;
    if (!single) continue;
    taken.add(path);
    mergedPaths.push(path);
    rows.push({
      path,
      outcome:
        leftEntry && rightEntry
          ? "identical"
          : leftEntry
            ? "left-only"
            : "right-only",
      resolution: null,
      leftPath: leftEntry ? path : "",
      rightPath: rightEntry ? path : "",
    });
  }
  return {
    rows,
    conflicts,
    paths: mergedPaths.sort(comparePaths),
    merged: mergedPaths.length,
  };
}

/** Deep-copy a body, masking fields whose names contain sensitive tokens. */
export function redactBody(
  body: Record<string, unknown>,
  keys: readonly string[],
  replacement = "[REDACTED]",
): Record<string, unknown> {
  const tokens = keys.map((key) => key.toLowerCase()).filter(Boolean);
  const walk = (value: unknown): unknown => {
    if (Array.isArray(value)) return value.map(walk);
    if (value !== null && typeof value === "object") {
      const result: Record<string, unknown> = {};
      for (const [key, entry] of Object.entries(
        value as Record<string, unknown>,
      )) {
        const lowered = key.toLowerCase();
        result[key] = tokens.some((token) => lowered.includes(token))
          ? replacement
          : walk(entry);
      }
      return result;
    }
    return value;
  };
  const rendered = walk(body);
  return rendered !== null && typeof rendered === "object"
    ? (rendered as Record<string, unknown>)
    : {};
}

/** Count how many fields a redaction pass would mask. */
export function redactedFieldCount(
  body: Record<string, unknown>,
  keys: readonly string[],
): number {
  const rendered = redactBody(body, keys, "\u0000");
  const count = (value: unknown): number => {
    if (Array.isArray(value))
      return value.reduce<number>((sum, entry) => sum + count(entry), 0);
    if (value !== null && typeof value === "object") {
      return Object.values(value as Record<string, unknown>).reduce<number>(
        (sum, entry) => sum + count(entry),
        0,
      );
    }
    return value === "\u0000" ? 1 : 0;
  };
  return count(rendered);
}

/** Describe a diff kind for badges and table cells. */
export function diffLabel(kind: DiffKind): string {
  switch (kind) {
    case DiffKind.ADDED:
      return "Added";
    case DiffKind.REMOVED:
      return "Removed";
    case DiffKind.CHANGED:
      return "Changed";
    case DiffKind.UNCHANGED:
      return "Unchanged";
    case DiffKind.CONFLICT:
      return "Conflict";
  }
}

/** Pick a badge tone for a diff kind. */
export function diffTone(
  kind: DiffKind,
): "success" | "warning" | "danger" | "info" | "neutral" {
  switch (kind) {
    case DiffKind.ADDED:
      return "success";
    case DiffKind.REMOVED:
      return "warning";
    case DiffKind.CHANGED:
      return "info";
    case DiffKind.CONFLICT:
      return "danger";
    case DiffKind.UNCHANGED:
      return "neutral";
  }
}

/** Describe a resolution strategy. */
export function resolutionLabel(strategy: ResolutionStrategyType): string {
  switch (strategy) {
    case ResolutionStrategy.KEEP_LOCAL:
      return "Keep local";
    case ResolutionStrategy.KEEP_ARCHIVE:
      return "Keep archive";
    case ResolutionStrategy.RENAME_BOTH:
      return "Rename both";
  }
}

/** Explain what a resolution strategy does. */
export function resolutionDescription(
  strategy: ResolutionStrategyType,
): string {
  switch (strategy) {
    case ResolutionStrategy.KEEP_LOCAL:
      return "The local document wins and the archived copy is discarded.";
    case ResolutionStrategy.KEEP_ARCHIVE:
      return "The archived document replaces the local copy.";
    case ResolutionStrategy.RENAME_BOTH:
      return "The local copy stays and the archived copy is written beside it.";
  }
}
