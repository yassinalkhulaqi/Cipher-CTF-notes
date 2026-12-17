import {
  COMPLETION_RULES,
  CompletionRule,
  MAX_BODY_LENGTH,
  MAX_STEPS,
  MAX_TITLE_LENGTH,
  PLACEMENTS,
  Placement,
  TourStatus,
  parseMember,
  ratio,
  requireInt,
  requireKey,
  requireText,
  type ValidationIssue,
  validationIssue,
} from "./types";

export interface TourStep {
  id: string;
  anchor: string;
  title: string;
  body: string;
  placement: Placement;
  completion: CompletionRule;
  optional: boolean;
}

export interface Tour {
  id: string;
  title: string;
  description: string;
  version: number;
  steps: readonly TourStep[];
}

export interface TourProgress {
  tourId: string;
  completed: readonly string[];
  skipped: boolean;
  lastStep: string;
}

export interface TourSummary {
  id: string;
  title: string;
  stepCount: number;
  status: TourStatus;
  progress: number;
}

export interface TourStepInput {
  id: string;
  anchor: string;
  title: string;
  body: string;
  placement?: Placement | string;
  completion?: CompletionRule | string;
  optional?: boolean;
}

export interface TourInput {
  id: string;
  title: string;
  steps: readonly TourStepInput[];
  description?: string;
  version?: number;
}

export const MAX_ANCHOR_LENGTH = 120;

export function requireAnchor(value: unknown): string {
  const anchor = requireText(value, "step anchor", MAX_ANCHOR_LENGTH);
  if (/\s/.test(anchor)) {
    throw new Error("step anchor cannot contain whitespace");
  }
  return anchor;
}

export function makeTourStep(input: TourStepInput): TourStep {
  return {
    id: requireKey(input.id, "step id"),
    anchor: requireAnchor(input.anchor),
    title: requireText(input.title, "step title", MAX_TITLE_LENGTH),
    body: requireText(input.body, "step body", MAX_BODY_LENGTH),
    placement: parseMember(
      PLACEMENTS,
      input.placement ?? Placement.AUTO,
      "placement",
    ),
    completion: parseMember(
      COMPLETION_RULES,
      input.completion ?? CompletionRule.ACKNOWLEDGE,
      "completion rule",
    ),
    optional: input.optional ?? false,
  };
}

export function stepFromWire(raw: Record<string, unknown>): TourStep {
  return makeTourStep({
    id: String(raw.id ?? ""),
    anchor: String(raw.anchor ?? ""),
    title: String(raw.title ?? ""),
    body: String(raw.body ?? ""),
    placement: String(raw.placement ?? Placement.AUTO),
    completion: String(raw.completion ?? CompletionRule.ACKNOWLEDGE),
    optional: Boolean(raw.optional ?? false),
  });
}

export function stepToWire(step: TourStep): Record<string, unknown> {
  return {
    id: step.id,
    anchor: step.anchor,
    title: step.title,
    body: step.body,
    placement: step.placement,
    completion: step.completion,
    optional: step.optional,
  };
}

export function stepRequiresInteraction(step: TourStep): boolean {
  return step.completion === CompletionRule.INTERACT;
}

export function withPlacement(
  step: TourStep,
  placement: Placement | string,
): TourStep {
  return {
    ...step,
    placement: parseMember(PLACEMENTS, placement, "placement"),
  };
}

export function makeTour(input: TourInput): Tour {
  const description =
    input.description === undefined || input.description.length === 0
      ? ""
      : requireText(input.description, "tour description", MAX_BODY_LENGTH);
  const steps = input.steps.map((step) => makeTourStep(step));
  if (steps.length === 0) throw new Error("A tour needs at least one step");
  if (steps.length > MAX_STEPS) {
    throw new Error(`A tour supports at most ${MAX_STEPS} steps`);
  }
  const ids = steps.map((step) => step.id);
  if (new Set(ids).size !== ids.length) {
    throw new Error("Tour step ids must be unique");
  }
  const anchors = steps.map((step) => step.anchor);
  if (new Set(anchors).size !== anchors.length) {
    throw new Error("Tour step anchors must be unique");
  }
  return {
    id: requireKey(input.id, "tour id"),
    title: requireText(input.title, "tour title", MAX_TITLE_LENGTH),
    description,
    version: requireInt(input.version ?? 1, "tour version", 1),
    steps,
  };
}

export function tourFromWire(raw: Record<string, unknown>): Tour {
  const rawSteps = raw.steps;
  if (!Array.isArray(rawSteps))
    throw new Error("Tour steps must be a sequence");
  return makeTour({
    id: String(raw.id ?? ""),
    title: String(raw.title ?? ""),
    description: String(raw.description ?? ""),
    version: Number(raw.version ?? 1),
    steps: rawSteps
      .filter(
        (step): step is Record<string, unknown> =>
          typeof step === "object" && step !== null,
      )
      .map((step) => ({
        id: String(step.id ?? ""),
        anchor: String(step.anchor ?? ""),
        title: String(step.title ?? ""),
        body: String(step.body ?? ""),
        placement: String(step.placement ?? Placement.AUTO),
        completion: String(step.completion ?? CompletionRule.ACKNOWLEDGE),
        optional: Boolean(step.optional ?? false),
      })),
  });
}

export function tourToWire(tour: Tour): Record<string, unknown> {
  return {
    id: tour.id,
    title: tour.title,
    description: tour.description,
    version: tour.version,
    steps: tour.steps.map(stepToWire),
  };
}

export function stepCount(tour: Tour): number {
  return tour.steps.length;
}

export function requiredSteps(tour: Tour): TourStep[] {
  return tour.steps.filter((step) => !step.optional);
}

export function findStep(tour: Tour, stepId: string): TourStep | null {
  return tour.steps.find((step) => step.id === stepId) ?? null;
}

export function requireStep(tour: Tour, stepId: string): TourStep {
  const step = findStep(tour, stepId);
  if (step === null) throw new Error(`Unknown tour step: ${stepId}`);
  return step;
}

export function stepIndex(tour: Tour, stepId: string): number {
  return tour.steps.findIndex((step) => step.id === stepId);
}

export function tourAnchors(tour: Tour): string[] {
  return tour.steps.map((step) => step.anchor);
}

export function withStep(tour: Tour, step: TourStep, position?: number): Tour {
  const steps = [...tour.steps];
  if (position === undefined) steps.push(step);
  else steps.splice(position, 0, step);
  return makeTour({
    id: tour.id,
    title: tour.title,
    description: tour.description,
    version: tour.version,
    steps,
  });
}

export function withoutStep(tour: Tour, stepId: string): Tour {
  const steps = tour.steps.filter((step) => step.id !== stepId);
  if (steps.length === tour.steps.length) {
    throw new Error(`Unknown tour step: ${stepId}`);
  }
  return makeTour({
    id: tour.id,
    title: tour.title,
    description: tour.description,
    version: tour.version,
    steps,
  });
}

export function startProgress(tour: Tour): TourProgress {
  return { tourId: tour.id, completed: [], skipped: false, lastStep: "" };
}

export function makeProgress(input: {
  tourId: string;
  completed?: readonly string[];
  skipped?: boolean;
  lastStep?: string;
}): TourProgress {
  const completed = (input.completed ?? []).map((step) =>
    requireKey(step, "completed step"),
  );
  if (new Set(completed).size !== completed.length) {
    throw new Error("Completed steps must be unique");
  }
  return {
    tourId: requireKey(input.tourId, "progress tour"),
    completed,
    skipped: input.skipped ?? false,
    lastStep:
      input.lastStep === undefined || input.lastStep.length === 0
        ? ""
        : requireKey(input.lastStep, "last step"),
  };
}

export function progressFromWire(raw: Record<string, unknown>): TourProgress {
  const completed = raw.completed;
  if (completed !== undefined && !Array.isArray(completed)) {
    throw new Error("Completed steps must be a sequence");
  }
  return makeProgress({
    tourId: String(raw.tour_id ?? ""),
    completed: Array.isArray(completed)
      ? completed.map((step) => String(step))
      : [],
    skipped: Boolean(raw.skipped ?? false),
    lastStep: String(raw.last_step ?? ""),
  });
}

export function progressToWire(
  progress: TourProgress,
): Record<string, unknown> {
  return {
    tour_id: progress.tourId,
    completed: [...progress.completed],
    skipped: progress.skipped,
    last_step: progress.lastStep,
  };
}

function assertTourMatch(tour: Tour, progress: TourProgress): void {
  if (progress.tourId !== tour.id) {
    throw new Error(
      `Progress for ${progress.tourId} does not match tour ${tour.id}`,
    );
  }
}

export function isTourComplete(tour: Tour, progress: TourProgress): boolean {
  assertTourMatch(tour, progress);
  const done = new Set(progress.completed);
  return requiredSteps(tour).every((step) => done.has(step.id));
}

export function tourStatus(tour: Tour, progress: TourProgress): TourStatus {
  assertTourMatch(tour, progress);
  if (isTourComplete(tour, progress)) return TourStatus.COMPLETED;
  if (progress.skipped) return TourStatus.SKIPPED;
  if (progress.completed.length > 0 || progress.lastStep.length > 0) {
    return TourStatus.IN_PROGRESS;
  }
  return TourStatus.NOT_STARTED;
}

export function progressRatio(tour: Tour, progress: TourProgress): number {
  return ratio(progress.completed.length, tour.steps.length);
}

export function nextStep(tour: Tour, progress: TourProgress): TourStep | null {
  const done = new Set(progress.completed);
  return tour.steps.find((step) => !done.has(step.id)) ?? null;
}

export function completeStep(
  tour: Tour,
  progress: TourProgress,
  stepId: string,
  interacted = false,
): TourProgress {
  const step = requireStep(tour, stepId);
  if (stepRequiresInteraction(step) && !interacted) {
    throw new Error(`Step ${stepId} requires interaction before completion`);
  }
  if (progress.completed.includes(stepId)) return progress;
  return {
    ...progress,
    completed: [...progress.completed, stepId],
    lastStep: stepId,
    skipped: false,
  };
}

export function skipProgress(progress: TourProgress): TourProgress {
  return { ...progress, skipped: true };
}

export function resumeProgress(progress: TourProgress): TourProgress {
  return { ...progress, skipped: false };
}

export function resetProgress(progress: TourProgress): TourProgress {
  return {
    tourId: progress.tourId,
    completed: [],
    skipped: false,
    lastStep: "",
  };
}

export function summarizeTour(
  tour: Tour,
  progress?: TourProgress,
): TourSummary {
  const current = progress ?? startProgress(tour);
  return {
    id: tour.id,
    title: tour.title,
    stepCount: tour.steps.length,
    status: tourStatus(tour, current),
    progress: progressRatio(tour, current),
  };
}

export function validateTour(tour: Tour): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  tour.steps.forEach((step, index) => {
    if (step.body.length > MAX_BODY_LENGTH) {
      issues.push(
        validationIssue(
          "release.tour.body_too_long",
          `Step body exceeds ${MAX_BODY_LENGTH} characters`,
          `steps[${index}]`,
        ),
      );
    }
    if (step.anchor === "#") {
      issues.push(
        validationIssue(
          "release.tour.invalid_anchor",
          "Anchor selector is empty",
          `steps[${index}].anchor`,
        ),
      );
    }
  });
  if (requiredSteps(tour).length === 0) {
    issues.push(
      validationIssue(
        "release.tour.no_required_steps",
        "A tour needs at least one non-optional step",
        "steps",
      ),
    );
  }
  return issues;
}

export const DEFAULT_TOURS: readonly Tour[] = [
  makeTour({
    id: "first-run",
    title: "Welcome to RedScribe",
    description: "A short tour of the notebook, vault and command palette.",
    steps: [
      {
        id: "welcome",
        anchor: "#v6-shell",
        title: "Your research desk",
        body: "RedScribe keeps every note, finding and artifact in one local vault.",
        placement: Placement.CENTER,
      },
      {
        id: "notes",
        anchor: "#surface-notes",
        title: "Write notes",
        body: "Capture CTF notes, pentest observations and payloads as markdown.",
        placement: Placement.RIGHT,
      },
      {
        id: "vault",
        anchor: "#surface-vault",
        title: "Lock secrets away",
        body: "The vault stores checksummed documents with full revision history.",
        placement: Placement.RIGHT,
        completion: CompletionRule.INTERACT,
      },
      {
        id: "palette",
        anchor: "#command-palette",
        title: "Jump anywhere",
        body: "Press Ctrl+K to open the command palette from any screen.",
        placement: Placement.BOTTOM,
        optional: true,
      },
    ],
  }),
  makeTour({
    id: "power-user",
    title: "Power user shortcuts",
    description: "Advanced moves once the basics feel natural.",
    steps: [
      {
        id: "graph",
        anchor: "#surface-graph",
        title: "Trace the graph",
        body: "Link findings to evidence and walk the attack path visually.",
        placement: Placement.LEFT,
      },
      {
        id: "playbooks",
        anchor: "#surface-playbooks",
        title: "Automate a playbook",
        body: "Run a repeatable checklist and let RedScribe record each step.",
        placement: Placement.LEFT,
        completion: CompletionRule.AUTO_ADVANCE,
      },
      {
        id: "export",
        anchor: "#report-export",
        title: "Ship the report",
        body: "Export a polished report with findings, evidence and severity.",
        placement: Placement.TOP,
      },
    ],
  }),
];

export function toursById(tours: readonly Tour[]): Record<string, Tour> {
  const result: Record<string, Tour> = {};
  for (const tour of tours) result[tour.id] = tour;
  return result;
}
