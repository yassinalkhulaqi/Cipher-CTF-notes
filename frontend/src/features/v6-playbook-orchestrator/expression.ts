/**
 * Client-side template rendering and condition linting.
 *
 * The backend owns authoritative evaluation; this module provides the same
 * placeholder syntax for live previews and a lightweight lexer that surfaces
 * obvious condition mistakes (unbalanced parentheses, dangling operators,
 * unknown names) before a round trip.
 */

import {
  JsonValue,
  MAX_EXPRESSION_LENGTH,
  MAX_TEMPLATE_LENGTH,
  ValidationIssue,
  renderJsonScalar,
  validationIssue,
} from "./types";

export const EXPRESSION_CODES = {
  invalidExpression: "invalid_expression",
  unknownVariable: "unknown_variable",
  invalidTemplate: "invalid_template",
  unknownTemplateRef: "unknown_template_ref",
} as const;

const TEMPLATE_PATTERN = /\{\{\s*([A-Za-z_][A-Za-z0-9_-]*)\s*\}\}/g;
const IDENTIFIER_PATTERN = /[A-Za-z_][A-Za-z0-9_]*/g;
const NUMBER_PATTERN = /^\d+(?:\.\d+)?$/;
const KEYWORDS = new Set(["and", "or", "not", "in", "true", "false", "null"]);
const FUNCTIONS = new Set(["defined", "empty", "length"]);
const COMPARISON_OPERATORS = new Set(["==", "!=", "<", "<=", ">", ">="]);
const ARITHMETIC_OPERATORS = new Set(["+", "-", "*", "/"]);

export class TemplateError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "TemplateError";
  }
}

export function templateRefs(text: string): string[] {
  if (typeof text !== "string")
    throw new TemplateError("Template must be text");
  const names: string[] = [];
  for (const match of text.matchAll(TEMPLATE_PATTERN)) {
    if (!names.includes(match[1])) names.push(match[1]);
  }
  return names;
}

export function renderValue(value: JsonValue): string {
  return renderJsonScalar(value);
}

export function interpolate(
  text: string,
  values: Readonly<Record<string, JsonValue>>,
): string {
  if (typeof text !== "string")
    throw new TemplateError("Template must be text");
  if (text.length > MAX_TEMPLATE_LENGTH) {
    throw new TemplateError(
      `Template exceeds ${MAX_TEMPLATE_LENGTH} characters`,
    );
  }
  const rendered = text.replace(TEMPLATE_PATTERN, (_match, name: string) => {
    if (!(name in values)) {
      throw new TemplateError(`Unknown template variable: ${name}`);
    }
    return renderValue(values[name]);
  });
  if (rendered.includes("{{") || rendered.includes("}}")) {
    throw new TemplateError("Template contains an unbalanced placeholder");
  }
  return rendered;
}

export function validateTemplate(
  text: string,
  knownNames?: readonly string[],
  path = "template",
): ValidationIssue[] {
  if (typeof text !== "string") {
    return [
      validationIssue(
        EXPRESSION_CODES.invalidTemplate,
        "Template must be text",
        path,
      ),
    ];
  }
  if (text.length > MAX_TEMPLATE_LENGTH) {
    return [
      validationIssue(
        EXPRESSION_CODES.invalidTemplate,
        `Template exceeds ${MAX_TEMPLATE_LENGTH} characters`,
        path,
      ),
    ];
  }
  const stripped = text.replace(TEMPLATE_PATTERN, "");
  if (stripped.includes("{{") || stripped.includes("}}")) {
    return [
      validationIssue(
        EXPRESSION_CODES.invalidTemplate,
        "Template contains an unbalanced placeholder",
        path,
      ),
    ];
  }
  if (knownNames === undefined) return [];
  const known = new Set(knownNames);
  return templateRefs(text)
    .filter((name) => !known.has(name))
    .map((name) =>
      validationIssue(
        EXPRESSION_CODES.unknownTemplateRef,
        `Unknown template variable: ${name}`,
        path,
      ),
    );
}

export function interpolateChecked(
  text: string,
  values: Readonly<Record<string, JsonValue>>,
): { rendered: string; issues: ValidationIssue[] } {
  const issues = validateTemplate(text, Object.keys(values));
  if (issues.length > 0) return { rendered: "", issues };
  try {
    return { rendered: interpolate(text, values), issues: [] };
  } catch (error) {
    return {
      rendered: "",
      issues: [
        validationIssue(
          EXPRESSION_CODES.invalidTemplate,
          error instanceof Error ? error.message : "Invalid template",
          "template",
        ),
      ],
    };
  }
}

export function conditionNames(text: string): string[] {
  const names: string[] = [];
  for (const match of text.matchAll(IDENTIFIER_PATTERN)) {
    const name = match[0];
    if (KEYWORDS.has(name) || FUNCTIONS.has(name)) continue;
    if (!names.includes(name)) names.push(name);
  }
  return names;
}

export interface ConditionToken {
  readonly kind: "name" | "number" | "string" | "operator" | "paren" | "comma";
  readonly value: string;
  readonly position: number;
}

export function conditionTokens(text: string): ConditionToken[] {
  const tokens: ConditionToken[] = [];
  let index = 0;
  while (index < text.length) {
    const character = text[index];
    if (/\s/.test(character)) {
      index += 1;
      continue;
    }
    if (character === "'" || character === '"') {
      const start = index;
      index += 1;
      while (index < text.length && text[index] !== character) {
        index += text[index] === "\\" ? 2 : 1;
      }
      if (index >= text.length) {
        throw new TemplateError(`Unterminated string at position ${start}`);
      }
      index += 1;
      tokens.push({
        kind: "string",
        value: text.slice(start + 1, index - 1),
        position: start,
      });
      continue;
    }
    const two = text.slice(index, index + 2);
    if (COMPARISON_OPERATORS.has(two)) {
      tokens.push({ kind: "operator", value: two, position: index });
      index += 2;
      continue;
    }
    if ("<>+-*/".includes(character)) {
      tokens.push({ kind: "operator", value: character, position: index });
      index += 1;
      continue;
    }
    if (character === "(" || character === ")") {
      tokens.push({ kind: "paren", value: character, position: index });
      index += 1;
      continue;
    }
    if (character === ",") {
      tokens.push({ kind: "comma", value: ",", position: index });
      index += 1;
      continue;
    }
    const rest = text.slice(index);
    const number = /^\d+(?:\.\d+)?/.exec(rest);
    if (number !== null) {
      tokens.push({ kind: "number", value: number[0], position: index });
      index += number[0].length;
      continue;
    }
    const identifier = /^[A-Za-z_][A-Za-z0-9_]*/.exec(rest);
    if (identifier !== null) {
      tokens.push({ kind: "name", value: identifier[0], position: index });
      index += identifier[0].length;
      continue;
    }
    throw new TemplateError(
      `Unexpected character '${character}' at position ${index}`,
    );
  }
  return tokens;
}

export function validateCondition(
  text: string,
  knownNames?: readonly string[],
  path = "when",
): ValidationIssue[] {
  const trimmed = text.trim();
  if (trimmed.length === 0) return [];
  if (trimmed.length > MAX_EXPRESSION_LENGTH) {
    return [
      validationIssue(
        EXPRESSION_CODES.invalidExpression,
        `Expression exceeds ${MAX_EXPRESSION_LENGTH} characters`,
        path,
      ),
    ];
  }
  let tokens: ConditionToken[];
  try {
    tokens = conditionTokens(trimmed);
  } catch (error) {
    return [
      validationIssue(
        EXPRESSION_CODES.invalidExpression,
        error instanceof Error ? error.message : "Invalid expression",
        path,
      ),
    ];
  }
  const issues: ValidationIssue[] = [];
  const isOperator = (token: ConditionToken | undefined): boolean =>
    token !== undefined &&
    (token.kind === "operator" ||
      (token.kind === "name" &&
        ["and", "or", "not", "in"].includes(token.value)));
  let balance = 0;
  tokens.forEach((token, position) => {
    if (token.kind === "paren") {
      balance += token.value === "(" ? 1 : -1;
      if (balance < 0) {
        issues.push(
          validationIssue(
            EXPRESSION_CODES.invalidExpression,
            "Unbalanced closing parenthesis",
            path,
          ),
        );
        balance = 0;
      }
    }
    const previous = tokens[position - 1];
    const next = tokens[position + 1];
    if (isOperator(token) && next === undefined) {
      issues.push(
        validationIssue(
          EXPRESSION_CODES.invalidExpression,
          `Dangling operator '${token.value}'`,
          path,
        ),
      );
    }
    if (isOperator(token) && isOperator(previous)) {
      const unary = token.value === "-" || token.value === "+";
      const negated = previous?.value === "not";
      if (!unary && !negated) {
        issues.push(
          validationIssue(
            EXPRESSION_CODES.invalidExpression,
            `Operator '${token.value}' has no left operand`,
            path,
          ),
        );
      }
    }
  });
  if (balance > 0) {
    issues.push(
      validationIssue(
        EXPRESSION_CODES.invalidExpression,
        "Unbalanced opening parenthesis",
        path,
      ),
    );
  }
  if (tokens.length > 0) {
    const last = tokens[tokens.length - 1];
    if (
      last.kind === "operator" ||
      (last.kind === "paren" && last.value === "(")
    ) {
      issues.push(
        validationIssue(
          EXPRESSION_CODES.invalidExpression,
          "Expression ends with an incomplete operand",
          path,
        ),
      );
    }
  }
  if (knownNames !== undefined) {
    const known = new Set(knownNames);
    for (const name of conditionNames(trimmed)) {
      if (!known.has(name)) {
        issues.push(
          validationIssue(
            EXPRESSION_CODES.unknownVariable,
            `Unknown variable in expression: ${name}`,
            path,
          ),
        );
      }
    }
  }
  return issues;
}

export function describeCondition(text: string): string {
  const names = conditionNames(text);
  return names.length === 0
    ? "unconditional"
    : `depends on ${names.join(", ")}`;
}

export function isNumericLiteral(text: string): boolean {
  return NUMBER_PATTERN.test(text);
}

export function arithmeticOperators(): string[] {
  return [...ARITHMETIC_OPERATORS].sort();
}
