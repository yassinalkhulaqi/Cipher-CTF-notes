import { useId, type FormEvent, type KeyboardEvent } from "react";

import { KindBadge } from "./KindBadge";
import { truncateText, type Candidate } from "./types";

export interface CaptureBarProps {
  readonly value: string;
  readonly candidates?: readonly Candidate[];
  readonly onChange: (text: string) => void;
  readonly onSubmit: (text: string) => void;
  readonly disabled?: boolean;
}

export function captureSummary(candidates: readonly Candidate[]): string {
  if (!candidates.length) return "Nothing classified yet";
  const counts = new Map<string, number>();
  for (const candidate of candidates) {
    const key = candidate.classification.kind;
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  return [...counts.entries()]
    .map(([kind, count]) => `${count} ${kind}`)
    .join(" · ");
}

export function CaptureBar({
  value,
  candidates = [],
  onChange,
  onSubmit,
  disabled = false,
}: CaptureBarProps) {
  const inputId = useId();
  const hintId = useId();
  const previewId = useId();
  const canSubmit = Boolean(value.trim()) && !disabled;

  const submit = () => {
    if (canSubmit) onSubmit(value);
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    submit();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      submit();
    }
  };

  return (
    <form className="ci-bar" onSubmit={handleSubmit} aria-label="Quick capture">
      <label className="ci-bar__label" htmlFor={inputId}>
        Quick capture
      </label>
      <textarea
        id={inputId}
        className="ci-bar__input"
        value={value}
        rows={3}
        spellCheck={false}
        placeholder="Paste a URL, flag, hash, IP, code block, credential or note..."
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={handleKeyDown}
        aria-describedby={`${hintId} ${previewId}`}
        disabled={disabled}
      />
      <p id={hintId} className="ci-bar__hint">
        Ctrl+Enter captures. Repeated content is folded by fingerprint.
      </p>
      <div
        id={previewId}
        className="ci-bar__preview"
        aria-live="polite"
        aria-label="Classification preview"
      >
        <p className="ci-bar__summary">{captureSummary(candidates)}</p>
        {candidates.length ? (
          <ul className="ci-bar__tokens">
            {candidates.map((candidate, index) => (
              <li
                className="ci-bar__token"
                key={`${candidate.span.start}-${candidate.classification.kind}-${index}`}
              >
                <KindBadge
                  kind={candidate.classification.kind}
                  score={candidate.classification.score}
                />
                <span className="ci-bar__token-text">
                  {truncateText(candidate.text.replace(/\s+/g, " "), 48)}
                </span>
              </li>
            ))}
          </ul>
        ) : null}
      </div>
      <div className="ci-bar__actions">
        <button
          type="submit"
          className="ci-button ci-button--primary"
          disabled={!canSubmit}
        >
          Capture
        </button>
        <button
          type="button"
          className="ci-button"
          onClick={() => onChange("")}
          disabled={!value}
        >
          Clear
        </button>
      </div>
    </form>
  );
}
