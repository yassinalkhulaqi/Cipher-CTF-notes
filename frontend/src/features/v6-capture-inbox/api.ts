/**
 * Typed client for the capture inbox JSON API.
 *
 * The client speaks the loopback route vocabulary (`capture`, `items.list`,
 * ...), validates the v6 envelope, normalizes error bodies into a typed
 * exception, and maps snake_case wire payloads into the camelCase view models
 * used by the UI. A transport is injected so tests can run without a server.
 */

import {
  API_VERSION,
  AuditAction,
  CaptureKind,
  TriageAction,
  TriageState,
  parseKind,
  type ApiEnvelope,
  type ApiErrorBody,
  type AuditEntry,
  type Candidate,
  type CaptureItem,
  type CaptureResult,
  type Classification,
  type DuplicateRecord,
  type ExpansionResult,
  type IngestEntry,
  type InboxStats,
  type ItemPage,
  type NoteDraft,
  type NoteTemplate,
  type ShapeScore,
  type SortOrder,
  type TriageOutcome,
  type ValidationIssue,
} from "./types";

export const ROUTES = {
  health: "health",
  capture: "capture",
  captureBatch: "capture.batch",
  classify: "classify",
  preview: "preview",
  itemsList: "items.list",
  itemsGet: "items.get",
  itemsTriage: "items.triage",
  itemsBatch: "items.batch",
  itemsConvert: "items.convert",
  itemsExpand: "items.expand",
  templatesList: "templates.list",
  templatesRegister: "templates.register",
  duplicatesList: "duplicates.list",
  auditList: "audit.list",
  stats: "stats",
  validate: "validate",
  snapshot: "snapshot",
  restore: "restore",
  transitions: "transitions",
} as const;

export type RouteName = (typeof ROUTES)[keyof typeof ROUTES];

export interface ApiRequest {
  readonly route: RouteName;
  readonly payload: Readonly<Record<string, unknown>>;
  readonly requestId: string;
}

export interface ApiResponse {
  readonly status: number;
  readonly body: unknown;
}

export type Transport = (request: ApiRequest) => Promise<ApiResponse>;

export class CaptureInboxApiError extends Error {
  readonly code: string;
  readonly details: Readonly<Record<string, unknown>>;
  readonly status: number;

  constructor(
    code: string,
    message: string,
    details: Readonly<Record<string, unknown>> = {},
    status = 0,
  ) {
    super(message);
    this.name = "CaptureInboxApiError";
    this.code = code;
    this.details = details;
    this.status = status;
  }
}

export function requestIdFor(counter: number): string {
  return `req-${String(Math.max(0, counter)).padStart(6, "0")}`;
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function isApiEnvelope(value: unknown): value is ApiEnvelope<unknown> {
  return isRecord(value) && "data" in value && isRecord(value["meta"]);
}

export function isApiErrorBody(value: unknown): value is ApiErrorBody {
  if (!isRecord(value) || !isRecord(value["error"])) return false;
  const error = value["error"];
  return (
    typeof error["code"] === "string" && typeof error["message"] === "string"
  );
}

export function errorFromBody(
  body: ApiErrorBody,
  status: number,
): CaptureInboxApiError {
  const details = isRecord(body.error.details) ? body.error.details : {};
  return new CaptureInboxApiError(
    body.error.code,
    body.error.message,
    details,
    status,
  );
}

export function httpTransport(
  baseUrl = "/api/v6/capture-inbox",
  fetchImpl: typeof fetch = fetch,
): Transport {
  return async (request) => {
    const response = await fetchImpl(`${baseUrl}/${request.route}`, {
      method: "POST",
      headers: {
        "content-type": "application/json",
        "x-request-id": request.requestId,
      },
      body: JSON.stringify(request.payload),
    });
    const body: unknown = await response.json();
    return { status: response.status, body };
  };
}

function requireRecord(value: unknown, label: string): Record<string, unknown> {
  if (!isRecord(value)) {
    throw new CaptureInboxApiError(
      "invalid_payload",
      `Expected ${label} to be an object`,
    );
  }
  return value;
}

function readString(
  raw: Record<string, unknown>,
  key: string,
  fallback = "",
): string {
  const value = raw[key];
  if (typeof value === "string") return value;
  if (value === null || value === undefined) return fallback;
  return String(value);
}

function readNumber(
  raw: Record<string, unknown>,
  key: string,
  fallback = 0,
): number {
  const value = raw[key];
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function readBoolean(
  raw: Record<string, unknown>,
  key: string,
  fallback = false,
): boolean {
  const value = raw[key];
  return typeof value === "boolean" ? value : fallback;
}

function readArray(raw: Record<string, unknown>, key: string): unknown[] {
  const value = raw[key];
  return Array.isArray(value) ? value : [];
}

function readRecord(
  raw: Record<string, unknown>,
  key: string,
): Record<string, unknown> {
  const value = raw[key];
  return isRecord(value) ? value : {};
}

function readStringMap(
  raw: Record<string, unknown>,
  key: string,
): Record<string, string> {
  const source = readRecord(raw, key);
  const result: Record<string, string> = {};
  for (const [entryKey, entryValue] of Object.entries(source)) {
    result[entryKey] = String(entryValue);
  }
  return result;
}

function readStringArray(raw: Record<string, unknown>, key: string): string[] {
  return readArray(raw, key).map((entry) => String(entry));
}

function readNullableString(
  raw: Record<string, unknown>,
  key: string,
): string | null {
  const value = raw[key];
  return typeof value === "string" ? value : null;
}

function requireKind(value: string): CaptureKind {
  const kind = parseKind(value);
  if (!kind) {
    throw new CaptureInboxApiError(
      "invalid_kind",
      `Unknown capture kind: ${value}`,
    );
  }
  return kind;
}

function requireState(value: string): TriageState {
  if (!(Object.values(TriageState) as string[]).includes(value)) {
    throw new CaptureInboxApiError(
      "invalid_state",
      `Unknown triage state: ${value}`,
    );
  }
  return value as TriageState;
}

function requireAction(value: string): TriageAction {
  if (!(Object.values(TriageAction) as string[]).includes(value)) {
    throw new CaptureInboxApiError(
      "invalid_action",
      `Unknown triage action: ${value}`,
    );
  }
  return value as TriageAction;
}

function requireAuditAction(value: string): AuditAction {
  if (!(Object.values(AuditAction) as string[]).includes(value)) {
    throw new CaptureInboxApiError(
      "invalid_action",
      `Unknown audit action: ${value}`,
    );
  }
  return value as AuditAction;
}

function issueFromWire(value: unknown): ValidationIssue {
  const raw = requireRecord(value, "issue");
  return {
    code: readString(raw, "code", "invalid"),
    message: readString(raw, "message", "Invalid value"),
    path: readString(raw, "path"),
  };
}

function shapeFromWire(value: unknown): ShapeScore {
  const raw = requireRecord(value, "shape");
  return {
    kind: requireKind(readString(raw, "kind")),
    score: readNumber(raw, "score"),
    evidence: readStringArray(raw, "evidence"),
  };
}

export function classificationFromWire(value: unknown): Classification {
  const raw = requireRecord(value, "classification");
  return {
    kind: requireKind(readString(raw, "kind")),
    score: readNumber(raw, "score"),
    evidence: readStringArray(raw, "evidence"),
    alternatives: readArray(raw, "alternatives").map(shapeFromWire),
  };
}

export function candidateFromWire(value: unknown): Candidate {
  const raw = requireRecord(value, "candidate");
  const span = requireRecord(raw["span"], "span");
  return {
    span: {
      start: readNumber(span, "start"),
      end: readNumber(span, "end"),
    },
    text: readString(raw, "text"),
    classification: classificationFromWire(raw["classification"]),
    metadata: readStringMap(raw, "metadata"),
  };
}

export function itemFromWire(value: unknown): CaptureItem {
  const raw = requireRecord(value, "item");
  return {
    id: readString(raw, "id"),
    kind: requireKind(readString(raw, "kind")),
    text: readString(raw, "text"),
    sequence: readNumber(raw, "sequence"),
    score: readNumber(raw, "score"),
    fingerprint: readString(raw, "fingerprint"),
    state: requireState(readString(raw, "state", TriageState.NEW)),
    source: readString(raw, "source"),
    tags: readStringArray(raw, "tags"),
    evidence: readStringArray(raw, "evidence"),
    metadata: readStringMap(raw, "metadata"),
    revision: readNumber(raw, "revision", 1),
    snoozeCount: readNumber(raw, "snooze_count"),
  };
}

export function ingestFromWire(value: unknown): IngestEntry {
  const raw = requireRecord(value, "ingest entry");
  return {
    kind: requireKind(readString(raw, "kind")),
    text: readString(raw, "text"),
    fingerprint: readString(raw, "fingerprint"),
    score: readNumber(raw, "score"),
    itemId: readString(raw, "item_id"),
    duplicateOf: readString(raw, "duplicate_of"),
  };
}

export function captureResultFromWire(value: unknown): CaptureResult {
  const raw = requireRecord(value, "capture result");
  return { entries: readArray(raw, "entries").map(ingestFromWire) };
}

export function duplicateFromWire(value: unknown): DuplicateRecord {
  const raw = requireRecord(value, "duplicate");
  return {
    sequence: readNumber(raw, "sequence"),
    fingerprint: readString(raw, "fingerprint"),
    kind: requireKind(readString(raw, "kind")),
    text: readString(raw, "text"),
    originalId: readString(raw, "original_id"),
    source: readString(raw, "source"),
  };
}

export function auditFromWire(value: unknown): AuditEntry {
  const raw = requireRecord(value, "audit entry");
  const fromState = readNullableString(raw, "from_state");
  const toState = readNullableString(raw, "to_state");
  return {
    sequence: readNumber(raw, "sequence"),
    action: requireAuditAction(readString(raw, "action")),
    itemId: readString(raw, "item_id"),
    fromState: fromState === null ? null : requireState(fromState),
    toState: toState === null ? null : requireState(toState),
    reason: readString(raw, "reason"),
    detail: readStringMap(raw, "detail"),
  };
}

export function draftFromWire(value: unknown): NoteDraft {
  const raw = requireRecord(value, "draft");
  return {
    title: readString(raw, "title"),
    body: readString(raw, "body"),
    tags: readStringArray(raw, "tags"),
    kind: requireKind(readString(raw, "kind")),
    templateId: readString(raw, "template_id"),
    checksum: readString(raw, "checksum"),
  };
}

export function expansionFromWire(value: unknown): ExpansionResult {
  const raw = requireRecord(value, "expansion");
  const draft = raw["draft"];
  return {
    draft: draft === null || draft === undefined ? null : draftFromWire(draft),
    issues: readArray(raw, "issues").map(issueFromWire),
  };
}

export function outcomeFromWire(value: unknown): TriageOutcome {
  const raw = requireRecord(value, "triage outcome");
  const draft = raw["draft"];
  const audit = raw["audit"];
  return {
    itemId: readString(raw, "item_id"),
    action: requireAction(readString(raw, "action")),
    fromState: requireState(readString(raw, "from_state")),
    toState: requireState(readString(raw, "to_state")),
    ok: readBoolean(raw, "ok"),
    code: readString(raw, "code"),
    message: readString(raw, "message"),
    reason: readString(raw, "reason"),
    draft: draft === null || draft === undefined ? null : draftFromWire(draft),
    audit: audit === null || audit === undefined ? null : auditFromWire(audit),
  };
}

export function templateFromWire(value: unknown): NoteTemplate {
  const raw = requireRecord(value, "template");
  const kind = readNullableString(raw, "kind");
  return {
    id: readString(raw, "id"),
    name: readString(raw, "name"),
    kind: kind === null ? null : requireKind(kind),
    title: readString(raw, "title"),
    tags: readStringArray(raw, "tags"),
    sections: readArray(raw, "sections").map((entry) => {
      const section = requireRecord(entry, "section");
      return {
        label: readString(section, "label"),
        field: readString(section, "field"),
        required: readBoolean(section, "required"),
      };
    }),
    description: readString(raw, "description"),
  };
}

export function templateToWire(
  template: NoteTemplate,
): Record<string, unknown> {
  return {
    id: template.id,
    name: template.name,
    kind: template.kind,
    title: template.title,
    tags: [...template.tags],
    sections: template.sections.map((entry) => ({ ...entry })),
    description: template.description,
  };
}

export function statsFromWire(value: unknown): InboxStats {
  const raw = requireRecord(value, "stats");
  const byState = readRecord(raw, "by_state");
  const byKind = readRecord(raw, "by_kind");
  const stateCounts: Record<string, number> = {};
  for (const [key, entry] of Object.entries(byState)) {
    stateCounts[key] = Number(entry);
  }
  const kindCounts: Record<string, number> = {};
  for (const [key, entry] of Object.entries(byKind)) {
    kindCounts[key] = Number(entry);
  }
  return {
    total: readNumber(raw, "total"),
    byState: stateCounts,
    byKind: kindCounts,
    duplicates: readNumber(raw, "duplicates"),
    auditHead: readNumber(raw, "audit_head"),
    fingerprints: readNumber(raw, "fingerprints"),
    pending: readNumber(raw, "pending"),
    converted: readNumber(raw, "converted"),
  };
}

export interface BatchView {
  readonly outcomes: readonly TriageOutcome[];
  readonly applied: number;
  readonly skipped: number;
  readonly issues: readonly ValidationIssue[];
}

export interface ConversionView {
  readonly item: CaptureItem;
  readonly draft: NoteDraft;
  readonly audit: AuditEntry;
}

export interface DuplicateView {
  readonly records: readonly DuplicateRecord[];
  readonly counts: Readonly<Record<string, number>>;
}

export interface AuditPage {
  readonly entries: readonly AuditEntry[];
  readonly total: number;
}

export interface CaptureOptions {
  readonly source?: string;
  readonly tags?: readonly string[];
}

export interface ListOptions {
  readonly state?: TriageState | null;
  readonly kind?: CaptureKind | null;
  readonly page?: number;
  readonly perPage?: number;
  readonly sort?: SortOrder;
}

export interface TriageOptions {
  readonly reason?: string;
  readonly templateId?: string;
  readonly includeSecret?: boolean;
}

export class CaptureInboxClient {
  private readonly transport: Transport;
  private readonly apiVersion: string;
  private counter = 0;

  constructor(
    transport: Transport,
    options: { readonly version?: string } = {},
  ) {
    this.transport = transport;
    this.apiVersion = options.version ?? API_VERSION;
  }

  get version(): string {
    return this.apiVersion;
  }

  get lastRequestId(): string {
    return requestIdFor(this.counter);
  }

  private async call<T>(
    route: RouteName,
    payload: Record<string, unknown> = {},
  ): Promise<ApiEnvelope<T>> {
    this.counter += 1;
    const response = await this.transport({
      route,
      payload,
      requestId: requestIdFor(this.counter),
    });
    if (response.status >= 400) {
      if (isApiErrorBody(response.body)) {
        throw errorFromBody(response.body, response.status);
      }
      throw new CaptureInboxApiError(
        "transport_error",
        `Request failed with status ${response.status}`,
        {},
        response.status,
      );
    }
    if (!isApiEnvelope(response.body)) {
      throw new CaptureInboxApiError(
        "invalid_envelope",
        "Response is not a v6 API envelope",
        {},
        response.status,
      );
    }
    return response.body as ApiEnvelope<T>;
  }

  async capture(
    text: string,
    options: CaptureOptions = {},
  ): Promise<CaptureResult> {
    const envelope = await this.call<unknown>(ROUTES.capture, {
      text,
      source: options.source ?? "",
      tags: [...(options.tags ?? [])],
    });
    return captureResultFromWire(envelope.data);
  }

  async captureBatch(
    texts: readonly string[],
    options: CaptureOptions = {},
  ): Promise<CaptureResult[]> {
    const envelope = await this.call<unknown>(ROUTES.captureBatch, {
      texts: [...texts],
      source: options.source ?? "",
    });
    if (!Array.isArray(envelope.data)) return [];
    return envelope.data.map(captureResultFromWire);
  }

  async classify(text: string): Promise<Classification> {
    const envelope = await this.call<unknown>(ROUTES.classify, { text });
    return classificationFromWire(envelope.data);
  }

  async preview(text: string): Promise<Candidate[]> {
    const envelope = await this.call<unknown>(ROUTES.preview, { text });
    return Array.isArray(envelope.data)
      ? envelope.data.map(candidateFromWire)
      : [];
  }

  async listItems(options: ListOptions = {}): Promise<ItemPage> {
    const envelope = await this.call<unknown>(ROUTES.itemsList, {
      state: options.state ?? null,
      kind: options.kind ?? null,
      page: options.page ?? 1,
      per_page: options.perPage ?? 50,
      sort: options.sort ?? "recent",
    });
    const items = Array.isArray(envelope.data)
      ? envelope.data.map(itemFromWire)
      : [];
    return {
      items,
      page: envelope.meta.page,
      perPage: envelope.meta.per_page,
      total: envelope.meta.total,
    };
  }

  async getItem(itemId: string): Promise<CaptureItem> {
    const envelope = await this.call<unknown>(ROUTES.itemsGet, { id: itemId });
    return itemFromWire(envelope.data);
  }

  async triage(
    itemId: string,
    action: TriageAction,
    options: TriageOptions = {},
  ): Promise<TriageOutcome> {
    const envelope = await this.call<unknown>(ROUTES.itemsTriage, {
      id: itemId,
      action,
      reason: options.reason ?? "",
      template_id: options.templateId ?? "",
      include_secret: options.includeSecret ?? false,
    });
    return outcomeFromWire(envelope.data);
  }

  async batch(
    itemIds: readonly string[],
    action: TriageAction,
    reason = "",
  ): Promise<BatchView> {
    const envelope = await this.call<unknown>(ROUTES.itemsBatch, {
      ids: [...itemIds],
      action,
      reason,
    });
    const raw = requireRecord(envelope.data, "batch result");
    return {
      outcomes: readArray(raw, "outcomes").map(outcomeFromWire),
      applied: readNumber(raw, "applied"),
      skipped: readNumber(raw, "skipped"),
      issues: readArray(raw, "issues").map(issueFromWire),
    };
  }

  async convert(
    itemId: string,
    templateId = "",
    includeSecret = false,
  ): Promise<ConversionView> {
    const envelope = await this.call<unknown>(ROUTES.itemsConvert, {
      id: itemId,
      template_id: templateId,
      include_secret: includeSecret,
    });
    const raw = requireRecord(envelope.data, "conversion");
    return {
      item: itemFromWire(raw["item"]),
      draft: draftFromWire(raw["draft"]),
      audit: auditFromWire(raw["audit"]),
    };
  }

  async expand(itemId: string, templateId = ""): Promise<ExpansionResult> {
    const envelope = await this.call<unknown>(ROUTES.itemsExpand, {
      id: itemId,
      template_id: templateId,
    });
    return expansionFromWire(envelope.data);
  }

  async templates(): Promise<NoteTemplate[]> {
    const envelope = await this.call<unknown>(ROUTES.templatesList);
    const raw = requireRecord(envelope.data, "template list");
    return readArray(raw, "templates").map(templateFromWire);
  }

  async registerTemplate(
    template: NoteTemplate,
    replace = false,
  ): Promise<NoteTemplate> {
    const envelope = await this.call<unknown>(ROUTES.templatesRegister, {
      template: templateToWire(template),
      replace,
    });
    return templateFromWire(envelope.data);
  }

  async duplicates(itemId = ""): Promise<DuplicateView> {
    const envelope = await this.call<unknown>(ROUTES.duplicatesList, {
      item_id: itemId,
    });
    const raw = requireRecord(envelope.data, "duplicates");
    const counts = readRecord(raw, "counts");
    const rendered: Record<string, number> = {};
    for (const [key, value] of Object.entries(counts)) {
      rendered[key] = Number(value);
    }
    return {
      records: readArray(raw, "duplicates").map(duplicateFromWire),
      counts: rendered,
    };
  }

  async audit(since = 0, limit = 50, itemId = ""): Promise<AuditPage> {
    const envelope = await this.call<unknown>(ROUTES.auditList, {
      since,
      limit,
      item_id: itemId,
    });
    const entries = Array.isArray(envelope.data)
      ? envelope.data.map(auditFromWire)
      : [];
    return { entries, total: envelope.meta.total };
  }

  async stats(): Promise<InboxStats> {
    const envelope = await this.call<unknown>(ROUTES.stats);
    return statsFromWire(envelope.data);
  }

  async validate(): Promise<Record<string, unknown>> {
    const envelope = await this.call<unknown>(ROUTES.validate);
    return requireRecord(envelope.data, "validation");
  }

  async snapshot(): Promise<Record<string, unknown>> {
    const envelope = await this.call<unknown>(ROUTES.snapshot);
    return requireRecord(envelope.data, "snapshot");
  }

  async restore(
    snapshot: Record<string, unknown>,
  ): Promise<Record<string, unknown>> {
    const envelope = await this.call<unknown>(ROUTES.restore, { snapshot });
    return requireRecord(envelope.data, "restore receipt");
  }

  async transitions(): Promise<Record<string, unknown>> {
    const envelope = await this.call<unknown>(ROUTES.transitions);
    return requireRecord(envelope.data, "transitions");
  }

  async health(): Promise<Record<string, unknown>> {
    const envelope = await this.call<unknown>(ROUTES.health);
    return requireRecord(envelope.data, "health");
  }
}
