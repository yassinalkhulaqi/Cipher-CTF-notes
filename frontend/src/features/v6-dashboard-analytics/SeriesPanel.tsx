import { useState, type FormEvent, type ReactElement } from "react";

import { formatNumber, type MetricSeries } from "./types";

export interface SeriesPanelProps {
  series: readonly MetricSeries[];
  selected: string | null;
  onSelect: (name: string) => void;
  onRecord: (name: string, value: number) => void;
  onRemove: (name: string) => void;
}

export function SeriesPanel({
  series,
  selected,
  onSelect,
  onRecord,
  onRemove,
}: SeriesPanelProps): ReactElement {
  const [value, setValue] = useState("1");
  const [error, setError] = useState("");
  const current = series.find((entry) => entry.name === selected) ?? null;

  const submit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    if (current === null) return;
    const parsed = Number.parseFloat(value);
    if (!Number.isFinite(parsed)) {
      setError("Value must be a finite number");
      return;
    }
    setError("");
    onRecord(current.name, parsed);
  };

  return (
    <aside className="da-sidebar" aria-label="Metric series">
      <h3>Series</h3>
      {series.length === 0 ? (
        <p className="da-empty">No series loaded.</p>
      ) : (
        <ul className="da-series-list">
          {series.map((entry) => {
            const latest = entry.samples[entry.samples.length - 1];
            const active = entry.name === selected;
            return (
              <li key={entry.name}>
                <button
                  type="button"
                  className={
                    active
                      ? "da-series-item da-series-item-active"
                      : "da-series-item"
                  }
                  aria-pressed={active}
                  onClick={() => onSelect(entry.name)}
                >
                  <span className="da-series-name">{entry.name}</span>
                  <span className="da-series-value">
                    {latest === undefined
                      ? "no samples"
                      : `${formatNumber(latest.value)} ${entry.unit}`}
                  </span>
                </button>
                <button
                  type="button"
                  className="da-button da-button-danger"
                  onClick={() => onRemove(entry.name)}
                  aria-label={`Remove ${entry.name}`}
                >
                  Remove
                </button>
              </li>
            );
          })}
        </ul>
      )}
      <form
        className="da-record"
        onSubmit={submit}
        aria-label="Record a sample"
      >
        <label htmlFor="da-record-value">Record value</label>
        <input
          id="da-record-value"
          type="number"
          step="any"
          value={value}
          onChange={(event) => setValue(event.target.value)}
        />
        <button type="submit" className="da-button" disabled={current === null}>
          Record
        </button>
        {error === "" ? null : (
          <p className="da-error" role="alert">
            {error}
          </p>
        )}
      </form>
    </aside>
  );
}
