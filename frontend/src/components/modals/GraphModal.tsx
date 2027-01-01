import { useEffect, useMemo, useState } from "react";
import { ArrowUpRight, Flag, Network, Search, X } from "lucide-react";
import { api } from "../../lib/api";
import { STATUS_LABEL } from "../../lib/constants";
import { graphBounds, layoutGraph } from "../../lib/graphLayout";
import type { GraphNode, VaultGraph } from "../../lib/types";
import { useAppStore } from "../../store/useAppStore";
import { useUiStore } from "../../store/useUiStore";
import { StatusIcon } from "../StatusIcon";
import { Modal } from "./Modal";

function shortTitle(title: string): string {
  const trimmed = title.trim();
  if (trimmed.length <= 20) return trimmed;
  return `${trimmed.slice(0, 19).trimEnd()}…`;
}

export function GraphModal() {
  const closeModal = useUiStore((state) => state.closeModal);
  const openNote = useAppStore((state) => state.openNote);
  const openNewNote = useUiStore((state) => state.openNewNote);
  const toast = useUiStore((state) => state.toast);

  const [graph, setGraph] = useState<VaultGraph | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .graph()
      .then((data) => {
        if (cancelled) return;
        setGraph(data);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(
          err instanceof Error ? err.message : "Could not load the vault graph",
        );
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const nodes = useMemo(() => graph?.nodes ?? [], [graph]);
  const folderCount = useMemo(
    () => nodes.filter((node) => node.kind === "folder").length,
    [nodes],
  );
  const danglingCount = useMemo(
    () => graph?.edges.filter((edge) => !edge.resolved).length ?? 0,
    [graph],
  );

  // The layout is a pure, bounded computation (see lib/graphLayout); computing
  // the settled positions once avoids per-frame React state updates and the
  // exponential overshoot of the previous in-component simulation.
  const positions = useMemo(
    () => layoutGraph(graph?.nodes ?? [], graph?.edges ?? []),
    [graph],
  );

  const visibleNodes = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const list = graph?.nodes ?? [];
    if (!needle) return list;
    return list.filter(
      (node) =>
        node.title.toLowerCase().includes(needle) ||
        node.path.toLowerCase().includes(needle),
    );
  }, [graph, query]);

  const visibleEdges = useMemo(() => {
    const visibleIds = new Set(visibleNodes.map((node) => node.id));
    return (graph?.edges ?? []).filter(
      (edge) =>
        edge.resolved &&
        visibleIds.has(edge.source) &&
        visibleIds.has(edge.target),
    );
  }, [graph, visibleNodes]);

  const bounds = useMemo(
    () => graphBounds(positions, visibleNodes),
    [positions, visibleNodes],
  );

  const selected = useMemo(
    () => visibleNodes.find((node) => node.id === selectedId) ?? null,
    [selectedId, visibleNodes],
  );

  const selectedConnections = useMemo(() => {
    if (!selected || !graph) return 0;
    return graph.edges.filter(
      (edge) => edge.source === selected.id || edge.target === selected.id,
    ).length;
  }, [graph, selected]);

  useEffect(() => {
    if (selectedId === null) return;
    if (!visibleNodes.some((node) => node.id === selectedId)) {
      setSelectedId(null);
    }
  }, [selectedId, visibleNodes]);

  const open = (node: GraphNode) => {
    if (node.kind !== "note") return;
    closeModal();
    void openNote(node.id).catch((err: unknown) =>
      toast(
        err instanceof Error ? err.message : "Could not open note",
        "error",
      ),
    );
  };

  const notes = nodes.filter((node) => node.kind === "note").length;

  return (
    <Modal
      title="Vault graph"
      subtitle="Notes and the links between them"
      icon={<Network />}
      className="graph-modal"
      bodyClassName="graph-body"
      label="Vault graph"
      size="wide"
    >
      {error ? (
        <div className="graph-empty">
          <p>{error}</p>
          <button type="button" className="btn" onClick={closeModal}>
            Close
          </button>
        </div>
      ) : (
        <>
          <div className="graph-toolbar">
            <div className="sidebar-search graph-search">
              <Search />
              <input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Filter notes…"
                spellCheck={false}
                autoComplete="off"
                aria-label="Filter the vault graph"
              />
            </div>
            <span className="graph-meta">
              {notes} {notes === 1 ? "note" : "notes"} · {folderCount}{" "}
              {folderCount === 1 ? "folder" : "folders"}
              {danglingCount > 0 ? ` · ${danglingCount} unresolved` : ""}
            </span>
          </div>
          <div className="graph-stage" aria-busy={loading}>
            {loading && !graph ? (
              <div
                className="graph-loading"
                role="status"
                aria-label="Loading vault graph"
              >
                <div className="graph-loading-canvas skeleton" />
                <div className="graph-loading-rows">
                  {Array.from({ length: 5 }, (_, index) => (
                    <div className="skeleton-line" key={index} />
                  ))}
                </div>
              </div>
            ) : (
              <div className="graph-canvas-wrap">
                {visibleNodes.length > 0 ? (
                  <svg
                    className="graph-canvas"
                    viewBox={bounds.viewBox}
                    role="img"
                    aria-label="Vault knowledge graph"
                    onClick={() => setSelectedId(null)}
                  >
                    {visibleEdges.map((edge) => {
                      const source = positions.get(edge.source);
                      const target = positions.get(edge.target);
                      if (!source || !target) return null;
                      return (
                        <line
                          key={`${edge.source}-${edge.target}-${edge.kind}`}
                          x1={source.x}
                          y1={source.y}
                          x2={target.x}
                          y2={target.y}
                          className={`graph-edge ${edge.kind === "parent" ? "parent" : "link"}`}
                        />
                      );
                    })}
                    {visibleNodes.map((node) => {
                      const point = positions.get(node.id);
                      if (!point) return null;
                      const isReference = node.kind === "reference";
                      return (
                        <g
                          key={node.id}
                          className={`graph-node ${isReference ? "reference" : ""} ${selectedId === node.id ? "selected" : ""}`}
                          onClick={(event) => {
                            event.stopPropagation();
                            setSelectedId(node.id);
                          }}
                          onDoubleClick={() => open(node)}
                          onKeyDown={(event) => {
                            if (event.key !== "Enter" && event.key !== " ")
                              return;
                            event.preventDefault();
                            if (node.kind === "note") open(node);
                            else setSelectedId(node.id);
                          }}
                          tabIndex={0}
                          role="button"
                          aria-label={`${node.title}${node.kind === "note" ? ", note" : `, ${node.kind}`}`}
                        >
                          <circle
                            cx={point.x}
                            cy={point.y}
                            r={isReference ? 9 : 14}
                            className="graph-disc"
                          />
                          <text
                            x={point.x}
                            y={point.y}
                            textAnchor="middle"
                            dominantBaseline="central"
                            className="graph-label"
                          >
                            {shortTitle(node.title)}
                          </text>
                          <title>{node.title}</title>
                        </g>
                      );
                    })}
                  </svg>
                ) : (
                  <div className="graph-empty">
                    <Network />
                    <p>
                      {graph && graph.nodes.length === 0
                        ? "This vault has no notes yet."
                        : "No notes match the current filter."}
                    </p>
                    <button
                      type="button"
                      className="btn primary"
                      onClick={() => {
                        closeModal();
                        openNewNote();
                      }}
                    >
                      Create a note
                    </button>
                  </div>
                )}
              </div>
            )}
            {selected ? (
              <aside className="graph-details" aria-label="Selected node">
                <div className="graph-details-head">
                  <span className="graph-kind">{selected.kind}</span>
                  <button
                    type="button"
                    className="icon-btn sm"
                    onClick={() => setSelectedId(null)}
                    aria-label="Clear selection"
                  >
                    <X />
                  </button>
                </div>
                <h3>{selected.title}</h3>
                <p className="graph-details-path">
                  {selected.path || "Vault root"}
                </p>
                <div className="graph-details-meta">
                  {selected.kind === "note" ? (
                    <div className="graph-detail-row">
                      <span>Status</span>
                      <span className="graph-detail-value">
                        <StatusIcon
                          status={selected.status}
                          label={STATUS_LABEL[selected.status]}
                        />
                        {STATUS_LABEL[selected.status]}
                      </span>
                    </div>
                  ) : null}
                  <div className="graph-detail-row">
                    <span>Connections</span>
                    <strong>{selectedConnections}</strong>
                  </div>
                  {selected.target ? (
                    <div className="graph-detail-row">
                      <span>Target</span>
                      <strong>{selected.target}</strong>
                    </div>
                  ) : null}
                  {selected.flag ? (
                    <div className="graph-detail-row">
                      <span>Flag</span>
                      <code className="graph-detail-flag">
                        <Flag />
                        {selected.flag}
                      </code>
                    </div>
                  ) : null}
                  {selected.tags.length ? (
                    <div className="graph-detail-tags">
                      {selected.tags.map((tag) => (
                        <span key={tag}>#{tag}</span>
                      ))}
                    </div>
                  ) : null}
                  {selected.pinned ? (
                    <div className="graph-detail-row">
                      <span>Pinned</span>
                      <strong>Yes</strong>
                    </div>
                  ) : null}
                </div>
                <button
                  type="button"
                  className="btn primary graph-detail-open"
                  disabled={selected.kind !== "note"}
                  onClick={() => open(selected)}
                >
                  Open note <ArrowUpRight />
                </button>
              </aside>
            ) : null}
          </div>
        </>
      )}
    </Modal>
  );
}
