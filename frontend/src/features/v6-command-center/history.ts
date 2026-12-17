/**
 * Invocation history helpers: monotonic ids, bounded retention, dedupe views
 * and recency weights used by palette ranking.
 */

import {
  MAX_HISTORY,
  InvocationStatus,
  isInvocationStatus,
  validationIssue,
  type InvocationRecord,
  type ValidationIssue,
} from "./types";

export const MAX_RECENCY_WEIGHT = 6;

export interface InvocationInput {
  readonly commandId: string;
  readonly arguments?: Readonly<Record<string, unknown>>;
  readonly status?: InvocationStatus;
  readonly source?: string;
  readonly macro?: string;
}

export function nextSequence(records: readonly InvocationRecord[]): number {
  return records.length === 0 ? 1 : records[records.length - 1].sequence + 1;
}

export function appendInvocation(
  records: readonly InvocationRecord[],
  input: InvocationInput,
  limit = MAX_HISTORY,
): InvocationRecord[] {
  if (!Number.isInteger(limit) || limit < 1 || limit > MAX_HISTORY) {
    throw new Error(`History limit must be between 1 and ${MAX_HISTORY}`);
  }
  const record: InvocationRecord = {
    sequence: nextSequence(records),
    commandId: input.commandId,
    arguments: { ...(input.arguments ?? {}) },
    status: input.status ?? InvocationStatus.OK,
    source: input.source ?? "palette",
    macro: input.macro ?? "",
  };
  const next = [...records, record];
  return next.length > limit ? next.slice(next.length - limit) : next;
}

export function dedupeHistory(
  records: readonly InvocationRecord[],
): InvocationRecord[] {
  const seen = new Map<string, InvocationRecord>();
  for (let index = records.length - 1; index >= 0; index -= 1) {
    const record = records[index];
    if (!seen.has(record.commandId)) {
      seen.set(record.commandId, record);
    }
  }
  return [...seen.values()];
}

export function recentCommands(
  records: readonly InvocationRecord[],
  limit = 10,
): string[] {
  if (limit < 0) throw new Error("Limit cannot be negative");
  return dedupeHistory(records)
    .slice(0, limit)
    .map((record) => record.commandId);
}

export function recencyWeights(
  records: readonly InvocationRecord[],
): Record<string, number> {
  const weights: Record<string, number> = {};
  dedupeHistory(records).forEach((record, position) => {
    weights[record.commandId] = Math.max(1, MAX_RECENCY_WEIGHT - position);
  });
  return weights;
}

export function historyCounts(
  records: readonly InvocationRecord[],
): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const record of records) {
    counts[record.commandId] = (counts[record.commandId] ?? 0) + 1;
  }
  return Object.fromEntries(
    Object.entries(counts).sort(([left], [right]) =>
      left < right ? -1 : left > right ? 1 : 0,
    ),
  );
}

export function failedInvocations(
  records: readonly InvocationRecord[],
): InvocationRecord[] {
  return records.filter((record) => record.status !== InvocationStatus.OK);
}

export function historyFromWire(
  raw: Readonly<Record<string, unknown>>,
): InvocationRecord {
  const status = raw.status;
  return {
    sequence: typeof raw.sequence === "number" ? raw.sequence : 0,
    commandId: typeof raw.command_id === "string" ? raw.command_id : "",
    arguments:
      typeof raw.arguments === "object" && raw.arguments !== null
        ? { ...(raw.arguments as Record<string, unknown>) }
        : {},
    status: isInvocationStatus(status) ? status : InvocationStatus.OK,
    source: typeof raw.source === "string" ? raw.source : "palette",
    macro: typeof raw.macro === "string" ? raw.macro : "",
  };
}

export function historyToWire(
  record: InvocationRecord,
): Record<string, unknown> {
  return {
    sequence: record.sequence,
    command_id: record.commandId,
    arguments: { ...record.arguments },
    status: record.status,
    source: record.source,
    macro: record.macro,
  };
}

export function validateHistory(
  records: readonly InvocationRecord[],
  limit = MAX_HISTORY,
): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  if (!Number.isInteger(limit) || limit < 1 || limit > MAX_HISTORY) {
    issues.push(
      validationIssue(
        "invalid_value",
        `History limit must be between 1 and ${MAX_HISTORY}`,
        "history.limit",
      ),
    );
  }
  if (records.length > limit) {
    issues.push(
      validationIssue(
        "too_many",
        "History exceeds its retention limit",
        "history.records",
      ),
    );
  }
  let previous = 0;
  records.forEach((record, index) => {
    const path = `history.records[${index}]`;
    if (!Number.isInteger(record.sequence) || record.sequence <= previous) {
      issues.push(
        validationIssue(
          "invalid_value",
          "History sequence must be strictly increasing",
          `${path}.sequence`,
        ),
      );
    } else {
      previous = record.sequence;
    }
    if (record.commandId.trim().length === 0) {
      issues.push(
        validationIssue(
          "invalid_id",
          "Command id cannot be blank",
          `${path}.command_id`,
        ),
      );
    }
  });
  return issues;
}

export function describeHistory(records: readonly InvocationRecord[]): string {
  if (records.length === 0) return "No commands have been run yet.";
  const unique = dedupeHistory(records).length;
  return `${records.length} invocations across ${unique} commands.`;
}
