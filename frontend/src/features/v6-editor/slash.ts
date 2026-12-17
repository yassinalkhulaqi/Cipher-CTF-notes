/**
 * Slash-command registry for the frontend editor.
 *
 * Commands are data only: the registry ranks matches for a typed prefix and the
 * UI decides what to do with the selected command. The default catalogue
 * mirrors `src/redscribe/v6/editor/slash.py`.
 */

import { convertBlock } from "./operations";
import {
  BlockKind,
  CalloutTone,
  defaultAttributes,
  type EditorBlock,
} from "./types";

export const MAX_SLASH_RESULTS = 12;

export const FIELD_RANK: Record<string, number> = {
  id: 5,
  title: 4,
  alias: 3,
  keyword: 2,
};

export interface SlashCommand {
  id: string;
  title: string;
  category: string;
  blockKind: BlockKind;
  description: string;
  keywords: string[];
  aliases: string[];
  priority: number;
  preset: Record<string, unknown>;
}

export interface SlashMatch {
  command: SlashCommand;
  score: number;
  field: string;
}

export class SlashError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "SlashError";
  }
}

function command(
  id: string,
  title: string,
  category: string,
  blockKind: BlockKind,
  description: string,
  options: Partial<
    Pick<SlashCommand, "keywords" | "aliases" | "priority" | "preset">
  > = {},
): SlashCommand {
  return {
    id,
    title,
    category,
    blockKind,
    description,
    keywords: options.keywords ?? [],
    aliases: options.aliases ?? [],
    priority: options.priority ?? 0,
    preset: options.preset ?? {},
  };
}

export const DEFAULT_SLASH_COMMANDS: readonly SlashCommand[] = [
  command(
    "text",
    "Text",
    "basic",
    BlockKind.PARAGRAPH,
    "Plain paragraph text",
    {
      aliases: ["p", "paragraph"],
      keywords: ["plain", "body"],
      priority: 5,
    },
  ),
  command(
    "heading-1",
    "Heading 1",
    "basic",
    BlockKind.HEADING,
    "Top-level section heading",
    {
      aliases: ["h1"],
      keywords: ["title", "section"],
      priority: 8,
      preset: { level: 1 },
    },
  ),
  command(
    "heading-2",
    "Heading 2",
    "basic",
    BlockKind.HEADING,
    "Second-level heading",
    {
      aliases: ["h2"],
      keywords: ["subtitle", "section"],
      priority: 7,
      preset: { level: 2 },
    },
  ),
  command(
    "heading-3",
    "Heading 3",
    "basic",
    BlockKind.HEADING,
    "Third-level heading",
    {
      aliases: ["h3"],
      keywords: ["section"],
      priority: 6,
      preset: { level: 3 },
    },
  ),
  command(
    "bullet-list",
    "Bullet list",
    "lists",
    BlockKind.LIST_ITEM,
    "Unordered list item",
    {
      aliases: ["ul", "bullet"],
      keywords: ["list", "item"],
      priority: 5,
      preset: { ordered: false },
    },
  ),
  command(
    "numbered-list",
    "Numbered list",
    "lists",
    BlockKind.LIST_ITEM,
    "Ordered list item",
    {
      aliases: ["ol", "number"],
      keywords: ["list", "item"],
      priority: 5,
      preset: { ordered: true },
    },
  ),
  command(
    "checklist",
    "Checklist",
    "lists",
    BlockKind.LIST_ITEM,
    "Task list item with a checkbox",
    {
      aliases: ["todo", "task"],
      keywords: ["check", "done"],
      priority: 4,
      preset: { checked: false },
    },
  ),
  command("quote", "Quote", "basic", BlockKind.QUOTE, "Block quote", {
    aliases: ["blockquote"],
    keywords: ["cite", "excerpt"],
    priority: 4,
  }),
  command(
    "callout-note",
    "Callout: note",
    "callouts",
    BlockKind.CALLOUT,
    "Neutral note callout",
    {
      aliases: ["note"],
      keywords: ["info", "callout"],
      priority: 3,
      preset: { tone: CalloutTone.NOTE },
    },
  ),
  command(
    "callout-tip",
    "Callout: tip",
    "callouts",
    BlockKind.CALLOUT,
    "Helpful tip callout",
    {
      aliases: ["tip"],
      keywords: ["hint", "callout"],
      priority: 3,
      preset: { tone: CalloutTone.TIP },
    },
  ),
  command(
    "callout-warning",
    "Callout: warning",
    "callouts",
    BlockKind.CALLOUT,
    "Warning callout",
    {
      aliases: ["warning", "warn"],
      keywords: ["caution", "callout"],
      priority: 3,
      preset: { tone: CalloutTone.WARNING },
    },
  ),
  command("code", "Code block", "basic", BlockKind.CODE, "Fenced code block", {
    aliases: ["pre", "fence"],
    keywords: ["snippet", "mono"],
    priority: 6,
  }),
  command(
    "table",
    "Table",
    "advanced",
    BlockKind.TABLE,
    "Pipe table with a header row",
    {
      aliases: ["grid"],
      keywords: ["rows", "columns"],
      priority: 4,
    },
  ),
  command("divider", "Divider", "basic", BlockKind.DIVIDER, "Horizontal rule", {
    aliases: ["hr", "rule"],
    keywords: ["separator", "break"],
    priority: 2,
  }),
];

export function normalizePrefix(prefix: string): string {
  if (typeof prefix !== "string") {
    throw new SlashError("Slash prefix must be a string");
  }
  const text = prefix.trim().replace(/^\//, "");
  return text.toLowerCase().split(/\s+/).filter(Boolean).join(" ");
}

export function scoreTerm(term: string, query: string): number {
  if (!query) return 0;
  const lowered = term.toLowerCase();
  if (lowered === query) return 100;
  if (lowered.startsWith(query)) return 60 + Math.min(query.length, 20);
  if (lowered.includes(query)) return 20;
  return 0;
}

export function matchCommand(
  command: SlashCommand,
  query: string,
): SlashMatch | null {
  if (!query) {
    return { command, score: command.priority, field: "all" };
  }
  const groups: [string, readonly string[]][] = [
    ["id", [command.id]],
    ["title", [command.title]],
    ["alias", command.aliases],
    ["keyword", command.keywords],
  ];
  let best: SlashMatch | null = null;
  for (const [field, terms] of groups) {
    for (const term of terms) {
      const score = scoreTerm(term, query);
      if (score === 0) continue;
      const total = score + command.priority;
      if (best === null || total > best.score) {
        best = { command, score: total, field };
      }
    }
  }
  return best;
}

export class SlashRegistry {
  private readonly commands = new Map<string, SlashCommand>();

  constructor(commands: readonly SlashCommand[] = DEFAULT_SLASH_COMMANDS) {
    for (const entry of commands) this.register(entry, false);
  }

  get size(): number {
    return this.commands.size;
  }

  register(command: SlashCommand, replace = true): SlashCommand {
    if (!replace && this.commands.has(command.id)) {
      throw new SlashError(`Duplicate slash command: ${command.id}`);
    }
    this.commands.set(command.id, command);
    return command;
  }

  unregister(commandId: string): boolean {
    return this.commands.delete(commandId);
  }

  get(commandId: string): SlashCommand | undefined {
    return this.commands.get(commandId);
  }

  all(): SlashCommand[] {
    return [...this.commands.values()].sort((left, right) => {
      if (left.category !== right.category)
        return left.category < right.category ? -1 : 1;
      if (left.priority !== right.priority)
        return right.priority - left.priority;
      return left.id < right.id ? -1 : left.id > right.id ? 1 : 0;
    });
  }

  categories(): string[] {
    return [...new Set(this.all().map((entry) => entry.category))].sort();
  }

  byCategory(category: string): SlashCommand[] {
    const normalized = category.trim().toLowerCase();
    return this.all().filter(
      (entry) => entry.category.toLowerCase() === normalized,
    );
  }

  forKind(kind: BlockKind): SlashCommand[] {
    return this.all().filter((entry) => entry.blockKind === kind);
  }

  search(
    prefix: string,
    options: { category?: string; limit?: number } = {},
  ): SlashMatch[] {
    const limit = options.limit ?? MAX_SLASH_RESULTS;
    if (!Number.isInteger(limit) || limit < 1) {
      throw new SlashError("limit must be a positive integer");
    }
    const query = normalizePrefix(prefix);
    const category = options.category?.trim().toLowerCase();
    const matches: SlashMatch[] = [];
    for (const entry of this.commands.values()) {
      if (category !== undefined && entry.category.toLowerCase() !== category) {
        continue;
      }
      const match = matchCommand(entry, query);
      if (match !== null) matches.push(match);
    }
    matches.sort((left, right) => {
      if (left.score !== right.score) return right.score - left.score;
      if (left.command.category !== right.command.category) {
        return left.command.category < right.command.category ? -1 : 1;
      }
      return left.command.id < right.command.id ? -1 : 1;
    });
    return matches.slice(0, limit);
  }

  best(prefix: string): SlashCommand | undefined {
    return this.search(prefix, { limit: 1 })[0]?.command;
  }
}

export function commandAttributes(
  command: SlashCommand,
): Record<string, unknown> {
  return { ...defaultAttributes(command.blockKind), ...command.preset };
}

export function applySlashCommand(
  block: EditorBlock,
  command: SlashCommand,
): EditorBlock {
  return convertBlock(block, command.blockKind, commandAttributes(command));
}
