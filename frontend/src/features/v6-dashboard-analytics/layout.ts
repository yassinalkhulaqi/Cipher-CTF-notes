import {
  MAX_GRID_COLUMNS,
  MAX_GRID_ROWS,
  makeDashboard,
  makeWidget,
  validationIssue,
  type ChartType,
  type Dashboard,
  type GridPlacement,
  type ValidationIssue,
  type Widget,
} from "./types";

function cellKey(row: number, column: number): string {
  return `${row}:${column}`;
}

export function nextFreeSlot(
  occupied: ReadonlySet<string>,
  columns: number,
  span: number,
): [number, number] {
  for (let row = 0; row <= MAX_GRID_ROWS; row += 1) {
    for (let column = 0; column <= columns - span; column += 1) {
      let free = true;
      for (let offset = 0; offset < span; offset += 1) {
        if (occupied.has(cellKey(row, column + offset))) {
          free = false;
          break;
        }
      }
      if (free) return [row, column];
    }
  }
  throw new Error("Dashboard grid has no free slot");
}

export function placeWidgets(
  widgets: readonly Widget[],
  columns: number,
): GridPlacement[] {
  if (!Number.isInteger(columns) || columns < 1) {
    throw new Error("Grid columns must be a positive integer");
  }
  if (columns > MAX_GRID_COLUMNS) {
    throw new Error(`Grid supports at most ${MAX_GRID_COLUMNS} columns`);
  }
  const occupied = new Set<string>();
  const seen = new Set<string>();
  const placements: GridPlacement[] = [];
  for (const widget of widgets) {
    if (seen.has(widget.id)) {
      throw new Error(`Duplicate widget id: ${widget.id}`);
    }
    seen.add(widget.id);
    const span = Math.min(widget.span, columns);
    let row = widget.row;
    let column = widget.column;
    let collides = column + span > columns;
    if (!collides) {
      for (let offset = 0; offset < span; offset += 1) {
        if (occupied.has(cellKey(row, column + offset))) {
          collides = true;
          break;
        }
      }
    }
    let moved = false;
    if (collides) {
      [row, column] = nextFreeSlot(occupied, columns, span);
      moved = true;
    }
    for (let offset = 0; offset < span; offset += 1) {
      occupied.add(cellKey(row, column + offset));
    }
    placements.push({ id: widget.id, row, column, span, moved });
  }
  return placements.sort(
    (left, right) =>
      left.row - right.row ||
      left.column - right.column ||
      left.id.localeCompare(right.id),
  );
}

export function layoutRows(placements: readonly GridPlacement[]): number {
  return placements.length === 0
    ? 0
    : Math.max(...placements.map((placement) => placement.row)) + 1;
}

export function placementCells(placement: GridPlacement): string[] {
  return Array.from({ length: placement.span }, (_, offset) =>
    cellKey(placement.row, placement.column + offset),
  );
}

export function layoutCollisions(
  placements: readonly GridPlacement[],
): string[] {
  const occupied = new Set<string>();
  const collisions: string[] = [];
  for (const placement of placements) {
    const cells = placementCells(placement);
    if (cells.some((cell) => occupied.has(cell))) {
      collisions.push(placement.id);
      continue;
    }
    for (const cell of cells) occupied.add(cell);
  }
  return collisions;
}

export function placementMap(
  placements: readonly GridPlacement[],
): Map<string, GridPlacement> {
  return new Map(placements.map((placement) => [placement.id, placement]));
}

export function widgetWithPosition(
  widget: Widget,
  row: number,
  column: number,
): Widget {
  return makeWidget({ ...widget, row, column });
}

export function widgetWithSpan(widget: Widget, span: number): Widget {
  return makeWidget({ ...widget, span });
}

export function widgetWithChart(widget: Widget, chart: ChartType): Widget {
  return makeWidget({ ...widget, chart });
}

export function dashboardWithWidget(
  dashboard: Dashboard,
  widget: Widget,
): Dashboard {
  const entries = dashboard.widgets.filter((entry) => entry.id !== widget.id);
  return makeDashboard({
    ...dashboard,
    revision: dashboard.revision + 1,
    widgets: [...entries, widget],
  });
}

export function dashboardWithoutWidget(
  dashboard: Dashboard,
  widgetId: string,
): Dashboard {
  const needle = widgetId.trim().toLowerCase();
  return makeDashboard({
    ...dashboard,
    revision: dashboard.revision + 1,
    widgets: dashboard.widgets.filter((entry) => entry.id !== needle),
  });
}

export function dashboardMovedWidget(
  dashboard: Dashboard,
  widgetId: string,
  row: number,
  column: number,
): Dashboard {
  const needle = widgetId.trim().toLowerCase();
  const current = dashboard.widgets.find((entry) => entry.id === needle);
  if (current === undefined) throw new Error(`Unknown widget: ${widgetId}`);
  return dashboardWithWidget(
    dashboard,
    widgetWithPosition(current, row, column),
  );
}

export function dashboardResizedWidget(
  dashboard: Dashboard,
  widgetId: string,
  span: number,
): Dashboard {
  const needle = widgetId.trim().toLowerCase();
  const current = dashboard.widgets.find((entry) => entry.id === needle);
  if (current === undefined) throw new Error(`Unknown widget: ${widgetId}`);
  return dashboardWithWidget(dashboard, widgetWithSpan(current, span));
}

export function validateDashboardLayout(
  dashboard: Dashboard,
): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  const placements = placeWidgets(dashboard.widgets, dashboard.columns);
  for (const placement of placements) {
    if (placement.moved) {
      issues.push(
        validationIssue(
          "warning",
          "Widget was moved to avoid a collision",
          `widgets.${placement.id}`,
        ),
      );
    }
  }
  if (layoutRows(placements) > MAX_GRID_ROWS) {
    issues.push(
      validationIssue(
        "out_of_range",
        `Dashboard exceeds ${MAX_GRID_ROWS} rows`,
        "rows",
      ),
    );
  }
  return issues;
}

export function dashboardLayout(dashboard: Dashboard): {
  placements: GridPlacement[];
  rows: number;
} {
  const placements = placeWidgets(dashboard.widgets, dashboard.columns);
  return { placements, rows: layoutRows(placements) };
}

export function findWidget(
  dashboard: Dashboard,
  widgetId: string,
): Widget | null {
  const needle = widgetId.trim().toLowerCase();
  return dashboard.widgets.find((entry) => entry.id === needle) ?? null;
}

export function widgetIds(dashboard: Dashboard): string[] {
  return dashboard.widgets.map((widget) => widget.id);
}

export function widgetsUsingMetric(
  dashboard: Dashboard,
  metric: string,
): Widget[] {
  const needle = metric.trim().toLowerCase();
  return dashboard.widgets.filter((widget) => widget.metric === needle);
}
