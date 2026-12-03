import {
  CAPABILITIES,
  Capability,
  MAX_KEYWORDS,
  commandAllows,
  commandSearchText,
  isCapability,
  parseCapabilities,
  parseCapability,
  validationIssue,
  type Capability as CapabilityType,
  type CommandResult,
  type CommandSpec,
  type CommandStatus,
  type KeyBinding,
  type ValidationIssue,
} from "./types";

export interface FuzzyMatch {
  score: number;
  matched: string[];
  positions: number[];
}

export interface CommandMatch {
  spec: CommandSpec;
  score: number;
  reasons: string[];
}

export interface CommandConflict {
  binding: string;
  first: string;
  second: string;
}

export interface CommandSearchOptions {
  granted?: readonly CapabilityType[];
  includeHidden?: boolean;
  limit?: number;
  category?: string;
}

export interface RegistryStats {
  size: number;
  empty: boolean;
  ids: string[];
}

export interface CapabilitySnapshot {
  grants: Record<string, string[]>;
  roles: Record<string, string[]>;
  memberships: Record<string, string[]>;
  denials: Record<string, string[]>;
}

const BINDING_ALIASES: Record<string, string> = {
  control: "ctrl",
  ctrl: "ctrl",
  command: "meta",
  cmd: "meta",
  meta: "meta",
  option: "alt",
  alt: "alt",
  shift: "shift",
  windows: "meta",
};

const NAMED_KEYS = new Set([
  "escape",
  "esc",
  "enter",
  "return",
  "tab",
  "space",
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
  "insert",
]);

export class RegistryError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(message);
    this.name = "RegistryError";
    this.code = code;
  }
}

export class Registry<T> {
  protected readonly items = new Map<string, T>();

  protected validateValue(_id: string, _value: T): ValidationIssue[] {
    return [];
  }

  register(id: string, value: T, replace = false): T {
    const trimmed = id.trim();
    if (trimmed.length === 0) {
      throw new RegistryError("blank_id", "Registration id cannot be blank");
    }
    if (this.items.has(trimmed) && !replace) {
      throw new RegistryError(
        "duplicate_id",
        `Registration id already exists: ${trimmed}`,
      );
    }
    const issues = this.validateValue(trimmed, value);
    if (issues.length > 0) {
      throw new RegistryError(issues[0].code, issues[0].message);
    }
    this.items.set(trimmed, value);
    return value;
  }

  set(id: string, value: T): T {
    return this.register(id, value, true);
  }

  get(id: string): T | undefined {
    return this.items.get(id.trim());
  }

  require(id: string): T {
    const value = this.get(id);
    if (value === undefined) {
      throw new RegistryError("missing_id", `Unknown registration: ${id}`);
    }
    return value;
  }

  has(id: string): boolean {
    return this.items.has(id.trim());
  }

  delete(id: string): boolean {
    return this.items.delete(id.trim());
  }

  clear(): void {
    this.items.clear();
  }

  get size(): number {
    return this.items.size;
  }

  ids(): string[] {
    return [...this.items.keys()].sort();
  }

  keys(): string[] {
    return this.ids();
  }

  values(): T[] {
    return this.ids().map((id) => this.items.get(id) as T);
  }

  entries(): [string, T][] {
    return this.ids().map((id) => [id, this.items.get(id) as T]);
  }

  first(): T | undefined {
    return this.values()[0];
  }

  last(): T | undefined {
    const values = this.values();
    return values[values.length - 1];
  }

  update(id: string, updater: (value: T) => T): T {
    const current = this.require(id);
    return this.set(id, updater(current));
  }

  find(predicate: (value: T, id: string) => boolean): T | undefined {
    return this.values().find((value) => predicate(value, this.idOf(value)));
  }

  filter(predicate: (value: T, id: string) => boolean): T[] {
    return this.values().filter((value) => predicate(value, this.idOf(value)));
  }

  map<R>(mapper: (value: T, id: string) => R): R[] {
    return this.values().map((value) => mapper(value, this.idOf(value)));
  }

  reduce<R>(reducer: (acc: R, value: T, id: string) => R, initial: R): R {
    return this.values().reduce(
      (acc, value) => reducer(acc, value, this.idOf(value)),
      initial,
    );
  }

  some(predicate: (value: T, id: string) => boolean): boolean {
    return this.filter(predicate).length > 0;
  }

  every(predicate: (value: T, id: string) => boolean): boolean {
    return this.filter(predicate).length === this.size;
  }

  forEach(callback: (value: T, id: string) => void): void {
    for (const [id, value] of this.entries()) callback(value, id);
  }

  clone(): Registry<T> {
    const copy = new Registry<T>();
    for (const [id, value] of this.entries()) copy.items.set(id, value);
    return copy;
  }

  snapshot(): Record<string, T> {
    const result: Record<string, T> = {};
    for (const [id, value] of this.entries()) result[id] = value;
    return result;
  }

  restore(snapshot: Record<string, T>, replace = true): void {
    if (replace) this.clear();
    for (const [id, value] of Object.entries(snapshot)) {
      this.register(id, value, !replace);
    }
  }

  stats(): RegistryStats {
    return { size: this.size, empty: this.size === 0, ids: this.ids() };
  }

  private idOf(value: T): string {
    for (const [id, candidate] of this.items) {
      if (candidate === value) return id;
    }
    return "";
  }
}

export function fuzzyScore(query: string, text: string): FuzzyMatch {
  const needle = query.trim().toLowerCase();
  const haystack = text.toLowerCase();
  if (needle.length === 0) {
    return { score: 1, matched: [], positions: [] };
  }
  if (haystack.includes(needle)) {
    const position = haystack.indexOf(needle);
    const boundary = position === 0 || /[\s/_-]/.test(haystack[position - 1]);
    return {
      score: 60 + (position === 0 ? 30 : 0) + (boundary ? 8 : 0),
      matched: needle.split(""),
      positions: [...needle].map((_, index) => position + index),
    };
  }
  let cursor = 0;
  let score = 0;
  let previous = -2;
  const matched: string[] = [];
  const positions: number[] = [];
  for (const char of needle) {
    if (char === " ") continue;
    const found = haystack.indexOf(char, cursor);
    if (found < 0) return { score: 0, matched: [], positions: [] };
    const boundary = found === 0 || /[\s/_-]/.test(haystack[found - 1]);
    score += 10 + (boundary ? 8 : 0) + (found === previous + 1 ? 6 : 0);
    score -= Math.min(4, found - cursor) * 2;
    positions.push(found);
    matched.push(char);
    previous = found;
    cursor = found + 1;
  }
  return { score: Math.max(1, score), matched, positions };
}

export function parseBinding(raw: string): KeyBinding | null {
  const parts = raw
    .split("+")
    .map((part) => part.trim())
    .filter((part) => part.length > 0);
  if (parts.length === 0) return null;
  const key = parts[parts.length - 1].toLowerCase();
  const modifiers = new Set<KeyBinding["modifiers"][number]>();
  for (const part of parts.slice(0, -1)) {
    const alias = BINDING_ALIASES[part.toLowerCase()];
    if (alias === undefined) return null;
    modifiers.add(alias as KeyBinding["modifiers"][number]);
  }
  const validKey =
    (key.length === 1 && /[a-z0-9]/.test(key)) ||
    /^f([1-9]|1[0-2])$/.test(key) ||
    NAMED_KEYS.has(key);
  if (!validKey) return null;
  const order: KeyBinding["modifiers"] = ["meta", "ctrl", "alt", "shift"];
  return {
    modifiers: order.filter((modifier) => modifiers.has(modifier)),
    key: /^f\d+$/.test(key) || NAMED_KEYS.has(key) ? key : key.toUpperCase(),
  };
}

export function normalizeBinding(raw: string): string {
  const parsed = parseBinding(raw);
  return parsed === null ? "" : formatBinding(parsed);
}

export function bindingKey(binding: KeyBinding): string {
  return `${binding.modifiers.join("+")}+${binding.key.toLowerCase()}`;
}

export function formatBinding(
  binding: KeyBinding,
  platform: "generic" | "mac" = "generic",
): string {
  const key = /^f\d+$/.test(binding.key)
    ? binding.key.toUpperCase()
    : binding.key;
  if (platform === "mac") {
    const symbols: Record<KeyBinding["modifiers"][number], string> = {
      ctrl: "⌃",
      alt: "⌥",
      shift: "⇧",
      meta: "⌘",
    };
    return `${binding.modifiers.map((modifier) => symbols[modifier]).join("")}${key}`;
  }
  const labels: Record<KeyBinding["modifiers"][number], string> = {
    ctrl: "Ctrl",
    alt: "Alt",
    shift: "Shift",
    meta: "Meta",
  };
  return [...binding.modifiers.map((modifier) => labels[modifier]), key].join(
    "+",
  );
}

export function bindingsMatch(left: string, right: string): boolean {
  const first = parseBinding(left);
  const second = parseBinding(right);
  if (first === null || second === null) return false;
  return bindingKey(first) === bindingKey(second);
}

export function bindingForEvent(event: {
  ctrlKey: boolean;
  altKey: boolean;
  shiftKey: boolean;
  metaKey: boolean;
  key: string;
}): KeyBinding | null {
  const modifiers: KeyBinding["modifiers"] = [];
  if (event.ctrlKey) modifiers.push("ctrl");
  if (event.altKey) modifiers.push("alt");
  if (event.shiftKey) modifiers.push("shift");
  if (event.metaKey) modifiers.push("meta");
  const key = event.key.toLowerCase();
  return {
    modifiers,
    key: /^f\d+$/.test(key) || NAMED_KEYS.has(key) ? key : key.toUpperCase(),
  };
}

export function eventMatchesBinding(
  event: {
    ctrlKey: boolean;
    altKey: boolean;
    shiftKey: boolean;
    metaKey: boolean;
    key: string;
  },
  binding: KeyBinding,
): boolean {
  const candidate = bindingForEvent(event);
  return candidate !== null && bindingKey(candidate) === bindingKey(binding);
}

export function normalizeCommand(raw: CommandSpec): CommandSpec {
  const keywords = [
    ...new Set(raw.keywords.map((word) => word.trim().toLowerCase())),
  ]
    .filter((word) => word.length > 0)
    .sort();
  if (keywords.length > MAX_KEYWORDS) {
    throw new RegistryError(
      "too_many_keywords",
      `Commands support at most ${MAX_KEYWORDS} keywords`,
    );
  }
  return {
    ...raw,
    id: raw.id.trim(),
    title: raw.title.trim(),
    category: raw.category.trim() || "General",
    binding: normalizeBinding(raw.binding),
    keywords,
    requires: parseCapabilities(raw.requires),
  };
}

export function commandFromWire(raw: Record<string, unknown>): CommandSpec {
  return normalizeCommand({
    id: typeof raw.id === "string" ? raw.id : "",
    title: typeof raw.title === "string" ? raw.title : "",
    category: typeof raw.category === "string" ? raw.category : "General",
    summary: typeof raw.summary === "string" ? raw.summary : "",
    binding: typeof raw.binding === "string" ? raw.binding : "",
    keywords: Array.isArray(raw.keywords)
      ? raw.keywords.map((word) => String(word))
      : [],
    requires: Array.isArray(raw.requires)
      ? raw.requires.map((capability) => parseCapability(capability))
      : [],
    icon: typeof raw.icon === "string" ? raw.icon : "",
    priority: typeof raw.priority === "number" ? raw.priority : 0,
    hidden: raw.hidden === true,
    danger: raw.danger === true,
  });
}

export function commandToWire(spec: CommandSpec): Record<string, unknown> {
  return {
    id: spec.id,
    title: spec.title,
    category: spec.category,
    summary: spec.summary,
    binding: spec.binding,
    keywords: [...spec.keywords],
    requires: [...spec.requires],
    icon: spec.icon,
    priority: spec.priority,
    hidden: spec.hidden,
    danger: spec.danger,
  };
}

export class CommandRegistry extends Registry<CommandSpec> {
  private readonly handlers = new Map<string, (data?: unknown) => unknown>();

  protected validateValue(id: string, value: CommandSpec): ValidationIssue[] {
    const issues: ValidationIssue[] = [];
    if (id.length === 0) {
      issues.push(
        validationIssue("blank_id", "Command id cannot be blank", "id"),
      );
    }
    if (value.title.length === 0) {
      issues.push(
        validationIssue(
          "blank_title",
          "Command title cannot be blank",
          "title",
        ),
      );
    }
    if (value.binding.length > 0 && parseBinding(value.binding) === null) {
      issues.push(
        validationIssue(
          "invalid_binding",
          "Binding cannot be parsed",
          "binding",
        ),
      );
    }
    return issues;
  }

  addCommand(value: CommandSpec, replace = false): CommandSpec {
    const normalized = normalizeCommand(value);
    return super.register(normalized.id, normalized, replace);
  }

  putCommand(value: CommandSpec): CommandSpec {
    return this.addCommand(value, true);
  }

  getCommand(id: string): CommandSpec | undefined {
    return this.get(id);
  }

  registerMany(specs: readonly CommandSpec[], replace = false): CommandSpec[] {
    return specs.map((spec) => this.addCommand(spec, replace));
  }

  registerHandler(id: string, handler: (data?: unknown) => unknown): void {
    if (!this.has(id)) {
      throw new RegistryError("missing_id", `Unknown command: ${id}`);
    }
    this.handlers.set(id, handler);
  }

  hasHandler(id: string): boolean {
    return this.handlers.has(id);
  }

  score(spec: CommandSpec, query: string): CommandMatch {
    const title = fuzzyScore(query, spec.title);
    const id = fuzzyScore(query, spec.id);
    const keywords = spec.keywords.reduce(
      (best, keyword) => Math.max(best, fuzzyScore(query, keyword).score),
      0,
    );
    const category = fuzzyScore(query, spec.category).score;
    const score = Math.max(title.score, id.score, keywords, category);
    const reasons: string[] = [];
    if (title.score > 0) reasons.push("title");
    if (id.score > 0) reasons.push("id");
    if (keywords > 0) reasons.push("keyword");
    if (category > 0) reasons.push("category");
    return { spec, score, reasons };
  }

  search(query: string, options: CommandSearchOptions = {}): CommandMatch[] {
    const granted = options.granted ?? [...CAPABILITIES];
    const includeHidden = options.includeHidden ?? false;
    const limit = Math.max(0, Math.floor(options.limit ?? 20));
    const matches = this.values()
      .filter((spec) => includeHidden || !spec.hidden)
      .filter(
        (spec) =>
          options.category === undefined || spec.category === options.category,
      )
      .filter((spec) => commandAllows(spec, granted))
      .map((spec) => this.score(spec, query))
      .filter((match) => match.score > 0);
    return matches
      .sort(
        (left, right) =>
          right.score - left.score ||
          right.spec.priority - left.spec.priority ||
          left.spec.id.localeCompare(right.spec.id),
      )
      .slice(0, limit);
  }

  rank(query: string, granted: readonly CapabilityType[]): CommandSpec[] {
    return this.search(query, { granted }).map((match) => match.spec);
  }

  suggest(query: string, limit = 5): string[] {
    return this.search(query, { limit }).map((match) => match.spec.title);
  }

  findByBinding(
    binding: string,
    granted: readonly CapabilityType[] = [...CAPABILITIES],
  ): CommandSpec | undefined {
    return this.values().find(
      (spec) =>
        bindingsMatch(spec.binding, binding) && commandAllows(spec, granted),
    );
  }

  conflicts(): CommandConflict[] {
    const conflicts: CommandConflict[] = [];
    const specs = this.values();
    for (let index = 0; index < specs.length; index += 1) {
      for (let other = index + 1; other < specs.length; other += 1) {
        const first = specs[index];
        const second = specs[other];
        if (
          first.binding.length > 0 &&
          bindingsMatch(first.binding, second.binding)
        ) {
          conflicts.push({
            binding: first.binding,
            first: first.id,
            second: second.id,
          });
        }
      }
    }
    return conflicts;
  }

  group(
    specs: readonly CommandSpec[] = this.values(),
  ): Map<string, CommandSpec[]> {
    const groups = new Map<string, CommandSpec[]>();
    for (const spec of specs) {
      const bucket = groups.get(spec.category) ?? [];
      bucket.push(spec);
      groups.set(spec.category, bucket);
    }
    return new Map(
      [...groups.entries()].sort(([left], [right]) =>
        left.localeCompare(right),
      ),
    );
  }

  hiddenCommands(): CommandSpec[] {
    return this.filter((spec) => spec.hidden);
  }

  dangerous(): CommandSpec[] {
    return this.filter((spec) => spec.danger);
  }

  forCapability(capability: CapabilityType): CommandSpec[] {
    return this.filter((spec) => spec.requires.includes(capability));
  }

  searchable(spec: CommandSpec): string {
    return commandSearchText(spec);
  }

  dispatch(
    id: string,
    granted: readonly CapabilityType[] = [...CAPABILITIES],
    data?: unknown,
  ): CommandResult {
    const spec = this.get(id);
    if (spec === undefined) {
      return {
        commandId: id,
        status: "missing" as CommandStatus,
        reason: "unknown command",
        data: null,
      };
    }
    if (!commandAllows(spec, granted)) {
      return {
        commandId: id,
        status: "denied" as CommandStatus,
        reason: "missing capability",
        data: null,
      };
    }
    const handler = this.handlers.get(id);
    if (handler === undefined) {
      return {
        commandId: id,
        status: "failed" as CommandStatus,
        reason: "no handler",
        data: null,
      };
    }
    try {
      return {
        commandId: id,
        status: "ok" as CommandStatus,
        reason: "",
        data: handler(data),
      };
    } catch (error) {
      return {
        commandId: id,
        status: "failed" as CommandStatus,
        reason: error instanceof Error ? error.message : String(error),
        data: null,
      };
    }
  }

  snapshotCommands(): CommandSpec[] {
    return this.values().map((spec) => ({ ...spec }));
  }

  restoreCommands(specs: readonly CommandSpec[]): void {
    this.clear();
    for (const spec of specs) this.addCommand(spec);
  }
}

export const BUILTIN_ROLES: Record<string, readonly CapabilityType[]> = {
  viewer: [Capability.READ],
  editor: [Capability.READ, Capability.WRITE],
  analyst: [Capability.READ, Capability.EXPORT, Capability.GRAPH],
  operator: [Capability.READ, Capability.AUTOMATION, Capability.VAULT],
  admin: [...CAPABILITIES],
};

function normalizePrincipal(principal: string): string {
  const trimmed = principal.trim();
  if (trimmed.length === 0) {
    throw new RegistryError("blank_principal", "Principal cannot be blank");
  }
  return trimmed;
}

export class CapabilityRegistry {
  private readonly grants = new Map<string, Set<CapabilityType>>();
  private readonly roles = new Map<string, Set<CapabilityType>>();
  private readonly memberships = new Map<string, Set<string>>();
  private readonly denials = new Map<string, Set<CapabilityType>>();

  constructor() {
    for (const [name, capabilities] of Object.entries(BUILTIN_ROLES)) {
      this.defineRole(name, capabilities);
    }
  }

  defineRole(name: string, capabilities: readonly CapabilityType[]): void {
    const trimmed = normalizePrincipal(name);
    this.roles.set(
      trimmed,
      new Set(capabilities.map((capability) => parseCapability(capability))),
    );
  }

  deleteRole(name: string): boolean {
    const deleted = this.roles.delete(normalizePrincipal(name));
    for (const members of this.memberships.values()) members.delete(name);
    return deleted;
  }

  roleNames(): string[] {
    return [...this.roles.keys()].sort();
  }

  roleCapabilities(name: string): CapabilityType[] {
    return [...(this.roles.get(normalizePrincipal(name)) ?? [])].sort();
  }

  assignRole(principal: string, role: string): void {
    const normalized = normalizePrincipal(principal);
    if (!this.roles.has(role)) {
      throw new RegistryError("unknown_role", `Unknown role: ${role}`);
    }
    const members = this.memberships.get(normalized) ?? new Set<string>();
    members.add(role);
    this.memberships.set(normalized, members);
  }

  unassignRole(principal: string, role: string): boolean {
    const members = this.memberships.get(normalizePrincipal(principal));
    if (members === undefined) return false;
    const removed = members.delete(role);
    if (members.size === 0) {
      this.memberships.delete(normalizePrincipal(principal));
    }
    return removed;
  }

  rolesFor(principal: string): string[] {
    return [
      ...(this.memberships.get(normalizePrincipal(principal)) ?? []),
    ].sort();
  }

  grant(principal: string, capability: CapabilityType | string): void {
    const normalized = normalizePrincipal(principal);
    const grants = this.grants.get(normalized) ?? new Set<CapabilityType>();
    grants.add(parseCapability(capability));
    this.grants.set(normalized, grants);
  }

  grantMany(principal: string, capabilities: readonly CapabilityType[]): void {
    for (const capability of capabilities) this.grant(principal, capability);
  }

  revoke(principal: string, capability: CapabilityType | string): boolean {
    const normalized = normalizePrincipal(principal);
    const grants = this.grants.get(normalized);
    if (grants === undefined) return false;
    const removed = grants.delete(parseCapability(capability));
    if (grants.size === 0) this.grants.delete(normalized);
    return removed;
  }

  deny(principal: string, capability: CapabilityType | string): void {
    const normalized = normalizePrincipal(principal);
    const denied = this.denials.get(normalized) ?? new Set<CapabilityType>();
    denied.add(parseCapability(capability));
    this.denials.set(normalized, denied);
  }

  undeny(principal: string, capability: CapabilityType | string): boolean {
    const normalized = normalizePrincipal(principal);
    const denied = this.denials.get(normalized);
    if (denied === undefined) return false;
    const removed = denied.delete(parseCapability(capability));
    if (denied.size === 0) this.denials.delete(normalized);
    return removed;
  }

  effective(principal: string): CapabilityType[] {
    const normalized = normalizePrincipal(principal);
    const granted = new Set(this.grants.get(normalized) ?? []);
    for (const role of this.memberships.get(normalized) ?? []) {
      for (const capability of this.roles.get(role) ?? []) {
        granted.add(capability);
      }
    }
    for (const capability of this.denials.get(normalized) ?? []) {
      granted.delete(capability);
    }
    return [...granted].sort((left, right) => left.localeCompare(right));
  }

  has(principal: string, capability: CapabilityType | string): boolean {
    return this.effective(principal).includes(parseCapability(capability));
  }

  hasAll(principal: string, capabilities: readonly CapabilityType[]): boolean {
    const effective = new Set(this.effective(principal));
    return capabilities.every((capability) => effective.has(capability));
  }

  hasAny(principal: string, capabilities: readonly CapabilityType[]): boolean {
    const effective = new Set(this.effective(principal));
    return capabilities.some((capability) => effective.has(capability));
  }

  missing(
    principal: string,
    required: readonly CapabilityType[],
  ): CapabilityType[] {
    const effective = new Set(this.effective(principal));
    return required.filter((capability) => !effective.has(capability));
  }

  can(principal: string, capability: CapabilityType | string): boolean {
    return this.has(principal, capability);
  }

  principals(): string[] {
    return [
      ...new Set([
        ...this.grants.keys(),
        ...this.memberships.keys(),
        ...this.denials.keys(),
      ]),
    ].sort();
  }

  principalsWith(capability: CapabilityType): string[] {
    return this.principals().filter((principal) =>
      this.has(principal, capability),
    );
  }

  snapshot(): CapabilitySnapshot {
    const serialize = (
      map: Map<string, Set<string>>,
    ): Record<string, string[]> => {
      const result: Record<string, string[]> = {};
      for (const [key, values] of map) result[key] = [...values].sort();
      return result;
    };
    return {
      grants: serialize(this.grants),
      roles: serialize(this.roles),
      memberships: serialize(this.memberships),
      denials: serialize(this.denials),
    };
  }

  restore(snapshot: CapabilitySnapshot): void {
    this.grants.clear();
    this.roles.clear();
    this.memberships.clear();
    this.denials.clear();
    const load = (
      source: Record<string, string[]>,
      target: Map<string, Set<CapabilityType>>,
      parse: (value: string) => CapabilityType,
    ): void => {
      for (const [key, values] of Object.entries(source)) {
        target.set(key, new Set(values.map(parse)));
      }
    };
    load(snapshot.grants, this.grants, parseCapability);
    load(snapshot.roles, this.roles, parseCapability);
    load(snapshot.denials, this.denials, parseCapability);
    for (const [key, values] of Object.entries(snapshot.memberships)) {
      this.memberships.set(key, new Set(values));
    }
  }

  describe(principal: string): string {
    const capabilities = this.effective(principal);
    const roles = this.rolesFor(principal);
    return `${principal}: ${capabilities.join(", ") || "none"}${roles.length ? ` [${roles.join(", ")}]` : ""}`;
  }
}

export function capabilityLabel(capability: CapabilityType): string {
  const labels: Record<CapabilityType, string> = {
    [Capability.READ]: "Read",
    [Capability.WRITE]: "Write",
    [Capability.EXPORT]: "Export",
    [Capability.VAULT]: "Vault",
    [Capability.AUTOMATION]: "Automation",
    [Capability.GRAPH]: "Graph",
    [Capability.ADMIN]: "Admin",
  };
  return labels[capability];
}

export function formatCapabilities(
  capabilities: readonly CapabilityType[],
): string {
  return capabilities.map(capabilityLabel).join(" · ");
}

export function allCapabilities(): CapabilityType[] {
  return [...CAPABILITIES];
}

export function rankedMatches(
  matches: readonly CommandMatch[],
): CommandMatch[] {
  return [...matches].sort(
    (left, right) =>
      right.score - left.score ||
      right.spec.priority - left.spec.priority ||
      left.spec.id.localeCompare(right.spec.id),
  );
}

export function mergeCapabilities(
  ...groups: readonly (readonly CapabilityType[])[]
): CapabilityType[] {
  return parseCapabilities(groups.flat());
}

export function isCapabilityGranted(
  granted: readonly CapabilityType[],
  required: CapabilityType,
): boolean {
  return granted.includes(required) || isCapability(required);
}
