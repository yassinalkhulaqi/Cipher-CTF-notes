/**
 * Keybinding parsing, platform-aware formatting, matching and conflicts.
 *
 * Bindings are written as `Mod+K`, `Ctrl+Shift+P` or chords such as `g g`.
 * `Mod` resolves to Command on macOS and Control everywhere else. Every
 * function is pure: the platform is always an argument.
 */

import {
  MAX_CHORD_STROKES,
  Platform,
  parsePlatform,
  validationIssue,
  type BindingConflict,
  type KeyChord,
  type KeyStroke,
  type ValidationIssue,
} from "./types";

export const MODIFIER_ORDER: readonly string[] = [
  "mod",
  "ctrl",
  "meta",
  "alt",
  "shift",
];

const MODIFIER_ALIASES: Readonly<Record<string, string>> = {
  mod: "mod",
  ctrl: "ctrl",
  control: "ctrl",
  ctl: "ctrl",
  meta: "meta",
  cmd: "meta",
  command: "meta",
  super: "meta",
  win: "meta",
  windows: "meta",
  alt: "alt",
  option: "alt",
  opt: "alt",
  shift: "shift",
};

const NAMED_KEYS: Readonly<Record<string, string>> = {
  esc: "Escape",
  escape: "Escape",
  enter: "Enter",
  return: "Enter",
  tab: "Tab",
  space: "Space",
  spacebar: "Space",
  backspace: "Backspace",
  delete: "Delete",
  del: "Delete",
  insert: "Insert",
  ins: "Insert",
  home: "Home",
  end: "End",
  pageup: "PageUp",
  pgup: "PageUp",
  pagedown: "PageDown",
  pgdn: "PageDown",
  up: "ArrowUp",
  arrowup: "ArrowUp",
  down: "ArrowDown",
  arrowdown: "ArrowDown",
  left: "ArrowLeft",
  arrowleft: "ArrowLeft",
  right: "ArrowRight",
  arrowright: "ArrowRight",
  plus: "+",
  minus: "-",
  comma: ",",
  period: ".",
  slash: "/",
  backslash: "\\",
  semicolon: ";",
  quote: "'",
  backquote: "`",
  bracketleft: "[",
  bracketright: "]",
};

const FUNCTION_KEY = /^F([1-9]|1[0-9]|2[0-4])$/;

export interface KeyEventLike {
  readonly key: string;
  readonly ctrlKey?: boolean;
  readonly metaKey?: boolean;
  readonly altKey?: boolean;
  readonly shiftKey?: boolean;
}

export interface BoundBinding {
  readonly commandId: string;
  readonly chord: KeyChord;
  readonly when: string;
}

export function canonicalModifier(name: string): string {
  const text = name.trim().toLowerCase();
  const resolved = MODIFIER_ALIASES[text];
  if (resolved === undefined) {
    throw new Error(`Unknown modifier: ${name}`);
  }
  return resolved;
}

export function canonicalModifiers(names: readonly string[]): string[] {
  const resolved = new Set(names.map((name) => canonicalModifier(name)));
  return MODIFIER_ORDER.filter((modifier) => resolved.has(modifier));
}

export function canonicalKey(raw: string): string {
  const text = raw.trim();
  if (text.length === 0) {
    throw new Error("Key name cannot be blank");
  }
  if (text.length === 1) {
    return /[a-z]/i.test(text) ? text.toUpperCase() : text;
  }
  const lowered = text.toLowerCase();
  const named = NAMED_KEYS[lowered];
  if (named !== undefined) return named;
  const upper = text.toUpperCase();
  if (FUNCTION_KEY.test(upper)) return upper;
  if (MODIFIER_ALIASES[lowered] !== undefined) {
    throw new Error(`Expected a key, found modifier: ${raw}`);
  }
  throw new Error(`Unknown key name: ${raw}`);
}

export function parseKeyStroke(text: string): KeyStroke {
  if (typeof text !== "string" || text.trim().length === 0) {
    throw new Error("Key stroke cannot be blank");
  }
  const parts = text.split("+").map((part) => part.trim());
  if (parts.some((part) => part.length === 0)) {
    throw new Error(`Invalid key stroke: ${text}`);
  }
  const modifiers: string[] = [];
  let key = "";
  parts.forEach((part, position) => {
    const last = position === parts.length - 1;
    if (!last) {
      modifiers.push(canonicalModifier(part));
    } else {
      key = part;
    }
  });
  return makeKeyStroke(key, modifiers);
}

export function makeKeyStroke(
  key: string,
  modifiers: readonly string[] = [],
): KeyStroke {
  const normalized = canonicalModifiers(modifiers);
  if (
    normalized.includes("mod") &&
    (normalized.includes("ctrl") || normalized.includes("meta"))
  ) {
    throw new Error("Mod cannot be combined with Ctrl or Meta");
  }
  return { key: canonicalKey(key), modifiers: normalized };
}

export function parseKeyChord(text: string): KeyChord {
  if (typeof text !== "string" || text.trim().length === 0) {
    throw new Error("Key chord cannot be blank");
  }
  const strokes = text
    .trim()
    .split(/\s+/)
    .map((part) => parseKeyStroke(part));
  return makeKeyChord(strokes);
}

export function makeKeyChord(strokes: readonly KeyStroke[]): KeyChord {
  if (strokes.length === 0) {
    throw new Error("A key chord needs at least one stroke");
  }
  if (strokes.length > MAX_CHORD_STROKES) {
    throw new Error(
      `A key chord supports at most ${MAX_CHORD_STROKES} strokes`,
    );
  }
  return { strokes: [...strokes] };
}

export function tryParseChord(text: string): KeyChord | null {
  try {
    return parseKeyChord(text);
  } catch {
    return null;
  }
}

export function resolveChord(chord: KeyChord, platform: Platform): KeyChord {
  return makeKeyChord(
    chord.strokes.map((stroke) =>
      makeKeyStroke(
        stroke.key,
        stroke.modifiers.map((modifier) =>
          modifier === "mod"
            ? platform === Platform.MAC
              ? "meta"
              : "ctrl"
            : modifier,
        ),
      ),
    ),
  );
}

const MAC_KEY_LABELS: Readonly<Record<string, string>> = {
  ArrowUp: "↑",
  ArrowDown: "↓",
  ArrowLeft: "←",
  ArrowRight: "→",
  Enter: "↩",
  Tab: "⇥",
  Backspace: "⌫",
  Delete: "⌦",
  Escape: "⎋",
};

const MAC_MODIFIER_SYMBOLS: Readonly<Record<string, string>> = {
  ctrl: "⌃",
  meta: "⌘",
  alt: "⌥",
  shift: "⇧",
};

const MODIFIER_LABELS: Readonly<Record<string, string>> = {
  ctrl: "Ctrl",
  meta: "Meta",
  alt: "Alt",
  shift: "Shift",
};

export function formatKeyStroke(
  stroke: KeyStroke,
  platform: Platform = Platform.LINUX,
): string {
  const resolved = resolveChord(makeKeyChord([stroke]), platform).strokes[0];
  if (platform === Platform.MAC) {
    const prefix = ["ctrl", "alt", "shift", "meta"]
      .filter((modifier) => resolved.modifiers.includes(modifier))
      .map((modifier) => MAC_MODIFIER_SYMBOLS[modifier])
      .join("");
    const key = MAC_KEY_LABELS[resolved.key] ?? resolved.key;
    return `${prefix}${key}`;
  }
  const parts = ["ctrl", "meta", "alt", "shift"]
    .filter((modifier) => resolved.modifiers.includes(modifier))
    .map((modifier) => MODIFIER_LABELS[modifier]);
  parts.push(resolved.key);
  return parts.join("+");
}

export function formatKeyChord(
  chord: KeyChord,
  platform: Platform = Platform.LINUX,
): string {
  return chord.strokes
    .map((stroke) => formatKeyStroke(stroke, platform))
    .join(" ");
}

export function chordKey(chord: KeyChord, platform: Platform): string {
  return resolveChord(chord, platform)
    .strokes.map((stroke) =>
      [...stroke.modifiers, stroke.key.toLowerCase()].join("+"),
    )
    .join(" ");
}

export function normalizeBindingText(
  text: string,
  platform: Platform = Platform.LINUX,
): string {
  return formatKeyChord(parseKeyChord(text), platform);
}

export function validateBindingText(
  text: unknown,
  path = "binding",
): ValidationIssue[] {
  if (typeof text !== "string") {
    return [validationIssue("invalid_binding", "Binding must be text", path)];
  }
  if (text.trim().length === 0) {
    return [
      validationIssue("invalid_binding", "Binding cannot be blank", path),
    ];
  }
  try {
    parseKeyChord(text);
  } catch (error) {
    return [
      validationIssue(
        "invalid_binding",
        error instanceof Error ? error.message : String(error),
        path,
      ),
    ];
  }
  return [];
}

export function eventToChord(event: KeyEventLike): KeyChord {
  const modifiers: string[] = [];
  if (event.ctrlKey) modifiers.push("ctrl");
  if (event.metaKey) modifiers.push("meta");
  if (event.altKey) modifiers.push("alt");
  if (event.shiftKey) modifiers.push("shift");
  return makeKeyChord([makeKeyStroke(event.key, modifiers)]);
}

export function matchesChord(
  chord: KeyChord,
  event: KeyEventLike,
  platform: Platform = Platform.LINUX,
): boolean {
  let key = "";
  try {
    key = canonicalKey(event.key);
  } catch {
    return false;
  }
  const resolved = resolveChord(chord, platform).strokes[0];
  const pressed: Record<string, boolean> = {
    ctrl: event.ctrlKey === true,
    meta: event.metaKey === true,
    alt: event.altKey === true,
    shift: event.shiftKey === true,
  };
  const expected = new Set(resolved.modifiers);
  if (
    Object.keys(pressed).some(
      (modifier) => pressed[modifier] !== expected.has(modifier),
    )
  ) {
    return false;
  }
  return resolved.key === key;
}

export function detectBindingConflicts(
  entries: readonly BoundBinding[],
  platform: Platform = Platform.LINUX,
): BindingConflict[] {
  const grouped = new Map<string, BoundBinding[]>();
  for (const entry of entries) {
    const key = chordKey(entry.chord, platform);
    const bucket = grouped.get(key);
    if (bucket === undefined) {
      grouped.set(key, [entry]);
    } else {
      bucket.push(entry);
    }
  }
  const conflicts: BindingConflict[] = [];
  for (const key of [...grouped.keys()].sort()) {
    const bucket = grouped.get(key) ?? [];
    const commandIds = [
      ...new Set(bucket.map((entry) => entry.commandId)),
    ].sort();
    if (commandIds.length < 2) continue;
    const whens = bucket.map((entry) => entry.when);
    const definite =
      whens.some((when) => when.trim().length === 0) ||
      new Set(whens).size === 1;
    conflicts.push({
      binding: formatKeyChord(bucket[0].chord, platform),
      commandIds,
      whens,
      platform,
      definite,
      severity: definite ? "error" : "warning",
    });
  }
  return conflicts;
}

export function conflictIssue(conflict: BindingConflict): ValidationIssue {
  return validationIssue(
    "binding_conflict",
    `Binding ${conflict.binding} is claimed by: ${conflict.commandIds.join(", ")}`,
    `bindings.${conflict.binding}`,
  );
}

export function bindingHint(
  chord: KeyChord | null | undefined,
  platform: Platform = Platform.LINUX,
): string {
  return chord === null || chord === undefined
    ? ""
    : formatKeyChord(chord, platform);
}

export function primaryModifier(platform: Platform): string {
  return platform === Platform.MAC ? "meta" : "ctrl";
}

export function platformFromNavigator(userAgent: string): Platform {
  const text = userAgent.toLowerCase();
  if (
    text.includes("mac") ||
    text.includes("iphone") ||
    text.includes("ipad")
  ) {
    return parsePlatform("mac");
  }
  if (text.includes("win")) {
    return parsePlatform("windows");
  }
  return parsePlatform("linux");
}
