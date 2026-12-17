/**
 * The triage state machine, mirroring the Python transition table.
 *
 * The table is the single source of truth for the UI: keyboard shortcuts,
 * button disabling and outcome messages all derive from it.
 */

import {
  MAX_REASON_LENGTH,
  TriageAction,
  TriageState,
  isTerminalState,
  type TriageOutcome,
  type TransitionRule,
} from "./types";

export const CODE_APPLIED = "applied";
export const CODE_INVALID_TRANSITION = "invalid_transition";
export const CODE_TERMINAL_STATE = "terminal_state";
export const CODE_REASON_REQUIRED = "reason_required";
export const CODE_REASON_TOO_LONG = "reason_too_long";

export const TRANSITIONS: readonly TransitionRule[] = [
  {
    state: TriageState.NEW,
    action: TriageAction.ACCEPT,
    target: TriageState.ACCEPTED,
    reasonRequired: false,
  },
  {
    state: TriageState.NEW,
    action: TriageAction.REJECT,
    target: TriageState.REJECTED,
    reasonRequired: true,
  },
  {
    state: TriageState.NEW,
    action: TriageAction.SNOOZE,
    target: TriageState.SNOOZED,
    reasonRequired: false,
  },
  {
    state: TriageState.ACCEPTED,
    action: TriageAction.CONVERT,
    target: TriageState.CONVERTED,
    reasonRequired: false,
  },
  {
    state: TriageState.ACCEPTED,
    action: TriageAction.REJECT,
    target: TriageState.REJECTED,
    reasonRequired: true,
  },
  {
    state: TriageState.ACCEPTED,
    action: TriageAction.SNOOZE,
    target: TriageState.SNOOZED,
    reasonRequired: false,
  },
  {
    state: TriageState.SNOOZED,
    action: TriageAction.WAKE,
    target: TriageState.NEW,
    reasonRequired: false,
  },
  {
    state: TriageState.SNOOZED,
    action: TriageAction.ACCEPT,
    target: TriageState.ACCEPTED,
    reasonRequired: false,
  },
  {
    state: TriageState.SNOOZED,
    action: TriageAction.REJECT,
    target: TriageState.REJECTED,
    reasonRequired: true,
  },
  {
    state: TriageState.REJECTED,
    action: TriageAction.REOPEN,
    target: TriageState.NEW,
    reasonRequired: false,
  },
];

export interface ResolveOptions {
  readonly reason?: string;
  readonly itemId?: string;
}

export function findTransition(
  state: TriageState,
  action: TriageAction,
): TransitionRule | null {
  return (
    TRANSITIONS.find(
      (rule) => rule.state === state && rule.action === action,
    ) ?? null
  );
}

export function isAllowed(state: TriageState, action: TriageAction): boolean {
  return findTransition(state, action) !== null;
}

export function targetState(
  state: TriageState,
  action: TriageAction,
): TriageState | null {
  return findTransition(state, action)?.target ?? null;
}

export function allowedActions(state: TriageState): TriageAction[] {
  return TRANSITIONS.filter((rule) => rule.state === state).map(
    (rule) => rule.action,
  );
}

export function reachableStates(state: TriageState): TriageState[] {
  return TRANSITIONS.filter((rule) => rule.state === state).map(
    (rule) => rule.target,
  );
}

export function terminalStates(): TriageState[] {
  const outgoing = new Set(TRANSITIONS.map((rule) => rule.state));
  return Object.values(TriageState).filter((state) => !outgoing.has(state));
}

export function resolveTransition(
  state: TriageState,
  action: TriageAction,
  options: ResolveOptions = {},
): TriageOutcome {
  const reason = (options.reason ?? "").trim();
  const itemId = options.itemId ?? "";
  const base = {
    itemId,
    action,
    fromState: state,
    toState: state,
    reason,
    draft: null,
    audit: null,
  };
  if (reason.length > MAX_REASON_LENGTH) {
    return {
      ...base,
      ok: false,
      code: CODE_REASON_TOO_LONG,
      message: `Reason exceeds ${MAX_REASON_LENGTH} characters`,
    };
  }
  if (isTerminalState(state)) {
    return {
      ...base,
      ok: false,
      code: CODE_TERMINAL_STATE,
      message: `Item is in terminal state: ${state}`,
    };
  }
  const rule = findTransition(state, action);
  if (!rule) {
    return {
      ...base,
      ok: false,
      code: CODE_INVALID_TRANSITION,
      message: `Cannot ${action} an item in state ${state}`,
    };
  }
  if (rule.reasonRequired && !reason) {
    return {
      ...base,
      ok: false,
      code: CODE_REASON_REQUIRED,
      message: `${action} requires a reason`,
    };
  }
  return {
    ...base,
    ok: true,
    code: CODE_APPLIED,
    message: `${action} applied`,
    toState: rule.target,
  };
}

export function describeTransitions(): Array<Record<string, unknown>> {
  return TRANSITIONS.map((rule) => ({ ...rule }));
}
