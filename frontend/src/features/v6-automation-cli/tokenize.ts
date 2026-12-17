/**
 * Shell-like tokenizer for automation command lines.
 *
 * Single quotes are literal, double quotes honour backslash escapes, bare
 * backslashes escape one character, `#` starts a comment only at the start of
 * a word, and `;` or a newline separates commands. Nothing is expanded: the
 * output is data, never a shell program.
 */

import { TokenKind, type Token, type ValidationIssue } from "./types";

export const MAX_ARGV = 4096;
export const MAX_TOKENS = 512;

export const TokenizeCode = {
  UNTERMINATED_QUOTE: "unterminated_quote",
  DANGLING_ESCAPE: "dangling_escape",
  ARGV_TOO_LONG: "argv_too_long",
  TOO_MANY_TOKENS: "too_many_tokens",
} as const;
export type TokenizeCode = (typeof TokenizeCode)[keyof typeof TokenizeCode];

const BARE_ESCAPES: Readonly<Record<string, string>> = {
  "\\": "\\",
  "'": "'",
  '"': '"',
  " ": " ",
  n: "\n",
  r: "\r",
  t: "\t",
  "0": "\0",
  "#": "#",
  ";": ";",
};

const DOUBLE_ESCAPES: Readonly<Record<string, string>> = {
  "\\": "\\",
  '"': '"',
  n: "\n",
  r: "\r",
  t: "\t",
  "0": "\0",
  $: "$",
};

export class TokenizeError extends Error {
  readonly code: TokenizeCode;
  readonly position: number;

  constructor(code: TokenizeCode, message: string, position: number) {
    super(`${message} at position ${position}`);
    this.name = "TokenizeError";
    this.code = code;
    this.position = position;
  }

  get issue(): ValidationIssue {
    return {
      code: this.code,
      message: this.message,
      path: `argv.${this.position}`,
    };
  }
}

function isSeparator(char: string): boolean {
  return char === "\n" || char === ";";
}

function isWhitespace(char: string): boolean {
  return char === " " || char === "\t" || char === "\r";
}

function scanDoubleQuoted(
  text: string,
  start: number,
): { readonly pieces: string[]; readonly next: number } {
  const pieces: string[] = [];
  let index = start + 1;
  while (index < text.length && text[index] !== '"') {
    const char = text[index];
    if (char === "\\") {
      const following = index + 1 < text.length ? text[index + 1] : "";
      if (!following) {
        throw new TokenizeError(
          TokenizeCode.DANGLING_ESCAPE,
          "Dangling escape in double-quoted string",
          index,
        );
      }
      const mapped = DOUBLE_ESCAPES[following];
      pieces.push(mapped !== undefined ? mapped : `\\${following}`);
      index += 2;
      continue;
    }
    pieces.push(char);
    index += 1;
  }
  if (index >= text.length) {
    throw new TokenizeError(
      TokenizeCode.UNTERMINATED_QUOTE,
      "Unterminated double quote",
      start,
    );
  }
  return { pieces, next: index + 1 };
}

export function tokenize(
  text: string,
  options: { readonly maxTokens?: number } = {},
): readonly Token[] {
  if (typeof text !== "string") {
    throw new TypeError("Command line must be a string");
  }
  const maxTokens = options.maxTokens ?? MAX_TOKENS;
  if (!Number.isInteger(maxTokens) || maxTokens < 1) {
    throw new RangeError("maxTokens must be a positive integer");
  }
  if (text.length > MAX_ARGV) {
    throw new TokenizeError(
      TokenizeCode.ARGV_TOO_LONG,
      `Command line exceeds ${MAX_ARGV} characters`,
      0,
    );
  }
  const tokens: Token[] = [];
  let index = 0;
  const emit = (token: Token): void => {
    if (tokens.length >= maxTokens) {
      throw new TokenizeError(
        TokenizeCode.TOO_MANY_TOKENS,
        `Command line exceeds ${maxTokens} tokens`,
        token.position,
      );
    }
    tokens.push(token);
  };
  while (index < text.length) {
    const char = text[index];
    if (isWhitespace(char)) {
      index += 1;
      continue;
    }
    if (isSeparator(char)) {
      emit({
        kind: TokenKind.SEPARATOR,
        value: char,
        raw: char,
        position: index,
        quoted: false,
      });
      index += 1;
      continue;
    }
    if (char === "#") {
      while (index < text.length && text[index] !== "\n") index += 1;
      continue;
    }
    const start = index;
    const buffer: string[] = [];
    let quoted = false;
    while (index < text.length) {
      const current = text[index];
      if (isWhitespace(current) || isSeparator(current)) break;
      if (current === "'") {
        quoted = true;
        index += 1;
        while (index < text.length && text[index] !== "'") {
          buffer.push(text[index]);
          index += 1;
        }
        if (index >= text.length) {
          throw new TokenizeError(
            TokenizeCode.UNTERMINATED_QUOTE,
            "Unterminated single quote",
            start,
          );
        }
        index += 1;
        continue;
      }
      if (current === '"') {
        quoted = true;
        const scanned = scanDoubleQuoted(text, index);
        buffer.push(...scanned.pieces);
        index = scanned.next;
        continue;
      }
      if (current === "\\") {
        if (index + 1 >= text.length) {
          throw new TokenizeError(
            TokenizeCode.DANGLING_ESCAPE,
            "Dangling escape",
            index,
          );
        }
        const following = text[index + 1];
        const mapped = BARE_ESCAPES[following];
        buffer.push(mapped !== undefined ? mapped : following);
        quoted = true;
        index += 2;
        continue;
      }
      buffer.push(current);
      index += 1;
    }
    emit({
      kind: TokenKind.WORD,
      value: buffer.join(""),
      raw: text.slice(start, index),
      position: start,
      quoted,
    });
  }
  return tokens;
}

export function splitCommands(
  tokens: readonly Token[],
): readonly (readonly Token[])[] {
  const commands: Token[][] = [];
  let current: Token[] = [];
  for (const token of tokens) {
    if (token.kind === TokenKind.SEPARATOR) {
      if (current.length > 0) {
        commands.push(current);
        current = [];
      }
      continue;
    }
    current.push(token);
  }
  if (current.length > 0) commands.push(current);
  return commands;
}

export function tokenizeCommands(text: string): readonly (readonly Token[])[] {
  return splitCommands(tokenize(text));
}

const SAFE_WORD = /^[A-Za-z0-9_./:=@%+,^-]+$/;

export function quoteWord(value: string): string {
  if (value === "") return '""';
  if (SAFE_WORD.test(value)) return value;
  const escaped = value
    .replace(/\\/g, "\\\\")
    .replace(/"/g, '\\"')
    .replace(/\$/g, "\\$")
    .replace(/`/g, "\\`")
    .replace(/\n/g, "\\n")
    .replace(/\t/g, "\\t");
  return `"${escaped}"`;
}

export function renderArgv(values: readonly string[]): string {
  return values.map(quoteWord).join(" ");
}

export function commandText(tokens: readonly Token[]): string {
  return renderArgv(
    tokens
      .filter((token) => token.kind === TokenKind.WORD)
      .map((token) => token.value),
  );
}
