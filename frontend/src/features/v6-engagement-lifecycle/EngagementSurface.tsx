import {
  useCallback,
  useEffect,
  useMemo,
  useReducer,
  useRef,
  useState,
} from "react";

import { LocalEngagementClient, makeSeedEngagements } from "./api";
import {
  Board,
  DetailPane,
  Dialog,
  EmptyBoard,
  EngagementKindField,
  FilterBar,
  PriorityField,
  StateField,
  StatusBar,
  cardKeyAction,
  boardHelpText,
} from "./components";
import {
  boardColumns,
  boardMetrics,
  boardNextTick,
  boardSummary,
  boardTransitionOptions,
  canRedo,
  canUndo,
  detailTabLabel,
  engagementDigestMap,
  facetOwners,
  facetTags,
  initialBoardState,
  nextSelection,
  noticeSummary,
  previousSelection,
  reduceBoard,
  selectedDigest,
  selectedEngagement,
  visibleStateCounts,
  type BoardAction,
  type DetailTab,
  type DialogTarget,
  type ScopeDraftField,
} from "./state";
import { formatCount, formatTick, stateLabel } from "./format";
import {
  EngagementKind,
  EngagementState,
  MilestoneState,
  ObjectiveStatus,
  Priority,
  type Engagement,
  makeEngagement,
  validStates,
} from "./types";

import "./engagement.css";

export interface EngagementSurfaceProps {
  readonly client?: LocalEngagementClient;
  readonly initialEngagements?: readonly Engagement[];
  readonly initialTick?: number;
  readonly title?: string;
  readonly subtitle?: string;
  readonly onEngagementCreated?: (engagement: Engagement) => void;
}

export interface SurfaceShortcut {
  readonly key: string;
  readonly label: string;
  readonly description: string;
}

export const SURFACE_SHORTCUTS: readonly SurfaceShortcut[] = [
  { key: "/", label: "/", description: "Focus the search field" },
  {
    key: "escape",
    label: "Esc",
    description: "Close the detail pane or dialog",
  },
  { key: "arrowright", label: "Shift+→", description: "Focus the next card" },
  {
    key: "arrowleft",
    label: "Shift+←",
    description: "Focus the previous card",
  },
  { key: "undo", label: "Ctrl+Z", description: "Undo the last board change" },
  {
    key: "redo",
    label: "Ctrl+Shift+Z",
    description: "Redo the last board change",
  },
];

export function surfaceTitle(title?: string): string {
  return title?.trim() || "Engagement lifecycle";
}

export function surfaceSubtitle(subtitle?: string): string {
  return subtitle?.trim() || "Authorized work from draft through archive";
}

export function surfaceAriaLabel(title?: string): string {
  return `${surfaceTitle(title)} board`;
}

export function surfaceShortcutHint(key: string): string {
  const shortcut = SURFACE_SHORTCUTS.find(
    (item) => item.key === key.toLowerCase(),
  );
  return shortcut ? shortcut.description : "No shortcut assigned";
}

export function surfaceHeaderCounts(total: number, visible: number): string {
  return `${formatCount(visible)} of ${formatCount(total)} engagements`;
}

export function surfaceStateClass(state: EngagementState): string {
  return `v6-surface__column--${state.toLowerCase()}`;
}

export function surfaceDialogFields(
  target: Exclude<DialogTarget, null>,
): readonly string[] {
  switch (target) {
    case "scope":
      return [
        "kind",
        "value",
        "description",
        "priority",
        "includes",
        "excludes",
      ];
    case "transition":
      return ["state", "reason", "forced"];
    case "new":
      return ["title", "kind", "owner", "priority"];
    case "confirm":
      return ["confirm"];
    default:
      return [];
  }
}

export function surfaceTargetOptions(
  engagement: Engagement | null,
): readonly EngagementState[] {
  if (!engagement) return validStates();
  return boardTransitionOptions(engagement);
}

export function surfaceTickLabel(tick: number): string {
  return `Clock ${formatTick(tick)}`;
}

export function surfaceBoardHint(filtered: boolean, count: number): string {
  if (count === 0) return "Board is empty";
  return filtered ? `${count} filtered engagements` : `${count} engagements`;
}

export function surfaceDetailHeading(tab: DetailTab, title: string): string {
  return `${detailTabLabel(tab)} for ${title}`;
}

export function surfaceNewEngagement(
  title: string,
  kind: EngagementKind,
  owner: string,
  priority: Priority,
  tick: number,
): Engagement {
  return makeEngagement({
    id: `eng-${String(tick).padStart(6, "0")}`,
    title,
    kind,
    state: EngagementState.DRAFT,
    owner,
    createdTick: tick,
    updatedTick: tick,
    tags: [priority.toLowerCase()],
  });
}

export function surfaceKeyboardAction(
  key: string,
  ctrlKey: boolean,
  shiftKey: boolean,
  target: DialogTarget,
): "undo" | "redo" | "search" | "close" | "next" | "previous" | null {
  if (target !== null) {
    return key === "Escape" ? "close" : null;
  }
  if (ctrlKey && key.toLowerCase() === "z") {
    return shiftKey ? "redo" : "undo";
  }
  if (key === "/") return "search";
  if (key === "Escape") return "close";
  const card = cardKeyAction(key, shiftKey);
  if (card === "next" || card === "previous") return card;
  return null;
}

export function surfaceScopeDraftField(field: ScopeDraftField): string {
  return field;
}

export function surfaceNoticeKind(kind: string): string {
  if (kind === "error" || kind === "warning") return "attention";
  return "ok";
}

export function EngagementSurface({
  client,
  initialEngagements,
  initialTick = 0,
  title,
  subtitle,
  onEngagementCreated,
}: EngagementSurfaceProps) {
  const seed = useMemo(
    () => initialEngagements ?? makeSeedEngagements(6),
    [initialEngagements],
  );
  const [state, dispatch] = useReducer(reduceBoard, seed, (engagements) =>
    initialBoardState(engagements, { currentTick: initialTick }),
  );
  const [focusedId, setFocusedId] = useState<string | null>(state.selectedId);
  const [newTitle, setNewTitle] = useState("");
  const [newOwner, setNewOwner] = useState("");
  const [newKind, setNewKind] = useState(EngagementKind.PENTEST);
  const [newPriority, setNewPriority] = useState(Priority.MEDIUM);
  const [transitionState, setTransitionState] = useState(
    EngagementState.ACTIVE,
  );
  const [transitionReason, setTransitionReason] = useState("");
  const [forceTransition, setForceTransition] = useState(false);
  const searchHint = "Scope changes are audited locally.";
  const searchRef = useRef<HTMLInputElement | null>(null);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const apiClient = useMemo(
    () => client ?? new LocalEngagementClient(),
    [client],
  );

  useEffect(() => {
    let active = true;
    apiClient
      .list()
      .then((engagements) => {
        if (active && engagements.length > 0) {
          dispatch({ type: "hydrate", engagements, tick: initialTick });
        }
      })
      .catch(() => {
        if (active)
          dispatch({
            type: "push-notice",
            kind: "warning",
            message: "local list unavailable",
          });
      });
    return () => {
      active = false;
    };
  }, [apiClient, initialTick]);

  useEffect(() => {
    if (focusedId !== null && focusedId !== state.selectedId) return;
    if (state.selectedId !== null) setFocusedId(state.selectedId);
  }, [state.selectedId, focusedId]);

  const handleAction = useCallback((action: BoardAction) => {
    dispatch(action);
  }, []);

  const handleSelect = useCallback((id: string) => {
    dispatch({ type: "select", id });
    setFocusedId(id);
  }, []);

  const handleOpen = useCallback((id: string) => {
    dispatch({ type: "select", id });
    dispatch({ type: "set-detail-tab", value: "overview" });
    setFocusedId(id);
  }, []);

  const handleFocusCard = useCallback((id: string) => {
    setFocusedId(id);
  }, []);

  const handleSearch = useCallback((value: string) => {
    dispatch({ type: "set-search", value });
  }, []);

  const handleAddScope = useCallback(() => {
    const tick = boardNextTick(state);
    dispatch({ type: "add-scope-entry", tick });
    if (state.selectedId) {
      void apiClient.scope(state.selectedId, "list").catch(() =>
        dispatch({
          type: "push-notice",
          kind: "info",
          message: "scope stored locally",
        }),
      );
    }
  }, [apiClient, state]);

  const handleRemoveScope = useCallback(
    (scopeId: string) => {
      dispatch({
        type: "remove-scope-entry",
        scopeId,
        tick: boardNextTick(state),
      });
    },
    [state],
  );

  const handleObjectiveStatus = useCallback(
    (objectiveId: string, status: ObjectiveStatus) => {
      if (!state.selectedId) return;
      const tick = boardNextTick(state);
      dispatch({
        type: "set-objective-status",
        engagementId: state.selectedId,
        objectiveId,
        status,
        tick,
      });
      void apiClient
        .objectives(state.selectedId, "set", { objectiveId, status })
        .catch(() =>
          dispatch({
            type: "push-notice",
            kind: "info",
            message: "status stored locally",
          }),
        );
    },
    [apiClient, state],
  );

  const handleMilestoneState = useCallback(
    (milestoneId: string, milestoneState: MilestoneState) => {
      if (!state.selectedId) return;
      const tick = boardNextTick(state);
      dispatch({
        type: "set-milestone-state",
        engagementId: state.selectedId,
        milestoneId,
        state: milestoneState,
        tick,
      });
      void apiClient
        .milestones(state.selectedId, "set", {
          milestoneId,
          state: milestoneState,
        })
        .catch(() =>
          dispatch({
            type: "push-notice",
            kind: "info",
            message: "milestone stored locally",
          }),
        );
    },
    [apiClient, state],
  );

  const handleTransition = useCallback(() => {
    if (!state.selectedId) return;
    const tick = boardNextTick(state);
    dispatch({
      type: "transition",
      engagementId: state.selectedId,
      toState: transitionState,
      tick,
      actor: "local-user",
      reason: transitionReason,
      forced: forceTransition,
    });
    void apiClient
      .transition(state.selectedId, transitionState, {
        actor: "local-user",
        reason: transitionReason,
        forced: forceTransition,
      })
      .catch(() =>
        dispatch({
          type: "push-notice",
          kind: "warning",
          message: "remote transition rejected",
        }),
      );
    setTransitionReason("");
    setForceTransition(false);
  }, [apiClient, forceTransition, state, transitionReason, transitionState]);

  const handleCreate = useCallback(() => {
    const trimmed = newTitle.trim();
    if (trimmed.length === 0) {
      dispatch({
        type: "push-notice",
        kind: "error",
        message: "title is required",
      });
      return;
    }
    const tick = boardNextTick(state);
    const engagement = surfaceNewEngagement(
      trimmed,
      newKind,
      newOwner,
      newPriority,
      tick,
    );
    dispatch({
      type: "hydrate",
      engagements: [...state.engagements, engagement],
      tick,
    });
    dispatch({ type: "select", id: engagement.id });
    setNewTitle("");
    setNewOwner("");
    onEngagementCreated?.(engagement);
  }, [newKind, newOwner, newPriority, newTitle, onEngagementCreated, state]);

  const handleUndo = useCallback(() => dispatch({ type: "undo" }), []);
  const handleRedo = useCallback(() => dispatch({ type: "redo" }), []);
  const handleReset = useCallback(() => dispatch({ type: "reset-query" }), []);
  const handleCloseDetail = useCallback(
    () => dispatch({ type: "toggle-detail" }),
    [],
  );
  const handleCloseDialog = useCallback(
    () => dispatch({ type: "close-dialog" }),
    [],
  );

  useEffect(() => {
    const listener = (event: KeyboardEvent) => {
      const action = surfaceKeyboardAction(
        event.key,
        event.ctrlKey || event.metaKey,
        event.shiftKey,
        state.dialog,
      );
      if (action === "undo") {
        event.preventDefault();
        handleUndo();
      } else if (action === "redo") {
        event.preventDefault();
        handleRedo();
      } else if (action === "search") {
        event.preventDefault();
        searchRef.current?.focus();
      } else if (action === "close") {
        event.preventDefault();
        if (state.dialog !== null) handleCloseDialog();
        else if (state.detailOpen) handleCloseDetail();
      } else if (action === "next") {
        event.preventDefault();
        const id = nextSelection(state);
        if (id) handleFocusCard(id);
      } else if (action === "previous") {
        event.preventDefault();
        const id = previousSelection(state);
        if (id) handleFocusCard(id);
      }
    };
    window.addEventListener("keydown", listener);
    return () => window.removeEventListener("keydown", listener);
  }, [
    handleCloseDialog,
    handleCloseDetail,
    handleFocusCard,
    handleRedo,
    handleUndo,
    state,
  ]);

  useEffect(() => {
    const input = document.getElementById("v6-filter-search");
    if (input instanceof HTMLInputElement) searchRef.current = input;
  }, []);

  const digests = useMemo(() => engagementDigestMap(state), [state]);
  const columns = useMemo(() => boardColumns(state), [state]);
  const counts = useMemo(() => visibleStateCounts(state), [state]);
  const metrics = useMemo(() => boardMetrics(state), [state]);
  const tags = useMemo(() => facetTags(state), [state]);
  const owners = useMemo(() => facetOwners(state), [state]);
  const digest = useMemo(() => selectedDigest(state), [state]);
  const engagement = useMemo(() => selectedEngagement(state), [state]);
  const targets = useMemo(() => surfaceTargetOptions(engagement), [engagement]);

  const handleScopeDraft = useCallback(
    (field: ScopeDraftField, value: string) => {
      dispatch({ type: "set-scope-draft", field, value });
    },
    [],
  );

  const boardRegion = columns.every(
    (column) => column.engagements.length === 0,
  ) ? (
    <EmptyBoard
      filtered={metrics.filtered > 0}
      onReset={handleReset}
      onCreate={() => dispatch({ type: "open-dialog", target: "new" })}
    />
  ) : (
    <Board
      columns={columns}
      digests={digests}
      selectedId={state.selectedId}
      focusedId={focusedId}
      onSelect={handleSelect}
      onOpen={handleOpen}
      onFocusCard={handleFocusCard}
    />
  );

  return (
    <div
      className={`v6-surface${state.detailOpen && engagement ? " v6-surface--split" : ""}`}
      ref={rootRef}
      data-density="comfortable"
      aria-label={surfaceAriaLabel(title)}
    >
      <header className="v6-surface__header">
        <div className="v6-surface__heading">
          <p className="v6-surface__eyebrow">v6 · lifecycle</p>
          <h1 className="v6-surface__title">{surfaceTitle(title)}</h1>
          <p className="v6-surface__subtitle">{surfaceSubtitle(subtitle)}</p>
        </div>
        <div className="v6-surface__header-actions">
          <span className="v6-surface__count">
            {surfaceHeaderCounts(metrics.total, metrics.visible)}
          </span>
          <button
            className="v6-el-button v6-el-button--ghost"
            type="button"
            onClick={() => dispatch({ type: "open-dialog", target: "new" })}
          >
            New engagement
          </button>
          <button
            className="v6-el-button v6-el-button--ghost"
            type="button"
            aria-pressed={state.detailOpen}
            onClick={() => dispatch({ type: "toggle-detail" })}
            disabled={!engagement}
          >
            Details
          </button>
        </div>
      </header>

      <div className="v6-surface__toolbar">
        <p className="v6-surface__help">{boardHelpText()}</p>
        <p className="v6-surface__clock">
          {surfaceTickLabel(state.currentTick)}
        </p>
        <ul className="v6-surface__states" aria-label="Lifecycle summary">
          {validStates().map((value) => (
            <li key={value} className={surfaceStateClass(value)}>
              <span className="v6-surface__state-name">
                {stateLabel(value)}
              </span>
              <span className="v6-surface__state-count">
                {formatCount(counts[value])}
              </span>
            </li>
          ))}
        </ul>
      </div>

      <FilterBar
        query={state.query}
        tags={tags}
        owners={owners}
        groupBy={state.groupBy}
        counts={counts}
        onSearch={handleSearch}
        onToggleState={(value) => handleAction({ type: "toggle-state", value })}
        onToggleKind={(value) => handleAction({ type: "toggle-kind", value })}
        onTogglePriority={(value) =>
          handleAction({ type: "toggle-priority", value })
        }
        onToggleTag={(value) => handleAction({ type: "toggle-tag", value })}
        onSort={(value) => handleAction({ type: "set-sort", value })}
        onDirection={(value) => handleAction({ type: "set-direction", value })}
        onGroupBy={(value) => handleAction({ type: "set-group-by", value })}
        onReset={handleReset}
      />

      <main className="v6-surface__main">
        <section className="v6-surface__board-region" aria-label="Board">
          <p className="v6-surface__board-hint" aria-live="polite">
            {surfaceBoardHint(metrics.filtered > 0, metrics.visible)}
          </p>
          {boardRegion}
        </section>
        {state.detailOpen && engagement && digest ? (
          <div className="v6-surface__detail-region">
            <DetailPane
              engagement={engagement}
              digest={digest}
              tab={state.detailTab}
              currentTick={state.currentTick}
              scopeDraft={state.scopeDraft}
              onTabChange={(value) =>
                handleAction({ type: "set-detail-tab", value })
              }
              onClose={handleCloseDetail}
              onScopeDraftChange={handleScopeDraft}
              onAddScope={handleAddScope}
              onRemoveScope={handleRemoveScope}
              onObjectiveStatus={handleObjectiveStatus}
              onMilestoneState={handleMilestoneState}
              onTransition={() =>
                dispatch({ type: "open-dialog", target: "transition" })
              }
            />
          </div>
        ) : null}
      </main>

      <Dialog
        open={state.dialog === "new"}
        target="new"
        onClose={handleCloseDialog}
      >
        <form
          className="v6-el-form"
          onSubmit={(event) => {
            event.preventDefault();
            handleCreate();
            handleCloseDialog();
          }}
        >
          <label className="v6-el-field" htmlFor="v6-new-title">
            <span className="v6-el-field__label">Title</span>
            <input
              id="v6-new-title"
              className="v6-el-field__control"
              value={newTitle}
              onChange={(event) => setNewTitle(event.target.value)}
              required
            />
          </label>
          <label className="v6-el-field" htmlFor="v6-new-owner">
            <span className="v6-el-field__label">Owner</span>
            <input
              id="v6-new-owner"
              className="v6-el-field__control"
              value={newOwner}
              onChange={(event) => setNewOwner(event.target.value)}
              placeholder="owner@local.invalid"
            />
          </label>
          <EngagementKindField value={newKind} onChange={setNewKind} />
          <PriorityField value={newPriority} onChange={setNewPriority} />
          <div className="v6-el-form__actions">
            <button
              className="v6-el-button v6-el-button--primary"
              type="submit"
            >
              Create draft
            </button>
            <button
              className="v6-el-button v6-el-button--ghost"
              type="button"
              onClick={handleCloseDialog}
            >
              Cancel
            </button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={state.dialog === "transition"}
        target="transition"
        onClose={handleCloseDialog}
      >
        <form
          className="v6-el-form"
          onSubmit={(event) => {
            event.preventDefault();
            handleTransition();
          }}
        >
          <StateField value={transitionState} onChange={setTransitionState} />
          <label className="v6-el-field" htmlFor="v6-transition-reason">
            <span className="v6-el-field__label">Reason</span>
            <textarea
              id="v6-transition-reason"
              className="v6-el-field__control"
              value={transitionReason}
              onChange={(event) => setTransitionReason(event.target.value)}
              rows={3}
            />
          </label>
          <label className="v6-el-check" htmlFor="v6-transition-forced">
            <input
              id="v6-transition-forced"
              type="checkbox"
              checked={forceTransition}
              onChange={(event) => setForceTransition(event.target.checked)}
            />
            <span>Force transition and require review</span>
          </label>
          <ul
            className="v6-el-form__options"
            aria-label="Available target states"
          >
            {targets.map((value) => (
              <li key={value}>{stateLabel(value)}</li>
            ))}
          </ul>
          <div className="v6-el-form__actions">
            <button
              className="v6-el-button v6-el-button--primary"
              type="submit"
            >
              Apply transition
            </button>
            <button
              className="v6-el-button v6-el-button--ghost"
              type="button"
              onClick={handleCloseDialog}
            >
              Cancel
            </button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={state.dialog === "scope"}
        target="scope"
        onClose={handleCloseDialog}
      >
        <p className="v6-el-dialog__hint">{searchHint}</p>
        <button
          className="v6-el-button v6-el-button--primary"
          type="button"
          onClick={handleAddScope}
        >
          Add current draft to selection
        </button>
      </Dialog>

      <StatusBar
        text={boardSummary(state)}
        notice={noticeSummary(state)}
        canUndo={canUndo(state)}
        canRedo={canRedo(state)}
        onUndo={handleUndo}
        onRedo={handleRedo}
      />
    </div>
  );
}

export function surfaceActivitySummary(
  entries: readonly ActivityEntryLike[],
): string {
  return `${formatCount(entries.length)} audit lines`;
}

type ActivityEntryLike = { readonly id: string; readonly tick: number };
