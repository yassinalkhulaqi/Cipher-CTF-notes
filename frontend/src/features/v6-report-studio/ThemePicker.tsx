/**
 * Theme picker as an accessible radio group with palette swatches and a
 * computed WCAG contrast grade per theme.
 */

import { useId } from "react";

import {
  themeContrastGrade,
  themeContrastPairs,
  themeSwatches,
  type ContrastPair,
} from "./theme";
import type { Theme } from "./types";

export interface ThemePickerProps {
  readonly themes: readonly Theme[];
  readonly selectedId: string;
  readonly onChange: (themeId: string) => void;
}

export function ThemePicker({
  themes,
  selectedId,
  onChange,
}: ThemePickerProps): JSX.Element {
  const groupName = useId();
  const descriptionId = useId();

  return (
    <section className="rs-theme-picker" aria-label="Theme">
      <header className="rs-panel-header">
        <h2>Theme</h2>
      </header>
      <p className="rs-muted" id={descriptionId}>
        Print-safe palettes with measured contrast.
      </p>
      <div
        role="radiogroup"
        aria-labelledby={`${groupName}-label`}
        className="rs-theme-list"
      >
        <span id={`${groupName}-label`} className="rs-visually-hidden">
          Report theme
        </span>
        {themes.map((theme) => {
          const selected = theme.id === selectedId;
          const grade = themeContrastGrade(theme);
          return (
            <label
              key={theme.id}
              className={`rs-theme-option${selected ? " is-selected" : ""}`}
            >
              <input
                type="radio"
                name={groupName}
                value={theme.id}
                checked={selected}
                onChange={() => onChange(theme.id)}
                aria-describedby={descriptionId}
              />
              <span className="rs-theme-body">
                <span className="rs-theme-heading">
                  <span className="rs-theme-name">{theme.name}</span>
                  <span
                    className={`rs-badge rs-badge--${grade === "Fail" ? "danger" : "neutral"}`}
                    title="WCAG contrast grade"
                  >
                    {grade}
                  </span>
                </span>
                <span className="rs-swatches" aria-hidden="true">
                  {themeSwatches(theme).map((color, index) => (
                    <span
                      key={`${color}-${index}`}
                      className="rs-swatch"
                      style={{ backgroundColor: color }}
                    />
                  ))}
                </span>
                <span className="rs-theme-description">
                  {theme.description}
                </span>
                {selected ? (
                  <span className="rs-contrast-list">
                    {themeContrastPairs(theme)
                      .slice(0, 4)
                      .map((pair) => (
                        <ContrastRow key={pair.label} pair={pair} />
                      ))}
                  </span>
                ) : null}
              </span>
            </label>
          );
        })}
      </div>
    </section>
  );
}

function ContrastRow({ pair }: { readonly pair: ContrastPair }): JSX.Element {
  return (
    <span className="rs-contrast-row">
      <span
        className="rs-contrast-chip"
        style={{ color: pair.foreground, backgroundColor: pair.background }}
        aria-hidden="true"
      >
        Aa
      </span>
      <span className="rs-contrast-label">{pair.label}</span>
      <span className="rs-contrast-ratio">
        {pair.ratio.toFixed(2)}:1 · {pair.level}
      </span>
    </span>
  );
}
