/**
 * Typed client for the v6 accessibility JSON API.
 *
 * The client is transport-agnostic: hand it a function that turns an
 * `A11yRequest` into an `ApiReply` (loopback HTTP, an in-memory router or a
 * test double) and it validates and decodes the wire payloads. Error replies
 * become `A11yClientError` with the backend's stable code, details and
 * structured issues.
 */

import { chordFromPayload } from "./keyboard";
import {
  API_VERSION,
  DEFAULT_LOCALE,
  IssueSeverity,
  ReadingMode,
  isRuleId,
  normalizeLocale,
  type A11ySettings,
  type ApiEnvelope,
  type ApiErrorBody,
  type ApiFailure,
  type ApiMeta,
  type ApiReply,
  type AuditIssue,
  type AuditReport,
  type ConflictKind,
  type ContrastSample,
  type KeyChord,
  type KeyboardConflict,
  type LocaleCatalog,
  type MessageIssue,
  type MotionLevel,
  type MotionPreference,
  type ReadingTokens,
  type RuleId,
  type ShortcutSpec,
  type TranslationResult,
  type ValidationIssue,
} from "./types";

export const A11yRoute = {
  HEALTH: "a11y.health",
  RULES: "a11y.rules",
  AUDIT: "a11y.audit",
  CONTRAST: "a11y.contrast",
  PALETTE: "a11y.palette",
  LOCALES: "a11y.locales",
  TRANSLATE: "a11y.translate",
  LOCALE_SET: "a11y.locale.set",
  CATALOG_PUT: "a11y.catalog.put",
  READING_MODES: "a11y.reading.modes",
  READING_SET: "a11y.reading.set",
  MOTION_RESOLVE: "a11y.motion.resolve",
  MOTION_SET: "a11y.motion.set",
  SHORTCUTS: "a11y.shortcuts",
  SHORTCUT_REGISTER: "a11y.shortcuts.register",
  SHORTCUT_CONFLICTS: "a11y.shortcuts.conflicts",
  SETTINGS_GET: "a11y.settings.get",
  SETTINGS_SET: "a11y.settings.set",
  SNAPSHOT: "a11y.snapshot",
  VALIDATE: "a11y.validate",
} as const;
export type A11yRoute = (typeof A11yRoute)[keyof typeof A11yRoute];

export const A11Y_ROUTE_SUMMARIES: Readonly<Record<string, string>> = {
  [A11yRoute.HEALTH]: "Subsystem counts and integrity",
  [A11yRoute.RULES]: "List audit rules",
  [A11yRoute.AUDIT]: "Audit a tree or the current tree",
  [A11yRoute.CONTRAST]: "Measure one contrast pair",
  [A11yRoute.PALETTE]: "Audit a named palette",
  [A11yRoute.LOCALES]: "List loaded locale catalogs",
  [A11yRoute.TRANSLATE]: "Resolve one message key",
  [A11yRoute.LOCALE_SET]: "Activate a locale",
  [A11yRoute.CATALOG_PUT]: "Add or merge a catalog",
  [A11yRoute.READING_MODES]: "List reading modes",
  [A11yRoute.READING_SET]: "Switch reading mode",
  [A11yRoute.MOTION_RESOLVE]: "Resolve motion without persisting",
  [A11yRoute.MOTION_SET]: "Persist motion preferences",
  [A11yRoute.SHORTCUTS]: "List shortcuts and conflicts",
  [A11yRoute.SHORTCUT_REGISTER]: "Register a shortcut",
  [A11yRoute.SHORTCUT_CONFLICTS]: "List shortcut conflicts",
  [A11yRoute.SETTINGS_GET]: "Read settings",
  [A11yRoute.SETTINGS_SET]: "Patch settings",
  [A11yRoute.SNAPSHOT]: "Export the service snapshot",
  [A11yRoute.VALIDATE]: "Validate every subsystem",
};

export interface A11yRequest {
  readonly route: A11yRoute | string;
  readonly payload: Readonly<Record<string, unknown>>;
}

export type A11yTransport = (
  request: A11yRequest,
) => ApiReply | Promise<ApiReply>;

export interface LocaleSummary {
  readonly locale: string;
  readonly label: string;
  readonly direction: string;
  readonly messageCount: number;
  readonly fallbacks: readonly string[];
}

export interface ReadingModeInfo {
  readonly mode: ReadingMode;
  readonly label: string;
  readonly description: string;
  readonly tokens: ReadingTokens;
}

export interface MotionResolution {
  readonly level: MotionLevel;
  readonly label: string;
  readonly scale: number;
  readonly durationMs: number;
}

export interface KeyboardListing {
  readonly shortcuts: readonly ShortcutSpec[];
  readonly scopes: readonly string[];
  readonly conflicts: readonly KeyboardConflict[];
}

export interface ShortcutRegistration {
  readonly shortcut: ShortcutSpec;
  readonly conflicts: readonly KeyboardConflict[];
}

export interface HealthSummary {
  readonly status: string;
  readonly revision: number;
  readonly activeLocale: string;
  readonly readingMode: string;
  readonly motion: string;
  readonly counts: Readonly<Record<string, number>>;
  readonly auditScore: number;
  readonly auditPassed: boolean;
}

export interface ValidationSummary {
  readonly ok: boolean;
  readonly issues: readonly ValidationIssue[];
  readonly health: HealthSummary;
}

export class A11yClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Readonly<Record<string, unknown>>;
  readonly issues: readonly ValidationIssue[];

  constructor(
    status: number,
    code: string,
    message: string,
    details: Readonly<Record<string, unknown>> = {},
  ) {
    super(message);
    this.name = "A11yClientError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.issues = decodeValidationIssues(details.issues);
  }

  asBody(): ApiErrorBody {
    return { code: this.code, message: this.message, details: this.details };
  }
}

export function decodeValidationIssues(
  value: unknown,
): readonly ValidationIssue[] {
  if (!Array.isArray(value)) return [];
  return value
    .filter(
      (entry): entry is Record<string, unknown> =>
        entry !== null && typeof entry === "object",
    )
    .map((entry) => ({
      code: typeof entry.code === "string" ? entry.code : "unknown",
      message: typeof entry.message === "string" ? entry.message : "",
      path: typeof entry.path === "string" ? entry.path : "",
    }));
}

function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function asString(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

function asNumber(value: unknown, fallback = 0): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function asBoolean(value: unknown, fallback = false): boolean {
  return typeof value === "boolean" ? value : fallback;
}

function asArray(value: unknown): readonly unknown[] {
  return Array.isArray(value) ? value : [];
}

export function makeApiMeta(overrides: Partial<ApiMeta> = {}): ApiMeta {
  return {
    requestId: overrides.requestId ?? "",
    page: overrides.page ?? 1,
    perPage: overrides.perPage ?? 50,
    total: overrides.total ?? 0,
    etag: overrides.etag ?? "",
    version: overrides.version ?? API_VERSION,
  };
}

export function apiMetaFromWire(raw: unknown): ApiMeta {
  const record = asRecord(raw);
  return makeApiMeta({
    requestId: asString(record.request_id),
    page: asNumber(record.page, 1),
    perPage: asNumber(record.per_page, 50),
    total: asNumber(record.total, 0),
    etag: asString(record.etag),
    version: asString(record.version, API_VERSION),
  });
}

export function isApiEnvelope(value: unknown): value is ApiEnvelope<unknown> {
  if (value === null || typeof value !== "object") return false;
  const record = value as Record<string, unknown>;
  return (
    "data" in record && record.meta !== null && typeof record.meta === "object"
  );
}

export function isApiFailure(value: unknown): value is ApiFailure {
  if (value === null || typeof value !== "object") return false;
  const error = (value as Record<string, unknown>).error;
  if (error === null || typeof error !== "object") return false;
  const body = error as Record<string, unknown>;
  return typeof body.code === "string" && typeof body.message === "string";
}

export function failure(
  code: string,
  message: string,
  details: Readonly<Record<string, unknown>> = {},
): ApiFailure {
  if (code.trim().length === 0 || message.trim().length === 0) {
    throw new Error("API error code and message cannot be blank");
  }
  return { error: { code, message, details }, meta: makeApiMeta() };
}

export function envelope<T>(
  data: T,
  meta: Partial<ApiMeta> = {},
): ApiEnvelope<T> {
  return { data, meta: makeApiMeta({ ...meta, total: meta.total ?? 1 }) };
}

export function decodeAuditIssue(raw: unknown): AuditIssue {
  const record = asRecord(raw);
  const rule = record.rule;
  if (!isRuleId(rule)) {
    throw new Error(`Invalid audit rule: ${String(rule)}`);
  }
  const severity = asString(record.severity, IssueSeverity.ERROR);
  return {
    rule,
    severity: (Object.values(IssueSeverity) as string[]).includes(severity)
      ? (severity as IssueSeverity)
      : IssueSeverity.ERROR,
    path: asString(record.path),
    message: asString(record.message),
    hint: asString(record.hint),
    nodeId: asString(record.node_id),
  };
}

export function decodeAuditReport(raw: unknown): AuditReport {
  const record = asRecord(raw);
  const issues = asArray(record.issues).map((entry) => decodeAuditIssue(entry));
  const counts = asRecord(record.counts);
  return {
    issues,
    nodeCount: asNumber(record.node_count),
    maxDepth: asNumber(record.max_depth),
    rules: asArray(record.rules).filter(isRuleId) as readonly RuleId[],
    score: asNumber(record.score, 100),
    passed: asBoolean(record.passed, issues.length === 0),
    counts: {
      [IssueSeverity.ERROR]: asNumber(counts.error),
      [IssueSeverity.WARNING]: asNumber(counts.warning),
      [IssueSeverity.INFO]: asNumber(counts.info),
    },
  };
}

export function decodeContrastSample(raw: unknown): ContrastSample {
  const record = asRecord(raw);
  return {
    label: asString(record.label),
    foreground: asString(record.foreground),
    background: asString(record.background),
    ratio: asNumber(record.ratio),
    large: asBoolean(record.large),
    minimum: typeof record.minimum === "number" ? record.minimum : null,
  };
}

export function decodeMessageIssue(raw: unknown): MessageIssue {
  const record = asRecord(raw);
  return {
    code: asString(record.code),
    message: asString(record.message),
    key: asString(record.key),
    locale: asString(record.locale),
  };
}

export function decodeTranslation(raw: unknown): TranslationResult {
  const record = asRecord(raw);
  return {
    key: asString(record.key),
    text: asString(record.text),
    locale: asString(record.locale, DEFAULT_LOCALE),
    keyUsed: asString(record.key_used),
    found: asBoolean(record.found),
    issues: asArray(record.issues).map((entry) => decodeMessageIssue(entry)),
  };
}

export function decodeSettings(raw: unknown): A11ySettings {
  const record = asRecord(raw);
  return {
    locale: normalizeLocale(asString(record.locale, DEFAULT_LOCALE)),
    readingMode: Object.values(ReadingMode).includes(
      record.reading_mode as ReadingMode,
    )
      ? (record.reading_mode as ReadingMode)
      : ReadingMode.STANDARD,
    motionPreference: ["full", "subtle", "off"].includes(
      String(record.motion_preference),
    )
      ? (record.motion_preference as MotionPreference)
      : "full",
    reducedMotion: asBoolean(record.reduced_motion),
    highContrast: asBoolean(record.high_contrast),
  };
}

export function decodeKeyChord(raw: unknown): KeyChord {
  return chordFromPayload(raw);
}

export function decodeShortcut(raw: unknown): ShortcutSpec {
  const record = asRecord(raw);
  return {
    id: asString(record.id),
    title: asString(record.title),
    chord: decodeKeyChord(record.chord),
    scope: asString(record.scope, "global"),
    description: asString(record.description),
    allowInEditable: asBoolean(record.allow_in_editable),
  };
}

export function decodeKeyboardConflict(raw: unknown): KeyboardConflict {
  const record = asRecord(raw);
  const kind = asString(record.kind, "duplicate");
  return {
    chord: decodeKeyChord(record.chord),
    shortcutIds: asArray(record.shortcut_ids).map((entry) => String(entry)),
    kind: (["duplicate", "shadowed", "reserved"].includes(kind)
      ? kind
      : "duplicate") as ConflictKind,
    severity:
      asString(record.severity) === IssueSeverity.ERROR
        ? IssueSeverity.ERROR
        : IssueSeverity.WARNING,
    hint: asString(record.hint),
  };
}

export function decodeLocaleSummary(raw: unknown): LocaleSummary {
  const record = asRecord(raw);
  return {
    locale: asString(record.locale, DEFAULT_LOCALE),
    label: asString(record.label),
    direction: asString(record.direction, "ltr"),
    messageCount: asNumber(record.message_count),
    fallbacks: asArray(record.fallbacks).map((entry) => String(entry)),
  };
}

export function decodeReadingTokens(raw: unknown): ReadingTokens {
  const record = asRecord(raw);
  return {
    fontFamily: asString(record.font_family),
    fontSize: asNumber(record.font_size),
    lineHeight: asNumber(record.line_height, 1.5),
    letterSpacing: asNumber(record.letter_spacing),
    wordSpacing: asNumber(record.word_spacing),
    paragraphSpacing: asNumber(record.paragraph_spacing),
    maxWidth: asNumber(record.max_width, 760),
  };
}

export function decodeReadingModeInfo(raw: unknown): ReadingModeInfo {
  const record = asRecord(raw);
  const mode = asString(record.mode, ReadingMode.STANDARD);
  return {
    mode: (Object.values(ReadingMode) as string[]).includes(mode)
      ? (mode as ReadingMode)
      : ReadingMode.STANDARD,
    label: asString(record.label),
    description: asString(record.description),
    tokens: decodeReadingTokens(record.tokens),
  };
}

export function decodeMotionResolution(raw: unknown): MotionResolution {
  const record = asRecord(raw);
  const level = asString(record.level, "full");
  return {
    level: (["full", "subtle", "off"].includes(level)
      ? level
      : "full") as MotionLevel,
    label: asString(record.label),
    scale: asNumber(record.scale, 1),
    durationMs: asNumber(record.duration_ms),
  };
}

export function decodeHealth(raw: unknown): HealthSummary {
  const record = asRecord(raw);
  const counts = asRecord(record.counts);
  const audit = asRecord(record.audit);
  const decodedCounts: Record<string, number> = {};
  for (const key of Object.keys(counts).sort()) {
    decodedCounts[key] = asNumber(counts[key]);
  }
  return {
    status: asString(record.status, "degraded"),
    revision: asNumber(record.revision),
    activeLocale: asString(record.active_locale, DEFAULT_LOCALE),
    readingMode: asString(record.reading_mode, ReadingMode.STANDARD),
    motion: asString(record.motion),
    counts: decodedCounts,
    auditScore: asNumber(audit.score, 100),
    auditPassed: asBoolean(audit.passed),
  };
}

export function decodeKeyboardListing(raw: unknown): KeyboardListing {
  const record = asRecord(raw);
  return {
    shortcuts: asArray(record.shortcuts).map((entry) => decodeShortcut(entry)),
    scopes: asArray(record.scopes).map((entry) => String(entry)),
    conflicts: asArray(record.conflicts).map((entry) =>
      decodeKeyboardConflict(entry),
    ),
  };
}

export function decodeLocaleCatalog(raw: unknown): LocaleCatalog {
  const record = asRecord(raw);
  const messages = asRecord(record.messages);
  const decoded: Record<string, string> = {};
  for (const key of Object.keys(messages).sort()) {
    decoded[key] = asString(messages[key]);
  }
  return {
    locale: asString(record.locale, DEFAULT_LOCALE),
    messages: decoded,
    fallbacks: asArray(record.fallbacks).map((entry) => String(entry)),
    label: asString(record.label),
  };
}

export class A11yClient {
  private counter = 0;

  constructor(private readonly transport: A11yTransport) {}

  nextRequestId(): string {
    this.counter += 1;
    return `a11y-${String(this.counter).padStart(6, "0")}`;
  }

  async call<T = unknown>(
    route: A11yRoute | string,
    payload: Readonly<Record<string, unknown>> = {},
  ): Promise<T> {
    const reply = await this.transport({ route, payload });
    const body: unknown = reply.body;
    if (isApiFailure(body)) {
      throw new A11yClientError(
        reply.status,
        body.error.code,
        body.error.message,
        body.error.details,
      );
    }
    if (!isApiEnvelope(body)) {
      throw new A11yClientError(
        reply.status,
        "invalid_envelope",
        "Transport did not return an API envelope",
      );
    }
    return body.data as T;
  }

  async health(): Promise<HealthSummary> {
    return decodeHealth(await this.call(A11yRoute.HEALTH));
  }

  async rules(): Promise<readonly RuleId[]> {
    const data = asRecord(await this.call(A11yRoute.RULES));
    return asArray(data.rules)
      .map((entry) => asRecord(entry).rule)
      .filter(isRuleId) as readonly RuleId[];
  }

  async audit(
    tree?: Readonly<Record<string, unknown>>,
    rules?: readonly RuleId[],
  ): Promise<AuditReport> {
    const payload: Record<string, unknown> = {};
    if (tree !== undefined) payload.tree = tree;
    if (rules !== undefined) payload.rules = rules;
    return decodeAuditReport(await this.call(A11yRoute.AUDIT, payload));
  }

  async contrast(
    foreground: string,
    background: string,
    options: { large?: boolean; label?: string } = {},
  ): Promise<ContrastSample> {
    return decodeContrastSample(
      await this.call(A11yRoute.CONTRAST, {
        foreground,
        background,
        large: options.large ?? false,
        label: options.label ?? "",
      }),
    );
  }

  async translate(
    key: string,
    options: {
      locale?: string;
      params?: Readonly<Record<string, unknown>>;
      count?: number;
    } = {},
  ): Promise<TranslationResult> {
    const payload: Record<string, unknown> = {
      key,
      params: options.params ?? {},
    };
    if (options.locale !== undefined) payload.locale = options.locale;
    if (options.count !== undefined) payload.count = options.count;
    return decodeTranslation(await this.call(A11yRoute.TRANSLATE, payload));
  }

  async locales(): Promise<{
    active: string;
    locales: readonly LocaleSummary[];
  }> {
    const data = asRecord(await this.call(A11yRoute.LOCALES));
    return {
      active: asString(data.active, DEFAULT_LOCALE),
      locales: asArray(data.locales).map((entry) => decodeLocaleSummary(entry)),
    };
  }

  async switchLocale(
    locale: string,
  ): Promise<{ settings: A11ySettings; direction: string }> {
    const data = asRecord(await this.call(A11yRoute.LOCALE_SET, { locale }));
    return {
      settings: decodeSettings(data.settings),
      direction: asString(data.direction, "ltr"),
    };
  }

  async addCatalog(catalog: LocaleCatalog): Promise<LocaleCatalog> {
    return decodeLocaleCatalog(
      await this.call(A11yRoute.CATALOG_PUT, {
        locale: catalog.locale,
        messages: catalog.messages,
        fallbacks: catalog.fallbacks,
        label: catalog.label,
      }),
    );
  }

  async readingModes(): Promise<{
    active: ReadingMode;
    modes: readonly ReadingModeInfo[];
  }> {
    const data = asRecord(await this.call(A11yRoute.READING_MODES));
    const modes = asArray(data.modes).map((entry) =>
      decodeReadingModeInfo(entry),
    );
    const active = asString(data.active, ReadingMode.STANDARD);
    return {
      active: (Object.values(ReadingMode) as string[]).includes(active)
        ? (active as ReadingMode)
        : ReadingMode.STANDARD,
      modes,
    };
  }

  async setReadingMode(
    mode: ReadingMode,
  ): Promise<{ settings: A11ySettings; tokens: ReadingTokens }> {
    const data = asRecord(await this.call(A11yRoute.READING_SET, { mode }));
    return {
      settings: decodeSettings(data.settings),
      tokens: decodeReadingTokens(data.tokens),
    };
  }

  async resolveMotion(
    preference: MotionPreference,
    reducedMotion = false,
  ): Promise<MotionResolution> {
    return decodeMotionResolution(
      await this.call(A11yRoute.MOTION_RESOLVE, {
        preference,
        reduced_motion: reducedMotion,
      }),
    );
  }

  async setMotion(
    preference: MotionPreference,
    reducedMotion?: boolean,
  ): Promise<{ level: MotionLevel; settings: A11ySettings }> {
    const payload: Record<string, unknown> = { preference };
    if (reducedMotion !== undefined) payload.reduced_motion = reducedMotion;
    const data = asRecord(await this.call(A11yRoute.MOTION_SET, payload));
    const level = asString(data.level, "full");
    return {
      level: (["full", "subtle", "off"].includes(level)
        ? level
        : "full") as MotionLevel,
      settings: decodeSettings(data.settings),
    };
  }

  async shortcuts(): Promise<KeyboardListing> {
    return decodeKeyboardListing(await this.call(A11yRoute.SHORTCUTS));
  }

  async registerShortcut(
    shortcut: Omit<ShortcutSpec, "allowInEditable"> & {
      allowInEditable?: boolean;
    },
  ): Promise<ShortcutRegistration> {
    const data = asRecord(
      await this.call(A11yRoute.SHORTCUT_REGISTER, {
        id: shortcut.id,
        title: shortcut.title,
        chord: shortcut.chord.key,
        scope: shortcut.scope,
        description: shortcut.description,
        allow_in_editable: shortcut.allowInEditable ?? false,
      }),
    );
    return {
      shortcut: decodeShortcut(data.shortcut),
      conflicts: asArray(data.conflicts).map((entry) =>
        decodeKeyboardConflict(entry),
      ),
    };
  }

  async conflicts(): Promise<readonly KeyboardConflict[]> {
    const data = asRecord(await this.call(A11yRoute.SHORTCUT_CONFLICTS));
    return asArray(data.conflicts).map((entry) =>
      decodeKeyboardConflict(entry),
    );
  }

  async settings(): Promise<A11ySettings> {
    return decodeSettings(await this.call(A11yRoute.SETTINGS_GET));
  }

  async patchSettings(
    patch: Readonly<Record<string, unknown>>,
  ): Promise<A11ySettings> {
    return decodeSettings(await this.call(A11yRoute.SETTINGS_SET, patch));
  }

  async snapshot(): Promise<Readonly<Record<string, unknown>>> {
    return asRecord(await this.call(A11yRoute.SNAPSHOT));
  }

  async validate(): Promise<ValidationSummary> {
    const data = asRecord(await this.call(A11yRoute.VALIDATE));
    const validation = asRecord(data.validation);
    return {
      ok: asBoolean(validation.ok),
      issues: decodeValidationIssues(validation.issues),
      health: decodeHealth(data.health),
    };
  }
}

export function routingTransport(
  handlers: Readonly<
    Record<string, (payload: Readonly<Record<string, unknown>>) => unknown>
  >,
  options: { version?: string } = {},
): A11yTransport {
  let counter = 0;
  return (request) => {
    counter += 1;
    const meta = makeApiMeta({
      requestId: `a11y-${String(counter).padStart(6, "0")}`,
      version: options.version ?? API_VERSION,
    });
    const handler = handlers[request.route];
    if (handler === undefined) {
      return {
        status: 404,
        body: {
          error: {
            code: "unknown_route",
            message: `Unknown route: ${request.route}`,
            details: {},
          },
          meta,
        },
      };
    }
    try {
      return { status: 200, body: { data: handler(request.payload), meta } };
    } catch (error) {
      return {
        status: 400,
        body: {
          error: {
            code: "invalid_request",
            message: error instanceof Error ? error.message : String(error),
            details: {},
          },
          meta,
        },
      };
    }
  };
}

export function describeRoutes(): readonly {
  readonly name: string;
  readonly summary: string;
}[] {
  return Object.keys(A11Y_ROUTE_SUMMARIES)
    .sort()
    .map((name) => ({ name, summary: A11Y_ROUTE_SUMMARIES[name] }));
}

export function isSuccess(reply: ApiReply): boolean {
  return reply.status >= 200 && reply.status < 300;
}

export function errorOf(reply: ApiReply): ApiErrorBody | null {
  return isApiFailure(reply.body) ? reply.body.error : null;
}
