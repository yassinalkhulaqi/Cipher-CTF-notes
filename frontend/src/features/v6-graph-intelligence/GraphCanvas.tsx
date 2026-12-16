/**
 * Accessible SVG canvas for a layered graph layout.
 *
 * Nodes are focusable buttons with roving arrow-key navigation; edges are
 * decorative and expose their description through a <title>. Relation styling
 * is driven by `data-relation` so the stylesheet owns every color.
 */

import { useId, useMemo, useRef, type KeyboardEvent } from "react";

import {
  KIND_META,
  RELATION_META,
  kindLabel,
  relationLabel,
  truncate,
  type GraphLayout,
  type LayoutEdge,
  type LayoutNode,
} from "./types";

export interface GraphCanvasProps {
  readonly layout: GraphLayout;
  readonly selectedId: string | null;
  readonly hoveredId?: string | null;
  readonly onSelect: (id: string) => void;
  readonly onHover?: (id: string | null) => void;
  readonly ariaLabel?: string;
}

export function orderedNodes(layout: GraphLayout): LayoutNode[] {
  return [...layout.nodes].sort((left, right) =>
    left.level === right.level
      ? left.order - right.order
      : left.level - right.level,
  );
}

export function edgeStrokeWidth(weight: number): number {
  if (!Number.isFinite(weight) || weight <= 0) return 1;
  return 1 + Math.min(3, Math.log2(weight + 1));
}

export function loopPath(node: LayoutNode): string {
  const x = node.x + node.width / 2;
  const y = node.y;
  const radius = Math.max(12, Math.min(24, node.width / 6));
  return `M ${x - radius / 2} ${y} C ${x - radius * 2} ${y - radius * 2}, ${
    x + radius * 2
  } ${y - radius * 2}, ${x + radius / 2} ${y}`;
}

function markerIdFor(rawId: string): string {
  return `gi-arrow-${rawId.replace(/[^a-zA-Z0-9_-]/g, "")}`;
}

function edgeTitle(edge: LayoutEdge): string {
  return `${edge.source} → ${edge.target} · ${relationLabel(edge.relation)} · weight ${edge.weight}`;
}

export function GraphCanvas({
  layout,
  selectedId,
  hoveredId = null,
  onSelect,
  onHover,
  ariaLabel = "Graph canvas",
}: GraphCanvasProps): JSX.Element {
  const rawId = useId();
  const markerId = markerIdFor(rawId);
  const ordered = useMemo(() => orderedNodes(layout), [layout]);
  const refs = useRef(new Map<string, SVGGElement>());

  const focusNode = (id: string): void => {
    refs.current.get(id)?.focus();
  };

  const move = (current: string, delta: number): void => {
    if (ordered.length === 0) return;
    const position = ordered.findIndex((node) => node.id === current);
    const next = ordered[(position + delta + ordered.length) % ordered.length];
    onSelect(next.id);
    focusNode(next.id);
  };

  const handleKeyDown = (
    event: KeyboardEvent<SVGGElement>,
    node: LayoutNode,
  ): void => {
    switch (event.key) {
      case "Enter":
      case " ":
        event.preventDefault();
        onSelect(node.id);
        break;
      case "ArrowRight":
      case "ArrowDown":
        event.preventDefault();
        move(node.id, 1);
        break;
      case "ArrowLeft":
      case "ArrowUp":
        event.preventDefault();
        move(node.id, -1);
        break;
      case "Home":
        event.preventDefault();
        onSelect(ordered[0].id);
        focusNode(ordered[0].id);
        break;
      case "End":
        event.preventDefault();
        const last = ordered[ordered.length - 1];
        onSelect(last.id);
        focusNode(last.id);
        break;
      default:
        break;
    }
  };

  if (layout.nodes.length === 0) {
    return (
      <div className="gi-canvas gi-canvas--empty" role="status">
        <p className="gi-canvas__empty-title">
          No nodes match the current filters
        </p>
        <p className="gi-canvas__empty-hint">
          Clear a filter or reset the rail to see the graph.
        </p>
      </div>
    );
  }

  const width = Math.max(1, layout.width);
  const height = Math.max(1, layout.height);

  return (
    <div className="gi-canvas">
      <svg
        className="gi-canvas__svg"
        viewBox={`0 0 ${width} ${height}`}
        role="group"
        aria-label={ariaLabel}
        data-direction={layout.direction}
      >
        <defs>
          <marker
            id={markerId}
            viewBox="0 0 10 10"
            refX="9"
            refY="5"
            markerWidth="6"
            markerHeight="6"
            orient="auto-start-reverse"
          >
            <path d="M 0 0 L 10 5 L 0 10 z" fill="context-stroke" />
          </marker>
        </defs>
        <g className="gi-edge-layer">
          {layout.edges.map((edge, position) => {
            const key = `${edge.source}-${edge.target}-${edge.relation}-${position}`;
            const source = layout.nodes.find((node) => node.id === edge.source);
            const selfLoop =
              edge.source === edge.target && source !== undefined;
            return (
              <g
                key={key}
                className={`gi-edge gi-edge--${edge.relation}`}
                data-relation={edge.relation}
                aria-hidden="true"
              >
                {selfLoop ? (
                  <path
                    className="gi-edge__line"
                    d={loopPath(source)}
                    style={{ strokeWidth: edgeStrokeWidth(edge.weight) }}
                  />
                ) : (
                  <line
                    className="gi-edge__line"
                    x1={edge.x1}
                    y1={edge.y1}
                    x2={edge.x2}
                    y2={edge.y2}
                    strokeDasharray={
                      RELATION_META[edge.relation].dashed ? "6 4" : undefined
                    }
                    markerEnd={`url(#${markerId})`}
                    style={{ strokeWidth: edgeStrokeWidth(edge.weight) }}
                  />
                )}
                <title>{edgeTitle(edge)}</title>
              </g>
            );
          })}
        </g>
        <g className="gi-node-layer">
          {ordered.map((node) => {
            const selected = node.id === selectedId;
            const hovered = node.id === hoveredId;
            const meta = KIND_META[node.kind];
            return (
              <g
                key={node.id}
                ref={(element) => {
                  if (element) refs.current.set(node.id, element);
                  else refs.current.delete(node.id);
                }}
                className={[
                  "gi-node",
                  selected ? "gi-node--selected" : "",
                  hovered ? "gi-node--hovered" : "",
                ]
                  .filter(Boolean)
                  .join(" ")}
                data-kind={node.kind}
                role="button"
                tabIndex={0}
                aria-pressed={selected}
                aria-label={`${kindLabel(node.kind)} ${node.label}`}
                onClick={() => onSelect(node.id)}
                onKeyDown={(event) => handleKeyDown(event, node)}
                onMouseEnter={() => onHover?.(node.id)}
                onMouseLeave={() => onHover?.(null)}
                onFocus={() => onHover?.(node.id)}
                onBlur={() => onHover?.(null)}
              >
                <rect
                  className="gi-node__box"
                  x={node.x}
                  y={node.y}
                  width={node.width}
                  height={node.height}
                  rx={10}
                />
                <text
                  className="gi-node__glyph"
                  x={node.x + 14}
                  y={node.y + node.height / 2 + 5}
                >
                  {meta.glyph}
                </text>
                <text
                  className="gi-node__label"
                  x={node.x + 34}
                  y={node.y + node.height / 2 + 5}
                >
                  {truncate(
                    node.label,
                    Math.max(8, Math.floor((node.width - 44) / 7)),
                  )}
                </text>
                <title>
                  {meta.label}: {node.label}
                </title>
              </g>
            );
          })}
        </g>
      </svg>
    </div>
  );
}
