import {
  CONFIDENCE_ORDER,
  CONFIDENCE_WEIGHT,
  FindingState,
  FINDING_STATE_ORDER,
  REMEDIATION_ORDER,
  REMEDIATION_WEIGHT,
  SEVERITY_ORDER,
  SEVERITY_WEIGHT,
  Severity,
  STATE_WEIGHT,
  Confidence,
  RemediationState,
  severityFromScore,
  type EvidenceKind,
  type FindingQuery,
  type SortField,
  type StudioStats,
} from "./types";
import { formatScore, severityBand } from "./cvss";

export interface Tone {
  fg: string;
  bg: string;
  border: string;
  accent: string;
  ink: string;
}

const SEVERITY_LABELS: Record<Severity, string> = {
  [Severity.Info]: "Info",
  [Severity.Low]: "Low",
  [Severity.Medium]: "Medium",
  [Severity.High]: "High",
  [Severity.Critical]: "Critical",
};

const SEVERITY_DESCRIPTIONS: Record<Severity, string> = {
  [Severity.Info]: "Context or hardening advice without direct risk.",
  [Severity.Low]: "Limited impact requiring specific conditions.",
  [Severity.Medium]: "Meaningful impact within a realistic threat model.",
  [Severity.High]: "Serious impact that warrants prompt remediation.",
  [Severity.Critical]: "Existential impact requiring immediate action.",
};

const SEVERITY_GLYPHS: Record<Severity, string> = {
  [Severity.Info]: "i",
  [Severity.Low]: "L",
  [Severity.Medium]: "M",
  [Severity.High]: "H",
  [Severity.Critical]: "C",
};

const SEVERITY_TONES: Record<Severity, Tone> = {
  [Severity.Info]: {
    fg: "var(--v6-severity-info-fg)",
    bg: "var(--v6-severity-info-bg)",
    border: "var(--v6-severity-info-border)",
    accent: "var(--v6-severity-info-accent)",
    ink: "#2563eb",
  },
  [Severity.Low]: {
    fg: "var(--v6-severity-low-fg)",
    bg: "var(--v6-severity-low-bg)",
    border: "var(--v6-severity-low-border)",
    accent: "var(--v6-severity-low-accent)",
    ink: "#0f766e",
  },
  [Severity.Medium]: {
    fg: "var(--v6-severity-medium-fg)",
    bg: "var(--v6-severity-medium-bg)",
    border: "var(--v6-severity-medium-border)",
    accent: "var(--v6-severity-medium-accent)",
    ink: "#b45309",
  },
  [Severity.High]: {
    fg: "var(--v6-severity-high-fg)",
    bg: "var(--v6-severity-high-bg)",
    border: "var(--v6-severity-high-border)",
    accent: "var(--v6-severity-high-accent)",
    ink: "#c2410c",
  },
  [Severity.Critical]: {
    fg: "var(--v6-severity-critical-fg)",
    bg: "var(--v6-severity-critical-bg)",
    border: "var(--v6-severity-critical-border)",
    accent: "var(--v6-severity-critical-accent)",
    ink: "#b91c1c",
  },
};

const STATE_LABELS: Record<FindingState, string> = {
  [FindingState.Draft]: "Draft",
  [FindingState.Triage]: "Triage",
  [FindingState.Validated]: "Validated",
  [FindingState.Reported]: "Reported",
  [FindingState.Duplicate]: "Duplicate",
  [FindingState.Rejected]: "Rejected",
  [FindingState.Archived]: "Archived",
};

const STATE_DESCRIPTIONS: Record<FindingState, string> = {
  [FindingState.Draft]: "Work in progress, not yet ready for review.",
  [FindingState.Triage]: "Queued for triage and prioritization.",
  [FindingState.Validated]: "Reproduced and confirmed by the team.",
  [FindingState.Reported]: "Delivered to the client or program.",
  [FindingState.Duplicate]: "Collapsed into another finding.",
  [FindingState.Rejected]: "Closed as not a valid finding.",
  [FindingState.Archived]: "Hidden from active views.",
};

const STATE_TONES: Record<FindingState, Tone> = {
  [FindingState.Draft]: {
    fg: "var(--v6-state-draft-fg)",
    bg: "var(--v6-state-draft-bg)",
    border: "var(--v6-state-draft-border)",
    accent: "var(--v6-state-draft-accent)",
    ink: "#64748b",
  },
  [FindingState.Triage]: {
    fg: "var(--v6-state-triage-fg)",
    bg: "var(--v6-state-triage-bg)",
    border: "var(--v6-state-triage-border)",
    accent: "var(--v6-state-triage-accent)",
    ink: "#2563eb",
  },
  [FindingState.Validated]: {
    fg: "var(--v6-state-validated-fg)",
    bg: "var(--v6-state-validated-bg)",
    border: "var(--v6-state-validated-border)",
    accent: "var(--v6-state-validated-accent)",
    ink: "#0f766e",
  },
  [FindingState.Reported]: {
    fg: "var(--v6-state-reported-fg)",
    bg: "var(--v6-state-reported-bg)",
    border: "var(--v6-state-reported-border)",
    accent: "var(--v6-state-reported-accent)",
    ink: "#7c3aed",
  },
  [FindingState.Duplicate]: {
    fg: "var(--v6-state-duplicate-fg)",
    bg: "var(--v6-state-duplicate-bg)",
    border: "var(--v6-state-duplicate-border)",
    accent: "var(--v6-state-duplicate-accent)",
    ink: "#a16207",
  },
  [FindingState.Rejected]: {
    fg: "var(--v6-state-rejected-fg)",
    bg: "var(--v6-state-rejected-bg)",
    border: "var(--v6-state-rejected-border)",
    accent: "var(--v6-state-rejected-accent)",
    ink: "#b91c1c",
  },
  [FindingState.Archived]: {
    fg: "var(--v6-state-archived-fg)",
    bg: "var(--v6-state-archived-bg)",
    border: "var(--v6-state-archived-border)",
    accent: "var(--v6-state-archived-accent)",
    ink: "#475569",
  },
};

const CONFIDENCE_LABELS: Record<Confidence, string> = {
  [Confidence.Speculative]: "Speculative",
  [Confidence.Low]: "Low",
  [Confidence.Medium]: "Medium",
  [Confidence.High]: "High",
  [Confidence.Confirmed]: "Confirmed",
};

const CONFIDENCE_DESCRIPTIONS: Record<Confidence, string> = {
  [Confidence.Speculative]: "A hypothesis that still needs verification.",
  [Confidence.Low]: "Weak signals suggest the issue may exist.",
  [Confidence.Medium]: "Partially reproduced with some uncertainty.",
  [Confidence.High]: "Reproduced reliably in a realistic setup.",
  [Confidence.Confirmed]: "Fully verified with a stable proof of concept.",
};

const CONFIDENCE_TONES: Record<Confidence, Tone> = {
  [Confidence.Speculative]: {
    fg: "var(--v6-confidence-speculative-fg)",
    bg: "var(--v6-confidence-speculative-bg)",
    border: "var(--v6-confidence-speculative-border)",
    accent: "var(--v6-confidence-speculative-accent)",
    ink: "#94a3b8",
  },
  [Confidence.Low]: {
    fg: "var(--v6-confidence-low-fg)",
    bg: "var(--v6-confidence-low-bg)",
    border: "var(--v6-confidence-low-border)",
    accent: "var(--v6-confidence-low-accent)",
    ink: "#b45309",
  },
  [Confidence.Medium]: {
    fg: "var(--v6-confidence-medium-fg)",
    bg: "var(--v6-confidence-medium-bg)",
    border: "var(--v6-confidence-medium-border)",
    accent: "var(--v6-confidence-medium-accent)",
    ink: "#2563eb",
  },
  [Confidence.High]: {
    fg: "var(--v6-confidence-high-fg)",
    bg: "var(--v6-confidence-high-bg)",
    border: "var(--v6-confidence-high-border)",
    accent: "var(--v6-confidence-high-accent)",
    ink: "#0f766e",
  },
  [Confidence.Confirmed]: {
    fg: "var(--v6-confidence-confirmed-fg)",
    bg: "var(--v6-confidence-confirmed-bg)",
    border: "var(--v6-confidence-confirmed-border)",
    accent: "var(--v6-confidence-confirmed-accent)",
    ink: "#15803d",
  },
};

const REMEDIATION_LABELS: Record<RemediationState, string> = {
  [RemediationState.Proposed]: "Proposed",
  [RemediationState.Accepted]: "Accepted",
  [RemediationState.InProgress]: "In progress",
  [RemediationState.Resolved]: "Resolved",
  [RemediationState.Deferred]: "Deferred",
  [RemediationState.WontFix]: "Won't fix",
};

const REMEDIATION_DESCRIPTIONS: Record<RemediationState, string> = {
  [RemediationState.Proposed]: "A fix has been suggested but not agreed.",
  [RemediationState.Accepted]: "The owner accepted the fix plan.",
  [RemediationState.InProgress]: "Implementation is underway.",
  [RemediationState.Resolved]: "The fix is deployed and verified.",
  [RemediationState.Deferred]: "Remediation is postponed to a later cycle.",
  [RemediationState.WontFix]: "The owner accepted the residual risk.",
};

const REMEDIATION_TONES: Record<RemediationState, Tone> = {
  [RemediationState.Proposed]: {
    fg: "var(--v6-remediation-proposed-fg)",
    bg: "var(--v6-remediation-proposed-bg)",
    border: "var(--v6-remediation-proposed-border)",
    accent: "var(--v6-remediation-proposed-accent)",
    ink: "#64748b",
  },
  [RemediationState.Accepted]: {
    fg: "var(--v6-remediation-accepted-fg)",
    bg: "var(--v6-remediation-accepted-bg)",
    border: "var(--v6-remediation-accepted-border)",
    accent: "var(--v6-remediation-accepted-accent)",
    ink: "#2563eb",
  },
  [RemediationState.InProgress]: {
    fg: "var(--v6-remediation-inprogress-fg)",
    bg: "var(--v6-remediation-inprogress-bg)",
    border: "var(--v6-remediation-inprogress-border)",
    accent: "var(--v6-remediation-inprogress-accent)",
    ink: "#b45309",
  },
  [RemediationState.Resolved]: {
    fg: "var(--v6-remediation-resolved-fg)",
    bg: "var(--v6-remediation-resolved-bg)",
    border: "var(--v6-remediation-resolved-border)",
    accent: "var(--v6-remediation-resolved-accent)",
    ink: "#15803d",
  },
  [RemediationState.Deferred]: {
    fg: "var(--v6-remediation-deferred-fg)",
    bg: "var(--v6-remediation-deferred-bg)",
    border: "var(--v6-remediation-deferred-border)",
    accent: "var(--v6-remediation-deferred-accent)",
    ink: "#a16207",
  },
  [RemediationState.WontFix]: {
    fg: "var(--v6-remediation-wontfix-fg)",
    bg: "var(--v6-remediation-wontfix-bg)",
    border: "var(--v6-remediation-wontfix-border)",
    accent: "var(--v6-remediation-wontfix-accent)",
    ink: "#b91c1c",
  },
};

const EVIDENCE_LABELS: Record<EvidenceKind, string> = {
  screenshot: "Screenshot",
  log: "Log",
  request: "Request",
  response: "Response",
  file: "File",
  link: "Link",
  note: "Note",
  pcap: "Capture",
  video: "Video",
};

const EVIDENCE_GLYPHS: Record<EvidenceKind, string> = {
  screenshot: "img",
  log: "log",
  request: "req",
  response: "res",
  file: "file",
  link: "url",
  note: "note",
  pcap: "pcap",
  video: "vid",
};

const SORT_LABELS: Record<SortField, string> = {
  updated: "Last updated",
  created: "Created",
  severity: "Severity",
  state: "Workflow state",
  cvss: "CVSS score",
  title: "Title",
  confidence: "Confidence",
};

const BASE_TONE: Tone = {
  fg: "var(--v6-tone-fg)",
  bg: "var(--v6-tone-bg)",
  border: "var(--v6-tone-border)",
  accent: "var(--v6-tone-accent)",
  ink: "#475569",
};

export function severityLabel(value: Severity): string {
  return SEVERITY_LABELS[value] ?? "Unknown";
}

export function severityDescription(value: Severity): string {
  return SEVERITY_DESCRIPTIONS[value] ?? "";
}

export function severityGlyph(value: Severity): string {
  return SEVERITY_GLYPHS[value] ?? "?";
}

export function severityTone(value: Severity): Tone {
  return SEVERITY_TONES[value] ?? BASE_TONE;
}

export function severityColor(value: Severity): string {
  return severityTone(value).fg;
}

export function severityHex(value: Severity): string {
  return severityTone(value).ink;
}

export function severityRank(value: Severity): number {
  return SEVERITY_WEIGHT[value] ?? 0;
}

export function severityFromRank(rank: number): Severity {
  const sorted = [...SEVERITY_ORDER].sort(
    (first, second) => SEVERITY_WEIGHT[first] - SEVERITY_WEIGHT[second],
  );
  const bounded = Math.max(0, Math.min(sorted.length - 1, Math.round(rank)));
  return sorted[bounded];
}

export function severityForScore(score: number): Severity {
  return severityFromScore(score);
}

export function severityForScoreLabel(score: number): string {
  return severityLabel(severityFromScore(score));
}

export function stateLabel(value: FindingState): string {
  return STATE_LABELS[value] ?? "Unknown";
}

export function stateDescription(value: FindingState): string {
  return STATE_DESCRIPTIONS[value] ?? "";
}

export function stateTone(value: FindingState): Tone {
  return STATE_TONES[value] ?? BASE_TONE;
}

export function stateColor(value: FindingState): string {
  return stateTone(value).fg;
}

export function stateHex(value: FindingState): string {
  return stateTone(value).ink;
}

export function stateRank(value: FindingState): number {
  return STATE_WEIGHT[value] ?? 0;
}

export function stateFromRank(rank: number): FindingState {
  const sorted = [...FINDING_STATE_ORDER].sort(
    (first, second) => STATE_WEIGHT[first] - STATE_WEIGHT[second],
  );
  const bounded = Math.max(0, Math.min(sorted.length - 1, Math.round(rank)));
  return sorted[bounded];
}

export function confidenceLabel(value: Confidence): string {
  return CONFIDENCE_LABELS[value] ?? "Unknown";
}

export function confidenceDescription(value: Confidence): string {
  return CONFIDENCE_DESCRIPTIONS[value] ?? "";
}

export function confidenceTone(value: Confidence): Tone {
  return CONFIDENCE_TONES[value] ?? BASE_TONE;
}

export function confidenceColor(value: Confidence): string {
  return confidenceTone(value).fg;
}

export function confidenceHex(value: Confidence): string {
  return confidenceTone(value).ink;
}

export function confidenceRank(value: Confidence): number {
  return CONFIDENCE_WEIGHT[value] ?? 0;
}

export function confidenceFromRank(rank: number): Confidence {
  const sorted = [...CONFIDENCE_ORDER].sort(
    (first, second) => CONFIDENCE_WEIGHT[first] - CONFIDENCE_WEIGHT[second],
  );
  const bounded = Math.max(0, Math.min(sorted.length - 1, Math.round(rank)));
  return sorted[bounded];
}

export function remediationLabel(value: RemediationState): string {
  return REMEDIATION_LABELS[value] ?? "Unknown";
}

export function remediationDescription(value: RemediationState): string {
  return REMEDIATION_DESCRIPTIONS[value] ?? "";
}

export function remediationTone(value: RemediationState): Tone {
  return REMEDIATION_TONES[value] ?? BASE_TONE;
}

export function remediationColor(value: RemediationState): string {
  return remediationTone(value).fg;
}

export function remediationHex(value: RemediationState): string {
  return remediationTone(value).ink;
}

export function remediationRank(value: RemediationState): number {
  return REMEDIATION_WEIGHT[value] ?? 0;
}

export function remediationFromRank(rank: number): RemediationState {
  const sorted = [...REMEDIATION_ORDER].sort(
    (first, second) => REMEDIATION_WEIGHT[first] - REMEDIATION_WEIGHT[second],
  );
  const bounded = Math.max(0, Math.min(sorted.length - 1, Math.round(rank)));
  return sorted[bounded];
}

export function evidenceLabel(value: EvidenceKind): string {
  return EVIDENCE_LABELS[value] ?? "Evidence";
}

export function evidenceGlyph(value: EvidenceKind): string {
  return EVIDENCE_GLYPHS[value] ?? "file";
}

export function sortFieldLabel(value: SortField): string {
  return SORT_LABELS[value] ?? String(value);
}

export function sortDirectionLabel(value: "asc" | "desc"): string {
  return value === "asc" ? "Ascending" : "Descending";
}

export function sortDirectionGlyph(value: "asc" | "desc"): string {
  return value === "asc" ? "\u2191" : "\u2193";
}

export function cvssBandLabel(score: number): string {
  return severityBand(score).label;
}

export function cvssBandColor(score: number): string {
  return severityColor(severityBand(score).severity);
}

export function formatCvss(score: number): string {
  return formatScore(score);
}

export function formatCvssWithBand(score: number): string {
  return `${formatScore(score)} ${cvssBandLabel(score)}`;
}

export function formatDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Unknown";
  return date.toISOString().slice(0, 10);
}

export function formatDateTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Unknown";
  return date.toISOString().replace("T", " ").slice(0, 19) + "Z";
}

export function formatRelativeTime(value: string, now = Date.now()): string {
  const date = new Date(value).getTime();
  if (Number.isNaN(date)) return "Unknown";
  const delta = Math.max(0, now - date);
  const minutes = Math.floor(delta / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 30) return `${days}d ago`;
  const months = Math.floor(days / 30);
  if (months < 12) return `${months}mo ago`;
  const years = Math.floor(months / 12);
  return `${years}y ago`;
}

export function formatNumber(value: number): string {
  if (!Number.isFinite(value)) return "0";
  return new Intl.NumberFormat("en-US").format(value);
}

export function formatPercent(value: number, digits = 0): string {
  if (!Number.isFinite(value)) return "0%";
  return `${(value * 100).toFixed(digits)}%`;
}

export function formatBytes(value: number): string {
  if (!Number.isFinite(value) || value <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  const exponent = Math.min(
    units.length - 1,
    Math.floor(Math.log(value) / Math.log(1024)),
  );
  const scaled = value / Math.pow(1024, exponent);
  return `${scaled.toFixed(exponent === 0 ? 0 : 1)} ${units[exponent]}`;
}

export function titleCase(value: string): string {
  return value
    .replace(/[_-]+/g, " ")
    .split(" ")
    .filter(Boolean)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase())
    .join(" ");
}

export function truncate(value: string, max: number): string {
  if (value.length <= max) return value;
  if (max <= 1) return "\u2026";
  return `${value.slice(0, max - 1)}\u2026`;
}

export function pluralize(
  count: number,
  singular: string,
  plural?: string,
): string {
  const word = count === 1 ? singular : (plural ?? `${singular}s`);
  return `${formatNumber(count)} ${word}`;
}

export function joinLabels(values: string[], fallback = "None"): string {
  if (values.length === 0) return fallback;
  return values.join(", ");
}

export function compactTags(values: string[], max = 3): string[] {
  if (values.length <= max) return values;
  return [...values.slice(0, max), `+${values.length - max}`];
}

export function uniqueStrings(values: string[]): string[] {
  const seen = new Set<string>();
  const result: string[] = [];
  for (const value of values) {
    const key = value.trim();
    if (!key || seen.has(key.toLowerCase())) continue;
    seen.add(key.toLowerCase());
    result.push(key);
  }
  return result;
}

export function normalizeTag(value: string): string {
  return value.trim().toLowerCase().replace(/\s+/g, "-");
}

export function tagsToLine(value: string): string[] {
  return uniqueStrings(
    value
      .split(/[,\n]/)
      .map((item) => normalizeTag(item))
      .filter(Boolean),
  );
}

export function csvEscape(value: string): string {
  if (/[",\n]/.test(value)) {
    return `"${value.replace(/"/g, '""')}"`;
  }
  return value;
}

export function querySummary(query: FindingQuery): string {
  const parts: string[] = [];
  if (query.text.trim()) parts.push(`"${query.text.trim()}"`);
  if (query.states.length) {
    parts.push(query.states.map((state) => stateLabel(state)).join(" / "));
  }
  if (query.severities.length) {
    parts.push(
      query.severities.map((severity) => severityLabel(severity)).join(" / "),
    );
  }
  if (query.confidences.length) {
    parts.push(
      query.confidences
        .map((confidence) => confidenceLabel(confidence))
        .join(" / "),
    );
  }
  if (query.tags.length)
    parts.push(query.tags.map((tag) => `#${tag}`).join(" "));
  if (query.assignee.trim()) parts.push(`@${query.assignee.trim()}`);
  if (query.dedupeKey.trim()) parts.push(`dup:${query.dedupeKey.trim()}`);
  parts.push(
    `${sortFieldLabel(query.sort)} ${sortDirectionLabel(query.direction)}`,
  );
  return parts.join(" \u00b7 ");
}

export function statsSummary(stats: StudioStats): string {
  return [
    pluralize(stats.total, "finding"),
    `${formatNumber(stats.validated)} validated`,
    `${formatNumber(stats.critical)} critical`,
    `${stats.averageCvss.toFixed(1)} avg CVSS`,
    `${formatNumber(stats.openRemediation)} open fixes`,
  ].join(" \u00b7 ");
}

export function severityDistribution(stats: StudioStats): Array<{
  severity: Severity;
  label: string;
  count: number;
  percent: number;
  color: string;
}> {
  const total = stats.total || 1;
  return SEVERITY_ORDER.map((severity) => {
    const count = stats.bySeverity[severity] ?? 0;
    return {
      severity,
      label: severityLabel(severity),
      count,
      percent: count / total,
      color: severityColor(severity),
    };
  });
}

export function stateDistribution(stats: StudioStats): Array<{
  state: FindingState;
  label: string;
  count: number;
  color: string;
}> {
  return FINDING_STATE_ORDER.map((state) => ({
    state,
    label: stateLabel(state),
    count: stats.byState[state] ?? 0,
    color: stateColor(state),
  }));
}

export function remediationProgress(
  steps: Array<{ state: RemediationState; done: boolean }>,
): { total: number; done: number; percent: number } {
  const total = steps.length;
  const done = steps.filter(
    (step) =>
      step.done ||
      step.state === RemediationState.Resolved ||
      step.state === RemediationState.WontFix,
  ).length;
  return { total, done, percent: total === 0 ? 0 : done / total };
}

export function healthLabel(percent: number): string {
  if (percent >= 0.85) return "Healthy";
  if (percent >= 0.5) return "In progress";
  if (percent > 0) return "At risk";
  return "Not started";
}

export function healthColor(percent: number): string {
  if (percent >= 0.85) return severityColor(Severity.Low);
  if (percent >= 0.5) return severityColor(Severity.Medium);
  if (percent > 0) return severityColor(Severity.High);
  return severityColor(Severity.Critical);
}

export function findingKeyLabel(key: string, id: string): string {
  if (key.trim()) return key.trim();
  if (id.trim()) return `F-${id.slice(0, 6).toUpperCase()}`;
  return "F-UNKNOWN";
}

export function assigneeLabel(value: string): string {
  return value.trim() ? value.trim() : "Unassigned";
}

export function emptyValueLabel(value: string, fallback = "Not set"): string {
  return value.trim() ? value.trim() : fallback;
}

export function cweLabel(values: string[]): string {
  return joinLabels(values, "No CWE");
}

export function cveLabel(values: string[]): string {
  return joinLabels(values, "No CVE");
}

export function assetLabel(values: string[]): string {
  if (values.length === 0) return "No assets";
  if (values.length === 1) return values[0];
  return `${values[0]} +${values.length - 1}`;
}

export function evidenceCountLabel(count: number): string {
  return pluralize(count, "evidence item");
}

export function reproductionCountLabel(count: number): string {
  return pluralize(count, "reproduction step");
}

export function remediationCountLabel(count: number): string {
  return pluralize(count, "remediation step");
}

export function toneStyle(tone: Tone): Record<string, string> {
  return {
    color: tone.fg,
    background: tone.bg,
    borderColor: tone.border,
    "--v6-tone-accent": tone.accent,
  };
}

export function severityStyle(value: Severity): Record<string, string> {
  return toneStyle(severityTone(value));
}

export function stateStyle(value: FindingState): Record<string, string> {
  return toneStyle(stateTone(value));
}

export function confidenceStyle(value: Confidence): Record<string, string> {
  return toneStyle(confidenceTone(value));
}

export function remediationStyle(
  value: RemediationState,
): Record<string, string> {
  return toneStyle(remediationTone(value));
}

export function statusCountsLabel(stats: StudioStats): string {
  return (
    `${stats.byState[FindingState.Validated]} validated, ` +
    `${stats.byState[FindingState.Reported]} reported, ` +
    `${stats.byState[FindingState.Duplicate]} duplicate`
  );
}

export function scoreSummaryLine(
  base: number,
  temporal: number,
  environmental: number,
): string {
  return (
    `Base ${formatScore(base)} \u00b7 Temporal ${formatScore(temporal)} ` +
    `\u00b7 Environmental ${formatScore(environmental)}`
  );
}

export function dedupeScoreLabel(score: number): string {
  if (score >= 0.85) return "Likely duplicate";
  if (score >= 0.6) return "Possible duplicate";
  if (score >= 0.35) return "Weak match";
  return "Unlikely match";
}

export function dedupeScoreColor(score: number): string {
  if (score >= 0.85) return severityColor(Severity.Critical);
  if (score >= 0.6) return severityColor(Severity.High);
  if (score >= 0.35) return severityColor(Severity.Medium);
  return severityColor(Severity.Low);
}
