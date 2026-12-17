/**
 * CSS custom-property rendering and the JSON manifest round-trip.
 *
 * CSS output is deterministic: variable names are escaped to a safe alphabet,
 * values are validated so they cannot terminate a declaration, and declarations
 * are sorted. Manifests are the interchange form of a theme; `validateManifest`
 * returns structured issues instead of throwing, while `manifestFromJson`
 * throws a `ManifestValidationError` carrying them.
 */

import {
  MANIFEST_SCHEMA,
  Density,
  MotionPolicy,
  ThemeMode,
  isDensity,
  isHexColor,
  isMotionPolicy,
  isThemeId,
  isThemeMode,
  issue,
  type ThemeManifest,
  type ThemeSpec,
  type TokenMap,
  type ValidationIssue,
} from "./types";
import {
  densityOverrides,
  mergeTokens,
  tokenList,
  validateTokenMap,
} from "./tokens";
import { motionVariables, resolveMotion } from "./motion";

export const DEFAULT_PREFIX = "rs";
export const DEFAULT_SELECTOR = ":root";

const FORBIDDEN_VALUE_CHARS = new Set([
  ";",
  "{",
  "}",
  "<",
  ">",
  "\\",
  "\n",
  "\r",
  "\t",
  '"',
]);
const SELECTOR_PATTERN = /^[A-Za-z0-9_:.#[\]="' -]+$/;

export function escapeIdentifier(value: string): string {
  const text = value
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9-]+/g, "-")
    .replace(/-{2,}/g, "-")
    .replace(/^-+|-+$/g, "");
  if (text === "")
    throw new Error(
      `Cannot build an identifier from: ${JSON.stringify(value)}`,
    );
  return /^[0-9]/.test(text) ? `_${text}` : text;
}

export function escapeCssValue(value: string): string {
  if (typeof value !== "string") throw new Error("CSS value must be a string");
  for (const char of value) {
    const code = char.codePointAt(0) ?? 0;
    if (FORBIDDEN_VALUE_CHARS.has(char) || code < 32) {
      throw new Error(`Unsafe CSS value: ${JSON.stringify(value)}`);
    }
  }
  const text = value.trim().replace(/\s+/g, " ");
  if (text === "") throw new Error("CSS value cannot be blank");
  return text;
}

export function cssVariableName(
  tokenName: string,
  prefix = DEFAULT_PREFIX,
): string {
  if (tokenName.trim() === "") throw new Error("Token name cannot be blank");
  return `--${escapeIdentifier(prefix)}-${escapeIdentifier(tokenName)}`;
}

export function validateSelector(selector: string): string {
  const text = selector.trim();
  if (text === "" || !SELECTOR_PATTERN.test(text)) {
    throw new Error(`Unsafe CSS selector: ${JSON.stringify(selector)}`);
  }
  return text;
}

export function declaration(
  tokenName: string,
  value: string,
  prefix = DEFAULT_PREFIX,
): string {
  return `  ${cssVariableName(tokenName, prefix)}: ${escapeCssValue(value)};`;
}

export interface CssOptions {
  readonly selector?: string;
  readonly prefix?: string;
  readonly header?: string;
}

export function valuesToCss(
  values: Readonly<Record<string, string>>,
  options: CssOptions = {},
): string {
  const selector = validateSelector(options.selector ?? DEFAULT_SELECTOR);
  const prefix = options.prefix ?? DEFAULT_PREFIX;
  const lines: string[] = [];
  if (options.header) lines.push(`/* ${options.header} */`);
  lines.push(`${selector} {`);
  for (const name of Object.keys(values).sort()) {
    lines.push(declaration(name, values[name], prefix));
  }
  lines.push("}");
  return `${lines.join("\n")}\n`;
}

export function tokensToCss(
  tokens: TokenMap,
  options: CssOptions = {},
): string {
  const selector = validateSelector(options.selector ?? DEFAULT_SELECTOR);
  const prefix = options.prefix ?? DEFAULT_PREFIX;
  const lines: string[] = [];
  if (options.header) lines.push(`/* ${options.header} */`);
  lines.push(`${selector} {`);
  const entries = tokenList(tokens);
  let lastGroup = "";
  for (const entry of entries) {
    if (entry.group !== lastGroup) {
      lines.push(`  /* ${entry.group} */`);
      lastGroup = entry.group;
    }
    lines.push(declaration(entry.name, entry.value, prefix));
  }
  lines.push("}");
  return `${lines.join("\n")}\n`;
}

export function themeStylesheet(
  theme: ThemeSpec,
  options: CssOptions = {},
): string {
  const selector = validateSelector(options.selector ?? DEFAULT_SELECTOR);
  const prefix = options.prefix ?? DEFAULT_PREFIX;
  const merged = mergeTokens(theme.tokens, densityOverrides(theme.density));
  const plan = resolveMotion(theme.motion);
  const lines: string[] = [
    `/* RedScribe theme: ${theme.id} (${theme.mode}, ${theme.density}) */`,
    `${selector} {`,
  ];
  let lastGroup = "";
  const entries = tokenList(merged);
  for (const entry of entries) {
    if (entry.group !== lastGroup) {
      lines.push(`  /* ${entry.group} */`);
      lastGroup = entry.group;
    }
    lines.push(declaration(entry.name, entry.value, prefix));
  }
  lines.push("  /* motion */");
  for (const [name, value] of Object.entries(motionVariables(plan))) {
    lines.push(`  ${name}: ${escapeCssValue(value)};`);
  }
  lines.push("}");
  return `${lines.join("\n")}\n`;
}

export function minifyCss(css: string): string {
  return css
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .split(/\s+/)
    .join(" ")
    .replace(/ \{/g, "{")
    .replace(/\{ /g, "{")
    .replace(/ \}/g, "}")
    .replace(/; /g, ";")
    .replace(/: /g, ":")
    .trim();
}

export function countDeclarations(css: string): number {
  return (css.match(/--[a-z0-9-]+\s*:/g) ?? []).length;
}

export function canonicalJson(value: unknown): string {
  const render = (input: unknown): unknown => {
    if (Array.isArray(input)) return input.map(render);
    if (input !== null && typeof input === "object") {
      const entries = Object.entries(input as Record<string, unknown>).sort(
        ([left], [right]) => left.localeCompare(right),
      );
      const output: Record<string, unknown> = {};
      for (const [key, entry] of entries) output[key] = render(entry);
      return output;
    }
    return input;
  };
  return JSON.stringify(render(value));
}

export function manifestFromTheme(
  theme: ThemeSpec,
  checksum = "",
): ThemeManifest {
  return {
    schema: MANIFEST_SCHEMA,
    id: theme.id,
    name: theme.name,
    mode: theme.mode,
    seed: theme.seed,
    density: theme.density,
    motion: theme.motion,
    description: theme.description,
    tokens: theme.tokens,
    checksum,
  };
}

export function manifestDocument(
  manifest: ThemeManifest,
): Readonly<Record<string, unknown>> {
  const document: Record<string, unknown> = {
    schema: manifest.schema,
    id: manifest.id,
    name: manifest.name,
    mode: manifest.mode,
    seed: manifest.seed,
    density: manifest.density,
    motion: manifest.motion,
    description: manifest.description,
    tokens: manifest.tokens,
  };
  if (manifest.checksum) document.checksum = manifest.checksum;
  return document;
}

export function manifestToJson(manifest: ThemeManifest): string {
  return canonicalJson(manifestDocument(manifest));
}

export class ManifestValidationError extends Error {
  readonly issues: readonly ValidationIssue[];

  constructor(message: string, issues: readonly ValidationIssue[]) {
    super(message);
    this.name = "ManifestValidationError";
    this.issues = issues;
  }
}

export function validateManifest(raw: unknown): readonly ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  if (raw === null || typeof raw !== "object" || Array.isArray(raw)) {
    return [issue("invalid_type", "Manifest must be an object", "manifest")];
  }
  const record = raw as Record<string, unknown>;
  if (record.schema !== undefined && record.schema !== MANIFEST_SCHEMA) {
    issues.push(
      issue(
        "unsupported_schema",
        `Unsupported manifest schema: ${String(record.schema)}`,
        "manifest.schema",
      ),
    );
  }
  if (!isThemeId(record.id)) {
    issues.push(
      issue(
        "invalid_id",
        "Theme ids are lowercase slugs such as theme-dark-3366ff",
        "manifest.id",
      ),
    );
  }
  if (typeof record.name !== "string" || record.name.trim() === "") {
    issues.push(issue("invalid_value", "name is required", "manifest.name"));
  }
  if (!isThemeMode(record.mode)) {
    issues.push(
      issue("invalid_mode", "mode must be light or dark", "manifest.mode"),
    );
  }
  if (!isHexColor(record.seed)) {
    issues.push(
      issue("invalid_seed", "seed must be lowercase #rrggbb", "manifest.seed"),
    );
  }
  if (record.density !== undefined && !isDensity(record.density)) {
    issues.push(
      issue(
        "invalid_density",
        "density must be compact, comfortable or spacious",
        "manifest.density",
      ),
    );
  }
  if (record.motion !== undefined && !isMotionPolicy(record.motion)) {
    issues.push(
      issue(
        "invalid_motion",
        "motion must be full, subtle or off",
        "manifest.motion",
      ),
    );
  }
  if (
    record.description !== undefined &&
    typeof record.description !== "string"
  ) {
    issues.push(
      issue(
        "invalid_type",
        "description must be a string",
        "manifest.description",
      ),
    );
  }
  if (record.checksum !== undefined && typeof record.checksum !== "string") {
    issues.push(
      issue("invalid_type", "checksum must be a string", "manifest.checksum"),
    );
  }
  if (
    record.tokens === null ||
    typeof record.tokens !== "object" ||
    Array.isArray(record.tokens)
  ) {
    issues.push(
      issue("invalid_type", "tokens must be an object", "manifest.tokens"),
    );
  } else {
    const tokens = record.tokens as Record<string, unknown>;
    for (const [name, value] of Object.entries(tokens)) {
      if (typeof value !== "string") {
        issues.push(
          issue(
            "invalid_type",
            "Token values must be strings",
            `manifest.tokens.${name}`,
          ),
        );
      }
    }
    if (Object.keys(tokens).length > 0) {
      const stringTokens: Record<string, string> = {};
      for (const [name, value] of Object.entries(tokens)) {
        if (typeof value === "string") stringTokens[name] = value;
      }
      issues.push(
        ...validateTokenMap(stringTokens).map((entry) => ({
          ...entry,
          path: `manifest.tokens.${entry.path}`,
        })),
      );
    }
  }
  return issues;
}

export function manifestFromJson(text: string): ThemeManifest {
  if (typeof text !== "string")
    throw new ManifestValidationError("Manifest JSON must be a string", []);
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch (error) {
    throw new ManifestValidationError(
      `Invalid manifest JSON: ${error instanceof Error ? error.message : String(error)}`,
      [],
    );
  }
  const issues = validateManifest(raw);
  if (issues.length > 0)
    throw new ManifestValidationError("Manifest failed validation", issues);
  const record = raw as Record<string, unknown>;
  const tokens = record.tokens as Record<string, string>;
  return {
    schema: (record.schema as string | undefined) ?? MANIFEST_SCHEMA,
    id: record.id as string,
    name: record.name as string,
    mode: record.mode as ThemeMode,
    seed: record.seed as string,
    density: (record.density as Density | undefined) ?? Density.COMFORTABLE,
    motion: (record.motion as MotionPolicy | undefined) ?? MotionPolicy.FULL,
    description: (record.description as string | undefined) ?? "",
    tokens,
    checksum: (record.checksum as string | undefined) ?? "",
  };
}

export function manifestToTheme(manifest: ThemeManifest): ThemeSpec {
  return {
    id: manifest.id,
    name: manifest.name,
    mode: manifest.mode,
    seed: manifest.seed,
    tokens: manifest.tokens,
    density: manifest.density,
    motion: manifest.motion,
    version: 1,
    description: manifest.description,
    builtin: false,
  };
}

export function manifestRoundTrip(theme: ThemeSpec): ThemeSpec {
  return manifestToTheme(
    manifestFromJson(manifestToJson(manifestFromTheme(theme))),
  );
}

export function manifestSummary(
  manifest: ThemeManifest,
): Readonly<Record<string, unknown>> {
  return {
    id: manifest.id,
    name: manifest.name,
    mode: manifest.mode,
    density: manifest.density,
    motion: manifest.motion,
    tokens: Object.keys(manifest.tokens).length,
    checksum: manifest.checksum,
  };
}
