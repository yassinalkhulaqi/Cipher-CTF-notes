import { AdapterSummary, describeCapabilities } from "./types";

export interface IntegrationGalleryProps {
  adapters: readonly AdapterSummary[];
  selectedId: string | null;
  onSelect: (adapterId: string) => void;
  onToggle: (adapterId: string) => void;
  onRequestConsent: (adapterId: string) => void;
}

export function IntegrationGallery({
  adapters,
  selectedId,
  onSelect,
  onToggle,
  onRequestConsent,
}: IntegrationGalleryProps) {
  return (
    <section className="v6i-gallery" aria-labelledby="v6i-gallery-title">
      <header className="v6i-gallery__header">
        <h3 id="v6i-gallery-title" className="v6i-gallery__title">
          Integrations
        </h3>
        <p className="v6i-gallery__count" aria-live="polite">
          {adapters.length} adapter{adapters.length === 1 ? "" : "s"} installed
        </p>
      </header>
      {adapters.length === 0 ? (
        <p className="v6i-empty">No adapters installed yet.</p>
      ) : (
        <ul className="v6i-gallery__list" role="list">
          {adapters.map((adapter) => {
            const selected = adapter.id === selectedId;
            return (
              <li key={adapter.id} className="v6i-gallery__item">
                <article
                  className="v6i-card"
                  data-selected={selected ? "true" : "false"}
                  aria-labelledby={`v6i-card-${adapter.id}`}
                >
                  <button
                    type="button"
                    className="v6i-card__select"
                    aria-pressed={selected}
                    onClick={() => onSelect(adapter.id)}
                  >
                    <span
                      className="v6i-card__name"
                      id={`v6i-card-${adapter.id}`}
                    >
                      {adapter.name}
                    </span>
                    <span className="v6i-card__version">
                      v{adapter.version}
                    </span>
                    <span className="v6i-card__description">
                      {adapter.description}
                    </span>
                  </button>
                  <ul
                    className="v6i-card__capabilities"
                    aria-label={`Capabilities of ${adapter.name}`}
                  >
                    {adapter.capabilities.map((capability) => (
                      <li
                        key={capability}
                        className={`v6i-chip v6i-chip--${capability}`}
                      >
                        {capability}
                      </li>
                    ))}
                  </ul>
                  <p className="v6i-card__meta">
                    <span
                      className={`v6i-status v6i-status--${adapter.enabled ? "on" : "off"}`}
                    >
                      {adapter.enabled ? "Enabled" : "Disabled"}
                    </span>
                    <span>rev {adapter.revision}</span>
                    <span>{adapter.commandIds.length} commands</span>
                  </p>
                  <div className="v6i-card__actions">
                    <button
                      type="button"
                      className="v6i-button v6i-button--ghost"
                      onClick={() => onToggle(adapter.id)}
                      aria-label={`${adapter.enabled ? "Disable" : "Enable"} ${adapter.name}`}
                    >
                      {adapter.enabled ? "Disable" : "Enable"}
                    </button>
                    <button
                      type="button"
                      className="v6i-button v6i-button--primary"
                      onClick={() => onRequestConsent(adapter.id)}
                      aria-label={`Review capabilities for ${adapter.name}`}
                    >
                      Review consent
                    </button>
                  </div>
                </article>
              </li>
            );
          })}
        </ul>
      )}
      <p className="v6i-gallery__hint">
        Requested:{" "}
        {describeCapabilities(
          adapters.flatMap((adapter) => adapter.capabilities),
        )}
      </p>
    </section>
  );
}
