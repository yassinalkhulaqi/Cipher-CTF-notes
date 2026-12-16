/**
 * Graph workbench: composes the filter rail, SVG canvas, inspector and legend
 * around a per-instance zustand store.
 *
 * The store is created once per mounted workbench, so two workbenches on the
 * same page never share selection or history. Derived values (index, filtered
 * view, layout, stats, ranking) are memoized on their inputs.
 */

import { useEffect, useMemo, useState } from "react";
import { useStore } from "zustand";

import { FilterRail } from "./FilterRail";
import { GraphCanvas } from "./GraphCanvas";
import { Legend } from "./Legend";
import { NodeInspector } from "./NodeInspector";
import {
  buildIndex,
  filterGraph,
  graphStats,
  kindCounts,
  ranking,
  relationCounts,
} from "./graph";
import { layoutGraph } from "./layout";
import { canRedo, canUndo, createGraphWorkbenchStore } from "./state";
import {
  documentChecksum,
  emptyFilter,
  type GraphDocument,
  type GraphFilter,
} from "./types";

export interface GraphWorkbenchProps {
  readonly graph: GraphDocument;
  readonly initialFilter?: GraphFilter;
  readonly title?: string;
  readonly className?: string;
  readonly onGraphChange?: (graph: GraphDocument) => void;
}

export function GraphWorkbench({
  graph,
  initialFilter,
  title,
  className,
  onGraphChange,
}: GraphWorkbenchProps): JSX.Element {
  const [store] = useState(() =>
    createGraphWorkbenchStore(graph, initialFilter ?? emptyFilter()),
  );
  const state = useStore(store);

  useEffect(() => {
    const current = store.getState().graph;
    if (documentChecksum(current) !== documentChecksum(graph)) {
      store.getState().dispatch({ type: "graph/replace", graph });
    }
  }, [graph, store]);

  useEffect(() => {
    if (!onGraphChange) return undefined;
    return store.subscribe((next, previous) => {
      if (next.graph !== previous.graph) onGraphChange(next.graph);
    });
  }, [onGraphChange, store]);

  const index = useMemo(() => buildIndex(state.graph), [state.graph]);
  const view = useMemo(
    () => filterGraph(index, state.filter),
    [index, state.filter],
  );
  const viewIndex = useMemo(() => buildIndex(view), [view]);
  const layout = useMemo(
    () => layoutGraph(viewIndex, { direction: state.direction }),
    [viewIndex, state.direction],
  );
  const stats = useMemo(() => graphStats(index), [index]);
  const ranked = useMemo(() => ranking(index), [index]);
  const kinds = useMemo(() => [...kindCounts(index).keys()].sort(), [index]);
  const relations = useMemo(
    () => [...relationCounts(index).keys()].sort(),
    [index],
  );
  const dispatch = state.dispatch;

  return (
    <section
      className={["gi-workbench", className].filter(Boolean).join(" ")}
      aria-label={title ?? "Graph intelligence"}
    >
      <header className="gi-workbench__header">
        <div className="gi-workbench__identity">
          <h2 className="gi-workbench__title">{title ?? state.graph.title}</h2>
          <p className="gi-workbench__subtitle">
            <span>{stats.nodeCount} nodes</span>
            <span aria-hidden="true">·</span>
            <span>{stats.edgeCount} edges</span>
            <span aria-hidden="true">·</span>
            <span>{stats.componentCount} components</span>
            <span aria-hidden="true">·</span>
            <span>density {stats.density.toFixed(2)}</span>
          </p>
        </div>
        <div className="gi-toolbar" role="toolbar" aria-label="Graph actions">
          <button
            type="button"
            className="gi-button"
            aria-pressed={state.direction === "horizontal"}
            onClick={() =>
              dispatch({
                type: "layout/direction",
                direction:
                  state.direction === "vertical" ? "horizontal" : "vertical",
              })
            }
          >
            {state.direction === "vertical" ? "Top-down" : "Left-right"}
          </button>
          <button
            type="button"
            className="gi-button"
            onClick={() => dispatch({ type: "history/undo" })}
            disabled={!canUndo(state)}
          >
            Undo
          </button>
          <button
            type="button"
            className="gi-button"
            onClick={() => dispatch({ type: "history/redo" })}
            disabled={!canRedo(state)}
          >
            Redo
          </button>
        </div>
      </header>

      <div className="gi-workbench__body">
        <FilterRail
          filter={state.filter}
          kindCounts={kindCounts(index)}
          relationCounts={relationCounts(index)}
          onToggleKind={(kind) =>
            dispatch({ type: "filter/toggle-kind", kind })
          }
          onToggleRelation={(relation) =>
            dispatch({ type: "filter/toggle-relation", relation })
          }
          onMinWeight={(minWeight) =>
            dispatch({ type: "filter/min-weight", minWeight })
          }
          onTag={(tag) => dispatch({ type: "filter/tag", tag })}
          onQuery={(query) => dispatch({ type: "filter/query", query })}
          onReset={() => dispatch({ type: "filter/reset" })}
        />
        <div className="gi-workbench__center">
          <GraphCanvas
            layout={layout}
            selectedId={state.selectedId}
            hoveredId={state.hoveredId}
            onSelect={(id) => dispatch({ type: "selection/set", id })}
            onHover={(id) => dispatch({ type: "hover/set", id })}
          />
          <p className="gi-workbench__status" role="status" aria-live="polite">
            {layout.nodes.length} visible nodes · {layout.edges.length} edges ·{" "}
            {layout.levels} layers
            {state.selectedId ? ` · selected ${state.selectedId}` : ""}
          </p>
        </div>
        <NodeInspector
          index={index}
          selectedId={state.selectedId}
          ranking={ranked}
          onSelect={(id) => dispatch({ type: "selection/set", id })}
        />
      </div>

      <Legend kinds={kinds} relations={relations} compact />
    </section>
  );
}
