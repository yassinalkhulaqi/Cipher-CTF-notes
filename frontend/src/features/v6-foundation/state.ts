import {
  DEFAULT_PREFERENCE,
  MAX_HISTORY,
  Direction,
  Locale,
  makePreference,
  preferenceDifferences,
  stableChecksum,
  validatePreference,
  type CommandStatus,
  type Direction as DirectionType,
  type EntityId,
  type Locale as LocaleType,
  type Preference,
  type ValidationIssue,
} from "./types";

export type Surface =
  | "overview"
  | "entities"
  | "events"
  | "commands"
  | "preferences"
  | "validation"
  | "activity";

export type DockId = "left" | "right" | "bottom";
export type StatusTone = "info" | "success" | "warning" | "error";

export interface DockState {
  open: boolean;
  width: number;
  pinned: boolean;
  lastSurface: Surface | null;
}

export interface PaletteState {
  open: boolean;
  query: string;
  activeIndex: number;
  recent: string[];
  pending: string | null;
  scope: "all" | "recent";
}

export interface StatusMessage {
  text: string;
  tone: StatusTone;
  at: number;
  sticky: boolean;
}

export interface ShellCore {
  activeSurface: Surface;
  previousSurface: Surface | null;
  docks: Record<DockId, DockState>;
  preferences: Preference;
  selection: string[];
  selectionIndex: number;
  palette: PaletteState;
  focusMode: boolean;
  drawerOpen: boolean;
  status: StatusMessage;
  revision: number;
}

export interface HistoryEntry {
  state: ShellCore;
  label: string;
}

export interface ShellState extends ShellCore {
  past: HistoryEntry[];
  future: HistoryEntry[];
}

export type ShellAction =
  | { type: "surface/set"; surface: Surface }
  | { type: "surface/cycle"; delta: number }
  | { type: "surface/back" }
  | { type: "dock/toggle"; dock: DockId }
  | { type: "dock/set"; dock: DockId; open: boolean }
  | { type: "dock/resize"; dock: DockId; width: number }
  | { type: "dock/pin"; dock: DockId; pinned: boolean }
  | { type: "preference/patch"; patch: Partial<Preference> }
  | { type: "preference/reset" }
  | { type: "preference/locale"; locale: LocaleType }
  | { type: "selection/set"; ids: readonly string[] }
  | { type: "selection/toggle"; id: string }
  | { type: "selection/clear" }
  | { type: "selection/move"; delta: number }
  | { type: "palette/open" }
  | { type: "palette/close" }
  | { type: "palette/query"; value: string }
  | { type: "palette/move"; delta: number }
  | { type: "palette/activate"; id: string }
  | { type: "palette/commit" }
  | { type: "palette/scope"; scope: "all" | "recent" }
  | { type: "focus/toggle" }
  | { type: "focus/set"; value: boolean }
  | { type: "drawer/toggle" }
  | { type: "drawer/set"; value: boolean }
  | { type: "status/set"; text: string; tone?: StatusTone; sticky?: boolean }
  | { type: "status/clear" }
  | { type: "history/undo" }
  | { type: "history/redo" }
  | { type: "history/clear" }
  | { type: "state/hydrate"; state: ShellCore }
  | { type: "state/reset" };

export const SURFACES: readonly Surface[] = [
  "overview",
  "entities",
  "events",
  "commands",
  "preferences",
  "validation",
  "activity",
];

export const DOCKS: readonly DockId[] = ["left", "right", "bottom"];

const SURFACE_LABELS: Record<Surface, string> = {
  overview: "Overview",
  entities: "Entities",
  events: "Events",
  commands: "Commands",
  preferences: "Preferences",
  validation: "Validation",
  activity: "Activity",
};

const SURFACE_GLYPHS: Record<Surface, string> = {
  overview: "◫",
  entities: "◇",
  events: "≈",
  commands: "⌘",
  preferences: "⊙",
  validation: "✓",
  activity: "◷",
};

const DOCK_LIMITS: Record<DockId, [number, number]> = {
  left: [180, 420],
  right: [220, 520],
  bottom: [140, 420],
};

export function surfaceLabel(surface: Surface): string {
  return SURFACE_LABELS[surface];
}

export function surfaceGlyph(surface: Surface): string {
  return SURFACE_GLYPHS[surface];
}

export function surfaceKey(index: number): string | null {
  return index >= 0 && index < 9 ? String(index + 1) : null;
}

export function surfaceForKey(key: string): Surface | null {
  const index = Number.parseInt(key, 10) - 1;
  return index >= 0 && index < SURFACES.length ? SURFACES[index] : null;
}

export function isSurface(value: unknown): value is Surface {
  return typeof value === "string" && SURFACES.includes(value as Surface);
}

export function isDock(value: unknown): value is DockId {
  return typeof value === "string" && DOCKS.includes(value as DockId);
}

export function isStatusTone(value: unknown): value is StatusTone {
  return (
    value === "info" ||
    value === "success" ||
    value === "warning" ||
    value === "error"
  );
}

export function normalizeDockWidth(dock: DockId, width: number): number {
  const [minimum, maximum] = DOCK_LIMITS[dock];
  if (!Number.isFinite(width)) return minimum;
  return Math.round(Math.min(maximum, Math.max(minimum, width)));
}

export function dockLabel(dock: DockId): string {
  const labels: Record<DockId, string> = {
    left: "Navigator",
    right: "Inspector",
    bottom: "Console",
  };
  return labels[dock];
}

export function makeDock(dock: DockId): DockState {
  return {
    open: dock !== "bottom",
    width: normalizeDockWidth(dock, dock === "right" ? 300 : 240),
    pinned: dock === "left",
    lastSurface: null,
  };
}

export function makePalette(recent: readonly string[] = []): PaletteState {
  return {
    open: false,
    query: "",
    activeIndex: 0,
    recent: [...recent].slice(0, 12),
    pending: null,
    scope: "all",
  };
}

export function makeStatus(
  text = "Ready",
  tone: StatusTone = "info",
  at = 0,
): StatusMessage {
  return { text, tone, at, sticky: false };
}

export function makeShellCore(
  preference: Preference = DEFAULT_PREFERENCE,
): ShellCore {
  return {
    activeSurface: "overview",
    previousSurface: null,
    docks: {
      left: makeDock("left"),
      right: makeDock("right"),
      bottom: makeDock("bottom"),
    },
    preferences: makePreference(preference),
    selection: [],
    selectionIndex: 0,
    palette: makePalette(),
    focusMode: false,
    drawerOpen: false,
    status: makeStatus(),
    revision: 0,
  };
}

export function initialShellState(
  preference: Preference = DEFAULT_PREFERENCE,
): ShellState {
  return { ...makeShellCore(preference), past: [], future: [] };
}

export function coreOf(state: ShellState): ShellCore {
  return {
    activeSurface: state.activeSurface,
    previousSurface: state.previousSurface,
    docks: state.docks,
    preferences: state.preferences,
    selection: state.selection,
    selectionIndex: state.selectionIndex,
    palette: state.palette,
    focusMode: state.focusMode,
    drawerOpen: state.drawerOpen,
    status: state.status,
    revision: state.revision,
  };
}

export function fromCore(core: ShellCore): ShellState {
  return { ...core, past: [], future: [] };
}

function commit(
  state: ShellState,
  core: ShellCore,
  label: string,
  historical = true,
): ShellState {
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

function replaceSelection(
  selection: readonly string[],
  removed: string,
): string[] {
  return selection.filter((id) => id !== removed);
}

function toggleSelection(selection: readonly string[], id: string): string[] {
  return selection.includes(id)
    ? replaceSelection(selection, id)
    : [...selection, id];
}

function clampIndex(index: number, length: number): number {
  if (length === 0) return 0;
  return Math.min(length - 1, Math.max(0, index));
}

export function patchPreference(
  preference: Preference,
  patch: Partial<Preference>,
): Preference {
  const merged = makePreference({ ...preference, ...patch });
  if (patch.locale !== undefined && patch.direction === undefined) {
    return makePreference({
      ...merged,
      direction: patch.locale === Locale.AR ? Direction.RTL : Direction.LTR,
    });
  }
  return merged;
}

export function moveSurface(surface: Surface, delta: number): Surface {
  const index = SURFACES.indexOf(surface);
  const next = (index + delta + SURFACES.length * 2) % SURFACES.length;
  return SURFACES[next];
}

export function withSurface(state: ShellState, surface: Surface): ShellState {
  return reduceShell(state, { type: "surface/set", surface });
}

export function withDock(
  state: ShellState,
  dock: DockId,
  open: boolean,
): ShellState {
  return reduceShell(state, { type: "dock/set", dock, open });
}

export function withPreference(
  state: ShellState,
  patch: Partial<Preference>,
): ShellState {
  return reduceShell(state, { type: "preference/patch", patch });
}

export function withSelection(
  state: ShellState,
  ids: readonly string[],
): ShellState {
  return reduceShell(state, { type: "selection/set", ids });
}

export function reduceShell(
  state: ShellState,
  action: ShellAction,
): ShellState {
  switch (action.type) {
    case "surface/set": {
      if (action.surface === state.activeSurface) return state;
      return commit(
        state,
        {
          ...coreOf(state),
          activeSurface: action.surface,
          previousSurface: state.activeSurface,
          drawerOpen: false,
        },
        `surface:${action.surface}`,
      );
    }
    case "surface/cycle": {
      if (action.delta === 0) return state;
      return reduceShell(state, {
        type: "surface/set",
        surface: moveSurface(state.activeSurface, action.delta),
      });
    }
    case "surface/back": {
      return state.previousSurface === null
        ? state
        : reduceShell(state, {
            type: "surface/set",
            surface: state.previousSurface,
          });
    }
    case "dock/toggle": {
      return reduceShell(state, {
        type: "dock/set",
        dock: action.dock,
        open: !state.docks[action.dock].open,
      });
    }
    case "dock/set": {
      if (state.docks[action.dock].open === action.open) return state;
      const docks = {
        ...state.docks,
        [action.dock]: {
          ...state.docks[action.dock],
          open: action.open,
          lastSurface: action.open
            ? state.activeSurface
            : state.docks[action.dock].lastSurface,
        },
      };
      return commit(state, { ...coreOf(state), docks }, `dock:${action.dock}`);
    }
    case "dock/resize": {
      const width = normalizeDockWidth(action.dock, action.width);
      if (width === state.docks[action.dock].width) return state;
      const docks = {
        ...state.docks,
        [action.dock]: { ...state.docks[action.dock], width },
      };
      return commit(
        state,
        { ...coreOf(state), docks },
        `resize:${action.dock}`,
      );
    }
    case "dock/pin": {
      if (state.docks[action.dock].pinned === action.pinned) return state;
      const docks = {
        ...state.docks,
        [action.dock]: { ...state.docks[action.dock], pinned: action.pinned },
      };
      return commit(state, { ...coreOf(state), docks }, `pin:${action.dock}`);
    }
    case "preference/patch": {
      const changed = preferenceDifferences(
        state.preferences,
        patchPreference(state.preferences, action.patch),
      );
      if (changed.length === 0) return state;
      return commit(
        state,
        {
          ...coreOf(state),
          preferences: patchPreference(state.preferences, action.patch),
        },
        `preference:${changed.join(",")}`,
      );
    }
    case "preference/reset": {
      return commit(
        state,
        { ...coreOf(state), preferences: makePreference(DEFAULT_PREFERENCE) },
        "preference:reset",
      );
    }
    case "preference/locale": {
      return reduceShell(state, {
        type: "preference/patch",
        patch: { locale: action.locale },
      });
    }
    case "selection/set": {
      const selection = [...new Set(action.ids)];
      if (sameStrings(selection, state.selection)) return state;
      return commit(
        state,
        {
          ...coreOf(state),
          selection,
          selectionIndex: clampIndex(state.selectionIndex, selection.length),
        },
        `selection:${selection.length}`,
      );
    }
    case "selection/toggle": {
      const selection = toggleSelection(state.selection, action.id);
      return reduceShell(state, { type: "selection/set", ids: selection });
    }
    case "selection/clear": {
      return state.selection.length === 0
        ? state
        : reduceShell(state, { type: "selection/set", ids: [] });
    }
    case "selection/move": {
      if (state.selection.length === 0 || action.delta === 0) return state;
      return commit(
        state,
        {
          ...coreOf(state),
          selectionIndex: clampIndex(
            state.selectionIndex + action.delta,
            state.selection.length,
          ),
        },
        "selection:move",
      );
    }
    case "palette/open": {
      if (state.palette.open) return state;
      return commit(
        state,
        {
          ...coreOf(state),
          palette: { ...state.palette, open: true, query: "", activeIndex: 0 },
        },
        "palette:open",
      );
    }
    case "palette/close": {
      if (!state.palette.open) return state;
      return commit(
        state,
        {
          ...coreOf(state),
          palette: { ...state.palette, open: false, pending: null },
        },
        "palette:close",
      );
    }
    case "palette/query": {
      if (state.palette.query === action.value) return state;
      return commit(
        state,
        {
          ...coreOf(state),
          palette: { ...state.palette, query: action.value, activeIndex: 0 },
        },
        "palette:query",
        false,
      );
    }
    case "palette/move": {
      if (action.delta === 0) return state;
      return commit(
        state,
        {
          ...coreOf(state),
          palette: {
            ...state.palette,
            activeIndex: Math.max(0, state.palette.activeIndex + action.delta),
          },
        },
        "palette:move",
        false,
      );
    }
    case "palette/activate": {
      const recent = [
        action.id,
        ...state.palette.recent.filter((id) => id !== action.id),
      ].slice(0, 12);
      return commit(
        state,
        {
          ...coreOf(state),
          palette: { ...state.palette, pending: action.id, recent },
        },
        `palette:activate:${action.id}`,
      );
    }
    case "palette/commit": {
      return commit(
        state,
        {
          ...coreOf(state),
          palette: { ...state.palette, open: false, pending: null, query: "" },
        },
        "palette:commit",
      );
    }
    case "palette/scope": {
      if (state.palette.scope === action.scope) return state;
      return commit(
        state,
        {
          ...coreOf(state),
          palette: { ...state.palette, scope: action.scope, activeIndex: 0 },
        },
        "palette:scope",
        false,
      );
    }
    case "focus/toggle": {
      return reduceShell(state, {
        type: "focus/set",
        value: !state.focusMode,
      });
    }
    case "focus/set": {
      if (state.focusMode === action.value) return state;
      return commit(
        state,
        {
          ...coreOf(state),
          focusMode: action.value,
          drawerOpen: action.value ? false : state.drawerOpen,
        },
        `focus:${action.value ? "on" : "off"}`,
      );
    }
    case "drawer/toggle": {
      return reduceShell(state, {
        type: "drawer/set",
        value: !state.drawerOpen,
      });
    }
    case "drawer/set": {
      if (state.drawerOpen === action.value) return state;
      return commit(
        state,
        { ...coreOf(state), drawerOpen: action.value },
        `drawer:${action.value ? "open" : "closed"}`,
      );
    }
    case "status/set": {
      return commit(
        state,
        {
          ...coreOf(state),
          status: {
            text: action.text,
            tone: isStatusTone(action.tone) ? action.tone : "info",
            at: Date.now(),
            sticky: action.sticky ?? false,
          },
        },
        "status",
        false,
      );
    }
    case "status/clear": {
      return commit(
        state,
        { ...coreOf(state), status: makeStatus() },
        "status:clear",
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
    case "state/reset": {
      return initialShellState(DEFAULT_PREFERENCE);
    }
    default:
      return state;
  }
}

function sameStrings(
  left: readonly string[],
  right: readonly string[],
): boolean {
  return (
    left.length === right.length &&
    left.every((value, index) => value === right[index])
  );
}

export function canUndo(state: ShellState): boolean {
  return state.past.length > 0;
}

export function canRedo(state: ShellState): boolean {
  return state.future.length > 0;
}

export function activeSurface(state: ShellState): Surface {
  return state.activeSurface;
}

export function activeDock(state: ShellState, dock: DockId): DockState {
  return state.docks[dock];
}

export function visibleDocks(state: ShellState): DockId[] {
  return DOCKS.filter((dock) => state.docks[dock].open);
}

export function selectedIds(state: ShellState): string[] {
  return [...state.selection];
}

export function activeSelection(state: ShellState): string | null {
  return state.selection[state.selectionIndex] ?? null;
}

export function hasSelection(state: ShellState): boolean {
  return state.selection.length > 0;
}

export function selectionCount(state: ShellState): number {
  return state.selection.length;
}

export function paletteQuery(state: ShellState): string {
  return state.palette.query;
}

export function pendingCommand(state: ShellState): string | null {
  return state.palette.pending;
}

export function recentCommands(state: ShellState): string[] {
  return [...state.palette.recent];
}

export function isPaletteOpen(state: ShellState): boolean {
  return state.palette.open;
}

export function isFocusMode(state: ShellState): boolean {
  return state.focusMode;
}

export function isDrawerOpen(state: ShellState): boolean {
  return state.drawerOpen;
}

export function statusText(state: ShellState): string {
  return state.status.text;
}

export function statusTone(state: ShellState): StatusTone {
  return state.status.tone;
}

export function preferenceValue<K extends keyof Preference>(
  state: ShellState,
  key: K,
): Preference[K] {
  return state.preferences[key];
}

export function historyDepth(state: ShellState): number {
  return state.past.length;
}

export function futureDepth(state: ShellState): number {
  return state.future.length;
}

export function lastHistoryLabel(state: ShellState): string | null {
  return state.past.length === 0
    ? null
    : state.past[state.past.length - 1].label;
}

export function describeHistory(state: ShellState): string {
  return `${state.past.length} undo / ${state.future.length} redo`;
}

export function shellChecksum(state: ShellState): string {
  return stableChecksum(coreOf(state));
}

export function shellSummary(state: ShellState): string {
  const docks = visibleDocks(state)
    .map((dock) => dockLabel(dock))
    .join(", ");
  return `${surfaceLabel(state.activeSurface)} · ${docks || "no docks"} · ${selectionCount(state)} selected`;
}

export function shellTitle(state: ShellState): string {
  return `${surfaceLabel(state.activeSurface)} — RedScribe`;
}

export function statusSummary(state: ShellState): string {
  return `${state.status.tone}: ${state.status.text}`;
}

export function validateShellState(state: ShellState): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  if (!isSurface(state.activeSurface)) {
    issues.push({
      code: "invalid_surface",
      message: "Active surface is not recognized",
      path: "activeSurface",
    });
  }
  if (state.previousSurface !== null && !isSurface(state.previousSurface)) {
    issues.push({
      code: "invalid_surface",
      message: "Previous surface is not recognized",
      path: "previousSurface",
    });
  }
  for (const dock of DOCKS) {
    const width = state.docks[dock].width;
    const [minimum, maximum] = DOCK_LIMITS[dock];
    if (width < minimum || width > maximum) {
      issues.push({
        code: "invalid_width",
        message: `Dock width must be between ${minimum} and ${maximum}`,
        path: `docks.${dock}.width`,
      });
    }
  }
  issues.push(
    ...validatePreference(
      state.preferences as unknown as Record<string, unknown>,
    ),
  );
  if (
    state.selectionIndex < 0 ||
    state.selectionIndex > state.selection.length
  ) {
    issues.push({
      code: "invalid_index",
      message: "Selection index is out of range",
      path: "selectionIndex",
    });
  }
  if (state.revision < 0) {
    issues.push({
      code: "invalid_revision",
      message: "Revision cannot be negative",
      path: "revision",
    });
  }
  return issues;
}

export function hydrateCore(core: ShellCore): ShellState {
  return fromCore({
    ...core,
    docks: {
      left: { ...makeDock("left"), ...core.docks.left },
      right: { ...makeDock("right"), ...core.docks.right },
      bottom: { ...makeDock("bottom"), ...core.docks.bottom },
    },
    preferences: makePreference(core.preferences),
    palette: { ...makePalette(), ...core.palette },
  });
}

export function nextSurface(state: ShellState): Surface {
  return moveSurface(state.activeSurface, 1);
}

export function previousSurface(state: ShellState): Surface {
  return moveSurface(state.activeSurface, -1);
}

export function surfaceFromDigit(digit: string): Surface | null {
  return surfaceForKey(digit);
}

export function dockWidth(state: ShellState, dock: DockId): number {
  return state.docks[dock].width;
}

export function dockPinned(state: ShellState, dock: DockId): boolean {
  return state.docks[dock].pinned;
}

export function toggleDock(state: ShellState, dock: DockId): ShellState {
  return reduceShell(state, { type: "dock/toggle", dock });
}

export function applyLocale(state: ShellState, locale: LocaleType): ShellState {
  return reduceShell(state, { type: "preference/locale", locale });
}

export function setDirection(
  state: ShellState,
  direction: DirectionType,
): ShellState {
  return reduceShell(state, {
    type: "preference/patch",
    patch: { direction },
  });
}

export function commandStatusForState(state: ShellState): CommandStatus {
  if (state.palette.pending === null) return "missing";
  return "ok";
}

export function replayActions(
  state: ShellState,
  actions: readonly ShellAction[],
): ShellState {
  return actions.reduce(reduceShell, state);
}

export function actionLabel(action: ShellAction): string {
  switch (action.type) {
    case "surface/set":
      return `Open ${surfaceLabel(action.surface)}`;
    case "dock/toggle":
      return `Toggle ${dockLabel(action.dock)}`;
    case "preference/patch":
      return "Update preferences";
    case "selection/set":
      return `Select ${action.ids.length} entities`;
    case "palette/activate":
      return `Run ${action.id}`;
    case "status/set":
      return action.text;
    default:
      return action.type;
  }
}

export function recentSurfaceLabels(state: ShellState): string[] {
  const labels: string[] = [surfaceLabel(state.activeSurface)];
  if (state.previousSurface !== null) {
    labels.push(surfaceLabel(state.previousSurface));
  }
  return labels;
}

export function normalizedSelection(input: readonly string[]): string[] {
  return [
    ...new Set(input.map((id) => id.trim()).filter((id) => id.length > 0)),
  ];
}

export function selectionFromEntities(entities: readonly EntityId[]): string[] {
  return normalizedSelection(
    entities.map((entity) => `${entity.kind}:${entity.value}`),
  );
}

export function shellFlags(state: ShellState): Record<string, boolean> {
  return {
    focusMode: state.focusMode,
    drawerOpen: state.drawerOpen,
    paletteOpen: state.palette.open,
    hasSelection: hasSelection(state),
    canUndo: canUndo(state),
    canRedo: canRedo(state),
  };
}
