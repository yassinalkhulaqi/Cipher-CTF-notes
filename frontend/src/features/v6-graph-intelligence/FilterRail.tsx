/**
 * Filter rail: node kinds, edge relations, minimum weight, tags and text.
 *
 * Every control is a labeled native input inside a fieldset, so keyboard and
 * screen-reader users get the same behavior as pointer users. The rail is
 * purely presentational: it emits intent callbacks and never owns state.
 */

import { useId } from "react";

import {
  KIND_META,
  NODE_KINDS,
  RELATIONS,
  filterDescription,
  formatWeight,
  isFilterEmpty,
  kindLabel,
  relationLabel,
  type GraphFilter,
  type NodeKind,
  type Relation,
} from "./types";

export interface FilterRailProps {
  readonly filter: GraphFilter;
  readonly kindCounts?: ReadonlyMap<NodeKind, number>;
  readonly relationCounts?: ReadonlyMap<Relation, number>;
  readonly onToggleKind: (kind: NodeKind) => void;
  readonly onToggleRelation: (relation: Relation) => void;
  readonly onMinWeight: (value: number) => void;
  readonly onTag: (tag: string) => void;
  readonly onQuery: (value: string) => void;
  readonly onReset: () => void;
}

export const MAX_WEIGHT_SLIDER = 10;

export function FilterRail({
  filter,
  kindCounts,
  relationCounts,
  onToggleKind,
  onToggleRelation,
  onMinWeight,
  onTag,
  onQuery,
  onReset,
}: FilterRailProps): JSX.Element {
  const queryId = useId();
  const tagId = useId();
  const weightId = useId();
  const empty = isFilterEmpty(filter);

  return (
    <aside className="gi-rail" aria-label="Graph filters">
      <header className="gi-rail__header">
        <h3 className="gi-rail__title">Filters</h3>
        <button
          type="button"
          className="gi-button gi-button--ghost"
          onClick={onReset}
          disabled={empty}
        >
          Reset
        </button>
      </header>
      <p className="gi-rail__summary" data-empty={empty}>
        {filterDescription(filter)}
      </p>

      <fieldset className="gi-fieldset">
        <legend>Node kind</legend>
        <div className="gi-chip-grid">
          {NODE_KINDS.map((kind) => {
            const checked = filter.kinds.includes(kind);
            const count = kindCounts?.get(kind) ?? 0;
            return (
              <label
                key={kind}
                className="gi-chip"
                data-kind={kind}
                data-checked={checked}
              >
                <input
                  type="checkbox"
                  className="gi-chip__input"
                  checked={checked}
                  onChange={() => onToggleKind(kind)}
                />
                <span className="gi-chip__glyph" aria-hidden="true">
                  {KIND_META[kind].glyph}
                </span>
                <span className="gi-chip__label">{kindLabel(kind)}</span>
                <span className="gi-chip__count">{count}</span>
              </label>
            );
          })}
        </div>
      </fieldset>

      <fieldset className="gi-fieldset">
        <legend>Relation</legend>
        <div className="gi-chip-grid">
          {RELATIONS.map((relation) => {
            const checked = filter.relations.includes(relation);
            const count = relationCounts?.get(relation) ?? 0;
            return (
              <label
                key={relation}
                className="gi-chip gi-chip--relation"
                data-relation={relation}
                data-checked={checked}
              >
                <input
                  type="checkbox"
                  className="gi-chip__input"
                  checked={checked}
                  onChange={() => onToggleRelation(relation)}
                />
                <span
                  className="gi-swatch"
                  data-relation={relation}
                  aria-hidden="true"
                />
                <span className="gi-chip__label">
                  {relationLabel(relation)}
                </span>
                <span className="gi-chip__count">{count}</span>
              </label>
            );
          })}
        </div>
      </fieldset>

      <div className="gi-field">
        <label htmlFor={weightId} className="gi-field__label">
          Minimum weight{" "}
          <span className="gi-field__value">
            {formatWeight(filter.minWeight)}
          </span>
        </label>
        <input
          id={weightId}
          className="gi-range"
          type="range"
          min={0}
          max={MAX_WEIGHT_SLIDER}
          step={0.1}
          value={Math.min(MAX_WEIGHT_SLIDER, filter.minWeight)}
          aria-valuetext={`${formatWeight(filter.minWeight)} or more`}
          onChange={(event) => onMinWeight(Number(event.target.value))}
        />
      </div>

      <div className="gi-field">
        <label htmlFor={tagId} className="gi-field__label">
          Tag
        </label>
        <input
          id={tagId}
          className="gi-input"
          type="text"
          value={filter.tags.join(", ")}
          placeholder="prod, c2, scope"
          onChange={(event) => onTag(event.target.value.split(",")[0] ?? "")}
        />
      </div>

      <div className="gi-field">
        <label htmlFor={queryId} className="gi-field__label">
          Search
        </label>
        <input
          id={queryId}
          className="gi-input"
          type="search"
          value={filter.query}
          placeholder="id, label or tag"
          onChange={(event) => onQuery(event.target.value)}
        />
      </div>

      <p className="gi-rail__hint">
        Filtering by relation or weight also hides nodes that lose every edge.
      </p>
    </aside>
  );
}
