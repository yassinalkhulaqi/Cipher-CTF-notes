/**
 * Canonical Markdown codec for the frontend editor model.
 *
 * Mirrors `src/redscribe/v6/editor/markdown.py`: parsing produces blocks,
 * rendering produces canonical Markdown, and `parse(render(document))` equals
 * `normalizeDocument(document)` for every supported construct.
 */

import { renderInline, tokenizeInline } from "./inline";
import {
  BlockKind,
  CalloutTone,
  MAX_INDENT,
  attribute,
  blockIsEmpty,
  clamp,
  createBlock,
  isCalloutTone,
  isRichKind,
  type BlockDocument,
  type EditorBlock,
  type InlineToken,
} from "./types";

const FENCE_OPEN = /^ {0,3}(`{3,})([A-Za-z0-9_+.-]*)\s*$/;
const FENCE_CLOSE = /^ {0,3}(`{3,})\s*$/;
const HEADING = /^(#{1,6})\s+(.*)$/;
const LIST = /^( {0,24})([-*+]|\d{1,9}[.)])(?:\s+\[( |x|X)\])?\s+(.*)$/;
const QUOTE = /^ {0,3}>\s?(.*)$/;
const DIVIDER = /^ {0,3}(?:-{3,}|\*{3,}|_{3,})\s*$/;
const CALLOUT = /^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*$/i;
const CELL_SEPARATOR = /^:?-{2,}:?$/;

export class MarkdownError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "MarkdownError";
  }
}

function singleLine(text: string): string {
  return text.replace(/\r/g, " ").replace(/\n/g, " ").replace(/\t/g, " ");
}

function inlineMarkdown(tokens: readonly InlineToken[]): string {
  return singleLine(renderInline(tokens));
}

function isBlockStart(line: string): boolean {
  if (!line) return false;
  if (line.startsWith("|")) return true;
  return (
    FENCE_OPEN.test(line) ||
    HEADING.test(line) ||
    QUOTE.test(line) ||
    LIST.test(line) ||
    DIVIDER.test(line)
  );
}

function guardStart(rendered: string): string {
  return isBlockStart(rendered) ? `\\${rendered}` : rendered;
}

function unguard(line: string): string {
  if (line.startsWith("\\") && isBlockStart(line.slice(1))) {
    return line.slice(1);
  }
  return line;
}

export function splitTableRow(line: string): string[] {
  let text = line.trim();
  if (text.startsWith("|")) text = text.slice(1);
  if (text.endsWith("|") && !text.endsWith("\\|")) text = text.slice(0, -1);
  const cells: string[] = [];
  let current = "";
  let escaped = false;
  for (const char of text) {
    if (escaped) {
      current += char;
      escaped = false;
    } else if (char === "\\") {
      escaped = true;
      current += "\\";
    } else if (char === "|") {
      cells.push(current.trim());
      current = "";
    } else {
      current += char;
    }
  }
  if (escaped) current += "\\";
  cells.push(current.trim());
  return cells.map(unescapeCell);
}

function unescapeCell(cell: string): string {
  let out = "";
  let position = 0;
  while (position < cell.length) {
    const char = cell[position];
    if (
      char === "\\" &&
      position + 1 < cell.length &&
      "|\\".includes(cell[position + 1])
    ) {
      out += cell[position + 1];
      position += 2;
      continue;
    }
    out += char;
    position += 1;
  }
  return out;
}

function escapeCell(cell: string): string {
  return singleLine(cell).replace(/\\/g, "\\\\").replace(/\|/g, "\\|");
}

function isTableSeparator(line: string, columns: number): boolean {
  if (columns < 1 || !line.includes("|")) return false;
  const cells = splitTableRow(line);
  return (
    cells.length === columns && cells.every((cell) => CELL_SEPARATOR.test(cell))
  );
}

function longestBacktickRun(text: string): number {
  let longest = 0;
  let run = 0;
  for (const char of text) {
    run = char === "`" ? run + 1 : 0;
    longest = Math.max(longest, run);
  }
  return longest;
}

interface ParseState {
  counter: number;
  prefix: string;
}

function nextId(state: ParseState): string {
  state.counter += 1;
  return `${state.prefix}${state.counter}`;
}

export function parseMarkdown(
  text: string,
  options: { title?: string; idPrefix?: string; revision?: number } = {},
): BlockDocument {
  if (typeof text !== "string") {
    throw new MarkdownError("Markdown input must be a string");
  }
  const prefix = options.idPrefix ?? "b";
  if (!/^[A-Za-z][A-Za-z0-9_-]{0,31}$/.test(prefix)) {
    throw new MarkdownError(`Invalid id prefix: ${JSON.stringify(prefix)}`);
  }
  const lines = text.replace(/\r\n/g, "\n").replace(/\r/g, "\n").split("\n");
  const blocks: EditorBlock[] = [];
  const state: ParseState = { counter: 0, prefix };
  let paragraph: string[] = [];

  const flush = (): void => {
    if (paragraph.length === 0) return;
    const joined = paragraph.join(" ").trim();
    paragraph = [];
    if (!joined) return;
    blocks.push(
      createBlock(nextId(state), BlockKind.PARAGRAPH, {
        inlines: tokenizeInline(joined),
      }),
    );
  };

  let position = 0;
  while (position < lines.length) {
    const line = lines[position];
    if (!line.trim()) {
      flush();
      position += 1;
      continue;
    }
    const fence = FENCE_OPEN.exec(line);
    if (fence) {
      flush();
      const marker = fence[1];
      const language = fence[2];
      position += 1;
      const codeLines: string[] = [];
      let closed = false;
      while (position < lines.length) {
        const closing = FENCE_CLOSE.exec(lines[position]);
        if (closing && closing[1].length >= marker.length) {
          position += 1;
          closed = true;
          break;
        }
        codeLines.push(lines[position]);
        position += 1;
      }
      if (
        !closed &&
        codeLines.length > 0 &&
        codeLines[codeLines.length - 1] === ""
      ) {
        codeLines.pop();
      }
      blocks.push(
        createBlock(nextId(state), BlockKind.CODE, {
          literal: codeLines.join("\n"),
          attributes: { language },
        }),
      );
      continue;
    }
    const heading = HEADING.exec(line);
    if (heading) {
      flush();
      blocks.push(
        createBlock(nextId(state), BlockKind.HEADING, {
          inlines: tokenizeInline(heading[2].trim()),
          attributes: { level: heading[1].length },
        }),
      );
      position += 1;
      continue;
    }
    const quote = QUOTE.exec(line);
    if (quote) {
      flush();
      const contentLines: string[] = [];
      while (position < lines.length) {
        const current = QUOTE.exec(lines[position]);
        if (!current) break;
        contentLines.push(current[1]);
        position += 1;
      }
      blocks.push(quoteBlock(contentLines, nextId(state)));
      continue;
    }
    if (line.trimStart().startsWith("|") && position + 1 < lines.length) {
      const header = splitTableRow(line);
      if (isTableSeparator(lines[position + 1], header.length)) {
        flush();
        position += 2;
        const rows: string[][] = [];
        while (position < lines.length) {
          const candidate = lines[position];
          if (!candidate.trim() || !candidate.includes("|")) break;
          if (FENCE_OPEN.test(candidate) || HEADING.test(candidate)) break;
          rows.push(resizeRow(splitTableRow(candidate), header.length));
          position += 1;
        }
        blocks.push(
          createBlock(nextId(state), BlockKind.TABLE, {
            attributes: { columns: header, rows },
          }),
        );
        continue;
      }
    }
    if (DIVIDER.test(line)) {
      flush();
      blocks.push(createBlock(nextId(state), BlockKind.DIVIDER));
      position += 1;
      continue;
    }
    const item = LIST.exec(line);
    if (item) {
      flush();
      const spaces = item[1].length;
      const marker = item[2];
      const checkbox = item[3];
      const content = item[4];
      blocks.push(
        createBlock(nextId(state), BlockKind.LIST_ITEM, {
          inlines: tokenizeInline(content),
          attributes: {
            ordered: /^\d/.test(marker),
            checked:
              checkbox === undefined ? null : checkbox.toLowerCase() === "x",
            indent: clamp(Math.floor(spaces / 2), 0, MAX_INDENT),
          },
        }),
      );
      position += 1;
      continue;
    }
    paragraph.push(unguard(line).trim());
    position += 1;
  }
  flush();
  return {
    blocks,
    title: options.title ?? "",
    revision: options.revision ?? 0,
  };
}

function quoteBlock(lines: readonly string[], blockId: string): EditorBlock {
  if (lines.length > 0) {
    const tone = CALLOUT.exec(lines[0].trim());
    if (tone && isCalloutTone(tone[1].toLowerCase())) {
      const body = lines
        .slice(1)
        .map((part) => part.trim())
        .join(" ")
        .trim();
      return createBlock(blockId, BlockKind.CALLOUT, {
        inlines: body ? tokenizeInline(body) : [],
        attributes: { tone: tone[1].toLowerCase() as CalloutTone },
      });
    }
  }
  const body = lines
    .map((part) => part.trim())
    .join(" ")
    .trim();
  return createBlock(blockId, BlockKind.QUOTE, {
    inlines: body ? tokenizeInline(body) : [],
  });
}

function resizeRow(cells: readonly string[], width: number): string[] {
  const values = cells.slice(0, width);
  while (values.length < width) values.push("");
  return [...values];
}

function renderListItem(
  block: EditorBlock,
  counters: Map<number, number>,
): string {
  const indent = numberFromAttribute(block, "indent", 0);
  for (const level of [...counters.keys()]) {
    if (level > indent) counters.delete(level);
  }
  const ordered = attribute<boolean>(block, "ordered", false);
  let marker = "-";
  if (ordered) {
    const next = (counters.get(indent) ?? 0) + 1;
    counters.set(indent, next);
    marker = `${next}.`;
  } else {
    counters.delete(indent);
  }
  const checked = attribute<boolean | null>(block, "checked", null);
  const box = checked === true ? "[x] " : checked === false ? "[ ] " : "";
  const body = `${"  ".repeat(indent)}${marker} ${box}${inlineMarkdown(block.inlines)}`;
  return body.replace(/\s+$/, "");
}

function numberFromAttribute(
  block: EditorBlock,
  name: string,
  fallback: number,
): number {
  const value = block.attributes[name];
  return typeof value === "number" ? value : fallback;
}

export function renderBlock(
  block: EditorBlock,
  counters: Map<number, number> = new Map(),
): string {
  switch (block.kind) {
    case BlockKind.PARAGRAPH:
      return guardStart(inlineMarkdown(block.inlines));
    case BlockKind.HEADING: {
      const level = clamp(numberFromAttribute(block, "level", 1), 1, 6);
      return `${"#".repeat(level)} ${inlineMarkdown(block.inlines)}`.replace(
        /\s+$/,
        "",
      );
    }
    case BlockKind.LIST_ITEM:
      return renderListItem(block, counters);
    case BlockKind.CODE: {
      const language = attribute<string>(block, "language", "");
      const fence = "`".repeat(
        Math.max(3, longestBacktickRun(block.literal) + 1),
      );
      const opening = `${fence}${language}`;
      if (!block.literal) return `${opening}\n${fence}`;
      return `${opening}\n${block.literal}\n${fence}`;
    }
    case BlockKind.QUOTE: {
      const content = inlineMarkdown(block.inlines);
      return content ? `> ${content}`.replace(/\s+$/, "") : ">";
    }
    case BlockKind.CALLOUT: {
      const tone = isCalloutTone(block.attributes.tone)
        ? block.attributes.tone
        : CalloutTone.NOTE;
      const header = `> [!${tone.toUpperCase()}]`;
      const content = inlineMarkdown(block.inlines);
      return content ? `${header}\n> ${content}`.replace(/\s+$/, "") : header;
    }
    case BlockKind.TABLE: {
      const columns = attribute<unknown[]>(block, "columns", []).map((cell) =>
        String(cell),
      );
      if (columns.length === 0) return "";
      const rows = attribute<unknown[][]>(block, "rows", []);
      const lines = [
        `| ${columns.map(escapeCell).join(" | ")} |`,
        `| ${columns.map(() => "---").join(" | ")} |`,
      ];
      for (const row of rows) {
        const padded = resizeRow(
          row.map((cell) => String(cell)),
          columns.length,
        );
        lines.push(`| ${padded.map(escapeCell).join(" | ")} |`);
      }
      return lines.join("\n");
    }
    case BlockKind.DIVIDER:
      return "---";
    default:
      throw new MarkdownError(`Unsupported block kind: ${String(block.kind)}`);
  }
}

function representable(block: EditorBlock): boolean {
  if (block.kind === BlockKind.TABLE) {
    return attribute<unknown[]>(block, "columns", []).length > 0;
  }
  if (isRichKind(block.kind)) {
    return !blockIsEmpty(block);
  }
  return true;
}

export function renderMarkdown(document: BlockDocument): string {
  const parts: string[] = [];
  const counters = new Map<number, number>();
  for (const block of document.blocks) {
    if (!representable(block)) continue;
    const rendered = renderBlock(block, counters);
    if (rendered) parts.push(rendered);
  }
  return parts.join("\n\n");
}

export function normalizeDocument(document: BlockDocument): BlockDocument {
  return {
    ...document,
    blocks: document.blocks.filter(representable),
  };
}

export function documentFromMarkdown(text: string, title = ""): BlockDocument {
  return normalizeDocument(parseMarkdown(text, { title }));
}

export function documentToMarkdown(document: BlockDocument): string {
  const rendered = renderMarkdown(document);
  return rendered ? `${rendered}\n` : "";
}

export function codeFence(literal: string, language = ""): string {
  const fence = "`".repeat(Math.max(3, longestBacktickRun(literal) + 1));
  const opening = `${fence}${language}`;
  return literal ? `${opening}\n${literal}\n${fence}` : `${opening}\n${fence}`;
}
