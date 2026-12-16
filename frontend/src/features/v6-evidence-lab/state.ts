import { create } from "zustand";

import {
  diffBundles,
  diffCounts,
  diffIsEmpty,
  type BundleStats,
  bundleStats,
} from "./bundles";
import { appendCustody, type CustodyInput } from "./custody";
import { sha256Hex } from "./digest";
import {
  entropyReport,
  entropyTone,
  peakWindow,
  type EntropyTone,
} from "./entropy";
import { hexRows, pageOffset, previousPageOffset } from "./hex";
import { matchSignature } from "./magic";
import { findSecrets, redactText } from "./redaction";
import { extractStrings, filterStrings, stringStats } from "./strings";
import {
  DEFAULT_ENTROPY_WINDOW,
  DEFAULT_ROW_WIDTH,
  DEFAULT_STRING_MIN,
  clamp,
  type BundleDiff,
  type CustodyEvent,
  type EntropyReport,
  type EvidenceBundle,
  type HexDump,
  type SignatureMatch,
  type StringHit,
} from "./types";

export type EvidenceTab = "hex" | "strings" | "entropy" | "custody" | "bundles";

export const EVIDENCE_TABS: readonly EvidenceTab[] = [
  "hex",
  "strings",
  "entropy",
  "custody",
  "bundles",
];

export const TAB_LABELS: Readonly<Record<EvidenceTab, string>> = {
  hex: "Hex",
  strings: "Strings",
  entropy: "Entropy",
  custody: "Custody",
  bundles: "Bundles",
};

export interface LabItem {
  readonly name: string;
  readonly bytes: Uint8Array;
}

export function cycleTab(tab: EvidenceTab, step: 1 | -1): EvidenceTab {
  const index = EVIDENCE_TABS.indexOf(tab);
  return EVIDENCE_TABS[
    (index + step + EVIDENCE_TABS.length) % EVIDENCE_TABS.length
  ];
}

export type NoticeTone = "info" | "success" | "warning" | "error";

export interface LabNotice {
  readonly tone: NoticeTone;
  readonly text: string;
  readonly at: number;
}

export interface LabState {
  readonly items: readonly LabItem[];
  readonly selected: string;
  readonly offset: number;
  readonly width: number;
  readonly minLength: number;
  readonly windowSize: number;
  readonly query: string;
  readonly tab: EvidenceTab;
  readonly custody: readonly CustodyEvent[];
  readonly bundles: readonly EvidenceBundle[];
  readonly diff: BundleDiff | null;
  readonly notice: LabNotice | null;
  readonly tick: number;
}

export type LabAction =
  | { readonly type: "select"; readonly name: string }
  | { readonly type: "offset"; readonly offset: number }
  | { readonly type: "page"; readonly direction: 1 | -1 }
  | { readonly type: "width"; readonly width: number }
  | { readonly type: "minLength"; readonly minLength: number }
  | { readonly type: "window"; readonly windowSize: number }
  | { readonly type: "query"; readonly query: string }
  | { readonly type: "tab"; readonly tab: EvidenceTab }
  | { readonly type: "appendCustody"; readonly input: CustodyInput }
  | { readonly type: "registerBundle"; readonly bundle: EvidenceBundle }
  | { readonly type: "diff"; readonly before: string; readonly after: string }
  | { readonly type: "clearDiff" }
  | {
      readonly type: "notice";
      readonly tone: NoticeTone;
      readonly text: string;
    }
  | { readonly type: "reset" };

export function initialLabState(items: readonly LabItem[] = []): LabState {
  const sorted = [...items].sort((left, right) =>
    left.name.localeCompare(right.name),
  );
  return {
    items: sorted,
    selected: sorted.length > 0 ? sorted[0].name : "",
    offset: 0,
    width: DEFAULT_ROW_WIDTH,
    minLength: DEFAULT_STRING_MIN,
    windowSize: DEFAULT_ENTROPY_WINDOW,
    query: "",
    tab: "hex",
    custody: [],
    bundles: [],
    diff: null,
    notice: null,
    tick: 0,
  };
}

function withNotice(state: LabState, tone: NoticeTone, text: string): LabState {
  const at = state.tick + 1;
  return { ...state, tick: at, notice: { tone, text, at } };
}

export function reduceLab(state: LabState, action: LabAction): LabState {
  switch (action.type) {
    case "select": {
      if (!state.items.some((item) => item.name === action.name)) return state;
      return { ...state, selected: action.name, offset: 0 };
    }
    case "offset": {
      const size = selectedBytes(state).length;
      return { ...state, offset: clamp(action.offset, 0, size) };
    }
    case "page": {
      const size = selectedBytes(state).length;
      const next =
        action.direction === 1
          ? pageOffset(state.offset, state.width, 8)
          : previousPageOffset(state.offset, state.width, 8);
      return { ...state, offset: clamp(next, 0, size) };
    }
    case "width":
      return { ...state, width: clamp(action.width, 1, 64) };
    case "minLength":
      return { ...state, minLength: clamp(action.minLength, 2, 128) };
    case "window":
      return { ...state, windowSize: clamp(action.windowSize, 16, 65536) };
    case "query":
      return { ...state, query: action.query };
    case "tab":
      return { ...state, tab: action.tab };
    case "appendCustody": {
      const digest = action.input.digest || sha256Hex(selectedBytes(state));
      const custody = appendCustody(state.custody, { ...action.input, digest });
      return withNotice(
        { ...state, custody },
        "success",
        `Custody event #${custody.length} recorded`,
      );
    }
    case "registerBundle": {
      const bundles = [
        ...state.bundles.filter((bundle) => bundle.name !== action.bundle.name),
        action.bundle,
      ].sort((left, right) => left.name.localeCompare(right.name));
      return withNotice(
        { ...state, bundles },
        "success",
        `Bundle ${action.bundle.name} registered`,
      );
    }
    case "diff": {
      const before = state.bundles.find(
        (bundle) => bundle.name === action.before,
      );
      const after = state.bundles.find(
        (bundle) => bundle.name === action.after,
      );
      if (!before || !after) {
        return withNotice(
          state,
          "warning",
          "Select two registered bundles to diff",
        );
      }
      return withNotice(
        { ...state, diff: diffBundles(before, after) },
        "info",
        `Compared ${before.name} with ${after.name}`,
      );
    }
    case "clearDiff":
      return { ...state, diff: null };
    case "notice":
      return withNotice(state, action.tone, action.text);
    case "reset":
      return initialLabState(state.items);
  }
}

export function selectedItem(state: LabState): LabItem | undefined {
  return state.items.find((item) => item.name === state.selected);
}

export function selectedBytes(state: LabState): Uint8Array {
  return selectedItem(state)?.bytes ?? new Uint8Array(0);
}

export function currentDump(state: LabState): HexDump {
  return hexRows(selectedBytes(state), {
    offset: state.offset,
    width: state.width,
  });
}

export function currentEntropy(state: LabState): EntropyReport {
  return entropyReport(selectedBytes(state), state.windowSize);
}

export function currentEntropyTone(state: LabState): EntropyTone {
  return entropyTone(currentEntropy(state).overall);
}

export function currentPeakWindow(state: LabState) {
  return peakWindow(currentEntropy(state).windows);
}

export function currentStrings(state: LabState): readonly StringHit[] {
  const hits = extractStrings(selectedBytes(state), {
    minLength: state.minLength,
  });
  return filterStrings(hits, state.query);
}

export function stringSummary(state: LabState): ReturnType<typeof stringStats> {
  return stringStats(currentStrings(state));
}

export function currentSignature(state: LabState): SignatureMatch {
  return matchSignature(selectedBytes(state), state.selected);
}

export function currentDigest(state: LabState): string {
  return sha256Hex(selectedBytes(state));
}

export interface PreviewState {
  readonly text: string;
  readonly hits: ReturnType<typeof findSecrets>;
}

export function currentPreview(state: LabState): PreviewState {
  const raw = [...selectedBytes(state).slice(0, 256)]
    .map((value) =>
      value >= 32 && value <= 126
        ? String.fromCharCode(value)
        : `\\x${value.toString(16).padStart(2, "0")}`,
    )
    .join("");
  const text = redactText(raw);
  return { text, hits: findSecrets(text) };
}

export function tabBadge(state: LabState, tab: EvidenceTab): number {
  switch (tab) {
    case "hex":
      return currentDump(state).rows.length;
    case "strings":
      return currentStrings(state).length;
    case "entropy":
      return currentEntropy(state).windows.length;
    case "custody":
      return state.custody.length;
    case "bundles":
      return state.bundles.length;
  }
}

export function selectedBundleStats(state: LabState): readonly BundleStats[] {
  return state.bundles.map(bundleStats);
}

export function diffBadge(state: LabState): string {
  if (!state.diff || diffIsEmpty(state.diff)) return "none";
  const counts = diffCounts(state.diff);
  return `+${counts.added} -${counts.removed} ~${counts.changed}`;
}

export interface LabStore {
  readonly state: LabState;
  readonly dispatch: (action: LabAction) => void;
}

export const useEvidenceLabStore = create<LabStore>((set) => ({
  state: initialLabState(),
  dispatch: (action) =>
    set((current) => ({ state: reduceLab(current.state, action) })),
}));
