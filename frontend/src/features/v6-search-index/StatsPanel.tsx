/**
 * Index statistics panel: counters, checksum and vocabulary density.
 *
 * Values are rendered from `statsRows` so the panel, tests and docs agree on
 * labels and formatting. The checksum is shortened but keeps its full value in
 * the title attribute for copy/paste verification.
 */

import {
  checksumMatches,
  facetDistribution,
  postingsPerTerm,
  shortChecksum,
  statsHealth,
  statsRows,
  tokensPerDocument,
  vocabularyRatio,
} from "./stats";
import { type Facet, type IndexStats } from "./types";

export interface StatsPanelProps {
  readonly stats: IndexStats | null;
  readonly facets?: readonly Facet[];
  readonly expectedChecksum?: string;
  readonly title?: string;
}

export function StatsPanel({
  stats,
  facets = [],
  expectedChecksum = "",
  title = "Index stats",
}: StatsPanelProps): JSX.Element {
  if (!stats) {
    return (
      <section className="si-stats" aria-label={title}>
        <h3 className="si-stats__title">{title}</h3>
        <p className="si-empty si-empty--small">
          Statistics load with the first query.
        </p>
      </section>
    );
  }
  const health = statsHealth(stats);
  const verified = expectedChecksum
    ? checksumMatches(stats.checksum, expectedChecksum)
    : null;
  return (
    <section className="si-stats" aria-label={title}>
      <header className="si-stats__header">
        <h3 className="si-stats__title">{title}</h3>
        <span
          className={`si-badge si-badge--${health}`}
          role="status"
          aria-label={`Index is ${health}`}
        >
          {health}
        </span>
      </header>
      <dl className="si-stats__grid">
        {statsRows(stats).map((row) => (
          <div key={row.key} className="si-stats__row" title={row.hint}>
            <dt>{row.label}</dt>
            <dd>{row.value}</dd>
          </div>
        ))}
      </dl>
      <div className="si-stats__ratios">
        <span title="Postings per distinct term">
          {postingsPerTerm(stats).toFixed(1)} postings/term
        </span>
        <span title="Mean tokens per document">
          {tokensPerDocument(stats).toFixed(1)} tokens/doc
        </span>
        <span title="Share of tokens that are distinct terms">
          {Math.round(vocabularyRatio(stats) * 100)}% vocabulary
        </span>
      </div>
      <p className="si-stats__checksum">
        <span className="si-stats__label">Checksum</span>
        <code title={stats.checksum}>{shortChecksum(stats.checksum)}</code>
        {verified === null ? null : (
          <span className={verified ? "si-ok" : "si-warn"} role="status">
            {verified ? "verified" : "mismatch"}
          </span>
        )}
      </p>
      {facets.length > 0 ? (
        <div className="si-stats__facets">
          {facets.map((facet) => (
            <div key={facet.name} className="si-stats__facet">
              <h4>{facet.name}</h4>
              <ul>
                {facetDistribution(facet)
                  .slice(0, 5)
                  .map((entry) => (
                    <li key={entry.value}>
                      <span>{entry.value}</span>
                      <span>{Math.round(entry.share * 100)}%</span>
                    </li>
                  ))}
              </ul>
            </div>
          ))}
        </div>
      ) : null}
    </section>
  );
}
