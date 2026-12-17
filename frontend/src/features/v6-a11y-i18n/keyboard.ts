/**
 * Keyboard chord parsing, shortcut registry and conflict detection.
 *
 * Chords are normalized into `{ modifiers, key }`, so `Shift+Ctrl+K` and
 * `ctrl+shift+k` are the same binding. Conflicts are reported in three
 * classes: `duplicate` (same scope, error), `shadowed` (local over global,
 * warning) and `reserved` (browser/OS chord, warning).
 */

import {
  ConflictKind,
  IssueSeverity,
  Modifier,
  type KeyChord,
  type KeyboardConflict,
  type ShortcutSpec,
} from "./types";

export const MODIFIER_ORDER: readonly Modifier[] = [
  Modifier.CTRL,
  Modifier.ALT,
  Modifier.SHIFT,
  Modifier.META,
];

const MODIFIER_ALIASES: Readonly<Record<string, Modifier>> = {
  ctrl: Modifier.CTRL,
  control: Modifier.CTRL,
  ctl: Modifier.CTRL,
  alt: Modifier.ALT,
  opt: Modifier.ALT,
  option: Modifier.ALT,
  shift: Modifier.SHIFT,
  meta: Modifier.META,
  cmd: Modifier.META,
  command: Modifier.META,
  super: Modifier.META,
  win: Modifier.META,
  windows: Modifier.META,
};

const KEY_ALIASES: Readonly<Record<string, string>> = {
  " ": "space",
  spacebar: "space",
  esc: "escape",
  del: "delete",
  ins: "insert",
  return: "enter",
  up: "arrowup",
  down: "arrowdown",
  left: "arrowleft",
  right: "arrowright",
  pgup: "pageup",
  pgdn: "pagedown",
};

const KEY_LABELS: Readonly<Record<string, string>> = {
  arrowup: "Up",
  arrowdown: "Down",
  arrowleft: "Left",
  arrowright: "Right",
  backspace: "Backspace",
  delete: "Delete",
  enter: "Enter",
  escape: "Esc",
  home: "Home",
  end: "End",
  insert: "Insert",
  pageup: "Page Up",
  pagedown: "Page Down",
  space: "Space",
  tab: "Tab",
};

const MODIFIER_LABELS: Readonly<Record<Modifier, string>> = {
  [Modifier.CTRL]: "Ctrl",
  [Modifier.ALT]: "Alt",
  [Modifier.SHIFT]: "Shift",
  [Modifier.META]: "Meta",
};

const MAC_MODIFIER_SYMBOLS: Readonly<Record<Modifier, string>> = {
  [Modifier.CTRL]: "⌃",
  [Modifier.ALT]: "⌥",
  [Modifier.SHIFT]: "⇧",
  [Modifier.META]: "⌘",
};

export const RESERVED_CHORDS: readonly string[] = [
  "alt+f4",
  "ctrl+n",
  "ctrl+r",
  "ctrl+t",
  "ctrl+w",
  "ctrl+shift+w",
  "f5",
  "meta+n",
  "meta+q",
  "meta+r",
  "meta+t",
  "meta+w",
];

export class KeyboardError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "KeyboardError";
  }
}

export function isModifier(token: string): boolean {
  return token.trim().toLowerCase() in MODIFIER_ALIASES;
}

export function normalizeKey(raw: string): string {
  const token = raw.trim().toLowerCase();
  if (token.length === 0) throw new KeyboardError("Key cannot be blank");
  return KEY_ALIASES[token] ?? token;
}

export function parseChord(value: string | KeyChord): KeyChord {
  if (typeof value !== "string") return value;
  if (value.trim().length === 0) {
    throw new KeyboardError(`Invalid chord: ${value}`);
  }
  const parts = value
    .split("+")
    .map((part) => part.trim())
    .filter((part) => part.length > 0);
  if (parts.length === 0) throw new KeyboardError(`Invalid chord: ${value}`);
  const modifiers = new Set<Modifier>();
  let key = "";
  for (const token of parts) {
    const normalized = token.toLowerCase();
    const modifier = MODIFIER_ALIASES[normalized];
    if (modifier !== undefined) {
      modifiers.add(modifier);
    } else if (key !== "") {
      throw new KeyboardError(`Chord has more than one key: ${value}`);
    } else {
      key = normalizeKey(token);
    }
  }
  if (key === "") throw new KeyboardError(`Chord has no key: ${value}`);
  return {
    modifiers: MODIFIER_ORDER.filter((item) => modifiers.has(item)),
    key,
  };
}

export function chordFromPayload(value: unknown): KeyChord {
  if (typeof value === "string") return parseChord(value);
  if (value !== null && typeof value === "object") {
    const record = value as Record<string, unknown>;
    const modifiers = Array.isArray(record.modifiers) ? record.modifiers : [];
    return parseChord(
      [...modifiers.map((item) => String(item)), String(record.key ?? "")].join(
        "+",
      ),
    );
  }
  throw new KeyboardError(`Invalid chord payload: ${String(value)}`);
}

export function keyLabel(key: string): string {
  const normalized = normalizeKey(key);
  if (normalized in KEY_LABELS) return KEY_LABELS[normalized];
  if (normalized.length === 1) return normalized.toUpperCase();
  return normalized[0].toUpperCase() + normalized.slice(1);
}

export function formatChord(chord: KeyChord, platform = "generic"): string {
  if (platform.toLowerCase() === "mac") {
    const symbols = MODIFIER_ORDER.filter((modifier) =>
      chord.modifiers.includes(modifier),
    )
      .map((modifier) => MAC_MODIFIER_SYMBOLS[modifier])
      .join("");
    return `${symbols}${keyLabel(chord.key)}`;
  }
  const labels = MODIFIER_ORDER.filter((modifier) =>
    chord.modifiers.includes(modifier),
  ).map((modifier) => MODIFIER_LABELS[modifier]);
  return [...labels, keyLabel(chord.key)].join("+");
}

export function chordId(chord: KeyChord): string {
  return `${MODIFIER_ORDER.filter((modifier) =>
    chord.modifiers.includes(modifier),
  ).join("+")}${chord.modifiers.length > 0 ? "+" : ""}${chord.key}`;
}

export function chordsEqual(left: KeyChord, right: KeyChord): boolean {
  return (
    left.key === right.key &&
    left.modifiers.length === right.modifiers.length &&
    left.modifiers.every((modifier) => right.modifiers.includes(modifier))
  );
}

export function detectConflicts(
  shortcuts: readonly ShortcutSpec[],
  reserved: readonly string[] = RESERVED_CHORDS,
): readonly KeyboardConflict[] {
  const reservedIds = new Set(
    reserved.map((item) => item.trim().toLowerCase()),
  );
  const grouped = new Map<string, ShortcutSpec[]>();
  for (const shortcut of shortcuts) {
    const id = chordId(shortcut.chord);
    const group = grouped.get(id) ?? [];
    group.push(shortcut);
    grouped.set(id, group);
  }
  const conflicts: KeyboardConflict[] = [];
  for (const canonical of [...grouped.keys()].sort()) {
    const group = [...(grouped.get(canonical) ?? [])].sort((left, right) =>
      left.id.localeCompare(right.id),
    );
    if (group.length === 0) continue;
    const chord = group[0].chord;
    const scopes = [...new Set(group.map((entry) => entry.scope))].sort();
    const ids = group.map((entry) => entry.id);
    const label = formatChord(chord);
    if (group.length > 1 && scopes.length === 1) {
      conflicts.push({
        chord,
        shortcutIds: ids,
        kind: ConflictKind.DUPLICATE,
        severity: IssueSeverity.ERROR,
        hint:
          `${label} is bound ${group.length} times in scope '${scopes[0]}'; ` +
          "keep one shortcut or move one to another scope.",
      });
    } else if (scopes.length > 1) {
      conflicts.push({
        chord,
        shortcutIds: ids,
        kind: ConflictKind.SHADOWED,
        severity: IssueSeverity.WARNING,
        hint:
          `${label} is bound in several scopes (${scopes.join(", ")}); ` +
          "the most specific scope wins while a dialog is open.",
      });
    }
    if (reservedIds.has(canonical)) {
      conflicts.push({
        chord,
        shortcutIds: ids,
        kind: ConflictKind.RESERVED,
        severity: IssueSeverity.WARNING,
        hint: `${label} is reserved by the browser or operating system.`,
      });
    }
  }
  return conflicts;
}

export const DEFAULT_SHORTCUTS: readonly ShortcutSpec[] = [
  {
    id: "command.palette",
    title: "Open command palette",
    chord: parseChord("ctrl+k"),
    scope: "global",
    description: "Search and run any registered command.",
    allowInEditable: false,
  },
  {
    id: "search.global",
    title: "Search the vault",
    chord: parseChord("ctrl+shift+f"),
    scope: "global",
    description: "Focus the global search field.",
    allowInEditable: false,
  },
  {
    id: "sidebar.toggle",
    title: "Toggle sidebar",
    chord: parseChord("ctrl+b"),
    scope: "global",
    description: "Show or hide the navigator dock.",
    allowInEditable: false,
  },
  {
    id: "help.shortcuts",
    title: "Show shortcuts",
    chord: parseChord("?"),
    scope: "global",
    description: "Open the keyboard shortcut reference.",
    allowInEditable: false,
  },
  {
    id: "locale.next",
    title: "Next locale",
    chord: parseChord("ctrl+alt+l"),
    scope: "global",
    description: "Cycle through the available locales.",
    allowInEditable: false,
  },
  {
    id: "reading.cycle",
    title: "Cycle reading mode",
    chord: parseChord("ctrl+alt+r"),
    scope: "global",
    description: "Switch between reading modes.",
    allowInEditable: false,
  },
  {
    id: "editor.save",
    title: "Save document",
    chord: parseChord("ctrl+s"),
    scope: "editor",
    description: "Persist the active document.",
    allowInEditable: true,
  },
  {
    id: "history.undo",
    title: "Undo",
    chord: parseChord("ctrl+z"),
    scope: "editor",
    description: "Undo the last edit.",
    allowInEditable: true,
  },
  {
    id: "history.redo",
    title: "Redo",
    chord: parseChord("ctrl+shift+z"),
    scope: "editor",
    description: "Redo the last undone edit.",
    allowInEditable: true,
  },
  {
    id: "dialog.close",
    title: "Close dialog",
    chord: parseChord("escape"),
    scope: "dialog",
    description: "Dismiss the focused dialog or menu.",
    allowInEditable: false,
  },
];

export function registerShortcut(
  shortcuts: readonly ShortcutSpec[],
  spec: ShortcutSpec,
): readonly ShortcutSpec[] {
  const byId = new Map(shortcuts.map((entry) => [entry.id, entry]));
  byId.set(spec.id, spec);
  return [...byId.values()].sort((left, right) =>
    left.id.localeCompare(right.id),
  );
}

export function unregisterShortcut(
  shortcuts: readonly ShortcutSpec[],
  id: string,
): readonly ShortcutSpec[] {
  return shortcuts.filter((entry) => entry.id !== id);
}

export function shortcutById(
  shortcuts: readonly ShortcutSpec[],
  id: string,
): ShortcutSpec | null {
  return shortcuts.find((entry) => entry.id === id) ?? null;
}

export function shortcutsByScope(
  shortcuts: readonly ShortcutSpec[],
  scope: string,
): readonly ShortcutSpec[] {
  return shortcuts.filter((entry) => entry.scope === scope);
}

export function shortcutScopes(
  shortcuts: readonly ShortcutSpec[],
): readonly string[] {
  return [...new Set(shortcuts.map((entry) => entry.scope))].sort();
}

export function matchesChord(
  shortcuts: readonly ShortcutSpec[],
  chord: KeyChord | string,
  scope?: string,
): readonly ShortcutSpec[] {
  const wanted = parseChord(chord);
  return shortcuts
    .filter(
      (entry) =>
        chordsEqual(entry.chord, wanted) &&
        (scope === undefined || entry.scope === scope),
    )
    .sort((left, right) => {
      const leftGlobal = left.scope === "global" ? 1 : 0;
      const rightGlobal = right.scope === "global" ? 1 : 0;
      return leftGlobal === rightGlobal
        ? left.id.localeCompare(right.id)
        : leftGlobal - rightGlobal;
    });
}

export function hasBlockingConflict(
  conflicts: readonly KeyboardConflict[],
): boolean {
  return conflicts.some(
    (conflict) => conflict.severity === IssueSeverity.ERROR,
  );
}

export function shortcutRows(
  shortcuts: readonly ShortcutSpec[],
): readonly (readonly [string, string, string, string])[] {
  return [...shortcuts]
    .sort((left, right) => left.id.localeCompare(right.id))
    .map(
      (entry) =>
        [entry.id, formatChord(entry.chord), entry.title, entry.scope] as const,
    );
}
