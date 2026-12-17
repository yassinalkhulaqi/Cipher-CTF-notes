/**
 * Typed request/response layer for the activity feature.
 *
 * `activityRoute` is a pure, in-memory implementation of the JSON routes that
 * the Python activity API exposes; `createLocalTransport` wraps it in the same
 * `Transport` contract a loopback HTTP client would use, and `ActivityClient`
 * gives the UI typed convenience methods. No network access is required.
 */

import {
  ActivityCursor,
  ActivityDigest,
  ActivityEvent,
  ActivityFilter,
  ActivityGrouping,
  ActivityHeatmap,
  ActivityPage,
  ActivityStats,
  ApiEnvelope,
  ApiErrorBody,
  ApiFailure,
  ApiMeta,
  DEFAULT_PAGE_LIMIT,
  EventInput,
  MergeReport,
  ReplayReport,
  RetentionPolicy,
  ACTIVITY_VERSION,
  SummaryRecord,
  clampLimit,
  filterFromWire,
  filterIsEmpty,
  filterToWire,
  isApiFailure,
  makeApiMeta,
  makeCursor,
  makeEvent,
  makeFilter,
  makeRetention,
  padRequestId,
  parseActivityKind,
  parseGroupField,
  parseSeverity,
} from "./types";
import {
  detectGaps,
  filterEvents,
  mergeStreams,
  nextSequence,
  pageEvents,
  replayStream,
  sortEvents,
} from "./timeline";
import {
  activityStats,
  countsByKind,
  groupEvents,
  subjectPrefixes,
} from "./grouping";
import { buildHeatmap } from "./heatmap";
import { makeDigest, renderDigestText } from "./digest";
import { compactEvents, summaryCovers, summaryVerifies } from "./compaction";

export const ACTIVITY_ROUTES = [
  "activity.health",
  "activity.event.append",
  "activity.event.get",
  "activity.event.page",
  "activity.event.filter",
  "activity.group",
  "activity.heatmap",
  "activity.digest",
  "activity.gaps",
  "activity.replay",
  "activity.merge",
  "activity.compact",
  "activity.retention",
  "activity.stats",
  "activity.subjects",
  "activity.validate",
  "activity.snapshot",
  "activity.restore",
] as const;
export type ActivityRoute = (typeof ACTIVITY_ROUTES)[number];

export interface ActivityRequest {
  route: ActivityRoute;
  payload: Record<string, unknown>;
}

export interface ActivityResponse {
  status: number;
  body: Record<string, unknown>;
}

export type Transport = (request: ActivityRequest) => Promise<ActivityResponse>;

export interface LocalRouteResult {
  status: number;
  data: unknown;
  error: ApiErrorBody | null;
  perPage: number;
  total: number;
}

function ok(
  data: unknown,
  perPage = DEFAULT_PAGE_LIMIT,
  total = 0,
): LocalRouteResult {
  return { status: 200, data, error: null, perPage, total };
}

function created(
  data: unknown,
  perPage = DEFAULT_PAGE_LIMIT,
  total = 0,
): LocalRouteResult {
  return { status: 201, data, error: null, perPage, total };
}

function fail(
  code: string,
  message: string,
  details: Record<string, unknown> = {},
): LocalRouteResult {
  const status = code === "not_found" ? 404 : 400;
  return {
    status,
    data: null,
    error: { code, message, details },
    perPage: DEFAULT_PAGE_LIMIT,
    total: 0,
  };
}

export function cursorToWire(cursor: ActivityCursor): Record<string, unknown> {
  return { after: cursor.after, before: cursor.before, limit: cursor.limit };
}

export function cursorFromWire(raw: Record<string, unknown>): ActivityCursor {
  return makeCursor({
    after: typeof raw.after === "number" ? raw.after : 0,
    before: typeof raw.before === "number" ? raw.before : null,
    limit: typeof raw.limit === "number" ? raw.limit : DEFAULT_PAGE_LIMIT,
  });
}

export function pageToWire(page: ActivityPage): Record<string, unknown> {
  return {
    items: page.items,
    cursor: cursorToWire(page.cursor),
    total: page.total,
    returned: page.items.length,
    has_more: page.hasMore,
    next: page.next === null ? null : cursorToWire(page.next),
    previous: page.previous === null ? null : cursorToWire(page.previous),
  };
}

export function groupingToWire(
  grouping: ActivityGrouping,
): Record<string, unknown> {
  return {
    field: grouping.field,
    groups: grouping.groups,
    total: grouping.total,
  };
}

export function heatmapToWire(
  heatmap: ActivityHeatmap,
): Record<string, unknown> {
  return { ...heatmap, days: heatmap.cells.length };
}

export function digestToWire(digest: ActivityDigest): Record<string, unknown> {
  return { ...digest, text: renderDigestText(digest) };
}

export function statsToWire(stats: ActivityStats): Record<string, unknown> {
  return {
    ...stats,
    span: stats.count === 0 ? 0 : stats.lastSequence - stats.firstSequence,
    has_gaps:
      stats.count > 0 &&
      stats.lastSequence - stats.firstSequence + 1 !== stats.count,
  };
}

export function mergeToWire(report: MergeReport): Record<string, unknown> {
  return { ...report, count: report.events.length };
}

export function replayToWire(report: ReplayReport): Record<string, unknown> {
  return {
    ...report,
    missing: report.gaps.reduce((sum, entry) => sum + entry.count, 0),
  };
}

function eventsFromPayload(raw: unknown): ActivityEvent[] {
  if (!Array.isArray(raw)) throw new Error("Events must be an array");
  return raw.map((entry) => {
    if (typeof entry !== "object" || entry === null) {
      throw new Error("Event entries must be objects");
    }
    return makeEvent(entry as unknown as EventInput);
  });
}

function filterFromPayload(payload: Record<string, unknown>): ActivityFilter {
  const raw = payload.filter;
  if (raw === undefined || raw === null) return makeFilter();
  if (typeof raw !== "object" || Array.isArray(raw)) {
    throw new Error("Filter must be an object");
  }
  return filterFromWire(raw as Record<string, unknown>);
}

function requireInt(value: unknown, label: string): number {
  if (typeof value !== "number" || !Number.isInteger(value)) {
    throw new Error(`${label} must be an integer`);
  }
  return value;
}

export function validateStream(events: readonly ActivityEvent[]): {
  ok: boolean;
  issues: Record<string, unknown>[];
} {
  const issues: Record<string, unknown>[] = [];
  let previous = 0;
  const seen = new Set<number>();
  events.forEach((event, position) => {
    if (event.sequence <= previous) {
      issues.push({
        code: "non_monotonic",
        message: "Sequences must be strictly increasing",
        path: `events[${position}].sequence`,
      });
    }
    if (seen.has(event.sequence)) {
      issues.push({
        code: "duplicate_sequence",
        message: `Duplicate sequence: ${event.sequence}`,
        path: `events[${position}].sequence`,
      });
    }
    seen.add(event.sequence);
    previous = event.sequence;
  });
  return { ok: issues.length === 0, issues };
}

export function activityRoute(
  events: readonly ActivityEvent[],
  route: ActivityRoute,
  payload: Record<string, unknown> = {},
): LocalRouteResult {
  const ordered = sortEvents(events);
  try {
    switch (route) {
      case "activity.health": {
        const stats = activityStats(ordered);
        return ok({
          status: "ok",
          version: ACTIVITY_VERSION,
          events: stats.count,
          actors: stats.actors,
          subjects: stats.subjects,
          first_sequence: stats.firstSequence,
          last_sequence: stats.lastSequence,
          next_sequence: nextSequence(ordered),
          gaps: detectGaps(ordered).length,
        });
      }
      case "activity.event.append": {
        const event = makeEvent({
          ...(payload as unknown as EventInput),
          sequence: nextSequence(ordered),
        });
        return created(event);
      }
      case "activity.event.get": {
        const sequence = requireInt(payload.sequence, "sequence");
        const event = ordered.find((entry) => entry.sequence === sequence);
        if (event === undefined) {
          return fail("not_found", `Missing resource: ${sequence}`);
        }
        return ok(event);
      }
      case "activity.event.page": {
        const cursor = cursorFromWire(payload);
        const filter = filterFromPayload(payload);
        const selected = filterIsEmpty(filter)
          ? ordered
          : filterEvents(ordered, filter);
        const page = pageEvents(selected, cursor);
        return ok(pageToWire(page), cursor.limit, page.total);
      }
      case "activity.event.filter": {
        const filter = filterFromPayload(payload);
        const selected = filterEvents(ordered, filter);
        return ok(
          {
            filter: filterToWire(filter),
            items: selected,
            total: selected.length,
          },
          Math.max(1, selected.length),
          selected.length,
        );
      }
      case "activity.group": {
        const field = parseGroupField(payload.field ?? "actor");
        const filter = filterFromPayload(payload);
        const selected = filterIsEmpty(filter)
          ? ordered
          : filterEvents(ordered, filter);
        return ok(groupingToWire(groupEvents(selected, field)));
      }
      case "activity.heatmap": {
        const filter = filterFromPayload(payload);
        const selected = filterIsEmpty(filter)
          ? ordered
          : filterEvents(ordered, filter);
        return ok(heatmapToWire(buildHeatmap(selected)));
      }
      case "activity.digest": {
        const since = typeof payload.since === "string" ? payload.since : "";
        const until = typeof payload.until === "string" ? payload.until : "";
        const period =
          typeof payload.period === "string" ? payload.period : "all";
        const top = typeof payload.top === "number" ? payload.top : 5;
        const selected = ordered.filter((event) => {
          if (event.date === "") return since === "" && until === "";
          if (since !== "" && event.date < since) return false;
          return !(until !== "" && event.date > until);
        });
        return ok(digestToWire(makeDigest(selected, period, top)));
      }
      case "activity.gaps": {
        const start =
          payload.start === undefined || payload.start === null
            ? null
            : requireInt(payload.start, "start");
        const end =
          payload.end === undefined || payload.end === null
            ? null
            : requireInt(payload.end, "end");
        const gaps = detectGaps(ordered, start, end);
        return ok({ gaps, count: gaps.length });
      }
      case "activity.replay": {
        const incoming = eventsFromPayload(payload.events ?? []);
        const start =
          payload.start === undefined || payload.start === null
            ? null
            : requireInt(payload.start, "start");
        return ok(replayToWire(replayStream(incoming, start)));
      }
      case "activity.merge": {
        const incoming = eventsFromPayload(payload.events ?? []);
        return ok(mergeToWire(mergeStreams(ordered, incoming)));
      }
      case "activity.compact": {
        const keepLast =
          typeof payload.keep_last === "number" ? payload.keep_last : 100;
        const segmentSize =
          typeof payload.segment_size === "number" ? payload.segment_size : 100;
        const maxSummaries =
          typeof payload.max_summaries === "number"
            ? payload.max_summaries
            : null;
        const result = compactEvents(
          ordered,
          keepLast,
          segmentSize,
          [],
          maxSummaries,
        );
        return ok({
          kept: result.kept.length,
          summaries: result.summaries,
          removed: result.removed,
          preserved: result.preserved,
          total: result.total,
        });
      }
      case "activity.retention": {
        const raw =
          typeof payload.policy === "object" && payload.policy !== null
            ? (payload.policy as Record<string, unknown>)
            : {};
        const policy = makeRetention({
          keepLast: typeof raw.keep_last === "number" ? raw.keep_last : 100,
          maxEvents: typeof raw.max_events === "number" ? raw.max_events : null,
          segmentSize:
            typeof raw.segment_size === "number" ? raw.segment_size : 100,
          maxSummaries:
            typeof raw.max_summaries === "number" ? raw.max_summaries : null,
        });
        return ok({
          keep_last: policy.keepLast,
          max_events: policy.maxEvents,
          segment_size: policy.segmentSize,
          max_summaries: policy.maxSummaries,
        });
      }
      case "activity.stats":
        return ok(statsToWire(activityStats(ordered)));
      case "activity.subjects": {
        const subjects = subjectPrefixes(ordered);
        return ok({ subjects, count: subjects.length });
      }
      case "activity.validate": {
        const report = validateStream(ordered);
        return ok({
          ok: report.ok,
          errors: report.issues.length,
          warnings: 0,
          issues: report.issues,
        });
      }
      case "activity.snapshot":
        return ok({
          version: ACTIVITY_VERSION,
          sequence:
            ordered.length > 0 ? ordered[ordered.length - 1].sequence : 0,
          events: ordered,
        });
      case "activity.restore": {
        const snapshot = payload.snapshot;
        if (typeof snapshot !== "object" || snapshot === null) {
          return fail("invalid_request", "Snapshot must be an object");
        }
        const rawEvents = (snapshot as Record<string, unknown>).events;
        const restored = eventsFromPayload(rawEvents ?? []);
        return ok({ restored: true, count: restored.length });
      }
      default:
        return fail("unknown_route", `Unknown route: ${String(route)}`);
    }
  } catch (error) {
    return fail(
      "invalid_request",
      error instanceof Error ? error.message : String(error),
    );
  }
}

export function createLocalTransport(
  getEvents: () => readonly ActivityEvent[],
): Transport {
  let counter = 0;
  return async (request: ActivityRequest): Promise<ActivityResponse> => {
    counter += 1;
    const requestId = padRequestId(counter);
    const result = activityRoute(getEvents(), request.route, request.payload);
    const meta = metaToWire(
      makeApiMeta({
        requestId,
        perPage: result.perPage,
        total: result.total,
      }),
    );
    const body: Record<string, unknown> =
      result.error !== null
        ? { error: result.error, meta }
        : { data: result.data, meta };
    return { status: result.status, body };
  };
}

function metaToWire(meta: ApiMeta): Record<string, unknown> {
  return {
    request_id: meta.requestId,
    page: meta.page,
    per_page: meta.perPage,
    total: meta.total,
    etag: meta.etag,
    version: meta.version,
  };
}

export class ActivityClient {
  constructor(private readonly transport: Transport) {}

  async request(
    route: ActivityRoute,
    payload: Record<string, unknown> = {},
  ): Promise<ActivityResponse> {
    return this.transport({ route, payload });
  }

  async health(): Promise<ActivityResponse> {
    return this.request("activity.health");
  }

  async append(input: EventInput): Promise<ActivityResponse> {
    return this.request("activity.event.append", { ...input });
  }

  async get(sequence: number): Promise<ActivityResponse> {
    return this.request("activity.event.get", { sequence });
  }

  async page(
    cursor: Partial<ActivityCursor> = {},
    filter: Record<string, unknown> = {},
  ): Promise<ActivityResponse> {
    return this.request("activity.event.page", {
      ...cursorToWire(makeCursor(cursor)),
      filter,
    });
  }

  async filterEvents(
    filter: Record<string, unknown> = {},
  ): Promise<ActivityResponse> {
    return this.request("activity.event.filter", { filter });
  }

  async group(
    field = "actor",
    filter: Record<string, unknown> = {},
  ): Promise<ActivityResponse> {
    return this.request("activity.group", { field, filter });
  }

  async heatmap(
    filter: Record<string, unknown> = {},
  ): Promise<ActivityResponse> {
    return this.request("activity.heatmap", { filter });
  }

  async digest(
    period = "all",
    since = "",
    until = "",
    top = 5,
  ): Promise<ActivityResponse> {
    return this.request("activity.digest", { period, since, until, top });
  }

  async gaps(start?: number, end?: number): Promise<ActivityResponse> {
    return this.request("activity.gaps", { start, end });
  }

  async replay(
    events: EventInput[],
    start?: number,
  ): Promise<ActivityResponse> {
    return this.request("activity.replay", { events, start });
  }

  async merge(events: EventInput[]): Promise<ActivityResponse> {
    return this.request("activity.merge", { events });
  }

  async compact(
    keepLast?: number,
    segmentSize?: number,
    maxSummaries?: number,
  ): Promise<ActivityResponse> {
    return this.request("activity.compact", {
      keep_last: keepLast,
      segment_size: segmentSize,
      max_summaries: maxSummaries,
    });
  }

  async retention(
    policy: Partial<RetentionPolicy> = {},
  ): Promise<ActivityResponse> {
    const wire: Record<string, unknown> = {};
    if (policy.keepLast !== undefined) wire.keep_last = policy.keepLast;
    if (policy.maxEvents !== undefined) wire.max_events = policy.maxEvents;
    if (policy.segmentSize !== undefined)
      wire.segment_size = policy.segmentSize;
    if (policy.maxSummaries !== undefined) {
      wire.max_summaries = policy.maxSummaries;
    }
    return this.request("activity.retention", { policy: wire });
  }

  async stats(): Promise<ActivityResponse> {
    return this.request("activity.stats");
  }

  async subjects(): Promise<ActivityResponse> {
    return this.request("activity.subjects");
  }

  async validate(): Promise<ActivityResponse> {
    return this.request("activity.validate");
  }

  async snapshot(): Promise<ActivityResponse> {
    return this.request("activity.snapshot");
  }

  async restore(snapshot: Record<string, unknown>): Promise<ActivityResponse> {
    return this.request("activity.restore", { snapshot });
  }
}

export function responseData<T>(response: ActivityResponse): T | null {
  const data = response.body.data;
  return data === undefined ? null : (data as T);
}

export function responseError(response: ActivityResponse): ApiErrorBody | null {
  const error = response.body.error;
  if (typeof error !== "object" || error === null) return null;
  const candidate = error as Record<string, unknown>;
  if (
    typeof candidate.code !== "string" ||
    typeof candidate.message !== "string"
  ) {
    return null;
  }
  return {
    code: candidate.code,
    message: candidate.message,
    details:
      typeof candidate.details === "object" && candidate.details !== null
        ? (candidate.details as Record<string, unknown>)
        : {},
  };
}

export function isSuccess(response: ActivityResponse): boolean {
  return response.status >= 200 && response.status < 300;
}

export function isFailure(
  response: ActivityResponse,
): response is ActivityResponse & { body: ApiFailure } {
  return isApiFailure(response.body);
}

export function envelopeOf<T>(
  response: ActivityResponse,
): ApiEnvelope<T> | null {
  if (!isSuccess(response)) return null;
  if (!("data" in response.body)) return null;
  return response.body as unknown as ApiEnvelope<T>;
}

export function summaryCounts(
  summaries: readonly SummaryRecord[],
): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const summary of summaries) {
    for (const [key, value] of Object.entries(summary.byKind)) {
      counts[key] = (counts[key] ?? 0) + value;
    }
  }
  return counts;
}

export function summaryCoverage(
  summaries: readonly SummaryRecord[],
  sequence: number,
): SummaryRecord | null {
  return summaries.find((summary) => summaryCovers(summary, sequence)) ?? null;
}

export function summariesAreValid(
  summaries: readonly SummaryRecord[],
): boolean {
  let previous = 0;
  for (const summary of summaries) {
    if (summary.firstSequence <= previous) return false;
    if (!summaryVerifies(summary)) return false;
    previous = summary.lastSequence;
  }
  return true;
}

export function wireKinds(events: readonly ActivityEvent[]): string[] {
  return Object.keys(countsByKind(events));
}

export function parseSeverityWire(value: unknown): string {
  try {
    return parseSeverity(value);
  } catch {
    return "";
  }
}

export function parseKindWire(value: unknown): string {
  try {
    return parseActivityKind(value);
  } catch {
    return "";
  }
}

export function clampCursorLimit(limit: number): number {
  return clampLimit(limit);
}
