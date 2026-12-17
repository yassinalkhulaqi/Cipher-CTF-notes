/**
 * Zustand store for the timeline view, with a pure reducer underneath so the
 * state machine can be tested without React.
 */

import { create } from "zustand";

import {
  ActivityCursor,
  ActivityDigest,
  ActivityEvent,
  ActivityFilter,
  ActivityGrouping,
  ActivityHeatmap,
  ActivityPage,
  GroupField,
  MAX_HISTORY,
  RetentionPolicy,
  SummaryRecord,
  DEFAULT_CURSOR,
  DEFAULT_RETENTION,
  EMPTY_FILTER,
  makeCursor,
  makeFilter,
} from "./types";
import { filterEvents, mergeStreams, pageEvents, sortEvents } from "./timeline";
import { groupEvents } from "./grouping";
import { buildHeatmap } from "./heatmap";
import { makeDigest } from "./digest";
import { compactEvents } from "./compaction";

export interface TimelineSnapshot {
  events: readonly ActivityEvent[];
  summaries: readonly SummaryRecord[];
  filter: ActivityFilter;
  cursor: ActivityCursor;
  field: GroupField;
  selected: number | null;
  retention: RetentionPolicy;
}

export interface TimelineState extends TimelineSnapshot {
  revision: number;
  past: TimelineSnapshot[];
  future: TimelineSnapshot[];
}

export type TimelineAction =
  | { type: "event/append"; event: ActivityEvent }
  | { type: "stream/replace"; events: readonly ActivityEvent[] }
  | { type: "filter/set"; filter: Partial<ActivityFilter> }
  | { type: "filter/reset" }
  | { type: "field/set"; field: GroupField }
  | { type: "cursor/set"; cursor: Partial<ActivityCursor> }
  | { type: "page/next" }
  | { type: "page/previous" }
  | { type: "event/select"; sequence: number | null }
  | { type: "stream/compact"; keepLast?: number }
  | { type: "stream/merge"; events: readonly ActivityEvent[] }
  | { type: "retention/set"; policy: RetentionPolicy }
  | { type: "history/undo" }
  | { type: "history/redo" }
  | { type: "state/reset"; events?: readonly ActivityEvent[] };

export function snapshotOf(state: TimelineState): TimelineSnapshot {
  return {
    events: state.events,
    summaries: state.summaries,
    filter: state.filter,
    cursor: state.cursor,
    field: state.field,
    selected: state.selected,
    retention: state.retention,
  };
}

export function initialTimelineState(
  events: readonly ActivityEvent[] = [],
): TimelineState {
  return {
    events: sortEvents(events),
    summaries: [],
    filter: { ...EMPTY_FILTER },
    cursor: { ...DEFAULT_CURSOR },
    field: GroupField.ACTOR,
    selected: null,
    retention: { ...DEFAULT_RETENTION },
    revision: 0,
    past: [],
    future: [],
  };
}

function pushHistory(
  state: TimelineState,
): Pick<TimelineState, "past" | "future"> {
  const past = [...state.past, snapshotOf(state)];
  return {
    past: past.slice(Math.max(0, past.length - MAX_HISTORY)),
    future: [],
  };
}

function withHistory(
  state: TimelineState,
  changes: Partial<TimelineSnapshot>,
): TimelineState {
  return {
    ...state,
    ...pushHistory(state),
    ...changes,
    revision: state.revision + 1,
  };
}

export function visibleEvents(state: TimelineState): ActivityEvent[] {
  return filterEvents(state.events, state.filter);
}

export function currentPage(state: TimelineState): ActivityPage {
  return pageEvents(visibleEvents(state), state.cursor);
}

export function groupedView(state: TimelineState): ActivityGrouping {
  return groupEvents(visibleEvents(state), state.field);
}

export function heatmapView(state: TimelineState): ActivityHeatmap {
  return buildHeatmap(visibleEvents(state));
}

export function digestView(state: TimelineState): ActivityDigest {
  return makeDigest(visibleEvents(state));
}

export function canUndo(state: TimelineState): boolean {
  return state.past.length > 0;
}

export function canRedo(state: TimelineState): boolean {
  return state.future.length > 0;
}

export function applyTimelineAction(
  state: TimelineState,
  action: TimelineAction,
): TimelineState {
  switch (action.type) {
    case "event/append": {
      if (
        state.events.some((event) => event.sequence === action.event.sequence)
      ) {
        return state;
      }
      return withHistory(state, {
        events: sortEvents([...state.events, action.event]),
      });
    }
    case "stream/replace":
      return withHistory(state, { events: sortEvents(action.events) });
    case "filter/set": {
      let filter: ActivityFilter;
      try {
        filter = makeFilter({ ...state.filter, ...action.filter });
      } catch {
        // Keep the raw value while the user is mid-typing an invalid token.
        filter = { ...state.filter, ...action.filter };
      }
      return withHistory(state, { filter, cursor: { ...DEFAULT_CURSOR } });
    }
    case "filter/reset":
      return withHistory(state, {
        filter: { ...EMPTY_FILTER },
        cursor: { ...DEFAULT_CURSOR },
      });
    case "field/set":
      return { ...state, field: action.field, revision: state.revision + 1 };
    case "cursor/set":
      return {
        ...state,
        cursor: makeCursor({ ...state.cursor, ...action.cursor }),
        revision: state.revision + 1,
      };
    case "page/next": {
      const page = currentPage(state);
      if (page.next === null) return state;
      return {
        ...state,
        cursor: page.next,
        revision: state.revision + 1,
      };
    }
    case "page/previous": {
      const page = currentPage(state);
      if (page.previous === null) return state;
      return {
        ...state,
        cursor: page.previous,
        revision: state.revision + 1,
      };
    }
    case "event/select":
      return {
        ...state,
        selected: action.sequence,
        revision: state.revision + 1,
      };
    case "stream/compact": {
      const keepLast = action.keepLast ?? state.retention.keepLast;
      const result = compactEvents(
        state.events,
        keepLast,
        state.retention.segmentSize,
        state.summaries,
        state.retention.maxSummaries,
      );
      return withHistory(state, {
        events: result.kept,
        summaries: result.summaries,
      });
    }
    case "stream/merge": {
      const report = mergeStreams(state.events, action.events);
      return withHistory(state, { events: report.events });
    }
    case "retention/set":
      return withHistory(state, { retention: action.policy });
    case "history/undo": {
      if (state.past.length === 0) return state;
      const previous = state.past[state.past.length - 1];
      return {
        ...state,
        ...previous,
        past: state.past.slice(0, -1),
        future: [snapshotOf(state), ...state.future],
        revision: state.revision + 1,
      };
    }
    case "history/redo": {
      if (state.future.length === 0) return state;
      const next = state.future[0];
      return {
        ...state,
        ...next,
        past: [...state.past, snapshotOf(state)],
        future: state.future.slice(1),
        revision: state.revision + 1,
      };
    }
    case "state/reset":
      return initialTimelineState(action.events ?? []);
    default:
      return state;
  }
}

export interface TimelineStore extends TimelineState {
  dispatch: (action: TimelineAction) => void;
}

export const useTimelineStore = create<TimelineStore>((set) => ({
  ...initialTimelineState(),
  dispatch: (action) =>
    set((state) => applyTimelineAction(state, action) as TimelineStore),
}));
