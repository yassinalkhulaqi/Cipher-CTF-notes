/**
 * Typed client for the v6 theme JSON API.
 *
 * The client is transport-agnostic: hand it a function that turns a
 * `ThemeRequest` into an `ApiReply` (loopback HTTP, an in-memory router or a
 * test double) and it validates the envelope. Error replies become
 * `ThemeClientError` with the backend's stable code, details and issues.
 */

import {
  API_VERSION,
  type ContrastReport,
  type MotionPlan,
  type Palette,
  type ThemeDiff,
  type ThemeManifest,
  type ThemeSummary,
  type TokenMap,
  type ValidationIssue,
} from "./types";

export const ThemeRoute = {
  HEALTH: "theme.health",
  LIST: "theme.list",
  GET: "theme.get",
  TOKENS: "theme.tokens",
  PALETTE: "theme.palette",
  DERIVE: "theme.derive",
  CONTRAST: "theme.contrast",
  CSS: "theme.css",
  MANIFEST_GET: "theme.manifest.get",
  MANIFEST_PUT: "theme.manifest.put",
  REGISTER: "theme.register",
  ACTIVATE: "theme.activate",
  DENSITY_SET: "theme.density.set",
  MOTION_RESOLVE: "theme.motion.resolve",
  MOTION_SET: "theme.motion.set",
  DIFF: "theme.diff",
  REVISIONS: "theme.revisions",
  ROLLBACK: "theme.rollback",
  SNAPSHOT: "theme.snapshot",
  VALIDATE: "theme.validate",
} as const;
export type ThemeRoute = (typeof ThemeRoute)[keyof typeof ThemeRoute];

export const THEME_ROUTES: readonly ThemeRoute[] = Object.values(ThemeRoute);

export interface ThemeRequest {
  readonly route: ThemeRoute;
  readonly payload: Readonly<Record<string, unknown>>;
}

export interface ApiMeta {
  readonly requestId: string;
  readonly page: number;
  readonly perPage: number;
  readonly total: number;
  readonly etag: string;
  readonly version: string;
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

export interface ApiFailure {
  readonly error: ApiErrorBody;
  readonly meta: ApiMeta;
}

export type ApiReply<T = unknown> = ApiEnvelope<T> | ApiFailure;

export type ThemeTransport = (request: ThemeRequest) => ApiReply;

export function emptyMeta(overrides: Partial<ApiMeta> = {}): ApiMeta {
  return {
    requestId: "",
    page: 1,
    perPage: 50,
    total: 0,
    etag: "",
    version: API_VERSION,
    ...overrides,
  };
}

export function makeRequest(
  route: ThemeRoute,
  payload: Readonly<Record<string, unknown>> = {},
): ThemeRequest {
  return { route, payload };
}

export function isApiFailure(reply: ApiReply): reply is ApiFailure {
  return "error" in reply;
}

export function isApiEnvelope<T>(reply: ApiReply<T>): reply is ApiEnvelope<T> {
  return "data" in reply;
}

export class ThemeClientError extends Error {
  readonly code: string;
  readonly details: Readonly<Record<string, unknown>>;

  constructor(
    code: string,
    message: string,
    details: Readonly<Record<string, unknown>> = {},
  ) {
    super(message);
    this.name = "ThemeClientError";
    this.code = code;
    this.details = details;
  }

  issues(): readonly ValidationIssue[] {
    const raw = this.details.issues;
    if (!Array.isArray(raw)) return [];
    return raw.filter(
      (entry): entry is ValidationIssue =>
        entry !== null &&
        typeof entry === "object" &&
        typeof (entry as ValidationIssue).code === "string" &&
        typeof (entry as ValidationIssue).message === "string",
    );
  }
}

export function unwrap<T>(reply: ApiReply<T>): T {
  if (isApiFailure(reply)) {
    throw new ThemeClientError(
      reply.error.code,
      reply.error.message,
      reply.error.details,
    );
  }
  return reply.data;
}

function record(
  value: unknown,
  label: string,
): Readonly<Record<string, unknown>> {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    throw new ThemeClientError(
      "invalid_reply",
      `Expected an object for ${label}`,
    );
  }
  return value as Readonly<Record<string, unknown>>;
}

export interface ThemeList {
  readonly themes: readonly ThemeSummary[];
  readonly active: string;
}

export interface ThemeHealth {
  readonly [key: string]: unknown;
}

export interface ThemeCss {
  readonly selector: string;
  readonly css: string;
}

export interface PalettePayload {
  readonly palette: Palette;
  readonly contrast: ContrastReport;
}

export class ThemeClient {
  private readonly transport: ThemeTransport;

  constructor(transport: ThemeTransport) {
    this.transport = transport;
  }

  private call<T>(
    route: ThemeRoute,
    payload: Readonly<Record<string, unknown>> = {},
  ): T {
    return unwrap(this.transport(makeRequest(route, payload)) as ApiReply<T>);
  }

  health(): ThemeHealth {
    return this.call<ThemeHealth>(ThemeRoute.HEALTH);
  }

  list(): ThemeList {
    const data = record(this.call<unknown>(ThemeRoute.LIST), "theme.list");
    const themes = Array.isArray(data.themes)
      ? (data.themes as ThemeSummary[])
      : [];
    return { themes, active: String(data.active ?? "") };
  }

  get(themeId: string): Readonly<Record<string, unknown>> {
    return record(
      this.call<unknown>(ThemeRoute.GET, { theme: themeId }),
      "theme.get",
    );
  }

  tokens(themeId?: string): TokenMap {
    const data = record(
      this.call<unknown>(
        ThemeRoute.TOKENS,
        themeId === undefined ? {} : { theme: themeId },
      ),
      "theme.tokens",
    );
    return record(data.tokens, "tokens") as TokenMap;
  }

  palette(themeId?: string): PalettePayload {
    const data = record(
      this.call<unknown>(
        ThemeRoute.PALETTE,
        themeId === undefined ? {} : { theme: themeId },
      ),
      "theme.palette",
    );
    return {
      palette: record(data.palette, "palette") as unknown as Palette,
      contrast: record(data.contrast, "contrast") as unknown as ContrastReport,
    };
  }

  derive(
    seed: string,
    mode = "dark",
    name = "",
  ): Readonly<Record<string, unknown>> {
    return record(
      this.call<unknown>(ThemeRoute.DERIVE, { seed, mode, name }),
      "theme.derive",
    );
  }

  contrast(themeId?: string): ContrastReport {
    const data = record(
      this.call<unknown>(
        ThemeRoute.CONTRAST,
        themeId === undefined ? {} : { theme: themeId },
      ),
      "theme.contrast",
    );
    return data as unknown as ContrastReport;
  }

  css(themeId?: string, selector = ":root"): ThemeCss {
    const data = record(
      this.call<unknown>(ThemeRoute.CSS, {
        ...(themeId === undefined ? {} : { theme: themeId }),
        selector,
      }),
      "theme.css",
    );
    return {
      selector: String(data.selector ?? selector),
      css: String(data.css ?? ""),
    };
  }

  manifest(themeId?: string): ThemeManifest {
    const data = record(
      this.call<unknown>(
        ThemeRoute.MANIFEST_GET,
        themeId === undefined ? {} : { theme: themeId },
      ),
      "theme.manifest.get",
    );
    return record(data.manifest, "manifest") as unknown as ThemeManifest;
  }

  importManifest(
    manifest: Readonly<Record<string, unknown>> | string,
  ): Readonly<Record<string, unknown>> {
    return record(
      this.call<unknown>(ThemeRoute.MANIFEST_PUT, { manifest }),
      "theme.manifest.put",
    );
  }

  register(
    theme: Readonly<Record<string, unknown>>,
  ): Readonly<Record<string, unknown>> {
    return record(
      this.call<unknown>(ThemeRoute.REGISTER, { theme }),
      "theme.register",
    );
  }

  activate(themeId: string): Readonly<Record<string, unknown>> {
    return record(
      this.call<unknown>(ThemeRoute.ACTIVATE, { theme: themeId }),
      "theme.activate",
    );
  }

  setDensity(density: string): Readonly<Record<string, unknown>> {
    return record(
      this.call<unknown>(ThemeRoute.DENSITY_SET, { density }),
      "theme.density.set",
    );
  }

  resolveMotion(policy?: string): MotionPlan {
    const data = record(
      this.call<unknown>(
        ThemeRoute.MOTION_RESOLVE,
        policy === undefined ? {} : { policy },
      ),
      "theme.motion.resolve",
    );
    return data as unknown as MotionPlan;
  }

  setMotion(motion: string): Readonly<Record<string, unknown>> {
    return record(
      this.call<unknown>(ThemeRoute.MOTION_SET, { motion }),
      "theme.motion.set",
    );
  }

  diff(base: string, target: string): ThemeDiff {
    const data = record(
      this.call<unknown>(ThemeRoute.DIFF, { base, target }),
      "theme.diff",
    );
    return data as unknown as ThemeDiff;
  }

  revisions(themeId: string): readonly Readonly<Record<string, unknown>>[] {
    const data = record(
      this.call<unknown>(ThemeRoute.REVISIONS, { theme: themeId }),
      "revisions",
    );
    return Array.isArray(data.revisions)
      ? (data.revisions as Readonly<Record<string, unknown>>[])
      : [];
  }

  rollback(
    themeId: string,
    revision: number,
  ): Readonly<Record<string, unknown>> {
    return record(
      this.call<unknown>(ThemeRoute.ROLLBACK, { theme: themeId, revision }),
      "rollback",
    );
  }

  snapshot(): Readonly<Record<string, unknown>> {
    return record(this.call<unknown>(ThemeRoute.SNAPSHOT), "theme.snapshot");
  }

  validate(): {
    readonly ok: boolean;
    readonly issues: readonly ValidationIssue[];
  } {
    const data = record(
      this.call<unknown>(ThemeRoute.VALIDATE),
      "theme.validate",
    );
    const issues = Array.isArray(data.issues)
      ? (data.issues as ValidationIssue[])
      : [];
    return { ok: data.ok === true, issues };
  }
}
