export enum EngagementKind {
  PENTEST = "pentest",
  BUG_BOUNTY = "bug_bounty",
  CTF = "ctf",
  INTERNAL = "internal",
  RESEARCH = "research",
}

export enum EngagementState {
  DRAFT = "draft",
  ACTIVE = "active",
  PAUSED = "paused",
  REPORTING = "reporting",
  CLOSED = "closed",
  ARCHIVED = "archived",
}

export enum ScopeKind {
  DOMAIN = "domain",
  IP_RANGE = "ip_range",
  APPLICATION = "application",
  REPOSITORY = "repository",
  HOST = "host",
  NETWORK = "network",
}

export enum ObjectiveStatus {
  PLANNED = "planned",
  ACTIVE = "active",
  BLOCKED = "blocked",
  DONE = "done",
  SKIPPED = "skipped",
}

export enum MilestoneState {
  UPCOMING = "upcoming",
  DUE = "due",
  COMPLETE = "complete",
  MISSED = "missed",
}

export enum Priority {
  LOW = "low",
  MEDIUM = "medium",
  HIGH = "high",
  CRITICAL = "critical",
}

export type SortKey =
  | "updated"
  | "created"
  | "title"
  | "state"
  | "kind"
  | "owner"
  | "risk"
  | "progress";

export type SortDirection = "asc" | "desc";

export type JsonRecord = Record<string, unknown>;

export type ModelInput<T> = Partial<T> | JsonRecord;

export const MAX_TITLE_LENGTH = 160;
export const MAX_DESCRIPTION_LENGTH = 4000;
export const MAX_TAG_LENGTH = 40;
export const DEFAULT_PER_PAGE = 50;
export const MAX_PER_PAGE = 250;

export const ENGAGEMENT_KIND_LABELS: Readonly<Record<EngagementKind, string>> =
  {
    [EngagementKind.PENTEST]: "Penetration test",
    [EngagementKind.BUG_BOUNTY]: "Bug bounty",
    [EngagementKind.CTF]: "CTF event",
    [EngagementKind.INTERNAL]: "Internal assessment",
    [EngagementKind.RESEARCH]: "Research",
  };

export const ENGAGEMENT_KIND_CODES: Readonly<Record<EngagementKind, string>> = {
  [EngagementKind.PENTEST]: "PENTEST",
  [EngagementKind.BUG_BOUNTY]: "BUG_BOUNTY",
  [EngagementKind.CTF]: "CTF",
  [EngagementKind.INTERNAL]: "INTERNAL",
  [EngagementKind.RESEARCH]: "RESEARCH",
};

export const ENGAGEMENT_KIND_DESCRIPTIONS: Readonly<
  Record<EngagementKind, string>
> = {
  [EngagementKind.PENTEST]: "Time-boxed assessment under a signed scope.",
  [EngagementKind.BUG_BOUNTY]:
    "Continuous work against a published program scope.",
  [EngagementKind.CTF]: "Challenge event with synthetic or shared targets.",
  [EngagementKind.INTERNAL]: "Assessment performed by the owning organization.",
  [EngagementKind.RESEARCH]: "Open-ended study with a reduced formal scope.",
};

export const ENGAGEMENT_STATE_LABELS: Readonly<
  Record<EngagementState, string>
> = {
  [EngagementState.DRAFT]: "Draft",
  [EngagementState.ACTIVE]: "Active",
  [EngagementState.PAUSED]: "Paused",
  [EngagementState.REPORTING]: "Reporting",
  [EngagementState.CLOSED]: "Closed",
  [EngagementState.ARCHIVED]: "Archived",
};

export const ENGAGEMENT_STATE_DESCRIPTIONS: Readonly<
  Record<EngagementState, string>
> = {
  [EngagementState.DRAFT]: "Scope and objectives are still being agreed.",
  [EngagementState.ACTIVE]: "Authorized testing is under way.",
  [EngagementState.PAUSED]: "Work is suspended but the record is live.",
  [EngagementState.REPORTING]: "Findings are being written up and reviewed.",
  [EngagementState.CLOSED]: "Deliverables are complete and accepted.",
  [EngagementState.ARCHIVED]:
    "The record is retained for historical reference.",
};

export const ENGAGEMENT_STATE_RANKS: Readonly<Record<EngagementState, number>> =
  {
    [EngagementState.DRAFT]: 0,
    [EngagementState.ACTIVE]: 1,
    [EngagementState.PAUSED]: 2,
    [EngagementState.REPORTING]: 3,
    [EngagementState.CLOSED]: 4,
    [EngagementState.ARCHIVED]: 5,
  };

export const SCOPE_KIND_LABELS: Readonly<Record<ScopeKind, string>> = {
  [ScopeKind.DOMAIN]: "Domain",
  [ScopeKind.IP_RANGE]: "IP range",
  [ScopeKind.APPLICATION]: "Application",
  [ScopeKind.REPOSITORY]: "Repository",
  [ScopeKind.HOST]: "Host",
  [ScopeKind.NETWORK]: "Network",
};

export const SCOPE_KIND_DESCRIPTIONS: Readonly<Record<ScopeKind, string>> = {
  [ScopeKind.DOMAIN]: "Exact hostnames and their subdomains.",
  [ScopeKind.IP_RANGE]: "A single IPv4 host, a CIDR block, or a range.",
  [ScopeKind.APPLICATION]: "A named application or product slug.",
  [ScopeKind.REPOSITORY]: "A repository owner prefix or full slug.",
  [ScopeKind.HOST]: "Exact hostname or IPv4 address only.",
  [ScopeKind.NETWORK]: "A broader CIDR block with explicit exclusions.",
};

export const OBJECTIVE_STATUS_LABELS: Readonly<
  Record<ObjectiveStatus, string>
> = {
  [ObjectiveStatus.PLANNED]: "Planned",
  [ObjectiveStatus.ACTIVE]: "Active",
  [ObjectiveStatus.BLOCKED]: "Blocked",
  [ObjectiveStatus.DONE]: "Done",
  [ObjectiveStatus.SKIPPED]: "Skipped",
};

export const MILESTONE_STATE_LABELS: Readonly<Record<MilestoneState, string>> =
  {
    [MilestoneState.UPCOMING]: "Upcoming",
    [MilestoneState.DUE]: "Due",
    [MilestoneState.COMPLETE]: "Complete",
    [MilestoneState.MISSED]: "Missed",
  };

export const PRIORITY_LABELS: Readonly<Record<Priority, string>> = {
  [Priority.LOW]: "Low",
  [Priority.MEDIUM]: "Medium",
  [Priority.HIGH]: "High",
  [Priority.CRITICAL]: "Critical",
};

export const PRIORITY_WEIGHTS: Readonly<Record<Priority, number>> = {
  [Priority.LOW]: 1,
  [Priority.MEDIUM]: 2,
  [Priority.HIGH]: 3,
  [Priority.CRITICAL]: 4,
};

export const SORT_KEY_LABELS: Readonly<Record<SortKey, string>> = {
  updated: "Last updated",
  created: "Created",
  title: "Title",
  state: "Lifecycle state",
  kind: "Engagement kind",
  owner: "Owner",
  risk: "Risk score",
  progress: "Progress",
};

export function validStates(): readonly EngagementState[] {
  return [
    EngagementState.DRAFT,
    EngagementState.ACTIVE,
    EngagementState.PAUSED,
    EngagementState.REPORTING,
    EngagementState.CLOSED,
    EngagementState.ARCHIVED,
  ];
}

export function validKinds(): readonly EngagementKind[] {
  return [
    EngagementKind.BUG_BOUNTY,
    EngagementKind.CTF,
    EngagementKind.INTERNAL,
    EngagementKind.PENTEST,
    EngagementKind.RESEARCH,
  ];
}

export function validScopeKinds(): readonly ScopeKind[] {
  return [
    ScopeKind.APPLICATION,
    ScopeKind.DOMAIN,
    ScopeKind.HOST,
    ScopeKind.IP_RANGE,
    ScopeKind.NETWORK,
    ScopeKind.REPOSITORY,
  ];
}

export function validObjectiveStatuses(): readonly ObjectiveStatus[] {
  return [
    ObjectiveStatus.ACTIVE,
    ObjectiveStatus.BLOCKED,
    ObjectiveStatus.DONE,
    ObjectiveStatus.PLANNED,
    ObjectiveStatus.SKIPPED,
  ];
}

export function validMilestoneStates(): readonly MilestoneState[] {
  return [
    MilestoneState.COMPLETE,
    MilestoneState.DUE,
    MilestoneState.MISSED,
    MilestoneState.UPCOMING,
  ];
}

export function validPriorities(): readonly Priority[] {
  return [Priority.LOW, Priority.MEDIUM, Priority.HIGH, Priority.CRITICAL];
}

export function validSortKeys(): readonly SortKey[] {
  return [
    "updated",
    "created",
    "title",
    "state",
    "kind",
    "owner",
    "risk",
    "progress",
  ];
}

export function kindLabel(kind: EngagementKind): string {
  return ENGAGEMENT_KIND_LABELS[kind] ?? "Unknown";
}

export function kindCode(kind: EngagementKind): string {
  return ENGAGEMENT_KIND_CODES[kind] ?? "UNKNOWN";
}

export function kindDescription(kind: EngagementKind): string {
  return ENGAGEMENT_KIND_DESCRIPTIONS[kind] ?? "No description.";
}

export function stateLabel(state: EngagementState): string {
  return ENGAGEMENT_STATE_LABELS[state] ?? "Unknown";
}

export function stateDescription(state: EngagementState): string {
  return ENGAGEMENT_STATE_DESCRIPTIONS[state] ?? "No description.";
}

export function stateRank(state: EngagementState): number {
  return ENGAGEMENT_STATE_RANKS[state] ?? 0;
}

export function scopeKindLabel(kind: ScopeKind): string {
  return SCOPE_KIND_LABELS[kind] ?? "Unknown";
}

export function scopeKindDescription(kind: ScopeKind): string {
  return SCOPE_KIND_DESCRIPTIONS[kind] ?? "No description.";
}

export function objectiveStatusLabel(status: ObjectiveStatus): string {
  return OBJECTIVE_STATUS_LABELS[status] ?? "Unknown";
}

export function milestoneStateLabel(state: MilestoneState): string {
  return MILESTONE_STATE_LABELS[state] ?? "Unknown";
}

export function priorityLabel(priority: Priority): string {
  return PRIORITY_LABELS[priority] ?? "Unknown";
}

export function priorityWeight(priority: Priority): number {
  return PRIORITY_WEIGHTS[priority] ?? 2;
}

export function sortKeyLabel(key: SortKey): string {
  return SORT_KEY_LABELS[key] ?? "Unknown";
}

export function isTerminalState(state: EngagementState): boolean {
  return state === EngagementState.CLOSED || state === EngagementState.ARCHIVED;
}

export function isWorkingState(state: EngagementState): boolean {
  return state === EngagementState.ACTIVE || state === EngagementState.PAUSED;
}

export function isOpenState(state: EngagementState): boolean {
  return !isTerminalState(state);
}

export function isActiveState(state: EngagementState): boolean {
  return isWorkingState(state) || state === EngagementState.REPORTING;
}

export function isObjectiveTerminal(status: ObjectiveStatus): boolean {
  return status === ObjectiveStatus.DONE || status === ObjectiveStatus.SKIPPED;
}

export function isObjectiveDone(status: ObjectiveStatus): boolean {
  return status === ObjectiveStatus.DONE;
}

export function isObjectiveBlocked(status: ObjectiveStatus): boolean {
  return status === ObjectiveStatus.BLOCKED;
}

export function isObjectiveActionable(status: ObjectiveStatus): boolean {
  return !isObjectiveTerminal(status);
}

export function objectiveAllowsActivity(status: ObjectiveStatus): boolean {
  return (
    status === ObjectiveStatus.ACTIVE || status === ObjectiveStatus.BLOCKED
  );
}

export function isMilestoneOpen(state: MilestoneState): boolean {
  return state === MilestoneState.UPCOMING || state === MilestoneState.DUE;
}

export function isMilestoneTerminal(state: MilestoneState): boolean {
  return state === MilestoneState.COMPLETE || state === MilestoneState.MISSED;
}

export function isPriorityUrgent(priority: Priority): boolean {
  return priority === Priority.HIGH || priority === Priority.CRITICAL;
}

export function isScopeRange(kind: ScopeKind): boolean {
  return kind === ScopeKind.IP_RANGE || kind === ScopeKind.NETWORK;
}

export function scopeSupportsChildren(kind: ScopeKind): boolean {
  return kind === ScopeKind.DOMAIN || kind === ScopeKind.REPOSITORY;
}

export function kindNeedsSignedScope(kind: EngagementKind): boolean {
  return (
    kind === EngagementKind.PENTEST ||
    kind === EngagementKind.BUG_BOUNTY ||
    kind === EngagementKind.INTERNAL
  );
}

export function coerceState(value: unknown): EngagementState {
  if (typeof value !== "string") return EngagementState.DRAFT;
  const lowered = value.trim().toLowerCase();
  const upper = lowered.toUpperCase();
  return (
    validStates().find(
      (state) => state === lowered || state.toUpperCase() === upper,
    ) ?? EngagementState.DRAFT
  );
}

export function coerceKind(value: unknown): EngagementKind {
  if (typeof value !== "string") return EngagementKind.RESEARCH;
  const lowered = value.trim().toLowerCase();
  const upper = lowered.toUpperCase();
  return (
    validKinds().find(
      (kind) => kind === lowered || kind.toUpperCase() === upper,
    ) ?? EngagementKind.RESEARCH
  );
}

export function coerceScopeKind(value: unknown): ScopeKind {
  if (typeof value !== "string") return ScopeKind.HOST;
  const lowered = value.trim().toLowerCase();
  const upper = lowered.toUpperCase();
  return (
    validScopeKinds().find(
      (kind) => kind === lowered || kind.toUpperCase() === upper,
    ) ?? ScopeKind.HOST
  );
}

export function coerceObjectiveStatus(value: unknown): ObjectiveStatus {
  if (typeof value !== "string") return ObjectiveStatus.PLANNED;
  const lowered = value.trim().toLowerCase();
  const upper = lowered.toUpperCase();
  return (
    validObjectiveStatuses().find(
      (status) => status === lowered || status.toUpperCase() === upper,
    ) ?? ObjectiveStatus.PLANNED
  );
}

export function coerceMilestoneState(value: unknown): MilestoneState {
  if (typeof value !== "string") return MilestoneState.UPCOMING;
  const lowered = value.trim().toLowerCase();
  const upper = lowered.toUpperCase();
  return (
    validMilestoneStates().find(
      (state) => state === lowered || state.toUpperCase() === upper,
    ) ?? MilestoneState.UPCOMING
  );
}

export function coercePriority(value: unknown): Priority {
  if (typeof value !== "string") return Priority.MEDIUM;
  const lowered = value.trim().toLowerCase();
  const upper = lowered.toUpperCase();
  return (
    validPriorities().find(
      (priority) => priority === lowered || priority.toUpperCase() === upper,
    ) ?? Priority.MEDIUM
  );
}

export function coerceSortKey(value: unknown): SortKey {
  if (typeof value !== "string") return "updated";
  return (
    validSortKeys().find((key) => key === value.trim().toLowerCase()) ??
    "updated"
  );
}

export function coerceSortDirection(value: unknown): SortDirection {
  if (typeof value !== "string") return "desc";
  const lowered = value.trim().toLowerCase();
  return lowered === "asc" || lowered === "ascending" ? "asc" : "desc";
}

export function normalizeToken(value: string): string {
  const lowered = value
    .trim()
    .toLowerCase()
    .replace(/[\s-]+/g, "_");
  return lowered
    .split("_")
    .filter((part) => part.length > 0)
    .join("_");
}

export function normalizeTags(values: readonly string[]): readonly string[] {
  const seen = new Set<string>();
  const result: string[] = [];
  for (const value of values) {
    const token = normalizeToken(value);
    if (token.length === 0 || token.length > MAX_TAG_LENGTH || seen.has(token))
      continue;
    seen.add(token);
    result.push(token);
  }
  return result;
}

export function normalizeEmail(value: string): string {
  return value.trim().toLowerCase();
}

export function clampTick(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.max(0, Math.floor(value));
}

export function clampCount(
  value: number,
  maximum = Number.MAX_SAFE_INTEGER,
): number {
  if (!Number.isFinite(value)) return 0;
  return Math.min(maximum, Math.max(0, Math.floor(value)));
}

export function readStr(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

export function readBool(value: unknown, fallback = false): boolean {
  return typeof value === "boolean" ? value : fallback;
}

export function readInt(value: unknown, fallback = 0): number {
  if (typeof value === "number" && Number.isFinite(value)) {
    return Math.floor(value);
  }
  return fallback;
}

export function readNumber(value: unknown, fallback = 0): number {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  return fallback;
}

export function readFirstDefined(
  record: JsonRecord,
  ...keys: readonly string[]
): unknown {
  for (const key of keys) {
    if (record[key] !== undefined) return record[key];
  }
  return undefined;
}

export function readOptionalInt(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) {
    return Math.floor(value);
  }
  return null;
}

export function readStringArray(value: unknown): readonly string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string");
}

export function readCoercedArray<T>(
  value: unknown,
  coerce: (raw: unknown) => T,
  fallback: readonly T[],
): readonly T[] {
  if (!Array.isArray(value)) return fallback.slice();
  return value.map((item) => coerce(item));
}

export function readPairs(
  value: unknown,
): readonly (readonly [string, string])[] {
  if (!Array.isArray(value)) return [];
  const pairs: (readonly [string, string])[] = [];
  for (const entry of value) {
    if (
      Array.isArray(entry) &&
      entry.length === 2 &&
      typeof entry[0] === "string" &&
      typeof entry[1] === "string"
    ) {
      pairs.push([entry[0], entry[1]] as const);
    }
  }
  return pairs;
}

export function readStringMap(
  value: unknown,
): Readonly<Record<string, string>> {
  if (!isJsonRecord(value)) return {};
  const map: Record<string, string> = {};
  for (const [key, entry] of Object.entries(value)) {
    map[key] = typeof entry === "string" ? entry : String(entry);
  }
  return map;
}

export function isJsonRecord(value: unknown): value is JsonRecord {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function uniqueStrings(values: readonly string[]): readonly string[] {
  return Array.from(new Set(values));
}

export function limitedText(value: string, maximum: number): string {
  return value.trim().slice(0, Math.max(0, maximum));
}

export interface Stakeholder {
  readonly id: string;
  readonly name: string;
  readonly role: string;
  readonly email: string;
  readonly primary: boolean;
  readonly notes: string;
}

export interface ScopeEntry {
  readonly id: string;
  readonly kind: ScopeKind;
  readonly value: string;
  readonly description: string;
  readonly includes: readonly string[];
  readonly excludes: readonly string[];
  readonly priority: Priority;
  readonly addedTick: number;
}

export interface Objective {
  readonly id: string;
  readonly title: string;
  readonly description: string;
  readonly status: ObjectiveStatus;
  readonly priority: Priority;
  readonly dependsOn: readonly string[];
  readonly owner: string;
  readonly tags: readonly string[];
  readonly dueTick: number | null;
  readonly createdTick: number;
  readonly completedTick: number | null;
  readonly evidence: readonly string[];
  readonly blockedReason: string;
}

export interface Milestone {
  readonly id: string;
  readonly title: string;
  readonly description: string;
  readonly dueTick: number;
  readonly state: MilestoneState;
  readonly completedTick: number | null;
  readonly owner: string;
  readonly tags: readonly string[];
  readonly reminderTicks: number;
}

export interface FindingRef {
  readonly id: string;
  readonly title: string;
  readonly severity: Priority;
  readonly objectiveId: string;
  readonly tick: number;
  readonly note: string;
}

export interface EvidenceRef {
  readonly id: string;
  readonly kind: string;
  readonly path: string;
  readonly sha256: string;
  readonly objectiveId: string;
  readonly tick: number;
  readonly note: string;
  readonly sizeBytes: number;
}

export interface ReportLink {
  readonly id: string;
  readonly title: string;
  readonly path: string;
  readonly section: string;
  readonly tick: number;
  readonly status: string;
}

export interface ActivityEntry {
  readonly id: string;
  readonly tick: number;
  readonly actor: string;
  readonly action: string;
  readonly detail: string;
  readonly requestId: string;
  readonly metadata: readonly (readonly [string, string])[];
}

export interface StateTransition {
  readonly id: string;
  readonly engagementId: string;
  readonly fromState: EngagementState;
  readonly toState: EngagementState;
  readonly tick: number;
  readonly actor: string;
  readonly reason: string;
  readonly forced: boolean;
  readonly requestId: string;
}

export interface Engagement {
  readonly id: string;
  readonly title: string;
  readonly kind: EngagementKind;
  readonly state: EngagementState;
  readonly owner: string;
  readonly description: string;
  readonly tags: readonly string[];
  readonly createdTick: number;
  readonly updatedTick: number;
  readonly revision: number;
  readonly stakeholders: readonly Stakeholder[];
  readonly scope: readonly ScopeEntry[];
  readonly objectives: readonly Objective[];
  readonly milestones: readonly Milestone[];
  readonly findings: readonly FindingRef[];
  readonly evidence: readonly EvidenceRef[];
  readonly reports: readonly ReportLink[];
  readonly activity: readonly ActivityEntry[];
  readonly transitions: readonly StateTransition[];
  readonly metadata: Readonly<Record<string, string>>;
}

export interface EngagementDigest {
  readonly id: string;
  readonly state: EngagementState;
  readonly scopeCount: number;
  readonly objectiveCount: number;
  readonly doneCount: number;
  readonly openCount: number;
  readonly blockedCount: number;
  readonly milestoneCount: number;
  readonly dueCount: number;
  readonly missedCount: number;
  readonly findingCount: number;
  readonly highSeverityCount: number;
  readonly evidenceCount: number;
  readonly reportCount: number;
  readonly finalReportCount: number;
  readonly activityCount: number;
  readonly transitionCount: number;
  readonly progress: number;
  readonly riskScore: number;
  readonly lastTick: number;
  readonly revision: number;
  readonly ready: boolean;
  readonly blockers: readonly string[];
}

export interface EngagementQuery {
  readonly search: string;
  readonly states: readonly EngagementState[];
  readonly kinds: readonly EngagementKind[];
  readonly priorities: readonly Priority[];
  readonly tags: readonly string[];
  readonly owners: readonly string[];
  readonly sort: SortKey;
  readonly direction: SortDirection;
  readonly page: number;
  readonly perPage: number;
  readonly includeArchived: boolean;
}

export function makeStakeholder(
  init: ModelInput<Stakeholder> = {},
): Stakeholder {
  const id = readStr(init.id).trim();
  const name = readStr(init.name).trim();
  return {
    id,
    name,
    role: normalizeToken(readStr(init.role)),
    email: normalizeEmail(readStr(init.email)),
    primary: readBool(init.primary),
    notes: readStr(init.notes).trim(),
  };
}

export function stakeholderDisplay(value: Stakeholder): string {
  return `${value.name} (${value.role || "contact"})`;
}

export function stakeholderToJson(value: Stakeholder): JsonRecord {
  return {
    id: value.id,
    name: value.name,
    role: value.role,
    email: value.email,
    primary: value.primary,
    notes: value.notes,
  };
}

export function stakeholderFromJson(raw: unknown): Stakeholder {
  const record = isJsonRecord(raw) ? raw : {};
  return makeStakeholder({
    id: readStr(record.id),
    name: readStr(record.name),
    role: readStr(record.role),
    email: readStr(record.email),
    primary: readBool(record.primary),
    notes: readStr(record.notes),
  });
}

export function makeScopeEntry(init: ModelInput<ScopeEntry> = {}): ScopeEntry {
  return {
    id: readStr(init.id).trim(),
    kind: coerceScopeKind(init.kind),
    value: readStr(init.value).trim(),
    description: readStr(init.description).trim(),
    includes: normalizeTags(readStringArray(init.includes)),
    excludes: normalizeTags(readStringArray(init.excludes)),
    priority: coercePriority(init.priority),
    addedTick: clampTick(readInt(init.addedTick)),
  };
}

export function scopeEntryLabel(value: ScopeEntry): string {
  return `${scopeKindLabel(value.kind)}: ${value.value}`;
}

export function scopeEntryHasExclusions(value: ScopeEntry): boolean {
  return value.excludes.length > 0;
}

export function scopeEntryWithExclusion(
  value: ScopeEntry,
  exclusion: string,
): ScopeEntry {
  return makeScopeEntry({
    ...value,
    excludes: [...value.excludes, exclusion],
  });
}

export function scopeEntryToJson(value: ScopeEntry): JsonRecord {
  return {
    id: value.id,
    kind: value.kind,
    value: value.value,
    description: value.description,
    includes: [...value.includes],
    excludes: [...value.excludes],
    priority: value.priority,
    addedTick: value.addedTick,
  };
}

export function scopeEntryFromJson(raw: unknown): ScopeEntry {
  const record = isJsonRecord(raw) ? raw : {};
  return makeScopeEntry({
    id: readStr(record.id),
    kind: record.kind,
    value: readStr(record.value),
    description: readStr(record.description),
    includes: readStringArray(record.includes),
    excludes: readStringArray(record.excludes),
    priority: readFirstDefined(record, "priority", "priority"),
    addedTick: readInt(readFirstDefined(record, "added_tick", "addedTick")),
  });
}

export function makeObjective(init: ModelInput<Objective> = {}): Objective {
  const status = coerceObjectiveStatus(init.status);
  const createdTick = clampTick(readInt(init.createdTick));
  let completedTick = readOptionalInt(init.completedTick);
  if (completedTick !== null) completedTick = clampTick(completedTick);
  if (isObjectiveTerminal(status) && completedTick === null) {
    completedTick = createdTick;
  }
  if (!isObjectiveTerminal(status)) completedTick = null;
  const blockedReason =
    status === ObjectiveStatus.BLOCKED
      ? readStr(init.blockedReason).trim()
      : "";
  return {
    id: readStr(init.id).trim(),
    title: limitedText(readStr(init.title), MAX_TITLE_LENGTH),
    description: limitedText(readStr(init.description), MAX_DESCRIPTION_LENGTH),
    status,
    priority: coercePriority(init.priority),
    dependsOn: uniqueStrings(
      readStringArray(init.dependsOn)
        .map((item) => item.trim())
        .filter(Boolean),
    ),
    owner: normalizeEmail(readStr(init.owner)),
    tags: normalizeTags(readStringArray(init.tags)),
    dueTick:
      readOptionalInt(init.dueTick) === null
        ? null
        : clampTick(readInt(init.dueTick)),
    createdTick,
    completedTick,
    evidence: uniqueStrings(readStringArray(init.evidence)),
    blockedReason,
  };
}

export function objectiveIsDone(value: Objective): boolean {
  return value.status === ObjectiveStatus.DONE;
}

export function objectiveNeedsAttention(value: Objective): boolean {
  return isObjectiveActionable(value.status);
}

export function objectiveDependencyCount(value: Objective): number {
  return value.dependsOn.length;
}

export function objectiveEvidenceCount(value: Objective): number {
  return value.evidence.length;
}

export function objectiveWithStatus(
  value: Objective,
  status: ObjectiveStatus,
  tick: number,
  reason = "",
): Objective {
  const resolved = coerceObjectiveStatus(status);
  const nextTick = clampTick(tick);
  return makeObjective({
    ...value,
    status: resolved,
    completedTick:
      resolved === ObjectiveStatus.DONE
        ? nextTick
        : isObjectiveTerminal(resolved)
          ? nextTick
          : null,
    blockedReason: resolved === ObjectiveStatus.BLOCKED ? reason : "",
  });
}

export function objectiveWithEvidence(
  value: Objective,
  evidenceId: string,
): Objective {
  return makeObjective({
    ...value,
    evidence: [...value.evidence, evidenceId],
  });
}

export function objectiveToJson(value: Objective): JsonRecord {
  return {
    id: value.id,
    title: value.title,
    description: value.description,
    status: value.status,
    priority: value.priority,
    depends_on: [...value.dependsOn],
    owner: value.owner,
    tags: [...value.tags],
    due_tick: value.dueTick,
    created_tick: value.createdTick,
    completed_tick: value.completedTick,
    evidence: [...value.evidence],
    blocked_reason: value.blockedReason,
  };
}

export function objectiveFromJson(raw: unknown): Objective {
  const record = isJsonRecord(raw) ? raw : {};
  return makeObjective({
    id: readStr(record.id),
    title: readStr(record.title),
    description: readStr(record.description),
    status: readFirstDefined(record, "status", "status"),
    priority: readFirstDefined(record, "priority", "priority"),
    dependsOn: readStringArray(
      readFirstDefined(record, "depends_on", "dependsOn"),
    ),
    owner: readStr(record.owner),
    tags: readStringArray(record.tags),
    dueTick:
      readOptionalInt(readFirstDefined(record, "due_tick", "dueTick")) ??
      undefined,
    createdTick: readInt(
      readFirstDefined(record, "created_tick", "createdTick"),
    ),
    completedTick:
      readOptionalInt(
        readFirstDefined(record, "completed_tick", "completedTick"),
      ) ?? undefined,
    evidence: readStringArray(record.evidence),
    blockedReason: readStr(
      readFirstDefined(record, "blocked_reason", "blockedReason"),
    ),
  });
}

export function makeMilestone(init: ModelInput<Milestone> = {}): Milestone {
  const state = coerceMilestoneState(init.state);
  const dueTick = clampTick(readInt(init.dueTick));
  let completedTick = readOptionalInt(init.completedTick);
  if (completedTick !== null) completedTick = clampTick(completedTick);
  if (state === MilestoneState.COMPLETE && completedTick === null) {
    completedTick = dueTick;
  }
  if (state !== MilestoneState.COMPLETE && state !== MilestoneState.MISSED) {
    completedTick = null;
  }
  return {
    id: readStr(init.id).trim(),
    title: limitedText(readStr(init.title), MAX_TITLE_LENGTH),
    description: limitedText(readStr(init.description), MAX_DESCRIPTION_LENGTH),
    dueTick,
    state,
    completedTick,
    owner: normalizeEmail(readStr(init.owner)),
    tags: normalizeTags(readStringArray(init.tags)),
    reminderTicks: clampCount(readInt(init.reminderTicks, 2)),
  };
}

export function milestoneIsOpen(value: Milestone): boolean {
  return isMilestoneOpen(value.state);
}

export function milestoneIsMissed(value: Milestone): boolean {
  return value.state === MilestoneState.MISSED;
}

export function milestoneWithState(
  value: Milestone,
  state: MilestoneState,
  tick: number,
): Milestone {
  const resolved = coerceMilestoneState(state);
  const completedTick =
    resolved === MilestoneState.COMPLETE ? clampTick(tick) : null;
  return makeMilestone({ ...value, state: resolved, completedTick });
}

export function milestoneToJson(value: Milestone): JsonRecord {
  return {
    id: value.id,
    title: value.title,
    description: value.description,
    due_tick: value.dueTick,
    state: value.state,
    completed_tick: value.completedTick,
    owner: value.owner,
    tags: [...value.tags],
    reminder_ticks: value.reminderTicks,
  };
}

export function milestoneFromJson(raw: unknown): Milestone {
  const record = isJsonRecord(raw) ? raw : {};
  return makeMilestone({
    id: readStr(record.id),
    title: readStr(record.title),
    description: readStr(record.description),
    dueTick: readInt(readFirstDefined(record, "due_tick", "dueTick")),
    state: readFirstDefined(record, "state", "state"),
    completedTick:
      readOptionalInt(
        readFirstDefined(record, "completed_tick", "completedTick"),
      ) ?? undefined,
    owner: readStr(record.owner),
    tags: readStringArray(record.tags),
    reminderTicks: readInt(
      readFirstDefined(record, "reminder_ticks", "reminderTicks"),
      2,
    ),
  });
}

export function makeFindingRef(init: ModelInput<FindingRef> = {}): FindingRef {
  return {
    id: readStr(init.id).trim(),
    title: limitedText(readStr(init.title), MAX_TITLE_LENGTH),
    severity: coercePriority(init.severity),
    objectiveId: readStr(init.objectiveId).trim(),
    tick: clampTick(readInt(init.tick)),
    note: readStr(init.note).trim(),
  };
}

export function findingIsHighImpact(value: FindingRef): boolean {
  return isPriorityUrgent(value.severity);
}

export function findingToJson(value: FindingRef): JsonRecord {
  return {
    id: value.id,
    title: value.title,
    severity: value.severity,
    objective_id: value.objectiveId,
    tick: value.tick,
    note: value.note,
  };
}

export function findingFromJson(raw: unknown): FindingRef {
  const record = isJsonRecord(raw) ? raw : {};
  return makeFindingRef({
    id: readStr(record.id),
    title: readStr(record.title),
    severity: readFirstDefined(record, "severity", "severity"),
    objectiveId: readStr(
      readFirstDefined(record, "objective_id", "objectiveId"),
    ),
    tick: readInt(record.tick),
    note: readStr(record.note),
  });
}

export function makeEvidenceRef(
  init: ModelInput<EvidenceRef> = {},
): EvidenceRef {
  const path = readStr(init.path).trim();
  return {
    id: readStr(init.id).trim(),
    kind: normalizeToken(readStr(init.kind)) || "artifact",
    path,
    sha256: normalizeEmail(readStr(init.sha256)),
    objectiveId: readStr(init.objectiveId).trim(),
    tick: clampTick(readInt(init.tick)),
    note: readStr(init.note).trim(),
    sizeBytes: clampCount(readInt(init.sizeBytes)),
  };
}

export function evidenceHasHash(value: EvidenceRef): boolean {
  return /^[0-9a-f]{64}$/.test(value.sha256);
}

export function evidenceDisplayName(value: EvidenceRef): string {
  return value.path.split("/").pop() || value.path;
}

export function evidenceToJson(value: EvidenceRef): JsonRecord {
  return {
    id: value.id,
    kind: value.kind,
    path: value.path,
    sha256: value.sha256,
    objective_id: value.objectiveId,
    tick: value.tick,
    note: value.note,
    size_bytes: value.sizeBytes,
  };
}

export function evidenceFromJson(raw: unknown): EvidenceRef {
  const record = isJsonRecord(raw) ? raw : {};
  return makeEvidenceRef({
    id: readStr(record.id),
    kind: readStr(record.kind),
    path: readStr(record.path),
    sha256: readStr(record.sha256),
    objectiveId: readStr(
      readFirstDefined(record, "objective_id", "objectiveId"),
    ),
    tick: readInt(record.tick),
    note: readStr(record.note),
    sizeBytes: readInt(readFirstDefined(record, "size_bytes", "sizeBytes")),
  });
}

export function makeReportLink(init: ModelInput<ReportLink> = {}): ReportLink {
  const status = normalizeToken(readStr(init.status, "draft")) || "draft";
  return {
    id: readStr(init.id).trim(),
    title: limitedText(readStr(init.title), MAX_TITLE_LENGTH),
    path: readStr(init.path).trim(),
    section: normalizeToken(readStr(init.section)),
    tick: clampTick(readInt(init.tick)),
    status,
  };
}

export function reportIsFinal(value: ReportLink): boolean {
  return (
    value.status === "final" ||
    value.status === "accepted" ||
    value.status === "published"
  );
}

export function reportWithStatus(
  value: ReportLink,
  status: string,
): ReportLink {
  return makeReportLink({ ...value, status });
}

export function reportToJson(value: ReportLink): JsonRecord {
  return {
    id: value.id,
    title: value.title,
    path: value.path,
    section: value.section,
    tick: value.tick,
    status: value.status,
  };
}

export function reportFromJson(raw: unknown): ReportLink {
  const record = isJsonRecord(raw) ? raw : {};
  return makeReportLink({
    id: readStr(record.id),
    title: readStr(record.title),
    path: readStr(record.path),
    section: readStr(record.section),
    tick: readInt(record.tick),
    status: readStr(record.status, "draft"),
  });
}

export function makeActivityEntry(
  init: ModelInput<ActivityEntry> = {},
): ActivityEntry {
  return {
    id: readStr(init.id).trim(),
    tick: clampTick(readInt(init.tick)),
    actor: normalizeToken(readStr(init.actor)) || "system",
    action: normalizeToken(readStr(init.action)) || "updated",
    detail: readStr(init.detail).trim(),
    requestId: readStr(init.requestId).trim(),
    metadata: readPairs(init.metadata).map(
      (pair) => [pair[0], pair[1]] as const,
    ),
  };
}

export function activityLabel(value: ActivityEntry): string {
  return `T${String(value.tick).padStart(6, "0")} ${value.action} by ${value.actor}`;
}

export function activityMetadataValue(
  value: ActivityEntry,
  key: string,
): string {
  const found = value.metadata.find((pair) => pair[0] === key);
  return found ? found[1] : "";
}

export function activityWithMetadata(
  value: ActivityEntry,
  key: string,
  metadataValue: string,
): ActivityEntry {
  const pairs = value.metadata.filter((pair) => pair[0] !== key);
  pairs.push([key, metadataValue] as const);
  return makeActivityEntry({ ...value, metadata: pairs });
}

export function activityToJson(value: ActivityEntry): JsonRecord {
  return {
    id: value.id,
    tick: value.tick,
    actor: value.actor,
    action: value.action,
    detail: value.detail,
    request_id: value.requestId,
    metadata: value.metadata.map((pair) => [pair[0], pair[1]]),
  };
}

export function activityFromJson(raw: unknown): ActivityEntry {
  const record = isJsonRecord(raw) ? raw : {};
  return makeActivityEntry({
    id: readStr(record.id),
    tick: readInt(record.tick),
    actor: readStr(record.actor),
    action: readStr(record.action),
    detail: readStr(record.detail),
    requestId: readStr(readFirstDefined(record, "request_id", "requestId")),
    metadata: readPairs(record.metadata),
  });
}

export function makeStateTransition(
  init: ModelInput<StateTransition> = {},
): StateTransition {
  return {
    id: readStr(init.id).trim(),
    engagementId: readStr(init.engagementId).trim(),
    fromState: coerceState(init.fromState),
    toState: coerceState(init.toState),
    tick: clampTick(readInt(init.tick)),
    actor: normalizeToken(readStr(init.actor)) || "system",
    reason: readStr(init.reason).trim(),
    forced: readBool(init.forced),
    requestId: readStr(init.requestId).trim(),
  };
}

export function transitionLabel(value: StateTransition): string {
  return `${value.fromState} ${value.forced ? "=>" : "->"} ${value.toState}`;
}

export function transitionToJson(value: StateTransition): JsonRecord {
  return {
    id: value.id,
    engagement_id: value.engagementId,
    from_state: value.fromState,
    to_state: value.toState,
    tick: value.tick,
    actor: value.actor,
    reason: value.reason,
    forced: value.forced,
    request_id: value.requestId,
  };
}

export function transitionFromJson(raw: unknown): StateTransition {
  const record = isJsonRecord(raw) ? raw : {};
  return makeStateTransition({
    id: readStr(record.id),
    engagementId: readStr(
      readFirstDefined(record, "engagement_id", "engagementId"),
    ),
    fromState: readFirstDefined(record, "from_state", "fromState"),
    toState: readFirstDefined(record, "to_state", "toState"),
    tick: readInt(record.tick),
    actor: readStr(record.actor),
    reason: readStr(record.reason),
    forced: readBool(record.forced),
    requestId: readStr(readFirstDefined(record, "request_id", "requestId")),
  });
}

export function makeEngagement(init: ModelInput<Engagement> = {}): Engagement {
  const createdTick = clampTick(readInt(init.createdTick));
  const updatedTick = Math.max(
    createdTick,
    clampTick(readInt(init.updatedTick, createdTick)),
  );
  return {
    id: readStr(init.id).trim(),
    title: limitedText(readStr(init.title), MAX_TITLE_LENGTH),
    kind: coerceKind(init.kind),
    state: coerceState(init.state),
    owner: normalizeEmail(readStr(init.owner)),
    description: limitedText(readStr(init.description), MAX_DESCRIPTION_LENGTH),
    tags: normalizeTags(readStringArray(init.tags)),
    createdTick,
    updatedTick,
    revision: Math.max(1, clampCount(readInt(init.revision, 1))),
    stakeholders: readArray(init.stakeholders, stakeholderFromJson),
    scope: readArray(init.scope, scopeEntryFromJson),
    objectives: readArray(init.objectives, objectiveFromJson),
    milestones: readArray(init.milestones, milestoneFromJson),
    findings: readArray(init.findings, findingFromJson),
    evidence: readArray(init.evidence, evidenceFromJson),
    reports: readArray(init.reports, reportFromJson),
    activity: readArray(init.activity, activityFromJson),
    transitions: readArray(init.transitions, transitionFromJson),
    metadata: readStringMap(init.metadata),
  };
}

function readArray<T>(
  value: unknown,
  decoder: (raw: unknown) => T,
): readonly T[] {
  if (!Array.isArray(value)) return [];
  return value.map(decoder);
}

export function engagementDisplayName(value: Engagement): string {
  return `${value.id}: ${value.title}`;
}

export function engagementScopeCount(value: Engagement): number {
  return value.scope.length;
}

export function engagementObjectiveCount(value: Engagement): number {
  return value.objectives.length;
}

export function engagementDoneObjectives(
  value: Engagement,
): readonly Objective[] {
  return value.objectives.filter((item) => objectiveIsDone(item));
}

export function engagementOpenObjectives(
  value: Engagement,
): readonly Objective[] {
  return value.objectives.filter((item) => objectiveNeedsAttention(item));
}

export function engagementBlockedObjectives(
  value: Engagement,
): readonly Objective[] {
  return value.objectives.filter(
    (item) => item.status === ObjectiveStatus.BLOCKED,
  );
}

export function engagementHighFindings(
  value: Engagement,
): readonly FindingRef[] {
  return value.findings.filter((item) => findingIsHighImpact(item));
}

export function engagementFinalReports(
  value: Engagement,
): readonly ReportLink[] {
  return value.reports.filter((item) => reportIsFinal(item));
}

export function engagementLatestActivity(
  value: Engagement,
): ActivityEntry | null {
  return value.activity.length > 0
    ? value.activity[value.activity.length - 1]
    : null;
}

export function engagementAgeTicks(value: Engagement): number {
  return Math.max(0, value.updatedTick - value.createdTick);
}

export function engagementProgress(value: Engagement): number {
  if (value.objectives.length === 0) return 0;
  return engagementDoneObjectives(value).length / value.objectives.length;
}

export function engagementRiskScore(value: Engagement): number {
  const findingWeight = value.findings.reduce(
    (sum, item) => sum + priorityWeight(item.severity),
    0,
  );
  const objectiveWeight = engagementOpenObjectives(value).reduce(
    (sum, item) => sum + priorityWeight(item.priority),
    0,
  );
  return Math.min(100, findingWeight * 2 + objectiveWeight);
}

export function engagementIsArchived(value: Engagement): boolean {
  return value.state === EngagementState.ARCHIVED;
}

export function engagementObjectiveById(
  value: Engagement,
  objectiveId: string,
): Objective | null {
  return value.objectives.find((item) => item.id === objectiveId) ?? null;
}

export function engagementScopeById(
  value: Engagement,
  scopeId: string,
): ScopeEntry | null {
  return value.scope.find((item) => item.id === scopeId) ?? null;
}

export function engagementMilestoneById(
  value: Engagement,
  milestoneId: string,
): Milestone | null {
  return value.milestones.find((item) => item.id === milestoneId) ?? null;
}

export function engagementFindingById(
  value: Engagement,
  findingId: string,
): FindingRef | null {
  return value.findings.find((item) => item.id === findingId) ?? null;
}

export function engagementHasTag(value: Engagement, tag: string): boolean {
  return value.tags.includes(normalizeToken(tag));
}

export function engagementMetadataValue(
  value: Engagement,
  key: string,
): string {
  return value.metadata[key] ?? "";
}

export function engagementWithState(
  value: Engagement,
  state: EngagementState,
): Engagement {
  return makeEngagement({ ...value, state: coerceState(state) });
}

export function engagementWithFields(
  value: Engagement,
  changes: Partial<Engagement>,
): Engagement {
  return makeEngagement({ ...value, ...changes });
}

export function engagementWithScope(
  value: Engagement,
  scope: readonly ScopeEntry[],
  tick: number,
): Engagement {
  return makeEngagement({
    ...value,
    scope,
    updatedTick: Math.max(value.updatedTick, clampTick(tick)),
    revision: value.revision + 1,
  });
}

export function engagementWithObjectives(
  value: Engagement,
  objectives: readonly Objective[],
  tick: number,
): Engagement {
  return makeEngagement({
    ...value,
    objectives,
    updatedTick: Math.max(value.updatedTick, clampTick(tick)),
    revision: value.revision + 1,
  });
}

export function engagementWithMilestones(
  value: Engagement,
  milestones: readonly Milestone[],
  tick: number,
): Engagement {
  return makeEngagement({
    ...value,
    milestones,
    updatedTick: Math.max(value.updatedTick, clampTick(tick)),
    revision: value.revision + 1,
  });
}

export function engagementWithActivity(
  value: Engagement,
  entry: ActivityEntry,
): Engagement {
  return makeEngagement({
    ...value,
    activity: [...value.activity, entry],
    updatedTick: Math.max(value.updatedTick, entry.tick),
    revision: value.revision + 1,
  });
}

export function engagementWithTransition(
  value: Engagement,
  transition: StateTransition,
): Engagement {
  return makeEngagement({
    ...value,
    state: transition.toState,
    transitions: [...value.transitions, transition],
    updatedTick: Math.max(value.updatedTick, transition.tick),
    revision: value.revision + 1,
  });
}

export function engagementToJson(value: Engagement): JsonRecord {
  return {
    id: value.id,
    title: value.title,
    kind: value.kind,
    state: value.state,
    owner: value.owner,
    description: value.description,
    tags: [...value.tags],
    created_tick: value.createdTick,
    updated_tick: value.updatedTick,
    revision: value.revision,
    stakeholders: value.stakeholders.map(stakeholderToJson),
    scope: value.scope.map(scopeEntryToJson),
    objectives: value.objectives.map(objectiveToJson),
    milestones: value.milestones.map(milestoneToJson),
    findings: value.findings.map(findingToJson),
    evidence: value.evidence.map(evidenceToJson),
    reports: value.reports.map(reportToJson),
    activity: value.activity.map(activityToJson),
    transitions: value.transitions.map(transitionToJson),
    metadata: { ...value.metadata },
  };
}

export function engagementFromJson(raw: unknown): Engagement {
  const record = isJsonRecord(raw) ? raw : {};
  return makeEngagement({
    id: readStr(record.id),
    title: readStr(record.title),
    kind: readFirstDefined(record, "kind", "kind"),
    state: readFirstDefined(record, "state", "state"),
    owner: readStr(record.owner),
    description: readStr(record.description),
    tags: readStringArray(record.tags),
    createdTick: readInt(
      readFirstDefined(record, "created_tick", "createdTick"),
    ),
    updatedTick: readInt(
      readFirstDefined(record, "updated_tick", "updatedTick"),
    ),
    revision: readInt(record.revision, 1),
    stakeholders: readArray(record.stakeholders, stakeholderFromJson),
    scope: readArray(record.scope, scopeEntryFromJson),
    objectives: readArray(record.objectives, objectiveFromJson),
    milestones: readArray(record.milestones, milestoneFromJson),
    findings: readArray(record.findings, findingFromJson),
    evidence: readArray(record.evidence, evidenceFromJson),
    reports: readArray(record.reports, reportFromJson),
    activity: readArray(record.activity, activityFromJson),
    transitions: readArray(record.transitions, transitionFromJson),
    metadata: readStringMap(record.metadata),
  });
}

export function makeEngagementDigest(
  init: ModelInput<EngagementDigest> = {},
): EngagementDigest {
  return {
    id: readStr(init.id).trim(),
    state: coerceState(init.state),
    scopeCount: clampCount(readInt(init.scopeCount)),
    objectiveCount: clampCount(readInt(init.objectiveCount)),
    doneCount: clampCount(readInt(init.doneCount)),
    openCount: clampCount(readInt(init.openCount)),
    blockedCount: clampCount(readInt(init.blockedCount)),
    milestoneCount: clampCount(readInt(init.milestoneCount)),
    dueCount: clampCount(readInt(init.dueCount)),
    missedCount: clampCount(readInt(init.missedCount)),
    findingCount: clampCount(readInt(init.findingCount)),
    highSeverityCount: clampCount(readInt(init.highSeverityCount)),
    evidenceCount: clampCount(readInt(init.evidenceCount)),
    reportCount: clampCount(readInt(init.reportCount)),
    finalReportCount: clampCount(readInt(init.finalReportCount)),
    activityCount: clampCount(readInt(init.activityCount)),
    transitionCount: clampCount(readInt(init.transitionCount)),
    progress: Math.min(1, Math.max(0, readNumber(init.progress))),
    riskScore: Math.min(100, clampCount(readInt(init.riskScore), 100)),
    lastTick: clampTick(readInt(init.lastTick)),
    revision: Math.max(1, clampCount(readInt(init.revision, 1))),
    ready: readBool(init.ready),
    blockers: uniqueStrings(readStringArray(init.blockers)),
  };
}

export function digestEngagement(value: Engagement): EngagementDigest {
  const blockers: string[] = [];
  if (value.owner.length === 0) blockers.push("missing_owner");
  if (value.scope.length === 0) blockers.push("missing_scope");
  if (value.objectives.length === 0) blockers.push("missing_objectives");
  if (value.findings.length === 0) blockers.push("missing_findings");
  if (engagementFinalReports(value).length === 0) {
    blockers.push("missing_final_report");
  }
  const openCount = engagementOpenObjectives(value).length;
  if (openCount > 0) blockers.push("open_objectives");
  return makeEngagementDigest({
    id: value.id,
    state: value.state,
    scopeCount: value.scope.length,
    objectiveCount: value.objectives.length,
    doneCount: engagementDoneObjectives(value).length,
    openCount,
    blockedCount: engagementBlockedObjectives(value).length,
    milestoneCount: value.milestones.length,
    dueCount: value.milestones.filter(
      (item) => item.state === MilestoneState.DUE,
    ).length,
    missedCount: value.milestones.filter((item) => milestoneIsMissed(item))
      .length,
    findingCount: value.findings.length,
    highSeverityCount: engagementHighFindings(value).length,
    evidenceCount: value.evidence.length,
    reportCount: value.reports.length,
    finalReportCount: engagementFinalReports(value).length,
    activityCount: value.activity.length,
    transitionCount: value.transitions.length,
    progress: engagementProgress(value),
    riskScore: engagementRiskScore(value),
    lastTick: value.updatedTick,
    revision: value.revision,
    ready: blockers.length === 0,
    blockers,
  });
}

export function digestToJson(value: EngagementDigest): JsonRecord {
  return {
    id: value.id,
    state: value.state,
    scope_count: value.scopeCount,
    objective_count: value.objectiveCount,
    done_count: value.doneCount,
    open_count: value.openCount,
    blocked_count: value.blockedCount,
    milestone_count: value.milestoneCount,
    due_count: value.dueCount,
    missed_count: value.missedCount,
    finding_count: value.findingCount,
    high_severity_count: value.highSeverityCount,
    evidence_count: value.evidenceCount,
    report_count: value.reportCount,
    final_report_count: value.finalReportCount,
    activity_count: value.activityCount,
    transition_count: value.transitionCount,
    progress: value.progress,
    risk_score: value.riskScore,
    last_tick: value.lastTick,
    revision: value.revision,
    ready: value.ready,
    blockers: [...value.blockers],
  };
}

export function digestFromJson(raw: unknown): EngagementDigest {
  const record = isJsonRecord(raw) ? raw : {};
  return makeEngagementDigest({
    id: readStr(record.id),
    state: readFirstDefined(record, "state", "state"),
    scopeCount: readInt(readFirstDefined(record, "scope_count", "scopeCount")),
    objectiveCount: readInt(
      readFirstDefined(record, "objective_count", "objectiveCount"),
    ),
    doneCount: readInt(readFirstDefined(record, "done_count", "doneCount")),
    openCount: readInt(readFirstDefined(record, "open_count", "openCount")),
    blockedCount: readInt(
      readFirstDefined(record, "blocked_count", "blockedCount"),
    ),
    milestoneCount: readInt(
      readFirstDefined(record, "milestone_count", "milestoneCount"),
    ),
    dueCount: readInt(readFirstDefined(record, "due_count", "dueCount")),
    missedCount: readInt(
      readFirstDefined(record, "missed_count", "missedCount"),
    ),
    findingCount: readInt(
      readFirstDefined(record, "finding_count", "findingCount"),
    ),
    highSeverityCount: readInt(
      readFirstDefined(record, "high_severity_count", "highSeverityCount"),
    ),
    evidenceCount: readInt(
      readFirstDefined(record, "evidence_count", "evidenceCount"),
    ),
    reportCount: readInt(
      readFirstDefined(record, "report_count", "reportCount"),
    ),
    finalReportCount: readInt(
      readFirstDefined(record, "final_report_count", "finalReportCount"),
    ),
    activityCount: readInt(
      readFirstDefined(record, "activity_count", "activityCount"),
    ),
    transitionCount: readInt(
      readFirstDefined(record, "transition_count", "transitionCount"),
    ),
    progress: readNumber(record.progress),
    riskScore: readInt(readFirstDefined(record, "risk_score", "riskScore")),
    lastTick: readInt(readFirstDefined(record, "last_tick", "lastTick")),
    revision: readInt(record.revision, 1),
    ready: readBool(record.ready),
    blockers: readStringArray(record.blockers),
  });
}

export function makeEngagementQuery(
  init: ModelInput<EngagementQuery> = {},
): EngagementQuery {
  return {
    search: readStr(init.search).trim(),
    states: readCoercedArray(init.states, coerceState, validStates()),
    kinds: readCoercedArray(init.kinds, coerceKind, validKinds()),
    priorities: readCoercedArray(
      init.priorities,
      coercePriority,
      validPriorities(),
    ),
    tags: normalizeTags(readStringArray(init.tags)),
    owners: uniqueStrings(
      readStringArray(init.owners)
        .map((item) => normalizeEmail(item))
        .filter(Boolean),
    ),
    sort: coerceSortKey(init.sort),
    direction: coerceSortDirection(init.direction),
    page: Math.max(1, clampCount(readInt(init.page, 1))),
    perPage: Math.min(
      MAX_PER_PAGE,
      Math.max(
        1,
        clampCount(readInt(init.perPage, DEFAULT_PER_PAGE), MAX_PER_PAGE),
      ),
    ),
    includeArchived: readBool(init.includeArchived, false),
  };
}

export function defaultQuery(): EngagementQuery {
  return makeEngagementQuery();
}

export function queryToJson(value: EngagementQuery): JsonRecord {
  return {
    search: value.search,
    states: [...value.states],
    kinds: [...value.kinds],
    priorities: [...value.priorities],
    tags: [...value.tags],
    owners: [...value.owners],
    sort: value.sort,
    direction: value.direction,
    page: value.page,
    per_page: value.perPage,
    include_archived: value.includeArchived,
  };
}

export function queryFromJson(raw: unknown): EngagementQuery {
  const record = isJsonRecord(raw) ? raw : {};
  return makeEngagementQuery({
    search: readStr(record.search),
    states: readStringArray(record.states).map(coerceState),
    kinds: readStringArray(record.kinds).map(coerceKind),
    priorities: readStringArray(record.priorities).map(coercePriority),
    tags: readStringArray(record.tags),
    owners: readStringArray(record.owners),
    sort: record.sort,
    direction: record.direction,
    page: readInt(readFirstDefined(record, "page", "page"), 1),
    perPage: readInt(
      readFirstDefined(record, "per_page", "perPage"),
      DEFAULT_PER_PAGE,
    ),
    includeArchived: readBool(
      readFirstDefined(record, "include_archived", "includeArchived"),
      false,
    ),
  });
}

export function queryMatchesEngagement(
  query: EngagementQuery,
  value: Engagement,
): boolean {
  if (!query.includeArchived && engagementIsArchived(value)) return false;
  if (!query.states.includes(value.state)) return false;
  if (!query.kinds.includes(value.kind)) return false;
  if (query.owners.length > 0 && !query.owners.includes(value.owner)) {
    return false;
  }
  if (
    query.tags.length > 0 &&
    !query.tags.every((tag) => value.tags.includes(tag))
  ) {
    return false;
  }
  if (query.priorities.length > 0) {
    const priorities = value.objectives.map((item) => item.priority);
    const findings = value.findings.map((item) => item.severity);
    if (
      ![...priorities, ...findings].some((item) =>
        query.priorities.includes(item),
      )
    ) {
      return false;
    }
  }
  const search = normalizeToken(query.search);
  if (search.length > 0) {
    const haystack = normalizeToken(
      [
        value.id,
        value.title,
        value.owner,
        value.description,
        ...value.tags,
      ].join(" "),
    );
    if (!haystack.includes(search)) return false;
  }
  return true;
}

export function engagementSortValue(
  value: Engagement,
  key: SortKey,
): string | number {
  switch (key) {
    case "updated":
      return value.updatedTick;
    case "created":
      return value.createdTick;
    case "title":
      return value.title.toLowerCase();
    case "state":
      return stateRank(value.state);
    case "kind":
      return value.kind;
    case "owner":
      return value.owner;
    case "risk":
      return engagementRiskScore(value);
    case "progress":
      return engagementProgress(value);
    default:
      return 0;
  }
}

export function compareEngagements(
  left: Engagement,
  right: Engagement,
  query: EngagementQuery,
): number {
  const leftValue = engagementSortValue(left, query.sort);
  const rightValue = engagementSortValue(right, query.sort);
  let result = 0;
  if (typeof leftValue === "number" && typeof rightValue === "number") {
    result = leftValue - rightValue;
  } else {
    result = String(leftValue).localeCompare(String(rightValue));
  }
  if (result === 0) result = left.id.localeCompare(right.id);
  return query.direction === "asc" ? result : -result;
}

export function queryEngagements(
  values: readonly Engagement[],
  query: EngagementQuery,
): Engagement[] {
  return values
    .filter((item) => queryMatchesEngagement(query, item))
    .sort((left, right) => compareEngagements(left, right, query));
}

export function paginateEngagements(
  values: readonly Engagement[],
  query: EngagementQuery,
): Engagement[] {
  const start = (query.page - 1) * query.perPage;
  return values.slice(start, start + query.perPage);
}

export function queryFacetTags(
  values: readonly Engagement[],
): readonly string[] {
  const tags = new Set<string>();
  for (const value of values) {
    for (const tag of value.tags) tags.add(tag);
  }
  return Array.from(tags).sort();
}

export function queryFacetOwners(
  values: readonly Engagement[],
): readonly string[] {
  const owners = new Set<string>();
  for (const value of values) {
    if (value.owner.length > 0) owners.add(value.owner);
  }
  return Array.from(owners).sort();
}

export function queryFilterCount(query: EngagementQuery): number {
  return (
    (query.search.length > 0 ? 1 : 0) +
    (query.states.length < validStates().length ? 1 : 0) +
    (query.kinds.length < validKinds().length ? 1 : 0) +
    (query.priorities.length < validPriorities().length ? 1 : 0) +
    query.tags.length +
    query.owners.length
  );
}

export function querySummary(query: EngagementQuery): string {
  const parts = [
    query.search.length > 0 ? `search:${query.search}` : "search:all",
    `sort:${query.sort}:${query.direction}`,
    `page:${query.page}`,
    `perPage:${query.perPage}`,
    query.includeArchived ? "archives:included" : "archives:hidden",
  ];
  return parts.join(" ");
}
