import assert from "node:assert/strict";
import { describe, test } from "node:test";

import {
  ACTION_LABELS,
  CUSTODY_ACTIONS,
  EVIDENCE_KINDS,
  GENESIS_CHAIN,
  KIND_LABELS,
  KIND_MIME,
  bytesEqual,
  canonicalJson,
  clamp,
  coerceCustodyAction,
  coerceKind,
  countBy,
  formatOffset,
  formatSize,
  fromHex,
  isCustodyAction,
  isEvidenceKind,
  isRecord,
  kindIsBinary,
  parseOffset,
  readArray,
  readNumber,
  readString,
  shortDigest,
  toHex,
  uniqueSorted,
  utf8Bytes,
  utf8Text,
} from "../src/features/v6-evidence-lab/types";
import {
  SIGNATURES,
  hexSignature,
  indexOfBytes,
  matchSignature,
  signatureFromJson,
  sniffKind,
  startsWithBytes,
} from "../src/features/v6-evidence-lab/magic";
import {
  asciiGutter,
  byteAtOffset,
  byteTone,
  clampWidth,
  dumpSpan,
  formatHexCell,
  hexPairs,
  hexRows,
  pageOffset,
  paddedHex,
  parseByteRange,
  previousPageOffset,
  renderHexDump,
  renderHexRow,
  rowAtOffset,
  rowIndexAt,
  rowOffsetAt,
  sliceBytes,
} from "../src/features/v6-evidence-lab/hex";
import {
  extractStrings,
  filterStrings,
  isPrintableByte,
  longestString,
  printableRatio,
  stringStats,
} from "../src/features/v6-evidence-lab/strings";
import {
  entropyBuckets,
  entropyLabel,
  entropyPercent,
  entropyReport,
  entropyTone,
  entropyWindows,
  floorWindow,
  meanEntropy,
  peakWindow,
  shannonEntropy,
  uniformWindows,
} from "../src/features/v6-evidence-lab/entropy";
import {
  digestEqual,
  fnv1aHex,
  sha256,
  sha256Hex,
} from "../src/features/v6-evidence-lab/digest";
import {
  appendCustody,
  custodyHead,
  custodyPayload,
  eventsByActor,
  expectedChain,
  groupCustody,
  latestDigest,
  makeCustodyEvent,
  nextSequence,
  timelineSummary,
  verifyCustody,
} from "../src/features/v6-evidence-lab/custody";
import {
  bundleStats,
  changedFields,
  describeBundle,
  diffBundles,
  diffCounts,
  diffIsEmpty,
  diffNames,
  diffTotal,
  itemIndex,
  makeBundle,
  makeBundleItem,
  manifestDigest,
  manifestOf,
  normalizeItemName,
  sortItems,
  withItem,
  withoutItems,
} from "../src/features/v6-evidence-lab/bundles";
import {
  DEFAULT_SECRET_RULES,
  findSecrets,
  hasSecrets,
  maskValue,
  redactPreview,
  redactText,
} from "../src/features/v6-evidence-lab/redaction";
import {
  API_ROUTES,
  LocalEvidenceClient,
  dataOr,
  describeEnvelope,
  failure,
  isApiFailure,
  isApiSuccess,
  makeMeta,
  success,
} from "../src/features/v6-evidence-lab/api";
import {
  EVIDENCE_TABS,
  TAB_LABELS,
  currentDigest,
  currentDump,
  currentEntropy,
  currentEntropyTone,
  currentPeakWindow,
  currentPreview,
  currentSignature,
  currentStrings,
  cycleTab,
  diffBadge,
  initialLabState,
  reduceLab,
  selectedBundleStats,
  selectedBytes,
  selectedItem,
  stringSummary,
  tabBadge,
} from "../src/features/v6-evidence-lab/state";
import {
  actionLabel,
  diffSummary,
  digestLabel,
  formatCount,
  formatEntropy,
  formatRatio,
  formatSpan,
  kindLabel,
  pluralize,
  sizeLabel,
  truncateMiddle,
  verificationLabel,
} from "../src/features/v6-evidence-lab/format";

const DIGEST_A = "a".repeat(64);
const DIGEST_B = "b".repeat(64);

function bytes(values: readonly number[]): Uint8Array {
  return Uint8Array.from(values);
}

describe("types", () => {
  test("enums expose stable members and labels", () => {
    assert.deepEqual(
      [...EVIDENCE_KINDS],
      [
        "png",
        "jpeg",
        "pdf",
        "elf",
        "pe",
        "zip",
        "gzip",
        "sqlite",
        "text",
        "unknown",
      ],
    );
    for (const kind of EVIDENCE_KINDS) {
      assert.equal(typeof KIND_LABELS[kind], "string");
      assert.equal(typeof KIND_MIME[kind], "string");
    }
    assert.deepEqual(
      [...CUSTODY_ACTIONS],
      [
        "registered",
        "inspected",
        "hashed",
        "redacted",
        "bundled",
        "exported",
        "verified",
        "transferred",
        "sealed",
      ],
    );
    for (const action of CUSTODY_ACTIONS) {
      assert.equal(typeof ACTION_LABELS[action], "string");
    }
  });

  test("guards and coercions are total", () => {
    assert.ok(isEvidenceKind("png"));
    assert.ok(!isEvidenceKind("PNG"));
    assert.ok(!isEvidenceKind(3));
    assert.equal(coerceKind(" ELF "), "elf");
    assert.equal(coerceKind("nope"), "unknown");
    assert.equal(coerceKind(undefined), "unknown");
    assert.ok(kindIsBinary("pdf"));
    assert.ok(!kindIsBinary("text"));
    assert.ok(!kindIsBinary("unknown"));
    assert.ok(isCustodyAction("sealed"));
    assert.ok(!isCustodyAction("Sealed"));
    assert.equal(coerceCustodyAction("verified"), "verified");
    assert.equal(coerceCustodyAction("EXPORTED"), "exported");
    assert.equal(coerceCustodyAction("nope"), "inspected");
  });

  test("canonical JSON sorts keys and keeps arrays ordered", () => {
    assert.equal(
      canonicalJson({ b: 1, a: [3, { z: true, y: null }] }),
      '{"a":[3,{"y":null,"z":true}],"b":1}',
    );
    assert.equal(canonicalJson([1, 2]), "[1,2]");
    assert.equal(canonicalJson("text"), '"text"');
  });

  test("hex codecs round-trip", () => {
    const raw = bytes([0, 1, 15, 16, 255]);
    assert.equal(toHex(raw), "00010f10ff");
    assert.equal(toHex(raw, " "), "00 01 0f 10 ff");
    assert.deepEqual([...fromHex("00010f10ff")], [...raw]);
    assert.deepEqual([...fromHex("0x00 01:0f-10_ff")], [...raw]);
    assert.deepEqual([...fromHex("")], []);
    assert.throws(() => fromHex("abc"), /even number/);
    assert.throws(() => fromHex("zz"), /non-hexadecimal/);
  });

  test("offset parsing accepts hex and decimal", () => {
    assert.equal(parseOffset("16"), 16);
    assert.equal(parseOffset("0x10"), 16);
    assert.equal(parseOffset(" 0XFF "), 255);
    assert.equal(parseOffset(""), null);
    assert.equal(parseOffset("-4"), null);
    assert.equal(parseOffset("nope"), null);
    assert.equal(formatOffset(0x1a), "0000001a");
    assert.equal(formatOffset(0x1a, 4), "001a");
    assert.equal(formatOffset(-3), "00000000");
  });

  test("size, digest, and collection helpers", () => {
    assert.equal(formatSize(512), "512 B");
    assert.equal(formatSize(2048), "2.0 KiB");
    assert.equal(formatSize(3 * 1024 * 1024), "3.0 MiB");
    assert.equal(shortDigest(DIGEST_A, 6), "aaaaaa");
    assert.equal(shortDigest(DIGEST_A, 0), "a");
    assert.equal(clamp(12, 0, 10), 10);
    assert.equal(clamp(-1, 0, 10), 0);
    assert.equal(clamp(Number.NaN, 0, 10), 0);
    assert.equal(clamp(3.9, 0, 10), 3);
    assert.deepEqual(uniqueSorted(["b", "a", "b"]), ["a", "b"]);
    assert.deepEqual(
      countBy(["a", "b", "a"], (value) => value),
      { a: 2, b: 1 },
    );
    assert.ok(isRecord({}));
    assert.ok(!isRecord([]));
    assert.ok(!isRecord(null));
    assert.equal(readString(1, "fallback"), "fallback");
    assert.equal(readNumber("2", 7), 7);
    assert.deepEqual(readArray("x"), []);
    assert.deepEqual(readArray([1, 2]), [1, 2]);
    assert.ok(bytesEqual(bytes([1, 2]), bytes([1, 2])));
    assert.ok(!bytesEqual(bytes([1, 2]), bytes([1, 3])));
    assert.ok(!bytesEqual(bytes([1]), bytes([1, 2])));
  });

  test("utf8 helpers round-trip", () => {
    const text = "héllo · 世界";
    assert.equal(utf8Text(utf8Bytes(text)), text);
    assert.equal(utf8Bytes("abc").length, 3);
  });
});

describe("magic signatures", () => {
  test("every signature has a label and description", () => {
    assert.ok(SIGNATURES.length >= 8);
    for (const signature of SIGNATURES) {
      assert.equal(typeof KIND_LABELS[signature.kind], "string");
      assert.ok(signature.description.length > 0);
      assert.ok(signature.magic.length > 0);
    }
  });

  test("byte helpers", () => {
    assert.ok(startsWithBytes(bytes([1, 2, 3]), [1, 2]));
    assert.ok(!startsWithBytes(bytes([1, 2]), [1, 2, 3]));
    assert.ok(startsWithBytes(bytes([9, 1, 2]), [1, 2], 1));
    assert.equal(indexOfBytes(bytes([9, 1, 2, 3]), [2, 3]), 2);
    assert.equal(indexOfBytes(bytes([9]), [2]), -1);
    assert.equal(indexOfBytes(bytes([9]), []), 0);
    assert.equal(hexSignature([0x89, 0x50]), "8950");
  });

  test("sniffs each container family", () => {
    assert.equal(
      sniffKind(bytes([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])),
      "png",
    );
    assert.equal(sniffKind(bytes([0xff, 0xd8, 0xff, 0xe0])), "jpeg");
    assert.equal(sniffKind(utf8Bytes("%PDF-1.7")), "pdf");
    assert.equal(sniffKind(bytes([0x7f, 0x45, 0x4c, 0x46, 2])), "elf");
    assert.equal(sniffKind(utf8Bytes("PK\u0003\u0004rest")), "zip");
    assert.equal(sniffKind(bytes([0x1f, 0x8b, 0x08])), "gzip");
    assert.equal(sniffKind(utf8Bytes("SQLite format 3\u0000")), "sqlite");
    assert.equal(sniffKind(utf8Bytes("plain text\n")), "text");
    assert.equal(sniffKind(bytes([0, 1, 2])), "unknown");
    assert.equal(sniffKind(bytes([])), "unknown");
  });

  test("recognizes PE and DOS stubs", () => {
    const pe = bytes([0x4d, 0x5a, ...new Array(58).fill(0), 0x50, 0x45, 0, 0]);
    assert.equal(matchSignature(pe).kind, "pe");
    assert.equal(matchSignature(pe).description, "PE executable");
    assert.equal(
      matchSignature(utf8Bytes("MZshort")).description,
      "DOS MZ stub",
    );
  });

  test("describes unknown buffers with the item name", () => {
    const match = matchSignature(bytes([0, 1, 2]), "blob.bin");
    assert.equal(match.kind, "unknown");
    assert.match(match.description, /blob\.bin/);
  });

  test("decodes signature payloads", () => {
    const decoded = signatureFromJson({
      kind: "elf",
      signature: "7f454c46",
      offset: 4,
      description: "ELF",
    });
    assert.equal(decoded.kind, "elf");
    assert.equal(decoded.offset, 4);
    assert.equal(signatureFromJson(null).kind, "unknown");
    assert.equal(signatureFromJson({ kind: "nope" }).kind, "unknown");
  });
});

describe("hex", () => {
  test("clamps widths and slices ranges", () => {
    assert.equal(clampWidth(0), 1);
    assert.equal(clampWidth(16), 16);
    assert.equal(clampWidth(999), 64);
    const data = bytes([0, 1, 2, 3, 4, 5]);
    assert.deepEqual([...sliceBytes(data, 2)], [2, 3, 4, 5]);
    assert.deepEqual([...sliceBytes(data, 2, 3)], [2, 3, 4]);
    assert.deepEqual([...sliceBytes(data, 99)], []);
    assert.deepEqual([...sliceBytes(data, -1, 2)], [0, 1]);
  });

  test("renders rows with offsets and ASCII gutter", () => {
    const data = utf8Bytes("Hello, world!").slice(0, 16);
    const dump = hexRows(data);
    assert.equal(dump.width, 16);
    assert.equal(dump.rows.length, 1);
    assert.equal(dump.rows[0].offset, 0);
    assert.equal(asciiGutter([...data]), "Hello, world!");
    assert.equal(asciiGutter([0, 31, 32, 126, 127, 255]), ".. ~..");
    assert.equal(hexPairs(dump.rows[0])[0], "48");
    assert.equal(renderHexRow(dump.rows[0]).slice(0, 8), "00000000");
    assert.match(renderHexRow(dump.rows[0]), /\|Hello, world! +\|$/);
    assert.equal(renderHexDump(dump).split("\n").length, 1);
  });

  test("multi-row dumps page and look up offsets", () => {
    const data = Uint8Array.from({ length: 40 }, (_, index) => index);
    const dump = hexRows(data, { offset: 4, length: 20, width: 8 });
    assert.equal(dump.baseOffset, 4);
    assert.deepEqual(
      dump.rows.map((row) => row.offset),
      [4, 12, 20],
    );
    assert.equal(dumpSpan(dump), 20);
    assert.equal(rowAtOffset(dump, 13)?.offset, 12);
    assert.equal(rowAtOffset(dump, 99), undefined);
    assert.equal(rowIndexAt(dump, 20), 2);
    assert.equal(rowIndexAt(dump, 99), -1);
    assert.equal(byteAtOffset(dump, 13), 13);
    assert.equal(byteAtOffset(dump, 99), undefined);
    assert.equal(rowOffsetAt(dump, 1), 12);
    assert.equal(rowOffsetAt(dump, 99), 20);
    assert.equal(paddedHex(dump.rows[2]).length, 23);
  });

  test("parses byte range expressions", () => {
    assert.deepEqual(parseByteRange("0x10:0x20", 64), {
      offset: 16,
      length: 16,
    });
    assert.deepEqual(parseByteRange("16-32", 64), { offset: 16, length: 16 });
    assert.deepEqual(parseByteRange("16+8", 64), { offset: 16, length: 8 });
    assert.deepEqual(parseByteRange("16", 64), { offset: 16, length: null });
    assert.deepEqual(parseByteRange("60+8", 64), { offset: 60, length: 4 });
    assert.equal(parseByteRange("", 64), null);
    assert.equal(parseByteRange("99", 64), null);
    assert.equal(parseByteRange("nope", 64), null);
    assert.equal(parseByteRange("8:4", 64), null);
  });

  test("tones and paging", () => {
    assert.equal(byteTone(0), "zero");
    assert.equal(byteTone(9), "control");
    assert.equal(byteTone(65), "printable");
    assert.equal(byteTone(200), "high");
    assert.equal(formatHexCell(255), "0xff");
    assert.equal(pageOffset(0, 16, 8), 128);
    assert.equal(previousPageOffset(256, 16, 8), 128);
    assert.equal(previousPageOffset(10, 16, 8), 0);
  });
});

describe("strings", () => {
  test("extracts runs with offsets", () => {
    const data = bytes([
      0,
      ...utf8Bytes("hello"),
      0,
      ...utf8Bytes("world!!"),
      0,
      0x61,
    ]);
    const hits = extractStrings(data, { minLength: 4 });
    assert.deepEqual(
      hits.map((hit) => [hit.offset, hit.text]),
      [
        [1, "hello"],
        [7, "world!!"],
      ],
    );
    assert.equal(hits[0].encoding, "ascii");
  });

  test("honors minimum length and caps", () => {
    const data = utf8Bytes("aa\u0000bbbb\u0000ccccc");
    assert.deepEqual(
      extractStrings(data, { minLength: 2 }).map((hit) => hit.text),
      ["aa", "bbbb", "ccccc"],
    );
    assert.deepEqual(
      extractStrings(data, { minLength: 2, maxStrings: 2 }).map(
        (hit) => hit.text,
      ),
      ["aa", "bbbb"],
    );
    assert.deepEqual([...extractStrings(bytes([]))], []);
  });

  test("utf8 mode keeps multi-byte runs together", () => {
    const data = utf8Bytes("héllo");
    const hits = extractStrings(data, { minLength: 4, encoding: "utf8" });
    assert.equal(hits.length, 1);
    assert.equal(hits[0].text, "héllo");
    assert.equal(hits[0].encoding, "utf8");
  });

  test("printability and filtering", () => {
    assert.ok(isPrintableByte(32));
    assert.ok(isPrintableByte(126));
    assert.ok(!isPrintableByte(127));
    assert.equal(printableRatio(bytes([])), 0);
    assert.equal(printableRatio(utf8Bytes("hello\n")), 1);
    assert.equal(printableRatio(bytes([0, 0, 65])).toFixed(3), "0.333");
    const hits = extractStrings(utf8Bytes("alpha\u0000beta\u0000gamma"), {
      minLength: 4,
    });
    assert.deepEqual(
      filterStrings(hits, "a").map((hit) => hit.text),
      ["alpha", "beta", "gamma"],
    );
    assert.deepEqual(
      filterStrings(hits, "mm").map((hit) => hit.text),
      ["gamma"],
    );
    assert.equal(filterStrings(hits, "").length, 3);
    const stats = stringStats(hits);
    assert.equal(stats.count, 3);
    assert.equal(stats.totalLength, 14);
    assert.equal(stats.minOffset, 0);
    assert.equal(stats.maxOffset, 11);
    assert.equal(stringStats([]).count, 0);
    assert.equal(longestString(hits)?.text, "alpha");
    assert.equal(longestString([]), undefined);
  });
});

describe("entropy", () => {
  test("known values", () => {
    assert.equal(shannonEntropy(bytes([])), 0);
    assert.equal(shannonEntropy(new Uint8Array(32)), 0);
    assert.equal(
      shannonEntropy(Uint8Array.from({ length: 256 }, (_, i) => i)),
      8,
    );
    assert.equal(shannonEntropy(utf8Bytes("abab")), 1);
    assert.equal(shannonEntropy(utf8Bytes("abcd")), 2);
  });

  test("windows partition the buffer", () => {
    const data = Uint8Array.from({ length: 40 }, (_, index) => index);
    const windows = entropyWindows(data, 16);
    assert.equal(windows.length, 3);
    assert.deepEqual(
      windows.map((window) => [window.offset, window.length]),
      [
        [0, 16],
        [16, 16],
        [32, 8],
      ],
    );
    const report = entropyReport(data, 16);
    assert.equal(report.size, 40);
    assert.equal(report.windowSize, 16);
    assert.equal(report.overall, shannonEntropy(data));
    assert.equal(entropyWindows(data, 1)[0].length, 16);
  });

  test("labels and tones", () => {
    assert.equal(entropyLabel(0), "very low");
    assert.equal(entropyLabel(3), "low");
    assert.equal(entropyLabel(4.5), "moderate");
    assert.equal(entropyLabel(6), "high");
    assert.equal(entropyLabel(7), "very high");
    assert.equal(entropyLabel(7.9), "near random");
    assert.equal(entropyTone(1), "low");
    assert.equal(entropyTone(5), "medium");
    assert.equal(entropyTone(7), "high");
    assert.equal(entropyPercent(8), 100);
    assert.equal(entropyPercent(4), 50);
    assert.equal(entropyPercent(99), 100);
  });

  test("aggregates", () => {
    const windows = entropyWindows(
      Uint8Array.from({ length: 64 }, (_, i) => i),
      16,
    );
    assert.ok(meanEntropy(windows) > 0);
    assert.equal(meanEntropy([]), 0);
    assert.equal(
      peakWindow(windows)?.entropy,
      Math.max(...windows.map((w) => w.entropy)),
    );
    assert.equal(
      floorWindow(windows)?.entropy,
      Math.min(...windows.map((w) => w.entropy)),
    );
    assert.equal(peakWindow([]), undefined);
    assert.equal(floorWindow([]), undefined);
    const buckets = entropyBuckets(windows);
    assert.equal(buckets.low + buckets.medium + buckets.high, windows.length);
    assert.ok(uniformWindows([]));
    assert.ok(uniformWindows(entropyWindows(new Uint8Array(32), 16)));
    assert.ok(uniformWindows(windows));
    const mixed = entropyWindows(
      bytes([
        ...new Array(16).fill(0),
        ...Array.from({ length: 16 }, (_, i) => i),
      ]),
      16,
    );
    assert.ok(!uniformWindows(mixed));
  });
});

describe("digest", () => {
  test("sha256 known vectors", () => {
    assert.equal(
      sha256Hex(""),
      "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    );
    assert.equal(
      sha256Hex("abc"),
      "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
    );
    assert.equal(
      sha256Hex("The quick brown fox jumps over the lazy dog"),
      "d7a8fbb307d7809469ca9abcb0082e4f8d5651e46d3cdb762d02d0bf37c9e592",
    );
  });

  test("sha256 padding boundaries", () => {
    assert.equal(
      sha256Hex("a".repeat(55)),
      "9f4390f8d30c2dd92ec9f095b65e2b9ae9b0a925a5258e241c9f1e910f734318",
    );
    assert.equal(
      sha256Hex("a".repeat(56)),
      "b35439a4ac6f0948b6d6f9e3c6af0f5f590ce20f1bde7090ef7970686ec6738a",
    );
    assert.equal(
      sha256Hex("a".repeat(64)),
      "ffe054fe7ae0cb6dc65c3af9b61d5209f439851db43d0ba5997337df154668eb",
    );
    assert.equal(
      sha256Hex("a".repeat(1000)),
      "41edece42d63e8d9bf515a9ba6932e1c20cbc9f5a5d134645adb5db1b9737ea3",
    );
    assert.equal(
      sha256Hex("héllo wörld"),
      "a1003f7d04a4115711d0b48a2eaf1359ce565d2d2a6fd65098dfcffadeeef59f",
    );
  });

  test("sha256 returns raw bytes", () => {
    const raw = sha256(utf8Bytes("abc"));
    assert.equal(raw.length, 32);
    assert.equal(toHex(raw), sha256Hex("abc"));
    assert.equal(sha256(new Uint8Array(0)).length, 32);
  });

  test("fnv1a and comparison", () => {
    assert.equal(fnv1aHex(""), "811c9dc5");
    assert.equal(fnv1aHex("a"), "e40c292c");
    assert.equal(fnv1aHex("abc"), "1a47e90b");
    const digest = sha256Hex("abc");
    assert.ok(digestEqual(digest, digest));
    assert.ok(!digestEqual(digest, sha256Hex("abd")));
    assert.ok(!digestEqual("aa", "aaa"));
  });
});

describe("custody", () => {
  test("empty chain", () => {
    assert.equal(custodyHead([]), GENESIS_CHAIN);
    assert.equal(nextSequence([]), 1);
    assert.equal(latestDigest([]), "");
    assert.ok(verifyCustody([]).ok);
    assert.deepEqual(groupCustody([]), []);
    const summary = timelineSummary([]);
    assert.equal(summary.count, 0);
    assert.equal(summary.lastAction, null);
    assert.deepEqual(summary.actors, []);
  });

  test("appends a hash-chained sequence", () => {
    let events = appendCustody([], {
      actor: "analyst",
      action: "registered",
      digest: DIGEST_A,
      note: "collected",
    });
    events = appendCustody(events, {
      actor: "reviewer",
      action: "verified",
      digest: DIGEST_A,
    });
    assert.equal(events.length, 2);
    assert.equal(events[0].sequence, 1);
    assert.equal(events[1].sequence, 2);
    assert.equal(events[0].previous, GENESIS_CHAIN);
    assert.equal(events[1].previous, events[0].chain);
    assert.equal(custodyHead(events), events[1].chain);
    assert.equal(nextSequence(events), 3);
    assert.equal(latestDigest(events), DIGEST_A);
    assert.ok(verifyCustody(events).ok);
    assert.equal(verifyCustody(events).checked, 2);
    assert.equal(verifyCustody(events).head, events[1].chain);
  });

  test("chain digests are deterministic", () => {
    const draft = {
      sequence: 1,
      actor: "analyst",
      action: "hashed" as const,
      digest: DIGEST_A,
      note: "",
      previous: GENESIS_CHAIN,
    };
    assert.equal(expectedChain(draft), expectedChain({ ...draft }));
    assert.equal(custodyPayload(draft).action, "hashed");
    assert.equal(
      makeCustodyEvent({ actor: "analyst", action: "hashed", digest: DIGEST_A })
        .chain,
      expectedChain(draft),
    );
  });

  test("tampering breaks verification", () => {
    const events = appendCustody([], {
      actor: "analyst",
      action: "registered",
      digest: DIGEST_A,
    });
    const tampered = events.map((event, index) =>
      index === 0 ? { ...event, note: "edited" } : event,
    );
    const result = verifyCustody(tampered);
    assert.ok(!result.ok);
    assert.equal(result.brokenAt, 1);
    assert.match(result.reason, /Chain digest/);
    assert.equal(result.checked, 0);
  });

  test("sequence and link corruption is reported", () => {
    const events = appendCustody(
      appendCustody([], { actor: "a", action: "registered", digest: DIGEST_A }),
      { actor: "a", action: "hashed", digest: DIGEST_A },
    );
    const badSequence = verifyCustody([{ ...events[0], sequence: 5 }]);
    assert.ok(!badSequence.ok);
    assert.match(badSequence.reason, /Unexpected sequence/);
    const badLink = verifyCustody([{ ...events[0], previous: DIGEST_B }]);
    assert.ok(!badLink.ok);
    assert.match(badLink.reason, /Previous link/);
  });

  test("grouping and summaries", () => {
    let events = appendCustody([], {
      actor: "a",
      action: "registered",
      digest: DIGEST_A,
    });
    events = appendCustody(events, {
      actor: "b",
      action: "verified",
      digest: DIGEST_A,
    });
    events = appendCustody(events, {
      actor: "a",
      action: "verified",
      digest: DIGEST_A,
    });
    const groups = groupCustody(events);
    assert.deepEqual(
      groups.map((group) => [group.action, group.events.length]),
      [
        ["registered", 1],
        ["verified", 2],
      ],
    );
    assert.equal(groups[1].label, ACTION_LABELS.verified);
    assert.equal(eventsByActor(events, "A").length, 2);
    assert.equal(eventsByActor(events, "nobody").length, 0);
    const summary = timelineSummary(events);
    assert.equal(summary.count, 3);
    assert.deepEqual(summary.actors, ["a", "b"]);
    assert.equal(summary.lastAction, "verified");
    assert.ok(summary.verified);
  });
});

describe("bundles", () => {
  const itemA = makeBundleItem({
    name: "a.bin",
    digest: DIGEST_A,
    size: 3,
    kind: "png",
  });
  const itemB = makeBundleItem({
    name: "b.bin",
    digest: DIGEST_B,
    size: 5,
    kind: "text",
  });

  test("item factories normalize and validate", () => {
    assert.equal(normalizeItemName("  x.bin "), "x.bin");
    assert.equal(itemA.name, "a.bin");
    assert.equal(itemA.kind, "png");
    assert.throws(
      () => makeBundleItem({ name: "", digest: DIGEST_A, size: 1 }),
      /name/,
    );
    assert.throws(
      () => makeBundleItem({ name: "bad name!", digest: DIGEST_A, size: 1 }),
      /name/,
    );
    assert.throws(
      () => makeBundleItem({ name: "x", digest: "nope", size: 1 }),
      /digest/,
    );
    assert.throws(
      () => makeBundleItem({ name: "x", digest: DIGEST_A, size: -1 }),
      /size/,
    );
    assert.equal(
      makeBundleItem({ name: "x", digest: DIGEST_A, size: 1, kind: "nope" })
        .kind,
      "unknown",
    );
  });

  test("bundles sort items and reject duplicates", () => {
    const bundle = makeBundle("case", [itemB, itemA]);
    assert.deepEqual(
      bundle.items.map((item) => item.name),
      ["a.bin", "b.bin"],
    );
    assert.deepEqual(
      sortItems([itemB, itemA]).map((item) => item.name),
      ["a.bin", "b.bin"],
    );
    assert.throws(() => makeBundle("", [itemA]), /name/);
    assert.throws(() => makeBundle("case", [itemA, itemA]), /Duplicate/);
    assert.equal(makeBundle("  case  ", []).name, "case");
  });

  test("manifest digests are content addressed", () => {
    const first = makeBundle("one", [itemA]);
    const renamed = makeBundle("two", [itemA]);
    const changed = makeBundle("one", [
      makeBundleItem({ name: "a.bin", digest: DIGEST_B, size: 3, kind: "png" }),
    ]);
    assert.equal(manifestDigest(first), manifestDigest(renamed));
    assert.notEqual(manifestDigest(first), manifestDigest(changed));
    assert.deepEqual(manifestOf(first).schema, 1);
    assert.equal((manifestOf(first).items as unknown[]).length, 1);
  });

  test("diffs classify added, removed and changed items", () => {
    const before = makeBundle("before", [
      makeBundleItem({ name: "gone", digest: DIGEST_A, size: 1 }),
      makeBundleItem({ name: "kept", digest: DIGEST_A, size: 2 }),
      makeBundleItem({
        name: "changed",
        digest: DIGEST_A,
        size: 3,
        kind: "text",
      }),
    ]);
    const after = makeBundle("after", [
      makeBundleItem({ name: "new", digest: DIGEST_B, size: 4 }),
      makeBundleItem({ name: "kept", digest: DIGEST_A, size: 2 }),
      makeBundleItem({
        name: "changed",
        digest: DIGEST_B,
        size: 9,
        kind: "elf",
      }),
    ]);
    const diff = diffBundles(before, after);
    assert.deepEqual(
      diff.added.map((item) => item.name),
      ["new"],
    );
    assert.deepEqual(
      diff.removed.map((item) => item.name),
      ["gone"],
    );
    assert.deepEqual(
      diff.changed.map((change) => change.name),
      ["changed"],
    );
    assert.deepEqual(diff.changed[0].fields, ["digest", "size", "kind"]);
    assert.deepEqual(diffCounts(diff), { added: 1, removed: 1, changed: 1 });
    assert.equal(diffTotal(diff), 3);
    assert.deepEqual(diffNames(diff), ["changed", "gone", "new"]);
    assert.ok(!diffIsEmpty(diff));
    assert.ok(diffIsEmpty(diffBundles(before, before)));
    assert.deepEqual(changedFields(itemA, itemA), []);
  });

  test("stats, description and index", () => {
    const bundle = makeBundle("case", [itemA, itemB]);
    const stats = bundleStats(bundle);
    assert.equal(stats.count, 2);
    assert.equal(stats.totalSize, 8);
    assert.deepEqual(stats.kinds, { png: 1, text: 1 });
    assert.equal(stats.manifestDigest, manifestDigest(bundle));
    assert.match(describeBundle(bundle), /case: 2 item\(s\), 8 bytes/);
    const index = itemIndex(bundle);
    assert.equal(index.get("a.bin")?.size, 3);
  });

  test("immutable item updates", () => {
    const bundle = makeBundle("case", [itemA]);
    const added = withItem(bundle, itemB);
    assert.deepEqual(
      added.items.map((item) => item.name),
      ["a.bin", "b.bin"],
    );
    const replaced = withItem(added, { ...itemB, size: 99 });
    assert.equal(
      replaced.items.find((item) => item.name === "b.bin")?.size,
      99,
    );
    assert.deepEqual(
      withoutItems(replaced, ["b.bin"]).items.map((item) => item.name),
      ["a.bin"],
    );
  });
});

describe("redaction", () => {
  test("default rules cover common secrets", () => {
    assert.deepEqual(
      DEFAULT_SECRET_RULES.map((rule) => rule.name),
      [
        "aws_access_key",
        "bearer_token",
        "jwt",
        "private_key",
        "assigned_secret",
        "long_hex_secret",
      ],
    );
  });

  test("finds and redacts secret-looking values", () => {
    const text =
      "aws AKIAIOSFODNN7EXAMPLE\n" +
      "auth: Bearer abcdefghijklmnop\n" +
      "api_key = supersecretvalue123\n";
    const hits = findSecrets(text);
    assert.ok(hits.some((hit) => hit.rule === "aws_access_key"));
    assert.ok(hits.some((hit) => hit.rule === "bearer_token"));
    assert.ok(hits.some((hit) => hit.rule === "assigned_secret"));
    const starts = hits.map((hit) => hit.start);
    assert.deepEqual(
      starts,
      [...starts].sort((a, b) => a - b),
    );
    const redacted = redactText(text);
    assert.ok(!redacted.includes("AKIAIOSFODNN7EXAMPLE"));
    assert.ok(!redacted.includes("abcdefghijklmnop"));
    assert.ok(!redacted.includes("supersecretvalue123"));
    assert.ok(redacted.includes("[redacted]"));
    assert.ok(hasSecrets(text));
    assert.ok(!hasSecrets("nothing to hide"));
    assert.equal(redactText(text, []), text);
  });

  test("private keys, JWTs and long hex runs", () => {
    assert.match(
      redactText("-----BEGIN RSA PRIVATE KEY-----"),
      /BEGIN \[redacted\]-----/,
    );
    const jwt =
      "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijklmnop";
    assert.ok(!redactText(jwt).includes("eyJhbGciOiJIUzI1NiJ9"));
    assert.ok(!redactText(DIGEST_A).includes(DIGEST_A));
    const hit = findSecrets("x " + DIGEST_A)[0];
    assert.equal(hit.rule, "long_hex_secret");
    assert.equal(hit.start, 2);
    assert.equal(hit.end, 66);
  });

  test("custom rules and bounded previews", () => {
    const rules = [
      { name: "ticket", pattern: /TCK-\d{4}/, replacement: "[ticket]" },
    ];
    assert.equal(redactText("id TCK-1234", rules), "id [ticket]");
    assert.deepEqual(
      findSecrets("TCK-1234", rules).map((hit) => hit.rule),
      ["ticket"],
    );
    assert.equal(redactPreview("abcdef", [], 3), "abc...");
    assert.equal(redactPreview("abc", [], 10), "abc");
  });

  test("masking hides the middle of a value", () => {
    assert.equal(maskValue("abcd"), "****");
    assert.equal(maskValue("abcdef"), "ab**ef");
    assert.equal(maskValue(""), "");
  });
});

describe("api client", () => {
  function makeClient(): LocalEvidenceClient {
    return new LocalEvidenceClient([
      { name: "a.txt", bytes: utf8Bytes("hello world") },
      {
        name: "b.png",
        bytes: bytes([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
      },
    ]);
  }

  test("envelope helpers", () => {
    const meta = makeMeta("req-1", "x");
    assert.deepEqual(meta, { requestId: "req-1", route: "x", version: "v6" });
    const ok = success({ value: 1 }, meta);
    assert.ok(isApiSuccess(ok));
    assert.ok(!isApiFailure(ok));
    assert.deepEqual(dataOr(ok, { value: 0 }), { value: 1 });
    assert.match(describeEnvelope(ok), /req-1 x ok/);
    const bad = failure({ code: "e", message: "boom", details: ["d"] }, meta);
    assert.ok(isApiFailure(bad));
    assert.ok(!isApiSuccess(bad));
    assert.deepEqual(dataOr(bad, { value: 0 }), { value: 0 });
    assert.match(describeEnvelope(bad), /e - boom \(d\)/);
  });

  test("routes are declared once", () => {
    assert.equal(new Set(API_ROUTES).size, API_ROUTES.length);
    assert.ok(API_ROUTES.includes("custody.append"));
  });

  test("items are registered and summarized", () => {
    const client = makeClient();
    assert.deepEqual(client.itemNames(), ["a.txt", "b.png"]);
    assert.equal(client.item("a.txt")?.length, 11);
    assert.equal(client.item("missing"), undefined);
    assert.throws(() => client.registerItem("  ", bytes([1])), /blank/);
    const summaries = client.itemsSummary();
    assert.equal(summaries.length, 2);
    assert.equal(summaries[0].kind, "text");
    assert.equal(summaries[1].kind, "png");
    assert.match(client.describeItem("b.png"), /PNG image/);
    assert.match(client.describeItem("missing"), /missing/);
  });

  test("inspection aggregates domain modules", () => {
    const client = makeClient();
    const result = client.inspect("a.txt");
    assert.ok(isApiSuccess(result));
    const data = result.data;
    assert.equal(data.kind, "text");
    assert.equal(data.size, 11);
    assert.equal(data.digest.sha256, sha256Hex("hello world"));
    assert.equal(data.strings[0].text, "hello world");
    assert.equal(data.dump.rows.length, 1);
    assert.ok(data.preview.includes("hello world"));
  });

  test("typed routes return data", () => {
    const client = makeClient();
    const sniffed = client.sniff("b.png");
    assert.ok(isApiSuccess(sniffed));
    assert.equal(sniffed.data.kind, "png");
    assert.equal(
      dataOr(client.hexdump("a.txt", { width: 4 }), { rows: [] }).rows.length,
      3,
    );
    assert.equal(dataOr(client.strings("a.txt"), { count: 0 }).count, 1);
    assert.equal(dataOr(client.entropy("a.txt", 16), { size: 0 }).size, 11);
    assert.equal(dataOr(client.digest("a.txt"), { size: 0 }).size, 11);
    assert.equal(dataOr(client.preview("a.txt"), { text: "" }).redacted, true);
  });

  test("unknown items and routes fail cleanly", () => {
    const client = makeClient();
    const missing = client.inspect("missing");
    assert.ok(isApiFailure(missing));
    assert.equal(missing.error.code, "invalid_value");
    assert.match(missing.error.message, /Unknown evidence item/);
    const route = client.request("nope.route");
    assert.ok(isApiFailure(route));
    assert.equal(route.error.code, "unknown_route");
    assert.ok(isApiFailure(client.request("evidence.digest", {})));
  });

  test("dispatcher mirrors typed methods", () => {
    const client = makeClient();
    const viaRoute = client.request("evidence.sniff", { name: "b.png" });
    assert.ok(isApiSuccess(viaRoute));
    assert.equal((viaRoute.data as { kind: string }).kind, "png");
    assert.ok(isApiFailure(client.request("custody.append", { actor: "" })));
    assert.ok(
      isApiSuccess(
        client.request("custody.append", {
          actor: "analyst",
          action: "registered",
          digest: DIGEST_A,
        }),
      ),
    );
  });

  test("custody append and verification", () => {
    const client = makeClient();
    assert.equal(dataOr(client.custodyLog(), { size: -1 }).size, 0);
    const first = client.appendCustody(
      "analyst",
      "registered",
      DIGEST_A,
      "start",
    );
    assert.ok(isApiSuccess(first));
    assert.equal(first.data.sequence, 1);
    const appended = client.appendCustody(
      "analyst",
      "hashed",
      DIGEST_B,
      "digest",
    );
    assert.ok(isApiSuccess(appended));
    assert.equal(appended.data.sequence, 2);
    const log = dataOr(client.custodyLog(), {
      size: 0,
      head: "",
      events: [],
      verification: {
        ok: false,
        checked: 0,
        brokenAt: null,
        reason: "",
        head: "",
      },
    });
    assert.equal(log.size, 2);
    assert.ok(log.verification.ok);
    assert.ok(dataOr(client.verifyCustody(), { ok: false }).ok);
    assert.ok(isApiFailure(client.appendCustody("", "sealed", DIGEST_A)));
    assert.ok(isApiFailure(client.appendCustody("a", "sealed", "short")));
  });

  test("bundles build, list and diff", () => {
    const client = makeClient();
    const built = client.buildBundle("case", ["a.txt", "b.png"]);
    assert.ok(isApiSuccess(built));
    assert.equal(built.data.items.length, 2);
    const listed = dataOr(client.listBundles(), { count: 0, bundles: [] });
    assert.equal(listed.count, 1);
    const second = client.buildBundle("case-2", ["a.txt"]);
    assert.ok(isApiSuccess(second));
    const diff = client.diffBundles("case", "case-2");
    assert.ok(isApiSuccess(diff));
    assert.equal(diff.data.diff.removed.length, 1);
    assert.equal(diff.data.diff.added.length, 0);
    const missing = client.diffBundles("case", "nope");
    assert.ok(isApiFailure(missing));
    assert.equal(missing.error.code, "not_found");
    assert.ok(isApiFailure(client.buildBundle("case", ["missing"])));
    assert.equal(client.bundle("case")?.name, "case");
    assert.equal(client.bundle("nope"), undefined);
  });

  test("request ids are monotonic", () => {
    const client = makeClient();
    const first = client.request("custody.log");
    const second = client.request("custody.log");
    assert.equal(first.meta.requestId, "req-000001");
    assert.equal(second.meta.requestId, "req-000002");
  });
});

describe("state", () => {
  const items = [
    { name: "second.txt", bytes: utf8Bytes("bravo delta") },
    { name: "first.txt", bytes: utf8Bytes("alpha charlie") },
  ];

  test("initial state sorts items and selects the first", () => {
    const state = initialLabState(items);
    assert.deepEqual(
      state.items.map((item) => item.name),
      ["first.txt", "second.txt"],
    );
    assert.equal(state.selected, "first.txt");
    assert.equal(state.offset, 0);
    assert.equal(state.width, 16);
    assert.equal(state.minLength, 4);
    assert.equal(state.windowSize, 256);
    assert.equal(state.tab, "hex");
    assert.equal(state.custody.length, 0);
    assert.equal(initialLabState().selected, "");
  });

  test("selection and offsets are bounded", () => {
    let state = initialLabState(items);
    state = reduceLab(state, { type: "select", name: "second.txt" });
    assert.equal(state.selected, "second.txt");
    state = reduceLab(state, { type: "select", name: "nope" });
    assert.equal(state.selected, "second.txt");
    state = reduceLab(state, { type: "offset", offset: 999 });
    assert.equal(state.offset, 11);
    state = reduceLab(state, { type: "offset", offset: -5 });
    assert.equal(state.offset, 0);
    state = reduceLab(state, { type: "page", direction: 1 });
    assert.equal(state.offset, 11);
    state = reduceLab(state, { type: "page", direction: -1 });
    assert.equal(state.offset, 0);
  });

  test("option setters clamp", () => {
    let state = initialLabState(items);
    state = reduceLab(state, { type: "width", width: 999 });
    assert.equal(state.width, 64);
    state = reduceLab(state, { type: "width", width: 0 });
    assert.equal(state.width, 1);
    state = reduceLab(state, { type: "minLength", minLength: 1 });
    assert.equal(state.minLength, 2);
    state = reduceLab(state, { type: "window", windowSize: 1 });
    assert.equal(state.windowSize, 16);
    state = reduceLab(state, { type: "query", query: "a" });
    assert.equal(state.query, "a");
    state = reduceLab(state, { type: "tab", tab: "custody" });
    assert.equal(state.tab, "custody");
  });

  test("derived selectors", () => {
    const state = initialLabState(items);
    assert.equal(selectedItem(state)?.name, "first.txt");
    assert.equal(selectedBytes(state).length, 13);
    assert.equal(currentDump(state).rows.length, 1);
    assert.equal(currentEntropy(state).size, 13);
    assert.equal(currentEntropyTone(state), "low");
    assert.ok(currentPeakWindow(state));
    assert.equal(currentStrings(state).length, 1);
    assert.equal(stringSummary(state).count, 1);
    assert.equal(currentSignature(state).kind, "text");
    assert.equal(currentDigest(state).length, 64);
    assert.ok(currentPreview(state).text.length > 0);
    assert.equal(selectedBytes(initialLabState()).length, 0);
    assert.equal(selectedItem(initialLabState()), undefined);
  });

  test("string filter and minimum length", () => {
    let state = initialLabState([{ name: "x", bytes: utf8Bytes("aaabbbccc") }]);
    state = reduceLab(state, { type: "minLength", minLength: 8 });
    assert.equal(currentStrings(state).length, 1);
    state = reduceLab(state, { type: "query", query: "zzz" });
    assert.equal(currentStrings(state).length, 0);
  });

  test("tabs and badges", () => {
    const state = initialLabState(items);
    assert.deepEqual(
      [...EVIDENCE_TABS],
      ["hex", "strings", "entropy", "custody", "bundles"],
    );
    assert.equal(TAB_LABELS.hex, "Hex");
    assert.equal(tabBadge(state, "hex"), 1);
    assert.equal(tabBadge(state, "strings"), 1);
    assert.equal(tabBadge(state, "custody"), 0);
    assert.equal(tabBadge(state, "bundles"), 0);
    assert.equal(cycleTab("hex", 1), "strings");
    assert.equal(cycleTab("hex", -1), "bundles");
    assert.equal(cycleTab("bundles", 1), "hex");
  });

  test("custody events append with notices", () => {
    let state = initialLabState(items);
    state = reduceLab(state, {
      type: "appendCustody",
      input: {
        actor: "analyst",
        action: "registered",
        digest: "",
        note: "start",
      },
    });
    assert.equal(state.custody.length, 1);
    assert.equal(
      state.custody[0].digest,
      currentDigest(initialLabState(items)),
    );
    assert.equal(state.notice?.tone, "success");
    assert.equal(state.tick, 1);
    state = reduceLab(state, {
      type: "appendCustody",
      input: { actor: "reviewer", action: "verified", digest: DIGEST_A },
    });
    assert.equal(state.custody.length, 2);
    assert.equal(state.tick, 2);
  });

  test("bundle registration and diffing", () => {
    let state = initialLabState(items);
    const one = makeBundle("one", [
      makeBundleItem({ name: "a", digest: DIGEST_A, size: 1, kind: "text" }),
    ]);
    const two = makeBundle("two", [
      makeBundleItem({ name: "a", digest: DIGEST_B, size: 2, kind: "text" }),
    ]);
    state = reduceLab(state, { type: "registerBundle", bundle: one });
    state = reduceLab(state, { type: "registerBundle", bundle: two });
    assert.equal(state.bundles.length, 2);
    assert.deepEqual(
      state.bundles.map((bundle) => bundle.name),
      ["one", "two"],
    );
    assert.equal(selectedBundleStats(state).length, 2);
    assert.equal(diffBadge(state), "none");
    state = reduceLab(state, { type: "diff", before: "one", after: "two" });
    assert.equal(state.diff?.changed.length, 1);
    assert.equal(diffBadge(state), "+0 -0 ~1");
    state = reduceLab(state, { type: "clearDiff" });
    assert.equal(state.diff, null);
    const missing = reduceLab(state, {
      type: "diff",
      before: "one",
      after: "nope",
    });
    assert.equal(missing.notice?.tone, "warning");
    assert.equal(missing.diff, null);
  });

  test("notices and reset", () => {
    let state = initialLabState(items);
    state = reduceLab(state, { type: "notice", tone: "error", text: "boom" });
    assert.deepEqual(state.notice, { tone: "error", text: "boom", at: 1 });
    state = reduceLab(state, { type: "select", name: "second.txt" });
    state = reduceLab(state, { type: "reset" });
    assert.equal(state.selected, "first.txt");
    assert.equal(state.notice, null);
    assert.equal(state.items.length, 2);
  });
});

describe("format", () => {
  test("counts and sizes group deterministically", () => {
    assert.equal(formatCount(0), "0");
    assert.equal(formatCount(1234), "1,234");
    assert.equal(formatCount(1234567), "1,234,567");
    assert.equal(formatCount(-1234), "-1,234");
    assert.equal(sizeLabel(512), "512 B");
    assert.equal(sizeLabel(2048), "2.0 KiB");
    assert.equal(sizeLabel(2 * 1024 * 1024), "2.0 MiB");
  });

  test("entropy, ratios and spans", () => {
    assert.equal(formatEntropy(4.123), "4.12 bits/byte");
    assert.equal(formatEntropy(-1), "0.00 bits/byte");
    assert.equal(formatEntropy(99), "8.00 bits/byte");
    assert.equal(formatRatio(0.456), "46%");
    assert.equal(formatRatio(-1), "0%");
    assert.equal(formatSpan(16, 32), "0x00000010 + 32");
  });

  test("text helpers", () => {
    assert.equal(truncateMiddle("short", 10), "short");
    assert.equal(truncateMiddle("abcdefghij", 5), "ab…ij");
    assert.equal(pluralize(1, "item"), "item");
    assert.equal(pluralize(2, "item"), "items");
    assert.equal(pluralize(2, "child", "children"), "children");
    assert.equal(kindLabel("png"), "PNG image");
    assert.equal(actionLabel("sealed"), "Sealed");
    assert.equal(digestLabel("abcdef", 3), "abc");
    assert.equal(digestLabel(""), "none");
  });

  test("verification and diff summaries", () => {
    assert.equal(
      verificationLabel({
        ok: true,
        checked: 3,
        brokenAt: null,
        reason: "",
        head: "",
      }),
      "Chain verified (3 events)",
    );
    assert.match(
      verificationLabel({
        ok: false,
        checked: 1,
        brokenAt: 2,
        reason: "mismatch",
        head: "",
      }),
      /broken at #2: mismatch/,
    );
    const diff = {
      added: [makeBundleItem({ name: "a", digest: DIGEST_A, size: 1 })],
      removed: [],
      changed: [],
    };
    assert.equal(diffSummary(diff), "1 difference(s): +1 -0 ~0");
    assert.equal(
      diffSummary({ added: [], removed: [], changed: [] }),
      "Bundles are identical",
    );
  });
});
