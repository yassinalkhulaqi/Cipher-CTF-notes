import {
  AdapterCapability,
  AdapterInstallation,
  AdapterManifest,
  AdapterSummary,
  parseCapability,
  sortCapabilities,
} from "./types";
import {
  defaultConfig,
  manifestCapabilities,
  resolveConfig,
  splitSecrets,
  validateConfigValues,
} from "./manifest";

export interface RegistryState {
  adapters: Record<string, AdapterInstallation>;
  sequence: number;
}

export class RegistryError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(message);
    this.name = "RegistryError";
    this.code = code;
  }
}

export function emptyRegistryState(): RegistryState {
  return { adapters: {}, sequence: 0 };
}

export function adapterById(
  state: RegistryState,
  adapterId: string,
): AdapterInstallation | null {
  return state.adapters[adapterId] ?? null;
}

export function requireAdapter(
  state: RegistryState,
  adapterId: string,
): AdapterInstallation {
  const installation = adapterById(state, adapterId);
  if (installation === null) {
    throw new RegistryError("unknown_adapter", `Unknown adapter: ${adapterId}`);
  }
  return installation;
}

export function allAdapters(state: RegistryState): AdapterInstallation[] {
  return Object.keys(state.adapters)
    .sort()
    .map((key) => state.adapters[key]);
}

export function enabledAdapters(state: RegistryState): AdapterInstallation[] {
  return allAdapters(state).filter((entry) => entry.enabled);
}

export function adaptersByCapability(
  state: RegistryState,
  capability: AdapterCapability | string,
): AdapterInstallation[] {
  const parsed = parseCapability(capability);
  return allAdapters(state).filter((entry) =>
    entry.manifest.capabilities.includes(parsed),
  );
}

export function revisionOf(state: RegistryState, adapterId: string): number {
  return requireAdapter(state, adapterId).revision;
}

export function manifestOf(
  state: RegistryState,
  adapterId: string,
): AdapterManifest | null {
  return adapterById(state, adapterId)?.manifest ?? null;
}

export function requestedCapabilities(
  state: RegistryState,
  adapterId: string,
): AdapterCapability[] | null {
  const manifest = manifestOf(state, adapterId);
  return manifest === null ? null : manifestCapabilities(manifest);
}

export interface InstallOptions {
  config?: Record<string, unknown>;
  secrets?: Record<string, string>;
  enabled?: boolean;
}

export function installAdapter(
  state: RegistryState,
  manifest: AdapterManifest,
  options: InstallOptions = {},
): { state: RegistryState; installation: AdapterInstallation } {
  if (state.adapters[manifest.id] !== undefined) {
    throw new RegistryError(
      "duplicate_adapter",
      `Adapter already installed: ${manifest.id}`,
    );
  }
  const values = { ...(options.config ?? {}), ...(options.secrets ?? {}) };
  const { publicValues, secrets } = splitSecrets(values, manifest.configFields);
  const issues = validateConfigValues(publicValues, manifest.configFields);
  for (const name of Object.keys(options.secrets ?? {})) {
    if (!manifest.configFields.some((entry) => entry.name === name)) {
      issues.push({
        code: "unknown_field",
        message: `Unknown config field: ${name}`,
        path: `config.${name}`,
      });
    }
  }
  for (const entry of manifest.configFields) {
    if (
      entry.required &&
      (entry.secret || entry.fieldType === "secret") &&
      secrets[entry.name] === undefined
    ) {
      issues.push({
        code: "missing_field",
        message: `Missing secret config value: ${entry.name}`,
        path: `config.${entry.name}`,
      });
    }
  }
  if (issues.length > 0) {
    throw new RegistryError("invalid_config", issues[0].message);
  }
  const sequence = state.sequence + 1;
  const installation: AdapterInstallation = {
    adapterId: manifest.id,
    manifest,
    enabled: options.enabled ?? true,
    revision: 1,
    installedSequence: sequence,
    config: publicValues,
    secretRefs: Object.keys(secrets).sort(),
  };
  return {
    state: {
      adapters: { ...state.adapters, [manifest.id]: installation },
      sequence,
    },
    installation,
  };
}

export function uninstallAdapter(
  state: RegistryState,
  adapterId: string,
): { state: RegistryState; removed: boolean } {
  if (state.adapters[adapterId] === undefined) {
    return { state, removed: false };
  }
  const adapters = { ...state.adapters };
  delete adapters[adapterId];
  return { state: { ...state, adapters }, removed: true };
}

export function setAdapterEnabled(
  state: RegistryState,
  adapterId: string,
  enabled: boolean,
): RegistryState {
  const installation = requireAdapter(state, adapterId);
  if (installation.enabled === enabled) return state;
  return {
    ...state,
    adapters: {
      ...state.adapters,
      [adapterId]: {
        ...installation,
        enabled,
        revision: installation.revision + 1,
      },
    },
  };
}

export function enableAdapter(
  state: RegistryState,
  adapterId: string,
): RegistryState {
  return setAdapterEnabled(state, adapterId, true);
}

export function disableAdapter(
  state: RegistryState,
  adapterId: string,
): RegistryState {
  return setAdapterEnabled(state, adapterId, false);
}

export function configureAdapter(
  state: RegistryState,
  adapterId: string,
  values: Record<string, unknown>,
  secrets: Record<string, string> = {},
): RegistryState {
  const installation = requireAdapter(state, adapterId);
  const merged = { ...installation.config, ...values };
  const issues = validateConfigValues(
    merged,
    installation.manifest.configFields,
  );
  for (const name of Object.keys(secrets)) {
    if (
      !installation.manifest.configFields.some((entry) => entry.name === name)
    ) {
      issues.push({
        code: "unknown_field",
        message: `Unknown config field: ${name}`,
        path: `config.${name}`,
      });
    }
  }
  if (issues.length > 0) {
    throw new RegistryError("invalid_config", issues[0].message);
  }
  const { publicValues } = splitSecrets(
    merged,
    installation.manifest.configFields,
  );
  const secretRefs = [
    ...new Set([...installation.secretRefs, ...Object.keys(secrets)]),
  ].sort();
  return {
    ...state,
    adapters: {
      ...state.adapters,
      [adapterId]: {
        ...installation,
        config: publicValues,
        secretRefs,
        revision: installation.revision + 1,
      },
    },
  };
}

export function resolvedConfig(
  installation: AdapterInstallation,
  secrets: Record<string, string> = {},
  overrides: Record<string, unknown> = {},
): {
  config: Record<string, unknown>;
  issues: ReturnType<typeof validateConfigValues>;
} {
  const merged = {
    ...defaultConfig(installation.manifest.configFields),
    ...installation.config,
    ...secrets,
    ...overrides,
  };
  return resolveConfig(merged, installation.manifest.configFields);
}

export function summaryOf(installation: AdapterInstallation): AdapterSummary {
  const manifest = installation.manifest;
  return {
    id: manifest.id,
    name: manifest.name,
    version: manifest.version,
    description: manifest.description,
    capabilities: sortCapabilities(manifest.capabilities),
    enabled: installation.enabled,
    revision: installation.revision,
    commandIds: manifest.commands.map((entry) => entry.id),
    tags: [...manifest.tags],
  };
}

export function registrySummaries(state: RegistryState): AdapterSummary[] {
  return allAdapters(state).map((entry) => summaryOf(entry));
}

export function registryCount(state: RegistryState): number {
  return Object.keys(state.adapters).length;
}

export function capabilityMatrix(
  state: RegistryState,
): Record<string, string[]> {
  const matrix: Record<string, string[]> = {
    read: [],
    write: [],
    export: [],
    import: [],
  };
  for (const installation of allAdapters(state)) {
    for (const capability of installation.manifest.capabilities) {
      matrix[capability].push(installation.adapterId);
    }
  }
  for (const key of Object.keys(matrix)) matrix[key].sort();
  return matrix;
}

export function restoreRegistryState(raw: unknown): RegistryState {
  if (typeof raw !== "object" || raw === null) return emptyRegistryState();
  const record = raw as Record<string, unknown>;
  const adapters: Record<string, AdapterInstallation> = {};
  const entries = Array.isArray(record.adapters) ? record.adapters : [];
  for (const entry of entries) {
    const item = entry as Record<string, unknown>;
    const adapterId = String(item.adapter_id ?? item.adapterId ?? "");
    const manifest = item.manifest as AdapterManifest | undefined;
    if (adapterId.length > 0 && manifest !== undefined) {
      adapters[adapterId] = {
        adapterId,
        manifest,
        enabled: item.enabled !== false,
        revision: Number(item.revision ?? 1),
        installedSequence: Number(
          item.installed_sequence ?? item.installedSequence ?? 0,
        ),
        config:
          typeof item.config === "object" && item.config !== null
            ? { ...(item.config as Record<string, unknown>) }
            : {},
        secretRefs: Array.isArray(item.secret_refs)
          ? item.secret_refs.map((value) => String(value)).sort()
          : Array.isArray(item.secretRefs)
            ? item.secretRefs.map((value) => String(value)).sort()
            : [],
      };
    }
  }
  return { adapters, sequence: Number(record.sequence ?? 0) };
}

export function registrySnapshot(
  state: RegistryState,
): Record<string, unknown> {
  return {
    adapters: allAdapters(state).map((entry) => ({
      adapter_id: entry.adapterId,
      manifest: entry.manifest,
      enabled: entry.enabled,
      revision: entry.revision,
      installed_sequence: entry.installedSequence,
      config: { ...entry.config },
      secret_refs: [...entry.secretRefs],
    })),
    sequence: state.sequence,
  };
}

export function installationToWire(
  installation: AdapterInstallation,
): Record<string, unknown> {
  return {
    adapter_id: installation.adapterId,
    manifest: installation.manifest,
    enabled: installation.enabled,
    revision: installation.revision,
    installed_sequence: installation.installedSequence,
    config: { ...installation.config },
    secret_refs: [...installation.secretRefs],
  };
}
