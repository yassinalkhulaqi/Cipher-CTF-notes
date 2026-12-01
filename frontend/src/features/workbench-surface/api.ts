/** Local API client for the v5 workbench surface. */

import { isApiFailure, type ApiEnvelope } from "./types";

export interface WorkbenchClientOptions {
  request?: (request: Request) => Promise<Response>;
}

export class WorkbenchClientError extends Error {
  readonly code: string;
  readonly details: string[];

  constructor(code: string, message: string, details: string[]) {
    super(message);
    this.name = "WorkbenchClientError";
    this.code = code;
    this.details = details;
  }
}

function stubResponse(): Response {
  return {
    ok: true,
    status: 200,
    json: () =>
      Promise.resolve({
        data: [],
        meta: { requestId: "stub", version: "v5", etag: "" },
      }),
  } as Response;
}

function actionBody(
  action: string,
  payload: Record<string, unknown> = {},
): string {
  return JSON.stringify({ action, ...payload });
}

export class WorkbenchClient {
  private readonly requestFn: (request: Request) => Promise<Response>;
  private counter = 0;
  private readonly etags = new Map<string, string>();

  constructor(options: WorkbenchClientOptions = {}) {
    this.requestFn = options.request ?? (() => Promise.resolve(stubResponse()));
  }

  private nextId(): string {
    this.counter += 1;
    return `v5-wb-${String(this.counter).padStart(6, "0")}`;
  }

  private async call<T>(
    action: string,
    payload: Record<string, unknown> = {},
  ): Promise<T> {
    const request = new Request("local://workbench/api", {
      method: "POST",
      headers: {
        "content-type": "application/json",
        "x-v5-request-id": this.nextId(),
      },
      body: actionBody(action, payload),
    });
    const response = await this.requestFn(request);
    const body: unknown = await response.json();
    if (isApiFailure(body)) {
      throw new WorkbenchClientError(
        body.error.code,
        body.error.message,
        body.error.details,
      );
    }
    const envelope = body as ApiEnvelope<T>;
    this.etags.set(action, envelope.meta.etag);
    return envelope.data;
  }

  async readLayout(): Promise<Record<string, unknown>> {
    return this.call<Record<string, unknown>>("layout.read");
  }

  async togglePanel(
    panel: string,
    side?: string,
  ): Promise<Record<string, unknown>> {
    return this.call("layout.toggle", { panel, side });
  }

  async movePanel(
    panel: string,
    side: string,
    before?: string,
  ): Promise<Record<string, unknown>> {
    return this.call("layout.move", { panel, side, before });
  }

  async resize(side: string, size: number): Promise<Record<string, unknown>> {
    return this.call("layout.resize", { side, size });
  }

  async activate(panel: string): Promise<Record<string, unknown>> {
    return this.call("layout.activate", { panel });
  }

  async openTab(
    id: string,
    title: string,
    panel: string,
    resource: string,
  ): Promise<Record<string, unknown>> {
    return this.call("tab.open", { id, title, panel, resource });
  }

  async closeTab(id: string): Promise<Record<string, unknown>> {
    return this.call("tab.close", { id });
  }

  async grid(payload: Record<string, unknown> = {}): Promise<unknown[]> {
    return this.call<unknown[]>("grid.run", payload);
  }

  async activity(since = 0, limit = 50): Promise<unknown[]> {
    return this.call<unknown[]>("activity.query", { since, limit });
  }

  async saveWorkspace(name: string): Promise<Record<string, unknown>> {
    return this.call("workspace.save", { name });
  }

  async loadWorkspace(name: string): Promise<Record<string, unknown>> {
    return this.call("workspace.load", { name });
  }

  async listWorkspaces(): Promise<unknown[]> {
    return this.call<unknown[]>("workspace.list");
  }

  async validate(): Promise<string[]> {
    return this.call<string[]>("workbench.validate");
  }

  etagFor(action: string): string | undefined {
    return this.etags.get(action);
  }

  get requestCount(): number {
    return this.counter;
  }
}

export function actionLabel(
  action: string,
  payload: Record<string, unknown>,
): string {
  const target = String(payload.panel ?? payload.id ?? payload.name ?? "");
  return target ? `${action}(${target})` : action;
}
