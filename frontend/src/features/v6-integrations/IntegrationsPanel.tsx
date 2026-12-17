import { useEffect, useState } from "react";

import { AdapterConfigForm } from "./AdapterConfigForm";
import { AuditLog } from "./AuditLog";
import { ConsentDialog } from "./ConsentDialog";
import { IntegrationGallery } from "./IntegrationGallery";
import { examplePayload } from "./demo";
import { useIntegrationsStore } from "./state";
import { describeCapabilities, fieldIsSecret } from "./types";

export function IntegrationsPanel() {
  const registry = useIntegrationsStore((state) => state.registry);
  const audit = useIntegrationsStore((state) => state.audit);
  const selectedId = useIntegrationsStore((state) => state.selectedId);
  const consentPrompt = useIntegrationsStore((state) => state.consentPrompt);
  const lastResponse = useIntegrationsStore((state) => state.lastResponse);
  const status = useIntegrationsStore((state) => state.status);
  const installDemoAdapters = useIntegrationsStore(
    (state) => state.installDemoAdapters,
  );
  const selectAdapter = useIntegrationsStore((state) => state.selectAdapter);
  const toggleAdapter = useIntegrationsStore((state) => state.toggleAdapter);
  const openConsent = useIntegrationsStore((state) => state.openConsent);
  const resolveConsent = useIntegrationsStore((state) => state.resolveConsent);
  const closeConsent = useIntegrationsStore((state) => state.closeConsent);
  const configure = useIntegrationsStore((state) => state.configure);
  const invoke = useIntegrationsStore((state) => state.invoke);

  const adapters = Object.keys(registry.adapters)
    .sort()
    .map((key) => registry.adapters[key]);
  const selected =
    selectedId === null ? null : (registry.adapters[selectedId] ?? null);
  const [configValues, setConfigValues] = useState<Record<string, unknown>>({});
  const [auditFilter, setAuditFilter] = useState("");

  useEffect(() => {
    if (selected === null) {
      setConfigValues({});
      return;
    }
    const values: Record<string, unknown> = {};
    for (const entry of selected.manifest.configFields) {
      values[entry.name] =
        selected.config[entry.name] ?? entry.defaultValue ?? "";
    }
    setConfigValues(values);
  }, [selected?.adapterId, selected?.revision]);

  const filteredAudit =
    auditFilter === ""
      ? audit.entries
      : audit.entries.filter((entry) => entry.adapterId === auditFilter);

  const adapterOptions = [
    ...new Set(
      audit.entries
        .map((entry) => entry.adapterId)
        .filter((entry) => entry !== ""),
    ),
  ].sort();

  const firstCommand = selected?.manifest.commands[0] ?? null;

  return (
    <div className="v6i-panel">
      <header className="v6i-panel__header">
        <div>
          <h2 className="v6i-panel__title">Tool integrations</h2>
          <p className="v6i-panel__subtitle">
            Local adapters run as pure functions. Nothing leaves this machine.
          </p>
        </div>
        <div className="v6i-panel__header-actions">
          <span className={`v6i-toast v6i-toast--${status.tone}`} role="status">
            {status.text}
          </span>
          {adapters.length === 0 ? (
            <button
              type="button"
              className="v6i-button v6i-button--primary"
              onClick={installDemoAdapters}
            >
              Install demo adapters
            </button>
          ) : null}
        </div>
      </header>

      <div className="v6i-panel__body">
        <IntegrationGallery
          adapters={adapters.map((entry) => ({
            id: entry.adapterId,
            name: entry.manifest.name,
            version: entry.manifest.version,
            description: entry.manifest.description,
            capabilities: entry.manifest.capabilities,
            enabled: entry.enabled,
            revision: entry.revision,
            commandIds: entry.manifest.commands.map((command) => command.id),
            tags: entry.manifest.tags,
          }))}
          selectedId={selectedId}
          onSelect={selectAdapter}
          onToggle={toggleAdapter}
          onRequestConsent={(adapterId) => openConsent(adapterId)}
        />

        <section className="v6i-detail" aria-labelledby="v6i-detail-title">
          <h3 id="v6i-detail-title" className="v6i-detail__title">
            {selected === null ? "Select an adapter" : selected.manifest.name}
          </h3>
          {selected === null ? (
            <p className="v6i-empty">
              Pick an adapter card to inspect capabilities, configuration and
              commands.
            </p>
          ) : (
            <>
              <p className="v6i-detail__meta">
                <code>{selected.adapterId}</code> v{selected.manifest.version} ·
                revision {selected.revision} ·{" "}
                {selected.enabled ? "enabled" : "disabled"}
              </p>
              <p className="v6i-detail__capabilities">
                Declared: {describeCapabilities(selected.manifest.capabilities)}
              </p>
              <AdapterConfigForm
                manifest={selected.manifest}
                values={configValues}
                issues={[]}
                onChange={(name, value) =>
                  setConfigValues((current) => ({ ...current, [name]: value }))
                }
                onSubmit={() => {
                  const fields = selected.manifest.configFields;
                  const values: Record<string, unknown> = {};
                  const secrets: Record<string, string> = {};
                  for (const [key, value] of Object.entries(configValues)) {
                    const field = fields.find((entry) => entry.name === key);
                    if (field !== undefined && fieldIsSecret(field)) {
                      if (typeof value === "string" && value.length > 0) {
                        secrets[key] = value;
                      }
                      continue;
                    }
                    values[key] = value;
                  }
                  configure(selected.adapterId, values, secrets);
                }}
              />
              {firstCommand !== null ? (
                <div className="v6i-invoke">
                  <button
                    type="button"
                    className="v6i-button v6i-button--primary"
                    onClick={() =>
                      invoke(
                        selected.adapterId,
                        firstCommand.id,
                        examplePayload(selected.adapterId, firstCommand.id),
                      )
                    }
                  >
                    Run {firstCommand.name}
                  </button>
                  {lastResponse !== null ? (
                    <div
                      className={`v6i-response v6i-response--${lastResponse.status}`}
                      role="status"
                    >
                      <p className="v6i-response__status">
                        {lastResponse.status} · {lastResponse.requestId}
                      </p>
                      {lastResponse.errorMessage ? (
                        <p className="v6i-response__error">
                          {lastResponse.errorMessage}
                        </p>
                      ) : null}
                      {lastResponse.output !== null ? (
                        <pre className="v6i-response__output">
                          {JSON.stringify(lastResponse.output, null, 2)}
                        </pre>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              ) : null}
              <button
                type="button"
                className="v6i-button v6i-button--ghost"
                onClick={() => openConsent(selected.adapterId)}
              >
                Manage consent
              </button>
            </>
          )}
        </section>
      </div>

      <AuditLog
        entries={filteredAudit}
        adapterFilter={auditFilter}
        adapterOptions={adapterOptions}
        onFilterChange={setAuditFilter}
        onClear={() => setAuditFilter("")}
      />

      <ConsentDialog
        open={consentPrompt !== null}
        adapterId={consentPrompt?.adapterId ?? ""}
        adapterName={
          consentPrompt === null
            ? ""
            : (registry.adapters[consentPrompt.adapterId]?.manifest.name ?? "")
        }
        capabilities={consentPrompt?.capabilities ?? []}
        onDecision={(decision, capabilities) => {
          resolveConsent(decision, capabilities);
        }}
        onClose={closeConsent}
      />
    </div>
  );
}
