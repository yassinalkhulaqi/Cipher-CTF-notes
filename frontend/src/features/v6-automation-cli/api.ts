/**
 * Typed API client for the v6 automation CLI routes.
 *
 * The client is transport-agnostic: hand it a function that turns a route and
 * payload into an {@link ApiReply} (loopback HTTP, an in-memory router or a
 * test double) and it validates and decodes the wire payloads. Error replies
 * become {@link AutomationApiError} with the backend's stable code and
 * structured issues.
 */

import {
  apiErrorFromReply,
  commandSpecFromWire,
  completionFromWire,
  dispatchResultFromWire,
  helpPageFromWire,
  isApiSuccess,
  isRecord,
  macroDefinitionFromWire,
  parseResultFromWire,
  readArray,
  readNumber,
  readString,
  type ApiReply,
  type CommandSpec,
  type Completion,
  type DispatchResult,
  type HelpPage,
  type MacroDefinition,
  type ParseResult,
  type ValidationIssue,
} from "./types";

export const AUTOMATION_ROUTES = {
  describe: "automation.describe",
  health: "automation.health",
  commandsList: "automation.commands.list",
  commandsGet: "automation.commands.get",
  commandsSearch: "automation.commands.search",
  parse: "automation.parse",
  parseScript: "automation.parse.script",
  complete: "automation.complete",
  help: "automation.help",
  format: "automation.format",
  macroList: "automation.macro.list",
  macroGet: "automation.macro.get",
  macroSave: "automation.macro.save",
  macroDelete: "automation.macro.delete",
  macroExpand: "automation.macro.expand",
  dispatch: "automation.dispatch",
  scriptRun: "automation.script.run",
  context: "automation.context",
  contextReset: "automation.context.reset",
  validate: "automation.validate",
  validateScript: "automation.validate.script",
  snapshot: "automation.snapshot",
  restore: "automation.restore",
} as const;

export type AutomationRoute =
  (typeof AUTOMATION_ROUTES)[keyof typeof AUTOMATION_ROUTES];

export type Transport = (
  route: string,
  payload: Readonly<Record<string, unknown>>,
) => Promise<ApiReply>;

export interface CommandPage {
  readonly items: readonly CommandSpec[];
  readonly page: number;
  readonly perPage: number;
  readonly total: number;
}

export class AutomationApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly issues: readonly ValidationIssue[];

  constructor(
    code: string,
    message: string,
    status: number,
    issues: readonly ValidationIssue[] = [],
  ) {
    super(message);
    this.name = "AutomationApiError";
    this.code = code;
    this.status = status;
    this.issues = issues;
  }
}

export class AutomationClient {
  constructor(private readonly transport: Transport) {}

  private async call(
    route: string,
    payload: Readonly<Record<string, unknown>> = {},
  ): Promise<unknown> {
    const reply = await this.transport(route, payload);
    if (!isApiSuccess(reply)) {
      const error = apiErrorFromReply(reply);
      throw new AutomationApiError(
        error?.code ?? "request_failed",
        error?.message ?? `Request failed with status ${reply.status}`,
        reply.status,
        error?.issues ?? [],
      );
    }
    return reply.body["data"];
  }

  async listCommands(
    params: {
      readonly query?: string;
      readonly category?: string;
      readonly page?: number;
      readonly perPage?: number;
    } = {},
  ): Promise<CommandPage> {
    const data = await this.call(AUTOMATION_ROUTES.commandsList, {
      query: params.query ?? "",
      category: params.category ?? "",
      page: params.page ?? 1,
      per_page: params.perPage ?? 20,
    });
    const record = isRecord(data) ? data : {};
    return {
      items: readArray(record, "items").map(commandSpecFromWire),
      page: readNumber(record, "page", 1),
      perPage: readNumber(record, "per_page", 20),
      total: readNumber(record, "total"),
    };
  }

  async getCommand(name: string): Promise<CommandSpec> {
    const data = await this.call(AUTOMATION_ROUTES.commandsGet, { name });
    return commandSpecFromWire(data);
  }

  async searchCommands(
    query: string,
    limit = 10,
  ): Promise<readonly CommandSpec[]> {
    const data = await this.call(AUTOMATION_ROUTES.commandsSearch, {
      query,
      limit,
    });
    const record = isRecord(data) ? data : {};
    return readArray(record, "matches").map((entry) => {
      const match = isRecord(entry) ? entry : {};
      return commandSpecFromWire({
        name: readString(match, "name"),
        summary: readString(match, "summary"),
      });
    });
  }

  async parse(argv: string): Promise<ParseResult> {
    const data = await this.call(AUTOMATION_ROUTES.parse, { argv });
    return parseResultFromWire(data);
  }

  async complete(argv: string, limit = 10): Promise<readonly Completion[]> {
    const data = await this.call(AUTOMATION_ROUTES.complete, { argv, limit });
    const record = isRecord(data) ? data : {};
    return readArray(record, "suggestions").map(completionFromWire);
  }

  async help(command = "", structured = true): Promise<HelpPage> {
    const data = await this.call(AUTOMATION_ROUTES.help, {
      command,
      structured,
    });
    return helpPageFromWire(data);
  }

  async format(
    headers: readonly string[],
    rows: readonly (readonly unknown[])[],
    outputFormat = "table",
  ): Promise<string> {
    const data = await this.call(AUTOMATION_ROUTES.format, {
      headers,
      rows,
      format: outputFormat,
    });
    const record = isRecord(data) ? data : {};
    return readString(record, "text");
  }

  async dispatch(argv: string, dryRun = true): Promise<DispatchResult> {
    const data = await this.call(AUTOMATION_ROUTES.dispatch, {
      argv,
      dry_run: dryRun,
    });
    return dispatchResultFromWire(data);
  }

  async listMacros(): Promise<readonly MacroDefinition[]> {
    const data = await this.call(AUTOMATION_ROUTES.macroList);
    const record = isRecord(data) ? data : {};
    return readArray(record, "macros").map(macroDefinitionFromWire);
  }

  async saveMacro(macro: MacroDefinition): Promise<unknown> {
    return this.call(AUTOMATION_ROUTES.macroSave, { macro });
  }

  async validate(): Promise<boolean> {
    const data = await this.call(AUTOMATION_ROUTES.validate);
    const record = isRecord(data) ? data : {};
    return record["ok"] === true;
  }
}

export function staticTransport(
  handlers: Readonly<
    Record<string, (payload: Readonly<Record<string, unknown>>) => unknown>
  >,
): Transport {
  return async (route, payload) => {
    const handler = handlers[route];
    if (!handler) {
      return {
        status: 404,
        body: {
          error: {
            code: "unknown_route",
            message: `Unknown route: ${route}`,
            details: {},
            issues: [],
          },
          meta: { request_id: "req-000000", version: "6.0" },
        },
      };
    }
    const data = handler(payload);
    return {
      status: 200,
      body: {
        data,
        meta: {
          request_id: "req-000001",
          version: "6.0",
          page: 1,
          per_page: 50,
          total: Array.isArray(data) ? data.length : 0,
          etag: 'W/"static"',
        },
      },
    };
  };
}
