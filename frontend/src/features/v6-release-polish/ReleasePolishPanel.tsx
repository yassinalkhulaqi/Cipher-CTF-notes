import { useId, type KeyboardEvent } from "react";

import { ErrorCatalogBrowser } from "./ErrorCatalogBrowser";
import { EmptyStateGallery } from "./EmptyStateGallery";
import { FeatureFlagPanel } from "./FeatureFlagPanel";
import { OnboardingTour } from "./OnboardingTour";
import { SkeletonPreview } from "./SkeletonPreview";
import { renderMarkdown, sectionTitles } from "./notes";
import {
  RELEASE_TABS,
  ReleaseTab,
  activeTour,
  currentStatus,
  progressFor,
  useReleasePolishStore,
} from "./state";

export function ReleasePolishPanel() {
  const store = useReleasePolishStore();
  const tabId = useId();
  const panelId = useId();
  const tab = store.tab;
  const tour = activeTour(store.tours, store.activeTourId);
  const progress = tour === null ? null : progressFor(store.progress, tour);
  const status = currentStatus(store);

  const handleTabs = (event: KeyboardEvent<HTMLDivElement>) => {
    const index = RELEASE_TABS.indexOf(tab);
    if (event.key === "ArrowRight") {
      event.preventDefault();
      const next = RELEASE_TABS[(index + 1) % RELEASE_TABS.length];
      if (next !== undefined) store.setTab(next);
    }
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      const next =
        RELEASE_TABS[(index - 1 + RELEASE_TABS.length) % RELEASE_TABS.length];
      if (next !== undefined) store.setTab(next);
    }
  };

  return (
    <section className="rp-panel" aria-label="Release polish">
      <header className="rp-panel__header">
        <h2 className="rp-panel__title">Release polish</h2>
        <p className="rp-muted">
          Onboarding, empty states, errors, flags and notes in one workspace.
        </p>
      </header>
      <div
        className="rp-tabs"
        role="tablist"
        aria-label="Release polish sections"
        onKeyDown={handleTabs}
      >
        {RELEASE_TABS.map((entry) => (
          <button
            key={entry}
            type="button"
            role="tab"
            id={`${tabId}-${entry}`}
            aria-selected={entry === tab}
            aria-controls={panelId}
            tabIndex={entry === tab ? 0 : -1}
            className={`rp-tab${entry === tab ? " is-selected" : ""}`}
            onClick={() => store.setTab(entry)}
          >
            {entry}
          </button>
        ))}
      </div>
      <div
        id={panelId}
        role="tabpanel"
        aria-labelledby={`${tabId}-${tab}`}
        className="rp-panel__body"
      >
        {tab === ReleaseTab.ONBOARDING && (
          <div className="rp-onboarding">
            <div
              className="rp-tour-picker"
              role="group"
              aria-label="Choose a tour"
            >
              {store.tours.map((entry) => (
                <button
                  key={entry.id}
                  type="button"
                  className={`rp-chip rp-chip--button${entry.id === store.activeTourId ? " is-selected" : ""}`}
                  aria-pressed={entry.id === store.activeTourId}
                  onClick={() => {
                    store.selectTour(entry.id);
                    store.startTour(entry.id);
                  }}
                >
                  {entry.title} ({entry.steps.length})
                </button>
              ))}
            </div>
            {tour !== null && progress !== null && (
              <>
                <p className="rp-muted" role="status">
                  {tour.description} · status {status ?? "not_started"}
                </p>
                <OnboardingTour
                  tour={tour}
                  progress={progress}
                  onComplete={(stepId, interacted) =>
                    store.completeStep(stepId, interacted)
                  }
                  onSkip={() => store.skipTour()}
                  onResume={() => store.resumeTour()}
                  onReset={() => store.resetTour()}
                />
              </>
            )}
          </div>
        )}
        {tab === ReleaseTab.SURFACES && (
          <div className="rp-surfaces">
            <EmptyStateGallery
              catalog={store.emptyStates}
              onAction={(action) =>
                store.setStatus(`Action: ${action.label}`, "info")
              }
            />
            <div className="rp-skeletons">
              <h3 className="rp-subtitle">Skeleton previews</h3>
              {store.skeletons
                .ordered()
                .slice(0, 4)
                .map((layout) => (
                  <SkeletonPreview key={layout.name} layout={layout} />
                ))}
            </div>
          </div>
        )}
        {tab === ReleaseTab.ERRORS && (
          <ErrorCatalogBrowser
            catalog={store.errors}
            query={store.errorQuery}
            domain={store.errorDomain}
            onQueryChange={(query) => store.setErrorQuery(query)}
            onDomainChange={(domain) => store.setErrorDomain(domain)}
          />
        )}
        {tab === ReleaseTab.FLAGS && (
          <FeatureFlagPanel
            flags={store.flags}
            subject={store.flagSubject}
            overrides={store.overrides}
            onSubjectChange={(subject) => store.setFlagSubject(subject)}
            onToggleOverride={(key) => store.toggleFlagOverride(key)}
            onClearOverrides={() => store.clearOverrides()}
          />
        )}
        {tab === ReleaseTab.NOTES && (
          <div className="rp-notes">
            <h3 className="rp-subtitle">
              {store.notes.title} · {sectionTitles(store.notes).join(" / ")}
            </h3>
            <pre
              className="rp-notes__preview"
              aria-label="Rendered release notes"
            >
              {renderMarkdown(store.notes)}
            </pre>
            <p className="rp-muted">
              {store.errors.size} catalogued errors ·{" "}
              {store.flags.definitions.length} flags · {store.emptyStates.size}{" "}
              empty states
            </p>
          </div>
        )}
      </div>
      <p
        className={`rp-status rp-status--${store.status.tone}`}
        role="status"
        aria-live="polite"
      >
        {store.status.text}
      </p>
    </section>
  );
}
