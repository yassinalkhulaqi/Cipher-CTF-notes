/**
 * Inbox state: a pure reducer plus a zustand store.
 *
 * The reducer owns the deterministic pipeline used by the UI: classify a
 * capture, fingerprint every candidate, skip duplicates by digest, allocate
 * monotonic item sequences and append audit entries. It is exported separately
 * from the hook so node:test can exercise it without rendering React.
 */

import { create } from "zustand";

import { fingerprintText } from "./fingerprint";
import { classifyCapture } from "./parse";
import { clampIndex, filterItems, shortcutAction } from "./selectors";
import { defaultTemplateFor, expandTemplate, templateFor } from "./templates";
import { resolveTransition } from "./triage";
import {
  ACTION_LABELS,
  AuditAction,
  CaptureKind,
  TriageAction,
  TriageState,
  type AuditEntry,
  type Candidate,
  type CaptureItem,
  type DuplicateRecord,
  type InboxFilters,
  type NoteDraft,
  type SortOrder,
  type TriageOutcome,
} from "./types";

export interface InboxState {
  readonly items: readonly CaptureItem[];
  readonly duplicates: readonly DuplicateRecord[];
  readonly audit: readonly AuditEntry[];
  readonly sequence: number;
  readonly draft: string;
  readonly filterKind: CaptureKind | "all";
  readonly filterState: TriageState | "all";
  readonly sort: SortOrder;
  readonly query: string;
  readonly selectedIndex: number;
  readonly status: string;
  readonly lastOutcome: TriageOutcome | null;
}

export type InboxAction =
  | { readonly type: "draft"; readonly text: string }
  | { readonly type: "capture"; readonly source?: string }
  | { readonly type: "filter/kind"; readonly kind: CaptureKind | "all" }
  | { readonly type: "filter/state"; readonly state: TriageState | "all" }
  | { readonly type: "filter/sort"; readonly sort: SortOrder }
  | { readonly type: "filter/query"; readonly query: string }
  | { readonly type: "select"; readonly index: number }
  | { readonly type: "move"; readonly delta: number }
  | {
      readonly type: "triage";
      readonly action: TriageAction;
      readonly reason?: string;
    }
  | { readonly type: "convert"; readonly templateId?: string }
  | {
      readonly type: "batch";
      readonly action: TriageAction;
      readonly reason?: string;
    }
  | { readonly type: "reset" };

export const initialInboxState: InboxState = {
  items: [],
  duplicates: [],
  audit: [],
  sequence: 0,
  draft: "",
  filterKind: "all",
  filterState: "all",
  sort: "recent",
  query: "",
  selectedIndex: 0,
  status: "Inbox ready",
  lastOutcome: null,
};

export function filtersOf(state: InboxState): InboxFilters {
  return {
    kind: state.filterKind,
    state: state.filterState,
    sort: state.sort,
    query: state.query,
  };
}

export function visibleOf(state: InboxState): CaptureItem[] {
  return filterItems(state.items, filtersOf(state));
}

function nextAuditSequence(audit: readonly AuditEntry[]): number {
  return audit.length ? audit[audit.length - 1].sequence + 1 : 1;
}

function makeItem(
  candidate: Candidate,
  sequence: number,
  source: string,
): CaptureItem {
  const fingerprint = fingerprintText(
    candidate.classification.kind,
    candidate.text,
  );
  return {
    id: `cap-${String(sequence).padStart(6, "0")}`,
    kind: candidate.classification.kind,
    text: candidate.text,
    sequence,
    score: candidate.classification.score,
    fingerprint: fingerprint.digest,
    state: TriageState.NEW,
    source,
    tags: [],
    evidence: candidate.classification.evidence,
    metadata: candidate.metadata,
    revision: 1,
    snoozeCount: 0,
  };
}

export function captureIntoState(
  state: InboxState,
  text: string,
  source = "manual",
): InboxState {
  const candidates = classifyCapture(text);
  const known = new Map<string, string>();
  for (const item of state.items) known.set(item.fingerprint, item.id);
  for (const record of state.duplicates) {
    if (!known.has(record.fingerprint)) {
      known.set(record.fingerprint, record.originalId);
    }
  }
  const items = [...state.items];
  const duplicates = [...state.duplicates];
  const audit = [...state.audit];
  let sequence = state.sequence;
  let stored = 0;
  let skipped = 0;
  for (const candidate of candidates) {
    sequence += 1;
    const fingerprint = fingerprintText(
      candidate.classification.kind,
      candidate.text,
    );
    const original = known.get(fingerprint.digest);
    if (original) {
      skipped += 1;
      duplicates.push({
        sequence,
        fingerprint: fingerprint.digest,
        kind: candidate.classification.kind,
        text: candidate.text,
        originalId: original,
        source,
      });
      audit.push({
        sequence: nextAuditSequence(audit),
        action: AuditAction.DUPLICATE,
        itemId: original,
        fromState: null,
        toState: null,
        reason: "",
        detail: {
          fingerprint: fingerprint.digest,
          sequence: String(sequence),
        },
      });
      continue;
    }
    const item = makeItem(candidate, sequence, source);
    known.set(fingerprint.digest, item.id);
    items.push(item);
    stored += 1;
    audit.push({
      sequence: nextAuditSequence(audit),
      action: AuditAction.CAPTURED,
      itemId: item.id,
      fromState: null,
      toState: null,
      reason: "",
      detail: { kind: item.kind, fingerprint: item.fingerprint },
    });
  }
  const status = candidates.length
    ? `Captured ${stored}, skipped ${skipped} duplicate(s)`
    : "Nothing to capture";
  return {
    ...state,
    items,
    duplicates,
    audit,
    sequence,
    draft: "",
    selectedIndex: 0,
    status,
  };
}

export function applyTriage(
  state: InboxState,
  itemId: string,
  action: TriageAction,
  reason = "",
  templateId = "",
): InboxState {
  const index = state.items.findIndex((item) => item.id === itemId);
  if (index < 0) {
    return { ...state, status: `Unknown item: ${itemId}` };
  }
  const item = state.items[index];
  const outcome = resolveTransition(item.state, action, { reason, itemId });
  if (!outcome.ok) {
    return { ...state, lastOutcome: outcome, status: outcome.message };
  }
  let draft: NoteDraft | null = null;
  if (action === TriageAction.CONVERT) {
    const template = templateId
      ? templateFor(templateId)
      : defaultTemplateFor(item.kind);
    if (!template) {
      const failed: TriageOutcome = {
        ...outcome,
        ok: false,
        code: "template_required",
        message: templateId
          ? `Unknown template: ${templateId}`
          : `No template for kind: ${item.kind}`,
      };
      return { ...state, lastOutcome: failed, status: failed.message };
    }
    const expansion = expandTemplate(template, item);
    if (!expansion.draft) {
      const failed: TriageOutcome = {
        ...outcome,
        ok: false,
        code: "expansion_failed",
        message: expansion.issues[0]?.message ?? "Template expansion failed",
      };
      return { ...state, lastOutcome: failed, status: failed.message };
    }
    draft = expansion.draft;
  }
  const updated: CaptureItem = {
    ...item,
    state: outcome.toState,
    revision: item.revision + 1,
    snoozeCount:
      item.snoozeCount + (outcome.toState === TriageState.SNOOZED ? 1 : 0),
  };
  const items = state.items.map((entry, position) =>
    position === index ? updated : entry,
  );
  const auditEntry: AuditEntry = {
    sequence: nextAuditSequence(state.audit),
    action:
      action === TriageAction.CONVERT
        ? AuditAction.CONVERTED
        : AuditAction.TRIAGED,
    itemId,
    fromState: item.state,
    toState: outcome.toState,
    reason,
    detail: { action },
  };
  const finalOutcome: TriageOutcome = {
    ...outcome,
    draft,
    audit: auditEntry,
  };
  const visible = filterItems(items, filtersOf({ ...state, items }));
  return {
    ...state,
    items,
    audit: [...state.audit, auditEntry],
    selectedIndex: clampIndex(state.selectedIndex, visible.length),
    lastOutcome: finalOutcome,
    status: `${ACTION_LABELS[action]} ${itemId}`,
  };
}

export function applyBatch(
  state: InboxState,
  action: TriageAction,
  reason = "",
): InboxState {
  const visible = visibleOf(state);
  if (!visible.length) {
    return { ...state, status: "No visible items to triage" };
  }
  let next = state;
  let applied = 0;
  let skipped = 0;
  for (const item of visible) {
    const outcome = resolveTransition(item.state, action, {
      reason,
      itemId: item.id,
    });
    if (outcome.ok) {
      next = applyTriage(next, item.id, action, reason);
      applied += 1;
    } else {
      skipped += 1;
    }
  }
  const auditEntry: AuditEntry = {
    sequence: nextAuditSequence(next.audit),
    action: AuditAction.BATCH,
    itemId: "",
    fromState: null,
    toState: null,
    reason,
    detail: {
      action,
      requested: String(visible.length),
      applied: String(applied),
      skipped: String(skipped),
    },
  };
  return {
    ...next,
    audit: [...next.audit, auditEntry],
    status: `Batch ${action}: ${applied} applied, ${skipped} skipped`,
  };
}

export function inboxReducer(
  state: InboxState,
  action: InboxAction,
): InboxState {
  switch (action.type) {
    case "draft":
      return { ...state, draft: action.text };
    case "capture":
      if (!state.draft.trim()) return { ...state, status: "Capture is empty" };
      return captureIntoState(state, state.draft, action.source ?? "manual");
    case "filter/kind":
      return { ...state, filterKind: action.kind, selectedIndex: 0 };
    case "filter/state":
      return { ...state, filterState: action.state, selectedIndex: 0 };
    case "filter/sort":
      return { ...state, sort: action.sort, selectedIndex: 0 };
    case "filter/query":
      return { ...state, query: action.query, selectedIndex: 0 };
    case "select": {
      const length = visibleOf(state).length;
      return { ...state, selectedIndex: clampIndex(action.index, length) };
    }
    case "move": {
      const length = visibleOf(state).length;
      return {
        ...state,
        selectedIndex: clampIndex(state.selectedIndex + action.delta, length),
      };
    }
    case "triage": {
      const visible = visibleOf(state);
      const item = visible[clampIndex(state.selectedIndex, visible.length)];
      if (!item) return { ...state, status: "No item selected" };
      return applyTriage(state, item.id, action.action, action.reason ?? "");
    }
    case "convert": {
      const visible = visibleOf(state);
      const item = visible[clampIndex(state.selectedIndex, visible.length)];
      if (!item) return { ...state, status: "No item selected" };
      return applyTriage(
        state,
        item.id,
        TriageAction.CONVERT,
        "",
        action.templateId ?? "",
      );
    }
    case "batch":
      return applyBatch(state, action.action, action.reason ?? "");
    case "reset":
      return initialInboxState;
  }
}

export function keyboardIntent(key: string):
  | { readonly kind: "move"; readonly delta: number }
  | {
      readonly kind: "triage";
      readonly action: TriageAction;
    }
  | null {
  if (key === "j") return { kind: "move", delta: 1 };
  if (key === "k") return { kind: "move", delta: -1 };
  const action = shortcutAction(key);
  return action ? { kind: "triage", action } : null;
}

export interface InboxStore extends InboxState {
  readonly dispatch: (action: InboxAction) => void;
}

export const useInboxStore = create<InboxStore>((set) => ({
  ...initialInboxState,
  dispatch: (action) => set((state) => inboxReducer(state, action)),
}));
