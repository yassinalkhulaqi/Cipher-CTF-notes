/**
 * Macro chain validation and expansion for the command center.
 *
 * A macro is an ordered list of command steps whose argument values are
 * literals or templates (`$input.query`, `${step1.id}`). Validation checks
 * that commands, inputs and earlier steps exist; a depth-first walk rejects
 * cycles across macros.
 */

import {
  validationIssue,
  type CommandDefinition,
  type MacroDefinition,
  type MacroStep,
  type ResolvedStep,
  type ValidationIssue,
} from "./types";

export const MACRO_CYCLE = "macro_cycle";
export const MACRO_UNKNOWN_COMMAND = "macro_unknown_command";
export const MACRO_UNKNOWN_INPUT = "macro_unknown_input";
export const MACRO_MISSING_INPUT = "macro_missing_input";
export const MACRO_BAD_REFERENCE = "macro_bad_reference";
export const MACRO_INVALID_TEMPLATE = "macro_invalid_template";
export const MAX_MACRO_DEPTH = 8;

export class MacroError extends Error {
  readonly code: string;
  readonly macro: string;

  constructor(code: string, message: string, macro = "") {
    super(message);
    this.name = "MacroError";
    this.code = code;
    this.macro = macro;
  }

  asIssue(path = ""): ValidationIssue {
    return validationIssue(
      this.code,
      this.message,
      path || (this.macro ? `macro.${this.macro}` : "macro"),
    );
  }
}

export type MacroMap = ReadonlyMap<string, MacroDefinition>;
export type CommandMap = ReadonlyMap<string, CommandDefinition>;

export type TemplateSymbol =
  | { readonly kind: "input"; readonly name: string }
  | {
      readonly kind: "step";
      readonly position: number;
      readonly argument: string;
    };

const INPUT_TEMPLATE = /^\$input\.([a-z][a-z0-9_]*)$/;
const STEP_TEMPLATE = /^\$\{step(\d+)\.([a-z][a-z0-9_]*)\}$/;
const TEMPLATE_PREFIX = /^\$(?:\{|input)/;

export function templateSymbol(template: string): TemplateSymbol | null {
  const input = INPUT_TEMPLATE.exec(template);
  if (input !== null) {
    return { kind: "input", name: input[1] };
  }
  const step = STEP_TEMPLATE.exec(template);
  if (step !== null) {
    return {
      kind: "step",
      position: Number.parseInt(step[1], 10),
      argument: step[2],
    };
  }
  return null;
}

export function validateMacro(
  macro: MacroDefinition,
  commands: CommandMap,
  macros: MacroMap,
): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  const knownInputs = new Set(macro.inputs);
  macro.steps.forEach((step, index) => {
    const path = `${macro.name}.steps[${index}]`;
    const command = commands.get(step.commandId);
    if (command === undefined) {
      issues.push(
        validationIssue(
          MACRO_UNKNOWN_COMMAND,
          `Unknown macro step command: ${step.commandId}`,
          `${path}.command_id`,
        ),
      );
      return;
    }
    let allowed = new Set(command.arguments.map((argument) => argument.name));
    if (command.handler.kind === "macro") {
      const target = macros.get(command.handler.target);
      allowed = new Set(target?.inputs ?? []);
    }
    for (const [name, template] of Object.entries(step.arguments)) {
      if (!allowed.has(name)) {
        issues.push(
          validationIssue(
            MACRO_BAD_REFERENCE,
            `Command ${step.commandId} has no argument: ${name}`,
            `${path}.arguments.${name}`,
          ),
        );
      }
      const symbol = templateSymbol(template);
      if (symbol === null) {
        if (TEMPLATE_PREFIX.test(template)) {
          issues.push(
            validationIssue(
              MACRO_INVALID_TEMPLATE,
              `Malformed macro template: ${template}`,
              `${path}.arguments.${name}`,
            ),
          );
        }
        continue;
      }
      if (symbol.kind === "input") {
        if (!knownInputs.has(symbol.name)) {
          issues.push(
            validationIssue(
              MACRO_UNKNOWN_INPUT,
              `Macro does not declare input: ${symbol.name}`,
              `${path}.arguments.${name}`,
            ),
          );
        }
        continue;
      }
      if (symbol.position < 1 || symbol.position > index) {
        issues.push(
          validationIssue(
            MACRO_BAD_REFERENCE,
            `Step reference ${symbol.position} does not point to an earlier step`,
            `${path}.arguments.${name}`,
          ),
        );
        continue;
      }
      const referenced = macro.steps[symbol.position - 1];
      if (!(symbol.argument in referenced.arguments)) {
        issues.push(
          validationIssue(
            MACRO_BAD_REFERENCE,
            `Step ${symbol.position} has no argument: ${symbol.argument}`,
            `${path}.arguments.${name}`,
          ),
        );
      }
    }
  });
  return issues;
}

function substitute(
  template: string,
  inputs: Readonly<Record<string, string>>,
  resolved: readonly ResolvedStep[],
  macro: string,
): string {
  const symbol = templateSymbol(template);
  if (symbol === null) {
    if (TEMPLATE_PREFIX.test(template)) {
      throw new MacroError(
        MACRO_INVALID_TEMPLATE,
        `Malformed macro template: ${template}`,
        macro,
      );
    }
    return template;
  }
  if (symbol.kind === "input") {
    const value = inputs[symbol.name];
    if (value === undefined) {
      throw new MacroError(
        MACRO_MISSING_INPUT,
        `Missing macro input: ${symbol.name}`,
        macro,
      );
    }
    return value;
  }
  if (symbol.position < 1 || symbol.position > resolved.length) {
    throw new MacroError(
      MACRO_BAD_REFERENCE,
      `Step reference ${symbol.position} does not point to an earlier step`,
      macro,
    );
  }
  const source = resolved[symbol.position - 1];
  const value = source.arguments[symbol.argument];
  if (value === undefined) {
    throw new MacroError(
      MACRO_BAD_REFERENCE,
      `Step ${symbol.position} has no argument: ${symbol.argument}`,
      macro,
    );
  }
  return value;
}

export function expandMacro(
  name: string,
  inputs: Readonly<Record<string, string>>,
  macros: MacroMap,
  commands: CommandMap,
  depth = 0,
): ResolvedStep[] {
  if (depth > MAX_MACRO_DEPTH) {
    throw new MacroError(
      MACRO_CYCLE,
      `Macro expansion exceeded depth ${MAX_MACRO_DEPTH}`,
      name,
    );
  }
  const macro = macros.get(name);
  if (macro === undefined) {
    throw new MacroError(MACRO_UNKNOWN_INPUT, `Unknown macro: ${name}`, name);
  }
  const unknown = Object.keys(inputs).filter(
    (key) => !macro.inputs.includes(key),
  );
  if (unknown.length > 0) {
    throw new MacroError(
      MACRO_UNKNOWN_INPUT,
      `Unknown macro inputs: ${unknown.sort().join(", ")}`,
      name,
    );
  }
  const resolved: ResolvedStep[] = [];
  macro.steps.forEach((step, index) => {
    const bound: Record<string, string> = {};
    for (const [argument, template] of Object.entries(step.arguments)) {
      bound[argument] = substitute(template, inputs, resolved, name);
    }
    const command = commands.get(step.commandId);
    if (commands.size > 0 && command === undefined) {
      throw new MacroError(
        MACRO_UNKNOWN_COMMAND,
        `Unknown macro step command: ${step.commandId}`,
        name,
      );
    }
    if (command !== undefined && command.handler.kind === "macro") {
      const nested = expandMacro(
        command.handler.target,
        bound,
        macros,
        commands,
        depth + 1,
      );
      for (const nestedStep of nested) {
        resolved.push({
          step: index + 1,
          commandId: nestedStep.commandId,
          arguments: nestedStep.arguments,
          label: nestedStep.label || step.label,
        });
      }
      return;
    }
    resolved.push({
      step: index + 1,
      commandId: step.commandId,
      arguments: bound,
      label: step.label,
    });
  });
  return resolved;
}

export function detectMacroCycles(
  macros: MacroMap,
  commands: CommandMap,
): string[][] {
  const edges = new Map<string, string[]>();
  for (const [name, macro] of macros) {
    const targets = new Set<string>();
    for (const step of macro.steps) {
      const command = commands.get(step.commandId);
      if (command !== undefined && command.handler.kind === "macro") {
        const target = command.handler.target;
        if (macros.has(target)) targets.add(target);
      }
    }
    edges.set(name, [...targets].sort());
  }
  const found: string[][] = [];
  const seen = new Set<string>();
  const walk = (name: string, stack: string[]): void => {
    if (stack.includes(name)) {
      const cycle = stack.slice(stack.indexOf(name));
      const smallest = [...cycle].sort()[0];
      const pivot = cycle.indexOf(smallest);
      const rotated = [...cycle.slice(pivot), ...cycle.slice(0, pivot)];
      const key = rotated.join("->");
      if (!seen.has(key)) {
        seen.add(key);
        found.push(rotated);
      }
      return;
    }
    stack.push(name);
    for (const target of edges.get(name) ?? []) {
      walk(target, stack);
    }
    stack.pop();
  };
  for (const name of [...edges.keys()].sort()) {
    walk(name, []);
  }
  return found;
}

export function macroStepTemplates(
  step: MacroStep,
): Readonly<Record<string, string>> {
  return step.arguments;
}
