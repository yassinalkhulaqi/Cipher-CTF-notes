/**
 * Grouped shortcut reference.
 *
 * Renders the shortcut map as accessible tables, one per category, with a
 * text filter and a platform switcher. Filtering is local and pure.
 */

import { useId, useMemo, useState } from "react";

import { formatKeyChord, parseKeyChord } from "./keybindings";
import { Platform, type ShortcutGroup } from "./types";

export interface ShortcutMapProps {
  readonly groups: readonly ShortcutGroup[];
  readonly platform?: Platform;
  readonly onPlatformChange?: (platform: Platform) => void;
  readonly title?: string;
}

export function ShortcutMap({
  groups,
  platform = Platform.LINUX,
  onPlatformChange,
  title = "Keyboard shortcuts",
}: ShortcutMapProps): JSX.Element {
  const [filter, setFilter] = useState("");
  const filterId = useId();
  const normalized = filter.trim().toLowerCase();

  const visible = useMemo(() => {
    if (normalized.length === 0) return groups;
    return groups
      .map((group) => ({
        category: group.category,
        entries: group.entries.filter(
          (entry) =>
            entry.title.toLowerCase().includes(normalized) ||
            entry.commandId.toLowerCase().includes(normalized) ||
            entry.binding.toLowerCase().includes(normalized),
        ),
      }))
      .filter((group) => group.entries.length > 0);
  }, [groups, normalized]);

  const total = visible.reduce((sum, group) => sum + group.entries.length, 0);

  return (
    <section className="v6-cc-shortcuts" aria-label={title}>
      <header className="v6-cc-shortcuts__header">
        <h2 className="v6-cc-shortcuts__title">{title}</h2>
        <label className="v6-cc-shortcuts__filter" htmlFor={filterId}>
          Filter
        </label>
        <input
          id={filterId}
          className="v6-cc-shortcuts__filter-input"
          type="search"
          value={filter}
          placeholder="Filter shortcuts…"
          onChange={(event) => setFilter(event.target.value)}
        />
        {onPlatformChange !== undefined && (
          <select
            className="v6-cc-shortcuts__platform"
            aria-label="Platform"
            value={platform}
            onChange={(event) =>
              onPlatformChange(event.target.value as Platform)
            }
          >
            {Object.values(Platform).map((entry) => (
              <option key={entry} value={entry}>
                {entry}
              </option>
            ))}
          </select>
        )}
        <p className="v6-cc-shortcuts__count" role="status">
          {total} shortcuts
        </p>
      </header>

      {visible.length === 0 && (
        <p className="v6-cc-shortcuts__empty">No shortcuts match the filter.</p>
      )}

      {visible.map((group) => (
        <section
          key={group.category}
          className="v6-cc-shortcuts__group"
          aria-labelledby={`shortcut-heading-${group.category}`}
        >
          <h3
            id={`shortcut-heading-${group.category}`}
            className="v6-cc-shortcuts__group-title"
          >
            {group.category}
          </h3>
          <table className="v6-cc-shortcuts__table">
            <caption className="v6-cc-shortcuts__caption">
              {group.category} shortcuts
            </caption>
            <thead>
              <tr>
                <th scope="col">Shortcut</th>
                <th scope="col">Command</th>
                <th scope="col">When</th>
              </tr>
            </thead>
            <tbody>
              {group.entries.map((entry) => (
                <tr
                  key={`${group.category}-${entry.commandId}-${entry.binding}`}
                  className="v6-cc-shortcuts__row"
                  data-v6-enabled={entry.enabled}
                >
                  <td>
                    <kbd className="v6-cc-shortcuts__kbd">
                      {displayBinding(entry.binding, platform)}
                    </kbd>
                  </td>
                  <td>
                    <span className="v6-cc-shortcuts__command">
                      {entry.title}
                    </span>
                    <code className="v6-cc-shortcuts__id">
                      {entry.commandId}
                    </code>
                  </td>
                  <td>
                    {entry.when.length > 0 ? (
                      <code className="v6-cc-shortcuts__when">
                        {entry.when}
                      </code>
                    ) : (
                      <span aria-label="always">always</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      ))}
    </section>
  );
}

function displayBinding(binding: string, platform: Platform): string {
  try {
    return formatKeyChord(parseKeyChord(binding), platform);
  } catch {
    return binding;
  }
}

export default ShortcutMap;
