/**
 * Version-vector algebra for the sync console.
 *
 * A vector maps replica ids to monotonically increasing counters. Counters at
 * zero are dropped so equal vectors always serialize identically. Comparison
 * follows the causal partial order: `before`, `after`, `equal` or `concurrent`.
 */

import type { VersionRelation, VersionVector } from "./types";

export function normalizeVector(
  counters: Readonly<Record<string, unknown>>,
): VersionVector {
  const result: Record<string, number> = {};
  for (const key of Object.keys(counters).sort()) {
    const value = counters[key];
    if (typeof value !== "number" || !Number.isFinite(value)) continue;
    const counter = Math.floor(value);
    if (counter > 0) result[key] = counter;
  }
  return Object.freeze(result);
}

export function vectorFromWire(raw: unknown): VersionVector {
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) {
    return Object.freeze({});
  }
  return normalizeVector(raw as Record<string, unknown>);
}

export function vectorKeys(vector: VersionVector): readonly string[] {
  return Object.keys(vector).sort();
}

export function vectorEntries(
  vector: VersionVector,
): readonly (readonly [string, number])[] {
  return vectorKeys(vector).map((key) => [key, vector[key] ?? 0] as const);
}

export function vectorGet(vector: VersionVector, replica: string): number {
  return vector[replica] ?? 0;
}

export function isEmptyVector(vector: VersionVector): boolean {
  return vectorKeys(vector).length === 0;
}

export function vectorTotal(vector: VersionVector): number {
  return vectorKeys(vector).reduce(
    (total, key) => total + (vector[key] ?? 0),
    0,
  );
}

export function vectorEquals(
  left: VersionVector,
  right: VersionVector,
): boolean {
  return compareVectors(left, right) === "equal";
}

export function mergeVectors(
  ...vectors: readonly VersionVector[]
): VersionVector {
  const merged: Record<string, number> = {};
  for (const vector of vectors) {
    for (const key of vectorKeys(vector)) {
      merged[key] = Math.max(merged[key] ?? 0, vector[key] ?? 0);
    }
  }
  return normalizeVector(merged);
}

export function incrementVector(
  vector: VersionVector,
  replica: string,
  amount = 1,
): VersionVector {
  if (!Number.isInteger(amount) || amount < 1) {
    throw new Error("Increment must be a positive integer");
  }
  const next: Record<string, number> = { ...vector };
  next[replica] = (next[replica] ?? 0) + amount;
  return normalizeVector(next);
}

export function withoutReplica(
  vector: VersionVector,
  replica: string,
): VersionVector {
  const next: Record<string, number> = { ...vector };
  delete next[replica];
  return normalizeVector(next);
}

export function compareVectors(
  left: VersionVector,
  right: VersionVector,
): VersionRelation {
  const keys = new Set([...vectorKeys(left), ...vectorKeys(right)]);
  let less = true;
  let greater = true;
  for (const key of keys) {
    const a = vectorGet(left, key);
    const b = vectorGet(right, key);
    if (a > b) less = false;
    if (a < b) greater = false;
  }
  if (less && greater) return "equal";
  if (less) return "before";
  if (greater) return "after";
  return "concurrent";
}

export function dominates(left: VersionVector, right: VersionVector): boolean {
  const relation = compareVectors(left, right);
  return relation === "after" || relation === "equal";
}

export function strictlyDominates(
  left: VersionVector,
  right: VersionVector,
): boolean {
  return compareVectors(left, right) === "after";
}

export function concurrentWith(
  left: VersionVector,
  right: VersionVector,
): boolean {
  return compareVectors(left, right) === "concurrent";
}

export function missingFrom(
  left: VersionVector,
  right: VersionVector,
): VersionVector {
  const missing: Record<string, number> = {};
  for (const key of vectorKeys(left)) {
    const difference = (left[key] ?? 0) - vectorGet(right, key);
    if (difference > 0) missing[key] = difference;
  }
  return normalizeVector(missing);
}

export function vectorDistance(
  left: VersionVector,
  right: VersionVector,
): number {
  const keys = new Set([...vectorKeys(left), ...vectorKeys(right)]);
  let distance = 0;
  for (const key of keys) {
    distance += Math.abs(vectorGet(left, key) - vectorGet(right, key));
  }
  return distance;
}

export function coverVector(vectors: readonly VersionVector[]): VersionVector {
  return mergeVectors(...vectors);
}

export function formatVector(vector: VersionVector): string {
  const entries = vectorEntries(vector);
  if (entries.length === 0) return "empty";
  return entries.map(([key, value]) => `${key}:${value}`).join(", ");
}

export function relationLabel(relation: VersionRelation): string {
  const labels: Record<VersionRelation, string> = {
    equal: "in sync",
    before: "behind",
    after: "ahead",
    concurrent: "diverged",
  };
  return labels[relation];
}
