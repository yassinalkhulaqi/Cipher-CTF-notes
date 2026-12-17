/**
 * Trace viewer: the ordered record of a dry run with per-step status badges,
 * resolved inputs and simulated outputs. Filtering is announced through
 * aria-pressed buttons and the progress bar exposes a numeric value.
 */

import {
  STEP_STATUSES,
  StepStatus,
  statusGlyph,
  statusLabel,
  statusTone,
  type ExecutionTrace,
  type StepTrace,
} from "./types";
import { filterSteps, traceCounts, traceProgress } from "./trace";

export interface TraceViewerProps {
  readonly trace: ExecutionTrace | null;
  readonly filter?: StepStatus | "all";
  readonly onFilter?: (status: StepStatus | "all") => void;
  readonly onSelectStep?: (stepId: string) => void;
  readonly selectedStepId?: string | null;
  readonly ariaLabel?: string;
}

function percent(value: number): number {
  return Math.round(value * 100);
}

function StepRow({
  step,
  selected,
  onSelect,
}: {
  readonly step: StepTrace;
  readonly selected: boolean;
  readonly onSelect?: (stepId: string) => void;
}): JSX.Element {
  const tone = statusTone(step.status);
  const heading = `${statusGlyph(step.status)} ${step.stepId}`;
  return (
    <li className="po-trace__item" data-status={step.status} data-tone={tone}>
      <div className="po-trace__row">
        <button
          type="button"
          className="po-trace__select"
          aria-pressed={selected}
          onClick={() => onSelect?.(step.stepId)}
          disabled={onSelect === undefined}
        >
          <span className="po-trace__glyph" aria-hidden="true">
            {statusGlyph(step.status)}
          </span>
          <span className="po-trace__id">{step.stepId}</span>
          <span className={`po-badge po-badge--${tone}`}>
            {statusLabel(step.status)}
          </span>
        </button>
        <span className="po-trace__meta">
          {step.ticks} tick(s)
          {step.attempts > 1 ? ` · ${step.attempts} attempts` : ""}
        </span>
      </div>
      {step.message ? (
        <p className="po-trace__message" role="note">
          {step.message}
        </p>
      ) : null}
      {step.resolvedInputs.length > 0 ||
      Object.keys(step.outputs).length > 0 ? (
        <details className="po-trace__details">
          <summary>{`Details for ${heading}`}</summary>
          {step.resolvedInputs.length > 0 ? (
            <ul className="po-trace__inputs">
              {step.resolvedInputs.map((input) => (
                <li key={input.name} data-resolved={input.resolved}>
                  <code>{input.name}</code> ← {input.source}
                  {input.ref ? `:${input.ref}` : ""} ={" "}
                  <span className="po-trace__value">
                    {input.value === null ? "null" : String(input.value)}
                  </span>
                  {input.note ? <em> ({input.note})</em> : null}
                </li>
              ))}
            </ul>
          ) : null}
          {Object.keys(step.outputs).length > 0 ? (
            <ul className="po-trace__outputs">
              {Object.entries(step.outputs).map(([name, value]) => (
                <li key={name}>
                  <code>{name}</code> ={" "}
                  <span className="po-trace__value">{String(value)}</span>
                </li>
              ))}
            </ul>
          ) : null}
        </details>
      ) : null}
    </li>
  );
}

export function TraceViewer({
  trace,
  filter = "all",
  onFilter,
  onSelectStep,
  selectedStepId = null,
  ariaLabel = "Run trace",
}: TraceViewerProps): JSX.Element {
  if (trace === null) {
    return (
      <div className="po-trace po-trace--empty" role="status">
        <p className="po-trace__empty-title">No trace yet</p>
        <p className="po-trace__empty-hint">
          Preview or execute a dry run to inspect its step trace.
        </p>
      </div>
    );
  }
  const counts = traceCounts(trace);
  const progress = percent(traceProgress(trace));
  const visible = filterSteps(trace, filter);
  return (
    <section className="po-trace" aria-label={ariaLabel}>
      <header className="po-trace__header">
        <div>
          <h3 className="po-trace__title">{trace.runId}</h3>
          <p className="po-trace__subtitle">
            {trace.playbookId} · {trace.status} · {trace.ticks} tick(s)
          </p>
        </div>
        <div
          className="po-progress"
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={progress}
          aria-label="Steps resolved"
        >
          <div className="po-progress__bar" style={{ width: `${progress}%` }} />
          <span className="po-progress__label">{progress}%</span>
        </div>
      </header>
      <div
        className="po-trace__filters"
        role="group"
        aria-label="Filter steps by status"
      >
        <button
          type="button"
          className="po-chip"
          aria-pressed={filter === "all"}
          onClick={() => onFilter?.("all")}
          disabled={onFilter === undefined}
        >
          All ({trace.steps.length})
        </button>
        {STEP_STATUSES.map((status) => (
          <button
            key={status}
            type="button"
            className="po-chip"
            data-status={status}
            aria-pressed={filter === status}
            onClick={() => onFilter?.(status)}
            disabled={onFilter === undefined}
          >
            {statusLabel(status)} ({counts[status]})
          </button>
        ))}
      </div>
      {visible.length === 0 ? (
        <p className="po-trace__no-match" role="status">
          No steps match this filter.
        </p>
      ) : (
        <ol className="po-trace__list">
          {visible.map((step) => (
            <StepRow
              key={step.stepId}
              step={step}
              selected={step.stepId === selectedStepId}
              onSelect={onSelectStep}
            />
          ))}
        </ol>
      )}
    </section>
  );
}
