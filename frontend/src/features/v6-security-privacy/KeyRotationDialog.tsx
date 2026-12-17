import {
  useEffect,
  useId,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";

import {
  formatIssue,
  passphraseScore,
  validatePassphrasePolicy,
  type RotationResultWire,
  type ValidationIssue,
} from "./types";

export type RotationStage = "editing" | "submitting" | "done" | "error";

export interface KeyRotationDialogProps {
  open: boolean;
  stage?: RotationStage;
  error?: string;
  result?: RotationResultWire | null;
  onSubmit: (oldPassphrase: string, newPassphrase: string) => void;
  onClose: () => void;
}

export function KeyRotationDialog({
  open,
  stage = "editing",
  error = "",
  result = null,
  onSubmit,
  onClose,
}: KeyRotationDialogProps) {
  const titleId = useId();
  const descriptionId = useId();
  const firstField = useRef<HTMLInputElement | null>(null);
  const [oldPassphrase, setOldPassphrase] = useState("");
  const [newPassphrase, setNewPassphrase] = useState("");
  const [confirmPassphrase, setConfirmPassphrase] = useState("");
  const [touched, setTouched] = useState(false);

  useEffect(() => {
    if (open) {
      firstField.current?.focus();
    }
  }, [open]);

  if (!open) return null;

  const issues: ValidationIssue[] = [
    ...validatePassphrasePolicy(newPassphrase),
    ...(confirmPassphrase !== newPassphrase
      ? [
          {
            code: "passphrase_mismatch",
            message: "Confirmation does not match the new passphrase",
            path: "confirmPassphrase",
          },
        ]
      : []),
    ...(oldPassphrase.length > 0 && oldPassphrase === newPassphrase
      ? [
          {
            code: "passphrase_mismatch",
            message: "New passphrase must differ from the current one",
            path: "newPassphrase",
          },
        ]
      : []),
  ];
  const busy = stage === "submitting";
  const score = passphraseScore(newPassphrase);

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setTouched(true);
    if (issues.length > 0 || busy) return;
    onSubmit(oldPassphrase, newPassphrase);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Escape" && !busy) {
      event.preventDefault();
      onClose();
    }
  };

  return (
    <div
      className="v6sp-dialog-backdrop"
      onKeyDown={onKeyDown}
      role="presentation"
    >
      <div
        className="v6sp-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={descriptionId}
      >
        <header className="v6sp-dialog-header">
          <h2 className="v6sp-dialog-title" id={titleId}>
            Rotate wrapping key
          </h2>
          <button
            type="button"
            className="v6sp-button v6sp-button-ghost"
            onClick={onClose}
            disabled={busy}
            aria-label="Close rotation dialog"
          >
            Close
          </button>
        </header>
        <p className="v6sp-dialog-description" id={descriptionId}>
          Re-wraps the data key under a new passphrase. Sealed payloads are not
          touched; only the wrapping envelope changes.
        </p>
        {result ? (
          <div className="v6sp-dialog-result" role="status">
            <p>
              Rotated to generation {result.generation} ({result.new_slot}).
            </p>
            <p className="v6sp-caption">
              {result.rewrapped_keys} key re-wrapped ·{" "}
              {result.records_untouched} record(s) untouched
            </p>
          </div>
        ) : (
          <form className="v6sp-form" onSubmit={submit} noValidate>
            <label className="v6sp-field">
              <span className="v6sp-field-label">Current passphrase</span>
              <input
                ref={firstField}
                className="v6sp-input"
                type="password"
                autoComplete="current-password"
                value={oldPassphrase}
                onChange={(event) => setOldPassphrase(event.target.value)}
                disabled={busy}
                required
              />
            </label>
            <label className="v6sp-field">
              <span className="v6sp-field-label">New passphrase</span>
              <input
                className="v6sp-input"
                type="password"
                autoComplete="new-password"
                value={newPassphrase}
                onChange={(event) => setNewPassphrase(event.target.value)}
                disabled={busy}
                aria-describedby={`${titleId}-strength`}
                required
              />
              <span className="v6sp-strength" id={`${titleId}-strength`}>
                <span
                  className="v6sp-strength-meter"
                  role="meter"
                  aria-valuemin={0}
                  aria-valuemax={4}
                  aria-valuenow={score}
                  aria-label="Passphrase score"
                >
                  {[0, 1, 2, 3].map((step) => (
                    <span
                      key={step}
                      className={`v6sp-strength-step${step < score ? " is-on" : ""}`}
                    />
                  ))}
                </span>
                <span className="v6sp-caption">score {score}/4</span>
              </span>
            </label>
            <label className="v6sp-field">
              <span className="v6sp-field-label">Confirm new passphrase</span>
              <input
                className="v6sp-input"
                type="password"
                autoComplete="new-password"
                value={confirmPassphrase}
                onChange={(event) => setConfirmPassphrase(event.target.value)}
                disabled={busy}
                required
              />
            </label>
            {touched && issues.length > 0 ? (
              <ul className="v6sp-issues" role="alert">
                {issues.map((issue) => (
                  <li key={`${issue.path}-${issue.code}`}>
                    {formatIssue(issue)}
                  </li>
                ))}
              </ul>
            ) : null}
            {error ? (
              <p className="v6sp-error" role="alert">
                {error}
              </p>
            ) : null}
            <div className="v6sp-dialog-actions">
              <button
                type="button"
                className="v6sp-button v6sp-button-ghost"
                onClick={onClose}
                disabled={busy}
              >
                Cancel
              </button>
              <button
                type="submit"
                className="v6sp-button v6sp-button-primary"
                disabled={busy}
                aria-busy={busy}
              >
                {busy ? "Rotating…" : "Rotate key"}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
