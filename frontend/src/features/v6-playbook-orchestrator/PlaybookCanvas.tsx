/**
 * Accessible SVG canvas for the layered playbook DAG.
 *
 * Nodes are focusable buttons with roving arrow-key navigation; edges are
 * decorative and describe themselves through a <title>. Step status is
 * exposed through `data-status` so the stylesheet owns every color.
 */

import { useId, useMemo, useRef, type KeyboardEvent } from "react";

import {
  orderedNodes,
  type LayoutNode,
  type PlaybookLayout,
  edgeLabel,
} from "./layout";
import { StepStatus, statusGlyph, statusLabel } from "./types";

export interface PlaybookCanvasProps {
  readonly layout: PlaybookLayout;
  readonly selectedId: string | null;
  readonly hoveredId?: string | null;
  readonly statuses?: Readonly<Record<string, StepStatus>>;
  readonly onSelect: (id: string) => void;
  readonly onHover?: (id: string | null) => void;
  readonly ariaLabel?: string;
}

function markerIdFor(rawId: string): string {
  return `po-arrow-${rawId.replace(/[^a-zA-Z0-9_-]/g, "")}`;
}

function nodeStatus(
  node: LayoutNode,
  statuses: Readonly<Record<string, StepStatus>>,
): StepStatus {
  return statuses[node.id] ?? StepStatus.PENDING;
}

export function PlaybookCanvas({
  layout,
  selectedId,
  hoveredId = null,
  statuses = {},
  onSelect,
  onHover,
  ariaLabel = "Playbook dependency graph",
}: PlaybookCanvasProps): JSX.Element {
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
      case "Home": {
        event.preventDefault();
        const first = ordered[0];
        onSelect(first.id);
        focusNode(first.id);
        break;
      }
      case "End": {
        event.preventDefault();
        const last = ordered[ordered.length - 1];
        onSelect(last.id);
        focusNode(last.id);
        break;
      }
      default:
        break;
    }
  };

  if (layout.nodes.length === 0) {
    return (
      <div className="po-canvas po-canvas--empty" role="status">
        <p className="po-canvas__empty-title">No steps to display</p>
        <p className="po-canvas__empty-hint">
          Add a step to the playbook to see its dependency graph.
        </p>
      </div>
    );
  }

  const width = Math.max(1, layout.width);
  const height = Math.max(1, layout.height);

  return (
    <div className="po-canvas">
      <svg
        className="po-canvas__svg"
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
        <g className="po-edge-layer">
          {layout.edges.map((edge, position) => (
            <g
              key={`${edge.source}-${edge.target}-${position}`}
              className="po-edge"
              aria-hidden="true"
            >
              <line
                className="po-edge__line"
                x1={edge.x1}
                y1={edge.y1}
                x2={edge.x2}
                y2={edge.y2}
                markerEnd={`url(#${markerId})`}
              />
              <title>{edgeLabel(edge)}</title>
            </g>
          ))}
        </g>
        <g className="po-node-layer">
          {ordered.map((node) => {
            const selected = node.id === selectedId;
            const hovered = node.id === hoveredId;
            const status = nodeStatus(node, statuses);
            return (
              <g
                key={node.id}
                ref={(element) => {
                  if (element) refs.current.set(node.id, element);
                  else refs.current.delete(node.id);
                }}
                className={[
                  "po-node",
                  selected ? "po-node--selected" : "",
                  hovered ? "po-node--hovered" : "",
                ]
                  .filter(Boolean)
                  .join(" ")}
                data-status={status}
                role="button"
                tabIndex={0}
                aria-pressed={selected}
                aria-label={`Step ${node.label}, ${statusLabel(status)}, level ${node.level + 1}`}
                onClick={() => onSelect(node.id)}
                onKeyDown={(event) => handleKeyDown(event, node)}
                onMouseEnter={() => onHover?.(node.id)}
                onMouseLeave={() => onHover?.(null)}
                onFocus={() => onHover?.(node.id)}
                onBlur={() => onHover?.(null)}
              >
                <rect
                  className="po-node__box"
                  x={node.x}
                  y={node.y}
                  width={node.width}
                  height={node.height}
                  rx={10}
                />
                <text
                  className="po-node__glyph"
                  x={node.x + 14}
                  y={node.y + node.height / 2 + 5}
                  aria-hidden="true"
                >
                  {statusGlyph(status)}
                </text>
                <text
                  className="po-node__label"
                  x={node.x + 34}
                  y={node.y + node.height / 2 + 5}
                >
                  {node.label}
                </text>
                <title>
                  {node.id}: {statusLabel(status)} · {node.dependencies.length}{" "}
                  dependenc
                  {node.dependencies.length === 1 ? "y" : "ies"}
                </title>
              </g>
            );
          })}
        </g>
      </svg>
    </div>
  );
}
