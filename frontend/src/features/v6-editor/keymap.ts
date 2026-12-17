/**
 * Pure keyboard-to-action mapping for the editor surface.
 *
 * The components only translate DOM events into `KeyInput` values and forward
 * the returned action to the store, so every shortcut is covered by node:test
 * without rendering React.
 */

import type { EditorAction } from "./state";
import {
  BlockKind,
  OperationKind,
  blockIndex,
  type BlockDocument,
  type EditorBlock,
} from "./types";

export interface KeyInput {
  key: string;
  ctrlKey?: boolean;
  metaKey?: boolean;
  shiftKey?: boolean;
  altKey?: boolean;
}

export interface KeymapContext {
  document: BlockDocument;
  activeBlockId: string;
  slashOpen: boolean;
  slashIndex: number;
}

function activeBlock(context: KeymapContext): EditorBlock | undefined {
  return context.document.blocks.find(
    (block) => block.id === context.activeBlockId,
  );
}

function isModifier(input: KeyInput): boolean {
  return input.ctrlKey === true || input.metaKey === true;
}

function previousBlock(context: KeymapContext): EditorBlock | undefined {
  const index = blockIndex(context.document, context.activeBlockId);
  return index > 0 ? context.document.blocks[index - 1] : undefined;
}

export function keymapAction(
  input: KeyInput,
  context: KeymapContext,
): EditorAction | null {
  const key = input.key;
  const modifier = isModifier(input);
  const shift = input.shiftKey === true;

  if (modifier && key.toLowerCase() === "z") {
    return shift ? { type: "history/redo" } : { type: "history/undo" };
  }
  if (modifier && key.toLowerCase() === "y") {
    return { type: "history/redo" };
  }
  if (modifier && key.toLowerCase() === "s") {
    return { type: "snapshot/save" };
  }
  if (key === "Escape") {
    return context.slashOpen
      ? { type: "slash/close" }
      : { type: "focus/toggle" };
  }
  if (context.slashOpen) {
    if (key === "ArrowDown") return { type: "slash/move", delta: 1 };
    if (key === "ArrowUp") return { type: "slash/move", delta: -1 };
    if (key === "Enter") return { type: "slash/apply" };
    return null;
  }
  const block = activeBlock(context);
  if (!block) return null;
  if (key === "/" && !modifier) {
    return { type: "slash/open" };
  }
  if (key === "Tab") {
    return {
      type: "operation/apply",
      operation: {
        kind: shift ? OperationKind.OUTDENT : OperationKind.INDENT,
        blockId: block.id,
      },
    };
  }
  if (key === "Enter" && !modifier && !shift) {
    if (block.kind === BlockKind.CODE) return null;
    const offset = block.inlines.length;
    return {
      type: "operation/apply",
      operation: { kind: OperationKind.SPLIT, blockId: block.id, offset },
      label: "split",
    };
  }
  if (modifier && key === "Enter") {
    const index = blockIndex(context.document, block.id);
    return {
      type: "operation/apply",
      operation: {
        kind: OperationKind.INSERT,
        index: index + 1,
        block: {
          id: `tmp-${context.document.blocks.length + 1}`,
          kind: BlockKind.PARAGRAPH,
          inlines: [],
          literal: "",
          attributes: {},
        },
      },
      label: "insert",
    };
  }
  if (
    key === "Backspace" &&
    block.inlines.length === 0 &&
    block.literal === ""
  ) {
    const previous = previousBlock(context);
    if (previous) {
      return {
        type: "operation/apply",
        operation: { kind: OperationKind.MERGE, blockId: previous.id },
        label: "merge",
      };
    }
    if (context.document.blocks.length > 1) {
      return {
        type: "operation/apply",
        operation: { kind: OperationKind.DELETE, blockId: block.id },
        label: "delete",
      };
    }
    return null;
  }
  if (input.altKey && key === "ArrowUp") {
    return { type: "active/move", delta: -1 };
  }
  if (input.altKey && key === "ArrowDown") {
    return { type: "active/move", delta: 1 };
  }
  return null;
}

export function shortcutLabel(action: EditorAction): string {
  switch (action.type) {
    case "history/undo":
      return "Ctrl+Z";
    case "history/redo":
      return "Ctrl+Shift+Z";
    case "snapshot/save":
      return "Ctrl+S";
    case "slash/open":
      return "/";
    case "slash/apply":
      return "Enter";
    case "slash/close":
      return "Esc";
    default:
      return "";
  }
}

export function isDestructive(action: EditorAction): boolean {
  return (
    action.type === "operation/apply" &&
    (action.operation.kind === OperationKind.DELETE ||
      action.operation.kind === OperationKind.MERGE)
  );
}
