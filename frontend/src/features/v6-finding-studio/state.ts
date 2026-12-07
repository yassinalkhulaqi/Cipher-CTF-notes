import {
  CONFIDENCE_ORDER,
  CONFIDENCE_WEIGHT,
  DEFAULT_QUERY,
  FindingState,
  FINDING_STATE_ORDER,
  REMEDIATION_ORDER,
  REMEDIATION_WEIGHT,
  SEVERITY_ORDER,
  SEVERITY_WEIGHT,
  Severity,
  STATE_WEIGHT,
  WORKFLOW_TRANSITIONS,
  Confidence,
  RemediationState,
  compareConfidence,
  compareSeverity,
  compareState,
  isTerminal,
  nextInOrder,
  previousInOrder,
  transitionsFrom,
  type DedupeCandidate,
  type DedupeGroup,
  type DedupeMergeResult,
  type EvidenceLink,
  type Finding,
  type FindingDigest,
  type FindingPage,
  type FindingQuery,
  type QueryFacet,
  type QueryFacets,
  type RemediationStep,
  type ReproductionStep,
  type StudioNotice,
  type StudioStats,
  type WorkflowResult,
  type WorkflowTransition,
} from "./types";
import { emptyScore, scoreMetrics } from "./cvss";
import { normalizeTag } from "./format";

export type StudioView = "list" | "detail" | "cvss" | "dedupe";

export interface StudioState {
  findings: Finding[];
  query: FindingQuery;
  selectedId: string | null;
  selectedIds: string[];
  view: StudioView;
  busy: boolean;
  notice: StudioNotice | null;
  past: Finding[][];
  future: Finding[][];
  lastAction: string;
  revision: number;
}

export type StudioAction =
  | { type: "hydrate"; findings: Finding[]; query?: Partial<FindingQuery> }
  | { type: "query"; patch: Partial<FindingQuery> }
  | { type: "reset-query" }
  | { type: "select"; id: string | null }
  | { type: "toggle-select"; id: string }
  | { type: "clear-selection" }
  | { type: "set-view"; view: StudioView }
  | { type: "create"; finding: Finding }
  | { type: "update"; id: string; patch: Partial<Finding> }
  | { type: "delete"; id: string }
  | { type: "transition"; id: string; to: FindingState }
  | { type: "cvss"; id: string; score: Finding["cvss"] }
  | { type: "evidence-add"; id: string; evidence: EvidenceLink }
  | { type: "evidence-remove"; id: string; evidenceId: string }
  | { type: "reproduction-add"; id: string; step: ReproductionStep }
  | { type: "reproduction-update"; id: string; step: ReproductionStep }
  | { type: "reproduction-remove"; id: string; stepId: string }
  | { type: "remediation-add"; id: string; step: RemediationStep }
  | { type: "remediation-update"; id: string; step: RemediationStep }
  | { type: "remediation-remove"; id: string; stepId: string }
  | { type: "remediation-state"; id: string; value: RemediationState }
  | {
      type: "dedupe-merge";
      primaryId: string;
      duplicateIds: string[];
      keepEvidence: boolean;
      reason: string;
    }
  | { type: "notice"; notice: StudioNotice | null }
  | { type: "busy"; value: boolean }
  | { type: "undo" }
  | { type: "redo" }
  | { type: "reset" };

const HISTORY_LIMIT = 100;

export function nowIso(): string {
  return new Date().toISOString();
}

export function initialStudioState(findings: Finding[] = []): StudioState {
  return {
    findings: [...findings],
    query: normalizeQuery(DEFAULT_QUERY),
    selectedId: findings.length ? findings[0].id : null,
    selectedIds: [],
    view: "list",
    busy: false,
    notice: null,
    past: [],
    future: [],
    lastAction: "init",
    revision: 0,
  };
}

export function normalizeQuery(query: FindingQuery): FindingQuery {
  return {
    ...query,
    text: query.text ?? "",
    states: uniqueEnums(query.states ?? []),
    severities: uniqueEnums(query.severities ?? []),
    confidences: uniqueEnums(query.confidences ?? []),
    tags: uniqueTags(query.tags ?? []),
    assignee: query.assignee ?? "",
    dedupeKey: query.dedupeKey ?? "",
    page: Math.max(1, Math.round(query.page ?? 1)),
    perPage: Math.min(200, Math.max(1, Math.round(query.perPage ?? 25))),
    includeArchived: Boolean(query.includeArchived),
  };
}

function uniqueEnums<T extends string>(values: T[]): T[] {
  return Array.from(new Set(values));
}

function uniqueTags(values: string[]): string[] {
  return Array.from(new Set(values.map(normalizeTag).filter(Boolean)));
}

function withHistory(state: StudioState, findings: Finding[]): StudioState {
  const past = [...state.past, state.findings].slice(-HISTORY_LIMIT);
  return {
    ...state,
    findings,
    past,
    future: [],
    revision: state.revision + 1,
  };
}

function replaceFinding(
  findings: Finding[],
  id: string,
  update: (finding: Finding) => Finding,
): Finding[] {
  return findings.map((finding) =>
    finding.id === id ? update(finding) : finding,
  );
}

function touch(finding: Finding, patch: Partial<Finding>): Finding {
  return {
    ...finding,
    ...patch,
    updatedAt: nowIso(),
    revision: finding.revision + 1,
  };
}

function notice(
  kind: StudioNotice["kind"],
  message: string,
  detail = "",
): StudioNotice {
  return { kind, message, detail };
}

export function studioReducer(
  state: StudioState,
  action: StudioAction,
): StudioState {
  switch (action.type) {
    case "hydrate": {
      const query = action.query
        ? normalizeQuery({ ...state.query, ...action.query })
        : state.query;
      const findings = [...action.findings];
      return {
        ...state,
        findings,
        query,
        selectedId: findings.length ? findings[0].id : null,
        selectedIds: [],
        past: [],
        future: [],
        lastAction: "hydrate",
        revision: state.revision + 1,
      };
    }
    case "query":
      return {
        ...state,
        query: normalizeQuery({ ...state.query, ...action.patch }),
        lastAction: "query",
      };
    case "reset-query":
      return {
        ...state,
        query: normalizeQuery(DEFAULT_QUERY),
        lastAction: "reset-query",
      };
    case "select":
      return { ...state, selectedId: action.id, lastAction: "select" };
    case "toggle-select": {
      const exists = state.selectedIds.includes(action.id);
      return {
        ...state,
        selectedIds: exists
          ? state.selectedIds.filter((id) => id !== action.id)
          : [...state.selectedIds, action.id],
        lastAction: "toggle-select",
      };
    }
    case "clear-selection":
      return { ...state, selectedIds: [], lastAction: "clear-selection" };
    case "set-view":
      return { ...state, view: action.view, lastAction: "set-view" };
    case "create": {
      const findings = [action.finding, ...state.findings];
      const next = withHistory(state, findings);
      return {
        ...next,
        selectedId: action.finding.id,
        notice: notice("success", "Finding created", action.finding.title),
        lastAction: "create",
      };
    }
    case "update": {
      const findings = replaceFinding(state.findings, action.id, (finding) =>
        touch(finding, action.patch),
      );
      return {
        ...withHistory(state, findings),
        notice: notice("info", "Finding updated", action.id),
        lastAction: "update",
      };
    }
    case "delete": {
      const target = state.findings.find((item) => item.id === action.id);
      const findings = state.findings.filter((item) => item.id !== action.id);
      return {
        ...withHistory(state, findings),
        selectedId:
          state.selectedId === action.id
            ? findings.length
              ? findings[0].id
              : null
            : state.selectedId,
        selectedIds: state.selectedIds.filter((id) => id !== action.id),
        notice: notice("warning", "Finding deleted", target ? target.key : ""),
        lastAction: "delete",
      };
    }
    case "transition": {
      const target = state.findings.find((item) => item.id === action.id);
      if (!target) {
        return {
          ...state,
          notice: notice("error", "Finding not found", action.id),
        };
      }
      const result = evaluateTransition(target, action.to);
      if (!result.ok) {
        return {
          ...state,
          notice: notice("error", "Transition blocked", result.message),
        };
      }
      const findings = replaceFinding(state.findings, action.id, (finding) =>
        touch(finding, { state: action.to }),
      );
      return {
        ...withHistory(state, findings),
        notice: notice("success", result.message, action.id),
        lastAction: "transition",
      };
    }
    case "cvss": {
      const findings = replaceFinding(state.findings, action.id, (finding) =>
        touch(finding, {
          cvss: action.score,
          severity: action.score.severity,
        }),
      );
      return {
        ...withHistory(state, findings),
        notice: notice(
          "info",
          "CVSS updated",
          `${action.score.baseScore.toFixed(1)} base`,
        ),
        lastAction: "cvss",
      };
    }
    case "evidence-add": {
      const findings = replaceFinding(state.findings, action.id, (finding) =>
        touch(finding, { evidence: [...finding.evidence, action.evidence] }),
      );
      return {
        ...withHistory(state, findings),
        notice: notice("success", "Evidence attached", action.evidence.label),
        lastAction: "evidence-add",
      };
    }
    case "evidence-remove": {
      const findings = replaceFinding(state.findings, action.id, (finding) =>
        touch(finding, {
          evidence: finding.evidence.filter(
            (item) => item.id !== action.evidenceId,
          ),
        }),
      );
      return {
        ...withHistory(state, findings),
        lastAction: "evidence-remove",
      };
    }
    case "reproduction-add": {
      const findings = replaceFinding(state.findings, action.id, (finding) =>
        touch(finding, {
          reproduction: [...finding.reproduction, action.step],
        }),
      );
      return {
        ...withHistory(state, findings),
        notice: notice("success", "Step added", action.step.action),
        lastAction: "reproduction-add",
      };
    }
    case "reproduction-update": {
      const findings = replaceFinding(state.findings, action.id, (finding) =>
        touch(finding, {
          reproduction: finding.reproduction.map((step) =>
            step.id === action.step.id ? action.step : step,
          ),
        }),
      );
      return {
        ...withHistory(state, findings),
        lastAction: "reproduction-update",
      };
    }
    case "reproduction-remove": {
      const findings = replaceFinding(state.findings, action.id, (finding) =>
        touch(finding, {
          reproduction: finding.reproduction.filter(
            (step) => step.id !== action.stepId,
          ),
        }),
      );
      return {
        ...withHistory(state, findings),
        lastAction: "reproduction-remove",
      };
    }
    case "remediation-add": {
      const findings = replaceFinding(state.findings, action.id, (finding) =>
        touch(finding, {
          remediation: [...finding.remediation, action.step],
        }),
      );
      return {
        ...withHistory(state, findings),
        notice: notice("success", "Remediation added", action.step.title),
        lastAction: "remediation-add",
      };
    }
    case "remediation-update": {
      const findings = replaceFinding(state.findings, action.id, (finding) =>
        touch(finding, {
          remediation: finding.remediation.map((step) =>
            step.id === action.step.id ? action.step : step,
          ),
          remediationState: action.step.state,
        }),
      );
      return {
        ...withHistory(state, findings),
        lastAction: "remediation-update",
      };
    }
    case "remediation-remove": {
      const findings = replaceFinding(state.findings, action.id, (finding) =>
        touch(finding, {
          remediation: finding.remediation.filter(
            (step) => step.id !== action.stepId,
          ),
        }),
      );
      return {
        ...withHistory(state, findings),
        lastAction: "remediation-remove",
      };
    }
    case "remediation-state": {
      const findings = replaceFinding(state.findings, action.id, (finding) =>
        touch(finding, {
          remediationState: action.value,
          remediation: finding.remediation.map((step) => ({
            ...step,
            state: action.value,
            done:
              action.value === RemediationState.Resolved ||
              action.value === RemediationState.WontFix,
          })),
        }),
      );
      return {
        ...withHistory(state, findings),
        notice: notice("info", "Remediation updated", action.value),
        lastAction: "remediation-state",
      };
    }
    case "dedupe-merge": {
      const merged = mergeDuplicates(
        state.findings,
        action.primaryId,
        action.duplicateIds,
        action.keepEvidence,
      );
      return {
        ...withHistory(state, merged.findings),
        selectedId: merged.result.primaryId,
        selectedIds: [],
        notice: notice(
          "success",
          `Merged ${merged.result.mergedIds.length} duplicate(s)`,
          action.reason,
        ),
        lastAction: "dedupe-merge",
      };
    }
    case "notice":
      return { ...state, notice: action.notice, lastAction: "notice" };
    case "busy":
      return { ...state, busy: action.value, lastAction: "busy" };
    case "undo": {
      if (state.past.length === 0) return state;
      const previous = state.past[state.past.length - 1];
      const past = state.past.slice(0, -1);
      return {
        ...state,
        findings: previous,
        past,
        future: [state.findings, ...state.future].slice(0, HISTORY_LIMIT),
        notice: notice("info", "Undo applied"),
        lastAction: "undo",
        revision: state.revision + 1,
      };
    }
    case "redo": {
      if (state.future.length === 0) return state;
      const next = state.future[0];
      const future = state.future.slice(1);
      return {
        ...state,
        findings: next,
        past: [...state.past, state.findings].slice(-HISTORY_LIMIT),
        future,
        notice: notice("info", "Redo applied"),
        lastAction: "redo",
        revision: state.revision + 1,
      };
    }
    case "reset":
      return initialStudioState();
    default:
      return state;
  }
}

export function canUndo(state: StudioState): boolean {
  return state.past.length > 0;
}

export function canRedo(state: StudioState): boolean {
  return state.future.length > 0;
}

export function historyDepth(state: StudioState): {
  undo: number;
  redo: number;
} {
  return { undo: state.past.length, redo: state.future.length };
}

export function findingById(
  findings: Finding[],
  id: string | null,
): Finding | null {
  if (!id) return null;
  return findings.find((finding) => finding.id === id) ?? null;
}

export function toDigest(finding: Finding): FindingDigest {
  return {
    id: finding.id,
    key: finding.key,
    title: finding.title,
    severity: finding.severity,
    state: finding.state,
    confidence: finding.confidence,
    cvssScore: finding.cvss.baseScore,
    cvssVector: finding.cvss.vector,
    tags: [...finding.tags],
    assetCount: finding.assets.length,
    evidenceCount: finding.evidence.length,
    remediationState: finding.remediationState,
    assignee: finding.assignee,
    dedupeKey: dedupeKeyForFinding(finding),
    updatedAt: finding.updatedAt,
  };
}

export function dedupeKeyForFinding(finding: Finding): string {
  if (finding.dedupeKey.trim()) return normalizeTag(finding.dedupeKey);
  const asset = finding.assets[0] ?? "generic";
  return normalizeTag(`${finding.title}-${asset}`);
}

export function titleTokens(title: string): string[] {
  return title
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, " ")
    .split(/\s+/)
    .filter((token) => token.length > 2);
}

export function tokenOverlap(first: string, second: string): number {
  const a = new Set(titleTokens(first));
  const b = new Set(titleTokens(second));
  if (a.size === 0 || b.size === 0) return 0;
  let shared = 0;
  for (const token of a) {
    if (b.has(token)) shared += 1;
  }
  return shared / Math.max(a.size, b.size);
}

export function dedupeScore(finding: Finding, other: Finding): number {
  if (finding.id === other.id) return 0;
  let score = 0;
  if (dedupeKeyForFinding(finding) === dedupeKeyForFinding(other)) {
    score += 0.5;
  }
  score += tokenOverlap(finding.title, other.title) * 0.3;
  if (
    finding.cwe.length > 0 &&
    finding.cwe.some((code) => other.cwe.includes(code))
  ) {
    score += 0.1;
  }
  if (
    finding.assets.length > 0 &&
    finding.assets.some((asset) => other.assets.includes(asset))
  ) {
    score += 0.1;
  }
  return Math.min(1, Math.round(score * 100) / 100);
}

export function suggestDedupe(
  finding: Finding,
  findings: Finding[],
): DedupeCandidate[] {
  return findings
    .filter((other) => other.id !== finding.id)
    .map((other) => {
      const score = dedupeScore(finding, other);
      return {
        id: other.id,
        key: other.key,
        title: other.title,
        score,
        reason: dedupeReason(finding, other),
        dedupeKey: dedupeKeyForFinding(other),
        severity: other.severity,
        state: other.state,
      } as DedupeCandidate;
    })
    .filter((candidate) => candidate.score >= 0.35)
    .sort((first, second) => second.score - first.score);
}

function dedupeReason(finding: Finding, other: Finding): string {
  const reasons: string[] = [];
  if (dedupeKeyForFinding(finding) === dedupeKeyForFinding(other)) {
    reasons.push("same dedupe key");
  }
  const overlap = tokenOverlap(finding.title, other.title);
  if (overlap > 0) reasons.push(`${Math.round(overlap * 100)}% title overlap`);
  if (finding.cwe.some((code) => other.cwe.includes(code))) {
    reasons.push("shared CWE");
  }
  if (finding.assets.some((asset) => other.assets.includes(asset))) {
    reasons.push("shared asset");
  }
  return reasons.length ? reasons.join(", ") : "weak similarity";
}

export function buildDedupeGroups(findings: Finding[]): DedupeGroup[] {
  const buckets = new Map<string, Finding[]>();
  for (const finding of findings) {
    const key = dedupeKeyForFinding(finding);
    const bucket = buckets.get(key);
    if (bucket) bucket.push(finding);
    else buckets.set(key, [finding]);
  }
  const groups: DedupeGroup[] = [];
  for (const [key, bucket] of buckets) {
    if (bucket.length < 2) continue;
    const sorted = [...bucket].sort((first, second) => {
      const severity = compareSeverity(second.severity, first.severity);
      if (severity !== 0) return severity;
      return second.updatedAt.localeCompare(first.updatedAt);
    });
    const primary = sorted[0];
    groups.push({
      key,
      title: primary.title,
      primaryId: primary.id,
      count: sorted.length,
      candidates: sorted.slice(1).map((finding) => ({
        id: finding.id,
        key: finding.key,
        title: finding.title,
        score: dedupeScore(primary, finding),
        reason: dedupeReason(primary, finding),
        dedupeKey: key,
        severity: finding.severity,
        state: finding.state,
      })),
    });
  }
  return groups.sort((first, second) => second.count - first.count);
}

export function mergeDuplicates(
  findings: Finding[],
  primaryId: string,
  duplicateIds: string[],
  keepEvidence: boolean,
): { findings: Finding[]; result: DedupeMergeResult } {
  const primary = findings.find((finding) => finding.id === primaryId);
  if (!primary) {
    return {
      findings,
      result: {
        primaryId,
        mergedIds: [],
        evidenceCount: 0,
        state: FindingState.Draft,
      },
    };
  }
  const duplicates = findings.filter(
    (finding) => duplicateIds.includes(finding.id) && finding.id !== primaryId,
  );
  const merged = duplicates.reduce<Finding>((accumulator, duplicate) => {
    if (!keepEvidence) return accumulator;
    return {
      ...accumulator,
      evidence: [...accumulator.evidence, ...duplicate.evidence],
      reproduction: [...accumulator.reproduction, ...duplicate.reproduction],
      references: [...accumulator.references, ...duplicate.references],
    };
  }, primary);
  const combined: Finding = {
    ...merged,
    tags: Array.from(
      new Set([...primary.tags, ...duplicates.flatMap((item) => item.tags)]),
    ),
    assets: Array.from(
      new Set([
        ...primary.assets,
        ...duplicates.flatMap((item) => item.assets),
      ]),
    ),
    cwe: Array.from(
      new Set([...primary.cwe, ...duplicates.flatMap((item) => item.cwe)]),
    ),
    cve: Array.from(
      new Set([...primary.cve, ...duplicates.flatMap((item) => item.cve)]),
    ),
    state: primary.state,
    updatedAt: nowIso(),
    revision: primary.revision + 1,
  };
  const nextFindings = findings
    .filter((finding) => !duplicates.some((item) => item.id === finding.id))
    .map((finding) => (finding.id === primaryId ? combined : finding));
  return {
    findings: nextFindings,
    result: {
      primaryId,
      mergedIds: duplicates.map((item) => item.id),
      evidenceCount: combined.evidence.length,
      state: combined.state,
    },
  };
}

export function evaluateTransition(
  finding: Finding,
  to: FindingState,
): WorkflowResult {
  const transition = WORKFLOW_TRANSITIONS.find(
    (item) => item.from === finding.state && item.to === to,
  );
  if (!transition) {
    return {
      ok: false,
      state: finding.state,
      message: `Cannot move from ${finding.state} to ${to}`,
      blockers: ["Transition not permitted by workflow"],
    };
  }
  const blockers = transitionBlockers(finding, transition);
  if (blockers.length > 0) {
    return {
      ok: false,
      state: finding.state,
      message: transition.label + " is blocked",
      blockers,
    };
  }
  return {
    ok: true,
    state: to,
    message: transition.label,
    blockers: [],
  };
}

export function transitionBlockers(
  finding: Finding,
  transition: WorkflowTransition,
): string[] {
  const blockers: string[] = [];
  for (const requirement of transition.requires) {
    switch (requirement) {
      case "title":
        if (!finding.title.trim()) blockers.push("A title is required");
        break;
      case "severity":
        if (finding.severity === Severity.Info) {
          blockers.push("Assign a severity above info");
        }
        break;
      case "reproduction":
        if (finding.reproduction.length === 0) {
          blockers.push("Add at least one reproduction step");
        }
        break;
      case "evidence":
        if (finding.evidence.length === 0) {
          blockers.push("Attach at least one piece of evidence");
        }
        break;
      case "remediation":
        if (finding.remediation.length === 0) {
          blockers.push("Add at least one remediation step");
        }
        break;
      case "dedupeKey":
        if (!dedupeKeyForFinding(finding)) {
          blockers.push("A dedupe key is required");
        }
        break;
      default:
        break;
    }
  }
  return blockers;
}

export function availableTransitions(finding: Finding): WorkflowTransition[] {
  return transitionsFrom(finding.state).filter(
    (transition) => transitionBlockers(finding, transition).length === 0,
  );
}

export function allTransitions(finding: Finding): Array<{
  transition: WorkflowTransition;
  blockers: string[];
  enabled: boolean;
}> {
  return transitionsFrom(finding.state).map((transition) => {
    const blockers = transitionBlockers(finding, transition);
    return { transition, blockers, enabled: blockers.length === 0 };
  });
}

export function nextState(finding: Finding): FindingState | null {
  const allowed = availableTransitions(finding).filter(
    (transition) => !transition.danger,
  );
  return allowed.length ? allowed[0].to : null;
}

export function previousState(finding: Finding): FindingState | null {
  const incoming = WORKFLOW_TRANSITIONS.filter(
    (transition) => transition.to === finding.state,
  );
  return incoming.length ? incoming[0].from : null;
}

export function cycleState(
  finding: Finding,
  direction: "forward" | "backward",
): FindingState {
  if (direction === "forward") {
    return nextInOrder(FINDING_STATE_ORDER, finding.state);
  }
  return previousInOrder(FINDING_STATE_ORDER, finding.state);
}

export function cycleSeverity(
  severity: Severity,
  direction: "up" | "down",
): Severity {
  return direction === "up"
    ? nextInOrder(SEVERITY_ORDER, severity)
    : previousInOrder(SEVERITY_ORDER, severity);
}

export function cycleConfidence(
  confidence: Confidence,
  direction: "up" | "down",
): Confidence {
  return direction === "up"
    ? nextInOrder(CONFIDENCE_ORDER, confidence)
    : previousInOrder(CONFIDENCE_ORDER, confidence);
}

export function cycleRemediation(
  value: RemediationState,
  direction: "forward" | "backward",
): RemediationState {
  return direction === "forward"
    ? nextInOrder(REMEDIATION_ORDER, value)
    : previousInOrder(REMEDIATION_ORDER, value);
}

export function matchesQuery(finding: Finding, query: FindingQuery): boolean {
  if (!query.includeArchived && finding.state === FindingState.Archived) {
    return false;
  }
  if (query.states.length && !query.states.includes(finding.state)) {
    return false;
  }
  if (query.severities.length && !query.severities.includes(finding.severity)) {
    return false;
  }
  if (
    query.confidences.length &&
    !query.confidences.includes(finding.confidence)
  ) {
    return false;
  }
  if (query.tags.length) {
    const tags = finding.tags.map(normalizeTag);
    if (!query.tags.every((tag) => tags.includes(normalizeTag(tag)))) {
      return false;
    }
  }
  if (
    query.assignee.trim() &&
    finding.assignee.toLowerCase() !== query.assignee.trim().toLowerCase()
  ) {
    return false;
  }
  if (
    query.dedupeKey.trim() &&
    dedupeKeyForFinding(finding) !== normalizeTag(query.dedupeKey)
  ) {
    return false;
  }
  const text = query.text.trim().toLowerCase();
  if (!text) return true;
  const haystack = [
    finding.key,
    finding.title,
    finding.summary,
    finding.description,
    finding.assignee,
    finding.reporter,
    finding.impact,
    finding.likelihood,
    finding.notes,
    ...finding.tags,
    ...finding.assets,
    ...finding.cwe,
    ...finding.cve,
  ]
    .join(" ")
    .toLowerCase();
  return text.split(/\s+/).every((token) => haystack.includes(token));
}

export function filterFindings(
  findings: Finding[],
  query: FindingQuery,
): Finding[] {
  return findings.filter((finding) => matchesQuery(finding, query));
}

export function sortFindings(
  findings: Finding[],
  sort: FindingQuery["sort"],
  direction: FindingQuery["direction"],
): Finding[] {
  const factor = direction === "asc" ? 1 : -1;
  const sorted = [...findings].sort((first, second) => {
    let result = 0;
    switch (sort) {
      case "severity":
        result = compareSeverity(first.severity, second.severity);
        break;
      case "state":
        result = compareState(first.state, second.state);
        break;
      case "confidence":
        result = compareConfidence(first.confidence, second.confidence);
        break;
      case "cvss":
        result = first.cvss.baseScore - second.cvss.baseScore;
        break;
      case "title":
        result = first.title.localeCompare(second.title);
        break;
      case "created":
        result = first.createdAt.localeCompare(second.createdAt);
        break;
      case "updated":
      default:
        result = first.updatedAt.localeCompare(second.updatedAt);
        break;
    }
    if (result === 0) result = first.id.localeCompare(second.id);
    return result * factor;
  });
  return sorted;
}

export function paginate<T>(
  items: T[],
  page: number,
  perPage: number,
): { items: T[]; page: number; pageCount: number; total: number } {
  const total = items.length;
  const pageCount = Math.max(1, Math.ceil(total / perPage));
  const bounded = Math.min(pageCount, Math.max(1, page));
  const start = (bounded - 1) * perPage;
  return {
    items: items.slice(start, start + perPage),
    page: bounded,
    pageCount,
    total,
  };
}

export function computeFacets(findings: Finding[]): QueryFacets {
  const states = facetValues(findings, (finding) => finding.state);
  const severities = facetValues(findings, (finding) => finding.severity);
  const confidences = facetValues(findings, (finding) => finding.confidence);
  const tags = new Map<string, number>();
  const assignees = new Map<string, number>();
  for (const finding of findings) {
    for (const tag of finding.tags) {
      const key = normalizeTag(tag);
      tags.set(key, (tags.get(key) ?? 0) + 1);
    }
    const assignee = finding.assignee.trim() || "unassigned";
    assignees.set(assignee, (assignees.get(assignee) ?? 0) + 1);
  }
  const toFacets = (
    map: Map<string, number>,
    labeler: (value: string) => string,
  ): QueryFacet[] =>
    Array.from(map.entries())
      .map(([value, count]) => ({
        key: value,
        label: labeler(value),
        value,
        count,
        active: false,
      }))
      .sort((first, second) => second.count - first.count);
  return {
    states: toFacets(states, (value) => value),
    severities: toFacets(severities, (value) => value),
    confidences: toFacets(confidences, (value) => value),
    tags: toFacets(tags, (value) => `#${value}`),
    assignees: toFacets(assignees, (value) => value),
  };
}

function facetValues(
  findings: Finding[],
  selector: (finding: Finding) => string,
): Map<string, number> {
  const map = new Map<string, number>();
  for (const finding of findings) {
    const key = selector(finding);
    map.set(key, (map.get(key) ?? 0) + 1);
  }
  return map;
}

export function applyFacetState(
  facets: QueryFacets,
  query: FindingQuery,
): QueryFacets {
  const mark = (items: QueryFacet[], active: string[]): QueryFacet[] =>
    items.map((item) => ({ ...item, active: active.includes(item.value) }));
  return {
    states: mark(facets.states, query.states),
    severities: mark(facets.severities, query.severities),
    confidences: mark(facets.confidences, query.confidences),
    tags: mark(facets.tags, query.tags.map(normalizeTag)),
    assignees: mark(facets.assignees, [query.assignee]),
  };
}

export function computeStats(findings: Finding[]): StudioStats {
  const bySeverity: Record<Severity, number> = {
    [Severity.Info]: 0,
    [Severity.Low]: 0,
    [Severity.Medium]: 0,
    [Severity.High]: 0,
    [Severity.Critical]: 0,
  };
  const byState: Record<FindingState, number> = {
    [FindingState.Draft]: 0,
    [FindingState.Triage]: 0,
    [FindingState.Validated]: 0,
    [FindingState.Reported]: 0,
    [FindingState.Duplicate]: 0,
    [FindingState.Rejected]: 0,
    [FindingState.Archived]: 0,
  };
  let cvssTotal = 0;
  let openRemediation = 0;
  for (const finding of findings) {
    bySeverity[finding.severity] += 1;
    byState[finding.state] += 1;
    cvssTotal += finding.cvss.baseScore;
    if (
      finding.remediationState !== RemediationState.Resolved &&
      finding.remediationState !== RemediationState.WontFix
    ) {
      openRemediation += finding.remediation.filter(
        (step) => !step.done,
      ).length;
    }
  }
  return {
    total: findings.length,
    bySeverity,
    byState,
    validated: byState[FindingState.Validated],
    reported: byState[FindingState.Reported],
    duplicates: byState[FindingState.Duplicate],
    critical: bySeverity[Severity.Critical],
    averageCvss: findings.length ? cvssTotal / findings.length : 0,
    openRemediation,
  };
}

export function selectFinding(state: StudioState): Finding | null {
  return findingById(state.findings, state.selectedId);
}

export function selectFiltered(state: StudioState): Finding[] {
  return filterFindings(state.findings, state.query);
}

export function selectSorted(state: StudioState): Finding[] {
  return sortFindings(
    selectFiltered(state),
    state.query.sort,
    state.query.direction,
  );
}

export function selectPage(state: StudioState): FindingPage {
  const filtered = selectFiltered(state);
  const sorted = sortFindings(
    filtered,
    state.query.sort,
    state.query.direction,
  );
  const paginated = paginate(sorted, state.query.page, state.query.perPage);
  const baseFacets = computeFacets(
    state.query.includeArchived
      ? state.findings
      : state.findings.filter((finding) => !isTerminal(finding.state)),
  );
  return {
    items: paginated.items.map(toDigest),
    total: paginated.total,
    page: paginated.page,
    perPage: state.query.perPage,
    pageCount: paginated.pageCount,
    facets: applyFacetState(baseFacets, state.query),
  };
}

export function selectStats(state: StudioState): StudioStats {
  return computeStats(state.findings);
}

export function selectDedupeGroups(state: StudioState): DedupeGroup[] {
  return buildDedupeGroups(state.findings);
}

export function selectDedupeCandidates(state: StudioState): DedupeCandidate[] {
  const finding = selectFinding(state);
  if (!finding) return [];
  return suggestDedupe(finding, state.findings);
}

export function selectTransitions(state: StudioState): Array<{
  transition: WorkflowTransition;
  blockers: string[];
  enabled: boolean;
}> {
  const finding = selectFinding(state);
  return finding ? allTransitions(finding) : [];
}

export function selectCanUndo(state: StudioState): boolean {
  return canUndo(state);
}

export function selectCanRedo(state: StudioState): boolean {
  return canRedo(state);
}

export interface CreateFindingOptions {
  id: string;
  key: string;
  title: string;
  summary?: string;
  description?: string;
  severity?: Severity;
  confidence?: Confidence;
  vector?: string;
  tags?: string[];
  assets?: string[];
  cwe?: string[];
  cve?: string[];
  assignee?: string;
  reporter?: string;
  dedupeKey?: string;
  state?: FindingState;
}

export function createFinding(input: CreateFindingOptions): Finding {
  const timestamp = nowIso();
  const score = input.vector
    ? scoreMetrics(scoreVectorMetrics(input.vector))
    : emptyScore();
  const severity = input.severity ?? score.severity;
  const tags = Array.from(
    new Set((input.tags ?? []).map(normalizeTag).filter(Boolean)),
  );
  return {
    id: input.id,
    key: input.key,
    title: input.title,
    summary: input.summary ?? "",
    description: input.description ?? "",
    state: input.state ?? FindingState.Draft,
    severity,
    confidence: input.confidence ?? Confidence.Medium,
    cvss: score,
    cwe: input.cwe ?? [],
    cve: input.cve ?? [],
    tags,
    assets: input.assets ?? [],
    evidence: [],
    reproduction: [],
    remediation: [],
    remediationState: RemediationState.Proposed,
    references: [],
    assignee: input.assignee ?? "",
    reporter: input.reporter ?? "",
    impact: "",
    likelihood: "",
    notes: "",
    dedupeKey: input.dedupeKey ?? "",
    dedupeGroup: "",
    createdAt: timestamp,
    updatedAt: timestamp,
    revision: 1,
  };
}

function scoreVectorMetrics(vector: string) {
  const parsed = parseVectorForCreation(vector);
  return parsed;
}

function parseVectorForCreation(
  vector: string,
): ReturnType<typeof emptyScore>["metrics"] {
  const fallback = emptyScore().metrics;
  if (!vector.trim()) return fallback;
  const parts = vector.trim().toUpperCase().split("/");
  const metrics = { ...fallback };
  for (const part of parts) {
    const [key, code] = part.split(":");
    if (!key || !code) continue;
    const mapping: Record<string, keyof typeof metrics> = {
      AV: "attackVector",
      AC: "attackComplexity",
      PR: "privilegesRequired",
      UI: "userInteraction",
      S: "scope",
      C: "confidentiality",
      I: "integrity",
      A: "availability",
      E: "exploitCodeMaturity",
      RL: "remediationLevel",
      RC: "reportConfidence",
      CR: "confidentialityRequirement",
      IR: "integrityRequirement",
      AR: "availabilityRequirement",
      MAV: "modifiedAttackVector",
      MAC: "modifiedAttackComplexity",
      MPR: "modifiedPrivilegesRequired",
      MUI: "modifiedUserInteraction",
      MS: "modifiedScope",
      MC: "modifiedConfidentiality",
      MI: "modifiedIntegrity",
      MA: "modifiedAvailability",
    };
    const metricKey = mapping[key];
    if (metricKey) {
      (metrics as unknown as Record<string, string>)[metricKey] = code;
    }
  }
  return metrics;
}

export function summaryForState(state: StudioState): string {
  const stats = computeStats(state.findings);
  return `${stats.total} findings, ${stats.validated} validated, ${stats.openRemediation} open fixes`;
}

export function defaultQueryFor(
  state: FindingState | null,
  severity: Severity | null,
): FindingQuery {
  return normalizeQuery({
    ...DEFAULT_QUERY,
    states: state ? [state] : [],
    severities: severity ? [severity] : [],
  });
}

export function toggleStateFilter(
  query: FindingQuery,
  value: FindingState,
): Partial<FindingQuery> {
  const exists = query.states.includes(value);
  return {
    states: exists
      ? query.states.filter((item) => item !== value)
      : [...query.states, value],
    page: 1,
  };
}

export function toggleSeverityFilter(
  query: FindingQuery,
  value: Severity,
): Partial<FindingQuery> {
  const exists = query.severities.includes(value);
  return {
    severities: exists
      ? query.severities.filter((item) => item !== value)
      : [...query.severities, value],
    page: 1,
  };
}

export function toggleConfidenceFilter(
  query: FindingQuery,
  value: Confidence,
): Partial<FindingQuery> {
  const exists = query.confidences.includes(value);
  return {
    confidences: exists
      ? query.confidences.filter((item) => item !== value)
      : [...query.confidences, value],
    page: 1,
  };
}

export function toggleTagFilter(
  query: FindingQuery,
  value: string,
): Partial<FindingQuery> {
  const key = normalizeTag(value);
  const exists = query.tags.includes(key);
  return {
    tags: exists
      ? query.tags.filter((item) => item !== key)
      : [...query.tags, key],
    page: 1,
  };
}

export function isSelectionEmpty(state: StudioState): boolean {
  return state.selectedIds.length === 0;
}

export function selectedFindings(state: StudioState): Finding[] {
  return state.findings.filter((finding) =>
    state.selectedIds.includes(finding.id),
  );
}

export function severityCounts(findings: Finding[]): Array<[Severity, number]> {
  return SEVERITY_ORDER.map((severity) => [
    severity,
    findings.filter((finding) => finding.severity === severity).length,
  ]);
}

export function applyBulkState(
  findings: Finding[],
  ids: string[],
  value: FindingState,
): Finding[] {
  return findings.map((finding) =>
    ids.includes(finding.id)
      ? {
          ...finding,
          state: value,
          updatedAt: nowIso(),
          revision: finding.revision + 1,
        }
      : finding,
  );
}

export function applyBulkRemediation(
  findings: Finding[],
  ids: string[],
  value: RemediationState,
): Finding[] {
  return findings.map((finding) =>
    ids.includes(finding.id)
      ? {
          ...finding,
          remediationState: value,
          updatedAt: nowIso(),
          revision: finding.revision + 1,
        }
      : finding,
  );
}

export function sortByWorkflow(findings: Finding[]): Finding[] {
  return [...findings].sort((first, second) => {
    const state = STATE_WEIGHT[first.state] - STATE_WEIGHT[second.state];
    if (state !== 0) return state;
    return second.updatedAt.localeCompare(first.updatedAt);
  });
}

export function sortByRisk(findings: Finding[]): Finding[] {
  return [...findings].sort((first, second) => {
    const severity =
      SEVERITY_WEIGHT[second.severity] - SEVERITY_WEIGHT[first.severity];
    if (severity !== 0) return severity;
    return second.cvss.baseScore - first.cvss.baseScore;
  });
}

export function countOverdue(findings: Finding[], now = Date.now()): number {
  return findings.reduce((total, finding) => {
    return (
      total +
      finding.remediation.filter((step) => {
        if (step.done || !step.dueAt) return false;
        const due = new Date(step.dueAt).getTime();
        return Number.isFinite(due) && due < now;
      }).length
    );
  }, 0);
}

export function remediationWeightFor(value: RemediationState): number {
  return REMEDIATION_WEIGHT[value] ?? 0;
}

export function stateWeightFor(value: FindingState): number {
  return STATE_WEIGHT[value] ?? 0;
}

export function confidenceWeightFor(value: Confidence): number {
  return CONFIDENCE_WEIGHT[value] ?? 0;
}
