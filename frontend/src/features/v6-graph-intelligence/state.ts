/**
 * Workbench state: a pure reducer plus a zustand vanilla store.
 *
 * `applyGraphAction` is the single source of truth for transitions and is
 * framework free, which keeps it directly testable under node:test. The store
 * wraps the reducer with zustand so React components can subscribe to slices
 * without prop drilling. Graph mutations are undoable; selection, hover and
 * filter changes are not.
 */

import { createStore, type StoreApi } from "zustand/vanilla";

import {
  buildIndex,
  filterGraph,
  sortedIds,
  withEdge,
  withNode,
  withoutEdge,
  withoutNode,
  type GraphIndex,
} from "./graph";
import { layoutGraph } from "./layout";
import {
  emptyFilter,
  isFilterEmpty,
  makeDocument,
  makeEdge,
  makeNode,
  toggleValue,
  type GraphDocument,
  type GraphEdge,
  type GraphFilter,
  type GraphLayout,
  type GraphNode,
  type LayoutDirection,
  type NodeKind,
  type Relation,
} from "./types";

export const MAX_HISTORY = 50;

export interface GraphWorkbenchCore {
  readonly graph: GraphDocument;
  readonly filter: GraphFilter;
  readonly selectedId: string | null;
  readonly hoveredId: string | null;
  readonly direction: LayoutDirection;
  readonly revision: number;
  readonly past: readonly GraphDocument[];
  readonly future: readonly GraphDocument[];
}

export type GraphWorkbenchAction =
  | { readonly type: "graph/replace"; readonly graph: GraphDocument }
  | { readonly type: "graph/add-node"; readonly node: GraphNode }
  | { readonly type: "graph/remove-node"; readonly id: string }
  | { readonly type: "graph/add-edge"; readonly edge: GraphEdge }
  | { readonly type: "graph/remove-edge"; readonly edge: GraphEdge }
  | { readonly type: "graph/clear" }
  | { readonly type: "filter/set"; readonly filter: GraphFilter }
  | { readonly type: "filter/toggle-kind"; readonly kind: NodeKind }
  | { readonly type: "filter/toggle-relation"; readonly relation: Relation }
  | { readonly type: "filter/min-weight"; readonly minWeight: number }
  | { readonly type: "filter/tag"; readonly tag: string }
  | { readonly type: "filter/query"; readonly query: string }
  | { readonly type: "filter/reset" }
  | { readonly type: "selection/set"; readonly id: string | null }
  | { readonly type: "selection/cycle"; readonly delta: number }
  | { readonly type: "hover/set"; readonly id: string | null }
  | { readonly type: "layout/direction"; readonly direction: LayoutDirection }
  | { readonly type: "history/undo" }
  | { readonly type: "history/redo" };

export interface GraphWorkbenchStore extends GraphWorkbenchCore {
  readonly dispatch: (action: GraphWorkbenchAction) => void;
}

export function initialWorkbenchCore(
  graph: GraphDocument,
  filter: GraphFilter = emptyFilter(),
): GraphWorkbenchCore {
  return {
    graph: makeDocument(graph),
    filter,
    selectedId: null,
    hoveredId: null,
    direction: "vertical",
    revision: 0,
    past: [],
    future: [],
  };
}

function commit(
  core: GraphWorkbenchCore,
  graph: GraphDocument,
  selectedId: string | null = core.selectedId,
): GraphWorkbenchCore {
  const past = [...core.past, core.graph].slice(-MAX_HISTORY);
  return {
    ...core,
    graph: makeDocument(graph),
    selectedId,
    revision: core.revision + 1,
    past,
    future: [],
  };
}

function visibleIds(core: GraphWorkbenchCore): string[] {
  const index = buildIndex(core.graph);
  const filtered = filterGraph(index, core.filter);
  const known = new Set(filtered.nodes.map((node) => node.id));
  return sortedIds(index).filter((id) => known.has(id));
}

export function applyGraphAction(
  core: GraphWorkbenchCore,
  action: GraphWorkbenchAction,
): GraphWorkbenchCore {
  switch (action.type) {
    case "graph/replace":
      return commit(core, action.graph);
    case "graph/add-node": {
      const node = makeNode(action.node);
      const selected = core.selectedId ?? node.id;
      return commit(core, withNode(core.graph, node), selected);
    }
    case "graph/remove-node": {
      if (!core.graph.nodes.some((node) => node.id === action.id)) return core;
      const selected = core.selectedId === action.id ? null : core.selectedId;
      return commit(core, withoutNode(core.graph, action.id), selected);
    }
    case "graph/add-edge":
      return commit(core, withEdge(core.graph, makeEdge(action.edge)));
    case "graph/remove-edge":
      return commit(core, withoutEdge(core.graph, action.edge));
    case "graph/clear":
      return commit(
        core,
        makeDocument({ id: core.graph.id, title: core.graph.title }),
        null,
      );
    case "filter/set":
      return { ...core, filter: action.filter };
    case "filter/toggle-kind":
      return {
        ...core,
        filter: {
          ...core.filter,
          kinds: toggleValue(core.filter.kinds, action.kind),
        },
      };
    case "filter/toggle-relation":
      return {
        ...core,
        filter: {
          ...core.filter,
          relations: toggleValue(core.filter.relations, action.relation),
        },
      };
    case "filter/min-weight":
      return {
        ...core,
        filter: { ...core.filter, minWeight: Math.max(0, action.minWeight) },
      };
    case "filter/tag": {
      const tag = action.tag.trim().toLowerCase();
      return {
        ...core,
        filter: {
          ...core.filter,
          tags: tag ? toggleValue(core.filter.tags, tag) : core.filter.tags,
        },
      };
    }
    case "filter/query":
      return { ...core, filter: { ...core.filter, query: action.query } };
    case "filter/reset":
      return { ...core, filter: emptyFilter() };
    case "selection/set": {
      const id = action.id;
      if (id !== null && !core.graph.nodes.some((node) => node.id === id))
        return core;
      return { ...core, selectedId: id };
    }
    case "selection/cycle": {
      const ids = visibleIds(core);
      if (ids.length === 0) return { ...core, selectedId: null };
      const current =
        core.selectedId === null ? -1 : ids.indexOf(core.selectedId);
      const next = (current + action.delta + ids.length) % ids.length;
      return { ...core, selectedId: ids[next] };
    }
    case "hover/set":
      return { ...core, hoveredId: action.id };
    case "layout/direction":
      return { ...core, direction: action.direction };
    case "history/undo": {
      if (core.past.length === 0) return core;
      const previous = core.past[core.past.length - 1];
      const selected =
        core.selectedId !== null &&
        previous.nodes.some((node) => node.id === core.selectedId)
          ? core.selectedId
          : null;
      return {
        ...core,
        graph: previous,
        past: core.past.slice(0, -1),
        future: [core.graph, ...core.future].slice(0, MAX_HISTORY),
        selectedId: selected,
        revision: core.revision + 1,
      };
    }
    case "history/redo": {
      if (core.future.length === 0) return core;
      const next = core.future[0];
      return {
        ...core,
        graph: next,
        past: [...core.past, core.graph].slice(-MAX_HISTORY),
        future: core.future.slice(1),
        selectedId:
          core.selectedId !== null &&
          next.nodes.some((node) => node.id === core.selectedId)
            ? core.selectedId
            : null,
        revision: core.revision + 1,
      };
    }
    default: {
      const exhaustive: never = action;
      return exhaustive;
    }
  }
}

export function createGraphWorkbenchStore(
  graph: GraphDocument,
  filter: GraphFilter = emptyFilter(),
): StoreApi<GraphWorkbenchStore> {
  return createStore<GraphWorkbenchStore>((set) => ({
    ...initialWorkbenchCore(graph, filter),
    dispatch: (action: GraphWorkbenchAction) =>
      set((state) => ({ ...applyGraphAction(state, action) })),
  }));
}

export function selectIndex(state: GraphWorkbenchCore): GraphIndex {
  return buildIndex(state.graph);
}

export function selectFilteredDocument(
  state: GraphWorkbenchCore,
): GraphDocument {
  return filterGraph(selectIndex(state), state.filter);
}

export function selectLayout(state: GraphWorkbenchCore): GraphLayout {
  return layoutGraph(selectIndex(state), { direction: state.direction });
}

export function selectNode(
  state: GraphWorkbenchCore,
  nodeId: string | null,
): GraphNode | null {
  if (nodeId === null) return null;
  return state.graph.nodes.find((node) => node.id === nodeId) ?? null;
}

export function selectSelectedNode(
  state: GraphWorkbenchCore,
): GraphNode | null {
  return selectNode(state, state.selectedId);
}

export function selectVisibleIds(state: GraphWorkbenchCore): string[] {
  return visibleIds(state);
}

export function canUndo(state: GraphWorkbenchCore): boolean {
  return state.past.length > 0;
}

export function canRedo(state: GraphWorkbenchCore): boolean {
  return state.future.length > 0;
}

export function filterIsEmpty(state: GraphWorkbenchCore): boolean {
  return isFilterEmpty(state.filter);
}
