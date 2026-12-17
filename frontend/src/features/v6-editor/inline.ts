/**
 * Inline Markdown tokenizer shared by the frontend parser and renderer.
 *
 * The grammar mirrors `src/redscribe/v6/editor/inline.py`: bold, italic,
 * strikethrough, code spans and links, with backslash escapes. Emphasis and
 * links can nest; code spans never do. Unmatched markers stay literal text.
 */

import {
  InlineKind,
  type InlineToken,
  codeToken,
  linkToken,
  markToken,
  plainTokenText,
  textToken,
  tokenChildren,
  tokenText,
} from "./types";

export const ESCAPABLE = new Set(["\\", "`", "*", "_", "~", "[", "]"]);

const MARKERS: readonly [string, InlineKind][] = [
  ["**", InlineKind.BOLD],
  ["__", InlineKind.BOLD],
  ["~~", InlineKind.STRIKETHROUGH],
  ["*", InlineKind.ITALIC],
  ["_", InlineKind.ITALIC],
];

export class InlineError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "InlineError";
  }
}

function isWord(char: string): boolean {
  return /[A-Za-z0-9]/.test(char);
}

function charAt(text: string, position: number): string {
  return position >= 0 && position < text.length ? text[position] : "";
}

function mergeText(tokens: InlineToken[], text: string): void {
  if (!text) return;
  const last = tokens[tokens.length - 1];
  if (last && last.kind === InlineKind.TEXT) {
    tokens[tokens.length - 1] = textToken(tokenText(last) + text);
    return;
  }
  tokens.push(textToken(text));
}

function findClosing(text: string, marker: string, start: number): number {
  let position = start;
  while (position < text.length) {
    if (text[position] === "\\") {
      position += 2;
      continue;
    }
    if (text.startsWith(marker, position)) return position;
    position += 1;
  }
  return -1;
}

function findBracket(text: string, start: number): number {
  let depth = 0;
  let position = start;
  while (position < text.length) {
    const char = text[position];
    if (char === "\\") {
      position += 2;
      continue;
    }
    if (char === "[") depth += 1;
    else if (char === "]") {
      if (depth === 0) return position;
      depth -= 1;
    }
    position += 1;
  }
  return -1;
}

export function tokenizeInline(text: string): InlineToken[] {
  if (typeof text !== "string") {
    throw new InlineError("Inline text must be a string");
  }
  return scan(text);
}

function scan(text: string): InlineToken[] {
  const tokens: InlineToken[] = [];
  let position = 0;
  let literalStart = 0;

  const flush = (end: number): void => {
    if (end > literalStart) {
      mergeText(tokens, text.slice(literalStart, end));
    }
    literalStart = end;
  };

  while (position < text.length) {
    const char = text[position];
    if (char === "\\" && ESCAPABLE.has(charAt(text, position + 1))) {
      flush(position);
      mergeText(tokens, text[position + 1]);
      position += 2;
      literalStart = position;
      continue;
    }
    if (char === "`") {
      flush(position);
      const consumed = readCode(text, position, tokens);
      if (consumed > 0) {
        position += consumed;
        literalStart = position;
        continue;
      }
      position += 1;
      continue;
    }
    if (char === "[") {
      flush(position);
      const consumed = readLink(text, position, tokens);
      if (consumed > 0) {
        position += consumed;
        literalStart = position;
        continue;
      }
      position += 1;
      continue;
    }
    let matched = false;
    for (const [marker, kind] of MARKERS) {
      if (!text.startsWith(marker, position)) continue;
      if (marker === "_" && position > 0 && isWord(text[position - 1])) {
        continue;
      }
      const closing = findClosing(text, marker, position + marker.length);
      if (closing < 0) continue;
      if (marker.startsWith("_")) {
        const following = charAt(text, closing + marker.length);
        if (following && isWord(following)) continue;
      }
      const inner = text.slice(position + marker.length, closing);
      const children = scan(inner);
      if (children.length === 0) continue;
      flush(position);
      tokens.push(markToken(kind, children));
      position = closing + marker.length;
      literalStart = position;
      matched = true;
      break;
    }
    if (matched) continue;
    position += 1;
  }
  flush(text.length);
  return tokens;
}

function readCode(text: string, start: number, tokens: InlineToken[]): number {
  let run = 0;
  while (charAt(text, start + run) === "`") run += 1;
  const fence = "`".repeat(run);
  let closing = text.indexOf(fence, start + run);
  while (closing >= 0 && charAt(text, closing + run) === "`") {
    closing = text.indexOf(fence, closing + run + 1);
  }
  if (closing < 0) return 0;
  let content = text.slice(start + run, closing);
  if (content.length >= 2 && content.startsWith(" ") && content.endsWith(" ")) {
    content = content.slice(1, -1);
  }
  if (!content) return 0;
  tokens.push(codeToken(content));
  return closing + run - start;
}

function readLink(text: string, start: number, tokens: InlineToken[]): number {
  const labelEnd = findBracket(text, start + 1);
  if (labelEnd < 0 || charAt(text, labelEnd + 1) !== "(") return 0;
  let depth = 0;
  let position = labelEnd + 2;
  while (position < text.length) {
    const char = text[position];
    if (char === "\\") {
      position += 2;
      continue;
    }
    if (char === "(") depth += 1;
    else if (char === ")") {
      if (depth === 0) break;
      depth -= 1;
    }
    position += 1;
  }
  if (position >= text.length) return 0;
  const label = text.slice(start + 1, labelEnd);
  let href = text.slice(labelEnd + 2, position).trim();
  if (href.startsWith("<") && href.endsWith(">")) {
    href = href.slice(1, -1).trim();
  }
  if (!href) return 0;
  const children = scan(label);
  if (children.length === 0) return 0;
  tokens.push(linkToken(href, children));
  return position + 1 - start;
}

function escapeText(text: string): string {
  let out = "";
  for (const char of text) {
    if (ESCAPABLE.has(char)) out += "\\";
    out += char;
  }
  return out;
}

function renderCode(text: string): string {
  let longest = 0;
  let run = 0;
  for (const char of text) {
    run = char === "`" ? run + 1 : 0;
    longest = Math.max(longest, run);
  }
  const fence = "`".repeat(longest + 1);
  const padded =
    text.startsWith("`") || text.endsWith("`") ? ` ${text} ` : text;
  return `${fence}${padded}${fence}`;
}

const SAFE_HREF = /^[A-Za-z0-9\-._~:/?#@!$&'+=,;%]*$/;

function renderHref(href: string): string {
  if (href && SAFE_HREF.test(href)) return href;
  return `<${href.replace(/>/g, "%3E")}>`;
}

export function renderInline(tokens: readonly InlineToken[]): string {
  const parts: string[] = [];
  for (const token of tokens) {
    switch (token.kind) {
      case InlineKind.TEXT:
        parts.push(escapeText(tokenText(token)));
        break;
      case InlineKind.CODE:
        parts.push(renderCode(tokenText(token)));
        break;
      case InlineKind.BOLD:
        parts.push(`**${renderInline(tokenChildren(token))}**`);
        break;
      case InlineKind.ITALIC:
        parts.push(`*${renderInline(tokenChildren(token))}*`);
        break;
      case InlineKind.STRIKETHROUGH:
        parts.push(`~~${renderInline(tokenChildren(token))}~~`);
        break;
      case InlineKind.LINK: {
        const children = tokenChildren(token);
        const label =
          children.length > 0
            ? renderInline(children)
            : escapeText(tokenText(token));
        parts.push(`[${label}](${renderHref(token.href ?? "")})`);
        break;
      }
    }
  }
  return parts.join("");
}

export function normalizeInline(tokens: readonly InlineToken[]): InlineToken[] {
  return tokenizeInline(renderInline(tokens));
}

export function inlineText(tokens: readonly InlineToken[]): string {
  return tokens.map(plainTokenText).join("");
}

export function countTokens(tokens: readonly InlineToken[]): number {
  let total = 0;
  for (const token of tokens) {
    total += 1 + countTokens(tokenChildren(token));
  }
  return total;
}
