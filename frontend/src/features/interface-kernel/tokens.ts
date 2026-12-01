/** Design-token engine for the v5 interface. */

import {
  DENSITY_META,
  THEME_META,
  clampScale,
  type ContrastPair,
  type Preference,
  type ThemeName,
  type TokenDefinition,
  type TokenGroup,
  type TokenMap,
} from "./types";

export type Rgb = readonly [number, number, number];

const HEX_DIGITS = "0123456789abcdef";

const PALETTES: Record<ThemeName, Record<string, string>> = {
  light: {
    bg: "#f5f3ee",
    surface: "#fffdf9",
    surface2: "#efece4",
    surface3: "#e5e0d5",
    text: "#1e1c1a",
    muted: "#5c5750",
    faint: "#8b8579",
    accent: "#4b3bc5",
    success: "#1d7a52",
    warning: "#9a5b00",
    danger: "#b32d2e",
    info: "#1d6489",
    border: "#d8d2c6",
    borderStrong: "#b9b1a2",
    focus: "#4b3bc5",
  },
  graphite: {
    bg: "#111318",
    surface: "#191c23",
    surface2: "#22262f",
    surface3: "#2c313c",
    text: "#eef1f7",
    muted: "#aab2c2",
    faint: "#7b8496",
    accent: "#9d8cff",
    success: "#5fd6a1",
    warning: "#f0b45c",
    danger: "#ff7b7b",
    info: "#6cc4f5",
    border: "#343a47",
    borderStrong: "#4b5364",
    focus: "#9d8cff",
  },
  ocean: {
    bg: "#081a24",
    surface: "#0d2634",
    surface2: "#123344",
    surface3: "#194154",
    text: "#e6f5fb",
    muted: "#a8c7d6",
    faint: "#7599ab",
    accent: "#57d6c4",
    success: "#5ee0a0",
    warning: "#f4c45d",
    danger: "#ff8080",
    info: "#62bdf0",
    border: "#1d4353",
    borderStrong: "#2c5b6e",
    focus: "#57d6c4",
  },
  ember: {
    bg: "#1b1210",
    surface: "#281a17",
    surface2: "#35221d",
    surface3: "#442c24",
    text: "#fbede7",
    muted: "#cba99d",
    faint: "#98786c",
    accent: "#ff9b66",
    success: "#79d69a",
    warning: "#ffc46b",
    danger: "#ff7a67",
    info: "#8cc9f2",
    border: "#4a3129",
    borderStrong: "#684438",
    focus: "#ff9b66",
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
  return (
    "#" +
    rgb
      .map((channel) => {
        const bounded = Math.min(255, Math.max(0, Math.round(channel)));
        return HEX_DIGITS[bounded >> 4] + HEX_DIGITS[bounded & 15];
      })
      .join("")
  );
}

export function mix(first: string, second: string, weight: number): string {
  const amount = Math.min(1, Math.max(0, weight));
  const left = parseHex(first);
  const right = parseHex(second);
  return formatHex(
    left.map((channel, index) =>
      Math.round(channel * (1 - amount) + right[index] * amount),
    ) as unknown as Rgb,
  );
}

export function lighten(color: string, amount: number): string {
  return mix(color, "#ffffff", amount);
}

export function darken(color: string, amount: number): string {
  return mix(color, "#000000", amount);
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
  const a = relativeLuminance(first);
  const b = relativeLuminance(second);
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}

export function wcagLevel(ratio: number, large = false): ContrastPair["level"] {
  if (ratio >= (large ? 4.5 : 7)) return "AAA";
  if (ratio >= (large ? 3 : 4.5)) return "AA";
  if (ratio >= 3) return "AA Large";
  return "Fail";
}

export function paletteFor(
  theme: ThemeName,
  highContrast: boolean,
): Record<string, string> {
  const base = PALETTES[theme];
  if (!highContrast) return base;
  const dark = THEME_META[theme].dark;
  return {
    ...base,
    text: dark ? "#ffffff" : "#000000",
    muted: dark ? "#ffffff" : "#111111",
    faint: dark ? "#ffffff" : "#222222",
    accent: dark ? "#ffd166" : "#3a1fa8",
    border: base.borderStrong,
    borderStrong: dark ? "#ffffff" : "#000000",
  };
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
    ["color-accent-soft", mix(palette.accent, palette.surface, 0.86)],
    ["color-success", palette.success],
    ["color-success-soft", mix(palette.success, palette.surface, 0.88)],
    ["color-warning", palette.warning],
    ["color-warning-soft", mix(palette.warning, palette.surface, 0.88)],
    ["color-danger", palette.danger],
    ["color-danger-soft", mix(palette.danger, palette.surface, 0.88)],
    ["color-info", palette.info],
    ["color-border", palette.border],
    ["color-border-strong", palette.borderStrong],
    ["color-focus", palette.focus],
  ];
  return roles.map(([name, value]) => ({
    name,
    value,
    group: "color" as const,
  }));
}

function spaceTokens(preference: Preference): TokenDefinition[] {
  const base = 4 * preference.scale;
  return Array.from({ length: 16 }, (_, index) => ({
    name: `space-${index + 1}`,
    value: `${base * (index + 1)}px`,
    group: "space" as const,
  }));
}

function typeTokens(preference: Preference): TokenDefinition[] {
  const scale = preference.scale;
  const sizes: [string, number][] = [
    ["xs", 11],
    ["sm", 12],
    ["md", 13],
    ["lg", 15],
    ["xl", 18],
    ["2xl", 24],
    ["3xl", 32],
  ];
  return [
    ...sizes.map(([name, size]) => ({
      name: `text-${name}`,
      value: `${Math.round(size * scale)}px`,
      group: "type" as const,
    })),
    {
      name: "font-ui",
      value: "Inter, ui-sans-serif, system-ui, sans-serif",
      group: "type" as const,
    },
    {
      name: "font-mono",
      value: "'JetBrains Mono', ui-monospace, SFMono-Regular, monospace",
      group: "type" as const,
    },
  ];
}

function shapeTokens(): TokenDefinition[] {
  const groups: [TokenGroup, [string, string][]][] = [
    [
      "radius",
      [
        ["radius-xs", "3px"],
        ["radius-sm", "6px"],
        ["radius-md", "10px"],
        ["radius-lg", "16px"],
        ["radius-pill", "999px"],
      ],
    ],
    [
      "border",
      [
        ["border-hairline", "1px"],
        ["border-thick", "2px"],
        ["focus-ring-width", "2px"],
      ],
    ],
    [
      "elevation",
      [
        ["shadow-sm", "0 1px 2px rgba(0,0,0,0.12)"],
        ["shadow-md", "0 6px 20px rgba(0,0,0,0.16)"],
        ["shadow-lg", "0 18px 48px rgba(0,0,0,0.24)"],
        ["shadow-focus", "0 0 0 3px rgba(110,90,240,0.28)"],
      ],
    ],
  ];
  return groups.flatMap(([group, entries]) =>
    entries.map(([name, value]) => ({ name, value, group })),
  );
}

function motionTokens(preference: Preference): TokenDefinition[] {
  const factor =
    preference.motion === "off" ? 0 : preference.motion === "subtle" ? 0.4 : 1;
  const durations: [string, number][] = [
    ["instant", 60],
    ["fast", 120],
    ["medium", 220],
    ["slow", 380],
  ];
  return [
    ...durations.map(([name, ms]) => ({
      name: `duration-${name}`,
      value: `${Math.round(ms * factor)}ms`,
      group: "motion" as const,
    })),
    {
      name: "ease-standard",
      value: "cubic-bezier(0.2, 0, 0, 1)",
      group: "motion" as const,
    },
    {
      name: "ease-emphasis",
      value: "cubic-bezier(0.34, 1.56, 0.64, 1)",
      group: "motion" as const,
    },
  ];
}

function layoutTokens(preference: Preference): TokenDefinition[] {
  const scale = clampScale(preference.scale);
  const density = DENSITY_META[preference.density];
  const entries: [string, string][] = [
    ["layout-header-h", `${Math.round(48 * scale)}px`],
    ["layout-rail-w", `${Math.round(64 * scale)}px`],
    ["layout-sidebar-w", `${Math.round(264 * scale)}px`],
    ["layout-row-h", `${density.rowHeight}px`],
    ["layout-row-gap", `${density.gap}px`],
    ["layout-content-max", `${Math.round(1440 * scale)}px`],
    ["layout-overlay-w", `${Math.round(720 * scale)}px`],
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
    ...motionTokens(preference),
    ...layoutTokens(preference),
  ].sort((left, right) => left.name.localeCompare(right.name));
}

export function tokenMap(preference: Preference): TokenMap {
  const result: TokenMap = {};
  for (const token of buildTokenSet(preference)) {
    result[`--v5-${token.name}`] = token.value;
  }
  return result;
}

export function applyTokens(
  element: HTMLElement,
  preference: Preference,
): void {
  const tokens = tokenMap(preference);
  for (const [name, value] of Object.entries(tokens)) {
    element.style.setProperty(name, value);
  }
}

export function clearTokens(element: HTMLElement): void {
  for (const token of buildTokenSet({
    theme: "light",
    density: "default",
    motion: "full",
    direction: "ltr",
    scale: 1,
    highContrast: false,
    focusRegion: "none",
  })) {
    element.style.removeProperty(`--v5-${token.name}`);
  }
}

export function cssVariables(
  preference: Preference,
  selector = ":root",
): string {
  const lines = [`${selector} {`];
  for (const [name, value] of Object.entries(tokenMap(preference)).sort()) {
    lines.push(`  ${name}: ${value};`);
  }
  lines.push("}");
  return lines.join("\n");
}

export function contrastReport(preference: Preference): ContrastPair[] {
  const palette = paletteFor(preference.theme, preference.highContrast);
  const pairs: [string, string, string][] = [
    ["text/surface", palette.text, palette.surface],
    ["muted/surface", palette.muted, palette.surface],
    ["accent/surface", palette.accent, palette.surface],
    ["success/surface", palette.success, palette.surface],
    ["danger/surface", palette.danger, palette.surface],
    ["text/surface-2", palette.text, palette.surface2],
  ];
  return pairs.map(([label, foreground, background]) => {
    const ratio = contrastRatio(foreground, background);
    return { label, ratio, level: wcagLevel(ratio) };
  });
}
