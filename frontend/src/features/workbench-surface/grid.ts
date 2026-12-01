/** Grid filtering, sorting, grouping, and virtualization. */

import {
  SEVERITY_RANK,
  clamp,
  type ActivityEntry,
  type ActivitySeverity,
  type FilterSpec,
  type GridColumn,
  type GridPage,
  type GridQuery,
  type GridRow,
} from "./types";

export const EMPTY_QUERY: GridQuery = {
  filters: [],
  page: 1,
  perPage: 50,
  search: "",
};

export function matchesFilter(value: string, filter: FilterSpec): boolean {
  const left = value.trim().toLowerCase();
  const right = filter.value.trim().toLowerCase();
  switch (filter.op) {
    case "contains":
      return left.includes(right);
    case "equals":
      return left === right;
    case "neq":
      return left !== right;
    case "starts":
      return left.startsWith(right);
    case "gt":
      return Number(left) > Number(right);
    case "lt":
      return Number(left) < Number(right);
    default:
      return false;
  }
}

export function applyFilters(rows: GridRow[], query: GridQuery): GridRow[] {
  const needle = query.search.trim().toLowerCase();
  return rows.filter((row) => {
    if (
      needle &&
      !Object.values(row.cells).some((cell) =>
        cell.toLowerCase().includes(needle),
      )
    ) {
      return false;
    }
    return query.filters.every((filter) =>
      matchesFilter(row.cells[filter.column] ?? "", filter),
    );
  });
}

function typed(value: string, kind: GridColumn["kind"]): string | number {
  if (kind === "number") {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : Number.NEGATIVE_INFINITY;
  }
  if (kind === "boolean") {
    return ["1", "true", "yes", "on"].includes(value.trim().toLowerCase())
      ? 1
      : 0;
  }
  return value.trim().toLowerCase();
}

export function sortRows(
  rows: GridRow[],
  query: GridQuery,
  columns: GridColumn[],
): GridRow[] {
  if (!query.sort) return [...rows];
  const kinds = new Map(columns.map((column) => [column.key, column.kind]));
  const kind = kinds.get(query.sort.column) ?? "text";
  const factor = query.sort.direction === "desc" ? -1 : 1;
  return [...rows].sort((left, right) => {
    const a = typed(left.cells[query.sort?.column ?? ""] ?? "", kind);
    const b = typed(right.cells[query.sort?.column ?? ""] ?? "", kind);
    let result = 0;
    if (a < b) result = -1;
    if (a > b) result = 1;
    if (result === 0) result = left.key.localeCompare(right.key);
    return result * factor;
  });
}

export function groupRows(
  rows: GridRow[],
  column?: string,
): { label: string; count: number }[] {
  if (!column) return [];
  const counts = new Map<string, number>();
  for (const row of rows) {
    const label = row.cells[column] || "—";
    counts.set(label, (counts.get(label) ?? 0) + 1);
  }
  return [...counts.entries()]
    .map(([label, count]) => ({ label, count }))
    .sort((a, b) => b.count - a.count || a.label.localeCompare(b.label));
}

export function paginate(
  rows: GridRow[],
  query: GridQuery,
  groups: { label: string; count: number }[] = [],
): GridPage {
  const total = rows.length;
  const perPage = clamp(query.perPage, 1, 200);
  const pageCount = Math.max(1, Math.ceil(total / perPage));
  const page = clamp(query.page, 1, pageCount);
  const startIndex = (page - 1) * perPage;
  return {
    rows: rows.slice(startIndex, startIndex + perPage),
    total,
    page,
    perPage,
    start: total ? startIndex + 1 : 0,
    end: Math.min(total, page * perPage),
    groups,
    pageCount,
  };
}

export function runGrid(
  rows: GridRow[],
  query: GridQuery,
  columns: GridColumn[],
): GridPage {
  const filtered = applyFilters(rows, query);
  const ordered = sortRows(filtered, query, columns);
  return paginate(ordered, query, groupRows(ordered, query.groupBy));
}

export function virtualWindow(
  total: number,
  scrollTop: number,
  viewportHeight: number,
  rowHeight: number,
  overscan = 4,
): [number, number] {
  if (total <= 0 || rowHeight <= 0 || viewportHeight <= 0) return [0, 0];
  const first = Math.max(
    0,
    Math.floor(scrollTop / rowHeight) - Math.max(0, overscan),
  );
  const visible = Math.ceil(viewportHeight / rowHeight);
  const last = Math.min(total, first + visible + Math.max(0, overscan) * 2);
  return [first, last];
}

export function columnWidths(
  columns: GridColumn[],
  available: number,
  minimum = 80,
): number[] {
  if (columns.length === 0) return [];
  const declared = columns.reduce((sum, column) => sum + column.width, 0) || 1;
  let widths = columns.map((column) =>
    Math.max(minimum, Math.floor((available * column.width) / declared)),
  );
  const used = widths.reduce((sum, width) => sum + width, 0);
  if (used > available && used > 0) {
    widths = widths.map((width) =>
      Math.max(minimum, Math.floor((width * available) / used)),
    );
  }
  return widths;
}

export function cellDisplay(row: GridRow, column: GridColumn): string {
  const value = row.cells[column.key] ?? "";
  if (column.kind === "boolean") {
    return ["1", "true", "yes", "on"].includes(value.trim().toLowerCase())
      ? "✓"
      : "—";
  }
  if (column.kind === "number" && value) {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed.toLocaleString() : value;
  }
  return value || "—";
}

export function alignClass(column: GridColumn): string {
  return `v5-align-${column.align}`;
}

export function toggleSort(query: GridQuery, column: string): GridQuery {
  const current = query.sort;
  const first =
    !current || current.column !== column || current.direction === "asc";
  return {
    ...query,
    sort: { column, direction: first ? "desc" : "asc" },
    page: 1,
  };
}

export function withFilter(query: GridQuery, filter: FilterSpec): GridQuery {
  return {
    ...query,
    filters: [
      ...query.filters.filter((item) => item.column !== filter.column),
      filter,
    ],
    page: 1,
  };
}

export function activityWindow(
  entries: ActivityEntry[],
  cursor: { sequence: number; limit: number; severity?: ActivitySeverity },
): ActivityEntry[] {
  return entries
    .filter((entry) => entry.sequence > cursor.sequence)
    .filter((entry) => !cursor.severity || entry.severity === cursor.severity)
    .slice(0, cursor.limit);
}

export function sortBySeverity(entries: ActivityEntry[]): ActivityEntry[] {
  return [...entries].sort(
    (a, b) => SEVERITY_RANK[b.severity] - SEVERITY_RANK[a.severity],
  );
}

export function severityLabel(severity: ActivitySeverity): string {
  return {
    info: "Info",
    success: "Success",
    warning: "Warning",
    error: "Error",
  }[severity];
}
