/**
 * Position-aware tokenizer for the v6 query language.
 *
 * Positions are zero-based UTF-16 code-unit offsets, matching JavaScript
 * string indexing. Lexical failures throw {@link QueryParseError} with a
 * stable code and the offset of the offending span.
 */

import {
  MAX_QUERY_LENGTH,
  PARSE_CODES,
  QueryParseError,
  type ParseCode,
  type ParseError,
  type ScalarValue,
  type Token,
  type TokenKind,
} from "./types";

const IDENT_START = /[A-Za-z_]/;
const IDENT_PART = /[A-Za-z0-9_.-]/;
const DIGIT = /[0-9]/;

const OPERATORS = ["!=", ">=", "<=", "=", "~", ">", "<"] as const;

const KEYWORDS: Readonly<Record<string, TokenKind>> = {
  and: "and",
  or: "or",
  not: "not",
  in: "in",
  true: "boolean",
  false: "boolean",
};

const ESCAPES: Readonly<Record<string, string>> = {
  "\\": "\\",
  '"': '"',
  "'": "'",
  n: "\n",
  r: "\r",
  t: "\t",
  0: "\0",
};

function fail(
  code: ParseCode,
  message: string,
  position: number,
  length = 1,
): never {
  throw new QueryParseError({ code, message, position, length });
}

class Scanner {
  private readonly text: string;
  private position = 0;
  private readonly tokens: Token[] = [];

  constructor(text: string) {
    this.text = text;
  }

  scan(): readonly Token[] {
    while (this.position < this.text.length) {
      const char = this.text[this.position];
      if (/\s/.test(char)) {
        this.position += 1;
        continue;
      }
      if (IDENT_START.test(char)) {
        this.scanWord();
        continue;
      }
      if (
        DIGIT.test(char) ||
        (char === "-" && DIGIT.test(this.text[this.position + 1] ?? ""))
      ) {
        this.scanNumber();
        continue;
      }
      if (char === '"' || char === "'") {
        this.scanString(char);
        continue;
      }
      if (char === "(" || char === ")" || char === ",") {
        const kind: TokenKind =
          char === "(" ? "lparen" : char === ")" ? "rparen" : "comma";
        this.push(kind, char, null, this.position);
        this.position += 1;
        continue;
      }
      const operator = OPERATORS.find((entry) =>
        this.text.startsWith(entry, this.position),
      );
      if (operator !== undefined) {
        this.push("operator", operator, null, this.position);
        this.position += operator.length;
        continue;
      }
      fail(
        PARSE_CODES.unexpectedChar,
        `Unexpected character: ${JSON.stringify(char)}`,
        this.position,
      );
    }
    this.tokens.push({
      kind: "eof",
      text: "",
      value: null,
      position: this.text.length,
      end: this.text.length,
    });
    return this.tokens;
  }

  private push(
    kind: TokenKind,
    text: string,
    value: ScalarValue | null,
    position: number,
  ): void {
    this.tokens.push({
      kind,
      text,
      value,
      position,
      end: position + text.length,
    });
  }

  private scanWord(): void {
    const start = this.position;
    while (
      this.position < this.text.length &&
      IDENT_PART.test(this.text[this.position])
    ) {
      this.position += 1;
    }
    const text = this.text.slice(start, this.position);
    const keyword = KEYWORDS[text.toLowerCase()];
    if (keyword === "boolean") {
      this.push("boolean", text, text.toLowerCase() === "true", start);
      return;
    }
    if (keyword !== undefined) {
      this.push(keyword, text, null, start);
      return;
    }
    this.push("identifier", text, text, start);
  }

  private scanNumber(): void {
    const start = this.position;
    if (this.text[this.position] === "-") this.position += 1;
    while (
      this.position < this.text.length &&
      DIGIT.test(this.text[this.position])
    ) {
      this.position += 1;
    }
    if (this.text[this.position] === ".") {
      if (!DIGIT.test(this.text[this.position + 1] ?? "")) {
        fail(
          PARSE_CODES.invalidNumber,
          "Decimal point must be followed by a digit",
          this.position,
        );
      }
      this.position += 1;
      while (
        this.position < this.text.length &&
        DIGIT.test(this.text[this.position])
      ) {
        this.position += 1;
      }
    }
    const text = this.text.slice(start, this.position);
    this.push("number", text, Number(text), start);
  }

  private scanString(quote: string): void {
    const start = this.position;
    this.position += 1;
    const chunks: string[] = [];
    while (this.position < this.text.length) {
      const char = this.text[this.position];
      if (char === quote) {
        this.position += 1;
        const raw = this.text.slice(start, this.position);
        this.push("string", raw, chunks.join(""), start);
        return;
      }
      if (char === "\\") {
        const escapeAt = this.position;
        this.position += 1;
        if (this.position >= this.text.length) break;
        const escaped = this.text[this.position];
        const decoded = ESCAPES[escaped];
        if (decoded === undefined) {
          fail(
            PARSE_CODES.invalidEscape,
            `Unsupported escape sequence: \\${escaped}`,
            escapeAt,
            2,
          );
        }
        chunks.push(decoded);
        this.position += 1;
        continue;
      }
      chunks.push(char);
      this.position += 1;
    }
    fail(
      PARSE_CODES.unterminated,
      "Unterminated string literal",
      start,
      Math.max(1, this.text.length - start),
    );
  }
}

/** Tokenize an expression, raising on lexical errors. */
export function tokenize(text: string): readonly Token[] {
  if (text.length > MAX_QUERY_LENGTH) {
    fail(
      PARSE_CODES.tooLong,
      `Query exceeds ${MAX_QUERY_LENGTH} characters`,
      0,
      text.length,
    );
  }
  return new Scanner(text).scan();
}

/** Tokenize without raising: return an empty list and the error on failure. */
export function scan(text: string): {
  readonly tokens: readonly Token[];
  readonly error: ParseError | null;
} {
  try {
    return { tokens: tokenize(text), error: null };
  } catch (error) {
    if (error instanceof QueryParseError) {
      return { tokens: [], error: error.asError() };
    }
    throw error;
  }
}
