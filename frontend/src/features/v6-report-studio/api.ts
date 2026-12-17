/**
 * Transport-agnostic API client for the report studio routes.
 *
 * Hand the client any function that turns a {@link ReportRequest} into an
 * {@link ApiReply} (loopback HTTP, an in-memory router or a test double) and it
 * validates the envelope, decodes the wire payloads the designer needs and
 * raises {@link ReportApiError} for error replies.
 */

import {
  apiMetaFromWire,
  type ApiErrorBody,
  type ApiMeta,
  type ExportFormat,
  type PageKind,
  type Pagination,
  type PlacedBlock,
  type ReportPage,
  type TocEntry,
  type ValidationIssue,
} from "./types";

export const REPORT_ROUTES = {
  health: "report.health",
  stats: "report.stats",
  themeList: "report.theme.list",
  themeGet: "report.theme.get",
  themeRegister: "report.theme.register",
  templateList: "report.template.list",
  templateGet: "report.template.get",
  templateRegister: "report.template.register",
  templateRemove: "report.template.remove",
  templateValidate: "report.template.validate",
  documentCreate: "report.document.create",
  documentGet: "report.document.get",
  documentList: "report.document.list",
  documentUpdate: "report.document.update",
  documentDelete: "report.document.delete",
  documentClone: "report.document.clone",
  sectionAdd: "report.document.section.add",
  sectionRemove: "report.document.section.remove",
  outline: "report.document.outline",
  paginate: "report.document.paginate",
  page: "report.document.page",
  render: "report.document.render",
  export: "report.document.export",
  validate: "report.validate",
  snapshot: "report.snapshot",
  restore: "report.restore",
} as const;

export type ReportRoute = (typeof REPORT_ROUTES)[keyof typeof REPORT_ROUTES];

export interface ReportRequest {
  readonly route: ReportRoute | string;
  readonly payload: Readonly<Record<string, unknown>>;
}

export interface ApiReply {
  readonly status: number;
  readonly body: Readonly<Record<string, unknown>>;
}

export type ReportTransport = (
  request: ReportRequest,
) => ApiReply | Promise<ApiReply>;

export class ReportApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Readonly<Record<string, unknown>>;
  readonly issues: readonly ValidationIssue[];

  constructor(
    status: number,
    code: string,
    message: string,
    details: Readonly<Record<string, unknown>> = {},
  ) {
    super(message);
    this.name = "ReportApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.issues = decodeIssues(details);
  }

  asBody(): ApiErrorBody {
    return { code: this.code, message: this.message, details: this.details };
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function decodeIssues(
  details: Readonly<Record<string, unknown>>,
): ValidationIssue[] {
  const raw = details.issues;
  if (!Array.isArray(raw)) return [];
  const issues: ValidationIssue[] = [];
  for (const entry of raw) {
    if (!isRecord(entry)) continue;
    issues.push({
      code: typeof entry.code === "string" ? entry.code : "unknown",
      message: typeof entry.message === "string" ? entry.message : "",
      path: typeof entry.path === "string" ? entry.path : "",
    });
  }
  return issues;
}

export function decodeMeta(raw: unknown): ApiMeta {
  return apiMetaFromWire(isRecord(raw) ? raw : {});
}

export function makeReply(
  status: number,
  body: Record<string, unknown>,
): ApiReply {
  return { status, body };
}

export interface Envelope<T> {
  readonly data: T;
  readonly meta: ApiMeta;
}

export interface DocumentSummary {
  readonly id: string;
  readonly title: string;
  readonly templateId: string;
  readonly themeId: string;
  readonly sectionCount: number;
  readonly blockCount: number;
  readonly revision: number;
}

export interface TemplateSummary {
  readonly id: string;
  readonly name: string;
  readonly themeId: string;
}

export interface OutlineEntry {
  readonly sectionId: string;
  readonly title: string;
  readonly level: number;
  readonly page: number | null;
  readonly blockCount: number;
  readonly appendix: boolean;
}

export interface PageResponse {
  readonly page: ReportPage;
  readonly totalPages: number;
}

export interface RenderResponse {
  readonly documentId: string;
  readonly lineCounts: Readonly<Record<string, number>>;
  readonly markdown?: string;
  readonly html?: string;
  readonly text?: string;
}

export interface ExportResponse {
  readonly documentId: string;
  readonly format: ExportFormat;
  readonly body: string;
}

function numberOr(value: unknown, fallback: number): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function stringOr(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

export function decodeDocumentSummary(raw: unknown): DocumentSummary {
  const entry = isRecord(raw) ? raw : {};
  return {
    id: stringOr(entry.id),
    title: stringOr(entry.title),
    templateId: stringOr(entry.template_id),
    themeId: stringOr(entry.theme_id),
    sectionCount: numberOr(entry.section_count, 0),
    blockCount: numberOr(entry.block_count, 0),
    revision: numberOr(entry.revision, 1),
  };
}

export function decodeTemplateSummary(raw: unknown): TemplateSummary {
  const entry = isRecord(raw) ? raw : {};
  return {
    id: stringOr(entry.id),
    name: stringOr(entry.name),
    themeId: stringOr(entry.theme_id),
  };
}

export function decodeOutlineEntry(raw: unknown): OutlineEntry {
  const entry = isRecord(raw) ? raw : {};
  return {
    sectionId: stringOr(entry.section_id),
    title: stringOr(entry.title),
    level: numberOr(entry.level, 1),
    page: typeof entry.page === "number" ? entry.page : null,
    blockCount: numberOr(entry.block_count, 0),
    appendix: entry.appendix === true,
  };
}

export function decodePlacedBlock(raw: unknown): PlacedBlock {
  const entry = isRecord(raw) ? raw : {};
  return {
    blockId: stringOr(entry.block_id),
    kind: stringOr(entry.kind, "paragraph") as PlacedBlock["kind"],
    lines: numberOr(entry.lines, 1),
    sectionId: stringOr(entry.section_id),
    part: numberOr(entry.part, 1),
    parts: numberOr(entry.parts, 1),
  };
}

export function decodePage(raw: unknown): ReportPage {
  const entry = isRecord(raw) ? raw : {};
  const blocks = Array.isArray(entry.blocks)
    ? entry.blocks.map(decodePlacedBlock)
    : [];
  return {
    number: numberOr(entry.number, 1),
    kind: stringOr(entry.kind, "content") as PageKind,
    blocks,
    capacity: numberOr(entry.capacity, 0),
    numbered: entry.numbered !== false,
  };
}

export function decodeTocEntry(raw: unknown): TocEntry {
  const entry = isRecord(raw) ? raw : {};
  return {
    sectionId: stringOr(entry.section_id),
    title: stringOr(entry.title),
    page: numberOr(entry.page, 1),
    level: numberOr(entry.level, 1),
    appendix: entry.appendix === true,
  };
}

export function decodePagination(raw: unknown): Pagination {
  const entry = isRecord(raw) ? raw : {};
  const pages = Array.isArray(entry.pages) ? entry.pages.map(decodePage) : [];
  const toc = Array.isArray(entry.toc) ? entry.toc.map(decodeTocEntry) : [];
  const sectionPages: Record<string, number> = {};
  if (isRecord(entry.section_pages)) {
    for (const [key, value] of Object.entries(entry.section_pages)) {
      if (typeof value === "number") sectionPages[key] = value;
    }
  }
  const overflow = Array.isArray(entry.overflow)
    ? entry.overflow.filter(isRecord).map((notice) => ({
        blockId: stringOr(notice.block_id),
        reason: stringOr(notice.reason),
        lines: numberOr(notice.lines, 1),
        capacity: numberOr(notice.capacity, 1),
      }))
    : [];
  return {
    themeId: stringOr(entry.theme_id),
    pages,
    toc,
    sectionPages,
    capacityLines: numberOr(entry.capacity_lines, 0),
    totalLines: numberOr(entry.total_lines, 0),
    overflow,
  };
}

export function decodePageResponse(raw: unknown): PageResponse {
  const entry = isRecord(raw) ? raw : {};
  return {
    page: decodePage(entry.page),
    totalPages: numberOr(entry.total_pages, 1),
  };
}

export function decodeRenderResponse(raw: unknown): RenderResponse {
  const entry = isRecord(raw) ? raw : {};
  const counts: Record<string, number> = {};
  if (isRecord(entry.line_counts)) {
    for (const [key, value] of Object.entries(entry.line_counts)) {
      if (typeof value === "number") counts[key] = value;
    }
  }
  return {
    documentId: stringOr(entry.document_id),
    lineCounts: counts,
    markdown: typeof entry.markdown === "string" ? entry.markdown : undefined,
    html: typeof entry.html === "string" ? entry.html : undefined,
    text: typeof entry.text === "string" ? entry.text : undefined,
  };
}

export function decodeExportResponse(raw: unknown): ExportResponse {
  const entry = isRecord(raw) ? raw : {};
  return {
    documentId: stringOr(entry.document_id),
    format: stringOr(entry.format, "markdown") as ExportFormat,
    body: stringOr(entry.body),
  };
}

export class ReportClient {
  private readonly transport: ReportTransport;

  constructor(transport: ReportTransport) {
    this.transport = transport;
  }

  private async request<T>(
    route: ReportRoute | string,
    payload: Record<string, unknown> = {},
    decode: (raw: unknown) => T = (raw) => raw as T,
  ): Promise<Envelope<T>> {
    const reply = await this.transport({ route, payload });
    const body = reply.body;
    if (reply.status < 200 || reply.status >= 300) {
      const error = isRecord(body.error) ? body.error : {};
      throw new ReportApiError(
        reply.status,
        stringOr(error.code, "request_failed"),
        stringOr(error.message, `Request failed with status ${reply.status}`),
        isRecord(error.details) ? error.details : {},
      );
    }
    return { data: decode(body.data), meta: decodeMeta(body.meta) };
  }

  health(): Promise<Envelope<Record<string, unknown>>> {
    return this.request(REPORT_ROUTES.health);
  }

  stats(): Promise<Envelope<Record<string, unknown>>> {
    return this.request(REPORT_ROUTES.stats);
  }

  listThemes(): Promise<Envelope<readonly Record<string, unknown>[]>> {
    return this.request(REPORT_ROUTES.themeList, {}, (raw) =>
      Array.isArray(raw) ? raw.filter(isRecord) : [],
    );
  }

  getTheme(id: string): Promise<Envelope<Record<string, unknown>>> {
    return this.request(REPORT_ROUTES.themeGet, { id });
  }

  registerTheme(
    theme: Record<string, unknown>,
  ): Promise<Envelope<Record<string, unknown>>> {
    return this.request(REPORT_ROUTES.themeRegister, { theme });
  }

  listTemplates(page = 1, perPage = 50): Promise<Envelope<TemplateSummary[]>> {
    return this.request(
      REPORT_ROUTES.templateList,
      { page, per_page: perPage },
      (raw) => (Array.isArray(raw) ? raw.map(decodeTemplateSummary) : []),
    );
  }

  getTemplate(id: string): Promise<Envelope<Record<string, unknown>>> {
    return this.request(REPORT_ROUTES.templateGet, { id });
  }

  registerTemplate(
    template: Record<string, unknown>,
  ): Promise<Envelope<Record<string, unknown>>> {
    return this.request(REPORT_ROUTES.templateRegister, { template });
  }

  validateTemplate(
    template: Record<string, unknown>,
  ): Promise<Envelope<Record<string, unknown>>> {
    return this.request(REPORT_ROUTES.templateValidate, { template });
  }

  listDocuments(page = 1, perPage = 50): Promise<Envelope<DocumentSummary[]>> {
    return this.request(
      REPORT_ROUTES.documentList,
      { page, per_page: perPage },
      (raw) => (Array.isArray(raw) ? raw.map(decodeDocumentSummary) : []),
    );
  }

  createDocument(
    payload: Record<string, unknown>,
  ): Promise<Envelope<Record<string, unknown>>> {
    return this.request(REPORT_ROUTES.documentCreate, payload);
  }

  getDocument(id: string): Promise<Envelope<Record<string, unknown>>> {
    return this.request(REPORT_ROUTES.documentGet, { id });
  }

  updateDocument(
    id: string,
    patch: Record<string, unknown>,
  ): Promise<Envelope<Record<string, unknown>>> {
    return this.request(REPORT_ROUTES.documentUpdate, { id, patch });
  }

  deleteDocument(id: string): Promise<Envelope<Record<string, unknown>>> {
    return this.request(REPORT_ROUTES.documentDelete, { id });
  }

  cloneDocument(
    id: string,
    title = "",
  ): Promise<Envelope<Record<string, unknown>>> {
    return this.request(REPORT_ROUTES.documentClone, { id, title });
  }

  addSection(
    id: string,
    section: Record<string, unknown>,
    appendix = false,
  ): Promise<Envelope<Record<string, unknown>>> {
    return this.request(REPORT_ROUTES.sectionAdd, { id, section, appendix });
  }

  removeSection(
    id: string,
    sectionId: string,
  ): Promise<Envelope<Record<string, unknown>>> {
    return this.request(REPORT_ROUTES.sectionRemove, {
      id,
      section_id: sectionId,
    });
  }

  outline(id: string): Promise<Envelope<OutlineEntry[]>> {
    return this.request(REPORT_ROUTES.outline, { id }, (raw) => {
      const entry = isRecord(raw) ? raw : {};
      return Array.isArray(entry.entries)
        ? entry.entries.map(decodeOutlineEntry)
        : [];
    });
  }

  paginate(id: string): Promise<Envelope<Pagination>> {
    return this.request(REPORT_ROUTES.paginate, { id }, decodePagination);
  }

  page(id: string, number: number): Promise<Envelope<PageResponse>> {
    return this.request(REPORT_ROUTES.page, { id, number }, decodePageResponse);
  }

  render(id: string, includeBodies = false): Promise<Envelope<RenderResponse>> {
    return this.request(
      REPORT_ROUTES.render,
      { id, include_bodies: includeBodies },
      decodeRenderResponse,
    );
  }

  exportDocument(
    id: string,
    format: ExportFormat,
  ): Promise<Envelope<ExportResponse>> {
    return this.request(
      REPORT_ROUTES.export,
      { id, format },
      decodeExportResponse,
    );
  }

  validate(): Promise<Envelope<Record<string, unknown>>> {
    return this.request(REPORT_ROUTES.validate);
  }

  snapshot(): Promise<Envelope<Record<string, unknown>>> {
    return this.request(REPORT_ROUTES.snapshot);
  }

  restore(
    snapshot: Record<string, unknown>,
  ): Promise<Envelope<Record<string, unknown>>> {
    return this.request(REPORT_ROUTES.restore, { snapshot });
  }
}
