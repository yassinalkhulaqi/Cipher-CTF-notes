import { useId, useRef, type KeyboardEvent } from "react";

import {
  PRIVACY_MODES,
  PrivacyMode,
  capabilitiesForMode,
  modeDescription,
  modeLabel,
} from "./types";

export interface PrivacyModeSwitcherProps {
  mode: PrivacyMode;
  onChange: (mode: PrivacyMode) => void;
  disabled?: boolean;
  /** Modes that require an unlock proof before they can be left. */
  locked?: boolean;
}

export function PrivacyModeSwitcher({
  mode,
  onChange,
  disabled = false,
  locked = mode === PrivacyMode.LOCKED,
}: PrivacyModeSwitcherProps) {
  const groupId = useId();
  const refs = useRef<Array<HTMLButtonElement | null>>([]);

  const focusAt = (index: number) => {
    const bounded = (index + PRIVACY_MODES.length) % PRIVACY_MODES.length;
    refs.current[bounded]?.focus();
  };

  const onKeyDown = (
    event: KeyboardEvent<HTMLButtonElement>,
    index: number,
  ) => {
    if (event.key === "ArrowRight" || event.key === "ArrowDown") {
      event.preventDefault();
      focusAt(index + 1);
    } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      event.preventDefault();
      focusAt(index - 1);
    } else if (event.key === "Home") {
      event.preventDefault();
      focusAt(0);
    } else if (event.key === "End") {
      event.preventDefault();
      focusAt(PRIVACY_MODES.length - 1);
    }
  };

  return (
    <section className="v6sp-panel" aria-labelledby={`${groupId}-title`}>
      <header className="v6sp-panel-header">
        <div>
          <h2 className="v6sp-panel-title" id={`${groupId}-title`}>
            Privacy mode
          </h2>
          <p className="v6sp-panel-subtitle">
            Mode changes are audited; leaving a locked mode requires a
            passphrase or an unused recovery code.
          </p>
        </div>
      </header>
      <div
        className="v6sp-mode-group"
        role="radiogroup"
        aria-labelledby={`${groupId}-title`}
        aria-disabled={disabled}
      >
        {PRIVACY_MODES.map((candidate, index) => {
          const selected = candidate === mode;
          const requiresProof = locked && candidate !== PrivacyMode.LOCKED;
          return (
            <button
              key={candidate}
              ref={(element) => {
                refs.current[index] = element;
              }}
              type="button"
              role="radio"
              aria-checked={selected}
              aria-describedby={`${groupId}-${candidate}-description`}
              className={`v6sp-mode-option${selected ? " is-selected" : ""}`}
              tabIndex={selected ? 0 : -1}
              disabled={disabled}
              onClick={() => onChange(candidate)}
              onKeyDown={(event) => onKeyDown(event, index)}
            >
              <span className="v6sp-mode-head">
                <span className="v6sp-mode-name">{modeLabel(candidate)}</span>
                {requiresProof ? (
                  <span className="v6sp-badge v6sp-badge-warn">proof</span>
                ) : null}
              </span>
              <span
                className="v6sp-mode-description"
                id={`${groupId}-${candidate}-description`}
              >
                {modeDescription(candidate)}
              </span>
              <span className="v6sp-mode-caps">
                {capabilitiesForMode(candidate).length} capabilities
              </span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
