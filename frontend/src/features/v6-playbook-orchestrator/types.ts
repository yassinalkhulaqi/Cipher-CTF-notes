/**
 * Shared contracts for the v6 playbook orchestrator feature.
 *
 * The TypeScript model mirrors the Python package in
 * `src/redscribe/v6/playbooks`: a playbook is a DAG of data-only steps, a
 * trace records the simulated outcome of every step, and runs are numbered by
 * a monotonic sequence. Nothing reads the clock or generates random ids, so
 * checksums, layouts and traces are reproducible.
 */

export const StepStatus = {
  PENDING: "pending",
  RUNNING: "running",
  OK: "ok",
  SKIPPED: "skipped",
  FAILED: "failed",
} as const;
export type StepStatus = (typeof StepStatus)[keyof typeof StepStatus];

export const RunStatus = {
  RUNNING: "running",
  SUCCEEDED: "succeeded",
  PARTIAL: "partial",
  FAILED: "failed",
} as const;
export type RunStatus = (typeof RunStatus)[keyof typeof RunStatus];

export const FailureMode = {
  STOP: "stop",
  CONTINUE: "continue",
  RETRY: "retry",
} as const;
export type FailureMode = (typeof FailureMode)[keyof typeof FailureMode];

export const VariableScope = {
  DEFAULT: "default",
  PLAYBOOK: "playbook",
  RUN: "run",
  STEP: "step",
} as const;
export type VariableScope = (typeof VariableScope)[keyof typeof VariableScope];

export const InputSource = {
  VARIABLE: "variable",
  OUTPUT: "output",
  LITERAL: "literal",
} as const;
export type InputSource = (typeof InputSource)[keyof typeof InputSource];

export const WorkbenchTab = {
  GRAPH: "graph",
  TRACE: "trace",
  HISTORY: "history",
} as const;
export type WorkbenchTab = (typeof WorkbenchTab)[keyof typeof WorkbenchTab];

export type JsonValue =
  | string
  | number
  | boolean
  | null
  | readonly JsonValue[]
  | { readonly [key: string]: JsonValue };

export const STEP_STATUSES: readonly StepStatus[] = Object.values(StepStatus);
export const RUN_STATUSES: readonly RunStatus[] = Object.values(RunStatus);
export const FAILURE_MODES: readonly FailureMode[] = Object.values(FailureMode);
export const VARIABLE_SCOPES: readonly VariableScope[] =
  Object.values(VariableScope);
export const INPUT_SOURCES: readonly InputSource[] = Object.values(InputSource);
export const WORKBENCH_TABS: readonly WorkbenchTab[] =
  Object.values(WorkbenchTab);

export const API_VERSION = "6.0";
export const PLAYBOOK_SCHEMA_VERSION = "1.0";
export const MAX_STEPS = 500;
export const MAX_INPUTS = 32;
export const MAX_OUTPUTS = 32;
export const MAX_DEPENDENCIES = 64;
export const MAX_VARIABLES = 128;
export const MAX_TITLE_LENGTH = 200;
export const MAX_EXPRESSION_LENGTH = 512;
export const MAX_TEMPLATE_LENGTH = 2048;
export const DEFAULT_LIMIT = 50;
export const MAX_LIMIT = 1000;
export const DEFAULT_NODE_WIDTH = 180;
export const DEFAULT_NODE_HEIGHT = 48;

const ID_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;
const NAME_PATTERN = /^[A-Za-z_][A-Za-z0-9_-]*$/;
const ACTION_PATTERN = /^[a-z][a-z0-9_]*$/;
const OUTPUT_REF_PATTERN =
  /^([A-Za-z0-9][A-Za-z0-9._-]*)[.:]([A-Za-z_][A-Za-z0-9_-]*)$/;

const SCOPE_RANK: Record<VariableScope, number> = {
  [VariableScope.DEFAULT]: 0,
  [VariableScope.PLAYBOOK]: 1,
  [VariableScope.RUN]: 2,
  [VariableScope.STEP]: 3,
};

const STATUS_RANK: Record<StepStatus, number> = {
  [StepStatus.PENDING]: 0,
  [StepStatus.RUNNING]: 1,
  [StepStatus.SKIPPED]: 2,
  [StepStatus.OK]: 3,
  [StepStatus.FAILED]: 4,
};

const STATUS_LABELS: Record<StepStatus, string> = {
  [StepStatus.PENDING]: "Pending",
  [StepStatus.RUNNING]: "Running",
  [StepStatus.OK]: "Completed",
  [StepStatus.SKIPPED]: "Skipped",
  [StepStatus.FAILED]: "Failed",
};

const STATUS_GLYPHS: Record<StepStatus, string> = {
  [StepStatus.PENDING]: "○",
  [StepStatus.RUNNING]: "◐",
  [StepStatus.OK]: "✓",
  [StepStatus.SKIPPED]: "⊘",
  [StepStatus.FAILED]: "✕",
};

const RUN_LABELS: Record<RunStatus, string> = {
  [RunStatus.RUNNING]: "Running",
  [RunStatus.SUCCEEDED]: "Succeeded",
  [RunStatus.PARTIAL]: "Partial",
  [RunStatus.FAILED]: "Failed",
};

export class PlaybookModelError extends Error {
  readonly path: string;

  constructor(message: string, path = "") {
    super(message);
    this.name = "PlaybookModelError";
    this.path = path;
  }
}

export function isStepStatus(value: unknown): value is StepStatus {
  return (
    typeof value === "string" &&
    (STEP_STATUSES as readonly string[]).includes(value)
  );
}

export function parseStepStatus(value: unknown): StepStatus {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isStepStatus(normalized)) {
    throw new PlaybookModelError(`Unknown step status: ${String(value)}`);
  }
  return normalized;
}

export function isRunStatus(value: unknown): value is RunStatus {
  return (
    typeof value === "string" &&
    (RUN_STATUSES as readonly string[]).includes(value)
  );
}

export function parseRunStatus(value: unknown): RunStatus {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isRunStatus(normalized)) {
    throw new PlaybookModelError(`Unknown run status: ${String(value)}`);
  }
  return normalized;
}

export function isFailureMode(value: unknown): value is FailureMode {
  return (
    typeof value === "string" &&
    (FAILURE_MODES as readonly string[]).includes(value)
  );
}

export function parseFailureMode(value: unknown): FailureMode {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isFailureMode(normalized)) {
    throw new PlaybookModelError(`Unknown failure mode: ${String(value)}`);
  }
  return normalized;
}

export function isVariableScope(value: unknown): value is VariableScope {
  return (
    typeof value === "string" &&
    (VARIABLE_SCOPES as readonly string[]).includes(value)
  );
}

export function parseVariableScope(value: unknown): VariableScope {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isVariableScope(normalized)) {
    throw new PlaybookModelError(`Unknown variable scope: ${String(value)}`);
  }
  return normalized;
}

export function isInputSource(value: unknown): value is InputSource {
  return (
    typeof value === "string" &&
    (INPUT_SOURCES as readonly string[]).includes(value)
  );
}

export function parseInputSource(value: unknown): InputSource {
  const normalized =
    typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!isInputSource(normalized)) {
    throw new PlaybookModelError(`Unknown input source: ${String(value)}`);
  }
  return normalized;
}

export function isWorkbenchTab(value: unknown): value is WorkbenchTab {
  return (
    typeof value === "string" &&
    (WORKBENCH_TABS as readonly string[]).includes(value)
  );
}

export function scopeRank(scope: VariableScope): number {
  return SCOPE_RANK[scope];
}

export function scopeDominates(
  candidate: VariableScope,
  minimum: VariableScope,
): boolean {
  return scopeRank(candidate) >= scopeRank(minimum);
}

export function statusRank(status: StepStatus): number {
  return STATUS_RANK[status];
}

export function statusLabel(status: StepStatus): string {
  return STATUS_LABELS[status];
}

export function statusGlyph(status: StepStatus): string {
  return STATUS_GLYPHS[status];
}

export function runStatusLabel(status: RunStatus): string {
  return RUN_LABELS[status];
}

const FAILURE_LABELS: Record<FailureMode, string> = {
  [FailureMode.STOP]: "Stop on failure",
  [FailureMode.CONTINUE]: "Continue on failure",
  [FailureMode.RETRY]: "Retry on failure",
};

export function failureModeLabel(mode: FailureMode): string {
  return FAILURE_LABELS[mode];
}

export type StatusTone =
  | "neutral"
  | "active"
  | "success"
  | "warning"
  | "danger";

export function statusTone(status: StepStatus): StatusTone {
  switch (status) {
    case StepStatus.RUNNING:
      return "active";
    case StepStatus.OK:
      return "success";
    case StepStatus.SKIPPED:
      return "warning";
    case StepStatus.FAILED:
      return "danger";
    default:
      return "neutral";
  }
}

export function isTerminalStatus(status: StepStatus): boolean {
  return (
    status === StepStatus.OK ||
    status === StepStatus.SKIPPED ||
    status === StepStatus.FAILED
  );
}

export function isFailureStatus(status: StepStatus): boolean {
  return status === StepStatus.FAILED;
}

export function validateIdentifier(raw: unknown, label = "id"): string {
  if (typeof raw !== "string" || raw.trim().length === 0) {
    throw new PlaybookModelError(`${label} must be a non-empty string`);
  }
  const trimmed = raw.trim();
  if (!ID_PATTERN.test(trimmed)) {
    throw new PlaybookModelError(
      `${label} contains unsupported characters: ${raw}`,
    );
  }
  return trimmed;
}

export function validateName(raw: unknown, label = "name"): string {
  if (typeof raw !== "string" || !NAME_PATTERN.test(raw)) {
    throw new PlaybookModelError(
      `${label} is not a valid identifier: ${String(raw)}`,
    );
  }
  return raw;
}

export function normalizeActionKind(raw: string): string {
  const normalized = raw
    .trim()
    .toLowerCase()
    .replace(/[\s-]+/g, "_")
    .replace(/_+/g, "_")
    .replace(/^_+|_+$/g, "");
  if (!ACTION_PATTERN.test(normalized)) {
    throw new PlaybookModelError(`Invalid action kind: ${raw}`);
  }
  return normalized;
}

export function parseOutputRef(raw: string): {
  stepId: string;
  output: string;
} {
  const match = OUTPUT_REF_PATTERN.exec(raw.trim());
  if (match === null) {
    throw new PlaybookModelError(
      `Output reference must be 'step.output': ${raw}`,
    );
  }
  return { stepId: match[1], output: match[2] };
}

export function formatOutputRef(stepId: string, output: string): string {
  return `${validateIdentifier(stepId, "step id")}.${validateName(output, "output")}`;
}

export interface ValidationIssue {
  readonly code: string;
  readonly message: string;
  readonly path: string;
}

export function validationIssue(
  code: string,
  message: string,
  path = "",
): ValidationIssue {
  if (code.trim().length === 0 || message.trim().length === 0) {
    throw new PlaybookModelError(
      "Validation issue code and message cannot be blank",
    );
  }
  return { code, message, path };
}

export function formatIssue(issue: ValidationIssue): string {
  return issue.path
    ? `${issue.path}: ${issue.code} (${issue.message})`
    : `${issue.code}: ${issue.message}`;
}

export function firstIssue(
  issues: readonly ValidationIssue[],
): ValidationIssue | null {
  return issues.length === 0 ? null : issues[0];
}

export interface ActionDescriptor {
  readonly kind: string;
  readonly target: string;
  readonly params: Readonly<Record<string, JsonValue>>;
}

export interface InputBinding {
  readonly name: string;
  readonly source: InputSource;
  readonly ref: string;
  readonly required: boolean;
  readonly defaultValue: JsonValue;
}

export interface Variable {
  readonly name: string;
  readonly value: JsonValue;
  readonly scope: VariableScope;
}

export interface FailurePolicy {
  readonly mode: FailureMode;
  readonly maxAttempts: number;
}

export interface StepSpec {
  readonly id: string;
  readonly title: string;
  readonly action: ActionDescriptor;
  readonly inputs: readonly InputBinding[];
  readonly outputs: readonly string[];
  readonly dependsOn: readonly string[];
  readonly when: string;
  readonly variables: readonly Variable[];
  readonly failAttempts: number;
}

export interface Playbook {
  readonly id: string;
  readonly title: string;
  readonly description: string;
  readonly steps: readonly StepSpec[];
  readonly variables: readonly Variable[];
  readonly policy: FailurePolicy;
  readonly tags: readonly string[];
  readonly version: number;
}

export interface ResolvedInput {
  readonly name: string;
  readonly source: InputSource;
  readonly ref: string;
  readonly value: JsonValue;
  readonly resolved: boolean;
  readonly note: string;
}

export interface StepTrace {
  readonly stepId: string;
  readonly status: StepStatus;
  readonly attempts: number;
  readonly resolvedInputs: readonly ResolvedInput[];
  readonly outputs: Readonly<Record<string, JsonValue>>;
  readonly ticks: number;
  readonly message: string;
}

export interface ExecutionTrace {
  readonly runId: string;
  readonly playbookId: string;
  readonly status: RunStatus;
  readonly order: readonly string[];
  readonly levels: readonly (readonly string[])[];
  readonly steps: readonly StepTrace[];
  readonly ticks: number;
}

export interface RunRecord {
  readonly sequence: number;
  readonly runId: string;
  readonly playbookId: string;
  readonly status: RunStatus;
  readonly variables: Readonly<Record<string, JsonValue>>;
  readonly trace: ExecutionTrace | null;
}

export interface Schedule {
  readonly id: string;
  readonly playbookId: string;
  readonly intervalTicks: number;
  readonly enabled: boolean;
  readonly nextTick: number;
}

export interface ExecutionPlan {
  readonly playbookId: string;
  readonly order: readonly string[];
  readonly levels: readonly (readonly string[])[];
  readonly edges: readonly (readonly [string, string])[];
  readonly estimatedTicks: number;
}

export function makeAction(
  overrides: Partial<ActionDescriptor> & { kind: string },
): ActionDescriptor {
  const params: Record<string, JsonValue> = {};
  for (const key of Object.keys(overrides.params ?? {}).sort()) {
    if (!NAME_PATTERN.test(key)) {
      throw new PlaybookModelError(`Invalid action param name: ${key}`);
    }
    params[key] = (overrides.params ?? {})[key];
  }
  return {
    kind: normalizeActionKind(overrides.kind),
    target: (overrides.target ?? "").trim(),
    params,
  };
}

export function makeInput(
  overrides: Partial<InputBinding> & { name: string },
): InputBinding {
  const source = parseInputSource(overrides.source ?? InputSource.VARIABLE);
  const ref = (overrides.ref ?? "").trim();
  if (source === InputSource.OUTPUT && ref.length > 0) parseOutputRef(ref);
  if (source === InputSource.VARIABLE && ref.length > 0) validateName(ref);
  if (source === InputSource.LITERAL && ref.length > 0) {
    throw new PlaybookModelError(
      "Literal inputs carry their value in defaultValue",
    );
  }
  return {
    name: validateName(overrides.name, "input name"),
    source,
    ref,
    required: overrides.required ?? true,
    defaultValue: overrides.defaultValue ?? null,
  };
}

export function makeStep(
  overrides: Partial<StepSpec> & { id: string },
): StepSpec {
  const inputs = (overrides.inputs ?? []).map((entry) => makeInput(entry));
  const names = new Set(inputs.map((entry) => entry.name));
  if (names.size !== inputs.length) {
    throw new PlaybookModelError(
      `Step ${overrides.id} has duplicate input names`,
    );
  }
  const outputs = [
    ...new Set(
      (overrides.outputs ?? []).map((name) => validateName(name, "output")),
    ),
  ];
  if (outputs.length !== (overrides.outputs ?? []).length) {
    throw new PlaybookModelError(
      `Step ${overrides.id} has duplicate output names`,
    );
  }
  const dependsOn = [
    ...new Set(
      (overrides.dependsOn ?? []).map((dep) =>
        validateIdentifier(dep, "dependency"),
      ),
    ),
  ];
  if (dependsOn.length !== (overrides.dependsOn ?? []).length) {
    throw new PlaybookModelError(
      `Step ${overrides.id} has duplicate dependencies`,
    );
  }
  if (dependsOn.length > MAX_DEPENDENCIES) {
    throw new PlaybookModelError(
      `Step ${overrides.id} declares too many dependencies`,
    );
  }
  const failAttempts = overrides.failAttempts ?? 0;
  if (
    !Number.isInteger(failAttempts) ||
    failAttempts < 0 ||
    failAttempts > 10
  ) {
    throw new PlaybookModelError(
      "failAttempts must be an integer between 0 and 10",
    );
  }
  const title = (overrides.title ?? `Step ${overrides.id}`).trim();
  if (title.length === 0 || title.length > MAX_TITLE_LENGTH) {
    throw new PlaybookModelError("Step title must be 1-200 characters");
  }
  return {
    id: validateIdentifier(overrides.id, "step id"),
    title,
    action: overrides.action ?? makeAction({ kind: "collect" }),
    inputs,
    outputs,
    dependsOn,
    when: (overrides.when ?? "").trim(),
    variables: (overrides.variables ?? []).map((entry) => makeVariable(entry)),
    failAttempts,
  };
}

export function makeVariable(
  overrides: Partial<Variable> & { name: string },
): Variable {
  return {
    name: validateName(overrides.name, "variable name"),
    value: overrides.value ?? null,
    scope: parseVariableScope(overrides.scope ?? VariableScope.PLAYBOOK),
  };
}

export function makePolicy(
  overrides: Partial<FailurePolicy> = {},
): FailurePolicy {
  const maxAttempts = overrides.maxAttempts ?? 1;
  if (!Number.isInteger(maxAttempts) || maxAttempts < 1 || maxAttempts > 10) {
    throw new PlaybookModelError(
      "maxAttempts must be an integer between 1 and 10",
    );
  }
  return {
    mode: parseFailureMode(overrides.mode ?? FailureMode.STOP),
    maxAttempts,
  };
}

export function makePlaybook(
  overrides: Partial<Playbook> & { id: string },
): Playbook {
  const steps = (overrides.steps ?? []).map((entry) => makeStep(entry));
  if (steps.length > MAX_STEPS) {
    throw new PlaybookModelError(
      `Playbooks support at most ${MAX_STEPS} steps`,
    );
  }
  const variables = (overrides.variables ?? []).map((entry) =>
    makeVariable(entry),
  );
  if (variables.length > MAX_VARIABLES) {
    throw new PlaybookModelError(
      `Playbooks support at most ${MAX_VARIABLES} variables`,
    );
  }
  const seen = new Set<string>();
  for (const variable of variables) {
    const key = `${variable.name}@${variable.scope}`;
    if (seen.has(key)) {
      throw new PlaybookModelError(`Duplicate variable binding: ${key}`);
    }
    seen.add(key);
  }
  const title = (overrides.title ?? "Untitled playbook").trim();
  if (title.length === 0 || title.length > MAX_TITLE_LENGTH) {
    throw new PlaybookModelError("Playbook title must be 1-200 characters");
  }
  const version = overrides.version ?? 1;
  if (!Number.isInteger(version) || version < 1) {
    throw new PlaybookModelError("Playbook version must be a positive integer");
  }
  return {
    id: validateIdentifier(overrides.id, "playbook id"),
    title,
    description: (overrides.description ?? "").trim(),
    steps,
    variables,
    policy: makePolicy(overrides.policy),
    tags: [
      ...new Set(
        (overrides.tags ?? [])
          .map((tag) => tag.trim().toLowerCase())
          .filter(Boolean),
      ),
    ],
    version,
  };
}

export function stepById(playbook: Playbook, stepId: string): StepSpec | null {
  return playbook.steps.find((step) => step.id === stepId) ?? null;
}

export function stepIds(playbook: Playbook): string[] {
  return playbook.steps.map((step) => step.id);
}

export function variableNames(playbook: Playbook): string[] {
  return [
    ...new Set([
      ...playbook.variables.map((entry) => entry.name),
      ...playbook.steps.flatMap((step) =>
        step.variables.map((entry) => entry.name),
      ),
    ]),
  ].sort();
}

/** Merge variable bindings, letting the strongest scope win. */
export function resolveVariables(
  entries: readonly Variable[],
): Map<string, { value: JsonValue; scope: VariableScope }> {
  const resolved = new Map<
    string,
    { value: JsonValue; scope: VariableScope }
  >();
  const ordered = entries
    .map((entry, index) => ({ entry, index }))
    .sort(
      (left, right) =>
        scopeRank(left.entry.scope) - scopeRank(right.entry.scope) ||
        left.index - right.index,
    );
  for (const { entry } of ordered) {
    resolved.set(entry.name, { value: entry.value, scope: entry.scope });
  }
  return resolved;
}

export function withStep(playbook: Playbook, step: StepSpec): Playbook {
  const exists = playbook.steps.some((entry) => entry.id === step.id);
  return makePlaybook({
    ...playbook,
    steps: exists
      ? playbook.steps.map((entry) => (entry.id === step.id ? step : entry))
      : [...playbook.steps, step],
  });
}

export function withoutStep(playbook: Playbook, stepId: string): Playbook {
  return makePlaybook({
    ...playbook,
    steps: playbook.steps.filter((entry) => entry.id !== stepId),
  });
}

export function actionLabel(action: ActionDescriptor): string {
  return action.target ? `${action.kind} → ${action.target}` : action.kind;
}

export function inputLabel(input: InputBinding): string {
  if (input.source === InputSource.OUTPUT)
    return `${input.name} ← ${input.ref}`;
  if (input.source === InputSource.VARIABLE)
    return `${input.name} ← $${input.ref}`;
  return `${input.name} = ${renderJsonScalar(input.defaultValue)}`;
}

export function renderJsonScalar(value: JsonValue): string {
  if (value === null) return "null";
  if (typeof value === "boolean") return value ? "true" : "false";
  if (typeof value === "string") return value;
  if (typeof value === "number") return String(value);
  return canonicalJson(value);
}

export function canonicalJson(value: unknown): string {
  return JSON.stringify(jsonNormalize(value));
}

export function jsonNormalize(value: unknown): JsonValue {
  if (
    value === null ||
    typeof value === "boolean" ||
    typeof value === "string"
  ) {
    return value;
  }
  if (typeof value === "number") {
    return Number.isFinite(value) ? value : null;
  }
  if (Array.isArray(value)) {
    return value.map((entry) => jsonNormalize(entry));
  }
  if (typeof value === "object") {
    const result: { [key: string]: JsonValue } = {};
    for (const key of Object.keys(value as Record<string, unknown>).sort()) {
      result[key] = jsonNormalize((value as Record<string, unknown>)[key]);
    }
    return result;
  }
  return String(value);
}

export function stableChecksum(value: unknown): string {
  const text = canonicalJson(value);
  let hash = 2166136261;
  for (let index = 0; index < text.length; index += 1) {
    hash ^= text.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return (hash >>> 0).toString(16).padStart(8, "0");
}

export function playbookChecksum(playbook: Playbook): string {
  return stableChecksum(playbookToWire(playbook));
}

export function truncate(value: string, length: number): string {
  if (length < 1) return "";
  return value.length <= length ? value : `${value.slice(0, length - 1)}…`;
}

export function clampLimit(limit: number): number {
  if (!Number.isFinite(limit)) return DEFAULT_LIMIT;
  return Math.min(MAX_LIMIT, Math.max(1, Math.round(limit)));
}

export function uniqueStrings(values: readonly string[]): string[] {
  return [...new Set(values)];
}

export function countByStatus(
  statuses: readonly StepStatus[],
): Record<StepStatus, number> {
  const counts = Object.fromEntries(
    STEP_STATUSES.map((status) => [status, 0]),
  ) as Record<StepStatus, number>;
  for (const status of statuses) counts[status] += 1;
  return counts;
}

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null
    ? (value as Record<string, unknown>)
    : {};
}

function asString(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

function asNumber(value: unknown, fallback = 0): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function asJson(value: unknown): JsonValue {
  return jsonNormalize(value);
}

export function actionToWire(
  action: ActionDescriptor,
): Record<string, unknown> {
  return {
    kind: action.kind,
    target: action.target,
    params: { ...action.params },
  };
}

export function actionFromWire(raw: unknown): ActionDescriptor {
  const record = asRecord(raw);
  return makeAction({
    kind: asString(record.kind, "collect"),
    target: asString(record.target),
    params: asJson(asRecord(record.params)) as Record<string, JsonValue>,
  });
}

export function inputToWire(input: InputBinding): Record<string, unknown> {
  return {
    name: input.name,
    source: input.source,
    ref: input.ref,
    required: input.required,
    default: input.defaultValue,
  };
}

export function inputFromWire(raw: unknown): InputBinding {
  const record = asRecord(raw);
  return makeInput({
    name: asString(record.name),
    source: parseInputSource(record.source ?? InputSource.VARIABLE),
    ref: asString(record.ref),
    required: record.required !== false,
    defaultValue: asJson(record.default),
  });
}

export function variableToWire(variable: Variable): Record<string, unknown> {
  return { name: variable.name, value: variable.value, scope: variable.scope };
}

export function variableFromWire(raw: unknown): Variable {
  const record = asRecord(raw);
  return makeVariable({
    name: asString(record.name),
    value: asJson(record.value),
    scope: parseVariableScope(record.scope ?? VariableScope.PLAYBOOK),
  });
}

export function stepToWire(step: StepSpec): Record<string, unknown> {
  return {
    id: step.id,
    title: step.title,
    action: actionToWire(step.action),
    inputs: step.inputs.map(inputToWire),
    outputs: [...step.outputs],
    depends_on: [...step.dependsOn],
    when: step.when,
    variables: step.variables.map(variableToWire),
    fail_attempts: step.failAttempts,
  };
}

export function stepFromWire(raw: unknown): StepSpec {
  const record = asRecord(raw);
  return makeStep({
    id: asString(record.id),
    title: asString(record.title),
    action: actionFromWire(record.action),
    inputs: asArray(record.inputs).map(inputFromWire),
    outputs: asArray(record.outputs).map((entry) => String(entry)),
    dependsOn: asArray(record.depends_on).map((entry) => String(entry)),
    when: asString(record.when),
    variables: asArray(record.variables).map(variableFromWire),
    failAttempts: asNumber(record.fail_attempts, 0),
  });
}

export function policyToWire(policy: FailurePolicy): Record<string, unknown> {
  return { mode: policy.mode, max_attempts: policy.maxAttempts };
}

export function policyFromWire(raw: unknown): FailurePolicy {
  const record = asRecord(raw);
  return makePolicy({
    mode: parseFailureMode(record.mode ?? FailureMode.STOP),
    maxAttempts: asNumber(record.max_attempts, 1),
  });
}

export function playbookToWire(playbook: Playbook): Record<string, unknown> {
  return {
    id: playbook.id,
    title: playbook.title,
    description: playbook.description,
    steps: playbook.steps.map(stepToWire),
    variables: playbook.variables.map(variableToWire),
    policy: policyToWire(playbook.policy),
    tags: [...playbook.tags],
    version: playbook.version,
  };
}

export function playbookFromWire(raw: unknown): Playbook {
  const record = asRecord(raw);
  return makePlaybook({
    id: asString(record.id),
    title: asString(record.title),
    description: asString(record.description),
    steps: asArray(record.steps).map(stepFromWire),
    variables: asArray(record.variables).map(variableFromWire),
    policy: policyFromWire(record.policy),
    tags: asArray(record.tags).map((entry) => String(entry)),
    version: asNumber(record.version, 1),
  });
}

export function resolvedInputFromWire(raw: unknown): ResolvedInput {
  const record = asRecord(raw);
  return {
    name: asString(record.name),
    source: parseInputSource(record.source ?? InputSource.VARIABLE),
    ref: asString(record.ref),
    value: asJson(record.value),
    resolved: record.resolved !== false,
    note: asString(record.note),
  };
}

export function stepTraceFromWire(raw: unknown): StepTrace {
  const record = asRecord(raw);
  const outputs: Record<string, JsonValue> = {};
  for (const [key, value] of Object.entries(asRecord(record.outputs))) {
    outputs[key] = asJson(value);
  }
  return {
    stepId: asString(record.step_id),
    status: parseStepStatus(record.status ?? StepStatus.PENDING),
    attempts: asNumber(record.attempts, 0),
    resolvedInputs: asArray(record.resolved_inputs).map(resolvedInputFromWire),
    outputs,
    ticks: asNumber(record.ticks, 0),
    message: asString(record.message),
  };
}

export function executionTraceFromWire(raw: unknown): ExecutionTrace {
  const record = asRecord(raw);
  return {
    runId: asString(record.run_id),
    playbookId: asString(record.playbook_id),
    status: parseRunStatus(record.status ?? RunStatus.RUNNING),
    order: asArray(record.order).map((entry) => String(entry)),
    levels: asArray(record.levels).map((level) =>
      asArray(level).map((entry) => String(entry)),
    ),
    steps: asArray(record.steps).map(stepTraceFromWire),
    ticks: asNumber(record.ticks, 0),
  };
}

export function resolvedInputToWire(
  input: ResolvedInput,
): Record<string, unknown> {
  return {
    name: input.name,
    source: input.source,
    ref: input.ref,
    value: input.value,
    resolved: input.resolved,
    note: input.note,
  };
}

export function stepTraceToWire(step: StepTrace): Record<string, unknown> {
  return {
    step_id: step.stepId,
    status: step.status,
    attempts: step.attempts,
    resolved_inputs: step.resolvedInputs.map(resolvedInputToWire),
    outputs: { ...step.outputs },
    ticks: step.ticks,
    message: step.message,
  };
}

export function executionTraceToWire(
  trace: ExecutionTrace,
): Record<string, unknown> {
  return {
    run_id: trace.runId,
    playbook_id: trace.playbookId,
    status: trace.status,
    order: [...trace.order],
    levels: trace.levels.map((level) => [...level]),
    steps: trace.steps.map(stepTraceToWire),
    ticks: trace.ticks,
  };
}

export function runRecordToWire(record: RunRecord): Record<string, unknown> {
  return {
    sequence: record.sequence,
    run_id: record.runId,
    playbook_id: record.playbookId,
    status: record.status,
    variables: { ...record.variables },
    trace: record.trace === null ? null : executionTraceToWire(record.trace),
  };
}

export function runRecordFromWire(raw: unknown): RunRecord {
  const record = asRecord(raw);
  const variables: Record<string, JsonValue> = {};
  for (const [key, value] of Object.entries(asRecord(record.variables))) {
    variables[key] = asJson(value);
  }
  return {
    sequence: asNumber(record.sequence, 1),
    runId: asString(record.run_id),
    playbookId: asString(record.playbook_id),
    status: parseRunStatus(record.status ?? RunStatus.RUNNING),
    variables,
    trace:
      record.trace === null || record.trace === undefined
        ? null
        : executionTraceFromWire(record.trace),
  };
}

export function scheduleFromWire(raw: unknown): Schedule {
  const record = asRecord(raw);
  return {
    id: asString(record.id),
    playbookId: asString(record.playbook_id),
    intervalTicks: asNumber(record.interval_ticks, 1),
    enabled: record.enabled !== false,
    nextTick: asNumber(record.next_tick, 0),
  };
}

export function executionPlanFromWire(raw: unknown): ExecutionPlan {
  const record = asRecord(raw);
  return {
    playbookId: asString(record.playbook_id),
    order: asArray(record.order).map((entry) => String(entry)),
    levels: asArray(record.levels).map((level) =>
      asArray(level).map((entry) => String(entry)),
    ),
    edges: asArray(record.edges).map((edge) => {
      const pair = asArray(edge);
      return [String(pair[0] ?? ""), String(pair[1] ?? "")] as const;
    }),
    estimatedTicks: asNumber(record.estimated_ticks, 0),
  };
}

export function issueFromWire(raw: unknown): ValidationIssue {
  const record = asRecord(raw);
  return {
    code: asString(record.code, "unknown"),
    message: asString(record.message, "Invalid value"),
    path: asString(record.path),
  };
}
