/**
 * Portability wizard shell.
 *
 * The component is a thin view over the zustand store: it renders one panel
 * per step, dispatches reducer actions for local transitions, and delegates
 * network work to the provided callbacks. Every control is a native element
 * with a label, the step list uses `aria-current`, and the progress bar is a
 * proper `progressbar` with a live value.
 */

import { useId, useState } from "react";
import { useStore } from "zustand";
import type { StoreApi } from "zustand/vanilla";

import { ConflictPanel } from "./ConflictPanel";
import { DiffTable } from "./DiffTable";
import {
  canAdvance,
  describePlan,
  progressValue,
  stepDescription,
  stepLabel,
} from "./wizard";
import { canApply, planIssues } from "./archive";
import {
  DEFAULT_RESTORE_POLICY,
  DuplicatePolicy,
  MAX_LABEL_LENGTH,
  TransferStatus,
  WIZARD_STEPS,
  WizardStep,
  formatBytes,
  isArchive,
  shortDigest,
  type Archive,
  type ExportOptions,
  type LocalDocument,
  type RestorePlan,
} from "./types";
import type { PortabilityStore } from "./state";

export interface PortabilityWizardProps {
  store: StoreApi<PortabilityStore>;
  localDocuments: readonly LocalDocument[];
  onImport?: (archive: Archive, duplicates: DuplicatePolicy) => void;
  onApply?: (plan: RestorePlan) => void;
  onExport?: (options: ExportOptions) => void;
}

function parseArchiveText(text: string): Archive {
  const decoded: unknown = JSON.parse(text);
  if (!isArchive(decoded)) {
    throw new Error("That JSON is not a RedScribe archive (manifest missing)");
  }
  return decoded;
}

export function PortabilityWizard({
  store,
  localDocuments,
  onImport,
  onApply,
  onExport,
}: PortabilityWizardProps) {
  const state = useStore(store);
  const fieldId = useId();
  const [archiveText, setArchiveText] = useState("");
  const [duplicates, setDuplicates] = useState<DuplicatePolicy>(
    DuplicatePolicy.RENAME,
  );
  const [exportLabel, setExportLabel] = useState("");
  const [exportRedact, setExportRedact] = useState(false);
  const narrative = describePlan(state.plan);
  const progress = progressValue(state);
  const issues = state.plan === null ? [] : planIssues(state.plan);

  const loadArchive = (): Archive | null => {
    try {
      const archive = parseArchiveText(archiveText);
      store
        .getState()
        .dispatch({ type: "archive/loaded", archive, local: localDocuments });
      return archive;
    } catch (error) {
      store.getState().dispatch({
        type: "archive/failed",
        message:
          error instanceof Error ? error.message : "Could not read the archive",
      });
      return null;
    }
  };

  return (
    <section className="v6p-wizard" aria-labelledby={`${fieldId}-title`}>
      <header className="v6p-header">
        <div>
          <h2 id={`${fieldId}-title`} className="v6p-title">
            Vault portability
          </h2>
          <p className="v6p-subtitle">
            Export, import, merge and restore RedScribe vaults with a dry-run
            first.
          </p>
        </div>
        <span className={`v6p-status v6p-status-${state.status}`}>
          {state.status === TransferStatus.ERROR ? "Failed" : state.status}
        </span>
      </header>

      <nav aria-label="Portability steps">
        <ol className="v6p-steps">
          {WIZARD_STEPS.map((step, index) => (
            <li
              key={step}
              className={
                step === state.step ? "v6p-step v6p-step-active" : "v6p-step"
              }
              aria-current={step === state.step ? "step" : undefined}
            >
              <span className="v6p-step-index">{index + 1}</span>
              <span className="v6p-step-label">{stepLabel(step)}</span>
            </li>
          ))}
        </ol>
      </nav>

      <div
        className="v6p-progress"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={progress}
        aria-label="Portability progress"
      >
        <span className="v6p-progress-fill" style={{ width: `${progress}%` }} />
      </div>

      {state.error ? (
        <p className="v6p-alert" role="alert">
          {state.error}
        </p>
      ) : null}

      <div className="v6p-panel">
        <h3 className="v6p-panel-title">{stepLabel(state.step)}</h3>
        <p className="v6p-panel-description">{stepDescription(state.step)}</p>

        {state.step === WizardStep.SELECT ? (
          <div className="v6p-stack">
            <div className="v6p-field">
              <label htmlFor={`${fieldId}-archive`}>Archive JSON</label>
              <textarea
                id={`${fieldId}-archive`}
                className="v6p-textarea"
                value={archiveText}
                spellCheck={false}
                rows={6}
                placeholder='{"format":"redscribe.archive","manifest":{...},"documents":[...]}'
                onChange={(event) => setArchiveText(event.target.value)}
              />
            </div>
            <div className="v6p-field v6p-field-inline">
              <label htmlFor={`${fieldId}-duplicates`}>
                Duplicate handling
              </label>
              <select
                id={`${fieldId}-duplicates`}
                value={duplicates}
                onChange={(event) =>
                  setDuplicates(event.target.value as DuplicatePolicy)
                }
              >
                {Object.values(DuplicatePolicy).map((policy) => (
                  <option key={policy} value={policy}>
                    {policy}
                  </option>
                ))}
              </select>
            </div>
            <div className="v6p-actions">
              <button
                type="button"
                className="v6p-button v6p-button-primary"
                onClick={loadArchive}
                disabled={archiveText.trim().length === 0}
              >
                Preview restore
              </button>
              <button
                type="button"
                className="v6p-button v6p-button-secondary"
                disabled={
                  archiveText.trim().length === 0 || onImport === undefined
                }
                onClick={() => {
                  const archive = loadArchive();
                  if (archive !== null) onImport?.(archive, duplicates);
                }}
              >
                Import archive
              </button>
            </div>
            {onExport ? (
              <fieldset className="v6p-export">
                <legend>Export the working vault</legend>
                <div className="v6p-field">
                  <label htmlFor={`${fieldId}-export-label`}>
                    Archive label
                  </label>
                  <input
                    id={`${fieldId}-export-label`}
                    type="text"
                    maxLength={MAX_LABEL_LENGTH}
                    value={exportLabel}
                    onChange={(event) => setExportLabel(event.target.value)}
                  />
                </div>
                <label className="v6p-checkbox">
                  <input
                    type="checkbox"
                    checked={exportRedact}
                    onChange={(event) => setExportRedact(event.target.checked)}
                  />
                  <span>Redact sensitive fields</span>
                </label>
                <button
                  type="button"
                  className="v6p-button v6p-button-secondary"
                  onClick={() =>
                    onExport({
                      collections: [],
                      redact: exportRedact,
                      redactionKeys: [],
                      replacement: "[REDACTED]",
                      label: exportLabel,
                      sequence: 0,
                    })
                  }
                >
                  Export archive
                </button>
              </fieldset>
            ) : null}
          </div>
        ) : null}

        {state.step === WizardStep.PREVIEW ? (
          <div className="v6p-stack">
            <dl className="v6p-facts">
              <div>
                <dt>Archive</dt>
                <dd>{state.archive?.manifest.label || "untitled"}</dd>
              </div>
              <div>
                <dt>Schema</dt>
                <dd>{state.archive?.manifest.schema ?? "unknown"}</dd>
              </div>
              <div>
                <dt>Checksum</dt>
                <dd>{shortDigest(state.archive?.manifest.checksum ?? "")}</dd>
              </div>
              <div>
                <dt>Size</dt>
                <dd>
                  {formatBytes(
                    state.archive?.manifest.entries.reduce(
                      (sum, entry) => sum + entry.size,
                      0,
                    ) ?? 0,
                  )}
                </dd>
              </div>
            </dl>
            {issues.length > 0 ? (
              <ul className="v6p-issues" aria-label="Archive issues">
                {issues.map((entry, index) => (
                  <li
                    key={`${entry.code}-${index}`}
                    className={`v6p-issue v6p-issue-${entry.code}`}
                  >
                    <strong>{entry.code}</strong> {entry.message}
                    {entry.path ? (
                      <span className="v6p-issue-path"> ({entry.path})</span>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : null}
            {state.plan ? <DiffTable plan={state.plan} /> : null}
          </div>
        ) : null}

        {state.step === WizardStep.RESOLVE ? (
          <div className="v6p-stack">
            <p className={`v6p-narrative v6p-narrative-${narrative.tone}`}>
              <strong>{narrative.headline}</strong> {narrative.detail}
            </p>
            {state.plan ? (
              <ConflictPanel
                plan={state.plan}
                onResolve={(path, strategy, targetPath) =>
                  store.getState().dispatch({
                    type: "plan/resolved",
                    path,
                    strategy,
                    targetPath,
                  })
                }
                onResolveAll={(strategy) =>
                  store
                    .getState()
                    .dispatch({ type: "plan/resolve-all", strategy })
                }
              />
            ) : null}
          </div>
        ) : null}

        {state.step === WizardStep.CONFIRM ? (
          <div className="v6p-stack">
            <p className={`v6p-narrative v6p-narrative-${narrative.tone}`}>
              <strong>{narrative.headline}</strong> {narrative.detail}
            </p>
            {state.plan ? (
              <ul className="v6p-confirm-list">
                {Object.entries(state.plan.counts)
                  .filter(([, count]) => count > 0)
                  .map(([kind, count]) => (
                    <li key={kind}>
                      {count} {kind}
                    </li>
                  ))}
                <li>
                  policy: {state.plan.policy.defaultStrategy}
                  {state.plan.policy.deleteExtra ? " (deletes extras)" : ""}
                </li>
              </ul>
            ) : null}
            <div className="v6p-actions">
              <button
                type="button"
                className="v6p-button v6p-button-primary"
                disabled={
                  state.plan === null ||
                  !canApply(state.plan) ||
                  onApply === undefined ||
                  state.status === TransferStatus.APPLYING
                }
                onClick={() => {
                  if (state.plan !== null) onApply?.(state.plan);
                }}
              >
                Apply restore
              </button>
              <button
                type="button"
                className="v6p-button v6p-button-secondary"
                onClick={() =>
                  state.plan &&
                  !state.plan.ready &&
                  store.getState().dispatch({
                    type: "plan/resolve-all",
                    strategy: DEFAULT_RESTORE_POLICY.defaultStrategy,
                  })
                }
                disabled={state.plan === null || state.plan.ready}
              >
                Resolve remaining with defaults
              </button>
            </div>
          </div>
        ) : null}

        {state.step === WizardStep.DONE ? (
          <div className="v6p-stack">
            <p className="v6p-narrative v6p-narrative-success">
              <strong>Restore complete.</strong> The working vault was updated.
            </p>
            {state.result ? (
              <dl className="v6p-facts">
                <div>
                  <dt>Imported</dt>
                  <dd>{state.result.imported.length}</dd>
                </div>
                <div>
                  <dt>Overwritten</dt>
                  <dd>{state.result.overwritten.length}</dd>
                </div>
                <div>
                  <dt>Renamed</dt>
                  <dd>{Object.keys(state.result.renamed).length}</dd>
                </div>
                <div>
                  <dt>Skipped</dt>
                  <dd>{state.result.skipped.length}</dd>
                </div>
              </dl>
            ) : null}
            <button
              type="button"
              className="v6p-button v6p-button-secondary"
              onClick={() =>
                store.getState().dispatch({ type: "wizard/reset" })
              }
            >
              Start over
            </button>
          </div>
        ) : null}
      </div>

      <footer className="v6p-footer">
        <button
          type="button"
          className="v6p-button v6p-button-ghost"
          onClick={() => store.getState().dispatch({ type: "wizard/back" })}
          disabled={
            state.step === WizardStep.SELECT || state.step === WizardStep.DONE
          }
        >
          Back
        </button>
        <button
          type="button"
          className="v6p-button v6p-button-primary"
          onClick={() => store.getState().dispatch({ type: "wizard/advance" })}
          disabled={!canAdvance(state)}
        >
          Continue
        </button>
      </footer>
    </section>
  );
}
