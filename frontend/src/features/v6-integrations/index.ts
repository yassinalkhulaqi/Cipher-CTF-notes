export { AdapterConfigForm } from "./AdapterConfigForm";
export type { AdapterConfigFormProps } from "./AdapterConfigForm";
export { AuditLog } from "./AuditLog";
export type { AuditLogProps } from "./AuditLog";
export { ConsentDialog } from "./ConsentDialog";
export type { ConsentDialogProps } from "./ConsentDialog";
export { IntegrationGallery } from "./IntegrationGallery";
export type { IntegrationGalleryProps } from "./IntegrationGallery";
export { IntegrationsPanel } from "./IntegrationsPanel";
export {
  IntegrationsClient,
  IntegrationsClientError,
  LocalIntegrationsService,
  INTEGRATION_ROUTES,
  createIntegrationsClient,
  describeClientError,
} from "./api";
export type { IntegrationsReply, IntegrationsRequest, Transport } from "./api";
export {
  applyConsent,
  brokerSnapshot,
  brokerSummary,
  checkCapability,
  consentCounts,
  deniedCapabilities,
  emptyBrokerState,
  grantCapability,
  grantedCapabilities,
  grantsFor,
  hasCapability,
  latestConsentFor,
  pendingCapabilities,
  recordConsent,
  restoreBrokerState,
  revokeAll,
  revokeCapability,
} from "./broker";
export type { BrokerState, BrokerSummary, ConsentOutcome } from "./broker";
export {
  appendAudit,
  appendAuditMany,
  auditAdapters,
  auditByAction,
  auditByOutcome,
  auditCounts,
  auditDigest,
  auditLines,
  auditOutcomeCounts,
  auditSnapshot,
  auditTail,
  emptyAuditLog,
  filterAudit,
  formatAuditEntry,
  lastAuditFor,
  restoreAuditLog,
  summarizeAudit,
} from "./audit";
export type { AuditLogState } from "./audit";
export {
  csvImporterManifest,
  demoManifests,
  examplePayload,
  jsonTransformerManifest,
  markdownExporterManifest,
  secretDemoManifest,
} from "./demo";
export {
  capabilityAllowList,
  commandFor,
  commandRequiresCapabilities,
  configFieldFor,
  defaultConfig,
  effectiveSchemas,
  manifestCapabilities,
  manifestFromWire,
  manifestSummary,
  manifestToWire,
  parseSchemaSpec,
  redactConfig,
  requiredSecretNames,
  resolveConfig,
  sortCommands,
  splitSecrets,
  validateCommand,
  validateCompatibility,
  validateConfigField,
  validateConfigValues,
  validateFieldValue,
  validateManifest,
  validateSchemaField,
  validateSchemaSpec,
  validateSchemaValue,
} from "./manifest";
export {
  adaptersByCapability,
  adapterById,
  allAdapters,
  capabilityMatrix,
  configureAdapter,
  disableAdapter,
  emptyRegistryState,
  enableAdapter,
  enabledAdapters,
  installAdapter,
  installationToWire,
  manifestOf,
  registryCount,
  registrySnapshot,
  registrySummaries,
  requestedCapabilities,
  requireAdapter,
  resolvedConfig,
  restoreRegistryState,
  revisionOf,
  setAdapterEnabled,
  summaryOf,
  uninstallAdapter,
} from "./registry";
export type { InstallOptions, RegistryState } from "./registry";
export { RegistryError } from "./registry";
export { BrokerError } from "./broker";
export {
  describeResponse,
  emptyRuntimeState,
  exampleHandlers,
  exportMarkdownHandler,
  handlerFor,
  handlerKey,
  importCsvHandler,
  invokeAdapter,
  invokeByCommand,
  jsonTransformHandler,
  makeHandoffRequest,
  missingHandlers,
  parseCsvLine,
  registerExampleHandlers,
  registerHandler,
  registeredHandlers,
  responseOk,
  unregisterHandler,
} from "./protocol";
export type {
  Handler,
  InvokeOptions,
  InvokeOutcome,
  RuntimeState,
} from "./protocol";
export { useIntegrationsStore } from "./state";
export type { ConsentPrompt, IntegrationsState, StatusMessage } from "./state";
export * from "./types";
