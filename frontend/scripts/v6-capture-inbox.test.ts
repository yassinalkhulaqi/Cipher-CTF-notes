import assert from "node:assert/strict";
import { describe, test } from "node:test";

import {
  ApiRequest,
  ApiResponse,
  CaptureInboxApiError,
  CaptureInboxClient,
  Transport,
  auditFromWire,
  captureResultFromWire,
  classificationFromWire,
  errorFromBody,
  httpTransport,
  isApiEnvelope,
  isApiErrorBody,
  itemFromWire,
  requestIdFor,
  statsFromWire,
  templateFromWire,
  templateToWire,
} from "../src/features/v6-capture-inbox/api";
import { sha256Hex } from "../src/features/v6-capture-inbox/digest";
import {
  fingerprintGroups,
  fingerprintText,
  normalizeCode,
  normalizeCredential,
  normalizeFlag,
  normalizeFor,
  normalizeHash,
  normalizeIp,
  normalizeNote,
  normalizeUrl,
} from "../src/features/v6-capture-inbox/fingerprint";
import {
  ClaimSet,
  breakTie,
  classifyCapture,
  classifyText,
  compareShapes,
  extractCandidates,
  isAmbiguous,
  linesWithOffsets,
  parseCredentialLine,
  parseFlag,
  parseHash,
  parseIpv4,
  parseIpv6,
  parseUrl,
  rankShapes,
  shapeScores,
} from "../src/features/v6-capture-inbox/parse";
import {
  clampIndex,
  countKinds,
  countStates,
  duplicateCounts,
  filterItems,
  itemBadges,
  matchesQuery,
  moveSelection,
  selectedItem,
  shortcutAction,
  sortItems,
} from "../src/features/v6-capture-inbox/selectors";
import {
  applyBatch,
  applyTriage,
  captureIntoState,
  inboxReducer,
  initialInboxState,
  keyboardIntent,
  visibleOf,
} from "../src/features/v6-capture-inbox/state";
import {
  TemplateCatalog,
  defaultTemplateFor,
  expandTemplate,
  renderPattern,
  templateFor,
  templateValues,
} from "../src/features/v6-capture-inbox/templates";
import {
  allowedActions,
  findTransition,
  reachableStates,
  resolveTransition,
  targetState,
  terminalStates,
} from "../src/features/v6-capture-inbox/triage";
import {
  ApiMeta,
  CaptureItem,
  CaptureKind,
  InboxFilters,
  NoteTemplate,
  SortOrder,
  TriageAction,
  TriageState,
  canonicalJson,
  clamp,
  collapseWhitespace,
  confidenceOf,
  countBy,
  dedupePreservingOrder,
  hashAlgorithmForLength,
  isTerminalState,
  maskSecret,
  normalizeNewlines,
  normalizeTags,
  parseKind,
  shortDigest,
  truncateText,
} from "../src/features/v6-capture-inbox/types";

const SHA256_EMPTY =
  "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855";
const SHA256_ABC =
  "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";

function makeItem(overrides: Partial<CaptureItem> = {}): CaptureItem {
  return {
    id: "cap-000001",
    kind: CaptureKind.NOTE,
    text: "hello world",
    sequence: 1,
    score: 30,
    fingerprint: "a".repeat(64),
    state: TriageState.NEW,
    source: "manual",
    tags: [],
    evidence: [],
    metadata: {},
    revision: 1,
    snoozeCount: 0,
    ...overrides,
  };
}

function wireItem(
  overrides: Record<string, unknown> = {},
): Record<string, unknown> {
  return {
    id: "cap-000001",
    kind: "url",
    text: "https://example.com",
    sequence: 1,
    score: 93,
    confidence: 0.93,
    fingerprint: "a".repeat(64),
    state: "new",
    source: "manual",
    tags: ["capture"],
    evidence: ["host:example.com"],
    metadata: { host: "example.com" },
    revision: 1,
    snooze_count: 0,
    ...overrides,
  };
}

function envelope(data: unknown, meta: Partial<ApiMeta> = {}): ApiResponse {
  return {
    status: 200,
    body: {
      data,
      meta: {
        request_id: "req-000001",
        page: 1,
        per_page: 50,
        total: 0,
        etag: 'W/"x"',
        version: "6.0",
        ...meta,
      },
    },
  };
}

function fakeTransport(handler: (request: ApiRequest) => ApiResponse): {
  transport: Transport;
  requests: ApiRequest[];
} {
  const requests: ApiRequest[] = [];
  const transport: Transport = async (request) => {
    requests.push(request);
    return handler(request);
  };
  return { transport, requests };
}

describe("types helpers", () => {
  test("canonicalJson sorts keys and escapes non-ascii", () => {
    assert.equal(canonicalJson({ b: 1, a: [2, 3] }), '{"a":[2,3],"b":1}');
    assert.equal(canonicalJson("é"), '"\\u00e9"');
    assert.equal(canonicalJson(null), "null");
    assert.equal(canonicalJson(true), "true");
    assert.throws(() => canonicalJson(Number.NaN));
  });

  test("text helpers", () => {
    assert.equal(collapseWhitespace(" a \n b\t c "), "a b c");
    assert.equal(normalizeNewlines("a\r\nb\rc"), "a\nb\nc");
    assert.equal(truncateText("abcdef", 10), "abcdef");
    assert.equal(truncateText("abcdefghij", 6), "abc...");
    assert.throws(() => truncateText("x", 0));
  });

  test("secrets are masked", () => {
    assert.equal(maskSecret("hunter2"), "h*****2");
    assert.equal(maskSecret("abc"), "***");
    assert.equal(maskSecret(""), "");
  });

  test("counting and dedupe", () => {
    assert.deepEqual(countBy(["b", "a", "b"]), { a: 1, b: 2 });
    assert.deepEqual(dedupePreservingOrder(["b", "a", "b"]), ["b", "a"]);
    assert.equal(shortDigest("abcdef"), "abcdef");
  });

  test("vocabulary parsing", () => {
    assert.equal(parseKind(" URL "), CaptureKind.URL);
    assert.equal(parseKind("banner"), null);
    assert.equal(hashAlgorithmForLength(64), "sha256");
    assert.equal(hashAlgorithmForLength(20), null);
    assert.equal(confidenceOf(93), 0.93);
    assert.equal(clamp(5, 0, 3), 3);
    assert.equal(isTerminalState(TriageState.CONVERTED), true);
    assert.deepEqual(normalizeTags([" Web ", "web", "bad tag"]), ["web"]);
  });
});

describe("sha256", () => {
  test("matches FIPS vectors", () => {
    assert.equal(sha256Hex(""), SHA256_EMPTY);
    assert.equal(sha256Hex("abc"), SHA256_ABC);
  });

  test("is stable across long input", () => {
    const digest = sha256Hex("x".repeat(1000));
    assert.equal(digest.length, 64);
    assert.equal(digest, sha256Hex("x".repeat(1000)));
    assert.notEqual(digest, sha256Hex("x".repeat(999)));
  });
});

describe("parsers", () => {
  test("linesWithOffsets keeps original offsets", () => {
    assert.deepEqual(linesWithOffsets("ab\r\ncd"), [
      [0, "ab"],
      [4, "cd"],
    ]);
  });

  test("ClaimSet never double claims", () => {
    const claims = new ClaimSet();
    assert.equal(claims.tryClaim({ start: 2, end: 5 }), true);
    assert.equal(claims.tryClaim({ start: 4, end: 9 }), false);
    assert.equal(claims.tryClaim({ start: 5, end: 9 }), true);
    assert.equal(claims.tryClaim({ start: 8, end: 8 }), false);
    assert.deepEqual(claims.spans(), [
      { start: 2, end: 5 },
      { start: 5, end: 9 },
    ]);
  });

  test("parseUrl decomposes parts", () => {
    const parts = parseUrl("HTTPS://Example.COM:8443/a/b?x=1#frag");
    assert.equal(parts?.scheme, "https");
    assert.equal(parts?.host, "example.com");
    assert.equal(parts?.port, 8443);
    assert.equal(parts?.path, "/a/b");
    assert.equal(parts?.query, "x=1");
    assert.equal(parts?.fragment, "frag");
    for (const raw of [
      "",
      "example.com",
      "file:///etc/passwd",
      "http://x:bad",
      "http://a b",
    ]) {
      assert.equal(parseUrl(raw), null, raw);
    }
  });

  test("parseFlag validates known formats", () => {
    const token = parseFlag("HTB{abc_123}");
    assert.equal(token?.prefix, "HTB");
    assert.equal(token?.valid, true);
    assert.equal(parseFlag("picoCTF{ok}")?.valid, true);
    assert.equal(parseFlag("AcmeCTF{x}")?.valid, true);
    assert.equal(parseFlag("if{x}"), null);
    assert.equal(parseFlag("flag{}")?.valid, false);
    assert.equal(parseFlag("flag{a b}")?.valid, false);
  });

  test("parseHash infers algorithms by length", () => {
    assert.equal(parseHash("d".repeat(32))?.algorithm, "md5");
    assert.equal(parseHash("d".repeat(40))?.algorithm, "sha1");
    assert.equal(parseHash("D".repeat(64))?.algorithm, "sha256");
    assert.equal(parseHash("d".repeat(33)), null);
    assert.equal(parseHash("g".repeat(32)), null);
  });

  test("IPv4 scopes", () => {
    assert.equal(parseIpv4("127.0.0.1")?.scope, "loopback");
    assert.equal(parseIpv4("10.0.0.1")?.scope, "private");
    assert.equal(parseIpv4("192.168.1.1")?.scope, "private");
    assert.equal(parseIpv4("169.254.1.1")?.scope, "link-local");
    assert.equal(parseIpv4("224.0.0.1")?.scope, "multicast");
    assert.equal(parseIpv4("0.0.0.0")?.scope, "reserved");
    assert.equal(parseIpv4("8.8.8.8")?.scope, "public");
    assert.equal(parseIpv4("999.1.1.1"), null);
    assert.equal(parseIpv4("1.2.3"), null);
  });

  test("IPv6 structural validation", () => {
    assert.equal(parseIpv6("::1")?.scope, "loopback");
    assert.equal(parseIpv6("fe80::1")?.scope, "link-local");
    assert.equal(parseIpv6("fc00::1")?.scope, "private");
    assert.equal(parseIpv6("2001:db8::1")?.scope, "reserved");
    assert.equal(parseIpv6("2001:4860:4860::8888")?.scope, "public");
    assert.equal(parseIpv6("12:30:45"), null);
    assert.equal(parseIpv6("gggg::1"), null);
    assert.equal(parseIpv6("1:2:3"), null);
  });

  test("credential heuristics", () => {
    const kv = parseCredentialLine("user=admin password=hunter2");
    assert.equal(kv[0].identity, "admin");
    assert.equal(kv[0].secret, "hunter2");
    assert.equal(kv[0].source, "key-value");
    const pair = parseCredentialLine("admin:hunter2");
    assert.equal(pair[0].source, "pair");
    for (const line of [
      "https://example.com",
      "example.com:443",
      "10.0.0.1:8080",
      "localhost:8080",
      "12:30",
      "username=admin",
      "",
    ]) {
      assert.deepEqual(parseCredentialLine(line), [], line);
    }
  });

  test("classification ranks shapes deterministically", () => {
    assert.equal(classifyText("https://example.com").kind, CaptureKind.URL);
    assert.equal(classifyText("flag{hello}").kind, CaptureKind.FLAG);
    assert.equal(classifyText("d".repeat(64)).kind, CaptureKind.HASH);
    assert.equal(classifyText("10.0.0.1").kind, CaptureKind.IP);
    assert.equal(classifyText("admin:hunter2").kind, CaptureKind.CREDENTIAL);
    assert.equal(classifyText("def solve():").kind, CaptureKind.CODE);
    assert.equal(classifyText("plain sentence").kind, CaptureKind.NOTE);
    assert.equal(classifyText("   ").score, 0);
    assert.equal(isAmbiguous("flag{hello}"), true);
    assert.equal(isAmbiguous("https://example.com"), false);
  });

  test("tie-break prefers lower kind priority", () => {
    const flag = { kind: CaptureKind.FLAG, score: 80, evidence: [] };
    const url = { kind: CaptureKind.URL, score: 80, evidence: [] };
    assert.ok(compareShapes(flag, url) < 0);
    assert.equal(breakTie([url, flag])?.kind, CaptureKind.FLAG);
    assert.equal(breakTie([]), null);
    assert.equal(rankShapes([url, flag])[0].kind, CaptureKind.FLAG);
    assert.deepEqual(shapeScores(""), []);
  });

  test("extractCandidates claims spans once", () => {
    const text = `https://example.com/a 10.0.0.5\nflag{hello}\n${"d".repeat(
      64,
    )}\nadmin:hunter2\na free note\n`;
    const kinds = extractCandidates(text).map(
      (candidate) => candidate.classification.kind,
    );
    assert.deepEqual(kinds, [
      "url",
      "ip",
      "flag",
      "hash",
      "credential",
      "note",
    ]);
  });

  test("code fences win over embedded URLs", () => {
    const candidates = extractCandidates(
      "```js\nfetch('https://example.com')\n```",
    );
    assert.equal(candidates.length, 1);
    assert.equal(candidates[0].classification.kind, CaptureKind.CODE);
  });

  test("unclosed fence is marked", () => {
    const candidates = extractCandidates("```python\nx = 1\ny = 2\n");
    assert.equal(candidates.length, 1);
    assert.equal(candidates[0].metadata["closed"], "false");
  });

  test("indented code and notes", () => {
    const candidates = extractCandidates("intro\n    x = 1\n    y = 2\noutro");
    const code = candidates.filter(
      (candidate) => candidate.classification.kind === "code",
    );
    const notes = candidates.filter(
      (candidate) => candidate.classification.kind === "note",
    );
    assert.equal(code.length, 1);
    assert.equal(code[0].text, "x = 1\ny = 2");
    assert.deepEqual(
      notes.map((note) => note.text),
      ["intro", "outro"],
    );
  });

  test("consecutive note lines merge", () => {
    const candidates = extractCandidates("alpha\nbeta\ngamma");
    assert.equal(candidates.length, 1);
    assert.equal(candidates[0].text, "alpha\nbeta\ngamma");
  });
});

describe("fingerprints", () => {
  test("URL normalization", () => {
    assert.equal(
      normalizeUrl("HTTPS://Example.COM/Path"),
      "https://example.com/Path",
    );
    assert.equal(
      normalizeUrl("http://example.com:80/x"),
      "http://example.com/x",
    );
    assert.equal(
      normalizeUrl("https://example.com:443/x"),
      "https://example.com/x",
    );
    assert.equal(
      normalizeUrl("https://example.com:8443/x"),
      "https://example.com:8443/x",
    );
    assert.equal(normalizeUrl("https://example.com"), "https://example.com/");
    assert.equal(
      normalizeUrl("https://example.com/a/"),
      "https://example.com/a",
    );
    assert.equal(
      normalizeUrl("https://x/?b=2&a=1"),
      normalizeUrl("https://x/?a=1&b=2"),
    );
    assert.equal(normalizeUrl("Not A URL"), "not a url");
  });

  test("per-kind normalization", () => {
    assert.equal(normalizeFlag("FLAG{AbC}"), normalizeFlag("flag{AbC}"));
    assert.notEqual(normalizeFlag("flag{AbC}"), normalizeFlag("flag{abc}"));
    assert.equal(normalizeHash("A".repeat(32)), `md5:${"a".repeat(32)}`);
    assert.equal(normalizeIp("10.0.0.1"), "v4:10.0.0.1");
    assert.equal(normalizeCode("    x = 1\n    y = 2\n\n"), "x = 1\ny = 2");
    assert.equal(normalizeNote("  Hello \n World "), "hello world");
  });

  test("credential fingerprints never embed secrets", () => {
    const normalized = normalizeCredential("admin:hunter2");
    assert.ok(normalized.startsWith("admin:"));
    assert.ok(!normalized.includes("hunter2"));
    assert.equal(normalized, normalizeCredential("admin:hunter2"));
    assert.notEqual(normalized, normalizeCredential("admin:hunter3"));
    assert.ok(normalizeCredential("no pair").startsWith("raw:"));
  });

  test("fingerprint identity is kind-scoped", () => {
    const first = fingerprintText("note", "Hello  World");
    assert.equal(first.digest, fingerprintText("note", "hello world").digest);
    assert.notEqual(first.digest, fingerprintText("url", "hello world").digest);
    assert.equal(first.short.length, 12);
    assert.throws(() => normalizeFor("banner", "x"));
    assert.throws(() => normalizeFor("note", "   "));
  });

  test("groups items by digest", () => {
    const groups = fingerprintGroups([
      makeItem({ id: "cap-000001", fingerprint: "a".repeat(64) }),
      makeItem({ id: "cap-000002", fingerprint: "a".repeat(64) }),
      makeItem({ id: "cap-000003", fingerprint: "b".repeat(64) }),
    ]);
    assert.deepEqual(groups["a".repeat(64)], ["cap-000001", "cap-000002"]);
    assert.equal(Object.keys(groups).length, 2);
  });
});

describe("triage state machine", () => {
  test("allowed actions per state", () => {
    assert.deepEqual(allowedActions(TriageState.NEW), [
      "accept",
      "reject",
      "snooze",
    ]);
    assert.deepEqual(allowedActions(TriageState.ACCEPTED), [
      "convert",
      "reject",
      "snooze",
    ]);
    assert.deepEqual(allowedActions(TriageState.SNOOZED), [
      "wake",
      "accept",
      "reject",
    ]);
    assert.deepEqual(allowedActions(TriageState.REJECTED), ["reopen"]);
    assert.deepEqual(allowedActions(TriageState.CONVERTED), []);
  });

  test("targets and reachability", () => {
    assert.equal(
      targetState(TriageState.NEW, TriageAction.ACCEPT),
      TriageState.ACCEPTED,
    );
    assert.equal(targetState(TriageState.NEW, TriageAction.CONVERT), null);
    assert.ok(reachableStates(TriageState.NEW).includes(TriageState.SNOOZED));
    assert.deepEqual(terminalStates(), [TriageState.CONVERTED]);
    assert.equal(
      findTransition(TriageState.NEW, TriageAction.REJECT)?.reasonRequired,
      true,
    );
  });

  test("resolve outcomes", () => {
    const applied = resolveTransition(TriageState.NEW, TriageAction.ACCEPT, {
      itemId: "cap-000001",
    });
    assert.equal(applied.ok, true);
    assert.equal(applied.code, "applied");
    assert.equal(applied.toState, TriageState.ACCEPTED);
    const invalid = resolveTransition(TriageState.NEW, TriageAction.CONVERT);
    assert.equal(invalid.ok, false);
    assert.equal(invalid.code, "invalid_transition");
    assert.equal(invalid.toState, TriageState.NEW);
    const terminal = resolveTransition(
      TriageState.CONVERTED,
      TriageAction.REJECT,
      {
        reason: "cleanup",
      },
    );
    assert.equal(terminal.code, "terminal_state");
    const needsReason = resolveTransition(TriageState.NEW, TriageAction.REJECT);
    assert.equal(needsReason.code, "reason_required");
    const withReason = resolveTransition(TriageState.NEW, TriageAction.REJECT, {
      reason: "not relevant",
    });
    assert.equal(withReason.ok, true);
    assert.equal(withReason.reason, "not relevant");
    const tooLong = resolveTransition(TriageState.NEW, TriageAction.REJECT, {
      reason: "x".repeat(241),
    });
    assert.equal(tooLong.code, "reason_too_long");
  });
});

describe("templates", () => {
  test("catalog mirrors the backend defaults", () => {
    const catalog = new TemplateCatalog();
    assert.equal(catalog.size, 7);
    assert.deepEqual(catalog.ids(), [
      "code.note",
      "credential.note",
      "flag.note",
      "hash.note",
      "ip.note",
      "note.default",
      "url.note",
    ]);
    assert.equal(catalog.defaultFor(CaptureKind.URL)?.id, "url.note");
    assert.equal(defaultTemplateFor(CaptureKind.HASH)?.id, "hash.note");
    assert.equal(templateFor("url.note")?.name, "URL note");
    assert.equal(templateFor("missing"), null);
    assert.equal(catalog.get("missing"), null);
    assert.throws(() => catalog.require("missing"));
    assert.equal(catalog.forKind(CaptureKind.URL).length, 1);
    const custom: NoteTemplate = {
      id: "custom.note",
      name: "Custom",
      kind: null,
      title: "{preview}",
      tags: ["capture"],
      sections: [{ label: "Text", field: "text", required: false }],
      description: "",
    };
    catalog.register(custom);
    assert.throws(() => catalog.register(custom), /already registered/);
    catalog.register({ ...custom, name: "Replaced" }, true);
    assert.equal(catalog.get("custom.note")?.name, "Replaced");
  });

  test("renderPattern substitutes a closed value map", () => {
    assert.deepEqual(renderPattern("{a}-{b}", { a: "1", b: "2" }), {
      text: "1-2",
      issues: [],
    });
    const missing = renderPattern("x-{missing}", {});
    assert.equal(missing.text, "x-");
    assert.equal(missing.issues[0].code, "unknown_placeholder");
  });

  test("templateValues includes metadata", () => {
    const values = templateValues(
      makeItem({ metadata: { identity: "", masked: "h*****2" } }),
    );
    assert.equal(values["identity"], "unknown");
    assert.equal(values["masked"], "h*****2");
    assert.equal(values["kind"], "note");
  });

  test("URL expansion", () => {
    const item = makeItem({
      kind: CaptureKind.URL,
      text: "https://example.com/a",
      metadata: {
        url: "https://example.com/a",
        host: "example.com",
        scheme: "https",
      },
    });
    const result = expandTemplate(templateFor("url.note")!, item);
    assert.equal(result.issues.length, 0);
    assert.equal(result.draft?.title, "URL: example.com");
    assert.deepEqual(result.draft?.tags, [
      "capture",
      "url",
      "host:example.com",
    ]);
    assert.ok(result.draft?.body.includes("## Target"));
    assert.equal(result.draft?.checksum.length, 64);
  });

  test("credential expansion masks by default", () => {
    const item = makeItem({
      kind: CaptureKind.CREDENTIAL,
      text: "admin:hunter2",
      metadata: { identity: "admin", masked: "h*****2", source: "pair" },
    });
    const template = templateFor("credential.note")!;
    const masked = expandTemplate(template, item);
    assert.ok(!masked.draft?.body.includes("hunter2"));
    assert.ok(masked.draft?.body.includes("h*****2"));
    const revealed = expandTemplate(template, item, { includeSecret: true });
    assert.ok(revealed.draft?.body.includes("hunter2"));
  });

  test("expansion failures", () => {
    const note = makeItem();
    const mismatch = expandTemplate(templateFor("url.note")!, note);
    assert.equal(mismatch.draft, null);
    assert.equal(mismatch.issues[0].code, "kind_mismatch");
    const strict: NoteTemplate = {
      id: "strict.note",
      name: "Strict",
      kind: null,
      title: "Strict",
      tags: [],
      sections: [{ label: "Missing", field: "nope", required: true }],
      description: "",
    };
    assert.equal(expandTemplate(strict, note).issues[0].code, "missing_field");
    const badTag: NoteTemplate = {
      ...strict,
      id: "tagged.note",
      tags: ["bad tag"],
      sections: [{ label: "Text", field: "text", required: false }],
    };
    assert.equal(expandTemplate(badTag, note).issues[0].code, "invalid_tag");
    const empty: NoteTemplate = {
      ...strict,
      id: "empty.note",
      sections: [{ label: "Nothing", field: "nope", required: false }],
    };
    assert.equal(expandTemplate(empty, note).issues[0].code, "empty_draft");
  });
});

describe("selectors", () => {
  const items = [
    makeItem({
      id: "cap-000001",
      kind: CaptureKind.URL,
      sequence: 1,
      text: "https://x",
    }),
    makeItem({
      id: "cap-000002",
      kind: CaptureKind.NOTE,
      sequence: 2,
      text: "hello",
    }),
    makeItem({
      id: "cap-000003",
      kind: CaptureKind.HASH,
      sequence: 3,
      text: "d".repeat(64),
      tags: ["ctf"],
    }),
  ];

  test("sort orders", () => {
    assert.deepEqual(
      sortItems(items, SortOrder.RECENT).map((item) => item.id),
      ["cap-000003", "cap-000002", "cap-000001"],
    );
    assert.deepEqual(
      sortItems(items, SortOrder.OLDEST).map((item) => item.id),
      ["cap-000001", "cap-000002", "cap-000003"],
    );
    assert.deepEqual(
      sortItems(items, SortOrder.KIND).map((item) => item.kind),
      ["url", "hash", "note"],
    );
    assert.equal(sortItems(items, SortOrder.STATE).length, 3);
  });

  test("filters", () => {
    const filters: InboxFilters = {
      kind: "note",
      state: "all",
      sort: SortOrder.RECENT,
      query: "",
    };
    assert.deepEqual(
      filterItems(items, filters).map((item) => item.id),
      ["cap-000002"],
    );
    assert.equal(matchesQuery(items[2], "ctf"), true);
    assert.equal(matchesQuery(items[2], "zzz"), false);
    assert.equal(matchesQuery(items[2], ""), true);
  });

  test("selection helpers", () => {
    assert.equal(clampIndex(-3, 3), 0);
    assert.equal(clampIndex(9, 3), 2);
    assert.equal(clampIndex(1, 0), 0);
    assert.equal(moveSelection(0, 1, 3), 1);
    assert.equal(moveSelection(2, 1, 3), 2);
    assert.equal(selectedItem(items, 1)?.id, "cap-000002");
    assert.equal(selectedItem([], 0), null);
    assert.equal(shortcutAction("A"), "accept");
    assert.equal(shortcutAction("z"), null);
  });

  test("counters and badges", () => {
    assert.deepEqual(countKinds(items), { hash: 1, note: 1, url: 1 });
    assert.deepEqual(countStates(items), { new: 3 });
    assert.deepEqual(
      duplicateCounts([
        {
          sequence: 2,
          fingerprint: "a".repeat(64),
          kind: "url",
          text: "x",
          originalId: "cap-000001",
          source: "",
        },
        {
          sequence: 3,
          fingerprint: "a".repeat(64),
          kind: "url",
          text: "x",
          originalId: "cap-000001",
          source: "",
        },
      ]),
      { "cap-000001": 2 },
    );
    const badges = itemBadges(items[0], [
      {
        sequence: 2,
        fingerprint: "a".repeat(64),
        kind: "url",
        text: "x",
        originalId: "cap-000001",
        source: "",
      },
    ]);
    assert.deepEqual(badges, ["url", "new", "dup:1"]);
  });
});

describe("inbox reducer", () => {
  test("capture stores classified items with audit", () => {
    const next = captureIntoState(
      initialInboxState,
      "https://example.com\nhello",
    );
    assert.equal(next.items.length, 2);
    assert.equal(next.sequence, 2);
    assert.equal(next.audit.length, 2);
    assert.equal(next.items[0].id, "cap-000001");
    assert.equal(next.items[0].kind, "url");
    assert.equal(next.items[0].fingerprint.length, 64);
    assert.match(next.status, /Captured 2/);
  });

  test("duplicate captures are recorded, not stored", () => {
    const first = captureIntoState(initialInboxState, "https://example.com");
    const second = captureIntoState(first, "https://EXAMPLE.com:443/");
    assert.equal(second.items.length, 1);
    assert.equal(second.duplicates.length, 1);
    assert.equal(second.duplicates[0].originalId, "cap-000001");
    assert.equal(second.sequence, 2);
    assert.match(second.status, /skipped 1/);
  });

  test("empty captures do nothing", () => {
    const next = inboxReducer(initialInboxState, { type: "capture" });
    assert.equal(next.status, "Capture is empty");
    const punctuation = captureIntoState(initialInboxState, "---");
    assert.equal(punctuation.items.length, 0);
    assert.equal(punctuation.status, "Nothing to capture");
  });

  test("draft and filter actions", () => {
    const drafted = inboxReducer(initialInboxState, {
      type: "draft",
      text: "hello",
    });
    assert.equal(drafted.draft, "hello");
    const captured = inboxReducer(drafted, { type: "capture" });
    assert.equal(captured.draft, "");
    const filtered = inboxReducer(captured, {
      type: "filter/kind",
      kind: "note",
    });
    assert.equal(filtered.filterKind, "note");
    assert.equal(filtered.selectedIndex, 0);
    assert.equal(
      inboxReducer(filtered, { type: "filter/query", query: "hell" }).query,
      "hell",
    );
    assert.equal(
      inboxReducer(filtered, { type: "filter/sort", sort: "oldest" }).sort,
      "oldest",
    );
    assert.equal(
      inboxReducer(filtered, { type: "filter/state", state: "new" })
        .filterState,
      "new",
    );
  });

  test("selection is clamped to the visible window", () => {
    const first = captureIntoState(initialInboxState, "https://example.com");
    const captured = captureIntoState(first, "hello");
    const moved = inboxReducer(captured, { type: "move", delta: 5 });
    assert.equal(moved.selectedIndex, 1);
    const selected = inboxReducer(moved, { type: "select", index: 0 });
    assert.equal(selected.selectedIndex, 0);
  });

  test("triage transitions update state and audit", () => {
    const captured = captureIntoState(initialInboxState, "hello");
    const accepted = inboxReducer(captured, {
      type: "triage",
      action: TriageAction.ACCEPT,
    });
    assert.equal(accepted.items[0].state, "accepted");
    assert.equal(accepted.items[0].revision, 2);
    assert.equal(accepted.audit[accepted.audit.length - 1].action, "triaged");
    const refused = inboxReducer(accepted, {
      type: "triage",
      action: TriageAction.REJECT,
    });
    assert.equal(refused.lastOutcome?.code, "reason_required");
    const rejected = inboxReducer(accepted, {
      type: "triage",
      action: TriageAction.REJECT,
      reason: "noise",
    });
    assert.equal(rejected.items[0].state, "rejected");
    const noItem = inboxReducer(initialInboxState, {
      type: "triage",
      action: TriageAction.ACCEPT,
    });
    assert.equal(noItem.status, "No item selected");
  });

  test("convert produces a draft", () => {
    const captured = captureIntoState(initialInboxState, "hello");
    const accepted = inboxReducer(captured, {
      type: "triage",
      action: "accept",
    });
    const converted = inboxReducer(accepted, { type: "convert" });
    assert.equal(converted.items[0].state, "converted");
    assert.equal(converted.lastOutcome?.draft?.title, "hello");
    assert.equal(
      converted.audit[converted.audit.length - 1].action,
      "converted",
    );
  });

  test("batch triage applies to visible items", () => {
    const first = captureIntoState(initialInboxState, "one");
    const second = captureIntoState(first, "two");
    const batched = applyBatch(second, TriageAction.ACCEPT);
    assert.equal(
      batched.items.every((item) => item.state === "accepted"),
      true,
    );
    const audit = batched.audit[batched.audit.length - 1];
    assert.equal(audit.action, "batch");
    assert.equal(audit.detail["applied"], "2");
    assert.equal(
      applyBatch(initialInboxState, "accept").status,
      "No visible items to triage",
    );
  });

  test("applyTriage reports unknown items", () => {
    assert.equal(
      applyTriage(initialInboxState, "cap-000042", "accept").status,
      "Unknown item: cap-000042",
    );
  });

  test("keyboard intents", () => {
    assert.deepEqual(keyboardIntent("j"), { kind: "move", delta: 1 });
    assert.deepEqual(keyboardIntent("k"), { kind: "move", delta: -1 });
    assert.deepEqual(keyboardIntent("a"), { kind: "triage", action: "accept" });
    assert.equal(keyboardIntent("z"), null);
  });

  test("visibleOf applies filters", () => {
    const captured = captureIntoState(
      initialInboxState,
      "https://example.com\nhello",
    );
    const filtered = inboxReducer(captured, {
      type: "filter/kind",
      kind: "url",
    });
    assert.equal(visibleOf(filtered).length, 1);
  });

  test("reset restores the initial state", () => {
    const captured = captureIntoState(initialInboxState, "hello");
    assert.deepEqual(
      inboxReducer(captured, { type: "reset" }),
      initialInboxState,
    );
  });
});

describe("api client", () => {
  test("request ids are padded and monotonic", () => {
    assert.equal(requestIdFor(1), "req-000001");
    assert.equal(requestIdFor(42), "req-000042");
    assert.equal(requestIdFor(-1), "req-000000");
  });

  test("envelope and error guards", () => {
    assert.equal(isApiEnvelope({ data: 1, meta: {} }), true);
    assert.equal(isApiEnvelope({ data: 1 }), false);
    assert.equal(
      isApiErrorBody({ error: { code: "x", message: "y" }, meta: {} }),
      true,
    );
    assert.equal(isApiErrorBody({ error: { code: "x" } }), false);
    const error = errorFromBody(
      {
        error: {
          code: "invalid_request",
          message: "bad",
          details: { path: "x" },
        },
        meta: {},
      } as never,
      400,
    );
    assert.equal(error.code, "invalid_request");
    assert.equal(error.status, 400);
    assert.deepEqual(error.details, { path: "x" });
  });

  test("wire mappers", () => {
    const item = itemFromWire(wireItem());
    assert.equal(item.kind, "url");
    assert.equal(item.state, "new");
    assert.equal(item.snoozeCount, 0);
    assert.equal(item.metadata["host"], "example.com");
    const template = templateFromWire({
      id: "url.note",
      name: "URL note",
      kind: "url",
      title: "URL: {host}",
      tags: ["capture"],
      sections: [{ label: "Target", field: "url", required: true }],
      description: "",
    });
    assert.equal(template.kind, "url");
    assert.equal(template.sections[0].required, true);
    assert.deepEqual(templateToWire(template)["sections"], [
      { label: "Target", field: "url", required: true },
    ]);
    const stats = statsFromWire({
      total: 2,
      by_state: { new: 2 },
      by_kind: { url: 1, note: 1 },
      duplicates: 0,
      audit_head: 2,
      fingerprints: 2,
      pending: 2,
      converted: 0,
    });
    assert.equal(stats.total, 2);
    assert.equal(stats.byKind["url"], 1);
    const classification = classificationFromWire({
      kind: "flag",
      score: 95,
      evidence: ["prefix:flag"],
      alternatives: [{ kind: "code", score: 84, evidence: [] }],
    });
    assert.equal(classification.kind, "flag");
    assert.equal(classification.alternatives[0].kind, "code");
    const audit = auditFromWire({
      sequence: 1,
      action: "captured",
      item_id: "cap-000001",
      from_state: null,
      to_state: null,
      reason: "",
      detail: { kind: "url" },
    });
    assert.equal(audit.action, "captured");
    assert.equal(audit.detail["kind"], "url");
    const capture = captureResultFromWire({
      entries: [
        {
          kind: "url",
          text: "https://x",
          fingerprint: "a".repeat(64),
          score: 90,
          item_id: "cap-000001",
          duplicate_of: "",
          stored: true,
        },
      ],
    });
    assert.equal(capture.entries[0].itemId, "cap-000001");
    assert.throws(() => itemFromWire({ kind: "banner" }));
  });

  test("client methods map envelopes", async () => {
    const responses: ApiResponse[] = [
      envelope({
        entries: [
          {
            kind: "url",
            text: "https://x",
            fingerprint: "a".repeat(64),
            score: 90,
            item_id: "cap-000001",
            duplicate_of: "",
            stored: true,
          },
        ],
      }),
      envelope([wireItem()], { total: 3, page: 2, per_page: 1 }),
      envelope({ ...wireItem(), snooze_count: 2 }),
      envelope({
        item_id: "cap-000001",
        action: "accept",
        from_state: "new",
        to_state: "accepted",
        ok: true,
        code: "applied",
        message: "",
        reason: "",
        draft: null,
        audit: null,
      }),
      envelope({
        templates: [
          {
            id: "url.note",
            name: "URL",
            kind: "url",
            title: "{host}",
            tags: [],
            sections: [{ label: "T", field: "url" }],
            description: "",
          },
        ],
        count: 1,
      }),
      envelope(
        [
          {
            sequence: 1,
            action: "captured",
            item_id: "cap-000001",
            from_state: null,
            to_state: null,
            reason: "",
            detail: {},
          },
        ],
        { total: 1 },
      ),
      envelope({
        total: 1,
        by_state: { new: 1 },
        by_kind: { url: 1 },
        duplicates: 0,
        audit_head: 1,
        fingerprints: 1,
        pending: 1,
        converted: 0,
      }),
      envelope({ restored: true, items: 1 }),
    ];
    const { transport, requests } = fakeTransport(() => responses.shift()!);
    const client = new CaptureInboxClient(transport);
    const capture = await client.capture("https://x", { tags: ["ctf"] });
    assert.equal(capture.entries[0].kind, "url");
    const page = await client.listItems({ page: 2, perPage: 1 });
    assert.equal(page.total, 3);
    assert.equal(page.page, 2);
    assert.equal(page.items[0].id, "cap-000001");
    const item = await client.getItem("cap-000001");
    assert.equal(item.snoozeCount, 2);
    const outcome = await client.triage("cap-000001", "accept");
    assert.equal(outcome.toState, "accepted");
    const templates = await client.templates();
    assert.equal(templates.length, 1);
    const audit = await client.audit();
    assert.equal(audit.entries.length, 1);
    assert.equal(audit.total, 1);
    const stats = await client.stats();
    assert.equal(stats.pending, 1);
    const restored = await client.restore({});
    assert.equal(restored["restored"], true);
    assert.equal(requests.length, 8);
    assert.equal(requests[1].requestId, "req-000002");
    assert.equal(requests[0].route, "capture");
    assert.deepEqual(requests[0].payload["tags"], ["ctf"]);
    assert.equal(client.version, "6.0");
    assert.equal(client.lastRequestId, "req-000008");
  });

  test("client surfaces typed errors", async () => {
    const { transport } = fakeTransport(() => ({
      status: 400,
      body: {
        error: { code: "invalid_request", message: "bad text", details: {} },
        meta: {},
      },
    }));
    const client = new CaptureInboxClient(transport);
    await assert.rejects(
      () => client.capture("   "),
      (error: unknown) =>
        error instanceof CaptureInboxApiError &&
        error.code === "invalid_request" &&
        error.status === 400,
    );
  });

  test("client rejects non-envelope responses", async () => {
    const { transport } = fakeTransport(() => ({
      status: 200,
      body: { nope: true },
    }));
    const client = new CaptureInboxClient(transport);
    await assert.rejects(
      () => client.stats(),
      (error: unknown) =>
        error instanceof CaptureInboxApiError &&
        error.code === "invalid_envelope",
    );
    const failure = fakeTransport(() => ({
      status: 500,
      body: "boom",
    })).transport;
    await assert.rejects(
      () => new CaptureInboxClient(failure).stats(),
      (error: unknown) =>
        error instanceof CaptureInboxApiError &&
        error.code === "transport_error",
    );
  });

  test("httpTransport builds a JSON request", async () => {
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const fakeFetch = (async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      return { json: async () => ({ data: {}, meta: {} }) };
    }) as unknown as typeof fetch;
    const transport = httpTransport("/api/inbox", fakeFetch);
    const response = await transport({
      route: "stats",
      payload: { a: 1 },
      requestId: "req-000001",
    });
    assert.equal(calls[0].url, "/api/inbox/stats");
    assert.equal(calls[0].init?.method, "POST");
    assert.equal(
      (calls[0].init?.headers as Record<string, string>)["x-request-id"],
      "req-000001",
    );
    assert.deepEqual(response.body, { data: {}, meta: {} });
  });
});
