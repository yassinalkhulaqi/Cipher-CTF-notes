import assert from "node:assert/strict";
import test from "node:test";

import {
  BUILTIN_COMMANDS,
  allCapabilities,
  allowedFor,
  bindingsMatch,
  bindingLookup,
  commandLabel,
  fuzzyScore,
  groupCommands,
  parseBinding,
  formatBinding,
  rankCommands,
} from "../src/features/interface-kernel/commands";
import {
  contrastRatio,
  cssVariables,
  darken,
  formatHex,
  parseHex,
  relativeLuminance,
  tokenMap,
  wcagLevel,
} from "../src/features/interface-kernel/tokens";
import {
  activeCommand,
  initialPaletteState,
  paletteSummary,
  reducePalette,
  recentCommands,
  refreshPalette,
} from "../src/features/interface-kernel/state";
import {
  buildModel,
  describeSurface,
  handleSurfaceKey,
} from "../src/features/interface-kernel/CommandSurface";
import {
  preferenceAttributes,
  prefersReducedMotion,
  themeSummary,
} from "../src/features/interface-kernel/ThemeProvider";
import {
  KernelClient,
  KernelClientError,
  describeOutcome,
} from "../src/features/interface-kernel/api";
import {
  DEFAULT_PREFERENCE,
  clampScale,
  isApiFailure,
  type CommandContext,
  type PaletteState,
  type Preference,
} from "../src/features/interface-kernel/types";

function context(query = ""): CommandContext {
  return {
    surface: "palette.root",
    focus: "command",
    capabilities: allCapabilities(),
    query,
    selection: [],
    revision: 1,
  };
}

function preference(overrides: Partial<Preference> = {}): Preference {
  return { ...DEFAULT_PREFERENCE, ...overrides };
}

test("builtin command catalogue is unique and parsed", () => {
  const ids = BUILTIN_COMMANDS.map((command) => command.id);
  assert.equal(new Set(ids).size, ids.length);
  assert.equal(BUILTIN_COMMANDS.length, 20);
  for (const command of BUILTIN_COMMANDS) {
    assert.ok(command.binding);
    assert.ok(command.title.length > 0);
    assert.equal(command.hidden, false);
  }
});

test("keybinding parsing normalizes aliases and rejects errors", () => {
  assert.deepEqual(parseBinding("Control+Shift+K").modifiers, [
    "Ctrl",
    "Shift",
  ]);
  assert.deepEqual(parseBinding("meta+alt+F5").modifiers, ["Cmd", "Alt"]);
  assert.equal(formatBinding(parseBinding("Ctrl+Shift+K")), "Ctrl+Shift+K");
  assert.equal(formatBinding(parseBinding("Ctrl+K"), "mac"), "⌃K");
  assert.throws(() => parseBinding("Hyper+K"));
  assert.throws(() => parseBinding("Ctrl+F42"));
  assert.throws(() => parseBinding("Ctrl+Control+K"));
  assert.ok(
    bindingsMatch(parseBinding("Shift+Ctrl+a"), parseBinding("Ctrl+Shift+A")),
  );
});

test("fuzzy scoring tiers are ordered", () => {
  assert.ok(
    fuzzyScore("save", "save").score > fuzzyScore("save", "save note").score,
  );
  assert.ok(
    fuzzyScore("save", "save note").score >
      fuzzyScore("save", "file save note").score,
  );
  assert.ok(
    fuzzyScore("ave", "save note").score > fuzzyScore("s n", "save note").score,
  );
  assert.equal(fuzzyScore("zzz", "save note").score, 0);
  assert.equal(fuzzyScore("", "anything").score, 1);
});

test("ranking filters capabilities and repeats recent commands first", () => {
  const limited: CommandContext = { ...context(), capabilities: ["edit"] };
  const rows = rankCommands("save", limited);
  assert.ok(rows.length >= 1);
  assert.equal(rows[0].spec.id, "file.save");
  assert.ok(rows.every((row) => allowedFor(row.spec, limited)));
  assert.equal(rankCommands("save", limited, BUILTIN_COMMANDS, 0).length, 0);
  assert.ok(bindingLookup(parseBinding("Ctrl+S"), limited));
  assert.equal(bindingLookup(parseBinding("F12"), limited), undefined);
});

test("grouping commands is alphabetical", () => {
  const groups = groupCommands(BUILTIN_COMMANDS);
  const names = [...groups.keys()];
  assert.deepEqual(names, [...names].sort());
  assert.ok(groups.has("File"));
  assert.equal(commandLabel(BUILTIN_COMMANDS[0]), "File / New note");
});

test("palette reducer manages query, movement, activation, and recents", () => {
  let state: PaletteState = initialPaletteState(["file.open"]);
  assert.equal(state.open, false);
  state = reducePalette(state, { type: "open" });
  assert.equal(state.open, true);
  state = reducePalette(state, { type: "query", value: "save" });
  assert.equal(state.query, "save");
  state = refreshPalette(state, context("save"));
  assert.ok(state.rows.length > 0);
  assert.equal(state.rows[0].spec.id, "file.save");
  state = reducePalette(state, { type: "move", delta: 1 });
  assert.equal(state.activeIndex, 1);
  state = reducePalette(state, { type: "move", delta: -1 });
  assert.equal(state.activeIndex, 0);
  state = reducePalette(state, { type: "activate", id: "file.save" });
  assert.equal(state.pending, "file.save");
  assert.equal(state.recent[0], "file.save");
  assert.equal(activeCommand(state)?.spec.id, "file.save");
  state = reducePalette(state, { type: "commit" });
  assert.equal(state.open, false);
  assert.equal(state.pending, null);
  assert.deepEqual(recentCommands(state).slice(0, 1), ["file.save"]);
  assert.ok(paletteSummary(state).includes("closed"));
});

test("refresh promotes recent commands and keeps index in range", () => {
  let state = reducePalette(initialPaletteState(["file.new"]), {
    type: "open",
  });
  state = refreshPalette(state, context(""));
  assert.equal(state.rows[0].spec.id, "file.new");
  state = reducePalette(state, { type: "move", delta: 5 });
  const refreshed = refreshPalette(state, context("save"));
  assert.ok(refreshed.activeIndex < refreshed.rows.length);
});

test("surface model groups rows and reports selection", () => {
  let state = refreshPalette(
    reducePalette(initialPaletteState(), { type: "open" }),
    context(""),
  );
  const model = buildModel(state, 5);
  assert.equal(model.rows.length, 5);
  assert.ok(model.groups.size >= 1);
  assert.ok(model.selectedId);
  assert.ok(describeSurface(model).includes("rows across"));
  state = reducePalette(state, { type: "results", rows: [] });
  assert.equal(buildModel(state, 5).selectedId, null);
});

test("surface keyboard helper handles navigation and dismissal", () => {
  let state = refreshPalette(
    reducePalette(initialPaletteState(), { type: "open" }),
    context(""),
  );
  const dispatch = (action: Parameters<typeof reducePalette>[1]) => {
    state = reducePalette(state, action);
  };
  const event = (key: string) =>
    ({ key, preventDefault: () => undefined }) as never;
  handleSurfaceKey(event("ArrowDown"), state, dispatch);
  assert.equal(state.activeIndex, 1);
  handleSurfaceKey(event("ArrowUp"), state, dispatch);
  assert.equal(state.activeIndex, 0);
  handleSurfaceKey(event("End"), state, dispatch);
  assert.equal(state.activeIndex, state.rows.length - 1);
  handleSurfaceKey(event("Home"), state, dispatch);
  assert.equal(state.activeIndex, 0);
  let invoked = "";
  handleSurfaceKey(event("Enter"), state, dispatch, (id) => (invoked = id));
  assert.ok(invoked);
  handleSurfaceKey(event("Escape"), state, dispatch);
  assert.equal(state.open, false);
});

test("color utilities round-trip and contrast is symmetric", () => {
  assert.deepEqual(parseHex("#abc"), [170, 187, 204]);
  assert.equal(formatHex([170, 187, 204]), "#aabbcc");
  assert.throws(() => parseHex("#12"));
  assert.ok(relativeLuminance("#ffffff") > relativeLuminance("#000000"));
  assert.equal(contrastRatio("#000000", "#ffffff").toFixed(1), "21.0");
  assert.equal(
    contrastRatio("#ffffff", "#000000"),
    contrastRatio("#000000", "#ffffff"),
  );
  assert.equal(wcagLevel(7), "AAA");
  assert.equal(wcagLevel(4.5), "AA");
  assert.equal(wcagLevel(2), "Fail");
  assert.equal(darken("#808080", 0.5), "#404040");
});

test("tokens respond to density, motion, scale, and contrast", () => {
  const compact = tokenMap(preference({ density: "compact", motion: "off" }));
  const roomy = tokenMap(preference({ density: "comfortable", scale: 1.5 }));
  assert.equal(compact["--v5-layout-row-h"], "26px");
  assert.equal(roomy["--v5-layout-row-h"], "44px");
  assert.equal(compact["--v5-duration-medium"], "0ms");
  assert.equal(roomy["--v5-layout-header-h"], "72px");
  const css = cssVariables(preference(), "html");
  assert.ok(css.startsWith("html {"));
  assert.ok(css.includes("--v5-color-accent:"));
  assert.equal(
    preferenceAttributes(preference({ direction: "rtl" })).dir,
    "rtl",
  );
  assert.equal(clampScale(99), 1.5);
  assert.equal(clampScale(Number.NaN), 1);
  assert.equal(typeof prefersReducedMotion(), "boolean");
});

test("theme summary reports the weakest contrast pair", () => {
  const summary = themeSummary({
    preference: preference(),
    attributes: {},
    contrast: [
      { label: "a", ratio: 8, level: "AAA" },
      { label: "b", ratio: 2, level: "Fail" },
    ],
    reducedMotion: false,
  });
  assert.ok(summary.includes("weakest b Fail"));
  assert.ok(summary.startsWith("light/default"));
});

test("local client decodes envelopes and raises typed errors", async () => {
  const client = new KernelClient();
  assert.equal((await client.palette("save", 1, 2)).length, 0);
  assert.ok(client.etagFor("palette?q=save&page=1&per_page=2") !== undefined);
  const failure = new KernelClientError("forbidden", "denied", ["one"]);
  assert.equal(failure.code, "forbidden");
  assert.deepEqual(failure.details, ["one"]);
  assert.equal(isApiFailure({ error: { code: "x" } }), true);
  assert.equal(isApiFailure({ data: {} }), false);
  assert.equal(
    describeOutcome({
      id: "file.save",
      status: "ok",
      ok: true,
      message: "saved",
      effects: [],
      eventCount: 1,
      preferenceChanged: false,
    }),
    "file.save: ok",
  );
  client.reset();
  assert.equal(client.etagFor("palette?q=save&page=1&per_page=2"), undefined);
});
