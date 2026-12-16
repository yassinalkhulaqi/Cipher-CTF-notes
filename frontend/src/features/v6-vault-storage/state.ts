import { diffStats, filterDiff, sortDiff } from "./diff";
import {
  DOCUMENT_KINDS,
  DIFF_STATUSES,
  EMPTY_DIFF,
  EMPTY_INTEGRITY,
  EMPTY_RETENTION,
  EMPTY_STATS,
  SORT_FIELDS,
  STORAGE_TIERS,
  defaultAlgorithm,
  documentKey,
  documentMatchesQuery,
  isChecksumAlgorithm,
  isCompressionCodec,
  isDetailTab,
  isDiffStatus,
  isDocumentKind,
  isInspectorPanel,
  isSortDirection,
  isStorageTier,
  isVaultDialog,
  isVaultRegion,
  isVaultSortField,
  kindRank,
  normalizeTags,
  tierRank,
  validateRetentionDraft,
  type ChecksumAlgorithm,
  type CompressionCodec,
  type DetailTab,
  type DiffEntry,
  type DiffStatus,
  type Document,
  type DocumentKind,
  type InspectorPanel,
  type IntegrityReport,
  type JournalEntry,
  type RetentionPolicy,
  type RevisionChain,
  type Severity,
  type Snapshot,
  type SnapshotDiff,
  type SortDirection,
  type StorageTier,
  type StoreStats,
  type VaultDialog,
  type VaultRegion,
  type VaultSortField,
} from "./types";

export interface VaultFilters {
  kinds: DocumentKind[];
  tiers: StorageTier[];
  tags: string[];
  statuses: DiffStatus[];
}

export interface VaultSort {
  field: VaultSortField;
  direction: SortDirection;
}

export interface VaultHistoryFrame {
  documents: Document[];
  selectedId: string | null;
  selectedSnapshotId: string | null;
  query: string;
  filters: VaultFilters;
  sort: VaultSort;
  page: number;
  perPage: number;
  retentionDraft: RetentionPolicy;
}

export interface VaultHistory {
  past: VaultHistoryFrame[];
  future: VaultHistoryFrame[];
  limit: number;
}

export interface VaultState {
  documents: Document[];
  snapshots: Snapshot[];
  revisionChains: Record<string, RevisionChain>;
  selectedId: string | null;
  hoveredId: string | null;
  selectedSnapshotId: string | null;
  query: string;
  filters: VaultFilters;
  sort: VaultSort;
  page: number;
  perPage: number;
  focusRegion: VaultRegion;
  dialog: VaultDialog;
  activePanel: InspectorPanel;
  detailTab: DetailTab;
  retentionDraft: RetentionPolicy;
  history: VaultHistory;
  diff: SnapshotDiff;
  integrity: IntegrityReport;
  stats: StoreStats;
  journal: JournalEntry[];
  notice: string;
  busy: string | null;
  error: string | null;
  loaded: boolean;
  revision: number;
  lastAction: string;
}

export type VaultAction =
  | { type: "documents/loaded"; documents: Document[] }
  | { type: "documents/upsert"; document: Document }
  | { type: "documents/delete"; id: string }
  | { type: "select"; id: string | null }
  | { type: "hover"; id: string | null }
  | { type: "query"; value: string }
  | { type: "filters/toggleKind"; kind: DocumentKind }
  | { type: "filters/toggleTier"; tier: StorageTier }
  | { type: "filters/toggleTag"; tag: string }
  | { type: "filters/toggleStatus"; status: DiffStatus }
  | { type: "filters/clear" }
  | { type: "sort/set"; field: VaultSortField }
  | { type: "sort/direction"; direction: SortDirection }
  | { type: "page/set"; page: number }
  | { type: "perPage/set"; perPage: number }
  | { type: "focus/set"; region: VaultRegion }
  | { type: "dialog/open"; dialog: VaultDialog }
  | { type: "dialog/close" }
  | { type: "panel/set"; panel: InspectorPanel }
  | { type: "detailTab/set"; tab: DetailTab }
  | { type: "retention/edit"; patch: Partial<RetentionPolicy> }
  | { type: "retention/reset"; policy: RetentionPolicy }
  | { type: "history/undo" }
  | { type: "history/redo" }
  | { type: "snapshots/loaded"; snapshots: Snapshot[] }
  | { type: "snapshot/select"; id: string | null }
  | { type: "revisions/loaded"; chain: RevisionChain }
  | { type: "diff/loaded"; diff: SnapshotDiff }
  | { type: "integrity/loaded"; report: IntegrityReport }
  | { type: "stats/loaded"; stats: StoreStats }
  | { type: "journal/loaded"; entries: JournalEntry[] }
  | { type: "busy/start"; label: string }
  | { type: "busy/end" }
  | { type: "error/set"; message: string }
  | { type: "error/clear" }
  | { type: "notice/set"; message: string }
  | { type: "reset" }
  | { type: "state/hydrate"; state: Partial<VaultState> };

export const EMPTY_FILTERS: VaultFilters = {
  kinds: [],
  tiers: [],
  tags: [],
  statuses: [],
};

export const DEFAULT_SORT: VaultSort = {
  field: "updatedTick",
  direction: "desc",
};

export function initialVaultState(
  options: Partial<VaultState> = {},
): VaultState {
  return {
    documents: [],
    snapshots: [],
    revisionChains: {},
    selectedId: null,
    hoveredId: null,
    selectedSnapshotId: null,
    query: "",
    filters: {
      kinds: [...EMPTY_FILTERS.kinds],
      tiers: [...EMPTY_FILTERS.tiers],
      tags: [...EMPTY_FILTERS.tags],
      statuses: [...EMPTY_FILTERS.statuses],
    },
    sort: { ...DEFAULT_SORT },
    page: 1,
    perPage: 25,
    focusRegion: "none",
    dialog: "none",
    activePanel: "quota",
    detailTab: "overview",
    retentionDraft: { ...EMPTY_RETENTION },
    history: { past: [], future: [], limit: 30 },
    diff: {
      added: [],
      removed: [],
      changed: [],
      unchanged: [],
      snapshotId: "",
    },
    integrity: { ...EMPTY_INTEGRITY, issues: [], repaired: [] },
    stats: {
      ...EMPTY_STATS,
      quota: { ...EMPTY_QUOTA_STATE },
      tierBytes: {},
    },
    journal: [],
    notice: "",
    busy: null,
    error: null,
    loaded: false,
    revision: 0,
    lastAction: "init",
    ...options,
  };
}

const EMPTY_QUOTA_STATE = {
  usedBytes: 0,
  maxBytes: EMPTY_RETENTION.maxBytes,
  documentCount: 0,
};

function frameOf(state: VaultState): VaultHistoryFrame {
  return {
    documents: state.documents.map((document) => ({
      ...document,
      tags: [...document.tags],
    })),
    selectedId: state.selectedId,
    selectedSnapshotId: state.selectedSnapshotId,
    query: state.query,
    filters: {
      kinds: [...state.filters.kinds],
      tiers: [...state.filters.tiers],
      tags: [...state.filters.tags],
      statuses: [...state.filters.statuses],
    },
    sort: { ...state.sort },
    page: state.page,
    perPage: state.perPage,
    retentionDraft: { ...state.retentionDraft },
  };
}

function frameSignature(frame: VaultHistoryFrame): string {
  return [
    frame.documents.map((document) => documentKey(document.id)).join(","),
    frame.selectedId ?? "",
    frame.selectedSnapshotId ?? "",
    frame.query,
    frame.filters.kinds.join(","),
    frame.filters.tiers.join(","),
    frame.filters.tags.join(","),
    frame.filters.statuses.join(","),
    frame.sort.field,
    frame.sort.direction,
    String(frame.page),
    String(frame.perPage),
    String(frame.retentionDraft.maxRevisions),
    String(frame.retentionDraft.maxSnapshotAgeTicks),
    String(frame.retentionDraft.keepSnapshots),
    String(frame.retentionDraft.maxBytes),
  ].join("|");
}

function withHistory(
  state: VaultState,
  next: VaultState,
  action: string,
): VaultState {
  const before = frameOf(state);
  const after = frameOf(next);
  if (frameSignature(before) === frameSignature(after)) {
    return { ...next, lastAction: action, revision: state.revision + 1 };
  }
  const past = [...state.history.past, before].slice(-state.history.limit);
  return {
    ...next,
    history: { ...state.history, past, future: [] },
    lastAction: action,
    revision: state.revision + 1,
  };
}

function applyFrame(state: VaultState, frame: VaultHistoryFrame): VaultState {
  return {
    ...state,
    documents: frame.documents.map((document) => ({
      ...document,
      id: { ...document.id },
      tags: [...document.tags],
    })),
    selectedId: frame.selectedId,
    selectedSnapshotId: frame.selectedSnapshotId,
    query: frame.query,
    filters: {
      kinds: [...frame.filters.kinds],
      tiers: [...frame.filters.tiers],
      tags: [...frame.filters.tags],
      statuses: [...frame.filters.statuses],
    },
    sort: { ...frame.sort },
    page: frame.page,
    perPage: frame.perPage,
    retentionDraft: { ...frame.retentionDraft },
  };
}

function toggleIn<T>(values: T[], value: T): T[] {
  return values.includes(value)
    ? values.filter((item) => item !== value)
    : [...values, value];
}

function documentField(
  document: Document,
  field: VaultSortField,
): string | number {
  switch (field) {
    case "title":
      return document.title.toLowerCase();
    case "kind":
      return kindRank(document.kind);
    case "tier":
      return tierRank(document.tier);
    case "revision":
      return document.revision;
    case "size":
      return document.size;
    case "updatedTick":
      return document.updatedTick;
    case "checksum":
      return document.checksum;
  }
}

export function applyFilters(
  documents: Document[],
  query: string,
  filters: VaultFilters,
): Document[] {
  return documents.filter((document) => {
    if (filters.kinds.length > 0 && !filters.kinds.includes(document.kind)) {
      return false;
    }
    if (filters.tiers.length > 0 && !filters.tiers.includes(document.tier)) {
      return false;
    }
    if (
      filters.tags.length > 0 &&
      !filters.tags.some((tag) => document.tags.includes(tag))
    ) {
      return false;
    }
    return documentMatchesQuery(document, query);
  });
}

export function sortDocuments(
  documents: Document[],
  sort: VaultSort,
): Document[] {
  const sign = sort.direction === "asc" ? 1 : -1;
  return [...documents].sort((left, right) => {
    const leftValue = documentField(left, sort.field);
    const rightValue = documentField(right, sort.field);
    const comparison =
      typeof leftValue === "string" && typeof rightValue === "string"
        ? leftValue.localeCompare(rightValue)
        : Number(leftValue) - Number(rightValue);
    return (
      sign *
      (comparison || documentKey(left.id).localeCompare(documentKey(right.id)))
    );
  });
}

export interface VaultPage {
  rows: Document[];
  page: number;
  pageCount: number;
  total: number;
  start: number;
  end: number;
}

export function paginateDocuments(
  documents: Document[],
  page: number,
  perPage: number,
): VaultPage {
  const size = Math.max(1, Math.trunc(perPage));
  const total = documents.length;
  const pageCount = Math.max(1, Math.ceil(total / size));
  const current = Math.min(Math.max(1, Math.trunc(page)), pageCount);
  const start = total === 0 ? 0 : (current - 1) * size + 1;
  const end = Math.min(current * size, total);
  return {
    rows: documents.slice((current - 1) * size, current * size),
    page: current,
    pageCount,
    total,
    start,
    end,
  };
}

export function reduceVault(
  state: VaultState,
  action: VaultAction,
): VaultState {
  switch (action.type) {
    case "documents/loaded":
      return withHistory(
        state,
        { ...state, documents: action.documents, loaded: true },
        "documents/loaded",
      );
    case "documents/upsert": {
      const key = documentKey(action.document.id);
      const index = state.documents.findIndex(
        (document) => documentKey(document.id) === key,
      );
      const documents =
        index < 0
          ? [...state.documents, action.document]
          : state.documents.map((document, position) =>
              position === index ? action.document : document,
            );
      return withHistory(state, { ...state, documents }, "documents/upsert");
    }
    case "documents/delete": {
      const documents = state.documents.filter(
        (document) => documentKey(document.id) !== action.id,
      );
      const selectedId =
        state.selectedId === action.id ? null : state.selectedId;
      return withHistory(
        state,
        { ...state, documents, selectedId },
        "documents/delete",
      );
    }
    case "select":
      return withHistory(state, { ...state, selectedId: action.id }, "select");
    case "hover":
      return {
        ...state,
        hoveredId: action.id,
        revision: state.revision + 1,
        lastAction: "hover",
      };
    case "query":
      return withHistory(
        state,
        { ...state, query: action.value, page: 1 },
        "query",
      );
    case "filters/toggleKind":
      if (!isDocumentKind(action.kind)) return state;
      return withHistory(
        state,
        {
          ...state,
          filters: {
            ...state.filters,
            kinds: toggleIn(state.filters.kinds, action.kind),
          },
          page: 1,
        },
        "filters/toggleKind",
      );
    case "filters/toggleTier":
      if (!isStorageTier(action.tier)) return state;
      return withHistory(
        state,
        {
          ...state,
          filters: {
            ...state.filters,
            tiers: toggleIn(state.filters.tiers, action.tier),
          },
          page: 1,
        },
        "filters/toggleTier",
      );
    case "filters/toggleTag":
      return withHistory(
        state,
        {
          ...state,
          filters: {
            ...state.filters,
            tags: toggleIn(state.filters.tags, action.tag),
          },
          page: 1,
        },
        "filters/toggleTag",
      );
    case "filters/toggleStatus":
      if (!isDiffStatus(action.status)) return state;
      return withHistory(
        state,
        {
          ...state,
          filters: {
            ...state.filters,
            statuses: toggleIn(state.filters.statuses, action.status),
          },
        },
        "filters/toggleStatus",
      );
    case "filters/clear":
      return withHistory(
        state,
        { ...state, query: "", filters: cloneFilters(EMPTY_FILTERS), page: 1 },
        "filters/clear",
      );
    case "sort/set": {
      if (!isVaultSortField(action.field)) return state;
      const direction =
        state.sort.field === action.field ? state.sort.direction : "asc";
      return withHistory(
        state,
        { ...state, sort: { field: action.field, direction } },
        "sort/set",
      );
    }
    case "sort/direction":
      if (!isSortDirection(action.direction)) return state;
      return withHistory(
        state,
        { ...state, sort: { ...state.sort, direction: action.direction } },
        "sort/direction",
      );
    case "page/set":
      return withHistory(
        state,
        { ...state, page: Math.max(1, Math.trunc(action.page)) },
        "page/set",
      );
    case "perPage/set":
      return withHistory(
        state,
        { ...state, perPage: Math.max(1, Math.trunc(action.perPage)), page: 1 },
        "perPage/set",
      );
    case "focus/set": {
      if (!isVaultRegion(action.region)) return state;
      return {
        ...state,
        focusRegion: action.region,
        revision: state.revision + 1,
        lastAction: "focus/set",
      };
    }
    case "dialog/open":
      if (!isVaultDialog(action.dialog)) return state;
      return {
        ...state,
        dialog: action.dialog,
        focusRegion: "dialog",
        revision: state.revision + 1,
        lastAction: "dialog/open",
      };
    case "dialog/close":
      return {
        ...state,
        dialog: "none",
        focusRegion: "browser",
        revision: state.revision + 1,
        lastAction: "dialog/close",
      };
    case "panel/set":
      if (!isInspectorPanel(action.panel)) return state;
      return {
        ...state,
        activePanel: action.panel,
        revision: state.revision + 1,
        lastAction: "panel/set",
      };
    case "detailTab/set":
      if (!isDetailTab(action.tab)) return state;
      return {
        ...state,
        detailTab: action.tab,
        revision: state.revision + 1,
        lastAction: "detailTab/set",
      };
    case "retention/edit": {
      const retentionDraft = sanitizeRetentionPatch(
        state.retentionDraft,
        action.patch,
      );
      return withHistory(state, { ...state, retentionDraft }, "retention/edit");
    }
    case "retention/reset":
      return withHistory(
        state,
        { ...state, retentionDraft: { ...action.policy } },
        "retention/reset",
      );
    case "history/undo": {
      const frame = state.history.past[state.history.past.length - 1];
      if (frame === undefined) return state;
      return {
        ...applyFrame(state, frame),
        history: {
          ...state.history,
          past: state.history.past.slice(0, -1),
          future: [...state.history.future, frameOf(state)].slice(
            -state.history.limit,
          ),
        },
        revision: state.revision + 1,
        lastAction: "history/undo",
      };
    }
    case "history/redo": {
      const frame = state.history.future[state.history.future.length - 1];
      if (frame === undefined) return state;
      return {
        ...applyFrame(state, frame),
        history: {
          ...state.history,
          past: [...state.history.past, frameOf(state)].slice(
            -state.history.limit,
          ),
          future: state.history.future.slice(0, -1),
        },
        revision: state.revision + 1,
        lastAction: "history/redo",
      };
    }
    case "snapshots/loaded": {
      const selectedSnapshotId =
        state.selectedSnapshotId ?? action.snapshots[0]?.id ?? null;
      return {
        ...state,
        snapshots: action.snapshots,
        selectedSnapshotId,
        revision: state.revision + 1,
        lastAction: "snapshots/loaded",
      };
    }
    case "snapshot/select":
      return {
        ...state,
        selectedSnapshotId: action.id,
        revision: state.revision + 1,
        lastAction: "snapshot/select",
      };
    case "revisions/loaded": {
      const key = documentKey(action.chain.documentId);
      return {
        ...state,
        revisionChains: { ...state.revisionChains, [key]: action.chain },
        revision: state.revision + 1,
        lastAction: "revisions/loaded",
      };
    }
    case "diff/loaded":
      return {
        ...state,
        diff: action.diff,
        revision: state.revision + 1,
        lastAction: "diff/loaded",
      };
    case "integrity/loaded":
      return {
        ...state,
        integrity: action.report,
        revision: state.revision + 1,
        lastAction: "integrity/loaded",
      };
    case "stats/loaded":
      return {
        ...state,
        stats: action.stats,
        revision: state.revision + 1,
        lastAction: "stats/loaded",
      };
    case "journal/loaded":
      return {
        ...state,
        journal: action.entries,
        revision: state.revision + 1,
        lastAction: "journal/loaded",
      };
    case "busy/start":
      return {
        ...state,
        busy: action.label,
        error: null,
        revision: state.revision + 1,
        lastAction: "busy/start",
      };
    case "busy/end":
      return {
        ...state,
        busy: null,
        revision: state.revision + 1,
        lastAction: "busy/end",
      };
    case "error/set":
      return {
        ...state,
        error: action.message,
        busy: null,
        revision: state.revision + 1,
        lastAction: "error/set",
      };
    case "error/clear":
      return {
        ...state,
        error: null,
        revision: state.revision + 1,
        lastAction: "error/clear",
      };
    case "notice/set":
      return {
        ...state,
        notice: action.message,
        revision: state.revision + 1,
        lastAction: "notice/set",
      };
    case "reset":
      return initialVaultState({
        history: state.history,
        revision: state.revision + 1,
      });
    case "state/hydrate":
      return {
        ...state,
        ...action.state,
        revision: state.revision + 1,
        lastAction: "state/hydrate",
      };
    default:
      return state;
  }
}

function cloneFilters(filters: VaultFilters): VaultFilters {
  return {
    kinds: [...filters.kinds],
    tiers: [...filters.tiers],
    tags: [...filters.tags],
    statuses: [...filters.statuses],
  };
}

function sanitizeRetentionPatch(
  current: RetentionPolicy,
  patch: Partial<RetentionPolicy>,
): RetentionPolicy {
  const next = { ...current, ...patch };
  return {
    maxRevisions: Math.max(1, Math.trunc(next.maxRevisions) || 1),
    maxSnapshotAgeTicks: Math.max(0, Math.trunc(next.maxSnapshotAgeTicks) || 0),
    keepSnapshots: Math.max(1, Math.trunc(next.keepSnapshots) || 1),
    maxBytes: Math.max(1, Math.trunc(next.maxBytes) || 1),
  };
}

export function visibleDocuments(state: VaultState): Document[] {
  return sortDocuments(
    applyFilters(state.documents, state.query, state.filters),
    state.sort,
  );
}

export function currentPage(state: VaultState): VaultPage {
  return paginateDocuments(visibleDocuments(state), state.page, state.perPage);
}

export function selectedDocument(state: VaultState): Document | undefined {
  if (state.selectedId === null) return undefined;
  return state.documents.find(
    (document) => documentKey(document.id) === state.selectedId,
  );
}

export function selectedRevisionChain(
  state: VaultState,
): RevisionChain | undefined {
  if (state.selectedId === null) return undefined;
  return state.revisionChains[state.selectedId];
}

export function selectedSnapshot(state: VaultState): Snapshot | undefined {
  if (state.selectedSnapshotId === null) return undefined;
  return state.snapshots.find(
    (snapshot) => snapshot.id === state.selectedSnapshotId,
  );
}

export function documentIndex(state: VaultState, id: string): number {
  return state.documents.findIndex(
    (document) => documentKey(document.id) === id,
  );
}

export function activeFilterCount(state: VaultState): number {
  return (
    state.filters.kinds.length +
    state.filters.tiers.length +
    state.filters.tags.length +
    state.filters.statuses.length +
    (state.query.trim().length > 0 ? 1 : 0)
  );
}

export function isStateFiltered(state: VaultState): boolean {
  return activeFilterCount(state) > 0;
}

export interface FacetCounts {
  kinds: Record<DocumentKind, number>;
  tiers: Record<StorageTier, number>;
  tags: Map<string, number>;
  total: number;
}

export function facetCounts(documents: Document[]): FacetCounts {
  const kinds = {} as Record<DocumentKind, number>;
  const tiers = {} as Record<StorageTier, number>;
  for (const kind of DOCUMENT_KINDS) kinds[kind] = 0;
  for (const tier of STORAGE_TIERS) tiers[tier] = 0;
  const tags = new Map<string, number>();
  for (const document of documents) {
    kinds[document.kind] += 1;
    tiers[document.tier] += 1;
    for (const tag of document.tags) tags.set(tag, (tags.get(tag) ?? 0) + 1);
  }
  return {
    kinds,
    tiers,
    tags: new Map(
      [...tags.entries()].sort(([left], [right]) => left.localeCompare(right)),
    ),
    total: documents.length,
  };
}

export function availableTags(documents: Document[]): string[] {
  return [...facetCounts(documents).tags.keys()];
}

export function filteredDiff(state: VaultState): DiffEntry[] {
  const all = [
    ...state.diff.added,
    ...state.diff.removed,
    ...state.diff.changed,
    ...state.diff.unchanged,
  ];
  const statuses =
    state.filters.statuses.length > 0 ? state.filters.statuses : undefined;
  return sortDiff(
    filterDiff(all, {
      query: state.query,
      status: statuses?.[0],
      onlyChanges: false,
    }),
    "path",
    "asc",
  );
}

export function diffSummaryForState(state: VaultState) {
  return diffStats([
    ...state.diff.added,
    ...state.diff.removed,
    ...state.diff.changed,
    ...state.diff.unchanged,
  ]);
}

export function integritySeverityCounts(
  state: VaultState,
): Record<Severity, number> {
  const counts: Record<Severity, number> = {
    info: 0,
    warning: 0,
    error: 0,
    critical: 0,
  };
  for (const issue of state.integrity.issues) counts[issue.severity] += 1;
  return counts;
}

export function integrityIssuePaths(state: VaultState): string[] {
  return [...new Set(state.integrity.issues.map((issue) => issue.path))].sort();
}

export function quotaRatio(state: VaultState): number {
  const quota = state.stats.quota;
  if (quota.maxBytes <= 0) return 0;
  return Math.min(1, Math.max(0, quota.usedBytes / quota.maxBytes));
}

export function retentionIssues(state: VaultState) {
  return validateRetentionDraft(state.retentionDraft);
}

export function retentionIsValid(state: VaultState): boolean {
  return retentionIssues(state).length === 0;
}

export function canUndo(state: VaultState): boolean {
  return state.history.past.length > 0;
}

export function canRedo(state: VaultState): boolean {
  return state.history.future.length > 0;
}

export function historyDepth(state: VaultState): {
  undo: number;
  redo: number;
} {
  return { undo: state.history.past.length, redo: state.history.future.length };
}

export function nextPage(state: VaultState): number {
  return Math.min(state.page + 1, currentPage(state).pageCount);
}

export function previousPage(state: VaultState): number {
  return Math.max(1, state.page - 1);
}

export function sortFieldLabel(field: VaultSortField): string {
  return field
    .replace(/([A-Z])/g, " $1")
    .replace(/^./, (char) => char.toUpperCase());
}

export function sortOptions(): VaultSortField[] {
  return [...SORT_FIELDS];
}

export function diffStatusOptions(): DiffStatus[] {
  return [...DIFF_STATUSES];
}

export function stateSignature(state: VaultState): string {
  return [
    state.selectedId ?? "none",
    state.query,
    state.sort.field,
    state.sort.direction,
    String(state.page),
    String(state.documents.length),
    state.dialog,
    state.focusRegion,
    state.busy ?? "idle",
    state.error ?? "clean",
  ].join("|");
}

export function stateSummary(state: VaultState): string {
  const page = currentPage(state);
  const parts = [
    `${state.documents.length} documents`,
    `${page.rows.length} shown`,
    `page ${page.page}/${page.pageCount}`,
    state.dialog === "none" ? "no dialog" : `${state.dialog} dialog`,
  ];
  if (state.busy !== null) parts.push(`busy: ${state.busy}`);
  if (state.error !== null) parts.push(`error: ${state.error}`);
  return parts.join(" · ");
}

export function navigationHint(state: VaultState): string {
  if (state.focusRegion === "search") return "Type to filter, Enter to apply";
  if (state.focusRegion === "dialog") return "Escape closes the dialog";
  if (state.focusRegion === "browser") return "Arrow keys move, Enter opens";
  if (state.focusRegion === "detail")
    return "Tab moves between detail sections";
  if (state.focusRegion === "inspector")
    return "Arrow keys move between panels";
  return "Press / to search";
}

export function statusText(state: VaultState): string {
  if (state.error !== null) return state.error;
  if (state.busy !== null) return state.busy;
  if (state.notice.length > 0) return state.notice;
  if (!state.loaded) return "Waiting for vault";
  return `${state.documents.length} documents · ${state.stats.revisionCount} revisions`;
}

export function hydrateDocumentDraft(
  kind: DocumentKind,
  title: string,
  body: string,
): Pick<
  Document,
  | "id"
  | "kind"
  | "title"
  | "body"
  | "revision"
  | "checksum"
  | "size"
  | "createdTick"
  | "updatedTick"
  | "tags"
  | "tier"
  | "compression"
  | "algorithm"
> {
  const value =
    title
      .toLowerCase()
      .replace(/[^a-z0-9_-]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 64) || "untitled";
  return {
    id: { kind, value },
    kind,
    title,
    body,
    revision: 1,
    checksum: "",
    size: new TextEncoder().encode(body).length,
    createdTick: 0,
    updatedTick: 0,
    tags: normalizeTags([]),
    tier: "hot",
    compression: "none",
    algorithm: defaultAlgorithm(),
  };
}

export function isDraftComplete(
  draft: Pick<Document, "title" | "body" | "id">,
): boolean {
  return draft.title.trim().length > 0 && draft.id.value.length > 0;
}

export function normalizedDocumentDraft(
  draft: Pick<Document, "title" | "body" | "tags">,
): { title: string; body: string; tags: string[] } {
  return {
    title: draft.title.trim().slice(0, 240),
    body: draft.body.replace(/\r\n?/g, "\n"),
    tags: normalizeTags(draft.tags),
  };
}

export function documentTierPatch(tier: StorageTier): Partial<Document> {
  return isStorageTier(tier) ? { tier } : {};
}

export function documentAlgorithmPatch(
  algorithm: ChecksumAlgorithm,
): Partial<Document> {
  return isChecksumAlgorithm(algorithm) ? { algorithm } : {};
}

export function documentCompressionPatch(
  codec: CompressionCodec,
): Partial<Document> {
  return isCompressionCodec(codec) ? { compression: codec } : {};
}

export function selectedDocumentLabel(state: VaultState): string {
  const document = selectedDocument(state);
  return document === undefined
    ? "No document selected"
    : `${document.title} · r${document.revision}`;
}

export function revisionSelectionCount(state: VaultState): number {
  const chain = selectedRevisionChain(state);
  return chain?.revisions.length ?? 0;
}

export function diffFromState(state: VaultState): SnapshotDiff {
  const entries = [
    ...state.diff.added,
    ...state.diff.removed,
    ...state.diff.changed,
    ...state.diff.unchanged,
  ];
  return entries.length === 0 ? emptyDiffState() : state.diff;
}

export function emptyDiffState(): SnapshotDiff {
  return {
    ...EMPTY_DIFF,
    added: [],
    removed: [],
    changed: [],
    unchanged: [],
  };
}

export function resetDiff(state: VaultState): VaultState {
  return { ...state, diff: emptyDiffState(), revision: state.revision + 1 };
}

export function setBusyDone(state: VaultState): VaultState {
  return reduceVault(state, { type: "busy/end" });
}

export function stateErrorOrNull(state: VaultState): string | null {
  return state.error;
}

export function toggleSortField(
  state: VaultState,
  field: VaultSortField,
): VaultState {
  return reduceVault(state, { type: "sort/set", field });
}

export function applyRetentionDraft(state: VaultState): VaultState {
  if (!retentionIsValid(state))
    return reduceVault(state, {
      type: "error/set",
      message: "Invalid retention policy",
    });
  return reduceVault(state, {
    type: "notice/set",
    message: "Retention policy saved",
  });
}

export function stateFilterLabels(state: VaultState): string[] {
  const labels: string[] = [];
  for (const kind of state.filters.kinds) labels.push(`kind:${kind}`);
  for (const tier of state.filters.tiers) labels.push(`tier:${tier}`);
  for (const tag of state.filters.tags) labels.push(`tag:${tag}`);
  for (const status of state.filters.statuses) labels.push(`status:${status}`);
  if (state.query.trim().length > 0) labels.push(`query:${state.query.trim()}`);
  return labels;
}

export function clearSelection(state: VaultState): VaultState {
  return reduceVault(state, { type: "select", id: null });
}

export function selectionKey(state: VaultState): string | null {
  return state.selectedId;
}
