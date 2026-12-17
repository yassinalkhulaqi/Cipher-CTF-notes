import { AdapterManifest } from "./types";
import { manifestFromWire } from "./manifest";

export function markdownExporterManifest(): AdapterManifest {
  return manifestFromWire({
    id: "markdown-exporter",
    name: "Markdown exporter",
    version: "1.0.0",
    description: "Render a note as a portable Markdown document.",
    capabilities: ["read", "export"],
    input_schema: {
      name: "markdown_input",
      fields: [
        { name: "title", field_type: "string", required: true },
        { name: "body", field_type: "text" },
        { name: "tags", field_type: "json" },
      ],
    },
    output_schema: {
      name: "markdown_output",
      fields: [
        { name: "markdown", field_type: "text", required: true },
        { name: "line_count", field_type: "integer", required: true },
        { name: "tag_count", field_type: "integer", required: true },
      ],
    },
    config_fields: [
      {
        name: "heading",
        field_type: "enum",
        choices: ["h1", "h2"],
        default: "h1",
        description: "Title heading level",
      },
      {
        name: "include_tags",
        field_type: "boolean",
        default: true,
        description: "Append a tag line",
      },
    ],
    commands: [
      {
        id: "export",
        name: "Export note",
        summary: "Render one note as Markdown",
        requires: ["read", "export"],
      },
    ],
    tags: ["export", "markdown"],
  });
}

export function jsonTransformerManifest(): AdapterManifest {
  return manifestFromWire({
    id: "json-transformer",
    name: "JSON transformer",
    version: "1.2.0",
    description: "Apply deterministic key transformations to JSON documents.",
    capabilities: ["read", "write"],
    input_schema: {
      name: "json_input",
      fields: [
        { name: "document", field_type: "json", required: true },
        {
          name: "operation",
          field_type: "enum",
          required: true,
          choices: ["sort_keys", "uppercase_keys", "compact"],
        },
      ],
    },
    output_schema: {
      name: "json_output",
      fields: [
        { name: "result", field_type: "json", required: true },
        { name: "changed_keys", field_type: "integer", required: true },
      ],
    },
    config_fields: [
      {
        name: "indent",
        field_type: "integer",
        default: 0,
        minimum: 0,
        maximum: 8,
        description: "Indentation for compact=false rendering",
      },
    ],
    commands: [
      {
        id: "transform",
        name: "Transform document",
        summary: "Rewrite JSON keys deterministically",
        requires: ["read", "write"],
      },
    ],
    tags: ["transform", "json"],
  });
}

export function csvImporterManifest(): AdapterManifest {
  return manifestFromWire({
    id: "csv-importer",
    name: "CSV importer",
    version: "1.1.0",
    description: "Parse CSV text into structured rows for notes.",
    capabilities: ["read", "import"],
    input_schema: {
      name: "csv_input",
      fields: [
        { name: "csv", field_type: "text", required: true },
        { name: "has_header", field_type: "boolean" },
      ],
    },
    output_schema: {
      name: "csv_output",
      fields: [
        { name: "rows", field_type: "json", required: true },
        { name: "column_count", field_type: "integer", required: true },
        { name: "row_count", field_type: "integer", required: true },
      ],
    },
    config_fields: [
      { name: "delimiter", field_type: "string", default: "," },
      { name: "skip_empty", field_type: "boolean", default: true },
    ],
    commands: [
      {
        id: "import",
        name: "Import CSV",
        summary: "Parse CSV text into rows",
        requires: ["read", "import"],
      },
    ],
    tags: ["import", "csv"],
  });
}

export function demoManifests(): AdapterManifest[] {
  return [
    markdownExporterManifest(),
    jsonTransformerManifest(),
    csvImporterManifest(),
  ];
}

export function secretDemoManifest(): AdapterManifest {
  return manifestFromWire({
    id: "webhook-notifier",
    name: "Webhook notifier",
    version: "0.9.0",
    description: "Dry-run a webhook payload without leaving the machine.",
    capabilities: ["read", "write"],
    input_schema: {
      name: "notify_input",
      fields: [{ name: "message", field_type: "string", required: true }],
    },
    output_schema: {
      name: "notify_output",
      fields: [{ name: "preview", field_type: "string", required: true }],
    },
    config_fields: [
      {
        name: "token",
        field_type: "secret",
        required: true,
        description: "Endpoint token, kept in memory only",
      },
      {
        name: "endpoint",
        field_type: "string",
        default: "https://example.invalid/hook",
      },
    ],
    commands: [
      {
        id: "preview",
        name: "Preview payload",
        requires: ["read"],
      },
    ],
    tags: ["notify"],
  });
}

export function examplePayload(
  adapterId: string,
  commandId: string,
): Record<string, unknown> {
  if (adapterId === "markdown-exporter" && commandId === "export") {
    return {
      title: "Sample note",
      body: "Body text",
      tags: ["demo", "export"],
    };
  }
  if (adapterId === "json-transformer" && commandId === "transform") {
    return { document: { beta: 2, alpha: 1 }, operation: "sort_keys" };
  }
  if (adapterId === "csv-importer" && commandId === "import") {
    return { csv: "name,score\nada,10\ngrace,20\n", has_header: true };
  }
  if (adapterId === "webhook-notifier" && commandId === "preview") {
    return { message: "hello" };
  }
  return {};
}
