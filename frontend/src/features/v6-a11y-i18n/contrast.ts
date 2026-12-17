/**
 * WCAG 2.x contrast math and palette auditing.
 *
 * Relative luminance linearizes each sRGB channel and weights it
 * 0.2126 / 0.7152 / 0.0722; the contrast ratio is
 * `(lighter + 0.05) / (darker + 0.05)` and always lands in `[1, 21]`.
 * Colors are `#rgb`, `#rgba`, `#rrggbb` or `#rrggbbaa` hex strings.
 */

import {
  AA_LARGE,
  AA_NORMAL,
  AAA_LARGE,
  AAA_NORMAL,
  meetsAA,
  meetsAAA,
  wcagLevel,
  type ContrastSample,
} from "./types";

export type Rgb = readonly [number, number, number];
export type PaletteRow = readonly [string, string, number];

const HEX_DIGITS = "0123456789abcdef";

export class ContrastError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ContrastError";
  }
}

function expandHex(raw: string): string {
  const text = raw.trim().toLowerCase().replace(/^#/, "");
  let expanded = text;
  if (text.length === 3 || text.length === 4) {
    expanded = `${text
      .split("")
      .map((char) => char + char)
      .join("")}${text.length === 3 ? "ff" : ""}`;
  } else if (text.length === 6) {
    expanded = `${text}ff`;
  }
  if (expanded.length !== 8 || /[^0-9a-f]/.test(expanded)) {
    throw new ContrastError(`Invalid hex color: ${raw}`);
  }
  return expanded;
}

export function parseHexAlpha(color: string): readonly [Rgb, number] {
  if (typeof color !== "string") {
    throw new ContrastError(`Invalid hex color: ${String(color)}`);
  }
  const text = expandHex(color);
  const rgb: Rgb = [
    Number.parseInt(text.slice(0, 2), 16),
    Number.parseInt(text.slice(2, 4), 16),
    Number.parseInt(text.slice(4, 6), 16),
  ];
  return [rgb, Number.parseInt(text.slice(6, 8), 16) / 255];
}

export function parseHexColor(color: string): Rgb {
  return parseHexAlpha(color)[0];
}

export function formatHexColor(channels: readonly number[]): string {
  if (channels.length !== 3) {
    throw new ContrastError("Expected exactly three color channels");
  }
  return `#${channels
    .map((channel) => {
      const bounded = Math.min(255, Math.max(0, Math.round(channel)));
      return HEX_DIGITS[bounded >> 4] + HEX_DIGITS[bounded & 15];
    })
    .join("")}`;
}

export function linearize(channel: number): number {
  if (!Number.isFinite(channel)) {
    throw new ContrastError("Channel must be finite");
  }
  const value = Math.min(1, Math.max(0, channel / 255));
  return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
}

export function relativeLuminance(color: string): number {
  const [red, green, blue] = parseHexColor(color);
  return (
    0.2126 * linearize(red) +
    0.7152 * linearize(green) +
    0.0722 * linearize(blue)
  );
}

export function contrastRatio(first: string, second: string): number {
  const left = relativeLuminance(first);
  const right = relativeLuminance(second);
  const lighter = Math.max(left, right);
  const darker = Math.min(left, right);
  return (lighter + 0.05) / (darker + 0.05);
}

export function isDarkColor(color: string): boolean {
  return relativeLuminance(color) < 0.35;
}

export function mixColors(
  first: string,
  second: string,
  weight: number,
): string {
  if (!Number.isFinite(weight)) {
    throw new ContrastError("Mix weight must be finite");
  }
  const amount = Math.min(1, Math.max(0, weight));
  const left = parseHexColor(first);
  const right = parseHexColor(second);
  return formatHexColor([
    left[0] * (1 - amount) + right[0] * amount,
    left[1] * (1 - amount) + right[1] * amount,
    left[2] * (1 - amount) + right[2] * amount,
  ]);
}

export function compositeColor(
  foreground: string,
  background: string,
  alpha?: number,
): string {
  const [channels, parsedAlpha] = parseHexAlpha(foreground);
  const amount = alpha === undefined ? parsedAlpha : alpha;
  if (!Number.isFinite(amount) || amount < 0 || amount > 1) {
    throw new ContrastError(`Invalid alpha: ${amount}`);
  }
  const behind = parseHexColor(background);
  return formatHexColor([
    channels[0] * amount + behind[0] * (1 - amount),
    channels[1] * amount + behind[1] * (1 - amount),
    channels[2] * amount + behind[2] * (1 - amount),
  ]);
}

export function auditPair(
  label: string,
  foreground: string,
  background: string,
  options: { large?: boolean; minimum?: number | null } = {},
): ContrastSample {
  if (label.trim().length === 0) {
    throw new ContrastError("Contrast label cannot be blank");
  }
  const ratio = contrastRatio(foreground, background);
  return {
    label,
    foreground,
    background,
    ratio,
    large: options.large ?? false,
    minimum: options.minimum ?? null,
  };
}

export type ContrastPairInput =
  | readonly [string, string]
  | readonly [string, string, string];

export function auditPalette(
  pairs: readonly ContrastPairInput[],
  large = false,
): readonly ContrastSample[] {
  const samples = pairs.map((entry) => {
    if (entry.length === 2) {
      return auditPair(`${entry[0]}/${entry[1]}`, entry[0], entry[1], {
        large,
      });
    }
    if (entry.length === 3) {
      return auditPair(entry[0], entry[1], entry[2], { large });
    }
    throw new ContrastError(
      "Palette pairs are [foreground, background] or [label, foreground, background]",
    );
  });
  return [...samples].sort((left, right) =>
    left.label.localeCompare(right.label),
  );
}

export function paletteMatrix(
  colors: Readonly<Record<string, string>>,
): readonly PaletteRow[] {
  const names = Object.keys(colors).sort();
  for (const name of names) parseHexColor(colors[name]);
  const rows: PaletteRow[] = [];
  for (let first = 0; first < names.length; first += 1) {
    for (let second = first + 1; second < names.length; second += 1) {
      const left = names[first];
      const right = names[second];
      rows.push([left, right, contrastRatio(colors[left], colors[right])]);
    }
  }
  return rows;
}

export function sampleRequired(sample: ContrastSample): number {
  if (sample.minimum !== null) return sample.minimum;
  return sample.large ? AA_LARGE : AA_NORMAL;
}

export function samplePasses(sample: ContrastSample): boolean {
  return sample.ratio >= sampleRequired(sample);
}

export function sampleLevel(sample: ContrastSample): string {
  return wcagLevel(sample.ratio, sample.large);
}

export function failingSamples(
  samples: readonly ContrastSample[],
): readonly ContrastSample[] {
  return samples.filter((sample) => !samplePasses(sample));
}

export function contrastSummary(samples: readonly ContrastSample[]): string {
  const passing = samples.filter((sample) => samplePasses(sample)).length;
  return `${passing}/${samples.length} pairs pass AA`;
}

export function worstSample(
  samples: readonly ContrastSample[],
): ContrastSample | null {
  if (samples.length === 0) return null;
  return samples.reduce((worst, sample) =>
    sample.ratio < worst.ratio ? sample : worst,
  );
}

export function bestForeground(
  background: string,
  candidates: readonly string[] = ["#ffffff", "#000000"],
): string {
  if (candidates.length === 0) {
    throw new ContrastError("At least one candidate color is required");
  }
  for (const candidate of candidates) parseHexColor(candidate);
  return candidates.reduce((best, candidate) =>
    contrastRatio(candidate, background) > contrastRatio(best, background)
      ? candidate
      : best,
  );
}

export function adjustForeground(
  foreground: string,
  background: string,
  options: { target?: number; steps?: number } = {},
): string {
  const target = options.target ?? AA_NORMAL;
  const steps = options.steps ?? 24;
  if (steps < 1) throw new ContrastError("steps must be positive");
  if (target < 1 || target > 21) {
    throw new ContrastError("target must be between 1 and 21");
  }
  const pole = relativeLuminance(background) >= 0.5 ? "#000000" : "#ffffff";
  let best = foreground;
  let bestRatio = contrastRatio(foreground, background);
  for (let step = 1; step <= steps; step += 1) {
    const candidate = mixColors(foreground, pole, step / steps);
    const ratio = contrastRatio(candidate, background);
    if (ratio >= target) return candidate;
    if (ratio > bestRatio) {
      best = candidate;
      bestRatio = ratio;
    }
  }
  return best;
}

export function describeRatio(ratio: number, large = false): string {
  if (!Number.isFinite(ratio) || ratio < 1 || ratio > 21) {
    throw new ContrastError(`Invalid contrast ratio: ${ratio}`);
  }
  return `${ratio.toFixed(2)}:1 (${wcagLevel(ratio, large)})`;
}

export function thresholdFor(level: string, large = false): number {
  const normalized = level.trim().toUpperCase();
  if (normalized === "AAA") return large ? AAA_LARGE : AAA_NORMAL;
  if (normalized === "AA") return large ? AA_LARGE : AA_NORMAL;
  if (normalized === "AA LARGE" || normalized === "UI") return AA_LARGE;
  throw new ContrastError(`Unknown WCAG level: ${level}`);
}

export function passesAA(ratio: number, large = false): boolean {
  return meetsAA(ratio, large);
}

export function passesAAA(ratio: number, large = false): boolean {
  return meetsAAA(ratio, large);
}
