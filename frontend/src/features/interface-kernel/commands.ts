/** Command catalogue, keybinding parser, and palette ranking. */

import type {
  Capability,
  CommandContext,
  CommandSpec,
  KeyBinding,
  ScoredCommand,
} from "./types";

const MODIFIER_ORDER: KeyBinding["modifiers"] = [
  "Ctrl",
  "Cmd",
  "Alt",
  "Shift",
  "Super",
];

const MODIFIER_ALIASES: Record<string, KeyBinding["modifiers"][number]> = {
  ctrl: "Ctrl",
  control: "Ctrl",
  cmd: "Cmd",
  meta: "Cmd",
  command: "Cmd",
  alt: "Alt",
  option: "Alt",
  shift: "Shift",
  super: "Super",
};

const ALLOWED_KEYS = new Set([
  ..."abcdefghijklmnopqrstuvwxyz0123456789".split(""),
  "escape",
  "enter",
  "space",
  "tab",
  "backspace",
  "delete",
  "home",
  "end",
  "pageup",
  "pagedown",
  "arrowup",
  "arrowdown",
  "arrowleft",
  "arrowright",
  "slash",
  "question",
  "plus",
  "minus",
  "equal",
  "comma",
  "period",
  ...Array.from({ length: 12 }, (_, index) => `f${index + 1}`),
]);

function spec(
  id: string,
  title: string,
  category: string,
  summary: string,
  binding: string,
  keywords: string[],
  options: Partial<
    Pick<CommandSpec, "requires" | "icon" | "priority" | "danger">
  > = {},
): CommandSpec {
  return {
    id,
    title,
    category,
    summary,
    binding: parseBinding(binding),
    keywords,
    requires: options.requires ?? [],
    icon: options.icon ?? "circle",
    priority: options.priority ?? 0,
    hidden: false,
    danger: options.danger ?? false,
  };
}

export const BUILTIN_COMMANDS: CommandSpec[] = [
  spec(
    "file.new",
    "New note",
    "File",
    "Create a blank note",
    "Ctrl+N",
    ["create", "blank"],
    {
      icon: "plus",
      priority: 20,
    },
  ),
  spec(
    "file.open",
    "Open note",
    "File",
    "Open a note by title",
    "Ctrl+O",
    ["find", "load"],
    {
      icon: "folder",
    },
  ),
  spec(
    "file.save",
    "Save note",
    "File",
    "Persist the active note",
    "Ctrl+S",
    ["write"],
    {
      requires: ["edit"],
      icon: "save",
      priority: 30,
    },
  ),
  spec(
    "file.export",
    "Export workspace",
    "File",
    "Export as portable JSON",
    "Ctrl+Shift+E",
    ["backup"],
    {
      requires: ["export"],
      icon: "download",
    },
  ),
  spec(
    "edit.undo",
    "Undo",
    "Edit",
    "Reverse the last edit",
    "Ctrl+Z",
    ["revert"],
    {
      requires: ["edit"],
      icon: "undo",
    },
  ),
  spec(
    "edit.redo",
    "Redo",
    "Edit",
    "Reapply the last undone edit",
    "Ctrl+Shift+Z",
    ["repeat"],
    {
      requires: ["edit"],
      icon: "redo",
    },
  ),
  spec(
    "edit.find",
    "Find in note",
    "Edit",
    "Search inside the active note",
    "Ctrl+F",
    ["locate"],
    {
      icon: "search",
    },
  ),
  spec(
    "view.command-palette",
    "Command palette",
    "View",
    "Open the universal command surface",
    "Ctrl+Shift+P",
    ["commands", "actions"],
    {
      icon: "terminal",
      priority: 40,
    },
  ),
  spec(
    "view.focus-mode",
    "Toggle focus mode",
    "View",
    "Hide peripheral chrome",
    "Ctrl+Shift+F",
    ["zen"],
    {
      icon: "focus",
    },
  ),
  spec(
    "view.sidebar",
    "Toggle sidebar",
    "View",
    "Show or hide the rail",
    "Ctrl+B",
    ["panel"],
    {
      icon: "panel-left",
    },
  ),
  spec(
    "view.inspector",
    "Toggle inspector",
    "View",
    "Show or hide details",
    "Ctrl+I",
    ["metadata"],
    {
      icon: "panel-right",
    },
  ),
  spec(
    "search.global",
    "Search everything",
    "Search",
    "Full-text search across the vault",
    "Ctrl+Shift+G",
    ["query"],
    {
      requires: ["search"],
      icon: "search",
      priority: 10,
    },
  ),
  spec(
    "search.filters",
    "Edit filters",
    "Search",
    "Add facets to the current search",
    "Ctrl+Shift+D",
    ["facet"],
    {
      requires: ["search"],
      icon: "filter",
    },
  ),
  spec(
    "theme.next",
    "Cycle theme",
    "Appearance",
    "Switch to the next palette",
    "Ctrl+Shift+T",
    ["color", "dark"],
    {
      icon: "palette",
    },
  ),
  spec(
    "theme.density",
    "Cycle density",
    "Appearance",
    "Change row height and spacing",
    "Ctrl+Shift+W",
    ["compact"],
    {
      icon: "rows",
    },
  ),
  spec(
    "a11y.reduced-motion",
    "Reduce motion",
    "Appearance",
    "Limit animation to opacity",
    "Ctrl+Shift+M",
    ["animation"],
    {
      icon: "motion",
    },
  ),
  spec(
    "vault.lock",
    "Lock vault",
    "Security",
    "Lock all sensitive content",
    "Ctrl+Shift+L",
    ["privacy"],
    {
      requires: ["vault"],
      icon: "lock",
      danger: true,
    },
  ),
  spec(
    "automation.run",
    "Run playbook",
    "Automation",
    "Execute the selected playbook",
    "Ctrl+Shift+R",
    ["dag"],
    {
      requires: ["automation"],
      icon: "play",
      danger: true,
    },
  ),
  spec(
    "graph.recenter",
    "Recenter graph",
    "Graph",
    "Fit the graph to the viewport",
    "Ctrl+0",
    ["fit"],
    {
      requires: ["graph"],
      icon: "network",
    },
  ),
  spec(
    "settings.open",
    "Open settings",
    "Settings",
    "Edit interface preferences",
    "Ctrl+Comma",
    ["preferences"],
    {
      requires: ["settings"],
      icon: "settings",
    },
  ),
];

export function parseBinding(text: string): KeyBinding {
  const parts = text
    .split("+")
    .map((part) => part.trim())
    .filter(Boolean);
  const key = parts.pop();
  if (!key || !ALLOWED_KEYS.has(key.toLowerCase())) {
    throw new Error(`Unsupported key in binding: ${text}`);
  }
  const modifiers = new Set<KeyBinding["modifiers"][number]>();
  for (const part of parts) {
    const modifier = MODIFIER_ALIASES[part.toLowerCase()];
    if (!modifier) throw new Error(`Unsupported modifier in binding: ${part}`);
    if (modifiers.has(modifier))
      throw new Error(`Duplicate modifier in binding: ${text}`);
    modifiers.add(modifier);
  }
  return {
    modifiers: MODIFIER_ORDER.filter((item) => modifiers.has(item)),
    key: key.toLowerCase(),
  };
}

export function formatBinding(
  binding: KeyBinding | undefined,
  platform: "mac" | "desktop" = "desktop",
): string {
  if (!binding) return "";
  const glyphs: Record<KeyBinding["modifiers"][number], string> = {
    Ctrl: platform === "mac" ? "⌃" : "Ctrl",
    Cmd: platform === "mac" ? "⌘" : "Meta",
    Alt: platform === "mac" ? "⌥" : "Alt",
    Shift: platform === "mac" ? "⇧" : "Shift",
    Super: "◆",
  };
  const pieces = [
    ...binding.modifiers.map((modifier) => glyphs[modifier]),
    binding.key.toUpperCase(),
  ];
  return pieces.join(platform === "mac" ? "" : "+");
}

export function bindingsMatch(left: KeyBinding, right: KeyBinding): boolean {
  return (
    left.key === right.key &&
    left.modifiers.join(",") === right.modifiers.join(",")
  );
}

export function searchText(command: CommandSpec): string {
  return [
    command.title,
    command.category,
    command.summary,
    command.id,
    ...command.keywords,
  ]
    .join(" ")
    .toLowerCase();
}

export function fuzzyScore(
  query: string,
  text: string,
): { score: number; matched: string[] } {
  const needle = query.trim().toLowerCase();
  const haystack = text.trim().toLowerCase();
  if (!needle) return { score: 1, matched: [] };
  if (needle === haystack) return { score: 100, matched: [haystack] };
  if (haystack.startsWith(needle))
    return { score: 80, matched: [haystack.slice(0, needle.length)] };
  const words = haystack.replace(/\./g, " ").split(/\s+/).filter(Boolean);
  const prefixes = words.filter((word) => word.startsWith(needle));
  if (prefixes.length) return { score: 60, matched: prefixes };
  if (haystack.includes(needle)) return { score: 40, matched: [needle] };
  let position = 0;
  const ordered: string[] = [];
  for (const char of needle) {
    const found = haystack.indexOf(char, position);
    if (found < 0) return { score: 0, matched: [] };
    ordered.push(char);
    position = found + 1;
  }
  return { score: 10, matched: ordered };
}

export function allowedFor(
  command: CommandSpec,
  context: CommandContext,
): boolean {
  return command.requires.every((capability) =>
    context.capabilities.includes(capability),
  );
}

export function rankCommands(
  query: string,
  context: CommandContext,
  catalogue: CommandSpec[] = BUILTIN_COMMANDS,
  limit = 12,
): ScoredCommand[] {
  if (limit < 1) return [];
  const rows: ScoredCommand[] = [];
  for (const command of catalogue) {
    if (command.hidden || !allowedFor(command, context)) continue;
    const match = fuzzyScore(query, searchText(command));
    if (query.trim() && match.score === 0) continue;
    const titleBoost = fuzzyScore(query, command.title).score >= 60 ? 1 : 0;
    rows.push({
      spec: command,
      score: match.score + (query.trim() ? titleBoost : 0),
      matched: match.matched,
    });
  }
  rows.sort(
    (left, right) =>
      right.score - left.score ||
      right.spec.priority - left.spec.priority ||
      left.spec.id.localeCompare(right.spec.id),
  );
  return rows.slice(0, limit);
}

export function bindingLookup(
  binding: KeyBinding,
  context: CommandContext,
  catalogue: CommandSpec[] = BUILTIN_COMMANDS,
): CommandSpec | undefined {
  return catalogue
    .filter(
      (command) =>
        !command.hidden &&
        command.binding !== undefined &&
        bindingsMatch(command.binding, binding) &&
        allowedFor(command, context),
    )
    .sort((left, right) => right.priority - left.priority)[0];
}

export function groupCommands(
  commands: CommandSpec[],
): Map<string, CommandSpec[]> {
  const groups = new Map<string, CommandSpec[]>();
  for (const command of commands) {
    const category = command.category;
    const rows = groups.get(category) ?? [];
    rows.push(command);
    groups.set(category, rows);
  }
  return new Map(
    [...groups.entries()].sort((left, right) =>
      left[0].localeCompare(right[0]),
    ),
  );
}

export function allCapabilities(): Capability[] {
  return [
    "search",
    "edit",
    "export",
    "vault",
    "automation",
    "graph",
    "settings",
  ];
}

export function isDangerous(command: CommandSpec): boolean {
  return command.danger;
}

export function commandLabel(command: CommandSpec): string {
  return `${command.category} / ${command.title}`;
}
