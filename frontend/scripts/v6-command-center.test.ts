/**
 * node:test suite for the v6 command center.
 *
 * Covers every pure module: contracts, keybindings, when clauses, fuzzy
 * search, macros, history, palette state and the transport client. React
 * components are exercised by the TypeScript compiler, not by this suite.
 */

import assert from "node:assert/strict";
import test from "node:test";

import {
  API_VERSION,
  ArgumentKind,
  DEFAULT_LIMIT,
  HandlerKind,
  InvocationStatus,
  MatchKind,
  MAX_CHORD_STROKES,
  MAX_HISTORY,
  Platform,
  canonicalJson,
  clampLimit,
  compareIds,
  firstIssue,
  formatIssue,
  isApiEnvelope,
  isApiFailure,
  isArgumentKind,
  isCommandId,
  isInvocationStatus,
  isMatchKind,
  isPlatform,
  issuesAt,
  jsonNormalize,
  makeApiFailure,
  makeApiMeta,
  makeEnvelope,
  normalizeKeyword,
  normalizeKeywords,
  parsePlatform,
  requireCommandId,
  stableChecksum,
  titleCase,
  truncateText,
  uniqueStrings,
  validationIssue,
  type CommandDefinition,
  type InvocationRecord,
  type ValidationIssue,
} from "../src/features/v6-command-center/types";
import {
  DEFAULT_COMMANDS,
  DEFAULT_MACROS,
  commandById,
  macroByName,
} from "../src/features/v6-command-center/demo";
import {
  bindingHint,
  canonicalKey,
  canonicalModifier,
  canonicalModifiers,
  chordKey,
  conflictIssue,
  detectBindingConflicts,
  eventToChord,
  formatKeyChord,
  formatKeyStroke,
  makeKeyChord,
  makeKeyStroke,
  matchesChord,
  normalizeBindingText,
  parseKeyChord,
  parseKeyStroke,
  platformFromNavigator,
  primaryModifier,
  resolveChord,
  tryParseChord,
  validateBindingText,
} from "../src/features/v6-command-center/keybindings";
import {
  WhenError,
  collectWhenFields,
  describeWhen,
  evaluateWhen,
  makeContext,
  parseWhen,
  resolveField,
  tokenizeWhen,
  truthy,
  validateWhenText,
} from "../src/features/v6-command-center/when";
import {
  SCORE_ACRONYM,
  SCORE_EXACT_ID,
  SCORE_KEYWORD_EXACT,
  acronym,
  bestMatch,
  highlightSegments,
  idAcronym,
  isSubsequence,
  normalizeQuery,
  queryTokens,
  rankCommands,
  scoreCommand,
} from "../src/features/v6-command-center/search";
import {
  MacroError,
  detectMacroCycles,
  expandMacro,
  templateSymbol,
  validateMacro,
} from "../src/features/v6-command-center/macros";
import {
  appendInvocation,
  dedupeHistory,
  describeHistory,
  failedInvocations,
  historyCounts,
  historyFromWire,
  historyToWire,
  nextSequence,
  recentCommands,
  recencyWeights,
  validateHistory,
} from "../src/features/v6-command-center/history";
import {
  INITIAL_PALETTE_STATE,
  PaletteScope,
  activeItem,
  availableCommands,
  clampActiveIndex,
  commandCenterStore,
  createCommandCenterStore,
  dispatchPalette,
  isPaletteOpen,
  matchKindLabel,
  paletteGroups,
  paletteItems,
  paletteQuery,
  paletteStatus,
  pendingCommand,
  reducePalette,
  scopedCommands,
  type PaletteState,
} from "../src/features/v6-command-center/state";
import {
  CommandCenterClient,
  CommandCenterClientError,
  Routes,
  describeClientError,
  envelopeOf,
  etagForValue,
  failureResponse,
  parseReply,
  queryString,
  routeUrl,
  successResponse,
  type Transport,
} from "../src/features/v6-command-center/api";

function sampleCommand(
  overrides: Partial<CommandDefinition> = {},
): CommandDefinition {
  return {
    id: "note.create",
    title: "Create note",
    category: "Notes",
    keywords: ["new", "write"],
    bindings: [parseKeyChord("Mod+N")],
    when: "",
    enabled: true,
    handler: { kind: HandlerKind.ROUTE, target: "note.create", payload: {} },
    arguments: [],
    description: "Create a note",
    hidden: false,
    priority: 5,
    ...overrides,
  };
}

function commandMap(
  commands: readonly CommandDefinition[] = DEFAULT_COMMANDS,
): Map<string, CommandDefinition> {
  return new Map(commands.map((command) => [command.id, command]));
}

function macroMap() {
  return new Map(DEFAULT_MACROS.map((macro) => [macro.name, macro]));
}

function invocation(
  sequence: number,
  commandId: string,
  overrides: Partial<InvocationRecord> = {},
): InvocationRecord {
  return {
    sequence,
    commandId,
    arguments: {},
    status: InvocationStatus.OK,
    source: "palette",
    macro: "",
    ...overrides,
  };
}

// ---------------------------------------------------------------------------
// Contracts
// ---------------------------------------------------------------------------

test("platform parsing accepts aliases and rejects unknown names", () => {
  assert.equal(parsePlatform("darwin"), Platform.MAC);
  assert.equal(parsePlatform(" Win32 "), Platform.WINDOWS);
  assert.equal(parsePlatform("linux"), Platform.LINUX);
  assert.equal(isPlatform("mac"), true);
  assert.equal(isPlatform("beos"), false);
  assert.throws(() => parsePlatform("beos"), /Unknown platform/);
  assert.deepEqual(Object.values(Platform), ["mac", "windows", "linux"]);
});

test("closed value sets expose guards", () => {
  assert.equal(isMatchKind("prefix"), true);
  assert.equal(isMatchKind("fuzzy"), false);
  assert.equal(isArgumentKind("choice"), true);
  assert.equal(isArgumentKind("file"), false);
  assert.equal(isInvocationStatus("denied"), true);
  assert.equal(isInvocationStatus("skipped"), false);
  assert.equal(API_VERSION, "6.0");
  assert.equal(DEFAULT_LIMIT, 20);
});

test("command ids follow the dotted lowercase grammar", () => {
  assert.equal(isCommandId("note.create"), true);
  assert.equal(isCommandId("Note.Create"), false);
  assert.equal(isCommandId(null), false);
  assert.equal(requireCommandId("vault.lock"), "vault.lock");
  assert.throws(() => requireCommandId("Bad"), /Invalid command id/);
});

test("keyword normalization lowercases and deduplicates", () => {
  assert.equal(normalizeKeyword(" New "), "new");
  assert.deepEqual(normalizeKeywords([" New ", "WRITE"]), ["new", "write"]);
  assert.throws(() => normalizeKeyword("bad@word"), /Invalid keyword/);
  assert.throws(() => normalizeKeywords(["a", "A"]), /unique/);
  assert.throws(
    () => normalizeKeywords(Array.from({ length: 13 }, (_, i) => `k${i}`)),
    /at most/,
  );
});

test("canonical JSON and checksums are deterministic", () => {
  assert.equal(canonicalJson({ b: 2, a: 1 }), '{"a":1,"b":2}');
  assert.deepEqual(jsonNormalize({ b: undefined, a: [1, Number.NaN] }), {
    a: [1, null],
    b: null,
  });
  assert.equal(stableChecksum({ a: 1 }), stableChecksum({ a: 1 }));
  assert.notEqual(stableChecksum({ a: 1 }), stableChecksum({ a: 2 }));
});

test("validation issue helpers format and filter", () => {
  const issue = validationIssue("bad_value", "Out of range", "fields.count");
  assert.equal(formatIssue(issue), "fields.count: bad_value (Out of range)");
  assert.equal(formatIssue({ ...issue, path: "" }), "bad_value: Out of range");
  assert.deepEqual(issuesAt([issue], "fields.count"), [issue]);
  assert.deepEqual(issuesAt([issue], "other"), []);
  assert.equal(firstIssue([]), null);
  assert.equal(firstIssue([issue]), issue);
  assert.throws(() => validationIssue("", "message"), /cannot be blank/);
});

test("API metadata validates and envelopes guard their shape", () => {
  const meta = makeApiMeta({ requestId: "r-1", total: 2 });
  assert.equal(meta.page, 1);
  assert.equal(meta.perPage, DEFAULT_LIMIT);
  assert.equal(meta.version, API_VERSION);
  assert.throws(() => makeApiMeta({ page: 0 }), /Invalid API metadata/);
  assert.equal(isApiEnvelope(makeEnvelope([1, 2])), true);
  assert.equal(isApiEnvelope({ data: [] }), false);
  const failure = makeApiFailure("denied", "No access", { scope: "admin" });
  assert.equal(isApiFailure(failure), true);
  assert.equal(isApiFailure({ error: { code: 1 } }), false);
  assert.throws(() => makeApiFailure("", "message"), /cannot be blank/);
});

test("small utilities behave", () => {
  assert.deepEqual(uniqueStrings(["a", "b", "a"]), ["a", "b"]);
  assert.equal(truncateText("abcdef", 4), "abc…");
  assert.equal(truncateText("abc", 4), "abc");
  assert.equal(truncateText("abc", 0), "");
  assert.equal(titleCase("weak_session-name"), "Weak Session Name");
  assert.equal(compareIds("a", "b"), -1);
  assert.equal(compareIds("b", "a"), 1);
  assert.equal(compareIds("a", "a"), 0);
  assert.equal(clampLimit(0), 1);
  assert.equal(clampLimit(9999), MAX_HISTORY);
  assert.equal(clampLimit(Number.NaN), DEFAULT_LIMIT);
});

// ---------------------------------------------------------------------------
// Keybindings
// ---------------------------------------------------------------------------

test("modifiers and keys normalize canonically", () => {
  assert.equal(canonicalModifier("Control"), "ctrl");
  assert.equal(canonicalModifier("cmd"), "meta");
  assert.deepEqual(canonicalModifiers(["shift", "ctrl", "SHIFT"]), [
    "ctrl",
    "shift",
  ]);
  assert.throws(() => canonicalModifier("hyper"), /Unknown modifier/);
  assert.equal(canonicalKey("p"), "P");
  assert.equal(canonicalKey("esc"), "Escape");
  assert.equal(canonicalKey("f5"), "F5");
  assert.throws(() => canonicalKey(""), /blank/);
  assert.throws(() => canonicalKey("mystery"), /Unknown key/);
  assert.throws(() => canonicalKey("ctrl"), /modifier/);
});

test("strokes parse, validate and match events", () => {
  const stroke = parseKeyStroke("Ctrl+Shift+P");
  assert.equal(stroke.key, "P");
  assert.deepEqual(stroke.modifiers, ["ctrl", "shift"]);
  assert.throws(() => parseKeyStroke(""), /blank/);
  assert.throws(() => parseKeyStroke("Ctrl+"), /Invalid/);
  assert.throws(() => makeKeyStroke("K", ["mod", "ctrl"]), /Mod cannot/);
});

test("chords resolve Mod per platform", () => {
  const chord = parseKeyChord("Mod+K");
  assert.equal(formatKeyChord(chord, Platform.LINUX), "Ctrl+K");
  assert.equal(formatKeyChord(chord, Platform.MAC), "⌘K");
  assert.equal(formatKeyChord(chord, Platform.WINDOWS), "Ctrl+K");
  assert.equal(chordKey(chord, Platform.MAC), "meta+k");
  assert.equal(chordKey(chord, Platform.LINUX), "ctrl+k");
  assert.equal(
    resolveChord(chord, Platform.MAC).strokes[0].modifiers[0],
    "meta",
  );
  assert.equal(primaryModifier(Platform.MAC), "meta");
  assert.equal(primaryModifier(Platform.LINUX), "ctrl");
});

test("chords support chords and enforce limits", () => {
  const chord = parseKeyChord("g g");
  assert.equal(chord.strokes.length, 2);
  assert.equal(formatKeyChord(chord, Platform.LINUX), "G G");
  assert.throws(() => makeKeyChord([]), /at least one stroke/);
  const tooMany = Array.from({ length: MAX_CHORD_STROKES + 1 }, () =>
    parseKeyStroke("g"),
  );
  assert.throws(() => makeKeyChord(tooMany), /at most/);
});

test("binding text normalizes and validates", () => {
  assert.equal(normalizeBindingText("cmd+shift+p", Platform.MAC), "⇧⌘P");
  assert.deepEqual(validateBindingText("Mod+K"), []);
  assert.equal(validateBindingText("Ctrl+")[0].code, "invalid_binding");
  assert.equal(validateBindingText(3)[0].code, "invalid_binding");
  assert.notEqual(tryParseChord("Ctrl+K"), null);
  assert.equal(tryParseChord("Ctrl+"), null);
  assert.equal(bindingHint(null), "");
  assert.equal(bindingHint(parseKeyChord("Mod+K"), Platform.LINUX), "Ctrl+K");
});

test("key events convert to chords and match bindings", () => {
  const chord = eventToChord({ key: "k", ctrlKey: true, shiftKey: true });
  assert.equal(formatKeyChord(chord, Platform.LINUX), "Ctrl+Shift+K");
  assert.equal(
    matchesChord(
      parseKeyChord("Mod+K"),
      { key: "k", ctrlKey: true },
      Platform.LINUX,
    ),
    true,
  );
  assert.equal(
    matchesChord(parseKeyChord("Mod+K"), { key: "k" }, Platform.LINUX),
    false,
  );
  assert.equal(
    matchesChord(
      parseKeyChord("Mod+K"),
      { key: "???", ctrlKey: true },
      Platform.LINUX,
    ),
    false,
  );
  assert.equal(platformFromNavigator("Mozilla/5.0 (Macintosh)"), Platform.MAC);
  assert.equal(platformFromNavigator("Windows NT 10.0"), Platform.WINDOWS);
  assert.equal(platformFromNavigator("X11; Linux x86_64"), Platform.LINUX);
});

test("binding conflicts distinguish definite and potential clashes", () => {
  const entries = [
    { commandId: "file.save", chord: parseKeyChord("Ctrl+S"), when: "" },
    { commandId: "file.save_as", chord: parseKeyChord("Mod+S"), when: "" },
  ];
  const conflicts = detectBindingConflicts(entries, Platform.LINUX);
  assert.equal(conflicts.length, 1);
  assert.equal(conflicts[0].definite, true);
  assert.equal(conflicts[0].severity, "error");
  assert.deepEqual(conflicts[0].commandIds, ["file.save", "file.save_as"]);
  const potential = detectBindingConflicts(
    [
      { commandId: "a.one", chord: parseKeyChord("Ctrl+S"), when: "editor" },
      { commandId: "b.two", chord: parseKeyChord("Ctrl+S"), when: "browser" },
    ],
    Platform.LINUX,
  );
  assert.equal(potential[0].definite, false);
  assert.equal(potential[0].severity, "warning");
  assert.equal(detectBindingConflicts(entries, Platform.MAC).length, 0);
  assert.equal(
    detectBindingConflicts([
      { commandId: "a", chord: parseKeyChord("Ctrl+S"), when: "" },
      { commandId: "a", chord: parseKeyChord("Mod+S"), when: "" },
    ]).length,
    0,
  );
  assert.equal(conflictIssue(conflicts[0]).code, "binding_conflict");
});

// ---------------------------------------------------------------------------
// When clauses
// ---------------------------------------------------------------------------

test("when tokenizer splits operators, literals and dotted fields", () => {
  const kinds = tokenizeWhen("editor.mode == 'vim' && !ready").map(
    (token) => token.kind,
  );
  assert.deepEqual(kinds, [
    "ident",
    "dot",
    "ident",
    "eq",
    "string",
    "and",
    "not",
    "ident",
    "end",
  ]);
  const literals = tokenizeWhen("true false null 42 4.5 -3");
  assert.deepEqual(
    literals.slice(0, -1).map((token) => token.value),
    [true, false, null, 42, 4.5, -3],
  );
  assert.throws(() => tokenizeWhen("a == 'oops"), /Unterminated string/);
  assert.throws(() => tokenizeWhen("a == @"), /Unexpected character/);
});

test("when parser respects precedence and parentheses", () => {
  assert.deepEqual(parseWhen(""), { type: "literal", value: true });
  assert.deepEqual(parseWhen("editor"), { type: "field", path: ["editor"] });
  assert.deepEqual(parseWhen("a && b || c"), {
    type: "or",
    left: {
      type: "and",
      left: { type: "field", path: ["a"] },
      right: { type: "field", path: ["b"] },
    },
    right: { type: "field", path: ["c"] },
  });
  assert.equal(parseWhen("a && (b || c)").type, "and");
  assert.equal(parseWhen("!a && b").type, "and");
  assert.throws(() => parseWhen("(a"), /closing parenthesis/);
  assert.throws(() => parseWhen("a b"), /trailing/);
  assert.throws(() => parseWhen("&&"), /Expected/);
  assert.throws(() => parseWhen("a =="), /Expected/);
  assert.throws(() => parseWhen(")"), /Unexpected/);
  assert.throws(() => parseWhen("a ".repeat(200)), /exceeds/);
});

test("when evaluation follows truthiness, comparisons and short circuits", () => {
  assert.equal(evaluateWhen(""), true);
  assert.equal(evaluateWhen("editor", { editor: true }), true);
  assert.equal(evaluateWhen("editor", { editor: "" }), false);
  assert.equal(evaluateWhen("editor", {}), false);
  assert.equal(evaluateWhen("mode == 'vim'", { mode: "vim" }), true);
  assert.equal(evaluateWhen("mode != 'vim'", { mode: "emacs" }), true);
  assert.equal(evaluateWhen("count == 3", { count: 3 }), true);
  assert.equal(evaluateWhen("flag == true", { flag: true }), true);
  assert.equal(evaluateWhen("flag == 1", { flag: true }), false);
  assert.equal(
    evaluateWhen("editor.mode == 'vim'", { editor: { mode: "vim" } }),
    true,
  );
  assert.equal(evaluateWhen("a && !b", { a: true, b: false }), true);
  assert.equal(evaluateWhen("a || b", { a: false, b: true }), true);
  assert.equal(evaluateWhen("missing && missing.deeper == 1", {}), false);
});

test("when helpers resolve fields, describe and validate", () => {
  assert.equal(truthy(1), true);
  assert.equal(truthy([]), false);
  assert.equal(truthy(null), false);
  assert.equal(resolveField({ a: { b: 3 } }, ["a", "b"]), 3);
  assert.equal(resolveField({ a: 3 }, ["a", "b"]), undefined);
  assert.equal(describeWhen(""), "true");
  assert.equal(describeWhen("mode == 'vim'"), 'mode == "vim"');
  assert.equal(describeWhen("!a"), "!(a)");
  assert.equal(describeWhen("a && b"), "(a && b)");
  assert.equal(describeWhen("a || b"), "(a || b)");
  assert.deepEqual(collectWhenFields("a.b == 1 && c || !d"), ["a.b", "c", "d"]);
  assert.deepEqual(makeContext({ a: 1 }, { b: 2 }), { a: 1, b: 2 });
  assert.deepEqual(validateWhenText("a && b"), []);
  assert.equal(validateWhenText("(")[0].path, "when");
  assert.equal(validateWhenText(3)[0].code, "invalid_when");
  const error = new WhenError("invalid_when", "bad", 3);
  assert.equal(error.asIssue().code, "invalid_when");
  assert.equal(error.position, 3);
});

// ---------------------------------------------------------------------------
// Search
// ---------------------------------------------------------------------------

test("search text helpers normalize and derive acronyms", () => {
  assert.equal(normalizeQuery("  Save   Note "), "save note");
  assert.deepEqual(queryTokens(" Save  note "), ["save", "note"]);
  assert.deepEqual(queryTokens(""), []);
  assert.equal(acronym("Save note as"), "sna");
  assert.equal(idAcronym("entity.create"), "ec");
  assert.equal(isSubsequence("svn", "save note"), true);
  assert.equal(isSubsequence("nvs", "save note"), false);
});

test("search scoring rewards exact ids, prefixes, acronyms and keywords", () => {
  const exact = scoreCommand("note.create", sampleCommand());
  assert.ok(exact !== null);
  assert.ok(exact.score >= SCORE_EXACT_ID);
  assert.deepEqual(exact.kinds, [MatchKind.EXACT]);

  const prefix = scoreCommand("note", sampleCommand());
  assert.ok(prefix !== null);
  assert.equal(prefix.kinds.includes(MatchKind.PREFIX), true);

  const acronymMatch = scoreCommand(
    "sna",
    sampleCommand({ id: "file.write", title: "Save note as" }),
  );
  assert.ok(acronymMatch !== null);
  assert.ok(acronymMatch.score >= SCORE_ACRONYM);

  const keyword = scoreCommand(
    "persist",
    sampleCommand({ keywords: ["persist"] }),
  );
  assert.ok(keyword !== null);
  assert.ok(keyword.score >= SCORE_KEYWORD_EXACT);
  assert.deepEqual(keyword.kinds, [MatchKind.KEYWORD]);
});

test("search scoring covers substrings, subsequences and misses", () => {
  const substring = scoreCommand(
    "ote",
    sampleCommand({ id: "x.y", title: "Create note" }),
  );
  assert.ok(substring !== null);
  assert.equal(substring.kinds.includes(MatchKind.SUBSTRING), true);
  const subsequence = scoreCommand(
    "svn",
    sampleCommand({ id: "x.y", title: "Save note" }),
  );
  assert.ok(subsequence !== null);
  assert.equal(
    scoreCommand("zzz", sampleCommand({ id: "x.y", title: "Save note" })),
    null,
  );
  const multi = scoreCommand("note new", sampleCommand());
  assert.ok(multi !== null);
  assert.equal(scoreCommand("note missing", sampleCommand()), null);
});

test("search scoring boosts priority and recency", () => {
  const base = scoreCommand("note", sampleCommand({ priority: 0 }));
  const priority = scoreCommand("note", sampleCommand({ priority: 5 }));
  const recent = scoreCommand("note", sampleCommand({ priority: 0 }), {
    recency: 4,
  });
  assert.ok(base !== null && priority !== null && recent !== null);
  assert.ok(priority.score > base.score);
  assert.ok(recent.score > base.score);
  const empty = scoreCommand("", sampleCommand(), { recency: 2 });
  assert.ok(empty !== null);
  assert.deepEqual(empty.kinds, [MatchKind.RECENT]);
});

test("ranking is stable, filters hidden and disabled commands and limits", () => {
  const commands = [
    sampleCommand({ id: "b.two" }),
    sampleCommand({ id: "a.one" }),
    sampleCommand({ id: "c.three" }),
  ];
  assert.deepEqual(
    rankCommands("", commands).map((match) => match.commandId),
    ["a.one", "b.two", "c.three"],
  );
  const filtered = rankCommands("", [
    sampleCommand({ id: "shown.ok" }),
    sampleCommand({ id: "hidden.ok", hidden: true }),
    sampleCommand({ id: "disabled.ok", enabled: false }),
  ]);
  assert.deepEqual(
    filtered.map((match) => match.commandId),
    ["shown.ok"],
  );
  assert.equal(
    rankCommands("", commands, { includeHidden: true, enabledOnly: false })
      .length,
    3,
  );
  assert.equal(rankCommands("", commands, { limit: 2 }).length, 2);
  assert.equal(rankCommands("", commands, { limit: 0 }).length, 0);
  assert.throws(() => rankCommands("", commands, { limit: -1 }), /negative/);
  assert.equal(
    rankCommands("", commands, { recency: { "b.two": 5 } })[0].commandId,
    "b.two",
  );
  assert.equal(
    bestMatch("create", [sampleCommand()])?.commandId,
    "note.create",
  );
  assert.equal(bestMatch("zzz", [sampleCommand()]), null);
});

test("highlight segments mark every query occurrence", () => {
  const segments = highlightSegments("Create note", "create no");
  assert.deepEqual(
    segments.filter((segment) => segment.match).map((segment) => segment.text),
    ["Create", "no"],
  );
  assert.deepEqual(highlightSegments("Anything", ""), [
    { text: "Anything", match: false },
  ]);
  assert.deepEqual(highlightSegments("", "x"), [{ text: "", match: false }]);
  const overlapping = highlightSegments("aaaa", "aa aaa");
  assert.equal(
    overlapping
      .filter((segment) => segment.match)
      .map((segment) => segment.text)
      .join(""),
    "aaaa",
  );
});

// ---------------------------------------------------------------------------
// Macros
// ---------------------------------------------------------------------------

test("macro templates identify inputs and step references", () => {
  assert.deepEqual(templateSymbol("$input.title"), {
    kind: "input",
    name: "title",
  });
  assert.deepEqual(templateSymbol("${step2.id}"), {
    kind: "step",
    position: 2,
    argument: "id",
  });
  assert.equal(templateSymbol("literal"), null);
  assert.equal(templateSymbol("${bad}"), null);
});

test("macro validation accepts the default catalogue", () => {
  assert.deepEqual(
    validateMacro(
      macroByName(DEFAULT_MACROS, "triage")!,
      commandMap(),
      macroMap(),
    ),
    [],
  );
});

test("macro validation reports unknown commands, arguments and inputs", () => {
  const commands = commandMap();
  const macros = macroMap();
  const unknownCommand = validateMacro(
    {
      name: "x",
      title: "X",
      steps: [{ commandId: "missing.cmd", arguments: {}, label: "" }],
      description: "",
      inputs: [],
    },
    commands,
    macros,
  );
  assert.equal(unknownCommand[0].code, "macro_unknown_command");
  const unknownArgument = validateMacro(
    {
      name: "x",
      title: "X",
      steps: [
        { commandId: "note.create", arguments: { bogus: "x" }, label: "" },
      ],
      description: "",
      inputs: [],
    },
    commands,
    macros,
  );
  assert.equal(unknownArgument[0].code, "macro_bad_reference");
  const unknownInput = validateMacro(
    {
      name: "x",
      title: "X",
      steps: [
        {
          commandId: "note.create",
          arguments: { title: "$input.query" },
          label: "",
        },
      ],
      description: "",
      inputs: ["title"],
    },
    commands,
    macros,
  );
  assert.equal(unknownInput[0].code, "macro_unknown_input");
  const malformed = validateMacro(
    {
      name: "x",
      title: "X",
      steps: [
        {
          commandId: "note.create",
          arguments: { title: "$input.bad-name" },
          label: "",
        },
      ],
      description: "",
      inputs: [],
    },
    commands,
    macros,
  );
  assert.equal(malformed[0].code, "macro_invalid_template");
});

test("macro validation rejects future step references", () => {
  const issues = validateMacro(
    {
      name: "x",
      title: "X",
      steps: [
        {
          commandId: "note.create",
          arguments: { title: "${step1.title}" },
          label: "",
        },
        {
          commandId: "note.search",
          arguments: { query: "${step2.query}" },
          label: "",
        },
      ],
      description: "",
      inputs: [],
    },
    commandMap(),
    macroMap(),
  );
  assert.equal(issues[0].code, "macro_bad_reference");
});

test("macro expansion substitutes inputs and earlier step outputs", () => {
  const steps = expandMacro(
    "triage",
    { title: "Auth bug" },
    macroMap(),
    commandMap(),
  );
  assert.deepEqual(
    steps.map((step) => step.commandId),
    ["finding.create", "note.search", "editor.toggle_focus"],
  );
  assert.deepEqual(steps[0].arguments, { title: "Auth bug" });
  assert.deepEqual(steps[1].arguments, { query: "Auth bug" });
});

test("macro expansion rejects unknown and missing inputs", () => {
  assert.throws(
    () => expandMacro("triage", {}, macroMap(), commandMap()),
    /Missing macro input/,
  );
  assert.throws(
    () =>
      expandMacro(
        "triage",
        { title: "x", bogus: "y" },
        macroMap(),
        commandMap(),
      ),
    /Unknown macro inputs/,
  );
  assert.throws(
    () => expandMacro("missing", {}, macroMap(), commandMap()),
    /Unknown macro/,
  );
});

test("macro cycles are detected and rotated to the smallest name", () => {
  const commands = commandMap([
    ...DEFAULT_COMMANDS,
    sampleCommand({
      id: "run.alpha",
      handler: { kind: HandlerKind.MACRO, target: "alpha", payload: {} },
    }),
  ]);
  const macros = new Map([
    [
      "beta",
      {
        name: "beta",
        title: "Beta",
        steps: [{ commandId: "editor.toggle_focus", arguments: {}, label: "" }],
        description: "",
        inputs: [],
      },
    ],
    [
      "alpha",
      {
        name: "alpha",
        title: "Alpha",
        steps: [{ commandId: "run.alpha", arguments: {}, label: "" }],
        description: "",
        inputs: [],
      },
    ],
  ]);
  assert.deepEqual(detectMacroCycles(macros, commands), [["alpha"]]);
  assert.deepEqual(detectMacroCycles(macroMap(), commandMap()), []);
  const error = new MacroError("macro_cycle", "loop", "alpha");
  assert.equal(error.asIssue().path, "macro.alpha");
});

test("demo catalogue is internally consistent", () => {
  assert.equal(DEFAULT_COMMANDS.length, 7);
  assert.equal(new Set(DEFAULT_COMMANDS.map((command) => command.id)).size, 7);
  assert.equal(commandById(DEFAULT_COMMANDS, "note.create")?.category, "Notes");
  assert.equal(commandById(DEFAULT_COMMANDS, "missing.cmd"), null);
  assert.equal(macroByName(DEFAULT_MACROS, "triage")?.inputs[0], "title");
  assert.equal(ArgumentKind.STRING, "string");
});

// ---------------------------------------------------------------------------
// History
// ---------------------------------------------------------------------------

test("history appends monotonic sequences and trims to the limit", () => {
  let records: InvocationRecord[] = [];
  assert.equal(nextSequence(records), 1);
  records = appendInvocation(records, { commandId: "note.create" });
  records = appendInvocation(records, {
    commandId: "note.search",
    arguments: { query: "x" },
    status: InvocationStatus.DENIED,
  });
  assert.deepEqual(
    records.map((record) => record.sequence),
    [1, 2],
  );
  assert.equal(nextSequence(records), 3);
  assert.equal(records[1].status, InvocationStatus.DENIED);
  assert.equal(records[1].arguments.query, "x");
  const trimmed = appendInvocation(
    [invocation(1, "a.one"), invocation(2, "b.two")],
    { commandId: "c.three" },
    2,
  );
  assert.deepEqual(
    trimmed.map((record) => record.commandId),
    ["b.two", "c.three"],
  );
  assert.throws(
    () => appendInvocation([], { commandId: "a.b" }, 0),
    /between 1 and/,
  );
});

test("history dedupe keeps the latest invocation per command", () => {
  const records = [
    invocation(1, "a.one"),
    invocation(2, "b.two"),
    invocation(3, "a.one"),
  ];
  assert.deepEqual(
    dedupeHistory(records).map((record) => record.sequence),
    [3, 2],
  );
  assert.deepEqual(recentCommands(records), ["a.one", "b.two"]);
  assert.deepEqual(recentCommands(records, 1), ["a.one"]);
  assert.throws(() => recentCommands(records, -1), /negative/);
  assert.deepEqual(recencyWeights(records), { "a.one": 6, "b.two": 5 });
  assert.deepEqual(historyCounts(records), { "a.one": 2, "b.two": 1 });
  assert.deepEqual(failedInvocations(records), []);
  assert.equal(
    failedInvocations([
      invocation(1, "a.one", { status: InvocationStatus.FAILED }),
    ]).length,
    1,
  );
});

test("history wire conversion round trips", () => {
  const record = invocation(4, "note.create", {
    arguments: { title: "x" },
    macro: "triage",
  });
  const wire = historyToWire(record);
  assert.equal(wire.command_id, "note.create");
  assert.deepEqual(historyFromWire(wire), record);
  assert.deepEqual(
    historyFromWire({}),
    invocation(0, "", {
      source: "palette",
    }),
  );
});

test("history validation enforces ordering and limits", () => {
  assert.deepEqual(
    validateHistory([invocation(1, "a.one"), invocation(2, "b.two")]),
    [],
  );
  assert.equal(
    validateHistory([invocation(2, "a"), invocation(2, "b")])[0].code,
    "invalid_value",
  );
  assert.equal(
    validateHistory([invocation(1, "a")], 0)[0].code,
    "invalid_value",
  );
  assert.equal(
    validateHistory([invocation(1, "a"), invocation(2, "b")], 1)[0].code,
    "too_many",
  );
  assert.equal(validateHistory([invocation(1, "  ")])[0].code, "invalid_id");
  assert.equal(describeHistory([]), "No commands have been run yet.");
  assert.equal(
    describeHistory([invocation(1, "a"), invocation(2, "a")]),
    "2 invocations across 1 commands.",
  );
});

// ---------------------------------------------------------------------------
// Palette state
// ---------------------------------------------------------------------------

function openState(): PaletteState {
  let state = reducePalette(
    { ...INITIAL_PALETTE_STATE, commands: DEFAULT_COMMANDS },
    { type: "palette/open" },
  );
  state = reducePalette(state, { type: "query/set", query: "" });
  return state;
}

test("palette reducer opens, closes, toggles and resets", () => {
  let state = openState();
  assert.equal(isPaletteOpen(state), true);
  assert.equal(paletteQuery(state), "");
  state = reducePalette(state, {
    type: "palette/activate",
    commandId: "note.create",
  });
  assert.equal(pendingCommand(state), "note.create");
  state = reducePalette(state, {
    type: "argument/set",
    name: "title",
    value: "x",
  });
  assert.equal(state.pendingArguments.title, "x");
  state = reducePalette(state, { type: "palette/commit" });
  assert.equal(pendingCommand(state), null);
  assert.equal(state.open, false);
  state = reducePalette(state, { type: "palette/toggle" });
  assert.equal(state.open, true);
  state = reducePalette(state, { type: "palette/toggle" });
  assert.equal(state.open, false);
  const revision = state.revision;
  state = reducePalette(state, { type: "state/reset" });
  assert.equal(state.revision, revision + 1);
  assert.deepEqual(state.commands, []);
});

test("palette navigation clamps within the result list", () => {
  let state = openState();
  const total = paletteItems(state).length;
  assert.equal(total, 6);
  state = reducePalette(state, { type: "list/move", delta: 100 });
  assert.equal(state.activeIndex, total - 1);
  state = reducePalette(state, { type: "list/move", delta: -100 });
  assert.equal(state.activeIndex, 0);
  state = reducePalette(state, { type: "list/set", index: 3 });
  assert.equal(state.activeIndex, 3);
  assert.equal(clampActiveIndex(9, 3), 2);
  assert.equal(clampActiveIndex(-4, 3), 0);
  assert.equal(clampActiveIndex(2, 0), 0);
  assert.equal(activeItem(state)?.commandId, paletteItems(state)[3].commandId);
});

test("palette queries filter, group and rank commands", () => {
  let state = openState();
  state = reducePalette(state, { type: "query/set", query: "vault" });
  const groups = paletteGroups(state);
  assert.deepEqual(
    groups.map((group) => group.category),
    ["Security"],
  );
  assert.equal(groups[0].items[0].commandId, "vault.lock");
  assert.equal(paletteItems(state)[0].binding, "Ctrl+Shift+L");
  assert.equal(paletteStatus(state).includes("/1)"), true);
  state = reducePalette(state, { type: "query/set", query: "zzz" });
  assert.deepEqual(paletteGroups(state), []);
  assert.equal(paletteStatus(state), "no matches");
  assert.equal(activeItem(state), null);
});

test("palette scopes filter by recency, category and context", () => {
  let state = openState();
  state = reducePalette(state, {
    type: "history/set",
    records: [invocation(1, "vault.lock")],
  });
  state = reducePalette(state, {
    type: "scope/set",
    scope: PaletteScope.RECENT,
  });
  assert.deepEqual(
    scopedCommands(state).map((command) => command.id),
    ["vault.lock"],
  );
  state = reducePalette(state, { type: "category/set", category: "Notes" });
  assert.equal(state.scope, PaletteScope.CATEGORY);
  assert.deepEqual(
    scopedCommands(state).map((command) => command.id),
    ["note.create", "note.search"],
  );
  state = reducePalette(state, { type: "category/set", category: "" });
  assert.equal(state.scope, PaletteScope.ALL);
  assert.equal(
    availableCommands(state).some((command) => command.id === "finding.create"),
    false,
  );
  state = reducePalette(state, {
    type: "context/set",
    context: { engagement: { active: true } },
  });
  assert.equal(
    availableCommands(state).some((command) => command.id === "finding.create"),
    true,
  );
  state = reducePalette(state, {
    type: "platform/set",
    platform: Platform.MAC,
  });
  assert.equal(state.platform, Platform.MAC);
});

test("palette records invocations into history", () => {
  let state = openState();
  state = reducePalette(state, {
    type: "invocation/record",
    commandId: "note.create",
  });
  state = reducePalette(state, {
    type: "invocation/record",
    commandId: "vault.lock",
    macro: "triage",
  });
  assert.deepEqual(
    state.history.map((record) => record.commandId),
    ["note.create", "vault.lock"],
  );
  assert.equal(state.history[1].macro, "triage");
});

test("match kind labels are human readable", () => {
  assert.equal(matchKindLabel(MatchKind.PREFIX), "Prefix");
  assert.equal(matchKindLabel(MatchKind.KEYWORD), "Keyword");
});

test("zustand stores share the reducer", () => {
  const store = createCommandCenterStore({ commands: DEFAULT_COMMANDS });
  store.setState((state) => reducePalette(state, { type: "palette/open" }));
  store.setState((state) =>
    reducePalette(state, { type: "query/set", query: "vault" }),
  );
  assert.equal(store.getState().query, "vault");
  assert.deepEqual(
    paletteItems(store.getState()).map((item) => item.commandId),
    ["vault.lock"],
  );
  assert.equal(commandCenterStore.getState().revision >= 0, true);
  dispatchPalette({ type: "palette/open" });
  assert.equal(commandCenterStore.getState().open, true);
  dispatchPalette({ type: "palette/close" });
  assert.equal(commandCenterStore.getState().open, false);
});

// ---------------------------------------------------------------------------
// API client
// ---------------------------------------------------------------------------

test("URL builders encode and sort parameters", () => {
  assert.equal(queryString({ b: 2, a: "x", skip: undefined }), "?a=x&b=2");
  assert.equal(queryString(), "");
  assert.equal(
    routeUrl("local://command-center/", "/commands.list", { limit: 5 }),
    "local://command-center/commands.list?limit=5",
  );
});

test("envelopes and ETags are deterministic", () => {
  const envelope = envelopeOf({ ok: true }, { requestId: "r-9", total: 1 });
  assert.equal(envelope.meta.requestId, "r-9");
  assert.equal(envelope.meta.etag, etagForValue({ ok: true }));
  assert.equal(etagForValue({ ok: true }), etagForValue({ ok: true }));
  assert.equal(isApiEnvelope(envelope), true);
  assert.equal(successResponse([1, 2]).status, 200);
  assert.equal(failureResponse("denied", "No", 403).status, 403);
});

test("parseReply returns data and raises typed errors", () => {
  const ok = parseReply<number[]>(successResponse([1, 2]));
  assert.deepEqual(ok.data, [1, 2]);
  assert.throws(
    () => parseReply(failureResponse("denied", "No access", 403)),
    (error: unknown) =>
      error instanceof CommandCenterClientError &&
      error.code === "denied" &&
      error.status === 403,
  );
  assert.throws(
    () => parseReply({ status: 200, body: { data: [] } }),
    (error: unknown) =>
      error instanceof CommandCenterClientError &&
      error.code === "invalid_envelope",
  );
  assert.throws(
    () => parseReply({ status: 304, body: null }),
    (error: unknown) =>
      error instanceof CommandCenterClientError &&
      error.code === "not_modified",
  );
  assert.throws(
    () => parseReply({ status: 500, body: null }),
    (error: unknown) =>
      error instanceof CommandCenterClientError &&
      error.code === "request_failed",
  );
  const error = new CommandCenterClientError("denied", "No access", 403, {
    scope: "admin",
  });
  assert.equal(describeClientError(error), "denied (403): No access");
  assert.equal(error.details.scope, "admin");
});

test("client dispatches routes and tracks requests", async () => {
  const seen: string[] = [];
  const transport: Transport = async (request) => {
    seen.push(request.route);
    if (request.route === Routes.HEALTH) {
      return successResponse({
        status: "ok",
        version: API_VERSION,
        platform: "linux",
        counts: { commands: 1 },
      });
    }
    if (request.route === Routes.COMMANDS_GET) {
      return successResponse(sampleCommand());
    }
    if (request.route === Routes.COMMANDS_REGISTER) {
      return successResponse(sampleCommand(), 201);
    }
    if (request.route === Routes.PALETTE_QUERY) {
      return successResponse({
        query: "note",
        platform: "linux",
        matches: [],
        groups: [],
        total: 0,
      });
    }
    if (request.route === Routes.MACROS_EXPAND) {
      return successResponse([
        { step: 1, commandId: "note.create", arguments: {}, label: "" },
      ]);
    }
    return failureResponse("unknown_route", "No route", 404);
  };
  const client = new CommandCenterClient({ transport, defaultLimit: 5 });
  assert.equal(client.url("health"), "local://command-center/health");
  assert.equal(CommandCenterClient.version(), API_VERSION);
  const health = await client.health();
  assert.equal(health.status, "ok");
  assert.equal((await client.command("note.create")).id, "note.create");
  assert.equal((await client.register(sampleCommand())).id, "note.create");
  assert.equal((await client.palette("note")).total, 0);
  assert.equal(
    (await client.expandMacro("triage", { title: "x" }))[0].commandId,
    "note.create",
  );
  await assert.rejects(
    () => client.conflicts(Platform.LINUX),
    (error: unknown) =>
      error instanceof CommandCenterClientError &&
      error.code === "unknown_route",
  );
  assert.deepEqual(seen, [
    "health",
    "commands.get",
    "commands.register",
    "palette.query",
    "macros.expand",
    "bindings.conflicts",
  ]);
  assert.equal(client.requestCount(), 6);
  assert.equal(client.lastRequest()?.route, "bindings.conflicts");
  assert.equal(client.lastRequest()?.requestId, "req-000006");
});

test("client passes list options through the payload", async () => {
  const captured: Record<string, unknown>[] = [];
  const client = new CommandCenterClient({
    transport: async (request) => {
      captured.push({ ...request.payload });
      return successResponse([]);
    },
  });
  await client.commands({
    category: "Notes",
    includeHidden: true,
    page: 2,
    perPage: 3,
  });
  assert.deepEqual(captured[0], {
    category: "Notes",
    include_hidden: true,
    page: 2,
    per_page: 3,
  });
});

test("issues carry stable paths", () => {
  const issues: ValidationIssue[] = [
    validationIssue("invalid_value", "Bad", "command.id"),
  ];
  assert.equal(issuesAt(issues, "command.id").length, 1);
});
