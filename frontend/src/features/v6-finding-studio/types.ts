export enum Severity {
  Info = "info",
  Low = "low",
  Medium = "medium",
  High = "high",
  Critical = "critical",
}

export enum FindingState {
  Draft = "draft",
  Triage = "triage",
  Validated = "validated",
  Reported = "reported",
  Duplicate = "duplicate",
  Rejected = "rejected",
  Archived = "archived",
}

export enum Confidence {
  Speculative = "speculative",
  Low = "low",
  Medium = "medium",
  High = "high",
  Confirmed = "confirmed",
}

export enum RemediationState {
  Proposed = "proposed",
  Accepted = "accepted",
  InProgress = "in_progress",
  Resolved = "resolved",
  Deferred = "deferred",
  WontFix = "wont_fix",
}

export enum CvssVersion {
  V30 = "3.0",
  V31 = "3.1",
}

export type AttackVector = "N" | "A" | "L" | "P";
export type AttackComplexity = "L" | "H";
export type PrivilegesRequired = "N" | "L" | "H";
export type UserInteraction = "N" | "R";
export type Scope = "U" | "C";
export type CiaImpact = "N" | "L" | "H";
export type ExploitCodeMaturity = "X" | "U" | "P" | "F" | "H";
export type RemediationLevel = "X" | "U" | "W" | "T" | "O";
export type ReportConfidence = "X" | "U" | "R" | "C";
export type SecurityRequirement = "X" | "L" | "M" | "H";
export type ModifiedAttackVector = AttackVector | "X";
export type ModifiedAttackComplexity = AttackComplexity | "X";
export type ModifiedPrivilegesRequired = PrivilegesRequired | "X";
export type ModifiedUserInteraction = UserInteraction | "X";
export type ModifiedScope = Scope | "X";
export type ModifiedCiaImpact = CiaImpact | "X";

export interface BaseMetrics {
  attackVector: AttackVector;
  attackComplexity: AttackComplexity;
  privilegesRequired: PrivilegesRequired;
  userInteraction: UserInteraction;
  scope: Scope;
  confidentiality: CiaImpact;
  integrity: CiaImpact;
  availability: CiaImpact;
}

export interface TemporalMetrics {
  exploitCodeMaturity: ExploitCodeMaturity;
  remediationLevel: RemediationLevel;
  reportConfidence: ReportConfidence;
}

export interface EnvironmentalMetrics {
  confidentialityRequirement: SecurityRequirement;
  integrityRequirement: SecurityRequirement;
  availabilityRequirement: SecurityRequirement;
  modifiedAttackVector: ModifiedAttackVector;
  modifiedAttackComplexity: ModifiedAttackComplexity;
  modifiedPrivilegesRequired: ModifiedPrivilegesRequired;
  modifiedUserInteraction: ModifiedUserInteraction;
  modifiedScope: ModifiedScope;
  modifiedConfidentiality: ModifiedCiaImpact;
  modifiedIntegrity: ModifiedCiaImpact;
  modifiedAvailability: ModifiedCiaImpact;
}

export interface CvssMetrics
  extends BaseMetrics,
    TemporalMetrics,
    EnvironmentalMetrics {}

export interface CvssScore {
  vector: string;
  version: CvssVersion;
  valid: boolean;
  errors: string[];
  baseScore: number;
  temporalScore: number;
  environmentalScore: number;
  severity: Severity;
  metrics: CvssMetrics;
}

export interface CvssExplanationLine {
  metric: keyof CvssMetrics;
  code: string;
  label: string;
  value: string;
  contribution: string;
}

export interface CvssExplanation {
  vector: string;
  version: CvssVersion;
  baseScore: number;
  temporalScore: number;
  environmentalScore: number;
  severity: Severity;
  lines: CvssExplanationLine[];
  notes: string[];
}

export interface CvssPreset {
  key: string;
  label: string;
  summary: string;
  vector: string;
}

export interface CvssScoreInput {
  vector?: string;
  metrics?: Partial<CvssMetrics>;
  version?: CvssVersion;
}

export interface CvssDiffEntry {
  metric: keyof CvssMetrics;
  before: string;
  after: string;
  changed: boolean;
}

export interface CvssDiff {
  changed: boolean;
  baseDelta: number;
  temporalDelta: number;
  environmentalDelta: number;
  entries: CvssDiffEntry[];
}

export interface MetricOption {
  code: string;
  label: string;
  short: string;
  description: string;
  numeric: number;
}

export interface MetricDefinition {
  key: keyof CvssMetrics;
  code: string;
  label: string;
  description: string;
  options: MetricOption[];
  optional: boolean;
}

export interface CvssBand {
  min: number;
  max: number;
  severity: Severity;
  label: string;
}

export type EvidenceKind =
  | "screenshot"
  | "log"
  | "request"
  | "response"
  | "file"
  | "link"
  | "note"
  | "pcap"
  | "video";

export interface EvidenceLink {
  id: string;
  kind: EvidenceKind;
  label: string;
  caption: string;
  url: string;
  path: string;
  hash: string;
  redacted: boolean;
  createdAt: string;
}

export interface ReproductionStep {
  id: string;
  order: number;
  action: string;
  expected: string;
  observed: string;
  request: string;
  response: string;
  tool: string;
  complete: boolean;
}

export interface RemediationStep {
  id: string;
  title: string;
  detail: string;
  state: RemediationState;
  priority: number;
  owner: string;
  dueAt: string;
  references: string[];
  done: boolean;
}

export interface FindingReference {
  id: string;
  label: string;
  url: string;
  kind: "cve" | "cwe" | "advisory" | "writeup" | "vendor" | "internal";
}

export interface Finding {
  id: string;
  key: string;
  title: string;
  summary: string;
  description: string;
  state: FindingState;
  severity: Severity;
  confidence: Confidence;
  cvss: CvssScore;
  cwe: string[];
  cve: string[];
  tags: string[];
  assets: string[];
  evidence: EvidenceLink[];
  reproduction: ReproductionStep[];
  remediation: RemediationStep[];
  remediationState: RemediationState;
  references: FindingReference[];
  assignee: string;
  reporter: string;
  impact: string;
  likelihood: string;
  notes: string;
  dedupeKey: string;
  dedupeGroup: string;
  createdAt: string;
  updatedAt: string;
  revision: number;
}

export interface FindingDigest {
  id: string;
  key: string;
  title: string;
  severity: Severity;
  state: FindingState;
  confidence: Confidence;
  cvssScore: number;
  cvssVector: string;
  tags: string[];
  assetCount: number;
  evidenceCount: number;
  remediationState: RemediationState;
  assignee: string;
  dedupeKey: string;
  updatedAt: string;
}

export type SortField =
  | "updated"
  | "created"
  | "severity"
  | "state"
  | "cvss"
  | "title"
  | "confidence";

export type SortDirection = "asc" | "desc";

export interface FindingQuery {
  text: string;
  states: FindingState[];
  severities: Severity[];
  confidences: Confidence[];
  tags: string[];
  assignee: string;
  dedupeKey: string;
  sort: SortField;
  direction: SortDirection;
  page: number;
  perPage: number;
  includeArchived: boolean;
}

export interface QueryFacet {
  key: string;
  label: string;
  value: string;
  count: number;
  active: boolean;
}

export interface QueryFacets {
  states: QueryFacet[];
  severities: QueryFacet[];
  confidences: QueryFacet[];
  tags: QueryFacet[];
  assignees: QueryFacet[];
}

export interface FindingPage {
  items: FindingDigest[];
  total: number;
  page: number;
  perPage: number;
  pageCount: number;
  facets: QueryFacets;
}

export interface DedupeCandidate {
  id: string;
  key: string;
  title: string;
  score: number;
  reason: string;
  dedupeKey: string;
  severity: Severity;
  state: FindingState;
}

export interface DedupeGroup {
  key: string;
  title: string;
  candidates: DedupeCandidate[];
  primaryId: string;
  count: number;
}

export interface WorkflowTransition {
  from: FindingState;
  to: FindingState;
  label: string;
  requires: string[];
  danger: boolean;
}

export interface WorkflowResult {
  ok: boolean;
  state: FindingState;
  message: string;
  blockers: string[];
}

export interface StudioStats {
  total: number;
  bySeverity: Record<Severity, number>;
  byState: Record<FindingState, number>;
  validated: number;
  reported: number;
  duplicates: number;
  critical: number;
  averageCvss: number;
  openRemediation: number;
}

export interface StudioFilters {
  text: string;
  states: FindingState[];
  severities: Severity[];
  confidences: Confidence[];
  tags: string[];
  assignee: string;
  sort: SortField;
  direction: SortDirection;
}

export interface StudioNotice {
  kind: "info" | "success" | "warning" | "error";
  message: string;
  detail: string;
}

export interface ApiMeta {
  requestId: string;
  page: number;
  perPage: number;
  total: number;
  etag: string;
  version: string;
}

export interface ApiEnvelope<T> {
  data: T;
  meta: ApiMeta;
}

export interface ApiFailure {
  error: { code: string; message: string; details: string[] };
  meta: ApiMeta;
}

export interface ApiPageMeta {
  page: number;
  perPage: number;
  total: number;
  pageCount: number;
}

export interface FindingListResponse {
  items: FindingDigest[];
  facets: QueryFacets;
  page: ApiPageMeta;
}

export interface CreateFindingInput {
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
}

export interface UpdateFindingInput {
  id: string;
  patch: Partial<
    Pick<
      Finding,
      | "title"
      | "summary"
      | "description"
      | "severity"
      | "confidence"
      | "tags"
      | "assets"
      | "cwe"
      | "cve"
      | "assignee"
      | "impact"
      | "likelihood"
      | "notes"
      | "dedupeKey"
    >
  >;
  revision: number;
}

export interface TransitionInput {
  id: string;
  to: FindingState;
  reason: string;
  revision: number;
}

export interface DedupeMergeInput {
  primaryId: string;
  duplicateIds: string[];
  keepEvidence: boolean;
  reason: string;
}

export interface DedupeMergeResult {
  primaryId: string;
  mergedIds: string[];
  evidenceCount: number;
  state: FindingState;
}

export interface ExportOptions {
  format: "json" | "markdown" | "csv";
  includeEvidence: boolean;
  includeCvss: boolean;
  severityFloor: Severity;
}

export interface ExportResult {
  format: string;
  filename: string;
  content: string;
  byteLength: number;
  findingCount: number;
}

export interface CvssPreviewRequest {
  vector: string;
  version?: CvssVersion;
}

export interface CvssPreviewResponse {
  score: CvssScore;
  explanation: CvssExplanation;
}

export const SEVERITY_ORDER: Severity[] = [
  Severity.Info,
  Severity.Low,
  Severity.Medium,
  Severity.High,
  Severity.Critical,
];

export const FINDING_STATE_ORDER: FindingState[] = [
  FindingState.Draft,
  FindingState.Triage,
  FindingState.Validated,
  FindingState.Reported,
  FindingState.Duplicate,
  FindingState.Rejected,
  FindingState.Archived,
];

export const CONFIDENCE_ORDER: Confidence[] = [
  Confidence.Speculative,
  Confidence.Low,
  Confidence.Medium,
  Confidence.High,
  Confidence.Confirmed,
];

export const REMEDIATION_ORDER: RemediationState[] = [
  RemediationState.Proposed,
  RemediationState.Accepted,
  RemediationState.InProgress,
  RemediationState.Resolved,
  RemediationState.Deferred,
  RemediationState.WontFix,
];

export const ACTIVE_STATES: FindingState[] = [
  FindingState.Draft,
  FindingState.Triage,
  FindingState.Validated,
  FindingState.Reported,
];

export const TERMINAL_STATES: FindingState[] = [
  FindingState.Duplicate,
  FindingState.Rejected,
  FindingState.Archived,
];

export const EVIDENCE_KINDS: EvidenceKind[] = [
  "screenshot",
  "log",
  "request",
  "response",
  "file",
  "link",
  "note",
  "pcap",
  "video",
];

export const DEFAULT_METRICS: CvssMetrics = {
  attackVector: "N",
  attackComplexity: "L",
  privilegesRequired: "N",
  userInteraction: "N",
  scope: "U",
  confidentiality: "N",
  integrity: "N",
  availability: "N",
  exploitCodeMaturity: "X",
  remediationLevel: "X",
  reportConfidence: "X",
  confidentialityRequirement: "X",
  integrityRequirement: "X",
  availabilityRequirement: "X",
  modifiedAttackVector: "X",
  modifiedAttackComplexity: "X",
  modifiedPrivilegesRequired: "X",
  modifiedUserInteraction: "X",
  modifiedScope: "X",
  modifiedConfidentiality: "X",
  modifiedIntegrity: "X",
  modifiedAvailability: "X",
};

export const CVSS_BANDS: CvssBand[] = [
  { min: 0, max: 0, severity: Severity.Info, label: "None" },
  { min: 0.1, max: 3.9, severity: Severity.Low, label: "Low" },
  { min: 4, max: 6.9, severity: Severity.Medium, label: "Medium" },
  { min: 7, max: 8.9, severity: Severity.High, label: "High" },
  { min: 9, max: 10, severity: Severity.Critical, label: "Critical" },
];

export const SEVERITY_WEIGHT: Record<Severity, number> = {
  [Severity.Info]: 0,
  [Severity.Low]: 1,
  [Severity.Medium]: 2,
  [Severity.High]: 3,
  [Severity.Critical]: 4,
};

export const STATE_WEIGHT: Record<FindingState, number> = {
  [FindingState.Draft]: 0,
  [FindingState.Triage]: 1,
  [FindingState.Validated]: 2,
  [FindingState.Reported]: 3,
  [FindingState.Duplicate]: 4,
  [FindingState.Rejected]: 5,
  [FindingState.Archived]: 6,
};

export const CONFIDENCE_WEIGHT: Record<Confidence, number> = {
  [Confidence.Speculative]: 0,
  [Confidence.Low]: 1,
  [Confidence.Medium]: 2,
  [Confidence.High]: 3,
  [Confidence.Confirmed]: 4,
};

export const REMEDIATION_WEIGHT: Record<RemediationState, number> = {
  [RemediationState.Proposed]: 0,
  [RemediationState.Accepted]: 1,
  [RemediationState.InProgress]: 2,
  [RemediationState.Resolved]: 3,
  [RemediationState.Deferred]: 4,
  [RemediationState.WontFix]: 5,
};

export const DEFAULT_QUERY: FindingQuery = {
  text: "",
  states: [],
  severities: [],
  confidences: [],
  tags: [],
  assignee: "",
  dedupeKey: "",
  sort: "updated",
  direction: "desc",
  page: 1,
  perPage: 25,
  includeArchived: false,
};

export const DEFAULT_FILTERS: StudioFilters = {
  text: "",
  states: [],
  severities: [],
  confidences: [],
  tags: [],
  assignee: "",
  sort: "updated",
  direction: "desc",
};

export const WORKFLOW_TRANSITIONS: WorkflowTransition[] = [
  {
    from: FindingState.Draft,
    to: FindingState.Triage,
    label: "Send to triage",
    requires: ["title", "severity"],
    danger: false,
  },
  {
    from: FindingState.Triage,
    to: FindingState.Validated,
    label: "Validate finding",
    requires: ["severity", "reproduction", "evidence"],
    danger: false,
  },
  {
    from: FindingState.Triage,
    to: FindingState.Rejected,
    label: "Reject finding",
    requires: ["reason"],
    danger: true,
  },
  {
    from: FindingState.Validated,
    to: FindingState.Reported,
    label: "Mark reported",
    requires: ["remediation"],
    danger: false,
  },
  {
    from: FindingState.Validated,
    to: FindingState.Duplicate,
    label: "Mark duplicate",
    requires: ["dedupeKey"],
    danger: false,
  },
  {
    from: FindingState.Reported,
    to: FindingState.Validated,
    label: "Reopen finding",
    requires: [],
    danger: false,
  },
  {
    from: FindingState.Duplicate,
    to: FindingState.Validated,
    label: "Restore as validated",
    requires: [],
    danger: false,
  },
  {
    from: FindingState.Rejected,
    to: FindingState.Triage,
    label: "Return to triage",
    requires: [],
    danger: false,
  },
  {
    from: FindingState.Draft,
    to: FindingState.Archived,
    label: "Archive draft",
    requires: [],
    danger: true,
  },
  {
    from: FindingState.Reported,
    to: FindingState.Archived,
    label: "Archive finding",
    requires: [],
    danger: true,
  },
  {
    from: FindingState.Archived,
    to: FindingState.Draft,
    label: "Restore from archive",
    requires: [],
    danger: false,
  },
];

export const CVSS_PRESETS: CvssPreset[] = [
  {
    key: "network-unauthenticated-rce",
    label: "Unauthenticated network RCE",
    summary: "Remote code execution without privileges or interaction",
    vector: "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H",
  },
  {
    key: "authenticated-sqli",
    label: "Authenticated SQL injection",
    summary: "Database read/write behind a normal user session",
    vector: "CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:H/A:N",
  },
  {
    key: "stored-xss",
    label: "Stored cross-site scripting",
    summary: "Persistent script execution against other users",
    vector: "CVSS:3.1/AV:N/AC:L/PR:L/UI:R/S:C/C:L/I:L/A:N",
  },
  {
    key: "idor-limited",
    label: "IDOR, limited disclosure",
    summary: "Object-level authorization bypass with scoped read",
    vector: "CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:N/A:N",
  },
  {
    key: "local-privesc",
    label: "Local privilege escalation",
    summary: "Authenticated local attacker gains administrative rights",
    vector: "CVSS:3.1/AV:L/AC:L/PR:L/UI:N/S:U/C:H/I:H/A:H",
  },
  {
    key: "info-leak",
    label: "Information exposure",
    summary: "Sensitive metadata leak with no write impact",
    vector: "CVSS:3.1/AV:N/AC:H/PR:N/UI:N/S:U/C:L/I:N/A:N",
  },
];

export const SORT_FIELDS: SortField[] = [
  "updated",
  "created",
  "severity",
  "state",
  "cvss",
  "title",
  "confidence",
];

export function severityFromScore(score: number): Severity {
  const band = CVSS_BANDS.find(
    (item) => score >= item.min && score <= item.max,
  );
  return band ? band.severity : Severity.Info;
}

export function isApiFailure(value: unknown): value is ApiFailure {
  if (typeof value !== "object" || value === null) return false;
  if (!("error" in value)) return false;
  const error = (value as { error?: unknown }).error;
  return typeof error === "object" && error !== null;
}

export function isFindingState(value: unknown): value is FindingState {
  return (
    typeof value === "string" &&
    (FINDING_STATE_ORDER as string[]).includes(value)
  );
}

export function isSeverity(value: unknown): value is Severity {
  return (
    typeof value === "string" && (SEVERITY_ORDER as string[]).includes(value)
  );
}

export function isConfidence(value: unknown): value is Confidence {
  return (
    typeof value === "string" && (CONFIDENCE_ORDER as string[]).includes(value)
  );
}

export function isRemediationState(value: unknown): value is RemediationState {
  return (
    typeof value === "string" && (REMEDIATION_ORDER as string[]).includes(value)
  );
}

export function enumKey<T extends Record<string, string>>(
  enumType: T,
  value: string,
): keyof T | null {
  for (const key of Object.keys(enumType)) {
    if (enumType[key] === value) return key as keyof T;
  }
  return null;
}

export function enumValues<T extends Record<string, string>>(
  enumType: T,
): string[] {
  return Object.keys(enumType).map((key) => enumType[key]);
}

export function nextInOrder<T>(order: readonly T[], value: T): T {
  const index = order.indexOf(value);
  if (index < 0) return order[0];
  return order[(index + 1) % order.length];
}

export function previousInOrder<T>(order: readonly T[], value: T): T {
  const index = order.indexOf(value);
  if (index < 0) return order[0];
  return order[(index - 1 + order.length) % order.length];
}

export function compareSeverity(a: Severity, b: Severity): number {
  return SEVERITY_WEIGHT[a] - SEVERITY_WEIGHT[b];
}

export function compareState(a: FindingState, b: FindingState): number {
  return STATE_WEIGHT[a] - STATE_WEIGHT[b];
}

export function compareConfidence(a: Confidence, b: Confidence): number {
  return CONFIDENCE_WEIGHT[a] - CONFIDENCE_WEIGHT[b];
}

export function compareRemediation(
  a: RemediationState,
  b: RemediationState,
): number {
  return REMEDIATION_WEIGHT[a] - REMEDIATION_WEIGHT[b];
}

export function isTerminal(state: FindingState): boolean {
  return TERMINAL_STATES.includes(state);
}

export function isActive(state: FindingState): boolean {
  return ACTIVE_STATES.includes(state);
}

export function transitionsFrom(state: FindingState): WorkflowTransition[] {
  return WORKFLOW_TRANSITIONS.filter((item) => item.from === state);
}

export function transitionsTo(state: FindingState): WorkflowTransition[] {
  return WORKFLOW_TRANSITIONS.filter((item) => item.to === state);
}
