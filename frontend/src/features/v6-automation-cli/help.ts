/**
 * Help rendering generated from command specifications.
 *
 * Pages are structured values that the browser can render directly and the
 * tests can assert against; the plain-text renderer mirrors the Python help
 * output for terminals.
 */

import {
  FlagType,
  type CommandSpec,
  type FlagSpec,
  type HelpPage,
  type HelpSection,
  type PositionalSpec,
} from "./types";

export const MAX_HELP_WIDTH = 120;
export const INDENT = "  ";

export function wrapText(text: string, width: number): readonly string[] {
  if (width < 1) throw new Error("width must be positive");
  const words = text.split(/\s+/).filter(Boolean);
  const lines: string[] = [];
  let current = "";
  for (let word of words) {
    while (word.length > width) {
      if (current) {
        lines.push(current);
        current = "";
      }
      lines.push(word.slice(0, width));
      word = word.slice(width);
    }
    const candidate = `${current} ${word}`.trim();
    if (candidate.length <= width) {
      current = candidate;
    } else {
      if (current) lines.push(current);
      current = word;
    }
  }
  if (current) lines.push(current);
  return lines;
}

export function flagDisplay(flag: FlagSpec): string {
  const forms = flag.short
    ? `-${flag.short}, --${flag.name}`
    : `--${flag.name}`;
  if (flag.type === FlagType.BOOLEAN) return forms;
  const metavar = flag.metavar
    ? flag.metavar
    : flag.type === FlagType.CHOICE
      ? flag.choices.join("|")
      : flag.type.toUpperCase();
  return `${forms} ${metavar}`;
}

export function flagDetail(flag: FlagSpec): string {
  const notes: string[] = [];
  if (flag.required) notes.push("required");
  if (flag.default !== null && flag.default !== undefined) {
    notes.push(`default: ${JSON.stringify(flag.default)}`);
  }
  if (flag.choices.length > 0)
    notes.push(`choices: ${flag.choices.join(", ")}`);
  if (flag.repeatable) notes.push("repeatable");
  return notes.length > 0 ? ` (${notes.join("; ")})` : "";
}

export function positionalDisplay(positional: PositionalSpec): string {
  if (positional.variadic) return `${positional.name.toUpperCase()}...`;
  if (positional.required) return positional.name.toUpperCase();
  return `[${positional.name.toUpperCase()}]`;
}

function alignedEntries(
  entries: readonly (readonly [string, string])[],
  width: number,
): readonly string[] {
  if (entries.length === 0) return [];
  const leftWidth = Math.min(
    Math.max(...entries.map(([left]) => left.length)),
    Math.max(8, Math.floor(width / 2)),
  );
  const lines: string[] = [];
  for (const [left, right] of entries) {
    const available = Math.max(8, width - leftWidth - 2);
    const wrapped = wrapText(right, available);
    lines.push(`${left.padEnd(leftWidth)}  ${wrapped[0] ?? ""}`.trimEnd());
    for (const continuation of wrapped.slice(1)) {
      lines.push(`${" ".repeat(leftWidth)}  ${continuation}`.trimEnd());
    }
  }
  return lines;
}

function positionalSummary(positional: PositionalSpec): string {
  const notes: string[] = [];
  if (positional.summary) notes.push(positional.summary);
  if (positional.choices.length > 0) {
    notes.push(`choices: ${positional.choices.join(", ")}`);
  }
  if (positional.default)
    notes.push(`default: ${JSON.stringify(positional.default)}`);
  if (positional.variadic) notes.push("repeatable");
  if (notes.length === 0) return "";
  const [head, ...rest] = notes;
  return rest.length > 0 ? `${head} (${rest.join("; ")})` : head;
}

export function commandHelpPage(
  spec: CommandSpec,
  prog = "redscribe",
): HelpPage {
  const sections: HelpSection[] = [];
  const arguments_: readonly (readonly [string, string])[] =
    spec.positionals.map((positional) => [
      positionalDisplay(positional),
      positionalSummary(positional),
    ]);
  if (arguments_.length > 0) {
    sections.push({
      title: "Arguments:",
      lines: alignedEntries(arguments_, 80),
    });
  }
  const options: readonly (readonly [string, string])[] = spec.flags
    .filter((flag) => !flag.hidden)
    .map((flag) => [
      flagDisplay(flag),
      `${flag.summary}${flagDetail(flag)}`.trim(),
    ]);
  if (options.length > 0) {
    sections.push({ title: "Options:", lines: alignedEntries(options, 80) });
  }
  if (spec.aliases.length > 0) {
    sections.push({ title: "Aliases:", lines: [spec.aliases.join(", ")] });
  }
  if (spec.examples.length > 0) {
    const lines: string[] = [];
    for (const example of spec.examples) {
      lines.push(`${prog} ${example.argv}`);
      if (example.summary) lines.push(`${INDENT}${example.summary}`);
    }
    sections.push({ title: "Examples:", lines });
  }
  return {
    title: `${spec.name} - ${spec.summary}`,
    usage: spec.usage || `${prog} ${spec.name}`,
    sections,
  };
}

export function renderCommandHelp(
  spec: CommandSpec,
  prog = "redscribe",
  width = 80,
): string {
  if (width < 20 || width > MAX_HELP_WIDTH) {
    throw new Error(`width must be between 20 and ${MAX_HELP_WIDTH}`);
  }
  const page = commandHelpPage(spec, prog);
  const lines = [page.title, "", `Usage: ${page.usage}`];
  for (const section of page.sections) {
    lines.push("", section.title);
    for (const line of section.lines) {
      const wrapped = wrapText(line, width - 2);
      for (const chunk of wrapped.length > 0 ? wrapped : [line]) {
        lines.push(`${INDENT}${chunk}`);
      }
    }
  }
  return lines.join("\n");
}

export function overviewHelpPage(
  specs: readonly CommandSpec[],
  prog = "redscribe",
): HelpPage {
  const grouped = new Map<string, CommandSpec[]>();
  for (const spec of specs) {
    if (spec.hidden) continue;
    const bucket = grouped.get(spec.category) ?? [];
    bucket.push(spec);
    grouped.set(spec.category, bucket);
  }
  const sections: HelpSection[] = [];
  for (const category of [...grouped.keys()].sort()) {
    const entries = [...(grouped.get(category) ?? [])].sort((a, b) =>
      a.name.localeCompare(b.name),
    );
    const nameWidth = Math.max(...entries.map((entry) => entry.name.length));
    const lines = entries.map((spec) => {
      const aliasNote =
        spec.aliases.length > 0 ? ` (aliases: ${spec.aliases.join(", ")})` : "";
      return `${spec.name.padEnd(nameWidth)}  ${spec.summary}${aliasNote}`;
    });
    sections.push({
      title: `${category[0]?.toUpperCase() ?? ""}${category.slice(1)}:`,
      lines,
    });
  }
  return {
    title: `${prog} - automation command reference`,
    usage: `${prog} <command> [arguments] [options]`,
    sections,
  };
}

export function renderOverview(
  specs: readonly CommandSpec[],
  prog = "redscribe",
): string {
  const page = overviewHelpPage(specs, prog);
  const lines = [page.title, "", `Usage: ${page.usage}`];
  for (const section of page.sections) {
    lines.push(
      "",
      section.title,
      ...section.lines.map((line) => `${INDENT}${line}`),
    );
  }
  lines.push("", `Run '${prog} help <command>' for details on one command.`);
  return lines.join("\n");
}
