import {
  AuditAction,
  AuditDraft,
  AuditEntry,
  AuditOutcome,
  MAX_AUDIT_ENTRIES,
  stableChecksum,
} from "./types";

export interface AuditLogState {
  entries: AuditEntry[];
  revision: number;
}

export function emptyAuditLog(): AuditLogState {
  return { entries: [], revision: 0 };
}

export function appendAudit(
  log: AuditLogState,
  draft: AuditDraft,
): { log: AuditLogState; entry: AuditEntry } {
  const sequence = log.entries.length + 1;
  const entry: AuditEntry = {
    sequence,
    action: draft.action,
    outcome: draft.outcome,
    adapterId: draft.adapterId ?? "",
    commandId: draft.commandId ?? "",
    message: draft.message ?? "",
    fields: { ...(draft.fields ?? {}) },
    revision: 1,
  };
  const entries = [...log.entries, entry].slice(-MAX_AUDIT_ENTRIES);
  return { log: { entries, revision: log.revision + 1 }, entry };
}

export function appendAuditMany(
  log: AuditLogState,
  drafts: readonly AuditDraft[],
): AuditLogState {
  return drafts.reduce(
    (current, draft) => appendAudit(current, draft).log,
    log,
  );
}

export function filterAudit(
  log: AuditLogState,
  adapterId: string,
): AuditEntry[] {
  return log.entries.filter((entry) => entry.adapterId === adapterId);
}

export function auditTail(log: AuditLogState, limit: number): AuditEntry[] {
  if (limit < 1) return [];
  return log.entries.slice(-limit);
}

export function auditByAction(
  log: AuditLogState,
  action: AuditAction,
): AuditEntry[] {
  return log.entries.filter((entry) => entry.action === action);
}

export function auditByOutcome(
  log: AuditLogState,
  outcome: AuditOutcome,
): AuditEntry[] {
  return log.entries.filter((entry) => entry.outcome === outcome);
}

export function auditDigest(log: AuditLogState): string {
  return stableChecksum(log.entries);
}

export function auditCounts(log: AuditLogState): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const entry of log.entries) {
    counts[entry.action] = (counts[entry.action] ?? 0) + 1;
  }
  return Object.fromEntries(
    Object.entries(counts).sort(([a], [b]) => a.localeCompare(b)),
  );
}

export function auditOutcomeCounts(log: AuditLogState): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const entry of log.entries) {
    counts[entry.outcome] = (counts[entry.outcome] ?? 0) + 1;
  }
  return counts;
}

export function formatAuditEntry(entry: AuditEntry): string {
  const parts = [
    `#${String(entry.sequence).padStart(4, "0")}`,
    entry.action,
    entry.outcome,
  ];
  if (entry.adapterId) parts.push(entry.adapterId);
  if (entry.commandId) parts.push(entry.commandId);
  if (entry.message) parts.push(entry.message);
  return parts.join(" ");
}

export function auditLines(log: AuditLogState, adapterId?: string): string[] {
  const entries =
    adapterId === undefined ? log.entries : filterAudit(log, adapterId);
  return entries.map((entry) => formatAuditEntry(entry));
}

export function auditAdapters(log: AuditLogState): string[] {
  return [
    ...new Set(log.entries.map((entry) => entry.adapterId).filter(Boolean)),
  ].sort();
}

export function lastAuditFor(
  log: AuditLogState,
  adapterId: string,
): AuditEntry | null {
  for (let index = log.entries.length - 1; index >= 0; index -= 1) {
    if (log.entries[index].adapterId === adapterId) return log.entries[index];
  }
  return null;
}

export function summarizeAudit(log: AuditLogState): string {
  if (log.entries.length === 0) return "No audit entries";
  const counts = auditOutcomeCounts(log);
  const parts = Object.entries(counts)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([outcome, count]) => `${outcome}=${count}`);
  return `${log.entries.length} entries (${parts.join(", ")})`;
}

export function restoreAuditLog(raw: unknown): AuditLogState {
  if (!Array.isArray(raw)) return emptyAuditLog();
  const entries: AuditEntry[] = raw.map((entry, index) => {
    const item = entry as Record<string, unknown>;
    return {
      sequence: Number(item.sequence ?? index + 1),
      action: String(item.action ?? "invoke") as AuditAction,
      outcome: String(item.outcome ?? "info") as AuditOutcome,
      adapterId: String(item.adapter_id ?? item.adapterId ?? ""),
      commandId: String(item.command_id ?? item.commandId ?? ""),
      message: String(item.message ?? ""),
      fields:
        typeof item.fields === "object" && item.fields !== null
          ? { ...(item.fields as Record<string, unknown>) }
          : {},
      revision: Number(item.revision ?? 1),
    };
  });
  return { entries, revision: entries.length };
}

export function auditSnapshot(log: AuditLogState): Record<string, unknown>[] {
  return log.entries.map((entry) => ({
    sequence: entry.sequence,
    action: entry.action,
    outcome: entry.outcome,
    adapter_id: entry.adapterId,
    command_id: entry.commandId,
    message: entry.message,
    fields: { ...entry.fields },
    revision: entry.revision,
  }));
}
