/**
 * Deterministic palette derivation and WCAG contrast math.
 *
 * A palette is derived from one seed color by rotating its hue and applying
 * fixed saturation/lightness recipes per semantic role. The same seed and mode
 * always produce the same swatches, which keeps previews, diffs and stored
 * manifests reproducible.
 */

import {
  COLOR_ROLES,
  ColorRole,
  ThemeMode,
  type ContrastReport,
  type ContrastSample,
  type Palette,
  type Swatch,
  type TokenMap,
  type WcagLevel,
  isHexColor,
  levelForRatio,
  normalizeHex,
  requiredRatio,
} from "./types";

export type Rgb = readonly [number, number, number];
export type Hsl = readonly [number, number, number];

export const AA_NORMAL = 4.5;
export const AA_LARGE = 3;
export const AAA_NORMAL = 7;
export const AAA_LARGE = 4.5;

export type ContrastPair = readonly [ColorRole, ColorRole, boolean];

export const DEFAULT_CONTRAST_PAIRS: readonly ContrastPair[] = [
  [ColorRole.TEXT, ColorRole.BACKGROUND, false],
  [ColorRole.TEXT, ColorRole.SURFACE, false],
  [ColorRole.TEXT_MUTED, ColorRole.BACKGROUND, false],
  [ColorRole.TEXT_MUTED, ColorRole.SURFACE, false],
  [ColorRole.PRIMARY_CONTRAST, ColorRole.PRIMARY, false],
  [ColorRole.TEXT_INVERSE, ColorRole.PRIMARY, true],
  [ColorRole.FOCUS, ColorRole.BACKGROUND, true],
  [ColorRole.BORDER_STRONG, ColorRole.BACKGROUND, true],
];

export function clamp(value: number, low: number, high: number): number {
  if (!Number.isFinite(value))
    throw new Error("Cannot clamp a non-finite value");
  return Math.min(high, Math.max(low, value));
}

export function hexToRgb(value: string): Rgb {
  const text = normalizeHex(value);
  return [
    Number.parseInt(text.slice(1, 3), 16),
    Number.parseInt(text.slice(3, 5), 16),
    Number.parseInt(text.slice(5, 7), 16),
  ];
}

export function rgbToHex(channels: readonly number[]): string {
  if (channels.length !== 3)
    throw new Error("Expected exactly three color channels");
  const parts = channels.map((channel) => {
    if (!Number.isFinite(channel))
      throw new Error("Color channel must be finite");
    const bounded = Math.min(255, Math.max(0, Math.round(channel)));
    return bounded.toString(16).padStart(2, "0");
  });
  return `#${parts.join("")}`;
}

export function rgbToHsl(rgb: Rgb): Hsl {
  const [red, green, blue] = rgb.map((component) => component / 255) as [
    number,
    number,
    number,
  ];
  const maximum = Math.max(red, green, blue);
  const minimum = Math.min(red, green, blue);
  const delta = maximum - minimum;
  const lightness = (maximum + minimum) / 2;
  if (delta === 0) return [0, 0, lightness];
  const saturation = delta / (1 - Math.abs(2 * lightness - 1));
  let hue: number;
  if (maximum === red) hue = ((green - blue) / delta) % 6;
  else if (maximum === green) hue = (blue - red) / delta + 2;
  else hue = (red - green) / delta + 4;
  return [hue * 60, Math.min(1, saturation), lightness];
}

export function hslToRgb(hsl: Hsl): Rgb {
  const [hue, saturation, lightness] = hsl;
  if (
    ![hue, saturation, lightness].every((component) =>
      Number.isFinite(component),
    )
  ) {
    throw new Error("HSL components must be finite");
  }
  const normalizedHue = ((hue % 360) + 360) % 360;
  const boundedSaturation = clamp(saturation, 0, 1);
  const boundedLightness = clamp(lightness, 0, 1);
  const chroma = (1 - Math.abs(2 * boundedLightness - 1)) * boundedSaturation;
  const second = chroma * (1 - Math.abs(((normalizedHue / 60) % 2) - 1));
  const match = Math.floor(normalizedHue / 60);
  let base: readonly [number, number, number];
  if (match === 0) base = [chroma, second, 0];
  else if (match === 1) base = [second, chroma, 0];
  else if (match === 2) base = [0, chroma, second];
  else if (match === 3) base = [0, second, chroma];
  else if (match === 4) base = [second, 0, chroma];
  else base = [chroma, 0, second];
  const offset = boundedLightness - chroma / 2;
  return [
    Math.round((base[0] + offset) * 255),
    Math.round((base[1] + offset) * 255),
    Math.round((base[2] + offset) * 255),
  ];
}

export function hexToHsl(value: string): Hsl {
  return rgbToHsl(hexToRgb(value));
}

export function hslToHex(hsl: Hsl): string {
  return rgbToHex(hslToRgb(hsl));
}

export interface ShiftOptions {
  readonly hueDelta?: number;
  readonly saturation?: number;
  readonly lightness?: number;
}

export function shiftHsl(value: string, options: ShiftOptions = {}): string {
  const [hue, saturation, lightness] = hexToHsl(value);
  return hslToHex([
    hue + (options.hueDelta ?? 0),
    options.saturation ?? saturation,
    options.lightness ?? lightness,
  ]);
}

export function linearize(channel: number): number {
  if (!Number.isFinite(channel)) throw new Error("Channel must be finite");
  const value = clamp(channel, 0, 255) / 255;
  return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
}

export function relativeLuminance(value: string): number {
  const [red, green, blue] = hexToRgb(value);
  return (
    0.2126 * linearize(red) +
    0.7152 * linearize(green) +
    0.0722 * linearize(blue)
  );
}

export function contrastRatio(first: string, second: string): number {
  const left = relativeLuminance(first);
  const right = relativeLuminance(second);
  return (Math.max(left, right) + 0.05) / (Math.min(left, right) + 0.05);
}

export function bestForeground(
  background: string,
  candidates: readonly string[] = ["#000000", "#ffffff"],
): string {
  const options = candidates.length > 0 ? candidates : ["#000000", "#ffffff"];
  return [...options].sort((left, right) => {
    const delta =
      contrastRatio(right, background) - contrastRatio(left, background);
    return delta !== 0 ? delta : left.localeCompare(right);
  })[0];
}

interface RoleRecipe {
  readonly hueDelta: number;
  readonly saturation: number;
  readonly lightness: number;
}

const DARK_RECIPES: Readonly<Record<ColorRole, RoleRecipe>> = {
  [ColorRole.BACKGROUND]: { hueDelta: 0, saturation: 0.16, lightness: 0.08 },
  [ColorRole.SURFACE]: { hueDelta: 0, saturation: 0.14, lightness: 0.12 },
  [ColorRole.SURFACE_RAISED]: {
    hueDelta: 0,
    saturation: 0.12,
    lightness: 0.16,
  },
  [ColorRole.SURFACE_SUNKEN]: {
    hueDelta: 0,
    saturation: 0.18,
    lightness: 0.05,
  },
  [ColorRole.OVERLAY]: { hueDelta: 0, saturation: 0.1, lightness: 0.03 },
  [ColorRole.BORDER]: { hueDelta: 0, saturation: 0.1, lightness: 0.24 },
  [ColorRole.BORDER_STRONG]: { hueDelta: 0, saturation: 0.12, lightness: 0.44 },
  [ColorRole.TEXT]: { hueDelta: 0, saturation: 0.08, lightness: 0.96 },
  [ColorRole.TEXT_MUTED]: { hueDelta: 0, saturation: 0.08, lightness: 0.72 },
  [ColorRole.TEXT_INVERSE]: { hueDelta: 0, saturation: 0.1, lightness: 0.1 },
  [ColorRole.PRIMARY]: { hueDelta: 0, saturation: 0.72, lightness: 0.62 },
  [ColorRole.PRIMARY_HOVER]: { hueDelta: 0, saturation: 0.78, lightness: 0.7 },
  [ColorRole.PRIMARY_CONTRAST]: { hueDelta: 0, saturation: 0, lightness: 0.02 },
  [ColorRole.SECONDARY]: { hueDelta: 32, saturation: 0.42, lightness: 0.55 },
  [ColorRole.ACCENT]: { hueDelta: -42, saturation: 0.68, lightness: 0.64 },
  [ColorRole.SUCCESS]: { hueDelta: -115, saturation: 0.52, lightness: 0.52 },
  [ColorRole.WARNING]: { hueDelta: -8, saturation: 0.86, lightness: 0.56 },
  [ColorRole.DANGER]: { hueDelta: 180, saturation: 0.68, lightness: 0.56 },
  [ColorRole.INFO]: { hueDelta: -160, saturation: 0.66, lightness: 0.58 },
  [ColorRole.FOCUS]: { hueDelta: 0, saturation: 0.92, lightness: 0.68 },
  [ColorRole.SELECTION]: { hueDelta: 0, saturation: 0.52, lightness: 0.32 },
  [ColorRole.SHADOW]: { hueDelta: 0, saturation: 0.2, lightness: 0.02 },
};

const LIGHT_RECIPES: Readonly<Record<ColorRole, RoleRecipe>> = {
  [ColorRole.BACKGROUND]: { hueDelta: 0, saturation: 0.22, lightness: 0.985 },
  [ColorRole.SURFACE]: { hueDelta: 0, saturation: 0.2, lightness: 0.995 },
  [ColorRole.SURFACE_RAISED]: { hueDelta: 0, saturation: 0.22, lightness: 1 },
  [ColorRole.SURFACE_SUNKEN]: {
    hueDelta: 0,
    saturation: 0.24,
    lightness: 0.95,
  },
  [ColorRole.OVERLAY]: { hueDelta: 0, saturation: 0.18, lightness: 0.2 },
  [ColorRole.BORDER]: { hueDelta: 0, saturation: 0.18, lightness: 0.86 },
  [ColorRole.BORDER_STRONG]: { hueDelta: 0, saturation: 0.22, lightness: 0.5 },
  [ColorRole.TEXT]: { hueDelta: 0, saturation: 0.24, lightness: 0.12 },
  [ColorRole.TEXT_MUTED]: { hueDelta: 0, saturation: 0.14, lightness: 0.4 },
  [ColorRole.TEXT_INVERSE]: { hueDelta: 0, saturation: 0.1, lightness: 0.98 },
  [ColorRole.PRIMARY]: { hueDelta: 0, saturation: 0.78, lightness: 0.36 },
  [ColorRole.PRIMARY_HOVER]: { hueDelta: 0, saturation: 0.82, lightness: 0.3 },
  [ColorRole.PRIMARY_CONTRAST]: { hueDelta: 0, saturation: 0, lightness: 0.99 },
  [ColorRole.SECONDARY]: { hueDelta: 32, saturation: 0.52, lightness: 0.38 },
  [ColorRole.ACCENT]: { hueDelta: -42, saturation: 0.62, lightness: 0.42 },
  [ColorRole.SUCCESS]: { hueDelta: -115, saturation: 0.56, lightness: 0.3 },
  [ColorRole.WARNING]: { hueDelta: -8, saturation: 0.82, lightness: 0.34 },
  [ColorRole.DANGER]: { hueDelta: 180, saturation: 0.66, lightness: 0.4 },
  [ColorRole.INFO]: { hueDelta: -160, saturation: 0.62, lightness: 0.38 },
  [ColorRole.FOCUS]: { hueDelta: 0, saturation: 0.9, lightness: 0.34 },
  [ColorRole.SELECTION]: { hueDelta: 0, saturation: 0.62, lightness: 0.86 },
  [ColorRole.SHADOW]: { hueDelta: 0, saturation: 0.24, lightness: 0.1 },
};

export function derivePalette(
  seed: string,
  mode: ThemeMode = ThemeMode.DARK,
): Palette {
  const normalized = normalizeHex(seed);
  if (!isHexColor(normalized)) throw new Error(`Invalid seed color: ${seed}`);
  const [seedHue] = hexToHsl(normalized);
  const recipes = mode === ThemeMode.DARK ? DARK_RECIPES : LIGHT_RECIPES;
  const swatches: Swatch[] = COLOR_ROLES.filter(
    (role) => role !== ColorRole.PRIMARY_CONTRAST,
  ).map((role) => {
    const recipe = recipes[role];
    return {
      role,
      name: `color.${role}`,
      value: hslToHex([
        (seedHue + recipe.hueDelta + 360) % 360,
        clamp(recipe.saturation, 0, 1),
        clamp(recipe.lightness, 0, 1),
      ]),
    };
  });
  const primary = swatches.find((swatch) => swatch.role === ColorRole.PRIMARY);
  if (primary === undefined)
    throw new Error("Palette derivation lost the primary role");
  const contrast = bestForeground(primary.value);
  return {
    seed: normalized,
    mode,
    swatches: [
      ...swatches,
      {
        role: ColorRole.PRIMARY_CONTRAST,
        name: "color.primary-contrast",
        value: contrast,
      },
    ].sort((left, right) => left.role.localeCompare(right.role)),
  };
}

export function paletteMap(palette: Palette): TokenMap {
  const entries: Record<string, string> = {};
  for (const swatch of palette.swatches) entries[swatch.name] = swatch.value;
  return entries;
}

export function paletteColor(palette: Palette, role: ColorRole): string {
  const swatch = palette.swatches.find((entry) => entry.role === role);
  if (swatch === undefined) throw new Error(`Palette has no role: ${role}`);
  return swatch.value;
}

export interface AuditOptions {
  readonly pair?: string;
  readonly largeText?: boolean;
  readonly minimum?: WcagLevel;
}

export function auditPair(
  foreground: string,
  background: string,
  options: AuditOptions = {},
): ContrastSample {
  const ratio = contrastRatio(foreground, background);
  const largeText = options.largeText ?? false;
  const required =
    options.minimum !== undefined
      ? requiredRatio(options.minimum)
      : largeText
        ? AA_LARGE
        : AA_NORMAL;
  return {
    pair: options.pair ?? "",
    foreground: normalizeHex(foreground),
    background: normalizeHex(background),
    ratio,
    level: levelForRatio(ratio, largeText),
    required,
    largeText,
    passed: ratio + 1e-9 >= required,
  };
}

export function auditPalette(
  palette: Palette,
  pairs: readonly ContrastPair[] = DEFAULT_CONTRAST_PAIRS,
): ContrastReport {
  const samples: ContrastSample[] = [];
  for (const [foregroundRole, backgroundRole, largeText] of pairs) {
    const foreground = palette.swatches.find(
      (swatch) => swatch.role === foregroundRole,
    );
    const background = palette.swatches.find(
      (swatch) => swatch.role === backgroundRole,
    );
    if (foreground === undefined || background === undefined) continue;
    samples.push(
      auditPair(foreground.value, background.value, {
        pair: `${foregroundRole} on ${backgroundRole}`,
        largeText,
      }),
    );
  }
  const failures = samples.filter((sample) => !sample.passed);
  const worst =
    samples.length === 0
      ? null
      : samples.reduce((least, sample) =>
          sample.ratio < least.ratio ||
          (sample.ratio === least.ratio && sample.pair < least.pair)
            ? sample
            : least,
        );
  const summary = `${samples.length - failures.length}/${samples.length} pairs pass (worst ${
    worst === null ? "n/a" : `${worst.ratio.toFixed(2)}:1`
  })`;
  return { samples, passed: failures.length === 0, failures, worst, summary };
}

export function describeRatio(ratio: number): string {
  return `${ratio.toFixed(2)}:1 (${levelForRatio(ratio).toUpperCase()})`;
}

export function composite(
  foreground: string,
  background: string,
  alpha: number,
): string {
  const amount = clamp(alpha, 0, 1);
  const front = hexToRgb(foreground);
  const back = hexToRgb(background);
  return rgbToHex(
    [0, 1, 2].map(
      (index) => front[index] * amount + back[index] * (1 - amount),
    ),
  );
}

export function mix(first: string, second: string, weight: number): string {
  const amount = clamp(weight, 0, 1);
  const left = hexToRgb(first);
  const right = hexToRgb(second);
  return rgbToHex(
    [0, 1, 2].map(
      (index) => left[index] * (1 - amount) + right[index] * amount,
    ),
  );
}
