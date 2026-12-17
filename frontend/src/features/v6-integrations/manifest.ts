import {
  AdapterCapability,
  CAPABILITIES,
  ConfigField,
  FieldType,
  MAX_CAPABILITIES,
  MAX_CHOICES,
  MAX_COMMANDS,
  MAX_CONFIG_FIELDS,
  MAX_DESCRIPTION_LENGTH,
  MAX_NAME_LENGTH,
  MAX_SCHEMA_FIELDS,
  MAX_TAGS,
  MAX_TEXT_VALUE,
  PROTOCOL_VERSION,
  SchemaField,
  SchemaSpec,
  AdapterCommand,
  AdapterManifest,
  ValidationIssue,
  capabilityRank,
  describeVersionRange,
  fieldIsSecret,
  isAdapterId,
  isCapability,
  isCommandId,
  isFieldName,
  isFieldType,
  normalizeVersionRange,
  parseFieldType,
  parseSemanticVersion,
  sortCapabilities,
  stableChecksum,
  validationIssue,
  versionRangeContains,
} from "./types";

export const CODE_INVALID_TYPE = "invalid_type";
export const CODE_INVALID_VALUE = "invalid_value";
export const CODE_INVALID_ID = "invalid_id";
export const CODE_INVALID_NAME = "invalid_name";
export const CODE_INVALID_VERSION = "invalid_version";
export const CODE_INVALID_VERSION_RANGE = "invalid_version_range";
export const CODE_INCOMPATIBLE_VERSION = "incompatible_version";
export const CODE_INVALID_CAPABILITY = "invalid_capability";
export const CODE_CAPABILITY_NOT_ALLOWED = "capability_not_allowed";
export const CODE_MISSING_FIELD = "missing_field";
export const CODE_UNKNOWN_FIELD = "unknown_field";
export const CODE_DUPLICATE = "duplicate";
export const CODE_TOO_MANY = "too_many";
export const CODE_TOO_LONG = "too_long";
export const CODE_OUT_OF_RANGE = "out_of_range";
export const CODE_NOT_IN_CHOICES = "not_in_choices";
export const CODE_SECRET_DEFAULT = "secret_default";

const MANIFEST_KEYS = new Set([
  "id",
  "name",
  "version",
  "description",
  "capabilities",
  "input_schema",
  "output_schema",
  "config_fields",
  "commands",
  "protocol_range",
  "tags",
]);

function issue(code: string, message: string, path: string): ValidationIssue {
  return validationIssue(code, message, path);
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function asUnknownArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

export function validateSchemaField(
  raw: unknown,
  path = "field",
  allowSecret = true,
): ValidationIssue[] {
  const record = asRecord(raw);
  if (record === null) {
    return [issue(CODE_INVALID_TYPE, "Field must be an object", path)];
  }
  const issues: ValidationIssue[] = [];
  if (!isFieldName(record.name)) {
    issues.push(
      issue(
        CODE_INVALID_NAME,
        "Field names start with a lowercase letter and use snake_case",
        `${path}.name`,
      ),
    );
  }
  if (!isFieldType(record.field_type)) {
    issues.push(
      issue(CODE_INVALID_VALUE, "Unknown field type", `${path}.field_type`),
    );
  } else if (record.field_type === FieldType.SECRET && !allowSecret) {
    issues.push(
      issue(
        CODE_CAPABILITY_NOT_ALLOWED,
        "Secret fields are not allowed in this schema",
        `${path}.field_type`,
      ),
    );
  }
  const choices = asUnknownArray(record.choices);
  if (record.field_type === FieldType.ENUM && choices.length === 0) {
    issues.push(
      issue(
        CODE_MISSING_FIELD,
        "Enum fields require choices",
        `${path}.choices`,
      ),
    );
  }
  if (choices.length > MAX_CHOICES) {
    issues.push(
      issue(CODE_TOO_MANY, `At most ${MAX_CHOICES} choices`, `${path}.choices`),
    );
  }
  if (new Set(choices).size !== choices.length) {
    issues.push(
      issue(CODE_DUPLICATE, "Choices must be unique", `${path}.choices`),
    );
  }
  issues.push(...validateBounds(record, path));
  return issues;
}

function validateBounds(
  record: Record<string, unknown>,
  path: string,
): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  const minimum = record.minimum;
  const maximum = record.maximum;
  for (const [label, value] of [
    ["minimum", minimum],
    ["maximum", maximum],
  ] as const) {
    if (
      value !== undefined &&
      value !== null &&
      (typeof value !== "number" || !Number.isFinite(value))
    ) {
      issues.push(
        issue(CODE_INVALID_TYPE, "Bound must be a number", `${path}.${label}`),
      );
    }
  }
  if (
    typeof minimum === "number" &&
    typeof maximum === "number" &&
    minimum > maximum
  ) {
    issues.push(
      issue(CODE_INVALID_VALUE, "Minimum exceeds maximum", `${path}.minimum`),
    );
  }
  return issues;
}

export function validateSchemaSpec(
  raw: unknown,
  path = "schema",
  allowSecret = true,
): ValidationIssue[] {
  const record = asRecord(raw);
  if (record === null) {
    return [issue(CODE_INVALID_TYPE, "Schema must be an object", path)];
  }
  const issues: ValidationIssue[] = [];
  if (typeof record.name !== "string" || record.name.trim().length === 0) {
    issues.push(
      issue(CODE_MISSING_FIELD, "Schema name is required", `${path}.name`),
    );
  }
  const fields = asUnknownArray(record.fields);
  if (!Array.isArray(record.fields) && record.fields !== undefined) {
    issues.push(
      issue(CODE_INVALID_TYPE, "Fields must be an array", `${path}.fields`),
    );
    return issues;
  }
  if (fields.length > MAX_SCHEMA_FIELDS) {
    issues.push(
      issue(
        CODE_TOO_MANY,
        `At most ${MAX_SCHEMA_FIELDS} fields`,
        `${path}.fields`,
      ),
    );
  }
  const seen = new Set<string>();
  fields.forEach((entry, index) => {
    const child = `${path}.fields[${index}]`;
    issues.push(...validateSchemaField(entry, child, allowSecret));
    const name = asRecord(entry)?.name;
    if (typeof name === "string") {
      if (seen.has(name)) {
        issues.push(issue(CODE_DUPLICATE, `Duplicate field: ${name}`, child));
      }
      seen.add(name);
    }
  });
  return issues;
}

export function validateConfigField(
  raw: unknown,
  path = "config_field",
): ValidationIssue[] {
  const record = asRecord(raw);
  if (record === null) {
    return [issue(CODE_INVALID_TYPE, "Config field must be an object", path)];
  }
  const issues: ValidationIssue[] = [];
  if (!isFieldName(record.name)) {
    issues.push(
      issue(CODE_INVALID_NAME, "Invalid config field name", `${path}.name`),
    );
  }
  if (!isFieldType(record.field_type)) {
    issues.push(
      issue(CODE_INVALID_VALUE, "Unknown field type", `${path}.field_type`),
    );
  }
  const secret =
    record.secret === true || record.field_type === FieldType.SECRET;
  if (
    secret &&
    record.default !== undefined &&
    record.default !== null &&
    record.default !== ""
  ) {
    issues.push(
      issue(
        CODE_SECRET_DEFAULT,
        "Secret fields cannot declare a default",
        `${path}.default`,
      ),
    );
  }
  if (
    record.field_type === FieldType.ENUM &&
    asUnknownArray(record.choices).length === 0
  ) {
    issues.push(
      issue(
        CODE_MISSING_FIELD,
        "Enum fields require choices",
        `${path}.choices`,
      ),
    );
  }
  issues.push(...validateBounds(record, path));
  return issues;
}

export function validateCommand(
  raw: unknown,
  path = "command",
  manifestCapabilities: readonly AdapterCapability[] = [],
): ValidationIssue[] {
  const record = asRecord(raw);
  if (record === null) {
    return [issue(CODE_INVALID_TYPE, "Command must be an object", path)];
  }
  const issues: ValidationIssue[] = [];
  if (!isCommandId(record.id)) {
    issues.push(issue(CODE_INVALID_ID, "Invalid command id", `${path}.id`));
  }
  if (typeof record.name !== "string" || record.name.trim().length === 0) {
    issues.push(
      issue(CODE_MISSING_FIELD, "Command name is required", `${path}.name`),
    );
  }
  if (record.input_schema !== undefined && record.input_schema !== null) {
    issues.push(
      ...validateSchemaSpec(record.input_schema, `${path}.input_schema`),
    );
  }
  if (record.output_schema !== undefined && record.output_schema !== null) {
    issues.push(
      ...validateSchemaSpec(
        record.output_schema,
        `${path}.output_schema`,
        false,
      ),
    );
  }
  asUnknownArray(record.requires).forEach((entry, index) => {
    if (!isCapability(entry)) {
      issues.push(
        issue(
          CODE_INVALID_CAPABILITY,
          `Unknown capability: ${String(entry)}`,
          `${path}.requires[${index}]`,
        ),
      );
      return;
    }
    if (!manifestCapabilities.includes(entry)) {
      issues.push(
        issue(
          CODE_CAPABILITY_NOT_ALLOWED,
          `Command requires undeclared capability: ${entry}`,
          `${path}.requires[${index}]`,
        ),
      );
    }
  });
  return issues;
}

export function validateManifest(raw: unknown): ValidationIssue[] {
  const record = asRecord(raw);
  if (record === null) {
    return [issue(CODE_INVALID_TYPE, "Manifest must be an object", "manifest")];
  }
  const issues: ValidationIssue[] = [];
  for (const key of Object.keys(record).sort()) {
    if (!MANIFEST_KEYS.has(key)) {
      issues.push(
        issue(CODE_UNKNOWN_FIELD, `Unknown field: ${key}`, `manifest.${key}`),
      );
    }
  }
  if (!isAdapterId(record.id)) {
    issues.push(issue(CODE_INVALID_ID, "Invalid adapter id", "manifest.id"));
  }
  if (typeof record.name !== "string" || record.name.trim().length === 0) {
    issues.push(
      issue(CODE_MISSING_FIELD, "Adapter name is required", "manifest.name"),
    );
  }
  try {
    parseSemanticVersion(record.version);
  } catch {
    issues.push(
      issue(
        CODE_INVALID_VERSION,
        "Version must be major.minor.patch",
        "manifest.version",
      ),
    );
  }
  const capabilities: AdapterCapability[] = [];
  asUnknownArray(record.capabilities).forEach((entry, index) => {
    if (!isCapability(entry)) {
      issues.push(
        issue(
          CODE_INVALID_CAPABILITY,
          `Unknown capability: ${String(entry)}`,
          `manifest.capabilities[${index}]`,
        ),
      );
      return;
    }
    if (capabilities.includes(entry)) {
      issues.push(
        issue(
          CODE_DUPLICATE,
          `Duplicate capability: ${entry}`,
          `manifest.capabilities[${index}]`,
        ),
      );
      return;
    }
    capabilities.push(entry);
  });
  if (capabilities.length > MAX_CAPABILITIES) {
    issues.push(
      issue(
        CODE_TOO_MANY,
        `At most ${MAX_CAPABILITIES} capabilities`,
        "manifest.capabilities",
      ),
    );
  }
  for (const [key, allowSecret] of [
    ["input_schema", true],
    ["output_schema", false],
  ] as const) {
    if (record[key] !== undefined) {
      issues.push(
        ...validateSchemaSpec(record[key], `manifest.${key}`, allowSecret),
      );
    }
  }
  const configFields = asUnknownArray(record.config_fields);
  if (configFields.length > MAX_CONFIG_FIELDS) {
    issues.push(
      issue(
        CODE_TOO_MANY,
        `At most ${MAX_CONFIG_FIELDS} config fields`,
        "manifest.config_fields",
      ),
    );
  }
  const configNames = new Set<string>();
  configFields.forEach((entry, index) => {
    const child = `manifest.config_fields[${index}]`;
    issues.push(...validateConfigField(entry, child));
    const name = asRecord(entry)?.name;
    if (typeof name === "string") {
      if (configNames.has(name)) {
        issues.push(
          issue(CODE_DUPLICATE, `Duplicate config field: ${name}`, child),
        );
      }
      configNames.add(name);
    }
  });
  const commands = asUnknownArray(record.commands);
  if (commands.length > MAX_COMMANDS) {
    issues.push(
      issue(
        CODE_TOO_MANY,
        `At most ${MAX_COMMANDS} commands`,
        "manifest.commands",
      ),
    );
  }
  const commandIds = new Set<string>();
  commands.forEach((entry, index) => {
    const child = `manifest.commands[${index}]`;
    issues.push(...validateCommand(entry, child, capabilities));
    const id = asRecord(entry)?.id;
    if (typeof id === "string") {
      if (commandIds.has(id)) {
        issues.push(issue(CODE_DUPLICATE, `Duplicate command: ${id}`, child));
      }
      commandIds.add(id);
    }
  });
  if (record.protocol_range !== undefined) {
    try {
      normalizeVersionRange(record.protocol_range);
    } catch (error) {
      issues.push(
        issue(
          CODE_INVALID_VERSION_RANGE,
          error instanceof Error ? error.message : "Invalid version range",
          "manifest.protocol_range",
        ),
      );
    }
  }
  const tags = asUnknownArray(record.tags);
  if (tags.length > MAX_TAGS) {
    issues.push(
      issue(CODE_TOO_MANY, `At most ${MAX_TAGS} tags`, "manifest.tags"),
    );
  }
  if (
    typeof record.description === "string" &&
    record.description.length > MAX_DESCRIPTION_LENGTH
  ) {
    issues.push(
      issue(CODE_TOO_LONG, "Description is too long", "manifest.description"),
    );
  }
  return issues;
}

export function validateCompatibility(
  manifest: AdapterManifest,
  protocol = PROTOCOL_VERSION,
): ValidationIssue[] {
  return versionRangeContains(manifest.protocolRange, protocol)
    ? []
    : [
        issue(
          CODE_INCOMPATIBLE_VERSION,
          `Adapter supports ${describeVersionRange(manifest.protocolRange)} but protocol is ${protocol}`,
          "manifest.protocol_range",
        ),
      ];
}

function parseSchemaField(raw: unknown): SchemaField {
  const record = asRecord(raw) ?? {};
  return {
    name: String(record.name ?? ""),
    fieldType: parseFieldType(record.field_type),
    required: record.required === true,
    description:
      typeof record.description === "string" ? record.description : "",
    choices: asUnknownArray(record.choices).map((entry) => String(entry)),
    minimum: typeof record.minimum === "number" ? record.minimum : null,
    maximum: typeof record.maximum === "number" ? record.maximum : null,
  };
}

export function parseSchemaSpec(
  raw: unknown,
  fallbackName: string,
): SchemaSpec {
  const record = asRecord(raw) ?? {};
  return {
    name: typeof record.name === "string" ? record.name : fallbackName,
    fields: asUnknownArray(record.fields).map((entry) =>
      parseSchemaField(entry),
    ),
    description:
      typeof record.description === "string" ? record.description : "",
    allowUnknown: record.allow_unknown === true,
  };
}

function parseConfigField(raw: unknown): ConfigField {
  const record = asRecord(raw) ?? {};
  const fieldType = parseFieldType(record.field_type);
  const secret = record.secret === true || fieldType === FieldType.SECRET;
  return {
    name: String(record.name ?? ""),
    fieldType,
    required: record.required === true,
    defaultValue: secret ? null : (record.default ?? null),
    secret,
    description:
      typeof record.description === "string" ? record.description : "",
    choices: asUnknownArray(record.choices).map((entry) => String(entry)),
    minimum: typeof record.minimum === "number" ? record.minimum : null,
    maximum: typeof record.maximum === "number" ? record.maximum : null,
  };
}

function parseCommand(raw: unknown): AdapterCommand {
  const record = asRecord(raw) ?? {};
  const input = record.input_schema;
  const output = record.output_schema;
  return {
    id: String(record.id ?? ""),
    name: String(record.name ?? ""),
    summary: typeof record.summary === "string" ? record.summary : "",
    inputSchema:
      input === undefined || input === null
        ? null
        : parseSchemaSpec(input, `${String(record.id ?? "command")}_input`),
    outputSchema:
      output === undefined || output === null
        ? null
        : parseSchemaSpec(output, `${String(record.id ?? "command")}_output`),
    requires: sortCapabilities(
      asUnknownArray(record.requires)
        .filter(isCapability)
        .map((entry) => entry),
    ),
    handler:
      typeof record.handler === "string" && record.handler.length > 0
        ? record.handler
        : String(record.id ?? "").replace(/[.-]/g, "_"),
  };
}

export function manifestFromWire(raw: unknown): AdapterManifest {
  const issues = validateManifest(raw);
  if (issues.length > 0) {
    throw new Error(`${issues[0].path}: ${issues[0].message}`);
  }
  const record = asRecord(raw) ?? {};
  return {
    id: String(record.id),
    name: String(record.name).trim(),
    version: String(record.version),
    description:
      typeof record.description === "string" ? record.description : "",
    capabilities: sortCapabilities(
      asUnknownArray(record.capabilities).filter(isCapability),
    ),
    inputSchema: parseSchemaSpec(record.input_schema, "input"),
    outputSchema: parseSchemaSpec(record.output_schema, "output"),
    configFields: asUnknownArray(record.config_fields).map(parseConfigField),
    commands: asUnknownArray(record.commands).map(parseCommand),
    protocolRange: normalizeVersionRange(
      record.protocol_range ?? {
        minimum: "1.0.0",
        maximum: "2.0.0",
        maximum_inclusive: false,
      },
    ),
    tags: asUnknownArray(record.tags)
      .map((entry) => String(entry))
      .filter(Boolean),
  };
}

export function manifestToWire(
  manifest: AdapterManifest,
): Record<string, unknown> {
  return {
    id: manifest.id,
    name: manifest.name,
    version: manifest.version,
    description: manifest.description,
    capabilities: [...manifest.capabilities],
    input_schema: schemaToWire(manifest.inputSchema),
    output_schema: schemaToWire(manifest.outputSchema),
    config_fields: manifest.configFields.map((entry) => ({
      name: entry.name,
      field_type: entry.fieldType,
      required: entry.required,
      default: fieldIsSecret(entry) ? null : entry.defaultValue,
      secret: fieldIsSecret(entry),
      description: entry.description,
      choices: [...entry.choices],
      minimum: entry.minimum,
      maximum: entry.maximum,
    })),
    commands: manifest.commands.map((entry) => ({
      id: entry.id,
      name: entry.name,
      summary: entry.summary,
      input_schema:
        entry.inputSchema === null ? null : schemaToWire(entry.inputSchema),
      output_schema:
        entry.outputSchema === null ? null : schemaToWire(entry.outputSchema),
      requires: [...entry.requires],
      handler: entry.handler,
    })),
    protocol_range: {
      minimum: manifest.protocolRange.minimum,
      maximum: manifest.protocolRange.maximum,
      minimum_inclusive: manifest.protocolRange.minimumInclusive,
      maximum_inclusive: manifest.protocolRange.maximumInclusive,
    },
    tags: [...manifest.tags],
  };
}

function schemaToWire(schema: SchemaSpec): Record<string, unknown> {
  return {
    name: schema.name,
    fields: schema.fields.map((entry) => ({
      name: entry.name,
      field_type: entry.fieldType,
      required: entry.required,
      description: entry.description,
      choices: [...entry.choices],
      minimum: entry.minimum,
      maximum: entry.maximum,
    })),
    description: schema.description,
    allow_unknown: schema.allowUnknown,
  };
}

export function commandFor(
  manifest: AdapterManifest,
  commandId: string,
): AdapterCommand | null {
  return manifest.commands.find((entry) => entry.id === commandId) ?? null;
}

export function configFieldFor(
  manifest: AdapterManifest,
  name: string,
): ConfigField | null {
  return manifest.configFields.find((entry) => entry.name === name) ?? null;
}

export function effectiveSchemas(
  manifest: AdapterManifest,
  command: AdapterCommand,
): { input: SchemaSpec; output: SchemaSpec } {
  return {
    input: command.inputSchema ?? manifest.inputSchema,
    output: command.outputSchema ?? manifest.outputSchema,
  };
}

export function validateFieldValue(
  fieldType: FieldType,
  value: unknown,
  options: {
    choices?: readonly string[];
    minimum?: number | null;
    maximum?: number | null;
    path?: string;
  } = {},
): ValidationIssue[] {
  const path = options.path ?? "value";
  const issues: ValidationIssue[] = [];
  switch (fieldType) {
    case FieldType.STRING:
      if (typeof value !== "string") {
        issues.push(issue(CODE_INVALID_TYPE, "Expected a string", path));
      }
      break;
    case FieldType.TEXT:
      if (typeof value !== "string") {
        issues.push(issue(CODE_INVALID_TYPE, "Expected a string", path));
      } else if (value.length > MAX_TEXT_VALUE) {
        issues.push(
          issue(
            CODE_TOO_LONG,
            `Text exceeds ${MAX_TEXT_VALUE} characters`,
            path,
          ),
        );
      }
      break;
    case FieldType.INTEGER:
      if (typeof value !== "number" || !Number.isInteger(value)) {
        issues.push(issue(CODE_INVALID_TYPE, "Expected an integer", path));
      }
      break;
    case FieldType.NUMBER:
      if (typeof value !== "number" || !Number.isFinite(value)) {
        issues.push(issue(CODE_INVALID_TYPE, "Expected a finite number", path));
      }
      break;
    case FieldType.BOOLEAN:
      if (typeof value !== "boolean") {
        issues.push(issue(CODE_INVALID_TYPE, "Expected a boolean", path));
      }
      break;
    case FieldType.ENUM: {
      const choices = options.choices ?? [];
      if (typeof value !== "string") {
        issues.push(issue(CODE_INVALID_TYPE, "Expected a string", path));
      } else if (!choices.includes(value)) {
        issues.push(
          issue(
            CODE_NOT_IN_CHOICES,
            `Value must be one of: ${choices.join(", ")}`,
            path,
          ),
        );
      }
      break;
    }
    case FieldType.SECRET:
      if (typeof value !== "string" || value.length === 0) {
        issues.push(
          issue(CODE_INVALID_VALUE, "Secret must be a non-empty string", path),
        );
      }
      break;
    case FieldType.JSON:
      try {
        JSON.stringify(value);
      } catch {
        issues.push(
          issue(CODE_INVALID_VALUE, "Value is not JSON serializable", path),
        );
      }
      break;
    default:
      break;
  }
  if (
    issues.length === 0 &&
    typeof value === "number" &&
    ((options.minimum !== null && options.minimum !== undefined) ||
      (options.maximum !== null && options.maximum !== undefined))
  ) {
    if (
      options.minimum !== null &&
      options.minimum !== undefined &&
      value < options.minimum
    ) {
      issues.push(
        issue(
          CODE_OUT_OF_RANGE,
          `Value must be at least ${options.minimum}`,
          path,
        ),
      );
    }
    if (
      options.maximum !== null &&
      options.maximum !== undefined &&
      value > options.maximum
    ) {
      issues.push(
        issue(
          CODE_OUT_OF_RANGE,
          `Value must be at most ${options.maximum}`,
          path,
        ),
      );
    }
  }
  return issues;
}

export function validateSchemaValue(
  value: unknown,
  schema: SchemaSpec,
  path = "payload",
): ValidationIssue[] {
  const record = asRecord(value);
  if (record === null) {
    return [issue(CODE_INVALID_TYPE, "Value must be an object", path)];
  }
  const issues: ValidationIssue[] = [];
  const known = new Set(schema.fields.map((entry) => entry.name));
  if (!schema.allowUnknown) {
    for (const key of Object.keys(record).sort()) {
      if (!known.has(key)) {
        issues.push(
          issue(CODE_UNKNOWN_FIELD, `Unknown field: ${key}`, `${path}.${key}`),
        );
      }
    }
  }
  for (const entry of schema.fields) {
    if (!(entry.name in record)) {
      if (entry.required) {
        issues.push(
          issue(
            CODE_MISSING_FIELD,
            `Missing field: ${entry.name}`,
            `${path}.${entry.name}`,
          ),
        );
      }
      continue;
    }
    issues.push(
      ...validateFieldValue(entry.fieldType, record[entry.name], {
        choices: entry.choices,
        minimum: entry.minimum,
        maximum: entry.maximum,
        path: `${path}.${entry.name}`,
      }),
    );
  }
  return issues;
}

export function validateConfigValues(
  values: Record<string, unknown>,
  fields: readonly ConfigField[],
  path = "config",
): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  const known = new Map(fields.map((entry) => [entry.name, entry]));
  for (const key of Object.keys(values).sort()) {
    if (!known.has(key)) {
      issues.push(
        issue(
          CODE_UNKNOWN_FIELD,
          `Unknown config field: ${key}`,
          `${path}.${key}`,
        ),
      );
    }
  }
  for (const entry of fields) {
    if (!(entry.name in values)) {
      if (
        entry.required &&
        !fieldIsSecret(entry) &&
        entry.defaultValue === null
      ) {
        issues.push(
          issue(
            CODE_MISSING_FIELD,
            `Missing config value: ${entry.name}`,
            `${path}.${entry.name}`,
          ),
        );
      }
      continue;
    }
    issues.push(
      ...validateFieldValue(entry.fieldType, values[entry.name], {
        choices: entry.choices,
        minimum: entry.minimum,
        maximum: entry.maximum,
        path: `${path}.${entry.name}`,
      }),
    );
  }
  return issues;
}

export function resolveConfig(
  values: Record<string, unknown>,
  fields: readonly ConfigField[],
): { config: Record<string, unknown>; issues: ValidationIssue[] } {
  const config: Record<string, unknown> = {};
  for (const entry of fields) {
    if (entry.name in values) {
      config[entry.name] = values[entry.name];
    } else if (entry.defaultValue !== null && !fieldIsSecret(entry)) {
      config[entry.name] = entry.defaultValue;
    }
  }
  const issues = validateConfigValues(values, fields);
  for (const entry of fields) {
    if (entry.required && !(entry.name in config)) {
      issues.push(
        issue(
          CODE_MISSING_FIELD,
          `Missing config value: ${entry.name}`,
          `config.${entry.name}`,
        ),
      );
    }
  }
  return { config, issues };
}

export function redactConfig(
  values: Record<string, unknown>,
  fields: readonly ConfigField[],
  replacement = "[REDACTED]",
): Record<string, unknown> {
  const secret = new Set(
    fields.filter((entry) => fieldIsSecret(entry)).map((entry) => entry.name),
  );
  const result: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(values)) {
    result[key] = secret.has(key) ? replacement : value;
  }
  return result;
}

export function splitSecrets(
  values: Record<string, unknown>,
  fields: readonly ConfigField[],
): { publicValues: Record<string, unknown>; secrets: Record<string, string> } {
  const secret = new Set(
    fields.filter((entry) => fieldIsSecret(entry)).map((entry) => entry.name),
  );
  const publicValues: Record<string, unknown> = {};
  const secrets: Record<string, string> = {};
  for (const [key, value] of Object.entries(values)) {
    if (secret.has(key)) {
      if (typeof value === "string" && value.length > 0) secrets[key] = value;
      continue;
    }
    publicValues[key] = value;
  }
  return { publicValues, secrets };
}

export function defaultConfig(
  fields: readonly ConfigField[],
): Record<string, unknown> {
  const result: Record<string, unknown> = {};
  for (const entry of fields) {
    if (entry.defaultValue !== null && !fieldIsSecret(entry)) {
      result[entry.name] = entry.defaultValue;
    }
  }
  return result;
}

export function requiredSecretNames(fields: readonly ConfigField[]): string[] {
  return fields
    .filter((entry) => entry.required && fieldIsSecret(entry))
    .map((entry) => entry.name);
}

export function manifestSummary(
  manifest: AdapterManifest,
): Record<string, unknown> {
  return {
    id: manifest.id,
    name: manifest.name,
    version: manifest.version,
    description: manifest.description,
    capabilities: [...manifest.capabilities],
    command_ids: manifest.commands.map((entry) => entry.id),
    config_fields: manifest.configFields.map((entry) => entry.name),
    secret_fields: manifest.configFields
      .filter((entry) => fieldIsSecret(entry))
      .map((entry) => entry.name),
    tags: [...manifest.tags],
    checksum: stableChecksum(manifestToWire(manifest)),
  };
}

export function manifestCapabilities(
  manifest: AdapterManifest,
): AdapterCapability[] {
  return sortCapabilities(manifest.capabilities);
}

export function capabilityAllowList(): readonly AdapterCapability[] {
  return CAPABILITIES;
}

export function sortCommands(
  commands: readonly AdapterCommand[],
): AdapterCommand[] {
  return [...commands].sort((left, right) => left.id.localeCompare(right.id));
}

export function commandRequiresCapabilities(
  command: AdapterCommand,
): AdapterCapability[] {
  return sortCapabilities(command.requires);
}

export function highestCapabilityRank(
  capabilities: readonly AdapterCapability[],
): number {
  return capabilities.reduce(
    (best, entry) => Math.max(best, capabilityRank(entry)),
    0,
  );
}

export function displayName(value: string): string {
  return value.length > MAX_NAME_LENGTH
    ? `${value.slice(0, MAX_NAME_LENGTH - 1)}…`
    : value;
}
