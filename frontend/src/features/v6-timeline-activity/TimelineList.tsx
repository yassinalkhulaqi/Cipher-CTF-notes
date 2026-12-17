import type { ReactElement } from "react";
import { ChevronRight } from "lucide-react";

import {
  GROUP_FIELDS,
  Severity,
  type ActivityEvent,
  type GroupField,
} from "./types";
import { groupEvents } from "./grouping";

export interface TimelineListProps {
  events: readonly ActivityEvent[];
  field: GroupField;
  selected: number | null;
  onFieldChange: (field: GroupField) => void;
  onSelect: (sequence: number) => void;
}

function severityClass(severity: Severity): string {
  return `ta-severity ta-severity-${severity}`;
}

export function TimelineList({
  events,
  field,
  selected,
  onFieldChange,
  onSelect,
}: TimelineListProps): ReactElement {
  const grouping = groupEvents(events, field);
  return (
    <div className="ta-list-panel">
      <div className="ta-list-header">
        <h3>Events</h3>
        <label className="ta-field ta-inline" htmlFor="ta-group-field">
          Group by
          <select
            id="ta-group-field"
            value={field}
            onChange={(event) =>
              onFieldChange(event.target.value as GroupField)
            }
          >
            {GROUP_FIELDS.map((entry) => (
              <option key={entry} value={entry}>
                {entry}
              </option>
            ))}
          </select>
        </label>
      </div>

      {grouping.groups.length === 0 ? (
        <p className="ta-empty" role="status">
          No events match the current filter.
        </p>
      ) : (
        <div className="ta-groups">
          {grouping.groups.map((group) => {
            const entries = events.filter((event) => {
              if (field === "actor") return event.actor === group.key;
              if (field === "kind") return event.kind === group.key;
              if (field === "subject") return event.subject === group.key;
              return event.severity === group.key;
            });
            return (
              <section
                key={group.key}
                className="ta-group"
                aria-labelledby={`ta-group-${group.key}`}
              >
                <h4 id={`ta-group-${group.key}`} className="ta-group-title">
                  <ChevronRight aria-hidden="true" size={12} />
                  {group.key}
                  <span
                    className="ta-count"
                    aria-label={`${group.count} events`}
                  >
                    {group.count}
                  </span>
                  <span className="ta-range">
                    #{group.firstSequence}–#{group.lastSequence}
                  </span>
                </h4>
                <ul className="ta-events">
                  {entries.map((event) => {
                    const isSelected = selected === event.sequence;
                    return (
                      <li key={event.sequence}>
                        <button
                          type="button"
                          className="ta-event"
                          aria-pressed={isSelected}
                          onClick={() => onSelect(event.sequence)}
                        >
                          <span className="ta-seq">#{event.sequence}</span>
                          <span className={severityClass(event.severity)}>
                            {event.severity}
                          </span>
                          <span className="ta-kind">{event.kind}</span>
                          <span className="ta-actor">{event.actor}</span>
                          <span className="ta-subject">{event.subject}</span>
                          <span className="ta-date">
                            {event.date || "undated"}
                          </span>
                          <span className="ta-summary">
                            {event.summary || "no payload"}
                          </span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}
