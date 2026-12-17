/**
 * Transport layer for the editor: a typed client plus an in-memory service.
 *
 * `EditorClient` speaks the same route names and envelopes as the Python
 * `EditorApi`. `LocalEditorService` implements those routes over the pure
 * frontend modules so the UI, tests and Storybook-style fixtures work without a
 * backend; in production the same client is constructed with a `Transport`
 * that forwards requests to the loopback JSON API.
 */

import { diffDocuments, type DocumentDiff } from "./diff";
import { parseMarkdown, renderMarkdown } from "./markdown";
import { applyOperation, type BlockOperation } from "./operations";
import { SlashRegistry } from "./slash";
import { SnapshotStore } from "./snapshots";
import {
  API_VERSION,
  BlockDocument,
  MAX_HISTORY,
  STATUS_BAD_REQUEST,
  STATUS_CONFLICT,
  STATUS_CREATED,
  STATUS_NOT_FOUND,
  STATUS_OK,
  STATUS_UNPROCESSABLE,
  documentChecksum,
  emptyDocument,
  findBlock,
  isApiFailure,
  makeMeta,
  metaFromWire,
  metaToWire,
  stableChecksum,
  validateDocument,
  type ApiMeta,
} from "./types";

export const ROUTE = {
  STATE: "editor.state",
  APPLY: "editor.apply",
  UNDO: "editor.undo",
  REDO: "editor.redo",
  HISTORY: "editor.history",
  PARSE: "editor.parse",
  RENDER: "editor.render",
  AUTOSAVE: "editor.autosave",
  SNAPSHOTS: "editor.snapshots",
  RESTORE: "editor.restore",
  DIFF: "editor.diff",
  SLASH: "editor.slash",
  VALIDATE: "editor.validate",
  HEALTH: "editor.health",
} as const;
export type Route = (typeof ROUTE)[keyof typeof ROUTE];

export const ROUTE_SUMMARIES: Record<Route, string> = {
  [ROUTE.STATE]: "Read the working document and history flags",
  [ROUTE.APPLY]: "Apply one block operation",
  [ROUTE.UNDO]: "Undo one history step",
  [ROUTE.REDO]: "Redo one history step",
  [ROUTE.HISTORY]: "List undo and redo labels",
  [ROUTE.PARSE]: "Parse Markdown into a document",
  [ROUTE.RENDER]: "Render a document as Markdown",
  [ROUTE.AUTOSAVE]: "Record an autosave snapshot",
  [ROUTE.SNAPSHOTS]: "List stored snapshot revisions",
  [ROUTE.RESTORE]: "Restore a stored revision",
  [ROUTE.DIFF]: "Diff revisions or the working document",
  [ROUTE.SLASH]: "Search the slash-command registry",
  [ROUTE.VALIDATE]: "Validate the editor state",
  [ROUTE.HEALTH]: "Report editor health",
};

export interface EditorRequest {
  route: string;
  requestId: string;
  payload: Record<string, unknown>;
}

export interface EditorResponse {
  status: number;
  body: Record<string, unknown>;
}

export type Transport = (request: EditorRequest) => Promise<EditorResponse>;

export interface EditorEnvelope<T> {
  data: T;
  meta: ApiMeta;
}

export class EditorClientError extends Error {
  readonly code: string;
  readonly status: number;
  readonly details: Record<string, unknown>;

  constructor(
    code: string,
    message: string,
    status = 0,
    details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "EditorClientError";
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

export class PayloadError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "PayloadError";
  }
}

interface HistoryEntry {
  label: string;
  document: BlockDocument;
}

function requireText(
  payload: Record<string, unknown>,
  key: string,
  allowEmpty = false,
): string {
  const value = payload[key];
  if (typeof value !== "string") {
    throw new PayloadError(`Field ${key} must be a string`);
  }
  if (!allowEmpty && !value.trim()) {
    throw new PayloadError(`Field ${key} cannot be blank`);
  }
  return value;
}

function requireInt(payload: Record<string, unknown>, key: string): number {
  const value = payload[key];
  if (!Number.isInteger(value)) {
    throw new PayloadError(`Field ${key} must be an integer`);
  }
  return value as number;
}

function optionalInt(
  payload: Record<string, unknown>,
  key: string,
  fallback: number,
): number {
  if (payload[key] === undefined) return fallback;
  return requireInt(payload, key);
}

function optionalText(
  payload: Record<string, unknown>,
  key: string,
  fallback = "",
): string {
  const value = payload[key];
  if (value === undefined) return fallback;
  if (typeof value !== "string") {
    throw new PayloadError(`Field ${key} must be a string`);
  }
  return value;
}

function documentPayload(document: BlockDocument): Record<string, unknown> {
  return {
    document,
    revision: document.revision,
    checksum: documentChecksum(document),
  };
}

/** In-memory editor backend that mirrors the Python route surface. */
export class LocalEditorService {
  private document: BlockDocument;
  private readonly undoStack: HistoryEntry[] = [];
  private readonly redoStack: HistoryEntry[] = [];
  private readonly snapshots = new SnapshotStore();
  private readonly slash = new SlashRegistry();
  private readonly historyLimit: number;

  constructor(
    document: BlockDocument = emptyDocument(),
    historyLimit = MAX_HISTORY,
  ) {
    this.document = document;
    this.historyLimit = historyLimit;
  }

  documentState(): BlockDocument {
    return this.document;
  }

  private pushUndo(label: string): void {
    this.undoStack.push({ label, document: this.document });
    if (this.undoStack.length > this.historyLimit) this.undoStack.shift();
    this.redoStack.length = 0;
  }

  private meta(requestId: string, data: unknown): ApiMeta {
    return makeMeta(requestId, this.document.revision, stableChecksum(data));
  }

  private success(
    request: EditorRequest,
    data: unknown,
    status = STATUS_OK,
  ): EditorResponse {
    return {
      status,
      body: { data, meta: metaToWire(this.meta(request.requestId, data)) },
    };
  }

  private failure(
    request: EditorRequest,
    status: number,
    code: string,
    message: string,
    details: Record<string, unknown> = {},
  ): EditorResponse {
    const meta = this.meta(request.requestId, { code, message });
    return {
      status,
      body: {
        error: { code, message, details },
        meta: metaToWire(meta),
      },
    };
  }

  handle(request: EditorRequest): EditorResponse {
    const payload = request.payload;
    try {
      switch (request.route) {
        case ROUTE.STATE:
          return this.success(request, {
            document: this.document,
            revision: this.document.revision,
            canUndo: this.undoStack.length > 0,
            canRedo: this.redoStack.length > 0,
            undoLabels: this.undoStack.map((entry) => entry.label).reverse(),
            redoLabels: this.redoStack.map((entry) => entry.label).reverse(),
            snapshots: this.snapshots.revisions(),
          });
        case ROUTE.APPLY:
          return this.applyRoute(request);
        case ROUTE.UNDO:
          return this.undoRoute(request);
        case ROUTE.REDO:
          return this.redoRoute(request);
        case ROUTE.HISTORY:
          return this.success(request, {
            undo: this.undoStack.map((entry) => entry.label).reverse(),
            redo: this.redoStack.map((entry) => entry.label).reverse(),
            canUndo: this.undoStack.length > 0,
            canRedo: this.redoStack.length > 0,
          });
        case ROUTE.PARSE: {
          const markdown = requireText(payload, "markdown", true);
          const title = optionalText(payload, "title");
          return this.success(request, parseMarkdown(markdown, { title }));
        }
        case ROUTE.RENDER: {
          const raw = payload.document;
          const document =
            raw === undefined ? this.document : (raw as BlockDocument);
          return this.success(request, {
            markdown: renderMarkdown(document),
            checksum: documentChecksum(document),
          });
        }
        case ROUTE.AUTOSAVE:
          return this.autosaveRoute(request);
        case ROUTE.SNAPSHOTS:
          return this.success(
            request,
            this.snapshots.snapshots().map((snapshot) => ({
              revision: snapshot.revision,
              label: snapshot.label,
              checksum: snapshot.checksum,
              blocks: snapshot.document.blocks.length,
            })),
          );
        case ROUTE.RESTORE: {
          const revision = requireInt(payload, "revision");
          const restored = this.snapshots.restore(revision);
          this.pushUndo(`restore:${revision}`);
          this.document = restored;
          return this.success(request, documentPayload(restored));
        }
        case ROUTE.DIFF:
          return this.diffRoute(request);
        case ROUTE.SLASH: {
          const prefix = optionalText(payload, "prefix");
          const category =
            payload.category === undefined
              ? undefined
              : String(payload.category);
          const limit = optionalInt(payload, "limit", 12);
          const matches = this.slash.search(prefix, { category, limit });
          return this.success(request, {
            prefix,
            matches,
            categories: this.slash.categories(),
          });
        }
        case ROUTE.VALIDATE: {
          const report = validateDocument(this.document);
          return this.success(request, {
            ok: report.ok,
            count: report.issues.length,
            codes: report.issues.map((issue) => issue.code),
            issues: report.issues,
          });
        }
        case ROUTE.HEALTH:
          return this.success(request, {
            blocks: this.document.blocks.length,
            revision: this.document.revision,
            snapshots: this.snapshots.size,
            slashCommands: this.slash.size,
            undoDepth: this.undoStack.length,
            redoDepth: this.redoStack.length,
            checksum: documentChecksum(this.document),
            valid: validateDocument(this.document).ok,
          });
        default:
          return this.failure(
            request,
            STATUS_NOT_FOUND,
            "unknown_route",
            `Unknown route: ${request.route}`,
          );
      }
    } catch (error) {
      if (error instanceof PayloadError) {
        return this.failure(
          request,
          STATUS_BAD_REQUEST,
          "invalid_request",
          error.message,
        );
      }
      const message = error instanceof Error ? error.message : "Editor failure";
      return this.failure(request, STATUS_BAD_REQUEST, "editor_error", message);
    }
  }

  private applyRoute(request: EditorRequest): EditorResponse {
    const raw = request.payload.operation;
    if (raw === null || typeof raw !== "object") {
      throw new PayloadError("Field operation must be a mapping");
    }
    const operation = raw as BlockOperation;
    const label = optionalText(request.payload, "label", operation.kind);
    const result = applyOperation(this.document, operation);
    if (result.issues.length > 0) {
      return this.failure(
        request,
        STATUS_UNPROCESSABLE,
        "invalid_operation",
        result.issues[0].message,
        { issues: result.issues },
      );
    }
    if (result.changed) {
      this.pushUndo(label);
      this.document = result.document;
    }
    return this.success(request, {
      changed: result.changed,
      label: result.changed ? label : "",
      document: this.document,
      issues: [],
    });
  }

  private undoRoute(request: EditorRequest): EditorResponse {
    const entry = this.undoStack.pop();
    if (!entry) {
      return this.failure(
        request,
        STATUS_CONFLICT,
        "empty_history",
        "Nothing to undo",
      );
    }
    this.redoStack.push({ label: entry.label, document: this.document });
    this.document = entry.document;
    return this.success(request, documentPayload(this.document));
  }

  private redoRoute(request: EditorRequest): EditorResponse {
    const entry = this.redoStack.pop();
    if (!entry) {
      return this.failure(
        request,
        STATUS_CONFLICT,
        "empty_history",
        "Nothing to redo",
      );
    }
    this.undoStack.push({ label: entry.label, document: this.document });
    this.document = entry.document;
    return this.success(request, documentPayload(this.document));
  }

  private autosaveRoute(request: EditorRequest): EditorResponse {
    const label = optionalText(request.payload, "label");
    const latest = this.snapshots.latest();
    if (
      latest &&
      documentChecksum(latest.document) === documentChecksum(this.document)
    ) {
      return this.success(request, {
        revision: latest.revision,
        changed: false,
        label: latest.label,
        checksum: latest.checksum,
      });
    }
    const snapshot = this.snapshots.record(this.document, label);
    this.document = snapshot.document;
    return this.success(
      request,
      {
        revision: snapshot.revision,
        changed: true,
        label: snapshot.label,
        checksum: snapshot.checksum,
      },
      STATUS_CREATED,
    );
  }

  private diffRoute(request: EditorRequest): EditorResponse {
    const payload = request.payload;
    let diff: DocumentDiff;
    if (payload.since !== undefined) {
      const since = requireInt(payload, "since");
      diff = diffDocuments(
        this.snapshots.require(since).document,
        this.document,
      );
    } else if (payload.before !== undefined || payload.after !== undefined) {
      diff = this.snapshots.diff(
        requireInt(payload, "before"),
        requireInt(payload, "after"),
      );
    } else {
      const latest = this.snapshots.latest();
      diff = latest
        ? diffDocuments(latest.document, this.document)
        : { changes: [] };
    }
    return this.success(request, {
      changes: diff.changes,
      counts: {
        added: diff.changes.filter((change) => change.kind === "added").length,
        removed: diff.changes.filter((change) => change.kind === "removed")
          .length,
        changed: diff.changes.filter((change) => change.kind === "changed")
          .length,
        moved: diff.changes.filter((change) => change.kind === "moved").length,
      },
    });
  }

  block(blockId: string) {
    return findBlock(this.document, blockId);
  }
}

export interface EditorClientOptions {
  transport?: Transport;
  service?: LocalEditorService;
  version?: string;
}

export class EditorClient {
  private readonly transport: Transport;
  private readonly version: string;
  private counter = 0;
  private readonly requests: EditorRequest[] = [];

  constructor(options: EditorClientOptions = {}) {
    const service = options.service ?? new LocalEditorService();
    this.transport =
      options.transport ?? (async (request) => service.handle(request));
    this.version = options.version ?? API_VERSION;
  }

  nextRequestId(): string {
    this.counter += 1;
    return `req-${String(this.counter).padStart(6, "0")}`;
  }

  async call<T>(
    route: string,
    payload: Record<string, unknown> = {},
  ): Promise<EditorEnvelope<T>> {
    const request: EditorRequest = {
      route,
      requestId: this.nextRequestId(),
      payload,
    };
    this.requests.push(request);
    const response = await this.transport(request);
    const body = response.body;
    if (response.status >= 400 || isApiFailure(body)) {
      if (isApiFailure(body)) {
        throw new EditorClientError(
          body.error.code,
          body.error.message,
          response.status,
          body.error.details,
        );
      }
      throw new EditorClientError(
        "http_error",
        `Request failed with status ${response.status}`,
        response.status,
      );
    }
    const meta = response.body.meta;
    return {
      data: response.body.data as T,
      meta: metaFromWire(
        meta !== null && typeof meta === "object"
          ? (meta as Record<string, unknown>)
          : {},
      ),
    };
  }

  requestCount(): number {
    return this.requests.length;
  }

  lastRequest(): EditorRequest | undefined {
    return this.requests[this.requests.length - 1];
  }

  versionTag(): string {
    return this.version;
  }

  async state(): Promise<EditorEnvelope<Record<string, unknown>>> {
    return this.call(ROUTE.STATE);
  }

  async apply(
    operation: BlockOperation,
    label?: string,
  ): Promise<EditorEnvelope<Record<string, unknown>>> {
    return this.call(ROUTE.APPLY, {
      operation,
      ...(label === undefined ? {} : { label }),
    });
  }

  async undo(): Promise<EditorEnvelope<Record<string, unknown>>> {
    return this.call(ROUTE.UNDO);
  }

  async redo(): Promise<EditorEnvelope<Record<string, unknown>>> {
    return this.call(ROUTE.REDO);
  }

  async history(): Promise<EditorEnvelope<Record<string, unknown>>> {
    return this.call(ROUTE.HISTORY);
  }

  async parse(
    markdown: string,
    title = "",
  ): Promise<EditorEnvelope<BlockDocument>> {
    return this.call(ROUTE.PARSE, { markdown, title });
  }

  async render(
    document?: BlockDocument,
  ): Promise<EditorEnvelope<Record<string, unknown>>> {
    return this.call(ROUTE.RENDER, document === undefined ? {} : { document });
  }

  async autosave(label = ""): Promise<EditorEnvelope<Record<string, unknown>>> {
    return this.call(ROUTE.AUTOSAVE, { label });
  }

  async snapshots(): Promise<EditorEnvelope<Record<string, unknown>[]>> {
    return this.call(ROUTE.SNAPSHOTS);
  }

  async restore(
    revision: number,
  ): Promise<EditorEnvelope<Record<string, unknown>>> {
    return this.call(ROUTE.RESTORE, { revision });
  }

  async diff(
    options: { since?: number; before?: number; after?: number } = {},
  ): Promise<EditorEnvelope<Record<string, unknown>>> {
    return this.call(ROUTE.DIFF, { ...options });
  }

  async slash(
    prefix: string,
    options: { category?: string; limit?: number } = {},
  ): Promise<EditorEnvelope<Record<string, unknown>>> {
    return this.call(ROUTE.SLASH, { prefix, ...options });
  }

  async validate(): Promise<EditorEnvelope<Record<string, unknown>>> {
    return this.call(ROUTE.VALIDATE);
  }

  async health(): Promise<EditorEnvelope<Record<string, unknown>>> {
    return this.call(ROUTE.HEALTH);
  }
}

export function envelopeMeta(meta: ApiMeta): Record<string, unknown> {
  return metaToWire(meta);
}
