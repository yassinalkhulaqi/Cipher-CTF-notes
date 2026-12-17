/**
 * Accessible slash-command menu rendered under the active block.
 *
 * The input is a combobox controlling a listbox of ranked commands; arrow keys
 * move the active option, Enter applies it and Escape closes the menu.
 */

import { useId, type KeyboardEvent, type ReactElement } from "react";

import type { SlashMatch } from "./slash";
import { BlockKind } from "./types";

export interface SlashMenuProps {
  open: boolean;
  query: string;
  matches: readonly SlashMatch[];
  activeIndex: number;
  onQuery: (query: string) => void;
  onMove: (delta: number) => void;
  onSelect: (commandId: string) => void;
  onClose: () => void;
}

function kindLabel(match: SlashMatch): string {
  const kind: BlockKind = match.command.blockKind;
  return kind.replace("_", " ");
}

export function SlashMenu({
  open,
  query,
  matches,
  activeIndex,
  onQuery,
  onMove,
  onSelect,
  onClose,
}: SlashMenuProps): ReactElement | null {
  const baseId = useId();
  if (!open) return null;
  const listId = `${baseId}-list`;
  const active = matches[activeIndex];
  const activeId = active ? `${baseId}-option-${activeIndex}` : undefined;
  const handleKeyDown = (event: KeyboardEvent<HTMLInputElement>): void => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      onMove(1);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      onMove(-1);
    } else if (event.key === "Enter") {
      event.preventDefault();
      if (active) onSelect(active.command.id);
    } else if (event.key === "Escape") {
      event.preventDefault();
      onClose();
    }
  };
  return (
    <div className="editor-slash" role="presentation">
      <input
        className="editor-slash-input"
        role="combobox"
        aria-label="Slash command"
        aria-expanded="true"
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={activeId}
        placeholder="Filter blocks..."
        value={query}
        onChange={(event) => onQuery(event.target.value)}
        onKeyDown={handleKeyDown}
        autoFocus
      />
      <ul
        className="editor-slash-list"
        id={listId}
        role="listbox"
        aria-label="Block commands"
      >
        {matches.length === 0 ? (
          <li className="editor-slash-empty" role="presentation">
            No matching blocks
          </li>
        ) : (
          matches.map((match, index) => (
            <li
              key={match.command.id}
              id={`${baseId}-option-${index}`}
              role="option"
              aria-selected={index === activeIndex}
              className={`editor-slash-option${index === activeIndex ? " is-active" : ""}`}
              onClick={() => onSelect(match.command.id)}
            >
              <span className="editor-slash-title">{match.command.title}</span>
              <span className="editor-slash-category">
                {match.command.category}
              </span>
              <span className="editor-slash-kind">{kindLabel(match)}</span>
            </li>
          ))
        )}
      </ul>
    </div>
  );
}
