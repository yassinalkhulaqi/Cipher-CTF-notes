/**
 * Inspector for the selected step: its declarative action, inputs, outputs,
 * dependencies and condition, plus the matching trace entry and any
 * validation issues attached to the step.
 */

import {
  InputSource,
  actionLabel,
  inputLabel,
  statusLabel,
  type StepSpec,
  type StepTrace,
  type ValidationIssue,
} from "./types";
import { formatIssue } from "./types";

export interface StepInspectorProps {
  readonly step: StepSpec | null;
  readonly trace?: StepTrace | null;
  readonly issues?: readonly ValidationIssue[];
  readonly ariaLabel?: string;
}

export function StepInspector({
  step,
  trace = null,
  issues = [],
  ariaLabel = "Step inspector",
}: StepInspectorProps): JSX.Element {
  if (step === null) {
    return (
      <aside
        className="po-inspector po-inspector--empty"
        aria-label={ariaLabel}
      >
        <p className="po-inspector__empty-title">No step selected</p>
        <p className="po-inspector__empty-hint">
          Select a node in the graph to inspect its contract.
        </p>
      </aside>
    );
  }
  const relevant = issues.filter((issue) => issue.path.includes(step.id));
  return (
    <aside className="po-inspector" aria-label={ariaLabel}>
      <header className="po-inspector__header">
        <h3 className="po-inspector__title">{step.title}</h3>
        <p className="po-inspector__id">
          <code>{step.id}</code>
          {trace !== null ? (
            <span className="po-inspector__status" data-status={trace.status}>
              {statusLabel(trace.status)}
            </span>
          ) : null}
        </p>
      </header>
      <dl className="po-inspector__facts">
        <dt>Action</dt>
        <dd>{actionLabel(step.action)}</dd>
        <dt>Dependencies</dt>
        <dd>
          {step.dependsOn.length === 0 ? "none" : step.dependsOn.join(", ")}
        </dd>
        <dt>Outputs</dt>
        <dd>{step.outputs.length === 0 ? "none" : step.outputs.join(", ")}</dd>
        <dt>Condition</dt>
        <dd>{step.when || "always"}</dd>
        <dt>Retry budget</dt>
        <dd>{`${step.failAttempts} simulated failure(s)`}</dd>
      </dl>
      <section className="po-inspector__section" aria-label="Inputs">
        <h4 className="po-inspector__section-title">Inputs</h4>
        {step.inputs.length === 0 ? (
          <p className="po-inspector__none">No inputs.</p>
        ) : (
          <ul className="po-inspector__inputs">
            {step.inputs.map((input) => (
              <li key={input.name} data-source={input.source}>
                <span className="po-inspector__input-name">{input.name}</span>
                <span className="po-inspector__input-detail">
                  {inputLabel(input)}
                  {input.required ? "" : " (optional)"}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
      {step.variables.length > 0 ? (
        <section className="po-inspector__section" aria-label="Step variables">
          <h4 className="po-inspector__section-title">Step variables</h4>
          <ul className="po-inspector__variables">
            {step.variables.map((variable) => (
              <li key={`${variable.name}-${variable.scope}`}>
                <code>{variable.name}</code> = {String(variable.value)} (
                {variable.scope})
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      {trace !== null ? (
        <section className="po-inspector__section" aria-label="Last trace">
          <h4 className="po-inspector__section-title">Last trace</h4>
          <p className="po-inspector__trace">
            {trace.ticks} tick(s), {trace.attempts} attempt(s)
            {trace.message ? ` · ${trace.message}` : ""}
          </p>
          {trace.resolvedInputs.some(
            (input) => input.source === InputSource.OUTPUT,
          ) ? (
            <ul className="po-inspector__resolved">
              {trace.resolvedInputs
                .filter((input) => input.source === InputSource.OUTPUT)
                .map((input) => (
                  <li key={input.name}>
                    <code>{input.name}</code> ← {input.ref} ={" "}
                    {input.value === null ? "null" : String(input.value)}
                  </li>
                ))}
            </ul>
          ) : null}
        </section>
      ) : null}
      {relevant.length > 0 ? (
        <section
          className="po-inspector__section"
          aria-label="Validation issues"
        >
          <h4 className="po-inspector__section-title">Issues</h4>
          <ul className="po-inspector__issues">
            {relevant.map((issue, position) => (
              <li key={`${issue.code}-${position}`}>{formatIssue(issue)}</li>
            ))}
          </ul>
        </section>
      ) : null}
    </aside>
  );
}
