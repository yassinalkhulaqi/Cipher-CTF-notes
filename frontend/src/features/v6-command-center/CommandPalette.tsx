/**
 * Accessible command palette.
 *
 * The component is a controlled view over the zustand store: it renders the
 * grouped matches, exposes a combobox/listbox pair with `aria-activedescendant`
 * and handles arrow, home/end, enter, tab and escape keys. It performs no
 * search itself; ranking lives in `search.ts` and `state.ts`.
 */

import { useId, type KeyboardEvent } from "react";
import { useStore } from "zustand";

import {
  PaletteScope,
  activeItem,
  commandCenterStore,
  paletteGroups,
  paletteItems,
  paletteQuery,
  paletteStatus,
  pendingCommand,
  reducePalette,
  type CommandCenterStore,
  type PaletteScope as PaletteScopeName,
} from "./state";
import type { Platform } from "./types";

export interface CommandPaletteProps {
  readonly store?: CommandCenterStore;
  readonly platform?: Platform;
  readonly label?: string;
  readonly placeholder?: string;
}

const SCOPE_CYCLE: readonly PaletteScopeName[] = [
  PaletteScope.ALL,
  PaletteScope.RECENT,
  PaletteScope.CATEGORY,
];

export function CommandPalette({
  store = commandCenterStore,
  platform,
  label = "Command palette",
  placeholder = "Type a command…",
}: CommandPaletteProps): JSX.Element {
  const state = useStore(store);
  const groups = paletteGroups(state);
  const items = paletteItems(state);
  const active = activeItem(state);
  const pending = pendingCommand(state);
  const listId = useId();
  const inputId = useId();
  const hintId = useId();

  const dispatch = (action: Parameters<typeof reducePalette>[1]): void => {
    store.setState((current) => reducePalette(current, action));
  };

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>): void => {
    switch (event.key) {
      case "ArrowDown":
        event.preventDefault();
        dispatch({ type: "list/move", delta: 1 });
        break;
      case "ArrowUp":
        event.preventDefault();
        dispatch({ type: "list/move", delta: -1 });
        break;
      case "Home":
        event.preventDefault();
        dispatch({ type: "list/set", index: 0 });
        break;
      case "End":
        event.preventDefault();
        dispatch({ type: "list/set", index: items.length - 1 });
        break;
      case "Tab": {
        event.preventDefault();
        const index = SCOPE_CYCLE.indexOf(state.scope);
        const nextScope = SCOPE_CYCLE[(index + 1) % SCOPE_CYCLE.length];
        dispatch({ type: "scope/set", scope: nextScope });
        break;
      }
      case "Enter": {
        if (active === null) return;
        event.preventDefault();
        dispatch({ type: "palette/activate", commandId: active.commandId });
        dispatch({ type: "invocation/record", commandId: active.commandId });
        if (event.shiftKey) return;
        dispatch({ type: "palette/commit" });
        break;
      }
      case "Escape":
        event.preventDefault();
        dispatch({ type: "palette/close" });
        break;
      default:
        break;
    }
  };

  return (
    <section
      className="v6-cc-palette"
      role="dialog"
      aria-label={label}
      aria-describedby={hintId}
      data-v6-platform={platform ?? state.platform}
      data-v6-open={state.open}
    >
      <header className="v6-cc-palette__header">
        <label className="v6-cc-palette__label" htmlFor={inputId}>
          {label}
        </label>
        <input
          id={inputId}
          className="v6-cc-palette__input"
          type="text"
          role="combobox"
          aria-expanded={state.open}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={
            active === null ? undefined : `${listId}-option-${active.commandId}`
          }
          autoComplete="off"
          spellCheck={false}
          placeholder={placeholder}
          value={paletteQuery(state)}
          onChange={(event) =>
            dispatch({ type: "query/set", query: event.target.value })
          }
          onKeyDown={onKeyDown}
        />
        <span className="v6-cc-palette__scope" aria-live="polite">
          {state.scope}
        </span>
      </header>

      {pending !== null && (
        <p className="v6-cc-palette__pending" role="status">
          Selected <code>{pending}</code>
        </p>
      )}

      <div
        id={listId}
        className="v6-cc-palette__list"
        role="listbox"
        aria-label="Commands"
        aria-multiselectable="false"
      >
        {groups.length === 0 && (
          <p className="v6-cc-palette__empty" role="status">
            No commands match the current query.
          </p>
        )}
        {groups.map((group) => (
          <div
            key={group.category}
            className="v6-cc-palette__group"
            role="group"
            aria-labelledby={`${listId}-group-${group.category}`}
          >
            <h3
              id={`${listId}-group-${group.category}`}
              className="v6-cc-palette__group-title"
            >
              {group.category}
            </h3>
            {group.items.map((item) => {
              const selected = active?.commandId === item.commandId;
              return (
                <div
                  key={item.commandId}
                  id={`${listId}-option-${item.commandId}`}
                  className="v6-cc-palette__option"
                  role="option"
                  aria-selected={selected}
                  tabIndex={-1}
                  data-v6-selected={selected}
                  onClick={() =>
                    dispatch({
                      type: "palette/activate",
                      commandId: item.commandId,
                    })
                  }
                >
                  <span className="v6-cc-palette__option-title">
                    {item.title}
                  </span>
                  <span className="v6-cc-palette__option-id">
                    {item.commandId}
                  </span>
                  {item.binding.length > 0 && (
                    <kbd className="v6-cc-palette__kbd">{item.binding}</kbd>
                  )}
                </div>
              );
            })}
          </div>
        ))}
      </div>

      <footer className="v6-cc-palette__footer">
        <span id={hintId} className="v6-cc-palette__hint">
          ↑↓ move · Enter run · Tab scope · Esc close
        </span>
        <span className="v6-cc-palette__status" aria-live="polite">
          {paletteStatus(state)}
        </span>
      </footer>
    </section>
  );
}

export default CommandPalette;
