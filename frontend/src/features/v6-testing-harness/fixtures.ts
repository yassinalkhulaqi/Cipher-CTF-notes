import {
  FixtureKind,
  canonicalJson,
  isValidName,
  sequenceId,
  stableChecksum,
  validateName,
  type JsonRecord,
  type ValidationIssue,
} from "./types";

export interface PinnedOverride {
  index: number;
  overrides: JsonRecord;
}

export interface FixtureSpec {
  name: string;
  kind: FixtureKind;
  count: number;
  start: number;
  template: JsonRecord;
  overrides: JsonRecord;
  pinned: readonly PinnedOverride[];
}

export interface FixtureRecord {
  id: string;
  sequence: number;
  kind: FixtureKind;
  fields: JsonRecord;
}

export interface FixtureSet {
  spec: FixtureSpec;
  records: readonly FixtureRecord[];
}

export const MAX_FIXTURE_COUNT = 200;

export const FIXTURE_DEFAULTS: Record<FixtureKind, JsonRecord> = {
  [FixtureKind.ENTITY]: {
    title: "Fixture entity",
    entity_kind: "note",
    tags: ["fixture"],
    revision: 1,
  },
  [FixtureKind.EVENT]: {
    topic: "harness.fixture",
    event_kind: "domain",
    severity: "info",
  },
  [FixtureKind.DOCUMENT]: {
    label: "fixture",
    body: { ok: true, source: "harness" },
    version: 1,
  },
  [FixtureKind.COMMAND]: {
    title: "Fixture command",
    category: "harness",
    requires: ["read"],
  },
  [FixtureKind.FINDING]: {
    title: "Fixture finding",
    severity: "medium",
    cvss: 5,
    status: "open",
  },
};

function cloneRecord(record: JsonRecord): JsonRecord {
  return JSON.parse(JSON.stringify(record)) as JsonRecord;
}

export function fixtureDefaults(kind: FixtureKind): JsonRecord {
  return cloneRecord(FIXTURE_DEFAULTS[kind]);
}

export function fixtureKindNames(): FixtureKind[] {
  return Object.values(FixtureKind);
}

export function makeFixtureSpec(
  input: Partial<FixtureSpec> & { name: string },
): FixtureSpec {
  if (!isValidName(input.name)) {
    throw new Error(`Invalid fixture name: ${input.name}`);
  }
  const kind = input.kind ?? FixtureKind.ENTITY;
  const count = input.count ?? 1;
  if (!Number.isInteger(count) || count < 1 || count > MAX_FIXTURE_COUNT) {
    throw new Error(`Fixture count must be between 1 and ${MAX_FIXTURE_COUNT}`);
  }
  const start = input.start ?? 1;
  if (!Number.isInteger(start) || start < 1) {
    throw new Error("Fixture start must be a positive integer");
  }
  const end = start + count - 1;
  const pinned = [...(input.pinned ?? [])];
  const seen = new Set<number>();
  for (const entry of pinned) {
    if (!Number.isInteger(entry.index)) {
      throw new Error("Pinned override index must be an integer");
    }
    if (entry.index < start || entry.index > end) {
      throw new Error(`Pinned override index out of range: ${entry.index}`);
    }
    if (seen.has(entry.index)) {
      throw new Error(`Duplicate pinned override index: ${entry.index}`);
    }
    seen.add(entry.index);
  }
  return {
    name: input.name,
    kind,
    count,
    start,
    template: { ...(input.template ?? {}) },
    overrides: { ...(input.overrides ?? {}) },
    pinned: pinned.map((entry) => ({
      index: entry.index,
      overrides: { ...entry.overrides },
    })),
  };
}

export function fixtureEnd(spec: FixtureSpec): number {
  return spec.start + spec.count - 1;
}

export function fixtureIds(spec: FixtureSpec): string[] {
  const ids: string[] = [];
  for (let sequence = spec.start; sequence <= fixtureEnd(spec); sequence += 1) {
    ids.push(sequenceId(spec.kind, sequence));
  }
  return ids;
}

export function overridesFor(spec: FixtureSpec, sequence: number): JsonRecord {
  const merged: JsonRecord = { ...spec.template };
  Object.assign(merged, spec.overrides);
  for (const entry of spec.pinned) {
    if (entry.index === sequence) {
      Object.assign(merged, entry.overrides);
    }
  }
  return merged;
}

export function buildFixtures(spec: FixtureSpec): FixtureSet {
  const records: FixtureRecord[] = [];
  for (let sequence = spec.start; sequence <= fixtureEnd(spec); sequence += 1) {
    records.push({
      id: sequenceId(spec.kind, sequence),
      sequence,
      kind: spec.kind,
      fields: {
        ...fixtureDefaults(spec.kind),
        ...overridesFor(spec, sequence),
      },
    });
  }
  return { spec, records };
}

export function fixtureChecksum(set: FixtureSet): string {
  return stableChecksum(set.records.map((record) => recordToWire(record)));
}

export function fixtureToWire(set: FixtureSet): JsonRecord {
  return {
    spec: {
      name: set.spec.name,
      kind: set.spec.kind,
      count: set.spec.count,
      start: set.spec.start,
      template: set.spec.template,
      overrides: set.spec.overrides,
      pinned: set.spec.pinned.map((entry) => ({
        index: entry.index,
        overrides: entry.overrides,
      })),
    },
    records: set.records.map((record) => recordToWire(record)),
    checksum: fixtureChecksum(set),
  };
}

export function recordToWire(record: FixtureRecord): JsonRecord {
  return {
    id: record.id,
    sequence: record.sequence,
    kind: record.kind,
    fields: record.fields,
  };
}

export function fixtureById(set: FixtureSet, id: string): FixtureRecord | null {
  return set.records.find((record) => record.id === id) ?? null;
}

export function fixturesByKind(
  set: FixtureSet,
  kind: FixtureKind,
): FixtureRecord[] {
  return set.records.filter((record) => record.kind === kind);
}

export function withField(
  record: FixtureRecord,
  key: string,
  value: JsonRecord[string],
): FixtureRecord {
  return { ...record, fields: { ...record.fields, [key]: value } };
}

export function fixtureCanonical(record: FixtureRecord): string {
  return canonicalJson(recordToWire(record));
}

export class FixtureFactory {
  private readonly specs = new Map<string, FixtureSpec>();
  private readonly counters = new Map<FixtureKind, number>();

  register(spec: FixtureSpec): FixtureSpec {
    this.specs.set(spec.name, spec);
    return spec;
  }

  specsInOrder(): FixtureSpec[] {
    return [...this.specs.values()].sort((left, right) =>
      left.name.localeCompare(right.name),
    );
  }

  spec(name: string): FixtureSpec | null {
    return this.specs.get(name) ?? null;
  }

  requireSpec(name: string): FixtureSpec {
    const spec = this.spec(name);
    if (spec === null) {
      throw new Error(`Unknown fixture spec: ${name}`);
    }
    return spec;
  }

  unregister(name: string): boolean {
    return this.specs.delete(name);
  }

  reset(): void {
    this.specs.clear();
    this.counters.clear();
  }

  nextSequence(kind: FixtureKind): number {
    const next = (this.counters.get(kind) ?? 0) + 1;
    this.counters.set(kind, next);
    return next;
  }

  build(spec: FixtureSpec | string): FixtureSet {
    const resolved = typeof spec === "string" ? this.requireSpec(spec) : spec;
    return buildFixtures(resolved);
  }

  buildOne(kind: FixtureKind, overrides: JsonRecord = {}): FixtureRecord {
    const sequence = this.nextSequence(kind);
    return buildFixtures(
      makeFixtureSpec({
        name: `${kind}.adhoc`,
        kind,
        count: 1,
        start: sequence,
        overrides,
      }),
    ).records[0];
  }
}

export function validateFixtureSpec(
  raw: unknown,
  path = "fixture",
): ValidationIssue[] {
  if (raw === null || typeof raw !== "object" || Array.isArray(raw)) {
    return [
      {
        code: "invalid_type",
        message: "Fixture spec must be a mapping",
        path,
      },
    ];
  }
  const record = raw as Record<string, unknown>;
  const issues: ValidationIssue[] = [];
  const allowed = new Set([
    "name",
    "kind",
    "count",
    "start",
    "template",
    "overrides",
    "pinned",
  ]);
  for (const key of Object.keys(record).sort()) {
    if (!allowed.has(key)) {
      issues.push({
        code: "unknown_field",
        message: `Unknown field: ${key}`,
        path: `${path}.${key}`,
      });
    }
  }
  if (!("name" in record)) {
    issues.push({
      code: "missing_field",
      message: "Missing field: name",
      path: `${path}.name`,
    });
  } else {
    issues.push(...validateName(record.name, `${path}.name`));
  }
  if ("kind" in record) {
    const kinds: readonly string[] = Object.values(FixtureKind);
    if (typeof record.kind !== "string" || !kinds.includes(record.kind)) {
      issues.push({
        code: "invalid_kind",
        message: `Unknown fixture kind: ${String(record.kind)}`,
        path: `${path}.kind`,
      });
    }
  }
  const count = record.count ?? 1;
  if (
    !Number.isInteger(count) ||
    Number(count) < 1 ||
    Number(count) > MAX_FIXTURE_COUNT
  ) {
    issues.push({
      code: "invalid_range",
      message: `count must be between 1 and ${MAX_FIXTURE_COUNT}`,
      path: `${path}.count`,
    });
  }
  const start = record.start ?? 1;
  if (!Number.isInteger(start) || Number(start) < 1) {
    issues.push({
      code: "invalid_range",
      message: "start must be a positive integer",
      path: `${path}.start`,
    });
  }
  for (const key of ["template", "overrides"] as const) {
    const value = record[key] ?? {};
    if (value === null || typeof value !== "object" || Array.isArray(value)) {
      issues.push({
        code: "invalid_type",
        message: `${key} must be a mapping`,
        path: `${path}.${key}`,
      });
    }
  }
  return issues;
}
