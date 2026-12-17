/**
 * Locale catalogs, plural rules, message formatting and fallback chains.
 *
 * Messages are plain strings with `{name}` placeholders; literal braces are
 * escaped by doubling (`{{` and `}}`). Plural selection follows the CLDR rules
 * shipped by RedScribe: English (one/other), Arabic
 * (zero/one/two/few/many/other) and French (one/many/other).
 *
 * Resolution walks `ar-EG -> ar -> en` and tries the plural variant key first
 * (`items.few`), then `items.other`, then the bare `items` key. Failures become
 * structured `MessageIssue` values instead of exceptions escaping into the UI.
 */

import {
  DEFAULT_LOCALE,
  directionForLocale,
  MAX_MESSAGE_LENGTH,
  PSEUDO_LOCALE,
  PluralCategory,
  normalizeLocale,
  type LocaleCatalog,
  type MessageIssue,
  type TranslationResult,
} from "./types";

export const PLURAL_CATEGORIES: readonly PluralCategory[] =
  Object.values(PluralCategory);

const PLACEHOLDER_NAME = /^[A-Za-z_][A-Za-z0-9_]*$/;

const PSEUDO_PREFIX = "⟦";
const PSEUDO_SUFFIX = "⟧";
const PSEUDO_PADDING = "·";
const PSEUDO_ACCENTS: Readonly<Record<string, string>> = {
  a: "á",
  b: "ƀ",
  c: "ç",
  d: "ð",
  e: "é",
  f: "ƒ",
  g: "ĝ",
  h: "ĥ",
  i: "í",
  j: "ĵ",
  k: "ķ",
  l: "ļ",
  m: "ɱ",
  n: "ñ",
  o: "ó",
  p: "þ",
  q: "œ",
  r: "ŕ",
  s: "š",
  t: "ţ",
  u: "ú",
  v: "ṽ",
  w: "ŵ",
  x: "ẋ",
  y: "ý",
  z: "ž",
};

export class MessageError extends Error {
  readonly code: string;
  readonly key: string;

  constructor(code: string, message: string, key = "") {
    super(message);
    this.name = "MessageError";
    this.code = code;
    this.key = key;
  }

  asIssue(locale = ""): MessageIssue {
    return { code: this.code, message: this.message, key: this.key, locale };
  }
}

export function pluralCategory(locale: string, count: number): PluralCategory {
  if (!Number.isInteger(count)) {
    throw new Error("Plural count must be an integer");
  }
  const language = normalizeLocale(locale).split("-")[0];
  const absolute = Math.abs(count);
  if (language === "ar") {
    if (absolute === 0) return PluralCategory.ZERO;
    if (absolute === 1) return PluralCategory.ONE;
    if (absolute === 2) return PluralCategory.TWO;
    const remainder = absolute % 100;
    if (remainder >= 3 && remainder <= 10) return PluralCategory.FEW;
    if (remainder >= 11 && remainder <= 99) return PluralCategory.MANY;
    return PluralCategory.OTHER;
  }
  if (language === "en") {
    return absolute === 1 ? PluralCategory.ONE : PluralCategory.OTHER;
  }
  if (language === "fr") {
    if (absolute === 0 || absolute === 1) return PluralCategory.ONE;
    if (absolute % 1_000_000 === 0) return PluralCategory.MANY;
    return PluralCategory.OTHER;
  }
  return absolute === 1 ? PluralCategory.ONE : PluralCategory.OTHER;
}

export function pluralKey(key: string, category: PluralCategory): string {
  return `${key}.${category}`;
}

export function pluralCandidates(
  key: string,
  locale: string,
  count: number,
): readonly string[] {
  const category = pluralCategory(locale, count);
  const candidates = [pluralKey(key, category)];
  const other = pluralKey(key, PluralCategory.OTHER);
  if (!candidates.includes(other)) candidates.push(other);
  candidates.push(key);
  return candidates;
}

interface TemplateToken {
  readonly kind: "literal" | "escape" | "placeholder";
  readonly text: string;
  readonly name: string;
}

function scan(template: string): readonly TemplateToken[] {
  if (typeof template !== "string") {
    throw new MessageError(
      "invalid_template",
      "Message template must be a string",
    );
  }
  const tokens: TemplateToken[] = [];
  let literal: string[] = [];
  let index = 0;
  const flush = (): void => {
    if (literal.length > 0) {
      tokens.push({ kind: "literal", text: literal.join(""), name: "" });
      literal = [];
    }
  };
  while (index < template.length) {
    const char = template[index];
    if (char === "{") {
      if (template.startsWith("{{", index)) {
        flush();
        tokens.push({ kind: "escape", text: "{", name: "" });
        index += 2;
        continue;
      }
      const end = template.indexOf("}", index + 1);
      if (end === -1) {
        throw new MessageError("unclosed_brace", "Unclosed placeholder brace");
      }
      const name = template.slice(index + 1, end);
      if (!PLACEHOLDER_NAME.test(name)) {
        throw new MessageError(
          "invalid_placeholder",
          `Invalid placeholder: {${name}}`,
        );
      }
      flush();
      tokens.push({ kind: "placeholder", text: `{${name}}`, name });
      index = end + 1;
      continue;
    }
    if (char === "}") {
      if (template.startsWith("}}", index)) {
        flush();
        tokens.push({ kind: "escape", text: "}", name: "" });
        index += 2;
        continue;
      }
      throw new MessageError("unmatched_brace", "Unmatched closing brace");
    }
    literal.push(char);
    index += 1;
  }
  flush();
  return tokens;
}

export function placeholders(template: string): readonly string[] {
  const names: string[] = [];
  for (const token of scan(template)) {
    if (token.kind === "placeholder" && !names.includes(token.name)) {
      names.push(token.name);
    }
  }
  return names;
}

export function renderParameter(value: unknown): string {
  if (typeof value === "boolean") return value ? "true" : "false";
  if (typeof value === "number") {
    if (!Number.isFinite(value)) {
      throw new MessageError(
        "invalid_parameter",
        "Numeric parameters must be finite",
      );
    }
    return String(value);
  }
  if (value === null || value === undefined) return "";
  return String(value);
}

export function formatMessage(
  template: string,
  params: Readonly<Record<string, unknown>> = {},
): string {
  if (template.length > MAX_MESSAGE_LENGTH) {
    throw new MessageError("template_too_long", "Message template is too long");
  }
  const rendered: string[] = [];
  for (const token of scan(template)) {
    if (token.kind !== "placeholder") {
      rendered.push(token.text);
      continue;
    }
    if (!Object.prototype.hasOwnProperty.call(params, token.name)) {
      throw new MessageError(
        "unknown_parameter",
        `Missing value for placeholder: ${token.name}`,
      );
    }
    rendered.push(renderParameter(params[token.name]));
  }
  return rendered.join("");
}

export function formatMessageSafe(
  template: string,
  params: Readonly<Record<string, unknown>> = {},
): readonly [string, readonly MessageIssue[]] {
  try {
    return [formatMessage(template, params), []];
  } catch (error) {
    if (error instanceof MessageError) return [template, [error.asIssue()]];
    throw error;
  }
}

export function localeChain(locale: string): readonly string[] {
  const normalized = normalizeLocale(locale);
  const candidates = [normalized];
  const parts = normalized.split("-");
  while (parts.length > 1) {
    parts.pop();
    candidates.push(parts.join("-"));
  }
  candidates.push(DEFAULT_LOCALE);
  return [...new Set(candidates)];
}

export function fallbackChain(
  locale: string,
  available?: readonly string[],
): readonly string[] {
  const chain = localeChain(locale);
  if (available === undefined) return chain;
  const normalized = new Set(available.map((entry) => normalizeLocale(entry)));
  return chain.filter((candidate) => normalized.has(candidate));
}

export function catalogIndex(
  catalogs: readonly LocaleCatalog[],
): Readonly<Record<string, LocaleCatalog>> {
  const index: Record<string, LocaleCatalog> = {};
  for (const catalog of catalogs) {
    const normalized = normalizeLocale(catalog.locale);
    const existing = index[normalized];
    index[normalized] =
      existing === undefined
        ? { ...catalog, locale: normalized }
        : mergeCatalogPair(existing, catalog);
  }
  const sorted: Record<string, LocaleCatalog> = {};
  for (const key of Object.keys(index).sort()) sorted[key] = index[key];
  return sorted;
}

function mergeCatalogPair(
  base: LocaleCatalog,
  override: LocaleCatalog,
): LocaleCatalog {
  return {
    locale: base.locale,
    messages: { ...base.messages, ...override.messages },
    fallbacks: sortedUniqueStrings([
      ...base.fallbacks,
      ...override.fallbacks,
    ]).filter((entry) => entry !== base.locale),
    label: base.label,
  };
}

function sortedUniqueStrings(values: readonly string[]): string[] {
  return [...new Set(values)].sort((left, right) => left.localeCompare(right));
}

export function mergeCatalogs(
  catalogs: readonly LocaleCatalog[],
): readonly LocaleCatalog[] {
  return Object.values(catalogIndex(catalogs));
}

export function resolveMessage(
  catalogs: Readonly<Record<string, LocaleCatalog>>,
  key: string,
  options: {
    locale?: string;
    params?: Readonly<Record<string, unknown>>;
    count?: number;
  } = {},
): TranslationResult {
  if (key.trim().length === 0) {
    throw new Error("Message key cannot be blank");
  }
  const requested = normalizeLocale(options.locale ?? DEFAULT_LOCALE);
  const available = Object.keys(catalogs);
  const chain = fallbackChain(requested, available);
  const candidates =
    options.count === undefined
      ? [key]
      : pluralCandidates(key, requested, options.count);
  const values: Record<string, unknown> = { ...(options.params ?? {}) };
  if (options.count !== undefined && !("count" in values)) {
    values.count = options.count;
  }
  const issues: MessageIssue[] = [];
  for (const candidateLocale of chain) {
    const catalog = catalogs[candidateLocale];
    for (const candidateKey of candidates) {
      const template = catalog.messages[candidateKey];
      if (template === undefined) continue;
      try {
        const text = formatMessage(template, values);
        return {
          key,
          text,
          locale: candidateLocale,
          keyUsed: candidateKey,
          found: true,
          issues,
        };
      } catch (error) {
        if (!(error instanceof MessageError)) throw error;
        issues.push({
          code: error.code,
          message: error.message,
          key: candidateKey,
          locale: candidateLocale,
        });
      }
    }
  }
  return {
    key,
    text: key,
    locale: requested,
    keyUsed: "",
    found: false,
    issues,
  };
}

export function resolveText(
  catalogs: Readonly<Record<string, LocaleCatalog>>,
  key: string,
  options: {
    locale?: string;
    params?: Readonly<Record<string, unknown>>;
    count?: number;
  } = {},
): string {
  return resolveMessage(catalogs, key, options).text;
}

export function basePluralKey(key: string): readonly [string, string] {
  const separator = key.lastIndexOf(".");
  if (separator > 0) {
    const head = key.slice(0, separator);
    const tail = key.slice(separator + 1);
    if ((PLURAL_CATEGORIES as readonly string[]).includes(tail)) {
      return [head, tail];
    }
  }
  return [key, ""];
}

export function missingKeys(
  catalog: LocaleCatalog,
  reference: readonly string[],
): readonly string[] {
  const known = new Set(Object.keys(catalog.messages));
  return [...new Set(reference.filter((key) => !known.has(key)))].sort();
}

export function catalogIssues(catalog: LocaleCatalog): readonly MessageIssue[] {
  const issues: MessageIssue[] = [];
  const variants = new Map<string, Set<string>>();
  const hasOther = new Set<string>();
  for (const key of Object.keys(catalog.messages).sort()) {
    const message = catalog.messages[key];
    if (message.trim().length === 0) {
      issues.push({
        code: "blank_message",
        message: `Message is blank: ${key}`,
        key,
        locale: catalog.locale,
      });
    }
    let names: readonly string[];
    try {
      names = placeholders(message);
    } catch (error) {
      if (!(error instanceof MessageError)) throw error;
      issues.push({
        code: error.code,
        message: error.message,
        key,
        locale: catalog.locale,
      });
      continue;
    }
    const [root, category] = basePluralKey(key);
    const bucket = variants.get(root) ?? new Set<string>();
    for (const name of names) bucket.add(name);
    variants.set(root, bucket);
    if (category === "other") hasOther.add(root);
  }
  for (const root of [...variants.keys()].sort()) {
    const names = variants.get(root) ?? new Set<string>();
    if (names.size > 1) {
      issues.push({
        code: "placeholder_mismatch",
        message: `Plural variants of ${root} use different placeholders: ${[
          ...names,
        ]
          .sort()
          .join(", ")}`,
        key: root,
        locale: catalog.locale,
      });
    }
    const hasVariants =
      hasOther.has(root) ||
      PLURAL_CATEGORIES.some(
        (category) => `${root}.${category}` in catalog.messages,
      );
    if (hasVariants && !hasOther.has(root)) {
      issues.push({
        code: "missing_plural_other",
        message: `Plural variants of ${root} need an 'other' form`,
        key: root,
        locale: catalog.locale,
      });
    }
  }
  return issues.sort((left, right) =>
    left.key === right.key
      ? left.code.localeCompare(right.code)
      : left.key.localeCompare(right.key),
  );
}

export function pseudoLocalize(text: string): string {
  const output: string[] = [];
  let visible = 0;
  for (const token of scan(text)) {
    if (token.kind !== "literal") {
      output.push(token.text);
      continue;
    }
    for (const char of token.text) {
      const accented = PSEUDO_ACCENTS[char.toLowerCase()];
      if (accented === undefined) output.push(char);
      else
        output.push(
          char === char.toUpperCase() && char !== char.toLowerCase()
            ? accented.toUpperCase()
            : accented,
        );
      if (!/\s/.test(char)) visible += 1;
    }
  }
  const padding = Math.max(2, Math.floor((visible + 2) / 3));
  return `${PSEUDO_PREFIX}${output.join("")}${PSEUDO_PADDING.repeat(padding)}${PSEUDO_SUFFIX}`;
}

export function pseudoCatalog(catalog: LocaleCatalog): LocaleCatalog {
  const messages: Record<string, string> = {};
  for (const [key, value] of Object.entries(catalog.messages)) {
    messages[key] = pseudoLocalize(value);
  }
  return {
    locale: PSEUDO_LOCALE,
    messages,
    fallbacks: [normalizeLocale(catalog.locale)],
    label: "Pseudo (English)",
  };
}

export function directionLabel(locale: string): string {
  return directionForLocale(locale);
}

export function messageKeys(catalog: LocaleCatalog): readonly string[] {
  return Object.keys(catalog.messages).sort();
}
