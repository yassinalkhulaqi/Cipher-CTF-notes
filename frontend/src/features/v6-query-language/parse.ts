/**
 * Recursive-descent parser for the v6 query language.
 *
 * Grammar:
 *
 *     expression := or_expr
 *     or_expr    := and_expr ( OR and_expr )*
 *     and_expr   := not_expr ( AND not_expr )*
 *     not_expr   := NOT not_expr | primary
 *     primary    := "(" expression ")" | predicate
 *     predicate  := field ( comparison value | IN "(" value ( "," value )* ")" )
 *     comparison := "=" | "!=" | "~" | ">" | "<" | ">=" | "<="
 *     value      := string | number | boolean | identifier
 */

import { tokenize } from "./tokenize";
import {
  MAX_IN_VALUES,
  MAX_QUERY_LENGTH,
  MAX_TERMS,
  PARSE_CODES,
  QueryParseError,
  formatScalar,
  nodeFields,
  walkNode,
  type BooleanOperator,
  type ComparisonOperator,
  type ParseCode,
  type ParseOutcome,
  type QueryDocument,
  type QueryNode,
  type QueryStats,
  type ScalarValue,
  type Token,
  type TokenKind,
} from "./types";

const MAX_DEPTH = 32;

function fail(
  code: ParseCode,
  message: string,
  position: number,
  length = 1,
): never {
  throw new QueryParseError({ code, message, position, length });
}

function combine(
  operator: BooleanOperator,
  operands: readonly QueryNode[],
): QueryNode {
  if (operands.length === 1) return operands[0];
  const flattened: QueryNode[] = [];
  for (const operand of operands) {
    if (operand.kind === "boolean" && operand.operator === operator) {
      flattened.push(...operand.operands);
    } else {
      flattened.push(operand);
    }
  }
  return { kind: "boolean", operator, operands: flattened };
}

class Parser {
  private readonly tokens: readonly Token[];
  private index = 0;
  private terms = 0;
  private depth = 0;

  constructor(tokens: readonly Token[]) {
    if (tokens.length === 0 || tokens[tokens.length - 1].kind !== "eof") {
      throw new RangeError("Token stream must end with EOF");
    }
    this.tokens = tokens;
  }

  get termCount(): number {
    return this.terms;
  }

  private get current(): Token {
    return this.tokens[this.index];
  }

  private advance(): Token {
    const token = this.current;
    if (token.kind !== "eof") this.index += 1;
    return token;
  }

  private match(...kinds: readonly TokenKind[]): Token | null {
    if (kinds.includes(this.current.kind)) return this.advance();
    return null;
  }

  parse(): QueryNode {
    if (this.tokens.length === 1) {
      fail(PARSE_CODES.empty, "Query cannot be empty", 0, 0);
    }
    const root = this.parseOr();
    if (this.current.kind !== "eof") {
      fail(
        PARSE_CODES.trailingInput,
        `Unexpected token: ${JSON.stringify(this.current.text)}`,
        this.current.position,
        Math.max(1, this.current.text.length),
      );
    }
    return root;
  }

  private parseOr(): QueryNode {
    const operands: QueryNode[] = [this.parseAnd()];
    while (this.match("or") !== null) operands.push(this.parseAnd());
    return combine("or", operands);
  }

  private parseAnd(): QueryNode {
    const operands: QueryNode[] = [this.parseNot()];
    while (this.match("and") !== null) operands.push(this.parseNot());
    return combine("and", operands);
  }

  private parseNot(): QueryNode {
    const token = this.match("not");
    if (token !== null) {
      return {
        kind: "not",
        operand: this.parseNot(),
        position: token.position,
      };
    }
    return this.parsePrimary();
  }

  private parsePrimary(): QueryNode {
    const opening = this.match("lparen");
    if (opening !== null) {
      this.depth += 1;
      if (this.depth > MAX_DEPTH) {
        fail(
          PARSE_CODES.tooDeep,
          `Query nests deeper than ${MAX_DEPTH} groups`,
          opening.position,
        );
      }
      const inner = this.parseOr();
      this.depth -= 1;
      if (this.match("rparen") === null) {
        fail(
          PARSE_CODES.unbalanced,
          "Expected closing parenthesis",
          this.current.position,
          Math.max(1, this.current.text.length),
        );
      }
      return inner;
    }
    return this.parsePredicate();
  }

  private parsePredicate(): QueryNode {
    const token = this.current;
    if (token.kind !== "identifier") {
      fail(
        PARSE_CODES.expectedField,
        "Expected a field name",
        token.position,
        Math.max(1, token.text.length),
      );
    }
    this.advance();
    const fieldName =
      typeof token.value === "string" ? token.value : token.text;
    const operatorToken = this.current;
    if (operatorToken.kind === "operator") {
      this.advance();
      const operator = operatorToken.text as ComparisonOperator;
      const value = this.parseValue();
      this.countTerm(operatorToken.position);
      return {
        kind: "comparison",
        field: fieldName,
        operator,
        value,
        position: operatorToken.position,
      };
    }
    if (operatorToken.kind === "in") {
      this.advance();
      const values = this.parseMembership();
      this.countTerm(operatorToken.position);
      return {
        kind: "membership",
        field: fieldName,
        values,
        position: operatorToken.position,
      };
    }
    fail(
      PARSE_CODES.expectedOperator,
      "Expected a comparison operator or IN",
      operatorToken.position,
      Math.max(1, operatorToken.text.length),
    );
  }

  private parseMembership(): readonly ScalarValue[] {
    const opening = this.match("lparen");
    if (opening === null) {
      fail(
        PARSE_CODES.expectedValue,
        "Expected '(' after IN",
        this.current.position,
        Math.max(1, this.current.text.length),
      );
    }
    if (this.current.kind === "rparen") {
      fail(
        PARSE_CODES.emptyMembership,
        "IN requires at least one value",
        this.current.position,
      );
    }
    const values = this.parseValueList();
    if (values.length > MAX_IN_VALUES) {
      fail(
        PARSE_CODES.tooManyTerms,
        `IN supports at most ${MAX_IN_VALUES} values`,
        opening.position,
      );
    }
    return values;
  }

  private parseValueList(): ScalarValue[] {
    const values: ScalarValue[] = [this.parseValue()];
    while (this.match("comma") !== null) {
      if (this.current.kind === "rparen") {
        fail(
          PARSE_CODES.expectedValue,
          "Trailing comma in IN list",
          this.current.position,
        );
      }
      values.push(this.parseValue());
    }
    if (this.current.kind !== "rparen") {
      fail(
        PARSE_CODES.unexpectedToken,
        "Expected ',' or ')' in IN list",
        this.current.position,
        Math.max(1, this.current.text.length),
      );
    }
    this.advance();
    return values;
  }

  private parseValue(): ScalarValue {
    const token = this.current;
    if (
      token.kind === "string" ||
      token.kind === "number" ||
      token.kind === "boolean" ||
      token.kind === "identifier"
    ) {
      this.advance();
      if (
        typeof token.value === "string" ||
        typeof token.value === "number" ||
        typeof token.value === "boolean"
      ) {
        return token.value;
      }
      return token.text;
    }
    fail(
      PARSE_CODES.expectedValue,
      "Expected a value",
      token.position,
      Math.max(1, token.text.length),
    );
  }

  private countTerm(position: number): void {
    this.terms += 1;
    if (this.terms > MAX_TERMS) {
      fail(
        PARSE_CODES.tooManyTerms,
        `Query supports at most ${MAX_TERMS} terms`,
        position,
      );
    }
  }
}

function nodeDepth(node: QueryNode): number {
  if (node.kind === "boolean") {
    return 1 + Math.max(0, ...node.operands.map((entry) => nodeDepth(entry)));
  }
  if (node.kind === "not") return 1 + nodeDepth(node.operand);
  return 1;
}

/** Compute structural statistics for an AST. */
export function queryStats(node: QueryNode): QueryStats {
  let terms = 0;
  let comparisons = 0;
  let memberships = 0;
  let booleanOps = 0;
  let negations = 0;
  walkNode(node, (entry) => {
    if (entry.kind === "comparison") {
      terms += 1;
      comparisons += 1;
    } else if (entry.kind === "membership") {
      terms += 1;
      memberships += 1;
    } else if (entry.kind === "boolean") {
      booleanOps += 1;
    } else {
      negations += 1;
    }
  });
  return {
    terms,
    comparisons,
    memberships,
    booleanOps,
    negations,
    depth: nodeDepth(node),
    fields: nodeFields(node),
  };
}

function quoteString(value: string): string {
  return `"${value
    .replace(/\\/g, "\\\\")
    .replace(/"/g, '\\"')
    .replace(/\n/g, "\\n")
    .replace(/\r/g, "\\r")
    .replace(/\t/g, "\\t")
    .replace(/\0/g, "\\0")}"`;
}

function renderValue(value: ScalarValue): string {
  if (typeof value === "string") return quoteString(value);
  if (typeof value === "boolean") return value ? "TRUE" : "FALSE";
  return formatScalar(value);
}

/** Render an AST into canonical query text with minimal parentheses. */
export function renderQuery(
  node: QueryNode,
  parent: BooleanOperator | null = null,
): string {
  if (node.kind === "comparison") {
    return `${node.field} ${node.operator} ${renderValue(node.value)}`;
  }
  if (node.kind === "membership") {
    const values = node.values.map((value) => renderValue(value)).join(", ");
    return `${node.field} IN (${values})`;
  }
  if (node.kind === "not") {
    const inner = renderQuery(node.operand);
    return `NOT ${node.operand.kind === "boolean" || node.operand.kind === "not" ? `(${inner})` : inner}`;
  }
  const keyword = node.operator.toUpperCase();
  const rendered = node.operands
    .map((operand) => renderQuery(operand, node.operator))
    .join(` ${keyword} `);
  if (parent !== null && parent !== node.operator && node.operator === "or") {
    return `(${rendered})`;
  }
  return rendered;
}

/** Parse an expression into a typed document, raising on syntax errors. */
export function parseQuery(text: string): QueryDocument {
  if (text.length > MAX_QUERY_LENGTH) {
    fail(
      PARSE_CODES.tooLong,
      `Query exceeds ${MAX_QUERY_LENGTH} characters`,
      0,
      text.length,
    );
  }
  const parser = new Parser(tokenize(text));
  const ast = parser.parse();
  return {
    expression: text,
    normalized: renderQuery(ast),
    termCount: parser.termCount,
    fields: nodeFields(ast),
    stats: queryStats(ast),
    ast,
  };
}

/** Parse an expression and return only its AST root. */
export function parseExpression(text: string): QueryNode {
  return parseQuery(text).ast;
}

/** Parse without raising, capturing the structured error. */
export function tryParse(text: string): ParseOutcome {
  try {
    return { ok: true, query: parseQuery(text), error: null };
  } catch (error) {
    if (error instanceof QueryParseError) {
      return { ok: false, query: null, error: error.asError() };
    }
    throw error;
  }
}

/** Return the canonical rendering of an expression. */
export function normalizeQuery(text: string): string {
  return parseQuery(text).normalized;
}
