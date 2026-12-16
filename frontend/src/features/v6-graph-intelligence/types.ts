/**
 * Shared contracts for the v6 graph intelligence feature.
 *
 * The TypeScript model mirrors the Python package in
 * `src/redscribe/v6/graph_intel`: nodes are typed and tagged, edges are
 * directed and weighted, documents normalize into a canonical order, and all
 * derived values are pure functions of the input. Nothing here reads the clock
 * or generates random identifiers, so checksums and layouts are reproducible.
 */

export const NodeKind = {
  HOST: "host",
  USER: "user",
  SERVICE: "service",
  DOMAIN: "domain",
  CREDENTIAL: "credential",
  VULNERABILITY: "vulnerability",
  FILE: "file",
  PROCESS: "process",
  NETWORK: "network",
  ORGANIZATION: "organization",
  OTHER: "other",
} as const;
export type NodeKind = (typeof NodeKind)[keyof typeof NodeKind];

export const Relation = {
  RELATES: "relates",
  CONTAINS: "contains",
  CONNECTS: "connects",
  AUTHENTICATES: "authenticates",
  OWNS: "owns",
  EXPOSES: "exposes",
  RUNS: "runs",
  DEPENDS_ON: "depends_on",
  COMMUNICATES: "communicates",
  TRUSTS: "trusts",
  DERIVES: "derives",
  MENTIONS: "mentions",
} as const;
export type Relation = (typeof Relation)[keyof typeof Relation];

export type Direction = "out" | "in" | "both";
export type LayoutDirection = "vertical" | "horizontal";

export const NODE_KINDS: readonly NodeKind[] = Object.values(NodeKind);
export const RELATIONS: readonly Relation[] = Object.values(Relation);
export const DIRECTIONS: readonly Direction[] = ["out", "in", "both"];

export const MAX_NODE_ID = 128;
export const MAX_LABEL_LENGTH = 200;
export const MAX_TAG_LENGTH = 48;
export const MAX_TAGS = 32;
export const MAX_CYCLES = 100;
export const MAX_EXPANSIONS = 50_000;
export const DEFAULT_LAYOUT: LayoutOptions = {
  direction: "vertical",
  nodeWidth: 180,
  nodeHeight: 44,
  gapX: 48,
  gapY: 72,
  margin: 24,
};

const NODE_ID_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/;
const TAG_PATTERN = /^[a-z0-9][a-z0-9._-]*$/;

export interface GraphNode {
  readonly id: string;
  readonly kind: NodeKind;
  readonly label: string;
  readonly tags: readonly string[];
}

export interface GraphEdge {
  readonly source: string;
  readonly target: string;
  readonly relation: Relation;
  readonly weight: number;
}

export interface GraphDocument {
  readonly id: string;
  readonly title: string;
  readonly nodes: readonly GraphNode[];
  readonly edges: readonly GraphEdge[];
  readonly tags: readonly string[];
  readonly revision: number;
}

export interface GraphFilter {
  readonly kinds: readonly NodeKind[];
  readonly relations: readonly Relation[];
  readonly minWeight: number;
  readonly tags: readonly string[];
  readonly query: string;
}

export interface ValidationIssue {
  readonly code: string;
  readonly message: string;
  readonly path: string;
}

export interface ValidationReport {
  readonly ok: boolean;
  readonly issues: readonly ValidationIssue[];
  readonly errors: number;
  readonly warnings: number;
}

export interface RankingEntry {
  readonly nodeId: string;
  readonly rank: number;
  readonly degree: number;
  readonly inDegree: number;
  readonly outDegree: number;
  readonly weightedDegree: number;
  readonly influence: number;
}

export interface Component {
  readonly index: number;
  readonly nodeIds: readonly string[];
  readonly edgeCount: number;
}

export interface Cycle {
  readonly nodes: readonly string[];
  readonly length: number;
}

export interface PathResult {
  readonly source: string;
  readonly target: string;
  readonly found: boolean;
  readonly path: readonly string[];
  readonly hops: number;
  readonly totalWeight: number;
  readonly visited: number;
}

export interface GraphStats {
  readonly nodeCount: number;
  readonly edgeCount: number;
  readonly componentCount: number;
  readonly density: number;
  readonly isolatedNodes: number;
  readonly selfLoops: number;
  readonly averageDegree: number;
  readonly maxDegree: number;
  readonly totalWeight: number;
}

export interface LayoutOptions {
  readonly direction: LayoutDirection;
  readonly nodeWidth: number;
  readonly nodeHeight: number;
  readonly gapX: number;
  readonly gapY: number;
  readonly margin: number;
}

export interface LayoutNode {
  readonly id: string;
  readonly label: string;
  readonly kind: NodeKind;
  readonly level: number;
  readonly order: number;
  readonly x: number;
  readonly y: number;
  readonly width: number;
  readonly height: number;
}

export interface LayoutEdge {
  readonly source: string;
  readonly target: string;
  readonly relation: Relation;
  readonly weight: number;
  readonly x1: number;
  readonly y1: number;
  readonly x2: number;
  readonly y2: number;
}

export interface GraphLayout {
  readonly graphId: string;
  readonly nodes: readonly LayoutNode[];
  readonly edges: readonly LayoutEdge[];
  readonly width: number;
  readonly height: number;
  readonly levels: number;
  readonly direction: LayoutDirection;
}

export interface GraphAnalysis {
  readonly graphId: string;
  readonly stats: GraphStats;
  readonly components: readonly Component[];
  readonly cycles: readonly Cycle[];
  readonly ranking: readonly RankingEntry[];
  readonly hasCycles: boolean;
}

export interface KindMeta {
  readonly label: string;
  readonly glyph: string;
  readonly tone: string;
}

export interface RelationMeta {
  readonly label: string;
  readonly dashed: boolean;
}

export const KIND_META: Record<NodeKind, KindMeta> = {
  [NodeKind.HOST]: { label: "Host", glyph: "▣", tone: "info" },
  [NodeKind.USER]: { label: "User", glyph: "☺", tone: "accent" },
  [NodeKind.SERVICE]: { label: "Service", glyph: "⚙", tone: "success" },
  [NodeKind.DOMAIN]: { label: "Domain", glyph: "◈", tone: "warning" },
  [NodeKind.CREDENTIAL]: { label: "Credential", glyph: "⚿", tone: "danger" },
  [NodeKind.VULNERABILITY]: {
    label: "Vulnerability",
    glyph: "⚠",
    tone: "danger",
  },
  [NodeKind.FILE]: { label: "File", glyph: "▤", tone: "neutral" },
  [NodeKind.PROCESS]: { label: "Process", glyph: "◉", tone: "info" },
  [NodeKind.NETWORK]: { label: "Network", glyph: "⌁", tone: "warning" },
  [NodeKind.ORGANIZATION]: {
    label: "Organization",
    glyph: "◫",
    tone: "accent",
  },
  [NodeKind.OTHER]: { label: "Other", glyph: "◇", tone: "neutral" },
};

export const RELATION_META: Record<Relation, RelationMeta> = {
  [Relation.RELATES]: { label: "Relates", dashed: false },
  [Relation.CONTAINS]: { label: "Contains", dashed: false },
  [Relation.CONNECTS]: { label: "Connects", dashed: false },
  [Relation.AUTHENTICATES]: { label: "Authenticates", dashed: true },
  [Relation.OWNS]: { label: "Owns", dashed: false },
  [Relation.EXPOSES]: { label: "Exposes", dashed: true },
  [Relation.RUNS]: { label: "Runs", dashed: false },
  [Relation.DEPENDS_ON]: { label: "Depends on", dashed: true },
  [Relation.COMMUNICATES]: { label: "Communicates", dashed: true },
  [Relation.TRUSTS]: { label: "Trusts", dashed: false },
  [Relation.DERIVES]: { label: "Derives", dashed: true },
  [Relation.MENTIONS]: { label: "Mentions", dashed: true },
};

export function isNodeKind(value: unknown): value is NodeKind {
  return (
    typeof value === "string" &&
    (NODE_KINDS as readonly string[]).includes(value)
  );
}

export function isRelation(value: unknown): value is Relation {
  return (
    typeof value === "string" &&
    (RELATIONS as readonly string[]).includes(value)
  );
}

export function parseNodeKind(value: unknown): NodeKind {
  if (isNodeKind(value)) return value;
  if (typeof value === "string") {
    const normalized = value.trim().toLowerCase();
    if ((NODE_KINDS as readonly string[]).includes(normalized)) {
      return normalized as NodeKind;
    }
  }
  throw new Error(`Unknown node kind: ${String(value)}`);
}

export function parseRelation(value: unknown): Relation {
  if (isRelation(value)) return value;
  if (typeof value === "string") {
    const normalized = value
      .trim()
      .toLowerCase()
      .replace(/[\s-]+/g, "_")
      .replace(/_+/g, "_")
      .replace(/^_+|_+$/g, "");
    if ((RELATIONS as readonly string[]).includes(normalized)) {
      return normalized as Relation;
    }
  }
  throw new Error(`Unknown relation: ${String(value)}`);
}

export function parseDirection(value: unknown): Direction {
  if (value === "out" || value === "in" || value === "both") return value;
  throw new Error(`Unknown direction: ${String(value)}`);
}

export function kindLabel(kind: NodeKind): string {
  return KIND_META[kind].label;
}

export function relationLabel(relation: Relation): string {
  return RELATION_META[relation].label;
}

export function normalizeTag(raw: string): string {
  if (typeof raw !== "string") throw new Error("Tag must be text");
  const normalized = raw.trim().toLowerCase().replace(/\s+/g, "-");
  if (!normalized || normalized.length > MAX_TAG_LENGTH) {
    throw new Error(`Tag must be 1-${MAX_TAG_LENGTH} characters`);
  }
  if (!TAG_PATTERN.test(normalized)) {
    throw new Error(`Tag contains unsupported characters: ${raw}`);
  }
  return normalized;
}

export function normalizeTags(values: Iterable<string>): string[] {
  const unique = new Set<string>();
  for (const value of values) unique.add(normalizeTag(value));
  if (unique.size > MAX_TAGS)
    throw new Error(`At most ${MAX_TAGS} tags are supported`);
  return [...unique].sort();
}

export function isValidNodeId(value: unknown): value is string {
  return (
    typeof value === "string" &&
    value.length > 0 &&
    value.length <= MAX_NODE_ID &&
    NODE_ID_PATTERN.test(value)
  );
}

export function assertNodeId(value: unknown): string {
  if (!isValidNodeId(value)) {
    throw new Error(`Invalid node id: ${String(value)}`);
  }
  return value;
}

export function normalizeWeight(value: number): number {
  if (!Number.isFinite(value)) throw new Error("Edge weight must be finite");
  if (value < 0) throw new Error("Edge weight must be non-negative");
  return value;
}

export function makeNode(
  partial: Partial<GraphNode> & { id: string },
): GraphNode {
  const id = assertNodeId(partial.id);
  const label = (partial.label ?? "").trim() || id;
  if (label.length > MAX_LABEL_LENGTH) {
    throw new Error(`Node label exceeds ${MAX_LABEL_LENGTH} characters`);
  }
  return {
    id,
    kind: parseNodeKind(partial.kind ?? NodeKind.OTHER),
    label,
    tags: normalizeTags(partial.tags ?? []),
  };
}

export function makeEdge(
  partial: Partial<GraphEdge> & { source: string; target: string },
): GraphEdge {
  return {
    source: assertNodeId(partial.source),
    target: assertNodeId(partial.target),
    relation: parseRelation(partial.relation ?? Relation.RELATES),
    weight: normalizeWeight(partial.weight ?? 1),
  };
}

export function edgeKey(edge: GraphEdge): string {
  return `${edge.source}\u0000${edge.target}\u0000${edge.relation}`;
}

export function isSelfLoop(edge: GraphEdge): boolean {
  return edge.source === edge.target;
}

export function nodeSortKey(node: GraphNode): [string, string, string, string] {
  return [node.id, node.kind, node.label, node.tags.join(",")];
}

export function edgeSortKey(edge: GraphEdge): [string, string, string, number] {
  return [edge.source, edge.target, edge.relation, edge.weight];
}

export function compareNodes(left: GraphNode, right: GraphNode): number {
  const a = nodeSortKey(left);
  const b = nodeSortKey(right);
  for (let index = 0; index < a.length; index += 1) {
    if (a[index] < b[index]) return -1;
    if (a[index] > b[index]) return 1;
  }
  return 0;
}

export function compareEdges(left: GraphEdge, right: GraphEdge): number {
  const a = edgeSortKey(left);
  const b = edgeSortKey(right);
  for (let index = 0; index < a.length; index += 1) {
    if (a[index] < b[index]) return -1;
    if (a[index] > b[index]) return 1;
  }
  return 0;
}

export type JsonValue =
  | null
  | boolean
  | number
  | string
  | JsonValue[]
  | { [key: string]: JsonValue };

export function jsonNormalize(value: unknown): JsonValue {
  if (
    value === null ||
    typeof value === "boolean" ||
    typeof value === "string"
  ) {
    return value;
  }
  if (typeof value === "number") {
    return Number.isFinite(value) ? value : null;
  }
  if (Array.isArray(value)) {
    return value.map((entry) => jsonNormalize(entry));
  }
  if (typeof value === "object") {
    const result: { [key: string]: JsonValue } = {};
    for (const key of Object.keys(value as Record<string, unknown>).sort()) {
      result[key] = jsonNormalize((value as Record<string, unknown>)[key]);
    }
    return result;
  }
  return null;
}

export function canonicalJson(value: unknown): string {
  return JSON.stringify(jsonNormalize(value));
}

export function stableChecksum(value: unknown): string {
  const text = canonicalJson(value);
  let hash = 2166136261;
  for (let index = 0; index < text.length; index += 1) {
    hash ^= text.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return (hash >>> 0).toString(16).padStart(8, "0");
}

export function nodeToWire(node: GraphNode): Record<string, unknown> {
  return {
    id: node.id,
    kind: node.kind,
    label: node.label,
    tags: [...node.tags],
  };
}

export function nodeFromWire(raw: unknown): GraphNode {
  if (typeof raw !== "object" || raw === null)
    throw new Error("Node payload must be an object");
  const record = raw as Record<string, unknown>;
  const known = ["id", "kind", "label", "tags"];
  for (const key of Object.keys(record).sort()) {
    if (!known.includes(key)) throw new Error(`Unknown node fields: ${key}`);
  }
  if (typeof record.id !== "string")
    throw new Error("Node payload requires an id");
  const tags = record.tags ?? [];
  if (!Array.isArray(tags)) throw new Error("Node tags must be an array");
  return makeNode({
    id: record.id,
    kind:
      record.kind === undefined ? NodeKind.OTHER : parseNodeKind(record.kind),
    label: typeof record.label === "string" ? record.label : "",
    tags: tags.map((tag) => String(tag)),
  });
}

export function edgeToWire(edge: GraphEdge): Record<string, unknown> {
  return {
    source: edge.source,
    target: edge.target,
    relation: edge.relation,
    weight: edge.weight,
  };
}

export function edgeFromWire(raw: unknown): GraphEdge {
  if (typeof raw !== "object" || raw === null)
    throw new Error("Edge payload must be an object");
  const record = raw as Record<string, unknown>;
  const known = ["source", "target", "relation", "weight"];
  for (const key of Object.keys(record).sort()) {
    if (!known.includes(key)) throw new Error(`Unknown edge fields: ${key}`);
  }
  if (typeof record.source !== "string" || typeof record.target !== "string") {
    throw new Error("Edge payload requires source and target");
  }
  const weight = record.weight ?? 1;
  if (typeof weight !== "number")
    throw new Error("Edge weight must be numeric");
  return makeEdge({
    source: record.source,
    target: record.target,
    relation:
      record.relation === undefined
        ? Relation.RELATES
        : parseRelation(record.relation),
    weight,
  });
}

export function documentToWire(
  document: GraphDocument,
): Record<string, unknown> {
  return {
    id: document.id,
    title: document.title,
    nodes: document.nodes.map(nodeToWire),
    edges: document.edges.map(edgeToWire),
    tags: [...document.tags],
    revision: document.revision,
  };
}

export function documentFromWire(raw: unknown): GraphDocument {
  if (typeof raw !== "object" || raw === null)
    throw new Error("Graph payload must be an object");
  const record = raw as Record<string, unknown>;
  const known = ["id", "title", "nodes", "edges", "tags", "revision"];
  for (const key of Object.keys(record).sort()) {
    if (!known.includes(key)) throw new Error(`Unknown graph fields: ${key}`);
  }
  if (typeof record.id !== "string")
    throw new Error("Graph payload requires an id");
  const nodes = record.nodes ?? [];
  const edges = record.edges ?? [];
  const tags = record.tags ?? [];
  if (!Array.isArray(nodes)) throw new Error("Graph nodes must be an array");
  if (!Array.isArray(edges)) throw new Error("Graph edges must be an array");
  if (!Array.isArray(tags)) throw new Error("Graph tags must be an array");
  const revision = record.revision ?? 1;
  if (
    typeof revision !== "number" ||
    !Number.isInteger(revision) ||
    revision < 1
  ) {
    throw new Error("Graph revision must be a positive integer");
  }
  return makeDocument({
    id: record.id,
    title: typeof record.title === "string" ? record.title : "",
    nodes: nodes.map(nodeFromWire),
    edges: edges.map(edgeFromWire),
    tags: tags.map((tag) => String(tag)),
    revision,
  });
}

export function makeDocument(
  partial: Partial<GraphDocument> & { id: string },
): GraphDocument {
  const id = assertNodeId(partial.id);
  const title = (partial.title ?? "").trim() || id;
  if (title.length > MAX_LABEL_LENGTH) {
    throw new Error(`Graph title exceeds ${MAX_LABEL_LENGTH} characters`);
  }
  const revision = partial.revision ?? 1;
  if (!Number.isInteger(revision) || revision < 1) {
    throw new Error("Graph revision must be a positive integer");
  }
  return {
    id,
    title,
    nodes: [...(partial.nodes ?? [])].sort(compareNodes),
    edges: [...(partial.edges ?? [])].sort(compareEdges),
    tags: normalizeTags(partial.tags ?? []),
    revision,
  };
}

export function emptyDocument(id = "graph"): GraphDocument {
  return makeDocument({ id, title: "Untitled graph" });
}

export function documentChecksum(document: GraphDocument): string {
  return stableChecksum(documentToWire(document));
}

export function documentNodeMap(
  document: GraphDocument,
): Map<string, GraphNode> {
  const map = new Map<string, GraphNode>();
  for (const node of document.nodes) {
    if (!map.has(node.id)) map.set(node.id, node);
  }
  return map;
}

export function duplicateNodeIds(document: GraphDocument): string[] {
  const counts = new Map<string, number>();
  for (const node of document.nodes)
    counts.set(node.id, (counts.get(node.id) ?? 0) + 1);
  return [...counts.entries()]
    .filter(([, count]) => count > 1)
    .map(([id]) => id)
    .sort();
}

export function duplicateEdges(document: GraphDocument): GraphEdge[] {
  const counts = new Map<string, number>();
  for (const edge of document.edges)
    counts.set(edgeKey(edge), (counts.get(edgeKey(edge)) ?? 0) + 1);
  return document.edges.filter((edge) => (counts.get(edgeKey(edge)) ?? 0) > 1);
}

export function emptyFilter(): GraphFilter {
  return { kinds: [], relations: [], minWeight: 0, tags: [], query: "" };
}

export function isFilterEmpty(filter: GraphFilter): boolean {
  return (
    filter.kinds.length === 0 &&
    filter.relations.length === 0 &&
    filter.minWeight === 0 &&
    filter.tags.length === 0 &&
    filter.query.trim() === ""
  );
}

export function toggleValue<T>(values: readonly T[], value: T): T[] {
  return values.includes(value)
    ? values.filter((entry) => entry !== value)
    : [...values, value];
}

export function nodeMatchesFilter(
  node: GraphNode,
  filter: GraphFilter,
): boolean {
  if (filter.kinds.length > 0 && !filter.kinds.includes(node.kind))
    return false;
  if (
    filter.tags.length > 0 &&
    !filter.tags.some((tag) => node.tags.includes(tag))
  ) {
    return false;
  }
  const needle = filter.query.trim().toLowerCase();
  if (!needle) return true;
  const haystack = [node.id, node.label, ...node.tags].map((entry) =>
    entry.toLowerCase(),
  );
  return haystack.some((entry) => entry.includes(needle));
}

export function edgeMatchesFilter(
  edge: GraphEdge,
  filter: GraphFilter,
): boolean {
  if (filter.relations.length > 0 && !filter.relations.includes(edge.relation))
    return false;
  return edge.weight >= filter.minWeight;
}

export function filterDescription(filter: GraphFilter): string {
  if (isFilterEmpty(filter)) return "All nodes and edges";
  const parts: string[] = [];
  if (filter.kinds.length) parts.push(`kinds: ${filter.kinds.join(", ")}`);
  if (filter.relations.length)
    parts.push(`relations: ${filter.relations.join(", ")}`);
  if (filter.tags.length) parts.push(`tags: ${filter.tags.join(", ")}`);
  if (filter.minWeight > 0) parts.push(`weight ≥ ${filter.minWeight}`);
  if (filter.query.trim()) parts.push(`query: ${filter.query.trim()}`);
  return parts.join("; ");
}

export function formatWeight(weight: number): string {
  return Number.isInteger(weight)
    ? weight.toFixed(0)
    : weight.toFixed(2).replace(/0+$/, "").replace(/\.$/, "");
}

export function truncate(text: string, limit = 32): string {
  if (limit < 1 || text.length <= limit) return text;
  return `${text.slice(0, Math.max(1, limit - 1))}…`;
}

export interface ApiMeta {
  readonly requestId: string;
  readonly page: number;
  readonly perPage: number;
  readonly total: number;
  readonly etag: string;
  readonly version: string;
}

export interface ApiEnvelope<T> {
  readonly data: T;
  readonly meta: ApiMeta;
}

export interface ApiFailureBody {
  readonly code: string;
  readonly message: string;
  readonly details: Record<string, unknown>;
}

export interface ApiFailure {
  readonly error: ApiFailureBody;
  readonly meta: ApiMeta;
}

export function makeApiMeta(overrides: Partial<ApiMeta> = {}): ApiMeta {
  const page = overrides.page ?? 1;
  const perPage = overrides.perPage ?? 50;
  const total = overrides.total ?? 0;
  if (page < 1 || perPage < 1 || total < 0)
    throw new Error("Invalid API metadata");
  return {
    requestId: overrides.requestId ?? "",
    page,
    perPage,
    total,
    etag: overrides.etag ?? "",
    version: overrides.version ?? "6.0",
  };
}

export function apiMetaFromWire(raw: unknown): ApiMeta {
  if (typeof raw !== "object" || raw === null) return makeApiMeta();
  const record = raw as Record<string, unknown>;
  const pick = (camel: string, snake: string): unknown =>
    record[camel] ?? record[snake];
  const page = Math.max(1, Math.trunc(Number(pick("page", "page") ?? 1)) || 1);
  const perPage = Math.max(
    1,
    Math.trunc(Number(pick("perPage", "per_page") ?? 50)) || 50,
  );
  const total = Math.max(
    0,
    Math.trunc(Number(pick("total", "total") ?? 0)) || 0,
  );
  return makeApiMeta({
    requestId: String(pick("requestId", "request_id") ?? ""),
    page,
    perPage,
    total,
    etag: String(pick("etag", "etag") ?? ""),
    version: String(pick("version", "version") ?? "6.0"),
  });
}

export function isApiMeta(value: unknown): value is ApiMeta {
  if (typeof value !== "object" || value === null) return false;
  const record = value as Record<string, unknown>;
  return (
    typeof record.requestId === "string" &&
    typeof record.page === "number" &&
    typeof record.perPage === "number" &&
    typeof record.total === "number" &&
    typeof record.etag === "string" &&
    typeof record.version === "string"
  );
}

export function isApiEnvelope(value: unknown): value is ApiEnvelope<unknown> {
  if (typeof value !== "object" || value === null) return false;
  const record = value as Record<string, unknown>;
  return "data" in record && isApiMeta(record.meta);
}

export function isApiFailure(value: unknown): value is ApiFailure {
  if (typeof value !== "object" || value === null) return false;
  const record = value as Record<string, unknown>;
  const error = record.error;
  if (typeof error !== "object" || error === null) return false;
  const body = error as Record<string, unknown>;
  return (
    typeof body.code === "string" &&
    typeof body.message === "string" &&
    isApiMeta(record.meta)
  );
}

export function issue(
  code: string,
  message: string,
  path = "",
): ValidationIssue {
  if (!code || !message)
    throw new Error("Validation issue code and message cannot be blank");
  return { code, message, path };
}

export function summarizeIssues(issues: readonly ValidationIssue[]): string {
  if (issues.length === 0) return "No issues";
  if (issues.length === 1) return issues[0].message;
  return `${issues[0].message} (+${issues.length - 1} more)`;
}
