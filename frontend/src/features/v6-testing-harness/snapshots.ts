import {
  ApprovalStatus,
  canonicalJson,
  diffLines,
  normalizeRelativePath,
  type SnapshotApproval,
} from "./types";

export interface SnapshotState {
  approved: Record<string, string>;
  received: Record<string, string>;
}

export function emptySnapshotState(): SnapshotState {
  return { approved: {}, received: {} };
}

function withReceived(
  state: SnapshotState,
  path: string,
  content: string,
): SnapshotState {
  return { ...state, received: { ...state.received, [path]: content } };
}

function withApproved(
  state: SnapshotState,
  path: string,
  content: string,
): SnapshotState {
  return { ...state, approved: { ...state.approved, [path]: content } };
}

export function assertSnapshot(
  state: SnapshotState,
  path: string,
  value: unknown,
): { state: SnapshotState; approval: SnapshotApproval } {
  return assertSnapshotText(state, path, canonicalJson(value));
}

export function assertSnapshotText(
  state: SnapshotState,
  path: string,
  received: string,
): { state: SnapshotState; approval: SnapshotApproval } {
  const normalized = normalizeRelativePath(path);
  const approved = state.approved[normalized] ?? null;
  const next = withReceived(state, normalized, received);
  if (approved === null) {
    return {
      state: next,
      approval: {
        path: normalized,
        status: ApprovalStatus.MISSING,
        approved: null,
        received,
        diff: null,
      },
    };
  }
  if (approved === received) {
    return {
      state: next,
      approval: {
        path: normalized,
        status: ApprovalStatus.APPROVED,
        approved,
        received,
        diff: null,
      },
    };
  }
  return {
    state: next,
    approval: {
      path: normalized,
      status: ApprovalStatus.RECEIVED,
      approved,
      received,
      diff: diffLines(normalized, approved, received),
    },
  };
}

export function approveSnapshot(
  state: SnapshotState,
  path: string,
): SnapshotState {
  const normalized = normalizeRelativePath(path);
  const received = state.received[normalized];
  if (received === undefined) return state;
  return withApproved(state, normalized, received);
}

export function approveAllSnapshots(state: SnapshotState): SnapshotState {
  let next = state;
  for (const path of pendingSnapshots(state)) {
    next = approveSnapshot(next, path);
  }
  return next;
}

export function rejectSnapshot(
  state: SnapshotState,
  path: string,
): SnapshotState {
  const normalized = normalizeRelativePath(path);
  if (!(normalized in state.received)) return state;
  const received = { ...state.received };
  delete received[normalized];
  return { ...state, received };
}

export function pendingSnapshots(state: SnapshotState): string[] {
  const pending: string[] = [];
  for (const path of Object.keys(state.received).sort()) {
    if (state.approved[path] !== state.received[path]) pending.push(path);
  }
  for (const path of Object.keys(state.approved).sort()) {
    if (!(path in state.received)) pending.push(path);
  }
  return pending;
}

export function staleSnapshots(state: SnapshotState): string[] {
  return Object.keys(state.approved)
    .filter((path) => !(path in state.received))
    .sort();
}

export function snapshotSummary(approval: SnapshotApproval): string {
  const diff =
    approval.diff === null
      ? ""
      : ` (+${approval.diff.added} -${approval.diff.removed})`;
  return `${approval.path}: ${approval.status}${diff}`;
}

export function snapshotOk(approval: SnapshotApproval): boolean {
  return approval.status === ApprovalStatus.APPROVED;
}
