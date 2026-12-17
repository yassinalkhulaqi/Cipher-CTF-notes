/**
 * Declarative note templates and their expansion into drafts.
 *
 * Templates are pure data: `{placeholder}` substitution draws from a closed
 * value map built from the item, never from an expression language. The
 * built-in catalog mirrors the Python one so a draft previewed in the browser
 * matches what the backend would produce.
 */

import { sha256Hex } from "./digest";
import { parseCredentialLine } from "./parse";
import {
  CaptureKind,
  MAX_TITLE_LENGTH,
  canonicalJson,
  normalizeTags,
  truncateText,
  type CaptureItem,
  type ExpansionResult,
  type NoteDraft,
  type NoteTemplate,
  type TemplateSection,
  type ValidationIssue,
} from "./types";

export const ISSUE_UNKNOWN_PLACEHOLDER = "unknown_placeholder";
export const ISSUE_INVALID_TAG = "invalid_tag";
export const ISSUE_MISSING_FIELD = "missing_field";
export const ISSUE_KIND_MISMATCH = "kind_mismatch";
export const ISSUE_EMPTY_DRAFT = "empty_draft";

const PLACEHOLDER = /\{([a-z0-9_.]+)\}/g;

function section(
  label: string,
  field: string,
  required = false,
): TemplateSection {
  return { label, field, required };
}

export const BUILTIN_TEMPLATES: readonly NoteTemplate[] = [
  {
    id: "url.note",
    name: "URL note",
    kind: CaptureKind.URL,
    title: "URL: {host}",
    tags: ["capture", "url", "host:{host}"],
    sections: [
      section("Target", "url", true),
      section("Scheme", "scheme"),
      section("Host", "host"),
      section("Port", "port"),
      section("Path", "path"),
      section("Query", "query"),
      section("Fragment", "fragment"),
    ],
    description: "Record a captured URL with its decomposed parts.",
  },
  {
    id: "flag.note",
    name: "Flag note",
    kind: CaptureKind.FLAG,
    title: "Flag: {prefix}",
    tags: ["capture", "flag", "ctf"],
    sections: [
      section("Flag", "text", true),
      section("Prefix", "prefix"),
      section("Body", "body"),
      section("Valid", "valid"),
      section("Issue", "issue"),
    ],
    description: "Record a CTF flag token and its validation outcome.",
  },
  {
    id: "hash.note",
    name: "Hash note",
    kind: CaptureKind.HASH,
    title: "Hash: {algorithm} {short}",
    tags: ["capture", "hash", "{algorithm}"],
    sections: [
      section("Digest", "value", true),
      section("Algorithm", "algorithm"),
      section("Short", "short"),
    ],
    description: "Record a hex digest with its inferred algorithm.",
  },
  {
    id: "ip.note",
    name: "IP note",
    kind: CaptureKind.IP,
    title: "IP: {address}",
    tags: ["capture", "ip", "scope:{scope}"],
    sections: [
      section("Address", "address", true),
      section("Version", "version"),
      section("Scope", "scope"),
    ],
    description: "Record an addressed host and its scope classification.",
  },
  {
    id: "code.note",
    name: "Code note",
    kind: CaptureKind.CODE,
    title: "Snippet: {language}",
    tags: ["capture", "code"],
    sections: [
      section("Code", "text", true),
      section("Language", "language"),
      section("Lines", "lines"),
    ],
    description: "Record a captured code block with its language.",
  },
  {
    id: "credential.note",
    name: "Credential note",
    kind: CaptureKind.CREDENTIAL,
    title: "Credential: {identity}",
    tags: ["capture", "credential"],
    sections: [
      section("Identity", "identity"),
      section("Secret", "secret_display", true),
      section("Source", "source"),
    ],
    description: "Record a credential pair with its secret masked by default.",
  },
  {
    id: "note.default",
    name: "Free note",
    kind: CaptureKind.NOTE,
    title: "{preview}",
    tags: ["capture", "note"],
    sections: [section("Note", "text", true)],
    description: "Record free text as a plain note.",
  },
];

export const DEFAULT_TEMPLATE_IDS: Readonly<Record<CaptureKind, string>> = {
  [CaptureKind.URL]: "url.note",
  [CaptureKind.FLAG]: "flag.note",
  [CaptureKind.HASH]: "hash.note",
  [CaptureKind.IP]: "ip.note",
  [CaptureKind.CODE]: "code.note",
  [CaptureKind.CREDENTIAL]: "credential.note",
  [CaptureKind.NOTE]: "note.default",
};

export function templateValues(item: CaptureItem): Record<string, string> {
  const values: Record<string, string> = {
    id: item.id,
    kind: item.kind,
    state: item.state,
    source: item.source,
    confidence: (item.score / 100).toFixed(2),
    preview: truncateText(item.text.replace(/\s+/g, " ").trim(), 160),
    text: item.text,
    tags: item.tags.join(", "),
    fingerprint: item.fingerprint,
    "fingerprint.short": item.fingerprint.slice(0, 12),
    secret_display: item.metadata["masked"] ?? "***",
    ...item.metadata,
  };
  if (!values["identity"]) values["identity"] = "unknown";
  return values;
}

export interface RenderResult {
  readonly text: string;
  readonly issues: readonly ValidationIssue[];
}

export function renderPattern(
  pattern: string,
  values: Readonly<Record<string, string>>,
): RenderResult {
  const issues: ValidationIssue[] = [];
  const text = pattern.replace(PLACEHOLDER, (_match, name: string) => {
    if (Object.prototype.hasOwnProperty.call(values, name)) return values[name];
    issues.push({
      code: ISSUE_UNKNOWN_PLACEHOLDER,
      message: `Unknown placeholder: ${name}`,
      path: name,
    });
    return "";
  });
  return { text, issues };
}

export interface ExpandOptions {
  readonly includeSecret?: boolean;
}

export function expandTemplate(
  template: NoteTemplate,
  item: CaptureItem,
  options: ExpandOptions = {},
): ExpansionResult {
  if (template.kind !== null && template.kind !== item.kind) {
    return {
      draft: null,
      issues: [
        {
          code: ISSUE_KIND_MISMATCH,
          message: `Template ${template.id} does not apply to ${item.kind}`,
          path: "kind",
        },
      ],
    };
  }
  const values = templateValues(item);
  if (options.includeSecret && item.kind === CaptureKind.CREDENTIAL) {
    const pairs = parseCredentialLine(item.text);
    if (pairs.length) values["secret_display"] = pairs[0].secret;
  }
  const title = renderPattern(template.title, values);
  const issues: ValidationIssue[] = [...title.issues];
  const tags: string[] = [];
  for (const pattern of template.tags) {
    const rendered = renderPattern(pattern, values);
    issues.push(...rendered.issues);
    const normalized = normalizeTags([rendered.text]);
    if (normalized.length !== 1) {
      issues.push({
        code: ISSUE_INVALID_TAG,
        message: `Invalid tag: ${rendered.text}`,
        path: pattern,
      });
    } else {
      tags.push(normalized[0]);
    }
  }
  const blocks: string[] = [];
  for (const entry of template.sections) {
    const value = values[entry.field] ?? "";
    if (!value) {
      if (entry.required) {
        issues.push({
          code: ISSUE_MISSING_FIELD,
          message: `Missing template field: ${entry.field}`,
          path: entry.field,
        });
      }
      continue;
    }
    blocks.push(`## ${entry.label}\n\n${value}`);
  }
  if (!blocks.length) {
    issues.push({
      code: ISSUE_EMPTY_DRAFT,
      message: "Template produced an empty body",
      path: "body",
    });
  }
  if (issues.length) return { draft: null, issues };
  const workingTitle =
    truncateText(title.text.trim(), MAX_TITLE_LENGTH) ||
    truncateText(item.text.replace(/\s+/g, " ").trim(), 120);
  const payload = {
    title: workingTitle,
    body: blocks.join("\n\n"),
    tags,
    kind: item.kind,
    template_id: template.id,
  };
  const draft: NoteDraft = {
    title: payload.title,
    body: payload.body,
    tags: payload.tags,
    kind: payload.kind,
    templateId: payload.template_id,
    checksum: sha256Hex(canonicalJson(payload)),
  };
  return { draft, issues: [] };
}

export class TemplateCatalog {
  private readonly templates = new Map<string, NoteTemplate>();

  constructor(templates: readonly NoteTemplate[] = BUILTIN_TEMPLATES) {
    for (const template of templates) this.templates.set(template.id, template);
  }

  get size(): number {
    return this.templates.size;
  }

  register(template: NoteTemplate, replace = false): NoteTemplate {
    if (this.templates.has(template.id) && !replace) {
      throw new Error(`Template already registered: ${template.id}`);
    }
    this.templates.set(template.id, template);
    return template;
  }

  get(id: string): NoteTemplate | null {
    return this.templates.get(id) ?? null;
  }

  require(id: string): NoteTemplate {
    const template = this.get(id);
    if (!template) throw new Error(`Unknown template: ${id}`);
    return template;
  }

  all(): NoteTemplate[] {
    return [...this.templates.values()].sort((left, right) =>
      left.id < right.id ? -1 : left.id > right.id ? 1 : 0,
    );
  }

  ids(): string[] {
    return this.all().map((template) => template.id);
  }

  forKind(kind: CaptureKind): NoteTemplate[] {
    return this.all().filter(
      (template) => template.kind === null || template.kind === kind,
    );
  }

  defaultFor(kind: CaptureKind): NoteTemplate | null {
    const preferred = DEFAULT_TEMPLATE_IDS[kind];
    const template = this.get(preferred);
    if (template) return template;
    return this.forKind(kind)[0] ?? null;
  }
}

const DEFAULT_CATALOG = new TemplateCatalog();

export function defaultTemplateFor(kind: CaptureKind): NoteTemplate | null {
  return DEFAULT_CATALOG.defaultFor(kind);
}

export function templateFor(id: string): NoteTemplate | null {
  return DEFAULT_CATALOG.get(id);
}
