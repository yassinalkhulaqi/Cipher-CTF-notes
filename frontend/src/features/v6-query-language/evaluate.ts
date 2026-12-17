/**
 * Deterministic evaluator, facet aggregation and clustering.
 *
 * Missing fields (absent or null) produce the Kleene `unknown` truth value, so
 * negation stays consistent: `NOT field = "x"` does not match a record that has
 * no `field`, exactly like `field != "x"`.
 */

import {
  MAX_CLUSTERS,
  MAX_CLUSTER_SAMPLES,
  MAX_FACET_VALUES,
  formatScalar,
  isFieldName,
  truthAnd,
  truthFrom,
  truthNot,
  truthOr,
  type Cluster,
  type ClusterReport,
  type ComparisonOperator,
  type EvaluationResult,
  type Facet,
  type FacetValue,
  type Match,
  type QueryDocument,
  type QueryNode,
  type QueryRecord,
  type RecordValue,
  type ScalarValue,
  type Truth,
} from "./types";

/** Raised when a record cannot be evaluated by the query engine. */
export class QueryEvaluationError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "QueryEvaluationError";
  }
}

export interface FieldResolution {
  readonly found: boolean;
  readonly value: RecordValue;
}

/** Resolve a field exactly first, then case-insensitively. */
export function resolveField(
  record: QueryRecord,
  fieldName: string,
): FieldResolution {
  if (Object.prototype.hasOwnProperty.call(record, fieldName)) {
    return { found: true, value: record[fieldName] };
  }
  const folded = fieldName.toLowerCase();
  for (const key of Object.keys(record)) {
    if (key.toLowerCase() === folded)
      return { found: true, value: record[key] };
  }
  return { found: false, value: null };
}

function requireRecordValue(value: unknown, fieldName: string): RecordValue {
  if (value === null) return null;
  if (typeof value === "string" || typeof value === "boolean") return value;
  if (typeof value === "number") {
    if (!Number.isFinite(value)) {
      throw new QueryEvaluationError(
        `Field ${JSON.stringify(fieldName)} must be finite`,
      );
    }
    return value;
  }
  throw new QueryEvaluationError(
    `Field ${JSON.stringify(fieldName)} must be a string, number, boolean or null`,
  );
}

/** Compare two scalars with strict boolean and numeric semantics. */
export function scalarEqual(
  actual: ScalarValue,
  expected: ScalarValue,
): boolean {
  if (typeof actual === "boolean" || typeof expected === "boolean") {
    return (
      typeof actual === "boolean" &&
      typeof expected === "boolean" &&
      actual === expected
    );
  }
  if (typeof actual === "number" && typeof expected === "number")
    return actual === expected;
  if (typeof actual === "string" && typeof expected === "string")
    return actual === expected;
  return false;
}

function containsValue(actual: ScalarValue, expected: ScalarValue): boolean {
  return formatScalar(actual)
    .toLowerCase()
    .includes(formatScalar(expected).toLowerCase());
}

/** Apply one comparison operator to two present scalar values. */
export function compareValues(
  operator: ComparisonOperator,
  actual: ScalarValue,
  expected: ScalarValue,
): Truth {
  if (operator === "=") return truthFrom(scalarEqual(actual, expected));
  if (operator === "!=") return truthFrom(!scalarEqual(actual, expected));
  if (operator === "~") return truthFrom(containsValue(actual, expected));
  if (typeof actual === "number" && typeof expected === "number") {
    if (operator === ">") return truthFrom(actual > expected);
    if (operator === "<") return truthFrom(actual < expected);
    if (operator === ">=") return truthFrom(actual >= expected);
    return truthFrom(actual <= expected);
  }
  if (typeof actual === "string" && typeof expected === "string") {
    if (operator === ">") return truthFrom(actual > expected);
    if (operator === "<") return truthFrom(actual < expected);
    if (operator === ">=") return truthFrom(actual >= expected);
    return truthFrom(actual <= expected);
  }
  return "false";
}

/** Evaluate an AST node over one record. */
export function evaluateNode(node: QueryNode, record: QueryRecord): Truth {
  if (node.kind === "comparison") {
    const resolved = resolveField(record, node.field);
    const value = requireRecordValue(resolved.value, node.field);
    if (!resolved.found || value === null) return "unknown";
    return compareValues(node.operator, value, node.value);
  }
  if (node.kind === "membership") {
    const resolved = resolveField(record, node.field);
    const value = requireRecordValue(resolved.value, node.field);
    if (!resolved.found || value === null) return "unknown";
    return truthFrom(
      node.values.some((candidate) => scalarEqual(value, candidate)),
    );
  }
  if (node.kind === "not") return truthNot(evaluateNode(node.operand, record));
  if (node.operator === "and") {
    let outcome: Truth = "true";
    for (const operand of node.operands) {
      outcome = truthAnd(outcome, evaluateNode(operand, record));
      if (outcome === "false") return "false";
    }
    return outcome;
  }
  let outcome: Truth = "false";
  for (const operand of node.operands) {
    outcome = truthOr(outcome, evaluateNode(operand, record));
    if (outcome === "true") return "true";
  }
  return outcome;
}

/** Return whether a record definitely satisfies a node. */
export function matches(node: QueryNode, record: QueryRecord): boolean {
  return evaluateNode(node, record) === "true";
}

/** Evaluate a parsed document over records. */
export function evaluate(
  document: QueryDocument,
  records: readonly QueryRecord[],
): EvaluationResult {
  const collected: Match[] = [];
  records.forEach((record, index) => {
    if (matches(document.ast, record)) collected.push({ index, record });
  });
  return {
    expression: document.expression,
    normalized: document.normalized,
    scanned: records.length,
    matches: collected,
  };
}

function compareText(left: string, right: string): number {
  if (left < right) return -1;
  if (left > right) return 1;
  return 0;
}

function normalizeFields(
  fields: readonly string[],
  records: readonly QueryRecord[],
): readonly string[] {
  if (fields.length === 0) {
    const observed = new Set<string>();
    for (const record of records)
      for (const key of Object.keys(record)) observed.add(key);
    return [...observed].sort(compareText);
  }
  const resolved: string[] = [];
  const seen = new Set<string>();
  for (const entry of fields) {
    if (!isFieldName(entry.trim())) {
      throw new QueryEvaluationError(
        `Invalid facet field: ${JSON.stringify(entry)}`,
      );
    }
    const name = entry.trim();
    const folded = name.toLowerCase();
    if (seen.has(folded)) continue;
    seen.add(folded);
    resolved.push(name);
  }
  return resolved;
}

/** Aggregate per-field value counts over matching records. */
export function facetMatches(
  matches: readonly Match[],
  fields: readonly string[] = [],
  limit = MAX_FACET_VALUES,
): readonly Facet[] {
  if (!Number.isInteger(limit) || limit < 1) {
    throw new QueryEvaluationError("Facet limit must be a positive integer");
  }
  const records = matches.map((match) => match.record);
  const resolved = normalizeFields(fields, records);
  return resolved.map((fieldName) => {
    const counts = new Map<string, number>();
    let missing = 0;
    for (const record of records) {
      const resolvedValue = resolveField(record, fieldName);
      const value = requireRecordValue(resolvedValue.value, fieldName);
      if (!resolvedValue.found || value === null) {
        missing += 1;
        continue;
      }
      const key = formatScalar(value);
      counts.set(key, (counts.get(key) ?? 0) + 1);
    }
    const ordered: FacetValue[] = [...counts.entries()]
      .sort(
        (left, right) => right[1] - left[1] || compareText(left[0], right[0]),
      )
      .map(([value, count]) => ({ value, count }));
    return {
      field: fieldName,
      values: ordered.slice(0, limit),
      missing,
      distinct: counts.size,
      total: records.length,
    };
  });
}

/** Aggregate facets over plain records. */
export function facetRecords(
  records: readonly QueryRecord[],
  fields: readonly string[] = [],
  limit = MAX_FACET_VALUES,
): readonly Facet[] {
  return facetMatches(
    records.map((record, index) => ({ index, record })),
    fields,
    limit,
  );
}

/** Group matching records by one field value. */
export function clusterMatches(
  matches: readonly Match[],
  fieldName: string,
  maxClusters = MAX_CLUSTERS,
): ClusterReport {
  if (!isFieldName(fieldName.trim())) {
    throw new QueryEvaluationError(
      `Invalid cluster field: ${JSON.stringify(fieldName)}`,
    );
  }
  if (!Number.isInteger(maxClusters) || maxClusters < 1) {
    throw new QueryEvaluationError("Cluster limit must be a positive integer");
  }
  const name = fieldName.trim();
  const groups = new Map<string, number[]>();
  let missing = 0;
  for (const match of matches) {
    const resolved = resolveField(match.record, name);
    const value = requireRecordValue(resolved.value, name);
    if (!resolved.found || value === null) {
      missing += 1;
      continue;
    }
    const key = formatScalar(value);
    const bucket = groups.get(key);
    if (bucket === undefined) groups.set(key, [match.index]);
    else bucket.push(match.index);
  }
  const clusters: Cluster[] = [...groups.entries()]
    .map(([key, indices]) => ({
      key,
      count: indices.length,
      samples: indices.slice(0, MAX_CLUSTER_SAMPLES),
    }))
    .sort(
      (left, right) =>
        right.count - left.count || compareText(left.key, right.key),
    )
    .slice(0, maxClusters);
  return {
    field: name,
    clusters,
    missing,
    distinct: groups.size,
    total: matches.length,
  };
}

/** Group plain records by one field value. */
export function clusterRecords(
  records: readonly QueryRecord[],
  fieldName: string,
  maxClusters = MAX_CLUSTERS,
): ClusterReport {
  return clusterMatches(
    records.map((record, index) => ({ index, record })),
    fieldName,
    maxClusters,
  );
}

export interface FieldProfile {
  readonly field: string;
  readonly present: number;
  readonly missing: number;
  readonly distinct: number;
  readonly kinds: readonly string[];
}

function kindName(value: ScalarValue): string {
  if (typeof value === "boolean") return "boolean";
  if (typeof value === "number")
    return Number.isInteger(value) ? "integer" : "number";
  return "string";
}

/** Summarize presence, cardinality and scalar kinds for fields. */
export function profileRecords(
  records: readonly QueryRecord[],
  fields: readonly string[] = [],
): readonly FieldProfile[] {
  const resolved = normalizeFields(fields, records);
  return resolved.map((fieldName) => {
    let present = 0;
    const distinct = new Set<string>();
    const kinds = new Set<string>();
    for (const record of records) {
      const resolvedValue = resolveField(record, fieldName);
      const value = requireRecordValue(resolvedValue.value, fieldName);
      if (!resolvedValue.found || value === null) continue;
      present += 1;
      distinct.add(formatScalar(value));
      kinds.add(kindName(value));
    }
    return {
      field: fieldName,
      present,
      missing: records.length - present,
      distinct: distinct.size,
      kinds: [...kinds].sort(compareText),
    };
  });
}

/** Return sorted distinct canonical values of a field across matches. */
export function matchingFieldValues(
  matches: readonly Match[],
  fieldName: string,
): readonly string[] {
  const values = new Set<string>();
  for (const match of matches) {
    const resolved = resolveField(match.record, fieldName);
    const value = requireRecordValue(resolved.value, fieldName);
    if (resolved.found && value !== null) values.add(formatScalar(value));
  }
  return [...values].sort(compareText);
}
