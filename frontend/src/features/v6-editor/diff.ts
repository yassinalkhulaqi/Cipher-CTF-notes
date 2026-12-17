/**
 * Id-based block alignment and diffing for the frontend editor.
 *
 * Block ids are stable across edits, so alignment keys on them: shared ids
 * with different content are changes, shared ids at different positions are
 * moves, and the rest are additions or removals. Output is ordered like a
 * unified diff (removals first inside a replaced span, then the new order).
 */

import {
  ChangeKind,
  canonicalJson,
  type BlockDocument,
  type EditorBlock,
} from "./types";

export interface BlockChange {
  kind: ChangeKind;
  blockId: string;
  beforeIndex: number;
  afterIndex: number;
  before?: EditorBlock;
  after?: EditorBlock;
  fields: string[];
}

export interface DocumentDiff {
  changes: BlockChange[];
}

export function changedFields(
  before: EditorBlock,
  after: EditorBlock,
): string[] {
  const fields: string[] = [];
  if (before.kind !== after.kind) fields.push("kind");
  if (canonicalJson(before.inlines) !== canonicalJson(after.inlines)) {
    fields.push("inlines");
  }
  if (before.literal !== after.literal) fields.push("literal");
  if (canonicalJson(before.attributes) !== canonicalJson(after.attributes)) {
    fields.push("attributes");
  }
  return fields;
}

export function diffDocuments(
  before: BlockDocument,
  after: BlockDocument,
): DocumentDiff {
  const beforeIndex = new Map<string, number>();
  before.blocks.forEach((block, index) => beforeIndex.set(block.id, index));
  const afterIds = new Set(after.blocks.map((block) => block.id));
  const changes: BlockChange[] = [];

  for (const block of before.blocks) {
    if (!afterIds.has(block.id)) {
      changes.push({
        kind: ChangeKind.REMOVED,
        blockId: block.id,
        beforeIndex: beforeIndex.get(block.id) ?? -1,
        afterIndex: -1,
        before: block,
        fields: [],
      });
    }
  }
  after.blocks.forEach((block, index) => {
    const previous = beforeIndex.get(block.id);
    if (previous === undefined) {
      changes.push({
        kind: ChangeKind.ADDED,
        blockId: block.id,
        beforeIndex: -1,
        afterIndex: index,
        after: block,
        fields: [],
      });
      return;
    }
    const beforeBlock = before.blocks[previous];
    const fields = changedFields(beforeBlock, block);
    if (fields.length > 0) {
      changes.push({
        kind: ChangeKind.CHANGED,
        blockId: block.id,
        beforeIndex: previous,
        afterIndex: index,
        before: beforeBlock,
        after: block,
        fields,
      });
    } else if (previous !== index) {
      changes.push({
        kind: ChangeKind.MOVED,
        blockId: block.id,
        beforeIndex: previous,
        afterIndex: index,
        before: beforeBlock,
        after: block,
        fields: [],
      });
    }
  });
  return { changes };
}

export function countsOf(diff: DocumentDiff): Record<ChangeKind, number> {
  const counts: Record<ChangeKind, number> = {
    [ChangeKind.ADDED]: 0,
    [ChangeKind.REMOVED]: 0,
    [ChangeKind.CHANGED]: 0,
    [ChangeKind.MOVED]: 0,
  };
  for (const change of diff.changes) counts[change.kind] += 1;
  return counts;
}

export function changesOf(diff: DocumentDiff, kind: ChangeKind): BlockChange[] {
  return diff.changes.filter((change) => change.kind === kind);
}

export function diffIsEmpty(diff: DocumentDiff): boolean {
  return diff.changes.length === 0;
}

export function summaryOf(diff: DocumentDiff): string {
  const counts = countsOf(diff);
  const parts = Object.entries(counts)
    .filter(([, value]) => value > 0)
    .map(([name, value]) => `${value} ${name}`);
  return parts.length > 0 ? parts.join(", ") : "no changes";
}

export function changeAt(
  diff: DocumentDiff,
  blockId: string,
): BlockChange | undefined {
  return diff.changes.find((change) => change.blockId === blockId);
}

export function changedBlockIds(diff: DocumentDiff): string[] {
  return diff.changes.map((change) => change.blockId);
}

export function gutterMarkers(diff: DocumentDiff): Record<string, ChangeKind> {
  const markers: Record<string, ChangeKind> = {};
  for (const change of diff.changes) {
    const existing = markers[change.blockId];
    if (existing === undefined || change.kind !== ChangeKind.MOVED) {
      markers[change.blockId] = change.kind;
    }
  }
  return markers;
}
