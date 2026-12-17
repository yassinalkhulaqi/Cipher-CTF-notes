/**
 * Shared types and pure helpers for the v6 report studio.
 *
 * This module mirrors the wire vocabulary of
 * `src/redscribe/v6/report_studio/types.py`: page presets in PostScript
 * points, design tokens, block models, documents, pagination and API
 * envelopes. Everything here is dependency-free so node:test can exercise it
 * without a DOM or a transport.
 */

export const API_VERSION = "6.0";

export const MAX_ID_LENGTH = 64;
export const MAX_SECTIONS = 100;
export const MAX_BLOCKS_PER_SECTION = 200;
export const MAX_TABLE_COLUMNS = 12;
export const MAX_TABLE_ROWS = 200;
export const MAX_FINDINGS = 100;
export const MAX_LIST_ITEMS = 100;
export const MAX_POLICY_LINES = 10;
export const DEFAULT_WIDOW_LINES = 2;
export const DEFAULT_ORPHAN_LINES = 2;
export const MIN_ZOOM = 0.5;
export const MAX_ZOOM = 2;
export const ZOOM_STEP = 0.1;
export const DEFAULT_PAGE_LIMIT = 50;

export const ID_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;
export const HEX_COLOR_PATTERN = /^#[0-9a-f]{6}$/;

export type JsonValue =
  | string
  | number
  | boolean
  | null
  | JsonValue[]
  | { [key: string]: JsonValue };

export type DeepReadonly<T> = {
  readonly [K in keyof T]: T[K] extends (infer U)[]
    ? readonly DeepReadonly<U>[]
    : T[K] extends object
      ? DeepReadonly<T[K]>
      : T[K];
};

// ---------------------------------------------------------------------------
// Page geometry
// ---------------------------------------------------------------------------

export interface PagePreset {
  readonly id: string;
  readonly label: string;
  readonly widthPt: number;
  readonly heightPt: number;
}

export const PAGE_PRESETS = {
  a4: { id: "a4", label: "A4", widthPt: 595, heightPt: 842 },
  letter: { id: "letter", label: "Letter", widthPt: 612, heightPt: 792 },
} as const satisfies Record<string, PagePreset>;

export type PageSize = keyof typeof PAGE_PRESETS;

export const PAGE_SIZES: readonly PageSize[] = ["a4", "letter"];

export const ORIENTATIONS = ["portrait", "landscape"] as const;
export type Orientation = (typeof ORIENTATIONS)[number];

export interface Margins {
  readonly top: number;
  readonly right: number;
  readonly bottom: number;
  readonly left: number;
}

export interface PageLayout {
  readonly size: PageSize;
  readonly orientation: Orientation;
  readonly margins: Margins;
  readonly headerHeight: number;
  readonly footerHeight: number;
  readonly showHeader: boolean;
  readonly showFooter: boolean;
  readonly headerText: string;
  readonly footerText: string;
  readonly pageNumbers: boolean;
}

export const DEFAULT_MARGINS: Margins = {
  top: 56,
  right: 56,
  bottom: 56,
  left: 56,
};

export const DEFAULT_LAYOUT: PageLayout = {
  size: "a4",
  orientation: "portrait",
  margins: DEFAULT_MARGINS,
  headerHeight: 24,
  footerHeight: 24,
  showHeader: true,
  showFooter: true,
  headerText: "",
  footerText: "",
  pageNumbers: true,
};

export function isPageSize(value: unknown): value is PageSize {
  return typeof value === "string" && value in PAGE_PRESETS;
}

export function parsePageSize(value: unknown): PageSize {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isPageSize(normalized)) {
    throw new Error(`Unknown page size: ${String(value)}`);
  }
  return normalized;
}

export function isOrientation(value: unknown): value is Orientation {
  return (
    typeof value === "string" && ORIENTATIONS.includes(value as Orientation)
  );
}

export function pageWidth(layout: PageLayout): number {
  const preset = PAGE_PRESETS[layout.size];
  return layout.orientation === "portrait" ? preset.widthPt : preset.heightPt;
}

export function pageHeight(layout: PageLayout): number {
  const preset = PAGE_PRESETS[layout.size];
  return layout.orientation === "portrait" ? preset.heightPt : preset.widthPt;
}

export function contentWidth(layout: PageLayout): number {
  return Math.max(
    1,
    pageWidth(layout) - layout.margins.left - layout.margins.right,
  );
}

export function contentHeight(layout: PageLayout): number {
  const furniture =
    (layout.showHeader ? layout.headerHeight : 0) +
    (layout.showFooter ? layout.footerHeight : 0);
  return Math.max(
    1,
    pageHeight(layout) - layout.margins.top - layout.margins.bottom - furniture,
  );
}

export function makeMargins(overrides: Partial<Margins> = {}): Margins {
  const candidate = { ...DEFAULT_MARGINS, ...overrides };
  for (const value of Object.values(candidate)) {
    if (!Number.isFinite(value) || value < 0 || value > 288) {
      throw new Error("Margins must be between 0 and 288 points");
    }
  }
  return candidate;
}

export function makeLayout(overrides: Partial<PageLayout> = {}): PageLayout {
  return {
    ...DEFAULT_LAYOUT,
    ...overrides,
    margins: overrides.margins ?? DEFAULT_LAYOUT.margins,
  };
}

export function layoutWithMargins(
  layout: PageLayout,
  margins: Margins,
): PageLayout {
  return { ...layout, margins };
}

export function layoutRotated(layout: PageLayout): PageLayout {
  return {
    ...layout,
    orientation: layout.orientation === "portrait" ? "landscape" : "portrait",
  };
}

// ---------------------------------------------------------------------------
// Design tokens
// ---------------------------------------------------------------------------

export interface TypeStyle {
  readonly size: number;
  readonly lineHeight: number;
  readonly weight: number;
  readonly letterSpacing: number;
}

export interface TypographyScale {
  readonly body: TypeStyle;
  readonly heading1: TypeStyle;
  readonly heading2: TypeStyle;
  readonly heading3: TypeStyle;
  readonly caption: TypeStyle;
  readonly code: TypeStyle;
  readonly table: TypeStyle;
}

export interface ColorPalette {
  readonly ink: string;
  readonly muted: string;
  readonly accent: string;
  readonly rule: string;
  readonly surface: string;
  readonly coverBackground: string;
  readonly codeBackground: string;
  readonly codeInk: string;
  readonly success: string;
  readonly warning: string;
  readonly danger: string;
}

export interface SpacingScale {
  readonly unit: number;
  readonly blockGap: number;
  readonly sectionGap: number;
  readonly pageGap: number;
}

export interface Theme {
  readonly id: string;
  readonly name: string;
  readonly description: string;
  readonly typography: TypographyScale;
  readonly palette: ColorPalette;
  readonly spacing: SpacingScale;
  readonly monochrome: boolean;
  readonly printSafe: boolean;
}

export function makeTypeStyle(overrides: Partial<TypeStyle> = {}): TypeStyle {
  const style: TypeStyle = {
    size: 10,
    lineHeight: 1.45,
    weight: 400,
    letterSpacing: 0,
    ...overrides,
  };
  if (!Number.isFinite(style.size) || style.size < 4 || style.size > 72) {
    throw new Error("Font size must be between 4 and 72 points");
  }
  if (
    !Number.isFinite(style.lineHeight) ||
    style.lineHeight < 0.8 ||
    style.lineHeight > 3
  ) {
    throw new Error("Line height must be between 0.8 and 3");
  }
  if (style.weight % 100 !== 0 || style.weight < 100 || style.weight > 900) {
    throw new Error("Font weight must be a 100-900 multiple of 100");
  }
  return style;
}

export function lineHeightPt(style: TypeStyle): number {
  return style.size * style.lineHeight;
}

export function bodyLinePt(typography: TypographyScale): number {
  return lineHeightPt(typography.body);
}

export function headingStyle(
  typography: TypographyScale,
  level: number,
): TypeStyle {
  if (level <= 1) return typography.heading1;
  if (level === 2) return typography.heading2;
  return typography.heading3;
}

export function makePalette(
  overrides: Partial<ColorPalette> = {},
): ColorPalette {
  const palette: ColorPalette = {
    ink: "#1a1a1a",
    muted: "#5f6470",
    accent: "#1f4e79",
    rule: "#c8ccd4",
    surface: "#ffffff",
    coverBackground: "#f4f1ea",
    codeBackground: "#f4f5f7",
    codeInk: "#23272f",
    success: "#1d6b3a",
    warning: "#8a5a00",
    danger: "#a11b2e",
    ...overrides,
  };
  for (const [name, value] of Object.entries(palette)) {
    if (!HEX_COLOR_PATTERN.test(value)) {
      throw new Error(`Palette ${name} must be a #rrggbb color`);
    }
  }
  return palette;
}

export function makeSpacing(
  overrides: Partial<SpacingScale> = {},
): SpacingScale {
  const spacing: SpacingScale = {
    unit: 4,
    blockGap: 8,
    sectionGap: 16,
    pageGap: 24,
    ...overrides,
  };
  for (const value of Object.values(spacing)) {
    if (!Number.isFinite(value) || value < 0 || value > 96) {
      throw new Error("Spacing tokens must be between 0 and 96");
    }
  }
  return spacing;
}

export function makeTypography(
  overrides: Partial<TypographyScale> = {},
): TypographyScale {
  return {
    body: makeTypeStyle({ size: 10, lineHeight: 1.45 }),
    heading1: makeTypeStyle({ size: 20, lineHeight: 1.25, weight: 700 }),
    heading2: makeTypeStyle({ size: 15, lineHeight: 1.3, weight: 600 }),
    heading3: makeTypeStyle({ size: 12, lineHeight: 1.35, weight: 600 }),
    caption: makeTypeStyle({ size: 8, lineHeight: 1.3 }),
    code: makeTypeStyle({ size: 8.5, lineHeight: 1.35 }),
    table: makeTypeStyle({ size: 9, lineHeight: 1.35 }),
    ...overrides,
  };
}

// ---------------------------------------------------------------------------
// Blocks
// ---------------------------------------------------------------------------

export const BLOCK_KINDS = [
  "heading",
  "paragraph",
  "code",
  "table",
  "image",
  "findings",
  "quote",
  "list",
  "page_break",
  "divider",
] as const;
export type BlockKind = (typeof BLOCK_KINDS)[number];

export const BLOCK_LABELS: Record<BlockKind, string> = {
  heading: "Heading",
  paragraph: "Paragraph",
  code: "Code",
  table: "Table",
  image: "Image",
  findings: "Findings",
  quote: "Quote",
  list: "List",
  page_break: "Page break",
  divider: "Divider",
};

export interface BlockBase {
  readonly blockId: string;
  readonly kind: BlockKind;
}

export interface HeadingBlock extends BlockBase {
  readonly kind: "heading";
  readonly text: string;
  readonly level: number;
}

export interface ParagraphBlock extends BlockBase {
  readonly kind: "paragraph";
  readonly text: string;
  readonly align: "left" | "center" | "right" | "justify";
}

export interface CodeBlock extends BlockBase {
  readonly kind: "code";
  readonly code: string;
  readonly language: string;
  readonly caption: string;
}

export interface TableBlock extends BlockBase {
  readonly kind: "table";
  readonly columns: readonly string[];
  readonly rows: readonly (readonly string[])[];
  readonly caption: string;
}

export interface ImageBlock extends BlockBase {
  readonly kind: "image";
  readonly alt: string;
  readonly caption: string;
  readonly mime: string;
  readonly widthPx: number;
  readonly heightPx: number;
  readonly sourceId: string;
}

export const FINDING_SEVERITIES = [
  "info",
  "low",
  "medium",
  "high",
  "critical",
] as const;
export type FindingSeverity = (typeof FINDING_SEVERITIES)[number];

export interface FindingSummary {
  readonly findingId: string;
  readonly title: string;
  readonly severity: FindingSeverity;
  readonly cvss: number;
  readonly status: string;
  readonly summary: string;
}

export interface FindingsBlock extends BlockBase {
  readonly kind: "findings";
  readonly title: string;
  readonly findings: readonly FindingSummary[];
  readonly caption: string;
}

export interface QuoteBlock extends BlockBase {
  readonly kind: "quote";
  readonly text: string;
  readonly attribution: string;
}

export interface ListBlock extends BlockBase {
  readonly kind: "list";
  readonly items: readonly string[];
  readonly ordered: boolean;
}

export interface PageBreakBlock extends BlockBase {
  readonly kind: "page_break";
  readonly label: string;
}

export interface DividerBlock extends BlockBase {
  readonly kind: "divider";
}

export type ReportBlock =
  | HeadingBlock
  | ParagraphBlock
  | CodeBlock
  | TableBlock
  | ImageBlock
  | FindingsBlock
  | QuoteBlock
  | ListBlock
  | PageBreakBlock
  | DividerBlock;

export const IMAGE_MIME_TYPES = [
  "image/png",
  "image/jpeg",
  "image/webp",
  "image/gif",
  "image/svg+xml",
] as const;

const SEVERITY_RANK: Record<FindingSeverity, number> = {
  info: 0,
  low: 1,
  medium: 2,
  high: 3,
  critical: 4,
};

export function severityRank(severity: FindingSeverity): number {
  return SEVERITY_RANK[severity];
}

export function isFindingSeverity(value: unknown): value is FindingSeverity {
  return (
    typeof value === "string" &&
    FINDING_SEVERITIES.includes(value as FindingSeverity)
  );
}

export function parseFindingSeverity(value: unknown): FindingSeverity {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isFindingSeverity(normalized)) {
    throw new Error(`Unknown finding severity: ${String(value)}`);
  }
  return normalized;
}

export function highestSeverity(
  findings: readonly FindingSummary[],
): FindingSeverity {
  return findings.reduce<FindingSeverity>(
    (best, finding) =>
      severityRank(finding.severity) > severityRank(best)
        ? finding.severity
        : best,
    "info",
  );
}

export function blockLabel(block: ReportBlock): string {
  if (block.kind === "heading") return block.text;
  if (block.kind === "findings") return block.title;
  if (
    block.kind === "table" ||
    block.kind === "code" ||
    block.kind === "image"
  ) {
    return block.caption || BLOCK_LABELS[block.kind];
  }
  if (block.kind === "quote" || block.kind === "paragraph") {
    return truncateText(block.text, 40);
  }
  if (block.kind === "list") return `${block.items.length} items`;
  return BLOCK_LABELS[block.kind];
}

export function blockTextLength(block: ReportBlock): number {
  switch (block.kind) {
    case "heading":
    case "paragraph":
    case "quote":
      return block.text.length;
    case "code":
      return block.code.length;
    case "table":
      return (
        block.columns.join("").length +
        block.rows.reduce((total, row) => total + row.join("").length, 0)
      );
    case "findings":
      return block.findings.reduce(
        (total, finding) =>
          total + finding.title.length + finding.summary.length,
        0,
      );
    case "list":
      return block.items.reduce((total, item) => total + item.length, 0);
    case "image":
      return block.alt.length + block.caption.length;
    default:
      return 0;
  }
}

// ---------------------------------------------------------------------------
// Documents
// ---------------------------------------------------------------------------

export interface Section {
  readonly id: string;
  readonly title: string;
  readonly blocks: readonly ReportBlock[];
  readonly level: number;
  readonly pageBreakBefore: boolean;
}

export interface TemplateSection {
  readonly id: string;
  readonly title: string;
  readonly level: number;
  readonly hint: string;
  readonly required: boolean;
}

export interface CoverPage {
  readonly title: string;
  readonly subtitle: string;
  readonly author: string;
  readonly organization: string;
  readonly classification: string;
  readonly dateLabel: string;
}

export interface ReportTemplate {
  readonly id: string;
  readonly name: string;
  readonly description: string;
  readonly themeId: string;
  readonly layout: PageLayout;
  readonly sections: readonly TemplateSection[];
  readonly widowLines: number;
  readonly orphanLines: number;
  readonly includeCover: boolean;
  readonly includeToc: boolean;
  readonly includeAppendix: boolean;
  readonly appendixTitle: string;
}

export interface ReportDocument {
  readonly id: string;
  readonly title: string;
  readonly subtitle: string;
  readonly author: string;
  readonly organization: string;
  readonly classification: string;
  readonly dateLabel: string;
  readonly templateId: string;
  readonly themeId: string;
  readonly layout: PageLayout;
  readonly cover: CoverPage | null;
  readonly sections: readonly Section[];
  readonly appendix: readonly Section[];
  readonly metadata: Readonly<Record<string, string>>;
  readonly revision: number;
  readonly widowLines: number;
  readonly orphanLines: number;
  readonly includeCover: boolean;
  readonly includeToc: boolean;
  readonly appendixTitle: string;
}

export function makeSection(
  overrides: Partial<Section> & { id: string },
): Section {
  if (!ID_PATTERN.test(overrides.id)) {
    throw new Error(`Invalid section id: ${overrides.id}`);
  }
  const section: Section = {
    title: overrides.id,
    blocks: [],
    level: 1,
    pageBreakBefore: false,
    ...overrides,
  };
  if (section.level < 1 || section.level > 3) {
    throw new Error("Section level must be between 1 and 3");
  }
  if (section.blocks.length > MAX_BLOCKS_PER_SECTION) {
    throw new Error(
      `Sections support at most ${MAX_BLOCKS_PER_SECTION} blocks`,
    );
  }
  return section;
}

export function sectionBlockCount(section: Section): number {
  return section.blocks.length;
}

export function documentBlockCount(document: ReportDocument): number {
  return [...document.sections, ...document.appendix].reduce(
    (total, section) => total + section.blocks.length,
    0,
  );
}

export function documentSectionIds(document: ReportDocument): string[] {
  return [...document.sections, ...document.appendix].map(
    (section) => section.id,
  );
}

export function findSection(
  document: ReportDocument,
  sectionId: string,
): Section | null {
  return (
    [...document.sections, ...document.appendix].find(
      (section) => section.id === sectionId,
    ) ?? null
  );
}

export function coverPage(document: ReportDocument): CoverPage {
  if (document.cover !== null) return document.cover;
  return {
    title: document.title,
    subtitle: document.subtitle,
    author: document.author,
    organization: document.organization,
    classification: document.classification,
    dateLabel: document.dateLabel,
  };
}

export function replaceSection(
  document: ReportDocument,
  section: Section,
): ReportDocument {
  const declared = [...document.sections, ...document.appendix].map(
    (entry) => entry.id,
  );
  if (!declared.includes(section.id)) {
    return { ...document, sections: [...document.sections, section] };
  }
  return {
    ...document,
    sections: document.sections.map((entry) =>
      entry.id === section.id ? section : entry,
    ),
    appendix: document.appendix.map((entry) =>
      entry.id === section.id ? section : entry,
    ),
  };
}

export function removeSection(
  document: ReportDocument,
  sectionId: string,
): ReportDocument {
  return {
    ...document,
    sections: document.sections.filter((entry) => entry.id !== sectionId),
    appendix: document.appendix.filter((entry) => entry.id !== sectionId),
  };
}

export function moveSection(
  document: ReportDocument,
  sectionId: string,
  delta: number,
): ReportDocument {
  const sections = [...document.sections];
  const index = sections.findIndex((entry) => entry.id === sectionId);
  if (index < 0) return document;
  const target = Math.min(sections.length - 1, Math.max(0, index + delta));
  if (target === index) return document;
  const [entry] = sections.splice(index, 1);
  sections.splice(target, 0, entry);
  return { ...document, sections };
}

export function makeCoverPage(
  overrides: Partial<CoverPage> & { title: string },
): CoverPage {
  return {
    subtitle: "",
    author: "",
    organization: "",
    classification: "",
    dateLabel: "",
    ...overrides,
  };
}

// ---------------------------------------------------------------------------
// Pagination
// ---------------------------------------------------------------------------

export const PAGE_KINDS = ["cover", "toc", "content", "appendix"] as const;
export type PageKind = (typeof PAGE_KINDS)[number];

export interface PlacedBlock {
  readonly blockId: string;
  readonly kind: BlockKind;
  readonly lines: number;
  readonly sectionId: string;
  readonly part: number;
  readonly parts: number;
}

export interface ReportPage {
  readonly number: number;
  readonly kind: PageKind;
  readonly blocks: readonly PlacedBlock[];
  readonly capacity: number;
  readonly numbered: boolean;
}

export interface TocEntry {
  readonly sectionId: string;
  readonly title: string;
  readonly page: number;
  readonly level: number;
  readonly appendix: boolean;
}

export interface OverflowNotice {
  readonly blockId: string;
  readonly reason: string;
  readonly lines: number;
  readonly capacity: number;
}

export interface Pagination {
  readonly themeId: string;
  readonly pages: readonly ReportPage[];
  readonly toc: readonly TocEntry[];
  readonly sectionPages: Readonly<Record<string, number>>;
  readonly capacityLines: number;
  readonly totalLines: number;
  readonly overflow: readonly OverflowNotice[];
}

export interface ComposedSection {
  readonly sectionId: string;
  readonly title: string;
  readonly level: number;
  readonly pageKind: PageKind;
  readonly blocks: readonly ReportBlock[];
  readonly pageBreakBefore: boolean;
}

export function pageUsedLines(page: ReportPage): number {
  return page.blocks.reduce((total, block) => total + block.lines, 0);
}

export function pageFillRatio(page: ReportPage): number {
  if (page.capacity <= 0) return 0;
  return pageUsedLines(page) / page.capacity;
}

export function pageByNumber(
  pagination: Pagination,
  number: number,
): ReportPage | null {
  return pagination.pages[number - 1] ?? null;
}

export function pagesOfKind(
  pagination: Pagination,
  kind: PageKind,
): ReportPage[] {
  return pagination.pages.filter((page) => page.kind === kind);
}

export function sectionPage(
  pagination: Pagination,
  sectionId: string,
): number | null {
  return pagination.sectionPages[sectionId] ?? null;
}

// ---------------------------------------------------------------------------
// Validation and API envelopes
// ---------------------------------------------------------------------------

export interface ValidationIssue {
  readonly code: string;
  readonly message: string;
  readonly path: string;
}

export function validationIssue(
  code: string,
  message: string,
  path = "",
): ValidationIssue {
  if (code.trim().length === 0 || message.trim().length === 0) {
    throw new Error("Validation issue code and message cannot be blank");
  }
  return { code, message, path };
}

export function formatIssue(issue: ValidationIssue): string {
  return issue.path
    ? `${issue.path}: ${issue.code} (${issue.message})`
    : `${issue.code}: ${issue.message}`;
}

export function issuesAt(
  issues: readonly ValidationIssue[],
  path: string,
): ValidationIssue[] {
  return issues.filter((issue) => issue.path === path);
}

export function firstIssue(
  issues: readonly ValidationIssue[],
): ValidationIssue | null {
  return issues.length === 0 ? null : issues[0];
}

export interface ApiMeta {
  readonly requestId: string;
  readonly route: string;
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

export interface ApiErrorBody {
  readonly code: string;
  readonly message: string;
  readonly details: Readonly<Record<string, unknown>>;
}

export interface ApiFailure {
  readonly error: ApiErrorBody;
}

export function isApiFailure(value: unknown): value is ApiFailure {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as Record<string, unknown>;
  if (typeof candidate.error !== "object" || candidate.error === null)
    return false;
  const error = candidate.error as Record<string, unknown>;
  return typeof error.code === "string" && typeof error.message === "string";
}

export function isApiEnvelope(value: unknown): value is ApiEnvelope<unknown> {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as Record<string, unknown>;
  return (
    "data" in candidate &&
    typeof candidate.meta === "object" &&
    candidate.meta !== null
  );
}

export function apiMetaFromWire(raw: Record<string, unknown>): ApiMeta {
  return {
    requestId: typeof raw.request_id === "string" ? raw.request_id : "",
    route: typeof raw.route === "string" ? raw.route : "",
    page: typeof raw.page === "number" ? raw.page : 1,
    perPage:
      typeof raw.per_page === "number" ? raw.per_page : DEFAULT_PAGE_LIMIT,
    total: typeof raw.total === "number" ? raw.total : 0,
    etag: typeof raw.etag === "string" ? raw.etag : "",
    version: typeof raw.version === "string" ? raw.version : API_VERSION,
  };
}

export function apiMetaToWire(meta: ApiMeta): Record<string, unknown> {
  return {
    request_id: meta.requestId,
    route: meta.route,
    page: meta.page,
    per_page: meta.perPage,
    total: meta.total,
    etag: meta.etag,
    version: meta.version,
  };
}

// ---------------------------------------------------------------------------
// Export formats
// ---------------------------------------------------------------------------

export const EXPORT_FORMATS = ["markdown", "html", "text"] as const;
export type ExportFormat = (typeof EXPORT_FORMATS)[number];

export const EXPORT_LABELS: Record<ExportFormat, string> = {
  markdown: "Markdown",
  html: "HTML",
  text: "Plain text",
};

export function isExportFormat(value: unknown): value is ExportFormat {
  return (
    typeof value === "string" && EXPORT_FORMATS.includes(value as ExportFormat)
  );
}

export function parseExportFormat(value: unknown): ExportFormat {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  const aliases: Record<string, ExportFormat> = {
    md: "markdown",
    htm: "html",
    txt: "text",
  };
  const resolved = aliases[normalized] ?? normalized;
  if (!isExportFormat(resolved)) {
    throw new Error(`Unknown export format: ${String(value)}`);
  }
  return resolved;
}

// ---------------------------------------------------------------------------
// Generic helpers
// ---------------------------------------------------------------------------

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
    const source = value as Record<string, unknown>;
    const result: { [key: string]: JsonValue } = {};
    for (const key of Object.keys(source).sort()) {
      result[key] = jsonNormalize(source[key]);
    }
    return result;
  }
  return String(value);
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

export function clamp(value: number, minimum: number, maximum: number): number {
  if (!Number.isFinite(value)) return minimum;
  return Math.min(maximum, Math.max(minimum, value));
}

export function clampZoom(value: number): number {
  return clamp(Math.round(value * 100) / 100, MIN_ZOOM, MAX_ZOOM);
}

export function truncateText(value: string, length: number): string {
  if (length < 1) return "";
  return value.length <= length ? value : `${value.slice(0, length - 1)}…`;
}

export function uniqueStrings(values: readonly string[]): string[] {
  return [...new Set(values)];
}

export function formatPageNumber(value: number): string {
  return value.toLocaleString("en-US");
}

export function createEmptyDocument(
  overrides: Partial<ReportDocument> = {},
): ReportDocument {
  return {
    id: "doc-draft",
    title: "Untitled report",
    subtitle: "",
    author: "",
    organization: "",
    classification: "",
    dateLabel: "",
    templateId: "blank-report",
    themeId: "print-classic",
    layout: DEFAULT_LAYOUT,
    cover: null,
    sections: [],
    appendix: [],
    metadata: {},
    revision: 1,
    widowLines: DEFAULT_WIDOW_LINES,
    orphanLines: DEFAULT_ORPHAN_LINES,
    includeCover: true,
    includeToc: true,
    appendixTitle: "Appendix",
    ...overrides,
  };
}
