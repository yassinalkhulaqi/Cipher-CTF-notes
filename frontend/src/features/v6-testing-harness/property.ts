import {
  DEFAULT_EXAMPLES,
  DEFAULT_SEED,
  DEFAULT_SHRINK_LIMIT,
  MAX_EXAMPLES,
  MAX_LIST_SIZE,
  MAX_SHRINK_STEPS,
  MAX_TEXT_LENGTH,
  CaseStatus,
  GeneratorKind,
  canonicalJson,
  isValidName,
  jsonNormalize,
  validateName,
  validationIssue,
  type JsonRecord,
  type JsonValue,
  type ValidationIssue,
} from "./types";

const MASK = (1n << 64n) - 1n;
const GOLDEN = 0x9e3779b97f4a7c15n;
const MIX_ONE = 0xbf58476d1ce4e5b9n;
const MIX_TWO = 0x94d049bb133111ebn;
const MAX_SEED = MASK;
const MAX_SHRINK_CANDIDATES = 8;

export interface PrngState {
  seed: bigint;
  counter: number;
}

export function prng(seed: bigint | number | string = DEFAULT_SEED): PrngState {
  const resolved =
    typeof seed === "bigint"
      ? seed
      : typeof seed === "number"
        ? BigInt(Math.trunc(seed))
        : BigInt(seed);
  if (resolved < 0n || resolved > MAX_SEED) {
    throw new Error("PRNG seed must be an unsigned 64-bit integer");
  }
  return { seed: resolved, counter: 0 };
}

export function nextU64(state: PrngState): { state: PrngState; value: bigint } {
  const position = state.counter + 1;
  let mixed = (state.seed + BigInt(position) * GOLDEN) & MASK;
  mixed = ((mixed ^ (mixed >> 30n)) * MIX_ONE) & MASK;
  mixed = ((mixed ^ (mixed >> 27n)) * MIX_TWO) & MASK;
  mixed = (mixed ^ (mixed >> 31n)) & MASK;
  return { state: { seed: state.seed, counter: position }, value: mixed };
}

export function nextBelow(
  state: PrngState,
  bound: number,
): { state: PrngState; value: number } {
  if (!Number.isInteger(bound) || bound < 1) {
    throw new Error("Bound must be a positive integer");
  }
  const drawn = nextU64(state);
  return {
    state: drawn.state,
    value: Number(drawn.value % BigInt(bound)),
  };
}

export function nextInt(
  state: PrngState,
  minimum: number,
  maximum: number,
): { state: PrngState; value: number } {
  if (!Number.isInteger(minimum) || !Number.isInteger(maximum)) {
    throw new Error("Int bounds must be integers");
  }
  if (minimum > maximum) {
    throw new Error("Minimum cannot exceed maximum");
  }
  const drawn = nextBelow(state, maximum - minimum + 1);
  return { state: drawn.state, value: minimum + drawn.value };
}

export function choice<T>(
  state: PrngState,
  options: readonly T[],
): { state: PrngState; value: T } {
  if (options.length === 0) {
    throw new Error("Cannot choose from an empty sequence");
  }
  const drawn = nextBelow(state, options.length);
  return { state: drawn.state, value: options[drawn.value] };
}

export function shuffle<T>(
  state: PrngState,
  values: readonly T[],
): { state: PrngState; value: T[] } {
  const items = [...values];
  let current = state;
  for (let position = items.length - 1; position > 0; position -= 1) {
    const drawn = nextBelow(current, position + 1);
    current = drawn.state;
    [items[position], items[drawn.value]] = [
      items[drawn.value],
      items[position],
    ];
  }
  return { state: current, value: items };
}

export function fork(state: PrngState, stream: number): PrngState {
  if (!Number.isInteger(stream) || stream < 0) {
    throw new Error("Stream must be a non-negative integer");
  }
  const drawn = nextU64(state);
  const derived = (drawn.value ^ (BigInt(stream + 1) * GOLDEN)) & MASK;
  return { seed: derived, counter: 0 };
}

export function formatPrng(state: PrngState): string {
  return `${state.seed.toString(16)}:${state.counter}`;
}

export interface IntRangeSpec {
  kind: typeof GeneratorKind.INT_RANGE;
  minimum: number;
  maximum: number;
}

export interface TextSpec {
  kind: typeof GeneratorKind.TEXT;
  alphabet: string;
  minLength: number;
  maxLength: number;
}

export interface ListSpec {
  kind: typeof GeneratorKind.LIST;
  element: GeneratorSpec;
  minSize: number;
  maxSize: number;
}

export interface ChoiceSpec {
  kind: typeof GeneratorKind.CHOICE;
  options: readonly string[];
}

export interface MappingSpec {
  kind: typeof GeneratorKind.MAPPING;
  fields: Record<string, GeneratorSpec>;
}

export interface ConstantSpec {
  kind: typeof GeneratorKind.CONSTANT;
  value: string;
}

export type GeneratorSpec =
  | IntRangeSpec
  | TextSpec
  | ListSpec
  | ChoiceSpec
  | MappingSpec
  | ConstantSpec;

export function intRange(minimum = 0, maximum = 100): IntRangeSpec {
  return { kind: GeneratorKind.INT_RANGE, minimum, maximum };
}

export function textGen(
  overrides: Partial<Omit<TextSpec, "kind">> = {},
): TextSpec {
  return {
    kind: GeneratorKind.TEXT,
    alphabet: overrides.alphabet ?? "abcdefghijklmnopqrstuvwxyz",
    minLength: overrides.minLength ?? 0,
    maxLength: overrides.maxLength ?? 12,
  };
}

export function listGen(
  element: GeneratorSpec,
  minSize = 0,
  maxSize = 5,
): ListSpec {
  return { kind: GeneratorKind.LIST, element, minSize, maxSize };
}

export function choiceGen(options: readonly string[]): ChoiceSpec {
  return { kind: GeneratorKind.CHOICE, options: [...options] };
}

export function mappingGen(fields: Record<string, GeneratorSpec>): MappingSpec {
  return { kind: GeneratorKind.MAPPING, fields };
}

export function constantGen(value = ""): ConstantSpec {
  return { kind: GeneratorKind.CONSTANT, value };
}

export function generateValue(
  spec: GeneratorSpec,
  state: PrngState,
): { state: PrngState; value: JsonValue } {
  switch (spec.kind) {
    case GeneratorKind.INT_RANGE: {
      const drawn = nextInt(state, spec.minimum, spec.maximum);
      return { state: drawn.state, value: drawn.value };
    }
    case GeneratorKind.TEXT: {
      const length = nextInt(state, spec.minLength, spec.maxLength);
      let current = length.state;
      let text = "";
      for (let index = 0; index < length.value; index += 1) {
        const drawn = nextBelow(current, spec.alphabet.length);
        current = drawn.state;
        text += spec.alphabet[drawn.value];
      }
      return { state: current, value: text };
    }
    case GeneratorKind.LIST: {
      const size = nextInt(state, spec.minSize, spec.maxSize);
      let current = size.state;
      const items: JsonValue[] = [];
      for (let index = 0; index < size.value; index += 1) {
        const drawn = generateValue(spec.element, current);
        current = drawn.state;
        items.push(drawn.value);
      }
      return { state: current, value: items };
    }
    case GeneratorKind.CHOICE: {
      const drawn = choice(state, spec.options);
      return { state: drawn.state, value: drawn.value };
    }
    case GeneratorKind.MAPPING: {
      let current = state;
      const record: JsonRecord = {};
      for (const name of Object.keys(spec.fields).sort()) {
        const drawn = generateValue(spec.fields[name], current);
        current = drawn.state;
        record[name] = drawn.value;
      }
      return { state: current, value: record };
    }
    case GeneratorKind.CONSTANT:
      return { state, value: spec.value };
  }
}

export function shrinkCandidates(
  spec: GeneratorSpec,
  value: JsonValue,
): JsonValue[] {
  switch (spec.kind) {
    case GeneratorKind.INT_RANGE: {
      if (typeof value !== "number" || !Number.isInteger(value)) return [];
      if (value < spec.minimum || value > spec.maximum) return [];
      if (value === spec.minimum) return [];
      const candidates = [spec.minimum];
      let step = value - spec.minimum;
      while (step > 1) {
        step = Math.floor(step / 2);
        const candidate = value - step;
        if (candidate !== spec.minimum) candidates.push(candidate);
      }
      return [...new Set(candidates)].slice(0, MAX_SHRINK_CANDIDATES);
    }
    case GeneratorKind.TEXT: {
      if (typeof value !== "string") return [];
      const candidates: string[] = [];
      for (const length of new Set([
        spec.minLength,
        Math.floor(value.length / 2),
        value.length - 1,
      ])) {
        if (length >= spec.minLength && length < value.length) {
          candidates.push(value.slice(0, length));
        }
      }
      const first = spec.alphabet[0];
      for (let index = 0; index < value.length; index += 1) {
        if (value[index] !== first) {
          candidates.push(
            value.slice(0, index) + first + value.slice(index + 1),
          );
        }
      }
      return [...new Set(candidates)].slice(0, MAX_SHRINK_CANDIDATES);
    }
    case GeneratorKind.LIST: {
      if (!Array.isArray(value)) return [];
      const candidates: JsonValue[][] = [];
      if (value.length > spec.minSize) {
        for (const target of new Set([
          Math.max(spec.minSize, Math.floor(value.length / 2)),
          value.length - 1,
        ])) {
          if (target < value.length && target >= spec.minSize) {
            candidates.push(value.slice(0, target));
          }
        }
        if (spec.minSize < value.length - 1) {
          candidates.push(value.slice(spec.minSize));
        }
      }
      for (let index = 0; index < value.length; index += 1) {
        const shrunk = shrinkCandidates(spec.element, value[index]);
        if (shrunk.length > 0) {
          candidates.push([
            ...value.slice(0, index),
            shrunk[0],
            ...value.slice(index + 1),
          ]);
          break;
        }
      }
      return candidates.slice(0, MAX_SHRINK_CANDIDATES);
    }
    case GeneratorKind.CHOICE: {
      if (typeof value !== "string") return [];
      const index = spec.options.indexOf(value);
      return index < 0 ? [] : spec.options.slice(0, index);
    }
    case GeneratorKind.MAPPING: {
      if (value === null || typeof value !== "object" || Array.isArray(value)) {
        return [];
      }
      const record = value as JsonRecord;
      const candidates: JsonRecord[] = [];
      for (const name of Object.keys(spec.fields).sort()) {
        if (!(name in record)) continue;
        const shrunk = shrinkCandidates(spec.fields[name], record[name]);
        if (shrunk.length > 0) {
          candidates.push({ ...record, [name]: shrunk[0] });
        }
      }
      return candidates.slice(0, MAX_SHRINK_CANDIDATES);
    }
    case GeneratorKind.CONSTANT:
      return [];
  }
}

export function generatorDepth(spec: GeneratorSpec): number {
  if (spec.kind === GeneratorKind.LIST) {
    return 1 + generatorDepth(spec.element);
  }
  if (spec.kind === GeneratorKind.MAPPING) {
    const depths = Object.values(spec.fields).map((entry) =>
      generatorDepth(entry),
    );
    return 1 + (depths.length === 0 ? 0 : Math.max(...depths));
  }
  return 1;
}

export function describeGenerator(spec: GeneratorSpec): string {
  switch (spec.kind) {
    case GeneratorKind.INT_RANGE:
      return `int[${spec.minimum}..${spec.maximum}]`;
    case GeneratorKind.TEXT:
      return `text[${spec.minLength}..${spec.maxLength}] of ${spec.alphabet.length} chars`;
    case GeneratorKind.LIST:
      return `list[${spec.minSize}..${spec.maxSize}] of ${describeGenerator(spec.element)}`;
    case GeneratorKind.CHOICE:
      return `choice[${spec.options.length}]`;
    case GeneratorKind.MAPPING:
      return `mapping{${Object.keys(spec.fields).sort().join(",")}}`;
    case GeneratorKind.CONSTANT:
      return `const(${JSON.stringify(spec.value)})`;
  }
}

function asRecord(raw: unknown, label: string): Record<string, unknown> {
  if (raw === null || typeof raw !== "object" || Array.isArray(raw)) {
    throw new Error(`${label} must be a mapping`);
  }
  return raw as Record<string, unknown>;
}

function intField(
  raw: Record<string, unknown>,
  key: string,
  fallback: number,
): number {
  const value = raw[key] ?? fallback;
  if (!Number.isInteger(value)) {
    throw new Error(`Generator field ${key} must be an integer`);
  }
  return value as number;
}

function textField(
  raw: Record<string, unknown>,
  key: string,
  fallback: string,
): string {
  const value = raw[key] ?? fallback;
  if (typeof value !== "string") {
    throw new Error(`Generator field ${key} must be text`);
  }
  return value;
}

export function parseGenerator(raw: unknown): GeneratorSpec {
  const record = asRecord(raw, "Generator");
  const kind = record.kind;
  if (typeof kind !== "string") {
    throw new Error(`Unknown generator kind: ${String(kind)}`);
  }
  switch (kind) {
    case GeneratorKind.INT_RANGE:
      return intRange(
        intField(record, "minimum", 0),
        intField(record, "maximum", 100),
      );
    case GeneratorKind.TEXT:
      return textGen({
        alphabet: textField(record, "alphabet", "abcdefghijklmnopqrstuvwxyz"),
        minLength: intField(record, "min_length", 0),
        maxLength: intField(record, "max_length", 12),
      });
    case GeneratorKind.CHOICE: {
      const options = record.options;
      if (!Array.isArray(options)) {
        throw new Error("Choice options must be a sequence");
      }
      return choiceGen(options.map((option) => String(option)));
    }
    case GeneratorKind.CONSTANT:
      return constantGen(textField(record, "value", ""));
    case GeneratorKind.LIST:
      return listGen(
        parseGenerator(record.element),
        intField(record, "min_size", 0),
        intField(record, "max_size", 5),
      );
    case GeneratorKind.MAPPING: {
      const fields = asRecord(record.fields, "Mapping fields");
      const names = Object.keys(fields);
      if (names.length === 0) {
        throw new Error("Mapping generator requires fields");
      }
      const parsed: Record<string, GeneratorSpec> = {};
      for (const name of names.sort()) {
        parsed[name] = parseGenerator(fields[name]);
      }
      return mappingGen(parsed);
    }
    default:
      throw new Error(`Unknown generator kind: ${kind}`);
  }
}

export function generatorToWire(spec: GeneratorSpec): JsonRecord {
  switch (spec.kind) {
    case GeneratorKind.INT_RANGE:
      return { kind: spec.kind, minimum: spec.minimum, maximum: spec.maximum };
    case GeneratorKind.TEXT:
      return {
        kind: spec.kind,
        alphabet: spec.alphabet,
        min_length: spec.minLength,
        max_length: spec.maxLength,
      };
    case GeneratorKind.LIST:
      return {
        kind: spec.kind,
        element: generatorToWire(spec.element),
        min_size: spec.minSize,
        max_size: spec.maxSize,
      };
    case GeneratorKind.CHOICE:
      return { kind: spec.kind, options: [...spec.options] };
    case GeneratorKind.MAPPING: {
      const fields: JsonRecord = {};
      for (const name of Object.keys(spec.fields).sort()) {
        fields[name] = generatorToWire(spec.fields[name]);
      }
      return { kind: spec.kind, fields };
    }
    case GeneratorKind.CONSTANT:
      return { kind: spec.kind, value: spec.value };
  }
}

export function validateGenerator(
  raw: unknown,
  path = "generator",
  depth = 0,
): ValidationIssue[] {
  if (depth > 6) {
    return [validationIssue("too_deep", "Generator nesting exceeds 6", path)];
  }
  if (raw === null || typeof raw !== "object" || Array.isArray(raw)) {
    return [
      validationIssue("invalid_type", "Generator must be a mapping", path),
    ];
  }
  const record = raw as Record<string, unknown>;
  const kind = record.kind;
  if (typeof kind !== "string") {
    return [
      validationIssue("missing_field", "Missing field: kind", `${path}.kind`),
    ];
  }
  if (!(GENERATOR_KINDS_SET as ReadonlySet<string>).has(kind)) {
    return [
      validationIssue(
        "invalid_kind",
        `Unknown generator kind: ${kind}`,
        `${path}.kind`,
      ),
    ];
  }
  switch (kind) {
    case GeneratorKind.INT_RANGE: {
      const issues: ValidationIssue[] = [];
      if (!Number.isInteger(record.minimum ?? 0)) {
        issues.push(
          validationIssue(
            "invalid_type",
            "minimum must be an integer",
            `${path}.minimum`,
          ),
        );
      }
      if (!Number.isInteger(record.maximum ?? 100)) {
        issues.push(
          validationIssue(
            "invalid_type",
            "maximum must be an integer",
            `${path}.maximum`,
          ),
        );
      }
      if (
        Number.isInteger(record.minimum ?? 0) &&
        Number.isInteger(record.maximum ?? 100) &&
        Number(record.minimum ?? 0) > Number(record.maximum ?? 100)
      ) {
        issues.push(
          validationIssue(
            "invalid_range",
            "minimum cannot exceed maximum",
            path,
          ),
        );
      }
      return issues;
    }
    case GeneratorKind.TEXT: {
      const issues: ValidationIssue[] = [];
      const alphabet = record.alphabet ?? "abcdefghijklmnopqrstuvwxyz";
      if (typeof alphabet !== "string" || !/^[\x20-\x7e]+$/.test(alphabet)) {
        issues.push(
          validationIssue(
            "invalid_value",
            "Alphabet must be printable ASCII",
            `${path}.alphabet`,
          ),
        );
      } else if (new Set(alphabet).size !== alphabet.length) {
        issues.push(
          validationIssue(
            "invalid_value",
            "Alphabet characters must be unique",
            `${path}.alphabet`,
          ),
        );
      }
      const minLength = record.min_length ?? 0;
      const maxLength = record.max_length ?? 12;
      if (!Number.isInteger(minLength) || !Number.isInteger(maxLength)) {
        issues.push(
          validationIssue(
            "invalid_type",
            "Text lengths must be integers",
            path,
          ),
        );
      } else if (
        Number(minLength) < 0 ||
        Number(maxLength) > MAX_TEXT_LENGTH ||
        Number(minLength) > Number(maxLength)
      ) {
        issues.push(
          validationIssue(
            "invalid_range",
            "Text lengths are out of range",
            path,
          ),
        );
      }
      return issues;
    }
    case GeneratorKind.CHOICE: {
      const options = record.options;
      if (!Array.isArray(options)) {
        return [
          validationIssue(
            "invalid_type",
            "options must be a sequence",
            `${path}.options`,
          ),
        ];
      }
      const issues: ValidationIssue[] = [];
      if (options.length === 0) {
        issues.push(
          validationIssue(
            "invalid_value",
            "Choice needs at least one option",
            `${path}.options`,
          ),
        );
      }
      const seen = new Set<string>();
      options.forEach((option, index) => {
        if (typeof option !== "string" || option.length === 0) {
          issues.push(
            validationIssue(
              "invalid_value",
              "Option must be non-empty text",
              `${path}.options[${index}]`,
            ),
          );
        } else if (seen.has(option)) {
          issues.push(
            validationIssue(
              "duplicate_entry",
              `Duplicate option: ${option}`,
              `${path}.options[${index}]`,
            ),
          );
        } else {
          seen.add(option);
        }
      });
      return issues;
    }
    case GeneratorKind.CONSTANT:
      return typeof (record.value ?? "") === "string"
        ? []
        : [
            validationIssue(
              "invalid_type",
              "Constant value must be text",
              `${path}.value`,
            ),
          ];
    case GeneratorKind.LIST: {
      const issues = validateGenerator(
        record.element,
        `${path}.element`,
        depth + 1,
      );
      const minSize = record.min_size ?? 0;
      const maxSize = record.max_size ?? 5;
      if (!Number.isInteger(minSize) || !Number.isInteger(maxSize)) {
        issues.push(
          validationIssue("invalid_type", "List sizes must be integers", path),
        );
      } else if (
        Number(minSize) < 0 ||
        Number(maxSize) > MAX_LIST_SIZE ||
        Number(minSize) > Number(maxSize)
      ) {
        issues.push(
          validationIssue("invalid_range", "List sizes are out of range", path),
        );
      }
      return issues;
    }
    default: {
      const fields = record.fields;
      if (
        fields === null ||
        typeof fields !== "object" ||
        Array.isArray(fields)
      ) {
        return [
          validationIssue(
            "missing_field",
            "Mapping requires fields",
            `${path}.fields`,
          ),
        ];
      }
      const issues: ValidationIssue[] = [];
      for (const name of Object.keys(
        fields as Record<string, unknown>,
      ).sort()) {
        issues.push(
          ...validateName(name, `${path}.fields.${name}`),
          ...validateGenerator(
            (fields as Record<string, unknown>)[name],
            `${path}.fields.${name}`,
            depth + 1,
          ),
        );
      }
      return issues;
    }
  }
}

const GENERATOR_KINDS_SET: ReadonlySet<string> = new Set(
  Object.values(GeneratorKind),
);

export function validateGeneratorSet(
  raw: unknown,
  path = "generators",
): ValidationIssue[] {
  if (raw === null || typeof raw !== "object" || Array.isArray(raw)) {
    return [
      validationIssue(
        "invalid_type",
        "Generators must be a non-empty mapping",
        path,
      ),
    ];
  }
  const record = raw as Record<string, unknown>;
  const names = Object.keys(record);
  if (names.length === 0) {
    return [
      validationIssue(
        "invalid_type",
        "Generators must be a non-empty mapping",
        path,
      ),
    ];
  }
  const issues: ValidationIssue[] = [];
  for (const name of names.sort()) {
    issues.push(
      ...validateName(name, `${path}.${name}`),
      ...validateGenerator(record[name], `${path}.${name}`),
    );
  }
  return issues;
}

export interface PropertySpec {
  name: string;
  target: string;
  generators: Record<string, GeneratorSpec>;
  maxExamples: number;
  seed: number;
  shrinkLimit: number;
  tags: readonly string[];
}

export function makePropertySpec(
  input: Partial<PropertySpec> & { name: string; target: string } & {
    generators: Record<string, GeneratorSpec>;
  },
): PropertySpec {
  if (!isValidName(input.name)) {
    throw new Error(`Invalid property name: ${input.name}`);
  }
  if (!isValidName(input.target)) {
    throw new Error(`Invalid property target: ${input.target}`);
  }
  const generatorNames = Object.keys(input.generators);
  if (generatorNames.length === 0) {
    throw new Error("Property requires at least one generator");
  }
  const maxExamples = input.maxExamples ?? DEFAULT_EXAMPLES;
  if (
    !Number.isInteger(maxExamples) ||
    maxExamples < 1 ||
    maxExamples > MAX_EXAMPLES
  ) {
    throw new Error(`Property examples must be between 1 and ${MAX_EXAMPLES}`);
  }
  const seed = input.seed ?? DEFAULT_SEED;
  if (!Number.isInteger(seed) || seed < 0) {
    throw new Error("Property seed must be a non-negative integer");
  }
  const shrinkLimit = input.shrinkLimit ?? DEFAULT_SHRINK_LIMIT;
  if (
    !Number.isInteger(shrinkLimit) ||
    shrinkLimit < 0 ||
    shrinkLimit > MAX_SHRINK_STEPS
  ) {
    throw new Error(`Shrink limit must be between 0 and ${MAX_SHRINK_STEPS}`);
  }
  const tags = [...new Set(input.tags ?? [])];
  if (tags.length > 8) {
    throw new Error("Property supports at most 8 tags");
  }
  return {
    name: input.name,
    target: input.target,
    generators: { ...input.generators },
    maxExamples,
    seed,
    shrinkLimit,
    tags,
  };
}

export interface ShrinkStep {
  attempt: number;
  params: JsonRecord;
  message: string;
}

export interface Counterexample {
  params: JsonRecord;
  exampleIndex: number;
  shrinkSteps: readonly ShrinkStep[];
  message: string;
}

export interface PropertyStats {
  examples: number;
  passed: number;
  failed: number;
  discarded: number;
  shrinkAttempts: number;
  ticks: number;
}

export interface PropertyOutcome {
  spec: PropertySpec;
  status: CaseStatus;
  stats: PropertyStats;
  counterexample: Counterexample | null;
  trace: readonly JsonRecord[];
}

export const DISCARD = Symbol("discard");

export type PredicateResult = boolean | void | typeof DISCARD;
export type PropertyPredicate = (params: JsonRecord) => PredicateResult;

function evaluate(
  predicate: PropertyPredicate,
  params: JsonRecord,
): { ok: boolean | null; message: string } {
  try {
    const result = predicate(params);
    if (result === DISCARD) return { ok: null, message: "" };
    if (result === false)
      return { ok: false, message: "predicate returned false" };
    return { ok: true, message: "" };
  } catch (error) {
    if (error instanceof Error) {
      return { ok: false, message: `${error.name}: ${error.message}` };
    }
    return { ok: false, message: String(error) };
  }
}

function shrink(
  spec: PropertySpec,
  predicate: PropertyPredicate,
  params: JsonRecord,
  message: string,
): {
  params: JsonRecord;
  steps: ShrinkStep[];
  attempts: number;
  message: string;
} {
  let current = { ...params };
  let currentMessage = message;
  const steps: ShrinkStep[] = [];
  let attempts = 0;
  let improved = true;
  while (improved && attempts < spec.shrinkLimit) {
    improved = false;
    for (const name of Object.keys(spec.generators).sort()) {
      if (!(name in current)) continue;
      for (const candidateValue of shrinkCandidates(
        spec.generators[name],
        current[name],
      )) {
        if (attempts >= spec.shrinkLimit) break;
        attempts += 1;
        const candidate = { ...current, [name]: candidateValue };
        const result = evaluate(predicate, candidate);
        if (result.ok === false) {
          current = candidate;
          currentMessage = result.message || currentMessage;
          steps.push({
            attempt: attempts,
            params: candidate,
            message: currentMessage,
          });
          improved = true;
          break;
        }
      }
      if (improved) break;
    }
  }
  return { params: current, steps, attempts, message: currentMessage };
}

export function runProperty(
  spec: PropertySpec,
  predicate: PropertyPredicate,
): PropertyOutcome {
  let state = prng(spec.seed);
  const trace: JsonRecord[] = [];
  let counterexample: Counterexample | null = null;
  let status: CaseStatus = CaseStatus.PASSED;
  let examples = 0;
  let passed = 0;
  let failed = 0;
  let discarded = 0;
  let shrinkAttempts = 0;
  const maxAttempts = spec.maxExamples * 2;
  let attempt = 0;
  while (examples < spec.maxExamples && attempt < maxAttempts) {
    attempt += 1;
    const params: JsonRecord = {};
    for (const name of Object.keys(spec.generators).sort()) {
      const drawn = generateValue(spec.generators[name], state);
      state = drawn.state;
      params[name] = drawn.value;
    }
    if (trace.length < 10) trace.push(params);
    const result = evaluate(predicate, params);
    if (result.ok === null) {
      discarded += 1;
      continue;
    }
    examples += 1;
    if (result.ok) {
      passed += 1;
      continue;
    }
    failed = 1;
    status = CaseStatus.FAILED;
    const shrunk = shrink(spec, predicate, params, result.message);
    shrinkAttempts += shrunk.attempts;
    counterexample = {
      params: shrunk.params,
      exampleIndex: examples,
      shrinkSteps: shrunk.steps,
      message: shrunk.message || result.message,
    };
    break;
  }
  return {
    spec,
    status,
    stats: {
      examples,
      passed,
      failed,
      discarded,
      shrinkAttempts,
      ticks: examples + shrinkAttempts,
    },
    counterexample,
    trace,
  };
}

export function counterexampleSummary(counterexample: Counterexample): string {
  return `${counterexample.message} at ${canonicalJson(counterexample.params)} after ${counterexample.shrinkSteps.length} shrinks`;
}

export function normalizeParams(params: Record<string, unknown>): JsonRecord {
  const record: JsonRecord = {};
  for (const name of Object.keys(params).sort()) {
    if (params[name] === undefined) continue;
    record[name] = jsonNormalize(params[name]);
  }
  return record;
}
