/**
 * Typed client for the security API routes.
 *
 * The transport is injectable (`fetch` in the browser, a stub in tests), and
 * every method returns parsed domain data or throws `SecurityClientError`
 * with the structured error body from the backend envelope. Request ids come
 * from a monotonic counter so logs correlate with backend audit entries.
 */

import {
  API_VERSION,
  DEFAULT_LIMIT,
  isApiEnvelope,
  isApiFailure,
  makeApiMeta,
  type ApiEnvelope,
  type ApiMeta,
  type AuditQueryWire,
  type PrivacyMode,
  type PrivacyPostureWire,
  type PrivacyStateWire,
  type RecoveryIssueWire,
  type RecoveryOutcomeWire,
  type RedactionResultWire,
  type RotationResultWire,
  type ScanResultWire,
  type SealedEnvelopeWire,
  type SecretAccessWire,
  type SecretRecordSummary,
  type ValidationIssue,
} from "./types";

export type Transport = (request: Request) => Promise<Response>;

export interface ClientOptions {
  transport?: Transport;
  baseUrl?: string;
  version?: string;
  requestPrefix?: string;
  defaultLimit?: number;
}

export interface CallOptions {
  method?: "GET" | "POST" | "PUT" | "DELETE";
  body?: unknown;
  query?: Record<string, string | number | boolean | undefined>;
}

export const ROUTE_DESCRIBE = "security.describe";
export const ROUTE_POSTURE = "security.posture";
export const ROUTE_MODE_GET = "security.mode";
export const ROUTE_MODE_SET = "security.mode.set";
export const ROUTE_KEYRING_CREATE = "security.keyring.create";
export const ROUTE_KEYRING_ROTATE = "security.keyring.rotate";
export const ROUTE_SECRET_SEAL = "security.secret.seal";
export const ROUTE_SECRET_OPEN = "security.secret.open";
export const ROUTE_SECRET_LIST = "security.secret.list";
export const ROUTE_RECOVERY_ISSUE = "security.recovery.issue";
export const ROUTE_RECOVERY_CONSUME = "security.recovery.consume";
export const ROUTE_RECOVERY_LIST = "security.recovery.list";
export const ROUTE_SCAN = "security.scan";
export const ROUTE_REDACT = "security.redact";
export const ROUTE_AUDIT_QUERY = "security.audit.query";
export const ROUTE_INTEGRITY = "security.integrity";
export const ROUTE_SNAPSHOT = "security.snapshot";
export const ROUTE_RESTORE = "security.snapshot.restore";
export const ROUTE_VALIDATE = "security.validate";

export const SECURITY_ROUTES: readonly string[] = [
  ROUTE_DESCRIBE,
  ROUTE_POSTURE,
  ROUTE_MODE_GET,
  ROUTE_MODE_SET,
  ROUTE_KEYRING_CREATE,
  ROUTE_KEYRING_ROTATE,
  ROUTE_SECRET_SEAL,
  ROUTE_SECRET_OPEN,
  ROUTE_SECRET_LIST,
  ROUTE_RECOVERY_ISSUE,
  ROUTE_RECOVERY_CONSUME,
  ROUTE_RECOVERY_LIST,
  ROUTE_SCAN,
  ROUTE_REDACT,
  ROUTE_AUDIT_QUERY,
  ROUTE_INTEGRITY,
  ROUTE_SNAPSHOT,
  ROUTE_RESTORE,
  ROUTE_VALIDATE,
];

export class SecurityClientError extends Error {
  readonly code: string;
  readonly status: number;
  readonly details: Record<string, unknown>;

  constructor(
    code: string,
    message: string,
    status = 0,
    details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "SecurityClientError";
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

export function queryString(
  query: Record<string, string | number | boolean | undefined> = {},
): string {
  const parts: string[] = [];
  for (const key of Object.keys(query).sort()) {
    const value = query[key];
    if (value === undefined) continue;
    parts.push(
      `${encodeURIComponent(key)}=${encodeURIComponent(String(value))}`,
    );
  }
  return parts.length === 0 ? "" : `?${parts.join("&")}`;
}

export function routeUrl(
  baseUrl: string,
  route: string,
  query: Record<string, string | number | boolean | undefined> = {},
): string {
  return `${baseUrl.replace(/\/$/, "")}/${route.replace(/^\//, "")}${queryString(query)}`;
}

export function padRequestId(value: number, prefix = "sec"): string {
  return `${prefix}-${String(value).padStart(6, "0")}`;
}

export function describeClientError(error: SecurityClientError): string {
  return `${error.code} (${error.status}): ${error.message}`;
}

export function issuesFromError(error: SecurityClientError): ValidationIssue[] {
  const raw = error.details.issues;
  if (!Array.isArray(raw)) return [];
  return raw
    .filter(
      (entry): entry is Record<string, unknown> =>
        typeof entry === "object" && entry !== null,
    )
    .map((entry) => ({
      code: String(entry.code ?? "unknown"),
      message: String(entry.message ?? "Invalid value"),
      path: String(entry.path ?? ""),
    }));
}

export function envelopeOf<T>(
  data: T,
  overrides: Partial<ApiMeta> = {},
): ApiEnvelope<T> {
  return {
    data,
    meta: makeApiMeta({
      requestId: overrides.requestId ?? "",
      page: overrides.page ?? 1,
      perPage: overrides.perPage ?? DEFAULT_LIMIT,
      total: overrides.total ?? 1,
      etag: overrides.etag ?? "",
      version: overrides.version ?? API_VERSION,
    }),
  };
}

export class SecurityClient {
  private readonly transport: Transport;
  private readonly baseUrl: string;
  private readonly version: string;
  private readonly prefix: string;
  private readonly defaultLimit: number;
  private readonly requests: Request[] = [];
  private counter = 0;

  constructor(options: ClientOptions = {}) {
    this.transport = options.transport ?? ((request) => fetch(request));
    this.baseUrl = options.baseUrl ?? "local://security";
    this.version = options.version ?? API_VERSION;
    this.prefix = options.requestPrefix ?? "sec";
    this.defaultLimit = options.defaultLimit ?? DEFAULT_LIMIT;
  }

  private nextId(): string {
    this.counter += 1;
    return padRequestId(this.counter, this.prefix);
  }

  async call<T>(
    route: string,
    options: CallOptions = {},
  ): Promise<ApiEnvelope<T>> {
    const method = options.method ?? "GET";
    const url = routeUrl(this.baseUrl, route, options.query ?? {});
    const request = new Request(url, {
      method,
      headers: {
        "content-type": "application/json",
        "x-v6-request-id": this.nextId(),
        "x-v6-version": this.version,
      },
      body:
        options.body === undefined ? undefined : JSON.stringify(options.body),
    });
    this.requests.push(request);
    const response = await this.transport(request);
    const payload: unknown = await response.json().catch(() => null);
    if (!response.ok) {
      if (isApiFailure(payload)) {
        throw new SecurityClientError(
          payload.error.code,
          payload.error.message,
          response.status,
          payload.error.details,
        );
      }
      throw new SecurityClientError(
        "http_error",
        `Request failed with status ${response.status}`,
        response.status,
        { route },
      );
    }
    if (isApiFailure(payload)) {
      throw new SecurityClientError(
        payload.error.code,
        payload.error.message,
        response.status,
        payload.error.details,
      );
    }
    if (!isApiEnvelope(payload)) {
      throw new SecurityClientError(
        "invalid_envelope",
        `Response for ${route} is not an envelope`,
        response.status,
      );
    }
    return payload as ApiEnvelope<T>;
  }

  async describe(): Promise<Record<string, unknown>> {
    return (await this.call<Record<string, unknown>>(ROUTE_DESCRIBE)).data;
  }

  async posture(): Promise<PrivacyPostureWire> {
    return (await this.call<PrivacyPostureWire>(ROUTE_POSTURE)).data;
  }

  async mode(): Promise<PrivacyStateWire> {
    return (await this.call<PrivacyStateWire>(ROUTE_MODE_GET)).data;
  }

  async setMode(
    mode: PrivacyMode,
    options: { reason?: string; proof?: string } = {},
  ): Promise<PrivacyStateWire> {
    return (
      await this.call<PrivacyStateWire>(ROUTE_MODE_SET, {
        method: "POST",
        body: { mode, ...options },
      })
    ).data;
  }

  async createKeyring(passphrase: string): Promise<Record<string, unknown>> {
    return (
      await this.call<Record<string, unknown>>(ROUTE_KEYRING_CREATE, {
        method: "POST",
        body: { passphrase },
      })
    ).data;
  }

  async rotateKeyring(
    oldPassphrase: string,
    newPassphrase: string,
  ): Promise<RotationResultWire> {
    return (
      await this.call<RotationResultWire>(ROUTE_KEYRING_ROTATE, {
        method: "POST",
        body: { old_passphrase: oldPassphrase, new_passphrase: newPassphrase },
      })
    ).data;
  }

  async sealSecret(
    passphrase: string,
    name: string,
    value: string,
  ): Promise<SecretRecordSummary> {
    return (
      await this.call<SecretRecordSummary>(ROUTE_SECRET_SEAL, {
        method: "POST",
        body: { passphrase, name, value },
      })
    ).data;
  }

  async openSecret(passphrase: string, id: string): Promise<SecretAccessWire> {
    return (
      await this.call<SecretAccessWire>(ROUTE_SECRET_OPEN, {
        method: "POST",
        body: { passphrase, id },
      })
    ).data;
  }

  async secrets(): Promise<SecretRecordSummary[]> {
    return (await this.call<SecretRecordSummary[]>(ROUTE_SECRET_LIST)).data;
  }

  async issueRecoveryCodes(count = 5): Promise<RecoveryIssueWire> {
    return (
      await this.call<RecoveryIssueWire>(ROUTE_RECOVERY_ISSUE, {
        method: "POST",
        body: { count },
      })
    ).data;
  }

  async consumeRecoveryCode(code: string): Promise<RecoveryOutcomeWire> {
    return (
      await this.call<RecoveryOutcomeWire>(ROUTE_RECOVERY_CONSUME, {
        method: "POST",
        body: { code },
      })
    ).data;
  }

  async recovery(): Promise<Record<string, unknown>[]> {
    return (await this.call<Record<string, unknown>[]>(ROUTE_RECOVERY_LIST))
      .data;
  }

  async scan(text: string, includeEntropy = true): Promise<ScanResultWire> {
    return (
      await this.call<ScanResultWire>(ROUTE_SCAN, {
        method: "POST",
        body: { text, include_entropy: includeEntropy },
      })
    ).data;
  }

  async redact(text: string): Promise<RedactionResultWire> {
    return (
      await this.call<RedactionResultWire>(ROUTE_REDACT, {
        method: "POST",
        body: { text },
      })
    ).data;
  }

  async audit(
    options: { kind?: string; limit?: number } = {},
  ): Promise<AuditQueryWire> {
    return (
      await this.call<AuditQueryWire>(ROUTE_AUDIT_QUERY, {
        method: "POST",
        body: {
          kind: options.kind,
          limit: options.limit ?? this.defaultLimit,
        },
      })
    ).data;
  }

  async integrity(): Promise<Record<string, unknown>> {
    return (await this.call<Record<string, unknown>>(ROUTE_INTEGRITY)).data;
  }

  async snapshot(): Promise<Record<string, unknown>> {
    return (await this.call<Record<string, unknown>>(ROUTE_SNAPSHOT)).data;
  }

  async restore(
    snapshot: Record<string, unknown>,
  ): Promise<Record<string, unknown>> {
    return (
      await this.call<Record<string, unknown>>(ROUTE_RESTORE, {
        method: "POST",
        body: { snapshot },
      })
    ).data;
  }

  async validate(): Promise<Record<string, unknown>> {
    return (await this.call<Record<string, unknown>>(ROUTE_VALIDATE)).data;
  }

  requestCount(): number {
    return this.requests.length;
  }

  requestsFor(route: string): Request[] {
    return this.requests.filter(
      (request) => new URL(request.url).pathname.replace(/^\//, "") === route,
    );
  }

  lastRequest(): Request | null {
    return this.requests[this.requests.length - 1] ?? null;
  }

  reset(): void {
    this.requests.length = 0;
    this.counter = 0;
  }
}

export function envelopeData<T>(envelope: ApiEnvelope<T>): T {
  return envelope.data;
}

export function sealedEnvelopeSize(envelope: SealedEnvelopeWire): number {
  return (
    envelope.salt.length +
    envelope.nonce.length +
    envelope.ct.length +
    envelope.tag.length
  );
}

export function isRedactedAccess(access: SecretAccessWire): boolean {
  return access.redacted || access.value === "[redacted]";
}
