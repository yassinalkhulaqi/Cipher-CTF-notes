import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";

import {
  AdapterCapability,
  ConsentDecision,
  capabilityRank,
  sortCapabilities,
} from "./types";

export interface ConsentDialogProps {
  open: boolean;
  adapterId: string;
  adapterName: string;
  capabilities: readonly AdapterCapability[];
  granted?: readonly AdapterCapability[];
  onDecision: (
    decision: ConsentDecision,
    capabilities: AdapterCapability[],
  ) => void;
  onClose: () => void;
}

const CAPABILITY_COPY: Record<AdapterCapability, string> = {
  read: "Read notebook data you hand to this adapter.",
  write: "Write results back into the notebook.",
  export: "Export notes and documents outside the vault.",
  import: "Import external data into notes.",
};

export function ConsentDialog({
  open,
  adapterId,
  adapterName,
  capabilities,
  granted = [],
  onDecision,
  onClose,
}: ConsentDialogProps) {
  const titleId = useId();
  const descriptionId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const initial = sortCapabilities(
    capabilities.filter((entry) => !granted.includes(entry)),
  );
  const [selected, setSelected] = useState<AdapterCapability[]>(
    initial.length > 0 ? initial : [...capabilities],
  );

  useEffect(() => {
    if (!open) return;
    const next = capabilities.filter((entry) => !granted.includes(entry));
    setSelected(
      next.length > 0 ? sortCapabilities(next) : sortCapabilities(capabilities),
    );
    dialogRef.current?.focus();
  }, [open, adapterId]);

  if (!open) return null;

  const toggle = (capability: AdapterCapability) => {
    setSelected((current) =>
      current.includes(capability)
        ? current.filter((entry) => entry !== capability)
        : sortCapabilities([...current, capability]),
    );
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Escape") {
      event.stopPropagation();
      onClose();
    }
  };

  return (
    <div className="v6i-dialog-backdrop" onMouseDown={onClose}>
      <div
        ref={dialogRef}
        className="v6i-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={descriptionId}
        tabIndex={-1}
        onMouseDown={(event) => event.stopPropagation()}
        onKeyDown={handleKeyDown}
      >
        <header className="v6i-dialog__header">
          <h3 id={titleId} className="v6i-dialog__title">
            Grant capabilities to {adapterName}
          </h3>
          <p id={descriptionId} className="v6i-dialog__description">
            {adapterId} will only receive the capabilities you select. Every
            decision is written to the local audit log and can be revoked later.
          </p>
        </header>
        <fieldset className="v6i-dialog__capabilities">
          <legend className="v6i-dialog__legend">Requested capabilities</legend>
          {sortCapabilities([...capabilities]).map((capability) => {
            const alreadyGranted = granted.includes(capability);
            const checked = selected.includes(capability);
            return (
              <label key={capability} className="v6i-dialog__option">
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => toggle(capability)}
                  aria-describedby={`${titleId}-${capability}`}
                />
                <span className="v6i-dialog__option-text">
                  <span className="v6i-dialog__option-name">
                    {capability}
                    {alreadyGranted ? " (granted)" : ""}
                  </span>
                  <span
                    id={`${titleId}-${capability}`}
                    className="v6i-dialog__option-copy"
                  >
                    {CAPABILITY_COPY[capability]}
                  </span>
                </span>
                <span
                  className={`v6i-chip v6i-chip--${capability}`}
                  aria-hidden="true"
                >
                  rank {capabilityRank(capability)}
                </span>
              </label>
            );
          })}
        </fieldset>
        <footer className="v6i-dialog__actions">
          <button
            type="button"
            className="v6i-button v6i-button--ghost"
            onClick={() => onDecision(ConsentDecision.DENIED, [])}
          >
            Deny all
          </button>
          <button
            type="button"
            className="v6i-button v6i-button--primary"
            disabled={selected.length === 0}
            onClick={() => onDecision(ConsentDecision.GRANTED, selected)}
          >
            Grant selected ({selected.length})
          </button>
          <button
            type="button"
            className="v6i-button v6i-button--ghost"
            onClick={onClose}
          >
            Cancel
          </button>
        </footer>
      </div>
    </div>
  );
}
