/**
 * The editable document surface.
 *
 * Each block renders as an ordered list item with a marker, an input (rich text)
 * or textarea (code), and read-only widgets for tables and dividers. Keyboard
 * shortcuts are resolved by the pure `keymapAction` mapper; the slash menu is
 * rendered under the block list and driven by the store.
 */

import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactElement,
} from "react";

import { SlashMenu } from "./SlashMenu";
import { renderInline, tokenizeInline } from "./inline";
import { keymapAction, type KeyInput } from "./keymap";
import { slashMatches, useEditorStore } from "./state";
import {
  BLOCK_LABELS,
  BlockKind,
  OperationKind,
  attribute,
  type BlockDocument,
  type EditorBlock,
} from "./types";

function keyInputOf(event: KeyboardEvent): KeyInput {
  return {
    key: event.key,
    ctrlKey: event.ctrlKey,
    metaKey: event.metaKey,
    shiftKey: event.shiftKey,
    altKey: event.altKey,
  };
}

export function blockMarker(block: EditorBlock): string {
  switch (block.kind) {
    case BlockKind.HEADING:
      return `H${String(attribute<number>(block, "level", 1))}`;
    case BlockKind.LIST_ITEM:
      return attribute<boolean>(block, "ordered", false) ? "1." : "-";
    case BlockKind.CODE:
      return "</>";
    case BlockKind.QUOTE:
      return ">";
    case BlockKind.TABLE:
      return "#";
    case BlockKind.DIVIDER:
      return "---";
    case BlockKind.CALLOUT:
      return "!";
    default:
      return "¶";
  }
}

function contentOf(block: EditorBlock): string {
  if (block.kind === BlockKind.CODE) return block.literal;
  if (block.kind === BlockKind.TABLE || block.kind === BlockKind.DIVIDER) {
    return "";
  }
  return renderInline(block.inlines);
}

interface BlockEditorProps {
  document: BlockDocument;
  block: EditorBlock;
  index: number;
  active: boolean;
  slashOpen: boolean;
  slashIndex: number;
  onActivate: (blockId: string) => void;
}

function BlockEditor({
  document,
  block,
  index,
  active,
  slashOpen,
  slashIndex,
  onActivate,
}: BlockEditorProps): ReactElement {
  const dispatch = useEditorStore((state) => state.dispatch);
  const [draft, setDraft] = useState<string>(() => contentOf(block));
  const inputRef = useRef<HTMLInputElement | HTMLTextAreaElement | null>(null);

  useEffect(() => {
    setDraft(contentOf(block));
  }, [block]);

  useEffect(() => {
    if (active) inputRef.current?.focus();
  }, [active]);

  const commit = (value: string): void => {
    if (value === contentOf(block)) return;
    dispatch({
      type: "operation/apply",
      operation: {
        kind: OperationKind.SET_TEXT,
        blockId: block.id,
        text: value,
      },
    });
  };

  const handleKeyDown = (
    event: KeyboardEvent<HTMLInputElement | HTMLTextAreaElement>,
  ): void => {
    const action = keymapAction(keyInputOf(event), {
      document,
      activeBlockId: block.id,
      slashOpen,
      slashIndex,
    });
    if (
      event.key === "Enter" &&
      !event.shiftKey &&
      !event.ctrlKey &&
      !event.metaKey &&
      block.kind !== BlockKind.CODE
    ) {
      event.preventDefault();
      const offset = tokenizeInline(draft).length;
      commit(draft);
      dispatch({
        type: "operation/apply",
        operation: { kind: OperationKind.SPLIT, blockId: block.id, offset },
        label: "split",
      });
      return;
    }
    if (
      event.key === "Backspace" &&
      draft === "" &&
      block.kind !== BlockKind.TABLE &&
      block.kind !== BlockKind.DIVIDER
    ) {
      const position = document.blocks.findIndex(
        (entry) => entry.id === block.id,
      );
      const previous = position > 0 ? document.blocks[position - 1] : undefined;
      if (previous) {
        event.preventDefault();
        commit("");
        dispatch({
          type: "operation/apply",
          operation: { kind: OperationKind.MERGE, blockId: previous.id },
          label: "merge",
        });
        return;
      }
      if (document.blocks.length > 1) {
        event.preventDefault();
        dispatch({
          type: "operation/apply",
          operation: { kind: OperationKind.DELETE, blockId: block.id },
          label: "delete",
        });
        return;
      }
    }
    if (action) {
      event.preventDefault();
      dispatch(action);
    }
  };

  const common = {
    className: "editor-input",
    "aria-label": `${BLOCK_LABELS[block.kind]} block ${index + 1}`,
    onFocus: () => onActivate(block.id),
    onKeyDown: handleKeyDown,
  };

  let content: ReactElement;
  if (block.kind === BlockKind.CODE) {
    content = (
      <textarea
        {...common}
        ref={(element) => {
          inputRef.current = element;
        }}
        className="editor-input editor-input-code"
        rows={Math.max(2, draft.split("\n").length)}
        spellCheck={false}
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        onBlur={() => commit(draft)}
      />
    );
  } else if (block.kind === BlockKind.TABLE) {
    const columns = attribute<unknown[]>(block, "columns", []).map((cell) =>
      String(cell),
    );
    const rows = attribute<unknown[][]>(block, "rows", []);
    content = (
      <div className="editor-table-wrap">
        <table className="editor-table" aria-label={`Table block ${index + 1}`}>
          <thead>
            <tr>
              {columns.map((cell, columnIndex) => (
                <th key={`${block.id}-h-${columnIndex}`} scope="col">
                  {cell}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, rowIndex) => (
              <tr key={`${block.id}-r-${rowIndex}`}>
                {row.map((cell, cellIndex) => (
                  <td key={`${block.id}-c-${rowIndex}-${cellIndex}`}>
                    {String(cell)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  } else if (block.kind === BlockKind.DIVIDER) {
    content = (
      <hr
        className="editor-divider"
        aria-label={`Divider block ${index + 1}`}
      />
    );
  } else {
    content = (
      <input
        {...common}
        ref={(element) => {
          inputRef.current = element;
        }}
        type="text"
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        onBlur={() => commit(draft)}
      />
    );
  }

  return (
    <div
      className={`editor-block is-${block.kind}${active ? " is-active" : ""}`}
      data-block-id={block.id}
      onMouseDown={() => onActivate(block.id)}
    >
      <span className="editor-block-marker" aria-hidden="true">
        {blockMarker(block)}
      </span>
      <div className="editor-block-body">{content}</div>
    </div>
  );
}

export function EditorSurface(): ReactElement {
  const document = useEditorStore((state) => state.document);
  const activeBlockId = useEditorStore((state) => state.activeBlockId);
  const focusMode = useEditorStore((state) => state.focusMode);
  const slashOpen = useEditorStore((state) => state.slashOpen);
  const slashQuery = useEditorStore((state) => state.slashQuery);
  const slashIndex = useEditorStore((state) => state.slashIndex);
  const dispatch = useEditorStore((state) => state.dispatch);
  const matches = slashMatches(slashQuery);
  const visible = focusMode
    ? document.blocks.filter((block) => block.id === activeBlockId)
    : document.blocks;
  return (
    <section
      className={`editor-surface${focusMode ? " is-focus" : ""}`}
      aria-label="Document editor"
    >
      <ol className="editor-blocks">
        {visible.map((block) => (
          <li className="editor-block-slot" key={block.id}>
            <BlockEditor
              document={document}
              block={block}
              index={document.blocks.findIndex(
                (entry) => entry.id === block.id,
              )}
              active={block.id === activeBlockId}
              slashOpen={slashOpen}
              slashIndex={slashIndex}
              onActivate={(blockId) =>
                dispatch({ type: "active/set", id: blockId })
              }
            />
          </li>
        ))}
      </ol>
      <SlashMenu
        open={slashOpen}
        query={slashQuery}
        matches={matches}
        activeIndex={slashIndex}
        onQuery={(query) => dispatch({ type: "slash/query", query })}
        onMove={(delta) => dispatch({ type: "slash/move", delta })}
        onSelect={() => dispatch({ type: "slash/apply" })}
        onClose={() => dispatch({ type: "slash/close" })}
      />
      {focusMode ? (
        <p className="editor-focus-hint">
          Focus mode · Esc to exit · Alt+Arrow to move between blocks
        </p>
      ) : null}
    </section>
  );
}
