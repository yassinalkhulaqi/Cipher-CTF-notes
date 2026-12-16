/**
 * Legend mapping node kinds and edge relations to their visual language.
 */

import {
  KIND_META,
  NODE_KINDS,
  RELATIONS,
  RELATION_META,
  kindLabel,
  relationLabel,
  type NodeKind,
  type Relation,
} from "./types";

export interface LegendProps {
  readonly kinds?: readonly NodeKind[];
  readonly relations?: readonly Relation[];
  readonly compact?: boolean;
}

export function Legend({
  kinds = NODE_KINDS,
  relations = RELATIONS,
  compact = false,
}: LegendProps): JSX.Element {
  return (
    <section
      className={`gi-legend${compact ? " gi-legend--compact" : ""}`}
      aria-label="Legend"
    >
      <div className="gi-legend__group">
        <h4 className="gi-legend__heading">Node kinds</h4>
        <ul className="gi-legend__list">
          {kinds.map((kind) => (
            <li key={kind} className="gi-legend__item" data-kind={kind}>
              <span className="gi-legend__glyph" aria-hidden="true">
                {KIND_META[kind].glyph}
              </span>
              {kindLabel(kind)}
            </li>
          ))}
        </ul>
      </div>
      <div className="gi-legend__group">
        <h4 className="gi-legend__heading">Relations</h4>
        <ul className="gi-legend__list">
          {relations.map((relation) => (
            <li
              key={relation}
              className="gi-legend__item"
              data-relation={relation}
            >
              <span
                className="gi-legend__line"
                data-relation={relation}
                data-dashed={RELATION_META[relation].dashed}
                aria-hidden="true"
              />
              {relationLabel(relation)}
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
