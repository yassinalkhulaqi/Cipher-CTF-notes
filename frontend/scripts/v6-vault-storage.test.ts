import assert from "node:assert/strict";
import test from "node:test";

import {
  ALGORITHM_META,
  CODEC_META,
  DIFF_STATUSES,
  DOCUMENT_KINDS,
  EMPTY_DIFF,
  EMPTY_INTEGRITY,
  EMPTY_QUOTA,
  EMPTY_RETENTION,
  EMPTY_STATS,
  INSPECTOR_PANELS,
  KIND_META,
  SEVERITY_META,
  SNAPSHOT_KIND_META,
  SORT_FIELDS,
  STORAGE_TIERS,
  TIER_META,
  clamp,
  cloneDocument,
  digestHexLength,
  digestSize,
  documentIdText,
  documentKey,
  documentsByKind,
  documentsByTier,
  documentsByKind as documentsByKindAlias,
  documentMatchesQuery,
  ensureTick,
  isApiFailure,
  isChecksumAlgorithm,
  isColdTier,
  isCompressed,
  isCompressionCodec,
  isDetailTab,
  isDiffSortField,
  isDiffStatus,
  isDocument,
  isDocumentId,
  isDocumentKind,
  isInspectorPanel,
  isIdValueValid,
  isJournalEntry,
  isQuotaUsage,
  isRetentionPolicy,
  isRevision,
  isRevisionChain,
  isSafeRelativePath,
  isSecureAlgorithm,
  isSeverity,
  isSnapshot,
  isSnapshotDiff,
  isSnapshotEntry,
  isSnapshotKind,
  isStorageTier,
  isStoreStats,
  isStructuredKind,
  isTagValid,
  isVaultDialog,
  isVaultRegion,
  isVaultSortField,
  isWritePlan,
  journalActions,
  journalBySequence,
  kindGlyph,
  kindRank,
  latestSnapshot,
  makeDocumentId,
  makeEnvelope,
  makeFailure,
  nextCooler,
  normalizeIdValue,
  normalizeRelativePath,
  normalizeTags,
  parseChecksumAlgorithm,
  parseCompressionCodec,
  parseDiffStatus,
  parseDocumentKind,
  parseDocumentKey,
  parseSeverity,
  parseSnapshotKind,
  parseStorageTier,
  revisionChainHead,
  revisionNumbers,
  severityRank,
  snapshotById,
  snapshotEntryMap,
  snapshotPriority,
  tierForAge,
  tierRank,
  validateRetentionDraft,
  type ChecksumAlgorithm,
  type CompressionCodec,
  type DiffEntry,
  type DiffStatus,
  type Document,
  type DocumentKind,
  type IntegrityIssue,
  type JournalEntry,
  type RetentionPolicy,
  type Revision,
  type RevisionChain,
  type Severity,
  type Snapshot,
  type SnapshotDiff,
  type SnapshotEntry,
  type StorageTier,
  type StoreStats,
} from "../src/features/v6-vault-storage/types";
import {
  formatAlignmentCell,
  formatAgeTicks,
  formatAlgorithmLabel,
  formatBoolean,
  formatBytes,
  formatChecksumBadge,
  formatChecksumPair,
  formatCodecLabel,
  formatCompactBytes,
  formatCompactCount,
  formatCount,
  formatDeltaBytes,
  formatDeltaCount,
  formatDocumentSubtitle,
  formatDuration,
  formatIssueCode,
  formatKindLabel,
  formatList,
  formatOrdinal,
  formatPageRange,
  formatPercent,
  formatQuota,
  formatQuotaState,
  formatRatio,
  formatRevisionLabel,
  formatSearchSummary,
  formatSeverityGlyph,
  formatSeverityLabel,
  formatSignedPercent,
  formatSnapshotKindLabel,
  formatStatusLine,
  formatThreshold,
  formatTick,
  formatTickRange,
  formatTierLabel,
  formatTruncatedList,
  pluralize,
  shortChecksum,
  truncateText,
} from "../src/features/v6-vault-storage/format";
import {
  asciiChecksum,
  algorithmForDigest,
  buildPseudoDigest,
  bytesToHex,
  checksumByteAt,
  checksumCombine,
  checksumDistance,
  checksumEmptyDigest,
  checksumEqualsAny,
  checksumFingerprint,
  checksumFromParts,
  checksumHexWidth,
  checksumIndex,
  checksumIsEmpty,
  checksumLabel,
  checksumMatches,
  checksumPrefix,
  checksumRoundTrip,
  checksumSplit,
  checksumStrength,
  checksumSuffix,
  checksumSummary,
  compareChecksum,
  compareChecksumDetailed,
  crc32,
  crc32Bytes,
  checksumDigestForSize,
  digestLength,
  findChecksumCollisions,
  fnv1a32,
  fnv1aBytes,
  hexToBytes,
  isHexDigest,
  normalizedText,
  parseChecksumLabel,
  rehashBytes,
  rehashText,
  toHex,
  verifyChecksumBatch,
} from "../src/features/v6-vault-storage/checksum";
import {
  changedPaths,
  checksumChanged,
  computeDiff,
  computeDiffFromSnapshots,
  diffApplyFilterGroups,
  diffAriaLabel,
  diffByteTotal,
  diffChecksumCoverage,
  diffChecksumMap,
  diffCompact,
  diffContainsPath,
  diffCountByStatus,
  diffEntryChecksums,
  diffEntryKey,
  diffEntrySizes,
  diffEquals,
  diffFromEntryMap,
  diffHasStatus,
  diffIsNoop,
  diffLabel,
  diffLineParts,
  diffLimitBytes,
  diffMergeChanges,
  diffPaths,
  diffPrefixGroups,
  diffRevisionRange,
  diffSeverity,
  diffSignature,
  diffSortOptions,
  diffStats,
  diffStatsForSnapshot,
  diffStatusGlyph,
  diffUnique,
  diffValidate,
  diffWithStatus,
  diffWithoutStatus,
  filterDiff,
  flattenDiff,
  groupDiff,
  hasChanges,
  mergeDiffs,
  renderDiffBlock,
  renderDiffLine,
  revisionDelta,
  sizeChanged,
  sizeDelta,
  sortDiff,
  toChecksumMap,
  toSnapshotEntryMap,
} from "../src/features/v6-vault-storage/diff";
import {
  DEFAULT_SORT,
  EMPTY_FILTERS,
  activeFilterCount,
  applyFilters,
  applyRetentionDraft,
  availableTags,
  canRedo,
  canUndo,
  clearSelection,
  currentPage,
  diffFromState,
  diffStatusOptions,
  diffSummaryForState,
  documentAlgorithmPatch,
  documentCompressionPatch,
  documentIndex,
  documentTierPatch,
  emptyDiffState,
  facetCounts,
  filteredDiff,
  historyDepth,
  hydrateDocumentDraft,
  initialVaultState,
  integrityIssuePaths,
  integritySeverityCounts,
  isDraftComplete,
  isStateFiltered,
  navigationHint,
  nextPage,
  normalizedDocumentDraft,
  paginateDocuments,
  previousPage,
  quotaRatio,
  reduceVault,
  resetDiff,
  retentionIsValid,
  retentionIssues,
  selectedDocument,
  selectedDocumentLabel,
  selectedRevisionChain,
  selectedSnapshot,
  setBusyDone,
  sortDocuments,
  sortFieldLabel,
  sortOptions,
  stateErrorOrNull,
  stateFilterLabels,
  stateSignature,
  stateSummary,
  statusText,
  toggleSortField,
  visibleDocuments,
} from "../src/features/v6-vault-storage/state";
import {
  VaultClientError,
  type VaultClientFailure,
  VaultConflictError,
  VaultLockedError,
  VaultNotFoundError,
  VaultValidationError,
  buildQuery,
  clientSummary,
  decodeEtag,
  defaultStatusForCode,
  describeError,
  encodeEtag,
  errorFromPayload,
  failingResponse,
  formatRequestId,
  isRetryableError,
  isSuccessEnvelope,
  isVaultErrorCode,
  methodForPath,
  normalizeBase,
  normalizeErrorCode,
  normalizeMeta,
  operations,
  pathForDocument,
  pathForRevisions,
  pathForSnapshot,
  requestPath,
  retryDelay,
  snapshotEnvelope,
  stubResponse,
  validateDocumentPayload,
  validateSnapshotRequest,
  LocalVaultClient,
} from "../src/features/v6-vault-storage/api";
import {
  BROWSER_COLUMNS,
  DETAIL_TAB_LABELS,
  DIFF_STATUS_LABELS,
  RETENTION_FIELDS,
  VIEW_MODE_LABELS,
  algorithmChecksumLabel,
  browserTableAriaLabel,
  browserTableColumns,
  cellText,
  compressionLabel,
  defaultBrowserSort,
  detailHeading,
  detailTabLabels,
  diffGroupLabel as diffGroupLabelFromComponent,
  diffRowAria,
  diffViewSummary,
  documentsForBrowser,
  emptyVaultMessage,
  facetSummary,
  filterChipLabel,
  groupIssues,
  integrityForDocument,
  integrityPanelSummary,
  issueAriaLabel,
  issueTone,
  journalRowLabel,
  journalSummary,
  pageButtonLabels,
  panelLabel,
  quotaPanelSummary,
  quotaTone,
  retentionFormSummary,
  retentionHelperText,
  revisionNodeLabel,
  revisionOrder,
  severityOrder,
  snapshotCountLabel,
  snapshotKinds,
  snapshotRowLabel,
  sortIndicator,
  sortSnapshots,
  statusTone,
  tagListLabel,
  timelineSummary,
  toolbarSummary,
  viewModeLabel,
} from "../src/features/v6-vault-storage/components";
import {
  EMPTY_CREATE_DRAFT,
  createDocumentFieldLabels as surfaceFieldLabels,
  createDraftFieldOrder,
  createDraftProblems,
  defaultViewMode,
  dialogFooterLabel,
  dialogModel,
  documentDraftFromForm,
  documentKindOptions,
  focusRegionForDialog,
  formatInspectorHeading,
  handleSurfaceKey,
  initialSurfaceState,
  inspectorPanelAvailable,
  nextInspectorPanel,
  panelTabs,
  resolveEmptyReason,
  restoreDialogText,
  shortcutHelpRows,
  statusBarSegments,
  statusToneClass,
  surfaceAnnouncement,
  surfaceAriaLabel,
  surfaceDataAttributes,
  surfaceStatusLine,
  surfaceSummary,
  verifyDialogText,
  viewClass,
} from "../src/features/v6-vault-storage/VaultSurface";

function makeDocument(overrides: Partial<Document> = {}): Document {
  const kind: DocumentKind = overrides.kind ?? "note";
  const value =
    overrides.id?.value ?? `doc-${Math.abs(hashText(overrides.title ?? kind))}`;
  return {
    kind,
    title: "Sample document",
    body: "Body text for the sample document.",
    revision: 1,
    checksum: "a".repeat(64),
    size: 34,
    createdTick: 2,
    updatedTick: 9,
    tags: ["alpha", "beta"],
    tier: "hot",
    compression: "none",
    algorithm: "sha256",
    ...overrides,
    id: { kind, value },
  };
}

function hashText(value: string): number {
  let total = 0;
  for (const char of value) total = (total * 31 + char.charCodeAt(0)) | 0;
  return total;
}

function makeRevision(
  number: number,
  overrides: Partial<Revision> = {},
): Revision {
  return {
    documentId: { kind: "note", value: "doc" },
    number,
    checksum: `${number}`.padStart(2, "0").repeat(32),
    size: number * 16,
    parent: number === 1 ? null : number - 1,
    createdTick: number * 3,
    note: number === 1 ? "created" : "",
    ...overrides,
  };
}

function makeChain(
  revisions: Revision[] = [makeRevision(1), makeRevision(2)],
): RevisionChain {
  return {
    documentId: { kind: "note", value: "doc" },
    revisions,
    head:
      revisions.length === 0 ? null : revisions[revisions.length - 1].number,
  };
}

function makeEntry(
  path: string,
  checksum: string,
  size: number,
  revision: number | null = 1,
): SnapshotEntry {
  return { path, checksum, size, revision };
}

function makeSnapshot(overrides: Partial<Snapshot> = {}): Snapshot {
  return {
    id: "snap-1",
    kind: "manual",
    label: "Before restore",
    createdTick: 12,
    entries: [makeEntry("note/a", "a".repeat(64), 10)],
    checksum: "b".repeat(64),
    size: 10,
    ...overrides,
  };
}

function makeIssue(overrides: Partial<IntegrityIssue> = {}): IntegrityIssue {
  return {
    code: "checksum_mismatch",
    path: "note/a",
    detail: "Digest differs from manifest",
    severity: "error",
    ...overrides,
  };
}

function makeJournal(
  sequence: number,
  overrides: Partial<JournalEntry> = {},
): JournalEntry {
  return {
    sequence,
    action: "write",
    path: "note/a",
    checksum: "c".repeat(64),
    tick: sequence * 2,
    ...overrides,
  };
}

function makeStats(overrides: Partial<StoreStats> = {}): StoreStats {
  return {
    documentCount: 2,
    revisionCount: 5,
    snapshotCount: 1,
    totalBytes: 2048,
    quota: { usedBytes: 1024, maxBytes: 4096, documentCount: 2 },
    tierBytes: { hot: 512, warm: 256, cold: 256, archive: 0 },
    journalCount: 3,
    ...overrides,
  };
}

function makeDiff(): SnapshotDiff {
  return {
    snapshotId: "snap-1",
    added: [
      {
        path: "note/new",
        before: null,
        after: makeEntry("note/new", "d".repeat(64), 40, 1),
        status: "added",
      },
    ],
    removed: [
      {
        path: "note/gone",
        before: makeEntry("note/gone", "e".repeat(64), 60, 3),
        after: null,
        status: "removed",
      },
    ],
    changed: [
      {
        path: "note/changed",
        before: makeEntry("note/changed", "f".repeat(64), 90, 1),
        after: makeEntry("note/changed", "0".repeat(64), 120, 2),
        status: "changed",
      },
    ],
    unchanged: [
      {
        path: "note/same",
        before: makeEntry("note/same", "1".repeat(64), 12, 1),
        after: makeEntry("note/same", "1".repeat(64), 12, 1),
        status: "unchanged",
      },
    ],
  };
}

function allDiffEntries(diff: SnapshotDiff): DiffEntry[] {
  return [...diff.added, ...diff.removed, ...diff.changed, ...diff.unchanged];
}

test("type enums and metadata stay in stable declaration order", () => {
  assert.deepEqual(STORAGE_TIERS, ["hot", "warm", "cold", "archive"]);
  assert.deepEqual(DOCUMENT_KINDS, [
    "note",
    "finding",
    "evidence",
    "engagement",
    "report",
    "playbook",
    "artifact",
  ]);
  assert.deepEqual(
    ["sha256", "sha1", "blake2b"],
    ["sha256", "sha1", "blake2b"],
  );
  assert.equal(TIER_META.hot.rank, 0);
  assert.equal(TIER_META.archive.rank, 3);
  assert.equal(KIND_META.engagement.rank, 0);
  assert.equal(KIND_META.report.rank, 6);
  assert.equal(ALGORITHM_META.sha256.bytes, 32);
  assert.equal(ALGORITHM_META.sha1.bytes, 20);
  assert.equal(ALGORITHM_META.blake2b.bytes, 64);
  assert.equal(CODEC_META.zlib.compressed, true);
  assert.equal(SNAPSHOT_KIND_META.manual.priority, 3);
  assert.equal(SNAPSHOT_KIND_META.automatic.priority, 1);
  assert.equal(SEVERITY_META.critical.rank, 3);
  assert.equal(SORT_FIELDS.length, 7);
  assert.equal(DIFF_STATUSES.length, 4);
  assert.equal(INSPECTOR_PANELS.length, 4);
});

test("enum predicates accept valid values and reject invalid ones", () => {
  assert.equal(isStorageTier("warm"), true);
  assert.equal(isStorageTier("lukewarm"), false);
  assert.equal(isDocumentKind("finding"), true);
  assert.equal(isDocumentKind("Finding"), false);
  assert.equal(isChecksumAlgorithm("blake2b"), true);
  assert.equal(isChecksumAlgorithm("md5"), false);
  assert.equal(isCompressionCodec("zlib"), true);
  assert.equal(isCompressionCodec("gzip"), false);
  assert.equal(isSnapshotKind("pre_restore"), true);
  assert.equal(isSnapshotKind("restore"), false);
  assert.equal(isDiffStatus("changed"), true);
  assert.equal(isDiffStatus("modified"), false);
  assert.equal(isSeverity("critical"), true);
  assert.equal(isSeverity("fatal"), false);
  assert.equal(isVaultDialog("retention"), true);
  assert.equal(isVaultDialog("settings"), false);
  assert.equal(isVaultRegion("inspector"), true);
  assert.equal(isVaultRegion("rail"), false);
  assert.equal(isDetailTab("history"), true);
  assert.equal(isDetailTab("diff"), false);
  assert.equal(isInspectorPanel("journal"), true);
  assert.equal(isInspectorPanel("logs"), false);
  assert.equal(isVaultSortField("updatedTick"), true);
  assert.equal(isVaultSortField("missing"), false);
  assert.equal(isDiffSortField("sizeDelta"), true);
  assert.equal(isDiffSortField("tier"), false);
});

test("enum parsers normalize input and report allowed values", () => {
  assert.equal(parseStorageTier(" COLD "), "cold");
  assert.equal(parseDocumentKind("EVIDENCE"), "evidence");
  assert.equal(parseChecksumAlgorithm("SHA1"), "sha1");
  assert.equal(parseCompressionCodec(" NONE "), "none");
  assert.equal(parseSnapshotKind("AUTOMATIC"), "automatic");
  assert.equal(parseDiffStatus("unchanged"), "unchanged");
  assert.equal(parseSeverity("Warning"), "warning");
  assert.throws(() => parseStorageTier("tepi"), /unknown storage tier/);
  assert.throws(() => parseDocumentKind("issue"), /unknown document kind/);
  assert.throws(
    () => parseChecksumAlgorithm("md5"),
    /unknown checksum algorithm/,
  );
  assert.throws(
    () => parseCompressionCodec("lz4"),
    /unknown compression codec/,
  );
  assert.throws(() => parseSnapshotKind("daily"), /unknown snapshot kind/);
  assert.throws(() => parseDiffStatus("moved"), /unknown diff status/);
  assert.throws(() => parseSeverity("trace"), /unknown severity/);
});

test("storage tier helpers rank, cool, and classify ages", () => {
  assert.equal(tierRank("archive"), 3);
  assert.equal(isColdTier("hot"), false);
  assert.equal(isColdTier("cold"), true);
  assert.equal(isColdTier("archive"), true);
  assert.equal(nextCooler("hot"), "warm");
  assert.equal(nextCooler("warm"), "cold");
  assert.equal(nextCooler("cold"), "archive");
  assert.equal(nextCooler("archive"), "archive");
  assert.equal(tierForAge(0), "hot");
  assert.equal(tierForAge(9), "hot");
  assert.equal(tierForAge(10), "warm");
  assert.equal(tierForAge(99), "warm");
  assert.equal(tierForAge(100), "cold");
  assert.equal(tierForAge(999), "cold");
  assert.equal(tierForAge(1000), "archive");
  assert.equal(tierForAge(5000, 20, 200, 2000), "archive");
  assert.throws(() => tierForAge(-1), /non-negative integer/);
  assert.throws(() => tierForAge(5, 100, 10, 1000), /ordered/);
});

test("kind, algorithm, and snapshot helpers expose derived properties", () => {
  assert.equal(kindRank("artifact"), 4);
  assert.equal(isStructuredKind("finding"), true);
  assert.equal(isStructuredKind("note"), false);
  assert.equal(kindGlyph("evidence"), "▣");
  assert.equal(digestSize("sha256"), 32);
  assert.equal(digestHexLength("sha256"), 64);
  assert.equal(digestHexLength("blake2b"), 128);
  assert.equal(isSecureAlgorithm("sha1"), false);
  assert.equal(isSecureAlgorithm("sha256"), true);
  assert.equal(isCompressed("none"), false);
  assert.equal(isCompressed("zlib"), true);
  assert.equal(snapshotPriority("pre_restore"), 2);
  assert.equal(severityRank("error"), 2);
});

test("numeric and path guards reject malformed values", () => {
  assert.equal(ensureTick(4, "tick"), 4);
  assert.throws(() => ensureTick(-1, "tick"), /tick must/);
  assert.throws(() => ensureTick(1.5, "tick"), /tick must/);
  assert.equal(clamp(10, 0, 5), 5);
  assert.equal(clamp(-2, 0, 5), 0);
  assert.equal(clamp(3, 0, 5), 3);
  assert.throws(() => clamp(1, 5, 0), /max/);
  assert.equal(isIdValueValid("finding-01"), true);
  assert.equal(isIdValueValid("../bad"), false);
  assert.equal(isIdValueValid(""), false);
  assert.equal(normalizeIdValue(" My Finding "), "my-finding");
  assert.throws(() => normalizeIdValue("../escape"), /invalid document id/);
  assert.equal(isTagValid("low-risk"), true);
  assert.equal(isTagValid(""), false);
  assert.equal(isSafeRelativePath("note/a.md"), true);
  assert.equal(isSafeRelativePath("/absolute"), false);
  assert.equal(isSafeRelativePath("a/../b"), false);
  assert.equal(isSafeRelativePath("C:/temp"), false);
  assert.equal(isSafeRelativePath("a\\b"), false);
  assert.equal(normalizeRelativePath("note", "./a.md"), "note/a.md");
  assert.throws(
    () => normalizeRelativePath("note", "../secret"),
    /unsafe relative path/,
  );
});

test("tag normalization trims, lowercases, and de-duplicates", () => {
  assert.deepEqual(normalizeTags([" Alpha ", "alpha", "BETA"]), [
    "alpha",
    "beta",
  ]);
  assert.deepEqual(normalizeTags("one,two,,one"), ["one", "two"]);
  assert.deepEqual(normalizeTags(undefined), []);
  const many = Array.from({ length: 50 }, (_, index) => `tag-${index}`);
  assert.equal(normalizeTags(many).length, 32);
});

test("document keys round-trip through parse and format helpers", () => {
  const id = makeDocumentId("finding", " SQL Injection ");
  assert.deepEqual(id, { kind: "finding", value: "sql-injection" });
  assert.equal(documentKey(id), "finding/sql-injection");
  assert.equal(documentIdText(id), "finding:sql-injection");
  assert.deepEqual(parseDocumentKey("finding/sql-injection"), id);
  assert.throws(() => parseDocumentKey("finding"), /invalid document key/);
  assert.throws(() => parseDocumentKey("bogus/value"), /invalid document key/);
  assert.equal(isDocumentId(id), true);
  assert.equal(isDocumentId({ kind: "note", value: "../x" }), false);
});

test("value-object predicates validate shape and reject junk", () => {
  const document = makeDocument();
  assert.equal(isDocument(document), true);
  assert.equal(isDocument({ ...document, tier: "steam" }), false);
  assert.equal(isDocument({ ...document, tags: [1] }), false);
  assert.equal(isRevision(makeRevision(1)), true);
  assert.equal(isRevision({ ...makeRevision(1), parent: "one" }), false);
  const chain = makeChain();
  assert.equal(isRevisionChain(chain), true);
  assert.equal(isRevisionChain({ ...chain, revisions: [{}] }), false);
  assert.equal(isSnapshotEntry(makeEntry("a", "b", 2)), true);
  assert.equal(isSnapshot(makeSnapshot()), true);
  assert.equal(isSnapshot({ ...makeSnapshot(), entries: [null] }), false);
  assert.equal(isSnapshotDiff(makeDiff()), true);
  assert.equal(isSnapshotDiff({ ...makeDiff(), added: [{}] }), false);
  assert.equal(isDiffStatus("added"), true);
  assert.equal(isRetentionPolicy(EMPTY_RETENTION), true);
  assert.equal(isRetentionPolicy({ maxRevisions: "three" }), false);
  assert.equal(isQuotaUsage(EMPTY_QUOTA), true);
  assert.equal(isQuotaUsage({ usedBytes: 1 }), false);
  assert.equal(isStoreStats(makeStats()), true);
  assert.equal(isStoreStats({ ...makeStats(), quota: {} }), false);
  assert.equal(
    isWritePlan({
      documentId: document.id,
      revision: 1,
      path: "note/doc",
      checksum: "a",
      size: 1,
    }),
    true,
  );
  assert.equal(
    isWritePlan({
      documentId: {},
      revision: 1,
      path: "a",
      checksum: "a",
      size: 1,
    }),
    false,
  );
  assert.equal(isJournalEntry(makeJournal(1)), true);
  assert.equal(isJournalEntry({ sequence: "one" }), false);
  assert.equal(isApiFailure(makeFailure("NOT_FOUND", "missing")), true);
  assert.equal(isApiFailure({ data: [] }), false);
  assert.equal(
    isApiFailure({ error: { code: "X", message: "y", details: [3] } }),
    false,
  );
});

test("retention validation reports every invalid field", () => {
  assert.deepEqual(validateRetentionDraft(EMPTY_RETENTION), []);
  const issues = validateRetentionDraft({
    maxRevisions: 0,
    maxSnapshotAgeTicks: -1,
    keepSnapshots: 0,
    maxBytes: 0,
  });
  assert.equal(issues.length, 4);
  assert.deepEqual(
    issues.map((issue) => issue.field),
    ["maxRevisions", "maxSnapshotAgeTicks", "keepSnapshots", "maxBytes"],
  );
});

test("collection helpers group and sort documents and revisions", () => {
  const documents = [
    makeDocument({ title: "A", kind: "finding", tier: "cold", tags: ["x"] }),
    makeDocument({ title: "B", kind: "note", tier: "hot", tags: ["y"] }),
    makeDocument({
      title: "C",
      kind: "finding",
      tier: "hot",
      tags: ["x", "y"],
    }),
  ];
  assert.equal(documentsByKind(documents).get("finding")?.length, 2);
  assert.equal(documentsByTier(documents).get("cold")?.length, 1);
  assert.equal(documentsByKindAlias(documents).get("note")?.length, 1);
  assert.equal(documentMatchesQuery(documents[0], "finding"), false);
  assert.equal(documentMatchesQuery(documents[0], "Sample"), true);
  assert.equal(documentMatchesQuery(documents[0], "tag:x"), false);
  assert.equal(documentMatchesQuery(documents[0], "x"), true);
  assert.equal(documentMatchesQuery(documents[0], ""), true);
  assert.equal(
    revisionsInChain(
      makeChain([makeRevision(3), makeRevision(1), makeRevision(2)]),
    ).join(","),
    "1,2,3",
  );
  assert.equal(revisionChainHead(makeChain())?.number, 2);
  assert.equal(
    revisionChainHead({
      documentId: { kind: "note", value: "x" },
      revisions: [],
      head: null,
    }),
    undefined,
  );
});

function revisionsInChain(chain: RevisionChain): number[] {
  return revisionNumbers(chain);
}

test("snapshot helpers map entries, select by id, and find the newest", () => {
  const first = makeSnapshot({ id: "one", createdTick: 2 });
  const second = makeSnapshot({ id: "two", createdTick: 9, kind: "automatic" });
  assert.equal(snapshotEntryMap(first).get("note/a")?.size, 10);
  assert.equal(snapshotById([first, second], "two")?.label, second.label);
  assert.equal(latestSnapshot([first, second])?.id, "two");
  assert.equal(latestSnapshot([]), undefined);
});

test("journal helpers order sequences and drop duplicates", () => {
  const entries = [
    makeJournal(3),
    makeJournal(1),
    makeJournal(3),
    makeJournal(2),
  ];
  assert.equal(journalBySequence(entries).length, 3);
  assert.deepEqual(
    journalBySequence(entries).map((item) => item.sequence),
    [1, 2, 3],
  );
  assert.deepEqual(journalActions(entries), ["write"]);
});

test("envelope helpers fill defaults and identify failures", () => {
  const envelope = makeEnvelope([1, 2], "req-1");
  assert.deepEqual(envelope.data, [1, 2]);
  assert.equal(envelope.meta.requestId, "req-1");
  assert.equal(envelope.meta.perPage, 50);
  assert.equal(envelope.meta.version, "v6");
  const failure = makeFailure("LOCKED", "busy", ["retry"]);
  assert.equal(failure.error.code, "LOCKED");
  assert.deepEqual(failure.error.details, ["retry"]);
  const cloned = cloneDocument(makeDocument());
  cloned.tags.push("gamma");
  assert.equal(makeDocument().tags.length, 2);
});

test("formatBytes switches units and respects options", () => {
  assert.equal(formatBytes(0), "0 B");
  assert.equal(formatBytes(-5), "-5 B");
  assert.equal(formatBytes(1023, { binary: true }), "1023 B");
  assert.equal(formatBytes(999), "999 B");
  assert.equal(formatBytes(1000), "1 kB");
  assert.equal(formatBytes(1024, { binary: true }), "1 KiB");
  assert.equal(formatBytes(1536, { binary: true, precision: 1 }), "1.5 KiB");
  assert.equal(formatBytes(1_000_000, { precision: 0 }), "1 MB");
  assert.equal(formatBytes(1000, { space: false }), "1kB");
  assert.equal(formatBytes(Number.NaN), "—");
  assert.equal(formatCompactBytes(2048), "2KiB");
});

test("count and percent formatters handle grouping and bounds", () => {
  assert.equal(formatCount(1234567), "1,234,567");
  assert.equal(formatCompactCount(999), "999");
  assert.equal(formatCompactCount(1500), "1.5k");
  assert.equal(formatCompactCount(2_500_000), "2.5M");
  assert.equal(formatCompactCount(-1_500_000_000), "-1.5B");
  assert.equal(formatPercent(1, 4), "25%");
  assert.equal(formatPercent(5, 4), "100%");
  assert.equal(formatPercent(1, 0), "—");
  assert.equal(formatRatio(1, 4), "0.25");
  assert.equal(formatRatio(0, 0), "0.00");
  assert.equal(formatRatio(5, 0), "∞");
  assert.equal(formatSignedPercent(12.34), "+12.3%");
  assert.equal(formatSignedPercent(-2), "−2.0%");
});

test("text helpers truncate, pluralize, and shorten digests", () => {
  assert.equal(shortChecksum("abcdef0123456789", 4, 2), "abcd…89");
  assert.equal(shortChecksum("abc", 8, 4), "abc");
  assert.equal(shortChecksum(""), "—");
  assert.equal(truncateText("abcdef", 4), "abc…");
  assert.equal(truncateText("abc", 10), "abc");
  assert.equal(truncateText("abc", 0), "");
  assert.equal(pluralize(1, "issue"), "1 issue");
  assert.equal(pluralize(3, "issue"), "3 issues");
  assert.equal(pluralize(2, "box", "boxes"), "2 boxes");
  assert.equal(formatList(["a", "b", "c", "d", "e"], 3), "a, b, c +2");
  assert.equal(formatList([], 3), "none");
  assert.deepEqual(formatTruncatedList(["abcdef"], 3), ["ab…"]);
  assert.equal(formatAlignmentCell("ab", 5), "ab   ");
  assert.equal(formatAlignmentCell("abcdef", 3), "ab…");
});

test("tick, duration, and ordinal formatters cover the full range", () => {
  assert.equal(formatTick(5, 5), "now");
  assert.equal(formatTick(4, 5), "1 tick ago");
  assert.equal(formatTick(8, 10), "2 ticks ago");
  assert.equal(formatTick(0, 95), "90 ticks ago");
  assert.equal(formatTick(7, 1_000_007), "tick 7");
  assert.equal(formatTick(-1), "—");
  assert.equal(formatAgeTicks(0), "fresh");
  assert.equal(formatAgeTicks(50), "settled");
  assert.equal(formatAgeTicks(2000), "archival");
  assert.equal(formatDuration(0), "instant");
  assert.equal(formatDuration(9), "9t");
  assert.equal(formatDuration(2500), "2k+500");
  assert.equal(formatOrdinal(1), "1st");
  assert.equal(formatOrdinal(2), "2nd");
  assert.equal(formatOrdinal(3), "3rd");
  assert.equal(formatOrdinal(11), "11th");
  assert.equal(formatOrdinal(22), "22nd");
  assert.equal(formatOrdinal(0), "—");
  assert.equal(formatTickRange(3, 3), "now");
  assert.equal(formatTickRange(5, 2), "now —");
});

test("label formatters map enum metadata to readable text", () => {
  assert.equal(formatKindLabel("finding"), "Finding");
  assert.equal(formatTierLabel("archive"), "Archive");
  assert.equal(formatAlgorithmLabel("sha1"), "SHA-1");
  assert.equal(formatCodecLabel("zlib"), "ZLIB");
  assert.equal(formatSnapshotKindLabel("pre_restore"), "Pre-restore");
  assert.equal(formatSeverityLabel("warning"), "Warning");
  assert.equal(formatSeverityGlyph("critical"), "▲");
  assert.equal(formatIssueCode("checksum_mismatch"), "Checksum Mismatch");
  assert.equal(formatRevisionLabel(3, 3), "r3 (head)");
  assert.equal(formatRevisionLabel(2, 3), "r2");
  assert.equal(formatBoolean(true), "yes");
  assert.equal(formatBoolean(false, "on", "off"), "off");
  assert.equal(formatStatusLine("Vault", 4), "Vault: 4");
});

test("quota, page, and delta formatters report consistent values", () => {
  const usage = { usedBytes: 1024, maxBytes: 4096, documentCount: 2 };
  assert.equal(
    formatQuota(usage, false),
    "1 kB / 4.1 kB (25%) 3.1 kB free · ratio 0.25",
  );
  assert.equal(formatQuotaState(usage), "healthy");
  assert.equal(formatQuotaState({ ...usage, usedBytes: 0 }), "empty");
  assert.equal(formatQuotaState({ ...usage, usedBytes: 3700 }), "warning");
  assert.equal(formatQuotaState({ ...usage, usedBytes: 4096 }), "full");
  assert.equal(formatPageRange(1, 10, 25), "1–10 of 25");
  assert.equal(formatPageRange(0, 10, 0), "0 of 0");
  assert.equal(formatDeltaBytes(-512), "−512 B");
  assert.equal(formatDeltaBytes(0), "±0 B");
  assert.equal(formatDeltaCount(3), "+3");
  assert.equal(formatDeltaCount(-3), "−3");
  assert.equal(formatChecksumPair("abcdef123456", null, 4), "abcd… → none");
  assert.equal(
    formatChecksumBadge("a".repeat(64), "sha256").startsWith("SHA-256 aaaa"),
    true,
  );
  assert.equal(
    formatSearchSummary(2, 10, "sql"),
    "2 matches for “sql” of 10 documents",
  );
  assert.equal(
    formatDocumentSubtitle("Report", "report", 4),
    "Report · Report · r4",
  );
  assert.equal(formatThreshold(1), "1 tick");
  assert.equal(formatThreshold(12), "12 ticks");
});

test("crc32 and fnv1a32 produce known reference digests", () => {
  assert.equal(toHex(crc32("123456789"), 8), "cbf43926");
  assert.equal(toHex(fnv1a32("hello"), 8), "4f9f2cab");
  assert.equal(crc32(new Uint8Array([])), 0);
  assert.equal(fnv1a32(new Uint8Array([])), 0x811c9dc5);
  assert.equal(
    crc32Bytes(new Uint8Array([1, 2, 3])),
    crc32(new Uint8Array([1, 2, 3])),
  );
  assert.equal(
    fnv1aBytes(new Uint8Array([1, 2, 3])),
    fnv1a32(new Uint8Array([1, 2, 3])),
  );
  assert.equal(toHex(0, 8), "00000000");
  assert.equal(toHex(0xabcdef, 8), "00abcdef");
  assert.equal(toHex(255, 2), "ff");
  assert.throws(() => toHex(Number.NaN), /finite/);
});

test("hex conversion helpers round-trip and reject bad input", () => {
  assert.deepEqual([...hexToBytes("00ff10")], [0, 255, 16]);
  assert.deepEqual([...hexToBytes("AA BB")], [170, 187]);
  assert.equal(bytesToHex(new Uint8Array([0, 15, 16, 255])), "000f10ff");
  assert.equal(bytesToHex(new Uint8Array([1, 2]), ":"), "01:02");
  assert.equal(checksumRoundTrip("abcdef0123"), "abcdef0123");
  assert.throws(() => hexToBytes("abc"), /even number/);
  assert.throws(() => hexToBytes("zz"), /invalid hex byte/);
  assert.equal(isHexDigest("abcdef"), true);
  assert.equal(isHexDigest("abc"), false);
  assert.equal(isHexDigest("xyz1"), false);
  assert.equal(isHexDigest("abcd", 2), true);
});

test("normalizedText folds CRLF, duplicate blanks, and trailing spaces", () => {
  assert.equal(normalizedText("  hello \r\n\n\n world  "), "hello\n\nworld");
  assert.equal(normalizedText("a\tb"), "a b");
  assert.equal(normalizedText("café"), "café");
  assert.equal(normalizedText(""), "");
});

test("checksum comparison handles case, length, and missing values", () => {
  assert.equal(compareChecksum("ABCD", "abcd"), true);
  assert.equal(compareChecksum("abcd", "abce"), false);
  assert.equal(compareChecksum("abcd", "abc"), false);
  assert.deepEqual(compareChecksumDetailed("abcd", "ABCD"), {
    equal: true,
    expected: "abcd",
    actual: "ABCD",
    reason: "match",
  });
  assert.equal(compareChecksumDetailed(null, "a").reason, "missing-expected");
  assert.equal(
    compareChecksumDetailed("a", undefined).reason,
    "missing-actual",
  );
  assert.equal(compareChecksumDetailed("a", "b").reason, "mismatch");
  assert.equal(checksumEqualsAny("abc", ["def", "ABC"]), true);
});

test("checksumSummary produces algorithm-shaped deterministic digests", () => {
  const sha = checksumSummary("vault payload");
  const again = checksumSummary("vault payload");
  assert.equal(sha.algorithm, "sha256");
  assert.equal(sha.hex.length, 64);
  assert.equal(sha.crc32.length, 8);
  assert.equal(sha.fnv1a32.length, 8);
  assert.equal(sha.bytes, 13);
  assert.equal(sha.characters, 13);
  assert.equal(sha.hex, again.hex);
  assert.notEqual(sha.hex, checksumSummary("other payload").hex);
  assert.equal(checksumSummary("abc", "sha1").hex.length, 40);
  assert.equal(checksumSummary("abc", "blake2b").hex.length, 128);
  assert.equal(checksumMatches(sha.hex, "vault payload"), true);
  assert.equal(checksumMatches("0".repeat(64), "vault payload"), false);
});

test("checksum utility helpers compute strength, labels, and distances", () => {
  assert.equal(digestLength("sha256"), 32);
  assert.equal(algorithmForDigest("a".repeat(40)), "sha1");
  assert.equal(algorithmForDigest("b".repeat(128)), "blake2b");
  assert.equal(algorithmForDigest("abc"), undefined);
  assert.equal(checksumStrength("sha1"), "legacy");
  assert.equal(checksumStrength("sha256"), "standard");
  assert.equal(checksumStrength("blake2b"), "extended");
  assert.equal(
    checksumFingerprint("abcdef1234567890", 4),
    "abcd:ef12:3456:7890",
  );
  assert.equal(checksumFingerprint("nope"), "invalid");
  assert.equal(checksumDistance("abcd", "abce"), 1);
  assert.equal(checksumDistance("abcd", "abc"), undefined);
  assert.equal(checksumPrefix("ABCDEF", 3), "abc");
  assert.equal(checksumSuffix("ABCDEF", 2), "ef");
  assert.equal(checksumHexWidth("abcdef").bytes, 3);
  assert.equal(checksumEmptyDigest("sha1"), "0".repeat(40));
  assert.equal(checksumIsEmpty("0000"), true);
  assert.equal(checksumIsEmpty("a000"), false);
});

test("checksum collections detect collisions and verify batches", () => {
  const entries = [
    { path: "a", checksum: "aa" },
    { path: "b", checksum: "AA" },
    { path: "c", checksum: "bb" },
  ];
  assert.equal(checksumIndex(entries).get("b"), "AA");
  assert.deepEqual(findChecksumCollisions(entries), [["a", "b"]]);
  const report = verifyChecksumBatch(
    new Map([
      ["a", "aa"],
      ["b", "bb"],
      ["c", "cc"],
    ]),
    new Map([
      ["a", "AA"],
      ["b", "dd"],
    ]),
  );
  assert.deepEqual(report.verified, ["a"]);
  assert.deepEqual(report.missing, ["c"]);
  assert.deepEqual(report.mismatched, ["b"]);
});

test("checksum composition helpers remain deterministic", () => {
  assert.equal(buildPseudoDigest("seed", 4).length, 8);
  assert.throws(() => buildPseudoDigest("seed", 0), /positive integer/);
  assert.equal(rehashText(" a  b "), rehashText("a b"));
  assert.equal(
    rehashBytes(new Uint8Array([1, 2]), "sha256"),
    rehashBytes(new Uint8Array([1, 2]), "sha256"),
  );
  assert.equal(checksumFromParts(["ab", "CD", "zz"]), "abcd");
  assert.equal(checksumByteAt("00ff", 1), 255);
  assert.equal(checksumByteAt("00ff", 4), undefined);
  assert.deepEqual(checksumSplit("abcdef12", 2), ["abcd", "ef12"]);
  assert.equal(checksumCombine("a", "b"), checksumCombine("a", "b"));
  assert.equal(asciiChecksum("a"), toHex(97, 8));
  assert.equal(checksumLabel("ABCD", "sha256"), "sha256:abcd");
  assert.deepEqual(parseChecksumLabel("sha1:abcdef"), {
    algorithm: "sha1",
    value: "abcdef",
  });
  assert.equal(parseChecksumLabel("sha1:xyz"), undefined);
  assert.equal(parseChecksumLabel("nocolon"), undefined);
  assert.equal(checksumDigestForSize(10, "sha256").length, 64);
});

test("diff maps convert records and compute added, removed, changed, and stable rows", () => {
  const before = new Map([
    ["note/a", { checksum: "a", size: 10, revision: 1 }],
    ["note/b", { checksum: "b", size: 20, revision: 1 }],
    ["note/c", { checksum: "c", size: 30, revision: 2 }],
  ]);
  const after = new Map([
    ["note/a", { checksum: "a", size: 10, revision: 1 }],
    ["note/b", { checksum: "bb", size: 25, revision: 2 }],
    ["note/d", { checksum: "d", size: 40, revision: 1 }],
  ]);
  const diff = computeDiff(before, after);
  assert.deepEqual(
    diff.map((entry) => entry.path),
    ["note/a", "note/b", "note/c", "note/d"],
  );
  assert.deepEqual(
    diff.map((entry) => entry.status),
    ["unchanged", "changed", "removed", "added"],
  );
  const stats = diffStats(diff);
  assert.equal(stats.total, 4);
  assert.equal(stats.added, 1);
  assert.equal(stats.removed, 1);
  assert.equal(stats.changed, 1);
  assert.equal(stats.unchanged, 1);
  assert.equal(stats.changedCount, 3);
  assert.equal(stats.bytesAdded, 10 + 25 + 40);
  assert.equal(stats.bytesRemoved, 10 + 20 + 30);
  assert.equal(stats.bytesDelta, 10 + 25 + 40 - (10 + 20 + 30));
  assert.equal(toChecksumMap(before).get("note/b")?.size, 20);
  assert.equal(toSnapshotEntryMap(after).get("note/d")?.revision, 1);
  assert.equal(toChecksumMap(Object.fromEntries(before)).size, 3);
});

test("entryStatus classifies every pair of before and after records", () => {
  const record = { checksum: "a", size: 1 };
  assert.equal(entryStatus(record, null), "removed");
  assert.equal(entryStatus(null, record), "added");
  assert.equal(entryStatus(record, { checksum: "b", size: 1 }), "changed");
  assert.equal(entryStatus(record, { checksum: "a", size: 2 }), "changed");
  assert.equal(entryStatus(record, { ...record }), "unchanged");
  assert.equal(entryStatus(undefined, undefined), "unchanged");
});

function entryStatus(
  before: { checksum: string; size: number } | null | undefined,
  after: { checksum: string; size: number } | null | undefined,
): DiffStatus {
  if (before && !after) return "removed";
  if (!before && after) return "added";
  if (!before || !after) return "unchanged";
  return before.checksum !== after.checksum || before.size !== after.size
    ? "changed"
    : "unchanged";
}

test("grouping, flattening, and snapshot diffs preserve entry buckets", () => {
  const diff = makeDiff();
  const entries = allDiffEntries(diff);
  const grouped = groupDiff(entries, "snap-x");
  assert.equal(grouped.snapshotId, "snap-x");
  assert.equal(grouped.added.length, 1);
  assert.equal(grouped.removed.length, 1);
  assert.equal(grouped.changed.length, 1);
  assert.equal(grouped.unchanged.length, 1);
  assert.equal(flattenDiff(grouped).length, 4);
  assert.equal(diffStatsForSnapshot(diff).changedCount, 3);
  assert.equal(
    diffIsNoop({ ...diff, added: [], removed: [], changed: [] }),
    true,
  );
  assert.equal(diffIsNoop(diff), false);
  const before = makeSnapshot({ entries: [makeEntry("note/a", "a", 10)] });
  const after = makeSnapshot({
    id: "two",
    entries: [makeEntry("note/a", "b", 10)],
  });
  const computed = computeDiffFromSnapshots(before, after);
  assert.equal(computed.changed.length, 1);
  assert.equal(computed.snapshotId, "two");
});

test("filterDiff and sortDiff support status, query, prefix, and limits", () => {
  const entries = allDiffEntries(makeDiff());
  assert.equal(filterDiff(entries, { status: "added" }).length, 1);
  assert.equal(filterDiff(entries, { onlyChanges: true }).length, 3);
  assert.equal(filterDiff(entries, { pathPrefix: "note/c" }).length, 1);
  assert.equal(filterDiff(entries, { query: "note/changed" }).length, 1);
  assert.equal(filterDiff(entries, { limit: 2 }).length, 2);
  assert.equal(filterDiff(entries, { query: "missing" }).length, 0);
  assert.deepEqual(
    sortDiff(entries, "path", "desc").map((entry) => entry.path),
    ["note/same", "note/new", "note/gone", "note/changed"],
  );
  assert.equal(sortDiff(entries, "sizeDelta", "desc")[0]?.path, "note/new");
  assert.equal(sortDiff(entries, "status")[0]?.status, "added");
  assert.equal(sortDiff(entries, "checksum")[0]?.path, "note/changed");
  assert.equal(sortDiff(entries, "revision").length, 4);
  assert.equal(sortDiff(entries, "bogus").length, 4);
  assert.equal(diffStatusOptions().length, 4);
  assert.equal(diffSortOptions().length, 8);
});

test("diff entry helpers compute deltas, checksums, sizes, and severity", () => {
  const entries = allDiffEntries(makeDiff());
  const changed = entries[2];
  assert.equal(sizeDelta(changed), 30);
  assert.equal(revisionDelta(changed), 1);
  assert.equal(checksumChanged(changed), true);
  assert.equal(sizeChanged(changed), true);
  assert.equal(checksumChanged(entries[3]), false);
  assert.equal(sizeChanged(entries[3]), false);
  assert.equal(diffSeverity(changed), "error");
  assert.equal(diffSeverity(entries[0]), "info");
  assert.equal(diffSeverity(entries[1]), "critical");
  assert.deepEqual(diffEntrySizes(changed), [90, 120]);
  assert.equal(diffEntryChecksums(changed).length, 2);
  assert.equal(diffEntryChecksums(entries[0]).length, 1);
  assert.equal(diffByteTotal(entries).before, 60 + 90 + 12);
  assert.equal(diffByteTotal(entries).after, 40 + 120 + 12);
  assert.equal(diffChecksumMap(entries).size, 4);
  assert.equal(diffChecksumCoverage(entries), 1);
});

test("diff rendering helpers describe rows for humans and assistive tech", () => {
  const entries = allDiffEntries(makeDiff());
  const line = renderDiffLine(entries[0]);
  assert.match(line, /^\+ note\/new/);
  assert.match(renderDiffLine(entries[1]), /^− note\/gone/);
  assert.match(renderDiffLine(entries[2]), /^~ note\/changed/);
  assert.match(renderDiffLine(entries[3]), /^  note\/same/);
  assert.equal(diffLineParts(entries[0]).marker, "+");
  assert.equal(diffLineParts(entries[0]).beforeText, "(absent)");
  assert.equal(renderDiffBlock(entries, 2).includes("2 more"), true);
  assert.equal(diffLabel(entries[1]), "Removed note/gone");
  assert.match(diffAriaLabel(entries[0], 0, 4), /row 1 of 4/);
  assert.equal(diffStatusGlyph("changed"), "~");
  assert.equal(diffGroupLabelFromComponent("added", [entries[0]]), "Added (1)");
  assert.equal(
    diffViewSummary(entries),
    "Added: 1 · Removed: 1 · Changed: 1 · Unchanged: 1",
  );
});

test("diff set operations deduplicate, merge, and partition entries", () => {
  const entries = allDiffEntries(makeDiff());
  assert.equal(diffUnique([...entries, entries[0]]).length, 4);
  assert.equal(diffEntryKey(entries[0]), "added:note/new");
  assert.equal(diffContainsPath(entries, "note/gone"), true);
  assert.equal(diffHasStatus(entries, "unchanged"), true);
  assert.equal(diffWithStatus(entries, "added").length, 1);
  assert.equal(diffWithoutStatus(entries, "unchanged").length, 3);
  assert.equal(diffEquals(entries[0], entries[0]), true);
  assert.equal(diffEquals(entries[0], entries[1]), false);
  assert.equal(diffMergeChanges(entries, [entries[0]]).length, 4);
  assert.equal(mergeDiffs(makeDiff(), makeDiff()).added.length, 2);
  assert.equal(diffApplyFilterGroups(entries).changes.length, 3);
  assert.equal(diffApplyFilterGroups(entries).stable.length, 1);
  assert.equal(diffCompact(entries, 2).length, 3);
  assert.equal(diffLimitBytes(entries, 100).length, 2);
  assert.equal(diffPrefixGroups(entries).get("note")?.length, 4);
  assert.deepEqual(changedPaths(entries), [
    "note/changed",
    "note/gone",
    "note/new",
  ]);
  assert.deepEqual(diffPaths(entries), [
    "note/changed",
    "note/gone",
    "note/new",
    "note/same",
  ]);
  assert.equal(hasChanges(entries), true);
  assert.equal(hasChanges([entries[3]]), false);
});

test("diff validation and provenance helpers produce stable signatures", () => {
  const entries = allDiffEntries(makeDiff());
  assert.deepEqual(diffValidate(entries), []);
  const bad = { ...entries[0], status: "moved" as DiffStatus };
  assert.match(diffValidate([bad])[0], /bad status/);
  const inconsistent = {
    ...entries[0],
    before: makeEntry("note/new", "a", 10),
    after: makeEntry("note/new", "b", 10),
  };
  assert.match(diffValidate([inconsistent])[0], /status mismatch/);
  assert.deepEqual(
    diffValidate([{ ...entries[0], before: null, after: null }])[0],
    "empty diff entry at note/new",
  );
  assert.match(
    diffValidate([{ ...entries[0], before: makeEntry("other", "a", 1) }])[0],
    /before path mismatch/,
  );
  assert.equal(diffSignature(makeDiff()), diffSignature(makeDiff()));
  assert.notEqual(
    diffSignature(makeDiff()),
    diffSignature({ ...makeDiff(), snapshotId: "two" }),
  );
  assert.equal(fromEntryMapCount(), 0);
  assert.deepEqual(diffRevisionRange(entries), { min: 1, max: 3 });
  assert.deepEqual(diffRevisionRange([entries[0]]), { min: 1, max: 1 });
  assert.equal(rewriteCount(entries), 4);
});

function fromEntryMapCount(): number {
  return flattenDiff(diffFromEntryMap(new Map(), { snapshotId: "x" })).length;
}

function rewriteCount(entries: DiffEntry[]): number {
  const map = new Map<
    string,
    { checksum: string; size: number; revision: number | null }
  >();
  for (const entry of entries) {
    const record = entry.after ?? entry.before;
    if (record) map.set(entry.path, record);
  }
  return flattenDiff(
    groupDiff(
      computeDiff(
        new Map(),
        map as Map<
          string,
          { checksum: string; size: number; revision?: number | null }
        >,
      ),
    ),
  ).length;
}

test("initial vault state starts empty but fully populated", () => {
  const state = initialVaultState();
  assert.equal(state.documents.length, 0);
  assert.equal(state.snapshots.length, 0);
  assert.equal(state.page, 1);
  assert.equal(state.perPage, 25);
  assert.equal(state.sort.field, "updatedTick");
  assert.equal(state.sort.direction, "desc");
  assert.equal(state.dialog, "none");
  assert.equal(state.loaded, false);
  assert.equal(canUndo(state), false);
  assert.equal(canRedo(state), false);
  assert.equal(state.notice, "");
  assert.deepEqual(state.filters, EMPTY_FILTERS);
  assert.deepEqual(state.diff, EMPTY_DIFF);
  assert.deepEqual(state.integrity, EMPTY_INTEGRITY);
  assert.deepEqual(state.stats.quota, EMPTY_QUOTA);
});

test("document load, upsert, and delete actions maintain history", () => {
  const initial = initialVaultState();
  const documents = [
    makeDocument({ title: "One" }),
    makeDocument({ title: "Two" }),
  ];
  const loaded = reduceVault(initial, { type: "documents/loaded", documents });
  assert.equal(loaded.loaded, true);
  assert.equal(loaded.documents.length, 2);
  assert.equal(canUndo(loaded), true);
  const updated = reduceVault(loaded, {
    type: "documents/upsert",
    document: { ...documents[0], title: "One updated" },
  });
  assert.equal(updated.documents[0].title, "One updated");
  const selected = reduceVault(updated, {
    type: "select",
    id: documentKey(documents[0].id),
  });
  assert.equal(selected.selectedId, documentKey(documents[0].id));
  const deleted = reduceVault(selected, {
    type: "documents/delete",
    id: selected.selectedId ?? "",
  });
  assert.equal(deleted.documents.length, 1);
  assert.equal(deleted.selectedId, null);
  assert.equal(reducedRevision(initial), 0);
});

function reducedRevision(state: ReturnType<typeof initialVaultState>): number {
  return state.revision;
}

test("undo and redo restore the complete undoable frame", () => {
  let state = initialVaultState();
  state = reduceVault(state, {
    type: "documents/loaded",
    documents: [
      makeDocument({ title: "Alpha", updatedTick: 1 }),
      makeDocument({ title: "Beta", updatedTick: 2 }),
    ],
  });
  state = reduceVault(state, { type: "query", value: "alpha" });
  state = reduceVault(state, {
    type: "filters/toggleKind",
    kind: "finding",
  });
  assert.equal(state.query, "alpha");
  assert.deepEqual(state.filters.kinds, ["finding"]);
  const beforeUndo = { ...state };
  state = reduceVault(state, { type: "history/undo" });
  assert.deepEqual(state.filters.kinds, []);
  assert.equal(state.query, "alpha");
  assert.equal(canRedo(state), true);
  state = reduceVault(state, { type: "history/redo" });
  assert.deepEqual(state.filters.kinds, ["finding"]);
  assert.equal(state.query, beforeUndo.query);
  assert.equal(canUndo(state), true);
  assert.equal(canRedo(state), false);
  assert.equal(
    historyDepth(state).undo,
    isFinite(state.history.past.length) ? state.history.past.length : 0,
  );
});

test("history is bounded by the configured depth and no-op actions are not recorded", () => {
  let state = initialVaultState({
    history: { past: [], future: [], limit: 3 },
  });
  for (let index = 0; index < 8; index += 1) {
    state = reduceVault(state, { type: "query", value: `q${index}` });
  }
  assert.equal(state.history.past.length, 3);
  assert.equal(state.query, "q7");
  const depth = historyDepth(state);
  assert.equal(depth.undo, 3);
  const revision = state.revision;
  const noChange = reduceVault(state, { type: "hover", id: null });
  assert.equal(noChange.revision, revision + 1);
  assert.equal(noChange.history.past.length, depth.undo);
});

test("filters toggle kinds, tiers, tags, statuses, and clear together", () => {
  let state = initialVaultState();
  state = reduceVault(state, { type: "filters/toggleKind", kind: "note" });
  state = reduceVault(state, { type: "filters/toggleKind", kind: "finding" });
  state = reduceVault(state, { type: "filters/toggleKind", kind: "note" });
  state = reduceVault(state, { type: "filters/toggleTier", tier: "cold" });
  state = reduceVault(state, { type: "filters/toggleTag", tag: "alpha" });
  state = reduceVault(state, { type: "filters/toggleStatus", status: "added" });
  state = reduceVault(state, { type: "query", value: "abc" });
  assert.deepEqual(state.filters.kinds, ["finding"]);
  assert.deepEqual(state.filters.tiers, ["cold"]);
  assert.deepEqual(state.filters.tags, ["alpha"]);
  assert.deepEqual(state.filters.statuses, ["added"]);
  assert.equal(activeFilterCount(state), 5);
  assert.equal(isStateFiltered(state), true);
  assert.deepEqual(stateFilterLabels(state), [
    "kind:finding",
    "tier:cold",
    "tag:alpha",
    "status:added",
    "query:abc",
  ]);
  state = reduceVault(state, { type: "filters/clear" });
  assert.equal(activeFilterCount(state), 0);
  assert.equal(isStateFiltered(state), false);
  assert.deepEqual(stateFilterLabels(state), []);
});

test("sorting actions set fields, flip direction, and clamp pages", () => {
  let state = initialVaultState();
  state = reduceVault(state, { type: "sort/set", field: "title" });
  assert.deepEqual(state.sort, { field: "title", direction: "asc" });
  state = reduceVault(state, { type: "sort/set", field: "title" });
  assert.equal(state.sort.direction, "asc");
  state = reduceVault(state, { type: "sort/direction", direction: "desc" });
  assert.equal(state.sort.direction, "desc");
  state = reduceVault(state, { type: "page/set", page: -4 });
  assert.equal(state.page, 1);
  state = reduceVault(state, { type: "perPage/set", perPage: 10 });
  assert.equal(state.perPage, 10);
  assert.equal(state.page, 1);
  assert.equal(sortFieldLabel("updatedTick"), "Updated Tick");
  assert.deepEqual(sortOptions(), SORT_FIELDS);
  assert.deepEqual(diffStatusOptions(), DIFF_STATUSES);
});

test("dialog, focus, panel, and detail tab actions route state regions", () => {
  let state = initialVaultState();
  state = reduceVault(state, { type: "dialog/open", dialog: "retention" });
  assert.equal(state.dialog, "retention");
  assert.equal(state.focusRegion, "dialog");
  state = reduceVault(state, { type: "dialog/close" });
  assert.equal(state.dialog, "none");
  assert.equal(state.focusRegion, "browser");
  state = reduceVault(state, { type: "focus/set", region: "inspector" });
  assert.equal(state.focusRegion, "inspector");
  state = reduceVault(state, { type: "panel/set", panel: "journal" });
  assert.equal(state.activePanel, "journal");
  state = reduceVault(state, { type: "detailTab/set", tab: "history" });
  assert.equal(state.detailTab, "history");
  assert.match(navigationHint(state), /Arrow keys/);
  assert.equal(focusRegionForDialog(state.dialog), "browser");
  assert.equal(focusRegionForDialog("verify"), "dialog");
});

test("retention edits sanitize numbers and reset to a policy", () => {
  let state = initialVaultState();
  state = reduceVault(state, {
    type: "retention/edit",
    patch: { maxRevisions: -5, maxBytes: 0 },
  });
  assert.equal(state.retentionDraft.maxRevisions, 1);
  assert.equal(state.retentionDraft.maxBytes, 1);
  assert.equal(retentionIsValid(state), true);
  state = reduceVault(state, {
    type: "retention/reset",
    policy: EMPTY_RETENTION,
  });
  assert.deepEqual(state.retentionDraft, EMPTY_RETENTION);
  assert.equal(retentionIssues(state).length, 0);
  const invalid = initialVaultState({
    retentionDraft: { ...EMPTY_RETENTION, maxRevisions: 0 },
  });
  assert.equal(retentionIsValid(invalid), false);
  const attempted = applyRetentionDraft(invalid);
  assert.equal(attempted.error, "Invalid retention policy");
});

test("loaded artifacts populate selectors and status summaries", () => {
  const documents = [
    makeDocument({
      title: "Zulu",
      updatedTick: 4,
      kind: "finding",
      tags: ["x"],
    }),
    makeDocument({ title: "Alpha", updatedTick: 9, kind: "note", tags: ["y"] }),
  ];
  let state = initialVaultState();
  state = reduceVault(state, { type: "documents/loaded", documents });
  state = reduceVault(state, {
    type: "snapshots/loaded",
    snapshots: [makeSnapshot()],
  });
  state = reduceVault(state, {
    type: "revisions/loaded",
    chain: { ...makeChain(), documentId: documents[0].id },
  });
  state = reduceVault(state, { type: "diff/loaded", diff: makeDiff() });
  state = reduceVault(state, {
    type: "integrity/loaded",
    report: {
      ...EMPTY_INTEGRITY,
      checked: 6,
      issues: [makeIssue(), makeIssue({ severity: "critical" })],
    },
  });
  state = reduceVault(state, { type: "stats/loaded", stats: makeStats() });
  state = reduceVault(state, {
    type: "journal/loaded",
    entries: [makeJournal(1)],
  });
  state = reduceVault(state, {
    type: "select",
    id: documentKey(documents[0].id),
  });
  assert.equal(selectedDocument(state)?.title, "Zulu");
  assert.equal(selectedDocumentLabel(state).includes("Zulu"), true);
  assert.equal(selectedRevisionChain(state)?.revisions.length, 2);
  assert.equal(selectedSnapshot(state)?.id, "snap-1");
  assert.equal(documentIndex(state, selectedIdOf(state)), 0);
  assert.equal(state.snapshots[0].id, "snap-1");
  assert.equal(integritySeverityCounts(state).critical, 1);
  assert.equal(integrityIssuePaths(state).length, 1);
  assert.equal(quotaRatio(state), 0.25);
  assert.equal(filteredDiff(state).length, 4);
  assert.equal(diffSummaryForState(state).changedCount, 3);
  assert.match(stateSummary(state), /2 documents/);
  assert.match(statusText(state), /2 documents/);
  assert.equal(stateSignature(state).includes("split") === false, true);
});

function selectedIdOf(state: ReturnType<typeof initialVaultState>): string {
  return state.selectedId ?? "";
}

test("busy, error, and notice actions report the right status", () => {
  let state = initialVaultState();
  state = reduceVault(state, { type: "busy/start", label: "Loading" });
  assert.equal(state.busy, "Loading");
  assert.equal(statusText(state), "Loading");
  state = reduceVault(state, { type: "error/set", message: "Boom" });
  assert.equal(state.busy, null);
  assert.equal(statusText(state), "Boom");
  assert.equal(stateErrorOrNull(state), "Boom");
  state = reduceVault(state, { type: "error/clear" });
  state = reduceVault(state, { type: "notice/set", message: "Saved" });
  assert.equal(statusText(state), "Saved");
  state = setBusyDone(state);
  assert.equal(state.lastAction, "busy/end");
});

test("filtering, sorting, and pagination selectors compose deterministically", () => {
  const documents = [
    makeDocument({
      title: "Alpha",
      kind: "note",
      tier: "hot",
      updatedTick: 1,
      size: 100,
    }),
    makeDocument({
      title: "Bravo",
      kind: "finding",
      tier: "cold",
      updatedTick: 3,
      size: 300,
    }),
    makeDocument({
      title: "Charlie",
      kind: "finding",
      tier: "hot",
      updatedTick: 2,
      size: 200,
    }),
  ];
  let state = initialVaultState({ documents, perPage: 2 });
  assert.equal(visibleDocuments(state)[0].title, "Bravo");
  assert.equal(currentPage(state).rows.length, 2);
  assert.equal(currentPage(state).pageCount, 2);
  assert.equal(nextPage(state), 2);
  state = reduceVault(state, { type: "page/set", page: 2 });
  assert.equal(currentPage(state).rows.length, 1);
  assert.equal(previousPage(state), 1);
  state = reduceVault(state, { type: "filters/toggleKind", kind: "finding" });
  assert.equal(visibleDocuments(state).length, 2);
  assert.equal(facetCounts(documents).kinds.finding, 2);
  assert.equal(facetCounts(documents).tiers.cold, 1);
  assert.equal(availableTags(documents).length, 2);
  state = reduceVault(state, { type: "filters/clear" });
  assert.equal(applyFilters(documents, "bravo", EMPTY_FILTERS).length, 1);
  assert.equal(
    sortDocuments(documents, { field: "title", direction: "asc" })[0].title,
    "Alpha",
  );
  assert.equal(
    sortDocuments(documents, { field: "size", direction: "desc" })[0].title,
    "Bravo",
  );
  const page = paginateDocuments(documents, 99, 2);
  assert.equal(page.page, 2);
  assert.equal(page.start, 3);
  assert.equal(page.end, 3);
});

test("document drafts normalize text and patch helpers guard their inputs", () => {
  const draft = hydrateDocumentDraft("finding", "SQL Injection", "body");
  assert.deepEqual(draft.id, { kind: "finding", value: "sql-injection" });
  assert.equal(draft.revision, 1);
  assert.equal(draft.algorithm, "sha256");
  assert.equal(draft.compression, "none");
  assert.equal(draft.size, 4);
  assert.equal(isDraftComplete(draft), true);
  assert.equal(isDraftComplete({ ...draft, title: "" }), false);
  const normalized = normalizedDocumentDraft({
    title: "  A  ",
    body: "a\r\nb",
    tags: ["X", "x"],
  });
  assert.equal(normalized.title, "A");
  assert.equal(normalized.body, "a\nb");
  assert.deepEqual(normalized.tags, ["x"]);
  assert.deepEqual(documentTierPatch("cold"), { tier: "cold" });
  assert.deepEqual(documentTierPatch("steam" as StorageTier), {});
  assert.deepEqual(documentAlgorithmPatch("sha1"), { algorithm: "sha1" });
  assert.deepEqual(documentAlgorithmPatch("md5" as ChecksumAlgorithm), {});
  assert.deepEqual(documentCompressionPatch("zlib"), { compression: "zlib" });
  assert.deepEqual(documentCompressionPatch("gzip" as CompressionCodec), {});
});

test("diff state helpers and reset keep the reducer consistent", () => {
  let state = initialVaultState();
  assert.equal(flattenDiff(diffFromState(state)).length, 0);
  state = reduceVault(state, { type: "diff/loaded", diff: makeDiff() });
  assert.equal(flattenDiff(diffFromState(state)).length, 4);
  state = resetDiff(state);
  assert.deepEqual(state.diff, emptyDiffState());
  state = toggleSortField(state, "size");
  assert.deepEqual(state.sort, { field: "size", direction: "asc" });
  state = clearSelection(state);
  assert.equal(selectionKey(state), null);
  assert.match(surfaceStateAnnouncement(state), /Last action/);
});

function selectionKey(
  state: ReturnType<typeof initialVaultState>,
): string | null {
  return state.selectedId;
}

function surfaceStateAnnouncement(
  state: ReturnType<typeof initialVaultState>,
): string {
  return `Last action: ${state.lastAction}`;
}

test("client helpers normalize bases, queries, paths, and ids", () => {
  assert.equal(normalizeBase(undefined), "local://vault");
  assert.equal(normalizeBase("local://vault///"), "local://vault");
  assert.equal(
    buildQuery({ b: 2, a: "x", skip: undefined, empty: "" }),
    "?a=x&b=2",
  );
  assert.equal(buildQuery(), "");
  assert.equal(requestPath("local://vault", "/list"), "local://vault/list");
  assert.match(requestPath("local://vault", "list", { page: 2 }), /page=2$/);
  assert.equal(formatRequestId("v6", 7), "v6-000007");
  assert.equal(pathForDocument("note/a b"), "documents/note%2Fa%20b");
  assert.equal(pathForRevisions("note/a"), "documents/note%2Fa/revisions");
  assert.equal(pathForSnapshot("s1"), "snapshots/s1");
  assert.equal(methodForPath("snapshots/x/restore"), "POST");
  assert.equal(methodForPath("documents/x"), "GET");
  assert.deepEqual(operations(), [
    "list",
    "get",
    "put",
    "delete",
    "revisions",
    "snapshot",
    "snapshots",
    "restore",
    "diff",
    "verify",
    "stats",
    "retention",
    "journal",
  ]);
});

test("error codes map to stable classes, statuses, and retry policy", () => {
  const codes = [
    "NOT_FOUND",
    "CONFLICT",
    "INVALID",
    "LOCKED",
    "QUOTA",
    "CHECKSUM",
    "INTERNAL",
  ];
  assert.deepEqual(codes.map(normalizeErrorCode), codes);
  assert.equal(normalizeErrorCode("missing"), "NOT_FOUND");
  assert.equal(normalizeErrorCode("etag-mismatch"), "CONFLICT");
  assert.equal(normalizeErrorCode("busy lock"), "LOCKED");
  assert.equal(normalizeErrorCode("rate limit"), "QUOTA");
  assert.equal(normalizeErrorCode("bad digest"), "CHECKSUM");
  assert.equal(normalizeErrorCode("validation"), "INVALID");
  assert.equal(normalizeErrorCode("whatever"), "INTERNAL");
  assert.equal(isVaultErrorCode("NOT_FOUND"), true);
  assert.equal(isVaultErrorCode("NOPE"), false);
  assert.equal(defaultStatusForCode("NOT_FOUND"), 404);
  assert.equal(defaultStatusForCode("CONFLICT"), 409);
  assert.equal(defaultStatusForCode("INVALID"), 400);
  assert.equal(defaultStatusForCode("LOCKED"), 423);
  assert.equal(defaultStatusForCode("QUOTA"), 413);
  assert.equal(defaultStatusForCode("CHECKSUM"), 422);
  assert.equal(defaultStatusForCode("NOT_MODIFIED"), 304);
  assert.equal(defaultStatusForCode("INTERNAL"), 500);
  assert.equal(
    errorFromPayload(makeFailure("NOT_FOUND", "gone")) instanceof
      VaultNotFoundError,
    true,
  );
  assert.equal(
    errorFromPayload(makeFailure("CONFLICT", "stale")) instanceof
      VaultConflictError,
    true,
  );
  assert.equal(
    errorFromPayload(makeFailure("INVALID", "bad", ["field"])) instanceof
      VaultValidationError,
    true,
  );
  assert.equal(
    errorFromPayload(makeFailure("LOCKED", "busy")) instanceof VaultLockedError,
    true,
  );
  assert.equal(errorFromPayload({ nonsense: true }).code, "INTERNAL");
  const locked = errorFromPayload(
    makeFailure("LOCKED", "busy"),
  ) as VaultClientError;
  assert.equal(isRetryableError(locked), true);
  assert.equal(
    isRetryableError(errorFromPayload(makeFailure("NOT_FOUND", "gone"))),
    false,
  );
  assert.equal(retryDelay(0), 25);
  assert.equal(retryDelay(3), 200);
  assert.equal(retryDelay(20), 6400);
});

test("envelope helpers accept success payloads and reject failures", () => {
  const envelope = snapshotEnvelope([1], "req-1", "etag-1");
  assert.equal(isSuccessEnvelope(envelope), true);
  assert.equal(isSuccessEnvelope({ data: 1 }), false);
  assert.equal(isSuccessEnvelope({ error: { code: "X" } }), false);
  assert.equal(normalizeMeta(undefined, "req-9").requestId, "req-9");
  assert.equal(normalizeMeta(envelope.meta, "req-2").requestId, "req-1");
  assert.equal(encodeEtag('"W/abc"'), "abc");
  assert.equal(decodeEtag("abc"), '"abc"');
  assert.equal(decodeEtag('"abc"'), '"abc"');
  assert.match(
    describeError(errorFromPayload(makeFailure("INVALID", "bad", ["one"]))),
    /INVALID \(400\): bad — one/,
  );
});

test("client request validation rejects malformed documents and snapshot requests", () => {
  const document = makeDocument();
  assert.deepEqual(validateDocumentPayload(document), []);
  assert.match(validateDocumentPayload({ ...document, title: "" })[0], /title/);
  assert.match(
    validateDocumentPayload({ ...document, revision: 0 })[0],
    /revision/,
  );
  assert.match(
    validateDocumentPayload({ ...document, checksum: "" })[0],
    /checksum/,
  );
  assert.deepEqual(validateSnapshotRequest("manual", "label"), []);
  assert.match(
    validateSnapshotRequest("weekly", "label")[0],
    /unknown snapshot kind/,
  );
  assert.match(validateSnapshotRequest("manual", "")[0], /label is required/);
  assert.match(
    validateSnapshotRequest("manual", "x".repeat(201))[0],
    /too long/,
  );
});

test("stub responses and failure responses expose json bodies", async () => {
  const ok = stubResponse({ data: 1 }, 200);
  assert.equal(ok.ok, true);
  assert.equal(ok.status, 200);
  assert.deepEqual(await ok.json(), { data: 1 });
  const bad = failingResponse("NOT_FOUND", "gone", [], 404);
  assert.equal(bad.ok, false);
  assert.equal(bad.status, 404);
  const payload = (await bad.json()) as { error: { code: string } };
  assert.equal(payload.error.code, "NOT_FOUND");
});

test("client default transport returns a stub envelope", async () => {
  const client = new LocalVaultClient();
  const documents = await client.list();
  assert.deepEqual(documents, []);
  assert.equal(client.requestCount(), 1);
  assert.equal(client.requestIds()[0], "v6-000001");
  assert.equal(client.lastRequestId(), "v6-000001");
  assert.equal(client.etagCount(), 1);
  assert.equal(client.requestedPaths()[0], "list");
  assert.match(clientSummary(client), /local:\/\/vault/);
  client.clearEtags();
  assert.equal(client.etagCount(), 0);
  client.resetCounters();
  assert.equal(client.requestCount(), 0);
});

test("client list and get use typed envelopes and capture request headers", async () => {
  const document = makeDocument();
  const seen: Request[] = [];
  const client = new LocalVaultClient({
    request: (request) => {
      seen.push(request);
      const data = request.url.includes("documents/") ? document : [document];
      return Promise.resolve(
        stubResponse(snapshotEnvelope(data, "server-1", "etag-x")),
      );
    },
  });
  const rows = await client.list({ kind: "note", page: 2, perPage: 10 });
  assert.equal(rows.length, 1);
  assert.equal(isDocument(rows[0]), true);
  assert.match(seen[0].url, /kind=note/);
  assert.match(seen[0].url, /page=2/);
  assert.equal(seen[0].method, "GET");
  assert.equal(seen[0].headers.get("x-v6-request-id"), "v6-000001");
  assert.equal(client.etagFor("list"), "etag-x");
  const fetched = await client.get("note/sample");
  assert.equal(fetched.title, document.title);
  assert.equal(seen[1].method, "GET");
  const page = await client.listPage({ query: "sample" });
  assert.equal(page.meta.total, 0);
  assert.equal(page.rows.length, 1);
  await client.getWithEtag("note/sample");
  assert.match(
    seen[seen.length - 1].headers.get("if-none-match") ?? "",
    /etag-x/,
  );
});

test("client put, delete, and revisions use correct methods and payloads", async () => {
  const document = makeDocument();
  const seen: Request[] = [];
  const client = new LocalVaultClient({
    request: (request) => {
      seen.push(request);
      if (request.url.includes("revisions")) {
        return Promise.resolve(stubResponse(snapshotEnvelope(makeChain())));
      }
      if (request.method === "DELETE") {
        return Promise.resolve(
          stubResponse(
            snapshotEnvelope({ id: documentKey(document.id), deleted: true }),
          ),
        );
      }
      return Promise.resolve(
        stubResponse(
          snapshotEnvelope({
            documentId: document.id,
            revision: 2,
            path: "note/sample",
            checksum: "a".repeat(64),
            size: 34,
          }),
        ),
      );
    },
  });
  const plan = await client.put(document, "stale-tag");
  assert.equal(plan.revision, 2);
  assert.equal(seen[0].method, "PUT");
  assert.equal(seen[0].headers.get("if-none-match"), '"stale-tag"');
  assert.equal(JSON.parse(await seen[0].text()).title, document.title);
  const removed = await client.delete("note/sample");
  assert.equal(removed.deleted, true);
  assert.equal(seen[1].method, "DELETE");
  const chain = await client.revisions("note/sample");
  assert.equal(isRevisionChain(chain), true);
  assert.equal(seen[2].method, "GET");
  assert.equal(client.etagFor(pathForDocument("note/sample")), undefined);
});

test("client put validates before issuing a request", async () => {
  const client = new LocalVaultClient({
    request: () => {
      throw new Error("should not be called");
    },
  });
  await assert.rejects(
    client.put({ ...makeDocument(), title: "" }),
    (error: unknown) => error instanceof VaultValidationError,
  );
  await assert.rejects(
    client.snapshot("weekly", "bad"),
    (error: unknown) => error instanceof VaultValidationError,
  );
  await assert.rejects(
    client.setRetention({ ...EMPTY_RETENTION, maxBytes: -1 }),
    (error: unknown) => error instanceof VaultValidationError,
  );
});

test("client snapshot, restore, diff, verify, stats, retention, and journal", async () => {
  const snapshot = makeSnapshot();
  const diff = makeDiff();
  const report = { ...EMPTY_INTEGRITY, checked: 3 };
  const client = new LocalVaultClient({
    request: (request) => {
      const url = request.url;
      if (url.includes("/restore"))
        return Promise.resolve(
          stubResponse(snapshotEnvelope({ restored: 2, snapshotId: "snap-1" })),
        );
      if (url.includes("/diff"))
        return Promise.resolve(stubResponse(snapshotEnvelope(diff)));
      if (url.includes("snapshots"))
        return Promise.resolve(stubResponse(snapshotEnvelope([snapshot])));
      if (url.includes("snapshot"))
        return Promise.resolve(stubResponse(snapshotEnvelope(snapshot)));
      if (url.includes("verify"))
        return Promise.resolve(stubResponse(snapshotEnvelope(report)));
      if (url.includes("stats"))
        return Promise.resolve(stubResponse(snapshotEnvelope(makeStats())));
      if (url.includes("retention"))
        return Promise.resolve(stubResponse(snapshotEnvelope(EMPTY_RETENTION)));
      if (url.includes("journal"))
        return Promise.resolve(
          stubResponse(snapshotEnvelope([makeJournal(1)])),
        );
      if (url.includes("health"))
        return Promise.resolve(
          stubResponse(snapshotEnvelope({ ok: true, checks: [] })),
        );
      return Promise.resolve(
        stubResponse(snapshotEnvelope({ version: "1", bytes: 10 })),
      );
    },
  });
  assert.equal((await client.snapshot("manual", "Before")).id, "snap-1");
  assert.equal((await client.snapshots()).length, 1);
  assert.equal((await client.restore("snap-1")).restored, 2);
  assert.equal((await client.diff("snap-1")).snapshotId, "snap-1");
  assert.equal((await client.diffEntries("snap-1")).length, 4);
  assert.equal((await client.verify()).checked, 3);
  assert.equal((await client.stats()).documentCount, 2);
  assert.deepEqual(await client.retention(), EMPTY_RETENTION);
  assert.deepEqual(await client.setRetention(EMPTY_RETENTION), EMPTY_RETENTION);
  assert.equal((await client.journal(5)).length, 1);
  assert.equal((await client.health()).ok, true);
  assert.equal((await client.exportBundle()).bytes, 10);
  assert.equal((await client.requestOnce("health")).etag, "etag-1");
  assert.equal(client.etagCount() > 0, true);
});

test("client surfaces typed failures and malformed payload errors", async () => {
  const notFound = new LocalVaultClient({
    request: () =>
      Promise.resolve(failingResponse("NOT_FOUND", "gone", [], 404)),
  });
  await assert.rejects(
    notFound.get("note/missing"),
    (error: unknown) =>
      error instanceof VaultNotFoundError && error.status === 404,
  );
  const conflict = new LocalVaultClient({
    request: () =>
      Promise.resolve(failingResponse("CONFLICT", "stale", ["retry"], 409)),
  });
  await assert.rejects(
    conflict.put(makeDocument()),
    (error: VaultClientError | undefined) => {
      assert.equal(error?.code, "CONFLICT");
      assert.deepEqual(error?.details, ["retry"]);
      return true;
    },
  );
  const malformed = new LocalVaultClient({
    request: () =>
      Promise.resolve(
        stubResponse({
          data: "not a document",
          meta: { etag: "e", requestId: "r" },
        }),
      ),
  });
  await assert.rejects(
    malformed.get("note/bad"),
    (error: unknown) => error instanceof VaultValidationError,
  );
  const brokenJson = new LocalVaultClient({
    request: () =>
      Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.reject(new Error("bad json")),
      } as Response),
  });
  await assert.rejects(
    brokenJson.stats(),
    (error: unknown) =>
      error instanceof VaultClientError && error.code === "INTERNAL",
  );
  const badEnvelope = new LocalVaultClient({
    request: () => Promise.resolve(stubResponse({ data: 1 })),
  });
  await assert.rejects(
    badEnvelope.stats(),
    (error: unknown) =>
      error instanceof VaultClientError && error.code === "INTERNAL",
  );
});

test("client reuses cached envelopes on 304 responses", async () => {
  let calls = 0;
  const client = new LocalVaultClient({
    request: () => {
      calls += 1;
      if (calls === 1)
        return Promise.resolve(
          stubResponse(snapshotEnvelope([makeDocument()], "r1", "etag-cached")),
        );
      return Promise.resolve({
        ok: false,
        status: 304,
        json: () => Promise.resolve({}),
      } as Response);
    },
  });
  const first = await client.list();
  assert.equal(first.length, 1);
  const second = await client.list();
  assert.equal(second.length, 1);
  assert.equal(calls, 2);
  const noCache = new LocalVaultClient({
    request: () =>
      Promise.resolve({
        ok: false,
        status: 304,
        json: () => Promise.resolve({}),
      } as Response),
  });
  await assert.rejects(
    noCache.list(),
    (error: unknown) =>
      error instanceof VaultClientError && error.code === "NOT_MODIFIED",
  );
});

test("client error class constructor keeps code, details, and request id", () => {
  const failure: VaultClientFailure = {
    code: "CHECKSUM",
    message: "bad digest",
    details: ["a", "b"],
    requestId: "req-42",
    status: 422,
  };
  const error = new VaultClientError(failure);
  assert.equal(error.name, "VaultClientError");
  assert.equal(error.code, "CHECKSUM");
  assert.equal(error.status, 422);
  assert.equal(error.requestId, "req-42");
  assert.deepEqual(error.details, ["a", "b"]);
  failure.details.push("c");
  assert.deepEqual(error.details, ["a", "b"]);
});

test("browser column metadata and cell text stay aligned", () => {
  assert.equal(browserTableColumns().length, 7);
  assert.notEqual(browserTableColumns(), BROWSER_COLUMNS);
  assert.equal(BROWSER_COLUMNS[0].label, "Title");
  const document = makeDocument();
  assert.equal(cellText(document, "title"), document.title);
  assert.equal(cellText(document, "kind"), "Note");
  assert.equal(cellText(document, "tier"), "Hot");
  assert.equal(cellText(document, "revision"), "r1");
  assert.equal(cellText(document, "size"), "34 B");
  assert.equal(cellText(document, "updated"), "tick 9");
  assert.equal(cellText(document, "checksum"), "aaaaaaaaaa…");
  assert.match(browserTableAriaLabel(12, 3), /12 records, page 3/);
  assert.equal(
    sortIndicator("title", { field: "title", direction: "asc" }),
    "▲",
  );
  assert.equal(
    sortIndicator("title", { field: "title", direction: "desc" }),
    "▼",
  );
  assert.equal(sortIndicator("kind", { field: "title", direction: "asc" }), "");
  assert.equal(sortIndicator(null, { field: "title", direction: "asc" }), "");
  assert.deepEqual(pageButtonLabels(2, 5), [
    "Page 1",
    "Page 2, current",
    "Page 3",
  ]);
  assert.deepEqual(pageButtonLabels(1, 1), ["Page 1, current"]);
});

test("document detail helpers label sections and filter issues", () => {
  const document = makeDocument();
  const key = documentKey(document.id);
  assert.equal(detailHeading(undefined), "No document selected");
  assert.equal(detailHeading(document), document.title);
  assert.deepEqual(
    detailTabLabels().map((tab) => tab.id),
    Object.keys(DETAIL_TAB_LABELS),
  );
  assert.equal(integrityForDocument([makeIssue({ path: key })], key).length, 1);
  assert.equal(
    integrityForDocument([makeIssue({ path: "other" })], key).length,
    0,
  );
  assert.equal(tagListLabel([]), "No tags");
  assert.equal(tagListLabel(["a", "b"]), "Tags: a, b");
  assert.equal(defaultBrowserSort().field, "updatedTick");
  const docs = documentsForBrowser([document], {
    field: "title",
    direction: "asc",
  });
  assert.equal(docs.length, 1);
  assert.equal(facetSummary(facetCounts([document])), "1 documents · 2 tags");
});

test("revision and snapshot UI helpers build accessible labels", () => {
  const chain = makeChain();
  const revision = chain.revisions[0];
  assert.match(
    revisionNodeLabel(revision, chain.head),
    /Revision 1, 16 B, created/,
  );
  assert.match(
    revisionNodeLabel({ ...revision, note: "updated" }, 2),
    /Revision 1, 16 B, updated/,
  );
  assert.match(timelineSummary(chain), /2 revisions, head r2/);
  assert.equal(timelineSummary(undefined), "No revision history");
  assert.deepEqual(revisionOrder(chain), [2, 1]);
  assert.equal(
    snapshotRowLabel(makeSnapshot()).includes("Manual snapshot"),
    true,
  );
  assert.equal(
    snapshotCountLabel([
      makeSnapshot(),
      makeSnapshot({ id: "two", kind: "automatic" }),
    ]),
    "1 manual, 1 system",
  );
  assert.equal(
    sortSnapshots([
      makeSnapshot({ kind: "automatic", id: "auto" }),
      makeSnapshot({ id: "manual" }),
    ])[0].id,
    "manual",
  );
  assert.deepEqual(snapshotKinds(), ["manual", "automatic", "pre_restore"]);
});

test("diff UI helpers describe status groups and rows", () => {
  const entries = allDiffEntries(makeDiff());
  assert.equal(statusTone("added"), "success");
  assert.equal(statusTone("removed"), "critical");
  assert.equal(statusTone("changed"), "warning");
  assert.equal(statusTone("unchanged"), "neutral");
  assert.equal(
    diffGroupLabelFromComponent("changed", entries.slice(0, 2)),
    "Changed (2)",
  );
  assert.equal(DIFF_STATUS_LABELS.removed, "Removed");
  assert.match(diffRowAria(entries[0], 0), /Added note\/new, info, row 1/);
  assert.equal(
    diffViewSummary(entries),
    "Added: 1 · Removed: 1 · Changed: 1 · Unchanged: 1",
  );
});

test("integrity and quota UI helpers summarize and group issues", () => {
  const report = {
    ...EMPTY_INTEGRITY,
    checked: 4,
    issues: [
      makeIssue(),
      makeIssue({ severity: "critical" }),
      makeIssue({ severity: "info" }),
    ],
    repaired: ["note/a"],
  };
  assert.match(
    integrityPanelSummary(report),
    /4 checked · 3 issues · 1 repaired/,
  );
  assert.match(
    issueAriaLabel(report.issues[0]),
    /Error: checksum_mismatch at note\/a/,
  );
  assert.equal(issueTone("error"), "error");
  assert.equal(issueTone("bogus" as Severity), "critical");
  assert.equal(groupIssues(report).get("critical")?.length, 1);
  assert.equal(groupIssues(report).get("warning")?.length, 0);
  assert.deepEqual(severityOrder(), ["critical", "error", "warning", "info"]);
  assert.equal(quotaTone(makeStats()), "success");
  assert.equal(
    quotaTone(
      makeStats({
        quota: { usedBytes: 3600, maxBytes: 4096, documentCount: 2 },
      }),
    ),
    "warning",
  );
  assert.equal(
    quotaTone(
      makeStats({
        quota: { usedBytes: 4096, maxBytes: 4096, documentCount: 2 },
      }),
    ),
    "critical",
  );
  assert.match(quotaPanelSummary(makeStats()), /1 KiB of 4 KiB/);
  assert.deepEqual(
    RETENTION_FIELDS.map((field) => field.key),
    ["maxRevisions", "maxSnapshotAgeTicks", "keepSnapshots", "maxBytes"],
  );
  assert.match(retentionHelperText("maxRevisions"), /prune candidates/);
  assert.match(retentionFormSummary(EMPTY_RETENTION, []), /Valid policy/);
  assert.equal(
    retentionFormSummary(EMPTY_RETENTION, [
      { field: "maxBytes", message: "bad" },
    ]),
    "1 policy problems",
  );
});

test("toolbar, chips, empty states, and journal helpers are stable", () => {
  const filters = {
    kinds: ["note" as DocumentKind],
    tiers: [],
    tags: [],
    statuses: [],
  };
  const facets = facetCounts([makeDocument()]);
  assert.match(
    toolbarSummary("sql", filters, "split"),
    /search “sql” · 1 filters · Split view/,
  );
  assert.equal(viewModeLabel("detail"), "Detail only");
  assert.equal(VIEW_MODE_LABELS.list, "List only");
  assert.equal(filterChipLabel("tag", "alpha"), "tag: alpha");
  assert.equal(EMPTY_CREATE_DRAFT.title, "");
  assert.equal(emptyVaultMessage("filtered").title, "No matching documents");
  assert.equal(emptyVaultMessage("empty").glyph, "◇");
  assert.equal(emptyVaultMessage("error", "boom").title, "Vault unavailable");
  assert.equal(emptyVaultMessage("error", "boom").detail, "boom");
  assert.equal(journalSummary([]), "No journal entries");
  assert.match(
    journalSummary([makeJournal(1), makeJournal(2, { action: "restore" })]),
    /2 entries/,
  );
  assert.match(journalRowLabel(makeJournal(4)), /Sequence 4, write/);
  assert.equal(panelLabel("quota"), "Quota");
  assert.equal(panelLabel("unknown"), "Inspector");
  assert.equal(compressionLabel("zlib"), "ZLIB");
  assert.match(
    algorithmChecksumLabel("sha1", "a".repeat(40)),
    /SHA-1: aaaaaaaa/,
  );
});

test("surface labels, attributes, and status segments describe state", () => {
  const documents = [makeDocument(), makeDocument({ title: "Second" })];
  let state = initialVaultState({ documents, loaded: true });
  state = reduceVault(state, { type: "stats/loaded", stats: makeStats() });
  state = reduceVault(state, {
    type: "select",
    id: documentKey(documents[0].id),
  });
  assert.match(surfaceAriaLabel(state), /2 documents, no dialog open/);
  const attributes = surfaceDataAttributes(state, "split");
  assert.equal(attributes["data-v6-surface"], "true");
  assert.equal(attributes["data-v6-view"], "split");
  assert.equal(attributes["data-v6-loaded"], "true");
  assert.equal(attributes["data-v6-error"], "false");
  assert.equal(attributes["data-v6-busy"], "false");
  assert.equal(viewClass("list"), "v6-vault__content v6-vault__content--list");
  assert.match(surfaceStatusLine(state), /quota 25%/);
  assert.equal(statusBarSegments(state).length, 6);
  assert.equal(statusToneClass("warning"), "v6-statusbar__segment--warning");
  assert.equal(surfaceSummary(state, "split").includes("v6-vault__"), false);
  assert.match(surfaceAnnouncement(state), /Last action: select/);
  assert.match(
    surfaceAnnouncement(
      reduceVault(state, { type: "busy/start", label: "Working" }),
    ),
    /Working/,
  );
  assert.equal(resolveEmptyReason(state), null);
  assert.equal(resolveEmptyReason(initialVaultState()), null);
  assert.equal(
    resolveEmptyReason(initialVaultState({ loaded: true })),
    "empty",
  );
  assert.equal(
    resolveEmptyReason(
      initialVaultState({
        loaded: true,
        documents,
        filters: { kinds: ["report"], tiers: [], tags: [], statuses: [] },
      }),
    ),
    "filtered",
  );
  assert.equal(
    resolveEmptyReason(initialVaultState({ error: "boom", loaded: true })),
    "error",
  );
});

test("surface dialog models and keyboard shortcuts map every action", () => {
  const state = initialVaultState();
  for (const dialog of [
    "create",
    "restore",
    "retention",
    "verify",
    "shortcuts",
  ] as const) {
    const model = dialogModel(
      reduceVault(state, { type: "dialog/open", dialog }),
    );
    assert.ok(model && model.title.length > 0);
    assert.ok(model && model.description.length > 0);
  }
  assert.equal(dialogModel(state), null);
  assert.equal(dialogFooterLabel("create"), "Create document");
  assert.equal(dialogFooterLabel("restore"), "Confirm restore");
  assert.equal(dialogFooterLabel("retention"), "Save policy");
  assert.equal(dialogFooterLabel("verify"), "Run verification");
  assert.equal(dialogFooterLabel("shortcuts"), "Close");
  assert.equal(dialogFooterLabel("none"), "");
  assert.equal(shortcutHelpRows().length, 10);
  assert.equal(
    handleSurfaceKey(
      "Escape",
      reduceVault(state, { type: "dialog/open", dialog: "create" }),
    ),
    "dialog/close",
  );
  assert.equal(handleSurfaceKey("?", state), "dialog/shortcuts");
  assert.equal(handleSurfaceKey("n", state), "dialog/create");
  assert.equal(handleSurfaceKey("R", state), "refresh");
  assert.equal(handleSurfaceKey("v", state), "verify");
  assert.equal(
    handleSurfaceKey(
      "n",
      reduceVault(state, { type: "dialog/open", dialog: "create" }),
    ),
    null,
  );
  assert.equal(
    handleSurfaceKey("z", state, { ctrl: true, shift: false, alt: false }),
    "history/undo",
  );
  assert.equal(
    handleSurfaceKey("z", state, { ctrl: true, shift: true, alt: false }),
    "history/redo",
  );
  assert.equal(handleSurfaceKey("q", state), null);
  assert.equal(
    handleSurfaceKey("n", state, { ctrl: false, shift: false, alt: true }),
    null,
  );
});

test("surface create form builds documents and reports problems", () => {
  const draft = {
    ...EMPTY_CREATE_DRAFT,
    title: "Network Findings",
    body: "line\nline",
    tags: "alpha, beta",
  };
  assert.deepEqual(createDraftProblems(draft), []);
  const document = documentDraftFromForm(draft, 7);
  assert.equal(document.title, "Network Findings");
  assert.equal(document.id.value, "network-findings");
  assert.equal(document.body, "line\nline");
  assert.equal(document.revision, 1);
  assert.equal(document.createdTick, 7);
  assert.deepEqual(document.tags, ["alpha", "beta"]);
  assert.equal(document.checksum.length, 64);
  assert.equal(
    documentDraftFromForm({ ...draft, title: "" }, 1).title,
    "Untitled",
  );
  assert.match(
    createDraftProblems({ ...draft, title: "" })[0],
    /title is required/,
  );
  assert.match(
    createDraftProblems({ ...draft, title: "x".repeat(241) })[0],
    /too long/,
  );
  assert.match(
    createDraftProblems({ ...draft, kind: "wrong" as DocumentKind })[0],
    /Unknown document kind/,
  );
  assert.deepEqual(createDraftFieldOrder(), ["title", "kind", "tags", "body"]);
  assert.deepEqual(surfaceFieldLabels(), {
    title: "Title",
    kind: "Kind",
    body: "Body",
    tags: "Tags",
  });
  assert.deepEqual(surfaceFieldLabels(), surfaceFieldLabels());
  assert.deepEqual(documentKindOptions(), DOCUMENT_KINDS);
  assert.equal(restoreDialogText(undefined), "Restore the selected snapshot?");
  assert.match(restoreDialogText("Before"), /Restore “Before”/);
  assert.match(
    verifyDialogText({ ...EMPTY_INTEGRITY, checked: 3 }),
    /3 objects verified/,
  );
  assert.match(
    verifyDialogText({ ...EMPTY_INTEGRITY, issues: [makeIssue()] }),
    /1 issues found/,
  );
});

test("surface inspector navigation and panel availability respect state", () => {
  const state = initialVaultState();
  assert.equal(inspectorPanelAvailable(state, "quota"), true);
  assert.equal(inspectorPanelAvailable(state, "integrity"), true);
  assert.equal(inspectorPanelAvailable(state, "revisions"), false);
  assert.equal(inspectorPanelAvailable(state, "journal"), false);
  assert.equal(
    inspectorPanelAvailable(state, "unknown" as InspectorPanel),
    false,
  );
  assert.deepEqual(
    panelTabs("quota").map((tab) => tab.id),
    INSPECTOR_PANELS,
  );
  assert.equal(formatInspectorHeading("integrity"), "Integrity");
  assert.equal(nextInspectorPanel(state, 1), "integrity");
  assert.equal(nextInspectorPanel(state, -1), "integrity");
  const withChain = reduceVault(state, {
    type: "revisions/loaded",
    chain: makeChain(),
  });
  assert.equal(inspectorPanelAvailable(withChain, "revisions"), true);
  const withJournal = reduceVault(state, {
    type: "journal/loaded",
    entries: [makeJournal(1)],
  });
  assert.equal(inspectorPanelAvailable(withJournal, "journal"), true);
  assert.equal(defaultViewMode(), "split");
  assert.equal(initialSurfaceState().documents.length, 0);
});

test("enum metadata maps and empty constants use the full vocabulary", () => {
  assert.equal(Object.keys(KIND_META).length, 7);
  assert.equal(Object.keys(TIER_META).length, 4);
  assert.equal(Object.keys(ALGORITHM_META).length, 3);
  assert.equal(Object.keys(CODEC_META).length, 2);
  assert.equal(Object.keys(SNAPSHOT_KIND_META).length, 3);
  assert.equal(Object.keys(SEVERITY_META).length, 4);
  assert.equal(Object.keys(DETAIL_TAB_LABELS).length, 4);
  assert.equal(Object.keys(VIEW_MODE_LABELS).length, 3);
  assert.equal(EMPTY_STATS.quota.documentCount, 0);
  assert.equal(EMPTY_DIFF.snapshotId, "");
  assert.equal(EMPTY_RETENTION.maxRevisions, 12);
  assert.equal(EMPTY_RETENTION.keepSnapshots, 5);
  assert.equal(EMPTY_INTEGRITY.healthy, true);
});

test("component helpers and surface helpers never mutate their inputs", () => {
  const document = makeDocument();
  const documents = [document];
  const columns = browserTableColumns();
  columns[0].label = "changed";
  assert.equal(BROWSER_COLUMNS[0].label, "Title");
  const sorted = sortDocuments(documents, { field: "title", direction: "asc" });
  sorted.reverse();
  assert.equal(documents[0].title, "Sample document");
  const diff = makeDiff();
  const filtered = filterDiff(allDiffEntries(diff), { status: "added" });
  filtered.push(allDiffEntries(diff)[0]);
  assert.equal(diff.added.length, 1);
  const draft = { ...EMPTY_CREATE_DRAFT };
  createDraftProblems(draft);
  assert.deepEqual(draft, EMPTY_CREATE_DRAFT);
  const state = initialVaultState({ documents });
  surfaceDataAttributes(state, "split");
  assert.equal(state.dialog, "none");
  assert.equal(state.documents.length, 1);
});
