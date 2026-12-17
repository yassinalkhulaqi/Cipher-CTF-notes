import { useId } from "react";

import {
  describeError,
  isRetryable,
  type AppError,
  type ErrorCatalog,
} from "./errors";
import { ErrorDomain, severityRank, type ErrorSeverity } from "./types";

export interface ErrorCatalogBrowserProps {
  catalog: ErrorCatalog;
  query: string;
  domain: ErrorDomain | "all";
  onQueryChange: (query: string) => void;
  onDomainChange: (domain: ErrorDomain | "all") => void;
}

function severityClass(severity: ErrorSeverity): string {
  return `rp-severity rp-severity--${severity}`;
}

export function ErrorCatalogBrowser({
  catalog,
  query,
  domain,
  onQueryChange,
  onDomainChange,
}: ErrorCatalogBrowserProps) {
  const queryId = useId();
  const domainId = useId();
  const matches = catalog
    .search(query)
    .filter((entry) => domain === "all" || entry.domain === domain)
    .sort(
      (left, right) =>
        right.domain.localeCompare(left.domain) ||
        severityRank(right.severity) - severityRank(left.severity),
    );

  const renderEntry = (entry: AppError) => (
    <li key={entry.code} className="rp-error">
      <div className="rp-error__head">
        <code className="rp-error__code">{entry.code}</code>
        <span className={severityClass(entry.severity)}>{entry.severity}</span>
        {isRetryable(entry) && <span className="rp-chip">retryable</span>}
      </div>
      <p className="rp-error__message">{entry.message}</p>
      {entry.remediation && (
        <p className="rp-error__remediation">
          <span className="rp-muted">Remediation: </span>
          {entry.remediation}
        </p>
      )}
      <p className="rp-muted rp-error__meta">
        {entry.domain} · retry {entry.retry}
      </p>
    </li>
  );

  return (
    <section className="rp-errors" aria-label="Error catalog">
      <div className="rp-toolbar">
        <div className="rp-field">
          <label htmlFor={queryId} className="rp-field__label">
            Search errors
          </label>
          <input
            id={queryId}
            type="search"
            className="rp-input"
            value={query}
            placeholder="code, message or remediation"
            onChange={(event) => onQueryChange(event.target.value)}
          />
        </div>
        <div className="rp-field">
          <label htmlFor={domainId} className="rp-field__label">
            Domain
          </label>
          <select
            id={domainId}
            className="rp-input"
            value={domain}
            onChange={(event) =>
              onDomainChange(event.target.value as ErrorDomain | "all")
            }
          >
            <option value="all">All domains</option>
            {catalog.domains().map((entry) => (
              <option key={entry} value={entry}>
                {entry}
              </option>
            ))}
          </select>
        </div>
      </div>
      <p className="rp-muted" role="status">
        {matches.length} of {catalog.size} errors shown
      </p>
      {matches.length === 0 ? (
        <div className="rp-inline-empty">
          <p>No errors match those filters.</p>
          <button
            type="button"
            className="rp-button"
            onClick={() => {
              onQueryChange("");
              onDomainChange("all");
            }}
          >
            Clear filters
          </button>
        </div>
      ) : (
        <ul className="rp-error-list" aria-label="Matching errors">
          {matches.map(renderEntry)}
        </ul>
      )}
      {matches.length > 0 && (
        <details className="rp-details">
          <summary>Show first match summary</summary>
          <p>{describeError(matches[0] as AppError)}</p>
        </details>
      )}
    </section>
  );
}
