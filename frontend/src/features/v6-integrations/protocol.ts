import {
  AdapterCapability,
  AuditAction,
  AuditDraft,
  AuditOutcome,
  HandoffRequest,
  HandoffResponse,
  HandoffStatus,
  ValidationIssue,
  canonicalJson,
  isAdapterId,
  isCommandId,
  isHandoffId,
  sequenceId,
  validationIssue,
} from "./types";
import { BrokerState, deniedCapabilities } from "./broker";
import { RegistryState, requireAdapter } from "./registry";
import {
  commandFor,
  effectiveSchemas,
  redactConfig,
  resolveConfig,
  validateSchemaValue,
} from "./manifest";

export type Handler = (
  payload: Record<string, unknown>,
  config: Record<string, unknown>,
) => Record<string, unknown>;

export interface RuntimeState {
  handlers: Record<string, Handler>;
  handoffSequence: number;
}

export interface InvokeOutcome {
  runtime: RuntimeState;
  response: HandoffResponse;
  audit: AuditDraft[];
}

export interface InvokeOptions {
  secrets?: Record<string, string>;
  config?: Record<string, unknown>;
  installed?: boolean;
}

export function emptyRuntimeState(): RuntimeState {
  return { handlers: {}, handoffSequence: 0 };
}

export function handlerKey(adapterId: string, commandId: string): string {
  return `${adapterId}:${commandId}`;
}

export function registerHandler(
  runtime: RuntimeState,
  registry: RegistryState,
  adapterId: string,
  commandId: string,
  handler: Handler,
): RuntimeState {
  const installation = requireAdapter(registry, adapterId);
  if (commandFor(installation.manifest, commandId) === null) {
    throw new Error(`Adapter ${adapterId} has no command ${commandId}`);
  }
  return {
    ...runtime,
    handlers: {
      ...runtime.handlers,
      [handlerKey(adapterId, commandId)]: handler,
    },
  };
}

export function unregisterHandler(
  runtime: RuntimeState,
  adapterId: string,
  commandId: string,
): RuntimeState {
  const handlers = { ...runtime.handlers };
  delete handlers[handlerKey(adapterId, commandId)];
  return { ...runtime, handlers };
}

export function handlerFor(
  runtime: RuntimeState,
  adapterId: string,
  commandId: string,
): Handler | null {
  return runtime.handlers[handlerKey(adapterId, commandId)] ?? null;
}

export function registeredHandlers(runtime: RuntimeState): string[] {
  return Object.keys(runtime.handlers).sort();
}

export function missingHandlers(
  runtime: RuntimeState,
  registry: RegistryState,
): string[] {
  const missing: string[] = [];
  for (const adapterId of Object.keys(registry.adapters).sort()) {
    const installation = registry.adapters[adapterId];
    if (!installation.enabled) continue;
    for (const command of installation.manifest.commands) {
      if (handlerFor(runtime, adapterId, command.id) === null) {
        missing.push(handlerKey(adapterId, command.id));
      }
    }
  }
  return missing;
}

export function makeHandoffRequest(
  runtime: RuntimeState,
  request: {
    adapterId: string;
    commandId: string;
    payload?: Record<string, unknown>;
    config?: Record<string, unknown>;
    requestId?: string;
  },
): { runtime: RuntimeState; request: HandoffRequest } {
  const handoffSequence = runtime.handoffSequence + 1;
  const requestId = request.requestId ?? sequenceId("handoff", handoffSequence);
  return {
    runtime: { ...runtime, handoffSequence },
    request: {
      requestId,
      adapterId: request.adapterId,
      commandId: request.commandId,
      payload: { ...(request.payload ?? {}) },
      config: { ...(request.config ?? {}) },
    },
  };
}

function failure(
  request: HandoffRequest,
  status: HandoffStatus,
  errorCode: string,
  errorMessage: string,
  issues: ValidationIssue[] = [],
  adapterRevision = 0,
  auditSequence = 0,
): HandoffResponse {
  return {
    requestId: request.requestId,
    adapterId: request.adapterId,
    commandId: request.commandId,
    status,
    output: null,
    issues,
    errorCode,
    errorMessage,
    adapterRevision,
    auditSequence,
  };
}

function validateRequest(request: HandoffRequest): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  if (!isHandoffId(request.requestId)) {
    issues.push(
      validationIssue("invalid_id", "Invalid request id", "request_id"),
    );
  }
  if (!isAdapterId(request.adapterId)) {
    issues.push(
      validationIssue("invalid_id", "Invalid adapter id", "adapter_id"),
    );
  }
  if (!isCommandId(request.commandId)) {
    issues.push(
      validationIssue("invalid_id", "Invalid command id", "command_id"),
    );
  }
  return issues;
}

export function invokeAdapter(
  runtime: RuntimeState,
  registry: RegistryState,
  broker: BrokerState,
  request: HandoffRequest,
  options: InvokeOptions = {},
): InvokeOutcome {
  const audit: AuditDraft[] = [];
  const requestIssues = validateRequest(request);
  if (requestIssues.length > 0) {
    const response = failure(
      request,
      HandoffStatus.INVALID_INPUT,
      "invalid_request",
      requestIssues[0].message,
      requestIssues,
    );
    audit.push({
      action: AuditAction.INVOKE_FAILED,
      outcome: AuditOutcome.FAILED,
      adapterId: request.adapterId,
      commandId: request.commandId,
      message: "Invalid handoff request",
      fields: { request_id: request.requestId, stage: "request" },
    });
    return { runtime, response, audit };
  }
  const installation = registry.adapters[request.adapterId];
  if (installation === undefined) {
    audit.push({
      action: AuditAction.INVOKE_FAILED,
      outcome: AuditOutcome.FAILED,
      adapterId: request.adapterId,
      commandId: request.commandId,
      message: "Unknown adapter",
      fields: { request_id: request.requestId },
    });
    return {
      runtime,
      response: failure(
        request,
        HandoffStatus.UNKNOWN_ADAPTER,
        "unknown_adapter",
        `Unknown adapter: ${request.adapterId}`,
      ),
      audit,
    };
  }
  const manifest = installation.manifest;
  if (!installation.enabled) {
    audit.push({
      action: AuditAction.INVOKE_FAILED,
      outcome: AuditOutcome.FAILED,
      adapterId: request.adapterId,
      commandId: request.commandId,
      message: "Adapter is disabled",
      fields: { request_id: request.requestId },
    });
    return {
      runtime,
      response: failure(
        request,
        HandoffStatus.DISABLED,
        "adapter_disabled",
        `Adapter is disabled: ${request.adapterId}`,
        [],
        installation.revision,
      ),
      audit,
    };
  }
  const command = commandFor(manifest, request.commandId);
  if (command === null) {
    audit.push({
      action: AuditAction.INVOKE_FAILED,
      outcome: AuditOutcome.FAILED,
      adapterId: request.adapterId,
      commandId: request.commandId,
      message: "Unknown command",
      fields: { request_id: request.requestId },
    });
    return {
      runtime,
      response: failure(
        request,
        HandoffStatus.UNKNOWN_COMMAND,
        "unknown_command",
        `Unknown command: ${request.commandId}`,
        [],
        installation.revision,
      ),
      audit,
    };
  }
  const denied = deniedCapabilities(
    broker,
    request.adapterId,
    command.requires,
    options.installed ?? true,
  );
  if (denied.length > 0) {
    audit.push({
      action: AuditAction.INVOKE_DENIED,
      outcome: AuditOutcome.DENIED,
      adapterId: request.adapterId,
      commandId: request.commandId,
      message: denied[0].reason,
      fields: {
        request_id: request.requestId,
        missing: denied.map((entry) => entry.capability),
      },
    });
    return {
      runtime,
      response: failure(
        request,
        HandoffStatus.DENIED,
        "capability_denied",
        `Missing capabilities: ${denied.map((entry) => entry.capability).join(", ")}`,
        [],
        installation.revision,
      ),
      audit,
    };
  }
  const handler = handlerFor(runtime, request.adapterId, request.commandId);
  if (handler === null) {
    return {
      runtime,
      response: failure(
        request,
        HandoffStatus.FAILED,
        "handler_missing",
        `No handler registered for ${request.adapterId}:${request.commandId}`,
        [],
        installation.revision,
      ),
      audit,
    };
  }
  const schemas = effectiveSchemas(manifest, command);
  const inputIssues = validateSchemaValue(
    request.payload,
    schemas.input,
    "payload",
  );
  if (inputIssues.length > 0) {
    audit.push({
      action: AuditAction.INVOKE_FAILED,
      outcome: AuditOutcome.FAILED,
      adapterId: request.adapterId,
      commandId: request.commandId,
      message: "Input validation failed",
      fields: { request_id: request.requestId, stage: "input" },
    });
    return {
      runtime,
      response: failure(
        request,
        HandoffStatus.INVALID_INPUT,
        "invalid_input",
        inputIssues[0].message,
        inputIssues,
        installation.revision,
      ),
      audit,
    };
  }
  const merged = {
    ...installation.config,
    ...(options.secrets ?? {}),
    ...request.config,
  };
  const resolved = resolveConfig(merged, manifest.configFields);
  if (resolved.issues.length > 0) {
    audit.push({
      action: AuditAction.INVOKE_FAILED,
      outcome: AuditOutcome.FAILED,
      adapterId: request.adapterId,
      commandId: request.commandId,
      message: "Config validation failed",
      fields: { request_id: request.requestId, stage: "config" },
    });
    return {
      runtime,
      response: failure(
        request,
        HandoffStatus.INVALID_INPUT,
        "invalid_config",
        resolved.issues[0].message,
        resolved.issues,
        installation.revision,
      ),
      audit,
    };
  }
  let output: unknown;
  try {
    output = handler(request.payload, resolved.config);
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    audit.push({
      action: AuditAction.INVOKE_FAILED,
      outcome: AuditOutcome.FAILED,
      adapterId: request.adapterId,
      commandId: request.commandId,
      message,
      fields: { request_id: request.requestId, code: "handler_error" },
    });
    return {
      runtime,
      response: failure(
        request,
        HandoffStatus.FAILED,
        "handler_error",
        message,
        [],
        installation.revision,
      ),
      audit,
    };
  }
  if (typeof output !== "object" || output === null || Array.isArray(output)) {
    const issues = [
      validationIssue(
        "invalid_type",
        "Handler output must be an object",
        "output",
      ),
    ];
    audit.push({
      action: AuditAction.INVOKE_FAILED,
      outcome: AuditOutcome.FAILED,
      adapterId: request.adapterId,
      commandId: request.commandId,
      message: "Handler returned a non-object output",
      fields: { request_id: request.requestId, stage: "output" },
    });
    return {
      runtime,
      response: failure(
        request,
        HandoffStatus.INVALID_OUTPUT,
        "invalid_output",
        issues[0].message,
        issues,
        installation.revision,
      ),
      audit,
    };
  }
  const typedOutput = output as Record<string, unknown>;
  const outputIssues = validateSchemaValue(
    typedOutput,
    schemas.output,
    "output",
  );
  if (outputIssues.length > 0) {
    audit.push({
      action: AuditAction.INVOKE_FAILED,
      outcome: AuditOutcome.FAILED,
      adapterId: request.adapterId,
      commandId: request.commandId,
      message: "Output validation failed",
      fields: { request_id: request.requestId, stage: "output" },
    });
    return {
      runtime,
      response: failure(
        request,
        HandoffStatus.INVALID_OUTPUT,
        "invalid_output",
        outputIssues[0].message,
        outputIssues,
        installation.revision,
      ),
      audit,
    };
  }
  audit.push({
    action: AuditAction.INVOKE,
    outcome: AuditOutcome.OK,
    adapterId: request.adapterId,
    commandId: request.commandId,
    fields: {
      request_id: request.requestId,
      capabilities: [...command.requires],
      config: redactConfig(resolved.config, manifest.configFields),
      output_keys: Object.keys(typedOutput).sort(),
    },
  });
  return {
    runtime,
    response: {
      requestId: request.requestId,
      adapterId: request.adapterId,
      commandId: request.commandId,
      status: HandoffStatus.OK,
      output: typedOutput,
      issues: [],
      errorCode: "",
      errorMessage: "",
      adapterRevision: installation.revision,
      auditSequence: 0,
    },
    audit,
  };
}

export function exportMarkdownHandler(
  payload: Record<string, unknown>,
  config: Record<string, unknown>,
): Record<string, unknown> {
  const title = typeof payload.title === "string" ? payload.title.trim() : "";
  if (title.length === 0) throw new Error("Title is required");
  const heading = config.heading === "h2" ? "##" : "#";
  const body = typeof payload.body === "string" ? payload.body : "";
  const tags = Array.isArray(payload.tags)
    ? payload.tags
        .map((entry) => String(entry))
        .filter((entry) => entry.length > 0)
    : [];
  const lines = [`${heading} ${title}`, ""];
  if (body.length > 0) lines.push(body.replace(/\s+$/, ""), "");
  if (tags.length > 0 && config.include_tags !== false) {
    lines.push(tags.map((entry) => `\`#${entry}\``).join(" "), "");
  }
  const markdown = `${lines.join("\n").replace(/\s+$/, "")}\n`;
  return {
    markdown,
    line_count: markdown.split("\n").length - 1,
    tag_count: tags.length,
  };
}

function transformKeys(value: unknown, operation: string): [unknown, number] {
  if (Array.isArray(value)) {
    let changed = 0;
    const items = value.map((entry) => {
      const [child, childChanges] = transformKeys(entry, operation);
      changed += childChanges;
      return child;
    });
    return [items, changed];
  }
  if (typeof value === "object" && value !== null) {
    let changed = 0;
    const entries: [string, unknown][] = [];
    for (const [key, entry] of Object.entries(
      value as Record<string, unknown>,
    )) {
      const name = operation === "uppercase_keys" ? key.toUpperCase() : key;
      if (name !== key) changed += 1;
      const [child, childChanges] = transformKeys(entry, operation);
      changed += childChanges;
      entries.push([name, child]);
    }
    if (operation === "sort_keys")
      entries.sort(([a], [b]) => a.localeCompare(b));
    return [Object.fromEntries(entries), changed];
  }
  return [value, 0];
}

export function jsonTransformHandler(
  payload: Record<string, unknown>,
  _config: Record<string, unknown>,
): Record<string, unknown> {
  const operation = String(payload.operation ?? "");
  if (!["sort_keys", "uppercase_keys", "compact"].includes(operation)) {
    throw new Error(`Unsupported operation: ${operation}`);
  }
  if (operation === "compact") {
    const text = canonicalJson(payload.document);
    return { result: text, changed_keys: 0 };
  }
  const [result, changed] = transformKeys(payload.document, operation);
  return { result, changed_keys: changed };
}

export function parseCsvLine(line: string, delimiter: string): string[] {
  const cells: string[] = [];
  let current = "";
  let quoted = false;
  for (let index = 0; index < line.length; index += 1) {
    const char = line[index];
    if (quoted) {
      if (char === '"' && line[index + 1] === '"') {
        current += '"';
        index += 1;
      } else if (char === '"') {
        quoted = false;
      } else {
        current += char;
      }
      continue;
    }
    if (char === '"') {
      quoted = true;
    } else if (char === delimiter) {
      cells.push(current);
      current = "";
    } else {
      current += char;
    }
  }
  cells.push(current);
  return cells;
}

export function importCsvHandler(
  payload: Record<string, unknown>,
  config: Record<string, unknown>,
): Record<string, unknown> {
  const text = typeof payload.csv === "string" ? payload.csv : "";
  if (text.trim().length === 0) throw new Error("CSV text is empty");
  const delimiter =
    typeof config.delimiter === "string" && config.delimiter.length > 0
      ? config.delimiter
      : ",";
  if (delimiter.length !== 1)
    throw new Error("Delimiter must be a single character");
  const skipEmpty = config.skip_empty !== false;
  const hasHeader = payload.has_header !== false;
  const lines = text
    .split(/\r?\n/)
    .filter((line) => !(skipEmpty && line.trim() === ""));
  if (lines.length === 0) return { rows: [], column_count: 0, row_count: 0 };
  const parsed = lines.map((line) => parseCsvLine(line, delimiter));
  const headers = hasHeader
    ? parsed[0].map((cell, index) => cell.trim() || `column_${index + 1}`)
    : Array.from(
        { length: Math.max(...parsed.map((row) => row.length)) },
        (_, index) => `column_${index + 1}`,
      );
  const body = hasHeader ? parsed.slice(1) : parsed;
  const rows = body.map((row) =>
    Object.fromEntries(
      row.map((cell, index) => [headers[index] ?? `column_${index + 1}`, cell]),
    ),
  );
  const columnCount = Math.max(...parsed.map((row) => row.length));
  return { rows, column_count: columnCount, row_count: rows.length };
}

export function exampleHandlers(): Record<string, Handler> {
  return {
    "markdown-exporter:export": exportMarkdownHandler,
    "json-transformer:transform": jsonTransformHandler,
    "csv-importer:import": importCsvHandler,
  };
}

export function registerExampleHandlers(
  runtime: RuntimeState,
  registry: RegistryState,
): RuntimeState {
  let next = runtime;
  for (const [key, handler] of Object.entries(exampleHandlers())) {
    const [adapterId, commandId] = key.split(":");
    if (registry.adapters[adapterId] === undefined) continue;
    if (commandFor(registry.adapters[adapterId].manifest, commandId) === null) {
      continue;
    }
    next = registerHandler(next, registry, adapterId, commandId, handler);
  }
  return next;
}

export function invokeByCommand(
  runtime: RuntimeState,
  registry: RegistryState,
  broker: BrokerState,
  adapterId: string,
  commandId: string,
  payload: Record<string, unknown> = {},
  options: InvokeOptions = {},
): InvokeOutcome {
  const made = makeHandoffRequest(runtime, {
    adapterId,
    commandId,
    payload,
    config: options.config,
  });
  return invokeAdapter(made.runtime, registry, broker, made.request, options);
}

export function describeResponse(response: HandoffResponse): string {
  const suffix = response.errorMessage ? `: ${response.errorMessage}` : "";
  return `${response.requestId} ${response.adapterId}:${response.commandId} ${response.status}${suffix}`;
}

export function responseOk(response: HandoffResponse): boolean {
  return response.status === HandoffStatus.OK;
}

export function capabilitySet(
  capabilities: readonly AdapterCapability[],
): Set<AdapterCapability> {
  return new Set(capabilities);
}
