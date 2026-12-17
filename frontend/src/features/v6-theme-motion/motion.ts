/**
 * Motion choreography for the theme lab.
 *
 * The catalog declares named transitions with a choreography class, duration,
 * easing and a reduced-motion fallback. `resolveMotion` applies a policy
 * without mutating the catalog: `full` keeps durations, `subtle` halves them
 * (capping emphasis beats) and `off` zeroes them so CSS renders instantly.
 */

import {
  Easing,
  MotionKind,
  MotionPolicy,
  type MotionPlan,
  type ResolvedTransition,
  type TransitionSpec,
} from "./types";

export const EASING_CURVES: Readonly<Record<Easing, string>> = {
  [Easing.STANDARD]: "cubic-bezier(0.2,0,0,1)",
  [Easing.DECELERATE]: "cubic-bezier(0,0,0.2,1)",
  [Easing.ACCELERATE]: "cubic-bezier(0.4,0,1,1)",
  [Easing.EMPHASIS]: "cubic-bezier(0.2,0,0,0.8)",
  [Easing.LINEAR]: "linear",
};

export const SUBTLE_SCALE = 0.5;
export const EMPHASIS_CAP_MS = 120;

function transition(
  name: string,
  kind: MotionKind,
  durationMs: number,
  easing: Easing,
  description: string,
): TransitionSpec {
  return { name, kind, durationMs, easing, reducedDurationMs: 0, description };
}

export const TRANSITIONS: readonly TransitionSpec[] = [
  transition(
    "fade-in",
    MotionKind.ENTER,
    180,
    Easing.STANDARD,
    "Opacity enter",
  ),
  transition(
    "slide-up",
    MotionKind.ENTER,
    240,
    Easing.DECELERATE,
    "Slide and fade in",
  ),
  transition(
    "scale-in",
    MotionKind.ENTER,
    160,
    Easing.EMPHASIS,
    "Scale from 0.96",
  ),
  transition(
    "fade-out",
    MotionKind.EXIT,
    140,
    Easing.ACCELERATE,
    "Opacity exit",
  ),
  transition(
    "slide-down",
    MotionKind.EXIT,
    180,
    Easing.ACCELERATE,
    "Slide and fade out",
  ),
  transition(
    "pulse",
    MotionKind.EMPHASIS,
    320,
    Easing.EMPHASIS,
    "Attention pulse",
  ),
  transition("shake", MotionKind.EMPHASIS, 260, Easing.STANDARD, "Error shake"),
  transition(
    "expand",
    MotionKind.LAYOUT,
    220,
    Easing.DECELERATE,
    "Disclosure expand",
  ),
  transition(
    "collapse",
    MotionKind.LAYOUT,
    200,
    Easing.ACCELERATE,
    "Disclosure collapse",
  ),
  transition(
    "reorder",
    MotionKind.LAYOUT,
    260,
    Easing.STANDARD,
    "List reorder",
  ),
];

const TRANSITION_INDEX: ReadonlyMap<string, TransitionSpec> = new Map(
  TRANSITIONS.map((entry) => [entry.name, entry]),
);

export function transitionSpec(name: string): TransitionSpec {
  const found = TRANSITION_INDEX.get(name);
  if (found === undefined) throw new Error(`Unknown transition: ${name}`);
  return found;
}

export function easingCurve(easing: Easing): string {
  return EASING_CURVES[easing];
}

export function policyScale(policy: MotionPolicy): number {
  return policy === MotionPolicy.FULL
    ? 1
    : policy === MotionPolicy.SUBTLE
      ? SUBTLE_SCALE
      : 0;
}

function scaleDuration(durationMs: number, policy: MotionPolicy): number {
  if (policy === MotionPolicy.OFF) return 0;
  if (policy === MotionPolicy.SUBTLE)
    return Math.floor(durationMs * SUBTLE_SCALE);
  return durationMs;
}

export function resolveTransition(
  spec: TransitionSpec,
  policy: MotionPolicy = MotionPolicy.FULL,
): ResolvedTransition {
  let durationMs = scaleDuration(spec.durationMs, policy);
  let easing = spec.easing;
  if (policy === MotionPolicy.SUBTLE && spec.kind === MotionKind.EMPHASIS) {
    durationMs = Math.min(durationMs, EMPHASIS_CAP_MS);
  }
  if (policy === MotionPolicy.OFF) {
    durationMs = 0;
    easing = Easing.LINEAR;
  }
  return {
    name: spec.name,
    kind: spec.kind,
    durationMs,
    easing,
    animate: policy !== MotionPolicy.OFF && durationMs > 0,
    policy,
  };
}

export function resolveMotion(
  policy: MotionPolicy = MotionPolicy.FULL,
  transitions: readonly TransitionSpec[] = TRANSITIONS,
): MotionPlan {
  return {
    policy,
    scale: policyScale(policy),
    transitions: [...transitions]
      .sort((left, right) => left.name.localeCompare(right.name))
      .map((spec) => resolveTransition(spec, policy)),
  };
}

export function transitionByName(
  plan: MotionPlan,
  name: string,
): ResolvedTransition {
  const found = plan.transitions.find((entry) => entry.name === name);
  if (found === undefined)
    throw new Error(`Unknown transition in plan: ${name}`);
  return found;
}

export function transitionsByKind(
  plan: MotionPlan,
  kind: MotionKind,
): readonly ResolvedTransition[] {
  return plan.transitions.filter((entry) => entry.kind === kind);
}

export function animatedTransitions(
  plan: MotionPlan,
): readonly ResolvedTransition[] {
  return plan.transitions.filter(
    (entry) => entry.animate && entry.durationMs > 0,
  );
}

export function motionVariables(
  plan: MotionPlan,
): Readonly<Record<string, string>> {
  const variables: Record<string, string> = {};
  for (const [easing, curve] of Object.entries(EASING_CURVES)) {
    variables[`--rs-motion-easing-${easing}`] = curve;
  }
  for (const entry of plan.transitions) {
    variables[`--rs-motion-${entry.name}-duration`] = `${entry.durationMs}ms`;
    variables[`--rs-motion-${entry.name}-easing`] = easingCurve(entry.easing);
    variables[`--rs-motion-${entry.name}-play`] = entry.animate
      ? "running"
      : "paused";
  }
  const sorted: Record<string, string> = {};
  for (const key of Object.keys(variables).sort()) sorted[key] = variables[key];
  return sorted;
}

export function motionSummary(plan: MotionPlan): string {
  return `${plan.policy}: ${animatedTransitions(plan).length}/${plan.transitions.length} transitions animate`;
}

export function describeTransition(spec: TransitionSpec): string {
  return `${spec.name} [${spec.kind}] ${spec.durationMs}ms ${easingCurve(spec.easing)}`;
}
