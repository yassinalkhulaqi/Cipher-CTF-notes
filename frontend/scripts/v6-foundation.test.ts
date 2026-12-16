import assert from "node:assert/strict";
import test from "node:test";

import {
  API_VERSION,
  Capability,
  DEFAULT_PREFERENCE,
  DEFAULT_PREFERENCE as TOKEN_DEFAULT,
  Density,
  Direction,
  EntityKind,
  EventKind,
  Locale,
  MotionPolicy,
  Severity,
  ThemeName,
  apiMetaFromWire,
  apiMetaToWire,
  canonicalJson,
  canonicalTopic,
  clampLimit,
  clampScale,
  commandAllows,
  commandSearchText,
  commandSucceeded,
  directionForLocale,
  entityRefKey,
  firstIssue,
  formatEntityId,
  formatIssue,
  isApiEnvelope,
  isApiFailure,
  isRtlLocale,
  issuesAt,
  linkKey,
  makeApiFailure,
  makeEntityId,
  makeEntityLink,
  makeEntityRef,
  makeEnvelope,
  makePreference,
  parseCapabilities,
  parseCapability,
  parseDirection,
  parseEntityId,
  parseEntityKind,
  parseEventKind,
  parseLocale,
  parseSeverity,
  preferenceDifferences,
  preferenceFromWire,
  preferenceToWire,
  reverseLink,
  severityDominates,
  severityRank,
  stableChecksum,
  titleCase,
  topicMatches,
  truncateText,
  validateCommandSpec,
  validateEntityIdValue,
  validatePreference,
  withEntityKind,
  withLinkWeight,
  type CommandSpec,
  type Preference,
} from "../src/features/v6-foundation/types";
import {
  DEFAULT_REDACT_KEYS,
  EventError,
  EventStore,
  appendEvent,
  appendEvents,
  byEntity,
  byKind,
  bySeverity,
  byTopic,
  compactEvents,
  cursorAfter,
  describeDigest,
  digestEvents,
  eventChecksum,
  eventFromWire,
  eventMatches,
  eventMatchesSeverity,
  eventStats,
  eventToWire,
  formatEventLine,
  handlerMatches,
  isOrdered,
  makeCursor,
  makeSnapshot,
  mergeEventGroups,
  nextSequence,
  normalizeEvent,
  normalizeEventFields,
  pageEvents,
  queryEvents,
  redactEvents,
  redactValue,
  replayEvents,
  sinceEvents,
  withEventFields,
  withEventSeverity,
  withEventSequence,
  type AppendEventInput,
  type EventRecord,
} from "../src/features/v6-foundation/events";
import {
  BUILTIN_ROLES,
  CapabilityRegistry,
  CommandRegistry,
  Registry,
  RegistryError,
  allCapabilities,
  bindingsMatch,
  bindingForEvent,
  bindingKey,
  capabilityLabel,
  commandFromWire,
  commandToWire,
  eventMatchesBinding,
  formatBinding,
  formatCapabilities,
  fuzzyScore,
  isCapabilityGranted,
  mergeCapabilities,
  normalizeBinding,
  normalizeCommand,
  parseBinding,
  rankedMatches,
} from "../src/features/v6-foundation/registry";
import {
  activeTheme,
  analyzePalette,
  applyTokens,
  bestContrast,
  buildTokenSet,
  clearTokens,
  colorRoleNames,
  contrastRatio,
  contrastReport,
  contrastSummary,
  countByGroup,
  cssVariables,
  cssVariableBlock,
  darken,
  densityLabel,
  densityMetrics,
  durationFor,
  findToken,
  formatHex,
  groupTokens,
  isDarkColor,
  isDarkTheme,
  isTokenName,
  layoutMetrics,
  lighten,
  mergeTokenMaps,
  meetsAA,
  meetsAAA,
  mix,
  motionFactor,
  motionLabel,
  paletteFor,
  parseHex,
  prefersReducedMotion,
  relativeLuminance,
  saturate,
  scaleTokenValue,
  scaledTokenMap,
  shadowFor,
  softColor,
  themeSwatch,
  toRgba,
  tokenDiff,
  tokenMap,
  tokenNames,
  tokenValue,
  typeSize,
  wcagLevel,
  worstPair,
} from "../src/features/v6-foundation/tokens";
import {
  activeDock,
  activeSelection,
  applyLocale,
  canRedo,
  canUndo,
  commandStatusForState,
  coreOf,
  describeHistory,
  dockLabel,
  dockPinned,
  dockWidth,
  fromCore,
  futureDepth,
  hasSelection,
  historyDepth,
  hydrateCore,
  initialShellState,
  isDrawerOpen,
  isFocusMode,
  isPaletteOpen,
  lastHistoryLabel,
  moveSurface,
  nextSurface,
  normalizedSelection,
  paletteQuery,
  patchPreference,
  pendingCommand,
  preferenceValue,
  previousSurface,
  recentCommands,
  reduceShell,
  replayActions,
  selectionCount,
  selectionFromEntities,
  selectedIds,
  setDirection,
  shellChecksum,
  shellFlags,
  shellSummary,
  shellTitle,
  statusSummary,
  statusText,
  surfaceForKey,
  surfaceGlyph,
  surfaceKey,
  surfaceLabel,
  toggleDock,
  validateShellState,
  visibleDocks,
  withDock,
  withPreference,
  withSelection,
  withSurface,
  type ShellAction,
  type ShellState,
} from "../src/features/v6-foundation/state";
import {
  DEFAULT_ENTITIES,
  FoundationClientError,
  KernelFoundationClient,
  LocalFoundationService,
  commandToDispatchBody,
  describeClientError,
  dispatchOk,
  entityIdFromWire,
  envelopeOf,
  etagForValue,
  failureResponse,
  healthLine,
  healthFromWire,
  isHealthOk,
  queryString,
  routeUrl,
  snapshotEntityCount,
  snapshotSequence,
  successResponse,
  wireEventKind,
  wireSeverity,
} from "../src/features/v6-foundation/api";
import {
  Badge,
  Button,
  Chip,
  Divider,
  EmptyState,
  Field,
  IconButton,
  Modal,
  Panel,
  Progress,
  Skeleton,
  StatusDot,
  Tabs,
  Toast,
  Toggle,
  Tooltip,
  ariaLabelFor,
  badgeClassName,
  buttonClassName,
  chipClassName,
  chipRemoveLabel,
  clampLines,
  componentClass,
  cx,
  componentInventory,
  describeToggle,
  fieldErrorText,
  fieldIds,
  isDisabled,
  isNavigationKey,
  keyCapText,
  modalHeadingId,
  modalSizeClass,
  normalizeProgress,
  optionLabel,
  panelClassName,
  progressLabel,
  progressToneFor,
  selectId,
  selectOptionValues,
  sizeClassFor,
  skeletonWidth,
  statusDotText,
  tabState,
  tabsKeyboardTarget,
  toastDismissLabel,
  toastRole,
  toneClassFor,
  toneLabel,
  tooltipClass,
  tooltipDescriptionId,
} from "../src/features/v6-foundation/primitives";
import {
  DEFAULT_NAVIGATION,
  activeNavigationId,
  ariaLiveText,
  defaultNavigation,
  describeKeyboardEvent,
  dockStyle,
  dockVisibility,
  drawerAriaLabel,
  focusRegionFor,
  headerTitle,
  isCompactLayout,
  isNarrowLayout,
  isShellFocused,
  keyboardAction,
  navBadgeText,
  navItemId,
  navItemLabel,
  navigationCounts,
  navigationFor,
  paletteAriaLabel,
  paletteKeyHint,
  shellClassForSurface,
  shellClassNames,
  shellDataAttributes,
  shellLayout,
  shellRegionLabel,
  shortcutForAction,
  shortcutForSurface,
  statusLine,
} from "../src/features/v6-foundation/Shell";
import {
  bindingSegments,
  commandHintLabel,
  entityInitials,
  entityKindTone,
  entitySubtitle,
  eventCountLabel,
  eventFeedModel,
  eventRowLabel,
  formatMetricValue,
  formatUptime,
  groupValidationIssues,
  healthCheckRows,
  healthSummary,
  healthTone,
  issueCodeList,
  metricDescription,
  metricPercent,
  metricTrend,
  preferenceCount,
  preferenceOptions,
  quickActionEnabled,
  quickActionLabel,
  severityChipLabel,
  severityFilterOptions,
  severityTone,
  validationPathLabel,
  validationSummary,
  validationTone,
  widgetClass,
  widgetInventory,
} from "../src/features/v6-foundation/widgets";

function event(
  sequence: number,
  overrides: Partial<AppendEventInput> = {},
): EventRecord {
  return normalizeEvent(
    {
      kind: EventKind.DOMAIN,
      topic: "note.created",
      severity: Severity.INFO,
      ...overrides,
    },
    sequence,
  );
}

function sampleEvents(): EventRecord[] {
  return [
    event(1, { topic: "note.created", severity: Severity.INFO }),
    event(2, {
      topic: "finding.updated",
      severity: Severity.WARNING,
      kind: EventKind.COMMAND,
    }),
    event(3, {
      topic: "note.created",
      severity: Severity.ERROR,
      entity: "note:alpha",
      fields: { password: "hunter2", title: "Alpha" },
    }),
    event(4, { topic: "storage.saved", severity: Severity.SUCCESS }),
  ];
}

function spec(id: string, overrides: Partial<CommandSpec> = {}): CommandSpec {
  return {
    id,
    title: id.replace(/\./g, " "),
    category: "General",
    summary: `${id} summary`,
    binding: "",
    keywords: [],
    requires: [],
    icon: "",
    priority: 0,
    hidden: false,
    danger: false,
    ...overrides,
  };
}

function preference(overrides: Partial<Preference> = {}): Preference {
  return makePreference({ ...DEFAULT_PREFERENCE, ...overrides });
}

test("foundation constants expose the contracted value sets", () => {
  assert.deepEqual(Object.values(EventKind), [
    "domain",
    "command",
    "preference",
    "storage",
    "security",
    "system",
    "audit",
  ]);
  assert.deepEqual(Object.values(Severity), [
    "info",
    "success",
    "warning",
    "error",
  ]);
  assert.equal(Object.values(EntityKind).length, 9);
  assert.deepEqual(Object.values(Capability), [
    "read",
    "write",
    "export",
    "vault",
    "automation",
    "graph",
    "admin",
  ]);
  assert.equal(API_VERSION, "6.0");
  assert.equal(Direction.RTL, "rtl");
  assert.equal(Locale.AR, "ar");
});

test("enum parsers normalize text and reject unknown values", () => {
  assert.equal(parseEventKind(" DOMAIN "), EventKind.DOMAIN);
  assert.equal(parseSeverity("ERROR"), Severity.ERROR);
  assert.equal(parseEntityKind("Finding"), EntityKind.FINDING);
  assert.equal(parseCapability("ADMIN"), Capability.ADMIN);
  assert.equal(parseLocale("fr"), Locale.FR);
  assert.equal(parseDirection("rtl"), Direction.RTL);
  assert.throws(() => parseEventKind("nope"), /Unknown event kind/);
  assert.throws(() => parseSeverity("critical"), /Unknown severity/);
  assert.throws(() => parseEntityKind("blob"), /Unknown entity kind/);
  assert.throws(() => parseCapability("root"), /Unknown capability/);
});

test("severity helpers rank and compare severities", () => {
  assert.equal(severityRank(Severity.INFO), 0);
  assert.equal(severityRank(Severity.ERROR), 3);
  assert.equal(severityDominates(Severity.ERROR, Severity.WARNING), true);
  assert.equal(severityDominates(Severity.INFO, Severity.WARNING), false);
  assert.deepEqual(parseCapabilities(["write", "read", "read"]), [
    "read",
    "write",
  ]);
});

test("entity identifiers round trip through canonical wire form", () => {
  const id = makeEntityId("alpha.01", EntityKind.NOTE);
  assert.equal(formatEntityId(id), "note:alpha.01");
  assert.deepEqual(parseEntityId("note:alpha.01"), id);
  assert.equal(
    formatEntityId(withEntityKind(id, EntityKind.FINDING)),
    "finding:alpha.01",
  );
  assert.throws(() => makeEntityId("bad id"), /Invalid entity id/);
  assert.throws(() => parseEntityId("nocolon"), /Invalid entity id/);
  assert.deepEqual(validateEntityIdValue("note:ok"), []);
  assert.equal(validateEntityIdValue(42)[0].code, "invalid_type");
});

test("entity refs and links validate titles, relations and weights", () => {
  const ref = makeEntityRef(EntityKind.FINDING, "auth-01", "Weak rotation");
  assert.equal(entityRefKey(ref), "finding:auth-01");
  assert.equal(ref.kind, EntityKind.FINDING);
  const source = makeEntityId("a", EntityKind.NOTE);
  const target = makeEntityId("b", EntityKind.FINDING);
  const link = makeEntityLink(source, target, "Derived-From ", 0.75);
  assert.equal(link.relation, "derived_from");
  assert.equal(link.weight, 0.75);
  assert.equal(linkKey(link), "note:a|finding:b|derived_from");
  assert.equal(reverseLink(link).source.value, "b");
  assert.equal(withLinkWeight(link, 0.25).weight, 0.25);
  assert.throws(
    () => makeEntityLink(source, target, "bad/relation"),
    /Invalid link/,
  );
  assert.throws(
    () => makeEntityLink(source, target, "relates", 2),
    /Invalid link/,
  );
});

test("topics canonicalize and match trailing wildcards", () => {
  assert.equal(canonicalTopic("Foo / Bar"), "foo.bar");
  assert.equal(canonicalTopic("*"), "*");
  assert.equal(topicMatches("*", "anything.here"), true);
  assert.equal(topicMatches("note.*", "note.created"), true);
  assert.equal(topicMatches("note.*", "note"), true);
  assert.equal(topicMatches("note.*", "finding.created"), false);
  assert.throws(() => canonicalTopic("bad@topic"), /Invalid event topic/);
});

test("canonical JSON and checksums are deterministic", () => {
  assert.equal(canonicalJson({ b: 2, a: 1 }), '{"a":1,"b":2}');
  assert.equal(stableChecksum({ a: 1 }), stableChecksum({ a: 1 }));
  assert.notEqual(stableChecksum({ a: 1 }), stableChecksum({ a: 2 }));
  assert.equal(stableChecksum({ a: Number.NaN }), stableChecksum({ a: null }));
});

test("API metadata converts between camelCase and wire form", () => {
  const meta = makeEnvelope([1, 2], { requestId: "v6-1", total: 2 }).meta;
  assert.equal(meta.page, 1);
  assert.equal(meta.perPage, 50);
  assert.equal(meta.version, API_VERSION);
  const wire = apiMetaToWire(meta);
  assert.equal(wire.request_id, "v6-1");
  assert.equal(apiMetaFromWire(wire).perPage, 50);
  assert.equal(isApiEnvelope(makeEnvelope([])), true);
  assert.equal(isApiEnvelope({ data: [] }), false);
  assert.equal(isApiFailure(makeApiFailure("x", "y")), true);
  assert.equal(isApiFailure({ error: { code: 1 } }), false);
  assert.throws(() => makeApiFailure("", "message"), /cannot be blank/);
});

test("preferences validate, convert and report differences", () => {
  assert.deepEqual(
    validatePreference({ theme: "neon" })[0].code,
    "invalid_theme",
  );
  assert.deepEqual(validatePreference({}), []);
  const wire = preferenceToWire(DEFAULT_PREFERENCE);
  assert.equal(wire.reduced_motion, false);
  assert.equal(preferenceFromWire(wire).theme, ThemeName.DARK);
  assert.deepEqual(
    preferenceDifferences(
      DEFAULT_PREFERENCE,
      preference({ theme: ThemeName.LIGHT }),
    ),
    ["theme"],
  );
  assert.equal(clampScale(9), 1.5);
  assert.equal(clampScale(0.1), 0.75);
  assert.equal(directionForLocale(Locale.AR), Direction.RTL);
  assert.equal(isRtlLocale(Locale.AR), true);
});

test("validation and command helpers produce stable diagnostics", () => {
  const issue = {
    code: "bad_value",
    message: "Out of range",
    path: "fields.count",
  };
  assert.equal(formatIssue(issue), "fields.count: bad_value (Out of range)");
  assert.equal(issuesAt([issue], "fields.count").length, 1);
  assert.deepEqual(firstIssue([]), null);
  assert.equal(
    validateCommandSpec(spec("x", { keywords: ["a", "a"] }))[0].code,
    "duplicate_keywords",
  );
  assert.deepEqual(validateCommandSpec(spec("x")), []);
  assert.equal(
    commandSearchText(spec("file.save")).includes("file.save"),
    true,
  );
  assert.equal(
    commandAllows(spec("x", { requires: [Capability.WRITE] }), [
      Capability.WRITE,
    ]),
    true,
  );
  assert.equal(commandSucceeded("ok"), true);
  assert.equal(commandSucceeded("denied"), false);
});

test("text utilities truncate, title-case and dedupe", () => {
  assert.equal(truncateText("abcdef", 4), "abc…");
  assert.equal(truncateText("abc", 4), "abc");
  assert.equal(titleCase("weak_session-name"), "Weak Session Name");
  assert.equal(clampLimit(99999), 1000);
  assert.equal(clampLimit(0), 1);
});

test("color parsing, mixing and formatting handle edge values", () => {
  assert.deepEqual(parseHex("#abc"), [170, 187, 204]);
  assert.deepEqual(parseHex("010203"), [1, 2, 3]);
  assert.equal(formatHex([0, 128, 255]), "#0080ff");
  assert.equal(formatHex([-20, 300, 127.6]), "#00ff80");
  assert.equal(mix("#000000", "#ffffff", 0.5), "#808080");
  assert.equal(lighten("#000000", 1), "#ffffff");
  assert.equal(darken("#ffffff", 1), "#000000");
  assert.notEqual(saturate("#708090", 2), "#708090");
  assert.equal(toRgba("#000000", 0.5), "rgba(0, 0, 0, 0.500)");
  assert.throws(() => parseHex("#gg0000"), /Invalid hex color/);
});

test("contrast math follows WCAG thresholds", () => {
  assert.equal(contrastRatio("#ffffff", "#000000"), 21);
  assert.equal(relativeLuminance("#000000"), 0);
  assert.equal(relativeLuminance("#ffffff"), 1);
  assert.equal(wcagLevel(21), "AAA");
  assert.equal(wcagLevel(5), "AA");
  assert.equal(wcagLevel(4), "AA Large");
  assert.equal(wcagLevel(2), "Fail");
  assert.equal(wcagLevel(5, true), "AAA");
  assert.equal(meetsAA(4.6), true);
  assert.equal(meetsAA(4.4), false);
  assert.equal(meetsAAA(7), true);
  assert.equal(isDarkColor("#000000"), true);
  assert.equal(bestContrast("#000000", ["#111111", "#ffffff"]), "#ffffff");
});

test("palettes, density and motion feed deterministic token generation", () => {
  for (const theme of Object.values(ThemeName)) {
    const palette = paletteFor(theme);
    assert.equal(colorRoleNames().includes("accent"), true);
    assert.equal(palette.accent.length, 7);
    assert.equal(isDarkTheme(theme), theme !== ThemeName.LIGHT);
    assert.equal(themeSwatch(theme).split(" ").length, 3);
  }
  assert.equal(paletteFor(ThemeName.DARK, true).text, "#ffffff");
  assert.equal(paletteFor(ThemeName.LIGHT, true).text, "#000000");
  assert.equal(densityMetrics(Density.COMPACT).rowHeight, 28);
  assert.equal(densityMetrics(Density.SPACIOUS).rowHeight, 46);
  assert.equal(motionFactor(MotionPolicy.REDUCED), 0.25);
  assert.equal(motionFactor(MotionPolicy.FULL), 1);
  assert.equal(
    durationFor(200, preference({ motion: MotionPolicy.REDUCED })),
    "50ms",
  );
  assert.equal(durationFor(200, preference({ reducedMotion: true })), "30ms");
  assert.equal(typeSize("md", 1), "13px");
  assert.equal(softColor("#ffffff", "#000000", 0.5), "#808080");
  assert.equal(shadowFor("#000000", "sm").includes("rgba(0, 0, 0"), true);
  assert.equal(
    activeTheme(preference({ highContrast: true })),
    ThemeName.CONTRAST,
  );
  assert.equal(densityLabel(Density.COMPACT), "Compact");
  assert.equal(motionLabel(MotionPolicy.NORMAL), "Normal");
});

test("token maps, selectors and CSS variable output stay in sync", () => {
  const tokens = buildTokenSet(TOKEN_DEFAULT);
  const sorted = [...tokens].map((token) => token.name);
  assert.deepEqual(sorted, [...sorted].sort());
  assert.equal(tokenValue(TOKEN_DEFAULT, "color-accent"), "#9d8cff");
  assert.equal(findToken(TOKEN_DEFAULT, "color-accent")?.group, "color");
  assert.equal(isTokenName("space-4"), true);
  assert.equal(isTokenName("missing-token"), false);
  assert.equal(Object.keys(countByGroup(TOKEN_DEFAULT)).length, 9);
  assert.equal(groupTokens(TOKEN_DEFAULT).layout.length > 0, true);
  const map = tokenMap(TOKEN_DEFAULT);
  assert.equal(map["--v6-color-bg"], "#101116");
  assert.equal(mergeTokenMaps(map, { "--v6-extra": "1" })["--v6-extra"], "1");
  assert.equal(tokenNames().includes("duration-medium"), true);
  const diff = tokenDiff(map, scaledTokenMap(TOKEN_DEFAULT, 2));
  assert.equal(diff.changed.includes("--v6-space-4"), true);
  assert.equal(cssVariables(TOKEN_DEFAULT).startsWith(":root {"), true);
  assert.equal(cssVariables(TOKEN_DEFAULT).includes("--v6-color-text"), true);
  assert.equal(cssVariableBlock(TOKEN_DEFAULT).includes("var(--v6-"), true);
  assert.equal(
    scaleTokenValue({ name: "x", value: "10px", group: "space" }, 2),
    "20px",
  );
  assert.equal(
    scaleTokenValue({ name: "x", value: "solid", group: "border" }, 2),
    "solid",
  );
});

test("tokens apply to and clear from an element-like target", () => {
  const properties = new Map<string, string>();
  const attributes = new Map<string, string>();
  const element = {
    style: {
      setProperty: (name: string, value: string) => properties.set(name, value),
      removeProperty: (name: string) => properties.delete(name),
    },
    setAttribute: (name: string, value: string) => attributes.set(name, value),
    removeAttribute: (name: string) => attributes.delete(name),
  } as unknown as HTMLElement;
  applyTokens(
    element,
    preference({ theme: ThemeName.SLATE, direction: Direction.RTL }),
  );
  assert.equal(properties.get("--v6-color-accent"), "#54c8bb");
  assert.equal(attributes.get("data-v6-theme"), ThemeName.SLATE);
  assert.equal(attributes.get("dir"), Direction.RTL);
  clearTokens(element);
  assert.equal(properties.size, 0);
  assert.equal(attributes.size, 0);
});

test("contrast reports cover every semantic pair", () => {
  const report = contrastReport(TOKEN_DEFAULT);
  assert.equal(report.length, 11);
  assert.equal(
    report.every((pair) => pair.ratio > 1),
    true,
  );
  assert.equal(
    report.some((pair) => pair.label === "text/surface"),
    true,
  );
  assert.equal(worstPair(TOKEN_DEFAULT).ratio > 1, true);
  assert.equal(contrastSummary(TOKEN_DEFAULT).includes("pass AA"), true);
  const analysis = analyzePalette(ThemeName.LIGHT);
  assert.equal(analysis.dark, false);
  assert.equal(analysis.textOnSurface > 7, true);
  assert.equal(prefersReducedMotion(preference({ reducedMotion: true })), true);
});

test("event normalization validates and canonicalizes inputs", () => {
  const normalized = normalizeEvent(
    {
      kind: "DOMAIN",
      topic: "Foo / Bar",
      severity: "ERROR",
      entity: "note:alpha",
      fields: { title: "Alpha" },
    },
    7,
  );
  assert.equal(normalized.kind, EventKind.DOMAIN);
  assert.equal(normalized.topic, "foo.bar");
  assert.equal(normalized.severity, Severity.ERROR);
  assert.equal(formatEntityId(normalized.entity!), "note:alpha");
  assert.equal(normalized.revision, 1);
  assert.throws(() => normalizeEvent(event(0), -1), EventError);
  assert.throws(() => normalizeEvent(event(0), 1.5), EventError);
  assert.throws(
    () => normalizeEvent(event(0, { topic: "bad@topic" }), 1),
    EventError,
  );
  assert.equal(Object.keys(normalizeEventFields(undefined)).length, 0);
  assert.throws(() => normalizeEventFields({ "": 1 }), /blank/);
});

test("append and query operations preserve sequence order", () => {
  let records: EventRecord[] = [];
  records = appendEvent(records, {
    kind: EventKind.DOMAIN,
    topic: "note.created",
    severity: Severity.INFO,
  });
  assert.equal(records[0].sequence, 0);
  records = appendEvents(records, [
    {
      kind: EventKind.COMMAND,
      topic: "command.run",
      severity: Severity.SUCCESS,
    },
    { kind: EventKind.SYSTEM, topic: "system.boot", severity: Severity.INFO },
  ]);
  assert.deepEqual(
    records.map((record) => record.sequence),
    [0, 1, 2],
  );
  assert.equal(nextSequence(records), 3);
  assert.equal(isOrdered(records), true);
  assert.throws(
    () => appendEvent(records, { ...event(0), sequence: 1 }),
    /already in use/,
  );
  const sample = sampleEvents();
  assert.deepEqual(
    queryEvents(sample, { limit: 2 }).map((row) => row.sequence),
    [1, 2],
  );
  assert.deepEqual(
    queryEvents(sample, { descending: true, limit: 2 }).map(
      (row) => row.sequence,
    ),
    [4, 3],
  );
  assert.equal(queryEvents(sample, { topic: "note.*" }).length, 2);
  assert.equal(queryEvents(sample, { kind: EventKind.COMMAND }).length, 1);
  assert.equal(
    queryEvents(sample, { minSeverity: Severity.WARNING }).length,
    2,
  );
  assert.equal(queryEvents(sample, { offset: 3, limit: 1 })[0].sequence, 4);
  assert.equal(sinceEvents(sample, 2).length, 2);
  assert.equal(byKind(sample, "command").length, 1);
  assert.equal(bySeverity(sample, Severity.WARNING).length, 1);
  assert.equal(bySeverity(sample, Severity.WARNING, true).length, 2);
  assert.equal(byTopic(sample, "note.*").length, 2);
  assert.equal(byEntity(sample, "note:alpha").length, 1);
  assert.equal(eventMatches(sample[0], { sequenceBefore: 2 }), true);
  assert.equal(eventMatchesSeverity(sample[2], Severity.ERROR), true);
});

test("event revisions, checksums and digests are deterministic", () => {
  const original = event(1, { fields: { a: 1 } });
  const updated = withEventFields(original, { b: 2 });
  assert.equal(updated.revision, 2);
  assert.equal(updated.fields.b, 2);
  assert.equal(withEventSeverity(updated, "error").severity, Severity.ERROR);
  assert.equal(withEventSequence(original, 9).sequence, 9);
  assert.equal(eventChecksum(original), eventChecksum({ ...original }));
  const sample = sampleEvents();
  const digest = digestEvents(sample);
  assert.equal(digest.count, 4);
  assert.equal(digest.byKind.domain, 3);
  assert.equal(digest.bySeverity.error, 1);
  assert.equal(digest.firstSequence, 1);
  assert.equal(digest.lastSequence, 4);
  assert.equal(digest.checksum, digestEvents([...sample].reverse()).checksum);
  assert.equal(describeDigest(digest).includes("4 events"), true);
  assert.equal(eventStats(sample).topics.length, 3);
  assert.equal(formatEventLine(sample[2]).includes("note:alpha"), true);
});

test("redaction masks sensitive fields without mutating records", () => {
  assert.deepEqual(DEFAULT_REDACT_KEYS.includes("password"), true);
  const sample = sampleEvents();
  const redacted = redactEvents(sample);
  assert.equal(redacted[2].fields.password, "[redacted]");
  assert.equal(redacted[2].fields.title, "Alpha");
  assert.equal(sample[2].fields.password, "hunter2");
  assert.deepEqual(
    redactValue({ api_key: "abc", nested: { token: "xyz" }, keep: 1 }),
    { api_key: "[redacted]", nested: { token: "[redacted]" }, keep: 1 },
  );
  assert.equal(
    redactEvents(sample, { keys: ["title"], replacement: "***" })[2].fields
      .title,
    "***",
  );
  assert.equal(redactEvents(sample, { redactEntity: true })[2].entity, null);
});

test("replay, compaction and merging handle snapshots", () => {
  const sample = sampleEvents();
  const snapshot = makeSnapshot(sample, 10);
  assert.equal(snapshot.sequence, 10);
  assert.deepEqual(
    replayEvents(snapshot).map((row) => row.sequence),
    [1, 2, 3, 4],
  );
  assert.throws(
    () => replayEvents({ ...snapshot, records: [sample[1], sample[0]] }),
    /strictly increasing/,
  );
  assert.throws(
    () => replayEvents({ ...snapshot, version: "4.0" }),
    /Unsupported snapshot version/,
  );
  const compacted = compactEvents(sample, 1);
  assert.deepEqual(
    compacted.kept.map((row) => row.sequence),
    [2, 3, 4],
  );
  assert.equal(compacted.removed.length, 1);
  assert.throws(() => compactEvents(sample, 0), /positive integer/);
  const merged = mergeEventGroups([sample[0]], [sample[1], sample[1]]);
  assert.deepEqual(
    merged.map((row) => row.sequence),
    [1, 2],
  );
});

test("wire conversion and cursor paging work end to end", () => {
  const original = event(5, { entity: "finding:x", fields: { a: 1 } });
  const wire = eventToWire(original);
  assert.equal(wire.entity, "finding:x");
  assert.deepEqual(eventFromWire(wire), original);
  assert.throws(() => eventFromWire({ sequence: 1 }), /incomplete/);
  const sample = sampleEvents();
  const cursor = makeCursor(1, 2, Severity.WARNING);
  assert.equal(cursor.limit, 2);
  assert.equal(pageEvents(sample, cursor).length, 2);
  assert.equal(cursorAfter(sample, cursor).sequence, 4);
  assert.equal(
    handlerMatches({ name: "x", kinds: ["domain"] }, sample[0]),
    true,
  );
  assert.equal(
    handlerMatches({ name: "x", topicPattern: "finding.*" }, sample[0]),
    false,
  );
});

test("event store manages subscribers, failures and snapshots", () => {
  const store = new EventStore(sampleEvents());
  assert.equal(store.size, 4);
  assert.equal(store.head, 5);
  assert.equal(store.last?.sequence, 4);
  const seen: number[] = [];
  const unsubscribe = store.subscribe({
    name: "domains",
    topicPattern: "note.*",
    kinds: [EventKind.DOMAIN],
    callback: (record) => seen.push(record.sequence),
  });
  store.subscribe({
    name: "broken",
    minimumSeverity: Severity.INFO,
    callback: () => {
      throw new Error("boom");
    },
  });
  const appended = store.append({
    kind: EventKind.DOMAIN,
    topic: "note.updated",
    severity: Severity.SUCCESS,
    fields: { title: "Alpha" },
  });
  assert.equal(appended.sequence, 5);
  assert.deepEqual(seen, [5]);
  assert.equal(store.find(5)?.topic, "note.updated");
  assert.equal(store.failures()[0].handler, "broken");
  store.clearFailures();
  assert.equal(store.failures().length, 0);
  assert.equal(unsubscribe(), undefined);
  assert.equal(store.hasHandler("domains"), false);
  assert.equal(store.hasHandler("broken"), true);
  assert.equal(store.unsubscribe("broken"), true);
  assert.throws(
    () =>
      store.append({
        kind: "domain",
        topic: "x.y",
        severity: "info",
        sequence: 2,
      }),
    /not ahead/,
  );
  assert.equal(store.byTopic("note.*").length, 3);
  assert.equal(store.query({ kind: EventKind.SYSTEM }).length, 0);
  assert.equal(store.query({ kind: EventKind.COMMAND }).length, 1);
  assert.equal(store.digest().count, 5);
  const snapshot = store.snapshot();
  store.clear();
  assert.equal(store.size, 0);
  store.restore(snapshot);
  assert.equal(store.size, 5);
  assert.equal(store.head, 6);
  assert.equal(store.compact(1).removed.length > 0, true);
});

test("generic registry stores, filters and snapshots values", () => {
  const registry = new Registry<number>();
  registry.register("a", 1);
  registry.register("b", 2);
  assert.equal(registry.size, 2);
  assert.deepEqual(registry.ids(), ["a", "b"]);
  assert.deepEqual(registry.entries(), [
    ["a", 1],
    ["b", 2],
  ]);
  assert.equal(registry.require("a"), 1);
  assert.equal(
    registry.update("a", (value) => value + 10),
    11,
  );
  assert.deepEqual(
    registry.filter((value) => value > 2),
    [11],
  );
  assert.deepEqual(
    registry.map((value, id) => `${id}:${value}`),
    ["a:11", "b:2"],
  );
  assert.equal(
    registry.reduce((sum, value) => sum + value, 0),
    13,
  );
  assert.equal(
    registry.some((value) => value === 2),
    true,
  );
  assert.equal(
    registry.every((value) => value > 0),
    true,
  );
  const observed: string[] = [];
  registry.forEach((_value, id) => observed.push(id));
  assert.deepEqual(observed, ["a", "b"]);
  const clone = registry.clone();
  assert.equal(clone.get("a"), 11);
  const snapshot = registry.snapshot();
  registry.clear();
  assert.equal(registry.stats().empty, true);
  registry.restore(snapshot);
  assert.equal(registry.size, 2);
  assert.throws(() => registry.register("a", 99), RegistryError);
  assert.throws(() => registry.require("missing"), /Unknown registration/);
  assert.throws(() => registry.register(" ", 1), /cannot be blank/);
  assert.equal(registry.delete("b"), true);
});

test("fuzzy scoring rewards prefixes and consecutive matches", () => {
  assert.equal(fuzzyScore("", "anything").score, 1);
  assert.equal(fuzzyScore("zzz", "save").score, 0);
  assert.ok(
    fuzzyScore("save", "save note").score >
      fuzzyScore("save", "some other note").score,
  );
  assert.ok(fuzzyScore("s n", "save note").score > 0);
  assert.deepEqual(fuzzyScore("save", "save note").matched, [
    "s",
    "a",
    "v",
    "e",
  ]);
});

test("binding parsing normalizes aliases and matches events", () => {
  const binding = parseBinding("Control+Shift+K");
  assert.deepEqual(binding?.modifiers, ["ctrl", "shift"]);
  assert.equal(binding?.key, "K");
  assert.equal(formatBinding(binding!), "Ctrl+Shift+K");
  assert.equal(formatBinding(binding!, "mac"), "⌃⇧K");
  assert.equal(normalizeBinding("cmd+alt+f5"), "Meta+Alt+F5");
  assert.equal(parseBinding("Hyper+K"), null);
  assert.equal(parseBinding("Ctrl+F42"), null);
  assert.equal(bindingsMatch("Shift+Ctrl+A", "Ctrl+Shift+A"), true);
  assert.equal(bindingsMatch("Ctrl+A", "Ctrl+B"), false);
  assert.equal(bindingKey(parseBinding("ctrl+k")!), "ctrl+k");
  const candidate = bindingForEvent({
    key: "k",
    ctrlKey: true,
    altKey: false,
    shiftKey: false,
    metaKey: false,
  });
  assert.equal(
    eventMatchesBinding(
      {
        key: "k",
        ctrlKey: true,
        altKey: false,
        shiftKey: false,
        metaKey: false,
      },
      candidate!,
    ),
    true,
  );
});

test("command specs normalize and serialize through the wire", () => {
  const normalized = normalizeCommand(
    spec("file.save", {
      binding: "Control+S",
      keywords: ["Save", "save", " persist "],
      requires: [Capability.WRITE, Capability.READ],
    }),
  );
  assert.deepEqual(normalized.keywords, ["persist", "save"]);
  assert.equal(normalized.binding, "Ctrl+S");
  assert.deepEqual(normalized.requires, ["read", "write"]);
  assert.deepEqual(commandFromWire(commandToWire(normalized)), normalized);
  assert.throws(
    () =>
      normalizeCommand(
        spec("x", { keywords: Array.from({ length: 13 }, (_, i) => `k${i}`) }),
      ),
    /at most 12/,
  );
});

test("command registry searches, ranks, detects conflicts and dispatches", () => {
  const registry = new CommandRegistry();
  registry.registerMany([
    spec("file.save", {
      title: "Save note",
      binding: "Ctrl+S",
      keywords: ["persist"],
      requires: [Capability.WRITE],
      priority: 5,
    }),
    spec("file.open", { title: "Open note", binding: "Ctrl+O" }),
    spec("admin.wipe", {
      title: "Wipe vault",
      requires: [Capability.ADMIN],
      hidden: true,
      danger: true,
    }),
  ]);
  assert.equal(registry.size, 3);
  assert.equal(registry.getCommand("file.save")?.binding, "Ctrl+S");
  const found = registry.search("save", { granted: [Capability.WRITE] });
  assert.equal(found[0].spec.id, "file.save");
  assert.equal(found[0].reasons.includes("title"), true);
  assert.equal(registry.rank("save", [Capability.WRITE])[0].id, "file.save");
  assert.deepEqual(registry.suggest("open", 1), ["Open note"]);
  assert.equal(registry.findByBinding("Ctrl+O")?.id, "file.open");
  assert.equal(registry.hiddenCommands()[0].id, "admin.wipe");
  assert.equal(registry.dangerous().length, 1);
  assert.equal(registry.forCapability(Capability.ADMIN).length, 1);
  assert.equal([...registry.group().keys()][0], "General");
  assert.equal(registry.search("save", { granted: [] }).length, 0);
  assert.equal(registry.search("wipe", { includeHidden: true }).length, 1);
  assert.equal(registry.dispatch("nope").status, "missing");
  assert.equal(registry.dispatch("file.save", []).status, "denied");
  assert.equal(registry.dispatch("file.save").status, "failed");
  registry.registerHandler("file.save", () => ({ saved: true }));
  const result = registry.dispatch("file.save");
  assert.equal(result.status, "ok");
  assert.deepEqual(result.data, { saved: true });
  registry.addCommand(
    spec("file.duplicate", { title: "Save copy", binding: "Ctrl+S" }),
  );
  assert.equal(registry.conflicts().length, 1);
  assert.equal(
    registry.searchable(registry.getCommand("file.save")!).includes("persist"),
    true,
  );
  assert.equal(rankedMatches(found)[0].spec.id, "file.save");
  const snapshot = registry.snapshotCommands();
  registry.restoreCommands(snapshot);
  assert.equal(registry.size, 4);
});

test("capability registry combines grants, roles and denials", () => {
  const capabilities = new CapabilityRegistry();
  assert.deepEqual(Object.keys(BUILTIN_ROLES).length, 5);
  assert.equal(capabilities.roleNames().includes("editor"), true);
  capabilities.assignRole("alice", "editor");
  assert.deepEqual(capabilities.effective("alice"), ["read", "write"]);
  assert.equal(capabilities.has("alice", Capability.WRITE), true);
  assert.equal(
    capabilities.hasAll("alice", [Capability.READ, Capability.WRITE]),
    true,
  );
  assert.equal(
    capabilities.hasAny("alice", [Capability.ADMIN, Capability.WRITE]),
    true,
  );
  assert.deepEqual(capabilities.missing("alice", [Capability.ADMIN]), [
    Capability.ADMIN,
  ]);
  capabilities.grant("alice", Capability.EXPORT);
  assert.equal(capabilities.can("alice", Capability.EXPORT), true);
  capabilities.deny("alice", Capability.WRITE);
  assert.equal(capabilities.has("alice", Capability.WRITE), false);
  assert.equal(capabilities.undeny("alice", Capability.WRITE), true);
  assert.equal(capabilities.has("alice", Capability.WRITE), true);
  assert.equal(capabilities.revoke("alice", Capability.EXPORT), true);
  assert.equal(capabilities.rolesFor("alice")[0], "editor");
  assert.equal(capabilities.unassignRole("alice", "editor"), true);
  assert.deepEqual(capabilities.effective("alice"), []);
  assert.equal(capabilities.describe("alice").includes("none"), true);
  capabilities.defineRole("auditor", [Capability.READ]);
  assert.deepEqual(capabilities.roleCapabilities("auditor"), ["read"]);
  assert.equal(capabilities.deleteRole("auditor"), true);
  const snapshot = capabilities.snapshot();
  capabilities.grant("bob", Capability.ADMIN);
  capabilities.restore(snapshot);
  assert.equal(capabilities.principals().includes("bob"), false);
  assert.equal(capabilities.principalsWith(Capability.READ).length >= 0, true);
  assert.equal(capabilityLabel(Capability.GRAPH), "Graph");
  assert.equal(
    formatCapabilities([Capability.READ, Capability.WRITE]),
    "Read · Write",
  );
  assert.deepEqual(allCapabilities().length, 7);
  assert.deepEqual(mergeCapabilities(["read"], ["read", "write"]), [
    "read",
    "write",
  ]);
  assert.equal(isCapabilityGranted(["read"], Capability.READ), true);
});

test("shell state starts with stable defaults and surface transitions", () => {
  let state = initialShellState();
  assert.equal(state.activeSurface, "overview");
  assert.equal(state.previousSurface, null);
  assert.equal(visibleDocks(state).length, 2);
  assert.equal(canUndo(state), false);
  assert.equal(canRedo(state), false);
  assert.deepEqual(validateShellState(state), []);
  assert.equal(surfaceLabel("events"), "Events");
  assert.equal(surfaceGlyph("events").length > 0, true);
  assert.equal(surfaceKey(0), "1");
  assert.equal(surfaceForKey("3"), "events");
  assert.equal(moveSurface("overview", -1), "activity");
  state = withSurface(state, "events");
  assert.equal(state.activeSurface, "events");
  assert.equal(state.previousSurface, "overview");
  assert.equal(canUndo(state), true);
  assert.equal(activeSurfaceLabel(state), "Events");
  state = reduceShell(state, { type: "surface/cycle", delta: 1 });
  assert.equal(state.activeSurface, "commands");
  state = reduceShell(state, { type: "surface/back" });
  assert.equal(state.activeSurface, "events");
  assert.equal(nextSurface(initialShellState()), "entities");
  assert.equal(previousSurface(initialShellState()), "activity");
  assert.equal(shellTitle(state).includes("Events"), true);
  assert.equal(shellSummary(state).includes("Entities"), false);
});

function activeSurfaceLabel(state: ShellState): string {
  return surfaceLabel(state.activeSurface);
}

test("dock actions respect bounds and toggle state", () => {
  let state = initialShellState();
  assert.equal(activeDock(state, "left").open, true);
  assert.equal(dockWidth(state, "left"), 240);
  state = toggleDock(state, "left");
  assert.equal(state.docks.left.open, false);
  state = withDock(state, "left", true);
  assert.equal(state.docks.left.open, true);
  state = reduceShell(state, {
    type: "dock/resize",
    dock: "left",
    width: 9999,
  });
  assert.equal(dockWidth(state, "left"), 420);
  state = reduceShell(state, { type: "dock/resize", dock: "right", width: -5 });
  assert.equal(dockWidth(state, "right"), 220);
  state = reduceShell(state, { type: "dock/pin", dock: "right", pinned: true });
  assert.equal(dockPinned(state, "right"), true);
  assert.equal(dockLabel("bottom"), "Console");
  assert.equal(visibleDocks(state).length, 2);
});

test("preferences patch keeps direction aligned with locale", () => {
  let state = initialShellState();
  state = withPreference(state, {
    theme: ThemeName.LIGHT,
    density: Density.COMPACT,
  });
  assert.equal(preferenceValue(state, "theme"), ThemeName.LIGHT);
  assert.equal(preferenceValue(state, "density"), Density.COMPACT);
  state = applyLocale(state, Locale.AR);
  assert.equal(preferenceValue(state, "direction"), Direction.RTL);
  state = setDirection(state, Direction.LTR);
  assert.equal(preferenceValue(state, "direction"), Direction.LTR);
  assert.equal(patchPreference(preference(), { scale: 9 }).scale, 1.5);
  const unchanged = withPreference(state, { theme: ThemeName.LIGHT });
  assert.equal(unchanged.revision, state.revision);
  state = reduceShell(state, { type: "preference/reset" });
  assert.equal(preferenceValue(state, "theme"), ThemeName.DARK);
});

test("selection and palette actions are immutable and undoable", () => {
  let state = initialShellState();
  state = withSelection(state, ["note:a", "finding:b", "note:a"]);
  assert.deepEqual(selectedIds(state), ["note:a", "finding:b"]);
  assert.equal(selectionCount(state), 2);
  assert.equal(hasSelection(state), true);
  assert.equal(activeSelection(state), "note:a");
  state = reduceShell(state, { type: "selection/move", delta: 1 });
  assert.equal(activeSelection(state), "finding:b");
  state = reduceShell(state, { type: "selection/toggle", id: "note:a" });
  assert.deepEqual(selectedIds(state), ["finding:b"]);
  assert.deepEqual(normalizedSelection([" a ", "a", ""]), ["a"]);
  assert.deepEqual(
    selectionFromEntities([makeEntityId("x", EntityKind.NOTE)]),
    ["note:x"],
  );
  state = reduceShell(state, { type: "selection/clear" });
  assert.equal(hasSelection(state), false);
  state = reduceShell(state, { type: "palette/open" });
  assert.equal(isPaletteOpen(state), true);
  state = reduceShell(state, { type: "palette/query", value: "save" });
  assert.equal(paletteQuery(state), "save");
  state = reduceShell(state, { type: "palette/move", delta: 2 });
  assert.equal(state.palette.activeIndex, 2);
  state = reduceShell(state, { type: "palette/activate", id: "file.save" });
  assert.equal(pendingCommand(state), "file.save");
  assert.equal(recentCommands(state)[0], "file.save");
  state = reduceShell(state, { type: "palette/scope", scope: "recent" });
  assert.equal(state.palette.scope, "recent");
  state = reduceShell(state, { type: "palette/commit" });
  assert.equal(isPaletteOpen(state), false);
  assert.equal(pendingCommand(state), null);
});

test("focus, drawer and status actions feed selectors and summaries", () => {
  let state = initialShellState();
  state = reduceShell(state, { type: "focus/toggle" });
  assert.equal(isFocusMode(state), true);
  assert.equal(statusSummary(state), "info: Ready");
  state = reduceShell(state, { type: "drawer/toggle" });
  assert.equal(isDrawerOpen(state), true);
  state = reduceShell(state, {
    type: "status/set",
    text: "Saved",
    tone: "success",
  });
  assert.equal(statusText(state), "Saved");
  assert.equal(statusSummary(state), "success: Saved");
  assert.equal(shellFlags(state).hasSelection, false);
  assert.equal(commandStatusForState(state), "missing");
  state = reduceShell(state, { type: "status/clear" });
  assert.equal(statusText(state), "Ready");
});

test("undo and redo replay core snapshots without history churn", () => {
  let state = initialShellState();
  state = withSurface(state, "events");
  state = withPreference(state, { theme: ThemeName.LIGHT });
  assert.equal(historyDepth(state), 2);
  assert.equal(lastHistoryLabel(state), "preference:theme");
  state = reduceShell(state, { type: "history/undo" });
  assert.equal(preferenceValue(state, "theme"), ThemeName.DARK);
  assert.equal(futureDepth(state), 1);
  state = reduceShell(state, { type: "history/undo" });
  assert.equal(state.activeSurface, "overview");
  assert.equal(canUndo(state), false);
  state = reduceShell(state, { type: "history/redo" });
  assert.equal(state.activeSurface, "events");
  assert.equal(describeHistory(state).includes("1 undo"), true);
  const checksum = shellChecksum(state);
  state = reduceShell(state, { type: "history/clear" });
  assert.equal(shellChecksum(state), checksum);
  assert.equal(canRedo(state), false);
});

test("state hydration, replay and utility selectors behave", () => {
  const state = initialShellState();
  const core = { ...coreOf(state), activeSurface: "activity" as const };
  const hydrated = hydrateCore(core);
  assert.equal(hydrated.activeSurface, "activity");
  assert.deepEqual(hydrated.past, []);
  assert.equal(fromCore(core).future.length, 0);
  const actions: ShellAction[] = [
    { type: "surface/set", surface: "events" },
    { type: "drawer/set", value: true },
    { type: "selection/set", ids: ["note:a"] },
  ];
  const replayed = replayActions(state, actions);
  assert.equal(replayed.activeSurface, "events");
  assert.equal(isDrawerOpen(replayed), true);
  assert.equal(activeSelection(replayed), "note:a");
  assert.equal(navBadgeText({ id: "events", label: "Events", badge: 3 }), "3");
  assert.equal(shellClassForSurface("events"), "v6-shell__surface--events");
});

test("state utility selectors expose navigation and flag summaries", () => {
  const state = initialShellState();
  assert.equal(activeNavigationId(state), "overview");
  assert.deepEqual(navigationCounts(defaultNavigation(), state).overview, 1);
  assert.equal(layoutMetrics(preference()).header, "48px");
  assert.equal(activeDock(state, "bottom").open, false);
  assert.equal(commandStatusForState(state), "missing");
  assert.equal(isFocusMode(state), false);
  assert.equal(isPaletteOpen(state), false);
  assert.equal(isDrawerOpen(state), false);
  assert.equal(statusSummary(state), "info: Ready");
});

test("route builders, envelopes and etags follow the client contract", () => {
  assert.equal(queryString({ b: 2, a: "x", skip: undefined }), "?a=x&b=2");
  assert.equal(queryString(), "");
  assert.equal(
    routeUrl("local://foundation/", "/entities", { limit: 5 }),
    "local://foundation/entities?limit=5",
  );
  const envelope = envelopeOf({ ok: true }, { requestId: "v6-9", total: 1 });
  assert.equal(envelope.meta.requestId, "v6-9");
  assert.equal(etagForValue({ ok: true }), envelope.meta.etag);
  assert.equal(etagForValue({ ok: true }), etagForValue({ ok: true }));
  assert.equal(isApiEnvelope(envelope), true);
  const failure = failureResponse("denied", "No access", 403, {
    scope: "admin",
  });
  assert.equal(failure.status, 403);
  const ok = successResponse([1, 2]);
  assert.equal(ok.status, 200);
});

test("local service answers health, entity and event routes", async () => {
  const client = new KernelFoundationClient();
  const health = await client.health();
  assert.equal(health.status, "ok");
  assert.equal(health.version, API_VERSION);
  assert.equal(health.checks.storage, true);
  assert.equal(health.checks.registry, false);
  assert.equal(isHealthOk(health), false);
  assert.equal(healthLine(health).includes("storage=ok"), true);
  const parsed = healthFromWire({
    status: "degraded",
    checks: { a: true, b: false },
  });
  assert.equal(parsed.status, "degraded");
  assert.equal(parsed.checks.b, false);
  const entities = await client.entities({ limit: 10 });
  assert.equal(entities.length, DEFAULT_ENTITIES.length);
  assert.equal(entityIdFromWire(entities[0]).kind, EntityKind.ENGAGEMENT);
  assert.equal(
    (await client.entities({ kind: EntityKind.NOTE, limit: 10 })).length,
    1,
  );
  assert.equal((await client.entities({ q: "welcome", limit: 10 })).length, 1);
  assert.equal(
    (await client.entity("note:welcome")).title,
    "Welcome to RedScribe",
  );
  await assert.rejects(
    () => client.entity("note:missing"),
    (error: unknown) => {
      assert.ok(error instanceof FoundationClientError);
      assert.equal(error.code, "not_found");
      assert.equal(error.status, 404);
      return true;
    },
  );
  await assert.rejects(
    () => client.entity("bogus:x"),
    (error: unknown) => {
      assert.ok(error instanceof FoundationClientError);
      assert.equal(error.code, "invalid_id");
      return true;
    },
  );
  assert.equal((await client.events()).length, 0);
  const appended = await client.appendEvent({
    kind: EventKind.DOMAIN,
    topic: "note.created",
    severity: Severity.INFO,
    entity: "note:welcome",
    fields: { title: "Welcome" },
  });
  assert.equal(appended.sequence, 0);
  assert.equal(appended.topic, "note.created");
  assert.equal((await client.events({ since: 0 })).length, 1);
  assert.equal((await client.events({ kind: EventKind.COMMAND })).length, 0);
});

test("client caches ETags and returns a cached envelope on 304", async () => {
  const client = new KernelFoundationClient({ defaultLimit: 10 });
  const first = await client.entities();
  assert.equal(first.length, 4);
  assert.equal(client.hasEtag("entities"), true);
  assert.ok(client.etagFor("entities")?.startsWith('W/"'));
  const second = await client.entities();
  assert.deepEqual(second, first);
  assert.equal(client.requestsFor("entities").length, 2);
  assert.equal(client.requestCount(), 2);
  assert.equal(client.lastRequest()?.method, "GET");
  assert.equal(
    client.lastRequest()?.headers.get("if-none-match"),
    client.etagFor("entities"),
  );
  assert.equal(client.clearEtag("entities"), true);
  assert.equal(client.hasEtag("entities"), false);
  client.reset();
  assert.equal(client.requestCount(), 0);
  assert.equal(client.lastRequest(), null);
});

test("client commands, preferences, snapshot and validate routes work", async () => {
  const service = new LocalFoundationService({
    commands: [
      spec("file.save", { binding: "Ctrl+S", requires: [Capability.WRITE] }),
      spec("help.open", { title: "Open help" }),
    ],
  });
  const client = new KernelFoundationClient({
    transport: (request) => service.handle(request),
  });
  const commands = await client.commands({ limit: 10 });
  assert.equal(commands.length, 2);
  assert.equal(
    (await client.commands({ query: "help", limit: 10 }))[0].id,
    "help.open",
  );
  assert.equal(
    (await client.commands({ category: "Missing", limit: 10 })).length,
    0,
  );
  const result = await client.dispatch("file.save");
  assert.equal(dispatchOk(result), true);
  assert.deepEqual(commandToDispatchBody("file.save"), { id: "file.save" });
  await assert.rejects(
    () => client.dispatch("nope"),
    (error: unknown) =>
      error instanceof FoundationClientError &&
      error.code === "unknown_command",
  );
  assert.equal((await client.preferences()).theme, ThemeName.DARK);
  assert.equal(
    (await client.updatePreferences({ theme: ThemeName.LIGHT })).theme,
    ThemeName.LIGHT,
  );
  const snapshot = await client.snapshot();
  assert.equal(snapshot.version, API_VERSION);
  assert.equal(snapshotEntityCount(snapshot), 4);
  assert.equal(snapshotSequence(snapshot), 0);
  assert.equal(snapshot.commands.length, 2);
  const clean = await client.validate({ target: "snapshot", issues: [] });
  assert.equal(clean.ok, true);
  assert.equal(clean.issues.length, 0);
  const dirty = await client.validate({
    target: "entity",
    issues: [{ code: "invalid_type", message: "Bad", path: "id" }],
  });
  assert.equal(dirty.ok, false);
  assert.equal(dirty.issues[0].path, "id");
});

test("client translates transport errors into typed failures", async () => {
  const denied = new KernelFoundationClient({
    transport: async () =>
      failureResponse("denied", "No access", 403, { scope: "admin" }),
  });
  await assert.rejects(
    () => denied.health(),
    (error: unknown) => {
      assert.ok(error instanceof FoundationClientError);
      assert.equal(describeClientError(error), "denied (403): No access");
      assert.equal(error.details.scope, "admin");
      return true;
    },
  );
  const malformed = new KernelFoundationClient({
    transport: async () =>
      new Response(JSON.stringify({ data: [] }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
  });
  await assert.rejects(
    () => malformed.health(),
    (error: unknown) =>
      error instanceof FoundationClientError &&
      error.code === "invalid_envelope",
  );
  const stale = new KernelFoundationClient({
    transport: async () => new Response(null, { status: 304 }),
  });
  await assert.rejects(
    () => stale.health(),
    (error: unknown) =>
      error instanceof FoundationClientError && error.code === "missing_cache",
  );
  assert.equal(wireEventKind(undefined), EventKind.SYSTEM);
  assert.equal(wireSeverity(undefined), Severity.INFO);
  assert.equal(wireSeverity("ERROR"), Severity.ERROR);
});

test("primitive helpers build class names and accessible metadata", () => {
  assert.equal(cx("a", false, null, undefined, "b"), "a b");
  assert.equal(componentClass("panel"), "v6-panel");
  assert.equal(componentClass("panel", "padded"), "v6-panel v6-panel--padded");
  assert.equal(
    buttonClassName("primary", "lg", true),
    "v6-button v6-button--primary v6-button--lg v6-button--full",
  );
  assert.equal(
    chipClassName("danger", true),
    "v6-chip v6-chip--danger v6-chip--selected",
  );
  assert.equal(badgeClassName("info"), "v6-badge v6-badge--info");
  assert.equal(
    panelClassName(true, "extra"),
    "v6-panel v6-panel--padded extra",
  );
  assert.equal(toneLabel("warning"), "Warning");
  assert.equal(normalizeProgress(25, 200), 13);
  assert.equal(normalizeProgress(-5), 0);
  assert.equal(normalizeProgress(999), 100);
  assert.equal(progressLabel(25, 200), "13% of 200");
  assert.equal(progressLabel(25, 200, false), "Progress");
  assert.equal(toastRole("danger"), "alert");
  assert.equal(toastRole("warning"), "alert");
  assert.equal(toastRole("info"), "status");
  assert.equal(tooltipDescriptionId("tip"), "tip-tooltip");
  assert.equal(tooltipClass("side"), "v6-tooltip v6-tooltip--top");
  assert.equal(componentInventory().length, 25);
  assert.equal(toneClassFor("info", "badge"), "v6-badge--info");
  assert.equal(sizeClassFor("sm", "button"), "v6-button--sm");
  assert.equal(ariaLabelFor("Open", "panel"), "Open panel");
  assert.equal(ariaLabelFor("Close"), "Close");
  assert.equal(isDisabled({ loading: true }), true);
  assert.equal(isDisabled({ disabled: true }), true);
  assert.equal(isDisabled({}), false);
  assert.equal(fieldErrorText(" "), null);
  assert.equal(fieldErrorText("Bad"), "Bad");
  assert.equal(toastDismissLabel("Saved"), "Dismiss Saved");
  assert.equal(chipRemoveLabel("tag"), "Remove tag");
  assert.equal(progressToneFor(95), "danger");
  assert.equal(progressToneFor(75), "warning");
  assert.equal(progressToneFor(20), "success");
});

test("tabs, fields, toggles and keycaps expose keyboard-aware helpers", () => {
  const items = [
    { id: "a", label: "A" },
    { id: "b", label: "B", disabled: true },
    { id: "c", label: "C" },
  ];
  assert.equal(tabsKeyboardTarget(items, "a", "ArrowRight"), "c");
  assert.equal(tabsKeyboardTarget(items, "c", "ArrowLeft"), "a");
  assert.equal(tabsKeyboardTarget(items, "a", "Home"), "a");
  assert.equal(tabsKeyboardTarget(items, "a", "End"), "c");
  assert.equal(tabsKeyboardTarget(items, "a", "Enter"), null);
  assert.deepEqual(tabState(items, "b"), { a: false, b: true, c: false });
  assert.deepEqual(fieldIds("f"), {
    inputId: "f-input",
    hintId: "f-hint",
    errorId: "f-error",
    describedBy: undefined,
    invalid: false,
  });
  assert.equal(describeToggle(true), "on");
  assert.equal(describeToggle(false), "off");
  assert.equal(statusDotText("success", "Ready"), "Ready (Success)");
  assert.equal(keyCapText("ArrowUp"), "↑");
  assert.equal(keyCapText("K"), "K");
  assert.equal(modalSizeClass("lg"), "v6-modal v6-modal--lg");
  assert.equal(modalHeadingId("m"), "m-heading");
  assert.equal(isNavigationKey("Home"), true);
  assert.equal(isNavigationKey("a"), false);
  assert.equal(skeletonWidth(12), "12px");
  assert.equal(skeletonWidth("50%"), "50%");
  assert.equal(skeletonWidth(undefined), "100%");
  assert.equal(selectId(undefined, "abc"), "v6-select-abc");
  assert.equal(selectId("given", "abc"), "given");
  assert.equal(optionLabel([{ value: "a", label: "Alpha" }], "a"), "Alpha");
  assert.equal(optionLabel([], "b"), "b");
  assert.deepEqual(
    selectOptionValues([
      { value: "a", label: "A" },
      { value: "b", label: "B" },
    ]),
    ["a", "b"],
  );
  assert.equal(clampLines(99), 12);
  assert.equal(clampLines(0), 1);
});

test("component factories are declared with stable type signatures", () => {
  assert.equal(typeof Button, "function");
  assert.equal(typeof IconButton, "function");
  assert.equal(typeof Chip, "function");
  assert.equal(typeof Badge, "function");
  assert.equal(typeof Panel, "function");
  assert.equal(typeof EmptyState, "function");
  assert.equal(typeof Skeleton, "function");
  assert.equal(typeof Tooltip, "function");
  assert.equal(typeof Toast, "function");
  assert.equal(typeof Field, "function");
  assert.equal(typeof Modal, "function");
  assert.equal(typeof Tabs, "function");
  assert.equal(typeof Progress, "function");
  assert.equal(typeof Toggle, "function");
  assert.equal(typeof Divider, "function");
  assert.equal(typeof StatusDot, "function");
});

test("shell helpers describe layout, navigation and keyboard shortcuts", () => {
  const state = initialShellState();
  const classes = shellClassNames(state);
  assert.equal(classes.includes("v6-shell"), true);
  assert.equal(classes.includes("v6-shell--comfortable"), true);
  assert.equal(classes.includes("v6-shell--dark"), true);
  assert.equal(shellDataAttributes(state)["data-v6-surface"], "overview");
  assert.equal(defaultNavigation().length, 7);
  assert.deepEqual(DEFAULT_NAVIGATION.length, 7);
  assert.equal(navigationFor(defaultNavigation(), state).length, 7);
  assert.ok(navigationFor(defaultNavigation(), state)[0].glyph);
  assert.equal(navItemId("events"), "v6-nav-events");
  assert.equal(
    navItemLabel({ id: "events", label: "Events", badge: 2 }),
    "Events, 2 items",
  );
  assert.equal(isCompactLayout(899), true);
  assert.equal(isCompactLayout(900), false);
  assert.equal(isNarrowLayout(639), true);
  assert.equal(shellLayout(state, 800).docks.length, 2);
  assert.deepEqual(dockStyle(state, "left"), { width: "240px" });
  assert.equal(headerTitle(state), "Overview · RedScribe");
  assert.equal(ariaLiveText(state), "Overview active. Ready. 0 selected.");
  assert.equal(statusLine(state), "info: Ready");
  assert.equal(focusRegionFor(state), "nav");
  assert.equal(drawerAriaLabel(state), "Open navigation drawer");
  assert.equal(paletteAriaLabel(), "Command palette");
  assert.equal(shortcutForSurface("overview"), "Alt+1");
  assert.equal(shortcutForAction({ type: "palette/open" }), "Ctrl+K");
  assert.equal(
    shortcutForAction({ type: "surface/set", surface: "overview" }),
    null,
  );
  assert.equal(
    describeKeyboardEvent({
      key: "k",
      ctrlKey: true,
      metaKey: false,
      altKey: false,
      shiftKey: false,
    }),
    "Ctrl+k",
  );
  assert.equal(paletteKeyHint(), "Ctrl+K");
  assert.equal(shellRegionLabel("left"), "Navigator region");
  assert.equal(navigationCounts(defaultNavigation(), state).overview, 1);
  assert.equal(dockVisibility(state).left, true);
  assert.equal(isShellFocused(state), false);
});

test("keyboard dispatch maps shortcuts to shell actions", () => {
  const state = initialShellState();
  const base = {
    ctrlKey: false,
    metaKey: false,
    altKey: false,
    shiftKey: false,
  };
  assert.deepEqual(
    keyboardAction({ ...base, key: "k", ctrlKey: true }, state),
    { type: "palette/open" },
  );
  assert.deepEqual(
    keyboardAction({ ...base, key: "[", metaKey: true }, state),
    { type: "history/undo" },
  );
  assert.deepEqual(
    keyboardAction({ ...base, key: "]", ctrlKey: true }, state),
    { type: "history/redo" },
  );
  assert.deepEqual(keyboardAction({ ...base, key: "2", altKey: true }, state), {
    type: "surface/set",
    surface: "entities",
  });
  assert.deepEqual(keyboardAction({ ...base, key: "f", altKey: true }, state), {
    type: "focus/toggle",
  });
  assert.deepEqual(keyboardAction({ ...base, key: "d", altKey: true }, state), {
    type: "drawer/toggle",
  });
  assert.deepEqual(
    keyboardAction({ ...base, key: "ArrowRight", altKey: true }, state),
    {
      type: "surface/cycle",
      delta: 1,
    },
  );
  assert.deepEqual(keyboardAction({ ...base, key: "Escape" }, state), {
    type: "status/clear",
  });
  assert.equal(
    keyboardAction(
      {
        ...base,
        key: "f",
        altKey: true,
        target: { tagName: "INPUT" },
      },
      state,
    ),
    null,
  );
  assert.equal(keyboardAction({ ...base, key: "z" }, state), null);
  const open = reduceShell(state, { type: "palette/open" });
  assert.deepEqual(keyboardAction({ ...base, key: "Escape" }, open), {
    type: "palette/close",
  });
  assert.equal(focusRegionFor(open), "overlay");
  assert.equal(classesIncludeFocus(shellClassNames(open)), true);
});

function classesIncludeFocus(value: string): boolean {
  return value.includes("v6-shell--palette");
}

test("widget helpers model health, events and entities", () => {
  const healthy = {
    status: "ok" as const,
    version: API_VERSION,
    uptime: 3600,
    checks: { storage: true, events: true },
  };
  assert.equal(healthTone(healthy), "success");
  assert.equal(healthTone({ ...healthy, status: "degraded" }), "warning");
  assert.equal(
    healthTone({ ...healthy, checks: { storage: false } }),
    "danger",
  );
  assert.equal(healthTone({ ...healthy, checks: {} }), "success");
  assert.equal(healthSummary(healthy), "ok · 2/2 checks · v6.0");
  assert.equal(formatUptime(0), "0s");
  assert.equal(formatUptime(90), "1m 30s");
  assert.equal(formatUptime(3661), "1h 1m");
  assert.equal(formatUptime(90061), "1d 1h");
  assert.deepEqual(healthCheckRows({ b: false, a: true }), [
    { name: "a", ok: true },
    { name: "b", ok: false },
  ]);
  assert.equal(severityFilterOptions().length, 5);
  const sample = sampleEvents();
  assert.equal(eventCountLabel(sample), "4 events");
  assert.equal(
    eventRowLabel(sample[0]).includes("#1 info/domain note.created"),
    true,
  );
  assert.deepEqual(
    eventFeedModel(sample, "all", 2).map((row) => row.sequence),
    [4, 3],
  );
  assert.equal(eventFeedModel(sample, "warning", 10).length, 1);
  assert.equal(severityTone(Severity.ERROR), "danger");
  assert.equal(severityChipLabel(Severity.WARNING), "warning (2)");
  assert.equal(entityKindTone(EntityKind.FINDING), "danger");
  assert.equal(entityInitials("Weak Session"), "WS");
  assert.equal(
    entitySubtitle({ kind: EntityKind.NOTE, updated: "2026-01-02T00:00:00Z" }),
    "note · updated 2026-01-02",
  );
});

test("widget helpers model commands, preferences, validation and metrics", () => {
  assert.equal(commandHintLabel("file.save", "Ctrl+S"), "file.save (Ctrl+S)");
  assert.equal(commandHintLabel("file.save"), "file.save");
  assert.deepEqual(bindingSegments("Ctrl+Shift+K"), ["Ctrl", "Shift", "K"]);
  const options = preferenceOptions();
  assert.equal(options.themes.length, 4);
  assert.equal(options.densities.length, 3);
  assert.equal(options.motions.length, 3);
  assert.equal(options.locales.length, 5);
  assert.equal(preferenceCount(DEFAULT_PREFERENCE), 8);
  assert.equal(validationTone("invalid_type"), "warning");
  assert.equal(validationTone("failed"), "danger");
  assert.equal(validationTone("ok"), "success");
  const issues = [
    { code: "invalid_id", message: "First", path: "id" },
    { code: "invalid_id", message: "Second", path: "fields.id" },
    { code: "failed", message: "Third", path: "" },
  ];
  const groups = groupValidationIssues(issues);
  assert.equal(groups.length, 2);
  assert.equal(groups[0].code, "failed");
  assert.equal(groups[1].issues.length, 2);
  assert.equal(validationSummary(issues), "3 issues across 2 codes");
  assert.equal(
    validationPathLabel({ code: "x", message: "y", path: "" }),
    "root",
  );
  assert.deepEqual(issueCodeList(issues), ["failed", "invalid_id"]);
  assert.equal(metricPercent(5, 20), 25);
  assert.equal(metricPercent(1, 0), 0);
  assert.equal(metricTrend(3).label, "▲ 3");
  assert.equal(metricTrend(-2).tone, "danger");
  assert.equal(metricTrend(0).label, "— 0");
  assert.equal(formatMetricValue(42, "ms"), "42 ms");
  assert.equal(metricDescription("Count", "42"), "Count: 42");
  const action = {
    id: "vault.open",
    label: "Open vault",
    requires: [Capability.VAULT],
  };
  assert.equal(quickActionEnabled(action, [Capability.READ]), false);
  assert.equal(quickActionEnabled(action, [Capability.VAULT]), true);
  assert.equal(
    quickActionEnabled({ ...action, disabled: true }, [Capability.VAULT]),
    false,
  );
  assert.equal(
    quickActionLabel({ ...action, description: "Secrets" }),
    "Open vault: Secrets",
  );
  assert.equal(
    widgetClass("health", "compact"),
    "v6-widget-health v6-widget-health--compact",
  );
  assert.equal(widgetInventory().length, 8);
});
