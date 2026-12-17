import { sha256Hex } from "./digest";
import {
  KIND_LABELS,
  canonicalJson,
  coerceKind,
  countBy,
  type BundleDiff,
  type BundleItem,
  type EvidenceBundle,
  type ItemChange,
} from "./types";

const ITEM_NAME = /^[A-Za-z0-9][A-Za-z0-9 ._/-]*$/;

export function normalizeItemName(name: string): string {
  return name.trim();
}

export function makeBundleItem(input: {
  readonly name: string;
  readonly digest: string;
  readonly size: number;
  readonly kind?: string;
}): BundleItem {
  const name = normalizeItemName(input.name);
  if (!name || name.length > 200 || !ITEM_NAME.test(name)) {
    throw new Error(`Invalid bundle item name: ${input.name}`);
  }
  const digest = input.digest.trim().toLowerCase();
  if (!/^[0-9a-f]{64}$/.test(digest)) {
    throw new Error("Bundle item digest must be 64 lowercase hex characters");
  }
  if (!Number.isInteger(input.size) || input.size < 0) {
    throw new Error("Bundle item size must be a non-negative integer");
  }
  return { name, digest, size: input.size, kind: coerceKind(input.kind) };
}

export function sortItems(items: readonly BundleItem[]): readonly BundleItem[] {
  return [...items].sort((left, right) => left.name.localeCompare(right.name));
}

export function makeBundle(
  name: string,
  items: readonly BundleItem[],
): EvidenceBundle {
  const trimmed = name.trim();
  if (!trimmed || trimmed.length > 120) {
    throw new Error("Bundle name must be 1-120 characters");
  }
  const seen = new Set<string>();
  for (const item of items) {
    if (seen.has(item.name))
      throw new Error(`Duplicate bundle item: ${item.name}`);
    seen.add(item.name);
  }
  return { name: trimmed, items: sortItems(items) };
}

export function manifestOf(bundle: EvidenceBundle): Record<string, unknown> {
  return {
    schema: 1,
    items: bundle.items.map((item) => ({
      name: item.name,
      digest: item.digest,
      size: item.size,
      kind: item.kind,
    })),
  };
}

export function manifestDigest(bundle: EvidenceBundle): string {
  return sha256Hex(canonicalJson(manifestOf(bundle)));
}

export function itemIndex(
  bundle: EvidenceBundle,
): ReadonlyMap<string, BundleItem> {
  return new Map(bundle.items.map((item) => [item.name, item]));
}

export function changedFields(
  before: BundleItem,
  after: BundleItem,
): readonly string[] {
  const fields: string[] = [];
  if (before.digest !== after.digest) fields.push("digest");
  if (before.size !== after.size) fields.push("size");
  if (before.kind !== after.kind) fields.push("kind");
  return fields;
}

export function diffBundles(
  before: EvidenceBundle,
  after: EvidenceBundle,
): BundleDiff {
  const left = itemIndex(before);
  const right = itemIndex(after);
  const added = [...right.values()]
    .filter((item) => !left.has(item.name))
    .sort((a, b) => a.name.localeCompare(b.name));
  const removed = [...left.values()]
    .filter((item) => !right.has(item.name))
    .sort((a, b) => a.name.localeCompare(b.name));
  const changed: ItemChange[] = [];
  for (const name of [...left.keys()].filter((key) => right.has(key)).sort()) {
    const oldItem = left.get(name);
    const newItem = right.get(name);
    if (!oldItem || !newItem) continue;
    if (
      oldItem.digest !== newItem.digest ||
      oldItem.size !== newItem.size ||
      oldItem.kind !== newItem.kind
    ) {
      changed.push({
        name,
        before: oldItem,
        after: newItem,
        fields: changedFields(oldItem, newItem),
      });
    }
  }
  return { added, removed, changed };
}

export function diffIsEmpty(diff: BundleDiff): boolean {
  return (
    diff.added.length === 0 &&
    diff.removed.length === 0 &&
    diff.changed.length === 0
  );
}

export function diffCounts(
  diff: BundleDiff,
): Record<"added" | "removed" | "changed", number> {
  return {
    added: diff.added.length,
    removed: diff.removed.length,
    changed: diff.changed.length,
  };
}

export function diffTotal(diff: BundleDiff): number {
  const counts = diffCounts(diff);
  return counts.added + counts.removed + counts.changed;
}

export function diffNames(diff: BundleDiff): readonly string[] {
  return [
    ...diff.added.map((item) => item.name),
    ...diff.removed.map((item) => item.name),
    ...diff.changed.map((change) => change.name),
  ].sort();
}

export interface BundleStats {
  readonly count: number;
  readonly totalSize: number;
  readonly kinds: Readonly<Record<string, number>>;
  readonly manifestDigest: string;
}

export function bundleStats(bundle: EvidenceBundle): BundleStats {
  return {
    count: bundle.items.length,
    totalSize: bundle.items.reduce((sum, item) => sum + item.size, 0),
    kinds: countBy(bundle.items, (item) => item.kind),
    manifestDigest: manifestDigest(bundle),
  };
}

export function describeBundle(bundle: EvidenceBundle): string {
  const stats = bundleStats(bundle);
  const kinds = Object.entries(stats.kinds)
    .map(([kind, count]) => `${count} ${KIND_LABELS[coerceKind(kind)]}`)
    .join(", ");
  return `${bundle.name}: ${stats.count} item(s), ${stats.totalSize} bytes${kinds ? ` (${kinds})` : ""}`;
}

export function withItem(
  bundle: EvidenceBundle,
  item: BundleItem,
): EvidenceBundle {
  const kept = bundle.items.filter((entry) => entry.name !== item.name);
  return makeBundle(bundle.name, [...kept, item]);
}

export function withoutItems(
  bundle: EvidenceBundle,
  names: readonly string[],
): EvidenceBundle {
  const dropped = new Set(names);
  return makeBundle(
    bundle.name,
    bundle.items.filter((item) => !dropped.has(item.name)),
  );
}
