/**
 * Deterministic block measurement for the report studio.
 *
 * Heights are expressed in *body line units*: one unit is one line of body
 * text. A heading that is taller than a body line therefore occupies two or
 * more units. The same wrapping rules are implemented in the Python engine, so
 * the browser preview and the backend pagination agree on line counts.
 */

import {
  bodyLinePt,
  contentHeight,
  contentWidth,
  headingStyle,
  type BlockKind,
  type PageLayout,
  type ReportBlock,
  type Theme,
} from "./types";

export const MIN_COLUMN_CHARS = 4;
export const MIN_IMAGE_LINES = 3;
export const MAX_IMAGE_LINES = 24;
export const CODE_PADDING_LINES = 2;

export interface BlockMeasure {
  readonly blockId: string;
  readonly kind: BlockKind;
  readonly lines: number;
  readonly splittable: boolean;
  readonly keepWithNext: boolean;
}

export function hardWrap(text: string, width: number): string[] {
  const limit = Math.max(1, Math.floor(width));
  if (text === "") return [""];
  const chunks: string[] = [];
  for (let index = 0; index < text.length; index += limit) {
    chunks.push(text.slice(index, index + limit));
  }
  return chunks;
}

export function wrapText(text: string, width: number): string[] {
  const limit = Math.max(1, Math.floor(width));
  const wrapped: string[] = [];
  const sourceLines = text.split(/\r?\n/);
  for (const rawLine of sourceLines) {
    if (rawLine.trim().length === 0) {
      wrapped.push("");
      continue;
    }
    let current = "";
    for (const word of rawLine
      .split(/\s+/)
      .filter((entry) => entry.length > 0)) {
      if (current.length === 0) {
        current = word;
      } else if (current.length + 1 + word.length <= limit) {
        current = `${current} ${word}`;
      } else {
        wrapped.push(current);
        current = word;
      }
    }
    if (current.length > 0) wrapped.push(current);
  }
  const result: string[] = [];
  for (const line of wrapped) {
    if (line.length <= limit) result.push(line);
    else result.push(...hardWrap(line, limit));
  }
  return result.length === 0 ? [""] : result;
}

export function charsPerLine(widthPt: number, fontSize: number): number {
  if (fontSize <= 0) return 1;
  return Math.max(1, Math.floor(widthPt / (fontSize * 0.5)));
}

export function bodyWidthChars(theme: Theme, layout: PageLayout): number {
  return charsPerLine(contentWidth(layout), theme.typography.body.size);
}

export function pageCapacity(theme: Theme, layout: PageLayout): number {
  return Math.max(
    1,
    Math.floor(contentHeight(layout) / bodyLinePt(theme.typography)),
  );
}

function units(points: number, bodyLine: number): number {
  if (bodyLine <= 0) return 1;
  return Math.max(1, Math.ceil(points / bodyLine - 1e-9));
}

function tableRowLines(row: readonly string[], columnChars: number): number {
  if (row.length === 0) return 1;
  return Math.max(1, ...row.map((cell) => wrapText(cell, columnChars).length));
}

export function measureBlock(
  block: ReportBlock,
  theme: Theme,
  layout: PageLayout,
): BlockMeasure {
  const typography = theme.typography;
  const bodyLine = bodyLinePt(typography);
  const width = bodyWidthChars(theme, layout);
  switch (block.kind) {
    case "page_break":
      return {
        blockId: block.blockId,
        kind: block.kind,
        lines: 0,
        splittable: false,
        keepWithNext: false,
      };
    case "heading": {
      const style = headingStyle(typography, block.level);
      const chars = charsPerLine(contentWidth(layout), style.size);
      const lines = wrapText(block.text, chars).length;
      return {
        blockId: block.blockId,
        kind: block.kind,
        lines: units(lines * style.size * style.lineHeight, bodyLine),
        splittable: false,
        keepWithNext: true,
      };
    }
    case "paragraph":
      return {
        blockId: block.blockId,
        kind: block.kind,
        lines: wrapText(block.text, width).length,
        splittable: true,
        keepWithNext: false,
      };
    case "code": {
      const chars = charsPerLine(contentWidth(layout), typography.code.size);
      const sourceLines = block.code
        .split(/\r?\n/)
        .reduce((total, line) => total + hardWrap(line, chars).length, 0);
      const caption = block.caption ? wrapText(block.caption, width).length : 0;
      const total = sourceLines + CODE_PADDING_LINES + caption;
      return {
        blockId: block.blockId,
        kind: block.kind,
        lines: units(
          total * typography.code.size * typography.code.lineHeight,
          bodyLine,
        ),
        splittable: true,
        keepWithNext: false,
      };
    }
    case "table": {
      const columns = Math.max(1, block.columns.length);
      const columnChars = Math.max(
        MIN_COLUMN_CHARS,
        Math.floor((width - (3 * columns + 1)) / columns),
      );
      let lines = tableRowLines(block.columns, columnChars);
      for (const row of block.rows) {
        lines += tableRowLines(row, columnChars);
      }
      if (block.caption) lines += wrapText(block.caption, width).length;
      return {
        blockId: block.blockId,
        kind: block.kind,
        lines: units(
          lines * typography.table.size * typography.table.lineHeight,
          bodyLine,
        ),
        splittable: true,
        keepWithNext: false,
      };
    }
    case "image": {
      const aspect =
        block.widthPx > 0 && block.heightPx > 0
          ? block.widthPx / block.heightPx
          : 16 / 9;
      const placeholder = Math.min(
        MAX_IMAGE_LINES,
        Math.max(
          MIN_IMAGE_LINES,
          Math.round(width / Math.max(0.1, aspect) / 2),
        ),
      );
      const caption = block.caption ? wrapText(block.caption, width).length : 0;
      return {
        blockId: block.blockId,
        kind: block.kind,
        lines: placeholder + caption,
        splittable: false,
        keepWithNext: false,
      };
    }
    case "findings": {
      let lines = 1;
      for (const finding of block.findings) {
        lines += 2;
        if (finding.summary) {
          lines += wrapText(finding.summary, Math.max(8, width - 2)).length;
        }
      }
      if (block.caption) lines += wrapText(block.caption, width).length;
      return {
        blockId: block.blockId,
        kind: block.kind,
        lines: Math.max(1, lines),
        splittable: true,
        keepWithNext: false,
      };
    }
    case "quote": {
      let lines = wrapText(block.text, Math.max(8, width - 2)).length;
      if (block.attribution) lines += 1;
      return {
        blockId: block.blockId,
        kind: block.kind,
        lines,
        splittable: true,
        keepWithNext: false,
      };
    }
    case "list": {
      let lines = 0;
      block.items.forEach((item, index) => {
        const marker = block.ordered ? `${index + 1}.` : "-";
        lines += wrapText(`${marker} ${item}`, width).length;
      });
      return {
        blockId: block.blockId,
        kind: block.kind,
        lines: Math.max(1, lines),
        splittable: true,
        keepWithNext: false,
      };
    }
    case "divider":
      return {
        blockId: block.blockId,
        kind: block.kind,
        lines: 1,
        splittable: false,
        keepWithNext: false,
      };
  }
}

export function measureBlocks(
  blocks: readonly ReportBlock[],
  theme: Theme,
  layout: PageLayout,
): BlockMeasure[] {
  return blocks.map((block) => measureBlock(block, theme, layout));
}

export function totalMeasuredLines(measures: readonly BlockMeasure[]): number {
  return measures.reduce((total, measure) => total + measure.lines, 0);
}
