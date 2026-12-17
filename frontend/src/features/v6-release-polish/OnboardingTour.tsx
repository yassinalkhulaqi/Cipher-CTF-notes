import { useEffect, useId, useRef, type KeyboardEvent } from "react";

import {
  nextStep,
  progressRatio,
  tourStatus,
  type Tour,
  type TourProgress,
} from "./onboarding";
import { TourStatus } from "./types";

export interface OnboardingTourProps {
  tour: Tour;
  progress: TourProgress;
  onComplete: (stepId: string, interacted?: boolean) => void;
  onSkip: () => void;
  onResume?: () => void;
  onReset?: () => void;
}

const STATUS_LABEL: Record<TourStatus, string> = {
  [TourStatus.NOT_STARTED]: "Not started",
  [TourStatus.IN_PROGRESS]: "In progress",
  [TourStatus.COMPLETED]: "Completed",
  [TourStatus.SKIPPED]: "Skipped",
};

export function OnboardingTour({
  tour,
  progress,
  onComplete,
  onSkip,
  onResume,
  onReset,
}: OnboardingTourProps) {
  const titleId = useId();
  const bodyId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const status = tourStatus(tour, progress);
  const current = nextStep(tour, progress);
  const percent = Math.round(progressRatio(tour, progress) * 100);
  const position =
    current === null ? tour.steps.length : tour.steps.indexOf(current) + 1;

  useEffect(() => {
    dialogRef.current?.focus();
  }, [current?.id]);

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Escape") {
      event.preventDefault();
      onSkip();
    }
  };

  return (
    <div className="rp-tour-backdrop">
      <div
        ref={dialogRef}
        className={`rp-tour rp-tour--${current?.placement ?? "center"}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={bodyId}
        tabIndex={-1}
        onKeyDown={handleKeyDown}
        data-tour={tour.id}
      >
        <header className="rp-tour__header">
          <span className="rp-tour__counter">
            Step {Math.min(position, tour.steps.length)} of {tour.steps.length}
          </span>
          <span className={`rp-chip rp-chip--${status}`}>
            {STATUS_LABEL[status]}
          </span>
        </header>
        {current === null ? (
          <>
            <h2 id={titleId} className="rp-tour__title">
              Tour complete
            </h2>
            <p id={bodyId} className="rp-tour__body">
              You finished every step of {tour.title}.
            </p>
            <footer className="rp-tour__footer">
              {onReset !== undefined && (
                <button type="button" className="rp-button" onClick={onReset}>
                  Replay tour
                </button>
              )}
            </footer>
          </>
        ) : (
          <>
            <h2 id={titleId} className="rp-tour__title">
              {current.title}
            </h2>
            <p id={bodyId} className="rp-tour__body">
              {current.body}
            </p>
            <p className="rp-tour__anchor">
              Focus target: <code>{current.anchor}</code>
            </p>
            <div
              className="rp-progress"
              role="progressbar"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={percent}
              aria-label="Tour progress"
            >
              <span
                className="rp-progress__bar"
                style={{ width: `${percent}%` }}
              />
            </div>
            <footer className="rp-tour__footer">
              {status === TourStatus.SKIPPED ? (
                <button
                  type="button"
                  className="rp-button rp-button--primary"
                  onClick={onResume}
                  disabled={onResume === undefined}
                >
                  Resume tour
                </button>
              ) : (
                <>
                  <button type="button" className="rp-button" onClick={onSkip}>
                    Skip tour
                  </button>
                  <button
                    type="button"
                    className="rp-button rp-button--primary"
                    onClick={() =>
                      onComplete(current.id, current.completion === "interact")
                    }
                  >
                    {current.completion === "interact"
                      ? "I tried it"
                      : "Next step"}
                  </button>
                </>
              )}
            </footer>
          </>
        )}
      </div>
    </div>
  );
}
