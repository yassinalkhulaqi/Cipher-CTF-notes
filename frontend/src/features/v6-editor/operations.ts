/**
 * Declarative block operations for the frontend editor.
 *
 * Mirrors `src/redscribe/v6/editor/operations.py`. Operations are plain data
 * and every application returns a new document plus structured issues; the
 * input document is never mutated.
 */

import { tokenizeInline } from "./inline";
import {
  BlockKind,
  MAX_INDENT,
  OperationKind,
  clamp,
  defaultAttributes,
  isRichKind,
  nextBlockId,
  numberAttribute,
  plainText,
  replaceBlock,
  stringAttribute,
  validationIssue,
  type BlockDocument,
  type EditorBlock,
  type ValidationIssue,
} from "./types";

export interface BlockOperation {
  kind: OperationKind;
  blockId?: string;
  index?: number;
  block?: EditorBlock;
  offset?: number;
  targetKind?: BlockKind;
  text?: string;
}

export interface OperationResult {
  document: BlockDocument;
  issues: ValidationIssue[];
  changed: boolean;
  label: string;
}

export const CODE_UNSUPPORTED = "unsupported_operation";
export const CODE_MISSING_BLOCK = "missing_block";
export const CODE_INVALID_OPERATION = "invalid_operation";
export const CODE_DUPLICATE_ID = "duplicate_id";

function unchanged(
  document: BlockDocument,
  issues: readonly ValidationIssue[] = [],
): OperationResult {
  return { document, issues: [...issues], changed: false, label: "" };
}

function changed(document: BlockDocument, label: string): OperationResult {
  return {
    document: { ...document, revision: document.revision + 1 },
    issues: [],
    changed: true,
    label,
  };
}

function indexOf(document: BlockDocument, blockId: string): number {
  return document.blocks.findIndex((block) => block.id === blockId);
}

function textLines(block: EditorBlock): string[] {
  if (block.kind === BlockKind.CODE) {
    return block.literal ? block.literal.split("\n") : [];
  }
  if (block.kind === BlockKind.TABLE) {
    const columns = block.attributes.columns as unknown[];
    const rows = block.attributes.rows as unknown[][];
    const lines = [columns.map((cell) => String(cell)).join(" ")];
    for (const row of rows) {
      lines.push(row.map((cell) => String(cell)).join(" "));
    }
    return lines;
  }
  const text = plainText(block.inlines);
  return text ? text.split("\n") : [];
}

export function convertBlock(
  block: EditorBlock,
  target: BlockKind,
  attributes: Record<string, unknown> = {},
): EditorBlock {
  if (target === block.kind && Object.keys(attributes).length === 0) {
    return block;
  }
  const lines = textLines(block);
  const joined = lines.join("\n");
  const merged = { ...block.attributes, ...attributes };
  const normalized = (kind: BlockKind): Record<string, unknown> => {
    const result = defaultAttributes(kind);
    for (const key of Object.keys(result)) {
      if (key in merged) result[key] = merged[key];
    }
    return result;
  };
  if (target === BlockKind.CODE) {
    return {
      id: block.id,
      kind: target,
      inlines: [],
      literal: joined,
      attributes: normalized(target),
    };
  }
  if (target === BlockKind.TABLE) {
    return {
      id: block.id,
      kind: target,
      inlines: [],
      literal: "",
      attributes: {
        columns: ["Text"],
        rows: lines.filter((line) => line).map((line) => [line]),
      },
    };
  }
  if (target === BlockKind.DIVIDER) {
    return {
      id: block.id,
      kind: target,
      inlines: [],
      literal: "",
      attributes: {},
    };
  }
  const inlines =
    isRichKind(target) && joined
      ? tokenizeInline(joined.replace(/\n/g, " ").trim())
      : [];
  return {
    id: block.id,
    kind: target,
    inlines,
    literal: "",
    attributes: normalized(target),
  };
}

function validate(
  document: BlockDocument,
  operation: BlockOperation,
): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  if (operation.kind === OperationKind.INSERT) {
    if (!operation.block) {
      issues.push(
        validationIssue(
          CODE_INVALID_OPERATION,
          "Insert requires a block",
          "operation.block",
        ),
      );
    } else if (
      document.blocks.some((block) => block.id === operation.block?.id)
    ) {
      issues.push(
        validationIssue(
          CODE_DUPLICATE_ID,
          `Block id already exists: ${operation.block.id}`,
          "operation.block.id",
        ),
      );
    }
    return issues;
  }
  if (!operation.blockId) {
    issues.push(
      validationIssue(
        CODE_INVALID_OPERATION,
        "Operation requires a block id",
        "operation.blockId",
      ),
    );
  } else if (indexOf(document, operation.blockId) < 0) {
    issues.push(
      validationIssue(
        "invalid_id",
        `Unknown block: ${operation.blockId}`,
        "operation.blockId",
      ),
    );
  }
  if (operation.kind === OperationKind.MOVE && (operation.index ?? -1) < 0) {
    issues.push(
      validationIssue(
        CODE_INVALID_OPERATION,
        "Move requires a target index",
        "operation.index",
      ),
    );
  }
  if (operation.kind === OperationKind.TRANSFORM && !operation.targetKind) {
    issues.push(
      validationIssue(
        CODE_INVALID_OPERATION,
        "Transform requires a target kind",
        "operation.targetKind",
      ),
    );
  }
  return issues;
}

export function applyOperation(
  document: BlockDocument,
  operation: BlockOperation,
): OperationResult {
  const issues = validate(document, operation);
  if (issues.length > 0) return unchanged(document, issues);
  switch (operation.kind) {
    case OperationKind.INSERT:
      return insertOperation(document, operation);
    case OperationKind.SPLIT:
      return splitOperation(document, operation);
    case OperationKind.MERGE:
      return mergeOperation(document, operation);
    case OperationKind.MOVE:
      return moveOperation(document, operation);
    case OperationKind.INDENT:
    case OperationKind.OUTDENT:
      return indentOperation(document, operation);
    case OperationKind.TRANSFORM:
      return transformOperation(document, operation);
    case OperationKind.DELETE:
      return deleteOperation(document, operation);
    case OperationKind.SET_TEXT:
      return setTextOperation(document, operation);
    default:
      return unchanged(document, [
        validationIssue(
          CODE_INVALID_OPERATION,
          "Unknown operation",
          "operation.kind",
        ),
      ]);
  }
}

function insertOperation(
  document: BlockDocument,
  operation: BlockOperation,
): OperationResult {
  const block = operation.block;
  if (!block) return unchanged(document);
  const rawIndex = operation.index ?? -1;
  const index =
    rawIndex < 0
      ? document.blocks.length
      : clamp(rawIndex, 0, document.blocks.length);
  const blocks = [...document.blocks];
  blocks.splice(index, 0, block);
  return changed({ ...document, blocks }, "insert");
}

function splitOperation(
  document: BlockDocument,
  operation: BlockOperation,
): OperationResult {
  const index = indexOf(document, operation.blockId ?? "");
  const block = document.blocks[index];
  if (block.kind === BlockKind.TABLE || block.kind === BlockKind.DIVIDER) {
    return unchanged(document, [
      validationIssue(
        CODE_UNSUPPORTED,
        `Cannot split a ${block.kind} block`,
        "blockId",
      ),
    ]);
  }
  const newId = nextBlockId(document);
  let left: EditorBlock;
  let right: EditorBlock;
  if (block.kind === BlockKind.CODE) {
    const offset = clamp(operation.offset ?? 0, 0, block.literal.length);
    left = { ...block, literal: block.literal.slice(0, offset) };
    right = {
      ...block,
      id: newId,
      literal: block.literal.slice(offset),
      attributes: { ...block.attributes },
    };
  } else {
    const offset = clamp(operation.offset ?? 0, 0, block.inlines.length);
    left = { ...block, inlines: block.inlines.slice(0, offset) };
    right = {
      ...block,
      id: newId,
      inlines: block.inlines.slice(offset),
      attributes: { ...block.attributes },
    };
  }
  const blocks = [...document.blocks];
  blocks[index] = left;
  blocks.splice(index + 1, 0, right);
  return changed({ ...document, blocks }, "split");
}

function mergeOperation(
  document: BlockDocument,
  operation: BlockOperation,
): OperationResult {
  const index = indexOf(document, operation.blockId ?? "");
  if (index + 1 >= document.blocks.length) {
    return unchanged(document, [
      validationIssue(
        CODE_INVALID_OPERATION,
        "No following block to merge",
        "blockId",
      ),
    ]);
  }
  const left = document.blocks[index];
  const right = document.blocks[index + 1];
  let merged: EditorBlock;
  if (isRichKind(left.kind) && isRichKind(right.kind)) {
    merged = { ...left, inlines: [...left.inlines, ...right.inlines] };
  } else if (left.kind === BlockKind.CODE && right.kind === BlockKind.CODE) {
    const literal = !left.literal
      ? right.literal
      : !right.literal
        ? left.literal
        : `${left.literal}\n${right.literal}`;
    merged = { ...left, literal };
  } else {
    return unchanged(document, [
      validationIssue(
        CODE_UNSUPPORTED,
        `Cannot merge ${left.kind} with ${right.kind}`,
        "blockId",
      ),
    ]);
  }
  const blocks = [...document.blocks];
  blocks[index] = merged;
  blocks.splice(index + 1, 1);
  return changed({ ...document, blocks }, "merge");
}

function moveOperation(
  document: BlockDocument,
  operation: BlockOperation,
): OperationResult {
  const index = indexOf(document, operation.blockId ?? "");
  const target = clamp(operation.index ?? 0, 0, document.blocks.length - 1);
  if (target === index) return unchanged(document);
  const blocks = [...document.blocks];
  const [block] = blocks.splice(index, 1);
  blocks.splice(target, 0, block);
  return changed({ ...document, blocks }, "move");
}

function indentOperation(
  document: BlockDocument,
  operation: BlockOperation,
): OperationResult {
  const index = indexOf(document, operation.blockId ?? "");
  const block = document.blocks[index];
  if (block.kind !== BlockKind.LIST_ITEM) {
    return unchanged(document, [
      validationIssue(
        CODE_UNSUPPORTED,
        "Only list items can be indented",
        "blockId",
      ),
    ]);
  }
  const step = Math.max(1, operation.offset ?? 1);
  const current = numberAttribute(block, "indent", 0);
  const delta = operation.kind === OperationKind.INDENT ? step : -step;
  const target = clamp(current + delta, 0, MAX_INDENT);
  if (target === current) return unchanged(document);
  const updated: EditorBlock = {
    ...block,
    attributes: { ...block.attributes, indent: target },
  };
  return changed(
    { ...document, blocks: replaceBlock(document.blocks, index, updated) },
    operation.kind,
  );
}

function transformOperation(
  document: BlockDocument,
  operation: BlockOperation,
): OperationResult {
  const index = indexOf(document, operation.blockId ?? "");
  const block = document.blocks[index];
  const target = operation.targetKind;
  if (!target) return unchanged(document);
  if (target === block.kind) return unchanged(document);
  const converted = convertBlock(block, target);
  return changed(
    { ...document, blocks: replaceBlock(document.blocks, index, converted) },
    "transform",
  );
}

function deleteOperation(
  document: BlockDocument,
  operation: BlockOperation,
): OperationResult {
  const index = indexOf(document, operation.blockId ?? "");
  if (document.blocks.length === 1) {
    const replacement: EditorBlock = {
      id: nextBlockId(document),
      kind: BlockKind.PARAGRAPH,
      inlines: [],
      literal: "",
      attributes: defaultAttributes(BlockKind.PARAGRAPH),
    };
    return changed({ ...document, blocks: [replacement] }, "delete");
  }
  const blocks = [...document.blocks];
  blocks.splice(index, 1);
  return changed({ ...document, blocks }, "delete");
}

function setTextOperation(
  document: BlockDocument,
  operation: BlockOperation,
): OperationResult {
  const index = indexOf(document, operation.blockId ?? "");
  const block = document.blocks[index];
  const text = operation.text ?? "";
  let updated: EditorBlock;
  if (block.kind === BlockKind.CODE) {
    if (block.literal === text) return unchanged(document);
    updated = { ...block, literal: text };
  } else if (isRichKind(block.kind)) {
    const inlines = tokenizeInline(text);
    if (JSON.stringify(inlines) === JSON.stringify(block.inlines)) {
      return unchanged(document);
    }
    updated = { ...block, inlines };
  } else {
    return unchanged(document, [
      validationIssue(
        CODE_UNSUPPORTED,
        `Cannot set text on a ${block.kind} block`,
        "blockId",
      ),
    ]);
  }
  return changed(
    { ...document, blocks: replaceBlock(document.blocks, index, updated) },
    "set_text",
  );
}

export function applyOperations(
  document: BlockDocument,
  operations: readonly BlockOperation[],
): OperationResult {
  let result: OperationResult = {
    document,
    issues: [],
    changed: false,
    label: "",
  };
  for (const operation of operations) {
    const next = applyOperation(result.document, operation);
    result = {
      document: next.document,
      issues: [...result.issues, ...next.issues],
      changed: result.changed || next.changed,
      label: next.label || result.label,
    };
    if (next.issues.length > 0) break;
  }
  return result;
}

export function insertBlock(
  document: BlockDocument,
  block: EditorBlock,
  index = -1,
): OperationResult {
  return applyOperation(document, { kind: OperationKind.INSERT, index, block });
}

export function splitBlock(
  document: BlockDocument,
  blockId: string,
  offset: number,
): OperationResult {
  return applyOperation(document, {
    kind: OperationKind.SPLIT,
    blockId,
    offset,
  });
}

export function mergeBlocks(
  document: BlockDocument,
  blockId: string,
): OperationResult {
  return applyOperation(document, { kind: OperationKind.MERGE, blockId });
}

export function moveBlock(
  document: BlockDocument,
  blockId: string,
  index: number,
): OperationResult {
  return applyOperation(document, { kind: OperationKind.MOVE, blockId, index });
}

export function transformBlock(
  document: BlockDocument,
  blockId: string,
  targetKind: BlockKind,
): OperationResult {
  return applyOperation(document, {
    kind: OperationKind.TRANSFORM,
    blockId,
    targetKind,
  });
}

export function deleteBlock(
  document: BlockDocument,
  blockId: string,
): OperationResult {
  return applyOperation(document, { kind: OperationKind.DELETE, blockId });
}

export function setBlockText(
  document: BlockDocument,
  blockId: string,
  text: string,
): OperationResult {
  return applyOperation(document, {
    kind: OperationKind.SET_TEXT,
    blockId,
    text,
  });
}

export function codeLanguage(block: EditorBlock): string {
  return stringAttribute(block, "language", "");
}
