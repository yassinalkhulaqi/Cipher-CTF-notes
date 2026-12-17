import assert from "node:assert/strict";
import test from "node:test";

import {
  AA_NORMAL,
  DEFAULT_CONTRAST_PAIRS,
  auditPair,
  auditPalette,
  bestForeground,
  composite,
  contrastRatio,
  derivePalette,
  describeRatio,
  hexToHsl,
  hexToRgb,
  hslToHex,
  hslToRgb,
  mix,
  paletteColor,
  paletteMap,
  relativeLuminance,
  rgbToHex,
  rgbToHsl,
} from "../src/features/v6-theme-motion/palette";
import {
  BASE_TOKEN_VALUES,
  DENSITY_METRICS,
  TOKEN_SPECS,
  buildTheme,
  buildTokens,
  densityOverrides,
  densityProfile,
  diffTokens,
  mergeTokens,
  missingRequiredTokens,
  paletteOf,
  requiredTokenSpecs,
  summarizeChanges,
  themeSpec,
  tokenList,
  tokenMap,
  tokenSpec,
  tokenValue,
  tokensByGroup,
  validateTokenMap,
  withDensity,
  withMotion,
  withTokens,
} from "../src/features/v6-theme-motion/tokens";
import {
  EASING_CURVES,
  EMPHASIS_CAP_MS,
  SUBTLE_SCALE,
  TRANSITIONS,
  animatedTransitions,
  describeTransition,
  easingCurve,
  motionSummary,
  motionVariables,
  resolveMotion,
  resolveTransition,
  transitionByName,
  transitionSpec,
  transitionsByKind,
} from "../src/features/v6-theme-motion/motion";
import {
  ManifestValidationError,
  canonicalJson,
  countDeclarations,
  cssVariableName,
  declaration,
  escapeCssValue,
  escapeIdentifier,
  manifestDocument,
  manifestFromJson,
  manifestFromTheme,
  manifestRoundTrip,
  manifestSummary,
  manifestToJson,
  manifestToTheme,
  minifyCss,
  themeStylesheet,
  tokensToCss,
  validateManifest,
  validateSelector,
  valuesToCss,
} from "../src/features/v6-theme-motion/manifest";
import {
  DEFAULT_SEED,
  DEFAULT_TRANSITION,
  diffAgainst,
  initialState,
  metricsOf,
  motionPlanOf,
  paletteOf as paletteOfState,
  profileOf,
  stylesheetOf,
  themeLabReducer,
  contrastOf,
} from "../src/features/v6-theme-motion/state";
import {
  ThemeClient,
  ThemeClientError,
  ThemeRoute,
  emptyMeta,
  isApiEnvelope,
  isApiFailure,
  makeRequest,
  unwrap,
  type ApiReply,
  type ThemeRequest,
  type ThemeTransport,
} from "../src/features/v6-theme-motion/api";
import {
  COLOR_ROLES,
  ColorRole,
  Density,
  MotionPolicy,
  TokenGroup,
  TokenKind,
  ThemeMode,
  WcagLevel,
  isColorRole,
  isDensity,
  isHexColor,
  isMotionPolicy,
  isThemeMode,
  isTokenGroup,
  isTokenName,
  levelForRatio,
  normalizeHex,
  requiredRatio,
  themeIdFor,
  tokenGroupFromName,
  tokenKindFromValue,
} from "../src/features/v6-theme-motion/types";

test("hex colors normalize and convert", () => {
  assert.equal(normalizeHex("#ABC"), "#aabbcc");
  assert.equal(normalizeHex("aabbcc"), "#aabbcc");
  assert.equal(isHexColor("#aabbcc"), true);
  assert.equal(isHexColor("#AABBCC"), false);
  assert.equal(isHexColor(12), false);
  assert.deepEqual(hexToRgb("#123456"), [18, 52, 86]);
  assert.equal(rgbToHex([18, 52, 86]), "#123456");
  assert.equal(rgbToHex([300, -4, 127.6]), "#ff0080");
  assert.throws(() => normalizeHex("nope"), /Invalid hex color/);
  assert.throws(() => rgbToHex([1, 2]), /three color channels/);
});

test("hsl conversions round-trip", () => {
  for (const color of ["#3366ff", "#ff8800", "#2e7d32", "#101014", "#f2f4f8"]) {
    const [hue, saturation, lightness] = hexToHsl(color);
    assert.ok(hue >= 0 && hue < 360);
    assert.ok(saturation >= 0 && saturation <= 1);
    assert.ok(lightness >= 0 && lightness <= 1);
    assert.equal(hslToHex([hue, saturation, lightness]), color);
  }
  assert.equal(hslToHex([0, 1, 0.5]), "#ff0000");
  assert.equal(hslToHex([120, 1, 0.5]), "#00ff00");
  assert.equal(rgbToHsl([255, 0, 0])[0], 0);
  assert.deepEqual(hslToRgb([0, 1, 0.5]), [255, 0, 0]);
  assert.deepEqual(hslToRgb([360, 0, 0.5]), [128, 128, 128]);
});

test("relative luminance and contrast match WCAG", () => {
  assert.equal(relativeLuminance("#000000"), 0);
  assert.equal(relativeLuminance("#ffffff"), 1);
  assert.ok(Math.abs(contrastRatio("#000000", "#ffffff") - 21) < 1e-9);
  assert.equal(contrastRatio("#777777", "#777777"), 1);
  assert.equal(
    contrastRatio("#123456", "#abcdef"),
    contrastRatio("#abcdef", "#123456"),
  );
  assert.equal(bestForeground("#101010"), "#ffffff");
  assert.equal(bestForeground("#fafafa"), "#000000");
  assert.throws(() => relativeLuminance("nope"), /Invalid hex/);
});

test("contrast levels and required ratios", () => {
  assert.equal(levelForRatio(8), WcagLevel.AAA);
  assert.equal(levelForRatio(5), WcagLevel.AA);
  assert.equal(levelForRatio(3.2, true), WcagLevel.AA_LARGE);
  assert.equal(levelForRatio(2), WcagLevel.FAIL);
  assert.equal(levelForRatio(2.5, true), WcagLevel.FAIL);
  assert.equal(requiredRatio(WcagLevel.AAA), 7);
  assert.equal(requiredRatio(WcagLevel.AA), 4.5);
  assert.equal(requiredRatio(WcagLevel.AA_LARGE), 3);
  assert.throws(() => levelForRatio(0.5), /Invalid contrast ratio/);
});

test("auditPair measures one pair against a minimum", () => {
  const sample = auditPair("#000000", "#ffffff", { pair: "ink on paper" });
  assert.equal(sample.pair, "ink on paper");
  assert.equal(sample.level, WcagLevel.AAA);
  assert.equal(sample.required, AA_NORMAL);
  assert.equal(sample.passed, true);
  const large = auditPair("#949494", "#ffffff", { largeText: true });
  assert.equal(large.required, 3);
  const strict = auditPair("#777777", "#ffffff", { minimum: WcagLevel.AAA });
  assert.equal(strict.required, 7);
  assert.equal(strict.passed, false);
});

test("palette derivation is deterministic and complete", () => {
  const first = derivePalette("#3366ff", ThemeMode.DARK);
  const second = derivePalette("#3366ff", ThemeMode.DARK);
  assert.deepEqual(first, second);
  assert.equal(first.swatches.length, COLOR_ROLES.length);
  assert.deepEqual(
    first.swatches.map((swatch) => swatch.role).sort(),
    [...COLOR_ROLES].sort(),
  );
  const light = derivePalette("#3366ff", ThemeMode.LIGHT);
  assert.notEqual(
    paletteColor(light, ColorRole.BACKGROUND),
    paletteColor(first, ColorRole.BACKGROUND),
  );
  assert.notEqual(
    paletteColor(
      derivePalette("#ff8800", ThemeMode.DARK),
      ColorRole.BACKGROUND,
    ),
    paletteColor(first, ColorRole.BACKGROUND),
  );
  assert.throws(() => paletteColor(first, "nope" as ColorRole), /no role/);
  const map = paletteMap(first);
  assert.equal(map["color.primary"], paletteColor(first, ColorRole.PRIMARY));
});

test("primary contrast color always clears AA on primary", () => {
  for (const seed of ["#3366ff", "#ffdd00", "#111111", "#eeeeee"]) {
    for (const mode of [ThemeMode.LIGHT, ThemeMode.DARK]) {
      const palette = derivePalette(seed, mode);
      assert.ok(
        contrastRatio(
          paletteColor(palette, ColorRole.PRIMARY_CONTRAST),
          paletteColor(palette, ColorRole.PRIMARY),
        ) >= 4.5,
        `${seed} ${mode}`,
      );
    }
  }
});

test("derived palettes pass the default contrast pairs", () => {
  for (const seed of ["#2563eb", "#ff8800", "#000000", "#ffffff", "#2e7d32"]) {
    for (const mode of [ThemeMode.LIGHT, ThemeMode.DARK]) {
      const report = auditPalette(derivePalette(seed, mode));
      assert.equal(report.samples.length, DEFAULT_CONTRAST_PAIRS.length);
      assert.equal(report.passed, true, `${seed} ${mode}: ${report.summary}`);
      assert.notEqual(report.worst, null);
    }
  }
});

test("contrast report aggregates failures", () => {
  const report = auditPalette(derivePalette("#3366ff", ThemeMode.DARK), [
    [ColorRole.TEXT, ColorRole.BACKGROUND, false],
    [ColorRole.BORDER, ColorRole.BACKGROUND, false],
  ]);
  assert.ok(report.failures.length >= 1);
  assert.equal(report.passed, false);
  assert.ok(report.summary.includes("pairs pass"));
  assert.equal(report.failures[0].passed, false);
});

test("describeRatio, composite and mix", () => {
  assert.equal(describeRatio(21), "21.00:1 (AAA)");
  assert.equal(describeRatio(1.2), "1.20:1 (FAIL)");
  assert.equal(composite("#ffffff", "#000000", 0.5), "#808080");
  assert.equal(composite("#ffffff", "#000000", 0), "#000000");
  assert.equal(mix("#000000", "#ffffff", 0.5), "#808080");
  assert.equal(mix("#000000", "#ffffff", -1), "#000000");
  assert.equal(mix("#000000", "#ffffff", 2), "#ffffff");
});

test("token vocabulary is consistent", () => {
  const names = TOKEN_SPECS.map((spec) => spec.name);
  assert.equal(new Set(names).size, names.length);
  assert.ok(names.length >= 70);
  assert.equal(tokenSpec("color.text")?.group, TokenGroup.COLOR);
  assert.equal(tokenSpec("nope.nope"), null);
  assert.equal(requiredTokenSpecs().length, TOKEN_SPECS.length);
  const baseNames = new Set(Object.keys(BASE_TOKEN_VALUES));
  const nonColorSpecs = TOKEN_SPECS.filter(
    (spec) => spec.group !== TokenGroup.COLOR,
  ).map((spec) => spec.name);
  assert.deepEqual(baseNames, new Set(nonColorSpecs));
});

test("token helpers infer groups and kinds", () => {
  assert.equal(tokenGroupFromName("color.text"), TokenGroup.COLOR);
  assert.equal(tokenGroupFromName("font.size"), TokenGroup.TYPOGRAPHY);
  assert.equal(tokenGroupFromName("z.modal"), TokenGroup.Z_INDEX);
  assert.equal(tokenGroupFromName("nope.x"), null);
  assert.equal(tokenKindFromValue("#aabbcc"), TokenKind.COLOR);
  assert.equal(tokenKindFromValue("120ms"), TokenKind.DURATION);
  assert.equal(tokenKindFromValue("cubic-bezier(0,0,1,1)"), TokenKind.EASING);
  assert.equal(tokenKindFromValue("12px"), TokenKind.DIMENSION);
  assert.equal(tokenKindFromValue("4"), TokenKind.INTEGER);
  assert.equal(tokenKindFromValue("1.5"), TokenKind.NUMBER);
  assert.equal(
    tokenKindFromValue("0 1px 2px rgba(0,0,0,0.2)"),
    TokenKind.SHADOW,
  );
  assert.equal(
    tokenKindFromValue("system-ui, sans-serif"),
    TokenKind.FONT_FAMILY,
  );
});

test("token maps merge, sort and diff", () => {
  const base = tokenMap({ "spacing.2": "8px", "spacing.1": "4px" });
  assert.deepEqual(Object.keys(base), ["spacing.1", "spacing.2"]);
  const merged = mergeTokens(base, {
    "spacing.1": "6px",
    "color.new": "#123456",
  });
  assert.equal(merged["spacing.1"], "6px");
  assert.equal(merged["color.new"], "#123456");
  const changes = diffTokens(base, merged);
  const kinds = Object.fromEntries(
    changes.map((change) => [change.name, change.kind]),
  );
  assert.deepEqual(kinds, { "color.new": "added", "spacing.1": "changed" });
  const removed = diffTokens(merged, tokenMap({ "spacing.2": "8px" }));
  assert.ok(removed.some((change) => change.kind === "removed"));
  assert.deepEqual(summarizeChanges(changes), {
    added: 1,
    removed: 0,
    changed: 1,
  });
  assert.equal(tokenValue(base, "spacing.1"), "4px");
  assert.equal(tokenValue(base, "missing", "0px"), "0px");
});

test("buildTokens combines base values with a palette", () => {
  const tokens = buildTokens("#3366ff", ThemeMode.DARK);
  assert.equal(tokens["spacing.4"], "16px");
  assert.equal(
    tokens["color.primary"],
    paletteMap(derivePalette("#3366ff", ThemeMode.DARK))["color.primary"],
  );
  assert.equal(missingRequiredTokens(tokens).length, 0);
  const overridden = buildTokens("#3366ff", ThemeMode.DARK, {
    "spacing.4": "18px",
  });
  assert.equal(overridden["spacing.4"], "18px");
});

test("token listing groups by design-system group", () => {
  const tokens = buildTokens("#3366ff", ThemeMode.DARK);
  const list = tokenList(tokens);
  assert.deepEqual(
    list.map((token) => token.name),
    Object.keys(tokens).sort(),
  );
  const grouped = tokensByGroup(tokens);
  assert.equal(grouped[TokenGroup.COLOR]?.length, COLOR_ROLES.length);
  assert.ok((grouped[TokenGroup.SPACING]?.length ?? 0) > 0);
});

test("token map validation reports structured issues", () => {
  assert.deepEqual(validateTokenMap({ "spacing.1": "4px" }), []);
  const issues = validateTokenMap({
    "Bad Name": "4px",
    "color.text": "not-a-color",
    "spacing.2": "red; }",
  });
  const codes = issues.map((entry) => entry.code).sort();
  assert.deepEqual(codes, ["invalid_color", "invalid_token", "invalid_value"]);
});

test("density profiles scale spacing", () => {
  const compact = densityProfile(Density.COMPACT);
  const spacious = densityProfile(Density.SPACIOUS);
  assert.ok(compact.rowHeight < spacious.rowHeight);
  assert.equal(compact.overrides["spacing.4"], "12px");
  assert.equal(densityOverrides(Density.COMFORTABLE)["spacing.4"], "16px");
  assert.equal(DENSITY_METRICS[Density.SPACIOUS].spacingMultiplier, 1.25);
});

test("theme assembly and transformations", () => {
  const theme = buildTheme("#3366ff", ThemeMode.DARK, {
    id: "theme-dark-3366ff",
    name: "T",
  });
  assert.equal(theme.id, "theme-dark-3366ff");
  assert.equal(theme.mode, ThemeMode.DARK);
  assert.equal(theme.density, Density.COMFORTABLE);
  assert.equal(theme.motion, MotionPolicy.FULL);
  assert.equal(withDensity(theme, Density.COMPACT).density, Density.COMPACT);
  assert.equal(withMotion(theme, MotionPolicy.OFF).motion, MotionPolicy.OFF);
  assert.equal(
    withTokens(theme, { "spacing.1": "5px" }).tokens["spacing.1"],
    "5px",
  );
  assert.equal(theme.tokens["spacing.1"], "4px");
  const explicit = themeSpec(
    "#3366ff",
    ThemeMode.DARK,
    { "spacing.1": "4px" },
    { version: 3 },
  );
  assert.equal(explicit.version, 3);
  assert.equal(themeIdFor("#3366FF", ThemeMode.DARK), "theme-dark-3366ff");
  assert.equal(paletteOf(theme).mode, ThemeMode.DARK);
});

test("transition catalog resolves under every policy", () => {
  assert.ok(TRANSITIONS.length >= 10);
  assert.equal(transitionSpec("fade-in").kind, "enter");
  assert.throws(() => transitionSpec("nope"), /Unknown transition/);
  for (const policy of [
    MotionPolicy.FULL,
    MotionPolicy.SUBTLE,
    MotionPolicy.OFF,
  ] as const) {
    const plan = resolveMotion(policy);
    assert.equal(plan.policy, policy);
    assert.equal(plan.transitions.length, TRANSITIONS.length);
    assert.deepEqual(
      plan.transitions.map((entry) => entry.name),
      TRANSITIONS.map((entry) => entry.name).sort(),
    );
    if (policy === MotionPolicy.OFF)
      assert.equal(animatedTransitions(plan).length, 0);
    else assert.equal(animatedTransitions(plan).length, TRANSITIONS.length);
  }
  const subtle = resolveMotion(MotionPolicy.SUBTLE);
  assert.equal(
    transitionByName(subtle, "slide-up").durationMs,
    Math.floor(transitionSpec("slide-up").durationMs * SUBTLE_SCALE),
  );
  assert.ok(transitionByName(subtle, "pulse").durationMs <= EMPHASIS_CAP_MS);
  const full = resolveMotion(MotionPolicy.FULL);
  assert.equal(transitionsByKind(full, "enter").length, 3);
  assert.equal(
    resolveTransition(transitionSpec("fade-in"), MotionPolicy.OFF).animate,
    false,
  );
  assert.equal(transitionByName(full, "fade-in").policy, MotionPolicy.FULL);
  assert.throws(() => transitionByName(full, "nope"), /Unknown transition/);
});

test("motion css variables are sorted and policy-aware", () => {
  const full = motionVariables(resolveMotion(MotionPolicy.FULL));
  assert.deepEqual(Object.keys(full), Object.keys(full).sort());
  assert.equal(full["--rs-motion-easing-standard"], EASING_CURVES.standard);
  assert.equal(full["--rs-motion-fade-in-duration"], "180ms");
  assert.equal(full["--rs-motion-fade-in-play"], "running");
  const off = motionVariables(resolveMotion(MotionPolicy.OFF));
  assert.equal(off["--rs-motion-fade-in-play"], "paused");
  assert.equal(off["--rs-motion-fade-in-duration"], "0ms");
  assert.equal(easingCurve("linear"), "linear");
});

test("motion summaries describe the plan", () => {
  assert.equal(
    motionSummary(resolveMotion(MotionPolicy.FULL)),
    "full: 10/10 transitions animate",
  );
  assert.equal(
    motionSummary(resolveMotion(MotionPolicy.OFF)),
    "off: 0/10 transitions animate",
  );
  assert.ok(
    describeTransition(transitionSpec("fade-in")).startsWith(
      "fade-in [enter] 180ms",
    ),
  );
});

test("css identifiers and values are escaped", () => {
  assert.equal(escapeIdentifier("color.text"), "color-text");
  assert.equal(escapeIdentifier("  Spacing 4 "), "spacing-4");
  assert.equal(escapeIdentifier("Color/Text"), "color-text");
  assert.equal(escapeIdentifier("4px"), "_4px");
  assert.throws(() => escapeIdentifier("!!!"), /Cannot build an identifier/);
  assert.equal(escapeCssValue("  #aabbcc "), "#aabbcc");
  assert.equal(
    escapeCssValue("system-ui, sans-serif"),
    "system-ui, sans-serif",
  );
  for (const bad of [
    "red; background: blue",
    "red } body {",
    "url(<script>)",
    'quo"te',
    "line\nbreak",
    "  ",
  ]) {
    assert.throws(() => escapeCssValue(bad), /Unsafe CSS value|blank/);
  }
  assert.equal(cssVariableName("color.text-muted"), "--rs-color-text-muted");
  assert.equal(cssVariableName("spacing.4", "app"), "--app-spacing-4");
  assert.equal(validateSelector(":root"), ":root");
  assert.equal(validateSelector('[data-theme="dark"]'), '[data-theme="dark"]');
  assert.throws(
    () => validateSelector("body { color: red }"),
    /Unsafe CSS selector/,
  );
  assert.equal(
    declaration("color.text", "#aabbcc"),
    "  --rs-color-text: #aabbcc;",
  );
});

test("token CSS blocks are deterministic and grouped", () => {
  const tokens = tokenMap({
    "spacing.2": "8px",
    "color.text": "#eeeeee",
    "color.background": "#101010",
    "radius.md": "8px",
  });
  const css = tokensToCss(tokens, { header: "demo" });
  assert.ok(css.startsWith("/* demo */\n:root {\n"));
  assert.ok(css.endsWith("}\n"));
  assert.ok(css.includes("  /* color */"));
  assert.ok(css.indexOf("/* color */") < css.indexOf("/* radius */"));
  assert.ok(css.indexOf("/* radius */") < css.indexOf("/* spacing */"));
  assert.equal(css, tokensToCss(tokens, { header: "demo" }));
  assert.equal(countDeclarations(css), 4);
  const custom = tokensToCss(tokens, { selector: "[data-x]", prefix: "app" });
  assert.ok(custom.startsWith("[data-x] {"));
  assert.ok(custom.includes("--app-color-text:"));
});

test("value CSS blocks sort declarations", () => {
  const css = valuesToCss({ "b.two": "2px", "a.one": "1px" });
  assert.ok(css.indexOf("--rs-a-one") < css.indexOf("--rs-b-two"));
  assert.equal(countDeclarations(css), 2);
});

test("theme stylesheet includes density and motion", () => {
  const theme = buildTheme("#3366ff", ThemeMode.DARK, {
    id: "theme-dark-3366ff",
    name: "T",
  });
  const css = themeStylesheet(theme);
  assert.ok(
    css.startsWith(`/* RedScribe theme: ${theme.id} (dark, comfortable) */`),
  );
  assert.ok(css.includes("--rs-spacing-4: 16px;"));
  assert.ok(css.includes("--rs-motion-fade-in-duration: 180ms;"));
  assert.ok(css.includes("  /* motion */"));
  assert.equal(css, themeStylesheet(theme));
  const compact = themeStylesheet(withDensity(theme, Density.COMPACT));
  assert.ok(compact.includes("--rs-spacing-4: 12px;"));
  assert.equal(
    minifyCss(":root {\n  /* c */\n  --a: 1px;\n}\n"),
    ":root{--a:1px;}",
  );
});

test("manifest round-trips a theme", () => {
  const theme = buildTheme("#3366ff", ThemeMode.DARK, {
    id: "theme-dark-3366ff",
    name: "Manifest",
    density: Density.COMPACT,
    motion: MotionPolicy.SUBTLE,
    description: "round trip",
  });
  const manifest = manifestFromTheme(theme, "abc");
  assert.equal(manifest.id, theme.id);
  assert.equal(manifest.checksum, "abc");
  const document = manifestDocument(manifest);
  assert.equal(document.checksum, "abc");
  const json = manifestToJson(manifest);
  assert.equal(json, canonicalJson(JSON.parse(json)));
  const decoded = manifestFromJson(json);
  assert.deepEqual(decoded.tokens, theme.tokens);
  assert.equal(decoded.density, Density.COMPACT);
  assert.equal(decoded.motion, MotionPolicy.SUBTLE);
  const roundTripped = manifestRoundTrip(theme);
  assert.equal(roundTripped.id, theme.id);
  assert.deepEqual(roundTripped.tokens, theme.tokens);
  assert.equal(manifestToTheme(decoded).motion, MotionPolicy.SUBTLE);
  assert.equal(
    manifestSummary(manifest).tokens,
    Object.keys(theme.tokens).length,
  );
  const withoutChecksum = manifestDocument(manifestFromTheme(theme));
  assert.equal("checksum" in withoutChecksum, false);
});

test("manifest validation reports issues", () => {
  assert.deepEqual(
    validateManifest(
      manifestDocument(
        manifestFromTheme(
          buildTheme("#3366ff", ThemeMode.DARK, {
            id: "theme-dark-3366ff",
            name: "T",
          }),
        ),
      ),
    ),
    [],
  );
  const bad = validateManifest({
    id: "Bad Id",
    mode: "sepia",
    seed: "blue",
    tokens: [],
  });
  const codes = bad.map((entry) => entry.code);
  for (const expected of [
    "invalid_id",
    "invalid_mode",
    "invalid_seed",
    "invalid_type",
  ]) {
    assert.ok(codes.includes(expected), expected);
  }
  assert.equal(validateManifest(null)[0].code, "invalid_type");
  assert.equal(
    validateManifest({
      ...manifestDocument(
        manifestFromTheme(
          buildTheme("#3366ff", ThemeMode.DARK, {
            id: "theme-dark-3366ff",
            name: "T",
          }),
        ),
      ),
      schema: "other/1",
    })[0].code,
    "unsupported_schema",
  );
  assert.throws(() => manifestFromJson("{"), ManifestValidationError);
  assert.throws(() => manifestFromJson("{}"), ManifestValidationError);
  try {
    manifestFromJson("{}");
  } catch (error) {
    assert.ok(error instanceof ManifestValidationError);
    assert.ok(error.issues.length > 0);
  }
});

test("reducer is deterministic and monotonic", () => {
  const start = initialState();
  assert.equal(start.theme.id, "theme-dark-2563eb");
  assert.equal(start.theme.seed, DEFAULT_SEED);
  assert.equal(start.selectedTransition, DEFAULT_TRANSITION);
  assert.equal(start.revision, 0);
  const seeded = themeLabReducer(start, { type: "seed/set", seed: "#aa00ff" });
  assert.equal(seeded.theme.seed, "#aa00ff");
  assert.equal(seeded.revision, 1);
  assert.equal(seeded.status, "seed #aa00ff");
  const invalid = themeLabReducer(seeded, { type: "seed/set", seed: "nope" });
  assert.equal(invalid.theme.seed, "#aa00ff");
  assert.ok(invalid.status.startsWith("invalid seed"));
  const toggled = themeLabReducer(seeded, { type: "mode/toggle" });
  assert.equal(toggled.theme.mode, ThemeMode.LIGHT);
  const light = themeLabReducer(toggled, {
    type: "mode/set",
    mode: ThemeMode.DARK,
  });
  assert.equal(light.theme.mode, ThemeMode.DARK);
  const compact = themeLabReducer(light, {
    type: "density/set",
    density: Density.COMPACT,
  });
  assert.equal(compact.density, Density.COMPACT);
  assert.equal(compact.theme.density, Density.COMPACT);
  const quiet = themeLabReducer(compact, {
    type: "motion/set",
    motion: MotionPolicy.SUBTLE,
  });
  assert.equal(quiet.motion, MotionPolicy.SUBTLE);
  assert.equal(quiet.theme.motion, MotionPolicy.SUBTLE);
  const selected = themeLabReducer(quiet, {
    type: "transition/select",
    name: "pulse",
  });
  assert.equal(selected.selectedTransition, "pulse");
  const playing = themeLabReducer(selected, { type: "transition/play" });
  assert.equal(playing.playing, true);
  const stopped = themeLabReducer(playing, { type: "transition/stop" });
  assert.equal(stopped.playing, false);
  const overridden = themeLabReducer(stopped, {
    type: "tokens/override",
    overrides: { "spacing.4": "21px" },
  });
  assert.equal(overridden.theme.tokens["spacing.4"], "21px");
  assert.equal(overridden.overrides["spacing.4"], "21px");
  const status = themeLabReducer(overridden, {
    type: "status/set",
    status: "hello",
  });
  assert.equal(status.status, "hello");
  const reset = themeLabReducer(status, { type: "state/reset" });
  assert.deepEqual(reset, start);
  assert.ok(status.revision > start.revision);
});

test("state selectors expose derived views", () => {
  const state = initialState();
  assert.equal(paletteOfState(state).mode, state.theme.mode);
  assert.equal(contrastOf(state).samples.length, DEFAULT_CONTRAST_PAIRS.length);
  assert.equal(motionPlanOf(state).policy, MotionPolicy.FULL);
  assert.equal(metricsOf(state).rowHeight, 36);
  assert.equal(profileOf(state).density, Density.COMFORTABLE);
  assert.ok(stylesheetOf(state).startsWith("/* RedScribe theme:"));
  const diff = diffAgainst(state, {
    ...state.theme.tokens,
    "spacing.4": "22px",
  });
  assert.equal(diff.counts.changed, 1);
  assert.equal(diff.changes[0].name, "spacing.4");
});

function fakeTransport(request: ThemeRequest): ApiReply {
  const meta = emptyMeta({ requestId: "theme-000001", etag: "etag-1" });
  switch (request.route) {
    case ThemeRoute.HEALTH:
      return { data: { themes: 3, active: "redscribe-light" }, meta };
    case ThemeRoute.LIST:
      return {
        data: {
          themes: [
            {
              id: "redscribe-light",
              name: "Light",
              mode: "light",
              version: 1,
              tokenCount: 75,
              builtin: true,
            },
          ],
          active: "redscribe-light",
        },
        meta,
      };
    case ThemeRoute.GET:
      return { data: { id: request.payload.theme, mode: "dark" }, meta };
    case ThemeRoute.TOKENS:
      return {
        data: { theme: "redscribe-light", tokens: { "spacing.4": "16px" } },
        meta,
      };
    case ThemeRoute.PALETTE:
      return {
        data: {
          palette: derivePalette("#3366ff", ThemeMode.DARK),
          contrast: auditPalette(derivePalette("#3366ff", ThemeMode.DARK)),
        },
        meta,
      };
    case ThemeRoute.CONTRAST:
      return {
        data: auditPalette(derivePalette("#3366ff", ThemeMode.DARK)),
        meta,
      };
    case ThemeRoute.CSS:
      return {
        data: {
          selector: request.payload.selector,
          css: ":root { --rs-color-text: #fff; }",
        },
        meta,
      };
    case ThemeRoute.MANIFEST_GET:
      return {
        data: {
          manifest: manifestDocument(
            manifestFromTheme(
              buildTheme("#3366ff", ThemeMode.DARK, {
                id: "theme-dark-3366ff",
                name: "T",
              }),
            ),
          ),
        },
        meta,
      };
    case ThemeRoute.MANIFEST_PUT:
      return { data: { id: "theme-dark-3366ff" }, meta };
    case ThemeRoute.REGISTER:
      return { data: { revision: 1 }, meta };
    case ThemeRoute.ACTIVATE:
      return { data: { id: request.payload.theme }, meta };
    case ThemeRoute.DENSITY_SET:
      return { data: { profile: densityProfile(Density.COMPACT) }, meta };
    case ThemeRoute.MOTION_RESOLVE:
      return {
        data: resolveMotion(
          (request.payload.policy as MotionPolicy | undefined) ??
            MotionPolicy.FULL,
        ),
        meta,
      };
    case ThemeRoute.MOTION_SET:
      return {
        data: { plan: resolveMotion(request.payload.motion as MotionPolicy) },
        meta,
      };
    case ThemeRoute.DIFF:
      return {
        data: {
          base: request.payload.base,
          target: request.payload.target,
          changes: [],
          counts: { added: 0, removed: 0, changed: 0 },
          identical: true,
        },
        meta,
      };
    case ThemeRoute.REVISIONS:
      return { data: { revisions: [{ revision: 1 }] }, meta };
    case ThemeRoute.ROLLBACK:
      return { data: { revision: 2 }, meta };
    case ThemeRoute.SNAPSHOT:
      return { data: { version: "6.0" }, meta };
    case ThemeRoute.VALIDATE:
      return { data: { ok: true, issues: [] }, meta };
    default:
      throw new Error(`Unhandled route: ${request.route}`);
  }
}

test("api envelope guards and request helper", () => {
  const success: ApiReply = { data: 1, meta: emptyMeta() };
  const failure: ApiReply = {
    error: { code: "not_found", message: "missing", details: {} },
    meta: emptyMeta(),
  };
  assert.equal(isApiEnvelope(success), true);
  assert.equal(isApiFailure(success), false);
  assert.equal(isApiFailure(failure), true);
  assert.equal(unwrap(success), 1);
  assert.throws(
    () => unwrap(failure),
    (error: unknown) =>
      error instanceof ThemeClientError && error.code === "not_found",
  );
  assert.deepEqual(makeRequest(ThemeRoute.HEALTH), {
    route: "theme.health",
    payload: {},
  });
  assert.deepEqual(emptyMeta({ page: 2 }).page, 2);
  assert.equal(emptyMeta().version, "6.0");
});

test("api client decodes typed replies", () => {
  const client = new ThemeClient(fakeTransport);
  assert.equal(client.health().themes, 3);
  const list = client.list();
  assert.equal(list.active, "redscribe-light");
  assert.equal(list.themes.length, 1);
  assert.equal(client.get("x")["id"], "x");
  assert.equal(client.tokens()["spacing.4"], "16px");
  const palette = client.palette();
  assert.equal(palette.palette.mode, ThemeMode.DARK);
  assert.equal(palette.contrast.passed, true);
  assert.equal(client.contrast().samples.length, DEFAULT_CONTRAST_PAIRS.length);
  assert.equal(client.css(undefined, "#app").selector, "#app");
  assert.equal(client.manifest().id, "theme-dark-3366ff");
  assert.equal(client.importManifest({ id: "x" })["id"], "theme-dark-3366ff");
  assert.equal(client.importManifest("{}")["id"], "theme-dark-3366ff");
  assert.equal(client.register({})["revision"], 1);
  assert.equal(client.activate("redscribe-dark")["id"], "redscribe-dark");
  assert.deepEqual(
    client.setDensity("compact")["profile"],
    densityProfile(Density.COMPACT),
  );
  assert.equal(client.resolveMotion("subtle").scale, 0.5);
  assert.equal(client.resolveMotion().policy, "full");
  assert.deepEqual(
    client.setMotion("off")["plan"],
    resolveMotion(MotionPolicy.OFF),
  );
  assert.equal(client.diff("a", "b").identical, true);
  assert.equal(client.revisions("a").length, 1);
  assert.equal(client.rollback("a", 1)["revision"], 2);
  assert.equal(client.snapshot()["version"], "6.0");
  assert.deepEqual(client.validate(), { ok: true, issues: [] });
});

test("api client surfaces structured errors", () => {
  const transport: ThemeTransport = () => ({
    error: {
      code: "invalid_theme",
      message: "Theme failed validation",
      details: {
        issues: [{ code: "missing_token", message: "missing", path: "tokens" }],
      },
    },
    meta: emptyMeta(),
  });
  const client = new ThemeClient(transport);
  try {
    client.get("x");
    assert.fail("expected an error");
  } catch (error) {
    assert.ok(error instanceof ThemeClientError);
    assert.equal(error.code, "invalid_theme");
    assert.equal(error.issues().length, 1);
    assert.equal(error.issues()[0].code, "missing_token");
  }
  const noIssues = new ThemeClientError("oops", "bad");
  assert.deepEqual(noIssues.issues(), []);
  const badReply: ThemeTransport = () => ({ data: 42, meta: emptyMeta() });
  assert.throws(() => new ThemeClient(badReply).get("x"), /Expected an object/);
});

test("type guards accept only known values", () => {
  assert.equal(isTokenGroup("color"), true);
  assert.equal(isTokenGroup("nope"), false);
  assert.equal(isThemeMode("dark"), true);
  assert.equal(isThemeMode("sepia"), false);
  assert.equal(isDensity("compact"), true);
  assert.equal(isDensity("tiny"), false);
  assert.equal(isMotionPolicy("subtle"), true);
  assert.equal(isMotionPolicy("hyper"), false);
  assert.equal(isColorRole("text-muted"), true);
  assert.equal(isColorRole("nope"), false);
  assert.equal(isTokenName("color.text"), true);
  assert.equal(isTokenName("Color.Text"), false);
});
