/**
 * Inspector panel for the selected node: identity, tags, degree, influence and
 * incident edges with jump-to-neighbor buttons.
 */

import type { GraphIndex } from "./graph";
import {
  KIND_META,
  formatWeight,
  kindLabel,
  relationLabel,
  type RankingEntry,
} from "./types";

export interface NodeInspectorProps {
  readonly index: GraphIndex;
  readonly selectedId: string | null;
  readonly ranking?: readonly RankingEntry[];
  readonly onSelect: (id: string) => void;
}

export function NodeInspector({
  index,
  selectedId,
  ranking = [],
  onSelect,
}: NodeInspectorProps): JSX.Element {
  const node = selectedId === null ? undefined : index.nodeMap.get(selectedId);
  if (!node) {
    return (
      <section className="gi-inspector" aria-label="Node inspector">
        <h3 className="gi-inspector__title">Inspector</h3>
        <p className="gi-inspector__empty">
          Select a node on the canvas to inspect its tags, degree and edges.
        </p>
        <dl className="gi-metrics gi-metrics--muted">
          <div className="gi-metric">
            <dt>Nodes</dt>
            <dd>{index.nodes.length}</dd>
          </div>
          <div className="gi-metric">
            <dt>Edges</dt>
            <dd>{index.edges.length}</dd>
          </div>
        </dl>
      </section>
    );
  }
  const outgoing = index.outgoing.get(node.id) ?? [];
  const incoming = index.incoming.get(node.id) ?? [];
  const entry = ranking.find((row) => row.nodeId === node.id);
  const meta = KIND_META[node.kind];
  return (
    <section className="gi-inspector" aria-label="Node inspector">
      <header className="gi-inspector__header" data-kind={node.kind}>
        <span className="gi-inspector__glyph" aria-hidden="true">
          {meta.glyph}
        </span>
        <div>
          <h3 className="gi-inspector__title">{node.label}</h3>
          <p className="gi-inspector__subtitle">
            {kindLabel(node.kind)} · <code>{node.id}</code>
          </p>
        </div>
      </header>

      <dl className="gi-metrics">
        <div className="gi-metric">
          <dt>In degree</dt>
          <dd>{incoming.length}</dd>
        </div>
        <div className="gi-metric">
          <dt>Out degree</dt>
          <dd>{outgoing.length}</dd>
        </div>
        {entry ? (
          <>
            <div className="gi-metric">
              <dt>Rank</dt>
              <dd>#{entry.rank}</dd>
            </div>
            <div className="gi-metric">
              <dt>Influence</dt>
              <dd>{entry.influence.toFixed(3)}</dd>
            </div>
          </>
        ) : null}
      </dl>

      <div className="gi-inspector__section">
        <h4 className="gi-inspector__heading">Tags</h4>
        {node.tags.length === 0 ? (
          <p className="gi-inspector__empty">No tags</p>
        ) : (
          <ul className="gi-tag-list">
            {node.tags.map((tag) => (
              <li key={tag} className="gi-tag">
                {tag}
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="gi-inspector__section">
        <h4 className="gi-inspector__heading">Outgoing ({outgoing.length})</h4>
        {outgoing.length === 0 ? (
          <p className="gi-inspector__empty">No outgoing edges</p>
        ) : (
          <ul className="gi-edge-list">
            {outgoing.map((edge) => (
              <li
                key={`out-${edge.target}-${edge.relation}`}
                className="gi-edge-item"
              >
                <span
                  className="gi-swatch"
                  data-relation={edge.relation}
                  aria-hidden="true"
                />
                <button
                  type="button"
                  className="gi-link"
                  onClick={() => onSelect(edge.target)}
                >
                  {edge.target}
                </button>
                <span className="gi-edge-item__meta">
                  {relationLabel(edge.relation)} · {formatWeight(edge.weight)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="gi-inspector__section">
        <h4 className="gi-inspector__heading">Incoming ({incoming.length})</h4>
        {incoming.length === 0 ? (
          <p className="gi-inspector__empty">No incoming edges</p>
        ) : (
          <ul className="gi-edge-list">
            {incoming.map((edge) => (
              <li
                key={`in-${edge.source}-${edge.relation}`}
                className="gi-edge-item"
              >
                <span
                  className="gi-swatch"
                  data-relation={edge.relation}
                  aria-hidden="true"
                />
                <button
                  type="button"
                  className="gi-link"
                  onClick={() => onSelect(edge.source)}
                >
                  {edge.source}
                </button>
                <span className="gi-edge-item__meta">
                  {relationLabel(edge.relation)} · {formatWeight(edge.weight)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
