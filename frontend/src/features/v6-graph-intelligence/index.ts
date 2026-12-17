/** Public surface of the v6 graph intelligence feature. */

export * from "./types";

export {
  GraphClient,
  GraphClientError,
  GraphRoute,
  GRAPH_ROUTES,
  type GraphClientOptions,
  type GraphExport,
  type GraphHealth,
  type GraphListResult,
  type Transport,
} from "./api";

export {
  analyzeGraph,
  buildIndex,
  condensation,
  degreeOf,
  degreeTable,
  edgesOfRelation,
  filterGraph,
  findCycles,
  graphStats,
  isDag,
  neighborsOf,
  nodesOfKind,
  pageRank,
  ranking,
  reachable,
  shortestPath,
  strongComponents,
  subgraph,
  topologicalOrder,
  validateGraph,
  weakComponents,
  withEdge,
  withNode,
  withoutEdge,
  withoutNode,
  type Condensation,
  type DegreeEntry,
  type GraphIndex,
  type NeighborReport,
  type ValidationOptions,
} from "./graph";

export {
  centerX,
  centerY,
  layoutChecksum,
  layoutGraph,
  nextNodeId,
  nodeAt,
  nodesAtLevel,
  normalizeLayoutOptions,
} from "./layout";

export {
  applyGraphAction,
  canRedo,
  canUndo,
  createGraphWorkbenchStore,
  initialWorkbenchCore,
  selectFilteredDocument,
  selectIndex,
  selectLayout,
  selectNode,
  selectSelectedNode,
  selectVisibleIds,
  type GraphWorkbenchAction,
  type GraphWorkbenchCore,
  type GraphWorkbenchStore,
} from "./state";

export { FilterRail, type FilterRailProps } from "./FilterRail";
export { GraphCanvas, type GraphCanvasProps } from "./GraphCanvas";
export { GraphWorkbench, type GraphWorkbenchProps } from "./GraphWorkbench";
export { Legend, type LegendProps } from "./Legend";
export { NodeInspector, type NodeInspectorProps } from "./NodeInspector";
