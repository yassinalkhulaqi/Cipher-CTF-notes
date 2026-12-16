import assert from "node:assert/strict";
import test from "node:test";

import {
  COMPARISON_OPERATORS,
  PARSE_CODES,
  QueryParseError,
  TOKEN_KINDS,
  canonicalJson,
  countNodes,
  formatScalar,
  isFieldName,
  isNumber,
  isRecordValue,
  isScalar,
  matchRejected,
  matchTotal,
  nodeFields,
  paginate,
  truthAnd,
  truthFrom,
  truthMatches,
  truthNot,
  truthOr,
  walkNode,
  type ParseError,
  type QueryNode,
  type QueryRecord,
  type SavedSearch,
  type Token,
  type Truth,
} from "../src/features/v6-query-language/types";
import { scan, tokenize } from "../src/features/v6-query-language/tokenize";
import {
  normalizeQuery,
  parseExpression,
  parseQuery,
  queryStats,
  renderQuery,
  tryParse,
} from "../src/features/v6-query-language/parse";
import {
  QueryEvaluationError,
  clusterMatches,
  clusterRecords,
  compareValues,
  evaluate,
  evaluateNode,
  facetMatches,
  facetRecords,
  matches,
  matchingFieldValues,
  profileRecords,
  resolveField,
  scalarEqual,
} from "../src/features/v6-query-language/evaluate";
import {
  normalizeVocabulary,
  scoreCandidate,
  splitPrefix,
  suggestFromVocabulary,
} from "../src/features/v6-query-language/suggest";
import {
  SavedSearchError,
  addSavedSearch,
  deleteSavedSearch,
  findSavedByName,
  nextSavedId,
  normalizeSavedName,
  pinSavedSearch,
  sortSavedSearches,
  updateSavedSearch,
  upsertSavedSearch,
  validateSavedSearch,
} from "../src/features/v6-query-language/saved";
import {
  activeSuggestion,
  initialQueryState,
  queryReducer,
  selectedFacetCount,
} from "../src/features/v6-query-language/state";
import {
  QUERY_ROUTES,
  QueryApiError,
  createMemoryTransport,
  createQueryClient,
  decodeClusterReport,
  decodeEvaluationResult,
  decodeFacet,
  decodeMeta,
  decodeQueryDocument,
  decodeSavedSearch,
  decodeSuggestion,
  requestId,
  unwrapReply,
  type ApiReply,
  type QueryTransport,
} from "../src/features/v6-query-language/api";

const DOCS: readonly QueryRecord[] = [
  { title: "Web cache poisoning", severity: "high", score: 8, active: true },
  { title: "Open redirect", severity: "low", score: 3, active: false },
  {
    title: "SQL injection",
    severity: "high",
    score: 9,
    active: true,
    note: null,
  },
];

function parseError(text: string): ParseError {
  const outcome = tryParse(text);
  assert.equal(outcome.ok, false);
  if (outcome.error === null)
    throw new Error(`expected a parse error for ${text}`);
  return outcome.error;
}

function booleanNode(node: QueryNode): Extract<QueryNode, { kind: "boolean" }> {
  if (node.kind !== "boolean")
    throw new Error(`expected a boolean node, got ${node.kind}`);
  return node;
}

function comparisonNode(
  node: QueryNode,
): Extract<QueryNode, { kind: "comparison" }> {
  if (node.kind !== "comparison")
    throw new Error(`expected a comparison node, got ${node.kind}`);
  return node;
}

function tokenKinds(text: string): string[] {
  return tokenize(text).map((token) => token.kind);
}

function tokensOf(text: string): readonly Token[] {
  return tokenize(text);
}

test("query language constants expose the contracted value sets", () => {
  assert.deepEqual(
    [...COMPARISON_OPERATORS],
    ["=", "!=", "~", ">", "<", ">=", "<="],
  );
  assert.equal(TOKEN_KINDS[0], "identifier");
  assert.equal(TOKEN_KINDS[TOKEN_KINDS.length - 1], "eof");
  assert.equal(PARSE_CODES.empty, "empty_query");
  assert.equal(PARSE_CODES.unexpectedChar, "unexpected_character");
  assert.equal(PARSE_CODES.unbalanced, "unbalanced_parenthesis");
  assert.equal(new Set(TOKEN_KINDS).size, TOKEN_KINDS.length);
  assert.equal(
    new Set(Object.values(PARSE_CODES)).size,
    Object.values(PARSE_CODES).length,
  );
});

test("scalar guards classify strings, numbers, booleans and null", () => {
  assert.equal(isScalar("text"), true);
  assert.equal(isScalar(3), true);
  assert.equal(isScalar(3.5), true);
  assert.equal(isScalar(false), true);
  assert.equal(isScalar(null), false);
  assert.equal(isScalar([1]), false);
  assert.equal(isNumber(3), true);
  assert.equal(isNumber(Number.NaN), false);
  assert.equal(isNumber(Number.POSITIVE_INFINITY), false);
  assert.equal(isNumber("3"), false);
  assert.equal(isRecordValue(null), true);
  assert.equal(isRecordValue("x"), true);
  assert.equal(isRecordValue(undefined), false);
  assert.equal(isFieldName("severity"), true);
  assert.equal(isFieldName("http.status-code"), true);
  assert.equal(isFieldName("_private"), true);
  assert.equal(isFieldName("1leading"), false);
  assert.equal(isFieldName("two words"), false);
  assert.equal(isFieldName(7), false);
});

test("formatScalar renders canonical text for every scalar kind", () => {
  assert.equal(formatScalar("web"), "web");
  assert.equal(formatScalar(true), "true");
  assert.equal(formatScalar(false), "false");
  assert.equal(formatScalar(12), "12");
  assert.equal(formatScalar(12.5), "12.5");
  assert.equal(formatScalar(-0.25), "-0.25");
});

test("Kleene truth tables implement three-valued logic", () => {
  const values: readonly Truth[] = ["true", "false", "unknown"];
  assert.equal(truthFrom(true), "true");
  assert.equal(truthFrom(false), "false");
  assert.equal(truthMatches("true"), true);
  assert.equal(truthMatches("unknown"), false);
  assert.equal(truthMatches("false"), false);
  for (const value of values) {
    assert.equal(
      truthNot(value),
      value === "true" ? "false" : value === "false" ? "true" : "unknown",
    );
  }
  assert.equal(truthAnd("true", "true"), "true");
  assert.equal(truthAnd("true", "unknown"), "unknown");
  assert.equal(truthAnd("unknown", "true"), "unknown");
  assert.equal(truthAnd("unknown", "unknown"), "unknown");
  assert.equal(truthAnd("false", "unknown"), "false");
  assert.equal(truthAnd("unknown", "false"), "false");
  assert.equal(truthOr("false", "false"), "false");
  assert.equal(truthOr("false", "unknown"), "unknown");
  assert.equal(truthOr("unknown", "false"), "unknown");
  assert.equal(truthOr("true", "unknown"), "true");
  assert.equal(truthOr("unknown", "true"), "true");
  assert.equal(truthOr("unknown", "unknown"), "unknown");
});

test("canonical JSON sorts keys deeply and stays compact", () => {
  assert.equal(
    canonicalJson({ b: 1, a: [2, { d: 4, c: 3 }] }),
    '{"a":[2,{"c":3,"d":4}],"b":1}',
  );
  assert.equal(canonicalJson({ z: null, a: true }), '{"a":true,"z":null}');
  assert.equal(canonicalJson([3, 1, 2]), "[3,1,2]");
  assert.equal(canonicalJson("text"), '"text"');
});

test("paginate windows a sequence and reports the total", () => {
  const items = [1, 2, 3, 4, 5];
  assert.deepEqual(paginate(items, 1, 2), { items: [1, 2], total: 5 });
  assert.deepEqual(paginate(items, 2, 2), { items: [3, 4], total: 5 });
  assert.deepEqual(paginate(items, 3, 2), { items: [5], total: 5 });
  assert.deepEqual(paginate(items, 4, 2), { items: [], total: 5 });
  assert.throws(() => paginate(items, 0, 2), RangeError);
  assert.throws(() => paginate(items, 1, 0), RangeError);
  assert.throws(() => paginate(items, 1.5, 2), RangeError);
});

test("AST walkers count nodes, collect fields and visit pre-order", () => {
  const ast = parseExpression(
    'severity = "high" AND (score > 3 OR tag IN ("web", "api"))',
  );
  assert.equal(countNodes(ast), 5);
  assert.deepEqual([...nodeFields(ast)], ["score", "severity", "tag"]);
  const visited: string[] = [];
  walkNode(ast, (entry) => visited.push(entry.kind));
  assert.deepEqual(visited, [
    "boolean",
    "comparison",
    "boolean",
    "comparison",
    "membership",
  ]);
});

test("match counters derive totals from an evaluation result", () => {
  const result = evaluate(parseQuery('severity = "high"'), DOCS);
  assert.equal(matchTotal(result), 2);
  assert.equal(matchRejected(result), 1);
});

test("tokenizer emits typed tokens with exact character positions", () => {
  const tokens = tokensOf('tag = "web" AND score > 3');
  assert.deepEqual(
    tokens.map((token) => [token.kind, token.text, token.position, token.end]),
    [
      ["identifier", "tag", 0, 3],
      ["operator", "=", 4, 5],
      ["string", '"web"', 6, 11],
      ["and", "AND", 12, 15],
      ["identifier", "score", 16, 21],
      ["operator", ">", 22, 23],
      ["number", "3", 24, 25],
      ["eof", "", 25, 25],
    ],
  );
  assert.equal(tokens[2].value, "web");
  assert.equal(tokens[6].value, 3);
});

test("tokenizer recognizes keywords case-insensitively", () => {
  assert.deepEqual(tokenKinds("and OR Not in TRUE false"), [
    "and",
    "or",
    "not",
    "in",
    "boolean",
    "boolean",
    "eof",
  ]);
  const tokens = tokensOf("TRUE false");
  assert.equal(tokens[0].value, true);
  assert.equal(tokens[1].value, false);
});

test("tokenizer handles identifier segments, signed numbers and decimals", () => {
  const tokens = tokensOf("http.status-code = -12.5");
  assert.equal(tokens[0].kind, "identifier");
  assert.equal(tokens[0].text, "http.status-code");
  assert.equal(tokens[2].kind, "number");
  assert.equal(tokens[2].value, -12.5);
  assert.equal(tokensOf("x = 3.25")[2].value, 3.25);
  assert.equal(tokensOf("x = -7")[2].value, -7);
});

test("tokenizer longest-matches multi-character operators", () => {
  const tokens = tokensOf("a >= 1 b <= 2 c != 3 d ~ 4");
  const operators = tokens
    .filter((token) => token.kind === "operator")
    .map((token) => token.text);
  assert.deepEqual(operators, [">=", "<=", "!=", "~"]);
});

test("tokenizer decodes string escapes in both quote styles", () => {
  const tokens = tokensOf(
    `a = "line\\nbreak" b = 'tab\\tstop' c = "quote\\"" d = 'it\\'s'`,
  );
  const strings = tokens.filter((token) => token.kind === "string");
  assert.deepEqual(
    strings.map((token) => token.value),
    ["line\nbreak", "tab\tstop", 'quote"', "it's"],
  );
  assert.equal(tokensOf('x = "back\\\\slash"')[2].value, "back\\slash");
});

test("tokenizer reports stable lexical errors with positions", () => {
  const unexpected = parseError("a = #");
  assert.equal(unexpected.code, PARSE_CODES.unexpectedChar);
  assert.equal(unexpected.position, 4);

  const unterminated = parseError('title = "open');
  assert.equal(unterminated.code, PARSE_CODES.unterminated);
  assert.equal(unterminated.position, 8);

  const escape = parseError('a = "bad\\q"');
  assert.equal(escape.code, PARSE_CODES.invalidEscape);
  assert.equal(escape.position, 8);

  const number = parseError("a = 1.");
  assert.equal(number.code, PARSE_CODES.invalidNumber);
  assert.equal(number.position, 5);

  const tooLong = parseError(`a = 1${" ".repeat(500)}`);
  assert.equal(tooLong.code, PARSE_CODES.tooLong);
  assert.equal(tooLong.position, 0);
});

test("scan returns tokens or a structured error without raising", () => {
  const ok = scan('severity = "high"');
  assert.equal(ok.error, null);
  assert.equal(ok.tokens[ok.tokens.length - 1].kind, "eof");
  const failed = scan("a = @");
  assert.deepEqual(failed.tokens, []);
  assert.equal(failed.error?.code, PARSE_CODES.unexpectedChar);
});

test("parser builds comparison leaves with field, operator and value", () => {
  const node = comparisonNode(parseExpression('severity = "high"'));
  assert.equal(node.field, "severity");
  assert.equal(node.operator, "=");
  assert.equal(node.value, "high");
  assert.equal(node.position, 9);
});

test("parser honors AND before OR and flattens same-operator chains", () => {
  const root = booleanNode(parseExpression("a = 1 OR b = 2 AND c = 3"));
  assert.equal(root.operator, "or");
  assert.equal(root.operands.length, 2);
  const right = booleanNode(root.operands[1]);
  assert.equal(right.operator, "and");
  assert.equal(right.operands.length, 2);

  const flat = booleanNode(parseExpression("a = 1 AND b = 2 AND c = 3"));
  assert.equal(flat.operands.length, 3);
  assert.ok(flat.operands.every((operand) => operand.kind === "comparison"));
});

test("parser wraps negation and unwraps parentheses", () => {
  const negated = parseExpression("NOT a = 1");
  assert.equal(negated.kind, "not");
  const grouped = booleanNode(parseExpression("(a = 1 OR b = 2) AND c = 3"));
  assert.equal(grouped.operator, "and");
  assert.equal(grouped.operands[0].kind, "boolean");
  assert.equal(parseExpression("(a = 1)").kind, "comparison");
  assert.equal(parseExpression("NOT NOT a = 1").kind, "not");
});

test("parser parses membership lists with mixed scalar values", () => {
  const node = parseExpression('tag IN ("web", "api", 3, true)');
  if (node.kind !== "membership") throw new Error("expected membership");
  assert.equal(node.field, "tag");
  assert.deepEqual([...node.values], ["web", "api", 3, true]);
  assert.equal(node.position, 4);
});

test("parser accepts bare identifiers as string values", () => {
  const node = comparisonNode(parseExpression("severity = high"));
  assert.equal(node.value, "high");
  const membership = parseExpression("severity IN (high, low)");
  if (membership.kind !== "membership") throw new Error("expected membership");
  assert.deepEqual([...membership.values], ["high", "low"]);
});

test("parser renders canonical text with minimal parentheses", () => {
  assert.equal(normalizeQuery("a=1"), "a = 1");
  assert.equal(normalizeQuery("B = TRUE"), "B = TRUE");
  assert.equal(
    normalizeQuery("a = 1 AND (b = 2 OR c = 3)"),
    "a = 1 AND (b = 2 OR c = 3)",
  );
  assert.equal(
    normalizeQuery("(a = 1 OR b = 2) OR c = 3"),
    "a = 1 OR b = 2 OR c = 3",
  );
  assert.equal(
    normalizeQuery("NOT (a = 1 AND b = 2)"),
    "NOT (a = 1 AND b = 2)",
  );
  assert.equal(normalizeQuery("NOT a = 1"), "NOT a = 1");
  assert.equal(
    normalizeQuery('tag IN ("web", 2, false)'),
    'tag IN ("web", 2, FALSE)',
  );
  assert.equal(normalizeQuery(`title = 'it\\'s'`), 'title = "it\'s"');
  assert.equal(
    normalizeQuery('title = "line\\nbreak"'),
    'title = "line\\nbreak"',
  );
  assert.equal(renderQuery(parseExpression("a = 1")), "a = 1");
});

test("query stats summarize structure and referenced fields", () => {
  const stats = queryStats(
    parseExpression('a = 1 AND NOT b IN ("x", "y") OR c ~ "z"'),
  );
  assert.equal(stats.terms, 3);
  assert.equal(stats.comparisons, 2);
  assert.equal(stats.memberships, 1);
  assert.equal(stats.booleanOps, 2);
  assert.equal(stats.negations, 1);
  assert.equal(stats.depth, 4);
  assert.deepEqual([...stats.fields], ["a", "b", "c"]);
});

test("query document carries expression, fields, terms and stats", () => {
  const document = parseQuery('severity = "high" AND score > 3');
  assert.equal(document.expression, 'severity = "high" AND score > 3');
  assert.equal(document.normalized, 'severity = "high" AND score > 3');
  assert.equal(document.termCount, 2);
  assert.deepEqual([...document.fields], ["score", "severity"]);
  assert.equal(document.stats.terms, 2);
  assert.equal(document.ast.kind, "boolean");
});

test("parser reports stable syntax error codes with positions", () => {
  assert.equal(parseError("").code, PARSE_CODES.empty);
  assert.equal(parseError("   ").code, PARSE_CODES.empty);

  const missingOperator = parseError("field");
  assert.equal(missingOperator.code, PARSE_CODES.expectedOperator);
  assert.equal(missingOperator.position, 5);

  const missingValue = parseError("a =");
  assert.equal(missingValue.code, PARSE_CODES.expectedValue);
  assert.equal(missingValue.position, 3);

  const badValue = parseError("a = =");
  assert.equal(badValue.code, PARSE_CODES.expectedValue);
  assert.equal(badValue.position, 4);

  const unbalanced = parseError("(a = 1");
  assert.equal(unbalanced.code, PARSE_CODES.unbalanced);
  assert.equal(unbalanced.position, 6);

  const trailing = parseError("a = 1)");
  assert.equal(trailing.code, PARSE_CODES.trailingInput);
  assert.equal(trailing.position, 5);

  const emptyMembership = parseError("a IN ()");
  assert.equal(emptyMembership.code, PARSE_CODES.emptyMembership);
  assert.equal(emptyMembership.position, 6);

  const trailingComma = parseError("a IN (1,)");
  assert.equal(trailingComma.code, PARSE_CODES.expectedValue);
  assert.equal(trailingComma.position, 8);

  const missingList = parseError("a IN 1");
  assert.equal(missingList.code, PARSE_CODES.expectedValue);

  const badField = parseError("= 1");
  assert.equal(badField.code, PARSE_CODES.expectedField);
});

test("parser enforces term and nesting limits", () => {
  const manyTerms = Array.from({ length: 65 }, () => "a=1").join(" OR ");
  assert.equal(parseError(manyTerms).code, PARSE_CODES.tooManyTerms);

  const deep = `${"(".repeat(33)}a = 1${")".repeat(33)}`;
  assert.equal(parseError(deep).code, PARSE_CODES.tooDeep);

  const manyMembership = `a IN (${Array.from({ length: 33 }, (_, index) => index).join(", ")})`;
  assert.equal(parseError(manyMembership).code, PARSE_CODES.tooManyTerms);
});

test("QueryParseError exposes code, position and a plain error view", () => {
  try {
    parseQuery("a =");
    assert.fail("expected a parse failure");
  } catch (error) {
    assert.ok(error instanceof QueryParseError);
    assert.equal(error.code, PARSE_CODES.expectedValue);
    assert.equal(error.position, 3);
    assert.equal(error.length, 1);
    assert.match(error.message, /Expected a value at position 3/);
    assert.deepEqual(error.asError(), {
      code: PARSE_CODES.expectedValue,
      message: "Expected a value",
      position: 3,
      length: 1,
    });
  }
});

test("tryParse captures outcomes instead of raising", () => {
  const ok = tryParse("a = 1");
  assert.equal(ok.ok, true);
  assert.equal(ok.error, null);
  assert.equal(ok.query?.normalized, "a = 1");
  const bad = tryParse("a =");
  assert.equal(bad.ok, false);
  assert.equal(bad.query, null);
  assert.equal(bad.error?.code, PARSE_CODES.expectedValue);
});

test("scalar equality is strict about booleans and types", () => {
  assert.equal(scalarEqual(1, 1), true);
  assert.equal(scalarEqual(1, 1.0), true);
  assert.equal(scalarEqual("a", "a"), true);
  assert.equal(scalarEqual("a", "A"), false);
  assert.equal(scalarEqual(1, "1"), false);
  assert.equal(scalarEqual(true, 1), false);
  assert.equal(scalarEqual(false, false), true);
});

test("comparison operators cover equality, contains and ordering", () => {
  assert.equal(compareValues("=", 3, 3), "true");
  assert.equal(compareValues("=", 3, 4), "false");
  assert.equal(compareValues("!=", 3, 4), "true");
  assert.equal(compareValues("!=", "a", "a"), "false");
  assert.equal(compareValues("~", "Web Cache", "cache"), "true");
  assert.equal(compareValues("~", "Web Cache", "CACHE"), "true");
  assert.equal(compareValues("~", 12345, 234), "true");
  assert.equal(compareValues("~", "web", "xyz"), "false");
  assert.equal(compareValues(">", 5, 3), "true");
  assert.equal(compareValues(">", 3, 3), "false");
  assert.equal(compareValues(">=", 3, 3), "true");
  assert.equal(compareValues("<", 3, 5), "true");
  assert.equal(compareValues("<=", 3, 3), "true");
  assert.equal(compareValues("<", "a", "b"), "true");
  assert.equal(compareValues(">", "b", "a"), "true");
  assert.equal(compareValues(">", "5", 3), "false");
  assert.equal(compareValues("<", true, false), "false");
});

test("field resolution prefers an exact key then folds case", () => {
  const record: QueryRecord = { Name: "upper", name: "lower" };
  assert.deepEqual(resolveField(record, "Name"), {
    found: true,
    value: "upper",
  });
  assert.deepEqual(resolveField(record, "name"), {
    found: true,
    value: "lower",
  });
  assert.deepEqual(resolveField(record, "NAME"), {
    found: true,
    value: "upper",
  });
  assert.deepEqual(resolveField({ name: "only" }, "NAME"), {
    found: true,
    value: "only",
  });
  assert.deepEqual(resolveField(record, "missing"), {
    found: false,
    value: null,
  });
});

test("missing and null fields evaluate to unknown under negation", () => {
  const ast = parseExpression("a = 1");
  assert.equal(evaluateNode(ast, {}), "unknown");
  assert.equal(evaluateNode(ast, { a: null }), "unknown");
  assert.equal(matches(ast, {}), false);
  const negated = parseExpression("NOT a = 1");
  assert.equal(evaluateNode(negated, {}), "unknown");
  assert.equal(matches(negated, {}), false);
  assert.equal(matches(parseExpression('a != "x"'), {}), false);
});

test("boolean combinators follow Kleene semantics", () => {
  const orAst = parseExpression("a = 1 OR b = 2");
  assert.equal(evaluateNode(orAst, { a: 1 }), "true");
  assert.equal(evaluateNode(orAst, { a: 2 }), "unknown");
  const andAst = parseExpression("a = 1 AND b = 2");
  assert.equal(evaluateNode(andAst, { a: 1 }), "unknown");
  assert.equal(evaluateNode(andAst, { a: 1, b: 2 }), "true");
  assert.equal(evaluateNode(andAst, { a: 2, b: 3 }), "false");
  const negated = parseExpression("NOT (a = 1 OR b = 2)");
  assert.equal(evaluateNode(negated, { a: 2 }), "unknown");
  assert.equal(evaluateNode(negated, { a: 2, b: 3 }), "true");
});

test("membership matches only present scalar values", () => {
  const ast = parseExpression('severity IN ("high", "critical")');
  assert.equal(matches(ast, { severity: "high" }), true);
  assert.equal(matches(ast, { severity: "low" }), false);
  assert.equal(matches(ast, { severity: null }), false);
  assert.equal(matches(ast, {}), false);
  assert.equal(matches(ast, { severity: "HIGH" }), false);
});

test("evaluate reports match indices and the scanned count", () => {
  const result = evaluate(parseQuery('severity = "high" AND score > 8'), DOCS);
  assert.equal(result.scanned, 3);
  assert.deepEqual(
    result.matches.map((entry) => entry.index),
    [2],
  );
  assert.equal(result.matches[0].record.title, "SQL injection");
  assert.equal(result.expression, 'severity = "high" AND score > 8');
  assert.equal(evaluate(parseQuery("score > 100"), DOCS).matches.length, 0);
});

test("evaluator rejects non-scalar record values", () => {
  const record = { tags: ["a", "b"] } as unknown as QueryRecord;
  assert.throws(
    () => evaluateNode(parseExpression("tags = 1"), record),
    QueryEvaluationError,
  );
  const infinite = {
    score: Number.POSITIVE_INFINITY,
  } as unknown as QueryRecord;
  assert.throws(
    () => evaluateNode(parseExpression("score > 1"), infinite),
    QueryEvaluationError,
  );
});

test("facet aggregation counts values, missing fields and distinct values", () => {
  const [severity] = facetRecords(DOCS, ["severity"]);
  assert.equal(severity.field, "severity");
  assert.deepEqual(
    severity.values.map((entry) => [entry.value, entry.count]),
    [
      ["high", 2],
      ["low", 1],
    ],
  );
  assert.equal(severity.missing, 0);
  assert.equal(severity.distinct, 2);
  assert.equal(severity.total, 3);

  const [note] = facetRecords(DOCS, ["note"]);
  assert.deepEqual(note.values, []);
  assert.equal(note.missing, 3);
  assert.equal(note.distinct, 0);
});

test("facets discover fields and order ties by value", () => {
  const auto = facetRecords(DOCS);
  assert.deepEqual(
    auto.map((facet) => facet.field),
    ["active", "note", "score", "severity", "title"],
  );
  const ties = facetRecords(
    [{ tag: "b" }, { tag: "a" }, { tag: "b" }, { tag: "a" }],
    ["tag"],
  );
  assert.deepEqual(
    ties[0].values.map((entry) => entry.value),
    ["a", "b"],
  );
  assert.equal(ties[0].values[0].count, 2);
});

test("facet limits truncate values without losing distinct counts", () => {
  const [severity] = facetRecords(DOCS, ["severity"], 1);
  assert.equal(severity.values.length, 1);
  assert.equal(severity.distinct, 2);
  assert.throws(
    () => facetRecords(DOCS, ["severity"], 0),
    QueryEvaluationError,
  );
  assert.throws(() => facetRecords(DOCS, ["bad field"]), QueryEvaluationError);
});

test("facetMatches and facetRecords agree over the same matches", () => {
  const result = evaluate(parseQuery('severity = "high"'), DOCS);
  const fromMatches = facetMatches(result.matches, ["score"]);
  const fromRecords = facetRecords(
    result.matches.map((entry) => entry.record),
    ["score"],
  );
  assert.deepEqual(fromMatches, fromRecords);
  assert.equal(fromMatches[0].total, 2);
});

test("field names dedupe case-insensitively when facet fields are explicit", () => {
  const facets = facetRecords([{ Tag: "web" }], ["tag", "Tag"]);
  assert.equal(facets.length, 1);
  assert.equal(facets[0].field, "tag");
  assert.equal(facets[0].values[0].value, "web");
});

test("clustering groups matches by canonical field value", () => {
  const report = clusterRecords(DOCS, "severity");
  assert.equal(report.field, "severity");
  assert.deepEqual(
    report.clusters.map((cluster) => [
      cluster.key,
      cluster.count,
      [...cluster.samples],
    ]),
    [
      ["high", 2, [0, 2]],
      ["low", 1, [1]],
    ],
  );
  assert.equal(report.distinct, 2);
  assert.equal(report.missing, 0);
  assert.equal(report.total, 3);
});

test("clustering counts missing values and honors limits", () => {
  const report = clusterRecords(DOCS, "note");
  assert.deepEqual(report.clusters, []);
  assert.equal(report.missing, 3);
  assert.equal(report.distinct, 0);

  const limited = clusterRecords(DOCS, "severity", 1);
  assert.equal(limited.clusters.length, 1);
  assert.equal(limited.distinct, 2);

  assert.throws(() => clusterRecords(DOCS, ""), QueryEvaluationError);
  assert.throws(
    () => clusterRecords(DOCS, "severity", 0),
    QueryEvaluationError,
  );
});

test("clusterMatches reuses match indices as samples", () => {
  const result = evaluate(parseQuery("score > 4"), DOCS);
  const report = clusterMatches(result.matches, "severity");
  assert.equal(report.total, 2);
  assert.deepEqual([...report.clusters[0].samples], [0, 2]);
});

test("field profiles summarize presence, cardinality and kinds", () => {
  const [score] = profileRecords(DOCS, ["score"]);
  assert.deepEqual(score, {
    field: "score",
    present: 3,
    missing: 0,
    distinct: 3,
    kinds: ["integer"],
  });
  const mixed = profileRecords(
    [{ x: 1.5 }, { x: 2 }, { x: "s" }, { x: null }],
    ["x"],
  );
  assert.equal(mixed[0].present, 3);
  assert.equal(mixed[0].missing, 1);
  assert.deepEqual([...mixed[0].kinds], ["integer", "number", "string"]);
});

test("matchingFieldValues returns sorted distinct values", () => {
  const result = evaluate(parseQuery("active = true"), DOCS);
  assert.deepEqual(
    [...matchingFieldValues(result.matches, "severity")],
    ["high"],
  );
  assert.deepEqual([...matchingFieldValues(result.matches, "note")], []);
});

test("splitPrefix separates committed field prefixes", () => {
  assert.deepEqual(splitPrefix(""), {
    fieldPart: "",
    valuePart: "",
    explicit: false,
  });
  assert.deepEqual(splitPrefix("  ta "), {
    fieldPart: "ta",
    valuePart: "ta",
    explicit: false,
  });
  assert.deepEqual(splitPrefix("tag:"), {
    fieldPart: "tag",
    valuePart: "",
    explicit: true,
  });
  assert.deepEqual(splitPrefix("tag: w"), {
    fieldPart: "tag",
    valuePart: "w",
    explicit: true,
  });
  assert.deepEqual(splitPrefix('tag = "we'), {
    fieldPart: "tag",
    valuePart: "we",
    explicit: true,
  });
  assert.deepEqual(splitPrefix("a:b:c"), {
    fieldPart: "a",
    valuePart: "b:c",
    explicit: true,
  });
});

test("vocabulary normalization trims, dedupes and sorts", () => {
  const normalized = normalizeVocabulary({
    zeta: [" b", "a", "b", " "],
    alpha: ["two", "One"],
  });
  assert.deepEqual(Object.keys(normalized), ["alpha", "zeta"]);
  assert.deepEqual([...normalized.alpha], ["One", "two"]);
  assert.deepEqual([...normalized.zeta], ["a", "b"]);
});

test("candidate scoring ranks prefix, segment and contains", () => {
  assert.equal(scoreCandidate("severity", ""), 1);
  assert.equal(scoreCandidate("severity", "sev"), 3);
  assert.equal(scoreCandidate("http.status", "status"), 1);
  assert.equal(scoreCandidate("http.status", "status", true), 2);
  assert.equal(scoreCandidate("severity", "SEV"), 3);
  assert.equal(scoreCandidate("severity", "VER"), 1);
  assert.equal(scoreCandidate("severity", "xyz"), 0);
});

test("suggestions propose fields then matching values", () => {
  const vocabulary = {
    severity: ["high", "low"],
    tag: ["web", "api"],
  };
  const fields = suggestFromVocabulary(vocabulary, "s");
  assert.deepEqual(
    fields.map((entry) => [entry.kind, entry.field, entry.value]),
    [["field", "severity", null]],
  );

  const values = suggestFromVocabulary(vocabulary, "tag:w");
  assert.equal(values.length, 1);
  assert.equal(values[0].kind, "value");
  assert.equal(values[0].label, "tag: web");
  assert.equal(values[0].insertText, 'tag = "web"');
  assert.equal(values[0].score, 3);

  const allValues = suggestFromVocabulary(vocabulary, "severity:");
  assert.deepEqual(
    allValues.map((entry) => entry.value),
    ["high", "low"],
  );

  const unknownField = suggestFromVocabulary(vocabulary, "missing:x");
  assert.deepEqual(unknownField, []);
});

test("suggestions cap the limit and reject non-positive limits", () => {
  const vocabulary: Record<string, readonly string[]> = {};
  for (let index = 0; index < 40; index += 1) {
    vocabulary[`field_${String(index).padStart(2, "0")}`] = [];
  }
  assert.equal(suggestFromVocabulary(vocabulary, "field").length, 10);
  assert.equal(suggestFromVocabulary(vocabulary, "field", 3).length, 3);
  assert.equal(suggestFromVocabulary(vocabulary, "field", 100).length, 20);
  assert.throws(
    () => suggestFromVocabulary(vocabulary, "field", 0),
    RangeError,
  );
  assert.throws(
    () => suggestFromVocabulary(vocabulary, "field", 1.5),
    RangeError,
  );
});

const SAVED: readonly SavedSearch[] = [
  { id: 1, name: "High severity", query: 'severity = "high"', pinned: false },
  { id: 2, name: "Recent", query: "score > 5", pinned: true },
  { id: 3, name: "alpha", query: "active = true", pinned: false },
];

test("saved-search validation reports every structured issue", () => {
  const issues = validateSavedSearch({ name: " ", query: "" });
  assert.deepEqual(
    issues.map((entry) => [entry.code, entry.path]),
    [
      ["invalid_name", "name"],
      ["invalid_query", "query"],
    ],
  );
  assert.equal(issues[1].position, 0);

  const syntax = validateSavedSearch({ name: "x", query: "a =" });
  assert.equal(syntax[0].path, "query");
  assert.equal(syntax[0].code, PARSE_CODES.expectedValue);
  assert.equal(syntax[0].position, 3);

  const longName = validateSavedSearch({
    name: "x".repeat(81),
    query: "a = 1",
  });
  assert.equal(longName[0].code, "invalid_name");

  const longQuery = validateSavedSearch({
    name: "x",
    query: `a = "${"x".repeat(500)}"`,
  });
  assert.equal(longQuery[0].code, "too_long");

  const pinned = validateSavedSearch({
    name: "x",
    query: "a = 1",
    pinned: "yes" as unknown as boolean,
  });
  assert.deepEqual(
    pinned.map((entry) => [entry.code, entry.path]),
    [["invalid_type", "pinned"]],
  );

  assert.deepEqual(
    validateSavedSearch({ name: "x", query: "a = 1", pinned: true }),
    [],
  );
});

test("saved-search ids are monotonic and never reused", () => {
  assert.equal(nextSavedId([]), 1);
  assert.equal(nextSavedId(SAVED), 4);
  assert.equal(
    nextSavedId([{ id: 9, name: "x", query: "a = 1", pinned: false }]),
    10,
  );
  assert.equal(normalizeSavedName("  spaced  "), "spaced");
});

test("saved searches sort pinned first then by folded name", () => {
  const sorted = sortSavedSearches(SAVED);
  assert.deepEqual(
    sorted.map((entry) => entry.id),
    [2, 3, 1],
  );
  const unpinned = sortSavedSearches(SAVED, false);
  assert.deepEqual(
    unpinned.map((entry) => entry.id),
    [3, 1, 2],
  );
});

test("saved searches are found by folded name", () => {
  assert.equal(findSavedByName(SAVED, "  HIGH severity ")?.id, 1);
  assert.equal(findSavedByName(SAVED, "missing"), null);
});

test("upsert keeps saved searches ordered by id", () => {
  const updated = upsertSavedSearch(SAVED, {
    id: 2,
    name: "Renamed",
    query: "x = 1",
    pinned: false,
  });
  assert.deepEqual(
    updated.map((entry) => entry.id),
    [1, 2, 3],
  );
  assert.equal(updated[1].name, "Renamed");
  const added = upsertSavedSearch(SAVED, {
    id: 7,
    name: "New",
    query: "x = 1",
    pinned: false,
  });
  assert.equal(added[added.length - 1].id, 7);
});

test("adding a saved search validates and assigns a fresh id", () => {
  const added = addSavedSearch(SAVED, {
    name: "  Web  ",
    query: '  tag = "web"  ',
  });
  const entry = added[added.length - 1];
  assert.equal(entry.id, 4);
  assert.equal(entry.name, "Web");
  assert.equal(entry.query, 'tag = "web"');
  assert.equal(entry.pinned, false);

  assert.throws(
    () => addSavedSearch(SAVED, { name: "recent", query: "a = 1" }),
    SavedSearchError,
  );
  assert.throws(
    () => addSavedSearch(SAVED, { name: "x", query: "" }),
    SavedSearchError,
  );
  try {
    addSavedSearch(SAVED, { name: "x", query: "a =" });
    assert.fail("expected a validation failure");
  } catch (error) {
    assert.ok(error instanceof SavedSearchError);
    assert.equal(error.issues[0].code, PARSE_CODES.expectedValue);
  }
});

test("updating a saved search validates patches and unknown ids", () => {
  const pinned = updateSavedSearch(SAVED, 1, { pinned: true });
  assert.equal(pinned.find((entry) => entry.id === 1)?.pinned, true);
  const renamed = updateSavedSearch(SAVED, 1, { name: "Renamed" });
  assert.equal(renamed.find((entry) => entry.id === 1)?.name, "Renamed");
  assert.throws(
    () => updateSavedSearch(SAVED, 99, { name: "x" }),
    SavedSearchError,
  );
  assert.throws(
    () => updateSavedSearch(SAVED, 1, { name: "Recent" }),
    SavedSearchError,
  );
  assert.throws(
    () => updateSavedSearch(SAVED, 1, { query: "a =" }),
    SavedSearchError,
  );
});

test("deleting and pinning saved searches stays pure", () => {
  const removed = deleteSavedSearch(SAVED, 2);
  assert.deepEqual(
    removed.map((entry) => entry.id),
    [1, 3],
  );
  assert.equal(SAVED.length, 3);
  const toggled = pinSavedSearch(SAVED, 1);
  assert.equal(toggled.find((entry) => entry.id === 1)?.pinned, true);
  const explicit = pinSavedSearch(SAVED, 2, false);
  assert.equal(explicit.find((entry) => entry.id === 2)?.pinned, false);
  assert.throws(() => pinSavedSearch(SAVED, 99), SavedSearchError);
});

const RECORDS: readonly QueryRecord[] = [
  {
    title: "SQL injection in login",
    severity: "high",
    score: 9,
    resolved: false,
  },
  { title: "Open redirect", severity: "low", score: 3, resolved: true },
  {
    title: "Missing CSP header",
    severity: "medium",
    score: 5,
    resolved: false,
  },
];

test("initial query state is empty and idle", () => {
  const state = initialQueryState();
  assert.equal(state.text, "");
  assert.equal(state.document, null);
  assert.equal(state.error, null);
  assert.equal(state.status, "idle");
  assert.deepEqual(state.records, []);
  assert.equal(state.activeSavedId, null);
  assert.equal(selectedFacetCount(state), 0);
  assert.equal(activeSuggestion(state), null);
  assert.equal(initialQueryState({ text: "a = 1" }).text, "a = 1");
});

test("text actions parse, reset results and surface errors", () => {
  const valid = queryReducer(initialQueryState(), {
    type: "text/set",
    text: 'severity = "high"',
  });
  assert.equal(valid.status, "ok");
  assert.equal(valid.error, null);
  assert.equal(valid.document?.normalized, 'severity = "high"');
  assert.equal(valid.result, null);

  const invalid = queryReducer(initialQueryState(), {
    type: "text/set",
    text: "a =",
  });
  assert.equal(invalid.status, "error");
  assert.equal(invalid.document, null);
  assert.equal(invalid.message, "Expected a value");

  const cleared = queryReducer(valid, { type: "text/set", text: "" });
  assert.equal(cleared.status, "idle");
  assert.equal(cleared.document, null);
  assert.equal(cleared.message, "");
});

test("text actions derive suggestions from the vocabulary", () => {
  const state = queryReducer(
    initialQueryState({ vocabulary: { severity: ["high", "low"] } }),
    { type: "text/set", text: "sev" },
  );
  assert.equal(state.suggestions.length, 1);
  assert.equal(state.suggestions[0].field, "severity");
  assert.equal(state.suggestionIndex, 0);
});

test("running a query evaluates records and records history", () => {
  const typed = queryReducer(initialQueryState(), {
    type: "text/set",
    text: 'severity = "high"',
  });
  const ran = queryReducer(typed, { type: "query/run", records: RECORDS });
  assert.equal(ran.status, "ok");
  assert.equal(ran.result?.matches.length, 1);
  assert.equal(ran.result?.scanned, 3);
  assert.deepEqual(ran.history, ['severity = "high"']);
  assert.equal(ran.message, "1 of 3 records matched");
  assert.equal(ran.clusters, null);
  assert.ok(ran.facets.length > 0);
});

test("running an invalid query keeps records but clears results", () => {
  const typed = queryReducer(initialQueryState(), {
    type: "text/set",
    text: "a =",
  });
  const ran = queryReducer(typed, { type: "query/run", records: RECORDS });
  assert.equal(ran.status, "error");
  assert.equal(ran.result, null);
  assert.deepEqual(ran.records, RECORDS);
  assert.equal(ran.message, "Expected a value");
});

test("records and vocabulary actions replace state deterministically", () => {
  const withRecords = queryReducer(initialQueryState(), {
    type: "records/set",
    records: RECORDS,
  });
  assert.equal(withRecords.records.length, 3);
  const withVocabulary = queryReducer(withRecords, {
    type: "vocabulary/set",
    vocabulary: { severity: ["high"] },
  });
  assert.deepEqual(withVocabulary.vocabulary, { severity: ["high"] });
  assert.deepEqual(
    withVocabulary.suggestions.map((entry) => [entry.kind, entry.field]),
    [["field", "severity"]],
  );
});

test("facet toggles narrow results and clear restores them", () => {
  const typed = queryReducer(initialQueryState(), {
    type: "text/set",
    text: 'severity = "high"',
  });
  const ran = queryReducer(typed, { type: "query/run", records: RECORDS });
  const toggled = queryReducer(ran, {
    type: "facet/toggle",
    field: "severity",
    value: "high",
  });
  assert.deepEqual(toggled.selectedFacets, { severity: ["high"] });
  assert.equal(toggled.result?.matches.length, 1);
  assert.equal(selectedFacetCount(toggled), 1);

  const other = queryReducer(toggled, {
    type: "facet/toggle",
    field: "severity",
    value: "high",
  });
  assert.deepEqual(other.selectedFacets, {});

  const cleared = queryReducer(toggled, {
    type: "facet/clear",
    field: "severity",
  });
  assert.deepEqual(cleared.selectedFacets, {});
  const clearedAll = queryReducer(toggled, { type: "facet/clear" });
  assert.deepEqual(clearedAll.selectedFacets, {});
});

test("facet selection filters on case-insensitive field names", () => {
  const typed = queryReducer(initialQueryState(), {
    type: "text/set",
    text: 'severity = "high"',
  });
  const ran = queryReducer(typed, { type: "query/run", records: RECORDS });
  const toggled = queryReducer(ran, {
    type: "facet/toggle",
    field: "Severity",
    value: "high",
  });
  assert.equal(toggled.result?.matches.length, 1);
});

test("cluster actions regroup the current matches", () => {
  const typed = queryReducer(initialQueryState(), {
    type: "text/set",
    text: 'severity = "high"',
  });
  const ran = queryReducer(typed, { type: "query/run", records: RECORDS });
  const clustered = queryReducer(ran, {
    type: "cluster/field",
    field: "severity",
  });
  assert.equal(clustered.clusterField, "severity");
  assert.equal(clustered.clusters?.field, "severity");
  assert.deepEqual(
    clustered.clusters?.clusters.map((entry) => entry.key),
    ["high"],
  );
  const cleared = queryReducer(clustered, {
    type: "cluster/field",
    field: "  ",
  });
  assert.equal(cleared.clusters, null);
});

test("cluster actions are inert before a query runs", () => {
  const clustered = queryReducer(initialQueryState(), {
    type: "cluster/field",
    field: "severity",
  });
  assert.equal(clustered.clusters, null);
  assert.equal(clustered.clusterField, "severity");
});

test("suggestion navigation wraps and accepts the active entry", () => {
  const typed = queryReducer(
    initialQueryState({ vocabulary: { severity: ["high", "low"] } }),
    { type: "text/set", text: "severity:" },
  );
  assert.equal(typed.suggestions.length, 2);
  const moved = queryReducer(typed, { type: "suggestion/move", delta: -1 });
  assert.equal(moved.suggestionIndex, 1);
  const forward = queryReducer(moved, { type: "suggestion/move", delta: 1 });
  assert.equal(forward.suggestionIndex, 0);
  const accepted = queryReducer(forward, { type: "suggestion/accept" });
  assert.equal(accepted.text, 'severity = "high"');
  assert.equal(accepted.status, "ok");
  const explicit = queryReducer(typed, { type: "suggestion/accept", index: 1 });
  assert.equal(explicit.text, 'severity = "low"');
  const empty = queryReducer(initialQueryState(), {
    type: "suggestion/move",
    delta: 1,
  });
  assert.equal(empty.suggestionIndex, 0);
  const untouched = initialQueryState();
  assert.equal(
    queryReducer(untouched, { type: "suggestion/accept" }),
    untouched,
  );
});

test("history pushes dedupe consecutive entries and stay bounded", () => {
  let state = initialQueryState();
  state = queryReducer(state, { type: "history/push", query: "a = 1" });
  state = queryReducer(state, { type: "history/push", query: "a = 1" });
  assert.deepEqual(state.history, ["a = 1"]);
  state = queryReducer(state, { type: "history/push", query: "  " });
  assert.deepEqual(state.history, ["a = 1"]);
  for (let index = 0; index < 55; index += 1) {
    state = queryReducer(state, {
      type: "history/push",
      query: `q = ${index}`,
    });
  }
  assert.equal(state.history.length, 50);
  assert.equal(state.history[49], "q = 54");
  assert.equal(state.history[0], "q = 5");
});

test("saved-search actions apply, pin and delete entries", () => {
  const saved: SavedSearch[] = [
    { id: 1, name: "High", query: 'severity = "high"', pinned: false },
    { id: 2, name: "Low", query: 'severity = "low"', pinned: true },
  ];
  let state = queryReducer(initialQueryState(), { type: "saved/set", saved });
  assert.equal(state.saved.length, 2);
  state = queryReducer(state, {
    type: "saved/upsert",
    saved: {
      id: 3,
      name: "Medium",
      query: 'severity = "medium"',
      pinned: false,
    },
  });
  assert.deepEqual(
    state.saved.map((entry) => entry.id),
    [1, 2, 3],
  );
  state = queryReducer(state, {
    type: "saved/upsert",
    saved: {
      id: 2,
      name: "Low renamed",
      query: 'severity = "low"',
      pinned: true,
    },
  });
  assert.equal(state.saved.length, 3);
  assert.equal(
    state.saved.find((entry) => entry.id === 2)?.name,
    "Low renamed",
  );
  state = queryReducer(state, { type: "saved/apply", saved: saved[0] });
  assert.equal(state.text, 'severity = "high"');
  assert.equal(state.activeSavedId, 1);
  assert.equal(state.status, "ok");
  state = queryReducer(state, { type: "saved/pin", id: 1 });
  assert.equal(state.saved.find((entry) => entry.id === 1)?.pinned, true);
  state = queryReducer(state, { type: "saved/delete", id: 1 });
  assert.equal(state.saved.length, 2);
  assert.equal(state.activeSavedId, null);
});

test("hydrate merges partial state over defaults and reset restores them", () => {
  const hydrated = queryReducer(initialQueryState({ text: "old" }), {
    type: "state/hydrate",
    state: { text: "a = 1", status: "ok" },
  });
  assert.equal(hydrated.text, "a = 1");
  assert.equal(hydrated.status, "ok");
  assert.deepEqual(hydrated.records, []);
  const reset = queryReducer(hydrated, { type: "state/reset" });
  assert.deepEqual(reset, initialQueryState());
});

test("active suggestion reflects the current index", () => {
  const typed = queryReducer(
    initialQueryState({ vocabulary: { severity: ["high", "low"] } }),
    { type: "text/set", text: "severity:" },
  );
  assert.equal(activeSuggestion(typed)?.value, "high");
  const moved = queryReducer(typed, { type: "suggestion/move", delta: 1 });
  assert.equal(activeSuggestion(moved)?.value, "low");
});

function envelope(data: unknown, meta: Record<string, unknown> = {}): ApiReply {
  return {
    status: 200,
    body: {
      data,
      meta: {
        request_id: "req-000001",
        version: "6.0",
        page: 1,
        per_page: 50,
        total: 1,
        etag: "etag",
        ...meta,
      },
    },
  };
}

function failure(
  status: number,
  code: string,
  message: string,
  details: Record<string, unknown> = {},
): ApiReply {
  return {
    status,
    body: {
      error: { code, message, details },
      meta: {
        request_id: "req-000002",
        version: "6.0",
        page: 1,
        per_page: 50,
        total: 0,
        etag: "",
      },
    },
  };
}

test("request ids are monotonic zero-padded strings", () => {
  assert.equal(requestId(1), "req-000001");
  assert.equal(requestId(42), "req-000042");
  assert.throws(() => requestId(0), RangeError);
  assert.throws(() => requestId(1.5), RangeError);
});

test("decodeMeta translates snake_case metadata with defaults", () => {
  const meta = decodeMeta({
    request_id: "req-000009",
    version: "6.1",
    page: 2,
    per_page: 10,
    total: 11,
    etag: "abc",
  });
  assert.deepEqual(meta, {
    requestId: "req-000009",
    version: "6.1",
    page: 2,
    perPage: 10,
    total: 11,
    etag: "abc",
  });
  const defaults = decodeMeta({});
  assert.equal(defaults.version, "6.0");
  assert.equal(defaults.page, 1);
  assert.equal(defaults.perPage, 50);
  assert.throws(() => decodeMeta(null), QueryApiError);
});

test("unwrapReply returns data or raises a typed error", () => {
  assert.deepEqual(unwrapReply<{ ok: boolean }>(envelope({ ok: true })), {
    ok: true,
  });
  try {
    unwrapReply(
      failure(400, "expected_value", "Expected a value", {
        position: 3,
        length: 0,
      }),
    );
    assert.fail("expected an API error");
  } catch (error) {
    assert.ok(error instanceof QueryApiError);
    assert.equal(error.status, 400);
    assert.equal(error.code, "expected_value");
    assert.equal(error.message, "Expected a value");
    assert.deepEqual(error.details, { position: 3, length: 0 });
    assert.deepEqual(error.issues, []);
    assert.deepEqual(error.asBody(), {
      code: "expected_value",
      message: "Expected a value",
      details: { position: 3, length: 0 },
    });
  }
  assert.throws(() => unwrapReply({ status: 500, body: {} }), QueryApiError);
  assert.throws(() => unwrapReply({ status: 200, body: {} }), QueryApiError);
});

test("API errors decode structured validation issues", () => {
  const reply = failure(422, "validation_failed", "invalid", {
    issues: [
      { code: "invalid_name", message: "Name is required", path: "name" },
      {
        code: "invalid_query",
        message: "Query is invalid",
        path: "query",
        position: 4,
      },
      { code: 7 },
      "ignored",
    ],
  });
  try {
    unwrapReply(reply);
    assert.fail("expected an API error");
  } catch (error) {
    assert.ok(error instanceof QueryApiError);
    assert.deepEqual(error.issues, [
      { code: "invalid_name", message: "Name is required", path: "name" },
      {
        code: "invalid_query",
        message: "Query is invalid",
        path: "query",
        position: 4,
      },
      { code: "invalid", message: "Invalid value", path: "" },
    ]);
  }
});

test("memory transport adapts a plain handler", async () => {
  const transport = createMemoryTransport((route, payload) =>
    envelope({ route, payload }),
  );
  const reply = await transport({
    route: "query.parse",
    payload: { query: "a = 1" },
  });
  assert.deepEqual(reply.body.data, {
    route: "query.parse",
    payload: { query: "a = 1" },
  });
});

test("decoders rebuild documents, results, facets and clusters", () => {
  const document = parseQuery('severity = "high" AND score > 3');
  const wireDocument = {
    expression: document.expression,
    normalized: document.normalized,
    term_count: document.termCount,
    fields: [...document.fields],
    stats: {
      terms: document.stats.terms,
      comparisons: document.stats.comparisons,
      memberships: document.stats.memberships,
      boolean_ops: document.stats.booleanOps,
      negations: document.stats.negations,
      depth: document.stats.depth,
      fields: [...document.stats.fields],
    },
    ast: document.ast,
  };
  assert.deepEqual(decodeQueryDocument(wireDocument), document);

  const result = evaluate(document, DOCS);
  const wireResult = {
    expression: result.expression,
    normalized: result.normalized,
    scanned: result.scanned,
    total: result.matches.length,
    rejected: result.scanned - result.matches.length,
    matches: result.matches.map((match) => ({
      index: match.index,
      record: match.record,
    })),
  };
  assert.deepEqual(decodeEvaluationResult(wireResult), result);

  const facets = facetRecords(DOCS, ["severity"]);
  assert.deepEqual(decodeFacet(facets[0]), facets[0]);

  const clusters = clusterRecords(DOCS, "severity");
  assert.deepEqual(decodeClusterReport(clusters), clusters);

  const saved = decodeSavedSearch({
    id: 3,
    name: "x",
    query: "a = 1",
    pinned: true,
  });
  assert.deepEqual(saved, { id: 3, name: "x", query: "a = 1", pinned: true });
  assert.equal(
    decodeSavedSearch({ id: 3, name: "x", query: "a = 1", pinned: "yes" })
      .pinned,
    false,
  );

  const suggestion = decodeSuggestion({
    field: "severity",
    kind: "value",
    value: "high",
    label: "severity: high",
    insert_text: 'severity = "high"',
    score: 3,
  });
  assert.equal(suggestion.kind, "value");
  assert.equal(suggestion.insertText, 'severity = "high"');
  assert.equal(
    decodeSuggestion({ field: "severity", kind: "weird" }).kind,
    "field",
  );
});

test("document decoders reject malformed payloads", () => {
  assert.throws(() => decodeQueryDocument({}), QueryApiError);
  assert.throws(
    () =>
      decodeQueryDocument({
        ast: {
          kind: "comparison",
          field: "a",
          operator: "==",
          value: 1,
          position: 0,
        },
      }),
    QueryApiError,
  );
  assert.throws(
    () =>
      decodeQueryDocument({
        ast: { kind: "comparison", field: "a", operator: "=", value: 1 },
      }),
    QueryApiError,
  );
  assert.throws(
    () => decodeQueryDocument({ ast: { kind: "mystery" } }),
    QueryApiError,
  );
  assert.throws(
    () =>
      decodeEvaluationResult({
        matches: [{ index: 0, record: { tags: ["a"] } }],
      }),
    QueryApiError,
  );
});

function clientFixture(): {
  readonly requests: {
    route: string;
    payload: Readonly<Record<string, unknown>>;
  }[];
  readonly transport: QueryTransport;
  readonly saved: SavedSearch[];
} {
  const document = parseQuery('severity = "high" AND score > 3');
  const result = evaluate(document, DOCS);
  const facets = facetRecords(result.matches, ["severity"]);
  const clusters = clusterRecords(result.matches, "severity");
  const saved: SavedSearch[] = [
    { id: 1, name: "High severity", query: 'severity = "high"', pinned: false },
    { id: 2, name: "Recent", query: "score > 5", pinned: true },
  ];
  const requests: {
    route: string;
    payload: Readonly<Record<string, unknown>>;
  }[] = [];
  const execution = {
    result: {
      expression: result.expression,
      normalized: result.normalized,
      scanned: result.scanned,
      total: result.matches.length,
      rejected: result.scanned - result.matches.length,
      matches: result.matches.map((match) => ({
        index: match.index,
        record: match.record,
      })),
    },
    facets,
    clusters,
  };
  const transport: QueryTransport = (request) => {
    requests.push({ route: request.route, payload: request.payload });
    switch (request.route) {
      case QUERY_ROUTES.parse:
        return envelope({
          expression: document.expression,
          normalized: document.normalized,
          term_count: document.termCount,
          fields: [...document.fields],
          stats: {
            terms: document.stats.terms,
            comparisons: document.stats.comparisons,
            memberships: document.stats.memberships,
            boolean_ops: document.stats.booleanOps,
            negations: document.stats.negations,
            depth: document.stats.depth,
            fields: [...document.stats.fields],
          },
          ast: document.ast,
        });
      case QUERY_ROUTES.execute:
      case QUERY_ROUTES.savedRun:
        return envelope(execution);
      case QUERY_ROUTES.facets:
        return envelope({ expression: document.expression, facets });
      case QUERY_ROUTES.cluster:
        return envelope({ expression: document.expression, clusters });
      case QUERY_ROUTES.suggest:
        return envelope({
          prefix: "s",
          suggestions: [
            {
              field: "severity",
              kind: "field",
              value: null,
              label: "severity",
              insert_text: "severity",
              score: 3,
            },
          ],
        });
      case QUERY_ROUTES.savedList:
        return envelope(saved, { total: saved.length, page: 1, per_page: 1 });
      case QUERY_ROUTES.savedSave:
        return envelope({ id: 3, name: "New", query: "a = 1", pinned: false });
      case QUERY_ROUTES.savedUpdate:
        return envelope({
          id: 1,
          name: "Renamed",
          query: "a = 1",
          pinned: true,
        });
      case QUERY_ROUTES.savedDelete:
        return envelope({ id: 1, deleted: true });
      case QUERY_ROUTES.savedPin:
        return envelope({
          id: 1,
          name: "High severity",
          query: 'severity = "high"',
          pinned: true,
        });
      case QUERY_ROUTES.vocabularyList:
        return envelope({ fields: { severity: ["high", "low"] } });
      case QUERY_ROUTES.vocabularySet:
        return envelope({ field: "tag", values: ["web"] });
      case QUERY_ROUTES.history:
        return envelope({ history: ["a = 1"], recent: ["a = 1"] });
      case QUERY_ROUTES.health:
        return envelope({
          status: "ok",
          saved: 2,
          pinned: 1,
          next_id: 3,
          vocabulary_fields: 1,
          vocabulary_values: 2,
          history: 1,
          max_query_length: 500,
        });
      case QUERY_ROUTES.validate:
        return envelope({ ok: true, issues: [] });
      default:
        return failure(404, "unknown_route", `Unknown route: ${request.route}`);
    }
  };
  return { requests, transport, saved };
}

test("query client decodes every typed route", async () => {
  const fixture = clientFixture();
  const client = createQueryClient(fixture.transport);

  const document = await client.parse('severity = "high" AND score > 3');
  assert.equal(document.normalized, 'severity = "high" AND score > 3');

  const execution = await client.execute(document.expression, DOCS, {
    facetFields: ["severity"],
    clusterField: "severity",
  });
  assert.equal(execution.result.matches.length, 2);
  assert.equal(execution.facets.length, 1);
  assert.equal(execution.clusters?.field, "severity");

  const executeRequest = fixture.requests.find(
    (entry) => entry.route === QUERY_ROUTES.execute,
  );
  assert.deepEqual(executeRequest?.payload.facet_fields, ["severity"]);
  assert.equal(executeRequest?.payload.cluster_field, "severity");

  await client.execute(document.expression, DOCS);
  const bareRequest = fixture.requests.filter(
    (entry) => entry.route === QUERY_ROUTES.execute,
  )[1];
  assert.equal("facet_fields" in bareRequest.payload, false);
  assert.equal("cluster_field" in bareRequest.payload, false);

  const facets = await client.facets(document.expression, DOCS, ["severity"]);
  assert.equal(facets.expression, document.expression);
  assert.equal(facets.facets.length, 1);

  const clusters = await client.cluster(document.expression, DOCS, "severity");
  assert.equal(clusters.clusters.field, "severity");

  const suggestions = await client.suggest("s", 5);
  assert.equal(suggestions.prefix, "s");
  assert.equal(suggestions.suggestions[0].field, "severity");

  const savedList = await client.savedList(1, 1);
  assert.equal(savedList.items.length, 2);
  assert.equal(savedList.page, 1);
  assert.equal(savedList.perPage, 1);
  assert.equal(savedList.total, 2);

  assert.equal((await client.savedSave("New", "a = 1")).id, 3);
  assert.equal((await client.savedUpdate(1, { pinned: true })).pinned, true);
  assert.deepEqual(await client.savedDelete(1), { id: 1, deleted: true });
  assert.equal((await client.savedPin(1, true)).pinned, true);
  assert.equal((await client.savedRun(1, DOCS)).result.scanned, 3);

  const pinRequest = fixture.requests.find(
    (entry) => entry.route === QUERY_ROUTES.savedPin,
  );
  assert.equal(pinRequest?.payload.pinned, true);

  assert.deepEqual(await client.vocabularyList(), {
    severity: ["high", "low"],
  });
  assert.deepEqual(await client.vocabularySet("tag", ["web"]), {
    field: "tag",
    values: ["web"],
  });
  assert.deepEqual(await client.history(5), {
    history: ["a = 1"],
    recent: ["a = 1"],
  });
  const health = await client.health();
  assert.equal(health.status, "ok");
  assert.equal(health.nextId, 3);
  assert.equal(health.maxQueryLength, 500);
  assert.deepEqual(await client.validate("a = 1"), { ok: true, issues: [] });
});

test("query client omits optional pin payloads and propagates errors", async () => {
  const requests: {
    route: string;
    payload: Readonly<Record<string, unknown>>;
  }[] = [];
  const transport: QueryTransport = (request) => {
    requests.push({ route: request.route, payload: request.payload });
    if (request.route === QUERY_ROUTES.parse) {
      return failure(400, "unexpected_token", "Unexpected token", {
        position: 2,
        length: 1,
      });
    }
    if (request.route === QUERY_ROUTES.savedPin) {
      return envelope({ id: 1, name: "x", query: "a = 1", pinned: true });
    }
    return failure(500, "boom", "Server exploded");
  };
  const client = createQueryClient(transport);
  await assert.rejects(client.parse("a"), (error: unknown) => {
    assert.ok(error instanceof QueryApiError);
    assert.equal(error.code, "unexpected_token");
    assert.equal(error.status, 400);
    assert.deepEqual(error.details, { position: 2, length: 1 });
    return true;
  });
  await client.savedPin(1);
  assert.equal("pinned" in requests[1].payload, false);
  await assert.rejects(client.history(), QueryApiError);
});

test("query client rejects unknown routes through the transport", async () => {
  const client = createQueryClient(
    createMemoryTransport((route) =>
      failure(404, "unknown_route", `Unknown route: ${route}`),
    ),
  );
  await assert.rejects(client.health(), (error: unknown) => {
    assert.ok(error instanceof QueryApiError);
    assert.equal(error.code, "unknown_route");
    return true;
  });
});
