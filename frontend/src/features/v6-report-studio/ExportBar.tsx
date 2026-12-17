/**
 * Export bar: format tabs, an export trigger and a read-only preview of the
 * generated body.
 */

import { useId, useState } from "react";

import { EXPORT_FORMATS, EXPORT_LABELS, type ExportFormat } from "./types";

export interface ExportBarProps {
  readonly format: ExportFormat;
  readonly body: string;
  readonly busy?: boolean;
  readonly onFormat: (format: ExportFormat) => void;
  readonly onExport: () => void;
}

export function ExportBar({
  format,
  body,
  busy = false,
  onFormat,
  onExport,
}: ExportBarProps): JSX.Element {
  const base = useId();
  const [copied, setCopied] = useState(false);

  const copy = async (): Promise<void> => {
    if (!navigator.clipboard) {
      setCopied(false);
      return;
    }
    try {
      await navigator.clipboard.writeText(body);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  return (
    <section className="rs-export" aria-label="Export">
      <div className="rs-export-header">
        <div role="tablist" aria-label="Export format" className="rs-tabs">
          {EXPORT_FORMATS.map((entry) => (
            <button
              key={entry}
              type="button"
              role="tab"
              id={`${base}-tab-${entry}`}
              aria-selected={entry === format}
              aria-controls={`${base}-panel`}
              tabIndex={entry === format ? 0 : -1}
              className={`rs-tab${entry === format ? " is-active" : ""}`}
              onClick={() => onFormat(entry)}
            >
              {EXPORT_LABELS[entry]}
            </button>
          ))}
        </div>
        <div className="rs-export-actions">
          <span className="rs-export-count rs-muted" aria-live="polite">
            {body.length > 0
              ? `${body.split(/\r?\n/).length - 1} lines`
              : "No preview yet"}
          </span>
          <button
            type="button"
            className="rs-button"
            onClick={() => {
              void copy();
            }}
            disabled={body.length === 0}
          >
            {copied ? "Copied" : "Copy"}
          </button>
          <button
            type="button"
            className="rs-button rs-button--primary"
            onClick={onExport}
            disabled={busy}
          >
            {busy ? "Rendering…" : `Render ${EXPORT_LABELS[format]}`}
          </button>
        </div>
      </div>
      <div
        role="tabpanel"
        id={`${base}-panel`}
        aria-labelledby={`${base}-tab-${format}`}
        tabIndex={0}
        className="rs-export-panel"
      >
        <pre
          className="rs-export-preview"
          aria-label={`${EXPORT_LABELS[format]} preview`}
        >
          {body.length > 0
            ? body
            : "Choose a format and render to preview the export."}
        </pre>
      </div>
    </section>
  );
}
