import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent as ReactKeyboardEvent,
} from "react";

import type { LocalVaultClient } from "./api";
import {
  ChecksumText,
  DialogFrame,
  DiffView,
  DocumentDetail,
  EmptyVault,
  FieldLabel,
  IntegrityPanel,
  JournalList,
  KeyValue,
  QuotaPanel,
  RetentionEditor,
  RevisionTimeline,
  SectionHeader,
  SnapshotList,
  TabStrip,
  Toolbar,
  ToolbarButton,
  VaultBadge,
  VaultIcon,
  browserTableAriaLabel,
  BrowserTable,
  detailTabLabels,
  panelLabel,
  viewModeLabel,
} from "./components";
import {
  diffSummaryForState,
  facetCounts,
  filteredDiff,
  currentPage,
  initialVaultState,
  integritySeverityCounts,
  quotaRatio,
  retentionIssues,
  selectedDocument,
  selectedRevisionChain,
  selectedSnapshot,
  stateSignature,
  statusText,
  visibleDocuments,
  type VaultAction,
  type VaultState,
} from "./state";
import {
  DOCUMENT_KINDS,
  INSPECTOR_PANELS,
  documentKey,
  isDocumentKind,
  isInspectorPanel,
  parseDocumentKind,
  type DetailTab,
  type Document,
  type DocumentKind,
  type InspectorPanel,
  type VaultDialog,
} from "./types";
import { checksumSummary } from "./checksum";
import { formatBytes, formatCount, formatPercent, formatTick } from "./format";

export type SurfaceViewMode = "split" | "list" | "detail";

export interface VaultSurfaceProps {
  client: LocalVaultClient;
  state: VaultState;
  dispatch: (action: VaultAction) => void;
  initialViewMode?: SurfaceViewMode;
}

export interface CreateDraft {
  title: string;
  kind: DocumentKind;
  body: string;
  tags: string;
}

export interface ShortcutRow {
  keys: string;
  action: string;
}

export interface DialogModel {
  title: string;
  description: string;
}

const SHORTCUT_ROWS: ShortcutRow[] = [
  { keys: "/", action: "Focus the search field" },
  { keys: "N", action: "Open the new document dialog" },
  { keys: "R", action: "Refresh the vault" },
  { keys: "V", action: "Verify object integrity" },
  { keys: "?", action: "Show keyboard shortcuts" },
  { keys: "Esc", action: "Close the open dialog" },
  { keys: "Ctrl+Z", action: "Undo the last state change" },
  { keys: "Ctrl+Shift+Z", action: "Redo the last undone change" },
  { keys: "↑ / ↓", action: "Move between document rows" },
  { keys: "← / →", action: "Move between inspector panels" },
];

export interface StatusSegment {
  label: string;
  value: string;
  tone: "neutral" | "accent" | "success" | "warning" | "critical";
}

export const EMPTY_CREATE_DRAFT: CreateDraft = {
  title: "",
  kind: "note",
  body: "",
  tags: "",
};

export function surfaceAriaLabel(state: VaultState): string {
  return `Vault storage surface, ${formatCount(state.documents.length)} documents, ${state.dialog === "none" ? "no dialog open" : `${state.dialog} dialog`}`;
}

export function surfaceDataAttributes(
  state: VaultState,
  viewMode: SurfaceViewMode,
): Record<string, string> {
  return {
    "data-v6-surface": "true",
    "data-v6-view": viewMode,
    "data-v6-dialog": state.dialog,
    "data-v6-focus": state.focusRegion,
    "data-v6-loaded": state.loaded ? "true" : "false",
    "data-v6-busy": state.busy === null ? "false" : "true",
    "data-v6-error": state.error === null ? "false" : "true",
  };
}

export function surfaceStatusLine(state: VaultState): string {
  const page = currentPage(state);
  return [
    statusText(state),
    `page ${page.page}/${page.pageCount}`,
    `quota ${formatPercent(state.stats.quota.usedBytes, state.stats.quota.maxBytes)}`,
    `integrity ${state.integrity.healthy ? "ok" : "issues"}`,
  ].join(" · ");
}

export function statusBarSegments(state: VaultState): StatusSegment[] {
  const counts = integritySeverityCounts(state);
  return [
    {
      label: "Documents",
      value: formatCount(state.documents.length),
      tone: "neutral",
    },
    {
      label: "Revisions",
      value: formatCount(state.stats.revisionCount),
      tone: "neutral",
    },
    {
      label: "Snapshots",
      value: formatCount(state.snapshots.length),
      tone: "neutral",
    },
    {
      label: "Quota",
      value: formatPercent(
        state.stats.quota.usedBytes,
        state.stats.quota.maxBytes,
      ),
      tone: quotaRatio(state) >= 0.9 ? "warning" : "success",
    },
    {
      label: "Issues",
      value: formatCount(state.integrity.issues.length),
      tone:
        counts.critical > 0
          ? "critical"
          : counts.error > 0
            ? "warning"
            : "success",
    },
    {
      label: "Selection",
      value: selectedDocument(state)?.title ?? "none",
      tone: "accent",
    },
  ];
}

export function dialogModel(state: VaultState): DialogModel | null {
  switch (state.dialog) {
    case "create":
      return {
        title: "New document",
        description:
          "Create a local document. A first revision is recorded on save.",
      };
    case "restore":
      return {
        title: "Restore snapshot",
        description:
          "Restoring replaces current document bodies with snapshot entries.",
      };
    case "retention":
      return {
        title: "Retention policy",
        description:
          "Pruning is advisory; these numbers guide the storage engine.",
      };
    case "verify":
      return {
        title: "Integrity verification",
        description:
          "Compare stored objects against their expected checksums and sizes.",
      };
    case "shortcuts":
      return {
        title: "Keyboard shortcuts",
        description: "Every surface action is reachable without a pointer.",
      };
    case "none":
      return null;
  }
}

export function shortcutHelpRows(): ShortcutRow[] {
  return [...SHORTCUT_ROWS];
}

export function resolveEmptyReason(
  state: VaultState,
): "empty" | "filtered" | "error" | null {
  if (state.error !== null) return "error";
  if (!state.loaded) return null;
  if (state.documents.length === 0) return "empty";
  if (visibleDocuments(state).length === 0) return "filtered";
  return null;
}

export function viewClass(mode: SurfaceViewMode): string {
  return `v6-vault__content v6-vault__content--${mode}`;
}

export function focusRegionForDialog(dialog: VaultDialog): string {
  return dialog === "none" ? "browser" : "dialog";
}

export function panelTabs(active: InspectorPanel): {
  id: string;
  label: string;
}[] {
  return INSPECTOR_PANELS.map((panel) => ({
    id: panel,
    label: panelLabel(panel),
  })).concat(active === "journal" ? [] : []);
}

export function handleSurfaceKey(
  key: string,
  state: VaultState,
  modifiers: { ctrl: boolean; shift: boolean; alt: boolean } = {
    ctrl: false,
    shift: false,
    alt: false,
  },
): string | null {
  if (key === "Escape" && state.dialog !== "none") return "dialog/close";
  if (key === "?" && state.dialog === "none") return "dialog/shortcuts";
  if (modifiers.ctrl && key.toLowerCase() === "z") {
    return modifiers.shift ? "history/redo" : "history/undo";
  }
  if (state.dialog !== "none" || modifiers.ctrl || modifiers.alt) return null;
  if (key.toLowerCase() === "n") return "dialog/create";
  if (key.toLowerCase() === "r") return "refresh";
  if (key.toLowerCase() === "v") return "verify";
  return null;
}

export function documentDraftFromForm(
  draft: CreateDraft,
  tick: number,
): Document {
  const kind = isDocumentKind(draft.kind) ? draft.kind : "note";
  const title = draft.title.trim() || "Untitled";
  const body = draft.body.replace(/\r\n?/g, "\n");
  const value =
    title
      .toLowerCase()
      .replace(/[^a-z0-9_-]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 64) || "untitled";
  const tags = draft.tags
    .split(",")
    .map((tag) => tag.trim().toLowerCase())
    .filter((tag) => tag.length > 0 && tag.length <= 64)
    .slice(0, 32);
  const summary = checksumSummary(body);
  return {
    id: { kind, value },
    kind,
    title,
    body,
    revision: 1,
    checksum: summary.hex,
    size: summary.bytes,
    createdTick: tick,
    updatedTick: tick,
    tags,
    tier: "hot",
    compression: "none",
    algorithm: "sha256",
  };
}

export function createDraftProblems(draft: CreateDraft): string[] {
  const issues: string[] = [];
  if (draft.title.trim().length === 0) issues.push("A title is required.");
  if (draft.title.length > 240) issues.push("The title is too long.");
  if (draft.body.length > 5 * 1024 * 1024)
    issues.push("The body exceeds the size limit.");
  if (!isDocumentKind(draft.kind)) issues.push("Unknown document kind.");
  return issues;
}

export function createDraftFieldOrder(): (keyof CreateDraft)[] {
  return ["title", "kind", "tags", "body"];
}

export function restoreDialogText(label: string | undefined): string {
  return label === undefined || label.length === 0
    ? "Restore the selected snapshot?"
    : `Restore “${label}”? Current document bodies will be replaced.`;
}

export function verifyDialogText(report: VaultState["integrity"]): string {
  return report.issues.length === 0
    ? `${formatCount(report.checked)} objects verified with no issues.`
    : `${formatCount(report.issues.length)} issues found across ${formatCount(report.checked)} checked objects.`;
}

export function surfaceSummary(
  state: VaultState,
  mode: SurfaceViewMode,
): string {
  const page = currentPage(state);
  return [
    surfaceAriaLabel(state),
    viewModeLabel(mode),
    `${page.start}-${page.end} of ${page.total}`,
    diffSummaryForState(state).changedCount + " diff changes",
    stateSignature(state),
  ].join(" | ");
}

export function statusToneClass(tone: StatusSegment["tone"]): string {
  return `v6-statusbar__segment--${tone}`;
}

export function inspectorPanelAvailable(
  state: VaultState,
  panel: InspectorPanel,
): boolean {
  if (!isInspectorPanel(panel)) return false;
  if (panel === "quota") return true;
  if (panel === "integrity") return true;
  if (panel === "revisions") {
    return (
      selectedRevisionChain(state) !== undefined ||
      Object.keys(state.revisionChains).length > 0
    );
  }
  return state.journal.length > 0;
}

export function nextInspectorPanel(
  state: VaultState,
  direction: 1 | -1,
): InspectorPanel {
  const available = INSPECTOR_PANELS.filter((panel) =>
    inspectorPanelAvailable(state, panel),
  );
  const index = available.indexOf(state.activePanel);
  const size = Math.max(1, available.length);
  const next = available[(index + direction + size) % size];
  return next ?? "quota";
}

export function defaultViewMode(): SurfaceViewMode {
  return "split";
}

export function createDocumentFieldLabels(): Record<keyof CreateDraft, string> {
  return {
    title: "Title",
    kind: "Kind",
    body: "Body",
    tags: "Tags",
  };
}

export function surfaceAnnouncement(state: VaultState): string {
  if (state.error !== null) return `Error: ${state.error}`;
  if (state.busy !== null) return `Working: ${state.busy}`;
  if (state.notice.length > 0) return state.notice;
  if (state.lastAction === "init") return "Vault surface ready";
  return `Last action: ${state.lastAction.replace(/\//g, " ")}`;
}

export function dialogFooterLabel(dialog: VaultDialog): string {
  switch (dialog) {
    case "create":
      return "Create document";
    case "restore":
      return "Confirm restore";
    case "retention":
      return "Save policy";
    case "verify":
      return "Run verification";
    case "shortcuts":
      return "Close";
    case "none":
      return "";
  }
}

export function documentKindOptions(): DocumentKind[] {
  return [...DOCUMENT_KINDS];
}

export function formatInspectorHeading(panel: InspectorPanel): string {
  return panelLabel(panel);
}

export function VaultSurface({
  client,
  state,
  dispatch,
  initialViewMode = "split",
}: VaultSurfaceProps) {
  const [viewMode, setViewMode] = useState<SurfaceViewMode>(initialViewMode);
  const [draft, setDraft] = useState<CreateDraft>({ ...EMPTY_CREATE_DRAFT });
  const [selectedRevision, setSelectedRevision] = useState<number | null>(null);
  const [repairing, setRepairing] = useState<string | null>(null);
  const rootRef = useRef<HTMLElement>(null);
  const mounted = useRef(false);

  useEffect(() => {
    if (mounted.current) return;
    mounted.current = true;
    dispatch({ type: "busy/start", label: "Loading vault" });
    void Promise.all([
      client.list(),
      client.snapshots(),
      client.verify(),
      client.stats(),
      client.retention(),
      client.journal(),
    ])
      .then(([documents, snapshots, integrity, stats, retention, journal]) => {
        dispatch({ type: "documents/loaded", documents });
        dispatch({ type: "snapshots/loaded", snapshots });
        dispatch({ type: "integrity/loaded", report: integrity });
        dispatch({ type: "stats/loaded", stats });
        dispatch({ type: "retention/reset", policy: retention });
        dispatch({ type: "journal/loaded", entries: journal });
        dispatch({ type: "busy/end" });
      })
      .catch((error: unknown) => {
        dispatch({
          type: "error/set",
          message: error instanceof Error ? error.message : "Vault load failed",
        });
      });
  }, [client, dispatch]);

  const facets = useMemo(() => facetCounts(state.documents), [state.documents]);
  const page = useMemo(() => currentPage(state), [state]);
  const diffEntries = useMemo(() => filteredDiff(state), [state]);
  const selected = selectedDocument(state);
  const chain = selectedRevisionChain(state);
  const snapshot = selectedSnapshot(state);
  const dialog = dialogModel(state);
  const emptyReason = resolveEmptyReason(state);
  const attributes = surfaceDataAttributes(state, viewMode);

  const loadRevisions = (id: string) => {
    dispatch({ type: "busy/start", label: "Loading revisions" });
    void client
      .revisions(id)
      .then((value) => dispatch({ type: "revisions/loaded", chain: value }))
      .catch((error: unknown) =>
        dispatch({
          type: "error/set",
          message:
            error instanceof Error ? error.message : "Revision load failed",
        }),
      )
      .finally(() => dispatch({ type: "busy/end" }));
  };

  const refresh = () => {
    dispatch({ type: "busy/start", label: "Refreshing vault" });
    void client
      .list()
      .then((documents) => {
        dispatch({ type: "documents/loaded", documents });
        dispatch({ type: "busy/end" });
        dispatch({ type: "notice/set", message: "Vault refreshed" });
      })
      .catch((error: unknown) =>
        dispatch({
          type: "error/set",
          message: error instanceof Error ? error.message : "Refresh failed",
        }),
      );
  };

  const verify = () => {
    dispatch({ type: "busy/start", label: "Verifying objects" });
    void client
      .verify()
      .then((report) => {
        dispatch({ type: "integrity/loaded", report });
        dispatch({ type: "dialog/open", dialog: "verify" });
        dispatch({ type: "busy/end" });
      })
      .catch((error: unknown) =>
        dispatch({
          type: "error/set",
          message:
            error instanceof Error ? error.message : "Verification failed",
        }),
      );
  };

  const selectDocument = (id: string) => {
    dispatch({ type: "select", id });
    dispatch({ type: "detailTab/set", tab: "overview" });
    setSelectedRevision(null);
    loadRevisions(id);
  };

  const createDocument = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const problems = createDraftProblems(draft);
    if (problems.length > 0) {
      dispatch({ type: "error/set", message: problems.join(" ") });
      return;
    }
    const document = documentDraftFromForm(
      draft,
      state.stats.documentCount + 1,
    );
    dispatch({ type: "busy/start", label: "Writing document" });
    void client
      .put(document)
      .then(() => {
        dispatch({ type: "documents/upsert", document });
        dispatch({ type: "select", id: documentKey(document.id) });
        dispatch({ type: "dialog/close" });
        setDraft({ ...EMPTY_CREATE_DRAFT });
        dispatch({ type: "notice/set", message: `${document.title} created` });
      })
      .catch((error: unknown) =>
        dispatch({
          type: "error/set",
          message: error instanceof Error ? error.message : "Write failed",
        }),
      )
      .finally(() => dispatch({ type: "busy/end" }));
  };

  const confirmRestore = () => {
    if (state.selectedSnapshotId === null) return;
    const id = state.selectedSnapshotId;
    dispatch({ type: "busy/start", label: "Restoring snapshot" });
    void client
      .restore(id)
      .then((result) => {
        dispatch({ type: "dialog/close" });
        dispatch({
          type: "notice/set",
          message: `Restored ${formatCount(result.restored)} objects`,
        });
        refresh();
      })
      .catch((error: unknown) =>
        dispatch({
          type: "error/set",
          message: error instanceof Error ? error.message : "Restore failed",
        }),
      )
      .finally(() => dispatch({ type: "busy/end" }));
  };

  const saveRetention = () => {
    dispatch({ type: "busy/start", label: "Saving retention policy" });
    void client
      .setRetention(state.retentionDraft)
      .then((policy) => {
        dispatch({ type: "retention/reset", policy });
        dispatch({ type: "dialog/close" });
        dispatch({ type: "notice/set", message: "Retention policy saved" });
      })
      .catch((error: unknown) =>
        dispatch({
          type: "error/set",
          message:
            error instanceof Error ? error.message : "Policy save failed",
        }),
      )
      .finally(() => dispatch({ type: "busy/end" }));
  };

  const loadDiff = (id: string) => {
    dispatch({ type: "snapshot/select", id });
    dispatch({ type: "busy/start", label: "Computing diff" });
    void client
      .diff(id)
      .then((diff) => dispatch({ type: "diff/loaded", diff }))
      .catch((error: unknown) =>
        dispatch({
          type: "error/set",
          message: error instanceof Error ? error.message : "Diff failed",
        }),
      )
      .finally(() => dispatch({ type: "busy/end" }));
  };

  const repair = (path: string) => {
    setRepairing(path);
    dispatch({
      type: "notice/set",
      message: `Repair queued for ${path}`,
    });
  };

  const onKeyDown = (event: ReactKeyboardEvent<HTMLElement>) => {
    const target = event.target as HTMLElement | null;
    const typing =
      target?.tagName === "INPUT" ||
      target?.tagName === "TEXTAREA" ||
      target?.tagName === "SELECT" ||
      target?.isContentEditable === true;
    if (typing) return;
    const action = handleSurfaceKey(event.key, state, {
      ctrl: event.ctrlKey || event.metaKey,
      shift: event.shiftKey,
      alt: event.altKey,
    });
    if (action === null) return;
    if (action === "refresh") {
      event.preventDefault();
      refresh();
    } else if (action === "verify") {
      event.preventDefault();
      verify();
    } else if (action === "dialog/create") {
      event.preventDefault();
      dispatch({ type: "dialog/open", dialog: "create" });
    } else if (action === "dialog/shortcuts") {
      event.preventDefault();
      dispatch({ type: "dialog/open", dialog: "shortcuts" });
    } else if (action === "dialog/close") {
      event.preventDefault();
      dispatch({ type: "dialog/close" });
    } else if (action === "history/undo" || action === "history/redo") {
      event.preventDefault();
      dispatch({ type: action });
    }
  };

  const onInspectorKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    dispatch({
      type: "panel/set",
      panel: nextInspectorPanel(state, event.key === "ArrowRight" ? 1 : -1),
    });
  };

  const dialogFooter = () => {
    if (state.dialog === "none") return null;
    if (state.dialog === "create") {
      return (
        <>
          <button
            type="button"
            className="v6-button v6-button--ghost"
            onClick={() => dispatch({ type: "dialog/close" })}
          >
            Cancel
          </button>
          <button
            type="submit"
            form="v6-create-form"
            className="v6-button v6-button--primary"
          >
            {dialogFooterLabel(state.dialog)}
          </button>
        </>
      );
    }
    if (state.dialog === "restore") {
      return (
        <>
          <button
            type="button"
            className="v6-button v6-button--ghost"
            onClick={() => dispatch({ type: "dialog/close" })}
          >
            Cancel
          </button>
          <button
            type="button"
            className="v6-button v6-button--primary"
            disabled={state.selectedSnapshotId === null}
            onClick={confirmRestore}
          >
            {dialogFooterLabel(state.dialog)}
          </button>
        </>
      );
    }
    if (state.dialog === "retention") {
      return (
        <>
          <button
            type="button"
            className="v6-button v6-button--ghost"
            onClick={() => dispatch({ type: "dialog/close" })}
          >
            Cancel
          </button>
          <button
            type="button"
            className="v6-button v6-button--primary"
            disabled={retentionIssues(state).length > 0}
            onClick={saveRetention}
          >
            {dialogFooterLabel(state.dialog)}
          </button>
        </>
      );
    }
    if (state.dialog === "verify") {
      return (
        <button
          type="button"
          className="v6-button v6-button--primary"
          onClick={() => dispatch({ type: "dialog/close" })}
        >
          Done
        </button>
      );
    }
    return (
      <button
        type="button"
        className="v6-button v6-button--primary"
        onClick={() => dispatch({ type: "dialog/close" })}
      >
        {dialogFooterLabel(state.dialog)}
      </button>
    );
  };

  return (
    <section
      className="v6-vault"
      ref={rootRef}
      aria-label={surfaceAriaLabel(state)}
      onKeyDown={onKeyDown}
      {...attributes}
    >
      <a className="v6-sr-only v6-skip" href="#v6-vault-browser">
        Skip to document browser
      </a>
      <header className="v6-vault__header">
        <div className="v6-vault__brand">
          <VaultIcon glyph="▣" label="Vault" />
          <div>
            <h1 className="v6-vault__title">Vault Storage</h1>
            <p className="v6-vault__subtitle">Local-first evidence archive</p>
          </div>
        </div>
        <div className="v6-vault__header-meta">
          <VaultBadge tone="accent">v6</VaultBadge>
          <VaultBadge tone={state.integrity.healthy ? "success" : "critical"}>
            {state.integrity.healthy ? "Verified" : "Issues"}
          </VaultBadge>
          <span className="v6-vault__request">
            {client.lastRequestId() ?? "no requests"}
          </span>
        </div>
      </header>

      <Toolbar
        query={state.query}
        filters={state.filters}
        facets={facets}
        sort={state.sort}
        viewMode={viewMode}
        busy={state.busy !== null}
        onQueryChange={(value) => dispatch({ type: "query", value })}
        onToggleKind={(kind) => dispatch({ type: "filters/toggleKind", kind })}
        onToggleTier={(tier) => dispatch({ type: "filters/toggleTier", tier })}
        onToggleTag={(tag) => dispatch({ type: "filters/toggleTag", tag })}
        onSortChange={(field) => dispatch({ type: "sort/set", field })}
        onViewModeChange={setViewMode}
        onNew={() => dispatch({ type: "dialog/open", dialog: "create" })}
        onRefresh={refresh}
        onClearFilters={() => dispatch({ type: "filters/clear" })}
      />

      {state.error === null ? null : (
        <div className="v6-vault__error" role="alert">
          <VaultBadge tone="critical">Error</VaultBadge>
          <span>{state.error}</span>
          <ToolbarButton
            label="Dismiss"
            onClick={() => dispatch({ type: "error/clear" })}
          />
        </div>
      )}

      <div className={viewClass(viewMode)}>
        <div className="v6-vault__browser-pane" id="v6-vault-browser">
          <SectionHeader
            title="Documents"
            count={page.total}
            id="v6-vault-browser-title"
          />
          {emptyReason === null ? (
            <BrowserTable
              documents={page.rows}
              selectedId={state.selectedId}
              hoveredId={state.hoveredId}
              sort={state.sort}
              page={page.page}
              pageCount={page.pageCount}
              perPage={state.perPage}
              total={page.total}
              loading={state.busy !== null}
              onSort={(field) => dispatch({ type: "sort/set", field })}
              onSelect={selectDocument}
              onHover={(id) => dispatch({ type: "hover", id })}
              onOpen={selectDocument}
              onPage={(value) => dispatch({ type: "page/set", page: value })}
              onPerPage={(value) =>
                dispatch({ type: "perPage/set", perPage: value })
              }
            />
          ) : (
            <EmptyVault
              reason={emptyReason}
              message={state.error ?? undefined}
              onNew={() => dispatch({ type: "dialog/open", dialog: "create" })}
              onClear={() => dispatch({ type: "filters/clear" })}
            />
          )}
          {diffEntries.length === 0 ? null : (
            <div className="v6-vault__diff-slot">
              <SectionHeader
                title="Snapshot comparison"
                count={diffEntries.length}
              />
              <DiffView
                diff={state.diff}
                statuses={state.filters.statuses}
                query={state.query}
                onToggleStatus={(status) =>
                  dispatch({ type: "filters/toggleStatus", status })
                }
                onQueryChange={(value) => dispatch({ type: "query", value })}
              />
            </div>
          )}
        </div>

        <div className="v6-vault__detail-pane">
          <DocumentDetail
            document={selected}
            chain={chain}
            issues={state.integrity.issues}
            tab={state.detailTab}
            onTabChange={(tab: DetailTab) =>
              dispatch({ type: "detailTab/set", tab })
            }
            onTagClick={(tag) => dispatch({ type: "filters/toggleTag", tag })}
            onEdit={() => dispatch({ type: "dialog/open", dialog: "create" })}
            onDelete={(id) => {
              dispatch({ type: "documents/delete", id });
              dispatch({
                type: "notice/set",
                message: "Document removed from view",
              });
            }}
            onSelectRevision={setSelectedRevision}
            selectedRevision={selectedRevision}
          />
          {selectedRevision === null || chain === undefined ? null : (
            <div className="v6-vault__revision-focus">
              <SectionHeader title="Revision focus" count={1} />
              <RevisionTimeline
                chain={chain}
                selectedNumber={selectedRevision}
                onSelect={setSelectedRevision}
                compact
              />
            </div>
          )}
        </div>

        <aside
          className="v6-vault__inspector"
          aria-label="Vault inspector"
          onKeyDown={onInspectorKeyDown}
        >
          <TabStrip
            tabs={INSPECTOR_PANELS.map((panel) => ({
              id: panel,
              label: formatInspectorHeading(panel),
            }))}
            active={state.activePanel}
            onChange={(value) =>
              dispatch({
                type: "panel/set",
                panel: isInspectorPanel(value) ? value : "quota",
              })
            }
            label="Inspector panels"
          />
          <div
            className="v6-vault__panel"
            role="tabpanel"
            id={`panel-${state.activePanel}`}
            aria-labelledby={`tab-${state.activePanel}`}
            tabIndex={0}
          >
            {state.activePanel === "quota" ? (
              <QuotaPanel
                stats={state.stats}
                policy={state.retentionDraft}
                onEditPolicy={() =>
                  dispatch({ type: "dialog/open", dialog: "retention" })
                }
              />
            ) : null}
            {state.activePanel === "integrity" ? (
              <IntegrityPanel
                report={state.integrity}
                busy={state.busy !== null}
                onVerify={verify}
                onRepair={repair}
              />
            ) : null}
            {state.activePanel === "revisions" ? (
              chain === undefined ? (
                <EmptyVault
                  reason="filtered"
                  message="Select a document to see its revision chain."
                  onClear={() => dispatch({ type: "select", id: null })}
                />
              ) : (
                <RevisionTimeline
                  chain={chain}
                  selectedNumber={selectedRevision}
                  onSelect={setSelectedRevision}
                />
              )
            ) : null}
            {state.activePanel === "journal" ? (
              <JournalList
                entries={state.journal}
                onSelect={(entry) =>
                  dispatch({
                    type: "notice/set",
                    message: `Journal ${entry.sequence}: ${entry.action}`,
                  })
                }
              />
            ) : null}
          </div>
          <div className="v6-vault__snapshots">
            <SnapshotList
              snapshots={state.snapshots}
              selectedId={state.selectedSnapshotId}
              busy={state.busy !== null}
              onSelect={(id) => dispatch({ type: "snapshot/select", id })}
              onRestore={(id) => {
                dispatch({ type: "snapshot/select", id });
                dispatch({ type: "dialog/open", dialog: "restore" });
              }}
              onDiff={loadDiff}
            />
          </div>
        </aside>
      </div>

      <div className="v6-vault__statusbar" role="status" aria-live="polite">
        {statusBarSegments(state).map((segment) => (
          <div
            key={segment.label}
            className={`v6-statusbar__segment ${statusToneClass(segment.tone)}`}
          >
            <span className="v6-statusbar__label">{segment.label}</span>
            <span className="v6-statusbar__value">{segment.value}</span>
          </div>
        ))}
        <span className="v6-statusbar__line">{surfaceStatusLine(state)}</span>
      </div>

      <div
        className="v6-vault__announcer"
        aria-live="assertive"
        aria-atomic="true"
      >
        {surfaceAnnouncement(state)}
      </div>

      {state.busy === null ? null : (
        <div className="v6-vault__busy" role="status" aria-label={state.busy}>
          <span className="v6-vault__spinner" aria-hidden="true" />
          {state.busy}
        </div>
      )}

      {dialog === null ? null : (
        <DialogFrame
          id="v6-vault-dialog"
          title={dialog.title}
          description={dialog.description}
          onClose={() => dispatch({ type: "dialog/close" })}
          footer={dialogFooter()}
        >
          {state.dialog === "create" ? (
            <form
              id="v6-create-form"
              className="v6-create"
              onSubmit={createDocument}
            >
              {createDraftFieldOrder().map((field) => {
                const labels = createDocumentFieldLabels();
                if (field === "body") {
                  return (
                    <div key={field} className="v6-create__field">
                      <FieldLabel htmlFor="v6-create-body">
                        {labels.body}
                      </FieldLabel>
                      <textarea
                        id="v6-create-body"
                        className="v6-textarea"
                        rows={8}
                        value={draft.body}
                        onChange={(event) =>
                          setDraft({ ...draft, body: event.target.value })
                        }
                      />
                      <p className="v6-create__hint">
                        {formatBytes(
                          new TextEncoder().encode(draft.body).length,
                          { binary: true },
                        )}
                      </p>
                    </div>
                  );
                }
                if (field === "kind") {
                  return (
                    <div key={field} className="v6-create__field">
                      <FieldLabel htmlFor="v6-create-kind">
                        {labels.kind}
                      </FieldLabel>
                      <select
                        id="v6-create-kind"
                        className="v6-select"
                        value={draft.kind}
                        onChange={(event) =>
                          setDraft({
                            ...draft,
                            kind: parseDocumentKind(event.target.value),
                          })
                        }
                      >
                        {documentKindOptions().map((kind) => (
                          <option key={kind} value={kind}>
                            {kind}
                          </option>
                        ))}
                      </select>
                    </div>
                  );
                }
                return (
                  <div key={field} className="v6-create__field">
                    <FieldLabel htmlFor={`v6-create-${field}`}>
                      {labels[field]}
                    </FieldLabel>
                    <input
                      id={`v6-create-${field}`}
                      className="v6-input"
                      value={draft[field]}
                      onChange={(event) =>
                        setDraft({ ...draft, [field]: event.target.value })
                      }
                    />
                  </div>
                );
              })}
              {createDraftProblems(draft).map((problem) => (
                <p key={problem} className="v6-create__problem" role="alert">
                  {problem}
                </p>
              ))}
            </form>
          ) : null}
          {state.dialog === "restore" ? (
            <div className="v6-restore">
              <p>{restoreDialogText(snapshot?.label)}</p>
              {snapshot === undefined ? null : (
                <dl className="v6-restore__meta">
                  <KeyValue label="Snapshot" value={snapshot.id} mono />
                  <KeyValue
                    label="Entries"
                    value={formatCount(snapshot.entries.length)}
                  />
                  <KeyValue
                    label="Size"
                    value={formatBytes(snapshot.size, { binary: true })}
                  />
                  <KeyValue
                    label="Created"
                    value={formatTick(snapshot.createdTick)}
                  />
                  <KeyValue
                    label="Checksum"
                    value={
                      <ChecksumText value={snapshot.checksum} compact={false} />
                    }
                    mono
                  />
                </dl>
              )}
            </div>
          ) : null}
          {state.dialog === "retention" ? (
            <RetentionEditor
              draft={state.retentionDraft}
              issues={retentionIssues(state)}
              onChange={(patch) => dispatch({ type: "retention/edit", patch })}
              onSave={saveRetention}
              onCancel={() => dispatch({ type: "dialog/close" })}
            />
          ) : null}
          {state.dialog === "verify" ? (
            <div className="v6-verify">
              <VaultBadge
                tone={state.integrity.healthy ? "success" : "critical"}
              >
                {state.integrity.healthy ? "Passed" : "Failed"}
              </VaultBadge>
              <p>{verifyDialogText(state.integrity)}</p>
              <IntegrityPanel
                report={state.integrity}
                onVerify={verify}
                onRepair={repair}
              />
            </div>
          ) : null}
          {state.dialog === "shortcuts" ? (
            <dl className="v6-shortcuts">
              {shortcutHelpRows().map((row) => (
                <div key={row.keys} className="v6-shortcuts__row">
                  <dt>
                    <kbd className="v6-kbd">{row.keys}</kbd>
                  </dt>
                  <dd>{row.action}</dd>
                </div>
              ))}
            </dl>
          ) : null}
        </DialogFrame>
      )}

      {repairing === null ? null : (
        <div className="v6-vault__repair-note" role="status">
          Last repair target: {repairing}
        </div>
      )}
      <p className="v6-sr-only">{surfaceSummary(state, viewMode)}</p>
      <p className="v6-sr-only">
        {browserTableAriaLabel(page.total, page.page)}
      </p>
      <p className="v6-sr-only">
        {detailTabLabels()
          .map((tab) => tab.label)
          .join(", ")}
      </p>
    </section>
  );
}

export function initialSurfaceState(): VaultState {
  return initialVaultState();
}
