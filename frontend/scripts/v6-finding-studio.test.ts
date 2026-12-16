import assert from "node:assert/strict";
import { describe, test } from "node:test";

import {
  CONFIDENCE_ORDER,
  DEFAULT_METRICS,
  DEFAULT_QUERY,
  EVIDENCE_KINDS,
  FINDING_STATE_ORDER,
  REMEDIATION_ORDER,
  SEVERITY_ORDER,
  Confidence,
  CvssVersion,
  FindingState,
  RemediationState,
  Severity,
  WORKFLOW_TRANSITIONS,
  compareConfidence,
  compareRemediation,
  compareSeverity,
  compareState,
  enumKey,
  enumValues,
  isActive,
  isApiFailure,
  isConfidence,
  isFindingState,
  isRemediationState,
  isSeverity,
  isTerminal,
  nextInOrder,
  previousInOrder,
  severityFromScore,
  transitionsFrom,
  transitionsTo,
  type CvssMetrics,
  type EvidenceLink,
  type Finding,
  type FindingQuery,
  type RemediationStep,
  type ReproductionStep,
} from "../src/features/v6-finding-studio/types";
import {
  METRIC_DEFINITIONS,
  applyMetric,
  baseMetricKeys,
  baseOnly,
  baseScoreOfMetrics,
  buildVector,
  clampScore,
  coerceVersion,
  defaultVector,
  diffScores,
  emptyMetrics,
  emptyScore,
  environmentalApplied,
  environmentalMetricKeys,
  explainScore,
  explainVector,
  extractVersion,
  findPreset,
  isNetworkReachable,
  isOptionalMetric,
  isZeroImpact,
  isValidMetricCode,
  mergeEnvironmental,
  mergeTemporal,
  metricCode,
  metricDefinition,
  metricLabel,
  metricOption,
  metricOptions,
  normalizeVector,
  parseErrorSummary,
  parseScore,
  parseVector,
  parseVectorParts,
  presetScore,
  presetVector,
  requiresUserAction,
  resetMetric,
  riskNarrative,
  roundUp,
  scoreFromInput,
  scoreMetrics,
  scoreRangeLabel,
  severityBand,
  temporalApplied,
  temporalMetricKeys,
  updateScore,
  validateMetrics,
  vectorSummary,
  formatScore,
} from "../src/features/v6-finding-studio/cvss";
import {
  activeFilterCount,
  cvssEditorGroups,
  cvssPreviewModel,
  dedupePanelModel,
  detailSections,
  emptyListCopy,
  findingCardModel,
  filterChips,
  remediationSummary,
  severityBadgeModel,
  surfaceHeaderModel,
  workflowButtons,
} from "../src/features/v6-finding-studio/components";
import {
  assetLabel,
  assigneeLabel,
  compactTags,
  confidenceColor,
  confidenceDescription,
  confidenceFromRank,
  confidenceHex,
  confidenceLabel,
  confidenceRank,
  confidenceStyle,
  confidenceTone,
  csvEscape,
  cveLabel,
  cvssBandColor,
  cvssBandLabel,
  cweLabel,
  dedupeScoreColor,
  dedupeScoreLabel,
  emptyValueLabel,
  evidenceCountLabel,
  evidenceGlyph,
  evidenceLabel,
  findingKeyLabel,
  formatBytes,
  formatCvss,
  formatCvssWithBand,
  formatDate,
  formatDateTime,
  formatNumber,
  formatPercent,
  formatRelativeTime,
  healthColor,
  healthLabel,
  joinLabels,
  normalizeTag,
  pluralize,
  querySummary,
  remediationColor,
  remediationDescription,
  remediationFromRank,
  remediationHex,
  remediationLabel,
  remediationProgress,
  remediationRank,
  remediationStyle,
  remediationTone,
  reproductionCountLabel,
  scoreSummaryLine,
  severityColor,
  severityDescription,
  severityDistribution,
  severityForScore,
  severityForScoreLabel,
  severityFromRank,
  severityGlyph,
  severityHex,
  severityLabel,
  severityRank,
  severityStyle,
  severityTone,
  sortDirectionGlyph,
  sortDirectionLabel,
  sortFieldLabel,
  stateColor,
  stateDescription,
  stateDistribution,
  stateFromRank,
  stateHex,
  stateLabel,
  stateRank,
  stateStyle,
  stateTone,
  statsSummary,
  statusCountsLabel,
  tagsToLine,
  titleCase,
  toneStyle,
  truncate,
  uniqueStrings,
} from "../src/features/v6-finding-studio/format";
import {
  allTransitions,
  applyBulkRemediation,
  applyBulkState,
  applyFacetState,
  availableTransitions,
  buildDedupeGroups,
  canRedo,
  canUndo,
  computeFacets,
  computeStats,
  countOverdue,
  createFinding,
  cycleConfidence,
  cycleRemediation,
  cycleSeverity,
  cycleState,
  dedupeKeyForFinding,
  dedupeScore,
  defaultQueryFor,
  evaluateTransition,
  filterFindings,
  findingById,
  historyDepth,
  initialStudioState,
  isSelectionEmpty,
  matchesQuery,
  mergeDuplicates,
  nextState,
  normalizeQuery,
  paginate,
  previousState,
  remediationWeightFor,
  selectCanRedo,
  selectCanUndo,
  selectDedupeCandidates,
  selectDedupeGroups,
  selectFiltered,
  selectFinding,
  selectPage,
  selectSorted,
  selectStats,
  selectTransitions,
  selectedFindings,
  severityCounts,
  sortByRisk,
  sortByWorkflow,
  sortFindings,
  stateWeightFor,
  studioReducer,
  suggestDedupe,
  summaryForState,
  titleTokens,
  toDigest,
  toggleConfidenceFilter,
  toggleSeverityFilter,
  toggleStateFilter,
  toggleTagFilter,
  tokenOverlap,
  transitionBlockers,
  confidenceWeightFor,
  type StudioState,
} from "../src/features/v6-finding-studio/state";
import {
  FindingClientError,
  FindingStudioClient,
  findingsToCsv,
  findingsToJson,
  findingsToMarkdown,
} from "../src/features/v6-finding-studio/api";
import {
  buildSurfaceModel,
  describeSurface,
  draftFinding,
  exportSummary,
  handleSurfaceKey,
  listSummaryModel,
  nextSelectedId,
  surfacePaneModel,
  transitionHint,
} from "../src/features/v6-finding-studio/FindingSurface";

const iso = "2026-01-01T00:00:00.000Z";
let sequence = 0;

function makeFinding(overrides: Partial<Finding> = {}): Finding {
  sequence += 1;
  const finding = createFinding({
    id: `f-${sequence}`,
    key: `F-${String(sequence).padStart(3, "0")}`,
    title: `SQL injection in search ${sequence}`,
    severity: Severity.High,
    confidence: Confidence.High,
    vector: "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
    tags: ["Web", "SQLi"],
    assets: ["api.example.com"],
    cwe: ["CWE-89"],
    cve: ["CVE-2026-0001"],
    assignee: "alice",
    reporter: "bob",
    dedupeKey: "sqli-search",
  });
  return { ...finding, createdAt: iso, updatedAt: iso, ...overrides };
}

function makeEvidence(id = "ev-1"): EvidenceLink {
  return {
    id,
    kind: "log",
    label: "Access log",
    caption: "401 response",
    url: "",
    path: "logs/access.log",
    hash: "abc123",
    redacted: false,
    createdAt: iso,
  };
}

function makeReproduction(id = "rp-1", order = 1): ReproductionStep {
  return {
    id,
    order,
    action: "Send the crafted request",
    expected: "Server returns 500",
    observed: "Server returns 500 with a stack trace",
    request: "GET /search?q=%27",
    response: "500",
    tool: "curl",
    complete: true,
  };
}

function makeRemediation(
  id = "rm-1",
  state: RemediationState = RemediationState.Proposed,
): RemediationStep {
  return {
    id,
    title: "Parameterize the query",
    detail: "Use bound parameters in the search handler",
    state,
    priority: 1,
    owner: "alice",
    dueAt: "2026-01-02T00:00:00.000Z",
    references: ["OWASP-ASVS"],
    done: state === RemediationState.Resolved,
  };
}

function makeState(findings: Finding[] = []): StudioState {
  return initialStudioState(findings);
}

function triageFinding(overrides: Partial<Finding> = {}): Finding {
  return makeFinding({
    state: FindingState.Triage,
    severity: Severity.High,
    evidence: [makeEvidence()],
    reproduction: [makeReproduction()],
    remediation: [makeRemediation()],
    ...overrides,
  });
}

describe("v6 types", () => {
  test("severity order is stable", () => {
    assert.deepEqual(SEVERITY_ORDER, [
      Severity.Info,
      Severity.Low,
      Severity.Medium,
      Severity.High,
      Severity.Critical,
    ]);
  });

  test("finding state order is stable", () => {
    assert.equal(FINDING_STATE_ORDER[0], FindingState.Draft);
    assert.equal(FINDING_STATE_ORDER.at(-1), FindingState.Archived);
    assert.equal(FINDING_STATE_ORDER.length, 7);
  });

  test("confidence and remediation orders are stable", () => {
    assert.equal(CONFIDENCE_ORDER.length, 5);
    assert.equal(REMEDIATION_ORDER.length, 6);
    assert.equal(CONFIDENCE_ORDER[0], Confidence.Speculative);
    assert.equal(REMEDIATION_ORDER.at(-1), RemediationState.WontFix);
  });

  test("weights are monotonic", () => {
    assert.ok(compareSeverity(Severity.Critical, Severity.Info) > 0);
    assert.ok(compareState(FindingState.Archived, FindingState.Draft) > 0);
    assert.ok(compareConfidence(Confidence.Confirmed, Confidence.Low) > 0);
    assert.ok(
      compareRemediation(RemediationState.Resolved, RemediationState.Proposed) >
        0,
    );
  });

  test("findings state guards accept known values", () => {
    assert.equal(isFindingState(FindingState.Triage), true);
    assert.equal(isFindingState("bogus"), false);
    assert.equal(isFindingState(null), false);
  });

  test("severity guards accept known values", () => {
    assert.equal(isSeverity(Severity.High), true);
    assert.equal(isSeverity("criticality"), false);
  });

  test("confidence and remediation guards accept known values", () => {
    assert.equal(isConfidence(Confidence.Confirmed), true);
    assert.equal(isConfidence("sure"), false);
    assert.equal(isRemediationState(RemediationState.InProgress), true);
    assert.equal(isRemediationState("done"), false);
  });

  test("api failure guard checks the error object", () => {
    assert.equal(isApiFailure({ error: { code: "x" } }), true);
    assert.equal(isApiFailure({ error: "x" }), false);
    assert.equal(isApiFailure({}), false);
    assert.equal(isApiFailure(null), false);
  });

  test("enum helpers map values and keys", () => {
    assert.equal(enumKey(Severity, "high"), "High");
    assert.equal(enumKey(Severity, "unknown"), null);
    assert.deepEqual(enumValues(Confidence).sort(), [
      "confirmed",
      "high",
      "low",
      "medium",
      "speculative",
    ]);
  });

  test("order helpers wrap around", () => {
    assert.equal(nextInOrder(SEVERITY_ORDER, Severity.Info), Severity.Low);
    assert.equal(nextInOrder(SEVERITY_ORDER, Severity.Critical), Severity.Info);
    assert.equal(
      previousInOrder(SEVERITY_ORDER, Severity.Info),
      Severity.Critical,
    );
    assert.equal(
      previousInOrder(SEVERITY_ORDER, Severity.High),
      Severity.Medium,
    );
  });

  test("terminal and active classification", () => {
    assert.equal(isTerminal(FindingState.Archived), true);
    assert.equal(isTerminal(FindingState.Duplicate), true);
    assert.equal(isTerminal(FindingState.Validated), false);
    assert.equal(isActive(FindingState.Draft), true);
    assert.equal(isActive(FindingState.Rejected), false);
  });

  test("workflow transitions are indexed both ways", () => {
    assert.equal(transitionsFrom(FindingState.Draft).length, 2);
    assert.equal(transitionsTo(FindingState.Validated).length, 3);
    assert.ok(WORKFLOW_TRANSITIONS.length >= 10);
  });

  test("severity thresholds map scores to bands", () => {
    assert.equal(severityFromScore(0), Severity.Info);
    assert.equal(severityFromScore(3.9), Severity.Low);
    assert.equal(severityFromScore(4), Severity.Medium);
    assert.equal(severityFromScore(6.9), Severity.Medium);
    assert.equal(severityFromScore(7), Severity.High);
    assert.equal(severityFromScore(8.9), Severity.High);
    assert.equal(severityFromScore(9), Severity.Critical);
  });

  test("default metrics are all defined", () => {
    assert.equal(DEFAULT_METRICS.attackVector, "N");
    assert.equal(DEFAULT_METRICS.scope, "U");
    assert.equal(DEFAULT_METRICS.exploitCodeMaturity, "X");
    assert.equal(DEFAULT_METRICS.modifiedAvailability, "X");
  });

  test("default query is normalized and unopinionated", () => {
    assert.equal(DEFAULT_QUERY.text, "");
    assert.deepEqual(DEFAULT_QUERY.states, []);
    assert.equal(DEFAULT_QUERY.page, 1);
    assert.equal(DEFAULT_QUERY.perPage, 25);
    assert.equal(DEFAULT_QUERY.sort, "updated");
    assert.equal(DEFAULT_QUERY.direction, "desc");
  });

  test("evidence kinds include common artifact types", () => {
    assert.ok(EVIDENCE_KINDS.includes("screenshot"));
    assert.ok(EVIDENCE_KINDS.includes("pcap"));
    assert.ok(EVIDENCE_KINDS.includes("response"));
  });
});

describe("v6 cvss", () => {
  const rce = "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H";
  const xss = "CVSS:3.1/AV:N/AC:L/PR:N/UI:R/S:C/C:L/I:L/A:N";
  const local = "CVSS:3.1/AV:L/AC:L/PR:L/UI:N/S:U/C:H/I:H/A:H";
  const info = "CVSS:3.1/AV:N/AC:H/PR:N/UI:N/S:U/C:L/I:N/A:N";

  test("scores a standard network RCE vector as 9.8", () => {
    const score = parseVector(rce);
    assert.equal(score.valid, true);
    assert.equal(score.baseScore, 9.8);
    assert.equal(score.severity, Severity.Critical);
    assert.equal(score.version, CvssVersion.V31);
  });

  test("scores a scope-changed XSS vector as 6.1", () => {
    const score = parseVector(xss);
    assert.equal(score.valid, true);
    assert.equal(score.baseScore, 6.1);
    assert.equal(score.metrics.scope, "C");
  });

  test("scores a local privilege escalation vector as 7.8", () => {
    const score = parseVector(local);
    assert.equal(score.valid, true);
    assert.equal(score.baseScore, 7.8);
    assert.equal(score.severity, Severity.High);
  });

  test("scores a limited info leak vector as 3.7", () => {
    const score = parseVector(info);
    assert.equal(score.valid, true);
    assert.equal(score.baseScore, 3.7);
    assert.equal(score.severity, Severity.Low);
  });

  test("scope changed with all high impacts reaches 10.0", () => {
    const score = parseVector("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H");
    assert.equal(score.baseScore, 10);
    assert.equal(score.severity, Severity.Critical);
  });

  test("zero impact yields a zero base score", () => {
    const score = parseVector("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:N");
    assert.equal(score.baseScore, 0);
    assert.equal(score.severity, Severity.Info);
    assert.equal(isZeroImpact(score), true);
  });

  test("temporal metrics reduce the temporal score", () => {
    const score = parseVector(`${rce}/E:U/RL:O/RC:C`);
    assert.equal(score.valid, true);
    assert.ok(score.temporalScore < score.baseScore);
    assert.equal(temporalApplied(score.metrics), true);
  });

  test("environmental requirements are applied", () => {
    const score = parseVector(`${rce}/CR:H/IR:H/AR:H`);
    assert.equal(score.valid, true);
    assert.ok(score.environmentalScore >= score.baseScore);
    assert.equal(environmentalApplied(score.metrics), true);
  });

  test("empty vectors are invalid with an empty-vector error", () => {
    const score = parseVector("");
    assert.equal(score.valid, false);
    assert.ok(score.errors.includes("Vector is empty"));
  });

  test("missing required metrics are reported", () => {
    const score = parseVector("CVSS:3.1/AV:N");
    assert.equal(score.valid, false);
    assert.ok(score.errors.some((error) => error.includes("Missing required")));
  });

  test("unknown metrics are reported", () => {
    const score = parseVector(
      "CVSS:3.1/AV:N/ZZ:L/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
    );
    assert.equal(score.valid, false);
    assert.ok(
      score.errors.some((error) => error.includes("Unknown metric ZZ")),
    );
  });

  test("malformed metric tokens are reported", () => {
    const score = parseVector("CVSS:3.1/AVN/AC:L");
    assert.equal(score.valid, false);
    assert.ok(
      score.errors.some((error) => error.includes("Malformed metric token")),
    );
  });

  test("invalid metric values are reported", () => {
    const score = parseVector("CVSS:3.1/AV:X/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H");
    assert.equal(score.valid, false);
    assert.ok(
      score.errors.some((error) => error.includes("Invalid value X for AV")),
    );
  });

  test("duplicate metrics are reported", () => {
    const score = parseVector(
      "CVSS:3.1/AV:N/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
    );
    assert.equal(score.valid, false);
    assert.ok(
      score.errors.some((error) => error.includes("Duplicate metric AV")),
    );
  });

  test("unsupported versions are reported", () => {
    const score = parseVector("CVSS:4.0/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H");
    assert.equal(score.valid, false);
    assert.ok(
      score.errors.some((error) => error.includes("Unsupported CVSS version")),
    );
  });

  test("CVSS 3.0 rejects environmental metrics", () => {
    const score = parseVector(
      "CVSS:3.0/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H/CR:H",
    );
    assert.equal(score.valid, false);
    assert.equal(score.version, CvssVersion.V30);
    assert.ok(
      score.errors.some((error) => error.includes("CR requires CVSS 3.1")),
    );
  });

  test("CVSS 3.0 base vectors remain valid", () => {
    const score = parseVector("CVSS:3.0/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H");
    assert.equal(score.valid, true);
    assert.equal(score.version, CvssVersion.V30);
  });

  test("normalizeVector adds a version and upcases metrics", () => {
    assert.equal(
      normalizeVector("av:n/ac:l/pr:n/ui:n/s:u/c:h/i:h/a:h"),
      "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
    );
    assert.equal(
      normalizeVector("CVSS:3.0/av:n/ac:l/pr:n/ui:n/s:u/c:h/i:h/a:h"),
      "CVSS:3.0/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
    );
    assert.equal(normalizeVector(""), "");
  });

  test("extractVersion detects 3.0 and defaults to 3.1", () => {
    assert.equal(extractVersion("CVSS:3.0/AV:N"), CvssVersion.V30);
    assert.equal(extractVersion("CVSS:3.1/AV:N"), CvssVersion.V31);
    assert.equal(extractVersion("AV:N"), CvssVersion.V31);
  });

  test("buildVector round trips through parse", () => {
    const score = parseVector(rce);
    assert.equal(buildVector(score.metrics), rce);
    assert.equal(parseVector(buildVector(score.metrics)).baseScore, 9.8);
  });

  test("applyMetric accepts valid codes", () => {
    const metrics = emptyMetrics();
    const next = applyMetric(metrics, "attackVector", "a");
    assert.equal(next.attackVector, "A");
    assert.equal(metrics.attackVector, "N");
  });

  test("applyMetric ignores invalid codes", () => {
    const metrics = emptyMetrics();
    const next = applyMetric(metrics, "attackVector", "Z");
    assert.equal(next.attackVector, "N");
    assert.notEqual(next, metrics);
  });

  test("isValidMetricCode checks the code allowlist", () => {
    assert.equal(isValidMetricCode("attackVector", "n"), true);
    assert.equal(isValidMetricCode("attackVector", "Z"), false);
    assert.equal(isValidMetricCode("exploitCodeMaturity", "X"), true);
  });

  test("updateScore recomputes derived fields", () => {
    const score = parseVector(rce);
    const next = updateScore(score, "confidentiality", "N");
    assert.ok(next.baseScore < score.baseScore);
    assert.equal(next.metrics.confidentiality, "N");
  });

  test("resetMetric clears optional metrics only", () => {
    const score = parseVector(`${rce}/E:U`);
    const reset = resetMetric(score, "exploitCodeMaturity");
    assert.equal(reset.metrics.exploitCodeMaturity, "X");
    const base = resetMetric(score, "attackVector");
    assert.equal(base, score);
  });

  test("scoreFromInput prefers vectors over metric patches", () => {
    const score = scoreFromInput({
      vector: rce,
      metrics: { attackVector: "L" },
    });
    assert.equal(score.baseScore, 9.8);
  });

  test("scoreFromInput scores metric patches", () => {
    const score = scoreFromInput({
      metrics: {
        attackVector: "N",
        attackComplexity: "L",
        privilegesRequired: "N",
        userInteraction: "N",
        scope: "U",
        confidentiality: "H",
        integrity: "H",
        availability: "H",
      },
    });
    assert.equal(score.baseScore, 9.8);
  });

  test("emptyScore is the zero-impact baseline", () => {
    const score = emptyScore();
    assert.equal(score.valid, true);
    assert.equal(score.baseScore, 0);
  });

  test("severityBand clamps and labels scores", () => {
    assert.deepEqual(severityBand(0), {
      label: "None",
      severity: Severity.Info,
    });
    assert.equal(severityBand(9.8).label, "Critical");
    assert.equal(severityBand(20).label, "Critical");
  });

  test("roundUp rounds to one decimal using CVSS rules", () => {
    assert.equal(roundUp(4), 4);
    assert.equal(roundUp(4.00001), 4.1);
    assert.equal(roundUp(8.01), 8.1);
    assert.equal(roundUp(0), 0);
  });

  test("clampScore enforces the zero to ten range", () => {
    assert.equal(clampScore(-1), 0);
    assert.equal(clampScore(11), 10);
    assert.equal(clampScore(Number.NaN), 0);
  });

  test("diffScores reports changed metrics and deltas", () => {
    const diff = diffScores(parseVector(rce), parseVector(xss));
    assert.equal(diff.changed, true);
    assert.ok(diff.baseDelta > 0);
    assert.equal(diff.entries.length, METRIC_DEFINITIONS.length);
    assert.ok(
      diff.entries.some((entry) => entry.metric === "scope" && entry.changed),
    );
  });

  test("presets resolve to scores and defaults", () => {
    const preset = findPreset("network-unauthenticated-rce");
    assert.ok(preset);
    assert.equal(presetScore("network-unauthenticated-rce").baseScore, 10);
    assert.equal(presetVector("missing"), defaultVector());
    assert.equal(findPreset("missing"), null);
  });

  test("vectorSummary includes the score and vector", () => {
    const summary = vectorSummary(xss);
    assert.ok(summary.includes("6.1"));
    assert.ok(summary.includes("CVSS:3.1"));
  });

  test("formatScore keeps one decimal and clamps", () => {
    assert.equal(formatScore(9.84), "9.8");
    assert.equal(formatScore(12), "10.0");
    assert.equal(formatScore(Number.NaN), "0.0");
  });

  test("scoreRangeLabel combines the band and score", () => {
    assert.equal(scoreRangeLabel(6.1), "Medium (6.1)");
  });

  test("risk predicates describe exposure", () => {
    const score = parseVector(rce);
    assert.equal(isNetworkReachable(score), true);
    assert.equal(requiresUserAction(score), false);
    assert.equal(requiresUserAction(parseVector(xss)), true);
  });

  test("riskNarrative summarizes reach and impact", () => {
    const text = riskNarrative(parseVector(rce));
    assert.ok(text.includes("Critical"));
    assert.ok(text.includes("remotely reachable"));
    assert.ok(text.includes("unauthenticated"));
  });

  test("merge helpers preserve base metrics", () => {
    const metrics = emptyMetrics();
    const temporal = mergeTemporal(metrics, { exploitCodeMaturity: "P" });
    assert.equal(temporal.exploitCodeMaturity, "P");
    assert.equal(temporal.attackVector, "N");
    const environmental = mergeEnvironmental(metrics, {
      modifiedAvailability: "H",
    });
    assert.equal(environmental.modifiedAvailability, "H");
    assert.equal(environmental.availability, "N");
  });

  test("baseOnly clears temporal and environmental metrics", () => {
    const metrics = parseVector(`${rce}/E:U/CR:H`).metrics;
    const base = baseOnly(metrics);
    assert.equal(temporalApplied(base), false);
    assert.equal(environmentalApplied(base), false);
  });

  test("metric metadata exposes labels and options", () => {
    assert.equal(metricLabel("attackVector"), "Attack Vector");
    assert.equal(metricCode("attackVector"), "AV");
    assert.ok(metricDefinition("attackVector"));
    assert.equal(metricDefinition("attackVector")?.options.length, 4);
    assert.equal(metricOption("attackVector", "N")?.label, "Network");
    assert.equal(metricOption("attackVector", "Z"), null);
    assert.equal(isOptionalMetric("attackVector"), false);
    assert.equal(isOptionalMetric("exploitCodeMaturity"), true);
  });

  test("metric key groups cover the vector", () => {
    assert.equal(baseMetricKeys().length, 8);
    assert.equal(temporalMetricKeys().length, 3);
    assert.equal(environmentalMetricKeys().length, 11);
  });

  test("parseVectorParts separates metrics and errors", () => {
    const parsed = parseVectorParts(rce);
    assert.equal(parsed.version, CvssVersion.V31);
    assert.equal(parsed.errors.length, 0);
    assert.equal(parsed.provided.length, 8);
    assert.equal(parsed.metrics.attackVector, "N");
  });

  test("validateMetrics catches invalid optional values", () => {
    const metrics = {
      ...emptyMetrics(),
      exploitCodeMaturity: "Z",
    } as CvssMetrics;
    const errors = validateMetrics(metrics);
    assert.ok(errors.some((error) => error.includes("E has invalid value Z")));
  });

  test("explainScore produces lines and notes", () => {
    const explanation = explainScore(parseVector(rce));
    assert.equal(explanation.lines.length, METRIC_DEFINITIONS.length);
    assert.ok(
      explanation.notes.some((note) => note.includes("Impact sub-score")),
    );
    assert.equal(explanation.severity, Severity.Critical);
  });

  test("explainVector parses directly", () => {
    const explanation = explainVector(xss);
    assert.equal(explanation.baseScore, 6.1);
    assert.equal(explanation.version, CvssVersion.V31);
  });

  test("parseErrorSummary summarizes error lists", () => {
    assert.equal(parseErrorSummary([]), "Vector is valid");
    assert.equal(parseErrorSummary(["bad"]), "bad");
    assert.equal(parseErrorSummary(["bad", "worse"]), "bad (+1 more)");
  });

  test("coerceVersion handles absent and 3.0 values", () => {
    assert.equal(coerceVersion(null), CvssVersion.V31);
    assert.equal(coerceVersion(undefined), CvssVersion.V31);
    assert.equal(coerceVersion("CVSS:3.0"), CvssVersion.V30);
  });

  test("base and detail score helpers agree", () => {
    const score = parseVector(rce);
    assert.equal(baseScoreOfMetrics(score.metrics), score.baseScore);
    assert.equal(parseScore(rce).baseScore, score.baseScore);
  });
});

describe("v6 format", () => {
  test("labels cover every severity", () => {
    for (const severity of SEVERITY_ORDER) {
      assert.ok(severityLabel(severity).length > 0);
      assert.ok(severityDescription(severity).length > 0);
      assert.ok(severityGlyph(severity).length > 0);
    }
  });

  test("labels cover every state", () => {
    for (const state of FINDING_STATE_ORDER) {
      assert.ok(stateLabel(state).length > 0);
      assert.ok(stateDescription(state).length > 0);
    }
  });

  test("labels cover confidence and remediation", () => {
    for (const confidence of CONFIDENCE_ORDER) {
      assert.ok(confidenceLabel(confidence).length > 0);
      assert.ok(confidenceDescription(confidence).length > 0);
    }
    for (const remediation of REMEDIATION_ORDER) {
      assert.ok(remediationLabel(remediation).length > 0);
      assert.ok(remediationDescription(remediation).length > 0);
    }
  });

  test("tones expose css variables", () => {
    const tone = severityTone(Severity.Critical);
    assert.ok(tone.fg.startsWith("var("));
    assert.ok(tone.bg.startsWith("var("));
    assert.ok(tone.border.startsWith("var("));
    assert.ok(tone.accent.startsWith("var("));
    assert.equal(severityColor(Severity.Critical), tone.fg);
    assert.equal(severityHex(Severity.Critical), tone.ink);
  });

  test("state and confidence tones are defined", () => {
    assert.ok(stateTone(FindingState.Reported).fg.startsWith("var("));
    assert.ok(confidenceTone(Confidence.Confirmed).fg.startsWith("var("));
    assert.ok(remediationTone(RemediationState.Resolved).fg.startsWith("var("));
    assert.equal(
      stateColor(FindingState.Draft),
      stateTone(FindingState.Draft).fg,
    );
    assert.equal(
      confidenceHex(Confidence.Low),
      confidenceTone(Confidence.Low).ink,
    );
    assert.equal(
      remediationColor(RemediationState.Deferred),
      remediationTone(RemediationState.Deferred).fg,
    );
  });

  test("rank round trips are stable", () => {
    for (const severity of SEVERITY_ORDER) {
      assert.equal(severityFromRank(severityRank(severity)), severity);
    }
    for (const state of FINDING_STATE_ORDER) {
      assert.equal(stateFromRank(stateRank(state)), state);
    }
    for (const confidence of CONFIDENCE_ORDER) {
      assert.equal(confidenceFromRank(confidenceRank(confidence)), confidence);
    }
    for (const remediation of REMEDIATION_ORDER) {
      assert.equal(
        remediationFromRank(remediationRank(remediation)),
        remediation,
      );
    }
  });

  test("rank lookups clamp out-of-range values", () => {
    assert.equal(severityFromRank(-5), Severity.Info);
    assert.equal(severityFromRank(50), Severity.Critical);
    assert.equal(stateFromRank(50), FindingState.Archived);
  });

  test("score to severity helpers agree", () => {
    assert.equal(severityForScore(7.5), Severity.High);
    assert.equal(severityForScoreLabel(0.5), "Low");
  });

  test("evidence labels and glyphs are defined", () => {
    for (const kind of EVIDENCE_KINDS) {
      assert.ok(evidenceLabel(kind).length > 0);
      assert.ok(evidenceGlyph(kind).length > 0);
    }
  });

  test("sort labels describe fields and directions", () => {
    assert.equal(sortFieldLabel("updated"), "Last updated");
    assert.equal(sortFieldLabel("cvss"), "CVSS score");
    assert.equal(sortDirectionLabel("asc"), "Ascending");
    assert.equal(sortDirectionLabel("desc"), "Descending");
    assert.equal(sortDirectionGlyph("asc"), "\u2191");
    assert.equal(sortDirectionGlyph("desc"), "\u2193");
  });

  test("cvss band formatting", () => {
    assert.equal(cvssBandLabel(9.8), "Critical");
    assert.equal(formatCvss(9.84), "9.8");
    assert.equal(formatCvssWithBand(6.1), "6.1 Medium");
    assert.ok(cvssBandColor(9.8).startsWith("var("));
  });

  test("date formatting handles valid and invalid values", () => {
    assert.equal(formatDate("2026-01-02T03:04:05.000Z"), "2026-01-02");
    assert.equal(formatDate("not-a-date"), "Unknown");
    assert.equal(
      formatDateTime("2026-01-02T03:04:05.000Z"),
      "2026-01-02 03:04:05Z",
    );
    assert.equal(formatDateTime("not-a-date"), "Unknown");
  });

  test("relative time covers every bucket", () => {
    const now = Date.parse("2026-01-01T12:00:00.000Z");
    assert.equal(
      formatRelativeTime("2026-01-01T11:59:30.000Z", now),
      "just now",
    );
    assert.equal(
      formatRelativeTime("2026-01-01T11:01:00.000Z", now),
      "59m ago",
    );
    assert.equal(formatRelativeTime("2026-01-01T10:00:00.000Z", now), "2h ago");
    assert.equal(formatRelativeTime("2025-12-29T12:00:00.000Z", now), "3d ago");
    assert.equal(
      formatRelativeTime("2025-11-01T12:00:00.000Z", now),
      "2mo ago",
    );
    assert.equal(formatRelativeTime("2024-12-01T12:00:00.000Z", now), "1y ago");
    assert.equal(
      formatRelativeTime("2026-01-02T12:00:00.000Z", now),
      "just now",
    );
  });

  test("number and percent formatting", () => {
    assert.equal(formatNumber(1234567), "1,234,567");
    assert.equal(formatNumber(Number.NaN), "0");
    assert.equal(formatPercent(0.5), "50%");
    assert.equal(formatPercent(0.1234, 1), "12.3%");
    assert.equal(formatPercent(Number.NaN), "0%");
  });

  test("byte formatting scales units", () => {
    assert.equal(formatBytes(0), "0 B");
    assert.equal(formatBytes(1023), "1023 B");
    assert.equal(formatBytes(1024), "1.0 KB");
    assert.equal(formatBytes(1536), "1.5 KB");
    assert.equal(formatBytes(1048576), "1.0 MB");
  });

  test("text helpers normalize and truncate", () => {
    assert.equal(titleCase("in-progress_state"), "In Progress State");
    assert.equal(truncate("abcdef", 4), "abc\u2026");
    assert.equal(truncate("abc", 4), "abc");
    assert.equal(truncate("abc", 1), "\u2026");
    assert.equal(pluralize(1, "finding"), "1 finding");
    assert.equal(pluralize(2, "finding"), "2 findings");
    assert.equal(joinLabels([], "None"), "None");
    assert.equal(joinLabels(["a", "b"]), "a, b");
  });

  test("tag helpers dedupe and normalize", () => {
    assert.deepEqual(compactTags(["a", "b", "c", "d"], 3), [
      "a",
      "b",
      "c",
      "+1",
    ]);
    assert.deepEqual(uniqueStrings(["a", "A", "b", " a "]), ["a", "b"]);
    assert.equal(normalizeTag("  SQL Injection "), "sql-injection");
    assert.deepEqual(tagsToLine("Web, SQLi\nweb"), ["web", "sqli"]);
  });

  test("csv escaping quotes special characters", () => {
    assert.equal(csvEscape("plain"), "plain");
    assert.equal(csvEscape('a"b'), '"a""b"');
    assert.equal(csvEscape("a,b"), '"a,b"');
    assert.equal(csvEscape("a\nb"), '"a\nb"');
  });

  test("query summary includes filters and sort", () => {
    const query: FindingQuery = {
      ...DEFAULT_QUERY,
      text: "sql",
      states: [FindingState.Triage],
      severities: [Severity.High],
      confidences: [Confidence.High],
      tags: ["web"],
      assignee: "alice",
      dedupeKey: "sqli",
    };
    const summary = querySummary(query);
    assert.ok(summary.includes('"sql"'));
    assert.ok(summary.includes("Triage"));
    assert.ok(summary.includes("High"));
    assert.ok(summary.includes("#web"));
    assert.ok(summary.includes("@alice"));
    assert.ok(summary.includes("dup:sqli"));
    assert.ok(summary.includes("Last updated Descending"));
  });

  test("stats summary and distributions", () => {
    const finding = makeFinding();
    const stats = computeStats([finding]);
    assert.ok(statsSummary(stats).includes("1 finding"));
    assert.equal(severityDistribution(stats).length, 5);
    assert.equal(stateDistribution(stats).length, 7);
    assert.equal(severityDistribution(stats)[0].percent, 0);
  });

  test("remediation progress and health labels", () => {
    const progress = remediationProgress([
      makeRemediation("a", RemediationState.Resolved),
      makeRemediation("b", RemediationState.Proposed),
    ]);
    assert.deepEqual(progress, { total: 2, done: 1, percent: 0.5 });
    assert.equal(remediationProgress([]).percent, 0);
    assert.equal(healthLabel(0.9), "Healthy");
    assert.equal(healthLabel(0.6), "In progress");
    assert.equal(healthLabel(0.2), "At risk");
    assert.equal(healthLabel(0), "Not started");
    assert.equal(healthColor(0.9), severityColor(Severity.Low));
    assert.equal(healthColor(0), severityColor(Severity.Critical));
  });

  test("label helpers handle empty values", () => {
    assert.equal(findingKeyLabel("F-1", "abc"), "F-1");
    assert.equal(findingKeyLabel("", "abcdef123"), "F-ABCDEF");
    assert.equal(findingKeyLabel("", ""), "F-UNKNOWN");
    assert.equal(assigneeLabel("alice"), "alice");
    assert.equal(assigneeLabel("  "), "Unassigned");
    assert.equal(emptyValueLabel("", "None"), "None");
    assert.equal(cweLabel([]), "No CWE");
    assert.equal(cveLabel(["CVE-1"]), "CVE-1");
    assert.equal(assetLabel([]), "No assets");
    assert.equal(assetLabel(["a"]), "a");
    assert.equal(assetLabel(["a", "b", "c"]), "a +2");
    assert.equal(evidenceCountLabel(2), "2 evidence items");
    assert.equal(reproductionCountLabel(1), "1 reproduction step");
  });

  test("style helpers wrap tones", () => {
    const style = toneStyle(severityTone(Severity.High));
    assert.ok(style.color);
    assert.ok(style.background);
    assert.ok(style["--v6-tone-accent"]);
    assert.equal(severityStyle(Severity.High).color, style.color);
    assert.equal(
      stateStyle(FindingState.Draft).color,
      stateTone(FindingState.Draft).fg,
    );
    assert.equal(
      confidenceStyle(Confidence.Low).color,
      confidenceTone(Confidence.Low).fg,
    );
    assert.equal(
      remediationStyle(RemediationState.Resolved).color,
      remediationTone(RemediationState.Resolved).fg,
    );
  });

  test("summary lines and dedupe labels", () => {
    const stats = computeStats([
      makeFinding({ state: FindingState.Validated }),
      makeFinding({ state: FindingState.Reported }),
      makeFinding({ state: FindingState.Duplicate }),
    ]);
    assert.equal(
      statusCountsLabel(stats),
      "1 validated, 1 reported, 1 duplicate",
    );
    assert.equal(
      scoreSummaryLine(9.8, 8.9, 9.0),
      "Base 9.8 \u00b7 Temporal 8.9 \u00b7 Environmental 9.0",
    );
    assert.equal(dedupeScoreLabel(0.9), "Likely duplicate");
    assert.equal(dedupeScoreLabel(0.7), "Possible duplicate");
    assert.equal(dedupeScoreLabel(0.4), "Weak match");
    assert.equal(dedupeScoreLabel(0.1), "Unlikely match");
    assert.ok(dedupeScoreColor(0.9).startsWith("var("));
  });
});

describe("v6 state", () => {
  test("initial state selects the first finding", () => {
    const first = makeFinding();
    const second = makeFinding();
    const state = makeState([first, second]);
    assert.equal(state.selectedId, first.id);
    assert.equal(state.selectedIds.length, 0);
    assert.equal(state.revision, 0);
    assert.deepEqual(state.past, []);
    assert.deepEqual(state.future, []);
  });

  test("normalizeQuery dedupes and clamps values", () => {
    const query = normalizeQuery({
      ...DEFAULT_QUERY,
      states: [FindingState.Draft, FindingState.Draft],
      tags: ["Web", " web ", ""],
      page: -5,
      perPage: 5000,
      includeArchived: 1 as unknown as boolean,
    });
    assert.deepEqual(query.states, [FindingState.Draft]);
    assert.deepEqual(query.tags, ["web"]);
    assert.equal(query.page, 1);
    assert.equal(query.perPage, 200);
    assert.equal(query.includeArchived, true);
  });

  test("hydrate replaces findings and clears history", () => {
    const finding = makeFinding();
    const state = studioReducer(makeState(), {
      type: "hydrate",
      findings: [finding],
      query: { text: "sql" },
    });
    assert.equal(state.findings.length, 1);
    assert.equal(state.selectedId, finding.id);
    assert.equal(state.query.text, "sql");
    assert.equal(state.lastAction, "hydrate");
    assert.equal(state.past.length, 0);
  });

  test("query and reset-query update the query", () => {
    const state = studioReducer(makeState(), {
      type: "query",
      patch: { severities: [Severity.High] },
    });
    assert.deepEqual(state.query.severities, [Severity.High]);
    const reset = studioReducer(state, { type: "reset-query" });
    assert.deepEqual(reset.query.severities, []);
  });

  test("selection actions update selected ids", () => {
    const first = makeFinding();
    const second = makeFinding();
    let state = makeState([first, second]);
    state = studioReducer(state, { type: "select", id: second.id });
    assert.equal(state.selectedId, second.id);
    state = studioReducer(state, { type: "toggle-select", id: first.id });
    assert.deepEqual(state.selectedIds, [first.id]);
    state = studioReducer(state, { type: "toggle-select", id: first.id });
    assert.deepEqual(state.selectedIds, []);
    state = studioReducer(state, { type: "toggle-select", id: second.id });
    state = studioReducer(state, { type: "clear-selection" });
    assert.deepEqual(state.selectedIds, []);
  });

  test("set-view switches panes", () => {
    const state = studioReducer(makeState(), {
      type: "set-view",
      view: "dedupe",
    });
    assert.equal(state.view, "dedupe");
    assert.equal(state.lastAction, "set-view");
  });

  test("create prepends and selects a finding", () => {
    const existing = makeFinding();
    const created = makeFinding();
    const state = studioReducer(makeState([existing]), {
      type: "create",
      finding: created,
    });
    assert.equal(state.findings[0].id, created.id);
    assert.equal(state.selectedId, created.id);
    assert.equal(state.past.length, 1);
    assert.equal(state.notice?.kind, "success");
    assert.equal(state.revision, 1);
  });

  test("update patches and bumps the revision", () => {
    const finding = makeFinding();
    const before = finding.revision;
    const state = studioReducer(makeState([finding]), {
      type: "update",
      id: finding.id,
      patch: { title: "Updated title" },
    });
    const updated = state.findings[0];
    assert.equal(updated.title, "Updated title");
    assert.equal(updated.revision, before + 1);
    assert.equal(state.past.length, 1);
  });

  test("delete selects the next finding and records a warning", () => {
    const first = makeFinding();
    const second = makeFinding();
    const state = studioReducer(makeState([first, second]), {
      type: "delete",
      id: first.id,
    });
    assert.equal(state.findings.length, 1);
    assert.equal(state.selectedId, second.id);
    assert.equal(state.notice?.kind, "warning");
  });

  test("deleting the last finding clears selection", () => {
    const finding = makeFinding();
    const state = studioReducer(makeState([finding]), {
      type: "delete",
      id: finding.id,
    });
    assert.equal(state.selectedId, null);
    assert.equal(state.findings.length, 0);
  });

  test("blocked transitions leave the state unchanged", () => {
    const finding = makeFinding({
      state: FindingState.Draft,
      severity: Severity.Info,
    });
    const state = studioReducer(makeState([finding]), {
      type: "transition",
      id: finding.id,
      to: FindingState.Triage,
    });
    assert.equal(state.findings[0].state, FindingState.Draft);
    assert.equal(state.notice?.kind, "error");
    assert.equal(state.past.length, 0);
  });

  test("valid transitions change workflow state", () => {
    const finding = triageFinding();
    const state = studioReducer(makeState([finding]), {
      type: "transition",
      id: finding.id,
      to: FindingState.Validated,
    });
    assert.equal(state.findings[0].state, FindingState.Validated);
    assert.equal(state.notice?.kind, "success");
    assert.equal(state.past.length, 1);
  });

  test("transitions for missing findings are rejected", () => {
    const state = studioReducer(makeState(), {
      type: "transition",
      id: "missing",
      to: FindingState.Triage,
    });
    assert.equal(state.notice?.kind, "error");
  });

  test("cvss action updates score and severity", () => {
    const finding = makeFinding();
    const score = parseVector("CVSS:3.1/AV:N/AC:L/PR:N/UI:R/S:C/C:L/I:L/A:N");
    const state = studioReducer(makeState([finding]), {
      type: "cvss",
      id: finding.id,
      score,
    });
    assert.equal(state.findings[0].cvss.baseScore, 6.1);
    assert.equal(state.findings[0].severity, Severity.Medium);
    assert.equal(state.notice?.detail, "6.1 base");
  });

  test("evidence add and remove actions", () => {
    const finding = makeFinding();
    let state = studioReducer(makeState([finding]), {
      type: "evidence-add",
      id: finding.id,
      evidence: makeEvidence("ev-a"),
    });
    assert.equal(state.findings[0].evidence.length, 1);
    state = studioReducer(state, {
      type: "evidence-remove",
      id: finding.id,
      evidenceId: "ev-a",
    });
    assert.equal(state.findings[0].evidence.length, 0);
  });

  test("reproduction add update and remove actions", () => {
    const finding = makeFinding();
    let state = studioReducer(makeState([finding]), {
      type: "reproduction-add",
      id: finding.id,
      step: makeReproduction("rp-a", 1),
    });
    assert.equal(state.findings[0].reproduction.length, 1);
    state = studioReducer(state, {
      type: "reproduction-update",
      id: finding.id,
      step: { ...makeReproduction("rp-a", 1), action: "Updated step" },
    });
    assert.equal(state.findings[0].reproduction[0].action, "Updated step");
    state = studioReducer(state, {
      type: "reproduction-remove",
      id: finding.id,
      stepId: "rp-a",
    });
    assert.equal(state.findings[0].reproduction.length, 0);
  });

  test("remediation add update and remove actions", () => {
    const finding = makeFinding();
    let state = studioReducer(makeState([finding]), {
      type: "remediation-add",
      id: finding.id,
      step: makeRemediation("rm-a"),
    });
    assert.equal(state.findings[0].remediation.length, 1);
    state = studioReducer(state, {
      type: "remediation-update",
      id: finding.id,
      step: makeRemediation("rm-a", RemediationState.Accepted),
    });
    assert.equal(
      state.findings[0].remediation[0].state,
      RemediationState.Accepted,
    );
    assert.equal(state.findings[0].remediationState, RemediationState.Accepted);
    state = studioReducer(state, {
      type: "remediation-remove",
      id: finding.id,
      stepId: "rm-a",
    });
    assert.equal(state.findings[0].remediation.length, 0);
  });

  test("remediation-state updates all steps and done flags", () => {
    const finding = makeFinding({
      remediation: [makeRemediation("a"), makeRemediation("b")],
    });
    const state = studioReducer(makeState([finding]), {
      type: "remediation-state",
      id: finding.id,
      value: RemediationState.Resolved,
    });
    assert.equal(state.findings[0].remediationState, RemediationState.Resolved);
    assert.ok(state.findings[0].remediation.every((step) => step.done));
    assert.ok(
      state.findings[0].remediation.every(
        (step) => step.state === RemediationState.Resolved,
      ),
    );
  });

  test("dedupe-merge removes duplicates and selects the primary", () => {
    const primary = makeFinding({
      dedupeKey: "dup",
      evidence: [makeEvidence("p")],
    });
    const duplicate = makeFinding({
      dedupeKey: "dup",
      evidence: [makeEvidence("d")],
    });
    const state = studioReducer(makeState([primary, duplicate]), {
      type: "dedupe-merge",
      primaryId: primary.id,
      duplicateIds: [duplicate.id],
      keepEvidence: true,
      reason: "same issue",
    });
    assert.equal(state.findings.length, 1);
    assert.equal(state.selectedId, primary.id);
    assert.equal(state.findings[0].evidence.length, 2);
    assert.equal(state.notice?.detail, "same issue");
  });

  test("notice and busy actions set transient state", () => {
    let state = studioReducer(makeState(), {
      type: "notice",
      notice: { kind: "info", message: "hello", detail: "world" },
    });
    assert.equal(state.notice?.message, "hello");
    state = studioReducer(state, { type: "busy", value: true });
    assert.equal(state.busy, true);
    state = studioReducer(state, { type: "notice", notice: null });
    assert.equal(state.notice, null);
  });

  test("undo and redo walk the history", () => {
    const finding = makeFinding();
    let state = makeState([finding]);
    state = studioReducer(state, {
      type: "update",
      id: finding.id,
      patch: { title: "Changed" },
    });
    assert.equal(canUndo(state), true);
    assert.equal(canRedo(state), false);
    state = studioReducer(state, { type: "undo" });
    assert.equal(state.findings[0].title, finding.title);
    assert.equal(canRedo(state), true);
    state = studioReducer(state, { type: "redo" });
    assert.equal(state.findings[0].title, "Changed");
    assert.deepEqual(historyDepth(state), { undo: 1, redo: 0 });
  });

  test("undo and redo are no-ops when history is empty", () => {
    const state = makeState();
    assert.equal(studioReducer(state, { type: "undo" }), state);
    assert.equal(studioReducer(state, { type: "redo" }), state);
    assert.equal(canUndo(state), false);
    assert.equal(canRedo(state), false);
  });

  test("reset returns a fresh initial state", () => {
    const state = studioReducer(makeState([makeFinding()]), { type: "reset" });
    assert.equal(state.findings.length, 0);
    assert.equal(state.selectedId, null);
    assert.equal(state.revision, 0);
  });

  test("toDigest projects list fields", () => {
    const finding = makeFinding({
      evidence: [makeEvidence()],
      assets: ["a", "b"],
    });
    const digest = toDigest(finding);
    assert.equal(digest.id, finding.id);
    assert.equal(digest.assetCount, 2);
    assert.equal(digest.evidenceCount, 1);
    assert.equal(digest.cvssScore, finding.cvss.baseScore);
  });

  test("dedupe keys normalize explicit and generated values", () => {
    const explicit = makeFinding({ dedupeKey: "  SQL Search  " });
    assert.equal(dedupeKeyForFinding(explicit), "sql-search");
    const generated = makeFinding({
      title: "Broken Access Control",
      dedupeKey: "",
      assets: ["Admin Portal"],
    });
    assert.equal(
      dedupeKeyForFinding(generated),
      "broken-access-control-admin-portal",
    );
    const generic = makeFinding({
      title: "Generic Issue",
      dedupeKey: "",
      assets: [],
    });
    assert.equal(dedupeKeyForFinding(generic), "generic-issue-generic");
  });

  test("title tokens drop short and punctuation tokens", () => {
    assert.deepEqual(titleTokens("SQL injection: in the search!"), [
      "sql",
      "injection",
      "the",
      "search",
    ]);
    assert.deepEqual(titleTokens("a bb ccc"), ["ccc"]);
  });

  test("token overlap scores shared words", () => {
    assert.equal(
      tokenOverlap("sql injection search", "sql injection search"),
      1,
    );
    assert.equal(tokenOverlap("sql injection", "sql injection search"), 2 / 3);
    assert.equal(tokenOverlap("sql", "xss"), 0);
    assert.equal(tokenOverlap("sql injection", ""), 0);
  });

  test("dedupe score combines key title cwe and asset signals", () => {
    const first = makeFinding({ dedupeKey: "same" });
    const second = makeFinding({ dedupeKey: "same" });
    assert.ok(dedupeScore(first, second) >= 0.8);
    assert.equal(dedupeScore(first, first), 0);
    const unrelated = makeFinding({
      title: "Cross site scripting",
      dedupeKey: "other",
      cwe: ["CWE-79"],
      assets: ["other.example.com"],
    });
    assert.ok(dedupeScore(first, unrelated) < 0.35);
  });

  test("suggestDedupe filters weak matches and sorts", () => {
    const first = makeFinding({ dedupeKey: "same" });
    const second = makeFinding({ dedupeKey: "same" });
    const third = makeFinding({
      title: "Unrelated",
      dedupeKey: "unrelated",
      assets: ["other"],
      cwe: ["CWE-79"],
    });
    const candidates = suggestDedupe(first, [first, second, third]);
    assert.equal(candidates.length, 1);
    assert.equal(candidates[0].id, second.id);
    assert.ok(candidates[0].score >= 0.35);
  });

  test("buildDedupeGroups buckets matching keys", () => {
    const first = makeFinding({ dedupeKey: "dup", severity: Severity.Low });
    const second = makeFinding({
      dedupeKey: "dup",
      severity: Severity.Critical,
    });
    const solo = makeFinding({ dedupeKey: "solo" });
    const groups = buildDedupeGroups([first, second, solo]);
    assert.equal(groups.length, 1);
    assert.equal(groups[0].count, 2);
    assert.equal(groups[0].primaryId, second.id);
    assert.equal(groups[0].candidates.length, 1);
  });

  test("mergeDuplicates unions metadata and optionally evidence", () => {
    const primary = makeFinding({
      dedupeKey: "dup",
      tags: ["a"],
      assets: ["one"],
      cwe: ["CWE-89"],
      cve: [],
      evidence: [makeEvidence("p")],
    });
    const duplicate = makeFinding({
      dedupeKey: "dup",
      tags: ["b"],
      assets: ["two"],
      cwe: ["CWE-20"],
      cve: ["CVE-1"],
      evidence: [makeEvidence("d")],
      reproduction: [makeReproduction("rp-d")],
    });
    const merged = mergeDuplicates(
      [primary, duplicate],
      primary.id,
      [duplicate.id],
      true,
    );
    assert.equal(merged.findings.length, 1);
    assert.deepEqual(merged.findings[0].tags.sort(), ["a", "b"]);
    assert.deepEqual(merged.findings[0].assets.sort(), ["one", "two"]);
    assert.deepEqual(merged.findings[0].cwe.sort(), ["CWE-20", "CWE-89"]);
    assert.deepEqual(merged.findings[0].cve, ["CVE-1"]);
    assert.equal(merged.findings[0].evidence.length, 2);
    assert.equal(merged.result.mergedIds.length, 1);
  });

  test("mergeDuplicates can drop duplicate evidence", () => {
    const primary = makeFinding({
      dedupeKey: "dup",
      evidence: [makeEvidence("p")],
    });
    const duplicate = makeFinding({
      dedupeKey: "dup",
      evidence: [makeEvidence("d")],
    });
    const merged = mergeDuplicates(
      [primary, duplicate],
      primary.id,
      [duplicate.id],
      false,
    );
    assert.equal(merged.findings[0].evidence.length, 1);
  });

  test("mergeDuplicates handles missing primaries", () => {
    const finding = makeFinding();
    const merged = mergeDuplicates([finding], "missing", [finding.id], true);
    assert.equal(merged.findings.length, 1);
    assert.deepEqual(merged.result.mergedIds, []);
  });

  test("evaluateTransition allows valid moves", () => {
    const finding = triageFinding();
    const result = evaluateTransition(finding, FindingState.Validated);
    assert.equal(result.ok, true);
    assert.equal(result.state, FindingState.Validated);
    assert.deepEqual(result.blockers, []);
  });

  test("evaluateTransition rejects unsupported moves", () => {
    const finding = makeFinding({ state: FindingState.Draft });
    const result = evaluateTransition(finding, FindingState.Reported);
    assert.equal(result.ok, false);
    assert.ok(result.blockers.length > 0);
  });

  test("transitionBlockers reports each requirement", () => {
    const finding = makeFinding({
      state: FindingState.Triage,
      severity: Severity.Info,
      evidence: [],
      reproduction: [],
    });
    const transition = transitionsFrom(FindingState.Triage).find(
      (item) => item.to === FindingState.Validated,
    );
    assert.ok(transition);
    const blockers = transitionBlockers(finding, transition);
    assert.ok(blockers.some((blocker) => blocker.includes("severity")));
    assert.ok(blockers.some((blocker) => blocker.includes("reproduction")));
    assert.ok(blockers.some((blocker) => blocker.includes("evidence")));
  });

  test("available and all transitions agree", () => {
    const finding = triageFinding();
    const available = availableTransitions(finding);
    const all = allTransitions(finding);
    assert.ok(available.length > 0);
    assert.equal(all.length, transitionsFrom(FindingState.Triage).length);
    assert.ok(all.some((item) => item.enabled));
    assert.equal(nextState(finding), FindingState.Validated);
    assert.equal(previousState(finding), FindingState.Draft);
  });

  test("cycle helpers wrap enum order", () => {
    assert.equal(
      cycleState(makeFinding({ state: FindingState.Draft }), "forward"),
      FindingState.Triage,
    );
    assert.equal(
      cycleState(makeFinding({ state: FindingState.Archived }), "forward"),
      FindingState.Draft,
    );
    assert.equal(cycleSeverity(Severity.Critical, "up"), Severity.Info);
    assert.equal(cycleSeverity(Severity.Low, "down"), Severity.Info);
    assert.equal(
      cycleConfidence(Confidence.Confirmed, "up"),
      Confidence.Speculative,
    );
    assert.equal(
      cycleRemediation(RemediationState.WontFix, "forward"),
      RemediationState.Proposed,
    );
  });

  test("matchesQuery filters text tags assignee and dedupe keys", () => {
    const finding = makeFinding();
    const base = normalizeQuery(DEFAULT_QUERY);
    assert.equal(matchesQuery(finding, { ...base, text: "sql search" }), true);
    assert.equal(matchesQuery(finding, { ...base, text: "no-match" }), false);
    assert.equal(matchesQuery(finding, { ...base, tags: ["web"] }), true);
    assert.equal(matchesQuery(finding, { ...base, tags: ["mobile"] }), false);
    assert.equal(matchesQuery(finding, { ...base, assignee: "ALICE" }), true);
    assert.equal(
      matchesQuery(finding, { ...base, dedupeKey: "sqli-search" }),
      true,
    );
    assert.equal(
      matchesQuery(finding, { ...base, states: [FindingState.Triage] }),
      false,
    );
    assert.equal(
      matchesQuery(finding, { ...base, severities: [Severity.High] }),
      true,
    );
    assert.equal(
      matchesQuery(finding, { ...base, confidences: [Confidence.Low] }),
      false,
    );
  });

  test("archived findings are hidden unless requested", () => {
    const finding = makeFinding({ state: FindingState.Archived });
    const base = normalizeQuery(DEFAULT_QUERY);
    assert.equal(matchesQuery(finding, base), false);
    assert.equal(
      matchesQuery(finding, { ...base, includeArchived: true }),
      true,
    );
  });

  test("filterFindings applies a query", () => {
    const high = makeFinding({ severity: Severity.High });
    const low = makeFinding({ severity: Severity.Low });
    const query = normalizeQuery({
      ...DEFAULT_QUERY,
      severities: [Severity.High],
    });
    assert.deepEqual(
      filterFindings([high, low], query).map((item) => item.id),
      [high.id],
    );
  });

  test("sortFindings handles every field and direction", () => {
    const a = makeFinding({
      severity: Severity.Low,
      title: "A",
      cvss: parseVector("CVSS:3.1/AV:N/AC:H/PR:N/UI:N/S:U/C:L/I:N/A:N"),
    });
    const b = makeFinding({
      severity: Severity.Critical,
      title: "B",
      cvss: parseVector("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"),
    });
    for (const field of [
      "severity",
      "state",
      "confidence",
      "cvss",
      "title",
      "created",
      "updated",
    ] as const) {
      const asc = sortFindings([a, b], field, "asc");
      const desc = sortFindings([a, b], field, "desc");
      assert.equal(asc.length, 2);
      assert.equal(desc.length, 2);
    }
    const bySeverity = sortFindings([a, b], "severity", "desc");
    assert.equal(bySeverity[0].id, b.id);
  });

  test("sortFindings breaks ties by id", () => {
    const a = makeFinding({ id: "z", title: "Same" });
    const b = makeFinding({ id: "a", title: "Same" });
    assert.deepEqual(
      sortFindings([a, b], "title", "asc").map((item) => item.id),
      ["a", "z"],
    );
  });

  test("paginate bounds pages", () => {
    const items = [1, 2, 3, 4, 5];
    assert.deepEqual(paginate(items, 1, 2), {
      items: [1, 2],
      page: 1,
      pageCount: 3,
      total: 5,
    });
    assert.equal(paginate(items, 99, 2).page, 3);
    assert.equal(paginate([], 5, 2).page, 1);
    assert.deepEqual(paginate([], 1, 2).items, []);
  });

  test("computeFacets counts values and assignees", () => {
    const first = makeFinding({ tags: ["Web"], assignee: "alice" });
    const second = makeFinding({ tags: ["web", "api"], assignee: "" });
    const facets = computeFacets([first, second]);
    assert.equal(facets.tags.find((item) => item.value === "web")?.count, 2);
    assert.ok(facets.assignees.find((item) => item.value === "unassigned"));
    assert.equal(facets.severities.length, 1);
  });

  test("applyFacetState marks active values", () => {
    const facets = computeFacets([makeFinding()]);
    const query = normalizeQuery({
      ...DEFAULT_QUERY,
      severities: [Severity.High],
      tags: ["web"],
    });
    const marked = applyFacetState(facets, query);
    assert.equal(marked.severities[0].active, true);
    assert.equal(marked.tags[0].active, true);
  });

  test("computeStats totals severities states and remediation", () => {
    const first = makeFinding({
      severity: Severity.Critical,
      state: FindingState.Validated,
      remediation: [makeRemediation("a"), makeRemediation("b")],
    });
    const second = makeFinding({
      severity: Severity.Low,
      state: FindingState.Reported,
      remediationState: RemediationState.Resolved,
      remediation: [makeRemediation("c")],
    });
    const stats = computeStats([first, second]);
    assert.equal(stats.total, 2);
    assert.equal(stats.critical, 1);
    assert.equal(stats.validated, 1);
    assert.equal(stats.reported, 1);
    assert.equal(stats.openRemediation, 2);
    assert.equal(
      stats.averageCvss,
      (first.cvss.baseScore + second.cvss.baseScore) / 2,
    );
  });

  test("selectors expose derived state", () => {
    const first = makeFinding({
      state: FindingState.Validated,
      dedupeKey: "one",
    });
    const second = makeFinding({
      state: FindingState.Draft,
      title: "Cross site scripting",
      cwe: ["CWE-79"],
      assets: ["other.example.com"],
      dedupeKey: "two",
    });
    const state = makeState([first, second]);
    assert.equal(selectFinding(state)?.id, first.id);
    assert.equal(selectFiltered(state).length, 2);
    assert.equal(selectSorted(state).length, 2);
    assert.equal(selectPage(state).items.length, 2);
    assert.equal(selectStats(state).total, 2);
    assert.equal(selectDedupeGroups(state).length, 0);
    assert.equal(selectDedupeCandidates(state).length, 0);
    assert.equal(selectTransitions(state).length, 2);
    assert.equal(selectCanUndo(state), false);
    assert.equal(selectCanRedo(state), false);
  });

  test("selectPage paginates and applies facets", () => {
    const findings = [makeFinding(), makeFinding(), makeFinding()];
    const state = studioReducer(makeState(findings), {
      type: "query",
      patch: { perPage: 2 },
    });
    const page = selectPage(state);
    assert.equal(page.items.length, 2);
    assert.equal(page.total, 3);
    assert.equal(page.pageCount, 2);
  });

  test("createFinding normalizes inputs", () => {
    const finding = createFinding({
      id: "x",
      key: "F-X",
      title: "  Test  ",
      tags: [" Web ", "web", ""],
      vector: "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
    });
    assert.equal(finding.title, "  Test  ");
    assert.deepEqual(finding.tags, ["web"]);
    assert.equal(finding.severity, Severity.Critical);
    assert.equal(finding.revision, 1);
  });

  test("defaultQueryFor seeds state and severity filters", () => {
    const query = defaultQueryFor(FindingState.Triage, Severity.High);
    assert.deepEqual(query.states, [FindingState.Triage]);
    assert.deepEqual(query.severities, [Severity.High]);
  });

  test("toggle filter helpers add remove and reset pages", () => {
    const query = normalizeQuery(DEFAULT_QUERY);
    const addedState = toggleStateFilter(query, FindingState.Triage);
    assert.deepEqual(addedState.states, [FindingState.Triage]);
    assert.equal(addedState.page, 1);
    assert.equal(
      toggleStateFilter(
        { ...query, states: [FindingState.Triage] },
        FindingState.Triage,
      ).states?.length,
      0,
    );
    assert.deepEqual(toggleSeverityFilter(query, Severity.High).severities, [
      Severity.High,
    ]);
    assert.deepEqual(
      toggleConfidenceFilter(query, Confidence.High).confidences,
      [Confidence.High],
    );
    assert.deepEqual(toggleTagFilter(query, " Web ").tags, ["web"]);
  });

  test("selection and severity helpers", () => {
    const first = makeFinding({ severity: Severity.Low });
    const second = makeFinding({ severity: Severity.Critical });
    let state = makeState([first, second]);
    assert.equal(isSelectionEmpty(state), true);
    state = studioReducer(state, { type: "toggle-select", id: first.id });
    assert.equal(isSelectionEmpty(state), false);
    assert.deepEqual(
      selectedFindings(state).map((item) => item.id),
      [first.id],
    );
    assert.deepEqual(severityCounts([first, second]), [
      [Severity.Info, 0],
      [Severity.Low, 1],
      [Severity.Medium, 0],
      [Severity.High, 0],
      [Severity.Critical, 1],
    ]);
  });

  test("bulk helpers update selected findings", () => {
    const first = makeFinding();
    const second = makeFinding();
    const byState = applyBulkState(
      [first, second],
      [first.id],
      FindingState.Validated,
    );
    assert.equal(byState[0].state, FindingState.Validated);
    assert.equal(byState[0].revision, first.revision + 1);
    assert.equal(byState[1].state, second.state);
    const byRemediation = applyBulkRemediation(
      [first, second],
      [second.id],
      RemediationState.Resolved,
    );
    assert.equal(byRemediation[1].remediationState, RemediationState.Resolved);
  });

  test("sortByWorkflow and sortByRisk order findings", () => {
    const draft = makeFinding({
      state: FindingState.Draft,
      severity: Severity.Low,
    });
    const reported = makeFinding({
      state: FindingState.Reported,
      severity: Severity.High,
    });
    const critical = makeFinding({
      state: FindingState.Draft,
      severity: Severity.Critical,
    });
    const workflow = sortByWorkflow([reported, draft]);
    assert.equal(workflow[0].id, draft.id);
    const risk = sortByRisk([draft, reported, critical]);
    assert.equal(risk[0].id, critical.id);
    assert.equal([draft, reported].length, 2);
  });

  test("countOverdue ignores done future and empty dates", () => {
    const overdue = makeRemediation("a");
    const future = makeRemediation("b");
    future.dueAt = "2027-01-01T00:00:00.000Z";
    const done = makeRemediation("c", RemediationState.Resolved);
    const empty = makeRemediation("d");
    empty.dueAt = "";
    const finding = makeFinding({
      remediation: [overdue, future, done, empty],
    });
    const now = Date.parse("2026-06-01T00:00:00.000Z");
    assert.equal(countOverdue([finding], now), 1);
  });

  test("weight helpers expose raw weights", () => {
    assert.equal(remediationWeightFor(RemediationState.Proposed), 0);
    assert.ok(
      stateWeightFor(FindingState.Archived) >
        stateWeightFor(FindingState.Draft),
    );
    assert.ok(confidenceWeightFor(Confidence.Confirmed) > 0);
  });

  test("summaryForState counts findings and open fixes", () => {
    const finding = makeFinding({
      state: FindingState.Validated,
      remediation: [makeRemediation()],
    });
    assert.equal(
      summaryForState(makeState([finding])),
      "1 findings, 1 validated, 1 open fixes",
    );
  });

  test("findingById handles missing ids", () => {
    const finding = makeFinding();
    assert.equal(findingById([finding], finding.id)?.id, finding.id);
    assert.equal(findingById([finding], null), null);
    assert.equal(findingById([finding], "missing"), null);
  });
});

describe("v6 components", () => {
  test("severityBadgeModel combines label score and band", () => {
    const model = severityBadgeModel(Severity.Critical, 9.8);
    assert.equal(model.label, "Critical");
    assert.equal(model.score, "9.8");
    assert.equal(model.band, "Critical");
    assert.ok(model.style.color);
  });

  test("findingCardModel summarizes a digest", () => {
    const digest = toDigest(
      makeFinding({ evidence: [makeEvidence()], assets: ["a", "b"] }),
    );
    const model = findingCardModel(digest);
    assert.equal(model.score, digest.cvssScore.toFixed(1));
    assert.equal(
      model.asset,
      digest.assetCount ? `${digest.assetCount} assets` : "No assets",
    );
    assert.equal(model.evidence, "1 evidence item");
    assert.ok(model.updated.length > 0);
  });

  test("cvssEditorGroups partitions metric definitions", () => {
    const groups = cvssEditorGroups();
    assert.equal(groups.base.length, 8);
    assert.equal(groups.temporal.length, 3);
    assert.ok(groups.environmental.length >= 11);
    assert.equal(
      groups.base.length + groups.temporal.length + groups.environmental.length,
      METRIC_DEFINITIONS.length,
    );
  });

  test("cvssPreviewModel exposes score fields and errors", () => {
    const valid = cvssPreviewModel(
      parseVector("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"),
    );
    assert.equal(valid.base, "9.8");
    assert.equal(valid.valid, true);
    assert.equal(valid.error, "");
    const invalid = cvssPreviewModel(parseVector(""));
    assert.equal(invalid.valid, false);
    assert.ok(invalid.error.length > 0);
  });

  test("remediationSummary computes progress", () => {
    const summary = remediationSummary([
      makeRemediation("a", RemediationState.Resolved),
      makeRemediation("b"),
    ]);
    assert.equal(summary.total, 2);
    assert.equal(summary.done, 1);
    assert.equal(summary.percent, 0.5);
    assert.equal(summary.label, "In progress");
  });

  test("dedupePanelModel formats candidates", () => {
    const groups = buildDedupeGroups([
      makeFinding({ dedupeKey: "dup" }),
      makeFinding({ dedupeKey: "dup" }),
    ]);
    const model = dedupePanelModel(groups);
    assert.equal(model.totalGroups, 1);
    assert.equal(model.totalCandidates, 1);
    assert.equal(model.groups[0].candidates[0].label, "Likely duplicate");
  });

  test("workflowButtons carry blockers and targets", () => {
    const finding = triageFinding();
    const buttons = workflowButtons(finding);
    assert.ok(buttons.length >= 2);
    assert.ok(buttons.some((button) => button.enabled));
    assert.ok(buttons.every((button) => button.label.length > 0));
  });

  test("detailSections count nested collections", () => {
    const finding = makeFinding({
      evidence: [makeEvidence()],
      reproduction: [makeReproduction()],
      remediation: [makeRemediation()],
      dedupeKey: "dup",
    });
    const sections = detailSections(finding);
    assert.equal(sections.length, 6);
    assert.equal(
      sections.find((section) => section.key === "evidence")?.count,
      1,
    );
    assert.equal(
      sections.find((section) => section.key === "dedupe")?.count,
      1,
    );
  });

  test("filter chips reflect the active query", () => {
    const query = normalizeQuery({
      ...DEFAULT_QUERY,
      text: "sql",
      states: [FindingState.Triage],
      severities: [Severity.High],
      confidences: [Confidence.High],
      tags: ["web"],
      assignee: "alice",
    });
    assert.equal(activeFilterCount(query), 6);
    const chips = filterChips(query);
    assert.equal(chips.length, 6);
    assert.ok(chips.some((chip) => chip.field === "text"));
    assert.ok(chips.some((chip) => chip.field === "assignee"));
  });

  test("activeFilterCount counts includeArchived", () => {
    assert.equal(
      activeFilterCount(
        normalizeQuery({ ...DEFAULT_QUERY, includeArchived: true }),
      ),
      1,
    );
  });

  test("emptyListCopy covers each variant", () => {
    assert.ok(emptyListCopy("no-findings").includes("No findings"));
    assert.ok(emptyListCopy("no-results").includes("No findings match"));
    assert.ok(emptyListCopy("error").includes("could not be loaded"));
    assert.ok(emptyListCopy("loading").includes("Loading"));
  });

  test("surfaceHeaderModel summarizes counts", () => {
    const stats = computeStats([
      makeFinding(),
      makeFinding({ severity: Severity.Critical }),
    ]);
    const header = surfaceHeaderModel(
      stats,
      normalizeQuery({
        ...DEFAULT_QUERY,
        mission: true,
      } as unknown as Partial<FindingQuery>),
    );
    assert.equal(header.title, "Finding Studio");
    assert.equal(header.total, "2");
    assert.equal(header.critical, "1");
    assert.ok(header.subtitle.length > 0);
  });
});

describe("v6 api", () => {
  test("findingsToJson includes a computed dedupe key", () => {
    const finding = makeFinding({ dedupeKey: "" });
    const parsed = JSON.parse(findingsToJson([finding])) as Array<{
      dedupeKey: string;
    }>;
    assert.equal(parsed.length, 1);
    assert.ok(parsed[0].dedupeKey.length > 0);
  });

  test("findingsToMarkdown renders finding sections", () => {
    const finding = makeFinding({
      evidence: [makeEvidence()],
      reproduction: [makeReproduction()],
      remediation: [makeRemediation()],
      assets: ["api.example.com"],
      tags: ["web"],
    });
    const markdown = findingsToMarkdown([finding]);
    assert.ok(markdown.includes("# Finding export"));
    assert.ok(markdown.includes(finding.title));
    assert.ok(markdown.includes("### Evidence"));
    assert.ok(markdown.includes("### Reproduction"));
    assert.ok(markdown.includes("### Remediation"));
    assert.ok(markdown.includes("Assets:"));
  });

  test("findingsToCsv emits a header and escapes fields", () => {
    const finding = makeFinding({
      title: 'SQL, "search"',
      tags: ["web", "sqli"],
    });
    const csv = findingsToCsv([finding]);
    const lines = csv.split("\n");
    assert.equal(
      lines[0],
      "key,title,severity,state,confidence,cvss,assignee,tags",
    );
    assert.ok(lines[1].includes('"SQL, ""search"""'));
    assert.ok(lines[1].includes("web|sqli"));
  });

  test("local client creates findings with sequential ids", async () => {
    const client = new FindingStudioClient();
    const first = await client.create({ title: "First" });
    const second = await client.create({ title: "Second" });
    assert.equal(first.data.id, "fnd-00001");
    assert.equal(first.data.key, "F-00001");
    assert.equal(second.data.id, "fnd-00002");
    assert.equal(first.meta.requestId, "v6-000001");
    assert.equal(first.meta.version, "v6");
  });

  test("local client rejects blank titles", async () => {
    const client = new FindingStudioClient();
    await assert.rejects(
      () => client.create({ title: "   " }),
      (error: unknown) => {
        assert.ok(error instanceof FindingClientError);
        assert.equal(error.code, "validation");
        assert.ok(error.details.includes("title"));
        return true;
      },
    );
  });

  test("local client lists filters sorts and paginates", async () => {
    const client = new FindingStudioClient({
      seed: [
        makeFinding({ severity: Severity.Low, title: "A" }),
        makeFinding({ severity: Severity.High, title: "B" }),
        makeFinding({ severity: Severity.High, title: "C" }),
      ],
    });
    const response = await client.list({
      severities: [Severity.High],
      perPage: 1,
      page: 2,
      sort: "title",
      direction: "asc",
    });
    assert.equal(response.data.items.length, 1);
    assert.equal(response.data.page.total, 2);
    assert.equal(response.data.page.page, 2);
    assert.equal(response.data.page.pageCount, 2);
    assert.ok(response.data.facets.severities.length > 0);
  });

  test("local client gets findings and reports missing ids", async () => {
    const finding = makeFinding();
    const client = new FindingStudioClient({ seed: [finding] });
    const response = await client.get(finding.id);
    assert.equal(response.data.id, finding.id);
    await assert.rejects(
      () => client.get("missing"),
      (error: unknown) => {
        assert.ok(error instanceof FindingClientError);
        assert.equal(error.code, "not_found");
        return true;
      },
    );
  });

  test("local client updates with optimistic revision checks", async () => {
    const finding = makeFinding();
    const client = new FindingStudioClient({ seed: [finding] });
    await assert.rejects(
      () =>
        client.update({
          id: finding.id,
          patch: { title: "Nope" },
          revision: finding.revision + 5,
        }),
      (error: unknown) => {
        assert.ok(error instanceof FindingClientError);
        assert.equal(error.code, "conflict");
        return true;
      },
    );
    const updated = await client.update({
      id: finding.id,
      patch: { title: "Updated" },
      revision: finding.revision,
    });
    assert.equal(updated.data.title, "Updated");
    assert.equal(updated.data.revision, finding.revision + 1);
  });

  test("local client transitions enforce workflow rules", async () => {
    const blocked = makeFinding({
      state: FindingState.Draft,
      severity: Severity.Info,
    });
    const client = new FindingStudioClient({ seed: [blocked] });
    await assert.rejects(
      () =>
        client.transition({
          id: blocked.id,
          to: FindingState.Triage,
          reason: "try",
          revision: blocked.revision,
        }),
      (error: unknown) => {
        assert.ok(error instanceof FindingClientError);
        assert.equal(error.code, "workflow");
        return true;
      },
    );

    const allowed = triageFinding();
    const successClient = new FindingStudioClient({ seed: [allowed] });
    const response = await successClient.transition({
      id: allowed.id,
      to: FindingState.Validated,
      reason: "verified",
      revision: allowed.revision,
    });
    assert.equal(response.data.state, FindingState.Validated);
  });

  test("local client dedupe suggests candidates", async () => {
    const first = makeFinding({ dedupeKey: "dup" });
    const second = makeFinding({ dedupeKey: "dup" });
    const client = new FindingStudioClient({ seed: [first, second] });
    const response = await client.dedupe(first.id);
    assert.equal(response.data.length, 1);
    assert.equal(response.data[0].id, second.id);
  });

  test("local client merges duplicates", async () => {
    const first = makeFinding({ dedupeKey: "dup", tags: ["a"] });
    const second = makeFinding({ dedupeKey: "dup", tags: ["b"] });
    const client = new FindingStudioClient({ seed: [first, second] });
    const response = await client.merge({
      primaryId: first.id,
      duplicateIds: [second.id],
      keepEvidence: true,
      reason: "same",
    });
    assert.equal(response.data.mergedIds.length, 1);
    const snapshot = client.snapshot();
    assert.equal(snapshot.length, 1);
    assert.deepEqual(snapshot[0].tags.sort(), ["a", "b"]);
  });

  test("local client previews CVSS vectors", async () => {
    const client = new FindingStudioClient();
    const response = await client.preview(
      "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
    );
    assert.equal(response.data.score.baseScore, 9.8);
    assert.ok(response.data.explanation.lines.length > 0);
  });

  test("local client exports filtered formats", async () => {
    const high = makeFinding({ severity: Severity.High });
    const low = makeFinding({ severity: Severity.Low });
    const client = new FindingStudioClient({ seed: [high, low] });

    const json = await client.export({
      format: "json",
      includeEvidence: true,
      includeCvss: true,
      severityFloor: Severity.High,
    });
    assert.equal(json.data.findingCount, 1);
    assert.equal(JSON.parse(json.data.content).length, 1);
    assert.ok(json.data.filename.endsWith(".json"));

    const markdown = await client.export({
      format: "markdown",
      includeEvidence: true,
      includeCvss: true,
      severityFloor: Severity.Info,
    });
    assert.ok(markdown.data.content.includes(high.title));
    assert.ok(markdown.data.filename.endsWith(".md"));

    const csv = await client.export({
      format: "csv",
      includeEvidence: false,
      includeCvss: false,
      severityFloor: Severity.Low,
    });
    assert.ok(csv.data.content.startsWith("key,title"));
    assert.ok(csv.data.filename.endsWith(".csv"));
    assert.ok(csv.data.byteLength > 0);
  });

  test("local client stats and meta info", async () => {
    const client = new FindingStudioClient({
      seed: [
        makeFinding({ severity: Severity.Critical }),
        makeFinding({ severity: Severity.Low }),
      ],
    });
    const stats = await client.stats();
    assert.equal(stats.data.total, 2);
    assert.equal(stats.data.critical, 1);
    const meta = await client.metaInfo();
    assert.equal(meta.data.count, 2);
    assert.equal(meta.data.dedupeKeys.length, 2);
  });

  test("local client scores vectors and metric patches", async () => {
    const client = new FindingStudioClient();
    const byVector = await client.score({
      vector: "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
    });
    assert.equal(byVector.data.score.baseScore, 9.8);
    const byMetrics = await client.score({
      metrics: {
        attackVector: "L",
        attackComplexity: "L",
        privilegesRequired: "L",
        userInteraction: "N",
        scope: "U",
        confidentiality: "H",
        integrity: "H",
        availability: "H",
      },
    });
    assert.equal(byMetrics.data.score.baseScore, 7.8);
  });

  test("local client records etags and snapshots clones", async () => {
    const finding = makeFinding();
    const client = new FindingStudioClient({ seed: [finding] });
    await client.list();
    assert.ok(client.etagFor("findings"));
    const snapshot = client.snapshot();
    snapshot[0].tags.push("mutated");
    assert.equal(client.snapshot()[0].tags.includes("mutated"), false);
  });

  test("custom request functions receive local requests", async () => {
    let seen: Request | null = null;
    const meta = {
      requestId: "req-1",
      page: 1,
      perPage: 25,
      total: 1,
      etag: "etag-1",
      version: "v6",
    };
    const client = new FindingStudioClient({
      request: async (request) => {
        seen = request;
        return new Response(JSON.stringify({ data: { total: 1 }, meta }), {
          status: 200,
          headers: { "content-type": "application/json" },
        });
      },
    });
    await client.stats();
    assert.ok(seen);
    assert.equal(seen?.method, "GET");
    assert.equal(seen?.url, "local://findings/stats");
    assert.ok(seen?.headers.get("x-v6-request-id"));
    assert.equal(client.etagFor("stats"), "etag-1");
  });

  test("custom request failures become client errors", async () => {
    const client = new FindingStudioClient({
      request: async () =>
        new Response(
          JSON.stringify({
            error: { code: "boom", message: "bad", details: ["x"] },
            meta: {
              requestId: "req-2",
              page: 1,
              perPage: 25,
              total: 0,
              etag: "etag-2",
              version: "v6",
            },
          }),
          { status: 500, headers: { "content-type": "application/json" } },
        ),
    });
    await assert.rejects(
      () => client.stats(),
      (error: unknown) => {
        assert.ok(error instanceof FindingClientError);
        assert.equal(error.code, "boom");
        assert.equal(error.message, "bad");
        assert.deepEqual(error.details, ["x"]);
        return true;
      },
    );
  });
});

describe("v6 surface", () => {
  test("buildSurfaceModel summarizes state", () => {
    const finding = makeFinding({
      state: FindingState.Triage,
      severity: Severity.Critical,
    });
    const state = makeState([finding]);
    const model = buildSurfaceModel(state);
    assert.equal(model.header.title, "Finding Studio");
    assert.equal(model.stats.total, 1);
    assert.equal(model.selected?.id, finding.id);
    assert.equal(model.visibleCount, 1);
    assert.ok(model.summary.includes("findings"));
    assert.equal(
      model.transitions.length,
      transitionsFrom(FindingState.Triage).length,
    );
  });

  test("describeSurface includes selection and history state", () => {
    const finding = makeFinding();
    let state = makeState([finding]);
    state = studioReducer(state, {
      type: "update",
      id: finding.id,
      patch: { title: "Changed" },
    });
    const description = describeSurface(state);
    assert.ok(description.includes("Finding Studio"));
    assert.ok(description.includes(`selected ${finding.key}`));
    assert.ok(description.includes("undo available"));
  });

  test("handleSurfaceKey maps undo redo and navigation", () => {
    const state = makeState([makeFinding()]);
    assert.equal(handleSurfaceKey(state, "z", { meta: true })?.action, "undo");
    assert.equal(
      handleSurfaceKey(state, "z", { meta: true, shift: true })?.action,
      "redo",
    );
    assert.equal(handleSurfaceKey(state, "y", { meta: true })?.action, "redo");
    assert.equal(handleSurfaceKey(state, "j")?.action, "next");
    assert.equal(handleSurfaceKey(state, "k")?.action, "previous");
    assert.equal(handleSurfaceKey(state, "escape")?.action, "clear");
  });

  test("handleSurfaceKey respects the active view", () => {
    const list = makeState([makeFinding()]);
    assert.equal(handleSurfaceKey(list, "d")?.action, "detail");
    assert.equal(handleSurfaceKey(list, "l"), null);
    const detail = studioReducer(list, { type: "set-view", view: "detail" });
    assert.equal(handleSurfaceKey(detail, "l")?.action, "list");
    assert.equal(handleSurfaceKey(list, "x"), null);
  });

  test("surfacePaneModel exposes pane visibility", () => {
    const finding = makeFinding();
    const base = makeState([finding]);
    const list = surfacePaneModel(base);
    assert.equal(list.showList, true);
    assert.equal(list.showDetail, false);
    assert.equal(list.showCvss, false);
    const detail = surfacePaneModel(
      studioReducer(base, { type: "set-view", view: "detail" }),
    );
    assert.equal(detail.showDetail, true);
    const cvss = surfacePaneModel(
      studioReducer(base, { type: "set-view", view: "cvss" }),
    );
    assert.equal(cvss.showCvss, true);
    const dedupe = surfacePaneModel(
      studioReducer(base, { type: "set-view", view: "dedupe" }),
    );
    assert.equal(dedupe.showDedupe, true);
    const empty = surfacePaneModel(makeState());
    assert.equal(empty.empty, true);
  });

  test("listSummaryModel formats counts and filters", () => {
    const state = studioReducer(makeState([makeFinding(), makeFinding()]), {
      type: "query",
      patch: { tags: ["web"] },
    });
    const summary = listSummaryModel(state);
    assert.equal(summary.total, "2");
    assert.equal(summary.visible, "2 of 2");
    assert.ok(summary.stats.includes("validated"));
    assert.equal(summary.filters, "#web");
  });

  test("nextSelectedId wraps and handles empty lists", () => {
    const findings = [makeFinding(), makeFinding(), makeFinding()];
    const state = makeState(findings);
    const page = selectPage(state);
    assert.equal(page.items.length, 3);
    assert.equal(nextSelectedId(state, "next"), page.items[0].id);
    assert.equal(nextSelectedId(state, "previous"), page.items[1].id);
    const last = studioReducer(state, { type: "select", id: page.items[2].id });
    assert.equal(nextSelectedId(last, "next"), page.items[0].id);
    assert.equal(nextSelectedId(makeState(), "next"), null);
  });

  test("nextSelectedId starts at the first item when selection is absent", () => {
    const finding = makeFinding();
    const state = studioReducer(makeState([finding]), {
      type: "select",
      id: "missing",
    });
    assert.equal(nextSelectedId(state, "next"), finding.id);
  });

  test("draftFinding creates a fresh draft", () => {
    const state = makeState([makeFinding(), makeFinding()]);
    const draft = draftFinding(state);
    assert.equal(draft.id, "draft-003");
    assert.equal(draft.key, "F-003");
    assert.equal(draft.title, "Untitled finding");
    assert.equal(draft.state, FindingState.Draft);
    assert.equal(draft.severity, Severity.Info);
    assert.equal(draft.confidence, Confidence.Speculative);
  });

  test("draftFinding accepts a title", () => {
    const draft = draftFinding(makeState(), "Custom title");
    assert.equal(draft.title, "Custom title");
    assert.equal(draft.id, "draft-001");
  });

  test("exportSummary reports findings and JSON bytes", () => {
    const summary = exportSummary(makeState([makeFinding(), makeFinding()]));
    assert.ok(summary.startsWith("2 findings"));
    assert.ok(summary.includes("bytes of JSON"));
  });

  test("transitionHint describes selection and actions", () => {
    assert.equal(
      transitionHint(makeState()),
      "Select a finding to see workflow actions.",
    );
    const draft = makeFinding({
      state: FindingState.Draft,
      severity: Severity.High,
    });
    const hint = transitionHint(makeState([draft]));
    assert.ok(hint.includes("workflow actions are available"));
    const archived = makeFinding({ state: FindingState.Archived });
    assert.equal(
      transitionHint(makeState([archived])),
      "1 of 1 workflow actions are available.",
    );
  });
});
