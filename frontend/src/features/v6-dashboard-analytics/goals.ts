import {
  GoalDirection,
  GoalStatus,
  asFiniteNumber,
  bestGoalStatus,
  goalStatusRank,
  type Goal,
  type GoalProgress,
} from "./types";

export function evaluateGoal(goal: Goal, current: number): GoalProgress {
  const value = asFiniteNumber(current, "Goal current value");
  let achieved: boolean;
  let ratio: number;
  let remaining: number;
  if (goal.direction === GoalDirection.INCREASE) {
    achieved = value >= goal.target;
    ratio = value / goal.target;
    remaining = Math.max(0, goal.target - value);
  } else {
    achieved = value <= goal.target;
    ratio = value <= goal.target ? 1 : value > 0 ? goal.target / value : 0;
    remaining = Math.max(0, value - goal.target);
  }
  const progress = Math.max(0, Math.min(1, ratio));
  let status: GoalStatus;
  if (achieved) {
    status = GoalStatus.MET;
  } else if (progress >= goal.warningRatio) {
    status = GoalStatus.ON_TRACK;
  } else if (progress >= goal.warningRatio / 2) {
    status = GoalStatus.AT_RISK;
  } else {
    status = GoalStatus.OFF_TRACK;
  }
  return {
    id: goal.id,
    metric: goal.metric,
    current: value,
    target: goal.target,
    direction: goal.direction,
    progress,
    remaining,
    status,
    achieved,
  };
}

export function evaluateGoals(
  goals: readonly Goal[],
  valueFor: (metric: string) => number | null,
): GoalProgress[] {
  const results: GoalProgress[] = [];
  for (const goal of goals) {
    const value = valueFor(goal.metric);
    if (value === null) continue;
    results.push(evaluateGoal(goal, value));
  }
  return results;
}

export function sortGoals(goals: readonly Goal[]): Goal[] {
  return [...goals].sort((left, right) => left.id.localeCompare(right.id));
}

export function worstGoalStatus(
  progresses: readonly GoalProgress[],
): GoalStatus {
  if (progresses.length === 0) return GoalStatus.OFF_TRACK;
  return progresses.reduce<GoalStatus>(
    (worst, current) =>
      goalStatusRank(current.status) < goalStatusRank(worst)
        ? current.status
        : worst,
    GoalStatus.MET,
  );
}

export function bestOfStatuses(
  progresses: readonly GoalProgress[],
): GoalStatus {
  return bestGoalStatus(progresses.map((progress) => progress.status));
}

export function goalStatusLabel(status: GoalStatus): string {
  switch (status) {
    case GoalStatus.MET:
      return "Met";
    case GoalStatus.ON_TRACK:
      return "On track";
    case GoalStatus.AT_RISK:
      return "At risk";
    default:
      return "Off track";
  }
}

export function goalProgressLabel(progress: GoalProgress): string {
  const percent = Math.round(progress.progress * 100);
  return `${goalStatusLabel(progress.status)} · ${percent}% · ${progress.current} / ${progress.target}`;
}

export function goalDirectionLabel(direction: GoalDirection): string {
  return direction === GoalDirection.INCREASE
    ? "Increase to target"
    : "Decrease to target";
}

export function achievedCount(progresses: readonly GoalProgress[]): number {
  return progresses.filter((progress) => progress.achieved).length;
}
