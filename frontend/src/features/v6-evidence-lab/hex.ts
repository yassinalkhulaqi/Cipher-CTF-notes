import {
  DEFAULT_ROW_WIDTH,
  MAX_ROW_WIDTH,
  MIN_ROW_WIDTH,
  clamp,
  formatOffset,
  type HexDump,
  type HexRow,
} from "./types";

export interface HexOptions {
  readonly offset?: number;
  readonly length?: number | null;
  readonly width?: number;
}

export function clampWidth(width: number): number {
  return clamp(width, MIN_ROW_WIDTH, MAX_ROW_WIDTH);
}

export function sliceBytes(
  bytes: Uint8Array,
  offset = 0,
  length: number | null = null,
): Uint8Array {
  const start = clamp(offset, 0, bytes.length);
  if (length === null) return bytes.slice(start);
  return bytes.slice(start, start + Math.max(0, Math.trunc(length)));
}

export function hexRows(bytes: Uint8Array, options: HexOptions = {}): HexDump {
  const width = clampWidth(options.width ?? DEFAULT_ROW_WIDTH);
  const offset = clamp(options.offset ?? 0, 0, bytes.length);
  const window = sliceBytes(bytes, offset, options.length ?? null);
  const rows: HexRow[] = [];
  for (let start = 0; start < window.length; start += width) {
    rows.push({
      offset: offset + start,
      bytes: [...window.slice(start, start + width)],
      width,
    });
  }
  return { baseOffset: offset, width, total: bytes.length, rows };
}

export function hexPairs(row: HexRow): readonly string[] {
  return row.bytes.map((value) => value.toString(16).padStart(2, "0"));
}

export function asciiGutter(bytes: readonly number[]): string {
  return bytes
    .map((value) =>
      value >= 32 && value <= 126 ? String.fromCharCode(value) : ".",
    )
    .join("");
}

export function paddedHex(row: HexRow): string {
  return hexPairs(row)
    .join(" ")
    .padEnd(row.width * 3 - 1, " ");
}

export function renderHexRow(row: HexRow): string {
  const ascii = asciiGutter(row.bytes).padEnd(row.width, " ");
  return `${formatOffset(row.offset)}  ${paddedHex(row)}  |${ascii}|`;
}

export function renderHexDump(dump: HexDump): string {
  return dump.rows.map(renderHexRow).join("\n");
}

export function rowAtOffset(dump: HexDump, offset: number): HexRow | undefined {
  return dump.rows.find(
    (row) => row.offset <= offset && offset < row.offset + row.bytes.length,
  );
}

export function rowIndexAt(dump: HexDump, offset: number): number {
  return dump.rows.findIndex(
    (row) => row.offset <= offset && offset < row.offset + row.bytes.length,
  );
}

export function byteAtOffset(
  dump: HexDump,
  offset: number,
): number | undefined {
  const row = rowAtOffset(dump, offset);
  if (!row) return undefined;
  return row.bytes[offset - row.offset];
}

export function rowOffsetAt(dump: HexDump, index: number): number {
  const row = dump.rows[clamp(index, 0, Math.max(0, dump.rows.length - 1))];
  return row ? row.offset : dump.baseOffset;
}

export function parseByteRange(
  text: string,
  total: number,
): { offset: number; length: number | null } | null {
  const trimmed = text.trim().toLowerCase();
  if (!trimmed) return null;
  const parse = (part: string): number | null => {
    if (/^0x[0-9a-f]+$/.test(part)) return Number.parseInt(part.slice(2), 16);
    if (/^[0-9]+$/.test(part)) return Number.parseInt(part, 10);
    return null;
  };
  const match = /^([^:+\-]+)(?::([^:]+)|([+-])([^:]+))?$/.exec(trimmed);
  if (!match) return null;
  const start = parse(match[1].trim());
  if (start === null || start > total) return null;
  if (match[2] !== undefined) {
    const end = parse(match[2].trim());
    if (end === null || end < start) return null;
    return { offset: start, length: Math.min(end, total) - start };
  }
  if (match[4] !== undefined) {
    const amount = parse(match[4].trim());
    if (amount === null) return null;
    if (match[3] === "+") {
      return {
        offset: start,
        length: Math.min(amount, Math.max(0, total - start)),
      };
    }
    const end = Math.max(start, amount);
    return { offset: start, length: Math.min(end, total) - start };
  }
  return { offset: start, length: null };
}

export type ByteTone = "zero" | "control" | "printable" | "high";

export function byteTone(value: number): ByteTone {
  if (value === 0) return "zero";
  if (value >= 32 && value <= 126) return "printable";
  if (value < 32 || value === 127) return "control";
  return "high";
}

export function formatHexCell(value: number): string {
  return `0x${value.toString(16).padStart(2, "0")}`;
}

export function pageOffset(
  offset: number,
  width: number,
  pages: number,
): number {
  const stride = clampWidth(width) * Math.max(1, pages);
  return Math.max(0, offset + stride);
}

export function previousPageOffset(
  offset: number,
  width: number,
  pages: number,
): number {
  const stride = clampWidth(width) * Math.max(1, pages);
  return Math.max(0, offset - stride);
}

export function dumpSpan(dump: HexDump): number {
  if (dump.rows.length === 0) return 0;
  const last = dump.rows[dump.rows.length - 1];
  return last.offset + last.bytes.length - dump.baseOffset;
}
