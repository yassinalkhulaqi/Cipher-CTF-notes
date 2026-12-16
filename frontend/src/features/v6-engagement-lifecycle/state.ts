import {
  EngagementKind,
  EngagementState,
  MilestoneState,
  ObjectiveStatus,
  Priority,
  ScopeKind,
  type ActivityEntry,
  type Engagement,
  type EngagementDigest,
  type EngagementQuery,
  type Milestone,
  type Objective,
  type ScopeEntry,
  type StateTransition,
  activityFromJson,
  coerceKind,
  coerceMilestoneState,
  coercePriority,
  coerceScopeKind,
  coerceSortDirection,
  coerceSortKey,
  coerceState,
  defaultQuery,
  digestEngagement,
  engagementObjectiveById,
  engagementWithActivity,
  engagementWithFields,
  engagementWithMilestones,
  engagementWithObjectives,
  engagementWithScope,
  engagementWithTransition,
  isJsonRecord,
  makeActivityEntry,
  makeEngagement,
  makeMilestone as makeDomainMilestone,
  makeObjective,
  milestoneFromJson,
  makeScopeEntry,
  makeStateTransition,
  milestoneWithState,
  normalizeEmail,
  normalizeToken,
  objectiveWithStatus,
  paginateEngagements,
  priorityWeight,
  queryEngagements,
  queryFilterCount,
  queryFacetOwners,
  queryFacetTags,
  readInt,
  readStr,
  scopeEntryLabel,
  stateLabel,
  stateRank,
  uniqueStrings,
  validKinds,
  validPriorities,
  validStates,
} from "./types";

export type GroupBy = "state" | "kind" | "owner" | "priority" | "none";

export type DetailTab =
  | "overview"
  | "scope"
  | "objectives"
  | "milestones"
  | "activity"
  | "evidence"
  | "report";

export type DialogTarget = "scope" | "transition" | "new" | "confirm" | null;

export type NoticeKind = "info" | "success" | "warning" | "error";

export interface Notice {
  readonly id: string;
  readonly kind: NoticeKind;
  readonly message: string;
  readonly tick: number;
}

export interface ScopeDraft {
  readonly kind: ScopeKind;
  readonly value: string;
  readonly description: string;
  readonly priority: Priority;
  readonly includes: string;
  readonly excludes: string;
}

export interface BoardSnapshot {
  readonly engagements: readonly Engagement[];
  readonly selectedId: string | null;
  readonly query: EngagementQuery;
  readonly groupBy: GroupBy;
  readonly detailTab: DetailTab;
  readonly detailOpen: boolean;
  readonly scopeDraft: ScopeDraft;
  readonly currentTick: number;
  readonly dialog: DialogTarget;
}

export interface BoardState extends BoardSnapshot {
  readonly past: readonly BoardSnapshot[];
  readonly future: readonly BoardSnapshot[];
  readonly revision: number;
  readonly lastAction: string;
  readonly notices: readonly Notice[];
}

export type ScopeDraftField =
  | "kind"
  | "value"
  | "description"
  | "priority"
  | "includes"
  | "excludes";

export type BoardAction =
  | {
      readonly type: "hydrate";
      readonly engagements: readonly Engagement[];
      readonly tick?: number;
    }
  | { readonly type: "select"; readonly id: string | null }
  | { readonly type: "select-index"; readonly index: number }
  | { readonly type: "clear-selection" }
  | { readonly type: "set-search"; readonly value: string }
  | { readonly type: "set-states"; readonly values: readonly EngagementState[] }
  | { readonly type: "toggle-state"; readonly value: EngagementState }
  | { readonly type: "set-kinds"; readonly values: readonly EngagementKind[] }
  | { readonly type: "toggle-kind"; readonly value: EngagementKind }
  | { readonly type: "set-priorities"; readonly values: readonly Priority[] }
  | { readonly type: "toggle-priority"; readonly value: Priority }
  | { readonly type: "set-tags"; readonly values: readonly string[] }
  | { readonly type: "toggle-tag"; readonly value: string }
  | { readonly type: "set-owners"; readonly values: readonly string[] }
  | { readonly type: "set-sort"; readonly value: EngagementQuery["sort"] }
  | {
      readonly type: "set-direction";
      readonly value: EngagementQuery["direction"];
    }
  | { readonly type: "set-page"; readonly value: number }
  | { readonly type: "set-per-page"; readonly value: number }
  | { readonly type: "set-group-by"; readonly value: GroupBy }
  | { readonly type: "set-detail-tab"; readonly value: DetailTab }
  | { readonly type: "toggle-detail" }
  | { readonly type: "set-include-archived"; readonly value: boolean }
  | { readonly type: "reset-query" }
  | {
      readonly type: "set-scope-draft";
      readonly field: ScopeDraftField;
      readonly value: string;
    }
  | { readonly type: "reset-scope-draft" }
  | { readonly type: "add-scope-entry"; readonly tick: number }
  | {
      readonly type: "remove-scope-entry";
      readonly scopeId: string;
      readonly tick: number;
    }
  | {
      readonly type: "set-objective-status";
      readonly engagementId: string;
      readonly objectiveId: string;
      readonly status: ObjectiveStatus;
      readonly tick: number;
      readonly reason?: string;
    }
  | {
      readonly type: "set-milestone-state";
      readonly engagementId: string;
      readonly milestoneId: string;
      readonly state: MilestoneState;
      readonly tick: number;
    }
  | {
      readonly type: "append-activity";
      readonly engagementId: string;
      readonly entry: ActivityEntry;
    }
  | {
      readonly type: "transition";
      readonly engagementId: string;
      readonly toState: EngagementState;
      readonly tick: number;
      readonly actor: string;
      readonly reason?: string;
      readonly forced?: boolean;
    }
  | {
      readonly type: "update-engagement";
      readonly id: string;
      readonly changes: Partial<Engagement>;
    }
  | {
      readonly type: "open-dialog";
      readonly target: Exclude<DialogTarget, null>;
    }
  | { readonly type: "close-dialog" }
  | {
      readonly type: "push-notice";
      readonly kind: NoticeKind;
      readonly message: string;
    }
  | { readonly type: "dismiss-notice"; readonly id: string }
  | { readonly type: "undo" }
  | { readonly type: "redo" }
  | { readonly type: "reset" };

export const HISTORY_LIMIT = 80;

export const DETAIL_TABS: readonly DetailTab[] = [
  "overview",
  "scope",
  "objectives",
  "milestones",
  "activity",
  "evidence",
  "report",
];

export const GROUP_OPTIONS: readonly {
  readonly value: GroupBy;
  readonly label: string;
}[] = [
  { value: "state", label: "Lifecycle state" },
  { value: "kind", label: "Engagement kind" },
  { value: "owner", label: "Owner" },
  { value: "priority", label: "Priority band" },
  { value: "none", label: "No grouping" },
];

export function initialScopeDraft(
  overrides: Partial<ScopeDraft> = {},
): ScopeDraft {
  return {
    kind: overrides.kind ?? ScopeKind.DOMAIN,
    value: overrides.value ?? "",
    description: overrides.description ?? "",
    priority: overrides.priority ?? Priority.MEDIUM,
    includes: overrides.includes ?? "",
    excludes: overrides.excludes ?? "",
  };
}

export function initialBoardState(
  engagements: readonly Engagement[] = [],
  overrides: Partial<BoardSnapshot> = {},
): BoardState {
  return {
    engagements: engagements.slice(),
    selectedId: overrides.selectedId ?? engagements[0]?.id ?? null,
    query: overrides.query ?? defaultQuery(),
    groupBy: overrides.groupBy ?? "state",
    detailTab: overrides.detailTab ?? "overview",
    detailOpen: overrides.detailOpen ?? false,
    scopeDraft: overrides.scopeDraft ?? initialScopeDraft(),
    currentTick: overrides.currentTick ?? 0,
    dialog: overrides.dialog ?? null,
    past: [],
    future: [],
    revision: 1,
    lastAction: "initial",
    notices: [],
  };
}

export function boardSnapshot(state: BoardState): BoardSnapshot {
  return {
    engagements: state.engagements.slice(),
    selectedId: state.selectedId,
    query: state.query,
    groupBy: state.groupBy,
    detailTab: state.detailTab,
    detailOpen: state.detailOpen,
    scopeDraft: state.scopeDraft,
    currentTick: state.currentTick,
    dialog: state.dialog,
  };
}

export function restoreSnapshot(
  snapshot: BoardSnapshot,
  state: BoardState,
  label: string,
): BoardState {
  return {
    ...snapshot,
    engagements: snapshot.engagements.slice(),
    past: state.past,
    future: state.future,
    revision: state.revision + 1,
    lastAction: label,
    notices: state.notices,
  };
}

export function commitBoard(
  state: BoardState,
  patch: Partial<BoardSnapshot>,
  label: string,
): BoardState {
  const past = [...state.past, boardSnapshot(state)];
  return {
    ...state,
    ...patch,
    past: past.slice(-HISTORY_LIMIT),
    future: [],
    revision: state.revision + 1,
    lastAction: label,
  };
}

export function makeNotice(
  kind: NoticeKind,
  message: string,
  tick: number,
  revision: number,
): Notice {
  return {
    id: `${formatNoticeId(kind, tick, revision)}`,
    kind,
    message,
    tick,
  };
}

export function formatNoticeId(
  kind: NoticeKind,
  tick: number,
  revision: number,
): string {
  return `${kind}-${Math.max(0, Math.floor(tick))}-${revision}`;
}

export function withNotice(
  state: BoardState,
  kind: NoticeKind,
  message: string,
): BoardState {
  const notice = makeNotice(
    kind,
    message,
    state.currentTick,
    state.revision + 1,
  );
  return {
    ...state,
    notices: [...state.notices, notice].slice(-20),
    lastAction: message,
  };
}

function updateQuery(
  state: BoardState,
  query: EngagementQuery,
  label: string,
): BoardState {
  return commitBoard(state, { query }, label);
}

function updateEngagementById(
  state: BoardState,
  id: string,
  transform: (engagement: Engagement) => Engagement,
  label: string,
): BoardState {
  let changed = false;
  const engagements = state.engagements.map((engagement) => {
    if (engagement.id !== id) return engagement;
    const next = transform(engagement);
    if (next !== engagement) changed = true;
    return next;
  });
  if (!changed) return state;
  return commitBoard(state, { engagements }, label);
}

export function reduceBoard(
  state: BoardState,
  action: BoardAction,
): BoardState {
  switch (action.type) {
    case "hydrate":
      return {
        ...state,
        engagements: action.engagements.slice(),
        currentTick: action.tick ?? state.currentTick,
        past: [],
        future: [],
        revision: state.revision + 1,
        lastAction: "hydrate",
      };
    case "select":
      return commitBoard(
        state,
        {
          selectedId: action.id,
          detailOpen: action.id === null ? false : state.detailOpen,
        },
        "select",
      );
    case "select-index": {
      const visible = visibleEngagements(state);
      const index = Math.min(Math.max(0, action.index), visible.length - 1);
      const chosen = visible[index];
      if (!chosen)
        return commitBoard(state, { selectedId: null }, "select-index");
      return commitBoard(state, { selectedId: chosen.id }, "select-index");
    }
    case "clear-selection":
      return commitBoard(
        state,
        { selectedId: null, detailOpen: false },
        "clear-selection",
      );
    case "set-search":
      return updateQuery(
        state,
        { ...state.query, search: action.value },
        "set-search",
      );
    case "set-states":
      return updateQuery(
        state,
        { ...state.query, states: action.values.slice() },
        "set-states",
      );
    case "toggle-state": {
      const present = state.query.states.includes(action.value);
      const states = present
        ? state.query.states.filter((item) => item !== action.value)
        : [...state.query.states, action.value].sort(
            (a, b) => stateRank(a) - stateRank(b),
          );
      return updateQuery(state, { ...state.query, states }, "toggle-state");
    }
    case "set-kinds":
      return updateQuery(
        state,
        { ...state.query, kinds: action.values.slice() },
        "set-kinds",
      );
    case "toggle-kind": {
      const present = state.query.kinds.includes(action.value);
      const kinds = present
        ? state.query.kinds.filter((item) => item !== action.value)
        : [...state.query.kinds, action.value].sort((a, b) =>
            a.localeCompare(b),
          );
      return updateQuery(state, { ...state.query, kinds }, "toggle-kind");
    }
    case "set-priorities":
      return updateQuery(
        state,
        { ...state.query, priorities: action.values.slice() },
        "set-priorities",
      );
    case "toggle-priority": {
      const present = state.query.priorities.includes(action.value);
      const priorities = present
        ? state.query.priorities.filter((item) => item !== action.value)
        : [...state.query.priorities, action.value].sort(
            (a, b) => priorityWeight(a) - priorityWeight(b),
          );
      return updateQuery(
        state,
        { ...state.query, priorities },
        "toggle-priority",
      );
    }
    case "set-tags":
      return updateQuery(
        state,
        { ...state.query, tags: uniqueStrings(action.values) },
        "set-tags",
      );
    case "toggle-tag": {
      const tag = normalizeToken(action.value);
      const tags = state.query.tags.includes(tag)
        ? state.query.tags.filter((item) => item !== tag)
        : [...state.query.tags, tag];
      return updateQuery(state, { ...state.query, tags }, "toggle-tag");
    }
    case "set-owners":
      return updateQuery(
        state,
        { ...state.query, owners: action.values.map(normalizeEmail) },
        "set-owners",
      );
    case "set-sort":
      return updateQuery(
        state,
        { ...state.query, sort: coerceSortKey(action.value) },
        "set-sort",
      );
    case "set-direction":
      return updateQuery(
        state,
        { ...state.query, direction: coerceSortDirection(action.value) },
        "set-direction",
      );
    case "set-page":
      return updateQuery(
        state,
        { ...state.query, page: Math.max(1, Math.floor(action.value)) },
        "set-page",
      );
    case "set-per-page":
      return updateQuery(
        state,
        {
          ...state.query,
          perPage: Math.min(250, Math.max(1, Math.floor(action.value))),
        },
        "set-per-page",
      );
    case "set-group-by":
      return commitBoard(state, { groupBy: action.value }, "set-group-by");
    case "set-detail-tab":
      return commitBoard(
        state,
        { detailTab: action.value, detailOpen: true },
        "set-detail-tab",
      );
    case "toggle-detail":
      return commitBoard(
        state,
        { detailOpen: !state.detailOpen },
        "toggle-detail",
      );
    case "set-include-archived":
      return updateQuery(
        state,
        { ...state.query, includeArchived: action.value },
        "set-include-archived",
      );
    case "reset-query":
      return updateQuery(state, defaultQuery(), "reset-query");
    case "set-scope-draft":
      return commitBoard(
        state,
        {
          scopeDraft: setScopeDraftField(
            state.scopeDraft,
            action.field,
            action.value,
          ),
        },
        "set-scope-draft",
      );
    case "reset-scope-draft":
      return commitBoard(
        state,
        { scopeDraft: initialScopeDraft() },
        "reset-scope-draft",
      );
    case "add-scope-entry": {
      const errors = scopeDraftErrors(state.scopeDraft);
      if (errors.length > 0) return withNotice(state, "error", errors[0]);
      if (state.selectedId === null) {
        return withNotice(state, "warning", "select an engagement first");
      }
      const entry = scopeDraftEntry(state.scopeDraft, action.tick);
      const snapshot: Partial<BoardSnapshot> = {
        scopeDraft: initialScopeDraft(),
      };
      const committed = commitBoard(state, snapshot, "add-scope-entry");
      return withNotice(
        updateEngagementById(
          committed,
          state.selectedId,
          (engagement) =>
            engagementWithScope(
              engagement,
              [...engagement.scope, entry],
              action.tick,
            ),
          "add-scope-entry",
        ),
        "success",
        `scope entry ${scopeEntryLabel(entry)} added`,
      );
    }
    case "remove-scope-entry": {
      if (state.selectedId === null)
        return withNotice(state, "warning", "no selection");
      const removed = state.engagements
        .find((item) => item.id === state.selectedId)
        ?.scope.find((item) => item.id === action.scopeId);
      return withNotice(
        updateEngagementById(
          state,
          state.selectedId,
          (engagement) =>
            engagementWithScope(
              engagement,
              engagement.scope.filter((item) => item.id !== action.scopeId),
              action.tick,
            ),
          "remove-scope-entry",
        ),
        "info",
        removed
          ? `scope entry ${scopeEntryLabel(removed)} removed`
          : "scope entry removed",
      );
    }
    case "set-objective-status": {
      if (state.selectedId !== action.engagementId) return state;
      return withNotice(
        updateEngagementById(
          state,
          action.engagementId,
          (engagement) => {
            const objective = engagementObjectiveById(
              engagement,
              action.objectiveId,
            );
            if (!objective) return engagement;
            const next = objectiveWithStatus(
              objective,
              action.status,
              action.tick,
              action.reason ?? "",
            );
            return engagementWithObjectives(
              engagement,
              engagement.objectives.map((item) =>
                item.id === next.id ? next : item,
              ),
              action.tick,
            );
          },
          "set-objective-status",
        ),
        "info",
        `objective moved to ${action.status}`,
      );
    }
    case "set-milestone-state": {
      if (state.selectedId !== action.engagementId) return state;
      return withNotice(
        updateEngagementById(
          state,
          action.engagementId,
          (engagement) => {
            const milestone = engagement.milestones.find(
              (item) => item.id === action.milestoneId,
            );
            if (!milestone) return engagement;
            const next = milestoneWithState(
              milestone,
              action.state,
              action.tick,
            );
            return engagementWithMilestones(
              engagement,
              engagement.milestones.map((item) =>
                item.id === next.id ? next : item,
              ),
              action.tick,
            );
          },
          "set-milestone-state",
        ),
        "info",
        `milestone moved to ${action.state}`,
      );
    }
    case "append-activity":
      return updateEngagementById(
        state,
        action.engagementId,
        (engagement) => engagementWithActivity(engagement, action.entry),
        "append-activity",
      );
    case "transition": {
      const engagement = state.engagements.find(
        (item) => item.id === action.engagementId,
      );
      if (!engagement || engagement.state === action.toState) return state;
      const transition: StateTransition = makeStateTransition({
        id: `tr-${action.engagementId}-${action.tick}`,
        engagementId: action.engagementId,
        fromState: engagement.state,
        toState: action.toState,
        tick: action.tick,
        actor: action.actor,
        reason: action.reason ?? "",
        forced: action.forced ?? false,
        requestId: `req-${action.tick}`,
      });
      const activity = makeActivityEntry({
        id: `ac-${action.engagementId}-${action.tick}`,
        tick: action.tick,
        actor: action.actor,
        action: action.forced ? "forced_transition" : "transition",
        detail: `${engagement.state} to ${action.toState}`,
        requestId: transition.requestId,
      });
      const withTransition = engagementWithTransition(engagement, transition);
      const next = withNotice(
        updateEngagementById(
          state,
          action.engagementId,
          () => engagementWithActivity(withTransition, activity),
          "transition",
        ),
        action.forced ? "warning" : "success",
        `${engagement.state} → ${action.toState}`,
      );
      return commitBoard(next, { dialog: null }, "transition-close-dialog");
    }
    case "update-engagement":
      return updateEngagementById(
        state,
        action.id,
        (engagement) => engagementWithFields(engagement, action.changes),
        "update-engagement",
      );
    case "open-dialog":
      return commitBoard(state, { dialog: action.target }, "open-dialog");
    case "close-dialog":
      return commitBoard(state, { dialog: null }, "close-dialog");
    case "push-notice":
      return withNotice(state, action.kind, action.message);
    case "dismiss-notice":
      return {
        ...state,
        notices: state.notices.filter((item) => item.id !== action.id),
        revision: state.revision + 1,
        lastAction: "dismiss-notice",
      };
    case "undo":
      return undoBoard(state);
    case "redo":
      return redoBoard(state);
    case "reset":
      return initialBoardState();
    default:
      return state;
  }
}

export function undoBoard(state: BoardState): BoardState {
  if (state.past.length === 0) return state;
  const previous = state.past[state.past.length - 1];
  return {
    ...previous,
    engagements: previous.engagements.slice(),
    past: state.past.slice(0, -1),
    future: [...state.future, boardSnapshot(state)].slice(-HISTORY_LIMIT),
    revision: state.revision + 1,
    lastAction: "undo",
    notices: state.notices,
  };
}

export function redoBoard(state: BoardState): BoardState {
  if (state.future.length === 0) return state;
  const next = state.future[state.future.length - 1];
  return {
    ...next,
    engagements: next.engagements.slice(),
    past: [...state.past, boardSnapshot(state)].slice(-HISTORY_LIMIT),
    future: state.future.slice(0, -1),
    revision: state.revision + 1,
    lastAction: "redo",
    notices: state.notices,
  };
}

export function canUndo(state: BoardState): boolean {
  return state.past.length > 0;
}

export function canRedo(state: BoardState): boolean {
  return state.future.length > 0;
}

export function setScopeDraftField(
  draft: ScopeDraft,
  field: ScopeDraftField,
  rawValue: string,
): ScopeDraft {
  switch (field) {
    case "kind":
      return { ...draft, kind: coerceScopeKind(rawValue) };
    case "priority":
      return { ...draft, priority: coercePriority(rawValue) };
    case "value":
      return { ...draft, value: rawValue.trim() };
    case "description":
      return { ...draft, description: rawValue.trim() };
    case "includes":
      return { ...draft, includes: rawValue };
    case "excludes":
      return { ...draft, excludes: rawValue };
    default:
      return draft;
  }
}

export function scopeDraftTokens(value: string): readonly string[] {
  return value
    .split(/[,\n]/)
    .map((item) => item.trim())
    .filter(Boolean);
}

export function scopeDraftErrors(draft: ScopeDraft): readonly string[] {
  const errors: string[] = [];
  if (draft.value.trim().length === 0) errors.push("scope value is required");
  if (draft.value.trim().length > 240) errors.push("scope value is too long");
  if (scopeDraftTokens(draft.includes).some((item) => item.length > 40)) {
    errors.push("include tokens are too long");
  }
  if (scopeDraftTokens(draft.excludes).some((item) => item.length > 40)) {
    errors.push("exclude tokens are too long");
  }
  const includes = scopeDraftTokens(draft.includes).map(normalizeToken);
  const excludes = scopeDraftTokens(draft.excludes).map(normalizeToken);
  if (includes.some((item) => excludes.includes(item))) {
    errors.push("a token cannot be both included and excluded");
  }
  return errors;
}

export function scopeDraftEntry(draft: ScopeDraft, tick: number): ScopeEntry {
  return makeScopeEntry({
    id: `sc-${normalizeToken(draft.value)}-${Math.max(0, Math.floor(tick))}`,
    kind: draft.kind,
    value: draft.value,
    description: draft.description,
    includes: scopeDraftTokens(draft.includes),
    excludes: scopeDraftTokens(draft.excludes),
    priority: draft.priority,
    addedTick: tick,
  });
}

export function scopeDraftSummary(draft: ScopeDraft): string {
  const includes = scopeDraftTokens(draft.includes).length;
  const excludes = scopeDraftTokens(draft.excludes).length;
  return `${draft.kind}:${draft.value || "empty"} +${includes} -${excludes}`;
}

export function visibleEngagements(state: BoardState): Engagement[] {
  return queryEngagements(state.engagements, state.query);
}

export function paginatedEngagements(state: BoardState): Engagement[] {
  return paginateEngagements(visibleEngagements(state), state.query);
}

export function selectedEngagement(state: BoardState): Engagement | null {
  if (state.selectedId === null) return null;
  return state.engagements.find((item) => item.id === state.selectedId) ?? null;
}

export function selectedDigest(state: BoardState): EngagementDigest | null {
  const engagement = selectedEngagement(state);
  return engagement ? digestEngagement(engagement) : null;
}

export function engagementDigestMap(
  state: BoardState,
): Readonly<Record<string, EngagementDigest>> {
  const map: Record<string, EngagementDigest> = {};
  for (const engagement of state.engagements) {
    map[engagement.id] = digestEngagement(engagement);
  }
  return map;
}

export function stateCounts(
  state: BoardState,
): Readonly<Record<EngagementState, number>> {
  const counts: Record<EngagementState, number> = {
    [EngagementState.DRAFT]: 0,
    [EngagementState.ACTIVE]: 0,
    [EngagementState.PAUSED]: 0,
    [EngagementState.REPORTING]: 0,
    [EngagementState.CLOSED]: 0,
    [EngagementState.ARCHIVED]: 0,
  };
  for (const engagement of state.engagements) {
    counts[engagement.state] += 1;
  }
  return counts;
}

export function visibleStateCounts(
  state: BoardState,
): Readonly<Record<EngagementState, number>> {
  const counts: Record<EngagementState, number> = {
    [EngagementState.DRAFT]: 0,
    [EngagementState.ACTIVE]: 0,
    [EngagementState.PAUSED]: 0,
    [EngagementState.REPORTING]: 0,
    [EngagementState.CLOSED]: 0,
    [EngagementState.ARCHIVED]: 0,
  };
  for (const engagement of visibleEngagements(state)) {
    counts[engagement.state] += 1;
  }
  return counts;
}

export function kindCounts(
  state: BoardState,
): Readonly<Record<EngagementKind, number>> {
  const counts: Record<EngagementKind, number> = {
    [EngagementKind.PENTEST]: 0,
    [EngagementKind.BUG_BOUNTY]: 0,
    [EngagementKind.CTF]: 0,
    [EngagementKind.INTERNAL]: 0,
    [EngagementKind.RESEARCH]: 0,
  };
  for (const engagement of state.engagements) {
    counts[engagement.kind] += 1;
  }
  return counts;
}

export function priorityCounts(
  state: BoardState,
): Readonly<Record<Priority, number>> {
  const counts: Record<Priority, number> = {
    [Priority.LOW]: 0,
    [Priority.MEDIUM]: 0,
    [Priority.HIGH]: 0,
    [Priority.CRITICAL]: 0,
  };
  for (const engagement of state.engagements) {
    for (const objective of engagement.objectives) {
      counts[objective.priority] += 1;
    }
    for (const finding of engagement.findings) {
      counts[finding.severity] += 1;
    }
  }
  return counts;
}

export function ownerCounts(
  state: BoardState,
): Readonly<Record<string, number>> {
  const counts: Record<string, number> = {};
  for (const engagement of state.engagements) {
    const owner = engagement.owner || "unassigned";
    counts[owner] = (counts[owner] ?? 0) + 1;
  }
  return counts;
}

export interface BoardGroup {
  readonly key: string;
  readonly label: string;
  readonly engagements: readonly Engagement[];
  readonly count: number;
}

export function groupedEngagements(state: BoardState): BoardGroup[] {
  const visible = visibleEngagements(state);
  const groups = new Map<string, Engagement[]>();
  for (const engagement of visible) {
    const key = groupKey(state.groupBy, engagement);
    const bucket = groups.get(key);
    if (bucket) bucket.push(engagement);
    else groups.set(key, [engagement]);
  }
  const order = groupOrder(state.groupBy);
  return Array.from(groups.entries())
    .map(([key, entries]) => ({
      key,
      label: groupLabel(state.groupBy, key),
      engagements: entries.slice(),
      count: entries.length,
    }))
    .sort((left, right) => {
      const leftIndex = order.indexOf(left.key);
      const rightIndex = order.indexOf(right.key);
      if (leftIndex >= 0 && rightIndex >= 0) return leftIndex - rightIndex;
      return left.label.localeCompare(right.label);
    });
}

export function groupKey(groupBy: GroupBy, engagement: Engagement): string {
  switch (groupBy) {
    case "state":
      return engagement.state;
    case "kind":
      return engagement.kind;
    case "owner":
      return engagement.owner || "unassigned";
    case "priority": {
      const scores = engagement.findings.map((item) =>
        priorityWeight(item.severity),
      );
      const peak = scores.length > 0 ? Math.max(...scores) : 1;
      return peak >= 4
        ? "critical"
        : peak >= 3
          ? "high"
          : peak >= 2
            ? "medium"
            : "low";
    }
    case "none":
      return "all";
    default:
      return "other";
  }
}

export function groupLabel(groupBy: GroupBy, key: string): string {
  if (groupBy === "state") return stateLabel(coerceState(key));
  if (groupBy === "kind") {
    const kind = coerceKind(key);
    return kind === key ? key : kind;
  }
  return key;
}

export function groupOrder(groupBy: GroupBy): readonly string[] {
  if (groupBy === "state") return validStates();
  if (groupBy === "kind") return validKinds();
  if (groupBy === "priority") return validPriorities();
  return [];
}

export function boardColumns(state: BoardState): readonly {
  readonly state: EngagementState;
  readonly engagements: readonly Engagement[];
}[] {
  const visible = visibleEngagements(state);
  return validStates().map((value) => ({
    state: value,
    engagements: visible.filter((item) => item.state === value),
  }));
}

export function boardMetrics(state: BoardState): {
  readonly total: number;
  readonly visible: number;
  readonly selected: number;
  readonly filtered: number;
  readonly open: number;
  readonly risk: number;
  readonly revision: number;
} {
  const visible = visibleEngagements(state);
  const digests = engagementDigestMap(state);
  const selected = state.selectedId ? digests[state.selectedId] : undefined;
  return {
    total: state.engagements.length,
    visible: visible.length,
    selected: state.selectedId === null ? 0 : 1,
    filtered: queryFilterCount(state.query),
    open: state.engagements.filter(
      (item) => item.state !== EngagementState.ARCHIVED,
    ).length,
    risk: selected?.riskScore ?? 0,
    revision: state.revision,
  };
}

export function boardSummary(state: BoardState): string {
  const metrics = boardMetrics(state);
  return `r${metrics.revision} ${metrics.visible}/${metrics.total} shown ${metrics.filtered} filters ${state.lastAction}`;
}

export function hasActiveFilters(state: BoardState): boolean {
  return queryFilterCount(state.query) > 0;
}

export function facetTags(state: BoardState): readonly string[] {
  return queryFacetTags(state.engagements);
}

export function facetOwners(state: BoardState): readonly string[] {
  return queryFacetOwners(state.engagements);
}

export function selectedIndex(state: BoardState): number {
  const visible = visibleEngagements(state);
  if (state.selectedId === null) return -1;
  return visible.findIndex((item) => item.id === state.selectedId);
}

export function nextSelection(state: BoardState): string | null {
  const visible = visibleEngagements(state);
  if (visible.length === 0) return null;
  const index = selectedIndex(state);
  return visible[(index + 1 + visible.length) % visible.length].id;
}

export function previousSelection(state: BoardState): string | null {
  const visible = visibleEngagements(state);
  if (visible.length === 0) return null;
  const index = selectedIndex(state);
  return visible[(index - 1 + visible.length) % visible.length].id;
}

export function accessibleSelection(state: BoardState): string {
  const engagement = selectedEngagement(state);
  if (!engagement) return "nothing selected";
  return `${stateLabel(engagement.state)} ${engagement.title}`;
}

export function noticeSummary(state: BoardState): string {
  if (state.notices.length === 0) return "no notices";
  const latest = state.notices[state.notices.length - 1];
  return `${latest.kind}: ${latest.message}`;
}

export function dialogTitle(target: Exclude<DialogTarget, null>): string {
  switch (target) {
    case "scope":
      return "Edit scope";
    case "transition":
      return "Change lifecycle state";
    case "new":
      return "New engagement";
    case "confirm":
      return "Confirm action";
    default:
      return "Dialog";
  }
}

export function detailTabLabel(tab: DetailTab): string {
  return tab[0].toUpperCase() + tab.slice(1);
}

export function detailTabIndex(tab: DetailTab): number {
  return DETAIL_TABS.indexOf(tab);
}

export function shiftDetailTab(tab: DetailTab, delta: number): DetailTab {
  const index = detailTabIndex(tab);
  const size = DETAIL_TABS.length;
  return DETAIL_TABS[(index + delta + size) % size] ?? tab;
}

export function boardActionName(action: BoardAction): string {
  return action.type;
}

export function boardHasEngagement(state: BoardState, id: string): boolean {
  return state.engagements.some((item) => item.id === id);
}

export function boardEngagementById(
  state: BoardState,
  id: string,
): Engagement | null {
  return state.engagements.find((item) => item.id === id) ?? null;
}

export function boardActivityFeed(
  state: BoardState,
  limit = 20,
): readonly ActivityEntry[] {
  const entries: ActivityEntry[] = [];
  for (const engagement of state.engagements) {
    entries.push(...engagement.activity);
  }
  return entries
    .sort(
      (left, right) =>
        right.tick - left.tick || left.id.localeCompare(right.id),
    )
    .slice(0, Math.max(0, limit));
}

export function boardFromJson(raw: unknown): BoardState {
  const record = isJsonRecord(raw) ? raw : {};
  const engagements = Array.isArray(record.engagements)
    ? record.engagements.map(makeEngagement)
    : [];
  const notices = Array.isArray(record.notices)
    ? record.notices.filter(isJsonRecord).map((item) => ({
        id: readStr(item.id),
        kind: readStr(item.kind, "info") as NoticeKind,
        message: readStr(item.message),
        tick: readInt(item.tick),
      }))
    : [];
  return {
    ...initialBoardState(engagements, {
      currentTick: readInt(record.current_tick),
    }),
    notices,
  };
}

export function boardToJson(state: BoardState): Record<string, unknown> {
  return {
    engagements: state.engagements.map((item) => ({
      id: item.id,
      state: item.state,
      revision: item.revision,
    })),
    selected_id: state.selectedId,
    current_tick: state.currentTick,
    revision: state.revision,
    last_action: state.lastAction,
    notices: state.notices.map((item) => ({ ...item })),
  };
}

export function parseActivity(raw: unknown): ActivityEntry {
  if (isJsonRecord(raw)) return activityFromJson(raw);
  return makeActivityEntry();
}

export function parseObjective(raw: unknown): Objective {
  if (isJsonRecord(raw)) return makeObjective(raw as Partial<Objective>);
  return makeObjective();
}

export function parseMilestone(raw: unknown): Milestone {
  const milestone = milestoneFromJson(raw);
  const state = isJsonRecord(raw)
    ? coerceMilestoneState(raw.state)
    : milestone.state;
  return milestoneWithState(
    milestone,
    state,
    milestone.completedTick ?? milestone.dueTick,
  );
}

export function makeMilestone(init: Partial<Milestone> = {}): Milestone {
  return makeDomainMilestone(init);
}

export function parseEngagementState(raw: unknown): EngagementState {
  return coerceState(raw);
}

export function parseScopeKind(raw: unknown): ScopeKind {
  return coerceScopeKind(raw);
}

export function parsePriority(raw: unknown): Priority {
  return coercePriority(raw);
}

export function parseGroupBy(raw: unknown): GroupBy {
  const value = readStr(raw).toLowerCase();
  if (
    value === "state" ||
    value === "kind" ||
    value === "owner" ||
    value === "priority" ||
    value === "none"
  ) {
    return value;
  }
  return "state";
}

export function parseDetailTab(raw: unknown): DetailTab {
  const value = readStr(raw).toLowerCase();
  return DETAIL_TABS.includes(value as DetailTab)
    ? (value as DetailTab)
    : "overview";
}

export function boardTransitionOptions(
  engagement: Engagement,
): readonly EngagementState[] {
  const options: EngagementState[] = [];
  for (const state of validStates()) {
    if (state === engagement.state) continue;
    if (
      state === EngagementState.ARCHIVED &&
      engagement.state !== EngagementState.CLOSED
    ) {
      continue;
    }
    options.push(state);
  }
  return options;
}

export function boardNextTick(state: BoardState): number {
  return (
    Math.max(
      state.currentTick,
      ...state.engagements.map((item) => item.updatedTick),
    ) + 1
  );
}

export function boardNotesCount(state: BoardState): number {
  return state.engagements.reduce(
    (total, engagement) =>
      total + engagement.objectives.length + engagement.milestones.length,
    0,
  );
}

export function boardUniqueOwners(state: BoardState): readonly string[] {
  return Object.keys(ownerCounts(state)).sort();
}

export function boardOpenObjectives(state: BoardState): readonly Objective[] {
  const objectives: Objective[] = [];
  for (const engagement of state.engagements) {
    objectives.push(
      ...engagement.objectives.filter(
        (item) =>
          item.status !== ObjectiveStatus.DONE &&
          item.status !== ObjectiveStatus.SKIPPED,
      ),
    );
  }
  return objectives
    .slice()
    .sort((a, b) => priorityWeight(b.priority) - priorityWeight(a.priority));
}

export function boardDueMilestones(state: BoardState): readonly Milestone[] {
  const milestones: Milestone[] = [];
  for (const engagement of state.engagements) {
    milestones.push(
      ...engagement.milestones.filter(
        (item) =>
          item.state === MilestoneState.DUE ||
          item.state === MilestoneState.MISSED,
      ),
    );
  }
  return milestones.sort((a, b) => a.dueTick - b.dueTick);
}
