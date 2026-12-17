/**
 * Page designer form: paper, orientation, margins, running furniture and
 * widow/orphan policy. Values are validated locally before being applied.
 */

import { useEffect, useId, useState, type FormEvent } from "react";

import {
  DEFAULT_ORPHAN_LINES,
  DEFAULT_WIDOW_LINES,
  MAX_POLICY_LINES,
  ORIENTATIONS,
  PAGE_SIZES,
  PAGE_PRESETS,
  makeMargins,
  type Margins,
  type Orientation,
  type PageLayout,
  type PageSize,
} from "./types";

export interface PageDesignerProps {
  readonly layout: PageLayout;
  readonly widowLines: number;
  readonly orphanLines: number;
  readonly onApply: (layout: PageLayout) => void;
  readonly onPolicy: (widowLines: number, orphanLines: number) => void;
}

interface Draft {
  readonly size: PageSize;
  readonly orientation: Orientation;
  readonly margins: Margins;
  readonly headerHeight: number;
  readonly footerHeight: number;
  readonly showHeader: boolean;
  readonly showFooter: boolean;
  readonly headerText: string;
  readonly footerText: string;
  readonly pageNumbers: boolean;
}

function toDraft(layout: PageLayout): Draft {
  return {
    size: layout.size,
    orientation: layout.orientation,
    margins: layout.margins,
    headerHeight: layout.headerHeight,
    footerHeight: layout.footerHeight,
    showHeader: layout.showHeader,
    showFooter: layout.showFooter,
    headerText: layout.headerText,
    footerText: layout.footerText,
    pageNumbers: layout.pageNumbers,
  };
}

function validateDraft(draft: Draft): string[] {
  const problems: string[] = [];
  for (const [side, value] of Object.entries(draft.margins)) {
    if (!Number.isFinite(value) || value < 0 || value > 288) {
      problems.push(`Margin ${side} must be between 0 and 288 points.`);
    }
  }
  if (draft.headerHeight < 0 || draft.headerHeight > 200) {
    problems.push("Header height must be between 0 and 200 points.");
  }
  if (draft.footerHeight < 0 || draft.footerHeight > 200) {
    problems.push("Footer height must be between 0 and 200 points.");
  }
  return problems;
}

export function PageDesigner({
  layout,
  widowLines,
  orphanLines,
  onApply,
  onPolicy,
}: PageDesignerProps): JSX.Element {
  const [draft, setDraft] = useState<Draft>(() => toDraft(layout));
  const [widow, setWidow] = useState(widowLines);
  const [orphan, setOrphan] = useState(orphanLines);
  const [errors, setErrors] = useState<readonly string[]>([]);
  const prefix = useId();

  useEffect(() => {
    setDraft(toDraft(layout));
  }, [layout]);

  useEffect(() => {
    setWidow(widowLines);
    setOrphan(orphanLines);
  }, [widowLines, orphanLines]);

  const updateMargin = (side: keyof Margins, value: number): void => {
    setDraft((current) => ({
      ...current,
      margins: { ...current.margins, [side]: value },
    }));
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    const problems = validateDraft(draft);
    const policyProblems: string[] = [];
    if (!Number.isInteger(widow) || widow < 1 || widow > MAX_POLICY_LINES) {
      policyProblems.push(
        `Widow lines must be between 1 and ${MAX_POLICY_LINES}.`,
      );
    }
    if (!Number.isInteger(orphan) || orphan < 1 || orphan > MAX_POLICY_LINES) {
      policyProblems.push(
        `Orphan lines must be between 1 and ${MAX_POLICY_LINES}.`,
      );
    }
    const all = [...problems, ...policyProblems];
    setErrors(all);
    if (all.length > 0) return;
    onApply({
      ...draft,
      margins: makeMargins(draft.margins),
    });
    onPolicy(widow, orphan);
  };

  const reset = (): void => {
    setDraft(toDraft(layout));
    setWidow(widowLines);
    setOrphan(orphanLines);
    setErrors([]);
  };

  return (
    <section className="rs-designer" aria-label="Page designer">
      <header className="rs-panel-header">
        <h2>Page design</h2>
      </header>
      <form onSubmit={handleSubmit} className="rs-form">
        <div className="rs-field-grid">
          <div className="rs-field">
            <label htmlFor={`${prefix}-size`}>Paper</label>
            <select
              id={`${prefix}-size`}
              value={draft.size}
              onChange={(event) =>
                setDraft((current) => ({
                  ...current,
                  size: event.target.value as PageSize,
                }))
              }
            >
              {PAGE_SIZES.map((size) => (
                <option key={size} value={size}>
                  {PAGE_PRESETS[size].label} · {PAGE_PRESETS[size].widthPt}×
                  {PAGE_PRESETS[size].heightPt}pt
                </option>
              ))}
            </select>
          </div>
          <div className="rs-field">
            <label htmlFor={`${prefix}-orientation`}>Orientation</label>
            <select
              id={`${prefix}-orientation`}
              value={draft.orientation}
              onChange={(event) =>
                setDraft((current) => ({
                  ...current,
                  orientation: event.target.value as Orientation,
                }))
              }
            >
              {ORIENTATIONS.map((orientation) => (
                <option key={orientation} value={orientation}>
                  {orientation}
                </option>
              ))}
            </select>
          </div>
        </div>

        <fieldset className="rs-fieldset">
          <legend>Margins (points)</legend>
          <div className="rs-margin-grid">
            {(["top", "right", "bottom", "left"] as const).map((side) => (
              <div className="rs-field" key={side}>
                <label htmlFor={`${prefix}-margin-${side}`}>{side}</label>
                <input
                  id={`${prefix}-margin-${side}`}
                  type="number"
                  min={0}
                  max={288}
                  step={1}
                  value={draft.margins[side]}
                  onChange={(event) =>
                    updateMargin(side, Number(event.target.value))
                  }
                />
              </div>
            ))}
          </div>
        </fieldset>

        <fieldset className="rs-fieldset">
          <legend>Running furniture</legend>
          <div className="rs-check-row">
            <label className="rs-check">
              <input
                type="checkbox"
                checked={draft.showHeader}
                onChange={(event) =>
                  setDraft((current) => ({
                    ...current,
                    showHeader: event.target.checked,
                  }))
                }
              />
              Header
            </label>
            <label className="rs-check">
              <input
                type="checkbox"
                checked={draft.showFooter}
                onChange={(event) =>
                  setDraft((current) => ({
                    ...current,
                    showFooter: event.target.checked,
                  }))
                }
              />
              Footer
            </label>
            <label className="rs-check">
              <input
                type="checkbox"
                checked={draft.pageNumbers}
                onChange={(event) =>
                  setDraft((current) => ({
                    ...current,
                    pageNumbers: event.target.checked,
                  }))
                }
              />
              Page numbers
            </label>
          </div>
          <div className="rs-field-grid">
            <div className="rs-field">
              <label htmlFor={`${prefix}-header-text`}>Header text</label>
              <input
                id={`${prefix}-header-text`}
                type="text"
                value={draft.headerText}
                placeholder="Defaults to the report title"
                onChange={(event) =>
                  setDraft((current) => ({
                    ...current,
                    headerText: event.target.value,
                  }))
                }
              />
            </div>
            <div className="rs-field">
              <label htmlFor={`${prefix}-footer-text`}>Footer text</label>
              <input
                id={`${prefix}-footer-text`}
                type="text"
                value={draft.footerText}
                placeholder="Defaults to the classification"
                onChange={(event) =>
                  setDraft((current) => ({
                    ...current,
                    footerText: event.target.value,
                  }))
                }
              />
            </div>
            <div className="rs-field">
              <label htmlFor={`${prefix}-header-height`}>Header height</label>
              <input
                id={`${prefix}-header-height`}
                type="number"
                min={0}
                max={200}
                value={draft.headerHeight}
                onChange={(event) =>
                  setDraft((current) => ({
                    ...current,
                    headerHeight: Number(event.target.value),
                  }))
                }
              />
            </div>
            <div className="rs-field">
              <label htmlFor={`${prefix}-footer-height`}>Footer height</label>
              <input
                id={`${prefix}-footer-height`}
                type="number"
                min={0}
                max={200}
                value={draft.footerHeight}
                onChange={(event) =>
                  setDraft((current) => ({
                    ...current,
                    footerHeight: Number(event.target.value),
                  }))
                }
              />
            </div>
          </div>
        </fieldset>

        <fieldset className="rs-fieldset">
          <legend>Break policy</legend>
          <div className="rs-field-grid">
            <div className="rs-field">
              <label htmlFor={`${prefix}-widow`}>Widow lines</label>
              <input
                id={`${prefix}-widow`}
                type="number"
                min={1}
                max={MAX_POLICY_LINES}
                value={widow}
                onChange={(event) => setWidow(Number(event.target.value))}
              />
            </div>
            <div className="rs-field">
              <label htmlFor={`${prefix}-orphan`}>Orphan lines</label>
              <input
                id={`${prefix}-orphan`}
                type="number"
                min={1}
                max={MAX_POLICY_LINES}
                value={orphan}
                onChange={(event) => setOrphan(Number(event.target.value))}
              />
            </div>
          </div>
          <p className="rs-muted">
            Defaults are {DEFAULT_WIDOW_LINES} widow / {DEFAULT_ORPHAN_LINES}{" "}
            orphan lines.
          </p>
        </fieldset>

        {errors.length > 0 ? (
          <ul className="rs-error-list" role="alert">
            {errors.map((error) => (
              <li key={error}>{error}</li>
            ))}
          </ul>
        ) : null}

        <div className="rs-form-actions">
          <button type="submit" className="rs-button rs-button--primary">
            Apply design
          </button>
          <button type="button" className="rs-button" onClick={reset}>
            Reset
          </button>
        </div>
      </form>
    </section>
  );
}
