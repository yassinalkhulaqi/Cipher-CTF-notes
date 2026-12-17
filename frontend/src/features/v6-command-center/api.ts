/**
 * Typed transport facade for the command-center JSON API.
 *
 * The client mirrors the Python `CommandCenterApi` route names and envelope
 * shape. A transport is injected, so the same client works against the
 * loopback server, the kernel bridge or an in-memory fake in tests.
 */

import {
  API_VERSION,
  DEFAULT_LIMIT,
  isApiEnvelope,
  isApiFailure,
  makeApiMeta,
  makeApiFailure,
  makeEnvelope,
  stableChecksum,
  type ApiEnvelope,
  type ApiMeta,
  type CommandDefinition,
  type InvocationRecord,
  type MacroDefinition,
  type PaletteResult,
  type Platform,
  type ResolvedStep,
  type ShortcutGroup,
  type ValidationIssue,
} from "./types";

export const Routes = {
  HEALTH: "health",
  COMMANDS_LIST: "commands.list",
  COMMANDS_GET: "commands.get",
  COMMANDS_SEARCH: "commands.search",
  COMMANDS_REGISTER: "commands.register",
  COMMANDS_ENABLE: "commands.enable",
  COMMANDS_WHEN: "commands.when",
  PALETTE_QUERY: "palette.query",
  BINDINGS_MAP: "bindings.map",
  BINDINGS_CONFLICTS: "bindings.conflicts",
  BINDINGS_RESOLVE: "bindings.resolve",
  MACROS_LIST: "macros.list",
  MACROS_REGISTER: "macros.register",
  MACROS_EXPAND: "macros.expand",
  HISTORY_LIST: "history.list",
  HISTORY_RECORD: "history.record",
  DOCS_SHORTCUTS: "docs.shortcuts",
  SNAPSHOT: "snapshot",
  RESTORE: "restore",
  VALIDATE: "validate",
} as const;
export type Route = (typeof Routes)[keyof typeof Routes];

export interface TransportRequest {
  readonly route: string;
  readonly payload: Readonly<Record<string, unknown>>;
  readonly requestId: string;
}

export interface TransportResponse {
  readonly status: number;
  readonly body: unknown;
}

export type Transport = (
  request: TransportRequest,
) => Promise<TransportResponse>;

export class CommandCenterClientError extends Error {
  readonly code: string;
  readonly status: number;
  readonly details: Readonly<Record<string, unknown>>;

  constructor(
    code: string,
    message: string,
    status = 0,
    details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "CommandCenterClientError";
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

export function describeClientError(error: CommandCenterClientError): string {
  return `${error.code} (${error.status}): ${error.message}`;
}

export function queryString(
  params: Readonly<Record<string, string | number | boolean | undefined>> = {},
): string {
  const entries = Object.entries(params)
    .filter(([, value]) => value !== undefined)
    .map(([key, value]) => [key, String(value)] as const)
    .sort(([left], [right]) => (left < right ? -1 : left > right ? 1 : 0));
  if (entries.length === 0) return "";
  return `?${entries.map(([key, value]) => `${encodeURIComponent(key)}=${encodeURIComponent(value)}`).join("&")}`;
}

export function routeUrl(
  base: string,
  route: string,
  params: Readonly<Record<string, string | number | boolean | undefined>> = {},
): string {
  const trimmed = base.replace(/\/+$/, "");
  return `${trimmed}/${route.replace(/^\/+/, "")}${queryString(params)}`;
}

export function etagForValue(value: unknown): string {
  return `W/"${stableChecksum(value)}"`;
}

export function envelopeOf<T>(
  data: T,
  overrides: Partial<ApiMeta> = {},
): ApiEnvelope<T> {
  const meta = makeApiMeta(overrides);
  return makeEnvelope(data, {
    ...meta,
    etag: overrides.etag ?? etagForValue(data),
  });
}

export function successResponse<T>(
  data: T,
  status = 200,
  overrides: Partial<ApiMeta> = {},
): TransportResponse {
  return { status, body: envelopeOf(data, overrides) };
}

export function failureResponse(
  code: string,
  message: string,
  status = 400,
  details: Record<string, unknown> = {},
): TransportResponse {
  return { status, body: makeApiFailure(code, message, details) };
}

export function parseReply<T>(response: TransportResponse): ApiEnvelope<T> {
  if (response.status === 304) {
    throw new CommandCenterClientError(
      "not_modified",
      "The resource has no new content",
      304,
    );
  }
  const body = response.body;
  if (response.status >= 400 || isApiFailure(body)) {
    if (isApiFailure(body)) {
      throw new CommandCenterClientError(
        body.error.code,
        body.error.message,
        response.status,
        { ...body.error.details },
      );
    }
    throw new CommandCenterClientError(
      "request_failed",
      `Request failed with status ${response.status}`,
      response.status,
    );
  }
  if (!isApiEnvelope(body)) {
    throw new CommandCenterClientError(
      "invalid_envelope",
      "Response is not a command-center envelope",
      response.status,
    );
  }
  return body as ApiEnvelope<T>;
}

export interface CommandCenterClientOptions {
  readonly transport: Transport;
  readonly baseUrl?: string;
  readonly defaultLimit?: number;
}

export interface CommandListOptions {
  readonly category?: string;
  readonly includeHidden?: boolean;
  readonly page?: number;
  readonly perPage?: number;
}

export interface CommandCenterHealth {
  readonly status: string;
  readonly version: string;
  readonly platform: string;
  readonly counts: Readonly<Record<string, number>>;
}

export class CommandCenterClient {
  private readonly transport: Transport;
  private readonly baseUrl: string;
  private readonly defaultLimit: number;
  private counter = 0;
  private requests: TransportRequest[] = [];

  constructor(options: CommandCenterClientOptions) {
    this.transport = options.transport;
    this.baseUrl = options.baseUrl ?? "local://command-center";
    this.defaultLimit = options.defaultLimit ?? DEFAULT_LIMIT;
  }

  nextRequestId(): string {
    this.counter += 1;
    return `req-${String(this.counter).padStart(6, "0")}`;
  }

  requestCount(): number {
    return this.requests.length;
  }

  lastRequest(): TransportRequest | null {
    return this.requests.length === 0
      ? null
      : this.requests[this.requests.length - 1];
  }

  url(
    route: string,
    params: Record<string, string | number | boolean | undefined> = {},
  ): string {
    return routeUrl(this.baseUrl, route, params);
  }

  private async call<T>(
    route: string,
    payload: Record<string, unknown> = {},
  ): Promise<T> {
    const request: TransportRequest = {
      route,
      payload,
      requestId: this.nextRequestId(),
    };
    this.requests.push(request);
    const response = await this.transport(request);
    return parseReply<T>(response).data;
  }

  health(): Promise<CommandCenterHealth> {
    return this.call<CommandCenterHealth>(Routes.HEALTH);
  }

  commands(
    options: CommandListOptions = {},
  ): Promise<readonly CommandDefinition[]> {
    return this.call<readonly CommandDefinition[]>(Routes.COMMANDS_LIST, {
      category: options.category ?? "",
      include_hidden: options.includeHidden ?? false,
      page: options.page ?? 1,
      per_page: options.perPage ?? this.defaultLimit,
    });
  }

  command(id: string): Promise<CommandDefinition> {
    return this.call<CommandDefinition>(Routes.COMMANDS_GET, { id });
  }

  search(
    query: string,
    limit = this.defaultLimit,
  ): Promise<readonly unknown[]> {
    return this.call<readonly unknown[]>(Routes.COMMANDS_SEARCH, {
      query,
      limit,
    });
  }

  register(command: CommandDefinition): Promise<CommandDefinition> {
    return this.call<CommandDefinition>(Routes.COMMANDS_REGISTER, { command });
  }

  enable(id: string, enabled: boolean): Promise<CommandDefinition> {
    return this.call<CommandDefinition>(Routes.COMMANDS_ENABLE, {
      id,
      enabled,
    });
  }

  setWhen(id: string, when: string): Promise<CommandDefinition> {
    return this.call<CommandDefinition>(Routes.COMMANDS_WHEN, { id, when });
  }

  palette(query = "", limit = this.defaultLimit): Promise<PaletteResult> {
    return this.call<PaletteResult>(Routes.PALETTE_QUERY, { query, limit });
  }

  bindingMap(platform: Platform): Promise<readonly ShortcutGroup[]> {
    return this.call<readonly ShortcutGroup[]>(Routes.BINDINGS_MAP, {
      platform,
    });
  }

  conflicts(platform: Platform): Promise<readonly unknown[]> {
    return this.call<readonly unknown[]>(Routes.BINDINGS_CONFLICTS, {
      platform,
    });
  }

  resolveBinding(
    binding: string,
    platform: Platform,
  ): Promise<CommandDefinition> {
    return this.call<CommandDefinition>(Routes.BINDINGS_RESOLVE, {
      binding,
      platform,
    });
  }

  macros(): Promise<readonly MacroDefinition[]> {
    return this.call<readonly MacroDefinition[]>(Routes.MACROS_LIST);
  }

  registerMacro(macro: MacroDefinition): Promise<MacroDefinition> {
    return this.call<MacroDefinition>(Routes.MACROS_REGISTER, { macro });
  }

  expandMacro(
    name: string,
    inputs: Readonly<Record<string, string>> = {},
  ): Promise<readonly ResolvedStep[]> {
    return this.call<readonly ResolvedStep[]>(Routes.MACROS_EXPAND, {
      name,
      inputs,
    });
  }

  history(limit = this.defaultLimit): Promise<readonly InvocationRecord[]> {
    return this.call<readonly InvocationRecord[]>(Routes.HISTORY_LIST, {
      limit,
    });
  }

  recordHistory(
    invocation: Readonly<Record<string, unknown>>,
  ): Promise<InvocationRecord> {
    return this.call<InvocationRecord>(Routes.HISTORY_RECORD, { invocation });
  }

  docs(
    platform: Platform,
    style: "markdown" | "text" = "markdown",
  ): Promise<string> {
    return this.call<string>(Routes.DOCS_SHORTCUTS, { platform, style });
  }

  snapshot(): Promise<Readonly<Record<string, unknown>>> {
    return this.call<Readonly<Record<string, unknown>>>(Routes.SNAPSHOT);
  }

  restore(
    snapshot: Readonly<Record<string, unknown>>,
  ): Promise<Readonly<Record<string, unknown>>> {
    return this.call<Readonly<Record<string, unknown>>>(Routes.RESTORE, {
      snapshot,
    });
  }

  validate(): Promise<{
    readonly ok: boolean;
    readonly issues: readonly ValidationIssue[];
  }> {
    return this.call(Routes.VALIDATE);
  }

  static version(): string {
    return API_VERSION;
  }
}
