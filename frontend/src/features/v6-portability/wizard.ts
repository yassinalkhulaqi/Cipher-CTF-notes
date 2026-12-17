/**
 * Wizard state machine for the portability flow.
 *
 * Steps run `select -> preview -> resolve -> confirm -> done`. Transitions are
 * pure functions over an immutable state object so they can be tested without
 * React and reused by the zustand store. Progress is measured in resolved
 * conflicts, never in wall-clock time.
 */

import {
  canApply,
  pendingConflicts,
  planConflicts,
  planIssues,
} from "./archive";
import {
  Tone,
  TransferStatus,
  WIZARD_STEPS,
  WizardStep,
  type RestorePlan,
} from "./types";

export interface WizardState {
  readonly step: WizardStep;
  readonly status: TransferStatus;
  readonly plan: RestorePlan | null;
  readonly progress: number;
  readonly error: string;
}

export const INITIAL_WIZARD: WizardState = {
  step: WizardStep.SELECT,
  status: TransferStatus.IDLE,
  plan: null,
  progress: 0,
  error: "",
};

/** Return the zero-based position of a step. */
export function stepIndex(step: WizardStep): number {
  return WIZARD_STEPS.indexOf(step);
}

/** Return the step after the given one (staying at the end). */
export function nextStep(step: WizardStep): WizardStep {
  const index = stepIndex(step);
  return WIZARD_STEPS[Math.min(index + 1, WIZARD_STEPS.length - 1)];
}

/** Return the step before the given one (staying at the start). */
export function previousStep(step: WizardStep): WizardStep {
  const index = stepIndex(step);
  return WIZARD_STEPS[Math.max(index - 1, 0)];
}

/** Return whether the wizard can move forward from a state. */
export function canAdvance(state: WizardState): boolean {
  if (
    state.status === TransferStatus.LOADING ||
    state.status === TransferStatus.APPLYING
  ) {
    return false;
  }
  if (state.step === WizardStep.SELECT) {
    return state.plan !== null || state.status === TransferStatus.READY;
  }
  if (state.step === WizardStep.PREVIEW) {
    return state.plan !== null;
  }
  if (state.step === WizardStep.RESOLVE) {
    return state.plan !== null && canApply(state.plan);
  }
  if (state.step === WizardStep.CONFIRM) {
    return state.status === TransferStatus.DONE;
  }
  return false;
}

/** Return whether the wizard can move backward from a state. */
export function canRetreat(state: WizardState): boolean {
  if (state.step === WizardStep.SELECT || state.step === WizardStep.DONE)
    return false;
  return (
    state.status !== TransferStatus.APPLYING &&
    state.status !== TransferStatus.LOADING
  );
}

/** Advance one step when allowed. */
export function advance(state: WizardState): WizardState {
  if (!canAdvance(state)) return state;
  return { ...state, step: nextStep(state.step), error: "" };
}

/** Retreat one step when allowed. */
export function retreat(state: WizardState): WizardState {
  if (!canRetreat(state)) return state;
  return { ...state, step: previousStep(state.step), error: "" };
}

/** Return the percent of the flow completed at a step. */
export function wizardProgress(step: WizardStep): number {
  const index = stepIndex(step);
  if (index < 0) return 0;
  return Math.round(((index + 1) / WIZARD_STEPS.length) * 100);
}

/** Return the share of conflicts that carry a resolution. */
export function conflictProgress(plan: RestorePlan | null): number {
  if (plan === null) return 0;
  const conflicts = planConflicts(plan);
  if (conflicts.length === 0) return 100;
  const resolved = conflicts.length - pendingConflicts(plan).length;
  return Math.round((resolved / conflicts.length) * 100);
}

/** Return a human label for a transfer status. */
export function statusLabel(status: TransferStatus): string {
  switch (status) {
    case TransferStatus.IDLE:
      return "Waiting";
    case TransferStatus.LOADING:
      return "Reading archive";
    case TransferStatus.READY:
      return "Archive ready";
    case TransferStatus.APPLYING:
      return "Applying plan";
    case TransferStatus.ERROR:
      return "Failed";
    case TransferStatus.DONE:
      return "Complete";
  }
}

/** Pick a tone for a transfer status badge. */
export function statusTone(status: TransferStatus): Tone {
  switch (status) {
    case TransferStatus.IDLE:
      return Tone.NEUTRAL;
    case TransferStatus.LOADING:
    case TransferStatus.APPLYING:
      return Tone.INFO;
    case TransferStatus.READY:
      return Tone.ACCENT;
    case TransferStatus.ERROR:
      return Tone.DANGER;
    case TransferStatus.DONE:
      return Tone.SUCCESS;
  }
}

/** Return a short title for a wizard step. */
export function stepLabel(step: WizardStep): string {
  switch (step) {
    case WizardStep.SELECT:
      return "Select";
    case WizardStep.PREVIEW:
      return "Preview";
    case WizardStep.RESOLVE:
      return "Resolve";
    case WizardStep.CONFIRM:
      return "Confirm";
    case WizardStep.DONE:
      return "Done";
  }
}

/** Return the helper text shown under a step title. */
export function stepDescription(step: WizardStep): string {
  switch (step) {
    case WizardStep.SELECT:
      return "Choose an archive file or paste its canonical JSON.";
    case WizardStep.PREVIEW:
      return "Review the dry-run diff against the working vault.";
    case WizardStep.RESOLVE:
      return "Decide how each conflicting document should be handled.";
    case WizardStep.CONFIRM:
      return "Apply the resolved plan or export it for review.";
    case WizardStep.DONE:
      return "The restore finished; inspect the receipt below.";
  }
}

export interface PlanNarrative {
  tone: Tone;
  headline: string;
  detail: string;
}

/** Summarize a plan for the header of the confirm step. */
export function describePlan(plan: RestorePlan | null): PlanNarrative {
  if (plan === null) {
    return {
      tone: Tone.NEUTRAL,
      headline: "No archive selected",
      detail: "Load an archive to compute a restore plan.",
    };
  }
  const issues = planIssues(plan);
  if (issues.length > 0) {
    return {
      tone: Tone.WARNING,
      headline: `${issues.length} issue${issues.length === 1 ? "" : "s"} to resolve`,
      detail: issues[0].message,
    };
  }
  if (!plan.hasChanges) {
    return {
      tone: Tone.SUCCESS,
      headline: "Vault already matches the archive",
      detail: plan.summary,
    };
  }
  return {
    tone: Tone.ACCENT,
    headline: plan.summary,
    detail: `Plan checksum ${plan.checksum.slice(0, 12)}`,
  };
}

/** Return whether a plan is safe to submit to the backend. */
export function planReadyForApply(
  plan: RestorePlan | null,
): plan is RestorePlan {
  return plan !== null && canApply(plan);
}

/** Return the progress value the progress bar should render. */
export function progressValue(state: WizardState): number {
  if (state.status === TransferStatus.APPLYING)
    return Math.max(state.progress, 0);
  if (state.step === WizardStep.RESOLVE) return conflictProgress(state.plan);
  return wizardProgress(state.step);
}
