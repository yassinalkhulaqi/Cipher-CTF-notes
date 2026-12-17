import type { ChangeEvent, ReactElement } from "react";
import { RotateCcw, Search } from "lucide-react";

import {
  ACTIVITY_KINDS,
  MAX_SEARCH_LENGTH,
  SEVERITIES,
  filterIsEmpty,
  type ActivityFilter,
  type ActivityKind,
  type Severity,
} from "./types";

export interface TimelineFiltersProps {
  filter: ActivityFilter;
  onChange: (filter: Partial<ActivityFilter>) => void;
  onReset: () => void;
}

export function TimelineFilters({
  filter,
  onChange,
  onReset,
}: TimelineFiltersProps): ReactElement {
  const toggleKind = (
    kind: ActivityKind,
    event: ChangeEvent<HTMLInputElement>,
  ): void => {
    const next = event.target.checked
      ? [...filter.kinds, kind]
      : filter.kinds.filter((entry) => entry !== kind);
    onChange({ kinds: next });
  };

  return (
    <form
      className="ta-filters"
      aria-label="Timeline filters"
      onSubmit={(event) => event.preventDefault()}
    >
      <fieldset className="ta-filter-group ta-kinds">
        <legend>Kinds</legend>
        <div className="ta-kind-list">
          {ACTIVITY_KINDS.map((kind) => (
            <label key={kind} className="ta-check">
              <input
                type="checkbox"
                checked={filter.kinds.includes(kind)}
                onChange={(event) => toggleKind(kind, event)}
              />
              <span>{kind}</span>
            </label>
          ))}
        </div>
      </fieldset>

      <div className="ta-filter-group">
        <label className="ta-field" htmlFor="ta-actor">
          Actor
          <input
            id="ta-actor"
            type="text"
            value={filter.actor}
            placeholder="alice"
            onChange={(event) => onChange({ actor: event.target.value })}
          />
        </label>
        <label className="ta-field" htmlFor="ta-severity">
          Minimum severity
          <select
            id="ta-severity"
            value={filter.minSeverity ?? ""}
            onChange={(event) =>
              onChange({
                minSeverity:
                  event.target.value === ""
                    ? null
                    : (event.target.value as Severity),
              })
            }
          >
            <option value="">All severities</option>
            {SEVERITIES.map((severity) => (
              <option key={severity} value={severity}>
                {severity}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="ta-filter-group">
        <label className="ta-field" htmlFor="ta-subject">
          Subject prefix
          <input
            id="ta-subject"
            type="text"
            value={filter.subjectPrefix}
            placeholder="finding:"
            onChange={(event) =>
              onChange({ subjectPrefix: event.target.value })
            }
          />
        </label>
        <label className="ta-field" htmlFor="ta-search">
          <span className="ta-search-label">
            <Search aria-hidden="true" size={12} />
            Payload search
          </span>
          <input
            id="ta-search"
            type="search"
            value={filter.search}
            maxLength={MAX_SEARCH_LENGTH}
            placeholder="token"
            onChange={(event) => onChange({ search: event.target.value })}
          />
        </label>
      </div>

      <div className="ta-filter-actions">
        <button
          type="button"
          className="ta-button"
          onClick={onReset}
          disabled={filterIsEmpty(filter)}
        >
          <RotateCcw aria-hidden="true" size={14} />
          Reset filters
        </button>
      </div>
    </form>
  );
}
