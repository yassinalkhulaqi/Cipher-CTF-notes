/**
 * Demo command catalogue shared by the palette, shortcut map and history
 * views. It mirrors the Python `DEFAULT_COMMANDS` fixture so both halves of
 * the command center describe the same product surface.
 */

import { parseKeyChord } from "./keybindings";
import {
  HandlerKind,
  makeArgument,
  type CommandDefinition,
  type MacroDefinition,
} from "./types";

export const DEFAULT_COMMANDS: readonly CommandDefinition[] = [
  {
    id: "palette.open",
    title: "Open command palette",
    category: "Navigation",
    keywords: ["command", "search", "launcher"],
    bindings: [parseKeyChord("Mod+K")],
    when: "",
    enabled: true,
    handler: { kind: HandlerKind.ROUTE, target: "palette.open", payload: {} },
    arguments: [],
    description: "Show every available command with fuzzy search.",
    hidden: false,
    priority: 10,
  },
  {
    id: "note.create",
    title: "Create note",
    category: "Notes",
    keywords: ["new", "note", "write"],
    bindings: [parseKeyChord("Mod+N")],
    when: "",
    enabled: true,
    handler: { kind: HandlerKind.ROUTE, target: "note.create", payload: {} },
    arguments: [
      makeArgument("title", { required: true, description: "Note title" }),
    ],
    description: "Create a new note in the active engagement.",
    hidden: false,
    priority: 8,
  },
  {
    id: "note.search",
    title: "Search notes",
    category: "Notes",
    keywords: ["find", "query", "filter"],
    bindings: [parseKeyChord("Mod+Shift+F")],
    when: "",
    enabled: true,
    handler: { kind: HandlerKind.ROUTE, target: "note.search", payload: {} },
    arguments: [
      makeArgument("query", { required: true, description: "Search query" }),
    ],
    description: "Fuzzy search across note titles and bodies.",
    hidden: false,
    priority: 7,
  },
  {
    id: "finding.create",
    title: "Create finding",
    category: "Findings",
    keywords: ["bug", "vulnerability", "issue"],
    bindings: [],
    when: "engagement.active",
    enabled: true,
    handler: { kind: HandlerKind.ROUTE, target: "finding.create", payload: {} },
    arguments: [
      makeArgument("title", { required: true, description: "Finding title" }),
    ],
    description: "Record a new finding for the active engagement.",
    hidden: false,
    priority: 6,
  },
  {
    id: "editor.toggle_focus",
    title: "Toggle focus mode",
    category: "Editor",
    keywords: ["zen", "distraction", "focus"],
    bindings: [parseKeyChord("Mod+Shift+E")],
    when: "",
    enabled: true,
    handler: {
      kind: HandlerKind.SERVICE,
      target: "editor.toggle_focus",
      payload: {},
    },
    arguments: [],
    description: "Hide chrome and focus the editor surface.",
    hidden: false,
    priority: 0,
  },
  {
    id: "vault.lock",
    title: "Lock vault",
    category: "Security",
    keywords: ["lock", "secure", "session"],
    bindings: [parseKeyChord("Mod+Shift+L")],
    when: "",
    enabled: true,
    handler: { kind: HandlerKind.SERVICE, target: "vault.lock", payload: {} },
    arguments: [],
    description: "Lock the vault and clear sensitive state.",
    hidden: false,
    priority: 4,
  },
  {
    id: "help.shortcuts",
    title: "Show shortcut map",
    category: "Help",
    keywords: ["keys", "keyboard", "cheatsheet"],
    bindings: [parseKeyChord("Mod+/")],
    when: "",
    enabled: true,
    handler: { kind: HandlerKind.ROUTE, target: "help.shortcuts", payload: {} },
    arguments: [],
    description: "Open the grouped shortcut reference.",
    hidden: false,
    priority: 0,
  },
];

export const DEFAULT_MACROS: readonly MacroDefinition[] = [
  {
    name: "triage",
    title: "Triage finding",
    description: "Create a finding, search similar notes and focus the editor.",
    inputs: ["title"],
    steps: [
      {
        commandId: "finding.create",
        arguments: { title: "$input.title" },
        label: "Create finding",
      },
      {
        commandId: "note.search",
        arguments: { query: "$input.title" },
        label: "Search related notes",
      },
      {
        commandId: "editor.toggle_focus",
        arguments: {},
        label: "Focus editor",
      },
    ],
  },
];

export function commandById(
  commands: readonly CommandDefinition[],
  id: string,
): CommandDefinition | null {
  return commands.find((command) => command.id === id) ?? null;
}

export function macroByName(
  macros: readonly MacroDefinition[],
  name: string,
): MacroDefinition | null {
  return macros.find((macro) => macro.name === name) ?? null;
}
