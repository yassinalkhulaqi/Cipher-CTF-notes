import assert from "node:assert/strict";
import test from "node:test";

import {
  DAG_CODES,
  DagError,
  ancestorsOf,
  blockedBy,
  buildDag,
  dagChecksum,
  dagSummary,
  descendantsOf,
  isAcyclic,
  leavesOf,
  levelOf,
  longestChain,
  parallelLevels,
  rootsOf,
  topologicalOrder,
  validateBindings,
  validateDag,
  validatePlaybookGraph,
} from "../src/features/v6-playbook-orchestrator/dag";
import {
  conditionNames,
  describeCondition,
  interpolate,
  interpolateChecked,
  templateRefs,
  validateCondition,
  validateTemplate,
} from "../src/features/v6-playbook-orchestrator/expression";
import {
  centerX,
  centerY,
  edgeKey,
  layoutChecksum,
  layoutPlaybook,
  nextNodeId,
  nodeAt,
  nodesAtLevel,
  normalizeLayoutOptions,
  orderedNodes,
} from "../src/features/v6-playbook-orchestrator/layout";
import {
  averageTicks,
  compareRuns,
  completedSteps,
  failedSteps,
  filterSteps,
  latestRun,
  runCounts,
  runTimeline,
  statusCountsLine,
  statusOf,
  stepOf,
  stepsByStatus,
  totalTicks,
  traceChecksum,
  traceCounts,
  traceProgress,
  traceSummary,
} from "../src/features/v6-playbook-orchestrator/trace";
import {
  applyOrchestratorAction,
  createOrchestratorStore,
  initialOrchestratorCore,
  selectCanRun,
  selectDag,
  selectLayout,
  selectRun,
  selectSelectedStep,
  selectStepStatuses,
  selectVisibleTraceSteps,
} from "../src/features/v6-playbook-orchestrator/state";
import {
  Method,
  PlaybookClient,
  PlaybookClientError,
  envelopeOf,
  etagFor,
  failureOf,
  failureResponse,
  isEnvelope,
  isFailure,
  makeMeta,
  metaFromWire,
  metaToWire,
  padRequestId,
  queryString,
  routeUrl,
  successResponse,
} from "../src/features/v6-playbook-orchestrator/api";
import {
  FailureMode,
  InputSource,
  actionLabel,
  PlaybookModelError,
  RunStatus,
  StepStatus,
  VariableScope,
  WorkbenchTab,
  actionFromWire,
  executionTraceToWire,
  actionToWire,
  canonicalJson,
  clampLimit,
  countByStatus,
  failureModeLabel,
  formatOutputRef,
  inputFromWire,
  inputLabel,
  inputToWire,
  isStepStatus,
  makeAction,
  makeInput,
  makePlaybook,
  makePolicy,
  makeStep,
  makeVariable,
  parseFailureMode,
  parseInputSource,
  parseOutputRef,
  parseRunStatus,
  parseStepStatus,
  parseVariableScope,
  playbookChecksum,
  playbookFromWire,
  playbookToWire,
  renderJsonScalar,
  resolveVariables,
  runRecordFromWire,
  scopeDominates,
  scopeRank,
  stableChecksum,
  statusGlyph,
  statusLabel,
  statusRank,
  statusTone,
  stepById,
  stepFromWire,
  stepIds,
  stepToWire,
  truncate,
  uniqueStrings,
  variableNames,
  withStep,
  withoutStep,
} from "../src/features/v6-playbook-orchestrator/types";

const diamondSteps = [
  makeStep({ id: "root", outputs: ["seed"] }),
  makeStep({
    id: "left",
    dependsOn: ["root"],
    inputs: [
      makeInput({ name: "seed", source: InputSource.OUTPUT, ref: "root.seed" }),
    ],
    outputs: ["left_out"],
  }),
  makeStep({
    id: "right",
    dependsOn: ["root"],
    inputs: [
      makeInput({ name: "seed", source: InputSource.OUTPUT, ref: "root.seed" }),
    ],
    outputs: ["right_out"],
  }),
  makeStep({
    id: "sink",
    dependsOn: ["left", "right"],
    inputs: [
      makeInput({
        name: "from_left",
        source: InputSource.OUTPUT,
        ref: "left.left_out",
      }),
      makeInput({
        name: "from_right",
        source: InputSource.OUTPUT,
        ref: "right.right_out",
      }),
    ],
  }),
];

function diamondPlaybook() {
  return makePlaybook({ id: "triage", title: "Triage", steps: diamondSteps });
}

function sampleTrace() {
  return {
    runId: "run-000001",
    playbookId: "triage",
    status: RunStatus.PARTIAL,
    order: ["a", "b", "c"],
    levels: [["a"], ["b", "c"]],
    steps: [
      {
        stepId: "a",
        status: StepStatus.OK,
        attempts: 1,
        resolvedInputs: [],
        outputs: { out: "a:out:1" },
        ticks: 2,
        message: "",
      },
      {
        stepId: "b",
        status: StepStatus.FAILED,
        attempts: 2,
        resolvedInputs: [],
        outputs: {},
        ticks: 4,
        message: "simulated failure",
      },
      {
        stepId: "c",
        status: StepStatus.SKIPPED,
        attempts: 0,
        resolvedInputs: [],
        outputs: {},
        ticks: 0,
        message: "blocked",
      },
    ],
    ticks: 6,
  };
}

test("enums parse and reject unknown values", () => {
  assert.equal(parseStepStatus(" OK "), StepStatus.OK);
  assert.equal(parseRunStatus("Succeeded"), RunStatus.SUCCEEDED);
  assert.equal(parseFailureMode("Retry"), FailureMode.RETRY);
  assert.equal(parseVariableScope("STEP"), VariableScope.STEP);
  assert.equal(parseInputSource("output"), InputSource.OUTPUT);
  assert.equal(isStepStatus("failed"), true);
  assert.equal(isStepStatus("done"), false);
  assert.throws(() => parseStepStatus("done"), PlaybookModelError);
  assert.throws(() => parseRunStatus("done"), PlaybookModelError);
  assert.throws(() => parseFailureMode("abort"), PlaybookModelError);
  assert.throws(() => parseVariableScope("global"), PlaybookModelError);
  assert.throws(() => parseInputSource("file"), PlaybookModelError);
});

test("scope precedence ranks step above run above playbook above default", () => {
  assert.equal(scopeRank(VariableScope.DEFAULT), 0);
  assert.equal(scopeRank(VariableScope.STEP), 3);
  assert.equal(scopeDominates(VariableScope.RUN, VariableScope.PLAYBOOK), true);
  assert.equal(scopeDominates(VariableScope.DEFAULT, VariableScope.RUN), false);
});

test("status helpers expose rank, label, glyph and tone", () => {
  assert.ok(statusRank(StepStatus.FAILED) > statusRank(StepStatus.OK));
  assert.equal(statusLabel(StepStatus.OK), "Completed");
  assert.equal(statusGlyph(StepStatus.FAILED), "✕");
  assert.equal(statusTone(StepStatus.OK), "success");
  assert.equal(statusTone(StepStatus.FAILED), "danger");
  assert.equal(statusTone(StepStatus.RUNNING), "active");
  assert.equal(failureModeLabel(FailureMode.CONTINUE), "Continue on failure");
});

test("step construction validates ids, duplicates and references", () => {
  const step = makeStep({
    id: "scan",
    outputs: ["ports"],
    dependsOn: ["scout"],
    inputs: [
      makeInput({
        name: "targets",
        source: InputSource.OUTPUT,
        ref: "scout.hosts",
      }),
    ],
  });
  assert.equal(step.id, "scan");
  assert.equal(step.outputs[0], "ports");
  assert.throws(() => makeStep({ id: "bad id" }), PlaybookModelError);
  assert.throws(
    () => makeStep({ id: "a", outputs: ["x", "x"] }),
    PlaybookModelError,
  );
  assert.throws(
    () => makeStep({ id: "a", dependsOn: ["b", "b"] }),
    PlaybookModelError,
  );
  assert.throws(
    () =>
      makeStep({
        id: "a",
        inputs: [makeInput({ name: "x" }), makeInput({ name: "x" })],
      }),
    PlaybookModelError,
  );
  assert.throws(
    () => makeStep({ id: "a", failAttempts: -1 }),
    PlaybookModelError,
  );
  assert.throws(
    () => makeInput({ name: "x", source: InputSource.OUTPUT, ref: "nodot" }),
    PlaybookModelError,
  );
  assert.throws(
    () => makeInput({ name: "x", source: InputSource.LITERAL, ref: "value" }),
    PlaybookModelError,
  );
});

test("action kinds are normalized", () => {
  const action = makeAction({ kind: " Recon Scan ", target: " host/1 " });
  assert.equal(action.kind, "recon_scan");
  assert.equal(action.target, "host/1");
  assert.throws(() => makeAction({ kind: "" }), PlaybookModelError);
});

test("playbook construction enforces invariants", () => {
  const playbook = diamondPlaybook();
  assert.equal(playbook.id, "triage");
  assert.deepEqual(stepIds(playbook), ["root", "left", "right", "sink"]);
  assert.equal(stepById(playbook, "sink")?.id, "sink");
  assert.equal(stepById(playbook, "ghost"), null);
  assert.throws(() => makePlaybook({ id: "" }), PlaybookModelError);
  assert.throws(
    () => makePlaybook({ id: "a", version: 0 }),
    PlaybookModelError,
  );
  assert.throws(
    () =>
      makePlaybook({
        id: "a",
        variables: [
          makeVariable({ name: "x", scope: VariableScope.RUN }),
          makeVariable({ name: "x", scope: VariableScope.RUN }),
        ],
      }),
    PlaybookModelError,
  );
  assert.throws(() => makePolicy({ maxAttempts: 0 }), PlaybookModelError);
});

test("playbook edits preserve order and identity", () => {
  const playbook = diamondPlaybook();
  const renamed = withStep(
    playbook,
    makeStep({ id: "left", title: "Left branch" }),
  );
  assert.equal(renamed.steps.length, 4);
  assert.equal(stepById(renamed, "left")?.title, "Left branch");
  const extended = withStep(playbook, makeStep({ id: "extra" }));
  assert.deepEqual(stepIds(extended), [
    "root",
    "left",
    "right",
    "sink",
    "extra",
  ]);
  assert.deepEqual(stepIds(withoutStep(playbook, "root")), [
    "left",
    "right",
    "sink",
  ]);
});

test("variable resolution honours scope precedence", () => {
  const resolved = resolveVariables([
    makeVariable({
      name: "mode",
      value: "default",
      scope: VariableScope.DEFAULT,
    }),
    makeVariable({ name: "mode", value: "run", scope: VariableScope.RUN }),
    makeVariable({
      name: "mode",
      value: "playbook",
      scope: VariableScope.PLAYBOOK,
    }),
  ]);
  assert.deepEqual(resolved.get("mode"), {
    value: "run",
    scope: VariableScope.RUN,
  });
  assert.deepEqual(variableNames(diamondPlaybook()), []);
});

test("wire codecs round-trip playbooks", () => {
  const playbook = diamondPlaybook();
  const wire = playbookToWire(playbook);
  const restored = playbookFromWire(wire);
  assert.deepEqual(restored, playbook);
  assert.equal(playbookChecksum(restored), playbookChecksum(playbook));
  const step = diamondSteps[1];
  assert.deepEqual(stepFromWire(stepToWire(step)), step);
  assert.deepEqual(actionFromWire(actionToWire(step.action)), step.action);
  assert.deepEqual(inputFromWire(inputToWire(step.inputs[0])), step.inputs[0]);
});

test("json helpers are canonical and deterministic", () => {
  assert.equal(canonicalJson({ b: 1, a: 2 }), canonicalJson({ a: 2, b: 1 }));
  assert.equal(stableChecksum({ a: 1 }), stableChecksum({ a: 1 }));
  assert.notEqual(stableChecksum({ a: 1 }), stableChecksum({ a: 2 }));
  assert.equal(renderJsonScalar(null), "null");
  assert.equal(renderJsonScalar(true), "true");
  assert.equal(renderJsonScalar("x"), "x");
  assert.equal(truncate("abcdef", 4), "abc…");
  assert.equal(truncate("ab", 4), "ab");
  assert.equal(clampLimit(0), 1);
  assert.equal(clampLimit(5000), 1000);
  assert.deepEqual(uniqueStrings(["a", "b", "a"]), ["a", "b"]);
  assert.deepEqual(
    countByStatus([StepStatus.OK, StepStatus.OK, StepStatus.FAILED]),
    {
      pending: 0,
      running: 0,
      ok: 2,
      skipped: 0,
      failed: 1,
    },
  );
});

test("output references parse and format", () => {
  assert.deepEqual(parseOutputRef("scout.hosts"), {
    stepId: "scout",
    output: "hosts",
  });
  assert.deepEqual(parseOutputRef("scan:ports"), {
    stepId: "scan",
    output: "ports",
  });
  assert.equal(formatOutputRef("scan", "ports"), "scan.ports");
  assert.throws(() => parseOutputRef("hosts"), PlaybookModelError);
});

test("input labels describe each binding source", () => {
  assert.equal(
    inputLabel(
      makeInput({ name: "x", source: InputSource.OUTPUT, ref: "a.b" }),
    ),
    "x ← a.b",
  );
  assert.equal(
    inputLabel(
      makeInput({ name: "x", source: InputSource.VARIABLE, ref: "mode" }),
    ),
    "x ← $mode",
  );
  assert.equal(
    inputLabel(
      makeInput({ name: "x", source: InputSource.LITERAL, defaultValue: 3 }),
    ),
    "x = 3",
  );
  assert.equal(
    actionLabel(makeAction({ kind: "scan", target: "host" })),
    "scan → host",
  );
});

test("dag builds stable order and levels", () => {
  const index = buildDag(diamondSteps);
  assert.deepEqual(index.order, ["root", "left", "right", "sink"]);
  assert.deepEqual(index.levels, [["root"], ["left", "right"], ["sink"]]);
  assert.equal(levelOf(index, "sink"), 2);
  assert.equal(levelOf(index, "ghost"), -1);
  assert.equal(index.edges.length, 4);
  assert.equal(isAcyclic(index), true);
  assert.deepEqual(rootsOf(index), ["root"]);
  assert.deepEqual(leavesOf(index), ["sink"]);
  assert.deepEqual(parallelLevels(diamondSteps), [
    ["root"],
    ["left", "right"],
    ["sink"],
  ]);
});

test("dag tie-break is lexicographic", () => {
  const order = topologicalOrder([
    makeStep({ id: "zeta" }),
    makeStep({ id: "alpha" }),
    makeStep({ id: "mike" }),
  ]);
  assert.deepEqual(order, ["alpha", "mike", "zeta"]);
});

test("dag detects cycles, self references and unknown dependencies", () => {
  const cyclic = buildDag([
    makeStep({ id: "a", dependsOn: ["c"] }),
    makeStep({ id: "b", dependsOn: ["a"] }),
    makeStep({ id: "c", dependsOn: ["b"] }),
  ]);
  assert.equal(isAcyclic(cyclic), false);
  assert.deepEqual(cyclic.cycles, [["a", "b", "c"]]);
  assert.throws(
    () =>
      topologicalOrder([
        makeStep({ id: "a", dependsOn: ["b"] }),
        makeStep({ id: "b", dependsOn: ["a"] }),
      ]),
    DagError,
  );
  const dangling = buildDag([makeStep({ id: "a", dependsOn: ["ghost"] })]);
  assert.deepEqual(dangling.unknownDependencies, [["a", "ghost"]]);
  assert.throws(
    () => topologicalOrder([makeStep({ id: "a", dependsOn: ["ghost"] })]),
    DagError,
  );
  const selfish = buildDag([makeStep({ id: "a", dependsOn: ["a"] })]);
  assert.deepEqual(selfish.selfDependencies, ["a"]);
  assert.deepEqual(selfish.cycles, [["a"]]);
  const duplicated = buildDag([makeStep({ id: "a" }), makeStep({ id: "a" })]);
  assert.deepEqual(duplicated.duplicateIds, ["a"]);
});

test("dag reachability and longest chain", () => {
  const index = buildDag(diamondSteps);
  assert.deepEqual(ancestorsOf(index, "sink"), ["left", "right", "root"]);
  assert.deepEqual(descendantsOf(index, "root"), ["left", "right", "sink"]);
  assert.deepEqual(blockedBy(index, "left"), ["sink"]);
  const chain = longestChain(index);
  assert.equal(chain.length, 3);
  assert.equal(chain[0], "root");
  assert.equal(chain[2], "sink");
});

test("dag validation reports structured codes", () => {
  const issues = validateDag([
    makeStep({ id: "a", dependsOn: ["ghost", "a"] }),
    makeStep({ id: "b", dependsOn: ["c"] }),
    makeStep({ id: "c", dependsOn: ["b"] }),
  ]);
  const codes = issues.map((issue) => issue.code);
  assert.ok(codes.includes(DAG_CODES.unknownDependency));
  assert.ok(codes.includes(DAG_CODES.selfDependency));
  assert.ok(codes.includes(DAG_CODES.cyclic));
  const bindingIssues = validateBindings([
    makeStep({ id: "source", outputs: ["real"] }),
    makeStep({
      id: "consumer",
      inputs: [
        makeInput({
          name: "x",
          source: InputSource.OUTPUT,
          ref: "source.fake",
        }),
      ],
    }),
    makeStep({
      id: "other",
      inputs: [
        makeInput({ name: "x", source: InputSource.OUTPUT, ref: "ghost.real" }),
      ],
    }),
  ]);
  const bindingCodes = bindingIssues.map((issue) => issue.code);
  assert.ok(bindingCodes.includes(DAG_CODES.unknownOutput));
  assert.ok(bindingCodes.includes(DAG_CODES.outputNotDependency));
  assert.ok(bindingCodes.includes(DAG_CODES.unknownOutputStep));
  assert.equal(validatePlaybookGraph(diamondSteps).length, 0);
});

test("dag checksum and summary are deterministic", () => {
  const index = buildDag(diamondSteps);
  assert.equal(dagChecksum(index), dagChecksum(buildDag(diamondSteps)));
  const summary = dagSummary(index);
  assert.equal(summary.steps, 4);
  assert.equal(summary.edges, 4);
  assert.equal(summary.depth, 3);
  assert.equal(summary.width, 2);
  assert.deepEqual(summary.roots, ["root"]);
  assert.deepEqual(summary.leaves, ["sink"]);
  assert.equal(summary.cyclic, false);
  const empty = dagSummary(buildDag([]));
  assert.equal(empty.steps, 0);
  assert.equal(empty.width, 0);
});

test("templates reference and render declared variables", () => {
  assert.deepEqual(
    templateRefs("host {{ target }} port {{ port }} again {{ target }}"),
    ["target", "port"],
  );
  assert.equal(
    interpolate("host {{ target }}:{{ port }}", {
      target: "10.0.0.1",
      port: 443,
    }),
    "host 10.0.0.1:443",
  );
  assert.throws(
    () => interpolate("{{ nope }}", {}),
    /Unknown template variable/,
  );
  assert.throws(() => interpolate("{{ a", { a: 1 }), /unbalanced/);
  assert.deepEqual(
    validateTemplate("{{ nope }}", ["known"]).map((i) => i.code),
    ["unknown_template_ref"],
  );
  assert.deepEqual(validateTemplate("{{ known }}", ["known"]), []);
  assert.equal(validateTemplate("{{ a")[0].code, "invalid_template");
  const checked = interpolateChecked("host {{ target }}", { target: "a" });
  assert.equal(checked.rendered, "host a");
  assert.deepEqual(checked.issues, []);
  const failed = interpolateChecked("host {{ target }}", {});
  assert.equal(failed.rendered, "");
  assert.equal(failed.issues[0].code, "unknown_template_ref");
});

test("conditions are linted without evaluating", () => {
  assert.deepEqual(conditionNames("risk >= threshold and approved"), [
    "risk",
    "threshold",
    "approved",
  ]);
  assert.deepEqual(conditionNames("defined(mode) and length(items) > 0"), [
    "mode",
    "items",
  ]);
  assert.deepEqual(validateCondition("risk >= 2"), []);
  assert.equal(validateCondition("(a and b")[0].code, "invalid_expression");
  assert.equal(validateCondition("a and")[0].code, "invalid_expression");
  assert.equal(validateCondition("a > > b")[0].code, "invalid_expression");
  assert.equal(
    validateCondition("'unterminated")[0].code,
    "invalid_expression",
  );
  assert.equal(validateCondition("a @ b")[0].code, "invalid_expression");
  assert.equal(
    validateCondition("mystery > 1", ["risk"])[0].code,
    "unknown_variable",
  );
  assert.equal(describeCondition("risk > 1"), "depends on risk");
  assert.equal(describeCondition("1 + 1"), "unconditional");
});

test("layout is deterministic and layered", () => {
  const index = buildDag(diamondSteps);
  const layout = layoutPlaybook(index, "triage");
  assert.equal(layout.playbookId, "triage");
  assert.equal(layout.levels, 3);
  assert.equal(layout.direction, "vertical");
  assert.ok(layout.width > 0);
  assert.ok(layout.height > 0);
  const again = layoutPlaybook(buildDag(diamondSteps), "triage");
  assert.equal(layoutChecksum(layout), layoutChecksum(again));
  const root = nodeAt(layout, "root");
  const sink = nodeAt(layout, "sink");
  assert.ok(root !== undefined && sink !== undefined);
  assert.ok((sink?.y ?? 0) > (root?.y ?? 0));
  assert.equal(centerX(root!), root!.x + root!.width / 2);
  assert.equal(centerY(root!), root!.y + root!.height / 2);
  assert.equal(nodesAtLevel(layout, 1).length, 2);
  assert.deepEqual(
    orderedNodes(layout).map((node) => node.id),
    ["root", "left", "right", "sink"],
  );
  assert.equal(layout.edges.length, 4);
  assert.equal(
    edgeKey(layout.edges[0]),
    `${layout.edges[0].source}\u0000${layout.edges[0].target}`,
  );
});

test("layout supports horizontal direction and empty graphs", () => {
  const index = buildDag(diamondSteps);
  const vertical = layoutPlaybook(index, "triage", { direction: "vertical" });
  const horizontal = layoutPlaybook(index, "triage", {
    direction: "horizontal",
  });
  assert.notEqual(vertical.width, horizontal.width);
  assert.equal(layoutPlaybook(buildDag([]), "empty").nodes.length, 0);
  assert.equal(layoutPlaybook(buildDag([]), "empty").levels, 0);
});

test("layout options are normalized and validated", () => {
  const options = normalizeLayoutOptions({ gapX: 10 });
  assert.equal(options.gapX, 10);
  assert.equal(options.direction, "vertical");
  assert.throws(
    () => normalizeLayoutOptions({ direction: "diagonal" as never }),
    /direction/,
  );
  assert.throws(() => normalizeLayoutOptions({ gapX: -1 }), /non-negative/);
  assert.throws(
    () => normalizeLayoutOptions({ nodeWidth: 0 }),
    /positive size/,
  );
});

test("layout keyboard navigation wraps deterministically", () => {
  const layout = layoutPlaybook(buildDag(diamondSteps), "triage");
  assert.equal(nextNodeId(layout, null, 1), "root");
  assert.equal(nextNodeId(layout, "root", 1), "left");
  assert.equal(nextNodeId(layout, "sink", 1), "root");
  assert.equal(nextNodeId(layout, "root", -1), "sink");
  assert.equal(
    nextNodeId(layoutPlaybook(buildDag([]), "empty"), null, 1),
    null,
  );
});

test("trace helpers summarize statuses and progress", () => {
  const trace = sampleTrace();
  assert.equal(statusOf(trace, "a"), StepStatus.OK);
  assert.equal(statusOf(trace, "missing"), StepStatus.PENDING);
  assert.equal(stepOf(trace, "b")?.stepId, "b");
  assert.deepEqual(traceCounts(trace), {
    pending: 0,
    running: 0,
    ok: 1,
    skipped: 1,
    failed: 1,
  });
  assert.equal(traceProgress(trace), 1);
  assert.equal(totalTicks(trace), 6);
  assert.deepEqual(
    completedSteps(trace).map((step) => step.stepId),
    ["a"],
  );
  assert.deepEqual(
    failedSteps(trace).map((step) => step.stepId),
    ["b"],
  );
  assert.deepEqual(
    stepsByStatus(trace, StepStatus.SKIPPED).map((step) => step.stepId),
    ["c"],
  );
  assert.deepEqual(filterSteps(trace, "all").length, 3);
  assert.equal(filterSteps(trace, StepStatus.FAILED).length, 1);
  assert.match(traceSummary(trace), /run-000001 partial ticks=6/);
  assert.match(statusCountsLine(trace), /Completed: 1/);
  assert.equal(traceChecksum(trace), traceChecksum(sampleTrace()));
});

test("trace comparison reports deltas", () => {
  const left = sampleTrace();
  const right = {
    ...sampleTrace(),
    status: RunStatus.SUCCEEDED,
    ticks: 3,
    steps: sampleTrace().steps.map((step) =>
      step.stepId === "b" ? { ...step, status: StepStatus.OK } : step,
    ),
  };
  const delta = compareRuns(left, right);
  assert.equal(delta.statusChanged, true);
  assert.equal(delta.ticks, -3);
  assert.deepEqual(delta.newlyFailed, []);
  assert.deepEqual(delta.newlyPassed, ["b"]);
});

test("run history helpers are ordered", () => {
  const makeRun = (sequence: number) => ({
    sequence,
    runId: `run-${String(sequence).padStart(6, "0")}`,
    playbookId: "triage",
    status: sequence === 2 ? RunStatus.FAILED : RunStatus.SUCCEEDED,
    variables: {},
    trace: {
      ...sampleTrace(),
      runId: `run-${String(sequence).padStart(6, "0")}`,
    },
  });
  const runs = [makeRun(2), makeRun(1)];
  assert.equal(latestRun(runs)?.sequence, 2);
  assert.deepEqual(
    runTimeline(runs).map((entry) => entry.sequence),
    [1, 2],
  );
  assert.equal(runCounts(runs).succeeded, 1);
  assert.equal(runCounts(runs).failed, 1);
  assert.equal(averageTicks(runs), 6);
  assert.equal(averageTicks([]), 0);
  assert.equal(latestRun([]), null);
});

test("state reducer manages selection, filters and runs", () => {
  const playbook = diamondPlaybook();
  let core = initialOrchestratorCore(playbook);
  assert.equal(core.tab, WorkbenchTab.GRAPH);
  core = applyOrchestratorAction(core, { type: "step/select", id: "left" });
  assert.equal(core.selectedStepId, "left");
  core = applyOrchestratorAction(core, { type: "step/select", id: "ghost" });
  assert.equal(core.selectedStepId, "left");
  core = applyOrchestratorAction(core, { type: "step/hover", id: "root" });
  assert.equal(core.hoveredStepId, "root");
  core = applyOrchestratorAction(core, {
    type: "trace/filter",
    status: StepStatus.FAILED,
  });
  assert.equal(core.statusFilter, StepStatus.FAILED);
  core = applyOrchestratorAction(core, { type: "trace/filter", status: "all" });
  assert.equal(core.statusFilter, "all");
  core = applyOrchestratorAction(core, {
    type: "run/record",
    record: {
      sequence: 1,
      runId: "run-000001",
      playbookId: "triage",
      status: RunStatus.SUCCEEDED,
      variables: {},
      trace: sampleTrace(),
    },
  });
  assert.equal(core.runs.length, 1);
  assert.equal(core.selectedRunId, "run-000001");
  assert.equal(core.trace?.runId, "run-000001");
  core = applyOrchestratorAction(core, {
    type: "run/record",
    record: {
      sequence: 1,
      runId: "run-000001",
      playbookId: "triage",
      status: RunStatus.SUCCEEDED,
      variables: {},
      trace: sampleTrace(),
    },
  });
  assert.equal(core.runs.length, 1);
  core = applyOrchestratorAction(core, {
    type: "run/select",
    runId: "run-000001",
  });
  assert.equal(core.trace?.runId, "run-000001");
  core = applyOrchestratorAction(core, {
    type: "run/select",
    runId: "run-999999",
  });
  assert.equal(core.selectedRunId, "run-000001");
  core = applyOrchestratorAction(core, {
    type: "layout/direction",
    direction: "horizontal",
  });
  assert.equal(core.direction, "horizontal");
  core = applyOrchestratorAction(core, {
    type: "tab/set",
    tab: WorkbenchTab.TRACE,
  });
  assert.equal(core.tab, WorkbenchTab.TRACE);
  core = applyOrchestratorAction(core, {
    type: "playbook/set",
    playbook: null,
  });
  assert.equal(core.playbook, null);
  assert.equal(core.runs.length, 0);
  assert.equal(core.trace, null);
});

test("state selectors derive dag, layout and trace views", () => {
  const playbook = diamondPlaybook();
  let core = initialOrchestratorCore(playbook);
  assert.equal(selectDag(core).steps.length, 4);
  assert.equal(selectLayout(core).levels, 3);
  assert.equal(selectCanRun(core), true);
  core = applyOrchestratorAction(core, { type: "step/select", id: "sink" });
  assert.equal(selectSelectedStep(core)?.id, "sink");
  const trace = sampleTrace();
  core = applyOrchestratorAction(core, { type: "trace/set", trace });
  assert.deepEqual(selectStepStatuses(core), {
    a: StepStatus.OK,
    b: StepStatus.FAILED,
    c: StepStatus.SKIPPED,
  });
  assert.equal(selectVisibleTraceSteps(core).length, 3);
  core = applyOrchestratorAction(core, {
    type: "trace/filter",
    status: StepStatus.FAILED,
  });
  assert.equal(selectVisibleTraceSteps(core).length, 1);
  assert.equal(selectRun(core), null);
  assert.equal(selectCanRun(initialOrchestratorCore()), false);
});

test("zustand store dispatches the same reducer", () => {
  const store = createOrchestratorStore(diamondPlaybook());
  store.getState().dispatch({ type: "step/select", id: "root" });
  assert.equal(store.getState().selectedStepId, "root");
  store.getState().dispatch({ type: "tab/set", tab: WorkbenchTab.HISTORY });
  assert.equal(store.getState().tab, WorkbenchTab.HISTORY);
  store.getState().dispatch({ type: "state/reset" });
  assert.equal(store.getState().playbook, null);
});

test("api metadata and envelopes are validated", () => {
  const meta = makeMeta({ requestId: "v6-000001", total: 2 });
  assert.deepEqual(metaFromWire(metaToWire(meta)), meta);
  assert.throws(() => makeMeta({ page: 0 }), /Invalid API metadata/);
  const envelope = envelopeOf({ a: 1 });
  assert.equal(isEnvelope(envelope), true);
  assert.equal(isEnvelope(null), false);
  assert.equal(envelope.meta.total, 1);
  assert.match(etagFor({ a: 1 }), /^W\/"/);
  assert.equal(padRequestId(7), "v6-000007");
});

test("api failure helpers are structured", () => {
  const failure = failureOf("bad", "Bad request", { field: "id" });
  assert.equal(isFailure(failure), true);
  assert.equal(isFailure({ error: { code: "x" } }), false);
  assert.equal(isFailure("nope"), false);
  assert.throws(() => failureOf("", "message"));
  const response = failureResponse("bad", "Bad request", 400);
  assert.equal(response.status, 400);
  const ok = successResponse({ a: 1 });
  assert.equal(ok.status, 200);
});

test("api urls sort query parameters", () => {
  assert.equal(queryString({ b: 2, a: 1, skip: undefined }), "?a=1&b=2");
  assert.equal(queryString(), "");
  assert.equal(
    routeUrl("local://x", "playbook.get", { id: "a b" }),
    "local://x/playbook.get?id=a%20b",
  );
});

test("client caches etags and reuses cached envelopes on 304", async () => {
  const requests: Request[] = [];
  let calls = 0;
  const transport = async (request: Request): Promise<Response> => {
    requests.push(request);
    calls += 1;
    if (calls === 1) {
      return successResponse({ status: "ok" }, { etag: 'W/"abc"' });
    }
    return new Response(null, { status: 304 });
  };
  const client = new PlaybookClient({ transport });
  const first = await client.health();
  assert.equal(first.status, "ok");
  const second = await client.health();
  assert.equal(second.status, "ok");
  assert.equal(requests.length, 2);
  assert.equal(requests[1].headers.get("if-none-match"), 'W/"abc"');
  assert.equal(client.requestCount(), 2);
  assert.equal(client.requestsFor("playbook.health").length, 2);
  assert.equal(client.hasEtag("playbook.health"), true);
  assert.equal(client.clearEtag("playbook.health"), true);
  assert.equal(client.hasEtag("playbook.health"), false);
  assert.equal(client.lastRequest()?.method, "GET");
  client.reset();
  assert.equal(client.requestCount(), 0);
});

test("client decodes successful envelopes", async () => {
  const playbook = diamondPlaybook();
  const transport = async (request: Request): Promise<Response> => {
    const url = new URL(request.url);
    if (url.pathname.endsWith("playbook.get")) {
      return successResponse(playbookToWire(playbook));
    }
    if (url.pathname.endsWith("playbook.list")) {
      return successResponse([playbookToWire(playbook)], { total: 1 });
    }
    if (url.pathname.endsWith("playbook.create")) {
      return successResponse(
        {
          sequence: 1,
          playbook_id: "triage",
          checksum: "abc",
          version: 1,
          label: "register",
          changes: ["id", "steps"],
        },
        {},
        201,
      );
    }
    if (url.pathname.endsWith("playbook.validate")) {
      return successResponse({
        ok: false,
        issues: [{ code: "x", message: "X", path: "p" }],
      });
    }
    if (url.pathname.endsWith("playbook.plan")) {
      return successResponse({
        playbook_id: "triage",
        order: ["root", "left", "right", "sink"],
        levels: [["root"], ["left", "right"], ["sink"]],
        edges: [["root", "left"]],
        estimated_ticks: 11,
      });
    }
    if (url.pathname.endsWith("playbook.preview")) {
      return successResponse({
        trace: executionTraceToWire(sampleTrace()),
        rollback: { run_id: "run-000001", steps: [] },
      });
    }
    if (url.pathname.endsWith("playbook.run")) {
      return successResponse({
        sequence: 1,
        run_id: "run-000001",
        playbook_id: "triage",
        status: "succeeded",
        variables: { mode: "fast" },
        trace: sampleTrace(),
      });
    }
    if (url.pathname.endsWith("playbook.runs")) {
      return successResponse([
        {
          sequence: 1,
          run_id: "run-000001",
          playbook_id: "triage",
          status: "succeeded",
          variables: {},
          trace: sampleTrace(),
        },
      ]);
    }
    if (url.pathname.endsWith("playbook.schedule")) {
      return successResponse({
        id: "hourly",
        playbook_id: "triage",
        interval_ticks: 5,
        enabled: true,
        next_tick: 0,
      });
    }
    if (url.pathname.endsWith("playbook.schedules")) {
      return successResponse([
        {
          id: "hourly",
          playbook_id: "triage",
          interval_ticks: 5,
          enabled: true,
          next_tick: 0,
        },
      ]);
    }
    if (url.pathname.endsWith("playbook.snapshot")) {
      return successResponse({ run_sequence: 1 });
    }
    return failureResponse("not_found", "Unknown route", 404);
  };
  const client = new PlaybookClient({ transport });
  assert.equal((await client.get("triage")).id, "triage");
  assert.equal((await client.list()).length, 1);
  const revision = await client.create(playbook);
  assert.equal(revision.version, 1);
  assert.equal((await client.validate("triage"))[0].code, "x");
  assert.equal((await client.plan("triage")).levels.length, 3);
  assert.equal((await client.preview("triage")).runId, "run-000001");
  assert.equal((await client.run("triage")).runId, "run-000001");
  assert.equal((await client.runs("triage")).length, 1);
  const schedule = await client.schedule({
    id: "hourly",
    playbookId: "triage",
    intervalTicks: 5,
    enabled: true,
    nextTick: 0,
  });
  assert.equal(schedule.intervalTicks, 5);
  assert.equal((await client.schedules()).length, 1);
  assert.equal((await client.snapshot()).run_sequence, 1);
  const createRequest = client.requestsFor("playbook.create")[0];
  assert.equal(createRequest.method, "POST");
  const body = JSON.parse(await createRequest.text());
  assert.equal(body.id, "triage");
});

test("client surfaces structured errors", async () => {
  const transport = async (): Promise<Response> =>
    failureResponse("invalid_playbook", "Bad playbook", 400, { issues: [] });
  const client = new PlaybookClient({ transport });
  await assert.rejects(
    () => client.get("triage"),
    (error: unknown) =>
      error instanceof PlaybookClientError &&
      error.code === "invalid_playbook" &&
      error.status === 400,
  );

  const invalidEnvelope = new PlaybookClient({
    transport: async () => new Response(JSON.stringify({ nope: true })),
  });
  await assert.rejects(() => invalidEnvelope.health(), /not an envelope/);

  const noTransport = new PlaybookClient();
  await assert.rejects(() => noTransport.health(), /No transport configured/);
});

test("run record decoders reject malformed statuses and default missing fields", () => {
  assert.throws(
    () =>
      runRecordFromWire({
        sequence: 1,
        run_id: "run-000001",
        playbook_id: "triage",
        status: "weird",
      }),
    PlaybookModelError,
  );
  const record = runRecordFromWire({});
  assert.equal(record.runId, "");
  assert.equal(record.status, RunStatus.RUNNING);
  assert.equal(record.sequence, 1);
  assert.deepEqual(Object.keys(record.variables), []);
  assert.equal(record.trace, null);
});

test("method list covers client verbs", () => {
  assert.deepEqual(Object.values(Method), ["GET", "POST", "PUT", "DELETE"]);
});
