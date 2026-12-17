import assert from "node:assert/strict";
import test from "node:test";

import {
  AdapterCapability,
  AuditAction,
  AuditOutcome,
  ConsentDecision,
  FieldType,
  HandoffStatus,
  MAX_AUDIT_ENTRIES,
  MAX_CAPABILITIES,
  PROTOCOL_VERSION,
  capabilityBadge,
  capabilityRank,
  canonicalJson,
  compareVersions,
  describeCapabilities,
  describeVersionRange,
  fieldIsSecret,
  firstIssue,
  formatIssue,
  formatVersion,
  isAdapterId,
  isApiEnvelope,
  isApiFailure,
  isCapability,
  isCommandId,
  isConsentDecision,
  isConsentId,
  isFieldName,
  isFieldType,
  isHandoffId,
  isHandoffStatus,
  issueCodes,
  issuesAt,
  jsonNormalize,
  makeApiFailure,
  makeApiMeta,
  makeEnvelope,
  makeVersionRange,
  normalizeVersionRange,
  parseCapabilities,
  parseCapability,
  parseConsentDecision,
  parseFieldType,
  parseHandoffStatus,
  parseSemanticVersion,
  redactValue,
  requiresConsent,
  sequenceId,
  sortCapabilities,
  sortIssues,
  stableChecksum,
  statusTone,
  titleCase,
  truncateText,
  uniqueStrings,
  validationIssue,
  versionAtLeast,
  versionRangeContains,
  type ConfigField,
  type SchemaSpec,
} from "../src/features/v6-integrations/types";

import {
  commandFor,
  commandRequiresCapabilities,
  configFieldFor,
  defaultConfig,
  effectiveSchemas,
  manifestCapabilities,
  manifestFromWire,
  manifestSummary,
  manifestToWire,
  parseSchemaSpec,
  redactConfig,
  requiredSecretNames,
  resolveConfig,
  splitSecrets,
  validateCommand,
  validateCompatibility,
  validateConfigField,
  validateConfigValues,
  validateFieldValue,
  validateManifest,
  validateSchemaField,
  validateSchemaSpec,
  validateSchemaValue,
} from "../src/features/v6-integrations/manifest";

import {
  applyConsent,
  brokerSnapshot,
  brokerSummary,
  checkCapability,
  consentCounts,
  deniedCapabilities,
  emptyBrokerState,
  grantCapability,
  grantedCapabilities,
  grantsFor,
  hasCapability,
  latestConsentFor,
  pendingCapabilities,
  recordConsent,
  restoreBrokerState,
  revokeAll,
  revokeCapability,
} from "../src/features/v6-integrations/broker";

import {
  adaptersByCapability,
  adapterById,
  allAdapters,
  capabilityMatrix,
  configureAdapter,
  disableAdapter,
  emptyRegistryState,
  enableAdapter,
  enabledAdapters,
  installAdapter,
  manifestOf,
  registryCount,
  registrySnapshot,
  registrySummaries,
  requestedCapabilities,
  requireAdapter,
  resolvedConfig,
  restoreRegistryState,
  revisionOf,
  setAdapterEnabled,
  summaryOf,
  uninstallAdapter,
} from "../src/features/v6-integrations/registry";

import {
  describeResponse,
  emptyRuntimeState,
  exampleHandlers,
  exportMarkdownHandler,
  handlerFor,
  handlerKey,
  importCsvHandler,
  invokeAdapter,
  invokeByCommand,
  jsonTransformHandler,
  makeHandoffRequest,
  missingHandlers,
  parseCsvLine,
  registerExampleHandlers,
  registerHandler,
  registeredHandlers,
  responseOk,
  unregisterHandler,
} from "../src/features/v6-integrations/protocol";

import {
  appendAudit,
  appendAuditMany,
  auditAdapters,
  auditByAction,
  auditByOutcome,
  auditCounts,
  auditDigest,
  auditLines,
  auditOutcomeCounts,
  auditSnapshot,
  auditTail,
  emptyAuditLog,
  filterAudit,
  formatAuditEntry,
  lastAuditFor,
  restoreAuditLog,
  summarizeAudit,
} from "../src/features/v6-integrations/audit";

import {
  INTEGRATION_ROUTES,
  IntegrationsClient,
  IntegrationsClientError,
  LocalIntegrationsService,
  ROUTE_AUDIT,
  ROUTE_CONSENT,
  ROUTE_GET,
  ROUTE_HEALTH,
  ROUTE_INSTALL,
  ROUTE_INVOKE,
  ROUTE_LIST,
  ROUTE_SNAPSHOT,
  createIntegrationsClient,
  describeClientError,
} from "../src/features/v6-integrations/api";

import {
  csvImporterManifest,
  demoManifests,
  examplePayload,
  jsonTransformerManifest,
  markdownExporterManifest,
  secretDemoManifest,
} from "../src/features/v6-integrations/demo";

function seedRegistry() {
  let registry = emptyRegistryState();
  for (const manifest of demoManifests()) {
    registry = installAdapter(registry, manifest).state;
  }
  return registry;
}

function seededBroker() {
  let broker = emptyBrokerState();
  const registered = recordConsent(
    broker,
    "markdown-exporter",
    ["read", "export"],
    ["read", "export"],
  );
  broker = registered.state;
  const granted = grantCapability(
    broker,
    "markdown-exporter",
    "read",
    ["read", "export"],
    registered.record.consentId,
  );
  return granted.state;
}

test("capability parsing normalizes and rejects unknown values", () => {
  assert.equal(parseCapability(" READ "), AdapterCapability.READ);
  assert.equal(parseCapability("import"), AdapterCapability.IMPORT);
  assert.throws(() => parseCapability("execute"), /Unknown adapter capability/);
  assert.equal(isCapability("write"), true);
  assert.equal(isCapability("admin"), false);
});

test("capabilities are sorted, described and ranked", () => {
  const values = [AdapterCapability.WRITE, AdapterCapability.READ];
  assert.deepEqual(sortCapabilities(values), ["read", "write"]);
  assert.equal(describeCapabilities(values), "read, write");
  assert.equal(describeCapabilities([]), "none");
  assert.ok(capabilityRank("read") < capabilityRank("import"));
  assert.deepEqual(parseCapabilities(["read", "READ", "export"]), [
    "export",
    "read",
  ]);
  assert.equal(capabilityBadge("write"), "WRITE");
});

test("capability consent is required for write and import", () => {
  assert.equal(requiresConsent([AdapterCapability.READ]), false);
  assert.equal(requiresConsent([AdapterCapability.WRITE]), true);
  assert.equal(requiresConsent([AdapterCapability.IMPORT]), true);
  assert.equal(requiresConsent([AdapterCapability.EXPORT]), false);
});

test("field types parse and reject unknown values", () => {
  assert.equal(parseFieldType("JSON"), FieldType.JSON);
  assert.equal(isFieldType("secret"), true);
  assert.equal(isFieldType("array"), false);
  assert.throws(() => parseFieldType("blob"), /Unknown field type/);
});

test("consent decisions and handoff statuses parse", () => {
  assert.equal(parseConsentDecision("GRANTED"), ConsentDecision.GRANTED);
  assert.equal(isConsentDecision("denied"), true);
  assert.equal(isConsentDecision("maybe"), false);
  assert.equal(parseHandoffStatus("OK"), HandoffStatus.OK);
  assert.equal(isHandoffStatus("invalid_output"), true);
  assert.equal(isHandoffStatus("done"), false);
  assert.throws(() => parseHandoffStatus("done"), /Unknown handoff status/);
});

test("identifier predicates enforce their grammars", () => {
  assert.equal(isAdapterId("markdown-exporter"), true);
  assert.equal(isAdapterId("Markdown Exporter"), false);
  assert.equal(isAdapterId("1-adapter"), true);
  assert.equal(isCommandId("import"), true);
  assert.equal(isCommandId("Import Now"), false);
  assert.equal(isFieldName("has_header"), true);
  assert.equal(isFieldName("HasHeader"), false);
  assert.equal(isConsentId("consent-000001"), true);
  assert.equal(isConsentId("consent-1"), false);
  assert.equal(isHandoffId("handoff-000010"), true);
  assert.equal(isHandoffId("ireq-000010"), false);
});

test("sequence ids pad to six digits", () => {
  assert.equal(sequenceId("consent", 7), "consent-000007");
  assert.equal(sequenceId("handoff", 123456), "handoff-123456");
  assert.throws(() => sequenceId("consent", 0), /positive integer/);
  assert.throws(() => sequenceId("Bad Prefix", 1), /Invalid sequence prefix/);
});

test("semantic versions parse, format and compare", () => {
  assert.deepEqual(parseSemanticVersion("1.2.3"), {
    major: 1,
    minor: 2,
    patch: 3,
  });
  assert.equal(formatVersion({ major: 2, minor: 0, patch: 1 }), "2.0.1");
  assert.ok(compareVersions("1.2.3", "1.2.0") > 0);
  assert.equal(compareVersions("1.2.3", "1.2.3"), 0);
  assert.ok(compareVersions("2.0.0", "1.9.9") > 0);
  assert.equal(versionAtLeast("1.2.3", "1.2.0"), true);
  assert.equal(versionAtLeast("0.9.0", "1.0.0"), false);
  assert.throws(() => parseSemanticVersion("1.2"), /Invalid semantic version/);
  assert.throws(() => parseSemanticVersion(3), /Invalid semantic version/);
});

test("version ranges contain and describe versions", () => {
  const range = makeVersionRange({ minimum: "1.0.0", maximum: "2.0.0" });
  assert.equal(versionRangeContains(range, "1.5.0"), true);
  assert.equal(versionRangeContains(range, "1.0.0"), true);
  assert.equal(versionRangeContains(range, "2.0.0"), false);
  assert.equal(versionRangeContains(range, "0.9.0"), false);
  assert.equal(versionRangeContains(range, PROTOCOL_VERSION), true);
  assert.equal(describeVersionRange(range), ">=1.0.0 <2.0.0");
  const open = makeVersionRange({ minimum: "1.0.0", maximum: null });
  assert.equal(describeVersionRange(open), ">=1.0.0");
  assert.equal(versionRangeContains(open, "99.0.0"), true);
  const exact = makeVersionRange({
    minimum: "1.2.3",
    maximum: "1.2.3",
    maximumInclusive: true,
  });
  assert.equal(describeVersionRange(exact), "1.2.3");
  assert.throws(
    () => makeVersionRange({ minimum: "2.0.0", maximum: "1.0.0" }),
    /precedes/,
  );
});

test("version ranges normalize from text and mappings", () => {
  assert.equal(normalizeVersionRange("1.0.0..2.0.0").maximum, "2.0.0");
  assert.equal(normalizeVersionRange("1.2.3").minimum, "1.2.3");
  assert.equal(normalizeVersionRange("1.0.0..").maximum, null);
  const fromRecord = normalizeVersionRange({
    minimum: "1.0.0",
    maximum: "2.0.0",
    maximum_inclusive: false,
  });
  assert.equal(fromRecord.maximumInclusive, false);
  assert.throws(() => normalizeVersionRange(4), /Invalid version range/);
  assert.throws(() => normalizeVersionRange({ maximum: "2.0.0" }), /minimum/);
});

test("canonical json sorts keys and normalizes numbers", () => {
  assert.equal(
    canonicalJson({ b: 1, a: [2, { d: 4, c: 3 }] }),
    '{"a":[2,{"c":3,"d":4}],"b":1}',
  );
  assert.equal(canonicalJson({ a: Number.POSITIVE_INFINITY }), '{"a":null}');
  assert.deepEqual(jsonNormalize([1, { b: 2, a: 1 }]), [1, { a: 1, b: 2 }]);
});

test("stable checksums are deterministic and content sensitive", () => {
  const first = stableChecksum({ a: 1 });
  assert.equal(first, stableChecksum({ a: 1 }));
  assert.notEqual(first, stableChecksum({ a: 2 }));
  assert.match(first, /^[0-9a-f]{8}$/);
});

test("validation issues carry codes, paths and formatting", () => {
  const issue = validationIssue("invalid_id", "Bad id", "adapter.id");
  assert.equal(formatIssue(issue), "adapter.id: invalid_id (Bad id)");
  assert.equal(formatIssue(validationIssue("x", "y")), "x: y");
  assert.throws(() => validationIssue("", "message"), /cannot be blank/);
  assert.throws(() => validationIssue("code", " "), /cannot be blank/);
  const issues = [
    validationIssue("b", "B", "z"),
    validationIssue("a", "A", "a"),
    validationIssue("a", "A again", "a"),
  ];
  assert.equal(firstIssue(issues)?.code, "b");
  assert.equal(firstIssue([]), null);
  assert.equal(issuesAt(issues, "a").length, 2);
  assert.deepEqual(issueCodes(issues), ["a", "b"]);
  assert.deepEqual(
    sortIssues(issues).map((entry) => entry.path),
    ["a", "a", "z"],
  );
});

test("redaction masks secret-sounding keys deeply", () => {
  assert.deepEqual(
    redactValue({
      api_key: "k",
      nested: { token: "t", keep: 2 },
      items: [{ password: "p" }],
    }),
    {
      api_key: "[REDACTED]",
      nested: { token: "[REDACTED]", keep: 2 },
      items: [{ password: "[REDACTED]" }],
    },
  );
  assert.deepEqual(redactValue({ name: "demo" }, "<x>"), { name: "demo" });
});

test("text helpers are stable", () => {
  assert.equal(titleCase("markdown_exporter-v2"), "Markdown Exporter V2");
  assert.equal(truncateText("abcdef", 4), "abc…");
  assert.equal(truncateText("abc", 4), "abc");
  assert.equal(truncateText("abc", 0), "");
  assert.deepEqual(uniqueStrings(["a", "b", "a"]), ["a", "b"]);
});

test("api envelope and failure helpers validate input", () => {
  const envelope = makeEnvelope(
    { ok: true },
    { requestId: "ireq-000001", total: 1 },
  );
  assert.equal(isApiEnvelope(envelope), true);
  assert.equal(envelope.meta.requestId, "ireq-000001");
  assert.match(envelope.meta.etag, /^W\/"[0-9a-f]{8}"$/);
  const failure = makeApiFailure("invalid_request", "Bad request", {
    path: "id",
  });
  assert.equal(isApiFailure(failure), true);
  assert.equal(isApiFailure({ nope: true }), false);
  assert.throws(() => makeApiFailure("", "message"), /cannot be blank/);
  assert.throws(() => makeApiMeta({ page: 0 }), /Invalid API metadata/);
});

test("status tones classify handoff outcomes", () => {
  assert.equal(statusTone(HandoffStatus.OK), "success");
  assert.equal(statusTone(HandoffStatus.DENIED), "danger");
  assert.equal(statusTone(HandoffStatus.INVALID_INPUT), "warning");
  assert.equal(statusTone(HandoffStatus.UNKNOWN_ADAPTER), "info");
});

test("demo manifests are valid and stable", () => {
  const manifests = demoManifests();
  assert.deepEqual(
    manifests.map((entry) => entry.id),
    ["markdown-exporter", "json-transformer", "csv-importer"],
  );
  for (const manifest of manifests) {
    assert.deepEqual(validateManifest(manifestToWire(manifest)), []);
  }
  assert.equal(
    new Set(manifests.map((entry) => manifestSummary(entry).checksum)).size,
    3,
  );
});

test("manifest validation reports structural problems", () => {
  const issues = validateManifest({});
  assert.ok(issues.some((entry) => entry.code === "invalid_id"));
  assert.ok(issues.some((entry) => entry.code === "missing_field"));
  const unknown = validateManifest({
    ...manifestToWire(markdownExporterManifest()),
    extra: 1,
  });
  assert.ok(
    unknown.some(
      (entry) =>
        entry.code === "unknown_field" && entry.path === "manifest.extra",
    ),
  );
  assert.ok(
    validateManifest("nope").some((entry) => entry.code === "invalid_type"),
  );
});

test("manifest validation checks capabilities and schemas", () => {
  const wire = manifestToWire(markdownExporterManifest());
  const bad = {
    ...wire,
    capabilities: ["read", "teleport"],
    output_schema: {
      name: "out",
      fields: [{ name: "token", field_type: "secret" }],
    },
    commands: [{ id: "Bad Command", name: "", requires: ["write"] }],
  };
  const issues = validateManifest(bad);
  const codes = new Set(issues.map((entry) => entry.code));
  assert.ok(codes.has("invalid_capability"));
  assert.ok(codes.has("capability_not_allowed"));
  assert.ok(codes.has("invalid_id"));
  assert.ok(codes.has("missing_field"));
});

test("manifest validation enforces limits", () => {
  const wire = manifestToWire(markdownExporterManifest());
  const tooMany = {
    ...wire,
    capabilities: ["read", "write", "export", "import", "read"],
    tags: Array.from({ length: 13 }, (_, index) => `tag${index}`),
  };
  const issues = validateManifest(tooMany);
  assert.ok(issues.some((entry) => entry.code === "too_many"));
  assert.ok(issues.some((entry) => entry.code === "duplicate"));
  assert.equal(MAX_CAPABILITIES, 4);
});

test("manifest round trips through the wire format", () => {
  for (const manifest of demoManifests()) {
    const decoded = manifestFromWire(manifestToWire(manifest));
    assert.equal(decoded.id, manifest.id);
    assert.equal(decoded.version, manifest.version);
    assert.deepEqual(decoded.capabilities, manifest.capabilities);
    assert.equal(decoded.commands.length, manifest.commands.length);
    assert.equal(decoded.configFields.length, manifest.configFields.length);
  }
});

test("manifestFromWire throws on invalid manifests", () => {
  assert.throws(() => manifestFromWire({ id: "Bad Id" }), /manifest/);
});

test("schema specs parse with fallbacks", () => {
  const parsed = parseSchemaSpec(
    {
      name: "input",
      allow_unknown: true,
      fields: [
        { name: "count", field_type: "integer", required: true, minimum: 1 },
      ],
    },
    "fallback",
  );
  assert.equal(parsed.name, "input");
  assert.equal(parsed.allowUnknown, true);
  assert.equal(parsed.fields[0].fieldType, "integer");
  assert.equal(parsed.fields[0].minimum, 1);
  assert.equal(parseSchemaSpec(undefined, "fallback").name, "fallback");
});

test("schema field and spec validators catch mistakes", () => {
  assert.deepEqual(
    validateSchemaField({ name: "title", field_type: "string" }),
    [],
  );
  const bad = validateSchemaField(
    { name: "Bad-Name", field_type: "enum" },
    "f",
  );
  assert.ok(bad.some((entry) => entry.code === "invalid_name"));
  assert.ok(bad.some((entry) => entry.code === "missing_field"));
  assert.ok(
    validateSchemaField(
      { name: "token", field_type: "secret" },
      "f",
      false,
    ).some((entry) => entry.code === "capability_not_allowed"),
  );
  assert.ok(
    validateSchemaField({
      name: "x",
      field_type: "integer",
      minimum: 5,
      maximum: 1,
    }).some((entry) => entry.code === "invalid_value"),
  );
  assert.deepEqual(validateSchemaSpec({ name: "s", fields: [] }), []);
  assert.ok(
    validateSchemaSpec({ name: "s", fields: "nope" }).some(
      (entry) => entry.code === "invalid_type",
    ),
  );
  const duplicate = validateSchemaSpec({
    name: "s",
    fields: [
      { name: "same", field_type: "string" },
      { name: "same", field_type: "text" },
    ],
  });
  assert.ok(duplicate.some((entry) => entry.code === "duplicate"));
});

test("config field validator enforces secret defaults", () => {
  assert.deepEqual(
    validateConfigField({ name: "mode", field_type: "string" }),
    [],
  );
  const bad = validateConfigField({
    name: "token",
    field_type: "string",
    secret: true,
    default: "x",
  });
  assert.ok(bad.some((entry) => entry.code === "secret_default"));
  assert.ok(
    validateConfigField({ name: "mode", field_type: "enum" }).some(
      (entry) => entry.code === "missing_field",
    ),
  );
  assert.ok(
    validateConfigField("nope").some((entry) => entry.code === "invalid_type"),
  );
});

test("command validator bounds capabilities to the manifest", () => {
  assert.deepEqual(
    validateCommand({ id: "run", name: "Run" }, "c", ["read"]),
    [],
  );
  const bad = validateCommand(
    { id: "Bad Id", name: "", requires: ["write", "admin"] },
    "c",
    ["read"],
  );
  assert.ok(bad.some((entry) => entry.code === "invalid_id"));
  assert.ok(bad.some((entry) => entry.code === "missing_field"));
  assert.ok(bad.some((entry) => entry.code === "capability_not_allowed"));
  assert.ok(bad.some((entry) => entry.code === "invalid_capability"));
});

test("compatibility checks the protocol range", () => {
  const manifest = markdownExporterManifest();
  assert.deepEqual(validateCompatibility(manifest), []);
  assert.ok(
    validateCompatibility(manifest, "2.0.0").some(
      (entry) => entry.code === "incompatible_version",
    ),
  );
});

test("field values validate by type", () => {
  assert.deepEqual(validateFieldValue(FieldType.STRING, "text"), []);
  assert.deepEqual(validateFieldValue(FieldType.INTEGER, 2), []);
  assert.ok(validateFieldValue(FieldType.INTEGER, 2.5).length > 0);
  assert.ok(validateFieldValue(FieldType.INTEGER, true).length > 0);
  assert.ok(validateFieldValue(FieldType.BOOLEAN, 0).length > 0);
  assert.ok(
    validateFieldValue(FieldType.NUMBER, Number.POSITIVE_INFINITY).length > 0,
  );
  assert.ok(
    validateFieldValue(FieldType.ENUM, "other", { choices: ["a", "b"] })
      .length > 0,
  );
  assert.deepEqual(
    validateFieldValue(FieldType.ENUM, "a", { choices: ["a", "b"] }),
    [],
  );
  assert.ok(validateFieldValue(FieldType.SECRET, "").length > 0);
  assert.ok(validateFieldValue(FieldType.TEXT, "x".repeat(9000)).length > 0);
  assert.ok(
    validateFieldValue(FieldType.INTEGER, 9, { maximum: 3 }).some(
      (entry) => entry.code === "out_of_range",
    ),
  );
  assert.ok(
    validateFieldValue(FieldType.INTEGER, 0, { minimum: 3 }).some(
      (entry) => entry.code === "out_of_range",
    ),
  );
});

test("schema values validate required, unknown and typed fields", () => {
  const schema: SchemaSpec = {
    name: "input",
    description: "",
    allowUnknown: false,
    fields: [
      {
        name: "title",
        fieldType: "string",
        required: true,
        description: "",
        choices: [],
        minimum: null,
        maximum: null,
      },
      {
        name: "count",
        fieldType: "integer",
        required: false,
        description: "",
        choices: [],
        minimum: 1,
        maximum: 3,
      },
    ],
  };
  assert.deepEqual(validateSchemaValue({ title: "ok", count: 2 }, schema), []);
  assert.ok(
    validateSchemaValue({ count: 2 }, schema).some(
      (entry) => entry.code === "missing_field",
    ),
  );
  assert.ok(
    validateSchemaValue({ title: "ok", extra: 1 }, schema).some(
      (entry) => entry.code === "unknown_field",
    ),
  );
  assert.ok(
    validateSchemaValue({ title: "ok", count: "two" }, schema).some(
      (entry) => entry.code === "invalid_type",
    ),
  );
  assert.ok(
    validateSchemaValue([], schema).some(
      (entry) => entry.code === "invalid_type",
    ),
  );
  assert.ok(
    validateSchemaValue(
      { anything: 1 },
      { ...schema, allowUnknown: true },
    ).some((entry) => entry.code === "missing_field"),
  );
  assert.deepEqual(
    validateSchemaValue(
      { anything: 1 },
      { ...schema, allowUnknown: true, fields: [] },
    ),
    [],
  );
});

test("config values validate against manifest fields", () => {
  const fields: ConfigField[] = [
    {
      name: "delimiter",
      fieldType: "string",
      required: false,
      defaultValue: ",",
      secret: false,
      description: "",
      choices: [],
      minimum: null,
      maximum: null,
    },
    {
      name: "indent",
      fieldType: "integer",
      required: false,
      defaultValue: 0,
      secret: false,
      description: "",
      choices: [],
      minimum: 0,
      maximum: 8,
    },
    {
      name: "token",
      fieldType: "secret",
      required: true,
      defaultValue: null,
      secret: true,
      description: "",
      choices: [],
      minimum: null,
      maximum: null,
    },
  ];
  assert.deepEqual(
    validateConfigValues({ delimiter: ";", indent: 2, token: "abc" }, fields),
    [],
  );
  assert.ok(
    validateConfigValues({ other: 1 }, fields).some(
      (entry) => entry.code === "unknown_field",
    ),
  );
  assert.ok(
    validateConfigValues({ indent: 99 }, fields).some(
      (entry) => entry.code === "out_of_range",
    ),
  );
  assert.ok(
    validateConfigValues({ indent: true }, fields).some(
      (entry) => entry.code === "invalid_type",
    ),
  );
  const resolved = resolveConfig({ token: "abc" }, fields);
  assert.deepEqual(resolved.issues, []);
  assert.deepEqual(resolved.config, {
    delimiter: ",",
    indent: 0,
    token: "abc",
  });
});

test("resolveConfig reports missing required values", () => {
  const fields: ConfigField[] = [
    {
      name: "mode",
      fieldType: "string",
      required: true,
      defaultValue: null,
      secret: false,
      description: "",
      choices: [],
      minimum: null,
      maximum: null,
    },
  ];
  const resolved = resolveConfig({}, fields);
  assert.deepEqual(resolved.config, {});
  assert.ok(resolved.issues.some((entry) => entry.code === "missing_field"));
});

test("config helpers redact and split secrets", () => {
  const fields: ConfigField[] = [
    {
      name: "token",
      fieldType: "secret",
      required: true,
      defaultValue: null,
      secret: true,
      description: "",
      choices: [],
      minimum: null,
      maximum: null,
    },
    {
      name: "mode",
      fieldType: "string",
      required: false,
      defaultValue: "fast",
      secret: false,
      description: "",
      choices: [],
      minimum: null,
      maximum: null,
    },
  ];
  assert.deepEqual(redactConfig({ token: "abc", mode: "fast" }, fields), {
    token: "[REDACTED]",
    mode: "fast",
  });
  const split = splitSecrets({ token: "abc", mode: "fast" }, fields);
  assert.deepEqual(split.secrets, { token: "abc" });
  assert.deepEqual(split.publicValues, { mode: "fast" });
  assert.equal(fieldIsSecret(fields[0]), true);
  assert.equal(fieldIsSecret(fields[1]), false);
  assert.deepEqual(defaultConfig(fields), { mode: "fast" });
  assert.deepEqual(requiredSecretNames(fields), ["token"]);
});

test("manifest accessors expose commands and effective schemas", () => {
  const manifest = markdownExporterManifest();
  const command = commandFor(manifest, "export");
  assert.ok(command);
  assert.equal(commandFor(manifest, "missing"), null);
  assert.equal(configFieldFor(manifest, "heading")?.name, "heading");
  assert.equal(configFieldFor(manifest, "missing"), null);
  assert.deepEqual(manifestCapabilities(manifest), ["export", "read"]);
  assert.deepEqual(commandRequiresCapabilities(command), ["export", "read"]);
  const schemas = effectiveSchemas(manifest, command);
  assert.equal(schemas.input.name, "markdown_input");
  assert.equal(schemas.output.name, "markdown_output");
});

test("manifest summary carries checksums and metadata", () => {
  const manifest = csvImporterManifest();
  const summary = manifestSummary(manifest);
  assert.equal(summary.id, "csv-importer");
  assert.deepEqual(summary.command_ids, ["import"]);
  assert.deepEqual(summary.config_fields, ["delimiter", "skip_empty"]);
  assert.deepEqual(summary.secret_fields, []);
  assert.match(String(summary.checksum), /^[0-9a-f]{8}$/);
});

test("broker records consent only for declared capabilities", () => {
  const broker = emptyBrokerState();
  const recorded = recordConsent(
    broker,
    "markdown-exporter",
    ["read"],
    ["read", "export"],
  );
  assert.equal(recorded.record.consentId, "consent-000001");
  assert.equal(recorded.record.decision, "granted");
  assert.equal(recorded.state.sequence, 1);
  assert.throws(
    () => recordConsent(broker, "markdown-exporter", ["import"], ["read"]),
    /did not request/,
  );
  assert.throws(
    () => recordConsent(broker, "markdown-exporter", [], ["read"]),
    /at least one capability/,
  );
});

test("broker grants require a granted consent", () => {
  const broker = emptyBrokerState();
  assert.throws(
    () => grantCapability(broker, "markdown-exporter", "read", ["read"]),
    /Explicit consent/,
  );
  const denied = recordConsent(
    broker,
    "markdown-exporter",
    ["read"],
    ["read"],
    ConsentDecision.DENIED,
  );
  assert.throws(
    () =>
      grantCapability(
        denied.state,
        "markdown-exporter",
        "read",
        ["read"],
        denied.record.consentId,
      ),
    /Explicit consent/,
  );
  const granted = recordConsent(
    denied.state,
    "markdown-exporter",
    ["read"],
    ["read"],
    ConsentDecision.GRANTED,
  );
  const result = grantCapability(granted.state, "markdown-exporter", "read", [
    "read",
  ]);
  assert.equal(result.grant.consentId, granted.record.consentId);
  assert.equal(result.grant.revision, 1);
  assert.deepEqual(grantedCapabilities(result.state, "markdown-exporter"), [
    "read",
  ]);
});

test("broker applies consent in bulk and revokes on denial", () => {
  const broker = emptyBrokerState();
  const outcome = applyConsent(
    broker,
    "markdown-exporter",
    ["read", "export"],
    ["read", "export"],
  );
  assert.equal(outcome.grants.length, 2);
  assert.deepEqual(grantedCapabilities(outcome.state, "markdown-exporter"), [
    "export",
    "read",
  ]);
  const denied = applyConsent(
    outcome.state,
    "markdown-exporter",
    ["read", "export"],
    ["read", "export"],
    ConsentDecision.DENIED,
  );
  assert.deepEqual(grantedCapabilities(denied.state, "markdown-exporter"), []);
  assert.equal(denied.grants.length, 2);
});

test("broker checks grants against the latest consent", () => {
  const broker = seededBroker();
  const allowed = checkCapability(broker, "markdown-exporter", "read");
  assert.equal(allowed.allowed, true);
  assert.equal(allowed.consentId, "consent-000001");
  const missing = checkCapability(broker, "markdown-exporter", "export");
  assert.equal(missing.allowed, false);
  assert.equal(missing.reason, "No active grant");
  const unknown = checkCapability(broker, "ghost", "read", false);
  assert.equal(unknown.reason, "Adapter is not installed");
  const afterDenial = recordConsent(
    broker,
    "markdown-exporter",
    ["read"],
    ["read", "export"],
    ConsentDecision.DENIED,
  ).state;
  assert.equal(
    checkCapability(afterDenial, "markdown-exporter", "read").reason,
    "Consent is no longer granted",
  );
  assert.equal(hasCapability(afterDenial, "markdown-exporter", "read"), false);
});

test("broker revokes single capabilities and everything", () => {
  const broker = seededBroker();
  const single = revokeCapability(broker, "markdown-exporter", "read", "done");
  assert.ok(single.revoked);
  assert.equal(single.revoked?.granted, false);
  assert.deepEqual(grantedCapabilities(single.state, "markdown-exporter"), []);
  assert.equal(
    revokeCapability(single.state, "markdown-exporter", "read").revoked,
    null,
  );
  const many = revokeAll(seededBroker(), "markdown-exporter");
  assert.deepEqual(many.revoked, ["read"]);
  assert.deepEqual(grantedCapabilities(many.state, "markdown-exporter"), []);
});

test("broker reports pending capabilities and summaries", () => {
  const broker = seededBroker();
  assert.deepEqual(
    pendingCapabilities(broker, "markdown-exporter", ["read", "export"]),
    ["export"],
  );
  const summary = brokerSummary(broker, "markdown-exporter", [
    "read",
    "export",
  ]);
  assert.deepEqual(summary.granted, ["read"]);
  assert.deepEqual(summary.pending, ["export"]);
  assert.equal(summary.latestConsent?.consentId, "consent-000001");
  assert.equal(
    brokerSummary(emptyBrokerState(), "x", ["write"]).requiresConsent,
    true,
  );
  assert.deepEqual(
    deniedCapabilities(broker, "markdown-exporter", ["read", "export"]).map(
      (entry) => entry.capability,
    ),
    ["export"],
  );
});

test("broker counts and round trips snapshots", () => {
  const outcome = applyConsent(
    emptyBrokerState(),
    "markdown-exporter",
    ["read"],
    ["read"],
  );
  const denied = recordConsent(
    outcome.state,
    "markdown-exporter",
    ["read"],
    ["read"],
    ConsentDecision.DENIED,
  ).state;
  assert.deepEqual(consentCounts(denied), {
    granted: 1,
    denied: 1,
    revoked: 0,
  });
  assert.equal(grantsFor(denied).length, 1);
  assert.equal(
    latestConsentFor(denied, "markdown-exporter")?.decision,
    "denied",
  );
  const snapshot = brokerSnapshot(denied);
  const restored = restoreBrokerState(snapshot);
  assert.equal(restored.consents.length, 2);
  assert.deepEqual(restored.grants, denied.grants);
  assert.deepEqual(restoreBrokerState(null), emptyBrokerState());
});

test("registry installs adapters with revisions and sequences", () => {
  const registry = seedRegistry();
  assert.equal(registryCount(registry), 3);
  assert.equal(registry.sequence, 3);
  assert.ok(adapterById(registry, "markdown-exporter"));
  assert.equal(adapterById(registry, "ghost"), null);
  assert.throws(() => requireAdapter(registry, "ghost"), /Unknown adapter/);
  assert.equal(revisionOf(registry, "markdown-exporter"), 1);
  assert.equal(
    manifestOf(registry, "markdown-exporter")?.id,
    "markdown-exporter",
  );
  assert.deepEqual(requestedCapabilities(registry, "markdown-exporter"), [
    "export",
    "read",
  ]);
  assert.equal(requestedCapabilities(registry, "ghost"), null);
  assert.equal(allAdapters(registry).length, 3);
  assert.equal(registrySummaries(registry).length, 3);
});

test("registry rejects duplicates and invalid config", () => {
  const registry = seedRegistry();
  assert.throws(
    () => installAdapter(registry, markdownExporterManifest()),
    /already installed/,
  );
  assert.throws(
    () =>
      installAdapter(emptyRegistryState(), secretDemoManifest(), {
        config: { endpoint: "https://example.invalid" },
      }),
    /Missing secret/,
  );
  assert.throws(
    () =>
      installAdapter(emptyRegistryState(), markdownExporterManifest(), {
        secrets: { nope: "x" },
      }),
    /Unknown config field/,
  );
  assert.throws(
    () =>
      installAdapter(emptyRegistryState(), markdownExporterManifest(), {
        config: { heading: "h9" },
      }),
    /must be one of/,
  );
});

test("registry stores secrets as references only", () => {
  const installed = installAdapter(emptyRegistryState(), secretDemoManifest(), {
    secrets: { token: "hidden-value" },
  });
  assert.deepEqual(installed.installation.secretRefs, ["token"]);
  assert.equal(installed.installation.config.token, undefined);
  assert.ok(
    !JSON.stringify(registrySnapshot(installed.state)).includes("hidden-value"),
  );
});

test("registry enables, disables and configures with revisions", () => {
  let registry = seedRegistry();
  registry = disableAdapter(registry, "markdown-exporter");
  assert.equal(revisionOf(registry, "markdown-exporter"), 2);
  assert.equal(enabledAdapters(registry).length, 2);
  registry = disableAdapter(registry, "markdown-exporter");
  assert.equal(revisionOf(registry, "markdown-exporter"), 2);
  registry = enableAdapter(registry, "markdown-exporter");
  assert.equal(revisionOf(registry, "markdown-exporter"), 3);
  registry = configureAdapter(registry, "markdown-exporter", { heading: "h2" });
  assert.equal(
    adapterById(registry, "markdown-exporter")?.config.heading,
    "h2",
  );
  assert.equal(revisionOf(registry, "markdown-exporter"), 4);
  assert.throws(
    () => configureAdapter(registry, "markdown-exporter", { heading: "h9" }),
    /must be one of/,
  );
  assert.throws(
    () => configureAdapter(registry, "markdown-exporter", {}, { nope: "x" }),
    /Unknown config field/,
  );
});

test("registry uninstalls adapters", () => {
  const registry = seedRegistry();
  const removed = uninstallAdapter(registry, "markdown-exporter");
  assert.equal(removed.removed, true);
  assert.equal(adapterById(removed.state, "markdown-exporter"), null);
  assert.equal(
    uninstallAdapter(removed.state, "markdown-exporter").removed,
    false,
  );
});

test("registry looks up adapters by capability", () => {
  const registry = seedRegistry();
  assert.deepEqual(
    adaptersByCapability(registry, "import").map((entry) => entry.adapterId),
    ["csv-importer"],
  );
  assert.deepEqual(
    adaptersByCapability(registry, "export").map((entry) => entry.adapterId),
    ["markdown-exporter"],
  );
  assert.deepEqual(
    adaptersByCapability(registry, "write").map((entry) => entry.adapterId),
    ["json-transformer"],
  );
  assert.deepEqual(capabilityMatrix(registry), {
    export: ["markdown-exporter"],
    import: ["csv-importer"],
    read: ["csv-importer", "json-transformer", "markdown-exporter"],
    write: ["json-transformer"],
  });
});

test("registry resolves configuration with secrets and overrides", () => {
  const installed = installAdapter(emptyRegistryState(), secretDemoManifest(), {
    secrets: { token: "abc" },
  });
  const resolved = resolvedConfig(
    installed.installation,
    { token: "abc" },
    { endpoint: "https://example.invalid/x" },
  );
  assert.deepEqual(resolved.issues, []);
  assert.equal(resolved.config.endpoint, "https://example.invalid/x");
  assert.equal(resolved.config.token, "abc");
  const summary = summaryOf(installed.installation);
  assert.deepEqual(summary.commandIds, ["preview"]);
  assert.equal(summary.enabled, true);
});

test("registry toggles idempotently and restores snapshots", () => {
  let registry = seedRegistry();
  registry = setAdapterEnabled(registry, "csv-importer", false);
  assert.equal(adapterById(registry, "csv-importer")?.enabled, false);
  const same = setAdapterEnabled(registry, "csv-importer", false);
  assert.equal(same, registry);
  const snapshot = registrySnapshot(registry);
  const restored = restoreRegistryState(snapshot);
  assert.equal(registryCount(restored), 3);
  assert.equal(revisionOf(restored, "csv-importer"), 2);
  assert.deepEqual(restoreRegistryState(undefined), emptyRegistryState());
  assert.throws(
    () => requireAdapter(emptyRegistryState(), "ghost"),
    /Unknown adapter/,
  );
});

test("runtime registers and unregisters handlers", () => {
  const registry = seedRegistry();
  let runtime = emptyRuntimeState();
  runtime = registerExampleHandlers(runtime, registry);
  assert.deepEqual(registeredHandlers(runtime), [
    "csv-importer:import",
    "json-transformer:transform",
    "markdown-exporter:export",
  ]);
  assert.equal(missingHandlers(runtime, registry).length, 0);
  assert.ok(handlerFor(runtime, "csv-importer", "import"));
  runtime = unregisterHandler(runtime, "csv-importer", "import");
  assert.equal(handlerFor(runtime, "csv-importer", "import"), null);
  assert.deepEqual(missingHandlers(runtime, registry), ["csv-importer:import"]);
  assert.throws(
    () =>
      registerHandler(runtime, registry, "csv-importer", "missing", () => ({})),
    /no command/,
  );
  assert.throws(
    () => registerHandler(runtime, registry, "ghost", "run", () => ({})),
    /Unknown adapter/,
  );
  assert.equal(handlerKey("a", "b"), "a:b");
});

test("runtime invokes the markdown exporter", () => {
  const registry = seedRegistry();
  let broker = emptyBrokerState();
  broker = applyConsent(
    broker,
    "markdown-exporter",
    ["read", "export"],
    ["read", "export"],
  ).state;
  const runtime = registerExampleHandlers(emptyRuntimeState(), registry);
  const outcome = invokeByCommand(
    runtime,
    registry,
    broker,
    "markdown-exporter",
    "export",
    { title: "Hello", body: "World", tags: ["a", "b"] },
  );
  assert.equal(outcome.response.status, HandoffStatus.OK);
  assert.equal(responseOk(outcome.response), true);
  assert.equal(outcome.response.output?.tag_count, 2);
  assert.match(String(outcome.response.output?.markdown), /^# Hello/);
  assert.equal(outcome.audit[0].action, AuditAction.INVOKE);
  assert.match(
    describeResponse(outcome.response),
    /markdown-exporter:export ok/,
  );
});

test("runtime invokes the json transformer", () => {
  const registry = seedRegistry();
  const broker = applyConsent(
    emptyBrokerState(),
    "json-transformer",
    ["read", "write"],
    ["read", "write"],
  ).state;
  const runtime = registerExampleHandlers(emptyRuntimeState(), registry);
  const outcome = invokeByCommand(
    runtime,
    registry,
    broker,
    "json-transformer",
    "transform",
    { document: { b: { z: 1, a: 2 }, a: 3 }, operation: "sort_keys" },
  );
  assert.equal(outcome.response.status, HandoffStatus.OK);
  assert.deepEqual(Object.keys(outcome.response.output?.result as object), [
    "a",
    "b",
  ]);
  const upper = invokeByCommand(
    outcome.runtime,
    registry,
    broker,
    "json-transformer",
    "transform",
    { document: { a: { b: 1 } }, operation: "uppercase_keys" },
  );
  assert.deepEqual(upper.response.output?.result, { A: { B: 1 } });
  assert.equal(upper.response.output?.changed_keys, 2);
  const compact = invokeByCommand(
    upper.runtime,
    registry,
    broker,
    "json-transformer",
    "transform",
    { document: { b: 1, a: 2 }, operation: "compact" },
  );
  assert.equal(compact.response.output?.result, '{"a":2,"b":1}');
});

test("runtime invokes the csv importer", () => {
  const registry = seedRegistry();
  const broker = applyConsent(
    emptyBrokerState(),
    "csv-importer",
    ["read", "import"],
    ["read", "import"],
  ).state;
  const runtime = registerExampleHandlers(emptyRuntimeState(), registry);
  const outcome = invokeByCommand(
    runtime,
    registry,
    broker,
    "csv-importer",
    "import",
    { csv: "name,score\nada,10\ngrace,20\n", has_header: true },
  );
  assert.equal(outcome.response.status, HandoffStatus.OK);
  assert.equal(outcome.response.output?.row_count, 2);
  assert.equal(outcome.response.output?.column_count, 2);
  const rows = outcome.response.output?.rows as Record<string, string>[];
  assert.deepEqual(rows[0], { name: "ada", score: "10" });
});

test("csv parsing handles quoted cells", () => {
  assert.deepEqual(parseCsvLine('"a,b",c', ","), ["a,b", "c"]);
  assert.deepEqual(parseCsvLine('"say ""hi""",z', ","), ['say "hi"', "z"]);
  assert.deepEqual(parseCsvLine("a;b;c", ";"), ["a", "b", "c"]);
});

test("csv handler validates its configuration", () => {
  assert.throws(() => importCsvHandler({ csv: "  " }, {}), /empty/);
  assert.throws(
    () => importCsvHandler({ csv: "a\n1\n" }, { delimiter: "::" }),
    /single character/,
  );
  const noHeader = importCsvHandler({ csv: "1,2\n3\n", has_header: false }, {});
  assert.deepEqual(noHeader.rows, [
    { column_1: "1", column_2: "2" },
    { column_1: "3" },
  ]);
});

test("markdown handler validates input", () => {
  assert.throws(() => exportMarkdownHandler({}, {}), /Title is required/);
  const output = exportMarkdownHandler(
    { title: "T", tags: ["x"] },
    { heading: "h2" },
  );
  assert.match(String(output.markdown), /^## T/);
  const json = jsonTransformHandler(
    { document: { a: 1 }, operation: "sort_keys" },
    {},
  );
  assert.deepEqual(json.result, { a: 1 });
  assert.throws(
    () => jsonTransformHandler({ document: {}, operation: "shout" }, {}),
    /Unsupported operation/,
  );
});

test("runtime denies invocations without capabilities", () => {
  const registry = seedRegistry();
  const runtime = registerExampleHandlers(emptyRuntimeState(), registry);
  const outcome = invokeByCommand(
    runtime,
    registry,
    emptyBrokerState(),
    "markdown-exporter",
    "export",
    { title: "x" },
  );
  assert.equal(outcome.response.status, HandoffStatus.DENIED);
  assert.equal(outcome.response.errorCode, "capability_denied");
  assert.deepEqual(outcome.audit[0].fields?.missing, ["export", "read"]);
});

test("runtime rejects disabled, unknown and missing adapters", () => {
  let registry = seedRegistry();
  const runtime = registerExampleHandlers(emptyRuntimeState(), registry);
  registry = disableAdapter(registry, "markdown-exporter");
  const disabled = invokeByCommand(
    runtime,
    registry,
    seededBroker(),
    "markdown-exporter",
    "export",
    { title: "x" },
  );
  assert.equal(disabled.response.status, HandoffStatus.DISABLED);
  const unknown = invokeByCommand(
    runtime,
    registry,
    emptyBrokerState(),
    "ghost",
    "run",
  );
  assert.equal(unknown.response.status, HandoffStatus.UNKNOWN_ADAPTER);
  const missingCommand = invokeByCommand(
    runtime,
    registry,
    emptyBrokerState(),
    "csv-importer",
    "missing",
  );
  assert.equal(missingCommand.response.status, HandoffStatus.UNKNOWN_COMMAND);
});

test("runtime validates request shape", () => {
  const registry = seedRegistry();
  const runtime = registerExampleHandlers(emptyRuntimeState(), registry);
  const outcome = invokeAdapter(runtime, registry, emptyBrokerState(), {
    requestId: "not-a-handoff",
    adapterId: "Bad Id",
    commandId: "Bad Command",
    payload: {},
    config: {},
  });
  assert.equal(outcome.response.status, HandoffStatus.INVALID_INPUT);
  assert.equal(outcome.response.errorCode, "invalid_request");
  assert.ok(outcome.response.issues.length >= 3);
});

test("runtime validates input and output against schemas", () => {
  const registry = seedRegistry();
  const broker = applyConsent(
    emptyBrokerState(),
    "markdown-exporter",
    ["read", "export"],
    ["read", "export"],
  ).state;
  let runtime = registerExampleHandlers(emptyRuntimeState(), registry);
  const invalidInput = invokeByCommand(
    runtime,
    registry,
    broker,
    "markdown-exporter",
    "export",
    {},
  );
  assert.equal(invalidInput.response.status, HandoffStatus.INVALID_INPUT);
  assert.equal(invalidInput.response.errorCode, "invalid_input");
  runtime = registerHandler(
    runtime,
    registry,
    "markdown-exporter",
    "export",
    () => ({ markdown: 42 }),
  );
  const invalidOutput = invokeByCommand(
    runtime,
    registry,
    broker,
    "markdown-exporter",
    "export",
    { title: "x" },
  );
  assert.equal(invalidOutput.response.status, HandoffStatus.INVALID_OUTPUT);
  assert.ok(invalidOutput.response.issues.length > 0);
  runtime = registerHandler(
    runtime,
    registry,
    "markdown-exporter",
    "export",
    () => [1, 2] as unknown as Record<string, unknown>,
  );
  const nonObject = invokeByCommand(
    runtime,
    registry,
    broker,
    "markdown-exporter",
    "export",
    { title: "x" },
  );
  assert.equal(nonObject.response.status, HandoffStatus.INVALID_OUTPUT);
});

test("runtime maps handler exceptions to failures", () => {
  const registry = seedRegistry();
  const broker = applyConsent(
    emptyBrokerState(),
    "markdown-exporter",
    ["read", "export"],
    ["read", "export"],
  ).state;
  let runtime = registerExampleHandlers(emptyRuntimeState(), registry);
  runtime = registerHandler(
    runtime,
    registry,
    "markdown-exporter",
    "export",
    () => {
      throw new Error("boom");
    },
  );
  const failed = invokeByCommand(
    runtime,
    registry,
    broker,
    "markdown-exporter",
    "export",
    { title: "x" },
  );
  assert.equal(failed.response.status, HandoffStatus.FAILED);
  assert.equal(failed.response.errorCode, "handler_error");
  assert.match(failed.response.errorMessage, /boom/);
});

test("runtime reports missing handlers", () => {
  const registry = seedRegistry();
  const broker = applyConsent(
    emptyBrokerState(),
    "markdown-exporter",
    ["read", "export"],
    ["read", "export"],
  ).state;
  const outcome = invokeByCommand(
    emptyRuntimeState(),
    registry,
    broker,
    "markdown-exporter",
    "export",
    { title: "x" },
  );
  assert.equal(outcome.response.status, HandoffStatus.FAILED);
  assert.equal(outcome.response.errorCode, "handler_missing");
});

test("runtime rejects invalid config values", () => {
  const registry = seedRegistry();
  const broker = applyConsent(
    emptyBrokerState(),
    "markdown-exporter",
    ["read", "export"],
    ["read", "export"],
  ).state;
  const runtime = registerExampleHandlers(emptyRuntimeState(), registry);
  const outcome = invokeByCommand(
    runtime,
    registry,
    broker,
    "markdown-exporter",
    "export",
    { title: "x" },
    { config: { heading: "h9" } },
  );
  assert.equal(outcome.response.status, HandoffStatus.INVALID_INPUT);
  assert.equal(outcome.response.errorCode, "invalid_config");
});

test("runtime passes secrets to handlers but redacts audit fields", () => {
  const registry = installAdapter(emptyRegistryState(), secretDemoManifest(), {
    secrets: { token: "top-secret" },
  }).state;
  const broker = applyConsent(
    emptyBrokerState(),
    "webhook-notifier",
    ["read"],
    ["read", "write"],
  ).state;
  let runtime = registerExampleHandlers(emptyRuntimeState(), registry);
  let seen: Record<string, unknown> = {};
  runtime = registerHandler(
    runtime,
    registry,
    "webhook-notifier",
    "preview",
    (payload, config) => {
      seen = { ...config };
      return { preview: String(payload.message) };
    },
  );
  const outcome = invokeByCommand(
    runtime,
    registry,
    broker,
    "webhook-notifier",
    "preview",
    { message: "hello" },
    { secrets: { token: "top-secret" } },
  );
  assert.equal(outcome.response.status, HandoffStatus.OK);
  assert.equal(seen.token, "top-secret");
  assert.ok(!JSON.stringify(outcome.audit).includes("top-secret"));
});

test("handoff request ids are monotonic", () => {
  const runtime = emptyRuntimeState();
  const first = makeHandoffRequest(runtime, {
    adapterId: "markdown-exporter",
    commandId: "export",
  });
  assert.equal(first.request.requestId, "handoff-000001");
  const second = makeHandoffRequest(first.runtime, {
    adapterId: "markdown-exporter",
    commandId: "export",
  });
  assert.equal(second.request.requestId, "handoff-000002");
  const explicit = makeHandoffRequest(second.runtime, {
    adapterId: "markdown-exporter",
    commandId: "export",
    requestId: "handoff-000099",
  });
  assert.equal(explicit.request.requestId, "handoff-000099");
});

test("example handlers cover the demo adapters", () => {
  const handlers = exampleHandlers();
  assert.deepEqual(Object.keys(handlers).sort(), [
    "csv-importer:import",
    "json-transformer:transform",
    "markdown-exporter:export",
  ]);
});

test("audit log appends sequenced entries", () => {
  let log = emptyAuditLog();
  const first = appendAudit(log, {
    action: "install",
    outcome: "ok",
    adapterId: "markdown-exporter",
    fields: { version: "1.0.0" },
  });
  log = first.log;
  assert.equal(first.entry.sequence, 1);
  const second = appendAudit(log, {
    action: "consent_granted",
    outcome: "ok",
    adapterId: "markdown-exporter",
  });
  log = second.log;
  assert.equal(second.entry.sequence, 2);
  assert.equal(log.entries.length, 2);
  assert.equal(log.revision, 2);
  const many = appendAuditMany(log, [
    { action: "invoke", outcome: "ok" },
    { action: "invoke_denied", outcome: "denied" },
  ]);
  assert.equal(many.entries.length, 4);
  assert.deepEqual(
    auditTail(many, 2).map((entry) => entry.action),
    ["invoke", "invoke_denied"],
  );
  assert.deepEqual(auditTail(many, 0), []);
});

test("audit log filters and summarizes", () => {
  const log = appendAuditMany(emptyAuditLog(), [
    { action: "install", outcome: "ok", adapterId: "a" },
    { action: "invoke", outcome: "ok", adapterId: "a" },
    { action: "invoke_denied", outcome: "denied", adapterId: "b" },
  ]);
  assert.equal(filterAudit(log, "a").length, 2);
  assert.equal(auditByAction(log, "install").length, 1);
  assert.equal(auditByOutcome(log, "denied").length, 1);
  assert.deepEqual(auditAdapters(log), ["a", "b"]);
  assert.deepEqual(auditCounts(log), {
    install: 1,
    invoke: 1,
    invoke_denied: 1,
  });
  assert.deepEqual(auditOutcomeCounts(log), { ok: 2, denied: 1 });
  assert.equal(auditDigest(log), auditDigest(log));
  assert.notEqual(auditDigest(log), auditDigest(emptyAuditLog()));
  assert.equal(auditLines(log, "b").length, 1);
  assert.match(summarizeAudit(log), /3 entries/);
  assert.equal(summarizeAudit(emptyAuditLog()), "No audit entries");
  assert.equal(lastAuditFor(log, "a")?.action, "invoke");
  assert.equal(lastAuditFor(log, "c"), null);
  assert.match(formatAuditEntry(log.entries[0]), /^#0001 install ok a/);
});

test("audit log honors its retention limit and restores", () => {
  const drafts = Array.from({ length: MAX_AUDIT_ENTRIES + 5 }, (_, index) => ({
    action: "invoke" as const,
    outcome: "ok" as const,
    adapterId: `a${index % 2}`,
  }));
  const log = appendAuditMany(emptyAuditLog(), drafts);
  assert.equal(log.entries.length, MAX_AUDIT_ENTRIES);
  assert.equal(log.entries[0].sequence, 6);
  const restored = restoreAuditLog(auditSnapshot(log));
  assert.equal(restored.entries.length, MAX_AUDIT_ENTRIES);
  assert.equal(restoreAuditLog("nope").entries.length, 0);
});

test("local service exposes every route", () => {
  const service = new LocalIntegrationsService();
  assert.equal(INTEGRATION_ROUTES.length, 15);
  assert.deepEqual([...INTEGRATION_ROUTES].sort(), INTEGRATION_ROUTES);
  assert.equal(service.summaries().length, 3);
  assert.equal(service.nextRequestId(), "ireq-000001");
  assert.equal(service.nextRequestId(), "ireq-000002");
});

test("local service handles list and get envelopes", () => {
  const service = new LocalIntegrationsService();
  const listed = service.handle({
    route: ROUTE_LIST,
    payload: {},
    requestId: service.nextRequestId(),
  });
  assert.equal(isApiEnvelope(listed), true);
  const enabled = service.handle({
    route: ROUTE_LIST,
    payload: { enabled: true },
    requestId: service.nextRequestId(),
  });
  assert.equal(isApiEnvelope(enabled), true);
  const one = service.handle({
    route: ROUTE_GET,
    payload: { adapter_id: "markdown-exporter" },
    requestId: service.nextRequestId(),
  });
  assert.equal(isApiEnvelope(one), true);
  const missing = service.handle({
    route: ROUTE_GET,
    payload: { adapter_id: "ghost" },
    requestId: service.nextRequestId(),
  });
  assert.equal(isApiFailure(missing), true);
});

test("local service consent, grant and invoke flow", () => {
  const client = new IntegrationsClient();
  const consent = client.consent("markdown-exporter", ["read", "export"]);
  assert.equal((consent.consent as { decision: string }).decision, "granted");
  assert.equal(client.grantedFor("markdown-exporter").length, 2);
  const response = client.invoke("markdown-exporter", "export", {
    title: "Hello",
    body: "World",
  });
  assert.equal(response.status, HandoffStatus.OK);
  assert.equal(response.output?.line_count, 3);
  assert.equal(client.requestCount(), 2);
});

test("local service denies invocation before consent", () => {
  const client = new IntegrationsClient();
  const response = client.invoke("csv-importer", "import", { csv: "a\n1\n" });
  assert.equal(response.status, HandoffStatus.DENIED);
  const pending = client.pendingFor("csv-importer");
  assert.deepEqual(pending, ["import", "read"]);
  assert.equal(client.grantedFor("csv-importer").length, 0);
});

test("local service validates and snapshots", () => {
  const service = new LocalIntegrationsService();
  const health = service.handle({
    route: ROUTE_HEALTH,
    payload: {},
    requestId: service.nextRequestId(),
  });
  assert.equal(isApiEnvelope(health), true);
  const snapshot = service.handle({
    route: ROUTE_SNAPSHOT,
    payload: {},
    requestId: service.nextRequestId(),
  });
  assert.equal(isApiEnvelope(snapshot), true);
  const data = (snapshot as { data: Record<string, unknown> }).data;
  assert.equal(data.version, "1");
  assert.match(String(data.checksum), /^[0-9a-f]{8}$/);
  const restored = new LocalIntegrationsService({ seed: false });
  restored.restore(data);
  assert.equal(restored.summaries().length, 3);
  assert.equal(restored.validateIssues().length, 0);
});

test("local service audit route returns lines", () => {
  const service = new LocalIntegrationsService();
  const reply = service.handle({
    route: ROUTE_AUDIT,
    payload: { limit: 2 },
    requestId: service.nextRequestId(),
  });
  const data = (reply as { data: string[] }).data;
  assert.equal(data.length, 2);
  assert.match(data[0], /install/);
  const filtered = service.handle({
    route: ROUTE_AUDIT,
    payload: { adapter_id: "csv-importer" },
    requestId: service.nextRequestId(),
  });
  assert.equal((filtered as { data: string[] }).data.length, 1);
});

test("local service install, configure, toggle and uninstall", () => {
  const service = new LocalIntegrationsService({ seed: false });
  const installed = service.handle({
    route: ROUTE_INSTALL,
    payload: { manifest: markdownExporterManifest() },
    requestId: service.nextRequestId(),
  });
  assert.equal(isApiEnvelope(installed), true);
  const configured = service.handle({
    route: "integrations.configure",
    payload: { adapter_id: "markdown-exporter", config: { heading: "h2" } },
    requestId: service.nextRequestId(),
  });
  assert.equal(isApiEnvelope(configured), true);
  const disabled = service.handle({
    route: "integrations.disable",
    payload: { adapter_id: "markdown-exporter" },
    requestId: service.nextRequestId(),
  });
  assert.equal(isApiEnvelope(disabled), true);
  assert.equal(service.registry.adapters["markdown-exporter"].enabled, false);
  service.handle({
    route: "integrations.enable",
    payload: { adapter_id: "markdown-exporter" },
    requestId: service.nextRequestId(),
  });
  assert.equal(service.registry.adapters["markdown-exporter"].enabled, true);
  const removed = service.handle({
    route: "integrations.uninstall",
    payload: { adapter_id: "markdown-exporter" },
    requestId: service.nextRequestId(),
  });
  assert.equal(isApiEnvelope(removed), true);
  assert.equal(service.registry.adapters["markdown-exporter"], undefined);
});

test("local service maps failures to api errors", () => {
  const service = new LocalIntegrationsService();
  const duplicate = service.handle({
    route: ROUTE_INSTALL,
    payload: { manifest: markdownExporterManifest() },
    requestId: service.nextRequestId(),
  });
  assert.equal(isApiFailure(duplicate), true);
  assert.equal(
    (duplicate as { error: { code: string } }).error.code,
    "duplicate_adapter",
  );
  const unknownRoute = service.handle({
    route: "integrations.teleport",
    payload: {},
    requestId: service.nextRequestId(),
  });
  assert.equal(
    (unknownRoute as { error: { code: string } }).error.code,
    "unknown_route",
  );
  const invalid = service.handle({
    route: ROUTE_CONSENT,
    payload: { adapter_id: "markdown-exporter", capabilities: ["import"] },
    requestId: service.nextRequestId(),
  });
  assert.equal(
    (invalid as { error: { code: string } }).error.code,
    "capability_denied",
  );
});

test("invoke route round trips through envelopes", () => {
  const service = new LocalIntegrationsService();
  service.handle({
    route: ROUTE_CONSENT,
    payload: {
      adapter_id: "json-transformer",
      capabilities: ["read", "write"],
    },
    requestId: service.nextRequestId(),
  });
  const reply = service.handle({
    route: ROUTE_INVOKE,
    payload: {
      adapter_id: "json-transformer",
      command_id: "transform",
      payload: { document: { b: 2, a: 1 }, operation: "uppercase_keys" },
    },
    requestId: service.nextRequestId(),
  });
  assert.equal(isApiEnvelope(reply), true);
  const data = (reply as { data: { response: { status: string } } }).data;
  assert.equal(data.response.status, "ok");
});

test("client throws typed errors for failed routes", () => {
  const client = createIntegrationsClient();
  assert.throws(
    () => client.getAdapter("ghost"),
    (error: unknown) =>
      error instanceof IntegrationsClientError &&
      error.code === "unknown_adapter",
  );
  try {
    client.consent("markdown-exporter", ["import"]);
    assert.fail("expected an error");
  } catch (error) {
    assert.ok(error instanceof IntegrationsClientError);
    assert.match(describeClientError(error), /capability_denied/);
  }
});

test("client audit, health, validate and snapshot", () => {
  const client = new IntegrationsClient();
  assert.ok(client.audit().length >= 3);
  assert.equal(client.health().status, "ok");
  assert.equal((client.validate() as { ok: boolean }).ok, true);
  assert.equal(client.snapshot().version, "1");
  assert.equal(client.requestCount(), 4);
});

test("example payloads are useful for each demo adapter", () => {
  assert.deepEqual(
    examplePayload("markdown-exporter", "export").title,
    "Sample note",
  );
  assert.equal(
    examplePayload("json-transformer", "transform").operation,
    "sort_keys",
  );
  assert.match(
    String(examplePayload("csv-importer", "import").csv),
    /name,score/,
  );
  assert.deepEqual(examplePayload("unknown", "none"), {});
});

test("secret demo manifest is valid and requires a secret", () => {
  const manifest = secretDemoManifest();
  assert.deepEqual(validateManifest(manifestToWire(manifest)), []);
  assert.deepEqual(
    manifest.configFields
      .filter((entry) => entry.secret)
      .map((entry) => entry.name),
    ["token"],
  );
  assert.equal(
    manifest.configFields.find((entry) => entry.name === "endpoint")
      ?.defaultValue,
    "https://example.invalid/hook",
  );
});
