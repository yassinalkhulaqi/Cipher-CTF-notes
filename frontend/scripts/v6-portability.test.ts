import assert from "node:assert/strict";
import test from "node:test";

import {
  DEFAULT_EXPORT_OPTIONS,
  DEFAULT_PRUNE_POLICY,
  DiffKind,
  DuplicatePolicy,
  EntryKind,
  FORMAT_NAME,
  MergeStrategy,
  ResolutionStrategy,
  Tone,
  TransferStatus,
  VAULT_SCHEMA,
  WIZARD_STEPS,
  WizardStep,
  canonicalJson,
  clamp,
  comparePaths,
  errorMessage,
  formatBytes,
  isApiEnvelope,
  isApiFailure,
  isArchive,
  isCollectionName,
  isSha256,
  issue,
  makeExportOptions,
  makePrunePolicy,
  normalizePath,
  parseDiffKind,
  parseDuplicatePolicy,
  parseEntryKind,
  parseMergeStrategy,
  parseResolution,
  parseWizardStep,
  percent,
  previewChecksum,
  renderSchema,
  schemaGeneration,
  shortDigest,
  sortByPath,
  truncate,
  type Archive,
  type ArchiveEntry,
  type ArchiveManifest,
  type LocalDocument,
  type RestoreEntry,
} from "../src/features/v6-portability/types";
import {
  archiveSummary,
  buildPlan,
  canApply,
  classifyDiff,
  diffLabel,
  diffManifest,
  diffTone,
  documentIndex,
  duplicatePaths,
  entryCollections,
  filterEntries,
  localIndex,
  manifestIndex,
  manifestIsUsable,
  manifestIssues,
  mergePreview,
  pendingConflicts,
  planConflicts,
  planEntry,
  planIssues,
  redactBody,
  redactedFieldCount,
  resolutionDescription,
  resolutionLabel,
  resolveAll,
  resolveEntry,
  schemaCompatibility,
  suggestResolution,
  totalSize,
  uniquePath,
} from "../src/features/v6-portability/archive";
import {
  INITIAL_WIZARD,
  advance,
  canAdvance,
  canRetreat,
  conflictProgress,
  describePlan,
  nextStep,
  planReadyForApply,
  previousStep,
  progressValue,
  retreat,
  statusLabel,
  statusTone,
  stepDescription,
  stepIndex,
  stepLabel,
  wizardProgress,
} from "../src/features/v6-portability/wizard";
import {
  createPortabilityStore,
  initialPortabilityCore,
  reducePortability,
  selectArchive,
  selectCanAdvance,
  selectCanRetreat,
  selectPendingCount,
  selectPlan,
  selectStatus,
  selectStep,
} from "../src/features/v6-portability/state";
import {
  PortabilityApiError,
  PortabilityClient,
  createPortabilityClient,
  endpoint,
  exportBody,
  importBody,
  mergeBody,
  parseArchiveInput,
  pruneBody,
  readEnvelope,
  readFailure,
  requestFor,
  restoreApplyBody,
  restorePlanBody,
  snapshotCreateBody,
  snapshotVerifyBody,
  type Transport,
} from "../src/features/v6-portability/api";

function digest(label: string): string {
  return previewChecksum(label).padEnd(64, "0");
}

function entry(
  path: string,
  label: string,
  revision = 1,
  collection = "notes",
): ArchiveEntry {
  return {
    path,
    sha256: digest(label),
    size: label.length,
    kind: EntryKind.DOCUMENT,
    collection,
    revision,
  };
}

function manifest(
  entries: readonly ArchiveEntry[],
  overrides: Partial<ArchiveManifest> = {},
): ArchiveManifest {
  const ordered = [...entries].sort((left, right) =>
    comparePaths(left.path, right.path),
  );
  return {
    format: FORMAT_NAME,
    version: "v3",
    schema: VAULT_SCHEMA,
    label: "",
    sequence: 0,
    entries: ordered,
    checksum: "0".repeat(64),
    ...overrides,
  };
}

function local(
  path: string,
  label: string,
  revision = 1,
  collection = "notes",
): LocalDocument {
  return {
    path,
    body: { text: label },
    collection,
    revision,
    sha256: digest(label),
    size: label.length,
  };
}

function archiveFixture(
  entries: readonly ArchiveEntry[],
  documents: Archive["documents"] = [],
): Archive {
  return { format: FORMAT_NAME, manifest: manifest(entries), documents };
}

function planFixture(): ReturnType<typeof buildPlan> {
  const localDocuments = [
    local("conflict.json", "local", 5),
    local("unchanged.json", "same"),
  ];
  const rows = diffManifest(
    localDocuments,
    manifest([
      entry("conflict.json", "archive", 2),
      entry("unchanged.json", "same"),
      entry("added.json", "added", 2),
    ]),
  );
  return buildPlan(rows);
}

test("canonical JSON sorts keys at every depth", () => {
  assert.equal(
    canonicalJson({ b: 1, a: { d: 2, c: [3, { f: 4, e: 5 }] } }),
    '{"a":{"c":[3,{"e":5,"f":4}],"d":2},"b":1}',
  );
  assert.equal(canonicalJson([{ b: 1, a: 2 }]), '[{"a":2,"b":1}]');
  assert.equal(canonicalJson("text"), '"text"');
});

test("preview checksums are stable, short and hex", () => {
  const first = previewChecksum("alpha");
  assert.equal(first, previewChecksum("alpha"));
  assert.notEqual(first, previewChecksum("beta"));
  assert.match(first, /^[0-9a-f]{8}$/);
});

test("short digests render placeholders and ellipsize", () => {
  assert.equal(shortDigest(""), "empty");
  assert.equal(shortDigest("abc"), "abc");
  assert.equal(shortDigest("0123456789abcdef"), "0123456789ab…");
});

test("byte formatting uses binary units", () => {
  assert.equal(formatBytes(0), "0 B");
  assert.equal(formatBytes(512), "512 B");
  assert.equal(formatBytes(2048), "2.0 KB");
  assert.equal(formatBytes(5 * 1024 * 1024), "5.0 MB");
  assert.equal(formatBytes(-1), "0 B");
  assert.equal(formatBytes(Number.NaN), "0 B");
});

test("numeric helpers clamp and compute percentages", () => {
  assert.equal(clamp(5, 0, 3), 3);
  assert.equal(clamp(-5, 0, 3), 0);
  assert.equal(clamp(Number.NaN, 1, 3), 1);
  assert.equal(percent(1, 4), 25);
  assert.equal(percent(1, 0), 0);
  assert.equal(percent(9, 4), 100);
});

test("truncate keeps short text and adds an ellipsis", () => {
  assert.equal(truncate("short", 10), "short");
  assert.equal(truncate("a much longer value", 8), "a much …");
  assert.equal(truncate("value", 1), "…");
});

test("paths normalize like the backend", () => {
  assert.equal(normalizePath(" notes/alpha.json "), "notes/alpha.json");
  assert.equal(normalizePath("/notes//alpha.json/"), "notes/alpha.json");
  assert.equal(normalizePath("./notes/alpha.json"), "notes/alpha.json");
  assert.equal(normalizePath("notes\\alpha.json"), "notes/alpha.json");
  assert.throws(() => normalizePath(""), /blank/);
  assert.throws(() => normalizePath("../etc/passwd"), /traversal/);
  assert.throws(() => normalizePath("notes/../alpha"), /traversal/);
  assert.throws(() => normalizePath(".hidden"), /segment/);
  assert.throws(() => normalizePath("a".repeat(300)), /exceeds/);
});

test("digest and collection predicates are strict", () => {
  assert.equal(isSha256("0".repeat(64)), true);
  assert.equal(isSha256("0".repeat(63)), false);
  assert.equal(isSha256("A".repeat(64)), false);
  assert.equal(isCollectionName("notes"), true);
  assert.equal(isCollectionName("Notes"), false);
  assert.equal(isCollectionName(""), false);
});

test("schema labels parse and render", () => {
  assert.equal(schemaGeneration("v8"), 8);
  assert.equal(schemaGeneration("7"), 7);
  assert.equal(renderSchema(9), "v9");
  assert.throws(() => schemaGeneration("eight"), /Invalid schema/);
  assert.throws(() => renderSchema(0), /positive/);
});

test("enum parsers normalize wire text", () => {
  assert.equal(parseEntryKind(" DOCUMENT "), EntryKind.DOCUMENT);
  assert.equal(parseDiffKind("Conflict"), DiffKind.CONFLICT);
  assert.equal(
    parseResolution("keep_archive"),
    ResolutionStrategy.KEEP_ARCHIVE,
  );
  assert.equal(parseDuplicatePolicy("Skip"), DuplicatePolicy.SKIP);
  assert.equal(parseMergeStrategy("prefer_left"), MergeStrategy.PREFER_LEFT);
  assert.equal(parseWizardStep("RESOLVE"), WizardStep.RESOLVE);
  assert.throws(() => parseDiffKind("nope"), /Unknown diff kind/);
  assert.throws(() => parseResolution("delete"), /Unknown resolution/);
});

test("paths compare and sort deterministically", () => {
  assert.equal(comparePaths("a", "b"), -1);
  assert.equal(comparePaths("b", "a"), 1);
  assert.equal(comparePaths("a", "a"), 0);
  const input = [{ path: "b" }, { path: "a" }];
  assert.deepEqual(
    sortByPath(input).map((item) => item.path),
    ["a", "b"],
  );
  assert.equal(input[0].path, "b");
});

test("export options are normalized with defaults", () => {
  const options = makeExportOptions({
    collections: [" Notes ", "notes", "findings"],
    redactionKeys: [" TOKEN ", "token"],
    label: "  nightly  ",
    sequence: -4,
  });
  assert.deepEqual(options.collections, ["findings", "notes"]);
  assert.deepEqual(options.redactionKeys, ["token"]);
  assert.equal(options.label, "nightly");
  assert.equal(options.sequence, 0);
  const fallback = makeExportOptions({ redactionKeys: [] });
  assert.deepEqual(
    fallback.redactionKeys,
    DEFAULT_EXPORT_OPTIONS.redactionKeys,
  );
  const defaulted = makeExportOptions();
  assert.equal(defaulted.replacement, "[REDACTED]");
});

test("prune policies clamp into a valid range", () => {
  const policy = makePrunePolicy({ maxSnapshots: 500, minSnapshots: 3 });
  assert.equal(policy.maxSnapshots, 100);
  assert.equal(policy.minSnapshots, 3);
  const inverted = makePrunePolicy({ maxSnapshots: 2, minSnapshots: 9 });
  assert.equal(inverted.maxSnapshots, 2);
  assert.equal(inverted.minSnapshots, 2);
  assert.deepEqual(makePrunePolicy(), DEFAULT_PRUNE_POLICY);
});

test("error messages handle unknown values", () => {
  assert.equal(errorMessage(new Error("boom")), "boom");
  assert.equal(errorMessage("text"), "text");
  assert.equal(errorMessage(42), "Unknown portability error");
});

test("archive and envelope guards check shapes", () => {
  const archive = archiveFixture([entry("a.json", "a")]);
  assert.equal(isArchive(archive), true);
  assert.equal(isArchive(null), false);
  assert.equal(isArchive({ format: FORMAT_NAME }), false);
  const meta = {
    requestId: "r",
    page: 1,
    perPage: 1,
    total: 0,
    etag: "",
    version: "6.0",
  };
  assert.equal(isApiEnvelope({ data: 1, meta }), true);
  assert.equal(isApiEnvelope({ data: 1 }), false);
  assert.equal(isApiFailure({ error: { code: "x", message: "y" } }), true);
  assert.equal(isApiFailure({ error: { code: 1 } }), false);
});

test("issues are plain deterministic records", () => {
  assert.deepEqual(issue("code", "message"), {
    code: "code",
    message: "message",
    path: "",
  });
  assert.deepEqual(issue("code", "message", "path"), {
    code: "code",
    message: "message",
    path: "path",
  });
});

test("entry and document indexes keep the first occurrence", () => {
  const entries = manifest([
    entry("a.json", "a"),
    entry("a.json", "b"),
    entry("b.json", "c"),
  ]).entries;
  const byPath = manifestIndex(manifest(entries));
  assert.equal(byPath.get("a.json")?.sha256, digest("a"));
  const documents = documentIndex({
    format: FORMAT_NAME,
    manifest: manifest([]),
    documents: [
      { path: "a.json", body: { v: 1 } },
      { path: "a.json", body: { v: 2 } },
    ],
  });
  assert.deepEqual(documents.get("a.json")?.body, { v: 1 });
  assert.equal(
    localIndex([local("a.json", "a"), local("a.json", "b")]).get("a.json")
      ?.sha256,
    digest("a"),
  );
});

test("manifest selectors expose collections, filters and totals", () => {
  const source = manifest([
    entry("notes/a.json", "a", 1, "notes"),
    entry("findings/b.json", "b", 1, "findings"),
    entry("notes/c.json", "c", 1, "notes"),
  ]);
  assert.deepEqual(entryCollections(source), ["findings", "notes"]);
  assert.equal(filterEntries(source, []).length, 3);
  assert.deepEqual(
    filterEntries(source, ["notes"]).map((item) => item.path),
    ["notes/a.json", "notes/c.json"],
  );
  assert.equal(totalSize(source), 3);
  assert.deepEqual(
    duplicatePaths([entry("b", "a"), entry("b", "b"), entry("a", "c")]),
    ["b"],
  );
});

test("archive summaries combine manifest and documents", () => {
  const summary = archiveSummary(
    archiveFixture(
      [entry("a.json", "hello"), entry("b.json", "world")],
      [{ path: "a.json", body: { text: "hello" } }],
    ),
  );
  assert.equal(summary.documents, 1);
  assert.equal(summary.entries, 2);
  assert.equal(summary.size, 10);
  assert.deepEqual(summary.collections, ["notes"]);
});

test("schema compatibility distinguishes equal, older and newer", () => {
  assert.equal(schemaCompatibility("v8").level, "ok");
  const upgrade = schemaCompatibility("v7");
  assert.equal(upgrade.level, "upgrade");
  assert.match(upgrade.message, /upgraded/);
  const incompatible = schemaCompatibility("v9");
  assert.equal(incompatible.level, "incompatible");
  assert.match(incompatible.message, /newer/);
  assert.throws(() => schemaCompatibility("nope"), /Invalid schema/);
});

test("a clean manifest has no issues", () => {
  const source = manifest([entry("a.json", "a"), entry("b.json", "b")]);
  assert.deepEqual(manifestIssues(source), []);
  assert.equal(manifestIsUsable(source), true);
});

test("manifest issues flag duplicates, ordering and bad fields", () => {
  const unsorted = manifest([entry("a.json", "a"), entry("b.json", "b")], {
    entries: [entry("b.json", "b"), entry("a.json", "a")],
  });
  const codes = (source: ArchiveManifest) =>
    manifestIssues(source).map((item) => item.code);
  assert.ok(codes(unsorted).includes("unsorted_entries"));
  const duplicated = manifest([entry("a.json", "a"), entry("a.json", "b")]);
  assert.ok(codes(duplicated).includes("duplicate_path"));
  assert.ok(
    codes(manifest([], { checksum: "short" })).includes("invalid_digest"),
  );
  assert.ok(
    codes(manifest([], { version: "v1" })).includes("unsupported_format"),
  );
  assert.ok(
    codes(manifest([], { format: "other" })).includes("invalid_format"),
  );
  assert.ok(
    codes(manifest([], { schema: "v9" })).includes("incompatible_schema"),
  );
  const upgrade = manifestIssues(manifest([], { schema: "v7" }));
  assert.deepEqual(
    upgrade.map((item) => item.code),
    ["schema_upgrade"],
  );
  assert.equal(manifestIsUsable(manifest([], { schema: "v7" })), true);
  assert.equal(manifestIsUsable(manifest([], { schema: "v9" })), false);
  assert.ok(
    codes(manifest([], { schema: "eight" })).includes("invalid_schema"),
  );
});

test("manifest issues inspect individual entries", () => {
  const broken = [
    { ...entry("a.json", "a"), path: "../escape" },
    { ...entry("b.json", "b"), sha256: "nope" },
    { ...entry("c.json", "c"), size: -1 },
    { ...entry("d.json", "d"), revision: 0 },
    { ...entry("e.json", "e"), collection: "Bad/Name" },
    { ...entry("f.json", "f"), kind: "blob" as never },
  ];
  const codes = manifestIssues(manifest(broken)).map((item) => item.code);
  assert.ok(codes.includes("invalid_path"));
  assert.ok(codes.includes("invalid_digest"));
  assert.ok(codes.filter((code) => code === "invalid_value").length >= 4);
});

test("diff classification is revision aware", () => {
  assert.equal(classifyDiff(undefined, entry("a", "a")), DiffKind.ADDED);
  assert.equal(classifyDiff(local("a", "a"), undefined), DiffKind.REMOVED);
  assert.equal(
    classifyDiff(local("a", "a"), entry("a", "a")),
    DiffKind.UNCHANGED,
  );
  assert.equal(
    classifyDiff(local("a", "a", 1), entry("a", "b", 3)),
    DiffKind.CHANGED,
  );
  assert.equal(
    classifyDiff(local("a", "a", 5), entry("a", "b", 2)),
    DiffKind.CONFLICT,
  );
  assert.equal(
    classifyDiff(local("a", "a", 2), entry("a", "b", 2)),
    DiffKind.CONFLICT,
  );
  assert.equal(classifyDiff(undefined, undefined), DiffKind.UNCHANGED);
});

test("diffManifest produces sorted rows with collections", () => {
  const rows = diffManifest(
    [local("b.json", "b"), local("a.json", "local", 3)],
    manifest([entry("a.json", "archive", 1, "findings"), entry("c.json", "c")]),
  );
  assert.deepEqual(
    rows.map((row) => row.path),
    ["a.json", "b.json", "c.json"],
  );
  assert.equal(rows[0].kind, DiffKind.CONFLICT);
  assert.equal(rows[0].collection, "findings");
  assert.equal(rows[1].kind, DiffKind.REMOVED);
  assert.equal(rows[2].kind, DiffKind.ADDED);
  assert.equal(rows[2].targetPath, "c.json");
});

test("buildPlan derives counts, readiness and a deterministic checksum", () => {
  const rows = diffManifest(
    [local("a.json", "local", 4)],
    manifest([entry("a.json", "archive", 2), entry("b.json", "b")]),
  );
  const plan = buildPlan(rows, undefined, "v7");
  assert.equal(plan.total, 2);
  assert.equal(plan.counts.conflict, 1);
  assert.equal(plan.counts.added, 1);
  assert.equal(plan.pending, 1);
  assert.equal(plan.ready, false);
  assert.equal(plan.hasChanges, true);
  assert.equal(plan.schema, "v7");
  assert.match(plan.summary, /unresolved/);
  assert.equal(plan.checksum, buildPlan(rows, undefined, "v7").checksum);
  assert.equal(planEntry(plan, "a.json")?.kind, DiffKind.CONFLICT);
  assert.equal(planEntry(plan, "missing")?.kind, undefined);
  assert.equal(planConflicts(plan).length, 1);
  assert.equal(pendingConflicts(plan).length, 1);
});

test("an all-unchanged plan has no changes", () => {
  const plan = buildPlan(
    diffManifest([local("a.json", "a")], manifest([entry("a.json", "a")])),
  );
  assert.equal(plan.hasChanges, false);
  assert.equal(plan.summary, "1 unchanged");
  assert.equal(plan.ready, true);
});

test("resolving entries rebuilds the plan", () => {
  const plan = planFixture();
  const resolved = resolveEntry(
    plan,
    "conflict.json",
    ResolutionStrategy.KEEP_ARCHIVE,
  );
  assert.equal(resolved.ready, true);
  assert.equal(
    planEntry(resolved, "conflict.json")?.resolution,
    ResolutionStrategy.KEEP_ARCHIVE,
  );
  assert.throws(
    () => resolveEntry(plan, "missing.json", ResolutionStrategy.KEEP_LOCAL),
    /Unknown plan path/,
  );
  const added = planEntry(plan, "added.json");
  assert.ok(added);
  assert.throws(
    () => resolveEntry(plan, "added.json", ResolutionStrategy.KEEP_LOCAL),
    /not a conflict/,
  );
  const target = resolveEntry(
    plan,
    "conflict.json",
    ResolutionStrategy.RENAME_BOTH,
    "moved.json",
  );
  assert.equal(planEntry(target, "conflict.json")?.targetPath, "moved.json");
});

test("resolveAll fills every pending conflict", () => {
  const plan = planFixture();
  const resolved = resolveAll(plan, ResolutionStrategy.RENAME_BOTH);
  assert.equal(resolved.pending, 0);
  assert.equal(resolved.ready, true);
  assert.equal(pendingConflicts(resolved).length, 0);
});

test("suggestResolution prefers the newer side", () => {
  const base: RestoreEntry = {
    path: "a.json",
    kind: DiffKind.CONFLICT,
    collection: "notes",
    localSha256: digest("l"),
    archiveSha256: digest("a"),
    localRevision: 5,
    archiveRevision: 2,
    resolution: null,
    targetPath: "a.json",
  };
  assert.equal(suggestResolution(base), ResolutionStrategy.KEEP_LOCAL);
  assert.equal(
    suggestResolution({ ...base, archiveRevision: 9 }),
    ResolutionStrategy.KEEP_ARCHIVE,
  );
  assert.equal(
    suggestResolution({ ...base, localRevision: 3, archiveRevision: 3 }),
    ResolutionStrategy.RENAME_BOTH,
  );
});

test("planIssues mirrors backend validation", () => {
  const plan = planFixture();
  const codes = planIssues(plan).map((item) => item.code);
  assert.ok(codes.includes("unresolved_conflict"));
  assert.equal(canApply(plan), false);
  const resolved = resolveAll(plan, ResolutionStrategy.KEEP_LOCAL);
  assert.deepEqual(planIssues(resolved), []);
  assert.equal(canApply(resolved), true);

  const first = resolveEntry(
    plan,
    "conflict.json",
    ResolutionStrategy.RENAME_BOTH,
    "shared.json",
  );
  const renamed = {
    ...first,
    entries: first.entries.map((row) =>
      row.path === "added.json" ? { ...row, targetPath: "shared.json" } : row,
    ),
  };
  assert.ok(
    planIssues(renamed).some((item) => item.code === "duplicate_target"),
  );

  const colliding = resolveEntry(
    plan,
    "conflict.json",
    ResolutionStrategy.RENAME_BOTH,
    "added.json",
  );
  assert.ok(
    planIssues(colliding).some((item) => item.code === "duplicate_target"),
  );
});

test("uniquePath inserts suffixes and counters", () => {
  assert.equal(uniquePath("notes/a.json", []), "notes/a.json");
  assert.equal(
    uniquePath("notes/a.json", ["notes/a.json"]),
    "notes/a.archive.json",
  );
  assert.equal(
    uniquePath("notes/a.json", ["notes/a.json", "notes/a.archive.json"]),
    "notes/a.archive-1.json",
  );
  assert.equal(uniquePath("notes/a", ["notes/a"]), "notes/a.archive");
  assert.equal(uniquePath("dir.v2/a", ["dir.v2/a"]), "dir.v2/a.archive");
});

test("merge previews cover disjoint, identical and conflicting manifests", () => {
  const left = manifest([
    entry("a.json", "left"),
    entry("shared.json", "same"),
  ]);
  const right = manifest([
    entry("b.json", "right"),
    entry("shared.json", "same"),
  ]);
  const disjoint = mergePreview(left, right);
  assert.equal(disjoint.merged, 3);
  assert.equal(disjoint.conflicts.length, 0);
  assert.deepEqual(disjoint.paths, ["a.json", "b.json", "shared.json"]);
  assert.equal(
    disjoint.rows.find((row) => row.path === "shared.json")?.outcome,
    "identical",
  );

  const conflictingLeft = manifest([entry("a.json", "one")]);
  const conflictingRight = manifest([entry("a.json", "two")]);
  const both = mergePreview(
    conflictingLeft,
    conflictingRight,
    MergeStrategy.KEEP_BOTH,
  );
  assert.equal(both.merged, 2);
  assert.deepEqual(both.paths, ["a.archive.json", "a.json"]);
  assert.equal(both.conflicts[0].keptBoth, true);
  assert.equal(both.conflicts[0].rightPath, "a.archive.json");

  const preferLeft = mergePreview(
    conflictingLeft,
    conflictingRight,
    MergeStrategy.PREFER_LEFT,
  );
  assert.equal(preferLeft.merged, 1);
  assert.equal(preferLeft.conflicts[0].rightPath, "");

  const preferRight = mergePreview(
    conflictingLeft,
    conflictingRight,
    MergeStrategy.PREFER_RIGHT,
  );
  assert.equal(preferRight.conflicts[0].leftPath, "");
  assert.equal(preferRight.conflicts[0].rightPath, "a.json");
});

test("merge previews are deterministic and avoid reserved names", () => {
  const left = manifest([entry("a.json", "one")]);
  const right = manifest([
    entry("a.json", "two"),
    entry("a.archive.json", "three"),
  ]);
  const first = mergePreview(left, right);
  const second = mergePreview(left, right);
  assert.deepEqual(first, second);
  assert.equal(new Set(first.paths).size, first.paths.length);
  assert.notEqual(first.conflicts[0].rightPath, "a.archive.json");
});

test("redaction masks nested sensitive fields", () => {
  const body = {
    title: "note",
    password: "hunter2",
    nested: {
      apiKey: "key",
      api_key: "snake",
      list: [{ token: "t" }, { safe: 1 }],
    },
  };
  const rendered = redactBody(body, ["password", "token", "api_key"]);
  assert.equal(rendered.title, "note");
  assert.equal(rendered.password, "[REDACTED]");
  const nested = rendered.nested as Record<string, unknown>;
  assert.equal(nested.api_key, "[REDACTED]");
  assert.deepEqual(nested.list, [{ token: "[REDACTED]" }, { safe: 1 }]);
  assert.equal(redactedFieldCount(body, ["password", "token", "api_key"]), 3);
});

test("diff and resolution labels are exhaustive", () => {
  const kinds = [
    DiffKind.ADDED,
    DiffKind.REMOVED,
    DiffKind.CHANGED,
    DiffKind.UNCHANGED,
    DiffKind.CONFLICT,
  ];
  for (const kind of kinds) {
    assert.equal(typeof diffLabel(kind), "string");
    assert.equal(typeof diffTone(kind), "string");
  }
  assert.equal(diffTone(DiffKind.CONFLICT), "danger");
  for (const strategy of Object.values(ResolutionStrategy)) {
    assert.ok(resolutionLabel(strategy).length > 0);
    assert.ok(resolutionDescription(strategy).length > 0);
  }
});

test("wizard steps chain forward and backward", () => {
  assert.deepEqual(WIZARD_STEPS, [
    WizardStep.SELECT,
    WizardStep.PREVIEW,
    WizardStep.RESOLVE,
    WizardStep.CONFIRM,
    WizardStep.DONE,
  ]);
  assert.equal(stepIndex(WizardStep.SELECT), 0);
  assert.equal(nextStep(WizardStep.SELECT), WizardStep.PREVIEW);
  assert.equal(nextStep(WizardStep.DONE), WizardStep.DONE);
  assert.equal(previousStep(WizardStep.PREVIEW), WizardStep.SELECT);
  assert.equal(previousStep(WizardStep.SELECT), WizardStep.SELECT);
});

test("wizard transitions respect readiness", () => {
  const idle = INITIAL_WIZARD;
  assert.equal(canAdvance(idle), false);
  assert.equal(canRetreat(idle), false);
  const loaded = {
    ...idle,
    status: TransferStatus.READY,
    plan: planFixture(),
  };
  assert.equal(canAdvance(loaded), true);
  const preview = advance(loaded);
  assert.equal(preview.step, WizardStep.PREVIEW);
  const resolve = advance(preview);
  assert.equal(resolve.step, WizardStep.RESOLVE);
  assert.equal(canAdvance(resolve), false);
  const resolved = {
    ...resolve,
    plan: resolveAll(planFixture(), ResolutionStrategy.KEEP_LOCAL),
  };
  assert.equal(canAdvance(resolved), true);
  assert.equal(retreat(resolved).step, WizardStep.PREVIEW);
  const loading = { ...loaded, status: TransferStatus.LOADING };
  assert.equal(canAdvance(loading), false);
  const busyPreview = { ...preview, status: TransferStatus.LOADING };
  assert.equal(canRetreat(busyPreview), false);
});

test("wizard progress and conflict progress are percentages", () => {
  assert.equal(wizardProgress(WizardStep.SELECT), 20);
  assert.equal(wizardProgress(WizardStep.DONE), 100);
  assert.equal(conflictProgress(null), 0);
  assert.equal(conflictProgress(planFixture()), 0);
  assert.equal(
    conflictProgress(resolveAll(planFixture(), ResolutionStrategy.KEEP_LOCAL)),
    100,
  );
  assert.equal(conflictProgress(buildPlan([])), 100);
});

test("status labels and tones cover every status", () => {
  for (const status of Object.values(TransferStatus)) {
    assert.ok(statusLabel(status).length > 0);
    assert.ok(Object.values(Tone).includes(statusTone(status)));
  }
  assert.equal(statusTone(TransferStatus.ERROR), Tone.DANGER);
  assert.equal(statusTone(TransferStatus.DONE), Tone.SUCCESS);
});

test("step labels and descriptions cover every step", () => {
  for (const step of WIZARD_STEPS) {
    assert.ok(stepLabel(step).length > 0);
    assert.ok(stepDescription(step).length > 0);
  }
});

test("describePlan narrates each plan state", () => {
  assert.equal(describePlan(null).tone, Tone.NEUTRAL);
  const plan = planFixture();
  const pending = describePlan(plan);
  assert.equal(pending.tone, Tone.WARNING);
  assert.match(pending.headline, /issue/);
  const resolved = resolveAll(plan, ResolutionStrategy.KEEP_LOCAL);
  assert.equal(describePlan(resolved).tone, Tone.ACCENT);
  const unchanged = buildPlan(
    diffManifest([local("a", "a")], manifest([entry("a", "a")])),
  );
  assert.equal(describePlan(unchanged).tone, Tone.SUCCESS);
});

test("plan readiness helpers gate apply", () => {
  const plan = planFixture();
  assert.equal(planReadyForApply(plan), false);
  assert.equal(planReadyForApply(null), false);
  assert.equal(
    planReadyForApply(resolveAll(plan, ResolutionStrategy.KEEP_ARCHIVE)),
    true,
  );
});

test("progressValue follows the active step", () => {
  const loaded = {
    ...INITIAL_WIZARD,
    status: TransferStatus.READY,
    plan: planFixture(),
  };
  assert.equal(progressValue(loaded), 20);
  const resolve = { ...loaded, step: WizardStep.RESOLVE };
  assert.equal(progressValue(resolve), 0);
  const applying = {
    ...resolve,
    status: TransferStatus.APPLYING,
    progress: 55,
  };
  assert.equal(progressValue(applying), 55);
});

test("the reducer loads an archive and builds a plan", () => {
  const archive = archiveFixture([entry("a.json", "a")]);
  const next = reducePortability(initialPortabilityCore, {
    type: "archive/loaded",
    archive,
    local: [local("a.json", "local", 2)],
  });
  assert.equal(next.status, TransferStatus.READY);
  assert.equal(next.archive, archive);
  assert.equal(next.plan?.counts.conflict, 1);
  assert.equal(next.revision, 1);
});

test("the reducer records failures", () => {
  const next = reducePortability(initialPortabilityCore, {
    type: "archive/failed",
    message: "bad archive",
  });
  assert.equal(next.status, TransferStatus.ERROR);
  assert.equal(next.error, "bad archive");
});

test("the reducer resolves conflicts", () => {
  const loaded = reducePortability(initialPortabilityCore, {
    type: "archive/loaded",
    archive: archiveFixture([entry("a.json", "archive", 2)]),
    local: [local("a.json", "local", 5)],
  });
  const resolved = reducePortability(loaded, {
    type: "plan/resolved",
    path: "a.json",
    strategy: ResolutionStrategy.KEEP_LOCAL,
  });
  assert.equal(resolved.plan?.pending, 0);
  const all = reducePortability(loaded, {
    type: "plan/resolve-all",
    strategy: ResolutionStrategy.KEEP_ARCHIVE,
  });
  assert.equal(all.plan?.pending, 0);
});

test("the reducer walks the wizard forward and back", () => {
  const loaded = reducePortability(initialPortabilityCore, {
    type: "archive/loaded",
    archive: archiveFixture([entry("a.json", "a")]),
    local: [local("a.json", "a")],
  });
  const preview = reducePortability(loaded, { type: "wizard/advance" });
  assert.equal(preview.step, WizardStep.PREVIEW);
  const back = reducePortability(preview, { type: "wizard/back" });
  assert.equal(back.step, WizardStep.SELECT);
  const ignored = reducePortability(initialPortabilityCore, {
    type: "wizard/advance",
  });
  assert.equal(ignored.step, WizardStep.SELECT);
});

test("the reducer tracks apply progress and completion", () => {
  const started = reducePortability(initialPortabilityCore, {
    type: "apply/started",
  });
  assert.equal(started.status, TransferStatus.APPLYING);
  const progress = reducePortability(started, {
    type: "apply/progress",
    progress: 240,
  });
  assert.equal(progress.progress, 100);
  const clamped = reducePortability(started, {
    type: "apply/progress",
    progress: -4,
  });
  assert.equal(clamped.progress, 0);
  const done = reducePortability(progress, {
    type: "apply/succeeded",
    result: {
      imported: ["a"],
      skipped: [],
      overwritten: [],
      renamed: {},
      issues: [],
      checksum: digest("x"),
      touched: 1,
    },
  });
  assert.equal(done.step, WizardStep.DONE);
  assert.equal(done.status, TransferStatus.DONE);
  assert.equal(done.result?.touched, 1);
  const failed = reducePortability(done, {
    type: "apply/failed",
    message: "nope",
  });
  assert.equal(failed.status, TransferStatus.ERROR);
});

test("the reducer resets while bumping the revision", () => {
  const done = reducePortability(initialPortabilityCore, {
    type: "apply/started",
  });
  const reset = reducePortability(done, { type: "wizard/reset" });
  assert.equal(reset.step, WizardStep.SELECT);
  assert.equal(reset.status, TransferStatus.IDLE);
  assert.equal(reset.archive, null);
  assert.equal(reset.revision, done.revision + 1);
});

test("ignored actions do not change state", () => {
  const resolved = reducePortability(initialPortabilityCore, {
    type: "plan/resolved",
    path: "a",
    strategy: ResolutionStrategy.KEEP_LOCAL,
  });
  assert.equal(resolved, initialPortabilityCore);
  const ignoredAll = reducePortability(initialPortabilityCore, {
    type: "plan/resolve-all",
    strategy: ResolutionStrategy.KEEP_LOCAL,
  });
  assert.equal(ignoredAll, initialPortabilityCore);
});

test("the zustand store dispatches actions and exposes selectors", () => {
  const store = createPortabilityStore();
  assert.equal(selectStep(store.getState()), WizardStep.SELECT);
  assert.equal(selectCanAdvance(store.getState()), false);
  assert.equal(selectCanRetreat(store.getState()), false);
  assert.equal(selectPendingCount(store.getState()), 0);
  store.getState().dispatch({
    type: "archive/loaded",
    archive: archiveFixture([entry("a.json", "archive", 3)]),
    local: [local("a.json", "local", 1)],
  });
  const state = store.getState();
  assert.equal(selectStatus(state), TransferStatus.READY);
  assert.equal(selectPlan(state)?.counts.changed, 1);
  assert.equal(selectArchive(state)?.manifest.entries.length, 1);
  assert.equal(selectCanAdvance(state), true);
  store.getState().dispatch({ type: "wizard/advance" });
  assert.equal(selectCanRetreat(store.getState()), true);
});

test("endpoints normalize the base URL", () => {
  assert.equal(
    endpoint("http://127.0.0.1:8765/", "archive.export"),
    "http://127.0.0.1:8765/api/v6/portability/archive.export",
  );
  assert.throws(() => endpoint(" ", "archive.export"), /Base URL/);
  assert.throws(() => endpoint("http://x", " "), /Route/);
});

test("request builders produce canonical JSON requests", async () => {
  const request = requestFor("http://127.0.0.1:8765", "archive.export", {
    body: { b: 1, a: 2 },
  });
  assert.equal(request.method, "POST");
  assert.equal(request.headers.get("content-type"), "application/json");
  assert.equal(request.headers.get("accept"), "application/json");
  const body = await request.text();
  assert.equal(body, '{"a":2,"b":1}');
});

test("GET requests carry no body", () => {
  const request = requestFor("http://127.0.0.1:8765", "health", {
    method: "GET",
  });
  assert.equal(request.method, "GET");
  assert.equal(request.body, null);
});

test("archive inputs parse from text and validate shape", () => {
  const archive = archiveFixture([entry("a.json", "a")]);
  assert.equal(parseArchiveInput(archive), archive);
  assert.deepEqual(parseArchiveInput(JSON.stringify(archive)), archive);
  assert.throws(() => parseArchiveInput("[]"), /manifest/);
  assert.throws(() => parseArchiveInput("{"), SyntaxError);
});

test("body builders shape each route payload", () => {
  const archive = archiveFixture([entry("a.json", "a")]);
  assert.deepEqual(
    exportBody(makeExportOptions({ collections: ["notes"], redact: true })),
    {
      collections: ["notes"],
      redact: true,
      redaction_keys: DEFAULT_EXPORT_OPTIONS.redactionKeys,
      replacement: "[REDACTED]",
      label: "",
      sequence: 0,
    },
  );
  assert.deepEqual(importBody(archive, DuplicatePolicy.SKIP), {
    archive,
    duplicates: "skip",
  });
  assert.equal(
    mergeBody(archive, archive, MergeStrategy.PREFER_LEFT).strategy,
    "prefer-left",
  );
  assert.deepEqual(restorePlanBody(archive), { archive });
  assert.equal(
    restorePlanBody(archive, ResolutionStrategy.KEEP_LOCAL).strategy,
    "keep-local",
  );
  assert.equal(
    restoreApplyBody(archive, ResolutionStrategy.RENAME_BOTH).strategy,
    "rename-both",
  );
  assert.deepEqual(snapshotCreateBody("nightly", ["golden"]), {
    label: "nightly",
    tags: ["golden"],
  });
  assert.deepEqual(snapshotVerifyBody("snap-000001"), { id: "snap-000001" });
  assert.deepEqual(pruneBody(makePrunePolicy({ maxSnapshots: 2 })), {
    max_snapshots: 2,
    min_snapshots: 1,
    keep_labeled: true,
    keep_tagged: true,
  });
});

test("envelopes parse and failures raise typed errors", () => {
  const meta = {
    requestId: "req-000001",
    page: 1,
    perPage: 50,
    total: 0,
    etag: "",
    version: "6.0",
  };
  const envelope = readEnvelope<{ ok: boolean }>({ data: { ok: true }, meta });
  assert.deepEqual(envelope.data, { ok: true });
  assert.equal(envelope.meta.requestId, "req-000001");

  const failure = {
    error: { code: "conflict", message: "nope", details: { path: "a.json" } },
    meta,
  };
  assert.throws(
    () => readEnvelope(failure),
    (error: unknown) =>
      error instanceof PortabilityApiError &&
      error.code === "conflict" &&
      error.details.path === "a.json",
  );
  assert.throws(() => readEnvelope({ nope: true }), /not a v6 envelope/);
  assert.equal(readFailure(failure)?.message, "nope");
  assert.equal(readFailure({}), null);
});

test("the client sends requests through the transport", async () => {
  const requests: Request[] = [];
  const meta = {
    requestId: "req-000001",
    page: 1,
    perPage: 50,
    total: 0,
    etag: "",
    version: "6.0",
  };
  const transport: Transport = async (request) => {
    requests.push(request);
    return new Response(JSON.stringify({ data: { ok: true }, meta }), {
      status: 200,
      headers: { "content-type": "application/json" },
    });
  };
  const client = new PortabilityClient({
    transport,
    baseUrl: "http://127.0.0.1:9999/",
  });
  const reply = await client.health();
  assert.deepEqual(reply.data, { ok: true });
  assert.equal(requests[0].method, "GET");
  assert.match(requests[0].url, /\/api\/v6\/portability\/health$/);
});

test("the client maps failure envelopes to typed errors", async () => {
  const transport: Transport = async () =>
    new Response(
      JSON.stringify({
        error: { code: "archive_integrity", message: "broken", details: {} },
      }),
      { status: 409, headers: { "content-type": "application/json" } },
    );
  const client = createPortabilityClient({ transport });
  await assert.rejects(
    () => client.importArchive(archiveFixture([entry("a.json", "a")])),
    (error: unknown) =>
      error instanceof PortabilityApiError &&
      error.code === "archive_integrity",
  );
});

test("the client maps non-envelope HTTP errors", async () => {
  const transport: Transport = async () =>
    new Response(JSON.stringify({ nope: true }), {
      status: 500,
      headers: { "content-type": "application/json" },
    });
  const client = createPortabilityClient({ transport });
  await assert.rejects(() => client.health(), /status 500/);
});
