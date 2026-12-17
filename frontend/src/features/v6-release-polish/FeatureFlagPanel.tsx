import { useId } from "react";

import { evaluationsFor, type ReleasePolishState } from "./state";
import { flagExplanation } from "./flags";

export interface FeatureFlagPanelProps {
  flags: ReleasePolishState["flags"];
  subject: string;
  overrides: Record<string, boolean>;
  onSubjectChange: (subject: string) => void;
  onToggleOverride: (key: string) => void;
  onClearOverrides: () => void;
}

export function FeatureFlagPanel({
  flags,
  subject,
  overrides,
  onSubjectChange,
  onToggleOverride,
  onClearOverrides,
}: FeatureFlagPanelProps) {
  const subjectId = useId();
  const evaluations = evaluationsFor(flags, overrides, subject);
  const enabled = evaluations.filter((evaluation) => evaluation.enabled).length;
  const overrideCount = Object.keys(overrides).length;

  return (
    <section className="rp-flags" aria-label="Feature flags">
      <div className="rp-toolbar">
        <div className="rp-field">
          <label htmlFor={subjectId} className="rp-field__label">
            Evaluation subject
          </label>
          <input
            id={subjectId}
            className="rp-input"
            value={subject}
            onChange={(event) => onSubjectChange(event.target.value)}
            placeholder="user-42"
          />
        </div>
        <button
          type="button"
          className="rp-button"
          onClick={onClearOverrides}
          disabled={overrideCount === 0}
        >
          Clear overrides ({overrideCount})
        </button>
      </div>
      <p className="rp-muted" role="status">
        {enabled} of {evaluations.length} flags enabled for{" "}
        {subject || "(no subject)"}
      </p>
      <ul className="rp-flag-list">
        {evaluations.map((evaluation) => {
          const definition = flags.definitions.find(
            (item) => item.key === evaluation.key,
          );
          const overridden = overrides[evaluation.key] !== undefined;
          return (
            <li key={evaluation.key} className="rp-flag">
              <div className="rp-flag__head">
                <code className="rp-flag__key">{evaluation.key}</code>
                <button
                  type="button"
                  role="switch"
                  aria-checked={evaluation.enabled}
                  aria-label={`Toggle ${evaluation.key}`}
                  className={`rp-switch${evaluation.enabled ? " is-on" : ""}`}
                  onClick={() => onToggleOverride(evaluation.key)}
                >
                  <span className="rp-switch__thumb" aria-hidden="true" />
                </button>
              </div>
              {definition !== undefined && definition.description && (
                <p className="rp-flag__description">{definition.description}</p>
              )}
              <p className="rp-muted rp-flag__meta">
                bucket {evaluation.bucket}/100 · rollout{" "}
                {definition === undefined ? 0 : definition.rollout}% ·{" "}
                {overridden ? "override" : "computed"}
              </p>
              <p className="rp-flag__reason">{flagExplanation(evaluation)}</p>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
