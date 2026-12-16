import {
  API_VERSION,
  Capability,
  DEFAULT_LIMIT,
  EventKind,
  MAX_FIELD_KEYS,
  MAX_LIMIT,
  Severity,
  canonicalTopic,
  clampLimit,
  clampSequence,
  formatEntityId,
  isCapability,
  isEntityKind,
  isEventKind,
  isSeverity,
  makeEntityId,
  parseEntityId,
  parseEventKind,
  parseSeverity,
  stableChecksum,
  topicMatches,
  type EntityId,
  type EventCursor,
  type EventDigest,
  type EventKind as EventKindType,
  type EventRecord,
  type EventSnapshot,
  type Severity as SeverityType,
} from "./types";

export class EventError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(message);
    this.name = "EventError";
    this.code = code;
  }
}

export interface AppendEventInput {
  sequence?: number;
  kind: EventKindType | string;
  topic: string;
  severity: SeverityType | string;
  entity?: EntityId | string | null;
  fields?: Record<string, unknown>;
  revision?: number;
}

export interface EventQuery {
  topic?: string;
  topics?: readonly string[];
  kind?: EventKindType;
  kinds?: readonly EventKindType[];
  severity?: SeverityType;
  minSeverity?: SeverityType;
  entity?: EntityId | string;
  sequenceAfter?: number;
  sequenceMin?: number;
  sequenceBefore?: number;
  offset?: number;
  limit?: number;
  descending?: boolean;
}

export interface RedactOptions {
  keys?: readonly string[];
  replacement?: string;
  redactEntity?: boolean;
}

export interface EventHandler {
  name: string;
  topicPattern?: string;
  kinds?: readonly EventKindType[];
  minimumSeverity?: SeverityType;
  callback?: (event: EventRecord) => void;
}

export interface HandlerFailure {
  handler: string;
  sequence: number;
  message: string;
}

export interface CompactResult {
  kept: EventRecord[];
  removed: EventRecord[];
}

export interface EventStats {
  count: number;
  first: number;
  last: number;
  byKind: Record<string, number>;
  bySeverity: Record<string, number>;
  topics: string[];
}

export const DEFAULT_REDACT_KEYS: readonly string[] = [
  "password",
  "secret",
  "token",
  "api_key",
  "apikey",
  "authorization",
  "credential",
  "private_key",
  "cookie",
  "session",
];

function resolveEntity(
  raw: EntityId | string | null | undefined,
): EntityId | null {
  if (raw === null || raw === undefined) return null;
  if (typeof raw === "string") return parseEntityId(raw);
  if (isEntityKind(raw.kind)) return makeEntityId(raw.value, raw.kind);
  throw new EventError("invalid_entity", "Event entity is not an EntityId");
}

export function normalizeEventFields(
  fields: Record<string, unknown> | undefined,
): Record<string, unknown> {
  if (fields === undefined) return {};
  if (typeof fields !== "object" || fields === null || Array.isArray(fields)) {
    throw new EventError("invalid_fields", "Event fields must be an object");
  }
  const entries = Object.keys(fields);
  if (entries.length > MAX_FIELD_KEYS) {
    throw new EventError(
      "too_many_fields",
      `Event supports at most ${MAX_FIELD_KEYS} fields`,
    );
  }
  const result: Record<string, unknown> = {};
  for (const key of entries) {
    if (key.trim().length === 0) {
      throw new EventError("invalid_field_key", "Field keys cannot be blank");
    }
    result[key] = fields[key];
  }
  return result;
}

export function normalizeEvent(
  input: AppendEventInput,
  sequence: number,
): EventRecord {
  if (!Number.isInteger(sequence) || sequence < 0) {
    throw new EventError(
      "invalid_sequence",
      "Event sequence must be a non-negative integer",
    );
  }
  const kind = parseEventKind(input.kind);
  const severity = parseSeverity(input.severity);
  let topic: string;
  try {
    topic = canonicalTopic(input.topic);
  } catch {
    throw new EventError(
      "invalid_topic",
      `Invalid event topic: ${input.topic}`,
    );
  }
  const revision = input.revision ?? 1;
  if (!Number.isInteger(revision) || revision < 1) {
    throw new EventError(
      "invalid_revision",
      "Event revision must be a positive integer",
    );
  }
  return {
    sequence,
    kind,
    topic,
    severity,
    entity: resolveEntity(input.entity),
    fields: normalizeEventFields(input.fields),
    revision,
  };
}

export function nextSequence(records: readonly EventRecord[]): number {
  return records.length === 0
    ? 0
    : Math.max(...records.map((record) => record.sequence)) + 1;
}

export function isOrdered(records: readonly EventRecord[]): boolean {
  for (let index = 1; index < records.length; index += 1) {
    if (records[index].sequence <= records[index - 1].sequence) return false;
  }
  return true;
}

export function appendEvent(
  records: readonly EventRecord[],
  input: AppendEventInput,
): EventRecord[] {
  const sequence = input.sequence ?? nextSequence(records);
  const event = normalizeEvent(input, sequence);
  if (records.some((record) => record.sequence === event.sequence)) {
    throw new EventError(
      "duplicate_sequence",
      `Sequence ${event.sequence} is already in use`,
    );
  }
  return [...records, event].sort(
    (left, right) => left.sequence - right.sequence,
  );
}

export function appendEvents(
  records: readonly EventRecord[],
  inputs: readonly AppendEventInput[],
): EventRecord[] {
  return inputs.reduce<EventRecord[]>(
    (current, input) => appendEvent(current, input),
    [...records],
  );
}

export function withEventFields(
  event: EventRecord,
  updates: Record<string, unknown>,
): EventRecord {
  return {
    ...event,
    fields: { ...event.fields, ...normalizeEventFields(updates) },
    revision: event.revision + 1,
  };
}

export function withEventSeverity(
  event: EventRecord,
  severity: SeverityType | string,
): EventRecord {
  return {
    ...event,
    severity: parseSeverity(severity),
    revision: event.revision + 1,
  };
}

export function withEventSequence(
  event: EventRecord,
  sequence: number,
): EventRecord {
  return { ...event, sequence: clampSequence(sequence) };
}

export function eventMatchesTopic(
  event: EventRecord,
  pattern: string,
): boolean {
  return topicMatches(pattern, event.topic);
}

export function eventMatchesSeverity(
  event: EventRecord,
  minimum: SeverityType,
  inclusive = true,
): boolean {
  const rank = { info: 0, success: 1, warning: 2, error: 3 };
  const comparison = rank[event.severity] - rank[minimum];
  return inclusive ? comparison >= 0 : comparison > 0;
}

export function eventMatches(event: EventRecord, query: EventQuery): boolean {
  if (query.topic !== undefined && !topicMatches(query.topic, event.topic)) {
    return false;
  }
  if (
    query.topics !== undefined &&
    query.topics.length > 0 &&
    !query.topics.some((topic) => topicMatches(topic, event.topic))
  ) {
    return false;
  }
  if (query.kind !== undefined && event.kind !== query.kind) return false;
  if (
    query.kinds !== undefined &&
    query.kinds.length > 0 &&
    !query.kinds.includes(event.kind)
  ) {
    return false;
  }
  if (query.severity !== undefined && event.severity !== query.severity) {
    return false;
  }
  if (query.minSeverity !== undefined) {
    const minimum = parseSeverity(query.minSeverity);
    if (!eventMatchesSeverity(event, minimum)) return false;
  }
  if (query.entity !== undefined) {
    const target = resolveEntity(query.entity);
    if (target === null || event.entity === null) return false;
    if (formatEntityId(target) !== formatEntityId(event.entity)) return false;
  }
  if (
    query.sequenceAfter !== undefined &&
    event.sequence <= clampSequence(query.sequenceAfter)
  ) {
    return false;
  }
  if (
    query.sequenceMin !== undefined &&
    event.sequence < clampSequence(query.sequenceMin)
  ) {
    return false;
  }
  if (
    query.sequenceBefore !== undefined &&
    event.sequence >= clampSequence(query.sequenceBefore)
  ) {
    return false;
  }
  return true;
}

export function queryEvents(
  records: readonly EventRecord[],
  query: EventQuery = {},
): EventRecord[] {
  const matches = records.filter((event) => eventMatches(event, query));
  const ordered = [...matches].sort((left, right) =>
    query.descending
      ? right.sequence - left.sequence
      : left.sequence - right.sequence,
  );
  const offset = Math.max(0, Math.floor(query.offset ?? 0));
  const limit = clampLimit(query.limit ?? MAX_LIMIT);
  return ordered.slice(offset, offset + limit);
}

export function sinceEvents(
  records: readonly EventRecord[],
  sequence: number,
  limit = DEFAULT_LIMIT,
): EventRecord[] {
  return queryEvents(records, {
    sequenceAfter: sequence,
    limit,
  });
}

export function pageEvents(
  records: readonly EventRecord[],
  cursor: EventCursor,
): EventRecord[] {
  return queryEvents(records, {
    sequenceAfter: cursor.sequence,
    minSeverity: cursor.severity ?? undefined,
    limit: cursor.limit,
  });
}

export function cursorAfter(
  records: readonly EventRecord[],
  cursor: EventCursor,
): EventCursor {
  const last = records.reduce(
    (maximum, event) => Math.max(maximum, event.sequence),
    cursor.sequence,
  );
  return { ...cursor, sequence: last };
}

export function makeCursor(
  sequence = 0,
  limit = DEFAULT_LIMIT,
  severity: SeverityType | null = null,
): EventCursor {
  return {
    sequence: clampSequence(sequence),
    limit: clampLimit(limit),
    severity: severity === null ? null : parseSeverity(severity),
  };
}

export function byKind(
  records: readonly EventRecord[],
  kind: EventKindType | string,
): EventRecord[] {
  const resolved = parseEventKind(kind);
  return queryEvents(records, { kind: resolved, limit: MAX_LIMIT });
}

export function bySeverity(
  records: readonly EventRecord[],
  severity: SeverityType | string,
  minimum = false,
): EventRecord[] {
  const resolved = parseSeverity(severity);
  return queryEvents(
    records,
    minimum
      ? { minSeverity: resolved, limit: MAX_LIMIT }
      : { severity: resolved, limit: MAX_LIMIT },
  );
}

export function byTopic(
  records: readonly EventRecord[],
  pattern: string,
): EventRecord[] {
  return queryEvents(records, { topic: pattern, limit: MAX_LIMIT });
}

export function byEntity(
  records: readonly EventRecord[],
  entity: EntityId | string,
): EventRecord[] {
  return queryEvents(records, { entity, limit: MAX_LIMIT });
}

function redactScalar(
  value: unknown,
  keys: readonly string[],
  replacement: string,
  depth: number,
): unknown {
  if (depth > 12) return replacement;
  if (Array.isArray(value)) {
    return value.map((entry) =>
      redactScalar(entry, keys, replacement, depth + 1),
    );
  }
  if (typeof value === "object" && value !== null) {
    const result: Record<string, unknown> = {};
    for (const [key, entry] of Object.entries(
      value as Record<string, unknown>,
    )) {
      const sensitive = keys.some((pattern) =>
        key.toLowerCase().includes(pattern.toLowerCase()),
      );
      result[key] = sensitive
        ? replacement
        : redactScalar(entry, keys, replacement, depth + 1);
    }
    return result;
  }
  return value;
}

export function redactValue(
  value: unknown,
  keys: readonly string[] = DEFAULT_REDACT_KEYS,
  replacement = "[redacted]",
): unknown {
  return redactScalar(value, keys, replacement, 0);
}

export function redactEvent(
  event: EventRecord,
  options: RedactOptions = {},
): EventRecord {
  const keys = options.keys ?? DEFAULT_REDACT_KEYS;
  const replacement = options.replacement ?? "[redacted]";
  return {
    ...event,
    entity: options.redactEntity
      ? null
      : event.entity === null
        ? null
        : { ...event.entity },
    fields: redactScalar(event.fields, keys, replacement, 0) as Record<
      string,
      unknown
    >,
  };
}

export function redactEvents(
  records: readonly EventRecord[],
  options: RedactOptions = {},
): EventRecord[] {
  return records.map((event) => redactEvent(event, options));
}

export function eventChecksum(event: EventRecord): string {
  return stableChecksum({
    sequence: event.sequence,
    kind: event.kind,
    topic: event.topic,
    severity: event.severity,
    entity: event.entity === null ? null : formatEntityId(event.entity),
    fields: event.fields,
    revision: event.revision,
  });
}

export function digestEvents(records: readonly EventRecord[]): EventDigest {
  const ordered = [...records].sort(
    (left, right) => left.sequence - right.sequence,
  );
  const byKind: Record<string, number> = {};
  const bySeverity: Record<string, number> = {};
  for (const kind of Object.values(EventKind)) byKind[kind] = 0;
  for (const severity of Object.values(Severity)) bySeverity[severity] = 0;
  for (const event of ordered) {
    byKind[event.kind] = (byKind[event.kind] ?? 0) + 1;
    bySeverity[event.severity] = (bySeverity[event.severity] ?? 0) + 1;
  }
  return {
    count: ordered.length,
    byKind,
    bySeverity,
    firstSequence: ordered.length === 0 ? 0 : ordered[0].sequence,
    lastSequence:
      ordered.length === 0 ? 0 : ordered[ordered.length - 1].sequence,
    checksum: stableChecksum(
      ordered.map((event) => ({
        sequence: event.sequence,
        kind: event.kind,
        severity: event.severity,
        topic: event.topic,
        checksum: eventChecksum(event),
      })),
    ),
  };
}

export function replayEvents(snapshot: EventSnapshot): EventRecord[] {
  if (snapshot.version !== API_VERSION && snapshot.version !== "6") {
    throw new EventError(
      "unsupported_version",
      `Unsupported snapshot version: ${snapshot.version}`,
    );
  }
  const restored: EventRecord[] = [];
  let previous = -1;
  for (const raw of snapshot.records) {
    const event = normalizeEvent(
      {
        sequence: raw.sequence,
        kind: raw.kind,
        topic: raw.topic,
        severity: raw.severity,
        entity: raw.entity,
        fields: raw.fields,
        revision: raw.revision,
      },
      raw.sequence,
    );
    if (event.sequence <= previous) {
      throw new EventError(
        "unordered_snapshot",
        "Replay requires strictly increasing sequences",
      );
    }
    previous = event.sequence;
    restored.push(event);
  }
  return restored;
}

export function compactEvents(
  records: readonly EventRecord[],
  perTopic = 1,
): CompactResult {
  if (!Number.isInteger(perTopic) || perTopic < 1) {
    throw new EventError(
      "invalid_compaction",
      "perTopic must be a positive integer",
    );
  }
  const newest = new Map<string, EventRecord[]>();
  for (const event of [...records].sort(
    (left, right) => right.sequence - left.sequence,
  )) {
    const bucket = newest.get(event.topic) ?? [];
    if (bucket.length < perTopic) bucket.push(event);
    newest.set(event.topic, bucket);
  }
  const kept = [...newest.values()]
    .flat()
    .sort((left, right) => left.sequence - right.sequence);
  const keptSequences = new Set(kept.map((event) => event.sequence));
  return {
    kept,
    removed: records.filter((event) => !keptSequences.has(event.sequence)),
  };
}

export function mergeEventGroups(
  ...groups: readonly (readonly EventRecord[])[]
): EventRecord[] {
  const bySequence = new Map<number, EventRecord>();
  for (const group of groups) {
    for (const event of group) {
      const existing = bySequence.get(event.sequence);
      if (existing === undefined || event.revision >= existing.revision) {
        bySequence.set(event.sequence, event);
      }
    }
  }
  return [...bySequence.values()].sort(
    (left, right) => left.sequence - right.sequence,
  );
}

export function groupEventsBy<K>(
  records: readonly EventRecord[],
  keyOf: (event: EventRecord) => K,
): Map<K, EventRecord[]> {
  const groups = new Map<K, EventRecord[]>();
  for (const event of records) {
    const key = keyOf(event);
    const bucket = groups.get(key) ?? [];
    bucket.push(event);
    groups.set(key, bucket);
  }
  return groups;
}

export function eventStats(records: readonly EventRecord[]): EventStats {
  const byKind: Record<string, number> = {};
  const bySeverity: Record<string, number> = {};
  for (const event of records) {
    byKind[event.kind] = (byKind[event.kind] ?? 0) + 1;
    bySeverity[event.severity] = (bySeverity[event.severity] ?? 0) + 1;
  }
  return {
    count: records.length,
    first: records.length === 0 ? 0 : records[0].sequence,
    last: records.length === 0 ? 0 : records[records.length - 1].sequence,
    byKind,
    bySeverity,
    topics: [...new Set(records.map((event) => event.topic))].sort(),
  };
}

export function formatEventLine(event: EventRecord): string {
  const entity =
    event.entity === null ? "" : ` ${formatEntityId(event.entity)}`;
  return `#${event.sequence} ${event.severity}/${event.kind} ${event.topic}${entity}`;
}

export function describeDigest(digest: EventDigest): string {
  return `${digest.count} events from #${digest.firstSequence} to #${digest.lastSequence} (${digest.checksum})`;
}

export function makeSnapshot(
  records: readonly EventRecord[],
  sequence = nextSequence(records),
): EventSnapshot {
  return {
    version: API_VERSION,
    sequence,
    records: records.map((event) => ({ ...event })),
  };
}

export function eventToWire(event: EventRecord): Record<string, unknown> {
  return {
    sequence: event.sequence,
    kind: event.kind,
    topic: event.topic,
    severity: event.severity,
    entity: event.entity === null ? null : formatEntityId(event.entity),
    fields: { ...event.fields },
    revision: event.revision,
  };
}

export function eventFromWire(raw: Record<string, unknown>): EventRecord {
  if (typeof raw.sequence !== "number" || typeof raw.topic !== "string") {
    throw new EventError("invalid_wire_event", "Wire event is incomplete");
  }
  return normalizeEvent(
    {
      sequence: raw.sequence,
      kind: String(raw.kind ?? ""),
      topic: raw.topic,
      severity: String(raw.severity ?? ""),
      entity: typeof raw.entity === "string" ? raw.entity : null,
      fields:
        typeof raw.fields === "object" && raw.fields !== null
          ? (raw.fields as Record<string, unknown>)
          : {},
      revision: typeof raw.revision === "number" ? raw.revision : 1,
    },
    raw.sequence,
  );
}

export function handlerMatches(
  handler: EventHandler,
  event: EventRecord,
): boolean {
  if (
    handler.topicPattern !== undefined &&
    !topicMatches(handler.topicPattern, event.topic)
  ) {
    return false;
  }
  if (
    handler.kinds !== undefined &&
    handler.kinds.length > 0 &&
    !handler.kinds.includes(event.kind)
  ) {
    return false;
  }
  if (
    handler.minimumSeverity !== undefined &&
    !eventMatchesSeverity(event, handler.minimumSeverity)
  ) {
    return false;
  }
  return true;
}

export class EventStore {
  private events: EventRecord[];
  private counter: number;
  private readonly handlers = new Map<string, EventHandler>();
  private captured: HandlerFailure[] = [];

  constructor(records: readonly EventRecord[] = []) {
    this.events = replayEvents(makeSnapshot(records));
    this.counter =
      this.events.length === 0
        ? -1
        : this.events[this.events.length - 1].sequence;
  }

  get size(): number {
    return this.events.length;
  }

  get head(): number {
    return this.counter + 1;
  }

  get last(): EventRecord | null {
    return this.events.length === 0
      ? null
      : this.events[this.events.length - 1];
  }

  append(
    input: Omit<AppendEventInput, "sequence"> & { sequence?: number },
  ): EventRecord {
    const sequence = input.sequence ?? this.head;
    const event = normalizeEvent(input, sequence);
    if (sequence <= this.counter) {
      throw new EventError(
        "sequence_regression",
        `Sequence ${sequence} is not ahead of ${this.counter}`,
      );
    }
    this.events.push(event);
    this.counter = sequence;
    this.dispatch(event);
    return event;
  }

  appendMany(
    inputs: readonly Omit<AppendEventInput, "sequence">[],
  ): EventRecord[] {
    return inputs.map((input) => this.append(input));
  }

  all(): EventRecord[] {
    return [...this.events];
  }

  query(query: EventQuery = {}): EventRecord[] {
    return queryEvents(this.events, query);
  }

  since(sequence: number, limit = DEFAULT_LIMIT): EventRecord[] {
    return sinceEvents(this.events, sequence, limit);
  }

  find(sequence: number): EventRecord | null {
    return this.events.find((event) => event.sequence === sequence) ?? null;
  }

  byKind(kind: EventKindType | string): EventRecord[] {
    return byKind(this.events, kind);
  }

  bySeverity(severity: SeverityType | string, minimum = false): EventRecord[] {
    return bySeverity(this.events, severity, minimum);
  }

  byTopic(pattern: string): EventRecord[] {
    return byTopic(this.events, pattern);
  }

  redact(options: RedactOptions = {}): EventRecord[] {
    return redactEvents(this.events, options);
  }

  digest(): EventDigest {
    return digestEvents(this.events);
  }

  stats(): EventStats {
    return eventStats(this.events);
  }

  compact(perTopic = 1): CompactResult {
    const result = compactEvents(this.events, perTopic);
    this.events = result.kept;
    return { kept: [...result.kept], removed: result.removed };
  }

  subscribe(handler: EventHandler): () => void {
    if (handler.name.trim().length === 0) {
      throw new EventError("blank_handler", "Handler name cannot be blank");
    }
    const validated: EventHandler = {
      ...handler,
      topicPattern: handler.topicPattern?.trim() || "*",
      kinds:
        handler.kinds === undefined
          ? undefined
          : [...new Set(handler.kinds.map((kind) => parseEventKind(kind)))],
      minimumSeverity:
        handler.minimumSeverity === undefined
          ? undefined
          : parseSeverity(handler.minimumSeverity),
    };
    this.handlers.set(validated.name, validated);
    return () => {
      this.unsubscribe(validated.name);
    };
  }

  unsubscribe(name: string): boolean {
    return this.handlers.delete(name);
  }

  handlerNames(): string[] {
    return [...this.handlers.keys()].sort();
  }

  hasHandler(name: string): boolean {
    return this.handlers.has(name);
  }

  failures(): readonly HandlerFailure[] {
    return [...this.captured];
  }

  clearFailures(): void {
    this.captured = [];
  }

  clear(): void {
    this.events = [];
  }

  snapshot(): EventSnapshot {
    return makeSnapshot(this.events, this.counter);
  }

  restore(snapshot: EventSnapshot): void {
    const restored = replayEvents(snapshot);
    if (
      restored.length > 0 &&
      restored[restored.length - 1].sequence > snapshot.sequence
    ) {
      throw new EventError(
        "invalid_snapshot_sequence",
        "Snapshot sequence precedes its records",
      );
    }
    this.events = restored;
    this.counter = Math.max(snapshot.sequence, nextSequence(restored) - 1);
  }

  topics(): string[] {
    return this.stats().topics;
  }

  kindCounts(): Record<string, number> {
    return this.stats().byKind;
  }

  private dispatch(event: EventRecord): void {
    for (const handler of this.handlers.values()) {
      if (!handlerMatches(handler, event) || handler.callback === undefined) {
        continue;
      }
      try {
        handler.callback(event);
      } catch (error) {
        this.captured.push({
          handler: handler.name,
          sequence: event.sequence,
          message: error instanceof Error ? error.message : String(error),
        });
      }
    }
  }
}

export function eventCapability(kind: EventKindType): Capability {
  switch (kind) {
    case EventKind.AUDIT:
    case EventKind.SECURITY:
      return Capability.ADMIN;
    case EventKind.COMMAND:
      return Capability.AUTOMATION;
    case EventKind.STORAGE:
      return Capability.WRITE;
    case EventKind.PREFERENCE:
      return Capability.READ;
    default:
      return Capability.READ;
  }
}

export function capabilityFromWire(value: unknown): Capability {
  if (typeof value === "string" && isCapability(value)) return value;
  return Capability.READ;
}

export function severityFromWire(value: unknown): SeverityType {
  if (typeof value === "string" && isSeverity(value)) return value;
  return Severity.INFO;
}

export function kindFromWire(value: unknown): EventKindType {
  if (typeof value === "string" && isEventKind(value)) return value;
  return EventKind.SYSTEM;
}
