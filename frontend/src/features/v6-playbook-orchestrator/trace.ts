/**
 * Pure helpers for reading, summarizing and comparing execution traces.
 *
 * Everything here is a total function of its input: counts include zero
 * entries, progress is a ratio of terminal steps, and summaries are stable
 * strings suitable for tests and aria labels.
 */

import {
  ExecutionTrace,
  RunRecord,
  RunStatus,
  STEP_STATUSES,
  StepStatus,
  StepTrace,
  countByStatus,
  isTerminalStatus,
  runStatusLabel,
  statusGlyph,
  statusLabel,
  statusTone,
} from "./types";

export function stepOf(
  trace: ExecutionTrace,
  stepId: string,
): StepTrace | null {
  return trace.steps.find((step) => step.stepId === stepId) ?? null;
}

export function statusOf(trace: ExecutionTrace, stepId: string): StepStatus {
  return stepOf(trace, stepId)?.status ?? StepStatus.PENDING;
}

export function traceCounts(trace: ExecutionTrace): Record<StepStatus, number> {
  return countByStatus(trace.steps.map((step) => step.status));
}

export function traceProgress(trace: ExecutionTrace): number {
  if (trace.steps.length === 0) return 0;
  const done = trace.steps.filter((step) =>
    isTerminalStatus(step.status),
  ).length;
  return done / trace.steps.length;
}

export function stepsByStatus(
  trace: ExecutionTrace,
  status: StepStatus,
): StepTrace[] {
  return trace.steps.filter((step) => step.status === status);
}

export function failedSteps(trace: ExecutionTrace): StepTrace[] {
  return stepsByStatus(trace, StepStatus.FAILED);
}

export function completedSteps(trace: ExecutionTrace): StepTrace[] {
  return stepsByStatus(trace, StepStatus.OK);
}

export function skippedSteps(trace: ExecutionTrace): StepTrace[] {
  return stepsByStatus(trace, StepStatus.SKIPPED);
}

export function pendingSteps(trace: ExecutionTrace): StepTrace[] {
  return stepsByStatus(trace, StepStatus.PENDING);
}

export function filterSteps(
  trace: ExecutionTrace,
  filter: StepStatus | "all",
): StepTrace[] {
  if (filter === "all") return [...trace.steps];
  return stepsByStatus(trace, filter);
}

export function totalTicks(trace: ExecutionTrace): number {
  return trace.steps.reduce((total, step) => total + step.ticks, 0);
}

export function stepSummary(step: StepTrace): string {
  const parts = [statusLabel(step.status), `${step.ticks} tick(s)`];
  if (step.attempts > 1) parts.push(`${step.attempts} attempts`);
  if (step.message) parts.push(step.message);
  return parts.join(" · ");
}

export function describeStep(step: StepTrace): string {
  return `${statusGlyph(step.status)} ${step.stepId}: ${stepSummary(step)}`;
}

export function traceSummary(trace: ExecutionTrace): string {
  const counts = traceCounts(trace);
  const parts = STEP_STATUSES.filter((status) => counts[status] > 0).map(
    (status) => `${status}=${counts[status]}`,
  );
  return `${trace.runId} ${trace.status} ticks=${trace.ticks} ${parts.join(" ")}`.trim();
}

export function statusCountsLine(trace: ExecutionTrace): string {
  const counts = traceCounts(trace);
  return STEP_STATUSES.map(
    (status) => `${statusLabel(status)}: ${counts[status]}`,
  ).join(" · ");
}

export interface RunDelta {
  readonly statusChanged: boolean;
  readonly ticks: number;
  readonly newlyFailed: string[];
  readonly newlyPassed: string[];
}

export function compareRuns(
  left: ExecutionTrace,
  right: ExecutionTrace,
): RunDelta {
  const leftStatuses = new Map(
    left.steps.map((step) => [step.stepId, step.status]),
  );
  const rightStatuses = new Map(
    right.steps.map((step) => [step.stepId, step.status]),
  );
  const ids = [
    ...new Set([...leftStatuses.keys(), ...rightStatuses.keys()]),
  ].sort();
  const newlyFailed: string[] = [];
  const newlyPassed: string[] = [];
  for (const id of ids) {
    const before = leftStatuses.get(id) ?? StepStatus.PENDING;
    const after = rightStatuses.get(id) ?? StepStatus.PENDING;
    if (before === after) continue;
    if (after === StepStatus.FAILED) newlyFailed.push(id);
    if (before === StepStatus.FAILED && after === StepStatus.OK)
      newlyPassed.push(id);
  }
  return {
    statusChanged: left.status !== right.status,
    ticks: right.ticks - left.ticks,
    newlyFailed,
    newlyPassed,
  };
}

export interface TimelineEntry {
  readonly sequence: number;
  readonly runId: string;
  readonly status: RunStatus;
  readonly label: string;
  readonly ticks: number;
}

export function runTimeline(runs: readonly RunRecord[]): TimelineEntry[] {
  return [...runs]
    .sort((left, right) => left.sequence - right.sequence)
    .map((record) => ({
      sequence: record.sequence,
      runId: record.runId,
      status: record.status,
      label: `${record.runId} · ${runStatusLabel(record.status)}`,
      ticks: record.trace?.ticks ?? 0,
    }));
}

export function latestRun(runs: readonly RunRecord[]): RunRecord | null {
  if (runs.length === 0) return null;
  return [...runs].sort((left, right) => right.sequence - left.sequence)[0];
}

export function runCounts(
  runs: readonly RunRecord[],
): Record<RunStatus, number> {
  const counts = {
    running: 0,
    succeeded: 0,
    partial: 0,
    failed: 0,
  } as Record<RunStatus, number>;
  for (const record of runs) counts[record.status] += 1;
  return counts;
}

export function averageTicks(runs: readonly RunRecord[]): number {
  const durations = runs
    .map((record) => record.trace?.ticks)
    .filter((value): value is number => value !== undefined);
  if (durations.length === 0) return 0;
  return (
    durations.reduce((total, value) => total + value, 0) / durations.length
  );
}

export function failingStepIds(trace: ExecutionTrace): string[] {
  return failedSteps(trace).map((step) => step.stepId);
}

export function traceIndex(trace: ExecutionTrace): Map<string, StepTrace> {
  return new Map(trace.steps.map((step) => [step.stepId, step]));
}

export function toneForStep(status: StepStatus): string {
  return statusTone(status);
}

export function traceChecksum(trace: ExecutionTrace): string {
  let hash = 2166136261;
  const text = JSON.stringify(trace);
  for (let index = 0; index < text.length; index += 1) {
    hash ^= text.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return (hash >>> 0).toString(16).padStart(8, "0");
}
