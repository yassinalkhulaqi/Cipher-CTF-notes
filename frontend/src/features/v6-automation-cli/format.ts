/**
 * Deterministic output formatters for automation command results.
 *
 * Table widths are measured in terminal cells with an East-Asian-width
 * heuristic, JSON is canonical, CSV follows RFC 4180 and Markdown escapes
 * table separators. Every renderer is pure and locale-independent.
 */

import {
  Alignment,
  MAX_TABLE_COLUMNS,
  MAX_TABLE_ROWS,
  OutputFormat,
  canonicalJson,
} from "./types";

export type Cell = unknown;
export type Row = readonly Cell[];
export type Rows = readonly (Row | Readonly<Record<string, Cell>>)[];

const WIDE =
  /[\u1100-\u115f\u2e80-\ua4cf\uac00-\ud7a3\uf900-\ufaff\ufe30-\ufe4f\uff00-\uff60\uffe0-\uffe6]/u;
const ZERO_WIDTH =
  /[\u0300-\u036f\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f\u200b-\u200f]/u;

export function charWidth(char: string): number {
  if (ZERO_WIDTH.test(char)) return 0;
  if (WIDE.test(char)) return 2;
  const code = char.codePointAt(0) ?? 0;
  if (code < 32 || (code >= 0x7f && code < 0xa0)) return 0;
  return 1;
}

export function displayWidth(text: string): number {
  let width = 0;
  for (const char of text) width += charWidth(char);
  return width;
}

export function truncate(
  text: string,
  width: number,
  ellipsis = "\u2026",
): string {
  if (width <= 0) return "";
  if (displayWidth(text) <= width) return text;
  const marker = displayWidth(ellipsis) < width ? ellipsis : "";
  const budget = width - displayWidth(marker);
  let used = 0;
  const kept: string[] = [];
  for (const char of text) {
    const size = charWidth(char);
    if (used + size > budget) break;
    kept.push(char);
    used += size;
  }
  return kept.join("") + marker;
}

export function pad(
  text: string,
  width: number,
  align: Alignment | string = Alignment.LEFT,
): string {
  const gap = Math.max(0, width - displayWidth(text));
  if (align === Alignment.RIGHT) return " ".repeat(gap) + text;
  if (align === Alignment.CENTER) {
    const left = Math.floor(gap / 2);
    return " ".repeat(left) + text + " ".repeat(gap - left);
  }
  return text + " ".repeat(gap);
}

export function renderCell(value: Cell): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "boolean") return value ? "true" : "false";
  if (typeof value === "number") {
    return Number.isInteger(value) ? String(value) : String(value);
  }
  return String(value);
}

export interface NormalizedRows {
  readonly headers: readonly string[];
  readonly rows: readonly (readonly string[])[];
}

export function normalizeRows(
  headers: readonly string[],
  rows: Rows,
): NormalizedRows {
  if (headers.length === 0) throw new Error("At least one column is required");
  if (headers.length > MAX_TABLE_COLUMNS) {
    throw new Error(`At most ${MAX_TABLE_COLUMNS} columns are supported`);
  }
  if (new Set(headers).size !== headers.length) {
    throw new Error("Column names must be unique");
  }
  if (rows.length > MAX_TABLE_ROWS) {
    throw new Error(`At most ${MAX_TABLE_ROWS} rows are supported`);
  }
  const rendered: string[][] = [];
  rows.forEach((row, index) => {
    if (Array.isArray(row)) {
      if (row.length !== headers.length) {
        throw new Error(
          `Row ${index} has ${row.length} cells for ${headers.length} columns`,
        );
      }
      rendered.push(row.map(renderCell));
      return;
    }
    const record = row as Readonly<Record<string, Cell>>;
    const unknown = Object.keys(record).filter((key) => !headers.includes(key));
    if (unknown.length > 0) {
      throw new Error(
        `Row ${index} has unknown columns: ${unknown.sort().join(", ")}`,
      );
    }
    rendered.push(headers.map((header) => renderCell(record[header])));
  });
  return { headers: [...headers], rows: rendered };
}

export interface TableOptions {
  readonly align?: readonly (Alignment | string)[];
  readonly maxWidth?: number;
}

export const MAX_TABLE_WIDTH = 240;

export function formatTable(
  headers: readonly string[],
  rows: Rows,
  options: TableOptions = {},
): string {
  const { headers: head, rows: body } = normalizeRows(headers, rows);
  const limit =
    options.maxWidth && options.maxWidth > 0
      ? Math.min(options.maxWidth, MAX_TABLE_WIDTH)
      : MAX_TABLE_WIDTH;
  const all = [head, ...body];
  const widths = head.map((_, column) =>
    Math.min(Math.max(...all.map((row) => displayWidth(row[column]))), limit),
  );
  const alignments = head.map(
    (_, index) => options.align?.[index] ?? Alignment.LEFT,
  );
  const lines: string[] = [];
  all.forEach((row, position) => {
    const cells = row.map((value, column) =>
      pad(truncate(value, widths[column]), widths[column], alignments[column]),
    );
    lines.push(cells.join("  ").trimEnd());
    if (position === 0 && body.length > 0) {
      lines.push(
        widths
          .map((width) => "-".repeat(width))
          .join("  ")
          .trimEnd(),
      );
    }
  });
  return lines.join("\n");
}

function csvField(value: string, delimiter: string): string {
  const needsQuote =
    value.includes(delimiter) ||
    value.includes('"') ||
    value.includes("\n") ||
    value.includes("\r") ||
    value !== value.trim();
  if (!needsQuote) return value;
  return `"${value.replace(/"/g, '""')}"`;
}

export function formatCsv(
  headers: readonly string[],
  rows: Rows,
  delimiter = ",",
): string {
  if (!delimiter) throw new Error("Delimiter cannot be blank");
  const { headers: head, rows: body } = normalizeRows(headers, rows);
  const lines = [
    head.map((value) => csvField(value, delimiter)).join(delimiter),
  ];
  for (const row of body) {
    lines.push(row.map((value) => csvField(value, delimiter)).join(delimiter));
  }
  return lines.join("\n");
}

function markdownField(value: string): string {
  return value
    .replace(/\\/g, "\\\\")
    .replace(/\|/g, "\\|")
    .replace(/\n/g, "<br>")
    .replace(/\r/g, "");
}

export function formatMarkdown(headers: readonly string[], rows: Rows): string {
  const { headers: head, rows: body } = normalizeRows(headers, rows);
  const lines = [
    `| ${head.map(markdownField).join(" | ")} |`,
    `| ${head.map(() => "---").join(" | ")} |`,
  ];
  for (const row of body) {
    lines.push(`| ${row.map(markdownField).join(" | ")} |`);
  }
  return lines.join("\n");
}

export function formatJson(headers: readonly string[], rows: Rows): string {
  const { headers: head, rows: body } = normalizeRows(headers, rows);
  const records = body.map((row) =>
    Object.fromEntries(row.map((value, index) => [head[index], value])),
  );
  return canonicalJson(records);
}

function plainField(value: string): string {
  if (value && !/\s/.test(value) && !value.includes("=")) return value;
  return canonicalJson(value);
}

export function formatPlain(headers: readonly string[], rows: Rows): string {
  const { headers: head, rows: body } = normalizeRows(headers, rows);
  return body
    .map((row) =>
      row
        .map((value, index) => `${head[index]}=${plainField(value)}`)
        .join(" "),
    )
    .join("\n");
}

export function formatOutput(
  headers: readonly string[],
  rows: Rows,
  outputFormat: OutputFormat | string,
  options: TableOptions = {},
): string {
  switch (outputFormat) {
    case OutputFormat.JSON:
      return formatJson(headers, rows);
    case OutputFormat.CSV:
      return formatCsv(headers, rows);
    case OutputFormat.MARKDOWN:
      return formatMarkdown(headers, rows);
    case OutputFormat.PLAIN:
      return formatPlain(headers, rows);
    case OutputFormat.TABLE:
      return formatTable(headers, rows, options);
    default:
      throw new Error(`Unknown output format: ${String(outputFormat)}`);
  }
}

export function formatKeyValues(
  values: Readonly<Record<string, unknown>>,
): string {
  const keys = Object.keys(values).sort();
  const width = Math.max(0, ...keys.map((key) => displayWidth(key)));
  return keys
    .map((key) => `${pad(key, width)}  ${renderCell(values[key])}`)
    .join("\n");
}
