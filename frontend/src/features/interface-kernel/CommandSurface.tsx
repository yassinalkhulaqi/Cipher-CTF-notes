/** Keyboard-first command palette for the v5 interface. */

import { useEffect, useMemo, useRef, type KeyboardEvent } from "react";

import { allCapabilities, formatBinding, groupCommands } from "./commands";
import { activeCommand, refreshPalette, reducePalette } from "./state";
import {
  CAPABILITY_LABELS,
  type CommandContext,
  type CommandSpec,
  type PaletteAction,
  type PaletteState,
  type ScoredCommand,
} from "./types";

export interface CommandSurfaceProps {
  state: PaletteState;
  dispatch: (action: PaletteAction) => void;
  context?: CommandContext;
  onInvoke?: (id: string) => void;
  placeholder?: string;
  limit?: number;
}

export interface CommandSurfaceModel {
  rows: ScoredCommand[];
  groups: Map<string, CommandSpec[]>;
  selectedId: string | null;
  hint: string;
}

export function buildModel(
  state: PaletteState,
  limit = 12,
): CommandSurfaceModel {
  const rows = state.rows.slice(0, limit);
  const selected = rows[state.activeIndex] ?? rows[0];
  const groups = groupCommands(rows.map((row) => row.spec));
  const hint = selected?.spec.summary || "Type to filter commands";
  return { rows, groups, selectedId: selected?.spec.id ?? null, hint };
}

export function handleSurfaceKey(
  event: KeyboardEvent<HTMLInputElement>,
  state: PaletteState,
  dispatch: (action: PaletteAction) => void,
  onInvoke?: (id: string) => void,
): void {
  if (event.key === "ArrowDown") {
    event.preventDefault();
    dispatch({ type: "move", delta: 1 });
    return;
  }
  if (event.key === "ArrowUp") {
    event.preventDefault();
    dispatch({ type: "move", delta: -1 });
    return;
  }
  if (event.key === "Home") {
    event.preventDefault();
    dispatch({ type: "move", delta: -state.activeIndex });
    return;
  }
  if (event.key === "End") {
    event.preventDefault();
    dispatch({
      type: "move",
      delta: state.rows.length - 1 - state.activeIndex,
    });
    return;
  }
  if (event.key === "Enter") {
    event.preventDefault();
    const selected = activeCommand(state);
    if (!selected) return;
    dispatch({ type: "activate", id: selected.spec.id });
    onInvoke?.(selected.spec.id);
    dispatch({ type: "commit" });
    return;
  }
  if (event.key === "Escape") {
    event.preventDefault();
    dispatch({ type: "close" });
  }
}

function CapabilityBadges({ command }: { command: CommandSpec }) {
  if (command.requires.length === 0) return null;
  return (
    <span className="v5-command-badges">
      {command.requires.map((capability) => (
        <span className="v5-command-badge" key={capability}>
          {CAPABILITY_LABELS[capability]}
        </span>
      ))}
    </span>
  );
}

function CommandRow({
  row,
  active,
  onSelect,
}: {
  row: ScoredCommand;
  active: boolean;
  onSelect: () => void;
}) {
  const command = row.spec;
  return (
    <li
      className={`v5-command-row${active ? " is-active" : ""}${command.danger ? " is-danger" : ""}`}
      data-score={row.score}
      role="option"
      aria-selected={active}
    >
      <button
        type="button"
        className="v5-command-button"
        onMouseEnter={onSelect}
        onClick={onSelect}
      >
        <span className="v5-command-icon" aria-hidden="true">
          {command.icon.slice(0, 2).toUpperCase()}
        </span>
        <span className="v5-command-copy">
          <span className="v5-command-title">{command.title}</span>
          <span className="v5-command-summary">{command.summary}</span>
          <CapabilityBadges command={command} />
        </span>
        <span className="v5-command-trailing">
          {row.matched.length > 0 && (
            <span className="v5-command-match" title="matched terms">
              {row.matched.slice(0, 3).join(" · ")}
            </span>
          )}
          {command.binding && (
            <kbd className="v5-command-key">
              {formatBinding(command.binding)}
            </kbd>
          )}
        </span>
      </button>
    </li>
  );
}

export function CommandSurface({
  state,
  dispatch,
  context,
  onInvoke,
  placeholder = "Type a command, file, or action…",
  limit = 12,
}: CommandSurfaceProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const effectiveContext: CommandContext = context ?? {
    surface: "palette.root",
    focus: "command",
    capabilities: allCapabilities(),
    query: state.query,
    selection: [],
    revision: 0,
  };

  useEffect(() => {
    if (state.open) inputRef.current?.focus();
  }, [state.open]);

  const refreshed = useMemo(
    () => (state.open ? refreshPalette(state, effectiveContext) : state),
    [
      state,
      effectiveContext.surface,
      effectiveContext.focus,
      effectiveContext.revision,
    ],
  );
  const model = useMemo(() => buildModel(refreshed, limit), [refreshed, limit]);

  useEffect(() => {
    listRef.current
      ?.querySelector(".v5-command-row.is-active")
      ?.scrollIntoView({ block: "nearest" });
  }, [model.selectedId]);

  if (!state.open) return null;

  const groupEntries = [...model.groups.entries()];
  const rowById = new Map(model.rows.map((row) => [row.spec.id, row]));
  const moving = (delta: number) => dispatch({ type: "move", delta });

  return (
    <div className="v5-command-overlay" role="presentation">
      <div
        className="v5-command-backdrop"
        onClick={() => dispatch({ type: "close" })}
      />
      <section
        className="v5-command-surface"
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
      >
        <header className="v5-command-header">
          <span className="v5-command-mark" aria-hidden="true">
            ⌘
          </span>
          <input
            ref={inputRef}
            className="v5-command-input"
            value={state.query}
            placeholder={placeholder}
            aria-label="Search commands"
            aria-controls="v5-command-list"
            onChange={(event) =>
              dispatch({ type: "query", value: event.target.value })
            }
            onKeyDown={(event) =>
              handleSurfaceKey(event, refreshed, dispatch, onInvoke)
            }
          />
          <kbd className="v5-command-escape">Esc</kbd>
        </header>

        <div className="v5-command-status" aria-live="polite">
          <span>{model.rows.length} commands</span>
          <span className="v5-command-hint">{model.hint}</span>
        </div>

        <ul
          className="v5-command-list v5-scroll"
          id="v5-command-list"
          ref={listRef}
          role="listbox"
          aria-label="Available commands"
        >
          {groupEntries.map(([category, commands]) => (
            <li className="v5-command-group" key={category} role="presentation">
              <div className="v5-command-group-title">{category}</div>
              <ul className="v5-command-group-list" role="presentation">
                {commands.map((command) => {
                  const row = rowById.get(command.id);
                  if (!row) return null;
                  const index = model.rows.indexOf(row);
                  return (
                    <CommandRow
                      key={command.id}
                      row={row}
                      active={index === refreshed.activeIndex}
                      onSelect={() =>
                        dispatch({
                          type: "move",
                          delta: index - refreshed.activeIndex,
                        })
                      }
                    />
                  );
                })}
              </ul>
            </li>
          ))}
          {model.rows.length === 0 && (
            <li className="v5-command-empty" role="presentation">
              <strong>No matching commands</strong>
              <span>Try a broader term or clear the search.</span>
            </li>
          )}
        </ul>

        <footer className="v5-command-footer">
          <div className="v5-command-footer-keys">
            <button
              type="button"
              onClick={() => moving(-1)}
              aria-label="Previous command"
            >
              <kbd>↑</kbd> <kbd>↓</kbd> navigate
            </button>
            <button
              type="button"
              onClick={() => moving(1)}
              aria-label="Next command"
            >
              <kbd>↵</kbd> run
            </button>
          </div>
          <span className="v5-command-footer-count">
            {refreshed.activeIndex + 1} / {Math.max(1, model.rows.length)}
          </span>
        </footer>
      </section>
    </div>
  );
}

export function describeSurface(model: CommandSurfaceModel): string {
  return `${model.rows.length} rows across ${model.groups.size} groups; selected ${model.selectedId ?? "none"}`;
}

export { reducePalette };
