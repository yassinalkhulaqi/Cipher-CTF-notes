/** Shared types for the v5 workbench surface. */

export type DockSide = "left" | "right" | "bottom" | "center";
export type PanelKind =
  | "nav"
  | "editor"
  | "findings"
  | "evidence"
  | "graph"
  | "inspector"
  | "activity"
  | "settings"
  | "custom";

export type ActivitySeverity = "info" | "success" | "warning" | "error";
export type FilterOp = "contains" | "equals" | "starts" | "gt" | "lt" | "neq";
export type SortDirection = "asc" | "desc";
export type GridKind = "text" | "number" | "date" | "boolean";
export type TextAlign = "start" | "center" | "end";

export interface PanelSpec {
  id: string;
  kind: PanelKind;
  title: string;
  side: DockSide;
  order: number;
  minWidth: number;
  minHeight: number;
  closable: boolean;
  pinned: boolean;
  icon: string;
}

export interface TabSpec {
  id: string;
  title: string;
  panel: string;
  resource: string;
  icon: string;
  dirty: boolean;
}

export interface DockLayout {
  left: string[];
  center: string[];
  right: string[];
  bottom: string[];
  leftWidth: number;
  rightWidth: number;
  bottomHeight: number;
  activeCenter: string;
}

export interface GridColumn {
  key: string;
  title: string;
  kind: GridKind;
  width: number;
  align: TextAlign;
  sortable: boolean;
  filterable: boolean;
}

export interface FilterSpec {
  column: string;
  op: FilterOp;
  value: string;
}

export interface SortSpec {
  column: string;
  direction: SortDirection;
}

export interface GridQuery {
  sort?: SortSpec;
  filters: FilterSpec[];
  groupBy?: string;
  page: number;
  perPage: number;
  search: string;
}

export interface GridRow {
  key: string;
  cells: Record<string, string>;
}

export interface GridPage {
  rows: GridRow[];
  total: number;
  page: number;
  perPage: number;
  start: number;
  end: number;
  groups: { label: string; count: number }[];
  pageCount: number;
}

export interface ActivityEntry {
  sequence: number;
  kind: string;
  actor: string;
  summary: string;
  target: string;
  severity: ActivitySeverity;
  tags: string[];
}

export interface ActivityCursor {
  sequence: number;
  limit: number;
  severity?: ActivitySeverity;
}

export interface InspectorField {
  label: string;
  value: string;
  group: string;
  kind: GridKind;
  sensitive: boolean;
}

export interface WorkspaceSnapshot {
  name: string;
  layout: DockLayout;
  tabs: TabSpec[];
  activityCount: number;
  checksum: string;
}

export interface ApiEnvelope<T> {
  data: T;
  meta: { requestId: string; version: string; etag: string };
}

export interface ApiFailure {
  error: { code: string; message: string; details: string[] };
  meta: { requestId: string; version: string; etag: string };
}

export interface WorkbenchState {
  layout: DockLayout;
  tabs: TabSpec[];
  activity: ActivityEntry[];
  inspector: InspectorField[];
  focusMode: boolean;
  selectedRow: string | null;
  revealSensitive: boolean;
  revision: number;
}

export type WorkbenchAction =
  | { type: "layout"; layout: DockLayout }
  | { type: "resize"; side: DockSide; size: number }
  | { type: "toggle-panel"; id: string; side?: DockSide }
  | { type: "activate"; id: string }
  | { type: "tabs"; tabs: TabSpec[] }
  | { type: "close-tab"; id: string }
  | { type: "clean-tab"; id: string }
  | { type: "activity"; entries: ActivityEntry[] }
  | { type: "inspector"; fields: InspectorField[] }
  | { type: "focus"; enabled: boolean }
  | { type: "select-row"; key: string | null }
  | { type: "reveal"; enabled: boolean };

export const EMPTY_LAYOUT: DockLayout = {
  left: ["nav.files"],
  center: ["workbench.editor"],
  right: ["inspector.root"],
  bottom: ["activity.feed"],
  leftWidth: 248,
  rightWidth: 296,
  bottomHeight: 176,
  activeCenter: "workbench.editor",
};

export const EMPTY_WORKBENCH_STATE: WorkbenchState = {
  layout: EMPTY_LAYOUT,
  tabs: [],
  activity: [],
  inspector: [],
  focusMode: false,
  selectedRow: null,
  revealSensitive: false,
  revision: 0,
};

export const SEVERITY_RANK: Record<ActivitySeverity, number> = {
  info: 0,
  success: 1,
  warning: 2,
  error: 3,
};

export const PANEL_GLYPHS: Record<PanelKind, string> = {
  nav: "≡",
  editor: "✎",
  findings: "◆",
  evidence: "⬡",
  graph: "⌘",
  inspector: "◎",
  activity: "∿",
  settings: "⚙",
  custom: "□",
};

export function isApiFailure(value: unknown): value is ApiFailure {
  if (typeof value !== "object" || value === null) return false;
  return "error" in value;
}

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}
