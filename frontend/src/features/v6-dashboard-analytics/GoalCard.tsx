import type { ReactElement } from "react";

import { goalProgressLabel, goalStatusLabel } from "./goals";
import { formatNumber, type GoalProgress } from "./types";

export interface GoalCardProps {
  progress: GoalProgress;
}

export function GoalCard({ progress }: GoalCardProps): ReactElement {
  const percent = Math.round(progress.progress * 100);
  return (
    <article className={`da-goal da-goal-${progress.status}`}>
      <header className="da-goal-header">
        <h3>{progress.metric}</h3>
        <span className="da-goal-status">
          {goalStatusLabel(progress.status)}
        </span>
      </header>
      <div
        className="da-goal-track"
        role="progressbar"
        aria-label={`${progress.metric} goal progress`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
      >
        <div className="da-goal-fill" style={{ width: `${percent}%` }} />
      </div>
      <p className="da-goal-label">
        {goalProgressLabel(progress)} · {formatNumber(progress.remaining)} to go
      </p>
    </article>
  );
}
