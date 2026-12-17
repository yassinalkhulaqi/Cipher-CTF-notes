import { useId, type KeyboardEvent } from "react";

import { KindBadge } from "./KindBadge";
import {
  STATE_LABELS,
  itemPreview,
  type CaptureItem,
  type TriageAction,
} from "./types";

const SHORTCUT_ACTIONS: Readonly<Record<string, TriageAction>> = {
  a: "accept",
  r: "reject",
  s: "snooze",
  w: "wake",
  c: "convert",
  o: "reopen",
};

export interface InboxListProps {
  readonly items: readonly CaptureItem[];
  readonly selectedIndex: number;
  readonly duplicateCounts?: Readonly<Record<string, number>>;
  readonly onSelect: (index: number) => void;
  readonly onTriage: (action: TriageAction) => void;
  readonly label?: string;
}

export function inboxListKey(
  key: string,
  selectedIndex: number,
  length: number,
): { readonly move?: number; readonly action?: TriageAction } | null {
  if (key === "j" || key === "ArrowDown") {
    return { move: Math.min(length - 1, selectedIndex + 1) };
  }
  if (key === "k" || key === "ArrowUp") {
    return { move: Math.max(0, selectedIndex - 1) };
  }
  if (key === "Home") return { move: 0 };
  if (key === "End") return { move: Math.max(0, length - 1) };
  const action = SHORTCUT_ACTIONS[key.toLowerCase()];
  return action ? { action } : null;
}

export function InboxList({
  items,
  selectedIndex,
  duplicateCounts = {},
  onSelect,
  onTriage,
  label = "Inbox items",
}: InboxListProps) {
  const listId = useId();
  const activeIndex = items.length
    ? Math.min(items.length - 1, Math.max(0, selectedIndex))
    : -1;

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const intent = inboxListKey(event.key, activeIndex, items.length);
    if (!intent) return;
    event.preventDefault();
    if (intent.move !== undefined) onSelect(intent.move);
    if (intent.action) onTriage(intent.action);
  };

  return (
    <div
      className="ci-list"
      role="listbox"
      aria-label={label}
      id={listId}
      tabIndex={0}
      onKeyDown={handleKeyDown}
      aria-activedescendant={
        activeIndex >= 0 ? `${listId}-option-${activeIndex}` : undefined
      }
    >
      {items.length === 0 ? (
        <p className="ci-list__empty" role="status">
          No items match the current filters.
        </p>
      ) : (
        items.map((item, index) => {
          const duplicates = duplicateCounts[item.id] ?? 0;
          const selected = index === activeIndex;
          return (
            <div
              key={item.id}
              id={`${listId}-option-${index}`}
              role="option"
              aria-selected={selected}
              className={`ci-list__item${selected ? " ci-list__item--selected" : ""}`}
              onClick={() => onSelect(index)}
            >
              <div className="ci-list__row">
                <KindBadge kind={item.kind} score={item.score} />
                <span className="ci-list__state" data-state={item.state}>
                  {STATE_LABELS[item.state]}
                </span>
                {duplicates ? (
                  <span
                    className="ci-list__dupe"
                    title={`${duplicates} duplicate capture(s)`}
                    aria-label={`${duplicates} duplicates`}
                  >
                    x{duplicates}
                  </span>
                ) : null}
              </div>
              <p className="ci-list__text">{itemPreview(item.text, 140)}</p>
              <div className="ci-list__meta">
                <code>{item.id}</code>
                <span
                  className="ci-list__fp"
                  title={`fingerprint ${item.fingerprint}`}
                >
                  #{item.fingerprint.slice(0, 8)}
                </span>
                {item.snoozeCount ? (
                  <span className="ci-list__snooze">
                    snoozed {item.snoozeCount}x
                  </span>
                ) : null}
              </div>
            </div>
          );
        })
      )}
    </div>
  );
}
