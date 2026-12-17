/**
 * Pure merge previews for conflict cards.
 *
 * The console never materializes state itself, but it shows an operator what a
 * strategy would produce before they apply it. These helpers mirror the
 * backend's deterministic rules: heads are the maximal changes of a causal
 * set, field merges use a common ancestor, and ties break on the total order
 * `(lamport, replica, sequence)` - never on arrival order.
 */

import {
  ChangeKind,
  ConflictKind,
  ResolutionStrategy,
  canonicalJson,
  type ChangeEntry,
  type VersionVector,
} from "./types";
import { dominates, mergeVectors, strictlyDominates } from "./vectors";

/** Sentinel distinguishing an absent field from a null value. */
export const MISSING: unique symbol = Symbol("missing");
export type FieldValue = unknown | typeof MISSING;

export function sortKey(
  change: ChangeEntry,
): readonly [number, string, number] {
  return [change.lamport, change.replica, change.sequence] as const;
}

export function compareChanges(left: ChangeEntry, right: ChangeEntry): number {
  const a = sortKey(left);
  const b = sortKey(right);
  if (a[0] !== b[0]) return a[0] - b[0];
  if (a[1] !== b[1]) return a[1] < b[1] ? -1 : 1;
  return a[2] - b[2];
}

export function sortChanges(
  changes: readonly ChangeEntry[],
): readonly ChangeEntry[] {
  return [...changes].sort(compareChanges);
}

export function headsOf(
  changes: readonly ChangeEntry[],
): readonly ChangeEntry[] {
  const unique = new Map<string, ChangeEntry>();
  for (const change of changes) unique.set(change.changeId, change);
  const ordered = sortChanges([...unique.values()]);
  const heads: ChangeEntry[] = [];
  for (const candidate of ordered) {
    const dominated = ordered.some((other) => {
      if (other.changeId === candidate.changeId) return false;
      if (!dominates(other.revision, candidate.revision)) return false;
      if (compareVectorsEqual(other.revision, candidate.revision)) {
        return compareChanges(other, candidate) > 0;
      }
      return true;
    });
    if (!dominated) heads.push(candidate);
  }
  return heads;
}

function compareVectorsEqual(
  left: VersionVector,
  right: VersionVector,
): boolean {
  return canonicalJson(left) === canonicalJson(right);
}

export function commonAncestor(
  changes: readonly ChangeEntry[],
  heads?: readonly ChangeEntry[],
): ChangeEntry | null {
  const active = heads ?? headsOf(changes);
  if (active.length === 0) return null;
  const headIds = new Set(active.map((head) => head.changeId));
  const candidates = changes.filter(
    (change) =>
      !headIds.has(change.changeId) &&
      active.every((head) => strictlyDominates(head.revision, change.revision)),
  );
  if (candidates.length === 0) return null;
  return sortChanges(candidates)[candidates.length - 1] ?? null;
}

export function conflictKind(heads: readonly ChangeEntry[]): ConflictKind {
  const deletes = heads.filter((head) => head.kind === ChangeKind.DELETE);
  if (deletes.length === heads.length) return ConflictKind.DELETE_DELETE;
  if (deletes.length > 0) return ConflictKind.UPDATE_DELETE;
  return ConflictKind.UPDATE_UPDATE;
}

function headField(head: ChangeEntry, name: string): FieldValue {
  if (head.kind === ChangeKind.DELETE) return MISSING;
  return Object.prototype.hasOwnProperty.call(head.payload, name)
    ? head.payload[name]
    : MISSING;
}

function sameValue(left: FieldValue, right: FieldValue): boolean {
  if (left === MISSING || right === MISSING) return left === right;
  return canonicalJson(left) === canonicalJson(right);
}

export interface FieldChange {
  readonly field: string;
  readonly entries: readonly {
    readonly change: ChangeEntry;
    readonly value: FieldValue;
  }[];
}

export function changedFields(
  base: Readonly<Record<string, unknown>>,
  heads: readonly ChangeEntry[],
): readonly FieldChange[] {
  const names = new Set<string>(Object.keys(base));
  for (const head of heads) {
    for (const key of Object.keys(head.payload)) names.add(key);
  }
  const result: FieldChange[] = [];
  for (const field of [...names].sort()) {
    const baseValue: FieldValue = Object.prototype.hasOwnProperty.call(
      base,
      field,
    )
      ? base[field]
      : MISSING;
    const entries = heads
      .map((change) => ({ change, value: headField(change, field) }))
      .filter((entry) => !sameValue(entry.value, baseValue));
    if (entries.length > 0) result.push({ field, entries });
  }
  return result;
}

export function overlappingFields(
  base: Readonly<Record<string, unknown>>,
  heads: readonly ChangeEntry[],
): readonly string[] {
  const overlaps: string[] = [];
  for (const { field, entries } of changedFields(base, heads)) {
    if (entries.length < 2) continue;
    const first = entries[0]?.value;
    if (entries.slice(1).some((entry) => !sameValue(entry.value, first))) {
      overlaps.push(field);
    }
  }
  return overlaps;
}

export interface FieldMergeResult {
  readonly payload: Readonly<Record<string, unknown>>;
  readonly resolvedFields: readonly string[];
  readonly conflictingFields: readonly string[];
  readonly winners: Readonly<Record<string, string>>;
}

export function fieldMerge(
  base: Readonly<Record<string, unknown>>,
  heads: readonly ChangeEntry[],
): FieldMergeResult {
  const payload: Record<string, unknown> = {};
  const resolvedFields: string[] = [];
  const conflictingFields: string[] = [];
  const winners: Record<string, string> = {};
  for (const { field, entries } of changedFields(base, heads)) {
    const first = entries[0]?.value;
    if (entries.every((entry) => sameValue(entry.value, first))) {
      if (first !== MISSING) payload[field] = first;
      resolvedFields.push(field);
      continue;
    }
    const winner = [...entries].sort((left, right) =>
      compareChanges(left.change, right.change),
    )[entries.length - 1];
    if (winner === undefined) continue;
    conflictingFields.push(field);
    winners[field] = winner.change.changeId;
    if (winner.value !== MISSING) payload[field] = winner.value;
  }
  for (const [field, value] of Object.entries(base)) {
    if (
      !(field in payload) &&
      !conflictingFields.includes(field) &&
      !resolvedFields.includes(field)
    ) {
      payload[field] = value;
    }
  }
  return { payload, resolvedFields, conflictingFields, winners };
}

export interface PreviewEntity {
  readonly id: string;
  readonly payload: Readonly<Record<string, unknown>>;
  readonly deleted: boolean;
  readonly heads: readonly string[];
}

export interface ResolutionPreview {
  readonly entityId: string;
  readonly strategy: ResolutionStrategy;
  readonly entities: readonly PreviewEntity[];
  readonly unresolvedFields: readonly string[];
  readonly winner: string;
  readonly discarded: readonly string[];
  readonly resolves: boolean;
}

export function renamedEntityId(
  entityId: string,
  replica: string,
  taken: Iterable<string> = [],
): string {
  const used = new Set(taken);
  const suffix = `--${replica}`;
  const base = `${entityId.slice(0, 128 - suffix.length)}${suffix}`;
  let candidate = base;
  let counter = 2;
  while (used.has(candidate)) {
    const tail = `-${counter}`;
    candidate = `${base.slice(0, 128 - tail.length)}${tail}`;
    counter += 1;
  }
  return candidate;
}

export function previewResolution(
  entityId: string,
  changes: readonly ChangeEntry[],
  strategy: ResolutionStrategy,
  taken: Iterable<string> = [],
): ResolutionPreview {
  const heads = headsOf(changes);
  if (heads.length === 0) {
    return {
      entityId,
      strategy,
      entities: [],
      unresolvedFields: [],
      winner: "",
      discarded: [],
      resolves: false,
    };
  }
  const single = heads[0];
  if (heads.length === 1 && single !== undefined) {
    return {
      entityId,
      strategy,
      entities: [
        {
          id: entityId,
          payload: single.kind === ChangeKind.DELETE ? {} : single.payload,
          deleted: single.kind === ChangeKind.DELETE,
          heads: [single.changeId],
        },
      ],
      unresolvedFields: [],
      winner: single.changeId,
      discarded: [],
      resolves: true,
    };
  }
  const ancestor = commonAncestor(changes, heads);
  const base =
    ancestor === null || ancestor.kind === ChangeKind.DELETE
      ? {}
      : ancestor.payload;
  const overlap = overlappingFields(base, heads);
  const sorted = [...heads].sort(compareChanges);
  let winner = sorted[sorted.length - 1];
  const entities: PreviewEntity[] = [];
  let unresolvedFields: readonly string[] = [];

  if (strategy === ResolutionStrategy.KEEP_BOTH) {
    const updaters = sorted.filter((head) => head.kind !== ChangeKind.DELETE);
    if (updaters.length > 0) winner = updaters[updaters.length - 1];
    const used = new Set([...taken, entityId]);
    for (const head of sorted) {
      if (head === winner) {
        entities.push({
          id: entityId,
          payload: head.kind === ChangeKind.DELETE ? {} : head.payload,
          deleted: head.kind === ChangeKind.DELETE,
          heads: [head.changeId],
        });
        continue;
      }
      if (head.kind === ChangeKind.DELETE) continue;
      const sibling = renamedEntityId(entityId, head.replica, used);
      used.add(sibling);
      entities.push({
        id: sibling,
        payload: head.payload,
        deleted: false,
        heads: [head.changeId],
      });
    }
  } else if (strategy === ResolutionStrategy.FIELD_MERGE) {
    const merged = fieldMerge(base, heads);
    const deleted =
      Object.keys(merged.payload).length === 0 &&
      heads.some((head) => head.kind === ChangeKind.DELETE);
    entities.push({
      id: entityId,
      payload: deleted ? {} : merged.payload,
      deleted,
      heads: heads.map((head) => head.changeId),
    });
    unresolvedFields = merged.conflictingFields;
  } else {
    const selected = winner ?? sorted[sorted.length - 1];
    if (selected !== undefined) {
      entities.push({
        id: entityId,
        payload: selected.kind === ChangeKind.DELETE ? {} : selected.payload,
        deleted: selected.kind === ChangeKind.DELETE,
        heads:
          strategy === ResolutionStrategy.MANUAL
            ? heads.map((head) => head.changeId)
            : [selected.changeId],
      });
    }
    if (strategy === ResolutionStrategy.MANUAL) unresolvedFields = overlap;
  }
  const winnerId = winner?.changeId ?? "";
  const discarded = sorted
    .filter((head) => head.changeId !== winnerId)
    .map((head) => head.changeId);
  return {
    entityId,
    strategy,
    entities: [...entities].sort((left, right) =>
      left.id.localeCompare(right.id),
    ),
    unresolvedFields,
    winner: winnerId,
    discarded,
    resolves:
      strategy !== ResolutionStrategy.MANUAL && unresolvedFields.length === 0,
  };
}

export function mergedRevision(heads: readonly ChangeEntry[]): VersionVector {
  return mergeVectors(...heads.map((head) => head.revision));
}
