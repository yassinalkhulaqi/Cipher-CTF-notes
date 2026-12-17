import { useEffect, useId, type KeyboardEvent, type ReactNode } from "react";

import {
  Badge,
  Button,
  IconButton,
  KeyCap,
  Panel,
  StatusDot,
  cx,
  isDisabled,
  optionLabel,
  type Tone,
} from "./primitives";
import {
  DOCKS,
  SURFACES,
  dockLabel,
  dockWidth,
  isDrawerOpen,
  isFocusMode,
  isPaletteOpen,
  paletteQuery,
  recentCommands,
  selectedIds,
  statusText,
  statusTone,
  surfaceGlyph,
  surfaceKey,
  surfaceLabel,
  visibleDocks,
  type DockId,
  type ShellAction,
  type ShellState,
  type StatusTone,
  type Surface,
} from "./state";

export interface NavigationItem {
  id: Surface;
  label: string;
  glyph?: ReactNode;
  badge?: number;
  disabled?: boolean;
}

export interface StatusItem {
  label: string;
  value: string;
  tone?: StatusTone;
}

export interface ShellProps {
  state: ShellState;
  dispatch: (action: ShellAction) => void;
  navigation?: readonly NavigationItem[];
  sidebar?: ReactNode;
  inspector?: ReactNode;
  console?: ReactNode;
  statusItems?: readonly StatusItem[];
  onCommand?: (id: string) => void;
  children?: ReactNode;
  ariaLabel?: string;
}

export interface KeyboardLikeEvent {
  key: string;
  ctrlKey: boolean;
  metaKey: boolean;
  altKey: boolean;
  shiftKey: boolean;
  target?: { tagName?: string; isContentEditable?: boolean } | null;
}

export interface ShellLayout {
  surface: Surface;
  docks: DockId[];
  focusMode: boolean;
  drawerOpen: boolean;
  width: number;
}

export const DEFAULT_NAVIGATION: readonly NavigationItem[] = [
  { id: "overview", label: "Overview" },
  { id: "entities", label: "Entities" },
  { id: "events", label: "Events" },
  { id: "commands", label: "Commands" },
  { id: "preferences", label: "Preferences" },
  { id: "validation", label: "Validation" },
  { id: "activity", label: "Activity" },
];

export function statusToneToTone(tone: StatusTone): Tone {
  return tone === "error" ? "danger" : tone;
}

export function shellClassNames(state: ShellState): string {
  return cx(
    "v6-shell",
    isFocusMode(state) && "v6-shell--focus",
    isDrawerOpen(state) && "v6-shell--drawer",
    isPaletteOpen(state) && "v6-shell--palette",
    `v6-shell--${state.preferences.density}`,
    `v6-shell--${state.preferences.theme}`,
    `v6-shell--${state.preferences.direction}`,
  );
}

export function shellDataAttributes(state: ShellState): Record<string, string> {
  return {
    "data-v6-surface": state.activeSurface,
    "data-v6-density": state.preferences.density,
    "data-v6-theme": state.preferences.theme,
    "data-v6-direction": state.preferences.direction,
    "data-v6-revision": String(state.revision),
  };
}

export function defaultNavigation(): NavigationItem[] {
  return DEFAULT_NAVIGATION.map((item) => ({ ...item }));
}

export function navigationFor(
  items: readonly NavigationItem[],
  state: ShellState,
): NavigationItem[] {
  return items
    .filter((item) => SURFACES.includes(item.id))
    .map((item) => ({
      ...item,
      glyph: item.glyph ?? surfaceGlyph(item.id),
      label: item.label || surfaceLabel(item.id),
      disabled: item.disabled === true && item.id !== state.activeSurface,
    }));
}

export function activeNavigationId(state: ShellState): Surface {
  return state.activeSurface;
}

export function navItemId(surface: Surface): string {
  return `v6-nav-${surface}`;
}

export function navItemLabel(item: NavigationItem): string {
  return `${item.label}${item.badge ? `, ${item.badge} items` : ""}`;
}

export function isCompactLayout(width: number): boolean {
  return width < 900;
}

export function isNarrowLayout(width: number): boolean {
  return width < 640;
}

export function shellLayout(state: ShellState, width: number): ShellLayout {
  return {
    surface: state.activeSurface,
    docks: visibleDocks(state),
    focusMode: isFocusMode(state),
    drawerOpen: isDrawerOpen(state),
    width,
  };
}

export function dockStyle(
  state: ShellState,
  dock: DockId,
): {
  width: string;
} {
  return { width: `${dockWidth(state, dock)}px` };
}

export function headerTitle(state: ShellState): string {
  return isFocusMode(state)
    ? `Focus · ${surfaceLabel(state.activeSurface)}`
    : `${surfaceLabel(state.activeSurface)} · RedScribe`;
}

export function ariaLiveText(state: ShellState): string {
  const selection = selectedIds(state).length;
  return `${surfaceLabel(state.activeSurface)} active. ${statusText(state)}. ${selection} selected.`;
}

export function statusLine(
  state: ShellState,
  items: readonly StatusItem[] = [],
): string {
  const extras = items
    .map((item) => `${item.label}: ${item.value}`)
    .join(" · ");
  return `${statusTone(state)}: ${statusText(state)}${extras ? ` · ${extras}` : ""}`;
}

export function focusRegionFor(state: ShellState): string {
  if (isPaletteOpen(state)) return "overlay";
  if (isDrawerOpen(state)) return "drawer";
  if (isFocusMode(state)) return "content";
  if (selectedIds(state).length > 0) return "inspector";
  return "nav";
}

export function drawerAriaLabel(state: ShellState): string {
  return `${isDrawerOpen(state) ? "Close" : "Open"} navigation drawer`;
}

export function paletteAriaLabel(): string {
  return "Command palette";
}

export function shortcutForSurface(surface: Surface): string {
  const index = SURFACES.indexOf(surface);
  return `Alt+${surfaceKey(index) ?? "?"}`;
}

export function shortcutForAction(action: ShellAction): string | null {
  switch (action.type) {
    case "palette/open":
      return "Ctrl+K";
    case "history/undo":
      return "Ctrl+[";
    case "history/redo":
      return "Ctrl+]";
    case "focus/toggle":
      return "Alt+F";
    case "drawer/toggle":
      return "Alt+D";
    case "status/clear":
      return "Escape";
    default:
      return null;
  }
}

function isTypingTarget(target: KeyboardLikeEvent["target"]): boolean {
  const tag = target?.tagName?.toLowerCase() ?? "";
  return (
    tag === "input" ||
    tag === "textarea" ||
    tag === "select" ||
    target?.isContentEditable === true
  );
}

export function keyboardAction(
  event: KeyboardLikeEvent,
  state: ShellState,
): ShellAction | null {
  const command = event.ctrlKey || event.metaKey;
  if (event.key === "Escape") {
    if (isPaletteOpen(state)) return { type: "palette/close" };
    if (isDrawerOpen(state)) return { type: "drawer/set", value: false };
    if (isFocusMode(state)) return { type: "focus/set", value: false };
    return { type: "status/clear" };
  }
  if (command && event.key.toLowerCase() === "k") {
    return { type: "palette/open" };
  }
  if (command && event.key === "[") return { type: "history/undo" };
  if (command && event.key === "]") return { type: "history/redo" };
  if (isTypingTarget(event.target)) return null;
  if (event.altKey && event.key.toLowerCase() === "f") {
    return { type: "focus/toggle" };
  }
  if (event.altKey && event.key.toLowerCase() === "d") {
    return { type: "drawer/toggle" };
  }
  if (event.altKey && /^[1-7]$/.test(event.key)) {
    const surface = SURFACES[Number.parseInt(event.key, 10) - 1];
    return surface === undefined ? null : { type: "surface/set", surface };
  }
  if (event.altKey && event.key === "ArrowRight") {
    return { type: "surface/cycle", delta: 1 };
  }
  if (event.altKey && event.key === "ArrowLeft") {
    return { type: "surface/cycle", delta: -1 };
  }
  return null;
}

export function describeKeyboardEvent(event: KeyboardLikeEvent): string {
  const parts: string[] = [];
  if (event.ctrlKey) parts.push("Ctrl");
  if (event.metaKey) parts.push("Meta");
  if (event.altKey) parts.push("Alt");
  if (event.shiftKey) parts.push("Shift");
  parts.push(event.key);
  return parts.join("+");
}

export function navigationCounts(
  items: readonly NavigationItem[],
  state: ShellState,
): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const item of items) {
    counts[item.id] = item.id === state.activeSurface ? 1 : 0;
  }
  return counts;
}

export function consoleLabel(state: ShellState): string {
  return `${dockLabel("bottom")} console for ${surfaceLabel(state.activeSurface)}`;
}

function ShellHeader({
  state,
  dispatch,
  title,
}: {
  state: ShellState;
  dispatch: (action: ShellAction) => void;
  title: string;
}) {
  return (
    <header className="v6-shell__header">
      <div className="v6-shell__brand">
        <span className="v6-shell__brand-mark" aria-hidden="true">
          RS
        </span>
        <span className="v6-shell__brand-name">RedScribe</span>
      </div>
      <div className="v6-shell__crumbs" aria-label="Current location">
        <span className="v6-shell__crumb">
          {state.preferences.locale.toUpperCase()}
        </span>
        <span className="v6-shell__crumb-separator" aria-hidden="true">
          /
        </span>
        <span className="v6-shell__crumb v6-shell__crumb--current">
          {title}
        </span>
      </div>
      <div className="v6-shell__header-actions">
        <Button
          variant="ghost"
          size="sm"
          icon="⌕"
          ariaLabel="Open command palette"
          title="Open command palette (Ctrl+K)"
          onClick={() => dispatch({ type: "palette/open" })}
        >
          Search
        </Button>
        <IconButton
          label={isFocusMode(state) ? "Exit focus mode" : "Enter focus mode"}
          icon={isFocusMode(state) ? "⤢" : "⤡"}
          pressed={isFocusMode(state)}
          title="Toggle focus mode (Alt+F)"
          onClick={() => dispatch({ type: "focus/toggle" })}
        />
        <IconButton
          label={drawerAriaLabel(state)}
          icon="☰"
          pressed={isDrawerOpen(state)}
          title="Toggle navigation drawer (Alt+D)"
          onClick={() => dispatch({ type: "drawer/toggle" })}
        />
      </div>
    </header>
  );
}

function NavRail({
  items,
  state,
  dispatch,
}: {
  items: readonly NavigationItem[];
  state: ShellState;
  dispatch: (action: ShellAction) => void;
}) {
  return (
    <nav className="v6-shell__rail" aria-label="Primary navigation">
      <ul className="v6-shell__rail-list">
        {items.map((item) => {
          const active = item.id === state.activeSurface;
          return (
            <li key={item.id} className="v6-shell__rail-item">
              <button
                id={navItemId(item.id)}
                type="button"
                className={cx(
                  "v6-shell__rail-button",
                  active && "v6-shell__rail-button--active",
                )}
                aria-label={navItemLabel(item)}
                aria-current={active ? "page" : undefined}
                disabled={isDisabled(item)}
                onClick={() =>
                  dispatch({ type: "surface/set", surface: item.id })
                }
              >
                <span className="v6-shell__rail-glyph" aria-hidden="true">
                  {item.glyph}
                </span>
                <span className="v6-shell__rail-caption">{item.label}</span>
                {item.badge !== undefined && item.badge > 0 && (
                  <span className="v6-shell__rail-badge" aria-hidden="true">
                    {item.badge}
                  </span>
                )}
              </button>
            </li>
          );
        })}
      </ul>
      <div className="v6-shell__rail-foot">
        <KeyCap modifier>Alt</KeyCap>
        <span className="v6-shell__rail-hint">1–7</span>
      </div>
    </nav>
  );
}

function ShellSidebar({
  state,
  dispatch,
  sidebar,
}: {
  state: ShellState;
  dispatch: (action: ShellAction) => void;
  sidebar?: ReactNode;
}) {
  const generated = useId();
  return (
    <aside
      className="v6-shell__sidebar"
      style={dockStyle(state, "left")}
      aria-labelledby={`${generated}-sidebar`}
    >
      <div className="v6-shell__dock-header">
        <h2 className="v6-shell__dock-title" id={`${generated}-sidebar`}>
          {dockLabel("left")}
        </h2>
        <div className="v6-shell__dock-tools">
          <IconButton
            label={
              state.docks.left.pinned ? "Unpin navigator" : "Pin navigator"
            }
            icon={state.docks.left.pinned ? "◆" : "◇"}
            size="sm"
            pressed={state.docks.left.pinned}
            onClick={() =>
              dispatch({
                type: "dock/pin",
                dock: "left",
                pinned: !state.docks.left.pinned,
              })
            }
          />
          <IconButton
            label="Hide navigator"
            icon="×"
            size="sm"
            onClick={() =>
              dispatch({ type: "dock/set", dock: "left", open: false })
            }
          />
        </div>
      </div>
      <div className="v6-shell__sidebar-body">{sidebar}</div>
      <input
        className="v6-shell__resize"
        type="range"
        min={180}
        max={420}
        value={dockWidth(state, "left")}
        aria-label="Resize navigator"
        onChange={(event) =>
          dispatch({
            type: "dock/resize",
            dock: "left",
            width: Number(event.target.value),
          })
        }
      />
    </aside>
  );
}

function ShellInspector({
  state,
  dispatch,
  inspector,
}: {
  state: ShellState;
  dispatch: (action: ShellAction) => void;
  inspector?: ReactNode;
}) {
  const generated = useId();
  return (
    <aside
      className="v6-shell__inspector"
      style={dockStyle(state, "right")}
      aria-labelledby={`${generated}-inspector`}
    >
      <div className="v6-shell__dock-header">
        <h2 className="v6-shell__dock-title" id={`${generated}-inspector`}>
          {dockLabel("right")}
        </h2>
        <div className="v6-shell__dock-tools">
          <Badge tone="info">{selectedIds(state).length}</Badge>
          <IconButton
            label="Hide inspector"
            icon="×"
            size="sm"
            onClick={() =>
              dispatch({ type: "dock/set", dock: "right", open: false })
            }
          />
        </div>
      </div>
      <div className="v6-shell__inspector-body">{inspector}</div>
    </aside>
  );
}

function ShellContent({
  state,
  children,
}: {
  state: ShellState;
  children?: ReactNode;
}) {
  return (
    <main
      id="v6-content"
      className="v6-shell__content"
      role="main"
      aria-label={`${surfaceLabel(state.activeSurface)} content`}
      tabIndex={-1}
    >
      <div className="v6-shell__content-inner">{children}</div>
    </main>
  );
}

function ShellConsole({
  state,
  dispatch,
  consoleContent,
}: {
  state: ShellState;
  dispatch: (action: ShellAction) => void;
  consoleContent?: ReactNode;
}) {
  return (
    <section className="v6-shell__console" aria-label={consoleLabel(state)}>
      <header className="v6-shell__console-header">
        <StatusDot
          tone={statusToneToTone(statusTone(state))}
          label={statusText(state)}
          pulse
        />
        <span className="v6-shell__console-text">{statusText(state)}</span>
        <IconButton
          label="Hide console"
          icon="×"
          size="sm"
          onClick={() =>
            dispatch({ type: "dock/set", dock: "bottom", open: false })
          }
        />
      </header>
      <div className="v6-shell__console-body">{consoleContent}</div>
    </section>
  );
}

function StatusBar({
  state,
  items,
  dispatch,
}: {
  state: ShellState;
  items: readonly StatusItem[];
  dispatch: (action: ShellAction) => void;
}) {
  return (
    <footer className="v6-shell__status" aria-label="Application status">
      <div className="v6-shell__status-left">
        <StatusDot
          tone={statusToneToTone(statusTone(state))}
          label={statusText(state)}
        />
        <span className="v6-shell__status-text">{statusText(state)}</span>
      </div>
      <div className="v6-shell__status-right">
        {items.map((item) => (
          <span key={item.label} className="v6-shell__status-item">
            <span className="v6-shell__status-label">{item.label}</span>
            <span className="v6-shell__status-value">{item.value}</span>
          </span>
        ))}
        <span className="v6-shell__status-item">
          <span className="v6-shell__status-label">Revision</span>
          <span className="v6-shell__status-value">{state.revision}</span>
        </span>
        <IconButton
          label="Toggle console"
          icon="▤"
          size="sm"
          pressed={state.docks.bottom.open}
          onClick={() => dispatch({ type: "dock/toggle", dock: "bottom" })}
        />
      </div>
    </footer>
  );
}

function MobileDrawer({
  state,
  dispatch,
  navigation,
}: {
  state: ShellState;
  dispatch: (action: ShellAction) => void;
  navigation: readonly NavigationItem[];
}) {
  return (
    <div
      className="v6-shell__drawer-backdrop"
      onMouseDown={() => dispatch({ type: "drawer/set", value: false })}
    >
      <div
        className="v6-shell__drawer"
        role="dialog"
        aria-modal="true"
        aria-label="Navigation drawer"
        onMouseDown={(event) => event.stopPropagation()}
      >
        <header className="v6-shell__drawer-header">
          <h2 className="v6-shell__drawer-title">Navigate</h2>
          <IconButton
            label="Close navigation drawer"
            icon="×"
            size="sm"
            onClick={() => dispatch({ type: "drawer/set", value: false })}
          />
        </header>
        <ul className="v6-shell__drawer-list">
          {navigation.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                className={cx(
                  "v6-shell__drawer-item",
                  item.id === state.activeSurface &&
                    "v6-shell__drawer-item--active",
                )}
                aria-current={
                  item.id === state.activeSurface ? "page" : undefined
                }
                disabled={item.disabled}
                onClick={() => {
                  dispatch({ type: "surface/set", surface: item.id });
                  dispatch({ type: "drawer/set", value: false });
                }}
              >
                <span aria-hidden="true">{item.glyph}</span>
                <span>{item.label}</span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

function CommandPalette({
  state,
  dispatch,
  onCommand,
}: {
  state: ShellState;
  dispatch: (action: ShellAction) => void;
  onCommand?: (id: string) => void;
}) {
  const generated = useId();
  const recent = recentCommands(state);
  const query = paletteQuery(state);
  const matches =
    query.trim().length === 0
      ? recent
      : recent.filter((id) => id.toLowerCase().includes(query.toLowerCase()));
  const inputId = `${generated}-input`;
  return (
    <div
      className="v6-shell__palette-backdrop"
      onMouseDown={() => dispatch({ type: "palette/close" })}
    >
      <div
        className="v6-shell__palette"
        role="dialog"
        aria-modal="true"
        aria-label={paletteAriaLabel()}
        onMouseDown={(event) => event.stopPropagation()}
      >
        <div className="v6-shell__palette-input-row">
          <span className="v6-shell__palette-prompt" aria-hidden="true">
            ›
          </span>
          <input
            id={inputId}
            className="v6-shell__palette-input"
            type="text"
            autoComplete="off"
            placeholder="Run a command…"
            aria-label="Search commands"
            value={query}
            onChange={(event) =>
              dispatch({ type: "palette/query", value: event.target.value })
            }
            onKeyDown={(event: KeyboardEvent<HTMLInputElement>) => {
              if (event.key === "Enter" && matches.length > 0) {
                const id = matches[0];
                dispatch({ type: "palette/activate", id });
                dispatch({ type: "palette/commit" });
                onCommand?.(id);
              }
            }}
          />
          <KeyCap>Esc</KeyCap>
        </div>
        <div
          className="v6-shell__palette-tabs"
          role="tablist"
          aria-label="Command scope"
        >
          <button
            type="button"
            role="tab"
            aria-selected={state.palette.scope === "all"}
            className="v6-shell__palette-tab"
            onClick={() => dispatch({ type: "palette/scope", scope: "all" })}
          >
            All commands
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={state.palette.scope === "recent"}
            className="v6-shell__palette-tab"
            onClick={() => dispatch({ type: "palette/scope", scope: "recent" })}
          >
            Recent
          </button>
        </div>
        <ul
          className="v6-shell__palette-list"
          role="listbox"
          aria-label="Commands"
        >
          {matches.length === 0 && (
            <li className="v6-shell__palette-empty" role="presentation">
              No matching commands
            </li>
          )}
          {matches.map((id, index) => (
            <li
              key={id}
              role="option"
              aria-selected={index === state.palette.activeIndex}
            >
              <button
                type="button"
                className={cx(
                  "v6-shell__palette-item",
                  index === state.palette.activeIndex &&
                    "v6-shell__palette-item--active",
                )}
                onClick={() => {
                  dispatch({ type: "palette/activate", id });
                  dispatch({ type: "palette/commit" });
                  onCommand?.(id);
                }}
              >
                <span className="v6-shell__palette-item-id">{id}</span>
                <KeyCap>↵</KeyCap>
              </button>
            </li>
          ))}
        </ul>
        <footer className="v6-shell__palette-footer">
          <span>{matches.length} commands</span>
          <span>
            {optionLabel([{ value: "all", label: "All" }], state.palette.scope)}
          </span>
        </footer>
      </div>
    </div>
  );
}

function FocusBanner({
  dispatch,
}: {
  dispatch: (action: ShellAction) => void;
}) {
  return (
    <div className="v6-shell__focus-banner" role="status">
      <span>Focus mode is active. Docks and navigation are hidden.</span>
      <Button
        size="sm"
        onClick={() => dispatch({ type: "focus/set", value: false })}
      >
        Exit focus
      </Button>
    </div>
  );
}

export function Shell({
  state,
  dispatch,
  navigation,
  sidebar,
  inspector,
  console: consoleContent,
  statusItems = [],
  onCommand,
  children,
  ariaLabel = "RedScribe application shell",
}: ShellProps) {
  const items = navigationFor(navigation ?? defaultNavigation(), state);

  useEffect(() => {
    const handler = (event: globalThis.KeyboardEvent): void => {
      const action = keyboardAction(
        {
          key: event.key,
          ctrlKey: event.ctrlKey,
          metaKey: event.metaKey,
          altKey: event.altKey,
          shiftKey: event.shiftKey,
          target: event.target as KeyboardLikeEvent["target"],
        },
        state,
      );
      if (action !== null) {
        event.preventDefault();
        dispatch(action);
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [dispatch, state]);

  return (
    <div
      className={shellClassNames(state)}
      {...shellDataAttributes(state)}
      aria-label={ariaLabel}
      dir={state.preferences.direction}
    >
      <a className="v6-shell__skip" href="#v6-content">
        Skip to content
      </a>
      <ShellHeader
        state={state}
        dispatch={dispatch}
        title={headerTitle(state)}
      />
      <div className="v6-shell__body">
        {!isFocusMode(state) && (
          <NavRail items={items} state={state} dispatch={dispatch} />
        )}
        {!isFocusMode(state) && state.docks.left.open && (
          <ShellSidebar state={state} dispatch={dispatch} sidebar={sidebar} />
        )}
        <ShellContent state={state}>{children}</ShellContent>
        {!isFocusMode(state) && state.docks.right.open && (
          <ShellInspector
            state={state}
            dispatch={dispatch}
            inspector={inspector}
          />
        )}
      </div>
      {!isFocusMode(state) && state.docks.bottom.open && (
        <ShellConsole
          state={state}
          dispatch={dispatch}
          consoleContent={consoleContent}
        />
      )}
      <StatusBar state={state} items={statusItems} dispatch={dispatch} />
      {isFocusMode(state) && <FocusBanner dispatch={dispatch} />}
      {isDrawerOpen(state) && !isFocusMode(state) && (
        <MobileDrawer state={state} dispatch={dispatch} navigation={items} />
      )}
      {isPaletteOpen(state) && (
        <CommandPalette
          state={state}
          dispatch={dispatch}
          onCommand={onCommand}
        />
      )}
      <div className="v6-visually-hidden" aria-live="polite" aria-atomic="true">
        {ariaLiveText(state)}
      </div>
    </div>
  );
}

export function ShellPreview({
  state,
  children,
}: {
  state: ShellState;
  children?: ReactNode;
}) {
  return (
    <Panel
      title={headerTitle(state)}
      description={statusLine(state)}
      footer={<span>{focusRegionFor(state)}</span>}
    >
      {children}
    </Panel>
  );
}

export function dockVisibility(state: ShellState): Record<DockId, boolean> {
  const result: Record<DockId, boolean> = {
    left: false,
    right: false,
    bottom: false,
  };
  for (const dock of DOCKS) result[dock] = state.docks[dock].open;
  return result;
}

export function shellClassForSurface(surface: Surface): string {
  return `v6-shell__surface--${surface}`;
}

export function navBadgeText(item: NavigationItem): string {
  return item.badge === undefined ? "" : String(item.badge);
}

export function shellRegionLabel(region: DockId): string {
  return `${dockLabel(region)} region`;
}

export function paletteKeyHint(): string {
  return "Ctrl+K";
}

export function isShellFocused(state: ShellState): boolean {
  return focusRegionFor(state) !== "nav";
}
