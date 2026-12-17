/**
 * Shared vocabulary for the v6 theme and motion design system.
 *
 * These types mirror `redscribe.v6.theme.types` on the Python side: the same
 * token groups, semantic color roles, density modes and motion policies cross
 * the wire unchanged. Everything is a readonly interface so consumers cannot
 * mutate shared design-system state.
 */

export const TokenGroup = {
  COLOR: "color",
  SPACING: "spacing",
  RADIUS: "radius",
  TYPOGRAPHY: "typography",
  ELEVATION: "elevation",
  Z_INDEX: "z",
  MOTION: "motion",
} as const;
export type TokenGroup = (typeof TokenGroup)[keyof typeof TokenGroup];

export const TOKEN_GROUPS: readonly TokenGroup[] = [
  TokenGroup.COLOR,
  TokenGroup.SPACING,
  TokenGroup.RADIUS,
  TokenGroup.TYPOGRAPHY,
  TokenGroup.ELEVATION,
  TokenGroup.Z_INDEX,
  TokenGroup.MOTION,
];

export const TokenKind = {
  COLOR: "color",
  DIMENSION: "dimension",
  FONT_FAMILY: "font-family",
  FONT_SIZE: "font-size",
  FONT_WEIGHT: "font-weight",
  LINE_HEIGHT: "line-height",
  NUMBER: "number",
  INTEGER: "integer",
  SHADOW: "shadow",
  DURATION: "duration",
  EASING: "easing",
} as const;
export type TokenKind = (typeof TokenKind)[keyof typeof TokenKind];

export const ColorRole = {
  BACKGROUND: "background",
  SURFACE: "surface",
  SURFACE_RAISED: "surface-raised",
  SURFACE_SUNKEN: "surface-sunken",
  OVERLAY: "overlay",
  BORDER: "border",
  BORDER_STRONG: "border-strong",
  TEXT: "text",
  TEXT_MUTED: "text-muted",
  TEXT_INVERSE: "text-inverse",
  PRIMARY: "primary",
  PRIMARY_HOVER: "primary-hover",
  PRIMARY_CONTRAST: "primary-contrast",
  SECONDARY: "secondary",
  ACCENT: "accent",
  SUCCESS: "success",
  WARNING: "warning",
  DANGER: "danger",
  INFO: "info",
  FOCUS: "focus",
  SELECTION: "selection",
  SHADOW: "shadow",
} as const;
export type ColorRole = (typeof ColorRole)[keyof typeof ColorRole];

export const COLOR_ROLES: readonly ColorRole[] = Object.values(ColorRole);

export const ThemeMode = {
  LIGHT: "light",
  DARK: "dark",
} as const;
export type ThemeMode = (typeof ThemeMode)[keyof typeof ThemeMode];

export const Density = {
  COMPACT: "compact",
  COMFORTABLE: "comfortable",
  SPACIOUS: "spacious",
} as const;
export type Density = (typeof Density)[keyof typeof Density];

export const DENSITIES: readonly Density[] = [
  Density.COMPACT,
  Density.COMFORTABLE,
  Density.SPACIOUS,
];

export const MotionPolicy = {
  FULL: "full",
  SUBTLE: "subtle",
  OFF: "off",
} as const;
export type MotionPolicy = (typeof MotionPolicy)[keyof typeof MotionPolicy];

export const MOTION_POLICIES: readonly MotionPolicy[] = [
  MotionPolicy.FULL,
  MotionPolicy.SUBTLE,
  MotionPolicy.OFF,
];

export const MotionKind = {
  ENTER: "enter",
  EXIT: "exit",
  EMPHASIS: "emphasis",
  LAYOUT: "layout",
} as const;
export type MotionKind = (typeof MotionKind)[keyof typeof MotionKind];

export const Easing = {
  STANDARD: "standard",
  DECELERATE: "decelerate",
  ACCELERATE: "accelerate",
  EMPHASIS: "emphasis",
  LINEAR: "linear",
} as const;
export type Easing = (typeof Easing)[keyof typeof Easing];

export const WcagLevel = {
  AAA: "aaa",
  AA: "aa",
  AA_LARGE: "aa-large",
  FAIL: "fail",
} as const;
export type WcagLevel = (typeof WcagLevel)[keyof typeof WcagLevel];

export const ChangeKind = {
  ADDED: "added",
  REMOVED: "removed",
  CHANGED: "changed",
} as const;
export type ChangeKind = (typeof ChangeKind)[keyof typeof ChangeKind];

export const MANIFEST_SCHEMA = "redscribe.theme/1";
export const API_VERSION = "6.0";

export interface ValidationIssue {
  readonly code: string;
  readonly message: string;
  readonly path: string;
}

export interface TokenSpec {
  readonly name: string;
  readonly group: TokenGroup;
  readonly kind: TokenKind;
  readonly description: string;
  readonly required: boolean;
}

export interface Token {
  readonly name: string;
  readonly group: TokenGroup;
  readonly kind: TokenKind;
  readonly value: string;
  readonly description: string;
}

export type TokenMap = Readonly<Record<string, string>>;

export interface Swatch {
  readonly role: ColorRole;
  readonly name: string;
  readonly value: string;
}

export interface Palette {
  readonly seed: string;
  readonly mode: ThemeMode;
  readonly swatches: readonly Swatch[];
}

export interface ContrastSample {
  readonly pair: string;
  readonly foreground: string;
  readonly background: string;
  readonly ratio: number;
  readonly level: WcagLevel;
  readonly required: number;
  readonly largeText: boolean;
  readonly passed: boolean;
}

export interface ContrastReport {
  readonly samples: readonly ContrastSample[];
  readonly passed: boolean;
  readonly failures: readonly ContrastSample[];
  readonly worst: ContrastSample | null;
  readonly summary: string;
}

export interface DensityProfile {
  readonly density: Density;
  readonly rowHeight: number;
  readonly controlHeight: number;
  readonly spacingMultiplier: number;
  readonly fontScale: number;
  readonly overrides: TokenMap;
}

export interface TransitionSpec {
  readonly name: string;
  readonly kind: MotionKind;
  readonly durationMs: number;
  readonly easing: Easing;
  readonly reducedDurationMs: number;
  readonly description: string;
}

export interface ResolvedTransition {
  readonly name: string;
  readonly kind: MotionKind;
  readonly durationMs: number;
  readonly easing: Easing;
  readonly animate: boolean;
  readonly policy: MotionPolicy;
}

export interface MotionPlan {
  readonly policy: MotionPolicy;
  readonly scale: number;
  readonly transitions: readonly ResolvedTransition[];
}

export interface ThemeSpec {
  readonly id: string;
  readonly name: string;
  readonly mode: ThemeMode;
  readonly seed: string;
  readonly tokens: TokenMap;
  readonly density: Density;
  readonly motion: MotionPolicy;
  readonly version: number;
  readonly description: string;
  readonly builtin: boolean;
}

export interface TokenChange {
  readonly name: string;
  readonly kind: ChangeKind;
  readonly before: string;
  readonly after: string;
}

export interface ThemeDiff {
  readonly base: string;
  readonly target: string;
  readonly changes: readonly TokenChange[];
  readonly counts: Readonly<Record<ChangeKind, number>>;
  readonly identical: boolean;
}

export interface ThemeManifest {
  readonly schema: string;
  readonly id: string;
  readonly name: string;
  readonly mode: ThemeMode;
  readonly seed: string;
  readonly density: Density;
  readonly motion: MotionPolicy;
  readonly description: string;
  readonly tokens: TokenMap;
  readonly checksum: string;
}

export interface ThemeSummary {
  readonly id: string;
  readonly name: string;
  readonly mode: ThemeMode;
  readonly version: number;
  readonly tokenCount: number;
  readonly builtin: boolean;
}

const HEX_COLOR = /^#[0-9a-f]{6}$/;
const THEME_ID = /^[a-z][a-z0-9-]{0,63}$/;
const TOKEN_NAME = /^[a-z][a-z0-9]*(\.[a-z0-9-]+)+$/;

export function isHexColor(value: unknown): boolean {
  return typeof value === "string" && HEX_COLOR.test(value);
}

export function isThemeId(value: unknown): value is string {
  return typeof value === "string" && THEME_ID.test(value);
}

export function isTokenName(value: unknown): value is string {
  return typeof value === "string" && TOKEN_NAME.test(value);
}

export function normalizeHex(value: string): string {
  let text = value.trim().toLowerCase();
  if (text.startsWith("#")) text = text.slice(1);
  if (text.length === 3) {
    text = text
      .split("")
      .map((char) => char + char)
      .join("");
  }
  if (text.length !== 6 || /[^0-9a-f]/.test(text)) {
    throw new Error(`Invalid hex color: ${value}`);
  }
  return `#${text}`;
}

export function issue(
  code: string,
  message: string,
  path = "",
): ValidationIssue {
  return { code, message, path };
}

export function summarizeIssues(issues: readonly ValidationIssue[]): string {
  if (issues.length === 0) return "ok";
  return issues
    .map((entry) => `${entry.path || "$"}: ${entry.message}`)
    .join("; ");
}

export function isTokenGroup(value: unknown): value is TokenGroup {
  return (
    typeof value === "string" &&
    (TOKEN_GROUPS as readonly string[]).includes(value)
  );
}

export function isThemeMode(value: unknown): value is ThemeMode {
  return value === ThemeMode.LIGHT || value === ThemeMode.DARK;
}

export function isDensity(value: unknown): value is Density {
  return (
    typeof value === "string" &&
    (DENSITIES as readonly string[]).includes(value)
  );
}

export function isMotionPolicy(value: unknown): value is MotionPolicy {
  return (
    typeof value === "string" &&
    (MOTION_POLICIES as readonly string[]).includes(value)
  );
}

export function isColorRole(value: unknown): value is ColorRole {
  return (
    typeof value === "string" &&
    (COLOR_ROLES as readonly string[]).includes(value)
  );
}

export function tokenGroupFromName(name: string): TokenGroup | null {
  const prefix = name.split(".")[0];
  const mapping: Readonly<Record<string, TokenGroup>> = {
    color: TokenGroup.COLOR,
    spacing: TokenGroup.SPACING,
    radius: TokenGroup.RADIUS,
    typography: TokenGroup.TYPOGRAPHY,
    font: TokenGroup.TYPOGRAPHY,
    line: TokenGroup.TYPOGRAPHY,
    elevation: TokenGroup.ELEVATION,
    z: TokenGroup.Z_INDEX,
    motion: TokenGroup.MOTION,
    duration: TokenGroup.MOTION,
    easing: TokenGroup.MOTION,
  };
  return mapping[prefix] ?? null;
}

export function tokenKindFromValue(value: string): TokenKind {
  const text = value.trim();
  if (isHexColor(text)) return TokenKind.COLOR;
  if (text.endsWith("ms")) return TokenKind.DURATION;
  if (
    text.startsWith("cubic-bezier(") ||
    ["linear", "ease", "ease-in", "ease-out"].includes(text)
  ) {
    return TokenKind.EASING;
  }
  if (/(px|rem|em|%)$/.test(text)) return TokenKind.DIMENSION;
  if (/^-?\d+$/.test(text)) return TokenKind.INTEGER;
  if (/^-?\d+\.\d+$/.test(text)) return TokenKind.NUMBER;
  if (text.includes(" ") && /\d/.test(text)) return TokenKind.SHADOW;
  return TokenKind.FONT_FAMILY;
}

export function levelForRatio(ratio: number, largeText = false): WcagLevel {
  if (!Number.isFinite(ratio) || ratio < 1)
    throw new Error(`Invalid contrast ratio: ${ratio}`);
  if (ratio >= 7) return WcagLevel.AAA;
  if (ratio >= 4.5) return WcagLevel.AA;
  if (largeText && ratio >= 3) return WcagLevel.AA_LARGE;
  return WcagLevel.FAIL;
}

export function requiredRatio(level: WcagLevel): number {
  const ratios: Record<WcagLevel, number> = {
    [WcagLevel.AAA]: 7,
    [WcagLevel.AA]: 4.5,
    [WcagLevel.AA_LARGE]: 3,
    [WcagLevel.FAIL]: 1,
  };
  return ratios[level];
}

export function themeIdFor(seed: string, mode: ThemeMode): string {
  const slug = normalizeHex(seed).slice(1);
  return `theme-${mode}-${slug}`;
}

export function canonicalTokenEntries(
  tokens: TokenMap,
): readonly (readonly [string, string])[] {
  return Object.keys(tokens)
    .sort()
    .map((key) => [key, tokens[key]] as const);
}
