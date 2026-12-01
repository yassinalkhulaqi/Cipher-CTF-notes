/** Virtualized, sortable, filterable data grid. */

import { useMemo, useRef, useState, type UIEvent } from "react";

import {
  EMPTY_QUERY,
  alignClass,
  cellDisplay,
  columnWidths,
  runGrid,
  toggleSort,
  virtualWindow,
  withFilter,
} from "./grid";
import type { FilterOp, GridColumn, GridQuery, GridRow } from "./types";

export interface DataGridProps {
  rows: GridRow[];
  columns: GridColumn[];
  query?: GridQuery;
  onQueryChange?: (query: GridQuery) => void;
  selectedKey?: string | null;
  onSelect?: (key: string) => void;
  rowHeight?: number;
  viewportHeight?: number;
  showGroups?: boolean;
}

export interface GridViewModel {
  start: number;
  end: number;
  visible: GridRow[];
  widths: number[];
  summary: string;
}

export function buildGridModel(
  rows: GridRow[],
  columns: GridColumn[],
  query: GridQuery,
  scrollTop: number,
  viewportHeight: number,
  rowHeight: number,
  availableWidth: number,
): GridViewModel {
  const page = runGrid(rows, query, columns);
  const [start, end] = virtualWindow(
    page.rows.length,
    scrollTop,
    viewportHeight,
    rowHeight,
  );
  return {
    start,
    end,
    visible: page.rows.slice(start, end),
    widths: columnWidths(columns, availableWidth),
    summary: `${page.start}-${page.end} of ${page.total} · page ${page.page}/${page.pageCount}`,
  };
}

const FILTER_OPTIONS: FilterOp[] = [
  "contains",
  "equals",
  "starts",
  "gt",
  "lt",
  "neq",
];

function FilterBar({
  query,
  onQueryChange,
  columns,
}: {
  query: GridQuery;
  onQueryChange: (query: GridQuery) => void;
  columns: GridColumn[];
}) {
  const [column, setColumn] = useState(columns[0]?.key ?? "");
  const [op, setOp] = useState<FilterOp>("contains");
  const [value, setValue] = useState("");
  return (
    <div className="v5-grid-filters">
      <input
        className="v5-grid-search"
        value={query.search}
        placeholder="Search all cells…"
        aria-label="Search grid"
        onChange={(event) =>
          onQueryChange({ ...query, search: event.target.value, page: 1 })
        }
      />
      <select
        className="v5-grid-select"
        value={column}
        aria-label="Filter column"
        onChange={(event) => setColumn(event.target.value)}
      >
        {columns.map((item) => (
          <option key={item.key} value={item.key}>
            {item.title}
          </option>
        ))}
      </select>
      <select
        className="v5-grid-select"
        value={op}
        aria-label="Filter operator"
        onChange={(event) => setOp(event.target.value as FilterOp)}
      >
        {FILTER_OPTIONS.map((item) => (
          <option key={item} value={item}>
            {item}
          </option>
        ))}
      </select>
      <input
        className="v5-grid-filter-value"
        value={value}
        placeholder="Value"
        aria-label="Filter value"
        onChange={(event) => setValue(event.target.value)}
      />
      <button
        type="button"
        className="v5-grid-apply"
        onClick={() => onQueryChange(withFilter(query, { column, op, value }))}
      >
        Apply filter
      </button>
      {query.filters.length > 0 && (
        <button
          type="button"
          className="v5-grid-clear"
          onClick={() => onQueryChange({ ...query, filters: [], page: 1 })}
        >
          Clear {query.filters.length}
        </button>
      )}
    </div>
  );
}

function GroupRail({
  groups,
  onSelect,
}: {
  groups: { label: string; count: number }[];
  onSelect: (label: string) => void;
}) {
  if (groups.length === 0) return null;
  return (
    <div className="v5-grid-groups" aria-label="Groups">
      {groups.map((group) => (
        <button
          type="button"
          key={group.label}
          onClick={() => onSelect(group.label)}
        >
          <span>{group.label}</span>
          <span className="v5-grid-group-count">{group.count}</span>
        </button>
      ))}
    </div>
  );
}

export function DataGrid({
  rows,
  columns,
  query = EMPTY_QUERY,
  onQueryChange,
  selectedKey = null,
  onSelect,
  rowHeight = 34,
  viewportHeight = 420,
  showGroups = true,
}: DataGridProps) {
  const [scrollTop, setScrollTop] = useState(0);
  const scrollRef = useRef<HTMLDivElement>(null);
  const width = scrollRef.current?.clientWidth ?? 900;
  const update = onQueryChange ?? (() => undefined);
  const model = useMemo(
    () =>
      buildGridModel(
        rows,
        columns,
        query,
        scrollTop,
        viewportHeight,
        rowHeight,
        width,
      ),
    [rows, columns, query, scrollTop, viewportHeight, rowHeight, width],
  );
  const page = runGrid(rows, query, columns);

  const onScroll = (event: UIEvent<HTMLDivElement>) => {
    setScrollTop(event.currentTarget.scrollTop);
  };

  return (
    <div className="v5-grid-root">
      <FilterBar query={query} onQueryChange={update} columns={columns} />
      {showGroups && (
        <GroupRail
          groups={page.groups}
          onSelect={(label) => update({ ...query, search: label, page: 1 })}
        />
      )}
      <div className="v5-grid-head" role="row">
        {columns.map((column, index) => (
          <div
            role="columnheader"
            key={column.key}
            className={`v5-grid-cell v5-grid-header-cell ${alignClass(column)}`}
            style={{ width: model.widths[index] ?? column.width }}
          >
            <button
              type="button"
              disabled={!column.sortable}
              onClick={() => update(toggleSort(query, column.key))}
            >
              {column.title}
              {query.sort?.column === column.key && (
                <span aria-hidden="true">
                  {query.sort.direction === "desc" ? " ↓" : " ↑"}
                </span>
              )}
            </button>
          </div>
        ))}
      </div>
      <div
        className="v5-grid-body v5-scroll"
        ref={scrollRef}
        style={{ height: viewportHeight }}
        onScroll={onScroll}
        role="rowgroup"
      >
        <div style={{ height: model.start * rowHeight }} aria-hidden="true" />
        {model.visible.map((row) => (
          <div
            className={`v5-grid-row${selectedKey === row.key ? " is-selected" : ""}`}
            role="row"
            key={row.key}
            onClick={() => onSelect?.(row.key)}
          >
            {columns.map((column, index) => (
              <div
                role="cell"
                key={column.key}
                className={`v5-grid-cell ${alignClass(column)}`}
                style={{ width: model.widths[index] ?? column.width }}
              >
                {cellDisplay(row, column)}
              </div>
            ))}
          </div>
        ))}
        <div
          style={{
            height: Math.max(0, (page.rows.length - model.end) * rowHeight),
          }}
          aria-hidden="true"
        />
      </div>
      <footer className="v5-grid-footer">
        <span>{model.summary}</span>
        <div>
          <button
            type="button"
            disabled={page.page <= 1}
            onClick={() => update({ ...query, page: page.page - 1 })}
          >
            ← Prev
          </button>
          <button
            type="button"
            disabled={page.page >= page.pageCount}
            onClick={() => update({ ...query, page: page.page + 1 })}
          >
            Next →
          </button>
        </div>
      </footer>
    </div>
  );
}

export function gridAriaLabel(page: GridPageLike): string {
  return `Grid with ${page.total} rows, showing ${page.start} to ${page.end}`;
}

interface GridPageLike {
  total: number;
  start: number;
  end: number;
}
