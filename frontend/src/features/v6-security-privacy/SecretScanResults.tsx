import { useId, type KeyboardEvent } from "react";

import { summarizeFindings } from "./scanning";
import {
  Confidence,
  confidenceRank,
  describeFinding,
  type ScanFindingWire,
  type ScanResultWire,
} from "./types";

export interface SecretScanResultsProps {
  result: ScanResultWire | null;
  selected?: number;
  onSelect?: (index: number) => void;
  onClear?: () => void;
}

const CONFIDENCE_LABEL: Record<Confidence, string> = {
  [Confidence.LOW]: "Low",
  [Confidence.MEDIUM]: "Medium",
  [Confidence.HIGH]: "High",
};

function strongest(findings: readonly ScanFindingWire[]): Confidence {
  return findings.reduce<Confidence>(
    (best, finding) =>
      confidenceRank(finding.confidence) > confidenceRank(best)
        ? finding.confidence
        : best,
    Confidence.LOW,
  );
}

export function SecretScanResults({
  result,
  selected = 0,
  onSelect,
  onClear,
}: SecretScanResultsProps) {
  const headingId = useId();
  const listId = useId();
  if (result === null) {
    return (
      <section className="v6sp-panel" aria-labelledby={headingId}>
        <header className="v6sp-panel-header">
          <h2 className="v6sp-panel-title" id={headingId}>
            Secret scan
          </h2>
        </header>
        <p className="v6sp-empty" role="status">
          No scan has run. Paste text into the scanner to see masked findings
          with their spans.
        </p>
      </section>
    );
  }
  const findings = result.findings;
  const summary = result.summary ?? summarizeFindings(findings);
  const active = findings[selected] ?? null;
  const best = strongest(findings);

  const onKeyDown = (event: KeyboardEvent<HTMLUListElement>) => {
    if (findings.length === 0) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const delta = event.key === "ArrowDown" ? 1 : -1;
      const next = Math.min(findings.length - 1, Math.max(0, selected + delta));
      onSelect?.(next);
    } else if (event.key === "Home") {
      event.preventDefault();
      onSelect?.(0);
    } else if (event.key === "End") {
      event.preventDefault();
      onSelect?.(findings.length - 1);
    }
  };

  return (
    <section className="v6sp-panel" aria-labelledby={headingId}>
      <header className="v6sp-panel-header">
        <div>
          <h2 className="v6sp-panel-title" id={headingId}>
            Secret scan
          </h2>
          <p className="v6sp-panel-subtitle">
            {summary.total} finding(s) across {result.text_length} characters ·
            highest {CONFIDENCE_LABEL[best]}
          </p>
        </div>
        {onClear ? (
          <button
            type="button"
            className="v6sp-button v6sp-button-ghost"
            onClick={onClear}
          >
            Clear
          </button>
        ) : null}
      </header>
      {findings.length === 0 ? (
        <p className="v6sp-empty" role="status">
          Nothing sensitive was detected. Previews are always masked.
        </p>
      ) : (
        <>
          <ul
            className="v6sp-findings"
            id={listId}
            role="listbox"
            aria-label="Secret findings"
            aria-activedescendant={
              active ? `${listId}-option-${selected}` : undefined
            }
            tabIndex={0}
            onKeyDown={onKeyDown}
          >
            {findings.map((finding, index) => (
              <li
                key={`${finding.rule_id}-${finding.start}-${index}`}
                id={`${listId}-option-${index}`}
                role="option"
                aria-selected={index === selected}
                className={`v6sp-finding${index === selected ? " is-selected" : ""}`}
                onClick={() => onSelect?.(index)}
              >
                <span className="v6sp-finding-main">
                  <span className="v6sp-finding-rule">{finding.rule_id}</span>
                  <code className="v6sp-finding-preview">
                    {finding.preview}
                  </code>
                </span>
                <span className="v6sp-finding-meta">
                  <span className="v6sp-badge">{finding.kind}</span>
                  <span
                    className={`v6sp-badge v6sp-badge-${finding.confidence}`}
                  >
                    {CONFIDENCE_LABEL[finding.confidence]}
                  </span>
                  <span className="v6sp-caption">line {finding.line}</span>
                </span>
              </li>
            ))}
          </ul>
          <div className="v6sp-finding-detail" aria-live="polite">
            {active ? (
              <>
                <p className="v6sp-caption">{describeFinding(active)}</p>
                <p className="v6sp-caption">
                  span {active.start}–{active.end} ({active.end - active.start}{" "}
                  characters)
                </p>
              </>
            ) : (
              <p className="v6sp-caption">
                Select a finding to inspect its span.
              </p>
            )}
          </div>
          <div className="v6sp-scan-preview">
            <h3 className="v6sp-subheading">Redacted preview</h3>
            <pre className="v6sp-pre" aria-label="Redacted text preview">
              {result.redacted_preview}
            </pre>
          </div>
        </>
      )}
    </section>
  );
}
