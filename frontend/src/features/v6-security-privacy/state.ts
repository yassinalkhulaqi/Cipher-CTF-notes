/**
 * Security & privacy console state.
 *
 * `reduceSecurity` is the single source of truth for transitions and is
 * framework free, so it is tested directly under node:test. The zustand
 * vanilla store wraps it for React subscriptions. Undoable actions (mode
 * changes, scan submissions) are recorded in a bounded history; transient
 * actions such as dialog typing are not.
 */

import { createStore, type StoreApi } from "zustand/vanilla";

import {
  PrivacyCapability,
  PrivacyMode,
  capabilitiesForMode,
  isPrivacyMode,
  summarizePosture,
  type AuditEntryWire,
  type PrivacyPostureWire,
  type RecoveryOutcomeWire,
  type RotationResultWire,
  type ScanFindingWire,
  type ScanResultWire,
  type ValidationIssue,
} from "./types";

export const MAX_HISTORY = 20;

export type StatusTone = "info" | "success" | "warning" | "error";

export interface StatusMessage {
  text: string;
  tone: StatusTone;
  at: number;
}

export interface RotationDialogState {
  open: boolean;
  stage: "closed" | "editing" | "submitting" | "done" | "error";
  oldPassphrase: string;
  newPassphrase: string;
  confirmPassphrase: string;
  error: string;
  result: RotationResultWire | null;
}

export interface RecoveryState {
  codes: string[];
  outcome: RecoveryOutcomeWire | null;
}

export interface SecurityPrivacyCore {
  mode: PrivacyMode;
  capabilities: PrivacyCapability[];
  posture: PrivacyPostureWire | null;
  scan: ScanResultWire | null;
  selectedFinding: number;
  audit: AuditEntryWire[];
  rotation: RotationDialogState;
  recovery: RecoveryState;
  status: StatusMessage;
  issues: ValidationIssue[];
  revision: number;
}

export interface HistoryEntry {
  state: SecurityPrivacyCore;
  label: string;
}

export interface SecurityPrivacyState extends SecurityPrivacyCore {
  past: HistoryEntry[];
  future: HistoryEntry[];
}

export type SecurityPrivacyAction =
  | { type: "mode/set"; mode: PrivacyMode; at?: number }
  | { type: "posture/set"; posture: PrivacyPostureWire }
  | { type: "scan/loading" }
  | { type: "scan/success"; result: ScanResultWire }
  | { type: "scan/clear" }
  | { type: "scan/select"; index: number }
  | { type: "scan/move"; delta: number }
  | { type: "audit/set"; entries: readonly AuditEntryWire[] }
  | { type: "rotation/open" }
  | { type: "rotation/close" }
  | {
      type: "rotation/field";
      field: "oldPassphrase" | "newPassphrase" | "confirmPassphrase";
      value: string;
    }
  | { type: "rotation/submit" }
  | { type: "rotation/success"; result: RotationResultWire }
  | { type: "rotation/error"; message: string }
  | { type: "recovery/issue"; codes: readonly string[] }
  | { type: "recovery/outcome"; outcome: RecoveryOutcomeWire }
  | { type: "recovery/clear" }
  | { type: "issues/set"; issues: readonly ValidationIssue[] }
  | { type: "status/set"; text: string; tone?: StatusTone; at?: number }
  | { type: "history/undo" }
  | { type: "history/redo" }
  | { type: "history/clear" }
  | { type: "state/hydrate"; state: SecurityPrivacyCore };

export function makeRotationDialog(): RotationDialogState {
  return {
    open: false,
    stage: "closed",
    oldPassphrase: "",
    newPassphrase: "",
    confirmPassphrase: "",
    error: "",
    result: null,
  };
}

export function makeStatus(
  text = "Ready",
  tone: StatusTone = "info",
  at = 0,
): StatusMessage {
  return { text, tone, at };
}

export function makeRecoveryState(): RecoveryState {
  return { codes: [], outcome: null };
}

export function makeCore(
  overrides: Partial<SecurityPrivacyCore> = {},
): SecurityPrivacyCore {
  const mode = overrides.mode ?? PrivacyMode.NORMAL;
  return {
    mode,
    capabilities: overrides.capabilities ?? [...capabilitiesForMode(mode)],
    posture: overrides.posture ?? null,
    scan: overrides.scan ?? null,
    selectedFinding: overrides.selectedFinding ?? 0,
    audit: overrides.audit ?? [],
    rotation: overrides.rotation ?? makeRotationDialog(),
    recovery: overrides.recovery ?? makeRecoveryState(),
    status: overrides.status ?? makeStatus(),
    issues: overrides.issues ?? [],
    revision: overrides.revision ?? 0,
  };
}

export function initialSecurityState(): SecurityPrivacyState {
  return { ...makeCore(), past: [], future: [] };
}

export function coreOf(state: SecurityPrivacyState): SecurityPrivacyCore {
  return {
    mode: state.mode,
    capabilities: state.capabilities,
    posture: state.posture,
    scan: state.scan,
    selectedFinding: state.selectedFinding,
    audit: state.audit,
    rotation: state.rotation,
    recovery: state.recovery,
    status: state.status,
    issues: state.issues,
    revision: state.revision,
  };
}

function commit(
  state: SecurityPrivacyState,
  core: SecurityPrivacyCore,
  label: string,
  historical = true,
): SecurityPrivacyState {
  const snapshot: HistoryEntry = { state: coreOf(state), label };
  return {
    ...core,
    revision: state.revision + 1,
    past: historical
      ? [...state.past, snapshot].slice(-MAX_HISTORY)
      : state.past,
    future: historical ? [] : state.future,
  };
}

function clampIndex(index: number, length: number): number {
  if (length === 0) return 0;
  return Math.min(length - 1, Math.max(0, index));
}

export function can(
  state: SecurityPrivacyState,
  capability: PrivacyCapability,
): boolean {
  return state.capabilities.includes(capability);
}

export function findingCount(state: SecurityPrivacyState): number {
  return state.scan?.findings.length ?? 0;
}

export function activeFinding(
  state: SecurityPrivacyState,
): ScanFindingWire | null {
  const findings = state.scan?.findings ?? [];
  return findings[state.selectedFinding] ?? null;
}

export function modeSummary(state: SecurityPrivacyState): string {
  return state.posture
    ? summarizePosture(state.posture)
    : `${state.mode} · ${state.capabilities.length} capabilities`;
}

export function rotationReady(rotation: RotationDialogState): boolean {
  return (
    rotation.oldPassphrase.length > 0 &&
    rotation.newPassphrase.length >= 12 &&
    rotation.newPassphrase === rotation.confirmPassphrase
  );
}

export function rotationIssues(
  rotation: RotationDialogState,
): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  if (rotation.oldPassphrase.length === 0) {
    issues.push({
      code: "missing_field",
      message: "Current passphrase is required",
      path: "oldPassphrase",
    });
  }
  if (rotation.newPassphrase.length < 12) {
    issues.push({
      code: "weak_passphrase",
      message: "New passphrase must contain at least 12 characters",
      path: "newPassphrase",
    });
  }
  if (rotation.confirmPassphrase !== rotation.newPassphrase) {
    issues.push({
      code: "passphrase_mismatch",
      message: "Confirmation does not match the new passphrase",
      path: "confirmPassphrase",
    });
  }
  if (
    rotation.oldPassphrase.length > 0 &&
    rotation.oldPassphrase === rotation.newPassphrase
  ) {
    issues.push({
      code: "passphrase_mismatch",
      message: "New passphrase must differ from the current one",
      path: "newPassphrase",
    });
  }
  return issues;
}

export function reduceSecurity(
  state: SecurityPrivacyState,
  action: SecurityPrivacyAction,
): SecurityPrivacyState {
  switch (action.type) {
    case "mode/set": {
      if (!isPrivacyMode(action.mode) || action.mode === state.mode)
        return state;
      const capabilities = [...capabilitiesForMode(action.mode)];
      return commit(
        state,
        {
          ...coreOf(state),
          mode: action.mode,
          capabilities,
          status: makeStatus(
            `Privacy mode: ${action.mode}`,
            action.mode === PrivacyMode.LOCKED ? "warning" : "info",
            action.at ?? 0,
          ),
        },
        `mode:${action.mode}`,
      );
    }
    case "posture/set": {
      const mode = isPrivacyMode(action.posture.mode)
        ? action.posture.mode
        : state.mode;
      return commit(
        state,
        {
          ...coreOf(state),
          mode,
          capabilities: [...capabilitiesForMode(mode)],
          posture: action.posture,
        },
        "posture",
        false,
      );
    }
    case "scan/loading": {
      return commit(
        state,
        { ...coreOf(state), status: makeStatus("Scanning…", "info") },
        "scan:loading",
        false,
      );
    }
    case "scan/success": {
      return commit(
        state,
        {
          ...coreOf(state),
          scan: action.result,
          selectedFinding: 0,
          status: makeStatus(
            `Scan finished: ${action.result.summary.total} finding(s)`,
            action.result.summary.total > 0 ? "warning" : "success",
          ),
        },
        "scan:success",
      );
    }
    case "scan/clear": {
      return commit(
        state,
        { ...coreOf(state), scan: null, selectedFinding: 0 },
        "scan:clear",
        false,
      );
    }
    case "scan/select": {
      const length = findingCount(state);
      const index = clampIndex(action.index, length);
      if (index === state.selectedFinding) return state;
      return commit(
        state,
        { ...coreOf(state), selectedFinding: index },
        "scan:select",
        false,
      );
    }
    case "scan/move": {
      if (action.delta === 0) return state;
      return reduceSecurity(state, {
        type: "scan/select",
        index: state.selectedFinding + action.delta,
      });
    }
    case "audit/set": {
      return commit(
        state,
        { ...coreOf(state), audit: [...action.entries] },
        "audit",
        false,
      );
    }
    case "rotation/open": {
      return commit(
        state,
        {
          ...coreOf(state),
          rotation: { ...makeRotationDialog(), open: true, stage: "editing" },
        },
        "rotation:open",
        false,
      );
    }
    case "rotation/close": {
      if (!state.rotation.open) return state;
      return commit(
        state,
        { ...coreOf(state), rotation: makeRotationDialog() },
        "rotation:close",
        false,
      );
    }
    case "rotation/field": {
      return {
        ...state,
        rotation: { ...state.rotation, [action.field]: action.value },
        revision: state.revision + 1,
      };
    }
    case "rotation/submit": {
      const issues = rotationIssues(state.rotation);
      if (issues.length > 0) {
        return {
          ...state,
          issues,
          rotation: {
            ...state.rotation,
            stage: "error",
            error: issues[0].message,
          },
          revision: state.revision + 1,
        };
      }
      return {
        ...state,
        issues: [],
        rotation: { ...state.rotation, stage: "submitting", error: "" },
        revision: state.revision + 1,
      };
    }
    case "rotation/success": {
      return commit(
        state,
        {
          ...coreOf(state),
          rotation: {
            ...state.rotation,
            stage: "done",
            error: "",
            result: action.result,
            oldPassphrase: "",
            newPassphrase: "",
            confirmPassphrase: "",
          },
          status: makeStatus(
            `Rotated key to generation ${action.result.generation}`,
            "success",
          ),
        },
        "rotation:success",
      );
    }
    case "rotation/error": {
      return commit(
        state,
        {
          ...coreOf(state),
          rotation: {
            ...state.rotation,
            stage: "error",
            error: action.message,
          },
          status: makeStatus(action.message, "error"),
        },
        "rotation:error",
        false,
      );
    }
    case "recovery/issue": {
      return commit(
        state,
        {
          ...coreOf(state),
          recovery: { codes: [...action.codes], outcome: null },
          status: makeStatus(
            `Issued ${action.codes.length} recovery code(s)`,
            "warning",
          ),
        },
        "recovery:issue",
      );
    }
    case "recovery/outcome": {
      return commit(
        state,
        {
          ...coreOf(state),
          recovery: { codes: state.recovery.codes, outcome: action.outcome },
          status: makeStatus(
            action.outcome.message,
            action.outcome.status === "consumed" ? "success" : "warning",
          ),
        },
        "recovery:outcome",
        false,
      );
    }
    case "recovery/clear": {
      return commit(
        state,
        { ...coreOf(state), recovery: makeRecoveryState() },
        "recovery:clear",
        false,
      );
    }
    case "issues/set": {
      return commit(
        state,
        { ...coreOf(state), issues: [...action.issues] },
        "issues",
        false,
      );
    }
    case "status/set": {
      return commit(
        state,
        {
          ...coreOf(state),
          status: makeStatus(
            action.text,
            action.tone ?? "info",
            action.at ?? 0,
          ),
        },
        "status",
        false,
      );
    }
    case "history/undo": {
      if (state.past.length === 0) return state;
      const entry = state.past[state.past.length - 1];
      const current: HistoryEntry = {
        state: coreOf(state),
        label: entry.label,
      };
      return {
        ...entry.state,
        revision: state.revision + 1,
        past: state.past.slice(0, -1),
        future: [current, ...state.future].slice(0, MAX_HISTORY),
      };
    }
    case "history/redo": {
      if (state.future.length === 0) return state;
      const entry = state.future[0];
      const current: HistoryEntry = {
        state: coreOf(state),
        label: entry.label,
      };
      return {
        ...entry.state,
        revision: state.revision + 1,
        past: [...state.past, current].slice(-MAX_HISTORY),
        future: state.future.slice(1),
      };
    }
    case "history/clear": {
      return state.past.length === 0 && state.future.length === 0
        ? state
        : { ...state, past: [], future: [] };
    }
    case "state/hydrate": {
      return {
        ...action.state,
        past: [],
        future: [],
        revision: action.state.revision,
      };
    }
    default:
      return state;
  }
}

export interface SecurityPrivacyStore {
  store: StoreApi<SecurityPrivacyState>;
  dispatch: (action: SecurityPrivacyAction) => void;
  getState: () => SecurityPrivacyState;
}

export function createSecurityStore(): SecurityPrivacyStore {
  const store = createStore<SecurityPrivacyState>(() => initialSecurityState());
  return {
    store,
    dispatch: (action) =>
      store.setState((state) => reduceSecurity(state, action)),
    getState: () => store.getState(),
  };
}

export function replayActions(
  state: SecurityPrivacyState,
  actions: readonly SecurityPrivacyAction[],
): SecurityPrivacyState {
  return actions.reduce(reduceSecurity, state);
}

export function actionLabel(action: SecurityPrivacyAction): string {
  switch (action.type) {
    case "mode/set":
      return `Set mode ${action.mode}`;
    case "scan/success":
      return `Scan ${action.result.summary.total} findings`;
    case "rotation/success":
      return `Rotate to generation ${action.result.generation}`;
    case "recovery/issue":
      return `Issue ${action.codes.length} recovery codes`;
    case "status/set":
      return action.text;
    default:
      return action.type;
  }
}

export function historyDepth(state: SecurityPrivacyState): number {
  return state.past.length;
}

export function futureDepth(state: SecurityPrivacyState): number {
  return state.future.length;
}

export function lastHistoryLabel(state: SecurityPrivacyState): string | null {
  return state.past.length === 0
    ? null
    : state.past[state.past.length - 1].label;
}
