/**
 * Contracts for the v6 accessibility and internationalization feature.
 *
 * The module mirrors the Python models in `src/redscribe/v6/a11y/types.py`:
 * closed value sets are `as const` objects, wire payloads are snake_case and
 * camelCase models stay local to the frontend. Every helper is pure so the
 * node:test suite can exercise it without rendering React.
 */

export const IssueSeverity = {
  INFO: "info",
  WARNING: "warning",
  ERROR: "error",
} as const;
export type IssueSeverity = (typeof IssueSeverity)[keyof typeof IssueSeverity];

export const RuleId = {
  ROLE_INVALID: "a11y.role.invalid",
  NAME_MISSING: "a11y.name.missing",
  HEADING_ORDER: "a11y.heading.order",
  HEADING_LEVEL: "a11y.heading.level",
  HEADING_EMPTY: "a11y.heading.empty",
  ID_DUPLICATE: "a11y.id.duplicate",
  LANDMARK_MISSING: "a11y.landmark.missing",
  FOCUS_POSITIVE_TABINDEX: "a11y.focus.positive-tabindex",
  FOCUS_HIDDEN: "a11y.focus.hidden",
  FOCUS_NOT_FOCUSABLE: "a11y.focus.not-focusable",
  STATE_INVALID: "a11y.state.invalid",
  STATE_UNKNOWN: "a11y.state.unknown",
  STATE_ROLE_MISMATCH: "a11y.state.role-mismatch",
  CONTRAST_FAIL: "a11y.contrast.fail",
  CONTRAST_INVALID: "a11y.contrast.invalid",
  LIST_STRUCTURE: "a11y.list.structure",
  TREE_TOO_DEEP: "a11y.tree.too-deep",
} as const;
export type RuleId = (typeof RuleId)[keyof typeof RuleId];

export const Direction = { LTR: "ltr", RTL: "rtl" } as const;
export type Direction = (typeof Direction)[keyof typeof Direction];

export const PluralCategory = {
  ZERO: "zero",
  ONE: "one",
  TWO: "two",
  FEW: "few",
  MANY: "many",
  OTHER: "other",
} as const;
export type PluralCategory =
  (typeof PluralCategory)[keyof typeof PluralCategory];

export const ReadingMode = {
  STANDARD: "standard",
  DYSLEXIA: "dyslexia",
  HIGH_CONTRAST: "high-contrast",
} as const;
export type ReadingMode = (typeof ReadingMode)[keyof typeof ReadingMode];

export const MotionPreference = {
  FULL: "full",
  SUBTLE: "subtle",
  OFF: "off",
} as const;
export type MotionPreference =
  (typeof MotionPreference)[keyof typeof MotionPreference];

export const MotionLevel = {
  FULL: "full",
  SUBTLE: "subtle",
  OFF: "off",
} as const;
export type MotionLevel = (typeof MotionLevel)[keyof typeof MotionLevel];

export const ConflictKind = {
  DUPLICATE: "duplicate",
  SHADOWED: "shadowed",
  RESERVED: "reserved",
} as const;
export type ConflictKind = (typeof ConflictKind)[keyof typeof ConflictKind];

export const TextSize = { NORMAL: "normal", LARGE: "large" } as const;
export type TextSize = (typeof TextSize)[keyof typeof TextSize];

export const Modifier = {
  CTRL: "ctrl",
  ALT: "alt",
  SHIFT: "shift",
  META: "meta",
} as const;
export type Modifier = (typeof Modifier)[keyof typeof Modifier];

export const API_VERSION = "6.0";
export const DEFAULT_LOCALE = "en";
export const PSEUDO_LOCALE = "en-XA";
export const SUPPORTED_LOCALES: readonly string[] = [
  "en",
  "ar",
  "fr",
  "de",
  "es",
  PSEUDO_LOCALE,
];
export const RTL_LANGUAGES: readonly string[] = [
  "ar",
  "arc",
  "ckb",
  "dv",
  "fa",
  "he",
  "ku",
  "ps",
  "sd",
  "ug",
  "ur",
  "yi",
];
export const LOCALE_LABELS: Readonly<Record<string, string>> = {
  en: "English",
  ar: "العربية",
  fr: "Français",
  de: "Deutsch",
  es: "Español",
  [PSEUDO_LOCALE]: "Pseudo (English)",
};

export const MAX_NODE_ID_LENGTH = 128;
export const MAX_LABEL_LENGTH = 256;
export const MAX_DESCRIPTION_LENGTH = 1024;
export const MAX_TEXT_LENGTH = 4096;
export const MAX_MESSAGE_LENGTH = 8192;
export const MAX_TREE_DEPTH = 64;
export const MAX_TREE_NODES = 5000;
export const MAX_EVENTS = 200;

export const AA_NORMAL = 4.5;
export const AA_LARGE = 3;
export const AAA_NORMAL = 7;
export const AAA_LARGE = 4.5;
export const UI_COMPONENT = 3;

export const NODE_ROLES: readonly string[] = [
  "alert",
  "article",
  "banner",
  "button",
  "cell",
  "checkbox",
  "columnheader",
  "combobox",
  "complementary",
  "contentinfo",
  "definition",
  "dialog",
  "document",
  "figure",
  "form",
  "grid",
  "group",
  "heading",
  "img",
  "link",
  "list",
  "listbox",
  "listitem",
  "main",
  "menu",
  "menubar",
  "menuitem",
  "menuitemcheckbox",
  "menuitemradio",
  "navigation",
  "option",
  "paragraph",
  "progressbar",
  "radio",
  "radiogroup",
  "region",
  "row",
  "rowgroup",
  "search",
  "separator",
  "slider",
  "spinbutton",
  "status",
  "switch",
  "tab",
  "table",
  "tablist",
  "tabpanel",
  "term",
  "textbox",
  "tooltip",
  "tree",
  "treeitem",
];

export const INTERACTIVE_ROLES: readonly string[] = [
  "button",
  "checkbox",
  "combobox",
  "dialog",
  "grid",
  "link",
  "listbox",
  "menu",
  "menubar",
  "menuitem",
  "menuitemcheckbox",
  "menuitemradio",
  "option",
  "radio",
  "radiogroup",
  "search",
  "slider",
  "spinbutton",
  "switch",
  "tab",
  "tablist",
  "textbox",
  "tree",
  "treeitem",
];

export const LANDMARK_ROLES: readonly string[] = [
  "banner",
  "complementary",
  "contentinfo",
  "form",
  "main",
  "navigation",
  "region",
  "search",
];

export const NAME_REQUIRED_ROLES: readonly string[] = [
  "button",
  "checkbox",
  "combobox",
  "dialog",
  "form",
  "img",
  "link",
  "listbox",
  "menuitem",
  "menuitemcheckbox",
  "menuitemradio",
  "navigation",
  "radio",
  "radiogroup",
  "region",
  "search",
  "slider",
  "spinbutton",
  "switch",
  "tab",
  "tablist",
  "textbox",
  "tree",
  "treeitem",
];

export const CHECKABLE_ROLES: readonly string[] = [
  "checkbox",
  "menuitemcheckbox",
  "menuitemradio",
  "option",
  "radio",
  "switch",
];

export const EXPANDABLE_ROLES: readonly string[] = [
  "button",
  "combobox",
  "grid",
  "menuitem",
  "row",
  "tab",
  "tree",
  "treeitem",
];

export const PRESSABLE_ROLES: readonly string[] = ["button"];

export const SELECTABLE_ROLES: readonly string[] = [
  "grid",
  "listbox",
  "option",
  "row",
  "tab",
  "treeitem",
];

export const LEVELLED_ROLES: readonly string[] = [
  "heading",
  "listitem",
  "row",
  "treeitem",
];

export const KNOWN_STATES: readonly string[] = [
  "busy",
  "checked",
  "current",
  "disabled",
  "expanded",
  "hidden",
  "invalid",
  "level",
  "live",
  "modal",
  "orientation",
  "pressed",
  "required",
  "selected",
  "tabindex",
  "value_max",
  "value_min",
  "value_now",
];

export interface RuleMeta {
  readonly rule: RuleId;
  readonly title: string;
  readonly severity: IssueSeverity;
  readonly description: string;
}

export const RULE_META: Readonly<Record<RuleId, RuleMeta>> = {
  [RuleId.ROLE_INVALID]: {
    rule: RuleId.ROLE_INVALID,
    title: "Invalid role",
    severity: IssueSeverity.ERROR,
    description:
      "A node declares a role that is not part of the supported ARIA role set.",
  },
  [RuleId.NAME_MISSING]: {
    rule: RuleId.NAME_MISSING,
    title: "Missing accessible name",
    severity: IssueSeverity.ERROR,
    description:
      "Interactive, landmark or image nodes need a label or text content.",
  },
  [RuleId.HEADING_ORDER]: {
    rule: RuleId.HEADING_ORDER,
    title: "Skipped heading level",
    severity: IssueSeverity.WARNING,
    description:
      "Heading levels should increase by one so screen-reader outlines stay coherent.",
  },
  [RuleId.HEADING_LEVEL]: {
    rule: RuleId.HEADING_LEVEL,
    title: "Invalid heading level",
    severity: IssueSeverity.ERROR,
    description: "Headings need a positive integer level in their state.",
  },
  [RuleId.HEADING_EMPTY]: {
    rule: RuleId.HEADING_EMPTY,
    title: "Empty heading",
    severity: IssueSeverity.WARNING,
    description:
      "A heading without text is announced as an empty outline entry.",
  },
  [RuleId.ID_DUPLICATE]: {
    rule: RuleId.ID_DUPLICATE,
    title: "Duplicate node id",
    severity: IssueSeverity.ERROR,
    description:
      "Node ids must be unique so references and focus targets stay unambiguous.",
  },
  [RuleId.LANDMARK_MISSING]: {
    rule: RuleId.LANDMARK_MISSING,
    title: "Missing landmark",
    severity: IssueSeverity.WARNING,
    description: "A page should expose landmarks, and usually a main landmark.",
  },
  [RuleId.FOCUS_POSITIVE_TABINDEX]: {
    rule: RuleId.FOCUS_POSITIVE_TABINDEX,
    title: "Positive tabindex",
    severity: IssueSeverity.WARNING,
    description:
      "Positive tabindex values reorder focus unpredictably; prefer 0 and DOM order.",
  },
  [RuleId.FOCUS_HIDDEN]: {
    rule: RuleId.FOCUS_HIDDEN,
    title: "Focusable hidden node",
    severity: IssueSeverity.ERROR,
    description:
      "Nodes hidden from assistive technology must not remain keyboard focusable.",
  },
  [RuleId.FOCUS_NOT_FOCUSABLE]: {
    rule: RuleId.FOCUS_NOT_FOCUSABLE,
    title: "Interactive node not focusable",
    severity: IssueSeverity.WARNING,
    description:
      "Interactive roles should be reachable with the keyboard unless disabled.",
  },
  [RuleId.STATE_INVALID]: {
    rule: RuleId.STATE_INVALID,
    title: "Invalid ARIA state",
    severity: IssueSeverity.ERROR,
    description: "A state value does not match the type allowed by ARIA.",
  },
  [RuleId.STATE_UNKNOWN]: {
    rule: RuleId.STATE_UNKNOWN,
    title: "Unknown ARIA state",
    severity: IssueSeverity.WARNING,
    description: "The state key is not part of the supported ARIA vocabulary.",
  },
  [RuleId.STATE_ROLE_MISMATCH]: {
    rule: RuleId.STATE_ROLE_MISMATCH,
    title: "State not supported by role",
    severity: IssueSeverity.WARNING,
    description: "The node declares a state that its role does not support.",
  },
  [RuleId.CONTRAST_FAIL]: {
    rule: RuleId.CONTRAST_FAIL,
    title: "Insufficient color contrast",
    severity: IssueSeverity.ERROR,
    description: "Text and meaningful graphics must meet WCAG AA thresholds.",
  },
  [RuleId.CONTRAST_INVALID]: {
    rule: RuleId.CONTRAST_INVALID,
    title: "Invalid color value",
    severity: IssueSeverity.ERROR,
    description:
      "Foreground and background colors must be parseable hex values.",
  },
  [RuleId.LIST_STRUCTURE]: {
    rule: RuleId.LIST_STRUCTURE,
    title: "Invalid list structure",
    severity: IssueSeverity.WARNING,
    description: "List roles should own listitem children and nothing else.",
  },
  [RuleId.TREE_TOO_DEEP]: {
    rule: RuleId.TREE_TOO_DEEP,
    title: "Tree too deep",
    severity: IssueSeverity.ERROR,
    description: "The declarative tree exceeds the supported nesting depth.",
  },
};

export const RULE_IDS: readonly RuleId[] = Object.values(RuleId);

export interface ValidationIssue {
  readonly code: string;
  readonly message: string;
  readonly path: string;
}

export interface UiNode {
  readonly id: string;
  readonly role: string;
  readonly label: string;
  readonly description: string;
  readonly text: string;
  readonly state: Readonly<Record<string, unknown>>;
  readonly children: readonly UiNode[];
  readonly focusable: boolean | null;
  readonly foreground: string;
  readonly background: string;
  readonly textSize: TextSize;
}

export interface AuditIssue {
  readonly rule: RuleId;
  readonly severity: IssueSeverity;
  readonly path: string;
  readonly message: string;
  readonly hint: string;
  readonly nodeId: string;
}

export interface AuditReport {
  readonly issues: readonly AuditIssue[];
  readonly nodeCount: number;
  readonly maxDepth: number;
  readonly rules: readonly RuleId[];
  readonly score: number;
  readonly passed: boolean;
  readonly counts: Readonly<Record<IssueSeverity, number>>;
}

export interface ContrastSample {
  readonly label: string;
  readonly foreground: string;
  readonly background: string;
  readonly ratio: number;
  readonly large: boolean;
  readonly minimum: number | null;
}

export interface MessageIssue {
  readonly code: string;
  readonly message: string;
  readonly key: string;
  readonly locale: string;
}

export interface TranslationResult {
  readonly key: string;
  readonly text: string;
  readonly locale: string;
  readonly keyUsed: string;
  readonly found: boolean;
  readonly issues: readonly MessageIssue[];
}

export interface LocaleCatalog {
  readonly locale: string;
  readonly messages: Readonly<Record<string, string>>;
  readonly fallbacks: readonly string[];
  readonly label: string;
}

export interface ReadingTokens {
  readonly fontFamily: string;
  readonly fontSize: number;
  readonly lineHeight: number;
  readonly letterSpacing: number;
  readonly wordSpacing: number;
  readonly paragraphSpacing: number;
  readonly maxWidth: number;
}

export interface MotionContext {
  readonly reducedMotion: boolean;
  readonly preference: MotionPreference;
  readonly essential: boolean;
}

export interface KeyChord {
  readonly modifiers: readonly Modifier[];
  readonly key: string;
}

export interface ShortcutSpec {
  readonly id: string;
  readonly title: string;
  readonly chord: KeyChord;
  readonly scope: string;
  readonly description: string;
  readonly allowInEditable: boolean;
}

export interface KeyboardConflict {
  readonly chord: KeyChord;
  readonly shortcutIds: readonly string[];
  readonly kind: ConflictKind;
  readonly severity: IssueSeverity;
  readonly hint: string;
}

export interface A11ySettings {
  readonly locale: string;
  readonly readingMode: ReadingMode;
  readonly motionPreference: MotionPreference;
  readonly reducedMotion: boolean;
  readonly highContrast: boolean;
}

export interface ServiceEvent {
  readonly sequence: number;
  readonly action: string;
  readonly detail: Readonly<Record<string, unknown>>;
  readonly revision: number;
}

export interface ApiMeta {
  readonly requestId: string;
  readonly page: number;
  readonly perPage: number;
  readonly total: number;
  readonly etag: string;
  readonly version: string;
}

export interface ApiEnvelope<T> {
  readonly data: T;
  readonly meta: ApiMeta;
}

export interface ApiErrorBody {
  readonly code: string;
  readonly message: string;
  readonly details: Readonly<Record<string, unknown>>;
}

export interface ApiFailure {
  readonly error: ApiErrorBody;
  readonly meta: ApiMeta;
}

export interface ApiReply {
  readonly status: number;
  readonly body: Readonly<Record<string, unknown>>;
}

export const DEFAULT_SETTINGS: A11ySettings = {
  locale: DEFAULT_LOCALE,
  readingMode: ReadingMode.STANDARD,
  motionPreference: MotionPreference.FULL,
  reducedMotion: false,
  highContrast: false,
};

const SEVERITY_RANK: Readonly<Record<IssueSeverity, number>> = {
  [IssueSeverity.INFO]: 0,
  [IssueSeverity.WARNING]: 1,
  [IssueSeverity.ERROR]: 2,
};

const LOCALE_PATTERN = /^[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})*$/;

export function severityRank(severity: IssueSeverity): number {
  return SEVERITY_RANK[severity];
}

export function severityDominates(
  candidate: IssueSeverity,
  minimum: IssueSeverity,
): boolean {
  return severityRank(candidate) >= severityRank(minimum);
}

export function isIssueSeverity(value: unknown): value is IssueSeverity {
  return (
    value === IssueSeverity.INFO ||
    value === IssueSeverity.WARNING ||
    value === IssueSeverity.ERROR
  );
}

export function isRuleId(value: unknown): value is RuleId {
  return typeof value === "string" && RULE_IDS.includes(value as RuleId);
}

export function ruleMeta(rule: RuleId): RuleMeta {
  return RULE_META[rule];
}

export function wcagLevel(ratio: number, large = false): string {
  if (ratio >= (large ? AAA_LARGE : AAA_NORMAL)) return "AAA";
  if (ratio >= (large ? AA_LARGE : AA_NORMAL)) return "AA";
  if (ratio >= AA_LARGE) return "AA Large";
  return "Fail";
}

export function meetsAA(ratio: number, large = false): boolean {
  return ratio >= (large ? AA_LARGE : AA_NORMAL);
}

export function meetsAAA(ratio: number, large = false): boolean {
  return ratio >= (large ? AAA_LARGE : AAA_NORMAL);
}

export function requiredRatio(large = false, uiComponent = false): number {
  if (uiComponent) return UI_COMPONENT;
  return large ? AA_LARGE : AA_NORMAL;
}

export function normalizeLocale(raw: string): string {
  if (typeof raw !== "string") {
    throw new Error("Locale must be a string");
  }
  const text = raw.trim().replace(/_/g, "-");
  if (text.length === 0 || !LOCALE_PATTERN.test(text)) {
    throw new Error(`Invalid locale tag: ${raw}`);
  }
  const parts = text.split("-");
  const normalized = [parts[0].toLowerCase()];
  for (const part of parts.slice(1)) {
    if (/^[A-Za-z]{4}$/.test(part)) normalized.push(titleCase(part));
    else if (/^[A-Za-z]{2,3}$/.test(part)) normalized.push(part.toUpperCase());
    else normalized.push(part);
  }
  return normalized.join("-");
}

export function languageOf(locale: string): string {
  return normalizeLocale(locale).split("-")[0];
}

export function directionForLocale(locale: string): Direction {
  return RTL_LANGUAGES.includes(languageOf(locale))
    ? Direction.RTL
    : Direction.LTR;
}

export function isRtlLocale(locale: string): boolean {
  return directionForLocale(locale) === Direction.RTL;
}

export function localeLabel(locale: string): string {
  const normalized = normalizeLocale(locale);
  return (
    LOCALE_LABELS[normalized] ??
    LOCALE_LABELS[languageOf(normalized)] ??
    normalized
  );
}

export function titleCase(value: string): string {
  return value
    .split(/[\s_-]+/)
    .filter((part) => part.length > 0)
    .map((part) => part[0].toUpperCase() + part.slice(1).toLowerCase())
    .join(" ");
}

export function trimText(value: string, limit: number): string {
  if (limit < 0) return "";
  return value.length <= limit ? value : value.slice(0, limit);
}

export function validationIssue(
  code: string,
  message: string,
  path = "",
): ValidationIssue {
  if (code.trim().length === 0 || message.trim().length === 0) {
    throw new Error("Validation issue code and message cannot be blank");
  }
  return { code, message, path };
}

export function formatIssue(issue: ValidationIssue): string {
  return issue.path
    ? `${issue.path}: ${issue.code} (${issue.message})`
    : `${issue.code}: ${issue.message}`;
}

export function firstIssue(
  issues: readonly ValidationIssue[],
): ValidationIssue | null {
  return issues.length === 0 ? null : issues[0];
}

export function canonicalJson(value: unknown): string {
  return JSON.stringify(sortValue(value));
}

function sortValue(value: unknown): unknown {
  if (Array.isArray(value)) return value.map((entry) => sortValue(entry));
  if (value !== null && typeof value === "object") {
    const record = value as Record<string, unknown>;
    const result: Record<string, unknown> = {};
    for (const key of Object.keys(record).sort()) {
      result[key] = sortValue(record[key]);
    }
    return result;
  }
  return value;
}

export function stableChecksum(value: unknown): string {
  const text = canonicalJson(value);
  let hash = 2166136261;
  for (let index = 0; index < text.length; index += 1) {
    hash ^= text.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return (hash >>> 0).toString(16).padStart(8, "0");
}

export function uniqueStrings(values: readonly string[]): string[] {
  return [...new Set(values)];
}

export function sortedUnique(values: readonly string[]): string[] {
  return uniqueStrings(values).sort((left, right) => left.localeCompare(right));
}

export function makeNode(
  partial: Partial<UiNode> & { id: string; role: string },
): UiNode {
  const node: UiNode = {
    id: partial.id,
    role: partial.role.trim().toLowerCase(),
    label: partial.label ?? "",
    description: partial.description ?? "",
    text: partial.text ?? "",
    state: { ...(partial.state ?? {}) },
    children: [...(partial.children ?? [])],
    focusable: partial.focusable ?? null,
    foreground: partial.foreground ?? "",
    background: partial.background ?? "",
    textSize: partial.textSize ?? TextSize.NORMAL,
  };
  if (node.id.trim().length === 0 || node.id.length > MAX_NODE_ID_LENGTH) {
    throw new Error(`Invalid node id: ${node.id}`);
  }
  if (node.role.length === 0) {
    throw new Error("Node role cannot be blank");
  }
  if (node.label.length > MAX_LABEL_LENGTH) {
    throw new Error("Node label is too long");
  }
  if (node.description.length > MAX_DESCRIPTION_LENGTH) {
    throw new Error("Node description is too long");
  }
  if (node.text.length > MAX_TEXT_LENGTH) {
    throw new Error("Node text is too long");
  }
  if (![TextSize.NORMAL, TextSize.LARGE].includes(node.textSize)) {
    throw new Error(`Unknown text size: ${String(node.textSize)}`);
  }
  return node;
}

export function nodeFromWire(raw: Readonly<Record<string, unknown>>): UiNode {
  if (raw === null || typeof raw !== "object") {
    throw new Error("Node payload must be an object");
  }
  if (typeof raw.id !== "string" || typeof raw.role !== "string") {
    throw new Error("Node payload requires string id and role");
  }
  const state = raw.state;
  if (state !== undefined && state !== null && typeof state !== "object") {
    throw new Error("Node state must be an object");
  }
  const children = raw.children;
  if (children !== undefined && children !== null && !Array.isArray(children)) {
    throw new Error("Node children must be an array");
  }
  return makeNode({
    id: raw.id,
    role: raw.role,
    label: typeof raw.label === "string" ? raw.label : "",
    description: typeof raw.description === "string" ? raw.description : "",
    text: typeof raw.text === "string" ? raw.text : "",
    state: (state ?? {}) as Record<string, unknown>,
    children: ((children ?? []) as readonly Record<string, unknown>[]).map(
      (entry) => nodeFromWire(entry),
    ),
    focusable: typeof raw.focusable === "boolean" ? raw.focusable : null,
    foreground: typeof raw.foreground === "string" ? raw.foreground : "",
    background: typeof raw.background === "string" ? raw.background : "",
    textSize:
      raw.text_size === TextSize.LARGE ? TextSize.LARGE : TextSize.NORMAL,
  });
}

export function nodeToWire(node: UiNode): Record<string, unknown> {
  return {
    id: node.id,
    role: node.role,
    label: node.label,
    description: node.description,
    text: node.text,
    state: { ...node.state },
    children: node.children.map((child) => nodeToWire(child)),
    focusable: node.focusable,
    foreground: node.foreground,
    background: node.background,
    text_size: node.textSize,
  };
}

export function demoTree(): UiNode {
  return makeNode({
    id: "root",
    role: "main",
    label: "Accessibility workbench",
    children: [
      makeNode({
        id: "title",
        role: "heading",
        text: "Accessibility & i18n",
        state: { level: 1 },
      }),
      makeNode({
        id: "sections",
        role: "navigation",
        label: "Sections",
        children: [
          makeNode({ id: "nav-audit", role: "link", text: "Audit" }),
          makeNode({ id: "nav-locales", role: "link", text: "Locales" }),
          makeNode({
            id: "theme-toggle",
            role: "button",
            label: "Toggle theme",
            state: { pressed: false },
          }),
        ],
      }),
      makeNode({ id: "logo", role: "img" }),
      makeNode({
        id: "contrast-heading",
        role: "heading",
        text: "Contrast",
        state: { level: 3 },
      }),
      makeNode({ id: "save", role: "button" }),
      makeNode({
        id: "search",
        role: "textbox",
        label: "Search",
        state: { expanded: "yes" },
      }),
      makeNode({
        id: "results",
        role: "list",
        children: [
          makeNode({
            id: "result-1",
            role: "listitem",
            text: "Contrast rules",
          }),
          makeNode({
            id: "result-2",
            role: "paragraph",
            text: "Not a list item",
          }),
        ],
      }),
      makeNode({
        id: "muted-sample",
        role: "paragraph",
        text: "Muted sample",
        foreground: "#9a9a9a",
        background: "#ffffff",
      }),
    ],
  });
}
