import assert from "node:assert/strict";
import test from "node:test";

import {
  EngagementKind,
  EngagementState,
  MilestoneState,
  ObjectiveStatus,
  Priority,
  ScopeKind,
  type Engagement,
  activityFromJson,
  activityLabel,
  activityMetadataValue,
  coerceKind,
  coerceMilestoneState,
  coerceObjectiveStatus,
  coercePriority,
  coerceScopeKind,
  coerceSortDirection,
  coerceSortKey,
  coerceState,
  compareEngagements,
  defaultQuery,
  digestEngagement,
  digestFromJson,
  digestToJson,
  engagementAgeTicks,
  engagementBlockedObjectives,
  engagementDisplayName,
  engagementFinalReports,
  engagementFromJson,
  engagementHighFindings,
  engagementMetadataValue,
  engagementObjectiveById,
  engagementOpenObjectives,
  engagementProgress,
  engagementRiskScore,
  engagementToJson,
  evidenceDisplayName,
  evidenceFromJson,
  evidenceHasHash,
  findingFromJson,
  isActiveState,
  isMilestoneOpen,
  isObjectiveTerminal,
  isOpenState,
  isPriorityUrgent,
  isScopeRange,
  isTerminalState,
  kindCode,
  kindDescription,
  kindLabel,
  makeActivityEntry,
  makeEngagement,
  makeEngagementDigest,
  makeEngagementQuery,
  makeEvidenceRef,
  makeFindingRef,
  makeMilestone,
  makeObjective,
  makeReportLink,
  makeScopeEntry,
  makeStakeholder,
  makeStateTransition,
  milestoneStateLabel,
  normalizeEmail,
  normalizeTags,
  normalizeToken,
  objectiveFromJson,
  objectiveStatusLabel,
  objectiveWithEvidence,
  objectiveWithStatus,
  paginateEngagements,
  priorityLabel,
  priorityWeight,
  queryEngagements,
  queryFilterCount,
  queryFacetOwners,
  queryFacetTags,
  queryFromJson,
  queryMatchesEngagement,
  querySummary,
  queryToJson,
  readPairs,
  readStringArray,
  reportFromJson,
  reportIsFinal,
  scopeEntryFromJson,
  scopeEntryLabel,
  scopeEntryToJson,
  scopeEntryWithExclusion,
  scopeKindDescription,
  scopeKindLabel,
  sortKeyLabel,
  stakeholderDisplay,
  stakeholderFromJson,
  stateDescription,
  stateLabel,
  stateRank,
  transitionFromJson,
  transitionLabel,
  transitionToJson,
  validKinds,
  validMilestoneStates,
  validObjectiveStatuses,
  validPriorities,
  validScopeKinds,
  validSortKeys,
  validStates,
} from "../src/features/v6-engagement-lifecycle/types";
import {
  formatActivityLine,
  formatActor,
  formatAlphaCode,
  formatAverage,
  formatBoardHeading,
  formatBoardKey,
  formatBooleanValue,
  formatBytes,
  formatClamped,
  formatColumnKey,
  formatCount,
  formatCountLabel,
  formatDelta,
  formatDigestLine,
  formatEnumToken,
  formatInitials,
  formatLine,
  formatLowerToken,
  formatMaximum,
  formatMilestoneDue,
  formatMinimum,
  formatObjectiveProgress,
  formatOptional,
  formatOrdinal,
  formatOwner,
  formatPad,
  formatPercent,
  formatProgress,
  formatQuoted,
  formatRiskBand,
  formatScopeSummary,
  formatSeparator,
  formatShortcut,
  formatSlug,
  formatStateChipText,
  formatStatusBar,
  formatSum,
  formatTableRow,
  formatTagList,
  formatTick,
  formatTickRange,
  formatTransitionLine,
  formatTruncation,
  formatTruncatedWords,
  formatTwoDigits,
  formatUpperToken,
  formatWrap,
  pluralize,
  priorityName,
  priorityRank,
  shortId,
  sortBy,
  stateLabel as formatStateLabel,
  truncate,
} from "../src/features/v6-engagement-lifecycle/format";
import {
  DETAIL_TABS,
  GROUP_OPTIONS,
  HISTORY_LIMIT,
  boardActionName,
  boardActivityFeed,
  boardColumns,
  boardSnapshot,
  boardDueMilestones,
  boardEngagementById,
  boardFromJson,
  boardHasEngagement,
  boardMetrics,
  boardNextTick,
  boardNotesCount,
  boardOpenObjectives,
  boardSummary,
  boardToJson,
  boardTransitionOptions,
  boardUniqueOwners,
  canRedo,
  canUndo,
  commitBoard,
  detailTabIndex,
  detailTabLabel,
  dialogTitle,
  facetOwners,
  facetTags,
  groupedEngagements,
  groupKey,
  groupLabel,
  hasActiveFilters,
  initialBoardState,
  initialScopeDraft,
  makeNotice,
  nextSelection,
  noticeSummary,
  parseActivity,
  parseDetailTab,
  parseGroupBy,
  parseMilestone,
  parseObjective,
  previousSelection,
  reduceBoard,
  restoreSnapshot,
  scopeDraftEntry,
  scopeDraftErrors,
  scopeDraftField,
  scopeDraftSummary,
  scopeDraftTokens,
  selectedDigest,
  selectedEngagement,
  selectedIndex,
  setScopeDraftField,
  shiftDetailTab,
  undoBoard,
  visibleEngagements,
  visibleStateCounts,
} from "../src/features/v6-engagement-lifecycle/state";
import {
  API_METHODS,
  LocalEngagementClient,
  LocalEngagementClientError,
  MemoryStore,
  asArray,
  clientSummary,
  coerceKindForApi,
  createMemoryTransport,
  describeEnvelope,
  describeMethod,
  envelopeStatus,
  errorEnvelope,
  etagFor,
  isApiFailure,
  isApiMethod,
  isApiSuccess,
  isFresh,
  isGuardFailure,
  isNotFound,
  makeApiMeta,
  makeRequest,
  parseRequest,
  makeSeedEngagements,
  mergeEtags,
  methodNames,
  nextRequestId,
  parseEnvelope,
  parseQueryResult,
  parseReportStatus,
  queryFromApi,
  reportWithFinalStatus,
  serializeEngagementForApi,
  sortKeysForApi,
  stableStringify,
  successEnvelope,
  transitionGuard,
  unwrapEnvelope,
} from "../src/features/v6-engagement-lifecycle/api";
import {
  activityAriaLabel,
  boardHelpText,
  cardAriaLabel,
  cardKeyAction,
  cardProgressWidth,
  chipClass,
  chipCountText,
  columnAriaLabel,
  detailTabAriaLabel,
  dialogHelpText,
  dialogInitialFocus,
  dialogKeyAction,
  emptyBoardMessage,
  evidenceAriaLabel,
  filterChipLabel,
  filterSummary,
  groupTimeline,
  milestoneActionLabel,
  milestoneTone,
  objectiveActionLabel,
  objectiveChipTone,
  priorityChipTone,
  priorityChipId,
  reportAriaLabel,
  scopeErrorText,
  scopeFieldLabel,
  stateChipId,
  stateChipTone,
  tabKeyAction,
  timelineBucketSize,
} from "../src/features/v6-engagement-lifecycle/components";
import {
  SURFACE_SHORTCUTS,
  surfaceActivitySummary,
  surfaceAriaLabel,
  surfaceBoardHint,
  surfaceDetailHeading,
  surfaceDialogFields,
  surfaceHeaderCounts,
  surfaceKeyboardAction,
  surfaceNewEngagement,
  surfaceNoticeKind,
  surfaceScopeDraftField,
  surfaceShortcutHint,
  surfaceStateClass,
  surfaceSubtitle,
  surfaceTargetOptions,
  surfaceTickLabel,
  surfaceTitle,
} from "../src/features/v6-engagement-lifecycle/EngagementSurface";

function engagement(overrides: Partial<Engagement> = {}): Engagement {
  return makeEngagement({
    id: "eng-001",
    title: "Web application assessment",
    kind: EngagementKind.PENTEST,
    state: EngagementState.DRAFT,
    owner: "lead@local.invalid",
    description: "Authorized test of the staging application.",
    tags: ["web", "staging"],
    createdTick: 4,
    updatedTick: 12,
    revision: 3,
    stakeholders: [
      makeStakeholder({
        id: "sh-1",
        name: "Ada Lovelace",
        role: "Owner",
        primary: true,
      }),
    ],
    scope: [
      makeScopeEntry({
        id: "sc-1",
        kind: ScopeKind.DOMAIN,
        value: "example.com",
        excludes: ["prod.example.com"],
        addedTick: 5,
      }),
    ],
    objectives: [
      makeObjective({
        id: "obj-1",
        title: "Map the attack surface",
        status: ObjectiveStatus.DONE,
        priority: Priority.HIGH,
        createdTick: 6,
        completedTick: 9,
      }),
      makeObjective({
        id: "obj-2",
        title: "Test authentication",
        status: ObjectiveStatus.ACTIVE,
        priority: Priority.CRITICAL,
        dependsOn: ["obj-1"],
        createdTick: 7,
      }),
    ],
    milestones: [
      makeMilestone({
        id: "ms-1",
        title: "Scope signed",
        dueTick: 8,
        state: MilestoneState.COMPLETE,
        completedTick: 8,
      }),
      makeMilestone({ id: "ms-2", title: "Draft report", dueTick: 20 }),
    ],
    findings: [
      makeFindingRef({
        id: "f-1",
        title: "Weak session cookie",
        severity: Priority.HIGH,
        tick: 10,
      }),
    ],
    evidence: [
      makeEvidenceRef({
        id: "ev-1",
        kind: "screenshot",
        path: "evidence/auth-cookie.png",
        sha256: "a".repeat(64),
        sizeBytes: 2048,
      }),
    ],
    reports: [
      makeReportLink({
        id: "rp-1",
        title: "Draft report",
        path: "reports/draft.md",
        status: "draft",
      }),
    ],
    activity: [
      makeActivityEntry({
        id: "ac-1",
        tick: 11,
        actor: "lead",
        action: "objective_status",
        detail: "obj-1 done",
      }),
    ],
    transitions: [],
    metadata: { source: "local" },
    ...overrides,
  });
}

function engagements(): readonly Engagement[] {
  return [
    engagement(),
    engagement({
      id: "eng-002",
      title: "Bug bounty triage",
      kind: EngagementKind.BUG_BOUNTY,
      state: EngagementState.ACTIVE,
      owner: "triage@local.invalid",
      updatedTick: 30,
      tags: ["bounty", "web"],
    }),
    engagement({
      id: "eng-003",
      title: "Internal review",
      kind: EngagementKind.INTERNAL,
      state: EngagementState.ARCHIVED,
      owner: "",
      updatedTick: 40,
      tags: ["internal"],
    }),
  ];
}

test("string enums expose stable values", () => {
  assert.equal(EngagementKind.PENTEST, "pentest");
  assert.equal(EngagementState.REPORTING, "reporting");
  assert.equal(ScopeKind.IP_RANGE, "ip_range");
  assert.equal(ObjectiveStatus.BLOCKED, "blocked");
  assert.equal(MilestoneState.MISSED, "missed");
  assert.equal(Priority.CRITICAL, "critical");
  assert.equal(validStates().length, 6);
  assert.equal(validKinds().length, 5);
  assert.equal(validScopeKinds().length, 6);
  assert.equal(validObjectiveStatuses().length, 5);
  assert.equal(validMilestoneStates().length, 4);
  assert.equal(validPriorities().length, 4);
  assert.equal(validSortKeys().length, 8);
});

test("labels, codes, and descriptions are complete", () => {
  for (const state of validStates()) {
    assert.ok(stateLabel(state).length > 0);
    assert.ok(stateDescription(state).length > 0);
    assert.ok(stateRank(state) >= 0);
  }
  for (const kind of validKinds()) {
    assert.ok(kindLabel(kind).length > 0);
    assert.ok(kindCode(kind).length > 0);
    assert.ok(kindDescription(kind).length > 0);
  }
  for (const scope of validScopeKinds()) {
    assert.ok(scopeKindLabel(scope).length > 0);
    assert.ok(scopeKindDescription(scope).length > 0);
  }
  for (const status of validObjectiveStatuses()) {
    assert.ok(objectiveStatusLabel(status).length > 0);
  }
  for (const state of validMilestoneStates()) {
    assert.ok(milestoneStateLabel(state).length > 0);
  }
  for (const priority of validPriorities()) {
    assert.ok(priorityLabel(priority).length > 0);
    assert.ok(priorityWeight(priority) >= 1);
  }
  assert.equal(sortKeyLabel("risk"), "Risk score");
});

test("coercion accepts values and names and falls back safely", () => {
  assert.equal(coerceState("ACTIVE"), EngagementState.ACTIVE);
  assert.equal(coerceState("paused"), EngagementState.PAUSED);
  assert.equal(coerceState(42), EngagementState.DRAFT);
  assert.equal(coerceKind("Bug_Bounty"), EngagementKind.BUG_BOUNTY);
  assert.equal(coerceKind(null), EngagementKind.RESEARCH);
  assert.equal(coerceScopeKind("ip_range"), ScopeKind.IP_RANGE);
  assert.equal(coerceScopeKind("x"), ScopeKind.HOST);
  assert.equal(coerceObjectiveStatus("done"), ObjectiveStatus.DONE);
  assert.equal(coerceObjectiveStatus("x"), ObjectiveStatus.PLANNED);
  assert.equal(coerceMilestoneState("MISSED"), MilestoneState.MISSED);
  assert.equal(coerceMilestoneState("x"), MilestoneState.UPCOMING);
  assert.equal(coercePriority("critical"), Priority.CRITICAL);
  assert.equal(coercePriority("x"), Priority.MEDIUM);
  assert.equal(coerceSortKey("progress"), "progress");
  assert.equal(coerceSortKey("x"), "updated");
  assert.equal(coerceSortDirection("ASCENDING"), "asc");
  assert.equal(coerceSortDirection("x"), "desc");
});

test("predicates classify lifecycle values", () => {
  assert.equal(isTerminalState(EngagementState.CLOSED), true);
  assert.equal(isTerminalState(EngagementState.ACTIVE), false);
  assert.equal(isOpenState(EngagementState.PAUSED), true);
  assert.equal(isActiveState(EngagementState.REPORTING), true);
  assert.equal(isActiveState(EngagementState.DRAFT), false);
  assert.equal(isObjectiveTerminal(ObjectiveStatus.SKIPPED), true);
  assert.equal(isObjectiveTerminal(ObjectiveStatus.PLANNED), false);
  assert.equal(isMilestoneOpen(MilestoneState.DUE), true);
  assert.equal(isMilestoneOpen(MilestoneState.COMPLETE), false);
  assert.equal(isPriorityUrgent(Priority.HIGH), true);
  assert.equal(isPriorityUrgent(Priority.LOW), false);
  assert.equal(isScopeRange(ScopeKind.NETWORK), true);
  assert.equal(isScopeRange(ScopeKind.HOST), false);
});

test("token normalization deduplicates and orders tags", () => {
  assert.equal(normalizeToken("  Web-App  Testing "), "web_app_testing");
  assert.equal(normalizeToken("___"), "");
  assert.deepEqual(normalizeTags(["Web App", "web-app", "", "api"]), [
    "web_app",
    "api",
  ]);
  assert.equal(normalizeEmail(" Lead@Local.INVALID "), "lead@local.invalid");
  assert.deepEqual(readStringArray(["a", 1, "b"]), ["a", "b"]);
  assert.deepEqual(
    readPairs([
      ["a", "b"],
      ["c", 1],
    ]),
    [["a", "b"]],
  );
});

test("stakeholder factory and serialization are stable", () => {
  const value = makeStakeholder({
    id: " sh-1 ",
    name: " Ada Lovelace ",
    role: " Lead Contact ",
    email: " ADA@LOCAL.INVALID ",
    primary: true,
  });
  assert.equal(value.role, "lead_contact");
  assert.equal(value.email, "ada@local.invalid");
  assert.equal(stakeholderDisplay(value), "Ada Lovelace (lead_contact)");
  const round = stakeholderFromJson(JSON.parse(JSON.stringify(value)));
  assert.deepEqual(round, value);
});

test("scope entries normalize includes and exclusions", () => {
  const entry = makeScopeEntry({
    id: "sc-1",
    kind: ScopeKind.DOMAIN,
    value: " example.com ",
    includes: ["api.example.com", "API.EXAMPLE.COM"],
    excludes: ["prod.example.com"],
  });
  assert.equal(entry.value, "example.com");
  assert.deepEqual(entry.includes, ["api.example.com"]);
  assert.equal(scopeEntryLabel(entry), "Domain: example.com");
  assert.equal(
    scopeEntryWithExclusion(entry, "secret.example.com").excludes.length,
    2,
  );
  const raw = JSON.parse(JSON.stringify(scopeEntryToJson(entry)));
  const round = scopeEntryFromJson({
    ...raw,
    includes: entry.includes,
    excludes: entry.excludes,
  });
  assert.deepEqual(round.includes, entry.includes);
});

test("objectives track dependencies, evidence, and completion ticks", () => {
  const objective = makeObjective({
    id: "obj-1",
    title: " Test auth ",
    status: ObjectiveStatus.ACTIVE,
    dependsOn: ["obj-0", "obj-0", ""],
    createdTick: 3,
  });
  assert.equal(objective.title, "Test auth");
  assert.deepEqual(objective.dependsOn, ["obj-0"]);
  assert.equal(objective.completedTick, null);
  const done = objectiveWithStatus(objective, ObjectiveStatus.DONE, 9);
  assert.equal(done.completedTick, 9);
  assert.equal(done.status, ObjectiveStatus.DONE);
  const withEvidence = objectiveWithEvidence(done, "ev-9");
  assert.deepEqual(withEvidence.evidence, ["ev-9"]);
  const raw = {
    id: withEvidence.id,
    title: withEvidence.title,
    status: withEvidence.status,
    priority: withEvidence.priority,
    depends_on: withEvidence.dependsOn,
    created_tick: withEvidence.createdTick,
    completed_tick: withEvidence.completedTick,
    evidence: withEvidence.evidence,
  };
  const round = objectiveFromJson(raw);
  assert.deepEqual(round.evidence, withEvidence.evidence);
  assert.equal(round.completedTick, 9);
});

test("milestones derive completion bookkeeping", () => {
  const milestone = makeMilestone({
    id: "ms-1",
    title: "Kickoff",
    dueTick: 12,
    state: MilestoneState.COMPLETE,
  });
  assert.equal(milestone.completedTick, 12);
  const missed = makeMilestone({
    id: "ms-2",
    dueTick: 4,
    state: MilestoneState.MISSED,
  });
  assert.equal(missed.completedTick, null);
  assert.equal(validMilestoneStates().includes(missed.state), true);
});

test("finding, evidence, and report references normalize", () => {
  const finding = findingFromJson({
    id: "f-1",
    severity: "critical",
    objective_id: "obj-1",
    tick: 8,
  });
  assert.equal(finding.severity, Priority.CRITICAL);
  assert.equal(finding.objectiveId, "obj-1");
  const evidence = evidenceFromJson({
    id: "ev-1",
    kind: "HTTP Traffic",
    path: "logs/capture.txt",
    sha256: "b".repeat(64),
    size_bytes: 1024,
  });
  assert.equal(evidence.kind, "http_traffic");
  assert.equal(evidenceDisplayName(evidence), "capture.txt");
  assert.equal(evidenceHasHash(evidence), true);
  assert.equal(evidenceHasHash(makeEvidenceRef({ sha256: "short" })), false);
  const report = reportFromJson({ id: "rp-1", status: "FINAL" });
  assert.equal(reportIsFinal(report), true);
});

test("activity entries and transitions serialize with pairs", () => {
  const activity = activityFromJson({
    id: "ac-1",
    tick: 7,
    actor: "lead",
    action: "scope_add",
    metadata: [["scope_id", "sc-1"]],
  });
  assert.equal(activityMetadataValue(activity, "scope_id"), "sc-1");
  assert.ok(activityLabel(activity).startsWith("T000007"));
  assert.equal(formatActivityLine(activity).includes("lead"), true);
  const transition = makeStateTransition({
    id: "tr-1",
    engagementId: "eng-1",
    fromState: EngagementState.DRAFT,
    toState: EngagementState.ACTIVE,
    tick: 9,
    forced: true,
  });
  assert.equal(transitionLabel(transition).includes("=>"), true);
  const round = transitionFromJson(
    JSON.parse(JSON.stringify(transitionToJson(transition))),
  );
  assert.deepEqual(round, transition);
  assert.equal(formatTransitionLine(transition).includes("forced"), true);
});

test("engagement factories, lookups, and derived metrics agree", () => {
  const value = engagement();
  assert.equal(
    engagementDisplayName(value),
    "eng-001: Web application assessment",
  );
  assert.equal(engagementAgeTicks(value), 8);
  assert.equal(engagementProgress(value), 0.5);
  assert.equal(
    engagementObjectiveById(value, "obj-2")?.title,
    "Test authentication",
  );
  assert.equal(engagementOpenObjectives(value).length, 1);
  assert.equal(engagementBlockedObjectives(value).length, 0);
  assert.equal(engagementHighFindings(value).length, 1);
  assert.equal(engagementFinalReports(value).length, 0);
  assert.equal(engagementMetadataValue(value, "source"), "local");
  assert.equal(engagementHasTagLocal(value, "web"), true);
  assert.ok(engagementRiskScore(value) > 0);
});

function engagementHasTagLocal(value: Engagement, tag: string): boolean {
  return value.tags.includes(normalizeToken(tag));
}

test("engagement JSON round-trips through every nested model", () => {
  const original = engagement();
  const raw = JSON.parse(JSON.stringify(engagementToJson(original)));
  const round = engagementFromJson(raw);
  assert.equal(round.id, original.id);
  assert.equal(round.scope.length, 1);
  assert.equal(round.objectives.length, 2);
  assert.equal(round.milestones.length, 2);
  assert.equal(round.evidence.length, 1);
  assert.equal(round.activity.length, 1);
  assert.deepEqual(round.objectives[0].dependsOn, []);
  assert.equal(round.stakeholders[0].primary, true);
});

test("digests summarize readiness and blockers", () => {
  const value = engagement();
  const digest = digestEngagement(value);
  assert.equal(digest.id, value.id);
  assert.equal(digest.objectiveCount, 2);
  assert.equal(digest.doneCount, 1);
  assert.equal(digest.openCount, 1);
  assert.equal(digest.findingCount, 1);
  assert.equal(digest.blockers.includes("missing_final_report"), true);
  assert.equal(digest.ready, false);
  const round = digestFromJson(
    JSON.parse(JSON.stringify(digestToJson(digest))),
  );
  assert.deepEqual(round.blockers, digest.blockers);
  assert.equal(round.progress, digest.progress);
  assert.equal(makeEngagementDigest({ id: "x", progress: 3 }).progress, 1);
});

test("queries filter, sort, facet, and paginate", () => {
  const values = engagements();
  const query = makeEngagementQuery({
    states: [EngagementState.DRAFT, EngagementState.ACTIVE],
    search: "web",
    sort: "updated",
    direction: "desc",
    page: 1,
    perPage: 1,
  });
  const matched = queryEngagements(values, query);
  assert.equal(matched.length, 2);
  assert.equal(matched[0].id, "eng-002");
  assert.equal(paginateEngagements(matched, query).length, 1);
  assert.equal(queryMatchesEngagement(query, values[2]), false);
  assert.equal(queryFilterCount(query), 2);
  assert.deepEqual(queryFacetTags(values), [
    "bounty",
    "internal",
    "staging",
    "web",
  ]);
  assert.deepEqual(queryFacetOwners(values), [
    "lead@local.invalid",
    "triage@local.invalid",
  ]);
  const archived = makeEngagementQuery({ includeArchived: true });
  assert.equal(queryEngagements(values, archived).length, 3);
  assert.ok(querySummary(query).includes("sort:updated:desc"));
  const round = queryFromJson(JSON.parse(JSON.stringify(queryToJson(query))));
  assert.deepEqual(round.tags, query.tags);
  assert.equal(round.direction, "desc");
  assert.equal(defaultQuery().includeArchived, false);
  assert.equal(compareEngagements(values[0], values[1], query) >= 0, true);
});

test("format helpers render ticks, ids, progress, and counts", () => {
  assert.equal(formatTick(7), "T000007");
  assert.equal(formatTick(-3), "T000000");
  assert.equal(shortId("abcdefghijklmnop"), "abcdef…mnop");
  assert.equal(shortId("short"), "short");
  assert.equal(stateLabel("active"), "Active");
  assert.equal(formatStateLabel(EngagementState.CLOSED), "Closed");
  assert.equal(priorityRank(Priority.CRITICAL), 4);
  assert.equal(priorityRank("bogus"), 2);
  assert.equal(priorityName("high"), "high");
  assert.equal(formatProgress(0.5, 4), "##.. 50%");
  assert.equal(formatPercent(0.333), "33%");
  assert.equal(truncate("abcdef", 4), "abc…");
  assert.equal(pluralize(1, "finding"), "finding");
  assert.equal(pluralize(2, "finding"), "findings");
  assert.equal(formatCount(1234), "1.2k");
  assert.equal(formatCountLabel(2, "entry"), "2 entries");
  assert.equal(formatBytes(2048), "2.0 KiB");
  assert.equal(formatTagList(["a", "b", "c", "d"], 2), "a, b +2");
  assert.equal(formatOwner(""), "unassigned");
  assert.equal(formatActor(" lead "), "lead");
});

test("format helpers sort and describe board data", () => {
  const values = [
    { id: "a", score: 1 },
    { id: "b", score: 3 },
    { id: "c", score: 2 },
  ];
  assert.deepEqual(
    sortBy(values, (item) => item.score).map((item) => item.id),
    ["a", "c", "b"],
  );
  assert.deepEqual(
    sortBy(values, (item) => item.score, "desc").map((item) => item.id),
    ["b", "c", "a"],
  );
  assert.ok(formatBoardHeading("Active", 3).includes("3 engagements"));
  assert.ok(formatStatusBar(10, 1, 2, 7).includes("r7"));
  assert.equal(formatBoardKey("In Progress", 2), "in-progress-2");
  assert.equal(formatColumnKey("Reporting"), "reporting");
  assert.equal(formatInitials("Ada Lovelace"), "AL");
  assert.equal(formatDelta(3, 8), "+5");
  assert.equal(formatDelta(8, 3), "-5");
  assert.equal(formatTickRange(2, 9), "T000002–T000009");
  assert.equal(formatRiskBand(80), "critical");
  assert.equal(formatObjectiveProgress(2, 5), "2/5 objectives done");
  assert.equal(formatScopeSummary([]), "no scope entries");
  assert.ok(formatDigestLine(digestEngagement(engagement())).includes("50%"));
  assert.ok(formatBoardHeading("Draft", 2).startsWith("Draft"));
});

test("format helpers cover text utilities", () => {
  assert.equal(formatEnumToken("Hello World!"), "hello-world");
  assert.equal(formatUpperToken("hello world"), "HELLO_WORLD");
  assert.equal(formatLowerToken("Hello World"), "hello_world");
  assert.equal(formatSlug("Hello World"), "hello_world");
  assert.equal(formatStateChipText(EngagementState.ACTIVE), "ACTIVE");
  assert.equal(formatQuoted('say "hi"'), '"say \\"hi\\""');
  assert.equal(formatPad("ab", 4), "ab  ");
  assert.equal(formatLine(3, "-"), "---");
  assert.equal(formatWrap("aa bb cc", 5), "aa bb\ncc");
  assert.equal(formatOrdinal(1), "1st");
  assert.equal(formatOrdinal(12), "12th");
  assert.equal(formatTwoDigits(7), "07");
  assert.equal(formatBooleanValue(true, "y", "n"), "y");
  assert.equal(formatOptional(null), "none");
  assert.equal(formatOptional(4), "T000004");
  assert.equal(formatAverage([2, 4]), "3.0");
  assert.equal(formatSum([1, 2, 3]), "6");
  assert.equal(formatMaximum([1, 9, 3]), 9);
  assert.equal(formatMinimum([1, 9, 3]), 1);
  assert.equal(formatClamped(12, 0, 5), 5);
  assert.equal(formatAlphaCode(26), "AA");
  assert.equal(formatTruncation("abcdef", 3), true);
  assert.equal(formatTruncatedWords("one two three", 2), "one two…");
  assert.equal(formatTableRow(["a", "b"]), "| a | b |");
  assert.equal(formatSeparator(["a", "b"]), "| --- | --- |");
  assert.ok(formatShortcut("undo").includes("Z"));
});

test("board state initializes with selection and empty history", () => {
  const values = engagements();
  const state = initialBoardState(values, { currentTick: 2 });
  assert.equal(state.engagements.length, 3);
  assert.equal(state.selectedId, "eng-001");
  assert.equal(state.groupBy, "state");
  assert.equal(state.currentTick, 2);
  assert.equal(state.revision, 1);
  assert.equal(canUndo(state), false);
  assert.equal(canRedo(state), false);
  assert.deepEqual(state.notices, []);
  assert.equal(visibleEngagements(state).length, 2);
  assert.equal(selectedEngagement(state)?.id, "eng-001");
  assert.ok(selectedDigest(state));
  assert.deepEqual(
    GROUP_OPTIONS.map((item) => item.value),
    ["state", "kind", "owner", "priority", "none"],
  );
  assert.equal(HISTORY_LIMIT, 80);
});

test("board reducer selects, filters, and groups", () => {
  let state = initialBoardState(engagements());
  state = reduceBoard(state, { type: "select", id: "eng-002" });
  assert.equal(state.selectedId, "eng-002");
  assert.equal(nextSelection(state), "eng-001");
  assert.equal(previousSelection(state), "eng-001");
  state = reduceBoard(state, { type: "set-search", value: "bug" });
  assert.equal(visibleEngagements(state).length, 1);
  assert.equal(hasActiveFilters(state), true);
  state = reduceBoard(state, {
    type: "toggle-state",
    value: EngagementState.ACTIVE,
  });
  assert.equal(state.query.states.includes(EngagementState.ACTIVE), false);
  state = reduceBoard(state, { type: "set-group-by", value: "kind" });
  const groups = groupedEngagements(state);
  assert.equal(groups.length, 0);
  assert.equal(groupKey("priority", engagement()), "high");
  assert.equal(groupLabel("state", "active"), "Active");
  state = reduceBoard(state, { type: "reset-query" });
  assert.equal(queryFilterCount(state.query), 0);
});

test("board reducer maintains undo and redo stacks", () => {
  let state = initialBoardState(engagements());
  const originalRevision = state.revision;
  state = reduceBoard(state, { type: "select", id: "eng-003" });
  assert.equal(canUndo(state), true);
  assert.equal(canRedo(state), false);
  state = reduceBoard(state, { type: "undo" });
  assert.equal(state.selectedId, "eng-001");
  assert.equal(canRedo(state), true);
  assert.ok(state.revision > originalRevision);
  state = reduceBoard(state, { type: "redo" });
  assert.equal(state.selectedId, "eng-003");
  const snapshot = boardSnapshot(state);
  const restored = restoreSnapshot(snapshot, state, "restored");
  assert.equal(restored.selectedId, snapshot.selectedId);
  assert.equal(restored.lastAction, "restored");
  const committed = commitBoard(state, { detailOpen: true }, "opened");
  assert.equal(committed.detailOpen, true);
  assert.equal(committed.past.length, state.past.length + 1);
  assert.equal(undoBoard(initialBoardState()).engagements.length, 0);
});

test("scope draft validates tokens and builds entries", () => {
  let draft = initialScopeDraft();
  assert.deepEqual(scopeDraftErrors(draft), ["scope value is required"]);
  draft = setScopeDraftField(draft, "value", " example.com ");
  draft = setScopeDraftField(draft, "kind", "DOMAIN");
  draft = setScopeDraftField(draft, "priority", "high");
  draft = setScopeDraftField(
    draft,
    "includes",
    "api.example.com, staging.example.com",
  );
  draft = setScopeDraftField(draft, "excludes", "prod.example.com");
  assert.deepEqual(scopeDraftErrors(draft), []);
  assert.deepEqual(scopeDraftTokens(draft.includes), [
    "api.example.com",
    "staging.example.com",
  ]);
  assert.equal(scopeDraftSummary(draft).includes("example.com"), true);
  const entry = scopeDraftEntry(draft, 12);
  assert.equal(entry.value, "example.com");
  assert.equal(entry.kind, ScopeKind.DOMAIN);
  assert.equal(entry.priority, Priority.HIGH);
  assert.equal(entry.addedTick, 12);
  const conflict = setScopeDraftField(draft, "excludes", "api.example.com");
  assert.ok(scopeDraftErrors(conflict).length > 0);
  assert.equal(scopeFieldLabel("excludes"), "Excluded targets");
  assert.ok(scopeErrorText(conflict).length > 0);
});

test("board reducer adds and removes scope entries with notices", () => {
  let state = initialBoardState([engagement()]);
  state = reduceBoard(state, {
    type: "set-scope-draft",
    field: "value",
    value: "new.example.com",
  });
  state = reduceBoard(state, { type: "add-scope-entry", tick: 20 });
  assert.equal(selectedEngagement(state)?.scope.length, 2);
  assert.equal(state.notices.length, 1);
  assert.equal(state.scopeDraft.value, "");
  const entry = selectedEngagement(state)?.scope[1];
  assert.ok(entry);
  state = reduceBoard(state, {
    type: "remove-scope-entry",
    scopeId: entry.id,
    tick: 21,
  });
  assert.equal(selectedEngagement(state)?.scope.length, 1);
  assert.equal(state.notices.length, 2);
});

test("board reducer updates objectives and milestones", () => {
  let state = initialBoardState([engagement()]);
  state = reduceBoard(state, {
    type: "set-objective-status",
    engagementId: "eng-001",
    objectiveId: "obj-2",
    status: ObjectiveStatus.DONE,
    tick: 18,
  });
  const objective = selectedEngagement(state)?.objectives[1];
  assert.equal(objective?.status, ObjectiveStatus.DONE);
  assert.equal(objective?.completedTick, 18);
  state = reduceBoard(state, {
    type: "set-milestone-state",
    engagementId: "eng-001",
    milestoneId: "ms-2",
    state: MilestoneState.MISSED,
    tick: 22,
  });
  assert.equal(
    selectedEngagement(state)?.milestones[1].state,
    MilestoneState.MISSED,
  );
  assert.equal(boardDueMilestones(state).length, 1);
  assert.equal(boardOpenObjectives(state).length, 0);
});

test("board reducer records transitions and forced reviews", () => {
  const value = engagement({
    owner: "lead@local.invalid",
    scope: [makeScopeEntry({ id: "sc-1", value: "example.com" })],
    objectives: [makeObjective({ id: "obj-1" })],
  });
  let state = initialBoardState([value]);
  state = reduceBoard(state, {
    type: "transition",
    engagementId: "eng-001",
    toState: EngagementState.ACTIVE,
    tick: 30,
    actor: "lead",
  });
  const transitioned = selectedEngagement(state);
  assert.equal(transitioned?.state, EngagementState.ACTIVE);
  assert.equal(transitioned?.transitions.length, 1);
  assert.equal(transitioned?.activity.length, 2);
  state = reduceBoard(state, {
    type: "transition",
    engagementId: "eng-001",
    toState: EngagementState.PAUSED,
    tick: 31,
    actor: "lead",
    forced: true,
  });
  assert.equal(selectedEngagement(state)?.transitions[1].forced, true);
  assert.equal(state.dialog, null);
  assert.deepEqual(boardTransitionOptions(engagement()), [
    EngagementState.ACTIVE,
    EngagementState.PAUSED,
    EngagementState.REPORTING,
    EngagementState.CLOSED,
  ]);
});

test("board selectors, counts, and serialization behave", () => {
  const state = initialBoardState(engagements(), { currentTick: 5 });
  assert.equal(boardNextTick(state), 41);
  assert.equal(boardNotesCount(state), 12);
  assert.deepEqual(boardUniqueOwners(state), [
    "lead@local.invalid",
    "triage@local.invalid",
    "unassigned",
  ]);
  assert.equal(boardHasEngagement(state, "eng-001"), true);
  assert.equal(boardEngagementById(state, "missing"), null);
  assert.equal(visibleStateCounts(state)[EngagementState.ACTIVE], 1);
  assert.equal(boardColumns(state).length, 6);
  assert.equal(selectedIndex(state), 1);
  assert.equal(accessSelection(state).includes("Draft"), true);
  assert.equal(noticeSummary(state), "no notices");
  assert.equal(dialogTitle("scope"), "Edit scope");
  assert.equal(detailTabLabel("scope"), "Scope");
  assert.equal(detailTabIndex("activity"), 4);
  assert.equal(shiftDetailTab("overview", -1), "report");
  assert.equal(shiftDetailTab("report", 1), "overview");
  assert.equal(DETAIL_TABS.length, 7);
  assert.equal(boardActionName({ type: "undo" }), "undo");
  assert.ok(boardSummary(state).includes("2/3"));
  const metrics = boardMetrics(state);
  assert.equal(metrics.total, 3);
  assert.equal(metrics.open, 2);
  assert.equal(metrics.filtered, 0);
  const json = boardToJson(state);
  assert.equal(json["current_tick"], 5);
  const restored = boardFromJson(json);
  assert.equal(restored.engagements.length, 3);
  const notice = makeNotice("info", "hello", 5, 2);
  assert.equal(notice.id, "info-5-2");
});

test("board parsers accept loose input", () => {
  assert.equal(parseActivity({ tick: 3, action: "created" }).tick, 3);
  assert.equal(parseObjective({ status: "done" }).status, ObjectiveStatus.DONE);
  assert.equal(
    parseMilestone({ state: "missed" }).state,
    MilestoneState.MISSED,
  );
  assert.equal(parseGroupBy("owner"), "owner");
  assert.equal(parseGroupBy("x"), "state");
  assert.equal(parseDetailTab("evidence"), "evidence");
  assert.equal(parseDetailTab("x"), "overview");
  assert.equal(coerceState("closed"), EngagementState.CLOSED);
  assert.equal(coerceScopeKind("domain"), ScopeKind.DOMAIN);
  assert.equal(coercePriority("low"), Priority.LOW);
});

function accessSelection(state: ReturnType<typeof initialBoardState>): string {
  const value = selectedEngagement(state);
  return value
    ? `${stateLabel(value.state)} ${value.title}`
    : "nothing selected";
}

test("api envelopes parse successes and failures", () => {
  const meta = makeApiMeta("req-1", "list", 4, 'W/"abc"');
  const success = successEnvelope([1, 2, 3], meta);
  assert.equal(isApiSuccess(success), true);
  assert.equal(isApiFailure(success), false);
  assert.equal(unwrapEnvelope(success).length, 3);
  assert.equal(isFresh(success, 'W/"abc"'), true);
  const failure = errorEnvelope("bad", "nope", meta, ["detail"]);
  assert.equal(isApiFailure(failure), true);
  assert.equal(describeEnvelope(failure), "bad: nope");
  assert.throws(() => unwrapEnvelope(failure), LocalEngagementClientError);
  assert.equal(envelopeStatus(failure), 400);
  assert.equal(envelopeStatus(success), 200);
  assert.equal(API_METHODS.length, 11);
  assert.deepEqual(API_METHODS.slice(), API_METHODS);
  assert.equal(isApiMethod("digest"), true);
  assert.equal(isApiMethod("nope"), false);
  assert.equal(methodNames().includes("query"), true);
  assert.ok(describeMethod("scope").includes("scope"));
});

test("parseEnvelope validates structure and decodes data", () => {
  const raw = {
    data: { id: "eng-1" },
    meta: {
      request_id: "req-2",
      method: "get",
      tick: 6,
      etag: 'W/"def"',
    },
  };
  const envelope = parseEnvelope(raw, (value) =>
    typeof value === "object" && value !== null && "id" in value
      ? String((value as { id: unknown }).id)
      : "",
  );
  assert.equal(isApiSuccess(envelope), true);
  if (isApiSuccess(envelope)) {
    assert.equal(envelope.data, "eng-1");
    assert.equal(envelope.meta.requestId, "req-2");
  }
  assert.equal(isApiFailure(parseEnvelope(null, (v) => v)), true);
  assert.equal(isApiFailure(parseEnvelope({}, (v) => v)), true);
  const failed = parseEnvelope(
    {
      error: { code: "x", message: "y", details: [] },
      meta: { requestId: "r", method: "m", tick: 1, etag: "" },
    },
    (v) => v,
  );
  assert.equal(isApiFailure(failed), true);
  const decoded = parseEnvelope({ data: 1, meta: { requestId: "r" } }, () => {
    throw new Error("bad decode");
  });
  assert.equal(isApiFailure(decoded), true);
});

test("requests, etags, and stable serialization are deterministic", () => {
  const request = makeRequest("list", { page: 1 }, "req-3");
  assert.equal(request.method, "POST");
  assert.equal(request.headers["x-v6-method"], "list");
  const parsed = parseRequest(request);
  assert.equal(parsed.method, "list");
  assert.deepEqual(parsed.params, { page: 1 });
  assert.deepEqual(parseRequest({ ...request, body: "{" }), {
    method: "",
    params: {},
  });
  assert.equal(stableStringify({ b: 1, a: 2 }), '{"a":2,"b":1}');
  assert.equal(stableStringify([2, 1]), "[2,1]");
  const etag = etagFor({ id: "a" }, 3, "r");
  assert.match(etag, /^W\/"[0-9a-f]{8}"$/);
  assert.equal(etagFor({ id: "b" }, 3, "r") === etag, false);
  assert.deepEqual(mergeEtags({ a: "1" }, { b: "2" }), { a: "1", b: "2" });
  assert.equal(nextRequestId("test", 7), "test-000007");
  assert.deepEqual(asArray([1, 2]), [1, 2]);
  assert.deepEqual(asArray("x"), []);
});

test("transition guards reflect engagement readiness", () => {
  const value = engagement({
    scope: [],
    objectives: [],
    owner: "",
    findings: [],
    reports: [],
  });
  assert.deepEqual(transitionGuard(value, EngagementState.ACTIVE), [
    "owner_required",
    "scope_required",
    "objectives_required",
  ]);
  assert.deepEqual(transitionGuard(value, EngagementState.REPORTING), [
    "findings_required",
  ]);
  const blockers = transitionGuard(value, EngagementState.CLOSED);
  assert.ok(blockers.includes("final_report_required"));
  assert.ok(blockers.includes("objectives_incomplete"));
  assert.ok(
    transitionGuard(value, EngagementState.ARCHIVED).includes(
      "close_before_archive",
    ),
  );
  assert.deepEqual(transitionGuard(engagement(), EngagementState.PAUSED), []);
});

test("memory store and transport maintain monotonic ticks", async () => {
  const store = new MemoryStore({ seed: [engagement()] });
  assert.equal(store.count(), 1);
  assert.equal(store.get("eng-001")?.title, "Web application assessment");
  assert.equal(store.nextTick(), 13);
  assert.equal(store.nextRequestId().startsWith("v6-local"), true);
  assert.equal(store.lastTick(), 13);
  assert.equal(store.requestCount(), 1);
  assert.equal(store.remove("eng-001"), true);
  assert.equal(store.count(), 0);
  const transport = createMemoryTransport({ seed: engagements() });
  const request = makeRequest("list", {}, "req-4");
  const response = await transport(request);
  assert.equal(response.status, 200);
  assert.ok(response.headers.etag);
  assert.equal(JSON.parse(response.body).data.length, 3);
});

test("local client performs typed CRUD and tracks etags", async () => {
  const client = new LocalEngagementClient({ seed: engagements() });
  const listed = await client.list();
  assert.equal(listed.length, 3);
  assert.ok(client.etagFor("list").startsWith("W/"));
  const fetched = await client.get("eng-001");
  assert.equal(fetched.title, "Web application assessment");
  const created = await client.create({
    id: "eng-009",
    title: "Fresh draft",
    kind: EngagementKind.RESEARCH,
  });
  assert.equal(created.state, EngagementState.DRAFT);
  assert.equal(created.activity.length, 1);
  const updated = await client.update("eng-009", { title: "Renamed draft" });
  assert.equal(updated.title, "Renamed draft");
  assert.equal(updated.revision, created.revision + 1);
  assert.equal((await client.list()).length, 4);
  assert.equal(client.requestCount(), 5);
  assert.ok(client.lastRequest());
  assert.ok(client.lastEnvelope());
  assert.equal(Object.keys(client.allEtags()).length, 4);
  assert.ok(clientSummary(client).includes("requests"));
  await assert.rejects(
    () => client.get("missing"),
    (error: unknown) => isNotFound(error),
  );
});

test("local client manages scope, objectives, and milestones", async () => {
  const client = new LocalEngagementClient({ seed: [engagement()] });
  const entry = makeScopeEntry({ id: "sc-2", value: "api.example.com" });
  const scope = await client.scope("eng-001", "add", { entry });
  assert.equal(scope.length, 2);
  const removed = await client.scope("eng-001", "remove", { scopeId: "sc-2" });
  assert.equal(removed.length, 1);
  const objectives = await client.objectives("eng-001");
  assert.equal(objectives.length, 2);
  const changed = await client.objectives("eng-001", "set", {
    objectiveId: "obj-1",
    status: ObjectiveStatus.ACTIVE,
  });
  assert.equal(changed[0].status, ObjectiveStatus.ACTIVE);
  const milestones = await client.milestones("eng-001");
  assert.equal(milestones.length, 2);
  const missed = await client.milestones("eng-001", "set", {
    milestoneId: "ms-1",
    state: MilestoneState.MISSED,
  });
  assert.equal(missed[0].state, MilestoneState.MISSED);
});

test("local client records activity, digests, and queries", async () => {
  const client = new LocalEngagementClient({ seed: engagements() });
  const activity = await client.activity("eng-001", "append", {
    entry: { actor: "lead", action: "note_added", detail: "check" },
  });
  assert.equal(activity.length, 1);
  assert.equal(activity[0].action, "note_added");
  const listed = await client.activity("eng-001", "list", { limit: 10 });
  assert.equal(listed.length, 2);
  const digest = await client.digest("eng-001");
  assert.equal(digest.objectiveCount, 2);
  const result = await client.query({
    states: [EngagementState.DRAFT],
    sort: "updated",
    direction: "desc",
    perPage: 1,
  });
  assert.equal(result.items.length, 1);
  assert.equal(result.total, 1);
  assert.equal(result.pageCount, 1);
  assert.equal(result.facets.states.length, 3);
  const summary = await client.summary();
  assert.equal(summary.count, 3);
  assert.equal(summary.byState[EngagementState.DRAFT], 1);
});

test("local client enforces transition guards and forced review", async () => {
  const client = new LocalEngagementClient({
    seed: [
      engagement({
        scope: [],
        objectives: [],
        owner: "",
        findings: [],
      }),
    ],
  });
  await assert.rejects(
    () => client.transition("eng-001", EngagementState.ACTIVE),
    (error: unknown) => isGuardFailure(error),
  );
  const forced = await client.transition("eng-001", EngagementState.ACTIVE, {
    forced: true,
    actor: "admin",
    reason: "approved",
  });
  assert.equal(forced.state, EngagementState.ACTIVE);
  const actions = forced.activity.map((item) => item.action);
  assert.ok(actions.includes("guard_override"));
  assert.ok(actions.includes("forced_review_required"));
});

test("api parsers and helpers cover nested values", () => {
  assert.equal(coerceKindForApi("ctf"), EngagementKind.CTF);
  assert.equal(coerceState("closed"), EngagementState.CLOSED);
  assert.equal(sortKeysForApi.includes("risk"), true);
  assert.equal(queryFromApi({ sort: "bogus" }).sort, "updated");
  assert.equal(queryFromApi({ direction: "asc", per_page: 9 }).perPage, 9);
  assert.equal(queryFromApi({ include_archived: true }).includeArchived, true);
  const parsed = parseQueryResult({
    items: [{ id: "eng-1" }],
    total: 1,
    page: 1,
    per_page: 10,
    page_count: 1,
    facets: { states: ["draft"] },
  });
  assert.equal(parsed.items.length, 1);
  assert.deepEqual(parsed.facets.states, ["draft"]);
  assert.equal(parseReportStatus("final").status, "final");
  assert.equal(
    reportWithFinalStatus(makeReportLink({ id: "rp" })).status,
    "final",
  );
  const encoded = serializeEngagementForApi(engagement());
  assert.ok(encoded.includes('"id":"eng-001"'));
  assert.equal(makeSeedEngagements(4).length, 4);
  const seed = makeSeedEngagements(2)[0];
  assert.equal(seed.state, EngagementState.DRAFT);
});

test("component helpers map tones, keys, and labels", () => {
  assert.equal(stateChipTone(EngagementState.ACTIVE), "accent");
  assert.equal(stateChipTone(EngagementState.ARCHIVED), "muted");
  assert.equal(priorityChipTone(Priority.CRITICAL), "danger");
  assert.equal(objectiveChipTone(ObjectiveStatus.BLOCKED), "danger");
  assert.equal(milestoneTone(MilestoneState.DUE), "warning");
  assert.equal(chipClass("info", true).includes("v6-el-chip--compact"), true);
  assert.equal(chipCountText(undefined), "");
  assert.equal(cardKeyAction("Enter"), "open");
  assert.equal(cardKeyAction(" "), "select");
  assert.equal(cardKeyAction("ArrowRight", true), "next");
  assert.equal(cardKeyAction("ArrowLeft", true), "previous");
  assert.equal(cardKeyAction("Escape"), "close");
  assert.equal(cardKeyAction("x"), null);
  assert.equal(tabKeyAction("ArrowRight", 0, 3), 1);
  assert.equal(tabKeyAction("ArrowLeft", 0, 3), 2);
  assert.equal(tabKeyAction("Home", 2, 3), 0);
  assert.equal(tabKeyAction("End", 0, 3), 2);
  assert.equal(dialogKeyAction("Escape"), "close");
  assert.equal(dialogKeyAction("Tab"), "trap");
  assert.equal(dialogInitialFocus("scope"), "input");
  assert.equal(dialogInitialFocus("confirm"), "button");
  assert.ok(dialogHelpText("transition").includes("audited"));
  assert.ok(boardHelpText().includes("Enter"));
});

test("component helpers produce accessible labels", () => {
  const value = engagement();
  const digest = digestEngagement(value);
  assert.ok(
    cardAriaLabel(value, digest).includes("Web application assessment"),
  );
  assert.ok(cardAriaLabel(value, digest).includes("risk"));
  assert.ok(columnAriaLabel(EngagementState.DRAFT, 1).includes("1 engagement"));
  assert.equal(filterChipLabel("tag", "web"), "tag: web");
  assert.equal(stateChipId("x", EngagementState.ACTIVE), "x-state-active");
  assert.equal(priorityChipId("x", Priority.HIGH), "x-priority-high");
  assert.equal(
    objectiveActionLabel(ObjectiveStatus.DONE),
    "Set status to Done",
  );
  assert.equal(
    milestoneActionLabel(MilestoneState.MISSED),
    "Set milestone to Missed",
  );
  assert.ok(detailTabAriaLabel("scope", true).includes("current tab"));
  assert.ok(evidenceAriaLabel(value.evidence[0]).includes("hash verified"));
  assert.ok(reportAriaLabel(value.reports[0]).includes("draft"));
  assert.ok(activityAriaLabel(value.activity[0]).includes("T000011"));
  assert.equal(cardProgressWidth(digest), 50);
  assert.equal(filterSummary(2, 3), "2 of 3 filters active");
  assert.ok(emptyBoardMessage(true).includes("filters"));
  assert.ok(emptyBoardMessage(false).includes("Create"));
});

test("component timeline helpers group entries predictably", () => {
  assert.equal(timelineBucketSize(4), 4);
  assert.equal(timelineBucketSize(12), 6);
  assert.equal(timelineBucketSize(60), 12);
  const groups = groupTimeline([1, 2, 3, 4, 5], 2);
  assert.equal(groups.length, 3);
  assert.deepEqual(groups[0], [1, 2]);
  assert.deepEqual(groups[2], [5]);
});

test("surface helpers describe titles, shortcuts, and new engagements", () => {
  assert.equal(surfaceTitle(), "Engagement lifecycle");
  assert.equal(surfaceTitle(" Custom "), "Custom");
  assert.equal(surfaceSubtitle(), "Authorized work from draft through archive");
  assert.equal(surfaceAriaLabel(), "Engagement lifecycle board");
  assert.equal(SURFACE_SHORTCUTS.length, 6);
  assert.ok(surfaceShortcutHint("undo").includes("Undo"));
  assert.equal(surfaceShortcutHint("x"), "No shortcut assigned");
  assert.equal(surfaceHeaderCounts(10, 4), "4 of 10 engagements");
  assert.equal(
    surfaceStateClass(EngagementState.ACTIVE),
    "v6-surface__column--active",
  );
  assert.deepEqual(surfaceDialogFields("transition"), [
    "state",
    "reason",
    "forced",
  ]);
  assert.equal(surfaceTickLabel(3), "Clock T000003");
  assert.equal(surfaceBoardHint(true, 2), "2 filtered engagements");
  assert.equal(surfaceBoardHint(false, 0), "Board is empty");
  assert.ok(surfaceDetailHeading("scope", "Demo").includes("Demo"));
  assert.equal(surfaceTargetOptions(engagement()).length, 4);
  assert.equal(surfaceTargetOptions(null).length, 6);
  const created = surfaceNewEngagement(
    "New",
    EngagementKind.CTF,
    "owner@local.invalid",
    Priority.LOW,
    9,
  );
  assert.equal(created.id, "eng-000009");
  assert.equal(created.state, EngagementState.DRAFT);
  assert.deepEqual(created.tags, ["low"]);
  assert.equal(surfaceScopeDraftField("value"), "value");
  assert.equal(surfaceNoticeKind("error"), "attention");
  assert.equal(surfaceNoticeKind("success"), "ok");
  assert.equal(surfaceActivitySummary([{ id: "a", tick: 1 }]), "1 audit lines");
});

test("surface keyboard action maps shortcuts by context", () => {
  assert.equal(surfaceKeyboardAction("z", true, false, null), "undo");
  assert.equal(surfaceKeyboardAction("z", true, true, null), "redo");
  assert.equal(surfaceKeyboardAction("/", false, false, null), "search");
  assert.equal(surfaceKeyboardAction("Escape", false, false, null), "close");
  assert.equal(surfaceKeyboardAction("ArrowRight", false, true, null), "next");
  assert.equal(
    surfaceKeyboardAction("ArrowLeft", false, true, null),
    "previous",
  );
  assert.equal(surfaceKeyboardAction("z", true, false, "scope"), null);
  assert.equal(surfaceKeyboardAction("Escape", false, false, "scope"), "close");
  assert.equal(surfaceKeyboardAction("q", false, false, null), null);
});

test("format and domain helpers agree on shared vocabulary", () => {
  for (const state of validStates()) {
    assert.equal(formatStateLabel(state), stateLabel(state));
    assert.equal(stateChipTone(state).length > 0, true);
  }
  for (const priority of validPriorities()) {
    assert.equal(priorityRank(priority), priorityWeight(priority));
    assert.equal(priorityName(priority), priority);
  }
  assert.equal(
    formatMilestoneDue(makeMilestone({ state: MilestoneState.COMPLETE }), 10),
    "complete",
  );
  assert.equal(
    formatMilestoneDue(makeMilestone({ dueTick: 5 }), 10),
    "due now",
  );
  assert.equal(
    formatMilestoneDue(makeMilestone({ dueTick: 15 }), 10),
    "in 5 ticks",
  );
  assert.equal(activityFromJson({ action: " spaced " }).action, "spaced");
  assert.equal(makeEngagementQuery({ perPage: 999 }).perPage, 250);
  assert.equal(makeEngagementQuery({ states: [] }).states.length, 0);
});
