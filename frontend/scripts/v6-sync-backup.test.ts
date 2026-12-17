/**
 * Frontend suite for the v6 sync and backup feature.
 *
 * Covers the pure logic (vectors, merge previews, the console reducer and its
 * selectors), the wire parsers and the typed API client against a stub
 * transport. React components are deliberately thin and controlled; their
 * behaviour is exercised through the state selectors they render.
 */

import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  SyncClient,
  SyncClientError,
  compareFromWire,
  describeClientError,
  etagForValue,
  padRequestId,
  queryString,
  routeUrl,
} from "../src/features/v6-sync-backup/api";
import {
  MISSING,
  changedFields,
  commonAncestor,
  conflictKind,
  fieldMerge,
  headsOf,
  mergedRevision,
  overlappingFields,
  previewResolution,
  renamedEntityId,
  sortChanges,
} from "../src/features/v6-sync-backup/merge";
import {
  applySyncAction,
  createSyncConsoleStore,
  initialSyncCore,
  selectBackupTimeline,
  selectConflictPreview,
  selectDivergedReplicas,
  selectHasPending,
  selectOpenConflicts,
  selectPendingChanges,
  selectReplica,
  selectSelectedConflict,
  selectSelectedReplica,
  type SyncConsoleCore,
} from "../src/features/v6-sync-backup/state";
import {
  ChangeKind,
  ConflictKind,
  ConflictStatus,
  ResolutionStrategy,
  SyncStatus,
  apiMetaFromWire,
  apiMetaToWire,
  canonicalJson,
  changeFromWire,
  checkpointFromWire,
  clampLimit,
  clampOffset,
  conflictFromWire,
  conflictKindLabel,
  entityFromWire,
  isApiEnvelope,
  isApiFailure,
  isChangeId,
  isDigest,
  isEntityId,
  isReplicaId,
  jsonNormalize,
  makeApiFailure,
  makeApiMeta,
  parseChangeKind,
  parseConflictKind,
  parseConflictStatus,
  parseEntityId,
  parseReplicaId,
  parseResolutionStrategy,
  parseVersionRelation,
  planFromWire,
  replicaFromWire,
  reportFromWire,
  shortDigest,
  stableChecksum,
  strategyLabel,
  validationIssue,
  type ApiMeta,
  type ChangeEntry,
  type ConflictRecord,
  type ReplicaSummary,
  type VersionVector,
} from "../src/features/v6-sync-backup/types";
import {
  compareVectors,
  concurrentWith,
  coverVector,
  dominates,
  formatVector,
  incrementVector,
  isEmptyVector,
  mergeVectors,
  missingFrom,
  normalizeVector,
  relationLabel,
  strictlyDominates,
  vectorDistance,
  vectorEntries,
  vectorEquals,
  vectorFromWire,
  vectorGet,
  vectorKeys,
  vectorTotal,
  withoutReplica,
} from "../src/features/v6-sync-backup/vectors";

const DIGEST = "a".repeat(64);

function change(
  overrides: Partial<ChangeEntry> & {
    replica?: string;
    sequence?: number;
  } = {},
): ChangeEntry {
  const replica = overrides.replica ?? "alpha";
  const sequence = overrides.sequence ?? 1;
  return {
    changeId: `${replica}@${sequence}`,
    replica,
    sequence,
    entityId: "note-1",
    kind: ChangeKind.PUT,
    revision: { [replica]: sequence },
    lamport: sequence,
    payload: {},
    digest: DIGEST,
    ...overrides,
  };
}

function replicaSummary(
  overrides: Partial<ReplicaSummary> = {},
): ReplicaSummary {
  return {
    replica: "alpha",
    clock: 2,
    vector: { alpha: 2 },
    frontier: { alpha: 2 },
    pending: 0,
    entities: 3,
    tombstones: 0,
    conflicts: 1,
    openConflicts: 1,
    strategy: ResolutionStrategy.LAMPORT_LAST_WRITER,
    ...overrides,
  };
}

function conflictRecord(
  overrides: Partial<ConflictRecord> = {},
): ConflictRecord {
  return {
    conflictId: "conflict-1",
    entityId: "note-1",
    kind: ConflictKind.UPDATE_UPDATE,
    heads: ["alpha@1", "beta@1"],
    baseDigest: "",
    headDigests: [DIGEST],
    overlappingFields: ["title"],
    strategy: ResolutionStrategy.LAMPORT_LAST_WRITER,
    status: ConflictStatus.OPEN,
    resolvedPayload: {},
    unresolvedFields: [],
    winner: "beta@1",
    discarded: ["alpha@1"],
    ...overrides,
  };
}

function envelope<T>(
  data: T,
  meta: Partial<ApiMeta> = {},
): {
  data: T;
  meta: ApiMeta;
} {
  return { data, meta: makeApiMeta({ total: 1, ...meta }) };
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

describe("version vectors", () => {
  it("normalizes counters and drops zeros", () => {
    assert.deepEqual(normalizeVector({ b: 2, a: 0, c: 1.9, d: "x" }), {
      b: 2,
      c: 1,
    });
    assert.deepEqual(vectorFromWire(null), {});
    assert.deepEqual(vectorFromWire({ a: 1 }), { a: 1 });
    assert.ok(Object.isFrozen(normalizeVector({ a: 1 })));
  });

  it("orders vectors causally", () => {
    assert.equal(compareVectors({ a: 1 }, { a: 1 }), "equal");
    assert.equal(compareVectors({ a: 1 }, { a: 2 }), "before");
    assert.equal(compareVectors({ a: 2 }, { a: 1 }), "after");
    assert.equal(compareVectors({ a: 2 }, { b: 1 }), "concurrent");
    assert.equal(compareVectors({}, { a: 1 }), "before");
    assert.equal(compareVectors({}, {}), "equal");
    assert.equal(relationLabel("concurrent"), "diverged");
  });

  it("checks domination", () => {
    assert.ok(dominates({ a: 2 }, { a: 1 }));
    assert.ok(dominates({ a: 2 }, { a: 2 }));
    assert.ok(!dominates({ a: 1 }, { a: 2 }));
    assert.ok(strictlyDominates({ a: 2 }, { a: 1 }));
    assert.ok(!strictlyDominates({ a: 2 }, { a: 2 }));
    assert.ok(concurrentWith({ a: 1 }, { b: 1 }));
    assert.ok(!concurrentWith({ a: 1 }, { a: 2 }));
  });

  it("merges and increments", () => {
    assert.deepEqual(mergeVectors({ a: 1, b: 3 }, { a: 4 }, { c: 2 }), {
      a: 4,
      b: 3,
      c: 2,
    });
    assert.deepEqual(incrementVector({ a: 1 }, "a"), { a: 2 });
    assert.deepEqual(incrementVector({}, "a", 3), { a: 3 });
    assert.throws(() => incrementVector({}, "a", 0), /positive integer/);
    assert.deepEqual(coverVector([{ a: 1 }, { b: 2 }]), { a: 1, b: 2 });
  });

  it("computes gaps and distance", () => {
    assert.deepEqual(missingFrom({ a: 3, b: 2 }, { a: 1 }), { a: 2, b: 2 });
    assert.deepEqual(missingFrom({ a: 1 }, { a: 1 }), {});
    assert.equal(vectorDistance({ a: 3 }, { a: 1 }), 2);
    assert.equal(vectorDistance({ a: 1, b: 2 }, { b: 2 }), 1);
    assert.equal(vectorDistance({ a: 1 }, { a: 1 }), 0);
  });

  it("exposes accessors", () => {
    const vector = { b: 2, a: 1 };
    assert.deepEqual(vectorKeys(vector), ["a", "b"]);
    assert.deepEqual(vectorEntries(vector), [
      ["a", 1],
      ["b", 2],
    ]);
    assert.equal(vectorGet(vector, "b"), 2);
    assert.equal(vectorGet(vector, "z"), 0);
    assert.equal(vectorTotal(vector), 3);
    assert.equal(isEmptyVector({}), true);
    assert.equal(isEmptyVector(vector), false);
    assert.ok(vectorEquals({ a: 1 }, { a: 1 }));
    assert.deepEqual(withoutReplica(vector, "a"), { b: 2 });
    assert.equal(formatVector(vector), "a:1, b:2");
    assert.equal(formatVector({}), "empty");
  });
});

describe("wire parsing", () => {
  it("parses enums", () => {
    assert.equal(parseChangeKind("PUT"), ChangeKind.PUT);
    assert.equal(parseChangeKind(" delete "), ChangeKind.DELETE);
    assert.throws(() => parseChangeKind("patch"), /Unknown change kind/);
    assert.equal(
      parseResolutionStrategy("FIELD_MERGE"),
      ResolutionStrategy.FIELD_MERGE,
    );
    assert.throws(() => parseResolutionStrategy("magic"), /Unknown/);
    assert.equal(parseConflictStatus("open"), ConflictStatus.OPEN);
    assert.throws(() => parseConflictStatus("weird"), /Unknown/);
    assert.equal(
      parseConflictKind("update_delete"),
      ConflictKind.UPDATE_DELETE,
    );
    assert.throws(() => parseConflictKind("weird"), /Unknown/);
    assert.equal(parseVersionRelation("AFTER"), "after");
    assert.throws(() => parseVersionRelation("sideways"), /Unknown/);
  });

  it("validates identifiers", () => {
    assert.ok(isReplicaId("alpha-1"));
    assert.ok(!isReplicaId("bad id"));
    assert.equal(parseReplicaId("alpha"), "alpha");
    assert.throws(() => parseReplicaId(""), /Invalid replica id/);
    assert.ok(isEntityId("note-1"));
    assert.equal(parseEntityId("note-1"), "note-1");
    assert.throws(() => parseEntityId("bad id"), /Invalid entity id/);
    assert.ok(isChangeId("alpha@1"));
    assert.ok(!isChangeId("alpha@0"));
    assert.ok(isDigest(DIGEST));
    assert.ok(!isDigest("short"));
  });

  it("labels strategies and kinds", () => {
    assert.equal(
      strategyLabel(ResolutionStrategy.KEEP_BOTH),
      "Keep both copies",
    );
    assert.equal(
      conflictKindLabel(ConflictKind.UPDATE_DELETE),
      "Edited while deleted",
    );
    assert.equal(shortDigest(DIGEST, 4), "aaaa");
    assert.equal(shortDigest(DIGEST, 0), "");
    assert.equal(padRequestId(7), "sync-000007");
    assert.equal(padRequestId(7, "v6"), "v6-000007");
  });

  it("builds validation issues", () => {
    assert.deepEqual(validationIssue("bad", "Bad value", "field"), {
      code: "bad",
      message: "Bad value",
      path: "field",
    });
    assert.throws(() => validationIssue("", "Bad"), /cannot be blank/);
    assert.throws(() => validationIssue("bad", " "), /cannot be blank/);
  });

  it("round-trips API metadata", () => {
    const meta = makeApiMeta({
      requestId: "sync-1",
      page: 2,
      perPage: 10,
      total: 3,
    });
    assert.equal(meta.version, "6.0");
    assert.deepEqual(apiMetaFromWire(apiMetaToWire(meta)), meta);
    assert.deepEqual(apiMetaFromWire({}), makeApiMeta());
    assert.throws(() => makeApiMeta({ page: 0 }), /Invalid API metadata/);
    const envelopeValue = { data: 1, meta: meta };
    assert.ok(isApiEnvelope(envelopeValue));
    assert.ok(!isApiEnvelope(null));
    assert.ok(!isApiEnvelope({ data: 1 }));
  });

  it("builds API failures", () => {
    const failure = makeApiFailure("invalid_request", "Bad", { field: "x" });
    assert.ok(isApiFailure(failure));
    assert.equal(failure.error.code, "invalid_request");
    assert.ok(!isApiFailure({ error: { code: 1 } }));
    assert.ok(!isApiFailure(null));
    assert.throws(() => makeApiFailure("", "Bad"), /cannot be blank/);
  });

  it("clamps numbers", () => {
    assert.equal(clampLimit(0), 1);
    assert.equal(clampLimit(5000), 200);
    assert.equal(clampLimit("x"), 50);
    assert.equal(clampLimit(25.4), 25);
    assert.equal(clampOffset(-2), 0);
    assert.equal(clampOffset(3), 3);
    assert.equal(clampOffset(undefined), 0);
  });

  it("normalizes JSON and checksums", () => {
    assert.equal(
      canonicalJson({ b: 1, a: [2, { d: 3, c: 4 }] }),
      '{"a":[2,{"c":4,"d":3}],"b":1}',
    );
    assert.equal(jsonNormalize(NaN), null);
    assert.equal(jsonNormalize(undefined), "undefined");
    assert.equal(stableChecksum({ a: 1 }), stableChecksum({ a: 1 }));
    assert.notEqual(stableChecksum({ a: 1 }), stableChecksum({ a: 2 }));
    assert.equal(stableChecksum("x").length, 32);
  });

  it("parses change entries", () => {
    const parsed = changeFromWire({
      replica: "alpha",
      sequence: 2,
      entity_id: "note-1",
      kind: "delete",
      revision: { alpha: 2 },
      lamport: 5,
      payload: {},
      digest: DIGEST,
    });
    assert.equal(parsed.changeId, "alpha@2");
    assert.equal(parsed.kind, ChangeKind.DELETE);
    assert.deepEqual(parsed.revision, { alpha: 2 });
    assert.equal(parsed.lamport, 5);
    const fallback = changeFromWire({});
    assert.equal(fallback.changeId, "@0");
    assert.equal(fallback.kind, ChangeKind.PUT);
    assert.deepEqual(fallback.payload, {});
  });

  it("parses entities, conflicts, replicas, checkpoints", () => {
    const entity = entityFromWire({
      entity_id: "note-1",
      payload: { title: "t" },
      deleted: true,
      revision: { alpha: 1 },
      lamport: 3,
      heads: ["alpha@1"],
      digest: DIGEST,
    });
    assert.equal(entity.deleted, true);
    assert.deepEqual(entity.heads, ["alpha@1"]);
    assert.equal(entityFromWire({}).deleted, false);

    const conflict = conflictFromWire({
      conflict_id: "conflict-1",
      entity_id: "note-1",
      kind: "update_update",
      heads: ["alpha@1", "beta@1"],
      overlapping_fields: ["title"],
      strategy: "keep_both",
      status: "open",
      resolved_payload: { title: "x" },
      unresolved_fields: [],
    });
    assert.equal(conflict.strategy, ResolutionStrategy.KEEP_BOTH);
    assert.equal(conflict.status, ConflictStatus.OPEN);
    assert.deepEqual(conflict.overlappingFields, ["title"]);
    assert.deepEqual(conflictFromWire({}).heads, []);

    const replica = replicaFromWire({
      replica: "alpha",
      clock: 4,
      vector: { alpha: 4 },
      frontier: { alpha: 2 },
      pending: 2,
      entities: 3,
      tombstones: 1,
      conflicts: 2,
      open_conflicts: 1,
      strategy: "field_merge",
    });
    assert.equal(replica.openConflicts, 1);
    assert.equal(replica.strategy, ResolutionStrategy.FIELD_MERGE);
    assert.deepEqual(replica.frontier, { alpha: 2 });

    const checkpoint = checkpointFromWire({
      checkpoint_id: "ckpt-000001",
      sequence: 3,
      entry_count: 3,
      state_digest: DIGEST,
      log_digest: DIGEST,
      label: "first",
      vector: { alpha: 3 },
    });
    assert.equal(checkpoint.checkpointId, "ckpt-000001");
    assert.deepEqual(checkpoint.vector, { alpha: 3 });
  });

  it("parses plans and reports", () => {
    const plan = planFromWire({
      replica: "beta",
      count: 1,
      from_vector: {},
      to_vector: { alpha: 1 },
      needs_checkpoint: true,
      checkpoint_id: "ckpt-000001",
      entries: [{ change_id: "alpha@1" }],
    });
    assert.equal(plan.count, 1);
    assert.deepEqual(plan.changeIds, ["alpha@1"]);
    assert.equal(plan.needsCheckpoint, true);
    assert.equal(planFromWire({}).count, 0);

    const report = reportFromWire({
      source: "alpha",
      target: "beta",
      strategy: "keep_both",
      transferred: 2,
      skipped: 0,
      conflicts: 1,
      resolved: 1,
      before: { beta: 1 },
      after: { alpha: 1, beta: 1 },
      changed: true,
    });
    assert.equal(report.transferred, 2);
    assert.equal(report.changed, true);
    assert.deepEqual(report.after, { alpha: 1, beta: 1 });
    assert.equal(
      reportFromWire({}).strategy,
      ResolutionStrategy.LAMPORT_LAST_WRITER,
    );
  });
});

describe("merge previews", () => {
  it("sorts changes by lamport then replica", () => {
    const later = change({ sequence: 2, lamport: 5 });
    const earlier = change({ sequence: 1, lamport: 1 });
    const other = change({ replica: "beta", lamport: 1 });
    assert.deepEqual(
      sortChanges([later, other, earlier]).map((entry) => entry.changeId),
      ["alpha@1", "beta@1", "alpha@2"],
    );
  });

  it("finds maximal heads", () => {
    const first = change({ sequence: 1, revision: { alpha: 1 }, lamport: 1 });
    const second = change({ sequence: 2, revision: { alpha: 2 }, lamport: 2 });
    const third = change({ sequence: 3, revision: { alpha: 3 }, lamport: 3 });
    assert.deepEqual(
      headsOf([first, second, third]).map((entry) => entry.changeId),
      ["alpha@3"],
    );
    const left = change({
      replica: "alpha",
      revision: { alpha: 1 },
      lamport: 1,
    });
    const right = change({
      replica: "beta",
      revision: { beta: 1 },
      lamport: 2,
    });
    assert.equal(headsOf([left, right]).length, 2);
    assert.equal(headsOf([]).length, 0);
    const duplicate = change();
    assert.equal(headsOf([duplicate, duplicate]).length, 1);
  });

  it("breaks ties on equal revisions", () => {
    const low = change({
      replica: "alpha",
      revision: { alpha: 1, beta: 1 },
      lamport: 1,
    });
    const high = change({
      replica: "beta",
      revision: { alpha: 1, beta: 1 },
      lamport: 1,
    });
    assert.deepEqual(
      headsOf([low, high]).map((entry) => entry.changeId),
      ["beta@1"],
    );
  });

  it("finds the common ancestor", () => {
    const base = change({ sequence: 1, revision: { alpha: 1 }, lamport: 1 });
    const left = change({
      replica: "beta",
      revision: { alpha: 1, beta: 1 },
      lamport: 2,
    });
    const right = change({
      replica: "gamma",
      revision: { alpha: 1, gamma: 1 },
      lamport: 2,
    });
    assert.equal(commonAncestor([base, left, right])?.changeId, "alpha@1");
    assert.equal(commonAncestor([left, right]), null);
    assert.equal(commonAncestor([]), null);
  });

  it("classifies conflicts", () => {
    assert.equal(
      conflictKind([change(), change({ replica: "beta" })]),
      ConflictKind.UPDATE_UPDATE,
    );
    assert.equal(
      conflictKind([
        change(),
        change({ replica: "beta", kind: ChangeKind.DELETE }),
      ]),
      ConflictKind.UPDATE_DELETE,
    );
    assert.equal(
      conflictKind([
        change({ kind: ChangeKind.DELETE }),
        change({ replica: "beta", kind: ChangeKind.DELETE }),
      ]),
      ConflictKind.DELETE_DELETE,
    );
  });

  it("lists changed and overlapping fields", () => {
    const left = change({
      replica: "alpha",
      payload: { title: "L", body: "same" },
    });
    const right = change({
      replica: "beta",
      payload: { title: "R", body: "same" },
    });
    const base = { title: "base", body: "same" };
    assert.deepEqual(
      changedFields(base, [left, right]).map((entry) => entry.field),
      ["title"],
    );
    assert.deepEqual(overlappingFields(base, [left, right]), ["title"]);
    assert.deepEqual(
      overlappingFields(base, [
        left,
        change({ replica: "gamma", payload: { title: "L" } }),
      ]),
      [],
    );
  });

  it("merges fields deterministically", () => {
    const left = change({
      replica: "alpha",
      payload: { title: "L", body: "b" },
      lamport: 1,
    });
    const right = change({
      replica: "beta",
      payload: { title: "t", body: "R" },
      lamport: 2,
    });
    const result = fieldMerge({ title: "t", body: "b" }, [left, right]);
    assert.deepEqual(result.payload, { title: "L", body: "R" });
    assert.deepEqual(result.conflictingFields, []);
    assert.deepEqual(result.resolvedFields, ["body", "title"]);
    const tied = fieldMerge({ title: "t" }, [
      change({ replica: "alpha", payload: { title: "L" }, lamport: 1 }),
      change({ replica: "beta", payload: { title: "R" }, lamport: 9 }),
    ]);
    assert.deepEqual(tied.payload, { title: "R" });
    assert.deepEqual(tied.conflictingFields, ["title"]);
    assert.equal(tied.winners.title, "beta@1");
  });

  it("renames kept-both ids", () => {
    assert.equal(renamedEntityId("note-1", "alpha"), "note-1--alpha");
    assert.equal(
      renamedEntityId("note-1", "alpha", ["note-1--alpha"]),
      "note-1--alpha-2",
    );
    assert.ok(renamedEntityId("n".repeat(128), "alpha").length <= 128);
  });

  it("previews last-writer-wins", () => {
    const left = change({
      replica: "alpha",
      payload: { title: "L" },
      lamport: 1,
    });
    const right = change({
      replica: "beta",
      payload: { title: "R" },
      lamport: 9,
    });
    const preview = previewResolution(
      "note-1",
      [left, right],
      ResolutionStrategy.LAMPORT_LAST_WRITER,
    );
    assert.equal(preview.entities.length, 1);
    assert.deepEqual(preview.entities[0]?.payload, { title: "R" });
    assert.equal(preview.winner, "beta@1");
    assert.deepEqual(preview.discarded, ["alpha@1"]);
    assert.equal(preview.resolves, true);
  });

  it("previews keep-both", () => {
    const left = change({
      replica: "alpha",
      payload: { title: "L" },
      lamport: 1,
    });
    const right = change({
      replica: "beta",
      payload: { title: "R" },
      lamport: 2,
    });
    const preview = previewResolution(
      "note-1",
      [left, right],
      ResolutionStrategy.KEEP_BOTH,
    );
    assert.deepEqual(
      preview.entities.map((entity) => entity.id),
      ["note-1", "note-1--alpha"],
    );
    const withDelete = previewResolution(
      "note-1",
      [left, change({ replica: "beta", kind: ChangeKind.DELETE, lamport: 2 })],
      ResolutionStrategy.KEEP_BOTH,
    );
    assert.deepEqual(
      withDelete.entities.map((entity) => entity.id),
      ["note-1"],
    );
  });

  it("previews field merges", () => {
    const base = change({
      sequence: 1,
      revision: { alpha: 1 },
      lamport: 1,
      payload: { title: "t", body: "b" },
    });
    const left = change({
      sequence: 2,
      revision: { alpha: 2 },
      lamport: 2,
      payload: { title: "L", body: "b" },
    });
    const right = change({
      replica: "beta",
      revision: { alpha: 1, beta: 1 },
      lamport: 3,
      payload: { title: "t", body: "R" },
    });
    const preview = previewResolution(
      "note-1",
      [base, left, right],
      ResolutionStrategy.FIELD_MERGE,
    );
    assert.deepEqual(preview.entities[0]?.payload, { title: "L", body: "R" });
    assert.deepEqual(preview.unresolvedFields, []);
    assert.equal(preview.resolves, true);
    const overlapping = previewResolution(
      "note-1",
      [
        change({ replica: "alpha", payload: { title: "L" }, lamport: 1 }),
        change({ replica: "beta", payload: { title: "R" }, lamport: 2 }),
      ],
      ResolutionStrategy.FIELD_MERGE,
    );
    assert.deepEqual(overlapping.unresolvedFields, ["title"]);
    assert.equal(overlapping.resolves, false);
  });

  it("keeps manual previews open", () => {
    const preview = previewResolution(
      "note-1",
      [
        change({ replica: "alpha", payload: { title: "L" }, lamport: 1 }),
        change({ replica: "beta", payload: { title: "R" }, lamport: 2 }),
      ],
      ResolutionStrategy.MANUAL,
    );
    assert.deepEqual(preview.unresolvedFields, ["title"]);
    assert.equal(preview.resolves, false);
    assert.deepEqual(preview.entities[0]?.heads, ["alpha@1", "beta@1"]);
  });

  it("handles empty and single change previews", () => {
    const empty = previewResolution(
      "note-1",
      [],
      ResolutionStrategy.FIELD_MERGE,
    );
    assert.deepEqual(empty.entities, []);
    assert.equal(empty.resolves, false);
    const single = previewResolution(
      "note-1",
      [change({ payload: { title: "t" } })],
      ResolutionStrategy.MANUAL,
    );
    assert.deepEqual(single.entities[0]?.payload, { title: "t" });
    assert.equal(single.resolves, true);
  });

  it("is permutation independent", () => {
    const changes = [
      change({
        replica: "alpha",
        lamport: 3,
        payload: { title: "A", body: "x" },
      }),
      change({ replica: "beta", lamport: 2, payload: { title: "B" } }),
      change({ replica: "gamma", lamport: 5, payload: { body: "y" } }),
    ];
    for (const strategy of Object.values(ResolutionStrategy)) {
      const rendered = new Set<string>();
      for (const order of permutations(changes)) {
        rendered.add(
          canonicalJson(previewResolution("note-1", order, strategy)),
        );
      }
      assert.equal(rendered.size, 1, strategy);
    }
    assert.deepEqual(mergedRevision(headsOf(changes)), {
      alpha: 1,
      beta: 1,
      gamma: 1,
    });
    assert.equal(MISSING, MISSING);
  });
});

function permutations<T>(values: readonly T[]): T[][] {
  if (values.length <= 1) return [[...values]];
  const result: T[][] = [];
  values.forEach((value, index) => {
    const rest = [...values.slice(0, index), ...values.slice(index + 1)];
    for (const tail of permutations(rest)) result.push([value, ...tail]);
  });
  return result;
}

describe("console state", () => {
  it("loads replicas and keeps a valid selection", () => {
    const loaded = applySyncAction(initialSyncCore, {
      type: "replicas/loaded",
      replicas: [replicaSummary({ replica: "beta" }), replicaSummary()],
    });
    assert.deepEqual(
      loaded.replicas.map((replica) => replica.replica),
      ["alpha", "beta"],
    );
    assert.equal(loaded.selectedReplica, "alpha");
    const reselected = applySyncAction(loaded, {
      type: "replica/select",
      replica: "beta",
    });
    assert.equal(reselected.selectedReplica, "beta");
    const reloaded = applySyncAction(reselected, {
      type: "replicas/loaded",
      replicas: [replicaSummary()],
    });
    assert.equal(reloaded.selectedReplica, "alpha");
  });

  it("loads changes sorted and conflicts with a selection", () => {
    const core = applySyncAction(initialSyncCore, {
      type: "changes/loaded",
      changes: [
        change({ sequence: 2, lamport: 4 }),
        change({ sequence: 1, lamport: 1 }),
      ],
    });
    assert.deepEqual(
      core.changes.map((entry) => entry.changeId),
      ["alpha@1", "alpha@2"],
    );
    const withConflicts = applySyncAction(core, {
      type: "conflicts/loaded",
      conflicts: [
        conflictRecord({
          conflictId: "conflict-2",
          status: ConflictStatus.RESOLVED,
        }),
        conflictRecord({ conflictId: "conflict-1" }),
      ],
    });
    assert.equal(withConflicts.selectedConflict, "conflict-1");
    assert.deepEqual(
      withConflicts.conflicts.map((conflict) => conflict.conflictId),
      ["conflict-1", "conflict-2"],
    );
    const selected = applySyncAction(withConflicts, {
      type: "conflict/select",
      conflictId: "conflict-2",
    });
    assert.equal(selected.selectedConflict, "conflict-2");
  });

  it("loads backups, plans and reports", () => {
    let core = applySyncAction(initialSyncCore, {
      type: "checkpoints/loaded",
      checkpoints: [
        checkpointRecord("ckpt-000002"),
        checkpointRecord("ckpt-000001"),
      ],
    });
    assert.deepEqual(
      core.checkpoints.map((record) => record.checkpointId),
      ["ckpt-000001", "ckpt-000002"],
    );
    core = applySyncAction(core, { type: "plan/loaded", plan: null });
    assert.equal(core.plan, null);
    core = applySyncAction(core, {
      type: "report/loaded",
      report: {
        source: "alpha",
        target: "beta",
        strategy: ResolutionStrategy.KEEP_BOTH,
        transferred: 1,
        skipped: 0,
        conflicts: 1,
        resolved: 1,
        before: {},
        after: { alpha: 1 },
        changed: true,
      },
    });
    assert.equal(core.report?.transferred, 1);
  });

  it("tracks status and errors", () => {
    const loading = applySyncAction(initialSyncCore, {
      type: "status/loading",
    });
    assert.equal(loading.status, SyncStatus.LOADING);
    const failed = applySyncAction(loading, {
      type: "status/error",
      message: "boom",
    });
    assert.equal(failed.status, SyncStatus.ERROR);
    assert.equal(failed.error, "boom");
    const ready = applySyncAction(failed, { type: "status/ready" });
    assert.equal(ready.status, SyncStatus.READY);
    assert.equal(ready.error, "");
  });

  it("sets the strategy and resets", () => {
    const changed = applySyncAction(initialSyncCore, {
      type: "strategy/set",
      strategy: ResolutionStrategy.FIELD_MERGE,
    });
    assert.equal(changed.strategy, ResolutionStrategy.FIELD_MERGE);
    const loaded = applySyncAction(changed, {
      type: "replicas/loaded",
      replicas: [replicaSummary()],
    });
    const reset = applySyncAction(loaded, { type: "console/reset" });
    assert.equal(reset.strategy, ResolutionStrategy.LAMPORT_LAST_WRITER);
    assert.equal(reset.replicas.length, 1);
    assert.ok(reset.revision > loaded.revision);
  });

  it("derives selectors", () => {
    const core: SyncConsoleCore = {
      ...initialSyncCore,
      replicas: [
        replicaSummary(),
        replicaSummary({ replica: "beta", openConflicts: 0 }),
      ],
      changes: [
        change({ sequence: 1 }),
        change({ sequence: 2 }),
        change({ replica: "beta", sequence: 1 }),
      ],
      conflicts: [conflictRecord()],
      checkpoints: [
        checkpointRecord("ckpt-000001"),
        checkpointRecord("ckpt-000002"),
      ],
      selectedReplica: "alpha",
      selectedConflict: "conflict-1",
      strategy: ResolutionStrategy.FIELD_MERGE,
    };
    assert.equal(selectReplica(core, "alpha")?.replica, "alpha");
    assert.equal(selectReplica(core, "missing"), null);
    assert.equal(selectSelectedReplica(core)?.replica, "alpha");
    assert.equal(selectOpenConflicts(core).length, 1);
    assert.equal(selectSelectedConflict(core)?.conflictId, "conflict-1");
    assert.deepEqual(
      selectPendingChanges(core).map((entry) => entry.changeId),
      ["beta@1"],
    );
    assert.ok(selectHasPending(core));
    assert.equal(selectBackupTimeline(core)[0]?.checkpointId, "ckpt-000002");
    assert.equal(selectDivergedReplicas(core).length, 1);
    const preview = selectConflictPreview(core);
    assert.ok(preview === null || preview.entityId === "note-1");
  });

  it("drives the zustand store", () => {
    const store = createSyncConsoleStore();
    store.getState().dispatch({ type: "status/loading" });
    assert.equal(store.getState().status, SyncStatus.LOADING);
    store.getState().dispatch({
      type: "replicas/loaded",
      replicas: [replicaSummary({ replica: "beta" })],
    });
    assert.equal(store.getState().selectedReplica, "beta");
    assert.equal(store.getState().revision, 1);
  });
});

function checkpointRecord(checkpointId: string) {
  return {
    checkpointId,
    sequence: 1,
    entryCount: 1,
    stateDigest: DIGEST,
    logDigest: DIGEST,
    label: "test",
    vector: { alpha: 1 },
  };
}

describe("API helpers", () => {
  it("builds query strings and urls", () => {
    assert.equal(queryString({}), "");
    assert.equal(
      queryString({ b: 2, a: "x", skip: undefined, flag: true }),
      "?a=x&b=2&flag=true",
    );
    assert.equal(
      routeUrl("local://sync", "replica.list", { limit: 5 }),
      "local://sync/replica.list?limit=5",
    );
    assert.equal(routeUrl("local://sync/", "/health"), "local://sync/health");
    assert.ok(etagForValue({ a: 1 }).startsWith('W/"'));
  });

  it("parses compare replies", () => {
    const result = compareFromWire({
      relation: "after",
      source: "alpha",
      target: "beta",
      source_vector: { alpha: 2 },
      target_vector: { alpha: 1 },
    });
    assert.equal(result.relation, "after");
    assert.deepEqual(result.sourceVector, { alpha: 2 });
    assert.equal(compareFromWire({}).relation, "equal");
  });
});

describe("API client", () => {
  function makeClient(
    handler: (request: Request) => Response | Promise<Response>,
  ): { client: SyncClient; requests: Request[] } {
    const requests: Request[] = [];
    const client = new SyncClient({
      transport: async (request) => {
        requests.push(request);
        return handler(request);
      },
      baseUrl: "local://sync",
    });
    return { client, requests };
  }

  it("lists replicas through an envelope", async () => {
    const { client, requests } = makeClient(() =>
      jsonResponse(
        envelope([
          {
            replica: "alpha",
            clock: 2,
            vector: { alpha: 2 },
            pending: 0,
            entities: 1,
            tombstones: 0,
            conflicts: 0,
            open_conflicts: 0,
            strategy: "manual",
          },
        ]),
      ),
    );
    const replicas = await client.replicas();
    assert.equal(replicas.length, 1);
    assert.equal(replicas[0]?.strategy, ResolutionStrategy.MANUAL);
    assert.equal(requests[0]?.headers.get("x-v6-request-id"), "sync-000001");
    assert.equal(new URL(requests[0]!.url).pathname, "/replica.list");
  });

  it("sends query parameters and bodies", async () => {
    const payloads: unknown[] = [];
    const { client, requests } = makeClient(async (request) => {
      payloads.push(request.method === "GET" ? null : await request.json());
      if (new URL(request.url).pathname === "/sync.plan") {
        return jsonResponse(
          envelope({
            replica: "beta",
            count: 0,
            from_vector: {},
            to_vector: {},
            needs_checkpoint: false,
            checkpoint_id: "",
            entries: [],
          }),
        );
      }
      return jsonResponse(envelope({ conflict_id: "conflict-1" }));
    });
    const plan = await client.plan("beta");
    assert.equal(plan.replica, "beta");
    assert.equal(new URL(requests[0]!.url).searchParams.get("replica"), "beta");
    await client.resolve("beta", "conflict-1", ResolutionStrategy.FIELD_MERGE);
    assert.deepEqual(payloads[1], {
      replica: "beta",
      conflict_id: "conflict-1",
      strategy: "field_merge",
    });
    assert.equal(client.requestCount(), 2);
    assert.equal(client.lastRequest()?.method, "POST");
    assert.equal(client.requestsFor("sync.plan").length, 1);
    client.reset();
    assert.equal(client.requestCount(), 0);
  });

  it("pushes changes in wire form", async () => {
    let body: unknown = null;
    const { client } = makeClient(async (request) => {
      body = await request.json();
      return jsonResponse(envelope([{ change_id: "alpha@1", applied: true }]));
    });
    const results = await client.push("beta", [
      change({ payload: { title: "t" } }),
    ]);
    assert.equal(results[0]?.applied, true);
    const pushed = body as {
      replica: string;
      entries: Record<string, unknown>[];
    };
    assert.equal(pushed.replica, "beta");
    assert.equal(pushed.entries[0]?.entity_id, "note-1");
    assert.equal(pushed.entries[0]?.kind, "put");
  });

  it("wraps API failures", async () => {
    const { client } = makeClient(() =>
      jsonResponse(
        {
          error: { code: "conflict", message: "Duplicate", details: { id: 1 } },
        },
        409,
      ),
    );
    await assert.rejects(
      () => client.pull("alpha"),
      (error: unknown) => {
        assert.ok(error instanceof SyncClientError);
        assert.equal(error.code, "conflict");
        assert.equal(error.status, 409);
        assert.deepEqual(error.details, { id: 1 });
        assert.match(describeClientError(error), /conflict \(409\): Duplicate/);
        return true;
      },
    );
  });

  it("rejects non-envelope replies", async () => {
    const { client } = makeClient(() => jsonResponse({ nope: true }));
    await assert.rejects(() => client.health(), /not an envelope/);
    const { client: failing } = makeClient(() => jsonResponse({}, 500));
    await assert.rejects(() => failing.health(), /status 500/);
  });

  it("reads checkpoints and state", async () => {
    const { client } = makeClient((request) => {
      const path = new URL(request.url).pathname;
      if (path === "/checkpoint.list") {
        return jsonResponse(
          envelope([
            {
              checkpoint_id: "ckpt-000001",
              sequence: 1,
              entry_count: 1,
              state_digest: DIGEST,
              log_digest: DIGEST,
              label: "first",
              vector: { alpha: 1 },
            },
          ]),
        );
      }
      if (path === "/state.get") {
        return jsonResponse(envelope({ replica: "alpha", entities: [] }));
      }
      if (path === "/log.compact") {
        return jsonResponse(envelope({ dropped: 1, kept: 0 }));
      }
      if (path === "/validate") {
        return jsonResponse(envelope({ ok: true, issues: [] }));
      }
      return jsonResponse(envelope({ ok: true }));
    });
    const backups = await client.checkpoints();
    assert.equal(backups[0]?.checkpointId, "ckpt-000001");
    const state = await client.state("alpha");
    assert.equal(state.replica, "alpha");
    assert.equal((await client.compact()).dropped, 1);
    assert.equal((await client.validate()).ok, true);
  });
});
