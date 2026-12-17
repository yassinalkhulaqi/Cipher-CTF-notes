/**
 * A small, safe when-clause expression language.
 *
 * Dotted field references over a context record, `==`/`!=` comparisons,
 * bare-field truthiness, `&&`, `||`, `!` and parentheses. Expressions are
 * tokenized into an immutable AST and evaluated with plain values; nothing is
 * passed to `eval`.
 */

import {
  MAX_WHEN_LENGTH,
  canonicalJson,
  validationIssue,
  type ValidationIssue,
} from "./types";

export const WHEN_INVALID = "invalid_when";
export const WHEN_UNEXPECTED = "unexpected_token";
export const WHEN_MISSING = "missing_operand";
export const WHEN_UNBALANCED = "unbalanced_parenthesis";
export const WHEN_TRAILING = "trailing_input";
export const WHEN_TOO_LONG = "when_too_long";

export interface WhenToken {
  readonly kind: string;
  readonly text: string;
  readonly value: unknown;
  readonly position: number;
}

export type WhenNode =
  | { readonly type: "literal"; readonly value: boolean }
  | { readonly type: "field"; readonly path: readonly string[] }
  | {
      readonly type: "comparison";
      readonly path: readonly string[];
      readonly operator: "==" | "!=";
      readonly value: unknown;
    }
  | { readonly type: "not"; readonly operand: WhenNode }
  | { readonly type: "and"; readonly left: WhenNode; readonly right: WhenNode }
  | { readonly type: "or"; readonly left: WhenNode; readonly right: WhenNode };

export type WhenContext = Readonly<Record<string, unknown>>;

export class WhenError extends Error {
  readonly code: string;
  readonly position: number;

  constructor(code: string, message: string, position = 0) {
    super(message);
    this.name = "WhenError";
    this.code = code;
    this.position = position;
  }

  asIssue(path = "when"): ValidationIssue {
    return validationIssue(this.code, this.message, path);
  }
}

const IDENT = /[A-Za-z_][A-Za-z0-9_-]*/y;
const NUMBER = /-?\d+(?:\.\d+)?/y;
const OPERATORS: readonly (readonly [string, string])[] = [
  ["==", "eq"],
  ["!=", "ne"],
  ["&&", "and"],
  ["||", "or"],
  ["!", "not"],
  ["(", "lparen"],
  [")", "rparen"],
  [".", "dot"],
];

export function tokenizeWhen(text: string): WhenToken[] {
  if (typeof text !== "string") {
    throw new WhenError(WHEN_INVALID, "When clause must be text", 0);
  }
  const tokens: WhenToken[] = [];
  let position = 0;
  while (position < text.length) {
    const char = text[position];
    if (/\s/.test(char)) {
      position += 1;
      continue;
    }
    const operator = OPERATORS.find(([symbol]) =>
      text.startsWith(symbol, position),
    );
    if (operator !== undefined) {
      tokens.push({
        kind: operator[1],
        text: operator[0],
        value: operator[0],
        position,
      });
      position += operator[0].length;
      continue;
    }
    if (char === "'" || char === '"') {
      const closing = text.indexOf(char, position + 1);
      if (closing < 0) {
        throw new WhenError(
          WHEN_INVALID,
          `Unterminated string at position ${position}`,
          position,
        );
      }
      const literal = text.slice(position + 1, closing);
      tokens.push({
        kind: "string",
        text: literal,
        value: literal,
        position,
      });
      position = closing + 1;
      continue;
    }
    NUMBER.lastIndex = position;
    const number = NUMBER.exec(text);
    if (number !== null && (/\d/.test(char) || char === "-")) {
      const raw = number[0];
      tokens.push({
        kind: "number",
        text: raw,
        value: raw.includes(".")
          ? Number.parseFloat(raw)
          : Number.parseInt(raw, 10),
        position,
      });
      position = number.index + raw.length;
      continue;
    }
    IDENT.lastIndex = position;
    const ident = IDENT.exec(text);
    if (ident !== null) {
      const word = ident[0];
      const lowered = word.toLowerCase();
      if (lowered === "true" || lowered === "false") {
        tokens.push({
          kind: "boolean",
          text: word,
          value: lowered === "true",
          position,
        });
      } else if (lowered === "null") {
        tokens.push({ kind: "null", text: word, value: null, position });
      } else {
        tokens.push({ kind: "ident", text: word, value: word, position });
      }
      position = ident.index + word.length;
      continue;
    }
    throw new WhenError(
      WHEN_INVALID,
      `Unexpected character ${JSON.stringify(char)} at position ${position}`,
      position,
    );
  }
  tokens.push({ kind: "end", text: "", value: null, position: text.length });
  return tokens;
}

class WhenParser {
  private readonly tokens: readonly WhenToken[];
  private index = 0;

  constructor(tokens: readonly WhenToken[]) {
    this.tokens = tokens;
  }

  private get current(): WhenToken {
    return this.tokens[this.index];
  }

  private advance(): WhenToken {
    const token = this.current;
    if (token.kind !== "end") this.index += 1;
    return token;
  }

  private expect(kind: string): WhenToken {
    const token = this.current;
    if (token.kind !== kind) {
      throw new WhenError(
        WHEN_UNEXPECTED,
        `Expected ${kind}, found ${token.text || "end of input"}`,
        token.position,
      );
    }
    return this.advance();
  }

  parse(): WhenNode {
    const node = this.parseOr();
    const trailing = this.current;
    if (trailing.kind !== "end") {
      throw new WhenError(
        WHEN_TRAILING,
        `Unexpected trailing token: ${trailing.text}`,
        trailing.position,
      );
    }
    return node;
  }

  private parseOr(): WhenNode {
    let node = this.parseAnd();
    while (this.current.kind === "or") {
      this.advance();
      node = { type: "or", left: node, right: this.parseAnd() };
    }
    return node;
  }

  private parseAnd(): WhenNode {
    let node = this.parseUnary();
    while (this.current.kind === "and") {
      this.advance();
      node = { type: "and", left: node, right: this.parseUnary() };
    }
    return node;
  }

  private parseUnary(): WhenNode {
    if (this.current.kind === "not") {
      this.advance();
      return { type: "not", operand: this.parseUnary() };
    }
    return this.parsePrimary();
  }

  private parsePrimary(): WhenNode {
    const token = this.current;
    if (token.kind === "lparen") {
      this.advance();
      const node = this.parseOr();
      if (this.current.kind !== "rparen") {
        throw new WhenError(
          WHEN_UNBALANCED,
          "Missing closing parenthesis",
          token.position,
        );
      }
      this.advance();
      return node;
    }
    if (token.kind === "rparen") {
      throw new WhenError(WHEN_UNEXPECTED, "Unexpected ')'", token.position);
    }
    if (token.kind === "ident") {
      return this.parseOperand();
    }
    if (token.kind === "boolean") {
      this.advance();
      return { type: "literal", value: token.value === true };
    }
    throw new WhenError(
      WHEN_MISSING,
      `Expected a field or literal, found ${token.text || "end of input"}`,
      token.position,
    );
  }

  private parseOperand(): WhenNode {
    const path: string[] = [this.expect("ident").text];
    while (this.current.kind === "dot") {
      this.advance();
      path.push(this.expect("ident").text);
    }
    if (this.current.kind === "eq" || this.current.kind === "ne") {
      const operator = this.advance().kind;
      return {
        type: "comparison",
        path,
        operator: operator === "eq" ? "==" : "!=",
        value: this.parseValue(),
      };
    }
    return { type: "field", path };
  }

  private parseValue(): unknown {
    const token = this.current;
    if (
      token.kind === "string" ||
      token.kind === "number" ||
      token.kind === "boolean" ||
      token.kind === "null"
    ) {
      this.advance();
      return token.value;
    }
    if (token.kind === "ident") {
      this.advance();
      return token.text;
    }
    throw new WhenError(
      WHEN_MISSING,
      `Expected a comparison value, found ${token.text || "end of input"}`,
      token.position,
    );
  }
}

export function parseWhen(text: string): WhenNode {
  if (typeof text !== "string") {
    throw new WhenError(WHEN_INVALID, "When clause must be text", 0);
  }
  const stripped = text.trim();
  if (stripped.length === 0) {
    return { type: "literal", value: true };
  }
  if (stripped.length > MAX_WHEN_LENGTH) {
    throw new WhenError(
      WHEN_TOO_LONG,
      `When clause exceeds ${MAX_WHEN_LENGTH} characters`,
      0,
    );
  }
  return new WhenParser(tokenizeWhen(stripped)).parse();
}

export function resolveField(
  context: WhenContext,
  path: readonly string[],
): unknown {
  let current: unknown = context;
  for (const segment of path) {
    if (typeof current !== "object" || current === null) {
      return undefined;
    }
    current = (current as Record<string, unknown>)[segment];
  }
  return current;
}

export function truthy(value: unknown): boolean {
  if (value === null || value === undefined || value === false) return false;
  if (typeof value === "number") return value !== 0;
  if (typeof value === "string" || Array.isArray(value))
    return value.length > 0;
  if (typeof value === "object") return Object.keys(value).length > 0;
  return true;
}

function valuesEqual(left: unknown, right: unknown): boolean {
  return canonicalJson(left) === canonicalJson(right);
}

export function evaluateWhen(
  node: WhenNode | string,
  context: WhenContext = {},
): boolean {
  const resolved = typeof node === "string" ? parseWhen(node) : node;
  switch (resolved.type) {
    case "literal":
      return resolved.value;
    case "field":
      return truthy(resolveField(context, resolved.path));
    case "comparison": {
      const equal = valuesEqual(
        resolveField(context, resolved.path),
        resolved.value,
      );
      return resolved.operator === "==" ? equal : !equal;
    }
    case "not":
      return !evaluateWhen(resolved.operand, context);
    case "and":
      return (
        evaluateWhen(resolved.left, context) &&
        evaluateWhen(resolved.right, context)
      );
    case "or":
      return (
        evaluateWhen(resolved.left, context) ||
        evaluateWhen(resolved.right, context)
      );
  }
}

export function describeWhen(node: WhenNode | string): string {
  const resolved = typeof node === "string" ? parseWhen(node) : node;
  switch (resolved.type) {
    case "literal":
      return resolved.value ? "true" : "false";
    case "field":
      return resolved.path.join(".");
    case "comparison":
      return `${resolved.path.join(".")} ${resolved.operator} ${canonicalJson(resolved.value)}`;
    case "not":
      return `!(${describeWhen(resolved.operand)})`;
    case "and":
      return `(${describeWhen(resolved.left)} && ${describeWhen(resolved.right)})`;
    case "or":
      return `(${describeWhen(resolved.left)} || ${describeWhen(resolved.right)})`;
  }
}

export function collectWhenFields(node: WhenNode | string): string[] {
  const resolved = typeof node === "string" ? parseWhen(node) : node;
  const found = new Set<string>();
  const walk = (entry: WhenNode): void => {
    switch (entry.type) {
      case "field":
      case "comparison":
        found.add(entry.path.join("."));
        return;
      case "not":
        walk(entry.operand);
        return;
      case "and":
      case "or":
        walk(entry.left);
        walk(entry.right);
        return;
      default:
        return;
    }
  };
  walk(resolved);
  return [...found].sort();
}

export function validateWhenText(
  text: unknown,
  path = "when",
): ValidationIssue[] {
  if (typeof text !== "string") {
    return [validationIssue(WHEN_INVALID, "When clause must be text", path)];
  }
  try {
    parseWhen(text);
  } catch (error) {
    if (error instanceof WhenError) {
      return [error.asIssue(path)];
    }
    return [validationIssue(WHEN_INVALID, String(error), path)];
  }
  return [];
}

export function makeContext(
  base: WhenContext = {},
  extra: WhenContext = {},
): WhenContext {
  return { ...base, ...extra };
}
