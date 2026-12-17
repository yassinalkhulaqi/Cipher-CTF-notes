import {
  API_VERSION,
  canonicalJson,
  stableChecksum,
  type ValidationIssue,
} from "./types";
import { errorFromWire, isAppError, type AppError } from "./errors";

export const RELEASE_ROUTES = {
  HEALTH: "health",
  ERRORS: "errors.catalog",
  ERROR_LOOKUP: "errors.lookup",
  BUDGETS: "budgets.list",
  BUDGET_MEASURE: "budgets.measure",
  BUDGET_EVALUATE: "budgets.evaluate",
  BUDGET_COMPARE: "budgets.compare",
  TOURS: "onboarding.tours",
  TOUR_START: "onboarding.start",
  TOUR_COMPLETE: "onboarding.complete",
  TOUR_SKIP: "onboarding.skip",
  TOUR_RESUME: "onboarding.resume",
  TOUR_PROGRESS: "onboarding.progress",
  EMPTY_STATES: "surfaces.empty",
  EMPTY_STATE_PUT: "surfaces.empty.put",
  SKELETONS: "surfaces.skeletons",
  SKELETON_PUT: "surfaces.skeleton.put",
  NOTES: "notes.list",
  NOTES_PUT: "notes.put",
  NOTES_RENDER: "notes.render",
  FLAGS: "flags.list",
  FLAG_PUT: "flags.put",
  FLAG_EVALUATE: "flags.evaluate",
  FLAG_EVALUATE_ALL: "flags.evaluate_all",
  SNAPSHOT: "snapshot",
  VALIDATE: "validate",
} as const;

export type ReleaseRoute = (typeof RELEASE_ROUTES)[keyof typeof RELEASE_ROUTES];

export const RELEASE_ROUTE_LIST: readonly ReleaseRoute[] = Object.values(
  RELEASE_ROUTES,
).sort() as ReleaseRoute[];

export interface ReleaseRequest {
  route: string;
  payload: Record<string, unknown>;
  requestId: string;
}

export interface ReleaseResponse {
  status: number;
  body: Record<string, unknown>;
}

export type Transport = (request: ReleaseRequest) => Promise<ReleaseResponse>;

export interface ReleaseMeta {
  requestId: string;
  page: number;
  perPage: number;
  total: number;
  etag: string;
  version: string;
}

export interface ReleaseEnvelope<T> {
  data: T;
  meta: ReleaseMeta;
}

export class ReleaseClientError extends Error {
  readonly code: string;
  readonly status: number;
  readonly remediation: string;

  constructor(code: string, message: string, status = 0, remediation = "") {
    super(message);
    this.name = "ReleaseClientError";
    this.code = code;
    this.status = status;
    this.remediation = remediation;
  }

  static from(error: AppError, status = 0): ReleaseClientError {
    return new ReleaseClientError(
      error.code,
      error.message,
      status,
      error.remediation,
    );
  }
}

export function parseMeta(raw: unknown): ReleaseMeta {
  const value =
    typeof raw === "object" && raw !== null
      ? (raw as Record<string, unknown>)
      : {};
  return {
    requestId: String(value.request_id ?? value.requestId ?? ""),
    page: Number(value.page ?? 1),
    perPage: Number(value.per_page ?? value.perPage ?? 50),
    total: Number(value.total ?? 0),
    etag: String(value.etag ?? ""),
    version: String(value.version ?? API_VERSION),
  };
}

export function isEnvelope(
  value: unknown,
): value is { data: unknown; meta: unknown } {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as Record<string, unknown>;
  return (
    "data" in candidate &&
    typeof candidate.meta === "object" &&
    candidate.meta !== null
  );
}

export function isFailure(
  value: unknown,
): value is { error: Record<string, unknown>; meta: unknown } {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as Record<string, unknown>;
  return typeof candidate.error === "object" && candidate.error !== null;
}

export function failureError(
  body: Record<string, unknown>,
  status = 0,
): ReleaseClientError {
  const raw = body.error;
  if (!isFailure({ error: raw })) {
    return new ReleaseClientError("release.unknown", "Request failed", status);
  }
  const parsed = errorFromWire(raw as Record<string, unknown>);
  const details = (raw as Record<string, unknown>).details;
  const remediation =
    parsed.remediation ||
    (typeof details === "object" && details !== null
      ? String((details as Record<string, unknown>).remediation ?? "")
      : "");
  return new ReleaseClientError(
    parsed.code,
    parsed.message,
    status,
    remediation,
  );
}

export function makeMeta(overrides: Partial<ReleaseMeta> = {}): ReleaseMeta {
  return {
    requestId: overrides.requestId ?? "",
    page: overrides.page ?? 1,
    perPage: overrides.perPage ?? 50,
    total: overrides.total ?? 0,
    etag: overrides.etag ?? "",
    version: overrides.version ?? API_VERSION,
  };
}

export function makeEnvelope<T>(
  data: T,
  overrides: Partial<ReleaseMeta> = {},
): ReleaseEnvelope<T> {
  const meta = makeMeta({
    ...overrides,
    etag: overrides.etag ?? `W/"${stableChecksum(canonicalJson(data))}"`,
    total: overrides.total ?? 1,
  });
  return { data, meta };
}

export function envelopeFromBody<T>(
  body: Record<string, unknown>,
): ReleaseEnvelope<T> {
  if (!isEnvelope(body)) {
    throw new ReleaseClientError(
      "release.invalid_envelope",
      "Reply is not an envelope",
    );
  }
  return { data: body.data as T, meta: parseMeta(body.meta) };
}

export class ReleaseClient {
  private counter = 0;

  constructor(
    private readonly transport: Transport,
    private readonly prefix = "rel",
  ) {}

  nextRequestId(): string {
    this.counter += 1;
    return `${this.prefix}-${String(this.counter).padStart(6, "0")}`;
  }

  async call<T>(
    route: string,
    payload: Record<string, unknown> = {},
  ): Promise<ReleaseEnvelope<T>> {
    const requestId = this.nextRequestId();
    const response = await this.transport({ route, payload, requestId });
    if (response.status >= 400 || isFailure(response.body)) {
      throw failureError(response.body, response.status);
    }
    return envelopeFromBody<T>(response.body);
  }

  health(): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.HEALTH);
  }

  errors(): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.ERRORS);
  }

  lookupError(code: string): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.ERROR_LOOKUP, { code });
  }

  budgets(): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.BUDGETS);
  }

  measure(
    name: string,
    ticks: number,
    allocations: number,
    label = "",
  ): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.BUDGET_MEASURE, {
      name,
      ticks,
      allocations,
      label,
    });
  }

  evaluateBudget(
    name: string,
  ): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.BUDGET_EVALUATE, { name });
  }

  compareBudgets(
    threshold = 0.1,
  ): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.BUDGET_COMPARE, { threshold });
  }

  tours(): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.TOURS);
  }

  startTour(tourId: string): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.TOUR_START, { tour: tourId });
  }

  completeStep(
    tourId: string,
    stepId: string,
    interacted = false,
  ): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.TOUR_COMPLETE, {
      tour: tourId,
      step: stepId,
      interacted,
    });
  }

  skipTour(tourId: string): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.TOUR_SKIP, { tour: tourId });
  }

  resumeTour(
    tourId: string,
  ): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.TOUR_RESUME, { tour: tourId });
  }

  tourProgress(
    tourId: string,
  ): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.TOUR_PROGRESS, { tour: tourId });
  }

  emptyStates(): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.EMPTY_STATES);
  }

  putEmptyState(
    payload: Record<string, unknown>,
  ): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.EMPTY_STATE_PUT, payload);
  }

  skeletons(): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.SKELETONS);
  }

  putSkeleton(
    payload: Record<string, unknown>,
  ): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.SKELETON_PUT, payload);
  }

  notes(): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.NOTES);
  }

  putNotes(
    payload: Record<string, unknown>,
  ): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.NOTES_PUT, payload);
  }

  renderNotes(
    version: string,
  ): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.NOTES_RENDER, { version });
  }

  flags(): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.FLAGS);
  }

  putFlag(
    payload: Record<string, unknown>,
  ): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.FLAG_PUT, payload);
  }

  evaluateFlag(
    key: string,
    subject: string,
  ): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.FLAG_EVALUATE, { key, subject });
  }

  evaluateFlags(
    subject: string,
  ): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.FLAG_EVALUATE_ALL, { subject });
  }

  snapshot(): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.SNAPSHOT);
  }

  validate(): Promise<ReleaseEnvelope<Record<string, unknown>>> {
    return this.call(RELEASE_ROUTES.VALIDATE);
  }
}

export function createReleaseClient(
  transport: Transport,
  prefix = "rel",
): ReleaseClient {
  return new ReleaseClient(transport, prefix);
}

export function memoryTransport(
  handler: (request: ReleaseRequest) => ReleaseResponse,
): Transport {
  return async (request) => handler(request);
}

export function okReply<T>(data: T, requestId = "rel-000001"): ReleaseResponse {
  const envelope = makeEnvelope(data, { requestId });
  return { status: 200, body: envelope as unknown as Record<string, unknown> };
}

export function failureReply(
  code: string,
  message: string,
  status = 400,
  details: Record<string, unknown> = {},
): ReleaseResponse {
  return {
    status,
    body: {
      error: { code, message, details },
      meta: makeMeta(),
    },
  };
}

export function describeIssues(issues: readonly ValidationIssue[]): string {
  if (issues.length === 0) return "No issues";
  return issues
    .map((issue) => `${issue.code} at ${issue.path || "$"}`)
    .join("; ");
}

export function isAppErrorValue(value: unknown): value is AppError {
  return isAppError(value);
}
