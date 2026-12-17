import { useState, type ReactElement } from "react";
import { FileText, Trophy } from "lucide-react";

import type { ActivityDigest } from "./types";
import { renderDigestText } from "./digest";

export interface DigestCardProps {
  digest: ActivityDigest;
}

export function DigestCard({ digest }: DigestCardProps): ReactElement {
  const [showText, setShowText] = useState(false);
  return (
    <section className="ta-digest" aria-labelledby="ta-digest-title">
      <h3 id="ta-digest-title" className="ta-card-title">
        <Trophy aria-hidden="true" size={14} />
        Digest
      </h3>
      <p className="ta-digest-count">
        <strong>{digest.count}</strong> events · period {digest.period}
      </p>
      <ul className="ta-chips" aria-label="Events by severity">
        {Object.keys(digest.bySeverity)
          .sort()
          .map((severity) => (
            <li key={severity} className={`ta-chip ta-severity-${severity}`}>
              {severity} {digest.bySeverity[severity]}
            </li>
          ))}
      </ul>
      <h4 className="ta-digest-subtitle">Top actors</h4>
      {digest.topActors.length === 0 ? (
        <p className="ta-empty">No actors in this period.</p>
      ) : (
        <ol className="ta-top-actors">
          {digest.topActors.map((entry) => (
            <li key={entry.actor}>
              <span className="ta-actor">{entry.actor}</span>
              <span className="ta-count">{entry.count}</span>
            </li>
          ))}
        </ol>
      )}
      <h4 className="ta-digest-subtitle">Highlights</h4>
      <ul className="ta-highlights">
        {digest.highlights.map((highlight) => (
          <li key={highlight}>{highlight}</li>
        ))}
      </ul>
      <button
        type="button"
        className="ta-button ta-toggle"
        aria-expanded={showText}
        aria-controls="ta-digest-text"
        onClick={() => setShowText((value) => !value)}
      >
        <FileText aria-hidden="true" size={14} />
        {showText ? "Hide text digest" : "Show text digest"}
      </button>
      {showText ? (
        <pre id="ta-digest-text" className="ta-digest-text">
          {renderDigestText(digest)}
        </pre>
      ) : null}
      <p className="ta-checksum">checksum {digest.checksum}</p>
    </section>
  );
}
