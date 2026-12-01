/** Shared types for the v5 interface kernel frontend. */

export type ThemeName = "light" | "graphite" | "ocean" | "ember";
export type Density = "compact" | "default" | "comfortable";
export type MotionPolicy = "full" | "subtle" | "off";
export type Direction = "ltr" | "rtl";
export type FocusRegion =
  | "none"
  | "nav"
  | "command"
  | "content"
  | "inspector"
  | "overlay"
  | "input";

export type Capability =
  | "search"
  | "edit"
  | "export"
  | "vault"
  | "automation"
  | "graph"
  | "settings";

export type TokenGroup =
  | "color"
  | "space"
  | "type"
  | "radius"
  | "elevation"
  | "motion"
  | "layout"
  | "border";

export type CommandStatus =
  | "ok"
  | "disabled"
  | "forbidden"
  | "unknown"
  | "invalid"
  | "failed";

export interface Preference {
  theme: ThemeName;
  density: Density;
  motion: MotionPolicy;
  direction: Direction;
  scale: number;
  highContrast: boolean;
  focusRegion: FocusRegion;
}

export interface ThemeMeta {
  label: string;
  dark: boolean;
}

export interface DensityMeta {
  rowHeight: number;
  gap: number;
}

export interface TokenDefinition {
  name: string;
  value: string;
  darkValue?: string;
  group: TokenGroup;
}

export type TokenMap = Record<string, string>;

export interface ContrastPair {
  label: string;
  ratio: number;
  level: "AAA" | "AA" | "AA Large" | "Fail";
}

export interface KeyBinding {
  modifiers: ("Ctrl" | "Cmd" | "Alt" | "Shift" | "Super")[];
  key: string;
}

export interface CommandSpec {
  id: string;
  title: string;
  category: string;
  summary: string;
  binding?: KeyBinding;
  keywords: string[];
  requires: Capability[];
  icon: string;
  priority: number;
  hidden: boolean;
  danger: boolean;
}

export interface ScoredCommand {
  spec: CommandSpec;
  score: number;
  matched: string[];
}

export interface CommandRow {
  id: string;
  title: string;
  category: string;
  summary: string;
  icon: string;
  score: number;
  matched: string[];
  binding: string | null;
  priority: number;
  danger: boolean;
}

export interface CommandContext {
  surface: string;
  focus: FocusRegion;
  capabilities: Capability[];
  query: string;
  selection: string[];
  revision: number;
}

export interface CommandOutcome {
  id: string;
  status: CommandStatus;
  ok: boolean;
  message: string;
  effects: string[];
  eventCount: number;
  preferenceChanged: boolean;
}

export interface PaletteState {
  open: boolean;
  query: string;
  activeIndex: number;
  recent: string[];
  rows: ScoredCommand[];
  pending: string | null;
}

export type PaletteAction =
  | { type: "open" }
  | { type: "close" }
  | { type: "query"; value: string }
  | { type: "move"; delta: number }
  | { type: "activate"; id: string }
  | { type: "results"; rows: ScoredCommand[] }
  | { type: "commit" };

export interface ApiMeta {
  requestId: string;
  page: number;
  perPage: number;
  total: number;
  etag: string;
  version: string;
}

export interface ApiEnvelope<T> {
  data: T;
  meta: ApiMeta;
}

export interface ApiFailure {
  error: { code: string; message: string; details: string[] };
  meta: ApiMeta;
}

export const DEFAULT_PREFERENCE: Preference = {
  theme: "light",
  density: "default",
  motion: "full",
  direction: "ltr",
  scale: 1,
  highContrast: false,
  focusRegion: "none",
};

export const THEME_META: Record<ThemeName, ThemeMeta> = {
  light: { label: "Paper", dark: false },
  graphite: { label: "Graphite", dark: true },
  ocean: { label: "Ocean", dark: true },
  ember: { label: "Ember", dark: true },
};

export const DENSITY_META: Record<Density, DensityMeta> = {
  compact: { rowHeight: 26, gap: 2 },
  default: { rowHeight: 34, gap: 6 },
  comfortable: { rowHeight: 44, gap: 10 },
};

export const CAPABILITY_LABELS: Record<Capability, string> = {
  search: "Search",
  edit: "Edit",
  export: "Export",
  vault: "Vault",
  automation: "Automation",
  graph: "Graph",
  settings: "Settings",
};

export const EMPTY_PALETTE_STATE: PaletteState = {
  open: false,
  query: "",
  activeIndex: 0,
  recent: [],
  rows: [],
  pending: null,
};

export function isApiFailure(value: unknown): value is ApiFailure {
  if (typeof value !== "object" || value === null) return false;
  return "error" in value;
}

export function clampScale(scale: number): number {
  if (!Number.isFinite(scale)) return 1;
  return Math.min(1.5, Math.max(0.75, scale));
}
