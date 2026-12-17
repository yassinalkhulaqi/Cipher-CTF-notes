/**
 * Shared types, constants and scalar helpers for the v6 query language.
 *
 * The TypeScript mirror of `src/redscribe/v6/query_lang/types.py` keeps the
 * same wire names and semantics so the frontend can tokenize, parse and evaluate
 * expressions locally without a round trip to the Python API.
 */

export const API_VERSION = "6.0";

export const MAX_QUERY_LENGTH = 500;
export const MAX_TERMS = 64;
export const MAX_IN_VALUES = 32;
export const MAX_NAME_LENGTH = 80;
export const MAX_FACET_VALUES = 50;
export const MAX_SUGGESTIONS = 20;
export const MAX_HISTORY = 50;
export const MAX_CLUSTERS = 100;
export const MAX_CLUSTER_SAMPLES = 5;

/** Scalar values a record field may hold. */
export type ScalarValue = string | number | boolean;
/** Record values may additionally be null, which is treated as missing. */
export type RecordValue = ScalarValue | null;
/** A mapping record evaluated by the query engine. */
export type QueryRecord = Record<string, RecordValue>;

export const TOKEN_KINDS = [
  "identifier",
  "string",
  "number",
  "boolean",
  "operator",
  "and",
  "or",
  "not",
  "in",
  "lparen",
  "rparen",
  "comma",
  "eof",
] as const;
export type TokenKind = (typeof TOKEN_KINDS)[number];

export interface Token {
  readonly kind: TokenKind;
  readonly text: string;
  readonly value: ScalarValue | null;
  readonly position: number;
  readonly end: number;
}

export const COMPARISON_OPERATORS = [
  "=",
  "!=",
  "~",
  ">",
  "<",
  ">=",
  "<=",
] as const;
export type ComparisonOperator = (typeof COMPARISON_OPERATORS)[number];
export type BooleanOperator = "and" | "or";

export interface ComparisonNode {
  readonly kind: "comparison";
  readonly field: string;
  readonly operator: ComparisonOperator;
  readonly value: ScalarValue;
  readonly position: number;
}

export interface MembershipNode {
  readonly kind: "membership";
  readonly field: string;
  readonly values: readonly ScalarValue[];
  readonly position: number;
}

export interface BooleanNode {
  readonly kind: "boolean";
  readonly operator: BooleanOperator;
  readonly operands: readonly QueryNode[];
}

export interface NotNode {
  readonly kind: "not";
  readonly operand: QueryNode;
  readonly position: number;
}

/** Typed AST produced by the parser. */
export type QueryNode = ComparisonNode | MembershipNode | BooleanNode | NotNode;

export const PARSE_CODES = {
  empty: "empty_query",
  tooLong: "query_too_long",
  unexpectedChar: "unexpected_character",
  unterminated: "unterminated_string",
  invalidEscape: "invalid_escape",
  invalidNumber: "invalid_number",
  unexpectedToken: "unexpected_token",
  expectedField: "expected_field",
  expectedOperator: "expected_operator",
  expectedValue: "expected_value",
  emptyMembership: "empty_membership",
  unbalanced: "unbalanced_parenthesis",
  trailingInput: "trailing_input",
  tooManyTerms: "too_many_terms",
  tooDeep: "too_deep",
} as const;
export type ParseCode = (typeof PARSE_CODES)[keyof typeof PARSE_CODES];

export interface ParseError {
  readonly code: ParseCode;
  readonly message: string;
  readonly position: number;
  readonly length: number;
}

/** Error thrown by the parser with a stable code and character position. */
export class QueryParseError extends Error {
  readonly code: ParseCode;
  readonly position: number;
  readonly length: number;

  constructor(error: ParseError) {
    super(`${error.message} at position ${error.position}`);
    this.name = "QueryParseError";
    this.code = error.code;
    this.position = error.position;
    this.length = error.length;
  }

  asError(): ParseError {
    return {
      code: this.code,
      message: this.message.replace(/ at position \d+$/, ""),
      position: this.position,
      length: this.length,
    };
  }
}

export interface QueryStats {
  readonly terms: number;
  readonly comparisons: number;
  readonly memberships: number;
  readonly booleanOps: number;
  readonly negations: number;
  readonly depth: number;
  readonly fields: readonly string[];
}

export interface QueryDocument {
  readonly expression: string;
  readonly normalized: string;
  readonly termCount: number;
  readonly fields: readonly string[];
  readonly stats: QueryStats;
  readonly ast: QueryNode;
}

export interface ParseOutcome {
  readonly ok: boolean;
  readonly query: QueryDocument | null;
  readonly error: ParseError | null;
}

/** Kleene three-valued logic value. */
export type Truth = "true" | "false" | "unknown";

export function truthFrom(value: boolean): Truth {
  return value ? "true" : "false";
}

export function truthNot(value: Truth): Truth {
  if (value === "true") return "false";
  if (value === "false") return "true";
  return "unknown";
}

export function truthAnd(left: Truth, right: Truth): Truth {
  if (left === "false" || right === "false") return "false";
  if (left === "true" && right === "true") return "true";
  return "unknown";
}

export function truthOr(left: Truth, right: Truth): Truth {
  if (left === "true" || right === "true") return "true";
  if (left === "false" && right === "false") return "false";
  return "unknown";
}

export function truthMatches(value: Truth): boolean {
  return value === "true";
}

export interface Match {
  readonly index: number;
  readonly record: QueryRecord;
}

export interface EvaluationResult {
  readonly expression: string;
  readonly normalized: string;
  readonly scanned: number;
  readonly matches: readonly Match[];
}

export function matchTotal(result: EvaluationResult): number {
  return result.matches.length;
}

export function matchRejected(result: EvaluationResult): number {
  return result.scanned - result.matches.length;
}

export interface FacetValue {
  readonly value: string;
  readonly count: number;
}

export interface Facet {
  readonly field: string;
  readonly values: readonly FacetValue[];
  readonly missing: number;
  readonly distinct: number;
  readonly total: number;
}

export interface Cluster {
  readonly key: string;
  readonly count: number;
  readonly samples: readonly number[];
}

export interface ClusterReport {
  readonly field: string;
  readonly clusters: readonly Cluster[];
  readonly missing: number;
  readonly distinct: number;
  readonly total: number;
}

export type SuggestionKind = "field" | "value";

export interface Suggestion {
  readonly field: string;
  readonly kind: SuggestionKind;
  readonly value: string | null;
  readonly label: string;
  readonly insertText: string;
  readonly score: number;
}

/** Known fields and candidate values used for completion. */
export type FieldVocabulary = Readonly<Record<string, readonly string[]>>;

export interface SavedSearch {
  readonly id: number;
  readonly name: string;
  readonly query: string;
  readonly pinned: boolean;
}

export interface ValidationIssue {
  readonly code: string;
  readonly message: string;
  readonly path: string;
  readonly position?: number;
}

export interface ApiMeta {
  readonly requestId: string;
  readonly version: string;
  readonly page: number;
  readonly perPage: number;
  readonly total: number;
  readonly etag: string;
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

export interface ApiReply {
  readonly status: number;
  readonly body: Readonly<Record<string, unknown>>;
}

const FIELD_NAME_PATTERN = /^[A-Za-z_][A-Za-z0-9_.-]*$/;

/** Return whether a value is a syntactically valid field name. */
export function isFieldName(value: unknown): value is string {
  return typeof value === "string" && FIELD_NAME_PATTERN.test(value);
}

/** Return whether a value is a finite number. */
export function isNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

/** Return whether a value is a supported scalar. */
export function isScalar(value: unknown): value is ScalarValue {
  if (typeof value === "string" || typeof value === "boolean") return true;
  return isNumber(value);
}

/** Return whether a value is a valid record value (scalar or null). */
export function isRecordValue(value: unknown): value is RecordValue {
  return value === null || isScalar(value);
}

/** Render a scalar in the same canonical text form as the Python engine. */
export function formatScalar(value: ScalarValue): string {
  if (typeof value === "string") return value;
  if (typeof value === "boolean") return value ? "true" : "false";
  if (Number.isInteger(value)) return String(value);
  return String(value);
}

/** Serialize a value with sorted keys and compact separators. */
export function canonicalJson(value: unknown): string {
  return JSON.stringify(sortValue(value));
}

function sortValue(value: unknown): unknown {
  if (Array.isArray(value)) return value.map((entry) => sortValue(entry));
  if (value !== null && typeof value === "object") {
    const source = value as Record<string, unknown>;
    const sorted: Record<string, unknown> = {};
    for (const key of Object.keys(source).sort())
      sorted[key] = sortValue(source[key]);
    return sorted;
  }
  return value;
}

/** Return one page of a sequence and the total length. */
export function paginate<T>(
  items: readonly T[],
  page: number,
  perPage: number,
): { readonly items: readonly T[]; readonly total: number } {
  if (!Number.isInteger(page) || page < 1)
    throw new RangeError("page must be positive");
  if (!Number.isInteger(perPage) || perPage < 1)
    throw new RangeError("perPage must be positive");
  const start = (page - 1) * perPage;
  return { items: items.slice(start, start + perPage), total: items.length };
}

/** Return the number of nodes in an AST. */
export function countNodes(node: QueryNode): number {
  if (node.kind === "boolean") {
    return (
      1 + node.operands.reduce((total, entry) => total + countNodes(entry), 0)
    );
  }
  if (node.kind === "not") return 1 + countNodes(node.operand);
  return 1;
}

/** Return every field referenced by an AST, sorted and unique. */
export function nodeFields(node: QueryNode): readonly string[] {
  const fields = new Set<string>();
  walkNode(node, (entry) => {
    if (entry.kind === "comparison" || entry.kind === "membership")
      fields.add(entry.field);
  });
  return [...fields].sort();
}

/** Visit every node in an AST in pre-order. */
export function walkNode(
  node: QueryNode,
  visit: (entry: QueryNode) => void,
): void {
  visit(node);
  if (node.kind === "boolean") {
    for (const operand of node.operands) walkNode(operand, visit);
  } else if (node.kind === "not") {
    walkNode(node.operand, visit);
  }
}
