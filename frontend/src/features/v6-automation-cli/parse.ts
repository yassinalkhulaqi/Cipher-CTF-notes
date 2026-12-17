/**
 * Parser that maps tokens to a validated invocation.
 *
 * Mirrors the Python parser: `--flag value`, `--flag=value`, clustered
 * boolean shorts, `--no-flag` negation and `--` to end option parsing.
 * Problems are collected as structured issues instead of throwing.
 */

import { TokenizeError, splitCommands, tokenize } from "./tokenize";
import {
  FlagType,
  TokenKind,
  type CommandSpec,
  type FlagSpec,
  type Invocation,
  type ParseResult,
  type Token,
  type ValidationIssue,
} from "./types";

export const ParseCode = {
  EMPTY: "empty_command",
  UNKNOWN_COMMAND: "unknown_command",
  UNKNOWN_FLAG: "unknown_flag",
  MISSING_FLAG_VALUE: "missing_flag_value",
  INVALID_FLAG_VALUE: "invalid_flag_value",
  INVALID_CHOICE: "invalid_choice",
  MISSING_POSITIONAL: "missing_positional",
  UNEXPECTED_POSITIONAL: "unexpected_positional",
  MISSING_REQUIRED_FLAG: "missing_required_flag",
  DUPLICATE_FLAG: "duplicate_flag",
} as const;
export type ParseCode = (typeof ParseCode)[keyof typeof ParseCode];

export function issue(
  code: string,
  message: string,
  path = "",
): ValidationIssue {
  return { code, message, path };
}

export function resolveCommand(
  specs: readonly CommandSpec[],
  name: string,
): CommandSpec | null {
  const folded = name.trim().toLowerCase();
  for (const spec of specs) {
    if (spec.name.toLowerCase() === folded) return spec;
    if (spec.aliases.some((alias) => alias.toLowerCase() === folded)) {
      return spec;
    }
  }
  return null;
}

export function looksLikeFlag(token: Token): boolean {
  return (
    token.kind === TokenKind.WORD &&
    !token.quoted &&
    token.value.startsWith("-") &&
    token.value !== "-"
  );
}

function flagPath(spec: CommandSpec, flag: FlagSpec): string {
  return `${spec.name}.flags.${flag.name}`;
}

function coerceFlag(
  spec: CommandSpec,
  flag: FlagSpec,
  raw: string,
  issues: ValidationIssue[],
): unknown | undefined {
  const fail = (message: string): undefined => {
    issues.push(
      issue(
        flag.type === FlagType.CHOICE
          ? ParseCode.INVALID_CHOICE
          : ParseCode.INVALID_FLAG_VALUE,
        message,
        flagPath(spec, flag),
      ),
    );
    return undefined;
  };
  if (flag.type === FlagType.BOOLEAN) {
    const lowered = raw.trim().toLowerCase();
    if (["true", "yes", "1", "on"].includes(lowered)) return true;
    if (["false", "no", "0", "off"].includes(lowered)) return false;
    return fail(`Flag --${flag.name} expects a boolean`);
  }
  if (flag.type === FlagType.INTEGER) {
    if (!/^[+-]?\d+$/.test(raw.trim())) {
      return fail(`Flag --${flag.name} expects an integer: ${raw}`);
    }
    return Number.parseInt(raw.trim(), 10);
  }
  if (flag.type === FlagType.CHOICE && !flag.choices.includes(raw)) {
    return fail(
      `Flag --${flag.name} must be one of: ${flag.choices.join(", ")}`,
    );
  }
  return raw;
}

export function parseTokens(
  tokens: readonly Token[],
  specs: readonly CommandSpec[],
  source = "",
): ParseResult {
  const words: Token[] = [];
  for (const token of tokens) {
    if (token.kind === TokenKind.SEPARATOR) break;
    words.push(token);
  }
  if (words.length === 0) {
    return {
      ok: false,
      invocation: null,
      issues: [issue(ParseCode.EMPTY, "Expected a command name")],
      tokens: [],
    };
  }
  const spec = resolveCommand(specs, words[0].value);
  if (spec === null) {
    return {
      ok: false,
      invocation: null,
      issues: [
        issue(
          ParseCode.UNKNOWN_COMMAND,
          `Unknown command: ${words[0].value}`,
          "command",
        ),
      ],
      tokens: words,
    };
  }
  const issues: ValidationIssue[] = [];
  const values: Record<string, unknown[]> = {};
  const order: string[] = [];
  const positionalValues: string[] = [];
  let doubleDash = false;
  let index = 1;

  const assign = (flag: FlagSpec, value: unknown): void => {
    if (values[flag.name] !== undefined && !flag.repeatable) {
      issues.push(
        issue(
          ParseCode.DUPLICATE_FLAG,
          `Flag --${flag.name} was provided more than once`,
          flagPath(spec, flag),
        ),
      );
      values[flag.name] = [value];
      return;
    }
    if (values[flag.name] === undefined) {
      order.push(flag.name);
      values[flag.name] = [];
    }
    values[flag.name].push(value);
  };

  while (index < words.length) {
    const token = words[index];
    if (!doubleDash && token.value === "--") {
      doubleDash = true;
      index += 1;
      continue;
    }
    if (!doubleDash && looksLikeFlag(token)) {
      index = token.value.startsWith("--")
        ? parseLong(spec, words, index, assign, issues)
        : parseShort(spec, words, index, assign, issues);
      continue;
    }
    positionalValues.push(token.value);
    index += 1;
  }

  for (const flag of spec.flags) {
    if (values[flag.name] === undefined && flag.default !== null) {
      values[flag.name] = [flag.default];
      order.push(flag.name);
    }
    if (flag.required && values[flag.name] === undefined) {
      issues.push(
        issue(
          ParseCode.MISSING_REQUIRED_FLAG,
          `Missing required flag --${flag.name}`,
          flagPath(spec, flag),
        ),
      );
    }
  }

  const positionals = bindPositionals(spec, positionalValues, issues);
  const flags: Record<string, unknown> = {};
  for (const name of order) {
    const collected = values[name] ?? [];
    if (collected.length === 0) continue;
    flags[name] = collected.length === 1 ? collected[0] : [...collected];
  }
  const invocation: Invocation = {
    command: spec.name,
    positionals,
    flags,
    source: source || words.map((token) => token.value).join(" "),
  };
  return {
    ok: issues.length === 0,
    invocation: issues.length === 0 ? invocation : null,
    issues,
    tokens: words,
  };
}

type Assign = (flag: FlagSpec, value: unknown) => void;

function parseLong(
  spec: CommandSpec,
  tokens: readonly Token[],
  index: number,
  assign: Assign,
  issues: ValidationIssue[],
): number {
  const body = tokens[index].value.slice(2);
  const equals = body.indexOf("=");
  const name = equals >= 0 ? body.slice(0, equals) : body;
  const inline = equals >= 0 ? body.slice(equals + 1) : "";
  const hasInline = equals >= 0;
  let flag = spec.flags.find((entry) => entry.name === name) ?? null;
  let negated = false;
  if (flag === null && name.startsWith("no-")) {
    const candidate =
      spec.flags.find((entry) => entry.name === name.slice(3)) ?? null;
    if (candidate !== null && candidate.type === FlagType.BOOLEAN) {
      flag = candidate;
      negated = true;
    }
  }
  if (flag === null) {
    issues.push(
      issue(
        ParseCode.UNKNOWN_FLAG,
        `Unknown flag: --${name}`,
        `${spec.name}.flags`,
      ),
    );
    return index + 1;
  }
  if (negated) {
    if (hasInline) {
      issues.push(
        issue(
          ParseCode.INVALID_FLAG_VALUE,
          `--no-${flag.name} does not accept a value`,
          flagPath(spec, flag),
        ),
      );
    } else {
      assign(flag, false);
    }
    return index + 1;
  }
  if (flag.type === FlagType.BOOLEAN) {
    if (hasInline) {
      const value = coerceFlag(spec, flag, inline, issues);
      if (value !== undefined) assign(flag, value);
    } else {
      assign(flag, true);
    }
    return index + 1;
  }
  if (hasInline) {
    const value = coerceFlag(spec, flag, inline, issues);
    if (value !== undefined) assign(flag, value);
    return index + 1;
  }
  if (index + 1 >= tokens.length || looksLikeFlag(tokens[index + 1])) {
    issues.push(
      issue(
        ParseCode.MISSING_FLAG_VALUE,
        `Flag --${flag.name} expects a value`,
        flagPath(spec, flag),
      ),
    );
    return index + 1;
  }
  const value = coerceFlag(spec, flag, tokens[index + 1].value, issues);
  if (value !== undefined) assign(flag, value);
  return index + 2;
}

function parseShort(
  spec: CommandSpec,
  tokens: readonly Token[],
  index: number,
  assign: Assign,
  issues: ValidationIssue[],
): number {
  const body = tokens[index].value.slice(1);
  let cursor = 0;
  const nextIndex = index + 1;
  while (cursor < body.length) {
    const short = body[cursor];
    const flag = spec.flags.find((entry) => entry.short === short) ?? null;
    if (flag === null) {
      issues.push(
        issue(
          ParseCode.UNKNOWN_FLAG,
          `Unknown flag: -${short}`,
          `${spec.name}.flags`,
        ),
      );
      cursor += 1;
      continue;
    }
    const remainder = body.slice(cursor + 1);
    if (flag.type === FlagType.BOOLEAN) {
      if (remainder.startsWith("=")) {
        const value = coerceFlag(spec, flag, remainder.slice(1), issues);
        if (value !== undefined) assign(flag, value);
        return nextIndex;
      }
      assign(flag, true);
      cursor += 1;
      continue;
    }
    const inline = remainder.startsWith("=") ? remainder.slice(1) : remainder;
    if (inline) {
      const value = coerceFlag(spec, flag, inline, issues);
      if (value !== undefined) assign(flag, value);
      return nextIndex;
    }
    if (nextIndex >= tokens.length || looksLikeFlag(tokens[nextIndex])) {
      issues.push(
        issue(
          ParseCode.MISSING_FLAG_VALUE,
          `Flag -${short} expects a value`,
          flagPath(spec, flag),
        ),
      );
      return nextIndex;
    }
    const value = coerceFlag(spec, flag, tokens[nextIndex].value, issues);
    if (value !== undefined) assign(flag, value);
    return nextIndex + 1;
  }
  return nextIndex;
}

function bindPositionals(
  spec: CommandSpec,
  values: readonly string[],
  issues: ValidationIssue[],
): readonly string[] {
  const bound: string[] = [];
  let cursor = 0;
  for (const positional of spec.positionals) {
    const path = `${spec.name}.arguments.${positional.name}`;
    if (positional.variadic) {
      for (const value of values.slice(cursor)) {
        if (
          positional.choices.length > 0 &&
          !positional.choices.includes(value)
        ) {
          issues.push(
            issue(
              ParseCode.INVALID_CHOICE,
              `${positional.name} must be one of: ${positional.choices.join(", ")}`,
              path,
            ),
          );
        }
        bound.push(value);
      }
      cursor = values.length;
      continue;
    }
    if (cursor < values.length) {
      const value = values[cursor];
      if (
        positional.choices.length > 0 &&
        !positional.choices.includes(value)
      ) {
        issues.push(
          issue(
            ParseCode.INVALID_CHOICE,
            `${positional.name} must be one of: ${positional.choices.join(", ")}`,
            path,
          ),
        );
      }
      bound.push(value);
      cursor += 1;
      continue;
    }
    if (positional.required) {
      issues.push(
        issue(
          ParseCode.MISSING_POSITIONAL,
          `Missing required argument: ${positional.name}`,
          path,
        ),
      );
    } else if (positional.default) {
      bound.push(positional.default);
    }
  }
  for (const extra of values.slice(cursor)) {
    issues.push(
      issue(
        ParseCode.UNEXPECTED_POSITIONAL,
        `Unexpected argument: ${extra}`,
        `${spec.name}.arguments`,
      ),
    );
  }
  return bound;
}

export function parseArgv(
  text: string,
  specs: readonly CommandSpec[],
): ParseResult {
  if (typeof text !== "string") {
    throw new TypeError("Command line must be a string");
  }
  let tokens: readonly Token[];
  try {
    tokens = tokenize(text);
  } catch (error) {
    if (error instanceof TokenizeError) {
      return {
        ok: false,
        invocation: null,
        issues: [error.issue],
        tokens: [],
      };
    }
    throw error;
  }
  return parseTokens(tokens, specs, text.trim());
}

export function parseScript(
  text: string,
  specs: readonly CommandSpec[],
): readonly ParseResult[] {
  if (typeof text !== "string") {
    throw new TypeError("Script must be a string");
  }
  let commands: readonly (readonly Token[])[];
  try {
    commands = splitCommands(tokenize(text));
  } catch (error) {
    if (error instanceof TokenizeError) {
      return [
        {
          ok: false,
          invocation: null,
          issues: [error.issue],
          tokens: [],
        },
      ];
    }
    throw error;
  }
  return commands.map((group) => parseTokens(group, specs));
}

export function buildInvocation(
  spec: CommandSpec,
  positionals: readonly string[] = [],
  flags: Readonly<Record<string, unknown>> = {},
): Invocation {
  const resolved: Record<string, unknown> = {};
  for (const [name, raw] of Object.entries(flags)) {
    const flag = spec.flags.find((entry) => entry.name === name) ?? null;
    if (flag === null) throw new Error(`Unknown flag: ${name}`);
    const items = Array.isArray(raw) ? raw : [raw];
    if (items.length > 1 && !flag.repeatable) {
      throw new Error(`Flag --${name} is not repeatable`);
    }
    resolved[name] = items.length === 1 ? items[0] : items;
  }
  for (const flag of spec.flags) {
    if (flag.default !== null && resolved[flag.name] === undefined) {
      resolved[flag.name] = flag.default;
    }
  }
  const required = spec.positionals.filter((entry) => entry.required).length;
  if (positionals.length < required) {
    throw new Error(`${spec.name} expects at least ${required} arguments`);
  }
  const variadic = spec.positionals.some((entry) => entry.variadic);
  if (!variadic && positionals.length > spec.positionals.length) {
    throw new Error(
      `${spec.name} accepts at most ${spec.positionals.length} arguments`,
    );
  }
  return {
    command: spec.name,
    positionals: [...positionals],
    flags: resolved,
    source: "",
  };
}
