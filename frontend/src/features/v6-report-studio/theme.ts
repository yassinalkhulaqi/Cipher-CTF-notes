/**
 * Theme presets and print-safety analysis for the report studio.
 *
 * Contrast is computed with the WCAG 2.1 relative-luminance formula so a
 * theme can be audited without a browser. Palettes are plain `#rrggbb`
 * strings, which makes them safe to interpolate into CSS custom properties.
 */

import {
  HEX_COLOR_PATTERN,
  makePalette,
  makeSpacing,
  makeTypography,
  type ColorPalette,
  type Theme,
} from "./types";

export const DEFAULT_THEME_ID = "print-classic";

export interface ContrastPair {
  readonly label: string;
  readonly foreground: string;
  readonly background: string;
  readonly ratio: number;
  readonly level: "AAA" | "AA" | "AA Large" | "Fail";
  readonly pass: boolean;
}

export function hexToRgb(hex: string): [number, number, number] {
  const normalized = hex.trim().toLowerCase();
  if (!HEX_COLOR_PATTERN.test(normalized)) {
    throw new Error(`Invalid hex color: ${hex}`);
  }
  return [
    Number.parseInt(normalized.slice(1, 3), 16),
    Number.parseInt(normalized.slice(3, 5), 16),
    Number.parseInt(normalized.slice(5, 7), 16),
  ];
}

export function channelLuminance(channel: number): number {
  const ratio = channel / 255;
  return ratio <= 0.04045 ? ratio / 12.92 : ((ratio + 0.055) / 1.055) ** 2.4;
}

export function relativeLuminance(hex: string): number {
  const [red, green, blue] = hexToRgb(hex);
  return (
    0.2126 * channelLuminance(red) +
    0.7152 * channelLuminance(green) +
    0.0722 * channelLuminance(blue)
  );
}

export function contrastRatio(foreground: string, background: string): number {
  const first = relativeLuminance(foreground);
  const second = relativeLuminance(background);
  const lighter = Math.max(first, second);
  const darker = Math.min(first, second);
  return (lighter + 0.05) / (darker + 0.05);
}

export function contrastLevel(
  ratio: number,
  largeText = false,
): ContrastPair["level"] {
  if (ratio >= 7) return "AAA";
  if (ratio >= 4.5) return "AA";
  if (ratio >= 3 && largeText) return "AA Large";
  return "Fail";
}

export function contrastPair(
  label: string,
  foreground: string,
  background: string,
  largeText = false,
): ContrastPair {
  const ratio = Math.round(contrastRatio(foreground, background) * 100) / 100;
  const level = contrastLevel(ratio, largeText);
  return {
    label,
    foreground,
    background,
    ratio,
    level,
    pass: level !== "Fail",
  };
}

export function paletteContrastPairs(
  palette: ColorPalette,
): readonly ContrastPair[] {
  return [
    contrastPair("Ink on surface", palette.ink, palette.surface),
    contrastPair("Muted on surface", palette.muted, palette.surface),
    contrastPair("Accent on surface", palette.accent, palette.surface),
    contrastPair("Ink on cover", palette.ink, palette.coverBackground),
    contrastPair(
      "Code ink on code background",
      palette.codeInk,
      palette.codeBackground,
    ),
    contrastPair("Danger on surface", palette.danger, palette.surface),
    contrastPair("Success on surface", palette.success, palette.surface),
    contrastPair("Warning on surface", palette.warning, palette.surface),
  ];
}

export function themeContrastPairs(theme: Theme): readonly ContrastPair[] {
  return paletteContrastPairs(theme.palette);
}

export function isPrintSafe(theme: Theme, minimumRatio = 4.5): boolean {
  return themeContrastPairs(theme).every((pair) => pair.ratio >= minimumRatio);
}

export function themeCssVariables(theme: Theme): Record<string, string> {
  const palette = theme.palette;
  return {
    "--rs-color-ink": palette.ink,
    "--rs-color-muted": palette.muted,
    "--rs-color-accent": palette.accent,
    "--rs-color-rule": palette.rule,
    "--rs-color-surface": palette.surface,
    "--rs-color-cover": palette.coverBackground,
    "--rs-color-code-background": palette.codeBackground,
    "--rs-color-code-ink": palette.codeInk,
    "--rs-color-success": palette.success,
    "--rs-color-warning": palette.warning,
    "--rs-color-danger": palette.danger,
    "--rs-font-body": `${theme.typography.body.size}pt`,
    "--rs-font-code": `${theme.typography.code.size}pt`,
    "--rs-leading-body": String(theme.typography.body.lineHeight),
    "--rs-space-unit": `${theme.spacing.unit}pt`,
    "--rs-space-block": `${theme.spacing.blockGap}pt`,
    "--rs-space-section": `${theme.spacing.sectionGap}pt`,
  };
}

export function makeTheme(
  overrides: Partial<Theme> & { id: string; name: string },
): Theme {
  return {
    description: "",
    typography: makeTypography(),
    palette: makePalette(),
    spacing: makeSpacing(),
    monochrome: false,
    printSafe: true,
    ...overrides,
  };
}

export const PRINT_CLASSIC: Theme = makeTheme({
  id: "print-classic",
  name: "Print classic",
  description: "Warm ink on paper white with a navy accent.",
});

export const PRINT_MONO: Theme = makeTheme({
  id: "print-mono",
  name: "Print mono",
  description: "High-contrast monochrome for photocopy-safe output.",
  typography: makeTypography({
    heading1: makeTypography().heading1,
    table: makeTypography({
      table: { size: 9, lineHeight: 1.35, weight: 400, letterSpacing: 0 },
    }).table,
  }),
  palette: makePalette({
    ink: "#000000",
    muted: "#3d3d3d",
    accent: "#000000",
    rule: "#8a8a8a",
    surface: "#ffffff",
    coverBackground: "#ffffff",
    codeBackground: "#f0f0f0",
    codeInk: "#000000",
    success: "#000000",
    warning: "#3d3d3d",
    danger: "#000000",
  }),
  spacing: makeSpacing({ blockGap: 7, sectionGap: 14 }),
  monochrome: true,
});

export const PRINT_CONTRAST: Theme = makeTheme({
  id: "print-contrast",
  name: "Print contrast",
  description: "Large type and deep colors for accessibility-first printing.",
  typography: makeTypography({
    body: { size: 12, lineHeight: 1.6, weight: 400, letterSpacing: 0 },
    heading1: { size: 24, lineHeight: 1.25, weight: 800, letterSpacing: 0 },
    heading2: { size: 18, lineHeight: 1.3, weight: 700, letterSpacing: 0 },
    heading3: { size: 14.5, lineHeight: 1.35, weight: 700, letterSpacing: 0 },
    caption: { size: 10, lineHeight: 1.35, weight: 400, letterSpacing: 0 },
    code: { size: 10, lineHeight: 1.4, weight: 400, letterSpacing: 0 },
    table: { size: 10.5, lineHeight: 1.4, weight: 400, letterSpacing: 0 },
  }),
  palette: makePalette({
    ink: "#0b0b0b",
    muted: "#333333",
    accent: "#003a70",
    rule: "#5c5c5c",
    codeBackground: "#eef1f4",
    codeInk: "#0b0b0b",
    success: "#0d4d26",
    warning: "#5c3d00",
    danger: "#7d0d1d",
  }),
  spacing: makeSpacing({ unit: 5, blockGap: 10, sectionGap: 20 }),
});

export const PRINT_THEMES: readonly Theme[] = [
  PRINT_CLASSIC,
  PRINT_MONO,
  PRINT_CONTRAST,
];

export const THEME_IDS: readonly string[] = PRINT_THEMES.map(
  (theme) => theme.id,
);

export function themeById(
  id: string,
  themes: readonly Theme[] = PRINT_THEMES,
): Theme {
  const theme = themes.find((entry) => entry.id === id);
  if (theme === undefined) {
    throw new Error(`Unknown theme: ${id}`);
  }
  return theme;
}

export function defaultTheme(): Theme {
  return themeById(DEFAULT_THEME_ID);
}

export function themeSwatches(theme: Theme): readonly string[] {
  const palette = theme.palette;
  return [
    palette.surface,
    palette.ink,
    palette.accent,
    palette.coverBackground,
    palette.codeBackground,
    palette.rule,
    palette.danger,
  ];
}

export function themeContrastGrade(
  theme: Theme,
): "AAA" | "AA" | "AA Large" | "Fail" {
  const pairs = themeContrastPairs(theme);
  if (pairs.every((pair) => pair.level === "AAA")) return "AAA";
  if (pairs.every((pair) => pair.level === "AA" || pair.level === "AAA"))
    return "AA";
  if (pairs.every((pair) => pair.pass)) return "AA Large";
  return "Fail";
}
