import { useId, useState, type KeyboardEvent } from "react";

import {
  actionKind,
  actionTarget,
  describeEmptyState,
  type EmptyAction,
  type EmptyStateCatalog,
} from "./surfaces";
import { EmptySurface } from "./types";

export interface EmptyStateGalleryProps {
  catalog: EmptyStateCatalog;
  onAction?: (action: EmptyAction) => void;
  initialSurface?: EmptySurface;
}

export function EmptyStateGallery({
  catalog,
  onAction,
  initialSurface = EmptySurface.NOTES,
}: EmptyStateGalleryProps) {
  const surfaces = catalog.surfaces();
  const [selected, setSelected] = useState<EmptySurface>(
    surfaces.includes(initialSurface)
      ? initialSurface
      : (surfaces[0] ?? EmptySurface.NOTES),
  );
  const tabId = useId();
  const panelId = useId();
  const state = catalog.get(selected);

  const move = (delta: number) => {
    if (surfaces.length === 0) return;
    const index = surfaces.indexOf(selected);
    const next = (index + delta + surfaces.length) % surfaces.length;
    const target = surfaces[next];
    if (target !== undefined) setSelected(target);
  };

  const handleTabs = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "ArrowRight" || event.key === "ArrowDown") {
      event.preventDefault();
      move(1);
    }
    if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      event.preventDefault();
      move(-1);
    }
    if (event.key === "Home") {
      event.preventDefault();
      const first = surfaces[0];
      if (first !== undefined) setSelected(first);
    }
    if (event.key === "End") {
      event.preventDefault();
      const last = surfaces[surfaces.length - 1];
      if (last !== undefined) setSelected(last);
    }
  };

  return (
    <section className="rp-gallery" aria-label="Empty states">
      <div
        className="rp-gallery__tabs"
        role="tablist"
        aria-label="Surfaces"
        onKeyDown={handleTabs}
      >
        {surfaces.map((surface) => (
          <button
            key={surface}
            type="button"
            role="tab"
            id={`${tabId}-${surface}`}
            aria-selected={surface === selected}
            aria-controls={panelId}
            tabIndex={surface === selected ? 0 : -1}
            className={`rp-gallery__tab${surface === selected ? " is-selected" : ""}`}
            onClick={() => setSelected(surface)}
          >
            {surface}
          </button>
        ))}
      </div>
      <div
        id={panelId}
        role="tabpanel"
        aria-labelledby={`${tabId}-${selected}`}
        className="rp-gallery__panel"
      >
        {state === null ? (
          <p className="rp-muted">
            No empty state is registered for this surface.
          </p>
        ) : (
          <article className="rp-empty" aria-label={describeEmptyState(state)}>
            <span
              className={`rp-empty__glyph rp-empty__glyph--${state.illustration.tone}`}
              aria-hidden="true"
            >
              {state.illustration.glyph}
            </span>
            <h3 className="rp-empty__title">{state.title}</h3>
            <p className="rp-empty__message">{state.message}</p>
            <div className="rp-empty__actions">
              {[state.primary, state.secondary]
                .filter((action): action is EmptyAction => action !== null)
                .map((action) => (
                  <button
                    key={`${actionKind(action)}-${actionTarget(action)}`}
                    type="button"
                    className={
                      action === state.primary
                        ? "rp-button rp-button--primary"
                        : "rp-button"
                    }
                    onClick={() => onAction?.(action)}
                  >
                    {action.label}
                  </button>
                ))}
            </div>
            <p className="rp-muted rp-empty__meta">
              {state.illustration.kind} illustration · {state.surface}
            </p>
          </article>
        )}
      </div>
    </section>
  );
}
