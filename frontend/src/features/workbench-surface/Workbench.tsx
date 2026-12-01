/** The resizable v5 workbench shell. */

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from "react";

import { dockKeys, panelGlyph, validateLayout } from "./layout";
import { dirtyCount, sideVisibility, workbenchSummary } from "./state";
import {
  type DockSide,
  type PanelSpec,
  type WorkbenchAction,
  type WorkbenchState,
} from "./types";

export interface WorkbenchProps {
  state: WorkbenchState;
  dispatch: (action: WorkbenchAction) => void;
  specs: PanelSpec[];
  renderPanel: (id: string) => ReactNode;
  onSaveWorkspace?: (name: string) => void;
}

export interface ResizeSession {
  side: DockSide;
  start: number;
  size: number;
}

export function beginResize(
  session: ResizeSession,
  position: number,
): { side: DockSide; size: number } {
  const delta = position - session.start;
  const direction = session.side === "right" ? -delta : delta;
  return {
    side: session.side,
    size: Math.max(80, Math.min(640, session.size + direction)),
  };
}

function specMap(specs: PanelSpec[]): Map<string, PanelSpec> {
  return new Map(specs.map((spec) => [spec.id, spec]));
}

function DockPanel({
  id,
  spec,
  active,
  onActivate,
  children,
}: {
  id: string;
  spec?: PanelSpec;
  active: boolean;
  onActivate: () => void;
  children: ReactNode;
}) {
  const glyph = spec ? panelGlyph(spec.kind, spec.icon) : "□";
  return (
    <section
      className={`v5-wb-panel${active ? " is-active" : ""}`}
      aria-label={spec?.title ?? id}
    >
      <header className="v5-wb-panel-head">
        <button
          type="button"
          className="v5-wb-panel-title"
          onClick={onActivate}
        >
          <span className="v5-wb-glyph" aria-hidden="true">
            {glyph}
          </span>
          {spec?.title ?? id}
        </button>
        <span className="v5-wb-panel-kind">{spec?.kind ?? "custom"}</span>
      </header>
      <div className="v5-wb-panel-body v5-scroll">{children}</div>
    </section>
  );
}

function TabStrip({
  state,
  dispatch,
}: {
  state: WorkbenchState;
  dispatch: (action: WorkbenchAction) => void;
}) {
  const tabs = state.tabs.filter(
    (tab) => tab.panel === state.layout.activeCenter,
  );
  return (
    <div className="v5-wb-tabs" role="tablist" aria-label="Open resources">
      {tabs.map((tab) => (
        <div className="v5-wb-tab" role="tab" aria-selected="true" key={tab.id}>
          <span className="v5-wb-tab-icon" aria-hidden="true">
            {tab.icon}
          </span>
          <span className="v5-wb-tab-title">{tab.title}</span>
          {tab.dirty && (
            <button
              type="button"
              className="v5-wb-tab-save"
              aria-label={`Save ${tab.title}`}
              onClick={() => dispatch({ type: "clean-tab", id: tab.id })}
            >
              ●
            </button>
          )}
          <button
            type="button"
            className="v5-wb-tab-close"
            aria-label={`Close ${tab.title}`}
            onClick={() => dispatch({ type: "close-tab", id: tab.id })}
          >
            ×
          </button>
        </div>
      ))}
      {tabs.length === 0 && (
        <span className="v5-wb-tab-empty">No open resources</span>
      )}
    </div>
  );
}

export function Workbench({
  state,
  dispatch,
  specs,
  renderPanel,
  onSaveWorkspace,
}: WorkbenchProps) {
  const dragRef = useRef<ResizeSession | null>(null);
  const [dragging, setDragging] = useState(false);
  const [workspaceName, setWorkspaceName] = useState("main");
  const lookup = useMemo(() => specMap(specs), [specs]);
  const visibility = sideVisibility(state);
  const problems = useMemo(
    () => validateLayout(state.layout, specs),
    [state.layout, specs],
  );

  const onPointerMove = useCallback(
    (event: globalThis.PointerEvent) => {
      const session = dragRef.current;
      if (!session) return;
      const next = beginResize(session, event.clientX);
      dispatch({ type: "resize", side: next.side, size: next.size });
    },
    [dispatch],
  );

  useEffect(() => {
    if (!dragging) return;
    const stop = () => {
      dragRef.current = null;
      setDragging(false);
    };
    window.addEventListener("pointermove", onPointerMove);
    window.addEventListener("pointerup", stop);
    return () => {
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerup", stop);
    };
  }, [dragging, onPointerMove]);

  const start =
    (side: DockSide, size: number) =>
    (event: ReactPointerEvent<HTMLDivElement>) => {
      event.preventDefault();
      dragRef.current = { side, start: event.clientX, size };
      setDragging(true);
    };

  const gridStyle = useMemo(() => {
    const columns = [visibility.left ? `${state.layout.leftWidth}px` : "0px"];
    columns.push("minmax(320px, 1fr)");
    if (visibility.right) columns.push(`${state.layout.rightWidth}px`);
    return {
      gridTemplateColumns: columns.join(" "),
      gridTemplateRows: `minmax(0, 1fr) ${visibility.bottom ? `${state.layout.bottomHeight}px` : "0px"}`,
    };
  }, [
    visibility,
    state.layout.leftWidth,
    state.layout.rightWidth,
    state.layout.bottomHeight,
  ]);

  return (
    <div
      className={`v5-wb-shell${state.focusMode ? " is-focused" : ""}${dragging ? " is-resizing" : ""}`}
      data-v5-workbench="true"
    >
      <nav className="v5-wb-rail" aria-label="Primary">
        <span className="v5-wb-rail-mark" aria-hidden="true">
          V5
        </span>
        {specs.map((spec) => {
          const present = [
            ...state.layout.left,
            ...state.layout.center,
            ...state.layout.right,
            ...state.layout.bottom,
          ].includes(spec.id);
          return (
            <button
              type="button"
              key={spec.id}
              className="v5-wb-rail-button"
              title={spec.title}
              aria-label={spec.title}
              aria-pressed={present}
              onClick={() =>
                dispatch({ type: "toggle-panel", id: spec.id, side: spec.side })
              }
            >
              <span aria-hidden="true">{panelGlyph(spec.kind, spec.icon)}</span>
            </button>
          );
        })}
        <button
          type="button"
          className="v5-wb-rail-button"
          aria-label="Toggle focus mode"
          aria-pressed={state.focusMode}
          onClick={() => dispatch({ type: "focus", enabled: !state.focusMode })}
        >
          <span aria-hidden="true">◎</span>
        </button>
      </nav>

      <div className="v5-wb-header">
        <div className="v5-wb-header-title">
          <strong>Workbench</strong>
          <span className="v5-wb-summary">{workbenchSummary(state)}</span>
        </div>
        <div className="v5-wb-header-actions">
          <label className="v5-wb-name-field">
            <span className="v5-sr-only">Workspace name</span>
            <input
              value={workspaceName}
              onChange={(event) => setWorkspaceName(event.target.value)}
              aria-label="Workspace name"
            />
          </label>
          <button
            type="button"
            className="v5-wb-save"
            onClick={() => onSaveWorkspace?.(workspaceName)}
          >
            Save workspace
          </button>
        </div>
      </div>

      <div className="v5-wb-grid" style={gridStyle}>
        {visibility.left && (
          <div className="v5-wb-dock v5-wb-dock-left">
            {state.layout.left.map((id) => (
              <DockPanel
                key={id}
                id={id}
                spec={lookup.get(id)}
                active={state.layout.activeCenter === id}
                onActivate={() => dispatch({ type: "activate", id })}
              >
                {renderPanel(id)}
              </DockPanel>
            ))}
          </div>
        )}
        {visibility.left && (
          <div
            className="v5-wb-resizer v5-wb-resizer-x"
            role="separator"
            aria-label="Resize left dock"
            onPointerDown={start("left", state.layout.leftWidth)}
          />
        )}

        <div className="v5-wb-main">
          <TabStrip state={state} dispatch={dispatch} />
          <div className="v5-wb-center-stack">
            {state.layout.center.map((id) => (
              <DockPanel
                key={id}
                id={id}
                spec={lookup.get(id)}
                active={state.layout.activeCenter === id}
                onActivate={() => dispatch({ type: "activate", id })}
              >
                {renderPanel(id)}
              </DockPanel>
            ))}
          </div>
          {visibility.bottom && (
            <div
              className="v5-wb-resizer v5-wb-resizer-y"
              role="separator"
              aria-label="Resize bottom dock"
              onPointerDown={start("bottom", state.layout.bottomHeight)}
            />
          )}
          {visibility.bottom && (
            <div className="v5-wb-dock v5-wb-dock-bottom">
              {state.layout.bottom.map((id) => (
                <DockPanel
                  key={id}
                  id={id}
                  spec={lookup.get(id)}
                  active={false}
                  onActivate={() => dispatch({ type: "activate", id })}
                >
                  {renderPanel(id)}
                </DockPanel>
              ))}
            </div>
          )}
        </div>

        {visibility.right && (
          <div
            className="v5-wb-resizer v5-wb-resizer-x"
            role="separator"
            aria-label="Resize right dock"
            onPointerDown={start("right", state.layout.rightWidth)}
          />
        )}
        {visibility.right && (
          <div className="v5-wb-dock v5-wb-dock-right">
            {state.layout.right.map((id) => (
              <DockPanel
                key={id}
                id={id}
                spec={lookup.get(id)}
                active={false}
                onActivate={() => dispatch({ type: "activate", id })}
              >
                {renderPanel(id)}
              </DockPanel>
            ))}
          </div>
        )}
      </div>

      <footer className="v5-wb-status" aria-live="polite">
        <span>{dirtyCount(state)} unsaved</span>
        <span>
          {problems.length
            ? `${problems.length} layout issues`
            : "layout valid"}
        </span>
        <span>{dockKeys(state.layout).join(" · ")}</span>
      </footer>
    </div>
  );
}

export function workbenchAriaLabel(state: WorkbenchState): string {
  return `Workbench with ${state.tabs.length} tabs, revision ${state.revision}`;
}
