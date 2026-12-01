/** Local API client for the v5 interface kernel. */

import type {
  ApiEnvelope,
  ApiFailure,
  CommandOutcome,
  CommandRow,
  Preference,
} from "./types";
import { isApiFailure } from "./types";

export interface KernelClientOptions {
  request?: (request: Request) => Promise<Response>;
  version?: string;
}

export interface KernelRequest {
  command: string;
  surface?: string;
  focus?: string;
  query?: string;
  selection?: string[];
  payload?: Record<string, string>;
}

export class KernelClientError extends Error {
  readonly code: string;
  readonly details: string[];

  constructor(code: string, message: string, details: string[]) {
    super(message);
    this.name = "KernelClientError";
    this.code = code;
    this.details = details;
  }
}

function stubResponse(body: unknown): Response {
  return {
    ok: true,
    status: 200,
    json: () => Promise.resolve(body),
  } as Response;
}

export class KernelClient {
  private readonly requestFn: (request: Request) => Promise<Response>;
  private readonly version: string;
  private etags = new Map<string, string>();
  private counter = 0;

  constructor(options: KernelClientOptions = {}) {
    this.requestFn =
      options.request ??
      (() =>
        Promise.resolve(stubResponse({ data: [], meta: { etag: "stub" } })));
    this.version = options.version ?? "v5";
  }

  private nextId(): string {
    this.counter += 1;
    return `${this.version}-${String(this.counter).padStart(6, "0")}`;
  }

  private async call<T>(path: string, body?: unknown): Promise<ApiEnvelope<T>> {
    const request = new Request(`local://kernel/${path}`, {
      method: body === undefined ? "GET" : "POST",
      headers: {
        "content-type": "application/json",
        "x-v5-request-id": this.nextId(),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const response = await this.requestFn(request);
    const payload: unknown = await response.json();
    if (isApiFailure(payload)) {
      const failure = payload as ApiFailure;
      throw new KernelClientError(
        failure.error.code,
        failure.error.message,
        failure.error.details,
      );
    }
    const envelope = payload as ApiEnvelope<T>;
    this.etags.set(path, envelope.meta.etag);
    return envelope;
  }

  async dispatch(request: KernelRequest): Promise<CommandOutcome> {
    const envelope = await this.call<CommandOutcome>("dispatch", request);
    return envelope.data;
  }

  async palette(query: string, page = 1, perPage = 50): Promise<CommandRow[]> {
    const envelope = await this.call<CommandRow[]>(
      `palette?q=${encodeURIComponent(query)}&page=${page}&per_page=${perPage}`,
    );
    return envelope.data;
  }

  async preferences(): Promise<Preference> {
    const envelope = await this.call<Preference>("preferences");
    return envelope.data;
  }

  async snapshot(): Promise<Record<string, unknown>> {
    const envelope = await this.call<Record<string, unknown>>("snapshot");
    return envelope.data;
  }

  async events(since = 0, limit = 50): Promise<unknown[]> {
    const envelope = await this.call<unknown[]>(
      `events?since=${since}&limit=${limit}`,
    );
    return envelope.data;
  }

  etagFor(path: string): string | undefined {
    return this.etags.get(path);
  }

  reset(): void {
    this.etags.clear();
    this.counter = 0;
  }
}

export function describeOutcome(outcome: CommandOutcome): string {
  return `${outcome.id}: ${outcome.status}${outcome.ok ? "" : " (no effect)"}`;
}
