import {
  GoldenStatus,
  canonicalJson,
  diffLines,
  normalizeRelativePath,
  stableChecksum,
  textChecksum,
  type GoldenEntry,
  type GoldenResult,
} from "./types";

export type GoldenMode = "compare" | "update";

export interface GoldenState {
  mode: GoldenMode;
  approved: Record<string, string>;
  received: Record<string, string>;
}

export function goldenMode(value: unknown): GoldenMode {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (normalized !== "compare" && normalized !== "update") {
    throw new Error(`Unknown golden mode: ${String(value)}`);
  }
  return normalized;
}

export function emptyGoldenState(mode: GoldenMode = "compare"): GoldenState {
  return { mode: goldenMode(mode), approved: {}, received: {} };
}

function withReceived(
  state: GoldenState,
  path: string,
  content: string,
): GoldenState {
  return { ...state, received: { ...state.received, [path]: content } };
}

function withApproved(
  state: GoldenState,
  path: string,
  content: string,
): GoldenState {
  return { ...state, approved: { ...state.approved, [path]: content } };
}

export function checkGolden(
  state: GoldenState,
  path: string,
  value: unknown,
): { state: GoldenState; result: GoldenResult } {
  return checkGoldenText(state, path, canonicalJson(value));
}

export function checkGoldenText(
  state: GoldenState,
  path: string,
  received: string,
): { state: GoldenState; result: GoldenResult } {
  const normalized = normalizeRelativePath(path);
  const expected = state.approved[normalized] ?? null;
  let next = withReceived(state, normalized, received);
  if (expected === null) {
    if (next.mode === "update") {
      next = withApproved(next, normalized, received);
      return {
        state: next,
        result: {
          path: normalized,
          status: GoldenStatus.UPDATED,
          expected: null,
          received,
          diff: null,
        },
      };
    }
    return {
      state: next,
      result: {
        path: normalized,
        status: GoldenStatus.MISSING,
        expected: null,
        received,
        diff: diffLines(normalized, "", received),
      },
    };
  }
  if (expected === received) {
    return {
      state: next,
      result: {
        path: normalized,
        status: GoldenStatus.MATCH,
        expected,
        received,
        diff: null,
      },
    };
  }
  if (next.mode === "update") {
    next = withApproved(next, normalized, received);
    return {
      state: next,
      result: {
        path: normalized,
        status: GoldenStatus.UPDATED,
        expected,
        received,
        diff: null,
      },
    };
  }
  return {
    state: next,
    result: {
      path: normalized,
      status: GoldenStatus.MISMATCH,
      expected,
      received,
      diff: diffLines(normalized, expected, received),
    },
  };
}

export function updateGolden(
  state: GoldenState,
  path: string,
  value: unknown,
): { state: GoldenState; result: GoldenResult } {
  const normalized = normalizeRelativePath(path);
  const received = canonicalJson(value);
  const expected = state.approved[normalized] ?? null;
  let next = withReceived(state, normalized, received);
  next = withApproved(next, normalized, received);
  return {
    state: next,
    result: {
      path: normalized,
      status: expected === received ? GoldenStatus.MATCH : GoldenStatus.UPDATED,
      expected,
      received,
      diff: null,
    },
  };
}

export function approveGolden(state: GoldenState, path: string): GoldenState {
  const normalized = normalizeRelativePath(path);
  const received = state.received[normalized];
  if (received === undefined) return state;
  return withApproved(state, normalized, received);
}

export function rejectGolden(state: GoldenState, path: string): GoldenState {
  const normalized = normalizeRelativePath(path);
  if (!(normalized in state.received)) return state;
  const received = { ...state.received };
  delete received[normalized];
  return { ...state, received };
}

export function pendingGolden(state: GoldenState): string[] {
  const pending: string[] = [];
  for (const path of Object.keys(state.received).sort()) {
    if (state.approved[path] !== state.received[path]) pending.push(path);
  }
  for (const path of Object.keys(state.approved).sort()) {
    if (!(path in state.received)) pending.push(path);
  }
  return pending;
}

export function staleGolden(state: GoldenState): string[] {
  return Object.keys(state.approved)
    .filter((path) => !(path in state.received))
    .sort();
}

export function goldenEntries(state: GoldenState): GoldenEntry[] {
  return Object.keys(state.approved)
    .sort()
    .map((path) => ({
      path,
      content: state.approved[path],
      checksum: textChecksum(state.approved[path]),
    }));
}

export function goldenChecksum(state: GoldenState): string {
  return stableChecksum(state.approved);
}

export function goldenSummary(result: GoldenResult): string {
  const diff =
    result.diff === null
      ? ""
      : ` (+${result.diff.added} -${result.diff.removed})`;
  return `${result.path}: ${result.status}${diff}`;
}

export function goldenOk(result: GoldenResult): boolean {
  return (
    result.status === GoldenStatus.MATCH ||
    result.status === GoldenStatus.UPDATED
  );
}
