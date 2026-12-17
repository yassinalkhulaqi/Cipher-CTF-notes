/**
 * The typed token vocabulary and theme assembly.
 *
 * `TOKEN_SPECS` is the canonical list of token names with their group, value
 * kind and description. `BASE_TOKEN_VALUES` carries the mode-independent
 * values (spacing, radii, type, elevation, layers, motion); color values come
 * from the derived palette. `buildTokens` merges both and validates names.
 */

import {
  COLOR_ROLES,
  ChangeKind,
  Density,
  TokenGroup,
  TokenKind,
  type Token,
  type TokenChange,
  type TokenMap,
  type TokenSpec,
  type ThemeMode,
  type ThemeSpec,
  type ValidationIssue,
  isTokenName,
  issue,
  themeIdFor,
  tokenGroupFromName,
  tokenKindFromValue,
} from "./types";
import { derivePalette, paletteColor, paletteMap } from "./palette";

export const SPACING_STEPS: readonly (readonly [string, string])[] = [
  ["0", "0px"],
  ["1", "4px"],
  ["2", "8px"],
  ["3", "12px"],
  ["4", "16px"],
  ["5", "20px"],
  ["6", "24px"],
  ["8", "32px"],
  ["10", "40px"],
  ["12", "48px"],
  ["16", "64px"],
];

export const RADIUS_STEPS: readonly (readonly [string, string])[] = [
  ["none", "0px"],
  ["sm", "4px"],
  ["md", "8px"],
  ["lg", "12px"],
  ["xl", "20px"],
  ["pill", "999px"],
];

export const Z_LAYERS: readonly (readonly [string, string])[] = [
  ["base", "0"],
  ["raised", "1"],
  ["dropdown", "100"],
  ["overlay", "200"],
  ["modal", "300"],
  ["toast", "400"],
];

export const ELEVATIONS: readonly (readonly [string, string])[] = [
  ["0", "none"],
  ["1", "0 1px 2px rgba(0,0,0,0.24)"],
  ["2", "0 2px 6px rgba(0,0,0,0.28)"],
  ["3", "0 6px 16px rgba(0,0,0,0.32)"],
  ["4", "0 12px 32px rgba(0,0,0,0.36)"],
];

export const MOTION_DURATIONS: readonly (readonly [string, string])[] = [
  ["instant", "0ms"],
  ["fast", "120ms"],
  ["normal", "200ms"],
  ["slow", "320ms"],
];

export const MOTION_EASINGS: readonly (readonly [string, string])[] = [
  ["standard", "cubic-bezier(0.2,0,0,1)"],
  ["decelerate", "cubic-bezier(0,0,0.2,1)"],
  ["accelerate", "cubic-bezier(0.4,0,1,1)"],
  ["emphasis", "cubic-bezier(0.2,0,0,0.8)"],
  ["linear", "linear"],
];

export const TYPOGRAPHY_SPECS: readonly (readonly [
  string,
  TokenKind,
  string,
])[] = [
  ["family.sans", TokenKind.FONT_FAMILY, "UI font stack"],
  ["family.mono", TokenKind.FONT_FAMILY, "Code font stack"],
  ["size.xs", TokenKind.FONT_SIZE, "Extra small text"],
  ["size.sm", TokenKind.FONT_SIZE, "Small text"],
  ["size.md", TokenKind.FONT_SIZE, "Body text"],
  ["size.lg", TokenKind.FONT_SIZE, "Large text"],
  ["size.xl", TokenKind.FONT_SIZE, "Heading text"],
  ["size.2xl", TokenKind.FONT_SIZE, "Display text"],
  ["size.3xl", TokenKind.FONT_SIZE, "Hero text"],
  ["weight.regular", TokenKind.FONT_WEIGHT, "Regular weight"],
  ["weight.medium", TokenKind.FONT_WEIGHT, "Medium weight"],
  ["weight.semibold", TokenKind.FONT_WEIGHT, "Semibold weight"],
  ["weight.bold", TokenKind.FONT_WEIGHT, "Bold weight"],
  ["line.tight", TokenKind.LINE_HEIGHT, "Tight leading"],
  ["line.normal", TokenKind.LINE_HEIGHT, "Normal leading"],
  ["line.relaxed", TokenKind.LINE_HEIGHT, "Relaxed leading"],
];

function spec(
  name: string,
  group: TokenGroup,
  kind: TokenKind,
  description: string,
): TokenSpec {
  return { name, group, kind, description, required: true };
}

function buildSpecs(): readonly TokenSpec[] {
  const specs: TokenSpec[] = [];
  for (const role of COLOR_ROLES) {
    specs.push(
      spec(
        `color.${role}`,
        TokenGroup.COLOR,
        TokenKind.COLOR,
        `Semantic color: ${role}`,
      ),
    );
  }
  for (const [step] of SPACING_STEPS) {
    specs.push(
      spec(
        `spacing.${step}`,
        TokenGroup.SPACING,
        TokenKind.DIMENSION,
        "Spacing",
      ),
    );
  }
  for (const [step] of RADIUS_STEPS) {
    specs.push(
      spec(`radius.${step}`, TokenGroup.RADIUS, TokenKind.DIMENSION, "Radius"),
    );
  }
  for (const [suffix, kind, description] of TYPOGRAPHY_SPECS) {
    specs.push(
      spec(`typography.${suffix}`, TokenGroup.TYPOGRAPHY, kind, description),
    );
  }
  for (const [step] of ELEVATIONS) {
    specs.push(
      spec(
        `elevation.${step}`,
        TokenGroup.ELEVATION,
        TokenKind.SHADOW,
        "Shadow",
      ),
    );
  }
  for (const [layer] of Z_LAYERS) {
    specs.push(
      spec(
        `z.${layer}`,
        TokenGroup.Z_INDEX,
        TokenKind.INTEGER,
        "Stacking layer",
      ),
    );
  }
  for (const [step] of MOTION_DURATIONS) {
    specs.push(
      spec(
        `motion.duration.${step}`,
        TokenGroup.MOTION,
        TokenKind.DURATION,
        "Duration",
      ),
    );
  }
  for (const [easing] of MOTION_EASINGS) {
    specs.push(
      spec(
        `motion.easing.${easing}`,
        TokenGroup.MOTION,
        TokenKind.EASING,
        "Easing",
      ),
    );
  }
  return specs;
}

export const TOKEN_SPECS: readonly TokenSpec[] = buildSpecs();

const SPEC_INDEX: ReadonlyMap<string, TokenSpec> = new Map(
  TOKEN_SPECS.map((entry) => [entry.name, entry]),
);

export function tokenSpec(name: string): TokenSpec | null {
  return SPEC_INDEX.get(name) ?? null;
}

export function requiredTokenSpecs(): readonly TokenSpec[] {
  return TOKEN_SPECS.filter((entry) => entry.required);
}

export const BASE_TOKEN_VALUES: TokenMap = (() => {
  const values: Record<string, string> = {};
  for (const [step, value] of SPACING_STEPS) values[`spacing.${step}`] = value;
  for (const [step, value] of RADIUS_STEPS) values[`radius.${step}`] = value;
  Object.assign(values, {
    "typography.family.sans": "system-ui, sans-serif",
    "typography.family.mono": "ui-monospace, monospace",
    "typography.size.xs": "12px",
    "typography.size.sm": "13px",
    "typography.size.md": "14px",
    "typography.size.lg": "16px",
    "typography.size.xl": "20px",
    "typography.size.2xl": "24px",
    "typography.size.3xl": "32px",
    "typography.weight.regular": "400",
    "typography.weight.medium": "500",
    "typography.weight.semibold": "600",
    "typography.weight.bold": "700",
    "typography.line.tight": "1.2",
    "typography.line.normal": "1.5",
    "typography.line.relaxed": "1.7",
  });
  for (const [step, value] of ELEVATIONS) values[`elevation.${step}`] = value;
  for (const [layer, value] of Z_LAYERS) values[`z.${layer}`] = value;
  for (const [step, value] of MOTION_DURATIONS)
    values[`motion.duration.${step}`] = value;
  for (const [easing, value] of MOTION_EASINGS)
    values[`motion.easing.${easing}`] = value;
  return values;
})();

export function tokenMap(entries: Readonly<Record<string, string>>): TokenMap {
  const sorted: Record<string, string> = {};
  for (const key of Object.keys(entries).sort()) sorted[key] = entries[key];
  return sorted;
}

export function mergeTokens(base: TokenMap, overrides: TokenMap): TokenMap {
  return tokenMap({ ...base, ...overrides });
}

export function buildTokens(
  seed: string,
  mode: ThemeMode,
  overrides: TokenMap = {},
): TokenMap {
  const palette = derivePalette(seed, mode);
  return mergeTokens(
    mergeTokens(BASE_TOKEN_VALUES, paletteMap(palette)),
    overrides,
  );
}

export function tokenList(tokens: TokenMap): readonly Token[] {
  return Object.keys(tokens)
    .sort()
    .map((name) => {
      const specEntry = tokenSpec(name);
      const group = specEntry?.group ?? tokenGroupFromName(name);
      if (group === null) throw new Error(`Cannot infer token group: ${name}`);
      return {
        name,
        group,
        kind: specEntry?.kind ?? tokenKindFromValue(tokens[name]),
        value: tokens[name],
        description: specEntry?.description ?? "",
      };
    });
}

export function tokensByGroup(
  tokens: TokenMap,
): Readonly<Record<TokenGroup, readonly Token[]>> {
  const grouped = {} as Record<TokenGroup, Token[]>;
  for (const entry of tokenList(tokens)) {
    const bucket = grouped[entry.group] ?? [];
    bucket.push(entry);
    grouped[entry.group] = bucket;
  }
  return grouped;
}

export function tokenValue(
  tokens: TokenMap,
  name: string,
  fallback = "",
): string {
  return tokens[name] ?? fallback;
}

export function diffTokens(
  base: TokenMap,
  target: TokenMap,
): readonly TokenChange[] {
  const names = [
    ...new Set([...Object.keys(base), ...Object.keys(target)]),
  ].sort();
  const changes: TokenChange[] = [];
  for (const name of names) {
    const before = base[name];
    const after = target[name];
    if (before === undefined && after !== undefined) {
      changes.push({ name, kind: ChangeKind.ADDED, before: "", after });
    } else if (before !== undefined && after === undefined) {
      changes.push({ name, kind: ChangeKind.REMOVED, before, after: "" });
    } else if (
      before !== after &&
      before !== undefined &&
      after !== undefined
    ) {
      changes.push({ name, kind: ChangeKind.CHANGED, before, after });
    }
  }
  return changes;
}

export function summarizeChanges(
  changes: readonly TokenChange[],
): Readonly<Record<ChangeKind, number>> {
  const counts: Record<ChangeKind, number> = {
    added: 0,
    removed: 0,
    changed: 0,
  };
  for (const change of changes) counts[change.kind] += 1;
  return counts;
}

export function missingRequiredTokens(tokens: TokenMap): readonly string[] {
  return requiredTokenSpecs()
    .map((entry) => entry.name)
    .filter((name) => tokens[name] === undefined);
}

export function validateTokenMap(tokens: TokenMap): readonly ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  for (const name of Object.keys(tokens).sort()) {
    if (!isTokenName(name)) {
      issues.push(issue("invalid_token", `Invalid token name: ${name}`, name));
      continue;
    }
    const value = tokens[name];
    if (typeof value !== "string" || value.trim() === "") {
      issues.push(issue("invalid_value", "Token value cannot be blank", name));
      continue;
    }
    if (/[;{}<>\n\r]/.test(value)) {
      issues.push(
        issue(
          "invalid_value",
          "Token value contains unsafe CSS characters",
          name,
        ),
      );
    }
    const specEntry = tokenSpec(name);
    if (specEntry?.kind === TokenKind.COLOR && !/^#[0-9a-f]{6}$/.test(value)) {
      issues.push(
        issue("invalid_color", "Colors must be lowercase #rrggbb", name),
      );
    }
  }
  return issues;
}

export interface ThemeOptions {
  readonly id?: string;
  readonly name?: string;
  readonly density?: Density;
  readonly motion?: ThemeSpec["motion"];
  readonly description?: string;
  readonly builtin?: boolean;
  readonly version?: number;
}

export function themeSpec(
  seed: string,
  mode: ThemeMode,
  tokens: TokenMap,
  options: ThemeOptions = {},
): ThemeSpec {
  return {
    id: options.id ?? themeIdFor(seed, mode),
    name: options.name ?? `Derived ${mode} ${seed.toLowerCase()}`,
    mode,
    seed,
    tokens,
    density: options.density ?? Density.COMFORTABLE,
    motion: options.motion ?? "full",
    version: options.version ?? 1,
    description: options.description ?? "",
    builtin: options.builtin ?? false,
  };
}

export function buildTheme(
  seed: string,
  mode: ThemeMode,
  options: ThemeOptions = {},
): ThemeSpec {
  return themeSpec(seed, mode, buildTokens(seed, mode), options);
}

export function withTokens(theme: ThemeSpec, tokens: TokenMap): ThemeSpec {
  return { ...theme, tokens };
}

export function withDensity(theme: ThemeSpec, density: Density): ThemeSpec {
  return { ...theme, density };
}

export function withMotion(
  theme: ThemeSpec,
  motion: ThemeSpec["motion"],
): ThemeSpec {
  return { ...theme, motion };
}

export interface DensityMetrics {
  readonly rowHeight: number;
  readonly controlHeight: number;
  readonly spacingMultiplier: number;
  readonly fontScale: number;
}

export const DENSITY_METRICS: Readonly<Record<Density, DensityMetrics>> = {
  compact: {
    rowHeight: 28,
    controlHeight: 24,
    spacingMultiplier: 0.75,
    fontScale: 0.9375,
  },
  comfortable: {
    rowHeight: 36,
    controlHeight: 32,
    spacingMultiplier: 1,
    fontScale: 1,
  },
  spacious: {
    rowHeight: 44,
    controlHeight: 40,
    spacingMultiplier: 1.25,
    fontScale: 1.0625,
  },
};

export function densityOverrides(density: Density): TokenMap {
  const multiplier = DENSITY_METRICS[density].spacingMultiplier;
  const values: Record<string, string> = {};
  for (const [step, value] of SPACING_STEPS) {
    const scaled = Number.parseFloat(value) * multiplier;
    values[`spacing.${step}`] =
      `${Number.isInteger(scaled) ? scaled : Math.round(scaled * 100) / 100}px`;
  }
  return tokenMap(values);
}

export function densityProfile(density: Density) {
  const metrics = DENSITY_METRICS[density];
  return {
    density,
    rowHeight: metrics.rowHeight,
    controlHeight: metrics.controlHeight,
    spacingMultiplier: metrics.spacingMultiplier,
    fontScale: metrics.fontScale,
    overrides: densityOverrides(density),
  };
}

export function paletteOf(theme: ThemeSpec) {
  return derivePalette(theme.seed, theme.mode);
}

export function primaryColor(theme: ThemeSpec): string {
  return paletteColor(paletteOf(theme), "primary");
}
