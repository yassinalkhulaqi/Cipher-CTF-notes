import assert from "node:assert/strict";
import test from "node:test";

import {
  AA_LARGE,
  AA_NORMAL,
  DEFAULT_SETTINGS,
  Direction,
  IssueSeverity,
  KNOWN_STATES,
  LocaleCatalog,
  MotionLevel,
  MotionPreference,
  NODE_ROLES,
  PSEUDO_LOCALE,
  RULE_IDS,
  RULE_META,
  ReadingMode,
  RuleId,
  TextSize,
  canonicalJson,
  demoTree,
  directionForLocale,
  formatIssue,
  isRtlLocale,
  isRuleId,
  localeLabel,
  makeNode,
  meetsAA,
  meetsAAA,
  nodeFromWire,
  nodeToWire,
  normalizeLocale,
  ruleMeta,
  severityDominates,
  severityRank,
  stableChecksum,
  titleCase,
  trimText,
  uniqueStrings,
  validationIssue,
  wcagLevel,
  type LocaleCatalog as LocaleCatalogType,
  type ShortcutSpec,
} from "../src/features/v6-a11y-i18n/types";
import {
  ContrastError,
  adjustForeground,
  auditPair,
  auditPalette,
  bestForeground,
  compositeColor,
  contrastRatio,
  contrastSummary,
  describeRatio,
  failingSamples,
  formatHexColor,
  isDarkColor,
  mixColors,
  paletteMatrix,
  parseHexAlpha,
  parseHexColor,
  passesAA,
  passesAAA,
  relativeLuminance,
  sampleLevel,
  samplePasses,
  sampleRequired,
  thresholdFor,
  worstSample,
} from "../src/features/v6-a11y-i18n/contrast";
import {
  MessageError,
  basePluralKey,
  catalogIndex,
  catalogIssues,
  directionLabel,
  fallbackChain,
  formatMessage,
  formatMessageSafe,
  localeChain,
  mergeCatalogs,
  missingKeys,
  placeholders,
  pluralCandidates,
  pluralCategory,
  pluralKey,
  pseudoCatalog,
  pseudoLocalize,
  resolveMessage,
  resolveText,
} from "../src/features/v6-a11y-i18n/locale";
import {
  MOTION_LEVEL_LABELS,
  READING_TOKENS,
  availableReadingModes,
  isReadingMode,
  mergeReadingTokens,
  motionCss,
  motionDuration,
  motionLabel,
  motionScale,
  readingCss,
  readingModeDescription,
  readingModeLabel,
  readingTokens,
  resolveMotion,
  resolveMotionFrom,
  shouldAnimate,
} from "../src/features/v6-a11y-i18n/reading";
import {
  DEFAULT_SHORTCUTS,
  KeyboardError,
  RESERVED_CHORDS,
  chordFromPayload,
  chordId,
  chordsEqual,
  detectConflicts,
  formatChord,
  hasBlockingConflict,
  isModifier,
  keyLabel,
  matchesChord,
  normalizeKey,
  parseChord,
  registerShortcut,
  shortcutById,
  shortcutRows,
  shortcutScopes,
  shortcutsByScope,
  unregisterShortcut,
} from "../src/features/v6-a11y-i18n/keyboard";
import {
  accessibleName,
  auditScore,
  auditTree,
  buildReport,
  byRule,
  isNodeFocusable,
  isNodeTabbable,
  issuesByRule,
  issuesForNode,
  nodeTabindex,
  ruleCatalog,
  stateRoleMismatch,
  summarizeReport,
  validateStateValue,
  walkTree,
} from "../src/features/v6-a11y-i18n/audit";
import {
  canSwitchTo,
  conflictsOf,
  describeState,
  directionOf,
  failingRules,
  initialState,
  isDefaultLocale,
  issueCounts,
  issuesBySeverity,
  availableLocales,
  readingModeOptions,
  reduceA11y,
  replayActions,
  resolveCatalogLocale,
  tokensOf,
  useA11yStore,
  type A11yAction,
  type A11yState,
} from "../src/features/v6-a11y-i18n/state";
import {
  A11Y_ROUTE_SUMMARIES,
  A11yClient,
  A11yClientError,
  A11yRoute,
  apiMetaFromWire,
  decodeAuditReport,
  decodeContrastSample,
  decodeHealth,
  decodeKeyboardConflict,
  decodeLocaleCatalog,
  decodeMotionResolution,
  decodeReadingModeInfo,
  decodeSettings,
  decodeShortcut,
  decodeTranslation,
  decodeValidationIssues,
  describeRoutes,
  envelope,
  errorOf,
  failure,
  isApiEnvelope,
  isApiFailure,
  isSuccess,
  makeApiMeta,
  routingTransport,
  type A11yRequest,
  type A11yTransport,
} from "../src/features/v6-a11y-i18n/api";

function catalog(
  locale: string,
  messages: Record<string, string>,
  fallbacks: string[] = [],
): LocaleCatalogType {
  return { locale, messages, fallbacks, label: locale };
}

function testCatalogs(): Record<string, LocaleCatalogType> {
  return catalogIndex([
    catalog("en", {
      greet: "Hello {name}",
      "items.one": "{count} item",
      "items.other": "{count} items",
      only_en: "English only",
    }),
    catalog(
      "ar",
      {
        greet: "مرحبا {name}",
        "items.zero": "لا عناصر",
        "items.one": "عنصر واحد",
        "items.two": "عنصران",
        "items.few": "{count} عناصر",
        "items.many": "{count} عنصرا",
        "items.other": "{count} عنصر",
      },
      ["en"],
    ),
  ]);
}

function cleanTree() {
  return makeNode({
    id: "app",
    role: "main",
    children: [
      makeNode({
        id: "nav",
        role: "navigation",
        label: "Primary",
        children: [makeNode({ id: "home", role: "link", text: "Home" })],
      }),
      makeNode({
        id: "title",
        role: "heading",
        text: "Dashboard",
        state: { level: 1 },
      }),
      makeNode({
        id: "body",
        role: "paragraph",
        text: "Hello",
        foreground: "#111111",
        background: "#ffffff",
      }),
      makeNode({
        id: "refresh",
        role: "button",
        label: "Refresh",
        state: { expanded: false },
      }),
    ],
  });
}

test("types: locales normalize, label and expose direction", () => {
  assert.equal(normalizeLocale("EN_us"), "en-US");
  assert.equal(normalizeLocale("ar-eg"), "ar-EG");
  assert.equal(normalizeLocale("en_XA"), "en-XA");
  assert.throws(() => normalizeLocale(""));
  assert.throws(() => normalizeLocale("english language"));
  assert.equal(directionForLocale("ar-EG"), Direction.RTL);
  assert.equal(directionForLocale("en"), Direction.LTR);
  assert.equal(isRtlLocale("he"), true);
  assert.equal(isRtlLocale("fr-CA"), false);
  assert.equal(localeLabel("ar"), "العربية");
  assert.equal(localeLabel("en-GB"), "English");
  assert.equal(localeLabel("xx"), "xx");
});

test("types: severity helpers rank and compare", () => {
  assert.equal(severityRank(IssueSeverity.ERROR), 2);
  assert.ok(severityDominates(IssueSeverity.ERROR, IssueSeverity.WARNING));
  assert.ok(!severityDominates(IssueSeverity.INFO, IssueSeverity.WARNING));
  assert.deepEqual(
    [IssueSeverity.INFO, IssueSeverity.WARNING, IssueSeverity.ERROR],
    ["info", "warning", "error"],
  );
});

test("types: WCAG thresholds classify ratios", () => {
  assert.equal(wcagLevel(7.5), "AAA");
  assert.equal(wcagLevel(4.6), "AA");
  assert.equal(wcagLevel(3.2), "AA Large");
  assert.equal(wcagLevel(1.5), "Fail");
  assert.equal(wcagLevel(4.6, true), "AAA");
  assert.ok(meetsAA(AA_NORMAL));
  assert.ok(!meetsAA(AA_NORMAL - 0.1));
  assert.ok(meetsAA(AA_LARGE + 0.1, true));
  assert.ok(meetsAAA(7));
  assert.ok(!meetsAAA(4.5));
});

test("types: rule metadata covers every rule", () => {
  assert.equal(RULE_IDS.length, 17);
  for (const rule of RULE_IDS) {
    assert.ok(isRuleId(rule));
    assert.equal(ruleMeta(rule).rule, rule);
    assert.ok(["error", "warning", "info"].includes(RULE_META[rule].severity));
  }
  assert.ok(!isRuleId("a11y.nope"));
});

test("types: validation helpers produce stable diagnostics", () => {
  const issue = validationIssue("invalid", "Bad value", "field");
  assert.equal(issue.code, "invalid");
  assert.equal(formatIssue(issue), "field: invalid (Bad value)");
  assert.equal(formatIssue(validationIssue("x", "y")), "x: y");
  assert.throws(() => validationIssue("", "message"));
  assert.throws(() => validationIssue("code", ""));
});

test("types: canonical JSON and checksums are deterministic", () => {
  assert.equal(
    canonicalJson({ b: 2, a: [1, { d: 4, c: 3 }] }),
    '{"a":[1,{"c":3,"d":4}],"b":2}',
  );
  assert.equal(stableChecksum({ a: 1, b: 2 }), stableChecksum({ b: 2, a: 1 }));
  assert.equal(stableChecksum({ a: 1 }).length, 8);
  assert.equal(trimText("abcdef", 3), "abc");
  assert.equal(trimText("ab", 3), "ab");
  assert.equal(titleCase("hello-world_test"), "Hello World Test");
  assert.deepEqual(uniqueStrings(["b", "a", "b"]), ["b", "a"]);
});

test("types: nodes validate, round trip and walk", () => {
  const node = makeNode({
    id: "root",
    role: "main",
    children: [makeNode({ id: "child", role: "button", text: "Go" })],
  });
  assert.equal(node.children[0].id, "child");
  assert.throws(() => makeNode({ id: "", role: "main" }));
  assert.throws(() => makeNode({ id: "x", role: "" }));
  const wire = nodeToWire(node);
  assert.equal(wire.text_size, "normal");
  const restored = nodeFromWire(wire);
  assert.equal(restored.children[0].role, "button");
  assert.throws(() => nodeFromWire({ id: "x" }));
  assert.throws(() => nodeFromWire({ id: "x", role: "main", children: "no" }));
});

test("types: demo tree exercises several rules", () => {
  const tree = demoTree();
  assert.equal(tree.role, "main");
  assert.ok(tree.children.length >= 6);
  assert.ok(walkTree(tree).length > tree.children.length);
});

test("contrast: hex parsing accepts short and long forms", () => {
  assert.deepEqual(parseHexColor("#000000"), [0, 0, 0]);
  assert.deepEqual(parseHexColor("#fff"), [255, 255, 255]);
  assert.deepEqual(parseHexColor("102030"), [16, 32, 48]);
  assert.deepEqual(parseHexColor("#AbCdEf"), [171, 205, 239]);
  for (const bad of ["", "#12", "#zzzzzz", "red", "#12345"]) {
    assert.throws(() => parseHexColor(bad), ContrastError);
  }
  const [channels, alpha] = parseHexAlpha("#ff000080");
  assert.deepEqual(channels, [255, 0, 0]);
  assert.ok(Math.abs(alpha - 128 / 255) < 1e-9);
  assert.equal(formatHexColor([255.4, 16.6, 128]), "#ff1180");
  assert.throws(() => formatHexColor([1, 2]));
});

test("contrast: luminance and ratios match WCAG math", () => {
  assert.equal(relativeLuminance("#000000"), 0);
  assert.equal(relativeLuminance("#ffffff"), 1);
  assert.ok(Math.abs(relativeLuminance("#808080") - 0.2158) < 1e-3);
  assert.equal(contrastRatio("#000000", "#ffffff"), 21);
  assert.equal(contrastRatio("#ffffff", "#000000"), 21);
  assert.equal(contrastRatio("#abcdef", "#abcdef"), 1);
  const mid = contrastRatio("#777777", "#ffffff");
  assert.ok(Math.abs(mid - 4.478) < 1e-3);
  assert.ok(!passesAA(mid));
  assert.ok(passesAA(mid, true));
  assert.ok(isDarkColor("#000000"));
  assert.ok(!isDarkColor("#ffffff"));
});

test("contrast: mixing and alpha compositing", () => {
  assert.equal(mixColors("#000000", "#ffffff", 0.5), "#808080");
  assert.equal(mixColors("#000000", "#ffffff", 0), "#000000");
  assert.equal(mixColors("#000000", "#ffffff", 2), "#ffffff");
  assert.equal(compositeColor("#ff000080", "#ffffff"), "#ff7f7f");
  assert.equal(compositeColor("#000000", "#ffffff", 0), "#ffffff");
  assert.equal(compositeColor("#000000", "#ffffff", 1), "#000000");
  assert.throws(() => compositeColor("#000000", "#ffffff", 2), ContrastError);
});

test("contrast: samples and palettes audit deterministically", () => {
  const sample = auditPair("body", "#000000", "#ffffff");
  assert.equal(sample.ratio, 21);
  assert.equal(sampleRequired(sample), AA_NORMAL);
  assert.ok(samplePasses(sample));
  assert.equal(sampleLevel(sample), "AAA");
  const large = auditPair("display", "#777777", "#ffffff", { large: true });
  assert.equal(sampleRequired(large), AA_LARGE);
  assert.ok(samplePasses(large));
  assert.throws(() => auditPair("", "#000", "#fff"));
  const samples = auditPalette([
    ["#000000", "#ffffff"],
    ["muted", "#999999", "#ffffff"],
  ]);
  assert.deepEqual(
    samples.map((entry) => entry.label),
    ["#000000/#ffffff", "muted"],
  );
  assert.equal(contrastSummary(samples), "1/2 pairs pass AA");
  assert.equal(failingSamples(samples).length, 1);
  assert.equal(worstSample(samples)?.label, "muted");
  assert.equal(worstSample([]), null);
  assert.throws(() => auditPalette([["only"]] as never), ContrastError);
});

test("contrast: palette matrix enumerates unordered pairs", () => {
  const rows = paletteMatrix({
    ink: "#000000",
    paper: "#ffffff",
    gray: "#777777",
  });
  assert.equal(rows.length, 3);
  assert.deepEqual(rows[0].slice(0, 2), ["gray", "ink"]);
  assert.deepEqual(rows[2].slice(0, 2), ["ink", "paper"]);
  assert.equal(rows[2][2], 21);
  assert.throws(() => paletteMatrix({ bad: "nope" }), ContrastError);
});

test("contrast: suggestions and descriptions", () => {
  assert.equal(bestForeground("#ffffff"), "#000000");
  assert.equal(bestForeground("#000000"), "#ffffff");
  assert.throws(() => bestForeground("#ffffff", []), ContrastError);
  const adjusted = adjustForeground("#777777", "#ffffff");
  assert.ok(contrastRatio(adjusted, "#ffffff") >= 4.5);
  assert.equal(adjustForeground("#000000", "#ffffff"), "#000000");
  assert.throws(() => adjustForeground("#777777", "#ffffff", { steps: 0 }));
  assert.equal(describeRatio(4.83), "4.83:1 (AA)");
  assert.ok(describeRatio(21).includes("AAA"));
  assert.throws(() => describeRatio(0.5), ContrastError);
  assert.equal(thresholdFor("AAA"), 7);
  assert.equal(thresholdFor("AAA", true), 4.5);
  assert.equal(thresholdFor("AA", true), 3);
  assert.equal(thresholdFor("ui"), 3);
  assert.throws(() => thresholdFor("A+"), ContrastError);
  assert.ok(passesAAA(7));
  assert.ok(!passesAAA(4.6));
});

test("locale: plural rules for English, Arabic and French", () => {
  assert.equal(pluralCategory("ar", 0), "zero");
  assert.equal(pluralCategory("ar", 1), "one");
  assert.equal(pluralCategory("ar", 2), "two");
  assert.equal(pluralCategory("ar", 3), "few");
  assert.equal(pluralCategory("ar", 10), "few");
  assert.equal(pluralCategory("ar", 11), "many");
  assert.equal(pluralCategory("ar", 99), "many");
  assert.equal(pluralCategory("ar", 100), "other");
  assert.equal(pluralCategory("ar", 103), "few");
  assert.equal(pluralCategory("ar", 202), "other");
  assert.equal(pluralCategory("en", 0), "other");
  assert.equal(pluralCategory("en", 1), "one");
  assert.equal(pluralCategory("en", -1), "one");
  assert.equal(pluralCategory("en", 2), "other");
  assert.equal(pluralCategory("fr", 0), "one");
  assert.equal(pluralCategory("fr", 1_000_000), "many");
  assert.equal(pluralCategory("de", 1), "one");
  assert.equal(pluralCategory("de", 5), "other");
  assert.throws(() => pluralCategory("en", 1.5));
});

test("locale: plural keys and candidates", () => {
  assert.equal(pluralKey("items", "few"), "items.few");
  assert.deepEqual(pluralCandidates("items", "en", 1), [
    "items.one",
    "items.other",
    "items",
  ]);
  assert.deepEqual(pluralCandidates("items", "ar", 0), [
    "items.zero",
    "items.other",
    "items",
  ]);
  assert.deepEqual(pluralCandidates("items", "ar", 2), [
    "items.two",
    "items.other",
    "items",
  ]);
  assert.deepEqual(basePluralKey("items.one"), ["items", "one"]);
  assert.deepEqual(basePluralKey("items"), ["items", ""]);
  assert.deepEqual(basePluralKey("a.b.unknown"), ["a.b.unknown", ""]);
});

test("locale: placeholders scan around escapes", () => {
  assert.deepEqual(placeholders("Hi {a} {{b}} {c} {a}"), ["a", "c"]);
  assert.deepEqual(placeholders("plain"), []);
  assert.throws(() => placeholders("{broken"), MessageError);
});

test("locale: formatting interpolates and escapes", () => {
  assert.equal(formatMessage("Hello {name}", { name: "Ada" }), "Hello Ada");
  assert.equal(formatMessage("Count: {count}", { count: 3 }), "Count: 3");
  assert.equal(formatMessage("Ratio {value}", { value: 1.5 }), "Ratio 1.5");
  assert.equal(formatMessage("Flag {flag}", { flag: true }), "Flag true");
  assert.equal(formatMessage("Nothing {value}", { value: null }), "Nothing ");
  assert.equal(
    formatMessage("{{literal}} {name}", { name: "x" }),
    "{literal} x",
  );
  assert.equal(formatMessage("{{}}"), "{}");
});

test("locale: malformed templates raise coded errors", () => {
  const cases: readonly (readonly [string, string])[] = [
    ["Hello {name", "unclosed_brace"],
    ["Hello name}", "unmatched_brace"],
    ["Hello {bad name}", "invalid_placeholder"],
  ];
  for (const [template, code] of cases) {
    assert.throws(
      () => formatMessage(template),
      (error: unknown) => error instanceof MessageError && error.code === code,
    );
  }
  assert.throws(
    () => formatMessage("Hello {name}"),
    (error: unknown) =>
      error instanceof MessageError && error.code === "unknown_parameter",
  );
  assert.throws(
    () => formatMessage("Ratio {value}", { value: Number.POSITIVE_INFINITY }),
    MessageError,
  );
});

test("locale: safe formatting returns the raw template plus issues", () => {
  const [okText, okIssues] = formatMessageSafe("Hello {name}", { name: "Ada" });
  assert.equal(okText, "Hello Ada");
  assert.deepEqual(okIssues, []);
  const [rawText, issues] = formatMessageSafe("Hello {name}");
  assert.equal(rawText, "Hello {name}");
  assert.equal(issues[0].code, "unknown_parameter");
  assert.equal(issues[0].key, "");
});

test("locale: fallback chains prefer the most specific catalog", () => {
  assert.deepEqual(localeChain("ar-EG"), ["ar-EG", "ar", "en"]);
  assert.deepEqual(localeChain("en-XA"), ["en-XA", "en"]);
  assert.deepEqual(fallbackChain("ar-EG", ["ar", "en"]), ["ar", "en"]);
  assert.deepEqual(fallbackChain("de", ["ar", "en"]), ["en"]);
  assert.deepEqual(fallbackChain("de"), ["de", "en"]);
});

test("locale: catalogs index, merge and report missing keys", () => {
  const index = catalogIndex([
    catalog("en", { a: "A" }),
    catalog("en", { a: "A2", b: "B" }),
    catalog("ar", { c: "C" }),
  ]);
  assert.deepEqual(Object.keys(index), ["ar", "en"]);
  assert.deepEqual(index.en.messages, { a: "A2", b: "B" });
  const merged = mergeCatalogs([
    catalog("en", { a: "A" }),
    catalog("ar", { c: "C" }),
    catalog("en", { b: "B" }),
  ]);
  assert.deepEqual(
    merged.map((entry) => entry.locale),
    ["ar", "en"],
  );
  assert.deepEqual(missingKeys(index.en, ["a", "z", "b", "y"]), ["y", "z"]);
});

test("locale: resolution walks locale, plural and fallback chains", () => {
  const catalogs = testCatalogs();
  const plain = resolveMessage(catalogs, "greet", { params: { name: "Ada" } });
  assert.equal(plain.text, "Hello Ada");
  assert.equal(plain.locale, "en");
  assert.equal(plain.keyUsed, "greet");
  assert.ok(plain.found);
  const arabic = resolveMessage(catalogs, "greet", {
    locale: "ar-EG",
    params: { name: "Ada" },
  });
  assert.equal(arabic.text, "مرحبا Ada");
  assert.equal(arabic.locale, "ar");
  const cases: readonly (readonly [number, string])[] = [
    [0, "لا عناصر"],
    [1, "عنصر واحد"],
    [2, "عنصران"],
    [5, "5 عناصر"],
    [42, "42 عنصرا"],
    [100, "100 عنصر"],
  ];
  for (const [count, expected] of cases) {
    assert.equal(
      resolveMessage(catalogs, "items", { locale: "ar", count }).text,
      expected,
    );
  }
  const fallback = resolveMessage(catalogs, "only_en", { locale: "ar" });
  assert.equal(fallback.text, "English only");
  assert.equal(fallback.locale, "en");
  const french = resolveMessage(catalogs, "items", { locale: "fr", count: 1 });
  assert.equal(french.text, "1 item");
  assert.equal(french.locale, "en");
  assert.equal(french.keyUsed, "items.one");
  assert.equal(
    resolveText(catalogs, "greet", { params: { name: "Ada" } }),
    "Hello Ada",
  );
});

test("locale: resolution reports missing keys and format failures", () => {
  const catalogs = testCatalogs();
  const missing = resolveMessage(catalogs, "nope.nope");
  assert.equal(missing.found, false);
  assert.equal(missing.text, "nope.nope");
  assert.equal(missing.keyUsed, "");
  const broken = resolveMessage(catalogs, "greet");
  assert.equal(broken.found, false);
  assert.deepEqual(
    broken.issues.map((issue) => issue.code),
    ["unknown_parameter"],
  );
  assert.throws(() => resolveMessage(catalogs, " "), /blank/);
});

test("locale: catalog issues catch plurals, blanks and bad placeholders", () => {
  const issues = catalogIssues(
    catalog("en", {
      "items.one": "{count} item",
      "items.other": "{total} items",
      "rows.one": "{count} row",
      blank: "  ",
      broken: "{oops",
    }),
  );
  const codes = new Set(issues.map((issue) => issue.code));
  assert.ok(codes.has("placeholder_mismatch"));
  assert.ok(codes.has("missing_plural_other"));
  assert.ok(codes.has("blank_message"));
  assert.ok(codes.has("unclosed_brace"));
  assert.deepEqual(
    catalogIssues(catalog("en", { "ok.one": "{n} a", "ok.other": "{n} b" })),
    [],
  );
});

test("locale: pseudo localization accents but preserves placeholders", () => {
  assert.equal(pseudoLocalize("Hello {name}"), "⟦Ĥéļļó {name}··⟧");
  const pseudo = pseudoCatalog(catalog("en", { greet: "Hello {name}" }));
  assert.equal(pseudo.locale, PSEUDO_LOCALE);
  assert.ok(pseudo.messages.greet.startsWith("⟦"));
  assert.ok(pseudo.messages.greet.includes("{name}"));
  assert.deepEqual(pseudo.fallbacks, ["en"]);
  assert.equal(directionLabel("ar"), "rtl");
  assert.equal(directionLabel("en"), "ltr");
});

test("reading: every mode ships a token set", () => {
  assert.equal(availableReadingModes().length, 3);
  for (const mode of availableReadingModes()) {
    assert.ok(readingTokens(mode).fontSize > 0);
    assert.ok(readingModeLabel(mode).length > 0);
    assert.ok(readingModeDescription(mode).length > 0);
    assert.ok(isReadingMode(mode));
  }
  assert.ok(!isReadingMode("comic"));
  assert.equal(Object.keys(READING_TOKENS).length, 3);
});

test("reading: dyslexia tokens are roomier than standard", () => {
  const standard = readingTokens(ReadingMode.STANDARD);
  const dyslexia = readingTokens(ReadingMode.DYSLEXIA);
  assert.ok(dyslexia.fontSize > standard.fontSize);
  assert.ok(dyslexia.lineHeight > standard.lineHeight);
  assert.ok(dyslexia.letterSpacing > standard.letterSpacing);
  assert.ok(dyslexia.wordSpacing > standard.wordSpacing);
  assert.ok(dyslexia.maxWidth < standard.maxWidth);
  const high = readingTokens(ReadingMode.HIGH_CONTRAST);
  assert.ok(high.letterSpacing > standard.letterSpacing);
});

test("reading: token overrides are validated", () => {
  const base = readingTokens(ReadingMode.STANDARD);
  const merged = mergeReadingTokens(base, { fontSize: 22, maxWidth: 900 });
  assert.equal(merged.fontSize, 22);
  assert.equal(merged.maxWidth, 900);
  assert.equal(merged.fontFamily, base.fontFamily);
  assert.throws(() => mergeReadingTokens(base, { fontSize: 0 }));
  assert.throws(() => mergeReadingTokens(base, { maxWidth: 12.5 }));
  assert.throws(
    () => mergeReadingTokens(base, { nope: 1 } as never),
    /Unknown reading token/,
  );
});

test("reading: motion resolves from preference and environment", () => {
  const cases: readonly (readonly [
    MotionPreference,
    boolean,
    boolean,
    MotionLevel,
  ])[] = [
    [MotionPreference.FULL, false, false, MotionLevel.FULL],
    [MotionPreference.SUBTLE, false, false, MotionLevel.SUBTLE],
    [MotionPreference.OFF, false, false, MotionLevel.OFF],
    [MotionPreference.FULL, true, false, MotionLevel.OFF],
    [MotionPreference.FULL, true, true, MotionLevel.SUBTLE],
    [MotionPreference.OFF, false, true, MotionLevel.SUBTLE],
  ];
  for (const [preference, reducedMotion, essential, expected] of cases) {
    assert.equal(
      resolveMotion({ preference, reducedMotion, essential }),
      expected,
    );
    assert.equal(
      resolveMotionFrom(preference, { reducedMotion, essential }),
      expected,
    );
  }
  assert.equal(motionScale(MotionLevel.FULL), 1);
  assert.equal(motionScale(MotionLevel.SUBTLE), 0.6);
  assert.equal(motionScale(MotionLevel.OFF), 0);
  assert.equal(motionDuration(200, MotionLevel.FULL), 200);
  assert.equal(motionDuration(200, MotionLevel.SUBTLE), 120);
  assert.equal(motionDuration(200, MotionLevel.OFF), 0);
  assert.throws(() => motionDuration(-5, MotionLevel.FULL));
  assert.ok(shouldAnimate(MotionLevel.SUBTLE));
  assert.ok(!shouldAnimate(MotionLevel.OFF));
  assert.equal(motionLabel(MotionLevel.OFF), "No motion");
  assert.equal(MOTION_LEVEL_LABELS[MotionLevel.FULL], "Full motion");
  assert.equal(readingCss(ReadingMode.DYSLEXIA)["--v6-a11y-font-size"], "17px");
  assert.equal(
    motionCss(MotionLevel.SUBTLE)["--v6-a11y-motion-duration"],
    "132ms",
  );
  assert.equal(motionCss(MotionLevel.OFF)["--v6-a11y-motion-duration"], "0ms");
});

test("keyboard: chords parse aliases into a canonical id", () => {
  const cases: readonly (readonly [string, string])[] = [
    ["Ctrl+K", "ctrl+k"],
    ["shift+ctrl+K", "ctrl+shift+k"],
    ["Cmd+Option+P", "alt+meta+p"],
    ["super+shift+z", "shift+meta+z"],
    ["?", "?"],
    ["Escape", "escape"],
    ["Spacebar", "space"],
    ["Ctrl+Space", "ctrl+space"],
    ["ArrowUp", "arrowup"],
  ];
  for (const [raw, canonical] of cases) {
    assert.equal(chordId(parseChord(raw)), canonical);
  }
  const chord = parseChord("Shift+Ctrl+K");
  assert.deepEqual(chord.modifiers, ["ctrl", "shift"]);
  assert.ok(chordsEqual(chord, parseChord("ctrl+shift+k")));
  assert.ok(!chordsEqual(chord, parseChord("ctrl+k")));
  assert.equal(parseChord(parseChord("a")).key, "a");
});

test("keyboard: malformed chords are rejected", () => {
  for (const raw of ["", "   ", "ctrl", "ctrl+a+b", "hyper+k"]) {
    assert.throws(() => parseChord(raw), KeyboardError);
  }
  assert.throws(() => normalizeKey(""), KeyboardError);
  assert.ok(isModifier("Ctrl"));
  assert.ok(!isModifier("k"));
  assert.equal(normalizeKey("ESC"), "escape");
  assert.equal(keyLabel("escape"), "Esc");
  assert.equal(keyLabel("arrowdown"), "Down");
  assert.equal(keyLabel("k"), "K");
  assert.equal(keyLabel("f1"), "F1");
});

test("keyboard: display formatting adapts per platform", () => {
  const chord = parseChord("Shift+Ctrl+K");
  assert.equal(formatChord(chord), "Ctrl+Shift+K");
  assert.equal(formatChord(chord, "mac"), "⌃⇧K");
  assert.equal(formatChord(parseChord("?")), "?");
  assert.equal(formatChord(parseChord("Cmd+Option+P"), "mac"), "⌥⌘P");
});

test("keyboard: payloads decode from strings and objects", () => {
  const chord = parseChord("ctrl+shift+k");
  assert.ok(chordsEqual(chordFromPayload("ctrl+shift+k"), chord));
  assert.ok(
    chordsEqual(
      chordFromPayload({ modifiers: ["ctrl", "shift"], key: "k" }),
      chord,
    ),
  );
  assert.throws(() => chordFromPayload(42), KeyboardError);
});

test("keyboard: conflicts classify duplicates, shadows and reserved chords", () => {
  const spec = (id: string, chord: string, scope = "global"): ShortcutSpec => ({
    id,
    title: id,
    chord: parseChord(chord),
    scope,
    description: "",
    allowInEditable: false,
  });
  const duplicate = detectConflicts([spec("a", "ctrl+k"), spec("b", "Ctrl+K")]);
  assert.equal(duplicate.length, 1);
  assert.equal(duplicate[0].kind, "duplicate");
  assert.equal(duplicate[0].severity, "error");
  assert.deepEqual(duplicate[0].shortcutIds, ["a", "b"]);
  const shadowed = detectConflicts([
    spec("global.one", "ctrl+k", "global"),
    spec("local.one", "ctrl+k", "dialog"),
  ]);
  assert.equal(shadowed.length, 1);
  assert.equal(shadowed[0].kind, "shadowed");
  assert.equal(shadowed[0].severity, "warning");
  const reserved = detectConflicts([spec("close", "ctrl+w")]);
  assert.equal(reserved.length, 1);
  assert.equal(reserved[0].kind, "reserved");
  assert.deepEqual(detectConflicts(DEFAULT_SHORTCUTS), []);
  assert.ok(RESERVED_CHORDS.includes("ctrl+w"));
});

test("keyboard: registry helpers stay sorted and replace by id", () => {
  const spec = (id: string, chord: string): ShortcutSpec => ({
    id,
    title: id,
    chord: parseChord(chord),
    scope: "global",
    description: "",
    allowInEditable: false,
  });
  let shortcuts: readonly ShortcutSpec[] = DEFAULT_SHORTCUTS;
  assert.equal(shortcuts.length, 10);
  shortcuts = registerShortcut(shortcuts, spec("b.extra", "ctrl+j"));
  assert.equal(shortcuts.length, 11);
  assert.equal(shortcuts[0].id, "b.extra");
  shortcuts = registerShortcut(shortcuts, spec("b.extra", "ctrl+m"));
  assert.equal(shortcuts.length, 11);
  assert.equal(shortcutById(shortcuts, "b.extra")?.chord.key, "m");
  assert.equal(shortcutById(shortcuts, "nope"), null);
  assert.equal(shortcutsByScope(shortcuts, "editor").length, 3);
  assert.deepEqual(shortcutScopes(shortcuts), ["dialog", "editor", "global"]);
  shortcuts = unregisterShortcut(shortcuts, "b.extra");
  assert.equal(shortcuts.length, 10);
  assert.equal(shortcutRows(shortcuts)[0][0], "command.palette");
  assert.ok(!hasBlockingConflict(detectConflicts(shortcuts)));
});

test("keyboard: chord lookup prefers the most specific scope", () => {
  const spec = (id: string, scope: string): ShortcutSpec => ({
    id,
    title: id,
    chord: parseChord("ctrl+s"),
    scope,
    description: "",
    allowInEditable: false,
  });
  const matches = matchesChord(
    [spec("global.save", "global"), spec("editor.save", "editor")],
    "Ctrl+S",
  );
  assert.deepEqual(
    matches.map((entry) => entry.id),
    ["editor.save", "global.save"],
  );
  assert.deepEqual(
    matchesChord(
      [spec("global.save", "global"), spec("editor.save", "editor")],
      "ctrl+s",
      "global",
    ).map((entry) => entry.id),
    ["global.save"],
  );
});

test("audit: demo tree finds the expected rule families", () => {
  const tree = demoTree();
  const report = auditTree(tree);
  assert.equal(report.nodeCount, walkTree(tree).length);
  assert.equal(report.maxDepth, 2);
  assert.equal(report.passed, false);
  assert.ok(report.score < 100);
  assert.equal(report.issues[0].severity, "error");
  const rules = new Set(report.issues.map((issue) => issue.rule));
  for (const rule of [
    RuleId.NAME_MISSING,
    RuleId.HEADING_ORDER,
    RuleId.STATE_INVALID,
    RuleId.LIST_STRUCTURE,
    RuleId.CONTRAST_FAIL,
  ]) {
    assert.ok(rules.has(rule), rule);
  }
  assert.ok(summarizeReport(report).endsWith(String(report.score)));
  assert.ok(Object.keys(byRule(report)).length > 0);
});

test("audit: a clean tree passes with a perfect score", () => {
  const report = auditTree(cleanTree());
  assert.deepEqual(report.issues, []);
  assert.ok(report.passed);
  assert.equal(report.score, 100);
  assert.deepEqual(report.counts, { error: 0, warning: 0, info: 0 });
});

test("audit: rule subsets restrict the report", () => {
  const report = auditTree(demoTree(), [RuleId.HEADING_ORDER]);
  assert.deepEqual(report.rules, [RuleId.HEADING_ORDER]);
  assert.ok(
    report.issues.every((issue) => issue.rule === RuleId.HEADING_ORDER),
  );
});

test("audit: duplicate ids, hidden focusables and tabindex", () => {
  const duplicates = auditTree(
    makeNode({
      id: "root",
      role: "main",
      children: [
        makeNode({ id: "dup", role: "paragraph", text: "a" }),
        makeNode({ id: "dup", role: "paragraph", text: "b" }),
      ],
    }),
  );
  const duplicateIssues = issuesByRule(duplicates, RuleId.ID_DUPLICATE);
  assert.equal(duplicateIssues.length, 1);
  assert.equal(duplicateIssues[0].path, "root.children[1]");

  const hidden = auditTree(
    makeNode({
      id: "root",
      role: "main",
      children: [
        makeNode({
          id: "hidden",
          role: "button",
          label: "Go",
          state: { hidden: true },
        }),
        makeNode({
          id: "group",
          role: "group",
          state: { hidden: true },
          children: [makeNode({ id: "inside", role: "link", text: "Inside" })],
        }),
      ],
    }),
  );
  assert.deepEqual(
    issuesByRule(hidden, RuleId.FOCUS_HIDDEN).map((issue) => issue.nodeId),
    ["hidden", "inside"],
  );

  const positive = auditTree(
    makeNode({
      id: "root",
      role: "main",
      children: [
        makeNode({
          id: "a",
          role: "button",
          label: "A",
          state: { tabindex: 2 },
        }),
      ],
    }),
  );
  assert.equal(
    issuesByRule(positive, RuleId.FOCUS_POSITIVE_TABINDEX).length,
    1,
  );
});

test("audit: invalid roles, colors and landmarks", () => {
  const invalidRole = auditTree(
    makeNode({
      id: "root",
      role: "main",
      children: [makeNode({ id: "weird", role: "widget" })],
    }),
  );
  assert.equal(issuesByRule(invalidRole, RuleId.ROLE_INVALID).length, 1);
  assert.ok(NODE_ROLES.length > 40);

  const invalidColor = auditTree(
    makeNode({
      id: "root",
      role: "main",
      children: [
        makeNode({
          id: "c",
          role: "paragraph",
          foreground: "#zzz",
          background: "#fff",
        }),
      ],
    }),
  );
  assert.equal(issuesByRule(invalidColor, RuleId.CONTRAST_INVALID).length, 1);

  const solo = auditTree(
    makeNode({ id: "solo", role: "paragraph", text: "x" }),
  );
  const landmarks = issuesByRule(solo, RuleId.LANDMARK_MISSING);
  assert.equal(landmarks.length, 1);
  assert.match(landmarks[0].message, /no landmark/);

  const noMain = auditTree(
    makeNode({
      id: "root",
      role: "navigation",
      label: "Nav",
      children: [makeNode({ id: "link", role: "link", text: "L" })],
    }),
  );
  assert.match(
    issuesByRule(noMain, RuleId.LANDMARK_MISSING)[0].message,
    /main/,
  );
});

test("audit: heading rules and state rules", () => {
  const headings = auditTree(
    makeNode({
      id: "root",
      role: "main",
      children: [
        makeNode({ id: "h", role: "heading", text: "Title" }),
        makeNode({ id: "empty", role: "heading", state: { level: 1 } }),
      ],
    }),
  );
  assert.equal(issuesByRule(headings, RuleId.HEADING_LEVEL).length, 1);
  assert.equal(issuesByRule(headings, RuleId.HEADING_EMPTY).length, 1);

  const states = auditTree(
    makeNode({
      id: "root",
      role: "main",
      children: [
        makeNode({
          id: "link",
          role: "link",
          text: "L",
          state: { checked: true },
        }),
        makeNode({
          id: "odd",
          role: "paragraph",
          text: "p",
          state: { mystery: 1 },
        }),
      ],
    }),
  );
  assert.equal(issuesByRule(states, RuleId.STATE_ROLE_MISMATCH).length, 1);
  assert.equal(issuesByRule(states, RuleId.STATE_UNKNOWN).length, 1);
  assert.ok(KNOWN_STATES.includes("expanded"));
});

test("audit: state helpers validate values and roles", () => {
  const cases: readonly (readonly [string, unknown, boolean])[] = [
    ["checked", true, true],
    ["checked", "mixed", true],
    ["checked", "yes", false],
    ["expanded", false, true],
    ["expanded", "yes", false],
    ["level", 2, true],
    ["level", 0, false],
    ["live", "polite", true],
    ["live", "loud", false],
    ["tabindex", -1, true],
    ["tabindex", "1", false],
    ["value_now", 1.5, true],
    ["value_now", Number.NaN, false],
  ];
  for (const [name, value, valid] of cases) {
    assert.equal(validateStateValue(name, value) === null, valid, name);
  }
  assert.equal(validateStateValue("mystery", 1), null);
  assert.equal(stateRoleMismatch("checkbox", "checked"), null);
  assert.ok(stateRoleMismatch("link", "checked"));
  assert.equal(stateRoleMismatch("button", "expanded"), null);
  assert.ok(stateRoleMismatch("paragraph", "expanded"));
  assert.equal(stateRoleMismatch("heading", "level"), null);
  assert.equal(stateRoleMismatch("widget", "checked"), null);
});

test("audit: node probes expose focus and name semantics", () => {
  const button = makeNode({ id: "a", role: "button", label: "Save" });
  assert.equal(accessibleName(button), "Save");
  assert.equal(
    accessibleName(makeNode({ id: "b", role: "button", text: "Go" })),
    "Go",
  );
  assert.equal(accessibleName(makeNode({ id: "c", role: "button" })), "");
  assert.ok(isNodeFocusable(button));
  assert.ok(isNodeTabbable(button));
  assert.ok(
    !isNodeFocusable(
      makeNode({ id: "d", role: "button", state: { disabled: true } }),
    ),
  );
  const programmatic = makeNode({
    id: "e",
    role: "button",
    state: { tabindex: -1 },
  });
  assert.ok(isNodeFocusable(programmatic));
  assert.ok(!isNodeTabbable(programmatic));
  assert.equal(nodeTabindex(programmatic), -1);
  assert.equal(nodeTabindex(makeNode({ id: "f", role: "button" })), null);
});

test("audit: report helpers and the rule catalog", () => {
  const report = auditTree(demoTree());
  assert.equal(ruleCatalog().length, RULE_IDS.length);
  assert.equal(ruleCatalog()[0].rule, [...RULE_IDS].sort()[0]);
  const first = report.issues[0];
  assert.equal(issuesForNode(report, first.nodeId).length >= 1, true);
  assert.ok(buildReport([], 1, 0, []).passed);
  assert.equal(auditScore(1, 1, 1), 100 - 12 - 4 - 1);
  assert.equal(auditScore(20, 20, 20), 0);
  assert.deepEqual(byRule(buildReport([], 0, 0, [])), {});
});

test("state: initial state mirrors the demo tree", () => {
  const state = initialState();
  assert.equal(state.settings.locale, "en");
  assert.equal(state.revision, 0);
  assert.equal(state.motion, MotionLevel.FULL);
  assert.ok(state.report.issues.length > 0);
  assert.deepEqual(availableLocales(state), ["ar", "en"]);
  assert.equal(directionOf(state), Direction.LTR);
  assert.equal(tokensOf(state).fontSize, 15);
  assert.equal(isDefaultLocale(state), true);
  assert.ok(canSwitchTo(state, "ar-EG"));
  assert.ok(!canSwitchTo(state, "zz"));
  assert.match(describeState(state), /en \(ltr\)/);
  assert.equal(readingModeOptions(state)[0], ReadingMode.STANDARD);
  assert.ok(Object.keys(failingRules(state)).length > 0);
});

test("state: locale actions resolve regional tags", () => {
  const state = initialState();
  const arabic = reduceA11y(state, { type: "locale/set", locale: "ar-EG" });
  assert.equal(arabic.settings.locale, "ar");
  assert.equal(arabic.revision, 1);
  assert.equal(directionOf(arabic), Direction.RTL);
  assert.match(arabic.status, /العربية/);
  const unknown = reduceA11y(arabic, { type: "locale/set", locale: "zz" });
  assert.equal(unknown.settings.locale, "ar");
  assert.match(unknown.status, /Unknown locale/);
  assert.equal(resolveCatalogLocale(state.catalogs, "ar-EG"), "ar");
  assert.equal(resolveCatalogLocale(state.catalogs, "zz"), null);
});

test("state: reading, motion and settings actions", () => {
  const state = initialState();
  const reading = reduceA11y(state, {
    type: "reading/set",
    mode: ReadingMode.DYSLEXIA,
  });
  assert.equal(reading.settings.readingMode, ReadingMode.DYSLEXIA);
  assert.equal(tokensOf(reading).fontSize, 17);
  const invalid = reduceA11y(state, {
    type: "reading/set",
    mode: "comic" as ReadingMode,
  });
  assert.equal(invalid.settings.readingMode, ReadingMode.STANDARD);
  assert.match(invalid.status, /Unknown reading mode/);

  const reduced = reduceA11y(state, {
    type: "motion/set",
    preference: MotionPreference.FULL,
    reducedMotion: true,
  });
  assert.equal(reduced.motion, MotionLevel.OFF);
  const subtle = reduceA11y(state, {
    type: "motion/set",
    preference: MotionPreference.SUBTLE,
  });
  assert.equal(subtle.motion, MotionLevel.SUBTLE);

  const patched = reduceA11y(state, {
    type: "settings/patch",
    patch: { highContrast: true, locale: "ar" },
  });
  assert.equal(patched.settings.highContrast, true);
  assert.equal(patched.settings.locale, "ar");
  const reset = reduceA11y(patched, { type: "settings/reset" });
  assert.deepEqual(reset.settings, DEFAULT_SETTINGS);
});

test("state: tree, shortcut and status actions", () => {
  const state = initialState();
  const clean = reduceA11y(state, { type: "tree/set", tree: cleanTree() });
  assert.ok(clean.report.passed);
  assert.match(clean.status, /Tree updated/);
  const reaudited = reduceA11y(clean, { type: "tree/audit" });
  assert.equal(reaudited.report.score, 100);

  const extra: ShortcutSpec = {
    id: "extra.key",
    title: "Extra",
    chord: parseChord("ctrl+k"),
    scope: "global",
    description: "",
    allowInEditable: false,
  };
  const registered = reduceA11y(state, {
    type: "shortcut/register",
    shortcut: extra,
  });
  assert.equal(registered.shortcuts.length, 11);
  assert.equal(conflictsOf(registered).length, 1);
  assert.match(registered.status, /conflict/);
  const removed = reduceA11y(registered, {
    type: "shortcut/remove",
    id: "extra.key",
  });
  assert.deepEqual(conflictsOf(removed), []);
  const status = reduceA11y(state, { type: "status/set", status: "hello" });
  assert.equal(status.status, "hello");
  assert.equal(reduceA11y(status, { type: "state/reset" }).revision, 0);
});

test("state: actions replay deterministically", () => {
  const actions: readonly A11yAction[] = [
    { type: "locale/set", locale: "ar" },
    { type: "reading/set", mode: ReadingMode.DYSLEXIA },
    { type: "motion/set", preference: MotionPreference.SUBTLE },
    { type: "tree/audit" },
  ];
  const left = replayActions(initialState(), actions);
  const right = replayActions(initialState(), actions);
  assert.deepEqual(left, right);
  assert.equal(left.revision, actions.length);
  assert.equal(issueCounts(left).error >= 1, true);
  assert.ok(issuesBySeverity(left, IssueSeverity.ERROR).length >= 1);
  const store = useA11yStore.getState();
  assert.equal(store.state.revision, 0);
  assert.equal(typeof store.dispatch, "function");
});

test("api: wire decoders normalize snake_case payloads", () => {
  assert.deepEqual(
    apiMetaFromWire({
      request_id: "a11y-000001",
      page: 2,
      per_page: 10,
      version: "6.0",
    }),
    {
      requestId: "a11y-000001",
      page: 2,
      perPage: 10,
      total: 0,
      etag: "",
      version: "6.0",
    },
  );
  const report = decodeAuditReport({
    issues: [
      {
        rule: RuleId.NAME_MISSING,
        severity: "error",
        path: "root",
        message: "m",
        hint: "h",
        node_id: "n",
      },
    ],
    node_count: 4,
    max_depth: 2,
    rules: [RuleId.NAME_MISSING, "nope"],
    score: 88,
    passed: false,
    counts: { error: 1, warning: 0, info: 0 },
  });
  assert.equal(report.issues[0].nodeId, "n");
  assert.deepEqual(report.rules, [RuleId.NAME_MISSING]);
  assert.equal(report.counts.error, 1);
  assert.throws(() => decodeAuditReport({ issues: [{ rule: "nope" }] }));
  const sample = decodeContrastSample({
    label: "body",
    foreground: "#000",
    background: "#fff",
    ratio: 21,
    large: false,
    minimum: null,
  });
  assert.equal(sample.ratio, 21);
  assert.equal(sample.minimum, null);
  const translation = decodeTranslation({
    key: "k",
    text: "t",
    locale: "ar",
    key_used: "k.other",
    found: true,
    issues: [{ code: "c", message: "m", key: "k", locale: "ar" }],
  });
  assert.equal(translation.keyUsed, "k.other");
  assert.equal(translation.issues[0].code, "c");
  const settings = decodeSettings({
    locale: "ar",
    reading_mode: "dyslexia",
    motion_preference: "subtle",
    reduced_motion: true,
    high_contrast: true,
  });
  assert.equal(settings.locale, "ar");
  assert.equal(settings.readingMode, ReadingMode.DYSLEXIA);
  assert.equal(settings.motionPreference, MotionPreference.SUBTLE);
  assert.equal(settings.reducedMotion, true);
  const shortcut = decodeShortcut({
    id: "x.y",
    title: "X",
    chord: { modifiers: ["ctrl"], key: "k" },
    scope: "global",
    description: "",
    allow_in_editable: true,
  });
  assert.equal(chordId(shortcut.chord), "ctrl+k");
  assert.equal(shortcut.allowInEditable, true);
  const conflict = decodeKeyboardConflict({
    chord: "ctrl+k",
    shortcut_ids: ["a", "b"],
    kind: "duplicate",
    severity: "error",
    hint: "h",
  });
  assert.equal(conflict.kind, "duplicate");
  assert.equal(conflict.severity, "error");
  assert.deepEqual(conflict.shortcutIds, ["a", "b"]);
  const locale = decodeLocaleCatalog({
    locale: "ar",
    messages: { b: "B", a: "A" },
    fallbacks: ["en"],
    label: "Arabic",
  });
  assert.deepEqual(Object.keys(locale.messages), ["a", "b"]);
  const health = decodeHealth({
    status: "ok",
    revision: 2,
    active_locale: "ar",
    reading_mode: "dyslexia",
    motion: "No motion",
    counts: { locales: 2 },
    audit: { score: 100, passed: true },
  });
  assert.equal(health.activeLocale, "ar");
  assert.equal(health.counts.locales, 2);
  assert.equal(health.auditPassed, true);
  const motion = decodeMotionResolution({
    level: "subtle",
    label: "Subtle motion",
    scale: 0.6,
    duration_ms: 132,
  });
  assert.equal(motion.level, "subtle");
  assert.equal(motion.durationMs, 132);
  const reading = decodeReadingModeInfo({
    mode: "standard",
    label: "Standard",
    description: "d",
    tokens: {
      font_family: "Inter",
      font_size: 15,
      line_height: 1.55,
      max_width: 760,
    },
  });
  assert.equal(reading.tokens.fontSize, 15);
  assert.deepEqual(
    decodeValidationIssues([{ code: "c", message: "m", path: "p" }, "nope"]),
    [{ code: "c", message: "m", path: "p" }],
  );
});

test("api: envelope helpers detect success and failure shapes", () => {
  const success = envelope({ value: 1 }, { requestId: "a11y-000001" });
  assert.ok(isApiEnvelope(success));
  assert.ok(!isApiFailure(success));
  const failureBody = failure("bad", "Something failed", { field: "x" });
  assert.ok(isApiFailure(failureBody));
  assert.ok(!isApiEnvelope(failureBody));
  assert.equal(failureBody.error.code, "bad");
  assert.throws(() => failure("", "message"));
  const reply = { status: 200, body: { ...success } };
  assert.ok(isSuccess(reply));
  assert.equal(errorOf(reply), null);
  const errorReply = { status: 404, body: { ...failureBody } };
  assert.ok(!isSuccess(errorReply));
  assert.equal(errorOf(errorReply)?.code, "bad");
  assert.equal(makeApiMeta().version, "6.0");
  assert.equal(
    describeRoutes().length,
    Object.keys(A11Y_ROUTE_SUMMARIES).length,
  );
});

test("api: client calls routes through an injected transport", async () => {
  const seen: A11yRequest[] = [];
  const transport = routingTransport({
    [A11yRoute.HEALTH]: () => ({
      status: "ok",
      revision: 1,
      active_locale: "en",
      reading_mode: "standard",
      motion: "Full motion",
      counts: { locales: 2 },
      audit: { score: 90, passed: false },
    }),
    [A11yRoute.AUDIT]: () => ({
      issues: [],
      node_count: 1,
      max_depth: 0,
      rules: [],
      score: 100,
      passed: true,
      counts: { error: 0, warning: 0, info: 0 },
    }),
    [A11yRoute.CONTRAST]: (payload) => ({
      label: payload.label,
      foreground: payload.foreground,
      background: payload.background,
      ratio: 21,
      large: false,
      minimum: null,
    }),
    [A11yRoute.TRANSLATE]: (payload) => ({
      key: payload.key,
      text: "Hello",
      locale: "en",
      key_used: payload.key,
      found: true,
      issues: [],
    }),
    [A11yRoute.LOCALES]: () => ({
      active: "en",
      locales: [
        {
          locale: "ar",
          label: "Arabic",
          direction: "rtl",
          message_count: 8,
          fallbacks: ["en"],
        },
      ],
    }),
    [A11yRoute.LOCALE_SET]: (payload) => ({
      settings: {
        locale: payload.locale,
        reading_mode: "standard",
        motion_preference: "full",
        reduced_motion: false,
        high_contrast: false,
      },
      direction: "rtl",
    }),
    [A11yRoute.READING_MODES]: () => ({ active: "standard", modes: [] }),
    [A11yRoute.READING_SET]: () => ({
      settings: {
        locale: "en",
        reading_mode: "dyslexia",
        motion_preference: "full",
        reduced_motion: false,
        high_contrast: false,
      },
      tokens: {
        font_family: "X",
        font_size: 17,
        line_height: 1.8,
        max_width: 680,
      },
    }),
    [A11yRoute.MOTION_RESOLVE]: () => ({
      level: "off",
      label: "No motion",
      scale: 0,
      duration_ms: 0,
    }),
    [A11yRoute.SHORTCUTS]: () => ({ shortcuts: [], scopes: [], conflicts: [] }),
    [A11yRoute.SHORTCUT_REGISTER]: () => ({
      shortcut: {
        id: "x.y",
        title: "X",
        chord: "ctrl+j",
        scope: "global",
        description: "",
        allow_in_editable: false,
      },
      conflicts: [],
    }),
    [A11yRoute.SETTINGS_GET]: () => ({
      locale: "en",
      reading_mode: "standard",
      motion_preference: "full",
      reduced_motion: false,
      high_contrast: false,
    }),
    [A11yRoute.SETTINGS_SET]: (payload) => ({
      locale: "en",
      reading_mode: "standard",
      motion_preference: "full",
      reduced_motion: false,
      high_contrast: payload.high_contrast === true,
    }),
    [A11yRoute.SNAPSHOT]: () => ({ version: "6.0" }),
    [A11yRoute.VALIDATE]: () => ({
      validation: { ok: true, issues: [] },
      health: {
        status: "ok",
        counts: {},
        audit: { score: 100, passed: true },
      },
    }),
  });
  const wrapped: A11yTransport = (request) => {
    seen.push(request);
    return transport(request);
  };
  const client = new A11yClient(wrapped);
  assert.equal(client.nextRequestId(), "a11y-000001");
  assert.equal(client.nextRequestId(), "a11y-000002");
  const health = await client.health();
  assert.equal(health.status, "ok");
  assert.equal(health.counts.locales, 2);
  const report = await client.audit();
  assert.ok(report.passed);
  const sample = await client.contrast("#000", "#fff", { label: "ink" });
  assert.equal(sample.label, "ink");
  assert.equal(sample.ratio, 21);
  const translated = await client.translate("greet", { count: 1 });
  assert.equal(translated.text, "Hello");
  const locales = await client.locales();
  assert.equal(locales.active, "en");
  assert.equal(locales.locales[0].messageCount, 8);
  const switched = await client.switchLocale("ar");
  assert.equal(switched.settings.locale, "ar");
  assert.equal(switched.direction, "rtl");
  const modes = await client.readingModes();
  assert.equal(modes.active, "standard");
  const reading = await client.setReadingMode(ReadingMode.DYSLEXIA);
  assert.equal(reading.tokens.fontSize, 17);
  const motion = await client.resolveMotion(MotionPreference.FULL, true);
  assert.equal(motion.level, "off");
  assert.equal(motion.durationMs, 0);
  const shortcuts = await client.shortcuts();
  assert.deepEqual(shortcuts.conflicts, []);
  const registered = await client.registerShortcut({
    id: "x.y",
    title: "X",
    chord: parseChord("ctrl+j"),
    scope: "global",
    description: "",
  });
  assert.equal(registered.shortcut.id, "x.y");
  const settings = await client.settings();
  assert.equal(settings.locale, "en");
  const patched = await client.patchSettings({ high_contrast: true });
  assert.equal(patched.highContrast, true);
  const snapshot = await client.snapshot();
  assert.equal(snapshot.version, "6.0");
  const validation = await client.validate();
  assert.ok(validation.ok);
  assert.equal(validation.health.auditPassed, true);
  assert.ok(seen.length >= 14);
  assert.ok(seen.every((request) => typeof request.route === "string"));
});

test("api: client surfaces backend errors with issues", async () => {
  const transport: A11yTransport = () => ({
    status: 404,
    body: {
      error: {
        code: "unknown_locale",
        message: "No catalog for locale: zz",
        details: {
          issues: [
            { code: "unknown_locale", message: "No catalog", path: "locale" },
          ],
        },
      },
      meta: makeApiMeta(),
    },
  });
  const client = new A11yClient(transport);
  await assert.rejects(
    () => client.switchLocale("zz"),
    (error: unknown) => {
      assert.ok(error instanceof A11yClientError);
      assert.equal(error.status, 404);
      assert.equal(error.code, "unknown_locale");
      assert.equal(error.issues[0].path, "locale");
      assert.equal(error.asBody().code, "unknown_locale");
      return true;
    },
  );
  const invalid: A11yTransport = () => ({ status: 200, body: {} });
  await assert.rejects(
    () => new A11yClient(invalid).health(),
    (error: unknown) =>
      error instanceof A11yClientError && error.code === "invalid_envelope",
  );
});

test("api: routing transport maps handlers and failures", async () => {
  let calls = 0;
  const transport = routingTransport({
    "demo.ok": () => ({ value: calls }),
    "demo.fail": () => {
      calls += 1;
      throw new Error("boom");
    },
  });
  const ok = await transport({ route: "demo.ok", payload: {} });
  assert.equal(ok.status, 200);
  assert.equal(isApiEnvelope(ok.body), true);
  const missing = await transport({ route: "demo.nope", payload: {} });
  assert.equal(missing.status, 404);
  assert.equal(errorOf(missing)?.code, "unknown_route");
  const failed = await transport({ route: "demo.fail", payload: {} });
  assert.equal(failed.status, 400);
  assert.equal(errorOf(failed)?.message, "boom");
  assert.equal(failure("x", "y").error.code, "x");
  assert.equal(TextSize.LARGE, "large");
});
