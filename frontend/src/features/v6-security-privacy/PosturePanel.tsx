import { useId } from "react";

import {
  PrivacyMode,
  formatBytes,
  modeDescription,
  modeLabel,
  postureIsHealthy,
  summarizePosture,
  type PrivacyPostureWire,
} from "./types";

export interface PosturePanelProps {
  posture: PrivacyPostureWire | null;
  mode?: PrivacyMode;
  onRefresh?: () => void;
  busy?: boolean;
}

interface StatProps {
  label: string;
  value: string;
  hint?: string;
}

function Stat({ label, value, hint }: StatProps) {
  return (
    <div className="v6sp-stat">
      <dt className="v6sp-stat-label">{label}</dt>
      <dd className="v6sp-stat-value">
        <span className="v6sp-stat-number">{value}</span>
        {hint ? <span className="v6sp-stat-hint">{hint}</span> : null}
      </dd>
    </div>
  );
}

export function PosturePanel({
  posture,
  mode,
  onRefresh,
  busy = false,
}: PosturePanelProps) {
  const headingId = useId();
  const activeMode = moodOf(posture, mode);
  if (posture === null) {
    return (
      <section className="v6sp-panel" aria-labelledby={headingId}>
        <header className="v6sp-panel-header">
          <h2 className="v6sp-panel-title" id={headingId}>
            Security posture
          </h2>
        </header>
        <p className="v6sp-empty" role="status">
          No posture has been loaded yet. Connect the security API to see the
          current mode, sealed records and recovery inventory.
        </p>
      </section>
    );
  }
  const healthy = postureIsHealthy(posture);
  return (
    <section className="v6sp-panel" aria-labelledby={headingId}>
      <header className="v6sp-panel-header">
        <div>
          <h2 className="v6sp-panel-title" id={headingId}>
            Security posture
          </h2>
          <p className="v6sp-panel-subtitle">{summarizePosture(posture)}</p>
        </div>
        <div className="v6sp-panel-actions">
          <span
            className={`v6sp-pill v6sp-pill-${healthy ? "ok" : "warn"}`}
            role="status"
          >
            {healthy ? "Healthy" : "Attention"}
          </span>
          {onRefresh ? (
            <button
              type="button"
              className="v6sp-button v6sp-button-ghost"
              onClick={onRefresh}
              disabled={busy}
              aria-busy={busy}
            >
              {busy ? "Refreshing…" : "Refresh"}
            </button>
          ) : null}
        </div>
      </header>
      <dl className="v6sp-stats">
        <Stat
          label="Privacy mode"
          value={modeLabel(activeMode)}
          hint={modeDescription(activeMode)}
        />
        <Stat
          label="Key slots"
          value={String(posture.slots)}
          hint={`active generation ${posture.active_generation}`}
        />
        <Stat label="Sealed records" value={String(posture.records)} />
        <Stat
          label="Recovery codes"
          value={`${posture.recovery_available}/${posture.recovery_issued}`}
          hint="available / issued"
        />
        <Stat
          label="Audit events"
          value={String(posture.audit_events)}
          hint={
            posture.audit_head
              ? `head ${posture.audit_head.slice(0, 12)}`
              : "empty chain"
          }
        />
        <Stat
          label="Posture checksum"
          value={posture.checksum.slice(0, 12)}
          hint={`${formatBytes(posture.checksum.length)} digest`}
        />
      </dl>
      <div className="v6sp-posture-footer">
        <span className="v6sp-caption">
          Capabilities: {posture.capabilities.join(", ") || "none"}
        </span>
      </div>
    </section>
  );
}

function moodOf(
  posture: PrivacyPostureWire | null,
  mode?: PrivacyMode,
): PrivacyMode {
  if (mode) return mode;
  return posture?.mode ?? PrivacyMode.NORMAL;
}
