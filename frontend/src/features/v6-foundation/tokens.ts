import {
  DEFAULT_PREFERENCE,
  Density,
  MotionPolicy,
  ThemeName,
  clampScale,
  type ContrastPair,
  type Density as DensityType,
  type Preference,
  type ThemeName as ThemeNameType,
  type TokenDefinition,
  type TokenGroup,
  type TokenMap,
} from "./types";

export type Rgb = readonly [number, number, number];

export interface Palette {
  bg: string;
  surface: string;
  surface2: string;
  surface3: string;
  text: string;
  muted: string;
  faint: string;
  accent: string;
  success: string;
  warning: string;
  danger: string;
  info: string;
  border: string;
  borderStrong: string;
  focus: string;
  overlay: string;
  selected: string;
  shadow: string;
  header: string;
  rail: string;
}

export interface DensityMetrics {
  rowHeight: number;
  gap: number;
  padding: number;
  controlHeight: number;
  headerHeight: number;
  railWidth: number;
  sidebarWidth: number;
}

export interface LayoutMetrics {
  header: string;
  rail: string;
  sidebar: string;
  row: string;
  gap: string;
  contentMax: string;
  drawer: string;
}

export interface TokenDiff {
  added: string[];
  removed: string[];
  changed: string[];
}

export const V6_PREFIX = "--v6-";
export const HEX_DIGITS = "0123456789abcdef";

export const PALETTES: Record<ThemeNameType, Palette> = {
  [ThemeName.LIGHT]: {
    bg: "#f4f1ea",
    surface: "#fffdf8",
    surface2: "#eeebe2",
    surface3: "#e2ddd1",
    text: "#1c1a18",
    muted: "#57524b",
    faint: "#8a8377",
    accent: "#5138c4",
    success: "#1d7550",
    warning: "#9a5a00",
    danger: "#ad2d2d",
    info: "#1a6086",
    border: "#d8d1c4",
    borderStrong: "#b6ad9d",
    focus: "#5138c4",
    overlay: "#ffffff",
    selected: "#e7e1fb",
    shadow: "#2a241d",
    header: "#fbf9f3",
    rail: "#ebe6db",
  },
  [ThemeName.DARK]: {
    bg: "#101116",
    surface: "#181a22",
    surface2: "#21242e",
    surface3: "#2b2f3b",
    text: "#eef0f6",
    muted: "#aab1c0",
    faint: "#7a8394",
    accent: "#9d8cff",
    success: "#62d29f",
    warning: "#efb45c",
    danger: "#ff7f7f",
    info: "#6cc2f0",
    border: "#333947",
    borderStrong: "#4c5465",
    focus: "#9d8cff",
    overlay: "#20232d",
    selected: "#312c4d",
    shadow: "#000000",
    header: "#151720",
    rail: "#1c1f28",
  },
  [ThemeName.SLATE]: {
    bg: "#131a1d",
    surface: "#1b2529",
    surface2: "#243136",
    surface3: "#2e3d43",
    text: "#e4eef0",
    muted: "#a3b5ba",
    faint: "#748a90",
    accent: "#54c8bb",
    success: "#5ed39d",
    warning: "#e9bf68",
    danger: "#f4837c",
    info: "#72b8e6",
    border: "#304248",
    borderStrong: "#476068",
    focus: "#54c8bb",
    overlay: "#223036",
    selected: "#1f4242",
    shadow: "#050a0c",
    header: "#182125",
    rail: "#1f2b30",
  },
  [ThemeName.CONTRAST]: {
    bg: "#000000",
    surface: "#0a0a0a",
    surface2: "#141414",
    surface3: "#1f1f1f",
    text: "#ffffff",
    muted: "#ffffff",
    faint: "#e8e8e8",
    accent: "#ffdd4a",
    success: "#66ff9f",
    warning: "#ffcf47",
    danger: "#ff6b6b",
    info: "#7fd4ff",
    border: "#ffffff",
    borderStrong: "#ffffff",
    focus: "#ffdd4a",
    overlay: "#101010",
    selected: "#3a3300",
    shadow: "#000000",
    header: "#050505",
    rail: "#0d0d0d",
  },
};

export function parseHex(value: string): Rgb {
  const raw = value.trim().replace(/^#/, "");
  const expanded =
    raw.length === 3
      ? raw
          .split("")
          .map((char) => char + char)
          .join("")
      : raw;
  if (expanded.length !== 6 || /[^0-9a-f]/i.test(expanded)) {
    throw new Error(`Invalid hex color: ${value}`);
  }
  return [
    Number.parseInt(expanded.slice(0, 2), 16),
    Number.parseInt(expanded.slice(2, 4), 16),
    Number.parseInt(expanded.slice(4, 6), 16),
  ];
}

export function formatHex(rgb: Rgb): string {
  return `#${rgb
    .map((channel) => {
      const bounded = Math.min(255, Math.max(0, Math.round(channel)));
      return HEX_DIGITS[bounded >> 4] + HEX_DIGITS[bounded & 15];
    })
    .join("")}`;
}

export function mix(first: string, second: string, weight: number): string {
  const amount = Math.min(1, Math.max(0, weight));
  const left = parseHex(first);
  const right = parseHex(second);
  return formatHex([
    left[0] * (1 - amount) + right[0] * amount,
    left[1] * (1 - amount) + right[1] * amount,
    left[2] * (1 - amount) + right[2] * amount,
  ]);
}

export function lighten(color: string, amount: number): string {
  return mix(color, "#ffffff", amount);
}

export function darken(color: string, amount: number): string {
  return mix(color, "#000000", amount);
}

export function saturate(color: string, amount: number): string {
  const [red, green, blue] = parseHex(color);
  const gray = 0.2126 * red + 0.7152 * green + 0.0722 * blue;
  const factor = Math.min(2, Math.max(0, amount));
  return formatHex([
    gray + (red - gray) * factor,
    gray + (green - gray) * factor,
    gray + (blue - gray) * factor,
  ]);
}

export function complement(color: string): string {
  const [red, green, blue] = parseHex(color);
  return formatHex([255 - red, 255 - green, 255 - blue]);
}

export function toRgba(color: string, alpha: number): string {
  const [red, green, blue] = parseHex(color);
  const bounded = Math.min(1, Math.max(0, alpha));
  return `rgba(${red}, ${green}, ${blue}, ${bounded.toFixed(3)})`;
}

export function isDarkColor(color: string): boolean {
  return relativeLuminance(color) < 0.35;
}

export function isDarkTheme(theme: ThemeNameType): boolean {
  return theme !== ThemeName.LIGHT;
}

function linearize(channel: number): number {
  const value = channel / 255;
  return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
}

export function relativeLuminance(color: string): number {
  const [red, green, blue] = parseHex(color).map(linearize);
  return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
}

export function contrastRatio(first: string, second: string): number {
  const left = relativeLuminance(first);
  const right = relativeLuminance(second);
  return (Math.max(left, right) + 0.05) / (Math.min(left, right) + 0.05);
}

export function wcagLevel(ratio: number, large = false): ContrastPair["level"] {
  if (ratio >= (large ? 4.5 : 7)) return "AAA";
  if (ratio >= (large ? 3 : 4.5)) return "AA";
  if (ratio >= 3) return "AA Large";
  return "Fail";
}

export function meetsAA(ratio: number, large = false): boolean {
  return ratio >= (large ? 3 : 4.5);
}

export function meetsAAA(ratio: number, large = false): boolean {
  return ratio >= (large ? 4.5 : 7);
}

export function accessibleTextOn(background: string): string {
  return contrastRatio("#ffffff", background) >=
    contrastRatio("#000000", background)
    ? "#ffffff"
    : "#000000";
}

export function bestContrast(
  background: string,
  candidates: readonly string[],
): string {
  return candidates.reduce((best, candidate) =>
    contrastRatio(candidate, background) > contrastRatio(best, background)
      ? candidate
      : best,
  );
}

export function paletteFor(
  theme: ThemeNameType,
  highContrast = false,
): Palette {
  const base = PALETTES[theme];
  if (!highContrast) return { ...base };
  const dark = isDarkTheme(theme);
  return {
    ...base,
    bg: dark ? "#000000" : "#ffffff",
    surface: dark ? "#050505" : "#ffffff",
    surface2: dark ? "#101010" : "#f2f2f2",
    surface3: dark ? "#1a1a1a" : "#e4e4e4",
    text: dark ? "#ffffff" : "#000000",
    muted: dark ? "#ffffff" : "#0a0a0a",
    faint: dark ? "#eeeeee" : "#1a1a1a",
    border: dark ? "#ffffff" : "#000000",
    borderStrong: dark ? "#ffffff" : "#000000",
    accent: dark ? "#ffdd4a" : "#3d1fa8",
    focus: dark ? "#ffdd4a" : "#3d1fa8",
  };
}

export function densityMetrics(
  density: DensityType,
  scale = 1,
): DensityMetrics {
  const factor = clampScale(scale);
  const base: Record<
    DensityType,
    Omit<DensityMetrics, "railWidth" | "sidebarWidth">
  > = {
    [Density.COMPACT]: {
      rowHeight: 28,
      gap: 4,
      padding: 6,
      controlHeight: 28,
      headerHeight: 40,
    },
    [Density.COMFORTABLE]: {
      rowHeight: 36,
      gap: 8,
      padding: 10,
      controlHeight: 34,
      headerHeight: 48,
    },
    [Density.SPACIOUS]: {
      rowHeight: 46,
      gap: 12,
      padding: 16,
      controlHeight: 42,
      headerHeight: 56,
    },
  };
  const chosen = base[density];
  return {
    rowHeight: Math.round(chosen.rowHeight * factor),
    gap: Math.round(chosen.gap * factor),
    padding: Math.round(chosen.padding * factor),
    controlHeight: Math.round(chosen.controlHeight * factor),
    headerHeight: Math.round(chosen.headerHeight * factor),
    railWidth: Math.round(56 * factor),
    sidebarWidth: Math.round(256 * factor),
  };
}

export function motionFactor(policy: MotionPolicy | string): number {
  if (policy === MotionPolicy.REDUCED) return 0.25;
  if (policy === MotionPolicy.FULL) return 1;
  return 0.6;
}

export function durationFor(
  milliseconds: number,
  preference: Preference,
): string {
  const explicit = preference.reducedMotion
    ? 0.15
    : motionFactor(preference.motion);
  return `${Math.max(0, Math.round(milliseconds * explicit))}ms`;
}

export function typeSize(name: string, scale = 1): string {
  const sizes: Record<string, number> = {
    "2xs": 10,
    xs: 11,
    sm: 12,
    md: 13,
    lg: 15,
    xl: 18,
    "2xl": 24,
    "3xl": 32,
    "4xl": 42,
  };
  return `${Math.round((sizes[name] ?? 13) * clampScale(scale))}px`;
}

export function spacingAt(step: number, scale = 1): string {
  return `${Math.round(4 * clampScale(scale) * step)}px`;
}

export function lineHeightFor(sizePx: number): string {
  return `${Math.round(sizePx * 1.45)}px`;
}

export function layoutMetrics(preference: Preference): LayoutMetrics {
  const metrics = densityMetrics(preference.density, preference.scale);
  const scale = clampScale(preference.scale);
  return {
    header: `${metrics.headerHeight}px`,
    rail: `${metrics.railWidth}px`,
    sidebar: `${metrics.sidebarWidth}px`,
    row: `${metrics.rowHeight}px`,
    gap: `${metrics.gap}px`,
    contentMax: `${Math.round(1440 * scale)}px`,
    drawer: `${Math.round(520 * scale)}px`,
  };
}

export function softColor(
  color: string,
  surface: string,
  amount = 0.86,
): string {
  return mix(color, surface, amount);
}

export function focusRing(color: string, width = 2): string {
  return `0 0 0 ${Math.max(1, Math.round(width))}px ${toRgba(color, 0.5)}`;
}

export function shadowFor(
  color: string,
  size: "sm" | "md" | "lg" = "md",
): string {
  const presets: Record<"sm" | "md" | "lg", [number, number, number, number]> =
    {
      sm: [0, 1, 2, 0.16],
      md: [0, 8, 22, 0.22],
      lg: [0, 20, 52, 0.3],
    };
  const [x, y, blur, alpha] = presets[size];
  return `${x}px ${y}px ${blur}px ${toRgba(color, alpha)}`;
}

function colorTokens(preference: Preference): TokenDefinition[] {
  const palette = paletteFor(preference.theme, preference.highContrast);
  const roles: [string, string][] = [
    ["color-bg", palette.bg],
    ["color-surface", palette.surface],
    ["color-surface-2", palette.surface2],
    ["color-surface-3", palette.surface3],
    ["color-text", palette.text],
    ["color-muted", palette.muted],
    ["color-faint", palette.faint],
    ["color-accent", palette.accent],
    ["color-accent-strong", darken(palette.accent, 0.12)],
    ["color-accent-soft", softColor(palette.accent, palette.surface)],
    ["color-success", palette.success],
    ["color-success-soft", softColor(palette.success, palette.surface)],
    ["color-warning", palette.warning],
    ["color-warning-soft", softColor(palette.warning, palette.surface)],
    ["color-danger", palette.danger],
    ["color-danger-soft", softColor(palette.danger, palette.surface)],
    ["color-info", palette.info],
    ["color-info-soft", softColor(palette.info, palette.surface)],
    ["color-border", palette.border],
    ["color-border-strong", palette.borderStrong],
    ["color-focus", palette.focus],
    ["color-overlay", palette.overlay],
    ["color-selected", palette.selected],
    ["color-header", palette.header],
    ["color-rail", palette.rail],
    ["color-shadow", palette.shadow],
  ];
  return roles.map(([name, value]) => ({
    name,
    value,
    group: "color" as const,
  }));
}

function spaceTokens(preference: Preference): TokenDefinition[] {
  return Array.from({ length: 13 }, (_, index) => ({
    name: `space-${index}`,
    value: spacingAt(index, preference.scale),
    group: "space" as const,
  }));
}

function typeTokens(preference: Preference): TokenDefinition[] {
  const names = ["2xs", "xs", "sm", "md", "lg", "xl", "2xl", "3xl", "4xl"];
  return [
    ...names.map((name) => ({
      name: `text-${name}`,
      value: typeSize(name, preference.scale),
      group: "type" as const,
    })),
    {
      name: "font-ui",
      value: "Inter, ui-sans-serif, system-ui, -apple-system, sans-serif",
      group: "type" as const,
    },
    {
      name: "font-mono",
      value: "'JetBrains Mono', ui-monospace, SFMono-Regular, monospace",
      group: "type" as const,
    },
    {
      name: "leading-tight",
      value: "1.2",
      group: "type" as const,
    },
    {
      name: "leading-normal",
      value: "1.45",
      group: "type" as const,
    },
    {
      name: "leading-relaxed",
      value: "1.65",
      group: "type" as const,
    },
  ];
}

function shapeTokens(): TokenDefinition[] {
  const groups: [TokenGroup, [string, string][]][] = [
    [
      "radius",
      [
        ["radius-none", "0px"],
        ["radius-xs", "3px"],
        ["radius-sm", "6px"],
        ["radius-md", "10px"],
        ["radius-lg", "16px"],
        ["radius-xl", "24px"],
        ["radius-pill", "999px"],
      ],
    ],
    [
      "border",
      [
        ["border-hairline", "1px"],
        ["border-thick", "2px"],
        ["focus-width", "2px"],
        ["divider-width", "1px"],
      ],
    ],
    [
      "z-index",
      [
        ["z-base", "0"],
        ["z-raised", "10"],
        ["z-sticky", "100"],
        ["z-drawer", "400"],
        ["z-modal", "500"],
        ["z-toast", "600"],
        ["z-tooltip", "700"],
      ],
    ],
  ];
  return groups.flatMap(([group, entries]) =>
    entries.map(([name, value]) => ({ name, value, group })),
  );
}

function elevationTokens(preference: Preference): TokenDefinition[] {
  const palette = paletteFor(preference.theme, preference.highContrast);
  return [
    {
      name: "shadow-sm",
      value: shadowFor(palette.shadow, "sm"),
      group: "elevation",
    },
    {
      name: "shadow-md",
      value: shadowFor(palette.shadow, "md"),
      group: "elevation",
    },
    {
      name: "shadow-lg",
      value: shadowFor(palette.shadow, "lg"),
      group: "elevation",
    },
    {
      name: "shadow-focus",
      value: focusRing(palette.focus),
      group: "elevation",
    },
  ];
}

function motionTokens(preference: Preference): TokenDefinition[] {
  const durations: [string, number][] = [
    ["instant", 60],
    ["fast", 120],
    ["medium", 220],
    ["slow", 380],
    ["page", 520],
  ];
  return [
    ...durations.map(([name, ms]) => ({
      name: `duration-${name}`,
      value: durationFor(ms, preference),
      group: "motion" as const,
    })),
    {
      name: "ease-standard",
      value: "cubic-bezier(0.2, 0, 0, 1)",
      group: "motion" as const,
    },
    {
      name: "ease-emphasis",
      value: "cubic-bezier(0.34, 1.4, 0.64, 1)",
      group: "motion" as const,
    },
    {
      name: "ease-linear",
      value: "linear",
      group: "motion" as const,
    },
  ];
}

function layoutTokenDefinitions(preference: Preference): TokenDefinition[] {
  const metrics = densityMetrics(preference.density, preference.scale);
  const layout = layoutMetrics(preference);
  const entries: [string, string][] = [
    ["layout-header", layout.header],
    ["layout-rail", layout.rail],
    ["layout-sidebar", layout.sidebar],
    ["layout-row", layout.row],
    ["layout-gap", layout.gap],
    ["layout-padding", `${metrics.padding}px`],
    ["layout-control", `${metrics.controlHeight}px`],
    ["layout-content-max", layout.contentMax],
    ["layout-drawer", layout.drawer],
  ];
  return entries.map(([name, value]) => ({
    name,
    value,
    group: "layout" as const,
  }));
}

export function buildTokenSet(preference: Preference): TokenDefinition[] {
  return [
    ...colorTokens(preference),
    ...spaceTokens(preference),
    ...typeTokens(preference),
    ...shapeTokens(),
    ...elevationTokens(preference),
    ...motionTokens(preference),
    ...layoutTokenDefinitions(preference),
  ].sort((left, right) => left.name.localeCompare(right.name));
}

export function tokenMap(preference: Preference): TokenMap {
  const result: TokenMap = {};
  for (const token of buildTokenSet(preference)) {
    result[`${V6_PREFIX}${token.name}`] = token.value;
  }
  return result;
}

export function tokenNames(): string[] {
  const names = new Set<string>();
  for (const theme of Object.values(ThemeName)) {
    for (const density of Object.values(Density)) {
      for (const motion of Object.values(MotionPolicy)) {
        const preference: Preference = {
          ...DEFAULT_PREFERENCE,
          theme,
          density,
          motion,
        };
        for (const token of buildTokenSet(preference)) names.add(token.name);
      }
    }
  }
  return [...names].sort();
}

export function tokenValue(
  preference: Preference,
  name: string,
): string | null {
  return tokenMap(preference)[`${V6_PREFIX}${name}`] ?? null;
}

export function findToken(
  preference: Preference,
  name: string,
): TokenDefinition | null {
  return buildTokenSet(preference).find((token) => token.name === name) ?? null;
}

export function groupTokens(
  preference: Preference,
): Record<TokenGroup, TokenDefinition[]> {
  const groups: Record<TokenGroup, TokenDefinition[]> = {
    color: [],
    space: [],
    type: [],
    radius: [],
    border: [],
    elevation: [],
    motion: [],
    layout: [],
    "z-index": [],
  };
  for (const token of buildTokenSet(preference))
    groups[token.group].push(token);
  return groups;
}

export function countByGroup(preference: Preference): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const token of buildTokenSet(preference)) {
    counts[token.group] = (counts[token.group] ?? 0) + 1;
  }
  return counts;
}

export function mergeTokenMaps(...maps: readonly TokenMap[]): TokenMap {
  return Object.assign({}, ...maps);
}

export function tokenDiff(before: TokenMap, after: TokenMap): TokenDiff {
  const beforeKeys = Object.keys(before);
  const afterKeys = Object.keys(after);
  return {
    added: afterKeys.filter((key) => !(key in before)).sort(),
    removed: beforeKeys.filter((key) => !(key in after)).sort(),
    changed: afterKeys
      .filter((key) => key in before && before[key] !== after[key])
      .sort(),
  };
}

export function cssVariables(
  preference: Preference,
  selector = ":root",
): string {
  const lines = [`${selector} {`];
  for (const [name, value] of Object.entries(tokenMap(preference))) {
    lines.push(`  ${name}: ${value};`);
  }
  lines.push("}");
  return lines.join("\n");
}

export function cssVariableBlock(preference: Preference): string {
  const tokens = buildTokenSet(preference);
  return tokens
    .map((token) => `var(${V6_PREFIX}${token.name}, ${token.value})`)
    .join(" ");
}

export function applyTokens(
  element: HTMLElement,
  preference: Preference,
): void {
  for (const [name, value] of Object.entries(tokenMap(preference))) {
    element.style.setProperty(name, value);
  }
  element.setAttribute("data-v6-theme", preference.theme);
  element.setAttribute("data-v6-density", preference.density);
  element.setAttribute("dir", preference.direction);
}

export function clearTokens(element: HTMLElement): void {
  for (const name of tokenNames()) {
    element.style.removeProperty(`${V6_PREFIX}${name}`);
  }
  element.removeAttribute("data-v6-theme");
  element.removeAttribute("data-v6-density");
  element.removeAttribute("dir");
}

export function contrastReport(
  preference: Preference,
  pairs?: readonly [string, string, string][],
): ContrastPair[] {
  const palette = paletteFor(preference.theme, preference.highContrast);
  const defaults: [string, string, string][] = [
    ["text/surface", palette.text, palette.surface],
    ["muted/surface", palette.muted, palette.surface],
    ["faint/surface", palette.faint, palette.surface],
    ["accent/surface", palette.accent, palette.surface],
    ["success/surface", palette.success, palette.surface],
    ["warning/surface", palette.warning, palette.surface],
    ["danger/surface", palette.danger, palette.surface],
    ["info/surface", palette.info, palette.surface],
    ["text/surface-2", palette.text, palette.surface2],
    ["text/surface-3", palette.text, palette.surface3],
    ["focus/header", palette.focus, palette.header],
  ];
  return (pairs ?? defaults).map(([label, foreground, background]) => {
    const ratio = contrastRatio(foreground, background);
    const level = wcagLevel(ratio);
    return {
      label,
      foreground,
      background,
      ratio,
      level,
      pass: meetsAA(ratio),
    };
  });
}

export function contrastSummary(preference: Preference): string {
  const report = contrastReport(preference);
  const passing = report.filter((pair) => pair.pass).length;
  return `${passing}/${report.length} pairs pass AA`;
}

export function worstPair(preference: Preference): ContrastPair {
  return contrastReport(preference).reduce((worst, pair) =>
    pair.ratio < worst.ratio ? pair : worst,
  );
}

export function analyzePalette(theme: ThemeNameType): {
  theme: ThemeNameType;
  dark: boolean;
  accentOnSurface: number;
  textOnSurface: number;
  borderOnSurface: number;
} {
  const palette = PALETTES[theme];
  return {
    theme,
    dark: isDarkTheme(theme),
    accentOnSurface: contrastRatio(palette.accent, palette.surface),
    textOnSurface: contrastRatio(palette.text, palette.surface),
    borderOnSurface: contrastRatio(palette.border, palette.surface),
  };
}

export function describeToken(token: TokenDefinition): string {
  return `${V6_PREFIX}${token.name}: ${token.value} (${token.group})`;
}

export function isTokenName(name: string): boolean {
  return tokenNames().includes(name);
}

export function colorRoleNames(): string[] {
  return Object.keys(PALETTES[ThemeName.DARK]);
}

export function scaleTokenValue(
  token: TokenDefinition,
  factor: number,
): string {
  const match = token.value.match(/^(-?\d+(?:\.\d+)?)(px|ms|rem)$/);
  if (match === null) return token.value;
  const amount = Number.parseFloat(match[1]) * factor;
  const rounded = Number.isInteger(amount) ? String(amount) : amount.toFixed(2);
  return `${rounded}${match[2]}`;
}

export function scaledTokenMap(
  preference: Preference,
  factor: number,
): TokenMap {
  const result: TokenMap = {};
  for (const token of buildTokenSet(preference)) {
    result[`${V6_PREFIX}${token.name}`] = scaleTokenValue(token, factor);
  }
  return result;
}

export function activeTheme(preference: Preference): ThemeNameType {
  return preference.highContrast ? ThemeName.CONTRAST : preference.theme;
}

export function themeSwatch(theme: ThemeNameType): string {
  const palette = PALETTES[theme];
  return `${palette.bg} ${palette.surface} ${palette.accent}`;
}

export function prefersReducedMotion(preference: Preference): boolean {
  return preference.reducedMotion || preference.motion === MotionPolicy.REDUCED;
}

export function densityLabel(density: DensityType): string {
  const labels: Record<DensityType, string> = {
    [Density.COMPACT]: "Compact",
    [Density.COMFORTABLE]: "Comfortable",
    [Density.SPACIOUS]: "Spacious",
  };
  return labels[density];
}

export function motionLabel(policy: MotionPolicy | string): string {
  if (policy === MotionPolicy.REDUCED) return "Reduced";
  if (policy === MotionPolicy.FULL) return "Full";
  return "Normal";
}
