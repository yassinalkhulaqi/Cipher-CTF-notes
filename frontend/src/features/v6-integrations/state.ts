import { create } from "zustand";

import {
  AdapterCapability,
  AdapterInstallation,
  AdapterManifest,
  ConsentDecision,
  HandoffResponse,
  parseCapability,
  sortCapabilities,
} from "./types";
import {
  BrokerState,
  applyConsent,
  brokerSummary,
  emptyBrokerState,
  grantedCapabilities,
  pendingCapabilities,
  revokeAll,
  revokeCapability,
  type BrokerSummary,
} from "./broker";
import {
  RegistryState,
  configureAdapter,
  disableAdapter,
  enableAdapter,
  emptyRegistryState,
  installAdapter,
  registrySummaries,
  uninstallAdapter,
  type InstallOptions,
} from "./registry";
import {
  InvokeOutcome,
  RuntimeState,
  emptyRuntimeState,
  invokeByCommand,
  registerExampleHandlers,
} from "./protocol";
import {
  AuditLogState,
  appendAuditMany,
  auditDigest,
  emptyAuditLog,
  summarizeAudit,
} from "./audit";
import { demoManifests } from "./demo";

export interface ConsentPrompt {
  adapterId: string;
  capabilities: AdapterCapability[];
  reason: string;
}

export interface StatusMessage {
  text: string;
  tone: "info" | "success" | "warning" | "error";
  sequence: number;
}

export interface IntegrationsState {
  registry: RegistryState;
  broker: BrokerState;
  runtime: RuntimeState;
  audit: AuditLogState;
  secrets: Record<string, Record<string, string>>;
  selectedId: string | null;
  consentPrompt: ConsentPrompt | null;
  lastResponse: HandoffResponse | null;
  status: StatusMessage;
  statusSequence: number;
  installDemoAdapters: () => void;
  selectAdapter: (adapterId: string | null) => void;
  install: (manifest: AdapterManifest, options?: InstallOptions) => boolean;
  uninstall: (adapterId: string) => boolean;
  toggleAdapter: (adapterId: string) => void;
  configure: (
    adapterId: string,
    values: Record<string, unknown>,
    secrets?: Record<string, string>,
  ) => boolean;
  openConsent: (adapterId: string, capabilities?: AdapterCapability[]) => void;
  closeConsent: () => void;
  resolveConsent: (
    decision: ConsentDecision,
    capabilities?: AdapterCapability[],
  ) => void;
  revoke: (adapterId: string, capability: AdapterCapability) => void;
  invoke: (
    adapterId: string,
    commandId: string,
    payload?: Record<string, unknown>,
  ) => HandoffResponse | null;
  summaries: () => ReturnType<typeof registrySummaries>;
  selected: () => AdapterInstallation | null;
  brokerSummaryFor: (adapterId: string) => BrokerSummary | null;
  grantedFor: (adapterId: string) => AdapterCapability[];
  pendingFor: (adapterId: string) => AdapterCapability[];
  auditSummary: () => string;
  auditChecksum: () => string;
  reset: () => void;
}

function initialStatus(): StatusMessage {
  return { text: "Ready", tone: "info", sequence: 0 };
}

export const useIntegrationsStore = create<IntegrationsState>()((set, get) => ({
  registry: emptyRegistryState(),
  broker: emptyBrokerState(),
  runtime: emptyRuntimeState(),
  audit: emptyAuditLog(),
  secrets: {},
  selectedId: null,
  consentPrompt: null,
  lastResponse: null,
  status: initialStatus(),
  statusSequence: 0,

  installDemoAdapters: () => {
    let registry = get().registry;
    let runtime = get().runtime;
    const manifests = demoManifests();
    for (const manifest of manifests) {
      if (registry.adapters[manifest.id] !== undefined) continue;
      const installed = installAdapter(registry, manifest);
      registry = installed.state;
    }
    runtime = registerExampleHandlers(runtime, registry);
    const audit = appendAuditMany(
      get().audit,
      manifests.map((manifest) => ({
        action: "install" as const,
        outcome: "ok" as const,
        adapterId: manifest.id,
        fields: { version: manifest.version },
      })),
    );
    set((state) => ({
      registry,
      runtime,
      audit,
      selectedId: state.selectedId ?? manifests[0]?.id ?? null,
      status: {
        text: "Demo adapters installed",
        tone: "success",
        sequence: state.statusSequence + 1,
      },
      statusSequence: state.statusSequence + 1,
    }));
  },

  selectAdapter: (adapterId) => set({ selectedId: adapterId }),

  install: (manifest, options = {}) => {
    try {
      const installed = installAdapter(get().registry, manifest, options);
      const runtime = registerExampleHandlers(get().runtime, installed.state);
      const audit = appendAuditMany(get().audit, [
        {
          action: "install",
          outcome: "ok",
          adapterId: manifest.id,
          fields: {
            version: manifest.version,
            enabled: installed.installation.enabled,
          },
        },
      ]);
      set((state) => ({
        registry: installed.state,
        runtime,
        audit,
        selectedId: manifest.id,
        status: {
          text: `Installed ${manifest.name}`,
          tone: "success",
          sequence: state.statusSequence + 1,
        },
        statusSequence: state.statusSequence + 1,
      }));
      return true;
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      set((state) => ({
        status: {
          text: message,
          tone: "error",
          sequence: state.statusSequence + 1,
        },
        statusSequence: state.statusSequence + 1,
      }));
      return false;
    }
  },

  uninstall: (adapterId) => {
    const broker = revokeAll(
      get().broker,
      adapterId,
      "adapter uninstalled",
    ).state;
    const removed = uninstallAdapter(get().registry, adapterId);
    if (!removed.removed) return false;
    const secrets = { ...get().secrets };
    delete secrets[adapterId];
    const audit = appendAuditMany(get().audit, [
      { action: "uninstall", outcome: "info", adapterId },
    ]);
    set((state) => ({
      registry: removed.state,
      broker,
      secrets,
      audit,
      selectedId: state.selectedId === adapterId ? null : state.selectedId,
      status: {
        text: `Uninstalled ${adapterId}`,
        tone: "info",
        sequence: state.statusSequence + 1,
      },
      statusSequence: state.statusSequence + 1,
    }));
    return true;
  },

  toggleAdapter: (adapterId) => {
    const installation = get().registry.adapters[adapterId];
    if (installation === undefined) return;
    const registry = installation.enabled
      ? disableAdapter(get().registry, adapterId)
      : enableAdapter(get().registry, adapterId);
    const enabled = !installation.enabled;
    const audit = appendAuditMany(get().audit, [
      {
        action: enabled ? "enable" : "disable",
        outcome: "info",
        adapterId,
        fields: { revision: registry.adapters[adapterId].revision },
      },
    ]);
    set((state) => ({
      registry,
      audit,
      status: {
        text: `${adapterId} ${enabled ? "enabled" : "disabled"}`,
        tone: "info",
        sequence: state.statusSequence + 1,
      },
      statusSequence: state.statusSequence + 1,
    }));
  },

  configure: (adapterId, values, secrets = {}) => {
    try {
      const registry = configureAdapter(
        get().registry,
        adapterId,
        values,
        secrets,
      );
      const stored = { ...get().secrets };
      stored[adapterId] = { ...(stored[adapterId] ?? {}), ...secrets };
      const audit = appendAuditMany(get().audit, [
        {
          action: "configure",
          outcome: "info",
          adapterId,
          fields: { keys: Object.keys(values).sort() },
        },
      ]);
      set((state) => ({
        registry,
        secrets: stored,
        audit,
        status: {
          text: `Configured ${adapterId}`,
          tone: "success",
          sequence: state.statusSequence + 1,
        },
        statusSequence: state.statusSequence + 1,
      }));
      return true;
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      set((state) => ({
        status: {
          text: message,
          tone: "error",
          sequence: state.statusSequence + 1,
        },
        statusSequence: state.statusSequence + 1,
      }));
      return false;
    }
  },

  openConsent: (adapterId, capabilities) => {
    const installation = get().registry.adapters[adapterId];
    if (installation === undefined) return;
    const requested =
      capabilities ?? sortCapabilities(installation.manifest.capabilities);
    set({
      consentPrompt: {
        adapterId,
        capabilities: requested,
        reason: "Adapter requests local capabilities",
      },
    });
  },

  closeConsent: () => set({ consentPrompt: null }),

  resolveConsent: (decision, capabilities) => {
    const prompt = get().consentPrompt;
    if (prompt === null) return;
    const installation = get().registry.adapters[prompt.adapterId];
    if (installation === undefined) {
      set({ consentPrompt: null });
      return;
    }
    const covered = capabilities ?? prompt.capabilities;
    const outcome = applyConsent(
      get().broker,
      prompt.adapterId,
      covered.length > 0 ? covered : prompt.capabilities,
      installation.manifest.capabilities,
      decision,
      prompt.reason,
    );
    const audit = appendAuditMany(get().audit, [
      {
        action:
          decision === ConsentDecision.GRANTED
            ? "consent_granted"
            : decision === ConsentDecision.DENIED
              ? "consent_denied"
              : "consent_revoked",
        outcome: decision === ConsentDecision.GRANTED ? "ok" : "denied",
        adapterId: prompt.adapterId,
        fields: {
          consent_id: outcome.record.consentId,
          capabilities: [...outcome.record.capabilities],
        },
      },
      ...outcome.grants.map((grant) => ({
        action: "grant" as const,
        outcome: "ok" as const,
        adapterId: grant.adapterId,
        fields: { capability: grant.capability, revision: grant.revision },
      })),
    ]);
    set((state) => ({
      broker: outcome.state,
      audit,
      consentPrompt: null,
      status: {
        text: `${decision} consent for ${prompt.adapterId}`,
        tone: decision === ConsentDecision.GRANTED ? "success" : "warning",
        sequence: state.statusSequence + 1,
      },
      statusSequence: state.statusSequence + 1,
    }));
  },

  revoke: (adapterId, capability) => {
    const outcome = revokeCapability(
      get().broker,
      adapterId,
      capability,
      "revoked from UI",
    );
    if (outcome.revoked === null) return;
    const audit = appendAuditMany(get().audit, [
      {
        action: "revoke",
        outcome: "info",
        adapterId,
        fields: { capability },
      },
    ]);
    set((state) => ({
      broker: outcome.state,
      audit,
      status: {
        text: `Revoked ${capability} from ${adapterId}`,
        tone: "warning",
        sequence: state.statusSequence + 1,
      },
      statusSequence: state.statusSequence + 1,
    }));
  },

  invoke: (adapterId, commandId, payload = {}) => {
    const installation = get().registry.adapters[adapterId];
    if (installation === undefined) return null;
    const secrets = get().secrets[adapterId] ?? {};
    let result: InvokeOutcome;
    try {
      result = invokeByCommand(
        get().runtime,
        get().registry,
        get().broker,
        adapterId,
        commandId,
        payload,
        { secrets },
      );
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      set((state) => ({
        status: {
          text: message,
          tone: "error",
          sequence: state.statusSequence + 1,
        },
        statusSequence: state.statusSequence + 1,
      }));
      return null;
    }
    const audit = appendAuditMany(get().audit, result.audit);
    set((state) => ({
      runtime: result.runtime,
      audit,
      lastResponse: result.response,
      status: {
        text: `${commandId}: ${result.response.status}`,
        tone: result.response.status === "ok" ? "success" : "warning",
        sequence: state.statusSequence + 1,
      },
      statusSequence: state.statusSequence + 1,
    }));
    return result.response;
  },

  summaries: () => registrySummaries(get().registry),

  selected: () => {
    const id = get().selectedId;
    return id === null ? null : (get().registry.adapters[id] ?? null);
  },

  brokerSummaryFor: (adapterId) => {
    const installation = get().registry.adapters[adapterId];
    if (installation === undefined) return null;
    return brokerSummary(
      get().broker,
      adapterId,
      installation.manifest.capabilities,
    );
  },

  grantedFor: (adapterId) => grantedCapabilities(get().broker, adapterId),

  pendingFor: (adapterId) => {
    const installation = get().registry.adapters[adapterId];
    if (installation === undefined) return [];
    return pendingCapabilities(
      get().broker,
      adapterId,
      installation.manifest.capabilities,
    );
  },

  auditSummary: () => summarizeAudit(get().audit),

  auditChecksum: () => auditDigest(get().audit),

  reset: () =>
    set({
      registry: emptyRegistryState(),
      broker: emptyBrokerState(),
      runtime: emptyRuntimeState(),
      audit: emptyAuditLog(),
      secrets: {},
      selectedId: null,
      consentPrompt: null,
      lastResponse: null,
      status: initialStatus(),
      statusSequence: 0,
    }),
}));

export function capabilityRequiresConsent(
  capability: AdapterCapability,
): boolean {
  const parsed = parseCapability(capability);
  return (
    parsed === AdapterCapability.WRITE || parsed === AdapterCapability.IMPORT
  );
}
