/**
 * Shared vocabulary for the v6 block editor frontend.
 *
 * Every value object mirrors the Python engine in
 * `src/redscribe/v6/editor/types.py`: the same enum wire values, the same
 * attribute keys and the same canonical-JSON rules. The frontend stays
 * standalone (it talks to the backend through `api.ts`) but documents are
 * byte-compatible because both sides serialize through canonical JSON.
 */

export const API_VERSION = "6.0";
export const EDITOR_SCHEMA = "editor.v1";

export const MAX_BLOCKS = 2000;
export const MAX_BLOCK_ID = 64;
export const MAX_INLINE_DEPTH = 8;
export const MAX_INDENT = 8;
export const MAX_TABLE_COLUMNS = 12;
export const MAX_TABLE_ROWS = 200;
export const MAX_HISTORY = 100;
export const MAX_SNAPSHOTS = 200;
export const MAX_SLASH_RESULTS = 12;

export const BlockKind = {
  PARAGRAPH: "paragraph",
  HEADING: "heading",
  LIST_ITEM: "list_item",
  CODE: "code",
  QUOTE: "quote",
  TABLE: "table",
  DIVIDER: "divider",
  CALLOUT: "callout",
} as const;
export type BlockKind = (typeof BlockKind)[keyof typeof BlockKind];

export const InlineKind = {
  TEXT: "text",
  BOLD: "bold",
  ITALIC: "italic",
  CODE: "code",
  LINK: "link",
  STRIKETHROUGH: "strikethrough",
} as const;
export type InlineKind = (typeof InlineKind)[keyof typeof InlineKind];

export const CalloutTone = {
  NOTE: "note",
  TIP: "tip",
  IMPORTANT: "important",
  WARNING: "warning",
  CAUTION: "caution",
} as const;
export type CalloutTone = (typeof CalloutTone)[keyof typeof CalloutTone];

export const OperationKind = {
  INSERT: "insert",
  SPLIT: "split",
  MERGE: "merge",
  MOVE: "move",
  INDENT: "indent",
  OUTDENT: "outdent",
  TRANSFORM: "transform",
  DELETE: "delete",
  SET_TEXT: "set_text",
} as const;
export type OperationKind = (typeof OperationKind)[keyof typeof OperationKind];

export const ChangeKind = {
  ADDED: "added",
  REMOVED: "removed",
  CHANGED: "changed",
  MOVED: "moved",
} as const;
export type ChangeKind = (typeof ChangeKind)[keyof typeof ChangeKind];

export const BLOCK_KINDS: readonly BlockKind[] = Object.values(BlockKind);
export const INLINE_KINDS: readonly InlineKind[] = Object.values(InlineKind);
export const CALLOUT_TONES: readonly CalloutTone[] = Object.values(CalloutTone);
export const OPERATION_KINDS: readonly OperationKind[] =
  Object.values(OperationKind);
export const CHANGE_KINDS: readonly ChangeKind[] = Object.values(ChangeKind);

export const RICH_KINDS: readonly BlockKind[] = [
  BlockKind.PARAGRAPH,
  BlockKind.HEADING,
  BlockKind.LIST_ITEM,
  BlockKind.QUOTE,
  BlockKind.CALLOUT,
];

export const BLOCK_LABELS: Record<BlockKind, string> = {
  [BlockKind.PARAGRAPH]: "Text",
  [BlockKind.HEADING]: "Heading",
  [BlockKind.LIST_ITEM]: "List item",
  [BlockKind.CODE]: "Code",
  [BlockKind.QUOTE]: "Quote",
  [BlockKind.TABLE]: "Table",
  [BlockKind.DIVIDER]: "Divider",
  [BlockKind.CALLOUT]: "Callout",
};

export const DEFAULT_ATTRIBUTES: Record<BlockKind, Record<string, unknown>> = {
  [BlockKind.PARAGRAPH]: {},
  [BlockKind.HEADING]: { level: 1 },
  [BlockKind.LIST_ITEM]: { ordered: false, checked: null, indent: 0 },
  [BlockKind.CODE]: { language: "" },
  [BlockKind.QUOTE]: {},
  [BlockKind.TABLE]: { columns: [], rows: [] },
  [BlockKind.DIVIDER]: {},
  [BlockKind.CALLOUT]: { tone: CalloutTone.NOTE },
};

export const ALLOWED_ATTRIBUTES: Record<BlockKind, readonly string[]> = {
  [BlockKind.PARAGRAPH]: [],
  [BlockKind.HEADING]: ["level"],
  [BlockKind.LIST_ITEM]: ["ordered", "checked", "indent"],
  [BlockKind.CODE]: ["language"],
  [BlockKind.QUOTE]: [],
  [BlockKind.TABLE]: ["columns", "rows"],
  [BlockKind.DIVIDER]: [],
  [BlockKind.CALLOUT]: ["tone"],
};

const BLOCK_ID_PATTERN = /^[A-Za-z][A-Za-z0-9_-]{0,63}$/;

export function isBlockKind(value: unknown): value is BlockKind {
  return typeof value === "string" && BLOCK_KINDS.includes(value as BlockKind);
}

export function isInlineKind(value: unknown): value is InlineKind {
  return (
    typeof value === "string" && INLINE_KINDS.includes(value as InlineKind)
  );
}

export function isCalloutTone(value: unknown): value is CalloutTone {
  return (
    typeof value === "string" && CALLOUT_TONES.includes(value as CalloutTone)
  );
}

export function isOperationKind(value: unknown): value is OperationKind {
  return (
    typeof value === "string" &&
    OPERATION_KINDS.includes(value as OperationKind)
  );
}

export function isRichKind(kind: BlockKind): boolean {
  return RICH_KINDS.includes(kind);
}

export function clamp(value: number, low: number, high: number): number {
  return Math.max(low, Math.min(high, value));
}

export function isValidBlockId(value: string): boolean {
  return BLOCK_ID_PATTERN.test(value);
}

export function assertBlockId(value: string): string {
  if (!isValidBlockId(value)) {
    throw new Error(`Invalid block id: ${JSON.stringify(value)}`);
  }
  return value;
}

/** Deterministic JSON with sorted object keys and no extra whitespace. */
export function canonicalJson(value: unknown): string {
  return JSON.stringify(renderValue(value));
}

export function renderValue(value: unknown): unknown {
  if (Array.isArray(value)) {
    return value.map(renderValue);
  }
  if (value !== null && typeof value === "object") {
    const record = value as Record<string, unknown>;
    const sorted: Record<string, unknown> = {};
    for (const key of Object.keys(record).sort()) {
      sorted[key] = renderValue(record[key]);
    }
    return sorted;
  }
  return value;
}

/** FNV-1a 32-bit checksum rendered as eight lowercase hex characters. */
export function stableChecksum(value: unknown): string {
  const text = canonicalJson(value);
  let hash = 0x811c9dc5;
  for (let index = 0; index < text.length; index += 1) {
    hash ^= text.charCodeAt(index);
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash.toString(16).padStart(8, "0");
}

export interface InlineToken {
  kind: InlineKind;
  text?: string;
  href?: string;
  children?: InlineToken[];
}

export function textToken(text: string): InlineToken {
  return { kind: InlineKind.TEXT, text };
}

export function codeToken(text: string): InlineToken {
  return { kind: InlineKind.CODE, text };
}

export function markToken(
  kind: InlineKind,
  children: readonly InlineToken[],
): InlineToken {
  return { kind, children: [...children] };
}

export function linkToken(
  href: string,
  children: readonly InlineToken[],
): InlineToken {
  return { kind: InlineKind.LINK, href, children: [...children] };
}

export function tokenChildren(token: InlineToken): readonly InlineToken[] {
  return token.children ?? [];
}

export function tokenText(token: InlineToken): string {
  return token.text ?? "";
}

export function plainTokenText(token: InlineToken): string {
  const children = tokenChildren(token);
  if (children.length > 0) {
    return children.map(plainTokenText).join("");
  }
  return tokenText(token);
}

export function plainText(tokens: readonly InlineToken[]): string {
  return tokens.map(plainTokenText).join("");
}

export function tokenDepth(token: InlineToken): number {
  const children = tokenChildren(token);
  if (children.length === 0) return 1;
  return 1 + Math.max(...children.map(tokenDepth));
}

export function inlineTokensEqual(
  left: readonly InlineToken[],
  right: readonly InlineToken[],
): boolean {
  return canonicalJson(left) === canonicalJson(right);
}

export interface EditorBlock {
  id: string;
  kind: BlockKind;
  inlines: InlineToken[];
  literal: string;
  attributes: Record<string, unknown>;
}

export interface BlockDocument {
  blocks: EditorBlock[];
  title: string;
  revision: number;
}

export function emptyDocument(title = ""): BlockDocument {
  return { blocks: [], title, revision: 0 };
}

export function defaultDocument(title = ""): BlockDocument {
  return {
    blocks: [createBlock("b1", BlockKind.PARAGRAPH)],
    title,
    revision: 0,
  };
}

export function documentOf(
  blocks: readonly EditorBlock[],
  title = "",
): BlockDocument {
  return { blocks: [...blocks], title, revision: 0 };
}

export function createBlock(
  id: string,
  kind: BlockKind,
  options: Partial<Omit<EditorBlock, "id" | "kind">> = {},
): EditorBlock {
  return {
    id: assertBlockId(id),
    kind,
    inlines: options.inlines ? [...options.inlines] : [],
    literal: options.literal ?? "",
    attributes: { ...defaultAttributes(kind), ...(options.attributes ?? {}) },
  };
}

export function defaultAttributes(kind: BlockKind): Record<string, unknown> {
  return structuredCloneish(DEFAULT_ATTRIBUTES[kind]) as Record<
    string,
    unknown
  >;
}

function structuredCloneish(value: unknown): unknown {
  if (Array.isArray(value)) {
    return value.map(structuredCloneish);
  }
  if (value !== null && typeof value === "object") {
    const copy: Record<string, unknown> = {};
    for (const [key, entry] of Object.entries(value)) {
      copy[key] = structuredCloneish(entry);
    }
    return copy;
  }
  return value;
}

export function attribute<T>(block: EditorBlock, name: string, fallback: T): T {
  const value = block.attributes[name];
  return (value === undefined ? fallback : value) as T;
}

export function numberAttribute(
  block: EditorBlock,
  name: string,
  fallback: number,
): number {
  const value = block.attributes[name];
  return typeof value === "number" ? value : fallback;
}

export function stringAttribute(
  block: EditorBlock,
  name: string,
  fallback = "",
): string {
  const value = block.attributes[name];
  return typeof value === "string" ? value : fallback;
}

export function booleanAttribute(
  block: EditorBlock,
  name: string,
  fallback = false,
): boolean {
  const value = block.attributes[name];
  return typeof value === "boolean" ? value : fallback;
}

export function blockText(block: EditorBlock): string {
  if (block.kind === BlockKind.CODE) {
    return block.literal;
  }
  if (block.kind === BlockKind.TABLE) {
    const columns = attribute<unknown[]>(block, "columns", []);
    const rows = attribute<unknown[][]>(block, "rows", []);
    const cells = columns.map((cell) => String(cell));
    for (const row of rows) {
      for (const cell of row) cells.push(String(cell));
    }
    return cells.join(" ");
  }
  return plainText(block.inlines);
}

export function blockIsEmpty(block: EditorBlock): boolean {
  if (block.kind === BlockKind.DIVIDER || block.kind === BlockKind.CALLOUT) {
    return false;
  }
  if (block.kind === BlockKind.TABLE) {
    return attribute<unknown[]>(block, "columns", []).length === 0;
  }
  return block.inlines.length === 0 && block.literal.length === 0;
}

export function withInlines(
  block: EditorBlock,
  inlines: readonly InlineToken[],
): EditorBlock {
  return { ...block, inlines: [...inlines] };
}

export function withLiteral(block: EditorBlock, literal: string): EditorBlock {
  return { ...block, literal };
}

export function withAttributes(
  block: EditorBlock,
  updates: Record<string, unknown>,
): EditorBlock {
  return { ...block, attributes: { ...block.attributes, ...updates } };
}

export function withKind(block: EditorBlock, kind: BlockKind): EditorBlock {
  return { ...block, kind, attributes: defaultAttributes(kind) };
}

export function nextBlockId(document: BlockDocument, prefix = "b"): string {
  const pattern = new RegExp(`^${prefix}(\\d+)$`);
  let highest = 0;
  for (const block of document.blocks) {
    const match = pattern.exec(block.id);
    if (match) highest = Math.max(highest, Number.parseInt(match[1], 10));
  }
  return `${prefix}${highest + 1}`;
}

export function findBlock(
  document: BlockDocument,
  blockId: string,
): EditorBlock | undefined {
  return document.blocks.find((block) => block.id === blockId);
}

export function blockIndex(document: BlockDocument, blockId: string): number {
  return document.blocks.findIndex((block) => block.id === blockId);
}

export function documentChecksum(document: BlockDocument): string {
  return stableChecksum({
    schema: EDITOR_SCHEMA,
    title: document.title,
    blocks: document.blocks,
  });
}

export function replaceBlock(
  blocks: readonly EditorBlock[],
  index: number,
  block: EditorBlock,
): EditorBlock[] {
  const copy = [...blocks];
  copy[index] = block;
  return copy;
}

export interface ValidationIssue {
  code: string;
  message: string;
  path: string;
}

export function validationIssue(
  code: string,
  message: string,
  path = "",
): ValidationIssue {
  return { code, message, path };
}

export interface ValidationReport {
  ok: boolean;
  issues: ValidationIssue[];
}

export function reportOf(issues: readonly ValidationIssue[]): ValidationReport {
  return { ok: issues.length === 0, issues: [...issues] };
}

export function validateDocument(document: BlockDocument): ValidationReport {
  const issues: ValidationIssue[] = [];
  if (document.blocks.length > MAX_BLOCKS) {
    issues.push(
      validationIssue(
        "too_many",
        `Document exceeds ${MAX_BLOCKS} blocks`,
        "blocks",
      ),
    );
  }
  const seen = new Set<string>();
  document.blocks.forEach((block, index) => {
    const path = `blocks[${index}]`;
    if (!isValidBlockId(block.id)) {
      issues.push(
        validationIssue("invalid_id", "Invalid block id", `${path}.id`),
      );
    }
    if (seen.has(block.id)) {
      issues.push(
        validationIssue(
          "duplicate_id",
          `Duplicate block id: ${block.id}`,
          `${path}.id`,
        ),
      );
    }
    seen.add(block.id);
    if (!isBlockKind(block.kind)) {
      issues.push(
        validationIssue("invalid_kind", "Unknown block kind", `${path}.kind`),
      );
      return;
    }
    const allowed = ALLOWED_ATTRIBUTES[block.kind];
    for (const key of Object.keys(block.attributes)) {
      if (!allowed.includes(key)) {
        issues.push(
          validationIssue(
            "unknown_attribute",
            `Attribute ${key} is not allowed on ${block.kind}`,
            `${path}.attributes.${key}`,
          ),
        );
      }
    }
    for (const key of allowed) {
      if (!(key in block.attributes)) {
        issues.push(
          validationIssue(
            "missing_attribute",
            `Missing attribute: ${key}`,
            `${path}.attributes.${key}`,
          ),
        );
      }
    }
    if (block.kind === BlockKind.HEADING) {
      const level = block.attributes.level;
      if (typeof level !== "number" || level < 1 || level > 6) {
        issues.push(
          validationIssue(
            "invalid_value",
            "Heading level must be between 1 and 6",
            `${path}.attributes.level`,
          ),
        );
      }
    }
    if (
      block.kind === BlockKind.CALLOUT &&
      !isCalloutTone(block.attributes.tone)
    ) {
      issues.push(
        validationIssue(
          "invalid_value",
          "Unknown callout tone",
          `${path}.attributes.tone`,
        ),
      );
    }
    if (block.kind === BlockKind.LIST_ITEM) {
      const indent = block.attributes.indent;
      if (typeof indent !== "number" || indent < 0 || indent > MAX_INDENT) {
        issues.push(
          validationIssue(
            "invalid_value",
            "Indent must be between 0 and 8",
            `${path}.attributes.indent`,
          ),
        );
      }
    }
  });
  return reportOf(issues);
}

export interface ApiMeta {
  requestId: string;
  revision: number;
  etag: string;
  version: string;
}

export interface ApiEnvelope<T> {
  data: T;
  meta: ApiMeta;
}

export interface ApiFailure {
  code: string;
  message: string;
  details: Record<string, unknown>;
}

export interface ApiReply {
  status: number;
  body: Record<string, unknown>;
}

export const STATUS_OK = 200;
export const STATUS_CREATED = 201;
export const STATUS_BAD_REQUEST = 400;
export const STATUS_NOT_FOUND = 404;
export const STATUS_CONFLICT = 409;
export const STATUS_UNPROCESSABLE = 422;

export function makeMeta(
  requestId: string,
  revision: number,
  etag: string,
  version = API_VERSION,
): ApiMeta {
  return { requestId, revision, etag, version };
}

export function isApiFailure(value: unknown): value is { error: ApiFailure } {
  if (value === null || typeof value !== "object") return false;
  const error = (value as Record<string, unknown>).error;
  return error !== null && typeof error === "object" && "code" in error;
}

export function isApiEnvelope(value: unknown): value is ApiEnvelope<unknown> {
  if (value === null || typeof value !== "object") return false;
  const record = value as Record<string, unknown>;
  return (
    "data" in record && record.meta !== null && typeof record.meta === "object"
  );
}

export function failureReply(
  status: number,
  code: string,
  message: string,
  details: Record<string, unknown> = {},
  meta: ApiMeta = makeMeta("", 0, ""),
): ApiReply {
  return {
    status,
    body: { error: { code, message, details }, meta: metaToWire(meta) },
  };
}

export function successReply<T>(
  status: number,
  data: T,
  meta: ApiMeta,
): ApiReply {
  return { status, body: { data, meta: metaToWire(meta) } };
}

export function metaToWire(meta: ApiMeta): Record<string, unknown> {
  return {
    request_id: meta.requestId,
    revision: meta.revision,
    etag: meta.etag,
    version: meta.version,
  };
}

export function metaFromWire(raw: Record<string, unknown>): ApiMeta {
  return makeMeta(
    String(raw.request_id ?? ""),
    Number(raw.revision ?? 0),
    String(raw.etag ?? ""),
    String(raw.version ?? API_VERSION),
  );
}
