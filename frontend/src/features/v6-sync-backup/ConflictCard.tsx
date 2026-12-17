/**
 * Conflict card: one concurrent-edit record with resolution choices.
 *
 * The strategies are a radio group inside a fieldset, so the legend labels the
 * group and arrow keys move between options natively. The merge preview is
 * rendered as text inside `aria-live="polite"` so choosing a strategy announces
 * the outcome without stealing focus.
 */

import { useId } from "react";

import type { ResolutionPreview } from "./merge";
import {
  STRATEGIES,
  conflictKindLabel,
  strategyLabel,
  type ConflictRecord,
  type ResolutionStrategy,
} from "./types";

export interface ConflictCardProps {
  readonly conflict: ConflictRecord;
  readonly strategy: ResolutionStrategy;
  readonly preview: ResolutionPreview | null;
  readonly onStrategyChange: (strategy: ResolutionStrategy) => void;
  readonly onResolve: (
    conflictId: string,
    strategy: ResolutionStrategy,
  ) => void;
}

export function ConflictCard({
  conflict,
  strategy,
  preview,
  onStrategyChange,
  onResolve,
}: ConflictCardProps): JSX.Element {
  const groupId = useId();
  const titleId = `${groupId}-title`;
  const previewId = `${groupId}-preview`;
  return (
    <article className="sb-conflict" aria-labelledby={titleId}>
      <header className="sb-conflict__header">
        <h4 id={titleId} className="sb-conflict__title">
          {conflict.entityId}
        </h4>
        <span className={`sb-status sb-status--${conflict.status}`}>
          {conflict.status}
        </span>
      </header>
      <p className="sb-conflict__kind">
        {conflictKindLabel(conflict.kind)} · {conflict.heads.length} heads
      </p>
      {conflict.overlappingFields.length > 0 ? (
        <p className="sb-conflict__fields">
          Overlapping fields:{" "}
          {conflict.overlappingFields.map((field) => (
            <code key={field} className="sb-code">
              {field}
            </code>
          ))}
        </p>
      ) : null}
      <fieldset className="sb-strategies">
        <legend>Resolution strategy</legend>
        {STRATEGIES.map((option) => (
          <label key={option} className="sb-strategy">
            <input
              type="radio"
              name={groupId}
              value={option}
              checked={strategy === option}
              onChange={() => onStrategyChange(option)}
            />
            <span>{strategyLabel(option)}</span>
          </label>
        ))}
      </fieldset>
      <ul className="sb-head-list" aria-label="Conflicting heads">
        {conflict.heads.map((head) => (
          <li key={head}>
            <code className="sb-code">{head}</code>
            {head === conflict.winner ? (
              <span className="sb-badge sb-badge--muted"> winner</span>
            ) : null}
          </li>
        ))}
      </ul>
      {preview === null ? null : (
        <div
          className="sb-preview"
          id={previewId}
          aria-live="polite"
          aria-atomic="true"
        >
          <h5 className="sb-preview__title">Preview</h5>
          <ul className="sb-preview__entities">
            {preview.entities.map((entity) => (
              <li key={entity.id}>
                <strong>{entity.id}</strong>
                {entity.deleted ? (
                  <span className="sb-tag sb-tag--danger"> deleted</span>
                ) : null}
                <pre className="sb-pre">
                  {JSON.stringify(entity.payload, null, 2)}
                </pre>
              </li>
            ))}
          </ul>
          {preview.unresolvedFields.length > 0 ? (
            <p className="sb-warning">
              Still overlapping: {preview.unresolvedFields.join(", ")}
            </p>
          ) : (
            <p className="sb-hint">
              {preview.resolves
                ? "This strategy resolves the conflict."
                : "This strategy keeps the conflict open for review."}
            </p>
          )}
        </div>
      )}
      <button
        type="button"
        className="sb-button"
        onClick={() => onResolve(conflict.conflictId, strategy)}
      >
        Apply {strategyLabel(strategy)}
      </button>
    </article>
  );
}
