import {
  API_VERSION,
  AdapterCapability,
  ApiEnvelope,
  ApiFailure,
  ConsentDecision,
  HandoffResponse,
  parseCapability,
  parseConsentDecision,
  stableChecksum,
  makeApiFailure,
  makeEnvelope,
  type AuditEntry,
  type CapabilityDecision,
  type ConsentRecord,
  type GrantRecord,
  type ValidationIssue,
} from "./types";
import {
  BrokerState,
  applyConsent,
  brokerSnapshot,
  brokerSummary,
  checkCapability,
  emptyBrokerState,
  grantCapability,
  grantedCapabilities,
  pendingCapabilities,
  restoreBrokerState,
  revokeCapability,
  type BrokerSummary,
} from "./broker";
import {
  RegistryState,
  allAdapters,
  adaptersByCapability,
  configureAdapter,
  disableAdapter,
  enableAdapter,
  emptyRegistryState,
  installAdapter,
  manifestOf,
  registrySnapshot,
  registrySummaries,
  requestedCapabilities,
  restoreRegistryState,
  summaryOf,
  uninstallAdapter,
  type InstallOptions,
} from "./registry";
import {
  RuntimeState,
  emptyRuntimeState,
  invokeByCommand,
  missingHandlers,
  registerExampleHandlers,
  registeredHandlers,
} from "./protocol";
import {
  AuditLogState,
  appendAuditMany,
  auditDigest,
  auditLines,
  auditSnapshot,
  emptyAuditLog,
  restoreAuditLog,
  summarizeAudit,
} from "./audit";
import { demoManifests } from "./demo";

export const ROUTE_LIST = "integrations.list";
export const ROUTE_GET = "integrations.get";
export const ROUTE_INSTALL = "integrations.install";
export const ROUTE_UNINSTALL = "integrations.uninstall";
export const ROUTE_ENABLE = "integrations.enable";
export const ROUTE_DISABLE = "integrations.disable";
export const ROUTE_CONFIGURE = "integrations.configure";
export const ROUTE_CONSENT = "integrations.consent";
export const ROUTE_GRANT = "integrations.grant";
export const ROUTE_REVOKE = "integrations.revoke";
export const ROUTE_INVOKE = "integrations.invoke";
export const ROUTE_AUDIT = "integrations.audit";
export const ROUTE_HEALTH = "integrations.health";
export const ROUTE_VALIDATE = "integrations.validate";
export const ROUTE_SNAPSHOT = "integrations.snapshot";

export const INTEGRATION_ROUTES: readonly string[] = [
  ROUTE_AUDIT,
  ROUTE_CONFIGURE,
  ROUTE_CONSENT,
  ROUTE_DISABLE,
  ROUTE_ENABLE,
  ROUTE_GET,
  ROUTE_GRANT,
  ROUTE_HEALTH,
  ROUTE_INSTALL,
  ROUTE_INVOKE,
  ROUTE_LIST,
  ROUTE_REVOKE,
  ROUTE_SNAPSHOT,
  ROUTE_UNINSTALL,
  ROUTE_VALIDATE,
];

export interface IntegrationsRequest {
  route: string;
  payload: Record<string, unknown>;
  requestId: string;
}

export type IntegrationsReply = ApiEnvelope<unknown> | ApiFailure;

export type Transport = (request: IntegrationsRequest) => IntegrationsReply;

export class IntegrationsClientError extends Error {
  readonly code: string;
  readonly details: Record<string, unknown>;

  constructor(
    code: string,
    message: string,
    details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "IntegrationsClientError";
    this.code = code;
    this.details = details;
  }
}

function isFailure(value: IntegrationsReply): value is ApiFailure {
  return "error" in value;
}

export interface LocalServiceOptions {
  seed?: boolean;
}

export class LocalIntegrationsService {
  registry: RegistryState = emptyRegistryState();
  broker: BrokerState = emptyBrokerState();
  runtime: RuntimeState = emptyRuntimeState();
  audit: AuditLogState = emptyAuditLog();
  secrets: Record<string, Record<string, string>> = {};
  private counter = 0;

  constructor(options: LocalServiceOptions = {}) {
    if (options.seed !== false) {
      this.seed();
    }
  }

  seed(): void {
    for (const manifest of demoManifests()) {
      const installed = installAdapter(this.registry, manifest);
      this.registry = installed.state;
    }
    this.runtime = registerExampleHandlers(this.runtime, this.registry);
    this.audit = appendAuditMany(
      this.audit,
      demoManifests().map((manifest) => ({
        action: "install" as const,
        outcome: "ok" as const,
        adapterId: manifest.id,
      })),
    );
  }

  nextRequestId(): string {
    this.counter += 1;
    return `ireq-${String(this.counter).padStart(6, "0")}`;
  }

  handle(request: IntegrationsRequest): IntegrationsReply {
    try {
      const data = this.dispatch(request.route, request.payload);
      return makeEnvelope(data, {
        requestId: request.requestId,
        version: API_VERSION,
        total: Array.isArray(data) ? data.length : 1,
      });
    } catch (error) {
      const code =
        error instanceof Error && "code" in error
          ? String((error as { code: unknown }).code)
          : "invalid_request";
      const message = error instanceof Error ? error.message : String(error);
      const details =
        error instanceof Error && "details" in error
          ? ((error as { details: Record<string, unknown> }).details ?? {})
          : {};
      return makeApiFailure(code, message, details);
    }
  }

  dispatch(route: string, payload: Record<string, unknown>): unknown {
    switch (route) {
      case ROUTE_LIST: {
        const enabled = payload.enabled;
        const capability = payload.capability;
        let entries = allAdapters(this.registry);
        if (typeof enabled === "boolean") {
          entries = entries.filter((entry) => entry.enabled === enabled);
        }
        if (capability !== undefined) {
          entries = adaptersByCapability(
            this.registry,
            parseCapability(capability),
          );
        }
        return entries.map((entry) => summaryOf(entry));
      }
      case ROUTE_GET: {
        const adapterId = requireText(payload, "adapter_id");
        const manifest = manifestOf(this.registry, adapterId);
        const installation = this.registry.adapters[adapterId];
        if (manifest === null || installation === undefined) {
          throw codedError("unknown_adapter", `Unknown adapter: ${adapterId}`);
        }
        return {
          installation,
          capabilities: brokerSummary(
            this.broker,
            adapterId,
            manifest.capabilities,
          ),
          handlers: manifest.commands
            .filter(
              (command) =>
                this.runtime.handlers[`${adapterId}:${command.id}`] !==
                undefined,
            )
            .map((command) => command.id),
        };
      }
      case ROUTE_INSTALL: {
        const manifest = payload.manifest;
        const installed = this.installFromWire(manifest, payload);
        return { installation: installed };
      }
      case ROUTE_UNINSTALL: {
        const adapterId = requireText(payload, "adapter_id");
        const result = uninstallAdapter(this.registry, adapterId);
        if (!result.removed) {
          throw codedError("unknown_adapter", `Unknown adapter: ${adapterId}`);
        }
        this.registry = result.state;
        const revoked = revokeAllLocal(this.broker, adapterId);
        this.broker = revoked.state;
        delete this.secrets[adapterId];
        this.audit = appendAuditMany(this.audit, [
          { action: "uninstall", outcome: "info", adapterId },
        ]);
        return { adapter_id: adapterId, deleted: true };
      }
      case ROUTE_ENABLE:
      case ROUTE_DISABLE: {
        const adapterId = requireText(payload, "adapter_id");
        this.registry =
          route === ROUTE_ENABLE
            ? enableAdapter(this.registry, adapterId)
            : disableAdapter(this.registry, adapterId);
        this.audit = appendAuditMany(this.audit, [
          {
            action: route === ROUTE_ENABLE ? "enable" : "disable",
            outcome: "info",
            adapterId,
          },
        ]);
        return { installation: this.registry.adapters[adapterId] };
      }
      case ROUTE_CONFIGURE: {
        const adapterId = requireText(payload, "adapter_id");
        const config = asRecord(payload.config);
        const secrets = asStringRecord(payload.secrets);
        this.registry = configureAdapter(
          this.registry,
          adapterId,
          config,
          secrets,
        );
        this.secrets[adapterId] = {
          ...(this.secrets[adapterId] ?? {}),
          ...secrets,
        };
        this.audit = appendAuditMany(this.audit, [
          {
            action: "configure",
            outcome: "info",
            adapterId,
            fields: { keys: Object.keys(config).sort() },
          },
        ]);
        return { installation: this.registry.adapters[adapterId] };
      }
      case ROUTE_CONSENT: {
        const adapterId = requireText(payload, "adapter_id");
        const capabilities = asStringArray(payload.capabilities);
        const declared = requestedCapabilities(this.registry, adapterId);
        if (declared === null) {
          throw codedError("unknown_adapter", `Unknown adapter: ${adapterId}`);
        }
        const outcome = applyConsent(
          this.broker,
          adapterId,
          capabilities,
          declared,
          parseConsentDecision(payload.decision ?? ConsentDecision.GRANTED),
          typeof payload.reason === "string" ? payload.reason : "",
        );
        this.broker = outcome.state;
        this.audit = appendAuditMany(this.audit, [
          {
            action:
              outcome.record.decision === ConsentDecision.GRANTED
                ? "consent_granted"
                : "consent_denied",
            outcome:
              outcome.record.decision === ConsentDecision.GRANTED
                ? "ok"
                : "denied",
            adapterId,
            fields: { consent_id: outcome.record.consentId },
          },
        ]);
        return {
          consent: outcome.record,
          grants: outcome.grants,
          capabilities: brokerSummary(this.broker, adapterId, declared),
        };
      }
      case ROUTE_GRANT: {
        const adapterId = requireText(payload, "adapter_id");
        const capability = parseCapability(payload.capability);
        const declared = requestedCapabilities(this.registry, adapterId);
        if (declared === null) {
          throw codedError("unknown_adapter", `Unknown adapter: ${adapterId}`);
        }
        const granted = grantCapability(
          this.broker,
          adapterId,
          capability,
          declared,
          typeof payload.consent_id === "string" ? payload.consent_id : "",
        );
        this.broker = granted.state;
        this.audit = appendAuditMany(this.audit, [
          {
            action: "grant",
            outcome: "ok",
            adapterId,
            fields: { capability, revision: granted.grant.revision },
          },
        ]);
        return {
          grant: granted.grant,
          capabilities: brokerSummary(this.broker, adapterId, declared),
        };
      }
      case ROUTE_REVOKE: {
        const adapterId = requireText(payload, "adapter_id");
        const capability = parseCapability(payload.capability);
        const outcome = revokeCapability(
          this.broker,
          adapterId,
          capability,
          typeof payload.reason === "string" ? payload.reason : "",
        );
        this.broker = outcome.state;
        if (outcome.revoked !== null) {
          this.audit = appendAuditMany(this.audit, [
            {
              action: "revoke",
              outcome: "info",
              adapterId,
              fields: { capability },
            },
          ]);
        }
        const declared = requestedCapabilities(this.registry, adapterId) ?? [];
        return {
          adapter_id: adapterId,
          capability,
          revoked: outcome.revoked !== null,
          capabilities: brokerSummary(this.broker, adapterId, declared),
        };
      }
      case ROUTE_INVOKE: {
        const adapterId = requireText(payload, "adapter_id");
        const commandId = requireText(payload, "command_id");
        const invocationPayload = asRecord(payload.payload);
        const config = asRecord(payload.config);
        const outcome = invokeByCommand(
          this.runtime,
          this.registry,
          this.broker,
          adapterId,
          commandId,
          invocationPayload,
          { secrets: this.secrets[adapterId] ?? {}, config },
        );
        this.runtime = outcome.runtime;
        this.audit = appendAuditMany(this.audit, outcome.audit);
        return {
          response: outcome.response,
          line: `${outcome.response.requestId} ${outcome.response.status}`,
        };
      }
      case ROUTE_AUDIT: {
        const adapterId = payload.adapter_id;
        const limit =
          typeof payload.limit === "number" && payload.limit > 0
            ? Math.floor(payload.limit)
            : 50;
        const lines = auditLines(
          this.audit,
          typeof adapterId === "string" && adapterId.length > 0
            ? adapterId
            : undefined,
        );
        return lines.slice(-limit);
      }
      case ROUTE_HEALTH: {
        const issues = this.validateIssues();
        return {
          status: issues.length === 0 ? "ok" : "degraded",
          protocol: "1.0.0",
          counts: {
            adapters: Object.keys(this.registry.adapters).length,
            consents: this.broker.consents.length,
            grants: Object.values(this.broker.grants).filter(
              (entry) => entry.granted,
            ).length,
            audit: this.audit.entries.length,
          },
          missing_handlers: missingHandlers(this.runtime, this.registry),
          digest: auditDigest(this.audit),
          issues,
        };
      }
      case ROUTE_VALIDATE:
        return {
          ok: this.validateIssues().length === 0,
          issues: this.validateIssues(),
        };
      case ROUTE_SNAPSHOT:
        return this.snapshot();
      default:
        throw codedError("unknown_route", `Unknown route: ${route}`);
    }
  }

  private installFromWire(
    raw: unknown,
    payload: Record<string, unknown>,
  ): unknown {
    const manifest = raw as Parameters<typeof installAdapter>[1];
    if (typeof manifest !== "object" || manifest === null) {
      throw codedError("invalid_manifest", "manifest must be an object");
    }
    const options: InstallOptions = {
      config: asRecord(payload.config),
      secrets: asStringRecord(payload.secrets),
    };
    const installed = installAdapter(this.registry, manifest, options);
    this.registry = installed.state;
    this.runtime = registerExampleHandlers(this.runtime, this.registry);
    this.audit = appendAuditMany(this.audit, [
      {
        action: "install",
        outcome: "ok",
        adapterId: manifest.id,
        fields: { version: manifest.version },
      },
    ]);
    return installed.installation;
  }

  validateIssues(): ValidationIssue[] {
    const issues: ValidationIssue[] = [];
    for (const adapterId of Object.keys(this.registry.adapters).sort()) {
      const installation = this.registry.adapters[adapterId];
      const declared = installation.manifest.capabilities;
      for (const capability of declared) {
        const decision = checkCapability(this.broker, adapterId, capability);
        if (!decision.allowed && decision.reason !== "No active grant") {
          issues.push({
            code: "capability_state",
            message: decision.reason,
            path: `adapters.${adapterId}.${capability}`,
          });
        }
      }
    }
    for (const entry of missingHandlers(this.runtime, this.registry)) {
      issues.push({
        code: "warning",
        message: `No handler registered: ${entry}`,
        path: "handlers",
      });
    }
    return issues;
  }

  snapshot(): Record<string, unknown> {
    return {
      version: "1",
      registry: registrySnapshot(this.registry),
      broker: brokerSnapshot(this.broker),
      audit: auditSnapshot(this.audit),
      handlers: registeredHandlers(this.runtime),
      handoff_sequence: this.runtime.handoffSequence,
      checksum: stableChecksum({
        registry: registrySnapshot(this.registry),
        broker: brokerSnapshot(this.broker),
        audit: auditSnapshot(this.audit),
      }),
    };
  }

  restore(snapshot: Record<string, unknown>): void {
    this.registry = restoreRegistryState(snapshot.registry);
    this.broker = restoreBrokerState(snapshot.broker);
    this.audit = restoreAuditLog(snapshot.audit);
    this.runtime = {
      ...emptyRuntimeState(),
      handoffSequence: Number(snapshot.handoff_sequence ?? 0),
    };
    this.runtime = registerExampleHandlers(this.runtime, this.registry);
  }

  summaries(): ReturnType<typeof registrySummaries> {
    return registrySummaries(this.registry);
  }

  brokerSummaryFor(adapterId: string): BrokerSummary | null {
    const manifest = manifestOf(this.registry, adapterId);
    if (manifest === null) return null;
    return brokerSummary(this.broker, adapterId, manifest.capabilities);
  }

  grantedFor(adapterId: string): AdapterCapability[] {
    return grantedCapabilities(this.broker, adapterId);
  }

  pendingFor(adapterId: string): AdapterCapability[] {
    const manifest = manifestOf(this.registry, adapterId);
    if (manifest === null) return [];
    return pendingCapabilities(this.broker, adapterId, manifest.capabilities);
  }

  decisionFor(
    adapterId: string,
    capability: AdapterCapability,
  ): CapabilityDecision {
    return checkCapability(this.broker, adapterId, capability);
  }

  auditSummary(): string {
    return summarizeAudit(this.audit);
  }

  lastResponse(): HandoffResponse | null {
    return null;
  }

  entries(): AuditEntry[] {
    return [...this.audit.entries];
  }

  consentRecords(): ConsentRecord[] {
    return [...this.broker.consents];
  }

  grantRecords(): GrantRecord[] {
    return Object.values(this.broker.grants).sort(
      (left, right) => left.sequence - right.sequence,
    );
  }
}

function revokeAllLocal(
  state: BrokerState,
  adapterId: string,
): { state: BrokerState; revoked: AdapterCapability[] } {
  let next = state;
  const revoked: AdapterCapability[] = [];
  for (const entry of Object.values(state.grants)) {
    if (entry.adapterId !== adapterId || !entry.granted) continue;
    const result = revokeCapability(next, adapterId, entry.capability);
    next = result.state;
    if (result.revoked !== null) revoked.push(entry.capability);
  }
  return { state: next, revoked };
}

function codedError(code: string, message: string): Error {
  const error = new Error(message) as Error & {
    code: string;
    details: Record<string, unknown>;
  };
  error.code = code;
  error.details = {};
  return error;
}

function requireText(payload: Record<string, unknown>, key: string): string {
  const value = payload[key];
  if (typeof value !== "string" || value.trim().length === 0) {
    throw codedError("invalid_request", `${key} must be a non-empty string`);
  }
  return value.trim();
}

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? { ...(value as Record<string, unknown>) }
    : {};
}

function asStringRecord(value: unknown): Record<string, string> {
  const record = asRecord(value);
  const result: Record<string, string> = {};
  for (const [key, entry] of Object.entries(record)) {
    if (typeof entry === "string" && entry.length > 0) result[key] = entry;
  }
  return result;
}

function asStringArray(value: unknown): string[] {
  return Array.isArray(value) ? value.map((entry) => String(entry)) : [];
}

export class IntegrationsClient {
  private readonly transport: Transport;
  private readonly base: LocalIntegrationsService;
  private counter = 0;

  constructor(
    options: { transport?: Transport; service?: LocalIntegrationsService } = {},
  ) {
    this.base = options.service ?? new LocalIntegrationsService();
    this.transport =
      options.transport ?? ((request) => this.base.handle(request));
  }

  request<T>(
    route: string,
    payload: Record<string, unknown> = {},
  ): ApiEnvelope<T> {
    this.counter += 1;
    const reply = this.transport({
      route,
      payload,
      requestId: `ireq-${String(this.counter).padStart(6, "0")}`,
    });
    if (isFailure(reply)) {
      throw new IntegrationsClientError(
        reply.error.code,
        reply.error.message,
        reply.error.details,
      );
    }
    return reply as ApiEnvelope<T>;
  }

  listAdapters(): ReturnType<typeof registrySummaries> {
    return this.request<ReturnType<typeof registrySummaries>>(ROUTE_LIST).data;
  }

  getAdapter(adapterId: string): Record<string, unknown> {
    return this.request(ROUTE_GET, { adapter_id: adapterId }).data as Record<
      string,
      unknown
    >;
  }

  install(
    manifest: Parameters<typeof installAdapter>[1],
    options: InstallOptions = {},
  ): Record<string, unknown> {
    return this.request(ROUTE_INSTALL, {
      manifest,
      config: options.config ?? {},
      secrets: options.secrets ?? {},
    }).data as Record<string, unknown>;
  }

  uninstall(adapterId: string): Record<string, unknown> {
    return this.request(ROUTE_UNINSTALL, { adapter_id: adapterId })
      .data as Record<string, unknown>;
  }

  enable(adapterId: string): Record<string, unknown> {
    return this.request(ROUTE_ENABLE, { adapter_id: adapterId }).data as Record<
      string,
      unknown
    >;
  }

  disable(adapterId: string): Record<string, unknown> {
    return this.request(ROUTE_DISABLE, { adapter_id: adapterId })
      .data as Record<string, unknown>;
  }

  configure(
    adapterId: string,
    config: Record<string, unknown>,
    secrets: Record<string, string> = {},
  ): Record<string, unknown> {
    return this.request(ROUTE_CONFIGURE, {
      adapter_id: adapterId,
      config,
      secrets,
    }).data as Record<string, unknown>;
  }

  consent(
    adapterId: string,
    capabilities: AdapterCapability[],
    decision: ConsentDecision = ConsentDecision.GRANTED,
    reason = "",
  ): Record<string, unknown> {
    return this.request(ROUTE_CONSENT, {
      adapter_id: adapterId,
      capabilities,
      decision,
      reason,
    }).data as Record<string, unknown>;
  }

  grant(
    adapterId: string,
    capability: AdapterCapability,
    consentId = "",
  ): Record<string, unknown> {
    return this.request(ROUTE_GRANT, {
      adapter_id: adapterId,
      capability,
      consent_id: consentId,
    }).data as Record<string, unknown>;
  }

  revoke(
    adapterId: string,
    capability: AdapterCapability,
    reason = "",
  ): Record<string, unknown> {
    return this.request(ROUTE_REVOKE, {
      adapter_id: adapterId,
      capability,
      reason,
    }).data as Record<string, unknown>;
  }

  invoke(
    adapterId: string,
    commandId: string,
    payload: Record<string, unknown> = {},
    config: Record<string, unknown> = {},
  ): HandoffResponse {
    const data = this.request(ROUTE_INVOKE, {
      adapter_id: adapterId,
      command_id: commandId,
      payload,
      config,
    }).data as { response: HandoffResponse };
    return data.response;
  }

  audit(adapterId = "", limit = 50): string[] {
    return this.request<string[]>(ROUTE_AUDIT, { adapter_id: adapterId, limit })
      .data;
  }

  health(): Record<string, unknown> {
    return this.request(ROUTE_HEALTH).data as Record<string, unknown>;
  }

  validate(): Record<string, unknown> {
    return this.request(ROUTE_VALIDATE).data as Record<string, unknown>;
  }

  snapshot(): Record<string, unknown> {
    return this.request(ROUTE_SNAPSHOT).data as Record<string, unknown>;
  }

  summaries(): ReturnType<typeof registrySummaries> {
    const installationEntries = this.base.summaries();
    return installationEntries;
  }

  brokerSummaryFor(adapterId: string): BrokerSummary | null {
    return this.base.brokerSummaryFor(adapterId);
  }

  grantedFor(adapterId: string): AdapterCapability[] {
    return this.base.grantedFor(adapterId);
  }

  pendingFor(adapterId: string): AdapterCapability[] {
    return this.base.pendingFor(adapterId);
  }

  requestCount(): number {
    return this.counter;
  }
}

export function createIntegrationsClient(
  options: { service?: LocalIntegrationsService; transport?: Transport } = {},
): IntegrationsClient {
  return new IntegrationsClient(options);
}

export function describeClientError(error: IntegrationsClientError): string {
  return `${error.code}: ${error.message}`;
}
