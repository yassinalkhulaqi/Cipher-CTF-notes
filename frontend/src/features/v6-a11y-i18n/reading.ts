/**
 * Reading-mode token sets and motion policy resolution.
 *
 * Reading modes are pure token bundles: apply them to a reading surface and
 * every child inherits the typography. Motion resolves from the user
 * preference plus the operating system's reduced-motion flag, with a
 * documented floor for essential animation.
 */

import {
  MotionLevel,
  MotionPreference,
  ReadingMode,
  type MotionContext,
  type ReadingTokens,
} from "./types";

export const READING_TOKENS: Readonly<Record<ReadingMode, ReadingTokens>> = {
  [ReadingMode.STANDARD]: {
    fontFamily: "Inter, ui-sans-serif, system-ui, sans-serif",
    fontSize: 15,
    lineHeight: 1.55,
    letterSpacing: 0,
    wordSpacing: 0,
    paragraphSpacing: 12,
    maxWidth: 760,
  },
  [ReadingMode.DYSLEXIA]: {
    fontFamily: '"Atkinson Hyperlegible", "OpenDyslexic", Verdana, sans-serif',
    fontSize: 17,
    lineHeight: 1.8,
    letterSpacing: 0.35,
    wordSpacing: 1.6,
    paragraphSpacing: 18,
    maxWidth: 680,
  },
  [ReadingMode.HIGH_CONTRAST]: {
    fontFamily: "Inter, ui-sans-serif, system-ui, sans-serif",
    fontSize: 16,
    lineHeight: 1.7,
    letterSpacing: 0.2,
    wordSpacing: 0.8,
    paragraphSpacing: 16,
    maxWidth: 720,
  },
};

export const READING_MODE_LABELS: Readonly<Record<ReadingMode, string>> = {
  [ReadingMode.STANDARD]: "Standard",
  [ReadingMode.DYSLEXIA]: "Dyslexia friendly",
  [ReadingMode.HIGH_CONTRAST]: "High contrast",
};

export const READING_MODE_DESCRIPTIONS: Readonly<Record<ReadingMode, string>> =
  {
    [ReadingMode.STANDARD]: "Default UI typography with a comfortable measure.",
    [ReadingMode.DYSLEXIA]:
      "Wider spacing, larger text and a shorter line length.",
    [ReadingMode.HIGH_CONTRAST]:
      "Denser text with stronger contrast-oriented spacing.",
  };

export const MOTION_LEVEL_LABELS: Readonly<Record<MotionLevel, string>> = {
  [MotionLevel.FULL]: "Full motion",
  [MotionLevel.SUBTLE]: "Subtle motion",
  [MotionLevel.OFF]: "No motion",
};

export function availableReadingModes(): readonly ReadingMode[] {
  return Object.values(ReadingMode);
}

export function readingTokens(mode: ReadingMode): ReadingTokens {
  return READING_TOKENS[mode];
}

export function readingModeLabel(mode: ReadingMode): string {
  return READING_MODE_LABELS[mode];
}

export function readingModeDescription(mode: ReadingMode): string {
  return READING_MODE_DESCRIPTIONS[mode];
}

export function isReadingMode(value: unknown): value is ReadingMode {
  return Object.values(ReadingMode).includes(value as ReadingMode);
}

export function mergeReadingTokens(
  base: ReadingTokens,
  overrides: Partial<ReadingTokens>,
): ReadingTokens {
  for (const key of Object.keys(overrides)) {
    if (!(key in base)) {
      throw new Error(`Unknown reading token override: ${key}`);
    }
  }
  const merged: ReadingTokens = { ...base, ...overrides };
  if (!(merged.fontSize > 0)) throw new Error("fontSize must be positive");
  if (!(merged.lineHeight >= 1))
    throw new Error("lineHeight must be at least 1");
  if (!(merged.paragraphSpacing >= 0)) {
    throw new Error("paragraphSpacing cannot be negative");
  }
  if (!Number.isInteger(merged.maxWidth) || merged.maxWidth < 320) {
    throw new Error("maxWidth must be an integer of at least 320");
  }
  return merged;
}

export function resolveMotion(context: MotionContext): MotionLevel {
  if (context.preference === MotionPreference.OFF || context.reducedMotion) {
    return context.essential ? MotionLevel.SUBTLE : MotionLevel.OFF;
  }
  if (context.preference === MotionPreference.SUBTLE) return MotionLevel.SUBTLE;
  return MotionLevel.FULL;
}

export function resolveMotionFrom(
  preference: MotionPreference = MotionPreference.FULL,
  options: { reducedMotion?: boolean; essential?: boolean } = {},
): MotionLevel {
  return resolveMotion({
    preference,
    reducedMotion: options.reducedMotion ?? false,
    essential: options.essential ?? false,
  });
}

export function motionScale(level: MotionLevel): number {
  if (level === MotionLevel.FULL) return 1;
  if (level === MotionLevel.SUBTLE) return 0.6;
  return 0;
}

export function motionDuration(baseMs: number, level: MotionLevel): number {
  if (!Number.isInteger(baseMs) || baseMs < 0) {
    throw new Error("Base duration must be a non-negative integer");
  }
  return Math.round(baseMs * motionScale(level));
}

export function shouldAnimate(level: MotionLevel): boolean {
  return level !== MotionLevel.OFF;
}

export function motionLabel(level: MotionLevel): string {
  return MOTION_LEVEL_LABELS[level];
}

export function readingCss(
  mode: ReadingMode,
  prefix = "--v6-a11y",
): Readonly<Record<string, string>> {
  const tokens = readingTokens(mode);
  return {
    [`${prefix}-font-family`]: tokens.fontFamily,
    [`${prefix}-font-size`]: `${tokens.fontSize}px`,
    [`${prefix}-line-height`]: String(tokens.lineHeight),
    [`${prefix}-letter-spacing`]: `${tokens.letterSpacing}px`,
    [`${prefix}-word-spacing`]: `${tokens.wordSpacing}px`,
    [`${prefix}-paragraph-spacing`]: `${tokens.paragraphSpacing}px`,
    [`${prefix}-measure`]: `${tokens.maxWidth}px`,
  };
}

export function motionCss(
  level: MotionLevel,
  baseMs = 220,
  prefix = "--v6-a11y",
): Readonly<Record<string, string>> {
  return {
    [`${prefix}-motion-level`]: level,
    [`${prefix}-motion-scale`]: String(motionScale(level)),
    [`${prefix}-motion-duration`]: `${motionDuration(baseMs, level)}ms`,
  };
}
