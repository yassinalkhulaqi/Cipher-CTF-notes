import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
} from "react";

import {
  formatBytes,
  formatCount,
  formatPercent,
  shortChecksum,
} from "./format";
import {
  diffLineParts,
  diffSeverity,
  filterDiff,
  flattenDiff,
  sizeDelta,
  sortDiff,
} from "./diff";
import {
  ALGORITHM_META,
  CODEC_META,
  DIFF_STATUSES,
  DOCUMENT_KINDS,
  INSPECTOR_PANELS,
  KIND_META,
  SEVERITY_META,
  SEVERITIES,
  SNAPSHOT_KIND_META,
  SNAPSHOT_KINDS,
  STORAGE_TIERS,
  TIER_META,
  cloneRevision,
  documentKey,
  isSeverity,
  kindGlyph,
  revisionChainHead,
  severityRank,
  snapshotPriority,
  type ChecksumAlgorithm,
  type CompressionCodec,
  type DetailTab,
  type DiffEntry,
  type DiffStatus,
  type Document,
  type DocumentKind,
  type IntegrityIssue,
  type IntegrityReport,
  type JournalEntry,
  type RetentionDraftIssue,
  type RetentionPolicy,
  type Revision,
  type RevisionChain,
  type Severity,
  type Snapshot,
  type SnapshotDiff,
  type SnapshotKind,
  type StorageTier,
  type StoreStats,
} from "./types";
import {
  DEFAULT_SORT,
  sortDocuments,
  type FacetCounts,
  type VaultFilters,
  type VaultSort,
} from "./state";

export interface BrowserColumn {
  key: "title" | "kind" | "tier" | "revision" | "size" | "updated" | "checksum";
  label: string;
  width: number;
  sortField:
    | "title"
    | "kind"
    | "tier"
    | "revision"
    | "size"
    | "updatedTick"
    | "checksum"
    | null;
  align: "start" | "end";
}

export interface BrowserTableProps {
  documents: Document[];
  selectedId: string | null;
  hoveredId: string | null;
  sort: VaultSort;
  page?: number;
  pageCount?: number;
  perPage?: number;
  total?: number;
  loading?: boolean;
  onSort: (field: NonNullable<BrowserColumn["sortField"]>) => void;
  onSelect: (id: string) => void;
  onHover: (id: string | null) => void;
  onOpen: (id: string) => void;
  onPage?: (page: number) => void;
  onPerPage?: (perPage: number) => void;
}

export interface DocumentDetailProps {
  document: Document | undefined;
  chain: RevisionChain | undefined;
  issues: IntegrityIssue[];
  tab: DetailTab;
  onTabChange: (tab: DetailTab) => void;
  onTagClick: (tag: string) => void;
  onEdit: (id: string) => void;
  onDelete: (id: string) => void;
  onSelectRevision?: (revision: number) => void;
  selectedRevision?: number | null;
}

export interface RevisionTimelineProps {
  chain: RevisionChain | undefined;
  selectedNumber?: number | null;
  onSelect?: (number: number) => void;
  compact?: boolean;
}

export interface SnapshotListProps {
  snapshots: Snapshot[];
  selectedId: string | null;
  busy?: boolean;
  onSelect: (id: string) => void;
  onRestore: (id: string) => void;
  onDiff: (id: string) => void;
}

export interface DiffViewProps {
  diff: SnapshotDiff;
  statuses: DiffStatus[];
  query?: string;
  onToggleStatus: (status: DiffStatus) => void;
  onQueryChange?: (value: string) => void;
  onSelect?: (entry: DiffEntry) => void;
  maxRows?: number;
}

export interface IntegrityPanelProps {
  report: IntegrityReport;
  busy?: boolean;
  onVerify: () => void;
  onRepair?: (path: string) => void;
}

export interface QuotaPanelProps {
  stats: StoreStats;
  policy: RetentionPolicy;
  onEditPolicy: () => void;
}

export interface RetentionEditorProps {
  draft: RetentionPolicy;
  issues: RetentionDraftIssue[];
  onChange: (patch: Partial<RetentionPolicy>) => void;
  onSave: () => void;
  onCancel: () => void;
}

export interface EmptyVaultProps {
  reason: "empty" | "filtered" | "error";
  message?: string;
  onNew?: () => void;
  onClear?: () => void;
}

export interface ToolbarProps {
  query: string;
  filters: VaultFilters;
  facets: FacetCounts;
  sort: VaultSort;
  viewMode: "split" | "list" | "detail";
  busy?: boolean;
  onQueryChange: (value: string) => void;
  onToggleKind: (kind: DocumentKind) => void;
  onToggleTier: (tier: StorageTier) => void;
  onToggleTag: (tag: string) => void;
  onSortChange: (field: VaultSort["field"]) => void;
  onViewModeChange: (mode: "split" | "list" | "detail") => void;
  onNew: () => void;
  onRefresh: () => void;
  onClearFilters: () => void;
}

export interface JournalListProps {
  entries: JournalEntry[];
  limit?: number;
  onSelect?: (entry: JournalEntry) => void;
}

export interface VaultBadgeTone {
  tone: Severity | "neutral" | "accent" | "success";
}

export const BROWSER_COLUMNS: BrowserColumn[] = [
  {
    key: "title",
    label: "Title",
    width: 34,
    sortField: "title",
    align: "start",
  },
  { key: "kind", label: "Kind", width: 12, sortField: "kind", align: "start" },
  { key: "tier", label: "Tier", width: 10, sortField: "tier", align: "start" },
  {
    key: "revision",
    label: "Rev",
    width: 8,
    sortField: "revision",
    align: "end",
  },
  { key: "size", label: "Size", width: 10, sortField: "size", align: "end" },
  {
    key: "updated",
    label: "Touched",
    width: 12,
    sortField: "updatedTick",
    align: "end",
  },
  {
    key: "checksum",
    label: "Checksum",
    width: 14,
    sortField: "checksum",
    align: "start",
  },
];

export const DETAIL_TAB_LABELS: Record<DetailTab, string> = {
  overview: "Overview",
  body: "Body",
  history: "History",
  integrity: "Integrity",
};

export const DIFF_STATUS_LABELS: Record<DiffStatus, string> = {
  added: "Added",
  removed: "Removed",
  changed: "Changed",
  unchanged: "Unchanged",
};

export const VIEW_MODE_LABELS: Record<ToolbarProps["viewMode"], string> = {
  split: "Split view",
  list: "List only",
  detail: "Detail only",
};

function badgeClass(tone: VaultBadgeTone["tone"]): string {
  return `v6-badge v6-badge--${tone}`;
}

export function VaultBadge({
  tone,
  children,
  title,
}: VaultBadgeTone & { children: ReactNode; title?: string }) {
  return (
    <span className={badgeClass(tone)} title={title} data-v6-tone={tone}>
      {children}
    </span>
  );
}

export function VaultIcon({ glyph, label }: { glyph: string; label: string }) {
  return (
    <span className="v6-icon" aria-hidden="true" data-label={label}>
      {glyph}
    </span>
  );
}

export function ToolbarButton({
  label,
  onClick,
  disabled = false,
  active = false,
  icon,
  shortcut,
  tone = "neutral",
}: {
  label: string;
  onClick: () => void;
  disabled?: boolean;
  active?: boolean;
  icon?: string;
  shortcut?: string;
  tone?: VaultBadgeTone["tone"];
}) {
  return (
    <button
      type="button"
      className="v6-button"
      onClick={onClick}
      disabled={disabled}
      aria-pressed={active}
      data-v6-tone={tone}
      title={shortcut === undefined ? label : `${label} (${shortcut})`}
    >
      {icon === undefined ? null : <VaultIcon glyph={icon} label={label} />}
      <span className="v6-button__label">{label}</span>
      {shortcut === undefined ? null : <kbd className="v6-kbd">{shortcut}</kbd>}
    </button>
  );
}

export function FieldLabel({
  htmlFor,
  children,
}: {
  htmlFor: string;
  children: ReactNode;
}) {
  return (
    <label className="v6-field__label" htmlFor={htmlFor}>
      {children}
    </label>
  );
}

export function KeyValue({
  label,
  value,
  mono = false,
  id,
}: {
  label: string;
  value: ReactNode;
  mono?: boolean;
  id?: string;
}) {
  return (
    <div className="v6-keyvalue" id={id}>
      <dt className="v6-keyvalue__key">{label}</dt>
      <dd
        className={`v6-keyvalue__value${mono ? " v6-keyvalue__value--mono" : ""}`}
      >
        {value}
      </dd>
    </div>
  );
}

export function SectionHeader({
  title,
  count,
  id,
  action,
}: {
  title: string;
  count?: number;
  id?: string;
  action?: ReactNode;
}) {
  return (
    <div className="v6-section-header">
      <h3 className="v6-section-header__title" id={id}>
        {title}
      </h3>
      {count === undefined ? null : (
        <VaultBadge tone="neutral">{formatCount(count)}</VaultBadge>
      )}
      {action ?? null}
    </div>
  );
}

export function ProgressBar({
  value,
  max,
  label,
  tone = "accent",
}: {
  value: number;
  max: number;
  label: string;
  tone?: VaultBadgeTone["tone"];
}) {
  const ratio = max > 0 ? Math.min(1, Math.max(0, value / max)) : 0;
  return (
    <div
      className="v6-progress"
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={Math.max(1, max)}
      aria-valuenow={Math.round(ratio * 100)}
      aria-valuetext={formatPercent(value, max)}
      data-v6-tone={tone}
    >
      <div className="v6-progress__fill" style={{ width: `${ratio * 100}%` }} />
    </div>
  );
}

export function ChecksumText({
  value,
  compact = true,
  algorithm,
}: {
  value: string;
  compact?: boolean;
  algorithm?: ChecksumAlgorithm;
}) {
  const text = compact ? shortChecksum(value, 12, 6) : value;
  const title =
    algorithm === undefined
      ? value
      : `${ALGORITHM_META[algorithm].label} ${value}`;
  return (
    <code className="v6-checksum" title={title}>
      {text}
    </code>
  );
}

export function InlineNotice({
  tone,
  children,
  live = false,
}: {
  tone: VaultBadgeTone["tone"];
  children: ReactNode;
  live?: boolean;
}) {
  return (
    <div
      className={`v6-notice v6-notice--${tone}`}
      role={
        tone === "critical" || tone === "error"
          ? "alert"
          : live
            ? "status"
            : undefined
      }
      data-v6-tone={tone}
    >
      {children}
    </div>
  );
}

export function DialogFrame({
  title,
  description,
  onClose,
  children,
  footer,
  id,
}: {
  title: string;
  description?: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  id: string;
}) {
  const dialogRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const first = dialogRef.current?.querySelector<HTMLElement>(
      "input, select, textarea, button",
    );
    first?.focus();
  }, []);
  const onKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Escape") {
      event.stopPropagation();
      onClose();
    }
    if (event.key === "Tab") {
      const focusable = dialogRef.current?.querySelectorAll<HTMLElement>(
        'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
      );
      if (focusable === undefined || focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
  };
  return (
    <div className="v6-dialog-backdrop" onMouseDown={onClose}>
      <div
        className="v6-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={`${id}-title`}
        aria-describedby={
          description === undefined ? undefined : `${id}-description`
        }
        ref={dialogRef}
        onKeyDown={onKeyDown}
        onMouseDown={(event) => event.stopPropagation()}
      >
        <div className="v6-dialog__header">
          <h2 className="v6-dialog__title" id={`${id}-title`}>
            {title}
          </h2>
          <button
            type="button"
            className="v6-dialog__close"
            onClick={onClose}
            aria-label="Close dialog"
          >
            ×
          </button>
        </div>
        {description === undefined ? null : (
          <p className="v6-dialog__description" id={`${id}-description`}>
            {description}
          </p>
        )}
        <div className="v6-dialog__body">{children}</div>
        {footer === undefined ? null : (
          <div className="v6-dialog__footer">{footer}</div>
        )}
      </div>
    </div>
  );
}

export function TabStrip({
  tabs,
  active,
  onChange,
  label,
}: {
  tabs: { id: string; label: string; count?: number }[];
  active: string;
  onChange: (id: string) => void;
  label: string;
}) {
  const onKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const index = tabs.findIndex((tab) => tab.id === active);
    const delta = event.key === "ArrowRight" ? 1 : -1;
    const next = tabs[(index + delta + tabs.length) % tabs.length];
    if (next !== undefined) onChange(next.id);
  };
  return (
    <div
      className="v6-tabs"
      role="tablist"
      aria-label={label}
      onKeyDown={onKeyDown}
    >
      {tabs.map((tab) => (
        <button
          key={tab.id}
          type="button"
          role="tab"
          className="v6-tabs__tab"
          id={`tab-${tab.id}`}
          aria-selected={tab.id === active}
          aria-controls={`panel-${tab.id}`}
          tabIndex={tab.id === active ? 0 : -1}
          onClick={() => onChange(tab.id)}
        >
          {tab.label}
          {tab.count === undefined ? null : (
            <span className="v6-tabs__count">{formatCount(tab.count)}</span>
          )}
        </button>
      ))}
    </div>
  );
}

export function EmptyState({
  title,
  message,
  actionLabel,
  onAction,
  glyph = "◇",
}: {
  title: string;
  message: string;
  actionLabel?: string;
  onAction?: () => void;
  glyph?: string;
}) {
  return (
    <div className="v6-empty">
      <div className="v6-empty__glyph" aria-hidden="true">
        {glyph}
      </div>
      <h3 className="v6-empty__title">{title}</h3>
      <p className="v6-empty__message">{message}</p>
      {actionLabel === undefined || onAction === undefined ? null : (
        <button
          type="button"
          className="v6-button v6-button--primary"
          onClick={onAction}
        >
          {actionLabel}
        </button>
      )}
    </div>
  );
}

export function browserTableColumns(): BrowserColumn[] {
  return BROWSER_COLUMNS.map((column) => ({ ...column }));
}

export function browserTableAriaLabel(total: number, page: number): string {
  return `Vault documents, ${formatCount(total)} records, page ${page}`;
}

export function documentRowLabel(document: Document, index: number): string {
  return `${document.title}, ${KIND_META[document.kind].label}, revision ${document.revision}, row ${index + 1}`;
}

export function cellText(
  document: Document,
  column: BrowserColumn["key"],
): string {
  switch (column) {
    case "title":
      return document.title;
    case "kind":
      return KIND_META[document.kind].label;
    case "tier":
      return TIER_META[document.tier].label;
    case "revision":
      return `r${document.revision}`;
    case "size":
      return formatBytes(document.size, { binary: true });
    case "updated":
      return `tick ${formatCount(document.updatedTick)}`;
    case "checksum":
      return shortChecksum(document.checksum, 10, 0);
  }
}

export function sortIndicator(
  field: BrowserColumn["sortField"],
  sort: VaultSort,
): string {
  if (field === null || field !== sort.field) return "";
  return sort.direction === "asc" ? "▲" : "▼";
}

export function pageButtonLabels(page: number, pageCount: number): string[] {
  const labels: string[] = [];
  const start = Math.max(1, Math.min(page - 1, pageCount - 2));
  const end = Math.min(pageCount, start + 2);
  for (let index = start; index <= end; index += 1) {
    labels.push(index === page ? `Page ${index}, current` : `Page ${index}`);
  }
  return labels;
}

export function BrowserTable({
  documents,
  selectedId,
  hoveredId,
  sort,
  page = 1,
  pageCount = 1,
  perPage = 25,
  total = 0,
  loading = false,
  onSort,
  onSelect,
  onHover,
  onOpen,
  onPage,
  onPerPage,
}: BrowserTableProps) {
  const tableRef = useRef<HTMLTableElement>(null);
  const columns = useMemo(() => browserTableColumns(), []);
  const moveFocus = (delta: number) => {
    const rows =
      tableRef.current?.querySelectorAll<HTMLElement>("[data-v6-row]");
    if (rows === undefined || rows.length === 0) return;
    const current = [...rows].findIndex(
      (row) => row === document.activeElement,
    );
    const next = Math.min(Math.max(0, current + delta), rows.length - 1);
    rows[next]?.focus();
  };
  const onKeyDown = (event: ReactKeyboardEvent<HTMLTableElement>) => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      moveFocus(1);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      moveFocus(-1);
    } else if (event.key === "Home") {
      event.preventDefault();
      tableRef.current?.querySelector<HTMLElement>("[data-v6-row]")?.focus();
    } else if (event.key === "End") {
      const rows =
        tableRef.current?.querySelectorAll<HTMLElement>("[data-v6-row]");
      rows?.[rows.length - 1]?.focus();
    }
  };
  return (
    <section className="v6-browser" aria-label="Document browser">
      <div className="v6-browser__scroll v6-scroll">
        <table
          className="v6-table"
          ref={tableRef}
          aria-label={browserTableAriaLabel(total, page)}
          aria-busy={loading}
          onKeyDown={onKeyDown}
        >
          <caption className="v6-sr-only">
            Vault documents. Use arrow keys to move between rows and Enter to
            open.
          </caption>
          <thead className="v6-table__head">
            <tr>
              {columns.map((column) => (
                <th
                  key={column.key}
                  scope="col"
                  className="v6-table__th"
                  style={{ width: `${column.width}%` }}
                  aria-sort={
                    column.sortField === sort.field
                      ? sort.direction === "asc"
                        ? "ascending"
                        : "descending"
                      : "none"
                  }
                >
                  {column.sortField === null ? (
                    column.label
                  ) : (
                    <button
                      type="button"
                      className="v6-table__sort"
                      onClick={() =>
                        onSort(
                          column.sortField as NonNullable<
                            BrowserColumn["sortField"]
                          >,
                        )
                      }
                    >
                      {column.label}
                      <span className="v6-table__sort-glyph" aria-hidden="true">
                        {sortIndicator(column.sortField, sort)}
                      </span>
                    </button>
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="v6-table__body">
            {documents.map((entry, index) => {
              const key = documentKey(entry.id);
              return (
                <tr
                  key={key}
                  className="v6-table__row"
                  data-v6-row="true"
                  data-v6-selected={key === selectedId}
                  data-v6-hovered={key === hoveredId}
                  tabIndex={0}
                  aria-label={documentRowLabel(entry, index)}
                  aria-selected={key === selectedId}
                  onFocus={() => onHover(key)}
                  onBlur={() => onHover(null)}
                  onClick={() => onSelect(key)}
                  onDoubleClick={() => onOpen(key)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      onOpen(key);
                    }
                  }}
                >
                  {columns.map((column) => (
                    <td
                      key={column.key}
                      className={`v6-table__cell v6-table__cell--${column.align}`}
                    >
                      {column.key === "kind" ? (
                        <VaultBadge tone="neutral">
                          <VaultIcon
                            glyph={kindGlyph(entry.kind)}
                            label={entry.kind}
                          />
                          {cellText(entry, column.key)}
                        </VaultBadge>
                      ) : column.key === "tier" ? (
                        <VaultBadge
                          tone={
                            TIER_META[entry.tier].cold ? "warning" : "success"
                          }
                        >
                          {cellText(entry, column.key)}
                        </VaultBadge>
                      ) : column.key === "checksum" ? (
                        <ChecksumText
                          value={entry.checksum}
                          algorithm={entry.algorithm}
                        />
                      ) : (
                        cellText(entry, column.key)
                      )}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
        {loading ? (
          <div className="v6-browser__loading" role="status">
            Loading vault documents…
          </div>
        ) : null}
      </div>
      <div className="v6-browser__footer">
        <label className="v6-browser__perpage">
          Rows
          <select
            className="v6-select"
            value={perPage}
            aria-label="Rows per page"
            onChange={(event) => onPerPage?.(Number(event.target.value))}
          >
            {[10, 25, 50, 100].map((size) => (
              <option key={size} value={size}>
                {size}
              </option>
            ))}
          </select>
        </label>
        <div className="v6-browser__pager" aria-label="Pagination">
          <button
            type="button"
            className="v6-button v6-button--ghost"
            disabled={page <= 1}
            onClick={() => onPage?.(page - 1)}
            aria-label="Previous page"
          >
            ‹
          </button>
          {pageButtonLabels(page, Math.max(1, pageCount)).map((label) => {
            const value = Number(label.replace(/\D+/g, ""));
            return (
              <button
                key={label}
                type="button"
                className="v6-button v6-button--ghost"
                aria-label={label}
                aria-current={label.includes("current") ? "page" : undefined}
                onClick={() => onPage?.(value)}
              >
                {value}
              </button>
            );
          })}
          <button
            type="button"
            className="v6-button v6-button--ghost"
            disabled={page >= pageCount}
            onClick={() => onPage?.(page + 1)}
            aria-label="Next page"
          >
            ›
          </button>
        </div>
      </div>
    </section>
  );
}

export function detailTabLabels(): { id: string; label: string }[] {
  return (Object.keys(DETAIL_TAB_LABELS) as DetailTab[]).map((id) => ({
    id,
    label: DETAIL_TAB_LABELS[id],
  }));
}

export function detailHeading(document: Document | undefined): string {
  return document === undefined ? "No document selected" : document.title;
}

export function integrityForDocument(
  issues: IntegrityIssue[],
  key: string,
): IntegrityIssue[] {
  return issues.filter(
    (issue) => issue.path === key || issue.path.endsWith(`/${key}`),
  );
}

export function tagListLabel(tags: string[]): string {
  return tags.length === 0 ? "No tags" : `Tags: ${tags.join(", ")}`;
}

export function DocumentDetail({
  document,
  chain,
  issues,
  tab,
  onTabChange,
  onTagClick,
  onEdit,
  onDelete,
  onSelectRevision,
  selectedRevision = null,
}: DocumentDetailProps) {
  if (document === undefined) {
    return (
      <section
        className="v6-detail v6-detail--empty"
        aria-label="Document detail"
      >
        <EmptyState
          title="Nothing selected"
          message="Select a document in the browser to inspect its metadata, body, and history."
          glyph="▤"
        />
      </section>
    );
  }
  const key = documentKey(document.id);
  const relatedIssues = integrityForDocument(issues, key);
  const head = chain === undefined ? null : revisionChainHead(chain);
  const tabs = detailTabLabels().map((item) => ({
    ...item,
    count:
      item.id === "history"
        ? chain?.revisions.length
        : item.id === "integrity"
          ? relatedIssues.length
          : undefined,
  }));
  return (
    <section className="v6-detail" aria-label="Document detail">
      <header className="v6-detail__header">
        <div className="v6-detail__title-row">
          <VaultIcon
            glyph={kindGlyph(document.kind)}
            label={KIND_META[document.kind].label}
          />
          <h2 className="v6-detail__title">{document.title}</h2>
          <VaultBadge tone="accent">r{document.revision}</VaultBadge>
        </div>
        <p className="v6-detail__subtitle">{key}</p>
        <div className="v6-detail__actions">
          <ToolbarButton label="Edit" icon="✎" onClick={() => onEdit(key)} />
          <ToolbarButton
            label="Delete"
            icon="⌫"
            tone="critical"
            onClick={() => onDelete(key)}
          />
        </div>
      </header>
      <TabStrip
        tabs={tabs}
        active={tab}
        onChange={(value) => onTabChange(value as DetailTab)}
        label="Document detail sections"
      />
      <div
        className="v6-detail__body"
        role="tabpanel"
        id={`panel-${tab}`}
        aria-labelledby={`tab-${tab}`}
      >
        {tab === "overview" ? (
          <dl className="v6-detail__grid">
            <KeyValue label="Kind" value={KIND_META[document.kind].label} />
            <KeyValue
              label="Storage tier"
              value={TIER_META[document.tier].label}
            />
            <KeyValue
              label="Compression"
              value={CODEC_META[document.compression].label}
            />
            <KeyValue
              label="Algorithm"
              value={ALGORITHM_META[document.algorithm].label}
            />
            <KeyValue
              label="Size"
              value={formatBytes(document.size, { binary: true })}
            />
            <KeyValue
              label="Created"
              value={`tick ${formatCount(document.createdTick)}`}
            />
            <KeyValue
              label="Updated"
              value={`tick ${formatCount(document.updatedTick)}`}
            />
            <KeyValue
              label="Head"
              value={
                head === null || head === undefined ? "none" : `r${head.number}`
              }
            />
            <KeyValue
              label="Checksum"
              value={<ChecksumText value={document.checksum} compact={false} />}
              mono
            />
            <KeyValue
              label="Tags"
              value={
                <div
                  className="v6-tag-list"
                  aria-label={tagListLabel(document.tags)}
                >
                  {document.tags.map((tag) => (
                    <button
                      key={tag}
                      type="button"
                      className="v6-tag"
                      onClick={() => onTagClick(tag)}
                      aria-label={`Filter by tag ${tag}`}
                    >
                      #{tag}
                    </button>
                  ))}
                </div>
              }
            />
            {document.note === undefined ? null : (
              <KeyValue label="Note" value={document.note} />
            )}
          </dl>
        ) : null}
        {tab === "body" ? (
          <pre className="v6-detail__body-text" tabIndex={0}>
            {document.body.length === 0 ? "(empty document)" : document.body}
          </pre>
        ) : null}
        {tab === "history" ? (
          <RevisionTimeline
            chain={chain}
            selectedNumber={selectedRevision}
            onSelect={onSelectRevision}
          />
        ) : null}
        {tab === "integrity" ? (
          <div className="v6-detail__integrity">
            {relatedIssues.length === 0 ? (
              <InlineNotice tone="success">
                No issues recorded for this document.
              </InlineNotice>
            ) : (
              <ul className="v6-issue-list">
                {relatedIssues.map((issue) => (
                  <li key={`${issue.code}:${issue.path}`} className="v6-issue">
                    <VaultBadge tone={issue.severity}>{issue.code}</VaultBadge>
                    <span>{issue.detail}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        ) : null}
      </div>
    </section>
  );
}

export function revisionNodeLabel(
  revision: Revision,
  head: number | null,
): string {
  return `Revision ${revision.number}${revision.number === head ? ", head" : ""}, ${formatBytes(revision.size, { binary: true })}, ${revision.note === "" ? "no note" : revision.note}`;
}

export function timelineSummary(chain: RevisionChain | undefined): string {
  if (chain === undefined) return "No revision history";
  const head = revisionChainHead(chain);
  return `${formatCount(chain.revisions.length)} revisions, head ${head === undefined ? "none" : `r${head.number}`}`;
}

export function revisionOrder(chain: RevisionChain | undefined): number[] {
  if (chain === undefined) return [];
  return chain.revisions
    .map((item) => item.number)
    .sort((left, right) => right - left);
}

export function RevisionTimeline({
  chain,
  selectedNumber = null,
  onSelect,
  compact = false,
}: RevisionTimelineProps) {
  const numbers = revisionOrder(chain);
  if (chain === undefined || numbers.length === 0) {
    return (
      <div className="v6-timeline v6-timeline--empty">
        <EmptyState
          title="No revisions yet"
          message="Saving a document creates its first revision in the chain."
          glyph="◷"
        />
      </div>
    );
  }
  return (
    <div className={`v6-timeline${compact ? " v6-timeline--compact" : ""}`}>
      <SectionHeader title="Revision timeline" count={chain.revisions.length} />
      <p className="v6-timeline__summary">{timelineSummary(chain)}</p>
      <ol className="v6-timeline__list">
        {numbers.map((number, index) => {
          const revision = chain.revisions.find(
            (item) => item.number === number,
          );
          if (revision === undefined) return null;
          const copy = cloneRevision(revision);
          return (
            <li
              key={copy.number}
              className="v6-timeline__node"
              data-v6-selected={copy.number === selectedNumber}
              data-v6-head={copy.number === chain.head}
            >
              <button
                type="button"
                className="v6-timeline__button"
                aria-label={revisionNodeLabel(copy, chain.head)}
                aria-current={
                  copy.number === selectedNumber ? "true" : undefined
                }
                onClick={() => onSelect?.(copy.number)}
              >
                <span className="v6-timeline__marker" aria-hidden="true">
                  {copy.number === chain.head ? "◆" : "○"}
                </span>
                <span className="v6-timeline__number">r{copy.number}</span>
                <span className="v6-timeline__note">
                  {copy.note === "" ? "No note" : copy.note}
                </span>
                <span className="v6-timeline__meta">
                  {formatBytes(copy.size, { binary: true })} · tick{" "}
                  {copy.createdTick}
                </span>
                <ChecksumText value={copy.checksum} algorithm="sha256" />
              </button>
              {index === numbers.length - 1 ? null : (
                <span className="v6-timeline__connector" aria-hidden="true" />
              )}
            </li>
          );
        })}
      </ol>
    </div>
  );
}

export function snapshotRowLabel(snapshot: Snapshot): string {
  return `${SNAPSHOT_KIND_META[snapshot.kind].label} snapshot ${snapshot.label}, ${formatCount(snapshot.entries.length)} entries, tick ${snapshot.createdTick}`;
}

export function snapshotCountLabel(snapshots: Snapshot[]): string {
  const manual = snapshots.filter((item) => item.kind === "manual").length;
  const system = snapshots.length - manual;
  return `${formatCount(manual)} manual, ${formatCount(system)} system`;
}

export function sortSnapshots(snapshots: Snapshot[]): Snapshot[] {
  return [...snapshots].sort((left, right) => {
    const priority = snapshotPriority(right.kind) - snapshotPriority(left.kind);
    return priority || right.createdTick - left.createdTick;
  });
}

export function SnapshotList({
  snapshots,
  selectedId,
  busy = false,
  onSelect,
  onRestore,
  onDiff,
}: SnapshotListProps) {
  const ordered = useMemo(() => sortSnapshots(snapshots), [snapshots]);
  if (snapshots.length === 0) {
    return (
      <div className="v6-snapshots v6-snapshots--empty">
        <EmptyState
          title="No snapshots"
          message="Create a snapshot before a risky restore to keep a recovery point."
          glyph="▣"
        />
      </div>
    );
  }
  return (
    <section className="v6-snapshots" aria-label="Snapshots">
      <SectionHeader
        title="Snapshots"
        count={snapshots.length}
        action={
          <span className="v6-snapshots__summary">
            {snapshotCountLabel(snapshots)}
          </span>
        }
      />
      <ul className="v6-snapshots__list">
        {ordered.map((snapshot) => (
          <li key={snapshot.id} className="v6-snapshots__item">
            <button
              type="button"
              className="v6-snapshots__select"
              aria-label={snapshotRowLabel(snapshot)}
              aria-pressed={snapshot.id === selectedId}
              data-v6-selected={snapshot.id === selectedId}
              onClick={() => onSelect(snapshot.id)}
            >
              <VaultBadge
                tone={snapshot.kind === "manual" ? "accent" : "neutral"}
              >
                {SNAPSHOT_KIND_META[snapshot.kind].label}
              </VaultBadge>
              <span className="v6-snapshots__label">{snapshot.label}</span>
              <span className="v6-snapshots__meta">
                {formatCount(snapshot.entries.length)} entries ·{" "}
                {formatBytes(snapshot.size, { binary: true })}
              </span>
              <ChecksumText value={snapshot.checksum} />
            </button>
            <div className="v6-snapshots__actions">
              <button
                type="button"
                className="v6-button v6-button--ghost"
                disabled={busy}
                onClick={() => onDiff(snapshot.id)}
              >
                Compare
              </button>
              <button
                type="button"
                className="v6-button v6-button--ghost"
                disabled={busy}
                onClick={() => onRestore(snapshot.id)}
              >
                Restore
              </button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function statusTone(status: DiffStatus): VaultBadgeTone["tone"] {
  switch (status) {
    case "added":
      return "success";
    case "removed":
      return "critical";
    case "changed":
      return "warning";
    case "unchanged":
      return "neutral";
  }
}

export function diffGroupLabel(
  status: DiffStatus,
  entries: DiffEntry[],
): string {
  return `${DIFF_STATUS_LABELS[status]} (${formatCount(entries.length)})`;
}

export function diffRowAria(entry: DiffEntry, index: number): string {
  return `${DIFF_STATUS_LABELS[entry.status]} ${entry.path}, ${diffSeverity(entry)}, row ${index + 1}`;
}

export function diffViewSummary(entries: DiffEntry[]): string {
  const counts = {
    added: 0,
    removed: 0,
    changed: 0,
    unchanged: 0,
  } as Record<DiffStatus, number>;
  for (const entry of entries) counts[entry.status] += 1;
  return DIFF_STATUSES.map(
    (status) => `${DIFF_STATUS_LABELS[status]}: ${counts[status]}`,
  ).join(" · ");
}

export function DiffView({
  diff,
  statuses,
  query = "",
  onToggleStatus,
  onQueryChange,
  onSelect,
  maxRows = 100,
}: DiffViewProps) {
  const entries = useMemo(() => flattenDiff(diff), [diff]);
  const visible = useMemo(() => {
    const status = statuses.length === 1 ? statuses[0] : undefined;
    const filtered = filterDiff(entries, { query, status });
    return sortDiff(filtered, "path", "asc").slice(0, Math.max(0, maxRows));
  }, [entries, query, statuses, maxRows]);
  const [focusedPath, setFocusedPath] = useState<string | null>(null);
  return (
    <section className="v6-diff" aria-label="Snapshot differences">
      <div className="v6-diff__toolbar">
        <div
          className="v6-diff__statuses"
          role="group"
          aria-label="Difference status filters"
        >
          {DIFF_STATUSES.map((status) => {
            const count = entries.filter(
              (entry) => entry.status === status,
            ).length;
            return (
              <button
                key={status}
                type="button"
                className="v6-diff__status"
                aria-pressed={statuses.includes(status)}
                onClick={() => onToggleStatus(status)}
              >
                <VaultBadge tone={statusTone(status)}>
                  {DIFF_STATUS_LABELS[status]}
                </VaultBadge>
                <span className="v6-diff__status-count">
                  {formatCount(count)}
                </span>
              </button>
            );
          })}
        </div>
        <input
          className="v6-input v6-diff__query"
          type="search"
          value={query}
          placeholder="Filter paths…"
          aria-label="Filter differences by path"
          onChange={(event) => onQueryChange?.(event.target.value)}
        />
      </div>
      <p className="v6-diff__summary" role="status">
        {diffViewSummary(entries)}
      </p>
      <div className="v6-diff__scroll v6-scroll" tabIndex={0}>
        <table className="v6-diff__table">
          <caption className="v6-sr-only">Snapshot entry differences</caption>
          <thead>
            <tr>
              <th scope="col">Status</th>
              <th scope="col">Path</th>
              <th scope="col">Before</th>
              <th scope="col">After</th>
              <th scope="col">Delta</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((entry, index) => {
              const parts = diffLineParts(entry);
              return (
                <tr
                  key={`${entry.status}:${entry.path}`}
                  className="v6-diff__row"
                  data-v6-status={entry.status}
                  data-v6-focused={entry.path === focusedPath}
                  aria-label={diffRowAria(entry, index)}
                  tabIndex={0}
                  onFocus={() => setFocusedPath(entry.path)}
                  onClick={() => onSelect?.(entry)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      onSelect?.(entry);
                    }
                  }}
                >
                  <td>
                    <VaultBadge tone={statusTone(entry.status)}>
                      {parts.marker}
                    </VaultBadge>
                  </td>
                  <td className="v6-diff__path">{entry.path}</td>
                  <td className="v6-diff__checksum">{parts.beforeText}</td>
                  <td className="v6-diff__checksum">{parts.afterText}</td>
                  <td className="v6-diff__delta">
                    {entry.status === "changed" ? sizeDelta(entry) : "—"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {visible.length === 0 ? (
          <EmptyState
            title="No matching differences"
            message="Try clearing the path filter or selecting more status groups."
            glyph="≈"
          />
        ) : null}
      </div>
    </section>
  );
}

export function integrityPanelSummary(report: IntegrityReport): string {
  const counts = {
    info: 0,
    warning: 0,
    error: 0,
    critical: 0,
  } as Record<Severity, number>;
  for (const issue of report.issues) counts[issue.severity] += 1;
  return `${formatCount(report.checked)} checked · ${formatCount(report.issues.length)} issues · ${formatCount(report.repaired.length)} repaired`;
}

export function issueAriaLabel(issue: IntegrityIssue): string {
  return `${SEVERITY_META[issue.severity].label}: ${issue.code} at ${issue.path}. ${issue.detail}`;
}

export function issueTone(severity: Severity): VaultBadgeTone["tone"] {
  return isSeverity(severity) ? severity : "critical";
}

export function groupIssues(
  report: IntegrityReport,
): Map<Severity, IntegrityIssue[]> {
  const groups = new Map<Severity, IntegrityIssue[]>();
  for (const severity of SEVERITIES) groups.set(severity, []);
  for (const issue of report.issues) groups.get(issue.severity)?.push(issue);
  return new Map(
    [...groups.entries()].sort(
      ([left], [right]) => severityRank(right) - severityRank(left),
    ),
  );
}

export function IntegrityPanel({
  report,
  busy = false,
  onVerify,
  onRepair,
}: IntegrityPanelProps) {
  const groups = useMemo(() => groupIssues(report), [report]);
  return (
    <section className="v6-integrity" aria-label="Integrity report">
      <SectionHeader
        title="Integrity"
        count={report.issues.length}
        action={
          <button
            type="button"
            className="v6-button v6-button--ghost"
            disabled={busy}
            onClick={onVerify}
          >
            {busy ? "Checking…" : "Verify"}
          </button>
        }
      />
      <div className="v6-integrity__summary" role="status">
        <VaultBadge tone={report.healthy ? "success" : "critical"}>
          {report.healthy ? "Healthy" : "Needs attention"}
        </VaultBadge>
        <span>{integrityPanelSummary(report)}</span>
      </div>
      <ProgressBar
        value={Math.max(0, report.checked - report.issues.length)}
        max={Math.max(1, report.checked)}
        label="Objects passing integrity verification"
        tone={report.healthy ? "success" : "critical"}
      />
      <div className="v6-integrity__groups">
        {[...groups.entries()].map(([severity, issues]) =>
          issues.length === 0 ? null : (
            <div key={severity} className="v6-integrity__group">
              <h4 className="v6-integrity__group-title">
                {SEVERITY_META[severity].label}
                <span className="v6-integrity__group-count">
                  {formatCount(issues.length)}
                </span>
              </h4>
              <ul className="v6-issue-list">
                {issues.map((issue) => (
                  <li
                    key={`${issue.code}:${issue.path}:${issue.detail}`}
                    className="v6-issue"
                    aria-label={issueAriaLabel(issue)}
                    data-v6-severity={issue.severity}
                  >
                    <span className="v6-issue__glyph" aria-hidden="true">
                      {SEVERITY_META[issue.severity].glyph}
                    </span>
                    <VaultBadge tone={issueTone(issue.severity)}>
                      {issue.code}
                    </VaultBadge>
                    <span className="v6-issue__path">{issue.path}</span>
                    <span className="v6-issue__detail">{issue.detail}</span>
                    {onRepair === undefined ? null : (
                      <button
                        type="button"
                        className="v6-button v6-button--ghost"
                        onClick={() => onRepair(issue.path)}
                        aria-label={`Repair ${issue.path}`}
                      >
                        Repair
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ),
        )}
      </div>
      {report.repaired.length === 0 ? null : (
        <div className="v6-integrity__repaired">
          <SectionHeader title="Repaired" count={report.repaired.length} />
          <ul className="v6-integrity__repaired-list">
            {report.repaired.map((path) => (
              <li key={path} className="v6-integrity__repaired-item">
                <ChecksumText value={path} compact={false} />
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

export function quotaTone(stats: StoreStats): VaultBadgeTone["tone"] {
  const quota = stats.quota;
  if (quota.maxBytes <= 0) return "critical";
  const ratio = quota.usedBytes / quota.maxBytes;
  if (ratio >= 0.95) return "critical";
  if (ratio >= 0.8) return "warning";
  return "success";
}

export function tierBarValue(stats: StoreStats, tier: StorageTier): number {
  return stats.tierBytes?.[tier] ?? 0;
}

export function quotaPanelSummary(stats: StoreStats): string {
  return `${formatBytes(stats.quota.usedBytes, { binary: true })} of ${formatBytes(stats.quota.maxBytes, { binary: true })} · ${formatCount(stats.quota.documentCount)} documents`;
}

export function QuotaPanel({ stats, policy, onEditPolicy }: QuotaPanelProps) {
  const total = Math.max(1, stats.quota.maxBytes);
  return (
    <section className="v6-quota" aria-label="Storage quota">
      <SectionHeader
        title="Storage quota"
        action={
          <button
            type="button"
            className="v6-button v6-button--ghost"
            onClick={onEditPolicy}
          >
            Edit policy
          </button>
        }
      />
      <div className="v6-quota__headline">
        <VaultBadge tone={quotaTone(stats)}>
          {formatPercent(stats.quota.usedBytes, stats.quota.maxBytes)} used
        </VaultBadge>
        <span>{quotaPanelSummary(stats)}</span>
      </div>
      <ProgressBar
        value={stats.quota.usedBytes}
        max={total}
        label="Vault quota usage"
        tone={quotaTone(stats)}
      />
      <div className="v6-quota__stats">
        <KeyValue label="Documents" value={formatCount(stats.documentCount)} />
        <KeyValue label="Revisions" value={formatCount(stats.revisionCount)} />
        <KeyValue label="Snapshots" value={formatCount(stats.snapshotCount)} />
        <KeyValue
          label="Journal"
          value={formatCount(stats.journalCount ?? 0)}
        />
        <KeyValue
          label="Policy limit"
          value={formatBytes(policy.maxBytes, { binary: true })}
        />
        <KeyValue
          label="Revision cap"
          value={formatCount(policy.maxRevisions)}
        />
      </div>
      <div className="v6-quota__tiers">
        <h4 className="v6-quota__tiers-title">Bytes by tier</h4>
        {STORAGE_TIERS.map((tier) => {
          const bytes = tierBarValue(stats, tier);
          return (
            <div key={tier} className="v6-quota__tier">
              <span className="v6-quota__tier-label">
                {TIER_META[tier].label}
              </span>
              <ProgressBar
                value={bytes}
                max={total}
                label={`${TIER_META[tier].label} bytes`}
                tone={TIER_META[tier].cold ? "warning" : "accent"}
              />
              <span className="v6-quota__tier-value">
                {formatBytes(bytes, { binary: true })}
              </span>
            </div>
          );
        })}
      </div>
    </section>
  );
}

export const RETENTION_FIELDS: {
  key: keyof RetentionPolicy;
  label: string;
  step: number;
  help: string;
}[] = [
  {
    key: "maxRevisions",
    label: "Revisions to keep",
    step: 1,
    help: "Older revisions beyond this count become prune candidates.",
  },
  {
    key: "maxSnapshotAgeTicks",
    label: "Snapshot age limit",
    step: 10,
    help: "Snapshots older than this many ticks may be pruned.",
  },
  {
    key: "keepSnapshots",
    label: "Snapshots to keep",
    step: 1,
    help: "Manual snapshots are kept first up to this count.",
  },
  {
    key: "maxBytes",
    label: "Quota ceiling",
    step: 1024,
    help: "Writes above this ceiling are rejected with a quota error.",
  },
];

export function retentionHelperText(field: keyof RetentionPolicy): string {
  return RETENTION_FIELDS.find((item) => item.key === field)?.help ?? "";
}

export function retentionFormSummary(
  draft: RetentionPolicy,
  issues: RetentionDraftIssue[],
): string {
  return issues.length === 0
    ? `Valid policy · ${draft.maxRevisions} revisions · ${draft.keepSnapshots} snapshots`
    : `${formatCount(issues.length)} policy problems`;
}

export function RetentionEditor({
  draft,
  issues,
  onChange,
  onSave,
  onCancel,
}: RetentionEditorProps) {
  const problemFor = (field: keyof RetentionPolicy) =>
    issues.find((issue) => issue.field === field);
  return (
    <form
      className="v6-retention"
      onSubmit={(event) => {
        event.preventDefault();
        if (issues.length === 0) onSave();
      }}
    >
      <p className="v6-retention__summary" role="status">
        {retentionFormSummary(draft, issues)}
      </p>
      {RETENTION_FIELDS.map((field) => {
        const problem = problemFor(field.key);
        const id = `retention-${field.key}`;
        return (
          <div key={field.key} className="v6-retention__field">
            <FieldLabel htmlFor={id}>{field.label}</FieldLabel>
            <input
              id={id}
              className="v6-input"
              type="number"
              min={0}
              step={field.step}
              value={draft[field.key]}
              aria-invalid={problem === undefined ? false : true}
              aria-describedby={`${id}-help`}
              onChange={(event) =>
                onChange({
                  [field.key]: Number(event.target.value),
                } as Partial<RetentionPolicy>)
              }
            />
            <p className="v6-retention__help" id={`${id}-help`}>
              {problem === undefined ? field.help : problem.message}
            </p>
          </div>
        );
      })}
      <div className="v6-retention__actions">
        <button
          type="button"
          className="v6-button v6-button--ghost"
          onClick={onCancel}
        >
          Cancel
        </button>
        <button
          type="submit"
          className="v6-button v6-button--primary"
          disabled={issues.length > 0}
        >
          Save policy
        </button>
      </div>
    </form>
  );
}

export function emptyVaultMessage(
  reason: EmptyVaultProps["reason"],
  message?: string,
): { title: string; detail: string; glyph: string } {
  if (message !== undefined && message.length > 0) {
    return { title: "Vault unavailable", detail: message, glyph: "!" };
  }
  if (reason === "filtered") {
    return {
      title: "No matching documents",
      detail:
        "Clear the active filters or change the search query to see more records.",
      glyph: "⌕",
    };
  }
  if (reason === "error") {
    return {
      title: "Could not load the vault",
      detail: "Check that the vault path is writable, then retry the load.",
      glyph: "!",
    };
  }
  return {
    title: "The vault is empty",
    detail:
      "Create a document or import a bundle to start building your local archive.",
    glyph: "◇",
  };
}

export function EmptyVault({
  reason,
  message,
  onNew,
  onClear,
}: EmptyVaultProps) {
  const model = emptyVaultMessage(reason, message);
  return (
    <div className="v6-empty-vault" role="status">
      <EmptyState
        title={model.title}
        message={model.detail}
        glyph={model.glyph}
        actionLabel={
          reason === "filtered"
            ? "Clear filters"
            : reason === "empty"
              ? "New document"
              : undefined
        }
        onAction={reason === "filtered" ? onClear : onNew}
      />
    </div>
  );
}

export function toolbarSummary(
  query: string,
  filters: VaultFilters,
  viewMode: ToolbarProps["viewMode"],
): string {
  const pieces = [
    query.length > 0 ? `search “${query}”` : "no search",
    `${filters.kinds.length + filters.tiers.length + filters.tags.length} filters`,
    VIEW_MODE_LABELS[viewMode],
  ];
  return pieces.join(" · ");
}

export function viewModeLabel(mode: ToolbarProps["viewMode"]): string {
  return VIEW_MODE_LABELS[mode];
}

export function filterChipLabel(
  kind: "kind" | "tier" | "tag",
  value: string,
): string {
  return `${kind}: ${value}`;
}

export function Toolbar({
  query,
  filters,
  facets,
  sort,
  viewMode,
  busy = false,
  onQueryChange,
  onToggleKind,
  onToggleTier,
  onToggleTag,
  onSortChange,
  onViewModeChange,
  onNew,
  onRefresh,
  onClearFilters,
}: ToolbarProps) {
  const searchRef = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey)
        return;
      const target = event.target as HTMLElement | null;
      if (
        target?.tagName === "INPUT" ||
        target?.tagName === "TEXTAREA" ||
        target?.isContentEditable === true
      ) {
        return;
      }
      event.preventDefault();
      searchRef.current?.focus();
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);
  const activeKinds = filters.kinds;
  const activeTiers = filters.tiers;
  const activeTags = filters.tags;
  return (
    <section className="v6-toolbar" aria-label="Vault toolbar">
      <div className="v6-toolbar__main">
        <div className="v6-toolbar__search">
          <VaultIcon glyph="⌕" label="Search" />
          <input
            ref={searchRef}
            className="v6-input"
            type="search"
            value={query}
            placeholder="Search title, body, tags…"
            aria-label="Search vault documents"
            onChange={(event) => onQueryChange(event.target.value)}
          />
          <kbd className="v6-kbd">/</kbd>
        </div>
        <label className="v6-toolbar__sort">
          <span>Sort</span>
          <select
            className="v6-select"
            value={sort.field}
            aria-label="Sort documents"
            onChange={(event) =>
              onSortChange(event.target.value as VaultSort["field"])
            }
          >
            {[
              "title",
              "kind",
              "tier",
              "revision",
              "size",
              "updatedTick",
              "checksum",
            ].map((field) => (
              <option key={field} value={field}>
                {field}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="v6-button v6-button--ghost"
            aria-label={`Sort direction ${sort.direction}`}
            onClick={() => onSortChange(sort.field)}
          >
            {sort.direction === "asc" ? "↑" : "↓"}
          </button>
        </label>
        <div className="v6-toolbar__view" role="group" aria-label="View mode">
          {(["split", "list", "detail"] as const).map((mode) => (
            <button
              key={mode}
              type="button"
              className="v6-button v6-button--ghost"
              aria-pressed={mode === viewMode}
              onClick={() => onViewModeChange(mode)}
            >
              {VIEW_MODE_LABELS[mode]}
            </button>
          ))}
        </div>
        <div className="v6-toolbar__actions">
          <ToolbarButton label="New" icon="+" shortcut="N" onClick={onNew} />
          <ToolbarButton
            label="Refresh"
            icon="↻"
            onClick={onRefresh}
            disabled={busy}
          />
          <ToolbarButton label="Clear" icon="×" onClick={onClearFilters} />
        </div>
      </div>
      <div className="v6-toolbar__filters" aria-label="Active filters">
        {DOCUMENT_KINDS.map((kind) => (
          <button
            key={kind}
            type="button"
            className="v6-chip"
            aria-pressed={activeKinds.includes(kind)}
            title={`${formatCount(facets.kinds[kind])} documents`}
            onClick={() => onToggleKind(kind)}
          >
            {KIND_META[kind].label}
            <span className="v6-chip__count">{facets.kinds[kind]}</span>
          </button>
        ))}
        {STORAGE_TIERS.map((tier) => (
          <button
            key={tier}
            type="button"
            className="v6-chip"
            aria-pressed={activeTiers.includes(tier)}
            title={`${formatCount(facets.tiers[tier])} documents`}
            onClick={() => onToggleTier(tier)}
          >
            {TIER_META[tier].label}
            <span className="v6-chip__count">{facets.tiers[tier]}</span>
          </button>
        ))}
        {[...facets.tags.entries()].map(([tag, count]) => (
          <button
            key={tag}
            type="button"
            className="v6-chip v6-chip--tag"
            aria-label={filterChipLabel("tag", tag)}
            aria-pressed={activeTags.includes(tag)}
            onClick={() => onToggleTag(tag)}
          >
            #{tag}
            <span className="v6-chip__count">{count}</span>
          </button>
        ))}
      </div>
      <p className="v6-toolbar__summary" role="status">
        {toolbarSummary(query, filters, viewMode)}
      </p>
    </section>
  );
}

export function journalSummary(entries: JournalEntry[]): string {
  if (entries.length === 0) return "No journal entries";
  const actions = [...new Set(entries.map((entry) => entry.action))].sort();
  return `${formatCount(entries.length)} entries · ${actions.join(", ")}`;
}

export function journalRowLabel(entry: JournalEntry): string {
  return `Sequence ${entry.sequence}, ${entry.action}, ${entry.path}, tick ${entry.tick}`;
}

export function JournalList({
  entries,
  limit = 12,
  onSelect,
}: JournalListProps) {
  const rows = entries.slice(-limit).reverse();
  if (rows.length === 0) {
    return (
      <div className="v6-journal v6-journal--empty">
        <EmptyState
          title="No journal activity"
          message="Writes and restores appear here."
          glyph="≡"
        />
      </div>
    );
  }
  return (
    <section className="v6-journal" aria-label="Vault journal">
      <SectionHeader title="Journal" count={entries.length} />
      <p className="v6-journal__summary">{journalSummary(entries)}</p>
      <ol className="v6-journal__list">
        {rows.map((entry) => (
          <li key={entry.sequence} className="v6-journal__item">
            <button
              type="button"
              className="v6-journal__row"
              aria-label={journalRowLabel(entry)}
              onClick={() => onSelect?.(entry)}
            >
              <span className="v6-journal__sequence">#{entry.sequence}</span>
              <VaultBadge tone="neutral">{entry.action}</VaultBadge>
              <span className="v6-journal__path">{entry.path}</span>
              <ChecksumText value={entry.checksum} />
            </button>
          </li>
        ))}
      </ol>
    </section>
  );
}

export function panelLabel(panel: string): string {
  return INSPECTOR_PANELS.includes(panel as (typeof INSPECTOR_PANELS)[number])
    ? panel.replace(/^./, (char) => char.toUpperCase())
    : "Inspector";
}

export function compressionLabel(codec: CompressionCodec): string {
  return CODEC_META[codec].label;
}

export function algorithmChecksumLabel(
  algorithm: ChecksumAlgorithm,
  checksum: string,
): string {
  return `${ALGORITHM_META[algorithm].label}: ${shortChecksum(checksum, 16, 4)}`;
}

export function snapshotKinds(): SnapshotKind[] {
  return [...SNAPSHOT_KINDS];
}

export function severityOrder(): Severity[] {
  return [...SEVERITIES].sort(
    (left, right) => severityRank(right) - severityRank(left),
  );
}

export function defaultBrowserSort(): VaultSort {
  return { ...DEFAULT_SORT };
}

export function documentsForBrowser(
  documents: Document[],
  sort: VaultSort,
): Document[] {
  return sortDocuments(documents, sort);
}

export function facetSummary(facets: FacetCounts): string {
  return `${formatCount(facets.total)} documents · ${formatCount(facets.tags.size)} tags`;
}
