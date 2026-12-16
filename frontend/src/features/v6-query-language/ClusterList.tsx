/**
 * Cluster list: matching records grouped by one field, largest group first.
 */

import type { ClusterReport } from "./types";

export interface ClusterListProps {
  readonly report: ClusterReport | null;
  readonly activeKey?: string | null;
  readonly onSelect?: (key: string) => void;
  readonly onClear?: () => void;
  readonly title?: string;
}

export function ClusterList({
  report,
  activeKey = null,
  onSelect,
  onClear,
  title = "Clusters",
}: ClusterListProps) {
  if (report === null) {
    return (
      <section className="ql-cluster-list" aria-label={title}>
        <h3>{title}</h3>
        <p className="ql-empty">Set a cluster field to group matches.</p>
      </section>
    );
  }
  return (
    <section className="ql-cluster-list" aria-label={title}>
      <header className="ql-section-header">
        <h3>
          {title} by {report.field}
        </h3>
        {activeKey !== null && onClear !== undefined && (
          <button type="button" className="ql-link" onClick={onClear}>
            Clear selection
          </button>
        )}
      </header>
      {report.clusters.length === 0 ? (
        <p className="ql-empty">No clustered values in the current matches.</p>
      ) : (
        <ul className="ql-clusters">
          {report.clusters.map((cluster) => (
            <li key={cluster.key}>
              <button
                type="button"
                className="ql-cluster"
                aria-pressed={cluster.key === activeKey}
                onClick={() => onSelect?.(cluster.key)}
              >
                <span className="ql-cluster-key">
                  {cluster.key === "" ? "(empty)" : cluster.key}
                </span>
                <span className="ql-count">{cluster.count}</span>
                {cluster.samples.length > 0 && (
                  <span className="ql-cluster-samples">
                    {cluster.samples.map((sample) => `#${sample}`).join(" ")}
                  </span>
                )}
              </button>
            </li>
          ))}
        </ul>
      )}
      {report.missing > 0 && (
        <p className="ql-muted">{report.missing} without this field</p>
      )}
      {report.distinct > report.clusters.length && (
        <p className="ql-muted">
          Showing {report.clusters.length} of {report.distinct}
        </p>
      )}
    </section>
  );
}
