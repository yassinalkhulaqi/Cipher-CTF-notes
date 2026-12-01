import assert from "node:assert/strict";
import test from "node:test";

import {
  activatePanel,
  computeColumns,
  deserializeLayout,
  dockKeys,
  fitLayout,
  initialLayout,
  layoutSignature,
  movePanel,
  panelsOn,
  resizeEdge,
  serializeLayout,
  togglePanel,
  validateLayout,
} from "../src/features/workbench-surface/layout";
import {
  EMPTY_QUERY,
  activityWindow,
  applyFilters,
  cellDisplay,
  columnWidths,
  groupRows,
  paginate,
  runGrid,
  severityLabel,
  sortRows,
  sortBySeverity,
  toggleSort,
  virtualWindow,
  withFilter,
} from "../src/features/workbench-surface/grid";
import {
  activeTab,
  dirtyCount,
  initialWorkbenchState,
  reduceWorkbench,
  sideVisibility,
  workbenchSummary,
} from "../src/features/workbench-surface/state";
import {
  buildGridModel,
  gridAriaLabel,
} from "../src/features/workbench-surface/DataGrid";
import {
  displayField,
  fieldKindCounts,
  groupFields,
  inspectorSummary,
  sortFields,
} from "../src/features/workbench-surface/Inspector";
import {
  groupBySequence,
  loudestSeverity,
  severityCounts,
  timelineSummary,
} from "../src/features/workbench-surface/ActivityTimeline";
import {
  beginResize,
  workbenchAriaLabel,
} from "../src/features/workbench-surface/Workbench";
import {
  WorkbenchClient,
  WorkbenchClientError,
  actionLabel,
} from "../src/features/workbench-surface/api";
import {
  EMPTY_LAYOUT,
  clamp,
  isApiFailure,
  type ActivityEntry,
  type GridColumn,
  type GridRow,
  type PanelSpec,
} from "../src/features/workbench-surface/types";

const SPECS: PanelSpec[] = [
  {
    id: "nav.files",
    kind: "nav",
    title: "Files",
    side: "left",
    order: 0,
    minWidth: 180,
    minHeight: 120,
    closable: true,
    pinned: true,
    icon: "",
  },
  {
    id: "workbench.editor",
    kind: "editor",
    title: "Editor",
    side: "center",
    order: 0,
    minWidth: 180,
    minHeight: 120,
    closable: false,
    pinned: false,
    icon: "",
  },
  {
    id: "inspector.root",
    kind: "inspector",
    title: "Inspector",
    side: "right",
    order: 0,
    minWidth: 220,
    minHeight: 120,
    closable: true,
    pinned: false,
    icon: "",
  },
  {
    id: "activity.feed",
    kind: "activity",
    title: "Activity",
    side: "bottom",
    order: 0,
    minWidth: 180,
    minHeight: 160,
    closable: true,
    pinned: false,
    icon: "◎",
  },
];

const COLUMNS: GridColumn[] = [
  {
    key: "title",
    title: "Title",
    kind: "text",
    width: 300,
    align: "start",
    sortable: true,
    filterable: true,
  },
  {
    key: "count",
    title: "Count",
    kind: "number",
    width: 120,
    align: "end",
    sortable: true,
    filterable: true,
  },
  {
    key: "done",
    title: "Done",
    kind: "boolean",
    width: 80,
    align: "center",
    sortable: false,
    filterable: false,
  },
];

const ROWS: GridRow[] = [
  { key: "a", cells: { title: "Alpha", count: "5", done: "true" } },
  { key: "b", cells: { title: "Beta note", count: "12", done: "false" } },
  { key: "c", cells: { title: "Gamma", count: "3", done: "yes" } },
  { key: "d", cells: { title: "Delta", count: "n/a", done: "0" } },
];

const ENTRIES: ActivityEntry[] = [
  {
    sequence: 1,
    kind: "finding.created",
    actor: "user",
    summary: "Added F-1",
    target: "F-1",
    severity: "info",
    tags: ["finding"],
  },
  {
    sequence: 2,
    kind: "note.saved",
    actor: "user",
    summary: "Saved note",
    target: "N-1",
    severity: "success",
    tags: ["note"],
  },
  {
    sequence: 3,
    kind: "export.failed",
    actor: "system",
    summary: "Export failed",
    target: "R-1",
    severity: "error",
    tags: ["export"],
  },
];

test("initial layout places every panel and validates", () => {
  const layout = initialLayout(SPECS);
  assert.deepEqual(layout.left, ["nav.files"]);
  assert.deepEqual(layout.right, ["inspector.root"]);
  assert.deepEqual(layout.bottom, ["activity.feed"]);
  assert.equal(layout.activeCenter, "workbench.editor");
  assert.deepEqual(validateLayout(layout, SPECS), []);
  assert.deepEqual(dockKeys(layout), ["left", "center", "right", "bottom"]);
  assert.equal(panelsOn(layout, "left").length, 1);
});

test("layout mutations are pure and deterministic", () => {
  const layout = initialLayout(SPECS);
  const hidden = togglePanel(layout, "nav.files");
  assert.deepEqual(hidden.left, []);
  assert.deepEqual(layout.left, ["nav.files"]);
  const moved = movePanel(layout, "nav.files", "right", "inspector.root");
  assert.deepEqual(moved.right, ["nav.files", "inspector.root"]);
  assert.deepEqual(moved.left, []);
  const resized = resizeEdge(layout, "left", 9999);
  assert.equal(resized.leftWidth, 640);
  assert.equal(layout.leftWidth, 248);
  assert.equal(
    activatePanel(layout, "activity.feed").activeCenter,
    "workbench.editor",
  );
  assert.equal(
    activatePanel(layout, "workbench.editor").activeCenter,
    "workbench.editor",
  );
});

test("layout serialization round-trips and signature changes", () => {
  const layout = initialLayout(SPECS);
  const encoded = serializeLayout(layout);
  assert.deepEqual(deserializeLayout(encoded), layout);
  assert.equal(
    layoutSignature(layout),
    layoutSignature(deserializeLayout(encoded)),
  );
  assert.notEqual(
    layoutSignature(layout),
    layoutSignature(resizeEdge(layout, "left", 300)),
  );
  assert.deepEqual(deserializeLayout("bad"), { ...EMPTY_LAYOUT });
});

test("layout validation reports broken layouts", () => {
  const broken = {
    ...initialLayout(SPECS),
    left: ["ghost", "ghost"],
    center: [],
    activeCenter: "ghost",
  };
  const problems = validateLayout(broken, SPECS);
  assert.ok(problems.some((item) => item.includes("unknown panel")));
  assert.ok(problems.some((item) => item.includes("more than once")));
  assert.ok(problems.some((item) => item.includes("center dock")));
  assert.ok(problems.some((item) => item.includes("active panel")));
});

test("column math and resizing are bounded", () => {
  const layout = { ...initialLayout(SPECS), leftWidth: 400, rightWidth: 400 };
  const columns = computeColumns(1200, layout);
  assert.equal(columns.left, 400);
  assert.equal(columns.right, 400);
  assert.equal(columns.center, 1200 - 56 - 400 - 400 - 4);
  assert.ok(computeColumns(200, layout).center >= 0);
  assert.equal(fitLayout(layout, 600, 600).leftWidth, 200);
  assert.equal(
    beginResize({ side: "left", start: 100, size: 248 }, 180).size,
    328,
  );
  assert.equal(
    beginResize({ side: "right", start: 100, size: 296 }, 180).size,
    216,
  );
  assert.equal(
    beginResize({ side: "left", start: 0, size: 100 }, 10).size,
    110,
  );
  assert.equal(clamp(9, 0, 5), 5);
});

test("grid filters, sorting and grouping", () => {
  assert.deepEqual(
    applyFilters(ROWS, { ...EMPTY_QUERY, search: "note" }).map(
      (row) => row.key,
    ),
    ["b"],
  );
  assert.equal(applyFilters(ROWS, EMPTY_QUERY).length, 4);
  assert.deepEqual(
    sortRows(
      ROWS,
      { ...EMPTY_QUERY, sort: { column: "count", direction: "asc" } },
      COLUMNS,
    ).map((row) => row.key),
    ["d", "c", "a", "b"],
  );
  assert.deepEqual(
    sortRows(
      ROWS,
      { ...EMPTY_QUERY, sort: { column: "count", direction: "desc" } },
      COLUMNS,
    ).map((row) => row.key),
    ["b", "a", "c", "d"],
  );
  assert.equal(groupRows(ROWS, "done").length, 4);
  assert.deepEqual(groupRows(ROWS), []);
  assert.deepEqual(sortRows(ROWS, EMPTY_QUERY, COLUMNS), ROWS);
  assert.equal(cellDisplay(ROWS[0], COLUMNS[1]), "5");
  assert.equal(cellDisplay(ROWS[1], COLUMNS[2]), "—");
  assert.equal(cellDisplay(ROWS[2], COLUMNS[2]), "✓");
});

test("grid pagination, virtualization and width distribution", () => {
  const page = paginate(ROWS, { ...EMPTY_QUERY, page: 2, perPage: 2 });
  assert.deepEqual(
    page.rows.map((row) => row.key),
    ["c", "d"],
  );
  assert.equal(page.start, 3);
  assert.equal(page.end, 4);
  assert.equal(page.pageCount, 2);
  assert.deepEqual(virtualWindow(100, 0, 340, 34, 4), [0, 18]);
  assert.deepEqual(virtualWindow(0, 0, 340, 34), [0, 0]);
  const widths = columnWidths(COLUMNS, 800);
  assert.equal(widths.length, 3);
  assert.ok(widths.every((width) => width >= 80));
  assert.ok(
    Math.abs(widths.reduce((sum, width) => sum + width, 0) - 800) <= 10,
  );
  assert.deepEqual(columnWidths([], 500), []);
});

test("query helpers produce immutable updates", () => {
  const first = toggleSort(EMPTY_QUERY, "title");
  assert.deepEqual(first.sort, { column: "title", direction: "desc" });
  const second = toggleSort(first, "title");
  assert.deepEqual(second.sort, { column: "title", direction: "asc" });
  const filtered = withFilter(EMPTY_QUERY, {
    column: "title",
    op: "contains",
    value: "a",
  });
  assert.equal(filtered.filters.length, 1);
  assert.equal(
    withFilter(filtered, { column: "title", op: "equals", value: "b" }).filters
      .length,
    1,
  );
  assert.deepEqual(
    runGrid(ROWS, filtered, COLUMNS).rows.map((row) => row.key),
    ["a", "b", "c", "d"].filter((key) =>
      ROWS.find((row) => row.key === key)
        ?.cells.title.toLowerCase()
        .includes("a"),
    ),
  );
});

test("grid view model exposes visible slice and summary", () => {
  const model = buildGridModel(ROWS, COLUMNS, EMPTY_QUERY, 0, 68, 34, 800);
  assert.ok(model.visible.length <= 4);
  assert.equal(model.start, 0);
  assert.ok(model.summary.includes("of 4"));
  assert.deepEqual(
    gridAriaLabel({ total: 4, start: 1, end: 4 }).includes("4 rows"),
    true,
  );
});

test("workbench reducer handles panels, tabs, focus and selection", () => {
  let state = initialWorkbenchState({ layout: initialLayout(SPECS) });
  state = reduceWorkbench(state, { type: "resize", side: "right", size: 320 });
  assert.equal(state.layout.rightWidth, 320);
  state = reduceWorkbench(state, { type: "toggle-panel", id: "nav.files" });
  assert.deepEqual(state.layout.left, []);
  state = reduceWorkbench(state, {
    type: "tabs",
    tabs: [
      {
        id: "t1",
        title: "Alpha",
        panel: "workbench.editor",
        resource: "n:1",
        icon: "✎",
        dirty: true,
      },
    ],
  });
  assert.equal(dirtyCount(state), 1);
  assert.equal(activeTab(state)?.id, "t1");
  state = reduceWorkbench(state, { type: "clean-tab", id: "t1" });
  assert.equal(dirtyCount(state), 0);
  state = reduceWorkbench(state, { type: "focus", enabled: true });
  assert.deepEqual(sideVisibility(state), {
    left: false,
    right: false,
    bottom: false,
  });
  state = reduceWorkbench(state, { type: "select-row", key: "a" });
  assert.equal(state.selectedRow, "a");
  state = reduceWorkbench(state, { type: "reveal", enabled: true });
  assert.equal(state.revealSensitive, true);
  assert.equal(state.revision, 4);
  assert.ok(workbenchSummary(state).includes("r4"));
  assert.ok(workbenchAriaLabel(state).includes("1 tabs"));
});

test("inspector groups and masks fields", () => {
  const fields = [
    {
      label: "Token",
      value: "secret",
      group: "Security",
      kind: "text" as const,
      sensitive: true,
    },
    {
      label: "Title",
      value: "Alpha",
      group: "Details",
      kind: "text" as const,
      sensitive: false,
    },
    {
      label: "Count",
      value: "5",
      group: "Details",
      kind: "number" as const,
      sensitive: false,
    },
  ];
  const groups = groupFields(fields);
  assert.equal(groups.length, 2);
  assert.equal(groups[0].name, "Details");
  assert.equal(groups[1].sensitiveCount, 1);
  assert.equal(displayField(fields[0], false), "••••••••");
  assert.equal(displayField(fields[0], true), "secret");
  assert.equal(displayField({ ...fields[1], value: "" }, true), "—");
  assert.deepEqual(fieldKindCounts(fields), {
    text: 2,
    number: 1,
    date: 0,
    boolean: 0,
  });
  assert.equal(sortFields(fields)[0].group, "Details");
  assert.ok(inspectorSummary(fields).includes("1 sensitive"));
});

test("activity timeline filters, groups and summarizes", () => {
  const counts = severityCounts(ENTRIES);
  assert.equal(counts.info, 1);
  assert.equal(counts.success, 1);
  assert.equal(counts.error, 1);
  assert.equal(severityLabel("warning"), "Warning");
  assert.deepEqual(
    activityWindow(ENTRIES, { sequence: 1, limit: 2 }).map((e) => e.sequence),
    [2, 3],
  );
  assert.deepEqual(
    activityWindow(ENTRIES, {
      sequence: 0,
      limit: 10,
      severity: "success",
    }).map((e) => e.sequence),
    [2],
  );
  assert.equal(sortBySeverity(ENTRIES)[0].severity, "error");
  assert.equal(groupBySequence(ENTRIES, 2).length, 2);
  assert.equal(loudestSeverity(ENTRIES), "info");
  assert.ok(timelineSummary(ENTRIES).includes("0 warnings"));
});

test("workbench client encodes actions and raises typed errors", async () => {
  const client = new WorkbenchClient();
  assert.deepEqual(await client.listWorkspaces(), []);
  assert.ok(client.etagFor("workspace.list") !== undefined);
  assert.equal(client.requestCount, 1);
  assert.equal(
    actionLabel("layout.toggle", { panel: "nav.files" }),
    "layout.toggle(nav.files)",
  );
  const failure = new WorkbenchClientError("conflict", "bad", ["one"]);
  assert.equal(failure.code, "conflict");
  assert.deepEqual(failure.details, ["one"]);
  assert.equal(isApiFailure({ error: {} }), true);
  assert.equal(isApiFailure({ data: [] }), false);
});
