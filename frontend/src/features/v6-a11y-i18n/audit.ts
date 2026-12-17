/**
 * Accessibility auditing over a declarative UI tree.
 *
 * The audit walks nodes in document order and reports `AuditIssue` values with
 * a rule id, severity, dotted path and fix hint. Unknown roles, malformed
 * colors and invalid ARIA states become findings instead of exceptions.
 */

import { ContrastError, contrastRatio } from "./contrast";
import {
  CHECKABLE_ROLES,
  EXPANDABLE_ROLES,
  INTERACTIVE_ROLES,
  IssueSeverity,
  KNOWN_STATES,
  LANDMARK_ROLES,
  LEVELLED_ROLES,
  MAX_TREE_DEPTH,
  NAME_REQUIRED_ROLES,
  NODE_ROLES,
  PRESSABLE_ROLES,
  RULE_META,
  RuleId,
  SELECTABLE_ROLES,
  TextSize,
  severityRank,
  type AuditIssue,
  type AuditReport,
  type RuleMeta,
  type UiNode,
} from "./types";

export interface WalkEntry {
  readonly path: string;
  readonly node: UiNode;
  readonly depth: number;
}

export function walkTree(root: UiNode): readonly WalkEntry[] {
  const entries: WalkEntry[] = [];
  const visit = (node: UiNode, path: string, depth: number): void => {
    entries.push({ path, node, depth });
    node.children.forEach((child, index) => {
      visit(child, `${path}.children[${index}]`, depth + 1);
    });
  };
  visit(root, "root", 0);
  return entries;
}

export function accessibleName(node: UiNode): string {
  return node.label.trim() || node.text.trim();
}

export function nodeTabindex(node: UiNode): number | null {
  const value = node.state.tabindex;
  return typeof value === "number" && Number.isInteger(value) ? value : null;
}

export function isNodeFocusable(node: UiNode): boolean {
  if (node.focusable !== null) return node.focusable;
  return INTERACTIVE_ROLES.includes(node.role) && node.state.disabled !== true;
}

export function isNodeTabbable(node: UiNode): boolean {
  return isNodeFocusable(node) && nodeTabindex(node) !== -1;
}

export function validateStateValue(
  name: string,
  value: unknown,
): string | null {
  switch (name) {
    case "checked":
    case "pressed":
      return typeof value === "boolean" || value === "mixed"
        ? null
        : `${name} must be a boolean or 'mixed'`;
    case "busy":
    case "disabled":
    case "expanded":
    case "hidden":
    case "modal":
    case "required":
    case "selected":
      return typeof value === "boolean" ? null : `${name} must be a boolean`;
    case "current":
      return typeof value === "boolean" ||
        ["page", "step", "location", "date", "time"].includes(String(value))
        ? null
        : "current must be a boolean or a token such as 'page'";
    case "invalid":
      return typeof value === "boolean" ||
        ["grammar", "spelling"].includes(String(value))
        ? null
        : "invalid must be a boolean, 'grammar' or 'spelling'";
    case "live":
      return ["polite", "assertive", "off"].includes(String(value))
        ? null
        : "live must be polite, assertive or off";
    case "orientation":
      return ["horizontal", "vertical"].includes(String(value))
        ? null
        : "orientation must be horizontal or vertical";
    case "level":
      return typeof value === "number" && Number.isInteger(value) && value >= 1
        ? null
        : "level must be a positive integer";
    case "value_max":
    case "value_min":
    case "value_now":
      return typeof value === "number" && Number.isFinite(value)
        ? null
        : `${name} must be a finite number`;
    case "tabindex":
      return typeof value === "number" && Number.isInteger(value)
        ? null
        : "tabindex must be an integer";
    default:
      return null;
  }
}

export function stateRoleMismatch(role: string, name: string): string | null {
  if (!NODE_ROLES.includes(role)) return null;
  if (name === "checked" && !CHECKABLE_ROLES.includes(role)) {
    return `Role '${role}' does not support 'checked'`;
  }
  if (name === "expanded" && !EXPANDABLE_ROLES.includes(role)) {
    return `Role '${role}' does not support 'expanded'`;
  }
  if (name === "pressed" && !PRESSABLE_ROLES.includes(role)) {
    return `Role '${role}' does not support 'pressed'`;
  }
  if (name === "selected" && !SELECTABLE_ROLES.includes(role)) {
    return `Role '${role}' does not support 'selected'`;
  }
  if (name === "level" && !LEVELLED_ROLES.includes(role)) {
    return `Role '${role}' does not support 'level'`;
  }
  return null;
}

export function auditScore(
  errors: number,
  warnings: number,
  infos: number,
): number {
  return Math.max(0, 100 - 12 * errors - 4 * warnings - infos);
}

interface AuditContext {
  readonly active: ReadonlySet<RuleId> | null;
  readonly issues: AuditIssue[];
  readonly seenIds: Map<string, string>;
  readonly landmarks: Set<string>;
  lastHeading: number;
  nodeCount: number;
  maxDepth: number;
}

function isActive(context: AuditContext, rule: RuleId): boolean {
  return context.active === null || context.active.has(rule);
}

function add(
  context: AuditContext,
  rule: RuleId,
  path: string,
  message: string,
  hint: string,
  nodeId = "",
): void {
  if (!isActive(context, rule)) return;
  context.issues.push({
    rule,
    severity: RULE_META[rule].severity,
    path,
    message,
    hint,
    nodeId,
  });
}

export function auditTree(
  root: UiNode,
  rules?: readonly RuleId[],
): AuditReport {
  const context: AuditContext = {
    active: rules === undefined ? null : new Set(rules),
    issues: [],
    seenIds: new Map(),
    landmarks: new Set(),
    lastHeading: 0,
    nodeCount: 0,
    maxDepth: 0,
  };
  auditNode(context, root, "root", 0, false);
  if (isActive(context, RuleId.LANDMARK_MISSING)) {
    if (context.landmarks.size === 0) {
      add(
        context,
        RuleId.LANDMARK_MISSING,
        "root",
        "Tree has no landmark roles",
        "Wrap content in main, navigation, banner or contentinfo landmarks.",
      );
    } else if (!context.landmarks.has("main")) {
      add(
        context,
        RuleId.LANDMARK_MISSING,
        "root",
        "Tree has no main landmark",
        "Add a main landmark around the primary content.",
      );
    }
  }
  const activeRules =
    rules === undefined ? (Object.values(RuleId) as RuleId[]) : [...rules];
  return buildReport(
    context.issues,
    context.nodeCount,
    context.maxDepth,
    [...activeRules].sort((left, right) => left.localeCompare(right)),
  );
}

function auditNode(
  context: AuditContext,
  node: UiNode,
  path: string,
  depth: number,
  hidden: boolean,
): void {
  context.nodeCount += 1;
  context.maxDepth = Math.max(context.maxDepth, depth);
  if (depth > MAX_TREE_DEPTH) {
    add(
      context,
      RuleId.TREE_TOO_DEEP,
      path,
      `Node is nested deeper than ${MAX_TREE_DEPTH} levels`,
      "Flatten the tree or split it into smaller regions.",
      node.id,
    );
    return;
  }
  const knownRole = NODE_ROLES.includes(node.role);
  if (!knownRole) {
    add(
      context,
      RuleId.ROLE_INVALID,
      path,
      `Unknown role '${node.role}'`,
      "Use a supported ARIA role or remove the role attribute.",
      node.id,
    );
  } else if (NAME_REQUIRED_ROLES.includes(node.role) && !accessibleName(node)) {
    add(
      context,
      RuleId.NAME_MISSING,
      path,
      `Role '${node.role}' has no accessible name`,
      "Provide a label, visible text, or an aria-labelledby reference.",
      node.id,
    );
  }
  if (node.role === "heading") auditHeading(context, node, path);
  const previous = context.seenIds.get(node.id);
  if (previous !== undefined) {
    add(
      context,
      RuleId.ID_DUPLICATE,
      path,
      `Duplicate node id '${node.id}' (first seen at ${previous})`,
      "Rename one of the nodes so ids stay unique.",
      node.id,
    );
  } else {
    context.seenIds.set(node.id, path);
  }
  if (LANDMARK_ROLES.includes(node.role)) context.landmarks.add(node.role);
  const effectiveHidden = hidden || node.state.hidden === true;
  auditFocus(context, node, path, effectiveHidden);
  auditStates(context, node, path);
  auditContrast(context, node, path);
  if (node.role === "list") auditList(context, node, path);
  node.children.forEach((child, index) => {
    auditNode(
      context,
      child,
      `${path}.children[${index}]`,
      depth + 1,
      effectiveHidden,
    );
  });
}

function auditHeading(context: AuditContext, node: UiNode, path: string): void {
  const level = node.state.level;
  if (typeof level !== "number" || !Number.isInteger(level) || level < 1) {
    add(
      context,
      RuleId.HEADING_LEVEL,
      path,
      "Heading needs a positive integer level",
      "Set state.level to a value between 1 and 6.",
      node.id,
    );
  } else {
    if (context.lastHeading > 0 && level > context.lastHeading + 1) {
      add(
        context,
        RuleId.HEADING_ORDER,
        path,
        `Heading level jumps from ${context.lastHeading} to ${level}`,
        `Insert an h${context.lastHeading + 1} section before this h${level}.`,
        node.id,
      );
    }
    context.lastHeading = level;
  }
  if (!accessibleName(node)) {
    add(
      context,
      RuleId.HEADING_EMPTY,
      path,
      "Heading has no text",
      "Give the heading visible text so the outline is meaningful.",
      node.id,
    );
  }
}

function auditFocus(
  context: AuditContext,
  node: UiNode,
  path: string,
  hidden: boolean,
): void {
  const tabindex = nodeTabindex(node);
  if (tabindex !== null && tabindex > 0) {
    add(
      context,
      RuleId.FOCUS_POSITIVE_TABINDEX,
      path,
      `tabindex=${tabindex} reorders the focus sequence`,
      "Use tabindex 0 and rely on document order.",
      node.id,
    );
  }
  if (isNodeFocusable(node) && hidden) {
    add(
      context,
      RuleId.FOCUS_HIDDEN,
      path,
      "Focusable node is hidden from assistive technology",
      "Remove it from the tab order or stop hiding it.",
      node.id,
    );
  }
  if (
    INTERACTIVE_ROLES.includes(node.role) &&
    !isNodeFocusable(node) &&
    node.state.disabled !== true
  ) {
    add(
      context,
      RuleId.FOCUS_NOT_FOCUSABLE,
      path,
      `Role '${node.role}' is not keyboard focusable`,
      "Make the widget focusable or mark it disabled.",
      node.id,
    );
  }
}

function auditStates(context: AuditContext, node: UiNode, path: string): void {
  for (const name of Object.keys(node.state).sort()) {
    const value = node.state[name];
    if (!KNOWN_STATES.includes(name)) {
      add(
        context,
        RuleId.STATE_UNKNOWN,
        path,
        `Unknown ARIA state '${name}'`,
        "Remove it or expose it as a data attribute instead.",
        node.id,
      );
      continue;
    }
    const problem = validateStateValue(name, value);
    if (problem !== null) {
      add(
        context,
        RuleId.STATE_INVALID,
        path,
        problem,
        "Use a value allowed by ARIA for this state.",
        node.id,
      );
      continue;
    }
    const mismatch = stateRoleMismatch(node.role, name);
    if (mismatch !== null) {
      add(
        context,
        RuleId.STATE_ROLE_MISMATCH,
        path,
        mismatch,
        "Move the state to a role that supports it.",
        node.id,
      );
    }
  }
}

function auditContrast(
  context: AuditContext,
  node: UiNode,
  path: string,
): void {
  if (node.foreground.length === 0 || node.background.length === 0) return;
  let ratio: number;
  try {
    ratio = contrastRatio(node.foreground, node.background);
  } catch (error) {
    if (!(error instanceof ContrastError)) throw error;
    add(
      context,
      RuleId.CONTRAST_INVALID,
      path,
      error.message,
      "Use #rgb or #rrggbb hex colors.",
      node.id,
    );
    return;
  }
  const large = node.textSize === TextSize.LARGE;
  const required = large ? 3 : 4.5;
  if (ratio < required) {
    add(
      context,
      RuleId.CONTRAST_FAIL,
      path,
      `Contrast ${ratio.toFixed(2)}:1 is below ${required}:1 for ${node.textSize} text`,
      "Darken or lighten the text or background until the ratio passes.",
      node.id,
    );
  }
}

function auditList(context: AuditContext, node: UiNode, path: string): void {
  node.children.forEach((child, index) => {
    if (child.role === "listitem") return;
    add(
      context,
      RuleId.LIST_STRUCTURE,
      `${path}.children[${index}]`,
      `List child has role '${child.role}'`,
      "Lists should contain only listitem children.",
      child.id,
    );
  });
}

export function buildReport(
  issues: readonly AuditIssue[],
  nodeCount: number,
  maxDepth: number,
  rules: readonly RuleId[],
): AuditReport {
  const ordered = [...issues].sort((left, right) => {
    const severity = severityRank(right.severity) - severityRank(left.severity);
    if (severity !== 0) return severity;
    if (left.path !== right.path) return left.path.localeCompare(right.path);
    return left.rule.localeCompare(right.rule);
  });
  const counts: Record<IssueSeverity, number> = {
    [IssueSeverity.ERROR]: 0,
    [IssueSeverity.WARNING]: 0,
    [IssueSeverity.INFO]: 0,
  };
  for (const issue of ordered) counts[issue.severity] += 1;
  return {
    issues: ordered,
    nodeCount,
    maxDepth,
    rules: [...new Set(rules)],
    score: auditScore(counts.error, counts.warning, counts.info),
    passed: counts.error === 0,
    counts,
  };
}

export function byRule(report: AuditReport): Readonly<Record<string, number>> {
  const counts: Record<string, number> = {};
  for (const issue of report.issues) {
    counts[issue.rule] = (counts[issue.rule] ?? 0) + 1;
  }
  const sorted: Record<string, number> = {};
  for (const key of Object.keys(counts).sort()) sorted[key] = counts[key];
  return sorted;
}

export function summarizeReport(report: AuditReport): string {
  return (
    `${report.issues.length} issues (${report.counts.error} errors, ` +
    `${report.counts.warning} warnings, ${report.counts.info} info) across ` +
    `${report.nodeCount} nodes; score ${report.score}`
  );
}

export function ruleCatalog(): readonly RuleMeta[] {
  return Object.values(RULE_META).sort((left, right) =>
    left.rule.localeCompare(right.rule),
  );
}

export function issuesForNode(
  report: AuditReport,
  nodeId: string,
): readonly AuditIssue[] {
  return report.issues.filter((issue) => issue.nodeId === nodeId);
}

export function issuesByRule(
  report: AuditReport,
  rule: RuleId,
): readonly AuditIssue[] {
  return report.issues.filter((issue) => issue.rule === rule);
}
